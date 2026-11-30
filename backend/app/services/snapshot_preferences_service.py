"""Global comparison snapshot preferences and template registry service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import record_audit_event
from app.models.tables import AppSetting, User

SNAPSHOT_DEFAULT_SETTING_KEY = "comparison_snapshot_default"

SNAPSHOT_TEMPLATES: list[dict[str, str]] = [
    {
        "id": "executive_v1",
        "name": "Executive Standard",
        "description": "Landscape comparison grid with inline valuation and configurable coverage rows.",
    }
]

VALID_TEMPLATE_IDS: set[str] = {tpl["id"] for tpl in SNAPSHOT_TEMPLATES}
DEFAULT_TEMPLATE_ID = "executive_v1"

DEFAULT_SNAPSHOT_VISIBILITY: dict[str, bool] = {
    # Header & customer metadata
    "customer_name": True,
    "vehicle_no": True,
    "vehicle_summary": True,
    "roadtax_runner_fee": True,
    "discounts": True,
    "coverage_period": True,
    "contact_qr": True,
    # Card header & pricing box
    "insurer_logo": True,
    "rank_badge": True,
    "quote_ref": True,
    "insurer_name": True,
    "sum_insured": True,
    "valuation_badge": True,
    "payable_sublabel": True,
    # Coverage specification rows (1..7)
    "towing": True,
    "ncd": True,
    "windscreen": True,
    "flood_perils": True,
    "betterment_waiver": True,
    "llp": True,
    "llop": True,
    # Footer & branding
    "tagline": True,
    "footer_banner": True,
}


def normalize_snapshot_preferences(
    raw: dict[str, Any] | None,
    *,
    strict_template: bool = False,
) -> dict[str, Any]:
    """Validate and normalize snapshot template_id, visibility flags, and hidden_addons."""
    source = raw if isinstance(raw, dict) else {}

    raw_template = source.get("template_id")
    if isinstance(raw_template, str) and raw_template.strip() in VALID_TEMPLATE_IDS:
        template_id = raw_template.strip()
    elif strict_template and raw_template is not None:
        raise ValueError(f"Unsupported snapshot template_id: {raw_template!r}")
    else:
        template_id = DEFAULT_TEMPLATE_ID

    visibility = dict(DEFAULT_SNAPSHOT_VISIBILITY)
    raw_visibility = source.get("visibility")
    if isinstance(raw_visibility, dict):
        for key in DEFAULT_SNAPSHOT_VISIBILITY:
            if key in raw_visibility and isinstance(raw_visibility[key], bool):
                visibility[key] = raw_visibility[key]

    hidden_addons: dict[str, bool] = {}
    raw_hidden_addons = source.get("hidden_addons")
    if isinstance(raw_hidden_addons, dict):
        for raw_key, raw_val in raw_hidden_addons.items():
            if not isinstance(raw_key, str):
                continue
            cleaned_key = raw_key.strip()[:64]
            if cleaned_key and bool(raw_val):
                hidden_addons[cleaned_key] = True

    return {
        "template_id": template_id,
        "visibility": visibility,
        "hidden_addons": hidden_addons,
    }


def _serialize_snapshot_preferences(
    normalized: dict[str, Any],
    *,
    is_customized: bool,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source_meta = meta if isinstance(meta, dict) else {}
    return {
        "template_id": normalized["template_id"],
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "is_customized": is_customized,
        "updated_by_id": source_meta.get("updated_by_id"),
        "updated_by_name": source_meta.get("updated_by_name"),
        "updated_by_email": source_meta.get("updated_by_email"),
        "updated_at": source_meta.get("updated_at"),
        "templates": list(SNAPSHOT_TEMPLATES),
    }


def get_global_snapshot_preferences(db: Session) -> dict[str, Any]:
    """Read the globally shared team default snapshot preferences without mutating DB."""
    setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if not setting or not isinstance(setting.value, dict):
        return _serialize_snapshot_preferences(
            normalize_snapshot_preferences(None),
            is_customized=False,
        )

    normalized = normalize_snapshot_preferences(setting.value, strict_template=False)
    return _serialize_snapshot_preferences(
        normalized,
        is_customized=True,
        meta=setting.value,
    )


def save_global_snapshot_preferences(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Persist the globally shared team default snapshot preferences with actor attribution."""
    normalized = normalize_snapshot_preferences(payload, strict_template=True)
    actor_name = (user.name or "").strip() or user.email
    updated_at = datetime.now(timezone.utc).isoformat()

    stored_value: dict[str, Any] = {
        "template_id": normalized["template_id"],
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "updated_by_id": str(user.id),
        "updated_by_name": actor_name,
        "updated_by_email": user.email,
        "updated_at": updated_at,
    }

    setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if not setting:
        setting = AppSetting(key=SNAPSHOT_DEFAULT_SETTING_KEY, value=stored_value)
        db.add(setting)
    else:
        setting.value = stored_value
        flag_modified(setting, "value")

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_preferences.update",
        entity_type="app_setting",
        entity_id=SNAPSHOT_DEFAULT_SETTING_KEY,
        details={
            "template_id": normalized["template_id"],
            "hidden_sections": [k for k, visible in normalized["visibility"].items() if not visible],
            "hidden_addons": sorted(normalized["hidden_addons"].keys()),
        },
    )

    db.commit()
    db.refresh(setting)

    return _serialize_snapshot_preferences(
        normalized,
        is_customized=True,
        meta=setting.value,
    )
