"""Extraction orchestrator that saves full hidden detail and simple draft data."""

from __future__ import annotations

from pathlib import Path
import re

from app.core.errors import AIExtractionUnavailableException
from app.extraction.brand_logo_scanner import (
    _match_canonical_brand,
    extract_liberty_group_spatial_brand,
    extract_page1_primary_brand_signals,
    is_liberty_group_document,
    render_page1_logo_crop,
    verify_brand_logo_with_vision,
)
from app.extraction.candidate_finder import is_blocked_vehicle_field_value, is_placeholder_customer_name
from app.extraction.benefit_lines import is_spurious_benefit_line
from app.extraction.company_resolution import company_alias_matches
from app.extraction.draft_mapper import build_draft
from app.extraction.layout import detect_layout
from app.extraction.native_pdf import extract_native
from app.extraction.page_filter import slice_pdf_bytes_excluding_pages, split_operative_pages
from app.extraction.referred_case import (
    REFERRED_CASE_PROTECTED_FIELDS,
    is_referred_case_filename,
    sanitize_referred_case_gemini_result,
)
from app.extraction.types import CandidateValue
from app.services.vehicle_tracking_service import normalize_chassis_strict, normalize_engine_strict


def _augment_liberty_company_candidates(
    *,
    pdf_bytes: bytes,
    page1_text: str,
    combined_text: str,
    source_filename: str,
    db_companies: list[dict] | None,
    candidates: dict[str, list[CandidateValue]],
    gemini_res: dict | None,
    logo_crop_png: bytes | None,
    logo_color_meta: dict,
) -> None:
    """Run deterministic Page 1 spatial footer website + visual logo verification whenever Liberty-group brands compete."""
    if not is_liberty_group_document(combined_text, page1_text, source_filename):
        return

    # 1. Deterministic bottom-right footer Website domain check (ground truth across Liberty / Kurnia / AmAssurance)
    spatial_verdict = extract_liberty_group_spatial_brand(pdf_bytes, page1_text, db_companies=db_companies)
    if spatial_verdict and float(spatial_verdict.get("confidence") or 0.0) >= 0.99:
        canonical = str(spatial_verdict.get("canonical_company") or spatial_verdict.get("insurance_company") or "").strip()
        if canonical:
            candidates.setdefault("insurance_company", []).insert(
                0,
                CandidateValue(
                    field="insurance_company",
                    value=canonical,
                    source_method="logo_vision_verified",
                    score=0.998,
                    page=1,
                    evidence=str(spatial_verdict.get("reasoning") or f"Footer website: {spatial_verdict.get('domain')}"),
                ),
            )
            if gemini_res is not None:
                gemini_res["insurance_company"] = canonical
            return

    p1_sig = extract_page1_primary_brand_signals(page1_text)
    if p1_sig.get("winning_brand"):
        canon_p1 = _match_canonical_brand(str(p1_sig["winning_brand"]), db_companies)
        candidates.setdefault("insurance_company", []).append(
            CandidateValue(
                field="insurance_company",
                value=canon_p1,
                source_method="page1_brand_signal",
                score=0.97,
                page=1,
                evidence=f"Page 1 primary brand signal: {', '.join(p1_sig.get('evidence') or [])}",
            )
        )

    existing_vals = {
        c.value.strip().lower()
        for c in candidates.get("insurance_company", [])
        if getattr(c, "value", None)
    }
    gemini_comp = str((gemini_res or {}).get("insurance_company") or "").strip()
    needs_logo_verify = (
        not gemini_comp
        or "general insurance" in gemini_comp.lower()
        or len(existing_vals) > 1
        or (p1_sig.get("winning_brand") and gemini_comp.lower() != str(p1_sig["winning_brand"]).lower())
    )
    if not needs_logo_verify or not pdf_bytes:
        return

    verdict = verify_brand_logo_with_vision(
        pdf_bytes,
        page1_text=page1_text,
        source_filename=source_filename,
        db_companies=db_companies,
        logo_crop_png=logo_crop_png,
        color_meta=logo_color_meta,
    )
    canonical = str((verdict or {}).get("canonical_company") or (verdict or {}).get("insurance_company") or "").strip()
    conf = float((verdict or {}).get("confidence") or 0.0)
    if verdict is not None and canonical and conf >= 0.85:
        candidates.setdefault("insurance_company", []).insert(
            0,
            CandidateValue(
                field="insurance_company",
                value=canonical,
                source_method="logo_vision_verified",
                score=min(0.995, max(0.92, conf)),
                page=1,
                evidence=f"Logo vision ({verdict.get('logo_color_observed', '')}): {verdict.get('reasoning', '')}",
            ),
        )
        if gemini_res is not None:
            gemini_res["insurance_company"] = canonical


def _collect_filename_and_brand_candidates(
    source_filename: str,
    db_companies: list[dict] | None,
    *,
    is_ref_case: bool,
) -> dict[str, list[CandidateValue]]:
    """Collect strictly filename-based brand/referred-case hints (zero document-text regex guessing)."""
    results: dict[str, list[CandidateValue]] = {}
    if source_filename and db_companies:
        fn_matches = company_alias_matches(source_filename, db_companies)
        if fn_matches:
            best_len = max(int(m["length"]) for m in fn_matches)
            seen_names: set[str] = set()
            for m in fn_matches:
                if int(m["length"]) != best_len:
                    continue
                comp_name = str(m["company"]["name"])
                if comp_name.lower() in seen_names:
                    continue
                seen_names.add(comp_name.lower())
                results.setdefault("insurance_company", []).append(
                    CandidateValue(
                        field="insurance_company",
                        value=comp_name,
                        source_method="database_company_filename",
                        score=0.985,
                        page=1,
                        evidence=f"Filename match: {m['alias']}",
                    )
                )
    if is_ref_case and source_filename:
        from app.domain.motor.quotation_validity import extract_issue_date_from_filename

        fn_issue = extract_issue_date_from_filename(source_filename)
        if fn_issue is not None:
            results["issue_date"] = [
                CandidateValue(
                    field="issue_date",
                    value=fn_issue.isoformat(),
                    source_method="filename_issue_date",
                    score=0.95,
                    page=1,
                    evidence=source_filename,
                )
            ]
        clean_fn = re.sub(r"[^A-Z0-9\s]", " ", source_filename.upper())
        special_plate_re = r"\b(?:MALAYSIA\s*2020|PUTRAJAYA|PATRIOT|PERFECT|RIMAU|VIP|G1M|SAM|K1M|M1M|IM4U|SUKOM|XII|XI|XX|PROTON|PERODUA|LOTUS|NAZA|KRISS|G2|G3|G4|T1M|U1|U2|F1|EV)\s*\d{1,4}\b"
        plate_cands: list[CandidateValue] = []
        for sp_cand in re.findall(special_plate_re, clean_fn):
            compact_sp = re.sub(r"\s+", "", sp_cand)
            plate_cands.append(
                CandidateValue(
                    field="vehicle_no",
                    value=compact_sp,
                    source_method="filename_vehicle_no",
                    score=0.95,
                    page=1,
                    evidence=source_filename,
                )
            )
        for fn_cand in re.findall(r"\b[A-Z]{1,3}\d{1,4}[A-Z]?\b", clean_fn):
            if not re.fullmatch(r"20\d{2}|19\d{2}|PDF|REF|STMB|AMGEN|QBE|PDS", fn_cand):
                plate_cands.append(
                    CandidateValue(
                        field="vehicle_no",
                        value=fn_cand,
                        source_method="filename_vehicle_no",
                        score=0.95,
                        page=1,
                        evidence=source_filename,
                    )
                )
        if plate_cands:
            results["vehicle_no"] = plate_cands
    return results


class ExtractionOrchestrator:
    def extract_file(
        self,
        file_path: Path,
        enhanced_reading: bool = False,
        source_filename: str | None = None,
        db_aliases: dict | None = None,
        db_brands: list[str] | None = None,
        db_models: list[str] | None = None,
        db_companies: list[dict] | None = None,
        db_benefit_concepts: list[dict] | None = None,
        prompt_override: str | None = None,
        db_packs: list[dict] | None = None,
        db_corrections: list[dict] | None = None,
        fail_closed: bool = True,
        **kwargs,
    ) -> dict:
        native = extract_native(file_path)
        ocr_text = ""
        method_summary = list(native.method_summary)
        warnings = list(native.warnings)
        # Pure Gemini Image Vision: never run local OCR on scanned/sparse/image PDFs;
        # send rendered high-DPI page images directly to Gemini Vision without OCR noise.
        layout_regions, layout_warnings = detect_layout(native.words)
        warnings.extend(layout_warnings)

        combined_text = native.raw_text or ""
        ocr_page_text: list[dict[str, Any]] = []
        combined_page_text = list(native.page_text or [])
        operative_page_text, pds_page_nums = split_operative_pages(combined_page_text)
        operative_words = [w for w in native.words if int(w.get("page", 1)) not in pds_page_nums]
        operative_text = (
            "\n".join(str(p.get("text") or "") for p in operative_page_text if str(p.get("text") or "").strip()).strip()
            or combined_text
        )
        is_ref_override = kwargs.get("is_ref_case_override")
        is_ref_case = (
            is_ref_override
            if isinstance(is_ref_override, bool)
            else is_referred_case_filename(source_filename or file_path.name)
        )
        candidates = _collect_filename_and_brand_candidates(
            source_filename or file_path.name,
            db_companies,
            is_ref_case=is_ref_case,
        )
        benefit_lines: list[dict] = []
        # Check Gemini Multimodal Vision Extraction + Closed-Loop Accounting Proof Gate
        gemini_res = None
        gemini_telemetry: list[dict] = []
        accounting_verdict = None
        try:
            from app.extraction.canonical_draft_builder import run_orchestrator_vision_step

            gemini_res, accounting_verdict = run_orchestrator_vision_step(
                file_path=file_path,
                source_filename=source_filename,
                operative_text=operative_text,
                operative_page_text=operative_page_text,
                pds_page_nums=pds_page_nums,
                candidates=candidates,
                db_aliases=db_aliases,
                db_brands=db_brands,
                db_models=db_models,
                db_companies=db_companies,
                db_benefit_concepts=db_benefit_concepts,
                db_packs=db_packs,
                db_corrections=db_corrections,
                prompt_override=prompt_override,
                fail_closed=True,
                warnings=warnings,
                gemini_telemetry=gemini_telemetry,
                augment_liberty_fn=_augment_liberty_company_candidates,
                enable_dual_model_consensus=bool(kwargs.get("enable_dual_model_consensus", True)),
                job_id=kwargs.get("job_id"),
                upload_run_id=kwargs.get("upload_run_id"),
                priority=int(kwargs.get("priority", 100) or 100),
                is_ref_case=is_ref_case,
            )
            if gemini_res:
                from app.services.vehicle_tracking_service import is_valid_malaysian_plate

                if is_ref_case:
                    gemini_res = sanitize_referred_case_gemini_result(gemini_res)

                # Deterministic Dual-BRN Forward-Only Post-Check (always promote 12-digit New BRN over Old BRN)
                from app.services.identity_normalization_service import (
                    _INSURER_OWN_BRNS as _ORCH_INSURER_BRNS,
                    extract_dual_government_ids as _orch_extract_dual_ids,
                )

                _g_cust = str(gemini_res.get("customer_name") or "").strip()
                _g_raw_id = str(gemini_res.get("ic_or_brn") or "").strip()
                _g_new_brn = str(gemini_res.get("new_brn") or "").strip()
                _g_old_brn = str(gemini_res.get("old_brn") or "").strip()
                _parsed_g = _orch_extract_dual_ids(
                    _g_raw_id,
                    new_brn=_g_new_brn or None,
                    old_brn=_g_old_brn or None,
                    customer_name=_g_cust or None,
                )
                if _parsed_g["new_brn"] and _parsed_g["new_brn"] not in _ORCH_INSURER_BRNS:
                    gemini_res["new_brn"] = _parsed_g["new_brn"]
                    gemini_res["ic_or_brn"] = _parsed_g["new_brn"]
                    if _parsed_g["old_brn"]:
                        gemini_res["old_brn"] = _parsed_g["old_brn"]
                elif _parsed_g["old_brn"] and not _parsed_g["new_brn"]:
                    _old_compact = _parsed_g["old_brn"]
                    _old_hyp = _g_old_brn or _g_raw_id
                    _op_lines = [ln.strip() for ln in (operative_text or "").splitlines() if ln.strip()]
                    _cust_toks = [
                        tok for tok in re.findall(r"[A-Z0-9]{4,}", _g_cust.upper())
                        if tok not in {"SDN", "BHD", "BERHAD", "ENTERPRISE", "TRADING", "HOLDINGS"}
                    ]
                    _found_12: str | None = None
                    for idx_ln, ln_txt in enumerate(_op_lines):
                        ln_up = ln_txt.upper()
                        ln_compact = re.sub(r"[^A-Z0-9]", "", ln_up)
                        near_old = _old_compact in ln_compact
                        near_cust = bool(_cust_toks and any(t in ln_up for t in _cust_toks[:2]))
                        if not (near_old or near_cust):
                            continue
                        window_lines = _op_lines[max(0, idx_ln - 1) : min(len(_op_lines), idx_ln + 3)]
                        for w_ln in window_lines:
                            if re.search(r"\b(?:tel|fax|hp|phone|hotline|call\s+centre|pol(?:icy)?\s*no|cert(?:ificate)?\s*no|invoice|receipt)\b", w_ln, re.IGNORECASE):
                                continue
                            for m12 in re.finditer(r"\b((?:19|20)\d{10})\b", w_ln):
                                cand12 = m12.group(1)
                                if cand12 not in _ORCH_INSURER_BRNS:
                                    _found_12 = cand12
                                    break
                            if _found_12:
                                break
                        if _found_12:
                            break
                    if _found_12:
                        gemini_res["new_brn"] = _found_12
                        gemini_res["ic_or_brn"] = _found_12
                        gemini_res["old_brn"] = _g_old_brn or _old_hyp or _old_compact

                winning_call = next((t for t in reversed(gemini_telemetry) if t.get("is_success")), None)
                used_model = winning_call.get("model") if winning_call else "gemini"
                method_summary.append(f"Gemini AI Extraction ({used_model})")

                vision_authoritative_fields = {
                    "vehicle_no",
                    "car_brand",
                    "car_model",
                    "customer_name",
                    "chassis_no",
                    "engine_no",
                    "cover_start_date",
                    "cover_end_date",
                    "ic_or_brn",
                    "new_brn",
                    "old_brn",
                    "nric_or_passport",
                    "issue_date",
                }
                brand_lookup = {
                    re.sub(r"\s+", " ", str(b)).strip().lower()
                    for b in (db_brands or [])
                    if str(b).strip()
                }
                for auth_key in vision_authoritative_fields:
                    if auth_key not in gemini_res:
                        continue
                    auth_val = gemini_res.get(auth_key)
                    if auth_val is None or str(auth_val).strip() == "":
                        existing_cands = candidates.get(auth_key, [])
                        if auth_key == "vehicle_no":
                            candidates[auth_key] = [
                                c for c in existing_cands
                                if is_valid_malaysian_plate(c.value) and not is_blocked_vehicle_field_value(c.value)
                            ]
                        elif auth_key == "car_brand":
                            candidates[auth_key] = [
                                c for c in existing_cands
                                if brand_lookup
                                and re.sub(r"\s+", " ", str(c.value)).strip().lower() in brand_lookup
                                and not is_blocked_vehicle_field_value(c.value)
                            ]
                        elif auth_key == "car_model":
                            candidates[auth_key] = [
                                c for c in existing_cands
                                if getattr(c, "source_method", "") == "profile_vehicle"
                                and not is_blocked_vehicle_field_value(c.value)
                            ]
                        elif auth_key == "chassis_no":
                            candidates[auth_key] = [
                                c for c in existing_cands
                                if len(normalize_chassis_strict(str(c.value or ""))) >= 8
                                and not is_blocked_vehicle_field_value(c.value)
                            ]
                        elif auth_key == "engine_no":
                            candidates[auth_key] = [
                                c for c in existing_cands
                                if len(normalize_engine_strict(str(c.value or ""))) >= 5
                                and not is_blocked_vehicle_field_value(c.value)
                            ]
                        else:
                            candidates[auth_key] = []

                from app.services.identity_normalization_service import _INSURER_OWN_BRNS, _PLACEHOLDER_IDS

                for key, val in gemini_res.items():
                    if key in {"detected_benefits", "detected_package_name", "document_type", "policy_number", "valid_until", "document_and_pricing_audit", "_accounting_verdict"} or val is None or str(val).strip() == "":
                        continue
                    clean_val = str(val).strip()
                    if key == "issue_date":
                        from app.domain.motor.quotation_validity import parse_source_date

                        parsed_issue = parse_source_date(clean_val)
                        if parsed_issue is None or parsed_issue.year < 2000:
                            continue
                        clean_val = parsed_issue.isoformat()
                    if key in {"ic_or_brn", "new_brn", "old_brn", "nric_or_passport"}:
                        compact_id_tok = re.sub(r"[^A-Za-z0-9]", "", clean_val.upper())
                        if not compact_id_tok or compact_id_tok in _INSURER_OWN_BRNS or compact_id_tok in _PLACEHOLDER_IDS:
                            continue
                    if key in {"customer_name", "insured_name", "client_name"}:
                        if is_placeholder_customer_name(clean_val):
                            continue
                    if key in {"vehicle_no", "car_brand", "car_model", "chassis_no", "engine_no", "ic_or_brn", "new_brn", "old_brn", "nric_or_passport", "vehicle_year"} and is_blocked_vehicle_field_value(clean_val):
                        continue
                    if key == "engine_no":
                        strict_eng = normalize_engine_strict(clean_val)
                        if not strict_eng:
                            continue
                        clean_val = strict_eng
                    if key == "chassis_no":
                        strict_cha = normalize_chassis_strict(clean_val)
                        if not strict_cha:
                            continue
                        clean_val = strict_cha
                    if key == "engine_cc":
                        from app.domain.motor.vehicle_capacity import VehicleCapacityParser

                        parsed_cap = VehicleCapacityParser.parse(
                            clean_val,
                            vehicle_type=str(gemini_res.get("vehicle_type") or "") or None,
                            explicit_unit=str(gemini_res.get("capacity_unit") or "") or None,
                            allow_bare_number=True,
                        )
                        if parsed_cap is None:
                            continue
                        clean_val = parsed_cap.format_canonical()
                    if key == "vehicle_no" and not is_valid_malaysian_plate(clean_val):
                        cand_ch = normalize_chassis_strict(clean_val)
                        if len(cand_ch) >= 8 and not is_blocked_vehicle_field_value(cand_ch):
                            candidates.setdefault("chassis_no", []).append(
                                CandidateValue(
                                    field="chassis_no",
                                    value=cand_ch,
                                    source_method="gemini_plate_chassis_fallback",
                                    score=0.92,
                                    page=1,
                                    evidence=clean_val,
                                )
                            )
                        continue
                    keys_to_populate = [key]
                    if key in {"coverage_amount", "sum_insured"}:
                        keys_to_populate = ["coverage_amount", "sum_insured", "market_value", "agreed_value"]
                    for target_key in keys_to_populate:
                        existing = candidates.get(target_key, [])
                        norm_clean = re.sub(r"[\s,.-]", "", clean_val).lower()
                        has_agreement = any(
                            re.sub(r"[\s,.-]", "", c.value).lower() == norm_clean
                            for c in existing
                        )
                        calibrated_score = 0.98 if has_agreement else (0.88 if existing else 0.92)
                        gemini_candidate = CandidateValue(
                            field=target_key,
                            value=clean_val,
                            source_method="gemini_vision",
                            score=calibrated_score,
                            page=1,
                            evidence=f"Gemini multimodal extraction: {clean_val}",
                        )
                        if target_key in candidates:
                            candidates[target_key].insert(0, gemini_candidate)
                        else:
                            candidates[target_key] = [gemini_candidate]

                # If package detected, record as candidate
                pkg_name = str(gemini_res.get("detected_package_name") or "").strip()
                if pkg_name:
                    pkg_candidate = CandidateValue(
                        field="product_tier",
                        value=pkg_name,
                        source_method="gemini_vision",
                        score=0.99,
                        page=1,
                        evidence=f"Gemini detected package: {pkg_name}",
                    )
                    candidates["product_tier"] = [pkg_candidate]
                    candidates["tier_name"] = [pkg_candidate]

                # Map Gemini detected benefits
                from app.services.bundle_plan_matcher import extract_plan_tier_token, is_base_auto365_policy_label

                gemini_benefits = gemini_res.get("detected_benefits") or []
                for b_item in gemini_benefits:
                    if isinstance(b_item, dict):
                        b_label = str(b_item.get("label") or "").strip()
                        b_val = str(b_item.get("value") or "").strip()
                        b_key = str(b_item.get("concept_key") or "").strip()
                        b_plan = str(b_item.get("plan_tier") or "").strip()
                        cov_limit = str(b_item.get("coverage_limit") or "").strip()
                        cost = str(b_item.get("premium_cost") or "").strip()
                        is_optional = bool(b_item.get("is_optional_cover", False))
                        b_raw = str(b_item.get("raw_text") or f"{b_label}: {b_val}").strip()
                    elif isinstance(b_item, str):
                        b_label = b_item.strip()
                        b_val = ""
                        b_key = ""
                        b_plan = ""
                        cov_limit = ""
                        cost = ""
                        is_optional = False
                        b_raw = b_label
                    else:
                        continue
                    inferred_plan = b_plan or extract_plan_tier_token(f"{b_label} {b_val} {b_raw}") or ""

                    if b_label:
                        if is_base_auto365_policy_label(b_label) or is_spurious_benefit_line(b_label) or is_spurious_benefit_line(b_raw):
                            continue
                        # Find matching concept robustly across id/concept_id, key/concept_key, name/label
                        matched_concept = None
                        b_norm = b_label.lower().replace(" ", "-").replace("_", "-")
                        b_neg_blob = f"{b_label} {b_raw}".lower()
                        is_llop_negligent = (
                            "negligent act" in b_neg_blob
                            or "llna" in b_norm
                            or "llop" in b_norm
                        )
                        if is_llop_negligent:
                            for c in (db_benefit_concepts or []):
                                c_k = (c.get("concept_key") or c.get("key") or "").lower().replace("_", "-")
                                if c_k == "legal-liability-of-passengers":
                                    matched_concept = c
                                    break
                        if matched_concept is None:
                            for c in (db_benefit_concepts or []):
                                c_k = (c.get("concept_key") or c.get("key") or "").lower().replace("_", "-")
                                if "negligent" in b_neg_blob and c_k == "legal-liability-to-passengers":
                                    continue
                                c_lbl = (c.get("label") or c.get("name") or "").lower()
                                if b_key and c_k and (c_k == b_key.lower().replace("_", "-")):
                                    matched_concept = c
                                    break
                                if c_lbl and (c_lbl == b_label.lower() or c_lbl in b_label.lower() or b_label.lower() in c_lbl):
                                    matched_concept = c
                                    break
                                if b_norm and c_k and (c_k in b_norm or b_norm in c_k):
                                    matched_concept = c
                                    break

                        concept_id = (matched_concept.get("concept_id") or matched_concept.get("id")) if matched_concept else None
                        c_key = (matched_concept.get("concept_key") or matched_concept.get("key")) if matched_concept else (b_key or b_norm)

                        from app.domain.benefits import is_auto_coverage_allowed_for_benefit

                        # Strict Zero-Fake-Coverage Gate: only Windscreen, Towing, and Betterment allow automatic coverage limits
                        candidate_cov = ""
                        if cov_limit and is_auto_coverage_allowed_for_benefit(c_key, b_label, cov_limit, cost):
                            candidate_cov = cov_limit
                        elif b_val and is_auto_coverage_allowed_for_benefit(c_key, b_label, b_val, cost):
                            candidate_cov = b_val
                        final_cov_limit = candidate_cov

                        typed_val = None
                        if final_cov_limit:
                            clean_limit = final_cov_limit.upper().replace("RM", "").replace(",", "").strip()
                            is_pure_money = bool(re.match(r"^\s*(?:RM\s*)?[\d]+(?:,\d{3})*(?:\.\d{1,2})?\s*$", final_cov_limit, re.IGNORECASE))
                            if is_pure_money:
                                typed_val = {
                                    "type": "money",
                                    "value": clean_limit,
                                    "currency": "MYR",
                                    "semantic_role": "limit",
                                    "display_text": final_cov_limit if final_cov_limit.startswith("RM") else f"RM {final_cov_limit}",
                                }
                            else:
                                typed_val = {
                                    "type": "text",
                                    "value": final_cov_limit,
                                    "semantic_role": "limit",
                                    "display_text": final_cov_limit,
                                }
                        elif cost:
                            clean_cost_val = cost.upper().replace("RM", "").replace(",", "").strip()
                            is_pure_money = bool(re.match(r"^\s*(?:RM\s*)?[\d]+(?:,\d{3})*(?:\.\d{1,2})?\s*$", cost, re.IGNORECASE))
                            if is_pure_money:
                                typed_val = {
                                    "type": "money",
                                    "value": clean_cost_val,
                                    "currency": "MYR",
                                    "semantic_role": "premium",
                                    "display_text": f"RM {clean_cost_val}",
                                }
                            else:
                                typed_val = {
                                    "type": "text",
                                    "value": cost,
                                    "semantic_role": "premium",
                                    "display_text": cost,
                                }

                        elif inferred_plan:
                            typed_val = {
                                "type": "custom",
                                "value": inferred_plan,
                                "plan_key": inferred_plan.lower().replace(" ", "_"),
                                "display_text": inferred_plan,
                            }

                        benefit_lines.append({
                            "line_id": f"gemini_{len(benefit_lines) + 1}",
                            "raw_label": b_label,
                            "raw_text": b_raw or b_label,
                            "normalized_label": b_label.lower(),
                            "normalized_text": b_label.lower(),
                            "page_number": 1,
                            "page": 1,
                            "section": "Optional Covers" if is_optional else "Selected Benefits",
                            "source_scope": "selected",
                            "line_kind": "benefit_candidate",
                            "heading_category": "selected",
                            "inclusion_state": "selected",
                            "confidence": 1.0,
                            "source_disposition": "auto_apply",
                            "is_detected": True,
                            "coverage_limit": final_cov_limit,
                            "premium_cost": cost,
                            "plan_tier": inferred_plan,
                            "is_optional_cover": is_optional,
                            "extracted_value": typed_val,
                            "candidate_mappings": [
                                {
                                    "concept_id": concept_id,
                                    "concept_key": c_key,
                                    "name": b_label,
                                    "matched_alias": b_label,
                                    "score": 100,
                                    "match_type": "gemini_multimodal",
                                    "evidence": final_cov_limit or b_val,
                                    "shaped_description": f"{b_label} ({final_cov_limit})" if final_cov_limit else b_label,
                                    "coverage_limit": final_cov_limit,
                                    "premium_cost": cost,
                                    "plan_tier": inferred_plan,
                                    "is_detected": True,
                                }
                            ] if concept_id or c_key else [],
                        })

                        # Directly bind windscreen and special perils candidates for draft fields
                        if (c_key == "windscreen" or "windscreen" in b_norm or "cermin" in b_norm) and final_cov_limit:
                            clean_limit_val = re.sub(r"[^0-9.]", "", final_cov_limit)
                            if clean_limit_val:
                                try:
                                    w_num = float(clean_limit_val)
                                    if 500.0 <= w_num <= 50000.0:
                                        candidates["windscreen_sum_insured"] = [
                                            CandidateValue(
                                                field="windscreen_sum_insured",
                                                value=f"{w_num:.2f}",
                                                source_method="gemini_vision",
                                                score=0.99,
                                                page=1,
                                                evidence=f"Gemini windscreen: {b_label} limit {w_num}",
                                            )
                                        ]
                                except Exception:
                                    pass
                            if cost:
                                clean_cost_val = re.sub(r"[^0-9.]", "", cost)
                                if clean_cost_val:
                                    try:
                                        wp_num = float(clean_cost_val)
                                        if wp_num > 0:
                                            candidates["windscreen_premium"] = [
                                                CandidateValue(
                                                    field="windscreen_premium",
                                                    value=f"{wp_num:.2f}",
                                                    source_method="gemini_vision",
                                                    score=0.99,
                                                    page=1,
                                                    evidence=f"Gemini windscreen premium: {wp_num}",
                                                )
                                            ]
                                    except Exception:
                                        pass
                        elif (c_key == "special-perils" or "special-peril" in b_norm or "peril-khas" in b_norm or "banjir" in b_norm) and cost:
                            clean_cost_val = re.sub(r"[^0-9.]", "", cost)
                            if clean_cost_val:
                                try:
                                    sp_num = float(clean_cost_val)
                                    if sp_num > 0:
                                        candidates["special_perils_premium"] = [
                                            CandidateValue(
                                                field="special_perils_premium",
                                                value=f"{sp_num:.2f}",
                                                source_method="gemini_vision",
                                                score=0.99,
                                                page=1,
                                                evidence=f"Gemini special perils premium: {sp_num}",
                                            )
                                        ]
                                except Exception:
                                    pass
            if not gemini_res:
                raise AIExtractionUnavailableException(
                    reason="Waiting for Gemini AI / empty AI extraction response.",
                    status_code=503,
                    detail="AI Extraction Unavailable / Waiting for Gemini: Empty AI response. Extraction stopped without regex fallback.",
                )
        except AIExtractionUnavailableException:
            raise
        except Exception as exc:
            import logging
            logging.getLogger(__name__).error("Gemini multimodal extraction failed (fail-closed): %s", exc)
            is_quota = any(term in str(exc).lower() for term in ["429", "quota", "rate limit", "resourceexhausted"])
            raise AIExtractionUnavailableException(
                reason=str(exc),
                status_code=429 if is_quota else 503,
                detail=f"AI Extraction Unavailable / Waiting for Gemini: {exc}. Extraction stopped without regex fallback.",
            ) from exc

        if "engine_no" in candidates:
            candidates["engine_no"] = [
                CandidateValue(
                    field=c.field,
                    value=strict_e,
                    source_method=c.source_method,
                    score=c.score,
                    page=c.page,
                    evidence=c.evidence,
                )
                for c in candidates["engine_no"]
                if (strict_e := normalize_engine_strict(c.value))
            ]
        if "chassis_no" in candidates:
            candidates["chassis_no"] = [
                CandidateValue(
                    field=c.field,
                    value=strict_c,
                    source_method=c.source_method,
                    score=c.score,
                    page=c.page,
                    evidence=c.evidence,
                )
                for c in candidates["chassis_no"]
                if (strict_c := normalize_chassis_strict(c.value))
            ]
        if is_ref_case:
            for pkey in REFERRED_CASE_PROTECTED_FIELDS:
                if pkey == "vehicle_no":
                    candidates[pkey] = [c for c in candidates.get(pkey, []) if c.source_method == "filename_vehicle_no"]
                else:
                    candidates.pop(pkey, None)

        fields, draft_warnings, draft_status = build_draft(
            candidates,
            benefit_lines=benefit_lines,
            raw_text=operative_text,
            source_filename=source_filename or file_path.name,
        )
        warnings.extend(draft_warnings)

        if accounting_verdict is not None and accounting_verdict.quarantine_reason:
            q_msg = f"Accounting Proof Gate: {accounting_verdict.quarantine_reason}"
            if q_msg not in warnings:
                warnings.append(q_msg)
            for pf in ("premium", "motor_premium", "total_payable", "total_amount"):
                if pf in fields and isinstance(fields[pf], dict):
                    fields[pf]["status"] = "check_needed"
                    fields[pf]["message"] = "Please verify pricing breakdown."
                    fields[pf].setdefault("warnings", []).append(q_msg)
            draft_status = "Check Needed"

        candidate_payload = {
            field: [candidate.to_dict() for candidate in field_candidates]
            for field, field_candidates in candidates.items()
        }
        if gemini_res:
            detected_packs = gemini_res.get("detected_packs") or []
            if detected_packs:
                candidate_payload["detected_packs"] = detected_packs
        reading_quality = "ready" if draft_status == "Ready" else "cannot_read" if draft_status == "Cannot Read" else "check_needed"

        return {
            "full_record": {
                "raw_text": native.raw_text,
                "ocr_text": ocr_text,
                "page_text": native.page_text,
                "ocr_page_text": ocr_page_text,
                "words": native.words,
                "blocks": native.blocks,
                "tables": native.tables,
                "images": native.images,
                "regions": layout_regions,
                "candidates": candidate_payload,
                "benefit_lines": benefit_lines,
                "method_summary": method_summary,
                "gemini_telemetry": gemini_telemetry,
                "gemini_document_type": gemini_res.get("document_type") if isinstance(gemini_res, dict) else None,
                "gemini_policy_number": gemini_res.get("policy_number") if isinstance(gemini_res, dict) else None,
                "warnings": warnings,
                "reading_quality": reading_quality,
            },
            "draft": {
                "fields": fields,
                "warnings": warnings,
                "status": draft_status,
            },
        }


def candidate_values_from_payload(payload: dict) -> dict[str, list[CandidateValue]]:
    result: dict[str, list[CandidateValue]] = {}
    for field, candidates in payload.items():
        if not isinstance(candidates, list):
            continue
        parsed: list[CandidateValue] = []
        for candidate in candidates:
            if not isinstance(candidate, dict) or "field" not in candidate:
                continue
            try:
                parsed.append(CandidateValue(**candidate))
            except (TypeError, ValueError):
                continue
        result[field] = parsed
    return result
