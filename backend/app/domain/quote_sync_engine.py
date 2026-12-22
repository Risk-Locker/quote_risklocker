"""Unified Quote Domain Engine (Single Canonical Truth across Comparison & Workspace).

Pure-Decimal domain primitives shared by Comparison Matrix, Quotation Workspace,
and Extraction/Rescan so both views share 1 canonical `company_id`, 1 canonical
Underwriter Motor Premium, and true two-way Insurer Bundle <-> Towing / Betterment
/ Perils parity.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any, Callable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.domain.benefit_pricing import (
    parse_money_decimal,
    selection_applied_to_premium,
    stamp_applied_to_premium,
)
from app.domain.motor.discount_calculator import to_decimal_clean
from app.models.tables import (
    BenefitCatalog,
    BenefitCatalogRevision,
    BenefitConcept,
    CatalogOffering,
    DraftBenefitSelection,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    TenureComparisonEntry,
    new_id,
)

_ZERO = Decimal("0.00")
_CENT = Decimal("0.01")
_RATE_QUANT = Decimal("0.0001")
_HUNDRED = Decimal("100")

_NO_TOWING_VALUES = frozenset(
    {"", "0", "0.0", "0 km", "rm 0", "no towing", "without towing", "not included", "none", "tiada", "nil", "-"}
)


def _q2(value: Any) -> Decimal:
    return to_decimal_clean(value, _ZERO).quantize(_CENT, rounding=ROUND_HALF_UP)


def _extract_field_raw(fields: dict[str, Any] | None, key: str) -> Any:
    if not isinstance(fields, dict):
        return None
    raw = fields.get(key)
    return raw.get("value") if isinstance(raw, dict) else raw


_CLEAR_TEXT_TOKENS = frozenset({"", "n/a", "na", "nil", "none", "-"})


def is_manual_draft_field(
    fields: dict[str, Any] | None,
    key: str,
    *,
    scalar_decisions: dict[str, Any] | None = None,
) -> bool:
    """Return True when `key` was manually edited or cleared on either Workspace or Comparison."""
    if isinstance(fields, dict):
        node = fields.get(key)
        if isinstance(node, dict):
            if node.get("status") == "manual_override":
                return True
            if str(node.get("source") or "").strip().lower() == "manual":
                return True
    if isinstance(scalar_decisions, dict):
        dec_node = scalar_decisions.get(key)
        if isinstance(dec_node, dict) and dec_node.get("decision") in {"edit", "clear"}:
            return True
    return False


def is_manual_cleared_field(
    fields: dict[str, Any] | None,
    key: str,
    *,
    scalar_decisions: dict[str, Any] | None = None,
) -> bool:
    """Return True when `key` was explicitly cleared by a user."""
    if isinstance(scalar_decisions, dict):
        dec_node = scalar_decisions.get(key)
        if isinstance(dec_node, dict) and dec_node.get("decision") == "clear":
            return True
    if is_manual_draft_field(fields, key, scalar_decisions=scalar_decisions):
        raw_val = _extract_field_raw(fields, key)
        if raw_val is None or str(raw_val).strip().lower() in _CLEAR_TEXT_TOKENS:
            return True
    return False


def resolve_session_company_id(session: Any, entry: Any = None) -> str | None:
    """Resolve canonical InsuranceCompany ID safely across Session, Draft, UploadedFile, and Entry.

    `sessions` table has no `company_id` column, so `draft.company_id` and
    `uploaded_file.insurance_company_id` are the authoritative DB columns.
    """
    if session is not None:
        draft = getattr(session, "draft", None)
        d_cid = getattr(draft, "company_id", None) if draft is not None else None
        if d_cid:
            return str(d_cid)
        uf = getattr(session, "uploaded_file", None)
        uf_cid = getattr(uf, "insurance_company_id", None) if uf is not None else None
        if uf_cid:
            return str(uf_cid)
        legacy_cid = getattr(session, "company_id", None)
        if legacy_cid:
            return str(legacy_cid)
    if entry is not None:
        e_cid = getattr(entry, "company_id", None)
        if e_cid:
            return str(e_cid)
    return None


def resolve_canonical_motor_premium_decimal(
    fields: dict[str, Any] | None,
    *,
    scalar_decisions: dict[str, Any] | None = None,
) -> Decimal:
    """Extract Underwriter Gross Motor Premium Payable (incl. SST + stamp, pre-discount) in Decimal."""
    if not isinstance(fields, dict):
        return _ZERO

    for manual_key in ("premium", "motor_premium"):
        if is_manual_draft_field(fields, manual_key, scalar_decisions=scalar_decisions):
            if is_manual_cleared_field(fields, manual_key, scalar_decisions=scalar_decisions):
                return _ZERO
            manual_prem = _q2(fields.get(manual_key))
            if manual_prem >= _ZERO:
                return manual_prem

    for key in ("motor_premium", "premium", "premium_due", "total_payable"):
        val = _q2(fields.get(key))
        if val > _ZERO:
            return val
    return _ZERO


def sync_draft_motor_premium_aliases(
    fields: dict[str, Any],
    uw_motor_dec: Decimal | None = None,
    *,
    allow_zero: bool = False,
) -> bool:
    """Keep `motor_premium`, `total_payable`, and `premium_due` aligned with `premium`."""
    if not isinstance(fields, dict):
        return False
    target_dec = uw_motor_dec if uw_motor_dec is not None else _q2(fields.get("premium"))
    if target_dec < _ZERO or (target_dec == _ZERO and not allow_zero):
        return False
    target_str = f"{target_dec:.2f}"
    changed = False
    prem_node = fields.get("premium")
    prem_status = prem_node.get("status") if isinstance(prem_node, dict) else "ready"
    prem_source = prem_node.get("source") if isinstance(prem_node, dict) else None
    for alias in ("premium", "motor_premium", "total_payable", "premium_due"):
        cur = fields.get(alias)
        cur_val = cur.get("value") if isinstance(cur, dict) else cur
        if str(cur_val or "") != target_str or not isinstance(cur, dict):
            prev = dict(cur) if isinstance(cur, dict) else {}
            next_node = {**prev, "value": target_str, "status": prem_status or "ready"}
            if prem_source and "source" not in next_node:
                next_node["source"] = prem_source
            fields[alias] = next_node
            changed = True
    return changed


def selection_is_betterment(sel: Any, concepts_by_id: dict[str, BenefitConcept]) -> bool:
    """True when a DraftBenefitSelection represents Waiver of Betterment via key, label, or Concept."""
    concept = concepts_by_id.get(getattr(sel, "concept_id", None)) if getattr(sel, "concept_id", None) else None
    blob = " ".join(
        [
            str(getattr(sel, "selection_key", None) or ""),
            str(getattr(sel, "label_override", None) or ""),
            str(getattr(concept, "concept_key", None) or ""),
            str(getattr(concept, "label", None) or ""),
        ]
    ).lower()
    return "betterment" in blob


def _bundle_towing_effect_value(tier: Any, concepts_by_id: dict[str, Any]) -> str | None:
    for eff in sorted(getattr(tier, "effects", []) or [], key=lambda x: int(getattr(x, "sort_order", 0) or 0)):
        eff_type = str(getattr(eff, "effect_type", "") or "")
        if eff_type not in ("upgrade_to_box2", "add_to_box2"):
            continue
        tc = str(getattr(eff, "target_concept_id", "") or "")
        concept = concepts_by_id.get(tc)
        ck = str(getattr(concept, "concept_key", "") or "").lower()
        title = str(getattr(eff, "display_title", "") or "").lower()
        if ck == "towing" or "towing" in title:
            cv = str(getattr(eff, "comparison_value", "") or "").strip()
            if cv:
                return cv
            if "unlimited" in title:
                return "Unlimited"
            m = re.search(r"((?:rm\s*)?[\d,]+\s*(?:km)?)", title, re.IGNORECASE)
            if m:
                return m.group(1).strip()
    return None


def _tier_matches_target_towing(eff_val: str | None, target_clean: str) -> bool:
    if not eff_val:
        return False
    ev = eff_val.lower().strip()
    tg = target_clean.lower().strip()
    if "unlimited" in tg:
        return "unlimited" in ev
    m_tg = re.search(r"\b(\d+)\b", tg)
    m_ev = re.search(r"\b(\d+)\b", ev)
    if not m_tg or not m_ev:
        return False
    if m_tg.group(1) != m_ev.group(1):
        return False
    tg_is_rm = "rm" in tg or "myr" in tg
    ev_is_rm = "rm" in ev or "myr" in ev
    return tg_is_rm == ev_is_rm


def _deactivate_selection_row(
    sel: DraftBenefitSelection,
    user_id: str | None,
    *,
    by_comparison_sync: bool = False,
) -> Decimal:
    applied = selection_applied_to_premium(sel)
    sel.state = "available_addon" if sel.item_kind == "catalog" else "removed"
    sel.superseded_by_id = None
    sel.bundle_tier_id = None
    ev = dict(sel.evidence_snapshot or {}) if isinstance(sel.evidence_snapshot, dict) else {}
    for k in ("bundle_id", "plan_tier", "plan_tier_key", "plan_tier_uncertain", "needs_review_reason"):
        ev.pop(k, None)
    if by_comparison_sync:
        ev["deactivated_by_comparison_sync"] = True
    sel.evidence_snapshot = ev
    if user_id:
        sel.selected_by = user_id
    stamp_applied_to_premium(sel, _ZERO)
    return applied if applied > _ZERO else _ZERO


def _activate_bundle_selection(
    db: Session,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    bundle: Any,
    tier: Any,
    user_id: str | None,
) -> None:
    from app.services.bundle_plan_matcher import match_bundle_for_selection

    matching = [
        s
        for s in selections
        if match_bundle_for_selection(s, None, concepts_by_id.get(s.concept_id) if s.concept_id else None, [bundle])
        is not None
    ]
    target = next((s for s in matching if s.state == "current"), None) or (matching[0] if matching else None)
    tier_label = str(getattr(tier, "label", "") or "").strip()
    tier_disp_title = str(getattr(tier, "display_title", "") or "").strip()
    tier_display = (
        tier_disp_title
        if tier_disp_title
        else (
            f"{bundle.name} ({tier_label})"
            if getattr(bundle, "has_plan_tiers", False) and tier_label and tier_label.lower() != "default"
            else str(bundle.name)
        )
    )
    ev_patch = {
        "source": "comparison_sync",
        "plan_tier_key": getattr(tier, "tier_key", None),
        "plan_tier": tier_label or None,
        "plan_tier_uncertain": False,
    }

    if target is not None:
        if target.concept_id:
            for other in selections:
                if other.id != target.id and other.concept_id == target.concept_id and other.state == "current":
                    other.state = "superseded"
                    other.superseded_by_id = target.id
                    stamp_applied_to_premium(other, _ZERO)
        target.state = "current"
        target.superseded_by_id = None
        target.bundle_tier_id = getattr(tier, "id", None)
        if target.item_kind == "custom":
            target.label_override = tier_display
        elif tier_label:
            target.label_override = None
        prev_ev = dict(target.evidence_snapshot or {})
        prev_ev.pop("deactivated_by_comparison_sync", None)
        target.evidence_snapshot = {**prev_ev, **ev_patch}
        if selection_applied_to_premium(target) == _ZERO:
            target.cost_status = "paid" if getattr(bundle, "force_box2", True) else (target.cost_status if target.cost_status in {"included", "foc"} else "included")
            stamp_applied_to_premium(target, _ZERO)
        elif getattr(bundle, "force_box2", True):
            target.cost_status = "paid"
        if user_id:
            target.selected_by = user_id
        return

    primary_cid = str(getattr(bundle, "primary_concept_id", "") or "") or None
    concept = concepts_by_id.get(primary_cid) if primary_cid else None
    if concept is None and primary_cid:
        concept = db.get(BenefitConcept, primary_cid)
        if concept is not None:
            concepts_by_id[concept.id] = concept

    offering = None
    if primary_cid and draft.catalog_revision_id:
        offering = db.scalar(
            select(CatalogOffering).where(
                CatalogOffering.catalog_revision_id == draft.catalog_revision_id,
                CatalogOffering.concept_id == primary_cid,
            )
        )

    item_kind = "catalog" if offering is not None else "custom"
    target_key = (f"catalog:{offering.offering_key}" if offering is not None else f"comparison:{bundle.bundle_key}")[:160]
    existing_by_key = next((s for s in selections if (s.selection_key or "") == target_key), None)
    if existing_by_key is None and offering is not None:
        existing_by_key = next((s for s in selections if s.catalog_offering_id == offering.id), None)

    if existing_by_key is not None:
        if existing_by_key.concept_id:
            for other in selections:
                if other.id != existing_by_key.id and other.concept_id == existing_by_key.concept_id and other.state == "current":
                    other.state = "superseded"
                    other.superseded_by_id = existing_by_key.id
                    stamp_applied_to_premium(other, _ZERO)
        existing_by_key.state = "current"
        existing_by_key.superseded_by_id = None
        existing_by_key.bundle_tier_id = getattr(tier, "id", None)
        if existing_by_key.item_kind == "custom":
            existing_by_key.label_override = tier_display
        elif tier_label:
            existing_by_key.label_override = None
        prev_ev_k = dict(existing_by_key.evidence_snapshot or {})
        prev_ev_k.pop("deactivated_by_comparison_sync", None)
        existing_by_key.evidence_snapshot = {**prev_ev_k, **ev_patch}
        existing_by_key.cost_status = "paid" if getattr(bundle, "force_box2", True) else "included"
        stamp_applied_to_premium(existing_by_key, _ZERO)
        if user_id:
            existing_by_key.selected_by = user_id
        return

    if primary_cid:
        for other in selections:
            if other.concept_id == primary_cid and other.state == "current":
                other.state = "superseded"
                stamp_applied_to_premium(other, _ZERO)

    new_sel = DraftBenefitSelection(
        id=new_id(),
        draft_id=draft.id,
        selection_key=target_key,
        catalog_offering_id=offering.id if offering is not None else None,
        concept_id=primary_cid,
        item_kind=item_kind,
        state="current",
        cost_status="paid" if getattr(bundle, "force_box2", True) else "included",
        label_override=tier_display if item_kind == "custom" else None,
        typed_value_override=None,
        evidence_snapshot={**ev_patch, "applied_to_premium": "0.00"},
        sort_order=int(offering.sort_order or 0) if offering is not None else 55,
        selected_by=user_id,
        bundle_tier_id=getattr(tier, "id", None),
    )
    db.add(new_sel)
    selections.append(new_sel)


def sync_towing_and_insurer_bundle_to_draft(
    db: Session,
    session: Any,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    target_towing: str,
    user_id: str | None,
    *,
    activate_domain_fn: Callable[..., None],
    deactivate_domain_fn: Callable[..., Decimal],
) -> Decimal:
    """Synchronize Comparison towing selection <-> Workspace Box 2 Insurer Bundles."""
    from app.services.bundle_plan_matcher import bundle_matches_catalog, match_bundle_for_selection
    from app.services.company_benefit_bundle_service import load_active_company_bundles

    tow_clean = str(target_towing or "").strip()
    tow_low = tow_clean.lower()
    comp_id = resolve_session_company_id(session)
    comp_bundles = load_active_company_bundles(db, comp_id) if comp_id else []

    cat_name = ""
    if getattr(draft, "catalog_revision_id", None):
        cat_row = db.execute(
            select(BenefitCatalog.name)
            .join(BenefitCatalogRevision, BenefitCatalogRevision.catalog_id == BenefitCatalog.id)
            .where(BenefitCatalogRevision.id == draft.catalog_revision_id)
        ).scalar_one_or_none()
        if cat_row:
            cat_name = str(cat_row)

    # Identify every bundle that confers a towing effect
    eff_cids: set[str] = set()
    for b in comp_bundles:
        for t in getattr(b, "tiers", []) or []:
            for eff in getattr(t, "effects", []) or []:
                tc = str(getattr(eff, "target_concept_id", "") or "")
                if tc and tc not in concepts_by_id:
                    eff_cids.add(tc)
    if eff_cids:
        for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(eff_cids)))).all():
            concepts_by_id[c.id] = c

    towing_bundle_ids = {
        b.id
        for b in comp_bundles
        if any(_bundle_towing_effect_value(t, concepts_by_id) for t in (getattr(b, "tiers", []) or []))
    }

    removed_applied = _ZERO

    if tow_low in _NO_TOWING_VALUES:
        removed_applied += deactivate_domain_fn(selections, concepts_by_id, "towing", user_id)
        for sel in selections:
            if sel.state != "current":
                continue
            mb = match_bundle_for_selection(
                sel,
                None,
                concepts_by_id.get(sel.concept_id) if sel.concept_id else None,
                comp_bundles,
                catalog_name=cat_name,
            )
            if mb is not None and mb.id in towing_bundle_ids:
                removed_applied += _deactivate_selection_row(sel, user_id, by_comparison_sync=True)
        return removed_applied

    # Find matching (bundle, tier) for the target towing value (e.g. "Unlimited" or "300 km").
    # Prefer an already-active towing bundle on the draft (e.g., Takaful Cash Care PA vs DPP on Etiqa)
    # before falling back to the first matching bundle by sort_order.
    matched_bundle = None
    matched_tier = None
    for sel in selections:
        if sel.state != "current":
            continue
        mb = match_bundle_for_selection(
            sel,
            None,
            concepts_by_id.get(sel.concept_id) if sel.concept_id else None,
            comp_bundles,
            catalog_name=cat_name,
        )
        if mb is None or not bundle_matches_catalog(mb, cat_name) or mb.id not in towing_bundle_ids:
            continue
        tiers_for_active = sorted(
            list(getattr(mb, "tiers", []) or []),
            key=lambda t: (-int(getattr(t, "sort_order", 0) or 0), str(getattr(t, "tier_key", "") or "")),
        )
        saved_tid = str(getattr(sel, "bundle_tier_id", None) or "")
        saved_tier = next((t for t in tiers_for_active if str(t.id) == saved_tid), None) if saved_tid else None
        if saved_tier is not None and _tier_matches_target_towing(_bundle_towing_effect_value(saved_tier, concepts_by_id), tow_clean):
            matched_bundle = mb
            matched_tier = saved_tier
            break
        for t in tiers_for_active:
            if _tier_matches_target_towing(_bundle_towing_effect_value(t, concepts_by_id), tow_clean):
                matched_bundle = mb
                matched_tier = t
                break
        if matched_bundle is not None:
            break

    if matched_bundle is None:
        for b in comp_bundles:
            if not bundle_matches_catalog(b, cat_name) or b.id not in towing_bundle_ids:
                continue
            tiers = sorted(
                list(getattr(b, "tiers", []) or []),
                key=lambda t: (-int(getattr(t, "sort_order", 0) or 0), str(getattr(t, "tier_key", "") or "")),
            )
            for t in tiers:
                if _tier_matches_target_towing(_bundle_towing_effect_value(t, concepts_by_id), tow_clean):
                    matched_bundle = b
                    matched_tier = t
                    break
            if matched_bundle is not None:
                break

    # Deactivate any OTHER active towing bundle when switching bundle/downgrading to base towing
    for sel in selections:
        if sel.state != "current":
            continue
        mb = match_bundle_for_selection(
            sel,
            None,
            concepts_by_id.get(sel.concept_id) if sel.concept_id else None,
            comp_bundles,
            catalog_name=cat_name,
        )
        if mb is not None and mb.id in towing_bundle_ids:
            if matched_bundle is None or mb.id != matched_bundle.id:
                removed_applied += _deactivate_selection_row(sel, user_id, by_comparison_sync=True)

    if matched_bundle is not None and matched_tier is not None:
        _activate_bundle_selection(db, draft, selections, concepts_by_id, matched_bundle, matched_tier, user_id)

    activate_domain_fn(
        db,
        draft,
        selections,
        concepts_by_id,
        "towing",
        ("towing",),
        "Emergency Towing Assistance",
        {"type": "string", "display_text": tow_clean},
        user_id,
    )
    if matched_bundle is not None and matched_tier is not None:
        from app.services.marketing_comparison.workspace_sync import _selection_matches_domain

        for sel in selections:
            if sel.state == "current" and _selection_matches_domain(sel, concepts_by_id, "towing"):
                ev_t = dict(sel.evidence_snapshot or {}) if isinstance(sel.evidence_snapshot, dict) else {}
                if ev_t.pop("manually_edited", None) is not None or ev_t.get("source") == "manual":
                    if ev_t.get("source") == "manual":
                        ev_t["source"] = "comparison_sync"
                    sel.evidence_snapshot = ev_t
                if sel.item_kind == "catalog":
                    sel.label_override = None
                sel.typed_value_override = None
    return removed_applied


def sync_selected_bundle_to_draft(
    db: Session,
    session: Any,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    target_bundle_payload: dict[str, Any] | None,
    user_id: str | None,
) -> tuple[Decimal, str | None]:
    """Synchronize Comparison Bundle/PA Plan Tier selection <-> Workspace Box 2 bundle selection."""
    from app.models.tables import CompanyBenefitBundle, CompanyBenefitBundleTier
    from app.services.bundle_plan_matcher import match_bundle_for_selection
    from app.services.company_benefit_bundle_service import load_active_company_bundles

    comp_id = resolve_session_company_id(session)
    comp_bundles = load_active_company_bundles(db, comp_id) if comp_id else []
    removed_applied = _ZERO

    if target_bundle_payload is None:
        for sel in selections:
            if sel.state != "current":
                continue
            mb = match_bundle_for_selection(
                sel,
                None,
                concepts_by_id.get(sel.concept_id) if sel.concept_id else None,
                comp_bundles,
            )
            if mb is not None or getattr(sel, "bundle_tier_id", None):
                removed_applied += _deactivate_selection_row(sel, user_id, by_comparison_sync=True)
        return removed_applied, None

    bundle_id = str(target_bundle_payload.get("bundle_id") or "").strip()
    tier_id = str(target_bundle_payload.get("tier_id") or "").strip()
    bundle = db.get(CompanyBenefitBundle, bundle_id) if bundle_id else None
    tier = db.get(CompanyBenefitBundleTier, tier_id) if tier_id else None
    if bundle is None or tier is None or str(tier.bundle_id) != str(bundle.id):
        raise ValueError("Selected bundle or plan tier not found.")
    if comp_id and str(bundle.company_id) != str(comp_id):
        raise ValueError("Selected bundle belongs to a different insurance company.")

    # Ensure primary & effect concepts are loaded
    needed_cids: set[str] = set()
    if getattr(bundle, "primary_concept_id", None) and str(bundle.primary_concept_id) not in concepts_by_id:
        needed_cids.add(str(bundle.primary_concept_id))
    for eff in getattr(tier, "effects", None) or []:
        tc = str(getattr(eff, "target_concept_id", "") or "")
        if tc and tc not in concepts_by_id:
            needed_cids.add(tc)
    if needed_cids:
        for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(needed_cids)))).all():
            concepts_by_id[c.id] = c

    # Deactivate any OTHER active bundle selection
    for sel in selections:
        if sel.state != "current":
            continue
        mb = match_bundle_for_selection(
            sel,
            None,
            concepts_by_id.get(sel.concept_id) if sel.concept_id else None,
            comp_bundles,
        )
        if mb is not None and str(mb.id) != str(bundle.id):
            removed_applied += _deactivate_selection_row(sel, user_id, by_comparison_sync=True)

    _activate_bundle_selection(db, draft, selections, concepts_by_id, bundle, tier, user_id)
    tow_effect = _bundle_towing_effect_value(tier, concepts_by_id)
    return removed_applied, tow_effect


def sync_comparison_from_workspace(
    db: Session,
    *,
    session: Any,
    tenure: InsuranceTenure,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    changed_paths: Sequence[str],
    operation_names: Sequence[str],
    benefit_mutation_ops: set[str] | frozenset[str],
    eff_rt: Decimal,
    eff_rf: Decimal,
) -> None:
    """Push Workspace Box 1/Box 2 edits atomically into all TenureComparisonEntry rows for `tenure`."""
    from app.services.marketing_comparison.benefits_extractor import _resolve_comparison_benefits
    from app.services.marketing_comparison.materialize import record_manual_overrides
    from app.services.marketing_comparison.ncd_evaluator import evaluate_betterment_rules
    from app.services.marketing_comparison_service import rank_comparison_entries

    f = dict(draft.fields or {})
    sd = dict(getattr(draft, "scalar_decisions", None) or {})
    has_benefit_mutation = any(op in benefit_mutation_ops for op in operation_names)
    prem_explicitly_changed = any(
        p in changed_paths for p in ("fields.premium", "fields.motor_premium")
    )

    # Keep motor_premium / total_payable / premium_due aliases synced with fields["premium"]
    prem_cleared = is_manual_cleared_field(f, "premium", scalar_decisions=sd)
    if (has_benefit_mutation or prem_explicitly_changed) and not prem_cleared:
        explicit_prem_dec = (
            resolve_canonical_motor_premium_decimal(f, scalar_decisions=sd)
            if prem_explicitly_changed
            else None
        )
        if sync_draft_motor_premium_aliases(f, explicit_prem_dec, allow_zero=prem_explicitly_changed):
            draft.fields = f
            flag_modified(draft, "fields")

    # Clear stale scalar manual_override on benefits when user mutates Box 2 bundles/benefits
    towing_explicitly_edited = any("fields.towing" in p for p in changed_paths)
    if has_benefit_mutation:
        stale_keys: list[str] = []
        if not towing_explicitly_edited:
            stale_keys.extend(["towing", "towing_limit"])
        if not any("fields.llp" in p for p in changed_paths):
            stale_keys.extend(["llp", "llop", "llp_llop"])
        if not any("fields.special_perils" in p for p in changed_paths):
            stale_keys.append("special_perils")
        if not any("fields.extra_addons" in p for p in changed_paths):
            stale_keys.append("extra_addons")
        if not any("fields.included_perils" in p for p in changed_paths):
            stale_keys.append("included_perils")
        stale_changed = False
        stale_sd_changed = False
        for sk in stale_keys:
            node = f.get(sk)
            if isinstance(node, dict) and (
                node.get("status") == "manual_override"
                or str(node.get("source") or "").strip().lower() == "manual"
            ):
                f.pop(sk, None)
                stale_changed = True
            if sk in sd:
                sd.pop(sk, None)
                stale_sd_changed = True
        if stale_changed:
            draft.fields = f
            flag_modified(draft, "fields")
        if stale_sd_changed:
            draft.scalar_decisions = sd
            flag_modified(draft, "scalar_decisions")

    def _sync_covernote_tenure_meta() -> None:
        is_covernote_sess = bool(
            session
            and (
                (tenure.covernote_session_id and session.id == tenure.covernote_session_id)
                or getattr(session, "document_type", None) == "covernote"
            )
        )
        if not is_covernote_sess:
            return
        if any(p in changed_paths for p in ("fields.policy_number", "fields.quotation_reference")):
            ref_val = (
                _extract_field_raw(f, "policy_number")
                or _extract_field_raw(f, "quotation_reference")
                or ""
            )
            clean_pno = str(ref_val).strip() or None
            tenure.policy_number = clean_pno
            session.policy_number = clean_pno
        if any(p in changed_paths for p in ("fields.insurance_company", "fields.insurer_name")):
            new_comp = str(_extract_field_raw(f, "insurance_company") or _extract_field_raw(f, "insurer_name") or "").strip()
            if new_comp:
                session.detected_company = new_comp[:255]
                matched_cid = getattr(draft, "company_id", None)
                if not matched_cid:
                    all_comps = list(db.scalars(select(InsuranceCompany)).all())
                    low_c = new_comp.lower()
                    comp_row = next(
                        (c for c in all_comps if (c.name or "").lower() == low_c or (c.slug or "").lower() == low_c),
                        None,
                    ) or next(
                        (c for c in all_comps if low_c in (c.name or "").lower() or (c.name or "").lower() in low_c),
                        None,
                    )
                    matched_cid = comp_row.id if comp_row else None
                if matched_cid:
                    tenure.winning_company_id = matched_cid
                    if draft.company_id != matched_cid:
                        draft.company_id = matched_cid
        if any(p in changed_paths for p in ("fields.cover_period", "fields.coverage_start_date", "fields.coverage_end_date")):
            if tenure.coverage_start_date:
                session.coverage_start_date = tenure.coverage_start_date
            if tenure.coverage_end_date:
                session.coverage_end_date = tenure.coverage_end_date

        cn_mp = resolve_canonical_motor_premium_decimal(f, scalar_decisions=sd)
        if cn_mp > _ZERO or prem_explicitly_changed:
            from app.domain.motor.discount_calculator import calculate_motor_discount

            cn_disc_bd = calculate_motor_discount(
                cn_mp,
                getattr(tenure, "motor_discount_pct", _ZERO) or _ZERO,
                getattr(tenure, "quotation_discount", _ZERO) or _ZERO,
            )
            tenure.won_premium = cn_disc_bd.net_total_payable(eff_rt, eff_rf)
        tenure.last_activity_at = datetime.now(timezone.utc)

    all_tenure_entries = list(
        db.scalars(select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id)).all()
    )
    if not all_tenure_entries:
        _sync_covernote_tenure_meta()
        return

    cids = {s.concept_id for s in selections if getattr(s, "concept_id", None)}
    concepts_by_id = (
        {c.id: c for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(cids)))).all()}
        if cids
        else {}
    )

    ws_tgt_dec = parse_money_decimal(tenure.windscreen_target) if tenure.windscreen_target else None
    ws_tgt_str = str(ws_tgt_dec) if ws_tgt_dec and ws_tgt_dec > _ZERO else None
    ws_tgt_arg = parse_money_decimal(ws_tgt_str) if ws_tgt_str else None

    for ce in all_tenure_entries:
        if ce.session_id == session.id:
            resolved_cid = resolve_session_company_id(session, ce)
            if resolved_cid and ce.company_id != resolved_cid:
                ce.company_id = resolved_cid
            if any(p in changed_paths for p in ("fields.insurance_company", "fields.insurer_name")):
                new_comp = _extract_field_raw(f, "insurance_company") or _extract_field_raw(f, "insurer_name")
                if new_comp and str(new_comp).strip():
                    ce.company_name = str(new_comp).strip()[:255]

            mp_dec = resolve_canonical_motor_premium_decimal(f, scalar_decisions=sd)
            if mp_dec > _ZERO or prem_explicitly_changed:
                ce.motor_premium = mp_dec

            si_changed = any(
                p in changed_paths for p in ("fields.sum_insured", "fields.coverage_amount")
            )
            si_cleared = is_manual_cleared_field(f, "sum_insured", scalar_decisions=sd) or is_manual_cleared_field(
                f, "coverage_amount", scalar_decisions=sd
            )
            si_raw = _extract_field_raw(f, "sum_insured") or _extract_field_raw(f, "coverage_amount")
            si_dec = _q2(si_raw)
            if si_cleared:
                ce.sum_insured = _ZERO
            elif si_dec > _ZERO or si_changed:
                ce.sum_insured = max(_ZERO, si_dec)

            raw_vt = _extract_field_raw(f, "valuation_type")
            if raw_vt:
                from app.extraction.validators import normalize_valuation_code

                vt_code, is_agreed = normalize_valuation_code(str(raw_vt))
                ce.valuation_type = vt_code
                ce.agreed_value = is_agreed

            ex_changed = any("fields.excess" in p for p in changed_paths)
            raw_ex = _extract_field_raw(f, "excess_amount")
            if raw_ex is None or str(raw_ex).strip() == "":
                raw_ex = _extract_field_raw(f, "excess")
            if raw_ex is not None and str(raw_ex).strip() != "":
                ex_str_clean = str(raw_ex).strip().lower()
                ce.excess = _ZERO if ex_str_clean in _CLEAR_TEXT_TOKENS else _q2(raw_ex)
            elif ex_changed:
                ce.excess = _ZERO

            raw_tow = _extract_field_raw(f, "towing") or _extract_field_raw(f, "towing_limit")
            if towing_explicitly_edited:
                ce.towing_limit = str(raw_tow).strip() if (raw_tow and str(raw_tow).strip()) else "Not Included"
                ce.towing_km = ce.towing_limit

            ws_changed = any("fields.windscreen" in p for p in changed_paths)
            raw_ws = _extract_field_raw(f, "windscreen_sum_insured") or _extract_field_raw(f, "windscreen")
            if raw_ws is not None and str(raw_ws).strip() != "":
                ws_dec = _q2(raw_ws)
                ce.windscreen_sum_insured = ws_dec if ws_dec > _ZERO else None
            elif ws_changed:
                ce.windscreen_sum_insured = None

            if has_benefit_mutation:
                b_sync = _resolve_comparison_benefits(
                    db,
                    session,
                    resolved_cid,
                    f,
                    ws_tgt_arg,
                )
                ws_sync = _q2(b_sync.get("windscreen_sum_insured"))
                ce.windscreen_sum_insured = ws_sync if ws_sync > _ZERO else None
                ce.special_perils = b_sync.get("special_perils")
                ce.llp = b_sync.get("llp")
                ce.llop = b_sync.get("llop")
                ce.llp_llop = b_sync.get("llp_llop")
                if b_sync.get("towing_km") and not towing_explicitly_edited:
                    ce.towing_limit = str(b_sync["towing_km"])
                    ce.towing_km = ce.towing_limit
                ce.extra_addons = dict(b_sync.get("extra_addons") or {})
                flag_modified(ce, "extra_addons")
                ce.selected_bundle = dict(b_sync["selected_bundle"]) if isinstance(b_sync.get("selected_bundle"), dict) else None
                flag_modified(ce, "selected_bundle")

                bet_sels = [s for s in selections if selection_is_betterment(s, concepts_by_id)]
                has_bet_active = any(s.state == "current" for s in bet_sels)
                has_bet_removed = any(s.state == "removed" for s in bet_sels)
                has_bet_manual_active = any(
                    s.state == "current"
                    and isinstance(getattr(s, "evidence_snapshot", None), dict)
                    and (
                        s.evidence_snapshot.get("manually_edited") is True
                        or str(s.evidence_snapshot.get("source") or "").strip().lower() == "manual"
                    )
                    for s in bet_sels
                )
                bet_exceeds_cap = False
                tv = getattr(tenure, "tracked_vehicle", None)
                veh_yom = getattr(tv, "manufacture_year", None) if tv else None
                reg_date = _extract_field_raw(f, "registration_date") or _extract_field_raw(f, "reg_date")
                quote_year = tenure.coverage_start_date.year if tenure.coverage_start_date else datetime.now(timezone.utc).year
                comp_obj = db.get(InsuranceCompany, ce.company_id) if ce.company_id else None
                cov_type_sync = getattr(tenure, "coverage_type", None) or _extract_field_raw(f, "coverage_type")
                vtype_sync = str(_extract_field_raw(f, "vehicle_type") or getattr(tv, "vehicle_type", "") or "").lower()
                prod_sync = str(_extract_field_raw(f, "product_name") or "").lower()
                is_comm_moto_sync = any(
                    tok in f"{prod_sync} {vtype_sync}"
                    for tok in (
                        "motorcycle", "motor cycle", "motosikal", "bike", "lorry", "truck",
                        "commercial", "goods vehicle", "haulage", "trailer", "concrete mixer",
                        "bus", "c permit", "a permit", "evcommercial", "evmotorcycle", "companymotorcycle",
                    )
                )

                from app.domain.betterment_engine import (
                    evaluate_betterment_catalog_eligibility,
                    resolve_quote_inception_date,
                    resolve_vehicle_age_years,
                )
                from app.services.marketing_comparison.company_rules import resolve_company_betterment_policy

                eff_start = resolve_quote_inception_date(
                    session=session,
                    draft_fields=f,
                    tenure=tenure,
                )
                quote_year = eff_start.year if eff_start else datetime.now(timezone.utc).year
                eff_age = resolve_vehicle_age_years(
                    registration_date=reg_date,
                    yom=veh_yom,
                    inception_date=eff_start,
                    quote_year=quote_year,
                )
                bet_pol = resolve_company_betterment_policy(
                    company_name=getattr(comp_obj, "name", None) if comp_obj else ce.company_name,
                    company_obj=comp_obj,
                )
                max_waive_y = int(bet_pol.get("max_waiver_years", 10))
                bet_exceeds_cap = bool(eff_age is not None and max_waive_y > 0 and eff_age > max_waive_y)
                bet_ctx = evaluate_betterment_catalog_eligibility(
                    eff_age,
                    company_name=getattr(comp_obj, "name", None) if comp_obj else ce.company_name,
                    company_obj=comp_obj,
                    coverage_type=cov_type_sync,
                    is_commercial_or_moto=is_comm_moto_sync,
                )
                placement_sync = str(bet_ctx.get("placement") or "")

                if placement_sync == "box1_free" and not has_bet_removed:
                    ce.waiver_betterment = True
                    ce.betterment_rate = None
                    ce.betterment_display = "Yes"
                elif placement_sync == "hidden" and not has_bet_manual_active:
                    w_hid, _, b_disp = evaluate_betterment_rules(
                        yom=veh_yom,
                        quote_year=quote_year,
                        company_name=getattr(comp_obj, "name", None) if comp_obj else ce.company_name,
                        has_betterment_peril=False,
                        is_comprehensive_private=not is_comm_moto_sync,
                        registration_date=reg_date,
                        coverage_start_date=eff_start,
                        coverage_type=cov_type_sync,
                        company_obj=comp_obj,
                    )
                    ce.waiver_betterment = w_hid
                    ce.betterment_rate = None
                    ce.betterment_display = b_disp
                elif bet_sels or placement_sync == "box2_optional":
                    _, _, b_disp = evaluate_betterment_rules(
                        yom=veh_yom,
                        quote_year=quote_year,
                        company_name=getattr(comp_obj, "name", None) if comp_obj else ce.company_name,
                        has_betterment_peril=has_bet_active,
                        is_comprehensive_private=not is_comm_moto_sync,
                        registration_date=reg_date,
                        coverage_start_date=eff_start,
                        coverage_type=cov_type_sync,
                        company_obj=comp_obj,
                    )
                    ce.waiver_betterment = has_bet_active
                    ce.betterment_rate = None
                    ce.betterment_display = "Yes" if has_bet_active else b_disp

                for clr_key in ("windscreen_sum_insured", "special_perils", "llp", "llop", "llp_llop", "towing_limit", "motor_premium", "extra_addons", "selected_bundle"):
                    record_manual_overrides(ce, clear_field=clr_key)
                if has_bet_active and bet_exceeds_cap:
                    record_manual_overrides(ce, edited_fields=("waiver_betterment",))
                else:
                    record_manual_overrides(ce, clear_field="waiver_betterment")
            elif changed_paths:
                if any("fields.premium" in p for p in changed_paths):
                    record_manual_overrides(ce, clear_field="motor_premium")
                if any("fields.sum_insured" in p or "fields.coverage_amount" in p for p in changed_paths):
                    record_manual_overrides(ce, clear_field="sum_insured")
                if any("fields.valuation_type" in p for p in changed_paths):
                    record_manual_overrides(ce, clear_field="valuation_type")
                    record_manual_overrides(ce, clear_field="agreed_value")
                if any("fields.excess" in p for p in changed_paths):
                    record_manual_overrides(ce, clear_field="excess")
                if towing_explicitly_edited:
                    record_manual_overrides(ce, clear_field="towing_limit")

            cur_si_dec = _q2(ce.sum_insured)
            cur_mp_dec = _q2(ce.motor_premium)
            if cur_si_dec > _ZERO and cur_mp_dec > _ZERO:
                ce.rate_percentage = ((cur_mp_dec / cur_si_dec) * _HUNDRED).quantize(_RATE_QUANT, rounding=ROUND_HALF_UP)
            else:
                ce.rate_percentage = None

            ce.version = (ce.version or 1) + 1

        ce.road_tax = eff_rt
        ce.runner_fee = eff_rf
        ce.include_road_tax = tenure.include_road_tax is not False
        ce.include_runner_fee = tenure.include_runner_fee is not False
        ce.total_payable = (_q2(ce.motor_premium) + eff_rt + eff_rf).quantize(_CENT, rounding=ROUND_HALF_UP)
        if tenure.covernote_session_id and ce.session_id == tenure.covernote_session_id:
            tenure.won_premium = ce.total_payable

    _sync_covernote_tenure_meta()

    rank_comparison_entries(
        all_tenure_entries,
        explicit_winning_company_id=tenure.winning_company_id,
        explicit_winning_ref=tenure.winning_quotation_ref,
        auto_recommend_rank1=False,
    )
