"""Fast 1–3 PDF smart slot placement and atomic slot swap (`rl_nonmotor`, zero regex)."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.domain.flexible_dates import parse_flexible_policy_date
from app.non_motor.extraction.page_telemetry import extract_page_texts_and_tables
from app.non_motor.ledger.cycle_and_stage_helper import reset_stale_slot_signoffs
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import NonMotorSessionDocument, utcnow
from app.non_motor.sessions.extraction_orchestrator import _assert_session_unlocked_for_extract, start_all_slots_extraction
from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail, validate_slot
from app.non_motor.sessions.slot_document_service import (
    NON_MOTOR_MAX_PDF_BYTES,
    _next_slot_revision,
    _reset_session_comparison,
    _safe_filename,
    _soft_retire_active_slot_docs,
    _validate_and_scan_pdf,
)
from app.storage.supabase import StorageError, SupabaseStorage

_SLOT_ORDER: tuple[str, ...] = ("existing_policy", "renewal_quotation", "renewal_policy")
_SLOT_LABELS: dict[str, str] = {
    "existing_policy": "01 Existing Policy",
    "renewal_quotation": "02 Renewal Quote",
    "renewal_policy": "03 Renewal Policy",
}

_QUOTE_TEXT_SIGNALS: tuple[str, ...] = (
    "renewal invitation",
    "renewal notice",
    "renewal offer",
    "quotation no",
    "quote no",
    "quote ref",
    "quotation",
    "proposal",
    "qtn",
)
_POLICY_TEXT_SIGNALS: tuple[str, ...] = (
    "policy schedule",
    "certificate of insurance",
    "schedule of insurance",
    "policy number",
    "policy no",
    "e-policy",
)
_QUOTE_NAME_HINTS: tuple[str, ...] = ("quotation", "quote", "qtn", "proposal", "invite")
_EXISTING_NAME_HINTS: tuple[str, ...] = ("existing", "prior", "master", "prev", "old", "last")
_RENEWAL_NAME_HINTS: tuple[str, ...] = ("renewal", "renewed", "issued", "new")
_EDGE_PUNCT = ".,:;()[]{}<>\""


def _extract_dates_and_years(text: str, filename_low: str) -> tuple[date | None, int | None]:
    """Pure-Python date & year token scan (zero regex)."""
    tokens = text.split()
    found_dates: list[date] = []
    for i, raw_tok in enumerate(tokens[:1200]):
        tok = raw_tok.strip(_EDGE_PUNCT)
        if tok:
            d = parse_flexible_policy_date(tok)
            if d is not None and 2010 <= d.year <= 2040:
                found_dates.append(d)
        if i + 2 < len(tokens) and i < 1200:
            tri = " ".join((tokens[i].strip(_EDGE_PUNCT), tokens[i + 1].strip(_EDGE_PUNCT), tokens[i + 2].strip(_EDGE_PUNCT)))
            if len(tri) <= 24:
                d3 = parse_flexible_policy_date(tri)
                if d3 is not None and 2010 <= d3.year <= 2040:
                    found_dates.append(d3)

    name_tokens = "".join(ch if ch.isdigit() else " " for ch in filename_low).split()
    years = [int(t) for t in name_tokens if len(t) == 4 and 2015 <= int(t) <= 2035]
    return (max(found_dates) if found_dates else None), (max(years) if years else None)


def _inspect_pdf_for_slot(clean_bytes: bytes, filename: str) -> dict[str, Any]:
    """Inspect pages 1–2 with PyMuPDF (< 0.5s, zero Gemini, zero regex)."""
    fname_low = (filename or "").lower()
    raw_text = ""
    is_scanned = False
    try:
        pages = extract_page_texts_and_tables(clean_bytes, [1, 2], include_tables=False, max_chars_per_page=8000)
        texts = [str(pages[p].get("text") or "") for p in sorted(pages)]
        raw_text = "\n".join(texts)
        total_chars = sum(int(pages[p].get("char_count") or 0) for p in pages)
        is_scanned = total_chars < 40
    except Exception:
        is_scanned = True

    text_low = raw_text.lower()
    quote_score = sum(2 for sig in _QUOTE_TEXT_SIGNALS if sig in text_low)
    quote_score += 3 if any(h in fname_low for h in _QUOTE_NAME_HINTS) else 0
    if "quote" in text_low and quote_score == 0:
        quote_score += 1

    policy_score = sum(2 for sig in _POLICY_TEXT_SIGNALS if sig in text_low)
    existing_hint = any(h in fname_low for h in _EXISTING_NAME_HINTS)
    renewal_hint = any(h in fname_low for h in _RENEWAL_NAME_HINTS)
    is_quote = quote_score >= 2 and (quote_score >= policy_score or any(h in fname_low for h in _QUOTE_NAME_HINTS))
    period_end, fname_year = _extract_dates_and_years(raw_text, fname_low)

    return {
        "is_quote": is_quote,
        "quote_score": quote_score,
        "policy_score": policy_score,
        "is_scanned": is_scanned,
        "period_end": period_end,
        "filename_year": fname_year,
        "is_existing_name_hint": existing_hint,
        "is_renewal_name_hint": renewal_hint,
    }


def _assign_slots(
    inspected: list[dict[str, Any]],
    occupied_slots: set[str],
    existing_period_to: date | None,
    *,
    allow_overwrite: bool = False,
) -> list[tuple[dict[str, Any], str, str]]:
    """Assign each inspected PDF to (item, target_slot, plain_english_reason)."""
    assigned: dict[int, tuple[str, str]] = {}
    used_in_batch: set[str] = set()

    def _slot_available(s: str) -> bool:
        if s in used_in_batch:
            return False
        return allow_overwrite or (s not in occupied_slots)

    # 1. Assign clearest quote PDF first to 02 Renewal Quote
    quotes = sorted(
        [(idx, it) for idx, it in enumerate(inspected) if it["info"]["is_quote"]],
        key=lambda pair: (-pair[1]["info"]["quote_score"], pair[0]),
    )
    if quotes:
        q_idx, _ = quotes[0]
        if _slot_available("renewal_quotation"):
            assigned[q_idx] = ("renewal_quotation", "Detected as a Quotation / Renewal Offer")
            used_in_batch.add("renewal_quotation")
        elif not allow_overwrite:
            raise AppError(
                f"{_SLOT_LABELS['renewal_quotation']} already has a PDF. Use Replace on that slot or remove it first.",
                409,
            )

    # 2. Assign policy PDFs by expiry date / filename year / wording hints
    policies = [(idx, it) for idx, it in enumerate(inspected) if idx not in assigned]

    def _sort_key(pair: tuple[int, dict[str, Any]]) -> tuple[date, int, int, int]:
        idx, it = pair
        info = it["info"]
        anchor = info["period_end"] or (date(info["filename_year"], 12, 31) if info["filename_year"] else date.min)
        if info["is_existing_name_hint"] and not info["is_renewal_name_hint"]:
            hint_rank = 0
        elif info["is_renewal_name_hint"] and not info["is_existing_name_hint"]:
            hint_rank = 2
        else:
            hint_rank = 1
        return (anchor, hint_rank, 0 if info["is_existing_name_hint"] else 1, idx)

    if len(policies) >= 2:
        ordered = sorted(policies, key=_sort_key)
        first_idx, first_it = ordered[0]
        last_idx, last_it = ordered[-1]
        if _slot_available("existing_policy"):
            f_end = first_it["info"]["period_end"]
            reason = f"Earlier policy date ({f_end.strftime('%d/%m/%Y')})" if f_end else "Placed as Existing Policy (check order)"
            assigned[first_idx] = ("existing_policy", reason)
            used_in_batch.add("existing_policy")
        if _slot_available("renewal_policy") and last_idx not in assigned:
            l_end = last_it["info"]["period_end"]
            reason = f"Newer policy date ({l_end.strftime('%d/%m/%Y')})" if l_end else "Placed as Renewal Policy (check order)"
            assigned[last_idx] = ("renewal_policy", reason)
            used_in_batch.add("renewal_policy")
        for rem_idx, _ in ordered:
            if rem_idx in assigned:
                continue
            free_slot = next((s for s in _SLOT_ORDER if _slot_available(s)), None)
            if free_slot is None:
                if not allow_overwrite:
                    raise AppError(
                        "One or more target boxes already have a PDF. Use Replace on a slot or remove it first.",
                        409,
                    )
                free_slot = next((s for s in _SLOT_ORDER if s not in used_in_batch), "renewal_quotation")
            assigned[rem_idx] = (free_slot, "Placed in remaining box — please check")
            used_in_batch.add(free_slot)
    elif len(policies) == 1:
        p_idx, p_it = policies[0]
        info = p_it["info"]
        p_end = info["period_end"]
        is_newer_than_existing = bool(p_end and existing_period_to and p_end > existing_period_to)
        if "existing_policy" in occupied_slots and (is_newer_than_existing or info["is_renewal_name_hint"]) and _slot_available("renewal_policy"):
            reason = "Newer than current Existing Policy" if is_newer_than_existing else "Looks like the Renewal Policy"
            assigned[p_idx] = ("renewal_policy", reason)
            used_in_batch.add("renewal_policy")
        elif "existing_policy" not in occupied_slots and not info["is_renewal_name_hint"] and _slot_available("existing_policy"):
            reason = "Scanned PDF — placed in Existing Policy (please double-check)" if info["is_scanned"] else "Placed as Existing Policy"
            assigned[p_idx] = ("existing_policy", reason)
            used_in_batch.add("existing_policy")
        elif "existing_policy" in occupied_slots and "renewal_policy" not in occupied_slots and _slot_available("renewal_policy"):
            assigned[p_idx] = ("renewal_policy", "Existing Policy already filled — placed in Renewal Policy")
            used_in_batch.add("renewal_policy")
        else:
            free_slot = next((s for s in _SLOT_ORDER if _slot_available(s)), None)
            if free_slot is None:
                if not allow_overwrite:
                    preferred = "renewal_policy" if "existing_policy" in occupied_slots else "existing_policy"
                    raise AppError(
                        f"{_SLOT_LABELS[preferred]} already has a PDF. Use Replace on that slot or remove it first.",
                        409,
                    )
                free_slot = next((s for s in _SLOT_ORDER if s not in used_in_batch), "existing_policy")
            assigned[p_idx] = (free_slot, "Placed in next empty box — please check")
            used_in_batch.add(free_slot)

    return [(it, assigned[idx][0], assigned[idx][1]) for idx, it in enumerate(inspected)]


def smart_upload_session_documents(
    db: Session,
    settings: Settings,
    *,
    session_id: str,
    files: list[tuple[str, bytes]],
    user_id: str | None,
    user_email: str | None,
    allow_overwrite: bool = False,
    auto_extract: bool = False,
) -> dict[str, Any]:
    """Upload 1–3 PDFs, auto-place into unoccupied boxes without silently overwriting."""
    if not files:
        raise AppError("Please choose at least 1 PDF to upload.", 400)
    if len(files) > 3:
        raise AppError("Upload up to 3 PDFs at a time (Existing Policy, Renewal Quote, Renewal Policy).", 400)

    session_obj = get_active_session(db, session_id)
    _assert_session_unlocked_for_extract(session_obj)

    inspected: list[dict[str, Any]] = []
    for filename, raw_bytes in files:
        clean_bytes, page_count = _validate_and_scan_pdf(raw_bytes, filename, settings)
        info = _inspect_pdf_for_slot(clean_bytes, filename)
        inspected.append({
            "filename": _safe_filename(filename),
            "clean_bytes": clean_bytes,
            "page_count": page_count,
            "info": info,
        })

    occupied_slots = {d.slot for d in (session_obj.documents or []) if d.deleted_at is None}
    plan = _assign_slots(inspected, occupied_slots, session_obj.existing_period_to, allow_overwrite=allow_overwrite)
    bucket_name = (getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs") or "risklocker-nonmotor-pdfs").strip()
    storage = SupabaseStorage(settings, bucket=bucket_name)

    now = utcnow()
    placements: list[dict[str, Any]] = []
    replaced_any = False
    for item, target_slot, reason in plan:
        object_key = f"sessions/{session_obj.id}/{target_slot}/{uuid4()}-{item['filename']}"
        try:
            stored = storage.upload_pdf(object_key, item["clean_bytes"], max_bytes=NON_MOTOR_MAX_PDF_BYTES)
        except StorageError as exc:
            raise AppError(f"Failed to store Non-Motor PDF: {exc}", 502) from exc

        next_rev = _next_slot_revision(db, session_obj.id, target_slot)
        had_prior = _soft_retire_active_slot_docs(db, session_obj.id, target_slot, now, delete_reason="replaced_revision")
        if had_prior or target_slot == "existing_policy":
            replaced_any = True
        p_end = item["info"]["period_end"]
        db.add(
            NonMotorSessionDocument(
                session_id=session_obj.id,
                slot=target_slot,
                original_filename=item["filename"],
                storage_bucket=stored.bucket,
                object_key=stored.object_key,
                file_size_bytes=stored.size_bytes,
                sha256=stored.sha256,
                page_count=item["page_count"],
                revision_number=next_rev,
                delete_reason="manual",
                extraction_status="uploaded",
                extraction_error=None,
                extracted_payload={},
                extraction_meta={
                    "placement": {
                        "reason": reason,
                        "detected_role": "renewal_quotation" if item["info"]["is_quote"] else "policy_schedule",
                        "period_end": p_end.isoformat() if p_end else None,
                        "is_scanned": bool(item["info"]["is_scanned"]),
                    }
                },
                uploaded_by_user_id=user_id,
                uploaded_by_email=user_email,
            )
        )
        reset_stale_slot_signoffs(session_obj, target_slot)
        placements.append({
            "filename": item["filename"],
            "slot": target_slot,
            "slot_label": _SLOT_LABELS[target_slot],
            "reason": reason,
        })

    if session_obj.status == "draft":
        session_obj.status = "in_progress"
    if replaced_any:
        _reset_session_comparison(session_obj, now)
    else:
        session_obj.updated_at = now
    db.flush()
    sync_session_ledger_fields(db, get_active_session(db, session_id))
    db.commit()
    if auto_extract:
        session_detail = start_all_slots_extraction(
            db,
            settings,
            session_id=session_id,
            actor_user_id=user_id,
            only_unextracted=True,
        )
    else:
        session_detail = get_session_detail(db, session_id)
    return {"session": session_detail, "placements": placements}


def swap_or_move_slot_document(
    db: Session,
    *,
    session_id: str,
    from_slot: str,
    to_slot: str,
) -> dict[str, Any]:
    """Move or atomically swap documents between two slots (safe with partial unique index)."""
    src_slot = validate_slot(from_slot)
    dst_slot = validate_slot(to_slot)
    session_obj = get_active_session(db, session_id)
    _assert_session_unlocked_for_extract(session_obj)
    if src_slot == dst_slot:
        return get_session_detail(db, session_id)

    doc_from = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_obj.id,
            NonMotorSessionDocument.slot == src_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if doc_from is None:
        raise AppError("No PDF found in the source box to move.", 404)
    doc_to = db.scalar(
        select(NonMotorSessionDocument).where(
            NonMotorSessionDocument.session_id == session_obj.id,
            NonMotorSessionDocument.slot == dst_slot,
            NonMotorSessionDocument.deleted_at.is_(None),
        )
    )
    if doc_from.extraction_status == "extracting" or (doc_to is not None and doc_to.extraction_status == "extracting"):
        raise AppError("Wait for the current PDF reading to finish before moving boxes.", 409)

    now = utcnow()
    # Temporarily vacate active partial unique index uq_nm_session_documents_active_slot
    doc_from.deleted_at = now
    if doc_to is not None:
        doc_to.deleted_at = now
    db.flush()

    dst_rev = _next_slot_revision(db, session_obj.id, dst_slot)
    src_rev = _next_slot_revision(db, session_obj.id, src_slot)
    doc_from.slot = dst_slot
    doc_from.revision_number = dst_rev
    doc_from.deleted_at = None
    doc_from.updated_at = now
    if doc_to is not None:
        doc_to.slot = src_slot
        doc_to.revision_number = src_rev
        doc_to.deleted_at = None
        doc_to.updated_at = now
    db.flush()

    reset_stale_slot_signoffs(session_obj, src_slot)
    reset_stale_slot_signoffs(session_obj, dst_slot)
    _reset_session_comparison(session_obj, now)
    db.flush()
    sync_session_ledger_fields(db, get_active_session(db, session_id))
    db.commit()
    return get_session_detail(db, session_id)
