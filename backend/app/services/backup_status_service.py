"""Read-only backup telemetry & safe manual backup trigger service."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from app.core.config import Settings

_RUN_LOCK = Lock()
_DEFAULT_STATUS_FILE = "/var/lib/risklocker-backups/status.json"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _backup_script_path() -> Path:
    return _repo_root() / "deploy" / "backups" / "backup-to-onedrive.sh"


def _staging_script_path() -> Path:
    return _repo_root() / "deploy" / "staging-ctl.sh"


def _age_hours(iso_ts: str | None) -> float | None:
    if not iso_ts:
        return None
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return round(max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0), 2)
    except Exception:
        return None


def _detect_rclone_onedrive(remote_name: str = "rl_onedrive_crypt") -> bool:
    if not shutil.which("rclone"):
        return False
    try:
        res = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=4, check=False)
        return f"{remote_name}:" in (res.stdout or "")
    except Exception:
        return False


def _detect_staging_status() -> dict[str, Any]:
    provisioned = Path("/etc/risklocker/staging.env").is_file() or (_repo_root() / ".env.staging").is_file()
    running = False
    if shutil.which("pm2"):
        try:
            res = subprocess.run(["pm2", "jlist"], capture_output=True, text=True, timeout=4, check=False)
            if res.returncode == 0 and res.stdout.strip():
                apps = json.loads(res.stdout)
                running = any(
                    isinstance(a, dict)
                    and a.get("name") in {"rl-staging-api", "rl-staging-frontend"}
                    and (a.get("pm2_env") or {}).get("status") == "online"
                    for a in apps
                )
        except Exception:
            running = False
    return {
        "provisioned": provisioned,
        "running": running,
        "script_available": _staging_script_path().is_file(),
    }


def get_backup_and_staging_status(settings: Settings) -> dict[str, Any]:
    status_path = Path(getattr(settings, "backup_status_file", _DEFAULT_STATUS_FILE) or _DEFAULT_STATUS_FILE)
    raw: dict[str, Any] = {}
    if status_path.is_file():
        try:
            raw = json.loads(status_path.read_text(encoding="utf-8"))
        except Exception:
            raw = {}

    remote_name = str(raw.get("rclone_remote") or "rl_onedrive_crypt")
    onedrive_connected = bool(raw.get("onedrive_connected")) or _detect_rclone_onedrive(remote_name)
    last_local = raw.get("last_local_backup_at")
    local_age_h = _age_hours(last_local)
    last_onedrive = raw.get("last_onedrive_sync_at")
    last_restore = raw.get("last_restore_verified_at")

    if not status_path.is_file():
        health = "uninitialized"
        summary = "Backup status heartbeat not found yet on this host."
    elif raw.get("last_status") == "error":
        health = "error"
        summary = raw.get("last_error") or "Last automated backup reported an error."
    elif local_age_h is not None and local_age_h > 8.0:
        health = "stale"
        summary = f"Last local backup was {local_age_h:.1f}h ago (>8h threshold)."
    else:
        health = "ready" if onedrive_connected else "local_only"
        summary = (
            "Encrypted local + OneDrive backups active."
            if onedrive_connected
            else "Local encrypted DB ring buffer active; OneDrive 1 TB link pending."
        )

    return {
        "health": health,
        "summary": summary,
        "status_file_present": status_path.is_file(),
        "backup_script_available": _backup_script_path().is_file() and os.name != "nt",
        "onedrive_connected": onedrive_connected,
        "rclone_remote": remote_name,
        "last_attempt_at": raw.get("last_attempt_at"),
        "last_local_backup_at": last_local,
        "local_backup_age_hours": local_age_h,
        "last_onedrive_sync_at": last_onedrive,
        "last_storage_sync_at": raw.get("last_storage_sync_at"),
        "last_restore_verified_at": last_restore,
        "last_restore_status": raw.get("last_restore_status"),
        "last_restore_motor_migrations": raw.get("last_restore_motor_migrations"),
        "last_restore_nonmotor_migrations": raw.get("last_restore_nonmotor_migrations"),
        "local_dump_count": int(raw.get("local_dump_count") or 0),
        "local_backup_bytes": int(raw.get("local_backup_bytes") or 0),
        "motor_dump_bytes": int(raw.get("motor_dump_bytes") or 0),
        "nonmotor_dump_bytes": int(raw.get("nonmotor_dump_bytes") or 0),
        "last_error": raw.get("last_error") or "",
        "staging": _detect_staging_status(),
        "app_stage_label": getattr(settings, "app_stage_label", "") or "",
        "outbound_emails_disabled": bool(getattr(settings, "disable_outbound_emails", False)),
    }


def trigger_manual_backup(settings: Settings) -> tuple[bool, str, dict[str, Any]]:
    script = _backup_script_path()
    if os.name == "nt":
        return False, "Manual VPS backup trigger runs only on the Linux VPS host.", get_backup_and_staging_status(settings)
    if not script.is_file():
        return False, "Backup script not found on host.", get_backup_and_staging_status(settings)
    if not _RUN_LOCK.acquire(blocking=False):
        return False, "A backup job is already running.", get_backup_and_staging_status(settings)
    try:
        res = subprocess.run(
            ["bash", str(script)],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        status_payload = get_backup_and_staging_status(settings)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "Backup command exited with an error.").strip()[:400]
            return False, err, status_payload
        return True, "Backup completed cleanly.", status_payload
    except subprocess.TimeoutExpired:
        return False, "Backup timed out after 180 seconds.", get_backup_and_staging_status(settings)
    finally:
        _RUN_LOCK.release()
