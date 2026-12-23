# Stops and starts the Life Manager server, whichever way it runs.
#   powershell -ExecutionPolicy Bypass -File .\scripts\restart-server.ps1            (restart)
#   powershell -ExecutionPolicy Bypass -File .\scripts\restart-server.ps1 -StopOnly  (stop)
# With autostart installed (scripts\install-autostart.ps1) it uses the scheduled task, which runs
# hidden; otherwise it starts run-server.ps1 in a minimized window.
param([switch]$StopOnly)
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
Set-Location $root
$taskName = "Life Manager server"
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue

# Stop the run-server.ps1 wrappers first, so a -KeepAlive loop can't start Python again,
# then whatever listens on 8443 (Python keeps running if only its parent is stopped).
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*run-server.ps1*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false -ErrorAction SilentlyContinue }
if ($task -and $task.State -eq "Running") { Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue }
# Also the internal port 8445 and any "python -m lifemanager.serve": a stuck server may have lost
# port 8443 while still holding 8445, and the new one couldn't start beside it.
$ids = @(Get-NetTCPConnection -LocalPort 8443, 8445 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess)
$ids += @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*-m lifemanager.serve*' } | Select-Object -ExpandProperty ProcessId)
foreach ($id in ($ids | Sort-Object -Unique)) { Stop-Process -Id $id -Force -Confirm:$false -ErrorAction SilentlyContinue }
for ($i = 0; $i -lt 20 -and (Get-NetTCPConnection -LocalPort 8443, 8445 -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
if ($StopOnly) { Write-Host "Server stopped."; exit 0 }

if ($task) {
  Start-ScheduledTask -TaskName $taskName
  $how = "scheduled task (hidden)"
} else {
  Start-Process powershell.exe -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit', '-File', "$PSScriptRoot\run-server.ps1" `
    -WorkingDirectory $root -WindowStyle Minimized
  $how = "minimized window"
}
$code = "000"
for ($i = 0; $i -lt 30 -and $code -ne "200"; $i++) {
  Start-Sleep -Milliseconds 700
  $code = & curl.exe -s --ssl-no-revoke -o NUL -w "%{http_code}" https://localhost:8443/api/v1/health
}
if ($code -eq "200") { Write-Host "Server running ($how)." -ForegroundColor Green }
else { Write-Host "Server did not come up: check data\server.log." -ForegroundColor Red; exit 1 }
