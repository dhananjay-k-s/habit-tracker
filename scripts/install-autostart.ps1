# Starts Life Manager automatically when you sign in to Windows (no Administrator needed).
# Install:    powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
# Uninstall:  powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1 -Remove
param([switch]$Remove)
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
$name = "Life Manager server"
if ($Remove) {
  Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Removed the '$name' task."
  exit 0
}
$script = Join-Path $PSScriptRoot "run-server.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -KeepAlive" -WorkingDirectory $root
$atLogOn = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# Watchdog: try to start the task every 5 minutes. While the server runs, Windows ignores the
# extra start (IgnoreNew), so this only matters if the server and its keep-alive loop both died
# (it happened once on 2026-12-22, with no error in the log).
$watchdog = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($atLogOn, $watchdog) -Settings $settings -Force | Out-Null
Write-Host "Installed. The server starts hidden when you sign in, and again within 5 minutes if it ever stops. Restart it any time with .\scripts\restart-server.ps1 (logs: data\server.log)."
