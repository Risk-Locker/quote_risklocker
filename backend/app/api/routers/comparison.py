"""Marketing Comparison API router."""

from __future__ import annotations

import copy
import logging
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

from app.domain.betterment_engine import resolve_quote_inception_date
from app.domain.motor.money import ZERO, q2, q_rate, to_decimal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from pathlib import Path
from app.api.deps import current_user, require_motor_portal_user, settings_dep
from app.auth.rbac import require_role
from app.core.audit import record_audit_event
from app.core.config import Settings, get_settings
from app.core.errors import AppError, _integrity_message
from app.db.session import get_db
from app.services.realtime_hub import build_tenure_sync_targets, publish_realtime_update, realtime_hub
from app.models.enums import RecordStatus, Role
from app.models.tables import DraftBenefitSelection, InsuranceCompany, InsuranceTenure, Session as SessionModel, TenureComparisonEntry, TrashRecord, UploadedFile, User, new_id
from app.services.marketing_comparison.whatsapp_teaser_service import (
    clear_confirmed_tenure_whatsapp_teaser,
    compile_style_to_template,
    confirm_tenure_whatsapp_teaser,
    create_whatsapp_teaser_template,
    delete_whatsapp_teaser_template,
    get_quick_whatsapp_teaser,
    get_whatsapp_teaser_studio_state,
    list_whatsapp_teaser_templates,
    render_teaser_for_comparison,
    update_whatsapp_teaser_template,
)
from app.services.marketing_comparison_service import (
    delete_comparison_entry,
    generate_all_quotations,
    generate_quotation_for_entry,
    get_marketing_comparison,
    rank_comparison_entries,
    read_marketing_comparison,
    refresh_tenure_ledger,
    rescan_comparison_tenure,
    reset_comparison_entry_to_detected,
    save_comparison_entry,
    select_winner_and_generate_draft,
    update_tenure_fixed_costs,
)
from app.services.insurance_tenure_service import record_stage_timestamp
from app.services.snapshot_preferences_service import (
    create_betterment_note_version,
    create_snapshot_profile,
    delete_betterment_note_version,
    delete_snapshot_profile,
    get_global_snapshot_preferences,
    save_global_snapshot_preferences,
    update_betterment_note_version,
    update_snapshot_profile,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.services.upload_intake_service import create_queued_upload

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/comparison", tags=["marketing-comparison"], route_class=DecimalNumberAPIRoute, dependencies=[Depends(require_motor_portal_user)])


def _require_comparison_edit_lock(tenure_id: str, user: User) -> None:
    """Enforce single-editor lock ('Upper Hand') across all mutating comparison routes."""
    allowed, owner_info = realtime_hub.assert_can_edit("comparison", tenure_id, user.id)
    if not allowed:
        owner_name = (owner_info or {}).get("lock_owner_name") or "Another teammate"
        raise HTTPException(
            status_code=423,
            detail=(
                f"{owner_name} currently has edit control of this workspace. "
                "Ask them to hand over control or wait until they leave."
            ),
        )


from pydantic import field_validator

def _parse_flexible_float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).lower()
    if any(k in s for k in ("included", "free", "yes", "na", "n/a", "nil", "none")):
        return 0.0
    s = re.sub(r'[^\d\.\-]', '', str(v))
    try:
        return float(s) if s else 0.0
    except Exception:
        return 0.0

def _parse_flexible_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    s = str(v).lower()
    return "yes" in s or "true" in s or "included" in s or "1" in s or "on" in s

class FixedCostsUpdateRequest(BaseModel):
    road_tax: float = Field(0.0, description="Road tax amount in MYR")
    runner_fee: float = Field(0.0, description="Runner / agent service fee in MYR")
    include_road_tax: bool | None = Field(None, description="Whether to include road tax in comparisons and quotations")
    include_runner_fee: bool | None = Field(None, description="Whether to include runner fee in comparisons and quotations")
    windscreen_target: float | None = Field(None, description="Windscreen coverage amount in MYR")
    ncd_percentage: float | None = Field(None, description="NCD percentage (0-100%, e.g. 55.0 or 12.56)")
    current_ncd: float | None = Field(None, description="Deprecated: ignored to preserve per-tenure NCD isolation")
    reset_ncd_to_pdf: bool = Field(False, description="Reset this tenure's NCD back to its uploaded Cover Note / Quotation PDF value")
    coverage_start_date: str | None = Field(None, description="ISO format or YYYY-MM-DD for insurance start date")
    coverage_end_date: str | None = Field(None, description="ISO format or YYYY-MM-DD for insurance end date")
    customer_name: str | None = Field(None, description="Customer name")
    ic_no: str | None = Field(None, description="Malaysian IC or Passport number")
    vehicle_no: str | None = Field(None, description="Vehicle registration plate")
    car_brand: str | None = Field(None, description="Car brand / make (e.g. Honda, Toyota, Proton)")
    engine_cc: str | None = Field(None, description="Engine CC (e.g. 1496 CC)")
    engine_no: str | None = Field(None, description="Engine number")
    chassis_no: str | None = Field(None, description="Chassis / VIN number")
    vehicle_model: str | None = Field(None, description="Vehicle make and model")
    car_model: str | None = Field(None, description="Car model alias")
    vehicle_type: str | None = Field(None, description="Vehicle type (e.g. Car, NonSaloonCar, Lorry, Motorcycle, CompanyCar)")
    ownership_type: str | None = Field(None, description="Explicit ownership ('Private' or 'Company')")
    coverage_type: str | None = Field(None, description="Coverage type (Comprehensive, Third Party Fire & Theft, Third Party)")
    manufacture_year: int | None = Field(None, description="Vehicle year of manufacture (e.g. 2020)")
    quotation_discount: float | None = Field(None, description="Global quotation discount in MYR")
    motor_discount_pct: float | None = Field(None, description="Percentage discount applied to motor insurance (0-100%)")
    plate_change_mode: Literal["correction", "interchange"] = Field("correction", description="'correction' or 'interchange' when changing an existing real plate")

    @field_validator("road_tax", "runner_fee", "windscreen_target", "ncd_percentage", "current_ncd", "quotation_discount", "motor_discount_pct", mode="before")
    def parse_floats(cls, v):
        return _parse_flexible_float(v)


class ComparisonEntryUpsertRequest(BaseModel):
    id: str | None = None
    company_name: str
    sum_insured: float = 0.0
    valuation_type: str = "market_value"
    motor_premium: float = 0.0
    towing_limit: str = "Unlimited"
    agreed_value: bool = False
    waiver_betterment: bool = False
    excess: float = 0.0
    discount: float | None = None
    windscreen_sum_insured: float | None = None
    special_perils: str | None = None
    llp: str | None = None
    llop: str | None = None
    llp_llop: str | None = None
    extra_addons: dict[str, str] | None = None
    betterment_rate: float | None = None
    betterment_mode: str | None = None
    is_recommended: bool = False
    is_manual: bool = True
    notes: str | None = None
    logo_override: dict[str, Any] | None = None
    basic_figure_amount: float | None = None
    source_quotation_no: str | None = None
    expected_version: int | None = None

    @field_validator("sum_insured", "motor_premium", "excess", "windscreen_sum_insured", "basic_figure_amount", "discount", mode="before")
    def parse_floats(cls, v):
        return _parse_flexible_float(v)

    @field_validator("agreed_value", "waiver_betterment", "is_recommended", "is_manual", mode="before")
    def parse_bools(cls, v):
        return _parse_flexible_bool(v)


class SelectWinnerRequest(BaseModel):
    entry_id: str = Field(..., description="ID of the winning comparison entry")
    force_state: bool | None = Field(None, description="Optional explicit boolean state; if None, toggles current state")


class RoadTaxPreviewRequest(BaseModel):
    capacity: str | float | int | None = None
    unit: str | None = None
    vehicle_type: str = "Car"
    owner_type: str = "Individual"
    jurisdiction: str = "West Malaysia"


class WindscreenPreviewRequest(BaseModel):
    brand: str | None = None
    model: str | None = None
    manufacture_year: int | str | None = None
    vehicle_type: str | None = None
    tenure_id: str | None = None
    session_id: str | None = None


@router.post("/calculate-road-tax")
def preview_road_tax(
    payload: RoadTaxPreviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Calculate JPJ road tax preview dynamically based on engine capacity (CC, kW, KG) and vehicle type."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.road_tax_engine import calculate_road_tax_unified
    try:
        return calculate_road_tax_unified(
            capacity=payload.capacity,
            unit=payload.unit,
            vehicle_type=payload.vehicle_type,
            owner_type=payload.owner_type,
            jurisdiction=payload.jurisdiction,
            db=db,
        )
    except Exception as e:
        logger.exception("Failed to calculate road tax preview: %s", e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/calculate-windscreen")
def preview_windscreen_coverage(
    payload: WindscreenPreviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """On-demand read-only Windscreen2U catalog calculator for manual staff inputs."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.windscreen_catalog_service import (
        extract_vehicle_identity_for_windscreen,
        lookup_windscreen_coverage_detailed,
    )

    brand = (payload.brand or "").strip() or None
    model = (payload.model or "").strip() or None
    yom: int | str | None = payload.manufacture_year
    if isinstance(yom, str) and not yom.strip():
        yom = None
    vtype = (payload.vehicle_type or "").strip() or None

    sess = db.get(SessionModel, payload.session_id) if payload.session_id else None
    if sess is not None:
        draft = getattr(sess, "draft", None)
        fields = (draft.fields or {}) if draft and isinstance(draft.fields, dict) else {}
        s_brand, s_model, s_year, s_vtype = extract_vehicle_identity_for_windscreen(
            fields,
            tracked_vehicle=getattr(sess, "tracked_vehicle", None),
            tenure=getattr(sess, "tenure", None),
            product=getattr(draft, "product", None) if draft else None,
        )
        brand = brand or s_brand
        model = model or s_model
        yom = yom if yom is not None else s_year
        vtype = vtype or s_vtype

    target_tenure_id = payload.tenure_id or (getattr(sess, "tenure_id", None) if sess else None)
    if target_tenure_id:
        ten = db.get(InsuranceTenure, target_tenure_id)
        if ten is not None:
            tv = getattr(ten, "tracked_vehicle", None)
            t_brand = getattr(tv, "car_brand", None) or getattr(ten, "car_brand", None)
            t_model = getattr(tv, "car_model", None) or getattr(ten, "vehicle_model", None)
            t_year = getattr(tv, "manufacture_year", None) or getattr(ten, "manufacture_year", None)
            t_vtype = getattr(tv, "vehicle_type", None) or getattr(ten, "vehicle_type", None)
            brand = brand or t_brand
            model = model or t_model
            yom = yom if yom is not None else t_year
            vtype = vtype or t_vtype

            if not (brand and model):
                for t_sess in getattr(ten, "sessions", None) or ():
                    t_draft = getattr(t_sess, "draft", None)
                    t_fields = (t_draft.fields or {}) if t_draft and isinstance(t_draft.fields, dict) else {}
                    sb, sm, sy, sv = extract_vehicle_identity_for_windscreen(
                        t_fields,
                        tracked_vehicle=tv,
                        tenure=ten,
                        product=getattr(t_draft, "product", None) if t_draft else None,
                    )
                    brand = brand or sb
                    model = model or sm
                    yom = yom if yom is not None else sy
                    vtype = vtype or sv
                    if brand and model:
                        break

    return lookup_windscreen_coverage_detailed(
        db,
        brand=brand,
        model=model,
        manufacture_year=yom,
        vehicle_type=vtype,
    )


class ToggleFeesRequest(BaseModel):
    include_road_tax: bool | None = None
    include_runner_fee: bool | None = None
    road_tax: float | None = None
    runner_fee: float | None = None
    motor_discount_pct: float | None = None

    @field_validator("road_tax", "runner_fee", "motor_discount_pct", mode="before")
    def parse_toggle_floats(cls, v):
        return _parse_flexible_float(v)


class SnapshotPreferencesUpdateRequest(BaseModel):
    template_id: str = Field("executive_v1", description="Snapshot template ID")
    visibility: dict[str, bool] = Field(default_factory=dict)
    hidden_addons: dict[str, bool] = Field(default_factory=dict)
    betterment_notes: dict[str, Any] | None = None
    active_profile_id: str | None = Field(
        None,
        description="Optional team profile ID linked to this default",
    )


class SnapshotProfileCreateRequest(BaseModel):
    template_id: str = Field("executive_v1", description="Snapshot template ID")
    name: str = Field(..., min_length=1, max_length=60, description="Team profile name")
    visibility: dict[str, bool] = Field(default_factory=dict)
    hidden_addons: dict[str, bool] = Field(default_factory=dict)
    betterment_notes: dict[str, Any] | None = None


class SnapshotProfileUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=60, description="Updated profile name")
    visibility: dict[str, bool] | None = None
    hidden_addons: dict[str, bool] | None = None
    betterment_notes: dict[str, Any] | None = None


class BettermentNoteVersionCreateRequest(BaseModel):
    case_key: str = Field(..., description="Betterment case key: waived, copay, or not_covered")
    label: str = Field(..., min_length=1, max_length=50, description="Version label")
    text: str = Field("", max_length=220, description="Wording template text")


class BettermentNoteVersionUpdateRequest(BaseModel):
    label: str | None = Field(None, min_length=1, max_length=50, description="Updated version label")
    text: str | None = Field(None, max_length=220, description="Updated wording template text")


@router.get("/logo-library")
def get_comparison_logo_library(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """List stored Studio company logos (read-only) for per-quote logo selection."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.business_asset_service import list_stored_company_logos

    return {"logos": list_stored_company_logos(db, user)}


@router.post("/logo-upload", status_code=status.HTTP_201_CREATED)
async def upload_comparison_custom_logo(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Upload a quote-scoped custom insurer logo to Supabase Storage (does not affect Studio)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.business_asset_service import upload_quote_custom_logo
    from app.storage.supabase import StorageError

    data = await file.read()
    try:
        asset = upload_quote_custom_logo(
            db,
            settings,
            user,
            filename=file.filename or "custom-logo.png",
            data=data,
        )
    except AppError:
        raise
    except StorageError as exc:
        logger.exception("Quote custom logo upload storage error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Logo storage error: {str(exc)[:180]}",
        ) from exc
    return {"asset": asset}


@router.get("/snapshot-preferences")
def get_snapshot_preferences(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve the globally shared team default snapshot preferences (read-only)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    return get_global_snapshot_preferences(db)


@router.put("/snapshot-preferences")
def update_snapshot_preferences(
    payload: SnapshotPreferencesUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Update the globally shared team default snapshot preferences."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return save_global_snapshot_preferences(db, user, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/snapshot-profiles", status_code=status.HTTP_201_CREATED)
def create_snapshot_profile_route(
    payload: SnapshotProfileCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Create a team-shared snapshot customization profile scoped to a template."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return create_snapshot_profile(db, user, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.put("/snapshot-profiles/{profile_id}")
def update_snapshot_profile_route(
    profile_id: str,
    payload: SnapshotProfileUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Update a team-shared snapshot customization profile."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return update_snapshot_profile(
            db,
            user,
            profile_id,
            payload.model_dump(exclude_unset=True),
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.delete("/snapshot-profiles/{profile_id}")
def delete_snapshot_profile_route(
    profile_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Delete a team-shared snapshot customization profile."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return delete_snapshot_profile(db, user, profile_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/snapshot-betterment-versions", status_code=status.HTTP_201_CREATED)
def create_snapshot_betterment_version_route(
    payload: BettermentNoteVersionCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Create a team-shared wording version for a betterment waiver case."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return create_betterment_note_version(db, user, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.put("/snapshot-betterment-versions/{case_key}/{version_id}")
def update_snapshot_betterment_version_route(
    case_key: str,
    version_id: str,
    payload: BettermentNoteVersionUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Update a team-shared betterment wording version."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return update_betterment_note_version(
            db,
            user,
            case_key,
            version_id,
            payload.model_dump(exclude_unset=True),
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.delete("/snapshot-betterment-versions/{case_key}/{version_id}")
def delete_snapshot_betterment_version_route(
    case_key: str,
    version_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Delete a team-shared betterment wording version."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return delete_betterment_note_version(db, user, case_key, version_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


class WhatsAppTeaserTemplateCompileRequest(BaseModel):
    tenure_id: str = Field(..., min_length=1)
    sample_text: str = Field(..., min_length=1, max_length=6000)
    selected_entry_ids: list[str] | None = None
    options: dict[str, Any] | None = None


class WhatsAppTeaserBlueprintPreviewRequest(BaseModel):
    tenure_id: str = Field(..., min_length=1)
    template_body: str = Field(..., min_length=1, max_length=8000)
    entry_block_body: str = Field("", max_length=4000)
    selected_entry_ids: list[str] | None = None
    options: dict[str, Any] | None = None


class WhatsAppTeaserTemplateCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: str | None = Field(None, max_length=240)
    quote_mode: Literal["single", "multi", "both"] = "both"
    scope: Literal["personal", "team"] = "team"
    is_default_single: bool = False
    is_default_multi: bool = False
    render_mode: Literal["deterministic", "ai_styled", "hybrid"] = "hybrid"
    template_body: str = Field(..., min_length=1, max_length=8000)
    entry_block_body: str = Field("", max_length=4000)
    style_config: dict[str, Any] | None = None
    example_output: str | None = Field(None, max_length=6000)


class WhatsAppTeaserTemplateUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=240)
    quote_mode: Literal["single", "multi", "both"] | None = None
    scope: Literal["personal", "team"] | None = None
    is_default_single: bool | None = None
    is_default_multi: bool | None = None
    render_mode: Literal["deterministic", "ai_styled", "hybrid"] | None = None
    template_body: str | None = Field(None, min_length=1, max_length=8000)
    entry_block_body: str | None = Field(None, max_length=4000)
    style_config: dict[str, Any] | None = None
    example_output: str | None = Field(None, max_length=6000)


class WhatsAppTeaserRenderRequest(BaseModel):
    selected_entry_ids: list[str] | None = None
    template_id: str | None = None
    builtin_style_id: str | None = None
    options: dict[str, Any] | None = None
    use_ai: bool = False
    instruction: str = Field("", max_length=800)
    current_draft: str | None = Field(None, max_length=6000)
    previous_variants: list[str] | None = None
    regenerate: bool = False


class WhatsAppTeaserConfirmRequest(BaseModel):
    teaser_text: str = Field(..., min_length=1, max_length=8000)
    selected_entry_ids: list[str] | None = None
    template_id: str | None = None
    builtin_style_id: str | None = None
    options: dict[str, Any] | None = None
    source_mode: Literal["deterministic", "ai", "manual_edit", "saved_template"] = "deterministic"


@router.get("/whatsapp-teaser-templates")
def list_whatsapp_teaser_templates_route(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """List personal & team-shared cross-ledger WhatsApp teaser templates (read-only)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    return {"templates": list_whatsapp_teaser_templates(db, user)}


@router.post("/whatsapp-teaser-templates/compile-preview")
def compile_whatsapp_teaser_template_preview_route(
    payload: WhatsAppTeaserTemplateCompileRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Compile a liked WhatsApp teaser into a parameterized cross-ledger template preview (read-only)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        from app.services.marketing_comparison.whatsapp_teaser_service import build_teaser_fact_pack

        data = read_marketing_comparison(db, payload.tenure_id)
        prec = (payload.options or {}).get("pricing_precision") or "exact"
        fact_pack = build_teaser_fact_pack(
            data,
            selected_entry_ids=payload.selected_entry_ids,
            pricing_precision=prec,
        )
        return compile_style_to_template(
            payload.sample_text,
            fact_pack,
            options=payload.options,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg) from exc
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg) from exc


@router.post("/whatsapp-teaser-templates/preview-blueprint")
def preview_whatsapp_teaser_blueprint_route(
    payload: WhatsAppTeaserBlueprintPreviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Render a blueprint preview against live comparison data (pure read-only, 0 AI tokens)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        from app.services.marketing_comparison.whatsapp_teaser_service import (
            build_teaser_fact_pack,
            render_blueprint,
            verify_teaser_numbers,
        )

        data = read_marketing_comparison(db, payload.tenure_id)
        prec = (payload.options or {}).get("pricing_precision") or "exact"
        fact_pack = build_teaser_fact_pack(
            data,
            selected_entry_ids=payload.selected_entry_ids,
            pricing_precision=prec,
        )
        preview_text = render_blueprint(
            payload.template_body,
            payload.entry_block_body,
            fact_pack,
            payload.options,
        )
        ver = verify_teaser_numbers(preview_text, fact_pack)
        return {
            "preview_text": preview_text,
            "math_verified": ver["math_verified"],
            "math_warnings": ver["math_warnings"],
        }
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg) from exc
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg) from exc


@router.post("/whatsapp-teaser-templates", status_code=status.HTTP_201_CREATED)
def create_whatsapp_teaser_template_route(
    payload: WhatsAppTeaserTemplateCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Create a reusable cross-ledger WhatsApp teaser template."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return create_whatsapp_teaser_template(db, user, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.put("/whatsapp-teaser-templates/{template_id}")
def update_whatsapp_teaser_template_route(
    template_id: str,
    payload: WhatsAppTeaserTemplateUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Update a saved WhatsApp teaser template or default flags."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return update_whatsapp_teaser_template(
            db,
            user,
            template_id,
            payload.model_dump(exclude_unset=True),
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.delete("/whatsapp-teaser-templates/{template_id}")
def delete_whatsapp_teaser_template_route(
    template_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Soft-delete a saved WhatsApp teaser template."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return delete_whatsapp_teaser_template(db, user, template_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/{tenure_id}")
def get_comparison(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Retrieve full marketing comparison matrix for an insurance tenure."""
    try:
        return read_marketing_comparison(db, tenure_id)
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to retrieve marketing comparison for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to load comparison")


@router.post("/{tenure_id}/materialize")
def materialize_comparison(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Idempotently materialize comparison entries for a tenure at write time."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    from app.services.marketing_comparison.materialize import materialize_comparison_entries

    try:
        return materialize_comparison_entries(db, tenure_id)
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to materialize comparison for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to materialize comparison")


@router.post("/{tenure_id}/refresh-ledger")
def refresh_ledger(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Re-extract customer & vehicle ledger from uploaded quotations via recency waterfall, recalculating road tax dynamically."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        return refresh_tenure_ledger(db, tenure_id)
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to refresh ledger for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to refresh ledger")


class LedgerReextractPreviewRequest(BaseModel):
    mode: Literal["single", "selected", "all"]
    session_ids: list[str] = Field(default_factory=list)


class LedgerReextractApplyRequest(BaseModel):
    mode: Literal["single", "selected", "all"]
    source_session_ids: list[str] = Field(default_factory=list)
    fields: dict[str, Any] = Field(default_factory=dict)
    top_source: dict[str, Any] | None = None


@router.post("/{tenure_id}/ledger-reextract/preview")
def preview_ledger_reextract_route(
    tenure_id: str,
    payload: LedgerReextractPreviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Preview 3-mode ledger re-extraction (single quote, selected quotes/refs, or all equally)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from app.services.ledger_reextract_service import preview_ledger_reextract

    try:
        return preview_ledger_reextract(
            db,
            tenure_id,
            mode=payload.mode,
            session_ids=payload.session_ids,
        )
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)


@router.post("/{tenure_id}/ledger-reextract/apply")
def apply_ledger_reextract_route(
    tenure_id: str,
    payload: LedgerReextractApplyRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Confirm and apply 3-mode ledger re-extraction to Customer & Vehicle Ledger."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from app.services.ledger_reextract_service import apply_ledger_reextract

    try:
        return apply_ledger_reextract(
            db,
            tenure_id,
            fields=payload.fields,
            mode=payload.mode,
            source_session_ids=payload.source_session_ids,
            top_source=payload.top_source,
            user=user,
            origin_tab_id=x_client_tab_id,
        )
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)


@router.post("/{tenure_id}/touch-activity")
def touch_comparison_activity(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Stamp last_edited_at/by on active sessions in this comparison tenure when Snapshot or work occurs."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenure not found")
    from app.services.session_service import touch_tenure_sessions_activity

    touch_tenure_sessions_activity(db, tenure_id, user)
    db.commit()
    return {"ok": True, "tenure_id": tenure_id}


def _refresh_change_log_meta_in_payload(db: Session, res: Any, tenure_id: str) -> None:
    if not isinstance(res, dict):
        return
    from app.services.activity_change_log_service import count_tenure_change_logs_batch
    from app.services.company_names import display_staff_name

    cnt = count_tenure_change_logs_batch(db, [tenure_id]).get(tenure_id, 0)
    res["change_log_count"] = cnt
    t_dict = res.get("tenure")
    if isinstance(t_dict, dict):
        t_dict["change_log_count"] = cnt
        t_row = db.scalar(
            select(InsuranceTenure)
            .options(selectinload(InsuranceTenure.last_edited_by))
            .where(InsuranceTenure.id == tenure_id)
        )
        if t_row is not None:
            t_dict["last_edited_by_id"] = getattr(t_row, "last_edited_by_id", None)
            t_dict["last_edited_by_name"] = display_staff_name(getattr(t_row, "last_edited_by", None))
            t_dict["last_edited_at"] = (
                t_row.last_edited_at.isoformat() if getattr(t_row, "last_edited_at", None) else None
            )


@router.post("/{tenure_id}/fixed-costs")
def update_fixed_costs(
    tenure_id: str,
    payload: FixedCostsUpdateRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Update tenure-level fixed costs and coverage dates."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        if payload.ncd_percentage is not None and (payload.ncd_percentage < 0 or payload.ncd_percentage > 100):
            raise HTTPException(status_code=422, detail="NCD percentage must be between 0 and 100%.")
        tenure_obj = db.get(InsuranceTenure, tenure_id)
        tv_obj = getattr(tenure_obj, "tracked_vehicle", None) if tenure_obj else None
        before_fc = (
            {
                "road_tax": tenure_obj.road_tax,
                "runner_fee": tenure_obj.runner_fee,
                "include_road_tax": tenure_obj.include_road_tax,
                "include_runner_fee": tenure_obj.include_runner_fee,
                "windscreen_target": tenure_obj.windscreen_target,
                "ncd_percentage": tenure_obj.ncd_percentage,
                "coverage_start_date": tenure_obj.coverage_start_date,
                "coverage_end_date": tenure_obj.coverage_end_date,
                "customer_name": tenure_obj.customer_name,
                "vehicle_no": tenure_obj.vehicle_no,
                "car_brand": getattr(tv_obj, "car_brand", None) if tv_obj else None,
                "car_model": getattr(tv_obj, "car_model", None) if tv_obj else None,
                "engine_cc": getattr(tv_obj, "engine_cc", None) if tv_obj else None,
                "engine_no": getattr(tv_obj, "engine_no", None) if tv_obj else None,
                "chassis_no": getattr(tv_obj, "chassis_no", None) if tv_obj else None,
                "manufacture_year": getattr(tv_obj, "manufacture_year", None) if tv_obj else None,
                "coverage_type": getattr(tenure_obj, "coverage_type", None),
                "quotation_discount": getattr(tenure_obj, "quotation_discount", None),
                "motor_discount_pct": getattr(tenure_obj, "motor_discount_pct", None),
            }
            if tenure_obj is not None
            else {}
        )
        res = update_tenure_fixed_costs(
            db,
            tenure_id,
            road_tax=payload.road_tax,
            runner_fee=payload.runner_fee,
            include_road_tax=payload.include_road_tax,
            include_runner_fee=payload.include_runner_fee,
            windscreen_target=payload.windscreen_target,
            ncd_percentage=payload.ncd_percentage,
            current_ncd=payload.current_ncd,
            reset_ncd_to_pdf=payload.reset_ncd_to_pdf,
            coverage_start_date=payload.coverage_start_date,
            coverage_end_date=payload.coverage_end_date,
            customer_name=payload.customer_name,
            ic_no=payload.ic_no,
            vehicle_no=payload.vehicle_no,
            car_brand=payload.car_brand,
            engine_cc=payload.engine_cc,
            engine_no=payload.engine_no,
            chassis_no=payload.chassis_no,
            vehicle_model=payload.vehicle_model or payload.car_model,
            vehicle_type=payload.vehicle_type,
            ownership_type=payload.ownership_type,
            coverage_type=payload.coverage_type,
            manufacture_year=payload.manufacture_year,
            quotation_discount=payload.quotation_discount,
            motor_discount_pct=payload.motor_discount_pct,
            plate_change_mode=payload.plate_change_mode,
            user_id=user.id,
        )
        if tenure_obj is not None:
            db.refresh(tenure_obj)
            tv_after = getattr(tenure_obj, "tracked_vehicle", None)
            after_fc = {
                "road_tax": tenure_obj.road_tax,
                "runner_fee": tenure_obj.runner_fee,
                "include_road_tax": tenure_obj.include_road_tax,
                "include_runner_fee": tenure_obj.include_runner_fee,
                "windscreen_target": tenure_obj.windscreen_target,
                "ncd_percentage": tenure_obj.ncd_percentage,
                "coverage_start_date": tenure_obj.coverage_start_date,
                "coverage_end_date": tenure_obj.coverage_end_date,
                "customer_name": tenure_obj.customer_name,
                "vehicle_no": tenure_obj.vehicle_no,
                "car_brand": getattr(tv_after, "car_brand", None) if tv_after else None,
                "car_model": getattr(tv_after, "car_model", None) if tv_after else None,
                "engine_cc": getattr(tv_after, "engine_cc", None) if tv_after else None,
                "engine_no": getattr(tv_after, "engine_no", None) if tv_after else None,
                "chassis_no": getattr(tv_after, "chassis_no", None) if tv_after else None,
                "manufacture_year": getattr(tv_after, "manufacture_year", None) if tv_after else None,
                "coverage_type": getattr(tenure_obj, "coverage_type", None),
                "quotation_discount": getattr(tenure_obj, "quotation_discount", None),
                "motor_discount_pct": getattr(tenure_obj, "motor_discount_pct", None),
            }
            from app.services.activity_change_log_service import (
        count_tenure_change_logs_batch,
        record_serious_changes,
    )
            fc_diffs = [(k, before_fc[k], after_fc[k]) for k in before_fc.keys() if before_fc[k] != after_fc[k]]
            record_serious_changes(
                db,
                tenure=tenure_obj,
                actor_id=user.id,
                target_type="tenure",
                changes=fc_diffs,
            )
        record_audit_event(
            db,
            user.id,
            "comparison.fixed_costs_update",
            "insurance_tenure",
            tenure_id,
            payload.model_dump(exclude_none=True),
            request=request,
        )
        db.commit()
        _refresh_change_log_meta_in_payload(db, res, tenure_id)
        fc_fields = [k for k in payload.model_dump(exclude_none=True).keys()]
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Fixed costs updated",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
            changed_fields=fc_fields or ["fixed_costs"],
            action_kind="fixed_costs",
        )
        return res

    except IntegrityError as exc:
        db.rollback()
        msg, code = _integrity_message(exc)
        raise HTTPException(status_code=code, detail=msg)
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to update fixed costs for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update fixed costs")


@router.post("/{tenure_id}/toggle-fees")
def toggle_tenure_fees(
    tenure_id: str,
    payload: ToggleFeesRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Quickly toggle include_road_tax and/or include_runner_fee, or adjust fee amounts."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenure not found")

    rt = q2(payload.road_tax) if payload.road_tax is not None else q2(tenure.road_tax)
    rf = q2(payload.runner_fee) if payload.runner_fee is not None else q2(tenure.runner_fee)
    inc_rt = payload.include_road_tax if payload.include_road_tax is not None else (tenure.include_road_tax is not False)
    inc_rf = payload.include_runner_fee if payload.include_runner_fee is not None else (tenure.include_runner_fee is not False)
    if payload.motor_discount_pct is not None and (payload.motor_discount_pct < 0 or payload.motor_discount_pct > 100):
        raise HTTPException(status_code=422, detail="Motor discount percentage must be between 0 and 100%.")

    before_toggle = {
        "road_tax": tenure.road_tax,
        "runner_fee": tenure.runner_fee,
        "include_road_tax": tenure.include_road_tax is not False,
        "include_runner_fee": tenure.include_runner_fee is not False,
        "motor_discount_pct": getattr(tenure, "motor_discount_pct", None),
    }

    try:
        res = update_tenure_fixed_costs(
            db,
            tenure_id,
            road_tax=rt,
            runner_fee=rf,
            include_road_tax=inc_rt,
            include_runner_fee=inc_rf,
            motor_discount_pct=payload.motor_discount_pct,
        )
        db.refresh(tenure)
        after_toggle = {
            "road_tax": tenure.road_tax,
            "runner_fee": tenure.runner_fee,
            "include_road_tax": tenure.include_road_tax is not False,
            "include_runner_fee": tenure.include_runner_fee is not False,
            "motor_discount_pct": getattr(tenure, "motor_discount_pct", None),
        }
        from app.services.activity_change_log_service import (
        count_tenure_change_logs_batch,
        record_serious_changes,
    )
        toggle_diffs = [(k, before_toggle[k], after_toggle[k]) for k in before_toggle.keys()]
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=user.id,
            target_type="tenure",
            changes=toggle_diffs,
        )
        record_audit_event(
            db,
            user.id,
            "comparison.toggle_fees",
            "insurance_tenure",
            tenure_id,
            {"road_tax": str(rt), "runner_fee": str(rf), "include_road_tax": inc_rt, "include_runner_fee": inc_rf},
            request=request,
        )
        db.commit()
        _refresh_change_log_meta_in_payload(db, res, tenure_id)
        toggle_changed = [
            k
            for k in ("road_tax", "runner_fee", "include_road_tax", "include_runner_fee", "motor_discount_pct")
            if getattr(payload, k, None) is not None
        ]
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Fees toggled",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
            changed_fields=toggle_changed or ["road_tax", "runner_fee", "include_road_tax", "include_runner_fee"],
            action_kind="toggle_fees",
        )
        return res
    except AppError:
        raise
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to toggle fees for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to toggle fees")


class UpdateComparisonRemarksRequest(BaseModel):
    remarks: str | None = Field(default="", max_length=5000)


@router.patch("/{tenure_id}/remarks")
def update_comparison_remarks(
    tenure_id: str,
    payload: UpdateComparisonRemarksRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Save quick comparison-workspace remarks uniquely for this vehicle tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenure not found")

    raw_remarks = payload.remarks or ""
    cleaned = raw_remarks.strip()
    tenure.comparison_remarks = cleaned if cleaned else None
    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Comparison remarks updated",
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
    )
    return {
        "tenure_id": tenure_id,
        "comparison_remarks": tenure.comparison_remarks or "",
    }


@router.post("/{tenure_id}/entry")
def upsert_entry(
    tenure_id: str,
    payload: ComparisonEntryUpsertRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Create or update an underwriter comparison column."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        existing_before = db.get(TenureComparisonEntry, payload.id) if payload.id else None
        _TRACK_ENTRY_LOG_KEYS = (
            "sum_insured", "valuation_type", "motor_premium", "basic_premium",
            "excess", "discount", "towing_limit", "waiver_betterment",
            "windscreen_sum_insured", "special_perils", "llp", "llop",
            "extra_addons", "selected_bundle", "notes", "manual_rank", "is_hidden",
            "logo_override",
        )
        before_entry_vals = (
            {k: copy.deepcopy(getattr(existing_before, k, None)) for k in _TRACK_ENTRY_LOG_KEYS}
            if existing_before is not None
            else {}
        )
        res = save_comparison_entry(db, tenure_id, payload.model_dump())
        tenure_obj = db.get(InsuranceTenure, tenure_id)
        saved_entry = db.get(TenureComparisonEntry, payload.id) if payload.id else db.scalar(
            select(TenureComparisonEntry)
            .where(
                TenureComparisonEntry.tenure_id == tenure_id,
                TenureComparisonEntry.company_name == payload.company_name,
            )
            .order_by(TenureComparisonEntry.updated_at.desc())
        )
        if tenure_obj is not None and saved_entry is not None and existing_before is not None:
            from app.services.activity_change_log_service import record_serious_changes
            entry_diffs = [
                (k, before_entry_vals.get(k), getattr(saved_entry, k, None))
                for k in _TRACK_ENTRY_LOG_KEYS
            ]
            record_serious_changes(
                db,
                tenure=tenure_obj,
                actor_id=user.id,
                target_type="quotation",
                changes=entry_diffs,
                session_id=saved_entry.session_id,
                entry_id=saved_entry.id,
                company_name=saved_entry.company_name,
            )
        if tenure_obj is not None and saved_entry is not None and existing_before is None:
            from app.services.quote_task_service import (
                mark_tenure_quote_task_manual_entry,
                resolve_quote_tasks_for_tenures_batch,
            )

            mark_tenure_quote_task_manual_entry(
                db,
                tenure_obj,
                company_id=getattr(saved_entry, "company_id", None),
                company_name=getattr(saved_entry, "company_name", None),
                actor_id=user.id,
            )
            if isinstance(res, dict):
                res["quote_tasks"] = resolve_quote_tasks_for_tenures_batch(db, [tenure_obj]).get(tenure_obj.id)
        verification_res = None
        if tenure_obj is not None and saved_entry is not None:
            from app.services.workspace_value_verifier import safe_run_verification, verify_comparison_entry_values

            verification_res = safe_run_verification(db, verify_comparison_entry_values, tenure=tenure_obj, entry=saved_entry)
        record_audit_event(
            db,
            user.id,
            "comparison.entry_upsert",
            "insurance_tenure",
            tenure_id,
            payload.model_dump(exclude_none=True),
            request=request,
        )
        db.commit()
        _refresh_change_log_meta_in_payload(db, res, tenure_id)
        if verification_res is not None and isinstance(res, dict):
            res["verification"] = verification_res
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Comparison entry saved",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except AppError:
        raise
    except ValueError as e:
        err_msg = str(e)
        if "Concurrent modification conflict" in err_msg:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=err_msg)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=err_msg)
    except Exception as e:
        logger.exception("Failed to upsert comparison entry for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to save entry")


@router.delete("/{tenure_id}/entry/{entry_id}")
def delete_entry(
    tenure_id: str,
    entry_id: str,
    all_versions: bool = Query(default=False, description="Delete all versions of this underwriter"),
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Delete a comparison column."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        res = delete_comparison_entry(
            db,
            tenure_id,
            entry_id,
            delete_all_versions=all_versions,
            user=user,
            settings=settings,
        )
        record_audit_event(
            db,
            user.id,
            "comparison.entry_delete",
            "insurance_tenure",
            tenure_id,
            {"entry_id": entry_id, "all_versions": all_versions},
            request=request,
        )
        db.commit()
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Comparison entry deleted",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except AppError:
        raise
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to delete entry %s in tenure %s: %s", entry_id, tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to delete entry")


@router.post("/{tenure_id}/entry/{entry_id}/reset")
def reset_entry(
    tenure_id: str,
    entry_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Reset a manual override back to original AI detected values for a specific entry."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        res = reset_comparison_entry_to_detected(db, tenure_id, entry_id)
        from app.services.session_service import touch_tenure_sessions_activity
        touch_tenure_sessions_activity(db, tenure_id, user)
        db.commit()
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Comparison entry reset",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except AppError:
        raise
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to reset entry %s in tenure %s: %s", entry_id, tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to reset entry")


@router.post("/{tenure_id}/winner")
def choose_winner(
    tenure_id: str,
    payload: SelectWinnerRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Select or toggle the winning underwriter from comparison and prepare Quotation Builder draft."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        res = select_winner_and_generate_draft(
            db,
            tenure_id,
            payload.entry_id,
            user.id,
            force_state=payload.force_state,
        )
        record_audit_event(
            db,
            user.id,
            "comparison.select_winner",
            "insurance_tenure",
            tenure_id,
            {"entry_id": payload.entry_id, "force_state": payload.force_state},
            request=request,
        )
        from app.services.session_service import touch_tenure_sessions_activity
        touch_tenure_sessions_activity(db, tenure_id, user)
        db.commit()
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Winner updated",
            extra_scopes=("ledger", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except AppError:
        raise
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to select winner for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to select winner")


@router.get("/{tenure_id}/whatsapp-teaser")
def get_whatsapp_teaser(
    tenure_id: str,
    pricing_precision: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Return confirmed WhatsApp teaser if locked for this comparison, else default template output (pure read-only)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return get_quick_whatsapp_teaser(
            db,
            tenure_id,
            read_marketing_comparison,
            user=user,
            pricing_precision=pricing_precision,
        )
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to generate WhatsApp teaser for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to format teaser")


@router.get("/{tenure_id}/whatsapp-teaser/state")
def get_whatsapp_teaser_studio_state_route(
    tenure_id: str,
    session_id: str | None = Query(default=None),
    pricing_precision: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Bootstrap WhatsApp Teaser Studio state (confirmed teaser, quotes, templates, initial preview)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return get_whatsapp_teaser_studio_state(
            db,
            user,
            tenure_id,
            read_marketing_comparison,
            initial_session_id=session_id,
            pricing_precision=pricing_precision,
        )
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to load WhatsApp teaser studio state for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to load WhatsApp teaser studio")


@router.post("/{tenure_id}/whatsapp-teaser/render")
def render_whatsapp_teaser_route(
    tenure_id: str,
    payload: WhatsAppTeaserRenderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Render, AI-rewrite, or regenerate a WhatsApp teaser preview without mutating DB state."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        data = read_marketing_comparison(db, tenure_id)
        return render_teaser_for_comparison(
            db,
            user,
            data,
            selected_entry_ids=payload.selected_entry_ids,
            template_id=payload.template_id,
            builtin_style_id=payload.builtin_style_id,
            options=payload.options,
            use_ai=payload.use_ai,
            instruction=payload.instruction,
            current_draft=payload.current_draft,
            previous_variants=payload.previous_variants,
            regenerate=payload.regenerate,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to render WhatsApp teaser for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to render WhatsApp teaser")


@router.post("/{tenure_id}/whatsapp-teaser/confirm")
def confirm_whatsapp_teaser_route(
    tenure_id: str,
    payload: WhatsAppTeaserConfirmRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Confirm and lock the generated WhatsApp teaser for this comparison until replaced."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        data = read_marketing_comparison(db, tenure_id)
        res = confirm_tenure_whatsapp_teaser(db, user, tenure_id, data, payload.model_dump())
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="WhatsApp teaser confirmed",
            extra_scopes=("ledger",),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except AppError:
        raise
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to confirm WhatsApp teaser for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to confirm WhatsApp teaser")


@router.delete("/{tenure_id}/whatsapp-teaser/confirm")
def clear_confirmed_whatsapp_teaser_route(
    tenure_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Unlock/clear the confirmed WhatsApp teaser for this comparison."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        res = clear_confirmed_tenure_whatsapp_teaser(db, user, tenure_id)
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="WhatsApp teaser unlocked",
            extra_scopes=("ledger",),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except Exception as e:
        logger.exception("Failed to unlock WhatsApp teaser for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to unlock WhatsApp teaser")


@router.post("/{tenure_id}/upload-quote")
async def upload_comparison_quote(
    tenure_id: str,
    file: UploadFile = File(...),
    is_test: bool = Form(False),
    document_mode: Literal["auto", "quotation", "covernote", "ref"] = Form("auto"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Upload an underwriter quotation, cover note, or Ref (PDF/Image) directly into this comparison deal.

    Always attaches the upload to the selected comparison ledger regardless of filename date.
    Same-filename re-uploads are allowed; same-slot quotations/Refs auto-replace cleanly upon completion.
    """
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Tenure {tenure_id} not found")

    idempotency_key = f"comp_{tenure_id}_{new_id()[:12]}"
    try:
        queued = await create_queued_upload(
            db,
            settings,
            owner_id=user.id,
            upload=file,
            idempotency_key=idempotency_key,
            enhanced_reading=True,
            is_test=is_test,
            tenure_id=tenure_id,
            document_mode=document_mode,
            priority=10,
        )
        if queued.session:
            queued.session.tenure_id = tenure_id
            queued.session.is_tenure_active = True
            from app.services.session_service import touch_tenure_sessions_activity
            touch_tenure_sessions_activity(db, tenure_id, user)
            db.commit()

        return {
            "status": "success",
            "session_id": queued.session.id if queued.session else None,
            "job_id": queued.job.id if queued.job else None,
            "uploaded_file_id": queued.uploaded_file.id if queued.uploaded_file else None,
        }
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to upload quotation PDF for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{tenure_id}/entry/{entry_id}/generate-quote")
def generate_single_entry_quote(
    tenure_id: str,
    entry_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Generate official Risk-Locker quotation for a specific comparison card."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        return generate_quotation_for_entry(db, tenure_id, entry_id, user.id)
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to generate quote for entry %s under tenure %s: %s", entry_id, tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to generate quote")


@router.post("/{tenure_id}/generate-all-quotes")
def generate_all_deal_quotes(
    tenure_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Generate official Risk-Locker quotations for all underwriter cards under this comparison deal."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    try:
        results = generate_all_quotations(db, tenure_id, user.id)
        return {
            "status": "success",
            "tenure_id": tenure_id,
            "generated_count": len(results),
            "quotes": results,
        }
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
class ComparisonRescanRequest(BaseModel):
    session_id: str | None = None
    deep: bool = True


class ConvertRefSessionRequest(BaseModel):
    is_referred_case: bool


@router.post("/{tenure_id}/sessions/{session_id}/convert-ref")
def convert_comparison_session_ref_mode(
    tenure_id: str,
    session_id: str,
    payload: ConvertRefSessionRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Toggle a session between Referred Case (Ref) and Normal Quotation inside a comparison ledger."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from sqlalchemy.orm.attributes import flag_modified
    from app.extraction.referred_case import hydrate_referred_case_draft_from_ledger
    from app.models.tables import CustomerAccount, QuotationDraft, TrackedVehicle

    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenure not found")
    session = db.get(SessionModel, session_id)
    if not session or session.tenure_id != tenure_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found in this ledger")
    draft = db.get(QuotationDraft, session.draft_id) if session.draft_id else None
    if not draft:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quotation draft not found")

    opts = dict(draft.display_options or {})
    opts["is_referred_case"] = bool(payload.is_referred_case)
    if not payload.is_referred_case:
        opts.pop("ref_full_quote_hint", None)
    draft.display_options = opts
    flag_modified(draft, "display_options")

    if payload.is_referred_case:
        veh = db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
        cust = db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None
        hydrate_referred_case_draft_from_ledger(draft, tenure=tenure, veh=veh, cust_account=cust)

    db.flush()
    refreshed = get_marketing_comparison(db, tenure_id, allow_commit=True)
    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Converted quotation Ref mode",
        extra_scopes=("ledger", "workspace"),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
    )
    return refreshed


@router.post("/{tenure_id}/redetect")
def start_comparison_redetect(
    tenure_id: str,
    payload: ComparisonRescanRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Start a cancellable multi-pass Deep Re-detect job for all quotes (or a single quote) under this comparison."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from app.services.redetect_job_service import start_comparison_redetect_job

    return start_comparison_redetect_job(
        db,
        tenure_id,
        user,
        settings,
        session_id=payload.session_id if payload else None,
    )


@router.post("/{tenure_id}/rescan")
def rescan_comparison(
    tenure_id: str,
    payload: ComparisonRescanRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Force deep re-extract and rescan quotation session(s) under this comparison tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    try:
        return rescan_comparison_tenure(
            db,
            tenure_id,
            user=user,
            settings=settings,
            session_id=payload.session_id if payload else None,
            deep=payload.deep if payload else True,
        )
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)
    except Exception as e:
        logger.exception("Failed to rescan comparison tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to rescan comparison")


async def _ingest_timeline_policy_upload(
    *,
    tenure_id: str,
    file: UploadFile,
    direction: Literal["previous", "future"],
    target_tenure_id: str | None,
    target_year: int | None,
    x_client_tab_id: str | None,
    db: Session,
    settings: Settings,
    user: User,
) -> dict[str, Any]:
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenure not found")

    from dateutil.relativedelta import relativedelta
    from app.services.insurance_tenure_service import _calculate_policy_end_date
    from app.services.marketing_comparison.policy_timeline import resolve_vehicle_tenure_chain

    prev_chain, future_chain = resolve_vehicle_tenure_chain(db, tenure)
    all_chain_ids = {t.id for t in prev_chain} | {t.id for t in future_chain}

    target_tenure: InsuranceTenure | None = None
    created_new = False
    if target_tenure_id:
        cand = db.get(InsuranceTenure, target_tenure_id)
        if not cand or cand.is_discarded or cand.deleted_at is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target timeline tenure not found")
        if cand.id != tenure.id and cand.id not in all_chain_ids and cand.tracked_vehicle_id != tenure.tracked_vehicle_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target tenure belongs to a different vehicle")
        target_tenure = cand

    if target_tenure is None and target_year is not None:
        year_start = datetime(target_year, 1, 1, tzinfo=timezone.utc)
        year_end = datetime(target_year, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
        pool = prev_chain if direction == "previous" else future_chain
        for cand in pool:
            if cand.coverage_start_date:
                cs = cand.coverage_start_date if cand.coverage_start_date.tzinfo else cand.coverage_start_date.replace(tzinfo=timezone.utc)
                if year_start <= cs <= year_end:
                    target_tenure = cand
                    break

    if target_tenure is None and direction == "previous" and not target_year and tenure.previous_tenure_id:
        cand_prev = db.get(InsuranceTenure, tenure.previous_tenure_id)
        if cand_prev and not cand_prev.is_discarded and cand_prev.deleted_at is None:
            target_tenure = cand_prev

    if target_tenure is None and direction == "previous" and not target_year and prev_chain:
        target_tenure = prev_chain[0]

    if target_tenure is None and direction == "future" and not target_year and future_chain:
        target_tenure = future_chain[0]

    if target_tenure is None:
        created_new = True
        if direction == "previous":
            anchor = prev_chain[-1] if prev_chain else tenure
            anchor_start = anchor.coverage_start_date or datetime.now(timezone.utc)
            if anchor_start.tzinfo is None:
                anchor_start = anchor_start.replace(tzinfo=timezone.utc)
            if target_year is not None:
                t_start = anchor_start.replace(year=target_year)
            else:
                t_start = anchor_start - relativedelta(years=1)
            t_end = _calculate_policy_end_date(t_start)
            t_status = "hit"
            t_stage = "Close - Win"
        else:
            anchor = future_chain[-1] if future_chain else tenure
            anchor_end = anchor.coverage_end_date or anchor.coverage_start_date or datetime.now(timezone.utc)
            if anchor_end.tzinfo is None:
                anchor_end = anchor_end.replace(tzinfo=timezone.utc)
            if target_year is not None:
                base_s = anchor.coverage_start_date or anchor_end
                if base_s.tzinfo is None:
                    base_s = base_s.replace(tzinfo=timezone.utc)
                t_start = base_s.replace(year=target_year)
            else:
                t_start = anchor_end + relativedelta(days=1)
            t_end = _calculate_policy_end_date(t_start)
            t_status = "draft"
            t_stage = "Quotations"

        if t_start.tzinfo is None:
            t_start = t_start.replace(tzinfo=timezone.utc)
        if t_end.tzinfo is None:
            t_end = t_end.replace(tzinfo=timezone.utc)

        target_tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=tenure.tracked_vehicle_id,
            customer_id=tenure.customer_id,
            vehicle_no=tenure.vehicle_no,
            customer_name=tenure.customer_name,
            coverage_start_date=t_start,
            coverage_end_date=t_end,
            status=t_status,
            stage=t_stage,
            business_type="Renewal",
            tenure_chain_id=tenure.tenure_chain_id,
            expiry_month=t_end.strftime("%Y-%m"),
            road_tax=q2(tenure.road_tax),
            runner_fee=q2(tenure.runner_fee),
            include_road_tax=tenure.include_road_tax,
            include_runner_fee=tenure.include_runner_fee,
            sub_agent_name=tenure.sub_agent_name,
            created_by_id=user.id,
            is_hidden=False,
            is_projected=False,
            is_discarded=False,
        )
        db.add(target_tenure)
        db.flush()

    def _as_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    if (
        direction == "previous"
        and not tenure.previous_tenure_id
        and target_tenure.coverage_start_date is not None
        and tenure.coverage_start_date is not None
        and _as_utc(target_tenure.coverage_start_date) < _as_utc(tenure.coverage_start_date)
    ):
        tenure.previous_tenure_id = target_tenure.id
    if target_tenure.tenure_chain_id != tenure.tenure_chain_id:
        target_tenure.tenure_chain_id = tenure.tenure_chain_id
    db.commit()
    db.refresh(target_tenure)

    idempotency_key = f"tl_{direction}_{target_tenure.id}_{new_id()[:12]}"
    try:
        queued = await create_queued_upload(
            db,
            settings,
            owner_id=user.id,
            upload=file,
            idempotency_key=idempotency_key,
            enhanced_reading=False,
            is_test=False,
            tenure_id=target_tenure.id,
        )
        if queued.session:
            queued.session.tenure_id = target_tenure.id
            queued.session.is_tenure_active = True
            db.commit()

        if queued.job and queued.job.state == "queued":
            try:
                from app.storage.supabase import SupabaseStorage
                from app.workers.extraction_worker import process_extraction_job

                try:
                    storage_inst = SupabaseStorage(settings)
                except Exception:
                    storage_inst = None
                process_extraction_job(
                    db,
                    settings,
                    queued.job,
                    worker_id=f"tl_policy_{new_id()[:8]}",
                    storage=storage_inst,
                )
            except Exception as extract_exc:
                logger.warning("Inline extraction warning for timeline policy job %s: %s", queued.job.id, extract_exc)

        try:
            get_marketing_comparison(db, target_tenure.id)
        except Exception as mat_exc:
            logger.warning("Could not materialize comparison for target_tenure %s: %s", target_tenure.id, mat_exc)

        from app.extraction.referred_case import is_referred_case_session
        from app.models.tables import QuotationDraft as _QuotationDraft

        db.refresh(target_tenure)
        uploaded_is_ref = False
        if queued.session:
            db.refresh(queued.session)
            fresh_draft = db.get(_QuotationDraft, queued.session.draft_id) if queued.session.draft_id else None
            uploaded_is_ref = bool(is_referred_case_session(queued.session, draft=fresh_draft))
            if not uploaded_is_ref and created_new and queued.session.coverage_start_date:
                s_dt = queued.session.coverage_start_date
                if s_dt.tzinfo is None:
                    s_dt = s_dt.replace(tzinfo=timezone.utc)
                target_tenure.coverage_start_date = s_dt
                e_dt = queued.session.coverage_end_date or _calculate_policy_end_date(s_dt)
                if e_dt.tzinfo is None:
                    e_dt = e_dt.replace(tzinfo=timezone.utc)
                target_tenure.coverage_end_date = e_dt
                target_tenure.expiry_month = e_dt.strftime("%Y-%m")

        # Re-link chronological chain links cleanly so multi-year ordering stays accurate
        prev_after, future_after = resolve_vehicle_tenure_chain(db, tenure)
        ordered_chain = list(reversed(prev_after)) + [tenure] + list(future_after)
        for idx in range(1, len(ordered_chain)):
            if not ordered_chain[idx].previous_tenure_id or ordered_chain[idx].id == target_tenure.id:
                ordered_chain[idx].previous_tenure_id = ordered_chain[idx - 1].id

        prev_entries = list(
            db.scalars(
                select(TenureComparisonEntry)
                .where(TenureComparisonEntry.tenure_id == target_tenure.id)
                .order_by(TenureComparisonEntry.is_recommended.desc(), TenureComparisonEntry.total_payable.asc())
            ).all()
        )
        best_entry = prev_entries[0] if prev_entries else None
        if not uploaded_is_ref:
            if target_tenure.covernote_session_id and queued.session and queued.session.id == target_tenure.covernote_session_id:
                if queued.session.policy_number:
                    target_tenure.policy_number = queued.session.policy_number
            elif best_entry:
                if best_entry.company_id:
                    target_tenure.winning_company_id = best_entry.company_id
                if to_decimal(best_entry.total_payable, ZERO) > ZERO:
                    target_tenure.won_premium = q2(best_entry.total_payable)
                if getattr(best_entry, "quotation_ref", None):
                    target_tenure.winning_quotation_ref = best_entry.quotation_ref

        if target_tenure.coverage_end_date:
            target_tenure.expiry_month = target_tenure.coverage_end_date.strftime("%Y-%m")
        if not uploaded_is_ref and (direction == "previous" or target_tenure.covernote_session_id):
            target_tenure.status = "hit"
            target_tenure.stage = "Close - Win"
            record_stage_timestamp(target_tenure, "Close - Win")
        target_tenure.is_hidden = False
        target_tenure.is_projected = False

        from app.services.marketing_comparison.ncd_evaluator import sync_tenure_ncd_from_documents

        sync_tenure_ncd_from_documents(db, target_tenure)

        db.commit()
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary=f"{'Previous' if direction == 'previous' else 'Future'} policy extracted and linked to ledger",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id if isinstance(x_client_tab_id, str) else None,
        )
        return {
            "status": "success",
            "direction": direction,
            "prev_tenure_id": target_tenure.id,
            "target_tenure_id": target_tenure.id,
            "session_id": queued.session.id if queued.session else None,
            "job_id": queued.job.id if queued.job else None,
            "uploaded_file_id": queued.uploaded_file.id if queued.uploaded_file else None,
        }
    except Exception as e:
        logger.exception("Failed to upload timeline policy PDF for tenure %s: %s", tenure_id, e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{tenure_id}/upload-timeline-policy")
async def upload_timeline_policy(
    tenure_id: str,
    file: UploadFile = File(...),
    direction: Literal["previous", "future"] = Form("previous"),
    target_tenure_id: str | None = Form(None),
    target_year: int | None = Form(None),
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Upload a Cover Note or Quotation PDF for any earlier (previous) or later (future) policy box."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    if target_tenure_id:
        _require_comparison_edit_lock(target_tenure_id, user)
    return await _ingest_timeline_policy_upload(
        tenure_id=tenure_id,
        file=file,
        direction=direction,
        target_tenure_id=target_tenure_id,
        target_year=target_year,
        x_client_tab_id=x_client_tab_id,
        db=db,
        settings=settings,
        user=user,
    )


@router.post("/{tenure_id}/upload-previous-policy")
async def upload_previous_policy(
    tenure_id: str,
    file: UploadFile = File(...),
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Upload a Cover Note or Quotation PDF for the previous policy year, extract everything, and link it in the ledger."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    return await _ingest_timeline_policy_upload(
        tenure_id=tenure_id,
        file=file,
        direction="previous",
        target_tenure_id=None,
        target_year=None,
        x_client_tab_id=x_client_tab_id,
        db=db,
        settings=settings,
        user=user,
    )


class UpdateComparisonEntryPatch(BaseModel):
    is_hidden: bool | None = None
    manual_rank: int | None = None
    sum_insured: float | None = None
    motor_premium: float | None = None
    agreed_value: bool | None = None
    valuation_type: str | None = None
    waiver_betterment: bool | None = None
    betterment_rate: float | None = None
    betterment_mode: str | None = None
    basic_figure_amount: float | None = None
    towing_limit: str | None = None
    special_perils: str | None = None
    llp: str | None = None
    llop: str | None = None
    llp_llop: str | None = None
    extra_addons: dict[str, str] | None = None
    selected_bundle: dict[str, Any] | None = None
    clear_selected_bundle: bool = False
    excess: float | None = None
    windscreen_sum_insured: float | None = None
    notes: str | None = None
    expected_version: int | None = None
    clear_override_field: str | None = None
    confirm_review_fields: list[str] | None = None


class AddonConfigCustomCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=80)
    apply_to_entry_id: str | None = None
    apply_to_covernote: bool = False


class ComparisonAddonConfigPatch(BaseModel):
    pin_key: str | None = None
    unpin_key: str | None = None
    hide_key: str | None = None
    show_bundle_row: bool | None = None
    add_custom_addon: AddonConfigCustomCreate | None = None
    remove_custom_key: str | None = None


@router.patch("/{tenure_id}/addon-config")
def patch_comparison_addon_config(
    tenure_id: str,
    payload: ComparisonAddonConfigPatch,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Configure pinned/hidden extra add-ons, bundle row visibility, and tenure-scoped custom add-ons."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from sqlalchemy.orm.attributes import flag_modified
    from app.services.marketing_comparison.covernote_sync import sync_and_update_covernote
    from app.services.marketing_comparison.dynamic_addons import (
        is_allowed_comparison_addon_key,
        normalize_addon_key,
        slugify_custom_addon_key,
    )
    from app.services.marketing_comparison.materialize import record_manual_overrides
    from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison
    from app.services.marketing_comparison_service import get_marketing_comparison

    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=404, detail="Tenure not found")

    cfg = dict(getattr(tenure, "comparison_addon_config", None) or {})
    pinned = [normalize_addon_key(k) for k in (cfg.get("pinned_keys") or []) if is_allowed_comparison_addon_key(k, allow_custom=True)]
    hidden = [normalize_addon_key(k) for k in (cfg.get("hidden_keys") or []) if is_allowed_comparison_addon_key(k, allow_custom=True)]
    custom_list = [dict(c) for c in (cfg.get("custom_addons") or []) if isinstance(c, dict) and c.get("key")]

    if payload.pin_key:
        pk = normalize_addon_key(payload.pin_key)
        if not is_allowed_comparison_addon_key(pk, allow_custom=True):
            raise HTTPException(
                status_code=422,
                detail=f"Add-on '{payload.pin_key}' is not an allowed comparison unique add-on.",
            )
        if pk not in pinned:
            pinned.append(pk)
        hidden = [hk for hk in hidden if hk != pk]
    if payload.unpin_key:
        uk = normalize_addon_key(payload.unpin_key)
        pinned = [pk for pk in pinned if pk != uk]
    if payload.hide_key:
        hk = normalize_addon_key(payload.hide_key)
        if hk:
            pinned = [pk for pk in pinned if pk != hk]
            if hk not in hidden:
                hidden.append(hk)
    if payload.show_bundle_row is not None:
        cfg["show_bundle_row"] = bool(payload.show_bundle_row)
    if payload.remove_custom_key:
        rk = normalize_addon_key(payload.remove_custom_key)
        custom_list = [c for c in custom_list if normalize_addon_key(c.get("key")) != rk]
        pinned = [pk for pk in pinned if pk != rk]
        hidden = [hk for hk in hidden if hk != rk]

    created_key: str | None = None
    created_label: str | None = None
    if payload.add_custom_addon is not None:
        clean_lbl = payload.add_custom_addon.label.strip()
        if not clean_lbl:
            raise HTTPException(status_code=422, detail="Custom add-on name cannot be empty.")
        base_slug = slugify_custom_addon_key(clean_lbl)
        existing_keys = {normalize_addon_key(c.get("key")) for c in custom_list}
        existing_match = next(
            (c for c in custom_list if str(c.get("label") or "").strip().lower() == clean_lbl.lower()),
            None,
        )
        if existing_match:
            created_key = normalize_addon_key(existing_match.get("key"))
            created_label = str(existing_match.get("label") or clean_lbl)
        else:
            cand = base_slug
            suffix = 2
            while cand in existing_keys:
                cand = f"{base_slug}-{suffix}"
                suffix += 1
            created_key = cand
            created_label = clean_lbl
            custom_list.append({"key": created_key, "label": created_label})
        if created_key not in pinned:
            pinned.append(created_key)
        hidden = [hk for hk in hidden if hk != created_key]

    cfg["pinned_keys"] = list(dict.fromkeys(pinned))
    cfg["hidden_keys"] = list(dict.fromkeys(hidden))
    cfg["custom_addons"] = custom_list
    tenure.comparison_addon_config = cfg
    flag_modified(tenure, "comparison_addon_config")

    if created_key and payload.add_custom_addon is not None:
        uid = user.id if getattr(user, "id", None) else None
        if payload.add_custom_addon.apply_to_entry_id:
            target_entry = db.get(TenureComparisonEntry, payload.add_custom_addon.apply_to_entry_id)
            if not target_entry or target_entry.tenure_id != tenure_id:
                raise HTTPException(status_code=404, detail="Target comparison entry not found")
            cur_ea = dict(getattr(target_entry, "extra_addons", None) or {})
            cur_ea[created_key] = "Yes"
            target_entry.extra_addons = cur_ea
            flag_modified(target_entry, "extra_addons")
            record_manual_overrides(target_entry, edited_fields=["extra_addons"])
            target_entry.version = (target_entry.version or 1) + 1
            if target_entry.session_id:
                sync_session_draft_from_comparison(
                    db,
                    tenure,
                    target_entry.session_id,
                    edited_fields=["extra_addons"],
                    field_values={
                        "extra_addons": cur_ea,
                        "extra_addon_labels": {created_key: created_label or created_key},
                    },
                    explicit_motor_premium=False,
                    user_id=uid,
                )
        if payload.add_custom_addon.apply_to_covernote:
            sync_and_update_covernote(
                db,
                tenure_id,
                {"extra_addons": {created_key: "Yes"}},
                user_id=uid,
            )

    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Updated comparison extra add-ons",
        extra_scopes=("workspace",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
        action_kind="addon_config_update",
    )
    return get_marketing_comparison(db, tenure_id, allow_commit=True)


@router.patch("/{tenure_id}/entries/{entry_id}")
def patch_comparison_entry(
    tenure_id: str,
    entry_id: str,
    payload: UpdateComparisonEntryPatch,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Inline-edit comparison card fields, visibility, manual rank, or revert a single manual override."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from sqlalchemy.orm.attributes import flag_modified
    from app.services.marketing_comparison.materialize import (
        clear_entry_review_flags,
        get_entry_overrides,
        get_entry_redetect_conflicts,
        get_entry_review_flags,
        is_field_overridden,
        record_manual_overrides,
    )
    from app.services.marketing_comparison_service import (
        _extract_excess,
        _resolve_comparison_benefits,
    )

    entry = db.get(TenureComparisonEntry, entry_id)
    if not entry or entry.tenure_id != tenure_id:
        raise HTTPException(status_code=404, detail="Comparison entry not found")

    # Never block staff with 409 version conflicts; safely clamp overlong fields to DB column limits
    if payload.towing_limit is not None:
        payload.towing_limit = payload.towing_limit.strip()[:100]
    if payload.special_perils is not None:
        payload.special_perils = payload.special_perils.strip()[:50]
    if payload.llp is not None:
        payload.llp = payload.llp.strip()[:50]
    if payload.llop is not None:
        payload.llop = payload.llop.strip()[:50]
    if payload.llp_llop is not None:
        payload.llp_llop = payload.llp_llop.strip()[:50]
    if payload.notes is not None:
        payload.notes = payload.notes.strip()[:160]
    if payload.excess is not None and payload.excess < 0:
        raise HTTPException(status_code=422, detail="Excess cannot be negative.")
    if payload.windscreen_sum_insured is not None and payload.windscreen_sum_insured < 0:
        raise HTTPException(status_code=422, detail="Windscreen sum insured cannot be negative.")
    if payload.sum_insured is not None and payload.sum_insured < 0:
        raise HTTPException(status_code=422, detail="Sum insured cannot be negative.")
    if payload.motor_premium is not None and payload.motor_premium < 0:
        raise HTTPException(status_code=422, detail="Motor premium cannot be negative.")
    if payload.betterment_rate is not None and (payload.betterment_rate < 0 or payload.betterment_rate > 100):
        raise HTTPException(status_code=422, detail="Betterment rate must be between 0 and 100%.")

    from datetime import datetime, timezone
    from decimal import Decimal
    from app.domain.quote_sync_engine import _bundle_towing_effect_value, resolve_session_company_id
    from app.models.tables import BenefitConcept, CompanyBenefitBundle, CompanyBenefitBundleTier
    from app.services.marketing_comparison.benefits_extractor import _extract_valuation_type
    from app.services.marketing_comparison.dynamic_addons import (
        load_company_addon_and_bundle_catalog,
        normalize_addon_key,
        normalize_dynamic_addon_flag,
        sanitize_extra_addons_map,
    )
    from app.services.marketing_comparison.towing_evaluator import resolve_insurer_towing_limit
    from app.services.marketing_comparison.ncd_evaluator import (
        check_has_betterment_peril,
        evaluate_betterment_rules,
        format_betterment_waiver_display,
        get_standard_betterment_rate,
        normalize_betterment_display,
    )
    from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison

    tenure = db.get(InsuranceTenure, tenure_id)
    _PATCH_LOG_KEYS = (
        "sum_insured", "valuation_type", "motor_premium", "basic_premium",
        "excess", "towing_limit", "waiver_betterment", "betterment_display",
        "windscreen_sum_insured", "special_perils", "llp", "llop", "llp_llop",
        "extra_addons", "selected_bundle", "notes", "manual_rank", "is_hidden",
    )
    before_patch_snap = {
        k: copy.deepcopy(getattr(entry, k, None))
        for k in _PATCH_LOG_KEYS
    }
    edited_fields: list[str] = []
    clear_field: str | None = payload.clear_override_field.strip() if payload.clear_override_field else None

    # Capture non-overridden PDF-detected baseline values BEFORE applying this edit so reverting back to detected auto-clears Manual
    s_baseline_sess = db.get(SessionModel, entry.session_id) if entry.session_id else None
    detected_baseline: dict[str, Any] = {}
    if s_baseline_sess and s_baseline_sess.draft:
        existing_overrides = set(get_entry_overrides(entry))
        opts_b = dict(s_baseline_sess.draft.display_options or {})
        detected_baseline = dict(opts_b.get("comparison_detected_baseline") or {})
        baseline_dirty = False
        baseline_fields = (
            "sum_insured",
            "motor_premium",
            "agreed_value",
            "valuation_type",
            "waiver_betterment",
            "betterment_rate",
            "towing_limit",
            "special_perils",
            "llp",
            "llop",
            "llp_llop",
            "extra_addons",
            "selected_bundle",
            "excess",
            "windscreen_sum_insured",
        )
        for bf in baseline_fields:
            if bf not in existing_overrides and bf not in detected_baseline:
                bval = getattr(entry, bf, None)
                if isinstance(bval, Decimal):
                    bval = float(bval)
                elif isinstance(bval, dict):
                    bval = dict(bval)
                detected_baseline[bf] = bval
                baseline_dirty = True
        if baseline_dirty:
            opts_b["comparison_detected_baseline"] = detected_baseline
            s_baseline_sess.draft.display_options = opts_b
            flag_modified(s_baseline_sess.draft, "display_options")

    if payload.is_hidden is not None:
        entry.is_hidden = payload.is_hidden
    if payload.manual_rank is not None:
        entry.manual_rank = payload.manual_rank if payload.manual_rank > 0 else None

    if payload.sum_insured is not None:
        entry.sum_insured = q2(payload.sum_insured)
        edited_fields.append("sum_insured")

    if payload.agreed_value is not None or payload.valuation_type is not None:
        from app.extraction.validators import normalize_valuation_code

        vt_code, is_agreed = normalize_valuation_code(payload.valuation_type, payload.agreed_value)
        entry.agreed_value = is_agreed
        entry.valuation_type = vt_code
        edited_fields.extend(["agreed_value", "valuation_type"])

    b_mode = (payload.betterment_mode or "").strip().lower()
    if b_mode == "auto":
        clear_field = "waiver_betterment"
    elif b_mode in ("na", "not_applicable", "not applicable"):
        entry.waiver_betterment = False
        entry.betterment_rate = None
        entry.betterment_display = "Not Applicable"
        edited_fields.extend(["waiver_betterment", "betterment_rate"])
    elif b_mode in ("no", "none", "copay"):
        entry.waiver_betterment = False
        entry.betterment_rate = None
        entry.betterment_display = "No"
        edited_fields.extend(["waiver_betterment", "betterment_rate"])
    elif b_mode in ("waived", "yes"):
        entry.waiver_betterment = True
        entry.betterment_rate = None
        entry.betterment_display = "Yes"
        edited_fields.extend(["waiver_betterment", "betterment_rate"])
    elif payload.betterment_rate is not None:
        b_rate_val = q2(payload.betterment_rate)
        entry.waiver_betterment = b_rate_val == ZERO
        entry.betterment_rate = None
        entry.betterment_display = "Yes" if entry.waiver_betterment else "No"
        edited_fields.extend(["waiver_betterment", "betterment_rate"])
    elif payload.waiver_betterment is not None:
        entry.waiver_betterment = bool(payload.waiver_betterment)
        entry.betterment_rate = None
        entry.betterment_display = "Yes" if entry.waiver_betterment else "No"
        edited_fields.append("waiver_betterment")

    if payload.extra_addons is not None:
        entry_comp_id = resolve_session_company_id(s_baseline_sess, entry)
        comp_addon_cat = (
            load_company_addon_and_bundle_catalog(db, entry_comp_id)
            if entry_comp_id
            else {}
        )
        cleaned_ea = sanitize_extra_addons_map(payload.extra_addons)
        if comp_addon_cat.get("has_published_catalog"):
            offered_set = set(comp_addon_cat.get("offered_keys") or set())
            existing_ea = dict(getattr(entry, "extra_addons", None) or {})
            for ak, av in cleaned_ea.items():
                if not ak.startswith("custom:") and av == "Yes" and ak not in offered_set and existing_ea.get(ak) != "Yes":
                    raise HTTPException(
                        status_code=422,
                        detail=f"Add-on '{ak}' is not offered in {entry.company_name}'s published catalog.",
                    )
        entry.extra_addons = {
            **sanitize_extra_addons_map(getattr(entry, "extra_addons", None) or {}),
            **cleaned_ea,
        }
        flag_modified(entry, "extra_addons")
        edited_fields.append("extra_addons")

    if payload.clear_selected_bundle:
        entry.selected_bundle = None
        flag_modified(entry, "selected_bundle")
        edited_fields.append("selected_bundle")
        if payload.towing_limit is None and not is_field_overridden(entry, "towing_limit"):
            entry_comp_id = resolve_session_company_id(s_baseline_sess, entry)
            comp_obj_b = db.get(InsuranceCompany, entry_comp_id) if entry_comp_id else None
            tv_b = getattr(tenure, "tracked_vehicle", None) if tenure else None
            f_b = dict(s_baseline_sess.draft.fields or {}) if (s_baseline_sess and s_baseline_sess.draft and isinstance(s_baseline_sess.draft.fields, dict)) else {}
            base_tow = resolve_insurer_towing_limit(
                company_name=entry.company_name,
                combined_text=str(f_b.get("coverage_type") or getattr(s_baseline_sess, "coverage_type", "") or ""),
                company_obj=comp_obj_b,
                vehicle_type=getattr(tv_b, "vehicle_type", None) if tv_b else None,
            )
            entry.towing_limit = "Not Included" if base_tow == "-" else base_tow
            entry.towing_km = entry.towing_limit
    elif payload.selected_bundle is not None:
        b_id = str(payload.selected_bundle.get("bundle_id") or "").strip()
        t_id = str(payload.selected_bundle.get("tier_id") or "").strip()
        bundle_row = db.get(CompanyBenefitBundle, b_id) if b_id else None
        tier_row = db.get(CompanyBenefitBundleTier, t_id) if t_id else None
        if bundle_row is None or tier_row is None or str(tier_row.bundle_id) != str(bundle_row.id):
            raise HTTPException(status_code=422, detail="Selected bundle or plan tier not found.")
        entry_comp_id = resolve_session_company_id(s_baseline_sess, entry)
        if entry_comp_id and str(bundle_row.company_id) != str(entry_comp_id):
            raise HTTPException(
                status_code=422,
                detail=f"Bundle '{bundle_row.name}' belongs to a different insurer than {entry.company_name}.",
            )
        eff_cids = {
            str(getattr(eff, "target_concept_id", "") or "")
            for eff in getattr(tier_row, "effects", None) or []
            if getattr(eff, "target_concept_id", None)
        }
        eff_concepts = (
            {c.id: c for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(eff_cids)))).all()}
            if eff_cids
            else {}
        )
        tow_eff = _bundle_towing_effect_value(tier_row, eff_concepts)
        entry.selected_bundle = {
            "bundle_id": str(bundle_row.id),
            "bundle_key": str(bundle_row.bundle_key),
            "bundle_name": str(bundle_row.name),
            "tier_id": str(tier_row.id),
            "tier_key": str(tier_row.tier_key),
            "tier_label": str(tier_row.label),
            "towing_effect": tow_eff,
        }
        flag_modified(entry, "selected_bundle")
        edited_fields.append("selected_bundle")
        if tow_eff and payload.towing_limit is None:
            entry.towing_limit = tow_eff
            entry.towing_km = tow_eff
            if "towing_limit" not in edited_fields and is_field_overridden(entry, "towing_limit"):
                record_manual_overrides(entry, clear_field="towing_limit")

    if payload.motor_premium is not None:
        entry.motor_premium = q2(payload.motor_premium)
        edited_fields.append("motor_premium")

    if payload.towing_limit is not None:
        clean_tow = payload.towing_limit.strip()
        if clean_tow.lower() in {"0", "0.0", "0 km", "rm 0", "no towing", "without towing", "not included", "none", "tiada", "nil"}:
            entry.towing_limit = "Not Included"
            entry.towing_km = "Not Included"
            edited_fields.append("towing_limit")
        elif clean_tow:
            entry.towing_limit = clean_tow
            entry.towing_km = clean_tow
            edited_fields.append("towing_limit")
        else:
            clear_field = "towing_limit"

    if payload.special_perils is not None:
        clean_sp = payload.special_perils.strip()
        if clean_sp.lower() in {"not included", "no", "none", "excluded", "-"}:
            entry.special_perils = None
            edited_fields.append("special_perils")
        elif clean_sp:
            entry.special_perils = clean_sp
            edited_fields.append("special_perils")
        else:
            entry.special_perils = None
            clear_field = "special_perils"

    if payload.llp is not None:
        clean_llp_only = payload.llp.strip()
        if clean_llp_only.lower() in {"not included", "no", "none", "excluded", "-"}:
            entry.llp = None
            edited_fields.append("llp")
        elif clean_llp_only:
            entry.llp = clean_llp_only
            edited_fields.append("llp")
        else:
            entry.llp = None
            clear_field = "llp"

    if payload.llop is not None:
        clean_llop_only = payload.llop.strip()
        if clean_llop_only.lower() in {"not included", "no", "none", "excluded", "-"}:
            entry.llop = None
            edited_fields.append("llop")
        elif clean_llop_only:
            entry.llop = clean_llop_only
            edited_fields.append("llop")
        else:
            entry.llop = None
            clear_field = "llop"

    if payload.llp is not None or payload.llop is not None:
        entry.llp_llop = "Included" if (entry.llp or entry.llop) else None
    elif payload.llp_llop is not None:
        clean_llp = payload.llp_llop.strip()
        if clean_llp.lower() in {"not included", "no", "none", "excluded", "-"}:
            entry.llp_llop = None
            edited_fields.append("llp_llop")
        elif clean_llp:
            entry.llp_llop = clean_llp
            edited_fields.append("llp_llop")
        else:
            entry.llp_llop = None
            clear_field = "llp_llop"

    if payload.excess is not None:
        entry.excess = q2(payload.excess)
        edited_fields.append("excess")

    if payload.windscreen_sum_insured is not None:
        ws_val = q2(payload.windscreen_sum_insured)
        entry.windscreen_sum_insured = ws_val if ws_val > ZERO else None
        edited_fields.append("windscreen_sum_insured")

    if payload.notes is not None:
        clean_notes = payload.notes.strip()
        entry.notes = clean_notes or None
        if clean_notes:
            edited_fields.append("notes")
        else:
            clear_field = "notes"

    if payload.basic_figure_amount is not None:
        bf_dec = q2(payload.basic_figure_amount)
        entry.basic_premium = bf_dec if bf_dec > ZERO else None
        edited_fields.append("basic_figure_amount")
        if entry.session_id:
            s = db.get(SessionModel, entry.session_id)
            if s and s.draft:
                f = dict(s.draft.fields or {})
                company_lower = (entry.company_name or "").lower()
                is_takaful = any(k in company_lower for k in ("takaful", "etiqa", "stmb", "syarikat takaful"))
                target_key = "basic_contribution" if is_takaful else "basic_premium"
                f[target_key] = {"value": payload.basic_figure_amount}
                s.draft.fields = f
                flag_modified(s.draft, "fields")

    # If a field override is cleared, restore its extracted value from the linked session if available
    if clear_field and entry.session_id:
        s_rev = db.get(SessionModel, entry.session_id)
        if s_rev:
            f_rev = dict(s_rev.draft.fields or {}) if s_rev.draft and isinstance(s_rev.draft.fields, dict) else {}
            # Clear manual_override status in draft.fields for the reverted field
            draft_keys_map = {
                "towing_limit": ("towing", "towing_limit"),
                "special_perils": ("special_perils",),
                "llp": ("llp",),
                "llop": ("llop",),
                "llp_llop": ("llp_llop",),
                "excess": ("excess", "excess_amount"),
                "windscreen_sum_insured": ("windscreen_sum_insured", "windscreen"),
                "agreed_value": ("valuation_type", "agreed_value"),
                "valuation_type": ("valuation_type", "agreed_value"),
            }
            for dk in draft_keys_map.get(clear_field, ()):
                if isinstance(f_rev.get(dk), dict) and f_rev[dk].get("status") == "manual_override":
                    f_rev.pop(dk, None)
            if s_rev.draft:
                s_rev.draft.fields = f_rev
                flag_modified(s_rev.draft, "fields")
            b_rev = _resolve_comparison_benefits(
                db,
                s_rev,
                getattr(s_rev, "company_id", None) or entry.company_id,
                f_rev,
                float(tenure.windscreen_target) if (tenure and tenure.windscreen_target) else None,
            )
            if clear_field in ("towing_limit", "towing_km"):
                from app.extraction.entity_classifier import is_motorcycle_or_lorry

                tv_clr = getattr(tenure, "tracked_vehicle", None) if tenure else None
                is_no_tow_clr = is_motorcycle_or_lorry(
                    vehicle_type=getattr(tv_clr, "vehicle_type", None) if tv_clr else None,
                    car_model=getattr(tv_clr, "car_model", None) if tv_clr else None,
                    capacity_str=getattr(tv_clr, "engine_cc", None) if tv_clr else None,
                )
                entry.towing_limit = "Not Included" if is_no_tow_clr else (b_rev.get("towing_km") or "Not Included")
                entry.towing_km = entry.towing_limit
            elif clear_field == "special_perils":
                entry.special_perils = b_rev.get("special_perils")
            elif clear_field == "llp":
                entry.llp = b_rev.get("llp")
                entry.llp_llop = "Included" if (entry.llp or entry.llop) else None
            elif clear_field == "llop":
                entry.llop = b_rev.get("llop")
                entry.llp_llop = "Included" if (entry.llp or entry.llop) else None
            elif clear_field == "llp_llop":
                entry.llp_llop = b_rev.get("llp_llop")
            elif clear_field == "extra_addons":
                entry.extra_addons = dict(b_rev.get("extra_addons") or {})
                flag_modified(entry, "extra_addons")
            elif clear_field == "selected_bundle":
                if s_rev.draft and isinstance(s_rev.draft.fields, dict) and "selected_bundle" in f_rev:
                    f_rev.pop("selected_bundle", None)
                    s_rev.draft.fields = f_rev
                    flag_modified(s_rev.draft, "fields")
                    if isinstance(s_rev.draft.scalar_decisions, dict) and "selected_bundle" in s_rev.draft.scalar_decisions:
                        sd_sb = dict(s_rev.draft.scalar_decisions)
                        sd_sb.pop("selected_bundle", None)
                        s_rev.draft.scalar_decisions = sd_sb
                        flag_modified(s_rev.draft, "scalar_decisions")
                    b_rev = _resolve_comparison_benefits(
                        db,
                        s_rev,
                        getattr(s_rev, "company_id", None) or entry.company_id,
                        f_rev,
                        float(tenure.windscreen_target) if (tenure and tenure.windscreen_target) else None,
                    )
                sb_rev = b_rev.get("selected_bundle")
                entry.selected_bundle = dict(sb_rev) if isinstance(sb_rev, dict) else None
                flag_modified(entry, "selected_bundle")
                if not is_field_overridden(entry, "towing_limit"):
                    entry.towing_limit = b_rev.get("towing_km") or "Not Included"
                    entry.towing_km = entry.towing_limit
            elif clear_field in ("waiver_betterment", "betterment_rate"):
                from app.domain.quote_sync_engine import resolve_session_company_id
                from app.models.tables import BenefitConcept

                if isinstance(f_rev.get("waiver_of_betterment"), dict) and f_rev["waiver_of_betterment"].get("status") == "manual_override":
                    f_rev.pop("waiver_of_betterment", None)
                if isinstance(f_rev.get("betterment_rate"), dict):
                    f_rev.pop("betterment_rate", None)
                if s_rev.draft:
                    s_rev.draft.fields = f_rev
                    flag_modified(s_rev.draft, "fields")
                veh_yom = getattr(tenure.tracked_vehicle, "manufacture_year", None) if (tenure and getattr(tenure, "tracked_vehicle", None)) else None
                eff_start_rev = resolve_quote_inception_date(session=s_rev, draft_fields=f_rev, tenure=tenure)
                quote_year = eff_start_rev.year if eff_start_rev else datetime.now(timezone.utc).year
                rev_selections = (
                    list(db.scalars(select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == s_rev.draft.id)).all())
                    if s_rev.draft
                    else []
                )
                rev_concepts = {c.id: c for c in db.scalars(select(BenefitConcept)).all()}
                has_p = check_has_betterment_peril(
                    f_rev,
                    b_rev.get("combined_text", ""),
                    selections=rev_selections,
                    concepts_by_id=rev_concepts,
                )
                rev_cid = resolve_session_company_id(s_rev) or entry.company_id
                comp_obj = db.get(InsuranceCompany, rev_cid) if rev_cid else None
                reg_raw_rev = f_rev.get("registration_date") or f_rev.get("reg_date")
                reg_dt_rev = reg_raw_rev.get("value") if isinstance(reg_raw_rev, dict) else reg_raw_rev
                cov_raw_rev = f_rev.get("coverage_type")
                cov_val_rev = cov_raw_rev.get("value") if isinstance(cov_raw_rev, dict) else (cov_raw_rev or getattr(s_rev, "coverage_type", None))
                from app.extraction.entity_classifier import is_passenger_car_category

                tv_bet_clr = getattr(tenure, "tracked_vehicle", None) if tenure else None
                is_car_bet_clr = is_passenger_car_category(
                    vehicle_type=getattr(tv_bet_clr, "vehicle_type", None) if tv_bet_clr else None,
                    car_model=getattr(tv_bet_clr, "car_model", None) if tv_bet_clr else None,
                    capacity_str=getattr(tv_bet_clr, "engine_cc", None) if tv_bet_clr else None,
                )
                w_auto, r_auto, d_auto = evaluate_betterment_rules(
                    yom=veh_yom,
                    quote_year=quote_year,
                    company_name=entry.company_name,
                    has_betterment_peril=has_p,
                    is_comprehensive_private=is_car_bet_clr,
                    registration_date=reg_dt_rev,
                    coverage_start_date=eff_start_rev,
                    coverage_type=cov_val_rev,
                    company_obj=comp_obj,
                )
                entry.waiver_betterment = w_auto
                entry.betterment_rate = r_auto
                entry.betterment_display = d_auto
                clear_field = "waiver_betterment"
            elif clear_field == "windscreen_sum_insured":
                entry.windscreen_sum_insured = b_rev.get("windscreen_sum_insured")
            elif clear_field == "excess":
                entry.excess = _extract_excess(f_rev, s_obj=s_rev)
            elif clear_field in ("agreed_value", "valuation_type"):
                from app.extraction.validators import normalize_valuation_code

                if "valuation_type" in detected_baseline or "agreed_value" in detected_baseline:
                    val_t_rev, agr_rev = normalize_valuation_code(
                        detected_baseline.get("valuation_type"),
                        detected_baseline.get("agreed_value"),
                    )
                else:
                    val_t_rev, agr_rev = _extract_valuation_type(f_rev, s_obj=s_rev)
                entry.valuation_type = val_t_rev
                entry.agreed_value = agr_rev
                vt_restored = (
                    "Agreed Value"
                    if val_t_rev == "agreed_value"
                    else "Not Applicable"
                    if val_t_rev == "not_applicable"
                    else "Market Value"
                )
                if s_rev.draft:
                    f_rev["valuation_type"] = {"value": vt_restored, "status": "ready"}
                    f_rev["agreed_value"] = {"value": "Yes" if agr_rev else "No", "status": "ready"}
                    s_rev.draft.fields = f_rev
                    flag_modified(s_rev.draft, "fields")
                    sd_rev = dict(s_rev.draft.scalar_decisions or {}) if isinstance(s_rev.draft.scalar_decisions, dict) else {}
                    if "valuation_type" in sd_rev:
                        sd_rev.pop("valuation_type", None)
                        s_rev.draft.scalar_decisions = sd_rev
                        flag_modified(s_rev.draft, "scalar_decisions")
                record_manual_overrides(entry, clear_field="agreed_value")
                record_manual_overrides(entry, clear_field="valuation_type")
            elif clear_field == "notes":
                entry.notes = None
    elif clear_field:
        if clear_field in ("agreed_value", "valuation_type"):
            record_manual_overrides(entry, clear_field="agreed_value")
            record_manual_overrides(entry, clear_field="valuation_type")
        if clear_field == "special_perils":
            entry.special_perils = None
        elif clear_field == "llp":
            entry.llp = None
            entry.llp_llop = "Included" if entry.llop else None
        elif clear_field == "llop":
            entry.llop = None
            entry.llp_llop = "Included" if entry.llp else None
        elif clear_field == "llp_llop":
            entry.llp_llop = None
        elif clear_field == "extra_addons":
            entry.extra_addons = {}
            flag_modified(entry, "extra_addons")
        elif clear_field == "selected_bundle":
            entry.selected_bundle = None
            flag_modified(entry, "selected_bundle")
        elif clear_field in ("waiver_betterment", "betterment_rate"):
            from app.extraction.entity_classifier import is_passenger_car_category

            tv_bet_fb = getattr(tenure, "tracked_vehicle", None) if tenure else None
            veh_yom = getattr(tv_bet_fb, "manufacture_year", None) if tv_bet_fb else None
            eff_start_fb = resolve_quote_inception_date(tenure=tenure)
            quote_year = eff_start_fb.year if eff_start_fb else datetime.now(timezone.utc).year
            is_car_bet_fb = is_passenger_car_category(
                vehicle_type=getattr(tv_bet_fb, "vehicle_type", None) if tv_bet_fb else None,
                car_model=getattr(tv_bet_fb, "car_model", None) if tv_bet_fb else None,
                capacity_str=getattr(tv_bet_fb, "engine_cc", None) if tv_bet_fb else None,
            )
            comp_obj_fb = db.get(InsuranceCompany, entry.company_id) if entry.company_id else None
            w_auto, r_auto, d_auto = evaluate_betterment_rules(
                yom=veh_yom,
                quote_year=quote_year,
                company_name=entry.company_name,
                has_betterment_peril=False,
                is_comprehensive_private=is_car_bet_fb,
                coverage_start_date=eff_start_fb,
                coverage_type=getattr(tenure, "coverage_type", None) if tenure else None,
                company_obj=comp_obj_fb,
            )
            entry.waiver_betterment = w_auto
            entry.betterment_rate = r_auto
            entry.betterment_display = d_auto
        elif clear_field == "notes":
            entry.notes = None

    auto_cleared_fields: list[str] = []
    if edited_fields and detected_baseline:
        def _norm_opt_text(val: Any) -> str:
            s = str(val or "").strip().lower()
            return "" if s in {"", "-", "—", "none", "nil", "no", "not included", "not covered", "tiada"} else s

        def _matches_detected_val(fk: str, cur_val: Any, base_val: Any) -> bool:
            if fk == "betterment_rate":
                if cur_val is None and base_val is None:
                    return True
                if (cur_val is None) != (base_val is None):
                    return False
                return abs(float(cur_val) - float(base_val)) < 0.01
            if fk in ("sum_insured", "motor_premium", "excess", "windscreen_sum_insured"):
                return abs(float(cur_val or 0.0) - float(base_val or 0.0)) < 0.01
            if fk in ("agreed_value", "waiver_betterment"):
                return bool(cur_val) == bool(base_val)
            if fk in ("special_perils", "llp", "llop", "llp_llop"):
                return _norm_opt_text(cur_val) == _norm_opt_text(base_val)
            if fk in ("towing_limit", "valuation_type"):
                return str(cur_val or "").strip().lower() == str(base_val or "").strip().lower()
            if fk == "extra_addons":
                c_map = {str(k): str(v) for k, v in (cur_val or {}).items() if str(v).strip().lower() == "yes"}
                b_map = {str(k): str(v) for k, v in (base_val or {}).items() if str(v).strip().lower() == "yes"}
                return c_map == b_map
            if fk == "selected_bundle":
                c_id = (str(cur_val.get("bundle_id") or ""), str(cur_val.get("tier_id") or "")) if isinstance(cur_val, dict) else ("", "")
                b_id = (str(base_val.get("bundle_id") or ""), str(base_val.get("tier_id") or "")) if isinstance(base_val, dict) else ("", "")
                return c_id == b_id
            return False

        remaining_edited: list[str] = []
        for ef in edited_fields:
            if ef in detected_baseline and _matches_detected_val(ef, getattr(entry, ef, None), detected_baseline[ef]):
                if ef not in auto_cleared_fields:
                    auto_cleared_fields.append(ef)
            else:
                remaining_edited.append(ef)
        # Only auto-clear agreed_value / valuation_type when BOTH match the detected baseline
        if "agreed_value" in auto_cleared_fields or "valuation_type" in auto_cleared_fields:
            av_matches = "agreed_value" in detected_baseline and _matches_detected_val(
                "agreed_value", entry.agreed_value, detected_baseline["agreed_value"]
            )
            vt_matches = "valuation_type" in detected_baseline and _matches_detected_val(
                "valuation_type", entry.valuation_type, detected_baseline["valuation_type"]
            )
            if av_matches and vt_matches:
                for af in ("agreed_value", "valuation_type"):
                    if af not in auto_cleared_fields:
                        auto_cleared_fields.append(af)
            else:
                for af in ("agreed_value", "valuation_type"):
                    if af in auto_cleared_fields:
                        auto_cleared_fields.remove(af)
                    if af in edited_fields and af not in remaining_edited:
                        remaining_edited.append(af)
        # Only auto-clear waiver_betterment / betterment_rate when BOTH match the detected baseline
        if ("waiver_betterment" in auto_cleared_fields or "betterment_rate" in auto_cleared_fields):
            wb_matches = "waiver_betterment" in detected_baseline and _matches_detected_val(
                "waiver_betterment", entry.waiver_betterment, detected_baseline["waiver_betterment"]
            )
            br_matches = "betterment_rate" in detected_baseline and _matches_detected_val(
                "betterment_rate", entry.betterment_rate, detected_baseline["betterment_rate"]
            )
            if wb_matches and br_matches:
                for bf in ("waiver_betterment", "betterment_rate"):
                    if bf not in auto_cleared_fields:
                        auto_cleared_fields.append(bf)
            else:
                for bf in ("waiver_betterment", "betterment_rate"):
                    if bf in auto_cleared_fields:
                        auto_cleared_fields.remove(bf)
                    if bf in edited_fields and bf not in remaining_edited:
                        remaining_edited.append(bf)
        edited_fields = [f for f in remaining_edited if f not in auto_cleared_fields]

    sync_fields = list(dict.fromkeys([*edited_fields, *auto_cleared_fields, *([clear_field] if clear_field else [])]))

    if edited_fields or clear_field or auto_cleared_fields:
        record_manual_overrides(
            entry,
            edited_fields=edited_fields,
            clear_field=clear_field,
        )
        for cf in auto_cleared_fields:
            record_manual_overrides(entry, clear_field=cf)
        if clear_field:
            clear_entry_review_flags(entry, [clear_field])
        if b_mode == "auto" or clear_field in ("waiver_betterment", "betterment_rate"):
            record_manual_overrides(entry, clear_field="waiver_betterment")
            record_manual_overrides(entry, clear_field="betterment_rate")
        entry.version = (entry.version or 1) + 1

    # Sync edited fields & benefits bidirectionally to linked QuotationDraft
    if sync_fields and entry.session_id:
        prem_delta_dec = sync_session_draft_from_comparison(
            db,
            tenure,
            entry.session_id,
            edited_fields=sync_fields,
            field_values={
                "sum_insured": entry.sum_insured,
                "motor_premium": entry.motor_premium,
                "agreed_value": entry.agreed_value,
                "valuation_type": entry.valuation_type,
                "waiver_betterment": entry.waiver_betterment,
                "betterment_rate": q2(entry.betterment_rate) if entry.betterment_rate is not None else None,
                "betterment_mode": b_mode,
                "betterment_display": entry.betterment_display,
                "towing_limit": entry.towing_limit,
                "special_perils": entry.special_perils or "Not Included",
                "llp": entry.llp or "Not Included",
                "llop": entry.llop or "Not Included",
                "llp_llop": entry.llp_llop or "Not Included",
                "extra_addons": sanitize_extra_addons_map(getattr(entry, "extra_addons", None) or {}),
                "extra_addon_labels": {
                    normalize_addon_key(ca["key"]): str(ca["label"])
                    for ca in ((getattr(tenure, "comparison_addon_config", None) or {}).get("custom_addons") or [])
                    if isinstance(ca, dict) and ca.get("key") and ca.get("label")
                },
                "selected_bundle": getattr(entry, "selected_bundle", None),
                "excess": entry.excess,
                "windscreen_sum_insured": entry.windscreen_sum_insured,
            },
            explicit_motor_premium=("motor_premium" in sync_fields),
            user_id=user.id if getattr(user, "id", None) else None,
        )
        if prem_delta_dec != ZERO and "motor_premium" not in sync_fields:
            entry.motor_premium = max(ZERO, q2(to_decimal(entry.motor_premium, ZERO) + prem_delta_dec))

        cleared_for_draft = list(dict.fromkeys([*auto_cleared_fields, *([clear_field] if clear_field else [])]))
        if cleared_for_draft and s_baseline_sess and s_baseline_sess.draft and isinstance(s_baseline_sess.draft.fields, dict):
            draft_clear_map = {
                "sum_insured": ("sum_insured", "coverage_amount"),
                "motor_premium": ("motor_premium", "premium", "premium_due"),
                "agreed_value": ("valuation_type",),
                "valuation_type": ("valuation_type",),
                "towing_limit": ("towing", "towing_limit"),
                "special_perils": ("special_perils",),
                "llp": ("llp", "llp_llop"),
                "llop": ("llop", "llp_llop"),
                "llp_llop": ("llp_llop",),
                "waiver_betterment": ("waiver_of_betterment",),
                "betterment_rate": ("betterment_rate",),
                "excess": ("excess", "excess_amount"),
                "windscreen_sum_insured": ("windscreen_sum_insured", "windscreen"),
                "extra_addons": ("extra_addons",),
                "selected_bundle": ("selected_bundle",),
            }
            df_clean = dict(s_baseline_sess.draft.fields)
            df_touched = False
            for cf in cleared_for_draft:
                for dk in draft_clear_map.get(cf, ()):
                    if isinstance(df_clean.get(dk), dict) and df_clean[dk].get("status") == "manual_override":
                        df_clean[dk] = {**df_clean[dk], "status": "ready"}
                        df_touched = True
            if df_touched:
                s_baseline_sess.draft.fields = df_clean
                flag_modified(s_baseline_sess.draft, "fields")

    eff_rt = q2(tenure.road_tax) if (tenure and tenure.include_road_tax is not False) else ZERO
    eff_rf = q2(tenure.runner_fee) if (tenure and tenure.include_runner_fee is not False) else ZERO
    entry.road_tax = eff_rt
    entry.runner_fee = eff_rf
    entry.include_road_tax = (tenure.include_road_tax is not False) if tenure else True
    entry.include_runner_fee = (tenure.include_runner_fee is not False) if tenure else True
    mp_entry = q2(entry.motor_premium)
    si_entry = q2(entry.sum_insured)
    entry.total_payable = q2(mp_entry + eff_rt + eff_rf)
    if si_entry > ZERO and mp_entry > ZERO:
        entry.rate_percentage = q_rate((mp_entry / si_entry) * Decimal("100"), 4)
    else:
        entry.rate_percentage = ZERO
    if tenure and tenure.covernote_session_id and entry.session_id == tenure.covernote_session_id:
        from app.domain.motor.discount_calculator import calculate_motor_discount

        flat_disc = entry.discount if entry.discount is not None else getattr(tenure, "quotation_discount", ZERO)
        disc_bd = calculate_motor_discount(
            entry.motor_premium,
            getattr(tenure, "motor_discount_pct", ZERO),
            flat_disc,
        )
        tenure.won_premium = disc_bd.net_total_payable(eff_rt, eff_rf)

    # Handle explicit user confirmation of review/uncertain flags
    confirmed_review_fields: list[str] = []
    if getattr(payload, "confirm_review_fields", None):
        confirmed_review_fields = [str(fk).strip() for fk in (payload.confirm_review_fields or []) if str(fk).strip()]
        if confirmed_review_fields:
            clear_entry_review_flags(entry, confirmed_review_fields)
            if entry.session_id:
                s_conf = db.get(SessionModel, entry.session_id)
                if s_conf and s_conf.draft:
                    if isinstance(s_conf.draft.fields, dict):
                        conf_map = {
                            "company_name": ("insurance_company", "company_name"),
                            "sum_insured": ("sum_insured", "coverage_amount", "market_value", "agreed_value"),
                            "motor_premium": ("motor_premium", "premium", "premium_due", "basic_premium", "basic_contribution"),
                            "agreed_value": ("valuation_type",),
                            "valuation_type": ("valuation_type",),
                            "towing_limit": ("towing", "towing_limit"),
                            "special_perils": ("special_perils",),
                            "llp": ("llp",),
                            "llop": ("llop",),
                            "llp_llop": ("llp_llop",),
                            "waiver_betterment": ("waiver_of_betterment",),
                            "betterment_rate": ("betterment_rate",),
                            "excess": ("excess", "excess_amount"),
                            "windscreen_sum_insured": ("windscreen_sum_insured", "windscreen"),
                        }
                        f_conf = dict(s_conf.draft.fields)
                        conf_touched = False
                        for cf in confirmed_review_fields:
                            for dk in conf_map.get(cf, (cf,)):
                                if isinstance(f_conf.get(dk), dict) and f_conf[dk].get("status") == "check_needed":
                                    f_conf[dk] = {**f_conf[dk], "status": "ready", "message": ""}
                                    conf_touched = True
                        if conf_touched:
                            s_conf.draft.fields = f_conf
                            flag_modified(s_conf.draft, "fields")
                    if "towing_limit" in confirmed_review_fields or "extra_addons" in confirmed_review_fields:
                        for sel_conf in db.scalars(
                            select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == s_conf.draft_id)
                        ).all():
                            ev_conf = dict(sel_conf.evidence_snapshot or {}) if isinstance(sel_conf.evidence_snapshot, dict) else {}
                            if ev_conf.get("plan_tier_uncertain"):
                                ev_conf["plan_tier_uncertain"] = False
                                ev_conf.pop("needs_review_reason", None)
                                sel_conf.evidence_snapshot = ev_conf
                                flag_modified(sel_conf, "evidence_snapshot")

    db.commit()

    # Re-rank after modification
    entries = list(db.scalars(select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure_id)).all())
    if tenure:
        if tenure.stage in ("Prospecting", "draft", None):
            tenure.stage = "Quotations"
        record_stage_timestamp(
            tenure,
            "Quotations",
            update_stage_updated_at=(tenure.stage == "Quotations"),
        )
    rank_comparison_entries(
        entries,
        explicit_winning_company_id=tenure.winning_company_id if tenure else None,
        explicit_winning_ref=tenure.winning_quotation_ref if tenure else None,
        auto_recommend_rank1=False,
    )
    from app.services.activity_change_log_service import (
        count_tenure_change_logs_batch,
        record_serious_changes,
    )
    from app.services.workspace_value_verifier import safe_run_verification, verify_comparison_entry_values

    llp_or_llop_changed = (
        before_patch_snap.get("llp") != getattr(entry, "llp", None)
        or before_patch_snap.get("llop") != getattr(entry, "llop", None)
    )
    patch_diffs = [
        (k, before_patch_snap.get(k), getattr(entry, k, None))
        for k in _PATCH_LOG_KEYS
        if not (k == "llp_llop" and llp_or_llop_changed)
    ]
    if tenure is not None:
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=user.id,
            target_type="quotation",
            changes=patch_diffs,
            session_id=entry.session_id,
            entry_id=entry.id,
            company_name=entry.company_name,
        )
    verification_res = (
        safe_run_verification(db, verify_comparison_entry_values, tenure=tenure, entry=entry)
        if tenure is not None
        else {"status": "clean", "issue_count": 0, "blocking_count": 0, "warning_count": 0, "finding_ids": [], "issues": []}
    )
    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Comparison entry updated",
        extra_scopes=("ledger",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
        changed_fields=list(dict.fromkeys(edited_fields)),
        entry_id=entry_id,
        action_kind="entry_update",
    )
    return {
        "status": "success",
        "entry_id": entry_id,
        "verification": verification_res,
        "is_hidden": entry.is_hidden,
        "manual_rank": entry.manual_rank,
        "rank": entry.rank,
        "version": entry.version or 1,
        "sum_insured": q2(entry.sum_insured),
        "motor_premium": q2(entry.motor_premium),
        "total_payable": q2(entry.total_payable),
        "rate_percentage": q_rate(entry.rate_percentage, 4),
        "agreed_value": entry.agreed_value,
        "valuation_type": entry.valuation_type,
        "waiver_betterment": entry.waiver_betterment,
        "betterment_rate": q2(entry.betterment_rate) if entry.betterment_rate is not None else None,
        "betterment_display": normalize_betterment_display(entry.betterment_display, entry.waiver_betterment, entry.betterment_rate),
        "towing_limit": entry.towing_limit,
        "towing_km": entry.towing_limit if "towing_limit" in get_entry_overrides(entry) else (entry.towing_km or entry.towing_limit),
        "special_perils": entry.special_perils,
        "llp": entry.llp,
        "llop": entry.llop,
        "llp_llop": entry.llp_llop,
        "extra_addons": sanitize_extra_addons_map(getattr(entry, "extra_addons", None) or {}),
        "selected_bundle": getattr(entry, "selected_bundle", None),
        "review_flags": get_entry_review_flags(entry),
        "redetect_conflicts": get_entry_redetect_conflicts(entry),
        "betterment_is_auto": not any(
            k in get_entry_overrides(entry) for k in ("waiver_betterment", "betterment_rate")
        ),
        "excess": q2(entry.excess),
        "windscreen_sum_insured": q2(entry.windscreen_sum_insured) if entry.windscreen_sum_insured else None,
        "notes": entry.notes,
        "is_manual": entry.is_manual,
        "manual_overrides": get_entry_overrides(entry),
        "change_log_count": count_tenure_change_logs_batch(db, [tenure_id]).get(tenure_id, 0),
    }


@router.post("/{tenure_id}/rerank")
def rerank_deal_entries(
    tenure_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Re-rank visible comparison entries using Underwriter Value & Logical Risk Analysis."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    from app.domain.motor.winner_ranking_rules import (
        build_comparative_facts,
        compute_comparative_fingerprint,
        evaluate_logical_value_rerank,
        format_comparative_explanation,
    )
    from app.services.marketing_comparison.policy_timeline import (
        build_tenure_policy_card,
        resolve_vehicle_tenure_chain,
    )
    from app.services.ranking_explanation_ai import polish_ranking_explanations_batch

    entries = list(db.scalars(select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure_id)).all())

    prev_policy_data: dict[str, Any] | None = None
    tenure = db.get(InsuranceTenure, tenure_id)
    if tenure is not None:
        prev_tenures_chain, _ = resolve_vehicle_tenure_chain(db, tenure)
        if prev_tenures_chain:
            tv = getattr(tenure, "tracked_vehicle", None)
            vtype = getattr(tv, "vehicle_type", None) if tv else None
            is_comp_private = (
                vtype in ("Car", "NonSaloonCar", "EVSaloonCar", "EVNonSaloonCar")
                if vtype
                else True
            )
            prev_policy_data = build_tenure_policy_card(
                db,
                prev_tenures_chain[0],
                role="previous",
                step_offset=-1,
                is_comp_private=is_comp_private,
            )

    ranked = evaluate_logical_value_rerank(entries, prev_policy=prev_policy_data)

    visible_ranked = [e for e in ranked if not getattr(e, "is_hidden", False)]
    if visible_ranked:
        facts_by_id: dict[str, dict[str, Any]] = {}
        fallback_by_id: dict[str, str] = {}
        fingerprints_by_id: dict[str, str] = {}
        for e in visible_ranked:
            facts = build_comparative_facts(
                e, visible_ranked, int(e.rank or 1), prev_policy=prev_policy_data
            )
            facts_by_id[e.id] = facts
            fallback_by_id[e.id] = e.notes or format_comparative_explanation(facts)
            fingerprints_by_id[e.id] = compute_comparative_fingerprint(facts)

        polished = polish_ranking_explanations_batch(
            facts_by_id=facts_by_id,
            fallback_by_id=fallback_by_id,
            fingerprints_by_id=fingerprints_by_id,
        )
        for e in visible_ranked:
            e.notes = polished.get(e.id, e.notes)

    from app.services.session_service import touch_tenure_sessions_activity
    touch_tenure_sessions_activity(db, tenure_id, user)
    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Comparison entries re-ranked",
        extra_scopes=("ledger",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
        changed_fields=["rank"],
        action_kind="rerank",
    )
    return {
        "status": "success",
        "ranked_count": len(ranked),
        "explanations": {e.id: e.notes for e in visible_ranked},
    }


class ResolveDuplicateRequest(BaseModel):
    action: str | None = Field(None, description="'replace', 'keep', or 'remove'")
    resolution: str | None = None
    original_session_id: str | None = None


@router.post("/{tenure_id}/duplicates/{session_id}/resolve")
def resolve_duplicate_session(
    tenure_id: str,
    session_id: str,
    payload: ResolveDuplicateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Resolve duplicate quote ingestion banner: replace existing, keep as new version, or remove."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    session = db.get(SessionModel, session_id)
    if not session or session.tenure_id != tenure_id:
        raise HTTPException(status_code=404, detail="Duplicate session not found")

    action = (payload.action or payload.resolution or "").lower()
    if action == "replace":
        session.duplicate_resolution = "replaced"
        session.is_tenure_active = True
        session.status = "active"
        orig_id = payload.original_session_id or session.duplicate_of_session_id
        if orig_id:
            orig_s = db.get(SessionModel, orig_id)
            if orig_s:
                orig_s.is_tenure_active = False
                orig_s.duplicate_resolution = "replaced_by_newer"
        # Re-sync and materialize all active comparison entries so replaced quote numbers/benefits update atomically
        db.commit()
        from app.services.marketing_comparison.materialize import materialize_comparison_entries

        materialize_comparison_entries(db, tenure_id)
        return {"status": "success", "session_id": session_id, "action": action}
    elif action == "keep":
        session.duplicate_resolution = "kept"
        session.is_tenure_active = True
        session.status = "active"
        db.commit()
        from app.services.marketing_comparison.materialize import materialize_comparison_entries

        materialize_comparison_entries(db, tenure_id)
        return {"status": "success", "session_id": session_id, "action": action}
    elif action == "remove":
        session.duplicate_resolution = "removed"
        session.is_tenure_active = False
        session.status = "trash"
    else:
        raise HTTPException(status_code=400, detail="Invalid action. Must be 'replace', 'keep', or 'remove'.")

    db.commit()
    return {"status": "success", "session_id": session_id, "action": action}


class ConvertDocumentTypeRequest(BaseModel):
    document_type: str = Field(..., description="'covernote' or 'quotation'")


@router.post("/{tenure_id}/sessions/{session_id}/convert-type")
def convert_session_document_type(
    tenure_id: str,
    session_id: str,
    payload: ConvertDocumentTypeRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Toggle a session between Cover Note (Issued Policy) and Quotation."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=404, detail="Tenure not found")
    session = db.get(SessionModel, session_id)
    if not session or session.tenure_id != tenure_id:
        raise HTTPException(status_code=404, detail="Session not found under this tenure")

    target_type = payload.document_type.lower().strip()
    if target_type not in ("covernote", "quotation"):
        raise HTTPException(status_code=400, detail="Invalid document_type. Must be 'covernote' or 'quotation'.")

    session.document_type = target_type
    if session.draft:
        from sqlalchemy.orm.attributes import flag_modified as _flag_modified

        opts = dict(session.draft.display_options or {})
        opts["document_type"] = target_type
        opts["document_type_manual_override"] = target_type
        session.draft.display_options = opts
        _flag_modified(session.draft, "display_options")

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
    else:
        unseal_tenure_covernote(
            db=db,
            tenure=tenure,
            session=session,
        )

    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Document type converted",
        extra_scopes=("ledger", "sessions"),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
    )
    return {"status": "success", "session_id": session_id, "document_type": target_type}


@router.delete("/{tenure_id}/covernote")
def unlink_tenure_covernote(
    tenure_id: str,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Delete/unseal the active Cover Note from the tenure and move its session/file cleanly to Trash."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=404, detail="Tenure not found")

    from app.services.insurance_tenure_service import unseal_tenure_covernote

    target_cn_sessions: list[SessionModel] = []
    seen_cn_sids: set[str] = set()
    if tenure.covernote_session_id:
        cn_main = db.get(SessionModel, tenure.covernote_session_id)
        if cn_main is not None:
            target_cn_sessions.append(cn_main)
            seen_cn_sids.add(cn_main.id)
    for extra_cn in db.scalars(
        select(SessionModel).where(
            SessionModel.tenure_id == tenure.id,
            SessionModel.document_type == "covernote",
            SessionModel.status != "trash",
        )
    ).all():
        if extra_cn.id not in seen_cn_sids:
            target_cn_sessions.append(extra_cn)
            seen_cn_sids.add(extra_cn.id)

    unseal_tenure_covernote(
        db=db,
        tenure=tenure,
        unlink_all=True,
    )

    retention_days = getattr(get_settings(), "trash_retention_days", 30)
    for cn_sess in target_cn_sessions:
        cn_sess.status = "trash"
        cn_sess.is_tenure_active = False
        cn_sess.tenure_id = None
        if cn_sess.uploaded_file_id:
            uploaded = db.get(UploadedFile, cn_sess.uploaded_file_id)
            if uploaded is not None and not uploaded.deleted_at:
                orig_st = uploaded.status
                uploaded.status = RecordStatus.DELETED.value
                uploaded.mark_deleted(retention_days)
                if uploaded.draft and not uploaded.draft.deleted_at:
                    uploaded.draft.status = RecordStatus.DELETED.value
                    uploaded.draft.mark_deleted(retention_days)
                db.add(
                    TrashRecord(
                        entity_type="uploaded_file",
                        entity_id=uploaded.id,
                        original_status=orig_st,
                        deleted_by=user.id,
                        purge_after=None,
                    )
                )

    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Cover note deleted",
        extra_scopes=("ledger", "sessions"),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
    )
    return {"status": "success", "tenure_id": tenure_id, "message": "Cover note deleted successfully"}


class LinkCovernoteRequest(BaseModel):
    session_id: str


@router.post("/{tenure_id}/covernote/link")
def link_tenure_covernote(
    tenure_id: str,
    payload: LinkCovernoteRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Link a previously unlinked or available Cover Note session to the tenure."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure:
        raise HTTPException(status_code=404, detail="Tenure not found")

    sess = db.get(SessionModel, payload.session_id)
    if not sess or sess.tenure_id != tenure_id:
        raise HTTPException(status_code=404, detail="Session not found or does not belong to this tenure")

    from app.services.insurance_tenure_service import seal_tenure_with_covernote

    seal_tenure_with_covernote(
        db=db,
        tenure=tenure,
        session=sess,
        user_id=user.id,
    )

    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Cover note linked",
        extra_scopes=("ledger",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
    )
    return {"status": "success", "tenure_id": tenure_id, "session_id": sess.id, "message": "Policy linked successfully"}


class CovernotePatchRequest(BaseModel):
    policy_number: str | None = None
    company_id: str | None = None
    company_name: str | None = None
    coverage_start_date: str | None = None
    coverage_end_date: str | None = None
    sum_insured: float | None = None
    motor_premium: float | None = None
    total_payable: float | None = None
    is_net_total_payable: bool | None = None
    road_tax: float | None = None
    runner_fee: float | None = None
    include_road_tax: bool | None = None
    include_runner_fee: bool | None = None
    vehicle_model: str | None = None
    manufacture_year: int | None = None
    agreed_value: bool | None = None
    valuation_type: str | None = None
    windscreen_sum_insured: float | None = None
    towing_limit: str | None = None
    special_perils: str | None = None
    llp: str | None = None
    llop: str | None = None
    llp_llop: str | None = None
    extra_addons: dict[str, str] | None = None
    selected_bundle: dict[str, Any] | None = None
    clear_selected_bundle: bool = False
    included_perils: list[str] | None = None
    excess: float | None = None
    ncd_percentage: float | None = Field(None, ge=0, le=100)
    waiver_betterment: bool | None = None
    betterment_rate: float | None = None
    betterment_mode: str | None = None


@router.patch("/{tenure_id}/covernote")
def patch_tenure_covernote(
    tenure_id: str,
    payload: CovernotePatchRequest,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Edit Cover Note policy number, insurer, dates, financials, perils, vehicle specs, and benefits inline or via modal."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)
    if payload.sum_insured is not None and payload.sum_insured < 0:
        raise HTTPException(status_code=422, detail="Sum insured cannot be negative.")
    if payload.motor_premium is not None and payload.motor_premium < 0:
        raise HTTPException(status_code=422, detail="Motor premium cannot be negative.")
    if payload.total_payable is not None and payload.total_payable < 0:
        raise HTTPException(status_code=422, detail="Total payable cannot be negative.")
    if payload.road_tax is not None and payload.road_tax < 0:
        raise HTTPException(status_code=422, detail="Road tax cannot be negative.")
    if payload.runner_fee is not None and payload.runner_fee < 0:
        raise HTTPException(status_code=422, detail="Runner fee cannot be negative.")
    if payload.betterment_rate is not None and (payload.betterment_rate < 0 or payload.betterment_rate > 100):
        raise HTTPException(status_code=422, detail="Betterment rate must be between 0 and 100%.")
    if payload.manufacture_year is not None and (payload.manufacture_year < 1900 or payload.manufacture_year > 2100):
        raise HTTPException(status_code=422, detail="Manufacture year must be a valid 4-digit year.")
    if payload.excess is not None and payload.excess < 0:
        raise HTTPException(status_code=422, detail="Excess cannot be negative.")
    if payload.windscreen_sum_insured is not None and payload.windscreen_sum_insured < 0:
        raise HTTPException(status_code=422, detail="Windscreen sum insured cannot be negative.")
    if payload.policy_number is not None and len(payload.policy_number.strip()) > 120:
        raise HTTPException(status_code=422, detail="Policy number must be 120 characters or fewer.")

    from app.services.activity_change_log_service import (
        count_tenure_change_logs_batch,
        record_serious_changes,
    )
    from app.services.marketing_comparison.covernote_sync import sync_and_update_covernote

    data = payload.model_dump(exclude_unset=True)
    tenure_cn = db.get(InsuranceTenure, tenure_id)
    cn_sess_id = tenure_cn.covernote_session_id if tenure_cn else None
    cn_comp_entry = (
        db.scalar(
            select(TenureComparisonEntry).where(
                TenureComparisonEntry.tenure_id == tenure_id,
                TenureComparisonEntry.company_id == tenure_cn.winning_company_id,
            )
        )
        if (tenure_cn and tenure_cn.winning_company_id)
        else None
    )
    before_cn_snap = (
        {
            "policy_number": tenure_cn.policy_number,
            "winning_company_id": tenure_cn.winning_company_id,
            "coverage_start_date": tenure_cn.coverage_start_date,
            "coverage_end_date": tenure_cn.coverage_end_date,
            "road_tax": tenure_cn.road_tax,
            "runner_fee": tenure_cn.runner_fee,
            "include_road_tax": tenure_cn.include_road_tax,
            "include_runner_fee": tenure_cn.include_runner_fee,
            "ncd_percentage": tenure_cn.ncd_percentage,
            "won_premium": tenure_cn.won_premium,
            "sum_insured": getattr(cn_comp_entry, "sum_insured", None) if cn_comp_entry else None,
            "motor_premium": getattr(cn_comp_entry, "motor_premium", None) if cn_comp_entry else None,
            "excess": getattr(cn_comp_entry, "excess", None) if cn_comp_entry else None,
            "towing_limit": getattr(cn_comp_entry, "towing_limit", None) if cn_comp_entry else None,
            "special_perils": getattr(cn_comp_entry, "special_perils", None) if cn_comp_entry else None,
            "llp": getattr(cn_comp_entry, "llp", None) if cn_comp_entry else None,
            "llop": getattr(cn_comp_entry, "llop", None) if cn_comp_entry else None,
            "windscreen_sum_insured": getattr(cn_comp_entry, "windscreen_sum_insured", None) if cn_comp_entry else None,
        }
        if tenure_cn is not None
        else {}
    )
    try:
        res = sync_and_update_covernote(
            db,
            tenure_id,
            data,
            user_id=user.id if getattr(user, "id", None) else None,
        )
        if tenure_cn is not None:
            db.refresh(tenure_cn)
            cn_entry_after = (
                db.scalar(
                    select(TenureComparisonEntry).where(
                        TenureComparisonEntry.tenure_id == tenure_id,
                        TenureComparisonEntry.company_id == tenure_cn.winning_company_id,
                    )
                )
                if tenure_cn.winning_company_id
                else cn_comp_entry
            )
            after_cn_snap = {
                "policy_number": tenure_cn.policy_number,
                "winning_company_id": tenure_cn.winning_company_id,
                "coverage_start_date": tenure_cn.coverage_start_date,
                "coverage_end_date": tenure_cn.coverage_end_date,
                "road_tax": tenure_cn.road_tax,
                "runner_fee": tenure_cn.runner_fee,
                "include_road_tax": tenure_cn.include_road_tax,
                "include_runner_fee": tenure_cn.include_runner_fee,
                "ncd_percentage": tenure_cn.ncd_percentage,
                "won_premium": tenure_cn.won_premium,
                "sum_insured": getattr(cn_entry_after, "sum_insured", None) if cn_entry_after else None,
                "motor_premium": getattr(cn_entry_after, "motor_premium", None) if cn_entry_after else None,
                "excess": getattr(cn_entry_after, "excess", None) if cn_entry_after else None,
                "towing_limit": getattr(cn_entry_after, "towing_limit", None) if cn_entry_after else None,
                "special_perils": getattr(cn_entry_after, "special_perils", None) if cn_entry_after else None,
                "llp": getattr(cn_entry_after, "llp", None) if cn_entry_after else None,
                "llop": getattr(cn_entry_after, "llop", None) if cn_entry_after else None,
                "windscreen_sum_insured": getattr(cn_entry_after, "windscreen_sum_insured", None) if cn_entry_after else None,
            }
            cn_comp_name = (
                tenure_cn.winning_company.name
                if getattr(tenure_cn, "winning_company", None)
                else (getattr(cn_entry_after, "company_name", None) or "Policy")
            )
            record_serious_changes(
                db,
                tenure=tenure_cn,
                actor_id=user.id,
                target_type="covernote",
                changes=[(k, before_cn_snap.get(k), after_cn_snap.get(k)) for k in before_cn_snap.keys()],
                session_id=tenure_cn.covernote_session_id or cn_sess_id,
                company_name=cn_comp_name,
            )
        db.commit()
        _refresh_change_log_meta_in_payload(db, res, tenure_id)
        publish_realtime_update(
            scope="comparison",
            resource_id=tenure_id,
            actor=user,
            summary="Cover note updated",
            extra_scopes=("ledger", "workspace", "sessions"),
            targets=build_tenure_sync_targets(db, tenure_id),
            origin_tab_id=x_client_tab_id,
        )
        return res
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() or "no active cover note" in msg.lower() else 422
        raise HTTPException(status_code=code, detail=msg)


class InsurerRemarkUpdateRequest(BaseModel):
    company_id: str | None = None
    entry_id: str | None = None
    remark: str | None = None


@router.patch("/{tenure_id}/insurer-remark")
def update_insurer_remark(
    tenure_id: str,
    payload: InsurerRemarkUpdateRequest,
    request: Request,
    x_client_tab_id: str | None = Header(default=None, alias="X-Client-Tab-Id"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Save or clear a top-of-column insurer remark (pending/suggested or uploaded quote)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    _require_comparison_edit_lock(tenure_id, user)

    tenure = db.get(InsuranceTenure, tenure_id)
    if not tenure or tenure.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenure not found.")

    from app.services.quote_task_service import save_insurer_remark

    res = save_insurer_remark(
        db,
        tenure,
        company_id=payload.company_id,
        entry_id=payload.entry_id,
        remark=payload.remark,
        user=user,
    )
    record_audit_event(
        db,
        user.id,
        "comparison.insurer_remark.updated",
        "insurance_tenure",
        tenure_id,
        {
            "company_id": res.get("company_id"),
            "entry_id": res.get("entry_id"),
            "has_remark": bool(res.get("remark")),
        },
        request=request,
    )
    db.commit()
    publish_realtime_update(
        scope="comparison",
        resource_id=tenure_id,
        actor=user,
        summary="Insurer remark updated",
        extra_scopes=("ledger",),
        targets=build_tenure_sync_targets(db, tenure_id),
        origin_tab_id=x_client_tab_id,
    )
    return res

