"""Pure text normalization and word-level diff tokenization helpers."""

from __future__ import annotations

from difflib import SequenceMatcher
import re
from typing import Any

_DASH_RE = re.compile(r"[−–—‐‑‒―]")
_WORD_OR_SPACE_RE = re.compile(r"\S+|\s+")


def strip_nul_bytes(value: Any) -> Any:
    """Recursively strip NUL (0x00) bytes from strings, lists, tuples, and dicts for PostgreSQL safety."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [strip_nul_bytes(v) for v in value]
    if isinstance(value, tuple):
        return tuple(strip_nul_bytes(v) for v in value)
    if isinstance(value, dict):
        return {strip_nul_bytes(k): strip_nul_bytes(v) for k, v in value.items()}
    return value


def normalize_whitespace(value: str | None) -> str:
    """Collapse consecutive whitespace and trim leading/trailing spaces."""
    raw = str(value or "").strip()
    return " ".join(raw.split()) if raw else ""


def normalize_identifier_dashes(value: str | None) -> str:
    """Normalize Unicode dashes to ASCII '-' and strip internal whitespace."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    return re.sub(r"\s+", "", _DASH_RE.sub("-", raw))


def tokenize_word_diff(text: str | None, baseline: str | None) -> list[dict[str, Any]]:
    """Return ordered diff tokens comparing `baseline` -> `text` (`equal` | `added` | `removed`)."""
    base_str = str(baseline or "")
    target_str = str(text or "")
    if not base_str and not target_str:
        return []

    base_tokens = _WORD_OR_SPACE_RE.findall(base_str)
    target_tokens = _WORD_OR_SPACE_RE.findall(target_str)
    matcher = SequenceMatcher(None, base_tokens, target_tokens, autojunk=False)
    diff_tokens: list[dict[str, Any]] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            chunk = "".join(target_tokens[j1:j2])
            if chunk:
                diff_tokens.append({"text": chunk, "kind": "equal"})
        elif tag in ("replace", "delete"):
            removed = "".join(base_tokens[i1:i2])
            if removed:
                diff_tokens.append({"text": removed, "kind": "removed"})
            if tag == "replace":
                added = "".join(target_tokens[j1:j2])
                if added:
                    diff_tokens.append({"text": added, "kind": "added"})
        elif tag == "insert":
            added = "".join(target_tokens[j1:j2])
            if added:
                diff_tokens.append({"text": added, "kind": "added"})

    return diff_tokens
