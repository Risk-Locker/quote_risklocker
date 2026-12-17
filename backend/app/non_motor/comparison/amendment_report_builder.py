"""AI-first Amendment Report builder with page citation resolution (zero regex)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.non_motor.comparison.formatters import evaluate_period_continuity_by_slot, evaluate_quote_policy_period
from app.non_motor.comparison.pair_diff_helper import build_focused_pair_view
from app.non_motor.comparison.pdf_occurrence_finder import find_value_occurrences_in_pdf
from app.non_motor.ledger.benchmarks import load_clause_rules
from app.non_motor.models import NonMotorSession
from app.non_motor.sessions.session_crud_service import get_active_session
from app.non_motor.sessions.slot_document_service import fetch_slot_pdf_bytes
from app.shared.text_utils import normalize_whitespace

_IGNORED_REF_LABELS = {"Insurer", "Policy / Quote No.", "Date of Issue", "Account / Product / Inv.", "Basic Rate"}


def _resolve_pair_slots(session_obj: NonMotorSession, pair: str) -> tuple[str, str, str]:
    ready = {d.slot: d for d in (session_obj.documents or []) if d.deleted_at is None and d.extraction_status == "ready"}
    clean = (pair or "auto").strip().lower()
    if clean == "quote_vs_policy" and "renewal_quotation" in ready and "renewal_policy" in ready:
        return "quote_vs_policy", "renewal_quotation", "renewal_policy"
    if clean == "existing_vs_quote" and "existing_policy" in ready and "renewal_quotation" in ready:
        return "existing_vs_quote", "existing_policy", "renewal_quotation"
    if clean == "existing_vs_policy" and "existing_policy" in ready and "renewal_policy" in ready:
        return "existing_vs_policy", "existing_policy", "renewal_policy"
    if "renewal_quotation" in ready and "renewal_policy" in ready:
        return "quote_vs_policy", "renewal_quotation", "renewal_policy"
    if "existing_policy" in ready and "renewal_quotation" in ready:
        return "existing_vs_quote", "existing_policy", "renewal_quotation"
    return "existing_vs_policy", "existing_policy", "renewal_policy" if "renewal_policy" in ready else "renewal_quotation"


def _check_quote_policy_period(slot_payloads: dict[str, dict[str, Any]]) -> tuple[str | None, bool]:
    res = evaluate_quote_policy_period(slot_payloads)
    return res["text"], bool(res["is_mismatch"])


def _collect_ai_findings_and_citations(
    session_obj: NonMotorSession,
    target_slot: str,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    ai_comp = session_obj.comparison_payload if isinstance(session_obj.comparison_payload, dict) else {}
    raw_findings = ai_comp.get("crucial_findings") or []
    issues: list[dict[str, Any]] = []
    citations_map: dict[str, list[dict[str, Any]]] = {}
    for f in raw_findings:
        if not isinstance(f, dict) or not f.get("title"):
            continue
        sev = str(f.get("severity") or "warning").lower()
        if sev not in ("critical", "warning"):
            continue
        cits = [
            {"page": int(c["page_number"]), "snippet": str(c.get("label") or f["title"]), "exact": False}
            for c in (f.get("citations") or [])
            if isinstance(c, dict) and isinstance(c.get("page_number"), int) and not isinstance(c.get("page_number"), bool) and c["page_number"] > 0 and (c.get("slot") in (None, target_slot))
        ]
        qid = str(f.get("id") or f["title"])
        citations_map[qid] = cits
        issues.append({
            "id": f"ai:{qid}", "category": str(f.get("category") or "AI Audit"),
            "severity": sev, "field": str(f["title"]),
            "found": str(f.get("found_in_target") or f.get("detail") or "See AI detail"),
            "expected": str(f.get("expected_from_baseline") or f.get("impact") or "Verify against baseline"),
            "delta": None, "search_query": qid,
        })
    return issues, citations_map


def _collect_must_check_issues(
    rows: list[dict[str, Any]],
    base_slot: str,
    target_slot: str,
) -> tuple[list[dict[str, Any]], set[str], set[str], int]:
    issues: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    seen_keys: set[str] = set()
    matched = 0
    for r in rows:
        seen_labels.add(r["label"])
        if r.get("key"):
            seen_keys.add(str(r["key"]))
        if r["status"] not in ("mismatch", "changed", "critical"):
            matched += 1
            continue
        bv, tv = r["values"].get(base_slot) or "Missing", r["values"].get(target_slot) or "Missing"
        sev = "critical" if r["key"] in ("chargeable_perils", "policy_period", "situation_of_risk", "sum_insured_totals") else "warning"
        issues.append({"id": f"mc:{r['key']}", "category": "Must-Check", "severity": sev, "field": r["label"], "found": tv, "expected": bv, "delta": r.get("delta_text"), "search_query": tv if tv != "Missing" else ""})
    return issues, seen_labels, seen_keys, matched


def _collect_field_diff_issues(
    rows: list[dict[str, Any]],
    seen_labels: set[str],
    seen_keys: set[str],
) -> tuple[list[dict[str, Any]], int]:
    issues: list[dict[str, Any]] = []
    matched = 0
    for f in rows:
        is_mat = f.get("is_material", f.get("changed"))
        if f["label"] in _IGNORED_REF_LABELS or f["label"] in seen_labels or (f.get("key") and str(f["key"]) in seen_keys) or not is_mat:
            matched += 0 if is_mat else 1
            continue
        issues.append({"id": f"fd:{f['label']}", "category": "Field Diff", "severity": "warning", "field": f["label"], "found": f["target_value"] or "Missing", "expected": f["base_value"] or "Missing", "delta": None, "search_query": f["target_value"] or ""})
    return issues, matched


def _collect_pair_issues(
    session_obj: NonMotorSession,
    pair_view: dict[str, Any],
    base_slot: str,
    target_slot: str,
) -> tuple[list[dict[str, Any]], int, dict[str, list[dict[str, Any]]]]:
    ai_issues, citations_map = _collect_ai_findings_and_citations(session_obj, target_slot)
    if ai_issues:
        matched = sum(1 for r in pair_view["must_check_rows"] if r["status"] not in ("mismatch", "changed", "critical"))
        return ai_issues, matched, citations_map

    issues, seen_labels, seen_keys, matched = _collect_must_check_issues(pair_view["must_check_rows"], base_slot, target_slot)
    fd_issues, fd_matched = _collect_field_diff_issues(pair_view["field_diffs"], seen_labels, seen_keys)
    issues.extend(fd_issues)
    matched += fd_matched
    for p in pair_view["peril_diffs"]:
        if p["status"] == "match":
            matched += 1
            continue
        issues.append({"id": f"pr:{p['key']}", "category": "Perils & Clauses", "severity": "critical" if p["charge_type"] == "chargeable" else "warning", "field": f"{p.get('canonical_code') or ''} {p['title']}".strip(), "found": p["values"].get(target_slot) or "Not Included", "expected": p["values"].get(base_slot) or "Not Included", "delta": p["status"].upper(), "search_query": p.get("canonical_code") or p["title"]})
    for prop in pair_view["property_item_diffs"]:
        if prop["status"] == "match":
            matched += 1
            continue
        issues.append({"id": f"pi:{prop['key']}", "category": "Property Items", "severity": "warning", "field": f"{prop['item_no']} {prop['title']}".strip(), "found": prop["values"].get(target_slot) or "Missing", "expected": prop["values"].get(base_slot) or "Missing", "delta": "CHANGED", "search_query": prop["title"]})
    for w in (session_obj.warnings or []):
        if w.status == "open":
            issues.append({"id": f"wrn:{w.id}", "category": "Warning", "severity": w.severity, "field": w.title, "found": w.detail or w.title, "expected": "Resolve / Confirm", "delta": w.warning_type, "search_query": ""})
    return issues, matched, {}


def _format_report_texts(
    session_obj: NonMotorSession,
    pair_key: str,
    target_doc_name: str,
    issues: list[dict[str, Any]],
) -> dict[str, str]:
    label_map = {"existing_vs_quote": "Renewal Quotation vs Existing Policy", "quote_vs_policy": "Issued Policy vs Checked Renewal Quote", "existing_vs_policy": "Issued Policy vs Existing Policy"}
    pol = session_obj.existing_policy_no or session_obj.renewal_quote_no or session_obj.title
    ins = session_obj.insured_name or session_obj.title
    hdr = [f"NON-MOTOR AMENDMENT / ISSUE LIST ({label_map.get(pair_key, pair_key)})", f"Policy / Ref : {pol} | Insured: {ins}", f"PDF Checked  : {target_doc_name} | Flagged Issues: {len(issues)}", "=" * 84]
    if not issues:
        clean_msg = "\n".join([*hdr, "ALL CHECKS PASSED - Zero discrepancies found against baseline."])
        return {"notepad_text": clean_msg, "email_text": clean_msg, "tsv_text": "No issues flagged"}

    rows_txt = ["No | Item / Field                 | Found in PDF (Wrong)          | Should Be (Correct)           | Pages Found", "-" * 84]
    checklist, email_bullets, tsv = [], [f"Hi Team, kindly assist to amend the following {len(issues)} item(s) for {ins} ({pol}) in {target_doc_name}:", ""], ["#\tCategory\tField\tFound in PDF\tShould Be\tPages Found"]
    for idx, iss in enumerate(issues, start=1):
        pages = ", ".join(f"p.{o['page']}" for o in iss.get("occurrences") or []) or "-"
        fld, fnd, exp = normalize_whitespace(iss["field"])[:28], normalize_whitespace(iss["found"])[:29], normalize_whitespace(iss["expected"])[:29]
        rows_txt.append(f"{str(idx).ljust(2)} | {fld.ljust(28)} | {fnd.ljust(29)} | {exp.ljust(29)} | {pages}")
        occ_cnt = len(iss.get("occurrences") or [])
        loc_note = f" [{occ_cnt} place(s): {pages}]" if occ_cnt else ""
        checklist.append(f"{idx}. {iss['field']}{loc_note}\n   - Found  : {iss['found']}\n   - Target : {iss['expected']}")
        email_bullets.append(f"{idx}. {iss['field']}: Currently shows \"{iss['found']}\" -> kindly update to \"{iss['expected']}\"{loc_note}.")
        tsv.append(f"{idx}\t{iss['category']}\t{iss['field']}\t{iss['found']}\t{iss['expected']}\t{pages}")
    notepad = "\n".join([*hdr, *rows_txt, "", "DETAILED CHECKLIST (COPY & PASTE)", "-" * 84, *checklist])
    return {"notepad_text": notepad, "email_text": "\n".join(email_bullets), "tsv_text": "\n".join(tsv)}


def build_amendment_report(
    db: Session,
    settings: Settings,
    *,
    session_id: str,
    pair: str = "auto",
) -> dict[str, Any]:
    """Generate actionable issues list from AI audit + citations with zero regex."""
    session_obj = get_active_session(db, session_id)
    pair_key, base_slot, target_slot = _resolve_pair_slots(session_obj, pair)
    slot_docs = {d.slot: d for d in (session_obj.documents or []) if d.deleted_at is None}
    payloads = {s: d.extracted_payload for s, d in slot_docs.items() if d.extraction_status == "ready" and isinstance(d.extracted_payload, dict)}
    if pair_key == "quote_vs_policy":
        p_delta, p_bad = _check_quote_policy_period(payloads)
    else:
        slot_p = (evaluate_period_continuity_by_slot(payloads).get(target_slot) or {})
        p_delta, p_bad = slot_p.get("text"), bool(slot_p.get("is_mismatch"))
    saved_ai = session_obj.comparison_payload if isinstance(session_obj.comparison_payload, dict) else None
    pair_view = build_focused_pair_view(payloads, load_clause_rules(db), base_slot=base_slot, target_slot=target_slot, period_delta=p_delta, period_mismatch=p_bad, ai_comparison=saved_ai)
    if not pair_view:
        texts = _format_report_texts(session_obj, pair_key, "N/A", [])
        return {"session_id": str(session_obj.id), "pair": pair_key, "base_slot": base_slot, "target_slot": target_slot, "pdf_scanned": False, "issue_count": 0, "matched_count": 0, "issues": [], **texts}

    issues, matched_count, citations_map = _collect_pair_issues(session_obj, pair_view, base_slot, target_slot)
    target_doc = slot_docs.get(target_slot)
    pdf_bytes: bytes | None = None
    if target_doc is not None:
        try:
            pdf_bytes, _ = fetch_slot_pdf_bytes(db, settings, session_id=session_id, slot=target_slot)
        except AppError:
            pdf_bytes = None
    fb_pages = ((target_doc.extracted_payload or {}).get("policy_summary") or {}).get("source_pages") if target_doc else []
    page_logs = ((target_doc.extracted_payload or {}).get("page_logs") or []) if target_doc else []
    scan = find_value_occurrences_in_pdf(pdf_bytes, [i["search_query"] for i in issues if i["search_query"]], fallback_pages=fb_pages or [], page_logs=page_logs, ai_citations=citations_map)
    for iss in issues:
        occs = scan["matches"].get(iss.pop("search_query", ""), [])
        iss["occurrences"], iss["occurrence_count"] = occs, len(occs)
    texts = _format_report_texts(session_obj, pair_key, target_doc.original_filename if target_doc else target_slot, issues)
    return {
        "session_id": str(session_obj.id), "pair": pair_key, "base_slot": base_slot, "target_slot": target_slot,
        "pdf_scanned": bool(scan["scanned"]), "total_pages": int(scan["total_pages"] or 0),
        "issue_count": len(issues), "matched_count": matched_count, "issues": issues, **texts,
    }
