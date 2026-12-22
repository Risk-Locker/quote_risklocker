"""Stage-1 zero-shot Vision document classifier driven by live DB classes & insurer profiles (zero regex)."""

from __future__ import annotations

import threading
from typing import Any, Callable

from app.non_motor.extraction.page_telemetry import (
    extract_page_texts_and_tables,
    render_page_thumbnails,
)

_VALID_CATEGORIES = frozenset({
    "non_motor_schedule",
    "misfiled_motor",
    "receipt_or_invoice_only",
})


def _select_classifier_pages(fingerprint: dict[str, Any]) -> list[int]:
    total_pages = int(fingerprint.get("total_pages") or 0)
    if total_pages <= 0:
        return []
    pages = list(range(1, min(total_pages, 3) + 1))
    metrics = fingerprint.get("page_metrics") or []
    p1_chars = int(metrics[0].get("char_count") or 0) if metrics else 0
    if total_pages >= 4 and p1_chars < 250 and total_pages not in pages:
        pages.append(total_pages)
    return sorted(set(pages))[:4]


def _build_classifier_prompt(
    *,
    filename: str,
    slot: str,
    pages: list[int],
    total_pages: int,
    studio_classes: list[dict[str, Any]],
    insurer_profiles: list[dict[str, Any]],
) -> str:
    cls_lines = [
        f"- `{c.get('slug')}`: {c.get('name')}" + (f" ({c.get('description')})" if c.get("description") else "")
        for c in studio_classes
        if c.get("is_active", True) and c.get("slug")
    ]
    ins_lines = [
        f"- `{p.get('slug')}`: {p.get('name')}" + (f" (aliases: {', '.join(p.get('aliases') or [])})" if p.get("aliases") else "")
        for p in insurer_profiles
        if p.get("is_active", True) and p.get("slug")
    ]
    cls_block = "\n".join(cls_lines) if cls_lines else "- (none configured yet)"
    ins_block = "\n".join(ins_lines) if ins_lines else "- (none configured yet)"
    return (
        f"ZERO-SHOT DOCUMENT CLASSIFIER for `{filename}` (slot: {slot}, inspecting pages {pages} of {total_pages}).\n"
        "Inspect the rendered page images and text snippets in ANY language (English, Bahasa Malaysia, bilingual).\n\n"
        "ACTIVE DATABASE INSURANCE CLASSES:\n"
        f"{cls_block}\n\n"
        "ACTIVE DATABASE INSURER PROFILES:\n"
        f"{ins_block}\n\n"
        "CLASSIFY:\n"
        "1. `document_category`: `non_motor_schedule` (any commercial/non-motor insurance quotation, schedule, cover note, or policy — even with attached endorsements), "
        "`misfiled_motor` (private car / motorcycle / commercial vehicle motor insurance with chassis/engine/JPJ/NCD), or "
        "`receipt_or_invoice_only` (standalone Official/Payment Receipt or standalone Tax Invoice with NO insurance schedule).\n"
        "2. `category_reason`: brief plain-English reason when NOT `non_motor_schedule`, else `null`.\n"
        "3. `detected_insurer_name`: insurer/takaful operator name printed on the PDF, or `null`.\n"
        "4. `insurer_slug`: matching slug from ACTIVE DATABASE INSURER PROFILES above, or `null` if brand-new.\n"
        "5. `selected_class_slugs`: matching slug(s) from ACTIVE DATABASE INSURANCE CLASSES above that ARE actually covered/selected "
        "(for ANY multi-section Yes/No or Covered/Not Covered grid on ANY insurer, include ONLY Yes/Covered sections).\n"
        "6. `excluded_class_slugs`: matching slug(s) explicitly marked No / Not Covered / Excluded on a multi-section grid.\n"
        "7. `unregistered_class_name`: if this is a valid `non_motor_schedule` for a brand-new insurance line NOT in the active list above "
        "(e.g. 'Marine Cargo', 'Cyber Liability', 'Group PA'), give its clean name; else `null`.\n\n"
        'Return strict JSON: {"document_category": string, "category_reason": string|null, '
        '"detected_insurer_name": string|null, "insurer_slug": string|null, '
        '"selected_class_slugs": [string], "excluded_class_slugs": [string], "unregistered_class_name": string|null}'
    )


def _normalize_slug_list(raw: Any, allowed_slugs: set[str]) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        slug = str(item or "").strip().lower()
        if slug and slug in allowed_slugs and slug not in out:
            out.append(slug)
    return out


def classify_non_motor_document(
    pdf_bytes: bytes,
    *,
    fingerprint: dict[str, Any],
    studio_classes: list[dict[str, Any]] | None,
    insurer_profiles: list[dict[str, Any]] | None,
    filename: str,
    slot: str,
    actor_user_id: str | None,
    telemetry: list[dict[str, Any]],
    telemetry_lock: threading.Lock,
    call_gemini_fn: Callable[..., dict[str, Any] | None],
) -> dict[str, Any]:
    """Run Stage-1 zero-shot Vision classification and merge discovered metadata into fingerprint."""
    updated = dict(fingerprint)
    pages = _select_classifier_pages(updated)
    if not pages:
        return updated

    total_pages = int(updated.get("total_pages") or len(pages))
    classes_list = list(studio_classes or [])
    profiles_list = list(insurer_profiles or [])
    allowed_class_slugs = {
        str(c.get("slug") or "").strip().lower()
        for c in classes_list
        if c.get("is_active", True) and c.get("slug")
    }
    allowed_insurer_slugs = {
        str(p.get("slug") or "").strip().lower()
        for p in profiles_list
        if p.get("is_active", True) and p.get("slug")
    }

    try:
        max_p = max(pages)
        thumbs = dict(render_page_thumbnails(pdf_bytes, max_p, scale=1.4, jpg_quality=76))
        page_texts = extract_page_texts_and_tables(pdf_bytes, pages, include_tables=False, max_chars_per_page=1600)
    except Exception:
        return updated

    media_parts: list[dict[str, Any]] = []
    for pno in pages:
        snippet = str((page_texts.get(pno) or {}).get("text") or "").strip()
        header = f"=== PHYSICAL PAGE {pno} OF {total_pages} ==="
        media_parts.append({"text": f"{header}\n{snippet}" if snippet else f"{header}\n[Scanned / Image Page]"})
        b64 = thumbs.get(pno)
        if b64:
            media_parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})

    prompt = _build_classifier_prompt(
        filename=filename,
        slot=slot,
        pages=pages,
        total_pages=total_pages,
        studio_classes=classes_list,
        insurer_profiles=profiles_list,
    )
    raw: dict[str, Any] | None = None
    for attempt in range(2):
        try:
            raw = call_gemini_fn(
                media_parts,
                prompt,
                stage="document_classifier" if attempt == 0 else "document_classifier_retry",
                filename=filename,
                actor_user_id=actor_user_id,
                telemetry=telemetry,
                telemetry_lock=telemetry_lock,
                max_tokens=1024,
            )
            if isinstance(raw, dict) and "document_category" in raw:
                break
        except Exception:
            raw = None

    if not isinstance(raw, dict) or "document_category" not in raw:
        updated["classifier_status"] = "fallback_unverified"
        updated["classifier_warning"] = "Could not automatically check document type — please confirm this is a Non-Motor policy."
        return updated

    updated["classifier_status"] = "verified"
    updated["classifier_warning"] = None

    category = str(raw.get("document_category") or "").strip().lower()
    if category not in _VALID_CATEGORIES:
        category = "non_motor_schedule"
    reason = str(raw.get("category_reason") or "").strip() or None
    ins_name = str(raw.get("detected_insurer_name") or "").strip()[:160] or None
    raw_ins_slug = str(raw.get("insurer_slug") or "").strip().lower()
    matched_ins = raw_ins_slug if raw_ins_slug in allowed_insurer_slugs else updated.get("insurer_slug")
    selected = _normalize_slug_list(raw.get("selected_class_slugs"), allowed_class_slugs)
    excluded = [s for s in _normalize_slug_list(raw.get("excluded_class_slugs"), allowed_class_slugs) if s not in selected]
    unreg_raw = str(raw.get("unregistered_class_name") or "").strip()[:100]
    unreg_name = unreg_raw if (unreg_raw and unreg_raw.lower() != "null" and category == "non_motor_schedule") else None

    updated["gatekeeper_flag"] = "ok" if category == "non_motor_schedule" else category
    updated["gatekeeper_reason"] = None if category == "non_motor_schedule" else (reason or "Flagged by AI document classifier.")
    updated["detected_insurer_name"] = ins_name
    updated["insurer_slug"] = matched_ins
    updated["selected_sections"] = selected
    updated["excluded_sections"] = excluded
    updated["detected_class_slugs"] = [] if category != "non_motor_schedule" else selected
    updated["unregistered_class_name"] = unreg_name
    if len(selected) >= 2:
        updated["archetype"] = "multi_class_combo"
    return updated
