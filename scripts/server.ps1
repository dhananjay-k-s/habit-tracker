# Start, stop, restart or check the Life Manager server - the simple way.
# Double-click server.cmd in the project folder for a menu, or type in that folder:
#   .\server status     is it running, and if not, why
#   .\server start      start it (and turn automatic start back on)
#   .\server stop       stop it (and pause automatic start until "start")
#   .\server restart    stop and start again
#   .\server log        the last lines of the server's log
# Guide: docs\SERVER.md
param([ValidateSet("", "status", "start", "stop", "restart", "log")][string]$Action = "")
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
Set-Location $root
$taskName = "Life Manager server"
$logFile = Join-Path $root "data\server.log"

function Get-Task { Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue }
function Test-Answering {
  $code = & curl.exe -s --ssl-no-revoke -m 5 -o NUL -w "%{http_code}" https://localhost:8443/api/v1/health
  return ($code -eq "200")
}
function Get-ServerProcesses {
  Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*-m lifemanager.serve*' }
}
function Test-Port([int]$port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
function Write-Line([string]$label, [string]$text, [string]$color = "Gray") {
  Write-Host ("  {0,-22}" -f $label) -NoNewline; Write-Host $text -ForegroundColor $color
}

function Show-Status {
  $answering = Test-Answering
  $task = Get-Task
  $procs = @(Get-ServerProcesses)
  Write-Host ""
  if ($answering) {
    Write-Host "  RUNNING - the server is answering." -ForegroundColor Green
  } elseif ($procs.Count -gt 0) {
    Write-Host "  STUCK - the server program is running but not answering." -ForegroundColor Red
  } else {
    Write-Host "  STOPPED - the server is not running." -ForegroundColor Yellow
  }
  Write-Host ""
  $addr = "https://$(([Environment]::MachineName).ToLower()).local:8443"
  Write-Line "Address" $addr
  if ($procs.Count -gt 0) {
    $since = ($procs | Sort-Object CreationDate | Select-Object -First 1).CreationDate
    Write-Line "Server program" ("running since {0:yyyy-MM-dd HH:mm}" -f $since)
  } else { Write-Line "Server program" "not running" }
  Write-Line "Port 8443 (phone)" $(if (Test-Port 8443) { "open" } else { "closed" }) $(if (Test-Port 8443) { "Gray" } else { "Yellow" })
  if (-not $task) { Write-Line "Automatic start" "not installed (scripts\install-autostart.ps1)" "Yellow" }
  elseif ($task.State -eq "Disabled") { Write-Line "Automatic start" "paused (server stop); 'server start' turns it on" "Yellow" }
  else { Write-Line "Automatic start" "on (at sign-in, and checked every 5 minutes)" }
  Write-Line "Log" "data\server.log"
  if (Test-Path $logFile) {
    $errors = @(Select-String -Path $logFile -Pattern '^\d{4}-\d\d-\d\d [\d:,]+ ERROR ')
    $heading = "Last problems in the log:"
    if ($answering -and $procs.Count -gt 0) {
      # While it runs, only what happened since this start; older problems are history.
      $since = ($procs | Sort-Object CreationDate | Select-Object -First 1).CreationDate.ToString("yyyy-MM-dd HH:mm:ss")
      $errors = @($errors | Where-Object { $_.Line.Substring(0, 19) -ge $since })
      $heading = "Problems since it started:"
    }
    $errors = @($errors | Select-Object -Last 3)
    if ($errors.Count -gt 0) {
      Write-Host ""
      Write-Host "  $heading"
      foreach ($e in $errors) {
        $t = $e.Line; if ($t.Length -gt 110) { $t = $t.Substring(0, 110) + "..." }
        Write-Host "    $t" -ForegroundColor DarkGray
      }
    }
  }
  Write-Host ""
  if (-not $answering) {
    $what = $(if ($procs.Count -gt 0) { "restart" } else { "start" })
    Write-Host "  To fix it: .\server $what   (or double-click server.cmd and choose $what)" -ForegroundColor Cyan
    Write-Host ""
  }
  return $answering
}

function Start-Server {
  $task = Get-Task
  if ($task -and $task.State -eq "Disabled") { Enable-ScheduledTask -TaskName $taskName | Out-Null; Write-Host "Automatic start is on again." }
  if (Test-Answering) { Write-Host "The server is already running." -ForegroundColor Green; return $true }
  Write-Host "Starting the server..."
  & "$PSScriptRoot\restart-server.ps1" | Out-Host
  return (Test-Answering)
}

function Stop-Server {
  $task = Get-Task
  # Pause the task first, or its 5-minute check would start the server again.
  if ($task -and $task.State -ne "Disabled") { Disable-ScheduledTask -TaskName $taskName | Out-Null }
  & "$PSScriptRoot\restart-server.ps1" -StopOnly | Out-Host
  if ($task) { Write-Host "Automatic start is paused until you run: .\server start" }
  return (-not (Test-Answering))
}

function Restart-Server {
  $task = Get-Task
  if ($task -and $task.State -eq "Disabled") { Enable-ScheduledTask -TaskName $taskName | Out-Null; Write-Host "Automatic start is on again." }
  Write-Host "Restarting the server..."
  & "$PSScriptRoot\restart-server.ps1" | Out-Host
  return (Test-Answering)
}

function Show-Log {
  if (-not (Test-Path $logFile)) { Write-Host "No log yet (data\server.log)."; return $true }
  Get-Content $logFile -Tail 30 | ForEach-Object {
    $color = $(if ($_ -match ' ERROR ') { "Red" } elseif ($_ -match ' WARNING ') { "Yellow" } else { "Gray" })
    Write-Host $_ -ForegroundColor $color
  }
  Write-Host ""
  Write-Host "The full log is data\server.log (older parts: server.log.1 to .3)."
  return $true
}

function Invoke-Action([string]$a) {
  switch ($a) {
    "status"  { return (Show-Status) }
    "start"   { return (Start-Server) }
    "stop"    { return (Stop-Server) }
    "restart" { return (Restart-Server) }
    "log"     { return (Show-Log) }
  }
}

if ($Action) {
  $ok = Invoke-Action $Action
  if ($ok) { exit 0 } else { exit 1 }
}

# No action given (double-clicked): show the status, then a menu.
while ($true) {
  Show-Status | Out-Null
  Write-Host "  1  Start     2  Stop     3  Restart     4  Show the log     Enter  Close"
  $choice = Read-Host "  Choose"
  switch ($choice.Trim()) {
    "1" { Start-Server | Out-Null }
    "2" { Stop-Server | Out-Null }
    "3" { Restart-Server | Out-Null }
    "4" { Show-Log | Out-Null; Read-Host "  Press Enter to go back" | Out-Null }
    default { exit 0 }
  }
}
