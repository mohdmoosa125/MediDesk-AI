<#
.SYNOPSIS
  Opens the MediDesk kiosk automatically when this Windows user signs in.

.DESCRIPTION
  Registers a scheduled task "MediDesk Kiosk" (at logon of the current user) that runs
  start-kiosk.ps1. With -StartServer it first starts the local demo server (start-demo.ps1),
  for a single machine that is both server and kiosk. No administrator rights needed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\install-kiosk-autostart.ps1 -StartServer
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\install-kiosk-autostart.ps1 -Url https://opd.hospital.lan/kiosk
  powershell -ExecutionPolicy Bypass -File deploy\kiosk\install-kiosk-autostart.ps1 -Remove
#>
param(
  [string]$Url = "http://localhost:5173/kiosk",
  [switch]$StartServer,
  [switch]$Remove
)

$ErrorActionPreference = "Stop"
$taskName = "MediDesk Kiosk"

if ($Remove) {
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Removed the '$taskName' start-up task."
  return
}

$kiosk = Join-Path $PSScriptRoot "start-kiosk.ps1"
$command = "& '$kiosk' -Url '$Url'"
if ($StartServer) {
  $server = Join-Path $PSScriptRoot "start-demo.ps1"
  $command = "& '$server' -NoKiosk; $command"
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Minimized -Command `"$command`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
  -Description "Opens the MediDesk patient kiosk full-screen at sign-in." -Force | Out-Null

Write-Host "Done. The kiosk opens automatically the next time $env:USERNAME signs in."
Write-Host "Remove it with: install-kiosk-autostart.ps1 -Remove"
