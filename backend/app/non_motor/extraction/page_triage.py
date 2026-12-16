"""Operative page triage, brochure/boilerplate filtering, progress emission, and rolling ETA."""

from __future__ import annotations

import base64
import logging
from typing import Any, Callable

import fitz

from app.non_motor.extraction.page_telemetry import build_pdf_telemetry_map
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

logger = logging.getLogger(__name__)

MIN_TRIAGE_PAGES = 4
TRIAGE_BATCH_SIZE = 16
MAX_TRIAGE_PAGES = 100
MAX_DIRECT_PAGES = 40

SKIPPABLE_PAGE_TYPES = frozenset({
    "generic_boilerplate_wording",
    "promotional_marketing_brochure",
    "product_disclosure_sheet",
    "blank_or_decorative_cover",
})

SKIP_REASON_LABELS: dict[str, str] = {
    "promotional_marketing_brochure": "Promotional / Marketing Brochure",
    "product_disclosure_sheet": "Product Disclosure Sheet (PDS)",
    "blank_or_decorative_cover": "Blank / Decorative Cover Page",
    "generic_boilerplate_wording": "Generic Policy Jacket Wording",
}

_TRIAGE_PROMPT_TEMPLATE = (
    "You are triaging pages {p_start}-{p_end} of a {total_pages}-page commercial Non-Motor insurance PDF ({filename}, {slot}).\n"
    "Classify EVERY page image into one `page_type` and set `has_deal_specific_data` (true if it holds policy numbers, insured names, sums insured, premiums, locations, or ticked perils):\n"
    "- `operative_schedule`: policy schedule header, insured, period, sums insured, limits\n"
    "- `risk_and_items`: locations, asset/item tables, census, vehicle/project specs\n"
    "- `perils_or_checkbox_grid`: peril menus, tick/checkbox grids, extensions tables\n"
    "- `premium_and_invoice`: premium breakdown, e-Invoice, tax, stamp duty, debit/credit note\n"
    "- `clauses_and_warranties`: list of clauses, endorsements, warranties, exclusions, subjectivities\n"
    "- `cover_letter_or_signature`: cover letter, signature page, PIDM notice\n"
    "- `promotional_marketing_brochure`: insurer marketing flyers, lifestyle photos, benefit brochures, QR/promo pages with NO client-specific policy numbers or sums insured\n"
    "- `product_disclosure_sheet`: generic Product Disclosure Sheet (PDS) / consumer guide with NO deal-specific schedule values\n"
    "- `blank_or_decorative_cover`: blank pages, divider sheets, or decorative full-bleed cover pages\n"
    "- `generic_boilerplate_wording`: standard multi-page policy jacket wording/definitions/statutory clauses with NO deal-specific numbers\n"
    'Return JSON: {{"pages": [{{"page_number": int, "page_type": string, "has_deal_specific_data": bool, "brief_label": string}}]}}'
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
    sec_per_batch = round(elapsed_sec / completed_batches, 2) if (completed_batches > 0 and elapsed_sec > 0) else round(prior, 2)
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
    chunk: list[tuple[int, str, str]],
    *,
    filename: str,
    slot: str,
    total_pages: int,
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    prompt = _TRIAGE_PROMPT_TEMPLATE.format(
        p_start=chunk[0][0], p_end=chunk[-1][0], total_pages=total_pages, filename=filename, slot=slot,
    )
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for page_num, b64_img, tel_tag in chunk:
        parts.append({"text": f"[Page {page_num} | telemetry: {tel_tag}]"})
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


def _should_protect_page(p_num: int, scan_limit: int, info: dict[str, Any], tel: dict[str, Any]) -> bool:
    if p_num == 1:
        return True
    if scan_limit < 8 and p_num == scan_limit:
        return True
    if scan_limit >= 8 and p_num >= scan_limit - 1:
        return True
    if bool(info.get("has_deal_specific_data")):
        return True
    if tel.get("is_tabular_or_multi_col") and tel.get("has_currency_or_policy_tokens"):
        return True
    return False


def _render_triage_thumbs(pdf_bytes: bytes, scan_limit: int, tel_map: dict[int, dict[str, Any]]) -> list[tuple[int, str, str]]:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        matrix = fitz.Matrix(0.75, 0.75)
        return [
            (
                i + 1,
                base64.b64encode(doc[i].get_pixmap(matrix=matrix, alpha=False).tobytes("jpeg", jpg_quality=65)).decode("ascii"),
                str((tel_map.get(i + 1) or {}).get("telemetry_tag") or "mixed_document"),
            )
            for i in range(scan_limit)
        ]
    finally:
        doc.close()


def _partition_triaged_pages(
    scan_limit: int,
    classified: dict[int, dict[str, Any]],
    tel_map: dict[int, dict[str, Any]],
) -> tuple[list[int], list[dict[str, Any]]]:
    operative: list[int] = []
    skipped: list[dict[str, Any]] = []
    for p_num in range(1, scan_limit + 1):
        info = classified.get(p_num) or {}
        tel = tel_map.get(p_num) or {}
        page_type = str(info.get("page_type") or "").strip().lower()
        if _should_protect_page(p_num, scan_limit, info, tel) or page_type not in SKIPPABLE_PAGE_TYPES:
            operative.append(p_num)
        else:
            reason = SKIP_REASON_LABELS.get(page_type, "Generic Policy Jacket Wording")
            skipped.append({
                "page_number": p_num,
                "page_type": page_type,
                "reason": reason,
                "brief_label": str(info.get("brief_label") or reason),
                "has_deal_specific_data": False,
            })
    return operative, skipped


def triage_operative_pages(
    pdf_bytes: bytes,
    *,
    filename: str = "document.pdf",
    slot: str = "existing_policy",
    actor_user_id: str | None = None,
    telemetry: list[dict[str, Any]] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    skip_triage: bool = False,
) -> dict[str, Any]:
    """Identify operative schedule pages and skip brochures/boilerplate for PDFs >= 4 pages."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = doc.page_count
    finally:
        doc.close()
    if total_pages < 1:
        raise ValueError("PDF contains zero readable pages for Vision extraction.")
    if skip_triage or total_pages < MIN_TRIAGE_PAGES:
        cap = min(total_pages, MAX_TRIAGE_PAGES if skip_triage else total_pages)
        return {"total_pages": total_pages, "operative_pages": list(range(1, cap + 1)), "skipped_boilerplate": [], "needs_triage": False, "triage_bypassed": bool(skip_triage)}

    scan_limit = min(total_pages, MAX_TRIAGE_PAGES)
    tel_map = build_pdf_telemetry_map(pdf_bytes, scan_limit)
    thumbs = _render_triage_thumbs(pdf_bytes, scan_limit, tel_map)
    classified: dict[int, dict[str, Any]] = {}
    chunks = [thumbs[i : i + TRIAGE_BATCH_SIZE] for i in range(0, len(thumbs), TRIAGE_BATCH_SIZE)]
    tel_log = telemetry if telemetry is not None else []
    for idx, chunk in enumerate(chunks):
        emit_extraction_progress(on_progress, {"stage": "scanning_pages", "stage_label": f"Scanning pages {chunk[0][0]}–{chunk[-1][0]} of {total_pages} to filter brochures & boilerplate...", "progress_pct": 22 + int(18 * (idx / max(1, len(chunks)))), "pages_total": total_pages})
        for entry in _classify_triage_chunk(chunk, filename=filename, slot=slot, total_pages=total_pages, actor_user_id=actor_user_id, telemetry=tel_log):
            classified[entry["page_number"]] = entry

    if not classified:
        return {"total_pages": total_pages, "operative_pages": list(range(1, min(total_pages, MAX_DIRECT_PAGES) + 1)), "skipped_boilerplate": [], "needs_triage": True, "triage_bypassed": False}
    operative, skipped = _partition_triaged_pages(scan_limit, classified, tel_map)
    return {"total_pages": total_pages, "operative_pages": (operative or list(range(1, scan_limit + 1)))[:MAX_DIRECT_PAGES], "skipped_boilerplate": skipped, "needs_triage": True, "triage_bypassed": False}
