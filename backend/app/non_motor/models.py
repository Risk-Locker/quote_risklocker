"""Isolated SQLAlchemy models for the Non-Motor portal database (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, text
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
VALID_EXTRACTION_STATUSES: tuple[str, ...] = ("uploaded", "extracting", "ready", "failed")
VALID_COMPARISON_STATUSES: tuple[str, ...] = ("idle", "running", "ready", "failed")


class NonMotorBase(DeclarativeBase):
    """Separate declarative metadata for rl_nonmotor (isolated from Motor Base)."""


class NonMotorPortalMeta(NonMotorBase):
    """Singleton metadata row proving isolated Non-Motor DB readiness."""

    __tablename__ = "non_motor_portal_meta"
    __table_args__ = (CheckConstraint("id = 1", name="non_motor_portal_meta_id_check"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    schema_stage: Mapped[str] = mapped_column(String(32), nullable=False, default="sessions_v1")
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class NonMotorSession(NonMotorBase):
    """Lightweight ChatGPT-style Non-Motor comparison session holding 3 policy/quote slots."""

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
        Index("idx_nm_sessions_active_updated", "updated_at", postgresql_where=text("deleted_at IS NULL")),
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
