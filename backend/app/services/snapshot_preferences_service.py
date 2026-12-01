"""Global comparison snapshot preferences, team profiles, and template registry service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import record_audit_event
from app.models.tables import AppSetting, User

SNAPSHOT_DEFAULT_SETTING_KEY = "comparison_snapshot_default"
SNAPSHOT_PROFILES_SETTING_KEY = "comparison_snapshot_profiles"
MAX_PROFILES_PER_TEMPLATE = 50
MAX_PROFILE_NAME_LENGTH = 60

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

TEMPLATE_VISIBILITY_DEFAULTS: dict[str, dict[str, bool]] = {
    "executive_v1": dict(DEFAULT_SNAPSHOT_VISIBILITY),
}


def _actor_name(user: User) -> str:
    return (user.name or "").strip() or user.email


def _validate_profile_name(raw_name: Any) -> str:
    if not isinstance(raw_name, str):
        raise ValueError("Profile name is required.")
    cleaned = " ".join(raw_name.strip().split())
    if not cleaned:
        raise ValueError("Profile name cannot be empty.")
    if len(cleaned) > MAX_PROFILE_NAME_LENGTH:
        raise ValueError(f"Profile name must be {MAX_PROFILE_NAME_LENGTH} characters or fewer.")
    return cleaned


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

    template_defaults = TEMPLATE_VISIBILITY_DEFAULTS.get(template_id, DEFAULT_SNAPSHOT_VISIBILITY)
    visibility = dict(template_defaults)
    raw_visibility = source.get("visibility")
    if isinstance(raw_visibility, dict):
        for key in template_defaults:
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


def _normalize_profile_entry(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    raw_id = raw.get("id")
    raw_name = raw.get("name")
    if not isinstance(raw_id, str) or not raw_id.strip():
        return None
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None

    normalized = normalize_snapshot_preferences(raw, strict_template=False)
    return {
        "id": raw_id.strip(),
        "template_id": normalized["template_id"],
        "name": raw_name.strip()[:MAX_PROFILE_NAME_LENGTH],
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "created_by_id": raw.get("created_by_id"),
        "created_by_name": raw.get("created_by_name"),
        "created_at": raw.get("created_at"),
        "updated_by_id": raw.get("updated_by_id"),
        "updated_by_name": raw.get("updated_by_name"),
        "updated_by_email": raw.get("updated_by_email"),
        "updated_at": raw.get("updated_at"),
    }


def _load_raw_profiles(db: Session) -> list[dict[str, Any]]:
    setting = db.get(AppSetting, SNAPSHOT_PROFILES_SETTING_KEY)
    if not setting or not isinstance(setting.value, dict):
        return []
    raw_list = setting.value.get("profiles")
    if not isinstance(raw_list, list):
        return []
    profiles: list[dict[str, Any]] = []
    for item in raw_list:
        normalized = _normalize_profile_entry(item)
        if normalized is not None:
            profiles.append(normalized)
    return profiles


def _persist_profiles(db: Session, profiles: list[dict[str, Any]]) -> AppSetting:
    stored_value = {"profiles": profiles}
    setting = db.get(AppSetting, SNAPSHOT_PROFILES_SETTING_KEY)
    if not setting:
        setting = AppSetting(key=SNAPSHOT_PROFILES_SETTING_KEY, value=stored_value)
        db.add(setting)
    else:
        setting.value = stored_value
        flag_modified(setting, "value")
    return setting


def _resolve_valid_active_profile_id(
    candidate: Any,
    profiles: list[dict[str, Any]],
    template_id: str,
) -> str | None:
    if not isinstance(candidate, str) or not candidate.strip():
        return None
    cleaned = candidate.strip()
    for profile in profiles:
        if profile["id"] == cleaned and profile["template_id"] == template_id:
            return cleaned
    return None


def _serialize_snapshot_preferences(
    normalized: dict[str, Any],
    *,
    is_customized: bool,
    meta: dict[str, Any] | None = None,
    profiles: list[dict[str, Any]] | None = None,
    active_profile_id: str | None = None,
) -> dict[str, Any]:
    source_meta = meta if isinstance(meta, dict) else {}
    return {
        "template_id": normalized["template_id"],
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "active_profile_id": active_profile_id,
        "profiles": list(profiles or []),
        "is_customized": is_customized,
        "updated_by_id": source_meta.get("updated_by_id"),
        "updated_by_name": source_meta.get("updated_by_name"),
        "updated_by_email": source_meta.get("updated_by_email"),
        "updated_at": source_meta.get("updated_at"),
        "templates": list(SNAPSHOT_TEMPLATES),
    }


def get_global_snapshot_preferences(db: Session) -> dict[str, Any]:
    """Read the globally shared team default snapshot preferences and profiles without mutating DB."""
    profiles = _load_raw_profiles(db)
    setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if not setting or not isinstance(setting.value, dict):
        return _serialize_snapshot_preferences(
            normalize_snapshot_preferences(None),
            is_customized=False,
            profiles=profiles,
            active_profile_id=None,
        )

    normalized = normalize_snapshot_preferences(setting.value, strict_template=False)
    active_profile_id = _resolve_valid_active_profile_id(
        setting.value.get("active_profile_id"),
        profiles,
        normalized["template_id"],
    )
    return _serialize_snapshot_preferences(
        normalized,
        is_customized=True,
        meta=setting.value,
        profiles=profiles,
        active_profile_id=active_profile_id,
    )


def save_global_snapshot_preferences(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Persist the globally shared team default snapshot preferences with actor attribution."""
    normalized = normalize_snapshot_preferences(payload, strict_template=True)
    profiles = _load_raw_profiles(db)
    active_profile_id = _resolve_valid_active_profile_id(
        payload.get("active_profile_id"),
        profiles,
        normalized["template_id"],
    )
    actor_name = _actor_name(user)
    updated_at = datetime.now(timezone.utc).isoformat()

    stored_value: dict[str, Any] = {
        "template_id": normalized["template_id"],
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "active_profile_id": active_profile_id,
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
            "active_profile_id": active_profile_id,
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
        profiles=profiles,
        active_profile_id=active_profile_id,
    )


def create_snapshot_profile(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Create a team-shared snapshot customization profile scoped to a template."""
    name = _validate_profile_name(payload.get("name"))
    normalized = normalize_snapshot_preferences(payload, strict_template=True)
    template_id = normalized["template_id"]

    profiles = _load_raw_profiles(db)
    same_template = [p for p in profiles if p["template_id"] == template_id]
    if len(same_template) >= MAX_PROFILES_PER_TEMPLATE:
        raise ValueError(
            f"Maximum of {MAX_PROFILES_PER_TEMPLATE} profiles allowed per template."
        )
    if any(p["name"].casefold() == name.casefold() for p in same_template):
        raise ValueError(f"A profile named '{name}' already exists for this template.")

    actor_name = _actor_name(user)
    now_iso = datetime.now(timezone.utc).isoformat()
    profile_id = str(uuid.uuid4())
    new_profile: dict[str, Any] = {
        "id": profile_id,
        "template_id": template_id,
        "name": name,
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "created_by_id": str(user.id),
        "created_by_name": actor_name,
        "created_at": now_iso,
        "updated_by_id": str(user.id),
        "updated_by_name": actor_name,
        "updated_by_email": user.email,
        "updated_at": now_iso,
    }

    profiles.append(new_profile)
    _persist_profiles(db, profiles)

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_profile.create",
        entity_type="snapshot_profile",
        entity_id=profile_id,
        details={
            "template_id": template_id,
            "name": name,
            "hidden_sections": [k for k, visible in normalized["visibility"].items() if not visible],
            "hidden_addons": sorted(normalized["hidden_addons"].keys()),
        },
    )

    db.commit()
    return {**get_global_snapshot_preferences(db), "profile": new_profile}


def update_snapshot_profile(
    db: Session,
    user: User,
    profile_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Update an existing team-shared snapshot profile's name and/or toggles."""
    profiles = _load_raw_profiles(db)
    target_idx = next((idx for idx, p in enumerate(profiles) if p["id"] == profile_id), None)
    if target_idx is None:
        raise KeyError(f"Snapshot profile not found: {profile_id}")

    existing = profiles[target_idx]
    template_id = existing["template_id"]

    next_name = existing["name"]
    if "name" in payload and payload["name"] is not None:
        candidate_name = _validate_profile_name(payload["name"])
        if any(
            idx != target_idx
            and p["template_id"] == template_id
            and p["name"].casefold() == candidate_name.casefold()
            for idx, p in enumerate(profiles)
        ):
            raise ValueError(
                f"A profile named '{candidate_name}' already exists for this template."
            )
        next_name = candidate_name

    next_visibility = existing["visibility"]
    next_hidden_addons = existing["hidden_addons"]
    if "visibility" in payload or "hidden_addons" in payload:
        normalized = normalize_snapshot_preferences(
            {
                "template_id": template_id,
                "visibility": (
                    payload["visibility"]
                    if payload.get("visibility") is not None
                    else existing["visibility"]
                ),
                "hidden_addons": (
                    payload["hidden_addons"]
                    if payload.get("hidden_addons") is not None
                    else existing["hidden_addons"]
                ),
            },
            strict_template=True,
        )
        next_visibility = normalized["visibility"]
        next_hidden_addons = normalized["hidden_addons"]

    actor_name = _actor_name(user)
    now_iso = datetime.now(timezone.utc).isoformat()
    updated_profile: dict[str, Any] = {
        **existing,
        "name": next_name,
        "visibility": next_visibility,
        "hidden_addons": next_hidden_addons,
        "updated_by_id": str(user.id),
        "updated_by_name": actor_name,
        "updated_by_email": user.email,
        "updated_at": now_iso,
    }
    profiles[target_idx] = updated_profile
    _persist_profiles(db, profiles)

    # Keep Team Default synchronized if it is linked to this profile.
    default_setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if (
        default_setting
        and isinstance(default_setting.value, dict)
        and default_setting.value.get("active_profile_id") == profile_id
    ):
        updated_default = dict(default_setting.value)
        updated_default["visibility"] = next_visibility
        updated_default["hidden_addons"] = next_hidden_addons
        updated_default["updated_by_id"] = str(user.id)
        updated_default["updated_by_name"] = actor_name
        updated_default["updated_by_email"] = user.email
        updated_default["updated_at"] = now_iso
        default_setting.value = updated_default
        flag_modified(default_setting, "value")

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_profile.update",
        entity_type="snapshot_profile",
        entity_id=profile_id,
        details={
            "template_id": template_id,
            "name": next_name,
            "hidden_sections": [k for k, visible in next_visibility.items() if not visible],
            "hidden_addons": sorted(next_hidden_addons.keys()),
        },
    )

    db.commit()
    return {**get_global_snapshot_preferences(db), "profile": updated_profile}


def delete_snapshot_profile(
    db: Session,
    user: User,
    profile_id: str,
) -> dict[str, Any]:
    """Delete a team-shared snapshot profile and unlink Team Default if referenced."""
    profiles = _load_raw_profiles(db)
    target = next((p for p in profiles if p["id"] == profile_id), None)
    if target is None:
        raise KeyError(f"Snapshot profile not found: {profile_id}")

    remaining = [p for p in profiles if p["id"] != profile_id]
    _persist_profiles(db, remaining)

    default_setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if (
        default_setting
        and isinstance(default_setting.value, dict)
        and default_setting.value.get("active_profile_id") == profile_id
    ):
        updated_default = dict(default_setting.value)
        updated_default["active_profile_id"] = None
        default_setting.value = updated_default
        flag_modified(default_setting, "value")

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_profile.delete",
        entity_type="snapshot_profile",
        entity_id=profile_id,
        details={"template_id": target["template_id"], "name": target["name"]},
    )

    db.commit()
    return get_global_snapshot_preferences(db)
