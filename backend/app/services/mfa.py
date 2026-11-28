"""Two-step sign-in: TOTP (RFC 6238), encrypted secrets, single-use recovery codes.

- TOTP: HMAC-SHA-1, 6 digits, 30-second step, accepted one step either side of "now".
  A code's time step must be newer than ``users.mfa_last_used_step`` (no replay).
- Secrets: 20 random bytes, base32. Stored encrypted with Fernet; the Fernet key is derived by
  SHA-256 from ``MFA_ENCRYPTION_KEY`` (production: required) or, outside production only, from
  ``SESSION_SECRET`` (or a fixed development constant when that is empty, e.g. in tests).
- Recovery codes: 8 codes ``XXXX-XXXX``, stored as SHA-256 hashes, each usable once.
- Security keys / passkeys (WebAuthn, ``services.webauthn_service``) are the other method: a user
  "has two-step sign-in" when TOTP is on or at least one key is registered (``is_enabled``).

Secrets, codes and recovery codes never go to logs or audit details.
"""

import base64
import hashlib
import hmac
import logging
import re
import secrets
import struct
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, object_session
from starlette.requests import Request

from app.core.config import Settings, get_settings
from app.core.errors import api_error
from app.core.rate_limit import FailureLimiter
from app.core.security import CODE_ALPHABET
from app.models import AuditEvent, Clinic, User, WebAuthnCredential
from app.models.constants import CLINICIAN, CLINICIAN_APPROVER, FACILITY_ADMIN
from app.services import audit
from app.services.clock import utcnow

logger = logging.getLogger("app.mfa")

TOTP_DIGITS = 6
TOTP_STEP_SECONDS = 30
TOTP_WINDOW = 1
SECRET_BYTES = 20
RECOVERY_CODE_COUNT = 8

# Development/test only: used when neither MFA_ENCRYPTION_KEY nor SESSION_SECRET is set.
_DEV_KEY_MATERIAL = "medidesk-development-only-mfa-key-do-not-use-in-production"

# Audit actions that count towards the sign-in lockout (see "Failures and lockout").
FAILURE_ACTIONS = ("auth.sign_in_failed", "auth.mfa_failed", "auth.webauthn_failed")

METHOD_TOTP = "totp"
METHOD_RECOVERY = "recovery"
METHOD_WEBAUTHN = "webauthn"


# ---------------------------------------------------------------------------
# TOTP (RFC 4226 / RFC 6238)
# ---------------------------------------------------------------------------


def new_secret() -> str:
    """20 random bytes as unpadded base32 (what authenticator apps expect)."""
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii").rstrip("=")


def _secret_bytes(secret_b32: str) -> bytes:
    cleaned = secret_b32.replace(" ", "").upper()
    cleaned += "=" * (-len(cleaned) % 8)
    return base64.b32decode(cleaned)


def hotp(key: bytes, counter: int, digits: int = TOTP_DIGITS, digest=hashlib.sha1) -> str:
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**digits)).zfill(digits)


def time_step(timestamp: float, step: int = TOTP_STEP_SECONDS) -> int:
    return int(timestamp // step)


def totp(
    key: bytes,
    timestamp: float,
    digits: int = TOTP_DIGITS,
    step: int = TOTP_STEP_SECONDS,
    digest=hashlib.sha1,
) -> str:
    return hotp(key, time_step(timestamp, step), digits, digest)


def matching_step(
    secret_b32: str,
    code: str,
    *,
    timestamp: float | None = None,
    last_used_step: int | None = None,
    window: int = TOTP_WINDOW,
) -> int | None:
    """The time step a 6-digit code belongs to (within ±window), or None.
    Steps at or before ``last_used_step`` are refused (replay protection)."""
    if not (code or "").isascii() or not re.fullmatch(rf"\d{{{TOTP_DIGITS}}}", code or ""):
        return None
    key = _secret_bytes(secret_b32)
    now_step = time_step(time.time() if timestamp is None else timestamp)
    found = None
    for candidate in range(now_step - window, now_step + window + 1):
        # Compare every candidate (constant work regardless of which one matches).
        if hmac.compare_digest(hotp(key, candidate), code) and found is None:
            found = candidate
    if found is None:
        return None
    if last_used_step is not None and found <= last_used_step:
        return None
    return found


def otpauth_uri(secret_b32: str, username: str, issuer: str) -> str:
    label = quote(f"{issuer}:{username}", safe=":@")
    query = urlencode(
        {
            "secret": secret_b32,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": TOTP_DIGITS,
            "period": TOTP_STEP_SECONDS,
        },
        quote_via=quote,
    )
    return f"otpauth://totp/{label}?{query}"


# ---------------------------------------------------------------------------
# Encryption at rest
# ---------------------------------------------------------------------------


def _key_from(material: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(material.encode("utf-8")).digest()))


def _fernet(settings: Settings) -> MultiFernet:
    """Current key first (used to encrypt); previous keys only decrypt (rotation)."""
    material = settings.mfa_encryption_key.get_secret_value()
    if not material:
        if settings.is_production:
            # Settings validation already refuses this; never fall back in production.
            raise RuntimeError("MFA_ENCRYPTION_KEY is required in production")
        material = settings.session_secret.get_secret_value() or _DEV_KEY_MATERIAL
    previous = [
        item.strip()
        for item in settings.mfa_encryption_key_previous.get_secret_value().split(",")
        if item.strip()
    ]
    return MultiFernet([_key_from(material), *(_key_from(p) for p in previous)])


def reencrypt_all(db: Session, settings: Settings) -> tuple[int, int]:
    """Re-encrypt every stored TOTP secret with the current key. Returns (done, failed)."""
    fernet = _fernet(settings)
    done = failed = 0
    for user in db.scalars(select(User).where(User.mfa_secret_encrypted.is_not(None))):
        try:
            user.mfa_secret_encrypted = fernet.rotate(
                user.mfa_secret_encrypted.encode("ascii")
            ).decode("ascii")
            done += 1
        except (InvalidToken, ValueError):
            failed += 1
    return done, failed


def encrypt_secret(secret_b32: str, settings: Settings) -> str:
    return _fernet(settings).encrypt(secret_b32.encode("ascii")).decode("ascii")


def decrypt_secret(token: str, settings: Settings) -> str:
    try:
        return _fernet(settings).decrypt(token.encode("ascii")).decode("ascii")
    except (InvalidToken, ValueError):
        # The key changed or the value is damaged. Never log the value itself.
        logger.warning("A stored two-step secret could not be decrypted (key mismatch?).")
        raise api_error(
            503,
            "Two-step sign-in cannot be checked right now. Ask the technical administrator.",
            "mfa_unavailable",
        ) from None


# ---------------------------------------------------------------------------
# Recovery codes
# ---------------------------------------------------------------------------


def new_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    codes: set[str] = set()
    while len(codes) < count:
        raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        codes.add(f"{raw[:4]}-{raw[4:]}")
    return sorted(codes)


def normalize_recovery_code(code: str) -> str | None:
    cleaned = re.sub(r"[\s-]", "", code or "").upper()
    if not re.fullmatch(r"[A-Z0-9]{8}", cleaned):
        return None
    return f"{cleaned[:4]}-{cleaned[4:]}"


def hash_recovery_code(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


# ---------------------------------------------------------------------------
# User state
# ---------------------------------------------------------------------------


def totp_enabled(user: User) -> bool:
    """The authenticator-app method (TOTP) is on."""
    return user.mfa_enabled_at is not None and bool(user.mfa_secret_encrypted)


def webauthn_key_count(user: User, db: Session | None = None) -> int:
    """Registered security keys / passkeys (0 when the user is not attached to a session)."""
    db = db or object_session(user)
    if db is None or user.id is None:
        return 0
    return int(
        db.scalar(
            select(func.count())
            .select_from(WebAuthnCredential)
            .where(WebAuthnCredential.user_id == user.id)
        )
        or 0
    )


def methods(user: User, db: Session | None = None) -> list[str]:
    """Second-factor methods the user can use: "totp" and/or "webauthn"."""
    found = []
    if totp_enabled(user):
        found.append(METHOD_TOTP)
    if webauthn_key_count(user, db) > 0:
        found.append(METHOD_WEBAUTHN)
    return found


def is_enabled(user: User, db: Session | None = None) -> bool:
    """Two-step sign-in is on: TOTP enabled or at least one security key registered."""
    return totp_enabled(user) or webauthn_key_count(user, db) > 0


def required_for(user: User, clinic: Clinic | None) -> bool:
    """The Facility requires two-step sign-in for this user: Facility Admins, every clinician
    (any clinician can approve reports) and Clinician Approvers."""
    if clinic is None or not clinic.mfa_required:
        return False
    roles = user.roles or []
    return (
        FACILITY_ADMIN in roles
        or CLINICIAN in roles
        or CLINICIAN_APPROVER in (user.permissions or [])
    )


def enrollment_required(user: User, clinic: Clinic | None) -> bool:
    return required_for(user, clinic) and not is_enabled(user)


def clear_totp(user: User) -> None:
    """Turn off the authenticator-app method only (security keys stay)."""
    user.mfa_secret_encrypted = None
    user.mfa_enabled_at = None
    user.mfa_recovery_hashes = []
    user.mfa_last_used_step = None


def clear(user: User, db: Session | None = None) -> int:
    """Turn off every two-step method (admin reset): TOTP and all security keys.
    Returns how many keys were removed (staged in the caller's transaction)."""
    clear_totp(user)
    db = db or object_session(user)
    if db is None:
        return 0
    result = db.execute(delete(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id))
    return int(result.rowcount or 0)


def _lock_user(db: Session, user: User) -> User:
    """Re-read the user row FOR UPDATE so two requests cannot both use the same code."""
    return db.execute(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()


def check_code(
    db: Session,
    user: User,
    code: str | None,
    settings: Settings,
    *,
    allow_recovery: bool = True,
    secret_b32: str | None = None,
) -> str | None:
    """Verify a TOTP or recovery code for ``user`` and consume it.

    Returns the method used ("totp" / "recovery") or None. On success the change
    (last used step / removed recovery hash) is staged in the caller's transaction.
    ``secret_b32`` lets enrollment check the not-yet-enabled secret.
    """
    code = (code or "").strip().replace(" ", "")
    if not code:
        return None
    user = _lock_user(db, user)
    if secret_b32 is None:
        # A set-up that was never confirmed (user may have security keys) does not count.
        if not totp_enabled(user):
            return None
        secret_b32 = decrypt_secret(user.mfa_secret_encrypted, settings)
    if code.isdigit():
        step = matching_step(secret_b32, code, last_used_step=user.mfa_last_used_step)
        if step is None:
            return None
        user.mfa_last_used_step = step
        return METHOD_TOTP
    if not allow_recovery:
        return None
    normalized = normalize_recovery_code(code)
    if normalized is None:
        return None
    wanted = hash_recovery_code(normalized)
    stored = list(user.mfa_recovery_hashes or [])
    match = None
    for value in stored:
        if hmac.compare_digest(value, wanted):
            match = value
    if match is None:
        return None
    stored.remove(match)
    user.mfa_recovery_hashes = stored  # new list so the JSONB change is detected
    return METHOD_RECOVERY


# ---------------------------------------------------------------------------
# Failures and lockout (shared with password sign-in failures)
#
# Failures are counted per username AND per client device, so somebody on the patient
# Wi-Fi cannot lock a nurse or doctor out (threat model D-3):
# - per (username, client fingerprint): ``login_max_failures`` (5) in the lockout window;
# - per username across all clients: ``GLOBAL_USERNAME_MAX_FAILURES`` (backstop against
#   guessing from many devices);
# - per client address (in memory, ``app.state.login_limiter``): every failed sign-in or code
#   check from one device, whatever the username.
# Audit rows keep only a keyed fingerprint of the client address (never the address) and, for
# unknown usernames, only a fingerprint of the typed text (D-8).
# ---------------------------------------------------------------------------

UNKNOWN_USERNAME = "(unknown)"
GLOBAL_USERNAME_MAX_FAILURES = 50
_FINGERPRINT_LABEL = b"medidesk-audit-fingerprint-v1:"


def _fingerprint_key(settings: Settings) -> bytes:
    material = settings.session_secret.get_secret_value() or _DEV_KEY_MATERIAL
    return hashlib.sha256(_FINGERPRINT_LABEL + material.encode("utf-8")).digest()


def _keyed(key: bytes, kind: str, value: str) -> str:
    return hmac.new(key, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:16]


def fingerprint(kind: str, value: str, settings: Settings) -> str:
    """Keyed, non-reversible fingerprint (HMAC-SHA256 with a key derived from SESSION_SECRET,
    first 16 hex) for audit details."""
    return _keyed(_fingerprint_key(settings), kind, value)


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


UNLOCK_ACTION = "user.unlocked"


def unlock_details(username: str, settings: Settings) -> dict:
    """Audit details for an admin unlock (fingerprint only, like failure rows)."""
    return {
        "username_fp": _keyed(_fingerprint_key(settings), "username", normalize_username(username))
    }


@dataclass(frozen=True)
class ClientInfo:
    """The device a request came from. ``key`` (the address) stays in memory only."""

    key: str
    fp_key: bytes = field(repr=False)
    limiter: FailureLimiter | None = None

    @classmethod
    def build(cls, host: str, settings: Settings, limiter: FailureLimiter | None = None):
        return cls(key=host, fp_key=_fingerprint_key(settings), limiter=limiter)

    @property
    def fingerprint(self) -> str:
        return _keyed(self.fp_key, "client", self.key)

    def username_fp(self, username: str) -> str:
        return _keyed(self.fp_key, "username", normalize_username(username))

    def limited(self) -> bool:
        return self.limiter is not None and self.limiter.is_blocked(self.key)

    def record_failure(self) -> None:
        if self.limiter is not None:
            self.limiter.record_failure(self.key)


# The client of the current request, bound by the staff-session dependency so that code checks
# deep in services (approval step-up) count against the right device without a request object.
_current_client: ContextVar[ClientInfo | None] = ContextVar("medidesk_client", default=None)


def client_info(request: Request, settings: Settings) -> ClientInfo:
    """Behind a reverse proxy this is the forwarded address when uvicorn runs with
    --proxy-headers (see deployment notes)."""
    host = request.client.host if request.client and request.client.host else "unknown"
    limiter = getattr(request.app.state, "login_limiter", None)
    return ClientInfo.build(host, settings, limiter)


def bind_client(client: ClientInfo) -> None:
    _current_client.set(client)


def current_client(settings: Settings | None = None) -> ClientInfo:
    """The bound client of this request, or an "unknown" client (no rate limiter)."""
    client = _current_client.get()
    if client is None:
        return ClientInfo.build("unknown", settings or get_settings())
    return client


def failure_counts(
    db: Session, username: str, client: ClientInfo, settings: Settings
) -> tuple[int, int]:
    """(failures for this username from this client, failures for this username from any
    client) within the lockout window."""
    window_start = utcnow() - timedelta(minutes=settings.login_lockout_minutes)
    username_fp = client.username_fp(username)
    # A Facility Admin's "unlock" starts a fresh window for this username.
    unlocked_at = db.scalar(
        select(func.max(AuditEvent.created_at)).where(
            AuditEvent.action == UNLOCK_ACTION,
            AuditEvent.details["username_fp"].astext == username_fp,
            AuditEvent.created_at >= window_start,
        )
    )
    if unlocked_at is not None:
        window_start = unlocked_at
    same_client = AuditEvent.details["client_fp"].astext == client.fingerprint
    row = db.execute(
        select(func.count().filter(same_client), func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.action.in_(FAILURE_ACTIONS),
            AuditEvent.created_at >= window_start,
            AuditEvent.details["username_fp"].astext == username_fp,
        )
    ).one()
    return int(row[0]), int(row[1])


def lockout_reason(
    db: Session, username: str, settings: Settings, client: ClientInfo | None = None
) -> str | None:
    """ "rate_limited" (this device), "locked" (this username) or None."""
    client = client or current_client(settings)
    if client.limited():
        return "rate_limited"
    from_client, overall = failure_counts(db, username, client, settings)
    if from_client >= settings.login_max_failures or overall >= GLOBAL_USERNAME_MAX_FAILURES:
        return "locked"
    return None


def is_locked(
    db: Session, user: User, settings: Settings, client: ClientInfo | None = None
) -> bool:
    return lockout_reason(db, user.username, settings, client) is not None


def _failure_details(username: str, known: bool, client: ClientInfo) -> dict:
    return {
        # An unknown username may be a password typed into the wrong field: never stored.
        "username": normalize_username(username) if known else UNKNOWN_USERNAME,
        "username_fp": client.username_fp(username),
        "client_fp": client.fingerprint,
    }


def record_sign_in_failure(
    db: Session,
    username: str,
    user: User | None,
    settings: Settings,
    client: ClientInfo | None = None,
) -> None:
    """A wrong username or password (or an inactive account)."""
    client = client or current_client(settings)
    audit.record(
        db,
        action="auth.sign_in_failed",
        clinic_id=user.clinic_id if user else None,
        actor_user_id=user.id if user else None,
        details=_failure_details(username, user is not None, client),
    )
    client.record_failure()


def record_failure(
    db: Session,
    user: User,
    context: str,
    client: ClientInfo | None = None,
    *,
    action: str = "auth.mfa_failed",
    extra: dict | None = None,
) -> None:
    """A wrong two-step code (sign-in, re-authentication, approval, enable, disable), or a
    refused security-key ceremony (``action="auth.webauthn_failed"``): both count towards the
    same lockout. ``extra`` must hold no secrets (e.g. a refusal category)."""
    client = client or current_client()
    if action not in FAILURE_ACTIONS:
        raise ValueError(f"Not a failure action: {action}")
    audit.record(
        db,
        action=action,
        clinic_id=user.clinic_id,
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        details={
            **(extra or {}),
            **_failure_details(user.username, True, client),
            "context": context,
        },
    )
    client.record_failure()


LOCKED_MESSAGE = "Too many failed attempts. Please wait 15 minutes or ask your administrator."
RATE_LIMITED_MESSAGE = (
    "Too many failed attempts from this device. Please wait 15 minutes or ask your administrator."
)
