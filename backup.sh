#!/usr/bin/env bash
# =============================================================================
# backup.sh — Taskify database and uploads backup
#
# Creates a timestamped SQLite backup (also of a database server) and a compressed archive of uploaded
# attachments, then prunes files older than KEEP_DAYS from the destination.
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
if db_backup; then
  DB_SIZE="$(du -sh "$DB_BACKUP" 2>/dev/null | cut -f1)"
  ok "Database backup complete (${DB_SIZE}): $(basename "$DB_BACKUP")"
else
  fail "database backup failed"
fi

# ---------------------------------------------------------------------------
# 2. Uploads backup (compressed tar archive)
# ---------------------------------------------------------------------------
UPLOADS_BACKUP="${DEST_DIR}/taskify-uploads-${TS}.tar.gz"
if [[ -d "$UPLOADS_PATH" ]]; then
  info "Archiving uploads $UPLOADS_PATH → $UPLOADS_BACKUP"
  if tar -czf "$UPLOADS_BACKUP" -C "$(dirname "$UPLOADS_PATH")" "$(basename "$UPLOADS_PATH")" 2>/dev/null; then
    UP_SIZE="$(du -sh "$UPLOADS_BACKUP" 2>/dev/null | cut -f1)"
    ok "Uploads archive complete (${UP_SIZE}): $(basename "$UPLOADS_BACKUP")"
  else
    fail "tar failed for uploads"
  fi
else
  info "Uploads directory not found ($UPLOADS_PATH) — skipping uploads backup."
fi

# ---------------------------------------------------------------------------
# 3. Prune old backups
# ---------------------------------------------------------------------------
PRUNED=0
remove() {
  [[ -f "$1" ]] || return 0
  info "  Removing $(basename "$1")"
  rm -f "$1"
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
      remove "${DEST_DIR}/taskify-uploads-${ts}.tar.gz"
    fi
  done < <(find "$DEST_DIR" -maxdepth 1 \
             -name 'taskify-db-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9][0-9][0-9].sqlite3' | sort -r)
else
  info "Pruning backups older than ${KEEP_DAYS} days from $DEST_DIR"
  while IFS= read -r -d '' f; do
    remove "$f"
  done < <(find "$DEST_DIR" \
             \( -name 'taskify-db-*.sqlite3' -o -name 'taskify-uploads-*.tar.gz' \) \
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
