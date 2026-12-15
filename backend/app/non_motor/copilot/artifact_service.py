"""Isolated Non-Motor Copilot Artifact Engine (`rl_nonmotor`) delegating pure tasks to `app.shared`."""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

from sqlalchemy.orm import Session

from app.core.workspace import QC_TEMP_ROOT, resolve_qc_path
from app.non_motor.models import NonMotorCopilotArtifact, new_nm_id
from app.shared.artifact_preview import MIME_BY_EXTENSION, extract_tabular_or_text_preview
from app.shared.markdown_html_renderer import markdown_to_semantic_html, render_standalone_markdown_page
from app.shared.python_sandbox import execute_isolated_python_script

NM_ARTIFACT_ROOT = QC_TEMP_ROOT / "nm_copilot_artifacts"
NM_ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)

_DIRECT_DOC_KINDS = frozenset({"md", "html", "txt", "csv", "pdf", "json"})


def serialize_nm_artifact(art: NonMotorCopilotArtifact) -> dict[str, Any]:
    return {
        "id": str(art.id),
        "thread_id": str(art.thread_id),
        "message_id": str(art.message_id) if art.message_id else None,
        "kind": art.kind,
        "filename": art.filename,
        "mime_type": art.mime_type,
        "row_count": int(art.row_count or 0),
        "size_bytes": int(art.size_bytes or 0),
        "preview": art.preview_json or {},
        "download_url": f"/api/non-motor/copilot/artifacts/{art.id}/download",
        "preview_url": f"/api/non-motor/copilot/artifacts/{art.id}/preview",
        "created_at": art.created_at.isoformat() if art.created_at else None,
    }


def resolve_nm_artifact_path(art: NonMotorCopilotArtifact) -> Path | None:
    if not art.storage_path:
        return None
    p = resolve_qc_path(art.storage_path)
    return p if p.exists() and p.is_file() else None


def _build_preview(kind: str, file_path: Path, artifact_id: str) -> tuple[dict[str, Any], int]:
    if kind in {"png", "svg", "html", "pdf"}:
        return {"preview_url": f"/api/non-motor/copilot/artifacts/{artifact_id}/preview"}, 0
    preview, row_count = extract_tabular_or_text_preview(kind, file_path)
    if kind in {"md", "txt", "json"} and preview:
        preview["preview_url"] = f"/api/non-motor/copilot/artifacts/{artifact_id}/preview"
    return preview, row_count


def render_markdown_document_html(*, title: str, markdown_text: str, download_url: str) -> str:
    """Render a standalone Swiss-monochrome HTML reader page for any `.md` artifact."""
    return render_standalone_markdown_page(
        title=title,
        md_text=markdown_text,
        download_url=download_url,
        portal_label="RiskLocker Non-Motor",
    )


def _save_artifact_record(
    db: Session,
    *,
    thread_id: str,
    owner_user_id: str,
    src_path: Path,
    filename: str,
    message_id: str | None = None,
) -> dict[str, Any]:
    NM_ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    art_id = new_nm_id()
    ext = src_path.suffix.lower()
    kind, mime_type = MIME_BY_EXTENSION.get(ext, ("txt", "application/octet-stream"))
    dest_dir = NM_ARTIFACT_ROOT / str(owner_user_id) / art_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename or src_path.name)[:180] or f"artifact{ext}"
    dest_path = dest_dir / safe_name
    shutil.copy2(src_path, dest_path)

    preview_payload, row_count = _build_preview(kind, dest_path, art_id)
    art = NonMotorCopilotArtifact(
        id=art_id,
        thread_id=thread_id,
        message_id=message_id,
        owner_user_id=str(owner_user_id),
        filename=safe_name,
        kind=kind,
        mime_type=mime_type,
        size_bytes=dest_path.stat().st_size,
        row_count=row_count,
        storage_path=str(dest_path),
        preview_json=preview_payload,
    )
    db.add(art)
    db.flush()
    return serialize_nm_artifact(art)


def _write_pdf_from_content(tmp_path: Path, content: str) -> None:
    import fitz

    html_body = markdown_to_semantic_html(content) if not content.lstrip().startswith("<") else content
    story = fitz.Story(
        html=f"<html><body style='font-family:sans-serif;font-size:10pt;line-height:1.45'>{html_body}</body></html>"
    )
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (42, 42, -42, -42)
    writer = fitz.DocumentWriter(str(tmp_path))
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()


def create_direct_document_artifact(
    db: Session,
    *,
    thread_id: str,
    owner_user_id: str,
    filename: str,
    content: str,
    kind: str | None = None,
    message_id: str | None = None,
) -> dict[str, Any]:
    """Create a `.md`, `.pdf`, `.html`, `.txt`, `.csv`, or `.json` artifact for new-tab viewing."""
    inferred = Path((filename or "").strip()).suffix.lstrip(".").lower()
    clean_kind = (kind or inferred or "md").strip().lower().lstrip(".")
    if clean_kind not in _DIRECT_DOC_KINDS:
        clean_kind = "md"
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", (filename or f"document.{clean_kind}").strip())[:160]
    if not base.lower().endswith(f".{clean_kind}"):
        base = f"{base}.{clean_kind}"

    with tempfile.TemporaryDirectory(prefix="nm_doc_", dir=NM_ARTIFACT_ROOT) as tmp_dir:
        tmp_path = Path(tmp_dir) / base
        if clean_kind == "pdf":
            _write_pdf_from_content(tmp_path, content or "")
        else:
            tmp_path.write_text(content or "", encoding="utf-8")
        return _save_artifact_record(
            db,
            thread_id=thread_id,
            owner_user_id=owner_user_id,
            src_path=tmp_path,
            filename=base,
            message_id=message_id,
        )


def run_nm_sandbox_python(
    db: Session,
    *,
    thread_id: str,
    owner_user_id: str,
    code: str,
    input_files: dict[str, bytes] | None = None,
    staged_inputs: dict[str, Path] | None = None,
    message_id: str | None = None,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    """Execute isolated Python code and register generated OUT_DIR files as Non-Motor artifacts."""
    NM_ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    merged_inputs: dict[str, bytes] = dict(input_files or {})
    for name, src in (staged_inputs or {}).items():
        if src.exists() and src.is_file() and name not in merged_inputs:
            merged_inputs[name] = src.read_bytes()

    with tempfile.TemporaryDirectory(prefix="nm_sb_", dir=NM_ARTIFACT_ROOT) as work_dir_str:
        res = execute_isolated_python_script(
            script_code=code,
            sandbox_root=Path(work_dir_str),
            staged_inputs=merged_inputs,
            timeout_seconds=timeout_seconds,
        )
        artifacts = [
            _save_artifact_record(
                db,
                thread_id=thread_id,
                owner_user_id=owner_user_id,
                src_path=f,
                filename=f.name,
                message_id=message_id,
            )
            for f in res.generated_files
        ]
        return {
            "returncode": 0 if res.ok else 1,
            "stdout": res.stdout,
            "stderr": res.stderr,
            "error": res.error,
            "artifacts": artifacts,
        }
