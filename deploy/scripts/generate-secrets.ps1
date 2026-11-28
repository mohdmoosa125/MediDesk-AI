# Generate the secrets MediDesk needs.
#   .\deploy\scripts\generate-secrets.ps1          print new values (copy them into deploy\.env.production)
#   .\deploy\scripts\generate-secrets.ps1 -Fill    replace every "CHANGE_ME..." secret in the env file in place
param([switch]$Fill)
. "$PSScriptRoot\_common.ps1"

$values = [ordered]@{
    SESSION_SECRET               = New-UrlSafeSecret 48
    MFA_ENCRYPTION_KEY           = New-FernetKey
    POSTGRES_SUPERUSER_PASSWORD  = New-HexSecret 24
    POSTGRES_OWNER_PASSWORD      = New-HexSecret 24
    POSTGRES_APP_PASSWORD        = New-HexSecret 24
    BACKUP_ENCRYPTION_PASSPHRASE = New-UrlSafeSecret 32
}

if (-not $Fill) {
    foreach ($key in $values.Keys) { Write-Output "$key=$($values[$key])" }
    exit 0
}

Assert-EnvFile
foreach ($key in $values.Keys) {
    $current = Get-EnvValue $key
    if ([string]::IsNullOrEmpty($current) -or $current.StartsWith('CHANGE_ME')) {
        Set-EnvValue $key $values[$key] -NoBackup
        Write-Host "filled $key"
    } else {
        Write-Host "kept   $key (already set)"
    }
}
Protect-SecretFile $EnvFile
Get-ChildItem -LiteralPath (Split-Path -Parent $EnvFile) -Filter ((Split-Path -Leaf $EnvFile) + '.bak-*') -ErrorAction SilentlyContinue | Remove-Item -Force
Write-Host 'Done. The file is now restricted to you and Administrators. Store a copy in the'
Write-Host "hospital's password safe: without BACKUP_ENCRYPTION_PASSPHRASE the off-site backups cannot be decrypted."
