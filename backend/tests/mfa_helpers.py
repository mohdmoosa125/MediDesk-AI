"""Two-step sign-in helpers for tests: enable TOTP directly in the database, make codes,
sign in through both steps."""

import time

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import User
from app.services import mfa
from app.services.clock import utcnow
from tests.factories import PASSWORD


def enable_mfa(db: Session, user: User, settings: Settings) -> tuple[str, list[str]]:
    """Turn on TOTP for `user`; returns (base32 secret, recovery codes)."""
    secret = mfa.new_secret()
    codes = mfa.new_recovery_codes()
    user.mfa_secret_encrypted = mfa.encrypt_secret(secret, settings)
    user.mfa_enabled_at = utcnow()
    user.mfa_recovery_hashes = [mfa.hash_recovery_code(c) for c in codes]
    user.mfa_last_used_step = None
    db.commit()
    return secret, codes


def code_for(secret: str, steps_ahead: int = 0) -> str:
    """The TOTP code for now (+ `steps_ahead` 30-second steps; ±1 is accepted)."""
    key = mfa._secret_bytes(secret)
    return mfa.totp(key, time.time() + steps_ahead * mfa.TOTP_STEP_SECONDS)


def login_password_only(client, user, **extra):
    return client.post(
        "/api/v1/auth/login",
        json={"username": user.username, "password": PASSWORD, **extra},
    )


def sign_in_with_mfa(make_client, user, secret: str, steps_ahead: int = 0):
    """A client signed in through both steps."""
    client = make_client()
    response = login_password_only(client, user)
    assert response.status_code == 200, response.text
    assert response.json()["mfa"]["pending"] is True
    verified = client.post("/api/v1/auth/mfa/verify", json={"code": code_for(secret, steps_ahead)})
    assert verified.status_code == 200, verified.text
    return client
