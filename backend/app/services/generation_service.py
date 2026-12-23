"""Freeze an exact reviewed revision and enqueue one immutable PDF generation."""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import json
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
import uuid

from sqlalchemy import select, text
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.domain.motor.money import ZERO, to_decimal
from app.models.tables import (
    AuditEvent,
    BenefitConcept,
    BenefitFacet,
    BenefitPackage,
    BenefitPackagePlan,
    BenefitRelation,
    BusinessAsset,
    CatalogOffering,
    CompanyBenefitCondition,
    CompanyBenefitConfig,
    BenefitCatalogRevision,
    DraftBenefitSelection,
    DraftSourceLineDecision,
    GeneratedPdfVersion,
    InsuranceCompany,
    Job,
    OutputTemplateConfig,
    QuotationDraft,
    RenderSnapshot,
    Session,
    TemplateAsset,
    TemplatePageProfile,
    TemplateRevision,
    UploadedFile,
    new_id,
)
from app.rendering.render_context import (
    RenderContextError,
    adjusted_total_text,
    build_extras,
    canonical_context_hash,
    format_money_amount,
    resolve_benefit_cards,
)
from app.services.template_assets import resolve_template_asset
from app.services.template_revision_service import validate_template_config
from app.services.workspace_common import BUSINESS_ROLES, generation_blockers
from app.storage.supabase import StorageError, SupabaseStorage
from app.rendering.template_renderer import _balance_benefit_grid_elements, render_quotation_html


RENDERER_VERSION = "risklocker-v7.2"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _rows(db, model) -> list:
    return list(db.scalars(select(model)).all())


def _for_draft(db, model, draft_id: str) -> list:
    return list(db.scalars(select(model).where(model.draft_id == draft_id)).all())


def _field_text(fields: dict, name: str) -> str:
    raw = (fields or {}).get(name)
    value = raw.get("value") if isinstance(raw, dict) else raw
    return str(value or "").strip()


def _idempotency_key(value: str) -> str:
    key = (value or "").strip()
    if not key or len(key) > 160:
        raise AppError("A non-empty idempotency key of at most 160 characters is required.", 422)
    return key


def _existing_request(db, user, draft: QuotationDraft, key: str, revision: int) -> dict | None:
    version = db.scalar(
        select(GeneratedPdfVersion).where(
            GeneratedPdfVersion.draft_id == draft.id,
            GeneratedPdfVersion.idempotency_key == key,
        )
    )
    if version is not None:
        if version.draft_revision != revision:
            raise AppError("This idempotency key belongs to another draft revision.", 409)
        return {"created": False, "job": None, "version": version}

    job = db.scalar(
        select(Job).where(
            Job.job_type == "render_pdf",
            Job.idempotency_key == key,
        )
    )
    if job is not None:
        if job.owner_id != user.id:
            raise AppError("This idempotency key is already in use.", 409)
        payload = job.payload or {}
        if job.session_id != getattr(draft, "_generation_session_id", job.session_id) or int(payload.get("draft_revision") or 0) != revision:
            raise AppError("This idempotency key belongs to another generation request.", 409)
        return {"created": False, "job": job, "version": None}
    return None


def _to_jsonb_safe(obj: Any) -> Any:
    """Recursively convert Decimal leaves into JSONB-safe numbers."""
    if isinstance(obj, Decimal):
        return json.loads(str(obj))
    if isinstance(obj, dict):
        return {k: _to_jsonb_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonb_safe(v) for v in obj]
    return obj


def _template_config(draft: QuotationDraft, revision: TemplateRevision, page: TemplatePageProfile) -> dict:
    exact_override = (
        draft.layout_override is not None
        and draft.layout_override_template_id == revision.template_id
        and draft.layout_override_template_revision_id == revision.id
        and draft.layout_override_base_hash == revision.config_hash
    )
    raw_config = draft.layout_override if exact_override else revision.config
    config: dict = deepcopy(raw_config) if raw_config is not None else {}
    config.setdefault("version", 7 if revision.state == "published" else 2)
    page_w_dec = to_decimal(page.width, Decimal("595.28")) if page.width is not None else Decimal("595.28")
    page_h_dec = to_decimal(page.height, Decimal("841.89")) if page.height is not None else Decimal("841.89")
    page_w = json.loads(str(page_w_dec))
    page_h = json.loads(str(page_h_dec))
    config.setdefault("page_profile", {
        "profile_key": page.profile_key,
        "name": page.name,
        "width": page_w,
        "height": page_h,
        "unit": page.unit,
        "safe_margins": deepcopy(page.safe_margins or {}),
        "bleed": deepcopy(page.bleed or {}),
        "background_behavior": page.background_behavior,
    })
    canvas = config.setdefault("canvas", {})
    if isinstance(canvas, dict):
        canvas.setdefault("width", page_w)
        canvas.setdefault("height", page_h)
        canvas.setdefault("elements", [])
        preset_id = None
        preset_config = None
        if draft.fields and isinstance(draft.fields, dict):
            raw_p = draft.fields.get("benefit_preset")
            preset_id = raw_p.get("value") if isinstance(raw_p, dict) else raw_p
            raw_cfg = draft.fields.get("benefit_preset_config")
            cfg_val = raw_cfg.get("value") if isinstance(raw_cfg, dict) else raw_cfg
            if cfg_val and isinstance(cfg_val, str):
                try:
                    preset_config = json.loads(cfg_val)
                except Exception:
                    preset_config = None
            elif isinstance(cfg_val, dict):
                preset_config = cfg_val

        if preset_config or preset_id:
            for el in canvas.get("elements") or []:
                if el.get("type") == "benefit-grid":
                    if preset_id:
                        el["benefitPreset"] = str(preset_id)
                    if isinstance(preset_config, dict):
                        for k in [
                            "layoutMode", "columns", "cardStyle", "textDensity",
                            "iconSize", "shape", "elevation", "borderWidth", "borderStyle",
                            "imageFit", "iconPadShape", "titleSize", "titleWeight", "titleColor",
                            "textWrap", "valueBadgeStyle", "coverageSize", "coverageColor",
                            "descSize", "descWeight", "descColor", "costSize", "costColor", "costBgColor",
                            "bgColor", "borderColor", "textColor", "accentColor",
                            "rowHeight", "uniformHeight", "sectionVisibility",
                            "showDescription", "showCoverage", "showCost"
                        ]:
                            if k in preset_config:
                                el[k] = preset_config[k]
                    elif preset_id == "compact-minimal":
                        el["layoutMode"] = "masonry"
                        el["columns"] = 3
                        el["cardStyle"] = "minimal"
                        el["textDensity"] = "compact"
                    elif preset_id == "signature-2col":
                        el["layoutMode"] = "normal"
                        el["columns"] = 2
                        el["cardStyle"] = "standard"
                        el["textDensity"] = "normal"
                    elif preset_id == "elevated-3d":
                        el["layoutMode"] = "masonry"
                        el["columns"] = 3
                        el["cardStyle"] = "soft"
                    elif preset_id == "grid-tile":
                        el["layoutMode"] = "masonry"
                        el["columns"] = 3
                        el["cardStyle"] = "outlined"
                    elif preset_id == "dark-signature":
                        el["layoutMode"] = "masonry"
                        el["columns"] = 3
                        el["cardStyle"] = "standard"
    try:
        return validate_template_config(config, compatibility=revision.state == "compatibility")
    except ValueError as exc:
        raise AppError(f"The selected template revision is invalid: {exc}", 409) from exc


def _catalog_rows(db, draft: QuotationDraft) -> tuple[list, list, list, list, list]:
    if not draft.catalog_revision_id:
        return [], [], [], [], []
    offerings = list(
        db.scalars(
            select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
        ).all()
    )
    offering_ids = {item.id for item in offerings}
    concept_ids = {item.concept_id for item in offerings if item.concept_id}
    selections = list(
        db.scalars(
            select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id)
        ).all()
    )
    for sel in selections:
        if sel.concept_id:
            concept_ids.add(sel.concept_id)
    concepts = (
        list(db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(concept_ids))).all())
        if concept_ids
        else []
    )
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
        list(db.scalars(select(BenefitFacet).where(BenefitFacet.parent_concept_id.in_(concept_ids))).all())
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
        list(db.scalars(select(BenefitPackagePlan).where(BenefitPackagePlan.package_id.in_(package_ids))).all())
        if package_ids
        else []
    )
    return offerings, concepts, relations, facets, plans


def _referenced_asset_ids(config: dict, cards: dict) -> set[str]:
    from app.rendering.template_renderer import SYSTEM_DEFAULT_SLOTS

    asset_ids = {str(item) for item in (config.get("assets") or {}).values() if item}
    for element in (config.get("canvas") or {}).get("elements") or []:
        if element.get("assetId"):
            asset_ids.add(str(element["assetId"]))
        slot = element.get("assetSlot")
        eid = element.get("id") or ""
        if slot and slot in SYSTEM_DEFAULT_SLOTS:
            asset_ids.add(SYSTEM_DEFAULT_SLOTS[slot])
        elif eid in {"pay_holder", "text_ltaa394", "risklocker_logo"}:
            asset_ids.add(SYSTEM_DEFAULT_SLOTS["risklocker_logo"])
        elif eid in {"pay_bank_sub", "text_ul2w5ka", "bank_logo", "pay_bank_logo"}:
            asset_ids.add(SYSTEM_DEFAULT_SLOTS["bank_logo"])
        elif eid in {"rc_b_qr_code", "qr_code", "qr"}:
            asset_ids.add(SYSTEM_DEFAULT_SLOTS["qr_code"])
    for collection in cards.values():
        for card in collection:
            if card.get("asset_id"):
                asset_ids.add(str(card["asset_id"]))
    return asset_ids


def _snapshot_assets(db, config: dict, cards: dict, draft: QuotationDraft) -> tuple[dict, dict, dict]:
    from app.rendering.template_renderer import SYSTEM_DEFAULT_SLOTS

    config = deepcopy(config)
    config.setdefault("assets", {})
    for slot, default_id in SYSTEM_DEFAULT_SLOTS.items():
        config["assets"].setdefault(slot, default_id)

    from app.domain.logo_override import extract_logo_override_asset_id, extract_logo_override_text

    logo_override = (draft.display_options or {}).get("insurer_logo_override") if isinstance(draft.display_options, dict) else None
    override_text = extract_logo_override_text(logo_override)
    override_asset_id = extract_logo_override_asset_id(logo_override)
    if override_text:
        config["assets"]["insurer_logo"] = ""
    elif override_asset_id:
        config["assets"]["insurer_logo"] = override_asset_id
    elif draft.company_id:
        company = db.get(InsuranceCompany, draft.company_id)
        if company and company.logo_asset_id:
            config["assets"]["insurer_logo"] = company.logo_asset_id

    manifest: dict[str, dict] = {}
    embedded: dict[str, str] = {}
    hashes: dict[str, str] = {}
    for asset_id in sorted(_referenced_asset_ids(config, cards)):
        try:
            uuid.UUID(asset_id)
        except (ValueError, TypeError):
            continue
        business = db.get(BusinessAsset, asset_id)
        if business:
            derivative = (business.derivative_manifest or {}).get("pdf") or {}
            content_hash = str(derivative.get("content_hash") or business.content_hash)
            manifest[asset_id] = {
                "storage_path": str(derivative.get("storage_path") or business.storage_path),
                "content_type": str(derivative.get("content_type") or business.content_type),
                "content_hash": content_hash,
            }
            hashes[asset_id] = content_hash
            continue
        legacy = db.get(TemplateAsset, asset_id)
        if legacy and legacy.storage_path and legacy.storage_sha256:
            manifest[asset_id] = {
                "storage_path": legacy.storage_path,
                "content_type": legacy.content_type,
                "content_hash": legacy.storage_sha256,
            }
            hashes[asset_id] = legacy.storage_sha256
            continue
        try:
            resolved = resolve_template_asset(db, asset_id)
        except FileNotFoundError as exc:
            raise AppError("A template or benefit asset required for rendering is unavailable.", 409) from exc
        if isinstance(resolved, Path):
            data = resolved.read_bytes()
            content_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
        elif isinstance(resolved, (bytes, bytearray)):
            data = resolved
            content_type = "image/png"
        else:
            raise AppError("A template asset could not be frozen for rendering.", 409)
        content_hash = hashlib.sha256(data).hexdigest()
        embedded[asset_id] = f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}"
        hashes[asset_id] = content_hash
    return config, {"manifest": manifest, "embedded": embedded}, hashes


def get_company_catalog_key(company: Any) -> str:
    """Resolve canonical insurer key for benefit catalog lookup.

    Checks slug, then name, before falling back to etiqa.
    """
    if not company:
        return "etiqa"
    slug = (getattr(company, "slug", "") or "").strip().lower()
    if slug:
        return slug
    name = (getattr(company, "name", "") or "").strip().lower()
    if "mmip" in name or "motor insurance pool" in name:
        return "mmip"
    if "etiqa" in name:
        return "etiqa"
    if "lonpac" in name:
        return "lonpac"
    if "allianz" in name:
        return "allianz"
    if "qbe" in name:
        return "qbe"
    if "amgen" in name or "amassurance" in name:
        return "amassurance"
    if "takaful" in name or "stmb" in name:
        return "takaful_malaysia"
    if "kurnia" in name:
        return "kurnia"
    if "sompo" in name:
        return "berjaya_sompo"
    if "tune" in name:
        return "tune_protect"
    return name.split()[0] if name else "etiqa"


def build_render_snapshot_context(db, draft: QuotationDraft, revision: TemplateRevision) -> tuple[dict, dict]:
    page = db.get(TemplatePageProfile, revision.page_profile_id)
    template = db.get(OutputTemplateConfig, revision.template_id)
    if not page or not template:
        raise AppError("The selected template revision is incomplete.", 409)
    uploaded = db.get(UploadedFile, draft.uploaded_file_id)
    if not uploaded:
        raise AppError("The quotation source record is unavailable.", 409)
    selections = _for_draft(db, DraftBenefitSelection, draft.id)
    offerings, concepts, relations, facets, plans = _catalog_rows(db, draft)
    from app.services.benefit_catalog_matrix import get_catalog_for_product
    from app.services.windscreen_catalog_service import resolve_draft_windscreen_context
    from app.services.workspace_service import _workspace_extracted_benefits_section

    # Needs to be called with db, draft, decisions (empty list is fine for generation), selections
    extras_section = _workspace_extracted_benefits_section(db, draft, [], selections, concepts=concepts)
    eval_context, windscreen_meta = resolve_draft_windscreen_context(
        db,
        draft,
        extras_section.get("extras", []),
        selections=selections,
    )
    company = getattr(draft, "company", None)
    product = getattr(draft, "product", None)
    insurer_key = get_company_catalog_key(company)
    product_type = str(getattr(product, "name", "private_car") or "private_car") if product else "private_car"
    insurer_catalog = get_catalog_for_product(insurer_key, product_type)

    company_conditions = []
    company_configs = []
    company_bundles = []
    catalog_name = None
    if getattr(draft, "catalog_revision_id", None):
        try:
            from app.models.tables import BenefitCatalog
            cat_rev_obj = db.get(BenefitCatalogRevision, draft.catalog_revision_id)
            if cat_rev_obj and getattr(cat_rev_obj, "catalog_id", None):
                cat_obj = db.get(BenefitCatalog, cat_rev_obj.catalog_id)
                catalog_name = getattr(cat_obj, "name", None) if cat_obj else None
        except Exception:
            catalog_name = None
    if getattr(draft, "company_id", None):
        from app.services.business_setup_service import get_active_benefit_profile
        from app.services.company_benefit_bundle_service import load_active_company_bundles
        try:
            active_prof = get_active_benefit_profile(db)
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
                company_bundles = load_active_company_bundles(db, draft.company_id, profile_id=active_prof.id)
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
        betterment_policy_context = resolve_draft_betterment_policy_context(db, draft, company=company)
    except Exception:
        betterment_policy_context = None

    try:
        cards = resolve_benefit_cards(
            selections=selections,
            offerings=offerings,
            concepts=concepts,
            relations=relations,
            facets=facets,
            plans=plans,
            eval_context=eval_context,
            insurer_catalog=insurer_catalog,
            company_conditions=company_conditions,
            company_configs=company_configs,
            company_bundles=company_bundles,
            catalog_name=catalog_name,
            visual_profile_assets=visual_profile_assets,
            betterment_policy_context=betterment_policy_context,
            windscreen_meta=windscreen_meta,
        )
    except RenderContextError as exc:
        raise AppError(str(exc), 409) from exc
    config = _template_config(draft, revision, page)
    config, assets, asset_hashes = _snapshot_assets(db, config, cards, draft)
    extras = build_extras(selections, concepts, offerings)
    fields = deepcopy(draft.fields or {})
    from app.domain.motor.quotation_validity import resolve_workspace_validity_field
    from app.models.tables import CustomerAccount, InsuranceTenure, TrackedVehicle
    from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields

    session_obj = db.scalar(select(Session).where(Session.draft_id == draft.id)) if hasattr(db, "scalar") else None
    if (
        session_obj is not None
        and getattr(session_obj, "tenure_id", None)
        and not (draft.display_options or {}).get("ledger_plate_mismatch")
    ):
        tenure_obj = db.get(InsuranceTenure, session_obj.tenure_id) if hasattr(db, "get") else None
        if tenure_obj is not None:
            veh_obj = (
                db.get(TrackedVehicle, tenure_obj.tracked_vehicle_id)
                if getattr(tenure_obj, "tracked_vehicle_id", None)
                else None
            )
            cust_obj = (
                db.get(CustomerAccount, tenure_obj.customer_id)
                if getattr(tenure_obj, "customer_id", None)
                else None
            )
            is_historical_or_closed = (
                tenure_obj.stage == "Close - Win"
                or bool(getattr(tenure_obj, "covernote_session_id", None))
            )
            fields = apply_canonical_ledger_identity_to_fields(
                fields,
                tenure=tenure_obj,
                tv=veh_obj,
                cust=cust_obj,
                sync_plate=not is_historical_or_closed,
                overwrite_existing=True,
                respect_manual_decisions=draft.scalar_decisions,
            )

    resolved_company = company or (db.get(InsuranceCompany, draft.company_id) if getattr(draft, "company_id", None) else None)
    detected_company_name = getattr(session_obj, "detected_company", None) if session_obj else None
    resolved_validity = resolve_workspace_validity_field(
        fields,
        draft.scalar_decisions,
        company=resolved_company,
        company_name=detected_company_name,
    )
    fields["valid_until"] = resolved_validity
    if "quotation_validity" in fields:
        fields["quotation_validity"] = dict(resolved_validity)
    disp_opts = draft.display_options or {}
    round_tot = bool(disp_opts.get("round_total", False))
    inc_rt = disp_opts.get("include_road_tax") if "include_road_tax" in disp_opts else None
    inc_rf = disp_opts.get("include_runner_fee") if "include_runner_fee" in disp_opts else None

    if inc_rt is False:
        fields["roadtax"] = {"value": "0.00", "status": "ready", "message": ""}
        fields["road_tax_amount"] = {"value": "0.00", "status": "ready", "message": ""}
    if inc_rf is False:
        fields["service_fee"] = {"value": "0.00", "status": "ready", "message": ""}
        fields["runner_fee"] = {"value": "0.00", "status": "ready", "message": ""}

    total_decision = ((draft.scalar_decisions or {}).get("total_amount") or {}).get("decision")
    is_manual_total = total_decision == "edit" and bool(_field_text(fields, "total_amount"))

    adjusted_total = adjusted_total_text(
        fields,
        extras,
        round_total=round_tot,
        include_road_tax=inc_rt,
        include_runner_fee=inc_rf,
    )
    resolved_total = (
        _field_text(fields, "total_amount")
        if is_manual_total
        else (adjusted_total if adjusted_total else _field_text(fields, "total_amount"))
    )
    fields["total_premium_adjusted"] = {
        "value": resolved_total,
        "status": "ready",
        "message": "",
    }
    if resolved_total:
        fields["total_amount"] = {
            "value": resolved_total,
            "status": "ready",
            "message": "",
        }
    from app.domain.motor.discount_calculator import calculate_motor_discount, to_decimal_clean

    prem_for_disc = to_decimal_clean(
        _field_text(fields, "premium")
        or _field_text(fields, "coverage_premium")
        or _field_text(fields, "basic_premium_vehicle")
    )
    pct_for_disc = to_decimal_clean(_field_text(fields, "motor_discount_pct"))
    flat_for_disc = to_decimal_clean(_field_text(fields, "quotation_discount"))
    disc_bd = calculate_motor_discount(prem_for_disc, pct_for_disc, flat_for_disc)
    fields["motor_discount_amount"] = {"value": f"{disc_bd.pct_discount_amount:.2f}", "status": "ready", "message": ""}
    fields["effective_discount"] = {"value": f"{disc_bd.effective_discount:.2f}", "status": "ready", "message": ""}
    fields["net_motor_premium"] = {"value": f"{disc_bd.net_motor_premium:.2f}", "status": "ready", "message": ""}
    canvas = config.get("canvas") or {}
    raw_elements = canvas.get("elements") or []
    render_ctx = {
        "current_benefits": cards["current_benefits"],
        "available_addons": cards["available_addons"],
        "extras": extras,
        "betterment_policy_context": betterment_policy_context,
    }
    balanced = _balance_benefit_grid_elements(raw_elements, render_ctx)
    max_element_y = max((to_decimal(e.get("y"), ZERO) + to_decimal(e.get("h"), ZERO) for e in balanced), default=ZERO)
    base_height = to_decimal(config.get("page_profile", {}).get("height"), Decimal("1123"))
    if max_element_y + Decimal("30") > base_height:
        new_h = int(max_element_y + Decimal("30"))
        config["page_profile"]["height"] = new_h
        if "canvas" in config and isinstance(config["canvas"], dict):
            config["canvas"]["height"] = new_h

    context = _to_jsonb_safe({
        "schema_version": 1,
        "renderer_version": RENDERER_VERSION,
        "draft_id": draft.id,
        "draft_revision": draft.revision,
        "catalog_revision_id": draft.catalog_revision_id,
        "template_revision_id": revision.id,
        "template_revision_number": revision.revision_number,
        "template_name": template.name,
        "source_filename": uploaded.original_filename,
        "fields": fields,
        "template_config": config,
        "page_profile": deepcopy(config["page_profile"]),
        "current_benefits": cards["current_benefits"],
        "available_addons": cards["available_addons"],
        "groups": cards.get("groups", []),
        "extras": extras,
        "assets": assets,
        "display_options": {
            **(config.get("display_options") or {}),
            **(draft.display_options or {}),
        },
    })
    return context, asset_hashes


def request_version_generation(
    db,
    user,
    session_id: str,
    *,
    draft_revision: int,
    idempotency_key: str,
) -> dict:
    if user.role not in BUSINESS_ROLES:
        raise AppError("You do not have permission to generate quotation PDFs.", 403)
    key = _idempotency_key(idempotency_key)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"), {"lock_key": f"render_pdf:{key}"})
    session = db.get(Session, session_id)
    if not session:
        raise AppError("Session not found.", 404)
    draft = db.get(QuotationDraft, session.draft_id)
    if not draft or draft.deleted_at:
        raise AppError("Quotation not found.", 404)
    draft._generation_session_id = session.id
    # Never block generation on stale client revision; always generate against latest saved draft revision
    effective_revision = draft.revision
    existing = _existing_request(db, user, draft, key, effective_revision)
    if existing:
        return existing
    from app.services.workspace_service import _template_for_draft
    revision = _template_for_draft(db, draft)
    if not revision:
        from app.models.tables import TemplateRevision
        revision = db.scalars(
            select(TemplateRevision)
            .where(TemplateRevision.state.in_(["published", "compatibility"]))
            .order_by(TemplateRevision.revision_number.desc())
        ).first()
    if revision and draft.template_revision_id != revision.id:
        draft.template_revision_id = revision.id
    if not draft.catalog_revision_id:
        active_cat = db.scalars(
            select(BenefitCatalogRevision)
            .where(BenefitCatalogRevision.state.in_(["published", "compatibility"]))
            .order_by(BenefitCatalogRevision.revision_number.desc())
        ).first()
        if active_cat:
            draft.catalog_revision_id = active_cat.id

    if not revision:
        raise AppError("Choose a published template before generating.", 409)

    context, asset_hashes = build_render_snapshot_context(db, draft, revision)
    context_hash = canonical_context_hash(context)
    snapshot = db.scalar(
        select(RenderSnapshot).where(RenderSnapshot.context_hash == context_hash)
    )
    if snapshot is None:
        snapshot = RenderSnapshot(
            id=new_id(),
            draft_id=draft.id,
            draft_revision=draft.revision,
            catalog_revision_id=draft.catalog_revision_id,
            template_revision_id=revision.id,
            context_hash=context_hash,
            context=context,
            asset_hashes=asset_hashes,
            renderer_version=RENDERER_VERSION,
        )
        db.add(snapshot)
        db.flush()
    job = Job(
        id=new_id(),
        owner_id=user.id,
        session_id=session.id,
        uploaded_file_id=draft.uploaded_file_id,
        job_type="render_pdf",
        idempotency_key=key,
        state="queued",
        priority=100,
        payload={
            "render_snapshot_id": snapshot.id,
            "draft_id": draft.id,
            "draft_revision": draft.revision,
            "idempotency_key": key,
        },
        result={},
        safe_error={},
        progress=0,
        attempt=0,
        max_attempts=3,
        available_at=_utcnow(),
    )
    db.add(job)
    db.add(AuditEvent(
        id=new_id(),
        actor_id=user.id,
        action="quotation.generation_requested",
        entity_type="quotation_draft",
        entity_id=draft.id,
        details={
            "draft_revision": draft.revision,
            "template_revision_id": revision.id,
            "catalog_revision_id": draft.catalog_revision_id,
            "context_hash": context_hash,
            "job_id": job.id,
        },
    ))
    from app.services.session_service import touch_session_activity
    touch_session_activity(db, session, user)
    db.commit()
    return {"created": True, "job": job, "version": None}


def request_preview_render(db, user, session_id: str, *, draft_revision: int) -> RenderSnapshot:
    """Freeze or reuse the exact saved context used by final PDF generation."""

    if user.role not in BUSINESS_ROLES:
        raise AppError("You do not have permission to preview quotations.", 403)
    session = db.get(Session, session_id)
    if not session:
        raise AppError("Session not found.", 404)
    draft = db.get(QuotationDraft, session.draft_id)
    if not draft or draft.deleted_at:
        raise AppError("Quotation not found.", 404)
    from app.services.workspace_service import _template_for_draft
    revision = _template_for_draft(db, draft)
    if not revision:
        from app.models.tables import TemplateRevision
        revision = db.scalars(
            select(TemplateRevision)
            .where(TemplateRevision.state.in_(["published", "compatibility"]))
            .order_by(TemplateRevision.revision_number.desc())
        ).first()
    if revision and draft.template_revision_id != revision.id:
        draft.template_revision_id = revision.id
    if not revision:
        raise AppError("Choose a published template before previewing.", 409)
    context, asset_hashes = build_render_snapshot_context(db, draft, revision)
    context_hash = canonical_context_hash(context)
    snapshot = db.scalar(select(RenderSnapshot).where(RenderSnapshot.context_hash == context_hash))
    if snapshot is None:
        snapshot = RenderSnapshot(
            id=new_id(), draft_id=draft.id, draft_revision=draft.revision,
            catalog_revision_id=draft.catalog_revision_id, template_revision_id=revision.id,
            context_hash=context_hash, context=context, asset_hashes=asset_hashes,
            renderer_version=RENDERER_VERSION,
        )
        db.add(snapshot)
        from app.services.session_service import touch_session_activity
        touch_session_activity(db, session, user)
        db.commit()
    return snapshot


def _resolve_preview_assets(snapshot: RenderSnapshot, storage: SupabaseStorage) -> dict[str, str]:
    assets = snapshot.context.get("assets") or {}
    resolved = dict(assets.get("embedded") or {})
    for asset_id, item in sorted((assets.get("manifest") or {}).items()):
        try:
            data = storage.download_bytes(str(item.get("storage_path") or ""))
        except StorageError as exc:
            raise AppError("A frozen preview asset is temporarily unavailable.", 503) from exc
        expected = str(item.get("content_hash") or "")
        if hashlib.sha256(data).hexdigest() != expected:
            raise AppError("A frozen preview asset failed its integrity check.", 503)
        resolved[asset_id] = f"data:{item.get('content_type') or 'application/octet-stream'};base64,{base64.b64encode(data).decode('ascii')}"
    return resolved


def render_snapshot_preview_html(db, user, snapshot_id: str, settings) -> str:
    if user.role not in BUSINESS_ROLES:
        raise AppError("You do not have permission to preview quotations.", 403)
    snapshot = db.get(RenderSnapshot, snapshot_id)
    if not snapshot or canonical_context_hash(snapshot.context) != snapshot.context_hash:
        raise AppError("Preview not found.", 404)
    context = snapshot.context
    resolved = _resolve_preview_assets(snapshot, SupabaseStorage(settings))
    return render_quotation_html(
        context.get("fields") or {},
        template_name=str(context.get("template_name") or "Risklocker Quotation"),
        template_config=context.get("template_config") or {},
        render_context={
            "current_benefits": context.get("current_benefits") or [],
            "available_addons": context.get("available_addons") or [],
            "groups": context.get("groups") or [],
            "extras": context.get("extras") or [],
            "total_premium_adjusted": (context.get("fields") or {}).get("total_premium_adjusted", {}).get("value") or context.get("total_premium_adjusted"),
            "display_options": context.get("display_options") or {},
        },
        resolved_assets=resolved,
    )
