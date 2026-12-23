# Starts Life Manager over HTTPS on port 8443.
# Run:  powershell -ExecutionPolicy Bypass -File .\scripts\run-server.ps1
# -KeepAlive (used by autostart): if the server stops unexpectedly, start it again after 10 seconds.
param([switch]$KeepAlive)
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
Set-Location $root
if (-not (Test-Path "$root\.env")) { Write-Host "No .env. Run scripts\setup-https.ps1 first." -ForegroundColor Red; exit 1 }
Get-Content "$root\.env" | ForEach-Object {
  if ($_ -match "^\s*([^#=]+)=(.*)$") { Set-Item -Path "env:$($matches[1].Trim())" -Value $matches[2].Trim() }
}
if (-not $env:LM_TOKEN) { Write-Host "No LM_TOKEN in .env. Run scripts\setup-https.ps1 first." -ForegroundColor Red; exit 1 }
foreach ($f in "server.pem", "server-key.pem") {
  if (-not (Test-Path "$root\certs\$f")) { Write-Host "Missing certs\$f. Run scripts\setup-https.ps1 first." -ForegroundColor Red; exit 1 }
}
# Serves https:// on port 8443, and redirects plain http:// on the same port to https://.
$env:LM_CERT = "$root\certs\server.pem"
$env:LM_KEY = "$root\certs\server-key.pem"
do {
  & "$root\.venv\Scripts\python.exe" -m lifemanager.serve
  $code = $LASTEXITCODE
  if ($KeepAlive -and $code -ne 0) {
    Write-Host "Server stopped (exit code $code). Starting again in 10 seconds..."
    Start-Sleep -Seconds 10
  }
} while ($KeepAlive -and $code -ne 0)
