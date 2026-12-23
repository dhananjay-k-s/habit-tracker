# Shows the token as a QR code in a window. Scan it with the iPhone Camera and tap Copy.
# Run:  powershell -ExecutionPolicy Bypass -File .\scripts\show-token-qr.ps1
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
Set-Location $root
& "$root\.venv\Scripts\python.exe" -m lifemanager.token_qr
