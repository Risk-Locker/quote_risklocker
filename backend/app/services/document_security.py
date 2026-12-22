"""Quarantine and inspect PDFs before persistent storage or extraction."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator
from uuid import uuid4

import fitz
import pikepdf

from app.core.config import Settings
from app.core.workspace import QC_TEMP_ROOT, qc_temp_directory


MAX_PDF_PAGES = 100
FORBIDDEN_PDF_MARKERS = {
    b"/JavaScript": "JavaScript",
    b"/Launch": "launch action",
    b"/EmbeddedFiles": "embedded file",
    b"/FileAttachment": "file attachment",
    b"/XFA": "XFA form",
}


def _defender_command(path: Path) -> tuple[list[str], str] | None:
    executable = shutil.which("MpCmdRun.exe")
    if not executable:
        platform_root = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows Defender" / "Platform"
        candidates = sorted(platform_root.glob("*/MpCmdRun.exe"), reverse=True) if platform_root.exists() else []
        executable = str(candidates[0]) if candidates else None
    if executable:
        return [executable, "-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"], "Microsoft Defender"
    return None


def scanner_status(settings: Settings | None = None) -> tuple[bool, str]:
    placeholder = QC_TEMP_ROOT / "risklocker-scanner-check.pdf"
    command = _defender_command(placeholder)
    if command:
        return True, f"{command[1]} is available."
    if settings is not None and not getattr(settings, "require_malware_scanner", True):
        return True, "Built-in structural PDF sanitizer (pikepdf + PyMuPDF) active."
    return False, "Built-in structural PDF sanitizer active (external scanner required only when REQUIRE_MALWARE_SCANNER=true)."


def _scan_malware(path: Path, required: bool) -> dict:
    if not required:
        return {"engine": "builtin_structural", "result": "clean", "signature_version": "pikepdf+PyMuPDF"}
    command = _defender_command(path)
    if not command:
        raise ValueError("An external malware scanner is required before PDFs can be uploaded.")
    args, engine = command
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=90, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("The malware scan could not be completed.") from exc
    if result.returncode != 0:
        raise ValueError("The PDF did not pass the malware scan.")
    signature = None
    match = re.search(r"Version:\s*([^\r\n]+)", f"{result.stdout}\n{result.stderr}", re.IGNORECASE)
    if match:
        signature = match.group(1).strip()[:120]
    return {"engine": engine, "result": "clean", "signature_version": signature}


def _inspect_pdf(path: Path, max_pages: int = MAX_PDF_PAGES) -> dict:
    raw = path.read_bytes()
    for marker, description in FORBIDDEN_PDF_MARKERS.items():
        if marker.lower() in raw.lower():
            raise ValueError(f"PDF contains a prohibited {description}.")
    try:
        with pikepdf.open(path) as pdf:
            if len(pdf.attachments):
                raise ValueError("PDFs containing embedded files are not accepted.")
            root = pdf.Root
            if "/OpenAction" in root or "/AA" in root:
                raise ValueError("PDFs containing automatic actions are not accepted.")

            # Check document-level JavaScript
            names = root.get("/Names")
            if names is not None and "/JavaScript" in names:
                js_tree = names.get("/JavaScript")
                if js_tree is not None and (
                    ("/Names" in js_tree and len(js_tree["/Names"]) > 0)
                    or ("/Kids" in js_tree and len(js_tree["/Kids"]) > 0)
                ):
                    raise ValueError("PDF contains a prohibited JavaScript.")

            acro_form = root.get("/AcroForm")
            if acro_form is not None:
                if "/XFA" in acro_form:
                    raise ValueError("PDFs containing XFA forms are not accepted.")
                fields = acro_form.get("/Fields")
                if fields is not None:
                    for field in fields:
                        if isinstance(field, pikepdf.Dictionary):
                            action = field.get("/A")
                            if isinstance(action, pikepdf.Dictionary) and action.get("/S") == "/JavaScript":
                                raise ValueError("PDF contains a prohibited JavaScript.")
                            if "/AA" in field:
                                raise ValueError("PDFs containing automatic actions are not accepted.")

            for page in pdf.pages:
                if "/AA" in page:
                    raise ValueError("PDFs containing automatic actions are not accepted.")
                annots = page.get("/Annots")
                if annots is not None and isinstance(annots, pikepdf.Array):
                    for annot in annots:
                        if isinstance(annot, pikepdf.Dictionary):
                            a = annot.get("/A")
                            if isinstance(a, pikepdf.Dictionary) and a.get("/S") == "/JavaScript":
                                raise ValueError("PDF contains a prohibited JavaScript.")
                            if "/AA" in annot:
                                raise ValueError("PDFs containing automatic actions are not accepted.")
    except pikepdf.PasswordError as exc:
        raise ValueError("Encrypted or password-protected PDFs are not accepted.") from exc
    except pikepdf.PdfError as exc:
        raise ValueError("The PDF is malformed or unreadable.") from exc

    try:
        document = fitz.open(path)
    except Exception as exc:
        raise ValueError("The PDF is malformed or unreadable.") from exc
    try:
        if document.needs_pass:
            raise ValueError("Encrypted or password-protected PDFs are not accepted.")
        if document.page_count < 1:
            raise ValueError("The PDF has no readable pages.")
        if document.page_count > max_pages:
            raise ValueError(f"PDFs may contain up to {max_pages} pages.")
        embedded_count = len(document.embfile_names()) if hasattr(document, "embfile_names") else 0
        if embedded_count:
            raise ValueError("PDFs containing embedded files are not accepted.")
        for page in document:
            rect = page.rect
            if rect.width <= 0 or rect.height <= 0 or rect.width > 20000 or rect.height > 20000:
                raise ValueError("The PDF contains an invalid page size.")
        return {"pages": document.page_count, "structure": "clean", "structure_engine": "pikepdf+PyMuPDF"}
    finally:
        document.close()


def _strip_action_dict(obj: Any, stripped: set[str]) -> None:
    if not isinstance(obj, pikepdf.Dictionary):
        return
    if "/AA" in obj:
        del obj["/AA"]
        stripped.add("automatic_action")
    action = obj.get("/A")
    if isinstance(action, pikepdf.Dictionary):
        act_type = action.get("/S")
        if act_type == "/JavaScript":
            del obj["/A"]
            stripped.add("javascript")
        elif act_type == "/Launch":
            del obj["/A"]
            stripped.add("launch_action")


def sanitize_pdf_bytes(raw_bytes: bytes, *, max_pages: int = MAX_PDF_PAGES) -> tuple[bytes, dict]:
    """Strip active PDF scripts/actions (JavaScript, OpenAction, XFA, Launch) while keeping insurer PDFs intact."""
    stripped: set[str] = set()
    try:
        with pikepdf.open(io.BytesIO(raw_bytes)) as pdf:
            if len(pdf.attachments):
                for key in list(pdf.attachments.keys()):
                    del pdf.attachments[key]
                stripped.add("embedded_file")
            root = pdf.Root
            if "/OpenAction" in root:
                del root["/OpenAction"]
                stripped.add("open_action")
            if "/AA" in root:
                del root["/AA"]
                stripped.add("automatic_action")
            names = root.get("/Names")
            if isinstance(names, pikepdf.Dictionary):
                for bad_key, label in (("/JavaScript", "javascript"), ("/EmbeddedFiles", "embedded_file")):
                    if bad_key in names:
                        del names[bad_key]
                        stripped.add(label)
            acro_form = root.get("/AcroForm")
            if isinstance(acro_form, pikepdf.Dictionary):
                if "/XFA" in acro_form:
                    del acro_form["/XFA"]
                    stripped.add("xfa_form")
                fields = acro_form.get("/Fields")
                if isinstance(fields, pikepdf.Array):
                    for field in fields:
                        _strip_action_dict(field, stripped)
            for page in pdf.pages:
                if "/AA" in page:
                    del page["/AA"]
                    stripped.add("automatic_action")
                annots = page.get("/Annots")
                if isinstance(annots, pikepdf.Array):
                    for annot in annots:
                        _strip_action_dict(annot, stripped)
            if stripped:
                pdf.remove_unreferenced_resources()
                out_buf = io.BytesIO()
                pdf.save(out_buf, compress_streams=True)
                clean_bytes = out_buf.getvalue()
            else:
                clean_bytes = raw_bytes
    except pikepdf.PasswordError as exc:
        raise ValueError("This PDF is password-protected. Please unlock or print-to-PDF first and upload again.") from exc
    except pikepdf.PdfError as exc:
        raise ValueError("This PDF is unreadable or damaged. Try printing/saving it as a new PDF first.") from exc

    try:
        document = fitz.open(stream=clean_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError("This PDF is unreadable or damaged. Try printing/saving it as a new PDF first.") from exc
    try:
        if document.needs_pass:
            raise ValueError("This PDF is password-protected. Please unlock or print-to-PDF first and upload again.")
        if document.page_count < 1:
            raise ValueError("This PDF has no readable pages.")
        if document.page_count > max_pages:
            raise ValueError(f"PDFs may contain up to {max_pages} pages.")
        for page in document:
            rect = page.rect
            if rect.width <= 0 or rect.height <= 0 or rect.width > 20000 or rect.height > 20000:
                raise ValueError("This PDF contains an invalid page size.")
        return clean_bytes, {
            "pages": int(document.page_count),
            "structure": "sanitized_clean" if stripped else "clean",
            "stripped_markers": sorted(stripped),
            "structure_engine": "pikepdf+PyMuPDF",
        }
    finally:
        document.close()


@contextmanager
def quarantined_sanitized_pdf(data: bytes, settings: Settings) -> Generator[tuple[bytes, dict], None, None]:
    """Sanitize active content in memory, run optional malware scanner, and yield safe clean PDF bytes."""
    clean_bytes, structure = sanitize_pdf_bytes(data, max_pages=settings.max_pdf_pages)
    if settings.require_malware_scanner:
        with qc_temp_directory("quarantine-clean-") as directory:
            path = directory / f"{uuid4()}.pdf"
            path.write_bytes(clean_bytes)
            malware = _scan_malware(path, True)
    else:
        malware = _scan_malware(Path("."), False)
    scan = {
        **structure,
        **malware,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }
    yield clean_bytes, scan


@contextmanager
def quarantined_pdf(data: bytes, settings: Settings) -> Generator[tuple[Path, dict], None, None]:
    with qc_temp_directory("quarantine-") as directory:
        path = directory / f"{uuid4()}.pdf"
        path.write_bytes(data)
        structure = _inspect_pdf(path, settings.max_pdf_pages)
        malware = _scan_malware(path, settings.require_malware_scanner)
        scan = {
            **structure,
            **malware,
            "scanned_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            yield path, scan
        finally:
            if path.exists():
                path.unlink()
