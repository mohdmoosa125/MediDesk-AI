#!/bin/sh
# Upgrade to (or repair) the two-login database layout. Safe to run again; it is idempotent.
#   upgrade-db-roles.sh
# Earlier releases used ONE database login that owned every table, so the running API could
# have altered tables or disabled the append-only audit trigger. This script:
#   1. adds POSTGRES_OWNER_USER / POSTGRES_OWNER_PASSWORD to the env file if missing;
#   2. stops the API and the backup service, starts the database with the current settings;
#   3. creates the schema owner login and (re)sets both passwords from the env file;
#   4. transfers ownership of the database, the schema and every table, sequence, function and
#      type to the schema owner, gives the runtime login data-only rights (read-only on the
#      schema version table alembic_version) and default privileges for future tables (one
#      transaction);
#   5. verifies the result, starts everything (the one-shot "migrate" service applies
#      migrations as the schema owner, then the API starts) and checks the schema version.
# Run it once when upgrading from a release before the "migrate" service, too (it makes
# alembic_version read-only for the runtime login; health-check reports it until then).
# Take a backup first (backup-now.sh --base). See docs/deployment.md, "Upgrade".
. "$(dirname "$0")/_common.sh"
require_env_file

echo "== 1/5 Settings"
if [ -z "$(env_value POSTGRES_OWNER_USER)" ]; then
  set_env_value POSTGRES_OWNER_USER medidesk_owner
  echo "added    POSTGRES_OWNER_USER=medidesk_owner"
fi
case "$(env_value POSTGRES_OWNER_PASSWORD)" in
  CHANGE_ME* | "")
    set_env_value POSTGRES_OWNER_PASSWORD "$(rand_hex 24)"
    echo "added    POSTGRES_OWNER_PASSWORD (new random value)" ;;
  *) echo "kept     POSTGRES_OWNER_PASSWORD (already set)" ;;
esac
owner=$(db_owner); runtime=$(db_runtime)
[ "$owner" != "$runtime" ] || { echo "POSTGRES_OWNER_USER must differ from POSTGRES_APP_USER"; exit 1; }
echo "schema owner login: $owner    runtime login: $runtime    database: $(db_name)"

echo "== 2/5 Stop the API and backups; start the database with the current settings"
dc stop api backup
dc up -d --wait db || { echo "FAILED: database did not become healthy (compose.sh logs db)"; exit 1; }

echo "== 3/5 Logins"
db_logins "$(env_value POSTGRES_OWNER_PASSWORD)" "$(env_value POSTGRES_APP_PASSWORD)" \
  || { echo "FAILED: could not create/update the logins"; exit 1; }

echo "== 4/5 Ownership and grants"
db_roles apply || { echo "FAILED: ownership/grants not changed (nothing was applied)"; exit 1; }
db_roles verify || { echo "FAILED: verification"; exit 1; }

echo "== 5/5 Start everything (the migrate service applies migrations as '$owner')"
dc up -d || { echo "FAILED: start (migrate: $(migrate_state); check: compose.sh logs migrate api)"; exit 1; }
echo "migrate: $(migrate_state)"
wait_healthy api 60 || { echo "API not healthy; check: compose.sh logs migrate api"; exit 1; }
dc exec -T api alembic current
echo "Done. Store the env file (new POSTGRES_OWNER_PASSWORD) in the hospital's password safe and"
echo "delete $ENV_FILE.bak-<time> once it is stored. Then run health-check.sh."
