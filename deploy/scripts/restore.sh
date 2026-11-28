#!/bin/sh
# Restore a backup. ALWAYS restores into the scratch database first and verifies it
# (checksum, readable archive, row counts against the backup's manifest, schema version,
# ownership by the schema owner and the runtime login's data-only grants, which are
# re-applied after the restore - so dumps from the earlier single-login layout work too).
#
#   restore.sh <dump file>                        verify only (restore drill); live data untouched
#   restore.sh <dump file> --replace-live         verify, then make it the live database
#   restore.sh <dump file> --replace-live --yes   (no confirmation prompt)
#
# <dump file>: a name shown by "backup-now.sh" or "compose.sh exec backup sh /opt/medidesk/backup.sh list",
# e.g. medidesk-20261118-013000.dump, dumps/weekly/<name>.dump or offsite/<name>.dump.gpg.
# --replace-live stops the API, takes a safety dump of the current data, swaps databases
# (the previous one is KEPT as <db>_before_restore_<time>), then starts the API again.
. "$(dirname "$0")/_common.sh"
require_env_file
file=${1:-}
[ "$#" -gt 0 ] && shift
replace=no
yes=no
for a in "$@"; do
  case "$a" in
    --replace-live) replace=yes ;;
    --yes) yes=yes ;;
    *) echo "unknown option $a"; exit 2 ;;
  esac
done
[ -n "$file" ] || { echo "usage: restore.sh <dump file> [--replace-live [--yes]]"; exit 2; }

db=$(env_value POSTGRES_DB_NAME); db=${db:-medidesk}
user=$(env_value POSTGRES_APP_USER); user=${user:-medidesk}
pass=$(env_value POSTGRES_APP_PASSWORD)
scratch="${db}_restore_check"

echo "== 1/3 Restore into scratch database '$scratch' and verify"
dc exec -T backup sh /opt/medidesk/backup.sh restore-check "$file" || { echo "RESTORE CHECK FAILED"; exit 1; }

echo "== 2/3 Schema version of the restored data (alembic current)"
# As the runtime login, on the scratch database (this also proves its read access after the
# re-applied grants). MIGRATION_DATABASE_URL is emptied: Alembic would prefer it, and the API
# settings refuse one with the same login as DATABASE_URL.
scratch_url="postgresql+psycopg://$user:$pass@db:5432/$scratch"
current=$(dc run --rm --no-deps -T -e RUN_MIGRATIONS=false \
  -e DATABASE_URL="$scratch_url" -e MIGRATION_DATABASE_URL= api alembic current 2>/dev/null || true)
heads=$(dc run --rm --no-deps -T -e RUN_MIGRATIONS=false api alembic heads 2>/dev/null || true)
echo "restored: ${current:-<none>}"
echo "release:  ${heads:-<unknown>}"
case "$current" in
  *"(head)"*) echo "OK    restored schema is at the newest version of this release" ;;
  "") echo "FAIL  could not read the schema version"; exit 1 ;;
  *) echo "INFO  restored schema is older; the migrate service upgrades it before the API starts" ;;
esac

if [ "$replace" = no ]; then
  dc exec -T backup sh /opt/medidesk/backup.sh drop-scratch
  echo "== 3/3 Restore drill PASSED. Live data was not touched (logged in backups/status/restore-drill.log)."
  exit 0
fi

echo "== 3/3 Replace the LIVE database '$db' with the verified restore"
if [ "$yes" != yes ]; then
  printf 'This replaces the live data. Type the database name (%s) to continue: ' "$db"
  read -r answer
  [ "$answer" = "$db" ] || { echo "Cancelled. The scratch database '$scratch' is kept."; exit 1; }
fi
dc stop api
dc exec -T backup sh /opt/medidesk/backup.sh dump pre-restore
dc exec -T backup sh /opt/medidesk/backup.sh swap-live
echo "Ownership and grants of the live database after the swap:"
db_roles verify || { echo "FAILED: run upgrade-db-roles.sh (it starts everything again)"; exit 1; }
# "up" runs the one-shot migrate service first (newer migrations, as the schema owner).
dc up -d api || { echo "FAILED: start (migrate: $(migrate_state); check: compose.sh logs migrate api)"; exit 1; }
echo "Waiting for the API..."
wait_healthy api 60 || { echo "API not healthy after restore; check: compose.sh logs migrate api"; exit 1; }
echo "Restore complete. The previous database is kept (name in backups/status/restore-drill.log)."
echo "Drop it after checking the restored data:"
echo "  compose.sh exec db psql -U postgres -c 'DROP DATABASE \"${db}_before_restore_<time>\"'"
