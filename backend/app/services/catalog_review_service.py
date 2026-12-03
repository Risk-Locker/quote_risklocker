"""Pin an unambiguous published catalog and seed its reviewed base benefits."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.domain.benefits import BenefitValue
from app.models.tables import (
    BenefitAlias,
    BenefitCatalog,
    BenefitCatalogRevision,
    BenefitConcept,
    BenefitPackage,
    BenefitPackagePlan,
    BenefitPackagePlanItem,
    BenefitProfile,
    BenefitRelation,
    CatalogOffering,
    CompanyBenefitConfig,
    CoverageType,
    DraftBenefitSelection,
    DraftSourceLineDecision,
    ExtractionBenefitLine,
    ExtractionRecord,
    InsuranceCompany,
    InsuranceProduct,
    InsuranceProductTier,
    QuotationDraft,
    Segment,
    VehicleCategory,
    VehicleSubcategory,
    new_id,
)


def _rows(db, model) -> list:
    return list(db.scalars(select(model)).all())


def _norm(value: Any = "") -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _field_value(fields: dict, *names: str) -> str:
    for name in names:
        raw = (fields or {}).get(name)
        value = raw.get("value") if isinstance(raw, dict) else raw
        if str(value or "").strip():
            return str(value).strip()
    return ""


def _single_exact(rows: list[Any], name: str) -> Any | None:
    matches = [item for item in rows if str(getattr(item, "name", "")).strip().casefold() == name.casefold()]
    return matches[0] if len(matches) == 1 else None


def _resolve_vehicle_category(db, text_val: str, draft_fields: dict | None = None) -> str | None:
    from app.extraction.entity_classifier import is_commercial_heavy_vehicle

    combined = []
    if text_val:
        combined.append(text_val)
    if draft_fields:
        for k in (
            "vehicle_class",
            "vehicle_type",
            "vehicle_category",
            "car_model",
            "car_brand",
            "make_model",
            "vehicle_description",
            "product_name",
            "engine_cc",
            "capacity",
            "cubic_capacity",
        ):
            raw = draft_fields.get(k)
            v = raw.get("value") if isinstance(raw, dict) else raw
            if v:
                combined.append(str(v))
    all_text = " ".join(combined)
    if not all_text:
        return None
    normalized = _norm(all_text)
    categories = _rows(db, VehicleCategory)

    vtype_val = _field_value(draft_fields or {}, "vehicle_type", "vehicle_class", "vehicle_category")
    cmodel_val = f"{_field_value(draft_fields or {}, 'car_brand', 'make')} {_field_value(draft_fields or {}, 'car_model', 'model', 'make_model')}".strip()
    cap_val = _field_value(draft_fields or {}, "engine_cc", "capacity", "cubic_capacity")

    # 1. Commercial Vehicle / Lorry (highest priority to prevent brand names like Mitsubishi/Hino/Volvo/Toyota/Sany from triggering car)
    lorry_words = (
        "lorry", "truck", "commercial", "rigid", "trailer", "tipper", "van", "bus", "prime mover",
        "c permit", "a permit", "general haulage", "own goods", "isuzu npr", "isuzu nqr", "isuzu elf",
        "hino", "fuso", "canter", "ud trucks", "scania", "sinotruk", "sany", "daihatsu delta", "toyota dyna",
        "goods vehicle",
    )
    if (
        is_commercial_heavy_vehicle(vehicle_type=vtype_val or text_val, car_model=cmodel_val, capacity_str=cap_val)
        or any(w in normalized for w in lorry_words)
    ):
        for cat in categories:
            if cat.category_key in {"commercial_vehicle", "lorry"}:
                return cat.id

    # 2. Motorcycle (explicit keywords only)
    if any(w in normalized for w in ("motorcycle", "motor cycle", "motosikal", "moped", "kapcai", "scooter", "superbike", "yamaha", "honda ex5", "honda wave", "modenas", "sym", "vespa", "kawasaki")):
        for cat in categories:
            if cat.category_key == "motorcycle":
                return cat.id

    # 3. Passenger Car (including popular models, body types, and brands)
    car_words = (
        "car", "private car", "saloon", "sedan", "suv", "mpv", "hatchback", "coupe", "wagon", "passenger",
        "vellfire", "alphard", "myvi", "axia", "bezza", "alza", "ativa", "aruz", "vios", "city", "civic",
        "corolla", "camry", "accord", "crv", "hrv", "cx 5", "cx 3", "cx 30", "saga", "persona", "iriz",
        "exora", "x50", "x70", "x90", "s70", "yaris", "fortuner", "hilux", "triton", "d max", "navara",
        "ranger", "mercedes", "bmw", "audi", "volkswagen", "golf", "passat", "tiguan", "porsche", "tesla",
        "byd", "atto", "dolphin", "seal", "proton", "perodua", "toyota", "honda", "nissan", "mazda",
        "hyundai", "kia", "subaru", "volvo", "suzuki", "mitsubishi", "peugeot", "lexus"
    )
    if any(w in normalized for w in car_words):
        for cat in categories:
            if cat.category_key in {"car", "private_car"}:
                return cat.id

    for cat in categories:
        if _norm(cat.name) in normalized or _norm(cat.category_key) in normalized:
            return cat.id

    # Default to passenger car if vehicle no / plate, engine cc, or car details are present
    if draft_fields and (draft_fields.get("vehicle_no") or draft_fields.get("engine_cc") or draft_fields.get("car_model") or draft_fields.get("car_brand")):
        for cat in categories:
            if cat.category_key in {"car", "private_car"}:
                return cat.id

    return None


def _resolve_segment(db, draft_fields: dict) -> str | None:
    from app.extraction.entity_classifier import is_corporate_name, is_private_passenger_class

    cust_raw = (draft_fields or {}).get("customer_name")
    cust_val = cust_raw.get("value") if isinstance(cust_raw, dict) else cust_raw
    client_type_raw = (draft_fields or {}).get("client_type")
    client_type_val = client_type_raw.get("value") if isinstance(client_type_raw, dict) else client_type_raw
    vclass_val = _field_value(draft_fields or {}, "vehicle_class")
    cap_val = _field_value(draft_fields or {}, "engine_cc", "capacity", "cubic_capacity")
    vtype_val = _field_value(draft_fields or {}, "vehicle_type", "vehicle_category")
    prod_val = _field_value(draft_fields or {}, "product_name")

    segments = _rows(db, Segment)
    comm_keys = {"company_commercial", "commercial", "corporate"}
    priv_keys = {"private", "individual"}

    # Explicit Private Passenger class without Company Car / Lorry commercial policy wording -> Private segment
    if (
        is_private_passenger_class(vehicle_class=vclass_val, capacity_str=cap_val)
        and "lorry" not in vtype_val.lower()
        and "company car" not in prod_val.lower()
        and "commercial" not in prod_val.lower()
    ):
        for seg in segments:
            if seg.segment_key in priv_keys:
                return seg.id

    # High priority: Corporate entity or Company Car / Commercial Lorry
    if is_corporate_name(str(cust_val or "")) or str(client_type_val or "").lower() == "company":
        for seg in segments:
            if seg.segment_key in comm_keys:
                return seg.id

    combined = []
    for k in ("policy_type", "vehicle_type", "vehicle_category", "product_name", "customer_name"):
        raw = (draft_fields or {}).get(k)
        v = raw.get("value") if isinstance(raw, dict) else raw
        if v:
            combined.append(str(v))
    normalized = _norm(" ".join(combined))

    if any(w in normalized for w in ("commercial", "perdagangan", "company car", "corporate", "fleet", "lorry")):
        for seg in segments:
            if seg.segment_key in comm_keys:
                return seg.id

    if any(w in normalized for w in ("private", "persendirian", "individual", "personal")):
        for seg in segments:
            if seg.segment_key in priv_keys:
                return seg.id

    return None


def _resolve_coverage_type(db, text_val: str) -> str | None:
    if not text_val:
        return None
    normalized = _norm(text_val)
    coverages = _rows(db, CoverageType)
    if any(w in normalized for w in ("third party fire", "tpft", "fire and theft", "fire theft")):
        for cov in coverages:
            if cov.coverage_key == "third_party_fire_theft":
                return cov.id
    if any(w in normalized for w in ("third party", "tp", "third party only", "tpo")):
        for cov in coverages:
            if cov.coverage_key == "third_party":
                return cov.id
    if "comprehensive" in normalized or "comp" in normalized:
        for cov in coverages:
            if cov.coverage_key == "comprehensive":
                return cov.id
    for cov in coverages:
        if _norm(cov.name) in normalized or _norm(cov.coverage_key) in normalized:
            return cov.id
    return None


def pin_catalog_context(db, draft: QuotationDraft) -> BenefitCatalogRevision | None:
    """Pin only an exact or best-dimension matching published catalog; never guess arbitrarily."""

    if not draft.company_id:
        return None

    pinned_company = next(
        (c for c in _rows(db, InsuranceCompany) if str(getattr(c, "id", "") or "") == str(draft.company_id)),
        None,
    )
    is_mmip_company = bool(
        pinned_company
        and ("mmip" in str(pinned_company.slug or pinned_company.name or "").lower() or "motor insurance pool" in str(pinned_company.name or "").lower())
    )

    # 1. Resolve vehicle & coverage dimensions
    raw_vehicle = _field_value(draft.fields or {}, "vehicle_type", "vehicle_category", "car_model", "vehicle_description", "vehicle_model", "make_model")
    resolved_vehicle_cat_id = _resolve_vehicle_category(db, raw_vehicle, draft.fields or {})
    raw_coverage = "Third Party" if is_mmip_company else _field_value(draft.fields or {}, "coverage_type", "coverage", "policy_type")
    if is_mmip_company and isinstance(draft.fields, dict):
        draft.fields["coverage_type"] = {"value": "Third Party", "status": "ready", "message": ""}
    resolved_coverage_id = _resolve_coverage_type(db, raw_coverage)
    resolved_segment_id = _resolve_segment(db, draft.fields or {})

    # Powertrain classification (EV vs ICE)
    from app.extraction.entity_classifier import classify_vehicle_ev_status
    cbrand = _field_value(draft.fields or {}, "car_brand", "vehicle_make", "make", "brand", "car_make")
    cmodel = _field_value(draft.fields or {}, "car_model", "vehicle_model", "model", "vehicle_description", "make_model")
    cc_val = _field_value(draft.fields or {}, "engine_cc", "engine_capacity", "cubic_capacity", "cc", "capacity")
    vtype_cur = _field_value(draft.fields or {}, "vehicle_type", "vehicle_category")
    is_ev, _ = classify_vehicle_ev_status(cbrand or "", cmodel or raw_vehicle or "", cc_val or "", vtype_cur or None)

    # 2. Resolve product (invalidate stale coverage OR EV/ICE powertrain mismatch!)
    products = [item for item in _rows(db, InsuranceProduct) if item.company_id == draft.company_id and item.status == "active"]
    if draft.product_id:
        curr_prod = next((p for p in products if p.id == draft.product_id), None)
        if not curr_prod:
            draft.product_id = None
        else:
            p_is_ev = "(ev)" in curr_prod.name.lower() or " ev" in curr_prod.name.lower()
            if p_is_ev != bool(is_ev):
                has_matching_engine_prod = any(
                    ("(ev)" in p.name.lower() or " ev" in p.name.lower()) == bool(is_ev)
                    for p in products
                )
                if has_matching_engine_prod:
                    draft.product_id = None
                    draft.tier_id = None
                    draft.catalog_revision_id = None
        if draft.product_id and curr_prod and resolved_coverage_id:
            cov_row = db.get(CoverageType, resolved_coverage_id) if resolved_coverage_id else None
            cov_key = str(cov_row.coverage_key).lower() if cov_row else ""
            if cov_key == "comprehensive":
                if any(w in curr_prod.name.lower() for w in ("tpft", "third party", "tpo", "fire and theft", "fire & theft")):
                    draft.product_id = None
            elif cov_key == "third_party_fire_theft":
                if not any(w in curr_prod.name.lower() for w in ("tpft", "fire and theft", "fire & theft", "third party fire")):
                    draft.product_id = None
            elif cov_key == "third_party":
                if not any(w in curr_prod.name.lower() for w in ("third party", "tpo")) or any(w in curr_prod.name.lower() for w in ("tpft", "fire")):
                    draft.product_id = None
    product_name = _field_value(draft.fields or {}, "product_name", "product")
    if not draft.product_id and product_name:
        exact = _single_exact(products, product_name)
        if not exact:
            p_norm = _norm(product_name)
            fuzzy_matches = [p for p in products if p_norm in _norm(p.name) or _norm(p.name) in p_norm]
            if len(fuzzy_matches) == 1:
                exact = fuzzy_matches[0]
            elif len(fuzzy_matches) > 1 and len({_norm(p.name) for p in fuzzy_matches}) > 1:
                # 1. Filter by vehicle category if vehicle is known
                v_filtered = fuzzy_matches
                raw_v_text = (raw_vehicle or "").lower()
                is_car = not any(w in raw_v_text for w in ("motorcycle", "bike", "motosikal", "lorry", "truck", "commercial", "haulage"))
                if is_car:
                    v_filtered = [p for p in v_filtered if not any(w in p.name.lower() for w in ("motorcycle", "bike", "lorry", "commercial", "haulage"))]
                elif any(w in raw_v_text for w in ("motorcycle", "bike", "motosikal")):
                    v_filtered = [p for p in v_filtered if any(w in p.name.lower() for w in ("motorcycle", "bike", "motosikal"))]
                elif any(w in raw_v_text for w in ("lorry", "truck", "commercial", "haulage")):
                    v_filtered = [p for p in v_filtered if any(w in p.name.lower() for w in ("lorry", "truck", "commercial", "haulage"))]

                if not v_filtered:
                    v_filtered = fuzzy_matches

                # 2. Filter by coverage type (Comprehensive vs TPFT vs Third Party)
                cov_row = db.get(CoverageType, resolved_coverage_id) if resolved_coverage_id else None
                cov_key = str(cov_row.coverage_key).lower() if cov_row else ""

                cov_matches = []
                if cov_key == "third_party_fire_theft":
                    cov_matches = [p for p in v_filtered if any(w in p.name.lower() for w in ("tpft", "fire and theft", "fire & theft", "third party fire"))]
                elif cov_key == "third_party":
                    cov_matches = [p for p in v_filtered if any(w in p.name.lower() for w in ("third party", "tpo")) and not any(w in p.name.lower() for w in ("tpft", "fire"))]
                else:  # Comprehensive or default
                    # In Malaysian motor insurance, a product without (TPFT) or (Third Party) is Comprehensive (e.g. 'SOMPO Motor (Private Car)')
                    comp_explicit = [p for p in v_filtered if "comprehensive" in p.name.lower()]
                    comp_implicit = [p for p in v_filtered if not any(w in p.name.lower() for w in ("tpft", "third party", "tpo", "fire and theft", "fire & theft"))]
                    cov_matches = comp_explicit if comp_explicit else comp_implicit

                target_candidates = cov_matches if cov_matches else v_filtered

                # 3. EV vs ICE powertrain matching
                if is_ev:
                    ev_cov = [p for p in target_candidates if "(ev)" in p.name.lower() or " ev" in p.name.lower()]
                    exact = ev_cov[0] if ev_cov else target_candidates[0]
                else:
                    ice_cov = [p for p in target_candidates if "(ev)" not in p.name.lower() and " ev" not in p.name.lower()]
                    exact = ice_cov[0] if ice_cov else target_candidates[0]
        if exact:
            draft.product_id = exact.id
    if not draft.product_id:
        candidate_products = list(products)
        raw_v_text = (raw_vehicle or "").lower()
        if resolved_vehicle_cat_id:
            matching_v = [p for p in candidate_products if getattr(p, "vehicle_category_id", None) == resolved_vehicle_cat_id]
            if matching_v:
                candidate_products = matching_v
        if not resolved_vehicle_cat_id or len(candidate_products) > 1:
            if any(w in raw_v_text for w in ("lorry", "truck", "commercial", "rigid", "trailer", "tipper", "prime mover", "c permit", "a permit", "haulage", "isuzu npr", "hino", "fuso", "canter", "ud trucks")):
                lorry_prods = [p for p in candidate_products if "lorry" in p.name.lower() or "haulage" in p.name.lower() or "commercial vehicle" in p.name.lower()]
                if lorry_prods:
                    candidate_products = lorry_prods
            elif any(w in raw_v_text for w in ("motorcycle", "bike", "yamaha", "honda ex5", "motosikal")):
                bike_prods = [p for p in candidate_products if "motorcycle" in p.name.lower() or "bike" in p.name.lower()]
                if bike_prods:
                    candidate_products = bike_prods
            elif any(w in raw_v_text for w in ("car", "saloon", "vellfire", "toyota", "proton", "perodua", "honda", "sedan", "suv", "mpv", "private")):
                car_prods = [p for p in candidate_products if ("car" in p.name.lower() or "auto365" in p.name.lower() or "private" in p.name.lower()) and "motorcycle" not in p.name.lower() and "lorry" not in p.name.lower()]
                if car_prods:
                    candidate_products = car_prods

        # Apply EV vs ICE powertrain filter BEFORE coverage name filter so ICE products without
        # 'Comprehensive' in their product name (e.g. 'Takaful myMotor (Private Car)', 'SOMPO Motor')
        # are never wiped out by 'Private Car Comprehensive (EV)' products!
        if len(candidate_products) > 1:
            if is_ev:
                ev_prods = [p for p in candidate_products if "(ev)" in p.name.lower() or " ev" in p.name.lower()]
                if ev_prods:
                    candidate_products = ev_prods
            else:
                ice_prods = [p for p in candidate_products if "(ev)" not in p.name.lower() and " ev" not in p.name.lower()]
                if ice_prods:
                    candidate_products = ice_prods

        raw_cov_text = (raw_coverage or "").lower()
        if "tpft" in raw_cov_text or "fire" in raw_cov_text:
            tpft_prods = [p for p in candidate_products if "tpft" in p.name.lower() or "fire" in p.name.lower()]
            if tpft_prods:
                candidate_products = tpft_prods
        elif ("third party" in raw_cov_text or "tpo" in raw_cov_text) and "fire" not in raw_cov_text and "comprehensive" not in raw_cov_text:
            tp_prods = [p for p in candidate_products if ("third party" in p.name.lower() or "tpo" in p.name.lower()) and "tpft" not in p.name.lower() and "fire" not in p.name.lower()]
            if tp_prods:
                candidate_products = tp_prods
        else:
            # In Malaysian motor insurance, any product not explicitly marked TPFT or Third Party is Comprehensive
            non_tp_prods = [
                p for p in candidate_products
                if not any(tok in p.name.lower() for tok in ("tpft", "third party", "tpo", "fire and theft", "fire & theft"))
            ]
            if non_tp_prods:
                candidate_products = non_tp_prods

        if resolved_segment_id and len(candidate_products) > 1:
            seg_product_ids = {
                item.product_id
                for item in _rows(db, BenefitCatalog)
                if item.company_id == draft.company_id
                and item.status in {"active", "published", "draft"}
                and item.segment_id == resolved_segment_id
                and item.product_id
            }
            matching_s = [p for p in candidate_products if getattr(p, "segment_id", None) == resolved_segment_id or p.id in seg_product_ids]
            if matching_s:
                candidate_products = matching_s

        if len(candidate_products) > 1:
            tier_val = _field_value(draft.fields or {}, "tier_name", "product_tier", "plan_name")
            prod_val = _field_value(draft.fields or {}, "product_name", "detected_package_name")
            if tier_val:
                matched_tier = [p for p in candidate_products if tier_val.lower() in p.name.lower()]
                if len(matched_tier) == 1:
                    draft.product_id = matched_tier[0].id
            if not draft.product_id and prod_val:
                matched_exact = [p for p in candidate_products if p.name.lower() == prod_val.lower()]
                if len(matched_exact) == 1:
                    draft.product_id = matched_exact[0].id
            if not draft.product_id and any("auto365" in p.name.lower() for p in candidate_products):
                lite_p = next((p for p in candidate_products if "lite" in p.name.lower()), None)
                if lite_p:
                    draft.product_id = lite_p.id

            if not draft.product_id:
                # Primary canonical fallbacks per category:
                primary_names = [
                    "private car protector",
                    "private car secure",
                    "sompo motor (private car)",
                    "comprehensive private car",
                    "takaful mymotor",
                    "tune protect motor easy",
                    "auto365 comprehensive lite",
                    "auto365 comprehensive plus",
                    "commercial lorry (own goods - c permit)",
                    "commercial vehicle protector",
                    "motorcycle policy (private)",
                    "motorcycle365",
                    "sompo motorcycle (private motorcycle)",
                ]
                for p_name in primary_names:
                    found = next((p for p in candidate_products if p_name in p.name.lower()), None)
                    if found:
                        draft.product_id = found.id
                        break
        elif len(candidate_products) == 1:
            draft.product_id = candidate_products[0].id

    # 3. Resolve legacy tier (if product has tiers)
    tiers = [item for item in _rows(db, InsuranceProductTier) if item.product_id == draft.product_id and item.status == "active"] if draft.product_id else []
    if draft.tier_id and all(item.id != draft.tier_id for item in tiers):
        draft.tier_id = None
    tier_name = _field_value(draft.fields or {}, "tier_name", "product_tier", "plan_name")
    if not draft.tier_id and tier_name:
        exact = _single_exact(tiers, tier_name)
        if exact:
            draft.tier_id = exact.id
    if not draft.tier_id and not tier_name and len(tiers) == 1:
        draft.tier_id = tiers[0].id

    # 4. Find candidate catalogs for this company
    catalogs = [
        item for item in _rows(db, BenefitCatalog)
        if item.company_id == draft.company_id
        and item.status in {"active", "published", "draft"}
    ]
    if draft.product_id:
        matching_prod = [item for item in catalogs if item.product_id == draft.product_id]
        if matching_prod:
            catalogs = matching_prod
    if draft.tier_id:
        matching_tier = [item for item in catalogs if item.tier_id == draft.tier_id]
        if matching_tier:
            catalogs = matching_tier

    # Filter candidate catalogs by segment if available (Private vs Commercial)
    if resolved_segment_id and len(catalogs) > 1:
        matching_s = [item for item in catalogs if item.segment_id == resolved_segment_id]
        if matching_s:
            catalogs = matching_s

    # Filter candidate catalogs by vehicle category if available
    if resolved_vehicle_cat_id and len(catalogs) > 1:
        matching_v = [item for item in catalogs if item.vehicle_category_id == resolved_vehicle_cat_id]
        if matching_v:
            catalogs = matching_v

    # Filter candidate catalogs by coverage type if available
    if resolved_coverage_id and len(catalogs) > 1:
        matching_c = [item for item in catalogs if item.coverage_type_id == resolved_coverage_id]
        if matching_c:
            catalogs = matching_c

    # Filter candidate catalogs by engine type (EV vs ICE) BEFORE tier tie-break
    if len(catalogs) > 1:
        target_engine = "ev" if is_ev else "ice"
        matching_e = [item for item in catalogs if (item.engine_type or "ice") == target_engine]
        if matching_e:
            catalogs = matching_e
        elif not is_ev:
            catalogs = [item for item in catalogs if (item.engine_type or "ice") != "ev"]

    # Match catalog name / tier hint (e.g. 'auto365 Comprehensive Plus' under shared 'Private Car Comprehensive' product)
    if len(catalogs) > 1:
        tier_hint = _field_value(draft.fields or {}, "tier_name", "product_tier", "plan_name", "product_name", "detected_package_name")
        if tier_hint:
            hint_norm = _norm(tier_hint)
            exact_cat = [item for item in catalogs if _norm(item.name) == hint_norm]
            if exact_cat:
                catalogs = exact_cat
            else:
                fuzzy_cat = [item for item in catalogs if hint_norm and (hint_norm in _norm(item.name) or _norm(item.name) in hint_norm)]
                if fuzzy_cat:
                    catalogs = fuzzy_cat

    # If still multiple catalogs (e.g. multi-tier ladder catalogs for the same vehicle/coverage):
    # Default to the lowest tier / base catalog (or 'auto365 Comprehensive Lite' before Plus/Premier if no hint matched)
    target_catalog = None
    if len(catalogs) == 1:
        target_catalog = catalogs[0]
    elif len(catalogs) > 1:
        def _cat_sort_key(c):
            if c.tier_id:
                t = next((tr for tr in tiers if tr.id == c.tier_id), None)
                if t:
                    return (0, int(t.sort_order), t.name)
            return (1, 0, c.name)
        sorted_catalogs = sorted(catalogs, key=_cat_sort_key)
        target_catalog = sorted_catalogs[0]
    else:
        # Fall back to single active/published company catalog
        company_catalogs = [
            item for item in _rows(db, BenefitCatalog)
            if item.company_id == draft.company_id and item.status in {"active", "published"}
        ]
        if len(company_catalogs) == 1:
            target_catalog = company_catalogs[0]
            if not draft.product_id and target_catalog.product_id:
                draft.product_id = target_catalog.product_id
        else:
            draft.catalog_revision_id = None
            return None

    revisions = [
        item for item in _rows(db, BenefitCatalogRevision)
        if item.catalog_id == target_catalog.id and item.state == "published"
    ]
    if not revisions:
        revisions = [
            item for item in _rows(db, BenefitCatalogRevision)
            if item.catalog_id == target_catalog.id and item.state == "draft"
        ]
    if not revisions:
        draft.catalog_revision_id = None
        return None

    revision = max(revisions, key=lambda item: (int(item.revision_number), str(item.id)))
    draft.catalog_revision_id = revision.id
    if target_catalog.product_id and not draft.product_id:
        draft.product_id = target_catalog.product_id
    if target_catalog.tier_id and not draft.tier_id:
        draft.tier_id = target_catalog.tier_id
    return revision


def seed_base_benefits(db, draft: QuotationDraft, revision: BenefitCatalogRevision) -> int:
    existing = [item for item in _rows(db, DraftBenefitSelection) if item.draft_id == draft.id]
    existing_offerings = {item.catalog_offering_id for item in existing if item.catalog_offering_id}
    existing_concepts = {item.concept_id for item in existing if item.state == "current" and item.concept_id}
    existing_keys = {item.selection_key for item in existing if item.selection_key}

    # Find primary package for this draft:
    # 1. draft.package_id if set and valid in revision
    # 2. Check if extracted tier/plan fields explicitly detect a specific package
    # 3. catalog.package_id if set and valid in revision
    # 4. Lowest-sort active comprehensive package in revision
    catalogs = [item for item in _rows(db, BenefitCatalog) if item.id == revision.catalog_id]
    catalog_pkg_id = catalogs[0].package_id if catalogs else None

    revision_packages = [
        item for item in _rows(db, BenefitPackage)
        if item.catalog_revision_id == revision.id
        and item.package_kind == "comprehensive"
        and item.status == "active"
    ]
    primary_pkg_id = None
    if revision_packages:
        valid_ids = {item.id for item in revision_packages}
        if getattr(draft, "package_id", None) and draft.package_id in valid_ids:
            primary_pkg_id = draft.package_id
        else:
            detected_tier_text = ""
            for k in ("product_tier", "tier_name", "plan_name", "detected_package_name"):
                val = _field_value(draft.fields or {}, k)
                if val:
                    detected_tier_text += f" {val}"
            if detected_tier_text:
                norm_tier = _norm(detected_tier_text)
                matched_pkg = next(
                    (
                        p for p in revision_packages
                        if (_norm(p.name) in norm_tier or norm_tier in _norm(p.name))
                        or (p.package_key and (_norm(p.package_key) in norm_tier or norm_tier in _norm(p.package_key)))
                    ),
                    None,
                )
                if matched_pkg:
                    primary_pkg_id = matched_pkg.id

            if not primary_pkg_id:
                if catalog_pkg_id and catalog_pkg_id in valid_ids:
                    primary_pkg_id = catalog_pkg_id
                else:
                    primary_pkg_id = min(revision_packages, key=lambda item: (item.sort_order if item.sort_order is not None else 0, item.name)).id

        if not getattr(draft, "package_id", None):
            draft.package_id = primary_pkg_id

    all_offerings = list(
        db.scalars(
            select(CatalogOffering)
            .join(BenefitConcept, CatalogOffering.concept_id == BenefitConcept.id)
            .where(
                CatalogOffering.catalog_revision_id == revision.id,
                CatalogOffering.status.in_(["active", "compatibility"]),
                BenefitConcept.status == "active",
            )
        ).all()
    )

    # Re-link existing selections to new offering IDs if catalog was revised
    off_by_concept = {str(o.concept_id): o for o in all_offerings if o.concept_id}
    for item in existing:
        if item.item_kind == "catalog" and str(item.concept_id or "") in off_by_concept:
            matched_off = off_by_concept[str(item.concept_id)]
            if item.catalog_offering_id != matched_off.id:
                item.catalog_offering_id = matched_off.id

    base_offerings = []
    disabled_concept_ids: set[str] = set()
    if getattr(draft, "company_id", None):
        from app.services.business_setup_service import get_active_benefit_profile
        try:
            active_profile = get_active_benefit_profile(db)
            if active_profile:
                disabled_concept_ids = set(
                    db.scalars(
                        select(CompanyBenefitConfig.concept_id).where(
                            CompanyBenefitConfig.company_id == draft.company_id,
                            CompanyBenefitConfig.profile_id == active_profile.id,
                            CompanyBenefitConfig.is_enabled.is_(False),
                        )
                    ).all()
                )
        except Exception:
            disabled_concept_ids = set()

    vtype = _field_value(draft.fields or {}, "vehicle_type")
    cmodel = _field_value(draft.fields or {}, "car_model")
    raw_v = (vtype + " " + cmodel).lower()
    is_lorry = any(k in raw_v for k in ["lorry", "truck", "rigid", "trailer", "haulage", "c permit", "a permit", "commercial vehicle", "commercial lorry"])
    is_bike = any(k in raw_v for k in ["motorcycle", "bike", "motosikal"])

    # Map concept details for invariant checks
    concept_map = {str(c.id): c for c in db.scalars(select(BenefitConcept)).all()}

    betterment_policy_ctx: dict[str, Any] | None = None
    try:
        from app.domain.betterment_engine import resolve_draft_betterment_policy_context
        betterment_policy_ctx = resolve_draft_betterment_policy_context(db, draft)
    except Exception:
        betterment_policy_ctx = None

    for item in all_offerings:
        if str(item.concept_id) in disabled_concept_ids:
            continue
        c_obj = concept_map.get(str(item.concept_id))
        ckey = (c_obj.concept_key if c_obj else "").lower()
        clabel = (c_obj.label if c_obj else "").lower()

        # Invariant 1: Lorries CANNOT have towing
        if is_lorry and any(k in (ckey + " " + clabel) for k in ["towing", "roadside assistance", "battery depletion"]):
            continue
        # Invariant 2: Motorcycles CANNOT have windscreen
        if is_bike and "windscreen" in (ckey + " " + clabel):
            continue
        # Invariant 3: Betterment base seeding respects insurer/age policy (e.g. >10yo cars never auto-seed QBE free waiver)
        if betterment_policy_ctx is not None and ("betterment" in ckey or "betterment" in clabel):
            if betterment_policy_ctx.get("placement") != "box1_free":
                continue

        is_included = item.role == "included" or (item.offering_kind == "base" and item.role is None)
        if not is_included:
            continue
        # If package hierarchy applies, only seed offerings for the primary package (or product-wide)
        if primary_pkg_id and item.applies_to_type == "package" and item.applies_to_id != primary_pkg_id:
            continue
        base_offerings.append(item)

    created = 0
    for offering in sorted(base_offerings, key=lambda item: (int(item.sort_order or 0), item.offering_key)):
        sel_key = f"catalog:{offering.offering_key}"[:160]
        if offering.id in existing_offerings or offering.concept_id in existing_concepts or sel_key in existing_keys:
            continue
        db.add(DraftBenefitSelection(
            id=new_id(),
            draft_id=draft.id,
            selection_key=sel_key,
            catalog_offering_id=offering.id,
            concept_id=offering.concept_id,
            item_kind="catalog",
            state="current",
            cost_status="included",
            label_override=offering.label_override,
            typed_value_override=None,
            evidence_snapshot={"catalog_revision_id": revision.id, "source": "published_base"},
            sort_order=int(offering.sort_order or 0),
        ))
        existing_offerings.add(offering.id)
        existing_concepts.add(offering.concept_id)
        existing_keys.add(sel_key)
        created += 1
    return created


def initialize_catalog_review(db, draft: QuotationDraft) -> dict:
    revision = pin_catalog_context(db, draft)
    if revision is None:
        return {"catalog_revision_id": None, "base_benefits_created": 0}
    return {
        "catalog_revision_id": revision.id,
        "base_benefits_created": seed_base_benefits(db, draft, revision),
    }


def _normalized_value(value) -> dict | None:
    try:
        return BenefitValue.model_validate(value).model_dump(mode="json", exclude_none=True)
    except Exception:
        return None


def _scalar_equal(left, right) -> bool:
    try:
        return Decimal(str(left)) == Decimal(str(right))
    except (InvalidOperation, TypeError, ValueError):
        return str(left) == str(right)


def _value_matches(typed_value, extracted: dict | None) -> bool:
    left = _normalized_value(typed_value)
    right = _normalized_value(extracted)
    if left is None or right is None:
        return False
    for key in ("type", "value", "unit", "unlimited", "region", "currency", "max_days"):
        if left.get(key) is None and right.get(key) is None:
            continue
        if key == "value":
            if left.get("value") is not None or right.get("value") is not None:
                if not _scalar_equal(left.get("value"), right.get("value")):
                    return False
            continue
        if str(left.get(key) or "") != str(right.get(key) or ""):
            return False
    return True


def _upsert_auto_selection(
    db,
    selections: list[DraftBenefitSelection],
    *,
    draft_id: str,
    selection_key: str,
    catalog_offering_id: str | None,
    concept_id: str | None,
    source_line_id: str | None,
    item_kind: str,
    cost_status: str,
    label_override: str | None,
    typed_value_override: Any,
    bundle_tier_id: str | None,
    evidence_snapshot: dict,
    sort_order: int,
    selected_by: str | None,
    price: dict | None,
    package_plan_id: str | None = None,
) -> DraftBenefitSelection:
    """Create or reactivate a DraftBenefitSelection without violating uq_draft_benefit_selection_key."""
    clean_key = selection_key[:160]
    existing = next((s for s in selections if s.selection_key == clean_key), None)
    if existing is not None:
        existing.catalog_offering_id = catalog_offering_id
        existing.concept_id = concept_id
        existing.source_line_id = source_line_id
        existing.item_kind = item_kind
        existing.state = "current"
        existing.superseded_by_id = None
        existing.cost_status = cost_status
        existing.label_override = label_override
        existing.typed_value_override = typed_value_override
        existing.bundle_tier_id = bundle_tier_id
        existing.evidence_snapshot = evidence_snapshot
        existing.sort_order = sort_order
        existing.selected_by = selected_by
        existing.price = price
        existing.package_plan_id = package_plan_id
        return existing

    sel = DraftBenefitSelection(
        id=new_id(),
        draft_id=draft_id,
        selection_key=clean_key,
        catalog_offering_id=catalog_offering_id,
        concept_id=concept_id,
        source_line_id=source_line_id,
        item_kind=item_kind,
        state="current",
        cost_status=cost_status,
        label_override=label_override,
        typed_value_override=typed_value_override,
        bundle_tier_id=bundle_tier_id,
        evidence_snapshot=evidence_snapshot,
        sort_order=sort_order,
        selected_by=selected_by,
        price=price,
        package_plan_id=package_plan_id,
    )
    db.add(sel)
    selections.append(sel)
    return sel


def auto_apply_extracted_benefits(db, draft: QuotationDraft) -> dict:
    """Apply confidently extracted benefit values onto the pinned catalog.

    Upgrades replace their current in place; unknown variants become exact
    overrides; unmatched selected lines stay as source-only evidence.
    """

    if not draft.catalog_revision_id:
        return {"applied": 0}
    if hasattr(db, "flush"):
        db.flush()
    extraction = db.scalar(
        select(ExtractionRecord).where(ExtractionRecord.uploaded_file_id == draft.uploaded_file_id)
    )
    if extraction is None:
        return {"applied": 0}
    lines = [
        item for item in db.scalars(
            select(ExtractionBenefitLine).where(ExtractionBenefitLine.extraction_record_id == extraction.id)
        ).all()
        if item.extraction_record_id == extraction.id
    ]
    decisions = {
        item.source_line_id: item
        for item in db.scalars(
            select(DraftSourceLineDecision).where(DraftSourceLineDecision.draft_id == draft.id)
        ).all()
        if item.draft_id == draft.id
    }
    selections = [
        item for item in db.scalars(
            select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id)
        ).all()
        if item.draft_id == draft.id
    ]
    offerings = [
        item for item in db.scalars(
            select(CatalogOffering).where(CatalogOffering.catalog_revision_id == draft.catalog_revision_id)
        ).all()
        if item.catalog_revision_id == draft.catalog_revision_id
    ]
    offering_by_id = {item.id: item for item in offerings}
    relations = [
        item for item in db.scalars(
            select(BenefitRelation).where(BenefitRelation.catalog_revision_id == draft.catalog_revision_id)
        ).all()
        if item.catalog_revision_id == draft.catalog_revision_id
    ]
    applied = 0

    all_concepts = {str(c.id): c for c in db.scalars(select(BenefitConcept)).all()}
    concepts_by_key = {c.concept_key: c for c in all_concepts.values()}
    concepts_by_norm = {_norm(c.label): c for c in all_concepts.values()}

    # Load all active BenefitAlias phrases and match_dataset tokens for deterministic alias resolution
    alias_norm_to_concept: dict[str, BenefitConcept] = {}
    for c in all_concepts.values():
        for m_tok in (c.match_dataset or []):
            n_tok = _norm(m_tok)
            if len(n_tok) >= 4:
                alias_norm_to_concept.setdefault(n_tok, c)
    for ba in db.scalars(select(BenefitAlias).where(BenefitAlias.status == "active")).all():
        c_obj = all_concepts.get(str(ba.benefit_id))
        if c_obj:
            for p_raw in (ba.phrase, ba.normalized_phrase):
                n_p = _norm(p_raw)
                if len(n_p) >= 3:
                    alias_norm_to_concept[n_p] = c_obj

    from app.services.company_benefit_bundle_service import load_active_company_bundles
    from app.services.bundle_plan_matcher import (
        build_allowed_company_concept_ids,
        extract_plan_tier_token,
        is_base_auto365_policy_label,
        is_foreign_exclusive_bundle_concept,
        match_bundle_for_text,
        resolve_bundle_tier,
    )

    catalog_name = None
    try:
        cat_rev = db.get(BenefitCatalogRevision, draft.catalog_revision_id)
        if cat_rev and getattr(cat_rev, "catalog_id", None):
            cat_obj = db.get(BenefitCatalog, cat_rev.catalog_id)
            catalog_name = getattr(cat_obj, "name", None) if cat_obj else None
    except Exception:
        catalog_name = None

    company_bundles = load_active_company_bundles(db, getattr(draft, "company_id", None))
    allowed_company_concept_ids = build_allowed_company_concept_ids(
        db,
        company_id=getattr(draft, "company_id", None),
        offerings=offerings,
        company_bundles=company_bundles,
    )

    def _is_foreign_exclusive_concept(concept_id_or_obj: Any) -> bool:
        return is_foreign_exclusive_bundle_concept(
            concept_id_or_obj,
            allowed_company_concept_ids,
            concepts_by_id=all_concepts,
        )

    # Deterministically rescue purchased bundled PA / accounting-named riders from raw text if omitted by AI extraction
    raw_page_text = getattr(extraction, "page_text", None)
    raw_full_text = getattr(extraction, "raw_text", None)
    if (raw_page_text or raw_full_text) and hasattr(db, "add"):
        from app.extraction.benefit_lines import extract_purchased_accounting_rider_lines
        from app.extraction.page_filter import split_operative_pages

        raw_pages = (
            list(raw_page_text)
            if isinstance(raw_page_text, list) and raw_page_text
            else ([{"page": 1, "text": str(raw_full_text)}] if raw_full_text else [])
        )
        operative_pages, _ = split_operative_pages(raw_pages)
        existing_dicts = [
            {
                "raw_label": getattr(l, "raw_label", ""),
                "candidate_mappings": list(getattr(l, "candidate_mappings", None) or []),
            }
            for l in lines
        ]
        concepts_for_rescue = [
            {"concept_id": str(c.id), "concept_key": c.concept_key, "label": c.label}
            for c in all_concepts.values()
        ]
        rescued_items = extract_purchased_accounting_rider_lines(
            operative_pages,
            existing_lines=existing_dicts,
            db_benefit_concepts=concepts_for_rescue,
            company_bundles=company_bundles,
        )
        existing_line_ids = {getattr(l, "line_id", None) for l in lines}
        for r_item in rescued_items:
            r_line_id = str(r_item.get("line_id") or "")
            if not r_line_id or r_line_id in existing_line_ids:
                continue
            r_cands = list(r_item.get("candidate_mappings") or [])
            r_cid = str(r_cands[0].get("concept_id") or "").strip() if r_cands else ""
            if not r_cid and r_cands and r_cands[0].get("concept_key"):
                c_match = concepts_by_key.get(str(r_cands[0]["concept_key"]).lower().replace("_", "-"))
                if c_match:
                    r_cid = str(c_match.id)
                    r_cands[0]["concept_id"] = r_cid
            if r_cid:
                manual_or_removed = any(
                    str(s.concept_id) == r_cid
                    and (
                        s.state == "removed"
                        or (isinstance(s.evidence_snapshot, dict) and s.evidence_snapshot.get("manually_edited"))
                    )
                    for s in selections
                )
                if manual_or_removed:
                    continue
            new_ebl = ExtractionBenefitLine(
                id=new_id(),
                extraction_record_id=extraction.id,
                line_id=r_line_id[:160],
                raw_label=str(r_item.get("raw_label") or "")[:500],
                normalized_label=str(r_item.get("normalized_label") or "")[:500],
                page_number=int(r_item.get("page_number") or 1),
                section=str(r_item.get("section") or "Contribution Summary")[:255],
                source_scope=str(r_item.get("source_scope") or "selected")[:60],
                line_kind=str(r_item.get("line_kind") or "benefit_candidate")[:60],
                inclusion_state=str(r_item.get("inclusion_state") or "selected")[:40],
                evidence={"text": r_item.get("raw_text"), "premium_cost": r_item.get("premium_cost")},
                candidate_mappings=r_cands,
                extracted_value=r_item.get("extracted_value"),
            )
            db.add(new_ebl)
            new_dec = DraftSourceLineDecision(
                id=new_id(),
                draft_id=draft.id,
                source_line_id=new_ebl.id,
                disposition="unresolved",
            )
            db.add(new_dec)
            lines.append(new_ebl)
            decisions[new_ebl.id] = new_dec
            existing_line_ids.add(r_line_id)
            if isinstance(getattr(extraction, "benefit_lines", None), list):
                extraction.benefit_lines = [*(extraction.benefit_lines or []), r_item]
                try:
                    flag_modified(extraction, "benefit_lines")
                except Exception:
                    pass

    real_quotation_phrase_map: tuple[tuple[tuple[str, ...], str], ...] = (
        (("windscreen", "wndscrn", "w screen", "cermin", "cermin berlapis", "endorsement 89", "endt 89", "endorsement 97"), "windscreen"),
        (("any authorised driver", "any authorized driver", "all rider", "semua penunggang", "authorised driver", "pemandu yang diberi kuasa", "all driver", "endorsement 108"), "all-drivers"),
        (("make vehicle aged", "vehicle aged 6", "endorsement 113", "endt 113", "endorsement 030", "endorsement 30", "waiver of betterment", "betterment"), "betterment-protection"),
        (("legal liab of passenger", "legal liability of passenger", "negligent act", "llna", "endorsement 72", "endt 72", "llop"), "legal-liability-of-passengers"),
        (("legal liability to passenger", "passenger liability cover", "endorsement 100", "endt 100", "lltp", "llp"), "legal-liability-to-passengers"),
        (("convulsions of nature", "inclusion of special perils", "special perils", "endorsement 57", "endt 57"), "special-perils"),
        (("strike riot", "civil commotion", "endorsement 101", "endorsement 106", "106 a", "srcc"), "strike-riot-civil-commotion"),
        (("unlimited towing", "24 hour auto assist", "emergency towing", "roadside assistance"), "towing"),
        (("e assist smart driver", "smart driver pa", "sdpa pa 96"), "smart-driver-pa"),
        (("repair warranty", "workmanship warranty", "panel workmanship"), "repair-workmanship-warranty"),
        (("assessed repair time", "endorsement 112", "endt 112", "cart"), "repair-allowance"),
        (("ncd relief", "ncd protector", "endorsement 111", "endt 111"), "ncd-relief"),
        (("drive less save more", "pay as you drive"), "payd-telematics"),
        (("motor pa plus",), "motor-pa-plus"),
        (("private car 365", "pc365", "pc 365", "365 plan"), "private-car-365"),
        (("takaful cash care pa", "takaful cash care", "cash care pa"), "takaful-cash-care-pa"),
        (("private car driver and passenger takaful", "driver and passenger takaful", "driver passenger protection", "dppp"), "driver-passenger-protector"),
        (("oto 360",), "oto-360"),
    )

    for line in sorted(lines, key=lambda item: int(item.page_number or 0)):
        decision = decisions.get(line.id)
        if decision is None:
            continue
        state_str = str(line.inclusion_state or "").lower()
        if state_str in {"omitted", "rejected", "excluded", "declined"}:
            if decision.disposition == "unresolved":
                decision.disposition = "omitted"
            continue

        target_concept_id = None
        premium_cost = None
        cov_limit = None
        plan_tier_raw = None
        for mapping in list(line.candidate_mappings or []):
            m_cid = str(mapping.get("concept_id") or "").strip()
            if m_cid:
                if not all_concepts or m_cid in all_concepts:
                    target_concept_id = all_concepts[m_cid].id if m_cid in all_concepts else m_cid
            elif mapping.get("concept_key"):
                c_k = str(mapping["concept_key"]).lower().replace("_", "-")
                if c_k in concepts_by_key:
                    target_concept_id = concepts_by_key[c_k].id
            if mapping.get("premium_cost"):
                premium_cost = mapping.get("premium_cost")
            if mapping.get("plan_tier"):
                plan_tier_raw = str(mapping.get("plan_tier")).strip()
            if mapping.get("coverage_limit"):
                raw_cl = str(mapping.get("coverage_limit")).strip()
                if any(c.isdigit() for c in raw_cl) or raw_cl.lower() == "unlimited":
                    cov_limit = raw_cl

        if all_concepts and target_concept_id and str(target_concept_id) not in all_concepts:
            target_concept_id = None
        if _is_foreign_exclusive_concept(target_concept_id):
            target_concept_id = None

        # Never treat AmAssurance's base policy header (auto365 Comprehensive Lite/Plus/Premier) as Private Car 365 add-on
        raw_lbl_str = str(line.raw_label or "")
        if is_base_auto365_policy_label(raw_lbl_str):
            if decision.disposition == "unresolved":
                decision.disposition = "omitted"
            continue

        if not premium_cost:
            premium_cost = getattr(line, "premium_cost", None)
        if not premium_cost and isinstance(line.extracted_value, dict):
            if line.extracted_value.get("semantic_role") == "premium":
                premium_cost = line.extracted_value.get("value")
            premium_cost = premium_cost or line.extracted_value.get("premium_cost") or (line.extracted_value.get("premium") or {}).get("amount")
        if not premium_cost and isinstance(line.evidence, dict):
            premium_cost = line.evidence.get("premium_cost") or line.evidence.get("cost")

        if not cov_limit:
            cov_limit = getattr(line, "coverage_limit", None)
        if not cov_limit and isinstance(line.extracted_value, dict):
            if line.extracted_value.get("semantic_role") in {"limit", "insured_limit"}:
                cov_limit = line.extracted_value.get("value")
            cov_limit = cov_limit or line.extracted_value.get("coverage_limit")
        if not cov_limit and isinstance(line.evidence, dict):
            cov_limit = line.evidence.get("coverage_limit") or line.evidence.get("limit")

        # Sanitize cov_limit: must have digits or be unlimited
        if cov_limit:
            cl_str = str(cov_limit).strip()
            if not any(c.isdigit() for c in cl_str) and cl_str.lower() != "unlimited":
                cov_limit = None

        ev_text = (line.evidence.get("text") or "") if isinstance(line.evidence, dict) else (str(line.evidence) if line.evidence else "")
        raw_text_check = f"{line.raw_label or ''} {ev_text}".lower()
        if re.search(r"[:=\-]?\s*(?:no|tidak|false|bukan)\b", raw_text_check):
            if decision.disposition == "unresolved":
                decision.disposition = "omitted"
            continue

        line_full_text = f"{line.raw_label or ''} {ev_text} {plan_tier_raw or ''} {cov_limit or ''}".strip()
        if not plan_tier_raw:
            plan_tier_raw = extract_plan_tier_token(line_full_text)

        matched_bundle = None
        if not target_concept_id:
            # Prefer company-scoped bundle match before generic global phrase/alias fallbacks
            matched_bundle = match_bundle_for_text(
                line_full_text,
                company_bundles,
                catalog_name=catalog_name,
                concept_id=None,
            )
            if matched_bundle is not None:
                target_concept_id = matched_bundle.primary_concept_id

        if not target_concept_id:
            line_norm = _norm(line.raw_label or line.normalized_label)
            is_llop_negligent_line = "negligent act" in line_norm or "llna" in line_norm
            # 1. Exact or phrase match against real quotation phrase table
            for phrases, target_ckey in real_quotation_phrase_map:
                if is_llop_negligent_line and target_ckey == "legal-liability-to-passengers":
                    continue
                if any(p in line_norm for p in phrases):
                    c_match = concepts_by_key.get(target_ckey)
                    if c_match and not _is_foreign_exclusive_concept(c_match):
                        target_concept_id = c_match.id
                        break
            # 2. Exact or word-bounded match against active BenefitAlias rows & match_dataset
            if not target_concept_id and line_norm in alias_norm_to_concept:
                cand_c = alias_norm_to_concept[line_norm]
                if not (is_llop_negligent_line and cand_c.concept_key == "legal-liability-to-passengers") and not _is_foreign_exclusive_concept(cand_c):
                    target_concept_id = cand_c.id
            if not target_concept_id:
                for alias_k, c_obj in alias_norm_to_concept.items():
                    if is_llop_negligent_line and c_obj.concept_key == "legal-liability-to-passengers":
                        continue
                    if _is_foreign_exclusive_concept(c_obj):
                        continue
                    if len(alias_k) >= 5 and f" {alias_k} " in f" {line_norm} ":
                        target_concept_id = c_obj.id
                        break
            # 3. Concept label fallback
            if not target_concept_id:
                for norm_k, c_obj in concepts_by_norm.items():
                    if is_llop_negligent_line and c_obj.concept_key == "legal-liability-to-passengers":
                        continue
                    if _is_foreign_exclusive_concept(c_obj):
                        continue
                    if len(line_norm) >= 6 and (norm_k in line_norm or re.search(r"\b" + re.escape(line_norm) + r"\b", norm_k)):
                        if line_norm in {"total", "cover", "plan", "contribution", "premium", "driver", "vehicle", "basic", "gross"}:
                            continue
                        target_concept_id = c_obj.id
                        break

        if matched_bundle is None:
            matched_bundle = match_bundle_for_text(
                line_full_text,
                company_bundles,
                catalog_name=catalog_name,
                concept_id=target_concept_id,
            )
        if not target_concept_id and matched_bundle is not None:
            target_concept_id = matched_bundle.primary_concept_id

        if not target_concept_id:
            if decision.disposition == "unresolved":
                decision.disposition = "source_only"
            continue

        if matched_bundle is None and target_concept_id:
            matched_bundle = match_bundle_for_text(
                line_full_text,
                company_bundles,
                catalog_name=catalog_name,
                concept_id=target_concept_id,
            )

        resolved_bundle_tier = None
        bundle_tier_uncertain = False
        if matched_bundle is not None:
            resolved_bundle_tier, bundle_tier_uncertain = resolve_bundle_tier(
                matched_bundle,
                extra_text=line_full_text,
            )

        from app.domain.benefits import is_auto_coverage_allowed_for_benefit

        target_concept = all_concepts.get(str(target_concept_id))
        target_ckey = getattr(target_concept, "concept_key", None) if target_concept else None
        if cov_limit and not is_auto_coverage_allowed_for_benefit(target_ckey, raw_lbl_str, cov_limit, premium_cost):
            cov_limit = None

        extracted = line.extracted_value if isinstance(line.extracted_value, dict) else None
        if isinstance(extracted, dict):
            sem_role = str(extracted.get("semantic_role") or "").lower()
            ext_val_str = str(extracted.get("value") or "").strip().lower()
            # Never treat a pure premium/fee extraction or 'Included' marker as a coverage limit override
            if sem_role == "premium" or (sem_role == "amount" and ext_val_str in {"", "0", "0.0", "0.00"}) or ext_val_str in {"included", "selected", "yes", "standard"}:
                extracted = None
            elif not is_auto_coverage_allowed_for_benefit(target_ckey, raw_lbl_str, extracted, premium_cost):
                extracted = None
        if extracted is None:
            ev_dict = line.evidence if isinstance(line.evidence, dict) else {}
            ev_str = str(cov_limit or ev_dict.get("coverage_limit") or ev_dict.get("limit") or "")
            if ev_str and ev_str.lower() not in {"included", "standard", "yes", "true", "selected", "optional"} and is_auto_coverage_allowed_for_benefit(target_ckey, raw_lbl_str, ev_str, premium_cost):
                has_digits = bool(re.search(r"\d", ev_str))
                is_pure_money = bool(re.match(r"^\s*(?:RM\s*)?[\d]+(?:,\d{3})*(?:\.\d{1,2})?\s*$", ev_str, re.IGNORECASE))
                if is_pure_money:
                    clean_limit = ev_str.upper().replace("RM", "").replace(",", "").strip()
                    extracted = {
                        "type": "money",
                        "value": clean_limit,
                        "currency": "MYR",
                        "semantic_role": "limit",
                        "display_text": f"RM {clean_limit}",
                    }
                elif has_digits or ev_str.strip().lower() == "unlimited":
                    extracted = {
                        "type": "custom",
                        "value": ev_str.strip(),
                        "display_text": ev_str.strip(),
                    }

        concept_offerings = [item for item in offerings if str(item.concept_id) == str(target_concept_id)]
        current = next(
            (item for item in selections if str(item.concept_id) == str(target_concept_id) and item.state == "current"),
            None,
        )
        if current is not None and current.catalog_offering_id in offering_by_id:
            current_offering = offering_by_id[current.catalog_offering_id]
            if matched_bundle is not None and resolved_bundle_tier is not None:
                current.bundle_tier_id = resolved_bundle_tier.id
                if getattr(matched_bundle, "force_box2", True):
                    current.cost_status = "paid"
                curr_ev = dict(current.evidence_snapshot or {})
                curr_ev["extracted_label"] = line.raw_label
                curr_ev["bundle_id"] = matched_bundle.id
                curr_ev["plan_tier"] = resolved_bundle_tier.label
                curr_ev["plan_tier_uncertain"] = bundle_tier_uncertain
                if bundle_tier_uncertain:
                    curr_ev["needs_review_reason"] = f"Plan level not detected on {matched_bundle.name} — defaulted to {resolved_bundle_tier.label}. Please verify."
                current.evidence_snapshot = curr_ev
            if _value_matches(current_offering.typed_value, extracted):
                decision.disposition = "mapped"
                decision.selection_id = current.id
                continue
            # Check relations or same-concept upgrade options without requiring an explicit edge
            upgrade_ids = {
                item.to_offering_id
                for item in relations
                if item.from_offering_id == current.catalog_offering_id and item.relation_kind == "replaces"
            }
            matched = next((item for item in concept_offerings if item.id in upgrade_ids and _value_matches(item.typed_value, extracted)), None)
            if matched is None:
                matched = next(
                    (item for item in concept_offerings if (item.offering_kind in {"upgrade", "optional"} or item.role in {"addon_option", "bundle_component"}) and _value_matches(item.typed_value, extracted)),
                    None,
                )
            if matched is not None:
                price_dict = None
                has_pos_cost = False
                if premium_cost:
                    clean_p = str(premium_cost).upper().replace("RM", "").replace(",", "").strip()
                    try:
                        val_num = float(clean_p)
                        if val_num > 0:
                            has_pos_cost = True
                            price_dict = {"amount": val_num, "value": val_num, "currency": "MYR"}
                    except ValueError:
                        price_dict = {"amount": clean_p, "currency": "MYR"}
                elif matched.optional_price:
                    price_dict = deepcopy(matched.optional_price)

                from app.domain.benefit_pricing import parse_money_decimal as _parse_dec_amt
                _applied_str = f"{_parse_dec_amt(price_dict):.2f}" if (has_pos_cost or price_dict) else "0.00"
                new_selection = _upsert_auto_selection(
                    db,
                    selections,
                    draft_id=draft.id,
                    selection_key=f"catalog:{matched.offering_key}"[:160],
                    catalog_offering_id=matched.id,
                    concept_id=target_concept_id,
                    source_line_id=line.id,
                    item_kind="catalog",
                    cost_status="paid" if (has_pos_cost or (matched_bundle and getattr(matched_bundle, "force_box2", True))) else (current.cost_status or "included"),
                    label_override=matched.label_override if (matched and matched.label_override) else None,
                    typed_value_override=extracted if not _value_matches(matched.typed_value, extracted) else None,
                    bundle_tier_id=resolved_bundle_tier.id if resolved_bundle_tier else None,
                    evidence_snapshot={
                        "source_line_id": line.id,
                        "source": "extracted_upgrade",
                        "is_detected": True,
                        "extracted_label": line.raw_label,
                        "raw_text": ev_text or line.raw_label,
                        "plan_tier": resolved_bundle_tier.label if resolved_bundle_tier else plan_tier_raw,
                        "plan_tier_uncertain": bundle_tier_uncertain,
                        **({"bundle_id": matched_bundle.id} if matched_bundle else {}),
                        **({"needs_review_reason": f"Plan level not detected on {matched_bundle.name} — defaulted to {resolved_bundle_tier.label}. Please verify."} if (matched_bundle and resolved_bundle_tier and bundle_tier_uncertain) else {}),
                        "applied_to_premium": _applied_str,
                    },
                    sort_order=int(matched.sort_order or 0),
                    selected_by=draft.owner_id,
                    price=price_dict,
                )
                if current.id != new_selection.id:
                    current.state = "superseded"
                    current.superseded_by_id = new_selection.id
                applied += 1
                decision.disposition = "mapped"
                decision.selection_id = new_selection.id
            else:
                if extracted is not None:
                    current.typed_value_override = extracted
                elif not (isinstance(current.evidence_snapshot, dict) and current.evidence_snapshot.get("manually_edited")):
                    current.typed_value_override = None
                if premium_cost:
                    clean_p = str(premium_cost).upper().replace("RM", "").replace(",", "").strip()
                    try:
                        val_num = float(clean_p)
                        if val_num > 0:
                            current.cost_status = "paid"
                            current.price = {"amount": val_num, "value": val_num, "currency": "MYR"}
                            curr_ev = dict(current.evidence_snapshot or {})
                            curr_ev["applied_to_premium"] = f"{val_num:.2f}"
                            current.evidence_snapshot = curr_ev
                    except ValueError:
                        pass
                applied += 1
                decision.disposition = "mapped"
                decision.selection_id = current.id
            continue

        if current is None:
            optionals = [item for item in concept_offerings if item.offering_kind in {"optional", "upgrade"} or item.role in {"addon_option", "bundle_component"}]
            matched = next((item for item in optionals if _value_matches(item.typed_value, extracted)), None)
            if matched is None and len(optionals) == 1:
                matched = optionals[0]
            elif matched is None and optionals:
                matched = optionals[0]
            typed_val = None
            if isinstance(extracted, dict):
                if extracted.get("type") in {"money", "distance", "percentage", "per_day", "custom", "boolean", "text"}:
                    typed_val = deepcopy(extracted)
                elif "amount" in extracted or "currency" in extracted:
                    typed_val = {
                        "type": "money",
                        "value": str(extracted.get("amount") or extracted.get("value") or ""),
                        "currency": str(extracted.get("currency") or "MYR"),
                        "semantic_role": "limit",
                    }
                elif "value" in extracted and extracted.get("value") is not None:
                    typed_val = {"type": "custom", "display_text": str(extracted.get("value"))}

            if matched is not None:
                selection_id = new_id()
                price_dict = None
                has_pos_cost = False
                is_explicitly_included = False
                if premium_cost:
                    clean_p = str(premium_cost).upper().replace("RM", "").replace(",", "").strip()
                    try:
                        val_num = float(clean_p)
                        if val_num > 0:
                            has_pos_cost = True
                            price_dict = {"type": "money", "value": val_num, "amount": val_num, "currency": "MYR"}
                        elif val_num == 0.0:
                            is_explicitly_included = True
                    except ValueError:
                        if clean_p.lower() in {"included", "foc", "free", "standard", "complimentary", "nil", "none"}:
                            is_explicitly_included = True

                ev_candidates = [
                    cov_limit,
                    line.evidence.get("evidence") if isinstance(line.evidence, dict) else None,
                    line.evidence.get("text") if isinstance(line.evidence, dict) else None,
                ]
                for m in list(line.candidate_mappings or []):
                    if isinstance(m, dict) and m.get("evidence"):
                        ev_candidates.append(m.get("evidence"))
                for ev_val in ev_candidates:
                    if ev_val and str(ev_val).strip().lower() in {"included", "foc", "free", "standard", "complimentary", "base"}:
                        is_explicitly_included = True
                        break

                raw_l_lower = (line.raw_label or "").lower()
                if any(w in raw_l_lower for w in ["(included)", "(foc)", "foc", "complimentary", "free of charge"]):
                    is_explicitly_included = True

                is_line_optional = getattr(line, "is_optional_cover", None)
                if is_line_optional is None and isinstance(line, dict):
                    is_line_optional = line.get("is_optional_cover")

                if has_pos_cost or (matched_bundle and getattr(matched_bundle, "force_box2", True)):
                    cost_status = "paid"
                elif is_explicitly_included:
                    cost_status = "included"
                elif is_line_optional is True or (matched and (matched.offering_kind in {"optional", "upgrade"} or matched.role in {"addon_option", "bundle_component"})):
                    cost_status = "paid"
                    if not price_dict and matched and matched.optional_price:
                        price_dict = deepcopy(matched.optional_price)
                elif is_line_optional is False:
                    cost_status = "included"
                else:
                    cost_status = "unknown"

                from app.domain.benefit_pricing import parse_money_decimal as _parse_dec_amt
                _applied_addon_str = f"{_parse_dec_amt(price_dict):.2f}" if (cost_status == "paid" and price_dict) else "0.00"
                target_sel_key = f"catalog:{matched.offering_key}"[:160]
                next_evidence_snap = {
                    "source_line_id": line.id,
                    "source": "extracted_addon",
                    "is_detected": True,
                    "extracted_label": line.raw_label,
                    "raw_text": ev_text or line.raw_label,
                    "coverage_limit": cov_limit,
                    "premium_cost": premium_cost,
                    "plan_tier": resolved_bundle_tier.label if resolved_bundle_tier else plan_tier_raw,
                    "plan_tier_uncertain": bundle_tier_uncertain,
                    **({"bundle_id": matched_bundle.id} if matched_bundle else {}),
                    **({"needs_review_reason": f"Plan level not detected on {matched_bundle.name} — defaulted to {resolved_bundle_tier.label}. Please verify."} if (matched_bundle and resolved_bundle_tier and bundle_tier_uncertain) else {}),
                    "applied_to_premium": _applied_addon_str,
                }
                existing_inactive = next(
                    (s for s in selections if s.selection_key == target_sel_key),
                    None,
                )
                if existing_inactive is not None:
                    if existing_inactive.state == "removed" or (
                        isinstance(existing_inactive.evidence_snapshot, dict)
                        and existing_inactive.evidence_snapshot.get("manually_edited")
                    ):
                        decision.disposition = "source_only"
                        continue
                    existing_inactive.state = "current"
                    existing_inactive.catalog_offering_id = matched.id
                    existing_inactive.concept_id = target_concept_id
                    existing_inactive.source_line_id = line.id
                    existing_inactive.cost_status = cost_status
                    existing_inactive.label_override = matched.label_override if (matched and matched.label_override) else None
                    existing_inactive.typed_value_override = (
                        typed_val if (typed_val and not _value_matches(matched.typed_value, typed_val)) else None
                    )
                    existing_inactive.bundle_tier_id = resolved_bundle_tier.id if resolved_bundle_tier else None
                    existing_inactive.price = price_dict
                    existing_inactive.evidence_snapshot = next_evidence_snap
                    existing_inactive.superseded_by_id = None
                    applied += 1
                    decision.disposition = "mapped"
                    decision.selection_id = existing_inactive.id
                    continue
                new_selection = DraftBenefitSelection(
                    id=selection_id,
                    draft_id=draft.id,
                    selection_key=target_sel_key,
                    catalog_offering_id=matched.id,
                    concept_id=target_concept_id,
                    source_line_id=line.id,
                    item_kind="catalog",
                    state="current",
                    cost_status=cost_status,
                    label_override=matched.label_override if (matched and matched.label_override) else None,
                    typed_value_override=typed_val if (typed_val and not _value_matches(matched.typed_value, typed_val)) else None,
                    bundle_tier_id=resolved_bundle_tier.id if resolved_bundle_tier else None,
                    evidence_snapshot=next_evidence_snap,
                    sort_order=int(matched.sort_order or 0),
                    selected_by=draft.owner_id,
                    price=price_dict,
                )
                db.add(new_selection)
                selections.append(new_selection)
                applied += 1
                decision.disposition = "mapped"
                decision.selection_id = selection_id
                continue
            else:
                # Custom add-on fallback: ONLY auto-apply if it has a price or is explicitly selected
                has_cost = bool(premium_cost and re.search(r"\d", str(premium_cost)))
                is_explicitly_selected = (line.inclusion_state == "selected")

                if not has_cost and not is_explicitly_selected:
                    decision.disposition = "source_only"
                    continue

                selection_id = new_id()
                price_dict = None
                has_pos_cost = False
                if has_cost:
                    clean_p = str(premium_cost).upper().replace("RM", "").replace(",", "").strip()
                    try:
                        val_num = float(clean_p)
                        if val_num > 0:
                            has_pos_cost = True
                            price_dict = {"amount": val_num, "currency": "MYR"}
                    except ValueError:
                        pass

                is_line_optional = getattr(line, "is_optional_cover", None)
                if is_line_optional is None and isinstance(line, dict):
                    is_line_optional = line.get("is_optional_cover")

                if target_concept_id and str(target_concept_id) in all_concepts:
                    custom_label = all_concepts[str(target_concept_id)].label
                else:
                    custom_label = (line.raw_label or "").strip() or "Custom Benefit"

                from app.domain.benefit_pricing import parse_money_decimal as _parse_dec_amt
                _applied_custom_str = f"{_parse_dec_amt(price_dict):.2f}" if (has_pos_cost and price_dict) else "0.00"
                new_selection = _upsert_auto_selection(
                    db,
                    selections,
                    draft_id=draft.id,
                    selection_key=f"custom:{line.id}"[:160],
                    catalog_offering_id=None,
                    concept_id=target_concept_id,
                    source_line_id=line.id,
                    item_kind="custom",
                    cost_status="paid" if (has_pos_cost or (matched_bundle and getattr(matched_bundle, "force_box2", True))) else "included",
                    label_override=custom_label,
                    typed_value_override=typed_val,
                    bundle_tier_id=resolved_bundle_tier.id if resolved_bundle_tier else None,
                    evidence_snapshot={
                        "source_line_id": line.id,
                        "source": "extracted_custom",
                        "is_detected": True,
                        "extracted_label": line.raw_label,
                        "raw_text": ev_text or line.raw_label,
                        "coverage_limit": cov_limit,
                        "premium_cost": premium_cost,
                        "plan_tier": resolved_bundle_tier.label if resolved_bundle_tier else plan_tier_raw,
                        "plan_tier_uncertain": bundle_tier_uncertain,
                        **({"bundle_id": matched_bundle.id} if matched_bundle else {}),
                        **({"needs_review_reason": f"Plan level not detected on {matched_bundle.name} — defaulted to {resolved_bundle_tier.label}. Please verify."} if (matched_bundle and resolved_bundle_tier and bundle_tier_uncertain) else {}),
                        "applied_to_premium": _applied_custom_str,
                    },
                    sort_order=50 + applied,
                    selected_by=draft.owner_id,
                    price=price_dict,
                )
                applied += 1
                decision.disposition = "mapped"
                decision.selection_id = new_selection.id
                continue

        if decision.disposition == "unresolved":
            decision.disposition = "source_only"

    # Apply confidently detected benefit packs (bundled add-on plans).
    detected_packs = (extraction.candidates or {}).get("detected_packs") or []
    if detected_packs:
        applied += _apply_detected_packs(db, draft, draft.catalog_revision_id, detected_packs, selections, offering_by_id)
    return {"applied": applied}


def _apply_detected_packs(
    db,
    draft: QuotationDraft,
    catalog_revision_id: str,
    detected_packs: list[dict],
    selections: list[DraftBenefitSelection],
    offering_by_id: dict,
) -> int:
    """Apply AI-detected purchased packs atomically (same semantics as the workspace op)."""
    packages = {
        item.id: item for item in _rows(db, BenefitPackage)
        if item.catalog_revision_id == catalog_revision_id and item.package_kind == "addon_bundle" and item.status == "active"
    }
    if not packages:
        return 0
    plans = [item for item in _rows(db, BenefitPackagePlan) if item.package_id in packages and item.status == "active"]
    items_by_plan: dict[str, list[BenefitPackagePlanItem]] = {}
    for item in _rows(db, BenefitPackagePlanItem):
        items_by_plan.setdefault(item.plan_id, []).append(item)
    applied = 0
    for pack in detected_packs:
        if not isinstance(pack, dict):
            continue
        package_name = _norm(pack.get("package_name"))
        plan_name = _norm(pack.get("plan_name"))
        if not package_name and not plan_name:
            continue
        matches = []
        for plan in plans:
            plan_norm = _norm(plan.name)
            if plan_name and (plan_norm == plan_name or plan_norm.endswith(f" {plan_name}")):
                matches.append(plan)
            elif not plan_name and (plan_norm == package_name or plan_norm.startswith(package_name)):
                matches.append(plan)
        if len(matches) != 1:
            continue
        plan = matches[0]
        package = packages[plan.package_id]

        # Drop members of other plans of the same bundle first (clean ladder switch).
        sibling_ids = {item.id for item in plans if item.package_id == package.id} - {plan.id}
        for sel in [s for s in selections if s.package_plan_id and s.package_plan_id in sibling_ids]:
            _drop_plan_selection(selections, sel)

        for item in sorted(items_by_plan.get(plan.id, []), key=lambda row: (row.sort_order or 0, str(row.id))):
            offering = offering_by_id.get(item.offering_id)
            if offering is None or offering.status not in {"active", "compatibility"}:
                continue
            current = next(
                (s for s in selections if s.concept_id == offering.concept_id and s.state == "current"),
                None,
            )
            if current is not None:
                if current.typed_value_override is not None:
                    current.package_plan_id = plan.id
                    continue
                replacement = _upsert_auto_selection(
                    db,
                    selections,
                    draft_id=draft.id,
                    selection_key=f"plan:{plan.plan_key}:{offering.offering_key}"[:160],
                    catalog_offering_id=offering.id,
                    concept_id=offering.concept_id,
                    source_line_id=None,
                    item_kind="catalog",
                    cost_status="paid",
                    label_override=offering.label_override,
                    typed_value_override=item.typed_value_override,
                    bundle_tier_id=None,
                    evidence_snapshot={
                        "package_id": package.id,
                        "plan_id": plan.id,
                        "plan_key": plan.plan_key,
                        "source": "package_plan",
                        "is_detected": True,
                    },
                    sort_order=item.sort_order if item.sort_order is not None else 0,
                    selected_by=draft.owner_id,
                    price=None,
                    package_plan_id=plan.id,
                )
                if current.id != replacement.id:
                    current.state = "superseded"
                    current.superseded_by_id = replacement.id
            else:
                _upsert_auto_selection(
                    db,
                    selections,
                    draft_id=draft.id,
                    selection_key=f"plan:{plan.plan_key}:{offering.offering_key}"[:160],
                    catalog_offering_id=offering.id,
                    concept_id=offering.concept_id,
                    source_line_id=None,
                    item_kind="catalog",
                    cost_status="paid",
                    label_override=offering.label_override,
                    typed_value_override=item.typed_value_override,
                    bundle_tier_id=None,
                    evidence_snapshot={
                        "package_id": package.id,
                        "plan_id": plan.id,
                        "plan_key": plan.plan_key,
                        "source": "package_plan",
                        "is_detected": True,
                    },
                    sort_order=item.sort_order if item.sort_order is not None else 0,
                    selected_by=draft.owner_id,
                    price=None,
                    package_plan_id=plan.id,
                )
            applied += 1
    return applied


def _drop_plan_selection(selections: list[DraftBenefitSelection], selection: DraftBenefitSelection) -> None:
    """Remove one plan member and restore its superseded default, if any."""
    source = str((selection.evidence_snapshot or {}).get("source") or "")
    if source != "package_plan":
        selection.package_plan_id = None
        return
    predecessors = [
        item for item in selections
        if item.superseded_by_id == selection.id and item.state == "superseded"
    ]
    selection.state = "removed"
    selection.superseded_by_id = None
    selection.package_plan_id = None
    if predecessors:
        predecessors[0].state = "current"
        predecessors[0].superseded_by_id = None
        predecessors[0].package_plan_id = None
