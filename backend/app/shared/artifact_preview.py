"""Pure MIME extension mapping and tabular/text artifact preview extraction."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any
import zipfile

MIME_BY_EXTENSION: dict[str, tuple[str, str]] = {
    ".xlsx": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".csv": ("csv", "text/csv; charset=utf-8"),
    ".docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".pptx": ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ".pdf": ("pdf", "application/pdf"),
    ".png": ("png", "image/png"),
    ".svg": ("svg", "image/svg+xml"),
    ".html": ("html", "text/html; charset=utf-8"),
    ".htm": ("html", "text/html; charset=utf-8"),
    ".json": ("json", "application/json; charset=utf-8"),
    ".txt": ("txt", "text/plain; charset=utf-8"),
    ".md": ("md", "text/markdown; charset=utf-8"),
    ".zip": ("zip", "application/zip"),
}


def _preview_csv(file_path: Path) -> tuple[dict[str, Any], int]:
    raw = file_path.read_text(encoding="utf-8-sig", errors="replace")
    rows_raw = list(csv.reader(io.StringIO(raw)))
    if not rows_raw:
        return {"columns": [], "rows": []}, 0
    cols = [str(c or f"col_{i}") for i, c in enumerate(rows_raw[0])]
    data_rows = rows_raw[1:]
    preview = [{c: (r[i] if i < len(r) else "") for i, c in enumerate(cols)} for r in data_rows[:25]]
    return {"columns": cols, "rows": preview, "truncated": len(data_rows) > 25}, len(data_rows)


def _preview_xlsx(file_path: Path) -> tuple[dict[str, Any], int]:
    import openpyxl

    wb = openpyxl.load_workbook(str(file_path), read_only=True, data_only=True)
    try:
        all_rows = list(wb.active.iter_rows(values_only=True))
    finally:
        wb.close()
    if not all_rows:
        return {"columns": [], "rows": []}, 0
    cols = [str(c if c is not None else f"col_{i}") for i, c in enumerate(all_rows[0])]
    data_rows = all_rows[1:]
    preview = [{c: (str(r[i]) if i < len(r) and r[i] is not None else "") for i, c in enumerate(cols)} for r in data_rows[:25]]
    return {"columns": cols, "rows": preview, "truncated": len(data_rows) > 25}, len(data_rows)


def _preview_text(kind: str, file_path: Path) -> tuple[dict[str, Any], int]:
    raw_txt = file_path.read_text(encoding="utf-8", errors="replace")
    row_count = len(raw_txt.splitlines())
    if kind == "json":
        try:
            parsed = json.loads(raw_txt)
            if isinstance(parsed, list):
                row_count = len(parsed)
            elif isinstance(parsed, dict) and isinstance(parsed.get("rows"), list):
                row_count = len(parsed["rows"])
        except Exception:
            pass
    return {"text_preview": raw_txt[:35_000], "truncated": len(raw_txt) > 35_000}, row_count


def _preview_docx(file_path: Path) -> tuple[dict[str, Any], int]:
    import docx

    doc = docx.Document(str(file_path))
    paras = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()][:40]
    return {"paragraphs": paras, "table_count": len(doc.tables)}, len(doc.paragraphs)


def _preview_pptx(file_path: Path) -> tuple[dict[str, Any], int]:
    import pptx

    prs = pptx.Presentation(str(file_path))
    slides: list[dict[str, Any]] = []
    for idx, slide in enumerate(prs.slides[:30], start=1):
        lines = [
            ln.strip()
            for sh in slide.shapes
            if getattr(sh, "has_text_frame", False)
            for ln in (sh.text_frame.text or "").splitlines()
            if ln.strip()
        ]
        slides.append({"index": idx, "title": (lines[0][:120] if lines else f"Slide {idx}"), "lines": lines[1:9]})
    return {"slides": slides}, len(prs.slides)


def _preview_zip(file_path: Path) -> tuple[dict[str, Any], int]:
    with zipfile.ZipFile(str(file_path), "r") as zf:
        infos = zf.infolist()
        entries = [{"name": info.filename, "size": info.file_size} for info in infos[:100]]
    return {"entries": entries, "truncated": len(infos) > 100}, len(infos)


def extract_tabular_or_text_preview(kind: str, file_path: Path) -> tuple[dict[str, Any], int]:
    """Build structured preview payload and row count for tabular, text, or archive artifacts."""
    handlers = {
        "csv": lambda p: _preview_csv(p),
        "xlsx": lambda p: _preview_xlsx(p),
        "md": lambda p: _preview_text("md", p),
        "txt": lambda p: _preview_text("txt", p),
        "json": lambda p: _preview_text("json", p),
        "docx": lambda p: _preview_docx(p),
        "pptx": lambda p: _preview_pptx(p),
        "zip": lambda p: _preview_zip(p),
    }
    handler = handlers.get((kind or "").lower())
    if handler is None or not file_path.exists():
        return {}, 0
    try:
        return handler(file_path)
    except Exception:
        return {}, 0
