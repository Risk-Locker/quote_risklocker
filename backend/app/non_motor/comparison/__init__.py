"""Unified Non-Motor comparison package (baseline diff engine + AI semantic review)."""

from __future__ import annotations

from app.non_motor.comparison.ai_semantic_review import run_ai_semantic_comparison
from app.non_motor.comparison.amendment_report_builder import build_amendment_report
from app.non_motor.comparison.baseline_diff_engine import (
    build_baseline_comparison_bundle,
    build_ten_must_check_rows,
    diff_financial_totals,
    diff_perils_and_clauses,
    diff_property_insured_items,
    format_rm_decimal,
)

__all__ = [
    "build_amendment_report",
    "build_baseline_comparison_bundle",
    "build_ten_must_check_rows",
    "diff_financial_totals",
    "diff_perils_and_clauses",
    "diff_property_insured_items",
    "format_rm_decimal",
    "run_ai_semantic_comparison",
]
