"""Auth API router."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, Header, Query, Request, Response as FastAPIResponse, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from urllib.parse import quote_plus
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AuthContext, current_auth, current_auth_optional, current_user, ensure_trusted_origin, settings_dep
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
    GoogleOAuthInitRequest,
    GroundingChatRequest,
    LoginRequest,
    OtpVerifyRequest,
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
)
from app.auth.cookies import (
    clear_auth_cookies,
    clear_oauth_tx_cookie,
    clear_otp_pending_cookies,
    ensure_device_token_cookie,
    read_verified_device_token_hash,
    set_auth_cookies,
    set_oauth_tx_cookie,
    set_otp_pending_cookies,
    set_session_cookies,
)
from app.auth.rbac import can_view_owner_record, require_role, resolve_default_landing_route
from app.core.config import Settings
from app.core.errors import AppError
from app.extraction.company_resolution import build_companies_payload, resolve_company
from app.db.session import get_db
from app.models.enums import AccountStatus, Role, StorageStatus
from app.models.tables import (
    AuditEvent,
    AuthSession,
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
    utcnow,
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
    delete_user,
    login_with_password,
    revoke_session,
    revoke_user_sessions,
    serialize_user,
    update_user,
)
from app.services.security_notification_service import (
    collect_login_alert_recipients,
    collect_privileged_alert_recipients,
    send_intrusion_alert,
    send_login_alert_batch,
    send_onboarding_notification,
    send_otp_email,
    send_signin_attempt_alert_batch,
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



from app.api.routers.common import DecimalNumberAPIRoute

logger = logging.getLogger(__name__)

router = APIRouter(route_class=DecimalNumberAPIRoute)


@router.get("/auth/mode")
def auth_mode(
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    """Public authentication posture summary for /login rendering."""
    from app.services.security_policy_service import get_security_policy

    policy = get_security_policy(db)
    return {
        "auth_mode": policy.auth_mode,
        "require_live_geolocation": policy.require_live_geolocation,
        "google_oauth_configured": bool(
            settings.google_client_id and settings.google_client_secret and settings.google_redirect_uri
        ),
    }


@router.post("/auth/google/init")
def auth_google_init(
    payload: GoogleOAuthInitRequest,
    request: Request,
    response: FastAPIResponse,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, str]:
    from app.core.client_address import resolve_request_client_ip
    from app.services.google_oauth_service import init_google_oauth

    ensure_trusted_origin(request, settings)
    client_ip = resolve_request_client_ip(
        request,
        getattr(settings, "trusted_proxy_ips", ()) or (),
        trust_cloudflare_headers=getattr(settings, "trust_cloudflare_headers", False),
    )
    clear_auth_cookies(response, settings)
    device_hash = ensure_device_token_cookie(request, response, settings)
    authorize_url, binding_cookie = init_google_oauth(
        db,
        settings,
        redirect_to=payload.redirect_to,
        client_ip=client_ip,
        headers=dict(request.headers),
        gps_lat=payload.gps_lat,
        gps_lng=payload.gps_lng,
        gps_accuracy_m=payload.gps_accuracy_m,
        gps_captured_at=payload.gps_captured_at,
        device_token_hash=device_hash,
        browser_timezone=payload.browser_timezone,
        browser_screen=payload.browser_screen,
    )
    set_oauth_tx_cookie(response, settings, binding_cookie, max_age=600)
    return {"authorize_url": authorize_url}


def _map_oauth_app_error_code(message: str) -> str:
    low = (message or "").lower()
    if "cookie" in low or "binding mismatch" in low:
        return "oauth_cookie_missing"
    if "expired" in low or "already used" in low or "state" in low:
        return "oauth_state_expired"
    if "outlook otp delivery email" in low:
        return "otp_email_unconfigured"
    if "verification code" in low or "email" in low or "throttled" in low:
        return "otp_delivery_failed"
    return "oauth_error"


@router.get("/auth/google/callback")
def auth_google_callback(
    request: Request,
    background_tasks: BackgroundTasks,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> RedirectResponse:
    from app.core.client_address import resolve_request_client_ip
    from app.services.google_oauth_service import GoogleOAuthBlockedError, complete_google_oauth
    from app.services.otp_service import create_otp_challenge
    from app.services.reverse_geocoding_service import resolve_location_label
    from app.services.security_policy_service import get_security_policy
    from app.services.security_telemetry_service import parse_user_agent

    client_ip = resolve_request_client_ip(
        request,
        getattr(settings, "trusted_proxy_ips", ()) or (),
        trust_cloudflare_headers=getattr(settings, "trust_cloudflare_headers", False),
    )
    binding_cookie = (
        request.cookies.get(getattr(settings, "effective_oauth_tx_cookie_name", "rl_oauth_tx"), "")
        or request.cookies.get("rl_oauth_tx", "")
    )
    device_hash = read_verified_device_token_hash(request, settings)
    req_headers = dict(request.headers)
    ua = request.headers.get("user-agent")
    device_summary = parse_user_agent(ua).get("summary")

    try:
        completion = complete_google_oauth(
            db,
            settings,
            code=code,
            state=state,
            binding_cookie=binding_cookie,
            client_ip=client_ip,
            headers=req_headers,
            device_token_hash=device_hash,
            error=error,
        )
        policy = get_security_policy(db)
        _challenge, pending_token, plaintext_code = create_otp_challenge(db, settings, completion)
        sent, err_msg = send_otp_email(
            settings,
            recipient_email=completion.user.otp_email or "",
            user_name=completion.user.name,
            otp_code=plaintext_code,
            ttl_seconds=policy.otp_ttl_seconds,
            ip_address=client_ip,
            location_label=resolve_location_label(completion.gps_address, completion.ip_geo),
            device_summary=device_summary,
        )
        if not sent:
            raise AppError(err_msg or "Failed to send verification code to Outlook email.", 502)
    except GoogleOAuthBlockedError as exc:
        if exc.block_code in {"unauthorized_google_account", "google_sub_mismatch", "geofence_blocked"}:
            admin_recipients = collect_privileged_alert_recipients(db)
            if admin_recipients:
                background_tasks.add_task(
                    send_intrusion_alert,
                    settings,
                    recipients=admin_recipients,
                    event_type=exc.block_code,
                    attempted_email=exc.extra.get("attempted_email"),
                    ip_address=client_ip,
                    location_label=exc.extra.get("location_label"),
                    isp=exc.extra.get("isp"),
                    device_summary=device_summary,
                    user_agent=exc.extra.get("user_agent") or ua,
                    gps_lat=exc.extra.get("gps_lat"),
                    gps_lng=exc.extra.get("gps_lng"),
                    details=exc.message,
                )
        err_url = f"/login?error={quote_plus(exc.block_code)}"
        resp = RedirectResponse(url=err_url, status_code=302)
        clear_oauth_tx_cookie(resp, settings)
        clear_auth_cookies(resp, settings)
        return resp
    except AppError as exc:
        err_code = _map_oauth_app_error_code(exc.message)
        logger.warning("Google OAuth callback AppError (%s): %s", err_code, exc.message)
        err_url = f"/login?error={quote_plus(err_code)}"
        resp = RedirectResponse(url=err_url, status_code=302)
        clear_oauth_tx_cookie(resp, settings)
        clear_auth_cookies(resp, settings)
        return resp

    otp_url = (
        f"/login/verify-otp"
        f"?ttl={int(policy.otp_ttl_seconds)}"
        f"&len={int(policy.otp_length)}"
    )
    resp = RedirectResponse(url=otp_url, status_code=302)
    clear_auth_cookies(resp, settings)
    clear_oauth_tx_cookie(resp, settings)
    ensure_device_token_cookie(request, resp, settings)
    set_otp_pending_cookies(resp, settings, pending_token, max_age=int(policy.otp_ttl_seconds) + 30)
    return resp


@router.get("/auth/otp/status")
def auth_otp_status(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    """Read-only status check for the browser's active OTP verification challenge."""
    from app.services.otp_service import inspect_otp_challenge_status

    pending_token = (
        request.cookies.get(getattr(settings, "effective_otp_pending_cookie_name", "rl_otp_pending"), "")
        or request.cookies.get("rl_otp_pending", "")
    )
    return inspect_otp_challenge_status(db, pending_token)


@router.post("/auth/otp/verify")
def auth_otp_verify(
    payload: OtpVerifyRequest,
    request: Request,
    response: FastAPIResponse,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
):
    from app.core.client_address import resolve_request_client_ip
    from app.services.otp_service import OtpChallengeTerminatedError, verify_otp_challenge
    from app.services.reverse_geocoding_service import resolve_location_label
    from app.services.security_telemetry_service import parse_user_agent

    ensure_trusted_origin(request, settings)
    client_ip = resolve_request_client_ip(
        request,
        getattr(settings, "trusted_proxy_ips", ()) or (),
        trust_cloudflare_headers=getattr(settings, "trust_cloudflare_headers", False),
    )
    pending_token = (
        request.cookies.get(getattr(settings, "effective_otp_pending_cookie_name", "rl_otp_pending"), "")
        or request.cookies.get("rl_otp_pending", "")
    )
    device_hash = ensure_device_token_cookie(request, response, settings)

    try:
        user, session, raw_token, summary = verify_otp_challenge(
            db,
            settings,
            pending_token=pending_token,
            code=payload.code,
            client_ip=client_ip,
            headers=dict(request.headers),
            device_token_hash=device_hash,
        )
    except OtpChallengeTerminatedError as exc:
        if exc.attempt_info:
            info = exc.attempt_info
            actor = db.get(User, info["user_id"]) if info.get("user_id") else None
            attempt_recipients = (
                collect_login_alert_recipients(db, actor)
                if actor is not None
                else collect_privileged_alert_recipients(db)
            )
            if attempt_recipients:
                ip_geo = info.get("ip_geo") or {}
                attempt_ua = info.get("user_agent") or request.headers.get("user-agent")
                parsed_attempt_ua = parse_user_agent(attempt_ua)
                background_tasks.add_task(
                    send_signin_attempt_alert_batch,
                    settings,
                    recipients=attempt_recipients,
                    actor_name=info.get("user_name"),
                    actor_email=info.get("user_email") or "",
                    actor_role=info.get("user_role") or "staff",
                    google_email=info.get("google_email"),
                    ip_address=info.get("ip_address") or client_ip,
                    location_label=resolve_location_label(info.get("gps_address"), ip_geo),
                    isp=ip_geo.get("isp"),
                    device_summary=parsed_attempt_ua.get("summary"),
                    user_agent=attempt_ua,
                    gps_lat=info.get("browser_geo_lat"),
                    gps_lng=info.get("browser_geo_lng"),
                    gps_ip_distance_km=info.get("gps_ip_distance_km"),
                    anomalies=list(info.get("anomalies") or []),
                    failure_reason=info.get("failure_reason") or "Verification was not completed",
                    attempt_time_utc=datetime.now(timezone.utc),
                )
        err_resp = JSONResponse(
            status_code=401,
            content={"error": {"code": exc.term_code, "message": exc.message, "restart_required": True}},
        )
        clear_otp_pending_cookies(err_resp, settings)
        return err_resp

    clear_otp_pending_cookies(response, settings)
    max_age = max(60, int((session.absolute_expires_at - session.last_activity_at).total_seconds()))
    set_session_cookies(response, settings, raw_token, max_age)

    recipients = collect_login_alert_recipients(db, user)
    if recipients:
        ip_geo = summary.get("ip_geo") or {}
        parsed_ua = summary.get("parsed_ua") or {}
        background_tasks.add_task(
            send_login_alert_batch,
            settings,
            recipients=recipients,
            actor_name=user.name,
            actor_email=user.email,
            actor_role=user.role,
            google_email=summary.get("google_email"),
            ip_address=client_ip,
            location_label=resolve_location_label(summary.get("gps_address"), ip_geo),
            isp=ip_geo.get("isp"),
            device_summary=parsed_ua.get("summary"),
            user_agent=request.headers.get("user-agent"),
            gps_lat=summary.get("browser_geo_lat"),
            gps_lng=summary.get("browser_geo_lng"),
            gps_ip_distance_km=summary.get("gps_ip_distance_km"),
            anomalies=list(summary.get("anomalies") or []),
            login_time_utc=datetime.now(timezone.utc),
        )

    landing = resolve_default_landing_route(user, summary.get("redirect_to"))
    return {"user": serialize_user(user), "redirect_to": landing}


@router.post("/auth/login")
def auth_login(
    payload: LoginRequest,
    request: Request,
    response: FastAPIResponse,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict:
    from app.core.audit import record_audit_event
    from app.core.client_address import resolve_request_client_ip
    from app.services.security_telemetry_service import detect_login_anomalies, format_location_label, parse_user_agent, resolve_ip_geo

    ensure_trusted_origin(request, settings)
    client_ip = resolve_request_client_ip(request, getattr(settings, "trusted_proxy_ips", ()) or ())
    user_agent = request.headers.get("user-agent")
    req_headers = dict(request.headers)
    geo_info = resolve_ip_geo(db, client_ip, headers=req_headers)

    user, session, raw_token = login_with_password(
        db,
        settings,
        payload.email,
        payload.password,
        user_agent=user_agent,
        ip_address=client_ip,
        headers=req_headers,
        geo_info=geo_info,
    )
    max_age = int((session.absolute_expires_at - session.last_activity_at).total_seconds())
    set_auth_cookies(response, settings, raw_token, max_age)

    parsed_ua = parse_user_agent(user_agent)
    location_label = format_location_label(geo_info)
    anomalies = detect_login_anomalies(
        db,
        user.id,
        client_ip,
        geo_info.get("network_prefix"),
        geo_info.get("city"),
        session.device_fingerprint,
        exclude_session_id=session.id,
    )

    # Asynchronously dispatch branded login confirmation email via Resend
    login_recipients = collect_login_alert_recipients(db, user)
    if login_recipients:
        background_tasks.add_task(
            send_login_alert_batch,
            settings,
            recipients=login_recipients,
            actor_name=user.name,
            actor_email=user.email,
            actor_role=user.role,
            google_email=None,
            ip_address=client_ip,
            location_label=location_label,
            isp=geo_info.get("isp"),
            device_summary=parsed_ua.get("summary"),
            user_agent=user_agent,
            anomalies=anomalies,
            login_time_utc=datetime.now(timezone.utc),
        )
    _ = record_audit_event

    return {"user": serialize_user(user), "redirect_to": resolve_default_landing_route(user)}



@router.post("/auth/logout")
def auth_logout(
    request: Request,
    response: FastAPIResponse,
    auth: AuthContext | None = Depends(current_auth_optional),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict:
    from app.core.audit import record_audit_event

    if auth is not None:
        record_audit_event(
            db,
            auth.user.id,
            "auth.logout",
            "auth_session",
            auth.session.id,
            {"email": auth.user.email},
            request=request,
            session_id=auth.session.id,
            geo_city=auth.session.geo_city,
            geo_country=auth.session.geo_country,
        )
        revoke_session(db, auth.session, auth.user.id, reason="user_logout")
    clear_auth_cookies(response, settings)
    return {"signed_out": True}



@router.get("/auth/me")
def me(user: User = Depends(current_user), settings: Settings = Depends(settings_dep)) -> dict:
    return {
        **serialize_user(user),
        "capabilities": workspace_capabilities(user),
        "stage_label": getattr(settings, "app_stage_label", "") or "",
    }



@router.post("/users")
def user_create(payload: UserCreateRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    created = create_user(
        db,
        user,
        payload.email,
        payload.role,
        password=payload.password,
        name=payload.name,
        google_email=payload.google_email,
        otp_email=payload.otp_email,
        alert_email=payload.alert_email,
        portal_roles=payload.portal_roles,
    )
    return serialize_user(created)



@router.get("/users")
def users_list(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if user.role not in {Role.DEV.value, Role.ADMIN.value}:
        raise AppError("Only developers and administrators can manage user accounts.", 403)

    five_mins_ago = utcnow() - timedelta(minutes=5)

    active_session_subq = (
        select(AuthSession.user_id)
        .where(
            AuthSession.last_activity_at >= five_mins_ago,
            AuthSession.revoked_at.is_(None)
        )
        .group_by(AuthSession.user_id)
    ).subquery()

    query = select(User, active_session_subq.c.user_id.is_not(None).label('is_online')).outerjoin(
        active_session_subq, User.id == active_session_subq.c.user_id
    ).order_by(User.created_at.desc())

    if user.role != Role.DEV.value:
        query = query.where(User.role != Role.DEV.value)

    results = db.execute(query).all()
    return {"users": [serialize_user(u, is_online=bool(is_online)) for u, is_online in results]}



@router.patch("/users/{user_id}")
def users_update(user_id: str, payload: UserUpdateRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    target = db.get(User, user_id)
    if not target:
        raise AppError("User not found.", 404)
    updated = update_user(
        db,
        user,
        target,
        email=payload.email,
        role=payload.role,
        status=payload.status,
        password=payload.password,
        name=payload.name,
        google_email=payload.google_email,
        otp_email=payload.otp_email,
        alert_email=payload.alert_email,
        reset_google_sub=payload.reset_google_sub,
        portal_roles=payload.portal_roles,
    )
    return serialize_user(updated)


@router.post("/users/{user_id}/notify-onboarding")
def user_notify_onboarding(
    user_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> dict[str, Any]:
    """Send onboarding instructions with assigned Google login email & Outlook OTP email."""
    require_role(user, Role.DEV, Role.ADMIN)
    target = db.get(User, user_id)
    if not target:
        raise AppError("User not found.", 404)
    if user.role != Role.DEV.value and target.role == Role.DEV.value:
        raise AppError("Administrators cannot trigger onboarding notifications for Dev accounts.", 403)
    if not target.google_email or not target.otp_email:
        raise AppError("Set both Google OAuth email and Outlook OTP email before sending onboarding instructions.", 400)

    recipient = target.alert_email or target.otp_email
    sent, err = send_onboarding_notification(
        settings,
        recipient_email=recipient,
        user_name=target.name,
        google_email=target.google_email,
        otp_email=target.otp_email,
        role=target.role,
        login_url=f"{settings.app_origin}/login",
    )
    if not sent:
        raise AppError(err or "Failed to send onboarding notification email.", 502)

    target.auth_notified_at = utcnow()
    db.add(
        AuditEvent(
            actor_id=user.id,
            action="user.onboarding_notified",
            entity_type="user",
            entity_id=target.id,
            details={"recipient": recipient, "google_email": target.google_email, "otp_email": target.otp_email},
        )
    )
    db.commit()
    return {"notified": True, "recipient": recipient, "auth_notified_at": target.auth_notified_at.isoformat()}



@router.delete("/users/{user_id}")
def user_delete(user_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    target = db.get(User, user_id)
    if not target:
        raise AppError("User not found.", 404)
    delete_user(db, user, target)
    return {"deleted": True, "user_id": user_id}



@router.post("/users/{user_id}/sessions/revoke")
def user_sessions_revoke(
    user_id: str,
    request: Request,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    from app.core.audit import record_audit_event

    user = auth.user
    if user.role not in {Role.DEV.value, Role.ADMIN.value}:
        raise AppError("Only developers and administrators can manage user accounts and staff roles.", 403)
    target = db.get(User, user_id)
    if not target:
        raise AppError("User not found.", 404)
    if user.role != Role.DEV.value and target.role == Role.DEV.value:
        raise AppError("You do not have permission to revoke a developer's sessions.", 403)
    revoked_count = revoke_user_sessions(db, target.id, user.id)
    record_audit_event(
        db,
        user.id,
        "security.revoke_user_sessions",
        "user",
        target.id,
        {"target_email": target.email, "revoked_count": revoked_count},
        request=request,
        session_id=auth.session.id,
        geo_city=auth.session.geo_city,
        geo_country=auth.session.geo_country,
    )
    db.commit()
    return {"revoked_sessions": revoked_count}



@router.post("/auth/change-password")
def auth_change_password(
    payload: UserPasswordChangeRequest,
    request: Request,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> dict:
    from app.core.client_address import resolve_request_client_ip

    updated = change_password(
        db,
        auth.user,
        payload.current_password,
        payload.new_password,
        current_session_id=auth.session.id,
        ip_address=resolve_request_client_ip(request, getattr(settings, "trusted_proxy_ips", ()) or ()),
        user_agent=request.headers.get("user-agent"),
    )
    return {"user": serialize_user(updated)}

