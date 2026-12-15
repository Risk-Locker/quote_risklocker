"""Zero-regex AI Semantic Comparison for Non-Motor (`rl_nonmotor`)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import time
from typing import Any

from app.non_motor.extraction import SLOT_LABELS
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

logger = logging.getLogger(__name__)


def _compact_slot_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a crisp, token-efficient summary prioritizing Must-Check & chargeable items."""
    if not isinstance(payload, dict):
        return {}
    raw_clauses = list(payload.get("clauses_and_warranties") or [])
    priority_rank = {"chargeable": 0, "warranty": 1, "exclusion": 2, "free": 3}
    raw_clauses.sort(key=lambda c: priority_rank.get(str((c or {}).get("charge_type") or "free"), 3))
    return {
        "policy_summary": payload.get("policy_summary") or {},
        "locations_and_risks": (payload.get("locations_and_risks") or [])[:30],
        "dynamic_sections": (payload.get("dynamic_sections") or [])[:20],
        "coverage_items": (payload.get("coverage_items") or [])[:100],
        "perils_covered": (payload.get("perils_covered") or [])[:80],
        "premium_breakdown": payload.get("premium_breakdown") or {},
        "excesses_and_deductibles": (payload.get("excesses_and_deductibles") or [])[:40],
        "clauses_and_warranties": raw_clauses[:150],
        "not_found_or_missing": (payload.get("not_found_or_missing") or [])[:30],
        "uncertain_or_low_clarity": (payload.get("uncertain_or_low_clarity") or [])[:25],
        "key_highlights": (payload.get("key_highlights") or [])[:20],
    }


def _normalize_findings(raw_findings: Any) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for idx, f in enumerate(raw_findings or []):
        if not isinstance(f, dict) or not f.get("title"):
            continue
        sev = str(f.get("severity") or "info").strip().lower()
        findings.append({
            "id": str(f.get("id") or f"finding-{idx + 1}"),
            "severity": sev if sev in ("critical", "warning", "info") else "info",
            "title": str(f["title"]),
            "detail": str(f.get("detail") or ""),
            "impact": str(f.get("impact") or ""),
            "target_label": f.get("target_label"),
            "citations": [c for c in (f.get("citations") or []) if isinstance(c, dict) and c.get("slot") in SLOT_LABELS],
        })
    return findings


def _normalize_aligned_rows(raw_rows: Any) -> list[dict[str, Any]]:
    aligned_rows: list[dict[str, Any]] = []
    for r in raw_rows or []:
        if not isinstance(r, dict) or not r.get("label"):
            continue
        vals = r.get("values") if isinstance(r.get("values"), dict) else {}
        status = str(r.get("status") or "unchanged").strip().lower()
        section = str(r.get("section") or "overview").strip().lower()
        aligned_rows.append({
            "section": section if section in ("overview", "risk", "coverage", "pricing", "terms") else "overview",
            "label": str(r["label"]),
            "values": {"existing_policy": vals.get("existing_policy"), "renewal_quotation": vals.get("renewal_quotation"), "renewal_policy": vals.get("renewal_policy")},
            "status": status if status in ("unchanged", "changed", "risk", "improved", "not_found") else "changed",
            "note": r.get("note"),
            "citations": [c for c in (r.get("citations") or []) if isinstance(c, dict) and c.get("slot") in SLOT_LABELS],
        })
    return aligned_rows


def _normalize_ai_comparison(raw: dict[str, Any]) -> dict[str, Any]:
    cpd = raw.get("clause_and_peril_diff") if isinstance(raw.get("clause_and_peril_diff"), dict) else {}
    clean_list = lambda items: [str(x).strip() for x in items if str(x or "").strip()] if isinstance(items, list) else []
    return {
        "executive_verdict": str(raw.get("executive_verdict") or "").strip(),
        "whats_better": clean_list(raw.get("whats_better")),
        "whats_worse_or_risky": clean_list(raw.get("whats_worse_or_risky")),
        "broker_action_items": clean_list(raw.get("broker_action_items")),
        "client_summary_draft": str(raw.get("client_summary_draft") or "").strip(),
        "crucial_findings": _normalize_findings(raw.get("crucial_findings")),
        "aligned_rows": _normalize_aligned_rows(raw.get("aligned_rows")),
        "clause_and_peril_diff": {
            "omitted": [x for x in (cpd.get("omitted") or []) if isinstance(x, dict)],
            "added": [x for x in (cpd.get("added") or []) if isinstance(x, dict)],
            "modified": [x for x in (cpd.get("modified") or []) if isinstance(x, dict)],
            "equivalent_variants": [x for x in (cpd.get("equivalent_variants") or []) if isinstance(x, dict)],
            "matched_count": int(cpd.get("matched_count") or 0),
        },
        "missing_or_not_found": [m for m in (raw.get("missing_or_not_found") or []) if isinstance(m, dict) and m.get("item")],
    }


def _build_semantic_compare_prompt(session_title: str, compact_docs: dict[str, dict[str, Any]]) -> str:
    return (
        f"You are an expert Malaysian commercial Non-Motor insurance broker & policy-checking auditor.\n"
        f"Session: {session_title}\n`existing_policy` is ALWAYS the **Source-of-Truth Baseline**.\n"
        f"Compare `renewal_quotation` vs `existing_policy` and `renewal_policy` vs BOTH.\n"
        f"Audit all 10 Must-Checks: Policy Period, Location No., Situation of Risk, Occupied As, PIAM Code, "
        f"Property Insured items, Sum Insured totals, Gross Premium, Total Due, Chargeable Perils "
        f"(`FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B`/`FPO12B`, `FP013`, `FEA01`).\n"
        f"Highlight omitted Interested Parties, new Excesses, restrictive Warranties/Exclusions, and Quote vs Policy diffs.\n"
        f"EXTRACTED DOCUMENTS JSON:\n{json.dumps(compact_docs, ensure_ascii=False)}\n\n"
        f"Return a single strict JSON object with keys: executive_verdict, whats_better, whats_worse_or_risky, "
        f"broker_action_items, client_summary_draft, crucial_findings, aligned_rows, clause_and_peril_diff, missing_or_not_found."
    )


def run_ai_semantic_comparison(
    slot_payloads: dict[str, dict[str, Any]],
    *,
    session_title: str,
    actor_user_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Semantically compare extracted JSONs across uploaded Non-Motor slots with zero regex."""
    compact_docs = {slot: _compact_slot_payload(payload) for slot, payload in slot_payloads.items() if payload}
    if len(compact_docs) < 2:
        raise ValueError("At least 2 extracted documents are required for AI semantic comparison.")

    started_mono = time.monotonic()
    telemetry: list[dict[str, Any]] = []
    parsed = get_fleet_gateway().execute_gemini_request(
        payload={
            "contents": [{"role": "user", "parts": [{"text": _build_semantic_compare_prompt(session_title, compact_docs)}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        },
        purpose="non_motor_compare",
        filename=session_title,
        actor_user_id=actor_user_id,
        timeout_seconds=75.0,
        max_attempts=4,
        max_wait_seconds=120.0,
        telemetry_log=telemetry,
        parse_fn=lambda d: extract_json_object(d) or None,
    )
    if not isinstance(parsed, dict):
        raise RuntimeError("AI semantic comparison returned an empty response.")

    meta = {
        "compared_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.monotonic() - started_mono, 1),
        "slots_compared": list(compact_docs.keys()),
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry),
    }
    return _normalize_ai_comparison(parsed), meta
