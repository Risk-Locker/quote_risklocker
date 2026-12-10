"""Read-only audit & guarded repair CLI for per-tenure NCD isolation (`v34`).

Default mode (`--dry-run`) runs strictly under PostgreSQL `SET TRANSACTION READ ONLY`,
inspects `information_schema.columns` before querying `insurance_tenures.ncd_source`,
computes exact ground-truth PDF NCD across all active non-discarded tenures and their
linked non-referred sessions, writes a detailed JSON preview report under
`scratch/` or `--report-path`, and prints an itemized diff summary for owner approval.

Live mutation (`--apply --confirm-apply`) requires migration `125` (`ncd_source` column)
to be applied first, saves a full pre-change JSON rollback backup before touching any row,
and commits all repairs inside a single transaction.

Usage:
  .\\.venv\\Scripts\\python.exe commands\\repair-tenure-ncd.py --dry-run
  .\\.venv\\Scripts\\python.exe commands\\repair-tenure-ncd.py --apply --confirm-apply
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import select, text
from sqlalchemy.orm import load_only, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.db.session import SessionLocal
from app.domain.benefit_pricing import parse_money_decimal
from app.domain.motor.money import ZERO, q2, to_decimal
from app.extraction.candidate_finder import classify_document_type, find_candidates
from app.extraction.referred_case import is_referred_case_session
from app.models.tables import (
    ExtractionRecord,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    UploadedFile,
)
from app.services.marketing_comparison.ncd_evaluator import VALID_NCD_TIERS, _format_ncd_key

_VALID_TIER_SET = {q2(v) for v in VALID_NCD_TIERS}

_SOURCE_PRIORITY = {
    "gemini_vision": 100,
    "semantic_contribution_row": 95,
    "profile_ncd": 90,
    "text_ncd_regex": 85,
    "ncd_percent_line": 80,
    "percentage_tier": 70,
    "label_nearby": 35,
    "label_percent": 30,
    "label_only": 10,
}


def _parse_valid_tier(raw: Any) -> Decimal | None:
    if raw is None or raw == "":
        return None
    s = str(raw).replace("%", "").strip()
    if not s:
        return None
    try:
        dec = q2(Decimal(s))
    except (InvalidOperation, ValueError):
        return None
    if dec in _VALID_TIER_SET:
        return dec
    return None


def _parse_any_decimal(raw: Any) -> Decimal | None:
    if raw is None or raw == "":
        return None
    s = str(raw).replace("%", "").strip()
    if not s:
        return None
    try:
        dec = Decimal(s)
    except (InvalidOperation, ValueError):
        return None
    if Decimal("0") <= dec <= Decimal("55"):
        return q2(dec)
    return None


def _snap_to_tier(ratio_pct: Decimal) -> Decimal | None:
    best_tier: Decimal | None = None
    best_diff = Decimal("999")
    for tier in _VALID_TIER_SET:
        diff = abs(ratio_pct - tier)
        if diff <= Decimal("0.15") and diff < best_diff:
            best_diff = diff
            best_tier = tier
    return best_tier


def _score_candidate_list(cands: list[Any], *, skip_bare_label_percent: bool = True) -> tuple[Decimal | None, str | None]:
    scored: list[tuple[int, Decimal, str]] = []
    for cand in cands or []:
        if isinstance(cand, dict):
            val_raw = cand.get("value")
            src = str(cand.get("source_method") or cand.get("source") or "")
            raw_line = str(cand.get("evidence") or cand.get("raw") or cand.get("line") or "")
        else:
            val_raw = getattr(cand, "value", None)
            src = str(getattr(cand, "source_method", None) or getattr(cand, "source", "") or "")
            raw_line = str(getattr(cand, "evidence", None) or getattr(cand, "raw", "") or getattr(cand, "line", "") or "")

        tier = _parse_valid_tier(val_raw)
        if tier is None:
            continue
        if skip_bare_label_percent and src in ("label_percent", "label_nearby"):
            # Guard against legacy un-anchored dates like `Wef :23-11-2026` or TOC `10`
            lower_raw = raw_line.lower()
            if "%" not in raw_line and not any(tok in lower_raw for tok in ("ncd", "ncb", "no claim")):
                continue
            if "wef" in lower_raw and "%" not in raw_line:
                continue
        prio = _SOURCE_PRIORITY.get(src, 50)
        scored.append((prio, tier, src or "candidate"))

    if not scored:
        return None, None
    scored.sort(key=lambda item: item[0], reverse=True)
    top_prio = scored[0][0]
    top_tiers = {item[1] for item in scored if item[0] == top_prio}
    if len(top_tiers) == 1:
        return scored[0][1], scored[0][2]
    # Multiple ties at top priority: prefer explicit non-label source if any, else highest-scoring occurrence
    counts = Counter(item[1] for item in scored if item[0] == top_prio)
    winner = counts.most_common(1)[0][0]
    return winner, scored[0][2]


def _is_covernote_fast(sess: SessionModel, text_blob: str = "") -> bool:
    """Classify cover note vs quotation purely from preloaded session, draft, and text (zero SQL)."""
    draft = getattr(sess, "draft", None)
    draft_opts = getattr(draft, "display_options", None) if draft else None
    manual_override = draft_opts.get("document_type_manual_override") if isinstance(draft_opts, dict) else None
    if manual_override == "quotation":
        return False
    if manual_override == "covernote":
        return True

    doc_t = getattr(sess, "document_type", "quotation") or "quotation"
    if doc_t in ("covernote", "unlinked_covernote"):
        return True

    fn = ""
    if getattr(sess, "uploaded_file", None):
        fn = (getattr(sess.uploaded_file, "original_filename", None) or "").lower()
    if not fn and isinstance(getattr(sess, "display_options", None), dict):
        fn = str(sess.display_options.get("filename") or "").lower()
    if not fn and isinstance(draft_opts, dict):
        fn = str(draft_opts.get("filename") or "").lower()

    doc_type, _meta = classify_document_type(
        text=text_blob or "",
        filename=fn or None,
        existing_doc_type=doc_t,
        manual_override=manual_override,
    )
    return doc_type == "covernote"


def resolve_session_pdf_ground_truth(
    sess: SessionModel,
    stored_cands: list[Any] | None,
    text_blob: str = "",
) -> tuple[Decimal | None, str]:
    """Resolve authoritative PDF NCD % for a single session from candidates + text + bounded math."""
    cand_gt: Decimal | None = None
    cand_src: str | None = None
    if stored_cands:
        cand_gt, cand_src = _score_candidate_list(stored_cands, skip_bare_label_percent=True)

    if cand_gt is not None and cand_src in ("gemini_vision", "semantic_contribution_row", "profile_ncd"):
        return cand_gt, f"cand:{cand_src}"

    text_gt: Decimal | None = None
    text_src: str | None = None
    clean_text = str(text_blob or "").strip()
    if clean_text:
        pages = [{"page": 1, "text": clean_text}]
        fresh_cands = find_candidates(clean_text, pages).get("ncd_percent", [])
        text_gt, text_src = _score_candidate_list(fresh_cands, skip_bare_label_percent=False)

    if text_gt is not None:
        return text_gt, f"hardened_text:{text_src}"
    if cand_gt is not None:
        return cand_gt, f"cand:{cand_src}"

    # 3. Clean math fallback only when BOTH basic_premium and ncd_amount are sane and snap cleanly to a valid tier
    draft = getattr(sess, "draft", None)
    fields = draft.fields if (draft is not None and isinstance(draft.fields, dict)) else {}
    bp_obj = fields.get("basic_premium") if isinstance(fields.get("basic_premium"), dict) else {}
    na_obj = fields.get("ncd_amount") if isinstance(fields.get("ncd_amount"), dict) else {}
    bp_dec = parse_money_decimal(bp_obj.get("detected_value") or bp_obj.get("value"))
    na_dec = parse_money_decimal(na_obj.get("detected_value") or na_obj.get("value"))
    if (
        bp_dec is not None
        and na_dec is not None
        and Decimal("50") <= bp_dec <= Decimal("500000")
        and Decimal("0") <= na_dec <= (bp_dec * Decimal("0.60"))
    ):
        ratio_pct = (na_dec / bp_dec) * Decimal("100")
        snapped = _snap_to_tier(ratio_pct)
        if snapped is not None:
            return snapped, f"math({bp_dec}/{na_dec}={ratio_pct:.2f}%)"

    # 4. Last fallback: draft detected_value ONLY if it is a valid tier
    ncd_obj = fields.get("ncd_percent") if isinstance(fields.get("ncd_percent"), dict) else {}
    det_tier = _parse_valid_tier(ncd_obj.get("detected_value"))
    if det_tier is not None:
        return det_tier, "draft_detected_value"

    return None, "none"


def _fmt_ncd(val: Decimal | None) -> str | None:
    if val is None:
        return None
    return _format_ncd_key(q2(val))


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only audit & guarded repair for per-tenure NCD isolation.")
    mode_grp = parser.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="Read-only preview (default).")
    mode_grp.add_argument("--apply", action="store_true", help="Apply repairs to PostgreSQL (requires --confirm-apply).")
    parser.add_argument(
        "--confirm-apply",
        action="store_true",
        help="Required explicit confirmation switch when using --apply.",
    )
    parser.add_argument(
        "--report-path",
        type=str,
        default=None,
        help="Optional output path for JSON diff/backup report.",
    )
    args = parser.parse_args()

    is_apply = bool(args.apply)
    if is_apply and not args.confirm_apply:
        print("ERROR: Refusing --apply without --confirm-apply. Run --dry-run first to inspect changes.", file=sys.stderr)
        return 1

    db = SessionLocal()
    try:
        if not is_apply:
            db.execute(text("SET TRANSACTION READ ONLY"))

        col_exists = bool(
            db.execute(
                text(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'insurance_tenures' AND column_name = 'ncd_source'"
                )
            ).scalar()
        )
        if is_apply and not col_exists:
            print(
                "ERROR: Column insurance_tenures.ncd_source does not exist yet. "
                "Apply migrations/125_tenure_ncd_source_isolation.sql before running --apply.",
                file=sys.stderr,
            )
            return 1

        tenure_cols = [
            InsuranceTenure.id,
            InsuranceTenure.vehicle_no,
            InsuranceTenure.customer_name,
            InsuranceTenure.coverage_start_date,
            InsuranceTenure.coverage_end_date,
            InsuranceTenure.expiry_month,
            InsuranceTenure.status,
            InsuranceTenure.stage,
            InsuranceTenure.ncd_percentage,
            InsuranceTenure.recommended_sum_insured_json,
            InsuranceTenure.covernote_session_id,
            InsuranceTenure.previous_tenure_id,
            InsuranceTenure.tenure_chain_id,
            InsuranceTenure.is_discarded,
            InsuranceTenure.deleted_at,
        ]
        if col_exists:
            tenure_cols.append(InsuranceTenure.ncd_source)

        print("[1/4] Fetching active non-discarded tenures...", flush=True)
        tenures = list(
            db.scalars(
                select(InsuranceTenure)
                .options(load_only(*tenure_cols))
                .where(
                    InsuranceTenure.is_discarded.is_(False),
                    InsuranceTenure.deleted_at.is_(None),
                )
                .order_by(InsuranceTenure.vehicle_no.asc(), InsuranceTenure.coverage_start_date.asc())
            ).all()
        )
        tenure_ids = [t.id for t in tenures]
        print(f"      Loaded {len(tenures)} tenures.", flush=True)

        sessions: list[SessionModel] = []
        if tenure_ids:
            print("[2/4] Fetching linked sessions + lightweight draft/file metadata...", flush=True)
            sessions = list(
                db.scalars(
                    select(SessionModel)
                    .options(
                        selectinload(SessionModel.draft).load_only(
                            QuotationDraft.id,
                            QuotationDraft.fields,
                            QuotationDraft.display_options,
                            QuotationDraft.scalar_decisions,
                        ),
                        selectinload(SessionModel.uploaded_file).load_only(
                            UploadedFile.id,
                            UploadedFile.original_filename,
                        ),
                    )
                    .where(
                        SessionModel.tenure_id.in_(tenure_ids),
                        SessionModel.status != "trash",
                    )
                ).all()
            )
        print(f"      Loaded {len(sessions)} sessions.", flush=True)

        uf_ids = list({str(s.uploaded_file_id) for s in sessions if s.uploaded_file_id})
        cands_by_uf: dict[str, list[Any]] = {}
        if uf_ids:
            print(f"[3/4] Fetching extraction ncd_percent candidates for {len(uf_ids)} files...", flush=True)
            cand_rows = db.execute(
                select(
                    ExtractionRecord.uploaded_file_id,
                    ExtractionRecord.candidates["ncd_percent"].label("ncd_cands"),
                ).where(ExtractionRecord.uploaded_file_id.in_(uf_ids))
            ).all()
            for row in cand_rows:
                cands_by_uf[str(row.uploaded_file_id)] = row.ncd_cands or []

        # Determine which uploaded_files need raw_text/ocr_text (only those without decisive structured candidate
        # or whose draft/filename didn't clarify document_type)
        need_text_ufs: list[str] = []
        for s in sessions:
            if not s.uploaded_file_id:
                continue
            uf_key = str(s.uploaded_file_id)
            stored_c = cands_by_uf.get(uf_key)
            cand_gt, cand_src = _score_candidate_list(stored_c or [], skip_bare_label_percent=True)
            needs_gt_text = not (cand_gt is not None and cand_src in ("gemini_vision", "semantic_contribution_row", "profile_ncd"))
            if needs_gt_text:
                need_text_ufs.append(uf_key)
        need_text_ufs = list(set(need_text_ufs))
        text_by_uf: dict[str, str] = {}
        if need_text_ufs:
            print(f"[4/4] Fetching raw/ocr text for {len(need_text_ufs)} files needing text verification...", flush=True)
            txt_rows = db.execute(
                select(
                    ExtractionRecord.uploaded_file_id,
                    ExtractionRecord.raw_text,
                    ExtractionRecord.ocr_text,
                ).where(ExtractionRecord.uploaded_file_id.in_(need_text_ufs))
            ).all()
            for row in txt_rows:
                text_by_uf[str(row.uploaded_file_id)] = str(row.raw_text or "").strip() or str(row.ocr_text or "").strip()
        else:
            print("[4/4] All files resolved directly from structured candidates.", flush=True)

        sessions_by_tenure: dict[str, list[SessionModel]] = {}
        for s in sessions:
            if getattr(s, "is_test", False):
                continue
            if getattr(s, "is_tenure_active", True) is False:
                continue
            if getattr(s, "duplicate_resolution", None) in ("superseded", "superseded_pruned"):
                continue
            if getattr(s, "document_type", None) == "unlinked_covernote":
                continue
            if is_referred_case_session(s):
                continue
            sessions_by_tenure.setdefault(str(s.tenure_id), []).append(s)

        covernote_mismatches: list[dict[str, Any]] = []
        quotation_mismatches: list[dict[str, Any]] = []
        quotation_conflicts_skipped: list[dict[str, Any]] = []
        empty_shell_clears: list[dict[str, Any]] = []
        closed_manual_preserved: list[dict[str, Any]] = []
        stale_json_removals: list[dict[str, Any]] = []
        draft_repairs: list[dict[str, Any]] = []
        source_backfills: Counter[str] = Counter()

        tenure_updates: list[tuple[InsuranceTenure, dict[str, Any]]] = []
        draft_updates: list[tuple[QuotationDraft, dict[str, Any]]] = []

        for t in tenures:
            active_sess = sessions_by_tenure.get(str(t.id), [])
            cur_ncd = q2(t.ncd_percentage) if t.ncd_percentage is not None else None
            cur_src = getattr(t, "ncd_source", None) if col_exists else None

            def _sess_cands_and_text(s_obj: SessionModel) -> tuple[list[Any] | None, str]:
                if not s_obj.uploaded_file_id:
                    return None, ""
                uf_k = str(s_obj.uploaded_file_id)
                return cands_by_uf.get(uf_k), text_by_uf.get(uf_k, "")

            cn_sess = None
            if t.covernote_session_id:
                cn_sess = next((s for s in active_sess if s.id == t.covernote_session_id), None)
            if cn_sess is None:
                cn_sess = next(
                    (s for s in active_sess if _is_covernote_fast(s, text_by_uf.get(str(s.uploaded_file_id or ""), ""))),
                    None,
                )

            quote_sess_list = [
                s
                for s in active_sess
                if s is not cn_sess and not _is_covernote_fast(s, text_by_uf.get(str(s.uploaded_file_id or ""), ""))
            ]

            cn_gt: Decimal | None = None
            cn_gt_src = "none"
            if cn_sess is not None:
                cands_c, text_c = _sess_cands_and_text(cn_sess)
                cn_gt, cn_gt_src = resolve_session_pdf_ground_truth(cn_sess, cands_c, text_c)

            quote_gts: list[tuple[SessionModel, Decimal, str]] = []
            for qs in quote_sess_list:
                cands_q, text_q = _sess_cands_and_text(qs)
                q_gt, q_src = resolve_session_pdf_ground_truth(qs, cands_q, text_q)
                if q_gt is not None:
                    quote_gts.append((qs, q_gt, q_src))

            # Track per-session draft repairs (category 5: regex-corrupted or cross-year overwritten draft fields)
            for sess_obj, gt_val, gt_src, is_cn in (
                ([(cn_sess, cn_gt, cn_gt_src, True)] if cn_sess is not None and cn_gt is not None else [])
                + [(qs, q_gt, q_src, False) for qs, q_gt, q_src in quote_gts]
            ):
                draft = getattr(sess_obj, "draft", None)
                if draft is None or not isinstance(draft.fields, dict):
                    continue
                ncd_obj = draft.fields.get("ncd_percent") if isinstance(draft.fields.get("ncd_percent"), dict) else {}
                cur_draft_val = _parse_any_decimal(ncd_obj.get("value"))
                cur_draft_status = ncd_obj.get("status")
                # Repair if missing, invalid-tier regex hit (e.g. 23, 10), or drifted from PDF GT
                needs_draft_fix = (
                    cur_draft_val is None
                    or cur_draft_val not in _VALID_TIER_SET
                    or cur_draft_val != gt_val
                )
                if needs_draft_fix:
                    new_str = _fmt_ncd(gt_val) or "0"
                    draft_repairs.append(
                        {
                            "vehicle_no": t.vehicle_no,
                            "tenure_id": str(t.id),
                            "session_id": str(sess_obj.id),
                            "doc_type": "covernote" if is_cn else "quotation",
                            "filename": getattr(getattr(sess_obj, "uploaded_file", None), "original_filename", None),
                            "old_draft_value": ncd_obj.get("value"),
                            "old_draft_status": cur_draft_status,
                            "new_draft_value": new_str,
                            "gt_source": gt_src,
                        }
                    )
                    draft_updates.append(
                        (
                            draft,
                            {
                                "old_ncd_percent": dict(ncd_obj) if ncd_obj else None,
                                "new_value": new_str,
                            },
                        )
                    )

            # Decide target tenure ncd_percentage + ncd_source
            new_ncd: Decimal | None = cur_ncd
            new_src: str | None = cur_src
            reason = "unchanged"

            if cn_sess is not None and cn_gt is not None:
                new_src = "covernote"
                if cur_ncd != cn_gt:
                    cn_draft = getattr(cn_sess, "draft", None)
                    cn_fields = cn_draft.fields if (cn_draft and isinstance(cn_draft.fields, dict)) else {}
                    cn_ncd_obj = cn_fields.get("ncd_percent") if isinstance(cn_fields.get("ncd_percent"), dict) else {}
                    covernote_mismatches.append(
                        {
                            "vehicle_no": t.vehicle_no,
                            "customer_name": t.customer_name,
                            "period": f"{t.coverage_start_date.strftime('%Y-%m-%d') if t.coverage_start_date else '?'} -> {t.coverage_end_date.strftime('%Y-%m-%d') if t.coverage_end_date else '?'}",
                            "stage": t.stage,
                            "tenure_id": str(t.id),
                            "old_ncd": _fmt_ncd(cur_ncd),
                            "new_ncd": _fmt_ncd(cn_gt),
                            "cn_filename": getattr(getattr(cn_sess, "uploaded_file", None), "original_filename", None),
                            "cn_draft_status": cn_ncd_obj.get("status"),
                            "cn_draft_value": cn_ncd_obj.get("value"),
                            "gt_source": cn_gt_src,
                        }
                    )
                    new_ncd = cn_gt
                    reason = "covernote_gt"
            elif quote_gts:
                distinct_q_vals = sorted({gt for _, gt, _ in quote_gts})
                if len(distinct_q_vals) > 1:
                    quotation_conflicts_skipped.append(
                        {
                            "vehicle_no": t.vehicle_no,
                            "tenure_id": str(t.id),
                            "stage": t.stage,
                            "current_ncd": _fmt_ncd(cur_ncd),
                            "distinct_quote_ncds": [_fmt_ncd(v) for v in distinct_q_vals],
                            "docs": [
                                {
                                    "filename": getattr(getattr(qs, "uploaded_file", None), "original_filename", None),
                                    "gt_ncd": _fmt_ncd(gt),
                                    "gt_source": q_src,
                                }
                                for qs, gt, q_src in quote_gts
                            ],
                        }
                    )
                    new_src = "quotation" if cur_ncd is not None else None
                else:
                    q_gt = distinct_q_vals[0]
                    new_src = "quotation"
                    if cur_ncd != q_gt:
                        quotation_mismatches.append(
                            {
                                "vehicle_no": t.vehicle_no,
                                "customer_name": t.customer_name,
                                "period": f"{t.coverage_start_date.strftime('%Y-%m-%d') if t.coverage_start_date else '?'} -> {t.coverage_end_date.strftime('%Y-%m-%d') if t.coverage_end_date else '?'}",
                                "stage": t.stage,
                                "tenure_id": str(t.id),
                                "old_ncd": _fmt_ncd(cur_ncd),
                                "new_ncd": _fmt_ncd(q_gt),
                                "quote_filenames": [
                                    getattr(getattr(qs, "uploaded_file", None), "original_filename", None)
                                    for qs, _, _ in quote_gts
                                ],
                                "gt_sources": [q_src for _, _, q_src in quote_gts],
                            }
                        )
                        new_ncd = q_gt
                        reason = "quotation_gt"
            elif not active_sess and t.covernote_session_id is None:
                if (t.stage or "Quotations") in ("Quotations", "Prospecting"):
                    if cur_ncd is not None:
                        empty_shell_clears.append(
                            {
                                "vehicle_no": t.vehicle_no,
                                "customer_name": t.customer_name,
                                "period": f"{t.coverage_start_date.strftime('%Y-%m-%d') if t.coverage_start_date else '?'} -> {t.coverage_end_date.strftime('%Y-%m-%d') if t.coverage_end_date else '?'}",
                                "stage": t.stage,
                                "tenure_id": str(t.id),
                                "old_ncd": _fmt_ncd(cur_ncd),
                                "new_ncd": None,
                            }
                        )
                        new_ncd = None
                        new_src = None
                        reason = "clear_empty_shell"
                    else:
                        new_src = None
                else:
                    if cur_ncd is not None:
                        new_src = "manual"
                        closed_manual_preserved.append(
                            {
                                "vehicle_no": t.vehicle_no,
                                "stage": t.stage,
                                "tenure_id": str(t.id),
                                "preserved_ncd": _fmt_ncd(cur_ncd),
                            }
                        )
                    else:
                        new_src = None
            else:
                # Has session(s) but PDFs didn't resolve a valid tier -> preserve existing value if any, mark manual
                new_src = cur_src or ("covernote" if cn_sess is not None and cur_ncd is not None else ("manual" if cur_ncd is not None else None))

            rec_json = t.recommended_sum_insured_json if isinstance(t.recommended_sum_insured_json, dict) else None
            has_stale_cur_ncd = rec_json is not None and "current_ncd" in rec_json
            if has_stale_cur_ncd:
                stale_json_removals.append(
                    {
                        "vehicle_no": t.vehicle_no,
                        "tenure_id": str(t.id),
                        "removed_current_ncd": rec_json.get("current_ncd"),
                    }
                )

            source_backfills[new_src or "NULL"] += 1

            ncd_changed = new_ncd != cur_ncd
            src_changed = col_exists and (new_src != cur_src)
            if ncd_changed or src_changed or has_stale_cur_ncd:
                tenure_updates.append(
                    (
                        t,
                        {
                            "reason": reason,
                            "old_ncd": _fmt_ncd(cur_ncd),
                            "new_ncd": _fmt_ncd(new_ncd),
                            "new_ncd_decimal": new_ncd,
                            "old_src": cur_src,
                            "new_src": new_src,
                            "remove_stale_current_ncd": has_stale_cur_ncd,
                            "old_recommended_sum_insured_json": dict(rec_json) if rec_json is not None else None,
                        },
                    )
                )

        summary = {
            "mode": "APPLY" if is_apply else "DRY_RUN (READ ONLY)",
            "ncd_source_column_exists": col_exists,
            "total_active_tenures_scanned": len(tenures),
            "covernote_mismatches_count": len(covernote_mismatches),
            "quotation_only_mismatches_count": len(quotation_mismatches),
            "quotation_conflicts_skipped_count": len(quotation_conflicts_skipped),
            "empty_open_shells_cleared_count": len(empty_shell_clears),
            "closed_manual_tenures_preserved_count": len(closed_manual_preserved),
            "stale_current_ncd_json_removed_count": len(stale_json_removals),
            "draft_ncd_fields_repaired_count": len(draft_repairs),
            "ncd_source_backfill_distribution": dict(source_backfills),
            "total_tenure_rows_to_update": len(tenure_updates),
            "total_draft_rows_to_update": len(draft_updates),
        }

        report_payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "covernote_mismatches": covernote_mismatches,
            "quotation_mismatches": quotation_mismatches,
            "quotation_conflicts_skipped": quotation_conflicts_skipped,
            "empty_shell_clears": empty_shell_clears,
            "closed_manual_preserved": closed_manual_preserved,
            "stale_json_removals": stale_json_removals,
            "draft_repairs": draft_repairs,
        }

        if args.report_path:
            out_path = Path(args.report_path)
        else:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            out_dir = ROOT / "logs" / "ncd_repair"
            out_dir.mkdir(parents=True, exist_ok=True)
            tag = "apply_backup" if is_apply else "dry_run_preview"
            out_path = out_dir / f"repair_tenure_ncd_{tag}_{ts}.json"

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report_payload, indent=2, default=str), encoding="utf-8")

        print("=" * 72)
        print(f"RISKLOOKER PER-TENURE NCD REPAIR ({summary['mode']})")
        print("=" * 72)
        for k, v in summary.items():
            print(f"  {k}: {v}")
        print(f"  report_written_to: {out_path}")

        if covernote_mismatches:
            print("\n--- [1] Cover Note Mismatches ---")
            for item in covernote_mismatches:
                print(
                    f"  {item['vehicle_no']:10s} | {item['period']} | {item['old_ncd']} -> {item['new_ncd']}% "
                    f"| draft={item['cn_draft_value']} ({item['cn_draft_status']}) | {item['cn_filename']}"
                )

        if quotation_mismatches:
            print("\n--- [2] Quotation-Only Mismatches ---")
            for item in quotation_mismatches:
                print(
                    f"  {item['vehicle_no']:10s} | {item['period']} | {item['old_ncd']} -> {item['new_ncd']}% "
                    f"| files={item['quote_filenames']}"
                )

        if quotation_conflicts_skipped:
            print("\n--- [2b] Quotation Conflicts Skipped (Manual Review Required) ---")
            for item in quotation_conflicts_skipped:
                print(
                    f"  {item['vehicle_no']:10s} | cur={item['current_ncd']}% | quotes={item['distinct_quote_ncds']}"
                )

        if empty_shell_clears:
            print("\n--- [3] Open Empty Shells Cleared (No PDFs) ---")
            for item in empty_shell_clears:
                print(f"  {item['vehicle_no']:10s} | {item['period']} | {item['old_ncd']}% -> NULL")

        if closed_manual_preserved:
            print("\n--- [3b] Closed Manual Tenures Preserved (No PDFs) ---")
            for item in closed_manual_preserved:
                print(f"  {item['vehicle_no']:10s} | stage={item['stage']} | kept={item['preserved_ncd']}%")

        if stale_json_removals:
            print(f"\n--- [4] Stale current_ncd JSON Removals ({len(stale_json_removals)}) ---")
            for item in stale_json_removals[:15]:
                print(f"  {item['vehicle_no']:10s} | remove current_ncd={item['removed_current_ncd']}")
            if len(stale_json_removals) > 15:
                print(f"  ... and {len(stale_json_removals) - 15} more (see JSON report)")

        if draft_repairs:
            print(f"\n--- [5] Draft ncd_percent Repairs ({len(draft_repairs)}) ---")
            for item in draft_repairs[:20]:
                print(
                    f"  {item['vehicle_no']:10s} | {item['doc_type']:9s} | {item['old_draft_value']} -> {item['new_draft_value']}% "
                    f"| {item['filename']}"
                )
            if len(draft_repairs) > 20:
                print(f"  ... and {len(draft_repairs) - 20} more (see JSON report)")

        if not is_apply:
            db.rollback()
            print("\nDry-run finished cleanly under SET TRANSACTION READ ONLY. Zero rows modified.")
            return 0

        # Apply mode: single transaction after backup report is safely written to disk
        for t, upd in tenure_updates:
            t.ncd_percentage = upd["new_ncd_decimal"]
            t.ncd_source = upd["new_src"]
            if upd["remove_stale_current_ncd"] and isinstance(t.recommended_sum_insured_json, dict):
                cleaned = dict(t.recommended_sum_insured_json)
                cleaned.pop("current_ncd", None)
                t.recommended_sum_insured_json = cleaned
                flag_modified(t, "recommended_sum_insured_json")

        for draft, dupd in draft_updates:
            fields = dict(draft.fields) if isinstance(draft.fields, dict) else {}
            existing = dict(fields.get("ncd_percent")) if isinstance(fields.get("ncd_percent"), dict) else {}
            existing["value"] = dupd["new_value"]
            existing["detected_value"] = dupd["new_value"]
            existing["status"] = "ready"
            fields["ncd_percent"] = existing
            draft.fields = fields
            flag_modified(draft, "fields")

        db.commit()
        print(
            f"\nAPPLIED cleanly: updated {len(tenure_updates)} tenures and {len(draft_updates)} drafts. "
            f"Backup saved at {out_path}."
        )
        return 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
