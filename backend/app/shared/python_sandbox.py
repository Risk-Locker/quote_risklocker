"""Isolated Python subprocess sandbox with strict audit-hook read/write confinement."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import time

MAX_SCRIPT_CHARS = 60_000
MAX_OUTPUT_FILES = 10
MAX_OUTPUT_BYTES = 25 * 1024 * 1024

SANDBOX_RUNNER_SCRIPT = r'''
import json, os, sys
from pathlib import Path
import csv, math, statistics, datetime, decimal, re, zipfile, io, collections, itertools, html
import openpyxl, docx, pptx, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image
import fitz

SANDBOX_ROOT = Path(sys.argv[1]).resolve()
USER_CODE_PATH = Path(sys.argv[2]).resolve()
IN_DIR = (SANDBOX_ROOT / "in").resolve()
OUT_DIR = (SANDBOX_ROOT / "out").resolve()
TMP_DIR = (SANDBOX_ROOT / "tmp").resolve()

_ALLOWED_READ = [str(SANDBOX_ROOT).lower(), str(Path(sys.prefix).resolve()).lower(), str(Path(sys.base_prefix).resolve()).lower()]
if os.name == "nt":
    _ALLOWED_READ.append(os.path.join(os.environ.get("WINDIR") or r"C:\Windows", "Fonts").lower())
else:
    _ALLOWED_READ.extend(["/usr/share/fonts", "/usr/local/share/fonts", "/usr/lib", "/lib"])
_ALLOWED_WRITE = [str(OUT_DIR).lower(), str(TMP_DIR).lower()]
_BLOCKED = {"subprocess.Popen", "os.system", "os.spawn", "os.exec", "os.fork", "os.forkpty", "socket.connect", "socket.bind", "socket.getaddrinfo", "winreg.OpenKey", "winreg.CreateKey", "winreg.SetValue", "ctypes.dlopen", "ctypes.dlsym"}

def _under(path_str: str, prefixes: list[str]) -> bool:
    try:
        res = str(Path(path_str).resolve()).lower()
    except Exception:
        return False
    return any(res == p or res.startswith(p + os.sep) for p in prefixes)

def _audit_hook(event, args):
    if event in _BLOCKED:
        raise PermissionError(f"Sandbox blocked restricted operation: {event}")
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        p_str = os.fspath(args[0])
        if isinstance(p_str, bytes):
            p_str = p_str.decode("utf-8", errors="ignore")
        mode = str(args[1]) if len(args) > 1 and args[1] is not None else "r"
        if any(m in mode for m in ("w", "a", "x", "+")):
            if not _under(p_str, _ALLOWED_WRITE):
                raise PermissionError(f"Sandbox write denied outside out/: {p_str}")
        elif not _under(p_str, _ALLOWED_READ):
            raise PermissionError(f"Sandbox read denied outside workspace/runtime: {p_str}")
    elif event in {"os.remove", "os.unlink", "os.rmdir", "os.rename", "os.replace", "os.mkdir", "shutil.rmtree"}:
        for a in args:
            if isinstance(a, (str, bytes, os.PathLike)):
                p_str = os.fspath(a)
                p_str = p_str.decode("utf-8", errors="ignore") if isinstance(p_str, bytes) else p_str
                if not _under(p_str, _ALLOWED_WRITE):
                    raise PermissionError(f"Sandbox mutation denied outside out/: {p_str}")

os.chdir(SANDBOX_ROOT)
code_text = USER_CODE_PATH.read_text(encoding="utf-8")
sys.addaudithook(_audit_hook)
ns = {"__name__": "__main__", "IN_DIR": IN_DIR, "OUT_DIR": OUT_DIR, "json": json, "csv": csv, "math": math, "statistics": statistics, "datetime": datetime, "Decimal": decimal.Decimal, "re": re, "zipfile": zipfile, "io": io, "Path": Path, "openpyxl": openpyxl, "docx": docx, "pptx": pptx, "plt": plt, "matplotlib": matplotlib, "Image": Image, "fitz": fitz}
exec(compile(code_text, "sandbox_script.py", "exec"), ns)
'''


@dataclass
class SandboxRunResult:
    ok: bool
    stdout: str
    stderr: str
    error: str | None
    generated_files: list[Path]
    duration_ms: int


def _build_sandbox_env(tmp_dir: Path) -> dict[str, str]:
    env = {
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
            env[key] = val
    return env


def _stage_inputs(in_dir: Path, staged_inputs: dict[str, bytes] | None) -> None:
    for raw_name, data in (staged_inputs or {}).items():
        safe_name = Path(raw_name).name
        if not safe_name or safe_name in {".", ".."}:
            continue
        dest = (in_dir / safe_name).resolve()
        if dest.parent == in_dir:
            dest.write_bytes(data)


def _collect_outputs(out_dir: Path) -> list[Path]:
    if not out_dir.exists():
        return []
    files = sorted(p for p in out_dir.iterdir() if p.is_file())[:MAX_OUTPUT_FILES]
    return [p for p in files if 0 < p.stat().st_size <= MAX_OUTPUT_BYTES]


def execute_isolated_python_script(
    *,
    script_code: str,
    sandbox_root: Path,
    staged_inputs: dict[str, bytes] | None = None,
    timeout_seconds: int = 30,
) -> SandboxRunResult:
    """Execute Python code inside an isolated subprocess confined to `sandbox_root`."""
    cleaned = (script_code or "").strip()
    if not cleaned:
        return SandboxRunResult(False, "", "", "Python code cannot be empty.", [], 0)
    if len(cleaned) > MAX_SCRIPT_CHARS:
        return SandboxRunResult(False, "", "", f"Python code exceeds {MAX_SCRIPT_CHARS} character limit.", [], 0)

    root = sandbox_root.resolve()
    in_dir, out_dir, tmp_dir = (root / "in").resolve(), (root / "out").resolve(), (root / "tmp").resolve()
    for d in (in_dir, out_dir, tmp_dir):
        d.mkdir(parents=True, exist_ok=True)
    _stage_inputs(in_dir, staged_inputs)

    runner_path, code_path = root / "_runner.py", root / "_user_code.py"
    runner_path.write_text(SANDBOX_RUNNER_SCRIPT, encoding="utf-8")
    code_path.write_text(cleaned, encoding="utf-8")
    eff_timeout = max(5, min(int(timeout_seconds or 30), 90))
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(runner_path), str(root), str(code_path)],
            cwd=str(root),
            env=_build_sandbox_env(tmp_dir),
            capture_output=True,
            text=True,
            timeout=eff_timeout,
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        ok = proc.returncode == 0
        err = None if ok else ((proc.stderr or "").strip()[:600] or f"Exit code {proc.returncode}")
        return SandboxRunResult(ok, (proc.stdout or "")[:12_000], (proc.stderr or "")[:8_000], err, _collect_outputs(out_dir), elapsed_ms)
    except subprocess.TimeoutExpired:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return SandboxRunResult(False, "", "", f"Sandbox execution timed out after {eff_timeout}s.", [], elapsed_ms)
    finally:
        for p in (runner_path, code_path):
            p.unlink(missing_ok=True)
