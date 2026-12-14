#!/usr/bin/env bash
# Nightly Postgres + uploads backup for OpenSlot.
#
# Run from the repo root on the production host. Add to cron:
#   0 3 * * * cd /opt/openslot && ./scripts/backup_db.sh >> /var/log/openslot-backup.log 2>&1
#
# Restore a dump with:
#   gunzip -c openslot-YYYYmmdd-HHMMSS.sql.gz | \
#     docker compose -f docker-compose.prod.yml exec -T db psql -U openslot openslot
set -euo pipefail

OUT_DIR="${OPENSLOT_BACKUP_DIR:-/var/backups/openslot}"
KEEP_DAYS="${OPENSLOT_BACKUP_KEEP_DAYS:-14}"
COMPOSE_FILE="${OPENSLOT_COMPOSE_FILE:-docker-compose.prod.yml}"
PG_USER="${POSTGRES_USER:-openslot}"
PG_DB="${POSTGRES_DB:-openslot}"
STAMP="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$OUT_DIR"

docker compose -f "$COMPOSE_FILE" exec -T db \
  pg_dump -U "$PG_USER" "$PG_DB" | gzip > "$OUT_DIR/openslot-$STAMP.sql.gz"
echo "Database backup: $OUT_DIR/openslot-$STAMP.sql.gz"

# Service photos live in a named volume, not in the database.
docker run --rm \
  -v openslot_uploads:/data:ro \
  -v "$OUT_DIR":/backup \
  alpine tar czf "/backup/openslot-uploads-$STAMP.tar.gz" -C /data .
echo "Uploads backup: $OUT_DIR/openslot-uploads-$STAMP.tar.gz"

find "$OUT_DIR" -name 'openslot-*.gz' -mtime "+$KEEP_DAYS" -delete
echo "Pruned backups older than $KEEP_DAYS days."
