"""Re-encrypt every stored two-step (TOTP) secret with the current MFA_ENCRYPTION_KEY.

Rotation steps:
  1. Put the old key into MFA_ENCRYPTION_KEY_PREVIOUS and the new key into MFA_ENCRYPTION_KEY.
  2. Restart the API (both keys now decrypt; new secrets use the new key).
  3. Run:  uv run python -m scripts.rotate_mfa_key
  4. When it reports 0 failed, remove MFA_ENCRYPTION_KEY_PREVIOUS and restart again.
Secrets that cannot be decrypted with any configured key are left unchanged and counted as
failed; those users need an admin "Reset two-step sign-in".
"""

import sys

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.services import audit, mfa


def main() -> int:
    settings = get_settings()
    with Session(get_engine()) as db:
        done, failed = mfa.reencrypt_all(db, settings)
        audit.record(
            db,
            action="system.mfa_key_rotated",
            clinic_id=None,
            actor_type="system",
            details={"reencrypted": done, "failed": failed},
        )
        db.commit()
    print(f"Re-encrypted {done} two-step secret(s); {failed} could not be decrypted.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
