# Native backup and restore.
#   scripts\backup.ps1                                  dump database and uploaded files to backups\
#   scripts\backup.ps1 -VerifyOnly backups\x.dump        restore into a scratch database, compare counts, drop it
#   scripts\backup.ps1 -Restore backups\x.dump           REPLACES the acm database (asks first)
param([string]$Restore = '', [string]$VerifyOnly = '', [string]$Database = 'acm')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$bin  = if ($env:PG_BIN) { $env:PG_BIN } else { 'C:\Program Files\PostgreSQL\18\bin' }
$env:PGPASSWORD = 'acm_dev'
$conn = @('-h', '127.0.0.1', '-p', '5433', '-U', 'acm')
function Run { param($Exe, [string[]]$A) & "$bin\$Exe.exe" @A; if ($LASTEXITCODE -ne 0) { throw "$Exe failed ($LASTEXITCODE)" } }

if ($VerifyOnly) {
  Run psql ($conn + @('-d', 'postgres', '-q', '-c', 'set client_min_messages=warning', '-c', 'drop database if exists acm_verify with (force)', '-c', 'create database acm_verify'))
  Run pg_restore ($conn + @('-d', 'acm_verify', '--no-owner', '--exit-on-error', $VerifyOnly))
  $n = & "$bin\psql.exe" @conn -d acm_verify -tAc "select (select count(*) from information_schema.tables where table_schema='public') || ' tables, ' || (select count(*) from audit_logs) || ' audit rows, schema ' || (select version_num from alembic_version)"
  Run psql ($conn + @('-d', 'postgres', '-q', '-c', 'drop database acm_verify with (force)'))
  Write-Output "Verified: $n"
  exit 0
}
if ($Restore) {
  if ((Read-Host "This replaces ALL data in '$Database'. Type RESTORE to continue") -ne 'RESTORE') { exit 1 }
  Run psql ($conn + @('-d', 'postgres', '-q', '-c', "drop database if exists $Database with (force)", '-c', "create database $Database"))
  Run pg_restore ($conn + @('-d', $Database, '--no-owner', '--exit-on-error', $Restore))
  Write-Output 'Restored. Unpack the matching -files.zip into backend\var\storage if files are missing.'
  exit 0
}
$dir = Join-Path $root 'backups'
New-Item -ItemType Directory -Force $dir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dump = Join-Path $dir "$Database-$stamp.dump"
Run pg_dump ($conn + @('-d', $Database, '-Fc', '-f', $dump))
$files = Join-Path $root 'backend\var\storage'
if (Test-Path $files) { Compress-Archive -Path $files -DestinationPath (Join-Path $dir "$Database-$stamp-files.zip") }
Write-Output "Backup written: $dump"
