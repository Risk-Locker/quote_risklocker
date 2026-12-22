"""Isolated SQLAlchemy models for Non-Motor AMS Lifecycle & Bulk Intake (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.non_motor.models import NonMotorBase, new_nm_id, utcnow

VALID_ARCHIVE_REASONS: tuple[str, ...] = (
    "expired_past_year",
    "superseded_by_renewal",
    "manual_archive",
)
VALID_INTAKE_BATCH_STATUSES: tuple[str, ...] = (
    "staging",
    "processing",
    "needs_review",
    "completed",
    "cancelled",
)
VALID_INTAKE_ITEM_STATUSES: tuple[str, ...] = (
    "queued",
    "duplicate_skipped",
    "classifying",
    "auto_routed",
    "needs_verification",
    "rejected_non_scope",
    "failed",
)
VALID_INTAKE_DOC_ROLES: tuple[str, ...] = (
    "past_policy",
    "active_existing_policy",
    "renewal_quote",
    "issued_renewal_policy",
    "endorsement",
    "receipt_or_invoice",
    "misfiled_motor",
    "unknown",
)
VALID_MATCH_CONFIDENCES: tuple[str, ...] = ("high", "medium", "low")


class NonMotorClient(NonMotorBase):
    """Commercial AMS Client Account owning one or more policy programs across years."""

    __tablename__ = "nm_clients"
    __table_args__ = (
        Index(
            "uq_nm_clients_norm_name",
            "normalized_name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_nm_clients_brn",
            "brn_or_nric",
            postgresql_where=text("deleted_at IS NULL AND brn_or_nric IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    brn_or_nric: Mapped[str | None] = mapped_column(String(64), nullable=True)
    primary_contact_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    primary_contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    primary_contact_phone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    programs: Mapped[list["NonMotorPolicyProgram"]] = relationship(back_populates="client")


class NonMotorPolicyProgram(NonMotorBase):
    """Ongoing insurance policy line (Risk / Class / Location) grouping multi-year cycles."""

    __tablename__ = "nm_policy_programs"
    __table_args__ = (
        Index(
            "idx_nm_policy_programs_client_id",
            "client_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_nm_policy_programs_master_policy",
            "master_policy_no_norm",
            postgresql_where=text("deleted_at IS NULL AND master_policy_no_norm IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    client_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    class_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    program_name: Mapped[str] = mapped_column(String(220), nullable=False)
    master_policy_no_norm: Mapped[str | None] = mapped_column(String(120), nullable=True)
    insurer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    risk_location_short: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    client: Mapped[NonMotorClient | None] = relationship(back_populates="programs")


class NonMotorIntakeBatch(NonMotorBase):
    """Tracks a bulk mixed-PDF smart upload batch (80-200 PDFs)."""

    __tablename__ = "nm_intake_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('staging', 'processing', 'needs_review', 'completed', 'cancelled')",
            name="nm_intake_batches_status_check",
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    label: Mapped[str] = mapped_column(String(200), nullable=False, default="Bulk Upload")
    archive_fast_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="staging")
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    needs_review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    archive_routed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_routed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list["NonMotorIntakeItem"]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
    )


class NonMotorIntakeItem(NonMotorBase):
    """Single uploaded file tracked inside the DB-backed paced intake queue."""

    __tablename__ = "nm_intake_items"
    __table_args__ = (
        CheckConstraint(
            "item_status IN ('queued', 'duplicate_skipped', 'classifying', 'auto_routed', 'needs_verification', 'rejected_non_scope', 'failed')",
            name="nm_intake_items_status_check",
        ),
        CheckConstraint(
            "detected_doc_role IN ('past_policy', 'active_existing_policy', 'renewal_quote', 'issued_renewal_policy', 'endorsement', 'receipt_or_invoice', 'misfiled_motor', 'unknown')",
            name="nm_intake_items_doc_role_check",
        ),
        CheckConstraint(
            "match_confidence IN ('high', 'medium', 'low')",
            name="nm_intake_items_confidence_check",
        ),
        Index("idx_nm_intake_items_batch_status", "batch_id", "item_status"),
        Index("idx_nm_intake_items_sha256", "sha256"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    batch_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_intake_batches.id", ondelete="CASCADE"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    storage_bucket: Mapped[str | None] = mapped_column(String(120), nullable=True)
    object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    item_status: Mapped[str] = mapped_column(String(28), nullable=False, default="queued")
    detected_doc_role: Mapped[str] = mapped_column(String(36), nullable=False, default="unknown")
    detected_insured_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detected_policy_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    detected_insurer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    detected_class_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detected_period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    detected_period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    match_confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    match_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    matched_client_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    matched_program_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_policy_programs.id", ondelete="SET NULL"),
        nullable=True,
    )
    matched_session_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_slot: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    batch: Mapped[NonMotorIntakeBatch] = relationship(back_populates="items")
