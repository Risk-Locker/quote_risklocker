"""Write-side workspace optimistic patch mutation engine."""

from __future__ import annotations

import contextlib
import re
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer, load_only
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.domain.benefit_pricing import (
    parse_money_decimal,
    reconcile_selections_premium_delta,
    selection_applied_to_premium,
)
from app.domain.benefits import (
    BenefitValue,
    CostStatus,
    MoneyAmount,
    ReviewedBenefitState,
    SourceLineDisposition,
    normalize_cost_status,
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
    InsuranceTenure,
    OutputTemplateConfig,
    QuotationDraft,
    Session,
    TemplateRevision,
    TenureComparisonEntry,
    TrackedVehicle,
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
from app.extraction.benefit_lines import is_spurious_benefit_line




from app.services.workspace_common import (
    SCALAR_DECISIONS, SELECTION_KEY_RE, _UUID_RE, _is_valid_uuid_for_db, BUSINESS_ROLES, PIN_SENSITIVE_FIELDS,
    MONEY_FIELDS, DATE_FIELDS, TOTAL_SOURCES,
    _utcnow, _require_business_user, _session_and_draft, _rows_for_draft,
    _template_for_draft, _field_summary, generation_blockers
)


__all__ = ['_locked_draft', '_validate_selection_key', '_selection_by_key', '_decision_by_line', '_line_belongs_to_draft', '_apply_scalar_decision', '_normalize_edited_value', '_recompute_total', '_draft_field_text', '_sync_detected_company', '_reset_catalog_pin', '_reset_draft_benefits_for_catalog', '_reconcile_catalog_pin', '_apply_pin_catalog', '_apply_select_package_tier', '_apply_reset_benefits', '_safe_concept_id', '_safe_source_line_id', '_safe_package_plan_id', '_apply_custom_benefit', '_draft_selections_with_pending', '_resolve_selection', '_apply_select_catalog_offering', '_apply_benefit_update', '_apply_revert_benefit', '_drop_plan_selection', '_apply_select_package_plan', '_apply_remove_package_plan', '_apply_source_disposition', '_apply_layout_override', '_apply_template_selection', 'apply_workspace_patch']


def _locked_draft(db, user, draft_id: str) -> QuotationDraft:
    _require_business_user(user)
    draft = db.scalar(
        select(QuotationDraft).where(QuotationDraft.id == draft_id).with_for_update()
    )
    if not draft or draft.id != draft_id or draft.deleted_at:
        raise AppError("Draft not found.", 404)
    return draft



def _validate_selection_key(value: Any) -> str:
    key = str(value or "").strip().lower()
    if not SELECTION_KEY_RE.fullmatch(key):
        raise AppError("Selection key must use lowercase letters, numbers, dots, colons, underscores, or dashes.", 422)
    return key



def _selection_by_key(db, draft_id: str, selection_key: str) -> DraftBenefitSelection | None:
    for selection in _rows_for_draft(db, DraftBenefitSelection, draft_id):
        if selection.selection_key == selection_key:
            return selection
    return None



def _decision_by_line(db, draft_id: str, source_line_id: str) -> DraftSourceLineDecision | None:
    for decision in _rows_for_draft(db, DraftSourceLineDecision, draft_id):
        if decision.source_line_id == source_line_id:
            return decision
    return None



def _line_belongs_to_draft(db, draft: QuotationDraft, source_line_id: str) -> ExtractionBenefitLine:
    line = db.get(ExtractionBenefitLine, source_line_id)
    if not line:
        raise AppError("Source benefit line not found.", 404)
    extraction = db.scalar(
        select(ExtractionRecord).where(ExtractionRecord.uploaded_file_id == draft.uploaded_file_id)
    )
    if not extraction or extraction.id != line.extraction_record_id:
        raise AppError("Source benefit line does not belong to this quotation.", 422)
    return line



def _apply_scalar_decision(db, draft: QuotationDraft, user, operation: dict) -> str:
    field_name = str(operation.get("field") or "").strip()
    decision = str(operation.get("decision") or "")
    current_fields = dict(draft.fields or {})
    if field_name not in current_fields:
        if re.match(r"^[a-zA-Z0-9_-]+$", field_name):
            current_fields[field_name] = {"value": None, "status": "ready", "message": ""}
            draft.fields = current_fields
        else:
            raise AppError("Scalar field was not found.", 422)
    if decision not in SCALAR_DECISIONS:
        raise AppError("Scalar decision is invalid.", 422)
    fields = draft.fields
    field = deepcopy(fields[field_name] if isinstance(fields[field_name], dict) else {"value": fields[field_name]})
    original = field.get("value")
    if "detected_value" not in field or field.get("detected_value") is None:
        field["detected_value"] = original
    if decision == "edit":
        if "value" not in operation:
            raise AppError("Edited fields require a value.", 422)
        next_val = _normalize_edited_value(field_name, operation.get("value"))
        if field_name == "coverage_type":
            curr_comp = _draft_field_text(draft, "insurance_company").lower()
            if (
                ("mmip" in curr_comp or "motor insurance pool" in curr_comp)
                and str(next_val or "").strip().upper() not in {"", "N/A", "TBA"}
            ):
                next_val = "Third Party"
        field["value"] = next_val
        field["status"] = "ready"
        field["message"] = ""
        field["source"] = "manual"
        if field_name == "insurance_company" and next_val:
            low_comp = str(next_val).lower()
            if (
                ("mmip" in low_comp or "motor insurance pool" in low_comp)
                and not isinstance((draft.scalar_decisions or {}).get("coverage_type"), dict)
            ):
                fields["coverage_type"] = {"value": "Third Party", "status": "ready", "message": "", "source": "mmip_rule"}
    elif decision == "clear":
        field["value"] = None
        field["status"] = "ready"
        field["message"] = ""
        field["source"] = "manual"
        if field_name == "premium":
            for p_alias in ("coverage_premium", "basic_premium_vehicle", "motor_premium", "total_payable", "premium_due"):
                if p_alias in fields:
                    alias_entry = deepcopy(fields[p_alias] if isinstance(fields[p_alias], dict) else {"value": fields[p_alias]})
                    alias_entry["value"] = None
                    alias_entry["status"] = "ready"
                    alias_entry["message"] = ""
                    alias_entry["source"] = "manual"
                    fields[p_alias] = alias_entry
    elif decision == "confirm":
        if "value" in operation and operation.get("value") not in {None, ""}:
            field["value"] = _normalize_edited_value(field_name, operation.get("value"))
        if field.get("value") in {None, ""}:
            field["value"] = None
            decision = "clear"
        field["status"] = "ready"
        field["message"] = ""
    else:
        field["status"] = "check_needed"
        field["message"] = "Please check this value."
    fields[field_name] = field
    decisions = draft.scalar_decisions
    decisions[field_name] = {
        "decision": decision,
        "decided_by": user.id,
        "decided_at": _utcnow().isoformat(),
    }
    # // RL-DISABLED correction_memory — disabled 2026-09-08; restore when semantic provenance and context-aware learning are implemented
    if decision == "edit" and field_name in PIN_SENSITIVE_FIELDS:
        _reconcile_catalog_pin(db, draft, changed_field=field_name)
    if field_name in TOTAL_SOURCES or (field_name == "total_amount" and decision == "clear"):
        _recompute_total(fields, decisions, user, draft=draft, db=db)
    return f"fields.{field_name}"



def _normalize_edited_value(field_name: str, raw) -> str | None:
    if raw is None:
        return None
    raw_str = str(raw)
    stripped = raw_str.strip()
    if stripped == "":
        return ""
    upper_s = stripped.upper()
    if field_name == "excess_amount":
        if upper_s in {"N/A", "NA"}:
            return "N/A"
        if upper_s in {"TBA", "NIL", "-"}:
            return upper_s
        normalized = normalize_money(raw_str)
        return normalized if normalized is not None else stripped
    if field_name in MONEY_FIELDS:
        normalized = normalize_money(raw_str)
        if normalized is None:
            raise AppError("Enter a valid RM amount.", 422)
        return normalized
    if field_name in DATE_FIELDS:
        if upper_s in {"N/A", "NA"}:
            return "N/A"
        if upper_s == "TBA":
            return "TBA"
        normalized = normalize_date(raw_str)
        if normalized is not None:
            return normalized
        raise AppError("Enter a valid date, for example 06-12-2026 or 6 December 2026.", 422)
    if field_name in {"ncd_percent", "ncd_percentage"}:
        if upper_s in {"N/A", "NA"}:
            return "N/A"
        if upper_s == "TBA":
            return "TBA"
        text = re.sub(r"[^0-9.]", "", raw_str)
        if text and text.count(".") <= 1:
            return text
        return stripped
    if field_name == "motor_discount_pct":
        from app.domain.motor.discount_calculator import clamp_discount_pct

        return f"{clamp_discount_pct(raw):.2f}"
    if field_name == "valuation_type":
        low_s = stripped.lower()
        if upper_s in {"N/A", "NA"}:
            return "N/A"
        if upper_s == "TBA":
            return "TBA"
        if any(tok in low_s for tok in ("agreed", "dipersetujui", "market", "pasaran", "not applicable", "not_applicable", "tidak berkenaan")):
            return normalize_valuation_type(raw_str)
        return stripped
    if field_name in {"chassis_no", "engine_no"}:
        return re.sub(r"[^A-Z0-9]", "", upper_s)
    return stripped



def _extract_decimal_field(fields: dict, *names: str) -> Decimal | None:
    for name in names:
        field = fields.get(name)
        value = field.get("value") if isinstance(field, dict) else field
        if value is not None and str(value).strip():
            try:
                return Decimal(str(value).replace(",", "").strip())
            except (InvalidOperation, TypeError, ValueError):
                continue
    return None


def _is_fee_included(fields: dict, draft: QuotationDraft | None, key: str) -> bool:
    raw = fields.get(key)
    val = raw.get("value") if isinstance(raw, dict) else raw
    if val is None and draft and draft.display_options:
        val = draft.display_options.get(key)
    if val is None:
        return True
    return str(val).strip().lower() not in {"false", "0", "no"}


def _recompute_total(fields: dict, decisions: dict, user, draft: QuotationDraft | None = None, db=None) -> None:
    from app.domain.quote_sync_engine import is_manual_cleared_field, sync_draft_motor_premium_aliases

    if is_manual_cleared_field(fields, "premium", scalar_decisions=decisions):
        base_prem = None
    else:
        base_prem = _extract_decimal_field(fields, "premium", "coverage_premium", "basic_premium_vehicle")
    if base_prem is None:
        manual_tot = _extract_decimal_field(fields, "total_amount")
        if manual_tot is not None:
            fields["total_amount"] = {"value": f"{manual_tot:.2f}", "status": "ready", "message": ""}
            decisions["total_amount"] = {
                "decision": "edit",
                "decided_by": user.id,
                "decided_at": _utcnow().isoformat(),
            }
            return

        fields["total_amount"] = {
            "value": None,
            "status": "check_needed",
            "message": "Add the motor premium to compute the total payable.",
        }
        decisions["total_amount"] = {
            "decision": "keep_check_needed",
            "decided_by": user.id,
            "decided_at": _utcnow().isoformat(),
        }
        return

    sync_draft_motor_premium_aliases(fields, base_prem, allow_zero=True)
    rt_val = (
        (_extract_decimal_field(fields, "roadtax", "road_tax_amount") or Decimal("0.00"))
        if _is_fee_included(fields, draft, "include_road_tax")
        else Decimal("0.00")
    )
    sf_val = (
        (_extract_decimal_field(fields, "service_fee", "runner_fee") or Decimal("0.00"))
        if _is_fee_included(fields, draft, "include_runner_fee")
        else Decimal("0.00")
    )

    from app.domain.motor.currency_rounding import apply_5sen_ceiling_rounding
    from app.domain.motor.discount_calculator import calculate_motor_discount

    round_tot = bool((draft.display_options or {}).get("round_total", False)) if draft else False
    pct_val = _extract_decimal_field(fields, "motor_discount_pct") or Decimal("0.00")
    flat_val = _extract_decimal_field(fields, "quotation_discount") or Decimal("0.00")
    disc_bd = calculate_motor_discount(base_prem, pct_val, flat_val)
    prev_pct_node = fields.get("motor_discount_pct") if isinstance(fields.get("motor_discount_pct"), dict) else {}
    prev_flat_node = fields.get("quotation_discount") if isinstance(fields.get("quotation_discount"), dict) else {}
    fields["motor_discount_pct"] = {**prev_pct_node, "value": f"{disc_bd.motor_discount_pct:.2f}", "status": "ready", "message": ""}
    fields["motor_discount_amount"] = {"value": f"{disc_bd.pct_discount_amount:.2f}", "status": "ready", "message": ""}
    fields["quotation_discount"] = {**prev_flat_node, "value": f"{disc_bd.flat_discount_amount:.2f}", "status": "ready", "message": ""}
    fields["effective_discount"] = {"value": f"{disc_bd.effective_discount:.2f}", "status": "ready", "message": ""}
    fields["net_motor_premium"] = {"value": f"{disc_bd.net_motor_premium:.2f}", "status": "ready", "message": ""}
    if round_tot:
        rounded_net = apply_5sen_ceiling_rounding(disc_bd.net_motor_premium)
        total = apply_5sen_ceiling_rounding(rounded_net + rt_val + sf_val)
    else:
        total = disc_bd.net_total_payable(rt_val, sf_val)
    fields["total_amount"] = {"value": f"{total:.2f}", "status": "ready", "message": ""}
    decisions["total_amount"] = {
        "decision": "confirm",
        "decided_by": user.id,
        "decided_at": _utcnow().isoformat(),
    }



def _draft_field_text(draft: QuotationDraft, *names: str) -> str:
    for name in names:
        raw = (draft.fields or {}).get(name)
        value = raw.get("value") if isinstance(raw, dict) else raw
        if str(value or "").strip():
            return str(value).strip()
    return ""



def _sync_detected_company(db, draft: QuotationDraft) -> None:
    session = db.scalar(select(Session).where(Session.draft_id == draft.id))
    if session is None:
        return
    session.detected_company = _draft_field_text(draft, "insurance_company") or None



def _reset_catalog_pin(draft: QuotationDraft, *, clear_company: bool = True) -> None:
    if clear_company:
        draft.company_id = None
    draft.product_id = None
    draft.tier_id = None
    draft.package_id = None
    draft.catalog_revision_id = None



def _reset_draft_benefits_for_catalog(db, draft: QuotationDraft) -> None:
    if hasattr(db, "execute"):
        db.execute(delete(DraftSourceLineDecision).where(DraftSourceLineDecision.draft_id == draft.id))
        db.execute(delete(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id))
    else:
        for d in _rows_for_draft(db, DraftSourceLineDecision, draft.id):
            db.delete(d)
        for s in _rows_for_draft(db, DraftBenefitSelection, draft.id):
            db.delete(s)
    if hasattr(db, "flush"):
        db.flush()

    rec = db.scalar(select(ExtractionRecord).options(load_only(ExtractionRecord.id)).where(ExtractionRecord.uploaded_file_id == draft.uploaded_file_id))
    if rec:
        lines = list(db.scalars(select(ExtractionBenefitLine).where(ExtractionBenefitLine.extraction_record_id == rec.id)).all())
        for line in lines:
            db.add(DraftSourceLineDecision(
                id=new_id(),
                draft_id=draft.id,
                source_line_id=line.id,
                disposition="unresolved",
            ))
        db.flush()
    initialize_catalog_review(db, draft)
    auto_apply_extracted_benefits(db, draft)
    db.flush()



def _clear_validity_decisions_on_company_change(draft: QuotationDraft) -> None:
    """Drop prior valid_until overrides on company switch so the new insurer rule applies."""
    if not isinstance(draft.scalar_decisions, dict):
        return
    removed = False
    for key in ("valid_until", "quotation_validity"):
        if key in draft.scalar_decisions:
            draft.scalar_decisions.pop(key, None)
            removed = True
    if removed:
        flag_modified(draft, "scalar_decisions")


def _reconcile_catalog_pin(db, draft: QuotationDraft, *, changed_field: str) -> None:
    """Re-resolve the pinned catalog after a staff edit; never guess ambiguous names."""
    prev_company_id = draft.company_id
    if changed_field == "insurance_company":
        name = _draft_field_text(draft, "insurance_company")
        if not name:
            _reset_catalog_pin(draft, clear_company=True)
        else:
            companies = db.scalars(select(InsuranceCompany).where(InsuranceCompany.status == "active")).all()
            matches = [item for item in companies if str(item.name or "").strip().casefold() == name.casefold()]
            if len(matches) == 1:
                if matches[0].id != draft.company_id:
                    draft.company_id = matches[0].id
                    _reset_catalog_pin(draft, clear_company=False)
            else:
                _reset_catalog_pin(draft, clear_company=True)
    elif changed_field in {"product_name", "product"}:
        _reset_catalog_pin(draft, clear_company=False)
    elif changed_field in {"tier_name", "product_tier", "plan_name", "vehicle_type", "vehicle_category", "car_model", "coverage_type", "coverage"}:
        draft.tier_id = None
        draft.package_id = None
        draft.catalog_revision_id = None

    if prev_company_id != draft.company_id:
        _reset_draft_benefits_for_catalog(db, draft)
        _clear_validity_decisions_on_company_change(draft)
    elif changed_field == "insurance_company":
        _clear_validity_decisions_on_company_change(draft)

    _sync_detected_company(db, draft)
    initialize_catalog_review(db, draft)
    auto_apply_extracted_benefits(db, draft)



def _apply_pin_catalog(db, draft: QuotationDraft, user, operation: dict) -> str:
    company_id = str(operation.get("company_id") or "").strip() or None
    product_id = str(operation.get("product_id") or "").strip() or None
    tier_id = str(operation.get("tier_id") or "").strip() or None
    catalog_id = str(operation.get("catalog_id") or "").strip() or None
    if not company_id:
        raise AppError("Choose the insurance company to pin its catalog.", 422)
    company = db.get(InsuranceCompany, company_id)
    if company is None or company.status != "active":
        raise AppError("That insurance company is not active.", 422)

    company_changed = draft.company_id != company.id
    if company_changed:
        _reset_draft_benefits_for_catalog(db, draft)
        _clear_validity_decisions_on_company_change(draft)

    draft.company_id = company.id
    draft.product_id = None
    draft.tier_id = None
    draft.package_id = None
    draft.catalog_revision_id = None
    if product_id:
        product = db.get(InsuranceProduct, product_id)
        if product is None or product.company_id != company.id or product.status != "active":
            raise AppError("That product does not belong to the pinned company.", 422)
        draft.product_id = product.id
    if tier_id:
        if not draft.product_id:
            raise AppError("Select the product before the tier.", 422)
        tier = db.get(InsuranceProductTier, tier_id)
        if tier is None or tier.product_id != draft.product_id or tier.status != "active":
            raise AppError("That tier does not belong to the pinned product.", 422)
        draft.tier_id = tier.id
    if catalog_id:
        # Direct catalog pin (package-tier switch): bypass ambiguous resolution.
        catalog = db.get(BenefitCatalog, catalog_id)
        if catalog is None or catalog.company_id != company.id or catalog.status not in {"active", "published"}:
            raise AppError("That catalog does not belong to the pinned company.", 422)
        if product_id and catalog.product_id and catalog.product_id != product_id:
            raise AppError("That catalog does not belong to the pinned product.", 422)
        if catalog.product_id:
            draft.product_id = catalog.product_id
        if catalog.tier_id:
            draft.tier_id = catalog.tier_id
        revisions = [
            item for item in db.scalars(select(BenefitCatalogRevision)).all()
            if item.catalog_id == catalog.id and item.state == "published"
        ]
        if not revisions:
            raise AppError("That catalog has no published revision.", 409)
        revision = max(revisions, key=lambda item: (int(item.revision_number), str(item.id)))
        draft.catalog_revision_id = revision.id
        seed_base_benefits(db, draft, revision)
    else:
        initialize_catalog_review(db, draft)
    auto_apply_extracted_benefits(db, draft)
    draft.fields["insurance_company"] = {"value": company.name, "status": "ready", "message": ""}
    draft.scalar_decisions["insurance_company"] = {
        "decision": "confirm",
        "decided_by": user.id,
        "decided_at": _utcnow().isoformat(),
    }
    _sync_detected_company(db, draft)
    return "catalog"



def _apply_select_package_tier(db, draft: QuotationDraft, user, operation: dict) -> str:
    if not draft.catalog_revision_id:
        raise AppError("No catalog revision is pinned for this quotation.", 422)
    package_id = str(operation.get("package_id") or "").strip() or None
    if not package_id:
        raise AppError("Choose a package tier to select.", 422)
    package = db.get(BenefitPackage, package_id)
    if package is None or package.package_kind != "comprehensive" or package.status != "active":
        raise AppError("That package tier does not exist or is inactive.", 422)

    # Check if package belongs to currently pinned revision or to a published revision of a sibling catalog
    if package.catalog_revision_id != draft.catalog_revision_id:
        target_rev = db.get(BenefitCatalogRevision, package.catalog_revision_id)
        if target_rev is None or target_rev.state != "published":
            raise AppError("That package tier does not belong to a published catalog revision.", 422)
        target_cat = db.get(BenefitCatalog, target_rev.catalog_id)
        if target_cat is None or target_cat.company_id != draft.company_id:
            raise AppError("That package tier does not belong to the draft's insurer.", 422)
        # Repin to the sibling catalog revision
        draft.catalog_revision_id = target_rev.id
        if target_cat.product_id:
            draft.product_id = target_cat.product_id

    if draft.package_id == package.id:
        return "package_tier"

    draft.package_id = package.id
    for s in _rows_for_draft(db, DraftBenefitSelection, draft.id):
        if s.item_kind == "catalog":
            db.delete(s)

    revision = db.get(BenefitCatalogRevision, draft.catalog_revision_id)
    if revision:
        seed_base_benefits(db, draft, revision)
    auto_apply_extracted_benefits(db, draft)
    return "package_tier"



def _apply_reset_benefits(db, draft: QuotationDraft, user, operation: dict) -> str:
    """Reset all benefit selections back to the clean catalog defaults and auto-applied detections.

    Preserves the draft's pinned insurance company, product, package tier, and template selection.
    """
    for s in _rows_for_draft(db, DraftBenefitSelection, draft.id):
        db.delete(s)
    for d in _rows_for_draft(db, DraftSourceLineDecision, draft.id):
        db.delete(d)

    revision = pin_catalog_context(db, draft)
    if revision:
        seed_base_benefits(db, draft, revision)
    elif draft.catalog_revision_id:
        rev = db.get(BenefitCatalogRevision, draft.catalog_revision_id)
        if rev:
            seed_base_benefits(db, draft, rev)

    auto_apply_extracted_benefits(db, draft)
    return "benefits"



def _safe_concept_id(db, concept_id: str | None) -> str | None:
    if not concept_id:
        return None
    try:
        found = db.get(BenefitConcept, concept_id)
        if found:
            return str(found.id)
        if hasattr(db, "bind") and db.bind is not None:
            return None
    except Exception:
        pass
    return concept_id



def _safe_source_line_id(db, source_line_id: str | None) -> str | None:
    if not source_line_id:
        return None
    try:
        found = db.get(ExtractionBenefitLine, source_line_id)
        if found:
            return str(found.id)
        if hasattr(db, "bind") and db.bind is not None:
            return None
    except Exception:
        pass
    return source_line_id



def _safe_package_plan_id(db, plan_id: str | None) -> str | None:
    if not plan_id:
        return None
    try:
        found = db.get(BenefitPackagePlan, plan_id)
        if found:
            return str(found.id)
        if hasattr(db, "bind") and db.bind is not None:
            return None
    except Exception:
        pass
    return plan_id



def _validate_benefit_typed_value(raw_typed: Any) -> dict[str, Any] | None:
    if raw_typed is None:
        return None
    candidate = dict(raw_typed) if isinstance(raw_typed, dict) else raw_typed
    if isinstance(candidate, dict) and candidate.get("type") == "custom" and not str(candidate.get("display_text") or "").strip():
        candidate["type"] = "text"
    validated = BenefitValue.model_validate(candidate).model_dump(mode="json", exclude_none=True)
    if isinstance(raw_typed, dict):
        if "display_text" in raw_typed and raw_typed.get("display_text") == "":
            validated["display_text"] = ""
        if "hide_limit" in raw_typed and raw_typed.get("hide_limit") is not None:
            validated["hide_limit"] = bool(raw_typed.get("hide_limit"))
    return validated


def _apply_custom_benefit(db, draft: QuotationDraft, user, operation: dict) -> tuple[str, DraftBenefitSelection]:
    key = _validate_selection_key(operation.get("selection_key"))
    label = str(operation.get("label") or "").strip()
    if not label or len(label) > 255:
        raise AppError("Custom benefits require a label of at most 255 characters.", 422)
    has_desc = "description" in operation or "description_override" in operation
    raw_desc = operation.get("description") if "description" in operation else operation.get("description_override")
    clean_desc = str(raw_desc or "").strip()[:1000] if has_desc else ""
    raw_icon = operation.get("icon_hint")
    clean_icon = str(raw_icon or "").strip()[:80]
    try:
        typed_value = _validate_benefit_typed_value(operation.get("typed_value"))
        if typed_value is None and (clean_desc or clean_icon):
            typed_value = {"type": "text", "display_text": ""}
        if typed_value is not None:
            if clean_desc:
                typed_value["description"] = clean_desc
            if clean_icon:
                typed_value["icon_hint"] = clean_icon
        state = ReviewedBenefitState(str(operation.get("state") or "current")).value
        cost_status = normalize_cost_status(operation.get("cost_status"), default=CostStatus.UNKNOWN).value
    except (ValidationError, ValueError) as exc:
        raise AppError("Custom benefit state or typed value is invalid.", 422) from exc
    price = operation.get("price")
    if price is not None:
        try:
            price = MoneyAmount.model_validate(price).model_dump(mode="json", exclude_none=True)
        except ValidationError as exc:
            raise AppError("Custom benefit price is invalid.", 422) from exc
    if state not in {ReviewedBenefitState.CURRENT.value, ReviewedBenefitState.AVAILABLE_ADDON.value}:
        raise AppError("A new custom benefit must be current or an available add-on.", 422)

    source_line_id = _safe_source_line_id(db, operation.get("source_line_id"))
    explicit_concept = bool(operation.get("concept_id") or operation.get("concept_key"))
    concept_id = operation.get("concept_id")
    if not concept_id and operation.get("concept_key"):
        matched_concept = db.scalar(select(BenefitConcept).where(BenefitConcept.concept_key == operation.get("concept_key")))
        if matched_concept:
            concept_id = matched_concept.id
    if not concept_id:
        matched_concept = db.scalar(select(BenefitConcept).where(func.lower(BenefitConcept.label) == label.lower()))
        if matched_concept:
            concept_id = matched_concept.id
    concept_id = _safe_concept_id(db, concept_id)

    if concept_id and state == ReviewedBenefitState.CURRENT.value:
        conflicts = [
            item
            for item in _draft_selections_with_pending(db, draft.id)
            if item.selection_key != key
            and item.concept_id == concept_id
            and item.state == ReviewedBenefitState.CURRENT.value
        ]
        if conflicts:
            if explicit_concept:
                for conflict in conflicts:
                    conflict.state = ReviewedBenefitState.SUPERSEDED.value
                if hasattr(db, "flush"):
                    db.flush()
            else:
                concept_id = None

    existing = _selection_by_key(db, draft.id, key)
    if existing:
        existing.label_override = label
        existing.state = state
        existing.cost_status = cost_status
        existing.typed_value_override = typed_value
        existing.price = price
        existing.selected_by = user.id
        ev_snap = dict(existing.evidence_snapshot or {})
        ev_snap["source"] = "manual"
        ev_snap["manually_edited"] = True
        existing.evidence_snapshot = ev_snap
        flag_modified(existing, "evidence_snapshot")
        if concept_id:
            existing.concept_id = concept_id
        if source_line_id:
            existing.source_line_id = source_line_id
        return f"benefits.{existing.id}", existing

    selection = DraftBenefitSelection(
        id=new_id(),
        draft_id=draft.id,
        selection_key=key,
        source_line_id=source_line_id if source_line_id else None,
        concept_id=concept_id if concept_id else None,
        item_kind="custom",
        state=state,
        cost_status=cost_status,
        label_override=label,
        typed_value_override=typed_value,
        evidence_snapshot={"source": "manual", "manually_edited": True},
        sort_order=int(operation.get("sort_order") or 0),
        selected_by=user.id,
        price=price,
    )
    db.add(selection)
    if hasattr(db, "flush"):
        db.flush()
    return f"benefits.{selection.id}", selection



def _draft_selections_with_pending(db, draft_id: str) -> list[DraftBenefitSelection]:
    deleted_set = set(getattr(db, "deleted", ()) or ())
    rows = [item for item in _rows_for_draft(db, DraftBenefitSelection, draft_id) if item not in deleted_set]
    for pool in (getattr(db, "added", ()), getattr(db, "new", ())):
        for item in pool or ():
            if isinstance(item, DraftBenefitSelection) and item.draft_id == draft_id and item not in deleted_set and item not in rows:
                rows.append(item)
    return rows



def _resolve_selection(db, draft: QuotationDraft, selection_id: str) -> DraftBenefitSelection | None:
    """Resolve a selection by UUID pk or by selection_key (handles pending:catalog:* IDs)."""
    if _UUID_RE.match(selection_id):
        sel = db.get(DraftBenefitSelection, selection_id)
        if sel and sel.draft_id == draft.id:
            return sel
        return None
    # Non-UUID: strip 'pending:' prefix and look up by id or selection_key
    lookup_key = selection_id.removeprefix("pending:")
    for item in _draft_selections_with_pending(db, draft.id):
        if item.id == selection_id or item.selection_key == selection_id or item.selection_key == lookup_key:
            return item
        if lookup_key.startswith("custom:") and item.id == lookup_key.removeprefix("custom:"):
            return item
        if item.selection_key in (lookup_key, f"addon:{lookup_key}", f"default:{lookup_key}"):
            return item
        if lookup_key.startswith("addon:") or lookup_key.startswith("default:") or lookup_key.startswith("concept:"):
            if item.selection_key == lookup_key:
                return item
    return None



def _ensure_selection_row_invariants(selection: DraftBenefitSelection) -> None:
    """Enforce PostgreSQL CHECK constraints on draft_benefit_selections before flush/commit.

    DB constraints (migrations/025_v7_review_state.sql):
      - item_kind IN ('catalog', 'custom')
      - cost_status IN ('included', 'paid', 'foc', 'unknown')
      - CHECK ((item_kind = 'catalog' AND catalog_offering_id IS NOT NULL) OR item_kind = 'custom')
      - CHECK ((item_kind = 'custom' AND label_override IS NOT NULL) OR item_kind = 'catalog')
    """
    if selection.item_kind == "catalog" and not selection.catalog_offering_id:
        selection.item_kind = "custom"
    if selection.item_kind == "custom":
        clean_label = str(selection.label_override or "").strip()
        if not clean_label:
            fallback = str(selection.selection_key or "Custom benefit").strip()
            selection.label_override = (fallback or "Custom benefit")[:255]
    selection.cost_status = normalize_cost_status(
        selection.cost_status,
        default=CostStatus.INCLUDED if selection.state == ReviewedBenefitState.CURRENT.value else CostStatus.PAID,
    ).value


def _reset_conditional_targets_for_trigger(
    db,
    draft: QuotationDraft,
    trigger_concept_id: str | None,
    *,
    trigger_selection: DraftBenefitSelection | None = None,
    force_reset_bundle_target: bool = False,
) -> None:
    """Clear temporary overrides on target benefits when a trigger add-on or bundle changes plan or is removed."""
    if (not trigger_concept_id and trigger_selection is None) or not getattr(draft, "company_id", None):
        return
    target_ids: set[str] = set()
    bundle_target_ids: set[str] = set()
    if trigger_concept_id:
        try:
            conds = list(
                db.scalars(
                    select(CompanyBenefitCondition).where(
                        CompanyBenefitCondition.company_id == draft.company_id,
                        CompanyBenefitCondition.trigger_concept_id == trigger_concept_id,
                        CompanyBenefitCondition.is_active.is_(True),
                    )
                ).all()
            )
            target_ids.update(str(c.target_concept_id) for c in conds if getattr(c, "target_concept_id", None))
        except Exception:
            pass
    try:
        from app.services.bundle_plan_matcher import match_bundle_for_selection
        from app.services.company_benefit_bundle_service import load_active_company_bundles

        for b in load_active_company_bundles(db, draft.company_id):
            trig_set = {str(b.primary_concept_id)} | {str(x) for x in (b.trigger_concept_ids or []) if x}
            is_match = bool(trigger_concept_id and str(trigger_concept_id) in trig_set)
            if not is_match and trigger_selection is not None:
                is_match = match_bundle_for_selection(trigger_selection, None, None, [b]) is b
            if is_match:
                for t in list(getattr(b, "tiers", None) or []):
                    for eff in list(getattr(t, "effects", None) or []):
                        if getattr(eff, "target_concept_id", None):
                            tc_str = str(eff.target_concept_id)
                            target_ids.add(tc_str)
                            bundle_target_ids.add(tc_str)
    except Exception:
        pass
    if not target_ids:
        return
    all_sels = _draft_selections_with_pending(db, draft.id)
    for sel in all_sels:
        if sel.concept_id and str(sel.concept_id) in target_ids:
            ev_s = dict(sel.evidence_snapshot or {}) if isinstance(sel.evidence_snapshot, dict) else {}
            is_manual_target = str(ev_s.get("source") or "").lower() == "manual" or bool(ev_s.get("manually_edited"))
            if is_manual_target:
                if not (force_reset_bundle_target and str(sel.concept_id) in bundle_target_ids):
                    continue
                ev_s.pop("manually_edited", None)
                if str(ev_s.get("source") or "").lower() == "manual":
                    ev_s["source"] = "bundle_reset"
                sel.evidence_snapshot = ev_s
            if sel.item_kind == "catalog":
                sel.label_override = None
            sel.typed_value_override = None
            if sel.cost_status == "bundle_included" or (sel.cost_status == CostStatus.PAID.value and not sel.price):
                sel.cost_status = CostStatus.INCLUDED.value
            if sel.state == ReviewedBenefitState.REMOVED.value and sel.catalog_offering_id:
                has_other_current = any(
                    other.id != sel.id
                    and other.concept_id
                    and other.concept_id == sel.concept_id
                    and other.state == ReviewedBenefitState.CURRENT.value
                    and other.superseded_by_id is None
                    for other in all_sels
                )
                if not has_other_current:
                    sel.state = ReviewedBenefitState.CURRENT.value
            _ensure_selection_row_invariants(sel)


def _clear_bundle_tier_metadata(selection: DraftBenefitSelection) -> None:
    """Clear selected bundle tier and uncertain review metadata when a bundle is unticked/removed."""
    selection.bundle_tier_id = None
    ev = dict(selection.evidence_snapshot or {}) if isinstance(selection.evidence_snapshot, dict) else {}
    for k in ("bundle_id", "plan_tier", "plan_tier_uncertain", "needs_review_reason", "deactivated_by_comparison_sync"):
        ev.pop(k, None)
    selection.evidence_snapshot = ev


def _apply_bundle_tier_fields(
    db,
    draft: QuotationDraft,
    selection: DraftBenefitSelection,
    operation: dict,
    *,
    offering: Any = None,
) -> bool:
    """Apply explicit bundle_tier_id / confirm_plan_tier or auto-bind default tier for bundle selections."""
    from app.models.tables import CompanyBenefitBundleTier
    from app.services.bundle_plan_matcher import match_bundle_for_selection, resolve_bundle_tier
    from app.services.company_benefit_bundle_service import load_active_company_bundles

    changed = False
    ev = dict(selection.evidence_snapshot or {}) if isinstance(selection.evidence_snapshot, dict) else {}

    if "bundle_tier_id" in operation:
        raw_tid = operation.get("bundle_tier_id")
        if raw_tid in (None, ""):
            selection.bundle_tier_id = None
            ev.pop("plan_tier", None)
            ev.pop("plan_tier_uncertain", None)
            ev.pop("needs_review_reason", None)
            selection.evidence_snapshot = ev
            return True
        tier = db.get(CompanyBenefitBundleTier, str(raw_tid))
        if tier is None:
            raise AppError("Bundle plan tier was not found.", 404)
        selection.bundle_tier_id = tier.id
        if not ev.get("manually_edited") and ev.get("source") != "manual":
            if selection.item_kind == "catalog":
                selection.label_override = None
            else:
                bundle_obj = getattr(tier, "bundle", None)
                b_name = getattr(bundle_obj, "name", None) or selection.label_override or "Bundle"
                selection.label_override = (getattr(tier, "display_title", None) or f"{b_name} ({tier.label})").strip()
        ev["bundle_id"] = tier.bundle_id
        ev["plan_tier"] = tier.label
        ev["plan_tier_uncertain"] = False
        ev.pop("needs_review_reason", None)
        ev.pop("deactivated_by_comparison_sync", None)
        selection.evidence_snapshot = ev
        return True

    if operation.get("confirm_plan_tier"):
        ev["plan_tier_uncertain"] = False
        ev.pop("needs_review_reason", None)
        selection.evidence_snapshot = ev
        return True

    if not selection.bundle_tier_id and selection.state == ReviewedBenefitState.CURRENT.value and getattr(draft, "company_id", None):
        bundles = load_active_company_bundles(db, draft.company_id)
        matched_b = match_bundle_for_selection(selection, offering, None, bundles)
        if matched_b is not None:
            tier, is_unc = resolve_bundle_tier(matched_b, selection=selection, offering=offering)
            if tier is not None:
                selection.bundle_tier_id = tier.id
                ev["bundle_id"] = matched_b.id
                ev["plan_tier"] = tier.label
                ev["plan_tier_uncertain"] = is_unc
                if is_unc:
                    ev["needs_review_reason"] = f"Plan level not detected on {matched_b.name} — defaulted to {tier.label}. Please verify."
                else:
                    ev.pop("needs_review_reason", None)
                selection.evidence_snapshot = ev
                changed = True
            if getattr(matched_b, "force_box2", True):
                selection.cost_status = CostStatus.PAID.value
                changed = True
    return changed


def _apply_select_policy_betterment(db, draft: QuotationDraft, user, operation: dict, target_cid: str) -> str:
    """Persist a synthetic `policy:<concept_id>` betterment card selection onto DraftBenefitSelection."""
    concept = db.get(BenefitConcept, target_cid) if target_cid else None
    if not concept:
        raise AppError("Choose a valid benefit concept for this policy card.", 422)

    selections = _draft_selections_with_pending(db, draft.id)
    desired_state = ReviewedBenefitState.CURRENT.value
    if "state" in operation and operation.get("state"):
        try:
            desired_state = ReviewedBenefitState(str(operation.get("state"))).value
        except ValueError as exc:
            raise AppError("Quotation benefit state is invalid.", 422) from exc

    default_cost = CostStatus.INCLUDED if desired_state == ReviewedBenefitState.CURRENT.value else CostStatus.PAID
    cost_status = normalize_cost_status(operation.get("cost_status"), default=default_cost).value
    expected_key = f"policy:{concept.concept_key}"[:160]

    selected = next(
        (item for item in selections if item.concept_id == concept.id or item.selection_key == expected_key),
        None,
    )
    if selected is not None and "state" not in operation:
        desired_state = selected.state

    current_conflicts = [
        item for item in selections
        if item.concept_id == concept.id
        and item.state == ReviewedBenefitState.CURRENT.value
        and (selected is None or item.id != selected.id)
    ]
    if desired_state == ReviewedBenefitState.CURRENT.value and current_conflicts:
        for conflict in current_conflicts:
            conflict.state = ReviewedBenefitState.SUPERSEDED.value
        if hasattr(db, "flush"):
            db.flush()

    created_new = selected is None
    if selected is None:
        selected = DraftBenefitSelection(
            id=new_id(),
            draft_id=draft.id,
            selection_key=expected_key,
            catalog_offering_id=None,
            concept_id=concept.id,
            item_kind="custom",
            label_override=concept.label,
            evidence_snapshot={"source": "manual", "manually_edited": True},
            sort_order=int(getattr(concept, "sort_order", 40) or 40),
        )
        db.add(selected)
        if hasattr(db, "flush"):
            db.flush()

    selected.state = desired_state
    if desired_state != ReviewedBenefitState.SUPERSEDED.value:
        selected.superseded_by_id = None
    selected.cost_status = cost_status

    has_typed_op = "typed_value" in operation or "typed_value_override" in operation
    if has_typed_op:
        raw_op_typed = operation.get("typed_value") if "typed_value" in operation else operation.get("typed_value_override")
        if raw_op_typed is None:
            typed_override: dict | None = {"type": "text", "display_text": "", "hide_limit": True}
        else:
            try:
                typed_override = _validate_benefit_typed_value(raw_op_typed)
            except ValidationError as exc:
                raise AppError("The quotation-specific benefit value is invalid.", 422) from exc
        prev_typed = dict(selected.typed_value_override or {})
        if isinstance(typed_override, dict):
            if "description" in prev_typed and "description" not in typed_override:
                typed_override["description"] = prev_typed["description"]
            if "icon_hint" in prev_typed and "icon_hint" not in typed_override:
                typed_override["icon_hint"] = prev_typed["icon_hint"]
        selected.typed_value_override = typed_override
        flag_modified(selected, "typed_value_override")

    if "price" in operation:
        raw_price = operation.get("price")
        if raw_price is None:
            selected.price = None
        else:
            try:
                selected.price = MoneyAmount.model_validate(raw_price).model_dump(mode="json", exclude_none=True)
            except Exception:
                selected.price = None

    if "label" in operation or "label_override" in operation:
        raw_lbl = operation.get("label") if "label" in operation else operation.get("label_override")
        if raw_lbl:
            selected.label_override = str(raw_lbl).strip()[:255]

    if "description" in operation or "description_override" in operation:
        raw_desc = operation.get("description") if "description" in operation else operation.get("description_override")
        curr_typed = dict(selected.typed_value_override or {})
        clean_desc = str(raw_desc).strip() if raw_desc is not None else ""
        if clean_desc:
            curr_typed["description"] = clean_desc
            if "type" not in curr_typed:
                curr_typed["type"] = "text"
            selected.typed_value_override = curr_typed
        else:
            curr_typed.pop("description", None)
            selected.typed_value_override = curr_typed or None
        flag_modified(selected, "typed_value_override")

    ev_snap = dict(selected.evidence_snapshot or {})
    ev_snap["source"] = "manual"
    ev_snap["manually_edited"] = True
    selected.evidence_snapshot = ev_snap
    flag_modified(selected, "evidence_snapshot")
    selected.selected_by = user.id
    _ensure_selection_row_invariants(selected)

    if desired_state == ReviewedBenefitState.CURRENT.value and current_conflicts:
        if created_new and hasattr(db, "flush"):
            db.flush()
        for conflict in current_conflicts:
            conflict.state = ReviewedBenefitState.SUPERSEDED.value
            conflict.superseded_by_id = selected.id
    elif desired_state == ReviewedBenefitState.REMOVED.value and current_conflicts:
        for conflict in current_conflicts:
            conflict.state = ReviewedBenefitState.REMOVED.value
    return f"benefits.{selected.id}"


def _apply_select_catalog_offering(db, draft: QuotationDraft, user, operation: dict) -> str:
    offering_id = str(operation.get("offering_id") or "")
    offering: CatalogOffering | None = None
    if offering_id.startswith("policy:"):
        target_cid = offering_id.split(":", 1)[1].strip()
        if draft.catalog_revision_id and target_cid:
            offering = db.scalar(
                select(CatalogOffering).where(
                    CatalogOffering.catalog_revision_id == draft.catalog_revision_id,
                    CatalogOffering.concept_id == target_cid,
                    CatalogOffering.status.in_(["active", "compatibility"]),
                )
            )
        if offering is None:
            return _apply_select_policy_betterment(db, draft, user, operation, target_cid)
    else:
        offering = db.get(CatalogOffering, offering_id)
    if not offering or offering.catalog_revision_id != draft.catalog_revision_id or offering.status not in {"active", "compatibility"}:
        raise AppError("Choose an available offering from this quotation's pinned catalog.", 422)
    selections = _draft_selections_with_pending(db, draft.id)

    desired_state = ReviewedBenefitState.CURRENT.value
    if "state" in operation and operation.get("state"):
        try:
            desired_state = ReviewedBenefitState(str(operation.get("state"))).value
        except ValueError as exc:
            raise AppError("Quotation benefit state is invalid.", 422) from exc

    current = (
        [item for item in selections if item.concept_id == offering.concept_id and item.state == ReviewedBenefitState.CURRENT.value]
        if offering.concept_id
        else []
    )
    if len(current) > 1:
        raise AppError("This benefit concept has conflicting current selections.", 409)

    if desired_state == ReviewedBenefitState.CURRENT.value:
        if current and current[0].catalog_offering_id != offering.id:
            valid_edge = any(
                relation.catalog_revision_id == draft.catalog_revision_id
                and relation.relation_kind == "replaces"
                and relation.from_offering_id == current[0].catalog_offering_id
                and relation.to_offering_id == offering.id
                for relation in db.scalars(select(BenefitRelation)).all()
            )
            same_concept_addon = (
                offering.concept_id
                and offering.concept_id == current[0].concept_id
                and (getattr(offering, "role", None) in {"addon_option", "bundle_component"} or offering.offering_kind in {"optional", "base"})
            )
            if not valid_edge and not same_concept_addon:
                raise AppError("That offering is not an explicit upgrade for the current benefit.", 422)
        elif not current and offering.offering_kind not in {"optional", "base"} and getattr(offering, "role", None) not in {"addon_option", "bundle_component", "included"}:
            raise AppError("An upgrade requires its explicit current benefit.", 422)

    default_cost = CostStatus.INCLUDED if desired_state == "current" else CostStatus.PAID
    cost_status = normalize_cost_status(operation.get("cost_status"), default=default_cost).value
    has_typed_op = "typed_value" in operation or "typed_value_override" in operation
    typed_override = None
    if has_typed_op:
        raw_op_typed = operation.get("typed_value") if "typed_value" in operation else operation.get("typed_value_override")
        if raw_op_typed is None:
            typed_override = {"type": "text", "display_text": "", "hide_limit": True}
        else:
            try:
                typed_override = _validate_benefit_typed_value(raw_op_typed)
            except ValidationError as exc:
                raise AppError("The quotation-specific benefit value is invalid.", 422) from exc

    price = operation.get("price")
    if "price" in operation and price is None:
        price = None
    elif price is None and offering.optional_price:
        price = deepcopy(offering.optional_price)
    elif price is not None:
        try:
            price = MoneyAmount.model_validate(price).model_dump(mode="json", exclude_none=True)
        except Exception:
            price = None

    valid_concept_id = _safe_concept_id(db, offering.concept_id)
    expected_key = f"catalog:{offering.offering_key}"[:160]

    selected = next((item for item in selections if item.catalog_offering_id == offering.id), None)
    if selected is None:
        selected = next((item for item in selections if item.selection_key == expected_key), None)
        if selected is not None:
            selected.catalog_offering_id = offering.id
            selected.item_kind = "catalog"
            selected.concept_id = valid_concept_id
    if selected is not None and "state" not in operation:
        desired_state = selected.state

    current_conflicts = [
        item for item in current
        if selected is None or item.id != selected.id
    ]
    if desired_state == ReviewedBenefitState.CURRENT.value and current_conflicts:
        for conflict in current_conflicts:
            conflict.state = ReviewedBenefitState.SUPERSEDED.value
        if hasattr(db, "flush"):
            db.flush()

    created_new = selected is None
    if selected is None:
        selected = DraftBenefitSelection(
            id=new_id(), draft_id=draft.id, selection_key=expected_key,
            catalog_offering_id=offering.id, concept_id=valid_concept_id, item_kind="catalog",
            label_override=offering.label_override, evidence_snapshot={"catalog_revision_id": draft.catalog_revision_id},
            sort_order=int(offering.sort_order or 0),
        )
        db.add(selected)
        if hasattr(db, "flush"):
            db.flush()
    selected.state = desired_state
    if desired_state != ReviewedBenefitState.SUPERSEDED.value:
        selected.superseded_by_id = None
    if "cost_status" in operation or not selected.cost_status:
        selected.cost_status = cost_status
    if has_typed_op:
        prev_typed = dict(selected.typed_value_override or {})
        if isinstance(typed_override, dict):
            if "description" in prev_typed and "description" not in typed_override:
                typed_override["description"] = prev_typed["description"]
            if "icon_hint" in prev_typed and "icon_hint" not in typed_override:
                typed_override["icon_hint"] = prev_typed["icon_hint"]
        selected.typed_value_override = typed_override
        flag_modified(selected, "typed_value_override")
    if "price" in operation or selected.price is None:
        selected.price = price
    if "label" in operation or "label_override" in operation:
        raw_lbl = operation.get("label") if "label" in operation else operation.get("label_override")
        if raw_lbl:
            selected.label_override = str(raw_lbl).strip()[:255]
    if "description" in operation or "description_override" in operation:
        raw_desc = operation.get("description") if "description" in operation else operation.get("description_override")
        curr_typed = dict(selected.typed_value_override or {})
        clean_desc = str(raw_desc).strip() if raw_desc is not None else ""
        if clean_desc:
            curr_typed["description"] = clean_desc
            if "type" not in curr_typed:
                curr_typed["type"] = "text"
            selected.typed_value_override = curr_typed
        else:
            curr_typed.pop("description", None)
            selected.typed_value_override = curr_typed or None
        flag_modified(selected, "typed_value_override")
    if desired_state != ReviewedBenefitState.REMOVED.value and any(
        k in operation for k in ("label", "label_override", "description", "description_override", "typed_value", "typed_value_override", "price", "cost_status", "state", "bundle_tier_id")
    ):
        ev_snap = dict(selected.evidence_snapshot or {})
        ev_snap["source"] = "manual"
        ev_snap["manually_edited"] = True
        selected.evidence_snapshot = ev_snap
        flag_modified(selected, "evidence_snapshot")
    if selected.state != ReviewedBenefitState.CURRENT.value:
        _clear_bundle_tier_metadata(selected)
        tier_changed = False
    else:
        tier_changed = _apply_bundle_tier_fields(db, draft, selected, operation, offering=offering)
    selected.selected_by = user.id
    _ensure_selection_row_invariants(selected)
    if desired_state == ReviewedBenefitState.CURRENT.value and current_conflicts:
        if created_new and hasattr(db, "flush"):
            db.flush()
        for conflict in current_conflicts:
            conflict.state = ReviewedBenefitState.SUPERSEDED.value
            conflict.superseded_by_id = selected.id
    elif desired_state == ReviewedBenefitState.REMOVED.value and current_conflicts:
        for conflict in current_conflicts:
            conflict.state = ReviewedBenefitState.REMOVED.value
    if tier_changed or any(k in operation for k in ("state", "typed_value", "typed_value_override", "label", "label_override", "bundle_tier_id")):
        _reset_conditional_targets_for_trigger(
            db,
            draft,
            selected.concept_id,
            trigger_selection=selected,
            force_reset_bundle_target=bool(tier_changed or "bundle_tier_id" in operation or "state" in operation),
        )
    return f"benefits.{selected.id}"



def _apply_benefit_update(db, draft: QuotationDraft, user, operation: dict) -> str:
    selection_id = str(operation.get("selection_id") or "")
    selection = _resolve_selection(db, draft, selection_id)
    if not selection:
        if str(operation.get("state")) == ReviewedBenefitState.REMOVED.value and (
            selection_id.startswith("pending:") or selection_id.startswith("custom:") or selection_id.startswith("addon:") or selection_id.startswith("default:")
        ):
            return f"benefits.{selection_id}"
        raise AppError("Quotation benefit not found.", 404)
    if "state" in operation:
        try:
            state = ReviewedBenefitState(str(operation.get("state"))).value
        except ValueError as exc:
            raise AppError("Quotation benefit state is invalid.", 422) from exc
        conflicts: list[DraftBenefitSelection] = []
        if state == ReviewedBenefitState.CURRENT.value and selection.concept_id:
            conflicts = [
                item for item in _draft_selections_with_pending(db, draft.id)
                if item.id != selection.id and item.concept_id and item.concept_id == selection.concept_id and item.state == ReviewedBenefitState.CURRENT.value
            ]
            if conflicts:
                for conflict in conflicts:
                    conflict.state = ReviewedBenefitState.SUPERSEDED.value
                if hasattr(db, "flush"):
                    db.flush()
        selection.state = state
        if state != ReviewedBenefitState.SUPERSEDED.value:
            selection.superseded_by_id = None
        for conflict in conflicts:
            conflict.superseded_by_id = selection.id
    if "cost_status" in operation:
        selection.cost_status = normalize_cost_status(operation.get("cost_status"), default=CostStatus.PAID).value
    if "price" in operation:
        raw_price = operation.get("price")
        if raw_price is None:
            selection.price = None
        else:
            try:
                selection.price = MoneyAmount.model_validate(raw_price).model_dump(mode="json", exclude_none=True)
            except Exception:
                selection.price = raw_price if isinstance(raw_price, dict) else None
    if "label" in operation or "label_override" in operation:
        raw_label = operation.get("label") if "label" in operation else operation.get("label_override")
        clean_lbl = str(raw_label or "").strip()
        if clean_lbl:
            selection.label_override = clean_lbl[:255]
        elif selection.item_kind != "custom":
            selection.label_override = None
    if "description" in operation or "description_override" in operation:
        raw_desc = operation.get("description") if "description" in operation else operation.get("description_override")
        clean_desc = str(raw_desc or "").strip()
        curr_typed = dict(selection.typed_value_override or {})
        if clean_desc:
            curr_typed["description"] = clean_desc
            if "type" not in curr_typed:
                curr_typed["type"] = "text"
        else:
            curr_typed.pop("description", None)
        selection.typed_value_override = curr_typed or None
    if "icon_hint" in operation:
        clean_icon = str(operation.get("icon_hint") or "").strip()[:80]
        curr_typed = dict(selection.typed_value_override or {})
        if clean_icon:
            curr_typed["icon_hint"] = clean_icon
            if "type" not in curr_typed:
                curr_typed["type"] = "text"
        else:
            curr_typed.pop("icon_hint", None)
        selection.typed_value_override = curr_typed or None
    if "typed_value" in operation or "typed_value_override" in operation:
        raw = operation.get("typed_value") if "typed_value" in operation else operation.get("typed_value_override")
        prev_typed = dict(selection.typed_value_override or {})
        if raw is None:
            cleared: dict = {"type": "text", "display_text": "", "hide_limit": True}
            if "description" in prev_typed:
                cleared["description"] = prev_typed["description"]
            if "icon_hint" in prev_typed:
                cleared["icon_hint"] = prev_typed["icon_hint"]
            selection.typed_value_override = cleared
        else:
            try:
                validated = _validate_benefit_typed_value(raw) or {}
                if "description" in prev_typed and "description" not in validated:
                    validated["description"] = prev_typed["description"]
                if "icon_hint" in prev_typed and "icon_hint" not in validated:
                    validated["icon_hint"] = prev_typed["icon_hint"]
                if "display_text" in prev_typed and "display_text" not in validated and not (isinstance(raw, dict) and "display_text" in raw):
                    validated["display_text"] = prev_typed["display_text"]
                selection.typed_value_override = validated
                if str(validated.get("display_text") or validated.get("value") or "").strip():
                    ev_snap = dict(selection.evidence_snapshot or {})
                    ev_snap["manually_edited"] = True
                    selection.evidence_snapshot = ev_snap
            except ValidationError as exc:
                raise AppError("The quotation-specific benefit value is invalid.", 422) from exc
    if selection.state != ReviewedBenefitState.CURRENT.value:
        _clear_bundle_tier_metadata(selection)
        tier_changed = False
    else:
        tier_changed = _apply_bundle_tier_fields(db, draft, selection, operation)
    if selection.state != ReviewedBenefitState.REMOVED.value and any(
        k in operation for k in ("label", "label_override", "description", "description_override", "icon_hint", "typed_value", "typed_value_override", "price", "cost_status", "state", "bundle_tier_id")
    ):
        ev_snap = dict(selection.evidence_snapshot or {})
        ev_snap["manually_edited"] = True
        if any(k in operation for k in ("description", "description_override", "icon_hint")) and ev_snap.get("needs_visual_setup"):
            ev_snap["needs_visual_setup"] = False
        selection.evidence_snapshot = ev_snap
        flag_modified(selection, "evidence_snapshot")
    selection.selected_by = user.id
    _ensure_selection_row_invariants(selection)
    if tier_changed or any(k in operation for k in ("state", "typed_value", "typed_value_override", "label", "label_override", "bundle_tier_id")):
        _reset_conditional_targets_for_trigger(
            db,
            draft,
            selection.concept_id,
            trigger_selection=selection,
            force_reset_bundle_target=bool(tier_changed or "bundle_tier_id" in operation or "state" in operation),
        )
    return f"benefits.{selection.id}"



def _apply_revert_benefit(db, draft: QuotationDraft, user, operation: dict) -> str:
    selection_id = str(operation.get("selection_id") or "")
    selection = _resolve_selection(db, draft, selection_id)
    if not selection:
        raise AppError("Quotation benefit not found.", 404)
    predecessors = [
        item for item in _draft_selections_with_pending(db, draft.id)
        if item.superseded_by_id == selection.id and item.state == ReviewedBenefitState.SUPERSEDED.value
    ]
    if len(predecessors) > 1:
        raise AppError("This upgrade history is ambiguous and must be reviewed manually.", 409)
    selection.state = ReviewedBenefitState.REMOVED.value
    selection.superseded_by_id = None
    if selection.state != ReviewedBenefitState.REMOVED.value and any(
        k in operation for k in ("label", "label_override", "description", "description_override", "icon_hint", "typed_value", "typed_value_override", "price", "cost_status", "state", "bundle_tier_id")
    ):
        ev_snap = dict(selection.evidence_snapshot or {})
        ev_snap["manually_edited"] = True
        if any(k in operation for k in ("description", "description_override", "icon_hint")) and ev_snap.get("needs_visual_setup"):
            ev_snap["needs_visual_setup"] = False
        selection.evidence_snapshot = ev_snap
        flag_modified(selection, "evidence_snapshot")
    selection.selected_by = user.id
    if hasattr(db, "flush"):
        db.flush()
    if predecessors:
        predecessors[0].state = ReviewedBenefitState.CURRENT.value
        predecessors[0].superseded_by_id = None
        predecessors[0].selected_by = user.id
    _reset_conditional_targets_for_trigger(
        db,
        draft,
        selection.concept_id,
        trigger_selection=selection,
        force_reset_bundle_target=True,
    )
    return f"benefits.{selection.id}"



def _drop_plan_selection(db, selections: list[DraftBenefitSelection], selection: DraftBenefitSelection, user) -> None:
    """Remove one plan member and restore its superseded default, if any.

    Selections the plan merely adopted (staff/AI custom values) are untagged
    and stay current; only selections created by the plan are removed.
    """
    source = str((selection.evidence_snapshot or {}).get("source") or "")
    if source != "package_plan":
        selection.package_plan_id = None
        return
    predecessors = [
        item for item in selections
        if item.superseded_by_id == selection.id and item.state == ReviewedBenefitState.SUPERSEDED.value
    ]
    if len(predecessors) > 1:
        raise AppError("This upgrade history is ambiguous and must be reviewed manually.", 409)
    selection.state = ReviewedBenefitState.REMOVED.value
    selection.superseded_by_id = None
    selection.package_plan_id = None
    if selection.state != ReviewedBenefitState.REMOVED.value and any(
        k in operation for k in ("label", "label_override", "description", "description_override", "icon_hint", "typed_value", "typed_value_override", "price", "cost_status", "state", "bundle_tier_id")
    ):
        ev_snap = dict(selection.evidence_snapshot or {})
        ev_snap["manually_edited"] = True
        if any(k in operation for k in ("description", "description_override", "icon_hint")) and ev_snap.get("needs_visual_setup"):
            ev_snap["needs_visual_setup"] = False
        selection.evidence_snapshot = ev_snap
        flag_modified(selection, "evidence_snapshot")
    selection.selected_by = user.id
    if predecessors:
        predecessors[0].state = ReviewedBenefitState.CURRENT.value
        predecessors[0].superseded_by_id = None
        predecessors[0].package_plan_id = None
        predecessors[0].selected_by = user.id



def _apply_select_package_plan(db, draft: QuotationDraft, user, operation: dict) -> str:
    """Atomically add (or switch) an add-on bundle plan.

    Plan members supersede untouched catalog defaults in place; a staff- or
    AI-customized value is preserved and only adopted into the group border.
    A previous plan of the same bundle is dropped first so ladder upgrades
    never create duplicate cards.
    """
    if not draft.catalog_revision_id:
        raise AppError("Pin the insurance catalog before adding a package plan.", 422)
    plan_id = str(operation.get("plan_id") or "")
    package_id = str(operation.get("package_id") or "")
    plan = db.get(BenefitPackagePlan, plan_id)
    if plan is None or plan.status != "active":
        raise AppError("Package plan not found.", 404)
    if package_id and str(plan.package_id) != package_id:
        raise AppError("That plan does not belong to the chosen package.", 422)
    package = db.get(BenefitPackage, plan.package_id)
    if package is None or package.catalog_revision_id != draft.catalog_revision_id or package.package_kind != "addon_bundle":
        raise AppError("Choose an add-on bundle plan from this quotation's pinned catalog.", 422)
    cost_status = normalize_cost_status(operation.get("cost_status"), default=CostStatus.PAID).value
    items = list(
        db.scalars(
            select(BenefitPackagePlanItem)
            .where(BenefitPackagePlanItem.plan_id == plan.id)
            .order_by(BenefitPackagePlanItem.sort_order)
        ).all()
    )
    selections = _draft_selections_with_pending(db, draft.id)

    # 1. Drop members of other plans of the same bundle (clean ladder switch).
    sibling_plan_ids = {
        str(item.id)
        for item in db.scalars(
            select(BenefitPackagePlan).where(BenefitPackagePlan.package_id == package.id)
        ).all()
    } - {str(plan.id)}
    for sel in [s for s in selections if s.package_plan_id and s.package_plan_id in sibling_plan_ids]:
        _drop_plan_selection(db, selections, sel, user)
    selections = _draft_selections_with_pending(db, draft.id)

    # 2. Apply each plan item against the single-current-per-concept rule.
    offerings_by_id = {
        str(item.id): item
        for item in db.scalars(
            select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
        ).all()
    }
    for item in items:
        offering = offerings_by_id.get(str(item.offering_id))
        if offering is None or offering.status not in {"active", "compatibility"}:
            raise AppError("A plan item offering is unavailable from the pinned catalog revision.", 422)
        current = [
            s for s in selections
            if s.concept_id == offering.concept_id and s.state == ReviewedBenefitState.CURRENT.value
        ]
        if len(current) > 1:
            raise AppError("This benefit concept has conflicting current selections.", 409)
        if current:
            sel = current[0]
            if sel.package_plan_id and sel.package_plan_id == plan.id:
                continue
            if sel.typed_value_override is not None:
                # Custom value already reviewed: keep it, adopt the card into the group.
                sel.package_plan_id = plan.id
                continue
            selection_id = new_id()
            sel.state = ReviewedBenefitState.SUPERSEDED.value
            sel.superseded_by_id = selection_id
            replacement = DraftBenefitSelection(
                id=selection_id,
                draft_id=draft.id,
                selection_key=f"plan:{plan.plan_key}:{offering.offering_key}"[:160],
                catalog_offering_id=offering.id,
                concept_id=offering.concept_id,
                item_kind="catalog",
                state=ReviewedBenefitState.CURRENT.value,
                cost_status=cost_status,
                label_override=offering.label_override,
                typed_value_override=deepcopy(item.typed_value_override),
                evidence_snapshot={
                    "package_id": package.id,
                    "plan_id": plan.id,
                    "plan_key": plan.plan_key,
                    "source": "package_plan",
                },
                sort_order=int(item.sort_order or 0),
                package_plan_id=plan.id,
                selected_by=user.id,
            )
            db.add(replacement)
            selections.append(replacement)
        else:
            member = DraftBenefitSelection(
                id=new_id(),
                draft_id=draft.id,
                selection_key=f"plan:{plan.plan_key}:{offering.offering_key}"[:160],
                catalog_offering_id=offering.id,
                concept_id=offering.concept_id,
                item_kind="catalog",
                state=ReviewedBenefitState.CURRENT.value,
                cost_status=cost_status,
                label_override=offering.label_override,
                typed_value_override=deepcopy(item.typed_value_override),
                evidence_snapshot={
                    "package_id": package.id,
                    "plan_id": plan.id,
                    "plan_key": plan.plan_key,
                    "source": "package_plan",
                },
                sort_order=int(item.sort_order or 0),
                package_plan_id=plan.id,
                selected_by=user.id,
            )
            db.add(member)
            selections.append(member)
    return f"benefits.plan.{plan.id}"



def _apply_remove_package_plan(db, draft: QuotationDraft, user, operation: dict) -> str:
    plan_id = str(operation.get("plan_id") or "")
    if not plan_id:
        raise AppError("Choose the plan to remove.", 422)
    plan = db.get(BenefitPackagePlan, plan_id)
    if plan is None:
        raise AppError("Package plan not found.", 404)
    selections = _draft_selections_with_pending(db, draft.id)
    for sel in [s for s in selections if s.package_plan_id and s.package_plan_id == plan.id]:
        _drop_plan_selection(db, selections, sel, user)
    return f"benefits.plan.{plan.id}"



def _apply_source_disposition(db, draft: QuotationDraft, user, operation: dict) -> str:
    source_line_id = str(operation.get("source_line_id") or "")
    _line_belongs_to_draft(db, draft, source_line_id)
    try:
        disposition = SourceLineDisposition(str(operation.get("disposition") or "")).value
    except ValueError as exc:
        raise AppError("Source-line disposition is invalid.", 422) from exc
    decision = _decision_by_line(db, draft.id, source_line_id)
    if decision is None:
        if not db.get(ExtractionBenefitLine, source_line_id):
            return f"source_lines.{source_line_id}"
        decision = DraftSourceLineDecision(
            id=new_id(), draft_id=draft.id, source_line_id=source_line_id, disposition="unresolved"
        )
        db.add(decision)
    selection = None
    if disposition in {SourceLineDisposition.MAPPED.value, SourceLineDisposition.CUSTOM.value}:
        key = _validate_selection_key(operation.get("selection_key"))
        selection = _selection_by_key(db, draft.id, key)
        if selection is None:
            # A prior operation in the same patch may not yet be returned by a
            # fake adapter or an autoflush-disabled session; inspect pending rows.
            selection = next(
                (item for item in getattr(db, "added", []) if isinstance(item, DraftBenefitSelection) and item.draft_id == draft.id and item.selection_key == key),
                None,
            )
        if selection is None:
            raise AppError("Mapped/custom dispositions require a quotation benefit.", 422)
    decision.disposition = disposition
    decision.selection_id = selection.id if selection else None
    decision.decided_by = user.id
    decision.decided_at = _utcnow()
    return f"source_lines.{source_line_id}"



def _apply_layout_override(db, draft: QuotationDraft, operation: dict) -> str:
    revision_id = str(operation.get("template_revision_id") or "")
    template_id = str(operation.get("template_id") or "")
    base_hash = str(operation.get("base_hash") or "")
    if not _is_valid_uuid_for_db(db, revision_id):
        raise AppError("The layout does not match the selected template revision.", 409)
    revision = db.get(TemplateRevision, revision_id)
    if (
        not revision
        or draft.template_revision_id != revision.id
        or revision.template_id != template_id
        or revision.config_hash != base_hash
    ):
        raise AppError("The layout does not match the selected template revision.", 409)
    layout = operation.get("layout")
    if not isinstance(layout, dict):
        raise AppError("Layout override must be an object.", 422)
    draft.layout_override = deepcopy(layout)
    draft.layout_override_template_id = template_id
    draft.layout_override_template_revision_id = revision_id
    draft.layout_override_base_hash = base_hash
    return "layout_override"



def _apply_template_selection(db, draft: QuotationDraft, operation: dict) -> str:
    if operation.get("confirmed") is not True:
        raise AppError("Confirm the template impact before applying this change.", 422)
    revision_id = str(operation.get("template_revision_id") or "")
    if not _is_valid_uuid_for_db(db, revision_id):
        raise AppError("Choose a published template revision.", 422)
    revision = db.get(TemplateRevision, revision_id)
    if revision is None or revision.state != "published":
        raise AppError("Choose a published template revision.", 422)
    if draft.template_revision_id != revision.id:
        draft.template_revision_id = revision.id
        draft.layout_override = None
        draft.layout_override_template_id = None
        draft.layout_override_template_revision_id = None
        draft.layout_override_base_hash = None
        if draft.uploaded_file:
            draft.uploaded_file.template_id = revision.template_id
        uploaded = db.get(UploadedFile, draft.uploaded_file_id) if draft.uploaded_file_id else None
        if uploaded:
            uploaded.template_id = revision.template_id
    return "template_revision_id"



def apply_workspace_patch(
    db,
    user,
    draft_id: str,
    *,
    base_revision: int,
    operations: list[dict],
) -> dict:
    if not operations or len(operations) > 200:
        raise AppError("Submit between 1 and 200 dirty workspace operations.", 422)
    draft = _locked_draft(db, user, draft_id)
    # Never block staff with 409 on stale client revision: rebase cleanly onto latest revision.

    # Copy mutable JSON before applying so a rejected operation cannot mutate
    # SQLAlchemy's live values in memory.
    before_fields = deepcopy(draft.fields or {})
    before_display_options = deepcopy(draft.display_options or {})
    draft.fields = deepcopy(draft.fields or {})
    draft.scalar_decisions = deepcopy(draft.scalar_decisions or {})
    changed_paths: list[str] = []
    operation_names: list[str] = []
    changed_display_fee_keys: set[str] = set()
    pre_selections = _draft_selections_with_pending(db, draft.id)
    before_sel_map: dict[str, tuple[str, str, str, str, str]] = {
        str(sel.selection_key): (
            str(getattr(sel, "label_override", None) or sel.selection_key),
            str(getattr(sel, "state", "") or ""),
            str(getattr(sel, "cost_status", "") or ""),
            str(getattr(sel, "typed_value_override", None) or ""),
            str(getattr(sel, "price", None) or ""),
        )
        for sel in pre_selections
        if getattr(sel, "selection_key", None)
    }
    pre_applied: dict[str, Decimal] = {
        sel.id: selection_applied_to_premium(sel)
        for sel in pre_selections
        if getattr(sel, "id", None)
    }
    has_explicit_premium_op = any(
        isinstance(op, dict)
        and op.get("op") == "scalar_decision"
        and str(op.get("field") or "") in {"premium", "coverage_premium"}
        for op in operations
    )
    has_reset_benefits_op = any(
        isinstance(op, dict) and op.get("op") == "reset_benefits"
        for op in operations
    )
    benefit_mutation_ops = {
        "create_custom_benefit",
        "select_catalog_offering",
        "select_package_plan",
        "remove_package_plan",
        "benefit_update",
        "revert_benefit",
        "reset_benefits",
    }
    try:
        for operation in operations:
            if not isinstance(operation, dict):
                raise AppError("Workspace operations must be objects.", 422)
            operation_name = str(operation.get("op") or "")
            operation_names.append(operation_name)
            if operation_name == "scalar_decision":
                changed_paths.append(_apply_scalar_decision(db, draft, user, operation))
            elif operation_name == "create_custom_benefit":
                path, _selection = _apply_custom_benefit(db, draft, user, operation)
                changed_paths.append(path)
            elif operation_name == "update_display_options":
                options = operation.get("options")
                if isinstance(options, dict):
                    sanitized_options = dict(options)
                    if "field_visibility" in sanitized_options:
                        raw_fv = sanitized_options.get("field_visibility")
                        if isinstance(raw_fv, dict):
                            clean_fv: dict[str, dict[str, bool]] = {}
                            for fk, fv in raw_fv.items():
                                k_clean = str(fk or "").strip()
                                if not k_clean or not isinstance(fv, dict):
                                    continue
                                hr = bool(fv.get("hide_row"))
                                hv = bool(fv.get("hide_value"))
                                if hr or hv:
                                    clean_fv[k_clean] = {"hide_row": hr, "hide_value": hv}
                            sanitized_options["field_visibility"] = clean_fv
                        else:
                            sanitized_options.pop("field_visibility", None)
                    next_opts = {**(draft.display_options or {}), **sanitized_options}
                    if "owner_change_alert" in sanitized_options and sanitized_options["owner_change_alert"] is None:
                        next_opts.pop("owner_change_alert", None)
                    draft.display_options = next_opts
                    flag_modified(draft, "display_options")
                    changed_paths.append("display_options")
                    for fee_flag in ("include_road_tax", "include_runner_fee"):
                        if fee_flag in options:
                            changed_display_fee_keys.add(fee_flag)
                            f_dict = dict(draft.fields or {})
                            f_dict[fee_flag] = {
                                "value": "true" if bool(options[fee_flag]) else "false",
                                "status": "ready",
                                "message": "",
                                "source": "manual",
                            }
                            draft.fields = f_dict
                    if any(k in options for k in ("round_total", "include_road_tax", "include_runner_fee")):
                        _recompute_total(draft.fields or {}, draft.scalar_decisions or {}, user, draft=draft, db=db)
                        if "fields.total_amount" not in changed_paths:
                            changed_paths.append("fields.total_amount")
            elif operation_name == "source_disposition":
                changed_paths.append(_apply_source_disposition(db, draft, user, operation))
            elif operation_name == "select_catalog_offering":
                changed_paths.append(_apply_select_catalog_offering(db, draft, user, operation))
            elif operation_name == "select_package_plan":
                changed_paths.append(_apply_select_package_plan(db, draft, user, operation))
            elif operation_name == "remove_package_plan":
                changed_paths.append(_apply_remove_package_plan(db, draft, user, operation))
            elif operation_name == "benefit_update":
                changed_paths.append(_apply_benefit_update(db, draft, user, operation))
            elif operation_name == "revert_benefit":
                changed_paths.append(_apply_revert_benefit(db, draft, user, operation))
            elif operation_name == "layout_override":
                changed_paths.append(_apply_layout_override(db, draft, operation))
            elif operation_name == "pin_catalog":
                changed_paths.append(_apply_pin_catalog(db, draft, user, operation))
            elif operation_name == "select_package_tier":
                changed_paths.append(_apply_select_package_tier(db, draft, user, operation))
            elif operation_name == "reset_benefits":
                changed_paths.append(_apply_reset_benefits(db, draft, user, operation))
            elif operation_name == "template_selection":
                changed_paths.append(_apply_template_selection(db, draft, operation))
            else:
                raise AppError(f"Unsupported workspace operation: {operation_name or 'missing'}.", 422)

        if any(op in benefit_mutation_ops for op in operation_names):
            if hasattr(db, "flush"):
                db.flush()
            deleted_ids = {getattr(x, "id", None) for x in getattr(db, "deleted", ())}
            post_selections = [
                sel for sel in _draft_selections_with_pending(db, draft.id)
                if getattr(sel, "id", None) not in deleted_ids
            ]
            if has_reset_benefits_op:
                if not has_explicit_premium_op:
                    prem_entry = dict(draft.fields.get("premium") or {}) if isinstance(draft.fields.get("premium"), dict) else {}
                    det_val = prem_entry.get("detected_value")
                    if det_val is not None and str(det_val).strip():
                        det_dec = parse_money_decimal(det_val)
                        prem_entry["value"] = f"{det_dec:.2f}"
                        prem_entry["status"] = "ready"
                        prem_entry["message"] = ""
                        draft.fields["premium"] = prem_entry
                        if "fields.premium" not in changed_paths:
                            changed_paths.append("fields.premium")
                reconcile_selections_premium_delta(
                    {sel.id: selection_applied_to_premium(sel) for sel in post_selections if getattr(sel, "id", None)},
                    post_selections,
                    apply_delta=False,
                )
            else:
                net_delta = reconcile_selections_premium_delta(
                    pre_applied,
                    post_selections,
                    apply_delta=not has_explicit_premium_op,
                )
                if not has_explicit_premium_op and net_delta != Decimal("0.00"):
                    prem_entry = dict(draft.fields.get("premium") or {}) if isinstance(draft.fields.get("premium"), dict) else {}
                    if "detected_value" not in prem_entry or prem_entry.get("detected_value") is None:
                        prem_entry["detected_value"] = prem_entry.get("value")
                    cur_prem = parse_money_decimal(prem_entry.get("value") or prem_entry.get("detected_value"))
                    new_prem = max(Decimal("0.00"), (cur_prem + net_delta).quantize(Decimal("0.01")))
                    prem_entry["value"] = f"{new_prem:.2f}"
                    prem_entry["status"] = "ready"
                    prem_entry["message"] = ""
                    draft.fields["premium"] = prem_entry
                    if "fields.premium" not in changed_paths:
                        changed_paths.append("fields.premium")
                    decisions_map = draft.scalar_decisions or {}
                    decisions_map["premium"] = {
                        "decision": "edit",
                        "decided_by": user.id,
                        "decided_at": _utcnow().isoformat(),
                    }
            _recompute_total(draft.fields or {}, draft.scalar_decisions or {}, user, draft=draft, db=db)
            if "fields.total_amount" not in changed_paths:
                changed_paths.append("fields.total_amount")

        flag_modified(draft, "fields")
        flag_modified(draft, "scalar_decisions")
        if "display_options" in changed_paths:
            flag_modified(draft, "display_options")
        if "layout_override" in changed_paths or "template_selection" in operation_names:
            flag_modified(draft, "layout_override")
        draft.revision += 1
        draft.reviewed_at = _utcnow()
        draft.reviewed_by = user.id
        decisions = _rows_for_draft(db, DraftSourceLineDecision, draft.id)
        selections = _rows_for_draft(db, DraftBenefitSelection, draft.id)
        # Include pending rows for adapters without autoflush/query visibility.
        for item in getattr(db, "added", []):
            if isinstance(item, DraftSourceLineDecision) and item.draft_id == draft.id and item not in decisions:
                decisions.append(item)
            if isinstance(item, DraftBenefitSelection) and item.draft_id == draft.id and item not in selections:
                selections.append(item)
        blockers = generation_blockers(
            draft, decisions, selections, template_revision=_template_for_draft(db, draft)
        )
        draft.status = RecordStatus.READY.value if not blockers else RecordStatus.CHECK_NEEDED.value
        uploaded = db.get(UploadedFile, draft.uploaded_file_id)
        if uploaded:
            uploaded.status = draft.status
        db.add(AuditEvent(
            actor_id=user.id,
            action="workspace.patch",
            entity_type="quotation_draft",
            entity_id=draft.id,
            details={
                "base_revision": base_revision,
                "new_revision": draft.revision,
                "operations": operation_names,
                "changed_paths": changed_paths,
            },
        ))
        session = db.scalar(select(Session).where(Session.draft_id == draft.id))
        ws_changes: list[tuple[Any, ...]] = []

        def _extract_raw_f(fields_dict: dict, opts_dict: dict, fk: str) -> Any:
            if fk in ("include_road_tax", "include_runner_fee"):
                raw_f = fields_dict.get(fk)
                v_f = raw_f.get("value") if isinstance(raw_f, dict) else raw_f
                if v_f is None and isinstance(opts_dict, dict):
                    v_f = opts_dict.get(fk)
                return v_f
            raw_f = fields_dict.get(fk)
            return raw_f.get("value") if isinstance(raw_f, dict) else raw_f

        _WS_TRACKED_FIELDS: list[tuple[str, str]] = [
            ("customer_name", "customer_name"),
            ("ic_or_brn", "ic_or_brn"),
            ("vehicle_no", "vehicle_no"),
            ("car_brand", "car_brand"),
            ("car_model", "car_model"),
            ("engine_cc", "engine_cc"),
            ("manufacture_year", "manufacture_year"),
            ("chassis_no", "chassis_no"),
            ("engine_no", "engine_no"),
            ("coverage_type", "coverage_type"),
            ("coverage_start_date", "coverage_start_date"),
            ("coverage_end_date", "coverage_end_date"),
            ("sum_insured", "sum_insured"),
            ("valuation_type", "valuation_type"),
            ("premium", "motor_premium"),
            ("basic_premium", "basic_premium"),
            ("basic_premium_vehicle", "basic_premium"),
            ("total_amount", "total_payable"),
            ("excess_amount", "excess"),
            ("ncd_percent", "ncd_percentage"),
            ("roadtax", "road_tax"),
            ("service_fee", "runner_fee"),
            ("include_road_tax", "include_road_tax"),
            ("include_runner_fee", "include_runner_fee"),
            ("motor_discount_pct", "motor_discount_pct"),
            ("quotation_discount", "quotation_discount"),
            ("policy_number", "policy_number"),
        ]
        seen_log_keys: set[str] = set()
        after_fields = draft.fields or {}
        after_display_options = draft.display_options or {}
        for f_src, canonical_k in _WS_TRACKED_FIELDS:
            b_val = _extract_raw_f(before_fields, before_display_options, f_src)
            a_val = _extract_raw_f(after_fields, after_display_options, f_src)
            if canonical_k in seen_log_keys:
                continue
            if b_val != a_val:
                seen_log_keys.add(canonical_k)
                ws_changes.append((canonical_k, b_val, a_val))

        after_sel_map: dict[str, tuple[str, str, str, str, str]] = {
            str(sel.selection_key): (
                str(getattr(sel, "label_override", None) or sel.selection_key),
                str(getattr(sel, "state", "") or ""),
                str(getattr(sel, "cost_status", "") or ""),
                str(getattr(sel, "typed_value_override", None) or ""),
                str(getattr(sel, "price", None) or ""),
            )
            for sel in selections
            if getattr(sel, "selection_key", None)
        }
        for skey in sorted(set(before_sel_map.keys()) | set(after_sel_map.keys())):
            b_sel = before_sel_map.get(skey)
            a_sel = after_sel_map.get(skey)
            if b_sel == a_sel:
                continue
            lbl = (a_sel or b_sel or (skey,))[0]
            def _fmt_sel(tup: tuple[str, str, str, str, str] | None) -> str:
                if tup is None:
                    return "Removed"
                return f"{tup[1]}:{tup[2]} {tup[3]} {tup[4]}".strip() or "Included"
            ws_changes.append((f"benefit:{skey}", f"Benefit ({lbl})", _fmt_sel(b_sel), _fmt_sel(a_sel)))

        if session:
            from app.services.activity_change_log_service import record_serious_changes
            from app.services.session_service import touch_session_activity

            tenure_for_log = db.get(InsuranceTenure, session.tenure_id) if getattr(session, "tenure_id", None) else None
            if tenure_for_log is not None:
                t_type = "covernote" if getattr(session, "document_type", None) == "covernote" else "quotation"
                record_serious_changes(
                    db,
                    tenure=tenure_for_log,
                    actor_id=user.id,
                    target_type=t_type,
                    changes=ws_changes,
                    session_id=session.id,
                    company_name=getattr(session, "detected_company", None),
                    now=_utcnow(),
                )
            elif ws_changes:
                touch_session_activity(db, session, user, now=_utcnow())
            if not getattr(session, "is_test", False):
                from app.services.quotation_activity_service import log_quotation_activity
                modified_topics = []
                for path in changed_paths:
                    if path.startswith("fields."):
                        field_name = path.replace("fields.", "")
                        if field_name in ("vehicle_no", "car_brand", "car_model"):
                            modified_topics.append("vehicle details")
                        elif field_name in ("customer_name", "ic_or_brn"):
                            modified_topics.append("client info")
                        elif field_name in ("total_amount", "premium", "gross_premium", "ncd_percent", "roadtax"):
                            modified_topics.append("pricing/premium")
                        elif field_name in ("insurance_company", "coverage_type"):
                            modified_topics.append("insurer/coverage")
                        else:
                            modified_topics.append("policy fields")
                    elif path.startswith("benefits"):
                        modified_topics.append("benefits & add-ons")
                    elif "options" in path:
                        modified_topics.append("display options")
                    elif "layout" in path or "template" in path:
                        modified_topics.append("template layout")

                unique_topics = list(dict.fromkeys(modified_topics))
                if unique_topics:
                    save_desc = f"Saved changes: {', '.join(unique_topics[:3])}"
                else:
                    save_desc = "Saved quotation draft updates"

                log_quotation_activity(
                    db=db,
                    session_id=session.id,
                    action_type="draft_saved",
                    user_id=user.id,
                    sent_to_client=False,
                    summary=save_desc,
                    status=session.quotation_status or "pending",
                )

        # Bidirectional cross-connection: sync workspace edits with linked InsuranceTenure & TenureComparisonEntry
        sync_warnings: list[str] = []
        if session and session.tenure_id:
            tenure = db.get(InsuranceTenure, session.tenure_id)
            if tenure:
                f = draft.fields or {}
                changed_set = set(changed_paths)

                sync_field_paths = {
                    "fields.roadtax",
                    "fields.road_tax_amount",
                    "fields.service_fee",
                    "fields.runner_fee",
                    "fields.customer_name",
                    "fields.insured_name",
                    "fields.policyholder_name",
                    "fields.ic_or_brn",
                    "fields.ic_no",
                    "fields.nric_no",
                    "fields.vehicle_no",
                    "fields.car_model",
                    "fields.vehicle_model",
                    "fields.car_brand",
                    "fields.make",
                    "fields.engine_cc",
                    "fields.vehicle_year",
                    "fields.manufacture_year",
                    "fields.vehicle_type",
                    "fields.ownership_type",
                    "fields.client_type",
                    "fields.powertrain",
                    "fields.chassis_no",
                    "fields.engine_no",
                    "fields.include_road_tax",
                    "fields.include_runner_fee",
                    "fields.motor_discount_pct",
                    "fields.quotation_discount",
                    "fields.cover_period",
                    "fields.coverage_start_date",
                    "fields.coverage_end_date",
                    "fields.ncd_percent",
                    "fields.coverage_type",
                    "fields.insurance_company",
                    "fields.insurer_name",
                    "fields.policy_number",
                    "fields.quotation_reference",
                }
                if (sync_field_paths & changed_set) or changed_display_fee_keys:
                    def _get_v(field_k: str) -> Any:
                        raw = f.get(field_k)
                        return raw.get("value") if isinstance(raw, dict) else raw

                    raw_rt = _get_v("roadtax") if "fields.roadtax" in changed_set else _get_v("road_tax_amount")
                    rt_edited = bool({"fields.roadtax", "fields.road_tax_amount"} & changed_set)
                    val_rt: float | None = None
                    if rt_edited:
                        val_rt = (
                            float(str(raw_rt).replace(",", ""))
                            if (raw_rt is not None and str(raw_rt).strip() != "")
                            else 0.0
                        )
                    raw_sf = _get_v("service_fee") if "fields.service_fee" in changed_set else _get_v("runner_fee")
                    sf_edited = bool({"fields.service_fee", "fields.runner_fee"} & changed_set)
                    val_sf: float | None = None
                    if sf_edited:
                        val_sf = (
                            float(str(raw_sf).replace(",", ""))
                            if (raw_sf is not None and str(raw_sf).strip() != "")
                            else 0.0
                        )

                    val_disc_pct: float | None = None
                    if "fields.motor_discount_pct" in changed_set:
                        raw_disc_pct = _get_v("motor_discount_pct")
                        val_disc_pct = (
                            float(str(raw_disc_pct).replace(",", ""))
                            if (raw_disc_pct is not None and str(raw_disc_pct).strip() != "")
                            else 0.0
                        )
                    val_flat_disc: float | None = None
                    if "fields.quotation_discount" in changed_set:
                        raw_flat_disc = _get_v("quotation_discount")
                        val_flat_disc = (
                            float(str(raw_flat_disc).replace(",", ""))
                            if (raw_flat_disc is not None and str(raw_flat_disc).strip() != "")
                            else 0.0
                        )

                    inc_rt: bool | None = None
                    if "fields.include_road_tax" in changed_set or "include_road_tax" in changed_display_fee_keys:
                        raw_inc_rt = _get_v("include_road_tax")
                        if raw_inc_rt is None and draft.display_options:
                            raw_inc_rt = draft.display_options.get("include_road_tax")
                        if raw_inc_rt is not None:
                            inc_rt = str(raw_inc_rt).lower() not in ("false", "0", "no")

                    inc_rf: bool | None = None
                    if "fields.include_runner_fee" in changed_set or "include_runner_fee" in changed_display_fee_keys:
                        raw_inc_rf = _get_v("include_runner_fee")
                        if raw_inc_rf is None and draft.display_options:
                            raw_inc_rf = draft.display_options.get("include_runner_fee")
                        if raw_inc_rf is not None:
                            inc_rf = str(raw_inc_rf).lower() not in ("false", "0", "no")

                    c_name = (
                        (_get_v("customer_name") or _get_v("insured_name") or _get_v("policyholder_name"))
                        if ({"fields.customer_name", "fields.insured_name", "fields.policyholder_name"} & changed_set)
                        else None
                    )
                    c_ic = (
                        (_get_v("ic_or_brn") or _get_v("ic_no") or _get_v("nric_no"))
                        if ({"fields.ic_or_brn", "fields.ic_no", "fields.nric_no"} & changed_set)
                        else None
                    )
                    from app.services.vehicle_tracking_service import (
                        is_unplated_or_provisional,
                        is_valid_malaysian_plate,
                        is_valid_manual_plate,
                        normalize_plate,
                    )
                    from app.models.tables import TrackedVehicle

                    raw_v_no = str(_get_v("vehicle_no") or "").strip() if "fields.vehicle_no" in changed_set else None
                    v_no: str | None = None
                    plate_mode = "correction"
                    if raw_v_no is not None:
                        upper_v = raw_v_no.upper()
                        if upper_v in {"N/A", "NA", "UNPLATED"}:
                            v_no = "N/A"
                        elif raw_v_no and (
                            is_valid_malaysian_plate(raw_v_no)
                            or is_valid_manual_plate(raw_v_no)[0]
                        ):
                            v_no = normalize_plate(raw_v_no)
                            tv_cur = db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None
                            prev_plate = (tv_cur.vehicle_no if tv_cur else None) or tenure.vehicle_no
                            if prev_plate and not is_unplated_or_provisional(prev_plate) and normalize_plate(prev_plate) != v_no:
                                plate_mode = "interchange"
                        else:
                            # Blank "" or free custom text (e.g. "TBA") stays only on this quotation draft
                            v_no = None
                    v_brand = (
                        (_get_v("car_brand") or _get_v("make"))
                        if ({"fields.car_brand", "fields.make"} & changed_set)
                        else None
                    )
                    v_model = (
                        (_get_v("car_model") or _get_v("vehicle_model"))
                        if ({"fields.car_model", "fields.vehicle_model"} & changed_set)
                        else None
                    )
                    v_cc = _get_v("engine_cc") if "fields.engine_cc" in changed_set else None
                    cc_patched = "fields.engine_cc" in changed_set
                    v_year_raw = (
                        (_get_v("vehicle_year") or _get_v("manufacture_year"))
                        if ({"fields.vehicle_year", "fields.manufacture_year"} & changed_set)
                        else None
                    )
                    v_year = int(v_year_raw) if (v_year_raw and str(v_year_raw).isdigit()) else None
                    v_type = _get_v("vehicle_type") if "fields.vehicle_type" in changed_set else None
                    v_ownership: str | None = None
                    if "fields.ownership_type" in changed_set:
                        raw_own = str(_get_v("ownership_type") or "").strip().lower()
                        if raw_own in {"company", "corporate", "business"}:
                            v_ownership = "Company"
                        elif raw_own in {"private", "individual", "personal"}:
                            v_ownership = "Private"
                    elif "fields.client_type" in changed_set:
                        raw_ct = str(_get_v("client_type") or "").strip().lower()
                        if raw_ct in {"company", "corporate", "business"}:
                            v_ownership = "Company"
                        elif raw_ct in {"private", "individual", "personal"}:
                            v_ownership = "Private"
                    v_pt = _get_v("powertrain") if "fields.powertrain" in changed_set else None
                    v_chassis = _get_v("chassis_no") if "fields.chassis_no" in changed_set else None
                    v_engine = _get_v("engine_no") if "fields.engine_no" in changed_set else None

                    val_cov_start = _get_v("coverage_start_date") if "fields.coverage_start_date" in changed_set else None
                    val_cov_end = _get_v("coverage_end_date") if "fields.coverage_end_date" in changed_set else None
                    if "fields.cover_period" in changed_set:
                        cp_raw = str(_get_v("cover_period") or "").strip()
                        cp_parts = re.split(r"\s+(?:to|-|–|until)\s+", cp_raw, maxsplit=1, flags=re.IGNORECASE)
                        if len(cp_parts) == 2:
                            val_cov_start = val_cov_start or cp_parts[0].strip()
                            val_cov_end = val_cov_end or cp_parts[1].strip()
                    val_ncd_pct: float | None = None
                    if "fields.ncd_percent" in changed_set:
                        ncd_digits = re.sub(r"[^0-9.]", "", str(_get_v("ncd_percent") or ""))
                        if ncd_digits:
                            try:
                                val_ncd_pct = float(ncd_digits)
                            except ValueError:
                                val_ncd_pct = None
                        else:
                            tenure.ncd_percentage = None
                            tenure.ncd_source = "manual"
                            for ce_ncd in db.scalars(
                                select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id)
                            ).all():
                                ce_ncd.ncd_percent = None
                    val_cov_type: str | None = None
                    if "fields.coverage_type" in changed_set:
                        ct_val = str(_get_v("coverage_type") or "").strip()
                        if ct_val:
                            val_cov_type = ct_val[:100]
                            if hasattr(tenure, "coverage_type"):
                                tenure.coverage_type = val_cov_type
                    if {"fields.insurance_company", "fields.insurer_name"} & changed_set:
                        comp_new = str(_get_v("insurance_company") or _get_v("insurer_name") or "").strip()
                        if comp_new:
                            session.detected_company = comp_new[:255]
                    if {"fields.policy_number", "fields.quotation_reference"} & changed_set:
                        is_cn_sess = (
                            (tenure.covernote_session_id and session.id == tenure.covernote_session_id)
                            or getattr(session, "document_type", None) == "covernote"
                        )
                        if is_cn_sess:
                            ref_val = str(
                                _get_v("policy_number")
                                if "fields.policy_number" in changed_set
                                else (_get_v("quotation_reference") or "")
                            ).strip()
                            tenure.policy_number = ref_val or None
                            session.policy_number = ref_val or None
                        elif "fields.quotation_reference" in changed_set:
                            qref_val = str(_get_v("quotation_reference") or "").strip()
                            session.quotation_ref = qref_val or None

                    from app.extraction.referred_case import is_referred_case_session
                    from app.services.tenure_identity_sync_service import sync_tenure_identity_transaction

                    if not is_referred_case_session(session, draft=draft):
                        try:
                            sp = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
                            with sp:
                                sync_tenure_identity_transaction(
                                    db,
                                    tenure.id,
                                    customer_name=str(c_name).strip() if c_name else None,
                                    ic_or_brn=str(c_ic).strip() if c_ic else None,
                                    vehicle_no=str(v_no).strip() if v_no else None,
                                    car_brand=str(v_brand).strip() if v_brand else None,
                                    car_model=str(v_model).strip() if v_model else None,
                                    engine_cc=(str(v_cc).strip() if v_cc is not None else "") if cc_patched else None,
                                    manufacture_year=v_year,
                                    vehicle_type=str(v_type).strip() if v_type else None,
                                    ownership_type=v_ownership,
                                    powertrain=str(v_pt).strip() if v_pt else None,
                                    chassis_no=str(v_chassis).strip() if v_chassis else None,
                                    engine_no=str(v_engine).strip() if v_engine else None,
                                    coverage_start_date=str(val_cov_start).strip() if val_cov_start else None,
                                    coverage_end_date=str(val_cov_end).strip() if val_cov_end else None,
                                    road_tax=val_rt,
                                    runner_fee=val_sf,
                                    include_road_tax=inc_rt,
                                    include_runner_fee=inc_rf,
                                    ncd_percentage=val_ncd_pct,
                                    motor_discount_pct=val_disc_pct,
                                    quotation_discount=val_flat_disc,
                                    coverage_type=val_cov_type,
                                    source_draft_id=draft.id,
                                    plate_change_mode=plate_mode,
                                    user_id=getattr(user, "id", None),
                                )
                        except (IntegrityError, ValueError):
                            sync_warnings.append(
                                "Master vehicle/customer registry could not update from custom formatting; your quotation edits were saved."
                            )

                # Sync comparison entries under this tenure (Invariant 2: Two-way quotation sync)
                from app.domain.quote_sync_engine import sync_comparison_from_workspace

                eff_rt_dec = parse_money_decimal(tenure.road_tax) if (tenure.include_road_tax is not False) else Decimal("0.00")
                eff_rf_dec = parse_money_decimal(tenure.runner_fee) if (tenure.include_runner_fee is not False) else Decimal("0.00")
                sync_comparison_from_workspace(
                    db,
                    session=session,
                    tenure=tenure,
                    draft=draft,
                    selections=selections,
                    changed_paths=changed_paths,
                    operation_names=operation_names,
                    benefit_mutation_ops=benefit_mutation_ops,
                    eff_rt=eff_rt_dec,
                    eff_rf=eff_rf_dec,
                )

        db.commit()
        db.refresh(draft)
    except AppError:
        db.rollback()
        raise
    session_ref = session.quotation_ref if session else None
    return {
        "draft_id": draft.id,
        "revision": draft.revision,
        "status": draft.status,
        "fields": _field_summary(draft, session_ref),
        "changed_paths": changed_paths,
        "generation_blockers": blockers,
        "warnings": sync_warnings,
    }

