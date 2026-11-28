# Point-in-time recovery of the WHOLE database server to a moment in the past (e.g. just
# before data was damaged). Everything written after that moment is rolled back.
#   .\deploy\scripts\pitr-restore.ps1 -Base base-20261115-013000 -Target "2026-11-18 10:42:00+05:30"
#   .\deploy\scripts\pitr-restore.ps1 -Base base-20261115-013000 -Target latest
# Pick the newest base backup taken BEFORE the target time (backup-now.ps1 / status shows them).
# The current data folder is kept (moved aside inside the volume), see docs\operations.md.
param(
    [Parameter(Mandatory = $true)][string]$Base,
    [Parameter(Mandatory = $true)][string]$Target,
    [switch]$Yes
)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
if (-not $Yes) {
    $answer = Read-Host "This stops MediDesk and rewinds ALL data to $Target. Type REWIND to continue"
    if ($answer -ne 'REWIND') { Write-Host 'Cancelled.'; exit 1 }
}
Invoke-Compose stop api backup db
# The db service mounts deploy\scripts\container at /opt/medidesk.
Invoke-Compose run --rm --no-deps --entrypoint sh db /opt/medidesk/pitr-prepare.sh $Base $Target
Assert-LastExit 'pitr-prepare'
Invoke-Compose up -d db
Write-Host 'Waiting for recovery to finish...'
$deadline = (Get-Date).AddMinutes(10)
do {
    Start-Sleep -Seconds 5
    $health = ((Invoke-Compose ps --format '{{.Health}}' db 2>$null) -join '').Trim()
    $inRecovery = ((Invoke-Compose exec -T db psql -X -A -t -U postgres -d postgres -c 'SELECT pg_is_in_recovery()' 2>$null) -join '').Trim()
    if ((Get-Date) -gt $deadline) { Write-Host 'Recovery did not finish; check: .\deploy\scripts\compose.ps1 logs db'; exit 1 }
} until ($health -eq 'healthy' -and $inRecovery -eq 'f')
Invoke-Compose logs --no-color --since 30m db 2>$null | Select-String 'recovery stopping|selected new timeline|archive recovery complete'
# Remove the recovery settings so later base backups do not carry them.
Invoke-Compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -U postgres -d postgres -c 'ALTER SYSTEM RESET restore_command' -c 'ALTER SYSTEM RESET recovery_target_action' -c 'ALTER SYSTEM RESET recovery_target_time' -c 'SELECT pg_reload_conf()' | Out-Null
Assert-LastExit 'reset recovery settings'
# The recovered server has the logins, passwords and grants of the target moment (possibly
# before a password rotation or before the two-login upgrade): bring them back in line with
# the env file, re-apply ownership and grants, and verify.
Write-Host 'Database logins, ownership and grants:'
Set-DbLogins (Get-EnvValue 'POSTGRES_OWNER_PASSWORD') (Get-EnvValue 'POSTGRES_APP_PASSWORD')
Assert-LastExit 'logins (fix, then run upgrade-db-roles.ps1)'
Invoke-DbRoles apply | Out-Null
Assert-LastExit 'ownership/grants (run upgrade-db-roles.ps1)'
Invoke-DbRoles verify
Assert-LastExit 'verification (run upgrade-db-roles.ps1)'
Invoke-Compose up -d api backup
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh base
Write-Host 'Point-in-time recovery complete; a fresh base backup was taken on the new timeline.'
Write-Host "Check the data, then delete the moved-aside folder (docs\operations.md, 'Point-in-time recovery')."
