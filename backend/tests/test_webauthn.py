"""Security keys and passkeys (WebAuthn) as a second sign-in factor (design v2 section 8).

A software authenticator (EC P-256 key, attestation "none") runs real registration and
authentication ceremonies through the API. Synthetic users only."""

import base64
import hashlib
import json
import secrets
import struct
from datetime import timedelta

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from sqlalchemy import select

from app.models import AuditEvent, IntakeReport, User, UserSession, WebAuthnCredential
from app.models.constants import CLINICIAN
from app.services import drafts, mfa, webauthn_service
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.factories import PASSWORD, make_user
from tests.mfa_helpers import code_for, enable_mfa, login_password_only

API = "/api/v1/auth/webauthn"
DEV_ORIGIN = "http://localhost:5173"

FLAG_UP = 0x01
FLAG_UV = 0x04
FLAG_AT = 0x40


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class SoftAuthenticator:
    """A minimal FIDO2 authenticator in software: one EC P-256 credential, attestation
    "none", ES256 assertions. Produces the browser's PublicKeyCredential.toJSON() shape."""

    def __init__(self, origin: str = DEV_ORIGIN, sign_count: int = 0, increment: int = 1):
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = secrets.token_bytes(32)
        self.origin = origin
        self.sign_count = sign_count
        self.increment = increment
        self.user_handle: bytes | None = None

    @property
    def id(self) -> str:
        return b64url(self.credential_id)

    def _cose_public_key(self) -> bytes:
        numbers = self.private_key.public_key().public_numbers()
        return cbor2.dumps(
            {
                1: 2,  # kty: EC2
                3: -7,  # alg: ES256
                -1: 1,  # crv: P-256
                -2: numbers.x.to_bytes(32, "big"),
                -3: numbers.y.to_bytes(32, "big"),
            }
        )

    def _client_data(self, kind: str, challenge: str, origin: str | None) -> bytes:
        return json.dumps(
            {
                "type": kind,
                "challenge": challenge,
                "origin": origin or self.origin,
                "crossOrigin": False,
            }
        ).encode("utf-8")

    @staticmethod
    def _authenticator_data(rp_id: str, flags: int, counter: int, attested: bytes = b"") -> bytes:
        return (
            hashlib.sha256(rp_id.encode("utf-8")).digest()
            + bytes([flags])
            + struct.pack(">I", counter)
            + attested
        )

    def create(
        self,
        options: dict,
        *,
        origin: str | None = None,
        rp_id: str | None = None,
        challenge: str | None = None,
        kind: str = "webauthn.create",
    ) -> dict:
        """navigator.credentials.create() + toJSON()."""
        self.user_handle = base64.urlsafe_b64decode(options["user"]["id"] + "==")
        client_data = self._client_data(kind, challenge or options["challenge"], origin)
        attested = (
            bytes(16)  # AAGUID (all zero, like many "none" attestations)
            + struct.pack(">H", len(self.credential_id))
            + self.credential_id
            + self._cose_public_key()
        )
        auth_data = self._authenticator_data(
            rp_id or options["rp"]["id"], FLAG_UP | FLAG_UV | FLAG_AT, self.sign_count, attested
        )
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {
            "id": self.id,
            "rawId": self.id,
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(client_data),
                "attestationObject": b64url(attestation),
                "transports": ["usb", "nfc"],
            },
            "authenticatorAttachment": "cross-platform",
            "clientExtensionResults": {},
        }

    def get(
        self,
        options: dict,
        *,
        origin: str | None = None,
        rp_id: str | None = None,
        challenge: str | None = None,
        counter: int | None = None,
        kind: str = "webauthn.get",
    ) -> dict:
        """navigator.credentials.get() + toJSON()."""
        if counter is None:
            self.sign_count += self.increment
            counter = self.sign_count
        client_data = self._client_data(kind, challenge or options["challenge"], origin)
        auth_data = self._authenticator_data(rp_id or options["rpId"], FLAG_UP | FLAG_UV, counter)
        signature = self.private_key.sign(
            auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256())
        )
        response = {
            "clientDataJSON": b64url(client_data),
            "authenticatorData": b64url(auth_data),
            "signature": b64url(signature),
        }
        if self.user_handle is not None:
            response["userHandle"] = b64url(self.user_handle)
        return {
            "id": self.id,
            "rawId": self.id,
            "type": "public-key",
            "response": response,
            "authenticatorAttachment": "cross-platform",
            "clientExtensionResults": {},
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _code(response) -> str:
    return response.json()["error"]["code"]


def _events(db, user_id, action):
    db.expire_all()
    return db.scalars(
        select(AuditEvent)
        .where(AuditEvent.actor_user_id == user_id, AuditEvent.action == action)
        .order_by(AuditEvent.created_at)
    ).all()


def register_key(client, authenticator=None, name="Blue key") -> tuple[SoftAuthenticator, dict]:
    authenticator = authenticator or SoftAuthenticator()
    options = client.post(f"{API}/register/options", json={"password": PASSWORD})
    assert options.status_code == 200, options.text
    credential = authenticator.create(options.json())
    verified = client.post(f"{API}/register/verify", json={"credential": credential, "name": name})
    assert verified.status_code == 200, verified.text
    return authenticator, verified.json()


def authenticate(client, authenticator, **kwargs):
    options = client.post(f"{API}/authenticate/options")
    assert options.status_code == 200, options.text
    return client.post(
        f"{API}/authenticate/verify",
        json={"credential": authenticator.get(options.json(), **kwargs)},
    )


def sign_in_with_key(make_client, user, authenticator):
    client = make_client()
    login = login_password_only(client, user)
    assert login.status_code == 200 and login.json()["mfa"]["pending"] is True
    assert login.json()["mfa"]["methods"] == ["webauthn"]
    verified = authenticate(client, authenticator)
    assert verified.status_code == 200, verified.text
    return client


def _session_of(db, user):
    db.expire_all()
    return db.scalar(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.created_at.desc())
        .limit(1)
    )


# ---------------------------------------------------------------------------
# Relying Party configuration (no database)
# ---------------------------------------------------------------------------


def test_relying_party_defaults_and_derivation():
    dev = webauthn_service.relying_party(make_settings())
    assert dev.rp_id == "localhost"
    assert dev.origins == ("http://localhost:5173", "http://127.0.0.1:5173")
    assert dev.rp_name == "MediDesk AI"

    public = webauthn_service.relying_party(
        make_settings(public_base_url="https://opd.hospital.lan/")
    )
    assert public.rp_id == "opd.hospital.lan" and public.origins == ("https://opd.hospital.lan",)

    with_port = webauthn_service.relying_party(
        make_settings(public_base_url="https://opd.hospital.lan:8443")
    )
    assert with_port.origins == ("https://opd.hospital.lan:8443",)

    explicit = webauthn_service.relying_party(
        make_settings(
            webauthn_rp_id="hospital.lan",
            webauthn_origins="https://opd.hospital.lan, https://ward.hospital.lan",
            public_base_url="https://ignored.example",
            webauthn_rp_name="Test OPD",
        )
    )
    assert explicit.rp_id == "hospital.lan" and explicit.rp_name == "Test OPD"
    assert explicit.origins == ("https://opd.hospital.lan", "https://ward.hospital.lan")

    only_rp = webauthn_service.relying_party(make_settings(webauthn_rp_id="opd.hospital.lan"))
    assert only_rp.origins == ("https://opd.hospital.lan",)

    # A LAN IP address (for patient phones) can never be an RP ID: development defaults.
    ip = webauthn_service.relying_party(make_settings(public_base_url="http://192.168.1.20:5173"))
    assert ip.rp_id == "localhost"


@pytest.mark.parametrize(
    "overrides",
    [
        {},  # nothing set: must not fall back to localhost
        {"public_base_url": "http://opd.hospital.lan"},  # not https
        {"public_base_url": "https://10.0.0.5"},  # IP address
        {"webauthn_rp_id": "localhost", "webauthn_origins": "https://localhost"},
        {"webauthn_rp_id": "hospital.lan", "webauthn_origins": "https://evil.example"},
        {"webauthn_rp_id": "opd.hospital.lan", "webauthn_origins": "http://opd.hospital.lan"},
    ],
)
def test_production_refuses_unsafe_relying_party(overrides):
    settings = make_settings(**overrides).model_copy(update={"app_env": "production"})
    with pytest.raises(HTTPException) as caught:
        webauthn_service.relying_party(settings)
    assert caught.value.status_code == 503
    assert caught.value.detail["code"] == "webauthn_not_configured"


def test_production_accepts_https_configuration():
    settings = make_settings(public_base_url="https://opd.hospital.lan").model_copy(
        update={"app_env": "production"}
    )
    assert webauthn_service.relying_party(settings).rp_id == "opd.hospital.lan"
    settings = make_settings(
        webauthn_rp_id="hospital.lan", webauthn_origins="https://opd.hospital.lan"
    ).model_copy(update={"app_env": "production"})
    assert webauthn_service.relying_party(settings).origins == ("https://opd.hospital.lan",)


def test_production_misconfiguration_returns_503(db, facility, make_client, db_app, db_settings):
    from app.core.config import get_settings

    client = make_client(facility.clinician)
    production = db_settings.model_copy(update={"app_env": "production"})
    db_app.dependency_overrides[get_settings] = lambda: production
    for path, body in (
        ("/register/options", {"password": PASSWORD}),
        ("/register/verify", {"credential": {}}),
        ("/authenticate/options", None),
        ("/authenticate/verify", {"credential": {}}),
    ):
        response = client.post(f"{API}{path}", **({"json": body} if body else {}))
        assert response.status_code == 503, path
        assert _code(response) == "webauthn_not_configured"
    # Listing keys still works (no ceremony).
    assert client.get(f"{API}/credentials").status_code == 200


# ---------------------------------------------------------------------------
# Registration and sign-in
# ---------------------------------------------------------------------------


def test_register_then_sign_in_with_the_key(db, facility, make_client, db_settings):
    user = facility.clinician
    client = make_client(user)
    me = client.get("/api/v1/auth/me").json()
    assert me["mfa"]["methods"] == [] and me["mfa"]["enabled"] is False

    wrong = client.post(f"{API}/register/options", json={"password": "not-my-password"})
    assert wrong.status_code == 400 and _code(wrong) == "wrong_password"

    options = client.post(f"{API}/register/options", json={"password": PASSWORD})
    assert options.status_code == 200, options.text
    body = options.json()
    assert body["rp"] == {"name": "MediDesk AI", "id": "localhost"}
    assert body["user"]["name"] == user.username
    assert body["attestation"] == "none"
    assert body["authenticatorSelection"]["residentKey"] == "preferred"
    assert body["authenticatorSelection"]["userVerification"] == "preferred"
    assert body["excludeCredentials"] == []
    assert len(base64.urlsafe_b64decode(body["challenge"] + "==")) == 32

    other_session = make_client(user)  # opened before the second step existed
    authenticator = SoftAuthenticator()
    verified = client.post(
        f"{API}/register/verify",
        json={"credential": authenticator.create(body), "name": "  Blue\nYubiKey  "},
    )
    assert verified.status_code == 200, verified.text
    key = verified.json()
    assert key["name"] == "Blue YubiKey" and key["created_at"] and key["last_used_at"] is None
    assert key["me"]["mfa"]["methods"] == ["webauthn"] and key["me"]["mfa"]["enabled"] is True
    assert key["me"]["session"]["mfa_verified_at"]
    assert other_session.get("/api/v1/auth/me").status_code == 401
    listed = client.get(f"{API}/credentials").json()["items"]
    assert [k["id"] for k in listed] == [key["id"]]
    assert set(listed[0]) == {"id", "name", "created_at", "last_used_at"}

    db.expire_all()
    stored = db.scalar(select(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id))
    assert stored.credential_id == authenticator.id
    assert stored.sign_count == 0 and stored.transports == ["nfc", "usb"]
    # A second registration excludes the existing key.
    again = client.post(f"{API}/register/options", json={"password": PASSWORD}).json()
    assert [c["id"] for c in again["excludeCredentials"]] == [authenticator.id]

    # Sign in: password, then the key.
    second = make_client()
    login = login_password_only(second, user)
    assert login.json()["mfa"]["pending"] is True
    blocked = second.get("/api/v1/reviews")
    assert blocked.status_code == 401 and _code(blocked) == "mfa_pending"
    blocked = second.post(f"{API}/register/options", json={"password": PASSWORD})
    assert blocked.status_code == 401 and _code(blocked) == "mfa_pending"
    request_options = second.post(f"{API}/authenticate/options")
    assert request_options.status_code == 200
    request_body = request_options.json()
    assert request_body["rpId"] == "localhost"
    assert request_body["userVerification"] == "preferred"
    assert [c["id"] for c in request_body["allowCredentials"]] == [authenticator.id]
    ok = second.post(
        f"{API}/authenticate/verify", json={"credential": authenticator.get(request_body)}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["mfa"]["pending"] is False and ok.json()["session"]["mfa_verified_at"]
    assert second.get("/api/v1/reviews").status_code == 200

    db.expire_all()
    stored = db.get(WebAuthnCredential, stored.id)
    assert stored.sign_count == 1 and stored.last_used_at is not None
    [event] = _events(db, user.id, "auth.webauthn_verified")
    assert event.details == {"key_id": key["id"], "name": "Blue YubiKey", "context": "sign_in"}
    [registered] = _events(db, user.id, "auth.webauthn_registered")
    assert registered.details == {"key_id": key["id"], "name": "Blue YubiKey", "keys": 1}

    # No secrets in the audit trail: credential id, public key, challenges, signatures.
    everything = json.dumps(
        [
            e.details
            for e in db.scalars(select(AuditEvent).where(AuditEvent.actor_user_id == user.id))
        ]
    )
    for secret in (
        authenticator.id,
        body["challenge"],
        request_body["challenge"],
        b64url(stored.public_key),
    ):
        assert secret not in everything


def test_alert_station_can_finish_sign_in_with_a_key(db, facility, make_client):
    user = facility.clinician  # alert responder
    authenticator, _ = register_key(make_client(user))
    station = make_client()
    login = login_password_only(station, user, alert_station=True)
    assert login.status_code == 200 and login.json()["mfa"]["pending"] is True
    assert authenticate(station, authenticator).status_code == 200
    assert station.get("/api/v1/alerts/summary").status_code == 200


def test_step_up_with_key_then_approval_needs_no_code(db, facility, make_client, db_settings):
    from tests.report_helpers import make_submitted_encounter

    user = facility.clinician
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    authenticator, _ = register_key(make_client(user))
    client = sign_in_with_key(make_client, user, authenticator)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review").json()

    session = _session_of(db, user)
    session.mfa_verified_at = utcnow() - timedelta(minutes=db_settings.approval_mfa_minutes + 1)
    session.authenticated_at = utcnow() - timedelta(hours=1)
    db.commit()
    body = {
        "version_id": review["report"]["current_version"]["id"],
        "identity_confirmed": True,
        "content_checked": True,
    }
    refused = client.post(f"/api/v1/reports/{report.id}/approve", json=body)
    assert refused.status_code == 403 and _code(refused) == "mfa_step_up_required"

    stepped = authenticate(client, authenticator)
    assert stepped.status_code == 200, stepped.text
    db.expire_all()
    session = db.get(UserSession, session.id)
    assert utcnow() - session.mfa_verified_at < timedelta(minutes=1)
    assert utcnow() - session.authenticated_at < timedelta(minutes=1)
    assert _events(db, user.id, "auth.webauthn_verified")[-1].details["context"] == "step_up"

    approved = client.post(f"/api/v1/reports/{report.id}/approve", json=body)
    assert approved.status_code == 200, approved.text
    from app.models import ClinicalReview

    db.expire_all()
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert decision.mfa_verified is True


def test_reauthenticate_with_keys_only_needs_just_the_password(db, facility, make_client):
    user = facility.clinician
    authenticator, _ = register_key(make_client(user))
    client = sign_in_with_key(make_client, user, authenticator)
    session = _session_of(db, user)
    old = utcnow() - timedelta(hours=1)
    session.mfa_verified_at = old
    session.authenticated_at = old
    db.commit()
    ok = client.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD})
    assert ok.status_code == 200, ok.text
    db.expire_all()
    session = db.get(UserSession, session.id)
    # The password refreshes authenticated_at; only the key counts as the second step.
    assert utcnow() - session.authenticated_at < timedelta(minutes=1)
    assert session.mfa_verified_at < utcnow() - timedelta(minutes=30)


# ---------------------------------------------------------------------------
# Refusals (each counts like a wrong code)
# ---------------------------------------------------------------------------


def _expect_refused(db, user, response, reason):
    assert response.status_code == 400, response.text
    expected = "webauthn_challenge_expired" if reason == "challenge" else "webauthn_invalid"
    assert _code(response) == expected
    event = _events(db, user.id, "auth.webauthn_failed")[-1]
    assert event.details["reason"] == reason
    assert set(event.details) == {"reason", "username", "username_fp", "client_fp", "context"}


def test_refused_origin_rp_id_and_challenge_reuse(db, facility, make_client):
    user = facility.clinician
    client = make_client(user)
    authenticator, _ = register_key(client)
    options = client.post(f"{API}/authenticate/options").json()

    wrong_origin = authenticator.get(options, origin="https://evil.example")
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": wrong_origin}),
        "invalid_response",
    )
    # The challenge was used up by the refused attempt.
    reused = authenticator.get(options)
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": reused}),
        "challenge",
    )

    options = client.post(f"{API}/authenticate/options").json()
    wrong_rp = authenticator.get(options, rp_id="evil.example")
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": wrong_rp}),
        "invalid_response",
    )

    # A challenge older than 5 minutes is refused.
    options = client.post(f"{API}/authenticate/options").json()
    session = _session_of(db, user)
    session.webauthn_expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    expired = authenticator.get(options)
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": expired}),
        "challenge",
    )
    failures = _events(db, user.id, "auth.webauthn_failed")
    assert {f.details["context"] for f in failures} == {"step_up"}
    # A good assertion still works (4 failures: under the limit).
    assert authenticate(client, authenticator).status_code == 200


def test_refused_purpose_unknown_and_foreign_credentials_and_cloned_key(db, facility, make_client):
    user = facility.clinician
    client = make_client(user)
    authenticator, _ = register_key(client)

    # Wrong purpose: registration options, then an authentication answer.
    register_options = client.post(f"{API}/register/options", json={"password": PASSWORD}).json()
    wrong_purpose = authenticator.get(
        {"rpId": "localhost", "challenge": register_options["challenge"]}
    )
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": wrong_purpose}),
        "challenge",
    )

    # Unknown credential (never registered).
    options = client.post(f"{API}/authenticate/options").json()
    stranger = SoftAuthenticator()
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": stranger.get(options)}),
        "unknown_credential",
    )

    # Another user's key.
    other_client = make_client(facility.approver)
    other_key, _ = register_key(other_client)
    options = client.post(f"{API}/authenticate/options").json()
    foreign = other_key.get(options)
    foreign["response"].pop("userHandle")
    _expect_refused(
        db,
        user,
        client.post(f"{API}/authenticate/verify", json={"credential": foreign}),
        "unknown_credential",
    )

    # Sign-count regression (cloned key): counter 5 accepted, then 3 refused.
    options = client.post(f"{API}/authenticate/options").json()
    ok = client.post(
        f"{API}/authenticate/verify", json={"credential": authenticator.get(options, counter=5)}
    )
    assert ok.status_code == 200, ok.text
    options = client.post(f"{API}/authenticate/options").json()
    _expect_refused(
        db,
        user,
        client.post(
            f"{API}/authenticate/verify",
            json={"credential": authenticator.get(options, counter=3)},
        ),
        "sign_count",
    )
    db.expire_all()
    assert (
        db.scalar(
            select(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id)
        ).sign_count
        == 5
    )


def test_counter_zero_keys_are_accepted(db, facility, make_client):
    """Many passkeys always report 0: both counts 0 is not a regression."""
    user = facility.clinician
    client = make_client(user)
    authenticator, _ = register_key(client, SoftAuthenticator(increment=0))
    assert authenticate(client, authenticator).status_code == 200
    assert authenticate(client, authenticator).status_code == 200


def test_registration_refusals(db, facility, make_client):
    user = facility.clinician
    client = make_client(user)
    authenticator = SoftAuthenticator()
    options = client.post(f"{API}/register/options", json={"password": PASSWORD}).json()
    bad = authenticator.create(options, origin="https://evil.example")
    response = client.post(f"{API}/register/verify", json={"credential": bad, "name": "x"})
    _expect_refused(db, user, response, "invalid_response")
    assert _events(db, user.id, "auth.webauthn_failed")[-1].details["context"] == "register"
    # Challenge used up; garbage never causes a server error.
    again = client.post(
        f"{API}/register/verify", json={"credential": authenticator.create(options)}
    )
    _expect_refused(db, user, again, "challenge")
    options = client.post(f"{API}/register/options", json={"password": PASSWORD}).json()
    garbage = client.post(
        f"{API}/register/verify", json={"credential": {"id": "%%%", "response": "x"}}
    )
    _expect_refused(db, user, garbage, "invalid_response")
    db.expire_all()
    assert (
        db.scalar(select(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id)) is None
    )


def test_failures_count_towards_the_sign_in_lockout(db, facility, make_client):
    user = facility.clinician
    authenticator, _ = register_key(make_client(user))
    client = make_client()
    login_password_only(client, user)
    for _ in range(4):
        options = client.post(f"{API}/authenticate/options").json()
        bad = authenticator.get(options, origin="https://evil.example")
        response = client.post(f"{API}/authenticate/verify", json={"credential": bad})
        assert response.status_code == 400 and _code(response) == "webauthn_invalid"
    options = client.post(f"{API}/authenticate/options").json()
    fifth = client.post(
        f"{API}/authenticate/verify",
        json={"credential": authenticator.get(options, origin="https://evil.example")},
    )
    assert fifth.status_code == 429
    # The pending sign-in ended; signing in again is locked for the window.
    assert client.get("/api/v1/auth/me").status_code == 401
    assert login_password_only(make_client(), user).status_code == 429
    events = _events(db, user.id, "auth.webauthn_failed")
    assert len(events) == 5 and {e.details["context"] for e in events} == {"sign_in"}


def test_key_and_code_failures_add_up(db, facility, make_client, db_settings):
    user = facility.clinician
    authenticator, _ = register_key(make_client(user))
    secret, _ = enable_mfa(db, user, db_settings)
    client = make_client()
    login = login_password_only(client, user)
    assert login.json()["mfa"]["methods"] == ["totp", "webauthn"]
    for _ in range(3):
        assert client.post("/api/v1/auth/mfa/verify", json={"code": "000000"}).status_code == 400
    options = client.post(f"{API}/authenticate/options").json()
    bad = authenticator.get(options, rp_id="evil.example")
    assert client.post(f"{API}/authenticate/verify", json={"credential": bad}).status_code == 400
    # Fifth failure (a wrong code) locks, even though the right code would be valid.
    assert client.post("/api/v1/auth/mfa/verify", json={"code": "111111"}).status_code == 429
    assert login_password_only(make_client(), user).status_code == 429
    assert code_for(secret)  # TOTP stays configured


# ---------------------------------------------------------------------------
# Limits, removal, admin reset, Facility requirement
# ---------------------------------------------------------------------------


def test_five_key_limit(db, facility, make_client):
    client = make_client(facility.clinician)
    for _ in range(webauthn_service.MAX_KEYS_PER_USER):
        register_key(client, name="")
    names = [k["name"] for k in client.get(f"{API}/credentials").json()["items"]]
    assert names == [f"Security key {n}" for n in range(1, 6)]
    refused = client.post(f"{API}/register/options", json={"password": PASSWORD})
    assert refused.status_code == 409 and _code(refused) == "too_many_keys"
    verify = client.post(f"{API}/register/verify", json={"credential": {}})
    assert verify.status_code == 409 and _code(verify) == "too_many_keys"


def test_removal_rules(db, facility, make_client, db_settings):
    facility.clinic.mfa_required = True
    db.commit()
    user = facility.clinician
    client = make_client(user)
    _, first = register_key(client, name="First")
    refused = client.post(f"{API}/credentials/{first['id']}/remove", json={"password": PASSWORD})
    assert refused.status_code == 409 and _code(refused) == "mfa_required_by_facility"

    _, second = register_key(client, name="Second")
    wrong = client.post(f"{API}/credentials/{first['id']}/remove", json={"password": "nope"})
    assert wrong.status_code == 400 and _code(wrong) == "wrong_password"
    removed = client.post(f"{API}/credentials/{first['id']}/remove", json={"password": PASSWORD})
    assert removed.status_code == 204
    assert [k["id"] for k in client.get(f"{API}/credentials").json()["items"]] == [second["id"]]
    [event] = _events(db, user.id, "auth.webauthn_removed")
    assert event.details == {"key_id": first["id"], "name": "First", "keys": 1}

    # Another user's key: 404 (never confirm it exists).
    _, foreign = register_key(make_client(facility.approver))
    other = client.post(f"{API}/credentials/{foreign['id']}/remove", json={"password": PASSWORD})
    assert other.status_code == 404

    # With TOTP on as well, the last key can go (one method remains) ...
    secret, _ = enable_mfa(db, user, db_settings)
    gone = client.post(f"{API}/credentials/{second['id']}/remove", json={"password": PASSWORD})
    assert gone.status_code == 204
    me = client.get("/api/v1/auth/me").json()
    assert me["mfa"]["methods"] == ["totp"] and me["mfa"]["enrollment_required"] is False
    # ... and TOTP can be turned off while a key remains, but not as the last method.
    register_key(client, name="Third")
    off = client.post(
        "/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": code_for(secret)}
    )
    assert off.status_code == 200, off.text
    assert off.json()["mfa"]["methods"] == ["webauthn"]


def test_removing_the_last_key_when_not_required(db, facility, make_client):
    user = facility.staff
    client = make_client(user)
    _, key = register_key(client)
    assert (
        client.post(
            f"{API}/credentials/{key['id']}/remove", json={"password": PASSWORD}
        ).status_code
        == 204
    )
    me = client.get("/api/v1/auth/me").json()
    assert me["mfa"]["enabled"] is False and me["mfa"]["methods"] == []
    assert me["session"]["mfa_verified_at"] is None
    assert login_password_only(make_client(), user).json()["mfa"]["pending"] is False
    no_keys = client.post(f"{API}/authenticate/options")
    assert no_keys.status_code == 404 and _code(no_keys) == "no_keys"


def test_admin_reset_deletes_keys(db, facility, make_client, db_settings):
    user = facility.clinician
    user_client = make_client(user)
    register_key(user_client)
    register_key(user_client)
    enable_mfa(db, user, db_settings)
    admin = make_client(facility.admin)
    listed = admin.get("/api/v1/users?page_size=100").json()["items"]
    assert next(u for u in listed if u["id"] == str(user.id))["mfa_enabled"] is True

    reset = admin.post(f"/api/v1/users/{user.id}/mfa/reset")
    assert reset.status_code == 200 and reset.json()["mfa_enabled"] is False
    db.expire_all()
    assert (
        db.scalars(select(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id)).all()
        == []
    )
    assert db.get(User, user.id).mfa_enabled_at is None
    assert user_client.get("/api/v1/auth/me").status_code == 401
    [event] = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "user.mfa_reset", AuditEvent.target_id == str(user.id)
        )
    ).all()
    assert event.details == {"was_enabled": True, "keys_removed": 2}
    after = login_password_only(make_client(), user)
    assert after.status_code == 200 and after.json()["mfa"]["pending"] is False


def test_user_list_counts_a_key_as_two_step(db, facility, make_client):
    register_key(make_client(facility.staff))
    listed = make_client(facility.admin).get("/api/v1/users?page_size=100").json()["items"]
    assert next(u for u in listed if u["id"] == str(facility.staff.id))["mfa_enabled"] is True


def test_facility_requirement_satisfied_by_a_key_alone(db, facility, make_client):
    facility.clinic.mfa_required = True
    plain = make_user(
        db, facility.clinic, [CLINICIAN], department_ids=[str(facility.department.id)]
    )
    db.commit()
    client = make_client(plain)
    me = client.get("/api/v1/auth/me").json()
    assert me["mfa"]["enrollment_required"] is True
    blocked = client.get("/api/v1/reviews")
    assert blocked.status_code == 403 and _code(blocked) == "mfa_enrollment_required"
    # Key management is open to users who must enrol.
    assert client.get(f"{API}/credentials").status_code == 200
    _, key = register_key(client)
    assert key["me"]["mfa"]["enrollment_required"] is False
    assert client.get("/api/v1/reviews").status_code == 200
    assert mfa.is_enabled(db.get(User, plain.id), db) is True


def test_adding_a_method_needs_a_fresh_second_step(db, facility, make_client, db_settings):
    """A stale (unattended) session of a two-step user cannot add a key or an authenticator app
    with the password alone; right after the second step it can."""
    from tests.mfa_helpers import sign_in_with_mfa

    user = make_user(db, facility.clinic, [CLINICIAN])
    db.commit()
    secret, _codes = enable_mfa(db, user, db_settings)
    client = sign_in_with_mfa(make_client, user, secret)
    session = _session_of(db, user)
    session.mfa_verified_at = utcnow() - timedelta(minutes=db_settings.approval_mfa_minutes + 1)
    db.commit()

    refused = client.post("/api/v1/auth/webauthn/register/options", json={"password": PASSWORD})
    assert refused.status_code == 403 and _code(refused) == "mfa_step_up_required"

    session = _session_of(db, user)
    session.mfa_verified_at = utcnow()
    db.commit()
    allowed = client.post("/api/v1/auth/webauthn/register/options", json={"password": PASSWORD})
    assert allowed.status_code == 200, allowed.text
