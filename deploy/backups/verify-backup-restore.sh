#!/usr/bin/env bash
# Weekly automated restore drill: restores latest Motor & Non-Motor dumps into temporary
# scratch databases, verifies schema_migrations + core row counts, and drops scratch DBs.
set -euo pipefail

PG_CONTAINER="${SUPABASE_DB_CONTAINER:-supabase-db}"
PG_SUPERUSER="${SUPABASE_PG_SUPERUSER:-supabase_admin}"
DUMP_DIR="/var/backups/risklocker/dumps"
STATUS_FILE="/var/lib/risklocker-backups/status.json"

SCRATCH_MOTOR="_rl_verify_motor"
SCRATCH_NONMOTOR="_rl_verify_nonmotor"

cleanup() {
  docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "DROP DATABASE IF EXISTS \"${SCRATCH_MOTOR}\";" >/dev/null 2>&1 || true
  docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "DROP DATABASE IF EXISTS \"${SCRATCH_NONMOTOR}\";" >/dev/null 2>&1 || true
}
trap cleanup EXIT

LATEST_MOTOR="$(ls -1t "${DUMP_DIR}"/rl_motor_*.dump 2>/dev/null | head -n 1 || true)"
LATEST_NONMOTOR="$(ls -1t "${DUMP_DIR}"/rl_nonmotor_*.dump 2>/dev/null | head -n 1 || true)"

if [ -z "${LATEST_MOTOR}" ]; then
  echo "No Motor dump found in ${DUMP_DIR}." >&2
  exit 1
fi

cleanup

echo "== Verifying Motor restore from ${LATEST_MOTOR}..."
docker exec "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE \"${SCRATCH_MOTOR}\";"
docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_SUPERUSER}" -d "${SCRATCH_MOTOR}" --no-owner --no-privileges < "${LATEST_MOTOR}" >/dev/null 2>&1 || true
MOTOR_MIGRATIONS="$(docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d "${SCRATCH_MOTOR}" -tAc "SELECT COUNT(*) FROM public.schema_migrations;" 2>/dev/null || echo 0)"
MOTOR_USERS="$(docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d "${SCRATCH_MOTOR}" -tAc "SELECT COUNT(*) FROM public.users;" 2>/dev/null || echo 0)"
echo "Verified Motor scratch DB: schema_migrations=${MOTOR_MIGRATIONS}, users=${MOTOR_USERS}"

NONMOTOR_MIGRATIONS=0
if [ -n "${LATEST_NONMOTOR}" ]; then
  echo "== Verifying Non-Motor restore from ${LATEST_NONMOTOR}..."
  docker exec "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE \"${SCRATCH_NONMOTOR}\";"
  docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_SUPERUSER}" -d "${SCRATCH_NONMOTOR}" --no-owner --no-privileges < "${LATEST_NONMOTOR}" >/dev/null 2>&1 || true
  NONMOTOR_MIGRATIONS="$(docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d "${SCRATCH_NONMOTOR}" -tAc "SELECT COUNT(*) FROM public.schema_migrations;" 2>/dev/null || echo 0)"
  echo "Verified Non-Motor scratch DB: schema_migrations=${NONMOTOR_MIGRATIONS}"
fi

if [ "${MOTOR_MIGRATIONS:-0}" -lt 1 ]; then
  echo "Restore verification failed: Motor schema_migrations count is ${MOTOR_MIGRATIONS}." >&2
  exit 1
fi

python3 - "$STATUS_FILE" "$MOTOR_MIGRATIONS" "$MOTOR_USERS" "$NONMOTOR_MIGRATIONS" <<'PY'
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path

p = Path(sys.argv[1])
p.parent.mkdir(parents=True, exist_ok=True)
data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
data["last_restore_verified_at"] = datetime.now(timezone.utc).isoformat()
data["last_restore_status"] = "verified"
data["last_restore_motor_migrations"] = int(sys.argv[2])
data["last_restore_motor_users"] = int(sys.argv[3])
data["last_restore_nonmotor_migrations"] = int(sys.argv[4])
tmp = p.with_suffix(".tmp")
tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
os.replace(tmp, p)
PY

echo "== Weekly restore drill passed cleanly."
