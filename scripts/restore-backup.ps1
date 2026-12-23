# Restores data\life.db from a backup in data\backups.
#   powershell -ExecutionPolicy Bypass -File .\scripts\restore-backup.ps1              (pick from a list)
#   powershell -ExecutionPolicy Bypass -File .\scripts\restore-backup.ps1 -Backup life-2026-12-21.db
# It stops the server, saves the current database as data\backups\pre-restore-<time>.db,
# removes leftover life.db-wal / life.db-shm, copies the backup in, and starts the server again.
param([string]$Backup, [switch]$NoRestart)
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
$ErrorActionPreference = "Stop"
Set-Location $root
$dir = "$root\data\backups"
$all = @(Get-ChildItem $dir -Filter "*.db" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
if (-not $all) { Write-Host "No backups in data\backups." -ForegroundColor Red; exit 1 }

if (-not $Backup) {
  Write-Host "Backups (newest first):"
  for ($i = 0; $i -lt $all.Count; $i++) {
    Write-Host ("  {0,2}. {1}   {2:ddd d MMM yyyy HH:mm}   {3:N0} KB" -f ($i + 1), $all[$i].Name, $all[$i].LastWriteTime, ($all[$i].Length / 1KB))
  }
  $n = Read-Host "Number to restore (Enter to cancel)"
  if (-not $n) { Write-Host "Cancelled."; exit 0 }
  $Backup = $all[[int]$n - 1].Name
}
$path = Join-Path $dir $Backup
if (-not (Test-Path $path)) { Write-Host "Not found: $path" -ForegroundColor Red; exit 1 }
$answer = Read-Host "Replace the current data with $Backup? Changes made since then will be set aside (kept in a pre-restore copy). [y/N]"
if ($answer -notmatch '^(y|yes)$') { Write-Host "Cancelled."; exit 0 }

# Stop the server so nothing writes during the restore.
& "$PSScriptRoot\restart-server.ps1" -StopOnly | Out-Host

& "$root\.venv\Scripts\python.exe" -m lifemanager.restore $path
$ok = $LASTEXITCODE -eq 0

if (-not $NoRestart) { & "$PSScriptRoot\restart-server.ps1" | Out-Host }
if (-not $ok) { exit 1 }
