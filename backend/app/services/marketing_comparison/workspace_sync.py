"""Two-way Comparison <-> Quotation Workspace synchronization helpers.

Shared cleanly by both `patch_comparison_entry` (inline comparison card edits),
`save_comparison_entry` (modal edits), and Cover Note updates so scalar fields,
DraftBenefitSelections, and idempotent `applied_to_premium` deltas stay 1:1.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.domain.benefit_pricing import (
    parse_money_decimal,
    selection_applied_to_premium,
    stamp_applied_to_premium,
)
from app.models.tables import (
    BenefitConcept,
    CatalogOffering,
    DraftBenefitSelection,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    new_id,
)
from app.services.marketing_comparison.special_perils import is_special_perils_value_included


_CONCEPT_MATCHERS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "windscreen": (
        ("windscreen", "windscreen-protection", "windscreen-coverage"),
        ("windscreen", "w/screen", "cermin"),
    ),
    "special-perils": (
        ("special-perils", "special_perils", "flood"),
        ("special peril", "flood", "banjir", "peril khas", "convulsions"),
    ),
    "llp": (
        ("legal-liability-to-passengers", "lltp"),
        ("legal liability to passenger", "liability to passenger", "lltp"),
    ),
    "llop": (
        ("legal-liability-of-passengers", "llop", "llna"),
        ("legal liability of passenger", "liability of passenger", "llop", "negligent act", "llna"),
    ),
    "llp_llop": (
        ("legal-liability-to-passengers", "legal-liability-of-passengers", "llp", "llop"),
        ("legal liability to passenger", "legal liability of passenger", "llp", "llop", "lltp"),
    ),
    "towing": (
        ("towing", "emergency-towing", "towing-assistance"),
        ("emergency towing", "unlimited towing", "roadside assistance", "towing"),
    ),
    "betterment": (
        ("betterment", "waiver-of-betterment", "waiver-betterment", "betterment-protection"),
        ("betterment",),
    ),
    "ehailing": (
        ("ehailing", "e-hailing", "e-hailing-extension", "private-hire-car-e-hailing"),
        ("e-hailing", "ehailing", "e hailing", "private hire car"),
    ),
    "srcc": (
        ("strike-riot-civil-commotion", "srcc"),
        ("strike, riot", "strike riot", "civil commotion", "srcc"),
    ),
    "child_seat": (
        ("child-car-seat", "child-seat", "child-safety-seat"),
        ("child car seat", "child safety seat"),
    ),
    "respray": (
        ("repaint-spray-paint", "full-respray", "spray-paint", "respray"),
        ("full respray", "respray", "spray paint", "repaint"),
    ),
    "ev_battery": (
        ("ev-battery-depletion-towing", "ev-battery", "battery-coverage"),
        ("ev battery", "battery depletion", "out of charge"),
    ),
    "ev_other": (
        (
            "ev-home-wall-charger",
            "ev-wall-charger",
            "ev-charger-liability",
            "ev-home-charger-liability",
            "ev-charging-cable",
            "ev-charging-bodily-injury",
            "ev-home-content-fire",
            "lonpac-ev-smart-pack",
        ),
        ("wall charger", "ev wall charger", "charger liability", "ev smart pack"),
    ),
    "cart": (
        ("repair-allowance", "cart", "compensation-for-assessed-repair-time", "loss-of-use"),
        ("assessed repair time", "cart", "loss of use"),
    ),
    "key_care": (
        ("key-replacement", "key-care", "key_care", "key-care-replacement"),
        ("key care", "key replacement", "replacement of key"),
    ),
    "accessories": (
        ("vehicle-accessories", "accessories", "non-factory-accessories"),
        ("vehicle accessories", "non-standard accessories", "accessories cover"),
    ),
    "telematics": (
        ("payd-telematics", "telematics", "drive-less-save-more", "pay-as-you-drive"),
        ("drive-less save-more", "drive less save more", "pay as you drive", "telematics"),
    ),
}


def _selection_matches_domain(
    sel: DraftBenefitSelection,
    concepts_by_id: dict[str, BenefitConcept],
    domain_key: str,
) -> bool:
    c_keys, keywords = _CONCEPT_MATCHERS[domain_key]
    concept = concepts_by_id.get(sel.concept_id) if sel.concept_id else None
    c_key = (concept.concept_key or "").strip().lower() if concept else ""
    s_key = (sel.selection_key or "").strip().lower()
    lbl = (sel.label_override or (concept.label if concept else "") or "").strip().lower()
    if domain_key == "llp":
        combined = f"{c_key} {s_key} {lbl}"
        if any(neg in combined for neg in ("legal-liability-of-passengers", "of passenger", "llop", "negligent act", "llna")):
            return False
    if c_key and c_key in c_keys:
        return True
    if any(ck in s_key for ck in c_keys):
        return True
    if domain_key == "llp" and re.search(r"\bllp\b", re.sub(r"\bllp\s+for\s+negligent\s+acts?\b", " ", lbl)):
        return True
    return any(kw in lbl for kw in keywords)


def _find_concept_and_offering(
    db: Session,
    draft: QuotationDraft,
    candidate_keys: tuple[str, ...],
) -> tuple[BenefitConcept | None, CatalogOffering | None]:
    concepts = list(
        db.scalars(
            select(BenefitConcept).where(BenefitConcept.concept_key.in_(list(candidate_keys)))
        ).all()
    )
    concept = next(
        (c for ck in candidate_keys for c in concepts if (c.concept_key or "").lower() == ck),
        concepts[0] if concepts else None,
    )
    offering = None
    if concept and draft.catalog_revision_id:
        offering = db.scalar(
            select(CatalogOffering).where(
                CatalogOffering.catalog_revision_id == draft.catalog_revision_id,
                CatalogOffering.concept_id == concept.id,
            )
        )
    return concept, offering


def _deactivate_domain_selections(
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    domain_key: str,
    user_id: str | None,
) -> Decimal:
    """Deactivate active selections for a domain and return any applied RM amount removed."""
    removed_applied = Decimal("0.00")
    for sel in selections:
        if sel.state != "current":
            continue
        if not _selection_matches_domain(sel, concepts_by_id, domain_key):
            continue
        applied = selection_applied_to_premium(sel)
        if applied > Decimal("0.00"):
            removed_applied += applied
        sel.state = "available_addon" if sel.item_kind == "catalog" else "removed"
        sel.superseded_by_id = None
        if user_id:
            sel.selected_by = user_id
        stamp_applied_to_premium(sel, Decimal("0.00"))
    return removed_applied


def _activate_domain_selection(
    db: Session,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    domain_key: str,
    candidate_keys: tuple[str, ...],
    default_label: str,
    typed_value: dict[str, Any] | None,
    user_id: str | None,
) -> None:
    """Ensure exactly one current DraftBenefitSelection exists for this domain."""
    matching = [s for s in selections if _selection_matches_domain(s, concepts_by_id, domain_key)]
    target = next((s for s in matching if s.state == "current"), None) or (matching[0] if matching else None)

    if target is not None:
        # Resolve any other active row on same concept to keep unique index safe
        if target.concept_id:
            for other in selections:
                if other.id != target.id and other.concept_id == target.concept_id and other.state == "current":
                    other.state = "superseded"
                    other.superseded_by_id = target.id
                    stamp_applied_to_premium(other, Decimal("0.00"))
        target.state = "current"
        target.superseded_by_id = None
        if target.item_kind == "custom" and not target.label_override:
            target.label_override = default_label
        if domain_key == "towing" and typed_value is not None:
            new_disp = str(typed_value.get("display_text") or "").lower()
            cur_lbl_low = str(target.label_override or "").lower()
            if "unlimited" in cur_lbl_low and "unlimited" not in new_disp:
                target.label_override = default_label
        if typed_value is not None:
            curr_tv = dict(target.typed_value_override or {})
            desc = curr_tv.get("description")
            next_tv = dict(typed_value)
            if desc and "description" not in next_tv:
                next_tv["description"] = desc
            target.typed_value_override = next_tv
        if selection_applied_to_premium(target) == Decimal("0.00"):
            target.cost_status = target.cost_status if target.cost_status in {"included", "foc"} else "included"
            stamp_applied_to_premium(target, Decimal("0.00"))
        if user_id:
            target.selected_by = user_id
        return

    concept, offering = _find_concept_and_offering(db, draft, candidate_keys)
    resolved_item_kind = "catalog" if offering else "custom"
    target_key = (f"catalog:{offering.offering_key}" if offering else f"comparison:{domain_key}")[:160]
    resolved_label = (
        (offering.label_override if offering and offering.label_override else None)
        or (default_label if resolved_item_kind == "custom" else None)
    )

    # Reuse any existing DraftBenefitSelection matching target_key or offering to satisfy uq_draft_benefit_selection_key
    existing_by_key = next((s for s in selections if (s.selection_key or "") == target_key), None)
    if existing_by_key is None and offering is not None:
        existing_by_key = next((s for s in selections if s.catalog_offering_id == offering.id), None)
    if existing_by_key is not None:
        if existing_by_key.concept_id:
            for other in selections:
                if other.id != existing_by_key.id and other.concept_id == existing_by_key.concept_id and other.state == "current":
                    other.state = "superseded"
                    other.superseded_by_id = existing_by_key.id
                    stamp_applied_to_premium(other, Decimal("0.00"))
        existing_by_key.state = "current"
        existing_by_key.superseded_by_id = None
        existing_by_key.cost_status = "included"
        if existing_by_key.item_kind == "custom" and not existing_by_key.label_override:
            existing_by_key.label_override = resolved_label or default_label
        if domain_key == "towing" and typed_value is not None:
            new_disp = str(typed_value.get("display_text") or "").lower()
            cur_lbl_low = str(existing_by_key.label_override or "").lower()
            if "unlimited" in cur_lbl_low and "unlimited" not in new_disp:
                existing_by_key.label_override = resolved_label or default_label
        if typed_value is not None:
            curr_tv = dict(existing_by_key.typed_value_override or {})
            next_tv = dict(typed_value)
            if curr_tv.get("description") and "description" not in next_tv:
                next_tv["description"] = curr_tv["description"]
            existing_by_key.typed_value_override = next_tv
        stamp_applied_to_premium(existing_by_key, Decimal("0.00"))
        if user_id:
            existing_by_key.selected_by = user_id
        return

    # Supersede any current row on target.concept_id if present
    if concept:
        for other in selections:
            if other.concept_id == concept.id and other.state == "current":
                other.state = "superseded"
                stamp_applied_to_premium(other, Decimal("0.00"))

    new_sel = DraftBenefitSelection(
        id=new_id(),
        draft_id=draft.id,
        selection_key=target_key,
        catalog_offering_id=offering.id if offering else None,
        concept_id=concept.id if concept else None,
        item_kind=resolved_item_kind,
        state="current",
        cost_status="included",
        label_override=resolved_label,
        typed_value_override=typed_value,
        evidence_snapshot={"source": "comparison_sync", "applied_to_premium": "0.00"},
        sort_order=int(offering.sort_order or 0) if offering else 60,
        selected_by=user_id,
    )
    db.add(new_sel)
    selections.append(new_sel)


def _find_extra_addon_selection(
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    addon_key: str,
    candidate_keys: tuple[str, ...],
    offering: CatalogOffering | None = None,
) -> list[DraftBenefitSelection]:
    matches: list[DraftBenefitSelection] = []
    comp_skey = f"comparison:{addon_key}"[:160]
    c_key_set = set(candidate_keys)
    for sel in selections:
        c = concepts_by_id.get(sel.concept_id) if sel.concept_id else None
        ck = (getattr(c, "concept_key", "") or "").strip().lower()
        skey = (sel.selection_key or "").strip().lower()
        ev = sel.evidence_snapshot if isinstance(sel.evidence_snapshot, dict) else {}
        if skey == comp_skey or ev.get("custom_addon_key") == addon_key:
            matches.append(sel)
            continue
        if offering is not None and sel.catalog_offering_id == offering.id:
            matches.append(sel)
            continue
        if ck and ck in c_key_set:
            matches.append(sel)
            continue
        if addon_key in _CONCEPT_MATCHERS and _selection_matches_domain(sel, concepts_by_id, addon_key):
            matches.append(sel)
    return matches


def _activate_extra_addon_selection(
    db: Session,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    addon_key: str,
    addon_label: str,
    user_id: str | None,
) -> None:
    """Activate a Comparison extra/custom add-on into Quotation Box 2 with zero double-added RM."""
    from app.services.marketing_comparison.dynamic_addons import addon_concept_keys_for_key

    candidate_keys = addon_concept_keys_for_key(addon_key)
    concept, offering = (
        _find_concept_and_offering(db, draft, candidate_keys)
        if candidate_keys
        else (None, None)
    )
    if concept and concept.id not in concepts_by_id:
        concepts_by_id[concept.id] = concept

    matching = _find_extra_addon_selection(selections, concepts_by_id, addon_key, candidate_keys, offering=offering)
    target = next((s for s in matching if s.state == "current"), None) or (matching[0] if matching else None)

    has_opt_price = bool(offering and parse_money_decimal(getattr(offering, "optional_price", None)) > Decimal("0.00"))
    zero_price_guard = {"amount": "0.00", "currency": "MYR"}

    if target is not None:
        if target.concept_id:
            for other in selections:
                if other.id != target.id and other.concept_id == target.concept_id and other.state == "current":
                    other.state = "superseded"
                    other.superseded_by_id = target.id
                    stamp_applied_to_premium(other, Decimal("0.00"))
        target.state = "current"
        target.superseded_by_id = None
        target.cost_status = "paid"
        if selection_applied_to_premium(target) == Decimal("0.00") and target.price is None and has_opt_price:
            target.price = zero_price_guard
        if target.item_kind == "custom" and not target.label_override:
            target.label_override = addon_label
        ev = dict(target.evidence_snapshot or {}) if isinstance(target.evidence_snapshot, dict) else {}
        ev.setdefault("source", "comparison_sync")
        ev["applied_to_premium"] = f"{selection_applied_to_premium(target):.2f}"
        if target.item_kind == "custom":
            ev["custom_addon_key"] = addon_key
            has_desc = bool((target.typed_value_override or {}).get("description"))
            if not has_desc:
                ev["needs_visual_setup"] = True
        target.evidence_snapshot = ev
        flag_modified(target, "evidence_snapshot")
        if user_id:
            target.selected_by = user_id
        return

    resolved_item_kind = "catalog" if offering else "custom"
    target_key = (f"catalog:{offering.offering_key}" if offering else f"comparison:{addon_key}")[:160]
    resolved_label = (
        (offering.label_override if offering and offering.label_override else None)
        or (addon_label if resolved_item_kind == "custom" else None)
    )

    existing_by_key = next((s for s in selections if (s.selection_key or "") == target_key), None)
    if existing_by_key is None and offering is not None:
        existing_by_key = next((s for s in selections if s.catalog_offering_id == offering.id), None)
    if existing_by_key is not None:
        if existing_by_key.concept_id:
            for other in selections:
                if other.id != existing_by_key.id and other.concept_id == existing_by_key.concept_id and other.state == "current":
                    other.state = "superseded"
                    other.superseded_by_id = existing_by_key.id
                    stamp_applied_to_premium(other, Decimal("0.00"))
        existing_by_key.state = "current"
        existing_by_key.superseded_by_id = None
        existing_by_key.cost_status = "paid"
        existing_by_key.price = zero_price_guard if has_opt_price else None
        if existing_by_key.item_kind == "custom" and not existing_by_key.label_override:
            existing_by_key.label_override = resolved_label or addon_label
        ev = dict(existing_by_key.evidence_snapshot or {}) if isinstance(existing_by_key.evidence_snapshot, dict) else {}
        ev["source"] = "comparison_sync"
        ev["applied_to_premium"] = "0.00"
        if existing_by_key.item_kind == "custom":
            ev["custom_addon_key"] = addon_key
            if not (existing_by_key.typed_value_override or {}).get("description"):
                ev["needs_visual_setup"] = True
        existing_by_key.evidence_snapshot = ev
        flag_modified(existing_by_key, "evidence_snapshot")
        if user_id:
            existing_by_key.selected_by = user_id
        return

    if concept:
        for other in selections:
            if other.concept_id == concept.id and other.state == "current":
                other.state = "superseded"
                stamp_applied_to_premium(other, Decimal("0.00"))

    ev_new: dict[str, Any] = {"source": "comparison_sync", "applied_to_premium": "0.00"}
    if resolved_item_kind == "custom":
        ev_new["needs_visual_setup"] = True
        ev_new["custom_addon_key"] = addon_key

    new_sel = DraftBenefitSelection(
        id=new_id(),
        draft_id=draft.id,
        selection_key=target_key,
        catalog_offering_id=offering.id if offering else None,
        concept_id=concept.id if concept else None,
        item_kind=resolved_item_kind,
        state="current",
        cost_status="paid",
        price=zero_price_guard if has_opt_price else None,
        label_override=resolved_label,
        typed_value_override=None,
        evidence_snapshot=ev_new,
        sort_order=int(offering.sort_order or 0) if offering else 65,
        selected_by=user_id,
    )
    db.add(new_sel)
    selections.append(new_sel)


def _deactivate_extra_addon_selection(
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, BenefitConcept],
    addon_key: str,
    user_id: str | None,
) -> Decimal:
    from app.services.marketing_comparison.dynamic_addons import addon_concept_keys_for_key

    candidate_keys = addon_concept_keys_for_key(addon_key)
    matches = _find_extra_addon_selection(selections, concepts_by_id, addon_key, candidate_keys)
    removed_applied = Decimal("0.00")
    for sel in matches:
        if sel.state != "current":
            continue
        applied = selection_applied_to_premium(sel)
        if applied > Decimal("0.00"):
            removed_applied += applied
        sel.state = "available_addon" if sel.item_kind == "catalog" else "removed"
        sel.superseded_by_id = None
        if user_id:
            sel.selected_by = user_id
        stamp_applied_to_premium(sel, Decimal("0.00"))
    return removed_applied


def sync_session_draft_from_comparison(
    db: Session,
    tenure: InsuranceTenure | None,
    session_id: str | None,
    *,
    edited_fields: Sequence[str],
    field_values: dict[str, Any],
    explicit_motor_premium: bool = False,
    user_id: str | None = None,
) -> Decimal:
    """Sync scalar fields and DraftBenefitSelections from Comparison back into QuotationDraft.

    Returns any subtracted RM amount (negative Decimal) when removing a priced
    benefit on Comparison when `explicit_motor_premium` is False so callers can
    deduct that same RM cost from `entry.motor_premium` and `draft.fields.premium`.
    """
    if not session_id or not edited_fields:
        return Decimal("0.00")
    s_obj = db.get(SessionModel, session_id)
    if not s_obj or not s_obj.draft:
        return Decimal("0.00")

    draft = s_obj.draft
    d_fields = dict(draft.fields or {})
    d_decisions = dict(draft.scalar_decisions or {})
    now_iso = datetime.now(timezone.utc).isoformat()
    edited_set = set(edited_fields)

    def _set_manual_field(key: str, value: str) -> None:
        prev = d_fields.get(key) if isinstance(d_fields.get(key), dict) else {}
        d_fields[key] = {**prev, "value": value, "status": "manual_override"}

    def _set_decision(key: str, value: str) -> None:
        d_decisions[key] = {
            "decision": "edit",
            "value": value,
            "decided_by": user_id,
            "decided_at": now_iso,
        }

    # 1. Selection & Benefit Synchronization + applied_to_premium removal deltas
    removed_applied_total = Decimal("0.00")
    benefit_sync_keys = {
        "windscreen_sum_insured",
        "special_perils",
        "llp",
        "llop",
        "llp_llop",
        "towing_limit",
        "towing_km",
        "waiver_betterment",
        "extra_addons",
        "selected_bundle",
        "included_perils",
    }
    if edited_set.intersection(benefit_sync_keys):
        selections = list(
            db.scalars(select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id)).all()
        )
        concept_ids = {s.concept_id for s in selections if s.concept_id}
        concepts_by_id = (
            {c.id: c for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(concept_ids)))).all()}
            if concept_ids
            else {}
        )

        if "windscreen_sum_insured" in edited_set:
            ws_dec = parse_money_decimal(field_values.get("windscreen_sum_insured")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if ws_dec > Decimal("0.00"):
                ws_str = f"{ws_dec:,.2f}"
                _activate_domain_selection(
                    db,
                    draft,
                    selections,
                    concepts_by_id,
                    "windscreen",
                    ("windscreen", "windscreen-protection"),
                    "Windscreen Coverage",
                    {"type": "money", "value": f"{ws_dec:.2f}", "currency": "MYR", "display_text": f"RM {ws_str}", "semantic_role": "limit"},
                    user_id,
                )
            else:
                removed_applied_total += _deactivate_domain_selections(selections, concepts_by_id, "windscreen", user_id)

        if "special_perils" in edited_set:
            sp_raw = field_values.get("special_perils")
            if is_special_perils_value_included(sp_raw):
                _activate_domain_selection(
                    db,
                    draft,
                    selections,
                    concepts_by_id,
                    "special-perils",
                    ("special-perils", "special_perils"),
                    "Special Perils",
                    {"type": "boolean", "value": True, "display_text": "Included"},
                    user_id,
                )
            else:
                removed_applied_total += _deactivate_domain_selections(selections, concepts_by_id, "special-perils", user_id)

        if "llp" in edited_set:
            llp_raw = field_values.get("llp")
            if is_special_perils_value_included(llp_raw):
                _activate_domain_selection(
                    db,
                    draft,
                    selections,
                    concepts_by_id,
                    "llp",
                    ("legal-liability-to-passengers",),
                    "Legal Liability to Passengers",
                    {"type": "boolean", "value": True, "display_text": str(llp_raw or "Included")},
                    user_id,
                )
            else:
                removed_applied_total += _deactivate_domain_selections(selections, concepts_by_id, "llp", user_id)

        if "llop" in edited_set:
            llop_raw = field_values.get("llop")
            if is_special_perils_value_included(llop_raw):
                _activate_domain_selection(
                    db,
                    draft,
                    selections,
                    concepts_by_id,
                    "llop",
                    ("legal-liability-of-passengers",),
                    "Legal Liability of Passengers",
                    {"type": "boolean", "value": True, "display_text": str(llop_raw or "Included")},
                    user_id,
                )
            else:
                removed_applied_total += _deactivate_domain_selections(selections, concepts_by_id, "llop", user_id)

        if "llp_llop" in edited_set and "llp" not in edited_set and "llop" not in edited_set:
            llp_raw = field_values.get("llp_llop")
            if is_special_perils_value_included(llp_raw):
                _activate_domain_selection(
                    db,
                    draft,
                    selections,
                    concepts_by_id,
                    "llp_llop",
                    ("legal-liability-to-passengers", "legal-liability-of-passengers"),
                    "Legal Liability to Passengers",
                    {"type": "boolean", "value": True, "display_text": str(llp_raw or "Included")},
                    user_id,
                )
            else:
                removed_applied_total += _deactivate_domain_selections(selections, concepts_by_id, "llp_llop", user_id)

        if "towing_limit" in edited_set or "towing_km" in edited_set:
            from app.domain.quote_sync_engine import sync_towing_and_insurer_bundle_to_draft

            tow_raw = str(field_values.get("towing_limit") or field_values.get("towing_km") or "").strip()
            removed_applied_total += sync_towing_and_insurer_bundle_to_draft(
                db,
                s_obj,
                draft,
                selections,
                concepts_by_id,
                tow_raw,
                user_id,
                activate_domain_fn=_activate_domain_selection,
                deactivate_domain_fn=_deactivate_domain_selections,
            )

        if "waiver_betterment" in edited_set:
            from app.domain.betterment_engine import resolve_draft_betterment_policy_context

            bet_ctx = resolve_draft_betterment_policy_context(db, draft)
            bet_placement = str((bet_ctx or {}).get("placement") or "")
            if bool(field_values.get("waiver_betterment")):
                _activate_domain_selection(
                    db,
                    draft,
                    selections,
                    concepts_by_id,
                    "betterment",
                    ("betterment", "waiver-of-betterment", "betterment-protection"),
                    "Waiver of Betterment",
                    None,
                    user_id,
                )
                for sel in selections:
                    if sel.state == "current" and _selection_matches_domain(sel, concepts_by_id, "betterment"):
                        if bet_placement == "box2_optional":
                            sel.cost_status = "paid"
                        elif bet_placement == "box1_free":
                            sel.cost_status = "included"
            else:
                if bet_placement == "box2_optional":
                    for sel in selections:
                        if sel.state == "current" and _selection_matches_domain(sel, concepts_by_id, "betterment"):
                            removed_applied_total += selection_applied_to_premium(sel)
                            sel.state = "available_addon"
                            sel.superseded_by_id = None
                            sel.cost_status = "paid"
                            stamp_applied_to_premium(sel, Decimal("0.00"))
                else:
                    removed_applied_total += _deactivate_domain_selections(selections, concepts_by_id, "betterment", user_id)

        if "selected_bundle" in edited_set:
            from app.domain.quote_sync_engine import sync_selected_bundle_to_draft

            b_removed, _ = sync_selected_bundle_to_draft(
                db,
                s_obj,
                draft,
                selections,
                concepts_by_id,
                field_values.get("selected_bundle"),
                user_id,
            )
            removed_applied_total += b_removed

        if "extra_addons" in edited_set and isinstance(field_values.get("extra_addons"), dict):
            from app.services.marketing_comparison.dynamic_addons import (
                DYNAMIC_ADDON_BY_KEY,
                normalize_addon_key,
                normalize_dynamic_addon_flag,
            )

            label_hints: dict[str, str] = {}
            if tenure and isinstance(getattr(tenure, "comparison_addon_config", None), dict):
                for ca in tenure.comparison_addon_config.get("custom_addons") or []:
                    if isinstance(ca, dict) and ca.get("key") and ca.get("label"):
                        label_hints[normalize_addon_key(ca["key"])] = str(ca["label"]).strip()
            if isinstance(field_values.get("extra_addon_labels"), dict):
                for lk, lv in field_values["extra_addon_labels"].items():
                    nlk = normalize_addon_key(str(lk))
                    if nlk and lv:
                        label_hints[nlk] = str(lv).strip()

            for addon_k, addon_v in field_values["extra_addons"].items():
                nk = normalize_addon_key(str(addon_k or ""))
                if not nk:
                    continue
                if normalize_dynamic_addon_flag(addon_v) == "Yes":
                    default_lbl = (
                        label_hints.get(nk)
                        or (DYNAMIC_ADDON_BY_KEY[nk]["default_title"] if nk in DYNAMIC_ADDON_BY_KEY else None)
                        or nk.replace("custom:", "").replace("_", " ").replace("-", " ").title()
                    )
                    _activate_extra_addon_selection(
                        db,
                        draft,
                        selections,
                        concepts_by_id,
                        nk,
                        default_lbl,
                        user_id,
                    )
                else:
                    removed_applied_total += _deactivate_extra_addon_selection(
                        selections,
                        concepts_by_id,
                        nk,
                        user_id,
                    )

        if explicit_motor_premium:
            for sel in selections:
                if sel.state == "current" and any(_selection_matches_domain(sel, concepts_by_id, dk) for dk in _CONCEPT_MATCHERS):
                    stamp_applied_to_premium(sel)

    # 2. Scalar Field Sync
    if "company_name" in edited_set and field_values.get("company_name"):
        comp_val = str(field_values["company_name"]).strip()
        _set_manual_field("insurance_company", comp_val)
        _set_manual_field("insurer_name", comp_val)
        s_obj.detected_company = comp_val

    if "coverage_type" in edited_set and field_values.get("coverage_type"):
        _set_manual_field("coverage_type", str(field_values["coverage_type"]).strip())

    if "ncd_percent" in edited_set and field_values.get("ncd_percent") is not None:
        _set_manual_field("ncd_percent", str(field_values["ncd_percent"]).strip())

    if "cover_period" in edited_set and field_values.get("cover_period"):
        _set_manual_field("cover_period", str(field_values["cover_period"]).strip())

    if "sum_insured" in edited_set and field_values.get("sum_insured") is not None:
        si_dec = parse_money_decimal(field_values.get("sum_insured")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        si_str = f"{si_dec:.2f}"
        _set_manual_field("sum_insured", si_str)
        _set_manual_field("coverage_amount", si_str)
        _set_decision("sum_insured", si_str)
        # Clear stale numeric market_value / agreed_value amounts without wiping boolean Yes/No flags
        for stale_k in ("market_value", "agreed_value"):
            stale_node = d_fields.get(stale_k)
            stale_val = stale_node.get("value") if isinstance(stale_node, dict) else stale_node
            if stale_val is not None and not isinstance(stale_val, bool):
                stale_s = str(stale_val).strip()
                if stale_s and re.fullmatch(r"(?:RM|MYR)?\s*[\d,]+(?:\.\d{1,2})?", stale_s, re.IGNORECASE):
                    d_fields.pop(stale_k, None)

    if "agreed_value" in edited_set or "valuation_type" in edited_set:
        from app.extraction.validators import normalize_valuation_code

        vt_code, _is_agreed = normalize_valuation_code(
            str(field_values.get("valuation_type")) if field_values.get("valuation_type") is not None else None,
            bool(field_values.get("agreed_value")) if field_values.get("agreed_value") is not None else None,
        )
        vt_str = (
            "Agreed Value"
            if vt_code == "agreed_value"
            else "Not Applicable"
            if vt_code == "not_applicable"
            else "Market Value"
        )
        _set_manual_field("valuation_type", vt_str)
        _set_decision("valuation_type", vt_str)
        if vt_code != "agreed_value" and "agreed_value" in d_fields:
            cur_av = d_fields["agreed_value"]
            raw_av = cur_av.get("value") if isinstance(cur_av, dict) else cur_av
            if isinstance(raw_av, bool) or str(raw_av or "").strip().lower() in {"yes", "true", "1", "agreed", "agreed value"}:
                _set_manual_field("agreed_value", "No")

    if "towing_limit" in edited_set or "towing_km" in edited_set:
        tow_val = str(field_values.get("towing_limit") or field_values.get("towing_km") or "")
        _set_manual_field("towing", tow_val)
        _set_manual_field("towing_limit", tow_val)

    if "special_perils" in edited_set:
        sp_out = str(field_values.get("special_perils") or "Not Included")
        _set_manual_field("special_perils", sp_out)

    if "llp" in edited_set:
        llp_out = str(field_values.get("llp") or "Not Included")
        _set_manual_field("llp", llp_out)

    if "llop" in edited_set:
        llop_out = str(field_values.get("llop") or "Not Included")
        _set_manual_field("llop", llop_out)

    if "llp" in edited_set or "llop" in edited_set:
        cur_llp_v = field_values.get("llp") if "llp" in edited_set else (d_fields.get("llp", {}).get("value") if isinstance(d_fields.get("llp"), dict) else d_fields.get("llp"))
        cur_llop_v = field_values.get("llop") if "llop" in edited_set else (d_fields.get("llop", {}).get("value") if isinstance(d_fields.get("llop"), dict) else d_fields.get("llop"))
        derived_comb = "Included" if (is_special_perils_value_included(cur_llp_v) or is_special_perils_value_included(cur_llop_v)) else "Not Included"
        _set_manual_field("llp_llop", derived_comb)
    elif "llp_llop" in edited_set:
        llp_out = str(field_values.get("llp_llop") or "Not Included")
        _set_manual_field("llp_llop", llp_out)

    if "waiver_betterment" in edited_set:
        b_mode_sync = str(field_values.get("betterment_mode") or "").strip().lower()
        b_disp_sync = str(field_values.get("betterment_display") or "").strip()
        if field_values.get("waiver_betterment"):
            _set_manual_field("waiver_of_betterment", "Included")
        elif b_mode_sync in ("na", "not_applicable", "not applicable") or b_disp_sync.lower() in ("not applicable", "n/a"):
            _set_manual_field("waiver_of_betterment", "Not Applicable")
        elif b_mode_sync in ("no", "none", "copay") or (b_disp_sync == "No" and field_values.get("betterment_rate") is None):
            _set_manual_field("waiver_of_betterment", "No")
        else:
            _set_manual_field("waiver_of_betterment", "Not Included")

    if "betterment_rate" in edited_set:
        if field_values.get("betterment_rate") is not None:
            _set_manual_field("betterment_rate", str(field_values["betterment_rate"]))
        else:
            d_fields.pop("betterment_rate", None)

    if "selected_bundle" in edited_set:
        sb_val = field_values.get("selected_bundle")
        if isinstance(sb_val, dict) and sb_val.get("bundle_id"):
            d_fields["selected_bundle"] = {"value": dict(sb_val), "status": "manual_override"}
            d_decisions["selected_bundle"] = {
                "decision": "edit",
                "value": dict(sb_val),
                "decided_by": user_id,
                "decided_at": now_iso,
            }
        else:
            d_fields["selected_bundle"] = {"value": None, "status": "manual_override"}
            d_decisions["selected_bundle"] = {
                "decision": "clear",
                "value": None,
                "decided_by": user_id,
                "decided_at": now_iso,
            }

    if "extra_addons" in edited_set and isinstance(field_values.get("extra_addons"), dict):
        from app.services.marketing_comparison.dynamic_addons import sanitize_extra_addons_map

        prev_ea = d_fields.get("extra_addons")
        base_map = (
            dict(prev_ea.get("value"))
            if isinstance(prev_ea, dict) and isinstance(prev_ea.get("value"), dict)
            else (dict(prev_ea) if isinstance(prev_ea, dict) else {})
        )
        merged_ea = {**sanitize_extra_addons_map(base_map), **sanitize_extra_addons_map(field_values["extra_addons"])}
        d_fields["extra_addons"] = {"value": merged_ea, "status": "manual_override"}

    if "included_perils" in edited_set:
        raw_perils = field_values.get("included_perils")
        if isinstance(raw_perils, list):
            clean_list = list(dict.fromkeys(str(p).strip().upper() for p in raw_perils if str(p).strip()))
            d_fields["included_perils"] = {"value": clean_list, "status": "manual_override"}
        elif raw_perils is None:
            d_fields.pop("included_perils", None)

    if "vehicle_model" in edited_set and field_values.get("vehicle_model"):
        vm_val = str(field_values["vehicle_model"]).strip()
        _set_manual_field("car_model", vm_val)
        _set_manual_field("vehicle_model", vm_val)

    if "manufacture_year" in edited_set and field_values.get("manufacture_year"):
        yom_str = str(int(field_values["manufacture_year"]))
        _set_manual_field("vehicle_year", yom_str)
        _set_manual_field("manufacture_year", yom_str)

    if "excess" in edited_set and field_values.get("excess") is not None:
        ex_dec = parse_money_decimal(field_values.get("excess")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        ex_str = f"{ex_dec:.2f}"
        _set_manual_field("excess", ex_str)
        _set_manual_field("excess_amount", ex_str)
        _set_decision("excess_amount", ex_str)

    if "windscreen_sum_insured" in edited_set:
        ws_dec = parse_money_decimal(field_values.get("windscreen_sum_insured")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        ws_str = f"{ws_dec:.2f}" if ws_dec > Decimal("0.00") else ""
        _set_manual_field("windscreen_sum_insured", ws_str)
        _set_manual_field("windscreen", ws_str)

    # 3. Premium & Total Amount Sync
    prem_delta_out = Decimal("0.00")
    eff_rt = (
        parse_money_decimal(tenure.road_tax).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if (tenure and tenure.include_road_tax is not False)
        else Decimal("0.00")
    )
    eff_rf = (
        parse_money_decimal(tenure.runner_fee).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if (tenure and tenure.include_runner_fee is not False)
        else Decimal("0.00")
    )
    if explicit_motor_premium and field_values.get("motor_premium") is not None:
        from app.domain.motor.discount_calculator import calculate_motor_discount

        mp_dec = parse_money_decimal(field_values.get("motor_premium")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pct_val = getattr(tenure, "motor_discount_pct", Decimal("0.00")) if tenure else Decimal("0.00")
        flat_val = getattr(tenure, "quotation_discount", Decimal("0.00")) if tenure else Decimal("0.00")
        disc_bd = calculate_motor_discount(mp_dec, pct_val, flat_val)
        _set_manual_field("motor_premium", f"{mp_dec:.2f}")
        _set_manual_field("premium", f"{mp_dec:.2f}")
        _set_manual_field("total_payable", f"{mp_dec:.2f}")
        _set_manual_field("premium_due", f"{mp_dec:.2f}")
        _set_decision("premium", f"{mp_dec:.2f}")
        d_fields["motor_discount_pct"] = {"value": f"{disc_bd.motor_discount_pct:.2f}", "status": "ready"}
        d_fields["motor_discount_amount"] = {"value": f"{disc_bd.pct_discount_amount:.2f}", "status": "ready"}
        d_fields["quotation_discount"] = {"value": f"{disc_bd.flat_discount_amount:.2f}", "status": "ready"}
        tot_dec = disc_bd.net_total_payable(eff_rt, eff_rf)
        d_fields["include_road_tax"] = {"value": bool(tenure.include_road_tax is not False) if tenure else True, "status": "ready"}
        d_fields["include_runner_fee"] = {"value": bool(tenure.include_runner_fee is not False) if tenure else True, "status": "ready"}
        d_fields["roadtax"] = {"value": f"{eff_rt:.2f}", "status": "ready"}
        d_fields["service_fee"] = {"value": f"{eff_rf:.2f}", "status": "ready"}
        d_fields["total_amount"] = {"value": f"{tot_dec:.2f}", "status": "ready"}
        d_decisions["total_amount"] = {"decision": "confirm", "decided_by": user_id, "decided_at": now_iso}
    elif removed_applied_total > Decimal("0.00"):
        from app.domain.motor.discount_calculator import calculate_motor_discount

        cur_prem = parse_money_decimal(d_fields.get("premium"))
        new_prem = max(Decimal("0.00"), (cur_prem - removed_applied_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        prem_delta_out = -removed_applied_total
        pct_val = getattr(tenure, "motor_discount_pct", Decimal("0.00")) if tenure else Decimal("0.00")
        flat_val = getattr(tenure, "quotation_discount", Decimal("0.00")) if tenure else Decimal("0.00")
        disc_bd = calculate_motor_discount(new_prem, pct_val, flat_val)
        _set_manual_field("motor_premium", f"{new_prem:.2f}")
        _set_manual_field("premium", f"{new_prem:.2f}")
        _set_manual_field("total_payable", f"{new_prem:.2f}")
        _set_manual_field("premium_due", f"{new_prem:.2f}")
        _set_decision("premium", f"{new_prem:.2f}")
        d_fields["motor_discount_pct"] = {"value": f"{disc_bd.motor_discount_pct:.2f}", "status": "ready"}
        d_fields["motor_discount_amount"] = {"value": f"{disc_bd.pct_discount_amount:.2f}", "status": "ready"}
        d_fields["quotation_discount"] = {"value": f"{disc_bd.flat_discount_amount:.2f}", "status": "ready"}
        tot_dec = disc_bd.net_total_payable(eff_rt, eff_rf)
        d_fields["include_road_tax"] = {"value": bool(tenure.include_road_tax is not False) if tenure else True, "status": "ready"}
        d_fields["include_runner_fee"] = {"value": bool(tenure.include_runner_fee is not False) if tenure else True, "status": "ready"}
        d_fields["roadtax"] = {"value": f"{eff_rt:.2f}", "status": "ready"}
        d_fields["service_fee"] = {"value": f"{eff_rf:.2f}", "status": "ready"}
        d_fields["total_amount"] = {"value": f"{tot_dec:.2f}", "status": "ready"}
        d_decisions["total_amount"] = {"decision": "confirm", "decided_by": user_id, "decided_at": now_iso}

    draft.fields = d_fields
    draft.scalar_decisions = d_decisions
    draft.revision = (draft.revision or 1) + 1
    draft.reviewed_at = datetime.now(timezone.utc)
    if user_id:
        draft.reviewed_by = user_id
    flag_modified(draft, "fields")
    flag_modified(draft, "scalar_decisions")
    return prem_delta_out
