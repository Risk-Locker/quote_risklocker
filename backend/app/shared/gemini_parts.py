"""Pure helpers for extracting non-thought text and JSON objects from Gemini responses."""

from __future__ import annotations

import json
import re
from typing import Any


def extract_non_thought_text(payload: dict[str, Any]) -> str:
    """Concatenate only non-thought Gemini text parts so internal thoughts never leak."""
    if not isinstance(payload, dict):
        return ""
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    content = first.get("content") if isinstance(first.get("content"), dict) else {}
    parts = content.get("parts") or []
    return "".join(
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought")
    ).strip()


def extract_json_object(payload: dict[str, Any]) -> dict[str, Any]:
    """Parse a JSON object from Gemini response text, returning `{}` if absent or invalid."""
    raw_text = extract_non_thought_text(payload)
    if not raw_text:
        return {}
    if raw_text.startswith("```"):
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text, flags=re.IGNORECASE)
        raw_text = re.sub(r"\s*```$", "", raw_text).strip()
    try:
        parsed = json.loads(raw_text)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        if not match:
            return {}
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
