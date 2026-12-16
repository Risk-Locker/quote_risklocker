"""Modular 2-Pass Pure Gemini Vision extraction package for Non-Motor PDFs (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from app.non_motor.extraction.batch_merger import (
    merge_clauses_and_perils,
    merge_coverages_and_premiums,
    merge_extraction_batches,
    merge_policy_summary_and_locations,
    parse_decimal_amount,
)
from app.non_motor.extraction.clause_classifier import (
    DEFAULT_CHARGEABLE_RULES,
    classify_clause_charge_type,
    extract_clause_family_prefix,
    normalize_clause_category,
    normalize_clause_code,
)
from app.non_motor.extraction.page_telemetry import (
    analyze_pdf_page_telemetry,
    build_pdf_telemetry_map,
    extract_aligned_page_text,
    extract_structured_text_for_pages,
)
from app.non_motor.extraction.page_triage import (
    MAX_DIRECT_PAGES,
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
    "MAX_DIRECT_PAGES",
    "MAX_TRIAGE_PAGES",
    "MIN_TRIAGE_PAGES",
    "OPERATIVE_BATCH_SIZE",
    "SKIPPABLE_PAGE_TYPES",
    "SLOT_LABELS",
    "TRIAGE_BATCH_SIZE",
    "_extract_json_from_gemini_response",
    "_merge_batch_results",
    "analyze_pdf_page_telemetry",
    "base_clause_family",
    "build_non_motor_batch_prompt",
    "build_pdf_telemetry_map",
    "classify_clause_charge_type",
    "compute_rolling_batch_eta",
    "emit_extraction_progress",
    "extract_aligned_page_text",
    "extract_clause_family_prefix",
    "extract_non_motor_pdf_with_vision",
    "extract_non_thought_text",
    "extract_structured_text_for_pages",
    "get_non_motor_ai_status",
    "merge_clauses_and_perils",
    "merge_coverages_and_premiums",
    "merge_extraction_batches",
    "merge_policy_summary_and_locations",
    "normalize_clause_category",
    "normalize_clause_code",
    "parse_decimal_amount",
    "triage_operative_pages",
]
