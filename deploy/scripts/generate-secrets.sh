#!/bin/sh
# Generate the secrets MediDesk needs.
#   generate-secrets.sh          print new values (copy them into deploy/.env.production)
#   generate-secrets.sh --fill   replace every "CHANGE_ME..." secret in the env file in place
. "$(dirname "$0")/_common.sh"

values() {
  echo "SESSION_SECRET=$(rand_urlsafe 48)"
  echo "MFA_ENCRYPTION_KEY=$(fernet_key)"
  echo "POSTGRES_SUPERUSER_PASSWORD=$(rand_hex 24)"
  echo "POSTGRES_OWNER_PASSWORD=$(rand_hex 24)"
  echo "POSTGRES_APP_PASSWORD=$(rand_hex 24)"
  echo "BACKUP_ENCRYPTION_PASSPHRASE=$(rand_urlsafe 32)"
}

if [ "${1:-}" = "--fill" ]; then
  require_env_file
  # Split on the FIRST "=" only (IFS splitting would drop the Fernet key's "=" padding).
  values | while IFS= read -r line; do
    key=${line%%=*}
    value=${line#*=}
    case "$(env_value "$key")" in
      CHANGE_ME*|"") set_env_value "$key" "$value"; echo "filled $key" ;;
      *) echo "kept   $key (already set)" ;;
    esac
  done
  chmod 600 "$ENV_FILE" 2>/dev/null || true
  rm -f "$ENV_FILE".bak-* "$ENV_FILE".baklist.*
  echo "Done. Store a copy of the env file in the hospital's password safe:"
  echo "without BACKUP_ENCRYPTION_PASSPHRASE the off-site backups cannot be decrypted."
else
  values
fi
