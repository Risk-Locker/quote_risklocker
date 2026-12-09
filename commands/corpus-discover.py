"""Read-only 10-Insurer Corpus Discovery, Combination Tagger & Gap Analyzer.

Runs strictly against an isolated local PostgreSQL clone (127.0.0.1 / localhost),
catalogs every real non-test quotation and cover note across all 10 insurers, selects
the 20-30 most distinct non-duplicate cases per insurer via greedy set-cover, writes
starter Ground-Truth skeletons inside gitignored `.qc-tmp/corpus-vault/`, and can
update Section 4 of `docs/testing/02-INSURER-CORPUS-COMBINATION-MATRIX.md` with
anonymized counts and missing combination gaps (zero customer PII).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_URL = "postgresql://postgres@127.0.0.1:55432/risklocker_qa"
DEFAULT_VAULT = ROOT / ".qc-tmp" / "corpus-vault"
MATRIX_DOC = ROOT / "docs" / "testing" / "02-INSURER-CORPUS-COMBINATION-MATRIX.md"
ENV_FILE = ROOT / ".env"

CANONICAL_INSURERS: tuple[tuple[str, str], ...] = (
    ("takaful-malaysia", "Takaful Malaysia (STMB)"),
    ("etiqa", "Etiqa"),
    ("amassurance", "AmAssurance"),
    ("kurnia", "Kurnia"),
    ("liberty", "Liberty"),
    ("lonpac", "Lonpac Insurance"),
    ("qbe", "QBE"),
    ("berjaya-sompo", "Berjaya Sompo"),
    ("tune-protect", "Tune Protect"),
    ("mmip", "MMIP"),
)

CORE_RARE_WEIGHTS: dict[str, int] = {
    "doc:covernote": 5,
    "doc:quotation_ref": 4,
    "doc:renewal_notice": 4,
    "doc:scanned_or_image": 5,
    "quality:scanned_or_lowtext": 5,
    "pages:long_15plus_wording_trap": 6,
    "pages:medium_5_14p": 2,
    "veh:ev": 6,
    "veh:motorcycle": 6,
    "veh:commercial_lorry": 6,
    "veh:company_car": 4,
    "veh:private_nonsaloon_suv": 3,
    "plate:unplated_na": 6,
    "quality:messy_or_missing": 5,
    "cov:tpo": 6,
    "cov:tpft": 6,
    "val:none_or_blank": 4,
    "val:agreed_value": 2,
    "val:market_value": 2,
    "excess:positive_excess": 4,
    "age:11_to_15": 4,
    "age:16_plus": 5,
    "age:under_5": 2,
    "llp:both": 4,
    "llp:llp_only": 4,
    "llp:llop_only": 4,
    "rider:ehailing": 5,
    "rider:windscreen": 3,
    "rider:special_perils": 2,
    "rider:srcc": 3,
    "rider:betterment": 3,
    "disc:pct": 4,
    "disc:flat": 4,
    "disc:combined": 5,
    "fees:rt_off_rf_off": 4,
    "fees:mixed": 3,
    "gate:has_conflict": 4,
}


def _normalize_dsn(raw_url: str) -> str:
    dsn = raw_url.strip()
    if dsn.startswith("postgresql+psycopg://"):
        dsn = "postgresql://" + dsn[len("postgresql+psycopg://"):]
    parsed = urlparse(dsn)
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError(
            f"Safety block: corpus-discover.py only runs against a local cloned DB (got host='{host}')."
        )
    return dsn


def _field_val(fields: dict[str, Any] | None, *keys: str) -> str:
    if not isinstance(fields, dict):
        return ""
    for k in keys:
        entry = fields.get(k)
        val = entry.get("value") if isinstance(entry, dict) else entry
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _num_val(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    s = re.sub(r"[^0-9.\-]", "", str(raw))
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _canonical_insurer_slug(
    slug: str | None,
    company_name: str | None,
    detected_company: str | None,
    field_company: str | None,
    filename: str | None,
) -> str:
    known = {s for s, _ in CANONICAL_INSURERS}
    raw_slug = (slug or "").strip().lower().replace("_", "-")
    if raw_slug in known:
        return raw_slug
    combined = " ".join(
        x for x in (raw_slug, company_name or "", detected_company or "", field_company or "", filename or "") if x
    ).lower()
    if any(k in combined for k in ("takaful malaysia", "syarikat takaful", "stmb")):
        return "takaful-malaysia"
    if "etiqa" in combined:
        return "etiqa"
    if any(k in combined for k in ("amassurance", "amgeneral", "amgen", "am general")):
        return "amassurance"
    if "kurnia" in combined:
        return "kurnia"
    if "liberty" in combined:
        return "liberty"
    if "lonpac" in combined:
        return "lonpac"
    if "qbe" in combined:
        return "qbe"
    if "sompo" in combined:
        return "berjaya-sompo"
    if "tune" in combined:
        return "tune-protect"
    if any(k in combined for k in ("mmip", "motor insurance pool")):
        return "mmip"
    return "unmatched_or_other"


def _resolve_typed_text(sel: dict[str, Any]) -> str:
    tv = sel.get("typed_value_override") or sel.get("offering_typed_val")
    if isinstance(tv, dict):
        if tv.get("display_text"):
            return str(tv["display_text"]).strip()
        if tv.get("value") is not None and str(tv.get("value")).strip():
            unit = str(tv.get("unit") or "").strip()
            cur = str(tv.get("currency") or "").strip()
            val = str(tv.get("value")).strip()
            if cur and not unit:
                return f"{cur} {val}".strip()
            return f"{val} {unit}".strip()
        if tv.get("description"):
            return str(tv["description"]).strip()
    elif tv is not None and str(tv).strip():
        return str(tv).strip()
    return str(sel.get("offering_display_val") or sel.get("label_override") or "").strip()


def _classify_tags(
    row: dict[str, Any],
    selections: list[dict[str, Any]],
    has_conflict: bool,
) -> tuple[set[str], set[str], dict[str, Any], list[str]]:
    fields: dict[str, Any] = row.get("fields") if isinstance(row.get("fields"), dict) else {}
    filename = str(row.get("original_filename") or "")
    fname_low = filename.lower()
    content_type = str(row.get("content_type") or "").lower()
    doc_type_col = str(row.get("session_doc_type") or "").lower()

    # 1. Document type & pages
    raw_len = len((row.get("raw_text") or "").strip())
    method_sum = str(row.get("method_summary") or "").lower()
    reading_qual = str(row.get("reading_quality") or "").lower()
    is_scan_or_lowtext = (
        content_type.startswith("image/")
        or raw_len < 150
        or "ocr" in method_sum
        or "scanned" in reading_qual
    )
    if doc_type_col == "covernote" or any(tok in fname_low for tok in ("covernote", "cover_note", "cover note", "_cn_")):
        doc_type = "covernote"
    elif "_ref" in fname_low or "ref." in fname_low:
        doc_type = "quotation_ref"
    elif "renewal" in fname_low:
        doc_type = "renewal_notice"
    elif is_scan_or_lowtext:
        doc_type = "scanned_or_image"
    else:
        doc_type = "quotation"

    page_text = row.get("page_text")
    page_count = len(page_text) if isinstance(page_text, list) else 0
    if page_count >= 15:
        page_bucket = "long_15plus_wording_trap"
    elif page_count >= 5:
        page_bucket = "medium_5_14p"
    else:
        page_bucket = "short_1_4p"

    # 2. Vehicle identity & class
    vtype_raw = _field_val(fields, "vehicle_type") or str(row.get("tv_vehicle_type") or "")
    car_brand = _field_val(fields, "car_brand") or str(row.get("tv_car_brand") or "")
    car_model = _field_val(fields, "car_model") or str(row.get("tv_car_model") or "")
    engine_cc = _field_val(fields, "engine_cc", "engine_capacity", "vehicle_cc") or str(row.get("tv_engine_cc") or "")
    cust_name = _field_val(fields, "customer_name", "insured_name") or str(row.get("ca_name") or "") or str(row.get("it_customer_name") or "")
    client_type = _field_val(fields, "client_type") or str(row.get("ca_entity_type") or "")

    joined_veh = f"{vtype_raw} {car_brand} {car_model} {engine_cc} {fname_low}".lower()
    is_ev = (
        vtype_raw.lower().startswith("ev")
        or bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:kw|kwh)\b", engine_cc.lower()))
        or bool(re.search(r"\b(?:tesla|zeekr|xpeng|leapmotor|e\.mas)\b", joined_veh))
        or bool(re.search(r"\bbyd\s+(?:atto|seal|dolphin|m6)\b", joined_veh))
    )
    is_moto = "motorcycle" in vtype_raw.lower() or any(k in joined_veh for k in ("motosikal", "motorcycle", "yamaha", "kawasaki", "honda wave", "vespa", "ducati"))
    is_comm = (
        vtype_raw.lower() in {"lorry", "commercial", "evcommercial"}
        or bool(re.search(r"\b(?:lorry|truck|hino|fuso|canter|rigid|trailer|tipper|prime mover|c permit|a permit|haulage|isuzu npr|isuzu nqr|isuzu nkr|isuzu nlr|isuzu elf|scania|shacman|sany|hohan|kg|bdm|ton)\b", joined_veh))
    )
    is_corp = (
        "company" in vtype_raw.lower()
        or "company" in client_type.lower()
        or "corporate" in client_type.lower()
        or bool(re.search(r"\b(?:sdn\s*bhd|berhad|bhd|enterprise|plt|trading|holdings|logistics|transport)\b", cust_name.lower()))
    )
    is_nonsaloon = "nonsaloon" in vtype_raw.lower() or "non-saloon" in vtype_raw.lower() or any(
        k in car_model.lower() for k in ("suv", "mpv", "alphard", "vellfire", "cr-v", "corolla cross", "x50", "x70", "x90", "atar", "hilux", "ranger", "fortuner")
    )

    if is_ev:
        vehicle_class = "ev"
    elif is_moto:
        vehicle_class = "motorcycle"
    elif is_comm:
        vehicle_class = "commercial_lorry"
    elif is_corp:
        vehicle_class = "company_car"
    elif is_nonsaloon:
        vehicle_class = "private_nonsaloon_suv"
    else:
        vehicle_class = "private_saloon"

    # Plate status & messy data
    plate = (_field_val(fields, "vehicle_no", "vehicle_plate", "car_plate") or str(row.get("tv_vehicle_no") or "")).strip()
    chassis = (_field_val(fields, "chassis_no") or str(row.get("tv_chassis_no") or "")).strip()
    plate_norm = re.sub(r"[^A-Z0-9]", "", plate.upper())
    chassis_norm = re.sub(r"[^A-Z0-9]", "", chassis.upper())
    is_unplated = (
        not plate
        or plate_norm in {"NA", "NONE", "TBA", "TBD", "NEW", "UNPLATED", "NOPLATE"}
        or (bool(chassis_norm) and plate_norm == chassis_norm)
    )
    plate_status = "unplated_na" if is_unplated else "plated"

    messy = (
        not engine_cc.strip()
        or not car_model.strip()
        or any(tok in car_model.lower() for tok in ("other commercial", "not stated", "non stated", "unknown"))
    )

    # 3. Coverage, valuation, excess, NCD, age
    cov_raw = (_field_val(fields, "coverage_type") or str(row.get("it_coverage_type") or "")).lower()
    if "fire" in cov_raw or "tpft" in cov_raw:
        cov_bucket = "tpft"
    elif ("third party" in cov_raw or cov_raw in {"tp", "tpo", "act"}) and "comprehensive" not in cov_raw:
        cov_bucket = "tpo"
    elif "comp" in cov_raw:
        cov_bucket = "comprehensive"
    else:
        cov_bucket = "other_or_blank"

    val_raw = _field_val(fields, "valuation_type", "valuation_basis", "sum_insured_type").lower()
    if "agreed" in val_raw:
        val_bucket = "agreed_value"
    elif "market" in val_raw:
        val_bucket = "market_value"
    else:
        val_bucket = "none_or_blank"

    exc_num = _num_val(_field_val(fields, "excess_amount", "policy_excess", "excess"))
    excess_bucket = "positive_excess" if (exc_num is not None and exc_num > 0) else "zero_or_waived"

    ncd_num = _num_val(_field_val(fields, "ncd_percent", "ncd_percentage") or row.get("it_ncd_percentage"))
    if ncd_num is None:
        ncd_bucket = "other_or_blank"
    elif abs(ncd_num - 0) < 0.1:
        ncd_bucket = "0"
    elif abs(ncd_num - 15) < 0.1 or abs(ncd_num - 20) < 0.1:
        ncd_bucket = "15_20"
    elif abs(ncd_num - 25) < 0.1:
        ncd_bucket = "25"
    elif abs(ncd_num - 30) < 0.1:
        ncd_bucket = "30"
    elif abs(ncd_num - 38.33) < 0.2:
        ncd_bucket = "38_33"
    elif abs(ncd_num - 45) < 0.1:
        ncd_bucket = "45"
    elif abs(ncd_num - 55) < 0.1:
        ncd_bucket = "55"
    else:
        ncd_bucket = "other_or_blank"

    yr_num = _num_val(_field_val(fields, "manufacture_year", "vehicle_year") or row.get("tv_manufacture_year"))
    if yr_num and 1980 <= yr_num <= 2030:
        age = max(0, 2026 - int(yr_num))
        if age < 5:
            age_bucket = "under_5"
        elif age <= 10:
            age_bucket = "5_to_10"
        elif age <= 15:
            age_bucket = "11_to_15"
        else:
            age_bucket = "16_plus"
    else:
        age = None
        age_bucket = "unknown"

    # 4. Benefits, towing, LLP/LLOP, bundles
    towing_vals: list[str] = []
    resolved_towing_norms: list[str] = []
    benefit_concepts: list[str] = []
    bundle_tiers: list[str] = []
    has_llp = False
    has_llop = False
    has_ehailing = False
    has_windscreen = False
    has_sp = False
    has_srcc = False
    has_betterment = False
    bundles: set[str] = set()

    for sel in selections:
        ckey = str(sel.get("concept_key") or "").lower()
        lbl = str(sel.get("label_override") or sel.get("concept_label") or "").lower()
        tv_txt = _resolve_typed_text(sel)
        bundle_name = str(sel.get("bundle_name") or "").strip()
        if bundle_name:
            bundles.add(bundle_name)
            tier_lbl = str(sel.get("tier_label") or sel.get("tier_key") or "").strip()
            if tier_lbl:
                bundle_tiers.append(f"{bundle_name}::{tier_lbl}")
        if ckey:
            benefit_concepts.append(ckey)
        elif lbl:
            benefit_concepts.append(lbl[:40])

        if ckey == "towing" or ("towing" in lbl and "battery" not in lbl):
            towing_vals.append(f"{lbl} {tv_txt}".lower())
            norm_tow = re.sub(r"\s+", " ", (tv_txt or lbl).strip().lower())[:35] or "default"
            resolved_towing_norms.append(norm_tow)
        if ckey == "legal-liability-to-passengers" or "liability to passenger" in lbl or "lltp" in lbl:
            has_llp = True
        if ckey == "legal-liability-of-passengers" or "liability of passenger" in lbl or "llop" in lbl:
            has_llop = True
        if "ehailing" in ckey or "e-hailing" in ckey or "e-hailing" in lbl:
            has_ehailing = True
        if "windscreen" in ckey or "windscreen" in lbl:
            has_windscreen = True
        if "special-perils" in ckey or "special perils" in lbl:
            has_sp = True
        if "strike-riot" in ckey or "srcc" in lbl:
            has_srcc = True
        if "betterment" in ckey or "betterment" in lbl:
            has_betterment = True

    tow_joined = " ".join(towing_vals)
    if not towing_vals:
        tow_bucket = "none"
    elif "unlimited" in tow_joined:
        tow_bucket = "unlimited"
    elif "1000" in tow_joined and "rm" not in tow_joined:
        tow_bucket = "1000km"
    elif "365" in tow_joined and "rm" not in tow_joined:
        tow_bucket = "365km"
    elif "300" in tow_joined and "rm" not in tow_joined:
        tow_bucket = "300km"
    elif "200" in tow_joined and "rm" not in tow_joined:
        tow_bucket = "200km"
    elif "100" in tow_joined and "rm" not in tow_joined:
        tow_bucket = "100km"
    elif "50" in tow_joined and "rm" not in tow_joined:
        tow_bucket = "50km"
    elif "rm" in tow_joined:
        tow_bucket = "rm_capped"
    else:
        tow_bucket = "other"

    if has_llp and has_llop:
        llp_bucket = "both"
    elif has_llp:
        llp_bucket = "llp_only"
    elif has_llop:
        llp_bucket = "llop_only"
    else:
        llp_bucket = "neither"

    # 5. Discounts & fees
    pct_d = _num_val(_field_val(fields, "motor_discount_pct") or row.get("it_motor_discount_pct")) or 0.0
    flat_d = _num_val(_field_val(fields, "quotation_discount") or row.get("it_quotation_discount")) or 0.0
    if pct_d > 0 and flat_d > 0:
        disc_bucket = "combined"
    elif pct_d > 0:
        disc_bucket = "pct"
    elif flat_d > 0:
        disc_bucket = "flat"
    else:
        disc_bucket = "none"

    disp_opts = row.get("display_options") if isinstance(row.get("display_options"), dict) else {}
    inc_rt = row.get("it_include_road_tax")
    if inc_rt is None:
        inc_rt = disp_opts.get("include_road_tax", True) is not False
    inc_rf = row.get("it_include_runner_fee")
    if inc_rf is None:
        inc_rf = disp_opts.get("include_runner_fee", True) is not False
    if inc_rt and inc_rf:
        fees_bucket = "rt_on_rf_on"
    elif not inc_rt and not inc_rf:
        fees_bucket = "rt_off_rf_off"
    else:
        fees_bucket = "mixed"

    tags = {
        f"doc:{doc_type}",
        f"pages:{page_bucket}",
        f"veh:{vehicle_class}",
        f"plate:{plate_status}",
        f"cov:{cov_bucket}",
        f"val:{val_bucket}",
        f"excess:{excess_bucket}",
        f"ncd:{ncd_bucket}",
        f"age:{age_bucket}",
        f"tow:{tow_bucket}",
        f"llp:{llp_bucket}",
        f"disc:{disc_bucket}",
        f"fees:{fees_bucket}",
    }
    if is_scan_or_lowtext:
        tags.add("quality:scanned_or_lowtext")
    if messy:
        tags.add("quality:messy_or_missing")
    if has_ehailing:
        tags.add("rider:ehailing")
    if has_windscreen:
        tags.add("rider:windscreen")
    if has_sp:
        tags.add("rider:special_perils")
    if has_srcc:
        tags.add("rider:srcc")
    if has_betterment:
        tags.add("rider:betterment")
    if has_conflict:
        tags.add("gate:has_conflict")
    for b in sorted(bundles):
        tags.add(f"bundle:{b}")

    rich_tags: set[str] = set(tags)
    rich_tags.add(f"pair_dv:{doc_type}x{vehicle_class}")
    rich_tags.add(f"pair_vc:{vehicle_class}x{cov_bucket}")
    rich_tags.add(f"pair_valcov:{val_bucket}x{cov_bucket}")
    rich_tags.add(f"pair_agebet:{age_bucket}x{'bet' if has_betterment else 'nobet'}")
    rich_tags.add(f"pair_vehexc:{vehicle_class}x{excess_bucket}")
    rich_tags.add(f"pair_vehplate:{vehicle_class}x{plate_status}")
    if vehicle_class == "commercial_lorry":
        lparts = [plate_status]
        if disc_bucket != "none":
            lparts.append("disc")
        if messy:
            lparts.append("messy")
        if fees_bucket == "rt_off_rf_off":
            lparts.append("rt_off")
        if doc_type == "covernote":
            lparts.append("cn")
        rich_tags.add("lorry:" + "+".join(lparts))
    for ck in benefit_concepts:
        rich_tags.add(f"concept:{ck}")
    for bt in bundle_tiers:
        rich_tags.add(f"btier:{bt}")
    for nt in resolved_towing_norms:
        rich_tags.add(f"tow_resolved:{nt}")
    coarse_sig = f"coarse:{doc_type}|{vehicle_class}|{cov_bucket}|{val_bucket}|{','.join(sorted(bundles))}|{page_bucket}"

    meta = {
        "doc_type": doc_type,
        "page_count": page_count,
        "page_bucket": page_bucket,
        "vehicle_class": vehicle_class,
        "plate_status": plate_status,
        "messy_or_missing": messy,
        "scanned_or_lowtext": is_scan_or_lowtext,
        "coverage_type": cov_bucket,
        "valuation_type": val_bucket,
        "excess_bucket": excess_bucket,
        "ncd_bucket": ncd_bucket,
        "car_age_years": age,
        "car_age_bucket": age_bucket,
        "towing_variant": tow_bucket,
        "resolved_towing": resolved_towing_norms,
        "llp_llop": llp_bucket,
        "discount_type": disc_bucket,
        "fees_mode": fees_bucket,
        "has_conflict": has_conflict,
        "bundles": sorted(bundles),
        "coarse_signature": coarse_sig,
    }
    return tags, rich_tags, meta, resolved_towing_norms


def _data_driven_select(
    candidates: list[dict[str, Any]],
    mode: str = "exhaustive",
    min_floor: int = 0,
    max_cap: int = 0,
) -> list[dict[str, Any]]:
    """Select the exact minimal set of unique documents covering 100% of observed feature & structural combos."""
    if not candidates:
        return []
    remaining = list(candidates)
    selected: list[dict[str, Any]] = []

    def feat_set(cand: dict[str, Any]) -> set[str]:
        base = set(cand.get("rich_tags") or cand.get("tags") or set())
        if mode == "exhaustive":
            csig = (cand.get("meta") or {}).get("coarse_signature")
            if csig:
                base.add(csig)
        return base

    all_features: set[str] = set().union(*(feat_set(c) for c in remaining))
    covered: set[str] = set()

    # If small insurer pool (<=12 unique docs), keep all unique docs directly
    if len(remaining) <= 12 and (max_cap <= 0 or len(remaining) <= max_cap):
        remaining.sort(key=lambda c: (1 if c.get("has_storage_file") else 0, len(feat_set(c))), reverse=True)
        return remaining

    while remaining and covered != all_features:
        if max_cap > 0 and len(selected) >= max_cap:
            break
        best_idx = 0
        best_score = -1.0
        for idx, cand in enumerate(remaining):
            new_feats = feat_set(cand) - covered
            if not new_feats:
                continue
            score = sum(CORE_RARE_WEIGHTS.get(t, 2) for t in new_feats)
            if cand.get("has_storage_file"):
                score += 100.0
            score += min(cand.get("page_count", 0), 30) * 0.02
            if score > best_score:
                best_score = score
                best_idx = idx
        if best_score < 0:
            break
        chosen = remaining.pop(best_idx)
        selected.append(chosen)
        covered |= feat_set(chosen)

    # Enforce minimum category quotas where real documents exist in pool
    def _ensure_min(pred: Any, target_n: int) -> None:
        cur = sum(1 for c in selected if pred(c))
        while cur < target_n and remaining:
            if max_cap > 0 and len(selected) >= max_cap:
                break
            pool_idx = [i for i, c in enumerate(remaining) if pred(c)]
            if not pool_idx:
                break
            best_i = max(
                pool_idx,
                key=lambda i: (1 if remaining[i].get("has_storage_file") else 0, len(feat_set(remaining[i]))),
            )
            selected.append(remaining.pop(best_i))
            cur += 1

    _ensure_min(lambda c: (c.get("meta") or {}).get("vehicle_class") == "motorcycle", 2)
    _ensure_min(lambda c: (c.get("meta") or {}).get("vehicle_class") == "ev", 2)
    _ensure_min(lambda c: (c.get("meta") or {}).get("vehicle_class") == "commercial_lorry", 5)
    _ensure_min(lambda c: (c.get("meta") or {}).get("doc_type") == "covernote", 3)

    if min_floor > 0 and len(selected) < min_floor:
        while remaining and len(selected) < min_floor:
            if max_cap > 0 and len(selected) >= max_cap:
                break
            best_i = max(
                range(len(remaining)),
                key=lambda i: (1 if remaining[i].get("has_storage_file") else 0, len(feat_set(remaining[i]))),
            )
            selected.append(remaining.pop(best_i))

    return selected


def _static_logo_exists(slug: str | None) -> bool:
    s = (slug or "").strip().lower()
    if not s:
        return False
    alias_tokens = {
        "takaful-malaysia": ("takaful", "takaful-malaysia"),
        "berjaya-sompo": ("sompo", "berjaya-sompo"),
        "tune-protect": ("tune", "tune-protect"),
        "amassurance": ("amassurance", "amgen"),
    }.get(s, (s,))
    public_dir = ROOT / "frontend" / "public" / "assets" / "companies"
    if public_dir.is_dir():
        for p in public_dir.iterdir():
            if p.is_file() and p.stem.lower() in alias_tokens:
                return True
    raw_dir = ROOT / "assets" / "Company logos"
    if raw_dir.is_dir():
        for p in raw_dir.iterdir():
            if p.is_file() and any(tok in p.stem.lower() for tok in alias_tokens):
                return True
    return False


def _build_ground_truth_skeleton(case_id: str, insurer_slug: str, cand: dict[str, Any], _selections: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a blank Answer Key template strictly WITHOUT copying old extracted DB answers (prevents self-grading)."""
    row = cand["row"]
    meta = cand["meta"]
    return {
        "case_id": case_id,
        "verification_status": "awaiting_direct_pdf_read",
        "truth_source": "MUST_READ_SOURCE_PDF_DIRECTLY_NEVER_COPY_DB",
        "source_session_id": str(row["session_id"]),
        "source_uploaded_file_id": str(row["uploaded_file_id"]),
        "storage_bucket": row.get("storage_bucket") or "risklocker-pdfs",
        "storage_path": row.get("storage_path"),
        "original_filename": row.get("original_filename"),
        "pdf_rel_path": f"pdfs/{insurer_slug}/{case_id}.pdf",
        "insurer_slug": insurer_slug,
        "doc_type": meta["doc_type"],
        "page_count": meta["page_count"],
        "operative_pages": [],
        "ignored_pages_reason": "",
        "scenario_tags": sorted(cand["tags"]),
        "expected_identity": {
            "customer_name": "",
            "client_type": "",
            "id_or_brn": "",
            "vehicle_no": "",
            "vehicle_type": "",
            "car_brand": "",
            "car_model": "",
            "manufacture_year": None,
            "car_age_years": None,
            "engine_capacity_value": "",
            "engine_capacity_unit": "",
        },
        "expected_policy_terms": {
            "coverage_type": "",
            "cover_period": "",
            "valuation_type": "",
            "sum_insured": "",
            "ncd_percent": "",
            "excess_amount": "",
            "authorized_driver": "",
        },
        "expected_costing": {
            "gross_premium": "",
            "total_underwriter_payable": "",
            "motor_discount_pct": "",
            "quotation_discount": "",
        },
        "expected_benefits": {
            "expected_foc_benefits": [],
            "expected_purchased_addons": [],
            "must_not_extract_benefits": [],
        },
        "expected_ledger_routing": {
            "expected_action": "",
        },
    }


def _compute_gaps(slug: str, tag_counts: Counter[str]) -> list[str]:
    gaps: list[str] = []
    if slug == "mmip":
        mmip_checks = [
            (("doc:covernote",), "Cover Note"),
            (("cov:tpo",), "TPO"),
            (("veh:commercial_lorry",), "Commercial TPO"),
            (("veh:motorcycle",), "Motorcycle TPO"),
            (("plate:unplated_na",), "Unplated N/A"),
        ]
        for keys, label in mmip_checks:
            if sum(tag_counts.get(k, 0) for k in keys) == 0:
                gaps.append(label)
        return gaps

    checks: list[tuple[tuple[str, ...], str]] = [
        (("doc:covernote",), "Cover Note"),
        (("doc:quotation_ref",), "_REF Quotation"),
        (("doc:scanned_or_image", "quality:scanned_or_lowtext"), "Scanned/Image Quote"),
        (("pages:long_15plus_wording_trap",), "Long 15+p Wording Trap"),
        (("veh:ev",), "EV (kW)"),
        (("veh:motorcycle",), "Motorcycle"),
        (("veh:commercial_lorry",), "Commercial Lorry"),
        (("veh:company_car",), "Company Car"),
        (("plate:unplated_na",), "Unplated N/A"),
        (("quality:messy_or_missing",), "Messy/Missing Info"),
        (("cov:tpft",), "TPFT"),
        (("cov:tpo",), "TPO"),
        (("val:agreed_value",), "Agreed Value"),
        (("val:market_value",), "Market Value"),
        (("val:none_or_blank",), "Blank Valuation"),
        (("excess:positive_excess",), "Positive Excess (>RM0)"),
        (("age:11_to_15",), "Car Age 11-15 yrs"),
        (("age:16_plus",), "Car Age 16+ yrs"),
        (("llp:both",), "Both LLP & LLOP"),
        (("rider:ehailing",), "E-Hailing"),
        (("rider:windscreen",), "Windscreen"),
        (("disc:pct",), "% Discount"),
        (("disc:flat",), "Flat RM Discount"),
        (("fees:rt_off_rf_off",), "RT & RF OFF"),
    ]
    for keys, label in checks:
        if sum(tag_counts.get(k, 0) for k in keys) == 0:
            gaps.append(label)
    return gaps


def _update_matrix_markdown(summary: dict[str, Any]) -> None:
    text = MATRIX_DOC.read_text(encoding="utf-8")
    marker = "## 4. Per-Insurer Corpus Tracker"
    idx = text.find(marker)
    if idx == -1:
        raise RuntimeError(f"Could not find '{marker}' in {MATRIX_DOC}")

    lines: list[str] = [
        "## 4. Per-Insurer Corpus Tracker (Data-Driven Cloned DB Discovery)",
        "",
        f"> **Last Discovery Scan:** Local isolated clone (`{summary['total_real_docs']}` real non-test sessions across `{summary['total_unique_hashes']}` unique source files; **`{summary['total_selected']}`** distinct cases selected via `{summary.get('selection_mode', 'exhaustive')}` set-cover covering 100% of observed feature and structural combinations).",
        "",
        "| Insurer | Real Docs (Unique) | Picked / Unique | Combos Covered | Vehicle, Doc & Towing Footprint Observed | True DB Gaps (Zero Found in Real Data) |",
        "| :--- | :---: | :---: | :---: | :--- | :--- |",
    ]
    for slug, name in CANONICAL_INSURERS:
        info = summary["insurers"][slug]
        tc = info["tag_counts"]
        vehs = [lbl for k, lbl in (("veh:private_saloon", "Car"), ("veh:private_nonsaloon_suv", "SUV"), ("veh:company_car", "Company"), ("veh:ev", "EV"), ("veh:motorcycle", "Moto"), ("veh:commercial_lorry", "Lorry")) if tc.get(k, 0) > 0]
        docs = [lbl for k, lbl in (("doc:quotation", "Quote"), ("doc:quotation_ref", "REF"), ("doc:covernote", "CoverNote"), ("quality:scanned_or_lowtext", "Scan/LowText"), ("pages:long_15plus_wording_trap", "15+p")) if tc.get(k, 0) > 0]
        tows = [t["label"] for t in (info.get("resolved_towing_top") or [])[:4]]
        tow_str = f" · Tow: {', '.join(tows)}" if tows else ""
        footprint = f"Veh: {', '.join(vehs) or 'None'} · Docs: {', '.join(docs) or 'None'}{tow_str}"
        gaps_txt = ", ".join(info["gaps"][:8]) + (f" (+{len(info['gaps']) - 8} more)" if len(info["gaps"]) > 8 else "")
        if not gaps_txt:
            gaps_txt = "None"
        pct = "100%" if info.get("rich_features_total", 0) == info.get("rich_features_covered", 0) else f"{info.get('rich_features_covered', 0)}/{info.get('rich_features_total', 0)}"
        lines.append(
            f"| `{slug}` ({name}) | {info['real_docs']} ({info['unique_docs']}) | **{info['selected_count']}** / {info['unique_docs']} | {pct} | {footprint} | {gaps_txt} |"
        )

    lines.extend([
        "",
        "### Insurer Company Logo Audit (Settings / Companies DB + Static Asset Check)",
        "",
        "| Company (`slug`) | Status | DB `logo_asset_id` | Static Fallback Asset | Result |",
        "| :--- | :--- | :---: | :---: | :--- |",
    ])
    for comp in summary["company_logos"]:
        if comp["asset_exists"]:
            status_txt = "OK (DB Asset)"
        elif comp.get("static_logo_exists"):
            status_txt = "OK (Static Fallback Asset)"
        else:
            status_txt = "**MISSING LOGO**"
        lines.append(
            f"| `{comp['slug']}` ({comp['name']}) | {comp['status']} | {'Yes' if comp['asset_exists'] else 'No'} | {'Yes' if comp.get('static_logo_exists') else 'No'} | {status_txt} |"
        )
    lines.append("")

    updated = text[:idx] + "\n".join(lines)
    MATRIX_DOC.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Discover and tag 10-insurer real PDF corpus on isolated cloned DB.")
    parser.add_argument("--db-url", default=DEFAULT_DB_URL)
    parser.add_argument("--mode", choices=("exhaustive", "rich-min"), default="exhaustive")
    parser.add_argument("--max-per-insurer", type=int, default=0, help="0 = uncapped data-driven coverage")
    parser.add_argument("--vault-dir", default=str(DEFAULT_VAULT))
    parser.add_argument("--update-matrix-doc", action="store_true")
    parser.add_argument("--download-pdfs", action="store_true")
    parser.add_argument("--proxy-url", default="http://127.0.0.1:54399")
    args = parser.parse_args()

    dsn = _normalize_dsn(args.db_url)
    vault_dir = Path(args.vault_dir).resolve()
    gt_root = vault_dir / "ground-truth"
    pdf_root = vault_dir / "pdfs"
    vault_dir.mkdir(parents=True, exist_ok=True)
    gt_root.mkdir(parents=True, exist_ok=True)
    if args.download_pdfs:
        pdf_root.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT ic.id, ic.slug, ic.name, ic.status, ic.logo_path, ic.logo_asset_id,
                       ba.id AS resolved_asset_id, ba.storage_path AS asset_storage_path,
                       ba.status AS asset_status, ba.size_bytes AS asset_size_bytes
                FROM public.insurance_companies ic
                LEFT JOIN public.business_assets ba ON ba.id = ic.logo_asset_id
                ORDER BY ic.slug, ic.name
            """)
            company_rows = list(cur.fetchall())

            cur.execute("""
                SELECT
                    s.id AS session_id,
                    s.uploaded_file_id,
                    s.draft_id,
                    s.tenure_id,
                    s.detected_company,
                    s.document_type AS session_doc_type,
                    s.content_hash,
                    uf.original_filename,
                    uf.content_type,
                    uf.storage_path,
                    uf.storage_bucket,
                    uf.storage_status,
                    uf.storage_sha256,
                    uf.size_bytes,
                    qd.company_id AS draft_company_id,
                    qd.fields,
                    qd.display_options,
                    er.method_summary,
                    er.reading_quality,
                    er.raw_text,
                    er.ocr_text,
                    er.page_text,
                    ic.slug AS company_slug,
                    ic.name AS company_name,
                    it.coverage_type AS it_coverage_type,
                    it.ncd_percentage AS it_ncd_percentage,
                    it.motor_discount_pct AS it_motor_discount_pct,
                    it.quotation_discount AS it_quotation_discount,
                    it.include_road_tax AS it_include_road_tax,
                    it.include_runner_fee AS it_include_runner_fee,
                    it.customer_name AS it_customer_name,
                    tv.vehicle_no AS tv_vehicle_no,
                    tv.car_brand AS tv_car_brand,
                    tv.car_model AS tv_car_model,
                    tv.engine_cc AS tv_engine_cc,
                    tv.chassis_no AS tv_chassis_no,
                    tv.manufacture_year AS tv_manufacture_year,
                    tv.vehicle_type AS tv_vehicle_type,
                    ca.canonical_name AS ca_name,
                    ca.entity_type AS ca_entity_type,
                    ca.id_number AS ca_id_number
                FROM public.sessions s
                JOIN public.uploaded_files uf ON uf.id = s.uploaded_file_id
                LEFT JOIN public.quotation_drafts qd ON qd.id = s.draft_id
                LEFT JOIN public.extraction_records er ON er.uploaded_file_id = uf.id
                LEFT JOIN public.insurance_companies ic ON ic.id = COALESCE(qd.company_id, uf.insurance_company_id)
                LEFT JOIN public.insurance_tenures it ON it.id = s.tenure_id
                LEFT JOIN public.tracked_vehicles tv ON tv.id = COALESCE(s.tracked_vehicle_id, it.tracked_vehicle_id)
                LEFT JOIN public.customer_accounts ca ON ca.id = COALESCE(s.customer_id, it.customer_id)
                WHERE COALESCE(s.is_test, false) = false
                  AND COALESCE(uf.is_test, false) = false
                  AND uf.deleted_at IS NULL
                  AND (qd.id IS NULL OR qd.deleted_at IS NULL)
                ORDER BY s.created_at DESC
            """)
            session_rows = list(cur.fetchall())

            cur.execute("""
                SELECT
                    dbs.draft_id,
                    dbs.cost_status,
                    dbs.label_override,
                    dbs.typed_value_override,
                    dbs.price,
                    bc.concept_key,
                    bc.label AS concept_label,
                    cbb.name AS bundle_name,
                    cbt.label AS tier_label,
                    cbt.tier_key,
                    co.typed_value AS offering_typed_val,
                    co.display_value AS offering_display_val
                FROM public.draft_benefit_selections dbs
                LEFT JOIN public.benefit_concepts bc ON bc.id = dbs.concept_id
                LEFT JOIN public.company_benefit_bundle_tiers cbt ON cbt.id = dbs.bundle_tier_id
                LEFT JOIN public.company_benefit_bundles cbb ON cbb.id = cbt.bundle_id
                LEFT JOIN public.catalog_offerings co ON co.id = dbs.catalog_offering_id
                WHERE dbs.state = 'current'
            """)
            sel_by_draft: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for srow in cur.fetchall():
                sel_by_draft[str(srow["draft_id"])].append(dict(srow))

            cur.execute("""
                SELECT DISTINCT session_id
                FROM public.ai_verification_findings
                WHERE session_id IS NOT NULL
            """)
            conflict_sessions = {str(r["session_id"]) for r in cur.fetchall()}

    by_insurer_all: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unique_hashes: set[str] = set()

    for row in session_rows:
        rdict = dict(row)
        fields = rdict.get("fields") if isinstance(rdict.get("fields"), dict) else {}
        slug = _canonical_insurer_slug(
            rdict.get("company_slug"),
            rdict.get("company_name"),
            rdict.get("detected_company"),
            _field_val(fields, "insurance_company", "company_name"),
            rdict.get("original_filename"),
        )
        sels = sel_by_draft.get(str(rdict.get("draft_id") or ""), [])
        has_conf = str(rdict["session_id"]) in conflict_sessions
        tags, rich_tags, meta, tow_norms = _classify_tags(rdict, sels, has_conf)
        dedupe_key = str(rdict.get("storage_sha256") or rdict.get("storage_path") or rdict.get("content_hash") or rdict["session_id"])
        unique_hashes.add(dedupe_key)
        has_file = bool(rdict.get("storage_path")) and str(rdict.get("storage_status") or "").lower() == "available"
        by_insurer_all[slug].append({
            "row": rdict,
            "selections": sels,
            "tags": tags,
            "rich_tags": rich_tags,
            "meta": meta,
            "resolved_towing": tow_norms,
            "dedupe_key": dedupe_key,
            "has_storage_file": has_file,
            "page_count": meta["page_count"],
        })

    manifest_cases: list[dict[str, Any]] = []
    insurers_summary: dict[str, Any] = {}

    for slug, name in CANONICAL_INSURERS:
        all_docs = by_insurer_all.get(slug, [])
        deduped_map: dict[str, dict[str, Any]] = {}
        for item in all_docs:
            dk = item["dedupe_key"]
            prev = deduped_map.get(dk)
            if prev is None or (item["has_storage_file"] and not prev["has_storage_file"]):
                deduped_map[dk] = item
        unique_docs = list(deduped_map.values())

        min_floor = 10 if slug == "mmip" else 0
        chosen = _data_driven_select(
            unique_docs,
            mode=args.mode,
            min_floor=min_floor,
            max_cap=int(args.max_per_insurer),
        )

        tag_counts: Counter[str] = Counter()
        tow_counts: Counter[str] = Counter()
        all_rich_union: set[str] = set()
        for item in unique_docs:
            all_rich_union |= item["rich_tags"]
            if args.mode == "exhaustive":
                all_rich_union.add(item["meta"]["coarse_signature"])
            for t in item["tags"]:
                tag_counts[t] += 1
            for nt in item["resolved_towing"]:
                tow_counts[nt] += 1

        selected_tag_counts: Counter[str] = Counter()
        selected_rich_union: set[str] = set()
        ins_gt_dir = gt_root / slug
        ins_gt_dir.mkdir(parents=True, exist_ok=True)
        for stale_json in ins_gt_dir.glob("*.json"):
            stale_json.unlink()

        for idx, item in enumerate(chosen, start=1):
            case_id = f"{slug.replace('-', '_')}_{idx:03d}"
            selected_rich_union |= item["rich_tags"]
            if args.mode == "exhaustive":
                selected_rich_union.add(item["meta"]["coarse_signature"])
            for t in item["tags"]:
                selected_tag_counts[t] += 1
            gt_obj = _build_ground_truth_skeleton(case_id, slug, item, item["selections"])
            (ins_gt_dir / f"{case_id}.json").write_text(json.dumps(gt_obj, indent=2, ensure_ascii=False), encoding="utf-8")
            manifest_cases.append({
                "case_id": case_id,
                "insurer_slug": slug,
                "session_id": str(item["row"]["session_id"]),
                "uploaded_file_id": str(item["row"]["uploaded_file_id"]),
                "storage_path": item["row"].get("storage_path"),
                "storage_bucket": item["row"].get("storage_bucket") or "risklocker-pdfs",
                "original_filename": item["row"].get("original_filename"),
                "tags": sorted(item["tags"]),
                "meta": item["meta"],
                "has_storage_file": item["has_storage_file"],
            })

        gaps = _compute_gaps(slug, tag_counts)
        insurers_summary[slug] = {
            "name": name,
            "real_docs": len(all_docs),
            "unique_docs": len(unique_docs),
            "selected_count": len(chosen),
            "scanned_or_lowtext_count": tag_counts.get("quality:scanned_or_lowtext", 0),
            "rich_features_total": len(all_rich_union),
            "rich_features_covered": len(selected_rich_union),
            "resolved_towing_top": [{"label": lbl, "count": cnt} for lbl, cnt in tow_counts.most_common(6)],
            "tag_counts": dict(sorted(tag_counts.items())),
            "selected_tag_counts": dict(sorted(selected_tag_counts.items())),
            "gaps": gaps,
        }

    company_logos = [
        {
            "slug": c["slug"],
            "name": c["name"],
            "status": c["status"],
            "logo_path": c["logo_path"],
            "asset_exists": bool(c["resolved_asset_id"]),
            "static_logo_exists": _static_logo_exists(c["slug"]),
            "asset_status": c["asset_status"],
            "asset_size_bytes": c["asset_size_bytes"],
            "asset_storage_path": c["asset_storage_path"],
        }
        for c in company_rows
    ]

    summary = {
        "selection_mode": args.mode,
        "total_real_docs": len(session_rows),
        "total_unique_hashes": len(unique_hashes),
        "total_selected": len(manifest_cases),
        "unmatched_or_other_count": len(by_insurer_all.get("unmatched_or_other", [])),
        "insurers": insurers_summary,
        "company_logos": company_logos,
    }

    (vault_dir / "corpus_manifest.json").write_text(json.dumps({"cases": manifest_cases}, indent=2, ensure_ascii=False), encoding="utf-8")
    (vault_dir / "coverage_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.download_pdfs:
        import httpx
        client = httpx.Client(timeout=30.0)
        dl_ok = 0
        dl_fail = 0
        for c in manifest_cases:
            sp = c.get("storage_path")
            if not sp:
                continue
            dest_dir = pdf_root / c["insurer_slug"]
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f"{c['case_id']}.pdf"
            if dest.is_file() and dest.stat().st_size > 100:
                continue
            r = client.get(f"{args.proxy_url}/storage/v1/object/{c['storage_bucket']}/{sp}")
            if r.status_code == 200 and len(r.content) > 50:
                dest.write_bytes(r.content)
                dl_ok += 1
            else:
                dl_fail += 1
        print(f"PDF download summary: ok={dl_ok}, fail={dl_fail}")

    if args.update_matrix_doc:
        _update_matrix_markdown(summary)

    print(f"Total real non-test sessions: {summary['total_real_docs']} (unique source hashes: {summary['total_unique_hashes']})")
    print(f"Total selected corpus cases ({args.mode}): {summary['total_selected']} | Unmatched insurer sessions: {summary['unmatched_or_other_count']}")
    for slug, name in CANONICAL_INSURERS:
        info = insurers_summary[slug]
        cov_pct = "100%" if info["rich_features_total"] == info["rich_features_covered"] else f"{info['rich_features_covered']}/{info['rich_features_total']}"
        print(f"  - {name:24s} | real={info['real_docs']:4d} | unique={info['unique_docs']:4d} | picked={info['selected_count']:2d} | combos={cov_pct} | gaps={len(info['gaps'])}: {', '.join(info['gaps'][:5])}")
    missing_logos = [c["slug"] for c in company_logos if not c["asset_exists"] and not c.get("static_logo_exists")]
    print(f"Company logos missing BOTH DB & static fallback: {missing_logos}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
