"""Zero-regex clause code normalization & AI-first chargeable peril classification."""

from __future__ import annotations

from typing import Any

_VALID_CATEGORIES = frozenset(
    {"warranty", "clause", "endorsement", "extension", "exclusion", "subjectivity", "peril"}
)

DEFAULT_CHARGEABLE_RULES: list[dict[str, Any]] = [
    {"code": "FP003", "normalized_code": "FP003", "aliases": ["P003"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Storm, Tempest"},
    {"code": "FP004", "normalized_code": "FP004", "aliases": ["P004", "FPO04"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Flood"},
    {"code": "FP005A", "normalized_code": "FP005A", "aliases": ["P05C"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Explosion"},
    {"code": "FP006B", "normalized_code": "FP006B", "aliases": ["P06B"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Impact Damage"},
    {"code": "FP007B", "normalized_code": "FP007B", "aliases": ["P07B"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Bursting or Overflowing of Water Tanks, Apparatus or Pipes"},
    {"code": "FP008V", "normalized_code": "FP008V", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Water Tanks / Apparatus Peril (Variant)"},
    {"code": "FP008B", "normalized_code": "FP008B", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Water Tanks / Apparatus Extension"},
    {"code": "FP012B", "normalized_code": "FP012B", "aliases": ["FPO12B", "P12B"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Riot, Strike and Malicious Damage (RSMD)"},
    {"code": "FP013", "normalized_code": "FP013", "aliases": ["P009"], "charge_type": "chargeable", "match_base_prefix": False, "title": "Bush / Lalang Fire"},
    {"code": "FEA01", "normalized_code": "FEA01", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "title": "Fire Extra / Extension Benefit"},
]


def normalize_clause_code(code: str | None) -> str:
    """Uppercase alphanumeric cleanup and OCR O->0 normalization without regex."""
    cleaned = "".join(ch for ch in str(code or "").strip().upper() if ch.isalnum())
    if not cleaned:
        return ""
    if cleaned.startswith("FPO") and len(cleaned) > 3 and cleaned[3].isdigit():
        cleaned = "FP0" + cleaned[3:]
    for prefix in ("FEA", "FP", "FC", "FW", "PL"):
        if cleaned.startswith(prefix) and len(cleaned) > len(prefix):
            rest = cleaned[len(prefix) :]
            chars = list(rest)
            for idx, ch in enumerate(chars):
                if ch == "O" and ((idx == 0 and any(c.isdigit() for c in chars[1:3])) or (idx > 0 and chars[idx - 1].isdigit())):
                    chars[idx] = "0"
            return prefix + "".join(chars)
    return cleaned


def extract_clause_family_prefix(code: str | None) -> str:
    """Strip trailing variant letter(s) (e.g. FP006B -> FP006) without regex."""
    norm = normalize_clause_code(code)
    if not norm:
        return ""
    for prefix in ("FEA", "FP", "FC", "FW"):
        if norm.startswith(prefix):
            digits = ""
            for ch in norm[len(prefix) :]:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            if digits:
                return f"{prefix}{digits}"
    return norm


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
    ai_charge_type: str | None = None,
) -> dict[str, Any]:
    """Classify a peril/clause respecting AI's detected charge status and DB catalog rules."""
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

    ai_ct = str(ai_charge_type or "").strip().lower()
    if ai_ct in ("chargeable", "warranty", "exclusion", "free"):
        return _match_result(ai_ct, norm, norm, "ai_detected", family_prefix, matched=ai_ct == "chargeable")

    cat_low, t_low = str(category or "").strip().lower(), str(title or "").strip().lower()
    fallback = "warranty" if (cat_low == "warranty" or "warranty" in t_low) else ("exclusion" if (cat_low == "exclusion" or "exclusion" in t_low) else "free")
    return _match_result(fallback, norm, norm, "fallback", family_prefix, matched=False)
