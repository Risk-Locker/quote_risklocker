"""Two-stage zero-regex AI semantic comparison (Stage 2 Flash-Lite NLI judge)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import time
from typing import Any, Callable

from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
from app.non_motor.comparison.semantic_matcher import build_stage2_comparison_packet
from app.non_motor.comparison.verdict_reconciler import apply_math_audit_guard, coerce_optional_bool, normalize_verdict_value
from app.non_motor.extraction import SLOT_LABELS, render_page_images_for_extraction
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

logger = logging.getLogger(__name__)

_SYSTEM_INSTRUCTION = (
    "You are a senior Malaysian commercial Non-Motor insurance underwriter performing a focused "
    "Stage-2 semantic audit via bidirectional entailment (NLI). Return strict JSON only."
)

_MAX_VISUAL_CHECK_PAGES = 2


def _compact_slot_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep legacy compact helper available for callers inspecting non-empty slot payloads."""
    if not isinstance(payload, dict):
        return {}
    return {
        "policy_summary": payload.get("policy_summary") or {},
        "premium_breakdown": payload.get("premium_breakdown") or {},
        "coverage_items": (payload.get("coverage_items") or [])[:120],
        "perils_covered": (payload.get("perils_covered") or [])[:80],
        "clauses_and_warranties": (payload.get("clauses_and_warranties") or [])[:160],
        "endorsements": (payload.get("endorsements") or [])[:20],
    }


def _clean_citations(raw: Any, max_pages: dict[str, int] | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in raw or []:
        if not isinstance(c, dict) or c.get("slot") not in SLOT_LABELS:
            continue
        pno = c.get("page_number")
        if isinstance(pno, bool) or not isinstance(pno, int) or pno <= 0:
            continue
        limit = (max_pages or {}).get(c["slot"])
        if limit and pno > limit:
            continue
        out.append({"slot": c["slot"], "page_number": pno, "label": str(c.get("label") or "").strip()})
    return out


def _normalize_findings(raw_findings: Any, max_pages: dict[str, int] | None = None) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for idx, f in enumerate(raw_findings or []):
        if not isinstance(f, dict) or not f.get("title"):
            continue
        sev = str(f.get("severity") or "info").strip().lower()
        findings.append({
            "id": str(f.get("id") or f"finding-{idx + 1}"),
            "severity": sev if sev in ("critical", "warning", "info") else "info",
            "category": str(f.get("category") or "Coverage & Schedule"),
            "title": str(f["title"]),
            "found_in_target": f.get("found_in_target"),
            "expected_from_baseline": f.get("expected_from_baseline"),
            "detail": str(f.get("detail") or ""),
            "impact": str(f.get("impact") or ""),
            "target_label": f.get("target_label"),
            "citations": _clean_citations(f.get("citations"), max_pages),
        })
    return findings


def _normalize_aligned_rows(raw_rows: Any, max_pages: dict[str, int] | None = None) -> list[dict[str, Any]]:
    aligned_rows: list[dict[str, Any]] = []
    for r in raw_rows or []:
        if not isinstance(r, dict) or not (r.get("label") or r.get("key")):
            continue
        vals = r.get("values") if isinstance(r.get("values"), dict) else {}
        raw_st = str(r.get("status") or "match").strip().lower()
        status = {"unchanged": "match", "matched": "match", "same": "match", "risk": "critical", "mismatch": "changed"}.get(raw_st, raw_st)
        if status not in ("match", "changed", "critical", "improved", "not_found", "info"):
            status = "changed"
        section = str(r.get("section") or "overview").strip().lower()
        aligned_rows.append({
            "key": str(r.get("key") or r.get("label") or "").strip().lower().replace(" ", "_"),
            "section": section if section in ("overview", "risk", "coverage", "pricing", "terms") else "overview",
            "label": str(r.get("label") or r.get("key")),
            "values": {"existing_policy": vals.get("existing_policy"), "renewal_quotation": vals.get("renewal_quotation"), "renewal_policy": vals.get("renewal_policy")},
            "status": status, "delta_text": r.get("delta_text"), "note": r.get("note"),
            "citations": _clean_citations(r.get("citations"), max_pages),
        })
    return aligned_rows


def _normalize_verdicts(raw_list: Any, kind: str, max_pages: dict[str, int] | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in raw_list or []:
        if not isinstance(item, dict):
            continue
        sev = str(item.get("severity") or "info").strip().lower()
        sev = sev if sev in ("info", "warning", "critical") else "info"
        fwd, bwd = coerce_optional_bool(item.get("forward_entails")), coerce_optional_bool(item.get("backward_entails"))
        verdict = normalize_verdict_value(item.get("verdict"), forward_entails=fwd, backward_entails=bwd, severity=sev)
        if kind == "field" and item.get("key"):
            out.append({"key": str(item["key"]).strip().lower(), "verdict": verdict, "forward_entails": fwd, "backward_entails": bwd, "severity": sev, "reason": str(item.get("reason") or "").strip(), "pair": item.get("pair"), "citations": _clean_citations(item.get("citations"), max_pages)})
        elif kind == "peril" and item.get("left_key") and item.get("right_key"):
            out.append({"pair_id": item.get("pair_id"), "left_key": str(item["left_key"]), "right_key": str(item["right_key"]), "verdict": verdict, "forward_entails": fwd, "backward_entails": bwd, "severity": sev, "reason": str(item.get("reason") or "").strip()})
        elif kind == "property" and item.get("key"):
            out.append({"key": str(item["key"]), "verdict": verdict, "reason": str(item.get("reason") or "").strip(), **({"pair": item["pair"]} if item.get("pair") else {})})
    return out


def _safe_nonneg_int(raw: Any) -> int:
    if isinstance(raw, bool) or raw is None:
        return 0
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


def _clean_str_list(items: Any) -> list[str]:
    return [str(x).strip() for x in items if str(x or "").strip()] if isinstance(items, list) else []


def _normalize_ai_comparison(raw: dict[str, Any], *, max_pages: dict[str, int] | None = None) -> dict[str, Any]:
    cpd = raw.get("clause_and_peril_diff") if isinstance(raw.get("clause_and_peril_diff"), dict) else {}
    return {
        "executive_verdict": str(raw.get("executive_verdict") or "").strip(),
        "policy_class_detected": str(raw.get("policy_class_detected") or "").strip() or None,
        "whats_better": _clean_str_list(raw.get("whats_better")),
        "whats_worse_or_risky": _clean_str_list(raw.get("whats_worse_or_risky")),
        "broker_action_items": _clean_str_list(raw.get("broker_action_items")),
        "client_summary_draft": str(raw.get("client_summary_draft") or "").strip(),
        "crucial_findings": _normalize_findings(raw.get("crucial_findings"), max_pages),
        "aligned_rows": _normalize_aligned_rows(raw.get("aligned_rows"), max_pages),
        "field_verdicts": _normalize_verdicts(raw.get("field_verdicts"), "field", max_pages),
        "peril_pair_verdicts": _normalize_verdicts(raw.get("peril_pair_verdicts"), "peril", max_pages),
        "property_item_verdicts": _normalize_verdicts(raw.get("property_item_verdicts"), "property", max_pages),
        "clause_and_peril_diff": {
            "omitted": [x for x in (cpd.get("omitted") or []) if isinstance(x, dict)],
            "added": [x for x in (cpd.get("added") or []) if isinstance(x, dict)],
            "modified": [x for x in (cpd.get("modified") or []) if isinstance(x, dict)],
            "equivalent_variants": [x for x in (cpd.get("equivalent_variants") or []) if isinstance(x, dict)],
            "matched_count": _safe_nonneg_int(cpd.get("matched_count")),
        },
        "missing_or_not_found": [m for m in (raw.get("missing_or_not_found") or []) if isinstance(m, dict) and m.get("item")],
    }


def _build_stage2_prompt(session_title: str, packet: dict[str, Any]) -> str:
    return (
        f"DEAL: `{session_title}`\n"
        f"STAGE-1 DIFF PACKET (JSON):\n{json.dumps(packet, ensure_ascii=False)}\n\n"
        "TASK — Classify ONLY the items in `differing_fields`, `candidate_peril_pairs`, `differing_property_items`, "
        "`unmatched_perils_and_clauses`, and `endorsements_by_slot` using bidirectional entailment:\n"
        "- `forward_entails`: does baseline entail target? (no lost coverage/right)\n"
        "- `backward_entails`: does target entail baseline? (no new restriction/obligation)\n"
        "VERDICTS:\n"
        "- `equivalent`: BOTH entail true. Same insurance meaning across wording/format (e.g. `Flood Endorsement` ≈ `Flood damage`, "
        "`P003 Storm & Tempest` ≈ `Storm, Tempest`, `NO. 2` ≈ `2`, `24/05` ≈ `24.05`, `C1A` ≈ `C1A Brick` if same class, "
        "bank/chargee listed in `insured_name` vs moved into `interested_parties`).\n"
        "- `minor_wording`: slight expansion/clarification with NO coverage, sub-limit, deductible, or liability change, "
        "OR harmless Malaysian 5-sen rounding difference (<= RM 0.05, e.g. 170.68 vs 170.70).\n"
        "- `material_diff`: genuine coverage/risk/financial shift — dropped peril, lower SI/limit, changed premium (> RM 0.05), higher excess, "
        "different address/building, flipped negation (`including` vs `excluding`, `may` vs `shall`), missing mortgagee, distinct insured entity, or different insurer.\n"
        "HARD RULES:\n"
        "1. `math_audits_readonly` is authoritative Python Decimal output. In Malaysia, Stamp Duty is NEVER taxed. "
        "NEVER contradict a `verified: true` math audit or claim Service Tax should include Stamp Duty.\n"
        "2. Do NOT flag `Policy / Quote No.` or continuous renewal `Policy Period` as errors. "
        "DO flag `Insurer` as `material_diff` when the renewal insurer is a genuinely different company from Existing Policy (only treat known aliases/subsidiaries of the same insurer as equivalent).\n"
        "3. Request `needs_visual_check` (max 2 entries) ONLY if a specific page image is genuinely required to resolve ambiguity.\n"
        "4. Cite only verified physical `page_number`s present in the packet. For `field_verdicts.pair`, use `existing_vs_quote`, "
        "`quote_vs_policy`, or `existing_vs_policy` when a verdict applies only to one pair, and `null` only when ALL present slots agree. "
        "Return ONE strict JSON object with keys:\n"
        "executive_verdict, policy_class_detected, whats_better ([str]), whats_worse_or_risky ([str]), "
        "broker_action_items ([str]), client_summary_draft (str), "
        "field_verdicts ([{key, verdict, forward_entails, backward_entails, severity, reason, pair, citations}]), "
        "peril_pair_verdicts ([{pair_id, left_key, right_key, verdict, forward_entails, backward_entails, severity, reason}]), "
        "property_item_verdicts ([{key, verdict, reason}]), "
        "needs_visual_check ([{slot, page_number, field, reason}]), "
        "crucial_findings ([{id, severity, category, title, found_in_target, expected_from_baseline, detail, impact, target_label, citations}]), "
        "aligned_rows ([]), clause_and_peril_diff ({omitted, added, modified, equivalent_variants, matched_count}), missing_or_not_found ([])."
    )


def _collect_visual_check_requests(parsed: dict[str, Any], max_pages: dict[str, int] | None) -> list[dict[str, Any]]:
    raw_reqs: list[dict[str, Any]] = []
    seen_pages: set[tuple[str, int]] = set()
    for r in parsed.get("needs_visual_check") or []:
        if not isinstance(r, dict) or r.get("slot") not in SLOT_LABELS:
            continue
        pno = r.get("page_number")
        if isinstance(pno, bool) or not isinstance(pno, int) or pno <= 0:
            continue
        slot = str(r["slot"])
        limit = (max_pages or {}).get(slot)
        if (limit and pno > limit) or (slot, pno) in seen_pages:
            continue
        seen_pages.add((slot, pno))
        raw_reqs.append(r)
    return raw_reqs[:_MAX_VISUAL_CHECK_PAGES]


def _render_visual_check_parts(
    reqs: list[dict[str, Any]],
    slot_pdf_bytes: dict[str, bytes] | None,
    fetch_pdf_fn: Callable[[str], bytes | None] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    checked: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []
    cache = dict(slot_pdf_bytes or {})
    for req in reqs:
        slot, pno = str(req["slot"]), int(req["page_number"])
        pdf_bytes = cache.get(slot)
        if pdf_bytes is None and fetch_pdf_fn is not None:
            pdf_bytes = fetch_pdf_fn(slot)
            if pdf_bytes:
                cache[slot] = pdf_bytes
        if not pdf_bytes:
            continue
        try:
            imgs = render_page_images_for_extraction(pdf_bytes, [pno])
        except Exception:
            logger.debug("Targeted visual page render failed for %s p.%s", slot, pno, exc_info=True)
            continue
        b64 = imgs.get(pno)
        if not b64:
            continue
        checked.append({"slot": slot, "page_number": pno, "field": str(req.get("field") or "")})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
        parts.append({"text": f"[IMAGE: {slot} physical page {pno} for field `{req.get('field')}`]"})
    return checked, parts


def _upsert_verdict_entries(
    existing: Any,
    updates: list[Any],
    key_fn: Callable[[dict[str, Any]], tuple[str, str]],
    valid_fn: Callable[[dict[str, Any]], bool],
) -> list[dict[str, Any]]:
    by_k = {key_fn(v): v for v in (existing or []) if isinstance(v, dict)}
    for v in updates:
        if isinstance(v, dict) and valid_fn(v):
            by_k[key_fn(v)] = v
    return list(by_k.values())


def _merge_visual_check_patch(parsed: dict[str, Any], patch: Any) -> None:
    if not isinstance(patch, dict):
        return
    if isinstance(patch.get("field_verdicts"), list):
        parsed["field_verdicts"] = _upsert_verdict_entries(
            parsed.get("field_verdicts"),
            patch["field_verdicts"],
            lambda v: (str(v.get("key") or "").strip().lower(), str(v.get("pair") or "").strip().lower()),
            lambda v: bool(v.get("key")),
        )
    if isinstance(patch.get("peril_pair_verdicts"), list):
        parsed["peril_pair_verdicts"] = _upsert_verdict_entries(
            parsed.get("peril_pair_verdicts"),
            patch["peril_pair_verdicts"],
            lambda v: (str(v.get("left_key") or ""), str(v.get("right_key") or "")),
            lambda v: bool(v.get("left_key") and v.get("right_key")),
        )


def _maybe_run_targeted_visual_check(
    parsed: dict[str, Any],
    *,
    session_title: str,
    actor_user_id: str | None,
    slot_pdf_bytes: dict[str, bytes] | None,
    fetch_pdf_fn: Callable[[str], bytes | None] | None,
    telemetry: list[dict[str, Any]],
    max_pages: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    reqs = _collect_visual_check_requests(parsed, max_pages)
    if not reqs:
        return []
    checked, parts = _render_visual_check_parts(reqs, slot_pdf_bytes, fetch_pdf_fn)
    if not checked:
        return []
    parts.append({"text": f"Inspect the {len(checked)} targeted page image(s) for: {json.dumps(reqs)}. Return JSON with updated `field_verdicts` and `peril_pair_verdicts` arrays only (omit unchanged)."})
    try:
        patch = get_fleet_gateway().execute_gemini_request(
            payload={"systemInstruction": {"parts": [{"text": _SYSTEM_INSTRUCTION}]}, "contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.0, "maxOutputTokens": 2048, "responseMimeType": "application/json"}},
            purpose="non_motor_compare", filename=session_title, actor_user_id=actor_user_id,
            timeout_seconds=60.0, max_attempts=2, max_wait_seconds=90.0, telemetry_log=telemetry,
            parse_fn=lambda d: extract_json_object(d) or None,
        )
    except Exception:
        logger.debug("Targeted visual check failed for %s", session_title, exc_info=True)
        return checked
    _merge_visual_check_patch(parsed, patch)
    return checked


def run_ai_semantic_comparison(
    slot_payloads: dict[str, dict[str, Any]],
    *,
    session_title: str,
    actor_user_id: str | None = None,
    slot_pdf_bytes: dict[str, bytes] | None = None,
    slot_metas: dict[str, dict[str, Any]] | None = None,
    clause_rules: list[dict[str, Any]] | None = None,
    fetch_pdf_fn: Callable[[str], bytes | None] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run focused two-stage semantic comparison without dumping raw PDF packets."""
    ready_payloads = {slot: payload for slot, payload in slot_payloads.items() if isinstance(payload, dict) and payload}
    if len(ready_payloads) < 2:
        raise ValueError("At least 2 extracted documents are required for AI semantic comparison.")

    baseline = build_baseline_comparison_bundle(ready_payloads, clause_rules)
    packet, math_audits = build_stage2_comparison_packet(ready_payloads, baseline)
    prompt = _build_stage2_prompt(session_title, packet)
    max_pages = {s: int((m or {}).get("total_pages") or 0) for s, m in (slot_metas or {}).items()}
    started_mono, telemetry = time.monotonic(), []

    parsed = get_fleet_gateway().execute_gemini_request(
        payload={
            "systemInstruction": {"parts": [{"text": _SYSTEM_INSTRUCTION}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 8192, "responseMimeType": "application/json"},
        },
        purpose="non_motor_compare", filename=session_title, actor_user_id=actor_user_id,
        timeout_seconds=110.0, max_attempts=4, max_wait_seconds=160.0, telemetry_log=telemetry,
        parse_fn=lambda d: extract_json_object(d) or None,
    )
    if not isinstance(parsed, dict):
        raise RuntimeError("AI semantic comparison returned an empty response.")

    visual_checked = _maybe_run_targeted_visual_check(
        parsed, session_title=session_title, actor_user_id=actor_user_id,
        slot_pdf_bytes=slot_pdf_bytes, fetch_pdf_fn=fetch_pdf_fn, telemetry=telemetry, max_pages=max_pages,
    )
    normalized = _normalize_ai_comparison(parsed, max_pages=max_pages)
    normalized, suppressed_math = apply_math_audit_guard(normalized, math_audits)
    meta = {
        "schema_version": "nm_compare_v2_nli",
        "compared_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.monotonic() - started_mono, 1),
        "slots_compared": sorted(ready_payloads.keys()),
        "native_pdf_attached": bool(visual_checked),
        "visual_pages_checked": visual_checked,
        "candidate_pairs_sent": len(packet["candidate_peril_pairs"]),
        "differing_fields_sent": len(packet["differing_fields"]),
        "suppressed_math_findings": suppressed_math,
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry),
        "fleet_calls": [{"stage": t.get("stage"), "model": t.get("model"), "lane_id": t.get("slot_id"), "is_success": bool(t.get("is_success")), "total_tokens": int(t.get("total_tokens") or 0), "latency_ms": int(t.get("latency_ms") or 0)} for t in telemetry],
    }
    return normalized, meta
