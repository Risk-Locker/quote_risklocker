"""Permanent 10-Insurer Ground-Truth Corpus Scorer, Baseline Auditor & 3-Pass Re-Detect Runner.

Strictly operates ONLY against localhost PostgreSQL clones, localhost backend APIs,
and the localhost storage proxy (127.0.0.1 / localhost).

Modes:
  --mode verify-readiness  Check manifest, Ground-Truth JSONs, and local PDF availability.
  --mode audit-existing    Zero-token DB hygiene & consistency audit across selected cases.
  --mode live-batch        Full upload -> poll -> score -> 3-Pass Re-Detect test run (Phase 4).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.parse import urlparse
import uuid

import fitz
import httpx
import psycopg
from psycopg.rows import dict_row

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VAULT = ROOT / ".qc-tmp" / "corpus-vault"
DEFAULT_DB_URL = "postgresql://postgres@127.0.0.1:55432/risklocker_qa"
DEFAULT_OUT_DIR = ROOT / ".qc-tmp" / "qa-runs"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def normalize_local_dsn(raw_url: str) -> str:
    dsn = (raw_url or "").strip()
    if dsn.startswith("postgresql+psycopg://"):
        dsn = "postgresql://" + dsn[len("postgresql+psycopg://"):]
    parsed = urlparse(dsn)
    host = (parsed.hostname or "").lower()
    if host not in LOCAL_HOSTS:
        raise RuntimeError(f"Safety block: DB URL must target localhost (got host='{host}').")
    return dsn


def normalize_local_http_url(raw_url: str) -> str:
    url = (raw_url or "").strip().rstrip("/")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in LOCAL_HOSTS:
        raise RuntimeError(f"Safety block: HTTP URL must target localhost (got '{raw_url}').")
    return url


def _to_dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    s = re.sub(r"[^0-9.\-]", "", str(val))
    if not s:
        return None
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _norm_txt(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip()).upper()


def _norm_plate(val: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(val or "").strip().upper())


def score_case_against_ground_truth(gt: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    """Compare extracted session/workspace snapshot against a Ground-Truth Answer Key JSON."""
    if gt.get("verification_status") != "verified_from_source_pdf":
        return {
            "passed": False,
            "mismatches": [
                {
                    "field": "ground_truth.verification_status",
                    "expected": "verified_from_source_pdf",
                    "actual": str(gt.get("verification_status") or "missing"),
                    "reason": "Ground Truth has not been read directly from the real source PDF yet — self-grading against old DB values is blocked",
                }
            ],
            "comparison_rows": [],
        }

    mismatches: list[dict[str, Any]] = []
    comparison_rows: list[dict[str, str]] = []

    exp_id = gt.get("expected_identity") or {}
    act_id = actual.get("identity") or {}
    exp_terms = gt.get("expected_policy_terms") or {}
    act_terms = actual.get("policy_terms") or {}
    exp_cost = gt.get("expected_costing") or {}
    act_cost = actual.get("costing") or {}
    exp_ben = gt.get("expected_benefits") or {}
    act_ben = actual.get("benefits") or {}

    def _check_str(section: str, key: str, e_val: Any, a_val: Any, norm_fn=_norm_txt) -> None:
        if e_val in (None, ""):
            return
        en = norm_fn(e_val)
        an = norm_fn(a_val)
        ok = (en == an)
        comparison_rows.append({"field": f"{section}.{key}", "expected": str(e_val), "actual": str(a_val or ""), "match": "PASS" if ok else "FAIL"})
        if not ok:
            mismatches.append({"field": f"{section}.{key}", "expected": str(e_val), "actual": str(a_val or ""), "reason": "Text mismatch"})

    # 1. Identity exactness & anti-chassis-in-plate guard
    _check_str("identity", "customer_name", exp_id.get("customer_name"), act_id.get("customer_name"))
    _check_str("identity", "vehicle_type", exp_id.get("vehicle_type"), act_id.get("vehicle_type"))
    _check_str("identity", "car_brand", exp_id.get("car_brand"), act_id.get("car_brand"))
    _check_str("identity", "car_model", exp_id.get("car_model"), act_id.get("car_model"))
    _check_str("identity", "engine_capacity_unit", exp_id.get("engine_capacity_unit"), act_id.get("engine_capacity_unit"))
    _check_str("identity", "engine_capacity_value", exp_id.get("engine_capacity_value"), act_id.get("engine_capacity_value"))

    exp_yr = str(exp_id.get("manufacture_year") or "").strip()
    act_yr = str(act_id.get("manufacture_year") or "").strip()
    if exp_yr:
        ok_yr = (exp_yr == act_yr)
        comparison_rows.append({"field": "identity.manufacture_year", "expected": exp_yr, "actual": act_yr, "match": "PASS" if ok_yr else "FAIL"})
        if not ok_yr:
            mismatches.append({"field": "identity.manufacture_year", "expected": exp_yr, "actual": act_yr, "reason": "Year mismatch"})

    exp_plate = str(exp_id.get("vehicle_no") or "").strip()
    act_plate = str(act_id.get("vehicle_no") or "").strip()
    act_chassis = str(act_id.get("chassis_no") or "").strip()
    if exp_plate:
        if _norm_txt(exp_plate) in {"NA", "N/A", "NONE", "UNPLATED"}:
            ok_pl = _norm_txt(act_plate) in {"", "NA", "N/A", "NONE", "UNPLATED"}
            if act_chassis and _norm_plate(act_plate) == _norm_plate(act_chassis):
                ok_pl = False
                mismatches.append({"field": "identity.vehicle_no", "expected": "N/A (unplated)", "actual": act_plate, "reason": "Chassis number leaked into vehicle plate"})
        else:
            ok_pl = (_norm_plate(exp_plate) == _norm_plate(act_plate))
        comparison_rows.append({"field": "identity.vehicle_no", "expected": exp_plate, "actual": act_plate, "match": "PASS" if ok_pl else "FAIL"})
        if not ok_pl and not any(m["field"] == "identity.vehicle_no" for m in mismatches):
            mismatches.append({"field": "identity.vehicle_no", "expected": exp_plate, "actual": act_plate, "reason": "Plate mismatch"})

    # 2. Policy terms & money exactness (Decimal to 0.01)
    _check_str("policy_terms", "coverage_type", exp_terms.get("coverage_type"), act_terms.get("coverage_type"))
    _check_str("policy_terms", "valuation_type", exp_terms.get("valuation_type"), act_terms.get("valuation_type"))

    money_checks = [
        ("policy_terms", "sum_insured", exp_terms.get("sum_insured"), act_terms.get("sum_insured")),
        ("policy_terms", "ncd_percent", exp_terms.get("ncd_percent"), act_terms.get("ncd_percent")),
        ("policy_terms", "excess_amount", exp_terms.get("excess_amount"), act_terms.get("excess_amount")),
        ("costing", "gross_premium", exp_cost.get("gross_premium"), act_cost.get("gross_premium")),
        ("costing", "total_underwriter_payable", exp_cost.get("total_underwriter_payable"), act_cost.get("total_underwriter_payable")),
        ("costing", "motor_discount_pct", exp_cost.get("motor_discount_pct"), act_cost.get("motor_discount_pct")),
        ("costing", "quotation_discount", exp_cost.get("quotation_discount"), act_cost.get("quotation_discount")),
    ]
    for sec, key, ev, av in money_checks:
        ed = _to_dec(ev)
        if ed is None:
            continue
        ad = _to_dec(av)
        ok = (ad is not None and abs(ed - ad) <= Decimal("0.01"))
        comparison_rows.append({"field": f"{sec}.{key}", "expected": f"{ed:.2f}", "actual": f"{ad:.2f}" if ad is not None else str(av or ""), "match": "PASS" if ok else "FAIL"})
        if not ok:
            reason = "Money mismatch"
            if key == "total_underwriter_payable" and ad is not None and ad > ed:
                reason = f"Underwriter payable inflated by RM {(ad - ed):.2f} (check Windscreen/addon double-add)"
            mismatches.append({"field": f"{sec}.{key}", "expected": f"{ed:.2f}", "actual": f"{ad:.2f}" if ad is not None else str(av or ""), "reason": reason})

    # 3. Benefits: zero missing paid addons, zero hallucinated must_not_extract benefits
    act_foc = {str(x.get("concept") or "").strip().lower() for x in (act_ben.get("foc_benefits") or []) if str(x.get("concept") or "").strip()}
    act_paid = {str(x.get("concept") or "").strip().lower(): x for x in (act_ben.get("purchased_addons") or []) if str(x.get("concept") or "").strip()}
    act_all = act_foc | set(act_paid.keys())

    for addon in exp_ben.get("expected_purchased_addons") or []:
        ck = str(addon.get("concept") or "").strip().lower()
        if not ck:
            continue
        if ck not in act_paid:
            mismatches.append({"field": f"benefits.purchased[{ck}]", "expected": f"present (cost {addon.get('cost', '')})", "actual": "MISSING", "reason": "Expected purchased add-on missing"})
            comparison_rows.append({"field": f"benefits.{ck}", "expected": "Purchased", "actual": "Missing", "match": "FAIL"})
        else:
            exp_c = _to_dec(addon.get("cost"))
            act_c = _to_dec(act_paid[ck].get("cost"))
            if exp_c is not None and act_c is not None and abs(exp_c - act_c) > Decimal("0.01"):
                mismatches.append({"field": f"benefits.purchased[{ck}].cost", "expected": f"{exp_c:.2f}", "actual": f"{act_c:.2f}", "reason": "Add-on price mismatch"})
                comparison_rows.append({"field": f"benefits.{ck}.cost", "expected": f"{exp_c:.2f}", "actual": f"{act_c:.2f}", "match": "FAIL"})

    for forbidden in exp_ben.get("must_not_extract_benefits") or []:
        fk = str(forbidden or "").strip().lower()
        if fk and fk in act_all:
            mismatches.append({"field": f"benefits.forbidden[{fk}]", "expected": "NOT extracted", "actual": "Extracted", "reason": "False benefit pulled from wording/brochure"})
            comparison_rows.append({"field": f"benefits.no_{fk}", "expected": "Absent", "actual": "Extracted", "match": "FAIL"})

    return {
        "passed": len(mismatches) == 0,
        "mismatches": mismatches,
        "comparison_rows": comparison_rows,
    }


def compare_pass_stability(
    pass1: dict[str, Any],
    pass2: dict[str, Any],
    pass3: dict[str, Any],
    staff_edits: dict[str, Any],
) -> dict[str, Any]:
    """Verify Pass 2 matches Pass 1 100%, and Pass 3 preserves staff edits without PDF drift."""
    errors: list[str] = []

    def _pdf_core(snap: dict[str, Any]) -> dict[str, Any]:
        return {
            "identity": snap.get("identity") or {},
            "policy_terms": snap.get("policy_terms") or {},
            "costing": snap.get("costing") or {},
            "benefits": snap.get("benefits") or {},
            "tenure_id": snap.get("tenure_id"),
        }

    c1 = _pdf_core(pass1)
    c2 = _pdf_core(pass2)
    c3 = _pdf_core(pass3)

    if c1 != c2:
        for k in c1:
            if c1[k] != c2[k]:
                errors.append(f"Pass 2 drifted from Pass 1 in '{k}': expected {c1[k]} got {c2[k]}")

    if c1 != c3:
        for k in c1:
            if c1[k] != c3[k]:
                errors.append(f"Pass 3 Re-Detect altered PDF/Ledger '{k}': expected {c1[k]} got {c3[k]}")

    p3_ledger = pass3.get("ledger_ops") or {}
    for k, expected_val in (staff_edits or {}).items():
        actual_val = p3_ledger.get(k)
        if isinstance(expected_val, bool):
            ok = (bool(actual_val) is expected_val)
        else:
            ed = _to_dec(expected_val)
            ad = _to_dec(actual_val)
            if ed is not None and ad is not None:
                ok = (abs(ed - ad) <= Decimal("0.01"))
            else:
                ok = (_norm_txt(expected_val) == _norm_txt(actual_val))
        if not ok:
            errors.append(f"Pass 3 Re-Detect overwrote staff edit '{k}': expected '{expected_val}', got '{actual_val}'")

    return {"passed": len(errors) == 0, "errors": errors}


def format_defect_card_markdown(
    defect_id: str,
    title: str,
    severity: str,
    where: str,
    insurer_case: str,
    what_happened: str,
    what_should_happen: str,
    repro_steps: list[str],
    comparison_rows: list[dict[str, str]],
    domino_note: str,
    technical_ref: str,
) -> str:
    """Format an issue strictly per docs/testing/05-VISUAL-PROOF-AND-DEFECT-STANDARD.md."""
    lines = [
        f"### Defect `{defect_id}`: {title} (`{severity}`)",
        f"- **Where:** {where} · **Insurer / Case:** {insurer_case}",
        f"- **What Happened (Plain English):** {what_happened}",
        f"- **What Should Happen:** {what_should_happen}",
        "- **Exact Steps to Reproduce:**",
    ]
    for idx, step in enumerate(repro_steps, start=1):
        lines.append(f"  {idx}. {step}")
    if comparison_rows:
        lines.extend([
            "- **Side-by-Side Proof:**",
            "",
            "| Field / Metric | Expected (PDF / Ground Truth) | Actual System Output | Match |",
            "| :--- | :--- | :--- | :---: |",
        ])
        for row in comparison_rows:
            lines.append(f"| {row['field']} | {row['expected']} | {row['actual']} | **{row['match']}** |")
        lines.append("")
    lines.extend([
        f"- **Domino Check:** {domino_note}",
        f"- **Technical Reference (For Fixing):** `{technical_ref}`",
        "",
    ])
    return "\n".join(lines)


def _cmd_verify_readiness(vault_dir: Path) -> int:
    manifest_file = vault_dir / "corpus_manifest.json"
    summary_file = vault_dir / "coverage_summary.json"
    if not manifest_file.is_file() or not summary_file.is_file():
        raise FileNotFoundError(f"Missing corpus files in {vault_dir}. Run commands/corpus-discover.py first.")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    summary = json.loads(summary_file.read_text(encoding="utf-8"))
    cases = manifest.get("cases") or []
    gt_root = vault_dir / "ground-truth"
    pdf_root = vault_dir / "pdfs"
    inspect_root = vault_dir / "pdf-inspect"

    stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"total": 0, "pdf_cached": 0, "inspect_ready": 0, "locked": 0, "next_pending": None}
    )
    gt_found = 0
    for c in cases:
        slug = c["insurer_slug"]
        cid = c["case_id"]
        st = stats[slug]
        st["total"] += 1

        pdf_p = pdf_root / slug / f"{cid}.pdf"
        if pdf_p.is_file() and pdf_p.stat().st_size > 100:
            st["pdf_cached"] += 1

        insp_txt = inspect_root / slug / cid / "raw_pdf_pages.txt"
        insp_png = inspect_root / slug / cid / "page_1.png"
        if insp_txt.is_file() and insp_png.is_file():
            st["inspect_ready"] += 1

        gt_p = gt_root / slug / f"{cid}.json"
        is_locked = False
        if gt_p.is_file():
            gt_found += 1
            gt_obj = json.loads(gt_p.read_text(encoding="utf-8"))
            if gt_obj.get("verification_status") == "verified_from_source_pdf":
                is_locked = True
                st["locked"] += 1
        if not is_locked and st["next_pending"] is None:
            st["next_pending"] = cid

    total_n = len(cases)
    tot_cached = sum(v["pdf_cached"] for v in stats.values())
    tot_inspect = sum(v["inspect_ready"] for v in stats.values())
    tot_locked = sum(v["locked"] for v in stats.values())

    clone_exists = (ROOT / ".qc-tmp" / "qa-clone" / "pgdata").exists()
    proxy_log = ROOT / ".qc-tmp" / "qa-clone" / "proxy_ops.jsonl"
    upstream_mut = 0
    proxy_ops = 0
    if proxy_log.is_file():
        for ln in proxy_log.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                proxy_ops += 1
                if json.loads(ln).get("upstream_mutated") is not False:
                    upstream_mut += 1

    print(f"RiskLocker Testing Loadout ({summary.get('selection_mode', 'exhaustive')} mode | clone_pgdata={clone_exists} | proxy_ops={proxy_ops}, upstream_mutated={upstream_mut}):")
    print(f"  Totals: PDFs Cached={tot_cached}/{total_n} | Inspect Ready={tot_inspect}/{total_n} | Stage 1 Master Keys Locked={tot_locked}/{total_n}")
    print("")
    print(f"  {'Insurer':20s} | {'PDFs':>5s} | {'Cached':>6s} | {'Inspect':>7s} | {'Stage 1 Locked':>14s} | Next Pending Case")
    print(f"  {'-'*20}-+-{'-'*5}-+-{'-'*6}-+-{'-'*7}-+-{'-'*14}-+-{'-'*20}")
    for slug in sorted(stats.keys()):
        v = stats[slug]
        nxt = v["next_pending"] or "ALL LOCKED"
        print(f"  {slug:20s} | {v['total']:5d} | {v['pdf_cached']:6d} | {v['inspect_ready']:7d} | {v['locked']:6d}/{v['total']:<7d} | {nxt}")
    print("")
    if tot_locked < total_n:
        print(f"Next Step: Stage 1 (Read actual PDFs directly in pdf-inspect/ and lock Master Answer Keys — {total_n - tot_locked} remaining).")
    else:
        print("Next Step: Stage 2 READY (All 307 Master Answer Keys locked — run RiskLocker live-batch + UI/DB/Visual checks).")
    return 0


def _cmd_audit_existing(db_url: str, vault_dir: Path, out_dir: Path) -> int:
    """Zero-token baseline integrity scan over selected Ground-Truth sessions inside cloned DB."""
    dsn = normalize_local_dsn(db_url)
    manifest = json.loads((vault_dir / "corpus_manifest.json").read_text(encoding="utf-8"))
    cases = manifest.get("cases") or []
    sids = [c["session_id"] for c in cases]
    case_by_sid = {c["session_id"]: c for c in cases}

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    s.id::text AS session_id,
                    s.draft_id::text AS draft_id,
                    s.tenure_id::text AS tenure_id,
                    s.document_type,
                    ic.slug AS company_slug,
                    qd.fields,
                    it.vehicle_no AS it_vehicle_no,
                    it.coverage_type AS it_coverage_type,
                    it.include_road_tax,
                    it.include_runner_fee,
                    tv.vehicle_no AS tv_vehicle_no,
                    tv.chassis_no AS tv_chassis_no,
                    tv.manufacture_year AS tv_year,
                    tv.engine_cc AS tv_engine_cc,
                    tv.vehicle_type AS tv_vehicle_type
                FROM public.sessions s
                LEFT JOIN public.quotation_drafts qd ON qd.id = s.draft_id
                LEFT JOIN public.insurance_companies ic ON ic.id = qd.company_id
                LEFT JOIN public.insurance_tenures it ON it.id = s.tenure_id
                LEFT JOIN public.tracked_vehicles tv ON tv.id = COALESCE(s.tracked_vehicle_id, it.tracked_vehicle_id)
                WHERE s.id::text = ANY(%s)
                """,
                (sids,),
            )
            rows = list(cur.fetchall())

            cur.execute(
                """
                SELECT
                    dbs.draft_id::text AS draft_id,
                    dbs.cost_status,
                    dbs.label_override,
                    dbs.typed_value_override,
                    bc.concept_key,
                    bc.label AS concept_label,
                    co.typed_value AS offering_typed_val,
                    co.display_value AS offering_display_val
                FROM public.draft_benefit_selections dbs
                LEFT JOIN public.benefit_concepts bc ON bc.id = dbs.concept_id
                LEFT JOIN public.catalog_offerings co ON co.id = dbs.catalog_offering_id
                WHERE dbs.state = 'current'
                  AND dbs.draft_id IN (SELECT draft_id FROM public.sessions WHERE id::text = ANY(%s) AND draft_id IS NOT NULL)
                """,
                (sids,),
            )
            sels_by_draft: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for sr in cur.fetchall():
                sels_by_draft[str(sr["draft_id"])].append(dict(sr))

    findings: list[dict[str, Any]] = []
    by_category: Counter[str] = Counter()

    def _fval(fields: dict[str, Any], *keys: str) -> str:
        for k in keys:
            v = fields.get(k)
            val = v.get("value") if isinstance(v, dict) else v
            if val is not None and str(val).strip():
                return str(val).strip()
        return ""

    for r in rows:
        sid = str(r["session_id"])
        case = case_by_sid[sid]
        cid = case["case_id"]
        ins = case["insurer_slug"]
        fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
        draft_sels = sels_by_draft.get(str(r.get("draft_id") or ""), [])

        # Check 1: Chassis leaked into vehicle_no
        vno = _fval(fields, "vehicle_no") or str(r.get("tv_vehicle_no") or "")
        ch = _fval(fields, "chassis_no") or str(r.get("tv_chassis_no") or "")
        if vno and ch and _norm_plate(vno) == _norm_plate(ch):
            by_category["chassis_in_plate"] += 1
            findings.append({"case_id": cid, "insurer": ins, "category": "chassis_in_plate", "detail": "Vehicle plate field equals chassis number instead of N/A"})

        # Check 2: Commercial / Lorry or A/C-permit RT/RF defaulting ON vs missing capacity unit
        cap_raw = _fval(fields, "engine_cc", "engine_capacity") or str(r.get("tv_engine_cc") or "")
        if cap_raw and not re.search(r"(?:cc|kw|w|kg|ton)", cap_raw, re.IGNORECASE):
            # Missing unit or raw integer only in tracked_vehicle
            if "veh:ev" in case.get("tags", []) or "veh:commercial_lorry" in case.get("tags", []):
                by_category["missing_capacity_unit"] += 1
                findings.append({"case_id": cid, "insurer": ins, "category": "missing_capacity_unit", "detail": f"EV/Lorry capacity '{cap_raw}' lacks explicit unit (kW/KG/TON)"})

        # Check 3: Betterment waiver claimed on 16+ year vehicle
        yr_raw = str(r.get("tv_year") or _fval(fields, "manufacture_year") or "").strip()
        age = (2026 - int(yr_raw)) if yr_raw.isdigit() and 1980 <= int(yr_raw) <= 2030 else None
        for s in draft_sels:
            ck = str(s.get("concept_key") or "").lower()
            lbl = str(s.get("label_override") or s.get("concept_label") or "").lower()
            if age is not None and age >= 16 and ("betterment" in ck or "betterment" in lbl):
                by_category["betterment_on_16plus_car"] += 1
                findings.append({"case_id": cid, "insurer": ins, "category": "betterment_on_16plus_car", "detail": f"Betterment benefit active on {age}-year-old vehicle ({yr_raw})"})
                break

        # Check 4: Towing currency/unit anomaly (e.g. RM 15 premium saved as towing limit or RM 365 instead of 365 km)
        for s in draft_sels:
            ck = str(s.get("concept_key") or "").lower()
            lbl = str(s.get("label_override") or s.get("concept_label") or "").lower()
            if ck == "towing" or ("towing" in lbl and "battery" not in lbl):
                tv = s.get("typed_value_override") or s.get("offering_typed_val")
                if isinstance(tv, dict):
                    disp = str(tv.get("display_text") or "")
                    sem = str(tv.get("semantic_role") or "")
                    cur = str(tv.get("currency") or "")
                    if sem == "premium" or (cur == "MYR" and ins in {"amassurance", "etiqa", "takaful-malaysia", "liberty"}):
                        by_category["towing_value_anomaly"] += 1
                        findings.append({"case_id": cid, "insurer": ins, "category": "towing_value_anomaly", "detail": f"Towing stored with suspicious money/premium value ('{disp}', role={sem or 'limit'})"})

        # Check 5: Unplated or missing total_amount in quotation_drafts
        tot_raw = _fval(fields, "total_amount", "gross_premium")
        if tot_raw == "":
            by_category["missing_total_amount"] += 1
            findings.append({"case_id": cid, "insurer": ins, "category": "missing_total_amount", "detail": "Draft fields missing total_amount/gross_premium"})

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "scanned_cases": len(rows),
        "finding_count": len(findings),
        "counts_by_category": dict(by_category),
        "findings": findings,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    json_out = out_dir / "corpus_baseline_audit.json"
    md_out = out_dir / "corpus_baseline_audit.md"
    json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# Corpus Baseline Integrity Audit (Zero-Token Cloned DB Scan)",
        "",
        f"> **Scanned Cases:** `{len(rows)}` selected corpus cases · **Pre-Existing Anomalies Flagged:** `{len(findings)}` (strictly anonymized — zero customer PII)",
        "",
        "| Anomaly Category | Count | Plain-English Meaning |",
        "| :--- | :---: | :--- |",
        f"| `chassis_in_plate` | {by_category.get('chassis_in_plate', 0)} | Unplated vehicle saved with chassis number inside the plate box instead of `N/A` |",
        f"| `betterment_on_16plus_car` | {by_category.get('betterment_on_16plus_car', 0)} | Car aged 16+ years still carrying a Betterment Waiver benefit |",
        f"| `towing_value_anomaly` | {by_category.get('towing_value_anomaly', 0)} | Towing benefit stored with a rider price (e.g. `RM 15`) or `RM` instead of `km` |",
        f"| `missing_capacity_unit` | {by_category.get('missing_capacity_unit', 0)} | EV or Commercial Lorry missing its `kW` / `KG` / `TON` unit |",
        f"| `missing_total_amount` | {by_category.get('missing_total_amount', 0)} | Draft missing a stored Total Payable amount |",
        "",
        "## Sample Flagged Corpus Case IDs (Anonymized)",
        "",
        "| Case ID | Insurer | Issue Type | Finding |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for f in findings[:40]:
        md_lines.append(f"| `{f['case_id']}` | `{f['insurer']}` | `{f['category']}` | {f['detail']} |")
    md_lines.append("")
    md_out.write_text("\n".join(md_lines), encoding="utf-8")

    print(f"Baseline Audit Scanned {len(rows)} cases -> {len(findings)} pre-existing findings: {dict(by_category)}")
    print(f"Saved: {md_out} and {json_out}")
    return 0


def _snapshot_to_actual(ws: dict[str, Any], comp: dict[str, Any] | None) -> dict[str, Any]:
    draft = ws.get("draft") or {}
    sess = ws.get("session") or {}
    fields = draft.get("fields") or {}

    def fv(*keys: str) -> str:
        for k in keys:
            v = fields.get(k)
            val = v.get("value") if isinstance(v, dict) else v
            if val is not None and str(val).strip():
                return str(val).strip()
        return ""

    cap_raw = fv("engine_cc", "engine_capacity", "vehicle_cc")
    cap_unit = "kW" if "kw" in cap_raw.lower() else ("KG" if "kg" in cap_raw.lower() else ("TON" if "ton" in cap_raw.lower() else ("CC" if cap_raw else "")))
    cap_val = re.sub(r"[^0-9.]", "", cap_raw)

    foc: list[dict[str, str]] = []
    paid: list[dict[str, Any]] = []
    for item in (ws.get("benefit_selections") or []):
        ck = str(item.get("concept_key") or item.get("label_override") or "").strip().lower()
        cs = str(item.get("cost_status") or "").lower()
        if cs in {"included", "foc", "bundle_included"}:
            foc.append({"concept": ck})
        else:
            price = item.get("price") or {}
            paid.append({"concept": ck, "cost": price.get("amount") if isinstance(price, dict) else price})

    tenure = (comp or {}).get("tenure") or {}
    return {
        "tenure_id": sess.get("tenure_id"),
        "identity": {
            "customer_name": fv("customer_name", "insured_name"),
            "vehicle_no": fv("vehicle_no", "vehicle_plate", "car_plate"),
            "chassis_no": fv("chassis_no"),
            "vehicle_type": fv("vehicle_type"),
            "car_brand": fv("car_brand"),
            "car_model": fv("car_model"),
            "manufacture_year": fv("manufacture_year", "vehicle_year"),
            "engine_capacity_value": cap_val,
            "engine_capacity_unit": cap_unit,
        },
        "policy_terms": {
            "coverage_type": fv("coverage_type"),
            "valuation_type": fv("valuation_type", "valuation_basis"),
            "sum_insured": fv("coverage_amount", "sum_insured"),
            "ncd_percent": fv("ncd_percent", "ncd_percentage"),
            "excess_amount": fv("excess_amount", "policy_excess"),
        },
        "costing": {
            "gross_premium": fv("premium", "coverage_premium"),
            "total_underwriter_payable": fv("total_amount", "gross_premium"),
            "motor_discount_pct": fv("motor_discount_pct"),
            "quotation_discount": fv("quotation_discount"),
        },
        "benefits": {
            "foc_benefits": foc,
            "purchased_addons": paid,
        },
        "ledger_ops": {
            "road_tax": tenure.get("road_tax"),
            "runner_fee": tenure.get("runner_fee"),
            "include_road_tax": tenure.get("include_road_tax"),
            "include_runner_fee": tenure.get("include_runner_fee"),
            "quotation_discount": tenure.get("quotation_discount"),
            "motor_discount_pct": tenure.get("motor_discount_pct"),
            "sub_agent_name": tenure.get("sub_agent_name"),
        },
    }


def _poll_job(client: httpx.Client, api_url: str, path: str, timeout_s: int = 240) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"{api_url}{path}")
        if r.status_code == 200:
            data = r.json()
            obj = data.get("job") if isinstance(data.get("job"), dict) else data
            st = str(obj.get("state") or "").lower()
            if st in {"completed", "failed", "cancelled"}:
                return obj
        time.sleep(1.5)
    raise TimeoutError(f"Timed out waiting for job status at {path}")


def _cmd_live_batch(args: argparse.Namespace) -> int:
    api_url = normalize_local_http_url(args.api_url)
    proxy_url = normalize_local_http_url(args.proxy_url)
    vault_dir = Path(args.vault_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = json.loads((vault_dir / "corpus_manifest.json").read_text(encoding="utf-8"))
    cases = manifest.get("cases") or []
    if args.insurer:
        cases = [c for c in cases if c["insurer_slug"] == args.insurer]
    if args.case_id:
        cases = [c for c in cases if c["case_id"] == args.case_id]
    if args.limit > 0:
        cases = cases[: args.limit]
    if not cases:
        raise RuntimeError("No matching corpus cases found for live-batch run.")

    if not args.email or not args.password:
        raise RuntimeError("--email and --password are required for --mode live-batch.")

    results: list[dict[str, Any]] = []
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        login_resp = client.post(
            f"{api_url}/api/auth/login",
            json={"email": args.email, "password": args.password},
            headers={"Origin": api_url},
        )
        if login_resp.status_code != 200:
            raise RuntimeError(f"Login failed ({login_resp.status_code}): {login_resp.text[:250]}")
        csrf = client.cookies.get("risklocker_csrf") or ""
        csrf_headers = {"Origin": api_url, **({"X-CSRF-Token": csrf} if csrf else {})}

        for c in cases:
            cid = c["case_id"]
            slug = c["insurer_slug"]
            gt_path = vault_dir / "ground-truth" / slug / f"{cid}.json"
            gt_obj = json.loads(gt_path.read_text(encoding="utf-8")) if gt_path.is_file() else {}
            pdf_path = vault_dir / "pdfs" / slug / f"{cid}.pdf"

            if not pdf_path.is_file() and c.get("storage_path"):
                pr = client.get(f"{proxy_url}/storage/v1/object/{c['storage_bucket']}/{c['storage_path']}")
                if pr.status_code == 200 and len(pr.content) > 50:
                    pdf_path.parent.mkdir(parents=True, exist_ok=True)
                    pdf_path.write_bytes(pr.content)
            if not pdf_path.is_file():
                results.append({"case_id": cid, "insurer": slug, "status": "SKIP_NO_PDF", "error": "PDF file unavailable locally or in proxy cache"})
                continue

            fname = c.get("original_filename") or f"{cid}.pdf"
            files = {"file": (fname, pdf_path.read_bytes(), "application/pdf")}
            form = {"document_type": "covernote" if c["meta"]["doc_type"] == "covernote" else "quotation"}
            up_resp = client.post(
                f"{api_url}/api/uploads",
                data=form,
                files=files,
                headers={**csrf_headers, "Idempotency-Key": f"qa-{cid}-{uuid.uuid4().hex[:8]}"},
            )
            if up_resp.status_code not in {200, 202}:
                results.append({"case_id": cid, "insurer": slug, "status": "FAIL_UPLOAD", "error": up_resp.text[:200]})
                continue
            up_data = up_resp.json()
            sid = up_data["session_id"]
            jid = up_data["job_id"]
            job_res = _poll_job(client, api_url, f"/api/jobs/{jid}")
            if job_res.get("state") != "completed":
                results.append({"case_id": cid, "insurer": slug, "status": "FAIL_EXTRACT_JOB", "error": str(job_res.get("safe_error") or job_res.get("state"))})
                continue

            def _fetch_actual(sess_id: str) -> dict[str, Any]:
                ws = client.get(f"{api_url}/api/sessions/{sess_id}/workspace").json()
                tid = (ws.get("session") or {}).get("tenure_id")
                comp = client.get(f"{api_url}/api/comparison/{tid}").json() if tid else {}
                return _snapshot_to_actual(ws, comp)

            pass1 = _fetch_actual(sid)
            score1 = score_case_against_ground_truth(gt_obj, pass1)
            stability = {"passed": True, "errors": []}

            if args.passes >= 2:
                rd2 = client.post(f"{api_url}/api/sessions/{sid}/redetect", headers=csrf_headers).json()
                _poll_job(client, api_url, f"/api/redetect-jobs/{rd2['job_id']}")
                pass2 = _fetch_actual(sid)

                pass3 = pass2
                staff_edits: dict[str, Any] = {}
                if args.passes >= 3 and pass2.get("tenure_id"):
                    staff_edits = {"road_tax": "123.00", "runner_fee": "45.00", "quotation_discount": "25.00"}
                    client.patch(
                        f"{api_url}/api/tenures/{pass2['tenure_id']}/ledger-fields",
                        json=staff_edits,
                        headers=csrf_headers,
                    )
                    rd3 = client.post(f"{api_url}/api/sessions/{sid}/redetect", headers=csrf_headers).json()
                    _poll_job(client, api_url, f"/api/redetect-jobs/{rd3['job_id']}")
                    pass3 = _fetch_actual(sid)
                stability = compare_pass_stability(pass1, pass2, pass3, staff_edits)

            passed = score1["passed"] and stability["passed"]
            results.append({
                "case_id": cid,
                "insurer": slug,
                "session_id": sid,
                "status": "PASS" if passed else "FAIL",
                "mismatches": score1["mismatches"],
                "stability_errors": stability["errors"],
            })

    out_json = out_dir / "live_batch_scorecard.json"
    out_json.write_text(json.dumps({"timestamp_utc": datetime.now(timezone.utc).isoformat(), "results": results}, indent=2), encoding="utf-8")
    passed_n = sum(1 for r in results if r["status"] == "PASS")
    print(f"Live Batch Complete: {passed_n}/{len(results)} passed -> {out_json}")
    return 0 if passed_n == len(results) else 1


def _download_one_pdf(proxy_url: str, pdf_root: Path, case: dict[str, Any]) -> tuple[str, bool, str]:
    cid = case["case_id"]
    slug = case["insurer_slug"]
    pdf_path = pdf_root / slug / f"{cid}.pdf"
    if pdf_path.is_file() and pdf_path.stat().st_size > 100:
        return cid, True, "cached"
    sp = case.get("storage_path")
    if not sp:
        return cid, False, "no_storage_path"
    with httpx.Client(timeout=45.0) as client:
        resp = client.get(f"{proxy_url}/storage/v1/object/{case['storage_bucket']}/{sp}")
        if resp.status_code != 200 or len(resp.content) < 50:
            return cid, False, f"http_{resp.status_code}"
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        pdf_path.write_bytes(resp.content)
        return cid, True, "downloaded"


def _cmd_prepare_pdf_inspection(args: argparse.Namespace) -> int:
    """Download real source PDFs concurrently via local proxy and render raw text + PNGs for direct PDF reading."""
    proxy_url = normalize_local_http_url(args.proxy_url)
    vault_dir = Path(args.vault_dir).resolve()
    manifest = json.loads((vault_dir / "corpus_manifest.json").read_text(encoding="utf-8"))
    cases = manifest.get("cases") or []
    if args.insurer:
        cases = [c for c in cases if c["insurer_slug"] == args.insurer]
    if args.case_id:
        cases = [c for c in cases if c["case_id"] == args.case_id]
    if args.limit > 0:
        cases = cases[: args.limit]
    if not cases:
        raise RuntimeError("No matching corpus cases found for prepare-pdf-inspection.")

    pdf_root = vault_dir / "pdfs"
    inspect_root = vault_dir / "pdf-inspect"
    ok_n = 0
    dl_fail = 0
    dl_failures: list[tuple[str, str]] = []
    max_pages = max(1, int(args.max_pages))
    force = bool(getattr(args, "force", False))

    dl_ready: dict[str, bool] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_download_one_pdf, proxy_url, pdf_root, c): c for c in cases}
        for fut in as_completed(futures):
            cid, ok, note = fut.result()
            dl_ready[cid] = ok
            if not ok:
                dl_fail += 1
                dl_failures.append((cid, note))

    # Render sequentially with PyMuPDF (thread-safe)
    for c in cases:
        cid = c["case_id"]
        if not dl_ready.get(cid):
            continue
        slug = c["insurer_slug"]
        pdf_path = pdf_root / slug / f"{cid}.pdf"
        out_case_dir = inspect_root / slug / cid
        txt_file = out_case_dir / "raw_pdf_pages.txt"
        png1 = out_case_dir / "page_1.png"
        if not force and txt_file.is_file() and png1.is_file():
            ok_n += 1
            continue

        out_case_dir.mkdir(parents=True, exist_ok=True)
        doc = None
        try:
            doc = fitz.open(str(pdf_path))
            total_p = len(doc)
            text_chunks = [f"FILE: {cid}.pdf | TOTAL_PAGES: {total_p}"]
            for idx in range(total_p):
                p_txt = doc[idx].get_text("text") or ""
                text_chunks.append(f"\n=== PAGE {idx + 1} ===\n{p_txt.strip()}")
                if idx < max_pages:
                    zoom = 1100.0 / max(float(doc[idx].rect.width), 1.0)
                    pix = doc[idx].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                    pix.save(str(out_case_dir / f"page_{idx + 1}.png"))
            txt_file.write_text("\n".join(text_chunks), encoding="utf-8")
            ok_n += 1
        except Exception:
            png1.write_bytes(pdf_path.read_bytes())
            txt_file.write_text(
                f"FILE: {cid} | NON_PDF_OR_IMAGE_SOURCE (see page_1.png directly)\n",
                encoding="utf-8",
            )
            ok_n += 1
        finally:
            if doc is not None:
                doc.close()

    if dl_failures:
        print(f"Download failures sample (total={dl_fail}): {dl_failures[:10]}")
    print(f"Prepared direct PDF inspection folders: ok={ok_n}, download_fail={dl_fail} -> {inspect_root}")
    return 0 if ok_n > 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="RiskLocker Ground-Truth Corpus Readiness, Audit & Live Runner.")
    parser.add_argument(
        "--mode",
        choices=("verify-readiness", "audit-existing", "prepare-pdf-inspection", "live-batch"),
        required=True,
    )
    parser.add_argument("--db-url", default=DEFAULT_DB_URL)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--proxy-url", default="http://127.0.0.1:54399")
    parser.add_argument("--vault-dir", default=str(DEFAULT_VAULT))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--email", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--insurer", default="")
    parser.add_argument("--case-id", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--max-pages", type=int, default=3)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--passes", type=int, default=3, choices=(1, 2, 3))
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    vault_dir = Path(args.vault_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    if args.mode == "verify-readiness":
        return _cmd_verify_readiness(vault_dir)
    if args.mode == "audit-existing":
        return _cmd_audit_existing(args.db_url, vault_dir, out_dir)
    if args.mode == "prepare-pdf-inspection":
        return _cmd_prepare_pdf_inspection(args)
    return _cmd_live_batch(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
