#!/bin/sh
# Runs ONCE, when the database volume is first created (official postgres image hook).
# Creates the two MediDesk logins (neither is a superuser) and the MediDesk database:
#   - schema owner (MEDIDESK_DB_OWNER, default medidesk_owner): owns the database, the schema
#     and every table; used only by Alembic migrations (the one-shot "migrate" service) and by
#     restores;
#   - runtime login (MEDIDESK_DB_USER, default medidesk): used by the running API, data-only
#     rights (SELECT/INSERT/UPDATE/DELETE, sequences; SELECT only on alembic_version), no
#     TRUNCATE, no ownership, no CREATE, so it cannot alter tables, disable the append-only
#     audit trigger or change the recorded schema version.
# Grants live in deploy/scripts/container/db-roles.sh (mounted at /opt/medidesk), shared with
# the upgrade, restore and health-check scripts. Also allows the backup container to take
# base backups (replication) from the private network.
set -eu

: "${MEDIDESK_DB_NAME:?}" "${MEDIDESK_DB_USER:?}" "${MEDIDESK_DB_PASSWORD:?}"
: "${MEDIDESK_DB_OWNER:?}" "${MEDIDESK_DB_OWNER_PASSWORD:?}"
ROLES=/opt/medidesk/db-roles.sh
[ -f "$ROLES" ] || { echo "medidesk: $ROLES is missing (mount deploy/scripts/container)"; exit 1; }

printf '%s\n%s\n' "$MEDIDESK_DB_OWNER_PASSWORD" "$MEDIDESK_DB_PASSWORD" | sh "$ROLES" logins

psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner="$MEDIDESK_DB_OWNER" -v app_db="$MEDIDESK_DB_NAME" <<'SQL'
CREATE DATABASE :"app_db" OWNER :"owner";
SQL

sh "$ROLES" apply "$MEDIDESK_DB_NAME"

# Base backups (pg_basebackup) from the backup container on the same private network.
echo "host replication $POSTGRES_USER samenet scram-sha-256" >> "$PGDATA/pg_hba.conf"
echo "medidesk: created database '$MEDIDESK_DB_NAME' (owner '$MEDIDESK_DB_OWNER', runtime login '$MEDIDESK_DB_USER')."
