# Starts an isolated PostgreSQL 18 cluster for development on 127.0.0.1:5433.
# It never touches an existing PostgreSQL service on the machine.
param([ValidateSet('start','stop','status')][string]$Action = 'start')
$ErrorActionPreference = 'Stop'
$bin  = if ($env:PG_BIN) { $env:PG_BIN } else { 'C:\Program Files\PostgreSQL\18\bin' }
$root = Join-Path $env:LOCALAPPDATA 'etsy-acm'
$data = Join-Path $root 'pgdata'
$log  = Join-Path $root 'postgres.log'
New-Item -ItemType Directory -Force $root | Out-Null
if ($Action -eq 'status') { & "$bin\pg_ctl.exe" -D $data status; exit $LASTEXITCODE }
if ($Action -eq 'stop')   { & "$bin\pg_ctl.exe" -D $data stop -m fast; exit $LASTEXITCODE }
if (-not (Test-Path (Join-Path $data 'PG_VERSION'))) {
  $pw = Join-Path $root 'pwfile.tmp'
  [IO.File]::WriteAllText($pw, 'acm_dev')
  & "$bin\initdb.exe" -D $data -U acm -A scram-sha-256 --pwfile=$pw -E UTF8 --locale=C | Out-Null
  Remove-Item $pw
  Add-Content -Encoding ascii (Join-Path $data 'postgresql.conf') "port = 5433`nlisten_addresses = '127.0.0.1'"
}
& "$bin\pg_ctl.exe" -D $data status | Out-Null
if ($LASTEXITCODE -ne 0) { Start-Process -WindowStyle Hidden "$bin\pg_ctl.exe" -ArgumentList "-D `"$data`" -l `"$log`" -w start" -Wait:$false }
for ($i = 0; $i -lt 40; $i++) { & "$bin\pg_isready.exe" -h 127.0.0.1 -p 5433 -q; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep -Milliseconds 500 }
$env:PGPASSWORD = 'acm_dev'
foreach ($db in 'acm', 'acm_test') {
  $exists = & "$bin\psql.exe" -h 127.0.0.1 -p 5433 -U acm -d postgres -tAc "select 1 from pg_database where datname='$db'"
  if ($exists -ne '1') { & "$bin\createdb.exe" -h 127.0.0.1 -p 5433 -U acm $db }
}
Write-Output 'PostgreSQL dev cluster ready on 127.0.0.1:5433 (databases: acm, acm_test)'
