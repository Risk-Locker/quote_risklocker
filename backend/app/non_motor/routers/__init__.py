"""Domain-split HTTP routers for the isolated Non-Motor portal (`rl_nonmotor`)."""

from __future__ import annotations

from app.non_motor.routers.clients_router import clients_router
from app.non_motor.routers.copilot_router import copilot_router
from app.non_motor.routers.intake_router import intake_router
from app.non_motor.routers.ledger_router import ledger_router
from app.non_motor.routers.sessions_router import sessions_router
from app.non_motor.routers.settings_router import settings_router
from app.non_motor.routers.studio_router import studio_router
from app.non_motor.routers.trash_router import trash_router

__all__ = [
    "clients_router",
    "copilot_router",
    "intake_router",
    "ledger_router",
    "sessions_router",
    "settings_router",
    "studio_router",
    "trash_router",
]
