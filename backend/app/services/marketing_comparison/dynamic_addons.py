"""DB-driven per-insurer conditional add-on definitions, catalog loader, extraction, and sync helpers."""

from __future__ import annotations

import re
from typing import Any, Sequence

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.tables import (
    BenefitCatalog,
    BenefitCatalogRevision,
    BenefitConcept,
    BenefitProfile,
    CatalogOffering,
    CompanyBenefitConfig,
    DraftBenefitSelection,
)
from app.services.company_benefit_bundle_service import load_active_company_bundles

DYNAMIC_ADDON_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "key": "ehailing",
        "label": "E-Hailing",
        "peril_tag": "E-HAILING",
        "concept_keys": ("ehailing", "e-hailing", "e-hailing-extension", "private-hire-car-e-hailing"),
        "default_title": "Private Hire Car (E-Hailing)",
        "positive_re": re.compile(
            r"\b(?:e[\s\-]?hailing|ehailing|private\s+hire\s+car(?:\s*\(?\s*e[\s\-]?hailing\)?)?)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "srcc",
        "label": "Strike & Riot",
        "peril_tag": "SRCC",
        "concept_keys": ("strike-riot-civil-commotion", "srcc"),
        "default_title": "Strike, Riot & Civil Commotion (SRCC)",
        "positive_re": re.compile(
            r"\b(?:strike[\s,/&-]*riot|civil\s+commotion|srcc)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
        "endorsement_codes": ("25", "101"),
    },
    {
        "key": "child_seat",
        "label": "Child Safety",
        "peril_tag": "CHILD SEAT",
        "concept_keys": ("child-car-seat", "child-seat", "child-safety-seat"),
        "default_title": "Child Car Seat Cover",
        "positive_re": re.compile(
            r"\b(?:child\s+(?:car\s+)?safety\s+seat|child\s+car\s+seat|child\s+restraint)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "respray",
        "label": "Full Respray",
        "peril_tag": "RESPRAY",
        "concept_keys": ("repaint-spray-paint", "full-respray", "spray-paint", "respray"),
        "default_title": "Full Respray / Paintwork",
        "positive_re": re.compile(
            r"\b(?:full\s+respray|respray|spray\s+paint(?:ing)?|repaint(?:ing)?)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "ev_battery",
        "label": "EV Battery",
        "peril_tag": "EV BATTERY",
        "concept_keys": ("ev-battery-depletion-towing", "ev-battery", "battery-coverage"),
        "default_title": "EV Battery Protection",
        "positive_re": re.compile(
            r"\b(?:ev\s+battery|battery\s+depletion|traction\s+battery|out\s+of\s+charge)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "ev_other",
        "label": "EV Protection",
        "peril_tag": "EV CHARGE",
        "concept_keys": (
            "ev-home-wall-charger",
            "ev-wall-charger",
            "ev-charger-liability",
            "ev-home-charger-liability",
            "ev-charging-cable",
            "ev-charging-bodily-injury",
            "ev-home-content-fire",
            "lonpac-ev-smart-pack",
        ),
        "default_title": "EV Wall Charger / Protection",
        "positive_re": re.compile(
            r"\b(?:ev\s+(?:home\s+)?wall\s+charger|wall\s+charger|charging\s+cable|charger\s+liability|ev\s+smart\s+pack)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "cart",
        "label": "CART",
        "peril_tag": "CART",
        "concept_keys": (
            "repair-allowance",
            "cart",
            "compensation-for-assessed-repair-time",
            "loss-of-use",
        ),
        "default_title": "Compensation for Assessed Repair Time (CART)",
        "positive_re": re.compile(
            r"\b(?:compensation\s+for\s+assessed\s+repair\s+time|assessed\s+repair\s+time|cart|loss\s+of\s+use)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
        "endorsement_codes": ("112",),
    },
    {
        "key": "key_care",
        "label": "Key Care",
        "peril_tag": "KEY CARE",
        "concept_keys": ("key-replacement", "key-care", "key_care", "key-care-replacement"),
        "default_title": "Key Care Replacement",
        "positive_re": re.compile(
            r"\b(?:key\s+care|key\s+replacement|replacement\s+of\s+key|smart\s+key\s+(?:care|cover|replacement))\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "accessories",
        "label": "Vehicle Accessories",
        "peril_tag": "ACCESSORIES",
        "concept_keys": ("vehicle-accessories", "accessories", "non-factory-accessories"),
        "default_title": "Vehicle Accessories Cover",
        "positive_re": re.compile(
            r"\b(?:vehicle\s+accessories|non[\s\-]?standard\s+accessories|accessories\s+cover(?:age)?|additional\s+accessories)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
    {
        "key": "telematics",
        "label": "Drive-Less Save-More",
        "peril_tag": "TELEMATICS",
        "concept_keys": ("payd-telematics", "telematics", "drive-less-save-more", "pay-as-you-drive"),
        "default_title": "Drive-Less Save-More (Telematics)",
        "positive_re": re.compile(
            r"\b(?:drive[\s\-]+less\s+save[\s\-]+more|pay\s+as\s+you\s+drive|payd\s+telematics|mileage[\s\-]+based\s+discount)\b",
            re.IGNORECASE,
        ),
        "negative_re": re.compile(
            r"\b(?:does\s+not\s+cover|not\s+covered|not\s+included|tidak\s+termasuk|tiada|exclud(?:ing|ed)|without)\b",
            re.IGNORECASE,
        ),
    },
)

DYNAMIC_ADDON_BY_KEY: dict[str, dict[str, Any]] = {d["key"]: d for d in DYNAMIC_ADDON_DEFINITIONS}

CORE_EXCLUDED_CONCEPT_KEYS: frozenset[str] = frozenset(
    {
        "windscreen",
        "windscreen-protection",
        "windscreen-coverage",
        "windscreen_coverage",
        "towing",
        "emergency-towing",
        "towing-assistance",
        "unlimited-towing",
        "towing-upgrade",
        "special-perils",
        "special_perils",
        "flood",
        "flood-special-perils",
        "legal-liability-to-passengers",
        "llp",
        "lltp",
        "legal-liability-of-passengers",
        "llop",
        "llna",
        "betterment",
        "waiver-of-betterment",
        "waiver-betterment",
        "betterment-protection",
        "betterment-waiver",
        # Redundant, common, standard, PA/bundle, NCD relief, pillion, commercial & minor allowances
        "agreed-value-market-value",
        "agreed-value",
        "all-drivers",
        "cashback-no-claim",
        "legal-costs-defense",
        "accidental-death",
        "personal-accident",
        "smart-driver-pa",
        "motor-pa-plus",
        "oto-360",
        "private-car-365",
        "driver-passenger-protector",
        "takaful-cash-care-pa",
        "motorshield-bundle",
        "sompo-motor-nhancer",
        "auto-buddy-malaysia",
        "motor-easy",
        "commercial-driver-crew-pa",
        "ncd-relief",
        "legal-liability-to-pillion",
        "own-damage",
        "third-party-bi",
        "third-party-property",
        "repair-workmanship-warranty",
        "natural-falling-objects",
        "document-replacement",
    }
)

_CONCEPT_KEY_TO_LEGACY_KEY: dict[str, str] = {}
for _defn in DYNAMIC_ADDON_DEFINITIONS:
    _CONCEPT_KEY_TO_LEGACY_KEY[_defn["key"]] = _defn["key"]
    for _ck in _defn["concept_keys"]:
        _CONCEPT_KEY_TO_LEGACY_KEY[_ck.lower()] = _defn["key"]

_LEGACY_KEY_ALIASES: dict[str, str] = {
    **_CONCEPT_KEY_TO_LEGACY_KEY,
    "strike_riot": "srcc",
    "e_hailing": "ehailing",
    "e_hailing_extension": "ehailing",
    "child-safety": "child_seat",
    "child_safety": "child_seat",
    "full_respray": "respray",
    "ev_charge": "ev_other",
    "ev-charge": "ev_other",
    "repair_allowance": "cart",
    "key-care": "key_care",
    "key_replacement": "key_care",
    "vehicle_accessories": "accessories",
    "payd_telematics": "telematics",
}

_VALID_ADDON_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_\-:]{0,80}$")


def normalize_addon_key(raw_key: str | None) -> str:
    """Normalize a concept key, legacy key, or custom key into canonical comparison addon key."""
    s = str(raw_key or "").strip().lower()
    if not s:
        return ""
    if s in _LEGACY_KEY_ALIASES:
        return _LEGACY_KEY_ALIASES[s]
    if s.startswith("custom:"):
        slug = re.sub(r"[^a-z0-9_\-]+", "-", s[7:]).strip("-_")
        return f"custom:{slug[:70]}" if slug else ""
    s = re.sub(r"\s+", "-", s)
    return s[:80]


def slugify_custom_addon_key(label: str) -> str:
    """Build deterministic 'custom:<slug>' key from a human add-on label."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(label or "").strip().lower()).strip("-")
    if not slug:
        slug = "addon"
    return f"custom:{slug[:64]}"


def normalize_dynamic_addon_flag(val: Any) -> str:
    """Normalize arbitrary truthy/string flags into strictly 'Yes' or 'No'."""
    if val is None or isinstance(val, bool):
        return "Yes" if bool(val) else "No"
    s = str(val).strip().lower()
    if s in {"yes", "true", "included", "1", "y", "on"}:
        return "Yes"
    if s in {"no", "false", "not included", "not covered", "excluded", "none", "nil", "0", "-", ""}:
        return "No"
    return "Yes"


def is_allowed_comparison_addon_key(raw_key: str | None, *, allow_custom: bool = True) -> bool:
    """Return True iff raw_key resolves to one of the approved unique add-ons or an explicit custom:* key."""
    clean_k = normalize_addon_key(raw_key)
    if not clean_k or not _VALID_ADDON_KEY_RE.match(clean_k):
        return False
    if clean_k in CORE_EXCLUDED_CONCEPT_KEYS:
        return False
    if clean_k.startswith("custom:"):
        return allow_custom
    return clean_k in DYNAMIC_ADDON_BY_KEY


def sanitize_extra_addons_map(
    raw: Any,
    *,
    allowed_keys: set[str] | None = None,
    allow_custom: bool = True,
) -> dict[str, str]:
    """Normalize add-on keys & values to 'Yes' | 'No', strictly enforcing the unique add-on allowlist."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        if v is None:
            continue
        clean_k = normalize_addon_key(str(k or ""))
        if not is_allowed_comparison_addon_key(clean_k, allow_custom=allow_custom):
            continue
        is_custom = clean_k.startswith("custom:")
        if allowed_keys is not None and not is_custom and clean_k not in allowed_keys:
            continue
        out[clean_k] = normalize_dynamic_addon_flag(v)
    return out


def addon_concept_keys_for_key(addon_key: str) -> tuple[str, ...]:
    """Return candidate BenefitConcept.concept_key values matching an addon key."""
    norm = normalize_addon_key(addon_key)
    if norm in DYNAMIC_ADDON_BY_KEY:
        return tuple(DYNAMIC_ADDON_BY_KEY[norm]["concept_keys"])
    if norm.startswith("custom:"):
        return ()
    variants = [norm]
    if "_" in norm:
        variants.append(norm.replace("_", "-"))
    if "-" in norm:
        variants.append(norm.replace("-", "_"))
    return tuple(dict.fromkeys(variants))


def addon_peril_tag_for_key(addon_key: str, label: str | None = None) -> str:
    norm = normalize_addon_key(addon_key)
    if norm in DYNAMIC_ADDON_BY_KEY:
        return str(DYNAMIC_ADDON_BY_KEY[norm]["peril_tag"])
    base = (label or norm.replace("custom:", "")).strip()
    return re.sub(r"[^A-Z0-9\s&/\-]+", "", base.upper()).strip()[:40] or norm.upper()


def _line_has_positive_addon(text: str, defn: dict[str, Any]) -> bool:
    if not text:
        return False
    pos_re: re.Pattern[str] = defn["positive_re"]
    neg_re: re.Pattern[str] = defn["negative_re"]
    for line in text.splitlines():
        if not pos_re.search(line):
            continue
        if neg_re.search(line):
            continue
        return True
    return False


def _extract_tier_towing_effect(tier: Any, concepts_by_id: dict[str, BenefitConcept]) -> str | None:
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


def _is_core_selection_key(skey: str | None) -> bool:
    s = (skey or "").strip().lower()
    if not s:
        return False
    return any(
        tok in s
        for tok in (
            "windscreen",
            "towing",
            "special-perils",
            "special_perils",
            "legal-liability-to-passengers",
            "legal-liability-of-passengers",
            "betterment",
        )
    )


def load_company_addon_and_bundle_catalogs_batch(
    db: Session | None,
    company_ids: Sequence[str | None],
    *,
    catalog_revision_ids: Sequence[str | None] | None = None,
    profile_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Batch-load per-insurer optional catalog offerings and DB bundle tiers with zero N+1."""
    clean_cids = sorted({str(c) for c in (company_ids or ()) if c})
    if db is None or not clean_cids:
        return {}

    active_prof_id = profile_id
    if active_prof_id is None:
        try:
            active_prof_id = db.scalars(select(BenefitProfile.id).where(BenefitProfile.is_active.is_(True))).first()
        except Exception:
            active_prof_id = None

    # 1. Disabled concept configs per company under active profile
    disabled_by_company: dict[str, set[str]] = {cid: set() for cid in clean_cids}
    try:
        cfg_stmt = select(CompanyBenefitConfig).where(
            CompanyBenefitConfig.company_id.in_(clean_cids),
            CompanyBenefitConfig.is_enabled.is_(False),
        )
        if active_prof_id:
            cfg_stmt = cfg_stmt.where(
                or_(CompanyBenefitConfig.profile_id == active_prof_id, CompanyBenefitConfig.profile_id.is_(None))
            )
        else:
            cfg_stmt = cfg_stmt.where(CompanyBenefitConfig.profile_id.is_(None))
        for cfg in db.scalars(cfg_stmt).all():
            if cfg.company_id and cfg.concept_id:
                disabled_by_company.setdefault(str(cfg.company_id), set()).add(str(cfg.concept_id))
    except Exception:
        pass

    # 2. Active bundles + tiers + effects per company
    bundles_by_company: dict[str, list[Any]] = {}
    bundle_concept_ids_by_company: dict[str, set[str]] = {cid: set() for cid in clean_cids}
    effect_concept_ids: set[str] = set()
    for cid in clean_cids:
        b_list = load_active_company_bundles(db, cid, profile_id=active_prof_id)
        bundles_by_company[cid] = b_list
        for b in b_list:
            if getattr(b, "primary_concept_id", None):
                bundle_concept_ids_by_company[cid].add(str(b.primary_concept_id))
            for tcid in getattr(b, "trigger_concept_ids", None) or []:
                if tcid:
                    bundle_concept_ids_by_company[cid].add(str(tcid))
            for t in getattr(b, "tiers", None) or []:
                for eff in getattr(t, "effects", None) or []:
                    if getattr(eff, "target_concept_id", None):
                        effect_concept_ids.add(str(eff.target_concept_id))

    # 3. Published BenefitCatalogs -> latest published BenefitCatalogRevision per catalog (+ explicit draft revisions)
    catalogs = list(
        db.scalars(
            select(BenefitCatalog).where(
                BenefitCatalog.company_id.in_(clean_cids),
                BenefitCatalog.status != "retired",
            )
        ).all()
    )
    cat_by_id = {c.id: c for c in catalogs}
    explicit_rev_ids = {str(r) for r in (catalog_revision_ids or ()) if r}

    revs_by_cat: dict[str, BenefitCatalogRevision] = {}
    if cat_by_id:
        rev_rows = list(
            db.scalars(
                select(BenefitCatalogRevision).where(
                    BenefitCatalogRevision.catalog_id.in_(list(cat_by_id.keys())),
                    BenefitCatalogRevision.state == "published",
                )
            ).all()
        )
        for r in rev_rows:
            prev = revs_by_cat.get(r.catalog_id)
            if prev is None or int(r.revision_number or 0) > int(prev.revision_number or 0):
                revs_by_cat[r.catalog_id] = r

    rev_to_company: dict[str, str] = {}
    for cat_id, rev in revs_by_cat.items():
        cat = cat_by_id.get(cat_id)
        if cat and cat.company_id:
            rev_to_company[rev.id] = str(cat.company_id)

    if explicit_rev_ids:
        missing_revs = [rid for rid in explicit_rev_ids if rid not in rev_to_company]
        if missing_revs:
            for r in db.scalars(select(BenefitCatalogRevision).where(BenefitCatalogRevision.id.in_(missing_revs))).all():
                cat = cat_by_id.get(r.catalog_id) or db.get(BenefitCatalog, r.catalog_id)
                if cat and cat.company_id and str(cat.company_id) in disabled_by_company:
                    rev_to_company[r.id] = str(cat.company_id)

    all_rev_ids = sorted(rev_to_company.keys())
    offerings_by_rev: dict[str, list[CatalogOffering]] = {}
    offering_concept_ids: set[str] = set(effect_concept_ids)
    if all_rev_ids:
        off_rows = list(
            db.scalars(
                select(CatalogOffering).where(
                    CatalogOffering.catalog_revision_id.in_(all_rev_ids),
                    CatalogOffering.status.in_(("active", "compatibility")),
                )
            ).all()
        )
        for off in off_rows:
            offerings_by_rev.setdefault(off.catalog_revision_id, []).append(off)
            if off.concept_id:
                offering_concept_ids.add(str(off.concept_id))

    concepts_by_id: dict[str, BenefitConcept] = {}
    if offering_concept_ids:
        for c in db.scalars(
            select(BenefitConcept).where(BenefitConcept.id.in_(list(offering_concept_ids)))
        ).all():
            concepts_by_id[str(c.id)] = c

    out: dict[str, dict[str, Any]] = {}
    for cid in clean_cids:
        company_rev_ids = [rid for rid, r_cid in rev_to_company.items() if r_cid == cid]
        has_pub = bool(company_rev_ids)
        disabled_cids = disabled_by_company.get(cid, set())
        b_cids = bundle_concept_ids_by_company.get(cid, set())
        offered_items: dict[str, dict[str, Any]] = {}

        for rid in company_rev_ids:
            for off in sorted(
                offerings_by_rev.get(rid, []),
                key=lambda x: (int(getattr(x, "sort_order", 0) or 0), str(getattr(x, "offering_key", "") or "")),
            ):
                concept = concepts_by_id.get(str(off.concept_id)) if off.concept_id else None
                if not concept or str(getattr(concept, "status", "active") or "active") != "active":
                    continue
                if str(concept.id) in disabled_cids or str(concept.id) in b_cids:
                    continue
                raw_ck = (concept.concept_key or "").strip().lower()
                norm_k = normalize_addon_key(raw_ck)
                if not norm_k or norm_k in CORE_EXCLUDED_CONCEPT_KEYS or norm_k not in DYNAMIC_ADDON_BY_KEY:
                    continue
                if norm_k not in offered_items:
                    lbl = (
                        (DYNAMIC_ADDON_BY_KEY[norm_k]["label"] if norm_k in DYNAMIC_ADDON_BY_KEY else None)
                        or (off.label_override or "").strip()
                        or (concept.label or "").strip()
                        or norm_k
                    )
                    phrases = list(
                        dict.fromkeys(
                            p
                            for p in (
                                (off.label_override or "").strip(),
                                (concept.label or "").strip(),
                                *(getattr(off, "source_aliases", None) or []),
                                *(getattr(concept, "match_dataset", None) or []),
                            )
                            if isinstance(p, str) and p.strip()
                        )
                    )
                    offered_items[norm_k] = {
                        "key": norm_k,
                        "label": lbl,
                        "concept_id": str(concept.id),
                        "concept_key": raw_ck,
                        "peril_tag": addon_peril_tag_for_key(norm_k, lbl),
                        "match_phrases": phrases,
                        "sort_order": int(getattr(concept, "sort_order", 0) or getattr(off, "sort_order", 0) or 0),
                    }

        serialized_bundles: list[dict[str, Any]] = []
        for b in bundles_by_company.get(cid, []):
            tiers_out: list[dict[str, Any]] = []
            for t in sorted(
                list(getattr(b, "tiers", None) or []),
                key=lambda x: (int(getattr(x, "sort_order", 0) or 0), str(getattr(x, "tier_key", "") or "")),
            ):
                tiers_out.append(
                    {
                        "tier_id": str(t.id),
                        "tier_key": str(t.tier_key),
                        "label": str(t.label),
                        "display_title": getattr(t, "display_title", None),
                        "towing_effect": _extract_tier_towing_effect(t, concepts_by_id),
                    }
                )
            serialized_bundles.append(
                {
                    "bundle_id": str(b.id),
                    "bundle_key": str(b.bundle_key),
                    "name": str(b.name),
                    "has_plan_tiers": bool(getattr(b, "has_plan_tiers", False)),
                    "tiers": tiers_out,
                }
            )

        out[cid] = {
            "has_published_catalog": has_pub,
            "offered_keys": set(offered_items.keys()),
            "offered_items": offered_items,
            "bundle_concept_ids": b_cids,
            "bundles": serialized_bundles,
        }
    return out


def load_company_addon_and_bundle_catalog(
    db: Session | None,
    company_id: str | None,
    *,
    catalog_revision_id: str | None = None,
    profile_id: str | None = None,
) -> dict[str, Any]:
    if not company_id or db is None:
        return {
            "has_published_catalog": False,
            "offered_keys": set(),
            "offered_items": {},
            "bundle_concept_ids": set(),
            "bundles": [],
        }
    res = load_company_addon_and_bundle_catalogs_batch(
        db,
        [company_id],
        catalog_revision_ids=[catalog_revision_id] if catalog_revision_id else None,
        profile_id=profile_id,
    )
    return res.get(
        str(company_id),
        {
            "has_published_catalog": False,
            "offered_keys": set(),
            "offered_items": {},
            "bundle_concept_ids": set(),
            "bundles": [],
        },
    )


def extract_dynamic_addons_with_meta(
    *,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, Any],
    disabled_domains: set[str],
    ext_lines: list[Any],
    combined_text: str,
    end_tokens: set[str],
    draft_fields: dict[str, Any],
    offered_keys: set[str] | None = None,
    offered_items: dict[str, dict[str, Any]] | None = None,
    bundle_concept_ids: set[str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Detect conditional & catalog optional add-ons without cross-insurer or statutory false positives."""
    result: dict[str, str] = {}
    custom_defs: dict[str, str] = {}
    field_map = draft_fields.get("extra_addons")
    manual_overrides_map = (
        field_map.get("value")
        if isinstance(field_map, dict) and isinstance(field_map.get("value"), dict)
        else (field_map if isinstance(field_map, dict) else {})
    )
    is_manual_dict = isinstance(field_map, dict) and field_map.get("status") == "manual_override"

    manual_norm: dict[str, str] = {}
    if is_manual_dict and isinstance(manual_overrides_map, dict):
        for mk, mv in manual_overrides_map.items():
            if mv is None:
                continue
            nk = normalize_addon_key(str(mk))
            if is_allowed_comparison_addon_key(nk, allow_custom=True):
                manual_norm[nk] = normalize_dynamic_addon_flag(mv)

    # 1. Explicit manual overrides on draft_fields["extra_addons"]
    for mk, mv in manual_norm.items():
        if mv == "Yes":
            result[mk] = "Yes"

    b_cids = set(bundle_concept_ids or ())

    # 2. Active DraftBenefitSelections (Box 2 / optional / custom Box 2)
    for sel in selections:
        if getattr(sel, "state", None) != "current":
            continue
        if getattr(sel, "bundle_tier_id", None):
            continue
        cid = str(getattr(sel, "concept_id", "") or "")
        if cid and cid in b_cids:
            continue

        c = concepts_by_id.get(sel.concept_id) if getattr(sel, "concept_id", None) else None
        raw_ck = (getattr(c, "concept_key", "") or "").strip().lower()
        skey = (getattr(sel, "selection_key", "") or "").strip()
        skey_low = skey.lower()
        lbl = (getattr(sel, "label_override", "") or (getattr(c, "label", "") if c else "") or "").strip()
        ev = getattr(sel, "evidence_snapshot", None)
        ev_dict = ev if isinstance(ev, dict) else {}

        if raw_ck in CORE_EXCLUDED_CONCEPT_KEYS or _is_core_selection_key(skey_low):
            continue

        # Handle custom Box 2 selection (added in Review Workspace or Comparison)
        if getattr(sel, "item_kind", None) == "custom" and (
            getattr(sel, "cost_status", None) == "paid"
            or skey_low.startswith(("comparison:custom:", "custom:"))
            or bool(ev_dict.get("custom_addon_key"))
        ):
            # Check if it maps cleanly to a known legacy definition first
            matched_legacy = None
            for defn in DYNAMIC_ADDON_DEFINITIONS:
                if defn["key"] in skey_low or _line_has_positive_addon(lbl.lower(), defn):
                    matched_legacy = defn["key"]
                    break
            if matched_legacy and not ev_dict.get("custom_addon_key"):
                target_k = matched_legacy
            else:
                target_k = normalize_addon_key(str(ev_dict.get("custom_addon_key") or "")) or slugify_custom_addon_key(
                    lbl or skey
                )
                if target_k.startswith("custom:") and lbl:
                    custom_defs[target_k] = lbl
            if target_k not in disabled_domains and manual_norm.get(target_k) != "No":
                result[target_k] = "Yes"
            continue

        # Handle catalog selection
        norm_k = normalize_addon_key(raw_ck)
        if not norm_k or norm_k in CORE_EXCLUDED_CONCEPT_KEYS:
            # Try matching legacy definition from selection key / label
            for defn in DYNAMIC_ADDON_DEFINITIONS:
                c_keys = set(defn["concept_keys"])
                if any(ck in skey_low for ck in c_keys) or _line_has_positive_addon(lbl.lower(), defn):
                    norm_k = defn["key"]
                    break
        if not norm_k or norm_k in CORE_EXCLUDED_CONCEPT_KEYS or norm_k not in DYNAMIC_ADDON_BY_KEY:
            continue
        if norm_k in disabled_domains or manual_norm.get(norm_k) == "No":
            continue

        result[norm_k] = "Yes"

    # 3. Approved 10 unique add-on definitions on ext_lines / combined_text / endorsements (gated by offered_keys when catalog present)
    for defn in DYNAMIC_ADDON_DEFINITIONS:
        key = defn["key"]
        if key in result or key in disabled_domains or manual_norm.get(key) == "No":
            continue
        if offered_keys is not None and len(offered_keys) > 0 and key not in offered_keys:
            continue

        matched_line = False
        for el in ext_lines or []:
            lbl = f"{getattr(el, 'raw_label', '') or ''} {getattr(el, 'normalized_label', '') or ''}"
            if _line_has_positive_addon(lbl, defn):
                matched_line = True
                break
        if matched_line:
            result[key] = "Yes"
            continue
        if _line_has_positive_addon(combined_text, defn):
            result[key] = "Yes"
            continue
        ecodes = defn.get("endorsement_codes") or ()
        if ecodes and any(ec in end_tokens for ec in ecodes):
            result[key] = "Yes"

    return result, custom_defs


def extract_dynamic_addons(
    *,
    selections: list[DraftBenefitSelection],
    concepts_by_id: dict[str, Any],
    disabled_domains: set[str],
    ext_lines: list[Any],
    combined_text: str,
    end_tokens: set[str],
    draft_fields: dict[str, Any],
    offered_keys: set[str] | None = None,
    offered_items: dict[str, dict[str, Any]] | None = None,
    bundle_concept_ids: set[str] | None = None,
) -> dict[str, str]:
    """Detect conditional optional add-ons without false positives from statutory exclusions."""
    addons_map, _ = extract_dynamic_addons_with_meta(
        selections=selections,
        concepts_by_id=concepts_by_id,
        disabled_domains=disabled_domains,
        ext_lines=ext_lines,
        combined_text=combined_text,
        end_tokens=end_tokens,
        draft_fields=draft_fields,
        offered_keys=offered_keys,
        offered_items=offered_items,
        bundle_concept_ids=bundle_concept_ids,
    )
    return addons_map


def build_tenure_addon_catalog_payload(
    db: Session | None,
    tenure: Any,
    entry_dicts: Sequence[dict[str, Any]],
    covernote_policy: dict[str, Any] | None = None,
    *,
    company_names_by_id: dict[str, str] | None = None,
    custom_labels_hint: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build per-insurer catalogs, unified picker catalog, active bottom rows, and tenure config."""
    raw_cfg = getattr(tenure, "comparison_addon_config", None) if tenure is not None else None
    cfg = dict(raw_cfg) if isinstance(raw_cfg, dict) else {}
    pinned_keys = [
        normalize_addon_key(k)
        for k in (cfg.get("pinned_keys") or [])
        if is_allowed_comparison_addon_key(k, allow_custom=True)
    ]
    pinned_keys = list(dict.fromkeys(pinned_keys))
    hidden_keys = {
        normalize_addon_key(k)
        for k in (cfg.get("hidden_keys") or [])
        if is_allowed_comparison_addon_key(k, allow_custom=True)
    }
    show_bundle_row = bool(cfg.get("show_bundle_row", False))

    custom_addons_map: dict[str, str] = {}
    for item in cfg.get("custom_addons") or []:
        if isinstance(item, dict) and item.get("key") and item.get("label"):
            ck = normalize_addon_key(item["key"])
            if ck:
                custom_addons_map[ck] = str(item["label"]).strip()
    for ck, clbl in (custom_labels_hint or {}).items():
        nk = normalize_addon_key(ck)
        if nk and nk.startswith("custom:") and clbl and nk not in custom_addons_map:
            custom_addons_map[nk] = str(clbl).strip()

    # Gather company IDs & names across entries + covernote
    comp_ids: list[str] = []
    comp_names: dict[str, str] = dict(company_names_by_id or {})
    for ed in entry_dicts:
        cid = ed.get("company_id")
        if cid:
            cid_s = str(cid)
            if cid_s not in comp_ids:
                comp_ids.append(cid_s)
            if ed.get("company_name") and cid_s not in comp_names:
                comp_names[cid_s] = str(ed["company_name"])
    if covernote_policy and covernote_policy.get("company_id"):
        cn_cid = str(covernote_policy["company_id"])
        if cn_cid not in comp_ids:
            comp_ids.append(cn_cid)
        if covernote_policy.get("company_name") and cn_cid not in comp_names:
            comp_names[cn_cid] = str(covernote_policy["company_name"])

    batch_cats = load_company_addon_and_bundle_catalogs_batch(db, comp_ids)
    company_addon_catalogs: dict[str, dict[str, Any]] = {}
    catalog_by_key: dict[str, dict[str, Any]] = {}
    has_any_db_catalog = any(v.get("has_published_catalog") for v in batch_cats.values())

    for cid in comp_ids:
        cat_info = batch_cats.get(
            cid,
            {"has_published_catalog": False, "offered_keys": set(), "offered_items": {}, "bundles": []},
        )
        offered_sorted = sorted(cat_info.get("offered_keys") or set())
        company_addon_catalogs[cid] = {
            "has_published_catalog": bool(cat_info.get("has_published_catalog")),
            "offered_keys": offered_sorted,
            "bundles": list(cat_info.get("bundles") or []),
        }
        cname = comp_names.get(cid, "")
        for key, item in (cat_info.get("offered_items") or {}).items():
            existing = catalog_by_key.get(key)
            if existing is None:
                catalog_by_key[key] = {
                    "key": key,
                    "label": item["label"],
                    "concept_id": item.get("concept_id"),
                    "concept_key": item.get("concept_key"),
                    "is_custom": False,
                    "offered_company_ids": [cid],
                    "offered_company_names": [cname] if cname else [],
                    "source": "catalog",
                    "_sort": int(item.get("sort_order", 0) or 0),
                }
            else:
                if cid not in existing["offered_company_ids"]:
                    existing["offered_company_ids"].append(cid)
                if cname and cname not in existing["offered_company_names"]:
                    existing["offered_company_names"].append(cname)

    # Gather active unique/custom add-on keys across entries + covernote
    active_on_any: set[str] = set()
    for ed in entry_dicts:
        if ed.get("is_hidden"):
            continue
        for k, v in (ed.get("extra_addons") or {}).items():
            nk = normalize_addon_key(k)
            if is_allowed_comparison_addon_key(nk, allow_custom=True) and normalize_dynamic_addon_flag(v) == "Yes":
                active_on_any.add(nk)
    if covernote_policy:
        for k, v in (covernote_policy.get("extra_addons") or {}).items():
            nk = normalize_addon_key(k)
            if is_allowed_comparison_addon_key(nk, allow_custom=True) and normalize_dynamic_addon_flag(v) == "Yes":
                active_on_any.add(nk)

    if not has_any_db_catalog:
        for idx, d in enumerate(DYNAMIC_ADDON_DEFINITIONS):
            if d["key"] not in catalog_by_key:
                catalog_by_key[d["key"]] = {
                    "key": d["key"],
                    "label": d["label"],
                    "concept_id": None,
                    "concept_key": d["concept_keys"][0] if d["concept_keys"] else d["key"],
                    "is_custom": False,
                    "offered_company_ids": [],
                    "offered_company_names": [],
                    "source": "default",
                    "_sort": 100 + idx,
                }
    else:
        for idx, d in enumerate(DYNAMIC_ADDON_DEFINITIONS):
            if d["key"] not in catalog_by_key and (d["key"] in active_on_any or d["key"] in pinned_keys):
                catalog_by_key[d["key"]] = {
                    "key": d["key"],
                    "label": d["label"],
                    "concept_id": None,
                    "concept_key": d["concept_keys"][0] if d["concept_keys"] else d["key"],
                    "is_custom": False,
                    "offered_company_ids": [],
                    "offered_company_names": [],
                    "source": "legacy",
                    "_sort": 200 + idx,
                }

    # Add tenure-scoped custom add-ons
    for idx, (ck, clbl) in enumerate(custom_addons_map.items()):
        catalog_by_key[ck] = {
            "key": ck,
            "label": clbl,
            "concept_id": None,
            "concept_key": ck,
            "is_custom": True,
            "offered_company_ids": [],
            "offered_company_names": [],
            "source": "custom",
            "_sort": 500 + idx,
        }

    # Ensure any allowed unique/custom key active on an entry/covernote still has a catalog entry
    for ak in sorted(active_on_any | set(pinned_keys)):
        if not is_allowed_comparison_addon_key(ak, allow_custom=True):
            continue
        if ak and ak not in catalog_by_key:
            fallback_lbl = (
                DYNAMIC_ADDON_BY_KEY[ak]["label"]
                if ak in DYNAMIC_ADDON_BY_KEY
                else custom_addons_map.get(ak)
                or ak.replace("custom:", "").replace("_", " ").replace("-", " ").title()
            )
            catalog_by_key[ak] = {
                "key": ak,
                "label": fallback_lbl,
                "concept_id": None,
                "concept_key": ak,
                "is_custom": ak.startswith("custom:"),
                "offered_company_ids": [],
                "offered_company_names": [],
                "source": "custom" if ak.startswith("custom:") else "detected",
                "_sort": 600,
            }

    def_order = {d["key"]: idx for idx, d in enumerate(DYNAMIC_ADDON_DEFINITIONS)}
    catalog_list = sorted(
        catalog_by_key.values(),
        key=lambda item: (
            1 if item.get("is_custom") else 0,
            def_order.get(item["key"], 999),
            int(item.get("_sort", 0) or 0),
            item["label"].lower(),
        ),
    )
    dynamic_addon_catalog = [
        {k: v for k, v in item.items() if k != "_sort"}
        for item in catalog_list
    ]

    # Build ordered active_dynamic_addons: pinned_keys first (in order), then newly detected active keys
    ordered_active_keys: list[str] = []
    for pk in pinned_keys:
        if pk in catalog_by_key and pk not in hidden_keys and pk not in ordered_active_keys:
            ordered_active_keys.append(pk)
    # Preserve DYNAMIC_ADDON_DEFINITIONS order for legacy detected keys, then remaining catalog order
    for item in catalog_list:
        k = item["key"]
        if k in active_on_any and k not in hidden_keys and k not in ordered_active_keys:
            ordered_active_keys.append(k)

    active_dynamic_addons: list[dict[str, Any]] = []
    for ak in ordered_active_keys:
        meta = catalog_by_key.get(ak)
        if not meta:
            continue
        row: dict[str, Any] = {"key": ak, "label": meta["label"]}
        if meta.get("is_custom"):
            row["is_custom"] = True
        active_dynamic_addons.append(row)

    return {
        "active_dynamic_addons": active_dynamic_addons,
        "dynamic_addon_catalog": dynamic_addon_catalog,
        "company_addon_catalogs": company_addon_catalogs,
        "tenure_addon_config": {
            "pinned_keys": pinned_keys,
            "hidden_keys": sorted(hidden_keys),
            "custom_addons": [
                {"key": ck, "label": clbl} for ck, clbl in custom_addons_map.items()
            ],
            "show_bundle_row": bool(show_bundle_row),
        },
    }
