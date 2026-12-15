"""Non-Motor settings and chargeable-peril rule service package."""

from __future__ import annotations

from app.non_motor.settings.settings_service import (
    delete_clause_rule,
    get_nonmotor_settings_payload,
    update_nonmotor_setting,
    upsert_clause_rule,
)

__all__ = [
    "delete_clause_rule",
    "get_nonmotor_settings_payload",
    "update_nonmotor_setting",
    "upsert_clause_rule",
]
