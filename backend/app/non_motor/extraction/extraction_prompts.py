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


def build_core_risk_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str) -> str:
    """Pass A: Policy identity, period, parties, risk location, endorsements, and page logs."""
    slot_label = SLOT_LABELS.get(slot, slot)
    return (
        f"TASK (Pass A - Core Policy, Risk & Endorsements) for `{filename}` ({slot_label}) covering [{_page_map_note(batch_pages, total_pages)}].\n"
        "RULES:\n"
        "1. RENEWAL PERIOD: For a Renewal Quotation, extract the NEW / PROPOSED renewal Period of Insurance (`period_from`, `period_to`), NEVER the expiring prior policy period.\n"
        "2. STACKED ENDORSEMENTS: Record every endorsement (`*001`, `*003`, etc.) in `endorsements` chronologically and reflect the LATEST amended truth (risk address, plots, insured, mortgagees) in `policy_summary`.\n"
        "3. INSURED VS INTERESTED PARTIES: Keep `insured_name` clean and place bank/mortgagee/chargee/leasing lists in `interested_parties` when printed separately.\n"
        "4. CORE FIELDS: Extract `insurer`, `policy_or_quote_no`, `document_type`, `date_of_issue`, `invoice_no`, `replacing_policy_no`, `policy_class`, `scope_of_cover`, `location_no`, `risk_location`, `construction_class`, `occupied_as`, `piam_code`, `tariff_group`, `basic_rate`, `currency`, `total_sum_insured`, `total_payable`.\n"
        "5. `field_evidence`: Map each populated `policy_summary` key to `{page_number: int, evidence_quote: string}`.\n"
        "6. `page_logs`: Emit one entry per Physical page shown above (`page_number`, `page_role`, `detected_summary`, `items_found`).\n\n"
        'Return strict JSON: {"policy_summary": {...}, "field_evidence": {field_key: {"page_number": int, "evidence_quote": string}}, '
        '"locations_and_risks": [{"location_no": string|null, "address_or_site": string, "occupancy_or_business": string|null, "construction_or_spec": string|null, "codes_or_rates": string|null, "evidence_quote": string, "page_number": int}], '
        '"endorsements": [{"endorsement_no": string|null, "effective_date": string|null, "additional_or_refund_due": string|null, "summary": string, "evidence_quote": string, "page_number": int}], '
        '"page_logs": [{"page_number": int, "page_role": string, "detected_summary": string, "items_found": int}]}'
    )


def build_property_financials_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str) -> str:
    """Pass B: Numbered property/coverage items and Malaysian premium/tax breakdown."""
    slot_label = SLOT_LABELS.get(slot, slot)
    return (
        f"TASK (Pass B - Property Items & Financial Breakdown) for `{filename}` ({slot_label}) covering [{_page_map_note(batch_pages, total_pages)}].\n"
        "RULES:\n"
        "1. COVERAGE ITEMS: Extract EVERY numbered/titled property or coverage line (`1.01`, `1.02`, etc.) with exact `sum_insured`, `rate`, `premium`, `basis`, `evidence_quote`, and physical `page_number`.\n"
        "2. MALAYSIAN PREMIUM BREAKDOWN: Keep `basic_premium` (base fire/property premium BEFORE perils & rebate) separate from `extensions_total` (total additional perils), `discount_or_loading` (e.g. 10% rebate/discount), and `gross_premium` (AFTER perils & rebate, BEFORE tax). NEVER overwrite `basic_premium` with `gross_premium`.\n"
        "3. SERVICE TAX RULE: In Malaysia, Service Tax (e.g. 8%) applies ONLY to `gross_premium`, NEVER to `stamp_duty`.\n"
        "4. ENDORSEMENT GUARD: NEVER let a `RM 0.00` endorsement hide or overwrite non-zero Base Policy Schedule / Tax Invoice totals.\n"
        "5. `field_evidence`: Map each populated `premium_breakdown` / `total_sum_insured` key to `{page_number: int, evidence_quote: string}`.\n\n"
        'Return strict JSON: {"policy_summary": {"total_sum_insured": string|null, "total_payable": string|null, "currency": string|null}, '
        '"coverage_items": [{"item_no": string|null, "title": string, "description": string|null, "sum_insured": string|null, "rate": string|null, "premium": string|null, "basis": string|null, "evidence_quote": string, "page_number": int}], '
        '"premium_breakdown": {"basic_premium": string|null, "extensions_total": string|null, "discount_or_loading": string|null, "gross_premium": string|null, "service_tax_pct": string|null, "service_tax_amount": string|null, "stamp_duty": string|null, "adjustment_amount": string|null, "total_payable": string|null, "math_check_note": string|null, "page_number": int|null}, '
        '"field_evidence": {field_key: {"page_number": int, "evidence_quote": string}}}'
    )


def build_perils_clauses_prompt(*, slot: str, batch_pages: list[int], total_pages: int, filename: str) -> str:
    """Pass C: Checkbox peril grid, chargeable vs non-chargeable perils, clauses, excesses & dynamic sections."""
    slot_label = SLOT_LABELS.get(slot, slot)
    return (
        f"TASK (Pass C - Benefits, Perils, Excesses & Clauses) for `{filename}` ({slot_label}) covering [{_page_map_note(batch_pages, total_pages)}].\n"
        "RULES:\n"
        "1. CHECKBOX PERIL GRID (CRITICAL): Inspect checkbox rows visually (`[x]` / `[✓]` vs `[ ]`). Extract ONLY ticked/checked perils and ONLY excesses tied to ticked perils. STRICTLY IGNORE unchecked rows and their printed excesses!\n"
        "2. CHARGEABLE VS NON-CHARGEABLE: Set `charge_type: 'chargeable'` on any peril or extension with a rate, premium, or extra charge (or chargeable codes like `FP003`, `P003`, `FP006B`, `FP012B`, `FPL1`, `F-PL1`), and `'free'` for standard non-chargeable clauses/benefits.\n"
        "3. NON-FIRE CLASSES: For Liability, CAR, GPA, Marine, All Risks, Cyber, etc., populate `dynamic_sections` with class-specific limits, deductibles, and schedules.\n\n"
        'Return strict JSON: {"perils_covered": [{"code": string|null, "title": string, "charge_type": "chargeable"|"free", "rate": string|null, "premium": string|null, "excess_note": string|null, "evidence_quote": string, "page_number": int}], '
        '"excesses_and_deductibles": [{"title": string, "amount_or_formula": string, "applies_to": string|null, "evidence_quote": string, "page_number": int}], '
        '"clauses_and_warranties": [{"code": string|null, "title": string, "category": "warranty"|"clause"|"endorsement"|"extension"|"exclusion"|"subjectivity"|"peril", "charge_type": "chargeable"|"free"|"warranty"|"exclusion", "sub_limit_or_note": string|null, "summary": string, "evidence_quote": string, "page_number": int}], '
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
) -> str:
    """Independent verification audit prompt for core fields, endorsements, renewal year & math anomalies."""
    slot_label = SLOT_LABELS.get(slot, slot)
    snapshot = {
        "policy_summary": {k: current_summary.get(k) for k in ("policy_or_quote_no", "period_from", "period_to", "location_no", "risk_location", "construction_class", "occupied_as", "piam_code", "tariff_group", "total_sum_insured", "total_payable", "insured_name", "interested_parties")},
        "premium_breakdown": current_premium,
        "endorsements": endorsements[:10],
        "math_audit": {"verified": math_audit.get("verified"), "issues": math_audit.get("issues"), "anomalies": math_audit.get("anomalies")},
        "missing_or_unverified_fields": missing_or_unverified,
    }
    return (
        f"INDEPENDENT AUDITOR REVIEW for `{filename}` ({slot_label}) on physical pages {pages}.\n"
        f"Current extracted snapshot & audit findings:\n{json.dumps(snapshot, ensure_ascii=False)}\n\n"
        "Verify EVERY core field & math anomaly directly against the pages above:\n"
        "1. Fix any missing/unverified field or endorsement-amended address/insured (latest endorsement wins).\n"
        "2. For Renewal Quotation: verify `period_from`/`period_to` is the NEW renewal term, not the prior expiring term.\n"
        "3. Fix any `basic_premium`, `extensions_total`, `discount_or_loading`, `gross_premium`, `service_tax_amount` (never tax Stamp Duty!), `stamp_duty`, `adjustment_amount`, `total_payable`, or `total_sum_insured` error.\n"
        "Return ONLY fields that need fixing (empty `{}` patches if everything is already exact), each backed by `field_evidence_patch`.\n\n"
        'Return strict JSON: {"policy_summary_patch": {}, "premium_breakdown_patch": {}, '
        '"field_evidence_patch": {field_key: {"page_number": int, "evidence_quote": string}}, "reviewer_notes": [string]}'
    )
