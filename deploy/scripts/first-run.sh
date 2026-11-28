#!/bin/sh
# First run on a new server: create the real Facility and its first Facility Admin.
#   first-run.sh "City Hospital OPD" [admin-username]
# Prints a temporary admin password ONCE (it must be changed at first sign-in).
# The database schema is created by the one-shot "migrate" service (compose.sh up -d).
. "$(dirname "$0")/_common.sh"
require_env_file
[ -n "${1:-}" ] || { echo "usage: first-run.sh \"<Facility name>\" [admin-username]"; exit 2; }
echo "Waiting for the API to become healthy..."
i=0
until [ "$(dc ps --format '{{.Health}}' api 2>/dev/null)" = "healthy" ]; do
  i=$((i + 1))
  [ "$i" -le 60 ] || { echo "API is not healthy (migrate: $(migrate_state)); check: compose.sh logs migrate api"; exit 1; }
  sleep 5
done
echo "migrate: $(migrate_state)"
dc exec -T api alembic current
dc exec -T api python -m scripts.setup_facility --name "$1" --admin-username "${2:-admin}"
"$(dirname "$0")/export-ca.sh" || true
