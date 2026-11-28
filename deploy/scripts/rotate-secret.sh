#!/bin/sh
# Rotate a secret and restart what uses it. Keeps a mode-600 timestamped copy of the env file while it runs, deleted after success.
#   rotate-secret.sh session                new SESSION_SECRET (API restarts; ~15 s outage)
#   rotate-secret.sh db-app-password        new password for the runtime login (POSTGRES_APP_USER)
#   rotate-secret.sh db-owner-password      new password for the schema owner (POSTGRES_OWNER_USER)
#   rotate-secret.sh db-superuser-password  new password for the postgres superuser (backups)
#   rotate-secret.sh backup-passphrase      new off-site encryption passphrase (new dumps only)
#   rotate-secret.sh mfa-key                refused (see docs/operations.md, "Key rotation")
. "$(dirname "$0")/_common.sh"
require_env_file
case "${1:-}" in
  session)
    set_env_value SESSION_SECRET "$(rand_urlsafe 48)"
    dc up -d --no-deps api
    ;;
  db-app-password | db-owner-password)
    owner_pw=$(env_value POSTGRES_OWNER_PASSWORD)
    runtime_pw=$(env_value POSTGRES_APP_PASSWORD)
    new=$(rand_hex 24)
    if [ "$1" = db-app-password ]; then runtime_pw=$new; key=POSTGRES_APP_PASSWORD
    else owner_pw=$new; key=POSTGRES_OWNER_PASSWORD; fi
    # Both passwords are (re)set through stdin; the unchanged one keeps its env-file value.
    db_logins "$owner_pw" "$runtime_pw" || { echo "FAILED: could not change the password"; exit 1; }
    set_env_value "$key" "$new"
    if [ "$1" = db-app-password ]; then
      # Only the API holds the runtime login: recreate it.
      dc up -d --no-deps api
    else
      # Only the one-shot migrate service holds the schema owner login: recreate and run it
      # once now (nothing to migrate), which also proves the new password works.
      run_migrate || { echo "FAILED: migrate with the new owner password (compose.sh logs migrate)"; exit 1; }
      echo "migrate: $(migrate_state)"
    fi
    ;;
  db-superuser-password)
    new=$(rand_hex 24)
    printf "ALTER ROLE postgres PASSWORD '%s';\n" "$new" \
      | dc exec -T db psql -X -q -v ON_ERROR_STOP=1 -U postgres -d postgres \
      || { echo "FAILED: could not change the password"; exit 1; }
    set_env_value POSTGRES_SUPERUSER_PASSWORD "$new"
    dc up -d --no-deps backup
    ;;
  backup-passphrase)
    echo "Off-site copies made BEFORE now still need the OLD passphrase. Keep it in the password safe."
    set_env_value BACKUP_ENCRYPTION_PASSPHRASE "$(rand_urlsafe 32)"
    dc up -d --no-deps backup
    ;;
  mfa-key)
    echo "Refused: MFA_ENCRYPTION_KEY encrypts every enrolled TOTP secret. Changing it without"
    echo "re-encryption support in the application would lock out every MFA user."
    echo "See docs/operations.md, 'Key rotation'."
    exit 1
    ;;
  *)
    echo "usage: rotate-secret.sh session|db-app-password|db-owner-password|db-superuser-password|backup-passphrase"
    exit 2
    ;;
esac
# Success: the plaintext backup copies of the env file are removed (they are kept only on failure).
if [ -n "${ENV_BAKS_LIST:-}" ] && [ -f "$ENV_BAKS_LIST" ]; then
  while IFS= read -r f; do rm -f "$f"; done < "$ENV_BAKS_LIST"
  rm -f "$ENV_BAKS_LIST"
fi
echo "Rotated. Update the copy in the hospital's password safe. The previous env file copy was"
echo "deleted after the successful rotation (it is kept only if a step above fails)."
