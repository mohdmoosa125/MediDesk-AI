# Take a backup now (e.g. before an upgrade).
#   .\deploy\scripts\backup-now.ps1          pg_dump -Fc (+ encrypted off-site copy if a passphrase is set)
#   .\deploy\scripts\backup-now.ps1 -Base    also a base backup for point-in-time recovery
param([switch]$Base)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh dump manual
Assert-LastExit 'dump'
if ($Base) {
    Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh base
    Assert-LastExit 'base backup'
}
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh status
