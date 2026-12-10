"""Single-Source-of-Truth (SSOT) Policy Analysis engine for the Motor Renewal Ledger.

Compares each tenure's Rank 1 quotation against its previous year's policy on:
1. Excess: Is Rank 1 Excess >= Previous Excess? (Yes = Red/Bad, No = Green/Good; 0 vs 0 = No/Good)
2. Premium: Is Rank 1 Insurance Premium >= Previous Insurance Premium? (Yes = Red/Bad, No = Green/Good)
3. NCD: Is Rank 1 NCD % >= Previous NCD %? (Yes = Green/Good, No = Red/Bad)

All monetary and percentage comparisons strictly use backend Decimal arithmetic.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.domain.motor.money import ZERO, q2, to_decimal
from app.models.tables import (
    InsuranceTenure,
    Session as SessionModel,
    TenureComparisonEntry,
)
from app.services.marketing_comparison.benefits_extractor import (
    _extract_excess,
    _extract_ncd_from_draft,
    _extract_vehicle_motor_premium,
)

PolicyAnalysisMetricKey = Literal["excess", "premium", "ncd"]


def _dt_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _format_money_str(val: Decimal | None) -> str | None:
    if val is None:
        return None
    return f"{q2(val):.2f}"


def _format_pct_str(val: Decimal | None) -> str | None:
    if val is None:
        return None
    q = q2(val)
    if q == q.to_integral_value():
        return str(int(q))
    return format(q.normalize(), "f")


def _entry_rank_sort_key(entry: TenureComparisonEntry) -> tuple[int, int, Decimal]:
    eff_rank = (
        entry.manual_rank
        if (entry.manual_rank is not None and entry.manual_rank > 0)
        else (entry.rank if (entry.rank is not None and entry.rank > 0) else 999)
    )
    return (
        eff_rank,
        0 if entry.is_recommended else 1,
        to_decimal(entry.total_payable, Decimal("999999999")),
    )


def _select_rank1_entry(entries: list[TenureComparisonEntry]) -> TenureComparisonEntry | None:
    visible = [e for e in entries if not getattr(e, "is_hidden", False)]
    if not visible:
        return None
    return min(visible, key=_entry_rank_sort_key)


def _draft_fields(sess: SessionModel | None) -> dict[str, Any]:
    if sess is None or sess.draft is None:
        return {}
    fields = sess.draft.fields
    return fields if isinstance(fields, dict) else {}


def _build_metric_payload(
    *,
    flag: bool | None,
    tone: Literal["good", "bad", "neutral"],
    current_str: str | None,
    previous_str: str | None,
    delta_str: str | None,
    delta_num: Decimal | None,
) -> dict[str, Any]:
    return {
        "flag": flag,
        "tone": tone,
        "current": current_str,
        "previous": previous_str,
        "delta": delta_str,
        "_delta_num": float(delta_num) if delta_num is not None else None,
    }


def _resolve_previous_tenures_batch(
    db: Session,
    tenures: list[InsuranceTenure],
) -> dict[str, InsuranceTenure]:
    """Batch-resolve the closest previous policy tenure for each tenure (zero N+1)."""
    if not tenures:
        return {}

    direct_prev_ids = {t.previous_tenure_id for t in tenures if t.previous_tenure_id}
    direct_by_id: dict[str, InsuranceTenure] = {}
    if direct_prev_ids:
        direct_rows = list(
            db.scalars(
                select(InsuranceTenure).where(
                    InsuranceTenure.id.in_(direct_prev_ids),
                    InsuranceTenure.deleted_at.is_(None),
                    InsuranceTenure.is_discarded.is_(False),
                )
            ).all()
        )
        direct_by_id = {pt.id: pt for pt in direct_rows}

    resolved: dict[str, InsuranceTenure] = {}
    unresolved: list[InsuranceTenure] = []
    for t in tenures:
        if t.previous_tenure_id and t.previous_tenure_id in direct_by_id:
            resolved[t.id] = direct_by_id[t.previous_tenure_id]
        else:
            unresolved.append(t)

    if not unresolved:
        return resolved

    chain_ids = {t.tenure_chain_id for t in unresolved if t.tenure_chain_id}
    veh_ids = {t.tracked_vehicle_id for t in unresolved if t.tracked_vehicle_id}
    match_clauses = []
    if chain_ids:
        match_clauses.append(InsuranceTenure.tenure_chain_id.in_(chain_ids))
    if veh_ids:
        match_clauses.append(InsuranceTenure.tracked_vehicle_id.in_(veh_ids))

    if not match_clauses:
        return resolved

    candidates = list(
        db.scalars(
            select(InsuranceTenure).where(
                or_(*match_clauses),
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
                InsuranceTenure.is_projected.is_(False),
            )
        ).all()
    )

    by_chain: dict[str, list[InsuranceTenure]] = defaultdict(list)
    by_veh: dict[str, list[InsuranceTenure]] = defaultdict(list)
    for cand in candidates:
        if cand.tenure_chain_id:
            by_chain[cand.tenure_chain_id].append(cand)
        if cand.tracked_vehicle_id:
            by_veh[cand.tracked_vehicle_id].append(cand)

    for t in unresolved:
        t_start = _dt_utc(t.coverage_start_date)
        t_year = t.coverage_start_date.year if t.coverage_start_date else None

        pool: dict[str, InsuranceTenure] = {}
        if t.tenure_chain_id:
            for c in by_chain.get(t.tenure_chain_id, []):
                pool[c.id] = c
        if t.tracked_vehicle_id:
            for c in by_veh.get(t.tracked_vehicle_id, []):
                pool[c.id] = c

        prior: list[InsuranceTenure] = []
        for c in pool.values():
            if c.id == t.id:
                continue
            c_start = _dt_utc(c.coverage_start_date)
            if c_start >= t_start:
                continue
            c_end = _dt_utc(c.coverage_end_date) if c.coverage_end_date else None
            c_year = c.coverage_start_date.year if c.coverage_start_date else None
            if t_year is not None and c_year == t_year and (c_end is None or c_end > t_start):
                continue
            prior.append(c)

        if prior:
            prior.sort(
                key=lambda c: (_dt_utc(c.coverage_start_date), _dt_utc(c.created_at)),
                reverse=True,
            )
            resolved[t.id] = prior[0]

    return resolved


def compute_policy_analysis_batch(
    db: Session,
    tenures: list[InsuranceTenure],
    *,
    prefetched_entries: list[TenureComparisonEntry] | None = None,
    prefetched_sessions_by_tenure: dict[str, list[SessionModel]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute Rank 1 vs Previous Policy analysis for a batch of tenures."""
    if not tenures:
        return {}

    curr_ids = [t.id for t in tenures]
    prev_by_curr_id = _resolve_previous_tenures_batch(db, tenures)
    prev_ids = list({pt.id for pt in prev_by_curr_id.values()})
    all_tenure_ids = list({*curr_ids, *prev_ids})

    # 1. Batch-load comparison entries for both current and previous tenures
    entries_by_tenure: dict[str, list[TenureComparisonEntry]] = defaultdict(list)
    if prefetched_entries is not None and not prev_ids:
        for e in prefetched_entries:
            if not getattr(e, "is_hidden", False):
                entries_by_tenure[e.tenure_id].append(e)
    else:
        entry_rows = list(
            db.scalars(
                select(TenureComparisonEntry).where(
                    TenureComparisonEntry.tenure_id.in_(all_tenure_ids),
                    TenureComparisonEntry.is_hidden.is_(False),
                )
            ).all()
        )
        for e in entry_rows:
            entries_by_tenure[e.tenure_id].append(e)

    # 2. Batch-load active sessions (with Draft) for current and previous tenures
    sessions_by_tenure: dict[str, list[SessionModel]] = defaultdict(list)
    sessions_by_id: dict[str, SessionModel] = {}

    cn_session_ids = [
        pt.covernote_session_id
        for pt in prev_by_curr_id.values()
        if pt.covernote_session_id
    ]
    entry_session_ids = [
        e.session_id
        for e_list in entries_by_tenure.values()
        for e in e_list
        if e.session_id
    ]

    if prefetched_sessions_by_tenure is not None and not prev_ids:
        for tid, s_list in prefetched_sessions_by_tenure.items():
            for s in s_list:
                sessions_by_tenure[tid].append(s)
                sessions_by_id[s.id] = s
    else:
        conds = [SessionModel.tenure_id.in_(all_tenure_ids)]
        extra_sids = list({*cn_session_ids, *entry_session_ids})
        if extra_sids:
            conds.append(SessionModel.id.in_(extra_sids))
        where_expr = or_(*conds) if len(conds) > 1 else conds[0]
        sess_rows = list(
            db.scalars(
                select(SessionModel)
                .options(selectinload(SessionModel.draft))
                .where(where_expr, SessionModel.status != "trash")
                .order_by(SessionModel.created_at.desc())
            ).all()
        )
        for s in sess_rows:
            sessions_by_id[s.id] = s
            if s.tenure_id:
                sessions_by_tenure[s.tenure_id].append(s)

    results: dict[str, dict[str, Any]] = {}

    for t in tenures:
        # --- Current Tenure Rank 1 Metrics ---
        curr_entries = entries_by_tenure.get(t.id, [])
        rank1_entry = _select_rank1_entry(curr_entries)
        curr_sessions = sessions_by_tenure.get(t.id, [])
        curr_quote_sessions = [
            s
            for s in curr_sessions
            if getattr(s, "document_type", "quotation") != "covernote"
            and s.id != t.covernote_session_id
            and getattr(s, "is_tenure_active", True) is not False
        ]

        has_rank1 = rank1_entry is not None or len(curr_quote_sessions) > 0
        rank1_company: str | None = None
        rank1_excess: Decimal | None = None
        rank1_premium: Decimal | None = None
        rank1_ncd: Decimal | None = None

        if has_rank1:
            rank1_sess: SessionModel | None = None
            if rank1_entry is not None and rank1_entry.session_id:
                rank1_sess = sessions_by_id.get(rank1_entry.session_id)
            if rank1_sess is None and curr_quote_sessions:
                rank1_sess = curr_quote_sessions[0]

            r1_fields = _draft_fields(rank1_sess)
            rank1_company = (
                (rank1_entry.company_name if rank1_entry and rank1_entry.company_name else None)
                or (rank1_sess.detected_company if rank1_sess and rank1_sess.detected_company else None)
            )

            if rank1_entry is not None:
                rank1_excess = q2(rank1_entry.excess)
                entry_mp = q2(rank1_entry.motor_premium)
                if entry_mp > ZERO:
                    rank1_premium = entry_mp
                elif r1_fields:
                    cand_mp = q2(_extract_vehicle_motor_premium(r1_fields))
                    if cand_mp > ZERO:
                        rank1_premium = cand_mp
            else:
                if r1_fields:
                    rank1_excess = q2(_extract_excess(r1_fields))
                    cand_mp = q2(_extract_vehicle_motor_premium(r1_fields))
                    if cand_mp > ZERO:
                        rank1_premium = cand_mp

            extracted_ncd = _extract_ncd_from_draft(r1_fields) if r1_fields else None
            if extracted_ncd is not None:
                rank1_ncd = to_decimal(extracted_ncd)
            elif t.ncd_percentage is not None:
                rank1_ncd = to_decimal(t.ncd_percentage)

        # --- Previous Tenure Metrics (Cover Note > Comparison > Quotation > Manual) ---
        prev_t = prev_by_curr_id.get(t.id)
        has_prev = False
        prev_excess: Decimal | None = None
        prev_premium: Decimal | None = None
        prev_ncd: Decimal | None = None

        if prev_t is not None:
            prev_sessions = sessions_by_tenure.get(prev_t.id, [])
            prev_cn_sess: SessionModel | None = None
            if prev_t.covernote_session_id:
                cand_cn = sessions_by_id.get(prev_t.covernote_session_id)
                if (
                    cand_cn is not None
                    and cand_cn.status != "trash"
                    and getattr(cand_cn, "document_type", "") != "unlinked_covernote"
                ):
                    prev_cn_sess = cand_cn
            if prev_cn_sess is None:
                prev_cn_sess = next(
                    (
                        s
                        for s in prev_sessions
                        if getattr(s, "document_type", "quotation") == "covernote"
                    ),
                    None,
                )

            prev_entries = entries_by_tenure.get(prev_t.id, [])
            prev_best_entry = _select_rank1_entry(prev_entries)
            prev_quote_sessions = [
                s
                for s in prev_sessions
                if getattr(s, "document_type", "quotation") != "covernote"
                and s.id != prev_t.covernote_session_id
                and getattr(s, "is_tenure_active", True) is not False
            ]

            if prev_cn_sess is not None:
                f_cn = _draft_fields(prev_cn_sess)
                if f_cn:
                    prev_excess = q2(_extract_excess(f_cn))
                    mp = q2(_extract_vehicle_motor_premium(f_cn))
                    if mp > ZERO:
                        prev_premium = mp
                if prev_premium is None and prev_t.won_premium is not None:
                    wp = to_decimal(prev_t.won_premium, ZERO)
                    if wp > ZERO:
                        eff_rt = q2(prev_t.road_tax or ZERO) if prev_t.include_road_tax is not False else ZERO
                        eff_rf = q2(prev_t.runner_fee or ZERO) if prev_t.include_runner_fee is not False else ZERO
                        cand_wp = q2(wp - eff_rt - eff_rf)
                        prev_premium = cand_wp if cand_wp > ZERO else q2(wp)
                if getattr(prev_t, "ncd_source", None) == "manual" and prev_t.ncd_percentage is not None:
                    prev_ncd = to_decimal(prev_t.ncd_percentage)
                elif f_cn:
                    ext_p_ncd = _extract_ncd_from_draft(f_cn)
                    if ext_p_ncd is not None:
                        prev_ncd = to_decimal(ext_p_ncd)
                    elif prev_t.ncd_percentage is not None:
                        prev_ncd = to_decimal(prev_t.ncd_percentage)
                elif prev_t.ncd_percentage is not None:
                    prev_ncd = to_decimal(prev_t.ncd_percentage)
                has_prev = prev_premium is not None or prev_ncd is not None or prev_excess is not None

            elif prev_best_entry is not None:
                p_sess = (
                    sessions_by_id.get(prev_best_entry.session_id)
                    if prev_best_entry.session_id
                    else (prev_quote_sessions[0] if prev_quote_sessions else None)
                )
                f_q = _draft_fields(p_sess)
                prev_excess = q2(prev_best_entry.excess)
                mp = q2(prev_best_entry.motor_premium)
                if mp <= ZERO and f_q:
                    mp = q2(_extract_vehicle_motor_premium(f_q))
                if mp <= ZERO and prev_t.won_premium is not None:
                    wp = to_decimal(prev_t.won_premium, ZERO)
                    if wp > ZERO:
                        mp = q2(wp)
                if mp > ZERO:
                    prev_premium = mp
                if prev_t.ncd_percentage is not None:
                    prev_ncd = to_decimal(prev_t.ncd_percentage)
                elif f_q:
                    ext_p_ncd = _extract_ncd_from_draft(f_q)
                    if ext_p_ncd is not None:
                        prev_ncd = to_decimal(ext_p_ncd)
                has_prev = True

            elif prev_quote_sessions:
                f_q = _draft_fields(prev_quote_sessions[0])
                if f_q:
                    prev_excess = q2(_extract_excess(f_q))
                    mp = q2(_extract_vehicle_motor_premium(f_q))
                    if mp > ZERO:
                        prev_premium = mp
                if prev_premium is None and prev_t.won_premium is not None:
                    wp = to_decimal(prev_t.won_premium, ZERO)
                    if wp > ZERO:
                        prev_premium = q2(wp)
                if prev_t.ncd_percentage is not None:
                    prev_ncd = to_decimal(prev_t.ncd_percentage)
                elif f_q:
                    ext_p_ncd = _extract_ncd_from_draft(f_q)
                    if ext_p_ncd is not None:
                        prev_ncd = to_decimal(ext_p_ncd)
                has_prev = prev_premium is not None or prev_ncd is not None or prev_excess is not None

            else:
                wp = to_decimal(prev_t.won_premium, ZERO) if prev_t.won_premium is not None else ZERO
                if wp > ZERO:
                    prev_premium = q2(wp)
                if prev_t.ncd_percentage is not None:
                    prev_ncd = to_decimal(prev_t.ncd_percentage)
                has_prev = prev_premium is not None or prev_ncd is not None

        if not has_prev:
            results[t.id] = {
                "status": "prev_na",
                "rank1_company": rank1_company,
                "excess": None,
                "premium": None,
                "ncd": None,
            }
            continue

        if not has_rank1:
            results[t.id] = {
                "status": "no_quotes",
                "rank1_company": None,
                "excess": None,
                "premium": None,
                "ncd": None,
            }
            continue

        # --- Evaluate Rules ---
        # 1. Excess: >= Previous is Yes (Red/Bad), < Previous is No (Green/Good); 0 vs 0 is No (Green/Good)
        excess_metric: dict[str, Any] | None = None
        if rank1_excess is not None and prev_excess is not None:
            is_yes = not (rank1_excess == ZERO and prev_excess == ZERO) and (rank1_excess >= prev_excess)
            delta_ex = q2(rank1_excess - prev_excess)
            excess_metric = _build_metric_payload(
                flag=is_yes,
                tone="bad" if is_yes else "good",
                current_str=_format_money_str(rank1_excess),
                previous_str=_format_money_str(prev_excess),
                delta_str=_format_money_str(delta_ex),
                delta_num=delta_ex,
            )

        # 2. Insurance Premium: >= Previous is Yes (Red/Bad), < Previous is No (Green/Good)
        premium_metric: dict[str, Any] | None = None
        if rank1_premium is not None and prev_premium is not None:
            is_yes = rank1_premium >= prev_premium
            delta_prem = q2(rank1_premium - prev_premium)
            premium_metric = _build_metric_payload(
                flag=is_yes,
                tone="bad" if is_yes else "good",
                current_str=_format_money_str(rank1_premium),
                previous_str=_format_money_str(prev_premium),
                delta_str=_format_money_str(delta_prem),
                delta_num=delta_prem,
            )

        # 3. NCD: >= Previous is Yes (Green/Good), < Previous is No (Red/Bad)
        ncd_metric: dict[str, Any] | None = None
        if rank1_ncd is not None and prev_ncd is not None:
            is_yes = rank1_ncd >= prev_ncd
            delta_ncd = q2(rank1_ncd - prev_ncd)
            ncd_metric = _build_metric_payload(
                flag=is_yes,
                tone="good" if is_yes else "bad",
                current_str=_format_pct_str(rank1_ncd),
                previous_str=_format_pct_str(prev_ncd),
                delta_str=_format_pct_str(delta_ncd),
                delta_num=delta_ncd,
            )

        results[t.id] = {
            "status": "ready",
            "rank1_company": rank1_company,
            "excess": excess_metric,
            "premium": premium_metric,
            "ncd": ncd_metric,
        }

    return results


def strip_internal_policy_analysis_fields(analysis: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a clean API-serializable copy without internal sort keys."""
    if analysis is None:
        return None
    cleaned: dict[str, Any] = {
        "status": analysis.get("status"),
        "rank1_company": analysis.get("rank1_company"),
    }
    for key in ("excess", "premium", "ncd"):
        m = analysis.get(key)
        if isinstance(m, dict):
            cleaned[key] = {
                "flag": m.get("flag"),
                "tone": m.get("tone"),
                "current": m.get("current"),
                "previous": m.get("previous"),
                "delta": m.get("delta"),
            }
        else:
            cleaned[key] = None
    return cleaned


def policy_analysis_sort_key(
    analysis: dict[str, Any] | None,
    metric: PolicyAnalysisMetricKey,
    *,
    desc: bool,
) -> tuple[int, int, float]:
    """Deterministic sort key pinning N/A / Awaiting Quotes / missing metrics to the bottom.

    - desc=True:  Alert (Red / tone='bad') first, then Good (Green / tone='good'), then N/A.
    - desc=False: Good (Green / tone='good') first, then Alert (Red / tone='bad'), then N/A.
    """
    if not analysis or analysis.get("status") != "ready":
        return (1, 0, 0.0)
    m = analysis.get(metric)
    if not isinstance(m, dict) or m.get("flag") is None:
        return (1, 0, 0.0)

    tone = m.get("tone")
    delta_num = float(m.get("_delta_num") or 0.0)
    # For excess & premium, higher delta is worse; for ncd, lower delta is worse.
    worst_first_tiebreak = delta_num if metric == "ncd" else -delta_num

    if desc:
        primary_bucket = 0 if tone == "bad" else 1
        return (0, primary_bucket, worst_first_tiebreak)

    primary_bucket = 0 if tone == "good" else 1
    return (0, primary_bucket, -worst_first_tiebreak)
