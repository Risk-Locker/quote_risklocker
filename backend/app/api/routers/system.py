"""System API router."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import APIRouter, Body, Depends, File, Form, Header, Query, Request, Response as FastAPIResponse, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import (
    AuthContext,
    current_auth,
    current_auth_optional,
    current_user,
    ensure_trusted_origin,
    require_motor_portal_user,
    settings_dep,
)
from app.core.audit import record_audit_event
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
    CopilotPolicyUpdateRequest,
    WorkflowPolicyUpdateRequest,
    GeminiWorkloadScopeRequest,
    SessionCleanupRequest,
    ProfileCleanupRequest,
    QuotationActivityCreateRequest,
    QuotationStatusUpdateRequest,
    BackfillConfirmRequest,
    VehicleOwnershipResolutionRequest,
)
from app.auth.cookies import clear_auth_cookies, set_auth_cookies
from app.auth.rbac import can_view_owner_record, require_role
from app.core.config import Settings, resolve_active_gemini_model
from app.core.errors import AppError
from app.extraction.company_resolution import build_companies_payload, resolve_company
from app.db.session import get_db
from app.models.enums import AccountStatus, Role, StorageStatus
from app.models.tables import (
    AppSetting,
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
    Job,
    OurSpecial,
    OurSpecialVariant,
    OutputTemplateConfig,
    QuotationDraft,
    StorageConnection,
    UploadedFile,
    User,
    VehicleBrand,
    VehicleModel,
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
    list_sessions,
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



logger = logging.getLogger(__name__)


class RunnerFeeUpdateRequest(BaseModel):
    amount: Decimal = Field(default=Decimal("20.00"), ge=Decimal("0"), le=Decimal("10000"))


class UploadLimitsUpdateRequest(BaseModel):
    max_bulk_upload_files: int | None = None
    comparison_upload_limit: int | str | None = None


class GeminiProbeRequest(BaseModel):
    account_index: int | None = None
    model: str | None = Field(default=None, max_length=120)


class GeminiSwitchAccountRequest(BaseModel):
    account_index: int | None = None


class GeminiAddKeyRequest(BaseModel):
    key: str = Field(default="", max_length=256)
    label: str = Field(default="", max_length=120)
    workload_scope: str = Field(default="all", max_length=40)


from app.api.routers.common import DecimalNumberAPIRoute


class GeminiTogglePauseRequest(BaseModel):
    paused: bool | None = None


class GeminiModelConfigRequest(BaseModel):
    primary_model: str | None = Field(default=None, max_length=120)
    parallel_models: list[str] | None = None


router = APIRouter(route_class=DecimalNumberAPIRoute)


@router.get("/health")
def health(settings: Settings = Depends(settings_dep)) -> JSONResponse:
    _ = settings
    db_ok = True
    try:
        from app.db.session import SessionLocal
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as exc:
        db_ok = False
        logger.error("Health check DB probe failed: %s", exc)

    return JSONResponse(
        status_code=200,
        content={
            "status": "Ready" if db_ok else "Degraded",
            "database": "connected" if db_ok else "disconnected",
        },
    )



@router.get("/health/ready")
def readiness(db: Session = Depends(get_db)) -> JSONResponse:
    worker = worker_readiness(db)
    ready = bool(worker["ready"])
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "Ready" if ready else "Unavailable", "checks": {"worker": worker}},
    )



@router.get("/system/checks")
def system_checks(db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    if user.role not in {Role.DEV.value, Role.ADMIN.value}:
        raise AppError("You do not have permission to view system checks.", 403)
    from app.services.system_checks import get_deep_system_diagnostics

    base_checks = get_system_checks(settings, db)
    deep = get_deep_system_diagnostics(settings, db)
    return {
        "checks": base_checks,
        "domain_logic_checks": deep["domain_logic_checks"],
        "sitemap_routes": deep["sitemap_routes"],
        "database_summary": deep["database_summary"],
    }


@router.get("/system/backups/status")
def system_backups_status(
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.backup_status_service import get_backup_and_staging_status

    return get_backup_and_staging_status(settings)


@router.post("/system/backups/run")
def system_backups_run(
    request: Request,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    require_role(auth.user, Role.DEV, Role.ADMIN)
    ensure_trusted_origin(request, settings)
    from app.services.backup_status_service import trigger_manual_backup

    ok, message, status_payload = trigger_manual_backup(settings)
    record_audit_event(
        db,
        auth.user.id,
        "system.backup_run",
        "system",
        None,
        {"ok": ok, "message": message, "health": status_payload.get("health")},
        request=request,
        session_id=auth.session.id,
    )
    db.commit()
    if not ok:
        raise AppError(message, 500)
    return {"ok": True, "message": message, "status": status_payload}



@router.get("/notifications")
def notifications_list(
    portal: str | None = Query(default=None, max_length=24),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    return {"notifications": [serialize_notification(n) for n in get_notifications(db, user.id, portal=portal)]}



@router.get("/notifications/unread-count")
def notifications_unread_count(
    portal: str | None = Query(default=None, max_length=24),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    return {"unread_count": get_unread_count(db, user.id, portal=portal)}



@router.patch("/notifications/{notification_id}/read")
def notification_mark_read(notification_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    notification = mark_read(db, notification_id, user.id)
    return {"notification": serialize_notification(notification)}



@router.patch("/notifications/read")
def notification_mark_all_read(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return {"updated": mark_all_read(db, user.id)}



@router.get("/trash", dependencies=[Depends(require_motor_portal_user)])
def trash(db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    from app.services.trash_service import list_trash_categorized
    return list_trash_categorized(db, user, settings.trash_retention_days)



@router.post("/trash/{uploaded_file_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_restore(
    uploaded_file_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    from app.services.realtime_hub import build_tenure_sync_targets, publish_realtime_update

    res = restore_from_trash(db, user, uploaded_file_id)
    restored_tenure_ids = list((res or {}).get("tenure_ids") or [])
    restored_session_ids = list((res or {}).get("session_ids") or [])
    if restored_tenure_ids:
        for tid in restored_tenure_ids:
            publish_realtime_update(
                scope="sessions",
                resource_id=restored_session_ids[0] if restored_session_ids else uploaded_file_id,
                actor=user,
                summary="Quotation restored from Trash",
                extra_scopes=("ledger", "comparison", "workspace"),
                targets=build_tenure_sync_targets(db, tid),
                origin_tab_id=x_client_tab_id,
            )
    else:
        publish_realtime_update(
            scope="sessions",
            resource_id=restored_session_ids[0] if restored_session_ids else uploaded_file_id,
            actor=user,
            summary="Quotation restored from Trash",
            extra_scopes=("ledger", "comparison", "workspace"),
            origin_tab_id=x_client_tab_id,
        )
    return {"status": "Ready", **(res or {})}



@router.post("/trash/templates/{template_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_template_restore(template_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.trash_service import restore_template
    restore_template(db, user, template_id)
    return {"status": "Ready"}


@router.post("/trash/our-specials/{special_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_special_restore(special_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.trash_service import restore_special
    restore_special(db, user, special_id)
    return {"status": "Ready"}


@router.post("/trash/our-special-variants/{variant_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_variant_restore(variant_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.trash_service import restore_special_variant
    restore_special_variant(db, user, variant_id)
    return {"status": "Ready"}


@router.post("/trash/client-records/{record_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_record_restore(record_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.trash_service import restore_client_record
    restore_client_record(db, user, record_id)
    return {"status": "Ready"}


@router.post("/trash/template-assets/{asset_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_asset_restore(asset_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.trash_service import restore_template_asset
    restore_template_asset(db, user, asset_id)
    return {"status": "Ready"}


@router.post("/trash/tenures/{tenure_id}/restore", dependencies=[Depends(require_motor_portal_user)])
def trash_tenure_restore(tenure_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.trash_service import restore_tenure
    restore_tenure(db, user, tenure_id)
    return {"status": "Ready"}


@router.post("/trash/purge-expired", dependencies=[Depends(require_motor_portal_user)])
def trash_purge(user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    # RL-DISABLED timed trash purge — disabled 2026-08-14; compatibility route.
    raise AppError("Timed trash purge is disabled. Delete selected items or explicitly empty Trash.", 410)



@router.post("/trash/empty", dependencies=[Depends(require_motor_portal_user)])
def trash_empty(db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    from app.services.trash_service import empty_all_trash
    return {"emptied": empty_all_trash(db, user, SupabaseStorage(settings))}



@router.post("/trash/delete-forever", dependencies=[Depends(require_motor_portal_user)])
def trash_delete_forever(payload: TrashDeleteForeverRequest, db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    from app.services import trash_service

    handlers = {
        "session": lambda: trash_service.permanent_delete_session(db, user, payload.entity_id, SupabaseStorage(settings)),
        "template": lambda: trash_service.permanent_delete_template(db, user, payload.entity_id),
        "our_special": lambda: trash_service.permanent_delete_special(db, user, payload.entity_id),
        "our_special_variant": lambda: trash_service.permanent_delete_special_variant(db, user, payload.entity_id),
        "client_record": lambda: trash_service.permanent_delete_client_record(db, user, payload.entity_id),
        "template_asset": lambda: trash_service.permanent_delete_template_asset(db, user, payload.entity_id),
        "insurance_tenure": lambda: trash_service.permanent_delete_tenure(db, user, payload.entity_id, SupabaseStorage(settings)),
    }
    handler = handlers.get(payload.entity_type)
    if not handler:
        raise AppError("Unknown trash item type.", 400)
    handler()
    return {"deleted": True}



@router.post("/trash/bulk-delete-forever", dependencies=[Depends(require_motor_portal_user)])
def trash_bulk_delete_forever(payload: BulkDeleteRequest, db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    from app.services import trash_service
    # Trash records are listed in trash UI as trash.id
    for tid in payload.item_ids:
        try:
            trash_service.permanent_delete_trash_record(db, user, tid, SupabaseStorage(settings))
        except Exception:
            pass
    return {"deleted": True}



@router.get("/admin/companies", dependencies=[Depends(require_motor_portal_user)])
def admin_companies(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    return {
        "companies": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "source_template_category": item.source_template_category,
                "detection_phrases": item.detection_phrases,
                "status": item.status,
            }
            for item in db.scalars(select(InsuranceCompany)).all()
        ]
    }



@router.post("/admin/companies", dependencies=[Depends(require_motor_portal_user)])
def admin_company_save(payload: CompanySaveRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    company = upsert_company(db, user, payload.model_dump(exclude_none=True))
    return {"company": {"id": company.id, "name": company.name, "category": company.category, "status": company.status, "detection_phrases": company.detection_phrases}}



@router.delete("/admin/companies/{company_id}", dependencies=[Depends(require_motor_portal_user)])
def admin_company_delete(company_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.admin_service import delete_company
    delete_company(db, user, company_id)
    return {"deleted": True}



@router.post("/admin/our-special-variants", dependencies=[Depends(require_motor_portal_user)])
def admin_our_special_variant_save(payload: OurSpecialVariantSaveRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    variant = upsert_variant(db, user, payload.model_dump(exclude_none=True))
    return {"variant": {"id": variant.id, "special_id": variant.special_id, "label": variant.label, "secondary_label": variant.secondary_label, "value_text": variant.value_text, "icon_asset_id": variant.icon_asset_id, "shape": variant.shape, "bg_color": variant.bg_color, "text_color": variant.text_color, "border_width": variant.border_width, "border_color": variant.border_color, "shadow": variant.shadow, "status": variant.status}}



@router.delete("/admin/our-special-variants/{variant_id}", dependencies=[Depends(require_motor_portal_user)])
def admin_our_special_variant_delete(variant_id: str, db: Session = Depends(get_db), settings: Settings = Depends(settings_dep), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    delete_special_variant(db, settings, user, variant_id)
    return {"deleted": True}



@router.post("/admin/our-special-variants/{variant_id}/move", dependencies=[Depends(require_motor_portal_user)])
def admin_our_special_variant_move(variant_id: str, payload: VariantMoveRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    variant = move_variant(db, user, variant_id, payload.special_id)
    return {"variant": {"id": variant.id, "special_id": variant.special_id, "label": variant.label}}



@router.get("/admin/dictionaries", dependencies=[Depends(require_motor_portal_user)])
def admin_dictionaries(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    return {
        "field_aliases": [{"id": item.id, "field_name": item.field_name, "aliases": item.aliases} for item in db.scalars(select(FieldAlias)).all()],
        "vehicle_brands": [{"id": item.id, "name": item.name, "aliases": item.aliases} for item in db.scalars(select(VehicleBrand)).all()],
        "vehicle_models": [{"id": item.id, "brand_id": item.brand_id, "name": item.name, "aliases": item.aliases} for item in db.scalars(select(VehicleModel)).all()],
    }



@router.post("/admin/dictionaries/field-aliases", dependencies=[Depends(require_motor_portal_user)])
def admin_field_alias_save(payload: FieldAliasSaveRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    item = upsert_field_alias(db, user, payload.model_dump(exclude_none=True))
    return {"field_alias": {"id": item.id, "field_name": item.field_name, "aliases": item.aliases}}



@router.delete("/admin/dictionaries/field-aliases/{field_name}", dependencies=[Depends(require_motor_portal_user)])
def admin_field_alias_delete(field_name: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    delete_field_alias(db, user, field_name)
    return {"deleted": True}



@router.get("/admin/dictionaries/field-aliases/export", dependencies=[Depends(require_motor_portal_user)])
def admin_field_alias_export(db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    import csv, io
    require_role(user, Role.DEV, Role.ADMIN)
    items = db.scalars(select(FieldAlias)).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["accepted_variant", "canonical_field"])
    for item in items:
        for alias in item.aliases:
            writer.writerow([alias, item.field_name])
    data = buf.getvalue().encode("utf-8-sig")
    return Response(data, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=field_aliases.csv"})



@router.post("/admin/dictionaries/field-aliases/import", dependencies=[Depends(require_motor_portal_user)])
async def admin_field_alias_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    import csv, io
    require_role(user, Role.DEV, Role.ADMIN)
    data = await file.read()
    content = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    created = 0
    updated = 0
    errors: list[str] = []
    for row in reader:
        variant = (row.get("accepted_variant") or "").strip()
        field_name = (row.get("canonical_field") or "").strip()
        if not variant or not field_name:
            errors.append(f"Missing values in row: {row}")
            continue
        try:
            existing = db.scalar(select(FieldAlias).where(FieldAlias.field_name == field_name))
            if existing:
                if variant not in existing.aliases:
                    existing.aliases = [*existing.aliases, variant]
                    updated += 1
            else:
                db.add(FieldAlias(field_name=field_name, aliases=[variant]))
                created += 1
        except (SQLAlchemyError, ValueError, TypeError) as exc:
            logger.warning("Field-alias import row failed for %s/%s: %s", field_name, variant, exc)
            errors.append(f"{field_name}/{variant}: {exc}")
    db.commit()
    return {"created": created, "updated": updated, "errors": errors}



@router.post("/admin/dictionaries/vehicle-brands", dependencies=[Depends(require_motor_portal_user)])
def admin_vehicle_brand_save(payload: VehicleBrandSaveRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    item = upsert_vehicle_brand(db, user, payload.model_dump(exclude_none=True))
    return {"vehicle_brand": {"id": item.id, "name": item.name, "aliases": item.aliases}}



@router.post("/admin/dictionaries/vehicle-models", dependencies=[Depends(require_motor_portal_user)])
def admin_vehicle_model_save(payload: VehicleModelSaveRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    item = upsert_vehicle_model(db, user, payload.model_dump(exclude_none=True))
    return {"vehicle_model": {"id": item.id, "name": item.name, "aliases": item.aliases}}



@router.delete("/admin/dictionaries/vehicle-brands/{brand_id}", dependencies=[Depends(require_motor_portal_user)])
def admin_vehicle_brand_delete(brand_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    delete_vehicle_brand(db, user, brand_id)
    return {"deleted": True}



@router.delete("/admin/dictionaries/vehicle-models/{model_id}", dependencies=[Depends(require_motor_portal_user)])
def admin_vehicle_model_delete(model_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    delete_vehicle_model(db, user, model_id)
    return {"deleted": True}



@router.get("/admin/dictionaries/vehicles/export", dependencies=[Depends(require_motor_portal_user)])
def admin_vehicles_export(db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    import csv, io
    require_role(user, Role.DEV, Role.ADMIN)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["type", "name", "brand", "aliases"])
    for b in db.scalars(select(VehicleBrand)).all():
        writer.writerow(["brand", b.name, "", ", ".join(b.aliases)])
    for m in db.scalars(select(VehicleModel)).all():
        brand = db.get(VehicleBrand, m.brand_id) if m.brand_id else None
        brand_name = brand.name if brand else ""
        writer.writerow(["model", m.name, brand_name, ", ".join(m.aliases)])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=vehicles.csv"})



@router.post("/admin/extraction-settings", dependencies=[Depends(require_motor_portal_user)])
def admin_extraction_settings_save(payload: ExtractionSettingsRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    setting = save_strategy_settings(db, user, payload.model_dump())
    return {"setting": {"key": setting.key, "value": setting.value}}



@router.get("/admin/road-tax-rules", dependencies=[Depends(require_motor_portal_user)])
def road_tax_rules_list(vehicle_type: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    return {"rules": [serialize_rule(r) for r in list_rules(db, vehicle_type=vehicle_type)]}



@router.post("/admin/road-tax-rules", dependencies=[Depends(require_motor_portal_user)])
def road_tax_rule_save(payload: RoadTaxRuleSaveRequest, db: Session = Depends(get_db), user: User = Depends(current_user), request: Request = None) -> dict:  # type: ignore[assignment]
    require_role(user, Role.DEV, Role.ADMIN)
    rule = upsert_road_tax_rule(db, payload.model_dump(exclude_none=True))
    record_audit_event(db, user.id, "admin.road_tax_rule.save", "road_tax_rule", rule.id, payload.model_dump(exclude_none=True), request=request)
    db.commit()
    return {"rule": serialize_rule(rule)}



@router.delete("/admin/road-tax-rules/{rule_id}", dependencies=[Depends(require_motor_portal_user)])
def road_tax_rule_delete(rule_id: str, db: Session = Depends(get_db), user: User = Depends(current_user), request: Request = None) -> dict:  # type: ignore[assignment]
    require_role(user, Role.DEV, Role.ADMIN)
    delete_road_tax_rule(db, rule_id)
    record_audit_event(db, user.id, "admin.road_tax_rule.delete", "road_tax_rule", rule_id, {}, request=request)
    db.commit()
    return {"deleted": True}



@router.get("/admin/road-tax-rules/export", dependencies=[Depends(require_motor_portal_user)])
def road_tax_rules_export(db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    require_role(user, Role.DEV, Role.ADMIN)
    return Response(
        export_road_tax_csv(list_rules(db)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="road_tax_rules.csv"'},
    )



@router.post("/admin/road-tax-rules/import", dependencies=[Depends(require_motor_portal_user)])
async def road_tax_rules_import(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    data = await file.read()
    rows = parse_tabular(file.filename or "import.csv", data)
    return import_road_tax_rules(db, rows)



@router.post("/admin/road-tax-rules/seed-standard", dependencies=[Depends(require_motor_portal_user)])
def road_tax_rules_seed_standard(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    result = seed_standard_road_tax_rules(db)
    return {"result": result}



@router.post("/admin/road-tax-rules/calculate", dependencies=[Depends(require_motor_portal_user)])
def road_tax_calculate_preview(
    payload: RoadTaxCalculateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    breakdown = calculate_breakdown(
        cc=payload.cc,
        vehicle_type=payload.vehicle_type,
        owner_type=payload.owner_type,
        jurisdiction=payload.jurisdiction,
        db=db,
    )
    return {"breakdown": breakdown}



@router.post("/admin/dictionaries/vehicles/import", dependencies=[Depends(require_motor_portal_user)])
async def vehicles_import(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    data = await file.read()
    sheets = parse_vehicles_workbook(file.filename or "vehicles.xlsx", data)
    return import_vehicles_workbook(db, user, sheets)



@router.get("/admin/settings/runner-fee", dependencies=[Depends(require_motor_portal_user)])
def runner_fee_get(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    return {"amount": get_runner_fee_default(db)}



@router.post("/admin/settings/runner-fee", dependencies=[Depends(require_motor_portal_user)])
def runner_fee_set(payload: RunnerFeeUpdateRequest, db: Session = Depends(get_db), user: User = Depends(current_user), request: Request = None) -> dict:  # type: ignore[assignment]
    require_role(user, Role.DEV, Role.ADMIN)
    amount = set_runner_fee_default(db, user, payload.amount)
    record_audit_event(db, user.id, "admin.runner_fee.update", "app_settings", None, {"amount": str(amount)}, request=request)
    db.commit()
    return {"amount": amount}


@router.get("/admin/settings/upload-limits", dependencies=[Depends(require_motor_portal_user)])
def upload_limits_get(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.admin_service import get_comparison_upload_limit
    return {
        "max_bulk_upload_files": get_bulk_upload_limit(db),
        "comparison_upload_limit": get_comparison_upload_limit(db),
        "min_allowed": 3,
    }


@router.post("/admin/settings/upload-limits", dependencies=[Depends(require_motor_portal_user)])
def upload_limits_set(payload: UploadLimitsUpdateRequest, db: Session = Depends(get_db), user: User = Depends(current_user), request: Request = None) -> dict:  # type: ignore[assignment]
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.admin_service import (
        get_comparison_upload_limit,
        set_comparison_upload_limit,
    )
    raw_val = payload.max_bulk_upload_files
    saved = get_bulk_upload_limit(db)
    if raw_val is not None:
        try:
            limit = int(raw_val)
        except (ValueError, TypeError):
            raise AppError("max_bulk_upload_files must be an integer.", 400)
        saved = set_bulk_upload_limit(db, user, limit)
    elif "comparison_upload_limit" not in payload.model_fields_set:
        raise AppError("max_bulk_upload_files is required.", 400)

    comp_saved = get_comparison_upload_limit(db)
    if "comparison_upload_limit" in payload.model_fields_set:
        raw_comp = payload.comparison_upload_limit
        if raw_comp is None or raw_comp == "":
            comp_saved = set_comparison_upload_limit(db, user, None)
        else:
            try:
                comp_int = int(raw_comp)
            except (ValueError, TypeError):
                raise AppError("comparison_upload_limit must be an integer or null.", 400)
            comp_saved = set_comparison_upload_limit(db, user, comp_int)

    record_audit_event(
        db,
        user.id,
        "admin.upload_limits.update",
        "app_settings",
        None,
        {"max_bulk_upload_files": saved, "comparison_upload_limit": comp_saved},
        request=request,
    )
    db.commit()

    return {
        "max_bulk_upload_files": saved,
        "comparison_upload_limit": comp_saved,
        "min_allowed": 3,
    }


@router.get("/upload/limits", dependencies=[Depends(require_motor_portal_user)])
def operational_upload_limits(
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    """Staff-safe operational upload size and queue limits (excludes Gemini admin diagnostics)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.extraction.gemini_extractor import get_key_pool
    from app.services.admin_service import get_comparison_upload_limit

    pool = get_key_pool()
    pool.sync_accounts(db=db)
    stats = pool.get_quota_stats()
    is_active = bool(stats.get("active"))
    return {
        "max_upload_files": 1,
        "max_bulk_upload_files": get_bulk_upload_limit(db),
        "comparison_upload_limit": get_comparison_upload_limit(db),
        "max_upload_bytes": settings.max_upload_bytes,
        "max_source_pdf_bytes": settings.max_source_pdf_bytes,
        "gemini": {
            "active": is_active,
            "status": stats.get("status") or ("ready" if is_active else "offline"),
            "status_label": stats.get("status_label") or ("Ready" if is_active else "Offline"),
        },
    }


@router.get("/settings/limits")
def settings_limits(
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.gemini_extractor import get_key_pool
    from app.services.admin_service import get_comparison_upload_limit
    pool = get_key_pool()
    pool.sync_accounts(db=db)
    stats = pool.get_quota_stats()
    bulk_limit = get_bulk_upload_limit(db)
    comp_limit = get_comparison_upload_limit(db)
    return {
        "max_upload_files": 1,
        "max_bulk_upload_files": bulk_limit,
        "comparison_upload_limit": comp_limit,
        "max_upload_bytes": settings.max_upload_bytes,
        "max_source_pdf_bytes": settings.max_source_pdf_bytes,
        "gemini": stats,
    }


@router.post("/settings/gemini/probe")
def settings_gemini_probe(
    payload: GeminiProbeRequest | None = Body(None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.gemini_extractor import get_key_pool
    pool = get_key_pool()
    pool.sync_accounts(db=db)
    account_idx = payload.account_index if payload else None
    requested_model = payload.model if payload else None
    if requested_model:
        target_model = resolve_active_gemini_model(str(requested_model))
        probe_res = pool.probe_model(model=target_model, account_index=account_idx)
        return {"gemini": pool.get_quota_stats(), "probe_result": probe_res}

    target_model = resolve_active_gemini_model(getattr(settings, "gemini_model", None))
    result = pool.probe(force=True, model=target_model, account_index=account_idx)
    return {"gemini": result}


@router.post("/settings/gemini/switch-account")
def settings_gemini_switch_account(
    payload: GeminiSwitchAccountRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.gemini_extractor import get_key_pool
    pool = get_key_pool()
    pool.sync_accounts(db=db)
    raw_idx = payload.account_index
    if raw_idx is None:
        raise AppError("account_index is required.", 400)
    try:
        idx = int(raw_idx)
    except (ValueError, TypeError):
        raise AppError("account_index must be an integer.", 400)
    success = pool.switch_active_account(idx)
    if not success:
        raise AppError(f"Invalid account index {idx}.", 400)
    return {"ok": True, "active_account_index": idx, "gemini": pool.get_quota_stats()}


@router.post("/settings/gemini/keys")
def settings_gemini_add_key(
    payload: GeminiAddKeyRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    import uuid
    from app.extraction.gemini_extractor import get_key_pool

    raw_key = payload.key.strip()
    label = payload.label.strip()
    raw_scope = payload.workload_scope.strip().lower() or "all"
    workload_scope = raw_scope if raw_scope in ("all", "extraction_only", "copilot_only", "non_motor_only") else "all"

    if not raw_key:
        raise AppError("API key is required.", 400)
    if len(raw_key) < 20:
        raise AppError("Invalid API key format. Key must be at least 20 characters.", 400)

    pool = get_key_pool()
    pool.sync_accounts(db=db)

    # Check for duplicates across existing DB-managed keys
    for acc in pool.get_accounts():
        if acc.key == raw_key:
            raise AppError(f"This API key is already configured as '{acc.label}'.", 400)

    # Check maximum accounts capacity
    if len(pool.get_accounts()) >= getattr(settings, "gemini_max_accounts", 16):
        raise AppError(f"Maximum limit of {settings.gemini_max_accounts} accounts reached. Remove an existing key first.", 400)

    # LIVE PROBE GATE: Fast metadata verification against Google Generative Language API before saving
    target_model = resolve_active_gemini_model(getattr(settings, "gemini_model", None))
    probe_res = pool.probe_single_key(raw_key, model=target_model)

    if not probe_res.get("ok"):
        err = probe_res.get("error") or "Verification failed"
        status_code = probe_res.get("status_code", 400)
        raise AppError(
            f"Google Gemini API rejected this key (HTTP {status_code}): {err}. Key was not added to the pool.",
            400,
        )

    from sqlalchemy.orm.attributes import flag_modified

    # Key is 100% valid! Persist into AppSetting in Postgres
    setting = db.get(AppSetting, "gemini_manual_api_keys")
    if not setting:
        setting = AppSetting(key="gemini_manual_api_keys", value={"keys": []})
        db.add(setting)

    current_val = dict(setting.value) if isinstance(setting.value, dict) else {}
    keys_list = list(current_val.get("keys", []))

    new_id = str(uuid.uuid4())
    account_num = len(pool.get_accounts()) + 1
    new_account = {
        "id": new_id,
        "key": raw_key,
        "label": label or f"API Key {account_num}",
        "workload_scope": workload_scope,
        "added_at": datetime.now(timezone.utc).isoformat(),
        "last_status": "ready",
        "last_probed_at": datetime.now(timezone.utc).isoformat(),
    }
    keys_list.append(new_account)
    current_val["keys"] = keys_list
    setting.value = current_val
    flag_modified(setting, "value")

    scope_setting = db.get(AppSetting, "gemini_key_workload_scopes")
    if not scope_setting:
        scope_setting = AppSetting(key="gemini_key_workload_scopes", value={"scopes": {}})
        db.add(scope_setting)
    scopes_val = dict(scope_setting.value) if isinstance(scope_setting.value, dict) else {}
    scopes_map = dict(scopes_val.get("scopes", {}) or {})
    scopes_map[new_id] = workload_scope
    scopes_val["scopes"] = scopes_map
    scope_setting.value = scopes_val
    flag_modified(scope_setting, "value")

    record_audit_event(
        db,
        user.id,
        "settings.gemini.add_key",
        "app_settings",
        None,
        {"key_id": new_id, "label": new_account["label"], "masked_key": raw_key[:6] + "..." + raw_key[-4:], "workload_scope": workload_scope},
        request=request,
    )

    db.commit()
    db.refresh(setting)

    # Hot reload into in-memory manager and immediately wake paused_quota jobs
    pool.sync_accounts(db=db)
    from app.services.job_service import resume_paused_quota_jobs

    resumed_count = resume_paused_quota_jobs(db, reason=f"Added verified key {new_account['label']}")

    return {
        "ok": True,
        "message": f"API Key verified live with Google ({probe_res.get('latency_ms', 0)}ms). Account added to pool.",
        "resumed_jobs_count": resumed_count,
        "account": {
            "id": new_id,
            "label": new_account["label"],
            "masked_key": raw_key[:6] + "..." + raw_key[-4:],
            "status": "ready",
        },
        "gemini": pool.get_quota_stats(),
    }


@router.delete("/settings/gemini/keys/{key_id}")
def settings_gemini_delete_key(
    key_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from sqlalchemy.orm.attributes import flag_modified
    from app.extraction.gemini_extractor import get_key_pool

    setting = db.get(AppSetting, "gemini_manual_api_keys")
    if not setting or not isinstance(setting.value, dict):
        raise AppError("API key not found in Settings.", 404)

    current_val = dict(setting.value)
    keys_list = list(current_val.get("keys", []))
    initial_len = len(keys_list)
    keys_list = [k for k in keys_list if k.get("id") != key_id]

    if len(keys_list) == initial_len:
        raise AppError("API key not found in Settings.", 404)

    current_val["keys"] = keys_list
    setting.value = current_val
    flag_modified(setting, "value")

    scope_setting = db.get(AppSetting, "gemini_key_workload_scopes")
    if scope_setting and isinstance(scope_setting.value, dict):
        s_val = dict(scope_setting.value)
        s_map = dict(s_val.get("scopes", {}) or {})
        if key_id in s_map:
            s_map.pop(key_id, None)
            s_val["scopes"] = s_map
            scope_setting.value = s_val
            flag_modified(scope_setting, "value")

    paused_setting = db.get(AppSetting, "gemini_paused_keys")
    if paused_setting and isinstance(paused_setting.value, dict):
        p_val = dict(paused_setting.value)
        p_ids = [pid for pid in list(p_val.get("paused_ids", []) or []) if pid != key_id]
        p_val["paused_ids"] = p_ids
        paused_setting.value = p_val
        flag_modified(paused_setting, "value")

    record_audit_event(
        db,
        user.id,
        "settings.gemini.delete_key",
        "app_settings",
        None,
        {"key_id": key_id},
        request=request,
    )

    db.commit()
    db.refresh(setting)

    pool = get_key_pool()
    pool.sync_accounts(db=db)

    return {
        "ok": True,
        "message": "API key successfully removed from pool.",
        "gemini": pool.get_quota_stats(),
    }


@router.get("/settings/gemini/analytics")
def settings_gemini_analytics(
    time_range: str = "today",
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Historical rate limit and token consumption analytics matching Google AI Studio dashboard."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.gemini_account_service import get_historical_analytics

    return get_historical_analytics(db=db, time_range=time_range)


@router.get("/settings/gemini/timeline")
def settings_gemini_timeline(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return visual timeline, minute-level buckets, and Google PT cycle reset countdown."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.gemini_account_service import get_fleet_timeline_data

    return get_fleet_timeline_data(db=db)


@router.get("/settings/gemini/timeseries")
def settings_gemini_timeseries(
    granularity: str = Query(default="1m"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Multi-granularity telemetry time-series (10s/1m/1h/1d7/1d28/1w90), ceilings, and clickable peaks."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.gemini_account_service import get_fleet_timeseries_data

    return get_fleet_timeseries_data(db=db, granularity=granularity)


@router.get("/settings/gemini/call-logs")
def settings_gemini_call_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=25, le=200),
    status: str = Query(default="all"),
    model: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    purpose: str | None = Query(default=None),
    q: str | None = Query(default=None),
    from_iso: str | None = Query(default=None),
    to_iso: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Server-side paginated Gemini call logs with status/model/search/time-window filtering."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.gemini_account_service import get_paginated_call_logs

    return get_paginated_call_logs(
        db=db,
        page=page,
        page_size=page_size,
        status=status,
        model=model,
        account_id=account_id,
        purpose=purpose,
        q=q,
        from_iso=from_iso,
        to_iso=to_iso,
    )


@router.get("/settings/gemini/fleet-telemetry")
def settings_gemini_fleet_telemetry(
    upload_run_id: str | None = None,
    limit: int = Query(default=150, ge=1, le=300),
    level: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Strictly read-only live 2D fleet lane state, active PDF assignments, ETA, and event logs."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.ai_fleet_gateway import get_fleet_gateway

    return get_fleet_gateway().get_fleet_telemetry(
        db,
        upload_run_id=upload_run_id,
        limit=limit,
        level=level,
    )


@router.post("/settings/gemini/keys/{key_id}/toggle-pause")
def settings_gemini_toggle_pause(
    key_id: str,
    payload: GeminiTogglePauseRequest | None = Body(None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    """Safely toggle paused/resting state for an account without mutating or deleting credentials."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.gemini_extractor import get_key_pool

    explicit_pause = payload.paused if payload else None

    # Persistent storage of paused accounts across both .env and manual pools
    setting_paused = db.get(AppSetting, "gemini_paused_keys")
    if not setting_paused:
        setting_paused = AppSetting(key="gemini_paused_keys", value={"paused_ids": []})
        db.add(setting_paused)
    paused_ids = list(setting_paused.value.get("paused_ids", [])) if isinstance(setting_paused.value, dict) else []

    if explicit_pause is True:
        if key_id not in paused_ids:
            paused_ids.append(key_id)
        is_paused_now = True
    elif explicit_pause is False:
        if key_id in paused_ids:
            paused_ids.remove(key_id)
        is_paused_now = False
    else:
        if key_id in paused_ids:
            paused_ids.remove(key_id)
            is_paused_now = False
        else:
            paused_ids.append(key_id)
            is_paused_now = True

    setting_paused.value = {"paused_ids": paused_ids}

    # Also update in manual keys AppSetting if present
    setting = db.get(AppSetting, "gemini_manual_api_keys")
    if setting and isinstance(setting.value, dict):
        current_val = dict(setting.value)
        keys_list = list(current_val.get("keys", []))
        for k in keys_list:
            if k.get("id") == key_id:
                k["is_paused"] = is_paused_now
                break
        current_val["keys"] = keys_list
        setting.value = current_val

    record_audit_event(
        db,
        user.id,
        "settings.gemini.toggle_pause",
        "app_settings",
        None,
        {"key_id": key_id, "is_paused": is_paused_now},
        request=request,
    )

    db.commit()

    pool = get_key_pool()
    pool.set_account_paused(key_id, paused=is_paused_now)
    pool.sync_accounts(db=db)
    resumed_count = 0
    if not is_paused_now:
        from app.services.job_service import resume_paused_quota_jobs

        resumed_count = resume_paused_quota_jobs(db, reason=f"Unpaused key {key_id}")

    return {
        "ok": True,
        "key_id": key_id,
        "is_paused": is_paused_now,
        "resumed_jobs_count": resumed_count,
        "gemini": pool.get_quota_stats(),
    }


@router.post("/settings/gemini/keys/{key_id}/workload-scope")
def settings_gemini_set_workload_scope(
    key_id: str,
    payload: GeminiWorkloadScopeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Assign an API key's workload scope: 'all', 'extraction_only', 'copilot_only', or 'non_motor_only'."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.gemini_extractor import get_key_pool
    from sqlalchemy.orm.attributes import flag_modified

    scope = payload.workload_scope

    pool = get_key_pool()
    pool.sync_accounts(db=db)
    if not any(acc.id == key_id for acc in pool.get_accounts()):
        raise AppError("Gemini API account not found.", 404)

    scope_setting = db.get(AppSetting, "gemini_key_workload_scopes")
    if not scope_setting:
        scope_setting = AppSetting(key="gemini_key_workload_scopes", value={"scopes": {}})
        db.add(scope_setting)
    scopes_val = dict(scope_setting.value) if isinstance(scope_setting.value, dict) else {}
    scopes_map = dict(scopes_val.get("scopes", {}) or {})
    scopes_map[key_id] = scope
    scopes_val["scopes"] = scopes_map
    scope_setting.value = scopes_val
    flag_modified(scope_setting, "value")

    manual_setting = db.get(AppSetting, "gemini_manual_api_keys")
    if manual_setting and isinstance(manual_setting.value, dict):
        m_val = dict(manual_setting.value)
        m_keys = [dict(k) for k in m_val.get("keys", [])]
        for k in m_keys:
            if k.get("id") == key_id:
                k["workload_scope"] = scope
                break
        m_val["keys"] = m_keys
        manual_setting.value = m_val
        flag_modified(manual_setting, "value")

    record_audit_event(
        db,
        user.id,
        "settings.gemini.workload_scope",
        "app_settings",
        None,
        {"setting_key": "gemini_key_workload_scopes", "key_id": key_id, "workload_scope": scope},
    )
    db.commit()

    pool.set_account_workload_scope(key_id, scope)
    pool.sync_accounts(db=db)
    return {
        "ok": True,
        "key_id": key_id,
        "workload_scope": scope,
        "gemini": pool.get_quota_stats(),
    }


@router.get("/settings/copilot-policy")
def settings_copilot_policy_get(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return Copilot governance policy, dynamic N-key RPD split, and per-user today usage."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.ai_fleet_gateway import get_fleet_gateway

    return get_fleet_gateway().get_copilot_governance_summary(db)


@router.put("/settings/copilot-policy")
def settings_copilot_policy_put(
    payload: CopilotPolicyUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Update Copilot governance policy (enabled kill-switch, shared RPD %, per-role user caps)."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.ai_fleet_gateway import get_copilot_quota_policy, get_fleet_gateway, normalize_copilot_quota_policy
    from sqlalchemy.orm.attributes import flag_modified

    current = get_copilot_quota_policy(db)
    updates = payload.model_dump(exclude_none=True)
    merged = {**current, **updates}
    normalized = normalize_copilot_quota_policy(merged)

    setting = db.get(AppSetting, "copilot_quota_policy")
    if not setting:
        setting = AppSetting(key="copilot_quota_policy", value=normalized)
        db.add(setting)
    else:
        setting.value = normalized
        flag_modified(setting, "value")

    record_audit_event(
        db,
        user.id,
        "settings.copilot_policy.update",
        "app_settings",
        None,
        {**normalized, "setting_key": "copilot_quota_policy"},
    )
    db.commit()
    return get_fleet_gateway().get_copilot_governance_summary(db)


def _get_subagent_workflow_policy(db: Session) -> tuple[dict[str, bool], str | None]:
    setting = db.get(AppSetting, "subagent_workflow_policy")
    raw_val = (setting.value if setting and isinstance(setting.value, dict) else {}) or {}
    enabled = bool(raw_val.get("require_subagent_before_workspace", False))
    updated_at = (
        setting.updated_at.isoformat()
        if setting is not None and getattr(setting, "updated_at", None) is not None
        else None
    )
    return {"require_subagent_before_workspace": enabled}, updated_at


@router.get("/workflow-policy")
def operational_workflow_policy_get(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Staff-safe read-only workflow policy gate check."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    policy, updated_at = _get_subagent_workflow_policy(db)
    return {
        **policy,
        "updated_at": updated_at,
        "can_edit": user.role in {Role.DEV.value, Role.ADMIN.value},
    }


@router.get("/settings/workflow-policy")
def settings_workflow_policy_get(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return workflow policy toggles (admin read-only)."""
    require_role(user, Role.DEV, Role.ADMIN)
    policy, updated_at = _get_subagent_workflow_policy(db)
    return {
        **policy,
        "updated_at": updated_at,
        "can_edit": user.role in {Role.DEV.value, Role.ADMIN.value},
    }


@router.put("/settings/workflow-policy")
def settings_workflow_policy_put(
    payload: WorkflowPolicyUpdateRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Update workflow policy toggles (admin-configurable)."""
    require_role(user, Role.DEV, Role.ADMIN)
    from sqlalchemy.orm.attributes import flag_modified
    from app.services.realtime_hub import publish_realtime_update

    next_val = {
        "require_subagent_before_workspace": bool(payload.require_subagent_before_workspace),
    }
    setting = db.get(AppSetting, "subagent_workflow_policy")
    if not setting:
        setting = AppSetting(key="subagent_workflow_policy", value=next_val)
        db.add(setting)
    else:
        setting.value = next_val
        flag_modified(setting, "value")

    record_audit_event(
        db,
        user.id,
        "settings.workflow_policy.update",
        "app_settings",
        None,
        {**next_val, "setting_key": "subagent_workflow_policy"},
    )
    db.commit()
    db.refresh(setting)

    publish_realtime_update(
        scope="subagents",
        resource_id="workflow-policy",
        actor=user,
        summary="Workflow policy updated",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("ledger", "comparison", "sessions", "workspace"),
    )
    return {
        **next_val,
        "updated_at": setting.updated_at.isoformat() if getattr(setting, "updated_at", None) else None,
        "can_edit": True,
    }


class InsurerStaffAssignmentItem(BaseModel):
    insurance_company_id: str
    assigned_user_id: str | None = None


class QuoteTaskTemplateItem(BaseModel):
    scenario: str
    vehicle_bucket: str
    company_ids: list[str] = Field(default_factory=list)


class QuoteTemplateWindowItem(BaseModel):
    id: str | None = None
    name: str
    policy_start_from: str
    policy_start_to: str
    is_active: bool = True
    notes: str | None = None
    templates: list[QuoteTaskTemplateItem] = Field(default_factory=list)


class QuoteSpecialAccountRuleItem(BaseModel):
    id: str | None = None
    window_id: str | None = None
    customer_account_id: str | None = None
    customer_name_pattern: str = ""
    scenario: str = "all"
    vehicle_bucket: str = "commercial"
    company_ids: list[str] = Field(default_factory=list)
    is_active: bool = True
    notes: str | None = None


class QuoteAssignmentsUpdateRequest(BaseModel):
    insurer_assignments: list[InsurerStaffAssignmentItem] = Field(default_factory=list)
    windows: list[QuoteTemplateWindowItem] | None = None
    special_rules: list[QuoteSpecialAccountRuleItem] | None = None
    templates: list[QuoteTaskTemplateItem] = Field(default_factory=list)


@router.get("/settings/quote-assignments")
def settings_quote_assignments_get(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return insurer staff ownership and forward-only quote task template matrix (Admin/Dev only)."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.quote_task_service import get_quote_assignments_settings

    return {
        **get_quote_assignments_settings(db),
        "can_edit": True,
    }


@router.put("/settings/quote-assignments")
def settings_quote_assignments_put(
    payload: QuoteAssignmentsUpdateRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Update insurer staff ownership and forward-only quote task templates (Admin/Dev only)."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.quote_task_service import save_quote_assignments_settings
    from app.services.realtime_hub import publish_realtime_update

    result = save_quote_assignments_settings(db, user, payload.model_dump())
    publish_realtime_update(
        scope="ledger",
        resource_id="quote-assignments",
        actor=user,
        summary="Quote assignments updated",
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        extra_scopes=("comparison",),
    )
    return {
        **result,
        "can_edit": True,
    }


@router.get("/settings/gemini/model-config")
def get_gemini_model_config(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return currently active primary and parallel Gemini models."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.gemini_account_service import PARALLEL_MODELS

    setting = db.get(AppSetting, "gemini_model_config")
    val = setting.value if setting and isinstance(setting.value, dict) else {}
    primary = val.get("primary_model") or resolve_active_gemini_model()
    parallel = val.get("parallel_models") or list(PARALLEL_MODELS)
    return {
        "primary_model": primary,
        "parallel_models": parallel,
        "available_models": list(PARALLEL_MODELS),
    }


@router.get("/settings/gemini/eligible-models")
def get_gemini_eligible_models(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return live qualified, eligible, and banned Gemini models for AI fleet management."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.model_discovery_service import get_verified_eligible_models
    from app.services.gemini_account_service import get_key_pool

    pool = get_key_pool()
    keys = pool.get_all_keys()
    primary_key = keys[0] if keys else None

    result = get_verified_eligible_models(api_key=primary_key)

    setting = db.get(AppSetting, "gemini_model_config")
    val = setting.value if setting and isinstance(setting.value, dict) else {}
    primary = val.get("primary_model") or resolve_active_gemini_model()
    parallel = val.get("parallel_models") or ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]

    decorated_eligible = []
    for m in result.get("eligible_models", []):
        m_copy = dict(m)
        m_copy["is_active"] = m["id"] in parallel
        m_copy["is_primary"] = m["id"] == primary
        decorated_eligible.append(m_copy)

    return {
        "ok": True,
        "source": result.get("source"),
        "probe_error": result.get("probe_error"),
        "primary_model": primary,
        "parallel_models": parallel,
        "eligible_models": decorated_eligible,
        "banned_models": result.get("banned_models", []),
    }


@router.post("/settings/gemini/model-config")
def update_gemini_model_config(
    payload: GeminiModelConfigRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Update active primary and parallel Gemini model selection."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.extraction.model_discovery_service import get_verified_eligible_models
    from app.services.gemini_account_service import PARALLEL_MODELS, get_key_pool

    primary = payload.primary_model
    parallel = payload.parallel_models

    eligible_res = get_verified_eligible_models()
    allowed_ids = {m["id"] for m in eligible_res.get("eligible_models", [])}
    allowed_ids.update(PARALLEL_MODELS)

    if primary and primary not in allowed_ids:
        raise AppError(f"Model '{primary}' is not in verified production tier.", 400)

    setting = db.get(AppSetting, "gemini_model_config")
    if not setting:
        setting = AppSetting(key="gemini_model_config", value={})
        db.add(setting)

    val = dict(setting.value) if isinstance(setting.value, dict) else {}
    if primary:
        val["primary_model"] = primary
    if parallel is not None:
        filtered_parallel = [m for m in parallel if m in allowed_ids]
        if not filtered_parallel:
            raise AppError("At least one verified model must remain active in the parallel pool.", 400)
        val["parallel_models"] = filtered_parallel

    setting.value = val
    db.commit()

    pool = get_key_pool()
    pool.sync_accounts(db=db)

    return {
        "ok": True,
        "primary_model": val.get("primary_model", "gemini-3.1-flash-lite"),
        "parallel_models": val.get("parallel_models", list(PARALLEL_MODELS)),
        "gemini": pool.get_quota_stats(),
    }


@router.post("/settings/gemini/radar-sentinel/trigger")
def trigger_gemini_radar_sentinel(
    force: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Trigger the idle-period model & quota radar background sentinel check."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.workers.model_radar_sentinel import run_model_radar_sentinel

    result = run_model_radar_sentinel(db=db, force=force)
    return {"ok": True, "sentinel": result}


@router.get("/settings/gemini/quota-radar")
def get_gemini_quota_radar(
    refresh: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Return latest 20-minute autonomous quota radar status snapshot or run on-demand."""
    require_role(user, Role.DEV, Role.ADMIN)
    import json
    from pathlib import Path
    from app.services.gemini_account_service import get_ai_quota_radar_snapshot

    # If not explicitly refreshing, try reading existing fresh snapshot (< 20 mins old)
    if not refresh:
        try:
            root_dir = Path(__file__).resolve().parent.parent.parent.parent
            report_file = root_dir / ".agents" / "memory" / "ai-radar-latest.json"
            if report_file.exists():
                data = json.loads(report_file.read_text(encoding="utf-8"))
                return {"ok": True, "radar": data, "cached": True}
        except Exception:
            pass

    report = get_ai_quota_radar_snapshot(probe_live=refresh, db=db)
    return {"ok": True, "radar": report, "cached": False}


@router.post("/settings/gemini/quota-radar/run")
def trigger_gemini_quota_radar(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    """Manually trigger immediate live Google catalog and quota radar check."""
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.gemini_account_service import get_ai_quota_radar_snapshot

    report = get_ai_quota_radar_snapshot(probe_live=True, db=db)
    return {"ok": True, "radar": report}




@router.get("/admin/storage")
def admin_storage_status(
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    storage_ready, storage_message = SupabaseStorage(settings).check()
    source_bytes = db.scalar(
        select(func.coalesce(func.sum(UploadedFile.size_bytes), 0)).where(
            UploadedFile.storage_provider == "supabase",
            UploadedFile.storage_status.in_([StorageStatus.AVAILABLE.value, StorageStatus.ARCHIVE_PENDING.value, StorageStatus.ARCHIVE_FAILED.value]),
        )
    )
    connections = list(db.scalars(select(StorageConnection).order_by(StorageConnection.created_at.desc())).all())
    return {
        "supabase": {
            "status": "Ready" if storage_ready else "Needs Setup",
            "message": storage_message,
            "bucket": settings.supabase_storage_bucket,
            "retention_policy": "manual_reference_aware_deletion",
            "tracked_source_bytes": int(source_bytes or 0),
        },
        "microsoft": {
            "status": "Not Connected",
            "message": "SharePoint/OneDrive permanent archive is optional and can be connected later.",
            "connections": [
                {
                    "id": item.id,
                    "name": item.display_name,
                    "status": item.status,
                    "site_id": item.site_id,
                    "drive_id": item.drive_id,
                    "last_checked_at": item.last_checked_at.isoformat() if item.last_checked_at else None,
                }
                for item in connections
            ],
        },
    }



@router.post("/admin/storage/purge-expired")
def admin_storage_purge(
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    # RL-DISABLED automatic PDF expiry — disabled 2026-08-14; compatibility route.
    raise AppError("PDF expiry is disabled. Use reference-aware deletion from Trash.", 410)



@router.post("/admin/storage/microsoft/connect")
def admin_storage_microsoft_connect(user: User = Depends(current_user)) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    raise AppError("Microsoft 365 archive requires Entra application credentials before it can be connected.", 503)


@router.get("/admin/windscreen-catalog/status", dependencies=[Depends(require_motor_portal_user)])
def admin_windscreen_catalog_status(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.windscreen_catalog_service import get_windscreen_catalog_status

    return get_windscreen_catalog_status(db)


@router.post("/admin/windscreen-catalog/sync", dependencies=[Depends(require_motor_portal_user)])
def admin_windscreen_catalog_sync(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict:
    ensure_trusted_origin(request, settings)
    require_role(user, Role.DEV, Role.ADMIN)
    from app.services.windscreen_catalog_service import sync_windscreen_price_catalog

    try:
        summary = sync_windscreen_price_catalog(db)
    except ValueError as exc:
        raise AppError(str(exc), 422) from exc
    record_audit_event(
        db,
        actor_id=user.id,
        action="windscreen_catalog.sync",
        entity_type="windscreen_price_catalog",
        entity_id="windscreen2u",
        details=summary,
    )
    db.commit()
    return summary


