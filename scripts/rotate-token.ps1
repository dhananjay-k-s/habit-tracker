# Replaces LM_TOKEN in .env with a new random token, restarts the server, and checks
# that the old token is refused (401) and the new one accepted (200).
# The token is never printed: it is copied to the clipboard. Show it as a QR code for
# the iPhone with .\scripts\show-token-qr.ps1.
#   powershell -ExecutionPolicy Bypass -File .\scripts\rotate-token.ps1
#   add -NoRestart to only change .env (restart the server yourself afterwards)
param([switch]$NoRestart)
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
$ErrorActionPreference = "Stop"
Set-Location $root
$envFile = "$root\.env"
if (-not (Test-Path $envFile)) { Write-Host "No .env. Run scripts\setup-https.ps1 first." -ForegroundColor Red; exit 1 }

function Read-Token { ((Get-Content $envFile | Where-Object { $_ -match '^LM_TOKEN=' }) -replace '^LM_TOKEN=', '').Trim() }

$old = Read-Token
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$new = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")

# Rewrite .env, keeping every other line.
$lines = @(Get-Content $envFile | Where-Object { $_ -notmatch '^LM_TOKEN=' }) + "LM_TOKEN=$new"
Set-Content -Path $envFile -Value $lines -Encoding ascii
Set-Clipboard -Value $new
Write-Host "New token written to .env and copied to the clipboard." -ForegroundColor Green

if ($NoRestart) { Write-Host "Restart the server (scripts\run-server.ps1) for the new token to take effect."; exit 0 }

# Restart the server so it reads the new token.
& "$PSScriptRoot\restart-server.ps1" | Out-Host

# Check: old token refused, new token accepted (tokens go in headers only, never on screen).
$url = "https://localhost:8443/api/v1/widget/today"
function Get-Status($token) {
  $code = & curl.exe -s --ssl-no-revoke -o NUL -w "%{http_code}" -H "Authorization: Bearer $token" $url
  return "$code"
}
$newCode = "000"
for ($i = 0; $i -lt 20 -and $newCode -ne "200"; $i++) { Start-Sleep -Milliseconds 750; $newCode = Get-Status $new }
$oldCode = if ($old) { Get-Status $old } else { "(none)" }
Write-Host "Old token -> $oldCode (expected 401)   New token -> $newCode (expected 200)"
if ($newCode -eq "200" -and ($oldCode -eq "401" -or $oldCode -eq "(none)")) {
  Write-Host "Token changed. Next: update the iPhone (README > 'Changing the token')." -ForegroundColor Green
} else {
  Write-Host "Something is off: check data\server.log." -ForegroundColor Red
  exit 1
}
