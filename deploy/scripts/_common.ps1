# Shared helpers for the MediDesk AI operator scripts (dot-sourced, not run directly).
# Works in Windows PowerShell 5.1 and PowerShell 7.
# Environment overrides: MEDIDESK_ENV_FILE (default deploy\.env.production),
# MEDIDESK_PROJECT (default medidesk-prod), MEDIDESK_LOG_DIR (default deploy\logs).

$DeployDir = Split-Path -Parent $PSScriptRoot
$EnvFile = if ($env:MEDIDESK_ENV_FILE) { $env:MEDIDESK_ENV_FILE } else { Join-Path $DeployDir '.env.production' }
$Project = if ($env:MEDIDESK_PROJECT) { $env:MEDIDESK_PROJECT } else { 'medidesk-prod' }
$ComposeFile = Join-Path $DeployDir 'docker-compose.prod.yml'
# Native program output (docker) is UTF-8; text piped INTO docker is UTF-8 without a byte order mark.
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
$OutputEncoding = New-Object System.Text.UTF8Encoding $false

function Assert-EnvFile {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        Write-Host "Env file not found: $EnvFile"
        Write-Host 'Copy deploy\.env.production.example to deploy\.env.production and fill it in first.'
        exit 1
    }
}

function Invoke-Compose {
    & docker compose -p $Project -f $ComposeFile --env-file $EnvFile @args
}

function Assert-LastExit([string]$What) {
    if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $What (exit code $LASTEXITCODE)"; exit 1 }
}

function Get-EnvValue([string]$Key) {
    $value = $null
    foreach ($line in [IO.File]::ReadAllLines($EnvFile)) {
        if ($line -match "^$([regex]::Escape($Key))=(.*)$") { $value = $Matches[1].Trim() }
    }
    if ($null -ne $value -and $value.Length -ge 2 -and
        (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    return $value
}

# Restrict a file to the current user + local Administrators (Windows only; no-op elsewhere).
function Protect-SecretFile([string]$Path) {
    if ($env:OS -ne 'Windows_NT' -or -not (Test-Path -LiteralPath $Path)) { return }
    try {
        $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        & icacls.exe $Path /inheritance:r /grant:r "*${me}:(F)" '*S-1-5-32-544:(F)' | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Warning "Could not restrict permissions on $Path (icacls exit $LASTEXITCODE)." }
    } catch { Write-Warning "Could not restrict permissions on ${Path}: $($_.Exception.Message)" }
}
$script:EnvBackups = @()

# Replace (or append) KEY=value; keeps a timestamped copy (ACL-restricted, listed in $script:EnvBackups); writes UTF-8 without BOM, LF endings.
function Set-EnvValue([string]$Key, [string]$Value, [switch]$NoBackup) {
    if (-not $NoBackup) {
        $bak = "$EnvFile.bak-$(Get-Date -Format yyyyMMdd-HHmmss)"
        Copy-Item -LiteralPath $EnvFile -Destination $bak
        Protect-SecretFile $bak
        $script:EnvBackups += $bak
    }
    $found = $false
    $lines = foreach ($line in [IO.File]::ReadAllLines($EnvFile)) {
        if ($line -match "^$([regex]::Escape($Key))=") { $found = $true; "$Key=$Value" } else { $line }
    }
    if (-not $found) { $lines = @($lines) + "$Key=$Value" }
    [IO.File]::WriteAllText($EnvFile, (($lines -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding $false))
}

function New-RandomBytes([int]$Count) {
    $bytes = New-Object byte[] $Count
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    return , $bytes
}
function New-UrlSafeSecret([int]$Count) {
    ([Convert]::ToBase64String((New-RandomBytes $Count))).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}
function New-HexSecret([int]$Count) {
    -join ((New-RandomBytes $Count) | ForEach-Object { $_.ToString('x2') })
}
# Fernet key: url-safe base64 of 32 random bytes WITH padding (44 characters).
function New-FernetKey {
    ([Convert]::ToBase64String((New-RandomBytes 32))).Replace('+', '-').Replace('/', '_')
}

# First host name / IP of MEDIDESK_SITE_ADDRESSES (scheme and port removed).
function Get-FirstSite {
    $first = ((Get-EnvValue 'MEDIDESK_SITE_ADDRESSES') -split ',')[0].Trim()
    return ($first -replace '^https?://', '' -replace ':\d+$', '')
}

# The one-shot "migrate" service (alembic upgrade head as the schema owner): its state,
# 'exited 0' after a successful run.
function Get-MigrateState {
    return ((Invoke-Compose ps -a --format '{{.State}} {{.ExitCode}}' migrate 2>$null) -join '').Trim()
}

# Run the migrations now (recreates the migrate container with the current settings and waits
# for it; $LASTEXITCODE = its exit code). Normally "compose up -d" does this before the API starts.
function Invoke-Migrate {
    Invoke-Compose up -d --no-deps migrate | Out-Null
    if ($LASTEXITCODE -ne 0) { return }
    Invoke-Compose wait migrate | Out-Null
}

function Wait-ApiHealthy([int]$Minutes = 5) {
    $deadline = (Get-Date).AddMinutes($Minutes)
    while ((Get-Date) -lt $deadline) {
        $health = (Invoke-Compose ps --format '{{.Health}}' api 2>$null) -join ''
        if ($health -eq 'healthy') { return $true }
        Start-Sleep -Seconds 5
    }
    return $false
}

# ---------------------------------------------------------------- database logins
# Two logins (docs\operations.md, "Database logins"): the schema owner (POSTGRES_OWNER_USER,
# migrations and restores only) and the runtime login of the API (POSTGRES_APP_USER).
function Get-DbName { $v = Get-EnvValue 'POSTGRES_DB_NAME'; if ($v) { $v } else { 'medidesk' } }
function Get-DbOwner { $v = Get-EnvValue 'POSTGRES_OWNER_USER'; if ($v) { $v } else { 'medidesk_owner' } }
function Get-DbRuntime { $v = Get-EnvValue 'POSTGRES_APP_USER'; if ($v) { $v } else { 'medidesk' } }

# db-roles.sh inside the db container: Invoke-DbRoles apply|verify [database] (default: live).
# With -InputText the text goes to its stdin ("logins" reads the two passwords from there, so
# they never appear on a command line).
function Invoke-DbRoles([string]$Command, [string]$Database, [string]$InputText) {
    $a = @('exec', '-T', '-e', "MEDIDESK_DB_OWNER=$(Get-DbOwner)", '-e', "MEDIDESK_DB_USER=$(Get-DbRuntime)",
        'db', 'sh', '/opt/medidesk/db-roles.sh', $Command)
    if ($Command -ne 'logins') { if ($Database) { $a += $Database } else { $a += (Get-DbName) } }
    if ($InputText) { $OutputEncoding = New-Object System.Text.UTF8Encoding $false; $InputText | & docker compose -p $Project -f $ComposeFile --env-file $EnvFile @a }
    else { & docker compose -p $Project -f $ComposeFile --env-file $EnvFile @a }
}

# Create missing logins and set both passwords (owner, runtime) from the given values.
function Set-DbLogins([string]$OwnerPassword, [string]$RuntimePassword) {
    Invoke-DbRoles -Command 'logins' -InputText ("$OwnerPassword`n$RuntimePassword`n")
}
