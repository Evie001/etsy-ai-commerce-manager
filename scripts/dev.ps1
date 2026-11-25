# Runs the whole application natively on Windows, without Docker.
#   Start.cmd (double-click)                                              everyday use
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1              development (hot reload)
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Production  optimised build
param([switch]$Production, [switch]$Open)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$url = 'http://localhost:3000'
function Say($t) { Write-Host "  $t" }

# Already running? Just show it.
try {
  if ((Invoke-WebRequest -UseBasicParsing "$url/api/health" -TimeoutSec 3).StatusCode -eq 200) {
    Say "The app is already running at $url"
    if ($Open) { Start-Process $url }
    exit 0
  }
} catch { }

# The virtual environment lives outside OneDrive so it is not synchronised.
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'etsy-acm\venv'
foreach ($t in @(@('uv', 'https://docs.astral.sh/uv/'), @('node', 'https://nodejs.org/'))) {
  if (-not (Get-Command $t[0] -ErrorAction SilentlyContinue)) { throw "$($t[0]) is not installed. Get it from $($t[1]) and start again." }
}
if (-not (Test-Path (Join-Path $root '.env'))) {
  # Unique keys per installation: stored API credentials are encrypted with them.
  function New-Key { $b = New-Object byte[] 32; $r = [Security.Cryptography.RandomNumberGenerator]::Create(); $r.GetBytes($b); [Convert]::ToBase64String($b).Replace('+', '-').Replace('/', '_') }
  $text = [IO.File]::ReadAllText((Join-Path $root '.env.example'))
  $text = $text -replace '(?m)^ACM_SECRET_KEY=.*$', ('ACM_SECRET_KEY=' + (New-Key)) -replace '(?m)^ACM_ENCRYPTION_KEY=.*$', ('ACM_ENCRYPTION_KEY=' + (New-Key)) -replace '(?m)^POSTGRES_PASSWORD=.*$', ('POSTGRES_PASSWORD=' + (New-Key).Replace('=', ''))
  [IO.File]::WriteAllText((Join-Path $root '.env'), $text)
  Say 'Created .env with new random keys. Keep a copy: it unlocks your saved credentials.'
}

Say 'Starting the database...'
& (Join-Path $PSScriptRoot 'dev-db.ps1') start | Out-Null
Push-Location (Join-Path $root 'backend')
uv sync --python 3.12 --quiet
uv run alembic upgrade head
Say 'Starting the app...'
$apiArgs = @('run', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--no-access-log')
if (-not $Production) { $apiArgs += @('--reload', '--reload-dir', 'app') }
$api = Start-Process uv -ArgumentList $apiArgs -PassThru -NoNewWindow
Pop-Location

Push-Location (Join-Path $root 'frontend')
$opener = $null
try {
  if (-not (Test-Path node_modules)) { Say 'Installing (first time only, a few minutes)...'; npm ci }
  if ($Open) {
    $opener = Start-Job -ArgumentList $url { param($u) for ($i = 0; $i -lt 240; $i++) { try { Invoke-WebRequest -UseBasicParsing "$u/api/health" -TimeoutSec 3 | Out-Null; Start-Process $u; break } catch { Start-Sleep 1 } } }
  }
  if ($Production) {
    $id = '.next\BUILD_ID'
    $newest = Get-ChildItem src, public, package.json, next.config.ts -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not (Test-Path $id) -or $newest.LastWriteTime -gt (Get-Item $id).LastWriteTime) { Say 'Preparing (about a minute after each update)...'; npm run build | Out-Null; if ($LASTEXITCODE -ne 0) { throw 'The build failed. Run npm run build in the frontend folder to see why.' } }
    Say "Ready at $url   (close this window to stop)"
    npm run start -- -H 127.0.0.1
  } else {
    Say "Open $url"
    npm run dev -- -H 127.0.0.1
  }
} finally {
  Pop-Location
  if ($opener) { Remove-Job $opener -Force }
  if (-not $api.HasExited) { taskkill /PID $api.Id /T /F | Out-Null }
}
