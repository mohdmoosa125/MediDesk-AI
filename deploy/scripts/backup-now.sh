#!/bin/sh
# Take a backup now (e.g. before an upgrade).
#   backup-now.sh          pg_dump -Fc (+ encrypted off-site copy if a passphrase is set)
#   backup-now.sh --base   also a base backup for point-in-time recovery
. "$(dirname "$0")/_common.sh"
require_env_file
dc exec -T backup sh /opt/medidesk/backup.sh dump manual
if [ "${1:-}" = "--base" ]; then dc exec -T backup sh /opt/medidesk/backup.sh base; fi
dc exec -T backup sh /opt/medidesk/backup.sh status
