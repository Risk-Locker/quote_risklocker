"""Zero-regex AI Semantic Comparison & Session-Grounded Chatbot for Non-Motor (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from typing import Any

from app.non_motor.extraction import SLOT_LABELS, _extract_json_from_gemini_response
from app.services.ai_fleet_gateway import get_fleet_gateway

logger = logging.getLogger(__name__)


def _compact_slot_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a crisp, token-efficient summary of an extracted document payload for AI comparison/chat."""
    if not isinstance(payload, dict):
        return {}
    return {
        "policy_summary": payload.get("policy_summary") or {},
        "locations_and_risks": (payload.get("locations_and_risks") or [])[:20],
        "dynamic_sections": (payload.get("dynamic_sections") or [])[:15],
        "coverage_items": (payload.get("coverage_items") or [])[:50],
        "perils_covered": (payload.get("perils_covered") or [])[:50],
        "premium_breakdown": payload.get("premium_breakdown") or {},
        "excesses_and_deductibles": (payload.get("excesses_and_deductibles") or [])[:30],
        "clauses_and_warranties": (payload.get("clauses_and_warranties") or [])[:80],
        "not_found_or_missing": (payload.get("not_found_or_missing") or [])[:25],
        "uncertain_or_low_clarity": (payload.get("uncertain_or_low_clarity") or [])[:20],
        "key_highlights": (payload.get("key_highlights") or [])[:15],
    }


def _normalize_ai_comparison(raw: dict[str, Any]) -> dict[str, Any]:
    findings = []
    for idx, f in enumerate(raw.get("crucial_findings") or []):
        if not isinstance(f, dict) or not f.get("title"):
            continue
        sev = str(f.get("severity") or "info").strip().lower()
        if sev not in ("critical", "warning", "info"):
            sev = "info"
        findings.append(
            {
                "id": str(f.get("id") or f"finding-{idx + 1}"),
                "severity": sev,
                "title": str(f.get("title")),
                "detail": str(f.get("detail") or ""),
                "impact": str(f.get("impact") or ""),
                "target_label": f.get("target_label"),
                "citations": [
                    c for c in (f.get("citations") or [])
                    if isinstance(c, dict) and c.get("slot") in SLOT_LABELS
                ],
            }
        )

    aligned_rows = []
    for r in raw.get("aligned_rows") or []:
        if not isinstance(r, dict) or not r.get("label"):
            continue
        vals = r.get("values") if isinstance(r.get("values"), dict) else {}
        status = str(r.get("status") or "unchanged").strip().lower()
        if status not in ("unchanged", "changed", "risk", "improved", "not_found"):
            status = "changed"
        section = str(r.get("section") or "overview").strip().lower()
        if section not in ("overview", "risk", "coverage", "pricing", "terms"):
            section = "overview"
        aligned_rows.append(
            {
                "section": section,
                "label": str(r.get("label")),
                "values": {
                    "existing_policy": vals.get("existing_policy"),
                    "renewal_quotation": vals.get("renewal_quotation"),
                    "renewal_policy": vals.get("renewal_policy"),
                },
                "status": status,
                "note": r.get("note"),
                "citations": [
                    c for c in (r.get("citations") or [])
                    if isinstance(c, dict) and c.get("slot") in SLOT_LABELS
                ],
            }
        )

    cpd = raw.get("clause_and_peril_diff") if isinstance(raw.get("clause_and_peril_diff"), dict) else {}
    missing_list = [
        m for m in (raw.get("missing_or_not_found") or [])
        if isinstance(m, dict) and m.get("item")
    ]

    return {
        "executive_verdict": str(raw.get("executive_verdict") or "").strip(),
        "crucial_findings": findings,
        "aligned_rows": aligned_rows,
        "clause_and_peril_diff": {
            "omitted": [x for x in (cpd.get("omitted") or []) if isinstance(x, dict)],
            "added": [x for x in (cpd.get("added") or []) if isinstance(x, dict)],
            "modified": [x for x in (cpd.get("modified") or []) if isinstance(x, dict)],
            "equivalent_variants": [x for x in (cpd.get("equivalent_variants") or []) if isinstance(x, dict)],
            "matched_count": int(cpd.get("matched_count") or 0),
        },
        "missing_or_not_found": missing_list,
    }


def run_ai_semantic_comparison(
    slot_payloads: dict[str, dict[str, Any]],
    *,
    session_title: str,
    actor_user_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Semantically compare extracted JSONs across uploaded Non-Motor slots with zero regex."""
    compact_docs = {
        slot: _compact_slot_payload(payload)
        for slot, payload in slot_payloads.items()
        if payload
    }
    if len(compact_docs) < 2:
        raise ValueError("At least 2 extracted documents are required for AI semantic comparison.")

    prompt = (
        f"You are an expert Malaysian commercial Non-Motor insurance broker & policy-checking auditor.\n"
        f"Session: {session_title}\n"
        f"Compare the following extracted documents across the renewal lifecycle (`existing_policy` -> `renewal_quotation` -> `renewal_policy`).\n"
        f"Documents may come from the SAME insurer or DIFFERENT insurers, and may use coded schedules or plain-text clauses.\n"
        f"Compare them SEMANTICALLY by real insurance meaning (do NOT falsely flag a peril/clause as removed+added if it is the same coverage under a slightly different code suffix or phrasing; put those in `equivalent_variants`).\n\n"
        f"PRIORITIZE THESE CRUCIAL RISKS:\n"
        f"- Omitted or changed Interested Parties (Chargor / Chargee / Bank / Mortgagee)\n"
        f"- Higher or newly introduced Excesses / Deductibles\n"
        f"- Added restrictive Warranties, Exclusions, Co-Insurance, or Subjectivities\n"
        f"- Reduced Sum Insured, Sub-Limits, or narrowed Occupancy / Scope of Cover / Territory\n"
        f"- Discrepancies between `renewal_quotation` and issued `renewal_policy`\n"
        f"- Important terms that are NOT FOUND / MISSING in any uploaded document\n\n"
        f"EXTRACTED DOCUMENTS JSON:\n{json.dumps(compact_docs, ensure_ascii=False)}\n\n"
        f"Return a single strict JSON object:\n"
        f"{{\n"
        f'  "executive_verdict": string,\n'
        f'  "crucial_findings": [\n'
        f'    {{"id": string, "severity": "critical"|"warning"|"info", "title": string, "detail": string, "impact": string, "target_label": string|null, "citations": [{{"slot": "existing_policy"|"renewal_quotation"|"renewal_policy", "page_number": int}}]}}\n'
        f"  ],\n"
        f'  "aligned_rows": [\n'
        f'    {{"section": "overview"|"risk"|"coverage"|"pricing"|"terms", "label": string, "values": {{"existing_policy": string|null, "renewal_quotation": string|null, "renewal_policy": string|null}}, "status": "unchanged"|"changed"|"risk"|"improved"|"not_found", "note": string|null, "citations": [{{"slot": string, "page_number": int}}]}}\n'
        f"  ],\n"
        f'  "clause_and_peril_diff": {{\n'
        f'    "omitted": [{{"code": string|null, "title": string, "category": string|null, "pair": string, "impact": string, "slot": string, "page_number": int|null}}],\n'
        f'    "added": [{{"code": string|null, "title": string, "category": string|null, "pair": string, "impact": string, "slot": string, "page_number": int|null}}],\n'
        f'    "modified": [{{"title": string, "before": string, "after": string, "pair": string, "impact": string, "citations": [{{"slot": string, "page_number": int}}]}}],\n'
        f'    "equivalent_variants": [{{"base_ref": string, "target_ref": string, "title": string, "note": string}}],\n'
        f'    "matched_count": int\n'
        f"  }},\n"
        f'  "missing_or_not_found": [\n'
        f'    {{"item": string, "missing_in_slots": [string], "severity": "warning"|"info", "note": string}}\n'
        f"  ]\n"
        f"}}"
    )

    gateway = get_fleet_gateway()
    telemetry: list[dict[str, Any]] = []
    parsed = gateway.execute_gemini_request(
        payload={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        },
        purpose="non_motor_compare",
        filename=session_title,
        actor_user_id=actor_user_id,
        timeout_seconds=75.0,
        max_attempts=4,
        max_wait_seconds=120.0,
        telemetry_log=telemetry,
        parse_fn=_extract_json_from_gemini_response,
    )
    if not isinstance(parsed, dict):
        raise RuntimeError("AI semantic comparison returned an empty response.")

    normalized = _normalize_ai_comparison(parsed)
    meta = {
        "compared_at": datetime.now(timezone.utc).isoformat(),
        "slots_compared": list(compact_docs.keys()),
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry),
    }
    return normalized, meta


def run_non_motor_session_chat(
    question: str,
    *,
    history: list[dict[str, Any]],
    session_title: str,
    slot_payloads: dict[str, dict[str, Any]],
    comparison_payload: dict[str, Any] | None,
    actor_user_id: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Answer broker questions grounded strictly in this Non-Motor session's uploaded PDFs."""
    compact_docs = {
        slot: _compact_slot_payload(payload)
        for slot, payload in slot_payloads.items()
        if payload
    }
    recent_history = [
        {"role": m.get("role"), "content": m.get("content")}
        for m in history[-10:]
        if m.get("role") in ("user", "assistant") and m.get("content")
    ]

    prompt = (
        f"You are the Non-Motor Renewal Assistant inside RiskLocker.\n"
        f"Session: {session_title}\n"
        f"GROUNDING RULE: Answer ONLY using the extracted JSON documents and saved AI comparison below. "
        f"If something is NOT present in the uploaded documents, clearly say 'Not stated in the uploaded documents' — never guess.\n"
        f"Always cite exact document slots (`existing_policy`, `renewal_quotation`, `renewal_policy`) and page numbers when referencing facts.\n\n"
        f"EXTRACTED DOCUMENTS:\n{json.dumps(compact_docs, ensure_ascii=False)}\n\n"
        f"SAVED COMPARISON ANALYSIS:\n{json.dumps(comparison_payload or {}, ensure_ascii=False)}\n\n"
        f"RECENT CHAT HISTORY:\n{json.dumps(recent_history, ensure_ascii=False)}\n\n"
        f"USER QUESTION:\n{question}\n\n"
        f'Return strict JSON: {{"answer": string, "citations": [{{"slot": "existing_policy"|"renewal_quotation"|"renewal_policy", "page_number": int, "label": string}}]}}'
    )

    gateway = get_fleet_gateway()
    parsed = gateway.execute_gemini_request(
        payload={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.15, "responseMimeType": "application/json"},
        },
        purpose="non_motor_chat",
        filename=session_title,
        actor_user_id=actor_user_id,
        timeout_seconds=60.0,
        max_attempts=3,
        max_wait_seconds=90.0,
        parse_fn=_extract_json_from_gemini_response,
    )
    if not isinstance(parsed, dict) or not parsed.get("answer"):
        raise RuntimeError("AI chat did not return a valid answer.")

    citations: list[dict[str, Any]] = []
    for c in parsed.get("citations") or []:
        if not isinstance(c, dict):
            continue
        slot = str(c.get("slot") or "").strip()
        if slot not in SLOT_LABELS:
            continue
        try:
            page_num = max(1, int(c.get("page_number") or 1))
        except (TypeError, ValueError):
            page_num = 1
        citations.append(
            {
                "slot": slot,
                "page_number": page_num,
                "label": str(c.get("label") or f"{SLOT_LABELS[slot]} p.{page_num}"),
            }
        )
    return str(parsed["answer"]).strip(), citations
