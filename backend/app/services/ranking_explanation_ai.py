"""Optional batched Gemini copywriter & fingerprint cache for comparative ranking explanations.

Layer 1 (`winner_ranking_rules.py`) always computes verified comparative facts and
deterministic plain-English explanations in `Decimal` precision. When the user triggers
`Re-rank`, this module sends at most one batched Gemini Flash-Lite request containing
only those pre-verified facts (never raw math) to polish prose, strictly validates every
output against hallucinated RM numbers or forbidden fields, and caches by `(entry_id, fingerprint)`.
"""

from __future__ import annotations

from collections import OrderedDict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import logging
import re
import threading
from typing import Any

import httpx

from app.core.config import get_settings, resolve_active_gemini_model
from app.services.gemini_account_service import GeminiAccountManager, get_key_pool

logger = logging.getLogger(__name__)

_CACHE_MAX = 500
_CACHE_LOCK = threading.Lock()
_AI_EXPLANATION_CACHE: OrderedDict[tuple[str, str], str] = OrderedDict()

_RM_RE = re.compile(r"RM\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_TWO_DP = Decimal("0.01")

_SYSTEM_INSTRUCTION = """You write concise, plain-English motor insurance comparison summaries.
Input is a JSON array of objects, each with:
- "id": entry identifier
- "header": exact prefix the sentence MUST start with (do not alter it)
- "facts": pre-verified comparative facts (never invent or recalculate any RM figure)

Rules for every entry's sentence:
1. Start with the exact "header" string followed by a single space.
2. Output ONE clean single-line sentence (under 160 characters total, no newlines, no emojis, no markdown).
3. Mention ONLY facts present in "facts":
   - Price difference vs last year and/or vs peers (only when provided in facts).
   - Peril differences vs last year or peers (added/missing/removed).
   - Standout advantages or gaps already listed in "facts" (never mention traits absent from facts).
4. NEVER mention Sum Insured or car valuation figures.
5. Keep natural, clear English easy for a customer or staff member to scan immediately.
Return ONLY a JSON object mapping each "id" to its single-line summary string."""


def get_cached_ai_ranking_explanation(entry_id: str, fingerprint: str) -> str | None:
    """Return cached AI-polished ranking explanation if present for `(entry_id, fingerprint)`."""
    if not entry_id or not fingerprint:
        return None
    key = (entry_id, fingerprint)
    with _CACHE_LOCK:
        val = _AI_EXPLANATION_CACHE.get(key)
        if val is not None:
            _AI_EXPLANATION_CACHE.move_to_end(key)
        return val


def cache_ai_ranking_explanation(entry_id: str, fingerprint: str, text: str) -> None:
    """Store validated AI-polished ranking explanation in bounded LRU cache."""
    if not entry_id or not fingerprint or not text:
        return
    key = (entry_id, fingerprint)
    with _CACHE_LOCK:
        _AI_EXPLANATION_CACHE[key] = text
        _AI_EXPLANATION_CACHE.move_to_end(key)
        while len(_AI_EXPLANATION_CACHE) > _CACHE_MAX:
            _AI_EXPLANATION_CACHE.popitem(last=False)


def clear_ai_ranking_cache() -> None:
    """Clear the in-memory AI ranking explanation cache."""
    with _CACHE_LOCK:
        _AI_EXPLANATION_CACHE.clear()


def _norm_rm_token(raw_num: str) -> Decimal | None:
    try:
        return Decimal(raw_num.replace(",", "").strip()).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def _collect_allowed_rm_amounts(facts: dict[str, Any], fallback: str) -> set[Decimal]:
    """Gather all RM amounts present in verified facts and the deterministic fallback."""
    allowed: set[Decimal] = set()
    for match in _RM_RE.findall(fallback or ""):
        dec = _norm_rm_token(match)
        if dec is not None:
            allowed.add(dec)

    for key in ("my_price", "delta_vs_cheapest", "yoy_abs"):
        val = facts.get(key)
        if val:
            dec = _norm_rm_token(str(val))
            if dec is not None:
                allowed.add(dec)

    for list_key in (
        "yoy_added_perils",
        "yoy_removed_perils",
        "peer_advantages",
        "winning_edges_vs_cheapest",
        "unique_advantages_vs_leader",
        "peer_missing_perils",
        "peer_gaps",
    ):
        for item in facts.get(list_key) or []:
            for match in _RM_RE.findall(str(item)):
                dec = _norm_rm_token(match)
                if dec is not None:
                    allowed.add(dec)

    return allowed


def _expected_header_prefix(fallback: str) -> str:
    idx = fallback.find(":")
    return fallback[: idx + 1] if idx != -1 else ""


def _validate_ai_sentence(text: Any, facts: dict[str, Any], fallback: str) -> str | None:
    """Validate AI output against length, single-line, header prefix, forbidden terms, and RM grounding."""
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"\s+", " ", text).strip().strip('"').strip("'")
    if not cleaned or len(cleaned) < 18 or len(cleaned) > 190:
        return None
    if "sum insured" in cleaned.lower():
        return None

    header = _expected_header_prefix(fallback)
    if header and not cleaned.startswith(header):
        return None

    allowed_rms = _collect_allowed_rm_amounts(facts, fallback)
    for match in _RM_RE.findall(cleaned):
        dec = _norm_rm_token(match)
        if dec is None or dec not in allowed_rms:
            return None

    return cleaned


def _parse_batch_response(raw_data: dict[str, Any]) -> dict[str, str] | None:
    candidates = raw_data.get("candidates") or []
    if not candidates:
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    if not parts:
        return None
    raw_text = str(parts[0].get("text") or "").strip()
    if not raw_text:
        return None
    if raw_text.startswith("```"):
        raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        parsed = json.loads(raw_text)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    return {str(k): str(v) for k, v in parsed.items() if isinstance(v, str)}


def polish_ranking_explanations_batch(
    facts_by_id: dict[str, dict[str, Any]],
    fallback_by_id: dict[str, str],
    fingerprints_by_id: dict[str, str],
) -> dict[str, str]:
    """Polish visible cards' comparative summaries in 1 cached Gemini batch call, with strict fallback."""
    results: dict[str, str] = {}
    uncached_items: list[dict[str, Any]] = []

    for eid, fallback in fallback_by_id.items():
        fp = fingerprints_by_id.get(eid, "")
        cached = get_cached_ai_ranking_explanation(eid, fp)
        if cached:
            results[eid] = cached
            continue
        facts = facts_by_id.get(eid) or {}
        if facts.get("empty"):
            results[eid] = fallback
            continue
        uncached_items.append(
            {
                "id": eid,
                "header": _expected_header_prefix(fallback),
                "facts": facts,
            }
        )

    if not uncached_items:
        return results

    pool = get_key_pool()
    all_keys = pool.get_all_keys() if pool else []
    if not all_keys:
        for item in uncached_items:
            eid = item["id"]
            results[eid] = fallback_by_id[eid]
        return results

    payload = {
        "system_instruction": {"parts": [{"text": _SYSTEM_INSTRUCTION}]},
        "contents": [
            {
                "role": "user",
                "parts": [{"text": json.dumps(uncached_items, separators=(",", ":"))}],
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 512,
            "responseMimeType": "application/json",
        },
    }

    ai_map: dict[str, str] | None = None
    try:
        if isinstance(pool, GeminiAccountManager):
            from app.services.ai_fleet_gateway import get_fleet_gateway

            ai_map = get_fleet_gateway().execute_gemini_request(
                payload=payload,
                timeout_seconds=8.0,
                max_attempts=1,
                max_wait_seconds=4.0,
                purpose="ranking_summary",
                priority=10,
                allow_quota_raise=False,
                parse_fn=_parse_batch_response,
            )
        else:
            api_key = pool.get_next_key()
            settings = get_settings()
            model_name = resolve_active_gemini_model(getattr(settings, "gemini_model", None))
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            with httpx.Client(timeout=8.0) as client:
                res = client.post(url, json=payload)
                if res.status_code == 200:
                    ai_map = _parse_batch_response(res.json())
                    if ai_map:
                        pool.record_request()
    except Exception as exc:
        logger.warning("Batched ranking explanation AI polish failed: %s; using deterministic fallback.", exc)
        ai_map = None

    for item in uncached_items:
        eid = item["id"]
        fallback = fallback_by_id[eid]
        facts = facts_by_id.get(eid) or {}
        candidate = ai_map.get(eid) if isinstance(ai_map, dict) else None
        validated = _validate_ai_sentence(candidate, facts, fallback)
        if validated:
            cache_ai_ranking_explanation(eid, fingerprints_by_id.get(eid, ""), validated)
            results[eid] = validated
        else:
            results[eid] = fallback

    return results
