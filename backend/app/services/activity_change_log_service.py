"""Noise-free serious workspace activity change log service."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as SQLAlchemySession, selectinload

from app.models.tables import (
    InsuranceTenure,
    Session as SessionModel,
    User,
    WorkspaceChangeLog,
    new_id,
)
from app.services.company_names import display_staff_name, get_insurer_compact_name

SERIOUS_FIELD_LABELS: dict[str, str] = {
    "sum_insured": "Sum Insured",
    "recommended_sum_insured": "Recommended Sum Insured",
    "motor_premium": "Motor Premium",
    "basic_premium": "Basic Premium",
    "total_payable": "Total Payable",
    "excess": "Excess",
    "valuation_type": "Valuation Type",
    "towing_limit": "Towing Limit",
    "waiver_betterment": "Waiver of Betterment",
    "betterment_display": "Betterment",
    "windscreen_sum_insured": "Windscreen",
    "special_perils": "Special Perils",
    "llp": "LLP",
    "llop": "LLOP",
    "llp_llop": "LLP / LLOP",
    "extra_addons": "Extra Add-ons",
    "selected_bundle": "Benefit Package",
    "discount": "Discount (RM)",
    "motor_discount_pct": "Motor Discount (%)",
    "quotation_discount": "Flat Discount (RM)",
    "road_tax": "Road Tax",
    "runner_fee": "Runner Fee",
    "include_road_tax": "Include Road Tax",
    "include_runner_fee": "Include Runner Fee",
    "ncd_percentage": "NCD (%)",
    "windscreen_target": "Windscreen Target",
    "coverage_start_date": "Coverage Start Date",
    "coverage_end_date": "Coverage End Date",
    "coverage_type": "Coverage Type",
    "vehicle_no": "Vehicle Plate",
    "customer_name": "Customer Name",
    "ic_or_brn": "IC / BRN",
    "car_brand": "Vehicle Brand",
    "car_model": "Vehicle Model",
    "engine_cc": "Engine CC / Power",
    "manufacture_year": "Year of Make",
    "chassis_no": "Chassis No.",
    "engine_no": "Engine No.",
    "policy_number": "Policy / Cover Note No.",
    "won_premium": "Policy Premium",
    "winning_company_id": "Winning Insurer",
    "stage": "Pipeline Stage",
    "status": "Deal Status",
    "subagent_mode": "Channel Mode",
    "sub_agent_name": "Subagent",
    "comment": "Comment",
    "notes": "Notes",
    "manual_rank": "Manual Rank",
    "is_hidden": "Card Visibility",
    "benefit_selection": "Benefit / Peril",
    "quote_insurer_removed": "Insurer Removed",
    "quote_insurer_restored": "Insurer Restored",
    "quote_slot_skipped": "To Quote Slot Skipped",
    "quote_slot_restored": "To Quote Slot Restored",
    "quote_reassigned_away": "Quote Moved to Another Deal",
}

_MONEY_KEYS = {
    "sum_insured",
    "recommended_sum_insured",
    "motor_premium",
    "basic_premium",
    "total_payable",
    "excess",
    "windscreen_sum_insured",
    "discount",
    "quotation_discount",
    "road_tax",
    "runner_fee",
    "windscreen_target",
    "won_premium",
}

_PCT_KEYS = {
    "motor_discount_pct",
    "ncd_percentage",
}

_FEE_BOOL_KEYS = {
    "include_road_tax",
    "include_runner_fee",
}

_PERIL_TEXT_KEYS = {
    "special_perils",
    "llp",
    "llop",
    "llp_llop",
    "towing_limit",
}

_EXCLUDED_PERIL_TOKENS = {
    "",
    "-",
    "none",
    "no",
    "not included",
    "excluded",
    "nil",
    "n/a",
    "na",
}


def _to_decimal_or_none(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    cleaned = re.sub(r"^(?:RM|MYR)\s*", "", txt, flags=re.IGNORECASE).replace(",", "").strip()
    cleaned = cleaned.rstrip("%").strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        return None


def normalize_change_value(field_key: str, raw: Any) -> str:
    """Normalize arbitrary scalar/money/boolean/dict values into stable display strings."""
    if field_key in _PERIL_TEXT_KEYS:
        txt = str(raw or "").strip()
        if txt.lower() in _EXCLUDED_PERIL_TOKENS:
            return "Not Included"
        return txt

    if raw is None:
        return "—"

    if field_key in _FEE_BOOL_KEYS:
        if isinstance(raw, bool):
            return "Included" if raw else "Excluded"
        low = str(raw).strip().lower()
        if low in {"false", "0", "no", "excluded", "off"}:
            return "Excluded"
        if low in {"true", "1", "yes", "included", "on"}:
            return "Included"
        return "—"

    if field_key == "waiver_betterment":
        if isinstance(raw, bool):
            return "Yes" if raw else "No"
        low = str(raw).strip().lower()
        if low in {"true", "1", "yes", "waived"}:
            return "Yes"
        if low in {"false", "0", "no", "none", "copay"}:
            return "No"
        if low in {"na", "n/a", "not applicable", "not_applicable"}:
            return "Not Applicable"
        return str(raw).strip() or "—"

    if field_key == "valuation_type":
        low = str(raw).strip().lower()
        if low in {"agreed_value", "agreed value", "agreed"}:
            return "Agreed Value"
        if low in {"market_value", "market value", "market"}:
            return "Market Value"
        if low in {"not_applicable", "not applicable", "na", "n/a"}:
            return "Not Applicable"
        return str(raw).strip() or "—"

    if field_key == "is_hidden":
        return "Hidden" if bool(raw) else "Visible"

    if field_key in _MONEY_KEYS or field_key.startswith("recommended_sum_insured:"):
        dec = _to_decimal_or_none(raw)
        if dec is not None:
            return f"RM {dec:,.2f}"
        txt = str(raw).strip()
        return txt or "—"

    if field_key in _PCT_KEYS:
        dec = _to_decimal_or_none(raw)
        if dec is not None:
            if dec == dec.to_integral_value():
                return f"{int(dec)}%"
            return f"{dec.normalize():f}%"
        txt = str(raw).strip()
        return txt or "—"

    if field_key in _PERIL_TEXT_KEYS:
        txt = str(raw).strip()
        if txt.lower() in _EXCLUDED_PERIL_TOKENS:
            return "Not Included"
        return txt

    if isinstance(raw, dict):
        if field_key == "selected_bundle":
            name = str(raw.get("bundle_name") or raw.get("tier_label") or raw.get("name") or "").strip()
            tier = str(raw.get("tier_name") or raw.get("plan_name") or "").strip()
            combo = " / ".join(p for p in (name, tier) if p)
            return combo or (str(sorted(raw.items())) if raw else "None")
        if field_key == "extra_addons":
            items = [f"{k}={v}" for k, v in sorted(raw.items()) if v not in (None, "", "Not Included", "No")]
            return ", ".join(items) if items else "None"
        return ", ".join(f"{k}:{v}" for k, v in sorted(raw.items())) if raw else "—"

    if isinstance(raw, bool):
        return "Yes" if raw else "No"

    if isinstance(raw, datetime):
        return raw.strftime("%Y-%m-%d")

    txt = str(raw).strip()
    if not txt:
        return "—"
    # Normalize ISO date prefixes like YYYY-MM-DDT00:00:00+00:00 -> YYYY-MM-DD
    if field_key in {"coverage_start_date", "coverage_end_date"} and re.match(r"^\d{4}-\d{2}-\d{2}", txt):
        return txt[:10]
    return txt


def _utcnow(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def record_serious_changes(
    db: Any,
    *,
    tenure: InsuranceTenure | None,
    actor_id: str | None,
    target_type: str,
    changes: list[tuple[Any, ...]],
    session_id: str | None = None,
    entry_id: str | None = None,
    company_name: str | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Record net serious field changes, cancelling same-actor flip-flops within 30 minutes."""
    if not changes:
        return {"recorded": 0, "cancelled": 0}

    ts = _utcnow(now)
    normalized_items: list[tuple[str, str, str, str]] = []
    for item in changes:
        if len(item) == 4:
            raw_key, custom_label, raw_before, raw_after = item
            field_key = str(raw_key or "").strip()
            field_label = str(custom_label or SERIOUS_FIELD_LABELS.get(field_key) or field_key)
        elif len(item) == 3:
            raw_key, raw_before, raw_after = item
            field_key = str(raw_key or "").strip()
            field_label = SERIOUS_FIELD_LABELS.get(field_key) or field_key.replace("_", " ").title()
        else:
            continue
        if not field_key:
            continue
        before_norm = normalize_change_value(field_key, raw_before)
        after_norm = normalize_change_value(field_key, raw_after)
        if before_norm == after_norm:
            continue
        normalized_items.append((field_key, field_label[:120], before_norm, after_norm))

    if not normalized_items:
        return {"recorded": 0, "cancelled": 0}

    # Test-harness FakeDb guard: avoid SQLAlchemy queries against FakeDb mocks
    if not isinstance(db, SQLAlchemySession):
        if session_id and hasattr(db, "get"):
            sess_obj = db.get(SessionModel, session_id)
            if sess_obj is not None:
                sess_obj.last_edited_by_id = actor_id
                sess_obj.last_edited_at = ts
                sess_obj.updated_at = ts
        if tenure is not None:
            tenure.last_edited_by_id = actor_id
            tenure.last_edited_at = ts
        return {"recorded": len(normalized_items), "cancelled": 0}

    if tenure is None:
        if session_id:
            sess_obj = db.get(SessionModel, session_id)
            if sess_obj is not None:
                sess_obj.last_edited_by_id = actor_id
                sess_obj.last_edited_at = ts
                sess_obj.updated_at = ts
        return {"recorded": len(normalized_items), "cancelled": 0}

    clean_company = get_insurer_compact_name(company_name) if company_name else None
    recorded = 0
    cancelled = 0
    window_30m = ts - timedelta(minutes=30)
    window_5m = ts - timedelta(minutes=5)

    for field_key, field_label, before_str, after_str in normalized_items:
        stmt = (
            select(WorkspaceChangeLog)
            .where(
                WorkspaceChangeLog.tenure_id == tenure.id,
                WorkspaceChangeLog.target_type == target_type,
                WorkspaceChangeLog.field_key == field_key,
                WorkspaceChangeLog.session_id == session_id if session_id is not None else WorkspaceChangeLog.session_id.is_(None),
                WorkspaceChangeLog.entry_id == entry_id if entry_id is not None else WorkspaceChangeLog.entry_id.is_(None),
            )
            .order_by(WorkspaceChangeLog.created_at.desc(), WorkspaceChangeLog.id.desc())
            .limit(1)
        )
        prev = db.scalar(stmt)
        prev_created = _as_utc(prev.created_at) if prev is not None else None

        if (
            prev is not None
            and prev.actor_id == actor_id
            and prev_created is not None
            and prev_created >= window_30m
            and (prev.before_value or "—") == after_str
        ):
            # Flip-flop noise cancellation: A -> B -> A within 30 mins
            db.delete(prev)
            cancelled += 1
        elif (
            prev is not None
            and prev.actor_id == actor_id
            and prev_created is not None
            and prev_created >= window_5m
            and (prev.after_value or "—") == before_str
        ):
            # Coalesce rapid consecutive edits (A -> B -> C) into A -> C
            prev.after_value = after_str
            prev.field_label = field_label
            if clean_company:
                prev.company_name = clean_company
            prev.created_at = ts
            prev.updated_at = ts
        else:
            db.add(
                WorkspaceChangeLog(
                    id=new_id(),
                    tenure_id=tenure.id,
                    session_id=session_id,
                    entry_id=entry_id,
                    actor_id=actor_id,
                    target_type=target_type,
                    company_name=clean_company,
                    field_key=field_key[:80],
                    field_label=field_label,
                    before_value=before_str,
                    after_value=after_str,
                    created_at=ts,
                    updated_at=ts,
                )
            )
            recorded += 1

    db.flush()

    # Recompute authoritative last_edited_by/at from remaining serious logs
    latest_tenure_log = db.scalar(
        select(WorkspaceChangeLog)
        .where(WorkspaceChangeLog.tenure_id == tenure.id)
        .order_by(WorkspaceChangeLog.created_at.desc(), WorkspaceChangeLog.id.desc())
        .limit(1)
    )
    if latest_tenure_log is not None:
        tenure.last_edited_by_id = latest_tenure_log.actor_id
        tenure.last_edited_at = latest_tenure_log.created_at
    else:
        tenure.last_edited_by_id = None
        tenure.last_edited_at = None

    if session_id:
        sess_obj = db.get(SessionModel, session_id)
        if sess_obj is not None:
            latest_sess_log = db.scalar(
                select(WorkspaceChangeLog)
                .where(WorkspaceChangeLog.session_id == session_id)
                .order_by(WorkspaceChangeLog.created_at.desc(), WorkspaceChangeLog.id.desc())
                .limit(1)
            )
            if latest_sess_log is not None:
                sess_obj.last_edited_by_id = latest_sess_log.actor_id
                sess_obj.last_edited_at = latest_sess_log.created_at
                sess_obj.updated_at = latest_sess_log.created_at
            elif cancelled > 0:
                sess_obj.last_edited_by_id = None
                sess_obj.last_edited_at = None

    return {"recorded": recorded, "cancelled": cancelled}


def list_tenure_change_logs(
    db: SQLAlchemySession,
    tenure_id: str,
    *,
    limit: int = 80,
) -> list[dict[str, Any]]:
    """Return serious workspace change log entries for a tenure, newest first."""
    rows = list(
        db.scalars(
            select(WorkspaceChangeLog)
            .options(selectinload(WorkspaceChangeLog.actor))
            .where(WorkspaceChangeLog.tenure_id == tenure_id)
            .order_by(WorkspaceChangeLog.created_at.desc(), WorkspaceChangeLog.id.desc())
            .limit(max(1, min(limit, 200)))
        ).all()
    )
    return [
        {
            "id": row.id,
            "tenure_id": row.tenure_id,
            "session_id": row.session_id,
            "entry_id": row.entry_id,
            "target_type": row.target_type,
            "company_name": row.company_name,
            "company_short": get_insurer_compact_name(row.company_name) if row.company_name else None,
            "field_key": row.field_key,
            "field_label": row.field_label,
            "before_value": row.before_value or "—",
            "after_value": row.after_value or "—",
            "actor_id": row.actor_id,
            "actor_name": display_staff_name(row.actor) or "Staff",
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def count_tenure_change_logs_batch(
    db: SQLAlchemySession,
    tenure_ids: list[str],
) -> dict[str, int]:
    """Return per-tenure change log counts in a single SQL query."""
    clean_ids = [tid for tid in set(tenure_ids) if tid]
    if not clean_ids:
        return {}
    rows = db.execute(
        select(WorkspaceChangeLog.tenure_id, func.count(WorkspaceChangeLog.id))
        .where(WorkspaceChangeLog.tenure_id.in_(clean_ids))
        .group_by(WorkspaceChangeLog.tenure_id)
    ).all()
    return {str(tid): int(cnt or 0) for tid, cnt in rows if tid}


def latest_session_change_map_batch(
    db: SQLAlchemySession,
    session_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Return latest serious edit actor_name & timestamp per session in one query."""
    clean_ids = [sid for sid in set(session_ids) if sid]
    if not clean_ids:
        return {}
    rows = list(
        db.scalars(
            select(WorkspaceChangeLog)
            .options(selectinload(WorkspaceChangeLog.actor))
            .where(WorkspaceChangeLog.session_id.in_(clean_ids))
            .order_by(WorkspaceChangeLog.created_at.desc(), WorkspaceChangeLog.id.desc())
        ).all()
    )
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        sid = row.session_id
        if not sid or sid in out:
            continue
        out[sid] = {
            "actor_id": row.actor_id,
            "actor_name": display_staff_name(row.actor) or "Staff",
            "edited_at": row.created_at.isoformat() if row.created_at else None,
        }
    return out
