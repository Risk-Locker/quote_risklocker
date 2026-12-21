"""Sessions API router."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, File, Form, Header, Query, Request, Response as FastAPIResponse, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import AuthContext, current_auth, current_auth_optional, current_user, ensure_trusted_origin, require_motor_portal_user, settings_dep
from app.core.audit import build_field_diff, record_audit_event
from app.services.realtime_hub import build_session_sync_targets, build_tenure_sync_targets, publish_realtime_update
from app.api.schemas import (
    BenefitAliasSaveRequest,
    BenefitCatalogSaveRequest,
    BenefitConceptSaveRequest,
    BulkClientRecordDeleteRequest,
    BulkUploadedFileDeleteRequest,
    BusinessCompanySaveRequest,
    BusinessProductSaveRequest,
    BusinessTierSaveRequest,
    CatalogContextRequest,
    CatalogOfferingSaveRequest,
    CatalogPublishRequest,
    ClientRecordUpdateRequest,
    CompanySaveRequest,
    CompanyAliasSaveRequest,
    CoverageTypeSaveRequest,
    DictionaryLearnRequest,
    DraftGenerateRequest,
    DraftUpdateRequest,
    ExtractionSettingsRequest,
    FieldAliasSaveRequest,
    GenerateSelectedRequest,
    GroundingChatRequest,
    LoginRequest,
    OurSpecialSaveRequest,
    OurSpecialVariantSaveRequest,
    PackageCloneRequest,
    PackagePlanItemsRequest,
    PackagePlanSaveRequest,
    PackageSaveRequest,
    RoadTaxRuleSaveRequest,
    RoadTaxCalculateRequest,
    BenefitProfileCreateRequest,
    BenefitProfileCloneRequest,
    BenefitProfileUpdateRequest,
    CompanyBenefitProfileCreateRequest,
    CompanyBenefitProfileCloneRequest,
    CompanyBenefitProfileUpdateRequest,
    CompanyBenefitConfigsUpdateRequest,
    CompanyBenefitConditionSaveRequest,
    CompanyMatrixDiffRequest,
    RecordBulkActionRequest,
    RecordSavedViewRequest,
    SegmentSaveRequest,
    TemplateSaveRequest,
    TemplateGroupSaveRequest,
    TemplatePublishRequest,
    TemplateSelectionImpactRequest,
    TemplateUpdateRequest,
    TrashDeleteForeverRequest,
    BulkDeleteRequest,
    BulkDownloadZipRequest,
    BulkQuotationStatusRequest,
    UserCreateRequest,
    UserPasswordChangeRequest,
    UserUpdateRequest,
    VariantMoveRequest,
    VehicleBrandSaveRequest,
    VehicleCategorySaveRequest,
    VehicleModelSaveRequest,
    VehicleSubcategorySaveRequest,
    WorkspacePatchRequest,
    VersionGenerationRequest,
    SessionRescanRequest,
    BenefitCardPresetSaveRequest,
    BenefitCardPresetCreateRequest,
    BusinessAssetUpdateRequest,
    BusinessAssetBulkDeleteRequest,
    BusinessAssetBulkMoveRequest,
    BusinessAssetFolderRenameRequest,
    BusinessAssetFolderDeleteRequest,
    CatalogOperationsPreviewRequest,
    CatalogOperationsApplyRequest,
    CopilotChatRequest,
    CopilotChatResponse,
    SessionCleanupRequest,
    ProfileCleanupRequest,
    QuotationActivityCreateRequest,
    QuotationStatusUpdateRequest,
    BackfillConfirmRequest,
    VehicleOwnershipResolutionRequest,
    UpdateSessionRequest,
)
from app.auth.cookies import clear_auth_cookies, set_auth_cookies
from app.auth.rbac import can_view_owner_record, require_role
from app.core.config import Settings, resolve_active_gemini_model
from app.core.errors import AppError
from app.extraction.company_resolution import build_companies_payload, resolve_company
from app.db.session import get_db
from app.models.enums import AccountStatus, Role, StorageStatus
from app.models.tables import (
    AuditEvent,
    CompanyAlias,
    FieldAlias,
    BusinessAsset,
    BenefitCardPreset,
    DraftBenefitSelection,
    DraftSourceLineDecision,
    ExtractionBenefitLine,
    ExtractionRecord,
    GeneratedPdfVersion,
    InsuranceCompany,
    InsuranceTenure,
    Job,
    OurSpecial,
    OurSpecialVariant,
    OutputTemplateConfig,
    QuotationDraft,
    StorageConnection,
    TenureComparisonEntry,
    UploadedFile,
    User,
    VehicleBrand,
    VehicleModel,
    new_id,
)
from app.services.admin_service import (
    copy_template,
    delete_field_alias,
    delete_template_group,
    delete_vehicle_brand,
    delete_vehicle_model,
    dictionary_contains,
    get_bulk_upload_limit,
    get_runner_fee_default,
    import_vehicles_workbook,
    learn_dictionary_value,
    list_template_groups,
    make_template_master,
    save_strategy_settings,
    serialize_special,
    serialize_template,
    serialize_templates_batch,
    set_bulk_upload_limit,
    set_runner_fee_default,
    update_template,
    upsert_company,
    upsert_field_alias,
    upsert_special,
    upsert_template,
    upsert_template_group,
    upsert_variant,
    move_variant,
    upsert_vehicle_brand,
    upsert_vehicle_model,
)
from app.services.trash_service import (
    delete_special,
    delete_special_variant,
)
from app.services.auth_service import (
    change_password,
    create_user,
    login_with_password,
    revoke_session,
    revoke_user_sessions,
    serialize_user,
    update_user,
)
from app.services.notification_service import (
    get_notifications,
    get_unread_count,
    mark_all_read,
    mark_read,
    serialize_notification,
)
from app.services.generation_service import (
    render_snapshot_preview_html,
    request_preview_render,
    request_version_generation,
)
from app.services.pdf_content import load_pdf_bytes, parse_byte_range
from app.services.review_service import (
    get_accessible_draft,
    move_to_trash,
    purge_expired_trash,
    restore_from_trash,
    serialize_draft,
    update_draft_fields,
)
from app.services.system_checks import get_system_checks
from app.services.template_assets import (
    _uploaded_assets as uploaded_assets_paged,
    count_uploaded_assets,
    delete_template_asset,
    folder_summary,
    list_template_assets,
    resolve_template_asset,
    upload_template_asset,
)
from app.services.job_service import cancel_job, serialize_job
from app.services.upload_service import serialize_batch
from app.services.upload_intake_service import create_queued_upload
from app.services.session_service import (
    get_session,
    get_session_filter_options,
    get_session_tab_counts,
    list_sessions,
    preload_session_templates,
    purge_test_sessions,
    serialize_session,
)
from app.services.quotation_activity_service import (
    backfill_existing_sessions,
    get_calendar_activities,
    get_insights_analytics,
    log_quotation_activity,
    preview_backfill_sessions,
    update_quotation_status,
)
from app.services.client_dossier_service import (
    get_client_dossiers,
)
from app.services.vehicle_tracking_service import (
    get_vehicle_history,
)
from app.services.workspace_service import apply_workspace_patch, build_workspace_snapshot, template_selection_impact
from app.services.workspace_service import workspace_capabilities
from app.services.workspace_source_service import get_source_evidence, get_source_pages, get_workspace_template_config
from app.services.template_revision_service import (
    list_page_profiles,
    list_published_templates,
    publish_template_revision,
    serialize_template_revision,
)
from app.services.client_record_service import (
    delete_view as delete_record_view,
    export_csv_bytes,
    get_record,
    list_records_page,
    list_saved_views,
    records_matching_ids,
    save_view as save_record_view,
    serialize_record,
    serialize_saved_view,
    set_records_archived,
    update_record,
)
from app.services.matrix_service import (
    get_company_matrix_data,
    generate_company_matrix_docx,
    generate_company_matrix_xlsx,
    diff_company_matrix,
)
from app.services.catalog_operations_service import (
    parse_catalog_intent,
    preview_catalog_operations,
    apply_catalog_operations,
)
from app.services.road_tax_service import (
    calculate_breakdown,
    delete_rule as delete_road_tax_rule,
    export_csv_bytes as export_road_tax_csv,
    import_rules as import_road_tax_rules,
    list_rules,
    seed_standard_road_tax_rules,
    serialize_rule,
    upsert_rule as upsert_road_tax_rule,
)
from app.services.import_export import parse_tabular, parse_vehicles_workbook
from app.storage.supabase import StorageError, StorageNotFound, SupabaseStorage
from app.services.business_setup_service import (
    create_benefit_catalog,
    create_new_draft_revision,
    activate_benefit_profile,
    clone_benefit_profile,
    create_benefit_profile,
    delete_benefit_profile,
    list_benefit_profiles,
    update_benefit_profile,
    activate_company_profile,
    clone_company_profile,
    create_company_profile,
    delete_company_condition,
    delete_company_profile,
    get_catalog_workspace,
    get_business_company_workspace,
    get_company_benefit_configs,
    list_benefit_concepts,
    list_business_assets,
    list_business_asset_categories,
    batch_upload_business_assets,
    update_business_asset,
    replace_business_asset_file,
    bulk_move_business_assets,
    delete_business_asset,
    bulk_delete_business_assets,
    rename_business_asset_folder,
    delete_business_asset_folder,
    list_business_companies,
    list_company_aliases,
    list_company_conditions,
    list_company_profiles,
    list_source_documents,
    save_benefit_concept,
    save_company_condition,
    update_company_benefit_configs,
    update_company_profile,
    retire_benefit_concept,
    restore_benefit_concept,
    save_business_company,
    delete_business_company,
    save_business_product,
    delete_business_product,
    save_business_tier,
    delete_business_tier,
    save_company_alias,
    save_catalog_offering,
    remove_catalog_offering,
    publish_catalog_revision,
    retire_benefit_catalog,
    update_catalog_context,
    upload_business_asset,
    retire_company_alias,
)
from app.services.worker_health import worker_readiness
from app.services.benefit_setup_service import (
    clone_package,
    list_benefit_aliases,
    list_coverage_types,
    list_segments,
    list_vehicle_categories,
    list_vehicle_subcategories,
    retire_benefit_alias,
    retire_coverage_type,
    retire_package,
    retire_plan,
    retire_segment,
    retire_vehicle_category,
    retire_vehicle_subcategory,
    save_benefit_alias,
    save_coverage_type,
    save_package,
    save_plan,
    save_plan_items,
    save_segment,
    save_vehicle_category,
    save_vehicle_subcategory,
)
from app.services.global_benefit_profile_service import (
    activate_global_benefit_profile,
    auto_assign_category_assets,
    clone_global_benefit_profile,
    create_global_benefit_profile,
    delete_global_benefit_profile,
    get_global_benefit_profile_detail,
    list_global_benefit_profiles,
    save_global_benefit_profile_assets,
)
from app.services.benefit_template_preset_service import (
    create_custom_benefit_card_preset,
    delete_custom_benefit_card_preset,
    get_benefit_card_preset,
    list_benefit_card_presets,
    reset_benefit_card_preset,
    save_benefit_card_preset,
    set_default_benefit_card_preset,
)


from app.api.routers.common import DecimalNumberAPIRoute, _pdf_response

logger = logging.getLogger(__name__)

router = APIRouter(route_class=DecimalNumberAPIRoute, dependencies=[Depends(require_motor_portal_user)])

def load_pdf_bytes(record: Any, settings: Settings) -> bytes:
    import app.api.routes as routes
    if hasattr(routes, "load_pdf_bytes") and routes.load_pdf_bytes is not load_pdf_bytes:
        return routes.load_pdf_bytes(record, settings)
    from app.services.pdf_content import load_pdf_bytes as _default_load_pdf_bytes
    return _default_load_pdf_bytes(record, settings)


@router.post("/batches/upload")
async def upload_batch(
    files: list[UploadFile] = File(...),
    enhanced_reading: bool = Form(False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    # RL-DISABLED new batch upload — disabled 2026-08-13; legacy batch records remain readable.
    raise AppError("Multi-file upload is no longer available. Upload one PDF from the Upload page.", 410)



@router.post("/uploads", status_code=status.HTTP_202_ACCEPTED)
async def upload_one(
    file: UploadFile = File(...),
    enhanced_reading: bool = Form(False),
    is_test: bool = Form(False),
    tenure_id: str | None = Form(None),
    document_type: str | None = Form(None),
    document_mode: str | None = Form(None),
    upload_run_id: str | None = Form(None),
    upload_mode: str | None = Form(None),
    replace_session_id: str | None = Form(None),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    if replace_session_id:
        from app.models.tables import Session as QuotationSession

        old_sess = db.get(QuotationSession, replace_session_id)
        if not old_sess or not can_view_owner_record(db, user, old_sess.owner_id):
            raise AppError("Target session to replace was not found.", 404)
    if upload_run_id:
        from app.services.upload_run_service import _load_run_with_access

        _load_run_with_access(db, upload_run_id, user)

    clean_mode = (upload_mode or "").strip().lower()
    priority = 10 if clean_mode in {"single", "comparison"} else 100

    queued = await create_queued_upload(
        db,
        settings,
        owner_id=user.id,
        upload=file,
        idempotency_key=idempotency_key,
        enhanced_reading=enhanced_reading,
        is_test=is_test,
        tenure_id=tenure_id,
        document_type=document_type,
        document_mode=document_mode,
        upload_run_id=upload_run_id,
        priority=priority,
        replace_session_id=replace_session_id,
    )
    if upload_run_id:
        from app.services.upload_run_service import sync_upload_run_status

        sync_upload_run_status(db, upload_run_id)
        db.commit()

    res_payload: dict[str, Any] = {
        "session_id": queued.session.id,
        "job_id": queued.job.id,
        "uploaded_file_id": queued.uploaded_file.id,
        "created": queued.created,
    }
    if upload_run_id is not None:
        res_payload["upload_run_id"] = upload_run_id
    return res_payload


def _sql_queue_metrics_for_job(db: Session, job: Job) -> dict[str, int]:
    """Compute live SQL fair-share queue metrics without leaking in-memory objects."""
    if job.state not in {"queued", "paused_quota", "paused_user"} or not hasattr(db, "scalar"):
        return {}
    ahead = int(
        db.scalar(
            select(func.count(Job.id)).where(
                Job.job_type == job.job_type,
                Job.state == "queued",
                Job.cancelled_at.is_(None),
                (Job.priority < job.priority) | ((Job.priority == job.priority) & (Job.created_at < job.created_at)),
            )
        )
        or 0
    )
    total_pending = int(
        db.scalar(
            select(func.count(Job.id)).where(
                Job.job_type == job.job_type,
                Job.state.in_(["queued", "processing"]),
                Job.cancelled_at.is_(None),
            )
        )
        or 0
    )
    active_users = int(
        db.scalar(
            select(func.count(func.distinct(Job.owner_id))).where(
                Job.job_type == job.job_type,
                Job.state.in_(["queued", "processing"]),
                Job.cancelled_at.is_(None),
            )
        )
        or 0
    )
    return {
        "queue_position": ahead + 1,
        "active_users_count": active_users,
        "other_users_count": max(0, active_users - 1),
        "total_pending_jobs": total_pending,
    }


@router.get("/jobs/status")
@router.get("/uploads/jobs/status")
def jobs_batch_status(
    ids: str = Query(..., description="Comma-separated job IDs (max 200)"),
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),
) -> dict:
    """Durable batch job status endpoint scoped to the current user (max 200 IDs)."""
    raw_ids = [item.strip() for item in (ids or "").split(",") if item.strip()]
    if len(raw_ids) > 200:
        raise AppError("Batch job status accepts at most 200 job IDs per request.", 422)
    if not raw_ids:
        return {"jobs": {}, "items": []}

    rows = list(
        db.scalars(
            select(Job).where(
                Job.id.in_(raw_ids),
                Job.owner_id == _user.id,
            )
        ).all()
    )

    total_pending = (
        int(
            db.scalar(
                select(func.count(Job.id)).where(
                    Job.job_type == "extract_pdf",
                    Job.state.in_(["queued", "processing"]),
                    Job.cancelled_at.is_(None),
                )
            )
            or 0
        )
        if hasattr(db, "scalar")
        else len(rows)
    )
    active_users = (
        int(
            db.scalar(
                select(func.count(func.distinct(Job.owner_id))).where(
                    Job.job_type == "extract_pdf",
                    Job.state.in_(["queued", "processing"]),
                    Job.cancelled_at.is_(None),
                )
            )
            or 0
        )
        if hasattr(db, "scalar")
        else 1
    )

    jobs_map: dict[str, dict] = {}
    items_list: list[dict] = []
    for idx, job in enumerate(rows, start=1):
        serialized = serialize_job(job)
        serialized["status"] = serialized.get("state")
        if job.state in {"queued", "paused_quota", "paused_user"}:
            serialized["queue_position"] = idx
            serialized["active_users_count"] = active_users
            serialized["other_users_count"] = max(0, active_users - 1)
            serialized["total_pending_jobs"] = total_pending
        jobs_map[job.id] = serialized
        items_list.append(serialized)

    return {"jobs": jobs_map, "items": items_list}


@router.get("/jobs/{job_id}")
@router.get("/uploads/jobs/{job_id}")
def job_detail(job_id: str, db: Session = Depends(get_db), _user: User = Depends(current_user)) -> dict:
    job = db.get(Job, job_id)
    if not job:
        raise AppError("Job not found.", 404)
    serialized = serialize_job(job)
    serialized["status"] = serialized.get("state")
    serialized.update(_sql_queue_metrics_for_job(db, job))

    return {
        "job": serialized,
        "state": serialized.get("state"),
        "status": serialized.get("state"),
    }


@router.post("/upload-runs", status_code=status.HTTP_201_CREATED)
def upload_runs_create(
    payload: dict = Body(default={}),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.upload_run_service import create_upload_run

    run = create_upload_run(
        db,
        owner_id=user.id,
        title=str((payload or {}).get("title") or "Upload Batch"),
        mode=str((payload or {}).get("mode") or "bulk"),
        tenure_id=(payload or {}).get("tenure_id"),
        is_test=bool((payload or {}).get("is_test", False)),
        total_files=int((payload or {}).get("total_files") or 0),
    )
    return {
        "run": {
            "id": run.id,
            "owner_id": run.owner_id,
            "title": run.title,
            "mode": run.mode,
            "status": run.status,
            "tenure_id": run.tenure_id,
            "is_test": run.is_test,
            "total_files": run.total_files,
            "created_at": run.created_at.isoformat() if run.created_at else None,
        }
    }


@router.get("/upload-runs")
def upload_runs_list(
    mode: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    from app.services.upload_run_service import list_upload_runs

    return list_upload_runs(
        db,
        user=user,
        mode=mode,
        status=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/upload-runs/{run_id}")
def upload_run_detail(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    from app.services.upload_run_service import get_upload_run_detail

    return get_upload_run_detail(db, run_id=run_id, user=user)


@router.post("/upload-runs/{run_id}/pause")
def upload_run_pause(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.upload_run_service import pause_upload_run

    return pause_upload_run(db, run_id=run_id, user=user)


@router.post("/upload-runs/{run_id}/resume")
def upload_run_resume(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.upload_run_service import resume_upload_run

    return resume_upload_run(db, run_id=run_id, user=user)


@router.post("/upload-runs/{run_id}/retry-failed")
def upload_run_retry_failed(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.upload_run_service import retry_failed_upload_run

    return retry_failed_upload_run(db, run_id=run_id, user=user)


@router.delete("/upload-runs/{run_id}")
def upload_run_delete(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.upload_run_service import delete_upload_run

    return delete_upload_run(db, run_id=run_id, user=user)



@router.post("/jobs/{job_id}/cancel")
def job_cancel(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    job = db.get(Job, job_id)
    if not job:
        raise AppError("Job not found.", 404)
    cancel_job(db, job)
    return {"job": serialize_job(job)}



@router.get("/batches/{batch_id}")
def batch_detail(batch_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from app.models.tables import Batch

    batch = db.scalar(select(Batch).where(Batch.id == batch_id).options(selectinload(Batch.files).selectinload(UploadedFile.draft)))
    if not batch or batch.deleted_at:
        raise AppError("Batch not found.", 404)
    if not can_view_owner_record(db, user, batch.owner_id):
        raise AppError("You do not have permission to view this batch.", 403)
    return {"batch": serialize_batch(batch)}



@router.get("/drafts/{draft_id}")
def draft_detail(draft_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    draft = get_accessible_draft(db, user, draft_id)
    return {"draft": serialize_draft(draft, db)}



@router.patch("/drafts/{draft_id}")
def draft_update(
    draft_id: str,
    payload: DraftUpdateRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    from app.models.tables import Session as SessionModel
    from app.services.session_service import touch_session_activity

    draft = update_draft_fields(
        db,
        user,
        draft_id,
        payload.fields,
        template_id=payload.template_id,
        layout_override=payload.layout_override,
    )
    sess_rt = db.scalar(select(SessionModel).where(SessionModel.draft_id == draft_id)) if hasattr(db, "scalar") else None
    from app.services.workspace_value_verifier import safe_run_verification, verify_quotation_draft_values

    verification_res = safe_run_verification(db, verify_quotation_draft_values, draft=draft, session=sess_rt)
    touch_session_activity(db, sess_rt, user)
    record_audit_event(
        db,
        user.id,
        "draft.update",
        "quotation_draft",
        draft_id,
        {"updated_fields": payload.fields, "template_id": payload.template_id},
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="workspace",
        resource_id=draft_id,
        actor=user,
        summary="Draft updated",
        extra_scopes=("sessions", "comparison"),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {"draft": serialize_draft(draft, db), "verification": verification_res}



@router.post("/drafts/{draft_id}/generate")
def draft_generate(draft_id: str, payload: DraftGenerateRequest | None = None, db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    # RL-DISABLED legacy direct generation — disabled 2026-08-13; use the exact-revision session endpoint.
    raise AppError("Generate PDFs only from the final session Preview step.", 410)


@router.post("/drafts/{draft_id}/preview-png")
def draft_preview_png(draft_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    # RL-DISABLED request-local Chromium preview — disabled 2026-08-13; canonical queued preview is a later endpoint.
    raise AppError("This legacy preview endpoint is no longer available.", 410)


@router.post("/drafts/generate-selected")
def generate_selected(payload: GenerateSelectedRequest, db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    # RL-DISABLED batch generation — disabled 2026-08-13; generation belongs only to the final session step.
    raise AppError("Batch generation is no longer available. Review and generate each quotation from its final step.", 410)



@router.get("/sessions")
def sessions_list(
    search: str | None = None,
    company: str | None = None,
    staff_id: str | None = None,
    user_id: str | None = None,
    status: str | None = None,
    sort_by: str = "date_desc",
    type_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    effective_user_id = staff_id or user_id
    sessions, total = list_sessions(
        db,
        user.id,
        search=search,
        company=company,
        staff_id=effective_user_id,
        status=status,
        sort_by=sort_by,
        type_filter=type_filter,
        limit=min(max(limit, 1), 100),
        offset=max(offset, 0),
    )
    filter_options = get_session_filter_options(db) if offset == 0 else {"companies": [], "users": [], "staff": []}
    tab_counts = get_session_tab_counts(db)
    preloaded_templates = preload_session_templates(db, sessions)

    # Batch-load tenure subagent assignments for session list cards (zero N+1)
    t_ids = list({s.tenure_id for s in sessions if s.tenure_id and not s.is_test})
    subagent_by_tenure: dict[str, dict] = {}
    if t_ids:
        from app.models.tables import CustomerAccount, InsuranceTenure, TrackedVehicle
        from app.services.subagent_service import serialize_subagent_assignment
        from sqlalchemy.orm import selectinload

        ten_rows = list(
            db.scalars(
                select(InsuranceTenure)
                .options(
                    selectinload(InsuranceTenure.subagent),
                    selectinload(InsuranceTenure.customer).selectinload(CustomerAccount.subagent),
                    selectinload(InsuranceTenure.tracked_vehicle).selectinload(TrackedVehicle.subagent),
                )
                .where(InsuranceTenure.id.in_(t_ids))
            ).all()
        )
        for tr in ten_rows:
            subagent_by_tenure[tr.id] = serialize_subagent_assignment(
                tr,
                tr.tracked_vehicle,
                tr.customer,
            )

    serialized = []
    for s in sessions:
        item = serialize_session(s, preloaded_templates=preloaded_templates)
        if s.tenure_id and not s.is_test and s.tenure_id in subagent_by_tenure:
            item["subagent"] = subagent_by_tenure[s.tenure_id]
        serialized.append(item)

    return {
        "sessions": serialized,
        "total": total,
        "tab_counts": tab_counts,
        "filter_options": filter_options,
    }


@router.post("/sessions/test-sandbox/purge")
def sessions_purge_test_sandbox(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    purged_count = purge_test_sessions(db)
    return {"status": "success", "purged_count": purged_count}



@router.post("/sessions/bulk-delete")
def sessions_bulk_delete(
    payload: BulkDeleteRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.models.tables import Session as SessionModel
    from app.services.trash_service import hard_delete_session_graph

    deleted_ids: list[str] = []
    skipped_ids: list[str] = []
    storage = SupabaseStorage(settings)
    for sid in payload.item_ids:
        sess = db.get(SessionModel, sid)
        if not sess or not can_view_owner_record(db, user, sess.owner_id):
            continue
        if getattr(sess, "document_type", None) == "covernote":
            skipped_ids.append(sid)
            continue
        try:
            hard_delete_session_graph(
                db,
                session_id=sid,
                storage=storage,
                protect_covernote=True,
            )
            deleted_ids.append(sid)
        except Exception:
            skipped_ids.append(sid)
    if deleted_ids:
        record_audit_event(
            db,
            user.id,
            "session.bulk_delete",
            "session",
            None,
            {"deleted_ids": deleted_ids, "skipped_ids": skipped_ids, "count": len(deleted_ids)},
            request=request,
        )
        db.commit()
    publish_realtime_update(
        scope="sessions",
        resource_id="all",
        actor=user,
        summary="Sessions deleted",
        extra_scopes=("comparison", "ledger"),
        origin_tab_id=x_client_tab_id,
    )
    return {"deleted": True, "deleted_ids": deleted_ids, "skipped_ids": skipped_ids}


@router.post("/sessions/bulk-status")
def sessions_bulk_status(
    payload: BulkQuotationStatusRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.quotation_activity_service import bulk_update_quotation_status

    res = bulk_update_quotation_status(
        db=db,
        session_ids=payload.session_ids,
        status=payload.status,
        miss_reason=payload.miss_reason,
        won_premium=payload.won_premium,
        notes=payload.notes,
        user_id=user.id,
        coverage_start_date=payload.coverage_start_date,
        coverage_end_date=payload.coverage_end_date,
    )
    publish_realtime_update(scope="sessions", resource_id="all", actor=user, summary="Session statuses updated", extra_scopes=("comparison", "ledger"), origin_tab_id=x_client_tab_id)
    return res



@router.post("/sessions/bulk-download-zip")
def sessions_bulk_download_zip(
    payload: BulkDownloadZipRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> Response:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    import io
    import re
    import zipfile
    from app.models.tables import GeneratedPdfVersion, Session as SessionModel, UploadedFile

    if not payload.session_ids:
        raise AppError("No sessions provided for bulk download.", 400)

    buf = io.BytesIO()
    file_count = 0
    used_filenames: set[str] = set()

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for sid in payload.session_ids:
            sess = db.get(SessionModel, sid)
            if not sess or sess.status == "trash":
                continue

            pdf_bytes: bytes | None = None
            gen_version = None
            if sess.draft_id:
                gen_version = db.scalar(
                    select(GeneratedPdfVersion)
                    .where(GeneratedPdfVersion.draft_id == sess.draft_id)
                    .order_by(GeneratedPdfVersion.version_number.desc())
                )

            if gen_version:
                try:
                    pdf_bytes = load_pdf_bytes(gen_version, settings)
                except Exception:
                    pdf_bytes = None

            if not pdf_bytes and sess.uploaded_file_id:
                up_file = db.get(UploadedFile, sess.uploaded_file_id)
                if up_file:
                    try:
                        pdf_bytes = load_pdf_bytes(up_file, settings)
                    except Exception:
                        pdf_bytes = None

            if not pdf_bytes:
                continue

            fields = sess.draft.fields if sess.draft and sess.draft.fields else {}
            plate = (fields.get("vehicle_no", {}).get("value") or "NOVIN").strip().upper().replace(" ", "")
            company = (sess.detected_company or fields.get("insurance_company", {}).get("value") or "Underwriter").strip().replace(" ", "_")
            qref = (sess.quotation_ref or fields.get("quotation_no", {}).get("value") or sess.id[:8]).strip()

            clean_name = re.sub(r"[^A-Za-z0-9_\-]", "_", f"{plate}_{company}_{qref}")[:60]
            filename = f"{clean_name}.pdf"

            idx = 2
            while filename in used_filenames:
                filename = f"{clean_name}_{idx}.pdf"
                idx += 1
            used_filenames.add(filename)

            zf.writestr(filename, pdf_bytes)
            file_count += 1

    if file_count == 0:
        raise AppError("None of the selected sessions have accessible PDF documents.", 404)

    buf.seek(0)
    zip_bytes = buf.getvalue()
    timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    download_name = f"Risklocker_Quotations_{timestamp_str}.zip"

    headers = {
        "Content-Disposition": f'attachment; filename="{download_name}"',
        "Content-Length": str(len(zip_bytes)),
    }
    return Response(content=zip_bytes, media_type="application/zip", headers=headers)



@router.get("/sessions/{session_id}")
def session_detail(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    session = get_session(db, session_id)
    return {"session": serialize_session(session)}



@router.patch("/sessions/{session_id}")
def update_session(
    session_id: str,
    payload: UpdateSessionRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    session = get_session(db, session_id)
    if not session or not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    before_state = {
        "document_type": session.document_type,
        "status": session.status,
        "detected_company": session.detected_company,
    }

    if payload.document_type:
        target_type = payload.document_type.lower().strip()
        if target_type not in ("covernote", "quotation"):
            raise AppError("Invalid document_type. Must be 'covernote' or 'quotation'.", 400)
        session.document_type = target_type

        if session.draft:
            from sqlalchemy.orm.attributes import flag_modified as _flag_modified

            opts = dict(session.draft.display_options or {})
            opts["document_type"] = target_type
            opts["document_type_manual_override"] = target_type
            session.draft.display_options = opts
            _flag_modified(session.draft, "display_options")

        if session.tenure_id:
            tenure = db.get(InsuranceTenure, session.tenure_id)
            if tenure:
                from app.services.insurance_tenure_service import (
                    seal_tenure_with_covernote,
                    unseal_tenure_covernote,
                )

                if target_type == "covernote":
                    seal_tenure_with_covernote(
                        db=db,
                        tenure=tenure,
                        session=session,
                        user_id=user.id,
                    )
                else:  # target_type == "quotation"
                    unseal_tenure_covernote(
                        db=db,
                        tenure=tenure,
                        session=session,
                    )

    if payload.status:
        session.status = payload.status
    if payload.detected_company:
        session.detected_company = payload.detected_company

    after_state = {
        "document_type": session.document_type,
        "status": session.status,
        "detected_company": session.detected_company,
    }
    diff = build_field_diff(before_state, after_state)
    if diff:
        record_audit_event(
            db,
            user.id,
            "session.update",
            "session",
            session.id,
            {"changes": diff},
            request=request,
        )
    db.commit()
    publish_realtime_update(
        scope="sessions",
        resource_id=session_id,
        actor=user,
        summary="Session updated",
        extra_scopes=("comparison", "ledger"),
        targets=build_session_sync_targets(session, db=db),
        origin_tab_id=x_client_tab_id,
    )
    return {"status": "success", "session": serialize_session(session), "document_type": session.document_type}




@router.post("/sessions/{session_id}/mark-checked")
def session_mark_checked(
    session_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Mark a quotation workspace (and its linked tenure) as Checked before sending to client."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.insurance_tenure_service import mark_tenure_checked
    from app.services.quotation_activity_service import log_quotation_activity
    from app.services.quote_task_service import mark_tenure_quote_task_checked

    session = get_session(db, session_id)
    if not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    if getattr(session, "is_test", False):
        raise AppError("Sandbox test sessions cannot be marked as Checked on the live ledger.", 400)
    if getattr(session, "document_type", "quotation") == "covernote":
        raise AppError("Cover Note documents cannot be marked as Checked.", 400)
    if not session.tenure_id:
        raise AppError("This quotation is not linked to a renewal tenure yet.", 400)

    tenure = db.get(InsuranceTenure, session.tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise AppError("Linked tenure not found.", 404)
    if tenure.covernote_session_id or tenure.stage in ("Issue Policy", "Close - Win", "Close - Lose"):
        raise AppError(
            f"Cannot mark as Checked because tenure is already in '{tenure.stage}' stage.",
            400,
        )

    now = datetime.now(timezone.utc)
    previous_stage = tenure.stage
    session.checked_at = now
    session.checked_by_id = user.id
    mark_tenure_quote_task_checked(db, tenure, session, user=user, now=now)
    mark_tenure_checked(db, tenure, user=user, session_id=session.id, advance_stage=True, now=now)

    company_label = session.detected_company or "Quotation"
    log_quotation_activity(
        db=db,
        session_id=session.id,
        action_type="quotation_checked",
        user_id=user.id,
        sent_to_client=False,
        summary=f"Marked quotation as Checked ({company_label})",
        status=session.quotation_status or "pending",
    )
    record_audit_event(
        db,
        user.id,
        "tenure.mark_checked",
        "insurance_tenure",
        tenure.id,
        {
            "session_id": session.id,
            "previous_stage": previous_stage,
            "stage": tenure.stage,
            "checked_at": tenure.checked_at.isoformat() if tenure.checked_at else None,
            "session_checked_at": session.checked_at.isoformat() if session.checked_at else None,
        },
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="ledger",
        resource_id=tenure.id,
        actor=user,
        summary="Quotation marked as Checked",
        extra_scopes=("comparison", "workspace"),
        targets=build_session_sync_targets(session, db=db),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return {
        "ok": True,
        "tenure_id": tenure.id,
        "stage": tenure.stage,
        "checked_at": tenure.checked_at.isoformat() if tenure.checked_at else None,
        "checked_by": user.name,
        "checked_session_id": tenure.checked_session_id,
        "session_checked_at": session.checked_at.isoformat() if session.checked_at else None,
        "session_checked_by": user.name,
    }


@router.post("/sessions/{session_id}/touch-activity")
def session_touch_activity(
    session_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.session_service import touch_session_activity

    session = get_session(db, session_id)
    if not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    touch_session_activity(db, session, user)
    db.commit()
    return {
        "ok": True,
        "session_id": session.id,
        "last_edited_at": session.last_edited_at.isoformat() if session.last_edited_at else None,
    }


@router.delete("/sessions/{session_id}")
def session_delete(
    session_id: str,
    permanent: bool = Query(default=True),
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    session = get_session(db, session_id)
    if not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    if getattr(session, "document_type", None) == "covernote":
        raise AppError(
            "Issued Cover Notes cannot be deleted from Sessions. Unlink it from the Comparison Ledger first.",
            400,
        )
    active_jobs = db.scalars(
        select(Job).where(
            Job.session_id == session_id,
            Job.state.in_(["queued", "processing"]),
        )
    ).all()
    for j in active_jobs:
        try:
            cancel_job(db, j)
        except Exception:
            pass

    sync_targets = build_session_sync_targets(session, db=db)
    detected_company = session.detected_company
    old_tenure_id = session.tenure_id
    from app.services.activity_change_log_service import record_serious_changes
    from app.services.quote_task_service import (
        _build_company_lookup,
        _match_session_company_id,
        reconcile_tenure_after_quote_change,
    )

    _, _c_by_id, _c_by_norm = _build_company_lookup(db)
    old_company_id = _match_session_company_id(session, _c_by_id, _c_by_norm)

    if permanent:
        from app.services.trash_service import hard_delete_session_graph

        hard_delete_session_graph(
            db,
            session_id=session_id,
            storage=SupabaseStorage(settings),
            protect_covernote=True,
        )
    else:
        if session.uploaded_file_id:
            try:
                move_to_trash(
                    db,
                    settings,
                    user,
                    session.uploaded_file_id,
                    commit=False,
                    ignore_if_deleted=True,
                )
            except Exception:
                pass
        session.status = "trash"
        session.is_tenure_active = False

    if old_tenure_id:
        old_tenure = db.get(InsuranceTenure, old_tenure_id)
        if old_tenure is not None and old_tenure.deleted_at is None:
            for orphan_ce in db.scalars(
                select(TenureComparisonEntry).where(
                    TenureComparisonEntry.tenure_id == old_tenure_id,
                    TenureComparisonEntry.session_id == session_id,
                )
            ).all():
                db.delete(orphan_ce)
            db.flush()
            reconcile_tenure_after_quote_change(
                db,
                old_tenure,
                company_ids={old_company_id} if old_company_id else set(),
                mark_skipped_company_ids=set(),
                removed_session_ids={session_id},
            )
            record_serious_changes(
                db,
                tenure=old_tenure,
                actor_id=getattr(user, "id", None),
                target_type="quotation",
                session_id=None if permanent else session_id,
                company_name=detected_company,
                changes=[
                    (
                        "quote_insurer_removed",
                        "Active Quote Session",
                        "Permanently Deleted" if permanent else "Deleted to Trash (Comparison & To Quote reset)",
                    )
                ],
            )

    record_audit_event(
        db,
        user.id,
        "session.delete",
        "session",
        session_id,
        {"detected_company": detected_company, "permanent": permanent},
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="sessions",
        resource_id=session_id,
        actor=user,
        summary="Session deleted",
        extra_scopes=("comparison", "ledger", "workspace"),
        targets=sync_targets,
        origin_tab_id=x_client_tab_id,
    )
    return {"deleted": True, "permanent": permanent, "session_id": session_id}



@router.get("/sessions/{session_id}/pdf")
def session_pdf(
    session_id: str,
    download: bool = Query(default=False),
    kind: Literal["auto", "source", "generated"] = Query(default="auto"),
    range_header: str | None = Header(default=None, alias="Range"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> Response:
    sess = get_session(db, session_id)
    if not can_view_owner_record(db, user, sess.owner_id):
        raise AppError("Session not found.", 404)

    if kind == "source":
        if sess.uploaded_file_id:
            uploaded = db.get(UploadedFile, sess.uploaded_file_id)
            if uploaded:
                return _pdf_response(load_pdf_bytes(uploaded, settings), uploaded.original_filename, range_header, download)
        raise AppError("Original uploaded source PDF is not available for this session.", 404)

    if sess.draft_id:
        gen_version = db.scalar(
            select(GeneratedPdfVersion)
            .where(GeneratedPdfVersion.draft_id == sess.draft_id)
            .order_by(GeneratedPdfVersion.version_number.desc())
        )
        if gen_version:
            return _pdf_response(load_pdf_bytes(gen_version, settings), gen_version.filename, range_header, download)

    if kind == "generated":
        raise AppError("Generated PDF is not available for this session.", 404)

    if sess.uploaded_file_id:
        uploaded = db.get(UploadedFile, sess.uploaded_file_id)
        if uploaded:
            return _pdf_response(load_pdf_bytes(uploaded, settings), uploaded.original_filename, range_header, download)

    raise AppError("No PDF document available for this session.", 404)


@router.get("/sessions/{session_id}/source-pdf")
def session_source_pdf(
    session_id: str,
    download: bool = Query(default=False),
    range_header: str | None = Header(default=None, alias="Range"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> Response:
    """Serve strictly the original uploaded underwriter PDF/document for a session."""
    return session_pdf(
        session_id=session_id,
        download=download,
        kind="source",
        range_header=range_header,
        db=db,
        settings=settings,
        user=user,
    )



@router.get("/sessions/{session_id}/workspace")
def session_workspace(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return {"workspace": build_workspace_snapshot(db, user, session_id)}



@router.post("/sessions/{session_id}/template-selection-impact")
def session_template_selection_impact(
    session_id: str,
    payload: TemplateSelectionImpactRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    return {
        "impact": template_selection_impact(
            db,
            user,
            session_id,
            template_revision_id=payload.template_revision_id,
            base_revision=payload.base_revision,
        )
    }



@router.get("/sessions/{session_id}/source-pages")
def session_source_pages(
    session_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    return get_source_pages(db, user, session_id, page=page, page_size=page_size)



@router.get("/sessions/{session_id}/evidence/{field_name}")
def session_field_evidence(
    session_id: str,
    field_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    return get_source_evidence(db, user, session_id, field_name)



@router.get("/sessions/{session_id}/template-config")
def session_template_config(
    session_id: str,
    response: FastAPIResponse,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    try:
        return {"template": get_workspace_template_config(db, user, session_id)}
    except AppError as err:
        if err.status_code == 409:
            return {"template": None}
        raise



@router.post("/sessions/{session_id}/extract-gemini")
def session_extract_gemini(
    session_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    from app.extraction.gemini_extractor import extract_with_gemini_sync, get_key_pool
    from app.services.catalog_review_service import initialize_catalog_review
    from app.models.tables import AppSetting, InsuranceCompany, BenefitConcept
    from app.extraction.db_lookups import get_db_packs, get_correction_memory

    session = get_session(db, session_id)
    if not session or not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    draft = db.get(QuotationDraft, session.draft_id)
    if not draft:
        raise AppError("Quotation draft not found.", 404)
    uploaded = db.get(UploadedFile, session.uploaded_file_id)
    if not uploaded:
        raise AppError("Uploaded file not found.", 404)

    pdf_bytes = load_pdf_bytes(uploaded, settings)

    company_rows = db.scalars(
        select(InsuranceCompany).where(InsuranceCompany.status == AccountStatus.ACTIVE.value)
    ).all()
    alias_rows = db.scalars(
        select(CompanyAlias).where(CompanyAlias.status == AccountStatus.ACTIVE.value)
    ).all()
    db_companies = build_companies_payload(company_rows, alias_rows)
    db_benefit_concepts = [
        {
            "concept_id": concept.id,
            "concept_key": concept.concept_key,
            "label": concept.label,
        }
        for concept in db.scalars(select(BenefitConcept)).all()
    ]

    from app.extraction.native_pdf import extract_native
    from app.core.workspace import qc_temp_directory

    doc_text = None
    try:
        with qc_temp_directory("gemini-re-extract-") as td:
            temp_pdf = td / "doc.pdf"
            temp_pdf.write_bytes(pdf_bytes)
            native = extract_native(temp_pdf)
            doc_text = native.raw_text
    except Exception:
        doc_text = None

    prompt_override = None
    setting = db.get(AppSetting, "ai_system_prompt")
    if setting and isinstance(setting.value, dict) and str(setting.value.get("text") or "").strip():
        prompt_override = str(setting.value["text"]).strip()

    gemini_res = extract_with_gemini_sync(
        pdf_bytes,
        document_text=doc_text,
        source_filename=uploaded.original_filename if uploaded else None,
        db_companies=db_companies,
        db_benefit_concepts=db_benefit_concepts,
        db_packs=get_db_packs(db),
        correction_memory=get_correction_memory(db, None),
        prompt_override=prompt_override,
    )
    if not gemini_res:
        keys_pool = get_key_pool()
        if not keys_pool.get_all_keys():
            raise AppError("No Gemini API key configured. Add a key in Settings or .env to enable AI extraction.", 400)
        err = keys_pool.get_last_error_message() or "Empty result returned"
        raise AppError(f"Gemini AI extraction failed: {err}", 502)

    from app.services.session_rescan_service import apply_gemini_result

    existing_ref = (draft.fields or {}).get("quotation_reference") or session.quotation_ref
    qref = str(existing_ref.get("value") if isinstance(existing_ref, dict) else existing_ref or "") or session.quotation_ref or ""
    extraction = db.scalar(select(ExtractionRecord).where(ExtractionRecord.uploaded_file_id == draft.uploaded_file_id))
    if extraction is None:
        extraction = ExtractionRecord(
            id=new_id(),
            uploaded_file_id=draft.uploaded_file_id,
            method_summary=["gemini_multimodal"],
            raw_text=doc_text or "",
            ocr_text="",
            page_text=[],
            words=[],
            blocks=[],
            tables=[],
            images=[],
            regions=[],
            candidates={},
            benefit_lines=[],
            company_resolution={},
            warnings=[],
            reading_quality="ready",
        )
        db.add(extraction)
        db.flush()

    apply_gemini_result(
        db=db,
        settings=settings,
        draft=draft,
        session=session,
        uploaded=uploaded,
        extraction=extraction,
        gemini_res=gemini_res,
        quotation_ref=qref,
        db_companies=db_companies,
        db_benefit_concepts=db_benefit_concepts,
        raw_text=doc_text or "",
    )
    db.commit()
    fields = draft.fields or {}

    pool = get_key_pool()
    stats = pool.get_quota_stats()
    return {
        "success": True,
        "message": f"Gemini AI extracted {len(fields)} fields successfully.",
        "quota": {
            "model": resolve_active_gemini_model(getattr(settings, "gemini_model", None)),
            "keys_count": stats["keys_count"],
            "rpm_limit": stats["rpm_limit"],
            "rpm_used": stats["rpm_used"],
            "rpm_remaining": stats["rpm_remaining"],
            "rpd_limit": stats["rpd_limit"],
            "rpd_used": stats["rpd_used"],
            "rpd_remaining": stats["rpd_remaining"],
            "percent_rpd_remaining": stats["percent_rpd_remaining"],
            "rpm_per_key": 15,
            "rpd_per_key": 1500,
            "total_rpd": stats["rpd_limit"],
            "active": True,
        },
        "gemini_result": gemini_res,
    }



@router.post("/sessions/{session_id}/redetect")
def session_redetect_start(
    session_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.redetect_job_service import start_session_redetect_job

    return start_session_redetect_job(db, session_id, user, settings)


@router.get("/redetect-jobs/{job_id}")
def redetect_job_status(
    job_id: str,
    user: User = Depends(current_user),
) -> dict:
    from app.services.redetect_job_service import get_redetect_job

    return {"job": get_redetect_job(job_id, user)}


@router.post("/redetect-jobs/{job_id}/cancel")
def redetect_job_cancel(
    job_id: str,
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.redetect_job_service import cancel_redetect_job

    return cancel_redetect_job(job_id, user)


class AssignSessionLedgerRequest(BaseModel):
    mode: Literal["existing", "create"]
    tenure_id: str | None = None
    as_ref: bool | None = None
    vehicle_no: str | None = None
    chassis_no: str | None = None
    customer_name: str | None = None
    car_brand: str | None = None
    car_model: str | None = None
    engine_cc: str | None = None
    manufacture_year: int | None = None
    coverage_start_date: str | None = None


@router.post("/sessions/{session_id}/assign-ledger")
def assign_session_ledger(
    session_id: str,
    payload: AssignSessionLedgerRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Bind an unassigned/quarantined session to an existing ledger or create a new ledger for it."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.extraction.referred_case import hydrate_referred_case_draft_from_ledger, is_referred_case_session
    from app.models.tables import (
        CustomerAccount,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TenureComparisonEntry,
        TrackedVehicle,
    )
    from app.services.customer_account_service import resolve_or_create_customer
    from app.services.insurance_tenure_service import resolve_or_create_tenure
    from app.services.marketing_comparison.materialize import materialize_comparison_entries
    from app.services.vehicle_tracking_service import (
        get_or_create_vehicle_tracking,
        is_unplated_or_provisional,
        normalize_chassis_strict,
        normalize_plate,
    )

    session = db.get(SessionModel, session_id)
    if not session or not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    draft = db.get(QuotationDraft, session.draft_id) if session.draft_id else None

    target_tenure: InsuranceTenure | None = None
    veh: TrackedVehicle | None = None
    cust_account: CustomerAccount | None = None

    if payload.mode == "existing":
        if not payload.tenure_id or not payload.tenure_id.strip():
            raise AppError("Please choose an existing ledger.", 422)
        target_tenure = db.get(InsuranceTenure, payload.tenure_id.strip())
        if not target_tenure or target_tenure.deleted_at is not None or target_tenure.is_discarded:
            raise AppError("Target ledger not found.", 404)
        veh = db.get(TrackedVehicle, target_tenure.tracked_vehicle_id) if target_tenure.tracked_vehicle_id else None
        cust_account = (
            db.get(CustomerAccount, target_tenure.customer_id)
            if target_tenure.customer_id
            else (db.get(CustomerAccount, veh.customer_id) if (veh and veh.customer_id) else None)
        )
    else:
        raw_vno = (payload.vehicle_no or "").strip()
        norm_plate = "" if is_unplated_or_provisional(raw_vno) else normalize_plate(raw_vno)
        strict_chassis = normalize_chassis_strict(payload.chassis_no) if payload.chassis_no else None
        if payload.chassis_no and payload.chassis_no.strip() and not strict_chassis:
            raw_clean = re.sub(r"[^A-Z0-9]", "", payload.chassis_no.strip().upper())
            if len(raw_clean) < 5:
                raise AppError("Please enter a valid Chassis / VIN (at least 5 alphanumeric characters).", 422)
            strict_chassis = raw_clean
        if not norm_plate and not strict_chassis:
            raise AppError("Please enter at least a Vehicle Plate No. or Chassis / VIN.", 422)

        cust_name = (payload.customer_name or "").strip()
        if cust_name:
            cust_account, _ = resolve_or_create_customer(db=db, raw_name=cust_name, raw_id=None)

        veh, _ = get_or_create_vehicle_tracking(
            db=db,
            vehicle_no=norm_plate or None,
            customer_name=cust_name or None,
            validity_date=payload.coverage_start_date or None,
            session_id=session.id,
            brand=payload.car_brand.strip() if (payload.car_brand and payload.car_brand.strip()) else None,
            model=payload.car_model.strip() if (payload.car_model and payload.car_model.strip()) else None,
            engine_cc=payload.engine_cc.strip() if (payload.engine_cc and payload.engine_cc.strip()) else None,
            chassis_no=strict_chassis,
            customer_id=cust_account.id if cust_account else None,
        )
        if payload.manufacture_year and veh and not veh.manufacture_year:
            veh.manufacture_year = payload.manufacture_year
        target_tenure = resolve_or_create_tenure(
            db=db,
            vehicle_no=norm_plate or "N/A",
            customer_name=cust_name or "Valued Client",
            start_date=payload.coverage_start_date or None,
            end_date=None,
            tracked_vehicle_id=veh.id if veh else None,
            customer_id=cust_account.id if cust_account else None,
            chassis_no=strict_chassis,
            created_by_id=user.id,
        )

    assert target_tenure is not None
    is_cn_session = (getattr(session, "document_type", None) or "").lower() == "covernote"
    cn_start = session.coverage_start_date
    cn_end = session.coverage_end_date
    if is_cn_session and draft is not None and isinstance(draft.fields, dict):
        from app.services.vehicle_tracking_service import parse_date_safe

        def _df_val(k: str) -> str:
            node = draft.fields.get(k)
            return str(node.get("value") or "").strip() if isinstance(node, dict) else str(node or "").strip()

        if cn_start is None:
            cn_start = parse_date_safe(_df_val("cover_start_date"))
        if cn_end is None:
            cn_end = parse_date_safe(_df_val("cover_end_date"))

    previous_tenure_id = session.tenure_id
    session.tenure_id = target_tenure.id
    session.is_tenure_active = True
    if veh:
        session.tracked_vehicle_id = veh.id
    if cust_account:
        session.customer_id = cust_account.id
    if is_cn_session:
        if cn_start is not None:
            session.coverage_start_date = cn_start
        elif session.coverage_start_date is None:
            session.coverage_start_date = target_tenure.coverage_start_date
        if cn_end is not None:
            session.coverage_end_date = cn_end
        elif session.coverage_end_date is None:
            session.coverage_end_date = target_tenure.coverage_end_date
    else:
        session.coverage_start_date = target_tenure.coverage_start_date
        session.coverage_end_date = target_tenure.coverage_end_date

    if draft is not None:
        opts = dict(draft.display_options or {})
        opts.pop("needs_ledger_assignment", None)
        opts.pop("unassigned_reason", None)
        opts.pop("candidate_tenure_ids", None)
        opts.pop("detected_ref_plate", None)
        if payload.as_ref is not None:
            opts["is_referred_case"] = bool(payload.as_ref)
        draft.display_options = opts
        flag_modified(draft, "display_options")
        if is_referred_case_session(session, draft=draft):
            hydrate_referred_case_draft_from_ledger(
                draft,
                tenure=target_tenure,
                veh=veh or target_tenure.tracked_vehicle,
                cust_account=cust_account or target_tenure.customer,
            )

    from app.services.trash_service import replace_superseded_slot_sessions

    replaced_session_ids: list[str] = []
    if is_cn_session:
        from app.services.insurance_tenure_service import seal_tenure_with_covernote

        seal_tenure_with_covernote(
            db=db,
            tenure=target_tenure,
            session=session,
            user_id=user.id,
            parsed_start=cn_start or session.coverage_start_date,
            parsed_end=cn_end or session.coverage_end_date,
            policy_number=getattr(session, "policy_number", None),
        )
    else:
        try:
            storage_inst = SupabaseStorage(settings)
        except Exception:
            storage_inst = None
        replaced_session_ids = replace_superseded_slot_sessions(
            db,
            tenure=target_tenure,
            session=session,
            is_ref_case=is_referred_case_session(session, draft=draft),
            storage=storage_inst,
        )

    session.tenure_version = 1
    session.duplicate_of_session_id = None
    session.duplicate_resolution = None
    target_tenure.last_activity_at = datetime.now(timezone.utc)

    # Auto-resolve stale upload_gate findings pointing to a prior/null tenure & clear stale mismatch flags
    from app.models.tables import AIVerificationFinding

    stale_findings = list(
        db.scalars(
            select(AIVerificationFinding).where(
                AIVerificationFinding.session_id == session.id,
                AIVerificationFinding.scope == "upload_gate",
                AIVerificationFinding.status == "open",
                AIVerificationFinding.conflict_type.in_(["company_name_mismatch", "plate_mismatch"]),
                or_(
                    AIVerificationFinding.tenure_id.is_(None),
                    AIVerificationFinding.tenure_id != target_tenure.id,
                ),
            )
        ).all()
    )
    now_utc = datetime.now(timezone.utc)
    for sf in stale_findings:
        sf.status = "resolved"
        sf.resolution_action = "reassigned_ledger"
        sf.resolution_note = "Auto-resolved on Assign Ledger."
        sf.resolved_at = now_utc
        sf.resolved_by_id = getattr(user, "id", None)
    db.flush()

    if draft is not None:
        remaining_blocking = db.scalar(
            select(AIVerificationFinding.id).where(
                AIVerificationFinding.session_id == session.id,
                AIVerificationFinding.status == "open",
                AIVerificationFinding.severity == "blocking",
            )
        )
        if not remaining_blocking:
            opts_clean = dict(draft.display_options or {})
            cleared_any = False
            for opt_k in ("ledger_plate_mismatch", "ai_verification_status", "ai_verification_finding_ids", "ai_verification_summary"):
                if opt_k in opts_clean:
                    opts_clean.pop(opt_k, None)
                    cleared_any = True
            if cleared_any:
                draft.display_options = opts_clean
                flag_modified(draft, "display_options")

    # Backfill projected next-year child tenures stuck as blank / "Valued Client"
    if target_tenure.customer_id or (
        target_tenure.customer_name
        and str(target_tenure.customer_name).strip().lower() not in {"", "valued client"}
    ):
        child_tenures = list(
            db.scalars(
                select(InsuranceTenure).where(
                    InsuranceTenure.previous_tenure_id == target_tenure.id,
                    InsuranceTenure.is_discarded.is_(False),
                    InsuranceTenure.deleted_at.is_(None),
                )
            ).all()
        )
        for child_t in child_tenures:
            child_cname = str(child_t.customer_name or "").strip().lower()
            if child_t.customer_id is None and child_cname in {"", "valued client"}:
                if target_tenure.customer_id:
                    child_t.customer_id = target_tenure.customer_id
                if target_tenure.customer_name and str(target_tenure.customer_name).strip().lower() not in {"", "valued client"}:
                    child_t.customer_name = target_tenure.customer_name

    db.flush()
    moved_from_tenure_id: str | None = None
    if previous_tenure_id and str(previous_tenure_id) != str(target_tenure.id):
        moved_from_tenure_id = str(previous_tenure_id)
        prev_tenure = db.get(InsuranceTenure, moved_from_tenure_id)
        if prev_tenure is not None and prev_tenure.deleted_at is None:
            for old_ce in db.scalars(
                select(TenureComparisonEntry).where(
                    TenureComparisonEntry.tenure_id == moved_from_tenure_id,
                    TenureComparisonEntry.session_id == session.id,
                )
            ).all():
                db.delete(old_ce)
            db.flush()
            from app.services.activity_change_log_service import record_serious_changes
            from app.services.quote_task_service import (
                _build_company_lookup,
                _match_session_company_id,
                reconcile_tenure_after_quote_change,
            )

            _, _c_by_id, _c_by_norm = _build_company_lookup(db)
            moved_cid = _match_session_company_id(session, _c_by_id, _c_by_norm)
            reconcile_tenure_after_quote_change(
                db,
                prev_tenure,
                company_ids={moved_cid} if moved_cid else set(),
                mark_skipped_company_ids=set(),
                removed_session_ids={session.id},
            )
            record_serious_changes(
                db,
                tenure=prev_tenure,
                actor_id=getattr(user, "id", None),
                target_type="quotation",
                session_id=session.id,
                company_name=session.detected_company,
                changes=[
                    (
                        "quote_reassigned_away",
                        prev_tenure.vehicle_no or "Previous Deal",
                        f"Moved to {target_tenure.vehicle_no}",
                    )
                ],
            )
    materialize_comparison_entries(db, str(target_tenure.id))
    if not is_cn_session:
        try:
            from app.services.quote_task_service import mark_tenure_quote_task_uploaded

            mark_tenure_quote_task_uploaded(db, target_tenure, session)
        except Exception as _qt_exc:
            logger.warning("Assign-ledger quote task sync note for tenure %s: %s", target_tenure.id, _qt_exc)
    db.commit()
    if moved_from_tenure_id:
        publish_realtime_update(
            scope="comparison",
            resource_id=moved_from_tenure_id,
            actor=user,
            summary="Quote moved to another ledger",
            extra_scopes=("ledger", "sessions", "workspace"),
            targets=build_tenure_sync_targets(db, moved_from_tenure_id),
            origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        )
    publish_realtime_update(
        scope="comparison",
        resource_id=str(target_tenure.id),
        actor=user,
        summary="Assigned upload to ledger",
        extra_scopes=("ledger", "sessions", "workspace"),
        targets=build_session_sync_targets(session, db=db),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_payload=(
            {
                "replaced_session_ids": replaced_session_ids,
                "replacement_session_id": session.id,
            }
            if replaced_session_ids
            else None
        ),
    )
    return {
        "status": "success",
        "session_id": session.id,
        "tenure_id": target_tenure.id,
        "vehicle_no": target_tenure.vehicle_no,
        "customer_name": target_tenure.customer_name,
        "is_referred_case": is_referred_case_session(session, draft=draft),
    }


@router.post("/sessions/{session_id}/rescan")
def session_rescan_endpoint(
    session_id: str,
    payload: SessionRescanRequest | None = None,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.session_rescan_service import rescan_session

    mode = payload.mode if payload else "in_place"
    engine = payload.engine if payload else "auto"
    res = rescan_session(
        db,
        session_id,
        user,
        settings,
        mode=mode,
        engine=engine,
    )
    try:
        from app.models.tables import Session as SessionModel
        from app.services.session_service import touch_session_activity

        sess_rt = db.get(SessionModel, session_id)
        if sess_rt:
            touch_session_activity(db, sess_rt, user)
            db.commit()
        publish_realtime_update(
            scope="workspace",
            resource_id=session_id,
            actor=user,
            summary="Quotation re-detected",
            targets=build_session_sync_targets(sess_rt, db=db),
            origin_tab_id=x_client_tab_id,
        )
    except Exception:
        pass
    return res



@router.patch("/drafts/{draft_id}/workspace")
def draft_workspace_patch(
    draft_id: str,
    payload: WorkspacePatchRequest,
    include_snapshot: bool = Query(default=False),
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    from app.models.tables import Session as SessionModel

    workspace = apply_workspace_patch(
        db,
        user,
        draft_id,
        base_revision=payload.base_revision,
        operations=payload.operations,
    )
    sess_rt = db.scalar(select(SessionModel).where(SessionModel.draft_id == draft_id)) if hasattr(db, "scalar") else None
    from app.services.workspace_value_verifier import safe_run_verification, verify_quotation_draft_values

    draft_obj = db.get(QuotationDraft, draft_id) if hasattr(db, "get") else None
    verification_res = (
        safe_run_verification(db, verify_quotation_draft_values, draft=draft_obj, session=sess_rt)
        if draft_obj is not None
        else {"status": "clean", "issue_count": 0, "blocking_count": 0, "warning_count": 0, "finding_ids": [], "issues": []}
    )
    if draft_obj is not None and hasattr(db, "commit"):
        db.commit()
    changed_field_keys = list(
        dict.fromkeys(
            p.replace("fields.", "")
            for p in (workspace.get("changed_paths") or [])
            if isinstance(p, str)
        )
    )
    publish_realtime_update(
        scope="workspace",
        resource_id=draft_id,
        actor=user,
        summary="Workspace saved",
        extra_scopes=("sessions", "comparison", "ledger"),
        targets=build_session_sync_targets(sess_rt, db=db),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        changed_fields=changed_field_keys,
        action_kind="workspace_patch",
    )
    result: dict[str, Any] = {"workspace": workspace, "verification": verification_res}
    if include_snapshot and sess_rt is not None:
        result["snapshot"] = build_workspace_snapshot(db, user, sess_rt.id)
    return result



@router.post("/sessions/{session_id}/versions", status_code=status.HTTP_202_ACCEPTED)
def session_generate_version(
    session_id: str,
    payload: VersionGenerationRequest,
    response: FastAPIResponse,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    resolved_key = idempotency_key or new_id()
    result = request_version_generation(
        db,
        user,
        session_id,
        draft_revision=payload.draft_revision,
        idempotency_key=resolved_key,
    )
    version = result.get("version")
    if version is not None:
        response.status_code = status.HTTP_200_OK
        return {
            "created": False,
            "version": {
                "id": version.id,
                "version_number": version.version_number,
                "draft_revision": version.draft_revision,
            },
        }
    response.status_code = status.HTTP_202_ACCEPTED
    return {"created": bool(result["created"]), "job": serialize_job(result["job"])}



@router.post("/sessions/{session_id}/preview-render")
def session_preview_render(
    session_id: str,
    payload: VersionGenerationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    snapshot = request_preview_render(
        db,
        user,
        session_id,
        draft_revision=payload.draft_revision,
    )
    return {
        "preview_id": snapshot.id,
        "context_hash": snapshot.context_hash,
        "preview_url": f"/previews/{snapshot.id}/html",
    }



@router.get("/extractions/{uploaded_file_id}")
def extraction_detail(uploaded_file_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    uploaded = db.scalar(select(UploadedFile).where(UploadedFile.id == uploaded_file_id).options(selectinload(UploadedFile.extraction_record)))
    if not uploaded or not uploaded.extraction_record:
        raise AppError("Extraction details not found.", 404)
    record = uploaded.extraction_record
    return {
        "extraction": {
            "uploaded_file_id": uploaded.id,
            "method_summary": record.method_summary,
            "page_text": record.page_text,
            "words": record.words,
            "blocks": record.blocks,
            "tables": record.tables,
            "images": record.images,
            "regions": record.regions,
            "candidates": record.candidates,
            "warnings": record.warnings,
            "reading_quality": record.reading_quality,
        }
    }



@router.get("/uploaded-files/{uploaded_file_id}/content")
@router.get("/quotations/files/{uploaded_file_id}/download")
@router.get("/quotations/files/{uploaded_file_id}/content")
def uploaded_file_content(
    uploaded_file_id: str,
    download: bool = Query(default=False),
    range_header: str | None = Header(default=None, alias="Range"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> Response:
    uploaded = db.get(UploadedFile, uploaded_file_id)
    if not uploaded or not can_view_owner_record(db, user, uploaded.owner_id):
        raise AppError("File not found.", 404)
    return _pdf_response(load_pdf_bytes(uploaded, settings), uploaded.original_filename, range_header, download)



@router.get("/generated-versions/{version_id}/content")
def generated_version_content(
    version_id: str,
    download: bool = Query(default=False),
    range_header: str | None = Header(default=None, alias="Range"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> Response:
    version = db.scalar(select(GeneratedPdfVersion).where(GeneratedPdfVersion.id == version_id).options(selectinload(GeneratedPdfVersion.draft)))
    if not version or not version.draft or not can_view_owner_record(db, user, version.draft.owner_id):
        raise AppError("File not found.", 404)
    return _pdf_response(load_pdf_bytes(version, settings), version.filename, range_header, download)



@router.get("/versions/{version_id}/pdf")
def version_pdf(
    version_id: str,
    download: bool = Query(default=True),
    range_header: str | None = Header(default=None, alias="Range"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> Response:
    version = db.scalar(
        select(GeneratedPdfVersion)
        .where(GeneratedPdfVersion.id == version_id)
        .options(selectinload(GeneratedPdfVersion.draft))
    )
    if not version or not version.draft or not can_view_owner_record(db, user, version.draft.owner_id):
        raise AppError("File not found.", 404)
    return _pdf_response(load_pdf_bytes(version, settings), version.filename, range_header, download)



@router.get("/sessions/{session_id}/ownership-conflict")
def get_session_ownership_conflict(
    session_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    from app.services.vehicle_tracking_service import check_vehicle_ownership_conflict
    return check_vehicle_ownership_conflict(db=db, session_id=session_id)



@router.post("/sessions/{session_id}/resolve-ownership")
def post_resolve_session_ownership(
    session_id: str,
    payload: VehicleOwnershipResolutionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.vehicle_tracking_service import resolve_vehicle_ownership
    return resolve_vehicle_ownership(
        db=db,
        session_id=session_id,
        resolution_type=payload.resolution_type,
        user_id=user.id,
        notes=payload.notes,
    )


@router.get("/sessions/{session_id}/customer-discrepancies")
def get_session_customer_discrepancies(
    session_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    session = get_session(db, session_id)
    if not session or not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)
    draft = db.get(QuotationDraft, session.draft_id)
    opts = draft.display_options or {} if draft else {}
    discrepancies = opts.get("customer_discrepancies") or []
    customer_data = None
    if session.customer:
        customer_data = {
            "id": session.customer.id,
            "canonical_name": session.customer.canonical_name,
            "id_number": session.customer.id_number,
            "id_type": session.customer.id_type,
            "is_fleet": session.customer.is_fleet,
            "phone": session.customer.phone,
            "email": session.customer.email,
            "address": session.customer.address,
        }
    return {
        "customer": customer_data,
        "discrepancies": discrepancies,
    }


@router.post("/sessions/{session_id}/resolve-customer-discrepancy")
def post_resolve_customer_discrepancy(
    session_id: str,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    session = get_session(db, session_id)
    if not session or not can_view_owner_record(db, user, session.owner_id):
        raise AppError("Session not found.", 404)

    action = payload.get("action")
    field = payload.get("field")
    val = payload.get("value")

    if action == "update_master":
        if not session.customer:
            raise AppError("No linked customer account.", 400)
        if field in ("phone", "email", "address", "name"):
            target_attr = "canonical_name" if field == "name" else field
            setattr(session.customer, target_attr, val)
            db.flush()

    draft = db.get(QuotationDraft, session.draft_id)
    discrepancies_remaining = 0
    if draft and draft.display_options:
        opts = dict(draft.display_options)
        discrepancies = [d for d in opts.get("customer_discrepancies", []) if d.get("field") != field]
        opts["customer_discrepancies"] = discrepancies
        draft.display_options = opts
        flag_modified(draft, "display_options")
        discrepancies_remaining = len(discrepancies)
        db.flush()

    db.commit()
    return {"resolved": True, "discrepancies_remaining": discrepancies_remaining}


