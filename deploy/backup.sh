#!/bin/sh
# Runs in the backup container. `daily` loops; without it, one backup is made now. The last 14 days are kept.
set -u
umask 077
once() {
  f=/backups/attestra-$(date -u +%Y%m%d-%H%M%S).dump
  if pg_dump -Fc -f "$f.part" && mv "$f.part" "$f"; then
    echo "Saved $f"
    find /backups -name 'attestra-*.dump' -mtime +14 -delete
  else
    rm -f "$f.part"
    echo "BACKUP FAILED" >&2
    return 1
  fi
}
[ "${1:-}" = daily ] || { once; exit; }
while true; do
  if once; then sleep 86400; else sleep 300; fi
done
