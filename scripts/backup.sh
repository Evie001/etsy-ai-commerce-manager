#!/bin/sh
# Nightly database dump with 14 days of retention. A dump that cannot be listed is discarded.
set -eu
while true; do
  f="/backups/acm-$(date -u +%Y%m%dT%H%M%SZ).dump"
  if pg_dump -h db -U acm -d acm -Fc -f "$f.part" && pg_restore --list "$f.part" >/dev/null; then
    mv "$f.part" "$f"
    echo "backup ok $f"
    find /backups -name 'acm-*.dump' -mtime +14 -delete
  else
    rm -f "$f.part"
    echo "backup FAILED" >&2
  fi
  sleep 86400
done
