"""Isolated Non-Motor portal API router aggregator (`rl_nonmotor`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_nonmotor_portal_user
from app.api.routers.common import DecimalNumberAPIRoute
from app.non_motor.routers import (
    clients_router,
    copilot_router,
    intake_router,
    ledger_router,
    sessions_router,
    settings_router,
    studio_router,
    trash_router,
)

router = APIRouter(
    prefix="/non-motor",
    tags=["non-motor"],
    route_class=DecimalNumberAPIRoute,
    dependencies=[Depends(require_nonmotor_portal_user)],
)

router.include_router(ledger_router)
router.include_router(sessions_router)
router.include_router(clients_router)
router.include_router(intake_router)
router.include_router(trash_router)
router.include_router(settings_router)
router.include_router(studio_router)
router.include_router(copilot_router)
