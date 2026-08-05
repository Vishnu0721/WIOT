$ErrorActionPreference = "Stop"
$RealtimeRoot = Join-Path (Split-Path -Parent $PSScriptRoot) "services\realtime"
Set-Location $RealtimeRoot

if (-not (Test-Path ".\node_modules")) {
  Write-Host "Installing realtime dependencies…"
  npm install
}

if (-not (Test-Path ".\.env")) {
  Copy-Item ".\.env.example" ".\.env"
  Write-Host "Created .env from .env.example"
}

$existing = Get-NetTCPConnection -LocalPort 8010 -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty OwningProcess -Unique
if ($existing) {
  Write-Host "Port 8010 is in use by PID(s): $($existing -join ', '). Stop that process first."
  exit 1
}

Write-Host "Starting wIoT Realtime on http://127.0.0.1:8010"
npm run dev
