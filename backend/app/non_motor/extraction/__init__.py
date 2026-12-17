"""Zero-regex hybrid Vision + layout-text Gemini extraction package for Non-Motor (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from app.non_motor.extraction.batch_merger import (
    merge_clauses_and_perils,
    merge_coverages_and_premiums,
    merge_extraction_batches,
    merge_policy_summary_and_locations,
)
from app.non_motor.extraction.clause_classifier import (
    DEFAULT_CHARGEABLE_RULES,
    classify_clause_charge_type,
    extract_clause_family_prefix,
    normalize_clause_category,
    normalize_clause_code,
)
from app.non_motor.extraction.math_auditor import parse_decimal_amount, run_decimal_math_audit
from app.non_motor.extraction.page_grounder import ground_extracted_payload
from app.non_motor.extraction.page_telemetry import (
    build_sub_pdf,
    count_pdf_pages,
    extract_page_texts_and_tables,
    render_page_images_for_extraction,
    render_page_thumbnails,
)
from app.non_motor.extraction.page_triage import (
    DIRECT_NATIVE_PAGE_LIMIT,
    MAX_DIRECT_PAGES,
    MAX_OPERATIVE_PAGES,
    MAX_TRIAGE_PAGES,
    MIN_TRIAGE_PAGES,
    SKIPPABLE_PAGE_TYPES,
    TRIAGE_BATCH_SIZE,
    compute_rolling_batch_eta,
    emit_extraction_progress,
    triage_operative_pages,
)
from app.non_motor.extraction.vision_runner import (
    OPERATIVE_BATCH_SIZE,
    SLOT_LABELS,
    build_non_motor_batch_prompt,
    extract_non_motor_pdf_with_vision,
    get_non_motor_ai_status,
)
from app.shared.gemini_parts import extract_json_object, extract_non_thought_text

base_clause_family = extract_clause_family_prefix


def _extract_json_from_gemini_response(data: dict[str, Any]) -> dict[str, Any] | None:
    parsed = extract_json_object(data)
    return parsed or None


def _merge_batch_results(
    batches: list[dict[str, Any]],
    *,
    clause_rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    merged, _ = merge_extraction_batches(batches, clause_rules=clause_rules)
    return merged


__all__ = [
    "DEFAULT_CHARGEABLE_RULES",
    "DIRECT_NATIVE_PAGE_LIMIT",
    "MAX_DIRECT_PAGES",
    "MAX_OPERATIVE_PAGES",
    "MAX_TRIAGE_PAGES",
    "MIN_TRIAGE_PAGES",
    "OPERATIVE_BATCH_SIZE",
    "SKIPPABLE_PAGE_TYPES",
    "SLOT_LABELS",
    "TRIAGE_BATCH_SIZE",
    "_extract_json_from_gemini_response",
    "_merge_batch_results",
    "base_clause_family",
    "build_non_motor_batch_prompt",
    "build_sub_pdf",
    "classify_clause_charge_type",
    "compute_rolling_batch_eta",
    "count_pdf_pages",
    "emit_extraction_progress",
    "extract_clause_family_prefix",
    "extract_non_motor_pdf_with_vision",
    "extract_non_thought_text",
    "extract_page_texts_and_tables",
    "get_non_motor_ai_status",
    "ground_extracted_payload",
    "merge_clauses_and_perils",
    "merge_coverages_and_premiums",
    "merge_extraction_batches",
    "merge_policy_summary_and_locations",
    "normalize_clause_category",
    "normalize_clause_code",
    "parse_decimal_amount",
    "render_page_images_for_extraction",
    "render_page_thumbnails",
    "run_decimal_math_audit",
    "triage_operative_pages",
]
