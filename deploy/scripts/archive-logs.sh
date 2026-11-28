#!/bin/sh
# Archive container logs per day into deploy/logs/YYYY/MM/<date>-<service>.log.gz and delete
# archives older than LOG_RETENTION_DAYS (default 400: DPDP Rules need >= 1 year, CERT-In
# 180 days; keep them on storage in India). Run daily (cron / Task Scheduler) and BEFORE
# every upgrade or "docker compose down" (recreated containers lose their Docker logs).
#   archive-logs.sh [days back, default 7]
. "$(dirname "$0")/_common.sh"
require_env_file
LOG_DIR=${MEDIDESK_LOG_DIR:-$DEPLOY_DIR/logs}
RETENTION=${LOG_RETENTION_DAYS:-400}
back=${1:-7}
services="db migrate api web backup"
for opt in stt egress-proxy; do
  if dc ps --services 2>/dev/null | grep -qx "$opt"; then services="$services $opt"; fi
done
i=1
while [ "$i" -le "$back" ]; do
  day=$(date -d "-$i day" +%Y-%m-%d)
  dir=$LOG_DIR/$(date -d "$day" +%Y)/$(date -d "$day" +%m)
  mkdir -p "$dir"
  for s in $services; do
    out=$dir/$day-$s.log.gz
    [ -f "$out" ] && continue
    dc logs --no-color --timestamps --since "${day}T00:00:00" --until "${day}T23:59:59" "$s" 2>/dev/null \
      | gzip -9 > "$out.tmp" && mv "$out.tmp" "$out"
  done
  i=$((i + 1))
done
find "$LOG_DIR" -name '*.log.gz' -type f -mtime +"$RETENTION" -print -delete
echo "Logs archived under $LOG_DIR (retention $RETENTION days)."
