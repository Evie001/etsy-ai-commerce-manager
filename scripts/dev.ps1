# Runs the whole application natively on Windows, without Docker.
#   Start.cmd (double-click)                                              everyday use
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1              development (hot reload)
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Production  optimised build
param([switch]$Production, [switch]$Open)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$url = 'http://localhost:3000'
function Say($t) { Write-Host "  $t" }

function Stop-AppProcess([int]$processId) {
  if (-not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) { return }
  try {
    taskkill /PID $processId /T /F 2>$null | Out-Null
  } catch {
    # An earlier taskkill can also have stopped this process as a descendant.
    if (Get-Process -Id $processId -ErrorAction SilentlyContinue) { throw }
  }
}

# Already running? Show it, unless it is older than the code on disk (then it is restarted, so you never test old code).
function Stop-OldApp {
  # Only this application's own processes: the API (uvicorn app.main:app) and the web app (next start/dev) of this folder.
  Get-CimInstance Win32_Process | Where-Object {
    ($_.CommandLine -like '*uvicorn*app.main:app*--port 8000*') -or ($_.CommandLine -like "*$root*next*" -and $_.CommandLine -match ' (start|dev) ')
  } | ForEach-Object { Stop-AppProcess $_.ProcessId }
  Start-Sleep 2
  # Whatever still listens on the app's ports, if it is this app (checked by command line), is stopped too.
  foreach ($port in 3000, 8000) {
    foreach ($c in @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)) {
      $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"
      if ($p.CommandLine -like '*uvicorn*app.main:app*' -or $p.CommandLine -like '*next*') { Stop-AppProcess $p.ProcessId }
    }
  }
  Start-Sleep 1
  foreach ($port in 3000, 8000) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
      throw "Port $port is still in use by another program. Close the old app window (or restart Windows) and start again."
    }
  }
}
# Reuse a running app only when BOTH halves answer and both are newer than the code on disk.
# (A web server left running without its API used to block every restart: it kept port 3000 and served an old build.)
function Get-Newest($dirs) {
  (Get-ChildItem $dirs -Recurse -File -Include *.py, *.ts, *.tsx, *.css, *.svg, *.png | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime.ToUniversalTime()
}
$fresh = $false
try {
  $h = Invoke-RestMethod "$url/api/health" -TimeoutSec 3
  $apiStarted = if ($h.started_at) { ([datetime]$h.started_at).ToUniversalTime() } else { [datetime]::MinValue }
  $web = Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction Stop | Select-Object -First 1
  $webStarted = (Get-Process -Id $web.OwningProcess).StartTime.ToUniversalTime()
  $fresh = ((Get-Newest @((Join-Path $root 'backend\app'), (Join-Path $root 'backend\alembic'))) -le $apiStarted) -and
           ((Get-Newest @((Join-Path $root 'frontend\src'), (Join-Path $root 'frontend\public'))) -le $webStarted)
} catch { $fresh = $false }
if ($fresh) {
  Say "The app is already running at $url"
  if ($Open) { Start-Process $url }
  exit 0
}
if ((Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction SilentlyContinue) -or (Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue)) {
  Say 'An older or half-running copy of the app was found. Restarting it with the current code...'
  Stop-OldApp  # stops only this app's own processes; refuses to touch anything else on those ports
}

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

# Local AI (free). Started if installed and not already running; the app works without it, using built-in rules.
if (Get-Command ollama -ErrorAction SilentlyContinue) {
  try { Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null }
  catch { Say 'Starting local AI (Ollama)...'; Start-Process ollama -ArgumentList 'serve' -WindowStyle Hidden }
} else { Say 'Ollama is not installed: the app uses its built-in rules. Free download: https://ollama.com/download' }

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
  if (-not $api.HasExited) { Stop-AppProcess $api.Id }
}
