"""Quote task assignment engine, date-window template matrix, special client rules, and per-ledger task lifecycle."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import record_audit_event
from app.core.errors import AppError
from app.extraction.entity_classifier import is_commercial_heavy_vehicle, is_motorcycle_vehicle_info
from app.models.tables import (
    AuditEvent,
    CustomerAccount,
    InsuranceCompany,
    InsuranceTenure,
    InsurerStaffAssignment,
    QuoteSpecialAccountRule,
    QuoteTaskTemplate,
    QuoteTemplateWindow,
    Session as SessionModel,
    TenureComparisonEntry,
    TenureQuoteTask,
    TrackedVehicle,
    User,
    new_id,
)
from app.services.company_names import display_staff_name, get_insurer_compact_name, get_insurer_short_name

SCENARIOS = ("renewal", "new")
VEHICLE_BUCKETS = ("private_car", "private_motor", "commercial")
SPECIAL_SCENARIOS = ("all", "renewal", "new")
SPECIAL_BUCKETS = ("private_car", "private_motor", "commercial", "all")

BUCKET_LABELS = {
    "private_car": "Private Car",
    "private_motor": "Motorcycle",
    "commercial": "Commercial Vehicle",
    "all": "All Vehicle Types",
}
SCENARIO_LABELS = {
    "renewal": "Renewal Quote",
    "new": "New Enquiry",
    "all": "All Quotes",
}

_CHECKED_OR_LATER_STAGES = {"Checked", "Material to Client", "Follow Up", "Client Approved", "Issue Policy", "Close - Win"}
_STATUS_ORDER = {
    "policy_issued": 0,
    "checked": 1,
    "uploaded": 2,
    "pending": 3,
    "closed": 4,
    "skipped": 5,
}


def _utcnow(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def _as_utc(dt: datetime | date | None) -> datetime | None:
    if dt is None:
        return None
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _to_date(val: Any) -> date | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        clean = val.strip()[:10]
        if not clean:
            return None
        try:
            return date.fromisoformat(clean)
        except ValueError:
            return None
    return None


def _require_date(val: Any, label: str) -> date:
    parsed = _to_date(val)
    if parsed is None:
        raise AppError(f"Invalid {label} date (expected YYYY-MM-DD).", 422)
    return parsed


def classify_vehicle_bucket(
    vehicle: TrackedVehicle | None,
    tenure: InsuranceTenure | None = None,
) -> str:
    """Classify a vehicle into private_car | private_motor | commercial."""
    vtype = getattr(vehicle, "vehicle_type", None) if vehicle else None
    brand = getattr(vehicle, "car_brand", None) if vehicle else None
    model = getattr(vehicle, "car_model", None) if vehicle else None
    cap = getattr(vehicle, "engine_cc", None) if vehicle else None

    if is_commercial_heavy_vehicle(vehicle_type=vtype, car_model=model, capacity_str=cap):
        return "commercial"
    if (vtype or "").strip() in {"CompanyCar", "CompanyMotorcycle", "Commercial", "Lorry", "Truck", "EVCommercial"}:
        if (vtype or "").strip() in {"Commercial", "Lorry", "Truck", "EVCommercial"}:
            return "commercial"
    if is_motorcycle_vehicle_info(vehicle_type=vtype, car_brand=brand, car_model=model, capacity_str=cap):
        return "private_motor"
    return "private_car"


def classify_tenure_scenario(
    tenure: InsuranceTenure,
    *,
    has_earlier_tenure_for_vehicle: bool = False,
) -> str:
    """Return 'renewal' if an earlier tenure exists (or linked), else 'new'."""
    if tenure.previous_tenure_id or has_earlier_tenure_for_vehicle:
        return "renewal"
    btype = (getattr(tenure, "business_type", None) or "").strip().lower()
    if btype in {"new", "new business", "new_quote", "new quote"}:
        return "new"
    # Schema default on business_type is 'Renewal', so without any prior tenure treat standalone vehicle as 'new'.
    return "new"


def _match_company_id_by_name(
    raw_name: str | None,
    companies_by_id: dict[str, InsuranceCompany],
    companies_by_norm: dict[str, str],
) -> str | None:
    clean = (raw_name or "").strip()
    if not clean:
        return None
    if clean in companies_by_id:
        return clean
    for candidate in (
        clean.lower(),
        get_insurer_compact_name(clean).lower(),
        get_insurer_short_name(clean).lower(),
    ):
        if candidate in companies_by_norm:
            return companies_by_norm[candidate]
    low = clean.lower()
    for norm_k, cid in companies_by_norm.items():
        if norm_k and (norm_k in low or low in norm_k):
            return cid
    return None


def _match_session_company_id(
    sess: SessionModel,
    companies_by_id: dict[str, InsuranceCompany],
    companies_by_norm: dict[str, str],
) -> str | None:
    s_cid = getattr(sess, "company_id", None) or (
        getattr(sess.draft, "company_id", None) if getattr(sess, "draft", None) else None
    )
    if s_cid and s_cid in companies_by_id:
        return s_cid
    return _match_company_id_by_name(getattr(sess, "detected_company", None), companies_by_id, companies_by_norm)


def _build_company_lookup(db: Session) -> tuple[list[InsuranceCompany], dict[str, InsuranceCompany], dict[str, str]]:
    companies = list(
        db.scalars(
            select(InsuranceCompany)
            .where(InsuranceCompany.status == "active")
            .order_by(InsuranceCompany.name.asc())
        ).all()
    )
    by_id = {c.id: c for c in companies}
    by_norm: dict[str, str] = {}
    for c in companies:
        for key in (
            c.name,
            getattr(c, "slug", None),
            get_insurer_short_name(c.name),
            get_insurer_compact_name(c.name),
        ):
            clean = (key or "").strip().lower()
            if clean and clean not in by_norm:
                by_norm[clean] = c.id
    return companies, by_id, by_norm


def _load_active_staff(db: Session) -> tuple[list[User], dict[str, User]]:
    users = list(
        db.scalars(
            select(User)
            .where(User.status == "active")
            .order_by(User.name.asc(), User.email.asc())
        ).all()
    )
    return users, {u.id: u for u in users}


def _clean_company_ids(raw_cids: Any, companies_by_id: dict[str, InsuranceCompany]) -> list[str]:
    clean: list[str] = []
    for raw_cid in raw_cids or []:
        cid = str(raw_cid or "").strip()
        if cid and cid in companies_by_id and cid not in clean:
            clean.append(cid)
    return clean


def _batch_populate_missing_staff(
    db: Session,
    staff_map: dict[str, User],
    candidate_ids: Any,
) -> None:
    missing = [str(uid) for uid in candidate_ids if uid and str(uid) not in staff_map]
    if not missing:
        return
    unique_missing = list(dict.fromkeys(missing))
    for u in db.scalars(select(User).where(User.id.in_(unique_missing))).all():
        staff_map[u.id] = u


def _serialize_window_slots(
    window_id: str | None,
    tpl_map: dict[tuple[str | None, str, str], QuoteTaskTemplate],
    staff_map: dict[str, User],
    db: Session,
) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = []
    for scenario in SCENARIOS:
        for bucket in VEHICLE_BUCKETS:
            tpl = tpl_map.get((window_id, scenario, bucket))
            upd_user = staff_map.get(tpl.updated_by_id) if (tpl and tpl.updated_by_id) else None
            slots.append({
                "scenario": scenario,
                "scenario_label": SCENARIO_LABELS[scenario],
                "vehicle_bucket": bucket,
                "bucket_label": BUCKET_LABELS[bucket],
                "company_ids": list(tpl.company_ids or []) if tpl else [],
                "effective_from": tpl.effective_from.isoformat() if (tpl and tpl.effective_from) else None,
                "updated_at": tpl.updated_at.isoformat() if (tpl and tpl.updated_at) else None,
                "updated_by_name": display_staff_name(upd_user),
            })
    return slots


def get_quote_assignment_directory(db: Session) -> dict[str, list[dict[str, Any]]]:
    """Lightweight read-only insurers + staff directory for comparison/ledger UI selectors."""
    companies, _, _ = _build_company_lookup(db)
    staff_users, staff_map = _load_active_staff(db)
    assign_rows = list(db.scalars(select(InsurerStaffAssignment)).all())
    assign_by_comp = {a.insurance_company_id: a for a in assign_rows}
    _batch_populate_missing_staff(
        db,
        staff_map,
        (a.assigned_user_id for a in assign_rows if a.assigned_user_id),
    )

    insurers_out = []
    for c in companies:
        row = assign_by_comp.get(c.id)
        uid = row.assigned_user_id if row else None
        assigned_user = staff_map.get(uid) if uid else None
        insurers_out.append({
            "id": c.id,
            "name": c.name,
            "short_name": get_insurer_short_name(c.name),
            "compact_name": get_insurer_compact_name(c.name),
            "assigned_user_id": uid,
            "assigned_user_name": display_staff_name(assigned_user),
        })

    return {
        "insurers": insurers_out,
        "staff": [
            {
                "id": u.id,
                "name": display_staff_name(u) or "Staff",
                "role": u.role,
            }
            for u in staff_users
        ],
    }


def get_quote_assignments_settings(db: Session) -> dict[str, Any]:
    """Read-only configuration payload for Settings -> Quote Assignments."""
    companies, _, _ = _build_company_lookup(db)
    staff_users, staff_map = _load_active_staff(db)

    assign_rows = list(db.scalars(select(InsurerStaffAssignment)).all())
    assign_by_comp = {a.insurance_company_id: a for a in assign_rows}

    windows = list(
        db.scalars(
            select(QuoteTemplateWindow).order_by(
                QuoteTemplateWindow.policy_start_from.asc(),
                QuoteTemplateWindow.created_at.asc(),
            )
        ).all()
    )
    window_map = {w.id: w for w in windows}
    template_rows = list(db.scalars(select(QuoteTaskTemplate)).all())
    tpl_map = {(r.window_id, r.scenario, r.vehicle_bucket): r for r in template_rows}

    special_rows = list(
        db.scalars(
            select(QuoteSpecialAccountRule).order_by(
                QuoteSpecialAccountRule.customer_name_pattern.asc(),
                QuoteSpecialAccountRule.created_at.asc(),
            )
        ).all()
    )

    _batch_populate_missing_staff(
        db,
        staff_map,
        [
            *(a.assigned_user_id for a in assign_rows if a.assigned_user_id),
            *(w.updated_by_id for w in windows if w.updated_by_id),
            *(t.updated_by_id for t in template_rows if t.updated_by_id),
            *(sr.updated_by_id for sr in special_rows if sr.updated_by_id),
        ],
    )

    # Count open tenures per window using pure date bounds so counts are transparent & DB-portable
    open_start_dates = [
        _to_date(dt)
        for dt in db.scalars(
            select(InsuranceTenure.coverage_start_date).where(
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
                InsuranceTenure.status.notin_(["hit", "miss"]),
                InsuranceTenure.stage.notin_(["Close - Win", "Close - Lose"]),
                InsuranceTenure.coverage_start_date.is_not(None),
            )
        ).all()
    ]
    open_start_dates = [d for d in open_start_dates if d is not None]

    insurers_out = []
    for c in companies:
        row = assign_by_comp.get(c.id)
        uid = row.assigned_user_id if row else None
        assigned_user = staff_map.get(uid) if uid else None
        insurers_out.append({
            "id": c.id,
            "name": c.name,
            "short_name": get_insurer_short_name(c.name),
            "compact_name": get_insurer_compact_name(c.name),
            "assigned_user_id": uid,
            "assigned_user_name": display_staff_name(assigned_user),
        })

    windows_out: list[dict[str, Any]] = []
    for w in windows:
        upd_user = staff_map.get(w.updated_by_id) if w.updated_by_id else None
        w_from = _to_date(w.policy_start_from)
        w_to = _to_date(w.policy_start_to)
        matching_cnt = (
            sum(1 for d in open_start_dates if w_from <= d <= w_to)
            if (w_from and w_to)
            else 0
        )
        windows_out.append({
            "id": w.id,
            "name": w.name,
            "policy_start_from": w_from.isoformat() if w_from else "",
            "policy_start_to": w_to.isoformat() if w_to else "",
            "is_active": bool(w.is_active),
            "notes": w.notes,
            "matching_open_count": matching_cnt,
            "updated_at": w.updated_at.isoformat() if w.updated_at else None,
            "updated_by_name": display_staff_name(upd_user),
            "templates": _serialize_window_slots(w.id, tpl_map, staff_map, db),
        })

    special_out: list[dict[str, Any]] = []
    for sr in special_rows:
        upd_user = staff_map.get(sr.updated_by_id) if sr.updated_by_id else None
        win = window_map.get(sr.window_id) if sr.window_id else None
        special_out.append({
            "id": sr.id,
            "window_id": sr.window_id,
            "window_name": win.name if win else None,
            "customer_account_id": sr.customer_account_id,
            "customer_name_pattern": sr.customer_name_pattern,
            "scenario": sr.scenario,
            "scenario_label": SCENARIO_LABELS.get(sr.scenario, sr.scenario),
            "vehicle_bucket": sr.vehicle_bucket,
            "bucket_label": BUCKET_LABELS.get(sr.vehicle_bucket, sr.vehicle_bucket),
            "company_ids": list(sr.company_ids or []),
            "is_active": bool(sr.is_active),
            "notes": sr.notes,
            "updated_at": sr.updated_at.isoformat() if sr.updated_at else None,
            "updated_by_name": display_staff_name(upd_user),
        })

    corporate_accounts = [
        {"id": acc.id, "name": acc.canonical_name}
        for acc in db.scalars(
            select(CustomerAccount)
            .where(CustomerAccount.entity_type == "corporate")
            .order_by(CustomerAccount.canonical_name.asc())
            .limit(500)
        ).all()
    ]

    fallback_templates = (
        windows_out[0]["templates"]
        if windows_out
        else _serialize_window_slots(None, tpl_map, staff_map, db)
    )

    return {
        "insurers": insurers_out,
        "staff": [
            {
                "id": u.id,
                "name": display_staff_name(u) or "Staff",
                "role": u.role,
            }
            for u in staff_users
        ],
        "windows": windows_out,
        "special_rules": special_out,
        "corporate_accounts": corporate_accounts,
        "templates": fallback_templates,
    }


def _upsert_window_slots(
    db: Session,
    *,
    window_id: str,
    slots_payload: list[dict[str, Any]],
    existing_by_slot: dict[tuple[str | None, str, str], QuoteTaskTemplate],
    companies_by_id: dict[str, InsuranceCompany],
    user_id: str,
    now: datetime,
) -> None:
    by_key: dict[tuple[str, str], list[str]] = {}
    for item in slots_payload:
        if not isinstance(item, dict):
            continue
        scenario = str(item.get("scenario") or "").strip().lower()
        bucket = str(item.get("vehicle_bucket") or "").strip().lower()
        if scenario not in SCENARIOS:
            raise AppError(f"Invalid template scenario '{scenario}'.", 422)
        if bucket not in VEHICLE_BUCKETS:
            raise AppError(f"Invalid vehicle bucket '{bucket}'.", 422)
        by_key[(scenario, bucket)] = _clean_company_ids(item.get("company_ids"), companies_by_id)

    for scenario in SCENARIOS:
        for bucket in VEHICLE_BUCKETS:
            clean_cids = by_key.get((scenario, bucket), [])
            tpl = existing_by_slot.get((window_id, scenario, bucket))
            if tpl is None:
                # Only auto-create missing slots if supplied in payload or brand-new window
                tpl = QuoteTaskTemplate(
                    id=new_id(),
                    window_id=window_id,
                    scenario=scenario,
                    vehicle_bucket=bucket,
                    company_ids=clean_cids,
                    effective_from=now,
                    updated_by_id=user_id,
                )
                db.add(tpl)
                existing_by_slot[(window_id, scenario, bucket)] = tpl
            elif (scenario, bucket) in by_key:
                prev_cids = [str(x) for x in (tpl.company_ids or [])]
                if prev_cids != clean_cids:
                    tpl.company_ids = clean_cids
                    flag_modified(tpl, "company_ids")
                    tpl.effective_from = now
                    tpl.updated_by_id = user_id


def save_quote_assignments_settings(
    db: Session,
    user: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Persist insurer staff ownership, policy start-date quote windows, and special client rules."""
    now = _utcnow()
    _, companies_by_id, _ = _build_company_lookup(db)
    _, staff_map = _load_active_staff(db)

    changed_insurer_staff: dict[str, tuple[str | None, str | None]] = {}
    if isinstance(payload.get("insurer_assignments"), list):
        existing_assigns = {
            row.insurance_company_id: row
            for row in db.scalars(select(InsurerStaffAssignment)).all()
        }
        for item in payload["insurer_assignments"]:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("insurance_company_id") or "").strip()
            if not cid or cid not in companies_by_id:
                raise AppError("Unknown insurance company in assignments.", 422)
            raw_uid = item.get("assigned_user_id")
            uid = str(raw_uid).strip() if raw_uid else None
            if uid and uid not in staff_map and not db.get(User, uid):
                raise AppError("Assigned staff member not found.", 404)

            row = existing_assigns.get(cid)
            if row is None:
                row = InsurerStaffAssignment(
                    id=new_id(),
                    insurance_company_id=cid,
                    assigned_user_id=uid,
                    updated_by_id=user.id,
                )
                db.add(row)
                existing_assigns[cid] = row
                if uid is not None:
                    changed_insurer_staff[cid] = (None, uid)
            elif row.assigned_user_id != uid:
                changed_insurer_staff[cid] = (row.assigned_user_id, uid)
                row.assigned_user_id = uid
                row.updated_by_id = user.id

    existing_windows = {
        w.id: w
        for w in db.scalars(select(QuoteTemplateWindow)).all()
    }
    existing_tpls = {
        (r.window_id, r.scenario, r.vehicle_bucket): r
        for r in db.scalars(select(QuoteTaskTemplate)).all()
    }
    window_id_alias: dict[str, str] = {}

    if payload.get("windows") is not None and isinstance(payload["windows"], list):
        parsed_windows: list[tuple[str, str, date, date, bool, str | None, list[dict[str, Any]]]] = []
        active_ranges: list[tuple[str, date, date]] = []

        for item in payload["windows"]:
            if not isinstance(item, dict):
                continue
            raw_id = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not name:
                raise AppError("Every date window must have a name.", 422)
            start_d = _require_date(item.get("policy_start_from"), f"'{name}' Start From")
            end_d = _require_date(item.get("policy_start_to"), f"'{name}' Start To")
            if end_d < start_d:
                raise AppError(f"Window '{name}': End date must be on or after Start date.", 422)
            is_act = bool(item.get("is_active", True))
            if is_act:
                for prev_name, prev_s, prev_e in active_ranges:
                    if prev_s <= end_d and start_d <= prev_e:
                        raise AppError(
                            f"Active date window '{name}' ({start_d} to {end_d}) overlaps with '{prev_name}' ({prev_s} to {prev_e}).",
                            422,
                        )
                active_ranges.append((name, start_d, end_d))
            notes = (str(item.get("notes")).strip() or None) if item.get("notes") is not None else None
            slots = item.get("templates") if isinstance(item.get("templates"), list) else []
            parsed_windows.append((raw_id, name, start_d, end_d, is_act, notes, slots))

        kept_ids: set[str] = set()
        for raw_id, name, start_d, end_d, is_act, notes, slots in parsed_windows:
            if raw_id and raw_id in existing_windows:
                win = existing_windows[raw_id]
                if (
                    win.name != name
                    or _to_date(win.policy_start_from) != start_d
                    or _to_date(win.policy_start_to) != end_d
                    or bool(win.is_active) != is_act
                    or (win.notes or None) != notes
                ):
                    win.name = name
                    win.policy_start_from = start_d
                    win.policy_start_to = end_d
                    win.is_active = is_act
                    win.notes = notes
                    win.updated_by_id = user.id
                real_win_id = win.id
            else:
                real_win_id = new_id()
                win = QuoteTemplateWindow(
                    id=real_win_id,
                    name=name,
                    policy_start_from=start_d,
                    policy_start_to=end_d,
                    is_active=is_act,
                    notes=notes,
                    updated_by_id=user.id,
                )
                db.add(win)
                existing_windows[real_win_id] = win
            if raw_id:
                window_id_alias[raw_id] = real_win_id
            kept_ids.add(real_win_id)
            db.flush()
            _upsert_window_slots(
                db,
                window_id=real_win_id,
                slots_payload=slots,
                existing_by_slot=existing_tpls,
                companies_by_id=companies_by_id,
                user_id=user.id,
                now=now,
            )

        for wid, win_obj in list(existing_windows.items()):
            if wid not in kept_ids:
                db.delete(win_obj)
    elif isinstance(payload.get("templates"), list) and payload["templates"]:
        # Legacy single-matrix compatibility caller: attach to first active window (or create default span)
        target_win = next(
            iter(
                sorted(
                    existing_windows.values(),
                    key=lambda w: (_to_date(w.policy_start_from) or date.min),
                )
            ),
            None,
        )
        if target_win is None:
            target_win = QuoteTemplateWindow(
                id=new_id(),
                name="Default Active Window",
                policy_start_from=date(2020, 1, 1),
                policy_start_to=date(2035, 12, 31),
                is_active=True,
                updated_by_id=user.id,
            )
            db.add(target_win)
            db.flush()
        _upsert_window_slots(
            db,
            window_id=target_win.id,
            slots_payload=payload["templates"],
            existing_by_slot=existing_tpls,
            companies_by_id=companies_by_id,
            user_id=user.id,
            now=now,
        )

    if payload.get("special_rules") is not None and isinstance(payload["special_rules"], list):
        existing_special = {
            r.id: r for r in db.scalars(select(QuoteSpecialAccountRule)).all()
        }
        kept_sr_ids: set[str] = set()
        for item in payload["special_rules"]:
            if not isinstance(item, dict):
                continue
            raw_id = str(item.get("id") or "").strip()
            raw_win_id = str(item.get("window_id") or "").strip() or None
            resolved_win_id = window_id_alias.get(raw_win_id, raw_win_id) if raw_win_id else None
            if resolved_win_id and resolved_win_id not in existing_windows:
                resolved_win_id = None

            raw_cust_id = str(item.get("customer_account_id") or "").strip() or None
            pattern = str(item.get("customer_name_pattern") or "").strip()
            if raw_cust_id:
                acc = db.get(CustomerAccount, raw_cust_id)
                if not acc:
                    raise AppError("Linked corporate/client account not found.", 404)
                if not pattern:
                    pattern = acc.canonical_name
            if not pattern:
                raise AppError("Every special rule requires a client/company name pattern.", 422)

            scenario = str(item.get("scenario") or "all").strip().lower()
            if scenario not in SPECIAL_SCENARIOS:
                raise AppError(f"Invalid special rule scenario '{scenario}'.", 422)
            bucket = str(item.get("vehicle_bucket") or "commercial").strip().lower()
            if bucket not in SPECIAL_BUCKETS:
                raise AppError(f"Invalid special rule vehicle type '{bucket}'.", 422)

            clean_cids = _clean_company_ids(item.get("company_ids"), companies_by_id)
            is_act = bool(item.get("is_active", True))
            notes = (str(item.get("notes")).strip() or None) if item.get("notes") is not None else None

            if raw_id and raw_id in existing_special:
                sr = existing_special[raw_id]
                sr.window_id = resolved_win_id
                sr.customer_account_id = raw_cust_id
                sr.customer_name_pattern = pattern
                sr.scenario = scenario
                sr.vehicle_bucket = bucket
                sr.company_ids = clean_cids
                flag_modified(sr, "company_ids")
                sr.is_active = is_act
                sr.notes = notes
                sr.updated_by_id = user.id
                kept_sr_ids.add(sr.id)
            else:
                new_sr_id = new_id()
                sr = QuoteSpecialAccountRule(
                    id=new_sr_id,
                    window_id=resolved_win_id,
                    customer_account_id=raw_cust_id,
                    customer_name_pattern=pattern,
                    scenario=scenario,
                    vehicle_bucket=bucket,
                    company_ids=clean_cids,
                    is_active=is_act,
                    notes=notes,
                    updated_by_id=user.id,
                )
                db.add(sr)
                kept_sr_ids.add(new_sr_id)

        for srid, sr_obj in list(existing_special.items()):
            if srid not in kept_sr_ids:
                db.delete(sr_obj)

    db.flush()
    sync_summary = _sync_open_quote_tasks_after_settings_save(
        db,
        changed_insurer_staff=changed_insurer_staff,
    )

    record_audit_event(
        db,
        user.id,
        "settings.quote_assignments.update",
        "app_settings",
        None,
        {
            "setting_key": "quote_assignments",
            "insurer_count": len(payload.get("insurer_assignments") or []),
            "window_count": len(payload.get("windows") or []),
            "special_rule_count": len(payload.get("special_rules") or []),
            "sync_summary": sync_summary,
        },
    )
    db.commit()
    return {
        **get_quote_assignments_settings(db),
        "sync_summary": sync_summary,
    }


def _load_sibling_dates_by_vehicle(
    db: Session,
    tenures: list[InsuranceTenure],
) -> dict[str, list[tuple[str, datetime | None, datetime | None]]]:
    tv_ids = list({t.tracked_vehicle_id for t in tenures if t.tracked_vehicle_id})
    sibling_dates_by_tv: dict[str, list[tuple[str, datetime | None, datetime | None]]] = defaultdict(list)
    if tv_ids:
        sib_rows = db.execute(
            select(
                InsuranceTenure.id,
                InsuranceTenure.tracked_vehicle_id,
                InsuranceTenure.coverage_start_date,
                InsuranceTenure.created_at,
            ).where(
                InsuranceTenure.tracked_vehicle_id.in_(tv_ids),
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
            )
        ).all()
        for tid_s, tvid_s, cov_s, crt_s in sib_rows:
            if tvid_s:
                sibling_dates_by_tv[tvid_s].append((tid_s, _as_utc(cov_s), _as_utc(crt_s)))
    return sibling_dates_by_tv


def _has_earlier_tenure_for_vehicle(
    t: InsuranceTenure,
    sibling_dates_by_tv: dict[str, list[tuple[str, datetime | None, datetime | None]]],
) -> bool:
    if t.previous_tenure_id or not t.tracked_vehicle_id:
        return False
    t_start = _as_utc(t.coverage_start_date)
    t_crt = _as_utc(t.created_at)
    for sib_id, sib_start, sib_crt in sibling_dates_by_tv.get(t.tracked_vehicle_id, ()):
        if sib_id == t.id:
            continue
        if t_start and sib_start and sib_start < t_start:
            return True
        if t_start == sib_start and t_crt and sib_crt and sib_crt < t_crt:
            return True
    return False


def _resolve_template_cids_for_tenure(
    t: InsuranceTenure,
    *,
    is_closed: bool,
    scenario: str,
    bucket: str,
    active_windows: list[QuoteTemplateWindow],
    tpl_by_win_slot: dict[tuple[str | None, str, str], QuoteTaskTemplate],
    special_rules: list[QuoteSpecialAccountRule],
) -> tuple[QuoteTemplateWindow | None, list[str], str | None]:
    t_start_date = _to_date(getattr(t, "coverage_start_date", None))
    matched_window: QuoteTemplateWindow | None = None
    template_cids: list[str] = []
    applied_rule_label: str | None = None

    if is_closed or t_start_date is None:
        return matched_window, template_cids, applied_rule_label

    for w in active_windows:
        w_from = _to_date(w.policy_start_from)
        w_to = _to_date(w.policy_start_to)
        if w_from and w_to and w_from <= t_start_date <= w_to:
            matched_window = w
            break

    if matched_window is not None:
        tv_obj = getattr(t, "tracked_vehicle", None)
        t_cust_id = getattr(t, "customer_id", None) or (
            getattr(tv_obj, "customer_id", None) if tv_obj else None
        )
        matched_special = _select_matching_special_rule(
            special_rules,
            window_id=matched_window.id,
            scenario=scenario,
            bucket=bucket,
            customer_id=t_cust_id,
            customer_name=getattr(t, "customer_name", None) or "",
        )
        if matched_special is not None:
            template_cids = list(matched_special.company_ids or [])
            applied_rule_label = f"Special: {matched_special.customer_name_pattern}"
        else:
            tpl = tpl_by_win_slot.get((matched_window.id, scenario, bucket))
            if tpl and tpl.company_ids:
                template_cids = list(tpl.company_ids or [])
                applied_rule_label = matched_window.name
    elif not active_windows:
        legacy_tpl = tpl_by_win_slot.get((None, scenario, bucket))
        if legacy_tpl and legacy_tpl.company_ids:
            eff_from = _as_utc(legacy_tpl.effective_from)
            t_created = _as_utc(t.created_at)
            t_end = _as_utc(t.coverage_end_date)
            if eff_from is None or (t_created and t_created >= eff_from) or (t_end and t_end >= eff_from):
                template_cids = list(legacy_tpl.company_ids or [])
                applied_rule_label = "Default Template"

    return matched_window, template_cids, applied_rule_label


def _sync_open_quote_tasks_after_settings_save(
    db: Session,
    *,
    changed_insurer_staff: dict[str, tuple[str | None, str | None]],
) -> dict[str, int]:
    """Propagate Settings changes to open non-overridden tasks while preserving Policy Issued & manual overrides."""
    from sqlalchemy import or_

    open_tenure_ids = list(
        db.scalars(
            select(TenureQuoteTask.tenure_id)
            .join(InsuranceTenure, InsuranceTenure.id == TenureQuoteTask.tenure_id)
            .where(
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
                or_(InsuranceTenure.status.is_(None), InsuranceTenure.status.notin_(["hit", "miss"])),
                or_(InsuranceTenure.stage.is_(None), InsuranceTenure.stage.notin_(["Close - Win", "Close - Lose"])),
            )
            .distinct()
        ).all()
    )
    if not open_tenure_ids:
        return {"reassigned_tasks": 0, "removed_empty_tasks": 0}

    open_tenures = list(
        db.scalars(
            select(InsuranceTenure)
            .options(selectinload(InsuranceTenure.tracked_vehicle))
            .where(InsuranceTenure.id.in_(open_tenure_ids))
        ).all()
    )
    if not open_tenures:
        return {"reassigned_tasks": 0, "removed_empty_tasks": 0}

    _, companies_by_id, companies_by_norm = _build_company_lookup(db)
    active_windows = list(
        db.scalars(
            select(QuoteTemplateWindow)
            .where(QuoteTemplateWindow.is_active.is_(True))
            .order_by(QuoteTemplateWindow.policy_start_from.asc())
        ).all()
    )
    tpl_by_win_slot = {
        (r.window_id, r.scenario, r.vehicle_bucket): r
        for r in db.scalars(select(QuoteTaskTemplate)).all()
    }
    special_rules = list(
        db.scalars(
            select(QuoteSpecialAccountRule).where(QuoteSpecialAccountRule.is_active.is_(True))
        ).all()
    )
    sibling_dates_by_tv = _load_sibling_dates_by_vehicle(db, open_tenures)

    tasks_by_tenure: dict[str, list[TenureQuoteTask]] = defaultdict(list)
    for row in db.scalars(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id.in_(open_tenure_ids))
    ).all():
        tasks_by_tenure[row.tenure_id].append(row)

    quoted_cids_by_tenure: dict[str, set[str]] = defaultdict(set)
    for s in db.scalars(
        select(SessionModel)
        .options(selectinload(SessionModel.draft))
        .where(
            SessionModel.tenure_id.in_(open_tenure_ids),
            SessionModel.status != "trash",
        )
    ).all():
        if not s.tenure_id or getattr(s, "is_tenure_active", True) is False:
            continue
        cid = _match_session_company_id(s, companies_by_id, companies_by_norm)
        if cid:
            quoted_cids_by_tenure[s.tenure_id].add(cid)

    for ce in db.scalars(
        select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id.in_(open_tenure_ids))
    ).all():
        cid = (
            ce.company_id
            if (getattr(ce, "company_id", None) and ce.company_id in companies_by_id)
            else _match_company_id_by_name(getattr(ce, "company_name", None), companies_by_id, companies_by_norm)
        )
        if cid:
            quoted_cids_by_tenure[ce.tenure_id].add(cid)

    reassigned_tasks = 0
    removed_empty_tasks = 0

    for t in open_tenures:
        has_earlier = _has_earlier_tenure_for_vehicle(t, sibling_dates_by_tv)
        scenario = classify_tenure_scenario(t, has_earlier_tenure_for_vehicle=has_earlier)
        bucket = classify_vehicle_bucket(getattr(t, "tracked_vehicle", None), t)
        _, template_cids, _ = _resolve_template_cids_for_tenure(
            t,
            is_closed=False,
            scenario=scenario,
            bucket=bucket,
            active_windows=active_windows,
            tpl_by_win_slot=tpl_by_win_slot,
            special_rules=special_rules,
        )
        current_template_cids = {str(x).strip() for x in template_cids if str(x or "").strip()}
        real_cids = quoted_cids_by_tenure.get(t.id, set())

        for task_row in tasks_by_tenure.get(t.id, ()):
            if (
                task_row.source == "template"
                and task_row.status == "pending"
                and not bool(getattr(task_row, "assignment_overridden", False))
                and task_row.uploaded_session_id is None
                and task_row.company_id not in current_template_cids
                and task_row.company_id not in real_cids
            ):
                db.delete(task_row)
                removed_empty_tasks += 1
                continue

            if task_row.company_id in changed_insurer_staff:
                old_uid, new_uid = changed_insurer_staff[task_row.company_id]
                if (
                    task_row.status in ("pending", "uploaded", "checked")
                    and not bool(getattr(task_row, "assignment_overridden", False))
                    and task_row.source in ("template", "custom")
                    and (
                        task_row.assigned_user_id == old_uid
                        or (task_row.assigned_user_id is None and task_row.status == "pending")
                    )
                    and task_row.assigned_user_id != new_uid
                ):
                    task_row.assigned_user_id = new_uid
                    reassigned_tasks += 1

    db.flush()
    return {
        "reassigned_tasks": reassigned_tasks,
        "removed_empty_tasks": removed_empty_tasks,
    }


def _select_matching_special_rule(
    rules: list[QuoteSpecialAccountRule],
    *,
    window_id: str | None,
    scenario: str,
    bucket: str,
    customer_id: str | None,
    customer_name: str,
) -> QuoteSpecialAccountRule | None:
    t_cname = customer_name.strip().lower()
    t_cid = str(customer_id) if customer_id else None
    candidates: list[tuple[tuple[int, int, int, int], QuoteSpecialAccountRule]] = []
    for r in rules:
        if not r.is_active:
            continue
        if window_id is not None and r.window_id is not None and str(r.window_id) != str(window_id):
            continue
        if r.scenario != "all" and r.scenario != scenario:
            continue
        if r.vehicle_bucket != "all" and r.vehicle_bucket != bucket:
            continue

        by_id_match = bool(r.customer_account_id and t_cid and str(r.customer_account_id) == t_cid)
        pat = (r.customer_name_pattern or "").strip().lower()
        by_name_match = bool(pat and t_cname and pat in t_cname)
        if not by_id_match and not by_name_match:
            continue

        score = (
            1 if r.window_id is not None else 0,
            1 if by_id_match else 0,
            1 if r.vehicle_bucket != "all" else 0,
            1 if r.scenario != "all" else 0,
        )
        candidates.append((score, r))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def is_tenure_policy_updated(
    t: InsuranceTenure,
    *,
    has_covernote_session: bool = False,
) -> bool:
    """Return True ONLY when the policy is confirmed issued / HIT (Close - Win or hit)."""
    _ = has_covernote_session
    return bool(
        getattr(t, "stage", None) == "Close - Win"
        or getattr(t, "status", None) == "hit"
    )


def derive_quote_task_pending_phase(eff_status: str, tenure_stage: str | None) -> tuple[str, str]:
    """Map resolved task status + tenure pipeline stage into the 5-phase operational indicator."""
    if eff_status == "policy_issued":
        return "done", "Policy Issued"
    if eff_status == "closed":
        return "closed", "Closed"
    if eff_status == "skipped":
        return "skipped", "Skipped"
    if eff_status == "pending":
        return "pending_upload", "Pending Upload"
    if eff_status == "uploaded":
        return "pending_check", "Pending Check"
    st = (tenure_stage or "").strip()
    if st in ("Client Approved", "Issue Policy"):
        return "pending_policy", "Pending Policy"
    if st in ("Material to Client", "Follow Up"):
        return "pending_followup", "Pending Follow Up"
    return "pending_mtc", "Pending MTC"


def _resolve_quoted_and_policy_for_tenure(
    t: InsuranceTenure,
    *,
    t_sessions: list[SessionModel],
    comp_entries: list[TenureComparisonEntry],
    covernote_sess: SessionModel | None,
    companies_by_id: dict[str, InsuranceCompany],
    companies_by_norm: dict[str, str],
    staff_map: dict[str, User],
    extra_sessions_by_id: dict[str, SessionModel],
) -> tuple[dict[str, dict[str, Any]], str | None, str | None, str | None, datetime | None]:
    """Build per-company quoted info and Cover-Note/HIT policy insurer info strictly from real records."""
    quoted_by_comp: dict[str, dict[str, Any]] = {}
    for s in t_sessions:
        if getattr(s, "status", None) == "trash":
            continue
        if getattr(s, "document_type", "quotation") == "covernote" or s.id == t.covernote_session_id:
            continue
        if getattr(s, "is_tenure_active", True) is False:
            continue
        cid = _match_session_company_id(s, companies_by_id, companies_by_norm)
        if not cid:
            continue
        prev = quoted_by_comp.get(cid)
        s_chk_at = getattr(s, "checked_at", None)
        s_chk_uid = getattr(s, "checked_by_id", None)
        s_chk_user = getattr(s, "checked_by", None) or (staff_map.get(s_chk_uid) if s_chk_uid else None)
        s_chk_name = display_staff_name(s_chk_user)
        if prev is None or ((_as_utc(s.created_at) or _utcnow()) > (_as_utc(prev.get("uploaded_at")) or _utcnow())):
            up_uid = getattr(s, "owner_id", None)
            up_user = getattr(s, "owner", None) or (staff_map.get(up_uid) if up_uid else None)
            quoted_by_comp[cid] = {
                "session_id": s.id,
                "uploaded_by_id": up_uid,
                "uploaded_by_name": display_staff_name(up_user),
                "uploaded_at": s.created_at,
                "checked_at": s_chk_at,
                "checked_by_id": s_chk_uid,
                "checked_by_name": s_chk_name,
            }
        elif s_chk_at and not prev.get("checked_at"):
            prev["checked_at"] = s_chk_at
            prev["checked_by_id"] = s_chk_uid
            prev["checked_by_name"] = s_chk_name

    for entry in comp_entries:
        cid = None
        if getattr(entry, "company_id", None) and entry.company_id in companies_by_id:
            cid = entry.company_id
        else:
            cid = _match_company_id_by_name(getattr(entry, "company_name", None), companies_by_id, companies_by_norm)
        if not cid or cid in quoted_by_comp:
            continue
        entry_sid = getattr(entry, "session_id", None)
        linked_sess = extra_sessions_by_id.get(entry_sid) if entry_sid else None
        if entry_sid:
            if (
                linked_sess is None
                or getattr(linked_sess, "status", None) == "trash"
                or getattr(linked_sess, "is_tenure_active", True) is False
                or getattr(linked_sess, "document_type", None) == "covernote"
                or entry_sid == t.covernote_session_id
            ):
                continue
        up_uid = getattr(linked_sess, "owner_id", None) if linked_sess else None
        up_user = (
            getattr(linked_sess, "owner", None) or (staff_map.get(up_uid) if up_uid else None)
            if linked_sess
            else None
        )
        l_chk_uid = getattr(linked_sess, "checked_by_id", None) if linked_sess else None
        l_chk_user = (
            getattr(linked_sess, "checked_by", None) or (staff_map.get(l_chk_uid) if l_chk_uid else None)
            if linked_sess
            else None
        )
        quoted_by_comp[cid] = {
            "session_id": entry_sid,
            "uploaded_by_id": up_uid,
            "uploaded_by_name": display_staff_name(up_user),
            "uploaded_at": getattr(linked_sess, "created_at", None) or getattr(entry, "created_at", None),
            "checked_at": getattr(linked_sess, "checked_at", None) if linked_sess else None,
            "checked_by_id": l_chk_uid,
            "checked_by_name": display_staff_name(l_chk_user),
        }

    # Resolve Cover Note / Policy Issued insurer
    policy_comp_id: str | None = None
    policy_issuer_name: str | None = None
    policy_session_id: str | None = None
    policy_issued_at: datetime | None = None

    cn = covernote_sess
    if cn is None:
        for s in t_sessions:
            if getattr(s, "status", None) != "trash" and getattr(s, "document_type", None) == "covernote":
                cn = s
                break

    if cn is not None and getattr(cn, "status", None) != "trash":
        policy_comp_id = _match_session_company_id(cn, companies_by_id, companies_by_norm)
        cn_uid = getattr(cn, "owner_id", None)
        cn_user = getattr(cn, "owner", None) or (staff_map.get(cn_uid) if cn_uid else None)
        policy_issuer_name = display_staff_name(cn_user)
        policy_session_id = cn.id
        policy_issued_at = cn.created_at

    is_closed = bool(
        t.stage in ("Close - Win", "Close - Lose")
        or t.status in ("hit", "miss")
        or t.covernote_session_id
        or (t.policy_number and str(t.policy_number).strip())
    )
    if policy_comp_id is None and (t.stage == "Close - Win" or t.status == "hit"):
        if t.winning_company_id and t.winning_company_id in companies_by_id:
            policy_comp_id = t.winning_company_id
        elif getattr(t, "winning_company_name", None):
            policy_comp_id = _match_company_id_by_name(t.winning_company_name, companies_by_id, companies_by_norm)
        if policy_comp_id is None and len(comp_entries) > 0:
            # Check manual winner rank=1 / rank field ONLY when status is hit & covernote wasn't linked yet
            best = sorted(comp_entries, key=lambda e: (e.manual_rank or e.rank or 999))[0]
            policy_comp_id = _match_company_id_by_name(
                best.company_id or best.company_name, companies_by_id, companies_by_norm
            )

    _ = is_closed
    return quoted_by_comp, policy_comp_id, policy_issuer_name, policy_session_id, policy_issued_at


def resolve_quote_tasks_for_tenures_batch(
    db: Session,
    tenures: list[InsuranceTenure],
    sessions_by_tenure: dict[str, list[SessionModel]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Strictly read-only batch resolver of required/assigned/uploaded/checked/policy tasks per tenure."""
    if not tenures:
        return {}

    tenure_ids = [t.id for t in tenures]
    companies, companies_by_id, companies_by_norm = _build_company_lookup(db)
    comp_order = {c.id: idx for idx, c in enumerate(companies)}
    _, staff_map = _load_active_staff(db)

    assign_by_comp: dict[str, str | None] = {
        a.insurance_company_id: a.assigned_user_id
        for a in db.scalars(select(InsurerStaffAssignment)).all()
    }
    active_windows = list(
        db.scalars(
            select(QuoteTemplateWindow)
            .where(QuoteTemplateWindow.is_active.is_(True))
            .order_by(QuoteTemplateWindow.policy_start_from.asc())
        ).all()
    )
    tpl_rows = list(db.scalars(select(QuoteTaskTemplate)).all())
    tpl_by_win_slot: dict[tuple[str | None, str, str], QuoteTaskTemplate] = {
        (r.window_id, r.scenario, r.vehicle_bucket): r
        for r in tpl_rows
    }
    special_rules = list(
        db.scalars(
            select(QuoteSpecialAccountRule).where(QuoteSpecialAccountRule.is_active.is_(True))
        ).all()
    )

    explicit_rows = list(
        db.scalars(
            select(TenureQuoteTask).where(TenureQuoteTask.tenure_id.in_(tenure_ids))
        ).all()
    )
    explicit_by_tenure: dict[str, list[TenureQuoteTask]] = defaultdict(list)
    for row in explicit_rows:
        explicit_by_tenure[row.tenure_id].append(row)

    comp_entries_rows = list(
        db.scalars(
            select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id.in_(tenure_ids))
        ).all()
    )
    comp_entries_by_tenure: dict[str, list[TenureComparisonEntry]] = defaultdict(list)
    for ce in comp_entries_rows:
        comp_entries_by_tenure[ce.tenure_id].append(ce)

    if sessions_by_tenure is None:
        auto_sess_by_tenure: dict[str, list[SessionModel]] = defaultdict(list)
        for s in db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(SessionModel.tenure_id.in_(tenure_ids), SessionModel.status != "trash")
        ).all():
            if s.tenure_id:
                auto_sess_by_tenure[s.tenure_id].append(s)
        sessions_map_input = auto_sess_by_tenure
    else:
        sessions_map_input = sessions_by_tenure
    loaded_sess_by_id: dict[str, SessionModel] = {}
    for t_sess_list in sessions_map_input.values():
        for s in t_sess_list:
            loaded_sess_by_id[s.id] = s

    needed_sess_ids: set[str] = set()
    for t in tenures:
        if t.covernote_session_id and t.covernote_session_id not in loaded_sess_by_id:
            needed_sess_ids.add(t.covernote_session_id)
    for ce_list in comp_entries_by_tenure.values():
        for ce in ce_list:
            if getattr(ce, "session_id", None) and ce.session_id not in loaded_sess_by_id:
                needed_sess_ids.add(ce.session_id)
    for t_rows in explicit_by_tenure.values():
        for r in t_rows:
            if getattr(r, "uploaded_session_id", None) and r.uploaded_session_id not in loaded_sess_by_id:
                needed_sess_ids.add(r.uploaded_session_id)

    if needed_sess_ids:
        for s in db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(SessionModel.id.in_(list(needed_sess_ids)))
        ).all():
            loaded_sess_by_id[s.id] = s

    # Detect earlier historical tenures per vehicle for Renewal vs New Enquiry classification
    sibling_dates_by_tv = _load_sibling_dates_by_vehicle(db, tenures)

    # Batch load any missing referenced users (assigners, uploaders, checkers, covernote issuers)
    extra_uid_candidates: set[str] = set()
    for rows in explicit_by_tenure.values():
        for r in rows:
            if r.assigned_user_id:
                extra_uid_candidates.add(r.assigned_user_id)
            if r.uploaded_by_id:
                extra_uid_candidates.add(r.uploaded_by_id)
            if getattr(r, "checked_by_id", None):
                extra_uid_candidates.add(r.checked_by_id)
            if getattr(r, "remark_updated_by_id", None):
                extra_uid_candidates.add(r.remark_updated_by_id)
    for uid in assign_by_comp.values():
        if uid:
            extra_uid_candidates.add(uid)
    for s in loaded_sess_by_id.values():
        if getattr(s, "owner_id", None):
            extra_uid_candidates.add(s.owner_id)
        if getattr(s, "checked_by_id", None):
            extra_uid_candidates.add(s.checked_by_id)
    for t in tenures:
        if getattr(t, "checked_by_id", None):
            extra_uid_candidates.add(t.checked_by_id)
    missing_uids = [uid for uid in extra_uid_candidates if uid not in staff_map]
    if missing_uids:
        for u in db.scalars(select(User).where(User.id.in_(missing_uids))).all():
            staff_map[u.id] = u

    out: dict[str, dict[str, Any]] = {}
    for t in tenures:
        has_earlier = _has_earlier_tenure_for_vehicle(t, sibling_dates_by_tv)

        scenario = classify_tenure_scenario(t, has_earlier_tenure_for_vehicle=has_earlier)
        bucket = classify_vehicle_bucket(getattr(t, "tracked_vehicle", None), t)
        is_closed = bool(
            t.stage in ("Close - Win", "Close - Lose")
            or t.status in ("hit", "miss")
        )
        checked_by_user = getattr(t, "checked_by", None) or (
            staff_map.get(t.checked_by_id) if getattr(t, "checked_by_id", None) else None
        )
        checked_by_name = display_staff_name(checked_by_user)

        t_sessions = sessions_map_input.get(t.id, [])
        cn_sess = loaded_sess_by_id.get(t.covernote_session_id) if t.covernote_session_id else None
        quoted_by_comp, policy_comp_id, policy_issuer_name, policy_session_id, policy_issued_at = (
            _resolve_quoted_and_policy_for_tenure(
                t,
                t_sessions=t_sessions,
                comp_entries=comp_entries_by_tenure.get(t.id, []),
                covernote_sess=cn_sess,
                companies_by_id=companies_by_id,
                companies_by_norm=companies_by_norm,
                staff_map=staff_map,
                extra_sessions_by_id=loaded_sess_by_id,
            )
        )
        policy_updated = is_tenure_policy_updated(
            t,
            has_covernote_session=(cn_sess is not None or policy_comp_id is not None),
        )

        # Resolve Policy Start-Date Window + Special Rule ONLY for open tenures
        matched_window, template_cids, applied_rule_label = _resolve_template_cids_for_tenure(
            t,
            is_closed=is_closed,
            scenario=scenario,
            bucket=bucket,
            active_windows=active_windows,
            tpl_by_win_slot=tpl_by_win_slot,
            special_rules=special_rules,
        )
        template_cids_set = {str(x).strip() for x in template_cids if str(x or "").strip()}

        # Combine explicit DB rows + active window template slots + historical comparison/policy markers
        raw_items: list[dict[str, Any]] = []
        seen_cids: set[str] = set()
        t_explicit = explicit_by_tenure.get(t.id, [])

        for r in t_explicit:
            comp = companies_by_id.get(r.company_id) or db.get(InsuranceCompany, r.company_id)
            if not comp:
                continue
            has_real_quote_or_policy = (comp.id in quoted_by_comp) or (comp.id == policy_comp_id)
            is_override = bool(getattr(r, "assignment_overridden", False))
            is_untouched_empty_template = (
                not is_closed
                and r.source == "template"
                and r.status == "pending"
                and not has_real_quote_or_policy
                and not is_override
                and r.uploaded_session_id is None
                and not (getattr(r, "remark", None) or "").strip()
            )
            if is_untouched_empty_template and comp.id not in template_cids_set:
                continue

            seen_cids.add(comp.id)
            if is_closed or policy_updated or r.status == "policy_issued":
                eff_uid = r.assigned_user_id
            elif is_override or r.source == "seeded":
                eff_uid = r.assigned_user_id
            elif r.source == "template":
                eff_uid = assign_by_comp[comp.id] if comp.id in assign_by_comp else r.assigned_user_id
            else:
                eff_uid = (
                    assign_by_comp[comp.id]
                    if (comp.id in assign_by_comp and r.assigned_user_id is None)
                    else r.assigned_user_id
                )
            raw_items.append({
                "id": r.id,
                "comp": comp,
                "assigned_user_id": eff_uid,
                "assignment_overridden": is_override,
                "explicit_status": r.status,
                "source": r.source or "template",
                "stored_session_id": r.uploaded_session_id,
                "stored_uploaded_by_id": r.uploaded_by_id,
                "stored_uploaded_at": r.uploaded_at,
                "stored_checked_at": getattr(r, "checked_at", None),
                "stored_checked_by_id": getattr(r, "checked_by_id", None),
                "remark": (getattr(r, "remark", None) or "").strip() or None,
                "remark_updated_by_id": getattr(r, "remark_updated_by_id", None),
                "remark_updated_at": getattr(r, "remark_updated_at", None),
            })

        if not is_closed and template_cids:
            for raw_cid in template_cids:
                cid = str(raw_cid or "").strip()
                if not cid or cid in seen_cids:
                    continue
                comp = companies_by_id.get(cid)
                if not comp:
                    continue
                seen_cids.add(cid)
                raw_items.append({
                    "id": None,
                    "comp": comp,
                    "assigned_user_id": assign_by_comp.get(cid),
                    "assignment_overridden": False,
                    "explicit_status": None,
                    "source": "template",
                    "stored_session_id": None,
                    "stored_uploaded_by_id": None,
                    "stored_uploaded_at": None,
                    "stored_checked_at": None,
                    "stored_checked_by_id": None,
                })

        # Add any insurers present in Comparison Workspace, Sessions, or Cover Note that aren't already listed
        discovered_cids: list[str] = []
        if policy_comp_id and policy_comp_id not in seen_cids:
            discovered_cids.append(policy_comp_id)
        for cid in sorted(quoted_by_comp.keys(), key=lambda x: comp_order.get(x, 999)):
            if cid not in seen_cids and cid not in discovered_cids:
                discovered_cids.append(cid)

        for cid in discovered_cids:
            comp = companies_by_id.get(cid)
            if not comp:
                continue
            seen_cids.add(cid)
            raw_items.append({
                "id": None,
                "comp": comp,
                "assigned_user_id": None,  # Never invent default PIC on historical seeded items
                "assignment_overridden": False,
                "explicit_status": None,
                "source": "seeded",
                "stored_session_id": None,
                "stored_uploaded_by_id": None,
                "stored_uploaded_at": None,
                "stored_checked_at": None,
                "stored_checked_by_id": None,
                "remark": None,
                "remark_updated_by_id": None,
                "remark_updated_at": None,
            })

        tasks: list[dict[str, Any]] = []
        for item in raw_items:
            comp: InsuranceCompany = item["comp"]
            cid = comp.id
            eff_uid = item["assigned_user_id"]
            eff_user = staff_map.get(eff_uid) if eff_uid else None
            assigned_name = display_staff_name(eff_user)
            qinfo = quoted_by_comp.get(cid)
            explicit_st = item["explicit_status"]

            stored_chk_at = item.get("stored_checked_at")
            stored_chk_uid = item.get("stored_checked_by_id")
            stored_chk_user = staff_map.get(stored_chk_uid) if stored_chk_uid else None
            stored_chk_name = display_staff_name(stored_chk_user)

            eff_checked_at: datetime | None = None
            eff_checked_by_name: str | None = None
            auto_checked_by_policy = False

            if explicit_st == "skipped" and cid != policy_comp_id and qinfo is None:
                eff_status = "skipped"
                stage_label = "Skipped"
                up_uid = item["stored_uploaded_by_id"]
                up_user = staff_map.get(up_uid) if up_uid else None
                up_name = display_staff_name(up_user)
                up_at = item["stored_uploaded_at"]
                up_sid = item["stored_session_id"]
                display_actor = None
            elif cid == policy_comp_id and policy_updated:
                eff_status = "policy_issued"
                stage_label = "Policy"
                up_uid = (qinfo or {}).get("uploaded_by_id") or item["stored_uploaded_by_id"]
                up_user = staff_map.get(up_uid) if up_uid else None
                up_name = (qinfo or {}).get("uploaded_by_name") or display_staff_name(up_user)
                up_at = policy_issued_at or (qinfo or {}).get("uploaded_at") or item["stored_uploaded_at"]
                up_sid = policy_session_id or (qinfo or {}).get("session_id") or item["stored_session_id"]
                eff_checked_at = (qinfo or {}).get("checked_at") or stored_chk_at or policy_issued_at or getattr(t, "checked_at", None)
                eff_checked_by_name = (qinfo or {}).get("checked_by_name") or stored_chk_name or checked_by_name or policy_issuer_name
                display_actor = policy_issuer_name or up_name
            elif qinfo is not None:
                up_uid = qinfo.get("uploaded_by_id") or item["stored_uploaded_by_id"]
                up_user = staff_map.get(up_uid) if up_uid else None
                up_name = qinfo.get("uploaded_by_name") or display_staff_name(up_user)
                up_at = qinfo.get("uploaded_at") or item["stored_uploaded_at"]
                up_sid = qinfo.get("session_id") or item["stored_session_id"]
                quote_explicitly_checked = bool(
                    qinfo.get("checked_at")
                    or stored_chk_at
                    or (t.checked_session_id and qinfo.get("session_id") == t.checked_session_id)
                )
                if policy_updated:
                    eff_status = "checked"
                    stage_label = "Checked"
                    eff_checked_at = (
                        qinfo.get("checked_at")
                        or stored_chk_at
                        or policy_issued_at
                        or getattr(t, "checked_at", None)
                    )
                    eff_checked_by_name = (
                        qinfo.get("checked_by_name")
                        or stored_chk_name
                        or checked_by_name
                        or up_name
                        or policy_issuer_name
                    )
                    auto_checked_by_policy = not quote_explicitly_checked
                    display_actor = eff_checked_by_name or up_name
                elif quote_explicitly_checked:
                    eff_status = "checked"
                    stage_label = "Checked"
                    eff_checked_at = qinfo.get("checked_at") or stored_chk_at or getattr(t, "checked_at", None)
                    eff_checked_by_name = (
                        qinfo.get("checked_by_name")
                        or stored_chk_name
                        or checked_by_name
                    )
                    display_actor = eff_checked_by_name or up_name
                else:
                    eff_status = "uploaded"
                    stage_label = "Uploaded"
                    display_actor = up_name
            elif cid == policy_comp_id and not policy_updated:
                # Attached unconfirmed Cover Note PDF waiting for Issue Policy confirmation (reverted Hit)
                eff_status = "checked"
                stage_label = "Pending Policy"
                up_uid = (cn_sess.owner_id if cn_sess else None) or item["stored_uploaded_by_id"]
                up_user = staff_map.get(up_uid) if up_uid else None
                up_name = display_staff_name(up_user)
                up_at = policy_issued_at or item["stored_uploaded_at"]
                up_sid = policy_session_id or item["stored_session_id"]
                eff_checked_at = stored_chk_at or getattr(t, "checked_at", None)
                eff_checked_by_name = stored_chk_name or checked_by_name or policy_issuer_name
                display_actor = assigned_name or up_name
            elif explicit_st in ("uploaded", "checked", "policy_issued"):
                stored_sid = item["stored_session_id"]
                stored_sess_obj = loaded_sess_by_id.get(stored_sid) if stored_sid else None
                stored_sess_dead = bool(
                    stored_sid
                    and (
                        stored_sess_obj is None
                        or getattr(stored_sess_obj, "status", None) == "trash"
                        or getattr(stored_sess_obj, "is_tenure_active", True) is False
                    )
                )
                if stored_sess_dead or (explicit_st == "policy_issued" and not policy_updated):
                    if item["source"] in ("custom", "seeded") and cid not in template_cids_set:
                        continue
                    eff_status = "closed" if is_closed else "pending"
                    stage_label = "Closed" if is_closed else "To Quote"
                    up_uid = None
                    up_user = None
                    up_name = None
                    up_at = None
                    up_sid = None
                    display_actor = assigned_name
                else:
                    up_uid = item["stored_uploaded_by_id"]
                    up_user = staff_map.get(up_uid) if up_uid else None
                    up_name = display_staff_name(up_user)
                    up_at = item["stored_uploaded_at"]
                    up_sid = stored_sid
                    if explicit_st == "policy_issued" and policy_updated:
                        eff_status = "policy_issued"
                        stage_label = "Policy"
                        eff_checked_at = stored_chk_at or policy_issued_at or getattr(t, "checked_at", None)
                        eff_checked_by_name = stored_chk_name or checked_by_name or policy_issuer_name
                        display_actor = up_name or assigned_name
                    elif explicit_st in ("checked", "policy_issued") and (policy_updated or stored_chk_at):
                        eff_status = "checked"
                        stage_label = "Checked"
                        eff_checked_at = stored_chk_at or policy_issued_at or getattr(t, "checked_at", None)
                        eff_checked_by_name = stored_chk_name or checked_by_name or policy_issuer_name
                        auto_checked_by_policy = bool(policy_updated and not stored_chk_at)
                        display_actor = eff_checked_by_name or up_name or assigned_name
                    else:
                        eff_status = "uploaded"
                        stage_label = "Uploaded"
                        display_actor = up_name or assigned_name
            elif is_closed:
                eff_status = "closed"
                stage_label = "Closed"
                up_uid = item["stored_uploaded_by_id"]
                up_user = staff_map.get(up_uid) if up_uid else None
                up_name = display_staff_name(up_user)
                up_at = item["stored_uploaded_at"]
                up_sid = item["stored_session_id"]
                display_actor = assigned_name
            else:
                eff_status = "pending"
                stage_label = "To Quote"
                up_uid = item["stored_uploaded_by_id"]
                up_user = staff_map.get(up_uid) if up_uid else None
                up_name = display_staff_name(up_user)
                up_at = item["stored_uploaded_at"]
                up_sid = item["stored_session_id"]
                display_actor = assigned_name

            pending_phase, pending_phase_label = derive_quote_task_pending_phase(eff_status, getattr(t, "stage", None))
            is_reassigned_after_upload = bool(
                up_uid
                and eff_status in ("uploaded", "checked", "policy_issued")
                and (
                    (eff_uid is not None and eff_uid != up_uid)
                    or (eff_uid is None and bool(item.get("assignment_overridden", False)))
                )
            )
            tasks.append({
                "id": item["id"],
                "company_id": cid,
                "company_name": comp.name,
                "short_name": get_insurer_short_name(comp.name),
                "compact_name": get_insurer_compact_name(comp.name),
                "assigned_user_id": eff_uid,
                "assigned_user_name": assigned_name,
                "assignment_overridden": bool(item.get("assignment_overridden", False)),
                "reassigned_after_upload": is_reassigned_after_upload,
                "status": eff_status,
                "is_done": eff_status == "policy_issued",
                "stage_label": stage_label,
                "pending_phase": pending_phase,
                "pending_phase_label": pending_phase_label,
                "source": item["source"],
                "uploaded_session_id": up_sid,
                "uploaded_by_id": up_uid,
                "uploaded_by_name": up_name,
                "uploaded_at": up_at.isoformat() if up_at else None,
                "checked_at": eff_checked_at.isoformat() if eff_checked_at else None,
                "checked_by_name": eff_checked_by_name if eff_status in ("checked", "policy_issued") else None,
                "auto_checked_by_policy": auto_checked_by_policy,
                "policy_issued_by_name": policy_issuer_name if eff_status == "policy_issued" else None,
                "display_actor": display_actor,
                "remark": item.get("remark"),
                "remark_updated_by_name": (
                    display_staff_name(staff_map.get(item["remark_updated_by_id"]))
                    if (item.get("remark") and item.get("remark_updated_by_id"))
                    else None
                ),
                "remark_updated_at": (
                    item["remark_updated_at"].isoformat()
                    if (item.get("remark") and item.get("remark_updated_at"))
                    else None
                ),
            })

        tasks.sort(
            key=lambda x: (
                _STATUS_ORDER.get(x["status"], 9),
                comp_order.get(x["company_id"], 999),
            )
        )

        pending_cnt = sum(1 for item in tasks if item["status"] == "pending")
        uploaded_cnt = sum(1 for item in tasks if item["status"] == "uploaded")
        checked_cnt = sum(1 for item in tasks if item["status"] == "checked")
        policy_cnt = sum(1 for item in tasks if item["status"] == "policy_issued")
        required_cnt = sum(1 for item in tasks if item["status"] in ("pending", "uploaded", "checked", "policy_issued"))

        # Guided placeholder slots for Comparison Workspace on empty future tenures outside active date windows
        suggested_tasks: list[dict[str, Any]] = []
        suggested_rule_label: str | None = None
        if not is_closed and required_cnt == 0:
            skipped_cids = {r.company_id for r in t_explicit if r.status == "skipped"}
            tv_obj = getattr(t, "tracked_vehicle", None)
            t_cust_id = getattr(t, "customer_id", None) or (
                getattr(tv_obj, "customer_id", None) if tv_obj else None
            )
            suggested_cids: list[str] = []

            sug_special = _select_matching_special_rule(
                special_rules,
                window_id=None,
                scenario=scenario,
                bucket=bucket,
                customer_id=t_cust_id,
                customer_name=getattr(t, "customer_name", None) or "",
            )
            if sug_special is not None and sug_special.company_ids:
                suggested_cids = list(sug_special.company_ids or [])
                suggested_rule_label = f"Special: {sug_special.customer_name_pattern}"
            elif active_windows:
                fallback_win = active_windows[-1]
                win_tpl = tpl_by_win_slot.get((fallback_win.id, scenario, bucket))
                if win_tpl and win_tpl.company_ids:
                    suggested_cids = list(win_tpl.company_ids or [])
                    suggested_rule_label = f"Suggested ({fallback_win.name})"
            else:
                legacy_tpl = tpl_by_win_slot.get((None, scenario, bucket))
                if legacy_tpl and legacy_tpl.company_ids:
                    suggested_cids = list(legacy_tpl.company_ids or [])
                    suggested_rule_label = "Suggested Template"

            if not suggested_cids:
                slug_priority = ("takaful-malaysia", "liberty", "etiqa")
                by_slug = {
                    (getattr(c, "slug", "") or "").strip().lower(): c.id
                    for c in companies
                }
                for sl in slug_priority:
                    if sl in by_slug:
                        suggested_cids.append(by_slug[sl])
                if suggested_cids:
                    suggested_rule_label = "Recommended Insurers"

            for raw_cid in suggested_cids:
                cid = str(raw_cid or "").strip()
                if not cid or cid in skipped_cids or cid in quoted_by_comp:
                    continue
                comp = companies_by_id.get(cid)
                if not comp:
                    continue
                eff_uid = assign_by_comp.get(cid)
                eff_user = staff_map.get(eff_uid) if eff_uid else None
                assigned_name = display_staff_name(eff_user)
                suggested_tasks.append({
                    "id": None,
                    "company_id": cid,
                    "company_name": comp.name,
                    "short_name": get_insurer_short_name(comp.name),
                    "compact_name": get_insurer_compact_name(comp.name),
                    "assigned_user_id": eff_uid,
                    "assigned_user_name": assigned_name,
                    "assignment_overridden": False,
                    "reassigned_after_upload": False,
                    "status": "pending",
                    "is_done": False,
                    "stage_label": "To Quote",
                    "pending_phase": "pending_upload",
                    "pending_phase_label": "Pending Upload",
                    "source": "suggested",
                    "uploaded_session_id": None,
                    "uploaded_by_id": None,
                    "uploaded_by_name": None,
                    "uploaded_at": None,
                    "checked_at": None,
                    "checked_by_name": None,
                    "auto_checked_by_policy": False,
                    "policy_issued_by_name": None,
                    "display_actor": assigned_name,
                    "remark": None,
                    "remark_updated_by_name": None,
                    "remark_updated_at": None,
                })

        out[t.id] = {
            "scenario": scenario,
            "scenario_label": SCENARIO_LABELS[scenario],
            "vehicle_bucket": bucket,
            "bucket_label": BUCKET_LABELS[bucket],
            "window_id": matched_window.id if matched_window else None,
            "window_name": matched_window.name if matched_window else None,
            "applied_rule_label": applied_rule_label,
            "tasks": tasks,
            "suggested_tasks": suggested_tasks,
            "suggested_rule_label": suggested_rule_label,
            "pending_count": pending_cnt,
            "uploaded_count": uploaded_cnt,
            "checked_count": checked_cnt,
            "policy_issued_count": policy_cnt,
            "total_required": required_cnt,
        }

    return out


def materialize_template_tasks_for_tenure(
    db: Session,
    tenure: InsuranceTenure,
) -> list[TenureQuoteTask]:
    """Freeze missing active template tasks as TenureQuoteTask rows for a tenure."""
    existing = list(
        db.scalars(select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id)).all()
    )
    existing_by_cid = {r.company_id: r for r in existing}

    sessions = list(
        db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
            )
        ).all()
    )
    resolved = resolve_quote_tasks_for_tenures_batch(db, [tenure], {tenure.id: sessions}).get(tenure.id) or {}
    created: list[TenureQuoteTask] = list(existing)
    added_any = False
    for item in resolved.get("tasks") or []:
        if item.get("source") != "template":
            continue
        cid = item["company_id"]
        if cid in existing_by_cid:
            continue
        st = item.get("status")
        db_status = st if st in ("pending", "uploaded", "checked", "policy_issued", "skipped") else "pending"
        row = TenureQuoteTask(
            id=new_id(),
            tenure_id=tenure.id,
            company_id=cid,
            assigned_user_id=item.get("assigned_user_id"),
            assignment_overridden=bool(item.get("assignment_overridden", False)),
            status=db_status,
            source="template",
            uploaded_session_id=item.get("uploaded_session_id"),
            uploaded_by_id=item.get("uploaded_by_id"),
            uploaded_at=datetime.fromisoformat(item["uploaded_at"]) if item.get("uploaded_at") else None,
            checked_at=datetime.fromisoformat(item["checked_at"]) if item.get("checked_at") else None,
        )
        db.add(row)
        existing_by_cid[cid] = row
        created.append(row)
        added_any = True
    if added_any:
        db.flush()
    return created


def mark_tenure_quote_task_checked(
    db: Session,
    tenure: InsuranceTenure,
    session: SessionModel,
    *,
    user: User,
    now: datetime | None = None,
) -> None:
    """Mark the specific insurer quote task for this quotation session as Checked."""
    if getattr(session, "document_type", "quotation") == "covernote":
        return
    _, companies_by_id, companies_by_norm = _build_company_lookup(db)
    cid = _match_session_company_id(session, companies_by_id, companies_by_norm)
    if not cid:
        return
    materialize_template_tasks_for_tenure(db, tenure)
    ts = _utcnow(now)
    row = db.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == cid,
        )
    )
    if row is None:
        default_assign = db.scalar(
            select(InsurerStaffAssignment.assigned_user_id).where(
                InsurerStaffAssignment.insurance_company_id == cid
            )
        )
        row = TenureQuoteTask(
            id=new_id(),
            tenure_id=tenure.id,
            company_id=cid,
            assigned_user_id=default_assign,
            assignment_overridden=False,
            status="checked",
            source="custom",
            uploaded_session_id=session.id,
            uploaded_by_id=getattr(session, "owner_id", None),
            uploaded_at=session.created_at or ts,
            checked_at=ts,
            checked_by_id=user.id,
        )
        db.add(row)
    else:
        if row.status != "policy_issued":
            row.status = "checked"
        if not row.uploaded_session_id:
            row.uploaded_session_id = session.id
        if not row.uploaded_by_id:
            row.uploaded_by_id = getattr(session, "owner_id", None)
        if not row.uploaded_at:
            row.uploaded_at = session.created_at or ts
        row.checked_at = ts
        row.checked_by_id = user.id
    db.flush()


def _resolve_template_and_suggested_cids(
    db: Session,
    tenure: InsuranceTenure,
) -> set[str]:
    """Return company IDs that appear in active template windows OR empty-tenure suggested slots."""
    companies, _, _ = _build_company_lookup(db)
    active_windows = list(
        db.scalars(
            select(QuoteTemplateWindow)
            .where(QuoteTemplateWindow.is_active.is_(True))
            .order_by(QuoteTemplateWindow.policy_start_from.asc(), QuoteTemplateWindow.created_at.asc())
        ).all()
    )
    tpl_by_win_slot = {
        (r.window_id, r.scenario, r.vehicle_bucket): r
        for r in db.scalars(select(QuoteTaskTemplate)).all()
    }
    special_rules = list(
        db.scalars(
            select(QuoteSpecialAccountRule).where(QuoteSpecialAccountRule.is_active.is_(True))
        ).all()
    )
    sibling_dates_by_tv = _load_sibling_dates_by_vehicle(db, [tenure])
    has_earlier = _has_earlier_tenure_for_vehicle(tenure, sibling_dates_by_tv)
    scenario = classify_tenure_scenario(tenure, has_earlier_tenure_for_vehicle=has_earlier)
    bucket = classify_vehicle_bucket(getattr(tenure, "tracked_vehicle", None), tenure)
    is_closed = bool(tenure.stage in ("Close - Win", "Close - Lose") or tenure.status in ("hit", "miss"))
    _, template_cids, _ = _resolve_template_cids_for_tenure(
        tenure,
        is_closed=is_closed,
        scenario=scenario,
        bucket=bucket,
        active_windows=active_windows,
        tpl_by_win_slot=tpl_by_win_slot,
        special_rules=special_rules,
    )
    out = {str(x).strip() for x in template_cids if str(x or "").strip()}
    tv_obj = getattr(tenure, "tracked_vehicle", None)
    t_cust_id = getattr(tenure, "customer_id", None) or (getattr(tv_obj, "customer_id", None) if tv_obj else None)
    sug_special = _select_matching_special_rule(
        special_rules,
        window_id=None,
        scenario=scenario,
        bucket=bucket,
        customer_id=t_cust_id,
        customer_name=getattr(tenure, "customer_name", None) or "",
    )
    suggested_cids: list[str] = []
    if sug_special is not None and sug_special.company_ids:
        suggested_cids = list(sug_special.company_ids or [])
    elif active_windows:
        win_tpl = tpl_by_win_slot.get((active_windows[-1].id, scenario, bucket))
        if win_tpl and win_tpl.company_ids:
            suggested_cids = list(win_tpl.company_ids or [])
    else:
        legacy_tpl = tpl_by_win_slot.get((None, scenario, bucket))
        if legacy_tpl and legacy_tpl.company_ids:
            suggested_cids = list(legacy_tpl.company_ids or [])
    if not suggested_cids:
        slug_priority = ("takaful-malaysia", "liberty", "etiqa")
        by_slug = {(getattr(c, "slug", "") or "").strip().lower(): c.id for c in companies}
        for sl in slug_priority:
            if sl in by_slug:
                suggested_cids.append(by_slug[sl])
    for raw_cid in suggested_cids:
        clean = str(raw_cid or "").strip()
        if clean:
            out.add(clean)
    return out


def reconcile_tenure_after_quote_change(
    db: Session,
    tenure: InsuranceTenure,
    *,
    company_ids: set[str] | list[str] | None = None,
    mark_skipped_company_ids: set[str] | list[str] | None = None,
    removed_session_ids: set[str] | list[str] | None = None,
) -> None:
    """Reconcile Comparison entries, rankings, To Quote tasks, stage, checked/winner refs, and NCD."""
    from app.services.marketing_comparison.ncd_evaluator import (
        rank_comparison_entries,
        sync_tenure_ncd_from_documents,
    )

    removed_sids = {str(x) for x in (removed_session_ids or []) if x}
    skip_cids = {str(x) for x in (mark_skipped_company_ids or []) if x}
    affected_cids = {str(x) for x in (company_ids or []) if x} | skip_cids
    _, companies_by_id, companies_by_norm = _build_company_lookup(db)

    # 1. Load all sessions linked to this tenure to identify dead/trashed sessions
    all_tenure_sessions = list(
        db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(SessionModel.tenure_id == tenure.id)
        ).all()
    )
    sess_by_id = {s.id: s for s in all_tenure_sessions}

    # 2. Remove stale Comparison entries pointing to removed/trashed/inactive sessions
    comp_entries = list(
        db.scalars(
            select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id)
        ).all()
    )
    surviving_entries: list[TenureComparisonEntry] = []
    for ce in comp_entries:
        ce_sid = getattr(ce, "session_id", None)
        if ce_sid:
            linked = sess_by_id.get(ce_sid) or db.get(SessionModel, ce_sid)
            if (
                ce_sid in removed_sids
                or linked is None
                or getattr(linked, "status", None) == "trash"
                or getattr(linked, "is_tenure_active", True) is False
                or getattr(linked, "tenure_id", None) != tenure.id
            ):
                ce_cid = ce.company_id if (ce.company_id and ce.company_id in companies_by_id) else _match_company_id_by_name(ce.company_name, companies_by_id, companies_by_norm)
                if ce_cid:
                    affected_cids.add(ce_cid)
                db.delete(ce)
                continue
        surviving_entries.append(ce)

    db.flush()

    # 3. Re-rank remaining comparison entries
    if surviving_entries:
        bucket = classify_vehicle_bucket(getattr(tenure, "tracked_vehicle", None), tenure)
        rank_comparison_entries(
            surviving_entries,
            explicit_winning_company_id=tenure.winning_company_id,
            explicit_winning_ref=tenure.winning_quotation_ref,
            auto_recommend_rank1=True,
            is_towing_excluded=(bucket in ("private_motor", "commercial")),
        )

    # 4. Identify surviving active non-trash, non-covernote quotation sessions
    surviving_quote_sessions = [
        s
        for s in all_tenure_sessions
        if s.id not in removed_sids
        and getattr(s, "status", None) != "trash"
        and getattr(s, "is_tenure_active", True) is not False
        and (getattr(s, "document_type", None) or "quotation").lower() != "covernote"
        and s.id != tenure.covernote_session_id
    ]
    surviving_by_comp: dict[str, list[SessionModel]] = defaultdict(list)
    for s in surviving_quote_sessions:
        cid = _match_session_company_id(s, companies_by_id, companies_by_norm)
        if cid:
            surviving_by_comp[cid].append(s)

    manual_entries_by_comp: dict[str, list[TenureComparisonEntry]] = defaultdict(list)
    for ce in surviving_entries:
        if getattr(ce, "session_id", None):
            continue
        ce_cid = ce.company_id if (ce.company_id and ce.company_id in companies_by_id) else _match_company_id_by_name(ce.company_name, companies_by_id, companies_by_norm)
        if ce_cid:
            manual_entries_by_comp[ce_cid].append(ce)

    # 5. Reconcile TenureQuoteTask rows for affected companies and orphaned session pointers
    existing_tasks = list(
        db.scalars(select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id)).all()
    )
    tasks_by_cid = {r.company_id: r for r in existing_tasks}
    policy_updated = is_tenure_policy_updated(tenure)
    for r in existing_tasks:
        if r.uploaded_session_id and r.uploaded_session_id in removed_sids:
            affected_cids.add(r.company_id)
        elif r.uploaded_session_id:
            linked_s = sess_by_id.get(r.uploaded_session_id) or db.get(SessionModel, r.uploaded_session_id)
            if (
                linked_s is None
                or getattr(linked_s, "status", None) == "trash"
                or getattr(linked_s, "is_tenure_active", True) is False
                or getattr(linked_s, "tenure_id", None) != tenure.id
            ):
                affected_cids.add(r.company_id)
        if r.status == "policy_issued" and not policy_updated:
            affected_cids.add(r.company_id)

    template_or_suggested_cids = _resolve_template_and_suggested_cids(db, tenure) if skip_cids else set()

    for cid in affected_cids:
        row = tasks_by_cid.get(cid)
        if row is not None and row.status == "policy_issued" and policy_updated:
            continue
        surviving_sess_list = surviving_by_comp.get(cid, [])
        surviving_manual_list = manual_entries_by_comp.get(cid, [])
        if surviving_sess_list:
            latest_s = max(
                surviving_sess_list,
                key=lambda s: _as_utc(s.created_at) or _utcnow(),
            )
            if row is not None:
                row.uploaded_session_id = latest_s.id
                row.uploaded_by_id = getattr(latest_s, "owner_id", None)
                row.uploaded_at = latest_s.created_at or _utcnow()
                s_chk_at = getattr(latest_s, "checked_at", None)
                if s_chk_at is not None:
                    row.status = "checked"
                    row.checked_at = s_chk_at
                    row.checked_by_id = getattr(latest_s, "checked_by_id", None)
                else:
                    row.status = "uploaded"
                    row.checked_at = None
                    row.checked_by_id = None
        elif surviving_manual_list:
            if row is not None:
                row.uploaded_session_id = None
                row.checked_at = None
                row.checked_by_id = None
                if row.status in ("pending", "skipped", "policy_issued"):
                    row.status = "uploaded"
        else:
            # No surviving active quote for this insurer
            if cid in skip_cids:
                if row is not None:
                    row.uploaded_session_id = None
                    row.uploaded_by_id = None
                    row.uploaded_at = None
                    row.checked_at = None
                    row.checked_by_id = None
                    if row.source == "template" or cid in template_or_suggested_cids:
                        row.status = "skipped"
                    else:
                        db.delete(row)
                elif cid in template_or_suggested_cids:
                    db.add(
                        TenureQuoteTask(
                            id=new_id(),
                            tenure_id=tenure.id,
                            company_id=cid,
                            assigned_user_id=None,
                            assignment_overridden=False,
                            status="skipped",
                            source="template",
                        )
                    )
            else:
                if row is not None:
                    row.uploaded_session_id = None
                    row.uploaded_by_id = None
                    row.uploaded_at = None
                    row.checked_at = None
                    row.checked_by_id = None
                    if row.source == "template":
                        row.status = "pending"
                    else:
                        db.delete(row)

    # 6. Reconcile InsuranceTenure summary refs (checked_session_id, winner, stage, NCD)
    surviving_by_id = {s.id: s for s in surviving_quote_sessions}
    surviving_checked = [s for s in surviving_quote_sessions if getattr(s, "checked_at", None) is not None]
    if tenure.checked_session_id and (
        tenure.checked_session_id in removed_sids or tenure.checked_session_id not in surviving_by_id
    ):
        if surviving_checked:
            latest_chk = max(surviving_checked, key=lambda s: _as_utc(s.checked_at) or _utcnow())
            tenure.checked_session_id = latest_chk.id
            tenure.checked_at = latest_chk.checked_at
            tenure.checked_by_id = latest_chk.checked_by_id
        else:
            tenure.checked_session_id = None
            tenure.checked_at = None
            tenure.checked_by_id = None

    if (
        tenure.winning_company_id
        and tenure.winning_company_id in affected_cids
        and not surviving_by_comp.get(tenure.winning_company_id)
        and not manual_entries_by_comp.get(tenure.winning_company_id)
        and tenure.status != "hit"
        and not tenure.covernote_session_id
    ):
        tenure.winning_company_id = None
        tenure.winning_company_name = None
        tenure.won_premium = None

    surviving_quote_count = len(surviving_quote_sessions) + sum(len(v) for v in manual_entries_by_comp.values())
    if surviving_quote_count == 0 and tenure.stage in ("Quotations", "Checked"):
        tenure.stage = "Prospecting"
        tenure.stage_updated_at = _utcnow()
    elif len(surviving_checked) == 0 and tenure.stage == "Checked":
        tenure.stage = "Quotations"
        tenure.stage_updated_at = _utcnow()

    if getattr(tenure, "ncd_source", None) == "quotation":
        sync_tenure_ncd_from_documents(db, tenure, sessions=surviving_quote_sessions)

    db.flush()


def upsert_tenure_quote_task(
    db: Session,
    tenure: InsuranceTenure,
    company_id: str,
    *,
    assigned_user_id: str | None = ...,
    status: str | None = None,
    source: str = "custom",
    user: Any = None,
) -> dict[str, Any]:
    """Add, reassign, un-skip, or update status of a per-ledger quote task."""
    from app.services.activity_change_log_service import record_serious_changes

    comp = db.get(InsuranceCompany, company_id)
    if not comp:
        raise AppError("Insurance company not found.", 404)
    if assigned_user_id is not ... and assigned_user_id is not None:
        u = db.get(User, assigned_user_id)
        if not u:
            raise AppError("Staff user not found.", 404)
    if status is not None and status not in ("pending", "uploaded", "checked", "policy_issued", "skipped"):
        raise AppError("Invalid quote task status.", 422)

    materialize_template_tasks_for_tenure(db, tenure)

    row = db.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == company_id,
        )
    )
    has_explicit_assign = assigned_user_id is not ...
    prev_status = row.status if row is not None else "pending"
    if row is None:
        resolved_map = resolve_quote_tasks_for_tenures_batch(db, [tenure])
        existing_resolved = next(
            (
                item
                for item in (resolved_map.get(tenure.id, {}).get("tasks") or [])
                if item.get("company_id") == company_id
            ),
            None,
        )
        resolved_st = existing_resolved.get("status") if existing_resolved else None
        resolved_src = existing_resolved.get("source") if existing_resolved else None
        effective_status = (
            status
            if status is not None
            else (
                resolved_st
                if resolved_st in ("pending", "uploaded", "checked", "policy_issued", "skipped")
                else "pending"
            )
        )
        if effective_status == "skipped" and resolved_src not in ("template", "custom", "seeded"):
            effective_source = "template"
        else:
            effective_source = (
                resolved_src
                if resolved_src in ("template", "custom", "seeded")
                else ("custom" if source not in ("template", "custom", "seeded") else source)
            )
        default_assign = db.scalar(
            select(InsurerStaffAssignment.assigned_user_id).where(
                InsurerStaffAssignment.insurance_company_id == company_id
            )
        )
        parsed_up_at = None
        if existing_resolved and existing_resolved.get("uploaded_at"):
            try:
                parsed_up_at = datetime.fromisoformat(str(existing_resolved["uploaded_at"]))
            except Exception:
                parsed_up_at = None
        parsed_chk_at = None
        if existing_resolved and existing_resolved.get("checked_at"):
            try:
                parsed_chk_at = datetime.fromisoformat(str(existing_resolved["checked_at"]))
            except Exception:
                parsed_chk_at = None
        row = TenureQuoteTask(
            id=new_id(),
            tenure_id=tenure.id,
            company_id=company_id,
            assigned_user_id=assigned_user_id if has_explicit_assign else default_assign,
            assignment_overridden=has_explicit_assign,
            status=effective_status,
            source=effective_source,
            uploaded_session_id=existing_resolved.get("uploaded_session_id") if existing_resolved else None,
            uploaded_by_id=existing_resolved.get("uploaded_by_id") if existing_resolved else None,
            uploaded_at=parsed_up_at,
            checked_at=parsed_chk_at,
        )
        db.add(row)
    else:
        if has_explicit_assign:
            row.assigned_user_id = assigned_user_id
            row.assignment_overridden = True
        if status is not None:
            row.status = status

    if status == "skipped" and prev_status != "skipped":
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=getattr(user, "id", None),
            target_type="tenure",
            company_name=comp.name,
            changes=[("quote_slot_skipped", "Pending Upload", "Skipped")],
        )
    elif status == "pending" and prev_status == "skipped":
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=getattr(user, "id", None),
            target_type="tenure",
            company_name=comp.name,
            changes=[("quote_slot_restored", "Skipped", "Restored to Pending Upload")],
        )

    db.commit()
    sessions = list(
        db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
            )
        ).all()
    )
    return resolve_quote_tasks_for_tenures_batch(db, [tenure], {tenure.id: sessions}).get(tenure.id, {})


def remove_insurer_quote_for_tenure(
    db: Session,
    tenure: InsuranceTenure,
    company_id: str,
    *,
    user: Any = None,
    settings: Any = None,
    source_screen: str = "ledger_to_quote",
    commit: bool = True,
) -> dict[str, Any]:
    """Skip a placeholder slot or remove an uploaded insurer quote across all synced tables."""
    from app.models.tables import Job
    from app.services.activity_change_log_service import record_serious_changes
    from app.services.job_service import cancel_job
    from app.services.review_service import move_to_trash

    _ = source_screen
    comp = db.get(InsuranceCompany, company_id)
    comp_name = comp.name if comp else None
    _, companies_by_id, companies_by_norm = _build_company_lookup(db)

    # Guard against deleting an insurer with an active/issued Cover Note
    policy_updated = is_tenure_policy_updated(tenure)
    existing_row = db.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == company_id,
        )
    )
    if policy_updated:
        cn_sess = db.get(SessionModel, tenure.covernote_session_id) if tenure.covernote_session_id else None
        cn_cid = _match_session_company_id(cn_sess, companies_by_id, companies_by_norm) if cn_sess else None
        if (existing_row is not None and existing_row.status == "policy_issued") or (cn_cid == company_id):
            raise AppError(
                "Cannot remove an insurer with an issued Cover Note from To Quote. Unlink the Cover Note first.",
                409,
            )

    materialize_template_tasks_for_tenure(db, tenure)

    # Find active non-trash, non-covernote quotation sessions for this insurer on this tenure
    tenure_sessions = list(
        db.scalars(
            select(SessionModel)
            .options(selectinload(SessionModel.draft))
            .where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
            )
        ).all()
    )
    matched_sessions = [
        s
        for s in tenure_sessions
        if (getattr(s, "document_type", None) or "quotation").lower() != "covernote"
        and s.id != tenure.covernote_session_id
        and _match_session_company_id(s, companies_by_id, companies_by_norm) == company_id
    ]
    comp_entries = list(
        db.scalars(
            select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id)
        ).all()
    )
    matched_entries = [
        ce
        for ce in comp_entries
        if (
            (ce.company_id and ce.company_id == company_id)
            or _match_company_id_by_name(ce.company_name, companies_by_id, companies_by_norm) == company_id
        )
    ]

    had_uploaded_quote = bool(matched_sessions or matched_entries)
    removed_sids: set[str] = set()
    for s in matched_sessions:
        removed_sids.add(s.id)
        active_jobs = db.scalars(
            select(Job).where(Job.session_id == s.id, Job.state.in_(["queued", "processing"]))
        ).all()
        for j in active_jobs:
            try:
                cancel_job(db, j)
            except Exception:
                pass
        if s.uploaded_file_id:
            move_to_trash(
                db,
                settings,
                user,
                s.uploaded_file_id,
                commit=False,
                ignore_if_deleted=True,
            )
        s.status = "trash"
        s.is_tenure_active = False

    for ce in matched_entries:
        if getattr(ce, "session_id", None):
            removed_sids.add(ce.session_id)
        db.delete(ce)

    reconcile_tenure_after_quote_change(
        db,
        tenure,
        company_ids={company_id},
        mark_skipped_company_ids={company_id},
        removed_session_ids=removed_sids,
    )

    if had_uploaded_quote:
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=getattr(user, "id", None),
            target_type="tenure",
            company_name=comp_name,
            changes=[
                (
                    "quote_insurer_removed",
                    "Pending Check / Active Quote",
                    "Removed (Quote moved to Trash & cleared from Comparison / To Quote)",
                )
            ],
        )
    else:
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=getattr(user, "id", None),
            target_type="tenure",
            company_name=comp_name,
            changes=[("quote_slot_skipped", "Pending Upload", "Skipped")],
        )

    if commit:
        db.commit()
    else:
        db.flush()

    sessions = list(
        db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
            )
        ).all()
    )
    return resolve_quote_tasks_for_tenures_batch(db, [tenure], {tenure.id: sessions}).get(tenure.id, {})


def delete_tenure_quote_task(
    db: Session,
    tenure: InsuranceTenure,
    company_id: str,
    *,
    user: Any = None,
    settings: Any = None,
    source_screen: str = "ledger_to_quote",
    commit: bool = True,
) -> dict[str, Any]:
    """Skip a template/suggested slot or remove an insurer quote across all synced screens."""
    return remove_insurer_quote_for_tenure(
        db,
        tenure,
        company_id,
        user=user,
        settings=settings,
        source_screen=source_screen,
        commit=commit,
    )


def mark_tenure_quote_task_uploaded(
    db: Session,
    tenure: InsuranceTenure,
    session: SessionModel,
) -> None:
    """Freeze template tasks on upload, auto-add unlisted insurers, and assign open task ownership to uploader."""
    if getattr(session, "document_type", "quotation") == "covernote":
        return
    if is_tenure_policy_updated(tenure):
        return
    _, companies_by_id, companies_by_norm = _build_company_lookup(db)
    cid = _match_session_company_id(session, companies_by_id, companies_by_norm)
    if not cid:
        return
    prior_row = db.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == cid,
        )
    )
    is_new_upload = (prior_row is None) or (prior_row.uploaded_session_id != session.id)
    materialize_template_tasks_for_tenure(db, tenure)

    uploader_id = getattr(session, "owner_id", None)
    default_uid = db.scalar(
        select(InsurerStaffAssignment.assigned_user_id).where(
            InsurerStaffAssignment.insurance_company_id == cid
        )
    )
    row = db.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == cid,
        )
    )
    if row is None:
        target_uid = uploader_id or default_uid
        claimed_by_other = bool(uploader_id and uploader_id != default_uid)
        db.add(
            TenureQuoteTask(
                id=new_id(),
                tenure_id=tenure.id,
                company_id=cid,
                assigned_user_id=target_uid,
                assignment_overridden=claimed_by_other,
                status="uploaded",
                source="custom",
                uploaded_session_id=session.id,
                uploaded_by_id=uploader_id,
                uploaded_at=session.created_at or _utcnow(),
            )
        )
        db.flush()
        return

    if row.status == "policy_issued":
        return

    if is_new_upload:
        if row.uploaded_session_id is not None and row.status == "checked":
            row.status = "uploaded"
            row.checked_at = None
            row.checked_by_id = None
        elif row.status in ("pending", "skipped"):
            row.status = "uploaded"
        row.uploaded_session_id = session.id
        row.uploaded_by_id = uploader_id
        row.uploaded_at = session.created_at or _utcnow()
        if uploader_id:
            row.assigned_user_id = uploader_id
            row.assignment_overridden = uploader_id != default_uid
    db.flush()


def mark_tenure_quote_task_manual_entry(
    db: Session,
    tenure: InsuranceTenure,
    *,
    company_id: str | None,
    company_name: str | None,
    actor_id: str | None,
) -> None:
    """Assign an open insurer quote task to the staff member creating a new manual/fast quote entry."""
    if is_tenure_policy_updated(tenure) or not actor_id:
        return
    _, companies_by_id, companies_by_norm = _build_company_lookup(db)
    cid = (
        company_id
        if (company_id and company_id in companies_by_id)
        else _match_company_id_by_name(company_name, companies_by_id, companies_by_norm)
    )
    if not cid:
        return
    materialize_template_tasks_for_tenure(db, tenure)
    default_uid = db.scalar(
        select(InsurerStaffAssignment.assigned_user_id).where(
            InsurerStaffAssignment.insurance_company_id == cid
        )
    )
    row = db.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == cid,
        )
    )
    now = _utcnow()
    if row is None:
        db.add(
            TenureQuoteTask(
                id=new_id(),
                tenure_id=tenure.id,
                company_id=cid,
                assigned_user_id=actor_id,
                assignment_overridden=(actor_id != default_uid),
                status="uploaded",
                source="custom",
                uploaded_by_id=actor_id,
                uploaded_at=now,
            )
        )
    elif row.status in ("pending", "skipped") and row.uploaded_session_id is None:
        row.status = "uploaded"
        row.uploaded_by_id = actor_id
        row.uploaded_at = now
        row.assigned_user_id = actor_id
        row.assignment_overridden = actor_id != default_uid
    db.flush()


def seed_historical_quote_tasks_from_comparison(db: Session) -> dict[str, int]:
    """Idempotently persist source='seeded' markers from existing Comparison entries, sessions, and covernotes."""
    tenures = list(
        db.scalars(
            select(InsuranceTenure).where(
                InsuranceTenure.deleted_at.is_(None),
                InsuranceTenure.is_discarded.is_(False),
            )
        ).all()
    )
    if not tenures:
        return {"tenures_scanned": 0, "tasks_seeded": 0}

    tenure_ids = [t.id for t in tenures]
    companies, companies_by_id, companies_by_norm = _build_company_lookup(db)
    _ = companies

    existing_pairs = set(
        db.execute(select(TenureQuoteTask.tenure_id, TenureQuoteTask.company_id)).all()
    )

    sessions_by_tenure: dict[str, list[SessionModel]] = defaultdict(list)
    sess_by_id: dict[str, SessionModel] = {}
    for s in db.scalars(
        select(SessionModel)
        .options(selectinload(SessionModel.draft))
        .where(SessionModel.tenure_id.in_(tenure_ids), SessionModel.status != "trash")
    ).all():
        sess_by_id[s.id] = s
        if s.tenure_id:
            sessions_by_tenure[s.tenure_id].append(s)

    covernote_ids = {t.covernote_session_id for t in tenures if t.covernote_session_id and t.covernote_session_id not in sess_by_id}
    if covernote_ids:
        for s in db.scalars(select(SessionModel).options(selectinload(SessionModel.draft)).where(SessionModel.id.in_(list(covernote_ids)))).all():
            sess_by_id[s.id] = s

    comp_entries_by_tenure: dict[str, list[TenureComparisonEntry]] = defaultdict(list)
    for ce in db.scalars(select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id.in_(tenure_ids))).all():
        comp_entries_by_tenure[ce.tenure_id].append(ce)

    seeded_count = 0
    for t in tenures:
        cn_sess = sess_by_id.get(t.covernote_session_id) if t.covernote_session_id else None
        quoted_by_comp, policy_comp_id, _, policy_sid, policy_at = _resolve_quoted_and_policy_for_tenure(
            t,
            t_sessions=sessions_by_tenure.get(t.id, []),
            comp_entries=comp_entries_by_tenure.get(t.id, []),
            covernote_sess=cn_sess,
            companies_by_id=companies_by_id,
            companies_by_norm=companies_by_norm,
            staff_map={},
            extra_sessions_by_id=sess_by_id,
        )
        policy_updated = is_tenure_policy_updated(
            t,
            has_covernote_session=(cn_sess is not None or policy_comp_id is not None),
        )
        all_cids: list[str] = []
        if policy_comp_id:
            all_cids.append(policy_comp_id)
        for cid in quoted_by_comp:
            if cid not in all_cids:
                all_cids.append(cid)

        for cid in all_cids:
            if (t.id, cid) in existing_pairs:
                continue
            qinfo = quoted_by_comp.get(cid)
            if cid == policy_comp_id:
                st = "policy_issued"
                up_sid = policy_sid or (qinfo or {}).get("session_id")
                up_uid = getattr(cn_sess, "owner_id", None) if cn_sess else (qinfo or {}).get("uploaded_by_id")
                up_at = policy_at or (qinfo or {}).get("uploaded_at")
                chk_at = policy_at or (qinfo or {}).get("checked_at") or getattr(t, "checked_at", None)
                chk_uid = (qinfo or {}).get("checked_by_id") or getattr(t, "checked_by_id", None)
            else:
                q_sid = (qinfo or {}).get("session_id")
                quote_explicit_chk = bool(
                    (qinfo or {}).get("checked_at")
                    or (t.checked_session_id and q_sid == t.checked_session_id)
                )
                st = "checked" if (policy_updated or quote_explicit_chk) else "uploaded"
                up_sid = q_sid
                up_uid = (qinfo or {}).get("uploaded_by_id")
                up_at = (qinfo or {}).get("uploaded_at")
                chk_at = (qinfo or {}).get("checked_at") or (policy_at or getattr(t, "checked_at", None) if st == "checked" else None)
                chk_uid = (qinfo or {}).get("checked_by_id") or (getattr(t, "checked_by_id", None) if st == "checked" else None)

            db.add(
                TenureQuoteTask(
                    id=new_id(),
                    tenure_id=t.id,
                    company_id=cid,
                    assigned_user_id=None,
                    assignment_overridden=False,
                    status=st,
                    source="seeded",
                    uploaded_session_id=up_sid,
                    uploaded_by_id=up_uid,
                    uploaded_at=up_at,
                    checked_at=chk_at,
                    checked_by_id=chk_uid,
                )
            )
            existing_pairs.add((t.id, cid))
            seeded_count += 1

    db.commit()
    return {"tenures_scanned": len(tenures), "tasks_seeded": seeded_count}


def save_insurer_remark(
    db: Session,
    tenure: InsuranceTenure,
    *,
    company_id: str | None = None,
    entry_id: str | None = None,
    remark: str | None = None,
    user: Any = None,
) -> dict[str, Any]:
    """Save or clear a top-of-column insurer remark across pending quote tasks and comparison entries."""
    from app.services.activity_change_log_service import record_serious_changes

    raw_cid = (company_id or "").strip() or None
    raw_eid = (entry_id or "").strip() or None
    if not raw_cid and not raw_eid:
        raise AppError("Either company_id or entry_id is required.", 422)

    cleaned = (remark or "").strip()
    if len(cleaned) > 500:
        raise AppError("Remark must be 500 characters or fewer.", 422)
    new_val: str | None = cleaned or None

    target_entry: TenureComparisonEntry | None = None
    if raw_eid:
        target_entry = db.get(TenureComparisonEntry, raw_eid)
        if not target_entry or target_entry.tenure_id != tenure.id:
            raise AppError("Comparison entry not found.", 404)
        if not raw_cid and target_entry.company_id:
            raw_cid = target_entry.company_id

    now = datetime.now(timezone.utc)
    actor_id = getattr(user, "id", None)
    actor_name = display_staff_name(user) if (user is not None and new_val) else None
    new_actor_id = actor_id if new_val else None
    new_at = now if new_val else None

    comp: InsuranceCompany | None = None
    prev_remark: str | None = None
    comp_name: str | None = None

    if raw_cid:
        comp = db.get(InsuranceCompany, raw_cid)
        if not comp:
            raise AppError("Insurance company not found.", 404)
        comp_name = comp.name

        row = db.scalar(
            select(TenureQuoteTask).where(
                TenureQuoteTask.tenure_id == tenure.id,
                TenureQuoteTask.company_id == raw_cid,
            )
        )
        if row is not None:
            prev_remark = (getattr(row, "remark", None) or "").strip() or None
            row.remark = new_val
            row.remark_updated_by_id = new_actor_id
            row.remark_updated_at = new_at
        else:
            resolved_map = resolve_quote_tasks_for_tenures_batch(db, [tenure])
            existing_resolved = next(
                (
                    item
                    for item in (resolved_map.get(tenure.id, {}).get("tasks") or [])
                    if item.get("company_id") == raw_cid
                ),
                None,
            )
            resolved_st = existing_resolved.get("status") if existing_resolved else None
            resolved_src = existing_resolved.get("source") if existing_resolved else None
            effective_status = (
                resolved_st
                if resolved_st in ("pending", "uploaded", "checked", "policy_issued", "skipped")
                else "pending"
            )
            effective_source = (
                resolved_src
                if resolved_src in ("template", "custom", "seeded")
                else "custom"
            )
            default_assign = db.scalar(
                select(InsurerStaffAssignment.assigned_user_id).where(
                    InsurerStaffAssignment.insurance_company_id == raw_cid
                )
            )
            parsed_up_at = None
            if existing_resolved and existing_resolved.get("uploaded_at"):
                try:
                    parsed_up_at = datetime.fromisoformat(str(existing_resolved["uploaded_at"]))
                except Exception:
                    parsed_up_at = None
            parsed_chk_at = None
            if existing_resolved and existing_resolved.get("checked_at"):
                try:
                    parsed_chk_at = datetime.fromisoformat(str(existing_resolved["checked_at"]))
                except Exception:
                    parsed_chk_at = None
            row = TenureQuoteTask(
                id=new_id(),
                tenure_id=tenure.id,
                company_id=raw_cid,
                assigned_user_id=(
                    existing_resolved.get("assigned_user_id")
                    if existing_resolved
                    else default_assign
                ),
                assignment_overridden=bool(existing_resolved.get("assignment_overridden", False))
                if existing_resolved
                else False,
                status=effective_status,
                source=effective_source,
                uploaded_session_id=existing_resolved.get("uploaded_session_id") if existing_resolved else None,
                uploaded_by_id=existing_resolved.get("uploaded_by_id") if existing_resolved else None,
                uploaded_at=parsed_up_at,
                checked_at=parsed_chk_at,
                remark=new_val,
                remark_updated_by_id=new_actor_id,
                remark_updated_at=new_at,
            )
            db.add(row)

        matching_entries = list(
            db.scalars(
                select(TenureComparisonEntry).where(
                    TenureComparisonEntry.tenure_id == tenure.id,
                    TenureComparisonEntry.company_id == raw_cid,
                )
            ).all()
        )
        for ce in matching_entries:
            if prev_remark is None:
                prev_remark = (getattr(ce, "insurer_remark", None) or "").strip() or None
            ce.insurer_remark = new_val
            ce.insurer_remark_updated_by_id = new_actor_id
            ce.insurer_remark_updated_at = new_at
    elif target_entry is not None:
        comp_name = target_entry.company_name
        prev_remark = (getattr(target_entry, "insurer_remark", None) or "").strip() or None
        target_entry.insurer_remark = new_val
        target_entry.insurer_remark_updated_by_id = new_actor_id
        target_entry.insurer_remark_updated_at = new_at

    if prev_remark != new_val:
        record_serious_changes(
            db,
            tenure=tenure,
            actor_id=actor_id,
            target_type="tenure" if raw_cid else "quotation",
            company_name=comp_name,
            entry_id=target_entry.id if (not raw_cid and target_entry is not None) else None,
            session_id=target_entry.session_id if (not raw_cid and target_entry is not None) else None,
            changes=[("insurer_remark", prev_remark or "", new_val or "")],
        )

    db.commit()

    sessions = list(
        db.scalars(
            select(SessionModel)
            .options(
                selectinload(SessionModel.draft),
                selectinload(SessionModel.owner),
                selectinload(SessionModel.checked_by),
            )
            .where(
                SessionModel.tenure_id == tenure.id,
                SessionModel.status != "trash",
            )
        ).all()
    )
    quote_tasks = resolve_quote_tasks_for_tenures_batch(db, [tenure], {tenure.id: sessions}).get(tenure.id, {})
    return {
        "tenure_id": tenure.id,
        "company_id": raw_cid,
        "entry_id": raw_eid,
        "remark": new_val,
        "remark_updated_by_name": actor_name if new_val else None,
        "remark_updated_at": new_at.isoformat() if new_at else None,
        "quote_tasks": quote_tasks,
    }
