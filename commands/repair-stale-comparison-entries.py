r"""Dry-run audit & safe repair command for stale/premature Marketing Comparison entries.

Dry-run by default (ZERO DB writes unless `--apply` is explicitly passed).
Never overwrites any field listed in `entry.manual_overrides`.

Usage:
    .\.venv\Scripts\python.exe commands\repair-stale-comparison-entries.py
    .\.venv\Scripts\python.exe commands\repair-stale-comparison-entries.py --apply
"""

from __future__ import annotations

import argparse
from collections import Counter
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.session import SessionLocal
from app.domain.motor.money import ZERO, q2
from app.domain.quote_sync_engine import resolve_session_company_id
from app.extraction.referred_case import is_referred_case_session
from app.models.tables import (
    ExtractionRecord,
    InsuranceTenure,
    Job,
    Session as SessionModel,
    TenureComparisonEntry,
    UploadedFile,
)
from app.services.marketing_comparison.benefits_extractor import (
    _extract_excess,
    _extract_val,
    _extract_valuation_type,
    _extract_vehicle_motor_premium,
    _extract_vehicle_sum_insured,
    _resolve_comparison_benefits,
    prefetch_comparison_benefit_context,
)
from app.services.marketing_comparison.materialize import get_entry_overrides, is_field_overridden
from app.services.marketing_comparison_service import (
    _is_session_unextracted,
    _sync_entry_from_finished_draft,
)


def _is_ref_entry(entry: TenureComparisonEntry, sess: SessionModel) -> bool:
    if is_referred_case_session(sess, uploaded=sess.uploaded_file, draft=sess.draft):
        return True
    comp_low = (entry.company_name or "").lower()
    fname_low = (getattr(sess.uploaded_file, "original_filename", None) or "").lower()
    return (
        "_ref" in comp_low
        or " ref" in comp_low
        or "_ref" in fname_low
        or " ref" in fname_low
    )


def _is_open_deal(tenure: InsuranceTenure) -> bool:
    return tenure.stage not in ("Close - Win", "Close - Lose") and tenure.status not in ("hit", "miss")


def run_audit(*, apply: bool = False) -> int:
    open_ghosts: list[dict[str, object]] = []
    closed_ghosts: list[dict[str, object]] = []
    open_diffs: list[dict[str, object]] = []
    closed_diffs: list[dict[str, object]] = []
    open_field_counter: Counter[str] = Counter()
    closed_field_counter: Counter[str] = Counter()
    skipped_ref_count = 0
    total_non_ref_entries = 0
    open_non_ref_entries = 0
    closed_non_ref_entries = 0

    with SessionLocal() as db:
        tenures = list(
            db.scalars(
                select(InsuranceTenure)
                .options(selectinload(InsuranceTenure.tracked_vehicle))
                .where(InsuranceTenure.deleted_at.is_(None))
                .order_by(InsuranceTenure.created_at.desc())
            ).all()
        )
        tenure_ids = [t.id for t in tenures]
        tenure_by_id = {t.id: t for t in tenures}

        entries = list(
            db.scalars(
                select(TenureComparisonEntry)
                .where(
                    TenureComparisonEntry.tenure_id.in_(tenure_ids),
                    TenureComparisonEntry.session_id.is_not(None),
                )
                .order_by(TenureComparisonEntry.created_at.desc())
            ).all()
        )
        sess_ids = list({e.session_id for e in entries if e.session_id})
        sessions = list(
            db.scalars(
                select(SessionModel)
                .options(
                    selectinload(SessionModel.draft),
                    selectinload(SessionModel.uploaded_file)
                    .selectinload(UploadedFile.extraction_record)
                    .load_only(
                        ExtractionRecord.id,
                        ExtractionRecord.uploaded_file_id,
                        ExtractionRecord.raw_text,
                        ExtractionRecord.ocr_text,
                        ExtractionRecord.page_text,
                        ExtractionRecord.candidates,
                        ExtractionRecord.benefit_lines,
                        ExtractionRecord.method_summary,
                        ExtractionRecord.warnings,
                        ExtractionRecord.reading_quality,
                        ExtractionRecord.company_resolution,
                    ),
                )
                .where(SessionModel.id.in_(sess_ids))
            ).all()
        )
        sess_by_id = {s.id: s for s in sessions}

        latest_job_by_sid: dict[str, str] = {}
        if sess_ids:
            for j_sid, j_state in db.execute(
                select(Job.session_id, Job.state)
                .where(Job.session_id.in_(sess_ids))
                .order_by(Job.created_at.desc(), Job.id.desc())
            ).all():
                if j_sid and j_sid not in latest_job_by_sid and j_state:
                    latest_job_by_sid[str(j_sid)] = str(j_state)

        benefit_prefetch = prefetch_comparison_benefit_context(
            db,
            sessions,
            extra_company_ids=[e.company_id for e in entries if e.company_id],
        )

        # Group by tenure for processing
        entries_by_tid: dict[str, list[TenureComparisonEntry]] = {}
        for e in entries:
            entries_by_tid.setdefault(e.tenure_id, []).append(e)

        for tid, t_entries in entries_by_tid.items():
            tenure = tenure_by_id.get(tid)
            if tenure is None:
                continue
            veh = tenure.tracked_vehicle
            vtype = str(getattr(veh, "vehicle_type", "") or "").lower()
            is_comp_private = vtype not in ("motorcycle", "evmotorcycle", "lorry", "truck", "commercial", "evcommercial")
            veh_yom = getattr(veh, "manufacture_year", None) if veh else None
            eff_inc_rt = tenure.include_road_tax if tenure.include_road_tax is not None else True
            eff_inc_rf = tenure.include_runner_fee if tenure.include_runner_fee is not None else True
            rt_val = q2(tenure.road_tax) if eff_inc_rt else ZERO
            rf_val = q2(tenure.runner_fee) if eff_inc_rf else ZERO

            is_open = _is_open_deal(tenure)
            for e in t_entries:
                sess = sess_by_id.get(e.session_id) if e.session_id else None
                if sess is None or sess.status == "trash":
                    continue
                if _is_ref_entry(e, sess):
                    skipped_ref_count += 1
                    continue
                total_non_ref_entries += 1
                if is_open:
                    open_non_ref_entries += 1
                else:
                    closed_non_ref_entries += 1
                job_st = latest_job_by_sid.get(sess.id)
                overrides = get_entry_overrides(e)
                fname = getattr(sess.uploaded_file, "original_filename", None) or ""
                if _is_session_unextracted(sess, job_st) and not overrides:
                    ghost_row = {
                        "vehicle_no": tenure.vehicle_no,
                        "tenure_id": tenure.id,
                        "stage": tenure.stage,
                        "status": tenure.status,
                        "entry_id": e.id,
                        "company_name": e.company_name,
                        "filename": fname,
                        "draft_status": getattr(sess.draft, "status", None),
                        "job_state": job_st,
                        "towing_limit": e.towing_limit,
                    }
                    if is_open:
                        open_ghosts.append(ghost_row)
                    else:
                        closed_ghosts.append(ghost_row)
                    if apply:
                        db.delete(e)
                    continue

                if not sess.draft or _is_session_unextracted(sess, job_st):
                    continue

                f = sess.draft.fields if isinstance(sess.draft.fields, dict) else {}
                if not f and not sess.detected_company:
                    continue

                snapshot_before = {
                    "company_name": e.company_name,
                    "company_id": str(e.company_id) if e.company_id else None,
                    "sum_insured": str(q2(e.sum_insured)),
                    "motor_premium": str(q2(e.motor_premium)),
                    "towing_limit": e.towing_limit,
                    "llp": e.llp,
                    "llop": e.llop,
                    "special_perils": e.special_perils,
                    "windscreen_sum_insured": str(e.windscreen_sum_insured) if e.windscreen_sum_insured is not None else None,
                    "selected_bundle": (e.selected_bundle or {}).get("bundle_name") if isinstance(e.selected_bundle, dict) else None,
                    "extra_addons": dict(e.extra_addons or {}),
                }

                h_sum = _extract_vehicle_sum_insured(f, s_obj=sess)
                h_prem = _extract_vehicle_motor_premium(f, s_obj=sess)
                val_type, is_agr = _extract_valuation_type(f, s_obj=sess)
                excess_val = _extract_excess(f, s_obj=sess)

                # Run inside non-committing inspection; rollback unless --apply
                changed = _sync_entry_from_finished_draft(
                    e,
                    sess,
                    db=db,
                    tenure=tenure,
                    benefit_prefetch=benefit_prefetch,
                    veh_yom=veh_yom,
                    is_comp_private=is_comp_private,
                    road_tax_val=rt_val,
                    runner_fee_val=rf_val,
                    eff_inc_rt=eff_inc_rt,
                    eff_inc_rf=eff_inc_rf,
                    allow_commit=apply,
                    h_sum=h_sum,
                    h_prem=h_prem,
                    val_type=val_type,
                    is_agr=is_agr,
                    excess_val=excess_val,
                )
                if not changed:
                    continue

                snapshot_after = {
                    "company_name": e.company_name,
                    "company_id": str(e.company_id) if e.company_id else None,
                    "sum_insured": str(q2(e.sum_insured)),
                    "motor_premium": str(q2(e.motor_premium)),
                    "towing_limit": e.towing_limit,
                    "llp": e.llp,
                    "llop": e.llop,
                    "special_perils": e.special_perils,
                    "windscreen_sum_insured": str(e.windscreen_sum_insured) if e.windscreen_sum_insured is not None else None,
                    "selected_bundle": (e.selected_bundle or {}).get("bundle_name") if isinstance(e.selected_bundle, dict) else None,
                    "extra_addons": dict(e.extra_addons or {}),
                }
                field_deltas = {
                    k: (snapshot_before[k], snapshot_after[k])
                    for k in snapshot_before
                    if snapshot_before[k] != snapshot_after[k]
                }
                if field_deltas:
                    diff_row = {
                        "vehicle_no": tenure.vehicle_no,
                        "tenure_id": tenure.id,
                        "stage": tenure.stage,
                        "status": tenure.status,
                        "company_name": snapshot_after["company_name"] or snapshot_before["company_name"],
                        "filename": fname,
                        "overrides": overrides,
                        "deltas": field_deltas,
                    }
                    if is_open:
                        for k in field_deltas:
                            open_field_counter[k] += 1
                        open_diffs.append(diff_row)
                    else:
                        for k in field_deltas:
                            closed_field_counter[k] += 1
                        closed_diffs.append(diff_row)

        if apply:
            db.commit()
        else:
            db.rollback()

    mode = "APPLY" if apply else "DRY-RUN (no DB writes)"
    print(f"=== Repair Stale Comparison Entries [{mode}] ===")
    print(f"Skipped Ref entries (excluded): {skipped_ref_count}")
    print(
        f"Non-Ref entries scanned: {total_non_ref_entries} "
        f"(open: {open_non_ref_entries}, historical closed: {closed_non_ref_entries})"
    )

    print(f"\n--- OPEN DEALS (active / non-closed) ---")
    print(f"Open ghost Preparing/failed entries: {len(open_ghosts)}")
    for g in open_ghosts:
        print(
            f"  GHOST | {g['vehicle_no']} | {g['company_name']} | stage={g['stage']} "
            f"| file={g['filename']} | draft={g['draft_status']} | job={g['job_state']} "
            f"| towing={g['towing_limit']} | tenure={g['tenure_id']}"
        )

    print(f"\nOpen finished entries with non-overridden field diffs: {len(open_diffs)}")
    if open_field_counter:
        print("Open diffs by field:", dict(open_field_counter.most_common()))
    for d in open_diffs[:50]:
        delta_str = "; ".join(f"{k}: {b!r} -> {a!r}" for k, (b, a) in d["deltas"].items())
        ov_str = f" [kept manual: {','.join(d['overrides'])}]" if d["overrides"] else ""
        print(f"  DIFF  | {d['vehicle_no']} | {d['company_name']} ({d['stage']}){ov_str} | {delta_str}")
    if len(open_diffs) > 50:
        print(f"  ... ({len(open_diffs) - 50} more open entries not printed)")

    # Print notable high-impact open diffs if not already in the top 50
    for critical_field in ("company_name", "sum_insured", "motor_premium", "special_perils", "windscreen_sum_insured"):
        hits = [d for d in open_diffs if critical_field in d["deltas"]]
        if hits:
            print(f"\n  [Open {critical_field} diffs: {len(hits)}]")
            for d in hits[:15]:
                b, a = d["deltas"][critical_field]
                print(f"    - {d['vehicle_no']} | {d['company_name']} ({d['stage']}) | {b!r} -> {a!r}")

    print(f"\n--- HISTORICAL DEALS (Close - Win / Close - Lose) ---")
    print(f"Closed ghost Preparing/failed entries: {len(closed_ghosts)}")
    for g in closed_ghosts:
        print(
            f"  GHOST | {g['vehicle_no']} | {g['company_name']} | stage={g['stage']} "
            f"| file={g['filename']} | draft={g['draft_status']} | job={g['job_state']} "
            f"| towing={g['towing_limit']} | tenure={g['tenure_id']}"
        )

    print(f"\nClosed finished entries with non-overridden field diffs: {len(closed_diffs)}")
    if closed_field_counter:
        print("Closed diffs by field:", dict(closed_field_counter.most_common()))
    for d in closed_diffs[:20]:
        delta_str = "; ".join(f"{k}: {b!r} -> {a!r}" for k, (b, a) in d["deltas"].items())
        ov_str = f" [kept manual: {','.join(d['overrides'])}]" if d["overrides"] else ""
        print(f"  DIFF  | {d['vehicle_no']} | {d['company_name']} ({d['stage']}){ov_str} | {delta_str}")
    if len(closed_diffs) > 20:
        print(f"  ... ({len(closed_diffs) - 20} more closed entries not printed)")

    for critical_field in ("company_name", "sum_insured", "motor_premium", "special_perils", "windscreen_sum_insured"):
        hits = [d for d in closed_diffs if critical_field in d["deltas"]]
        if hits:
            print(f"\n  [Closed {critical_field} diffs: {len(hits)}]")
            for d in hits[:10]:
                b, a = d["deltas"][critical_field]
                print(f"    - {d['vehicle_no']} | {d['company_name']} ({d['stage']}) | {b!r} -> {a!r}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Dry-run audit and safe repair of stale Comparison entries.")
    parser.add_argument("--apply", action="store_true", help="Commit repairs to DB (default is read-only dry-run).")
    args = parser.parse_args()
    return run_audit(apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
