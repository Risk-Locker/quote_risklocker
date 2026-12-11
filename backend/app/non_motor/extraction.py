"""Isolated 2-Pass Pure Gemini Image Vision extraction for ~300 Non-Motor PDF types.

Strictly isolated from Motor (`app.extraction`, `app.models.tables`, `app.db.session`).
Uses the shared 2D AI Fleet Gateway (`purpose='non_motor_extraction'`) so dedicated
`non_motor_only` API keys are isolated automatically from Motor and Copilot.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
import re
import time
from typing import Any, Callable

import fitz

from app.services.ai_fleet_gateway import get_fleet_gateway
from app.services.gemini_account_service import get_key_pool

logger = logging.getLogger(__name__)

TRIAGE_BATCH_SIZE = 16
OPERATIVE_BATCH_SIZE = 6
MAX_TRIAGE_PAGES = 60
MAX_DIRECT_PAGES = 32

SLOT_LABELS: dict[str, str] = {
    "existing_policy": "Existing Policy",
    "renewal_quotation": "Renewal Quotation",
    "renewal_policy": "Renewal Policy",
}


def get_non_motor_ai_status() -> dict[str, Any]:
    """Inspect active AI Fleet accounts for Non-Motor availability without importing Motor DB models."""
    pool = get_key_pool()
    try:
        pool.sync_accounts()
    except Exception:
        pass

    healthy = [
        acc
        for acc in pool.get_accounts()
        if not acc.is_paused and acc.status not in ("denied", "invalid_key")
    ]
    dedicated = [acc for acc in healthy if (getattr(acc, "workload_scope", "all") or "all") == "non_motor_only"]
    shared = [acc for acc in healthy if (getattr(acc, "workload_scope", "all") or "all") == "all"]

    mode = "dedicated" if dedicated else ("shared_fallback" if shared else "unconfigured")
    return {
        "ai_ready": bool(dedicated or shared),
        "mode": mode,
        "dedicated_keys_count": len(dedicated),
        "shared_fallback_keys_count": len(shared),
        "key_labels": [acc.label for acc in (dedicated or shared)],
    }


def parse_decimal_amount(value: Any) -> Decimal | None:
    """Parse a currency string (e.g. 'RM 46,400.00', 'MYR 91.00') into a clean Decimal or None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    text = str(value).strip()
    if not text:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", text.replace(",", ""))
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _extract_json_from_gemini_response(data: dict[str, Any]) -> dict[str, Any] | None:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    raw_text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
    if not raw_text:
        return None
    if raw_text.startswith("```"):
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text, flags=re.IGNORECASE)
        raw_text = re.sub(r"\s*```$", "", raw_text)
    try:
        parsed = json.loads(raw_text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


def _emit_progress(on_progress: Callable[[dict[str, Any]], None] | None, **fields: Any) -> None:
    if not callable(on_progress):
        return
    try:
        on_progress(fields)
    except Exception:
        logger.debug("Ignoring progress callback failure", exc_info=True)


def _triage_pdf_pages(
    doc: fitz.Document,
    *,
    filename: str,
    slot: str,
    total_pages: int,
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[list[int], list[dict[str, Any]]]:
    """Pass 1: Classify pages at thumbnail resolution to isolate operative schedule pages from boilerplate."""
    scan_limit = min(total_pages, MAX_TRIAGE_PAGES)
    thumbs: list[tuple[int, str]] = []
    matrix = fitz.Matrix(0.75, 0.75)
    for idx in range(scan_limit):
        pix = doc[idx].get_pixmap(matrix=matrix, alpha=False)
        thumbs.append((idx + 1, base64.b64encode(pix.tobytes("jpeg", jpg_quality=65)).decode("ascii")))

    gateway = get_fleet_gateway()
    classified: dict[int, dict[str, Any]] = {}
    triage_chunks = [thumbs[i : i + TRIAGE_BATCH_SIZE] for i in range(0, len(thumbs), TRIAGE_BATCH_SIZE)]

    for chunk_idx, chunk in enumerate(triage_chunks):
        p_start, p_end = chunk[0][0], chunk[-1][0]
        _emit_progress(
            on_progress,
            stage="scanning_pages",
            stage_label=f"Scanning pages {p_start}–{p_end} of {total_pages} to skip boilerplate...",
            progress_pct=22 + int(18 * (chunk_idx / max(1, len(triage_chunks)))),
            pages_total=total_pages,
        )
        prompt = (
            f"You are triaging pages {p_start}-{p_end} of a {total_pages}-page commercial Non-Motor insurance PDF ({filename}, {SLOT_LABELS.get(slot, slot)}).\n"
            f"Classify EVERY page image into one `page_type`:\n"
            f"- `operative_schedule`: policy schedule header, insured, period, sums insured, limits\n"
            f"- `risk_and_items`: locations, asset/item tables, census, vehicle/project specs\n"
            f"- `perils_or_checkbox_grid`: peril menus, tick/checkbox grids, extensions tables\n"
            f"- `premium_and_invoice`: premium breakdown, e-Invoice, tax, stamp duty, debit/credit note\n"
            f"- `clauses_and_warranties`: list of clauses, endorsements, warranties, exclusions, subjectivities\n"
            f"- `cover_letter_or_signature`: cover letter, signature page, PIDM notice\n"
            f"- `generic_boilerplate_wording`: standard multi-page policy jacket wording/definitions/statutory clauses with NO deal-specific numbers or schedule selections\n"
            f'Return JSON: {{"pages": [{{"page_number": int, "page_type": string, "brief_label": string}}]}}'
        )
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for p_num, b64_img in chunk:
            parts.append({"text": f"[Page {p_num}]"})
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})

        try:
            res = gateway.execute_gemini_request(
                payload={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                },
                purpose="non_motor_extraction",
                filename=filename,
                actor_user_id=actor_user_id,
                timeout_seconds=45.0,
                max_attempts=3,
                max_wait_seconds=90.0,
                telemetry_log=telemetry,
                parse_fn=_extract_json_from_gemini_response,
            )
        except Exception as exc:
            logger.warning("Triage chunk %s-%s failed (%s); keeping pages safe.", p_start, p_end, exc)
            continue

        for entry in (res or {}).get("pages") or []:
            if isinstance(entry, dict) and isinstance(entry.get("page_number"), int):
                classified[entry["page_number"]] = entry

    if not classified:
        return list(range(1, min(total_pages, MAX_DIRECT_PAGES) + 1)), []

    operative_pages: list[int] = []
    skipped_boilerplate: list[dict[str, Any]] = []
    for p_num in range(1, scan_limit + 1):
        info = classified.get(p_num) or {}
        p_type = str(info.get("page_type") or "").strip().lower()
        # Safety invariant: always keep first 4 pages so schedules/headers are never missed
        if p_num <= 4 or p_type != "generic_boilerplate_wording":
            operative_pages.append(p_num)
        else:
            skipped_boilerplate.append(
                {
                    "page_number": p_num,
                    "brief_label": str(info.get("brief_label") or "Standard policy wording boilerplate"),
                }
            )

    if not operative_pages:
        operative_pages = list(range(1, min(total_pages, MAX_DIRECT_PAGES) + 1))

    return operative_pages[:MAX_DIRECT_PAGES], skipped_boilerplate


def _build_batch_prompt(filename: str, slot: str, page_numbers: list[int], total_pages: int) -> str:
    slot_label = SLOT_LABELS.get(slot, slot)
    pages_str = ", ".join(str(p) for p in page_numbers)
    return (
        f"You are a senior Malaysian commercial Non-Motor insurance analyst extracting deal-critical truth from any commercial class\n"
        f"(Fire/Property, Public Liability, CAR/Engineering, Marine, Group Medical/PA, Workmen's Comp, Fidelity, Money, Burglary, Machinery, Cyber, PI, D&O, or Combined Packages).\n"
        f"Document role: {slot_label} | File: {filename} | Reading pages [{pages_str}] of {total_pages}.\n"
        f"Each image is prefixed with its exact [Page N of {total_pages}] label.\n\n"
        f"STRICT EXTRACTION RULES:\n"
        f"1. UNIVERSAL CORE + ADAPTIVE SECTIONS: Extract common header/pricing fields into `policy_summary` & `premium_breakdown`, AND put any class-specific schedules (e.g. Liability AOA/AOP limits, Retroactive Date, Maintenance Period, Medical Headcount/Plan Tiers, Marine Voyage/Conveyance, Machinery Specs) into `dynamic_sections` so nothing important is lost.\n"
        f"2. MULTI-LOCATION SUPPORT: If multiple risk addresses/premises/sites appear, list all of them in `locations_and_risks`.\n"
        f"3. CHECKBOX PERIL GRIDS: Visually inspect checkboxes ([x] / [✓] vs blank [ ]). Extract ONLY ticked/checked rows into `perils_covered` and ONLY excesses attached to ticked rows into `excesses_and_deductibles`. Strictly ignore unchecked rows.\n"
        f"4. CLAUSES, WARRANTIES, EXCLUSIONS & SUBJECTIVITIES: Classify every operative endorsement/clause/warranty/extension/exclusion/subjectivity accurately by its real legal meaning (never guess from code letters alone), preserving inline sub-limits or '*where applicable' notes in `sub_limit_or_note`.\n"
        f"5. MISSING / NOT FOUND / UNCLEAR AUDIT: List important expected fields for this policy class that are NOT printed in these pages under `not_found_or_missing`, and any blurry/ambiguous values under `uncertain_or_low_clarity`.\n"
        f"6. ZERO HALLUCINATION: Never invent numbers or clauses. Preserve exact currency prefixes (RM / MYR / USD) and exact page_number citations.\n\n"
        f"Return a single strict JSON object:\n"
        f"{{\n"
        f'  "policy_summary": {{\n'
        f'    "insurer": string|null,\n'
        f'    "policy_or_quote_no": string|null,\n'
        f'    "document_type": string|null,\n'
        f'    "date_of_issue": string|null,\n'
        f'    "account_code": string|null,\n'
        f'    "product_code": string|null,\n'
        f'    "invoice_no": string|null,\n'
        f'    "replacing_policy_no": string|null,\n'
        f'    "insured_name": string|null,\n'
        f'    "insured_brn": string|null,\n'
        f'    "correspondence_address": string|null,\n'
        f'    "interested_parties": string|null,\n'
        f'    "policy_class": string|null,\n'
        f'    "scope_of_cover": string|null,\n'
        f'    "location_no": string|null,\n'
        f'    "risk_location": string|null,\n'
        f'    "construction_class": string|null,\n'
        f'    "occupied_as": string|null,\n'
        f'    "piam_code": string|null,\n'
        f'    "tariff_group": string|null,\n'
        f'    "basic_rate": string|null,\n'
        f'    "period_from": string|null,\n'
        f'    "period_to": string|null,\n'
        f'    "currency": string|null,\n'
        f'    "total_sum_insured": string|null,\n'
        f'    "total_payable": string|null,\n'
        f'    "source_pages": [int]\n'
        f"  }},\n"
        f'  "locations_and_risks": [\n'
        f'    {{"location_no": string|null, "address_or_site": string, "occupancy_or_business": string|null, "construction_or_spec": string|null, "codes_or_rates": string|null, "key_attributes": [{{"label": string, "value": string}}], "page_number": int}}\n'
        f"  ],\n"
        f'  "dynamic_sections": [\n'
        f'    {{"section_title": string, "rows": [{{"label": string, "value": string, "page_number": int}}]}}\n'
        f"  ],\n"
        f'  "coverage_items": [\n'
        f'    {{"item_no": string|null, "title": string, "description": string|null, "sum_insured": string|null, "rate": string|null, "premium": string|null, "basis": string|null, "page_number": int}}\n'
        f"  ],\n"
        f'  "perils_covered": [\n'
        f'    {{"code": string|null, "title": string, "excess_note": string|null, "page_number": int}}\n'
        f"  ],\n"
        f'  "premium_breakdown": {{\n'
        f'    "basic_premium": string|null,\n'
        f'    "extensions_total": string|null,\n'
        f'    "discount_or_loading": string|null,\n'
        f'    "gross_premium": string|null,\n'
        f'    "service_tax_pct": string|null,\n'
        f'    "service_tax_amount": string|null,\n'
        f'    "stamp_duty": string|null,\n'
        f'    "adjustment_amount": string|null,\n'
        f'    "total_payable": string|null,\n'
        f'    "page_number": int|null\n'
        f"  }},\n"
        f'  "excesses_and_deductibles": [\n'
        f'    {{"title": string, "amount_or_formula": string, "applies_to": string|null, "page_number": int}}\n'
        f"  ],\n"
        f'  "clauses_and_warranties": [\n'
        f'    {{"code": string|null, "title": string, "category": "warranty"|"clause"|"endorsement"|"extension"|"exclusion"|"subjectivity"|"peril", "sub_limit_or_note": string|null, "summary": string, "page_number": int}}\n'
        f"  ],\n"
        f'  "not_found_or_missing": [\n'
        f'    {{"field_or_item": string, "reason": string}}\n'
        f"  ],\n"
        f'  "uncertain_or_low_clarity": [\n'
        f'    {{"item": string, "note": string, "page_number": int|null}}\n'
        f"  ],\n"
        f'  "key_highlights": [string],\n'
        f'  "page_index": [\n'
        f'    {{"page_number": int, "page_type": string, "brief_label": string}}\n'
        f"  ]\n"
        f"}}"
    )


def _normalize_clause_category(title: str, raw_category: str | None) -> str:
    cat_low = (raw_category or "").strip().lower()
    if cat_low in ("warranty", "clause", "endorsement", "extension", "exclusion", "subjectivity", "peril"):
        return cat_low
    t_low = (title or "").strip().lower()
    if "warranty" in t_low:
        return "warranty"
    if "exclusion" in t_low:
        return "exclusion"
    if "extension" in t_low:
        return "extension"
    if "subjectivity" in t_low:
        return "subjectivity"
    if "endorsement" in t_low:
        return "endorsement"
    return "clause"


def _merge_batch_results(batches: list[dict[str, Any]]) -> dict[str, Any]:
    summary_keys = (
        "insurer",
        "policy_or_quote_no",
        "document_type",
        "date_of_issue",
        "account_code",
        "product_code",
        "invoice_no",
        "replacing_policy_no",
        "insured_name",
        "insured_brn",
        "correspondence_address",
        "interested_parties",
        "policy_class",
        "scope_of_cover",
        "location_no",
        "risk_location",
        "construction_class",
        "occupied_as",
        "piam_code",
        "tariff_group",
        "basic_rate",
        "period_from",
        "period_to",
        "currency",
        "total_sum_insured",
        "total_payable",
    )
    merged_summary: dict[str, Any] = {k: None for k in summary_keys}
    source_pages: set[int] = set()

    premium_keys = (
        "basic_premium",
        "extensions_total",
        "discount_or_loading",
        "gross_premium",
        "service_tax_pct",
        "service_tax_amount",
        "stamp_duty",
        "adjustment_amount",
        "total_payable",
        "page_number",
    )
    merged_premium: dict[str, Any] = {k: None for k in premium_keys}

    locations: list[dict[str, Any]] = []
    dynamic_sections_map: dict[str, list[dict[str, Any]]] = {}
    coverage_items: list[dict[str, Any]] = []
    perils_covered: list[dict[str, Any]] = []
    excesses: list[dict[str, Any]] = []
    clauses: list[dict[str, Any]] = []
    not_found: list[dict[str, Any]] = []
    uncertain: list[dict[str, Any]] = []
    highlights: list[str] = []
    page_index: list[dict[str, Any]] = []

    seen_locs: set[tuple[str, str]] = set()
    seen_dyn_rows: dict[str, set[tuple[str, str]]] = {}
    seen_cov: set[tuple[str, str, int | None]] = set()
    seen_perils: set[tuple[str, str]] = set()
    seen_exc: set[tuple[str, str]] = set()
    seen_clauses: set[tuple[str, str, str]] = set()
    seen_nf: set[str] = set()
    seen_uncertain: set[tuple[str, int | None]] = set()
    seen_highlights: set[str] = set()

    for batch in batches:
        ps = batch.get("policy_summary") or {}
        if isinstance(ps, dict):
            for key in summary_keys:
                val = ps.get(key)
                if val not in (None, "", "null"):
                    if merged_summary[key] in (None, "", "null"):
                        merged_summary[key] = val
                    elif key in ("total_payable", "invoice_no", "gross_premium") and ps.get("invoice_no"):
                        # Operative invoice page takes priority over cover letter/summary
                        merged_summary[key] = val
            for p in ps.get("source_pages") or []:
                if isinstance(p, int):
                    source_pages.add(p)

        for loc in batch.get("locations_and_risks") or []:
            if not isinstance(loc, dict) or not loc.get("address_or_site"):
                continue
            lk = (str(loc.get("location_no") or "").strip(), str(loc.get("address_or_site") or "").strip().lower())
            if lk not in seen_locs:
                seen_locs.add(lk)
                locations.append(loc)

        for sec in batch.get("dynamic_sections") or []:
            if not isinstance(sec, dict) or not sec.get("section_title"):
                continue
            sec_title = str(sec.get("section_title")).strip()
            bucket_rows = dynamic_sections_map.setdefault(sec_title, [])
            seen_r = seen_dyn_rows.setdefault(sec_title, set())
            for r in sec.get("rows") or []:
                if not isinstance(r, dict) or not r.get("label"):
                    continue
                rk = (str(r.get("label")).strip().lower(), str(r.get("value") or "").strip().lower())
                if rk not in seen_r:
                    seen_r.add(rk)
                    bucket_rows.append(r)

        pb = batch.get("premium_breakdown") or {}
        if isinstance(pb, dict):
            for key in premium_keys:
                val = pb.get(key)
                if merged_premium[key] in (None, "", "null") and val not in (None, "", "null"):
                    merged_premium[key] = val

        for item in batch.get("coverage_items") or []:
            if not isinstance(item, dict) or not item.get("title"):
                continue
            dedup_k = (str(item.get("title") or "").strip().lower(), str(item.get("sum_insured") or "").strip(), item.get("page_number"))
            if dedup_k not in seen_cov:
                seen_cov.add(dedup_k)
                coverage_items.append(item)

        for peril in batch.get("perils_covered") or []:
            if not isinstance(peril, dict) or not peril.get("title"):
                continue
            p_code = str(peril.get("code") or "").strip().upper()
            p_title = str(peril.get("title") or "").strip()
            dedup_k = (p_code, p_title.lower())
            if dedup_k not in seen_perils:
                seen_perils.add(dedup_k)
                perils_covered.append(
                    {
                        "code": p_code or None,
                        "title": p_title,
                        "excess_note": peril.get("excess_note"),
                        "page_number": peril.get("page_number"),
                    }
                )

        for exc in batch.get("excesses_and_deductibles") or []:
            if not isinstance(exc, dict) or not exc.get("title"):
                continue
            dedup_k = (str(exc.get("title") or "").strip().lower(), str(exc.get("amount_or_formula") or "").strip().lower())
            if dedup_k not in seen_exc:
                seen_exc.add(dedup_k)
                excesses.append(exc)

        for cl in batch.get("clauses_and_warranties") or []:
            if not isinstance(cl, dict) or not cl.get("title"):
                continue
            c_code = str(cl.get("code") or "").strip().upper() or None
            c_title = str(cl.get("title") or "").strip()
            norm_cat = _normalize_clause_category(c_title, cl.get("category"))
            if norm_cat == "peril":
                p_dedup = (c_code or "", c_title.lower())
                if p_dedup not in seen_perils:
                    seen_perils.add(p_dedup)
                    perils_covered.append(
                        {
                            "code": c_code,
                            "title": c_title,
                            "excess_note": cl.get("sub_limit_or_note") or None,
                            "page_number": cl.get("page_number"),
                        }
                    )
                continue

            dedup_k = ((c_code or "").lower(), c_title.lower(), norm_cat)
            if dedup_k not in seen_clauses:
                seen_clauses.add(dedup_k)
                clauses.append(
                    {
                        "code": c_code,
                        "title": c_title,
                        "category": norm_cat,
                        "sub_limit_or_note": cl.get("sub_limit_or_note"),
                        "summary": cl.get("summary"),
                        "page_number": cl.get("page_number"),
                    }
                )

        for nf in batch.get("not_found_or_missing") or []:
            if not isinstance(nf, dict) or not nf.get("field_or_item"):
                continue
            fk = str(nf.get("field_or_item")).strip().lower()
            if fk not in seen_nf:
                seen_nf.add(fk)
                not_found.append(
                    {
                        "field_or_item": str(nf.get("field_or_item")).strip(),
                        "reason": str(nf.get("reason") or "Not stated in document").strip(),
                    }
                )

        for unc in batch.get("uncertain_or_low_clarity") or []:
            if not isinstance(unc, dict) or not unc.get("item"):
                continue
            uk = (str(unc.get("item")).strip().lower(), unc.get("page_number"))
            if uk not in seen_uncertain:
                seen_uncertain.add(uk)
                uncertain.append(unc)

        for hl in batch.get("key_highlights") or []:
            s = str(hl or "").strip()
            if s and s.lower() not in seen_highlights:
                seen_highlights.add(s.lower())
                highlights.append(s)

        for pi in batch.get("page_index") or []:
            if isinstance(pi, dict) and pi.get("page_number") is not None:
                page_index.append(pi)

    merged_summary["source_pages"] = sorted(source_pages)
    if not merged_summary.get("total_payable") and merged_premium.get("total_payable"):
        merged_summary["total_payable"] = merged_premium["total_payable"]

    # Deterministic check for key missing universal fields
    if not merged_summary.get("insured_brn") and "insured brn" not in seen_nf and "brn" not in seen_nf:
        not_found.append({"field_or_item": "Insured Registration / BRN", "reason": "Not printed on document schedule"})
    if not excesses and not any("excess" in k or "deductible" in k for k in seen_nf):
        not_found.append({"field_or_item": "Excess / Deductible Schedule", "reason": "No standalone excess table printed on extracted pages"})

    # Pure Decimal math verification on premium_breakdown
    gross = parse_decimal_amount(merged_premium.get("gross_premium"))
    sst = parse_decimal_amount(merged_premium.get("service_tax_amount")) or Decimal("0.00")
    stamp = parse_decimal_amount(merged_premium.get("stamp_duty")) or Decimal("0.00")
    adj = parse_decimal_amount(merged_premium.get("adjustment_amount")) or Decimal("0.00")
    total = parse_decimal_amount(merged_premium.get("total_payable"))
    math_verified = False
    if gross is not None and total is not None:
        expected = (gross + sst + stamp + adj).quantize(Decimal("0.01"))
        actual = total.quantize(Decimal("0.01"))
        diff = abs(expected - actual)
        math_verified = diff <= Decimal("0.05")
        merged_premium["math_check_note"] = (
            f"Verified ({expected:,.2f} vs {actual:,.2f})"
            if math_verified
            else f"Difference detected: Gross + Tax + Stamp + Adj = {expected:,.2f} vs Total {actual:,.2f}"
        )
        if not math_verified:
            uncertain.append(
                {
                    "item": "Premium & Tax Total Reconciliation",
                    "note": merged_premium["math_check_note"],
                    "page_number": merged_premium.get("page_number"),
                }
            )
    else:
        merged_premium["math_check_note"] = "Partial premium breakdown (manual check recommended)"

    dynamic_sections = [
        {"section_title": title, "rows": rows}
        for title, rows in dynamic_sections_map.items()
        if rows
    ]
    page_index.sort(key=lambda x: int(x.get("page_number") or 0))
    return {
        "policy_summary": merged_summary,
        "locations_and_risks": locations,
        "dynamic_sections": dynamic_sections,
        "coverage_items": coverage_items,
        "perils_covered": perils_covered,
        "premium_breakdown": merged_premium,
        "excesses_and_deductibles": excesses,
        "clauses_and_warranties": clauses,
        "not_found_or_missing": not_found,
        "uncertain_or_low_clarity": uncertain,
        "key_highlights": highlights,
        "page_index": page_index,
        "_math_verified": math_verified,
    }


def extract_non_motor_pdf_with_vision(
    pdf_bytes: bytes,
    *,
    filename: str,
    slot: str,
    actor_user_id: str | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """2-Pass Pure Gemini Image Vision extraction: Pass 1 triage -> Pass 2 high-DPI operative read."""
    started_mono = time.monotonic()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    gateway = get_fleet_gateway()
    telemetry: list[dict[str, Any]] = []
    skipped_boilerplate: list[dict[str, Any]] = []
    page_images_b64: list[tuple[int, str]] = []

    try:
        total_pages = doc.page_count
        if total_pages < 1:
            raise ValueError("PDF contains zero readable pages for Vision extraction.")

        _emit_progress(
            on_progress,
            stage="scanning_pages",
            stage_label=f"Scanning {total_pages} pages to identify policy schedules...",
            progress_pct=20,
            pages_total=total_pages,
        )

        if total_pages > 8:
            operative_page_nums, skipped_boilerplate = _triage_pdf_pages(
                doc,
                filename=filename,
                slot=slot,
                total_pages=total_pages,
                actor_user_id=actor_user_id,
                telemetry=telemetry,
                on_progress=on_progress,
            )
        else:
            operative_page_nums = list(range(1, total_pages + 1))

        _emit_progress(
            on_progress,
            stage="rendering_pages",
            stage_label=f"Preparing {len(operative_page_nums)} key pages in high clarity...",
            progress_pct=46,
            pages_total=total_pages,
            pages_selected=len(operative_page_nums),
        )

        matrix = fitz.Matrix(2.0, 2.0)
        for p_num in operative_page_nums:
            pix = doc[p_num - 1].get_pixmap(matrix=matrix, alpha=False)
            jpeg_bytes = pix.tobytes("jpeg", jpg_quality=85)
            page_images_b64.append((p_num, base64.b64encode(jpeg_bytes).decode("ascii")))
    finally:
        doc.close()

    operative_chunks = [
        page_images_b64[i : i + OPERATIVE_BATCH_SIZE]
        for i in range(0, len(page_images_b64), OPERATIVE_BATCH_SIZE)
    ]
    total_batches = len(operative_chunks)
    batch_results: list[dict[str, Any]] = []
    for batch_idx, chunk in enumerate(operative_chunks):
        p_nums = [p for p, _ in chunk]
        _emit_progress(
            on_progress,
            stage="extracting_details",
            stage_label=f"Extracting pages {p_nums[0]}–{p_nums[-1]} (batch {batch_idx + 1} of {total_batches})...",
            progress_pct=52 + int(36 * (batch_idx / max(1, total_batches))),
            pages_total=total_pages,
            pages_selected=len(page_images_b64),
            batches_done=batch_idx,
            batches_total=total_batches,
        )
        parts: list[dict[str, Any]] = [
            {"text": _build_batch_prompt(filename, slot, p_nums, total_pages)}
        ]
        for page_num, b64_img in chunk:
            parts.append({"text": f"[Page {page_num} of {total_pages}]"})
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})

        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        parsed = gateway.execute_gemini_request(
            payload=payload,
            purpose="non_motor_extraction",
            filename=filename,
            actor_user_id=actor_user_id,
            timeout_seconds=75.0,
            max_attempts=4,
            max_wait_seconds=120.0,
            telemetry_log=telemetry,
            parse_fn=_extract_json_from_gemini_response,
        )
        if isinstance(parsed, dict):
            batch_results.append(parsed)

    if not batch_results:
        raise RuntimeError("AI Vision extraction returned no structured JSON payload.")

    _emit_progress(
        on_progress,
        stage="checking_totals",
        stage_label="Checking premiums, taxes & organizing clauses...",
        progress_pct=93,
        pages_total=total_pages,
        pages_selected=len(page_images_b64),
        batches_done=total_batches,
        batches_total=total_batches,
    )

    merged = _merge_batch_results(batch_results)
    math_verified = bool(merged.pop("_math_verified", False))
    models_used = sorted({str(t.get("model") or "") for t in telemetry if t.get("model")})
    total_tokens = sum(int(t.get("total_tokens") or 0) for t in telemetry)
    duration_seconds = round(time.monotonic() - started_mono, 1)

    meta = {
        "schema_version": "nm_v3",
        "extracted_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": duration_seconds,
        "total_pages": total_pages,
        "pages_scanned": len(page_images_b64),
        "skipped_boilerplate_pages": skipped_boilerplate,
        "batches_processed": len(batch_results),
        "models_used": models_used,
        "total_tokens": total_tokens,
        "math_verified": math_verified,
    }
    return merged, meta
