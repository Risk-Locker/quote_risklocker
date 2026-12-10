#!/usr/bin/env bash
# Automated encrypted PostgreSQL + Supabase Storage backup to local ring buffer & Microsoft OneDrive (1 TB).
# Safe for 3.7 GB VPS: runs under nice/ionice + flock, keeps 48h local ring buffer, and
# syncs encrypted backups to rclone remote `rl_onedrive_crypt:` when connected.
set -euo pipefail

DEPLOY_DIR="${RL_DEPLOY_PATH:-/var/www/html/quote_risklocker}"
ENV_FILE="${DEPLOY_DIR}/.env"
PG_CONTAINER="${SUPABASE_DB_CONTAINER:-supabase-db}"
PG_SUPERUSER="${SUPABASE_PG_SUPERUSER:-supabase_admin}"
BACKUP_ROOT="/var/backups/risklocker"
DUMP_DIR="${BACKUP_ROOT}/dumps"
STATE_DIR="/var/lib/risklocker-backups"
STATUS_FILE="${STATE_DIR}/status.json"
LOCK_FILE="/run/risklocker-backup.lock"
STORAGE_VOLUME="/opt/supabase/docker/volumes/storage"
RCLONE_CRYPT_REMOTE="${RL_RCLONE_CRYPT_REMOTE:-rl_onedrive_crypt}"

WITH_STORAGE=0
FORCE_DAILY=0
for arg in "$@"; do
  case "$arg" in
    --with-storage) WITH_STORAGE=1 ;;
    --daily) FORCE_DAILY=1 ;;
  esac
done

mkdir -p "${DUMP_DIR}" "${STATE_DIR}"
chmod 700 "${BACKUP_ROOT}" "${STATE_DIR}"

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "Another backup run is already in progress."
  exit 0
fi

TS_UTC="$(date -u +%Y%m%dT%H%M%SZ)"
MYT_HOUR="$(TZ=Asia/Kuala_Lumpur date +%H)"
MYT_DAY="$(TZ=Asia/Kuala_Lumpur date +%d)"

MOTOR_DUMP="${DUMP_DIR}/rl_motor_${TS_UTC}.dump"
NONMOTOR_DUMP="${DUMP_DIR}/rl_nonmotor_${TS_UTC}.dump"
GLOBALS_DUMP="${DUMP_DIR}/globals_${TS_UTC}.sql.gz"

write_status() {
  local ok_flag="$1"
  local err_msg="${2:-}"
  python3 - "$STATUS_FILE" "$ok_flag" "$err_msg" "$MOTOR_DUMP" "$NONMOTOR_DUMP" "$RCLONE_CRYPT_REMOTE" <<'PY'
import json, os, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

status_path = Path(sys.argv[1])
ok_flag = sys.argv[2] == "1"
err_msg = sys.argv[3]
motor_dump = Path(sys.argv[4])
nonmotor_dump = Path(sys.argv[5])
crypt_remote = sys.argv[6]

existing = {}
if status_path.is_file():
    try:
        existing = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception:
        existing = {}

now_iso = datetime.now(timezone.utc).isoformat()
onedrive_connected = False
if shutil.which("rclone"):
    try:
        res = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=5, check=False)
        onedrive_connected = f"{crypt_remote}:" in (res.stdout or "")
    except Exception:
        onedrive_connected = False

dump_dir = motor_dump.parent
local_files = sorted(dump_dir.glob("*.dump"))
total_local_bytes = sum(p.stat().st_size for p in dump_dir.glob("*") if p.is_file())

payload = {
    "last_attempt_at": now_iso,
    "last_local_backup_at": now_iso if ok_flag else existing.get("last_local_backup_at"),
    "last_onedrive_sync_at": (now_iso if (ok_flag and onedrive_connected) else existing.get("last_onedrive_sync_at")),
    "last_storage_sync_at": existing.get("last_storage_sync_at"),
    "last_restore_verified_at": existing.get("last_restore_verified_at"),
    "last_restore_status": existing.get("last_restore_status"),
    "last_restore_motor_migrations": existing.get("last_restore_motor_migrations"),
    "last_restore_motor_users": existing.get("last_restore_motor_users"),
    "last_restore_nonmotor_migrations": existing.get("last_restore_nonmotor_migrations"),
    "onedrive_connected": onedrive_connected,
    "rclone_remote": crypt_remote,
    "local_dump_count": len(local_files),
    "local_backup_bytes": total_local_bytes,
    "motor_dump_bytes": motor_dump.stat().st_size if motor_dump.is_file() else existing.get("motor_dump_bytes", 0),
    "nonmotor_dump_bytes": nonmotor_dump.stat().st_size if nonmotor_dump.is_file() else existing.get("nonmotor_dump_bytes", 0),
    "last_status": "ok" if ok_flag else "error",
    "last_error": "" if ok_flag else err_msg[:400],
}
tmp = status_path.with_suffix(".tmp")
tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
os.replace(tmp, status_path)
PY
}

send_failure_alert() {
  local err_msg="$1"
  [ -f "${ENV_FILE}" ] || return 0
  python3 - "${ENV_FILE}" "$err_msg" <<'PY' || true
import json, os, sys, urllib.request
env = {}
for line in open(sys.argv[1], encoding="utf-8"):
    s = line.strip()
    if s and not s.startswith("#") and "=" in s:
        k, v = s.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
if env.get("DISABLE_OUTBOUND_EMAILS", "").lower() in {"1", "true", "yes"}:
    sys.exit(0)
key = env.get("RESEND_API_KEY", "")
to_addr = env.get("ALERT_EMAIL") or env.get("RESEND_FROM_EMAIL") or ""
if not key or "@" not in to_addr:
    sys.exit(0)
payload = {
    "from": env.get("RESEND_FROM_EMAIL", "RiskLocker Security <no-reply@quote.risklocker.com>"),
    "to": [to_addr],
    "subject": "[RiskLocker Alert] Automated Backup Error",
    "text": f"Automated RiskLocker backup encountered an error:\n\n{sys.argv[2]}\n",
}
req = urllib.request.Request(
    "https://api.resend.com/emails",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    method="POST",
)
urllib.request.urlopen(req, timeout=10).read()
PY
}

on_err() {
  local line_no="$1"
  local msg="Backup failed at line ${line_no}"
  write_status 0 "$msg" || true
  send_failure_alert "$msg" || true
}
trap 'on_err $LINENO' ERR

echo "== Dumping postgres (Motor + Shared Auth) -> ${MOTOR_DUMP}"
nice -n 19 ionice -c 3 docker exec "${PG_CONTAINER}" \
  pg_dump -U "${PG_SUPERUSER}" -Fc -Z 6 postgres > "${MOTOR_DUMP}"

echo "== Dumping rl_nonmotor -> ${NONMOTOR_DUMP}"
if docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='rl_nonmotor'" | grep -qx "1"; then
  nice -n 19 ionice -c 3 docker exec "${PG_CONTAINER}" \
    pg_dump -U "${PG_SUPERUSER}" -Fc -Z 6 rl_nonmotor > "${NONMOTOR_DUMP}"
fi

echo "== Dumping cluster roles/globals -> ${GLOBALS_DUMP}"
nice -n 19 ionice -c 3 docker exec "${PG_CONTAINER}" \
  pg_dumpall -U "${PG_SUPERUSER}" --globals-only | gzip -6 > "${GLOBALS_DUMP}"

# Local 48-hour ring buffer retention (always keep at least newest 2 dumps per prefix)
prune_local_prefix() {
  local pattern="$1"
  mapfile -t files < <(ls -1t "${DUMP_DIR}"/${pattern} 2>/dev/null || true)
  local count="${#files[@]}"
  if [ "$count" -gt 2 ]; then
    for ((i=2; i<count; i++)); do
      if [ "$(find "${files[$i]}" -mmin +2880 2>/dev/null | wc -l)" -gt 0 ]; then
        rm -f "${files[$i]}"
      fi
    done
  fi
}
prune_local_prefix "rl_motor_*.dump"
prune_local_prefix "rl_nonmotor_*.dump"
prune_local_prefix "globals_*.sql.gz"

# Optional encrypted OneDrive upload via rclone crypt
if command -v rclone >/dev/null 2>&1 && rclone listremotes 2>/dev/null | grep -qx "${RCLONE_CRYPT_REMOTE}:"; then
  echo "== Syncing encrypted dumps to ${RCLONE_CRYPT_REMOTE}:db/hourly/..."
  nice -n 19 ionice -c 3 rclone copy "${MOTOR_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/hourly/" --transfers 1 --quiet
  [ -f "${NONMOTOR_DUMP}" ] && nice -n 19 ionice -c 3 rclone copy "${NONMOTOR_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/hourly/" --transfers 1 --quiet
  nice -n 19 ionice -c 3 rclone copy "${GLOBALS_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/hourly/" --transfers 1 --quiet
  rclone delete "${RCLONE_CRYPT_REMOTE}:db/hourly/" --min-age 48h --quiet || true

  if [ "${FORCE_DAILY}" = "1" ] || [ "${MYT_HOUR}" = "02" ]; then
    echo "== Saving daily encrypted snapshot..."
    nice -n 19 ionice -c 3 rclone copy "${MOTOR_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/daily/" --transfers 1 --quiet
    [ -f "${NONMOTOR_DUMP}" ] && nice -n 19 ionice -c 3 rclone copy "${NONMOTOR_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/daily/" --transfers 1 --quiet
    rclone delete "${RCLONE_CRYPT_REMOTE}:db/daily/" --min-age 720h --quiet || true
    if [ "${MYT_DAY}" = "01" ]; then
      nice -n 19 ionice -c 3 rclone copy "${MOTOR_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/monthly/" --transfers 1 --quiet
      [ -f "${NONMOTOR_DUMP}" ] && nice -n 19 ionice -c 3 rclone copy "${NONMOTOR_DUMP}" "${RCLONE_CRYPT_REMOTE}:db/monthly/" --transfers 1 --quiet
      rclone delete "${RCLONE_CRYPT_REMOTE}:db/monthly/" --min-age 8760h --quiet || true
    fi
  fi

  if [ "${WITH_STORAGE}" = "1" ] && [ -d "${STORAGE_VOLUME}" ]; then
    echo "== Nightly encrypted Supabase Storage sync -> ${RCLONE_CRYPT_REMOTE}:storage/..."
    nice -n 19 ionice -c 3 rclone sync "${STORAGE_VOLUME}" "${RCLONE_CRYPT_REMOTE}:storage/" --transfers 2 --checkers 4 --quiet
    python3 - "$STATUS_FILE" <<'PY'
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path
p = Path(sys.argv[1])
data = json.loads(p.read_text()) if p.is_file() else {}
data["last_storage_sync_at"] = datetime.now(timezone.utc).isoformat()
tmp = p.with_suffix(".tmp")
tmp.write_text(json.dumps(data, indent=2))
os.replace(tmp, p)
PY
  fi
else
  echo "== OneDrive rclone crypt remote '${RCLONE_CRYPT_REMOTE}:' not linked yet; saved encrypted-ready local dump."
fi

write_status 1 ""
echo "== Backup complete. Status saved to ${STATUS_FILE}"
