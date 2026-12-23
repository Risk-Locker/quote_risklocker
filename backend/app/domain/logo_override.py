"""Validation and normalization helpers for per-quote insurer logo overrides."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.tables import BusinessAsset

MAX_LOGO_TEXT_LENGTH = 20
MAX_LOGO_LABEL_LENGTH = 80
ALLOWED_ASSET_SOURCES = frozenset({"studio", "upload"})


def normalize_logo_override(db: Session, raw: Any) -> dict[str, Any] | None:
    """Validate and normalize a per-quote insurer logo override payload.

    Accepted forms:
      - None or {"mode": "default"} -> None (use Studio/company default)
      - {"mode": "text", "text": "AIG"} -> {"mode": "text", "text": "AIG"}
      - {"mode": "asset", "asset_id": "<uuid>", "source": "studio"|"upload", "label": "..."}
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise AppError("Logo override must be an object or null.", 422)

    mode = str(raw.get("mode") or "default").strip().lower()
    if mode in {"", "default", "none"}:
        return None

    if mode == "text":
        raw_text = raw.get("text")
        if not isinstance(raw_text, str):
            raise AppError("Custom logo text must be a string.", 422)
        cleaned = " ".join(raw_text.strip().split())
        if not cleaned:
            return None
        if len(cleaned) > MAX_LOGO_TEXT_LENGTH:
            raise AppError(f"Custom logo text must be {MAX_LOGO_TEXT_LENGTH} characters or fewer.", 422)
        return {"mode": "text", "text": cleaned}

    if mode == "asset":
        raw_id = str(raw.get("asset_id") or "").strip()
        if not raw_id:
            raise AppError("A logo asset_id is required when mode is 'asset'.", 422)
        try:
            parsed_id = str(uuid.UUID(raw_id))
        except (ValueError, TypeError) as exc:
            raise AppError("Invalid logo asset_id.", 422) from exc
        asset = db.get(BusinessAsset, parsed_id)
        if asset is None or asset.status not in {"active", "unassigned"}:
            raise AppError("Selected logo asset was not found or is inactive.", 422)
        source = str(raw.get("source") or ("upload" if asset.asset_kind == "quote_custom_logo" else "studio")).strip().lower()
        if source not in ALLOWED_ASSET_SOURCES:
            source = "upload" if asset.asset_kind == "quote_custom_logo" else "studio"
        raw_label = raw.get("label")
        label = (
            " ".join(str(raw_label).strip().split())[:MAX_LOGO_LABEL_LENGTH]
            if raw_label is not None and str(raw_label).strip()
            else (asset.label or asset.original_filename)[:MAX_LOGO_LABEL_LENGTH]
        )
        return {
            "mode": "asset",
            "asset_id": str(asset.id),
            "source": source,
            "label": label,
        }

    raise AppError(f"Unsupported logo override mode: {mode!r}", 422)


def extract_logo_override_text(override: Any) -> str:
    """Return custom badge text when override is in text mode, else empty string."""
    if not isinstance(override, dict):
        return ""
    if str(override.get("mode") or "").strip().lower() != "text":
        return ""
    return " ".join(str(override.get("text") or "").strip().split())[:MAX_LOGO_TEXT_LENGTH]


def extract_logo_override_asset_id(override: Any) -> str:
    """Return asset UUID string when override is in asset mode, else empty string."""
    if not isinstance(override, dict):
        return ""
    if str(override.get("mode") or "").strip().lower() != "asset":
        return ""
    return str(override.get("asset_id") or "").strip()
