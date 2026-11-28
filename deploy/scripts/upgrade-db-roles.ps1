# Upgrade to (or repair) the two-login database layout. Safe to run again; it is idempotent.
#   .\deploy\scripts\upgrade-db-roles.ps1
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
# Take a backup first (backup-now.ps1 -Base). See docs\deployment.md, "Upgrade".
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile

Write-Host '== 1/5 Settings'
if (-not (Get-EnvValue 'POSTGRES_OWNER_USER')) {
    Set-EnvValue 'POSTGRES_OWNER_USER' 'medidesk_owner'
    Write-Host 'added    POSTGRES_OWNER_USER=medidesk_owner'
}
$ownerPw = Get-EnvValue 'POSTGRES_OWNER_PASSWORD'
if ([string]::IsNullOrEmpty($ownerPw) -or $ownerPw.StartsWith('CHANGE_ME')) {
    Set-EnvValue 'POSTGRES_OWNER_PASSWORD' (New-HexSecret 24)
    Write-Host 'added    POSTGRES_OWNER_PASSWORD (new random value)'
} else {
    Write-Host 'kept     POSTGRES_OWNER_PASSWORD (already set)'
}
$owner = Get-DbOwner; $runtime = Get-DbRuntime
if ($owner -eq $runtime) { Write-Host 'POSTGRES_OWNER_USER must differ from POSTGRES_APP_USER'; exit 1 }
Write-Host "schema owner login: $owner    runtime login: $runtime    database: $(Get-DbName)"

Write-Host '== 2/5 Stop the API and backups; start the database with the current settings'
Invoke-Compose stop api backup
Invoke-Compose up -d --wait db
Assert-LastExit 'start the database (compose.ps1 logs db)'

Write-Host '== 3/5 Logins'
Set-DbLogins (Get-EnvValue 'POSTGRES_OWNER_PASSWORD') (Get-EnvValue 'POSTGRES_APP_PASSWORD')
Assert-LastExit 'create/update the logins'

Write-Host '== 4/5 Ownership and grants'
Invoke-DbRoles apply
Assert-LastExit 'ownership/grants (nothing was applied)'
Invoke-DbRoles verify
Assert-LastExit 'verification'

Write-Host "== 5/5 Start everything (the migrate service applies migrations as '$owner')"
Invoke-Compose up -d
if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: start (migrate: $(Get-MigrateState); check: .\deploy\scripts\compose.ps1 logs migrate api)"; exit 1 }
Write-Host "migrate: $(Get-MigrateState)"
if (-not (Wait-ApiHealthy 5)) { Write-Host 'API not healthy; check: .\deploy\scripts\compose.ps1 logs migrate api'; exit 1 }
Invoke-Compose exec -T api alembic current
Write-Host "Done. Store the env file (new POSTGRES_OWNER_PASSWORD) in the hospital's password safe and"
Write-Host "delete $EnvFile.bak-<time> once it is stored. Then run health-check.ps1."
