"""Isolated SQLAlchemy models for the Non-Motor portal database (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


@compiles(UUID, "sqlite")
def _compile_nm_uuid_sqlite(type_, compiler, **kw) -> str:
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_nm_jsonb_sqlite(type_, compiler, **kw) -> str:
    return "JSON"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_nm_id() -> str:
    return str(uuid4())


VALID_SLOTS: tuple[str, ...] = ("existing_policy", "renewal_quotation", "renewal_policy")
VALID_SESSION_STATUSES: tuple[str, ...] = ("draft", "in_progress", "completed", "archived")
VALID_WORKFLOW_STAGES: tuple[str, ...] = (
    "draft",
    "baseline_ready",
    "quote_uploaded",
    "quote_verified",
    "policy_uploaded",
    "verified_complete",
    "not_renewing",
)
VALID_EXTRACTION_STATUSES: tuple[str, ...] = ("uploaded", "extracting", "ready", "failed")
VALID_COMPARISON_STATUSES: tuple[str, ...] = ("idle", "running", "ready", "failed")
VALID_CHARGE_TYPES: tuple[str, ...] = ("chargeable", "free", "warranty", "exclusion")
VALID_DELETE_REASONS: tuple[str, ...] = ("manual", "replaced_revision", "session_deleted", "restored_swap")


class NonMotorBase(DeclarativeBase):
    """Separate declarative metadata for rl_nonmotor (isolated from Motor Base)."""


class NonMotorPortalMeta(NonMotorBase):
    """Singleton metadata row proving isolated Non-Motor DB readiness."""

    __tablename__ = "non_motor_portal_meta"
    __table_args__ = (CheckConstraint("id = 1", name="non_motor_portal_meta_id_check"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    schema_stage: Mapped[str] = mapped_column(String(32), nullable=False, default="revisions_v4")
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class NonMotorSession(NonMotorBase):
    """Policy-No-anchored Non-Motor Renewal Ledger deal holding 3 policy/quote slots."""

    __tablename__ = "nm_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'in_progress', 'completed', 'archived')",
            name="nm_sessions_status_check",
        ),
        CheckConstraint(
            "comparison_status IN ('idle', 'running', 'ready', 'failed')",
            name="nm_sessions_comparison_status_check",
        ),
        CheckConstraint(
            "workflow_stage IN ('draft', 'baseline_ready', 'quote_uploaded', 'quote_verified', 'policy_uploaded', 'verified_complete', 'not_renewing')",
            name="nm_sessions_workflow_stage_check",
        ),
        CheckConstraint("risk_locations_count >= 1", name="nm_sessions_risk_locations_count_check"),
        CheckConstraint(
            "archive_reason IS NULL OR archive_reason IN ('expired_past_year', 'superseded_by_renewal', 'manual_archive')",
            name="nm_sessions_archive_reason_check",
        ),
        Index(
            "uq_nm_sessions_existing_policy_cycle",
            "existing_policy_no_norm",
            text("COALESCE(existing_period_to, '1900-01-01')"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND existing_policy_no_norm IS NOT NULL"),
            sqlite_where=text("deleted_at IS NULL AND existing_policy_no_norm IS NOT NULL"),
        ),
        Index(
            "idx_nm_sessions_previous_session_id",
            "previous_session_id",
            postgresql_where=text("deleted_at IS NULL AND previous_session_id IS NOT NULL"),
        ),
        Index("idx_nm_sessions_active_updated", "updated_at", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_nm_sessions_existing_period_to", "existing_period_to", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_nm_sessions_workflow_stage", "workflow_stage", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_nm_sessions_client_id", "client_id", postgresql_where=text("deleted_at IS NULL AND client_id IS NOT NULL")),
        Index("idx_nm_sessions_program_id", "program_id", postgresql_where=text("deleted_at IS NULL AND program_id IS NOT NULL")),
        Index("idx_nm_sessions_historical_archive", "is_historical_archive", postgresql_where=text("deleted_at IS NULL")),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Untitled Session")
    policy_class: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    comparison_status: Mapped[str] = mapped_column(String(32), nullable=False, default="idle")
    comparison_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    comparison_meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # Policy-No-anchored Ledger identity & key metrics
    existing_policy_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    existing_policy_no_norm: Mapped[str | None] = mapped_column(String(120), nullable=True)
    renewal_quote_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    renewal_policy_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    insured_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    insurer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    location_no: Mapped[str | None] = mapped_column(String(80), nullable=True)
    risk_location_short: Mapped[str | None] = mapped_column(String(300), nullable=True)
    occupied_as: Mapped[str | None] = mapped_column(String(200), nullable=True)
    piam_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    interested_parties: Mapped[str | None] = mapped_column(String(255), nullable=True)
    risk_locations_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    existing_period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    existing_period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    renewal_period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    renewal_period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    existing_total_sum_insured: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    renewal_total_sum_insured: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    existing_gross_premium: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    renewal_gross_premium: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    existing_total_due: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    renewal_total_due: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    workflow_stage: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    mismatch_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    critical_alert_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assigned_pic_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_pic_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    quote_verified_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    quote_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    policy_verified_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    policy_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    previous_session_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    class_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    row_overrides: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    final_locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    final_locked_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    client_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    program_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_policy_programs.id", ondelete="SET NULL"),
        nullable=True,
    )
    cycle_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_historical_archive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    archive_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    documents: Mapped[list["NonMotorSessionDocument"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list["NonMotorSessionMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )
    warnings: Mapped[list["NonMotorVerificationWarning"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )


class NonMotorSessionDocument(NonMotorBase):
    """Single PDF document and saved Vision extraction output in one of the 3 comparison slots."""

    __tablename__ = "nm_session_documents"
    __table_args__ = (
        CheckConstraint(
            "slot IN ('existing_policy', 'renewal_quotation', 'renewal_policy')",
            name="nm_session_documents_slot_check",
        ),
        CheckConstraint(
            "extraction_status IN ('uploaded', 'extracting', 'ready', 'failed')",
            name="nm_session_documents_status_check",
        ),
        CheckConstraint("file_size_bytes >= 0", name="nm_session_documents_size_check"),
        CheckConstraint("page_count >= 0", name="nm_session_documents_pages_check"),
        CheckConstraint("revision_number >= 1", name="nm_session_documents_revision_number_check"),
        CheckConstraint(
            "delete_reason IN ('manual', 'replaced_revision', 'session_deleted', 'restored_swap')",
            name="nm_session_documents_delete_reason_check",
        ),
        Index(
            "uq_nm_session_documents_active_slot",
            "session_id",
            "slot",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_nm_session_documents_active_session",
            "session_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    session_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    slot: Mapped[str] = mapped_column(String(32), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_bucket: Mapped[str] = mapped_column(String(120), nullable=False)
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    delete_reason: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    extraction_status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    extraction_meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    uploaded_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uploaded_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped[NonMotorSession] = relationship(back_populates="documents")


class NonMotorSessionMessage(NonMotorBase):
    """Persisted session-grounded Q&A message inside a Non-Motor comparison session."""

    __tablename__ = "nm_session_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="nm_session_messages_role_check"),
        Index("idx_nm_session_messages_session_created", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    session_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[NonMotorSession] = relationship(back_populates="messages")


class NonMotorClauseRule(NonMotorBase):
    """DB-driven Non-Motor peril & clause classification rule (chargeable vs free/warranty/exclusion)."""

    __tablename__ = "nm_clause_rules"
    __table_args__ = (
        CheckConstraint(
            "charge_type IN ('chargeable', 'free', 'warranty', 'exclusion')",
            name="nm_clause_rules_charge_type_check",
        ),
        Index("idx_nm_clause_rules_norm_code", "normalized_code"),
        Index("idx_nm_clause_rules_class_id", "class_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    class_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_insurance_classes.id", ondelete="SET NULL"),
        nullable=True,
    )
    insurer_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    normalized_code: Mapped[str] = mapped_column(String(40), nullable=False)
    aliases: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    charge_type: Mapped[str] = mapped_column(String(24), nullable=False, default="chargeable")
    match_base_prefix: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class NonMotorSetting(NonMotorBase):
    """Key-value Non-Motor operational settings inside rl_nonmotor."""

    __tablename__ = "nm_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class NonMotorVerificationWarning(NonMotorBase):
    """Non-Motor Verification Gate warning (duplicate Policy No., peril gaps, date gaps, quote/policy diffs)."""

    __tablename__ = "nm_verification_warnings"
    __table_args__ = (
        CheckConstraint("severity IN ('critical', 'warning', 'info')", name="nm_verification_warnings_severity_check"),
        CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="nm_verification_warnings_status_check"),
        Index("idx_nm_verification_warnings_session_status", "session_id", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    session_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_session_documents.id", ondelete="CASCADE"),
        nullable=True,
    )
    warning_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="warning")
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    conflicting_session_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    resolved_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[NonMotorSession] = relationship(back_populates="warnings")


class NonMotorCopilotThread(NonMotorBase):
    """Persistent thread for Non-Motor Autonomous AI Copilot."""

    __tablename__ = "nm_copilot_threads"
    __table_args__ = (
        Index("idx_nm_copilot_threads_user_updated", "user_id", "updated_at", postgresql_where=text("deleted_at IS NULL")),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New Non-Motor Chat")
    linked_session_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    summary_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list["NonMotorCopilotMessage"]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
    )


class NonMotorCopilotMessage(NonMotorBase):
    """Persisted user/assistant message inside Non-Motor Copilot."""

    __tablename__ = "nm_copilot_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="nm_copilot_messages_role_check"),
        Index("idx_nm_copilot_messages_thread_created", "thread_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    thread_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_copilot_threads.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tool_trace: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    verified_links: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    artifacts_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    model_used: Mapped[str | None] = mapped_column(String(80), nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    feedback: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    thread: Mapped[NonMotorCopilotThread] = relationship(back_populates="messages")


class NonMotorCopilotArtifact(NonMotorBase):
    """Downloadable & previewable file artifact (.md, .pdf, .xlsx, .docx, .html, etc.) for Non-Motor Copilot."""

    __tablename__ = "nm_copilot_artifacts"
    __table_args__ = (Index("idx_nm_copilot_artifacts_thread_created", "thread_id", "created_at"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    thread_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_copilot_threads.id", ondelete="CASCADE"),
        nullable=False,
    )
    message_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    preview_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class NonMotorCopilotMemory(NonMotorBase):
    """Persistent Non-Motor Brain memory item."""

    __tablename__ = "nm_copilot_memories"
    __table_args__ = (CheckConstraint("scope IN ('personal', 'global')", name="nm_copilot_memories_scope_check"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="global")
    category: Mapped[str] = mapped_column(String(60), nullable=False, default="general")
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class NonMotorCopilotSkill(NonMotorBase):
    """Reusable Non-Motor Copilot skill playbook."""

    __tablename__ = "nm_copilot_skills"
    __table_args__ = (CheckConstraint("scope IN ('personal', 'global')", name="nm_copilot_skills_scope_check"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="global")
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    instructions_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_keywords: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


from app.non_motor.ams_models import (  # noqa: E402, F401
    VALID_ARCHIVE_REASONS,
    VALID_INTAKE_BATCH_STATUSES,
    VALID_INTAKE_DOC_ROLES,
    VALID_INTAKE_ITEM_STATUSES,
    VALID_MATCH_CONFIDENCES,
    NonMotorClient,
    NonMotorIntakeBatch,
    NonMotorIntakeItem,
    NonMotorPolicyProgram,
)
from app.non_motor.studio_models import (  # noqa: E402, F401
    VALID_COMPARE_MODES,
    VALID_PATTERN_STATUSES,
    VALID_PATTERN_TYPES,
    VALID_SECTION_KINDS,
    VALID_VALUE_TYPES,
    NonMotorInsuranceClass,
    NonMotorInsurerProfile,
    NonMotorLearnedPattern,
    NonMotorTemplateRow,
    NonMotorTemplateSection,
)
