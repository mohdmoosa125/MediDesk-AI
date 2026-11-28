<#
.SYNOPSIS
  Opens the MediDesk patient kiosk full-screen (Chrome or Edge kiosk mode, silent printing).

.DESCRIPTION
  Waits until the MediDesk server answers, then starts the browser in kiosk mode with
  --kiosk-printing, so the patient sheet goes straight to the Windows default printer.
  If the browser is closed (Alt+F4, crash), it is opened again after 3 seconds.
  Stop it with Ctrl+C in this window, or end the "MediDesk Kiosk" scheduled task.

.EXAMPLE
  # Same machine as the server (demo box): http://localhost is a secure context, the mic works.
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\start-kiosk.ps1

.EXAMPLE
  # Separate kiosk PC: the server must use HTTPS with a certificate this PC trusts.
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\start-kiosk.ps1 -Url https://opd.hospital.lan/kiosk
#>
param(
  [string]$Url = "http://localhost:5173/kiosk",
  # Browser profile used only by the kiosk (keeps it separate from any staff browsing).
  [string]$ProfileDir = (Join-Path $env:LOCALAPPDATA "MediDeskKiosk\profile"),
  [switch]$NoRestart
)

$ErrorActionPreference = "Stop"

function Find-Browser {
  $candidates = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
  )
  foreach ($path in $candidates) {
    if ($path -and (Test-Path $path)) { return $path }
  }
  throw "Neither Google Chrome nor Microsoft Edge was found. Install Chrome, then run this again."
}

function Wait-Server([string]$target) {
  $uri = [Uri]$target
  $health = "{0}://{1}/api/v1/health" -f $uri.Scheme, $uri.Authority
  Write-Host "Waiting for MediDesk at $health ..."
  while ($true) {
    try {
      $response = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 $health
      if ($response.StatusCode -eq 200) { return }
    } catch {
      Start-Sleep -Seconds 3
    }
  }
}

$browser = Find-Browser
New-Item -ItemType Directory -Force $ProfileDir | Out-Null
Wait-Server $Url

$arguments = @(
  "--kiosk", $Url,
  "--kiosk-printing",                  # print the patient sheet without a dialog
  "--user-data-dir=`"$ProfileDir`"",
  "--no-first-run",
  "--no-default-browser-check",
  "--disable-translate",
  "--disable-pinch",
  "--overscroll-history-navigation=0", # no swipe-back to the previous patient
  "--disable-features=TranslateUI",
  "--autoplay-policy=no-user-gesture-required" # questions are read aloud
)

Write-Host "Opening the kiosk: $Url (browser: $browser)"
do {
  $process = Start-Process -FilePath $browser -ArgumentList $arguments -PassThru
  $process.WaitForExit()
  if ($NoRestart) { break }
  Write-Host "Browser closed. Opening the kiosk again in 3 seconds (Ctrl+C to stop)."
  Start-Sleep -Seconds 3
} while ($true)
