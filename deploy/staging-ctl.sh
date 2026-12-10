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
STAGING_ENV="/etc/risklocker/staging.env"
ISO_ENV="/etc/risklocker/db-isolation.env"
PG_CONTAINER="${SUPABASE_DB_CONTAINER:-supabase-db}"
PG_SUPERUSER="${SUPABASE_PG_SUPERUSER:-supabase_admin}"
STAGING_ECOSYSTEM="/run/rl-staging-ecosystem.config.json"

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
    docker exec "${PG_CONTAINER}" pg_dump -U "${PG_SUPERUSER}" --schema=public -Fc -Z 3 postgres > "${TMP_DIR}/motor.dump"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='rl_motor_staging' AND pid <> pg_backend_pid();" >/dev/null || true
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "DROP DATABASE IF EXISTS rl_motor_staging;"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE rl_motor_staging OWNER \"${STAGING_DB_USER}\";"
    docker exec -i "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d rl_motor_staging <<SQL
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA extensions;
GRANT USAGE ON SCHEMA extensions TO "${STAGING_DB_USER}";
ALTER DATABASE rl_motor_staging SET search_path TO "\$user", public, extensions;
DROP SCHEMA IF EXISTS public CASCADE;
SQL
    docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_SUPERUSER}" -d rl_motor_staging --no-owner --no-privileges < "${TMP_DIR}/motor.dump"

    echo "== Cloning live Non-Motor (rl_nonmotor) -> rl_nonmotor_staging..."
    docker exec "${PG_CONTAINER}" pg_dump -U "${PG_SUPERUSER}" --schema=public -Fc -Z 3 rl_nonmotor > "${TMP_DIR}/nonmotor.dump"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='rl_nonmotor_staging' AND pid <> pg_backend_pid();" >/dev/null || true
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "DROP DATABASE IF EXISTS rl_nonmotor_staging;"
    docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE rl_nonmotor_staging OWNER \"${STAGING_DB_USER}\";"
    docker exec -i "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d rl_nonmotor_staging -c "DROP SCHEMA IF EXISTS public CASCADE;"
    docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_SUPERUSER}" -d rl_nonmotor_staging --no-owner --no-privileges < "${TMP_DIR}/nonmotor.dump"

    echo "== Locking staging firewall & transferring object ownership to ${STAGING_DB_USER}..."
    NONMOTOR_USER_VAL="${NONMOTOR_DB_USER:-rl_nonmotor_app}"
    for sdb in rl_motor_staging rl_nonmotor_staging; do
      docker exec -i "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d "${sdb}" <<SQL
REVOKE ALL ON DATABASE "${sdb}" FROM PUBLIC, "${NONMOTOR_USER_VAL}";
GRANT CONNECT, TEMP, CREATE ON DATABASE "${sdb}" TO "${STAGING_DB_USER}";
ALTER SCHEMA public OWNER TO "${STAGING_DB_USER}";
GRANT ALL ON SCHEMA public TO "${STAGING_DB_USER}";
DO \$\$
DECLARE
  r RECORD;
BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO %I', r.tablename, '${STAGING_DB_USER}');
  END LOOP;
  FOR r IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER SEQUENCE public.%I OWNER TO %I', r.sequencename, '${STAGING_DB_USER}');
  END LOOP;
  FOR r IN SELECT viewname FROM pg_views WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER VIEW public.%I OWNER TO %I', r.viewname, '${STAGING_DB_USER}');
  END LOOP;
  FOR r IN SELECT matviewname FROM pg_matviews WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER MATERIALIZED VIEW public.%I OWNER TO %I', r.matviewname, '${STAGING_DB_USER}');
  END LOOP;
  FOR r IN
    SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public' AND p.prokind IN ('f', 'p')
  LOOP
    EXECUTE format('ALTER FUNCTION public.%I(%s) OWNER TO %I', r.proname, r.args, '${STAGING_DB_USER}');
  END LOOP;
END
\$\$;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO "${STAGING_DB_USER}";
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO "${STAGING_DB_USER}";
SQL
    done

    echo "== Verifying ${STAGING_DB_USER} read/schema access on staging DBs..."
    docker exec -e PGPASSWORD="${STAGING_DB_PASS}" "${PG_CONTAINER}" \
      psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "${STAGING_DB_USER}" -d rl_motor_staging \
      -tAc "SELECT 'STAGING_MOTOR_USERS=' || count(*) FROM public.users;"
    docker exec -e PGPASSWORD="${STAGING_DB_PASS}" "${PG_CONTAINER}" \
      psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "${STAGING_DB_USER}" -d rl_nonmotor_staging \
      -tAc "SELECT 'STAGING_NONMOTOR_STAGE=' || schema_stage FROM public.non_motor_portal_meta WHERE id = 1;"

    echo "== Writing neutered ${STAGING_ENV} (DISABLE_OUTBOUND_EMAILS=true)..."
    mkdir -p /etc/risklocker && chmod 700 /etc/risklocker
    python3 - "${PROD_ENV}" "${STAGING_ENV}" "${STAGING_DB_USER}" "${STAGING_DB_PASS}" <<'PY'
import sys
prod_lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
user, pw = sys.argv[3], sys.argv[4]
overrides = {
    "APP_ENV": "staging",
    "APP_STAGE_LABEL": "STAGING",
    "APP_ORIGIN": "http://127.0.0.1:3010",
    "TRUSTED_HOSTS": "127.0.0.1,localhost",
    "CORS_ORIGINS": "http://127.0.0.1:3010,http://localhost:3010",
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
    echo "== Staging DBs cloned and ${STAGING_ENV} written safely."
    ;;
  start)
    [ -f "${STAGING_ENV}" ] || { echo "Run 'deploy/staging-ctl.sh refresh' first." >&2; exit 1; }
    echo "== Starting isolated staging API (:8110) and Frontend (:3010)..."
    pm2 delete rl-staging-api rl-staging-frontend 2>/dev/null || true
    python3 - "${STAGING_ENV}" "${STAGING_ECOSYSTEM}" "${DEPLOY_DIR}" <<'PY'
import json
import os
import sys

env_file, out_file, deploy_dir = sys.argv[1], sys.argv[2], sys.argv[3]
parsed_env = {}
with open(env_file, encoding="utf-8") as fh:
    for line in fh:
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        key = k.strip()
        val = v.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        parsed_env[key] = val

api_env = {
    **parsed_env,
    "RISKLOCKER_SKIP_DOTENV": "1",
    "PYTHONPATH": f"{deploy_dir}/backend",
    "PYTHONDONTWRITEBYTECODE": "1",
}
fe_env = {
    "NODE_ENV": "production",
    "HOSTNAME": "127.0.0.1",
    "PORT": "3010",
    "BACKEND_API_ORIGIN": "http://127.0.0.1:8110",
    "SESSION_COOKIE_NAME": parsed_env.get("SESSION_COOKIE_NAME", "risklocker_session"),
}
payload = {
    "apps": [
        {
            "name": "rl-staging-api",
            "cwd": f"{deploy_dir}/backend",
            "script": f"{deploy_dir}/.venv/bin/python",
            "args": "-m uvicorn app.main:app --host 127.0.0.1 --port 8110",
            "interpreter": "none",
            "env": api_env,
            "max_memory_restart": "512M",
            "autorestart": True,
            "time": True,
        },
        {
            "name": "rl-staging-frontend",
            "cwd": f"{deploy_dir}/frontend/.next/standalone",
            "script": "server.js",
            "env": fe_env,
            "max_memory_restart": "400M",
            "autorestart": True,
            "time": True,
        },
    ]
}
with open(out_file, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2)
os.chmod(out_file, 0o600)
PY
    pm2 start "${STAGING_ECOSYSTEM}"
    echo "== Staging online at http://127.0.0.1:3010 (API :8110). Run 'stop' when done to free RAM."
    ;;
  stop)
    pm2 delete rl-staging-api rl-staging-frontend 2>/dev/null || true
    rm -f "${STAGING_ECOSYSTEM}"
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
