"""Focused prompt builders & instructions for Non-Motor hybrid extraction passes (zero regex)."""

from __future__ import annotations

import json
from typing import Any

SLOT_LABELS: dict[str, str] = {
    "existing_policy": "Existing Policy",
    "renewal_quotation": "Renewal Quotation",
    "renewal_policy": "Renewal Policy",
}

SYSTEM_INSTRUCTION = (
    "You are an elite Malaysian commercial insurance underwriter & financial auditor. "
    "Always inspect BOTH the rendered page images AND the extracted page text/tables.\n"
    "STRICT RULES:\n"
    "1. PHYSICAL PAGE CITATION: Always cite the 1-based physical page number from the `=== PHYSICAL PAGE N OF M ===` header above each page. NEVER cite printed footers like 'Page 1 of 4'.\n"
    "2. VERBATIM EVIDENCE: For every extracted field or item, include a short verbatim `evidence_quote` copied directly from the page so it can be verified.\n"
    "3. STRICT JSON & NULLS: Return only valid JSON matching the requested keys. Never guess or invent missing data — use `null`."
)


def _page_map_note(batch_pages: list[int], total_pages: int) -> str:
    return ", ".join(f"Physical p.{p}" for p in batch_pages) + f" (of {total_pages} total)"


def build_blueprint_prompt_block(
    blueprint: dict[str, Any] | None,
    learned_patterns: list[dict[str, Any]] | None = None,
    insurer_profile: dict[str, Any] | None = None,
    fingerprint: dict[str, Any] | None = None,
) -> str:
    """Build dynamic class-scoped Studio blueprint instructions for Gemini extraction passes."""
    parts: list[str] = []
    if blueprint and blueprint.get("classes"):
        cls_names = ", ".join(str(c.get("name") or c.get("slug")) for c in blueprint["classes"])
        slugs = {str(c.get("slug") or "") for c in blueprint["classes"]}
        parts.append(f"ACTIVE INSURANCE CLASS TEMPLATE: {cls_names}")
        if "fire" not in slugs:
            parts.append("STRICT CLASS ISOLATION: This is NOT a Fire policy. Do NOT invent or populate Fire-only fields (`piam_code`, `construction_class`).")
        parts.append("REQUIRED TEMPLATE ROWS (extract class-specific/custom keys into `custom_fields` + `field_evidence`):")
        for sec in blueprint.get("sections") or []:
            row_lines = []
            for r in (sec.get("rows") or [])[:25]:
                hint = str(r.get("ai_extraction_hint") or "").strip()
                tag = " [MUST-CHECK]" if r.get("is_must_check") else ""
                row_lines.append(f"  - `{r['field_key']}` ({r['label']}, {r.get('value_type', 'text')}){tag}" + (f": {hint}" if hint else ""))
            if row_lines:
                parts.append(f"Section [{sec.get('title')}]:\n" + "\n".join(row_lines))
    if insurer_profile and insurer_profile.get("layout_notes"):
        parts.append(f"INSURER LAYOUT NOTE ({insurer_profile.get('name')}): {insurer_profile['layout_notes']}")
    if fingerprint and (
        fingerprint.get("selected_sections")
        or fingerprint.get("excluded_sections")
        or fingerprint.get("qbe_selected_sections")
        or fingerprint.get("qbe_excluded_sections")
    ):
        sel = ", ".join(fingerprint.get("selected_sections") or fingerprint.get("qbe_selected_sections") or []) or "none detected"
        exc = ", ".join(fingerprint.get("excluded_sections") or fingerprint.get("qbe_excluded_sections") or []) or "none"
        parts.append(f"SELECTED / EXCLUDED COVER SECTIONS: Extract ONLY selected/covered sections ({sel}). STRICTLY IGNORE excluded/unselected sections ({exc}).")
    approved = [p for p in (learned_patterns or []) if isinstance(p, dict) and p.get("instruction")]
    if approved:
        correction_lines: list[str] = []
        hint_lines: list[str] = []
        for p in approved[:10]:
            ev = p.get("sample_evidence") if isinstance(p.get("sample_evidence"), dict) else {}
            if p.get("pattern_type") == "correction_example" and ev.get("human_after"):
                fk = p.get("field_key") or "field"
                before = ev.get("ai_before") or "(empty)"
                after = ev.get("human_after")
                snip = str(ev.get("pdf_snippet") or "").strip()[:160]
                snip_part = f" | Near: \"{snip}\"" if snip else ""
                correction_lines.append(f"  - `{fk}`: WRONG `{before}` -> RIGHT `{after}`{snip_part}. {p['instruction']}")
            else:
                hint_lines.append(f"  - {p.get('title') or 'Hint'}: {p['instruction']}")
        if correction_lines:
            parts.append("LEARNED CORRECTIONS FOR THIS LAYOUT:\n" + "\n".join(correction_lines))
        if hint_lines:
            parts.append("APPROVED INSURER/CLASS READING HINTS:\n" + "\n".join(hint_lines))
    return "\n".join(parts).strip()


def build_core_risk_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str, blueprint_context: str = "") -> str:
    """Pass A: Policy identity, period, parties, risk location, endorsements, custom_fields, and page logs."""
    slot_label = SLOT_LABELS.get(slot, slot)
    bp_note = f"\n{blueprint_context}\n" if blueprint_context else ""
    return (
        f"TASK (Pass A - Core Policy, Risk & Endorsements) for `{filename}` ({slot_label}) covering [{_page_map_note(batch_pages, total_pages)}].\n"
        f"{bp_note}"
        "RULES:\n"
        "1. RENEWAL PERIOD: For a Renewal Quotation, extract the NEW / PROPOSED renewal Period of Insurance (`period_from`, `period_to`), NEVER the expiring prior policy period.\n"
        "2. ENDORSEMENT SCHEDULE PRECEDENCE: Insurers frequently prepend the latest Endorsement Schedule (`*001`, `*002`, 'THE FOLLOWING AMENDMENT MADE INTO POLICY') at Physical Page 1 ahead of the older Base Policy Schedule on later pages. Record every endorsement in `endorsements` chronologically and ALWAYS use the AMENDED / REVISED value (`insured_name`, `total_sum_insured`, `risk_location`, plots, `interested_parties`) in `policy_summary`.\n"
        "3. INSURED VS INTERESTED PARTIES: Keep `insured_name` clean. When the Insured header states `<Company> AS MORTGAGOR AND VARIOUS FINANCIAL INSTITUTION AS MORTGAGEES F.T.R.R. & I.` (or similar), keep that full mortgagor/company header as `insured_name` — NEVER replace it with a single Mortgagee bank name from a later page. Place separate bank/mortgagee/chargee/leasing lists in `interested_parties`.\n"
        "4. CORE FIELDS: Populate ALL of these in `policy_summary` whenever printed on these pages (use `null` only if truly absent): "
        "`insured_name`, `insured_brn`, `correspondence_address`, `interested_parties`, `period_from`, `period_to`, "
        "`insurer`, `policy_or_quote_no`, `document_type`, `date_of_issue`, `invoice_no`, `replacing_policy_no`, "
        "`policy_class`, `scope_of_cover`, `location_no`, `risk_location`, `construction_class`, `occupied_as`, "
        "`piam_code`, `tariff_group`, `basic_rate`, `currency`, `total_sum_insured`, `total_payable`. "
        "Format all money fields as 2-decimal strings (e.g. \"1,000,000.00\", \"690.40\"), never bare numbers.\n"
        "5. `custom_fields`: Extract every class-specific / template row key listed above into `custom_fields: {field_key: value}`.\n"
        "6. `field_evidence`: Map each populated `policy_summary` or `custom_fields` key to `{page_number: int, evidence_quote: string}`.\n"
        "7. `page_logs`: Emit one entry per Physical page shown above (`page_number`, `page_role`, `detected_summary`, `items_found`).\n\n"
        'Return strict JSON: {"policy_summary": {"insured_name": string|null, "insured_brn": string|null, "correspondence_address": string|null, '
        '"interested_parties": string|null, "period_from": string|null, "period_to": string|null, "insurer": string|null, '
        '"policy_or_quote_no": string|null, "document_type": string|null, "date_of_issue": string|null, "invoice_no": string|null, '
        '"replacing_policy_no": string|null, "policy_class": string|null, "scope_of_cover": string|null, "location_no": string|null, '
        '"risk_location": string|null, "construction_class": string|null, "occupied_as": string|null, "piam_code": string|null, '
        '"tariff_group": string|null, "basic_rate": string|null, "currency": string|null, "total_sum_insured": string|null, '
        '"total_payable": string|null}, "custom_fields": {...}, "field_evidence": {field_key: {"page_number": int, "evidence_quote": string}}, '
        '"locations_and_risks": [{"location_no": string|null, "address_or_site": string, "occupancy_or_business": string|null, "construction_or_spec": string|null, "codes_or_rates": string|null, "evidence_quote": string, "page_number": int}], '
        '"endorsements": [{"endorsement_no": string|null, "effective_date": string|null, "additional_or_refund_due": string|null, "summary": string, "evidence_quote": string, "page_number": int}], '
        '"page_logs": [{"page_number": int, "page_role": string, "detected_summary": string, "items_found": int}]}'
    )


def build_property_financials_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str, blueprint_context: str = "") -> str:
    """Pass B: Numbered property/coverage items and Malaysian premium/tax breakdown."""
    slot_label = SLOT_LABELS.get(slot, slot)
    bp_note = f"\n{blueprint_context}\n" if blueprint_context else ""
    return (
        f"TASK (Pass B - Property Items & Financial Breakdown) for `{filename}` ({slot_label}) covering [{_page_map_note(batch_pages, total_pages)}].\n"
        f"{bp_note}"
        "RULES:\n"
        "1. COVERAGE ITEMS: Extract EVERY numbered/titled property or coverage line (`1.01`, `1.02`, etc.) with exact `sum_insured`, `rate`, `premium`, `basis`, `evidence_quote`, and physical `page_number`.\n"
        "2. MALAYSIAN PREMIUM BREAKDOWN: Keep `basic_premium` (base premium BEFORE perils & rebate) separate from `extensions_total` (total additional perils), `discount_or_loading` (e.g. 10% rebate/discount), and `gross_premium` (AFTER perils & rebate, BEFORE tax). NEVER overwrite `basic_premium` with `gross_premium`.\n"
        "3. SERVICE TAX RULE: In Malaysia, Service Tax (e.g. 8%) applies ONLY to `gross_premium`, NEVER to `stamp_duty`.\n"
        "4. ENDORSEMENT GUARD: NEVER let a `RM 0.00` endorsement hide or overwrite non-zero Base Policy Schedule / Tax Invoice totals.\n"
        "5. `field_evidence`: Map each populated `premium_breakdown` / `total_sum_insured` key to `{page_number: int, evidence_quote: string}`.\n\n"
        'Return strict JSON: {"policy_summary": {"total_sum_insured": string|null, "total_payable": string|null, "currency": string|null}, '
        '"coverage_items": [{"item_no": string|null, "title": string, "description": string|null, "sum_insured": string|null, "rate": string|null, "premium": string|null, "basis": string|null, "evidence_quote": string, "page_number": int}], '
        '"premium_breakdown": {"basic_premium": string|null, "extensions_total": string|null, "discount_or_loading": string|null, "gross_premium": string|null, "service_tax_pct": string|null, "service_tax_amount": string|null, "stamp_duty": string|null, "adjustment_amount": string|null, "total_payable": string|null, "math_check_note": string|null, "page_number": int|null}, '
        '"field_evidence": {field_key: {"page_number": int, "evidence_quote": string}}}'
    )


def build_perils_clauses_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str, blueprint_context: str = "") -> str:
    """Pass C: Checkbox peril grid, chargeable vs non-chargeable perils, clauses, excesses & dynamic sections."""
    slot_label = SLOT_LABELS.get(slot, slot)
    bp_note = f"\n{blueprint_context}\n" if blueprint_context else ""
    return (
        f"TASK (Pass C - Benefits, Perils, Excesses & Clauses) for `{filename}` ({slot_label}) covering [{_page_map_note(batch_pages, total_pages)}].\n"
        f"{bp_note}"
        "RULES:\n"
        "1. CHECKBOX PERIL GRID (CRITICAL): Inspect checkbox rows visually (`[x]` / `[✓]` vs `[ ]`). Extract ONLY ticked/checked perils and ONLY excesses tied to ticked perils. STRICTLY IGNORE unchecked rows and their printed excesses!\n"
        "2. CHARGEABLE VS NON-CHARGEABLE: Set `charge_type: 'chargeable'` on any peril or extension with a rate, premium, or extra charge (or chargeable codes like `FP003`, `P003`, `FP006B`, `FP012B`, `E001`, `E004`, `ELBU`), and `'free'` for standard non-chargeable clauses/benefits.\n"
        "3. NON-FIRE CLASSES: Populate `custom_fields` for class-specific template keys listed above AND `dynamic_sections` for any extra class-specific limits, deductibles, and schedules.\n\n"
        'Return strict JSON: {"perils_covered": [{"code": string|null, "title": string, "charge_type": "chargeable"|"free", "rate": string|null, "premium": string|null, "excess_note": string|null, "evidence_quote": string, "page_number": int}], '
        '"excesses_and_deductibles": [{"title": string, "amount_or_formula": string, "applies_to": string|null, "evidence_quote": string, "page_number": int}], '
        '"clauses_and_warranties": [{"code": string|null, "title": string, "category": "warranty"|"clause"|"endorsement"|"extension"|"exclusion"|"subjectivity"|"peril", "charge_type": "chargeable"|"free"|"warranty"|"exclusion", "sub_limit_or_note": string|null, "summary": string, "evidence_quote": string, "page_number": int}], '
        '"custom_fields": {...}, "field_evidence": {field_key: {"page_number": int, "evidence_quote": string}}, '
        '"dynamic_sections": [{"section_title": string, "rows": [{"label": string, "value": string, "page_number": int}]}]}'
    )


def build_reviewer_prompt(
    *,
    slot: str,
    filename: str,
    current_summary: dict[str, Any],
    current_premium: dict[str, Any],
    math_audit: dict[str, Any],
    endorsements: list[dict[str, Any]],
    missing_or_unverified: list[str],
    pages: list[int],
    blueprint_context: str = "",
    current_custom_fields: dict[str, Any] | None = None,
) -> str:
    """Independent verification audit prompt for core fields, custom fields, endorsements & math anomalies."""
    slot_label = SLOT_LABELS.get(slot, slot)
    bp_note = f"\n{blueprint_context}\n" if blueprint_context else ""
    snapshot = {
        "policy_summary": {k: current_summary.get(k) for k in ("policy_or_quote_no", "period_from", "period_to", "location_no", "risk_location", "construction_class", "occupied_as", "piam_code", "tariff_group", "total_sum_insured", "total_payable", "insured_name", "interested_parties")},
        "custom_fields": current_custom_fields or {},
        "premium_breakdown": current_premium,
        "endorsements": endorsements[:10],
        "math_audit": {"verified": math_audit.get("verified"), "issues": math_audit.get("issues"), "anomalies": math_audit.get("anomalies")},
        "missing_or_unverified_fields": missing_or_unverified,
    }
    return (
        f"INDEPENDENT AUDITOR REVIEW for `{filename}` ({slot_label}) on physical pages {pages}.\n"
        f"{bp_note}"
        f"Current extracted snapshot & audit findings:\n{json.dumps(snapshot, ensure_ascii=False)}\n\n"
        "Verify EVERY relevant field & math anomaly directly against the pages above:\n"
        "1. Fix any missing/unverified field listed above or endorsement-amended address/insured (Physical Page 1 Endorsement Schedule / latest endorsement wins; never replace a mortgagor insured header with a single mortgagee bank from a later page).\n"
        "2. For Renewal Quotation: verify `period_from`/`period_to` is the NEW renewal term, not the prior expiring term.\n"
        "3. Fix any `basic_premium`, `extensions_total`, `discount_or_loading`, `gross_premium`, `service_tax_amount` (never tax Stamp Duty!), `stamp_duty`, `adjustment_amount`, `total_payable`, or `total_sum_insured` error.\n"
        "Return ONLY fields that need fixing (empty `{}` patches if everything is already exact), each backed by `field_evidence_patch`.\n\n"
        'Return strict JSON: {"policy_summary_patch": {}, "premium_breakdown_patch": {}, "custom_fields_patch": {}, '
        '"field_evidence_patch": {field_key: {"page_number": int, "evidence_quote": string}}, "reviewer_notes": [string]}'
    )
