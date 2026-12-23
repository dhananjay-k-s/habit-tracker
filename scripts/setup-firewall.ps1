# Firewall setup for Life Manager (plan item 2.7). Run it yourself; it asks for
# Administrator rights (a Windows prompt) and asks before every change.
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup-firewall.ps1
#
# What it does, in a safe order:
#   1. If the current Wi-Fi is marked "Public", offers to mark it "Private" (your home network).
#   2. Adds an inbound rule: port 8443, TCP, Private networks only, for the Python that runs the server.
#   3. Lists inbound rules that let any python.exe accept connections on Public networks,
#      and offers to DISABLE them (not delete; re-enable any time in "Windows Defender Firewall
#      with Advanced Security" or with Enable-NetFirewallRule).
# Everything it does is written to data\firewall.log.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).

# --- Elevate if needed (shows the Windows Administrator prompt) ---
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
  Write-Host "Asking for Administrator rights..." -ForegroundColor Cyan
  Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-File", "`"$PSCommandPath`""
  exit
}

New-Item -ItemType Directory -Force -Path "$root\data" | Out-Null
Start-Transcript -Path "$root\data\firewall.log" -Append | Out-Null

function Ask($question) {
  $a = Read-Host "$question [y/N]"
  return $a -match '^(y|yes)$'
}

try {
  # Which python.exe actually runs the server: the venv points at its base install.
  $cfg = Get-Content "$root\.venv\pyvenv.cfg" | Where-Object { $_ -match '^\s*home\s*=' }
  $pythonHome = ($cfg -replace '^\s*home\s*=\s*', '').Trim()
  $python = Join-Path $pythonHome "python.exe"
  if (-not (Test-Path $python)) { throw "Could not find the server's python.exe ($python)." }
  Write-Host "`nServer runs on: $python"

  # --- 1. Network profile ---
  Write-Host "`n== 1. Network profile" -ForegroundColor Cyan
  $profiles = Get-NetConnectionProfile
  $profiles | Format-Table InterfaceAlias, Name, NetworkCategory -AutoSize | Out-Host
  foreach ($p in $profiles | Where-Object { $_.NetworkCategory -eq "Public" }) {
    Write-Host "'$($p.Name)' on $($p.InterfaceAlias) is marked Public."
    Write-Host "Mark it Private only if this is your own home network (not a cafe, hotel or work network)."
    if (Ask "Mark '$($p.Name)' as Private?") {
      Set-NetConnectionProfile -InterfaceIndex $p.InterfaceIndex -NetworkCategory Private
      Write-Host "Done: '$($p.Name)' is now Private." -ForegroundColor Green
    } else {
      Write-Host "Left as Public. The Private-only rule below won't apply on this network, so keep the Public rules for now (answer N in step 3)." -ForegroundColor Yellow
    }
  }

  # --- 2. Life Manager rule ---
  Write-Host "`n== 2. Rule for Life Manager (TCP 8443, Private only)" -ForegroundColor Cyan
  $name = "Life Manager (TCP 8443, Private)"
  Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  Get-NetFirewallRule -DisplayName "Life manager early test" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 `
    -Program $python -Profile Private -Description "Life Manager server ($root). Added by scripts\setup-firewall.ps1." | Out-Null
  Write-Host "Added: $name" -ForegroundColor Green

  # --- 3. Python rules open on Public networks ---
  Write-Host "`n== 3. Python rules that allow Public networks" -ForegroundColor Cyan
  $open = foreach ($f in Get-NetFirewallApplicationFilter | Where-Object { $_.Program -like '*python*' }) {
    $r = $f | Get-NetFirewallRule
    if ($r.Direction -eq "Inbound" -and $r.Action -eq "Allow" -and $r.Enabled -eq "True" -and
        ($r.Profile -match "Public|Any") -and $r.DisplayName -ne $name) {
      $port = $r | Get-NetFirewallPortFilter
      [pscustomobject]@{ Rule = $r; Name = $r.DisplayName; Profile = $r.Profile; Protocol = $port.Protocol; Port = $port.LocalPort; Program = $f.Program }
    }
  }
  if (-not $open) {
    Write-Host "None found."
  } else {
    $open | Format-Table Name, Profile, Protocol, Port, Program -AutoSize -Wrap | Out-Host
    Write-Host "These let any program run by that Python accept connections from other devices on Public networks (cafes, hotels)."
    Write-Host "Windows created them when you once clicked 'Allow' for Python. Disabling is reversible."
    $privateNow = -not (Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq "Public" })
    if (-not $privateNow) { Write-Host "Your current network is still Public: disabling these would cut off the iPhone." -ForegroundColor Yellow }
    if (Ask "Disable these $(@($open).Count) rules?") {
      $open | ForEach-Object { $_.Rule | Disable-NetFirewallRule }
      Write-Host "Disabled. To undo: Enable-NetFirewallRule -DisplayName 'python.exe'  (and 'Python')" -ForegroundColor Green
    } else {
      Write-Host "Left as they are."
    }
  }

  Write-Host "`n== Done. Now check from the iPhone: open https://$($env:COMPUTERNAME.ToLower()).local:8443/ in Safari." -ForegroundColor Cyan
}
catch { Write-Host "FAILED: $($_ | Out-String)" -ForegroundColor Red }
finally { Stop-Transcript | Out-Null }
