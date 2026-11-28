"""Operator scripts: MFA key rotation and sign-everyone-out."""

from sqlalchemy import select

from app.models import UserSession
from app.services import mfa
from scripts import revoke_sessions
from tests.conftest import make_settings


def test_mfa_key_rotation_keeps_secrets_usable(db, facility):
    old = make_settings(mfa_encryption_key="old-key-" + "x" * 40)
    user = facility.approver
    secret = mfa.new_secret()
    user.mfa_secret_encrypted = mfa.encrypt_secret(secret, old)
    db.commit()

    new_only = make_settings(mfa_encryption_key="new-key-" + "y" * 40)
    rotating = make_settings(
        mfa_encryption_key="new-key-" + "y" * 40,
        mfa_encryption_key_previous="old-key-" + "x" * 40,
    )
    # During rotation both keys decrypt.
    assert mfa.decrypt_secret(user.mfa_secret_encrypted, rotating) == secret
    done, failed = mfa.reencrypt_all(db, rotating)
    db.commit()
    # Other tests in the shared DB use other keys, so only this user is asserted.
    assert done >= 1
    db.refresh(user)
    # After rotation the new key alone decrypts.
    assert mfa.decrypt_secret(user.mfa_secret_encrypted, new_only) == secret


def test_revoke_sessions_for_one_user(db, facility, make_client):
    make_client(facility.staff)
    make_client(facility.clinician)
    count = revoke_sessions.revoke(db, facility.staff.username)
    db.commit()
    assert count >= 1
    live = db.scalars(
        select(UserSession).where(
            UserSession.user_id == facility.staff.id, UserSession.revoked_at.is_(None)
        )
    ).all()
    assert live == []
    other = db.scalars(
        select(UserSession).where(
            UserSession.user_id == facility.clinician.id, UserSession.revoked_at.is_(None)
        )
    ).all()
    assert other
