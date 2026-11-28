"""Staff users, sign-in sessions and departments."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    username: Mapped[str] = mapped_column(String(64))
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    # e.g. ["clinician"], ["registration_staff"], ["clinician", "facility_admin"]
    roles: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # e.g. ["clinician_approver", "alert_responder"]
    permissions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Departments this user works in (clinicians' review queues, alert routing).
    department_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Two-step sign-in (TOTP, RFC 6238). The secret is encrypted at rest; recovery codes
    # are stored as hashes; last_used_step blocks replay of the same code.
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(Text)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_recovery_hashes: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    mfa_last_used_step: Mapped[int | None] = mapped_column(BigInteger)


class UserSession(Base):
    """Server-side sign-in session. The cookie holds a random token; only its hash is stored."""

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Re-checked on approval (clinician must have signed in recently).
    authenticated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Alert Station sessions are exempt from the idle timeout.
    alert_station: Mapped[bool] = mapped_column(Boolean, default=False)
    # Password accepted but the second step (TOTP) is still owed: the session can only
    # call /auth/mfa/verify and /auth/logout.
    mfa_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Last request of any kind, including background polling: "screen is open" (presence).
    # last_seen_at counts only user activity (idle timeout).
    last_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Pending WebAuthn ceremony (security key / passkey): challenge (base64url), what it is for
    # ("register" | "authenticate") and when it expires. Single use.
    webauthn_challenge: Mapped[str | None] = mapped_column(String(128))
    webauthn_purpose: Mapped[str | None] = mapped_column(String(16))
    webauthn_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Last time this session passed the second step (sign-in or step-up before approval).
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebAuthnCredential(Base):
    """A security key or passkey registered as a second sign-in factor (phishing-resistant).
    Only the public key is stored; the private key never leaves the device."""

    __tablename__ = "webauthn_credentials"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # Credential id from the authenticator (base64url, unique across the server).
    credential_id: Mapped[str] = mapped_column(String(512), unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    transports: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    aaguid: Mapped[str | None] = mapped_column(String(64))
    # Name the user gave it, e.g. "Blue YubiKey" (no patient data).
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Department(TimestampMixin, Base):
    """An OPD specialty within a Facility, e.g. General Medicine OPD."""

    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("clinic_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(8))  # used in token numbers, e.g. "GM"
    questionnaire_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("questionnaires.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Counter(Base):
    """Per-scope sequence (patient numbers per clinic, tokens per department per day)."""

    __tablename__ = "counters"
    __table_args__ = (CheckConstraint("value >= 0", name="value_non_negative"),)

    scope: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)
