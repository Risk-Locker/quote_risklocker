"""Trash (soft-delete) handling for templates, our specials, variants, and client records.

Sessions share the existing uploaded-file trash flow in review_service.
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session, defer, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.models.enums import AccountStatus, Role
from app.models.tables import (
    ClientRecord,
    GeneratedPdfVersion,
    InsuranceTenure,
    OurSpecial,
    OurSpecialVariant,
    OutputTemplateConfig,
    QuotationDraft,
    RenderSnapshot,
    Session as SessionModel,
    TemplateAsset,
    TemplateRevision,
    TenureComparisonEntry,
    TrashRecord,
    UploadedFile,
)
from app.auth.rbac import can_view_owner_record
from app.services.review_service import list_trash
from app.services.upload_service import serialize_file


logger = logging.getLogger(__name__)


def _trash_entry(db: Session, user, entity_type: str, entity_id: str, original_status: str, retention_days: int) -> None:
    db.add(
        TrashRecord(
            entity_type=entity_type,
            entity_id=entity_id,
            original_status=original_status,
            deleted_by=user.id,
            purge_after=None,
        )
    )


def _soft_delete_item(
    db: Session,
    settings: Settings,
    user,
    item,
    entity_type: str,
    *,
    has_status: bool = True,
) -> None:
    if has_status and hasattr(item, "status"):
        item.status = AccountStatus.INACTIVE.value
    item.mark_deleted(settings.trash_retention_days)
    _trash_entry(db, user, entity_type, item.id, getattr(item, "status", "active"), settings.trash_retention_days)
    db.commit()


def _restore_item(
    db: Session,
    item,
    *,
    has_status: bool = True,
) -> None:
    if has_status and hasattr(item, "status"):
        item.status = AccountStatus.ACTIVE.value
    item.restore()
    db.commit()


def _list_trash_items(db: Session, model_cls):
    return list(
        db.scalars(
            select(model_cls)
            .where(model_cls.deleted_at.is_not(None))
            .order_by(model_cls.deleted_at.desc())
        ).all()
    )


# ---------------------------------------------------------------- templates

def delete_template(db: Session, settings: Settings, user, template_id: str) -> None:
    template = db.get(OutputTemplateConfig, template_id)
    if not template or template.deleted_at:
        raise AppError("Template not found.", 404)
    from app.services.template_config import normalize_template_config
    config = normalize_template_config(template.fixed_fields, template.name)
    if config.get("locked") or config.get("is_default"):
        raise AppError("The locked default template cannot be deleted. Copy it first.", 400)
    _soft_delete_item(db, settings, user, template, "template")


def restore_template(db: Session, user, template_id: str) -> None:
    template = db.get(OutputTemplateConfig, template_id)
    if not template or not template.deleted_at:
        raise AppError("Trash template not found.", 404)
    _restore_item(db, template)


def list_trash_templates(db: Session) -> list[OutputTemplateConfig]:
    return _list_trash_items(db, OutputTemplateConfig)


def purge_expired_templates(db: Session, now: datetime) -> int:
    # RL-DISABLED timed trash purge — disabled 2026-08-14; explicit permanent
    # deletion performs reference checks through the handlers below.
    return 0


# ---------------------------------------------------------------- our specials

def delete_special(db: Session, settings: Settings, user, special_id: str) -> None:
    special = db.get(OurSpecial, special_id)
    if not special or special.deleted_at:
        raise AppError("Our Special not found.", 404)
    for variant in special.variants:
        variant.status = AccountStatus.INACTIVE.value
        variant.mark_deleted(settings.trash_retention_days)
    _soft_delete_item(db, settings, user, special, "our_special")


def restore_special(db: Session, user, special_id: str) -> None:
    special = db.get(OurSpecial, special_id)
    if not special or not special.deleted_at:
        raise AppError("Trash Our Special not found.", 404)
    for variant in special.variants:
        variant.status = AccountStatus.ACTIVE.value
        variant.restore()
    _restore_item(db, special)


def delete_special_variant(db: Session, settings: Settings, user, variant_id: str) -> None:
    variant = db.get(OurSpecialVariant, variant_id)
    if not variant or variant.deleted_at:
        raise AppError("Variant not found.", 404)
    _soft_delete_item(db, settings, user, variant, "our_special_variant")


def restore_special_variant(db: Session, user, variant_id: str) -> None:
    variant = db.get(OurSpecialVariant, variant_id)
    if not variant or not variant.deleted_at:
        raise AppError("Trash variant not found.", 404)
    _restore_item(db, variant)


def list_trash_specials(db: Session) -> list[OurSpecial]:
    return _list_trash_items(db, OurSpecial)


def list_trash_variants(db: Session) -> list[OurSpecialVariant]:
    return _list_trash_items(db, OurSpecialVariant)


def purge_expired_specials(db: Session, now: datetime) -> int:
    return 0


# ---------------------------------------------------------------- client records

def delete_client_record(db: Session, settings: Settings, user, record_id: str) -> None:
    record = db.get(ClientRecord, record_id)
    if not record or record.deleted_at:
        raise AppError("Client record not found.", 404)
    _soft_delete_item(db, settings, user, record, "client_record", has_status=False)


def restore_client_record(db: Session, user, record_id: str) -> None:
    record = db.get(ClientRecord, record_id)
    if not record or not record.deleted_at:
        raise AppError("Trash client record not found.", 404)
    _restore_item(db, record, has_status=False)


def list_trash_client_records(db: Session) -> list[ClientRecord]:
    return _list_trash_items(db, ClientRecord)


def purge_expired_client_records(db: Session, now: datetime) -> int:
    return 0


# ---------------------------------------------------------------- template assets

def delete_template_asset(db: Session, settings: Settings, user, asset_id: str) -> None:
    from app.models.tables import TemplateAsset
    asset = db.get(TemplateAsset, asset_id)
    if not asset or asset.deleted_at:
        raise AppError("Asset not found.", 404)
    _soft_delete_item(db, settings, user, asset, "template_asset")


def restore_template_asset(db: Session, user, asset_id: str) -> None:
    from app.models.tables import TemplateAsset
    asset = db.get(TemplateAsset, asset_id)
    if not asset or not asset.deleted_at:
        raise AppError("Trash asset not found.", 404)
    _restore_item(db, asset)


def list_trash_template_assets(db: Session) -> list:
    from app.models.tables import TemplateAsset
    return _list_trash_items(db, TemplateAsset)


def purge_expired_template_assets(db: Session, now: datetime) -> int:
    return 0


# ---------------------------------------------------------------- insurance tenures (motor deals)

def soft_delete_tenure(
    db: Session,
    settings: Settings | None,
    user,
    tenure: InsuranceTenure,
    *,
    commit: bool = True,
) -> None:
    """Soft-delete a motor renewal tenure for 30-day Trash recovery without wiping linked files."""
    if tenure.deleted_at is not None:
        return
    retention_days = getattr(settings, "trash_retention_days", 30)
    original_status = tenure.status or "draft"
    tenure.mark_deleted(retention_days)
    tenure.is_discarded = True
    _trash_entry(db, user, "insurance_tenure", tenure.id, original_status, retention_days)

    child_sessions = list(
        db.scalars(select(SessionModel).where(SessionModel.tenure_id == tenure.id)).all()
    )
    for sess in child_sessions:
        if sess.status != "trash":
            sess.status = "trash"
        sess.is_tenure_active = False

    if commit:
        db.commit()


def restore_tenure(db: Session, user, tenure_id: str) -> None:
    """Restore a soft-deleted motor renewal tenure and reactivate its linked sessions."""
    _ = user
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or not tenure.deleted_at:
        raise AppError("Trash motor deal not found.", 404)

    tenure.restore()
    tenure.is_discarded = False
    _remove_trash_entries(db, "insurance_tenure", [tenure.id])

    child_sessions = list(
        db.scalars(select(SessionModel).where(SessionModel.tenure_id == tenure.id)).all()
    )
    for sess in child_sessions:
        if sess.status == "trash":
            sess.status = "ready"
        sess.is_tenure_active = True

    db.commit()


def list_trash_tenures(db: Session) -> list[InsuranceTenure]:
    return _list_trash_items(db, InsuranceTenure)


# ---------------------------------------------------------------- combined

def list_trash_categorized(db: Session, user, retention_days: int) -> dict:
    sessions = []
    for uploaded in list_trash(db, user):
        item = serialize_file(uploaded)
        sessions.append(item)

    templates = [
        {"id": t.id, "name": t.name, "deleted_at": t.deleted_at.isoformat() if t.deleted_at else None}
        for t in list_trash_templates(db)
    ]
    specials = [
        {
            "id": s.id,
            "label": s.label,
            "category": s.category,
            "deleted_at": s.deleted_at.isoformat() if s.deleted_at else None,
            "variant_count": sum(1 for v in s.variants if not v.deleted_at),
        }
        for s in list_trash_specials(db)
    ]
    variants = []
    for v in list_trash_variants(db):
        sp = db.get(OurSpecial, v.special_id) if v.special_id else None
        variants.append(
            {
                "id": v.id,
                "label": v.label,
                "special_label": sp.label if sp else "—",
                "deleted_at": v.deleted_at.isoformat() if v.deleted_at else None,
            }
        )
    records = [
        {"id": r.id, "insurer_no": r.insurer_no, "customer_name": r.customer_name, "vehicle_no": r.vehicle_no,
         "deleted_at": r.deleted_at.isoformat() if r.deleted_at else None}
        for r in list_trash_client_records(db)
    ]
    assets = [
        {"id": a.id, "label": a.label, "filename": a.filename, "folder": a.folder,
         "deleted_at": a.deleted_at.isoformat() if a.deleted_at else None}
        for a in list_trash_template_assets(db)
    ]
    tenures = [
        {
            "id": t.id,
            "vehicle_no": t.vehicle_no,
            "customer_name": t.customer_name,
            "stage": t.stage,
            "coverage_start_date": t.coverage_start_date.isoformat() if t.coverage_start_date else None,
            "coverage_end_date": t.coverage_end_date.isoformat() if t.coverage_end_date else None,
            "deleted_at": t.deleted_at.isoformat() if t.deleted_at else None,
        }
        for t in list_trash_tenures(db)
    ]
    return {
        "retention_policy": "manual_reference_aware_purge",
        "sessions": sessions,
        "templates": templates,
        "our_specials": specials,
        "our_special_variants": variants,
        "client_records": records,
        "assets": assets,
        "tenures": tenures,
    }


def purge_all_expired(db: Session, retention_days: int | None = None) -> int:
    return 0


# ---------------------------------------------------------------- permanent delete (empty trash)

def _remove_trash_entries(db: Session, entity_type: str, entity_ids: list[str]) -> None:
    if not entity_ids:
        return
    db.execute(delete(TrashRecord).where(TrashRecord.entity_type == entity_type, TrashRecord.entity_id.in_(entity_ids)))


def _require_admin_for_category(user) -> None:
    if user.role not in {Role.DEV.value, Role.ADMIN.value}:
        raise AppError("Only Admin can permanently delete these items.", 403)


def hard_delete_session_graph(
    db: Session,
    *,
    session_id: str | None = None,
    uploaded_file_id: str | None = None,
    storage=None,
    protect_covernote: bool = True,
    preserve_entry_id: str | None = None,
) -> dict[str, object]:
    """Permanently delete a session/upload and all dependent rows & storage PDFs.

    Works for both active and soft-deleted/trashed records. Never deletes Cover Notes
    when `protect_covernote=True`. Caller controls transaction commit.
    """
    from datetime import timezone
    from sqlalchemy import func
    from app.models.tables import (
        Batch,
        CorrectionMemory,
        DraftBenefitSelection,
        DraftSourceLineDecision,
        ExtractionBenefitLine,
        ExtractionRecord,
        Job,
        QuotationActivity,
        VehicleOwnership,
    )

    session_obj = db.get(SessionModel, session_id) if session_id else None
    if session_obj is None and uploaded_file_id:
        session_obj = db.scalar(select(SessionModel).where(SessionModel.uploaded_file_id == uploaded_file_id))

    resolved_uf_id = (
        (session_obj.uploaded_file_id if session_obj else None)
        or uploaded_file_id
    )
    uploaded = db.get(UploadedFile, resolved_uf_id) if resolved_uf_id else None
    if session_obj is None and uploaded is None:
        return {"deleted": False, "session_id": session_id, "uploaded_file_id": uploaded_file_id}

    if protect_covernote and session_obj is not None:
        is_cn = (getattr(session_obj, "document_type", None) or "").lower() == "covernote"
        sealed_tenure = db.scalar(
            select(InsuranceTenure.id).where(InsuranceTenure.covernote_session_id == session_obj.id)
        )
        if is_cn or sealed_tenure:
            raise AppError(
                "Issued Cover Notes cannot be replaced or deleted here. Unlink the Cover Note first.",
                409,
            )

    target_session_ids: list[str] = []
    if session_obj is not None:
        target_session_ids.append(session_obj.id)
    if uploaded is not None:
        for sid in db.scalars(select(SessionModel.id).where(SessionModel.uploaded_file_id == uploaded.id)).all():
            if sid not in target_session_ids:
                target_session_ids.append(sid)

    target_draft_ids: list[str] = []
    if session_obj is not None and session_obj.draft_id:
        target_draft_ids.append(session_obj.draft_id)
    if uploaded is not None:
        for did in db.scalars(select(QuotationDraft.id).where(QuotationDraft.uploaded_file_id == uploaded.id)).all():
            if did not in target_draft_ids:
                target_draft_ids.append(did)

    # Capture affected tenures & company IDs before deleting sessions so To Quote reconciles cleanly
    affected_tenure_cids: dict[str, set[str]] = {}
    if target_session_ids:
        from app.services.quote_task_service import (
            _build_company_lookup,
            _match_session_company_id,
        )

        _, _c_by_id, _c_by_norm = _build_company_lookup(db)
        for s_row in db.scalars(
            select(SessionModel)
            .options(selectinload(SessionModel.draft))
            .where(SessionModel.id.in_(target_session_ids))
        ).all():
            if s_row.tenure_id:
                s_cid = _match_session_company_id(s_row, _c_by_id, _c_by_norm)
                affected_tenure_cids.setdefault(s_row.tenure_id, set())
                if s_cid:
                    affected_tenure_cids[s_row.tenure_id].add(s_cid)

    # Cancel any active jobs cleanly before deleting rows
    now_utc = datetime.now(timezone.utc)
    if target_session_ids:
        db.execute(
            update(Job)
            .where(
                Job.session_id.in_(target_session_ids),
                Job.state.in_(["queued", "processing", "paused_quota", "paused_user"]),
                Job.cancelled_at.is_(None),
            )
            .values(state="cancelled", phase="deleted", cancelled_at=now_utc, completed_at=now_utc)
        )

    # Delete storage PDFs (best-effort; never block DB purge if storage file already gone)
    if storage is not None and uploaded is not None:
        if uploaded.storage_path:
            try:
                storage.delete_pdf(uploaded.storage_path)
            except Exception as exc:
                logger.warning("Could not delete source PDF %s during hard delete: %s", uploaded.storage_path, exc)
        for version in db.scalars(
            select(GeneratedPdfVersion)
            .where(GeneratedPdfVersion.uploaded_file_id == uploaded.id)
            .options(
                defer(GeneratedPdfVersion.draft_snapshot),
                defer(GeneratedPdfVersion.template_snapshot),
                defer(GeneratedPdfVersion.render_context_snapshot),
            )
        ).all():
            if version.storage_path:
                try:
                    storage.delete_pdf(version.storage_path)
                except Exception as exc:
                    logger.warning("Could not delete generated PDF %s during hard delete: %s", version.storage_path, exc)

    if uploaded is not None:
        client_ids = [
            r.id for r in db.scalars(select(ClientRecord).where(ClientRecord.uploaded_file_id == uploaded.id)).all()
        ]
        if client_ids:
            _remove_trash_entries(db, "client_record", client_ids)

    # 1. Clean up draft-dependent child records
    if target_draft_ids:
        db.execute(delete(RenderSnapshot).where(RenderSnapshot.draft_id.in_(target_draft_ids)))
        db.execute(delete(DraftSourceLineDecision).where(DraftSourceLineDecision.draft_id.in_(target_draft_ids)))
        selection_ids_to_delete = select(DraftBenefitSelection.id).where(DraftBenefitSelection.draft_id.in_(target_draft_ids))
        db.execute(delete(DraftSourceLineDecision).where(DraftSourceLineDecision.selection_id.in_(selection_ids_to_delete)))
        db.execute(
            update(DraftBenefitSelection)
            .where(DraftBenefitSelection.draft_id.in_(target_draft_ids))
            .values(superseded_by_id=None)
        )
        db.execute(delete(DraftBenefitSelection).where(DraftBenefitSelection.draft_id.in_(target_draft_ids)))

    # 2. Clean up session-dependent references & comparison entries
    if target_session_ids:
        db.execute(
            update(SessionModel)
            .where(SessionModel.duplicate_of_session_id.in_(target_session_ids))
            .values(duplicate_of_session_id=None)
        )
        db.execute(
            update(InsuranceTenure)
            .where(InsuranceTenure.covernote_session_id.in_(target_session_ids))
            .values(covernote_session_id=None)
        )
        db.execute(
            update(VehicleOwnership)
            .where(VehicleOwnership.source_session_id.in_(target_session_ids))
            .values(source_session_id=None)
        )
        entry_del = delete(TenureComparisonEntry).where(TenureComparisonEntry.session_id.in_(target_session_ids))
        if preserve_entry_id:
            entry_del = entry_del.where(TenureComparisonEntry.id != preserve_entry_id)
        db.execute(entry_del)
        if preserve_entry_id:
            db.execute(
                update(TenureComparisonEntry)
                .where(
                    TenureComparisonEntry.id == preserve_entry_id,
                    TenureComparisonEntry.session_id.in_(target_session_ids),
                )
                .values(session_id=None)
            )
        db.execute(delete(QuotationActivity).where(QuotationActivity.session_id.in_(target_session_ids)))
        db.execute(delete(Job).where(Job.session_id.in_(target_session_ids)))

    batch_id = uploaded.batch_id if uploaded is not None else None
    if uploaded is not None:
        ext_ids = select(ExtractionRecord.id).where(ExtractionRecord.uploaded_file_id == uploaded.id)
        db.execute(delete(ExtractionBenefitLine).where(ExtractionBenefitLine.extraction_record_id.in_(ext_ids)))
        db.execute(delete(Job).where(Job.uploaded_file_id == uploaded.id))
        db.execute(delete(ClientRecord).where(ClientRecord.uploaded_file_id == uploaded.id))
        db.execute(delete(SessionModel).where(SessionModel.uploaded_file_id == uploaded.id))
        db.execute(delete(CorrectionMemory).where(CorrectionMemory.uploaded_file_id == uploaded.id))
        db.execute(delete(GeneratedPdfVersion).where(GeneratedPdfVersion.uploaded_file_id == uploaded.id))
        db.execute(delete(ExtractionRecord).where(ExtractionRecord.uploaded_file_id == uploaded.id))
        db.execute(delete(QuotationDraft).where(QuotationDraft.uploaded_file_id == uploaded.id))
        _remove_trash_entries(db, "uploaded_file", [uploaded.id])
        db.execute(delete(UploadedFile).where(UploadedFile.id == uploaded.id))
    elif target_session_ids:
        db.execute(delete(SessionModel).where(SessionModel.id.in_(target_session_ids)))
        if target_draft_ids:
            db.execute(delete(QuotationDraft).where(QuotationDraft.id.in_(target_draft_ids)))

    if batch_id:
        remaining = db.scalar(select(func.count(UploadedFile.id)).where(UploadedFile.batch_id == batch_id)) or 0
        if remaining == 0:
            db.execute(delete(Batch).where(Batch.id == batch_id))

    if affected_tenure_cids:
        from app.services.quote_task_service import reconcile_tenure_after_quote_change

        db.flush()
        for tid, cids in affected_tenure_cids.items():
            t_obj = db.get(InsuranceTenure, tid)
            if t_obj is not None and t_obj.deleted_at is None:
                reconcile_tenure_after_quote_change(
                    db,
                    t_obj,
                    company_ids=cids,
                    mark_skipped_company_ids=set(),
                    removed_session_ids=set(target_session_ids),
                )

    db.flush()
    return {
        "deleted": True,
        "session_ids": target_session_ids,
        "uploaded_file_id": uploaded.id if uploaded else None,
    }


def replace_superseded_slot_sessions(
    db: Session,
    *,
    tenure: InsuranceTenure,
    session: SessionModel,
    is_ref_case: bool,
    storage=None,
) -> list[str]:
    """Permanently delete older non-covernote sessions occupying the same (company, is_ref) slot in `tenure`."""
    from app.domain.quote_sync_engine import resolve_session_company_id
    from app.extraction.referred_case import is_referred_case_session
    from app.models.tables import InsuranceCompany

    draft = getattr(session, "draft", None)
    incoming_cid = resolve_session_company_id(session) or (str(draft.company_id) if (draft and draft.company_id) else None)
    clean_comp = (session.detected_company or "").strip().lower()
    if not clean_comp and incoming_cid:
        comp_obj = db.get(InsuranceCompany, incoming_cid)
        if comp_obj and comp_obj.name:
            clean_comp = comp_obj.name.strip().lower()

    if not (incoming_cid or clean_comp):
        return []

    existing_tenure_sessions = list(
        db.scalars(
            select(SessionModel).where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.id != session.id,
                or_(
                    SessionModel.document_type.is_(None),
                    SessionModel.document_type.notin_(["covernote", "unlinked_covernote"]),
                ),
            )
        ).all()
    )
    superseded_sessions: list[SessionModel] = []
    for other_s in existing_tenure_sessions:
        if tenure.covernote_session_id and other_s.id == tenure.covernote_session_id:
            continue
        other_is_ref = is_referred_case_session(other_s)
        if bool(other_is_ref) != bool(is_ref_case):
            continue
        other_cid = resolve_session_company_id(other_s)
        other_comp = (other_s.detected_company or "").strip().lower()
        same_company = bool(
            (incoming_cid and other_cid and str(incoming_cid) == str(other_cid))
            or (clean_comp and other_comp and clean_comp == other_comp)
        )
        if same_company:
            superseded_sessions.append(other_s)

    replaced_ids: list[str] = []
    for old_s in superseded_sessions:
        replaced_ids.append(old_s.id)
        hard_delete_session_graph(
            db,
            session_id=old_s.id,
            storage=storage,
            protect_covernote=True,
        )
    return replaced_ids


def permanent_delete_session(db: Session, user, uploaded_file_id: str, storage) -> None:
    uploaded = db.get(UploadedFile, uploaded_file_id)
    if not uploaded or not uploaded.deleted_at:
        raise AppError("Trash record not found.", 404)
    if not can_view_owner_record(db, user, uploaded.owner_id):
        raise AppError("You do not have permission to delete this record.", 403)
    hard_delete_session_graph(
        db,
        uploaded_file_id=uploaded.id,
        storage=storage,
        protect_covernote=False,
    )
    db.commit()


def permanent_delete_template(db: Session, user, template_id: str) -> None:
    _require_admin_for_category(user)
    template = db.get(OutputTemplateConfig, template_id)
    if not template or not template.deleted_at:
        raise AppError("Trash template not found.", 404)

    # Clean up child render snapshots associated with template revisions
    revisions = list(db.scalars(select(TemplateRevision).where(TemplateRevision.template_id == template.id)).all())
    rev_ids = [r.id for r in revisions] if revisions else []
    if rev_ids:
        db.execute(delete(RenderSnapshot).where(RenderSnapshot.template_revision_id.in_(rev_ids)))

    # Clean up child template revisions
    db.execute(delete(TemplateRevision).where(TemplateRevision.template_id == template.id))

    # Clear layout override references on drafts
    db.execute(update(QuotationDraft).where(QuotationDraft.layout_override_template_id == template.id).values(layout_override_template_id=None))

    _remove_trash_entries(db, "template", [template.id])
    db.delete(template)
    db.commit()


def permanent_delete_special(db: Session, user, special_id: str) -> None:
    _require_admin_for_category(user)
    special = db.get(OurSpecial, special_id)
    if not special or not special.deleted_at:
        raise AppError("Trash Our Special not found.", 404)
    variant_ids = [v.id for v in special.variants]
    for variant in list(special.variants):
        db.delete(variant)
    _remove_trash_entries(db, "our_special", [special.id])
    if variant_ids:
        _remove_trash_entries(db, "our_special_variant", variant_ids)
    db.delete(special)
    db.commit()


def permanent_delete_special_variant(db: Session, user, variant_id: str) -> None:
    _require_admin_for_category(user)
    variant = db.get(OurSpecialVariant, variant_id)
    if not variant or not variant.deleted_at:
        raise AppError("Trash variant not found.", 404)
    _remove_trash_entries(db, "our_special_variant", [variant.id])
    db.delete(variant)
    db.commit()


def permanent_delete_client_record(db: Session, user, record_id: str) -> None:
    _require_admin_for_category(user)
    record = db.get(ClientRecord, record_id)
    if not record or not record.deleted_at:
        raise AppError("Trash client record not found.", 404)
    _remove_trash_entries(db, "client_record", [record.id])
    db.delete(record)
    db.commit()


def permanent_delete_template_asset(db: Session, user, asset_id: str) -> None:
    _require_admin_for_category(user)
    asset = db.get(TemplateAsset, asset_id)
    if not asset or not asset.deleted_at:
        raise AppError("Trash asset not found.", 404)
    _remove_trash_entries(db, "template_asset", [asset.id])
    db.delete(asset)
    db.commit()


def permanent_delete_tenure(db: Session, user, tenure_id: str, storage=None) -> None:
    _ = storage
    _require_admin_for_category(user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or not tenure.deleted_at:
        raise AppError("Trash motor deal not found.", 404)

    # Clear self-referential links & unlink sessions before removing the tenure row
    db.execute(
        update(InsuranceTenure)
        .where(InsuranceTenure.previous_tenure_id == tenure.id)
        .values(previous_tenure_id=None)
    )
    db.execute(
        update(InsuranceTenure)
        .where(InsuranceTenure.superseded_by_tenure_id == tenure.id)
        .values(superseded_by_tenure_id=None)
    )
    db.execute(
        update(SessionModel)
        .where(SessionModel.tenure_id == tenure.id)
        .values(tenure_id=None, is_tenure_active=False)
    )
    db.execute(delete(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id))
    _remove_trash_entries(db, "insurance_tenure", [tenure.id])
    db.delete(tenure)
    db.commit()


def permanent_delete_trash_record(db: Session, user, trash_id: str, storage) -> None:
    """Permanently delete a single item from the trash using its TrashRecord ID."""
    trash_record = db.query(TrashRecord).filter(TrashRecord.id == trash_id).first()
    if not trash_record:
        raise AppError("Trash record not found.", 404)
        
    entity_type = trash_record.entity_type
    entity_id = trash_record.entity_id
    
    if entity_type == "uploaded_file":
        permanent_delete_session(db, user, entity_id, storage)
    elif entity_type == "output_template_config":
        permanent_delete_template(db, user, entity_id)
    elif entity_type == "our_special":
        permanent_delete_special(db, user, entity_id)
    elif entity_type == "our_special_variant":
        permanent_delete_special_variant(db, user, entity_id)
    elif entity_type == "client_record":
        permanent_delete_client_record(db, user, entity_id)
    elif entity_type == "template_asset":
        permanent_delete_template_asset(db, user, entity_id)
    elif entity_type == "insurance_tenure":
        permanent_delete_tenure(db, user, entity_id, storage)
    else:
        raise AppError(f"Unknown trash entity type: {entity_type}", 400)


def empty_all_trash(db: Session, user, storage) -> dict:
    """Permanently delete everything currently in the trash."""
    counts: dict[str, int] = {
        "sessions": 0,
        "templates": 0,
        "our_specials": 0,
        "our_special_variants": 0,
        "client_records": 0,
        "assets": 0,
        "tenures": 0,
    }

    for uploaded in list_trash(db, user):
        permanent_delete_session(db, user, uploaded.id, storage)
        counts["sessions"] += 1

    if user.role not in {Role.DEV.value, Role.ADMIN.value}:
        return counts

    for template in list_trash_templates(db):
        permanent_delete_template(db, user, template.id)
        counts["templates"] += 1
    for special in list_trash_specials(db):
        permanent_delete_special(db, user, special.id)
        counts["our_specials"] += 1
    for variant in list_trash_variants(db):
        parent_special = db.get(OurSpecial, variant.special_id) if variant.special_id else None
        if not parent_special or parent_special.deleted_at:
            continue
        permanent_delete_special_variant(db, user, variant.id)
        counts["our_special_variants"] += 1
    for record in list_trash_client_records(db):
        permanent_delete_client_record(db, user, record.id)
        counts["client_records"] += 1
    for asset in list_trash_template_assets(db):
        permanent_delete_template_asset(db, user, asset.id)
        counts["assets"] += 1
    for tenure in list_trash_tenures(db):
        permanent_delete_tenure(db, user, tenure.id, storage)
        counts["tenures"] += 1

    return counts
