"""Typed request bodies for all application endpoints."""

from __future__ import annotations

from typing import Any, Literal, Self
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.benefits import BenefitValue


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=255)


class GoogleOAuthInitRequest(StrictRequest):
    redirect_to: str | None = Field(default="/hub", max_length=300)
    gps_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    gps_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    gps_accuracy_m: float | None = Field(default=None, ge=0.0, le=100000.0)
    gps_captured_at: str | None = Field(default=None, max_length=64)
    browser_timezone: str | None = Field(default=None, max_length=80)
    browser_screen: str | None = Field(default=None, max_length=40)


class OtpVerifyRequest(StrictRequest):
    code: str = Field(min_length=6, max_length=12)


class UserCreateRequest(StrictRequest):
    name: str | None = Field(default=None, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=255)
    role: str = "staff"
    google_email: str | None = Field(default=None, max_length=255)
    otp_email: str | None = Field(default=None, max_length=255)
    alert_email: str | None = Field(default=None, max_length=255)
    portal_roles: dict[str, Literal["none", "staff", "admin"]] | None = None


class UserUpdateRequest(StrictRequest):
    name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    role: str | None = None
    status: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=255)
    google_email: str | None = Field(default=None, max_length=255)
    otp_email: str | None = Field(default=None, max_length=255)
    alert_email: str | None = Field(default=None, max_length=255)
    reset_google_sub: bool = False
    portal_roles: dict[str, Literal["none", "staff", "admin"]] | None = None


class SecurityPolicyUpdateRequest(StrictRequest):
    auth_mode: Literal["transition", "google_otp_only"] | None = None
    require_live_geolocation: bool | None = None
    geolocation_max_age_seconds: int | None = Field(default=None, ge=30, le=900)
    otp_length: Literal[6, 8] | None = None
    otp_ttl_seconds: int | None = Field(default=None, ge=30, le=300)
    otp_max_attempts: int | None = Field(default=None, ge=1, le=10)
    session_idle_hours: int | None = Field(default=None, ge=1, le=72)
    session_max_hours: int | None = Field(default=None, ge=1, le=720)
    max_active_sessions_per_user: int | None = Field(default=None, ge=1, le=10)
    auto_revoke_on_ip_change: bool | None = None
    ip_drift_match_mode: Literal["exact", "subnet_24"] | None = None
    auto_revoke_on_device_change: bool | None = None
    auto_ban_unauthorized_google: bool | None = None
    auto_ban_unauthorized_ip: bool | None = None
    gps_ip_mismatch_alert_km: float | None = Field(default=None, ge=1.0, le=20000.0)
    geofence_enabled: bool | None = None
    geofence_label: str | None = Field(default=None, max_length=120)
    geofence_center_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    geofence_center_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    geofence_radius_km: float | None = Field(default=None, gt=0.0, le=20000.0)
    geofence_action: Literal["alert_only", "block"] | None = None
    bot_trap_enabled: bool | None = None
    bot_trap_auto_ban_enabled: bool | None = None
    bot_trap_ban_threshold: int | None = Field(default=None, ge=1, le=50)
    bot_trap_window_seconds: int | None = Field(default=None, ge=60, le=86400)
    threat_retention_days: int | None = Field(default=None, ge=7, le=365)
    gps_retention_days: int | None = Field(default=None, ge=7, le=365)
    trusted_ips_json: list[str] | None = None
    notify_user_on_login: bool | None = None
    alert_recipient_user_ids_json: list[str] | None = None


class CreateSecurityBanRequest(StrictRequest):
    ban_type: Literal["ip", "network_prefix", "google_email", "device_token_hash"]
    ban_value: str = Field(min_length=2, max_length=255)
    reason: str = Field(min_length=3, max_length=300)


class RevokeSecurityBanRequest(StrictRequest):
    lift_reason: str = Field(default="Unbanned by administrator", max_length=300)


class UnblockEmailRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=255)
    lift_reason: str = Field(default="Email and linked device/IP blocks lifted by administrator", max_length=300)


class UserPasswordChangeRequest(StrictRequest):
    current_password: str = Field(min_length=1, max_length=255)
    new_password: str = Field(min_length=8, max_length=255)


class UpdateSessionRequest(BaseModel):
    document_type: str | None = Field(default=None, description="'covernote' or 'quotation'")
    status: str | None = None
    detected_company: str | None = None


# --- Drafts ---

class DraftUpdateRequest(BaseModel):
    fields: dict[str, str | None] = Field(default_factory=dict)
    template_id: str | None = None
    layout_override: dict | None = None


class WorkspacePatchRequest(StrictRequest):
    base_revision: int = Field(ge=1)
    operations: list[dict] = Field(min_length=1, max_length=200)


class TemplateSelectionImpactRequest(StrictRequest):
    base_revision: int = Field(default=1, ge=1)
    template_revision_id: str = Field(min_length=1, max_length=80)


class VersionGenerationRequest(StrictRequest):
    draft_revision: int = Field(ge=1)


class DraftGenerateRequest(BaseModel):
    acknowledge_check_needed: bool = False


class GenerateSelectedRequest(BaseModel):
    draft_ids: list[str] = Field(default_factory=list)
    acknowledge_check_needed: bool = False


# --- Bulk delete ---

class BulkUploadedFileDeleteRequest(BaseModel):
    uploaded_file_ids: list[str] = Field(default_factory=list)


class BulkClientRecordDeleteRequest(BaseModel):
    record_ids: list[str] = Field(default_factory=list)


class RecordBulkActionRequest(StrictRequest):
    action: str = Field(pattern=r"^(archive|unarchive|trash)$")
    record_ids: list[str] = Field(default_factory=list, max_length=5_000)
    all_matching: bool = False
    filters: dict = Field(default_factory=dict)


class RecordSavedViewRequest(StrictRequest):
    id: str | None = None
    base_revision: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=1, max_length=120)
    filters: dict = Field(default_factory=dict)
    is_shared: bool = True


class VariantMoveRequest(BaseModel):
    special_id: str = Field(min_length=1)


class TrashDeleteForeverRequest(BaseModel):
    entity_type: str = Field(min_length=1)
    entity_id: str = Field(min_length=1)

class BulkDeleteRequest(BaseModel):
    item_ids: list[str]


class BulkQuotationStatusRequest(StrictRequest):
    session_ids: list[str] = Field(min_length=1, max_length=500)
    status: str = Field(pattern=r"^(pending|hit|miss|superseded)$")
    miss_reason: str | None = None
    won_premium: float | None = None
    notes: str | None = None
    coverage_start_date: str | None = None
    coverage_end_date: str | None = None


class BulkDownloadZipRequest(StrictRequest):
    session_ids: list[str] = Field(min_length=1, max_length=500)


# --- Client Records ---

class ClientRecordUpdateRequest(BaseModel):
    insurer_no: str | None = None
    notes: str | None = None


# --- Admin: Companies ---

class CompanySaveRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    category: str = "Motor"
    source_template_category: str = "Other / Unknown"
    detection_phrases: list[str] = Field(default_factory=list)
    logo_path: str | None = None
    status: str | None = None


# --- Admin: Our Specials ---

class OurSpecialSaveRequest(BaseModel):
    id: str | None = None
    label: str = Field(min_length=1, max_length=255)
    category: str = "FOC"
    status: str | None = None


class OurSpecialVariantSaveRequest(BaseModel):
    id: str | None = None
    special_id: str
    label: str = Field(min_length=1, max_length=255)
    secondary_label: str | None = None
    value_text: str | None = None
    icon_asset_id: str | None = None
    shape: str | None = None
    bg_color: str | None = None
    text_color: str | None = None
    border_width: str | None = None
    border_color: str | None = None
    shadow: str | None = None
    status: str | None = None


# --- Admin: Templates ---

class TemplateSaveRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    insurance_type: str = "Motor"
    insurance_company_id: str | None = None
    group_id: str | None = None
    html_template: str | None = None
    css_template: str | None = None
    static_notes: str | None = None
    editable_fields: list[str] | None = None
    fixed_fields: dict | None = None
    status: str | None = None


class TemplateUpdateRequest(BaseModel):
    base_revision: int | None = Field(default=None, ge=1)
    name: str | None = None
    insurance_type: str | None = None
    insurance_company_id: str | None = None
    group_id: str | None = None
    static_notes: str | None = None
    editable_fields: list[str] | None = None
    fixed_fields: dict | None = None
    status: str | None = None


# --- Business Setup v7 ---

class BusinessCompanySaveRequest(StrictRequest):
    id: str | None = None
    base_revision: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=160)
    legal_entity_id: str | None = None
    logo_asset_id: str | None = None
    status: str = "active"


class BusinessProductSaveRequest(StrictRequest):
    id: str | None = None
    base_revision: int | None = Field(default=None, ge=1)
    company_id: str | None = None
    product_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    channel: str | None = Field(default=None, max_length=120)
    status: str = "active"


class BusinessTierSaveRequest(StrictRequest):
    id: str | None = None
    base_revision: int | None = Field(default=None, ge=1)
    product_id: str | None = None
    tier_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"


class CompanyAliasSaveRequest(StrictRequest):
    id: str | None = None
    company_id: str | None = None
    alias: str = Field(min_length=1, max_length=255)
    alias_kind: str = Field(default="detection", max_length=40)
    status: str = "active"


class BenefitConceptSaveRequest(StrictRequest):
    id: str | None = None
    base_revision: int | None = Field(default=None, ge=1)
    concept_key: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=255)
    category: str | None = Field(default=None, pattern=r"^(default|addon)$")
    coverage_format: str | None = Field(default=None, pattern=r"^(RM|KM|text)$")
    variants: list[str] = Field(default_factory=list, max_length=50)
    value_schema: dict = Field(default_factory=dict)
    display_template: str = Field(default="{label}", min_length=1, max_length=500)
    required_variables: list[str] = Field(default_factory=list, max_length=40)
    optional_variables: list[str] = Field(default_factory=list, max_length=40)
    validation_rules: dict = Field(default_factory=dict)
    description: str | None = Field(default=None, max_length=2_000)
    demo_value: dict | None = None
    match_dataset: list[str] = Field(default_factory=list, max_length=500)
    value_pattern_dataset: list[str] = Field(default_factory=list, max_length=500)
    description_variants: list[dict] = Field(default_factory=list, max_length=2)
    display_overrides: dict = Field(default_factory=dict)
    sort_order: int = Field(default=0, ge=0)
    default_asset_id: str | None = None
    status: str = "active"


class SegmentSaveRequest(StrictRequest):
    id: str | None = None
    segment_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"


class VehicleCategorySaveRequest(StrictRequest):
    id: str | None = None
    category_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"


class VehicleSubcategorySaveRequest(StrictRequest):
    id: str | None = None
    category_id: str
    subcategory_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"


class CoverageTypeSaveRequest(StrictRequest):
    id: str | None = None
    coverage_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    sort_order: int = Field(default=0, ge=0)
    extra_premium_amount: float = Field(default=0.0, ge=0.0)
    status: str = "active"


class BenefitAliasSaveRequest(StrictRequest):
    id: str | None = None
    benefit_id: str
    phrase: str = Field(min_length=1, max_length=255)
    scope: str = Field(default="global", max_length=40)
    company_id: str | None = None
    product_id: str | None = None
    package_id: str | None = None
    status: str = "active"


class BenefitCatalogSaveRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    company_id: str
    product_id: str | None = None
    tier_id: str | None = None
    segment_id: str | None = None
    vehicle_category_id: str | None = None
    vehicle_subcategory_id: str | None = None
    coverage_type_id: str | None = None
    engine_type: str = Field(default="ice", pattern=r"^(ice|ev)$")
    name: str = Field(min_length=1, max_length=255)


class CatalogContextRequest(StrictRequest):
    base_revision: int = Field(ge=1)
    segment_id: str | None = None
    vehicle_category_id: str | None = None
    vehicle_subcategory_id: str | None = None
    coverage_type_id: str | None = None
    engine_type: str | None = Field(default=None, pattern=r"^(ice|ev)$")


class BenefitProfileCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


class BenefitProfileCloneRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


class BenefitProfileUpdateRequest(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


CompanyBenefitProfileCreateRequest = BenefitProfileCreateRequest
CompanyBenefitProfileCloneRequest = BenefitProfileCloneRequest
CompanyBenefitProfileUpdateRequest = BenefitProfileUpdateRequest


class CompanyBenefitConfigItem(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    concept_id: str
    is_enabled: bool = True
    baseline_description: str | None = Field(default=None, max_length=1000)
    baseline_cost: str | None = Field(default=None, max_length=255)


class CompanyBenefitConfigsUpdateRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    items: list[CompanyBenefitConfigItem] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def support_configs_alias(cls, data: Any) -> Any:
        if isinstance(data, dict) and "configs" in data:
            data = dict(data)
            configs_val = data.pop("configs")
            if "items" not in data:
                data["items"] = configs_val
        return data


class CompanyBenefitConditionSaveRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    trigger_concept_id: str
    trigger_plan_filter: str | None = Field(default=None, max_length=255)
    target_concept_id: str
    action_type: str = Field(default="replace_description", max_length=50)
    replacement_description: str | None = Field(default=None, max_length=1000)
    replacement_title: str | None = Field(default=None, max_length=255)
    replacement_value: str | None = Field(default=None, max_length=120)
    is_active: bool = True


class CompanyBenefitBundleEffectRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    target_concept_id: str
    effect_type: str = Field(default="upgrade_to_box2", pattern=r"^(upgrade_to_box2|add_to_box2|hide_from_box1)$")
    display_title: str | None = Field(default=None, max_length=255)
    display_value: str | None = Field(default=None, max_length=120)
    display_description: str | None = Field(default=None, max_length=1000)
    icon_hint: str | None = Field(default=None, max_length=80)
    comparison_value: str | None = Field(default=None, max_length=120)
    show_unchecked_in_box2: bool = False
    sort_order: int = Field(default=0, ge=0)


class CompanyBenefitBundleTierRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    tier_key: str | None = Field(default=None, max_length=80)
    label: str = Field(min_length=1, max_length=120)
    display_title: str | None = Field(default=None, max_length=255)
    display_description: str | None = Field(default=None, max_length=2000)
    match_tokens: list[str] = Field(default_factory=list, max_length=60)
    is_default_fallback: bool = False
    sort_order: int = Field(default=0, ge=0)
    effects: list[CompanyBenefitBundleEffectRequest] = Field(default_factory=list, max_length=50)


class CompanyBenefitBundleSaveRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    bundle_key: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=1, max_length=255)
    primary_concept_id: str
    trigger_concept_ids: list[str] = Field(default_factory=list, max_length=30)
    match_aliases: list[str] = Field(default_factory=list, max_length=60)
    catalog_scope: str | None = Field(default=None, max_length=160)
    force_box2: bool = True
    has_plan_tiers: bool = False
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0)
    tiers: list[CompanyBenefitBundleTierRequest] = Field(min_length=1, max_length=25)


class CatalogOfferingSaveRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    base_revision: int | None = Field(default=None, ge=1)
    offering_key: str | None = Field(default=None, max_length=160)
    concept_id: str | None = None
    offering_kind: str | None = None
    applies_to_type: str | None = Field(default=None, pattern=r"^(product|package|bundle)$")
    applies_to_id: str | None = None
    role: str | None = Field(default=None, pattern=r"^(included|addon_option|bundle_component)$")
    label_override: str | None = Field(default=None, max_length=255)
    description_override: str | None = Field(default=None, max_length=1000)
    typed_value: BenefitValue | None = None
    display_value: str | None = Field(default=None, max_length=500)
    optional_price: dict | None = None
    source_document_id: str | None = None
    source_citation: dict = Field(default_factory=dict)
    source_aliases: list[str] = Field(default_factory=list, max_length=100)
    presentation_facet_ids: list[str] = Field(default_factory=list, max_length=100)
    clear_value: bool = False
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"

    @model_validator(mode="after")
    def validate_base_revision_if_new(self) -> Self:
        if self.id is None and self.base_revision is None:
            raise ValueError("base_revision is required when creating a catalog offering.")
        return self


class CompanyBettermentRuleUpdateRequest(StrictRequest):
    auto_waive_without_peril: bool = False
    allow_addon_purchase: bool = True
    free_exemption_years: int = Field(default=5, ge=0, le=20)
    max_waiver_years: int = Field(default=10, ge=0, le=20)
    default_display: str | None = Field(default=None, max_length=120)
    free_display: str | None = Field(default=None, max_length=120)


class PackageSaveRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    base_revision: int = Field(ge=1)
    package_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    package_kind: str = Field(default="comprehensive", pattern=r"^(comprehensive|addon_bundle|tpft|tpo)$")
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"


class PackageCloneRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    base_revision: int = Field(ge=1)
    package_key: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    package_kind: str | None = Field(default=None, pattern=r"^(comprehensive|addon_bundle|tpft|tpo)$")
    sort_order: int = Field(default=0, ge=0)


class PackagePlanSaveRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    base_revision: int = Field(ge=1)
    plan_key: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=1, max_length=255)
    sort_order: int = Field(default=0, ge=0)
    status: str = "active"


class PackagePlanItemEntry(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    offering_id: str
    typed_value_override: BenefitValue | None = None
    sort_order: int = Field(default=0, ge=0)


class PackagePlanItemsRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    base_revision: int = Field(ge=1)
    items: list[PackagePlanItemEntry] = Field(default_factory=list, max_length=100)


class TemplatePublishRequest(StrictRequest):
    base_revision: int | None = Field(default=None, ge=1)


class TemplateGroupSaveRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    company_id: str | None = None


# --- Admin: Field Aliases ---

class FieldAliasSaveRequest(BaseModel):
    id: str | None = None
    field_name: str = Field(min_length=1, max_length=120)
    aliases: list[str] = Field(default_factory=list)
    status: str | None = None


# --- Admin: Vehicle Brands/Models ---

class VehicleBrandSaveRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    aliases: list[str] = Field(default_factory=list)
    status: str | None = None


class VehicleModelSaveRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    brand_id: str | None = None
    aliases: list[str] = Field(default_factory=list)
    status: str | None = None


# --- Business: dictionary learning ---

class DictionaryLearnRequest(BaseModel):
    field: str = Field(min_length=1, max_length=40)
    value: str = Field(min_length=1, max_length=160)


# --- Business: catalog publication ---

class CatalogPublishRequest(BaseModel):
    base_revision: int = Field(ge=1)


# --- Admin: Extraction Settings ---

class ExtractionSettingsRequest(BaseModel):
    native_pymupdf: bool = True
    native_pdfplumber: bool = True
    enhanced_paddleocr: bool = True
    enhanced_tesseract: bool = True
    layout_ppstructure: bool = True
    visual_opencv: bool = True


# --- Admin: Road Tax Rules ---

class RoadTaxRuleSaveRequest(BaseModel):
    id: str | None = None
    vehicle_type: str = "Car"
    owner_type: str = "Individual"
    jurisdiction: str = "West Malaysia"
    min_cc: int = 0
    max_cc: int | None = None
    base_rate: float = 0
    formula: str | None = None
    source: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    status: str = "active"


# --- AI Grounding Chat ---

class GroundingChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


# --- Matrix & Road Tax Calculation Requests ---

class RoadTaxCalculateRequest(BaseModel):
    cc: int = Field(gt=0, le=20000)
    vehicle_type: str = "Car"
    owner_type: str = "Individual"
    jurisdiction: str = "West Malaysia"


class CompanyMatrixDiffRequest(BaseModel):
    scenarios: list[dict] = Field(default_factory=list)


class SessionRescanRequest(StrictRequest):
    model_config = ConfigDict(extra="ignore")
    mode: Literal["in_place", "new_session"] = "in_place"
    engine: Literal["auto", "native", "ai", "deep"] = "auto"


# --- Business: Benefit Card Presets ---

class BenefitCardPresetSaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str | None = None
    short_name: str | None = None
    description: str | None = None
    config: dict[str, Any] | None = None


class BenefitCardPresetCreateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str | None = None
    name: str = Field(min_length=1, max_length=255)
    short_name: str | None = None
    shortName: str | None = None
    description: str = ""
    config: dict[str, Any] | None = None


# --- Business: Asset Management & Folders ---

class BusinessAssetUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    label: str | None = None
    category: str | None = None
    kind: str | None = None


class BusinessAssetBulkDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    asset_ids: list[str] = Field(min_length=1)


class BusinessAssetBulkMoveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    asset_ids: list[str] = Field(min_length=1)
    target_category: str = Field(min_length=1, max_length=120)


class BusinessAssetFolderRenameRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    old_name: str = Field(min_length=1, max_length=120)
    new_name: str = Field(min_length=1, max_length=120)


class BusinessAssetFolderDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    category: str = Field(min_length=1, max_length=120)
    action: Literal["move_to_general", "delete_all"] = "move_to_general"


# --- Business: AI Catalog Operations ---

class CatalogOperationsPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    query: str = Field(min_length=1)
    profile_id: str | None = None


class CatalogOperationsApplyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mutations: list[dict[str, Any]] = Field(default_factory=list)
    operations: list[dict[str, Any]] | None = None
    target_profile_action: Literal["clone_new", "use_current", "in_place"] = "in_place"
    new_profile_name: str | None = None
    new_version_name: str | None = None
    create_new_profile_version: bool = False
    activate_profile: bool = True
    profile_id: str | None = None


# --- Conversational Copilot & Session Hygiene ---

class CopilotChatMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: Literal["user", "assistant", "model"]
    content: str


class CopilotChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: str = Field(min_length=1)
    company_id: str | None = None
    history: list[CopilotChatMessage] = Field(default_factory=list)
    scope: Literal["all", "catalogs", "sessions"] = "all"


class CopilotChatResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reply: str
    actions: list[dict[str, Any]] = Field(default_factory=list)
    facts_summary: dict[str, Any] = Field(default_factory=dict)


class SessionCleanupRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    session_ids: list[str] = Field(min_length=1)


class ProfileCleanupRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    profile_ids: list[str] = Field(min_length=1)


class CopilotThreadCreateRequest(StrictRequest):
    title: str | None = Field(default=None, max_length=255)
    anchor_type: Literal["tenure", "session", "vehicle", "client"] | None = None
    anchor_id: str | None = Field(default=None, max_length=120)
    anchor_label: str | None = Field(default=None, max_length=255)


class CopilotThreadUpdateRequest(StrictRequest):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_pinned: bool | None = None


class CopilotStreamRequest(StrictRequest):
    message: str = Field(min_length=1, max_length=400000)
    enable_web_research: bool = False
    page_context: dict[str, Any] | None = None


class CopilotFeedbackRequest(StrictRequest):
    feedback: Literal["up", "down"] | None = None


class CopilotMemoryCreateRequest(StrictRequest):
    title: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=20000)
    category: str = Field(default="general", max_length=60)
    scope: Literal["user", "global"] = "user"
    tags: list[str] = Field(default_factory=list)


class CopilotMemoryUpdateRequest(StrictRequest):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    category: str | None = Field(default=None, max_length=60)
    scope: Literal["user", "global"] | None = None
    tags: list[str] | None = None
    is_active: bool | None = None


class CopilotSkillCreateRequest(StrictRequest):
    slug: str | None = Field(default=None, max_length=100)
    name: str = Field(min_length=1, max_length=180)
    description: str = Field(default="", max_length=1000)
    instructions_markdown: str = Field(min_length=1, max_length=40000)
    trigger_hints: list[str] = Field(default_factory=list)
    scope: Literal["user", "global"] = "user"


class CopilotSkillUpdateRequest(StrictRequest):
    slug: str | None = Field(default=None, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=180)
    description: str | None = Field(default=None, max_length=1000)
    instructions_markdown: str | None = Field(default=None, min_length=1, max_length=40000)
    trigger_hints: list[str] | None = None
    scope: Literal["user", "global"] | None = None
    is_active: bool | None = None


class CopilotPlanExecuteRequest(StrictRequest):
    approved_item_ids: list[str] = Field(default_factory=list)
    reject: bool = False


class GeminiWorkloadScopeRequest(StrictRequest):
    workload_scope: Literal["all", "extraction_only", "copilot_only", "non_motor_only"]


class CopilotPolicyUpdateRequest(StrictRequest):
    enabled: bool | None = None
    shared_copilot_rpd_pct: int | None = Field(default=None, ge=5, le=80)
    shared_interactive_reserve_pct: int | None = Field(default=None, ge=0, le=40)
    staff_daily_turns: int | None = Field(default=None, ge=5, le=2000)
    staff_daily_tokens: int | None = Field(default=None, ge=10000, le=25000000)
    admin_daily_turns: int | None = Field(default=None, ge=10, le=5000)
    admin_daily_tokens: int | None = Field(default=None, ge=10000, le=100000000)
    max_tool_hops: int | None = Field(default=None, ge=1, le=30)
    max_input_tokens_per_turn: int | None = Field(default=None, ge=2000, le=220000)
    max_tokens_per_turn: int | None = Field(default=None, ge=10000, le=10000000)
    staff_max_tokens_per_turn: int | None = Field(default=None, ge=5000, le=5000000)
    warn_turn_tokens: int | None = Field(default=None, ge=2000, le=2000000)
    copilot_allow_shared_spillover: bool | None = None


class WorkflowPolicyUpdateRequest(StrictRequest):
    require_subagent_before_workspace: bool


# --- Quotation Insights & Hit and Miss Tracking ---

class QuotationActivityCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action_type: str = Field(min_length=1, max_length=50)
    sent_to_client: bool = False
    summary: str | None = None
    version_number: int = 1
    addons_snapshot: list[dict[str, Any]] | None = None
    status: str | None = None
    won_premium: float | None = None
    miss_reason: str | None = None
    notes: str | None = None


class QuotationStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str = Field(pattern=r"^(pending|hit|miss|superseded)$")
    miss_reason: str | None = None
    won_premium: float | None = None
    notes: str | None = None
    coverage_start_date: str | None = None
    coverage_end_date: str | None = None


class BackfillConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    session_ids: list[str] = Field(default_factory=list)
    manual_overrides: dict[str, dict[str, Any]] | None = None


class VehicleOwnershipResolutionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    resolution_type: str = Field(pattern=r"^(car_sold_new_owner|old_quote_mistake|pending_verification)$")
    notes: str | None = None


class TemplateLivePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    template_config: dict[str, Any] = Field(default_factory=dict)
    template_id: str | None = None
    session_id: str | None = None
    load_profile: Literal["minimum", "medium", "high"] = "medium"
    include_purchased_perils: bool = True
    benefit_preset_config: dict[str, Any] | None = None
    render_mode: Literal["quotation", "schedule", "combined"] = "quotation"


class BenefitDescriptionPolishRequest(StrictRequest):
    label: str = Field(min_length=1, max_length=200)
    coverage_limit: str = Field(default="", max_length=120)
    draft_description: str = Field(default="", max_length=500)
    placement: Literal["foc", "addon"] = "addon"
    insurer_name: str | None = Field(default=None, max_length=120)
    vehicle_type: str | None = Field(default=None, max_length=60)


class BenefitDescriptionPolishResponse(BaseModel):
    description: str
    source: Literal["gemini", "fallback"]




