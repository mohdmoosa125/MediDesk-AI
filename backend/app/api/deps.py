"""Shared request dependencies: database session, signed-in staff user, role checks.

Facility (clinic) scope always comes from the session, never from the client.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import api_error
from app.core.security import hash_token
from app.db.session import get_db
from app.models import Clinic, User, UserSession
from app.services import mfa
from app.services.clock import as_utc, utcnow

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]

# A session whose second sign-in step (TOTP code or security key) is still owed may only call
# these paths.
MFA_PENDING_PATHS = frozenset({"/auth/me", "/auth/logout", "/auth/mfa/verify"})
MFA_PENDING_PREFIXES = ("/auth/webauthn/authenticate/",)
# A user who must set up two-step sign-in (Facility policy) may only call these.
MFA_ENROLLMENT_PATHS = frozenset({"/auth/me", "/auth/logout", "/auth/change-password"})
MFA_ENROLLMENT_PREFIXES = ("/auth/mfa/", "/auth/webauthn/")
MFA_ENROLLMENT_PREFIX = MFA_ENROLLMENT_PREFIXES[0]  # kept for compatibility
# The second step must follow the password within this time, or the session ends.
MFA_PENDING_MINUTES = 10
# An Alert Station session (shared nursing-station screen, no idle timeout) may only use what
# the station screen needs (threat model D-4). Account security endpoints stay open because
# each of them asks for the password again (temporary password change, required enrollment).
ALERT_STATION_PATHS = frozenset(
    {"/auth/me", "/auth/logout", "/auth/change-password", "/alerts", "/alerts/summary"}
)
ALERT_STATION_PREFIXES = ("/auth/mfa/", "/auth/webauthn/", "/alerts/", "/health")
ALERT_STATION_GET_PATHS = frozenset({"/departments"})


@dataclass
class CurrentUser:
    user: User
    session: UserSession
    clinic: Clinic
    # The requesting device (address kept in memory only); set by the session dependency.
    client: mfa.ClientInfo | None = None

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def clinic_id(self) -> uuid.UUID:
        return self.clinic.id

    def has_role(self, *roles: str) -> bool:
        return any(role in (self.user.roles or []) for role in roles)

    def has_permission(self, permission: str) -> bool:
        return permission in (self.user.permissions or [])


BACKGROUND_HEADER = "X-Background-Request"


def _load_session(request: Request, db: Session, settings: Settings) -> CurrentUser:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=401, detail="Please sign in.")
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    now = utcnow()
    if session is None or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    idle_limit = timedelta(minutes=settings.session_idle_minutes)
    if as_utc(session.expires_at) <= now or (
        not session.alert_station and as_utc(session.last_seen_at) + idle_limit <= now
    ):
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in.")
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Please sign in.")
    if (
        session.mfa_pending
        and as_utc(session.created_at) + timedelta(minutes=MFA_PENDING_MINUTES) <= now
    ):
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in.")
    clinic = db.get(Clinic, user.clinic_id)
    # Automatic refreshes (badges, chat and status polling) send this header: they must not
    # count as activity, or an unattended screen would never reach the idle timeout.
    # last_poll_at = the screen is open (presence); last_seen_at = user activity (idle).
    session.last_poll_at = now
    if request.headers.get(BACKGROUND_HEADER) != "1":
        session.last_seen_at = now
    db.commit()
    _check_mfa_gates(request, settings, user, session, clinic)
    if session.alert_station:
        _check_alert_station(request, settings)
    return CurrentUser(user=user, session=session, clinic=clinic)


def _check_alert_station(request: Request, settings: Settings) -> None:
    path = _api_path(request, settings)
    if path in ALERT_STATION_PATHS or path.startswith(ALERT_STATION_PREFIXES):
        return
    if request.method in ("GET", "HEAD") and path in ALERT_STATION_GET_PATHS:
        return
    raise api_error(
        403,
        "An Alert Station screen can only show and handle Safety Alerts. "
        "Sign in normally for other work.",
        "alert_station_only",
    )


def _api_path(request: Request, settings: Settings) -> str:
    path = request.url.path
    if path.startswith(settings.api_prefix):
        path = path[len(settings.api_prefix) :]
    return path.rstrip("/") or "/"


def _check_mfa_gates(
    request: Request, settings: Settings, user: User, session: UserSession, clinic: Clinic
) -> None:
    """A pending second step allows only finishing sign-in (code or security key);
    Facility-required enrollment allows only the account security endpoints (authenticator app
    and security keys). Applies to every staff-session endpoint."""
    path = _api_path(request, settings)
    if session.mfa_pending:
        if path not in MFA_PENDING_PATHS and not path.startswith(MFA_PENDING_PREFIXES):
            raise api_error(
                401,
                "Finish signing in with the code from your authenticator app or your security key.",
                "mfa_pending",
            )
        return
    if mfa.enrollment_required(user, clinic) and not (
        path in MFA_ENROLLMENT_PATHS or path.startswith(MFA_ENROLLMENT_PREFIXES)
    ):
        raise api_error(
            403,
            "Your Facility requires two-step sign-in. Set it up under 'My security' first.",
            "mfa_enrollment_required",
        )


async def bind_request_client(request: Request, settings: AppSettings) -> mfa.ClientInfo:
    """The requesting device (for sign-in failure counting), bound for this request.

    Async on purpose: it runs in the request's own context, so the binding is visible to the
    sync dependencies and endpoint that FastAPI then runs in worker threads (each gets a copy
    of this context), e.g. the two-step check inside report approval."""
    client = mfa.client_info(request, settings)
    mfa.bind_client(client)
    return client


RequestClient = Annotated[mfa.ClientInfo, Depends(bind_request_client)]


def get_current_user_allow_password_change(
    request: Request, db: DbSession, settings: AppSettings, client: RequestClient
) -> CurrentUser:
    """Signed-in user, even if they still must change a temporary password."""
    current = _load_session(request, db, settings)
    current.client = client
    return current


def get_current_user(
    current: Annotated[CurrentUser, Depends(get_current_user_allow_password_change)],
) -> CurrentUser:
    """Signed-in user who has set their own password."""
    if current.user.must_change_password:
        raise HTTPException(status_code=403, detail="Please change your temporary password first.")
    return current


Staff = Annotated[CurrentUser, Depends(get_current_user)]


def require_roles(*roles: str, permission: str | None = None) -> Callable[..., CurrentUser]:
    """Dependency: the user holds at least one of `roles` (and `permission`, if given)."""

    def checker(current: Staff) -> CurrentUser:
        if roles and not current.has_role(*roles):
            raise HTTPException(status_code=403, detail="You do not have permission to do this.")
        if permission and not current.has_permission(permission):
            raise HTTPException(status_code=403, detail="You do not have permission to do this.")
        return current

    return checker


def require_permission(permission: str) -> Callable[..., CurrentUser]:
    def checker(current: Staff) -> CurrentUser:
        if not current.has_permission(permission):
            raise HTTPException(status_code=403, detail="You do not have permission to do this.")
        return current

    return checker


def not_found() -> HTTPException:
    """Same answer for 'missing' and 'belongs to another Facility' (never confirm existence)."""
    return HTTPException(status_code=404, detail="Not found.")


def get_owned(db: Session, model, record_id: uuid.UUID, clinic_id: uuid.UUID):
    """Fetch a clinic-scoped row or raise 404."""
    row = db.get(model, record_id)
    if row is None or getattr(row, "clinic_id", None) != clinic_id:
        raise not_found()
    return row
