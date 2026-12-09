"""AI Purity Audit Runs API Router (Read-Only Historical & Routine Sweeps)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_auth, ensure_trusted_origin, require_motor_portal_user, settings_dep
from app.auth.rbac import require_role
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.enums import Role
from app.models.tables import AIPurityAuditRun, new_id
from app.services.ai_purity_audit_service import (
    mark_stale_audit_runs_interrupted,
    run_deterministic_purity_audit,
    start_purity_audit_background,
    summarize_audit_run,
)

router = APIRouter(prefix="/verification", tags=["verification"], dependencies=[Depends(require_motor_portal_user)])


class StartAuditRunRequest(BaseModel):
    mode: Literal["deterministic_only", "multimodal_suspicious", "multimodal_full"] = "deterministic_only"
    max_sessions: int = Field(default=25, ge=1, le=2000)
    pace_seconds: float = Field(default=1.5, ge=0.0, le=30.0)


@router.get("/audit-runs")
def list_audit_runs(
    limit: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only list of recent AI purity audit runs."""
    require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)
    runs = db.scalars(
        select(AIPurityAuditRun).order_by(AIPurityAuditRun.created_at.desc()).limit(limit)
    ).all()
    return {"items": [summarize_audit_run(db, r) for r in runs]}


@router.get("/audit-runs/{run_id}")
def get_audit_run(
    run_id: str,
    auth: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only status & breakdown for one AI purity audit run."""
    require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)
    run = db.get(AIPurityAuditRun, run_id)
    if not run:
        raise AppError("Audit run not found.", 404)
    return {"run": summarize_audit_run(db, run)}


@router.post("/audit-runs", status_code=status.HTTP_202_ACCEPTED)
def start_audit_run(
    request: Request,
    payload: StartAuditRunRequest = Body(default_factory=StartAuditRunRequest),
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a read-only deterministic or multimodal Gemini Vision purity audit."""
    ensure_trusted_origin(request, settings)
    require_role(auth.user, Role.DEV, Role.ADMIN)

    if mark_stale_audit_runs_interrupted(db, max_age_minutes=60):
        db.commit()

    active_run = db.scalar(
        select(AIPurityAuditRun)
        .where(AIPurityAuditRun.status.in_(["queued", "running"]))
        .limit(1)
    )
    if active_run is not None:
        raise AppError(
            "Another purity audit run is already in progress. Cancel it or wait for it to finish.",
            409,
        )

    run = AIPurityAuditRun(
        id=new_id(),
        mode=payload.mode,
        status="running" if payload.mode == "deterministic_only" else "queued",
        started_by_id=auth.user.id,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()

    if payload.mode == "deterministic_only":
        completed = run_deterministic_purity_audit(
            db,
            triggered_by_id=auth.user.id,
            run_id=run.id,
            mode=payload.mode,
        )
        return {"run": summarize_audit_run(db, completed)}

    start_purity_audit_background(
        run.id,
        mode=payload.mode,
        max_sessions=payload.max_sessions,
        pace_seconds=payload.pace_seconds,
    )
    return {"run": summarize_audit_run(db, run)}


@router.post("/audit-runs/{run_id}/cancel")
def cancel_audit_run(
    run_id: str,
    request: Request,
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cancel an in-flight purity audit run."""
    ensure_trusted_origin(request, settings)
    require_role(auth.user, Role.DEV, Role.ADMIN)

    run = db.get(AIPurityAuditRun, run_id)
    if not run:
        raise AppError("Audit run not found.", 404)
    if run.status in {"queued", "running"}:
        run.status = "cancelled"
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
    return {"cancelled": True, "run": summarize_audit_run(db, run)}
