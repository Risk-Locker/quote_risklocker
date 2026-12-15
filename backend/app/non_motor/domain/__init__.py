"""Pure domain helpers for Non-Motor policy identifiers and flexible durations."""

from __future__ import annotations

from app.non_motor.domain.flexible_dates import (
    DEFAULT_THRESHOLDS,
    compute_duration_days,
    compute_expiry_info,
    format_duration_label,
    parse_flexible_policy_date,
)
from app.non_motor.domain.policy_identifiers import (
    extract_primary_policy_identifier,
    normalize_policy_no,
)

__all__ = [
    "DEFAULT_THRESHOLDS",
    "compute_duration_days",
    "compute_expiry_info",
    "extract_primary_policy_identifier",
    "format_duration_label",
    "normalize_policy_no",
    "parse_flexible_policy_date",
]
