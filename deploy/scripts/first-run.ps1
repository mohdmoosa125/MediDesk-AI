# First run on a new server: create the real Facility and its first Facility Admin.
#   .\deploy\scripts\first-run.ps1 -FacilityName "City Hospital OPD" [-AdminUsername admin]
# Prints a temporary admin password ONCE (it must be changed at first sign-in).
# The database schema is created by the one-shot "migrate" service (compose.ps1 up -d).
param(
    [Parameter(Mandatory = $true)][string]$FacilityName,
    [string]$AdminUsername = 'admin'
)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
Write-Host 'Waiting for the API to become healthy...'
if (-not (Wait-ApiHealthy 5)) { Write-Host "API is not healthy (migrate: $(Get-MigrateState)); check: .\deploy\scripts\compose.ps1 logs migrate api"; exit 1 }
Write-Host "migrate: $(Get-MigrateState)"
Invoke-Compose exec -T api alembic current
Invoke-Compose exec -T api python -m scripts.setup_facility --name $FacilityName --admin-username $AdminUsername
Assert-LastExit 'setup_facility'
& "$PSScriptRoot\export-ca.ps1"
