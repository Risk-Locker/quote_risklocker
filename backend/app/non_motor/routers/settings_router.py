"""Non-Motor Settings & Chargeable Peril Rules HTTP Router (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    require_nonmotor_portal_admin,
    require_nonmotor_portal_user,
)
from app.api.routers.common import DecimalNumberAPIRoute
from app.non_motor.db import get_nonmotor_db
from app.non_motor.settings.settings_service import (
    delete_clause_rule,
    get_nonmotor_settings_payload,
    update_nonmotor_setting,
    upsert_clause_rule,
)

settings_router = APIRouter(
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class NonMotorSettingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=80)
    value: dict[str, Any]


class NonMotorClauseRuleSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=40)
    aliases: list[str] = Field(default_factory=list)
    title: str = Field(default="", max_length=200)
    charge_type: str = Field(default="chargeable", max_length=24)
    match_base_prefix: bool = False
    notes: str = Field(default="", max_length=2000)
    is_active: bool = True


@settings_router.get("/settings")
def non_motor_settings_get(
    _admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return get_nonmotor_settings_payload(db)


@settings_router.put("/settings")
def non_motor_settings_update(
    payload: NonMotorSettingUpdateRequest,
    admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return update_nonmotor_setting(db, key=payload.key, value=payload.value, actor_email=admin.email)


@settings_router.post("/settings/clause-rules")
def non_motor_clause_rule_create(
    payload: NonMotorClauseRuleSaveRequest,
    _admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return upsert_clause_rule(
        db,
        code=payload.code,
        aliases=payload.aliases,
        title=payload.title,
        charge_type=payload.charge_type,
        match_base_prefix=payload.match_base_prefix,
        notes=payload.notes,
        is_active=payload.is_active,
    )


@settings_router.put("/settings/clause-rules/{rule_id}")
def non_motor_clause_rule_update(
    rule_id: str,
    payload: NonMotorClauseRuleSaveRequest,
    _admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return upsert_clause_rule(
        db,
        rule_id=rule_id,
        code=payload.code,
        aliases=payload.aliases,
        title=payload.title,
        charge_type=payload.charge_type,
        match_base_prefix=payload.match_base_prefix,
        notes=payload.notes,
        is_active=payload.is_active,
    )


@settings_router.delete("/settings/clause-rules/{rule_id}")
def non_motor_clause_rule_delete(
    rule_id: str,
    _admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return delete_clause_rule(db, rule_id)
