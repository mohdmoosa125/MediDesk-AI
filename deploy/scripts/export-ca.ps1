# Copy Caddy's local root CA certificate (public, not secret) to deploy\ca-export\ so it can be
# installed on staff PCs, kiosks and managed phones (only for MEDIDESK_TLS_MODE=internal).
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
$outDir = Join-Path $DeployDir 'ca-export'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$pem = (Invoke-Compose exec -T web cat /data/caddy/pki/authorities/local/root.crt 2>$null) -join "`n"
if ($LASTEXITCODE -ne 0 -or $pem -notmatch 'BEGIN CERTIFICATE') {
    Write-Host 'No local CA yet (is MEDIDESK_TLS_MODE=internal and the web container running?)'
    exit 1
}
$out = Join-Path $outDir 'medidesk-root-ca.crt'
[IO.File]::WriteAllText($out, $pem + "`n", (New-Object System.Text.UTF8Encoding $false))
$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $out
Write-Host "Root CA written to $out"
Write-Host "  Subject:     $($cert.Subject)"
Write-Host "  Valid until: $($cert.NotAfter)"
$sha = [System.Security.Cryptography.SHA256]::Create()
Write-Host "  SHA-256:     $((($sha.ComputeHash($cert.RawData)) | ForEach-Object { $_.ToString('X2') }) -join ':')"
Write-Host '  (read this fingerprint to whoever installs the CA so they can compare it)'
Write-Host 'Install on Windows PCs/kiosks (as administrator):'
Write-Host "  Import-Certificate -FilePath `"$out`" -CertStoreLocation Cert:\LocalMachine\Root"
