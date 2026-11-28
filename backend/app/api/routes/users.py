"""Staff User management (Facility Admin)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import AppSettings, CurrentUser, DbSession, Staff, get_owned, require_roles
from app.core.errors import api_error
from app.core.security import hash_password, password_problem
from app.models import Department, User, UserSession, WebAuthnCredential
from app.models.constants import CLINICIAN, FACILITY_ADMIN, TECHNICAL_ADMIN
from app.schemas.ops import (
    ClinicianList,
    Page,
    PasswordReset,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import audit, mfa
from app.services.clock import utcnow

router = APIRouter(prefix="/users", tags=["users"])

Admin = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN))]


def user_out(user: User, has_keys: bool | None = None) -> dict:
    """``has_keys`` (security keys registered) may be pre-computed for lists."""
    mfa_on = mfa.totp_enabled(user) or (
        has_keys if has_keys is not None else mfa.webauthn_key_count(user) > 0
    )
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "roles": user.roles or [],
        "permissions": user.permissions or [],
        "department_ids": user.department_ids or [],
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
        "mfa_enabled": mfa_on,
        "created_at": user.created_at,
    }


def _check_departments(db, clinic_id: uuid.UUID, department_ids: list[uuid.UUID]) -> list[str]:
    if not department_ids:
        return []
    found = set(
        db.scalars(
            select(Department.id).where(
                Department.clinic_id == clinic_id, Department.id.in_(department_ids)
            )
        )
    )
    if len(found) != len(department_ids):
        raise api_error(
            422,
            "Choose departments from this Facility.",
            details=[{"field": "body.department_ids", "message": "Unknown department."}],
        )
    return [str(d) for d in department_ids]


def _password_ok(password: str) -> None:
    problem = password_problem(password)
    if problem:
        raise api_error(
            422,
            problem,
            details=[{"field": "body.temporary_password", "message": problem}],
        )


def _revoke_sessions(db, user_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def _is_active_admin(roles: list[str], is_active: bool) -> bool:
    return is_active and FACILITY_ADMIN in roles


@router.get("", response_model=Page[UserOut])
def list_users(
    current: Admin,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    query = select(User).where(User.clinic_id == current.clinic_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    users = list(
        db.scalars(
            query.order_by(func.lower(User.full_name), User.username)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    with_keys = set()
    if users:
        with_keys = set(
            db.scalars(
                select(WebAuthnCredential.user_id)
                .where(WebAuthnCredential.user_id.in_([u.id for u in users]))
                .distinct()
            )
        )
    return {
        "items": [user_out(u, has_keys=u.id in with_keys) for u in users],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/clinicians", response_model=ClinicianList)
def list_clinicians(current: Staff, db: DbSession) -> dict:
    users = db.scalars(
        select(User)
        .where(
            User.clinic_id == current.clinic_id,
            User.is_active.is_(True),
            User.roles.contains([CLINICIAN]),
        )
        .order_by(func.lower(User.full_name))
    )
    return {
        "items": [
            {"id": u.id, "full_name": u.full_name, "department_ids": u.department_ids or []}
            for u in users
        ]
    }


@router.post("", status_code=201, response_model=UserOut)
def create_user(body: UserCreate, current: Admin, db: DbSession) -> dict:
    _password_ok(body.temporary_password)
    department_ids = _check_departments(db, current.clinic_id, body.department_ids)
    taken = db.scalar(select(User.id).where(func.lower(User.username) == body.username))
    if taken is not None:
        raise HTTPException(status_code=409, detail="This username is already taken.")
    user = User(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        username=body.username,
        full_name=body.full_name,
        password_hash=hash_password(body.temporary_password),
        roles=list(body.roles),
        permissions=list(body.permissions),
        department_ids=department_ids,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    audit.record(
        db,
        action="user.create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=user.id,
        details={"roles": user.roles, "permissions": user.permissions},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This username is already taken.") from None
    return user_out(user)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, current: Admin, db: DbSession) -> dict:
    user = get_owned(db, User, user_id, current.clinic_id)
    roles_before = list(user.roles or [])
    changes: dict = {}
    if body.full_name is not None and body.full_name != user.full_name:
        changes["full_name"] = body.full_name
    if body.roles is not None:
        roles = list(body.roles)
        # Technical Admin is assigned at installation and is never removed here.
        if TECHNICAL_ADMIN in roles_before:
            roles.append(TECHNICAL_ADMIN)
        if sorted(roles) != sorted(roles_before):
            changes["roles"] = roles
    if body.permissions is not None and sorted(body.permissions) != sorted(user.permissions or []):
        changes["permissions"] = list(body.permissions)
    if body.department_ids is not None:
        department_ids = _check_departments(db, current.clinic_id, body.department_ids)
        if sorted(department_ids) != sorted(user.department_ids or []):
            changes["department_ids"] = department_ids
    if body.is_active is not None and body.is_active != user.is_active:
        changes["is_active"] = body.is_active

    if changes.get("is_active") is False and user.id == current.id:
        raise HTTPException(status_code=409, detail="You cannot deactivate your own account.")
    if user.id == current.id and ("roles" in changes or "permissions" in changes):
        # Nobody grants themselves clinical roles or the approver permission (threat model
        # D-10): another Facility Admin must make the change.
        raise api_error(
            409,
            "You cannot change your own roles or permissions. Ask another Facility Admin.",
            "self_role_change_not_allowed",
        )
    roles_after = changes.get("roles", roles_before)
    active_after = changes.get("is_active", user.is_active)
    if _is_active_admin(roles_before, user.is_active) and not _is_active_admin(
        roles_after, active_after
    ):
        other_admins = db.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.clinic_id == current.clinic_id,
                User.id != user.id,
                User.is_active.is_(True),
                User.roles.contains([FACILITY_ADMIN]),
            )
        )
        if not other_admins:
            raise HTTPException(
                status_code=409,
                detail="The Facility needs at least one active Facility Admin.",
            )

    if not changes:
        return user_out(user)
    for field, value in changes.items():
        setattr(user, field, value)
    if changes.get("is_active") is False:
        _revoke_sessions(db, user.id)
    audit.record(
        db,
        action="user.update",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=user.id,
        details={
            "changed": sorted(changes),
            "roles_before": roles_before,
            "roles_after": roles_after,
        },
    )
    db.commit()
    return user_out(user)


@router.post("/{user_id}/reset-password", response_model=UserOut)
def reset_password(user_id: uuid.UUID, body: PasswordReset, current: Admin, db: DbSession) -> dict:
    user = get_owned(db, User, user_id, current.clinic_id)
    if user.id == current.id:
        raise HTTPException(
            status_code=409, detail="Use 'Change password' to change your own password."
        )
    _password_ok(body.temporary_password)
    now = utcnow()
    user.password_hash = hash_password(body.temporary_password)
    user.must_change_password = True
    user.password_changed_at = now
    _revoke_sessions(db, user.id)
    audit.record(
        db,
        action="user.reset_password",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    return user_out(user)


@router.post("/{user_id}/mfa/reset", response_model=UserOut)
def reset_mfa(user_id: uuid.UUID, current: Admin, db: DbSession) -> dict:
    """Turn off another user's two-step sign-in (lost phone or security key): the
    authenticator app and every registered security key / passkey. They sign in with the
    password only and, if the Facility requires it, must set it up again before doing anything
    else."""
    user = get_owned(db, User, user_id, current.clinic_id)
    if user.id == current.id:
        raise api_error(
            409,
            "You cannot reset your own two-step sign-in. Ask another Facility Admin.",
            "self_reset_not_allowed",
        )
    was_enabled = mfa.is_enabled(user, db)
    keys_removed = mfa.clear(user, db)
    _revoke_sessions(db, user.id)
    audit.record(
        db,
        action="user.mfa_reset",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=user.id,
        details={"was_enabled": was_enabled, "keys_removed": keys_removed},
    )
    db.commit()
    return user_out(user)


@router.post("/{user_id}/unlock", response_model=UserOut)
def unlock_user(user_id: uuid.UUID, current: Admin, db: DbSession, settings: AppSettings) -> dict:
    """End a sign-in lockout for another user now (after checking it was really them): failed
    attempts before this moment no longer count. Device limits are not affected."""
    user = get_owned(db, User, user_id, current.clinic_id)
    if user.id == current.id:
        raise api_error(
            409,
            "You cannot unlock your own account. Ask another Facility Admin.",
            "self_unlock_not_allowed",
        )
    audit.record(
        db,
        action=mfa.UNLOCK_ACTION,
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=user.id,
        details=mfa.unlock_details(user.username, settings),
    )
    db.commit()
    return user_out(user)
