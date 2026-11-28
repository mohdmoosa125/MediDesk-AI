# Shared helpers for the MediDesk AI operator scripts (sourced, not run).
# Environment overrides: MEDIDESK_ENV_FILE (default deploy/.env.production),
# MEDIDESK_PROJECT (default medidesk-prod), MEDIDESK_LOG_DIR (default deploy/logs).
set -eu
DEPLOY_DIR=$(cd "$(dirname "$0")/.." && pwd)
ENV_FILE=${MEDIDESK_ENV_FILE:-$DEPLOY_DIR/.env.production}
PROJECT=${MEDIDESK_PROJECT:-medidesk-prod}
COMPOSE_FILE_PATH=$DEPLOY_DIR/docker-compose.prod.yml
# Git Bash on Windows: hand docker Windows-style host paths and stop it rewriting
# container paths such as /data/... (no effect on Linux).
if command -v cygpath >/dev/null 2>&1; then
  export MSYS_NO_PATHCONV=1
  DEPLOY_DIR=$(cygpath -m "$DEPLOY_DIR")
  ENV_FILE=$(cygpath -m "$ENV_FILE")
  COMPOSE_FILE_PATH=$(cygpath -m "$COMPOSE_FILE_PATH")
fi

require_env_file() {
  if [ ! -f "$ENV_FILE" ]; then
    echo "Env file not found: $ENV_FILE"
    echo "Copy deploy/.env.production.example to deploy/.env.production and fill it in first."
    exit 1
  fi
}

dc() { docker compose -p "$PROJECT" -f "$COMPOSE_FILE_PATH" --env-file "$ENV_FILE" "$@"; }

# Value of KEY in the env file (last occurrence, surrounding quotes removed).
env_value() {
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

# Replace KEY=... in the env file (keeps a timestamped copy of the previous file).
set_env_value() {
  # Backup copy: mode 600 from creation (umask), listed in ENV_BAKS_LIST so a caller can delete it.
  bak="$ENV_FILE.bak-$(date +%Y%m%d-%H%M%S)"
  ( umask 077; cp "$ENV_FILE" "$bak" )
  chmod 600 "$bak" 2>/dev/null || true
  echo "$bak" >> "${ENV_BAKS_LIST:=$ENV_FILE.baklist.$$}"
  if grep -q "^$1=" "$ENV_FILE"; then
    tmp="$ENV_FILE.tmp.$$"
    awk -v k="$1" -v v="$2" 'BEGIN { FS = OFS = "=" } $1 == k { print k "=" v; next } { print }' \
      "$ENV_FILE" > "$tmp" && cat "$tmp" > "$ENV_FILE" && rm -f "$tmp"
  else
    printf '%s=%s\n' "$1" "$2" >> "$ENV_FILE"
  fi
}

rand_hex() { od -An -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }
rand_urlsafe() { head -c "$1" /dev/urandom | base64 | tr '+/' '-_' | tr -d '=\n'; }
# Fernet key: url-safe base64 of 32 random bytes, with padding (44 characters).
fernet_key() { head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '\n'; }

# First host name / IP from MEDIDESK_SITE_ADDRESSES (scheme and port removed).
first_site() {
  env_value MEDIDESK_SITE_ADDRESSES | cut -d, -f1 | tr -d ' ' | sed -e 's#^https\?://##' -e 's#:[0-9]*$##'
}

# ---------------------------------------------------------------- database logins
# Two logins (docs/operations.md, "Database logins"): the schema owner (POSTGRES_OWNER_USER,
# migrations and restores only) and the runtime login of the API (POSTGRES_APP_USER).
db_name() { v=$(env_value POSTGRES_DB_NAME); echo "${v:-medidesk}"; }
db_owner() { v=$(env_value POSTGRES_OWNER_USER); echo "${v:-medidesk_owner}"; }
db_runtime() { v=$(env_value POSTGRES_APP_USER); echo "${v:-medidesk}"; }

# db-roles.sh inside the db container: db_roles apply|verify (on the live database).
db_roles() {
  dc exec -T -e MEDIDESK_DB_OWNER="$(db_owner)" -e MEDIDESK_DB_USER="$(db_runtime)" \
    db sh /opt/medidesk/db-roles.sh "$1" "${2:-$(db_name)}"
}

# Create missing logins and set both passwords: db_logins <owner password> <runtime password>.
# The passwords go through stdin, never onto a command line.
db_logins() {
  printf '%s\n%s\n' "$1" "$2" | dc exec -T -e MEDIDESK_DB_OWNER="$(db_owner)" \
    -e MEDIDESK_DB_USER="$(db_runtime)" db sh /opt/medidesk/db-roles.sh logins
}

# The one-shot "migrate" service (alembic upgrade head as the schema owner): prints its state,
# "exited 0" after a successful run.
migrate_state() { dc ps -a --format '{{.State}} {{.ExitCode}}' migrate 2>/dev/null | tr -d '\r'; }

# Run the migrations now (recreates the migrate container with the current settings, waits
# for it, exit code = its exit code). Normally "dc up -d" does this before starting the API.
run_migrate() { dc up -d --no-deps migrate >/dev/null && dc wait migrate >/dev/null; }

wait_healthy() { # $1 = service, $2 = attempts of 5 s
  i=0
  until [ "$(dc ps --format '{{.Health}}' "$1" 2>/dev/null)" = "healthy" ]; do
    i=$((i + 1)); [ "$i" -le "${2:-60}" ] || return 1
    sleep 5
  done
}
