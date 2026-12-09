#!/usr/bin/env bash
# Idempotent VPS provisioning for isolated Non-Motor & Staging PostgreSQL databases
# and private Supabase Storage buckets inside the single self-hosted Supabase stack.
#
# Never touches Motor data inside `postgres`. Generates credentials once into
# /etc/risklocker/db-isolation.env (chmod 600) and wires NON_MOTOR_DATABASE_URL
# into /var/www/html/quote_risklocker/.env if missing.
set -euo pipefail

DEPLOY_DIR="${RL_DEPLOY_PATH:-/var/www/html/quote_risklocker}"
ENV_FILE="${DEPLOY_DIR}/.env"
ISO_DIR="/etc/risklocker"
ISO_ENV="${ISO_DIR}/db-isolation.env"
PG_CONTAINER="${SUPABASE_DB_CONTAINER:-supabase-db}"
PG_SUPERUSER="${SUPABASE_PG_SUPERUSER:-supabase_admin}"

log() { printf '\n==> %s\n' "$*"; }

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo bash deploy/provision-nonmotor-and-staging-db.sh" >&2
  exit 1
fi

if ! docker ps --format '{{.Names}}' | grep -qx "${PG_CONTAINER}"; then
  echo "Docker container '${PG_CONTAINER}' is not running." >&2
  exit 1
fi

mkdir -p "${ISO_DIR}"
chmod 700 "${ISO_DIR}"

if [ ! -f "${ISO_ENV}" ]; then
  NONMOTOR_PW="$(openssl rand -hex 24)"
  STAGING_PW="$(openssl rand -hex 24)"
  cat > "${ISO_ENV}" <<EOF
NONMOTOR_DB_USER=rl_nonmotor_app
NONMOTOR_DB_PASS=${NONMOTOR_PW}
STAGING_DB_USER=rl_staging_app
STAGING_DB_PASS=${STAGING_PW}
EOF
  chmod 600 "${ISO_ENV}"
  log "Generated isolated role credentials in ${ISO_ENV}."
else
  log "Using existing isolated role credentials from ${ISO_ENV}."
fi

# shellcheck disable=SC1090
source "${ISO_ENV}"

psql_admin() {
  docker exec -i "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" "$@"
}

log "Ensuring isolated PostgreSQL roles exist..."
psql_admin -d postgres <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${NONMOTOR_DB_USER}') THEN
    EXECUTE format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', '${NONMOTOR_DB_USER}', '${NONMOTOR_DB_PASS}');
  ELSE
    EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', '${NONMOTOR_DB_USER}', '${NONMOTOR_DB_PASS}');
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${STAGING_DB_USER}') THEN
    EXECUTE format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', '${STAGING_DB_USER}', '${STAGING_DB_PASS}');
  ELSE
    EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', '${STAGING_DB_USER}', '${STAGING_DB_PASS}');
  END IF;
END
\$\$;
SQL

ensure_db() {
  local db_name="$1"
  local owner_role="$2"
  local exists
  exists="$(docker exec "${PG_CONTAINER}" psql -U "${PG_SUPERUSER}" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${db_name}'")"
  if [ "${exists}" != "1" ]; then
    log "Creating database ${db_name} owned by ${owner_role}..."
    docker exec "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d postgres -c "CREATE DATABASE \"${db_name}\" OWNER \"${owner_role}\";"
  else
    log "Database ${db_name} already exists; ensuring owner ${owner_role}..."
    docker exec "${PG_CONTAINER}" psql -v ON_ERROR_STOP=1 -U "${PG_SUPERUSER}" -d postgres -c "ALTER DATABASE \"${db_name}\" OWNER TO \"${owner_role}\";"
  fi
}

ensure_db "rl_nonmotor" "${NONMOTOR_DB_USER}"
ensure_db "rl_motor_staging" "${STAGING_DB_USER}"
ensure_db "rl_nonmotor_staging" "${STAGING_DB_USER}"

log "Applying strict cross-database connect isolation..."
psql_admin -d postgres <<SQL
REVOKE ALL ON DATABASE postgres FROM PUBLIC, ${NONMOTOR_DB_USER}, ${STAGING_DB_USER};
GRANT CONNECT, TEMP ON DATABASE postgres TO
  postgres,
  supabase_storage_admin,
  supabase_auth_admin,
  authenticator,
  supabase_etl_admin,
  supabase_functions_admin,
  supabase_read_only_user,
  supabase_replication_admin,
  dashboard_user;

REVOKE ALL ON DATABASE rl_nonmotor FROM PUBLIC, ${STAGING_DB_USER};
REVOKE ALL ON DATABASE rl_motor_staging FROM PUBLIC, ${NONMOTOR_DB_USER};
REVOKE ALL ON DATABASE rl_nonmotor_staging FROM PUBLIC, ${NONMOTOR_DB_USER};

GRANT CONNECT, TEMP, CREATE ON DATABASE rl_nonmotor TO ${NONMOTOR_DB_USER};
GRANT CONNECT, TEMP, CREATE ON DATABASE rl_motor_staging TO ${STAGING_DB_USER};
GRANT CONNECT, TEMP, CREATE ON DATABASE rl_nonmotor_staging TO ${STAGING_DB_USER};
SQL

for db in rl_nonmotor rl_motor_staging rl_nonmotor_staging; do
  target_role="${STAGING_DB_USER}"
  if [ "${db}" = "rl_nonmotor" ]; then
    target_role="${NONMOTOR_DB_USER}"
  fi
  psql_admin -d "${db}" <<SQL
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO ${target_role};
DO \$\$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON SCHEMA public FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL ON SCHEMA public FROM authenticated;
  END IF;
END
\$\$;
SQL
done

log "Verifying live database firewall (rl_nonmotor_app -> rl_nonmotor OK, postgres DENIED)..."
docker exec -e PGPASSWORD="${NONMOTOR_DB_PASS}" "${PG_CONTAINER}" \
  psql -h 127.0.0.1 -U "${NONMOTOR_DB_USER}" -d rl_nonmotor -tAc "SELECT 'NONMOTOR_DB_OK=' || current_database();"

if docker exec -e PGPASSWORD="${NONMOTOR_DB_PASS}" "${PG_CONTAINER}" \
  psql -h 127.0.0.1 -U "${NONMOTOR_DB_USER}" -d postgres -tAc "SELECT 1;" >/dev/null 2>&1; then
  echo "ERROR: Isolation check failed — rl_nonmotor_app could connect to postgres!" >&2
  exit 1
else
  log "Isolation verified: rl_nonmotor_app is blocked from connecting to postgres."
fi

if [ -f "${ENV_FILE}" ]; then
  SUPABASE_URL_VAL="$(python3 -c '
for line in open("'"${ENV_FILE}"'"):
    if line.startswith("SUPABASE_URL="):
        print(line.split("=",1)[1].strip().strip("\"\x27").rstrip("/").replace("host.docker.internal", "127.0.0.1"))
        break
')"
  SERVICE_KEY_VAL="$(python3 -c '
for line in open("'"${ENV_FILE}"'"):
    if line.startswith("SUPABASE_SERVICE_ROLE_KEY="):
        print(line.split("=",1)[1].strip().strip("\"\x27"))
        break
')"

  if [ -n "${SUPABASE_URL_VAL}" ] && [ -n "${SERVICE_KEY_VAL}" ]; then
    for bucket in risklocker-nonmotor-pdfs risklocker-staging-pdfs; do
      code="$(curl -s -o /dev/null -w '%{http_code}' -X POST "${SUPABASE_URL_VAL}/storage/v1/bucket" \
        -H "apikey: ${SERVICE_KEY_VAL}" \
        -H "Authorization: Bearer ${SERVICE_KEY_VAL}" \
        -H "Content-Type: application/json" \
        -d "{\"id\":\"${bucket}\",\"name\":\"${bucket}\",\"public\":false}")"
      log "Bucket ${bucket} create status: HTTP ${code} (200/201=created, 400/409=already exists)"
    done
  fi

  if ! grep -q '^NON_MOTOR_DATABASE_URL=' "${ENV_FILE}"; then
    cp "${ENV_FILE}" "${ENV_FILE}.bak.$(date +%Y%m%d%H%M%S)"
    {
      echo ""
      echo "# Isolated Non-Motor Database & Storage (added by provision-nonmotor-and-staging-db.sh)"
      echo "NON_MOTOR_DATABASE_URL=postgresql://${NONMOTOR_DB_USER}:${NONMOTOR_DB_PASS}@host.docker.internal:54322/rl_nonmotor"
      echo "SUPABASE_NON_MOTOR_BUCKET=risklocker-nonmotor-pdfs"
    } >> "${ENV_FILE}"
    log "Added NON_MOTOR_DATABASE_URL and SUPABASE_NON_MOTOR_BUCKET to ${ENV_FILE}."
  else
    log "NON_MOTOR_DATABASE_URL already set in ${ENV_FILE}; left untouched."
  fi
fi

log "Done. Provisioned rl_nonmotor, rl_motor_staging, rl_nonmotor_staging, and private storage buckets."
