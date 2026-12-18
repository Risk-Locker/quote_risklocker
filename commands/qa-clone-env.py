"""Permanent isolated local PostgreSQL clone and read-through storage proxy manager.

Provides a clean, repeatable isolated environment mirroring the production database
without ever mutating the live database or live Supabase Storage.

Usage:
  python commands/qa-clone-env.py init --dump <path.dump> [--port 55432] [--db risklocker_qa] [--force]
  python commands/qa-clone-env.py init --refresh-from-prod [--port 55432] [--db risklocker_qa] [--force]
  python commands/qa-clone-env.py start [--port 55432]
  python commands/qa-clone-env.py stop
  python commands/qa-clone-env.py status [--port 55432] [--db risklocker_qa]
  python commands/qa-clone-env.py proxy [--port 54399]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import md5
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse
import uuid

import psycopg

try:
    from fastapi import Request, Response
except ImportError:  # pragma: no cover
    Request = Any  # type: ignore[misc,assignment]
    Response = Any  # type: ignore[misc,assignment]

ROOT = Path(__file__).resolve().parents[1]
CLONE_ROOT = ROOT / ".qc-tmp" / "qa-clone"
PGDATA = CLONE_ROOT / "pgdata"
PGLOG = CLONE_ROOT / "postgres.log"
STORAGE_LOCAL = CLONE_ROOT / "storage_local"
PROXY_LOG = CLONE_ROOT / "proxy_ops.jsonl"
ENV_FILE = ROOT / ".env"

DEFAULT_PORT = 55432
DEFAULT_DB = "risklocker_qa"
DEFAULT_PROXY_PORT = 54399

PG_BIN_CANDIDATES: tuple[Path, ...] = (
    Path(r"C:\Program Files\PostgreSQL\18\bin"),
    Path(r"C:\Program Files\PostgreSQL\17\bin"),
    Path(r"C:\Program Files\PostgreSQL\16\bin"),
)

CORE_VERIFY_TABLES = (
    "insurance_companies",
    "sessions",
    "uploaded_files",
    "quotation_drafts",
    "insurance_tenures",
    "tracked_vehicles",
    "customer_accounts",
)


def _pg_bin(name: str, pgdata: Path | None = None) -> str:
    exe = f"{name}.exe" if sys.platform == "win32" else name
    if pgdata is not None and (pgdata / "PG_VERSION").is_file():
        major = (pgdata / "PG_VERSION").read_text(encoding="utf-8").strip()
        if major:
            ver_bin = Path(rf"C:\Program Files\PostgreSQL\{major}\bin") / exe
            if ver_bin.is_file():
                return str(ver_bin)
    for bin_dir in PG_BIN_CANDIDATES:
        candidate = bin_dir / exe
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(exe) or shutil.which(name)
    if found:
        return found
    searched = ", ".join(str(p) for p in PG_BIN_CANDIDATES)
    raise FileNotFoundError(f"PostgreSQL binary '{exe}' not found in [{searched}] or PATH.")


def _load_env_map() -> dict[str, str]:
    out: dict[str, str] = {}
    if not ENV_FILE.is_file():
        return out
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


def _pg_is_running() -> bool:
    if not (PGDATA / "postmaster.pid").is_file():
        return False
    res = subprocess.run(
        [_pg_bin("pg_ctl", PGDATA), "-D", str(PGDATA), "status"],
        capture_output=True,
        text=True,
    )
    return res.returncode == 0


def _run_checked(args: list[str], label: str) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(args, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{label} failed (exit {res.returncode}):\n{res.stderr or res.stdout}")
    return res


def _stop_cluster() -> bool:
    if not PGDATA.exists():
        print("Local clone cluster does not exist; nothing to stop.")
        return False
    if not _pg_is_running():
        print("Local clone cluster is already stopped.")
        return False
    _run_checked(
        [_pg_bin("pg_ctl", PGDATA), "-D", str(PGDATA), "stop", "-m", "fast"],
        "pg_ctl stop",
    )
    print("Local clone cluster stopped cleanly.")
    return True


def _start_cluster(port: int) -> None:
    if not PGDATA.exists():
        raise RuntimeError(f"Cluster directory missing at {PGDATA}. Run 'init' first.")
    if _pg_is_running():
        print(f"Local clone cluster is already running (check port {port}).")
        return
    if _is_port_open("127.0.0.1", port):
        raise RuntimeError(f"Port 127.0.0.1:{port} is already in use by another process.")
    CLONE_ROOT.mkdir(parents=True, exist_ok=True)
    # Do not capture stdout/stderr pipes on pg_ctl start: on Windows, the detached postgres.exe
    # daemon inherits pipe handles and causes subprocess.run(capture_output=True) to hang for EOF.
    res = subprocess.run(
        [
            _pg_bin("pg_ctl", PGDATA),
            "-D",
            str(PGDATA),
            "-l",
            str(PGLOG),
            "-o",
            f"-p {port} -h 127.0.0.1",
            "-w",
            "start",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if res.returncode != 0 or not _is_port_open("127.0.0.1", port):
        log_tail = PGLOG.read_text(encoding="utf-8", errors="ignore")[-1500:] if PGLOG.is_file() else ""
        raise RuntimeError(f"pg_ctl start failed (exit {res.returncode}). Log:\n{log_tail}")
    print(f"Local clone cluster started on 127.0.0.1:{port}.")


def _query_counts(port: int, db_name: str) -> dict[str, int]:
    dsn = f"postgresql://postgres@127.0.0.1:{port}/{db_name}"
    counts: dict[str, int] = {}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for tbl in CORE_VERIFY_TABLES:
                cur.execute(f'SELECT COUNT(*) FROM public."{tbl}"')
                counts[tbl] = int(cur.fetchone()[0])
    return counts


def cmd_init(args: argparse.Namespace) -> int:
    port = int(args.port)
    db_name = str(args.db)
    if args.host != "127.0.0.1":
        raise RuntimeError("Safety guard: local clone host must be 127.0.0.1.")

    CLONE_ROOT.mkdir(parents=True, exist_ok=True)
    if PGDATA.exists():
        if not args.force:
            raise RuntimeError(f"{PGDATA} already exists. Pass --force to rebuild cleanly.")
        if _pg_is_running():
            _stop_cluster()
        shutil.rmtree(PGDATA)

    if _is_port_open("127.0.0.1", port):
        raise RuntimeError(f"Port 127.0.0.1:{port} is already occupied before init.")

    if args.refresh_from_prod:
        env_map = _load_env_map()
        prod_url = env_map.get("DATABASE_URL") or os.environ.get("DATABASE_URL") or ""
        if not prod_url:
            raise RuntimeError("DATABASE_URL not found in .env or environment for --refresh-from-prod.")
        parsed = urlparse(prod_url)
        if not parsed.hostname:
            raise RuntimeError("Invalid DATABASE_URL for --refresh-from-prod.")
        dump_path = CLONE_ROOT / "prod_latest.dump"
        print(f"Running read-only pg_dump from {parsed.hostname} -> {dump_path} ...")
        _run_checked(
            [
                _pg_bin("pg_dump"),
                "--format=custom",
                "--schema=public",
                "--no-owner",
                "--no-privileges",
                f"--file={dump_path}",
                prod_url,
            ],
            "pg_dump --refresh-from-prod",
        )
    else:
        if not args.dump:
            raise RuntimeError("Provide either --dump <path> or --refresh-from-prod.")
        dump_path = Path(args.dump).resolve()
        if not dump_path.is_file():
            raise FileNotFoundError(f"Dump file not found: {dump_path}")

    print(f"Initializing PostgreSQL cluster in {PGDATA} ...")
    _run_checked(
        [
            _pg_bin("initdb"),
            "-D",
            str(PGDATA),
            "-U",
            "postgres",
            "--auth=trust",
            "--encoding=UTF8",
            "--no-locale",
        ],
        "initdb",
    )

    _start_cluster(port)

    print(f"Creating database '{db_name}' and enabling extensions ...")
    _run_checked(
        [
            _pg_bin("psql"),
            "-h",
            "127.0.0.1",
            "-p",
            str(port),
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            f'CREATE DATABASE "{db_name}";',
        ],
        "psql CREATE DATABASE",
    )
    _run_checked(
        [
            _pg_bin("psql"),
            "-h",
            "127.0.0.1",
            "-p",
            str(port),
            "-U",
            "postgres",
            "-d",
            db_name,
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            'CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS "uuid-ossp";',
        ],
        "psql CREATE EXTENSION",
    )

    pg_restore_bin = _pg_bin("pg_restore")
    ver_res = subprocess.run([pg_restore_bin, "--version"], capture_output=True, text=True)
    print(f"Restoring {dump_path.name} into 127.0.0.1:{port}/{db_name} using {pg_restore_bin} ({(ver_res.stdout or '').strip()}) ...")
    restore_res = subprocess.run(
        [
            pg_restore_bin,
            "--host=127.0.0.1",
            f"--port={port}",
            "--username=postgres",
            f"--dbname={db_name}",
            "--no-owner",
            "--no-privileges",
            "--schema=public",
            str(dump_path),
        ],
        capture_output=True,
        text=True,
    )
    if restore_res.returncode != 0:
        err_text = restore_res.stderr or ""
        if "unsupported version" in err_text.lower():
            raise RuntimeError(f"pg_restore failed due to PostgreSQL version mismatch:\n{err_text.strip()}")
        err_lines = [ln for ln in err_text.splitlines() if ln.strip()]
        print(f"pg_restore exited {restore_res.returncode} ({len(err_lines)} diagnostic lines; verifying core tables)...")
        for ln in err_lines[:10]:
            print(f"  [pg_restore] {ln}")

    counts = _query_counts(port, db_name)
    print("Verified restored row counts:")
    for tbl, cnt in counts.items():
        print(f"  {tbl}: {cnt}")
    empty_core = [tbl for tbl, cnt in counts.items() if cnt <= 0]
    if empty_core:
        raise RuntimeError(f"Restore verification failed — empty core tables: {empty_core}")

    print(f"Clone ready: postgresql+psycopg://postgres@127.0.0.1:{port}/{db_name}")
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    _start_cluster(int(args.port))
    return 0


def cmd_stop(_args: argparse.Namespace) -> int:
    _stop_cluster()
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    port = int(args.port)
    db_name = str(args.db)
    running = _pg_is_running()
    port_open = _is_port_open("127.0.0.1", port)
    print(f"PGDATA: {PGDATA} (exists={PGDATA.exists()})")
    print(f"Cluster running: {running} | TCP 127.0.0.1:{port} open: {port_open}")
    if running and port_open:
        try:
            counts = _query_counts(port, db_name)
            for tbl, cnt in counts.items():
                print(f"  {tbl}: {cnt}")
        except Exception as exc:
            print(f"  Count query note: {exc}")
    return 0


def cmd_proxy(args: argparse.Namespace) -> int:
    from fastapi import FastAPI, HTTPException
    import httpx
    import uvicorn

    env_map = _load_env_map()
    upstream_url = (env_map.get("SUPABASE_URL") or os.environ.get("SUPABASE_URL") or "").rstrip("/")
    upstream_key = env_map.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    STORAGE_LOCAL.mkdir(parents=True, exist_ok=True)
    CLONE_ROOT.mkdir(parents=True, exist_ok=True)

    allowed_mimes = ["application/pdf", "image/png", "image/jpeg", "image/webp", "image/svg+xml"]
    proxy_app = FastAPI(title="RiskLocker Isolated Local Storage Proxy")
    client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))

    def _log_op(op: str, detail: dict[str, Any]) -> None:
        rec = {"ts": datetime.now(timezone.utc).isoformat(), "op": op, "upstream_mutated": False, **detail}
        with PROXY_LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")

    def _safe_local_path(bucket: str, key: str) -> Path:
        clean_parts = [p for p in key.replace("\\", "/").split("/") if p not in ("", ".", "..")]
        target = (STORAGE_LOCAL / bucket / Path(*clean_parts)).resolve()
        root = (STORAGE_LOCAL / bucket).resolve()
        target.relative_to(root)
        return target

    @proxy_app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "local_only_writes": True, "upstream_configured": bool(upstream_url)}

    @proxy_app.get("/storage/v1/bucket/{bucket}")
    async def get_bucket(bucket: str) -> dict[str, Any]:
        return {"id": bucket, "name": bucket, "public": False, "allowed_mime_types": allowed_mimes}

    @proxy_app.put("/storage/v1/bucket/{bucket}")
    @proxy_app.post("/storage/v1/bucket")
    async def mutate_bucket_noop(bucket: str = "risklocker-pdfs") -> dict[str, str]:
        _log_op("bucket_noop_local", {"bucket": bucket})
        return {"message": "ok"}

    @proxy_app.post("/storage/v1/object/{bucket}/{key:path}")
    @proxy_app.put("/storage/v1/object/{bucket}/{key:path}")
    async def upload_local_only(bucket: str, key: str, request: Request) -> Response:
        ct = (request.headers.get("content-type") or "").lower()
        if "multipart/form-data" in ct:
            form = await request.form()
            file_obj = form.get("file")
            if file_obj is None:
                raise HTTPException(status_code=400, detail="Missing multipart file")
            data = await file_obj.read()
        else:
            data = await request.body()
        dest = _safe_local_path(bucket, key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        etag = f'"{md5(data).hexdigest()}"'
        _log_op("write_local", {"bucket": bucket, "key": key, "bytes": len(data)})
        return Response(
            content=json.dumps({"Key": f"{bucket}/{key}"}),
            status_code=200,
            media_type="application/json",
            headers={"etag": etag},
        )

    @proxy_app.get("/storage/v1/object/{bucket}/{key:path}")
    async def get_read_through(bucket: str, key: str) -> Response:
        local_file = _safe_local_path(bucket, key)
        if local_file.is_file():
            return Response(content=local_file.read_bytes(), status_code=200)
        if not upstream_url or not upstream_key:
            raise HTTPException(status_code=404, detail="Not cached locally and upstream not configured.")
        url = f"{upstream_url}/storage/v1/object/{bucket}/{key}"
        resp = await client.get(url, headers={"apikey": upstream_key, "Authorization": f"Bearer {upstream_key}"})
        if resp.status_code == 200:
            local_file.parent.mkdir(parents=True, exist_ok=True)
            local_file.write_bytes(resp.content)
            _log_op("read_upstream_cached", {"bucket": bucket, "key": key, "bytes": len(resp.content)})
            return Response(
                content=resp.content,
                status_code=200,
                media_type=resp.headers.get("content-type", "application/octet-stream"),
            )
        return Response(content=resp.content, status_code=resp.status_code, media_type="application/json")

    @proxy_app.delete("/storage/v1/object/{bucket}")
    async def delete_local_only(bucket: str, request: Request) -> list[Any]:
        body = await request.json()
        prefixes = body.get("prefixes") or []
        removed: list[str] = []
        for p in prefixes:
            target = _safe_local_path(bucket, str(p))
            if target.is_file():
                target.unlink()
                removed.append(str(p))
        _log_op("delete_local", {"bucket": bucket, "prefixes": prefixes, "removed": removed})
        return []

    print(f"Starting read-through / write-local storage proxy on http://127.0.0.1:{args.port} ...")
    uvicorn.run(proxy_app, host="127.0.0.1", port=int(args.port), log_level="warning")
    return 0


def _build_isolated_env(
    db_port: int = DEFAULT_PORT,
    db_name: str = DEFAULT_DB,
    proxy_port: int = DEFAULT_PROXY_PORT,
    backend_port: int = 8010,
    frontend_port: int = 3010,
) -> dict[str, str]:
    """Construct a sealed localhost-only environment dict with RISKLOCKER_SKIP_DOTENV=1."""
    env = os.environ.copy()
    for k, v in _load_env_map().items():
        env.setdefault(k, v)
    # Also inherit Gemini/storage/hash secrets from .env if not already in process env
    env_file_map = _load_env_map()
    for secret_key in (
        "AUTH_HASH_SECRET",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_STORAGE_BUCKET",
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "GEMINI_MODEL",
    ):
        if secret_key in env_file_map and env_file_map[secret_key]:
            env[secret_key] = env_file_map[secret_key]

    local_db_url = f"postgresql://postgres@127.0.0.1:{int(db_port)}/{db_name}"
    local_proxy_url = f"http://127.0.0.1:{int(proxy_port)}"
    assert urlparse(local_db_url).hostname == "127.0.0.1"
    assert urlparse(local_proxy_url).hostname == "127.0.0.1"

    env["RISKLOCKER_SKIP_DOTENV"] = "1"
    env["APP_ENV"] = "local"
    env["DATABASE_URL"] = local_db_url
    env["AI_READONLY_DATABASE_URL"] = local_db_url
    env["SUPABASE_URL"] = local_proxy_url
    env["APP_ORIGIN"] = f"http://127.0.0.1:{int(frontend_port)}"
    env["TRUSTED_HOSTS"] = "127.0.0.1,localhost,testserver"
    env["CORS_ORIGINS"] = f"http://127.0.0.1:{int(frontend_port)},http://127.0.0.1:{int(backend_port)}"
    env["SESSION_COOKIE_SECURE"] = "false"
    return env


def cmd_ensure_qa_user(args: argparse.Namespace) -> int:
    backend_dir = str(ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from app.core.security import hash_password

    dsn = f"postgresql://postgres@127.0.0.1:{int(args.port)}/{args.db}"
    assert urlparse(dsn).hostname == "127.0.0.1"
    pw_hash = hash_password(args.password)
    email = args.email.strip().lower()

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM public.users WHERE lower(email) = %s", (email,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    """
                    UPDATE public.users
                    SET password_hash = %s, role = 'dev', status = 'active', updated_at = NOW()
                    WHERE id = %s
                    """,
                    (pw_hash, row[0]),
                )
                uid = str(row[0])
                action = "updated"
            else:
                uid = str(uuid.uuid4())
                cur.execute(
                    """
                    INSERT INTO public.users (id, name, email, password_hash, role, status, created_at, updated_at)
                    VALUES (%s, 'QA Audit Dev', %s, %s, 'dev', 'active', NOW(), NOW())
                    """,
                    (uid, email, pw_hash),
                )
                action = "created"
        conn.commit()
    print(f"QA dev user {action} on 127.0.0.1:{args.port}/{args.db}: {email} (id={uid})")
    return 0


def cmd_run_backend(args: argparse.Namespace) -> int:
    env = _build_isolated_env(
        db_port=int(args.db_port),
        db_name=str(args.db),
        proxy_port=int(args.proxy_port),
        backend_port=int(args.port),
        frontend_port=int(args.frontend_port),
    )
    print(f"Starting isolated RiskLocker backend on http://127.0.0.1:{args.port} (DB 127.0.0.1:{args.db_port}/{args.db}, Proxy 127.0.0.1:{args.proxy_port}) ...")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            str(ROOT / "backend"),
            "--host",
            "127.0.0.1",
            "--port",
            str(int(args.port)),
        ],
        env=env,
    )
    return int(proc.returncode)


def cmd_run_worker(args: argparse.Namespace) -> int:
    env = _build_isolated_env(
        db_port=int(args.db_port),
        db_name=str(args.db),
        proxy_port=int(args.proxy_port),
    )
    print(f"Starting isolated RiskLocker worker (DB 127.0.0.1:{args.db_port}/{args.db}, Proxy 127.0.0.1:{args.proxy_port}) ...")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "commands" / "run-worker.py")],
        env=env,
    )
    return int(proc.returncode)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="RiskLocker isolated local PostgreSQL clone & storage proxy manager.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize local Postgres clone from dump or live read-only pg_dump.")
    p_init.add_argument("--dump", help="Path to custom PostgreSQL .dump file.")
    p_init.add_argument("--refresh-from-prod", action="store_true", help="Run read-only pg_dump from .env DATABASE_URL first.")
    p_init.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_init.add_argument("--db", default=DEFAULT_DB)
    p_init.add_argument("--host", default="127.0.0.1")
    p_init.add_argument("--force", action="store_true", help="Rebuild existing clone directory.")
    p_init.set_defaults(func=cmd_init)

    p_start = sub.add_parser("start", help="Start existing local Postgres clone.")
    p_start.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_start.set_defaults(func=cmd_start)

    p_stop = sub.add_parser("stop", help="Stop local Postgres clone cleanly.")
    p_stop.set_defaults(func=cmd_stop)

    p_status = sub.add_parser("status", help="Inspect local Postgres clone status and row counts.")
    p_status.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_status.add_argument("--db", default=DEFAULT_DB)
    p_status.set_defaults(func=cmd_status)

    p_proxy = sub.add_parser("proxy", help="Run read-through / write-local Supabase Storage proxy.")
    p_proxy.add_argument("--port", type=int, default=DEFAULT_PROXY_PORT)
    p_proxy.set_defaults(func=cmd_proxy)

    p_user = sub.add_parser("ensure-qa-user", help="Upsert a super_admin QA user strictly inside local cloned DB.")
    p_user.add_argument("--email", required=True)
    p_user.add_argument("--password", required=True)
    p_user.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_user.add_argument("--db", default=DEFAULT_DB)
    p_user.set_defaults(func=cmd_ensure_qa_user)

    p_be = sub.add_parser("run-backend", help="Run FastAPI backend sealed to local clone DB & storage proxy.")
    p_be.add_argument("--port", type=int, default=8010)
    p_be.add_argument("--db-port", type=int, default=DEFAULT_PORT)
    p_be.add_argument("--db", default=DEFAULT_DB)
    p_be.add_argument("--proxy-port", type=int, default=DEFAULT_PROXY_PORT)
    p_be.add_argument("--frontend-port", type=int, default=3010)
    p_be.set_defaults(func=cmd_run_backend)

    p_wk = sub.add_parser("run-worker", help="Run job worker sealed to local clone DB & storage proxy.")
    p_wk.add_argument("--db-port", type=int, default=DEFAULT_PORT)
    p_wk.add_argument("--db", default=DEFAULT_DB)
    p_wk.add_argument("--proxy-port", type=int, default=DEFAULT_PROXY_PORT)
    p_wk.set_defaults(func=cmd_run_worker)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
