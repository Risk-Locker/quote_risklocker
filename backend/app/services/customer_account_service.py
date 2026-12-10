"""Customer Account Management Service.
Handles Master Customer & Corporate Fleet records, government ID deduplication (SSM BRN, NRIC, Passport),
and non-destructive profile enrichment with discrepancy reporting.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.models.tables import (
    CustomerAccount,
    AIVerificationFinding,
    InsuranceTenure,
    Session as SessionModel,
    TrackedVehicle,
    VehicleOwnership,
    new_id,
)
from app.services.identity_normalization_service import (
    are_distinct_companies,
    extract_dual_government_ids,
    is_corporate_entity,
    normalize_canonical_name,
    normalize_display_name,
    normalize_government_id,
    normalize_match_key,
)


def is_complementary_ssm_pair(
    cust: CustomerAccount,
    *,
    new_brn: str | None = None,
    old_brn: str | None = None,
    raw_id: str | None = None,
    customer_name: str | None = None,
) -> bool:
    """Return True when an existing CustomerAccount and incoming IDs are compatible Old<->New SSM halves for one company."""
    parsed_cust = extract_dual_government_ids(
        cust.id_number,
        new_brn=cust.new_brn,
        old_brn=cust.old_brn,
        customer_name=cust.canonical_name,
    )
    parsed_in = extract_dual_government_ids(
        raw_id,
        new_brn=new_brn,
        old_brn=old_brn,
        customer_name=customer_name or cust.canonical_name,
    )
    c_new = parsed_cust["new_brn"]
    c_old = parsed_cust["old_brn"]
    i_new = parsed_in["new_brn"]
    i_old = parsed_in["old_brn"]

    if str(cust.id_number or "").strip().upper().startswith(("PENDING-", "AUTO-", "TEMP-")):
        return True
    if not (i_new or i_old):
        return False
    # Sister-company guard: two different IDs of the same SSM format never merge
    if c_new and i_new and c_new != i_new:
        return False
    if c_old and i_old and c_old != i_old:
        return False
    if i_new and c_old and not c_new:
        return True
    if i_old and c_new and not c_old:
        return True
    return False


def find_customers_by_match_key(db: Session, raw_name: str | None) -> list[CustomerAccount]:
    """Locate CustomerAccount rows whose name matches via resilient match key (&, (M), truncated SDN)."""
    mkey = normalize_match_key(raw_name)
    canon = normalize_canonical_name(raw_name)
    disp = normalize_display_name(raw_name)
    if not mkey and not canon:
        return []

    clauses = []
    for tok in dict.fromkeys(x for x in (disp, canon, raw_name.strip().upper() if raw_name else "") if x):
        clauses.append(CustomerAccount.canonical_name == tok)
    sig_words = [
        w
        for w in mkey.split()
        if len(w) >= 3 and w not in {"SDN", "BHD", "BERHAD", "ENTERPRISE", "TRADING", "HOLDINGS", "GROUP", "SERVICES", "PLT", "LTD"}
    ]
    if sig_words:
        clauses.append(CustomerAccount.canonical_name.ilike(f"%{sig_words[0]}%"))
    elif mkey:
        clauses.append(CustomerAccount.canonical_name.ilike(f"%{mkey.split()[0]}%"))

    rows = list(db.scalars(select(CustomerAccount).where(or_(*clauses))).all())
    return [r for r in rows if normalize_match_key(r.canonical_name) == mkey]


def is_same_ssm_brn_pair(id_a: str | None, id_b: str | None) -> bool:
    """Return True if two non-placeholder BRNs represent the same Malaysian SSM entity (e.g. old BRN vs 12-digit+old BRN)."""
    raw_a = str(id_a or "").strip().upper()
    raw_b = str(id_b or "").strip().upper()
    if not raw_a or not raw_b:
        return False
    if raw_a.startswith(("PENDING-", "AUTO-", "TEMP-")) or raw_b.startswith(("PENDING-", "AUTO-", "TEMP-")):
        return False
    clean_a = re.sub(r"[^A-Z0-9]", "", raw_a)
    clean_b = re.sub(r"[^A-Z0-9]", "", raw_b)
    if not clean_a or not clean_b:
        return False
    if clean_a == clean_b:
        return True
    shorter, longer = (clean_a, clean_b) if len(clean_a) <= len(clean_b) else (clean_b, clean_a)
    return len(shorter) >= 6 and len(longer) >= 12 and longer.endswith(shorter)


def merge_customer_accounts(
    db: Session,
    *,
    keeper: CustomerAccount,
    duplicate: CustomerAccount,
) -> CustomerAccount:
    """Re-point all FKs from duplicate CustomerAccount onto keeper and delete duplicate."""
    if keeper.id == duplicate.id:
        return keeper

    for model_cls in (InsuranceTenure, TrackedVehicle, SessionModel, VehicleOwnership):
        db.execute(
            update(model_cls)
            .where(model_cls.customer_id == duplicate.id)
            .values(customer_id=keeper.id)
        )
    db.execute(
        update(AIVerificationFinding)
        .where(AIVerificationFinding.customer_id == duplicate.id)
        .values(customer_id=keeper.id)
    )
    db.execute(
        update(AIVerificationFinding)
        .where(AIVerificationFinding.candidate_customer_id == duplicate.id)
        .values(candidate_customer_id=keeper.id)
    )
    db.execute(
        update(AIVerificationFinding)
        .where(
            AIVerificationFinding.customer_id == keeper.id,
            AIVerificationFinding.candidate_customer_id == keeper.id,
        )
        .values(candidate_customer_id=None)
    )

    aliases: list[str] = []
    for cand in [keeper.canonical_name, *(keeper.name_aliases or []), duplicate.canonical_name, *(duplicate.name_aliases or [])]:
        clean = str(cand or "").strip()
        if clean and clean not in aliases:
            aliases.append(clean)
    keeper.name_aliases = aliases

    k_disp = normalize_display_name(keeper.canonical_name)
    d_disp = normalize_display_name(duplicate.canonical_name)
    if d_disp and (
        ("&" in d_disp and "&" not in (keeper.canonical_name or ""))
        or (normalize_match_key(d_disp) == normalize_match_key(k_disp) and len(d_disp) > len(k_disp))
    ):
        keeper.canonical_name = d_disp
    elif k_disp:
        keeper.canonical_name = k_disp

    if not keeper.phone and duplicate.phone:
        keeper.phone = duplicate.phone
    if not keeper.email and duplicate.email:
        keeper.email = duplicate.email
    if not keeper.address and duplicate.address:
        keeper.address = duplicate.address
    if getattr(keeper, "subagent_mode", "unassigned") == "unassigned" and getattr(duplicate, "subagent_mode", "unassigned") != "unassigned":
        keeper.subagent_mode = duplicate.subagent_mode
        keeper.subagent_id = duplicate.subagent_id

    alt = list(keeper.alternate_contacts or [])
    seen_alt = {
        (c.get("type"), c.get("value"))
        for c in alt
        if isinstance(c, dict)
    }
    for entry in (duplicate.alternate_contacts or []):
        if isinstance(entry, dict):
            key = (entry.get("type"), entry.get("value"))
            if key not in seen_alt:
                seen_alt.add(key)
                alt.append(entry)
    keeper.alternate_contacts = alt

    k_parsed = extract_dual_government_ids(
        keeper.id_number,
        new_brn=keeper.new_brn,
        old_brn=keeper.old_brn,
        customer_name=keeper.canonical_name,
    )
    d_parsed = extract_dual_government_ids(
        duplicate.id_number,
        new_brn=duplicate.new_brn,
        old_brn=duplicate.old_brn,
        customer_name=duplicate.canonical_name,
    )
    merged_new = k_parsed["new_brn"] or d_parsed["new_brn"]
    merged_old = k_parsed["old_brn"] or d_parsed["old_brn"]
    is_k_pending = str(keeper.id_number or "").strip().upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
    is_d_pending = str(duplicate.id_number or "").strip().upper().startswith(("PENDING-", "AUTO-", "TEMP-"))

    # Release unique index columns on duplicate BEFORE mutating keeper or deleting duplicate
    duplicate.new_brn = None
    duplicate.old_brn = None
    duplicate_id_backup = duplicate.id_number
    if not is_k_pending and not is_d_pending:
        duplicate.id_number = f"MERGED-{duplicate.id}"
    db.flush()

    if merged_new:
        keeper.new_brn = merged_new
        keeper.id_number = merged_new
        keeper.id_type = "brn_new"
        keeper.entity_type = "corporate"
        keeper.is_fleet = True
    if merged_old:
        keeper.old_brn = merged_old
        if not merged_new and (is_k_pending or keeper.id_type in ("unknown", "nric")):
            keeper.id_number = merged_old
            keeper.id_type = "brn_old"
    if not merged_new and not merged_old and is_k_pending and not is_d_pending:
        keeper.id_number = duplicate_id_backup
        keeper.id_type = duplicate.id_type

    if keeper.canonical_name:
        db.execute(
            update(InsuranceTenure)
            .where(InsuranceTenure.customer_id == keeper.id)
            .values(customer_name=keeper.canonical_name)
        )

    db.flush()
    db.delete(duplicate)
    db.flush()
    return keeper


def _customer_brn_rank(row: CustomerAccount) -> tuple[int, Any, str]:
    """Rank CustomerAccount rows so 12-digit New BRN rows always take precedence over Old BRN or PENDING rows."""
    id_num = str(getattr(row, "id_number", "") or "").strip()
    new_b = str(getattr(row, "new_brn", "") or "").strip()
    id_type = str(getattr(row, "id_type", "") or "").strip()
    if bool(new_b) or id_type == "brn_new" or re.fullmatch(r"\d{12}", id_num):
        tier = 0
    elif not id_num.upper().startswith(("PENDING-", "AUTO-", "TEMP-")):
        tier = 1
    else:
        tier = 2
    created = getattr(row, "created_at", None)
    if created is not None and getattr(created, "tzinfo", None) is not None:
        created = created.replace(tzinfo=None)
    return (tier, created or datetime.min, str(getattr(row, "id", "") or ""))


def find_customer_by_government_ids(
    db: Session,
    *,
    primary_id: str | None = None,
    new_brn: str | None = None,
    old_brn: str | None = None,
) -> CustomerAccount | None:
    """Locate a CustomerAccount matching id_number, new_brn, or old_brn, preferring 12-digit New BRN rows."""
    candidates = [
        re.sub(r"[^A-Za-z0-9]", "", str(val).strip().upper())
        for val in (new_brn, primary_id, old_brn)
        if val and str(val).strip()
    ]
    seen: list[str] = []
    for tok in candidates:
        if tok and tok not in seen:
            seen.append(tok)
    if not seen:
        return None
    matches = list(
        db.scalars(
            select(CustomerAccount).where(
                or_(
                    func.upper(CustomerAccount.id_number).in_(seen),
                    func.upper(CustomerAccount.new_brn).in_(seen),
                    func.upper(CustomerAccount.old_brn).in_(seen),
                )
            )
        ).all()
    )
    if not matches:
        return None
    matches.sort(key=_customer_brn_rank)
    return matches[0]


def resolve_or_create_customer(
    db: Session,
    raw_name: str | None,
    raw_id: str | None,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
    *,
    new_brn: str | None = None,
    old_brn: str | None = None,
    nric_or_passport: str | None = None,
    auto_upgrade_brn: bool = True,
) -> tuple[CustomerAccount | None, list[dict[str, Any]]]:
    """
    Resolve an existing customer or register a new one.
    - Splits & preserves dual SSM BRNs (new_brn + old_brn) cleanly without gluing.
    - Hard-guards against merging distinct companies that collide on a BRN/ID.
    - Auto-upgrades Old -> New BRN only when the entity name matches cleanly.
    Returns:
        (CustomerAccount, list[DiscrepancyDict])
    """
    from app.extraction.candidate_finder import is_placeholder_customer_name

    if is_placeholder_customer_name(raw_name):
        raw_name = None

    parsed_ids = extract_dual_government_ids(
        raw_id,
        new_brn=new_brn,
        old_brn=old_brn,
        nric_or_passport=nric_or_passport,
        customer_name=raw_name,
    )
    id_number = parsed_ids["primary_id"]
    id_type = parsed_ids["id_type"]
    eff_new_brn = parsed_ids["new_brn"]
    eff_old_brn = parsed_ids["old_brn"]
    canonical_name = normalize_canonical_name(raw_name)
    display_name = normalize_display_name(raw_name) or canonical_name
    match_key = normalize_match_key(raw_name)
    discrepancies: list[dict[str, Any]] = []

    customer: CustomerAccount | None = None

    # 1. Primary lookup by normalized government ID / new_brn / old_brn
    if id_number or eff_new_brn or eff_old_brn:
        customer = find_customer_by_government_ids(
            db,
            primary_id=id_number,
            new_brn=eff_new_brn,
            old_brn=eff_old_brn,
        )

    # 2. Hard collision guard: if ID matched a DIFFERENT company/entity, stop before merging/mutating!
    if customer and canonical_name and are_distinct_companies(customer.canonical_name, canonical_name):
        matched_id = eff_new_brn or eff_old_brn or id_number or customer.id_number
        discrepancies.append({
            "field": "brn_collision",
            "severity": "blocking",
            "conflict_type": "brn_owner_collision",
            "current": customer.canonical_name,
            "detected": canonical_name,
            "matched_customer_id": customer.id,
            "id_value": matched_id,
            "message": (
                f"ID/BRN '{matched_id}' already belongs to '{customer.canonical_name}', "
                f"which conflicts with '{canonical_name}'."
            ),
        })
        return customer, discrepancies

    # 3. Secondary lookup by resilient company match key (handles '&', '.', truncated 'SDN' & Old<->New SSM pairs):
    if not customer and match_key:
        name_candidates = sorted(find_customers_by_match_key(db, raw_name), key=_customer_brn_rank)
        if not id_number:
            customer = name_candidates[0] if name_candidates else None
        else:
            for cand in name_candidates:
                cand_id = str(cand.id_number or "").strip()
                if (
                    cand_id.upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
                    or is_same_ssm_brn_pair(cand_id, id_number)
                    or is_complementary_ssm_pair(
                        cand,
                        new_brn=eff_new_brn,
                        old_brn=eff_old_brn,
                        raw_id=id_number,
                        customer_name=raw_name,
                    )
                ):
                    customer = cand
                    break

    # 4. Existing Customer Found -> Non-destructive enrichment, dual-BRN upgrade, & discrepancy check
    if customer:
        if match_key:
            peer_candidates = [
                row
                for row in find_customers_by_match_key(db, raw_name or customer.canonical_name)
                if row.id != customer.id and not are_distinct_companies(customer.canonical_name, row.canonical_name)
            ]
            for peer in sorted(peer_candidates, key=_customer_brn_rank):
                peer_id = str(peer.id_number or "").strip().upper()
                cur_id = str(customer.id_number or "").strip().upper()
                is_peer_pending = peer_id.startswith(("PENDING-", "AUTO-", "TEMP-"))
                is_cur_pending = cur_id.startswith(("PENDING-", "AUTO-", "TEMP-"))
                peer_new = str(peer.new_brn or (peer_id if re.fullmatch(r"\d{12}", peer_id) else "")).strip()
                cur_new = str(customer.new_brn or (cur_id if re.fullmatch(r"\d{12}", cur_id) else "")).strip()
                peer_old = str(peer.old_brn or (peer_id if re.fullmatch(r"\d{5,9}[A-Z]", peer_id) else "")).strip()
                cur_old = str(customer.old_brn or (cur_id if re.fullmatch(r"\d{5,9}[A-Z]", cur_id) else "")).strip()
                if peer_new and cur_new and peer_new != cur_new:
                    continue
                if peer_old and cur_old and peer_old != cur_old:
                    continue
                if is_peer_pending or is_cur_pending or (peer_new and cur_old) or (cur_new and peer_old):
                    ordered = sorted([customer, peer], key=_customer_brn_rank)
                    keeper_cand, dup_cand = ordered[0], ordered[1]
                    try:
                        customer = merge_customer_accounts(db, keeper=keeper_cand, duplicate=dup_cand)
                    except Exception:
                        pass

        raw_name_clean = (raw_name or "").strip()
        if raw_name_clean and raw_name_clean not in customer.name_aliases:
            aliases = list(customer.name_aliases or [])
            if raw_name_clean not in aliases:
                aliases.append(raw_name_clean)
                customer.name_aliases = aliases

        if display_name and not is_placeholder_customer_name(display_name):
            curr_disp = normalize_display_name(customer.canonical_name)
            if normalize_match_key(customer.canonical_name) == match_key and (
                ("&" in display_name and "&" not in (customer.canonical_name or ""))
                or len(display_name) > len(curr_disp)
            ):
                if customer.canonical_name and customer.canonical_name not in (customer.name_aliases or []):
                    customer.name_aliases = [*(customer.name_aliases or []), customer.canonical_name]
                customer.canonical_name = display_name

        if match_key and normalize_match_key(customer.canonical_name) != match_key:
            discrepancies.append({
                "field": "name",
                "current": customer.canonical_name,
                "detected": display_name or canonical_name,
                "message": f"Alternative name spelling detected: '{display_name or canonical_name}'",
            })

        if phone and phone.strip():
            clean_phone = phone.strip()
            if not customer.phone:
                customer.phone = clean_phone
            elif customer.phone != clean_phone:
                discrepancies.append({
                    "field": "phone",
                    "current": customer.phone,
                    "detected": clean_phone,
                    "message": f"New phone detected: {clean_phone} (existing: {customer.phone})",
                })
                alt = list(customer.alternate_contacts or [])
                existing_phones = {c.get("value") for c in alt if isinstance(c, dict) and c.get("type") == "phone"}
                if clean_phone not in existing_phones:
                    alt.append({"type": "phone", "value": clean_phone, "source": "quotation"})
                    customer.alternate_contacts = alt

        if email and email.strip():
            clean_email = email.strip().lower()
            if not customer.email:
                customer.email = clean_email
            elif customer.email.lower() != clean_email:
                discrepancies.append({
                    "field": "email",
                    "current": customer.email,
                    "detected": clean_email,
                    "message": f"New email detected: {clean_email} (existing: {customer.email})",
                })

        if address and address.strip():
            clean_addr = address.strip()
            if not customer.address:
                customer.address = clean_addr
            elif customer.address.strip().lower() != clean_addr.lower():
                discrepancies.append({
                    "field": "address",
                    "current": customer.address,
                    "detected": clean_addr,
                    "message": "Updated address detected in quotation",
                })

        # Self-heal corrupted brn_old row holding a 12-digit SSM New BRN before linking complementary Old BRN
        cur_cust_parsed = extract_dual_government_ids(
            customer.id_number,
            new_brn=customer.new_brn,
            old_brn=customer.old_brn,
            customer_name=customer.canonical_name,
        )
        if customer.id_type == "brn_old" and cur_cust_parsed["new_brn"] and not customer.new_brn:
            existing_new_owner = find_customer_by_government_ids(db, new_brn=cur_cust_parsed["new_brn"])
            if not existing_new_owner or existing_new_owner.id == customer.id:
                customer.new_brn = cur_cust_parsed["new_brn"]
                customer.id_number = cur_cust_parsed["new_brn"]
                customer.id_type = "brn_new"
                customer.entity_type = "corporate"
                customer.is_fleet = True

        # Preserve & safely populate both new_brn and old_brn without colliding on another company
        if eff_old_brn and not customer.old_brn:
            old_owner = find_customer_by_government_ids(db, old_brn=eff_old_brn)
            if not old_owner or old_owner.id == customer.id:
                customer.old_brn = eff_old_brn

        cur_cust_id_num = str(customer.id_number or "").strip()
        is_pending_id = cur_cust_id_num.upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
        is_old_to_new_upgrade = bool(
            auto_upgrade_brn
            and eff_new_brn
            and (
                customer.id_type == "brn_old"
                or (customer.old_brn and not customer.new_brn)
                or (eff_old_brn and cur_cust_id_num.upper() == eff_old_brn.upper())
                or is_same_ssm_brn_pair(cur_cust_id_num, eff_new_brn)
            )
            and cur_cust_id_num.upper() != eff_new_brn.upper()
        )
        should_upgrade_id = bool(id_number and (is_pending_id or is_old_to_new_upgrade))

        if should_upgrade_id:
            existing_owner = find_customer_by_government_ids(
                db,
                primary_id=id_number,
                new_brn=eff_new_brn,
            )
            if existing_owner and existing_owner.id != customer.id:
                if are_distinct_companies(existing_owner.canonical_name, customer.canonical_name):
                    discrepancies.append({
                        "field": "brn_collision",
                        "severity": "blocking",
                        "conflict_type": "brn_owner_collision",
                        "current": existing_owner.canonical_name,
                        "detected": customer.canonical_name,
                        "matched_customer_id": existing_owner.id,
                        "id_value": eff_new_brn or id_number,
                        "message": (
                            f"Cannot upgrade BRN to '{eff_new_brn or id_number}': "
                            f"already owned by '{existing_owner.canonical_name}'."
                        ),
                    })
                    db.flush()
                    return customer, discrepancies
                customer = merge_customer_accounts(db, keeper=existing_owner, duplicate=customer)
            else:
                prev_old = customer.old_brn or (cur_cust_id_num if not is_pending_id else None)
                if prev_old and customer.id_type == "brn_old" and not customer.old_brn:
                    customer.old_brn = re.sub(r"[^A-Za-z0-9]", "", prev_old.upper())
                customer.id_number = id_number
                if id_type:
                    customer.id_type = id_type
                if eff_new_brn:
                    customer.new_brn = eff_new_brn
                if is_old_to_new_upgrade:
                    discrepancies.append({
                        "field": "brn_upgrade",
                        "severity": "info",
                        "conflict_type": "old_to_new_brn_upgrade",
                        "auto_applied": True,
                        "old_brn": customer.old_brn or prev_old,
                        "new_brn": eff_new_brn,
                        "customer_id": customer.id,
                        "message": (
                            f"Auto-upgraded {customer.canonical_name} from Old BRN "
                            f"{customer.old_brn or prev_old} to New BRN {eff_new_brn} (both preserved)."
                        ),
                    })
        elif eff_new_brn and not customer.new_brn:
            new_owner = find_customer_by_government_ids(db, new_brn=eff_new_brn)
            if not new_owner or new_owner.id == customer.id:
                customer.new_brn = eff_new_brn

        db.flush()
        return customer, discrepancies

    # 5. New Customer Registration
    if not id_number and not canonical_name:
        return None, []

    is_corp = is_corporate_entity(canonical_name, id_type)
    assigned_id_number = id_number if id_number else f"PENDING-{new_id()[:8].upper()}"
    assigned_name = display_name if display_name else (canonical_name if canonical_name else (raw_name.strip().upper() if raw_name else "VALUED CLIENT"))

    initial_aliases = []
    if raw_name and raw_name.strip():
        initial_aliases.append(raw_name.strip())

    customer = CustomerAccount(
        id=new_id(),
        entity_type="corporate" if is_corp else "individual",
        id_type=id_type,
        id_number=assigned_id_number,
        new_brn=eff_new_brn,
        old_brn=eff_old_brn,
        canonical_name=assigned_name,
        name_aliases=initial_aliases,
        phone=phone.strip() if phone else None,
        email=email.strip().lower() if email else None,
        address=address.strip() if address else None,
        is_fleet=is_corp,
    )
    db.add(customer)
    db.flush()
    return customer, []


def get_customer_account(db: Session, customer_id: str) -> CustomerAccount | None:
    """Retrieve customer account by ID."""
    return db.get(CustomerAccount, customer_id)


def list_customers(
    db: Session,
    search: str | None = None,
    is_fleet: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CustomerAccount], int]:
    """List customer accounts with optional search by name, ID number, or fleet status."""
    stmt = select(CustomerAccount)
    if is_fleet is not None:
        stmt = stmt.where(CustomerAccount.is_fleet.is_(is_fleet))

    if search and search.strip():
        term = f"%{search.strip().upper()}%"
        stmt = stmt.where(
            or_(
                CustomerAccount.canonical_name.ilike(term),
                CustomerAccount.id_number.ilike(term),
                CustomerAccount.phone.ilike(term),
                CustomerAccount.email.ilike(term),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(db.scalars(stmt.order_by(CustomerAccount.canonical_name.asc()).offset(offset).limit(limit)).all())
    return items, total
