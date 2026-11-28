# Restore a backup. ALWAYS restores into the scratch database first and verifies it
# (checksum, readable archive, row counts against the backup's manifest, schema version,
# ownership by the schema owner and the runtime login's data-only grants, which are
# re-applied after the restore - so dumps from the earlier single-login layout work too).
#
#   .\deploy\scripts\restore.ps1 -File <dump>                     verify only (restore drill)
#   .\deploy\scripts\restore.ps1 -File <dump> -ReplaceLive        verify, then make it the live database
#   .\deploy\scripts\restore.ps1 -File <dump> -ReplaceLive -Yes   (no confirmation prompt)
#
# <dump>: e.g. medidesk-20261118-013000.dump, dumps/weekly/<name>.dump or offsite/<name>.dump.gpg
# -ReplaceLive stops the API, takes a safety dump of the current data, swaps databases (the
# previous one is KEPT as <db>_before_restore_<time>), then starts the API again.
param(
    [Parameter(Mandatory = $true)][string]$File,
    [switch]$ReplaceLive,
    [switch]$Yes
)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile

$db = Get-EnvValue 'POSTGRES_DB_NAME'; if (-not $db) { $db = 'medidesk' }
$user = Get-EnvValue 'POSTGRES_APP_USER'; if (-not $user) { $user = 'medidesk' }
$pass = Get-EnvValue 'POSTGRES_APP_PASSWORD'
$scratch = "${db}_restore_check"

Write-Host "== 1/3 Restore into scratch database '$scratch' and verify"
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh restore-check $File
if ($LASTEXITCODE -ne 0) { Write-Host 'RESTORE CHECK FAILED'; exit 1 }

Write-Host '== 2/3 Schema version of the restored data (alembic current)'
# As the runtime login, on the scratch database (this also proves its read access after the
# re-applied grants). MIGRATION_DATABASE_URL is emptied: Alembic would prefer it, and the API
# settings refuse one with the same login as DATABASE_URL.
$scratchUrl = "postgresql+psycopg://${user}:${pass}@db:5432/$scratch"
$current = (Invoke-Compose run --rm --no-deps -T -e RUN_MIGRATIONS=false `
        -e "DATABASE_URL=$scratchUrl" -e "MIGRATION_DATABASE_URL=" api alembic current 2>$null) -join ' '
$heads = (Invoke-Compose run --rm --no-deps -T -e RUN_MIGRATIONS=false api alembic heads 2>$null) -join ' '
Write-Host "restored: $current"
Write-Host "release:  $heads"
if ($current -match '\(head\)') {
    Write-Host 'OK    restored schema is at the newest version of this release'
} elseif ([string]::IsNullOrWhiteSpace($current)) {
    Write-Host 'FAIL  could not read the schema version'; exit 1
} else {
    Write-Host 'INFO  restored schema is older; the migrate service upgrades it before the API starts'
}

if (-not $ReplaceLive) {
    Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh drop-scratch
    Write-Host '== 3/3 Restore drill PASSED. Live data was not touched (logged in backups\status\restore-drill.log).'
    exit 0
}

Write-Host "== 3/3 Replace the LIVE database '$db' with the verified restore"
if (-not $Yes) {
    $answer = Read-Host "This replaces the live data. Type the database name ($db) to continue"
    if ($answer -ne $db) { Write-Host "Cancelled. The scratch database '$scratch' is kept."; exit 1 }
}
Invoke-Compose stop api
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh dump pre-restore
Assert-LastExit 'safety dump before restore'
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh swap-live
Assert-LastExit 'swap-live'
Write-Host 'Ownership and grants of the live database after the swap:'
Invoke-DbRoles verify
Assert-LastExit 'verification (run upgrade-db-roles.ps1; it starts everything again)'
# "up" runs the one-shot migrate service first (newer migrations, as the schema owner).
Invoke-Compose up -d api
if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: start (migrate: $(Get-MigrateState); check: .\deploy\scripts\compose.ps1 logs migrate api)"; exit 1 }
Write-Host 'Waiting for the API...'
if (-not (Wait-ApiHealthy 5)) { Write-Host 'API not healthy after restore; check: .\deploy\scripts\compose.ps1 logs migrate api'; exit 1 }
Write-Host 'Restore complete. The previous database is kept (name in backups\status\restore-drill.log).'
Write-Host 'Drop it after checking the restored data:'
Write-Host "  .\deploy\scripts\compose.ps1 exec db psql -U postgres -c 'DROP DATABASE `"${db}_before_restore_<time>`"'"
