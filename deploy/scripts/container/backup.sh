#!/bin/sh
# MediDesk AI backup tool. Runs INSIDE the "backup" container (postgres image, user 999).
# Operators call it through deploy/scripts/backup-now.*, restore.*, health-check.*.
#
#   backup.sh loop                 scheduler: nightly dump at BACKUP_TIME, weekly base backup
#   backup.sh dump [tag]           one pg_dump -Fc now (+ manifest, checksum, encrypted copy)
#   backup.sh base                 one base backup (pg_basebackup) now, then prune old WAL
#   backup.sh status               print backup state
#   backup.sh healthcheck          exit 0 if the last dump is < 26 h old
#   backup.sh list                 list dumps
#   backup.sh restore-check FILE   restore FILE into the scratch database (as the schema owner,
#                                  grants re-applied by db-roles.sh) and verify it
#   backup.sh swap-live            make the verified scratch database the live one
#   backup.sh drop-scratch         remove the scratch database
#
# Layout under /backups (a host folder, see MEDIDESK_BACKUP_DIR):
#   dumps/daily, dumps/weekly   medidesk-YYYYmmdd-HHMMSS.dump (+ .sha256, .manifest)
#   base/base-YYYYmmdd-HHMMSS   pg_basebackup tar files + backup_manifest + START_WAL
#   wal/                        archived WAL segments (*.gz), written by the db container
#   offsite/                    GPG-encrypted copies of the dumps, to copy off the server
#   status/                     last_dump_success, last_base_success, restore-drill.log
set -eu
umask 077

B=/backups
DUMPS=$B/dumps
BASE=$B/base
WAL=$B/wal
OFFSITE=$B/offsite
STATUS=$B/status
DB=${PGDATABASE:?PGDATABASE not set}
OWNER_USER=${MEDIDESK_DB_OWNER:-medidesk_owner}
HERE=$(dirname "$0")
SCRATCH=${DB}_restore_check
KEEP_DAILY=${BACKUP_KEEP_DAILY:-14}
KEEP_WEEKLY=${BACKUP_KEEP_WEEKLY:-8}
KEEP_BASE=${BASEBACKUP_KEEP:-4}
BASE_WEEKDAY=${BASEBACKUP_WEEKDAY:-7}
BACKUP_TIME=${BACKUP_TIME:-01:30}

log() { echo "$(date '+%Y-%m-%d %H:%M:%S %Z') backup: $*"; }
fail() { log "ERROR: $*"; date +%s > "$STATUS/last_failure" 2>/dev/null || true; return 1; }

ensure_dirs() {
  mkdir -p "$DUMPS/daily" "$DUMPS/weekly" "$BASE" "$WAL" "$OFFSITE" "$STATUS" "$B/restore-tmp"
}

# Seconds since the epoch stored in a status file, or 0.
stamp() { if [ -f "$STATUS/$1" ]; then cat "$STATUS/$1"; else echo 0; fi; }

# Keep the newest $3 files matching $2 in $1; remove the rest with their companions.
prune() {
  ls -1t "$1"/$2 2>/dev/null | tail -n +"$(( $3 + 1 ))" | while IFS= read -r f; do
    rm -f -- "$f" "$f.sha256" "${f%.dump}.manifest" "${f%.dump.gpg}.manifest"
    log "pruned $(basename "$f")"
  done
}

# alembic version + exact row count of every table, one "name=value" per line.
manifest() {
  if [ "$(psql -X -A -t -q -d "$1" -c "SELECT to_regclass('public.alembic_version') IS NOT NULL")" = t ]; then
    psql -X -A -t -q -v ON_ERROR_STOP=1 -d "$1" \
      -c "SELECT 'alembic_version=' || coalesce(string_agg(version_num, ','), 'none') FROM alembic_version"
  else
    echo "alembic_version=none"
  fi
  psql -X -A -t -q -v ON_ERROR_STOP=1 -d "$1" <<'SQL'
SELECT 'table.' || table_name || '=' ||
       (xpath('/row/c/text()',
              query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name),
                           false, true, '')))[1]::text
  FROM information_schema.tables
 WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
 ORDER BY table_name;
SQL
}

do_dump() {
  ensure_dirs
  tag=${1:-}
  name="medidesk-$(date +%Y%m%d-%H%M%S)${tag:+-$tag}"
  dir=$DUMPS/daily
  log "dump $name: starting"
  manifest "$DB" > "$dir/.$name.manifest.partial" || { fail "manifest query failed"; return 1; }
  pg_dump --format=custom --compress=6 --no-password --file="$dir/.$name.dump.partial" "$DB" \
    || { rm -f "$dir/.$name.dump.partial"; fail "pg_dump failed"; return 1; }
  # Integrity: the archive's table of contents must be readable.
  pg_restore --list "$dir/.$name.dump.partial" > /dev/null \
    || { fail "dump $name is unreadable"; return 1; }
  mv "$dir/.$name.dump.partial" "$dir/$name.dump"
  mv "$dir/.$name.manifest.partial" "$dir/$name.manifest"
  (cd "$dir" && sha256sum "$name.dump" > "$name.dump.sha256")
  if [ "$(date +%u)" = 7 ] && [ -z "$tag" ]; then
    cp -p "$dir/$name.dump" "$dir/$name.dump.sha256" "$dir/$name.manifest" "$DUMPS/weekly/"
    log "dump $name: kept as weekly copy"
  fi
  if [ -n "${BACKUP_ENCRYPTION_PASSPHRASE:-}" ]; then
    mkdir -p "$GNUPGHOME" && chmod 700 "$GNUPGHOME"
    printf '%s' "$BACKUP_ENCRYPTION_PASSPHRASE" | gpg --batch --yes --quiet --pinentry-mode loopback \
      --passphrase-fd 0 --symmetric --cipher-algo AES256 \
      --output "$OFFSITE/.$name.dump.gpg.partial" "$dir/$name.dump" \
      || { fail "encryption of $name failed"; return 1; }
    mv "$OFFSITE/.$name.dump.gpg.partial" "$OFFSITE/$name.dump.gpg"
    cp -p "$dir/$name.manifest" "$OFFSITE/$name.manifest"
    (cd "$OFFSITE" && sha256sum "$name.dump.gpg" > "$name.dump.gpg.sha256")
    prune "$OFFSITE" 'medidesk-*.dump.gpg' "$KEEP_DAILY"
  fi
  prune "$dir" 'medidesk-*.dump' "$KEEP_DAILY"
  prune "$DUMPS/weekly" 'medidesk-*.dump' "$KEEP_WEEKLY"
  date +%s > "$STATUS/last_dump_success"
  echo "$name" > "$STATUS/last_dump_name"
  log "dump $name: done ($(du -h "$dir/$name.dump" | cut -f1))"
}

# WAL file name from a timeline and an LSN like 0/5000028 (16 MB segments).
wal_name() {
  hi=$(echo "$2" | cut -d/ -f1); lo=$(echo "$2" | cut -d/ -f2)
  printf '%08X%08X%08X' "$1" "$((0x$hi))" "$(( 0x$lo >> 24 ))"
}

do_base() {
  ensure_dirs
  name="base-$(date +%Y%m%d-%H%M%S)"
  tmp=$BASE/.$name.partial
  log "base backup $name: starting"
  pg_basebackup --pgdata="$tmp" --format=tar --gzip --wal-method=stream \
    --checkpoint=fast --label="medidesk-$name" --no-password \
    || { rm -rf "$tmp"; fail "pg_basebackup failed"; return 1; }
  # Checksums of every file against backup_manifest (-n: WAL inside a tar is not parsed;
  # pg_basebackup already waited for all WAL the backup needs).
  pg_verifybackup --quiet --no-parse-wal "$tmp" \
    || { rm -rf "$tmp"; fail "base backup $name failed verification"; return 1; }
  tli=$(sed -n 's/.*"Timeline": *\([0-9][0-9]*\).*/\1/p' "$tmp/backup_manifest" | head -n 1)
  lsn=$(sed -n 's/.*"Start-LSN": *"\([0-9A-Fa-f]*\/[0-9A-Fa-f]*\)".*/\1/p' "$tmp/backup_manifest" | head -n 1)
  [ -n "$tli" ] && [ -n "$lsn" ] || { fail "cannot read WAL start of $name"; return 1; }
  wal_name "$tli" "$lsn" > "$tmp/START_WAL"
  mv "$tmp" "$BASE/$name"
  ls -1dt "$BASE"/base-* 2>/dev/null | tail -n +"$(( KEEP_BASE + 1 ))" | while IFS= read -r d; do
    rm -rf -- "$d"; log "pruned $(basename "$d")"
  done
  date +%s > "$STATUS/last_base_success"
  log "base backup $name: done ($(du -sh "$BASE/$name" | cut -f1)), WAL from $(cat "$BASE/$name/START_WAL")"
  cleanup_wal
}

# Remove archived WAL older than the oldest kept base backup (it can no longer be used).
cleanup_wal() {
  oldest=$(ls -1dt "$BASE"/base-* 2>/dev/null | tail -n 1)
  [ -n "$oldest" ] && [ -f "$oldest/START_WAL" ] || return 0
  start=$(cat "$oldest/START_WAL")
  pg_archivecleanup -x .gz "$WAL" "$start" || log "warning: WAL cleanup failed"
  for f in "$WAL"/*.backup.gz; do
    [ -e "$f" ] || continue
    prefix=$(basename "$f" | cut -c1-24)
    if [ "$(expr "$prefix" \< "$start")" = 1 ]; then rm -f -- "$f"; fi
  done
}

nightly() {
  do_dump || true
  if [ "$(date +%u)" = "$BASE_WEEKDAY" ] || ! ls -d "$BASE"/base-* > /dev/null 2>&1; then
    do_base || true
  fi
}

do_loop() {
  ensure_dirs
  log "scheduler started: nightly dump at $BACKUP_TIME ($(date +%Z)), base backup on weekday $BASE_WEEKDAY, keep $KEEP_DAILY daily / $KEEP_WEEKLY weekly / $KEEP_BASE base"
  # On a first install or an upgrade the "migrate" service applies migrations while we start:
  # wait (up to 10 minutes) for a schema version (the database init creates alembic_version
  # empty) so the catch-up dump captures the schema.
  waited=0
  until [ "$(psql -X -A -t -q -c "SELECT EXISTS (SELECT 1 FROM alembic_version)" 2>/dev/null)" = t ] \
        || [ "$waited" -ge 600 ]; do
    sleep 10; waited=$((waited + 10))
  done
  now=$(date +%s)
  if [ $(( now - $(stamp last_dump_success) )) -gt 86400 ]; then
    log "no dump in the last 24 h: running one now"
    do_dump || true
  fi
  if ! ls -d "$BASE"/base-* > /dev/null 2>&1; then
    log "no base backup yet: running one now"
    do_base || true
  fi
  while :; do
    now=$(date +%s)
    next=$(date -d "today $BACKUP_TIME" +%s)
    [ "$next" -gt "$now" ] || next=$(date -d "tomorrow $BACKUP_TIME" +%s)
    log "next run at $(date -d "@$next" '+%Y-%m-%d %H:%M %Z')"
    sleep $(( next - now ))
    nightly
  done
}

age() { echo $(( $(date +%s) - $(stamp "$1") )); }

do_status() {
  ensure_dirs
  echo "last dump:        $(cat "$STATUS/last_dump_name" 2>/dev/null || echo none) ($(( $(age last_dump_success) / 3600 )) h ago)"
  echo "last base backup: $(ls -1dt "$BASE"/base-* 2>/dev/null | head -n 1 | xargs -r basename) ($(( $(age last_base_success) / 3600 )) h ago)"
  echo "daily dumps:      $(ls -1 "$DUMPS"/daily/*.dump 2>/dev/null | wc -l)   weekly: $(ls -1 "$DUMPS"/weekly/*.dump 2>/dev/null | wc -l)   offsite (encrypted): $(ls -1 "$OFFSITE"/*.gpg 2>/dev/null | wc -l)"
  echo "archived WAL:     $(ls -1 "$WAL"/*.gz 2>/dev/null | wc -l) files, $(du -sh "$WAL" | cut -f1)"
  echo "backup folder:    $(du -sh "$B" | cut -f1) used, $(df -h "$B" | awk 'NR==2 {print $4}') free"
  psql -X -A -t -d postgres -c "SELECT 'WAL archiver:     archived=' || archived_count || ' failed=' || failed_count || ' last_ok=' || coalesce(last_archived_time::text,'never') || ' last_failure=' || coalesce(last_failed_time::text,'never') FROM pg_stat_archiver" || true
  if [ "$(stamp last_failure)" -gt "$(stamp last_dump_success)" ]; then
    echo "WARNING: the most recent backup attempt FAILED (see: docker compose logs backup)"
  fi
}

do_healthcheck() {
  [ "$(age last_dump_success)" -lt 93600 ]
}

resolve_file() {
  case "$1" in
    /*) echo "$1" ;;
    */*) echo "$B/$1" ;;
    *) for d in "$DUMPS/daily" "$DUMPS/weekly" "$OFFSITE" "$B/restore-tmp"; do
         if [ -f "$d/$1" ]; then echo "$d/$1"; return 0; fi
       done; echo "$B/$1" ;;
  esac
}

do_restore_check() {
  ensure_dirs
  [ -n "${1:-}" ] || { echo "usage: backup.sh restore-check <dump file>"; return 2; }
  file=$(resolve_file "$1")
  [ -f "$file" ] || { echo "Backup file not found: $file"; return 2; }
  [ "$SCRATCH" != "$DB" ] || { echo "refusing: scratch name equals live name"; return 2; }
  log "restore check of $(basename "$file") into scratch database '$SCRATCH'"
  if [ -f "$file.sha256" ]; then
    (cd "$(dirname "$file")" && sha256sum -c --status "$(basename "$file").sha256") \
      || { echo "FAIL: checksum mismatch for $file"; return 1; }
    echo "OK    checksum matches"
  fi
  manifest_file=${file%.gpg}; manifest_file=${manifest_file%.dump}.manifest
  case "$file" in
    *.gpg)
      [ -n "${BACKUP_ENCRYPTION_PASSPHRASE:-}" ] || { echo "FAIL: BACKUP_ENCRYPTION_PASSPHRASE not set"; return 1; }
      mkdir -p "$GNUPGHOME" && chmod 700 "$GNUPGHOME"
      plain=$B/restore-tmp/$(basename "${file%.gpg}")
      printf '%s' "$BACKUP_ENCRYPTION_PASSPHRASE" | gpg --batch --yes --quiet --pinentry-mode loopback \
        --passphrase-fd 0 --output "$plain" --decrypt "$file" || { echo "FAIL: cannot decrypt"; return 1; }
      echo "OK    decrypted"
      file=$plain ;;
  esac
  pg_restore --list "$file" > /dev/null || { echo "FAIL: not a readable pg_dump archive"; return 1; }
  echo "OK    archive readable"
  psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "DROP DATABASE IF EXISTS \"$SCRATCH\" WITH (FORCE)"
  psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "CREATE DATABASE \"$SCRATCH\" OWNER \"$OWNER_USER\""
  psql -X -q -v ON_ERROR_STOP=1 -d "$SCRATCH" -c "ALTER SCHEMA public OWNER TO \"$OWNER_USER\""
  # Objects are created by the schema owner; grants are not taken from the dump (a dump from
  # the earlier single-login layout has none) but re-applied by db-roles.sh and verified.
  pg_restore --no-password --exit-on-error --no-owner --no-privileges --role="$OWNER_USER" \
    --dbname="$SCRATCH" "$file" \
    || { echo "FAIL: pg_restore reported errors"; return 1; }
  echo "OK    restored into '$SCRATCH' (owner '$OWNER_USER')"
  sh "$HERE/db-roles.sh" apply "$SCRATCH" > /dev/null || { echo "FAIL: could not apply ownership and grants"; return 1; }
  result=0
  sh "$HERE/db-roles.sh" verify "$SCRATCH" || result=1
  manifest "$SCRATCH" > "$B/restore-tmp/restored.manifest"
  if [ -f "$manifest_file" ]; then
    while IFS='=' read -r key expected; do
      got=$(sed -n "s/^$key=//p" "$B/restore-tmp/restored.manifest")
      if [ "$got" = "$expected" ]; then
        printf 'OK    %-40s %s\n' "$key" "$got"
      elif [ "$key" = "alembic_version" ] || [ -z "$got" ]; then
        printf 'FAIL  %-40s expected %s, restored %s\n' "$key" "$expected" "${got:-missing}"; result=1
      elif [ "$key" = "table.audit_events" ] && [ "$got" -lt "$expected" ]; then
        printf 'FAIL  %-40s expected >= %s, restored %s\n' "$key" "$expected" "$got"; result=1
      else
        printf 'WARN  %-40s manifest %s, restored %s (rows written during the dump)\n' "$key" "$expected" "$got"
      fi
    done < "$manifest_file"
  else
    echo "WARN  no manifest next to the dump; restored row counts:"
    sed 's/^/      /' "$B/restore-tmp/restored.manifest"
  fi
  rm -f "$B/restore-tmp/"*.dump "$B/restore-tmp/restored.manifest"
  outcome=$([ "$result" = 0 ] && echo PASSED || echo FAILED)
  echo "$(date '+%Y-%m-%d %H:%M:%S %Z') restore-check $(basename "$1") $outcome" >> "$STATUS/restore-drill.log"
  log "restore check $outcome (scratch database '$SCRATCH' kept for inspection)"
  return "$result"
}

do_swap_live() {
  [ "$SCRATCH" != "$DB" ] || return 2
  exists=$(psql -X -A -t -d postgres -c "SELECT count(*) FROM pg_database WHERE datname = '$SCRATCH'")
  [ "$exists" = 1 ] || { echo "No verified scratch database '$SCRATCH'; run restore-check first."; return 2; }
  old="${DB}_before_restore_$(date +%Y%m%d_%H%M%S)"
  psql -X -v ON_ERROR_STOP=1 -d postgres <<SQL
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
 WHERE datname IN ('$DB', '$SCRATCH') AND pid <> pg_backend_pid();
ALTER DATABASE "$DB" RENAME TO "$old";
ALTER DATABASE "$SCRATCH" RENAME TO "$DB";
SQL
  echo "$(date '+%Y-%m-%d %H:%M:%S %Z') swap-live: previous database kept as $old" >> "$STATUS/restore-drill.log"
  log "live database replaced; the previous one is kept as '$old' (drop it once satisfied)"
}

do_drop_scratch() {
  psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "DROP DATABASE IF EXISTS \"$SCRATCH\" WITH (FORCE)"
  log "scratch database '$SCRATCH' removed"
}

cmd=${1:-status}
[ "$#" -gt 0 ] && shift
case "$cmd" in
  loop) do_loop ;;
  dump) do_dump "${1:-}" ;;
  base) do_base ;;
  status) do_status ;;
  healthcheck) do_healthcheck ;;
  list) ls -lh "$DUMPS/daily" "$DUMPS/weekly" "$OFFSITE" ;;
  restore-check) do_restore_check "${1:-}" ;;
  swap-live) do_swap_live ;;
  drop-scratch) do_drop_scratch ;;
  *) echo "unknown command: $cmd"; exit 2 ;;
esac
