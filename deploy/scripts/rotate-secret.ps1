# Rotate a secret and restart what uses it. Keeps a restricted timestamped copy of the env file while it runs, deleted after success.
#   .\deploy\scripts\rotate-secret.ps1 -Secret session                new SESSION_SECRET (API restarts)
#   .\deploy\scripts\rotate-secret.ps1 -Secret db-app-password        new password for the runtime login (POSTGRES_APP_USER)
#   .\deploy\scripts\rotate-secret.ps1 -Secret db-owner-password      new password for the schema owner (POSTGRES_OWNER_USER)
#   .\deploy\scripts\rotate-secret.ps1 -Secret db-superuser-password  new postgres superuser password (backups)
#   .\deploy\scripts\rotate-secret.ps1 -Secret backup-passphrase      new off-site encryption passphrase
#   .\deploy\scripts\rotate-secret.ps1 -Secret mfa-key                refused (see docs\operations.md)
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('session', 'db-app-password', 'db-owner-password', 'db-superuser-password', 'backup-passphrase', 'mfa-key')]
    [string]$Secret
)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
switch ($Secret) {
    'session' {
        Set-EnvValue 'SESSION_SECRET' (New-UrlSafeSecret 48)
        Invoke-Compose up -d --no-deps api
    }
    { $_ -in 'db-app-password', 'db-owner-password' } {
        $ownerPw = Get-EnvValue 'POSTGRES_OWNER_PASSWORD'
        $runtimePw = Get-EnvValue 'POSTGRES_APP_PASSWORD'
        $new = New-HexSecret 24
        if ($Secret -eq 'db-app-password') { $runtimePw = $new; $key = 'POSTGRES_APP_PASSWORD' }
        else { $ownerPw = $new; $key = 'POSTGRES_OWNER_PASSWORD' }
        # Both passwords are (re)set through stdin; the unchanged one keeps its env-file value.
        Set-DbLogins $ownerPw $runtimePw
        Assert-LastExit 'change the database password'
        Set-EnvValue $key $new
        if ($Secret -eq 'db-app-password') {
            # Only the API holds the runtime login: recreate it.
            Invoke-Compose up -d --no-deps api
        } else {
            # Only the one-shot migrate service holds the schema owner login: recreate and run
            # it once now (nothing to migrate), which also proves the new password works.
            Invoke-Migrate
            Assert-LastExit 'migrate with the new owner password (compose.ps1 logs migrate)'
            Write-Host "migrate: $(Get-MigrateState)"
        }
    }
    'db-superuser-password' {
        $new = New-HexSecret 24
        "ALTER ROLE postgres PASSWORD '$new';" | & docker compose -p $Project -f $ComposeFile --env-file $EnvFile exec -T db psql -X -q -v ON_ERROR_STOP=1 -U postgres -d postgres
        Assert-LastExit 'ALTER ROLE'
        Set-EnvValue 'POSTGRES_SUPERUSER_PASSWORD' $new
        Invoke-Compose up -d --no-deps backup
    }
    'backup-passphrase' {
        Write-Host 'Off-site copies made BEFORE now still need the OLD passphrase. Keep it in the password safe.'
        Set-EnvValue 'BACKUP_ENCRYPTION_PASSPHRASE' (New-UrlSafeSecret 32)
        Invoke-Compose up -d --no-deps backup
    }
    'mfa-key' {
        Write-Host 'Refused: MFA_ENCRYPTION_KEY encrypts every enrolled TOTP secret. Changing it without'
        Write-Host 're-encryption support in the application would lock out every MFA user.'
        Write-Host "See docs\operations.md, 'Key rotation'."
        exit 1
    }
}
# Success: the plaintext backup copies of the env file are removed (kept only on failure).
foreach ($b in $script:EnvBackups) { Remove-Item -LiteralPath $b -Force -ErrorAction SilentlyContinue }
Write-Host "Rotated. Update the copy in the hospital's password safe. The previous env file copy was"
Write-Host "deleted after the successful rotation (it is kept only if a step above fails)."
