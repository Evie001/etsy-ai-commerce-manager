# Runs the whole application natively on Windows, without Docker.
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1            development (hot reload)
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Production  optimised build
param([switch]$Production)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
# The virtual environment lives outside OneDrive so it is not synchronised.
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'etsy-acm\venv'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv is required: https://docs.astral.sh/uv/' }
if (-not (Test-Path (Join-Path $root '.env'))) {
  # Unique keys per installation: stored API credentials are encrypted with them.
  function New-Key { $b = New-Object byte[] 32; $r = [Security.Cryptography.RandomNumberGenerator]::Create(); $r.GetBytes($b); [Convert]::ToBase64String($b).Replace('+', '-').Replace('/', '_') }
  $text = [IO.File]::ReadAllText((Join-Path $root '.env.example'))
  $text = $text -replace '(?m)^ACM_SECRET_KEY=.*$', ('ACM_SECRET_KEY=' + (New-Key)) -replace '(?m)^ACM_ENCRYPTION_KEY=.*$', ('ACM_ENCRYPTION_KEY=' + (New-Key)) -replace '(?m)^POSTGRES_PASSWORD=.*$', ('POSTGRES_PASSWORD=' + (New-Key).Replace('=', ''))
  [IO.File]::WriteAllText((Join-Path $root '.env'), $text)
  Write-Output 'Created .env with new random keys. Back it up: losing it means re-entering every credential.'
}

& (Join-Path $PSScriptRoot 'dev-db.ps1') start
Push-Location (Join-Path $root 'backend')
uv sync --python 3.12 --quiet
uv run alembic upgrade head
$apiArgs = @('run', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--no-access-log')
if (-not $Production) { $apiArgs += @('--reload', '--reload-dir', 'app') }
$api = Start-Process uv -ArgumentList $apiArgs -PassThru -NoNewWindow
Pop-Location

Push-Location (Join-Path $root 'frontend')
try {
  if (-not (Test-Path node_modules)) { npm ci }
  Write-Output 'Open http://localhost:3000'
  if ($Production) { npm run build; npm run start -- -H 127.0.0.1 } else { npm run dev -- -H 127.0.0.1 }
} finally {
  Pop-Location
  if (-not $api.HasExited) { taskkill /PID $api.Id /T /F | Out-Null }
}
