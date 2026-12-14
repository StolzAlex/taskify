#!/usr/bin/env bash
# =============================================================================
# backup.sh — Taskify database, uploads and application backup
#
# Creates a timestamped, compacted SQLite backup (also of a database server), a snapshot of the
# uploaded attachments (hard links: only new files take space) and an archive of what is needed to run the application (including .env), then prunes old files from the
# destination. The backup contains passwords and tokens: only its owner may read it.
#
# Usage:
#   ./backup.sh [OPTIONS]
#
# Options:
#   -d DIR     Destination directory for backup files  (default: ./backups)
#   -k DAYS    Number of days to keep backups          (default: 14)
#   -r D,W,M   Staggered rotation instead of -k: keep the newest backup of each of
#              the last D days, W weeks and M months, e.g. -r 7,4,6
#   -v         Verbose output
#   -h         Show this help
#
# Cron example (daily at 02:00, append to log):
#   0 2 * * * /opt/taskify/backup.sh -d /var/backups/taskify >> /var/log/taskify/backup.log 2>&1
# =============================================================================
set -euo pipefail
umask 077

# ---------------------------------------------------------------------------
# Defaults — edit here or override with flags
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TASKIFY_DIR="${TASKIFY_DIR:-$SCRIPT_DIR}"
DEST_DIR="${TASKIFY_DIR}/backups"
KEEP_DAYS=14
ROTATE=""
VERBOSE=0

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
usage() {
  sed -n '/^# Usage:/,/^# ====/p' "$0" | grep '^#' | sed 's/^# \?//'
  exit 0
}

while getopts ":d:k:r:vh" opt; do
  case $opt in
    d) DEST_DIR="$OPTARG" ;;
    k) KEEP_DAYS="$OPTARG" ;;
    r) ROTATE="$OPTARG"
       [[ "$ROTATE" =~ ^[1-9][0-9]*,[0-9]+,[0-9]+$ ]] || { echo "ERROR: -r expects D,W,M with D of at least 1." >&2; exit 1; } ;;
    v) VERBOSE=1 ;;
    h) usage ;;
    :) echo "ERROR: -$OPTARG requires an argument." >&2; exit 1 ;;
    \?) echo "ERROR: Unknown option -$OPTARG." >&2; exit 1 ;;
  esac
done

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
log()  { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }
info() { [[ $VERBOSE -eq 1 ]] && log "INFO  $*" || true; }
ok()   { log "OK    $*"; }
err()  { log "ERROR $*" >&2; }

ERRORS=0
fail() { err "$*"; ERRORS=$((ERRORS + 1)); }

# ---------------------------------------------------------------------------
# Locate source paths
# ---------------------------------------------------------------------------

# Database: dbtool.py reads the configuration (environment and .env) as the app does.
PYTHON="${PYTHON:-${TASKIFY_DIR}/.venv/bin/python}"
[[ -x "$PYTHON" ]] || PYTHON=python3
if ! DB_INFO="$("$PYTHON" "${TASKIFY_DIR}/dbtool.py" info)"; then
  echo "ERROR: could not read the database configuration (set PYTHON to Taskify's interpreter)." >&2
  exit 1
fi
IFS=$'\t' read -r DB_KIND DB_PATH <<< "${DB_INFO%%$'\n'*}"

# Uploads: prefer UPLOAD_FOLDER env var, fall back to default.
UPLOADS_PATH="${UPLOAD_FOLDER:-${TASKIFY_DIR}/uploads}"

# ---------------------------------------------------------------------------
# Preflight checks
# ---------------------------------------------------------------------------
if [[ "$DB_KIND" == sqlite ]]; then
  if ! command -v sqlite3 &>/dev/null; then
    err "sqlite3 is not installed. Install it (e.g. 'apt install sqlite3') and retry."
    exit 1
  fi
  [[ -f "$DB_PATH" ]] || fail "Database not found: $DB_PATH"
fi

# ---------------------------------------------------------------------------
# Create destination
# ---------------------------------------------------------------------------
mkdir -p "$DEST_DIR"
info "Destination: $DEST_DIR"

# ---------------------------------------------------------------------------
# Timestamp for this run
# ---------------------------------------------------------------------------
TS="$(date '+%Y-%m-%dT%H%M')"

# ---------------------------------------------------------------------------
# 1. Database backup (online — no downtime required)
# ---------------------------------------------------------------------------
DB_BACKUP="${DEST_DIR}/taskify-db-${TS}.sqlite3"
info "Backing up database $DB_PATH → $DB_BACKUP"
db_backup() {
  if [[ "$DB_KIND" == sqlite ]]; then
    sqlite3 "$DB_PATH" ".backup '${DB_BACKUP}'"
  else    # database server: Taskify's own tables, written into an SQLite file
    "$PYTHON" "${TASKIFY_DIR}/dbtool.py" export "$DB_BACKUP" > /dev/null
  fi
}
# Free pages are not worth keeping: rebuild the copy (never the live database) and check it
db_compact() {
  "$PYTHON" - "$DB_BACKUP" <<'PY'
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1], isolation_level=None)
connection.execute('VACUUM')
result = connection.execute('PRAGMA integrity_check').fetchone()[0]
connection.close()
sys.exit(0 if result == 'ok' else f'integrity check: {result}')
PY
}
if db_backup && db_compact; then
  DB_SIZE="$(du -sh "$DB_BACKUP" 2>/dev/null | cut -f1)"
  ok "Database backup complete (${DB_SIZE}): $(basename "$DB_BACKUP")"
else
  fail "database backup failed"
fi

# ---------------------------------------------------------------------------
# 2. Uploads backup (snapshot of hard links)
# ---------------------------------------------------------------------------
# A copy of a folder of uploads which takes next to no space: uploads are written
# once and never changed, so hard links are enough. Across file systems they are
# copied, and what an earlier copy ($3) already has is linked to that one.
snapshot() {
  local from="$1" to="$2" previous="${3:-}"
  rm -rf "$to" && mkdir -p "$to" || return 1
  if ! cp -al "$from/." "$to/" 2>/dev/null; then
    rm -rf "$to" && mkdir -p "$to" || return 1
    if command -v rsync &>/dev/null; then
      rsync -a ${previous:+--link-dest="$(cd "$previous" && pwd)"} "$from/" "$to/" || return 1
    else
      cp -a "$from/." "$to/" || return 1
    fi
  fi
  chmod 700 "$to" && touch "$to"   # private; its age is that of the backup
}
UPLOADS_BACKUP="${DEST_DIR}/taskify-uploads-${TS}"
if [[ -d "$UPLOADS_PATH" ]]; then
  info "Snapshot of uploads $UPLOADS_PATH → $UPLOADS_BACKUP"
  PREVIOUS="$(find "$DEST_DIR" -maxdepth 1 -type d -name 'taskify-uploads-*' ! -name "taskify-uploads-${TS}" | sort | tail -1)"
  if snapshot "$UPLOADS_PATH" "$UPLOADS_BACKUP" "$PREVIOUS"; then
    ok "Uploads snapshot complete ($(find "$UPLOADS_BACKUP" -type f | wc -l) files): $(basename "$UPLOADS_BACKUP")"
  else
    rm -rf "$UPLOADS_BACKUP"
    fail "snapshot of uploads failed"
  fi
else
  info "Uploads directory not found ($UPLOADS_PATH) — skipping uploads backup."
fi

# ---------------------------------------------------------------------------
# 3. Application backup: only what is needed to run it again
# ---------------------------------------------------------------------------
APP_BACKUP="${DEST_DIR}/taskify-app-${TS}.tar.gz"
APP_ROOT="$(cd "$TASKIFY_DIR" && pwd)"
APP_ITEMS=()
for item in "$APP_ROOT"/*.py "$APP_ROOT"/{.env,requirements.txt,backup.sh,restore.sh,templates,static,docs,translations}; do
  [[ -e "$item" ]] && APP_ITEMS+=("$(basename "$APP_ROOT")/$(basename "$item")")
done
info "Archiving application $APP_ROOT → $APP_BACKUP"
# Left out: source maps and translation sources, neither is needed to run
if tar -czf "$APP_BACKUP" --exclude=__pycache__ --exclude='*.map' --exclude='*.po' --exclude='*.pot' \
     -C "$(dirname "$APP_ROOT")" "${APP_ITEMS[@]}"; then
  APP_SIZE="$(du -sh "$APP_BACKUP" 2>/dev/null | cut -f1)"
  ok "Application archive complete (${APP_SIZE}): $(basename "$APP_BACKUP")"
else
  fail "tar failed for the application"
fi

# ---------------------------------------------------------------------------
# 4. Prune old backups
# ---------------------------------------------------------------------------
PRUNED=0
remove() {
  [[ -e "$1" ]] || return 0
  info "  Removing $(basename "$1")"
  rm -rf "$1"
  PRUNED=$((PRUNED + 1))
}
if [[ -n "$ROTATE" && $ERRORS -gt 0 ]]; then
  log "Skipping rotation: this run had errors, older backups are kept."
elif [[ -n "$ROTATE" ]]; then
  IFS=, read -r R_DAYS R_WEEKS R_MONTHS <<< "$ROTATE"
  info "Rotating $DEST_DIR: ${R_DAYS} daily, ${R_WEEKS} weekly, ${R_MONTHS} monthly"
  declare -A SEEN_DAY=() SEEN_WEEK=() SEEN_MONTH=()
  DAYS=0 WEEKS=0 MONTHS=0
  # Newest first: the first backup met in a period is the one that represents it
  while IFS= read -r f; do
    ts="${f##*/taskify-db-}"; ts="${ts%.sqlite3}"; day="${ts%T*}"
    week="$(date -d "$day" +%G-%V)"; month="${day:0:7}"; keep=0
    if [[ -z "${SEEN_DAY[$day]:-}" ]]; then
      SEEN_DAY[$day]=1; DAYS=$((DAYS + 1)); [[ $DAYS -gt $R_DAYS ]] || keep=1
    fi
    if [[ -z "${SEEN_WEEK[$week]:-}" ]]; then
      SEEN_WEEK[$week]=1; WEEKS=$((WEEKS + 1)); [[ $WEEKS -gt $R_WEEKS ]] || keep=1
    fi
    if [[ -z "${SEEN_MONTH[$month]:-}" ]]; then
      SEEN_MONTH[$month]=1; MONTHS=$((MONTHS + 1)); [[ $MONTHS -gt $R_MONTHS ]] || keep=1
    fi
    if [[ $keep -eq 0 ]]; then
      remove "$f"
      remove "${DEST_DIR}/taskify-uploads-${ts}"
      remove "${DEST_DIR}/taskify-uploads-${ts}.tar.gz"     # of earlier versions
      remove "${DEST_DIR}/taskify-app-${ts}.tar.gz"
    fi
  done < <(find "$DEST_DIR" -maxdepth 1 \
             -name 'taskify-db-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9][0-9][0-9].sqlite3' | sort -r)
else
  info "Pruning backups older than ${KEEP_DAYS} days from $DEST_DIR"
  while IFS= read -r -d '' f; do
    remove "$f"
  done < <(find "$DEST_DIR" -maxdepth 1 \
             \( -name 'taskify-db-*.sqlite3' -o -name 'taskify-uploads-*' -o -name 'taskify-app-*.tar.gz' \) \
             -mtime "+${KEEP_DAYS}" -print0)
fi
[[ $PRUNED -gt 0 ]] && ok "Pruned $PRUNED old backup file(s)." || info "Nothing to prune."

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
if [[ $ERRORS -eq 0 ]]; then
  log "Backup finished successfully."
  exit 0
else
  log "Backup finished with $ERRORS error(s). Check output above."
  exit 1
fi
