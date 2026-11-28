#!/bin/sh
# Point-in-time recovery of the WHOLE database server to a moment in the past (e.g. just
# before data was damaged). Everything written after that moment is rolled back.
#   pitr-restore.sh <base backup folder> "<target time>" [--yes]
#   pitr-restore.sh base-20261115-013000 "2026-11-18 10:42:00+05:30"
#   pitr-restore.sh base-20261115-013000 latest          (replay all archived WAL)
# Pick the newest base backup taken BEFORE the target time ("backup-now.sh" / status shows them).
# The current data folder is kept (moved aside inside the volume), see docs/operations.md.
. "$(dirname "$0")/_common.sh"
require_env_file
base=${1:?usage: pitr-restore.sh <base backup folder> "<target time>|latest" [--yes]}
target=${2:?usage: pitr-restore.sh <base backup folder> "<target time>|latest" [--yes]}
if [ "${3:-}" != "--yes" ]; then
  printf 'This stops MediDesk and rewinds ALL data to %s. Type REWIND to continue: ' "$target"
  read -r answer
  [ "$answer" = REWIND ] || { echo "Cancelled."; exit 1; }
fi
dc stop api backup db
# The db service mounts deploy/scripts/container at /opt/medidesk.
dc run --rm --no-deps --entrypoint sh db /opt/medidesk/pitr-prepare.sh "$base" "$target"
dc up -d db
echo "Waiting for recovery to finish..."
i=0
until [ "$(dc ps --format '{{.Health}}' db 2>/dev/null)" = "healthy" ] \
      && [ "$(dc exec -T db psql -X -A -t -U postgres -d postgres -c 'SELECT pg_is_in_recovery()' 2>/dev/null | tr -d '\r')" = f ]; do
  i=$((i + 1)); [ "$i" -le 120 ] || { echo "Recovery did not finish; check: compose.sh logs db"; exit 1; }
  sleep 5
done
dc logs --no-color --since 30m db 2>&1 | grep -E "recovery stopping|selected new timeline|archive recovery complete" || true
# Remove the recovery settings so later base backups do not carry them.
dc exec -T db psql -X -q -v ON_ERROR_STOP=1 -U postgres -d postgres \
  -c "ALTER SYSTEM RESET restore_command" -c "ALTER SYSTEM RESET recovery_target_action" \
  -c "ALTER SYSTEM RESET recovery_target_time" -c "SELECT pg_reload_conf()" > /dev/null
# The recovered server has the logins, passwords and grants of the target moment (possibly
# before a password rotation or before the two-login upgrade): bring them back in line with
# the env file, re-apply ownership and grants, and verify.
echo "Database logins, ownership and grants:"
db_logins "$(env_value POSTGRES_OWNER_PASSWORD)" "$(env_value POSTGRES_APP_PASSWORD)" \
  || { echo "FAILED: logins (fix, then run upgrade-db-roles.sh)"; exit 1; }
db_roles apply > /dev/null || { echo "FAILED: ownership/grants (run upgrade-db-roles.sh)"; exit 1; }
db_roles verify || { echo "FAILED: verification (run upgrade-db-roles.sh)"; exit 1; }
dc up -d api backup
dc exec -T backup sh /opt/medidesk/backup.sh base
echo "Point-in-time recovery complete; a fresh base backup was taken on the new timeline."
echo "Check the data, then delete the moved-aside folder (docs/operations.md, 'Point-in-time recovery')."
