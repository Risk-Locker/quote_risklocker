"""Global comparison snapshot preferences, team profiles, and template registry service."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import record_audit_event
from app.models.tables import AppSetting, User

SNAPSHOT_DEFAULT_SETTING_KEY = "comparison_snapshot_default"
SNAPSHOT_PROFILES_SETTING_KEY = "comparison_snapshot_profiles"
SNAPSHOT_BETTERMENT_VERSIONS_SETTING_KEY = "comparison_snapshot_betterment_versions"
MAX_PROFILES_PER_TEMPLATE = 50
MAX_PROFILE_NAME_LENGTH = 60

BETTERMENT_NOTE_CASES: tuple[str, ...] = ("waived", "copay", "not_covered")
MAX_BETTERMENT_VERSIONS_PER_CASE = 20
MAX_BETTERMENT_VERSION_LABEL_LENGTH = 50
MAX_BETTERMENT_NOTE_TEXT_LENGTH = 220

DEFAULT_BETTERMENT_NOTE_VERSIONS: dict[str, list[dict[str, Any]]] = {
    "waived": [
        {
            "id": "builtin_waived_v1",
            "label": "Standard Yes",
            "text": "Replacement with brand-new original parts without paying extra from own pocket.",
            "is_builtin": True,
        }
    ],
    "copay": [
        {
            "id": "builtin_copay_pct",
            "label": "Standard No",
            "text": "Betterment applies when replacing with brand-new original parts (percentage determined at claim).",
            "is_builtin": True,
        },
    ],
    "not_covered": [
        {
            "id": "builtin_not_covered_full",
            "label": "Not Applicable",
            "text": "Not applicable for this vehicle or coverage type.",
            "is_builtin": True,
        }
    ],
}

DEFAULT_BETTERMENT_NOTES: dict[str, Any] = {
    "waived": DEFAULT_BETTERMENT_NOTE_VERSIONS["waived"][0]["text"],
    "copay": DEFAULT_BETTERMENT_NOTE_VERSIONS["copay"][0]["text"],
    "not_covered": DEFAULT_BETTERMENT_NOTE_VERSIONS["not_covered"][0]["text"],
    "selected_version_ids": {
        "waived": DEFAULT_BETTERMENT_NOTE_VERSIONS["waived"][0]["id"],
        "copay": DEFAULT_BETTERMENT_NOTE_VERSIONS["copay"][0]["id"],
        "not_covered": DEFAULT_BETTERMENT_NOTE_VERSIONS["not_covered"][0]["id"],
    },
}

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
    "betterment_waiver_note": True,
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


def _uuid_or_none(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError):
        return None


def _validate_profile_name(raw_name: Any) -> str:
    if not isinstance(raw_name, str):
        raise ValueError("Profile name is required.")
    cleaned = " ".join(raw_name.strip().split())
    if not cleaned:
        raise ValueError("Profile name cannot be empty.")
    if len(cleaned) > MAX_PROFILE_NAME_LENGTH:
        raise ValueError(f"Profile name must be {MAX_PROFILE_NAME_LENGTH} characters or fewer.")
    return cleaned


def _validate_betterment_case(raw_case: Any) -> str:
    if not isinstance(raw_case, str) or raw_case.strip() not in BETTERMENT_NOTE_CASES:
        raise ValueError(f"Unsupported betterment note case: {raw_case!r}")
    return raw_case.strip()


def _validate_version_label(raw_label: Any) -> str:
    if not isinstance(raw_label, str):
        raise ValueError("Version label is required.")
    cleaned = " ".join(raw_label.strip().split())
    if not cleaned:
        raise ValueError("Version label cannot be empty.")
    if len(cleaned) > MAX_BETTERMENT_VERSION_LABEL_LENGTH:
        raise ValueError(
            f"Version label must be {MAX_BETTERMENT_VERSION_LABEL_LENGTH} characters or fewer."
        )
    return cleaned


def _clean_note_text(raw: Any, fallback: str) -> str:
    if isinstance(raw, str):
        cleaned = " ".join(raw.strip().split())
        return cleaned[:MAX_BETTERMENT_NOTE_TEXT_LENGTH]
    return fallback


def normalize_betterment_notes(raw: Any) -> dict[str, Any]:
    """Validate and normalize per-case betterment note texts and selected version IDs."""
    source = raw if isinstance(raw, dict) else {}
    raw_selected = source.get("selected_version_ids")
    selected_source = raw_selected if isinstance(raw_selected, dict) else {}
    default_selected = DEFAULT_BETTERMENT_NOTES["selected_version_ids"]

    selected_version_ids: dict[str, str | None] = {}
    for case_key in BETTERMENT_NOTE_CASES:
        if case_key in selected_source:
            candidate = selected_source.get(case_key)
            if isinstance(candidate, str) and candidate.strip():
                selected_version_ids[case_key] = candidate.strip()[:80]
            else:
                selected_version_ids[case_key] = None
        else:
            selected_version_ids[case_key] = default_selected[case_key]

    copay_text = _clean_note_text(source.get("copay"), DEFAULT_BETTERMENT_NOTES["copay"])
    if "{rate}" in copay_text or copay_text == "Need to pay full cost to replace brand new original parts.":
        copay_text = DEFAULT_BETTERMENT_NOTES["copay"]
    if selected_version_ids.get("copay") == "builtin_copay_full":
        selected_version_ids["copay"] = "builtin_copay_pct"

    not_covered_text = _clean_note_text(source.get("not_covered"), DEFAULT_BETTERMENT_NOTES["not_covered"])
    if not_covered_text == "Need to pay full cost to replace brand new original parts.":
        not_covered_text = DEFAULT_BETTERMENT_NOTES["not_covered"]

    return {
        "waived": _clean_note_text(source.get("waived"), DEFAULT_BETTERMENT_NOTES["waived"]),
        "copay": copay_text,
        "not_covered": not_covered_text,
        "selected_version_ids": selected_version_ids,
    }


def _normalize_version_entry(raw: Any, case_key: str) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    raw_id = raw.get("id")
    raw_label = raw.get("label")
    if not isinstance(raw_id, str) or not raw_id.strip():
        return None
    if not isinstance(raw_label, str) or not raw_label.strip():
        return None
    return {
        "id": raw_id.strip()[:80],
        "label": " ".join(raw_label.strip().split())[:MAX_BETTERMENT_VERSION_LABEL_LENGTH],
        "text": _clean_note_text(raw.get("text"), DEFAULT_BETTERMENT_NOTES[case_key]),
        "is_builtin": bool(raw.get("is_builtin", False)),
        "created_by_name": raw.get("created_by_name"),
        "updated_by_name": raw.get("updated_by_name"),
        "updated_at": raw.get("updated_at"),
    }


def _load_betterment_note_versions(db: Session) -> dict[str, list[dict[str, Any]]]:
    """Load team-shared per-case betterment wording versions without mutating DB."""
    setting = db.get(AppSetting, SNAPSHOT_BETTERMENT_VERSIONS_SETTING_KEY)
    raw_value = setting.value if setting and isinstance(setting.value, dict) else {}

    versions: dict[str, list[dict[str, Any]]] = {}
    for case_key in BETTERMENT_NOTE_CASES:
        raw_list = raw_value.get(case_key)
        parsed: list[dict[str, Any]] = []
        if isinstance(raw_list, list):
            for item in raw_list:
                norm = _normalize_version_entry(item, case_key)
                if norm is not None:
                    if case_key == "copay" and norm["id"] == "builtin_copay_full":
                        continue
                    parsed.append(norm)
        versions[case_key] = parsed if parsed else deepcopy(DEFAULT_BETTERMENT_NOTE_VERSIONS[case_key])
    return versions


def _persist_betterment_note_versions(
    db: Session,
    versions: dict[str, list[dict[str, Any]]],
) -> AppSetting:
    setting = db.get(AppSetting, SNAPSHOT_BETTERMENT_VERSIONS_SETTING_KEY)
    if not setting:
        setting = AppSetting(key=SNAPSHOT_BETTERMENT_VERSIONS_SETTING_KEY, value=versions)
        db.add(setting)
    else:
        setting.value = versions
        flag_modified(setting, "value")
    return setting


def normalize_snapshot_preferences(
    raw: dict[str, Any] | None,
    *,
    strict_template: bool = False,
) -> dict[str, Any]:
    """Validate and normalize snapshot template_id, visibility flags, hidden_addons, and betterment_notes."""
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
        "betterment_notes": normalize_betterment_notes(source.get("betterment_notes")),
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
        "betterment_notes": normalized["betterment_notes"],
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
    betterment_note_versions: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    source_meta = meta if isinstance(meta, dict) else {}
    return {
        "template_id": normalized["template_id"],
        "visibility": normalized["visibility"],
        "hidden_addons": normalized["hidden_addons"],
        "betterment_notes": normalized["betterment_notes"],
        "betterment_note_versions": (
            betterment_note_versions
            if betterment_note_versions is not None
            else deepcopy(DEFAULT_BETTERMENT_NOTE_VERSIONS)
        ),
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
    versions = _load_betterment_note_versions(db)
    setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if not setting or not isinstance(setting.value, dict):
        return _serialize_snapshot_preferences(
            normalize_snapshot_preferences(None),
            is_customized=False,
            profiles=profiles,
            active_profile_id=None,
            betterment_note_versions=versions,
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
        betterment_note_versions=versions,
    )


def save_global_snapshot_preferences(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Persist the globally shared team default snapshot preferences with actor attribution."""
    normalized = normalize_snapshot_preferences(payload, strict_template=True)
    profiles = _load_raw_profiles(db)
    versions = _load_betterment_note_versions(db)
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
        "betterment_notes": normalized["betterment_notes"],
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
        entity_id=None,
        details={
            "setting_key": SNAPSHOT_DEFAULT_SETTING_KEY,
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
        betterment_note_versions=versions,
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
        "betterment_notes": normalized["betterment_notes"],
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
    """Update an existing team-shared snapshot profile's name, toggles, and betterment notes."""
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
    next_betterment_notes = existing.get("betterment_notes") or normalize_betterment_notes(None)
    if "visibility" in payload or "hidden_addons" in payload or "betterment_notes" in payload:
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
                "betterment_notes": (
                    payload["betterment_notes"]
                    if payload.get("betterment_notes") is not None
                    else next_betterment_notes
                ),
            },
            strict_template=True,
        )
        next_visibility = normalized["visibility"]
        next_hidden_addons = normalized["hidden_addons"]
        next_betterment_notes = normalized["betterment_notes"]

    actor_name = _actor_name(user)
    now_iso = datetime.now(timezone.utc).isoformat()
    updated_profile: dict[str, Any] = {
        **existing,
        "name": next_name,
        "visibility": next_visibility,
        "hidden_addons": next_hidden_addons,
        "betterment_notes": next_betterment_notes,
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
        updated_default["betterment_notes"] = next_betterment_notes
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


def create_betterment_note_version(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Create a new team-shared wording version for a specific betterment waiver case."""
    case_key = _validate_betterment_case(payload.get("case_key"))
    label = _validate_version_label(payload.get("label"))
    text = _clean_note_text(payload.get("text"), "")

    versions = _load_betterment_note_versions(db)
    case_versions = versions[case_key]
    if len(case_versions) >= MAX_BETTERMENT_VERSIONS_PER_CASE:
        raise ValueError(
            f"Maximum of {MAX_BETTERMENT_VERSIONS_PER_CASE} wording versions allowed per case."
        )
    if any(v["label"].casefold() == label.casefold() for v in case_versions):
        raise ValueError(f"A wording version named '{label}' already exists for this case.")

    actor_name = _actor_name(user)
    now_iso = datetime.now(timezone.utc).isoformat()
    version_id = str(uuid.uuid4())
    new_version: dict[str, Any] = {
        "id": version_id,
        "label": label,
        "text": text,
        "is_builtin": False,
        "created_by_name": actor_name,
        "updated_by_name": actor_name,
        "updated_at": now_iso,
    }
    case_versions.append(new_version)
    _persist_betterment_note_versions(db, versions)

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_betterment_version.create",
        entity_type="snapshot_betterment_version",
        entity_id=_uuid_or_none(version_id),
        details={"case_key": case_key, "version_id": version_id, "label": label},
    )

    db.commit()
    return {**get_global_snapshot_preferences(db), "version": new_version}


def update_betterment_note_version(
    db: Session,
    user: User,
    case_key_raw: str,
    version_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Update label and/or text of an existing team-shared betterment wording version."""
    case_key = _validate_betterment_case(case_key_raw)
    versions = _load_betterment_note_versions(db)
    case_versions = versions[case_key]
    target_idx = next((idx for idx, v in enumerate(case_versions) if v["id"] == version_id), None)
    if target_idx is None:
        raise KeyError(f"Betterment wording version not found: {version_id}")

    existing = case_versions[target_idx]
    next_label = existing["label"]
    if "label" in payload and payload["label"] is not None:
        candidate = _validate_version_label(payload["label"])
        if any(
            idx != target_idx and v["label"].casefold() == candidate.casefold()
            for idx, v in enumerate(case_versions)
        ):
            raise ValueError(f"A wording version named '{candidate}' already exists for this case.")
        next_label = candidate

    next_text = existing["text"]
    if "text" in payload and payload["text"] is not None:
        next_text = _clean_note_text(payload["text"], existing["text"])

    actor_name = _actor_name(user)
    now_iso = datetime.now(timezone.utc).isoformat()
    updated_version: dict[str, Any] = {
        **existing,
        "label": next_label,
        "text": next_text,
        "updated_by_name": actor_name,
        "updated_at": now_iso,
    }
    case_versions[target_idx] = updated_version
    _persist_betterment_note_versions(db, versions)

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_betterment_version.update",
        entity_type="snapshot_betterment_version",
        entity_id=_uuid_or_none(version_id),
        details={"case_key": case_key, "version_id": version_id, "label": next_label},
    )

    db.commit()
    return {**get_global_snapshot_preferences(db), "version": updated_version}


def delete_betterment_note_version(
    db: Session,
    user: User,
    case_key_raw: str,
    version_id: str,
) -> dict[str, Any]:
    """Delete a team-shared betterment wording version (preserving at least 1 version per case)."""
    case_key = _validate_betterment_case(case_key_raw)
    versions = _load_betterment_note_versions(db)
    case_versions = versions[case_key]
    target = next((v for v in case_versions if v["id"] == version_id), None)
    if target is None:
        raise KeyError(f"Betterment wording version not found: {version_id}")
    if len(case_versions) <= 1:
        raise ValueError("Cannot delete the last remaining wording version for this case.")

    versions[case_key] = [v for v in case_versions if v["id"] != version_id]
    _persist_betterment_note_versions(db, versions)

    # Clear dangling selected_version_ids references while keeping resolved note text intact.
    default_setting = db.get(AppSetting, SNAPSHOT_DEFAULT_SETTING_KEY)
    if default_setting and isinstance(default_setting.value, dict):
        notes = default_setting.value.get("betterment_notes")
        if isinstance(notes, dict):
            sel_ids = notes.get("selected_version_ids")
            if isinstance(sel_ids, dict) and sel_ids.get(case_key) == version_id:
                updated_default = deepcopy(default_setting.value)
                updated_default["betterment_notes"]["selected_version_ids"][case_key] = None
                default_setting.value = updated_default
                flag_modified(default_setting, "value")

    profiles = _load_raw_profiles(db)
    profiles_changed = False
    for profile in profiles:
        sel_ids = (profile.get("betterment_notes") or {}).get("selected_version_ids")
        if isinstance(sel_ids, dict) and sel_ids.get(case_key) == version_id:
            sel_ids[case_key] = None
            profiles_changed = True
    if profiles_changed:
        _persist_profiles(db, profiles)

    record_audit_event(
        db,
        actor_id=str(user.id),
        action="comparison.snapshot_betterment_version.delete",
        entity_type="snapshot_betterment_version",
        entity_id=_uuid_or_none(version_id),
        details={"case_key": case_key, "version_id": version_id, "label": target["label"]},
    )

    db.commit()
    return get_global_snapshot_preferences(db)
