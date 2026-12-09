"""Dev/Admin Read-Only System & UI Source Inspector for Copilot (strictly excludes secrets)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import User

_REPO_ROOT = Path(__file__).resolve().parents[3]

_ALLOWED_ROOT_DIRS = ("backend/app", "frontend/src", "migrations", "docs")
_ALLOWED_ROOT_FILES = {"requirements.txt", "frontend/package.json", "pyproject.toml"}
_BLOCKED_SEGMENTS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    ".qc-tmp",
    "__pycache__",
    ".next",
    "secrets",
}
_BLOCKED_FILE_RE = re.compile(
    r"(?:^\.env|secret|credential|private_key|\.(?:pem|key|p12|pfx|crt|der|sqlite|db)$)",
    re.IGNORECASE,
)


def _require_admin_or_dev(user: User) -> None:
    if (user.role or "").lower() not in {Role.DEV.value, Role.ADMIN.value}:
        raise AppError("System source inspection is restricted to Admin/Dev users.", 403)


def _normalize_rel(raw_path: str | None) -> str:
    cleaned = (raw_path or "").replace("\\", "/").strip().lstrip("/")
    if ".." in cleaned.split("/"):
        raise AppError("Path traversal is not allowed.", 403)
    return cleaned


def _is_blocked_path(rel_path: str) -> bool:
    parts = [p for p in rel_path.split("/") if p]
    for p in parts:
        if p in _BLOCKED_SEGMENTS:
            return True
        if p.lower().startswith(".env"):
            return True
    if parts and _BLOCKED_FILE_RE.search(parts[-1]):
        return True
    return False


def _is_allowed_rel(rel_path: str) -> bool:
    if not rel_path:
        return True
    if _is_blocked_path(rel_path):
        return False
    if rel_path in _ALLOWED_ROOT_FILES:
        return True
    return any(rel_path == root or rel_path.startswith(f"{root}/") for root in _ALLOWED_ROOT_DIRS)


def _resolve_safe_path(rel_path: str) -> Path:
    norm = _normalize_rel(rel_path)
    if not _is_allowed_rel(norm):
        raise AppError(
            f"Access denied for '{norm}'. Allowed roots: {list(_ALLOWED_ROOT_DIRS) + sorted(_ALLOWED_ROOT_FILES)}.",
            403,
        )
    target = (_REPO_ROOT / norm).resolve() if norm else _REPO_ROOT.resolve()
    if not target.is_relative_to(_REPO_ROOT.resolve()):
        raise AppError("Invalid path outside repository.", 403)
    return target


def inspect_system_source(
    user: User,
    *,
    action: str = "list",
    path: str | None = None,
    pattern: str | None = None,
    start_line: int = 1,
    end_line: int = 200,
) -> dict[str, Any]:
    """Read-only repository inspector for structural audits, UI/CSS sizing checks, and config review."""
    _require_admin_or_dev(user)
    act = (action or "list").strip().lower()

    if act == "list":
        rel = _normalize_rel(path)
        if not rel:
            return {
                "action": "list",
                "root": "",
                "entries": [
                    *[{"path": d, "type": "dir"} for d in _ALLOWED_ROOT_DIRS if (_REPO_ROOT / d).exists()],
                    *[{"path": f, "type": "file"} for f in sorted(_ALLOWED_ROOT_FILES) if (_REPO_ROOT / f).exists()],
                ],
            }
        target = _resolve_safe_path(rel)
        if not target.exists():
            raise AppError(f"Path not found: {rel}", 404)
        if target.is_file():
            return {"action": "list", "root": rel, "entries": [{"path": rel, "type": "file", "size": target.stat().st_size}]}

        entries: list[dict[str, Any]] = []
        for root_dir, dirnames, filenames in os.walk(target):
            dirnames[:] = sorted(d for d in dirnames if d not in _BLOCKED_SEGMENTS and not d.startswith("."))
            for d in dirnames:
                full = Path(root_dir) / d
                r_str = full.relative_to(_REPO_ROOT).as_posix()
                if not _is_blocked_path(r_str):
                    entries.append({"path": r_str, "type": "dir"})
                if len(entries) >= 250:
                    break
            for fn in sorted(filenames):
                full = Path(root_dir) / fn
                r_str = full.relative_to(_REPO_ROOT).as_posix()
                if not _is_blocked_path(r_str):
                    entries.append({"path": r_str, "type": "file", "size": full.stat().st_size})
                if len(entries) >= 250:
                    break
            if len(entries) >= 250:
                break
        return {"action": "list", "root": rel, "entries": entries, "truncated": len(entries) >= 250}

    if act == "read":
        rel = _normalize_rel(path)
        if not rel:
            raise AppError("File path is required for read action.", 422)
        target = _resolve_safe_path(rel)
        if not target.exists() or not target.is_file():
            raise AppError(f"File not found: {rel}", 404)
        s_line = max(1, int(start_line or 1))
        e_line = min(s_line + 249, max(s_line, int(end_line or (s_line + 199))))
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        sliced = lines[s_line - 1 : e_line]
        numbered = [f"{idx}: {txt}" for idx, txt in enumerate(sliced, start=s_line)]
        return {
            "action": "read",
            "path": rel,
            "start_line": s_line,
            "end_line": s_line + len(sliced) - 1,
            "total_lines": len(lines),
            "content": "\n".join(numbered)[:28_000],
        }

    if act == "search":
        pat = (pattern or "").strip()
        if not pat:
            raise AppError("Search pattern is required.", 422)
        rel = _normalize_rel(path) or "frontend/src"
        roots = [rel] if rel else list(_ALLOWED_ROOT_DIRS)
        try:
            rx = re.compile(pat, re.IGNORECASE)
        except re.error:
            rx = re.compile(re.escape(pat), re.IGNORECASE)

        matches: list[dict[str, Any]] = []
        for r in roots:
            target = _resolve_safe_path(r)
            if not target.exists():
                continue
            files_to_scan: list[Path] = []
            if target.is_file():
                files_to_scan.append(target)
            else:
                for root_dir, dirnames, filenames in os.walk(target):
                    dirnames[:] = sorted(d for d in dirnames if d not in _BLOCKED_SEGMENTS and not d.startswith("."))
                    for fn in sorted(filenames):
                        p = Path(root_dir) / fn
                        r_str = p.relative_to(_REPO_ROOT).as_posix()
                        if not _is_blocked_path(r_str) and p.suffix.lower() in {
                            ".py", ".ts", ".tsx", ".js", ".jsx", ".css", ".sql", ".md", ".json", ".txt", ".toml"
                        }:
                            files_to_scan.append(p)

            for fpath in files_to_scan:
                try:
                    if fpath.stat().st_size > 1_000_000:
                        continue
                    text = fpath.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue
                rel_f = fpath.relative_to(_REPO_ROOT).as_posix()
                for line_no, line in enumerate(text.splitlines(), start=1):
                    if rx.search(line):
                        matches.append({"path": rel_f, "line": line_no, "snippet": line.strip()[:220]})
                        if len(matches) >= 80:
                            return {"action": "search", "pattern": pat, "matches": matches, "truncated": True}
        return {"action": "search", "pattern": pat, "matches": matches, "truncated": False}

    raise AppError(f"Unsupported inspect_system_source action: {act}", 422)
