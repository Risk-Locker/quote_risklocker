"""Customer Account Management Service.
Handles Master Customer & Corporate Fleet records, government ID deduplication (SSM BRN, NRIC, Passport),
and non-destructive profile enrichment with discrepancy reporting.
"""

from __future__ import annotations

import re
from typing import Any
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.models.tables import (
    CustomerAccount,
    InsuranceTenure,
    Session as SessionModel,
    TrackedVehicle,
    VehicleOwnership,
    new_id,
)
from app.services.identity_normalization_service import (
    is_corporate_entity,
    normalize_canonical_name,
    normalize_government_id,
)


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

    aliases: list[str] = []
    for cand in [*(keeper.name_aliases or []), duplicate.canonical_name, *(duplicate.name_aliases or [])]:
        clean = str(cand or "").strip()
        if clean and clean not in aliases:
            aliases.append(clean)
    keeper.name_aliases = aliases

    if not keeper.phone and duplicate.phone:
        keeper.phone = duplicate.phone
    if not keeper.email and duplicate.email:
        keeper.email = duplicate.email
    if not keeper.address and duplicate.address:
        keeper.address = duplicate.address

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

    db.flush()
    db.delete(duplicate)
    db.flush()
    return keeper


def resolve_or_create_customer(
    db: Session,
    raw_name: str | None,
    raw_id: str | None,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
) -> tuple[CustomerAccount | None, list[dict[str, Any]]]:
    """
    Resolve an existing customer or register a new one.
    - Matches primarily by immutable government ID (NRIC, Passport, SSM BRN).
    - Falls back to canonical normalized name.
    - Automatically enriches empty master profile fields.
    - Detects and reports conflicting contact info without blind-overwriting.
    - Appends raw name spelling to customer.name_aliases.
    Returns:
        (CustomerAccount, list[DiscrepancyDict])
    """
    from app.extraction.candidate_finder import is_placeholder_customer_name

    if is_placeholder_customer_name(raw_name):
        raw_name = None

    id_number, id_type = normalize_government_id(raw_id)
    canonical_name = normalize_canonical_name(raw_name)
    discrepancies: list[dict[str, Any]] = []

    customer: CustomerAccount | None = None

    # 1. Primary lookup by normalized government ID
    if id_number:
        customer = db.scalar(
            select(CustomerAccount).where(CustomerAccount.id_number == id_number)
        )

    # 2. Secondary lookup by canonical name:
    #    - when no government ID was found, OR
    #    - when existing record for same entity has PENDING-/AUTO-/TEMP- or same SSM BRN pair (old vs new 12-digit+old)
    if not customer and canonical_name:
        name_candidates = list(
            db.scalars(
                select(CustomerAccount).where(CustomerAccount.canonical_name == canonical_name)
            ).all()
        )
        if not id_number:
            customer = name_candidates[0] if name_candidates else None
        else:
            for cand in name_candidates:
                cand_id = str(cand.id_number or "").strip()
                if cand_id.upper().startswith(("PENDING-", "AUTO-", "TEMP-")) or is_same_ssm_brn_pair(cand_id, id_number):
                    customer = cand
                    break

    # 3. Existing Customer Found -> Non-destructive enrichment & discrepancy check
    if customer:
        # Check if there is another pending record with same canonical name to merge
        if id_number and canonical_name and not str(customer.id_number or "").upper().startswith(("PENDING-", "AUTO-", "TEMP-")):
            pending_duplicate = db.scalar(
                select(CustomerAccount).where(
                    CustomerAccount.canonical_name == canonical_name,
                    CustomerAccount.id != customer.id,
                    CustomerAccount.id_number.like("PENDING-%"),
                )
            )
            if pending_duplicate:
                try:
                    customer = merge_customer_accounts(db, keeper=customer, duplicate=pending_duplicate)
                except Exception:
                    pass

        # Alias tracking: append new spelling variant if not already recorded
        raw_name_clean = (raw_name or "").strip()
        if raw_name_clean and raw_name_clean not in customer.name_aliases:
            aliases = list(customer.name_aliases or [])
            if raw_name_clean not in aliases:
                aliases.append(raw_name_clean)
                customer.name_aliases = aliases

        # Name variation alert (ignore punctuation/ampersand/whitespace differences via canonical normalization)
        if canonical_name and normalize_canonical_name(customer.canonical_name) != canonical_name:
            discrepancies.append({
                "field": "name",
                "current": customer.canonical_name,
                "detected": canonical_name,
                "message": f"Alternative name spelling detected: '{canonical_name}'",
            })

        # Phone: non-destructive fill or conflict recording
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
                # Store in alternate contacts
                alt = list(customer.alternate_contacts or [])
                existing_phones = {c.get("value") for c in alt if isinstance(c, dict) and c.get("type") == "phone"}
                if clean_phone not in existing_phones:
                    alt.append({"type": "phone", "value": clean_phone, "source": "quotation"})
                    customer.alternate_contacts = alt

        # Email: non-destructive fill or conflict recording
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

        # Address: non-destructive fill or conflict recording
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

        # If customer lacked government ID or only had short old BRN and incoming ID is fuller SSM BRN, upgrade or merge safely
        cur_cust_id_num = str(customer.id_number or "").strip()
        should_upgrade_id = bool(
            id_number
            and (
                cur_cust_id_num.upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
                or (
                    is_same_ssm_brn_pair(cur_cust_id_num, id_number)
                    and len(re.sub(r"[^A-Z0-9]", "", id_number.upper()))
                    > len(re.sub(r"[^A-Z0-9]", "", cur_cust_id_num.upper()))
                )
            )
        )
        if should_upgrade_id:
            existing_owner = db.scalar(
                select(CustomerAccount).where(
                    CustomerAccount.id_number == id_number,
                    CustomerAccount.id != customer.id,
                )
            )
            if existing_owner:
                customer = merge_customer_accounts(db, keeper=existing_owner, duplicate=customer)
            else:
                customer.id_number = id_number
                if id_type:
                    customer.id_type = id_type

        db.flush()
        return customer, discrepancies

    # 4. New Customer Registration
    if not id_number and not canonical_name:
        return None, []

    is_corp = is_corporate_entity(canonical_name, id_type)
    assigned_id_number = id_number if id_number else f"PENDING-{new_id()[:8].upper()}"
    assigned_name = canonical_name if canonical_name else (raw_name.strip().upper() if raw_name else "VALUED CLIENT")

    initial_aliases = []
    if raw_name and raw_name.strip():
        initial_aliases.append(raw_name.strip())

    customer = CustomerAccount(
        id=new_id(),
        entity_type="corporate" if is_corp else "individual",
        id_type=id_type,
        id_number=assigned_id_number,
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
