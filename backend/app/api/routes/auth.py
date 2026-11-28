"""Staff sign-in, sign-out, current user, password change, re-authentication and two-step
sign-in (TOTP authenticator app; security keys / passkeys via WebAuthn)."""

import re
import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    AppSettings,
    CurrentUser,
    DbSession,
    RequestClient,
    get_current_user_allow_password_change,
)
from app.core.errors import api_error
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    hash_password,
    hash_token,
    new_token,
    password_problem,
    verify_password,
)
from app.models import Clinic, User, UserSession
from app.models.constants import ALERT_RESPONDER
from app.services import audit, mfa, webauthn_service
from app.services.clock import as_utc, utcnow

router = APIRouter(prefix="/auth", tags=["auth"])

AnyStaff = Annotated[CurrentUser, Depends(get_current_user_allow_password_change)]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    # A shared nursing-station screen that shows Safety Alerts and never idles out.
    alert_station: bool = False


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class Reauthenticate(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    # Required when the user has two-step sign-in enabled.
    code: str | None = Field(default=None, max_length=32)


class MfaCode(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class MfaSetup(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class MfaDisable(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=1, max_length=32)


def _iso(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def mfa_state(user: User, clinic: Clinic, session: UserSession) -> dict:
    methods = mfa.methods(user)
    totp_on = mfa.METHOD_TOTP in methods
    return {
        "enabled": bool(methods),
        "pending": bool(session.mfa_pending),
        "enrollment_required": mfa.required_for(user, clinic) and not methods,
        "required_by_facility": mfa.required_for(user, clinic),
        "recovery_codes_left": len(user.mfa_recovery_hashes or []) if totp_on else 0,
        # "totp" (authenticator app) and/or "webauthn" (security key / passkey).
        "methods": methods,
    }


def me_payload(current: CurrentUser) -> dict:
    user, clinic, session = current.user, current.clinic, current.session
    return {
        "id": str(user.id),
        "username": user.username,
        "full_name": user.full_name,
        "roles": user.roles or [],
        "permissions": user.permissions or [],
        "department_ids": user.department_ids or [],
        "must_change_password": user.must_change_password,
        "clinic": {
            "id": str(clinic.id),
            "name": clinic.name,
            "timezone": clinic.timezone,
            "supported_languages": [x for x in clinic.supported_languages.split(",") if x],
            # Voice input offered (patient answers and clinician dictation).
            "voice_enabled": bool(clinic.voice_enabled),
        },
        "session": {
            "alert_station": session.alert_station,
            "authenticated_at": session.authenticated_at.isoformat(),
            "mfa_verified_at": _iso(session.mfa_verified_at),
        },
        "mfa": mfa_state(user, clinic, session),
    }


def _set_cookie(response: Response, settings, token: str, max_age: int) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def _invalid_code() -> HTTPException:
    # 400 (not 401): a wrong code must not look like a lost session to the staff app.
    return api_error(400, "That code is not correct. Try the newest code.", "invalid_code")


def _locked() -> HTTPException:
    return HTTPException(status_code=429, detail=mfa.LOCKED_MESSAGE)


def _rate_limited() -> HTTPException:
    return api_error(429, mfa.RATE_LIMITED_MESSAGE, "rate_limited")


def _refuse_if_locked(db, username: str, settings, client: mfa.ClientInfo) -> None:
    """Too many failures from this device (any username) -> rate_limited; too many for this
    username from this device, or from all devices together -> locked."""
    reason = mfa.lockout_reason(db, username, settings, client)
    if reason == "rate_limited":
        raise _rate_limited()
    if reason is not None:
        raise _locked()


def _client(current: CurrentUser, settings) -> mfa.ClientInfo:
    return current.client or mfa.current_client(settings)


def _refuse_if_device_limited(current: CurrentUser, settings) -> None:
    """Password re-checks of a signed-in user count per device too (stops guessing the
    password through an unattended session)."""
    if _client(current, settings).limited():
        raise _rate_limited()


def _wrong_password(current: CurrentUser, settings) -> None:
    _client(current, settings).record_failure()


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    client: RequestClient,
) -> dict:
    username = mfa.normalize_username(body.username)
    now = utcnow()
    # Password and two-step failures both count, per username and device (see services.mfa).
    _refuse_if_locked(db, username, settings, client)

    user = db.scalar(select(User).where(func.lower(User.username) == username))
    # Always run a hash check so unknown usernames take the same time.
    valid = verify_password(body.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if user is None or not valid or not user.is_active:
        mfa.record_sign_in_failure(db, username, user, settings, client)
        db.commit()
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    if body.alert_station and ALERT_RESPONDER not in (user.permissions or []):
        raise HTTPException(
            status_code=403, detail="Only Alert Responders can open an Alert Station."
        )

    pending = mfa.is_enabled(user)
    token = new_token()
    absolute = timedelta(hours=settings.session_absolute_hours)
    if body.alert_station:
        absolute = timedelta(hours=24)
    session = UserSession(
        id=uuid.uuid4(),
        token_hash=hash_token(token),
        user_id=user.id,
        created_at=now,
        last_seen_at=now,
        authenticated_at=now,
        expires_at=now + absolute,
        alert_station=body.alert_station,
        mfa_pending=pending,
    )
    db.add(session)
    audit.record(
        db,
        action="auth.sign_in",
        clinic_id=user.clinic_id,
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        details={"alert_station": body.alert_station, "mfa_pending": pending},
    )
    db.commit()
    _set_cookie(response, settings, token, int(absolute.total_seconds()))
    clinic = db.get(Clinic, user.clinic_id)
    return me_payload(CurrentUser(user=user, session=session, clinic=clinic))


@router.post("/logout")
def logout(current: AnyStaff, response: Response, db: DbSession, settings: AppSettings) -> dict:
    current.session.revoked_at = utcnow()
    audit.record(
        db,
        action="auth.sign_out",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
    )
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"status": "signed_out"}


@router.get("/me")
def me(current: AnyStaff) -> dict:
    return me_payload(current)


@router.post("/change-password")
def change_password(
    body: PasswordChange, current: AnyStaff, db: DbSession, settings: AppSettings
) -> dict:
    user = current.user
    _refuse_if_device_limited(current, settings)
    if not verify_password(body.current_password, user.password_hash):
        _wrong_password(current, settings)
        raise HTTPException(status_code=400, detail="Your current password is not correct.")
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if verify_password(body.new_password, user.password_hash):
        raise HTTPException(status_code=422, detail="Choose a password you have not used here.")
    now = utcnow()
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.password_changed_at = now
    # Sign out every other session of this user.
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != current.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    current.session.authenticated_at = now
    audit.record(
        db,
        action="auth.password_changed",
        clinic_id=current.clinic_id,
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    return me_payload(current)


@router.post("/reauthenticate")
def reauthenticate(
    body: Reauthenticate, current: AnyStaff, db: DbSession, settings: AppSettings
) -> dict:
    """Confirm the password (and the authenticator-app code, when TOTP is on) again, e.g.
    before approving a report after a long session. A user with security keys only confirms
    the password here and the key with /auth/webauthn/authenticate/*."""
    _refuse_if_device_limited(current, settings)
    if not verify_password(body.password, current.user.password_hash):
        _wrong_password(current, settings)
        audit.record(
            db,
            action="auth.reauth_failed",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Wrong password.")
    now = utcnow()
    if mfa.totp_enabled(current.user):
        if not (body.code or "").strip():
            raise api_error(422, "Enter the code from your authenticator app.", "mfa_code_required")
        _refuse_if_locked(db, current.user.username, settings, _client(current, settings))
        method = mfa.check_code(db, current.user, body.code, settings)
        if method is None:
            mfa.record_failure(db, current.user, "reauthenticate", _client(current, settings))
            db.commit()
            raise _invalid_code()
        current.session.mfa_verified_at = now
        _audit_verified(db, current, method, "reauthenticate")
    current.session.authenticated_at = now
    db.commit()
    return me_payload(current)


# ---------------------------------------------------------------------------
# Two-step sign-in (TOTP)
# ---------------------------------------------------------------------------


def _audit_verified(db, current: CurrentUser, method: str, context: str) -> None:
    details = {"method": method, "context": context}
    if method == mfa.METHOD_RECOVERY:
        details["recovery_codes_left"] = len(current.user.mfa_recovery_hashes or [])
    audit.record(
        db,
        action="auth.mfa_verified",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
        details=details,
    )


@router.post("/mfa/verify")
def mfa_verify(body: MfaCode, current: AnyStaff, db: DbSession, settings: AppSettings) -> dict:
    """Second sign-in step: a TOTP code or a recovery code."""
    session = current.session
    if not session.mfa_pending:
        raise api_error(409, "This sign-in does not need a code.", "mfa_not_pending")
    now = utcnow()
    client = _client(current, settings)
    reason = mfa.lockout_reason(db, current.user.username, settings, client)
    if reason is not None:
        session.revoked_at = now
        db.commit()
        raise _rate_limited() if reason == "rate_limited" else _locked()
    method = mfa.check_code(db, current.user, body.code, settings)
    if method is None:
        mfa.record_failure(db, current.user, "sign_in", client)
        db.flush()
        reason = mfa.lockout_reason(db, current.user.username, settings, client)
        if reason is not None:
            # The sign-in has to start again (and is now locked for 15 minutes).
            session.revoked_at = now
        db.commit()
        if reason == "rate_limited":
            raise _rate_limited()
        raise _locked() if reason else _invalid_code()
    session.mfa_pending = False
    session.mfa_verified_at = now
    session.authenticated_at = now
    _audit_verified(db, current, method, "sign_in")
    db.commit()
    return me_payload(current)


@router.post("/mfa/setup")
def mfa_setup(body: MfaSetup, current: AnyStaff, db: DbSession, settings: AppSettings) -> dict:
    """Start enrollment: a new secret (shown once, stored encrypted) for the authenticator app."""
    user = current.user
    if mfa.totp_enabled(user):
        raise api_error(409, "Two-step sign-in is already on.", "mfa_already_enabled")
    _require_recent_second_step(db, current, settings)
    _refuse_if_device_limited(current, settings)
    if not verify_password(body.password, user.password_hash):
        _wrong_password(current, settings)
        audit.record(
            db,
            action="auth.reauth_failed",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            details={"context": "mfa_setup"},
        )
        db.commit()
        raise api_error(400, "Your password is not correct.", "wrong_password")
    secret = mfa.new_secret()
    user.mfa_secret_encrypted = mfa.encrypt_secret(secret, settings)
    user.mfa_enabled_at = None
    user.mfa_recovery_hashes = []
    user.mfa_last_used_step = None
    audit.record(
        db,
        action="auth.mfa_setup_started",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
    )
    db.commit()
    return {
        "secret": secret,
        "otpauth_uri": mfa.otpauth_uri(secret, user.username, settings.mfa_issuer),
    }


@router.post("/mfa/enable")
def mfa_enable(body: MfaCode, current: AnyStaff, db: DbSession, settings: AppSettings) -> dict:
    """Finish enrollment with a code from the app; returns the recovery codes (shown once)."""
    user = current.user
    if mfa.totp_enabled(user):
        raise api_error(409, "Two-step sign-in is already on.", "mfa_already_enabled")
    if not user.mfa_secret_encrypted:
        raise api_error(409, "Start the set-up first.", "mfa_setup_required")
    _refuse_if_locked(db, user.username, settings, _client(current, settings))
    secret = mfa.decrypt_secret(user.mfa_secret_encrypted, settings)
    method = mfa.check_code(db, user, body.code, settings, allow_recovery=False, secret_b32=secret)
    if method is None:
        mfa.record_failure(db, user, "enable", _client(current, settings))
        db.commit()
        raise _invalid_code()
    now = utcnow()
    first_method = not mfa.is_enabled(user)
    codes = mfa.new_recovery_codes()
    user.mfa_recovery_hashes = [mfa.hash_recovery_code(c) for c in codes]
    user.mfa_enabled_at = now
    if first_method:
        _second_step_now_exists(db, current, now)
    audit.record(
        db,
        action="auth.mfa_enabled",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
    )
    db.commit()
    return {"recovery_codes": codes, "me": me_payload(current)}


@router.post("/mfa/disable")
def mfa_disable(body: MfaDisable, current: AnyStaff, db: DbSession, settings: AppSettings) -> dict:
    """Turn off the authenticator-app method. Security keys (if any) stay; refused when that
    would leave a user the Facility requires it for without any method."""
    user = current.user
    if not mfa.totp_enabled(user):
        raise api_error(409, "Two-step sign-in is not on.", "mfa_not_enabled")
    keys_left = mfa.webauthn_key_count(user, db)
    if mfa.required_for(user, current.clinic) and keys_left == 0:
        raise api_error(
            409,
            "Your Facility requires two-step sign-in for your role.",
            "mfa_required_by_facility",
        )
    _refuse_if_device_limited(current, settings)
    if not verify_password(body.password, user.password_hash):
        _wrong_password(current, settings)
        audit.record(
            db,
            action="auth.reauth_failed",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            details={"context": "mfa_disable"},
        )
        db.commit()
        raise api_error(400, "Your password is not correct.", "wrong_password")
    _refuse_if_locked(db, user.username, settings, _client(current, settings))
    method = mfa.check_code(db, user, body.code, settings)
    if method is None:
        mfa.record_failure(db, user, "disable", _client(current, settings))
        db.commit()
        raise _invalid_code()
    mfa.clear_totp(user)
    if keys_left == 0:
        current.session.mfa_verified_at = None
    audit.record(
        db,
        action="auth.mfa_disabled",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
        details={"method": method},
    )
    db.commit()
    return me_payload(current)


def _second_step_now_exists(db, current: CurrentUser, now) -> None:
    """The user's first two-step method was just turned on: this session counts as verified
    and sessions opened before the second step existed end now."""
    current.session.mfa_verified_at = now
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == current.user.id,
            UserSession.id != current.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


# ---------------------------------------------------------------------------
# Security keys and passkeys (WebAuthn) - design v2 section 8
#
# `credential` in the verify bodies is the browser's `PublicKeyCredential.toJSON()` (WebAuthn
# Level 3 JSON: {id, rawId, type, response{clientDataJSON, attestationObject | authenticatorData,
# signature, userHandle?, transports?}, authenticatorAttachment?, clientExtensionResults}),
# binary fields base64url without padding.
# ---------------------------------------------------------------------------


class WebAuthnPassword(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class WebAuthnRegister(BaseModel):
    credential: dict[str, Any]
    name: str = Field(default="", max_length=webauthn_service.NAME_MAX_LENGTH)


class WebAuthnAuthenticate(BaseModel):
    credential: dict[str, Any]


def _check_password(db, current: CurrentUser, settings, password: str, context: str) -> None:
    _refuse_if_device_limited(current, settings)
    if not verify_password(password, current.user.password_hash):
        _wrong_password(current, settings)
        audit.record(
            db,
            action="auth.reauth_failed",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            details={"context": context},
        )
        db.commit()
        raise api_error(400, "Your password is not correct.", "wrong_password")


def _too_many_keys() -> HTTPException:
    return api_error(
        409,
        f"You can register at most {webauthn_service.MAX_KEYS_PER_USER} security keys. "
        "Remove one first.",
        "too_many_keys",
    )


def _key_already_registered() -> HTTPException:
    return api_error(409, "This security key is already registered.", "key_already_registered")


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")


def _key_name(raw: str, existing: int) -> str:
    name = _CONTROL_CHARS.sub(" ", raw or "")
    name = re.sub(r"\s+", " ", name).strip()[: webauthn_service.NAME_MAX_LENGTH]
    return name or f"Security key {existing + 1}"


def _webauthn_refused(
    db, current: CurrentUser, settings, context: str, refused: webauthn_service.WebAuthnRefused
) -> HTTPException:
    """Record a refused ceremony exactly like a wrong code (same lockout) and return the
    error to raise. A pending sign-in that reaches the lockout has to start again."""
    client = _client(current, settings)
    mfa.record_failure(
        db,
        current.user,
        context,
        client,
        action="auth.webauthn_failed",
        extra={"reason": refused.reason},
    )
    db.flush()
    reason = None
    if current.session.mfa_pending:
        reason = mfa.lockout_reason(db, current.user.username, settings, client)
        if reason is not None:
            current.session.revoked_at = utcnow()
    db.commit()
    if reason == "rate_limited":
        return _rate_limited()
    if reason is not None:
        return _locked()
    if refused.reason == "challenge":
        # Missing, used, expired or for another step: the browser must ask for new options.
        return api_error(
            400,
            "This security key request has expired. Please try again.",
            "webauthn_challenge_expired",
        )
    return api_error(
        400,
        "The security key could not be checked. Try again with a key registered here.",
        "webauthn_invalid",
    )


def _audit_key(db, current: CurrentUser, action: str, key, **extra) -> None:
    # Key name and our id only: never the credential id, public key, challenge or signature.
    audit.record(
        db,
        action=action,
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
        details={"key_id": str(key.id), "name": key.name, **extra},
    )


def _require_recent_second_step(db, current, settings) -> None:
    """A user who already has two-step sign-in can add another method only right after
    proving it (within APPROVAL_MFA_MINUTES): someone at an unattended signed-in screen who
    knows the password must not be able to add their own key or authenticator app."""
    if not mfa.is_enabled(current.user):
        return
    verified_at = current.session.mfa_verified_at
    window = timedelta(minutes=settings.approval_mfa_minutes)
    if verified_at is None or as_utc(verified_at) + window < utcnow():
        raise api_error(
            403,
            "For your safety, confirm it is you first: sign out and sign in again with your "
            "current code or security key, then add the new method.",
            "mfa_step_up_required",
        )


@router.post("/webauthn/register/options")
def webauthn_register_options(
    body: WebAuthnPassword, current: AnyStaff, db: DbSession, settings: AppSettings
) -> dict:
    """Start adding a security key: password again, then `navigator.credentials.create`
    with these options (PublicKeyCredentialCreationOptionsJSON)."""
    rp = webauthn_service.relying_party(settings)
    _require_recent_second_step(db, current, settings)
    _check_password(db, current, settings, body.password, "webauthn_register")
    if webauthn_service.key_count(db, current.user) >= webauthn_service.MAX_KEYS_PER_USER:
        raise _too_many_keys()
    options = webauthn_service.registration_options(db, current.user, current.session, rp)
    db.commit()
    return options


@router.post("/webauthn/register/verify")
def webauthn_register_verify(
    body: WebAuthnRegister, current: AnyStaff, db: DbSession, settings: AppSettings
) -> dict:
    rp = webauthn_service.relying_party(settings)
    user = current.user
    _refuse_if_locked(db, user.username, settings, _client(current, settings))
    existing = webauthn_service.key_count(db, user)
    if existing >= webauthn_service.MAX_KEYS_PER_USER:
        raise _too_many_keys()
    first_method = not mfa.is_enabled(user)
    name = _key_name(body.name, existing)
    try:
        key = webauthn_service.verify_registration(
            db, user, current.session, rp, body.credential, name
        )
    except webauthn_service.WebAuthnRefused as refused:
        if refused.reason == "already_registered":
            db.commit()  # the challenge is used up
            raise _key_already_registered() from None
        raise _webauthn_refused(db, current, settings, "register", refused) from None
    now = utcnow()
    if first_method:
        _second_step_now_exists(db, current, now)
    _audit_key(db, current, "auth.webauthn_registered", key, keys=existing + 1)
    try:
        db.commit()
    except IntegrityError:  # the same key registered at the same moment elsewhere
        db.rollback()
        current.session.webauthn_challenge = None
        current.session.webauthn_purpose = None
        current.session.webauthn_expires_at = None
        db.commit()
        raise _key_already_registered() from None
    return {**webauthn_service.key_out(key), "me": me_payload(current)}


@router.get("/webauthn/credentials")
def webauthn_credentials(current: AnyStaff, db: DbSession) -> dict:
    return {
        "items": [webauthn_service.key_out(k) for k in webauthn_service.keys_of(db, current.user)]
    }


@router.post("/webauthn/credentials/{key_id}/remove", status_code=204)
def webauthn_remove(
    key_id: uuid.UUID,
    body: WebAuthnPassword,
    current: AnyStaff,
    db: DbSession,
    settings: AppSettings,
) -> Response:
    user = current.user
    key = webauthn_service.get_key(db, user, key_id)
    if key is None:
        raise HTTPException(status_code=404, detail="Not found.")
    totp_on = mfa.totp_enabled(user)
    others = webauthn_service.key_count(db, user) - 1
    if mfa.required_for(user, current.clinic) and not totp_on and others <= 0:
        raise api_error(
            409,
            "Your Facility requires two-step sign-in for your role. Add another security key "
            "or the authenticator app before removing this one.",
            "mfa_required_by_facility",
        )
    _check_password(db, current, settings, body.password, "webauthn_remove")
    _audit_key(db, current, "auth.webauthn_removed", key, keys=max(others, 0))
    db.delete(key)
    if not totp_on and others <= 0:
        current.session.mfa_verified_at = None
    db.commit()
    return Response(status_code=204)


@router.post("/webauthn/authenticate/options")
def webauthn_authenticate_options(current: AnyStaff, db: DbSession, settings: AppSettings) -> dict:
    """Second sign-in step (pending session) or step-up before approval:
    options for `navigator.credentials.get` (PublicKeyCredentialRequestOptionsJSON)."""
    rp = webauthn_service.relying_party(settings)
    options = webauthn_service.authentication_options(db, current.user, current.session, rp)
    if options is None:
        raise api_error(404, "No security key is registered for this account.", "no_keys")
    db.commit()
    return options


@router.post("/webauthn/authenticate/verify")
def webauthn_authenticate_verify(
    body: WebAuthnAuthenticate, current: AnyStaff, db: DbSession, settings: AppSettings
) -> dict:
    """Finish the second sign-in step, or step up (sets `mfa_verified_at` and
    `authenticated_at`, as /auth/reauthenticate does). Returns the /auth/me payload."""
    rp = webauthn_service.relying_party(settings)
    session = current.session
    pending = bool(session.mfa_pending)
    context = "sign_in" if pending else "step_up"
    client = _client(current, settings)
    reason = mfa.lockout_reason(db, current.user.username, settings, client)
    if reason is not None:
        if pending:
            session.revoked_at = utcnow()
            db.commit()
        raise _rate_limited() if reason == "rate_limited" else _locked()
    try:
        key = webauthn_service.verify_authentication(db, current.user, session, rp, body.credential)
    except webauthn_service.WebAuthnRefused as refused:
        raise _webauthn_refused(db, current, settings, context, refused) from None
    now = utcnow()
    session.mfa_pending = False
    session.mfa_verified_at = now
    session.authenticated_at = now
    _audit_key(db, current, "auth.webauthn_verified", key, context=context)
    db.commit()
    return me_payload(current)
