"""Isolated SQLAlchemy models for the Non-Motor portal database."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, SmallInteger, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class NonMotorBase(DeclarativeBase):
    """Separate declarative metadata for rl_nonmotor (isolated from Motor Base)."""


class NonMotorPortalMeta(NonMotorBase):
    """Singleton metadata row proving isolated Non-Motor DB readiness."""

    __tablename__ = "non_motor_portal_meta"
    __table_args__ = (CheckConstraint("id = 1", name="non_motor_portal_meta_id_check"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    schema_stage: Mapped[str] = mapped_column(String(32), nullable=False, default="ui_blueprint")
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
