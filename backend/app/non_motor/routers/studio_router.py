"""Non-Motor Studio HTTP Router (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import require_nonmotor_portal_admin, require_nonmotor_portal_user
from app.api.routers.common import DecimalNumberAPIRoute
from app.non_motor.db import get_nonmotor_db
from app.non_motor.studio.auto_learning_service import (
    coach_learned_pattern,
    coach_new_learned_pattern,
    create_class_from_session,
)
from app.non_motor.studio.seed_catalog import ensure_studio_seeded
from app.non_motor.studio.studio_patterns_service import (
    create_learned_pattern,
    delete_insurer_profile,
    delete_learned_pattern,
    delete_studio_clause_rule,
    update_learned_pattern_status,
    upsert_insurer_profile,
    upsert_studio_clause_rule,
)
from app.non_motor.studio.studio_service import (
    create_insurance_class,
    create_template_row,
    create_template_section,
    delete_insurance_class,
    delete_template_row,
    delete_template_section,
    get_studio_bootstrap,
    list_studio_classes,
    reorder_template_rows,
    reorder_template_sections,
    update_insurance_class,
    update_template_row,
    update_template_section,
)

studio_router = APIRouter(
    prefix="/studio",
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)


class ClassCreateReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=64)
    category_group: str = Field(default="commercial", max_length=60)
    description: str = Field(default="", max_length=1000)
    detection_hints: list[str] = Field(default_factory=list)
    display_order: int = 100


class ClassPatchReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    category_group: str | None = None
    description: str | None = None
    detection_hints: list[str] | None = None
    is_active: bool | None = None
    display_order: int | None = None


class SectionCreateReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=140)
    section_kind: str = Field(default="scalar_fields", max_length=32)
    default_collapsed: bool = False


class SectionPatchReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    section_kind: str | None = None
    default_collapsed: bool | None = None
    is_active: bool | None = None


class RowCreateReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(..., min_length=1, max_length=160)
    field_key: str | None = Field(default=None, max_length=80)
    value_type: str = Field(default="text", max_length=24)
    is_must_check: bool = False
    compare_mode: str = Field(default="semantic", max_length=32)
    hide_when_empty: bool = True
    ai_extraction_hint: str = Field(default="", max_length=1000)


class RowPatchReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = None
    value_type: str | None = None
    is_must_check: bool | None = None
    compare_mode: str | None = None
    hide_when_empty: bool | None = None
    ai_extraction_hint: str | None = None
    is_active: bool | None = None


class ReorderReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ordered_ids: list[str] = Field(default_factory=list)


class StudioClauseReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_id: str | None = None
    insurer_slug: str | None = None
    code: str = Field(..., min_length=1, max_length=40)
    aliases: list[str] = Field(default_factory=list)
    title: str = Field(default="", max_length=200)
    charge_type: str = Field(default="chargeable", max_length=24)
    match_base_prefix: bool = False
    notes: str = Field(default="", max_length=2000)
    is_active: bool = True


class InsurerProfileReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=160)
    slug: str | None = Field(default=None, max_length=64)
    aliases: list[str] = Field(default_factory=list)
    producer_hints: list[str] = Field(default_factory=list)
    layout_notes: str = Field(default="", max_length=2000)
    is_active: bool = True


class LearnedPatternCreateReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    insurer_profile_id: str | None = None
    class_id: str | None = None
    producer_signature: str = Field(default="", max_length=160)
    pattern_type: str = Field(default="field_hint", max_length=32)
    field_key: str | None = Field(default=None, max_length=80)
    title: str = Field(..., min_length=1, max_length=180)
    instruction: str = Field(..., min_length=1, max_length=2000)
    sample_evidence: dict[str, Any] = Field(default_factory=dict)
    status: str = Field(default="approved", max_length=24)


class LearnedPatternStatusReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(..., min_length=1, max_length=24)


class CoachPatternReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback: str = Field(..., min_length=1, max_length=1500)


class CoachNewPatternReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback: str = Field(..., min_length=1, max_length=1500)
    insurer_profile_id: str | None = None
    class_id: str | None = None


class ClassFromSessionReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_name: str | None = Field(default=None, max_length=120)


@studio_router.get("/bootstrap")
def studio_bootstrap(db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return get_studio_bootstrap(db)


@studio_router.post("/seed")
def studio_seed_defaults(
    _admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    ensure_studio_seeded(db)
    return get_studio_bootstrap(db)


@studio_router.get("/classes")
def studio_list_classes(db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return {"classes": list_studio_classes(db)}


@studio_router.post("/classes")
def studio_create_class(payload: ClassCreateReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return create_insurance_class(db, **payload.model_dump())


@studio_router.patch("/classes/{class_id}")
def studio_update_class(class_id: str, payload: ClassPatchReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return update_insurance_class(db, class_id, payload.model_dump(exclude_unset=True))


@studio_router.delete("/classes/{class_id}")
def studio_delete_class(class_id: str, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_insurance_class(db, class_id)


@studio_router.post("/classes/{class_id}/sections")
def studio_create_section(class_id: str, payload: SectionCreateReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return create_template_section(db, class_id=class_id, **payload.model_dump())


@studio_router.patch("/sections/{section_id}")
def studio_update_section(section_id: str, payload: SectionPatchReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return update_template_section(db, section_id, payload.model_dump(exclude_unset=True))


@studio_router.delete("/sections/{section_id}")
def studio_delete_section(section_id: str, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_template_section(db, section_id)


@studio_router.post("/classes/{class_id}/sections/reorder")
def studio_reorder_sections(class_id: str, payload: ReorderReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return reorder_template_sections(db, class_id, payload.ordered_ids)


@studio_router.post("/sections/{section_id}/rows")
def studio_create_row(section_id: str, payload: RowCreateReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return create_template_row(db, section_id=section_id, **payload.model_dump())


@studio_router.patch("/rows/{row_id}")
def studio_update_row(row_id: str, payload: RowPatchReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return update_template_row(db, row_id, payload.model_dump(exclude_unset=True))


@studio_router.delete("/rows/{row_id}")
def studio_delete_row(row_id: str, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return delete_template_row(db, row_id)


@studio_router.post("/sections/{section_id}/rows/reorder")
def studio_reorder_rows(section_id: str, payload: ReorderReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    return reorder_template_rows(db, section_id, payload.ordered_ids)


@studio_router.post("/clause-rules")
def studio_create_clause(payload: StudioClauseReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    upsert_studio_clause_rule(db, **payload.model_dump())
    return get_studio_bootstrap(db)


@studio_router.put("/clause-rules/{rule_id}")
def studio_update_clause(rule_id: str, payload: StudioClauseReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    upsert_studio_clause_rule(db, rule_id=rule_id, **payload.model_dump())
    return get_studio_bootstrap(db)


@studio_router.delete("/clause-rules/{rule_id}")
def studio_delete_clause(rule_id: str, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    delete_studio_clause_rule(db, rule_id)
    return get_studio_bootstrap(db)


@studio_router.post("/insurer-profiles")
def studio_create_profile(payload: InsurerProfileReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    upsert_insurer_profile(db, **payload.model_dump())
    return get_studio_bootstrap(db)


@studio_router.put("/insurer-profiles/{profile_id}")
def studio_update_profile(profile_id: str, payload: InsurerProfileReq, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    upsert_insurer_profile(db, profile_id=profile_id, **payload.model_dump())
    return get_studio_bootstrap(db)


@studio_router.delete("/insurer-profiles/{profile_id}")
def studio_delete_profile(profile_id: str, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    delete_insurer_profile(db, profile_id)
    return get_studio_bootstrap(db)


@studio_router.post("/learned-patterns")
def studio_create_pattern(payload: LearnedPatternCreateReq, admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    create_learned_pattern(db, actor_email=admin.email, **payload.model_dump())
    return get_studio_bootstrap(db)


@studio_router.patch("/learned-patterns/{pattern_id}")
def studio_update_pattern_status(pattern_id: str, payload: LearnedPatternStatusReq, admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    update_learned_pattern_status(db, pattern_id, status=payload.status, actor_email=admin.email)
    return get_studio_bootstrap(db)


@studio_router.delete("/learned-patterns/{pattern_id}")
def studio_delete_pattern(pattern_id: str, _admin: Any = Depends(require_nonmotor_portal_admin), db: Session = Depends(get_nonmotor_db)) -> dict[str, Any]:
    delete_learned_pattern(db, pattern_id)
    return get_studio_bootstrap(db)


@studio_router.post("/learned-patterns/coach-new")
def studio_coach_new_pattern(
    payload: CoachNewPatternReq,
    admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return coach_new_learned_pattern(
        db,
        feedback=payload.feedback,
        insurer_profile_id=payload.insurer_profile_id,
        class_id=payload.class_id,
        actor_email=admin.email,
        actor_user_id=str(admin.id),
    )


@studio_router.post("/learned-patterns/{pattern_id}/coach")
def studio_coach_pattern(
    pattern_id: str,
    payload: CoachPatternReq,
    admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return coach_learned_pattern(
        db,
        pattern_id,
        feedback=payload.feedback,
        actor_email=admin.email,
        actor_user_id=str(admin.id),
    )


@studio_router.post("/classes/from-session/{session_id}")
def studio_create_class_from_session(
    session_id: str,
    payload: ClassFromSessionReq | None = None,
    admin: Any = Depends(require_nonmotor_portal_admin),
    db: Session = Depends(get_nonmotor_db),
) -> dict[str, Any]:
    return create_class_from_session(
        db,
        session_id,
        class_name=(payload.class_name if payload else None),
        actor_email=admin.email,
    )
