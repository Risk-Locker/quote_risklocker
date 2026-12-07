from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import logging
import re
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.motor.money import ZERO, q2, to_decimal
from app.extraction.windscreen_scraper import (
    WINDSCREEN2U_URL,
    canonicalize_windscreen_brand,
    fetch_windscreen2u_html,
    normalize_model_for_catalog,
    parse_windscreen2u_html,
)
from app.models.tables import WindscreenPriceCatalog, utcnow

logger = logging.getLogger(__name__)

_WINDSCREEN_UUID_NAMESPACE = uuid.UUID("8f5f1e72-3d44-4d6f-9b2a-91d6b8d7e410")

_EXCLUDED_VEHICLE_TYPES = frozenset({
    "motorcycle",
    "bike",
    "motorbike",
    "moped",
    "scooter",
    "kapcai",
    "lorry",
    "truck",
    "prime mover",
    "trailer",
    "bus",
})

_GENERIC_MODEL_TOKENS = frozenset({
    "",
    "vehicle",
    "motor vehicle",
    "car",
    "private car",
    "n/a",
    "na",
    "unknown",
    "none",
    "-",
    "--",
})

_BRAND_QUERY_GROUPS: dict[str, tuple[str, ...]] = {
    "gwm": ("gwm", "ora", "haval"),
    "ora": ("ora", "gwm"),
    "haval": ("haval", "gwm"),
    "kia": ("kia", "naza"),
    "naza": ("naza", "kia"),
}

_NOISE_TRIM_TOKENS = frozenset({
    "at",
    "mt",
    "cvt",
    "ivt",
    "dct",
    "auto",
    "manual",
    "2wd",
    "4wd",
    "awd",
    "fwd",
    "rwd",
    "turbo",
    "hybrid",
    "ehev",
    "e-hev",
    "facelift",
    "facelifted",
    "all-new",
    "new",
    "spec",
    "high",
    "mid",
    "low",
    "base",
    "se",
    "g",
    "e",
    "j",
    "v",
    "x",
    "h",
    "av",
    "rs",
    "trd",
})

_DISAMBIGUATION_TAG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rain sensor", re.compile(r"\brain\s*sensor\b", re.IGNORECASE)),
    ("camera", re.compile(r"\bcamera\b", re.IGNORECASE)),
    ("sensor", re.compile(r"\bsensor\b", re.IGNORECASE)),
    ("hud", re.compile(r"\bhud\b", re.IGNORECASE)),
    ("sensing", re.compile(r"\bsensing\b", re.IGNORECASE)),
    ("adas", re.compile(r"\badas\b", re.IGNORECASE)),
    ("asa", re.compile(r"\basa\b", re.IGNORECASE)),
    ("eyesight", re.compile(r"\beyesight\b", re.IGNORECASE)),
    ("radar", re.compile(r"\bradar\b", re.IGNORECASE)),
    ("lidar", re.compile(r"\blidar\b", re.IGNORECASE)),
    ("heated", re.compile(r"\bheated\b", re.IGNORECASE)),
    ("prime", re.compile(r"\bprime\b", re.IGNORECASE)),
    ("standard", re.compile(r"\bstandard\b", re.IGNORECASE)),
    ("executive", re.compile(r"\bexecutive\b", re.IGNORECASE)),
    ("premium", re.compile(r"\bpremium\b", re.IGNORECASE)),
    ("flagship", re.compile(r"\bflagship\b", re.IGNORECASE)),
    ("mc1", re.compile(r"\bmc1\b", re.IGNORECASE)),
    ("p85d", re.compile(r"\bp85d\b", re.IGNORECASE)),
    ("p90d", re.compile(r"\bp90d\b", re.IGNORECASE)),
)


@dataclass(frozen=True)
class WindscreenLookupResult:
    coverage_amount: Decimal
    premium_amount: Decimal
    matched_label: str
    matched_brand: str
    source: str = "windscreen2u"


def _field_val(raw: Any) -> Any:
    if isinstance(raw, dict):
        return raw.get("value")
    return raw


def _parse_year_int(raw_year: int | str | None) -> int | None:
    if raw_year is None:
        return None
    if isinstance(raw_year, int):
        return raw_year if 1980 <= raw_year <= 2035 else None
    m = re.search(r"\b((?:19|20)\d{2})\b", str(raw_year))
    if not m:
        return None
    yr = int(m.group(1))
    return yr if 1980 <= yr <= 2035 else None


def extract_vehicle_identity_for_windscreen(
    draft_fields: dict[str, Any] | None,
    *,
    tracked_vehicle: Any = None,
    tenure: Any = None,
    product: Any = None,
) -> tuple[str | None, str | None, int | None, str | None]:
    """Extract (brand, model, manufacture_year, vehicle_type) from available sources."""
    fields = draft_fields if isinstance(draft_fields, dict) else {}

    raw_brand = (
        _field_val(fields.get("car_brand"))
        or _field_val(fields.get("vehicle_make"))
        or _field_val(fields.get("make"))
        or _field_val(fields.get("brand"))
        or _field_val(fields.get("car_make"))
        or getattr(tracked_vehicle, "car_brand", None)
        or getattr(tenure, "car_brand", None)
    )
    brand = str(raw_brand).strip() if raw_brand else None

    raw_model = (
        _field_val(fields.get("car_model"))
        or _field_val(fields.get("vehicle_model"))
        or _field_val(fields.get("model"))
        or _field_val(fields.get("make_model"))
        or getattr(tracked_vehicle, "car_model", None)
        or getattr(tenure, "vehicle_model", None)
    )
    model = str(raw_model).strip() if raw_model else None

    raw_year = (
        _field_val(fields.get("year_of_manufacture"))
        or _field_val(fields.get("manufacture_year"))
        or _field_val(fields.get("year_made"))
        or _field_val(fields.get("yom"))
        or _field_val(fields.get("vehicle_year"))
        or getattr(tracked_vehicle, "manufacture_year", None)
        or getattr(tenure, "manufacture_year", None)
    )
    year_int = _parse_year_int(raw_year)

    raw_vtype = (
        _field_val(fields.get("vehicle_type"))
        or getattr(tracked_vehicle, "vehicle_type", None)
        or getattr(product, "name", None)
    )
    vtype = str(raw_vtype).strip() if raw_vtype else None

    return (brand, model, year_int, vtype)


def _compact_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _extract_catalog_model_variants(row: WindscreenPriceCatalog) -> list[str]:
    """Build normalized matchable model keys for a catalog row (primary + slash/paren aliases)."""
    variants = [row.normalized_model]
    raw = (row.raw_model_label or "").strip().strip('"').strip("'")
    # Slash aliases like "Kia Spectra / Kia Sephia", "Lexus IS/IS250", "Lexus CT/CT200h", "Lexus LX/LX570"
    if "/" in raw:
        for part in raw.split("/"):
            cand = normalize_model_for_catalog(part, row.brand)
            if cand and cand not in variants:
                variants.append(cand)
    # Parenthetical alias like "Haval H1 (Great Wall Haval M4)"
    for paren in re.findall(r"\(([^)]+)\)", raw):
        if any(k in paren.lower() for k in ("m4", "great wall")):
            cand = normalize_model_for_catalog(paren, row.brand)
            if cand and cand not in variants:
                variants.append(cand)
    return [v for v in variants if v]


def _normalize_incoming_model(raw_model: str, brand_name: str) -> tuple[list[str], str]:
    """Return (tokenized words after brand/noise stripping, raw_lowercase_text)."""
    s = raw_model.strip()
    s = re.sub(r"\b(?:cayanne)\b", "cayenne", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:carerra)\b", "carrera", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:voque)\b", "vogue", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:spinter)\b", "sprinter", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:m-glass)\b", "m class", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:g-class)\b", "g class", s, flags=re.IGNORECASE)

    # Strip leading brand prefixes
    for pref in sorted({brand_name, "Mercedes-Benz", "Mercedes Benz", "Range Rover", "Land Rover", "Rolls-Royce", "Rolls Royce", "Great Wall"}, key=len, reverse=True):
        s = re.sub(rf"^\s*{re.escape(pref)}(?=\b|\d)", " ", s, flags=re.IGNORECASE)

    # Strip decimal engine displacement (1.5, 1.8L, 2.0T) and cc (1500cc)
    s = re.sub(r"\b\d+\.\d+\s*(?:[lLtT]|cc)?\b", " ", s)
    s = re.sub(r"\b\d{3,4}\s*cc\b", " ", s, flags=re.IGNORECASE)
    # Strip year tokens like (2020) or 2020+
    s = re.sub(r"\((?:19|20)\d{2}[^)]*\)", " ", s)
    s = re.sub(r"[^a-zA-Z0-9\s-]", " ", s)
    s = s.replace("-", " ")
    tokens = [t.lower() for t in s.split() if t.strip()]
    return tokens, raw_model.lower()


def _matches_model_tokens(
    incoming_tokens: list[str],
    catalog_model_key: str,
    *,
    brand_key: str,
    chassis_codes: list[str],
) -> int | None:
    """Return specificity score if incoming_tokens cleanly match catalog_model_key, else None."""
    if not incoming_tokens or not catalog_model_key:
        return None

    cat_tokens = [t for t in catalog_model_key.split() if t]
    if not cat_tokens:
        return None

    # Exact contiguous token sequence match anywhere in incoming_tokens
    n_cat = len(cat_tokens)
    for start in range(len(incoming_tokens) - n_cat + 1):
        if incoming_tokens[start : start + n_cat] == cat_tokens:
            return n_cat * 100 + len(_compact_token(catalog_model_key))

    # Strip generic trim/drivetrain noise and retry exact token sequence match
    filtered_tokens = [t for t in incoming_tokens if t not in _NOISE_TRIM_TOKENS]
    if filtered_tokens:
        for start in range(len(filtered_tokens) - n_cat + 1):
            if filtered_tokens[start : start + n_cat] == cat_tokens:
                return n_cat * 90 + len(_compact_token(catalog_model_key))

    # Compact token match (e.g. "cx5" == "cx 5", "eclass" == "e class", "hrv" == "hr v", "mazda3" == "3")
    cat_compact = _compact_token(catalog_model_key)
    for tok in incoming_tokens:
        if _compact_token(tok) == cat_compact:
            return n_cat * 85 + len(cat_compact)
    for idx in range(len(incoming_tokens) - 1):
        pair_compact = _compact_token(incoming_tokens[idx] + incoming_tokens[idx + 1])
        if pair_compact == cat_compact:
            return n_cat * 85 + len(cat_compact)

    # BMW / Mercedes series shorthand (e.g., "BMW 520i E39" matches "5 series" via chassis code "e39")
    if chassis_codes and any(c in incoming_tokens for c in chassis_codes):
        if cat_tokens[-1] in {"series", "class"} or cat_tokens[0] in incoming_tokens:
            return 80 + len(cat_compact)

    # Mazda numeric shorthand when incoming includes "3" (from "Mazda3" -> stripped to "3")
    if brand_key == "mazda" and cat_compact in {"2", "3", "5", "6"}:
        if any(t == cat_compact or t == f"mazda{cat_compact}" for t in incoming_tokens):
            return 80

    return None


def sync_windscreen_price_catalog(db: Session, *, html_text: str | None = None) -> dict[str, Any]:
    """Fetch/parse Windscreen2U price list and upsert into windscreen_price_catalog."""
    raw_html = html_text if html_text is not None else fetch_windscreen2u_html()
    parsed_rows = parse_windscreen2u_html(raw_html)
    if len(parsed_rows) < 50:
        raise ValueError(
            f"Refusing to sync windscreen catalog: parsed only {len(parsed_rows)} rows from {WINDSCREEN2U_URL}."
        )

    now = utcnow()
    existing_rows = list(db.scalars(select(WindscreenPriceCatalog)).all())
    by_key: dict[tuple[str, str], WindscreenPriceCatalog] = {
        (row.brand_key, row.raw_model_label.lower()): row for row in existing_rows
    }

    seen_keys: set[tuple[str, str]] = set()
    inserted_count = 0
    updated_count = 0

    for item in parsed_rows:
        key = (item["brand_key"], item["raw_model_label"].lower())
        seen_keys.add(key)
        existing = by_key.get(key)
        if existing is None:
            row_id = str(uuid.uuid5(_WINDSCREEN_UUID_NAMESPACE, f"{key[0]}::{key[1]}"))
            db.add(
                WindscreenPriceCatalog(
                    id=row_id,
                    brand=item["brand"],
                    brand_key=item["brand_key"],
                    raw_model_label=item["raw_model_label"],
                    normalized_model=item["normalized_model"],
                    chassis_codes=list(item["chassis_codes"]),
                    year_from=item["year_from"],
                    year_to=item["year_to"],
                    variant_tags=list(item["variant_tags"]),
                    coverage_min=item["coverage_min"],
                    coverage_max=item["coverage_max"],
                    is_range=bool(item["is_range"]),
                    source_url=item["source_url"],
                    is_active=True,
                    synced_at=now,
                )
            )
            inserted_count += 1
        else:
            existing.brand = item["brand"]
            existing.normalized_model = item["normalized_model"]
            existing.chassis_codes = list(item["chassis_codes"])
            existing.year_from = item["year_from"]
            existing.year_to = item["year_to"]
            existing.variant_tags = list(item["variant_tags"])
            existing.coverage_min = item["coverage_min"]
            existing.coverage_max = item["coverage_max"]
            existing.is_range = bool(item["is_range"])
            existing.source_url = item["source_url"]
            existing.is_active = True
            existing.synced_at = now
            updated_count += 1

    deactivated_count = 0
    for key, row in by_key.items():
        if key not in seen_keys and row.is_active:
            row.is_active = False
            row.synced_at = now
            deactivated_count += 1

    db.commit()
    return {
        "source_url": WINDSCREEN2U_URL,
        "parsed_count": len(parsed_rows),
        "inserted_count": inserted_count,
        "updated_count": updated_count,
        "deactivated_count": deactivated_count,
        "synced_at": now.isoformat(),
    }


def get_windscreen_catalog_status(db: Session) -> dict[str, Any]:
    """Strictly read-only status report for the Windscreen2U catalog table."""
    active_count = db.scalar(
        select(func.count(WindscreenPriceCatalog.id)).where(WindscreenPriceCatalog.is_active.is_(True))
    ) or 0
    brand_count = db.scalar(
        select(func.count(func.distinct(WindscreenPriceCatalog.brand_key))).where(WindscreenPriceCatalog.is_active.is_(True))
    ) or 0
    last_synced = db.scalar(
        select(func.max(WindscreenPriceCatalog.synced_at)).where(WindscreenPriceCatalog.is_active.is_(True))
    )
    return {
        "source_url": WINDSCREEN2U_URL,
        "active_count": int(active_count),
        "brand_count": int(brand_count),
        "last_synced_at": last_synced.isoformat() if last_synced else None,
    }


def lookup_windscreen_coverage_detailed(
    db: Session | None,
    *,
    brand: str | None,
    model: str | None,
    manufacture_year: int | str | None = None,
    vehicle_type: str | None = None,
) -> dict[str, Any]:
    """Deterministic Windscreen2U lookup returning either match details or an explicit non-match reason."""
    def _miss(reason: str) -> dict[str, Any]:
        return {
            "matched": False,
            "coverage_amount": None,
            "premium_amount": None,
            "matched_label": None,
            "matched_brand": None,
            "reason": reason,
        }

    if db is None:
        return _miss("Windscreen catalog database session is unavailable.")

    # Gate 1: Vehicle type exclusion
    if vehicle_type:
        vt_low = vehicle_type.strip().lower()
        if any(ex in vt_low for ex in _EXCLUDED_VEHICLE_TYPES):
            return _miss("Windscreen auto-calculation is not applicable for motorcycles or commercial vehicles.")

    raw_model = (model or "").strip()
    if not raw_model or raw_model.lower() in _GENERIC_MODEL_TOKENS:
        return _miss("Enter vehicle brand and model to calculate windscreen coverage.")

    # Gate 2: Resolve canonical brand
    brand_pair = canonicalize_windscreen_brand(brand)
    if brand_pair is None:
        from app.extraction.windscreen_scraper import _brand_from_row_prefix

        brand_pair = _brand_from_row_prefix(raw_model)
    if brand_pair is None:
        return _miss("Enter a valid vehicle brand and model to calculate windscreen coverage.")

    brand_name, brand_key = brand_pair
    brand_keys_to_query = _BRAND_QUERY_GROUPS.get(brand_key, (brand_key,))

    try:
        brand_rows = list(
            db.scalars(
                select(WindscreenPriceCatalog).where(
                    WindscreenPriceCatalog.is_active.is_(True),
                    WindscreenPriceCatalog.brand_key.in_(brand_keys_to_query),
                )
            ).all()
        )
    except Exception:
        return _miss("Windscreen catalog is currently unavailable.")

    if not brand_rows:
        return _miss(f"No Windscreen2U catalog entries found for brand '{brand_name}'.")

    # Gate 3: Strict model matching
    incoming_tokens, incoming_raw_low = _normalize_incoming_model(raw_model, brand_name)
    if not incoming_tokens:
        return _miss("Enter a specific vehicle model to calculate windscreen coverage.")

    scored_matches: list[tuple[int, WindscreenPriceCatalog]] = []
    for row in brand_rows:
        chassis_list = [str(c).lower() for c in (row.chassis_codes or []) if c]
        best_row_score: int | None = None
        for model_key in _extract_catalog_model_variants(row):
            sc = _matches_model_tokens(
                incoming_tokens,
                model_key,
                brand_key=row.brand_key,
                chassis_codes=chassis_list,
            )
            if sc is not None and (best_row_score is None or sc > best_row_score):
                best_row_score = sc
        if best_row_score is not None:
            scored_matches.append((best_row_score, row))

    if not scored_matches:
        return _miss(f"No exact Windscreen2U match for '{brand_name} {raw_model}' — enter amount manually.")

    max_score = max(sc for sc, _ in scored_matches)
    candidates = [row for sc, row in scored_matches if sc == max_score]

    # Gate 4: Year filtering
    year_int = _parse_year_int(manufacture_year)
    if year_int is not None:
        year_filtered = [
            row
            for row in candidates
            if (row.year_from is None or year_int >= row.year_from)
            and (row.year_to is None or year_int <= row.year_to)
        ]
        if not year_filtered:
            return _miss(f"No Windscreen2U entry for '{brand_name} {raw_model}' ({year_int}) — enter amount manually.")
        candidates = year_filtered

    # Gate 5: Explicit chassis / variant disambiguation (never guess!)
    if len(candidates) > 1:
        incoming_compact_tokens = {_compact_token(t) for t in incoming_tokens}
        chassis_matched = [
            row
            for row in candidates
            if any(_compact_token(str(code)) in incoming_compact_tokens for code in (row.chassis_codes or []))
        ]
        if chassis_matched and len(chassis_matched) < len(candidates):
            candidates = chassis_matched

    if len(candidates) > 1:
        explicit_tags: set[str] = set()
        for tag_name, pattern in _DISAMBIGUATION_TAG_PATTERNS:
            if pattern.search(incoming_raw_low):
                explicit_tags.add(tag_name)
        if explicit_tags:
            tag_matched = [
                row
                for row in candidates
                if any(tag in explicit_tags for tag in (row.variant_tags or []))
            ]
            if tag_matched and len(tag_matched) < len(candidates):
                candidates = tag_matched

    # Gate 6: Unambiguity & No-Range Gate
    if not candidates:
        return _miss(f"No exact Windscreen2U match for '{brand_name} {raw_model}' — enter amount manually.")
    if any(bool(row.is_range) for row in candidates):
        return _miss(f"Catalog lists a price range for '{candidates[0].raw_model_label}' — enter exact amount manually.")

    distinct_amounts = {q2(to_decimal(row.coverage_min, ZERO)) for row in candidates}
    if len(distinct_amounts) != 1:
        labels_preview = ", ".join(row.raw_model_label for row in candidates[:3])
        if len(candidates) > 3:
            labels_preview += f" (+{len(candidates) - 3} more)"
        return _miss(f"Multiple variants found ({labels_preview}) — specify variant or enter amount manually.")

    cov_amt = next(iter(distinct_amounts))
    if cov_amt <= ZERO:
        return _miss(f"No valid windscreen coverage price found for '{candidates[0].raw_model_label}'.")

    prem_amt = q2(cov_amt * Decimal("0.15"))
    return {
        "matched": True,
        "coverage_amount": cov_amt,
        "premium_amount": prem_amt,
        "matched_label": candidates[0].raw_model_label,
        "matched_brand": candidates[0].brand,
        "reason": None,
    }


def lookup_windscreen_coverage(
    db: Session | None,
    *,
    brand: str | None,
    model: str | None,
    manufacture_year: int | str | None = None,
    vehicle_type: str | None = None,
) -> WindscreenLookupResult | None:
    """Strictly deterministic Windscreen2U lookup.

    Zero-fallback contract:
    - Returns None if vehicle_type is motorcycle/lorry/heavy commercial.
    - Returns None if brand/model is missing or generic.
    - Returns None if matched row is a range (e.g. 1000-2000).
    - Returns None if multiple candidates remain with different prices (ambiguous year/variant).
    """
    res = lookup_windscreen_coverage_detailed(
        db,
        brand=brand,
        model=model,
        manufacture_year=manufacture_year,
        vehicle_type=vehicle_type,
    )
    if not res["matched"] or res["coverage_amount"] is None or res["premium_amount"] is None:
        return None
    return WindscreenLookupResult(
        coverage_amount=res["coverage_amount"],
        premium_amount=res["premium_amount"],
        matched_label=res["matched_label"] or "",
        matched_brand=res["matched_brand"] or "",
    )


_WS_DRAFT_NEG_RE = re.compile(
    r"\b(?:not\s+covered|not\s+included|tidak\s+termasuk|tiada\s+perlindungan|excluded|excluding|without|no\s+windscreen)\b",
    re.IGNORECASE,
)


def _draft_mentions_windscreen_without_amount(
    db: Session | None,
    draft: Any,
    fields: dict[str, Any],
    extras_list: list | None,
    selections: list | None,
) -> bool:
    """Return True ONLY when the draft/quotation actively mentions windscreen without a detected amount (Case A)."""
    # 1. Inspect selections if provided or queryable
    sel_list = list(selections) if selections is not None else []
    if selections is None and db is not None and hasattr(db, "scalars") and getattr(draft, "id", None):
        try:
            from app.models.tables import DraftBenefitSelection

            sel_list = list(
                db.scalars(
                    select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id)
                ).all()
            )
        except Exception:
            sel_list = []

    ws_concept_ids: set[str] = set()
    if sel_list and db is not None and hasattr(db, "scalars"):
        cids = {getattr(s, "concept_id", None) for s in sel_list if getattr(s, "concept_id", None)}
        if cids:
            try:
                from app.models.tables import BenefitConcept

                for c in db.scalars(select(BenefitConcept).where(BenefitConcept.id.in_(list(cids)))).all():
                    ck = str(getattr(c, "concept_key", "") or "").lower()
                    cl = str(getattr(c, "label", "") or "").lower()
                    if any(w in f"{ck} {cl}" for w in ("windscreen", "w/screen", "cermin")):
                        ws_concept_ids.add(str(c.id))
            except Exception:
                pass

    has_removed_ws = False
    for sel in sel_list:
        s_blob = f"{getattr(sel, 'selection_key', '') or ''} {getattr(sel, 'label_override', '') or ''}".lower()
        is_ws_sel = (
            str(getattr(sel, "concept_id", "") or "") in ws_concept_ids
            or any(w in s_blob for w in ("windscreen", "w/screen", "cermin"))
        )
        if not is_ws_sel:
            continue
        state = str(getattr(sel, "state", "") or "").lower()
        if state == "current":
            tv = getattr(sel, "typed_value_override", None)
            if isinstance(tv, dict) and (
                tv.get("hide_limit") is True
                or tv.get("hideCoverage") is True
                or ("display_text" in tv and str(tv.get("display_text") or "").strip() == "" and tv.get("value") in (None, ""))
            ):
                continue
            return True
        if state == "removed":
            has_removed_ws = True

    if has_removed_ws:
        return False

    # 2. Inspect extracted extras lines
    for ex in extras_list or ():
        if not isinstance(ex, dict):
            continue
        ck = str(ex.get("concept_key") or "").lower()
        lbl = f"{ex.get('label') or ''} {ex.get('raw_text') or ''}".lower()
        if ck == "windscreen" or any(w in lbl for w in ("windscreen", "w/screen", "cermin")):
            if _WS_DRAFT_NEG_RE.search(lbl):
                continue
            return True

    # 3. Inspect scalar draft fields for non-numeric positive indicators (e.g. "Included" / "Yes")
    for k in ("windscreen_sum_insured", "windscreen_coverage", "windscreen"):
        raw = _field_val(fields.get(k))
        if raw is None or isinstance(raw, bool):
            continue
        s_raw = str(raw).strip()
        if not s_raw or _WS_DRAFT_NEG_RE.search(s_raw):
            continue
        if s_raw.lower() in {"included", "yes", "true", "covered", "1"}:
            return True

    return False


def resolve_draft_windscreen_context(
    db: Session | None,
    draft: Any,
    extras_list: list | None = None,
    *,
    selections: list | None = None,
    session_obj: Any = None,
) -> tuple[dict[str, Decimal], dict[str, Any]]:
    """Build evaluation context and Windscreen2U provenance metadata for a quotation draft."""
    from app.models.tables import InsuranceTenure, Session as QuotationSession, TrackedVehicle
    from app.services.formula_evaluator import extract_evaluation_context

    fields = (getattr(draft, "fields", None) or {}) if draft is not None else {}
    base_ctx = extract_evaluation_context(fields, extras_list)
    existing_ws = base_ctx.get("windscreen_sum_insured")
    if existing_ws is not None and to_decimal(existing_ws, ZERO) > ZERO:
        ws_dec = q2(to_decimal(existing_ws, ZERO))
        return base_ctx, {
            "source": "detected",
            "coverage_amount": ws_dec,
            "premium_amount": q2(ws_dec * Decimal("0.15")),
            "matched_label": None,
        }

    # Strict Case A gate: NEVER auto-calculate when the quotation/draft does not mention windscreen
    if not _draft_mentions_windscreen_without_amount(db, draft, fields, extras_list, selections):
        return base_ctx, {"source": None}

    tracked_vehicle = None
    tenure = None
    if db is not None and hasattr(db, "scalar") and draft is not None:
        sess = session_obj
        if sess is None and getattr(draft, "id", None):
            try:
                sess = db.scalar(select(QuotationSession).where(QuotationSession.draft_id == draft.id))
            except Exception:
                sess = None
        if sess is not None:
            tracked_vehicle = getattr(sess, "tracked_vehicle", None)
            if tracked_vehicle is None and getattr(sess, "tracked_vehicle_id", None):
                try:
                    tracked_vehicle = db.get(TrackedVehicle, sess.tracked_vehicle_id)
                except Exception:
                    tracked_vehicle = None
            tenure = getattr(sess, "tenure", None)
            if tenure is None and getattr(sess, "tenure_id", None):
                try:
                    tenure = db.get(InsuranceTenure, sess.tenure_id)
                except Exception:
                    tenure = None

    brand, model, year_int, vtype = extract_vehicle_identity_for_windscreen(
        fields,
        tracked_vehicle=tracked_vehicle,
        tenure=tenure,
        product=getattr(draft, "product", None),
    )
    ws_match = lookup_windscreen_coverage(
        db,
        brand=brand,
        model=model,
        manufacture_year=year_int,
        vehicle_type=vtype,
    )
    if ws_match is None:
        return base_ctx, {"source": None}

    eval_ctx = extract_evaluation_context(
        fields,
        extras_list,
        auto_windscreen_amount=ws_match.coverage_amount,
    )
    return eval_ctx, {
        "source": "auto_calc",
        "coverage_amount": ws_match.coverage_amount,
        "premium_amount": ws_match.premium_amount,
        "matched_label": ws_match.matched_label,
    }

