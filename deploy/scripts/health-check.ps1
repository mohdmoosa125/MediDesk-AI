# MediDesk health check: containers, API through Caddy (HTTPS), outbound internet (egress),
# backups, WAL archiving, disk space, TLS certificate / CA expiry.
# Exit code 0 = OK, 1 = something needs attention.
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
$script:problems = 0
function Problem([string]$Text) { Write-Host "PROBLEM: $Text"; $script:problems++ }

Write-Host '== Containers'
foreach ($s in 'db', 'api', 'web', 'backup') {
    $state = ((Invoke-Compose ps --format '{{.State}} {{.Health}}' $s 2>$null) -join '').Trim()
    if ($state -eq 'running healthy') { Write-Host "ok      $s" } else { Problem "$s is '$state'" }
}
# One-shot: must have finished with exit code 0 (last "up -d").
$state = Get-MigrateState
if ($state -eq 'exited 0') { Write-Host 'ok      migrate (one-shot, exited 0)' }
else { Problem "migrate is '$state' (expected 'exited 0'; check: .\deploy\scripts\compose.ps1 logs migrate)" }

Write-Host '== API through Caddy (HTTPS)'
$site = Get-FirstSite
$port = Get-EnvValue 'MEDIDESK_HTTPS_PORT'; if (-not $port) { $port = '443' }
# -k: reachability only (certificate validity is checked below). curl.exe ships with Windows.
$out = & curl.exe -sk --ssl-no-revoke --max-time 10 -w ' %{http_code}' --resolve "${site}:${port}:127.0.0.1" "https://${site}:${port}/api/v1/health/ready" 2>$null
$code = if ($out) { ((($out -join ' ').Trim()) -split '\s+')[-1] } else { '000' }
if ($code -eq '200') { Write-Host "ok      https://${site}:${port}/api/v1/health/ready -> 200" }
else { Problem "https://${site}:${port}/api/v1/health/ready returned $code" }

Write-Host '== Outbound internet (API)'
# The API must never have a direct route out. With the "egress" profile it reaches only the
# allow-listed hosts through egress-proxy (docs\deployment.md, "Outbound internet").
$probeCode = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'container\egress-probe.py'))
function Invoke-EgressProbe([string[]]$ProbeArgs) {
    $text = ($probeCode | & docker compose -p $Project -f $ComposeFile --env-file $EnvFile exec -T api python - @ProbeArgs 2>$null) -join ' '
    return @{ Rc = $LASTEXITCODE; Text = "$text".Trim() }
}
function Test-HostAllowed([string]$HostName, [string[]]$List) {
    foreach ($h in $List) {
        if ($h -eq $HostName) { return $true }
        if ($h.StartsWith('.') -and ($HostName.EndsWith($h) -or $HostName -eq $h.Substring(1))) { return $true }
    }
    return $false
}
function Get-UrlHost([string]$Url) { return (($Url -replace '^[a-zA-Z]+://', '') -replace '[/:?].*$', '').ToLowerInvariant() }
$profiles = @(((Get-EnvValue 'COMPOSE_PROFILES') -split ',') | ForEach-Object { $_.Trim() })
$egressOn = $profiles -contains 'egress'
$allowedText = Get-EnvValue 'EGRESS_ALLOWED_HOSTS'
if (-not $allowedText) { $allowedText = 'bedrock-runtime.ap-south-1.amazonaws.com' }
$allowed = @(($allowedText.ToLowerInvariant() -split '[,;\s]+') | Where-Object { $_ })
$ai = Get-EnvValue 'AI_PROVIDER'; if (-not $ai) { $ai = 'disabled' }
$sttUrl = Get-EnvValue 'STT_BASE_URL'; if (-not $sttUrl) { $sttUrl = '' }
$r = Invoke-EgressProbe @('direct')
switch ($r.Rc) {
    0 { Write-Host "ok      no direct route from the API to the internet ($($r.Text))" }
    1 { Problem "the API can reach the internet directly ($($r.Text)) - the api service must be on internal networks only" }
    default { Problem "direct egress test did not run ($($r.Text))" }
}
if (-not $egressOn) {
    Write-Host "info    egress OFF (COMPOSE_PROFILES has no 'egress'): the API cannot reach any outside service"
    $state = ((Invoke-Compose --profile egress ps -a --format '{{.State}}' egress-proxy 2>$null) -join '').Trim()
    if ($state) { Problem 'egress-proxy still exists although egress is off - remove it: compose.ps1 --profile egress rm -sf egress-proxy' }
    if ($ai -ne 'disabled') { Problem "AI_PROVIDER=$ai needs the egress profile; until then every AI draft falls back to the Basic Draft" }
    if ($sttUrl -like 'https://*') { Problem "STT_BASE_URL is a remote engine ($(Get-UrlHost $sttUrl)) but the egress profile is off" }
} else {
    Write-Host "info    egress ON through egress-proxy; allowed hosts: $($allowed -join ' ')"
    $state = ((Invoke-Compose ps --format '{{.State}} {{.Health}}' egress-proxy 2>$null) -join '').Trim()
    if ($state -eq 'running healthy') { Write-Host 'ok      egress-proxy' } else { Problem "egress-proxy is '$state'" }
    $r = Invoke-EgressProbe @('refused', 'example.com')
    switch ($r.Rc) {
        0 { Write-Host "ok      egress-proxy refuses hosts that are not allow-listed (example.com: $($r.Text))" }
        1 { Problem "egress-proxy did NOT refuse example.com ($($r.Text)) - check EGRESS_ALLOWED_HOSTS" }
        default { Problem "egress-proxy could not be tested ($($r.Text))" }
    }
    $first = $allowed | Where-Object { -not $_.StartsWith('.') } | Select-Object -First 1
    if ($first) {
        $r = Invoke-EgressProbe @('allowed', $first)
        if ($r.Rc -eq 0) { Write-Host "ok      egress-proxy reaches ${first}:443" }
        else { Problem "egress-proxy cannot reach ${first}:443 ($($r.Text)) - internet link, DNS or hospital firewall" }
    }
    if ($ai -eq 'anthropic_bedrock') {
        $region = Get-EnvValue 'AWS_REGION'; if (-not $region) { $region = 'ap-south-1' }
        $need = "bedrock-runtime.$region.amazonaws.com"
        if (-not (Test-HostAllowed $need $allowed)) { Problem "AI_PROVIDER=anthropic_bedrock: add $need to EGRESS_ALLOWED_HOSTS" }
    }
    if ($sttUrl -like 'https://*') {
        $sttHost = Get-UrlHost $sttUrl
        if (-not (Test-HostAllowed $sttHost $allowed)) { Problem "STT_BASE_URL host $sttHost is not in EGRESS_ALLOWED_HOSTS" }
    }
}

Write-Host '== Backups'
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh status
if ($LASTEXITCODE -ne 0) { Problem 'backup status unavailable' }
Invoke-Compose exec -T backup sh /opt/medidesk/backup.sh healthcheck
if ($LASTEXITCODE -ne 0) { Problem 'no successful dump in the last 26 hours' }
$archiver = ((Invoke-Compose exec -T db psql -X -A -t -U postgres -d postgres -c "SELECT CASE WHEN last_failed_time IS NOT NULL AND (last_archived_time IS NULL OR last_failed_time > last_archived_time) THEN 'failing' ELSE 'ok' END FROM pg_stat_archiver" 2>$null) -join '').Trim()
if ($archiver -eq 'ok') { Write-Host 'ok      WAL archiving' }
else { Problem 'WAL archiving is failing (point-in-time recovery at risk; pg_wal may fill the disk)' }

Write-Host '== Database logins (least privilege)'
# The runtime login must own nothing (an owner could ALTER tables or disable the append-only
# audit trigger), have no CREATE/TRUNCATE, data rights on every table and only SELECT on
# alembic_version (so it cannot fake the schema version).
Invoke-DbRoles verify
if ($LASTEXITCODE -eq 0) { Write-Host "ok      runtime login '$(Get-DbRuntime)' cannot alter tables, disable triggers or write alembic_version" }
else { Problem 'database logins/grants are not least-privilege (see FAIL lines; run upgrade-db-roles.ps1)' }
# Only the one-shot migrate service may hold the schema owner login, never the API container.
# (The environment is compared here, never printed.)
$apiEnv = ((Invoke-Compose exec -T api env 2>$null) -join "`n")
$ownerPw = Get-EnvValue 'POSTGRES_OWNER_PASSWORD'
if (-not $apiEnv) {
    Problem "could not read the API container's environment"
} else {
    $leak = @()
    if ($apiEnv.Contains('MIGRATION_DATABASE_URL=')) { $leak += 'MIGRATION_DATABASE_URL' }
    if ($apiEnv.Contains("://$(Get-DbOwner):")) { $leak += 'schema-owner-URL' }
    if ($ownerPw -and $apiEnv.Contains($ownerPw)) { $leak += 'owner-password' }
    if ($leak.Count -eq 0) { Write-Host 'ok      API container has no schema owner login (only the migrate service has it)' }
    else { Problem "API container holds the schema owner login ($($leak -join ' ')) - use this release's docker-compose.prod.yml and run compose.ps1 up -d" }
}

Write-Host '== Disk space (database volume)'
$df = (Invoke-Compose exec -T db df -P /var/lib/postgresql 2>$null | Select-Object -Last 1)
Write-Host $df
$used = [int](((($df -split '\s+')[4]) -replace '%', ''))
if ($used -ge 85) { Problem "database disk is $used% full" }

Write-Host '== TLS certificates'
function Test-Cert([string]$Path, [double]$MinDays, [string]$Label) {
    $pem = (Invoke-Compose exec -T web cat $Path 2>$null) -join "`n"
    $m = [regex]::Match($pem, '-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----', 'Singleline')
    if (-not $m.Success) { Problem "${Label}: $Path not found"; return }
    $bytes = [Convert]::FromBase64String(($m.Groups[1].Value -replace '\s', ''))
    $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList (, $bytes)
    $left = ($cert.NotAfter - (Get-Date)).TotalDays
    if ($left -ge $MinDays) { Write-Host ("ok      {0} (valid until {1:yyyy-MM-dd HH:mm})" -f $Label, $cert.NotAfter) }
    else { Problem ("{0} expires {1:yyyy-MM-dd HH:mm} (less than {2} days left)" -f $Label, $cert.NotAfter, $MinDays) }
}
$mode = Get-EnvValue 'MEDIDESK_TLS_MODE'; if (-not $mode) { $mode = 'internal' }
$certFiles = @(Invoke-Compose exec -T web find /data/caddy/certificates -name '*.crt' 2>$null | Where-Object { $_ })
switch ($mode) {
    'internal' {
        Test-Cert /data/caddy/pki/authorities/local/root.crt 365 'local root CA (re-install on devices before it expires)'
        Test-Cert /data/caddy/pki/authorities/local/intermediate.crt (1 / 24) 'local intermediate CA (auto-renewed)'
        foreach ($f in $certFiles) { Test-Cert $f.Trim() (1 / 24) "server certificate $(Split-Path -Leaf $f.Trim()) (auto-renewed)" }
    }
    'files' { Test-Cert /etc/caddy/certs/fullchain.pem 21 'hospital/public certificate (replace before expiry)' }
    'acme-dns' { foreach ($f in $certFiles) { Test-Cert $f.Trim() 10 "ACME certificate $(Split-Path -Leaf $f.Trim()) (auto-renewed)" } }
}

Write-Host ''
if ($script:problems -eq 0) { Write-Host 'ALL CHECKS PASSED'; exit 0 }
Write-Host "$($script:problems) PROBLEM(S) - see docs\operations.md"
exit 1
