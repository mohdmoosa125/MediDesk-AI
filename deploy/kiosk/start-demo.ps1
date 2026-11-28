<#
.SYNOPSIS
  One-machine DEMO: starts the database, the API and the web app, then opens the kiosk.

.DESCRIPTION
  For showing MediDesk on one PC (the kiosk machine itself or a laptop). Uses the developer
  set-up from CLAUDE.md section 14: Docker Desktop (PostgreSQL), uv (Python) and Node.js must
  be installed and `.env` must exist. DEMO_MODE must be true: staff open demo accounts with one
  click and the kiosk offers "Try a demo visit". Synthetic data only, never real patients.

  This is NOT the hospital installation. For real use follow docs/deployment.md (HTTPS,
  DEMO_MODE=false, backups, two-step sign-in).

  The API and web app run in two minimised windows; close them (or run with -Stop) to stop.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\start-demo.ps1
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\start-demo.ps1 -NoKiosk   # staff screens only
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\start-demo.ps1 -Stop
#>
param(
  [switch]$NoKiosk,
  [switch]$Stop
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

function Test-Url([string]$url) {
  try { return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 $url).StatusCode -eq 200 } catch { return $false }
}

function Wait-Url([string]$url, [string]$name, [int]$seconds = 120) {
  $deadline = (Get-Date).AddSeconds($seconds)
  while ((Get-Date) -lt $deadline) {
    if (Test-Url $url) { Write-Host "$name is up."; return }
    Start-Sleep -Seconds 2
  }
  throw "$name did not start within $seconds seconds ($url). Check its window for errors."
}

if ($Stop) {
  Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'node.exe' OR Name = 'uv.exe'" |
    Where-Object {
      $_.CommandLine -match "uvicorn app.main:create_app" -or
      ($_.CommandLine -match "vite" -and $_.CommandLine -match [regex]::Escape($frontend))
    } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Push-Location $root; docker compose stop db | Out-Null; Pop-Location
  Write-Host "Demo stopped."
  return
}

if (-not (Test-Path (Join-Path $root ".env"))) {
  throw "No .env file. First time: Copy-Item .env.example .env (in $root) and set the passwords."
}
$demoLine = Select-String -Path (Join-Path $root ".env") -Pattern "^\s*DEMO_MODE\s*=\s*false" -Quiet
if ($demoLine) { throw "DEMO_MODE=false in .env. This script is only for the demo." }

Write-Host "1/4 Database (Docker)..."
Push-Location $root
docker compose up -d db | Out-Null
Pop-Location

Write-Host "2/4 Database schema and demo data..."
Push-Location $backend
uv run alembic upgrade head
uv run python -m scripts.seed_demo
Pop-Location

if (-not (Test-Url "http://127.0.0.1:8000/api/v1/health")) {
  Write-Host "3/4 API..."
  Start-Process powershell -WindowStyle Minimized -WorkingDirectory $backend -ArgumentList @(
    "-NoProfile", "-Command",
    "`$Host.UI.RawUI.WindowTitle='MediDesk API (demo)'; uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000"
  )
}
Wait-Url "http://127.0.0.1:8000/api/v1/health" "API"

if (-not (Test-Url "http://localhost:5173/")) {
  Write-Host "4/4 Web app..."
  if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Push-Location $frontend; npm install; Pop-Location
  }
  Start-Process powershell -WindowStyle Minimized -WorkingDirectory $frontend -ArgumentList @(
    "-NoProfile", "-Command",
    "`$Host.UI.RawUI.WindowTitle='MediDesk web (demo)'; npm run dev -- --host 127.0.0.1 --port 5173"
  )
}
Wait-Url "http://localhost:5173/" "Web app"

Write-Host ""
Write-Host "MediDesk demo is running."
Write-Host "  Staff screens: http://localhost:5173/login  (click a demo account, no password)"
Write-Host "  Patient kiosk: http://localhost:5173/kiosk  ('Try a demo visit' needs no slip)"

if (-not $NoKiosk) {
  & (Join-Path $PSScriptRoot "start-kiosk.ps1") -Url "http://localhost:5173/kiosk"
}
