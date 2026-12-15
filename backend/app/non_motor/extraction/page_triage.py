"""Operative page triage, progress emission, and rolling batch ETA estimation."""

from __future__ import annotations

import base64
import logging
from typing import Any, Callable

import fitz

from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

logger = logging.getLogger(__name__)

TRIAGE_BATCH_SIZE = 16
MAX_TRIAGE_PAGES = 60
MAX_DIRECT_PAGES = 32

_TRIAGE_PROMPT_TEMPLATE = (
    "You are triaging pages {p_start}-{p_end} of a {total_pages}-page commercial Non-Motor insurance PDF ({filename}, {slot}).\n"
    "Classify EVERY page image into one `page_type`:\n"
    "- `operative_schedule`: policy schedule header, insured, period, sums insured, limits\n"
    "- `risk_and_items`: locations, asset/item tables, census, vehicle/project specs\n"
    "- `perils_or_checkbox_grid`: peril menus, tick/checkbox grids, extensions tables\n"
    "- `premium_and_invoice`: premium breakdown, e-Invoice, tax, stamp duty, debit/credit note\n"
    "- `clauses_and_warranties`: list of clauses, endorsements, warranties, exclusions, subjectivities\n"
    "- `cover_letter_or_signature`: cover letter, signature page, PIDM notice\n"
    "- `generic_boilerplate_wording`: standard multi-page policy jacket wording/definitions/statutory clauses with NO deal-specific numbers\n"
    'Return JSON: {{"pages": [{{"page_number": int, "page_type": string, "brief_label": string}}]}}'
)


def emit_extraction_progress(
    callback: Callable[[dict[str, Any]], None] | None,
    payload: dict[str, Any],
) -> None:
    """Safely invoke progress callback without interrupting extraction on callback failures."""
    if not callable(callback):
        return
    try:
        callback(payload)
    except Exception:
        logger.debug("Ignoring Non-Motor extraction progress callback error", exc_info=True)


def compute_rolling_batch_eta(
    *,
    completed_batches: int,
    total_batches: int,
    elapsed_sec: float,
    historical_sec_per_batch: float | None,
) -> dict[str, Any]:
    """Seed from historical benchmark and dynamically update sec_per_batch after every completed batch."""
    prior = max(1.0, float(historical_sec_per_batch or 5.5))
    if completed_batches > 0 and elapsed_sec > 0:
        sec_per_batch = round(elapsed_sec / completed_batches, 2)
    else:
        sec_per_batch = round(prior, 2)
    remaining_batches = max(0, total_batches - completed_batches)
    eta_seconds = int(round(remaining_batches * sec_per_batch))
    estimated_total_seconds = round(elapsed_sec + (remaining_batches * sec_per_batch), 1)
    return {
        "sec_per_batch": sec_per_batch,
        "eta_seconds": eta_seconds,
        "remaining_batches": remaining_batches,
        "estimated_total_seconds": estimated_total_seconds,
    }


def _classify_triage_chunk(
    chunk: list[tuple[int, str]],
    *,
    filename: str,
    slot: str,
    total_pages: int,
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    prompt = _TRIAGE_PROMPT_TEMPLATE.format(
        p_start=chunk[0][0],
        p_end=chunk[-1][0],
        total_pages=total_pages,
        filename=filename,
        slot=slot,
    )
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for page_num, b64_img in chunk:
        parts.append({"text": f"[Page {page_num}]"})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})
    try:
        res = get_fleet_gateway().execute_gemini_request(
            payload={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"}},
            purpose="non_motor_extraction",
            filename=filename,
            actor_user_id=actor_user_id,
            timeout_seconds=45.0,
            max_attempts=3,
            max_wait_seconds=90.0,
            telemetry_log=telemetry,
            parse_fn=lambda d: extract_json_object(d) or None,
        )
        return [e for e in (res or {}).get("pages") or [] if isinstance(e, dict) and isinstance(e.get("page_number"), int)]
    except Exception as exc:
        logger.warning("Triage chunk %s-%s failed (%s); keeping pages safe.", chunk[0][0], chunk[-1][0], exc)
        return []


def triage_operative_pages(
    pdf_bytes: bytes,
    *,
    filename: str = "document.pdf",
    slot: str = "existing_policy",
    actor_user_id: str | None = None,
    telemetry: list[dict[str, Any]] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Identify operative schedule pages and skip generic boilerplate jackets for PDFs > 8 pages."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = doc.page_count
        if total_pages < 1:
            raise ValueError("PDF contains zero readable pages for Vision extraction.")
        if total_pages <= 8:
            return {"total_pages": total_pages, "operative_pages": list(range(1, total_pages + 1)), "skipped_boilerplate": [], "needs_triage": False}

        scan_limit = min(total_pages, MAX_TRIAGE_PAGES)
        matrix = fitz.Matrix(0.75, 0.75)
        thumbs = [(i + 1, base64.b64encode(doc[i].get_pixmap(matrix=matrix, alpha=False).tobytes("jpeg", jpg_quality=65)).decode("ascii")) for i in range(scan_limit)]
    finally:
        doc.close()

    classified: dict[int, dict[str, Any]] = {}
    chunks = [thumbs[i : i + TRIAGE_BATCH_SIZE] for i in range(0, len(thumbs), TRIAGE_BATCH_SIZE)]
    tel_log = telemetry if telemetry is not None else []
    for idx, chunk in enumerate(chunks):
        emit_extraction_progress(on_progress, {
            "stage": "scanning_pages",
            "stage_label": f"Scanning pages {chunk[0][0]}–{chunk[-1][0]} of {total_pages} to skip boilerplate...",
            "progress_pct": 22 + int(18 * (idx / max(1, len(chunks)))),
            "pages_total": total_pages,
        })
        for entry in _classify_triage_chunk(chunk, filename=filename, slot=slot, total_pages=total_pages, actor_user_id=actor_user_id, telemetry=tel_log):
            classified[entry["page_number"]] = entry

    if not classified:
        return {"total_pages": total_pages, "operative_pages": list(range(1, min(total_pages, MAX_DIRECT_PAGES) + 1)), "skipped_boilerplate": [], "needs_triage": True}

    operative: list[int] = []
    skipped: list[dict[str, Any]] = []
    for p_num in range(1, scan_limit + 1):
        info = classified.get(p_num) or {}
        if p_num <= 4 or str(info.get("page_type") or "").strip().lower() != "generic_boilerplate_wording":
            operative.append(p_num)
        else:
            skipped.append({"page_number": p_num, "brief_label": str(info.get("brief_label") or "Standard policy wording boilerplate")})
    return {"total_pages": total_pages, "operative_pages": (operative or list(range(1, scan_limit + 1)))[:MAX_DIRECT_PAGES], "skipped_boilerplate": skipped, "needs_triage": True}
