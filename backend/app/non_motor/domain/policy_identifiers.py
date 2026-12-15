"""Policy / Certificate / Document No. normalization and extraction helpers."""

from __future__ import annotations

from typing import Any

from app.shared.text_utils import normalize_identifier_dashes

_IDENTIFIER_FIELDS: tuple[tuple[str, str], ...] = (
    ("policy_or_quote_no", "Policy No."),
    ("policy_no", "Policy No."),
    ("master_policy_no", "Master Policy No."),
    ("certificate_no", "Certificate No."),
    ("document_no", "Document No."),
    ("cover_note_no", "Cover Note No."),
    ("covernote_no", "Cover Note No."),
    ("quotation_no", "Quotation No."),
    ("quote_no", "Quotation No."),
)


def normalize_policy_no(raw: str | None) -> str | None:
    """Normalize Policy/Certificate/Document No. (e.g. 'JKW000237/26−01' -> 'JKW000237/26-01')."""
    normalized = normalize_identifier_dashes(raw).upper()
    return normalized[:120] or None


def extract_primary_policy_identifier(payload: dict[str, Any]) -> tuple[str | None, str | None]:
    """Return `(display_no, label_type)` checking Policy No., Certificate No., Document No., Cover Note No."""
    if not isinstance(payload, dict):
        return None, None
    ps = payload.get("policy_summary") if isinstance(payload.get("policy_summary"), dict) else {}
    for source in (ps, payload):
        for field, label in _IDENTIFIER_FIELDS:
            val = str(source.get(field) or "").strip()
            if val and val.lower() not in ("null", "none", "n/a", "-"):
                return val[:120], label

    for sec in payload.get("dynamic_sections") or []:
        if not isinstance(sec, dict):
            continue
        for row in sec.get("rows") or []:
            if not isinstance(row, dict):
                continue
            lbl = str(row.get("label") or "").strip().lower()
            val = str(row.get("value") or "").strip()
            if val and any(k in lbl for k in ("policy no", "certificate no", "document no", "cover note")):
                return val[:120], str(row.get("label") or "Policy No.").strip()
    return None, None
