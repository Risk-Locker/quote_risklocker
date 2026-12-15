"""Read-side workspace snapshot compilation."""

from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, cast

from pydantic import ValidationError
from sqlalchemy import func, select, delete
from sqlalchemy.orm import defer, load_only
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.domain.benefits import (
    BenefitValue,
    CostStatus,
    MoneyAmount,
    ReviewedBenefitState,
    SourceLineDisposition,
)
from app.models.enums import RecordStatus, Role
from app.models.tables import (
    AuditEvent,
    BenefitCatalog,
    BenefitCatalogRevision,
    BenefitConcept,
    BenefitFacet,
    BenefitPackage,
    BenefitPackagePlan,
    BenefitPackagePlanItem,
    BenefitRelation,
    CatalogOffering,
    CompanyBenefitCondition,
    CompanyBenefitConfig,
    CorrectionMemory,
    DraftBenefitSelection,
    DraftSourceLineDecision,
    ExtractionBenefitLine,
    ExtractionRecord,
    GeneratedPdfVersion,
    InsuranceCompany,
    InsuranceProduct,
    InsuranceProductTier,
    OutputTemplateConfig,
    QuotationDraft,
    Session,
    TemplateRevision,
    UploadedFile,
    new_id,
)
from app.rendering.render_context import (
    RenderContextError,
    adjusted_total_text,
    build_extras,
    format_benefit_value,
    resolve_benefit_cards,
)
from app.services.catalog_review_service import _resolve_vehicle_category, auto_apply_extracted_benefits, initialize_catalog_review, pin_catalog_context, seed_base_benefits
from app.extraction.validators import normalize_date, normalize_money, normalize_valuation_type
from app.extraction.benefit_lines import has_named_rider_in_accounting_line, is_spurious_benefit_line
from app.services.bundle_plan_matcher import is_base_auto365_policy_label




from app.services.workspace_common import (
    SCALAR_DECISIONS, SELECTION_KEY_RE, _UUID_RE, _is_valid_uuid_for_db, BUSINESS_ROLES, PIN_SENSITIVE_FIELDS,
    MONEY_FIELDS, DATE_FIELDS, TOTAL_SOURCES,
    _utcnow, _require_business_user, _session_and_draft, _rows_for_draft,
    _template_for_draft, _field_summary, generation_blockers
)


__all__ = ['workspace_capabilities', '_catalog_overview', '_selection_summary', '_decision_summary', '_workspace_benefit_cards', 'build_workspace_snapshot', '_workspace_extracted_benefits_section', '_workspace_packs', '_workspace_package_tiers', 'template_selection_impact']


def workspace_capabilities(user) -> dict[str, bool]:
    business = user.role in BUSINESS_ROLES
    security_admin = user.role in {Role.ADMIN.value, Role.DEV.value}
    primary = user.role == Role.DEV.value
    return {
        "can_edit_fields": business,
        "can_edit_selections": business,
        "can_edit_layout": business,
        "can_generate": business,
        "can_manage_catalogs": business,
        "can_manage_templates": business,
        "can_manage_assets": business,
        "can_view_all_records": business,
        "can_manage_users": security_admin,
        "can_manage_security": security_admin,
        "can_view_audit": security_admin,
        "can_manage_ip_controls": security_admin,
        "can_transfer_primary_admin": primary,
    }



def _catalog_overview(
    db,
    draft: QuotationDraft,
    *,
    offerings: list[CatalogOffering] | None = None,
    concepts: list[BenefitConcept] | None = None,
    selections: list[DraftBenefitSelection] | None = None,
) -> dict:
    if not draft.catalog_revision_id:
        return {"defaults": [], "addons": []}
    offerings = (
        offerings
        if offerings is not None
        else list(
            db.scalars(
                select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
            ).all()
        )
    )
    concept_ids = {item.concept_id for item in offerings}
    if concepts is not None:
        concepts_map = {item.id: item for item in concepts if item.id in concept_ids}
    else:
        concepts_map = (
            {item.id: item for item in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(concept_ids))).all()}
            if concept_ids
            else {}
        )
    selections = (
        selections
        if selections is not None
        else (
            list(
                db.scalars(
                    select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id)
                ).all()
            )
            if getattr(draft, "id", None)
            else []
        )
    )
    selection_by_offering = {s.catalog_offering_id: s for s in selections if s.catalog_offering_id}

    overview = {"defaults": [], "addons": []}
    for offering in sorted(offerings, key=lambda item: (int(item.sort_order or 0), item.offering_key)):
        concept = concepts_map.get(offering.concept_id)
        label = offering.label_override or (concept.label if concept else offering.offering_key)
        try:
            value = format_benefit_value(offering.typed_value)
        except RenderContextError:
            value = ""
        entry = {"offering_id": offering.id, "label": label, "value": value}
        sel = selection_by_offering.get(offering.id)
        if sel:
            is_default = sel.cost_status == "included"
        else:
            role = offering.role
            is_default = role == "included" or (role is None and offering.offering_kind == "base")
        if is_default:
            overview["defaults"].append(entry)
        else:
            overview["addons"].append(entry)
    return overview



def _selection_summary(selection: DraftBenefitSelection) -> dict:
    return {
        "id": selection.id,
        "selection_key": selection.selection_key,
        "item_kind": selection.item_kind,
        "catalog_offering_id": selection.catalog_offering_id,
        "concept_id": selection.concept_id,
        "source_line_id": selection.source_line_id,
        "state": selection.state,
        "cost_status": selection.cost_status,
        "label": selection.label_override,
        "typed_value": selection.typed_value_override,
        "sort_order": selection.sort_order,
        "superseded_by_id": selection.superseded_by_id,
        "package_plan_id": selection.package_plan_id,
        "price": selection.price,
    }



def _decision_summary(db, decision: DraftSourceLineDecision, lines_by_id: dict | None = None) -> dict:
    if lines_by_id is not None:
        line = lines_by_id.get(decision.source_line_id)
    else:
        line = db.get(ExtractionBenefitLine, decision.source_line_id)
    return {
        "id": decision.id,
        "source_line_id": decision.source_line_id,
        "line_id": line.line_id if line else None,
        "raw_label": line.raw_label if line else "",
        "normalized_label": line.normalized_label if line else "",
        "page_number": line.page_number if line else None,
        "inclusion_state": line.inclusion_state if line else "unknown",
        "disposition": decision.disposition,
        "selection_id": decision.selection_id,
        "candidate_mappings": list(line.candidate_mappings or []) if line else [],
        "extracted_value": deepcopy(line.extracted_value) if line else None,
    }



def _workspace_benefit_cards(
    db,
    draft: QuotationDraft,
    selections: list[DraftBenefitSelection],
    decisions: list[DraftSourceLineDecision],
    *,
    concepts: list[BenefitConcept] | None = None,
    offerings: list[CatalogOffering] | None = None,
    extras_section: dict | None = None,
    catalog_rev: BenefitCatalogRevision | None = None,
    catalog: BenefitCatalog | None = None,
    company_bundles: list | None = None,
) -> dict[str, list[dict]]:
    concepts = concepts if concepts is not None else list(db.scalars(select(BenefitConcept)).all())
    if not draft.catalog_revision_id:
        offerings = []
        relations: list = []
        facets: list = []
        plans: list = []
        retired_concept_ids = {item.id for item in concepts if getattr(item, "status", "active") == "retired"}
        valid_selections = [
            s for s in selections
            if s.item_kind != "catalog" and (s.concept_id or "") not in retired_concept_ids
        ]
    else:
        offerings = (
            offerings
            if offerings is not None
            else list(
                db.scalars(
                    select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
                ).all()
            )
        )
        offering_ids = {item.id for item in offerings}
        concept_ids = {item.concept_id for item in offerings}
        relations = (
            list(
                db.scalars(
                    select(BenefitRelation).where(
                        BenefitRelation.catalog_revision_id == draft.catalog_revision_id,
                        BenefitRelation.from_offering_id.in_(offering_ids),
                        BenefitRelation.to_offering_id.in_(offering_ids),
                    )
                ).all()
            )
            if offering_ids
            else []
        )
        facets = (
            list(
                db.scalars(select(BenefitFacet).where(BenefitFacet.parent_concept_id.in_(concept_ids))).all()
            )
            if concept_ids
            else []
        )
        package_ids = {
            item.id
            for item in db.scalars(
                select(BenefitPackage).where(BenefitPackage.catalog_revision_id == draft.catalog_revision_id)
            ).all()
        }
        plans = (
            list(
                db.scalars(select(BenefitPackagePlan).where(BenefitPackagePlan.package_id.in_(package_ids))).all()
            )
            if package_ids
            else []
        )
        retired_concept_ids = {item.id for item in concepts if getattr(item, "status", "active") == "retired"}
        offerings_by_concept = {item.concept_id: item for item in offerings if item.concept_id}
        valid_selections = []
        for s in selections:
            if (s.concept_id or "") in retired_concept_ids:
                continue
            if s.item_kind == "catalog":
                if s.catalog_offering_id not in offering_ids:
                    matched_off = offerings_by_concept.get(s.concept_id or "")
                    if matched_off:
                        s.catalog_offering_id = matched_off.id
                        valid_selections.append(s)
                else:
                    valid_selections.append(s)
            else:
                valid_selections.append(s)
    from app.services.benefit_catalog_matrix import get_catalog_for_product
    from app.services.windscreen_catalog_service import resolve_draft_windscreen_context

    extras_section = extras_section if extras_section is not None else _workspace_extracted_benefits_section(db, draft, decisions, selections, concepts=concepts)
    eval_context, windscreen_meta = resolve_draft_windscreen_context(
        db,
        draft,
        extras_section.get("extras", []),
        selections=valid_selections,
    )
    
    # Try to determine insurer_key and product_type
    draft_company = getattr(draft, "company", None)
    draft_product = getattr(draft, "product", None)
    insurer_key = str(getattr(draft_company, "company_key", "") or "etiqa") if draft_company else "etiqa"
    product_type = str(getattr(draft_product, "name", "private_car") or "private_car") if draft_product else "private_car"
    
    insurer_catalog = get_catalog_for_product(insurer_key, product_type)

    company_conditions = []
    company_configs = []
    loaded_company_bundles = list(company_bundles) if company_bundles is not None else []
    catalog_name = getattr(catalog, "name", None) if catalog is not None else None
    if catalog_name is None and getattr(draft, "catalog_revision_id", None):
        try:
            cat_rev_obj = catalog_rev or db.get(BenefitCatalogRevision, draft.catalog_revision_id)
            if cat_rev_obj and getattr(cat_rev_obj, "catalog_id", None):
                cat_obj = db.get(BenefitCatalog, cat_rev_obj.catalog_id)
                catalog_name = getattr(cat_obj, "name", None) if cat_obj else None
        except Exception:
            catalog_name = None
    if getattr(draft, "company_id", None):
        from app.services.business_setup_service import find_active_benefit_profile
        from app.services.company_benefit_bundle_service import load_active_company_bundles
        try:
            active_prof = find_active_benefit_profile(db)
            if active_prof:
                company_conditions = list(db.scalars(
                    select(CompanyBenefitCondition).where(
                        CompanyBenefitCondition.company_id == draft.company_id,
                        CompanyBenefitCondition.profile_id == active_prof.id,
                        CompanyBenefitCondition.is_active.is_(True),
                    )
                ).all())
                company_configs = list(db.scalars(
                    select(CompanyBenefitConfig).where(
                        CompanyBenefitConfig.company_id == draft.company_id,
                        CompanyBenefitConfig.profile_id == active_prof.id,
                    )
                ).all())
                if company_bundles is None:
                    loaded_company_bundles = load_active_company_bundles(db, draft.company_id, profile_id=active_prof.id)
        except Exception:
            pass

    visual_profile_assets = None
    try:
        from app.services.global_benefit_profile_service import get_active_visual_profile_asset_map
        visual_profile_assets = get_active_visual_profile_asset_map(db)
    except Exception:
        pass

    betterment_policy_context = None
    try:
        from app.domain.betterment_engine import resolve_draft_betterment_policy_context
        betterment_policy_context = resolve_draft_betterment_policy_context(db, draft, company=draft_company)
    except Exception:
        betterment_policy_context = None

    return resolve_benefit_cards(
        selections=valid_selections, offerings=offerings, concepts=concepts, relations=relations, facets=facets,
        plans=plans, eval_context=eval_context, insurer_catalog=insurer_catalog,
        company_conditions=company_conditions, company_configs=company_configs,
        company_bundles=loaded_company_bundles, catalog_name=catalog_name,
        visual_profile_assets=visual_profile_assets,
        betterment_policy_context=betterment_policy_context,
        windscreen_meta=windscreen_meta,
    )



def build_workspace_snapshot(db, user, session_id: str) -> dict:
    session, draft = _session_and_draft(db, user, session_id)
    selections = _rows_for_draft(db, DraftBenefitSelection, draft.id)
    current_selections = [s for s in selections if s.state == "current"]
    catalog_rev = db.get(BenefitCatalogRevision, draft.catalog_revision_id) if draft.catalog_revision_id else None
    catalog = db.get(BenefitCatalog, catalog_rev.catalog_id) if catalog_rev else None
    decisions = _rows_for_draft(db, DraftSourceLineDecision, draft.id)
    template_revision = _template_for_draft(db, draft)
    blockers = generation_blockers(draft, decisions, selections, template_revision=template_revision)
    concepts = list(db.scalars(select(BenefitConcept)).all())
    offerings = (
        list(
            db.scalars(
                select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
            ).all()
        )
        if draft.catalog_revision_id
        else []
    )
    extraction = (
        db.scalar(
            select(ExtractionRecord)
            .where(ExtractionRecord.uploaded_file_id == draft.uploaded_file_id)
            .options(
                load_only(
                    ExtractionRecord.id,
                    ExtractionRecord.uploaded_file_id,
                    ExtractionRecord.candidates,
                    ExtractionRecord.benefit_lines,
                )
            )
        )
        if draft.uploaded_file_id
        else None
    )
    company_bundles_preloaded = None
    if getattr(draft, "company_id", None):
        try:
            from app.services.company_benefit_bundle_service import load_active_company_bundles
            company_bundles_preloaded = load_active_company_bundles(db, draft.company_id)
        except Exception:
            company_bundles_preloaded = None

    pkg_tiers = _workspace_package_tiers(
        db,
        draft,
        revision=catalog_rev,
        catalog=catalog,
        offerings=offerings,
    )
    extras_section = _workspace_extracted_benefits_section(
        db,
        draft,
        decisions,
        selections,
        concepts=concepts,
        extraction=extraction,
        pkg_tiers=pkg_tiers,
        catalog=catalog,
        company_bundles=company_bundles_preloaded,
    )
    try:
        benefit_cards = _workspace_benefit_cards(
            db,
            draft,
            selections,
            decisions,
            concepts=concepts,
            offerings=offerings,
            extras_section=extras_section,
            catalog_rev=catalog_rev,
            catalog=catalog,
            company_bundles=company_bundles_preloaded,
        )
    except Exception:
        import traceback
        traceback.print_exc()
        benefit_cards = {"current_benefits": [], "available_addons": []}
        blockers.append({
            "code": "invalid_benefit_graph",
            "path": "benefits",
            "message": "Resolve the conflicting or unavailable benefit catalog selections.",
        })
    versions = [
        version
        for version in db.scalars(
            select(GeneratedPdfVersion).where(GeneratedPdfVersion.draft_id == draft.id)
        ).all()
        if version.draft_id == draft.id
    ]
    versions.sort(key=lambda item: item.version_number)
    template = None
    if template_revision:
        template = {
            "id": template_revision.template_id,
            "revision_id": template_revision.id,
            "revision_number": template_revision.revision_number,
            "config_hash": template_revision.config_hash,
        }
    company = getattr(draft, "company", None) or (db.get(InsuranceCompany, draft.company_id) if draft.company_id else None)
    product = getattr(draft, "product", None) or (db.get(InsuranceProduct, draft.product_id) if draft.product_id else None)
    tier = db.get(InsuranceProductTier, draft.tier_id) if draft.tier_id else None
    package = db.get(BenefitPackage, draft.package_id) if getattr(draft, "package_id", None) else None
    catalog_overview = _catalog_overview(
        db,
        draft,
        offerings=offerings,
        concepts=concepts,
        selections=selections,
    )
    extras = build_extras(selections, concepts, offerings)

    from decimal import Decimal
    from types import SimpleNamespace
    from app.domain.motor.discount_calculator import calculate_motor_discount, to_decimal_clean
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value, is_placeholder_customer_name
    from app.extraction.referred_case import _collect_ledger_identity_values, is_referred_case_session
    from app.models.tables import CustomerAccount, InsuranceTenure, TrackedVehicle, User
    from app.services.subagent_service import serialize_subagent_assignment
    from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields

    raw_fields = deepcopy(draft.fields or {})
    from app.domain.motor.quotation_validity import resolve_workspace_validity_field

    tenure_obj = getattr(session, "tenure", None) or (
        db.get(InsuranceTenure, session.tenure_id) if getattr(session, "tenure_id", None) else None
    )
    veh_obj = None
    cust_obj = None
    is_ref_workspace = is_referred_case_session(session, draft=draft)
    subagent_info = None
    eff_disp_opts = dict(draft.display_options or {})
    if tenure_obj is not None:
        veh_obj = getattr(session, "tracked_vehicle", None) or (
            db.get(TrackedVehicle, tenure_obj.tracked_vehicle_id) if tenure_obj.tracked_vehicle_id else None
        )
        cust_obj = getattr(session, "customer", None) or (
            db.get(CustomerAccount, tenure_obj.customer_id) if tenure_obj.customer_id else None
        )
        if tenure_obj.include_road_tax is not None:
            eff_disp_opts["include_road_tax"] = bool(tenure_obj.include_road_tax)
        if tenure_obj.include_runner_fee is not None:
            eff_disp_opts["include_runner_fee"] = bool(tenure_obj.include_runner_fee)
        if not eff_disp_opts.get("ledger_plate_mismatch"):
            is_historical_or_closed = (
                tenure_obj.stage == "Close - Win"
                or bool(getattr(tenure_obj, "covernote_session_id", None))
            )
            raw_fields = apply_canonical_ledger_identity_to_fields(
                raw_fields,
                tenure=tenure_obj,
                tv=veh_obj,
                cust=cust_obj,
                sync_plate=not is_historical_or_closed,
                overwrite_existing=True,
                respect_manual_decisions=draft.scalar_decisions,
                sync_shared_terms=True,
            )
        if is_ref_workspace:
            ledger_vals = _collect_ledger_identity_values(tenure_obj, veh_obj, cust_obj)
            for lkey, lval in ledger_vals.items():
                cur_entry = raw_fields.get(lkey)
                cur_s = str(cur_entry.get("value") or "").strip() if isinstance(cur_entry, dict) else str(cur_entry or "").strip()
                is_cust_k = lkey in {"customer_name", "insured_name", "client_name"}
                if not cur_s or (is_placeholder_customer_name(cur_s) if is_cust_k else is_blocked_vehicle_field_value(cur_s)):
                    raw_fields[lkey] = {"value": lval, "status": "ready", "message": ""}
            if "vehicle_year" in ledger_vals and "manufacture_year" in raw_fields:
                cur_m = raw_fields.get("manufacture_year")
                cur_ms = str(cur_m.get("value") or "").strip() if isinstance(cur_m, dict) else str(cur_m or "").strip()
                if not cur_ms or is_blocked_vehicle_field_value(cur_ms):
                    raw_fields["manufacture_year"] = {"value": ledger_vals["vehicle_year"], "status": "ready", "message": ""}

    # Keep vehicle_no decoupled from chassis_no / engine_no: normalize missing/chassis plates to 'N/A'
    # unless the user made an explicit manual decision (edit or clear) in this quotation workspace.
    def _extract_raw_val(k: str) -> str:
        entry = raw_fields.get(k)
        return str(entry.get("value") or "").strip() if isinstance(entry, dict) else str(entry or "").strip()

    from app.services.vehicle_tracking_service import is_unplated_or_provisional, normalize_plate

    vno_decision = (draft.scalar_decisions or {}).get("vehicle_no")
    has_manual_vno_decision = isinstance(vno_decision, dict) and vno_decision.get("decision") in ("clear", "edit")
    _cur_vno = _extract_raw_val("vehicle_no")
    _cur_vno_norm = normalize_plate(_cur_vno)
    _chs_norm = normalize_plate(_extract_raw_val("chassis_no"))
    _eng_norm = normalize_plate(_extract_raw_val("engine_no"))
    _vno_is_chassis_or_engine = bool(
        _cur_vno_norm and ((_chs_norm and _cur_vno_norm == _chs_norm) or (_eng_norm and _cur_vno_norm == _eng_norm))
    )
    if not has_manual_vno_decision and (
        _vno_is_chassis_or_engine
        or is_unplated_or_provisional(_cur_vno)
        or _cur_vno.upper().startswith(("CHASSIS:", "NO-PLATE"))
        or is_blocked_vehicle_field_value(_cur_vno)
    ):
        if _cur_vno or _chs_norm or _eng_norm or (tenure_obj is not None and tenure_obj.vehicle_no == "N/A"):
            raw_fields["vehicle_no"] = {"value": "N/A", "status": "ready", "message": ""}
    if "chassis_no" not in raw_fields:
        raw_fields["chassis_no"] = {"value": "", "status": "ready", "message": ""}
    if "engine_no" not in raw_fields:
        raw_fields["engine_no"] = {"value": "", "status": "ready", "message": ""}

    comp_veh_cnt = 0
    if tenure_obj is not None:
        if cust_obj is not None:
            comp_veh_cnt = int(
                db.scalar(select(func.count(TrackedVehicle.id)).where(TrackedVehicle.customer_id == cust_obj.id)) or 0
            )
        subagent_info = serialize_subagent_assignment(
            tenure_obj,
            veh_obj,
            cust_obj,
            company_vehicles_count=comp_veh_cnt,
        )

    resolved_validity = resolve_workspace_validity_field(
        raw_fields,
        draft.scalar_decisions,
        company=company,
        company_name=getattr(session, "detected_company", None),
    )
    raw_fields["valid_until"] = resolved_validity
    if "quotation_validity" in raw_fields:
        raw_fields["quotation_validity"] = dict(resolved_validity)
    raw_prem_f = raw_fields.get("premium") or raw_fields.get("coverage_premium") or raw_fields.get("basic_premium_vehicle")
    gross_prem_dec = to_decimal_clean(raw_prem_f, Decimal("0.00"))
    raw_pct_val = raw_fields.get("motor_discount_pct")
    raw_flat_val = raw_fields.get("quotation_discount")
    has_pct = raw_pct_val is not None and (not isinstance(raw_pct_val, dict) or raw_pct_val.get("value") not in (None, "")) and raw_pct_val != ""
    has_flat = raw_flat_val is not None and (not isinstance(raw_flat_val, dict) or raw_flat_val.get("value") not in (None, "")) and raw_flat_val != ""
    if tenure_obj is not None and getattr(tenure_obj, "motor_discount_pct", None) is not None:
        pct_dec = to_decimal_clean(getattr(tenure_obj, "motor_discount_pct", 0), Decimal("0.00"))
        raw_fields["motor_discount_pct"] = {"value": f"{pct_dec:.2f}", "status": "ready", "message": ""}
    elif has_pct:
        pct_dec = to_decimal_clean(raw_pct_val, Decimal("0.00"))
    else:
        pct_dec = Decimal("0.00")
    if tenure_obj is not None and getattr(tenure_obj, "quotation_discount", None) is not None:
        flat_dec = to_decimal_clean(getattr(tenure_obj, "quotation_discount", 0), Decimal("0.00"))
        raw_fields["quotation_discount"] = {"value": f"{flat_dec:.2f}", "status": "ready", "message": ""}
    elif has_flat:
        flat_dec = to_decimal_clean(raw_flat_val, Decimal("0.00"))
    else:
        flat_dec = Decimal("0.00")
    disc_bd = calculate_motor_discount(gross_prem_dec, pct_dec, flat_dec)
    discount_summary = {
        "motor_discount_pct": f"{disc_bd.motor_discount_pct:.2f}",
        "pct_discount_amount": f"{disc_bd.pct_discount_amount:.2f}",
        "flat_discount_amount": f"{disc_bd.flat_discount_amount:.2f}",
        "effective_discount": f"{disc_bd.effective_discount:.2f}",
        "gross_motor_premium": f"{disc_bd.gross_motor_premium:.2f}",
        "net_motor_premium": f"{disc_bd.net_motor_premium:.2f}",
    }
    raw_fields["motor_discount_amount"] = {"value": discount_summary["pct_discount_amount"], "status": "ready", "message": ""}
    raw_fields["effective_discount"] = {"value": discount_summary["effective_discount"], "status": "ready", "message": ""}
    raw_fields["net_motor_premium"] = {"value": discount_summary["net_motor_premium"], "status": "ready", "message": ""}

    round_tot = bool(eff_disp_opts.get("round_total", False))
    inc_rt = eff_disp_opts.get("include_road_tax") if "include_road_tax" in eff_disp_opts else None
    inc_rf = eff_disp_opts.get("include_runner_fee") if "include_runner_fee" in eff_disp_opts else None
    adjusted_total = adjusted_total_text(
        raw_fields,
        extras,
        round_total=round_tot,
        include_road_tax=inc_rt,
        include_runner_fee=inc_rf,
    )
    if adjusted_total:
        clean_adj_num = adjusted_total.replace(",", "").strip()
        try:
            adj_dec = Decimal(clean_adj_num)
            raw_fields["total_amount"] = {"value": f"{adj_dec:.2f}", "status": "ready", "message": ""}
        except (InvalidOperation, ValueError):
            pass
    draft_fields_for_summary = cast(
        Any,
        SimpleNamespace(
            fields=raw_fields,
            scalar_decisions=draft.scalar_decisions,
            uploaded_file=draft.uploaded_file,
        ),
    )
    
    # Extract car model string safely
    raw_car_model = raw_fields.get("car_model")
    car_model_str = raw_car_model.get("value") if isinstance(raw_car_model, dict) else (raw_car_model or "")

    line_ids = {item.source_line_id for item in decisions if item.source_line_id}
    lines_by_id = (
        {line.id: line for line in db.scalars(select(ExtractionBenefitLine).where(ExtractionBenefitLine.id.in_(line_ids))).all()}
        if line_ids
        else {}
    )

    from app.services.company_names import display_staff_name
    from app.services.quote_task_service import is_tenure_policy_updated

    checked_by_name = None
    if tenure_obj is not None and tenure_obj.checked_by_id:
        checked_by_user = tenure_obj.checked_by or db.get(User, tenure_obj.checked_by_id)
        checked_by_name = display_staff_name(checked_by_user)

    session_checked_at = getattr(session, "checked_at", None)
    session_checked_by_id = getattr(session, "checked_by_id", None)
    session_checked_by_name = None
    if session_checked_by_id:
        s_chk_user = getattr(session, "checked_by", None) or db.get(User, session_checked_by_id)
        session_checked_by_name = display_staff_name(s_chk_user)

    is_policy_updated = bool(tenure_obj is not None and is_tenure_policy_updated(tenure_obj))
    is_legacy_checked_session = bool(
        tenure_obj is not None and tenure_obj.checked_session_id == session.id and tenure_obj.checked_at
    )
    is_session_checked = bool(session_checked_at or is_policy_updated or is_legacy_checked_session)
    is_auto_checked_by_policy = bool(is_policy_updated and not session_checked_at and not is_legacy_checked_session)
    effective_session_checked_at = (
        session_checked_at
        or (tenure_obj.checked_at if (tenure_obj is not None and is_legacy_checked_session) else None)
    )
    effective_session_checked_by = session_checked_by_name or (
        checked_by_name if is_legacy_checked_session else None
    )

    return {
        "session_id": session.id,
        "draft_id": draft.id,
        "uploaded_file_id": draft.uploaded_file_id,
        "revision": draft.revision,
        "status": draft.status,
        "is_test": getattr(session, "is_test", False) is True,
        "created_by": session.owner.name if getattr(session, "owner", None) else "System",
        "created_by_email": session.owner.email if getattr(session, "owner", None) else "",
        "created_at": session.created_at.isoformat() if getattr(session, "created_at", None) else None,
        "last_edited_by": session.last_edited_by.name if getattr(session, "last_edited_by", None) else None,
        "last_edited_by_email": session.last_edited_by.email if getattr(session, "last_edited_by", None) else None,
        "last_edited_at": session.last_edited_at.isoformat() if getattr(session, "last_edited_at", None) else None,
        "tenure_id": getattr(session, "tenure_id", None),
        "tenure_stage": tenure_obj.stage if tenure_obj is not None else None,
        "tenure_checked_at": tenure_obj.checked_at.isoformat() if (tenure_obj and tenure_obj.checked_at) else None,
        "tenure_checked_by": checked_by_name,
        "tenure_checked_session_id": tenure_obj.checked_session_id if tenure_obj is not None else None,
        "session_checked_at": effective_session_checked_at.isoformat() if effective_session_checked_at else None,
        "session_checked_by": effective_session_checked_by,
        "is_session_checked": is_session_checked,
        "is_auto_checked_by_policy": is_auto_checked_by_policy,
        "tenure_version": getattr(session, "tenure_version", 1),
        "is_tenure_active": getattr(session, "is_tenure_active", True),
        "subagent": subagent_info,
        "document_type": getattr(session, "document_type", "quotation"),
        "is_referred_case": is_ref_workspace,
        "coverage_start_date": session.coverage_start_date.isoformat() if getattr(session, "coverage_start_date", None) else None,
        "coverage_end_date": session.coverage_end_date.isoformat() if getattr(session, "coverage_end_date", None) else None,
        "display_options": eff_disp_opts,
        "quotation_ref": session.quotation_ref,
        "fields": _field_summary(
            draft_fields_for_summary,
            session.quotation_ref,
            rec_candidates=(extraction.candidates or {}) if extraction else {},
        ),
        "discount_summary": discount_summary,
        "benefits": [_selection_summary(item) for item in sorted(selections, key=lambda item: (item.sort_order, item.selection_key))],
        "benefit_cards": benefit_cards,
        "extras": extras,
        "total_premium_adjusted": adjusted_total,
        "packs": _workspace_packs(db, draft, offerings=offerings, concepts=concepts),
        "package_tiers": pkg_tiers,
        "source_lines": [_decision_summary(db, item, lines_by_id=lines_by_id) for item in decisions],
        "pinned": {
            "company_id": draft.company_id,
            "product_id": draft.product_id,
            "tier_id": draft.tier_id,
            "package_id": draft.package_id,
            "catalog_revision_id": draft.catalog_revision_id,
            "template_revision_id": draft.template_revision_id,
        },
        "pinned_names": {
            "company_name": company.name if company else None,
            "product_name": product.name if product else None,
            "tier_name": tier.name if tier else None,
            "package_name": package.name if package else None,
        },
        "hierarchy": {
            "company_name": company.name if company else (session.detected_company or "Insurance Company"),
            "product_name": product.name if product else "Comprehensive Motor",
            "vehicle_category": getattr(product, "vehicle_category_code", None) or "Private Passenger Car",
            "segment": getattr(product, "segment_code", None) or "Private",
            "coverage_type": getattr(product, "coverage_type_code", None) or "Comprehensive",
            "car_model": str(car_model_str or "Vehicle"),
        },
        "catalog": catalog_overview,
        "template": template,
        "layout_override": draft.layout_override if (
            template_revision
            and draft.layout_override_template_id == template_revision.template_id
            and draft.layout_override_template_revision_id == template_revision.id
            and draft.layout_override_base_hash == template_revision.config_hash
        ) else None,
        "layout_binding": {
            "template_id": draft.layout_override_template_id,
            "template_revision_id": draft.layout_override_template_revision_id,
            "base_hash": draft.layout_override_base_hash,
        },
        "generation_blockers": blockers,
        "versions": [
            {
                "id": version.id,
                "version_number": version.version_number,
                "draft_revision": version.draft_revision,
                "stale": version.draft_revision != draft.revision,
                "generated_at": version.generated_at.isoformat(),
            }
            for version in versions
        ],
        "extracted_benefits_section": extras_section,
        "capabilities": workspace_capabilities(user),
        "quotation_tracking": {
            "status": session.quotation_status or "pending",
            "closed_at": session.closed_at.isoformat() if session.closed_at else None,
            "miss_reason": session.miss_reason,
            "vehicle_no": session.tracked_vehicle.vehicle_no if getattr(session, "tracked_vehicle", None) else None,
            "owner_change_alert": (draft.display_options or {}).get("owner_change_alert"),
        },
    }



def _workspace_extracted_benefits_section(
    db,
    draft: QuotationDraft,
    decisions: list[DraftSourceLineDecision],
    selections: list[DraftBenefitSelection],
    *,
    concepts: list[BenefitConcept] | None = None,
    extraction: ExtractionRecord | None = None,
    pkg_tiers: list[dict] | None = None,
    catalog: BenefitCatalog | None = None,
    company_bundles: list | None = None,
) -> dict:
    """Detailed summary of detected insurance packages, extra covers, and add-on costs from quotation PDF."""
    if extraction is None and draft.uploaded_file_id:
        extraction = db.scalar(
            select(ExtractionRecord)
            .where(ExtractionRecord.uploaded_file_id == draft.uploaded_file_id)
            .options(
                load_only(
                    ExtractionRecord.id,
                    ExtractionRecord.uploaded_file_id,
                    ExtractionRecord.candidates,
                    ExtractionRecord.benefit_lines,
                )
            )
        )
    detected_package_name = ""
    detected_packs = []
    if extraction and extraction.candidates:
        tier_candidates = extraction.candidates.get("product_tier") or extraction.candidates.get("tier_name") or []
        if tier_candidates and isinstance(tier_candidates, list):
            detected_package_name = str(tier_candidates[0].get("value") or "")
        detected_packs = extraction.candidates.get("detected_packs") or []

    if not detected_package_name:
        prod_val = str((draft.fields or {}).get("product_name", {}).get("value") or "")
        if any(w in prod_val.lower() for w in ("auto365", "premier", "plus", "lite", "standard", "mymotor", "myclick")):
            detected_package_name = prod_val

    # Find matching package tier if any
    matched_tier_id = None
    pkg_tiers = pkg_tiers if pkg_tiers is not None else _workspace_package_tiers(db, draft)
    if detected_package_name and pkg_tiers:
        norm_det = re.sub(r"[^a-z0-9]+", "", detected_package_name.lower())
        for pt in pkg_tiers:
            norm_pt = re.sub(r"[^a-z0-9]+", "", pt["name"].lower())
            if norm_pt in norm_det or norm_det in norm_pt:
                matched_tier_id = pt["package_id"]
                break

    raw_lines = extraction.benefit_lines if extraction and extraction.benefit_lines else []
    selection_concepts = {str(s.concept_id): s for s in selections if s.state == "current" and s.concept_id}
    selection_by_id = {str(s.id): s for s in selections if s.state == "current"}
    selection_by_source_line_id: dict[str, DraftBenefitSelection] = {}
    for s in selections:
        if s.state != "current":
            continue
        ev_s = s.evidence_snapshot if isinstance(s.evidence_snapshot, dict) else {}
        src_lid = str(ev_s.get("source_line_id") or "").strip()
        if src_lid:
            selection_by_source_line_id[src_lid] = s
    for d in decisions:
        if d.selection_id and str(d.selection_id) in selection_by_id and d.source_line_id:
            selection_by_source_line_id.setdefault(str(d.source_line_id), selection_by_id[str(d.selection_id)])

    all_concepts = concepts if concepts is not None else list(db.scalars(select(BenefitConcept)).all())
    concepts_by_id = {str(c.id): c for c in all_concepts}
    concepts_by_key = {c.concept_key: c for c in all_concepts}

    from app.services.bundle_plan_matcher import (
        build_allowed_company_concept_ids,
        is_foreign_exclusive_bundle_concept,
        match_bundle_for_text,
    )
    from app.services.company_benefit_bundle_service import load_active_company_bundles

    snap_catalog_name = getattr(catalog, "name", None) if catalog is not None else None
    snap_bundles: list[Any] = []
    allowed_company_concept_ids: set[str] = set()
    if raw_lines and getattr(draft, "company_id", None):
        if snap_catalog_name is None and getattr(draft, "catalog_revision_id", None):
            snap_cat_rev = db.get(BenefitCatalogRevision, draft.catalog_revision_id)
            if snap_cat_rev and getattr(snap_cat_rev, "catalog_id", None):
                snap_cat_obj = db.get(BenefitCatalog, snap_cat_rev.catalog_id)
                if snap_cat_obj and getattr(snap_cat_obj, "name", None):
                    snap_catalog_name = str(snap_cat_obj.name)
        snap_bundles = list(company_bundles) if company_bundles is not None else load_active_company_bundles(db, draft.company_id)
        allowed_company_concept_ids = build_allowed_company_concept_ids(
            db,
            company_id=draft.company_id,
            catalog_revision_id=getattr(draft, "catalog_revision_id", None),
            company_bundles=snap_bundles,
        )

    extras_list: list[dict] = []
    concept_index_by_key: dict[str, int] = {}
    seen_labels: set[str] = set()
    total_opt_cover = str((draft.fields or {}).get("optional_cover_amount", {}).get("value") or "")

    for idx, line in enumerate(raw_lines):
        if not isinstance(line, dict):
            continue
        label = line.get("raw_label") or line.get("raw_text") or ""
        if not label:
            continue
        norm_label = re.sub(r"\s+", " ", label).strip()
        if norm_label.lower() in seen_labels:
            continue
        # Reject pure amounts, tariff markers, base policy titles, accounting rows, or negative flags
        if re.match(r"^[:\-•*+~]?\s*(?:RM|MYR)?\s*[\d,]+(?:\.\d{1,2})?\s*(?:[TtNn]{1,2}|%)?\s*$", norm_label, re.IGNORECASE):
            continue
        if (
            re.match(r"^(?:total|basic contribution|gross contribution|total contribution|takaful contribution|\+ additional|\- ncd|\+ service tax|\+ stamp duty|quotation type|agent code|takaful scheme|insurance scheme|agreed value|market value|acceptance of any|this quotation|endorsement attaching|cbc regulation)\b", norm_label, re.IGNORECASE)
            and not has_named_rider_in_accounting_line(norm_label)
        ):
            continue
        if re.search(r"[:=\-]?\s*(?:no|tidak|false)\b", norm_label, re.IGNORECASE):
            continue
        if line.get("line_kind") in {"narrative", "pds_narrative"} or line.get("source_scope") == "pds":
            continue
        if is_base_auto365_policy_label(norm_label) or is_spurious_benefit_line(norm_label):
            continue

        # Check if user explicitly dismissed this detected line
        dismissed_lines = (draft.display_options or {}).get("dismissed_extracted_lines", [])
        line_id = line.get("line_id") or ""
        if (line_id and line_id in dismissed_lines) or norm_label in dismissed_lines or norm_label.lower() in [d.lower() for d in dismissed_lines if isinstance(d, str)]:
            continue

        seen_labels.add(norm_label.lower())

        raw_cov_limit = line.get("coverage_limit")
        cov_limit = ""
        if isinstance(raw_cov_limit, str) and raw_cov_limit.strip():
            cov_limit = raw_cov_limit.strip()
        elif isinstance(raw_cov_limit, (int, float)):
            cov_limit = f"{raw_cov_limit:,.2f}" if raw_cov_limit != int(raw_cov_limit) else f"{int(raw_cov_limit):,}"

        raw_cost = line.get("premium_cost")
        cost = ""
        if isinstance(raw_cost, str) and raw_cost.strip():
            cost = raw_cost.strip()
        elif isinstance(raw_cost, (int, float)):
            cost = f"{raw_cost:,.2f}" if raw_cost != int(raw_cost) else f"{int(raw_cost):,}"

        typed_val = line.get("extracted_value") or {}
        if not cost and isinstance(typed_val, dict) and typed_val.get("semantic_role") == "premium":
            cost = str(typed_val.get("value") or "")
        if not cov_limit and isinstance(typed_val, dict) and typed_val.get("semantic_role") in {"limit", "insured_limit"}:
            cov_limit = str(typed_val.get("value") or "")

        # Clean cost and limit to avoid showing false limit matching cost
        is_plan = bool(re.search(r"\b(plan|tier|level|package|option)\s*\d+\b", label + " " + cov_limit, re.I))
        clean_lim_str = re.sub(r"[^0-9.]", "", cov_limit)
        clean_cost_str = re.sub(r"[^0-9.]", "", cost)
        if clean_lim_str and clean_cost_str:
            try:
                l_n = float(clean_lim_str)
                c_n = float(clean_cost_str)
                if abs(l_n - c_n) <= 0.01 or l_n == 0:
                    cov_limit = ""
                elif is_plan and l_n < 100:
                    # Single-digit plan tier numbers (e.g. Plan 4) are not coverage sums insured
                    cov_limit = ""
            except Exception:
                pass
        elif is_plan and clean_lim_str:
            try:
                l_n = float(clean_lim_str)
                if l_n < 100:
                    cov_limit = ""
            except Exception:
                pass

        mappings = line.get("candidate_mappings") or []
        first_map = mappings[0] if mappings else {}
        concept_id = first_map.get("concept_id")
        concept_key = first_map.get("concept_key") or ""

        linked_cur_sel = selection_by_source_line_id.get(str(line_id or ""))
        if linked_cur_sel is not None and linked_cur_sel.concept_id:
            linked_c = concepts_by_id.get(str(linked_cur_sel.concept_id))
            if linked_c is not None:
                concept_id = linked_c.id
                concept_key = linked_c.concept_key
        elif is_foreign_exclusive_bundle_concept(
            concept_id,
            allowed_company_concept_ids,
            concepts_by_id=concepts_by_id,
            concept_key_hint=concept_key,
        ):
            remapped_bundle = match_bundle_for_text(label, snap_bundles, catalog_name=snap_catalog_name)
            if remapped_bundle is not None and getattr(remapped_bundle, "primary_concept_id", None):
                remapped_c = concepts_by_id.get(str(remapped_bundle.primary_concept_id))
                if remapped_c is not None:
                    concept_id = remapped_c.id
                    concept_key = remapped_c.concept_key
                else:
                    concept_id = remapped_bundle.primary_concept_id
                    concept_key = ""
            else:
                concept_id = None
                concept_key = ""

        concept = concepts_by_id.get(str(concept_id)) if concept_id else concepts_by_key.get(concept_key)
        disp_ovr = (getattr(concept, "display_overrides", {}) or {}) if concept else {}
        show_cov = True
        if disp_ovr.get("enabled") and disp_ovr.get("showCoverage") is False:
            show_cov = False
        elif disp_ovr.get("showCoverage") is False:
            show_cov = False

        if not show_cov:
            cov_limit = ""
            label = re.sub(r"\s*\(RM\s*[\d,.]+\)", "", label, flags=re.I).strip()
        else:
            # Strip false (RM \d+) suffix if attached to a plan tier name (e.g. Plan 4 (RM 4))
            label = re.sub(r"(\bplan\s*\d+)\s*\(RM\s*[\d,.]+\)", r"\1", label, flags=re.I).strip()

        is_applied = False
        selection_id = None
        if linked_cur_sel is not None:
            is_applied = True
            selection_id = linked_cur_sel.id
        elif concept_id and str(concept_id) in selection_concepts:
            is_applied = True
            selection_id = selection_concepts[str(concept_id)].id

        is_optional = bool(line.get("is_optional_cover")) or line.get("section") == "Optional Covers" or bool(cost)

        source_kind = "gemini_vision" if "gemini" in str(line.get("line_id", "")) else "native_pdf"
        entry_payload = {
            "id": line.get("line_id") or f"ext_{idx}",
            "label": label,
            "raw_text": line.get("raw_text") or label,
            "coverage_limit": cov_limit,
            "cost": cost,
            "is_optional_cover": is_optional,
            "concept_key": concept_key,
            "concept_id": concept_id,
            "is_applied": is_applied,
            "selection_id": selection_id,
            "display_overrides": disp_ovr,
            "show_coverage": show_cov,
            "source": source_kind,
        }
        if concept_key and concept_key in concept_index_by_key:
            prev_idx = concept_index_by_key[concept_key]
            prev = extras_list[prev_idx]
            prev_rank = (1 if prev["is_applied"] else 0, 1 if prev["source"] == "gemini_vision" else 0, 1 if prev["cost"] else 0, 1 if prev["coverage_limit"] else 0)
            curr_rank = (1 if is_applied else 0, 1 if source_kind == "gemini_vision" else 0, 1 if cost else 0, 1 if cov_limit else 0)
            if curr_rank > prev_rank:
                extras_list[prev_idx] = entry_payload
            continue
        if concept_key:
            concept_index_by_key[concept_key] = len(extras_list)
        extras_list.append(entry_payload)

    calc_extras_sum = Decimal("0.00")
    for e in extras_list:
        c_str = re.sub(r"[^0-9.]", "", str(e.get("cost") or ""))
        if c_str:
            try:
                val = Decimal(c_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if val > Decimal("0.00"):
                    calc_extras_sum += val
            except (InvalidOperation, ValueError):
                pass

    if calc_extras_sum > Decimal("0.00"):
        try:
            cur_clean = re.sub(r"[^0-9.]", "", total_opt_cover) if total_opt_cover else ""
            cur_tot = Decimal(cur_clean).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if cur_clean else Decimal("0.00")
            if cur_tot == Decimal("0.00") or cur_tot > (calc_extras_sum * Decimal("5")):
                total_opt_cover = f"{calc_extras_sum:,.2f}"
        except Exception:
            total_opt_cover = f"{calc_extras_sum:,.2f}"

    return {
        "detected_package": {
            "name": detected_package_name,
            "matching_package_id": matched_tier_id,
            "is_active_tier": any(pt.get("is_current") for pt in pkg_tiers if pt.get("package_id") == matched_tier_id) if matched_tier_id else False,
        },
        "total_optional_cover_amount": total_opt_cover,
        "extras": extras_list,
        "detected_packs": detected_packs,
    }



def _workspace_packs(
    db,
    draft: QuotationDraft,
    *,
    offerings: list[CatalogOffering] | None = None,
    concepts: list[BenefitConcept] | None = None,
) -> list[dict]:
    """Add-on bundles with their plan ladder, for the sessions add-ons manager."""
    if not draft.catalog_revision_id:
        return []
    packages = list(
        db.scalars(
            select(BenefitPackage).where(
                BenefitPackage.catalog_revision_id == draft.catalog_revision_id,
                BenefitPackage.package_kind == "addon_bundle",
                BenefitPackage.status == "active",
            )
        ).all()
    )
    if not packages:
        return []
    package_ids = {item.id for item in packages}
    plans = (
        list(
            db.scalars(
                select(BenefitPackagePlan).where(
                    BenefitPackagePlan.package_id.in_(package_ids),
                    BenefitPackagePlan.status == "active",
                )
            ).all()
        )
        if package_ids
        else []
    )
    plan_ids = {item.id for item in plans}
    items = (
        list(
            db.scalars(
                select(BenefitPackagePlanItem).where(BenefitPackagePlanItem.plan_id.in_(plan_ids))
            ).all()
        )
        if plan_ids
        else []
    )
    offerings_map = {
        item.id: item
        for item in (
            offerings
            if offerings is not None
            else db.scalars(
                select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
            ).all()
        )
    }
    concepts_map = {
        item.id: item
        for item in (concepts if concepts is not None else db.scalars(select(BenefitConcept)).all())
    }
    result: list[dict] = []
    for package in sorted(packages, key=lambda item: (int(item.sort_order or 0), item.id)):
        plan_rows = []
        for plan in sorted(plans, key=lambda item: (int(item.sort_order or 0), item.id)):
            if plan.package_id != package.id:
                continue
            members = []
            for item in sorted(items, key=lambda row: (int(row.sort_order or 0), row.id)):
                if item.plan_id != plan.id:
                    continue
                offering = offerings_map.get(item.offering_id)
                label = None
                if offering:
                    concept = concepts_map.get(offering.concept_id) if offering.concept_id else None
                    label = offering.label_override or (concept.label if concept else None)
                members.append({
                    "offering_id": item.offering_id,
                    "label": label or "Benefit",
                    "typed_value_override": item.typed_value_override,
                })
            plan_rows.append({
                "plan_id": plan.id,
                "plan_key": plan.plan_key,
                "name": plan.name,
                "sort_order": plan.sort_order,
                "members": members,
            })
        result.append({
            "package_id": package.id,
            "package_key": package.package_key,
            "name": package.name,
            "plans": plan_rows,
        })
    return result



def _workspace_package_tiers(
    db,
    draft: QuotationDraft,
    *,
    revision: BenefitCatalogRevision | None = None,
    catalog: BenefitCatalog | None = None,
    offerings: list[CatalogOffering] | None = None,
) -> list[dict]:
    """Comprehensive package tiers for the pinned catalog revision / company (AmAssurance-style).

    When a catalog revision is pinned on the draft, tiers are the active comprehensive
    packages belonging to that revision. When no revision is pinned yet, falls back
    to iterating company catalogs and picking their newest published revision.
    """
    if draft.catalog_revision_id:
        revision = revision or db.get(BenefitCatalogRevision, draft.catalog_revision_id)
        if revision is not None:
            catalog = catalog or db.get(BenefitCatalog, revision.catalog_id)
            packages = [
                item for item in db.scalars(
                    select(BenefitPackage).where(
                        BenefitPackage.catalog_revision_id == revision.id,
                        BenefitPackage.package_kind == "comprehensive",
                        BenefitPackage.status == "active",
                    )
                ).all()
                if item.catalog_revision_id == revision.id
                and item.package_kind == "comprehensive"
                and item.status == "active"
            ]
            if packages:
                packages.sort(key=lambda item: (int(item.sort_order or 0), item.name.casefold()))
                valid_ids = {item.id for item in packages}
                current_pkg_id = None
                if getattr(draft, "package_id", None) and draft.package_id in valid_ids:
                    current_pkg_id = draft.package_id
                elif catalog and catalog.package_id and catalog.package_id in valid_ids:
                    current_pkg_id = catalog.package_id
                else:
                    current_pkg_id = packages[0].id

                # If this catalog revision has only 1 package, check if the insurer has sibling package catalogs
                # under the same vehicle category and engine type (e.g. AmAssurance Auto365 tiers: Lite, Plus, Premier, All-Inclusive)
                if len(packages) == 1 and catalog and catalog.company_id:
                    sibling_catalogs = [
                        item for item in db.scalars(
                            select(BenefitCatalog).where(
                                BenefitCatalog.company_id == catalog.company_id,
                                BenefitCatalog.status != "archived",
                                BenefitCatalog.id != catalog.id,
                            )
                        ).all()
                        if item.company_id == catalog.company_id
                        and item.status != "archived"
                        and item.package_id is not None
                        and (not catalog.vehicle_category_id or item.vehicle_category_id == catalog.vehicle_category_id)
                        and (item.engine_type or "ice") == (catalog.engine_type or "ice")
                        and (not catalog.coverage_type_id or item.coverage_type_id == catalog.coverage_type_id)
                    ]
                    if sibling_catalogs:
                        all_sibling_cats = [catalog] + sibling_catalogs
                        all_package_tiers: list[dict] = []
                        target_active_pkg_id = draft.package_id or catalog.package_id or packages[0].id
                        other_cat_ids = [sc.id for sc in sibling_catalogs]
                        other_revs_all = list(
                            db.scalars(
                                select(BenefitCatalogRevision)
                                .where(
                                    BenefitCatalogRevision.catalog_id.in_(other_cat_ids),
                                    BenefitCatalogRevision.state != "archived",
                                )
                                .order_by(BenefitCatalogRevision.revision_number.desc())
                            ).all()
                        )
                        rev_by_cat: dict[str, BenefitCatalogRevision] = {catalog.id: revision}
                        for r in other_revs_all:
                            prev_r = rev_by_cat.get(r.catalog_id)
                            if prev_r is None:
                                rev_by_cat[r.catalog_id] = r
                            elif prev_r.state != "published" and r.state == "published":
                                rev_by_cat[r.catalog_id] = r
                        rev_ids = [r.id for sc in all_sibling_cats if (r := rev_by_cat.get(sc.id)) is not None]
                        other_rev_ids = [rid for rid in rev_ids if rid != revision.id]
                        pkgs_by_rev: dict[str, list[BenefitPackage]] = {revision.id: packages}
                        offs_by_rev: dict[str, list[CatalogOffering]] = {}
                        if other_rev_ids:
                            for p in db.scalars(
                                select(BenefitPackage).where(
                                    BenefitPackage.catalog_revision_id.in_(other_rev_ids),
                                    BenefitPackage.package_kind == "comprehensive",
                                    BenefitPackage.status == "active",
                                )
                            ).all():
                                pkgs_by_rev.setdefault(p.catalog_revision_id, []).append(p)
                        if rev_ids:
                            for o in db.scalars(
                                select(CatalogOffering).where(
                                    CatalogOffering.catalog_revision_id.in_(rev_ids),
                                    CatalogOffering.status.in_(["active", "compatibility"]),
                                )
                            ).all():
                                offs_by_rev.setdefault(o.catalog_revision_id, []).append(o)
                        for sc in all_sibling_cats:
                            sc_rev = rev_by_cat.get(sc.id)
                            if not sc_rev:
                                continue
                            sc_pkgs = [
                                p for p in pkgs_by_rev.get(sc_rev.id, [])
                                if p.catalog_revision_id == sc_rev.id
                                and p.package_kind == "comprehensive"
                                and p.status == "active"
                            ]
                            sc_offerings = [
                                o for o in offs_by_rev.get(sc_rev.id, [])
                                if o.catalog_revision_id == sc_rev.id
                                and o.status in {"active", "compatibility"}
                            ]
                            for p in sc_pkgs:
                                p_offs = [o for o in sc_offerings if o.applies_to_type != "package" or o.applies_to_id == p.id]
                                def_count = sum(1 for o in p_offs if o.role == "included" or (o.role is None and o.offering_kind == "base"))
                                add_count = sum(1 for o in p_offs if o.role in {"addon_option", "bundle_component"})
                                all_package_tiers.append({
                                    "package_id": p.id,
                                    "package_key": p.package_key,
                                    "name": p.name,
                                    "sort_order": int(p.sort_order or 0),
                                    "catalog_id": sc.id,
                                    "catalog_revision_id": sc_rev.id,
                                    "defaults_count": def_count,
                                    "addons_count": add_count,
                                    "is_current": p.id == target_active_pkg_id or draft.catalog_revision_id == sc_rev.id,
                                })
                        if len(all_package_tiers) > 1:
                            all_package_tiers.sort(key=lambda item: (item["sort_order"], item["name"].casefold()))
                            return all_package_tiers

                active_offerings = [
                    item
                    for item in (
                        offerings
                        if offerings is not None
                        else db.scalars(
                            select(CatalogOffering).where(
                                CatalogOffering.catalog_revision_id == revision.id,
                                CatalogOffering.status.in_(["active", "compatibility"]),
                            )
                        ).all()
                    )
                    if item.catalog_revision_id == revision.id
                    and item.status in {"active", "compatibility"}
                ]
                tiers: list[dict] = []
                for package in packages:
                    pkg_offerings = [
                        item for item in active_offerings
                        if item.applies_to_type != "package" or item.applies_to_id == package.id
                    ]
                    def_count = sum(
                        1 for item in pkg_offerings
                        if item.role == "included" or (item.role is None and item.offering_kind == "base")
                    )
                    add_count = sum(
                        1 for item in pkg_offerings
                        if item.role in {"addon_option", "bundle_component"}
                    )
                    tiers.append({
                        "package_id": package.id,
                        "package_key": package.package_key,
                        "name": package.name,
                        "sort_order": int(package.sort_order or 0),
                        "catalog_id": catalog.id if catalog else "",
                        "catalog_revision_id": revision.id,
                        "defaults_count": def_count,
                        "addons_count": add_count,
                        "is_current": package.id == current_pkg_id,
                    })
                return tiers

    if not draft.company_id:
        return []
    catalogs = [
        item for item in db.scalars(
            select(BenefitCatalog).where(
                BenefitCatalog.company_id == draft.company_id,
                BenefitCatalog.status.in_(["active", "published"]),
            )
        ).all()
        if item.company_id == draft.company_id and item.status in {"active", "published"}
    ]
    if draft.product_id:
        catalogs = [item for item in catalogs if not item.product_id or item.product_id == draft.product_id]
    if not catalogs:
        return []

    tiers = []
    for catalog in catalogs:
        revs = [
            item for item in db.scalars(
                select(BenefitCatalogRevision).where(
                    BenefitCatalogRevision.catalog_id == catalog.id,
                    BenefitCatalogRevision.state == "published",
                )
            ).all()
            if item.catalog_id == catalog.id and item.state == "published"
        ]
        if not revs:
            continue
        revision = max(revs, key=lambda item: (int(item.revision_number), str(item.id)))
        rev_packages = [
            item for item in db.scalars(
                select(BenefitPackage).where(
                    BenefitPackage.catalog_revision_id == revision.id,
                    BenefitPackage.package_kind == "comprehensive",
                    BenefitPackage.status == "active",
                )
            ).all()
            if item.catalog_revision_id == revision.id
            and item.package_kind == "comprehensive"
            and item.status == "active"
        ]
        package = None
        if catalog.package_id:
            package = next((p for p in rev_packages if p.id == catalog.package_id), None)
            if package is None:
                package = db.get(BenefitPackage, catalog.package_id)
        elif rev_packages:
            package = min(rev_packages, key=lambda p: (int(p.sort_order or 0), p.name.casefold()))
        if package is None:
            continue

        offerings = [
            item for item in db.scalars(
                select(CatalogOffering).where(
                    CatalogOffering.catalog_revision_id == revision.id,
                    CatalogOffering.status.in_(["active", "compatibility"]),
                )
            ).all()
            if item.catalog_revision_id == revision.id
            and item.status in {"active", "compatibility"}
        ]
        pkg_offerings = [
            item for item in offerings
            if item.applies_to_type != "package" or item.applies_to_id == package.id
        ]
        def_count = sum(
            1 for item in pkg_offerings
            if item.role == "included" or (item.role is None and item.offering_kind == "base")
        )
        add_count = sum(
            1 for item in pkg_offerings
            if item.role in {"addon_option", "bundle_component"}
        )
        tiers.append({
            "package_id": package.id,
            "package_key": package.package_key,
            "name": package.name,
            "sort_order": int(package.sort_order or 0),
            "catalog_id": catalog.id,
            "catalog_revision_id": revision.id,
            "defaults_count": def_count,
            "addons_count": add_count,
            "is_current": draft.catalog_revision_id == revision.id,
        })
    tiers.sort(key=lambda item: (item["sort_order"], item["name"].casefold()))
    return tiers



def template_selection_impact(
    db,
    user,
    session_id: str,
    *,
    template_revision_id: str,
    base_revision: int,
) -> dict:
    """Preview the deterministic effects of pinning another master revision."""
    _session, draft = _session_and_draft(db, user, session_id)
    if not _is_valid_uuid_for_db(db, template_revision_id):
        raise AppError("Choose a published template revision.", 422)
    target = db.get(TemplateRevision, template_revision_id)
    if target is None or target.state not in {"published", "compatibility"}:
        raise AppError("Choose a published template revision.", 422)
    changed = draft.template_revision_id != target.id
    resets_layout = changed and any((
        draft.layout_override is not None,
        draft.layout_override_template_id,
        draft.layout_override_template_revision_id,
        draft.layout_override_base_hash,
    ))
    return {
        "current_template_revision_id": draft.template_revision_id,
        "target": {
            "template_id": target.template_id,
            "template_revision_id": target.id,
            "revision_number": target.revision_number,
            "name": str((target.config or {}).get("template_name") or "Published template"),
            "config_hash": target.config_hash,
        },
        "will_reset_layout_override": resets_layout,
        "requires_confirmation": changed,
        "messages": [
            "The quotation-specific layout will reset because it belongs to another template revision."
        ] if resets_layout else [],
    }

