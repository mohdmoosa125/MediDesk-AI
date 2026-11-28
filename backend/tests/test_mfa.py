"""Two-step sign-in (TOTP, RFC 6238): algorithm, encryption, enrollment, sign-in, lockout,
Facility enforcement, admin reset. Synthetic users only."""

import hashlib
import logging
import re
import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import AuditEvent, User, UserSession
from app.models.constants import CLINICIAN
from app.services import mfa
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.factories import PASSWORD, make_facility, make_user
from tests.mfa_helpers import code_for, enable_mfa, login_password_only, sign_in_with_mfa

RFC_SHA1_KEY = b"12345678901234567890"
RFC_SHA256_KEY = b"12345678901234567890123456789012"
RFC_SHA512_KEY = b"1234567890123456789012345678901234567890123456789012345678901234"


def _events(db, user_id, action):
    db.expire_all()
    return db.scalars(
        select(AuditEvent).where(AuditEvent.actor_user_id == user_id, AuditEvent.action == action)
    ).all()


def _error_code(response):
    return response.json()["error"]["code"]


# ---------------------------------------------------------------------------
# Algorithm (no database)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("timestamp", "sha1", "sha256", "sha512"),
    [
        (59, "94287082", "46119246", "90693936"),
        (1111111109, "07081804", "68084774", "25091201"),
        (1111111111, "14050471", "67062674", "99943326"),
        (1234567890, "89005924", "91819424", "93441116"),
        (2000000000, "69279037", "90698825", "38618901"),
        (20000000000, "65353130", "77737706", "47863826"),
    ],
)
def test_rfc6238_test_vectors(timestamp, sha1, sha256, sha512):
    assert mfa.totp(RFC_SHA1_KEY, timestamp, digits=8) == sha1
    assert mfa.totp(RFC_SHA256_KEY, timestamp, digits=8, digest=hashlib.sha256) == sha256
    assert mfa.totp(RFC_SHA512_KEY, timestamp, digits=8, digest=hashlib.sha512) == sha512


def test_rfc4226_hotp_vectors():
    expected = ["755224", "287082", "359152", "969429", "338314", "254676", "287922"]
    assert [mfa.hotp(RFC_SHA1_KEY, counter) for counter in range(7)] == expected


def test_window_replay_and_format():
    secret = mfa.new_secret()
    assert re.fullmatch(r"[A-Z2-7]{32}", secret)  # 20 bytes, base32, no padding
    key = mfa._secret_bytes(secret)
    now = 1_800_000_015.0
    step = mfa.time_step(now)

    assert mfa.matching_step(secret, mfa.totp(key, now), timestamp=now) == step
    assert mfa.matching_step(secret, mfa.totp(key, now - 30), timestamp=now) == step - 1
    assert mfa.matching_step(secret, mfa.totp(key, now + 30), timestamp=now) == step + 1
    assert mfa.matching_step(secret, mfa.totp(key, now - 60), timestamp=now) is None
    assert mfa.matching_step(secret, mfa.totp(key, now + 60), timestamp=now) is None
    # Replay: the same or an older step is refused once used.
    code = mfa.totp(key, now)
    assert mfa.matching_step(secret, code, timestamp=now, last_used_step=step) is None
    assert mfa.matching_step(secret, code, timestamp=now, last_used_step=step - 1) == step
    for bad in ("", "12345", "1234567", "abcdef", "١٢٣٤٥٦"):
        assert mfa.matching_step(secret, bad, timestamp=now) is None


def test_otpauth_uri():
    uri = mfa.otpauth_uri("JBSWY3DPEHPK3PXP", "doctor.demo", "MediDesk AI")
    assert uri.startswith("otpauth://totp/MediDesk%20AI:doctor.demo?")
    assert "secret=JBSWY3DPEHPK3PXP" in uri
    assert "issuer=MediDesk%20AI" in uri
    assert "algorithm=SHA1" in uri and "digits=6" in uri and "period=30" in uri


def test_recovery_codes_format_and_normalisation():
    codes = mfa.new_recovery_codes()
    assert len(codes) == 8 and len(set(codes)) == 8
    assert all(re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", c) for c in codes)
    assert mfa.normalize_recovery_code(" acde-fghj ") == "ACDE-FGHJ"
    assert mfa.normalize_recovery_code("ACDEFGHJ") == "ACDE-FGHJ"
    assert mfa.normalize_recovery_code("ACD") is None
    assert mfa.hash_recovery_code("ACDE-FGHJ") == hashlib.sha256(b"ACDE-FGHJ").hexdigest()


def test_secret_encryption_keys():
    secret = mfa.new_secret()
    dev = make_settings()  # no SESSION_SECRET: fixed development key
    session_based = make_settings(session_secret="s" * 40)
    explicit = make_settings(mfa_encryption_key="k" * 44)

    for settings in (dev, session_based, explicit):
        token = mfa.encrypt_secret(secret, settings)
        assert secret not in token
        assert mfa.decrypt_secret(token, settings) == secret
    # Different key material cannot decrypt (503, never a crash or a leak).
    token = mfa.encrypt_secret(secret, explicit)
    with pytest.raises(HTTPException) as caught:
        mfa.decrypt_secret(token, session_based)
    assert caught.value.status_code == 503


def test_production_never_falls_back_to_session_secret():
    settings = make_settings(session_secret="s" * 40).model_copy(update={"app_env": "production"})
    with pytest.raises(RuntimeError):
        mfa.encrypt_secret(mfa.new_secret(), settings)


# ---------------------------------------------------------------------------
# Enrollment
# ---------------------------------------------------------------------------


def test_enrollment_flow(db, facility, make_client, db_settings, caplog):
    caplog.set_level(logging.DEBUG)
    user = facility.clinician
    client = make_client(user)

    me = client.get("/api/v1/auth/me").json()
    assert me["mfa"] == {
        "enabled": False,
        "pending": False,
        "enrollment_required": False,
        "required_by_facility": False,
        "recovery_codes_left": 0,
        "methods": [],
    }
    wrong = client.post("/api/v1/auth/mfa/setup", json={"password": "not-my-password"})
    assert wrong.status_code == 400 and _error_code(wrong) == "wrong_password"
    # Enabling before setup is refused.
    early = client.post("/api/v1/auth/mfa/enable", json={"code": "123456"})
    assert early.status_code == 409 and _error_code(early) == "mfa_setup_required"

    setup = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD})
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")
    assert f":{user.username}?" in setup.json()["otpauth_uri"]
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_secret_encrypted and secret not in stored.mfa_secret_encrypted
    assert stored.mfa_enabled_at is None
    assert client.get("/api/v1/auth/me").json()["mfa"]["enabled"] is False

    bad = client.post("/api/v1/auth/mfa/enable", json={"code": "000000"})
    assert bad.status_code == 400 and _error_code(bad) == "invalid_code"
    assert len(_events(db, user.id, "auth.mfa_failed")) == 1

    other_session = make_client(user)  # signed in before MFA was turned on
    enabled = client.post("/api/v1/auth/mfa/enable", json={"code": code_for(secret)})
    assert enabled.status_code == 200, enabled.text
    codes = enabled.json()["recovery_codes"]
    assert len(codes) == 8
    assert enabled.json()["me"]["mfa"]["enabled"] is True
    assert enabled.json()["me"]["mfa"]["recovery_codes_left"] == 8
    assert enabled.json()["me"]["mfa"]["methods"] == ["totp"]
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_enabled_at is not None
    assert all(c not in str(stored.mfa_recovery_hashes) for c in codes)
    # Other sessions end; this one stays.
    assert other_session.get("/api/v1/auth/me").status_code == 401
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["session"]["mfa_verified_at"]

    # The secret is never shown again and never stored in audit details or logs.
    assert secret not in me.text
    again = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD})
    assert again.status_code == 409 and _error_code(again) == "mfa_already_enabled"
    assert secret not in again.text
    events = db.scalars(select(AuditEvent).where(AuditEvent.actor_user_id == user.id)).all()
    assert {"auth.mfa_setup_started", "auth.mfa_enabled"} <= {e.action for e in events}
    for event in events:
        assert secret not in str(event.details)
        assert all(c not in str(event.details) for c in codes)
    assert secret not in caplog.text
    assert all(c not in caplog.text for c in codes)


def test_disable(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, _codes = enable_mfa(db, user, db_settings)
    client = sign_in_with_mfa(make_client, user, secret)

    wrong_password = client.post(
        "/api/v1/auth/mfa/disable", json={"password": "nope", "code": code_for(secret, 1)}
    )
    assert wrong_password.status_code == 400
    wrong_code = client.post(
        "/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": "000000"}
    )
    assert wrong_code.status_code == 400 and _error_code(wrong_code) == "invalid_code"

    ok = client.post(
        "/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": code_for(secret, 1)}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["mfa"]["enabled"] is False
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_secret_encrypted is None and stored.mfa_recovery_hashes == []
    assert len(_events(db, user.id, "auth.mfa_disabled")) == 1
    not_on = client.post("/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": "123456"})
    assert not_on.status_code == 409 and _error_code(not_on) == "mfa_not_enabled"


def test_disable_refused_when_facility_requires_it(db, facility, make_client, db_settings):
    user = facility.approver
    secret, _ = enable_mfa(db, user, db_settings)
    facility.clinic.mfa_required = True
    db.commit()
    client = sign_in_with_mfa(make_client, user, secret)

    response = client.post(
        "/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": code_for(secret, 1)}
    )
    assert response.status_code == 409
    assert _error_code(response) == "mfa_required_by_facility"


# ---------------------------------------------------------------------------
# Sign-in with the second step
# ---------------------------------------------------------------------------


def test_sign_in_is_pending_until_code(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    client = make_client()

    login = login_password_only(client, user)
    assert login.status_code == 200
    assert login.json()["mfa"]["pending"] is True and login.json()["mfa"]["enabled"] is True
    assert client.get("/api/v1/auth/me").json()["mfa"]["pending"] is True
    # Everything else is closed while the second step is owed.
    for method, path, body in (
        ("get", "/api/v1/reviews", None),
        ("get", "/api/v1/encounters", None),
        ("post", "/api/v1/patients/search", {"query": "Sharma"}),
        ("post", "/api/v1/auth/mfa/setup", {"password": PASSWORD}),
        ("post", "/api/v1/auth/reauthenticate", {"password": PASSWORD}),
        ("post", "/api/v1/auth/change-password", {"current_password": "x", "new_password": "y"}),
    ):
        response = getattr(client, method)(path, **({"json": body} if body else {}))
        assert response.status_code == 401, path
        assert _error_code(response) == "mfa_pending", path

    wrong = client.post("/api/v1/auth/mfa/verify", json={"code": "000000"})
    assert wrong.status_code == 400 and _error_code(wrong) == "invalid_code"
    failed = _events(db, user.id, "auth.mfa_failed")
    assert len(failed) == 1 and failed[0].details["context"] == "sign_in"
    assert "000000" not in str(failed[0].details)

    code = code_for(secret)
    ok = client.post("/api/v1/auth/mfa/verify", json={"code": code})
    assert ok.status_code == 200, ok.text
    assert ok.json()["mfa"]["pending"] is False
    assert client.get("/api/v1/reviews").status_code == 200
    verified = _events(db, user.id, "auth.mfa_verified")
    assert verified[0].details == {"method": "totp", "context": "sign_in"}
    again = client.post("/api/v1/auth/mfa/verify", json={"code": code})
    assert again.status_code == 409 and _error_code(again) == "mfa_not_pending"

    # The same code cannot be replayed for another sign-in.
    second = make_client()
    login_password_only(second, user)
    replay = second.post("/api/v1/auth/mfa/verify", json={"code": code})
    assert replay.status_code == 400


def test_logout_works_while_pending(db, facility, make_client, db_settings):
    enable_mfa(db, facility.clinician, db_settings)
    client = make_client()
    login_password_only(client, facility.clinician)
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_pending_session_expires(db, facility, make_client, db_settings):
    secret, _ = enable_mfa(db, facility.clinician, db_settings)
    client = make_client()
    login_password_only(client, facility.clinician)
    session = db.scalar(
        select(UserSession).where(
            UserSession.user_id == facility.clinician.id, UserSession.mfa_pending.is_(True)
        )
    )
    session.created_at = utcnow() - timedelta(minutes=11)
    db.commit()

    response = client.post("/api/v1/auth/mfa/verify", json={"code": code_for(secret)})
    assert response.status_code == 401
    assert "expired" in response.json()["error"]["message"]


def test_alert_station_sign_in_also_needs_the_code(db, facility, make_client, db_settings):
    secret, _ = enable_mfa(db, facility.staff, db_settings)
    client = make_client()
    login = login_password_only(client, facility.staff, alert_station=True)
    assert login.status_code == 200 and login.json()["mfa"]["pending"] is True
    assert client.get("/api/v1/alerts").status_code == 401
    assert (
        client.post("/api/v1/auth/mfa/verify", json={"code": code_for(secret)}).status_code == 200
    )
    assert client.get("/api/v1/alerts").status_code == 200


def test_recovery_code_is_single_use(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, codes = enable_mfa(db, user, db_settings)

    first = make_client()
    login_password_only(first, user)
    used = codes[0].lower().replace("-", " ")  # typed loosely
    ok = first.post("/api/v1/auth/mfa/verify", json={"code": used})
    assert ok.status_code == 200, ok.text
    assert ok.json()["mfa"]["recovery_codes_left"] == 7
    event = _events(db, user.id, "auth.mfa_verified")[0]
    assert event.details == {"method": "recovery", "context": "sign_in", "recovery_codes_left": 7}
    assert codes[0] not in str(event.details)

    second = make_client()
    login_password_only(second, user)
    reused = second.post("/api/v1/auth/mfa/verify", json={"code": codes[0]})
    assert reused.status_code == 400
    assert second.post("/api/v1/auth/mfa/verify", json={"code": codes[1]}).status_code == 200


def test_mfa_failures_count_towards_the_sign_in_lockout(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    client = make_client()
    login_password_only(client, user)

    for _ in range(4):
        response = client.post("/api/v1/auth/mfa/verify", json={"code": "000000"})
        assert response.status_code == 400
    fifth = client.post("/api/v1/auth/mfa/verify", json={"code": "000000"})
    assert fifth.status_code == 429
    # The pending session ended; signing in again is locked for the window.
    assert client.get("/api/v1/auth/me").status_code == 401
    assert login_password_only(make_client(), user).status_code == 429


def test_password_and_code_failures_add_up(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    for _ in range(3):
        bad = make_client().post(
            "/api/v1/auth/login", json={"username": user.username, "password": "bad"}
        )
        assert bad.status_code == 401
    client = make_client()
    login_password_only(client, user)
    assert client.post("/api/v1/auth/mfa/verify", json={"code": "000000"}).status_code == 400
    # 4 failures so far: a fifth (wrong) code locks; the right code would still be checked
    # first only while under the limit.
    assert client.post("/api/v1/auth/mfa/verify", json={"code": "111111"}).status_code == 429
    assert login_password_only(make_client(), user).status_code == 429


# ---------------------------------------------------------------------------
# Re-authentication
# ---------------------------------------------------------------------------


def test_reauthenticate_needs_the_code_when_mfa_is_on(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    client = sign_in_with_mfa(make_client, user, secret)

    missing = client.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD})
    assert missing.status_code == 422 and _error_code(missing) == "mfa_code_required"
    wrong = client.post(
        "/api/v1/auth/reauthenticate", json={"password": PASSWORD, "code": "000000"}
    )
    assert wrong.status_code == 400 and _error_code(wrong) == "invalid_code"
    session = db.scalar(
        select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
    )
    session.mfa_verified_at = utcnow() - timedelta(hours=1)
    db.commit()

    ok = client.post(
        "/api/v1/auth/reauthenticate", json={"password": PASSWORD, "code": code_for(secret, 1)}
    )
    assert ok.status_code == 200, ok.text
    db.expire_all()
    session = db.get(UserSession, session.id)
    assert utcnow() - session.mfa_verified_at < timedelta(minutes=1)
    assert utcnow() - session.authenticated_at < timedelta(minutes=1)


def test_reauthenticate_without_mfa_is_unchanged(facility, make_client):
    client = make_client(facility.clinician)
    assert (
        client.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD}).status_code == 200
    )
    assert client.post("/api/v1/auth/reauthenticate", json={"password": "x"}).status_code == 401


# ---------------------------------------------------------------------------
# Facility requirement
# ---------------------------------------------------------------------------


def test_facility_requirement_forces_enrollment(db, facility, make_client, db_settings):
    facility.clinic.mfa_required = True
    db.commit()
    admin = make_client(facility.admin)
    approver = make_client(facility.approver)

    me = admin.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["mfa"]["enrollment_required"] is True
    blocked = admin.get("/api/v1/users")
    assert blocked.status_code == 403 and _error_code(blocked) == "mfa_enrollment_required"
    assert _error_code(approver.get("/api/v1/reviews")) == "mfa_enrollment_required"
    reauth = approver.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD})
    assert reauth.status_code == 403
    # Allowed paths: password change (reaches the handler) and enrollment.
    change = admin.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong", "new_password": "Another-Pass-2026"},
    )
    assert change.status_code == 400
    # Every clinician is covered (any clinician can approve reports).
    blocked = make_client(facility.clinician).get("/api/v1/reviews")
    assert blocked.status_code == 403 and _error_code(blocked) == "mfa_enrollment_required"
    # Users the rule does not cover keep working.
    assert make_client(facility.staff).get("/api/v1/encounters").status_code == 200

    setup = admin.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD})
    assert setup.status_code == 200
    enabled = admin.post("/api/v1/auth/mfa/enable", json={"code": code_for(setup.json()["secret"])})
    assert enabled.status_code == 200
    assert enabled.json()["me"]["mfa"]["enrollment_required"] is False
    assert admin.get("/api/v1/users").status_code == 200


def test_unconfirmed_setup_is_not_a_method(db, facility, make_client, db_settings):
    """A started but never confirmed authenticator-app set-up neither turns two-step sign-in
    on nor accepts codes (e.g. for approval step-up)."""
    user = facility.clinician
    client = make_client(user)
    setup = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD})
    assert setup.status_code == 200
    db.expire_all()
    stored = db.get(User, user.id)
    assert mfa.is_enabled(stored, db) is False and mfa.methods(stored, db) == []
    assert mfa.check_code(db, stored, code_for(setup.json()["secret"]), db_settings) is None
    db.rollback()


def test_record_failure_only_takes_failure_actions(db, facility, db_settings):
    client = mfa.ClientInfo.build("198.51.100.77", db_settings)
    with pytest.raises(ValueError):
        mfa.record_failure(db, facility.clinician, "sign_in", client, action="auth.sign_in")
    mfa.record_failure(
        db,
        facility.clinician,
        "sign_in",
        client,
        action="auth.webauthn_failed",
        extra={"reason": "invalid_response"},
    )
    db.commit()
    assert mfa.failure_counts(db, facility.clinician.username, client, db_settings) == (1, 1)


def test_must_change_password_still_applies(db, facility, make_client):
    user = make_user(db, facility.clinic, ["registration_staff"], must_change_password=True)
    db.commit()
    client = make_client(user)
    assert client.get("/api/v1/encounters").status_code == 403


# ---------------------------------------------------------------------------
# Admin reset
# ---------------------------------------------------------------------------


def test_admin_resets_mfa(db, facility, make_client, db_settings):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    user_client = sign_in_with_mfa(make_client, user, secret)
    admin = make_client(facility.admin)

    listed = admin.get("/api/v1/users?page_size=100").json()["items"]
    assert next(u for u in listed if u["id"] == str(user.id))["mfa_enabled"] is True
    assert next(u for u in listed if u["id"] == str(facility.staff.id))["mfa_enabled"] is False

    response = admin.post(f"/api/v1/users/{user.id}/mfa/reset")
    assert response.status_code == 200, response.text
    assert response.json()["mfa_enabled"] is False
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_secret_encrypted is None and stored.mfa_enabled_at is None
    assert stored.mfa_recovery_hashes == [] and stored.mfa_last_used_step is None
    assert user_client.get("/api/v1/auth/me").status_code == 401  # sessions revoked
    events = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "user.mfa_reset", AuditEvent.target_id == str(user.id)
        )
    ).all()
    assert len(events) == 1 and events[0].actor_user_id == facility.admin.id
    # Password-only sign-in works again.
    after = login_password_only(make_client(), user)
    assert after.status_code == 200 and after.json()["mfa"]["pending"] is False


def test_admin_reset_rules(db, facility, make_client):
    admin = make_client(facility.admin)
    own = admin.post(f"/api/v1/users/{facility.admin.id}/mfa/reset")
    assert own.status_code == 409 and _error_code(own) == "self_reset_not_allowed"
    other = make_facility(db)
    assert admin.post(f"/api/v1/users/{other.clinician.id}/mfa/reset").status_code == 404
    for user in (facility.staff, facility.clinician, facility.tech):
        assert (
            make_client(user).post(f"/api/v1/users/{facility.approver.id}/mfa/reset").status_code
            == 403
        )


def test_every_clinician_is_covered_by_the_facility_requirement(db, facility, make_client):
    facility.clinic.mfa_required = True
    plain = make_user(db, facility.clinic, [CLINICIAN])
    staff = make_user(db, facility.clinic, ["registration_staff"])
    db.commit()
    me = make_client(plain).get("/api/v1/auth/me").json()
    assert me["mfa"]["enrollment_required"] is True
    assert me["mfa"]["required_by_facility"] is True
    other = make_client(staff).get("/api/v1/auth/me").json()
    assert other["mfa"]["required_by_facility"] is False
    # Not covered while the Facility does not require it.
    facility.clinic.mfa_required = False
    db.commit()
    assert make_client(plain).get("/api/v1/auth/me").json()["mfa"]["required_by_facility"] is False


# ---------------------------------------------------------------------------
# Code failures count per username and device (threat model D-3)
# ---------------------------------------------------------------------------


@pytest.fixture
def device_client(db_app):
    """device_client(host, user=None, secret=None) -> client from that address, optionally
    signed in (through both steps when `secret` is given)."""
    from fastapi.testclient import TestClient

    clients = []

    def _make(host: str, user=None, secret: str | None = None, steps_ahead: int = 0):
        test_client = TestClient(
            db_app,
            raise_server_exceptions=False,
            headers={"X-Requested-With": "medidesk"},
            client=(host, 50000),
        )
        test_client.__enter__()
        clients.append(test_client)
        if user is not None:
            assert login_password_only(test_client, user).status_code == 200
            if secret is not None:
                verified = test_client.post(
                    "/api/v1/auth/mfa/verify", json={"code": code_for(secret, steps_ahead)}
                )
                assert verified.status_code == 200, verified.text
        return test_client

    yield _make
    for test_client in clients:
        test_client.__exit__(None, None, None)


def test_code_failures_on_one_device_do_not_lock_other_devices(
    db, facility, device_client, db_settings
):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    stolen = device_client("203.0.113.20", user, secret)
    body = {"password": PASSWORD, "code": "000000"}
    for _ in range(5):
        response = stolen.post("/api/v1/auth/reauthenticate", json=body)
        assert response.status_code == 400 and _error_code(response) == "invalid_code"
    assert stolen.post("/api/v1/auth/reauthenticate", json=body).status_code == 429

    events = _events(db, user.id, "auth.mfa_failed")
    assert len(events) == 5
    fp = mfa.fingerprint("client", "203.0.113.20", db_settings)
    assert {e.details["client_fp"] for e in events} == {fp}
    assert {e.details["context"] for e in events} == {"reauthenticate"}
    assert "203.0.113.20" not in str([e.details for e in events])

    # The doctor's own workstation still signs in through both steps.
    device_client("10.20.0.30", user, secret, steps_ahead=1)
    # The locked device cannot sign in for this user during the window.
    assert login_password_only(device_client("203.0.113.20"), user).status_code == 429


def test_code_checks_are_rate_limited_per_device(db, facility, device_client, db_settings):
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    client = device_client("203.0.113.21", user, secret)
    # 29 failures from this device for other (unknown) usernames, then one wrong code.
    tag = uuid.uuid4().hex[:8]  # audit rows persist between runs: unique names
    for number in range(29):
        failed = client.post(
            "/api/v1/auth/login", json={"username": f"ghost-{tag}-{number}", "password": "bad"}
        )
        assert failed.status_code == 401
    wrong = client.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD, "code": "1"})
    assert wrong.status_code == 400
    limited = client.post(
        "/api/v1/auth/reauthenticate", json={"password": PASSWORD, "code": code_for(secret, 1)}
    )
    assert limited.status_code == 429 and _error_code(limited) == "rate_limited"


def test_approval_code_failure_counts_against_the_requesting_device(
    db, facility, device_client, db_settings
):
    """The step-up check inside report approval sees the device of the request."""
    from app.models import IntakeReport
    from app.services import drafts
    from tests.report_helpers import make_submitted_encounter

    user = facility.clinician
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    secret, _ = enable_mfa(db, user, db_settings)
    client = device_client("203.0.113.22", user, secret)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review")
    assert review.status_code == 200, review.text
    session = db.scalar(
        select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
    )
    session.mfa_verified_at = utcnow() - timedelta(hours=1)
    db.commit()

    response = client.post(
        f"/api/v1/reports/{report.id}/approve",
        json={
            "version_id": review.json()["report"]["current_version"]["id"],
            "identity_confirmed": True,
            "content_checked": True,
            "mfa_code": "000000",
        },
    )
    assert response.status_code == 403
    [event] = _events(db, user.id, "auth.mfa_failed")
    assert event.details["context"] == "approval"
    assert event.details["client_fp"] == mfa.fingerprint("client", "203.0.113.22", db_settings)
    assert event.details["username"] == user.username
