"""Service for manual Recommended Sum Insured (advisory reference, isolated from quote pricing)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as SQLAlchemySession
from sqlalchemy.orm.attributes import flag_modified

from app.domain.motor.money import q2
from app.models.tables import InsuranceCompany, InsuranceTenure, User
from app.services.activity_change_log_service import record_serious_changes
from app.services.company_names import get_insurer_compact_name

_COMMERCIAL_VEHICLE_TYPES_LOWER = frozenset({"lorry", "evcommercial", "truck", "commercial"})
_CURRENCY_PREFIX_RE = re.compile(r"^(?:RM|MYR)\s*", re.IGNORECASE)

UNSET = object()


def is_commercial_si_vehicle(vehicle_type: str | None) -> bool:
    """Return True for commercial vehicles (Lorry / EVCommercial) that use a single Recommended SI."""
    return (vehicle_type or "").strip().lower() in _COMMERCIAL_VEHICLE_TYPES_LOWER


def format_si_display(value: Decimal | None) -> str | None:
    """Format a Decimal Sum Insured amount cleanly (whole RM with commas, or 2dp when cents exist)."""
    if value is None:
        return None
    dec = q2(value)
    if dec == dec.to_integral_value():
        return f"{int(dec):,}"
    return f"{dec:,.2f}"


def parse_manual_si_amount(raw: Any) -> Decimal | None:
    """Parse an optional manual Sum Insured value into a non-negative 2dp Decimal (or None to clear)."""
    if raw is None or raw == UNSET:
        return None
    if isinstance(raw, bool):
        raise HTTPException(status_code=422, detail="Recommended Sum Insured must be a valid RM amount.")
    if isinstance(raw, Decimal):
        dec = raw
    elif isinstance(raw, (int, float)):
        try:
            dec = Decimal(str(raw))
        except (InvalidOperation, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Recommended Sum Insured must be a valid RM amount.") from exc
    else:
        txt = _CURRENCY_PREFIX_RE.sub("", str(raw).strip()).replace(",", "").strip()
        if not txt:
            return None
        try:
            dec = Decimal(txt)
        except (InvalidOperation, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Recommended Sum Insured must be a valid RM amount.") from exc

    if not dec.is_finite():
        raise HTTPException(status_code=422, detail="Recommended Sum Insured must be a finite RM amount.")
    if dec < Decimal("0"):
        raise HTTPException(status_code=422, detail="Recommended Sum Insured must be a non-negative amount.")
    return q2(dec)


def serialize_manual_recommended_si(
    tenure: InsuranceTenure,
    *,
    vehicle_type: str | None = None,
) -> dict[str, Any]:
    """Serialize both commercial single and non-commercial per-insurer Recommended Sum Insured."""
    eff_vtype = vehicle_type
    if eff_vtype is None and getattr(tenure, "tracked_vehicle", None) is not None:
        eff_vtype = getattr(tenure.tracked_vehicle, "vehicle_type", None)
    is_comm = is_commercial_si_vehicle(eff_vtype)

    single_raw = getattr(tenure, "manual_recommended_si_single", None)
    single_dec: Decimal | None = None
    if single_raw is not None:
        try:
            single_dec = q2(Decimal(str(single_raw)))
        except (InvalidOperation, ValueError):
            single_dec = None

    raw_map = getattr(tenure, "manual_recommended_si_by_insurer", None) or {}
    by_insurer: dict[str, str] = {}
    by_insurer_display: dict[str, str] = {}
    if isinstance(raw_map, dict):
        for cid, val in raw_map.items():
            cid_str = str(cid or "").strip()
            if not cid_str or val is None or str(val).strip() == "":
                continue
            try:
                dec_v = q2(Decimal(str(val)))
            except (InvalidOperation, ValueError):
                continue
            if dec_v < Decimal("0"):
                continue
            by_insurer[cid_str] = f"{dec_v:.2f}"
            disp = format_si_display(dec_v)
            if disp is not None:
                by_insurer_display[cid_str] = disp

    return {
        "mode": "single" if is_comm else "per_insurer",
        "is_commercial": is_comm,
        "single_amount": f"{single_dec:.2f}" if single_dec is not None else None,
        "single_display": format_si_display(single_dec) if single_dec is not None else None,
        "by_insurer": by_insurer,
        "by_insurer_display": by_insurer_display,
    }


def update_manual_recommended_si(
    db: SQLAlchemySession,
    tenure: InsuranceTenure,
    *,
    single_amount: Any = UNSET,
    by_insurer: dict[str, Any] | None = None,
    company_id: str | None = None,
    amount: Any = UNSET,
    vehicle_type: str | None = None,
    user: User,
) -> dict[str, Any]:
    """Validate, persist, audit-log, and commit manual Recommended Sum Insured updates."""
    now = datetime.now(timezone.utc)
    if getattr(tenure, "is_discarded", False):
        raise HTTPException(status_code=400, detail="Cannot edit a discarded tenure.")

    eff_vtype = vehicle_type
    if eff_vtype is None and getattr(tenure, "tracked_vehicle", None) is not None:
        eff_vtype = getattr(tenure.tracked_vehicle, "vehicle_type", None)

    changes_to_log: list[tuple[str, str, Any, Any, str | None]] = []

    if single_amount is not UNSET:
        old_single_raw = getattr(tenure, "manual_recommended_si_single", None)
        old_single = q2(Decimal(str(old_single_raw))) if old_single_raw is not None else None
        new_single = parse_manual_si_amount(single_amount)
        if old_single != new_single:
            tenure.manual_recommended_si_single = new_single
            changes_to_log.append(
                (
                    "recommended_sum_insured:commercial",
                    "Recommended Sum Insured (Commercial)",
                    old_single,
                    new_single,
                    None,
                )
            )

    per_insurer_updates: dict[str, Decimal | None] = {}
    if by_insurer is not None:
        if not isinstance(by_insurer, dict):
            raise HTTPException(status_code=422, detail="by_insurer must be an object keyed by company_id.")
        for raw_cid, raw_val in by_insurer.items():
            cid = str(raw_cid or "").strip()
            if not cid:
                raise HTTPException(status_code=422, detail="Company ID cannot be empty.")
            per_insurer_updates[cid] = parse_manual_si_amount(raw_val)

    if company_id is not None:
        cid = str(company_id).strip()
        if not cid:
            raise HTTPException(status_code=422, detail="company_id cannot be empty.")
        per_insurer_updates[cid] = None if amount is UNSET else parse_manual_si_amount(amount)

    if per_insurer_updates:
        requested_cids = list(per_insurer_updates.keys())
        companies = list(
            db.scalars(
                select(InsuranceCompany).where(InsuranceCompany.id.in_(requested_cids))
            ).all()
        )
        companies_by_id = {c.id: c for c in companies}
        missing = [cid for cid in requested_cids if cid not in companies_by_id]
        if missing:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown insurance company id(s): {', '.join(missing)}",
            )

        existing_map = dict(getattr(tenure, "manual_recommended_si_by_insurer", None) or {})
        for cid, new_dec in per_insurer_updates.items():
            old_raw = existing_map.get(cid)
            old_dec: Decimal | None = None
            if old_raw is not None and str(old_raw).strip() != "":
                try:
                    old_dec = q2(Decimal(str(old_raw)))
                except (InvalidOperation, ValueError):
                    old_dec = None

            if new_dec is None:
                existing_map.pop(cid, None)
            else:
                existing_map[cid] = f"{new_dec:.2f}"

            if old_dec != new_dec:
                comp = companies_by_id[cid]
                short_name = get_insurer_compact_name(comp.name)
                changes_to_log.append(
                    (
                        f"recommended_sum_insured:{cid}",
                        f"Recommended Sum Insured ({short_name})",
                        old_dec,
                        new_dec,
                        comp.name,
                    )
                )

        tenure.manual_recommended_si_by_insurer = existing_map
        flag_modified(tenure, "manual_recommended_si_by_insurer")

    if changes_to_log:
        for fk, label, before_val, after_val, comp_name in changes_to_log:
            record_serious_changes(
                db,
                tenure=tenure,
                actor_id=user.id,
                target_type="tenure",
                changes=[(fk, label, before_val, after_val)],
                company_name=comp_name,
                now=now,
            )
        tenure.last_edited_by_id = user.id
        tenure.last_edited_at = now
        tenure.last_activity_at = now

    db.commit()
    db.refresh(tenure)
    return serialize_manual_recommended_si(tenure, vehicle_type=eff_vtype)
