"""Non-Motor Settings & Chargeable Peril Rules CRUD (`rl_nonmotor`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.non_motor.extraction import get_non_motor_ai_status, normalize_clause_code
from app.non_motor.ledger.benchmarks import load_clause_rules, load_nm_settings
from app.non_motor.models import (
    VALID_CHARGE_TYPES,
    NonMotorClauseRule,
    NonMotorSetting,
    utcnow,
)

_SUPPORTED_SETTING_KEYS = ("renewal_thresholds", "must_check_policy")


def get_nonmotor_settings_payload(db: Session) -> dict[str, Any]:
    """Return Non-Motor settings, chargeable-peril rules, and AI reserve status."""
    return {
        "settings": load_nm_settings(db),
        "clause_rules": load_clause_rules(db),
        "ai_engine": get_non_motor_ai_status(),
    }


def update_nonmotor_setting(
    db: Session,
    *,
    key: str,
    value: dict[str, Any],
    actor_email: str | None,
) -> dict[str, Any]:
    """Create or update a supported Non-Motor configuration key."""
    clean_key = (key or "").strip()
    if clean_key not in _SUPPORTED_SETTING_KEYS:
        raise AppError("Unsupported Non-Motor setting key.", 400)
    row = db.get(NonMotorSetting, clean_key)
    if row is None:
        db.add(NonMotorSetting(key=clean_key, value=value, updated_by_email=actor_email))
    else:
        row.value = value
        row.updated_by_email = actor_email
        row.updated_at = utcnow()
        flag_modified(row, "value")
    db.commit()
    return get_nonmotor_settings_payload(db)


def _validate_clause_rule_inputs(
    code: str,
    aliases: list[str] | None,
    charge_type: str,
) -> tuple[str, str, str, list[str]]:
    clean_code = (code or "").strip().upper()[:40]
    norm_code = normalize_clause_code(clean_code)
    if not clean_code or not norm_code:
        raise AppError("Clause/Peril code is required.", 400)
    clean_type = (charge_type or "chargeable").strip().lower()
    if clean_type not in VALID_CHARGE_TYPES:
        raise AppError("Invalid charge_type.", 400)
    clean_aliases = [normalize_clause_code(a) for a in (aliases or []) if normalize_clause_code(a)]
    return clean_code, norm_code, clean_type, clean_aliases


def upsert_clause_rule(
    db: Session,
    *,
    rule_id: str | None = None,
    code: str,
    aliases: list[str] | None = None,
    title: str = "",
    charge_type: str = "chargeable",
    match_base_prefix: bool = False,
    notes: str = "",
    is_active: bool = True,
) -> dict[str, Any]:
    """Create or update a Non-Motor chargeable peril or clause rule."""
    clean_code, norm_code, clean_type, clean_aliases = _validate_clause_rule_inputs(code, aliases, charge_type)
    row: NonMotorClauseRule | None = db.get(NonMotorClauseRule, rule_id) if rule_id else None
    if row is None and not rule_id:
        row = db.scalar(select(NonMotorClauseRule).where(NonMotorClauseRule.normalized_code == norm_code))
    if row is None:
        db.add(
            NonMotorClauseRule(
                code=clean_code,
                normalized_code=norm_code,
                aliases=clean_aliases,
                title=title.strip()[:200],
                charge_type=clean_type,
                match_base_prefix=bool(match_base_prefix),
                notes=notes.strip(),
                is_active=bool(is_active),
            )
        )
    else:
        row.code = clean_code
        row.normalized_code = norm_code
        row.aliases = clean_aliases
        row.title = title.strip()[:200]
        row.charge_type = clean_type
        row.match_base_prefix = bool(match_base_prefix)
        row.notes = notes.strip()
        row.is_active = bool(is_active)
        row.updated_at = utcnow()
        flag_modified(row, "aliases")
    db.commit()
    return get_nonmotor_settings_payload(db)


def delete_clause_rule(db: Session, rule_id: str) -> dict[str, Any]:
    """Hard-delete a custom Non-Motor clause/peril rule."""
    row = db.get(NonMotorClauseRule, rule_id)
    if row is None:
        raise AppError("Clause rule not found.", 404)
    db.delete(row)
    db.commit()
    return get_nonmotor_settings_payload(db)
