"""SQLAlchemy tables for the full app foundation."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID as _UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, Numeric, SmallInteger, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates


@compiles(UUID, "sqlite")
def _compile_uuid_sqlite(type_, compiler, **kw) -> str:
    """Compile UUID columns to CHAR(32) on SQLite so hex scientific notation is never stored as float."""
    return "CHAR(32)"

from app.models.enums import AccountStatus, InsuranceType, RecordStatus, Role, StorageStatus


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def mark_deleted(self, retention_days: int) -> None:
        # RL-DISABLED timed trash expiry — disabled 2026-08-14; v7 trash is
        # retained until a user performs an explicit reference-aware purge.
        self.deleted_at = utcnow()
        self.purge_after = None

    def restore(self) -> None:
        self.deleted_at = None
        self.purge_after = None


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    google_email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    google_sub: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    otp_email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    alert_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    google_linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    auth_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(50), nullable=False, default=Role.STAFF.value, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value, index=True)

    batches: Mapped[list["Batch"]] = relationship(back_populates="owner")
    auth_sessions: Mapped[list["AuthSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", foreign_keys="AuthSession.user_id"
    )
    portal_role_entries: Mapped[list["UserPortalRole"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="UserPortalRole.user_id",
        lazy="selectin",
    )


class UserPortalRole(Base, TimestampMixin):
    __tablename__ = "user_portal_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "portal_key", name="uq_user_portal_roles_user_portal"),
        CheckConstraint("portal_key IN ('motor', 'non_motor')", name="chk_user_portal_roles_key"),
        CheckConstraint("portal_role IN ('none', 'staff', 'admin')", name="chk_user_portal_roles_role"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    portal_key: Mapped[str] = mapped_column(String(32), nullable=False)
    portal_role: Mapped[str] = mapped_column(String(32), nullable=False, default="staff")
    granted_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    user: Mapped[User] = relationship(back_populates="portal_role_entries", foreign_keys=[user_id])


class AuthSession(Base, TimestampMixin):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    revoked_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    network_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    geo_city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geo_region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geo_country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    geo_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    geo_isp: Mapped[str | None] = mapped_column(String(180), nullable=True)
    geo_asn: Mapped[str | None] = mapped_column(String(80), nullable=True)
    device_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    device_os: Mapped[str | None] = mapped_column(String(80), nullable=True)
    device_browser: Mapped[str | None] = mapped_column(String(80), nullable=True)
    device_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    transport_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_drift_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    auth_method: Mapped[str] = mapped_column(String(32), nullable=False, default="password", server_default=text("'password'"))
    browser_geo_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    browser_geo_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    browser_geo_accuracy_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    gps_address: Mapped[str | None] = mapped_column(String(320), nullable=True)
    gps_ip_distance_km: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    login_telemetry_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    otp_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)

    user: Mapped[User] = relationship(back_populates="auth_sessions", foreign_keys=[user_id])


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"

    scope: Mapped[str] = mapped_column(String(80), primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class InsuranceCategory(Base, TimestampMixin):
    __tablename__ = "insurance_categories"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)


class InsuranceCompany(Base, TimestampMixin):
    __tablename__ = "insurance_companies"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    legal_entity_id: Mapped[str | None] = mapped_column(ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    slug: Mapped[str | None] = mapped_column(String(160), nullable=True, unique=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False, default=InsuranceType.MOTOR.value, index=True)
    source_template_category: Mapped[str] = mapped_column(String(120), nullable=False, default="Other / Unknown")
    logo_path: Mapped[str | None] = mapped_column(String(600), nullable=True)
    logo_asset_id: Mapped[str | None] = mapped_column(ForeignKey("business_assets.id", ondelete="SET NULL"), nullable=True, index=True)
    detection_phrases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    policy_rules: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value, index=True)


class OutputTemplateConfig(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "output_template_configs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    insurance_type: Mapped[str] = mapped_column(String(100), nullable=False, default=InsuranceType.MOTOR.value, index=True)
    insurance_company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id"), nullable=True)
    group_id: Mapped[str | None] = mapped_column(ForeignKey("template_groups.id", ondelete="SET NULL"), nullable=True)
    html_template: Mapped[str] = mapped_column(Text, nullable=False, default="")
    css_template: Mapped[str] = mapped_column(Text, nullable=False, default="")
    static_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    editable_fields: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    fixed_fields: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)


class TemplateGroup(Base, TimestampMixin):
    __tablename__ = "template_groups"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id", ondelete="SET NULL"), nullable=True)


class OurSpecial(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "our_specials"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(10), nullable=False, default="FOC")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)

    variants: Mapped[list["OurSpecialVariant"]] = relationship(back_populates="special", cascade="all, delete-orphan")


class OurSpecialVariant(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "our_special_variants"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    special_id: Mapped[str] = mapped_column(ForeignKey("our_specials.id", ondelete="CASCADE"), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    secondary_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    value_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    icon_asset_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    shape: Mapped[str | None] = mapped_column(String(50), nullable=True)
    bg_color: Mapped[str | None] = mapped_column(String(50), nullable=True)
    text_color: Mapped[str | None] = mapped_column(String(50), nullable=True)
    border_width: Mapped[str | None] = mapped_column(String(20), nullable=True)
    border_color: Mapped[str | None] = mapped_column(String(50), nullable=True)
    shadow: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)

    special: Mapped[OurSpecial] = relationship(back_populates="variants")


class FieldAlias(Base, TimestampMixin):
    __tablename__ = "field_aliases"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    field_name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)


class VehicleBrand(Base, TimestampMixin):
    __tablename__ = "vehicle_brands"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)


class VehicleModel(Base, TimestampMixin):
    __tablename__ = "vehicle_models"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    brand_id: Mapped[str | None] = mapped_column(ForeignKey("vehicle_brands.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    grounding_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)


class Batch(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=RecordStatus.UPLOADED.value, index=True)
    enhanced_reading_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))

    owner: Mapped[User] = relationship(back_populates="batches")
    files: Mapped[list["UploadedFile"]] = relationship(back_populates="batch", cascade="all, delete-orphan")


class CustomerAccount(Base, TimestampMixin):
    __tablename__ = "customer_accounts"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False, default="individual")
    id_type: Mapped[str] = mapped_column(String(30), nullable=False, default="nric")
    id_number: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    new_brn: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    old_brn: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name_aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    alternate_contacts: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    passport_history: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    is_fleet: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    subagent_id: Mapped[str | None] = mapped_column(ForeignKey("subagents.id", ondelete="SET NULL"), nullable=True, index=True)
    subagent_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="unassigned", server_default=text("'unassigned'"), index=True)

    vehicles: Mapped[list["TrackedVehicle"]] = relationship(back_populates="customer")
    tenures: Mapped[list["InsuranceTenure"]] = relationship(back_populates="customer")
    ownerships: Mapped[list["VehicleOwnership"]] = relationship(back_populates="customer")
    sessions: Mapped[list["Session"]] = relationship(back_populates="customer")
    subagent: Mapped["Subagent | None"] = relationship(back_populates="customers", foreign_keys=[subagent_id])


class Session(Base, TimestampMixin):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    uploaded_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), nullable=False, unique=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey("quotation_drafts.id"), nullable=False, unique=True)
    insurance_type: Mapped[str] = mapped_column(String(100), nullable=False, default=InsuranceType.MOTOR.value)
    detected_company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value)
    quotation_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_edited_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    last_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quotation_status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending", index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    miss_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tracked_vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("tracked_vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    deal_cycle_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    coverage_start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coverage_end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"), index=True)
    tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="SET NULL"), nullable=True, index=True)
    tenure_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    is_tenure_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customer_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    duplicate_of_session_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    duplicate_resolution: Mapped[str | None] = mapped_column(String(50), nullable=True, default="pending", server_default=text("'pending'"))
    batch_session_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    document_type: Mapped[str] = mapped_column(String(50), nullable=False, default="quotation", server_default=text("'quotation'"), index=True)
    policy_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    upload_run_id: Mapped[str | None] = mapped_column(ForeignKey("upload_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    owner: Mapped[User] = relationship(foreign_keys=[owner_id])
    last_edited_by: Mapped[User | None] = relationship(foreign_keys=[last_edited_by_id])
    checked_by: Mapped[User | None] = relationship(foreign_keys=[checked_by_id])
    uploaded_file: Mapped[UploadedFile] = relationship()
    draft: Mapped[QuotationDraft] = relationship()
    tracked_vehicle: Mapped["TrackedVehicle | None"] = relationship(back_populates="sessions")
    tenure: Mapped["InsuranceTenure | None"] = relationship(back_populates="sessions", foreign_keys=[tenure_id])
    customer: Mapped["CustomerAccount | None"] = relationship(back_populates="sessions")
    activities: Mapped[list["QuotationActivity"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    duplicate_of: Mapped["Session | None"] = relationship(remote_side="Session.id", foreign_keys=[duplicate_of_session_id])


class Subagent(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "subagents"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    whatsapp_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    agency_group: Mapped[str | None] = mapped_column(String(100), nullable=True)
    commission_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0.00, server_default=text("0.00"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    customers: Mapped[list["CustomerAccount"]] = relationship(back_populates="subagent", foreign_keys="[CustomerAccount.subagent_id]")
    vehicles: Mapped[list["TrackedVehicle"]] = relationship(back_populates="subagent", foreign_keys="[TrackedVehicle.subagent_id]")
    tenures: Mapped[list["InsuranceTenure"]] = relationship(back_populates="subagent", foreign_keys="[InsuranceTenure.subagent_id]")


class PersonInCharge(Base, TimestampMixin):
    __tablename__ = "person_in_charge"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(50), nullable=False, default="subagent", index=True)  # subagent, client_self, company_personnel, external_contact
    agency_group: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)  # e.g. BNI, BNI_DJ
    commission_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0.00, server_default=text("0.00"))
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    whatsapp_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_owner: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    tenures: Mapped[list["InsuranceTenure"]] = relationship(back_populates="pic")


class InsuranceTenure(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "insurance_tenures"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tracked_vehicle_id: Mapped[str] = mapped_column(ForeignKey("tracked_vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    ownership_id: Mapped[str | None] = mapped_column(ForeignKey("vehicle_ownerships.id", ondelete="SET NULL"), nullable=True)
    vehicle_no: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    coverage_start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    coverage_end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expiry_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="draft", index=True)
    winning_company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id", ondelete="SET NULL"), nullable=True)
    winning_quotation_ref: Mapped[str | None] = mapped_column(String(50), nullable=True)
    won_premium: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    miss_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    road_tax: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0.00, server_default=text("0.00"))
    runner_fee: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=20.00, server_default=text("20.00"))
    include_road_tax: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    include_runner_fee: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    windscreen_target: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    quotation_discount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0.00, server_default=text("0.00"))
    motor_discount_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0.00, server_default=text("0.00"))
    ncd_percentage: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    ncd_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    coverage_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    recommended_sum_insured_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    manual_recommended_si_single: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    manual_recommended_si_by_insurer: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    previous_tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="SET NULL"), nullable=True, index=True)
    tenure_chain_id: Mapped[str] = mapped_column(UUID(as_uuid=False), default=new_id, nullable=False, index=True)
    is_projected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"), index=True)
    reminder_window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    lapsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delay_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"), index=True)
    is_main: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"), index=True)
    tenure_type: Mapped[str] = mapped_column(String(50), nullable=False, default="variable", server_default=text("'variable'"))
    superseded_by_tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="SET NULL"), nullable=True, index=True)

    # Production Motor Renewal Ledger fields (12 stages, UCD & roadtax checklist)
    stage: Mapped[str] = mapped_column(String(50), nullable=False, default="Quotations", server_default=text("'Quotations'"), index=True)
    business_type: Mapped[str] = mapped_column(String(50), nullable=False, default="Renewal", server_default=text("'Renewal'"), index=True)
    pic_id: Mapped[str | None] = mapped_column(ForeignKey("person_in_charge.id", ondelete="SET NULL"), nullable=True, index=True)
    subagent_id: Mapped[str | None] = mapped_column(ForeignKey("subagents.id", ondelete="SET NULL"), nullable=True, index=True)
    subagent_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="unassigned", server_default=text("'unassigned'"), index=True)
    sub_agent_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    key_in_ucd: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    date_of_key_in: Mapped[date | None] = mapped_column(Date, nullable=True)
    print_roadtax: Mapped[str] = mapped_column(String(20), nullable=False, default="No", server_default=text("'No'"))
    roadtax_receipt: Mapped[str] = mapped_column(String(20), nullable=False, default="None", server_default=text("'None'"))
    client_payment_received: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    agency_payment_done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_preference_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    loss_reason_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    stage_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    stage_history: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    is_discarded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"), index=True)
    external_policy_start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    external_policy_end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    covernote_session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    policy_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    checked_session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    last_edited_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    last_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    comparison_addon_config: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"), nullable=False)

    tracked_vehicle: Mapped["TrackedVehicle"] = relationship(back_populates="tenures")
    ownership: Mapped["VehicleOwnership | None"] = relationship()
    winning_company: Mapped["InsuranceCompany | None"] = relationship()
    sessions: Mapped[list["Session"]] = relationship(back_populates="tenure", foreign_keys="[Session.tenure_id]")
    covernote_session: Mapped["Session | None"] = relationship(foreign_keys=[covernote_session_id])
    checked_session: Mapped["Session | None"] = relationship(foreign_keys=[checked_session_id])
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customer_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    customer: Mapped["CustomerAccount | None"] = relationship(back_populates="tenures")
    pic: Mapped["PersonInCharge | None"] = relationship(back_populates="tenures")
    subagent: Mapped["Subagent | None"] = relationship(back_populates="tenures", foreign_keys=[subagent_id])
    created_by: Mapped["User | None"] = relationship(foreign_keys=[created_by_id])
    checked_by: Mapped["User | None"] = relationship(foreign_keys=[checked_by_id])
    last_edited_by: Mapped["User | None"] = relationship(foreign_keys=[last_edited_by_id])
    comparison_entries: Mapped[list["TenureComparisonEntry"]] = relationship(back_populates="tenure", cascade="all, delete-orphan")
    previous_tenure: Mapped["InsuranceTenure | None"] = relationship(remote_side="InsuranceTenure.id", foreign_keys=[previous_tenure_id])
    superseded_by: Mapped["InsuranceTenure | None"] = relationship(remote_side="InsuranceTenure.id", foreign_keys=[superseded_by_tenure_id])



class TenureComparisonEntry(Base, TimestampMixin):
    __tablename__ = "tenure_comparison_entries"
    __table_args__ = (
        Index("ix_tenure_comp_tenure_company", "tenure_id", "company_name"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tenure_id: Mapped[str] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    company_name: Mapped[str] = mapped_column(String(120), nullable=False)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id", ondelete="SET NULL"), nullable=True)
    sum_insured: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00, server_default=text("0.00"))
    valuation_type: Mapped[str] = mapped_column(String(20), nullable=False, default="market_value", server_default=text("'market_value'"))
    motor_premium: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00, server_default=text("0.00"))
    basic_premium: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    road_tax: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0.00, server_default=text("0.00"))
    runner_fee: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=20.00, server_default=text("20.00"))
    include_road_tax: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    include_runner_fee: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    total_payable: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0.00, server_default=text("0.00"))
    discount: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    towing_limit: Mapped[str] = mapped_column(String(100), nullable=False, default="Not Included", server_default=text("'Not Included'"))
    agreed_value: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    waiver_betterment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    excess: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0.00, server_default=text("0.00"))
    rate_percentage: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    windscreen_sum_insured: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    special_perils: Mapped[str | None] = mapped_column(String(50), nullable=True)
    llp_llop: Mapped[str | None] = mapped_column(String(50), nullable=True)
    llp: Mapped[str | None] = mapped_column(String(50), nullable=True)
    llop: Mapped[str | None] = mapped_column(String(50), nullable=True)
    personal_accident: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extra_addons: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"), nullable=False)
    selected_bundle: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    manual_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    betterment_rate: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    betterment_display: Mapped[str | None] = mapped_column(String(50), nullable=True)
    towing_km: Mapped[str | None] = mapped_column(String(50), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=utcnow)
    is_recommended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    manual_overrides: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    review_flags: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"), index=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    insurer_remark: Mapped[str | None] = mapped_column(Text, nullable=True)
    insurer_remark_updated_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    insurer_remark_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenure: Mapped["InsuranceTenure"] = relationship(back_populates="comparison_entries")
    session: Mapped["Session | None"] = relationship()
    company: Mapped["InsuranceCompany | None"] = relationship()

    @property
    def revision(self) -> int:
        return self.version

    @revision.setter
    def revision(self, value: int) -> None:
        self.version = value


class TrackedVehicle(Base, TimestampMixin):
    __tablename__ = "tracked_vehicles"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    vehicle_no: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    is_provisional: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    car_brand: Mapped[str | None] = mapped_column(String(120), nullable=True)
    car_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    engine_cc: Mapped[str | None] = mapped_column(String(50), nullable=True)
    chassis_no: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    engine_no: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    manufacture_year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    vehicle_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ownership_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customer_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    subagent_id: Mapped[str | None] = mapped_column(ForeignKey("subagents.id", ondelete="SET NULL"), nullable=True, index=True)
    subagent_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="unassigned", server_default=text("'unassigned'"), index=True)

    ownerships: Mapped[list["VehicleOwnership"]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan", order_by="VehicleOwnership.sequence_order.asc()"
    )
    plate_history: Mapped[list["VehiclePlateHistory"]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan", order_by="VehiclePlateHistory.effective_from.desc()"
    )
    tenures: Mapped[list["InsuranceTenure"]] = relationship(
        back_populates="tracked_vehicle", cascade="all, delete-orphan", order_by="InsuranceTenure.coverage_start_date.desc()"
    )
    sessions: Mapped[list["Session"]] = relationship(back_populates="tracked_vehicle")
    customer: Mapped["CustomerAccount | None"] = relationship(back_populates="vehicles")
    subagent: Mapped["Subagent | None"] = relationship(back_populates="vehicles", foreign_keys=[subagent_id])


    @property
    def current_owner(self) -> VehicleOwnership | None:
        for o in self.ownerships:
            if o.is_current:
                return o
        return self.ownerships[-1] if self.ownerships else None

    @property
    def current_owner_name(self) -> str | None:
        owner = self.current_owner
        return owner.customer_name if owner else None



class VehiclePlateHistory(Base):
    __tablename__ = "vehicle_plate_history"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tracked_vehicle_id: Mapped[str] = mapped_column(ForeignKey("tracked_vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    chassis_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    plate_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    vehicle: Mapped["TrackedVehicle"] = relationship(back_populates="plate_history")


class VehicleOwnership(Base, TimestampMixin):
    __tablename__ = "vehicle_ownerships"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("tracked_vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    valid_from: Mapped[str | None] = mapped_column(String(50), nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    coverage_start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coverage_end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    renewal_alert_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    policy_status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customer_accounts.id", ondelete="SET NULL"), nullable=True, index=True)

    vehicle: Mapped[TrackedVehicle] = relationship(back_populates="ownerships")
    customer: Mapped["CustomerAccount | None"] = relationship(back_populates="ownerships")


class QuotationActivity(Base, TimestampMixin):
    __tablename__ = "quotation_activities"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    vehicle_no: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False, default="quote_generated")
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sent_to_client: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    addons_snapshot: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending", index=True)
    miss_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    won_premium: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    session: Mapped[Session] = relationship(back_populates="activities")
    user: Mapped[User | None] = relationship(foreign_keys=[user_id])


class ClientRecord(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "client_records"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    insurer_no: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id"), nullable=True)
    draft_id: Mapped[str | None] = mapped_column(ForeignKey("quotation_drafts.id"), nullable=True)
    uploaded_file_id: Mapped[str | None] = mapped_column(ForeignKey("uploaded_files.id"), nullable=True)
    insurance_company: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    vehicle_no: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    coverage_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cover_period: Mapped[str | None] = mapped_column(String(100), nullable=True)
    car_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ncd_percent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ncd: Mapped[str | None] = mapped_column(String(50), nullable=True)
    coverage_amount: Mapped[str | None] = mapped_column(String(100), nullable=True)
    premium: Mapped[str | None] = mapped_column(String(100), nullable=True)
    roadtax: Mapped[str | None] = mapped_column(String(100), nullable=True)
    service_fee: Mapped[str | None] = mapped_column(String(100), nullable=True)
    total_premium: Mapped[str | None] = mapped_column(String(100), nullable=True)
    issue_date: Mapped[str | None] = mapped_column(String(50), nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vehicle_year: Mapped[str | None] = mapped_column(String(20), nullable=True)
    capacity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    engine_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    chassis_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    market_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    agreed_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    excess_amount: Mapped[str | None] = mapped_column(String(100), nullable=True)
    basic_premium: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ncd_amount: Mapped[str | None] = mapped_column(String(100), nullable=True)
    service_tax: Mapped[str | None] = mapped_column(String(100), nullable=True)
    stamp_duty: Mapped[str | None] = mapped_column(String(100), nullable=True)
    gross_premium: Mapped[str | None] = mapped_column(String(100), nullable=True)
    optional_covers: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_values: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class RecordSavedView(Base, TimestampMixin):
    __tablename__ = "record_saved_views"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_record_saved_view_owner_name"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    filters: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class RoadTaxRule(Base, TimestampMixin):
    __tablename__ = "road_tax_rules"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    vehicle_type: Mapped[str] = mapped_column(String(50), nullable=False, default="Car")
    owner_type: Mapped[str] = mapped_column(String(50), nullable=False, default="Individual")
    jurisdiction: Mapped[str] = mapped_column(String(100), nullable=False, default="West Malaysia")
    min_cc: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_cc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    base_rate: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    formula: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(String(255), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=AccountStatus.ACTIVE.value)


class DocumentGroup(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "document_groups"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    insurance_type: Mapped[str] = mapped_column(String(100), nullable=False, default=InsuranceType.MOTOR.value)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=RecordStatus.UPLOADED.value)
    draft_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    uploaded_file_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class StorageConnection(Base, TimestampMixin):
    __tablename__ = "storage_connections"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(50), nullable=False, default="microsoft")
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tenant_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    site_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    drive_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    root_item_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending", index=True)
    connected_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class UploadedFile(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "uploaded_files"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    document_group_id: Mapped[str | None] = mapped_column(ForeignKey("document_groups.id"), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(800), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(50), nullable=False, default="supabase")
    storage_bucket: Mapped[str | None] = mapped_column(String(160), nullable=True)
    storage_status: Mapped[str] = mapped_column(String(50), nullable=False, default=StorageStatus.AVAILABLE.value, index=True)
    storage_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    storage_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_stored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    storage_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    storage_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archive_connection_id: Mapped[str | None] = mapped_column(ForeignKey("storage_connections.id"), nullable=True)
    archive_item_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    archive_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    archive_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    security_scan: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    insurance_type: Mapped[str] = mapped_column(String(100), nullable=False, default=InsuranceType.MOTOR.value)
    insurance_company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id"), nullable=True)
    template_id: Mapped[str | None] = mapped_column(ForeignKey("output_template_configs.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=RecordStatus.UPLOADED.value, index=True)
    enhanced_reading: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    simple_issue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))

    batch: Mapped[Batch] = relationship(back_populates="files")
    extraction_record: Mapped["ExtractionRecord"] = relationship(back_populates="uploaded_file", uselist=False)
    draft: Mapped["QuotationDraft"] = relationship(back_populates="uploaded_file", uselist=False)
    owner: Mapped["User"] = relationship(foreign_keys=[owner_id])


class ExtractionRecord(Base, TimestampMixin):
    __tablename__ = "extraction_records"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    uploaded_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), nullable=False, unique=True)
    method_summary: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ocr_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    page_text: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    words: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    blocks: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    tables: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    images: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    regions: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    candidates: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    benefit_lines: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    company_resolution: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    reading_quality: Mapped[str] = mapped_column(String(50), nullable=False, default="check_needed")

    uploaded_file: Mapped[UploadedFile] = relationship(back_populates="extraction_record")


class QuotationDraft(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "quotation_drafts"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    uploaded_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), nullable=False, unique=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    insurance_type: Mapped[str] = mapped_column(String(100), nullable=False, default=InsuranceType.MOTOR.value)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=RecordStatus.CHECK_NEEDED.value, index=True)
    fields: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    scalar_decisions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id", ondelete="SET NULL"), nullable=True, index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_products.id", ondelete="SET NULL"), nullable=True, index=True)
    tier_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_product_tiers.id", ondelete="SET NULL"), nullable=True, index=True)
    package_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_packages.id", ondelete="SET NULL"), nullable=True, index=True)
    catalog_revision_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_catalog_revisions.id", ondelete="SET NULL"), nullable=True, index=True)
    template_revision_id: Mapped[str | None] = mapped_column(ForeignKey("template_revisions.id", ondelete="SET NULL"), nullable=True, index=True)
    layout_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    layout_override_template_id: Mapped[str | None] = mapped_column(ForeignKey("output_template_configs.id", ondelete="SET NULL"), nullable=True)
    layout_override_template_revision_id: Mapped[str | None] = mapped_column(ForeignKey("template_revisions.id", ondelete="SET NULL"), nullable=True)
    layout_override_base_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    display_options: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    uploaded_file: Mapped[UploadedFile] = relationship(back_populates="draft")
    versions: Mapped[list["GeneratedPdfVersion"]] = relationship(back_populates="draft")
    reviewer: Mapped["User | None"] = relationship(foreign_keys=[reviewed_by])
    owner: Mapped["User"] = relationship(foreign_keys=[owner_id])


class GeneratedPdfVersion(Base, TimestampMixin):
    __tablename__ = "generated_pdf_versions"
    __table_args__ = (
        UniqueConstraint("draft_id", "version_number", name="uq_generated_pdf_draft_version"),
        UniqueConstraint("draft_id", "idempotency_key", name="uq_generated_pdf_draft_idempotency"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    draft_id: Mapped[str] = mapped_column(ForeignKey("quotation_drafts.id"), nullable=False, index=True)
    uploaded_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    catalog_revision_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_catalog_revisions.id", ondelete="SET NULL"), nullable=True)
    template_revision_id: Mapped[str | None] = mapped_column(ForeignKey("template_revisions.id", ondelete="SET NULL"), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(800), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(50), nullable=False, default="supabase")
    storage_bucket: Mapped[str | None] = mapped_column(String(160), nullable=True)
    storage_status: Mapped[str] = mapped_column(String(50), nullable=False, default=StorageStatus.AVAILABLE.value, index=True)
    storage_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    storage_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_stored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    storage_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    storage_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archive_connection_id: Mapped[str | None] = mapped_column(ForeignKey("storage_connections.id"), nullable=True)
    archive_item_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    archive_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    archive_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    draft_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    template_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    render_context_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    render_context_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    renderer_version: Mapped[str] = mapped_column(String(80), nullable=False, default="legacy")
    generated_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    draft: Mapped[QuotationDraft] = relationship(back_populates="versions")


class TrashRecord(Base, TimestampMixin):
    __tablename__ = "trash_records"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, index=True)
    original_status: Mapped[str] = mapped_column(String(50), nullable=False)
    deleted_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CorrectionMemory(Base, TimestampMixin):
    __tablename__ = "correction_memory"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    draft_id: Mapped[str] = mapped_column(ForeignKey("quotation_drafts.id"), nullable=False, index=True)
    uploaded_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    insurance_company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id"), nullable=True)
    corrected_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)


class TemplateAsset(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "template_assets"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    uploaded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    folder: Mapped[str] = mapped_column(String(120), nullable=False, default="Uncategorized", index=True)
    storage_provider: Mapped[str] = mapped_column(String(50), nullable=False, default="supabase")
    storage_bucket: Mapped[str | None] = mapped_column(String(160), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(800), nullable=False)
    storage_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=AccountStatus.ACTIVE.value, index=True)


class AdminSuggestion(Base, TimestampMixin):
    __tablename__ = "admin_suggestions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    suggestion_type: Mapped[str] = mapped_column(String(80), nullable=False)
    field_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    correction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    examples: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AppSetting(Base, TimestampMixin):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class AuditEvent(Base, TimestampMixin):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("auth_sessions.id", ondelete="SET NULL"), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    geo_city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geo_country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)

    @validates("entity_id")
    def _validate_entity_id(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        raw = str(value).strip()
        if not raw:
            return None
        try:
            return str(_UUID(raw))
        except (ValueError, AttributeError, TypeError):
            return None


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_state: Mapped[str] = mapped_column(String(20), nullable=False, default="sent")
    delivery_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    portal: Mapped[str] = mapped_column(String(24), nullable=False, default="platform")
    audit_event_id: Mapped[str | None] = mapped_column(ForeignKey("audit_events.id", ondelete="SET NULL"), nullable=True)


# --- v7 additive business, review, template, job, and snapshot domain ---


class LegalEntity(Base, TimestampMixin):
    __tablename__ = "legal_entities"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    registration_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False, default="MY")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class CompanyAlias(Base, TimestampMixin):
    __tablename__ = "company_aliases"
    __table_args__ = (UniqueConstraint("normalized_alias", name="uq_company_alias_normalized"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False, index=True)
    alias: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(255), nullable=False)
    alias_kind: Mapped[str] = mapped_column(String(40), nullable=False, default="detection")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class InsuranceProduct(Base, TimestampMixin):
    __tablename__ = "insurance_products"
    __table_args__ = (UniqueConstraint("company_id", "product_key", name="uq_product_company_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False, index=True)
    product_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    channel: Mapped[str | None] = mapped_column(String(120), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class InsuranceProductTier(Base, TimestampMixin):
    __tablename__ = "insurance_product_tiers"
    __table_args__ = (UniqueConstraint("product_id", "tier_key", name="uq_product_tier_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    product_id: Mapped[str] = mapped_column(ForeignKey("insurance_products.id", ondelete="CASCADE"), nullable=False, index=True)
    tier_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class SourceDocument(Base, TimestampMixin):
    __tablename__ = "source_documents"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    issuer: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    reference_url: Mapped[str | None] = mapped_column(String(1_500), nullable=True)
    reference_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False, default="unverified", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class BenefitConcept(Base, TimestampMixin):
    __tablename__ = "benefit_concepts"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    concept_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    value_schema: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    display_template: Mapped[str] = mapped_column(String(500), nullable=False, default="{label}")
    required_variables: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    optional_variables: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    validation_rules: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    default_asset_id: Mapped[str | None] = mapped_column(ForeignKey("business_assets.id", ondelete="SET NULL"), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    demo_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    match_dataset: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    value_pattern_dataset: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    description_variants: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    display_overrides: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class BenefitAlias(Base, TimestampMixin):
    __tablename__ = "benefit_aliases"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    benefit_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    phrase: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_phrase: Mapped[str] = mapped_column(String(255), nullable=False)
    scope: Mapped[str] = mapped_column(String(40), nullable=False, default="global")
    company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_products.id", ondelete="CASCADE"), nullable=True)
    package_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_packages.id", ondelete="CASCADE"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class Segment(Base, TimestampMixin):
    __tablename__ = "segments"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    segment_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class VehicleCategory(Base, TimestampMixin):
    __tablename__ = "vehicle_categories"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    category_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class VehicleSubcategory(Base, TimestampMixin):
    __tablename__ = "vehicle_subcategories"
    __table_args__ = (UniqueConstraint("category_id", "subcategory_key", name="uq_vehicle_subcategory_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    category_id: Mapped[str] = mapped_column(ForeignKey("vehicle_categories.id", ondelete="CASCADE"), nullable=False, index=True)
    subcategory_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class CoverageType(Base, TimestampMixin):
    __tablename__ = "coverage_types"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    coverage_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_premium_amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0.00, server_default=text("0.00"))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class BenefitFacet(Base, TimestampMixin):
    __tablename__ = "benefit_facets"
    __table_args__ = (UniqueConstraint("parent_concept_id", "facet_key", name="uq_benefit_facet_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    parent_concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    facet_key: Mapped[str] = mapped_column(String(160), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("business_assets.id", ondelete="SET NULL"), nullable=True)
    display_template: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class BenefitCatalog(Base, TimestampMixin):
    __tablename__ = "benefit_catalogs"
    __table_args__ = (UniqueConstraint("company_id", "product_id", "tier_id", name="uq_catalog_context"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=True, index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_products.id", ondelete="CASCADE"), nullable=True, index=True)
    tier_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_product_tiers.id", ondelete="CASCADE"), nullable=True, index=True)
    package_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_packages.id", ondelete="SET NULL"), nullable=True, index=True)
    segment_id: Mapped[str | None] = mapped_column(ForeignKey("segments.id", ondelete="SET NULL"), nullable=True)
    vehicle_category_id: Mapped[str | None] = mapped_column(ForeignKey("vehicle_categories.id", ondelete="SET NULL"), nullable=True)
    vehicle_subcategory_id: Mapped[str | None] = mapped_column(ForeignKey("vehicle_subcategories.id", ondelete="SET NULL"), nullable=True)
    coverage_type_id: Mapped[str | None] = mapped_column(ForeignKey("coverage_types.id", ondelete="SET NULL"), nullable=True)
    engine_type: Mapped[str] = mapped_column(String(20), nullable=False, default="ice")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft", index=True)


class BenefitCatalogRevision(Base, TimestampMixin):
    __tablename__ = "benefit_catalog_revisions"
    __table_args__ = (UniqueConstraint("catalog_id", "revision_number", name="uq_catalog_revision"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    catalog_id: Mapped[str] = mapped_column(ForeignKey("benefit_catalogs.id", ondelete="CASCADE"), nullable=False, index=True)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="draft", index=True)
    source_document_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    published_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CatalogOffering(Base, TimestampMixin):
    __tablename__ = "catalog_offerings"
    __table_args__ = (UniqueConstraint("catalog_revision_id", "offering_key", name="uq_catalog_offering_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    catalog_revision_id: Mapped[str] = mapped_column(ForeignKey("benefit_catalog_revisions.id", ondelete="CASCADE"), nullable=False, index=True)
    offering_key: Mapped[str] = mapped_column(String(160), nullable=False)
    concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="RESTRICT"), nullable=False, index=True)
    offering_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    applies_to_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    applies_to_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    label_override: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description_override: Mapped[str | None] = mapped_column(Text, nullable=True)
    typed_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    display_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    optional_price: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_document_id: Mapped[str | None] = mapped_column(ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True)
    source_citation: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    source_aliases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    presentation_facet_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", index=True)


class BenefitRelation(Base, TimestampMixin):
    __tablename__ = "benefit_relations"
    __table_args__ = (UniqueConstraint("catalog_revision_id", "from_offering_id", "relation_kind", "to_offering_id", name="uq_benefit_relation"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    catalog_revision_id: Mapped[str] = mapped_column(ForeignKey("benefit_catalog_revisions.id", ondelete="CASCADE"), nullable=False, index=True)
    from_offering_id: Mapped[str] = mapped_column(ForeignKey("catalog_offerings.id", ondelete="CASCADE"), nullable=False, index=True)
    to_offering_id: Mapped[str] = mapped_column(ForeignKey("catalog_offerings.id", ondelete="CASCADE"), nullable=False, index=True)
    relation_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    branch_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class BenefitPackage(Base, TimestampMixin):
    __tablename__ = "benefit_packages"
    __table_args__ = (UniqueConstraint("catalog_revision_id", "package_key", name="uq_benefit_package_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    catalog_revision_id: Mapped[str] = mapped_column(ForeignKey("benefit_catalog_revisions.id", ondelete="CASCADE"), nullable=False, index=True)
    package_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    package_kind: Mapped[str] = mapped_column(String(40), nullable=False, default="comprehensive")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class BenefitPackagePlan(Base, TimestampMixin):
    __tablename__ = "benefit_package_plans"
    __table_args__ = (UniqueConstraint("package_id", "plan_key", name="uq_benefit_package_plan_key"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    package_id: Mapped[str] = mapped_column(ForeignKey("benefit_packages.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class BenefitPackagePlanItem(Base, TimestampMixin):
    __tablename__ = "benefit_package_plan_items"
    __table_args__ = (UniqueConstraint("plan_id", "offering_id", name="uq_benefit_package_plan_item"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    plan_id: Mapped[str] = mapped_column(ForeignKey("benefit_package_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    offering_id: Mapped[str] = mapped_column(ForeignKey("catalog_offerings.id", ondelete="RESTRICT"), nullable=False, index=True)
    typed_value_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CatalogImport(Base, TimestampMixin):
    __tablename__ = "catalog_imports"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="dry_run", index=True)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BusinessAsset(Base, TimestampMixin):
    __tablename__ = "business_assets"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    asset_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    asset_kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(120), nullable=False, default="General", index=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_path: Mapped[str] = mapped_column(String(800), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_transparency: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    derivative_manifest: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="unassigned", index=True)


class ExtractionBenefitLine(Base, TimestampMixin):
    __tablename__ = "extraction_benefit_lines"
    __table_args__ = (UniqueConstraint("extraction_record_id", "line_id", name="uq_extraction_benefit_line"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    extraction_record_id: Mapped[str] = mapped_column(ForeignKey("extraction_records.id", ondelete="CASCADE"), nullable=False, index=True)
    line_id: Mapped[str] = mapped_column(String(160), nullable=False)
    raw_label: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_label: Mapped[str] = mapped_column(String(500), nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_scope: Mapped[str] = mapped_column(String(60), nullable=False, default="unknown")
    line_kind: Mapped[str] = mapped_column(String(60), nullable=False, default="unknown")
    inclusion_state: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    evidence: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    candidate_mappings: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    extracted_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class DraftSourceLineDecision(Base, TimestampMixin):
    __tablename__ = "draft_source_line_decisions"
    __table_args__ = (UniqueConstraint("draft_id", "source_line_id", name="uq_draft_source_line_decision"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    draft_id: Mapped[str] = mapped_column(ForeignKey("quotation_drafts.id", ondelete="CASCADE"), nullable=False, index=True)
    source_line_id: Mapped[str] = mapped_column(ForeignKey("extraction_benefit_lines.id", ondelete="CASCADE"), nullable=False, index=True)
    disposition: Mapped[str] = mapped_column(String(40), nullable=False, default="unresolved", index=True)
    selection_id: Mapped[str | None] = mapped_column(ForeignKey("draft_benefit_selections.id", ondelete="CASCADE"), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DraftBenefitSelection(Base, TimestampMixin):
    __tablename__ = "draft_benefit_selections"
    __table_args__ = (
        UniqueConstraint("draft_id", "selection_key", name="uq_draft_benefit_selection_key"),
        Index(
            "uq_draft_benefit_selection_concept",
            "draft_id",
            "concept_id",
            unique=True,
            postgresql_where=text("concept_id IS NOT NULL AND superseded_by_id IS NULL AND state = 'current'"),
            sqlite_where=text("concept_id IS NOT NULL AND superseded_by_id IS NULL AND state = 'current'"),
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    draft_id: Mapped[str] = mapped_column(ForeignKey("quotation_drafts.id", ondelete="CASCADE"), nullable=False, index=True)
    selection_key: Mapped[str] = mapped_column(String(160), nullable=False)
    catalog_offering_id: Mapped[str | None] = mapped_column(ForeignKey("catalog_offerings.id", ondelete="SET NULL"), nullable=True, index=True)
    concept_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="SET NULL"), nullable=True, index=True)
    source_line_id: Mapped[str | None] = mapped_column(ForeignKey("extraction_benefit_lines.id", ondelete="SET NULL"), nullable=True)
    item_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="unresolved", index=True)
    cost_status: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    label_override: Mapped[str | None] = mapped_column(String(255), nullable=True)
    typed_value_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evidence_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    selected_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    superseded_by_id: Mapped[str | None] = mapped_column(ForeignKey("draft_benefit_selections.id", ondelete="SET NULL"), nullable=True)
    package_plan_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_package_plans.id", ondelete="SET NULL"), nullable=True, index=True)
    bundle_tier_id: Mapped[str | None] = mapped_column(ForeignKey("company_benefit_bundle_tiers.id", ondelete="SET NULL"), nullable=True, index=True)
    price: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class TemplatePageProfile(Base, TimestampMixin):
    __tablename__ = "template_page_profiles"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    profile_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    width: Mapped[Numeric] = mapped_column(Numeric(12, 4), nullable=False)
    height: Mapped[Numeric] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="px")
    safe_margins: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    bleed: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    background_behavior: Mapped[str] = mapped_column(String(40), nullable=False, default="clip")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")


class TemplateRevision(Base, TimestampMixin):
    __tablename__ = "template_revisions"
    __table_args__ = (UniqueConstraint("template_id", "revision_number", name="uq_template_revision"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    template_id: Mapped[str] = mapped_column(ForeignKey("output_template_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="draft", index=True)
    page_profile_id: Mapped[str] = mapped_column(ForeignKey("template_page_profiles.id", ondelete="RESTRICT"), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    published_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Job(Base, TimestampMixin):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("job_type", "idempotency_key", name="uq_job_type_idempotency"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    uploaded_file_id: Mapped[str | None] = mapped_column(ForeignKey("uploaded_files.id", ondelete="CASCADE"), nullable=True, index=True)
    upload_run_id: Mapped[str | None] = mapped_column(ForeignKey("upload_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    job_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="queued", index=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    safe_error: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    phase: Mapped[str] = mapped_column(String(80), nullable=False, default="queued")
    phase_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    phase_timestamps: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    lease_owner: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="idle")
    process_id: Mapped[int] = mapped_column(Integer, nullable=False)
    release_id: Mapped[str | None] = mapped_column(String(160), nullable=True)


class RenderSnapshot(Base, TimestampMixin):
    __tablename__ = "render_snapshots"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    draft_id: Mapped[str] = mapped_column(ForeignKey("quotation_drafts.id", ondelete="CASCADE"), nullable=False, index=True)
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    catalog_revision_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_catalog_revisions.id", ondelete="RESTRICT"), nullable=True)
    template_revision_id: Mapped[str] = mapped_column(ForeignKey("template_revisions.id", ondelete="RESTRICT"), nullable=False)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    context: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    asset_hashes: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    renderer_version: Mapped[str] = mapped_column(String(80), nullable=False)


class BenefitProfile(Base, TimestampMixin):
    __tablename__ = "benefit_profiles"
    __table_args__ = (
        Index("uq_single_active_benefit_profile", "is_active", unique=True, postgresql_where=text("is_active = true"), sqlite_where=text("is_active = 1")),
        Index("idx_benefit_profiles_status", "status"),
        Index("idx_benefit_profiles_version", "version_number"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    configs: Mapped[list["CompanyBenefitConfig"]] = relationship(back_populates="profile", cascade="all, delete-orphan")
    conditions: Mapped[list["CompanyBenefitCondition"]] = relationship(back_populates="profile", cascade="all, delete-orphan")
    bundles: Mapped[list["CompanyBenefitBundle"]] = relationship(back_populates="profile", cascade="all, delete-orphan")


CompanyBenefitProfile = BenefitProfile


class CompanyBenefitConfig(Base, TimestampMixin):
    __tablename__ = "company_benefit_configs"
    __table_args__ = (
        UniqueConstraint("company_id", "profile_id", "concept_id", name="uq_company_profile_concept_config"),
        Index("idx_company_benefit_configs_profile", "profile_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False, index=True)
    profile_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_profiles.id", ondelete="CASCADE"), nullable=True, index=True)
    concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    baseline_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    baseline_cost: Mapped[str | None] = mapped_column(String(255), nullable=True)

    company: Mapped["InsuranceCompany"] = relationship()
    profile: Mapped[BenefitProfile | None] = relationship(back_populates="configs")
    concept: Mapped["BenefitConcept"] = relationship()


class CompanyBenefitCondition(Base, TimestampMixin):
    __tablename__ = "company_benefit_conditions"
    __table_args__ = (
        Index("idx_company_benefit_conditions_profile", "profile_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False, index=True)
    profile_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_profiles.id", ondelete="CASCADE"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    trigger_concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    trigger_plan_filter: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False, default="replace_description")
    replacement_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    replacement_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    replacement_value: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    company: Mapped["InsuranceCompany"] = relationship()
    profile: Mapped[BenefitProfile | None] = relationship(back_populates="conditions")
    trigger_concept: Mapped["BenefitConcept"] = relationship(foreign_keys=[trigger_concept_id])
    target_concept: Mapped["BenefitConcept"] = relationship(foreign_keys=[target_concept_id])


class CompanyBenefitBundle(Base, TimestampMixin):
    __tablename__ = "company_benefit_bundles"
    __table_args__ = (
        Index("idx_company_benefit_bundles_company_profile", "company_id", "profile_id"),
        Index(
            "uq_company_benefit_bundle_profile_key",
            "company_id",
            "profile_id",
            "bundle_key",
            unique=True,
            postgresql_where=text("profile_id IS NOT NULL"),
            sqlite_where=text("profile_id IS NOT NULL"),
        ),
        Index(
            "uq_company_benefit_bundle_global_key",
            "company_id",
            "bundle_key",
            unique=True,
            postgresql_where=text("profile_id IS NULL"),
            sqlite_where=text("profile_id IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False, index=True)
    profile_id: Mapped[str | None] = mapped_column(ForeignKey("benefit_profiles.id", ondelete="CASCADE"), nullable=True, index=True)
    bundle_key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    primary_concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    trigger_concept_ids: Mapped[list[str]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    match_aliases: Mapped[list[str]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    catalog_scope: Mapped[str | None] = mapped_column(String(160), nullable=True)
    force_box2: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    has_plan_tiers: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    company: Mapped["InsuranceCompany"] = relationship()
    profile: Mapped[BenefitProfile | None] = relationship(back_populates="bundles")
    primary_concept: Mapped["BenefitConcept"] = relationship(foreign_keys=[primary_concept_id])
    tiers: Mapped[list["CompanyBenefitBundleTier"]] = relationship(
        back_populates="bundle",
        cascade="all, delete-orphan",
        order_by="CompanyBenefitBundleTier.sort_order",
    )


class CompanyBenefitBundleTier(Base, TimestampMixin):
    __tablename__ = "company_benefit_bundle_tiers"
    __table_args__ = (
        UniqueConstraint("bundle_id", "tier_key", name="uq_company_benefit_bundle_tier_key"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    bundle_id: Mapped[str] = mapped_column(ForeignKey("company_benefit_bundles.id", ondelete="CASCADE"), nullable=False, index=True)
    tier_key: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    display_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    display_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    match_tokens: Mapped[list[str]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    is_default_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    bundle: Mapped["CompanyBenefitBundle"] = relationship(back_populates="tiers")
    effects: Mapped[list["CompanyBenefitBundleEffect"]] = relationship(
        back_populates="tier",
        cascade="all, delete-orphan",
        order_by="CompanyBenefitBundleEffect.sort_order",
    )


class CompanyBenefitBundleEffect(Base, TimestampMixin):
    __tablename__ = "company_benefit_bundle_effects"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tier_id: Mapped[str] = mapped_column(ForeignKey("company_benefit_bundle_tiers.id", ondelete="CASCADE"), nullable=False, index=True)
    target_concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False, index=True)
    effect_type: Mapped[str] = mapped_column(String(40), nullable=False, default="upgrade_to_box2")
    display_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    display_value: Mapped[str | None] = mapped_column(String(120), nullable=True)
    display_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon_hint: Mapped[str | None] = mapped_column(String(80), nullable=True)
    comparison_value: Mapped[str | None] = mapped_column(String(120), nullable=True)
    show_unchecked_in_box2: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    tier: Mapped["CompanyBenefitBundleTier"] = relationship(back_populates="effects")
    target_concept: Mapped["BenefitConcept"] = relationship(foreign_keys=[target_concept_id])


class GlobalBenefitProfile(Base, TimestampMixin):
    __tablename__ = "global_benefit_profiles"
    __table_args__ = (
        Index("uq_single_active_global_benefit_profile", "is_active", unique=True, postgresql_where=text("is_active = true"), sqlite_where=text("is_active = 1")),
        Index("idx_global_benefit_profiles_status", "status"),
        Index("idx_global_benefit_profiles_asset_category", "asset_category"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    asset_category: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft")
    cloned_from_id: Mapped[str | None] = mapped_column(ForeignKey("global_benefit_profiles.id", ondelete="SET NULL"), nullable=True)

    items: Mapped[list["GlobalBenefitProfileAsset"]] = relationship(back_populates="profile", cascade="all, delete-orphan")


class GlobalBenefitProfileAsset(Base, TimestampMixin):
    __tablename__ = "global_benefit_profile_assets"
    __table_args__ = (
        UniqueConstraint("profile_id", "concept_id", name="uq_global_benefit_profile_concept_asset"),
        Index("idx_gbpa_profile", "profile_id"),
        Index("idx_gbpa_concept", "concept_id"),
        Index("idx_gbpa_asset", "asset_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(ForeignKey("global_benefit_profiles.id", ondelete="CASCADE"), nullable=False)
    concept_id: Mapped[str] = mapped_column(ForeignKey("benefit_concepts.id", ondelete="CASCADE"), nullable=False)
    asset_id: Mapped[str] = mapped_column(ForeignKey("business_assets.id", ondelete="RESTRICT"), nullable=False)

    profile: Mapped["GlobalBenefitProfile"] = relationship(back_populates="items")
    concept: Mapped["BenefitConcept"] = relationship()
    asset: Mapped["BusinessAsset"] = relationship()


class BenefitCardPreset(Base, TimestampMixin):
    __tablename__ = "benefit_card_presets"
    __table_args__ = (
        Index(
            "uq_single_default_benefit_card_preset",
            "is_default",
            unique=True,
            postgresql_where=text("is_default = true"),
            sqlite_where=text("is_default = 1"),
        ),
        Index("idx_benefit_card_presets_custom", "is_custom"),
    )

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    short_name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class GeminiApiCallLog(Base):
    __tablename__ = "gemini_api_call_logs"
    __table_args__ = (
        Index("ix_gemini_call_logs_local_date", "local_date"),
        Index("ix_gemini_call_logs_acc_date", "account_id", "local_date"),
        Index("ix_gemini_call_logs_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(String(100), nullable=False)
    api_key_masked: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    endpoint_slot: Mapped[str | None] = mapped_column(String(100), nullable=True)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False, default="extraction", server_default=text("'extraction'"))
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    job_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    upload_run_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    session_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    is_success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    candidate_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ── Double-Entry Accounting Ledger (ACID Financial Models) ───────────────────

class LedgerAccount(Base, TimestampMixin):
    __tablename__ = "ledger_accounts"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)  # asset, liability, equity, revenue, expense
    normal_side: Mapped[str] = mapped_column(String(6), nullable=False)    # debit, credit
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    lines: Mapped[list["JournalLine"]] = relationship(back_populates="account")


class LedgerInvoice(Base, TimestampMixin):
    __tablename__ = "ledger_invoices"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tenure_id: Mapped[str] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="RESTRICT"), nullable=False, index=True)
    invoice_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    gross_premium: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    service_tax: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    stamp_duty: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    road_tax: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    runner_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_receivable: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="issued", nullable=False)  # draft, issued, partially_paid, paid, void
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    tenure: Mapped["InsuranceTenure"] = relationship()
    journal_entries: Mapped[list["JournalEntry"]] = relationship(back_populates="invoice")


class JournalEntry(Base, TimestampMixin):
    __tablename__ = "journal_entries"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    entry_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="RESTRICT"), nullable=True, index=True)
    invoice_id: Mapped[str | None] = mapped_column(ForeignKey("ledger_invoices.id", ondelete="RESTRICT"), nullable=True, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    reverses_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=True)
    is_posted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    lines: Mapped[list["JournalLine"]] = relationship(back_populates="entry", cascade="all, delete-orphan", order_by="JournalLine.sequence_order.asc()")
    invoice: Mapped["LedgerInvoice | None"] = relationship(back_populates="journal_entries")
    tenure: Mapped["InsuranceTenure | None"] = relationship()


class JournalLine(Base):
    __tablename__ = "journal_lines"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    journal_entry_id: Mapped[str] = mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("ledger_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    debit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    credit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
    sequence_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    entry: Mapped["JournalEntry"] = relationship(back_populates="lines")
    account: Mapped["LedgerAccount"] = relationship(back_populates="lines")


class UploadRun(Base, TimestampMixin):
    __tablename__ = "upload_runs"
    __table_args__ = (
        Index("ix_upload_runs_owner_created", "owner_id", "created_at"),
        Index("ix_upload_runs_status", "status"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    mode: Mapped[str] = mapped_column(String(30), nullable=False, default="bulk", server_default=text("'bulk'"))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active", server_default=text("'active'"))
    tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="SET NULL"), nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    owner: Mapped["User"] = relationship(foreign_keys=[owner_id])


class AIFleetLane(Base):
    __tablename__ = "ai_fleet_lanes"
    __table_args__ = (Index("ix_ai_fleet_lanes_account_model", "account_id", "model"),)

    lane_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(100), nullable=False)
    api_key_masked: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    rpm_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=13, server_default=text("13"))
    tpm_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=200000, server_default=text("200000"))
    rpd_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=480, server_default=text("480"))
    in_flight_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    in_flight_meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    recent_calls_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    recent_tokens_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    rpd_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    copilot_rpd_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    pt_cycle_date: Mapped[str] = mapped_column(String(10), nullable=False)
    last_dispatched_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default=text("0"))
    cooling_until: Mapped[float | None] = mapped_column(Float, nullable=True)
    global_pause_until: Mapped[float | None] = mapped_column(Float, nullable=True)
    interactive_yield_until: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="ready", server_default=text("'ready'"))
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class CopilotThread(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "copilot_threads"
    __table_args__ = (
        Index("ix_copilot_threads_user_inbox", "user_id", "deleted_at", "is_pinned", "last_message_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="New Chat", server_default=text("'New Chat'"))
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    anchor_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    anchor_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    anchor_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    compacted_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    compacted_up_to_message_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    messages: Mapped[list["CopilotMessage"]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
        order_by="CopilotMessage.created_at.asc()",
    )
    artifacts: Mapped[list["CopilotArtifact"]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
        order_by="CopilotArtifact.created_at.desc()",
    )


class CopilotMessage(Base, TimestampMixin):
    __tablename__ = "copilot_messages"
    __table_args__ = (Index("ix_copilot_messages_thread_created", "thread_id", "created_at"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    thread_id: Mapped[str] = mapped_column(ForeignKey("copilot_threads.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tool_trace_json: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    verified_links_json: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    action_cards_json: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    candidate_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    feedback: Mapped[str | None] = mapped_column(String(20), nullable=True)

    thread: Mapped["CopilotThread"] = relationship(back_populates="messages")
    artifacts: Mapped[list["CopilotArtifact"]] = relationship(back_populates="message")


class CopilotArtifact(Base, TimestampMixin):
    __tablename__ = "copilot_artifacts"
    __table_args__ = (
        Index("ix_copilot_artifacts_thread_created", "thread_id", "created_at"),
        Index("ix_copilot_artifacts_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    thread_id: Mapped[str] = mapped_column(ForeignKey("copilot_threads.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id: Mapped[str | None] = mapped_column(ForeignKey("copilot_messages.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False, default="xlsx", server_default=text("'xlsx'"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    storage_path: Mapped[str | None] = mapped_column(String(800), nullable=True)
    preview_json: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"), nullable=False)
    sql_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    thread: Mapped["CopilotThread"] = relationship(back_populates="artifacts")
    message: Mapped["CopilotMessage | None"] = relationship(back_populates="artifacts")
    owner: Mapped["User"] = relationship(foreign_keys=[owner_id])


class CopilotMemory(Base, TimestampMixin):
    __tablename__ = "copilot_memories"
    __table_args__ = (
        Index("ix_copilot_memories_scope_owner_active", "scope", "owner_user_id", "is_active", "updated_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="user", server_default=text("'user'"))
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(60), nullable=False, default="general", server_default=text("'general'"))
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class CopilotSkill(Base, TimestampMixin):
    __tablename__ = "copilot_skills"
    __table_args__ = (
        Index("ix_copilot_skills_scope_owner_active", "scope", "owner_user_id", "is_active", "slug"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="user", server_default=text("'user'"))
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    instructions_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_hints_json: Mapped[list[str]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class CopilotActionPlan(Base, TimestampMixin):
    __tablename__ = "copilot_action_plans"
    __table_args__ = (
        Index("ix_copilot_action_plans_thread_created", "thread_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    thread_id: Mapped[str] = mapped_column(ForeignKey("copilot_threads.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id: Mapped[str | None] = mapped_column(ForeignKey("copilot_messages.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    plan_kind: Mapped[str] = mapped_column(String(40), nullable=False, default="generic", server_default=text("'generic'"))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", server_default=text("'pending'"))
    items_json: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default=text("'[]'"), nullable=False)
    execution_result_json: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"), nullable=False)
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AIFleetEvent(Base):
    __tablename__ = "ai_fleet_events"
    __table_args__ = (
        Index("ix_ai_fleet_events_created_at", "created_at"),
        Index("ix_ai_fleet_events_upload_run_id", "upload_run_id"),
        Index("ix_ai_fleet_events_job_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="info", server_default=text("'info'"))
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    lane_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    job_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    upload_run_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class IpGeoCache(Base):
    __tablename__ = "ip_geo_cache"

    ip_address: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    isp: Mapped[str | None] = mapped_column(String(180), nullable=True)
    asn: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    is_proxy: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_hosting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="lookup", server_default=text("'lookup'"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class GeoAddressCache(Base):
    __tablename__ = "geo_address_cache"

    coord_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    formatted_address: Mapped[str] = mapped_column(String(320), nullable=False)
    area: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    postcode: Mapped[str | None] = mapped_column(String(24), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VehicleNameCache(Base):
    __tablename__ = "vehicle_name_cache"

    raw_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    standardized_brand: Mapped[str] = mapped_column(String(120), nullable=False)
    standardized_model: Mapped[str] = mapped_column(String(160), nullable=False)
    combined_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="gemini_ai", server_default=text("'gemini_ai'"))
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class WhatsAppTeaserTemplate(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "whatsapp_teaser_templates"
    __table_args__ = (
        Index("ix_wa_teaser_templates_scope_user", "scope", "created_by_user_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(240), nullable=True)
    quote_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="both", server_default=text("'both'"))
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="team", server_default=text("'team'"))
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_default_single: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_default_multi: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    render_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="hybrid", server_default=text("'hybrid'"))
    template_body: Mapped[str] = mapped_column(Text, nullable=False)
    entry_block_body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    style_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    example_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    created_by: Mapped["User | None"] = relationship(foreign_keys=[created_by_user_id])


class TenureWhatsAppTeaser(Base):
    __tablename__ = "tenure_whatsapp_teasers"
    __table_args__ = (
        Index("ix_tenure_whatsapp_teasers_template_id", "template_id"),
    )

    tenure_id: Mapped[str] = mapped_column(
        ForeignKey("insurance_tenures.id", ondelete="CASCADE"), primary_key=True
    )
    teaser_text: Mapped[str] = mapped_column(Text, nullable=False)
    quote_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="multi", server_default=text("'multi'"))
    selected_entry_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    template_id: Mapped[str | None] = mapped_column(
        ForeignKey("whatsapp_teaser_templates.id", ondelete="SET NULL"), nullable=True
    )
    builtin_style_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    options_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    pricing_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    source_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="deterministic", server_default=text("'deterministic'"))
    confirmed_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    tenure: Mapped["InsuranceTenure"] = relationship(foreign_keys=[tenure_id])
    template: Mapped["WhatsAppTeaserTemplate | None"] = relationship(foreign_keys=[template_id])
    confirmed_by: Mapped["User | None"] = relationship(foreign_keys=[confirmed_by_user_id])


class WindscreenPriceCatalog(TimestampMixin, Base):
    __tablename__ = "windscreen_price_catalog"
    __table_args__ = (
        Index("ix_windscreen_price_catalog_brand_model", "brand_key", "normalized_model"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    brand: Mapped[str] = mapped_column(String(80), nullable=False)
    brand_key: Mapped[str] = mapped_column(String(80), nullable=False)
    raw_model_label: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_model: Mapped[str] = mapped_column(String(160), nullable=False)
    chassis_codes: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    year_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    year_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variant_tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    coverage_min: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    coverage_max: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_range: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIPurityAuditRun(Base, TimestampMixin):
    __tablename__ = "ai_purity_audit_runs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    mode: Mapped[str] = mapped_column(String(30), nullable=False, default="readonly_full", server_default=text("'readonly_full'"))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued", server_default=text("'queued'"))
    total_targets: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    verified_clean_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    findings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    cursor_session_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    started_by: Mapped["User | None"] = relationship(foreign_keys=[started_by_id])


class AIVerificationFinding(Base, TimestampMixin):
    __tablename__ = "ai_verification_findings"
    __table_args__ = (
        Index("ix_ai_verification_findings_status_scope_created", "status", "scope", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    scope: Mapped[str] = mapped_column(String(30), nullable=False, default="upload_gate", server_default=text("'upload_gate'"))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open", server_default=text("'open'"))
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="blocking", server_default=text("'blocking'"))
    conflict_type: Mapped[str] = mapped_column(String(60), nullable=False)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    tenure_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_tenures.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customer_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    candidate_customer_id: Mapped[str | None] = mapped_column(ForeignKey("customer_accounts.id", ondelete="SET NULL"), nullable=True)
    tracked_vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("tracked_vehicles.id", ondelete="SET NULL"), nullable=True)
    audit_run_id: Mapped[str | None] = mapped_column(ForeignKey("ai_purity_audit_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    resolution_action: Mapped[str | None] = mapped_column(String(60), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped["Session | None"] = relationship(foreign_keys=[session_id])
    tenure: Mapped["InsuranceTenure | None"] = relationship(foreign_keys=[tenure_id])
    customer: Mapped["CustomerAccount | None"] = relationship(foreign_keys=[customer_id])
    candidate_customer: Mapped["CustomerAccount | None"] = relationship(foreign_keys=[candidate_customer_id])
    tracked_vehicle: Mapped["TrackedVehicle | None"] = relationship(foreign_keys=[tracked_vehicle_id])
    audit_run: Mapped["AIPurityAuditRun | None"] = relationship(foreign_keys=[audit_run_id])
    resolved_by: Mapped["User | None"] = relationship(foreign_keys=[resolved_by_id])


class SecurityPolicy(Base):
    __tablename__ = "security_policies"
    __table_args__ = (
        CheckConstraint("id = 1", name="chk_security_policies_singleton"),
        CheckConstraint("session_idle_hours <= session_max_hours", name="chk_policy_idle_le_max"),
        CheckConstraint(
            "NOT geofence_enabled OR (geofence_center_lat IS NOT NULL AND geofence_center_lng IS NOT NULL AND geofence_radius_km IS NOT NULL AND geofence_radius_km > 0)",
            name="chk_policy_geofence_complete",
        ),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    auth_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="transition", server_default=text("'transition'"))
    require_live_geolocation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    geolocation_max_age_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180, server_default=text("180"))
    otp_length: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=8, server_default=text("8"))
    otp_ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120, server_default=text("120"))
    otp_max_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3, server_default=text("3"))
    session_idle_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=72, server_default=text("72"))
    session_max_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=72, server_default=text("72"))
    max_active_sessions_per_user: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default=text("1"))
    auto_revoke_on_ip_change: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    ip_drift_match_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="subnet_24", server_default=text("'subnet_24'"))
    auto_revoke_on_device_change: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    auto_ban_unauthorized_google: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    auto_ban_unauthorized_ip: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    gps_ip_mismatch_alert_km: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("250.00"), server_default=text("250.00"))
    geofence_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    geofence_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geofence_center_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    geofence_center_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    geofence_radius_km: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    geofence_action: Mapped[str] = mapped_column(String(16), nullable=False, default="alert_only", server_default=text("'alert_only'"))
    bot_trap_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    bot_trap_auto_ban_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    bot_trap_ban_threshold: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3, server_default=text("3"))
    bot_trap_window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=600, server_default=text("600"))
    threat_retention_days: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=90, server_default=text("90"))
    gps_retention_days: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=90, server_default=text("90"))
    trusted_ips_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    notify_user_on_login: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    alert_recipient_user_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class AuthOAuthChallenge(Base):
    __tablename__ = "auth_oauth_challenges"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    nonce_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    binding_cookie_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_verifier_enc: Mapped[str] = mapped_column(Text, nullable=False)
    redirect_to: Mapped[str] = mapped_column(String(300), nullable=False, default="/upload/marketing-comparison")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False)
    network_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    transport_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    device_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    device_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    browser_geo_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    browser_geo_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    browser_geo_accuracy_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    geo_telemetry_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuthOtpChallenge(Base):
    __tablename__ = "auth_otp_challenges"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    pending_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    google_sub: Mapped[str] = mapped_column(String(255), nullable=False)
    google_email: Mapped[str] = mapped_column(String(255), nullable=False)
    otp_sent_to: Mapped[str] = mapped_column(String(255), nullable=False)
    redirect_to: Mapped[str] = mapped_column(String(300), nullable=False, default="/upload/marketing-comparison")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False)
    transport_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    device_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telemetry_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3, server_default=text("3"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_alert_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gps_address: Mapped[str | None] = mapped_column(String(320), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SecurityBan(Base):
    __tablename__ = "security_bans"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    ban_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    ban_value: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"), index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="auto_intrusion", server_default=text("'auto_intrusion'"))
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    last_hit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    banned_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    banned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    lifted_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lift_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class SecurityThreatEvent(Base):
    __tablename__ = "security_threat_events"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    owasp_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rule_id: Mapped[str] = mapped_column(String(80), nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    network_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    method: Mapped[str | None] = mapped_column(String(12), nullable=True)
    path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attempted_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    google_sub: Mapped[str | None] = mapped_column(String(255), nullable=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    geo_city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geo_region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geo_country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    geo_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    geo_isp: Mapped[str | None] = mapped_column(String(180), nullable=True)
    geo_asn: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    browser_geo_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    browser_geo_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    gps_address: Mapped[str | None] = mapped_column(String(320), nullable=True)
    gps_ip_distance_km: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    device_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    device_os: Mapped[str | None] = mapped_column(String(80), nullable=True)
    device_browser: Mapped[str | None] = mapped_column(String(80), nullable=True)
    device_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    action_taken: Mapped[str] = mapped_column(String(40), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class InsurerStaffAssignment(Base, TimestampMixin):
    __tablename__ = "insurer_staff_assignments"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    insurance_company_id: Mapped[str] = mapped_column(
        ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    assigned_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    updated_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    company: Mapped["InsuranceCompany"] = relationship()
    assigned_user: Mapped["User | None"] = relationship(foreign_keys=[assigned_user_id])
    updated_by: Mapped["User | None"] = relationship(foreign_keys=[updated_by_id])


class QuoteTemplateWindow(Base, TimestampMixin):
    __tablename__ = "quote_template_windows"
    __table_args__ = (
        CheckConstraint("policy_start_to >= policy_start_from", name="chk_qtw_date_range"),
        Index("ix_quote_template_windows_dates", "is_active", "policy_start_from", "policy_start_to"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    policy_start_from: Mapped[date] = mapped_column(Date, nullable=False)
    policy_start_to: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    updated_by: Mapped["User | None"] = relationship(foreign_keys=[updated_by_id])
    templates: Mapped[list["QuoteTaskTemplate"]] = relationship(
        back_populates="window", cascade="all, delete-orphan"
    )


class QuoteTaskTemplate(Base, TimestampMixin):
    __tablename__ = "quote_task_templates"
    __table_args__ = (
        UniqueConstraint("window_id", "scenario", "vehicle_bucket", name="uq_quote_task_templates_window_scenario_bucket"),
        CheckConstraint("scenario IN ('renewal', 'new')", name="chk_quote_task_templates_scenario"),
        CheckConstraint(
            "vehicle_bucket IN ('private_car', 'private_motor', 'commercial')",
            name="chk_quote_task_templates_bucket",
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    window_id: Mapped[str | None] = mapped_column(
        ForeignKey("quote_template_windows.id", ondelete="CASCADE"), nullable=True, index=True
    )
    scenario: Mapped[str] = mapped_column(String(20), nullable=False)
    vehicle_bucket: Mapped[str] = mapped_column(String(30), nullable=False)
    company_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    window: Mapped["QuoteTemplateWindow | None"] = relationship(back_populates="templates")
    updated_by: Mapped["User | None"] = relationship(foreign_keys=[updated_by_id])


class QuoteSpecialAccountRule(Base, TimestampMixin):
    __tablename__ = "quote_special_account_rules"
    __table_args__ = (
        CheckConstraint("scenario IN ('all', 'renewal', 'new')", name="chk_quote_special_rules_scenario"),
        CheckConstraint(
            "vehicle_bucket IN ('private_car', 'private_motor', 'commercial', 'all')",
            name="chk_quote_special_rules_bucket",
        ),
        Index("ix_quote_special_rules_window_customer", "is_active", "window_id", "customer_account_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    window_id: Mapped[str | None] = mapped_column(
        ForeignKey("quote_template_windows.id", ondelete="CASCADE"), nullable=True
    )
    customer_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=True
    )
    customer_name_pattern: Mapped[str] = mapped_column(String(200), nullable=False)
    scenario: Mapped[str] = mapped_column(String(20), nullable=False, default="all", server_default=text("'all'"))
    vehicle_bucket: Mapped[str] = mapped_column(String(30), nullable=False)
    company_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    window: Mapped["QuoteTemplateWindow | None"] = relationship(foreign_keys=[window_id])
    customer_account: Mapped["CustomerAccount | None"] = relationship(foreign_keys=[customer_account_id])
    updated_by: Mapped["User | None"] = relationship(foreign_keys=[updated_by_id])


class TenureQuoteTask(Base, TimestampMixin):
    __tablename__ = "tenure_quote_tasks"
    __table_args__ = (
        UniqueConstraint("tenure_id", "company_id", name="uq_tenure_quote_tasks_tenure_company"),
        CheckConstraint("status IN ('pending', 'uploaded', 'checked', 'policy_issued', 'skipped')", name="chk_tenure_quote_tasks_status"),
        CheckConstraint("source IN ('template', 'custom', 'seeded')", name="chk_tenure_quote_tasks_source"),
        Index("ix_tenure_quote_tasks_assigned_status", "assigned_user_id", "status"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tenure_id: Mapped[str] = mapped_column(
        ForeignKey("insurance_tenures.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[str] = mapped_column(
        ForeignKey("insurance_companies.id", ondelete="CASCADE"), nullable=False
    )
    assigned_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default=text("'pending'"))
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="template", server_default=text("'template'"))
    uploaded_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)
    remark_updated_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    remark_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assignment_overridden: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    tenure: Mapped["InsuranceTenure"] = relationship(foreign_keys=[tenure_id])
    company: Mapped["InsuranceCompany"] = relationship(foreign_keys=[company_id])
    assigned_user: Mapped["User | None"] = relationship(foreign_keys=[assigned_user_id])
    uploaded_by: Mapped["User | None"] = relationship(foreign_keys=[uploaded_by_id])
    checked_by: Mapped["User | None"] = relationship(foreign_keys=[checked_by_id])


class WorkspaceChangeLog(Base, TimestampMixin):
    __tablename__ = "workspace_change_logs"
    __table_args__ = (
        CheckConstraint("target_type IN ('quotation', 'covernote', 'tenure')", name="chk_workspace_change_logs_target"),
        Index("ix_workspace_change_logs_tenure_created", "tenure_id", "created_at"),
        Index("ix_workspace_change_logs_session_created", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_id)
    tenure_id: Mapped[str] = mapped_column(
        ForeignKey("insurance_tenures.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str | None] = mapped_column(
        ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True
    )
    entry_id: Mapped[str | None] = mapped_column(
        ForeignKey("tenure_comparison_entries.id", ondelete="SET NULL"), nullable=True
    )
    actor_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    company_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    field_key: Mapped[str] = mapped_column(String(80), nullable=False)
    field_label: Mapped[str] = mapped_column(String(120), nullable=False)
    before_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    tenure: Mapped["InsuranceTenure"] = relationship(foreign_keys=[tenure_id])
    actor: Mapped["User | None"] = relationship(foreign_keys=[actor_id])





