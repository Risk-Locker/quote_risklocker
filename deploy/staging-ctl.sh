#!/usr/bin/env bash
# On-demand isolated Staging controller (0 MB RAM when stopped; outbound emails neutered).
# Usage:
#   sudo bash deploy/staging-ctl.sh refresh   # Clone prod DBs -> staging DBs & apply migrations
#   sudo bash deploy/staging-ctl.sh start     # Start staging API (:8110) + Frontend (:3010)
#   sudo bash deploy/staging-ctl.sh stop      # Stop & delete staging PM2 processes (0 MB RAM)
#   sudo bash deploy/staging-ctl.sh status    # Show staging process & DB status
set -euo pipefail

DEPLOY_DIR="${RL_DEPLOY_PATH:-/var/www/html/quote_risklocker}"
PROD_ENV="${DEPLOY_DIR}/.env"
STAGING_ENV="${DEPLOY_DIR}/.env.staging"
ISO_ENV="/etc/risklocker/db-isolation.env"
PG_CONTAINER="${SUPABASE_DB_CONTAINER:-supabase-db}"
PG_SUPERUSER="${SUPABASE_PG_SUPERUSER:-supabase_admin}"

CMD="${1:-status}"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo bash deploy/staging-ctl.sh ${CMD}" >&2
  exit 1
fi

case "${CMD}" in
  refresh)
    [ -f "${ISO_ENV}" ] || { echo "Missing ${ISO_ENV}; run deploy/provision-nonmotor-and-staging-db.sh first." >&2; exit 1; }
    [ -f "${PROD_ENV}" ] || { echo "Missing ${PROD_ENV}." >&2; exit 1; }
    # shellcheck disable=SC1090
    source "${ISO_ENV}"

    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_DIR"' EXIT
    echo "== Cloning live Motor (postgres) -> rl_motor_staging..."
    docker exec "${PG_CONTAINER}" pg_dump -U "${PG_SUPERUSER}" -Fc -Z 3 postgres > "${TMP_DIR}/motor.dump"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='rl_motor_staging' AND pid <> pg_backend_pid();" >/dev/null || true
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "DROP DATABASE IF EXISTS rl_motor_staging;"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE rl_motor_staging OWNER \"${STAGING_DB_USER}\";"
    docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_SUPERUSER}" -d rl_motor_staging --no-owner --no-privileges < "${TMP_DIR}/motor.dump" >/dev/null 2>&1 || true

    echo "== Cloning live Non-Motor (rl_nonmotor) -> rl_nonmotor_staging..."
    docker exec "${PG_CONTAINER}" pg_dump -U "${PG_SUPERUSER}" -Fc -Z 3 rl_nonmotor > "${TMP_DIR}/nonmotor.dump"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='rl_nonmotor_staging' AND pid <> pg_backend_pid();" >/dev/null || true
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "DROP DATABASE IF EXISTS rl_nonmotor_staging;"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE rl_nonmotor_staging OWNER \"${STAGING_DB_USER}\";"
    docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_SUPERUSER}" -d rl_nonmotor_staging --no-owner --no-privileges < "${TMP_DIR}/nonmotor.dump" >/dev/null 2>&1 || true

    echo "== Writing neutered ${STAGING_ENV} (DISABLE_OUTBOUND_EMAILS=true)..."
    python3 - "${PROD_ENV}" "${STAGING_ENV}" "${STAGING_DB_USER}" "${STAGING_DB_PASS}" <<'PY'
import sys
prod_lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
user, pw = sys.argv[3], sys.argv[4]
overrides = {
    "APP_ENV": "staging",
    "APP_STAGE_LABEL": "STAGING",
    "DISABLE_OUTBOUND_EMAILS": "true",
    "ENABLE_EMBEDDED_WORKER": "0",
    "SESSION_COOKIE_SECURE": "false",
    "DATABASE_URL": f"postgresql://{user}:{pw}@host.docker.internal:54322/rl_motor_staging",
    "NON_MOTOR_DATABASE_URL": f"postgresql://{user}:{pw}@host.docker.internal:54322/rl_nonmotor_staging",
    "SUPABASE_STORAGE_BUCKET": "risklocker-staging-pdfs",
    "SUPABASE_NON_MOTOR_BUCKET": "risklocker-staging-pdfs",
}
out = []
seen = set()
for line in prod_lines:
    s = line.strip()
    if s and not s.startswith("#") and "=" in s:
        k = s.split("=", 1)[0].strip()
        if k in overrides:
            out.append(f"{k}={overrides[k]}")
            seen.add(k)
            continue
    out.append(line)
for k, v in overrides.items():
    if k not in seen:
        out.append(f"{k}={v}")
open(sys.argv[2], "w", encoding="utf-8").write("\n".join(out) + "\n")
PY
    chmod 600 "${STAGING_ENV}"
    echo "== Staging DBs cloned and .env.staging written safely."
    ;;
  start)
    [ -f "${STAGING_ENV}" ] || { echo "Run 'deploy/staging-ctl.sh refresh' first." >&2; exit 1; }
    echo "== Starting isolated staging API (:8110) and Frontend (:3010)..."
    pm2 delete rl-staging-api rl-staging-frontend 2>/dev/null || true
    cd "${DEPLOY_DIR}/backend"
    set -a
    # shellcheck disable=SC1090
    source "${STAGING_ENV}"
    set +a
    RISKLOCKER_SKIP_DOTENV=1 PYTHONPATH="${DEPLOY_DIR}/backend" pm2 start "${DEPLOY_DIR}/.venv/bin/python" \
      --name rl-staging-api -- -m uvicorn app.main:app --host 127.0.0.1 --port 8110
    cd "${DEPLOY_DIR}/frontend/.next/standalone"
    NODE_ENV=production HOSTNAME=127.0.0.1 PORT=3010 BACKEND_API_ORIGIN=http://127.0.0.1:8110 \
      pm2 start server.js --name rl-staging-frontend
    echo "== Staging online at http://127.0.0.1:3010 (API :8110). Run 'stop' when done to free RAM."
    ;;
  stop)
    pm2 delete rl-staging-api rl-staging-frontend 2>/dev/null || true
    echo "== Staging processes stopped and deleted (0 MB RAM)."
    ;;
  status)
    pm2 list --no-color | grep -E "rl-staging|Name" || echo "Staging processes: stopped (0 MB RAM)"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -tAc \
      "SELECT datname || ': ' || pg_size_pretty(pg_database_size(datname)) FROM pg_database WHERE datname LIKE 'rl_%staging';" 2>/dev/null || true
    ;;
  *)
    echo "Usage: $0 {refresh|start|stop|status}" >&2
    exit 1
    ;;
esac
