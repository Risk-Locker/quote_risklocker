"""Zero-regex Direct Multi-PDF AI Underwriter Comparison (`rl_nonmotor`)."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import logging
import time
from typing import Any

from app.non_motor.extraction import SLOT_LABELS, build_sub_pdf, count_pdf_pages
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

logger = logging.getLogger(__name__)


def _compact_slot_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a crisp summary prioritizing core schedule values, items, endorsements, and clauses."""
    if not isinstance(payload, dict):
        return {}
    raw_clauses = list(payload.get("clauses_and_warranties") or [])
    priority_rank = {"chargeable": 0, "warranty": 1, "exclusion": 2, "free": 3}
    raw_clauses.sort(key=lambda c: priority_rank.get(str((c or {}).get("charge_type") or "free"), 3))
    return {
        "policy_summary": payload.get("policy_summary") or {},
        "locations_and_risks": (payload.get("locations_and_risks") or [])[:40],
        "endorsements": (payload.get("endorsements") or [])[:20],
        "dynamic_sections": (payload.get("dynamic_sections") or [])[:25],
        "coverage_items": (payload.get("coverage_items") or [])[:120],
        "perils_covered": (payload.get("perils_covered") or [])[:80],
        "premium_breakdown": payload.get("premium_breakdown") or {},
        "excesses_and_deductibles": (payload.get("excesses_and_deductibles") or [])[:40],
        "clauses_and_warranties": raw_clauses[:160],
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
            "category": str(f.get("category") or "Coverage & Schedule"),
            "title": str(f["title"]),
            "found_in_target": f.get("found_in_target"),
            "expected_from_baseline": f.get("expected_from_baseline"),
            "detail": str(f.get("detail") or ""),
            "impact": str(f.get("impact") or ""),
            "target_label": f.get("target_label"),
            "citations": [c for c in (f.get("citations") or []) if isinstance(c, dict) and c.get("slot") in SLOT_LABELS],
        })
    return findings


def _normalize_aligned_rows(raw_rows: Any) -> list[dict[str, Any]]:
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
            "citations": [c for c in (r.get("citations") or []) if isinstance(c, dict) and c.get("slot") in SLOT_LABELS],
        })
    return aligned_rows


def _normalize_ai_comparison(raw: dict[str, Any]) -> dict[str, Any]:
    cpd = raw.get("clause_and_peril_diff") if isinstance(raw.get("clause_and_peril_diff"), dict) else {}
    clean_list = lambda items: [str(x).strip() for x in items if str(x or "").strip()] if isinstance(items, list) else []
    return {
        "executive_verdict": str(raw.get("executive_verdict") or "").strip(),
        "policy_class_detected": str(raw.get("policy_class_detected") or "").strip() or None,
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


def _select_pages_for_compare(pdf_bytes: bytes, meta: dict[str, Any] | None) -> list[int]:
    total = count_pdf_pages(pdf_bytes)
    op = [int(p) for p in ((meta or {}).get("operative_pages") or []) if isinstance(p, int) and 1 <= p <= total]
    if op:
        return op[:16]
    if total <= 12:
        return list(range(1, total + 1))
    return sorted(set(list(range(1, 11)) + [max(1, total - 1), total]))


def _build_compare_parts(
    session_title: str,
    compact_docs: dict[str, dict[str, Any]],
    slot_pdf_bytes: dict[str, bytes] | None,
    slot_metas: dict[str, dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    pdf_notes: list[str] = []
    media_parts: list[dict[str, Any]] = []
    for slot, raw_pdf in (slot_pdf_bytes or {}).items():
        if not raw_pdf or slot not in compact_docs:
            continue
        pages = _select_pages_for_compare(raw_pdf, (slot_metas or {}).get(slot))
        sub_pdf = build_sub_pdf(raw_pdf, pages)
        if len(sub_pdf) > 9_000_000:
            continue
        mapping = ", ".join(f"PDF p.{i + 1}=Orig p.{orig}" for i, orig in enumerate(pages))
        pdf_notes.append(f"- `{slot}` ({SLOT_LABELS[slot]}): native PDF attached [{mapping}]")
        media_parts.append({"text": f"[NATIVE PDF DOCUMENT: {slot} — {SLOT_LABELS[slot]} | {mapping}]"})
        media_parts.append({"inlineData": {"mimeType": "application/pdf", "data": base64.b64encode(sub_pdf).decode("ascii")}})

    prompt = (
        f"You are a team of 30 senior Malaysian commercial insurance underwriters & financial auditors reviewing deal: `{session_title}`.\n"
        f"`existing_policy` is the Source-of-Truth Baseline. Compare ALL attached PDFs directly against each other with full semantic intelligence.\n\n"
        f"CRITICAL THINKING RULES (ZERO REGEX / ZERO DUMB STRING MATCHING):\n"
        f"1. **Ignore cosmetic formatting:** NEVER flag extra spaces, capitalization, punctuation (`&` vs `and`, commas, dashes), currency format (`RM 13,400,618.47` vs `13400618.47`), or obvious standard abbreviations (e.g., `JB` vs `Johor Bahru`) as errors or mismatches.\n"
        f"2. **Reconcile Endorsements & Invoices:** Notice when an endorsement (`*003`, `*001`) amends a base policy — that endorsement diff IS a real difference if present in one PDF and missing from another! Always verify policy gross premium, service tax, stamp duty, total due, and sum insured across endorsements, schedule, and invoice.\n"
        f"3. **Universal & Equivalent Codes:** Recognize insurer code equivalents (e.g., `P003` vs `FP003` = Storm & Tempest; `W026-1` vs `FW26` = Premium Warranty) and work natively for ANY class (Fire, Public/Product Liability, CAR, GPA, Marine, etc.).\n"
        f"4. **Report Genuine Substance Only:** Lock onto Policy Period, Location No., Situation of Risk, Construction, Occupied As, PIAM Code, Property Insured items (`1.01`, `1.02`, ...), Total Sum Insured, Gross Premium, Total Due, Endorsements, Excesses, Perils/Clauses, plus any class-specific indemnity limits/dates. Cite exact `slot` and Original `page_number`.\n"
        + (("\nNATIVE PDFs ATTACHED:\n" + "\n".join(pdf_notes) + "\n") if pdf_notes else "")
        + f"\nPRE-EXTRACTED SUMMARY JSON:\n{json.dumps(compact_docs, ensure_ascii=False)}\n\n"
        + "Return a single strict JSON object with keys:\n"
        + "- executive_verdict (string)\n- policy_class_detected (string)\n- whats_better ([string])\n"
        + "- whats_worse_or_risky ([string])\n- broker_action_items ([string])\n- client_summary_draft (string)\n"
        + "- crucial_findings ([{id, severity: 'critical'|'warning'|'info', category, title, found_in_target, expected_from_baseline, detail, impact, target_label, citations: [{slot, page_number, label}]}])\n"
        + "- aligned_rows ([{key, section: 'overview'|'risk'|'coverage'|'pricing'|'terms', label, values: {existing_policy, renewal_quotation, renewal_policy}, status: 'match'|'changed'|'critical'|'improved'|'not_found', delta_text, note, citations: [{slot, page_number, label}]}])\n"
        + "- clause_and_peril_diff ({omitted, added, modified, equivalent_variants, matched_count})\n- missing_or_not_found ([{item, missing_in_slots, severity, note}])"
    )
    return [{"text": prompt}, *media_parts], sorted(compact_docs.keys())


def run_ai_semantic_comparison(
    slot_payloads: dict[str, dict[str, Any]],
    *,
    session_title: str,
    actor_user_id: str | None = None,
    slot_pdf_bytes: dict[str, bytes] | None = None,
    slot_metas: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Directly compare all Non-Motor slot PDFs & extracted structures with zero regex."""
    compact_docs = {slot: _compact_slot_payload(payload) for slot, payload in slot_payloads.items() if payload}
    if len(compact_docs) < 2:
        raise ValueError("At least 2 extracted documents are required for AI semantic comparison.")

    parts, slots_compared = _build_compare_parts(session_title, compact_docs, slot_pdf_bytes, slot_metas)
    started_mono, telemetry = time.monotonic(), []
    parsed = get_fleet_gateway().execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
        purpose="non_motor_compare",
        filename=session_title,
        actor_user_id=actor_user_id,
        timeout_seconds=110.0,
        max_attempts=4,
        max_wait_seconds=160.0,
        telemetry_log=telemetry,
        parse_fn=lambda d: extract_json_object(d) or None,
    )
    if not isinstance(parsed, dict):
        raise RuntimeError("AI semantic comparison returned an empty response.")

    meta = {
        "compared_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.monotonic() - started_mono, 1),
        "slots_compared": slots_compared,
        "native_pdf_attached": bool(slot_pdf_bytes),
        "models_used": sorted({str(t.get("model") or "") for t in telemetry if t.get("model")}),
        "total_tokens": sum(int(t.get("total_tokens") or 0) for t in telemetry),
        "fleet_calls": [{"stage": t.get("stage"), "model": t.get("model"), "lane_id": t.get("slot_id"), "is_success": bool(t.get("is_success")), "total_tokens": int(t.get("total_tokens") or 0), "latency_ms": int(t.get("latency_ms") or 0)} for t in telemetry],
    }
    return _normalize_ai_comparison(parsed), meta
