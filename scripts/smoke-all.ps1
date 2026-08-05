$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "== API smoke =="
Set-Location (Join-Path $Root "services\api")
& .\.venv\Scripts\python.exe scripts\smoke.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "== Realtime smoke =="
Set-Location (Join-Path $Root "services\realtime")
npm run smoke
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "All stability smokes passed."
