"""Clause code normalization and DB-driven chargeable peril classification."""

from __future__ import annotations

import re
from typing import Any

_VALID_CATEGORIES = frozenset(
    {"warranty", "clause", "endorsement", "extension", "exclusion", "subjectivity", "peril"}
)

DEFAULT_CHARGEABLE_RULES: list[dict[str, Any]] = [
    {"code": "FP003", "normalized_code": "FP003", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Explosion / Fire Peril FP003"},
    {"code": "FP005A", "normalized_code": "FP005A", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Riot, Strike & Malicious Damage"},
    {"code": "FP006B", "normalized_code": "FP006B", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Impact Damage"},
    {"code": "FP008V", "normalized_code": "FP008V", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Bursting or Overflowing of Water Tanks"},
    {"code": "FP008B", "normalized_code": "FP008B", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Water Tanks / Apparatus Extension"},
    {"code": "FP012B", "normalized_code": "FP012B", "aliases": ["FPO12B"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Flood / Storm & Tempest Peril"},
    {"code": "FP013", "normalized_code": "FP013", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Bush / Lalang Fire or Subsidence"},
    {"code": "FEA01", "normalized_code": "FEA01", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Fire Extra / Extension Benefit"},
]


def normalize_clause_code(code: str | None) -> str:
    """Uppercase, strip whitespace/punctuation, and fix OCR O->0 confusion in clause prefixes."""
    cleaned = re.sub(r"[^A-Z0-9]", "", str(code or "").strip().upper())
    if not cleaned:
        return ""
    cleaned = re.sub(r"^FPO(\d+[A-Z]*)$", r"FP0\1", cleaned)
    match = re.match(r"^(FP|FC|FW|FEA|PL)([0-9O]+)([A-Z0-9]*)$", cleaned)
    if match:
        prefix, mid, suffix = match.groups()
        cleaned = f"{prefix}{mid.replace('O', '0')}{suffix}"
    return cleaned


def extract_clause_family_prefix(code: str | None) -> str:
    """Strip trailing variant letter(s) (e.g. FP006B -> FP006) for optional family matching."""
    norm = normalize_clause_code(code)
    if not norm:
        return ""
    match = re.match(r"^(FP|FC|FW|FEA)(\d+)[A-Z]*$", norm)
    return f"{match.group(1)}{match.group(2)}" if match else norm


def normalize_clause_category(raw: str | None, *, title: str | None = None) -> str:
    """Canonicalize clause category into one of the 7 supported Non-Motor categories."""
    cat_low = str(raw or "").strip().lower()
    if cat_low in _VALID_CATEGORIES:
        return cat_low
    t_low = str(title or "").strip().lower()
    for keyword in ("warranty", "exclusion", "extension", "subjectivity", "endorsement", "peril"):
        if keyword in t_low:
            return keyword
    return "clause"


def _match_result(charge_type: str, norm: str, canonical: str, matched_by: str, family_prefix: str, *, matched: bool = True) -> dict[str, Any]:
    return {
        "charge_type": charge_type,
        "normalized_code": norm,
        "canonical_code": canonical,
        "rule_matched": matched,
        "matched_by": matched_by,
        "family_prefix": family_prefix,
    }


def classify_clause_charge_type(
    code: str | None,
    title: str | None = None,
    *,
    category: str | None = None,
    rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify a peril/clause against DB rules using exact/alias match and optional base-prefix toggle."""
    norm = normalize_clause_code(code)
    family_prefix = extract_clause_family_prefix(norm)
    active_rules = [r for r in (rules if rules is not None else DEFAULT_CHARGEABLE_RULES) if r.get("is_active", True)]

    if norm:
        for rule in active_rules:
            r_norm = normalize_clause_code(rule.get("normalized_code") or rule.get("code"))
            aliases = [normalize_clause_code(a) for a in (rule.get("aliases") or []) if a]
            if norm == r_norm or norm in aliases:
                return _match_result(str(rule.get("charge_type") or "chargeable"), norm, r_norm or norm, "exact" if norm == r_norm else "alias", family_prefix)
        for rule in active_rules:
            if not bool(rule.get("match_base_prefix", False)) or not family_prefix:
                continue
            r_norm = normalize_clause_code(rule.get("normalized_code") or rule.get("code"))
            if r_norm and extract_clause_family_prefix(r_norm) == family_prefix:
                return _match_result(str(rule.get("charge_type") or "chargeable"), norm, r_norm, "base_prefix", family_prefix)

    cat_low, t_low = str(category or "").strip().lower(), str(title or "").strip().lower()
    fallback = "warranty" if (cat_low == "warranty" or "warranty" in t_low) else ("exclusion" if (cat_low == "exclusion" or "exclusion" in t_low) else "free")
    return _match_result(fallback, norm, norm, "fallback", family_prefix, matched=False)
