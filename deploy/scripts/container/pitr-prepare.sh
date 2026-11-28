#!/bin/sh
# Point-in-time recovery: prepare the database data folder from a base backup so that
# PostgreSQL replays archived WAL up to a chosen moment on its next start.
# Runs INSIDE a one-off "db" container (as root; it hands the folder back to the postgres
# user) with the db service STOPPED:
#
#   docker compose ... run --rm --no-deps --entrypoint sh db /opt/medidesk/pitr-prepare.sh <base> "<target>"
#   (the db service mounts deploy/scripts/container at /opt/medidesk)
#
#   <base>    a folder in backups/base, e.g. base-20261115-013000 (the newest one BEFORE the target)
#   <target>  "2026-11-18 10:42:00+05:30" (a moment just before the damage) or "latest"
#
# The current data folder is NOT deleted: it is moved aside to <PGDATA>.before-pitr-<time>
# in the same volume (needs free space equal to the database size).
# See docs/operations.md, "Point-in-time recovery".
set -eu
umask 077
base=/backups/base/${1:?usage: pitr-prepare.sh <base backup folder> <target time|latest>}
target=${2:?usage: pitr-prepare.sh <base backup folder> <target time|latest>}
PGDATA=${PGDATA:-/var/lib/postgresql/18/docker}

[ -f "$base/base.tar.gz" ] && [ -f "$base/pg_wal.tar.gz" ] || { echo "Not a base backup: $base"; exit 1; }
if [ -f "$PGDATA/postmaster.pid" ]; then
  echo "PostgreSQL seems to be running on $PGDATA (postmaster.pid exists); stop the db service first."
  exit 1
fi
pg_verifybackup --quiet --no-parse-wal --ignore=START_WAL "$base" || { echo "Base backup failed verification."; exit 1; }

if [ -d "$PGDATA" ] && [ -n "$(ls -A "$PGDATA" 2>/dev/null)" ]; then
  aside="$PGDATA.before-pitr-$(date +%Y%m%d-%H%M%S)"
  mv "$PGDATA" "$aside"
  echo "Current data moved aside to $aside (delete it once the recovery is confirmed)."
fi
mkdir -p "$PGDATA"
chmod 700 "$PGDATA"
tar -xzf "$base/base.tar.gz" -C "$PGDATA"
mkdir -p "$PGDATA/pg_wal"
tar -xzf "$base/pg_wal.tar.gz" -C "$PGDATA/pg_wal"

# Drop recovery settings left over from an earlier recovery (they travel inside base backups).
sed -i -e '/^# --- added by pitr-prepare/d' -e '/^restore_command[ =]/d' -e '/^recovery_target/d' \
  "$PGDATA/postgresql.auto.conf"
{
  echo "# --- added by pitr-prepare.sh $(date '+%Y-%m-%d %H:%M:%S %Z'); reset automatically by pitr-restore ---"
  echo "restore_command = 'gunzip -c /backups/wal/%f.gz > %p'"
  echo "recovery_target_action = 'promote'"
  if [ "$target" != latest ]; then echo "recovery_target_time = '$target'"; fi
} >> "$PGDATA/postgresql.auto.conf"
touch "$PGDATA/recovery.signal"
[ "$(id -u)" != 0 ] || chown -R postgres:postgres "$PGDATA"
echo "Prepared $PGDATA from $(basename "$base"), recovery target: $target."
echo "Next: start the db service and watch its log for 'database system is ready to accept connections'."
