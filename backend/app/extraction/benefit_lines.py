"""Conservative extraction of evidence-bearing benefit source lines with scoped aliases and variant shaping."""

from __future__ import annotations

import hashlib
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.extraction.page_filter import is_pds_page_text, is_policy_wording_page_text
from app.services.bundle_plan_matcher import is_base_auto365_policy_label


CHECKED_PREFIXES = ("☑", "☒", "✓", "✔", "[x]", "[X]")
UNCHECKED_PREFIXES = ("☐", "□", "[ ]")
SELECTED_HEADINGS = (
    "selected optional covers",
    "selected benefits",
    "optional cover list",
    "optional covers list",
    "list of optional coverage",
    "list of optional covers",
    "optional covers selected",
    "benefits included",
    "extra coverage",
    "extra coverages",
    "additional coverage",
    "additional covers",
    "additional benefits",
    "additional policy",
    "endorsements",
    "policy endorsements",
    "schedule of benefits",
    "optional benefits",
    "extended benefits",
    "selected endorsement",
    "selected endorsements",
    "schedule of extra benefits",
    "endorsement",
)
AVAILABLE_HEADINGS = (
    "available optional covers",
    "optional covers available",
    "available add-ons",
    "available addons",
    "optional covers",
    "optional cover",
)
PDS_HEADINGS = ("product disclosure sheet", "policy wording", "terms and conditions")
GENERIC_HEADINGS = ("benefits", "optional covers", "add-ons", "addons", "know your coverage")
STOP_HEADINGS = (
    "contribution summary",
    "premium summary",
    "total payable",
    "contact us",
    "declaration",
    "takaful contribution",
    "contribution",
    "basic contribution",
    "gross contribution",
    "total contribution",
    "premium calculation",
    "calculation of premium",
    "calculation of contribution",
    "premium details",
    "breakdown of premium",
    "payment details",
    "schedule of payment",
    "payment method",
    "agent code",
    "quotation type",
    "important notice",
    "acceptance of any referred case",
    "head office",
    "customer contact centre",
    "customer contact center",
    "customer care",
    "branch & workshop",
    "kurnia one touch",
    "one touch",
    "mobile app",
    "www.",
)
NON_BENEFIT_PREFIXES = (
    "total optional cover",
    "total premium",
    "gross premium",
    "stamp duty",
    "service tax",
    "sst",
    "class of vehicle",
    "vehicle class",
    "private car ex goods",
    "private car",
    "commercial vehicle",
    "motorcycle",
    "kelas kenderaan",
    "cover type",
    "jenis perlindungan",
    "geographical area",
    "business/profession",
    "hire purchase",
    "period insurance",
    "sum insured",
    "excess amount",
    "excess",
    "trailer",
    "cubic capacity",
    "capacity",
    "year of manufacture",
    "year of make",
    "seating capacity",
    "engine no",
    "chassis no",
    "registration no",
    "vehicle no",
    "regn. card",
    "make & type",
    "make & model",
    "named driver",
    "insured name",
    "issued date",
    "valid until",
    "start date",
    "expiry date",
    "vehicle sum insured",
    "trailer sum insured",
    "quotation ref no",
    "ref no",
    "this quotation will expire",
    "endorsement attaching",
    "important notice",
    "cbc regulation",
    "road transport act",
    "motor vehicles",
    "private car protector quotation",
    "private car comprehensive quotation",
    "private car quotation",
    "basic contribution",
    "gross contribution",
    "total contribution",
    "takaful contribution",
    "additional coverage",
    "+ additional",
    "- ncd",
    "+ service tax",
    "+ stamp duty",
    "quotation type",
    "agent code",
    "acceptance of any",
    "total",
    "total payable",
    "basic premium",
    "takaful scheme",
    "insurance scheme",
    "scheme",
    "agreed value",
    "market value",
    "under-insurance",
    "clause",
    "you have to bear",
    "compulsory excess",
    "betterment will apply",
    "you're covered for",
    "the premium outlined",
    "jalan",
    "taman",
    "menara",
    "peti surat",
    "customer contact",
    "head office",
    "postal address",
    "website",
    "kurnia",
    "one touch",
    "branch & workshop",
    "s.o.s emergency",
    "s.o.s emergency",
    "instant claim notification",
    "akses",
    "ekses",
    "sum covered",
    "jumlah kecil",
    "jumlah perlindungan",
    "berkuatkuasa dari",
    "nil 0.00",
    "1st driver",
    "2nd driver",
    "driver's",
    "proposer declaration",
    "signature of proposer",
    "anti-theft devices",
    "type of certificate",
    "class : motor",
    "replacing cover note",
    "lam pek foong",
    "anda boleh mendapatkan",
    "by accepting this quotation",
    "i confirm that i have read",
    "i understand that it is my duty",
    "i agree that the information",
    "so may result in avoidance",
    "contract of insurance in accordance",
    "any authorised driver",
    "any authorized driver",
    "replacing cover note",
    "provisional (p) or learner (l)",
    "provisional (p)",
    "learner (l) driver",
    "unnamed driver",
)
NARRATIVE_PREFIXES = ("example:", "example ", "note:", "important:", "disclaimer :", "disclaimer:")
NARRATIVE_INDICATORS = (
    "will apply",
    "you are required",
    "you have to bear",
    "is the first amount",
    "in the course of",
    "you're covered for",
    "liabilities to third party",
    "due to accidental",
    "per round trip",
    "many more!",
    "age of vehicle is",
    "based upon information",
    "current policy has already",
    "compulsory excess",
    "ekses wajib",
    "driver's licence",
    "drivers licence",
    "unnamed driver",
    "named driver under 21",
)

PHONE_RE = re.compile(r"(?:\+?6?0\d{1,2}[-\s]?\d{3,4}[-\s]?\d{3,4}|\b\d{2,4}[-\s]\d{6,8}\b|\b03[-\s]?\d{4}[-\s]?\d{4}\b)")
EMAIL_RE = re.compile(r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b")
URL_RE = re.compile(r"\b(?:https?://|www\.)\S+\b|\b\S+\.com(?:\.my)?\b", re.IGNORECASE)
FORM_CODE_RE = re.compile(r"\b(?:\d+/PRN/PDS|PDS/|v-\d+\.\d+|\bver\b|version\s*\d+)\b", re.IGNORECASE)

ACCOUNTING_ROW_RE = re.compile(
    r"^(?:[\(\[\{]?[\+\-\*•~]?[\)\]\}]?\s*)?"
    r"(?:\d+(?:\.\d+)?%\s*(?:or\s*(?:rm|myr)?\s*[\d,]+(?:\.\d{2})?)?\s*)?"
    r"(?:basic\s+premium|premium\s+asas|gross\s+premium|premium\s+kasar|total\s+premium|jumlah\s+premium|"
    r"total\s+payable|jumlah\s+kena\s+bayar|takaful\s+contribution|caruman\s+takaful|gross\s+contribution|"
    r"basic\s+contribution|total\s+contribution|service\s+tax|cukai\s+perkhidmatan|sst|stamp\s+duty|duti\s+setem|"
    r"ncd(?:\s+entitlement)?|no\s+claim\s+discount|no\s+claim\s+bonus|commission|komisen|rebate|diskaun|discount|"
    r"policy\s+excess|compulsory\s+excess|excess\s+amount|excess\s+all\s+claims|excess)\b",
    re.IGNORECASE,
)

VEHICLE_SPEC_ROW_RE = re.compile(
    r"^(?:class\s+of\s+vehicle|vehicle\s+class|kelas\s+kenderaan|sum\s+insured(?:\s*\/\s*cover\s+type)?|"
    r"jumlah\s+diinsuranskan|agreed\s+value|market\s+value|manufacturing\s+year|year\s+of\s+manufacture|"
    r"tahun\s+dibuat|vehicle\s+make|make\s*&\s*model|engine\s+no|chassis\s+no|tonnage|seating\s+capacity|"
    r"cubic\s+capacity|capacity)\b|"
    r"^(?:rm\s*)?[\d,]+(?:\.\d{2})?\s*\/\s*(?:comprehensive|third\s+party|tpft|tpo)\b",
    re.IGNORECASE,
)

DISCLAIMER_AND_DISCLOSURE_RE = re.compile(
    r"^(?:as\s+an\s+illustration|for\s+this\s+motor\s+insurance\s+policy|disclaimer\b|disclaimer\s*:|"
    r"note\b|note\s*:|can\s+i\s+cancel|customer[’'\s]*s?\s*acknowledg|ensure\s+you\s+are\s+filling|"
    r"i\s+acknowledge\s+that|i\s+have\s+read\s+and\s+understood|other\s+customers\s+have\s+read|"
    r"what\s+is\s+commercial\s+vehicle|what\s+is\s+private\s+car|what\s+is\s+motorcycle|"
    r"important\s+information\s+you\s+should\s+know|name\s*:\s*date|"
    r"fire,\s*theft\s+or\s+accident|"
    r"your\s+liability\s+or\s+your\s+authorised\s+driver|"
    r"parties\s+for:\s*bodily\s+injury|"
    r"your\s+own\s+death\s+or\s+bodily\s+injury|"
    r"your\s+liability\s+against\s+claims\s+from\s+passengers)",
    re.IGNORECASE,
)

PURE_PERCENTAGE_OR_FEE_RE = re.compile(
    r"^\s*(?:[\+\-\*]?\s*)?\d+(?:\.\d+)?%\s*(?:or\s*(?:rm|myr)?\s*[\d,]+(?:\.\d{2})?)?\s*$",
    re.IGNORECASE,
)

_ACCOUNTING_NAMED_RIDER_RE = re.compile(
    r"^\s*(?:[•\-\*\+~☑☒✓✔☐□]|\[[xX ]\])?\s*"
    r"(?:basic|additional|extra)\s+(?:contribution|premium)\s*"
    r"\(([^()]{3,120})\)",
    re.IGNORECASE,
)
_NON_RIDER_PAREN_TOKENS = frozenset({
    "rm", "myr", "sst", "gst", "ncd", "ncb", "comprehensive", "motor",
    "third party", "tpft", "tpo", "vehicle", "private car", "commercial",
    "tariff", "basic", "gross", "total", "annual", "yearly", "foc", "included",
})
_PRIVATE_CAR_RIDER_RE = re.compile(
    r"\b(?:private\s*car\s*365|pc\s*365|pc365)\b"
    r"|\bprivate\s+car\s+(?:driver|passenger|takaful|protection|protector|pa)\b",
    re.IGNORECASE,
)


def has_named_rider_in_accounting_line(raw: str) -> bool:
    """True when an accounting-prefixed line names a rider in parens (e.g. 'Basic Contribution (TAKAFUL CASH CARE PA)')."""
    m = _ACCOUNTING_NAMED_RIDER_RE.match(raw or "")
    if not m:
        return False
    inner = re.sub(r"\s+", " ", m.group(1)).strip().lower()
    alpha_only = re.sub(r"[^a-z]+", " ", inner).strip()
    if len(alpha_only) < 3 or alpha_only in _NON_RIDER_PAREN_TOKENS:
        return False
    if re.fullmatch(r"(?:rm|myr)\s*[\d,.\s]+", inner, re.IGNORECASE):
        return False
    return True


def _is_explicit_rider_override(raw: str) -> bool:
    if has_named_rider_in_accounting_line(raw):
        return True
    norm = re.sub(r"\s+", " ", raw or "").lower()
    return bool(_PRIVATE_CAR_RIDER_RE.search(norm)) and not any(
        w in norm for w in ("quotation", "vehicle class", "private car ex goods", "what is")
    )


def is_spurious_benefit_line(raw: str) -> bool:
    """Strictly identify and reject non-benefit noise (contacts, taxes, disclaimers, vehicle specs, math formulas)."""
    if not raw or not raw.strip():
        return True
    s = raw.strip()
    if is_base_auto365_policy_label(s):
        return True
    norm = re.sub(r"\s+", " ", s).lower()
    norm = re.sub(r"[’‘`´\u2018\u2019\u201b\ufffd]", "'", norm)
    # Private Car 365 / Private Car Driver & Passenger Takaful / Basic Contribution (Rider) are genuine add-ons.
    if _is_explicit_rider_override(s):
        return False
    # Reject strings with no alphabetic letters or only currency/tariff codes (e.g. '15,000.00T', '750.00 + 1,049.35 +')
    cleaned_alpha = re.sub(r"\b(?:rm|myr|t|nt|st|ex)\b", "", norm, flags=re.IGNORECASE)
    cleaned_alpha = re.sub(r"\d(?:\.\d{1,2})?\s*[a-z]{1,2}\b", "", cleaned_alpha, flags=re.IGNORECASE)
    if not re.search(r"[a-z]{2,}", cleaned_alpha):
        return True
    if PHONE_RE.search(s):
        return True
    if EMAIL_RE.search(s):
        return True
    if URL_RE.search(s):
        return True
    if FORM_CODE_RE.search(s):
        return True
    if PURE_PERCENTAGE_OR_FEE_RE.match(s):
        return True
    if ACCOUNTING_ROW_RE.search(norm):
        return True
    if VEHICLE_SPEC_ROW_RE.search(norm):
        return True
    if DISCLAIMER_AND_DISCLOSURE_RE.search(norm):
        return True
    if norm.startswith(NON_BENEFIT_PREFIXES):
        return True
    if any(ind in norm for ind in ("ekses wajib", "compulsory excess", "provisional (p)", "learner (l)", "unnamed driver", "driver's licence", "drivers licence", "any authorised driver", "any authorized driver")):
        return True
    if "?" in s:
        return True
    return False


def is_pds_text(text: str, *, page_number: int | None = None) -> bool:
    """Check if document text or page belongs to a Product Disclosure Sheet (PDS) or Policy Wording."""
    return is_pds_page_text(text, page_number=page_number)


MONEY_RE = re.compile(
    r"(?:(?:RM|MYR)\s*(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{1,2}))?|(?<!\d)(\d{1,3}(?:,\d{3})*\.\d{2})(?!\d))",
    re.IGNORECASE,
)
PURE_AMOUNT_RE = re.compile(r"^[:\-•*+~]?\s*(?:RM|MYR)?\s*[\d,]+(?:\.\d{1,2})?\s*(?:[TtNn]{1,2}|%)?\s*$", re.IGNORECASE)
BENEFIT_KEYWORDS = (
    "cover", "benefit", "liability", "damage", "perils", "waiver", "towing", "rider",
    "protection", "windscreen", "passenger", "driver", "accident", "pillion", "cart",
    "allowance", "compensation", "breakage", "strike", "riot", "flood", "storm", "theft",
)


def _normalized(value: str) -> str:
    value = re.sub(r"^(?:☑|☒|✓|✔|☐|□|\[[xX ]\]|[•\-\*\+])\s*", "", value)
    value = re.sub(r"\s+", " ", value).strip(" :-;.").lower()
    # Normalize common abbreviations (handle 'LLP for Negligent Acts' / 'LLNA' before generic 'LLP')
    value = re.sub(r"\bw/screen\b|\bwscreen\b", "windscreen", value, flags=re.IGNORECASE)
    value = re.sub(r"\bllp\s+for\s+negligent\s+acts?\b|\bllna\b", "legal liability of passengers for negligent acts", value, flags=re.IGNORECASE)
    value = re.sub(r"\blltp\b", "legal liability to passengers", value, flags=re.IGNORECASE)
    value = re.sub(r"\bllop\b", "legal liability of passengers", value, flags=re.IGNORECASE)
    value = re.sub(r"\blltr\b", "legal liability to pillion", value, flags=re.IGNORECASE)
    if "negligent" not in value:
        value = re.sub(r"\bllp\b", "legal liability to passengers", value, flags=re.IGNORECASE)
    # Strip trailing numbers/parameters ONLY if preceded by currency/keywords OR followed by units
    value = re.sub(r"\s+(?:(?:rm|myr|premium|limit|sum\s+insured)\s*[\d,.]+|[\d,.]+\s*(?:km|kilometres?|days?|times?|years?|months?)).*$", "", value, flags=re.IGNORECASE)
    # Strip any trailing parens with money like (RM 2,650.00)
    value = re.sub(r"\s*\(\s*(?:rm|myr)?\s*[\d,.]+\s*\)\s*$", "", value, flags=re.IGNORECASE)
    # Strip trailing decimal/comma-grouped money amounts only (never strip product numbers like 'Private Car 365' or 'Plan 1')
    value = re.sub(r"\s*[:\-]\s*(?:rm|myr)?\s*[\d,]+(?:\.\d{1,2})?\s*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+(?:\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+\.\d{2})\s*$", "", value)
    return value.strip(" :-;.")[:500]


def _stable_line_id(page: int, ordinal: int, raw: str) -> str:
    digest = hashlib.sha256(f"{page}\x1f{ordinal}\x1f{raw.strip()}".encode("utf-8")).hexdigest()[:20]
    return f"p{page}-l{ordinal}-{digest}"


def _money(raw: str) -> str:
    try:
        return f"{Decimal(raw.replace(',', '')):.2f}"
    except InvalidOperation:
        return raw.replace(",", "")


def _format_display_money(amount_str: str) -> str:
    try:
        dec = Decimal(amount_str)
        if dec == dec.to_integral():
            return f"RM{int(dec):,}"
        return f"RM{dec:,.2f}"
    except (InvalidOperation, ValueError):
        return f"RM{amount_str}"


def _extract_trailing_line_premium(raw: str) -> str | None:
    """Extract a standalone RM price from a rider line such as '(Unlimited Towing) 138.00'."""
    clean_raw = re.sub(r"\b\d+(?:\.\d+)?%", "", raw)
    amounts: list[str] = []
    for m in MONEY_RE.finditer(clean_raw):
        if m.group(1):
            amounts.append(_money(f"{m.group(1)}.{m.group(2) or '00'}"))
        elif m.group(3):
            amounts.append(_money(m.group(3)))
    if not amounts:
        return None
    try:
        if Decimal(amounts[-1]) > Decimal("0.00"):
            return amounts[-1]
    except InvalidOperation:
        return None
    return None


def _typed_value(raw: str, normalized: str) -> dict | None:
    if is_spurious_benefit_line(raw):
        return None
    # 1. Distance
    distance = re.search(r"\b(\d[\d,]*(?:\.\d+)?)\s*(km|kilometres?)\b", raw, re.IGNORECASE)
    if distance:
        res: dict = {"type": "distance", "value": distance.group(1).replace(",", ""), "unit": "km", "unlimited": False}
        prem_amt = _extract_trailing_line_premium(raw)
        if prem_amt:
            res["premium"] = {"amount": prem_amt, "currency": "MYR"}
        return res
    if re.search(r"\bunlimited\b", raw, re.IGNORECASE) and "tow" in normalized:
        res = {"type": "distance", "value": None, "unit": "km", "unlimited": True}
        prem_amt = _extract_trailing_line_premium(raw)
        if prem_amt:
            res["premium"] = {"amount": prem_amt, "currency": "MYR"}
        return res

    # 2. Duration / Warranty
    duration = re.search(r"\b(\d+)\s*(years?|yrs?|months?|mths?)\b", raw, re.IGNORECASE)
    if duration and any(k in normalized for k in ("warranty", "workmanship", "repair")):
        val = duration.group(1)
        unit = "years" if "y" in duration.group(2).lower() else "months"
        return {"type": "duration", "value": val, "unit": unit}

    # 3. Per-Day allowance (e.g. Daily Hospital Income)
    per_day = re.search(r"(?:RM\s*)?(\d[\d,]*(?:\.\d+)?)\s*(?:\/|\s*per\s*)\s*(?:day|daily)", raw, re.IGNORECASE)
    if per_day:
        amount = _money(per_day.group(1))
        return {"type": "per_day", "value": amount, "currency": "MYR", "unit": "day"}

    # 4. Money / Insured Limit & Cost
    # Strip percentage tokens so that 8% or 10% isn't captured as an amount
    clean_raw = re.sub(r"\b\d+(?:\.\d+)?%", "", raw)
    amounts: list[str] = []
    for m in MONEY_RE.finditer(clean_raw):
        if m.group(1):
            whole = m.group(1)
            cents = m.group(2) or "00"
            amounts.append(_money(f"{whole}.{cents}"))
        elif m.group(3):
            amounts.append(_money(m.group(3)))

    if not amounts:
        return None
    if len(amounts) >= 2:
        a1, a2 = amounts[0], amounts[1]
        try:
            d1, d2 = Decimal(a1), Decimal(a2)
            limit_val, cost_val = (a1, a2) if d1 >= d2 else (a2, a1)
        except Exception:
            limit_val, cost_val = a1, a2
        return {
            "type": "money",
            "value": limit_val,
            "currency": "MYR",
            "semantic_role": "insured_limit",
            "premium": {"amount": cost_val, "currency": "MYR"},
        }

    from app.domain.benefits import benefit_auto_coverage_domain

    premium_match = re.search(r"premium\s*RM?\s*(\d[\d,]*(?:\.\d+)?)", clean_raw, re.IGNORECASE)
    amount = amounts[0]
    is_table_cost = bool(re.search(r"[:\-]\s*(?:RM|MYR)?\s*[\d,]+(?:\.\d{2})?", clean_raw, re.IGNORECASE))
    is_liability_driver = any(token in normalized for token in ("passenger", "driver", "all drivers", "lltp", "llop", "pillion"))
    cov_domain = benefit_auto_coverage_domain(None, normalized)

    if premium_match:
        value = {"type": "money", "value": "0.00", "currency": "MYR", "semantic_role": "premium", "premium": {"amount": _money(premium_match.group(1)), "currency": "MYR"}}
    elif is_table_cost or is_liability_driver or cov_domain != "windscreen":
        value = {"type": "money", "value": "0.00", "currency": "MYR", "semantic_role": "premium", "premium": {"amount": amount, "currency": "MYR"}}
    else:
        value = {"type": "money", "value": amount, "currency": "MYR", "semantic_role": "insured_limit"}
    return value


def _shape_description(concept: dict, typed_val: dict | None) -> str:
    """Format description template with extracted value (e.g. 'up to 50 km')."""
    if not typed_val:
        return str(concept.get("description") or "")

    # Derive display value string
    v_type = typed_val.get("type")
    if v_type == "distance":
        disp = "Unlimited" if typed_val.get("unlimited") else f"{typed_val.get('value')} km"
    elif v_type == "duration":
        disp = f"{typed_val.get('value')} {typed_val.get('unit')}"
    elif v_type == "per_day":
        disp = f"{_format_display_money(str(typed_val.get('value') or '0'))}/day"
    elif v_type == "money":
        disp = _format_display_money(typed_val.get("value") or "0")
    else:
        disp = str(typed_val.get("value") or "")

    # 1. Search variants for template
    variants = concept.get("description_variants") or []
    for var in variants:
        tmpl = var.get("template")
        if tmpl and "{value}" in tmpl:
            return tmpl.replace("{value}", disp)

    # 2. Heuristic fallback based on value type
    desc = str(concept.get("description") or "")
    if v_type == "distance":
        return f"up to {disp}"
    if v_type == "duration":
        return f"up to {disp}"
    if v_type == "per_day":
        return f"up to {disp}"
    if v_type == "money":
        return f"up to {disp}"
    return desc


def _candidate_mappings(
    normalized: str,
    concepts: list[dict],
    *,
    company_id: str | None = None,
    product_id: str | None = None,
    package_id: str | None = None,
    typed_val: dict | None = None,
) -> list[dict]:
    scored: list[tuple[int, dict]] = []
    padded = f" {normalized} "
    padded_alnum = f" {re.sub(r'[^a-z0-9]+', ' ', normalized).strip()} "

    for concept in concepts:
        best_score = 0
        best_evidence = ""
        best_type = "database_alias"

        # 1. Check aliases (including scoped aliases)
        raw_aliases = concept.get("aliases") or []
        for alias_entry in raw_aliases:
            if isinstance(alias_entry, dict):
                raw_phrase = alias_entry.get("phrase") or alias_entry.get("normalized_phrase") or ""
                scope = alias_entry.get("scope") or "global"
                a_company = alias_entry.get("company_id")
                a_product = alias_entry.get("product_id")
                a_package = alias_entry.get("package_id")
            else:
                raw_phrase = str(alias_entry or "")
                scope = "global"
                a_company = a_product = a_package = None

            alias_norm = _normalized(raw_phrase)
            alias_alnum = re.sub(r"[^a-z0-9]+", " ", alias_norm).strip()
            if not alias_norm:
                continue

            if (
                f" {alias_norm} " in padded
                or padded.strip() == alias_norm
                or (alias_alnum and f" {alias_alnum} " in padded_alnum)
            ):
                # Scoped priority weight
                base_weight = 100
                if scope == "package" and package_id and a_package == package_id:
                    base_weight = 400
                elif scope == "product" and product_id and a_product == product_id:
                    base_weight = 300
                elif scope == "company" and company_id and a_company == company_id:
                    base_weight = 200
                elif scope == "global":
                    base_weight = 100

                score = base_weight + len(alias_norm) * 2
                if score > best_score:
                    best_score = score
                    best_evidence = alias_norm
                    best_type = "scoped_alias" if scope != "global" else "database_alias"

        # 2. Check concept label
        label_norm = _normalized(str(concept.get("label") or ""))
        if label_norm and (f" {label_norm} " in padded or padded.strip() == label_norm):
            score = 100 + len(label_norm) * 2
            if score > best_score:
                best_score = score
                best_evidence = label_norm
                best_type = "database_alias"

        # 3. Check match_dataset (word/phrase tokens)
        match_words = concept.get("match_dataset") or []
        for mw in match_words:
            mw_norm = _normalized(str(mw or ""))
            if mw_norm and f" {mw_norm} " in padded:
                score = 50 + len(mw_norm)
                if score > best_score:
                    best_score = score
                    best_evidence = mw_norm
                    best_type = "match_dataset"

        if best_score > 0:
            c_id = concept.get("concept_id") or concept.get("id")
            shaped_desc = _shape_description(concept, typed_val)
            scored.append((best_score, {
                "concept_id": str(c_id),
                "concept_key": concept.get("concept_key"),
                "label": concept.get("label"),
                "matched_alias": best_evidence,
                "match_type": best_type,
                "shaped_description": shaped_desc,
            }))

    scored.sort(key=lambda item: (-item[0], str(item[1].get("concept_id"))))
    return [item for _score, item in scored]


def _heading_scope(line: str) -> tuple[str, str] | None:
    if has_named_rider_in_accounting_line(line):
        return None
    normalized = re.sub(r"\s+", " ", line).strip(" :-;.").lower()
    if re.match(r"^total(?:\s*[:\-].*|\s+payable.*|\s+contribution.*|\s+premium.*|\s+amount.*)?$", normalized):
        return "stop", "unknown"
    if normalized in AVAILABLE_HEADINGS:
        return "quotation_available", "not_selected"
    if normalized in SELECTED_HEADINGS:
        return "quotation_selected", "selected"
    if normalized in PDS_HEADINGS:
        return "pds", "unknown"
    if normalized in GENERIC_HEADINGS:
        return "unknown", "unknown"
    if normalized in STOP_HEADINGS or any(normalized.startswith(sh) for sh in STOP_HEADINGS):
        return "stop", "unknown"
    if any(normalized.endswith(ah) for ah in AVAILABLE_HEADINGS):
        return "quotation_available", "not_selected"
    if any(normalized.endswith(sh) for sh in SELECTED_HEADINGS):
        return "quotation_selected", "selected"
    if any(normalized.endswith(ph) for ph in PDS_HEADINGS):
        return "pds", "unknown"
    if any(normalized.endswith(gh) for gh in GENERIC_HEADINGS):
        return "unknown", "unknown"
    return None


MALAYSIAN_TARIFF_ENDORSEMENTS = {
    "57": ("Special Perils", "special-perils"),
    "57a": ("Special Perils", "special-perils"),
    "57b": ("Special Perils", "special-perils"),
    "72": ("Legal Liability of Passengers", "legal-liability-of-passengers"),
    "89": ("Windscreen Coverage", "windscreen"),
    "89a": ("Windscreen Coverage", "windscreen"),
    "97": ("Windscreen Coverage", "windscreen"),
    "100": ("Legal Liability to Passengers", "legal-liability-to-passengers"),
    "101": ("Strike, Riot & Civil Commotion", "strike-riot-civil-commotion"),
    "106": ("Strike, Riot & Civil Commotion", "strike-riot-civil-commotion"),
    "106a": ("Strike, Riot & Civil Commotion", "strike-riot-civil-commotion"),
    "108": ("All Drivers Excess Waiver", "all-drivers"),
    "111": ("NCD Relief", "ncd-relief"),
    "112": ("CART", "repair-allowance"),
    "113": ("Betterment Waiver", "betterment-protection"),
    "030": ("Betterment Waiver", "betterment-protection"),
    "30": ("Betterment Waiver", "betterment-protection"),
    "25": ("Strike, Riot & Civil Commotion", "strike-riot-civil-commotion"),
    "02": ("Vehicle Accessories Cover", "vehicle-accessories"),
    "2": ("Vehicle Accessories Cover", "vehicle-accessories"),
    "n4": ("Driver Passenger Protector", "driver-passenger-protector"),
}


def _looks_like_benefit(raw: str, concepts: list[dict], in_section: bool) -> bool:
    if is_spurious_benefit_line(raw):
        return False
    if PURE_AMOUNT_RE.match(raw.strip()):
        return False
    rider_override = _is_explicit_rider_override(raw)
    normalized = _normalized(raw)
    if not normalized or (not rider_override and normalized.startswith(NON_BENEFIT_PREFIXES)):
        return False
    if not rider_override and is_spurious_benefit_line(normalized):
        return False
    if PURE_AMOUNT_RE.match(normalized):
        return False

    # Check for policy clause narrative text
    lower = raw.lower()
    if len(normalized) > 85 or any(ind in lower for ind in NARRATIVE_INDICATORS):
        return False
    if re.search(r"\b(?:not\s+covered|not\s+included|tidak\s+termasuk|tiada\s+perlindungan|excluded)\b", lower):
        return False

    # Reject date lines (e.g. 29-12-2021, 18/02/2023)
    if re.match(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", normalized):
        return False

    if raw.startswith((*CHECKED_PREFIXES, *UNCHECKED_PREFIXES)):
        return True

    # Endorsement codes (e.g. "Endorsement 112 - Passenger Liability", "Endt 89:", "57 - Inclusion of Special Perils", "97 - Windscreen")
    if re.match(r"^(?:(?:endorsement|endt\.?|clause)\s*(?:no\.?)?\s*)?(?:57|72|89|97|100|101|108|111|112|113|25|02|n4|dpa|dpp|sdpa|autobuddy|oto\s*360)\b", normalized):
        return True

    # If outside any benefit section, do not loosely match sentences as benefits (unless explicit rider line)!
    if not in_section and not rider_override:
        return False

    # Within a recognized benefit section (or explicit rider override):
    if any(candidate for candidate in _candidate_mappings(normalized, concepts)):
        return True
    has_amount = bool(MONEY_RE.search(raw))
    has_keyword = any(k in normalized for k in (*BENEFIT_KEYWORDS, "takaful", "cash care", "pa"))
    has_bullet = raw.startswith(("•", "-", "*", "·"))
    if has_amount or has_keyword or (has_bullet and len(normalized) >= 4):
        return True
    return False


_STACKED_DECIMAL_RE = re.compile(r"^\s*(?:RM|MYR)?\s*(\d{1,3}(?:,\d{3})*\.\d{2})\s*$", re.IGNORECASE)
_STACKED_BULLET_RE = re.compile(r"^\s*[-•*]\s*[A-Za-z]")


def _pair_stacked_benefit_amounts(raw_lines: list[str]) -> list[str]:
    """Pair Lonpac-style stacked benefit bullets with the matching block of decimal prices below them."""
    non_empty = [ln.strip() for ln in raw_lines if ln and ln.strip()]
    out: list[str] = []
    i = 0
    total = len(non_empty)

    while i < total:
        line = non_empty[i]
        if _STACKED_BULLET_RE.match(line) and not ACCOUNTING_ROW_RE.search(line.lstrip("-•* ").strip()):
            bullet_block: list[str] = []
            j = i
            while j < total:
                cand = non_empty[j]
                if not _STACKED_BULLET_RE.match(cand):
                    break
                stripped_cand = cand.lstrip("-•* ").strip()
                if ACCOUNTING_ROW_RE.search(stripped_cand) or is_spurious_benefit_line(stripped_cand):
                    break
                clean_for_money = re.sub(r"\b\d+(?:\.\d+)?%", "", cand)
                if len(MONEY_RE.findall(clean_for_money)) >= 2:
                    break
                bullet_block.append(cand)
                j += 1

            n_bullets = len(bullet_block)
            if n_bullets >= 1 and j + n_bullets <= total:
                amt_matches = [_STACKED_DECIMAL_RE.match(non_empty[j + k]) for k in range(n_bullets)]
                next_after = non_empty[j + n_bullets] if (j + n_bullets) < total else ""
                if all(amt_matches) and not (next_after and _STACKED_DECIMAL_RE.match(next_after)):
                    for b_line, m_amt in zip(bullet_block, amt_matches):
                        assert m_amt is not None
                        out.append(f"{b_line} RM {m_amt.group(1)}")
                    i = j + n_bullets
                    continue

        out.append(line)
        i += 1

    return out


def _stitch_lines(raw_lines: list[str]) -> list[str]:
    stitched: list[str] = []
    for line in raw_lines:
        s = re.sub(r"\s+", " ", line).strip()
        if not s or s in {"•", "*", "·"}:
            continue
        if s in {":", "-", "+"}:
            if stitched:
                stitched[-1] += " " + s
            continue

        is_amount = bool(re.match(r"^(?:[:\-]\s*)?(?:RM|MYR)?\s*[\d,]+(?:\.\d{1,2})?(?:\s*%)?$", s, re.IGNORECASE))
        is_currency_only = s.upper() in {"RM", "MYR"}
        is_continuation = False
        if stitched:
            prev = stitched[-1].strip()
            prev_lower = prev.lower()
            prev_has_amount = bool(re.search(r"(?:RM|MYR)\s*[\d,]+(?:\.\d{2})?", prev, re.IGNORECASE))
            if is_amount or is_currency_only:
                if not prev_has_amount and not _heading_scope(prev):
                    is_continuation = True
            elif s.startswith(":"):
                is_continuation = True
            elif s.lower().startswith(("cost)", "buruh)", "labour cost)")):
                is_continuation = True
            elif prev.count("(") > prev.count(")") and ")" in s and not _heading_scope(prev):
                is_continuation = True
            elif prev_lower.endswith((" in", " of", " for", " with", " and", " or", ":", "labour", "termasuk kos")):
                if not _heading_scope(prev):
                    is_continuation = True

        if is_continuation and stitched:
            stitched[-1] += " " + s
        else:
            stitched.append(s)
    return stitched


def extract_benefit_lines(
    page_text: list[dict],
    *,
    concepts: list[dict] | None = None,
    company_id: str | None = None,
    product_id: str | None = None,
    package_id: str | None = None,
) -> list[dict]:
    """Return source lines without treating heuristic matches as reviewed truth."""

    concept_rows = concepts or []
    extracted: list[dict] = []
    scope = "outside"
    section_state = "unknown"
    section_label: str | None = None
    ordinal = 0

    for page in sorted(page_text, key=lambda item: int(item.get("page", 0))):
        page_number = int(page.get("page") or 1)
        raw_page_text = str(page.get("text") or "")
        if is_pds_page_text(raw_page_text, page_number=page_number) or is_policy_wording_page_text(raw_page_text, page_number=page_number):
            scope, section_state = "outside", "unknown"
            section_label = None
            continue

        paired_lines = _pair_stacked_benefit_amounts(raw_page_text.splitlines())
        stitched_lines = _stitch_lines(paired_lines)
        for raw in stitched_lines:
            heading = _heading_scope(raw)
            if heading:
                h_scope, h_state = heading
                if h_scope == "pds":
                    scope, section_state = "pds", "unknown"
                else:
                    scope, section_state = h_scope, h_state
                section_label = raw[:255]
                continue

            if scope == "pds":
                continue

            # Check for compact endorsement list line: e.g. "Endorsements Attached: 02, 57, 72, 89, 97, 100, 112"
            m_end_list = re.search(r"(?:endorsements?|clauses?|perils?)\s*(?:attached|attaching|applied)?\s*[:\-]\s*([0-9a-zA-Z,\s\(\)\.\/]+)", raw, re.IGNORECASE)
            if m_end_list:
                codes = [re.sub(r"[^0-9a-zA-Z]", "", c).lower() for c in re.split(r"[,;\s]+", m_end_list.group(1))]
                found_any_end = False
                for code in codes:
                    if code in MALAYSIAN_TARIFF_ENDORSEMENTS:
                        title, ckey = MALAYSIAN_TARIFF_ENDORSEMENTS[code]
                        ordinal += 1
                        extracted.append({
                            "line_id": _stable_line_id(page_number, ordinal, f"Endorsement {code} - {title}"),
                            "raw_label": f"Endorsement {code} - {title}",
                            "raw_text": raw,
                            "normalized_label": title.lower(),
                            "normalized_text": title.lower(),
                            "page_number": page_number,
                            "page": page_number,
                            "section": "Endorsements Attached",
                            "source_scope": "selected",
                            "line_kind": "benefit_candidate",
                            "heading_category": "selected",
                            "inclusion_state": "selected",
                            "confidence": 1.0,
                            "source_disposition": "auto_apply",
                            "is_detected": True,
                            "coverage_limit": None,
                            "premium_cost": None,
                            "is_optional_cover": True,
                            "extracted_value": {"type": "text", "value": "Included", "semantic_role": "limit", "display_text": "Included"},
                            "candidate_mappings": [
                                {
                                    "concept_id": None,
                                    "concept_key": ckey,
                                    "name": title,
                                    "matched_alias": f"Endorsement {code}",
                                    "score": 100,
                                    "match_type": "tariff_endorsement",
                                    "evidence": f"Endorsement {code}",
                                    "shaped_description": title,
                                    "coverage_limit": None,
                                    "premium_cost": None,
                                    "is_detected": True,
                                }
                            ],
                        })
                        found_any_end = True
                if found_any_end:
                    continue

            if is_spurious_benefit_line(raw):
                continue

            lower = raw.lower()
            narrative = scope == "pds" or lower.startswith(NARRATIVE_PREFIXES) or " may cover " in f" {lower} " or " could " in f" {lower} " or "not included" in lower
            in_section = scope not in {"outside", "pds", "stop"}
            if not _looks_like_benefit(raw, concept_rows, in_section) and not narrative:
                continue
            normalized = _normalized(raw)
            rider_override = _is_explicit_rider_override(raw)
            if not normalized or (not rider_override and (normalized.startswith(NON_BENEFIT_PREFIXES) or is_spurious_benefit_line(normalized))):
                continue
            ordinal += 1
            typed_val = _typed_value(raw, normalized)
            if raw.startswith(CHECKED_PREFIXES):
                inclusion = "selected"
            elif raw.startswith(UNCHECKED_PREFIXES):
                inclusion = "not_selected"
            elif narrative:
                inclusion = "not_selected" if "not included" in lower else "unknown"
            elif typed_val and typed_val.get("type") == "money" and (typed_val.get("value") or typed_val.get("premium")):
                inclusion = "selected"
            else:
                inclusion = section_state
            source_scope = (
                "pds"
                if scope == "pds"
                else "narrative"
                if narrative
                else "selected"
                if rider_override
                else scope
                if scope not in {"outside", "stop"}
                else "unknown"
            )
            candidate_maps = _candidate_mappings(
                normalized,
                concept_rows,
                company_id=company_id,
                product_id=product_id,
                package_id=package_id,
                typed_val=typed_val,
            )

            cov_limit = (
                typed_val.get("value")
                if isinstance(typed_val, dict) and typed_val.get("semantic_role") == "insured_limit"
                else None
            )
            prem_cost = (
                typed_val.get("premium", {}).get("amount")
                if isinstance(typed_val, dict) and typed_val.get("premium")
                else (typed_val.get("value") if isinstance(typed_val, dict) and typed_val.get("semantic_role") == "amount" else None)
            )
            is_opt = scope == "optional" or section_label == "Optional Covers" or bool(prem_cost)

            extracted.append({
                "line_id": _stable_line_id(page_number, ordinal, raw),
                "raw_label": raw,
                "normalized_label": normalized,
                "page_number": page_number,
                "section": section_label,
                "source_scope": source_scope,
                "line_kind": "benefit_candidate" if not narrative else "narrative",
                "inclusion_state": inclusion,
                "evidence": {"page": page_number, "line": ordinal, "text": raw},
                "candidate_mappings": candidate_maps,
                "extracted_value": typed_val,
                "coverage_limit": cov_limit,
                "premium_cost": prem_cost,
                "is_optional_cover": is_opt,
            })
    return extracted


_INLINE_DECIMAL_MONEY_RE = re.compile(r"(?:RM|MYR)?\s*(\d{1,3}(?:,\d{3})*\.\d{2})\b(?!\s*%)", re.IGNORECASE)
_PURE_PRICE_LINE_RE = re.compile(r"^\s*(?:[:\-]\s*)?(?:RM|MYR)?\s*(\d{1,3}(?:,\d{3})*\.\d{2})\s*$", re.IGNORECASE)
_RESCUE_EXCLUSION_WORDS = (
    "not included",
    "not covered",
    "excluded",
    "up to",
    "death",
    "disability",
    "medical",
    "funeral",
    "per person",
    "per passenger",
    "benefit limit",
    "sum insured",
    "brochure",
    "optional",
    "illustration",
)
_ACCOUNTING_RIDER_CONCEPT_PHRASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("takaful-cash-care-pa", ("takaful cash care", "cash care pa", "cash care")),
    ("driver-passenger-protector", ("driver passenger", "driver & passenger", "driver and passenger", "dppp", "dpp")),
    ("motor-pa-plus", ("motor pa plus", "motor pa+", "pa plus")),
    ("private-car-365", ("private car 365", "pc 365", "pc365")),
    ("smart-driver-pa", ("smart driver", "e assist smart driver", "e-assist smart driver", "sdpa")),
)


def _norm_rescue_label(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _parse_positive_rm_amount(raw_lines: list[str], idx: int) -> Decimal | None:
    """Parse a positive RM rider contribution (0 < amt <= 1500.00) on line `idx` or 1-2 following lines."""
    cur = raw_lines[idx]
    cur_no_pct = re.sub(r"\d+(?:\.\d+)?\s*%", "", cur)
    # Remove parenthesized limit notes when checking inline price unless amount follows closing paren
    tail_idx = cur_no_pct.rfind(")")
    inline_target = cur_no_pct[tail_idx + 1 :] if tail_idx != -1 else cur_no_pct
    m_inline = _INLINE_DECIMAL_MONEY_RE.search(inline_target)
    if m_inline:
        try:
            amt = Decimal(m_inline.group(1).replace(",", ""))
            if Decimal("0.00") < amt <= Decimal("1500.00"):
                return amt.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            pass

    for offset in (1, 2):
        if idx + offset >= len(raw_lines):
            break
        nxt = raw_lines[idx + offset].strip()
        if not nxt or nxt.upper() in {"RM", "MYR", ":"}:
            continue
        m_next = _PURE_PRICE_LINE_RE.match(nxt)
        if m_next:
            try:
                amt = Decimal(m_next.group(1).replace(",", ""))
                if Decimal("0.00") < amt <= Decimal("1500.00"):
                    return amt.quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError):
                return None
        break
    return None


def extract_purchased_accounting_rider_lines(
    operative_page_text: list[dict],
    *,
    existing_lines: list[dict],
    db_benefit_concepts: list[dict] | None = None,
    company_bundles: list[Any] | None = None,
) -> list[dict]:
    """
    Deterministically rescue purchased bundled PA / rider rows in quotation summary
    tables (e.g. 'Basic Contribution (TAKAFUL CASH CARE PA)\\nRM\\n121.00') that
    Gemini or stop-section heading filters dropped.
    """
    from app.services.bundle_plan_matcher import extract_plan_tier_token, match_bundle_for_text

    concepts_list = list(db_benefit_concepts or [])
    concepts_by_id: dict[str, dict] = {}
    concepts_by_key: dict[str, dict] = {}
    for c in concepts_list:
        cid = str(c.get("concept_id") or c.get("id") or "").strip()
        ckey = str(c.get("concept_key") or c.get("key") or "").strip()
        if cid:
            concepts_by_id[cid] = c
        if ckey:
            concepts_by_key[ckey] = c

    existing_concept_keys: set[str] = set()
    existing_concept_ids: set[str] = set()
    existing_norm_labels: set[str] = set()
    for ex in existing_lines or []:
        raw_lbl = str(ex.get("raw_label") or "").strip()
        norm_ex = _norm_rescue_label(raw_lbl)
        if norm_ex:
            existing_norm_labels.add(norm_ex)
        m_ex_p = _ACCOUNTING_NAMED_RIDER_RE.match(raw_lbl)
        if m_ex_p:
            inner_norm = _norm_rescue_label(m_ex_p.group(1))
            if inner_norm:
                existing_norm_labels.add(inner_norm)
        for cand in (ex.get("candidate_mappings") or []):
            if isinstance(cand, dict):
                if cand.get("concept_key"):
                    existing_concept_keys.add(str(cand["concept_key"]))
                if cand.get("concept_id"):
                    existing_concept_ids.add(str(cand["concept_id"]))

    def _resolve_concept(match_blob: str, *, allow_phrase_fallback: bool) -> tuple[str | None, str | None, str | None]:
        norm_blob = _norm_rescue_label(match_blob)
        if company_bundles:
            mb = match_bundle_for_text(match_blob, company_bundles)
            if mb is not None and getattr(mb, "primary_concept_id", None):
                pcid = str(mb.primary_concept_id)
                cobj = concepts_by_id.get(pcid)
                pckey = str(cobj.get("concept_key") or cobj.get("key") or "") if cobj else None
                return pcid, (pckey or None), getattr(mb, "name", None)
        if not allow_phrase_fallback:
            return None, None, None
        for target_ckey, phrases in _ACCOUNTING_RIDER_CONCEPT_PHRASES:
            if any(p in norm_blob for p in phrases):
                cobj = concepts_by_key.get(target_ckey)
                cid = str(cobj.get("concept_id") or cobj.get("id") or "") if cobj else None
                return (cid or None), target_ckey, (str(cobj.get("label") or cobj.get("name") or "") if cobj else None)
        for cobj in concepts_list:
            clbl = _norm_rescue_label(cobj.get("label") or cobj.get("name"))
            if clbl and len(clbl) >= 5 and (clbl in norm_blob or norm_blob in clbl):
                cid = str(cobj.get("concept_id") or cobj.get("id") or "")
                ckey = str(cobj.get("concept_key") or cobj.get("key") or "")
                return (cid or None), (ckey or None), str(cobj.get("label") or cobj.get("name") or "")
        return None, None, None

    rescued: list[dict] = []
    ordinal = 0

    for page in sorted(operative_page_text or [], key=lambda item: int(item.get("page", 0))):
        page_number = int(page.get("page") or 1)
        raw_page_text = str(page.get("text") or "")
        if not raw_page_text.strip() or is_pds_page_text(raw_page_text, page_number=page_number):
            continue

        page_lines = [ln.strip() for ln in raw_page_text.splitlines() if ln and ln.strip()]
        in_available_section = False

        for idx, line in enumerate(page_lines):
            heading = _heading_scope(line)
            if heading:
                h_scope, _ = heading
                in_available_section = (h_scope == "quotation_available")
                continue

            is_rule_a = has_named_rider_in_accounting_line(line)
            if is_rule_a:
                m_paren = _ACCOUNTING_NAMED_RIDER_RE.match(line)
                inner_rider = re.sub(r"\s+", " ", m_paren.group(1)).strip() if m_paren else line
                amt = _parse_positive_rm_amount(page_lines, idx)
                if amt is None:
                    continue
                tail_pos = line.find(")")
                clean_label = line[: tail_pos + 1].strip() if tail_pos != -1 else line
                concept_id, concept_key, _ = _resolve_concept(inner_rider, allow_phrase_fallback=True)
                if not concept_key and not concept_id:
                    continue
                inner_norm = _norm_rescue_label(inner_rider)
                clean_norm = _norm_rescue_label(clean_label)
                if (
                    (concept_key and concept_key in existing_concept_keys)
                    or (concept_id and concept_id in existing_concept_ids)
                    or inner_norm in existing_norm_labels
                    or clean_norm in existing_norm_labels
                ):
                    continue
            else:
                if not company_bundles or in_available_section:
                    continue
                lower_line = line.lower()
                if any(exw in lower_line for exw in _RESCUE_EXCLUSION_WORDS):
                    continue
                before_amt = re.sub(r"\s*(?:RM|MYR)?\s*\d{1,3}(?:,\d{3})*\.\d{2}.*$", "", line, flags=re.IGNORECASE).strip(" :-")
                if not before_amt or len(before_amt) > 90 or is_spurious_benefit_line(before_amt):
                    continue
                amt = _parse_positive_rm_amount(page_lines, idx)
                if amt is None:
                    continue
                concept_id, concept_key, _ = _resolve_concept(before_amt, allow_phrase_fallback=False)
                if not concept_key and not concept_id:
                    continue
                clean_label = before_amt
                clean_norm = _norm_rescue_label(clean_label)
                if (
                    (concept_key and concept_key in existing_concept_keys)
                    or (concept_id and concept_id in existing_concept_ids)
                    or clean_norm in existing_norm_labels
                ):
                    continue

            ordinal += 1
            if concept_key:
                existing_concept_keys.add(concept_key)
            if concept_id:
                existing_concept_ids.add(concept_id)
            existing_norm_labels.add(_norm_rescue_label(clean_label))

            amt_str = f"{amt:.2f}"
            inferred_plan = extract_plan_tier_token(f"{clean_label} {line}") or ""
            rescued.append({
                "line_id": f"rescue_{_stable_line_id(page_number, ordinal, clean_label)}",
                "raw_label": clean_label,
                "raw_text": f"{clean_label} RM {amt_str}",
                "normalized_label": clean_label.lower(),
                "normalized_text": clean_label.lower(),
                "page_number": page_number,
                "page": page_number,
                "section": "Contribution Summary" if is_rule_a else "Selected Benefits",
                "source_scope": "selected",
                "line_kind": "benefit_candidate",
                "heading_category": "selected",
                "inclusion_state": "selected",
                "confidence": 0.98,
                "source_disposition": "auto_apply",
                "is_detected": True,
                "coverage_limit": "",
                "premium_cost": amt_str,
                "plan_tier": inferred_plan,
                "is_optional_cover": True,
                "extracted_value": {
                    "type": "money",
                    "value": amt_str,
                    "currency": "MYR",
                    "semantic_role": "premium",
                    "display_text": f"RM {amt_str}",
                },
                "candidate_mappings": [
                    {
                        "concept_id": concept_id,
                        "concept_key": concept_key,
                        "name": clean_label,
                        "matched_alias": clean_label,
                        "score": 98,
                        "match_type": "accounting_rider_rescue",
                        "evidence": f"RM {amt_str}",
                        "shaped_description": clean_label,
                        "coverage_limit": "",
                        "premium_cost": amt_str,
                        "plan_tier": inferred_plan,
                        "is_detected": True,
                    }
                ],
            })

    return rescued
