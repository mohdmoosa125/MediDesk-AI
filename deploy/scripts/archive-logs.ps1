# Archive container logs per day into deploy\logs\YYYY\MM\<date>-<service>.log.gz and delete
# archives older than LOG_RETENTION_DAYS (default 400: DPDP Rules need >= 1 year, CERT-In
# 180 days; keep them on storage in India). Run daily (Task Scheduler) and BEFORE every
# upgrade or "compose down" (recreated containers lose their Docker logs).
#   .\deploy\scripts\archive-logs.ps1 [-DaysBack 7]
param([int]$DaysBack = 7)
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
$logDir = if ($env:MEDIDESK_LOG_DIR) { $env:MEDIDESK_LOG_DIR } else { Join-Path $DeployDir 'logs' }
$retention = if ($env:LOG_RETENTION_DAYS) { [int]$env:LOG_RETENTION_DAYS } else { 400 }
$services = @('db', 'migrate', 'api', 'web', 'backup')
$running = @(Invoke-Compose ps --services 2>$null)
foreach ($opt in 'stt', 'egress-proxy') { if ($running -contains $opt) { $services += $opt } }

for ($i = 1; $i -le $DaysBack; $i++) {
    $day = (Get-Date).Date.AddDays(-$i)
    $dayText = $day.ToString('yyyy-MM-dd')
    $dir = Join-Path $logDir (Join-Path $day.ToString('yyyy') $day.ToString('MM'))
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    foreach ($s in $services) {
        $out = Join-Path $dir "$dayText-$s.log.gz"
        if (Test-Path -LiteralPath $out) { continue }
        $lines = Invoke-Compose logs --no-color --timestamps --since "${dayText}T00:00:00" --until "${dayText}T23:59:59" $s 2>$null
        $text = if ($lines) { ($lines -join "`n") + "`n" } else { '' }
        $bytes = (New-Object System.Text.UTF8Encoding $false).GetBytes($text)
        $file = [IO.File]::Create("$out.tmp")
        $gzip = New-Object System.IO.Compression.GZipStream($file, [IO.Compression.CompressionMode]::Compress)
        $gzip.Write($bytes, 0, $bytes.Length)
        $gzip.Dispose(); $file.Dispose()
        Move-Item -LiteralPath "$out.tmp" -Destination $out
    }
}
Get-ChildItem -LiteralPath $logDir -Recurse -Filter '*.log.gz' -File |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$retention) } |
    ForEach-Object { Write-Host "deleting $($_.FullName)"; Remove-Item -LiteralPath $_.FullName }
Write-Host "Logs archived under $logDir (retention $retention days)."
