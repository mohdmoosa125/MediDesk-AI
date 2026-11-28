#!/bin/sh
# MediDesk AI database logins: ownership and grants (least privilege).
# Runs INSIDE the db container (local socket, as the postgres superuser) or the backup
# container (PGHOST=db, PGUSER=postgres). Operators call it through deploy/scripts/*
# (upgrade-db-roles, restore, pitr-restore, health-check, rotate-secret); the database init
# hook (deploy/postgres-init/) calls it once on a new volume.
#
#   db-roles.sh logins            create missing logins, enforce their attributes and set their
#                                 passwords. Reads TWO lines on stdin: the schema owner's
#                                 password, then the runtime login's password (never argv).
#   db-roles.sh apply  [database] make the schema owner own the database, the schema and every
#                                 object in it (transferring anything the runtime login owns);
#                                 give the runtime login data-only rights; set default
#                                 privileges for tables/sequences that future migrations create;
#                                 create Alembic's schema version table (alembic_version) as the
#                                 schema owner if it is missing and make it read-only for the
#                                 runtime login. Idempotent, one transaction (all or nothing).
#   db-roles.sh verify [database] check the layout; prints OK / FAIL lines, exit 1 on any FAIL.
#
# Logins (names from the environment; see deploy/docker-compose.prod.yml):
#   MEDIDESK_DB_OWNER  schema owner (default medidesk_owner). Used only by Alembic migrations
#                      (the one-shot "migrate" service, MIGRATION_DATABASE_URL) and by restores.
#   MEDIDESK_DB_USER   runtime login of the API (default medidesk): CONNECT, USAGE on schema
#                      public, SELECT/INSERT/UPDATE/DELETE on all tables except alembic_version
#                      (SELECT only: "alembic current" works, the schema version cannot be
#                      faked), USAGE/SELECT on all sequences. No TRUNCATE, no ownership, no
#                      CREATE: it cannot alter tables or disable the append-only audit trigger.
set -eu
OWNER=${MEDIDESK_DB_OWNER:-medidesk_owner}
RUNTIME=${MEDIDESK_DB_USER:-medidesk}
export PGUSER="${PGUSER:-postgres}"
cmd=${1:-}
DBNAME=${2:-${MEDIDESK_DB_NAME:-${PGDATABASE:-medidesk}}}

die() { echo "db-roles: $*" >&2; exit 2; }
valid_name() {
  case "$1" in
    "" | postgres | pg_* | [0-9]* | *[!a-z0-9_]*) return 1 ;;
    *) return 0 ;;
  esac
}
valid_name "$OWNER" || die "invalid schema owner login name '$OWNER' (lower-case letters, digits, _)"
valid_name "$RUNTIME" || die "invalid runtime login name '$RUNTIME' (lower-case letters, digits, _)"
[ "$OWNER" != "$RUNTIME" ] || die "the schema owner and the runtime login must be different logins"
case "$DBNAME" in "" | *[!A-Za-z0-9_]*) die "invalid database name '$DBNAME'" ;; esac

psql_vars() {
  psql -X -q -v ON_ERROR_STOP=1 -v owner="$OWNER" -v runtime="$RUNTIME" -v dbname="$DBNAME" "$@"
}

roles_exist() {
  n=$(psql_vars -A -t -d postgres <<'SQL'
SELECT count(*) FROM pg_roles WHERE rolname IN (:'owner', :'runtime');
SQL
)
  [ "$(echo "$n" | tr -d ' \r')" = 2 ]
}

do_logins() {
  IFS= read -r owner_pw || true
  IFS= read -r runtime_pw || true
  # Windows PowerShell may prefix piped text with a UTF-8 byte order mark and end lines in CRLF.
  owner_pw=$(printf '%s' "$owner_pw" | sed 's/^\xEF\xBB\xBF//' | tr -d '\r')
  runtime_pw=$(printf '%s' "$runtime_pw" | tr -d '\r')
  for pw in "$owner_pw" "$runtime_pw"; do
    case "$pw" in
      "" | CHANGE_ME* | *[!A-Za-z0-9]*) die "database passwords must be set and use letters and digits only" ;;
    esac
    [ "${#pw}" -ge 16 ] || die "database passwords must have at least 16 characters"
  done
  # Passwords travel on stdin into psql (\set), never on a command line.
  {
    printf "\\\\set owner_pw '%s'\n\\\\set runtime_pw '%s'\n" "$owner_pw" "$runtime_pw"
    cat <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'owner')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'owner') \gexec
SELECT format('CREATE ROLE %I LOGIN', :'runtime')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'runtime') \gexec
ALTER ROLE :"owner" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  PASSWORD :'owner_pw';
ALTER ROLE :"runtime" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  PASSWORD :'runtime_pw';
-- Neither login may act as the other.
SELECT format('REVOKE %I FROM %I', :'owner', :'runtime')
 WHERE pg_has_role(:'runtime', :'owner', 'MEMBER') AND :'runtime' <> :'owner' \gexec
SELECT format('REVOKE %I FROM %I', :'runtime', :'owner')
 WHERE pg_has_role(:'owner', :'runtime', 'MEMBER') AND :'runtime' <> :'owner' \gexec
SQL
  } | psql_vars -d postgres
  echo "db-roles: logins '$OWNER' (schema owner) and '$RUNTIME' (runtime) ready"
}

do_apply() {
  roles_exist || die "login '$OWNER' or '$RUNTIME' does not exist (run upgrade-db-roles first)"
  psql_vars -d "$DBNAME" <<'SQL'
BEGIN;
-- Database: owned by the schema owner; the runtime login may only connect.
ALTER DATABASE :"dbname" OWNER TO :"owner";
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
REVOKE ALL ON DATABASE :"dbname" FROM :"runtime";
GRANT CONNECT ON DATABASE :"dbname" TO :"runtime";
-- Everything the runtime login owns (single-login layout of earlier releases: tables,
-- sequences, the audit trigger function, types) now belongs to the schema owner.
REASSIGN OWNED BY :"runtime" TO :"owner";
ALTER SCHEMA public OWNER TO :"owner";
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM :"runtime";
GRANT USAGE ON SCHEMA public TO :"runtime";
-- Data-only rights (no TRUNCATE / REFERENCES / TRIGGER / MAINTAIN).
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM :"runtime";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"runtime";
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM :"runtime";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"runtime";
-- Tables and sequences created later by migrations (run as the schema owner).
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"runtime";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"runtime";
-- Schema version table: written only by migrations (the schema owner). Created here, empty and
-- with Alembic's own layout, when missing (new database), so the default privileges above never
-- give the runtime login write access to it; Alembic then uses it as it is.
SET LOCAL client_min_messages = warning;
SET LOCAL ROLE :"owner";
CREATE TABLE IF NOT EXISTS public.alembic_version (
  version_num varchar(32) NOT NULL,
  CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
RESET ROLE;
REVOKE ALL ON public.alembic_version FROM :"runtime";
GRANT SELECT ON public.alembic_version TO :"runtime";
COMMIT;
SQL
  echo "db-roles: database '$DBNAME' owned by '$OWNER'; '$RUNTIME' has data-only rights"
}

do_verify() {
  if ! roles_exist; then
    echo "FAIL  login '$OWNER' or '$RUNTIME' does not exist (single-login layout? run upgrade-db-roles)"
    return 1
  fi
  out=$(psql_vars -A -t -d "$DBNAME" <<'SQL'
WITH ids AS (
  SELECT (SELECT oid FROM pg_roles WHERE rolname = :'owner') AS owner_oid,
         (SELECT oid FROM pg_roles WHERE rolname = :'runtime') AS runtime_oid,
         'public'::regnamespace::oid AS ns
),
objs AS (  -- every object in schema public that has an owner
  SELECT c.relname::text AS name, c.relowner AS owner FROM pg_class c, ids
   WHERE c.relnamespace = ids.ns AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
  UNION ALL
  SELECT p.proname || '()', p.proowner FROM pg_proc p, ids WHERE p.pronamespace = ids.ns
  UNION ALL
  SELECT t.typname::text, t.typowner FROM pg_type t, ids  -- enums etc. (row and array types follow their owner)
   WHERE t.typnamespace = ids.ns AND t.typrelid = 0 AND t.typcategory <> 'A'
),
tabs AS (
  SELECT c.oid, c.relname::text AS name FROM pg_class c, ids
   WHERE c.relnamespace = ids.ns AND c.relkind IN ('r', 'p')
),
seqs AS (
  SELECT c.oid, c.relname::text AS name FROM pg_class c, ids
   WHERE c.relnamespace = ids.ns AND c.relkind = 'S'
),
defacl AS (
  SELECT d.defaclobjtype AS objtype, a.privilege_type AS priv
    FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) a, ids
   WHERE d.defaclrole = ids.owner_oid AND d.defaclnamespace = ids.ns AND a.grantee = ids.runtime_oid
)
SELECT msg FROM (
  SELECT 1 AS n, 'FAIL  runtime login has elevated attributes (superuser, createdb, createrole, replication or bypassrls)' AS msg
    FROM pg_roles WHERE rolname = :'runtime'
     AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
  UNION ALL
  SELECT 2, 'FAIL  schema owner login is a superuser or can create roles/databases'
    FROM pg_roles WHERE rolname = :'owner' AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls)
  UNION ALL
  SELECT 3, 'FAIL  runtime login is a member of the schema owner role'
   WHERE pg_has_role(:'runtime', :'owner', 'MEMBER')
  UNION ALL
  SELECT 4, 'FAIL  database owned by ' || pg_get_userbyid(datdba) || ', expected ' || :'owner'
    FROM pg_database WHERE datname = current_database() AND pg_get_userbyid(datdba) <> :'owner'
  UNION ALL
  SELECT 5, 'FAIL  runtime login can CREATE schemas or TEMPORARY tables in the database'
   WHERE has_database_privilege(:'runtime', current_database(), 'CREATE')
      OR has_database_privilege(:'runtime', current_database(), 'TEMPORARY')
  UNION ALL
  SELECT 6, 'FAIL  schema public owned by ' || pg_get_userbyid(nspowner) || ', expected ' || :'owner'
    FROM pg_namespace WHERE nspname = 'public' AND pg_get_userbyid(nspowner) <> :'owner'
  UNION ALL
  SELECT 7, 'FAIL  runtime login can CREATE in schema public'
   WHERE has_schema_privilege(:'runtime', 'public', 'CREATE')
  UNION ALL
  SELECT 8, 'FAIL  runtime login OWNS ' || count(*) || ' object(s) (it could alter them or disable the audit trigger): '
            || array_to_string((array_agg(name ORDER BY name))[1:6], ', ') || ' - run upgrade-db-roles'
    FROM objs, ids WHERE objs.owner = ids.runtime_oid HAVING count(*) > 0
  UNION ALL
  SELECT 9, 'FAIL  ' || count(*) || ' object(s) in schema public not owned by ' || :'owner' || ': '
            || array_to_string((array_agg(name ORDER BY name))[1:6], ', ')
    FROM objs, ids WHERE objs.owner NOT IN (ids.owner_oid, ids.runtime_oid) HAVING count(*) > 0
  UNION ALL
  SELECT 10, 'FAIL  runtime login lacks SELECT/INSERT/UPDATE/DELETE on: '
             || array_to_string((array_agg(name ORDER BY name))[1:6], ', ')
    FROM tabs
   WHERE name <> 'alembic_version'
     AND NOT (has_table_privilege(:'runtime', oid, 'SELECT') AND has_table_privilege(:'runtime', oid, 'INSERT')
          AND has_table_privilege(:'runtime', oid, 'UPDATE') AND has_table_privilege(:'runtime', oid, 'DELETE'))
  HAVING count(*) > 0
  UNION ALL
  SELECT 11, 'FAIL  runtime login has TRUNCATE/REFERENCES/TRIGGER/MAINTAIN on: '
             || array_to_string((array_agg(name ORDER BY name))[1:6], ', ')
    FROM tabs
   WHERE has_table_privilege(:'runtime', oid, 'TRUNCATE') OR has_table_privilege(:'runtime', oid, 'REFERENCES')
      OR has_table_privilege(:'runtime', oid, 'TRIGGER') OR has_table_privilege(:'runtime', oid, 'MAINTAIN')
  HAVING count(*) > 0
  UNION ALL
  SELECT 12, 'FAIL  runtime login lacks USAGE on sequences: ' || array_to_string((array_agg(name ORDER BY name))[1:6], ', ')
    FROM seqs WHERE NOT has_sequence_privilege(:'runtime', oid, 'USAGE') HAVING count(*) > 0
  UNION ALL
  SELECT 13, 'FAIL  default privileges for future tables/sequences are missing (owner -> runtime)'
   WHERE (SELECT count(DISTINCT priv) FROM defacl WHERE objtype = 'r' AND priv IN ('SELECT', 'INSERT', 'UPDATE', 'DELETE')) <> 4
      OR (SELECT count(DISTINCT priv) FROM defacl WHERE objtype = 'S' AND priv IN ('USAGE', 'SELECT')) <> 2
  UNION ALL
  SELECT 14, 'FAIL  default privileges give the runtime login more than data rights (' || string_agg(DISTINCT priv, ',') || ')'
    FROM defacl WHERE (objtype = 'r' AND priv NOT IN ('SELECT', 'INSERT', 'UPDATE', 'DELETE'))
                   OR (objtype = 'S' AND priv NOT IN ('USAGE', 'SELECT'))
  HAVING count(*) > 0
  UNION ALL
  SELECT 15, 'FAIL  runtime login may SET session_replication_role (would bypass triggers)'
   WHERE has_parameter_privilege(:'runtime', 'session_replication_role', 'SET')
  UNION ALL
  SELECT 16, 'FAIL  append-only audit triggers on audit_events are missing or disabled'
   WHERE to_regclass('public.audit_events') IS NOT NULL
     AND (SELECT count(*) FROM pg_trigger
           WHERE tgrelid = to_regclass('public.audit_events')
             AND tgname IN ('audit_events_append_only', 'audit_events_no_truncate')
             AND tgenabled <> 'D') <> 2
  UNION ALL
  SELECT 17, 'FAIL  runtime login can INSERT/UPDATE/DELETE alembic_version (it could fake the schema version) - run upgrade-db-roles'
   WHERE to_regclass('public.alembic_version') IS NOT NULL
     AND (has_table_privilege(:'runtime', 'public.alembic_version', 'INSERT')
       OR has_table_privilege(:'runtime', 'public.alembic_version', 'UPDATE')
       OR has_table_privilege(:'runtime', 'public.alembic_version', 'DELETE'))
  UNION ALL
  SELECT 18, 'FAIL  runtime login cannot read alembic_version ("alembic current" and restores need SELECT) - run upgrade-db-roles'
   WHERE to_regclass('public.alembic_version') IS NOT NULL
     AND NOT has_table_privilege(:'runtime', 'public.alembic_version', 'SELECT')
  UNION ALL
  SELECT 19, 'FAIL  alembic_version is missing (run upgrade-db-roles; it creates it as the schema owner)'
   WHERE to_regclass('public.alembic_version') IS NULL
  UNION ALL
  SELECT 90, 'OK    database ' || current_database() || ': owner ' || :'owner' || '; runtime ' || :'runtime'
             || ' has data-only rights on ' || (SELECT count(*) FROM tabs) || ' table(s) and '
             || (SELECT count(*) FROM seqs) || ' sequence(s); alembic_version read-only for it; audit trigger '
             || CASE WHEN to_regclass('public.audit_events') IS NULL THEN 'not created yet' ELSE 'present' END
) checks ORDER BY n;
SQL
) || { echo "FAIL  verification query failed on database '$DBNAME'"; return 1; }
  if printf '%s\n' "$out" | grep -q '^FAIL'; then
    printf '%s\n' "$out" | grep '^FAIL'
    return 1
  fi
  printf '%s\n' "$out"
}

case "$cmd" in
  logins) do_logins ;;
  apply) do_apply ;;
  verify) do_verify ;;
  *) echo "usage: db-roles.sh logins | apply [database] | verify [database]"; exit 2 ;;
esac
