# Full-stack browser test against a disposable database (acm_e2e). Never touches your data.
# Uses ports 8010 (API) and 3010 (web) so a running development stack is unaffected.
param([string]$Shots = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'etsy-acm\venv'
$bin = if ($env:PG_BIN) { $env:PG_BIN } else { 'C:\Program Files\PostgreSQL\18\bin' }
& (Join-Path $PSScriptRoot 'dev-db.ps1') start
$env:PGPASSWORD = 'acm_dev'
& "$bin\psql.exe" -h 127.0.0.1 -p 5433 -U acm -d postgres -q -c 'set client_min_messages=warning' -c 'drop database if exists acm_e2e with (force)' -c 'create database acm_e2e'
$env:ACM_DATABASE_URL = 'postgresql+psycopg://acm:acm_dev@127.0.0.1:5433/acm_e2e'
$env:ACM_STORAGE_PATH = Join-Path $env:TEMP ('acm-e2e-' + [guid]::NewGuid().ToString('N'))
$env:ACM_RUN_SCHEDULER = 'false'
$env:ACM_ALLOW_LIVE_ACTIONS = 'false'
# Never use a local Ollama that happens to be running: results must not depend on this PC's model or speed.
$env:ACM_OLLAMA_BASE_URL = 'http://127.0.0.1:9'
$py = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts\python.exe'
$procs = @()
try {
  Push-Location (Join-Path $root 'backend')
  & $py -m alembic upgrade head
  $procs += Start-Process $py -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8010', '--no-access-log' -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $env:TEMP 'acm-e2e-api.log') -RedirectStandardError (Join-Path $env:TEMP 'acm-e2e-api.err.log')
  Pop-Location
  Push-Location (Join-Path $root 'frontend')
  $env:API_URL = 'http://127.0.0.1:8010'
  $env:NEXT_DIST_DIR = '.next-e2e'
  npx next build | Select-Object -Last 2
  $procs += Start-Process node -ArgumentList 'node_modules/next/dist/bin/next', 'start', '-p', '3010', '-H', '127.0.0.1' -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $env:TEMP 'acm-e2e-web.log') -RedirectStandardError (Join-Path $env:TEMP 'acm-e2e-web.err.log')
  for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3010/api/health -TimeoutSec 3 | Out-Null; break } catch { Start-Sleep 1 } }
  $env:E2E_URL = 'http://127.0.0.1:3010'
  if ($Shots) { $env:E2E_SHOTS = $Shots }
  npx playwright test
  $code = $LASTEXITCODE
} finally {
  foreach ($p in $procs) { if (-not $p.HasExited) { taskkill /PID $p.Id /T /F | Out-Null } }
  Pop-Location
}
exit $code
