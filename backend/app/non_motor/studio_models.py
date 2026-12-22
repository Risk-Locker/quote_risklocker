"""Isolated SQLAlchemy models for Non-Motor Studio (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.non_motor.models import NonMotorBase, new_nm_id, utcnow

VALID_SECTION_KINDS: tuple[str, ...] = (
    "scalar_fields",
    "itemized_table",
    "perils_clauses",
    "excesses",
    "financials",
    "endorsements",
)
VALID_VALUE_TYPES: tuple[str, ...] = ("text", "money", "date_period", "percentage", "address", "list", "clauses_perils")
VALID_COMPARE_MODES: tuple[str, ...] = (
    "semantic",
    "money_delta",
    "period_continuity",
    "address",
    "party",
    "expected_diff",
    "exact",
    "info_only",
)
VALID_PATTERN_TYPES: tuple[str, ...] = ("layout_map", "field_hint", "clause_alias", "correction_example")
VALID_PATTERN_STATUSES: tuple[str, ...] = ("pending_review", "approved", "rejected")


class NonMotorInsuranceClass(NonMotorBase):
    """Separated Non-Motor insurance class blueprint (Fire, Burglary, CAR, EAR, WC, etc.)."""

    __tablename__ = "nm_insurance_classes"
    __table_args__ = (
        Index("idx_nm_insurance_classes_order", "display_order", "slug"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category_group: Mapped[str] = mapped_column(String(60), nullable=False, default="commercial")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    detection_hints: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    sections: Mapped[list["NonMotorTemplateSection"]] = relationship(
        back_populates="insurance_class",
        cascade="all, delete-orphan",
        order_by="NonMotorTemplateSection.display_order",
    )


class NonMotorTemplateSection(NonMotorBase):
    """Ordered section inside an insurance class comparison/extraction template."""

    __tablename__ = "nm_template_sections"
    __table_args__ = (
        UniqueConstraint("class_id", "slug", name="uq_nm_template_sections_class_slug"),
        CheckConstraint(
            "section_kind IN ('scalar_fields', 'itemized_table', 'perils_clauses', 'excesses', 'financials', 'endorsements')",
            name="nm_template_sections_kind_check",
        ),
        Index("idx_nm_template_sections_class_order", "class_id", "display_order"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    class_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_insurance_classes.id", ondelete="CASCADE"),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    section_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="scalar_fields")
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    default_collapsed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    insurance_class: Mapped[NonMotorInsuranceClass] = relationship(back_populates="sections")
    rows: Mapped[list["NonMotorTemplateRow"]] = relationship(
        back_populates="section",
        cascade="all, delete-orphan",
        order_by="NonMotorTemplateRow.display_order",
    )


class NonMotorTemplateRow(NonMotorBase):
    """Configurable field row belonging to a single Non-Motor template section."""

    __tablename__ = "nm_template_rows"
    __table_args__ = (
        UniqueConstraint("section_id", "field_key", name="uq_nm_template_rows_section_key"),
        CheckConstraint(
            "value_type IN ('text', 'money', 'date_period', 'percentage', 'address', 'list', 'clauses_perils')",
            name="nm_template_rows_value_type_check",
        ),
        CheckConstraint(
            "compare_mode IN ('semantic', 'money_delta', 'period_continuity', 'address', 'party', 'expected_diff', 'exact', 'info_only')",
            name="nm_template_rows_compare_mode_check",
        ),
        Index("idx_nm_template_rows_section_order", "section_id", "display_order"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    section_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_template_sections.id", ondelete="CASCADE"),
        nullable=False,
    )
    field_key: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    value_type: Mapped[str] = mapped_column(String(24), nullable=False, default="text")
    is_must_check: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    compare_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="semantic")
    hide_when_empty: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ai_extraction_hint: Mapped[str] = mapped_column(Text, nullable=False, default="")
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    section: Mapped[NonMotorTemplateSection] = relationship(back_populates="rows")


class NonMotorInsurerProfile(NonMotorBase):
    """Per-insurer layout hints, aliases, and PDF generator signatures."""

    __tablename__ = "nm_insurer_profiles"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    aliases: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    producer_hints: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    layout_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class NonMotorLearnedPattern(NonMotorBase):
    """Admin-approved layout/field/clause hints learned from real PDFs and staff corrections."""

    __tablename__ = "nm_learned_patterns"
    __table_args__ = (
        CheckConstraint(
            "pattern_type IN ('layout_map', 'field_hint', 'clause_alias', 'correction_example')",
            name="nm_learned_patterns_type_check",
        ),
        CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')",
            name="nm_learned_patterns_status_check",
        ),
        Index("idx_nm_learned_patterns_scope", "insurer_profile_id", "class_id", "status"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=new_nm_id)
    insurer_profile_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_insurer_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    class_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("nm_insurance_classes.id", ondelete="SET NULL"),
        nullable=True,
    )
    producer_signature: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    pattern_type: Mapped[str] = mapped_column(String(32), nullable=False, default="field_hint")
    field_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    sample_evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="approved")
    created_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approved_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
