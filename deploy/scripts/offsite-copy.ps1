# Copy the ENCRYPTED backups (backups\offsite\*.dump.gpg) to off-server storage, e.g. a NAS share
# (\\nas01\medidesk-offsite) or a removable disk. Unencrypted dumps never leave the server.
#   .\deploy\scripts\offsite-copy.ps1 -Destination \\nas01\medidesk-offsite
param([Parameter(Mandatory = $true)][string]$Destination)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
$src = Get-EnvValue 'MEDIDESK_BACKUP_DIR'; if (-not $src) { $src = './backups' }
if (-not [IO.Path]::IsPathRooted($src)) { $src = Join-Path $DeployDir ($src -replace '^\./', '') }
$offsite = Join-Path $src 'offsite'
if (-not (Test-Path -LiteralPath $offsite)) { Write-Host "No $offsite folder (is BACKUP_ENCRYPTION_PASSPHRASE set?)"; exit 1 }
& robocopy.exe $offsite $Destination '*.gpg' '*.sha256' '*.manifest' /R:2 /W:5 /NP /NJH /NJS
if ($LASTEXITCODE -ge 8) { Write-Host "robocopy failed (exit $LASTEXITCODE)"; exit 1 }
Write-Host "Copied encrypted backups to $Destination"
exit 0
