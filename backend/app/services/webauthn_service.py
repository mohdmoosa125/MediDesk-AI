"""Security keys and passkeys (WebAuthn) as a second sign-in factor (design v2 section 8).

- Relying Party: ``WEBAUTHN_RP_ID`` / ``WEBAUTHN_ORIGINS`` when set, else derived from
  ``PUBLIC_BASE_URL`` (host / origin), else (outside production only) ``localhost`` with
  ``http://localhost:5173`` and ``http://127.0.0.1:5173``. Production never falls back to
  localhost: without an https origin the endpoints answer 503 ``webauthn_not_configured``.
- Challenges: 32 random bytes, single use, valid 5 minutes, stored on the sign-in session with
  their purpose ("register" / "authenticate"); taken (cleared) before anything is verified.
- Attestation "none", user verification "preferred", resident keys "preferred" (passkeys).
- Sign-count regressions are refused (cloned key) unless both counts are 0.

Only the public key is stored. Challenges, credentials and signatures never go to logs or
audit details.
"""

import ipaddress
import json
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.core.config import Settings
from app.core.errors import api_error
from app.models import User, UserSession, WebAuthnCredential
from app.services.clock import as_utc, utcnow

logger = logging.getLogger("app.webauthn")

PURPOSE_REGISTER = "register"
PURPOSE_AUTHENTICATE = "authenticate"
CHALLENGE_BYTES = 32
CHALLENGE_MINUTES = 5
MAX_KEYS_PER_USER = 5
NAME_MAX_LENGTH = 80
# Browser hint (milliseconds); the server-side challenge life is what counts.
CEREMONY_TIMEOUT_MS = CHALLENGE_MINUTES * 60 * 1000

DEV_RP_ID = "localhost"
DEV_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")

_KNOWN_TRANSPORTS = {t.value for t in AuthenticatorTransport}


class WebAuthnRefused(Exception):
    """A ceremony that must be refused. ``reason`` is a short category for the audit trail
    (never the credential, challenge or library message)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class RelyingParty:
    rp_id: str
    rp_name: str
    origins: tuple[str, ...]


# ---------------------------------------------------------------------------
# Relying Party configuration
# ---------------------------------------------------------------------------


def _origin_of(url: str) -> tuple[str, str] | None:
    """(origin, host) of an absolute http(s) URL, or None."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    default_port = 443 if parts.scheme == "https" else 80
    try:
        port = parts.port
    except ValueError:
        return None
    netloc = host if port in (None, default_port) else f"{host}:{port}"
    return f"{parts.scheme}://{netloc}", host


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


def _host_matches(host: str, rp_id: str) -> bool:
    return host == rp_id or host.endswith("." + rp_id)


def _not_configured() -> Exception:
    return api_error(
        503,
        "Security keys are not set up on this server yet. Ask the technical administrator.",
        "webauthn_not_configured",
    )


def relying_party(settings: Settings) -> RelyingParty:
    """The Relying Party for this server, or 503 ``webauthn_not_configured``."""
    explicit_origins = [
        o.strip().rstrip("/") for o in settings.webauthn_origins.split(",") if o.strip()
    ]
    rp_id = settings.webauthn_rp_id.strip().lower()

    public = _origin_of(settings.public_base_url) if settings.public_base_url else None
    # An IP address can never be a WebAuthn RP ID (e.g. a LAN address for patient phones).
    if public is not None and _is_ip(public[1]):
        public = None

    origins: list[str]
    if explicit_origins:
        origins = explicit_origins
    elif public is not None:
        origins = [public[0]]
    elif rp_id:
        origins = [f"https://{rp_id}"]
    elif not settings.is_production:
        origins = list(DEV_ORIGINS)
    else:
        origins = []

    if not rp_id:
        if public is not None:
            rp_id = public[1]
        elif explicit_origins:
            first = _origin_of(explicit_origins[0])
            rp_id = first[1] if first else ""
        elif not settings.is_production:
            rp_id = DEV_RP_ID

    if settings.is_production:
        # Never silently use localhost or plain http in production.
        parsed = [_origin_of(o) for o in origins]
        if (
            not rp_id
            or rp_id == DEV_RP_ID
            or _is_ip(rp_id)
            or not parsed
            or any(p is None or not p[0].startswith("https://") for p in parsed)
            or any(not _host_matches(p[1], rp_id) for p in parsed if p is not None)
        ):
            logger.warning(
                "Security keys are unavailable: set WEBAUTHN_RP_ID and WEBAUTHN_ORIGINS "
                "(https) or PUBLIC_BASE_URL."
            )
            raise _not_configured()
    if not rp_id or not origins:
        raise _not_configured()
    return RelyingParty(
        rp_id=rp_id,
        rp_name=settings.webauthn_rp_name or settings.app_name,
        origins=tuple(origins),
    )


# ---------------------------------------------------------------------------
# Keys of a user
# ---------------------------------------------------------------------------


def keys_of(db: Session, user: User) -> list[WebAuthnCredential]:
    return list(
        db.scalars(
            select(WebAuthnCredential)
            .where(WebAuthnCredential.user_id == user.id)
            .order_by(WebAuthnCredential.created_at, WebAuthnCredential.id)
        )
    )


def key_count(db: Session, user: User) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(WebAuthnCredential)
            .where(WebAuthnCredential.user_id == user.id)
        )
        or 0
    )


def key_out(key: WebAuthnCredential) -> dict:
    return {
        "id": str(key.id),
        "name": key.name,
        "created_at": as_utc(key.created_at).isoformat() if key.created_at else None,
        "last_used_at": as_utc(key.last_used_at).isoformat() if key.last_used_at else None,
    }


def get_key(db: Session, user: User, key_id: uuid.UUID) -> WebAuthnCredential | None:
    key = db.get(WebAuthnCredential, key_id)
    if key is None or key.user_id != user.id:
        return None
    return key


def _descriptor(key: WebAuthnCredential) -> PublicKeyCredentialDescriptor:
    transports = [AuthenticatorTransport(t) for t in key.transports or [] if t in _KNOWN_TRANSPORTS]
    return PublicKeyCredentialDescriptor(
        id=base64url_to_bytes(key.credential_id), transports=transports or None
    )


# ---------------------------------------------------------------------------
# Challenges (single use, bound to the session and purpose)
# ---------------------------------------------------------------------------


def _issue_challenge(session: UserSession, purpose: str) -> bytes:
    challenge = secrets.token_bytes(CHALLENGE_BYTES)
    session.webauthn_challenge = bytes_to_base64url(challenge)
    session.webauthn_purpose = purpose
    session.webauthn_expires_at = utcnow() + timedelta(minutes=CHALLENGE_MINUTES)
    return challenge


def take_challenge(db: Session, session: UserSession, purpose: str) -> bytes:
    """Read and clear the session's challenge (row locked, so it is used at most once).
    Raises WebAuthnRefused("challenge") when missing, expired or for another purpose. The
    caller commits (also on failure), so a refused challenge is gone too."""
    locked = db.execute(
        select(UserSession)
        .where(UserSession.id == session.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    stored, stored_purpose, expires_at = (
        locked.webauthn_challenge,
        locked.webauthn_purpose,
        locked.webauthn_expires_at,
    )
    locked.webauthn_challenge = None
    locked.webauthn_purpose = None
    locked.webauthn_expires_at = None
    if (
        not stored
        or stored_purpose != purpose
        or expires_at is None
        or as_utc(expires_at) <= utcnow()
    ):
        raise WebAuthnRefused("challenge")
    return base64url_to_bytes(stored)


def _options_dict(options) -> dict:
    return json.loads(options_to_json(options))


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def registration_options(db: Session, user: User, session: UserSession, rp: RelyingParty) -> dict:
    existing = keys_of(db, user)
    challenge = _issue_challenge(session, PURPOSE_REGISTER)
    options = generate_registration_options(
        rp_id=rp.rp_id,
        rp_name=rp.rp_name,
        # Opaque user handle (the account id), never a name or number of a patient.
        user_id=user.id.bytes,
        user_name=user.username,
        user_display_name=user.full_name or user.username,
        challenge=challenge,
        timeout=CEREMONY_TIMEOUT_MS,
        attestation=AttestationConveyancePreference.NONE,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        exclude_credentials=[_descriptor(k) for k in existing],
    )
    return _options_dict(options)


def _transports(credential: dict) -> list[str]:
    response = credential.get("response")
    raw = response.get("transports") if isinstance(response, dict) else None
    if not isinstance(raw, list):
        return []
    return sorted({t for t in raw if isinstance(t, str) and t in _KNOWN_TRANSPORTS})


def verify_registration(
    db: Session,
    user: User,
    session: UserSession,
    rp: RelyingParty,
    credential: dict[str, Any],
    name: str,
) -> WebAuthnCredential:
    """Check the browser's ``PublicKeyCredential.toJSON()`` from ``navigator.credentials.create``
    and store the new key (staged in the caller's transaction)."""
    expected = take_challenge(db, session, PURPOSE_REGISTER)
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=expected,
            expected_rp_id=rp.rp_id,
            expected_origin=list(rp.origins),
            require_user_verification=False,
        )
    except Exception as exc:  # malformed input must never become a 500
        logger.info("Security key registration refused (%s).", type(exc).__name__)
        raise WebAuthnRefused("invalid_response") from None
    credential_id = bytes_to_base64url(verified.credential_id)
    taken = db.scalar(
        select(WebAuthnCredential.id).where(WebAuthnCredential.credential_id == credential_id)
    )
    if taken is not None:
        raise WebAuthnRefused("already_registered")
    key = WebAuthnCredential(
        id=uuid.uuid4(),
        user_id=user.id,
        credential_id=credential_id,
        public_key=verified.credential_public_key,
        sign_count=verified.sign_count,
        transports=_transports(credential),
        aaguid=verified.aaguid,
        name=name,
        created_at=utcnow(),
    )
    db.add(key)
    return key


# ---------------------------------------------------------------------------
# Authentication (pending sign-in or step-up)
# ---------------------------------------------------------------------------


def authentication_options(
    db: Session, user: User, session: UserSession, rp: RelyingParty
) -> dict | None:
    """Request options for the user's keys, or None when the user has no key."""
    keys = keys_of(db, user)
    if not keys:
        return None
    challenge = _issue_challenge(session, PURPOSE_AUTHENTICATE)
    options = generate_authentication_options(
        rp_id=rp.rp_id,
        challenge=challenge,
        timeout=CEREMONY_TIMEOUT_MS,
        allow_credentials=[_descriptor(k) for k in keys],
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    return _options_dict(options)


def _canonical_id(credential: dict) -> str | None:
    raw = credential.get("rawId") or credential.get("id")
    if not isinstance(raw, str) or not raw or len(raw) > 1400:
        return None
    try:
        return bytes_to_base64url(base64url_to_bytes(raw))
    except ValueError:
        return None


def verify_authentication(
    db: Session,
    user: User,
    session: UserSession,
    rp: RelyingParty,
    credential: dict[str, Any],
) -> WebAuthnCredential:
    """Check the browser's ``PublicKeyCredential.toJSON()`` from ``navigator.credentials.get``
    against one of the user's keys; updates its sign count and last use."""
    expected = take_challenge(db, session, PURPOSE_AUTHENTICATE)
    credential_id = _canonical_id(credential)
    key = None
    if credential_id is not None:
        key = db.execute(
            select(WebAuthnCredential)
            .where(
                WebAuthnCredential.user_id == user.id,
                WebAuthnCredential.credential_id == credential_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
    if key is None:
        # Unknown, or registered to another user: same answer.
        raise WebAuthnRefused("unknown_credential")
    response = credential.get("response")
    handle = response.get("userHandle") if isinstance(response, dict) else None
    if isinstance(handle, str) and handle:
        try:
            if base64url_to_bytes(handle) != user.id.bytes:
                raise WebAuthnRefused("user_mismatch")
        except ValueError:
            raise WebAuthnRefused("invalid_response") from None
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=expected,
            expected_rp_id=rp.rp_id,
            expected_origin=list(rp.origins),
            credential_public_key=key.public_key,
            credential_current_sign_count=int(key.sign_count or 0),
            require_user_verification=False,
        )
    except Exception as exc:  # malformed input must never become a 500
        message = str(exc)
        reason = "sign_count" if "sign count" in message.lower() else "invalid_response"
        logger.info("Security key sign-in refused (%s, %s).", type(exc).__name__, reason)
        raise WebAuthnRefused(reason) from None
    key.sign_count = verified.new_sign_count
    key.last_used_at = utcnow()
    return key


def delete_all(db: Session, user: User) -> int:
    """Remove every key of the user (admin reset). Returns how many were removed."""
    keys = keys_of(db, user)
    for key in keys:
        db.delete(key)
    return len(keys)
