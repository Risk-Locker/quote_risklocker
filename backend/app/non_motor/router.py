"""Isolated Non-Motor portal API router (strictly read-only UI-blueprint & DB health)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_auth, require_nonmotor_portal_user, settings_dep
from app.api.routers.common import DecimalNumberAPIRoute
from app.auth.rbac import resolve_user_portal_roles
from app.core.config import Settings
from app.non_motor.db import get_nonmotor_db
from app.non_motor.models import NonMotorPortalMeta

router = APIRouter(
    prefix="/non-motor",
    tags=["non-motor"],
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


@router.get("/health")
def non_motor_health(
    _auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Verify live isolated Non-Motor database connectivity and schema stage."""
    meta = db.scalar(select(NonMotorPortalMeta).where(NonMotorPortalMeta.id == 1))
    return {
        "status": "Ready",
        "portal": "non_motor",
        "database_isolated": True,
        "schema_stage": meta.schema_stage if meta else "ui_blueprint",
        "initialized_at": meta.initialized_at.isoformat() if meta and meta.initialized_at else None,
        "storage_bucket": getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs"),
    }


@router.get("/portal-summary")
def non_motor_portal_summary(
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    """Return Non-Motor portal identity, isolated storage/DB status, and blueprint mode."""
    meta = db.scalar(select(NonMotorPortalMeta).where(NonMotorPortalMeta.id == 1))
    portal_roles = resolve_user_portal_roles(auth.user)
    return {
        "portal": "non_motor",
        "portal_role": portal_roles.get("non_motor", "none"),
        "mode": meta.schema_stage if meta else "ui_blueprint",
        "user_email": auth.user.email,
        "storage_bucket": getattr(settings, "non_motor_storage_bucket", "risklocker-nonmotor-pdfs"),
        "database_isolated": True,
    }
