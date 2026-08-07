$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "== API offline smoke (memory mode) =="
Set-Location (Join-Path $Root "services\api")
python scripts\smoke_offline.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "== Portal smoke =="
Set-Location (Join-Path $Root "apps\web")
npm run smoke
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "== API live smoke (requires API on :8000) =="
Set-Location (Join-Path $Root "services\api")
if (Test-Path .\.venv\Scripts\python.exe) {
  & .\.venv\Scripts\python.exe scripts\smoke.py
} else {
  python scripts\smoke.py
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "== Realtime smoke =="
Set-Location (Join-Path $Root "services\realtime")
npm run smoke
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "All stability smokes passed."
