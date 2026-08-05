$ErrorActionPreference = "Stop"
$ApiRoot = Join-Path (Split-Path -Parent $PSScriptRoot) "services\api"
Set-Location $ApiRoot

if (-not (Test-Path ".\.venv\Scripts\uvicorn.exe")) {
  Write-Host "Creating venv and installing dependencies…"
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install --upgrade pip
  .\.venv\Scripts\pip.exe install -r requirements.txt
}

if (-not (Test-Path ".\.env")) {
  Copy-Item ".\.env.example" ".\.env"
  Write-Host "Created .env from .env.example"
}

$existing = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty OwningProcess -Unique
if ($existing) {
  Write-Host "Port 8000 is in use by PID(s): $($existing -join ', '). Stop that process first."
  exit 1
}

Write-Host "Starting wIoT API on http://127.0.0.1:8000"
& .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
