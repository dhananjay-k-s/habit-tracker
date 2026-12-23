# Sets up HTTPS (a local certificate made with mkcert) and a token, and writes everything it does to data\setup.log.
# Run from this folder in PowerShell:  powershell -ExecutionPolicy Bypass -File .\scripts\setup-https.ps1
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
$ErrorActionPreference = "Continue"
Set-Location $root
New-Item -ItemType Directory -Force -Path "$root\data" | Out-Null
Start-Transcript -Path "$root\data\setup.log" -Force | Out-Null

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

try {
  Step "1. Find mkcert"
  $mk = (Get-Command mkcert -ErrorAction SilentlyContinue).Source
  if (-not $mk) {
    $cand = "$env:LOCALAPPDATA\Microsoft\WinGet\Links\mkcert.exe"
    if (Test-Path $cand) { $mk = $cand }
  }
  if (-not $mk) {
    Write-Host "mkcert not found. Downloading the official Windows build into .\tools ..."
    New-Item -ItemType Directory -Force -Path "$root\tools" | Out-Null
    $mk = "$root\tools\mkcert.exe"
    Invoke-WebRequest -Uri "https://dl.filippo.io/mkcert/latest?for=windows/amd64" -OutFile $mk -UseBasicParsing
  }
  Write-Host "Using: $mk"
  & $mk -version

  Step "2. Detect this laptop's name and Wi-Fi address"
  $name = $env:COMPUTERNAME.ToLower()
  # Use the adapter that carries the default route (the real network), and skip
  # virtual adapters by their hardware description: VirtualBox's is named "Ethernet 3" here.
  $virtual = "VirtualBox|VMware|Hyper-V|Virtual|TAP|WSL|Loopback"
  $real = Get-NetAdapter -ErrorAction SilentlyContinue |
    Where-Object { $_.Status -eq "Up" -and $_.InterfaceDescription -notmatch $virtual -and $_.Name -notmatch "vEthernet" }
  $ip = $null
  if ($real) {
    $route = Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
      Where-Object { $real.ifIndex -contains $_.ifIndex } |
      Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
    if ($route) {
      $ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.ifIndex -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "169.254*" } | Select-Object -First 1).IPAddress
    }
    if (-not $ip) {
      # No default route: prefer a Wi-Fi adapter, then any other real adapter.
      $pick = @($real | Where-Object { $_.Name -match "Wi-?Fi|WLAN" }) + @($real | Where-Object { $_.Name -notmatch "Wi-?Fi|WLAN" })
      foreach ($a in $pick) {
        $ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $a.ifIndex -ErrorAction SilentlyContinue |
          Where-Object { $_.IPAddress -notlike "169.254*" } | Select-Object -First 1).IPAddress
        if ($ip) { break }
      }
    }
  }
  Write-Host "Name: $name   Address: $ip"
  if (-not $ip) { Write-Host "Could not detect the address. Pass it by hand: .\scripts\setup-https.ps1 (edit `$ip above)" -ForegroundColor Yellow }

  Step "3. Trust the local certificate authority (a Windows security prompt may appear: choose Yes)"
  & $mk -install

  Step "4. Make the server certificate"
  New-Item -ItemType Directory -Force -Path "$root\certs" | Out-Null
  & $mk -cert-file "$root\certs\server.pem" -key-file "$root\certs\server-key.pem" "$name.local" $ip localhost 127.0.0.1

  Step "5. Copy the root certificate for the iPhone"
  $caRoot = (& $mk -CAROOT)
  Copy-Item "$caRoot\rootCA.pem" "$root\certs\rootCA-for-iphone.crt" -Force
  Write-Host "Copied to certs\rootCA-for-iphone.crt (the private key stays in $caRoot and is never copied)"

  Step "6. Make a token if none exists (.env is ignored by git)"
  if (-not (Test-Path "$root\.env")) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $tok = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+","-").Replace("/","_")
    "LM_TOKEN=$tok" | Set-Content "$root\.env" -Encoding ascii
    Write-Host "Created .env with a new token."
  } else { Write-Host ".env already exists." }

  Step "7. Firewall"
  Write-Host "Run .\scripts\setup-firewall.ps1 to add the Private-network rule for port 8443 (it asks for Administrator rights)."

  Step "Done"
  Write-Host "Next: .\scripts\run-server.ps1"
}
catch { Write-Host "FAILED: $($_ | Out-String)" -ForegroundColor Red }
finally { Stop-Transcript | Out-Null }
