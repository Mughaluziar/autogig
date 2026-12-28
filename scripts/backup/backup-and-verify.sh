#!/usr/bin/env bash
# Back up a database and prove the archive restores, without writing to the source.
# The source is only read; the restore goes into a throwaway MongoDB container on this machine.
#   bash scripts/backup/backup-and-verify.sh          (asks for MONGODB_URI, hidden; needs Docker)
# Options: MONGODB_DB (autopilot), BACKUP_DIR, PYTHON (needs pymongo), RESTORE_PORT (27099).
set -euo pipefail
umask 077
here="$(cd "$(dirname "$0")" && pwd)"
if [ -z "${MONGODB_URI:-}" ]; then
  read -rsp "Paste MONGODB_URI (from Render → Environment), then press Enter: " MONGODB_URI; echo
fi
export MONGODB_URI
export MONGODB_DB="${MONGODB_DB:-autopilot}"
export BACKUP_DIR="${BACKUP_DIR:-$HOME/autogig-backups}"
export PYTHON="${PYTHON:-python3}"
"$PYTHON" -c 'import pymongo' 2>/dev/null || { echo "PYTHON must have pymongo installed (set PYTHON=...)." >&2; exit 2; }
tmp="${TMPDIR:-/tmp}"
tool() { echo "docker run --rm -i --network host --user $(id -u):$(id -g) -v $tmp:$tmp mongo:7 $1"; }
export MONGODUMP="${MONGODUMP:-$(tool mongodump)}"
export MONGORESTORE="${MONGORESTORE:-$(tool mongorestore)}"

port="${RESTORE_PORT:-27099}"
name="autogig-restore-check-$$"
local_uri="mongodb://127.0.0.1:$port"
archive="$(bash "$here/mongo-backup.sh" | tail -1)"
gzip -t "$archive"
echo "Backup: $archive ($(stat -c %s "$archive") bytes)"
sha256sum "$archive" > "$archive.sha256"

docker run -d --rm --name "$name" -p "127.0.0.1:$port:27017" mongo:7 >/dev/null
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
for _ in $(seq 1 60); do
  "$PYTHON" -c "from pymongo import MongoClient; MongoClient('$local_uri', serverSelectionTimeoutMS=1000).admin.command('ping')" 2>/dev/null && break
  sleep 1
done
target="${MONGODB_DB}_restore_check"
MONGODB_URI="$local_uri" bash "$here/mongo-restore.sh" "$archive" "$target"
if RESTORE_URI="$local_uri" "$PYTHON" "$here/verify_restore.py" "$MONGODB_DB" "$target"; then
  echo "USABLE BACKUP: $archive"
else
  echo "The archive restored, but differs from the live database (listed above). Writes made during the backup" >&2
  echo "can cause small differences; a missing collection or index means the backup is NOT usable." >&2
  exit 1
fi
