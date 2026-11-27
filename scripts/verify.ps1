# Runs the automated checks and records their results in verification\ as JUnit files.
# The Launch Readiness Center reads these files: a check that was not run shows "Not tested", never "Passed".
# Costs nothing: real PostgreSQL test databases, mocked external services, no real account is touched.
param([switch]$SkipBrowser)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root 'verification'
New-Item -ItemType Directory -Force $out | Out-Null
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'etsy-acm\venv'
& (Join-Path $PSScriptRoot 'dev-db.ps1') start
Push-Location (Join-Path $root 'backend')
try {
  $junit = Join-Path $out 'backend.xml'
  uv run pytest -q -p no:cacheprovider "--junitxml=$junit"
  $backend = $LASTEXITCODE
} finally { Pop-Location }
$browser = 0
if (-not $SkipBrowser) {
  $env:E2E_JUNIT = Join-Path $out 'browser.xml'
  & (Join-Path $PSScriptRoot 'e2e.ps1')
  $browser = $LASTEXITCODE
}
"Backend exit code: $backend; browser exit code: $browser; results in $out"
exit [Math]::Max($backend, $browser)
