"""Hybrid visual + text AI Page Map & strict partition operative page selection (zero regex)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
from typing import Any, Callable

from app.non_motor.extraction.page_telemetry import (
    count_pdf_pages,
    extract_page_texts_and_tables,
    render_page_thumbnails,
)
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

logger = logging.getLogger(__name__)


class ExtractionCancelledError(Exception):
    """Raised cooperatively when an operator cancels an active PDF extraction."""


def _raise_if_cancelled(cancel_check: Callable[[], bool] | None) -> None:
    if cancel_check is not None and cancel_check():
        raise ExtractionCancelledError("Cancelled by user.")

DIRECT_NATIVE_PAGE_LIMIT = 8
MIN_TRIAGE_PAGES = 9
TRIAGE_BATCH_SIZE = 10
MAX_TRIAGE_PAGES = 100
MAX_OPERATIVE_PAGES = 40
MAX_DIRECT_PAGES = 60

SKIPPABLE_PAGE_TYPES = frozenset({
    "boilerplate_wording",
    "generic_boilerplate_wording",
    "promotional_marketing_brochure",
    "product_disclosure_sheet",
    "blank_or_decorative_cover",
})

SKIP_REASON_LABELS: dict[str, str] = {
    "promotional_marketing_brochure": "Promotional / Marketing Brochure",
    "product_disclosure_sheet": "Product Disclosure Sheet (PDS)",
    "blank_or_decorative_cover": "Blank / Decorative Cover Page",
    "boilerplate_wording": "Repetitive Policy Jacket Wording",
    "generic_boilerplate_wording": "Repetitive Policy Jacket Wording",
}
_PRIORITY_ROLES = {
    "endorsement": 0, "policy_schedule": 0, "operative_schedule": 0, "premium_and_invoice": 1,
    "risk_and_items": 1, "perils_and_clauses_list": 2, "clauses_and_warranties": 2, "cover_letter_or_signature": 3,
}

_TRIAGE_PROMPT_TEMPLATE = (
    "You are an experienced Malaysian commercial insurance underwriter visually mapping pages {p_start}-{p_end} of a {total_pages}-page PDF ({filename}, {slot}).\n"
    "Look carefully at EACH page image and its text snippet above (ignore nothing visually, including stacked endorsements, multi-column tables, or trailing invoices) and classify EVERY page:\n"
    "- `endorsement`: endorsement schedule/memorandum amending insured, plots, addresses, limits, or premium\n"
    "- `policy_schedule`: main policy/quotation schedule header, insured, period, sums insured, rates, limits\n"
    "- `risk_and_items`: risk locations, property/asset/employee/project item schedules (`1.01`, `1.02`, plots, blocks)\n"
    "- `perils_and_clauses_list`: table/list of covered perils, extensions, warranties, clauses, codes, rates/premiums\n"
    "- `premium_and_invoice`: premium computation, debit/credit note, e-Invoice, tax, stamp duty, total payable, signature block\n"
    "- `cover_letter_or_signature`: broker/insurer cover letter, signature page, PIDM notice\n"
    "- `promotional_marketing_brochure`: insurer marketing flyer, benefit brochure, lifestyle photo with NO deal numbers\n"
    "- `product_disclosure_sheet`: generic Product Disclosure Sheet (PDS) with NO client-specific values\n"
    "- `blank_or_decorative_cover`: blank separator sheet or decorative cover with NO deal data\n"
    "- `boilerplate_wording`: full-text standard clause/exclusion definitions wording attached after the schedule\n"
    "Set `has_deal_specific_data: true` whenever the page contains policy/quote numbers, insured/mortgagee names, addresses, sums insured, premiums, limits, item tables, or coded schedule lists.\n"
    'Return strict JSON: {{"pages": [{{"page_number": int, "page_type": string, "has_deal_specific_data": bool, "brief_label": string}}]}}'
)


def emit_extraction_progress(callback: Callable[[dict[str, Any]], None] | None, payload: dict[str, Any]) -> None:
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
    return {
        "sec_per_batch": sec_per_batch,
        "eta_seconds": eta_seconds,
        "remaining_batches": remaining_batches,
        "estimated_total_seconds": round(elapsed_sec + (remaining_batches * sec_per_batch), 1),
    }


def _classify_visual_triage_chunk(
    chunk: list[tuple[int, str]], *, page_texts: dict[int, dict[str, Any]], filename: str, slot: str,
    total_pages: int, actor_user_id: str | None, telemetry: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for page_num, b64_img in chunk:
        snippet = str((page_texts.get(page_num) or {}).get("text") or "").strip()[:400]
        header = f"[PHYSICAL PAGE {page_num} OF {total_pages}]" + (f"\nText snippet:\n{snippet}" if snippet else "\n[Scanned/Image Page]")
        parts.append({"text": header})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})
    prompt = _TRIAGE_PROMPT_TEMPLATE.format(
        p_start=chunk[0][0], p_end=chunk[-1][0], total_pages=total_pages, filename=filename, slot=slot,
    )
    parts.append({"text": prompt})
    try:
        res = get_fleet_gateway().execute_gemini_request(
            payload={
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 4096, "responseMimeType": "application/json"},
            },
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
        logger.warning("Visual triage chunk %s-%s failed (%s); protecting pages.", chunk[0][0], chunk[-1][0], exc)
        return []


def _keep_reason(p_num: int, scan_limit: int, page_type: str, has_data: bool) -> str | None:
    if p_num == 1:
        return "cover_or_first_page"
    if p_num >= scan_limit - 1:
        return "tail_invoice_or_signature"
    if has_data or page_type not in SKIPPABLE_PAGE_TYPES:
        return "ai_operative_page"
    if p_num <= 10 and page_type not in ("promotional_marketing_brochure", "blank_or_decorative_cover", "product_disclosure_sheet"):
        return "first_10_context"
    return None


def _prioritize_operative(
    candidates: list[tuple[int, dict[str, Any]]],
    limit: int,
    *,
    pinned_pages: set[int] | None = None,
) -> list[int]:
    if len(candidates) <= limit:
        return [p for p, _ in candidates]
    pins = pinned_pages or set()
    tail_cutoff = candidates[-2][0] if len(candidates) >= 2 else candidates[-1][0]
    scored = sorted(
        candidates,
        key=lambda item: (
            0 if (item[0] in pins or item[0] <= 10 or item[0] >= tail_cutoff) else 1,
            _PRIORITY_ROLES.get(str(item[1].get("page_type") or ""), 4),
            0 if item[1].get("has_deal_specific_data") else 1,
            item[0],
        ),
    )
    return sorted(p for p, _ in scored[:limit])


def _enforce_partition(
    total_pages: int,
    operative_pages: list[int],
    skipped: list[dict[str, Any]],
    *,
    beyond_reason: str = "Beyond 100-page triage scan limit",
) -> tuple[list[int], list[dict[str, Any]]]:
    op_clean = sorted({int(p) for p in operative_pages if 1 <= int(p) <= total_pages})
    op_set = set(op_clean)
    skip_map: dict[int, dict[str, Any]] = {}
    for item in skipped:
        pno = item.get("page_number")
        if isinstance(pno, int) and 1 <= pno <= total_pages and pno not in op_set and pno not in skip_map:
            skip_map[pno] = item
    for pno in range(1, total_pages + 1):
        if pno not in op_set and pno not in skip_map:
            skip_map[pno] = {
                "page_number": pno, "page_type": "unscanned_tail", "reason": beyond_reason,
                "brief_label": beyond_reason, "has_deal_specific_data": False,
            }
    return op_clean, [skip_map[p] for p in sorted(skip_map)]


def _partition_triaged_pages(
    scan_limit: int,
    total_pages: int,
    classified: dict[int, dict[str, Any]],
    *,
    pinned_pages: set[int] | None = None,
) -> tuple[list[int], list[dict[str, Any]]]:
    pins = set(pinned_pages or set())
    if total_pages >= 1:
        pins.add(1)
    if total_pages >= 3:
        pins.update([total_pages - 1, total_pages])
    candidates: list[tuple[int, dict[str, Any]]] = []
    skipped: list[dict[str, Any]] = []
    for p_num in range(1, scan_limit + 1):
        info = classified.get(p_num) or {}
        page_type = str(info.get("page_type") or "").strip().lower()
        has_data = bool(info.get("has_deal_specific_data"))
        if p_num in pins or _keep_reason(p_num, scan_limit, page_type, has_data) is not None:
            candidates.append((p_num, info))
        else:
            reason = SKIP_REASON_LABELS.get(page_type, "Repetitive Policy Jacket Wording")
            skipped.append({
                "page_number": p_num, "page_type": page_type, "reason": reason,
                "brief_label": str(info.get("brief_label") or reason), "has_deal_specific_data": False,
            })
    existing_nums = {p for p, _ in candidates}
    for p_num in sorted(pins):
        if 1 <= p_num <= total_pages and p_num not in existing_nums:
            candidates.append((p_num, classified.get(p_num) or {"page_type": "premium_and_invoice", "has_deal_specific_data": True}))
    candidates.sort(key=lambda item: item[0])
    operative = _prioritize_operative(candidates, MAX_OPERATIVE_PAGES, pinned_pages=pins) or list(range(1, min(scan_limit, 10) + 1))
    kept_set = set(operative)
    for p_num, info in candidates:
        if p_num not in kept_set:
            skipped.append({
                "page_number": p_num, "page_type": str(info.get("page_type") or "secondary_page"),
                "reason": f"Deferred Secondary Page (>{MAX_OPERATIVE_PAGES}p limit)",
                "brief_label": str(info.get("brief_label") or "Secondary page"), "has_deal_specific_data": bool(info.get("has_deal_specific_data")),
            })
    return _enforce_partition(total_pages, operative, skipped)


def triage_operative_pages(
    pdf_bytes: bytes, *, filename: str = "document.pdf", slot: str = "existing_policy",
    actor_user_id: str | None = None, telemetry: list[dict[str, Any]] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None, skip_triage: bool = False,
    fingerprint: dict[str, Any] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Visually + textually scout large PDFs (> 8p) in parallel while pinning front/tail pages."""
    _raise_if_cancelled(cancel_check)
    total_pages = count_pdf_pages(pdf_bytes)
    if total_pages < 1:
        raise ValueError("PDF contains zero readable pages for AI extraction.")
    if skip_triage or total_pages <= DIRECT_NATIVE_PAGE_LIMIT:
        cap = min(total_pages, MAX_DIRECT_PAGES if skip_triage else total_pages)
        op, sk = _enforce_partition(total_pages, list(range(1, cap + 1)), [], beyond_reason=f"Beyond {MAX_DIRECT_PAGES}-page direct read cap")
        return {
            "total_pages": total_pages, "operative_pages": op, "skipped_boilerplate": sk,
            "page_roles": {p: "unknown" for p in op}, "needs_triage": False, "triage_bypassed": bool(skip_triage),
        }

    scan_limit = min(total_pages, MAX_TRIAGE_PAGES)
    page_texts = extract_page_texts_and_tables(pdf_bytes, list(range(1, scan_limit + 1)), include_tables=False, max_chars_per_page=600)
    thumbs = render_page_thumbnails(pdf_bytes, scan_limit)
    classified: dict[int, dict[str, Any]] = {}
    chunks = [thumbs[i : i + TRIAGE_BATCH_SIZE] for i in range(0, len(thumbs), TRIAGE_BATCH_SIZE)]
    tel_log = telemetry if telemetry is not None else []
    pins = {int(p) for p in ((fingerprint or {}).get("pinned_pages") or []) if isinstance(p, int) and 1 <= p <= total_pages}
    emit_extraction_progress(on_progress, {
        "stage": "scanning_pages",
        "stage_label": f"Visual page scout across {len(chunks)} chunk(s) of {total_pages} pages...",
        "progress_pct": 18, "pages_total": total_pages,
    })
    if len(chunks) <= 1:
        for idx, chunk in enumerate(chunks):
            _raise_if_cancelled(cancel_check)
            for entry in _classify_visual_triage_chunk(
                chunk, page_texts=page_texts, filename=filename, slot=slot, total_pages=total_pages, actor_user_id=actor_user_id, telemetry=tel_log,
            ):
                classified[entry["page_number"]] = entry
    else:
        import threading
        tel_lock = threading.Lock()

        def _run_chunk(ch: list[tuple[int, str]]) -> list[dict[str, Any]]:
            _raise_if_cancelled(cancel_check)
            local_tel: list[dict[str, Any]] = []
            res = _classify_visual_triage_chunk(
                ch, page_texts=page_texts, filename=filename, slot=slot, total_pages=total_pages, actor_user_id=actor_user_id, telemetry=local_tel,
            )
            with tel_lock:
                tel_log.extend(local_tel)
            return res

        with ThreadPoolExecutor(max_workers=min(3, len(chunks))) as pool:
            for done_idx, entries in enumerate(pool.map(_run_chunk, chunks), start=1):
                _raise_if_cancelled(cancel_check)
                for entry in entries:
                    classified[entry["page_number"]] = entry
                emit_extraction_progress(on_progress, {
                    "stage": "scanning_pages",
                    "stage_label": f"Scouted {done_idx}/{len(chunks)} page batches...",
                    "progress_pct": 18 + int(22 * (done_idx / max(1, len(chunks)))), "pages_total": total_pages,
                })

    if not classified:
        fb_pages = sorted(set(list(range(1, min(total_pages, 10) + 1)) + [max(1, total_pages - 1), total_pages]) | pins)
        op, sk = _enforce_partition(total_pages, fb_pages, [], beyond_reason="Fallback skipped page")
        return {"total_pages": total_pages, "operative_pages": op, "skipped_boilerplate": sk, "page_roles": {p: "unknown" for p in op}, "needs_triage": True, "triage_bypassed": False}
    operative, skipped = _partition_triaged_pages(scan_limit, total_pages, classified, pinned_pages=pins)
    page_roles = {p: str((classified.get(p) or {}).get("page_type") or "unknown").strip().lower() for p in operative}
    return {"total_pages": total_pages, "operative_pages": operative, "skipped_boilerplate": skipped, "page_roles": page_roles, "needs_triage": True, "triage_bypassed": False}
