"""Bulk Intake Stage-1 Gatekeeper & Role Classifier (zero regex, DB-driven classes/profiles)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import threading
from typing import Any

from app.non_motor.domain.flexible_dates import parse_flexible_policy_date
from app.non_motor.extraction.document_fingerprinter import fingerprint_non_motor_pdf
from app.non_motor.extraction.page_telemetry import (
    extract_page_texts_and_tables,
    render_page_thumbnails,
)
from app.non_motor.extraction.vision_runner import _call_gemini_json

_VALID_INTAKE_ROLES = frozenset(
    {
        "past_policy",
        "active_existing_policy",
        "renewal_quote",
        "issued_renewal_policy",
        "endorsement",
        "receipt_or_invoice",
        "misfiled_motor",
        "unknown",
    }
)


def resolve_intake_doc_role(
    *,
    gatekeeper_flag: str,
    role_hint: str | None,
    period_from: date | None,
    period_to: date | None,
    today: date | None = None,
    past_cutoff_days: int = 90,
) -> tuple[str, str]:
    """Deterministically map Vision gatekeeper + role hint + dates into a bulk intake role."""
    ref_today = today or datetime.now(timezone.utc).date()
    cutoff = ref_today - timedelta(days=past_cutoff_days)
    gk = str(gatekeeper_flag or "ok").strip().lower()
    hint = str(role_hint or "").strip().lower()

    if gk == "misfiled_motor":
        return (
            "misfiled_motor",
            "This looks like a Motor Insurance PDF — please upload it in the Motor Portal.",
        )
    if gk == "receipt_or_invoice_only":
        return (
            "receipt_or_invoice",
            "Payment receipt or tax invoice — kept out of the active Renewal Ledger.",
        )
    if hint == "endorsement":
        return (
            "endorsement",
            "Mid-term endorsement — please confirm where to file or skip it.",
        )
    if hint in ("renewal_quotation", "renewal_quote", "quotation", "quote"):
        return ("renewal_quote", "Renewal quotation detected.")
    if hint in ("renewal_policy", "issued_renewal_policy"):
        if period_to and period_to < cutoff:
            return ("past_policy", "Past issued policy — filed in Archive.")
        return ("issued_renewal_policy", "Issued renewal policy detected.")
    if hint in ("policy_schedule", "existing_policy", "policy", "schedule", "certificate"):
        if period_to and period_to < cutoff:
            return ("past_policy", "Expired past-year policy — ready for Historical Archive.")
        return ("active_existing_policy", "Active policy — ready for the Renewal Ledger.")
    if period_to and period_to < cutoff:
        return ("past_policy", "Expired past-year policy — ready for Historical Archive.")
    if period_from or period_to:
        return ("active_existing_policy", "Active policy — ready for the Renewal Ledger.")
    return (
        "unknown",
        "Could not automatically determine document type — please choose how to file it.",
    )


def _build_intake_prompt(
    *,
    filename: str,
    pages: list[int],
    total_pages: int,
    studio_classes: list[dict[str, Any]],
    insurer_profiles: list[dict[str, Any]],
) -> str:
    cls_lines = [
        f"- {c.get('slug')}: {c.get('name')}"
        for c in studio_classes
        if c.get("is_active", True) and c.get("slug")
    ]
    ins_lines = [
        f"- {p.get('slug')}: {p.get('name')}"
        for p in insurer_profiles
        if p.get("is_active", True) and p.get("slug")
    ]
    return (
        f"BULK INTAKE DOCUMENT SORTER for `{filename}` (pages {pages} of {total_pages}).\n"
        "Classify this Malaysian insurance document quickly in ANY language.\n\n"
        "ACTIVE INSURANCE TYPES:\n"
        + ("\n".join(cls_lines) or "- (none)")
        + "\n\nACTIVE INSURERS:\n"
        + ("\n".join(ins_lines) or "- (none)")
        + "\n\nReturn strict JSON with keys:\n"
        '{"document_category": "non_motor_schedule"|"misfiled_motor"|"receipt_or_invoice_only", '
        '"document_role_hint": "policy_schedule"|"renewal_quotation"|"issued_renewal_policy"|"endorsement"|"receipt_or_invoice"|"unknown", '
        '"category_reason": string|null, '
        '"insured_name": string|null, '
        '"brn_or_nric": string|null, '
        '"policy_no": string|null, '
        '"detected_insurer_name": string|null, '
        '"insurer_slug": string|null, '
        '"selected_class_slugs": [string], '
        '"period_from": string|null, '
        '"period_to": string|null, '
        '"risk_location_short": string|null}'
    )


def classify_intake_pdf(
    pdf_bytes: bytes,
    *,
    filename: str,
    studio_classes: list[dict[str, Any]] | None = None,
    insurer_profiles: list[dict[str, Any]] | None = None,
    actor_user_id: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Run compact geometry + Vision intake triage to classify & extract routing keys."""
    classes_list = list(studio_classes or [])
    profiles_list = list(insurer_profiles or [])
    try:
        fp = fingerprint_non_motor_pdf(
            pdf_bytes,
            filename=filename,
            studio_classes=classes_list,
            insurer_profiles=profiles_list,
        )
        total_pages = int(fp.get("total_pages") or 0)
        pages = list(range(1, min(total_pages, 3) + 1)) if total_pages > 0 else [1]
        thumbs = dict(render_page_thumbnails(pdf_bytes, max(pages), scale=1.35, jpg_quality=75))
        page_texts = extract_page_texts_and_tables(pdf_bytes, pages, include_tables=False, max_chars_per_page=1600)
    except Exception:
        return {
            "detected_doc_role": "unknown",
            "match_reason": "Could not inspect this PDF automatically — please choose how to file it.",
            "insured_name": None,
            "brn_or_nric": None,
            "policy_no": None,
            "insurer_name": None,
            "class_slug": None,
            "period_from": None,
            "period_to": None,
            "risk_location_short": None,
            "page_count": 0,
        }

    media_parts: list[dict[str, Any]] = []
    for pno in pages:
        snippet = str((page_texts.get(pno) or {}).get("text") or "").strip()
        hdr = f"=== PAGE {pno} OF {total_pages or len(pages)} ==="
        media_parts.append({"text": f"{hdr}\n{snippet}" if snippet else f"{hdr}\n[Scanned Page]"})
        b64 = thumbs.get(pno)
        if b64:
            media_parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})

    prompt = _build_intake_prompt(
        filename=filename,
        pages=pages,
        total_pages=total_pages or len(pages),
        studio_classes=classes_list,
        insurer_profiles=profiles_list,
    )
    tel: list[dict[str, Any]] = []
    lock = threading.Lock()
    try:
        raw = _call_gemini_json(
            media_parts,
            prompt,
            stage="bulk_intake_classifier",
            filename=filename,
            actor_user_id=actor_user_id,
            telemetry=tel,
            telemetry_lock=lock,
            max_tokens=1024,
        )
    except Exception:
        raw = None

    if not isinstance(raw, dict):
        return {
            "detected_doc_role": "unknown",
            "match_reason": "AI sorter was temporarily unavailable — please review and file this document.",
            "insured_name": None,
            "brn_or_nric": None,
            "policy_no": None,
            "insurer_name": None,
            "class_slug": None,
            "period_from": None,
            "period_to": None,
            "risk_location_short": None,
            "page_count": total_pages,
        }

    cat = str(raw.get("document_category") or "non_motor_schedule").strip().lower()
    gk = "ok" if cat == "non_motor_schedule" else cat
    p_from = parse_flexible_policy_date(raw.get("period_from"))
    p_to = parse_flexible_policy_date(raw.get("period_to"))
    role, reason = resolve_intake_doc_role(
        gatekeeper_flag=gk,
        role_hint=raw.get("document_role_hint"),
        period_from=p_from,
        period_to=p_to,
        today=today,
    )
    if role not in _VALID_INTAKE_ROLES:
        role = "unknown"
    custom_reason = str(raw.get("category_reason") or "").strip()
    if gk != "ok" and custom_reason:
        reason = custom_reason[:300]

    allowed_slugs = {
        str(c.get("slug") or "").strip().lower()
        for c in classes_list
        if c.get("is_active", True) and c.get("slug")
    }
    raw_slugs = raw.get("selected_class_slugs") if isinstance(raw.get("selected_class_slugs"), list) else []
    cls_slug = next((str(s).strip().lower() for s in raw_slugs if str(s).strip().lower() in allowed_slugs), None)

    return {
        "detected_doc_role": role,
        "match_reason": reason,
        "insured_name": str(raw.get("insured_name") or "").strip()[:255] or None,
        "brn_or_nric": str(raw.get("brn_or_nric") or "").strip()[:64] or None,
        "policy_no": str(raw.get("policy_no") or "").strip()[:120] or None,
        "insurer_name": str(raw.get("detected_insurer_name") or "").strip()[:160] or None,
        "class_slug": cls_slug,
        "period_from": p_from,
        "period_to": p_to,
        "risk_location_short": str(raw.get("risk_location_short") or "").strip()[:300] or None,
        "page_count": total_pages,
    }
