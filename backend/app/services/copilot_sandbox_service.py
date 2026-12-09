"""Isolated Python Code & Multi-Format Artifact Sandbox for AI Copilot."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models.tables import AuditEvent, CopilotArtifact, User, new_id
from app.services.copilot_excel_service import COPILOT_EXPORTS_DIR

_MAX_OUTPUT_FILES = 10
_MAX_OUTPUT_BYTES = 25 * 1024 * 1024  # 25 MB per artifact

_MIME_BY_EXT: dict[str, tuple[str, str]] = {
    ".xlsx": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".csv": ("csv", "text/csv; charset=utf-8"),
    ".docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".pptx": ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ".pdf": ("pdf", "application/pdf"),
    ".zip": ("zip", "application/zip"),
    ".json": ("json", "application/json; charset=utf-8"),
    ".png": ("png", "image/png"),
    ".svg": ("svg", "image/svg+xml"),
    ".html": ("html", "text/html; charset=utf-8"),
    ".htm": ("html", "text/html; charset=utf-8"),
    ".md": ("md", "text/markdown; charset=utf-8"),
    ".txt": ("txt", "text/plain; charset=utf-8"),
}

_SANDBOX_RUNNER_SCRIPT = r'''
import builtins
import json
import os
import sys
from pathlib import Path

SANDBOX_ROOT = Path(sys.argv[1]).resolve()
USER_CODE_PATH = Path(sys.argv[2]).resolve()
IN_DIR = (SANDBOX_ROOT / "in").resolve()
OUT_DIR = (SANDBOX_ROOT / "out").resolve()
TMP_DIR = (SANDBOX_ROOT / "tmp").resolve()

# Pre-import safe data/document/chart packages before locking down filesystem/import hooks
import csv
import math
import statistics
import datetime
import decimal
import re
import zipfile
import io
import collections
import itertools
import html
import openpyxl
import docx
import pptx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image
import fitz

_ALLOWED_READ_PREFIXES = [
    str(SANDBOX_ROOT).lower(),
    str(Path(sys.prefix).resolve()).lower(),
    str(Path(sys.base_prefix).resolve()).lower(),
]
if os.name == "nt":
    windir = os.environ.get("WINDIR") or r"C:\Windows"
    _ALLOWED_READ_PREFIXES.append(os.path.join(windir, "Fonts").lower())
else:
    _ALLOWED_READ_PREFIXES.extend(["/usr/share/fonts", "/usr/local/share/fonts", "/usr/lib", "/lib"])

_ALLOWED_WRITE_PREFIXES = [
    str(OUT_DIR).lower(),
    str(TMP_DIR).lower(),
]

_BLOCKED_EVENTS = {
    "subprocess.Popen",
    "os.system",
    "os.spawn",
    "os.exec",
    "os.fork",
    "os.forkpty",
    "socket.connect",
    "socket.bind",
    "socket.getaddrinfo",
    "winreg.OpenKey",
    "winreg.CreateKey",
    "winreg.SetValue",
    "ctypes.dlopen",
    "ctypes.dlsym",
}

def _is_under(path_str: str, prefixes: list[str]) -> bool:
    try:
        resolved = str(Path(path_str).resolve()).lower()
    except Exception:
        return False
    return any(resolved == p or resolved.startswith(p + os.sep) for p in prefixes)

def _audit_hook(event, args):
    if event in _BLOCKED_EVENTS:
        raise PermissionError(f"Sandbox blocked restricted operation: {event}")
    if event == "open" and args:
        raw_path = args[0]
        if isinstance(raw_path, (str, bytes, os.PathLike)):
            p_str = os.fspath(raw_path)
            if isinstance(p_str, bytes):
                p_str = p_str.decode("utf-8", errors="ignore")
            mode = str(args[1]) if len(args) > 1 and args[1] is not None else "r"
            is_write = any(m in mode for m in ("w", "a", "x", "+"))
            if is_write:
                if not _is_under(p_str, _ALLOWED_WRITE_PREFIXES):
                    raise PermissionError(f"Sandbox write denied outside out/: {p_str}")
            else:
                if not _is_under(p_str, _ALLOWED_READ_PREFIXES):
                    raise PermissionError(f"Sandbox read denied outside workspace/runtime: {p_str}")
    elif event in {"os.remove", "os.unlink", "os.rmdir", "os.rename", "os.replace", "os.mkdir", "shutil.rmtree"}:
        for a in args:
            if isinstance(a, (str, bytes, os.PathLike)):
                p_str = os.fspath(a)
                if isinstance(p_str, bytes):
                    p_str = p_str.decode("utf-8", errors="ignore")
                if not _is_under(p_str, _ALLOWED_WRITE_PREFIXES):
                    raise PermissionError(f"Sandbox mutation denied outside out/: {p_str}")

os.chdir(SANDBOX_ROOT)
code_text = USER_CODE_PATH.read_text(encoding="utf-8")
sys.addaudithook(_audit_hook)

ns = {
    "__name__": "__main__",
    "IN_DIR": IN_DIR,
    "OUT_DIR": OUT_DIR,
    "json": json,
    "csv": csv,
    "math": math,
    "statistics": statistics,
    "datetime": datetime,
    "Decimal": decimal.Decimal,
    "re": re,
    "zipfile": zipfile,
    "io": io,
    "Path": Path,
    "openpyxl": openpyxl,
    "docx": docx,
    "pptx": pptx,
    "plt": plt,
    "matplotlib": matplotlib,
    "Image": Image,
    "fitz": fitz,
}
exec(compile(code_text, "sandbox_script.py", "exec"), ns)
'''


def _safe_artifact_filename(raw_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (raw_name or "artifact.txt").strip()).strip("._")
    return (cleaned or "artifact.txt")[:140]


def _build_artifact_preview(kind: str, file_path: Path, artifact_id: str) -> tuple[dict[str, Any], int]:
    """Generate structured preview metadata and row count for any artifact format."""
    row_count = 0
    if kind == "xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(str(file_path), read_only=True, data_only=True)
        try:
            ws = wb.active
            all_rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
        if all_rows:
            cols = [str(c if c is not None else f"col_{idx + 1}") for idx, c in enumerate(all_rows[0])]
            data_rows = all_rows[1:]
            row_count = len(data_rows)
            preview_rows = [
                {cols[i]: (r[i] if i < len(r) else None) for i in range(len(cols))}
                for r in data_rows[:25]
            ]
            return {"columns": cols, "rows": preview_rows, "truncated": row_count > 25}, row_count
        return {"columns": [], "rows": []}, 0

    if kind == "csv":
        import csv

        with file_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = list(csv.reader(fh))
        if reader:
            cols = [str(c) for c in reader[0]]
            data_rows = reader[1:]
            row_count = len(data_rows)
            preview_rows = [
                {cols[i]: (r[i] if i < len(r) else "") for i in range(len(cols))}
                for r in data_rows[:25]
            ]
            return {"columns": cols, "rows": preview_rows, "truncated": row_count > 25}, row_count
        return {"columns": [], "rows": []}, 0

    if kind == "json":
        raw_txt = file_path.read_text(encoding="utf-8", errors="replace")
        try:
            parsed = json.loads(raw_txt)
            if isinstance(parsed, list):
                row_count = len(parsed)
            elif isinstance(parsed, dict) and isinstance(parsed.get("rows"), list):
                row_count = len(parsed["rows"])
        except Exception:
            pass
        return {"text_preview": raw_txt[:40_000], "truncated": len(raw_txt) > 40_000}, row_count

    if kind in {"txt", "md"}:
        raw_txt = file_path.read_text(encoding="utf-8", errors="replace")
        row_count = len(raw_txt.splitlines())
        return {"text_preview": raw_txt[:25_000], "truncated": len(raw_txt) > 25_000}, row_count

    if kind == "zip":
        entries: list[dict[str, Any]] = []
        with zipfile.ZipFile(str(file_path), "r") as zf:
            for info in zf.infolist()[:100]:
                entries.append({"name": info.filename, "size": info.file_size})
            row_count = len(zf.infolist())
        return {"entries": entries, "truncated": row_count > 100}, row_count

    if kind == "docx":
        import docx

        d = docx.Document(str(file_path))
        paras = [p.text.strip() for p in d.paragraphs if p.text and p.text.strip()][:40]
        row_count = len(d.paragraphs)
        return {"paragraphs": paras, "table_count": len(d.tables)}, row_count

    if kind == "pptx":
        import pptx

        prs = pptx.Presentation(str(file_path))
        slides: list[dict[str, Any]] = []
        for idx, slide in enumerate(prs.slides[:30], start=1):
            title = ""
            lines: list[str] = []
            for sh in slide.shapes:
                if getattr(sh, "has_text_frame", False):
                    txt = (sh.text_frame.text or "").strip()
                    if not txt:
                        continue
                    if not title:
                        title = txt.splitlines()[0][:120]
                    else:
                        lines.extend(l.strip() for l in txt.splitlines() if l.strip())
            slides.append({"index": idx, "title": title or f"Slide {idx}", "lines": lines[:8]})
        row_count = len(prs.slides)
        return {"slides": slides}, row_count

    if kind in {"png", "svg", "html", "pdf"}:
        return {"preview_url": f"/api/copilot/artifacts/{artifact_id}/preview"}, 0

    return {}, 0


def register_sandbox_artifacts(
    db: Session,
    *,
    user: User,
    thread_id: str,
    message_id: str | None,
    out_dir: Path,
) -> list[tuple[CopilotArtifact, dict[str, Any]]]:
    """Move files created in sandbox out/ into COPILOT_EXPORTS_DIR and create CopilotArtifact rows."""
    if not out_dir.exists():
        return []
    COPILOT_EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    registered: list[tuple[CopilotArtifact, dict[str, Any]]] = []

    files = sorted([p for p in out_dir.iterdir() if p.is_file()])[:_MAX_OUTPUT_FILES]
    for src in files:
        size_bytes = src.stat().st_size
        if size_bytes <= 0 or size_bytes > _MAX_OUTPUT_BYTES:
            continue
        ext = src.suffix.lower()
        kind, mime_type = _MIME_BY_EXT.get(ext, ("bin", "application/octet-stream"))
        artifact_id = new_id()
        safe_name = _safe_artifact_filename(src.name)
        dest_ext = ext if re.fullmatch(r"\.[a-z0-9]{1,8}", ext) else ".bin"
        dest_path = (COPILOT_EXPORTS_DIR / f"{artifact_id}{dest_ext}").resolve()
        if not dest_path.is_relative_to(COPILOT_EXPORTS_DIR):
            continue
        shutil.move(str(src), str(dest_path))

        try:
            preview_payload, row_count = _build_artifact_preview(kind, dest_path, artifact_id)
        except Exception:
            preview_payload, row_count = {}, 0

        art = CopilotArtifact(
            id=artifact_id,
            thread_id=thread_id,
            message_id=message_id,
            owner_id=str(user.id),
            kind=kind,
            filename=safe_name,
            mime_type=mime_type,
            row_count=row_count,
            size_bytes=size_bytes,
            storage_path=str(dest_path),
            preview_json=preview_payload,
            sql_fingerprint=None,
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        db.add(art)
        db.add(
            AuditEvent(
                actor_id=str(user.id),
                action="copilot.artifact_created",
                entity_type="copilot_artifacts",
                entity_id=artifact_id,
                details={"kind": kind, "filename": safe_name, "size_bytes": size_bytes, "row_count": row_count},
            )
        )
        db.flush()
        meta = {
            "artifact_id": artifact_id,
            "kind": kind,
            "filename": safe_name,
            "size_bytes": size_bytes,
            "row_count": row_count,
            "download_url": f"/api/copilot/artifacts/{artifact_id}/download",
            "preview_url": f"/api/copilot/artifacts/{artifact_id}/preview"
            if kind in {"png", "svg", "html", "pdf"}
            else None,
        }
        registered.append((art, meta))

    return registered


def run_sandbox_python(
    db: Session,
    *,
    user: User,
    thread_id: str,
    sandbox_dir: Path,
    code: str,
    timeout_seconds: int = 45,
) -> dict[str, Any]:
    """Execute AI-written Python in an isolated child process with no secrets and register out/ artifacts."""
    cleaned_code = (code or "").strip()
    if not cleaned_code:
        return {"status": "error", "error": "Python code cannot be empty."}
    if len(cleaned_code) > 60_000:
        return {"status": "error", "error": "Python code exceeds 60,000 character limit."}

    in_dir = (sandbox_dir / "in").resolve()
    out_dir = (sandbox_dir / "out").resolve()
    tmp_dir = (sandbox_dir / "tmp").resolve()
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    runner_path = sandbox_dir / "_runner.py"
    user_code_path = sandbox_dir / "_user_code.py"
    runner_path.write_text(_SANDBOX_RUNNER_SCRIPT, encoding="utf-8")
    user_code_path.write_text(cleaned_code, encoding="utf-8")

    safe_env: dict[str, str] = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "MPLBACKEND": "Agg",
        "MPLCONFIGDIR": str(tmp_dir),
        "TEMP": str(tmp_dir),
        "TMP": str(tmp_dir),
        "HOME": str(tmp_dir),
    }
    for key in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC"):
        val = os.environ.get(key)
        if val:
            safe_env[key] = val

    eff_timeout = max(5, min(int(timeout_seconds or 45), 90))
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(runner_path), str(sandbox_dir), str(user_code_path)],
            cwd=str(sandbox_dir),
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=eff_timeout,
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        stdout = (proc.stdout or "")[:12_000]
        stderr = (proc.stderr or "")[:8_000]
        registered = register_sandbox_artifacts(
            db, user=user, thread_id=thread_id, message_id=None, out_dir=out_dir
        )
        if registered:
            db.commit()

        return {
            "status": "ok" if proc.returncode == 0 else "error",
            "exit_code": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "stdout": stdout,
            "stderr": stderr,
            "input_files": sorted(p.name for p in in_dir.iterdir() if p.is_file()),
            "artifacts": [meta for _, meta in registered],
            "_artifact_objs": [art for art, _ in registered],
        }
    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "error": f"Sandbox execution timed out after {eff_timeout}s.",
            "input_files": sorted(p.name for p in in_dir.iterdir() if p.is_file()),
            "artifacts": [],
            "_artifact_objs": [],
        }
    finally:
        for p in (runner_path, user_code_path):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
