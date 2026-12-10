"""Heuristic candidate finder that does not assume fixed pages or coordinates."""

from __future__ import annotations

import re
from collections import defaultdict

from app.extraction.types import CandidateValue
from app.extraction.validators import normalize_date, normalize_money


DRAFT_FIELDS = [
    "insurance_type",
    "insurance_company",
    "source_template_category",
    "product_name",
    "customer_name",
    "client_type",
    "ic_or_brn",
    "representative_name",
    "quotation_no",
    "policy_number",
    "issue_date",
    "valid_until",
    "vehicle_no",
    "vehicle_type",
    "vehicle_class",
    "car_brand",
    "car_model",
    "vehicle_year",
    "engine_cc",
    "engine_no",
    "chassis_no",
    "cover_start_date",
    "cover_end_date",
    "cover_period",
    "coverage_type",
    "valuation_type",
    "authorized_driver",
    "coverage_amount",
    "sum_insured",
    "market_value",
    "agreed_value",
    "excess_amount",
    "compulsory_excess",
    "basic_premium_vehicle",
    "basic_premium_trailer",
    "premium",
    "ncd_amount",
    "loading_amount",
    "all_riders_amount",
    "optional_cover_amount",
    "service_tax",
    "stamp_duty",
    "gross_premium",
    "roadtax",
    "service_fee",
    "total_amount",
    "ncd_percent",
    "optional_covers",
    "benefits_selected",
    "add_ons_selected",
    "windscreen_sum_insured",
    "windscreen_premium",
    "special_perils_premium",
    "notes",
]

MONEY_FIELDS = {
    "coverage_amount",
    "sum_insured",
    "market_value",
    "agreed_value",
    "excess_amount",
    "compulsory_excess",
    "basic_premium_vehicle",
    "basic_premium_trailer",
    "premium",
    "ncd_amount",
    "loading_amount",
    "all_riders_amount",
    "optional_cover_amount",
    "service_tax",
    "stamp_duty",
    "gross_premium",
    "roadtax",
    "service_fee",
    "total_amount",
    "windscreen_sum_insured",
    "windscreen_premium",
    "special_perils_premium",
}

DEFAULT_ALIASES = {
    "customer_name": ["insured name", "the insured", "customer name", "client name", "policyholder", "owner name", "pihak diinsuranskan", "participant"],
    "vehicle_no": ["vehicle no", "registration no", "reg no", "car no", "plate no", "vehicle registration"],
    "cover_start_date": ["cover start", "period from", "from date", "effective date", "period of insurance", "period of insurans", "tempoh insurans", "tempoh perlindungan", "period of cover", "period of takaful"],
    "cover_end_date": ["cover end", "period to", "to date", "expiry date", "until date", "sehingga", "tarikh tamat"],
    "car_brand": ["make", "brand", "car"],
    "car_model": ["model", "vehicle model"],
    "engine_cc": [
        "c.c / watts", "c.c/watts", "cc / watts", "tonnage", "engine cc", "capacity",
        "cubic capacity", "engine capacity", "keupayaan enjin", "cc", "motor capacity",
        "keupayaan motor", "electric motor", "motor output", "motor power", "kuasa motor",
        "bdm", "btm", "berat dengan muatan", "berat tanpa muatan", "carrying capacity",
        "laden weight", "gross vehicle weight", "gvw", "berat kasar", "tonnes", "tons",
        "kw", "kilowatt",
    ],
    "excess_amount": ["excess amount", "excess all claims", "excess", "policy excess", "voluntary excess", "ekses", "ekses polisi", "ekses sukarela", "lebihan"],
    "compulsory_excess": ["compulsory excess", "ekses wajib", "ekses mandatori"],
    "issue_date": [
        "date of issue / time", "tarikh dikeluarkan / waktu", "tarikh dikeluarkan",
        "date of issue", "issued date", "issue date", "date issued",
        "quotation date", "quote date", "tarikh sebutharga", "tarikh sebut harga",
        "tarikh cadangan atau pengisytiharan", "tarikh cadangan",
        "printed date", "date printed", "tarikh dicetak", "date generated", "generated date",
    ],
    "valid_until": ["quotation validity", "tarikh sah quotation", "tarikh sah", "tempoh sah", "sah laku sehingga", "valid until", "validity period", "validity date", "validity", "this quotation will expire on", "quotation will expire on", "expire on", "expiry date", "tarikh luput", "sah sehingga"],
    "coverage_amount": ["sum insured", "coverage amount", "insured value", "market value", "agreed value", "sum covered", "jumlah diinsuranskan", "nilai yang dipersetujui"],
    "sum_insured": ["sum insured", "coverage amount", "insured value", "market value", "agreed value", "sum covered", "jumlah diinsuranskan", "nilai yang dipersetujui", "nilai pasaran"],
    "market_value": ["market value", "nilai pasaran", "agreed value", "sum insured", "jumlah diinsuranskan"],
    "agreed_value": ["agreed value", "nilai yang dipersetujui", "vehicle agreed value", "sum insured", "jumlah diinsuranskan"],
    "basic_premium": ["basic premium", "premium asas", "basic contribution", "caruman asas", "sumbangan asas", "sum covered basic", "premium kenderaan", "caruman kenderaan", "basic tariff", "motor premium"],
    "gross_premium": ["gross premium", "premium kasar", "gross contribution", "jumlah premium kasar"],
    "service_tax": ["service tax", "cukai perkhidmatan", "sst", "cukai servis"],
    "stamp_duty": ["stamp duty", "duti setem"],
    "premium": ["total premium", "premium payable", "jumlah premium", "total contribution", "jumlah caruman", "net premium", "gross premium", "premium kasar", "premium"],
    "total_amount": ["total payable", "total amount", "amount payable", "gross amount", "jumlah bayaran", "total / jumlah"],
    "optional_cover_amount": ["total optional cover amount", "total optional cover", "extra benefit", "manfaat tambahan", "optional cover amount"],
    "ncd_percent": ["ncd", "ncb", "no claim discount", "no claim bonus", "dtt", "diskaun tanpa tuntutan", "kadar ncd", "kadar dtt", "ncd / dtt", "ncb / dtt"],
    "windscreen": ["windscreen", "cermin hadapan"],
    "valuation_type": ["valuation type", "valuation basis", "basis of sum insured", "type of sum insured", "basis of valuation", "agreed value", "vehicle agreed value", "market value"],
    "quotation_no": ["quotation no", "quotation number", "quote no", "quote number", "no sebutharga", "sebutharga no", "no sebut harga", "no. sebutharga", "proposal no", "schedule no"],
    "policy_number": ["policy no", "policy number", "no polisi", "no. polisi", "e-cover note no", "cover note no", "certificate no", "no sijil", "schedule no", "no jadual"],
    }

DEFAULT_VEHICLE_BRANDS = ("PROTON", "PERODUA", "HONDA", "TOYOTA", "NISSAN", "BMW", "MERCEDES", "MERCEDES-BENZ", "MAZDA", "MITSUBISHI", "KIA", "HYUNDAI")
DEFAULT_VEHICLE_MODELS = ("SAGA BLM", "SAGA", "BLM", "WAJA", "MYVI", "AXIA", "ATIVA", "BEZZA", "ALZA", "VIVA", "VIOS", "CITY", "CIVIC", "ACCORD", "CAMRY", "HILUX")

BLOCKED_VEHICLE_FIELD_VALUES = {
    "VEHICLEMAKE",
    "VEHICLEMODEL",
    "VEHICLE MAKE",
    "VEHICLE MODEL",
    "CHASSISNUMBER",
    "CHASSIS NO",
    "REGISTRATION NO",
    "REGISTRATION NUMBER",
    "VEHICLE REGISTRATION NO",
    "VEHICLE REGISTRATION NUMBER",
    "REG NO",
    "ENGINENO",
    "ENGINE NO",
    "ENGINE NUMBER",
    "MAKE",
    "MODEL",
    "N/A",
    "NA",
    "NONE",
    "NIL",
    "UNKNOWN",
    "UNREGISTERED",
    "NEW",
    "NVIC",
    "OCCUPATION",
    "CUBIC CAPACITY",
    "SUM COVERED",
    "SUM INSURED",
    "PERIOD OF COVER",
    "YEAR OF MANUFACTURE",
    "YEAR OF MANUFACTURED",
    "YEAR OF MAKE",
    "SEATING CAPACITY",
    "NOT STATED",
    "NOTSTATED",
    "NON STATED",
    "NONSTATED",
    "NOT AVAILABLE",
    "NOT PROVIDED",
    "NOT SPECIFIED",
    "NONE STATED",
    "NIL STATED",
    "UNSPECIFIED",
    "VALUED CLIENT",
    "UNKNOWN CUSTOMER",
    "EMPTY",
    "BLANK",
    "NOT APPLICABLE",
    "TBA",
    "TBD",
    "PENDING",
    "TO BE ADVISED",
    "CHASSIS",
    "ENGINE",
    "ENGINE/MOTOR NO",
    "ENGINE MOTOR NO",
    "MOTOR NO",
    "OTHER COMMERCIAL",
    "OTHER COMMERCIAL MAKE",
    "ALL MODELS",
    "CUBICCAPACITY",
    "GROSS PREMIUM",
    "BASIC PREMIUM",
    "TOTAL BASIC",
    "TOTAL PAYABLE",
    "NET PREMIUM",
    "SERVICE TAX",
    "SERVICE TAX %",
    "STAMP DUTY",
    "LOADING",
    "NCD AMOUNT",
    "NCB AMOUNT",
    "OPTIONAL COV AMT",
    "OPTIONAL COVER AMT",
    "OPTIONAL COVER AMOUNT",
    "COMPULSORY EXCESS",
    "POLICY EXCESS",
    "EXCESS",
    "EXCESS AMOUNT",
    "COMPREHENSIVE",
    "THIRD PARTY",
    "SUMMARY",
    "INSURED DETAILS",
    "COVERNOTE",
    "COVER NOTE",
    "SCHEDULE",
    "VEHICLE",
    "MARKET VALUE",
    "AGREED VALUE",
    "ROAD TAX",
    "RUNNER FEE",
    "REBATE",
    "DISCOUNT",
    "GROSS CONTRIBUTION",
    "BASIC CONTRIBUTION",
    "TOTAL CONTRIBUTION",
    "PREMIUM PAYABLE",
    "AMOUNT PAYABLE",
}

_BLOCKED_VEHICLE_ALNUM = {
    re.sub(r"[^A-Z0-9]", "", item)
    for item in BLOCKED_VEHICLE_FIELD_VALUES
    if re.sub(r"[^A-Z0-9]", "", item)
}


def is_blocked_vehicle_field_value(value: str | None) -> bool:
    """Return True when an extracted token is a PDF field label or blank placeholder rather than a real value."""
    if not value:
        return True
    upper = re.sub(r"\s+", " ", str(value)).strip(" :;.-_/\\").upper()
    if not upper or upper in BLOCKED_VEHICLE_FIELD_VALUES:
        return True
    alnum = re.sub(r"[^A-Z0-9]", "", upper)
    return not alnum or alnum in _BLOCKED_VEHICLE_ALNUM


_PLACEHOLDER_CUSTOMER_NAMES: frozenset[str] = frozenset({
    "",
    "valued client",
    "unknown customer",
    "unknown",
    "client",
    "customer",
    "insured",
    "na",
    "n/a",
    "none",
    "nil",
    "not stated",
    "non stated",
    "notstated",
    "nonstated",
    "not available",
    "not provided",
    "not specified",
    "none stated",
    "nil stated",
    "tba",
    "tbd",
    "pending",
    "unspecified",
    "new quotation intake",
    "quotation intake",
    "issued date",
    "issue date",
    "date of issue",
    "-",
    "--",
    "---",
})


def is_placeholder_customer_name(value: str | None) -> bool:
    """Return True when a customer/insured name is empty or a placeholder such as Not Stated / Non Stated / N/A."""
    if not value:
        return True
    cleaned = re.sub(r"\s+", " ", str(value)).strip(" :;.-_/\\")
    if not cleaned:
        return True
    low = cleaned.lower()
    compact = re.sub(r"\s+", "", low)
    if len(compact) >= 2 and len(set(compact)) == 1:
        return True
    if low in _PLACEHOLDER_CUSTOMER_NAMES or low.startswith("unspecified"):
        return True
    return is_blocked_vehicle_field_value(cleaned)


def _is_field_label_line(text: str) -> bool:
    """Detect whether a line is an adjacent PDF field label rather than a field value."""
    norm = re.sub(r"[^\w\s/&]+", "", text.lower()).strip()
    if not norm:
        return True
    if _is_subtitle_label(text) or is_blocked_vehicle_field_value(text):
        return True
    label_prefixes = (
        "vehicle make",
        "vehicle model",
        "vehicle no",
        "vehicle registration",
        "registration no",
        "reg no",
        "chassis no",
        "chassis number",
        "engine no",
        "engine number",
        "nvic",
        "occupation",
        "cubic capacity",
        "sum covered",
        "sum insured",
        "period of cover",
        "period of insurance",
        "year of manufacture",
        "year of make",
        "seating capacity",
    )
    return any(norm == p or norm.startswith(p + " ") for p in label_prefixes)
CANONICAL_COVERAGE_TYPES = [
    "THIRD PARTY FIRE AND THEFT",
    "THIRD PARTY FIRE & THEFT",
    "TPFT",
    "COMPREHENSIVE",
    "THIRD PARTY ONLY",
    "MMIP",
    "MALAYSIAN MOTOR INSURANCE POOL",
    "MALAYSIA MOTOR INSURANCE POOL",
    "THIRD PARTY",
]
DATE_RE = r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}[/-]\d{1,2}[/-]\d{1,2})\b"
MONEY_RE = r"(?:RM\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?"


def _compact_evidence(text: str, start: int, end: int) -> str:
    return re.sub(r"\s+", " ", text[max(0, start - 80) : min(len(text), end + 80)]).strip()


def score_document_type(text: str, filename: str | None = None, page_count: int | None = None) -> tuple[str, float, dict]:
    """Score and classify whether an uploaded document is an official issued Cover Note vs a Quotation.
    Returns (document_type, total_score, breakdown).
    Decision threshold: total_score >= 50 -> 'covernote', else 'quotation'.
    """
    breakdown: dict[str, float] = {}
    total_score = 0.0

    # 1. Structural Page Count Heuristic
    if page_count is not None and page_count > 0:
        if page_count in (1, 2, 3):
            breakdown["page_count_quotation"] = -25.0
            total_score -= 25.0
        elif page_count >= 5:
            breakdown["page_count_covernote"] = 35.0
            total_score += 35.0

    if filename:
        fn_clean = re.sub(r"[_\-\s]+", " ", str(filename).lower()).strip()
        # 2. Filename Cover Note indicators (+60)
        cn_fn_terms = [
            "covernote", "cover note", "e covernote", "e cover note",
            "notaperlindungan", "nota perlindungan", "sijil insurans",
            "cert of insurance", "certificate of insurance"
        ]
        has_cn_name = any(term in fn_clean for term in cn_fn_terms) or bool(
            re.search(r"(?:^|[\s_\-])cn(?:[\s_\-0-9]|$)", str(filename).lower())
        )
        if has_cn_name:
            breakdown["filename_covernote"] = 60.0
            total_score += 60.0

        # 3. Filename Quotation indicators (-60)
        quote_fn_terms = [
            "quotation", "quote", "sebut harga", "sebutharga",
            "proposal", "cadangan"
        ]
        has_quote_name = any(term in fn_clean for term in quote_fn_terms)
        if has_quote_name:
            breakdown["filename_quotation"] = -60.0
            total_score -= 60.0

    upper_sample = text[:4000].upper()

    # 4. Text Header Signatures (+30 / -30)
    cn_headers = [
        "COVER NOTE",
        "E-COVER NOTE",
        "MOTOR COVER NOTE",
        "NOTA PERLINDUNGAN",
        "SCHEDULE OF INSURANCE",
        "CERTIFICATE OF INSURANCE",
        "CERTIFICATE OF MOTOR INSURANCE",
        "SIJIL INSURANS",
        "SIJIL TAKAFUL",
        "E-CERTIFICATE",
        "OFFICIAL COVER NOTE",
        "JADUAL POLISI",
        "POLICY SCHEDULE",
        "OFFICIAL POLICY",
        "OFFICIAL RECEIPT AND SCHEDULE",
    ]
    if any(sig in upper_sample for sig in cn_headers):
        breakdown["header_covernote"] = 30.0
        total_score += 30.0

    quote_headers = [
        "QUOTATION",
        "MOTOR QUOTATION",
        "INSURANCE QUOTATION",
        "TAKAFUL QUOTATION",
        "SEBUT HARGA",
        "SEBUTHARGA",
        "CADANGAN INSURANS",
        "QUOTATION SCHEDULE",
        "PROPOSAL FORM",
        "BORANG CADANGAN",
        "CADANGAN TAKAFUL",
    ]
    if any(sig in upper_sample for sig in quote_headers):
        breakdown["header_quotation"] = -30.0
        total_score -= 30.0

    # 5. Policy Number / Cover Note Number Regex (+20)
    has_cn_num = bool(
        re.search(r"(?:(?:E-?)?COVER\s*NOTE\s*(?:NO\.?|NUMBER)|NO\.?\s*NOTA\s*PERLINDUNGAN)\s*[:#]?\s*[A-Z0-9/_\-]{5,}", upper_sample)
        or re.search(r"(?:POLICY(?:\s*SCHEDULE)?\s*(?:NO\.?|NUMBER)|NO\.?\s*POLISI)\s*[:#]?\s*[A-Z0-9/_\-]{6,}", upper_sample)
        or re.search(r"(?:CERT(?:IFICATE)?|SIJIL)\s*(?:NO\.?|NUMBER)\s*[:#]?\s*[A-Z0-9/_\-]{5,}", upper_sample)
    )
    if has_cn_num:
        breakdown["identifier_policy_no"] = 20.0
        total_score += 20.0

    # 6. Explicit Quotation Disclaimers & Validity (-25)
    quote_disclaimers = [
        "THIS IS A QUOTATION",
        "THIS IS NOT AN INSURANCE POLICY",
        "NOT AN INSURANCE POLICY",
        "NOT A POLICY",
        "QUOTATION ONLY - NOT A COVER NOTE",
        "BUKAN NOTA PERLINDUNGAN",
        "TIADA PERLINDUNGAN",
        "VALID FOR 14 DAYS",
        "VALID FOR 30 DAYS",
        "VALIDITY OF QUOTATION",
        "SUBJECT TO ACCEPTANCE",
        "INDICATIVE PREMIUM",
        "ESTIMATED PREMIUM",
        "SEBUTHARGA SAHAJA",
        "QUOTATION ONLY",
        "QUOTATION VALIDITY",
        "TARIKH SAH QUOTATION",
    ]
    if any(disc in upper_sample for disc in quote_disclaimers):
        breakdown["disclaimer_quotation"] = -25.0
        total_score -= 25.0

    # 7. Clean 1-3 page e-Cover Note structural boost (+45)
    # Prevents legitimate 1-3 page e-Cover Notes without "cn" in the filename from failing due to -25 page_count penalty.
    has_clean_cn_structure = (
        breakdown.get("header_covernote", 0.0) > 0.0
        and breakdown.get("identifier_policy_no", 0.0) > 0.0
        and breakdown.get("header_quotation", 0.0) == 0.0
        and breakdown.get("disclaimer_quotation", 0.0) == 0.0
    )
    if has_clean_cn_structure:
        breakdown["verified_covernote_structure"] = 45.0
        total_score += 45.0

    # 8. Explicit quotation disclaimer hard veto (blocks misnamed CoverNote_*.pdf quotations)
    if breakdown.get("disclaimer_quotation", 0.0) < 0.0 and not has_clean_cn_structure:
        breakdown["quotation_disclaimer_veto"] = 1.0
        doc_type = "quotation"
        return doc_type, total_score, breakdown

    doc_type = "covernote" if total_score >= 50.0 else "quotation"
    return doc_type, total_score, breakdown


def detect_is_covernote(text: str, filename: str | None = None, page_count: int | None = None) -> bool:
    """Classify whether an uploaded document is an official issued Cover Note / Policy Schedule vs a Quotation."""
    doc_type, _score, _breakdown = score_document_type(text=text, filename=filename, page_count=page_count)
    return doc_type == "covernote"


def classify_document_type(
    text: str,
    filename: str | None = None,
    page_count: int | None = None,
    gemini_doc_type: str | None = None,
    existing_doc_type: str | None = None,
    manual_override: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Two-eye fusion combining deterministic document scoring and Gemini Vision classification."""
    override_norm = str(manual_override or "").strip().lower()
    if override_norm in {"covernote", "quotation"}:
        return override_norm, {
            "source": "manual_override",
            "confidence": "high",
            "uncertain": False,
            "score": None,
            "breakdown": {},
            "gemini_doc_type": gemini_doc_type,
        }

    det_type, score, breakdown = score_document_type(text=text, filename=filename, page_count=page_count)
    gem_norm_raw = str(gemini_doc_type or "").strip().lower()
    gem_norm = gem_norm_raw if gem_norm_raw in {"covernote", "quotation"} else None
    has_veto = bool(breakdown.get("quotation_disclaimer_veto"))

    if str(existing_doc_type or "").strip().lower() == "covernote":
        return "covernote", {
            "source": "explicit_covernote_slot",
            "confidence": "medium" if has_veto else "high",
            "uncertain": has_veto,
            "score": score,
            "breakdown": breakdown,
            "gemini_doc_type": gem_norm,
        }

    if has_veto:
        return "quotation", {
            "source": "deterministic_veto",
            "confidence": "high",
            "uncertain": gem_norm == "covernote",
            "score": score,
            "breakdown": breakdown,
            "gemini_doc_type": gem_norm,
        }

    if det_type == "covernote":
        if gem_norm == "quotation":
            # Deterministic thinks covernote, Gemini says quotation -> only trust covernote if overwhelming deterministic proof
            final = "covernote" if score >= 70.0 else "quotation"
            return final, {
                "source": "disagreement_resolution",
                "confidence": "low",
                "uncertain": True,
                "score": score,
                "breakdown": breakdown,
                "gemini_doc_type": gem_norm,
            }
        return "covernote", {
            "source": "deterministic_and_gemini" if gem_norm == "covernote" else "deterministic",
            "confidence": "high",
            "uncertain": False,
            "score": score,
            "breakdown": breakdown,
            "gemini_doc_type": gem_norm,
        }

    # det_type == "quotation"
    if gem_norm == "covernote":
        if score >= 25.0 and breakdown.get("disclaimer_quotation", 0.0) == 0.0:
            return "covernote", {
                "source": "gemini_promoted_borderline",
                "confidence": "medium",
                "uncertain": False,
                "score": score,
                "breakdown": breakdown,
                "gemini_doc_type": gem_norm,
            }
        return "quotation", {
            "source": "disagreement_resolution",
            "confidence": "low",
            "uncertain": True,
            "score": score,
            "breakdown": breakdown,
            "gemini_doc_type": gem_norm,
        }

    return "quotation", {
        "source": "deterministic_and_gemini" if gem_norm == "quotation" else "deterministic",
        "confidence": "high",
        "uncertain": False,
        "score": score,
        "breakdown": breakdown,
        "gemini_doc_type": gem_norm,
    }


def _page_for_offset(page_text: list[dict], offset: int) -> int | None:
    cursor = 0
    for page in page_text:
        text = page.get("text", "")
        next_cursor = cursor + len(text) + 1
        if cursor <= offset <= next_cursor:
            return int(page.get("page", 1))
        cursor = next_cursor
    return None


def _add(results: dict[str, list[CandidateValue]], field: str, value: str | None, source: str, score: float, text: str, start: int, end: int, page_text: list[dict]) -> None:
    if value is None:
        return
    cleaned = re.sub(r"\s+", " ", value).strip(" :;.-_/\\")
    if not cleaned:
        return
    if field in {"quotation_reference", "quotation_ref", "roadtax", "road_tax"}:
        return
    if field == "customer_name":
        upper_c = cleaned.upper()
        if any(bad in upper_c for bad in ["NAMA EJEN", "AGENT", "NO. AKAUN", "ACCOUNT NO", "RISKLOCKER", "BROKER", "AGENCY", "INSURANCE", "TAKAFUL", "SUM INSURED"]):
            return
    if field == "vehicle_no":
        from app.services.vehicle_tracking_service import is_valid_malaysian_plate

        cleaned = re.sub(r"\s+", "", cleaned).strip(" .:;-")
        if (
            not cleaned
            or len(cleaned) < 2
            or cleaned.startswith("RM")
            or is_blocked_vehicle_field_value(cleaned)
            or not is_valid_malaysian_plate(cleaned)
        ):
            return
    if field in {"car_brand", "car_model"}:
        if len(cleaned) <= 1 or cleaned in {"&", "AND", "-"} or is_blocked_vehicle_field_value(cleaned):
            return
    if field in {"engine_no", "chassis_no"}:
        alnum_id = re.sub(r"[^A-Za-z0-9]", "", cleaned)
        if not alnum_id or is_blocked_vehicle_field_value(cleaned):
            return
        if field == "chassis_no" and len(alnum_id) < 5:
            return
        if field == "engine_no" and len(alnum_id) < 3:
            return
    if field in MONEY_FIELDS:
        normalized_money = normalize_money(cleaned)
        if normalized_money is None:
            return
        cleaned = normalized_money
    if field == "ncd_percent":
        ncd_match = re.search(r"\b(\d{1,2}(?:\.\d+)?)\s*%", cleaned)
        if not ncd_match and source not in {"label_nearby", "label_percent"}:
            ncd_match = re.search(r"^\s*(\d{1,2}(?:\.\d+)?)\s*$", cleaned)
        if not ncd_match:
            return
        try:
            ncd_num = float(ncd_match.group(1))
        except ValueError:
            return
        if not (0.0 <= ncd_num <= 55.0):
            return
        cleaned = ncd_match.group(1)
    if field == "coverage_type":
        cleaned = cleaned.replace("Cover Type", "").replace("Jenis Perlindungan", "").strip(" :/-")
        upper_c = cleaned.upper()
        if any(k in upper_c for k in ["THIRD PARTY FIRE", "FIRE AND THEFT", "FIRE & THEFT", "TPFT"]):
            cleaned = "Third Party Fire & Theft"
        elif any(k in upper_c for k in ["COMPREHENSIVE", "KOMPREHENSIF"]):
            cleaned = "Comprehensive"
        elif any(k in upper_c for k in ["MMIP", "MALAYSIAN MOTOR INSURANCE POOL", "MALAYSIA MOTOR INSURANCE POOL", "COVER NOTE", "COVERNOTE", "THIRD PARTY ONLY", "THIRD PARTY"]):
            cleaned = "Third Party"
        else:
            cleaned = "Comprehensive" if not cleaned or "PERLINDUNGAN" in upper_c else cleaned
    if field == "engine_cc":
        from app.domain.motor.vehicle_capacity import VehicleCapacityParser

        allow_bare = source in {
            "2d_spatial_alignment",
            "semantic_label",
            "label_nearby",
            "profile_header",
            "gemini_vision",
            "gemini_multimodal",
        }
        parsed = VehicleCapacityParser.extract_from_text(cleaned)
        if parsed is None and allow_bare:
            parsed = VehicleCapacityParser.parse(cleaned, allow_bare_number=True)
        if parsed is None:
            return
        cleaned = parsed.format_canonical()
    if field in {"cover_start_date", "cover_end_date", "issue_date", "valid_until"}:
        norm_date = normalize_date(cleaned)
        if not norm_date:
            return
        cleaned = norm_date
    results[field].append(
        CandidateValue(
            field=field,
            value=cleaned,
            source_method=source,
            score=score,
            page=_page_for_offset(page_text, start),
            evidence=_compact_evidence(text, start, end),
        )
    )


def _add_static(results: dict[str, list[CandidateValue]], field: str, value: str | None, source: str, score: float, evidence: str, text: str, page_text: list[dict]) -> None:
    start = max(0, text.find(evidence[:40])) if evidence else 0
    end = start + len(evidence)
    _add(results, field, value, source, score, text, start, end, page_text)


def _dates(segment: str) -> list[str]:
    return [match.group(0) for match in re.finditer(DATE_RE, segment)]


def _money(segment: str) -> list[str]:
    return [match.group(0) for match in re.finditer(MONEY_RE, segment)]


def _to_money_flt(val: str | None) -> float:
    if not val:
        return 0.0
    clean = re.sub(r"[^\d.]", "", val)
    try:
        return float(clean) if clean else 0.0
    except ValueError:
        return 0.0


def _rm_money(segment: str) -> list[str]:
    return [match.group(0) for match in re.finditer(r"RM\s*\d{1,3}(?:,\d{3})*(?:\.\d{2})?", segment, re.IGNORECASE)]


def _add_2d_spatial_candidates(
    words: list[dict],
    results: dict[str, list[CandidateValue]],
    page_text: list[dict],
) -> None:
    """Extract tabular line items via 2D horizontal word coordinate alignment."""
    if not words:
        return

    targets = [
        ("basic_premium_vehicle", [["basic", "premium"], ["premium", "asas"], ["basic", "contribution"], ["caruman", "asas"], ["sumbangan", "asas"]], 50.0),
        ("gross_premium", [["gross", "premium"], ["premium", "kasar"], ["gross", "contribution"]], 50.0),
        ("total_amount", [["total", "payable"], ["total", "amount"], ["amount", "payable"], ["total", "/", "jumlah"], ["total", "contribution", "payable"], ["total", "contribution"], ["total", "payable", "perlu", "dibayar"]], 50.0),
        ("optional_cover_amount", [["extra", "benefit"], ["manfaat", "tambahan"], ["total", "optional"]], 0.0),
        ("service_tax", [["service", "tax"], ["cukai", "perkhidmatan"]], 0.0),
        ("stamp_duty", [["stamp", "duty"], ["duti", "setem"], ["setem", "hasil"]], 0.0),
        ("excess_amount", [["policy", "excess"], ["ekses", "polisi"], ["voluntary", "excess"], ["excess"]], 0.0),
        ("compulsory_excess", [["compulsory", "excess"], ["ekses", "wajib"], ["ekses", "mandatori"]], 0.0),
    ]

    pages: dict[int, list[dict]] = {}
    for w in words:
        p = int(w.get("page", 1))
        pages.setdefault(p, []).append(w)

    for p, p_words in pages.items():
        sorted_words = sorted(p_words, key=lambda x: (round(float(x.get("top", 0)), 1), float(x.get("x0", 0))))

        for field, token_groups, min_amt in targets:
            if results.get(field):
                if any(c.source_method == "2d_spatial_alignment" for c in results[field]):
                    continue
            for group in token_groups:
                found_for_field = False
                for i, w in enumerate(sorted_words):
                    first_tok = group[0]
                    if str(w.get("text", "")).lower().strip(" :*") == first_tok:
                        w_top = float(w.get("top", 0))
                        matched = True
                        last_x1 = float(w.get("x1", 0))
                        for offset, tok in enumerate(group[1:], 1):
                            if i + offset >= len(sorted_words):
                                matched = False
                                break
                            next_w = sorted_words[i + offset]
                            if abs(float(next_w.get("top", 0)) - w_top) > 5.0 or str(next_w.get("text", "")).lower().strip(" :*") != tok:
                                matched = False
                                break
                            last_x1 = float(next_w.get("x1", 0))

                        if matched:
                            if field == "basic_premium_vehicle":
                                if i > 0 and abs(float(sorted_words[i - 1].get("top", 0)) - w_top) <= 5.0:
                                    prev_txt = str(sorted_words[i - 1].get("text", "")).lower()
                                    if prev_txt in ("trailer", "treler"):
                                        continue
                            if field == "excess_amount":
                                row_all_words = [
                                    rw for rw in sorted_words
                                    if abs(float(rw.get("top", 0)) - w_top) <= 5.0
                                ]
                                row_full_str = " ".join(str(rw.get("text", "")) for rw in row_all_words).lower()
                                if any(k in row_full_str for k in ("compulsory", "wajib", "mandatori", "under 21", "bawah 21", "provisional")):
                                    continue

                            row_words = [
                                rw for rw in sorted_words
                                if abs(float(rw.get("top", 0)) - w_top) <= 5.0
                                and float(rw.get("x0", 0)) >= last_x1 - 2.0
                            ]
                            row_str = " ".join(str(rw.get("text", "")) for rw in row_words)
                            row_str_no_date = re.sub(DATE_RE, "", row_str)
                            row_str_no_date = re.sub(r"\(\d+(?:\.\d+)?\s*%\)|\d+(?:\.\d+)?\s*%", "", row_str_no_date)
                            m = re.findall(r"(?:RM\s*)?([\d,]+\.\d{2})", row_str_no_date)
                            if m:
                                for amt_str in reversed(m):
                                    clean_val = amt_str.replace(",", "").strip()
                                    try:
                                        val = float(clean_val)
                                        if val >= min_amt:
                                            cand = CandidateValue(
                                                field=field,
                                                value=clean_val,
                                                source_method="2d_spatial_alignment",
                                                score=0.98,
                                                page=p,
                                                evidence=f"2D alignment ({' '.join(group)} -> {amt_str})",
                                            )
                                            results.setdefault(field, []).insert(0, cand)
                                            found_for_field = True
                                            break
                                    except ValueError:
                                        continue
                        if found_for_field:
                            break
                if found_for_field:
                    break

    _add_2d_spatial_vehicle_capacity(pages, results)


_SPATIAL_CAP_STOP_TOKENS = frozenset({
    "seating", "seat", "seats", "tempat", "duduk", "pemandu", "penumpang",
    "chassis", "engine", "enjin", "casis", "year", "tahun", "trailer", "treler",
    "sum", "insured", "jumlah", "make", "model", "buatan", "vehicle", "registration",
})

_SPATIAL_CAP_HEADERS: tuple[tuple[tuple[str, ...], str | None], ...] = (
    (("c.c", "/", "watts"), None),
    (("cc", "/", "watts"), None),
    (("c.c/watts",), None),
    (("cubic", "capacity"), "CC"),
    (("engine", "capacity"), None),
    (("keupayaan", "enjin"), None),
    (("keupayaan", "motor"), None),
    (("motor", "output"), None),
    (("motor", "power"), None),
    (("kuasa", "motor"), None),
    (("carrying", "capacity"), None),
    (("laden", "weight"), None),
    (("gross", "vehicle", "weight"), None),
    (("berat", "dengan", "muatan"), "KG"),
    (("berat", "tanpa", "muatan"), "KG"),
    (("tonnage",), "TON"),
    (("bdm",), "KG"),
    (("btm",), "KG"),
    (("gvw",), "KG"),
    (("c.c.",), "CC"),
    (("capacity",), None),
)


def _add_2d_spatial_vehicle_capacity(
    pages: dict[int, list[dict]],
    results: dict[str, list[CandidateValue]],
) -> None:
    """Extract engine capacity / BDM KG / tonnage / EV kW-W via 2D PyMuPDF word bounding boxes."""
    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    for p, p_words in pages.items():
        sorted_words = sorted(p_words, key=lambda x: (round(float(x.get("top", 0)), 1), float(x.get("x0", 0))))
        for group, unit_hint in _SPATIAL_CAP_HEADERS:
            for i, w in enumerate(sorted_words):
                tok0 = str(w.get("text", "")).lower().strip(" :-*")
                if tok0 != group[0]:
                    continue
                w_top = float(w.get("top", 0))
                w_x0 = float(w.get("x0", 0))
                last_x1 = float(w.get("x1", 0))
                last_bot = float(w.get("bottom", w_top + 10.0))
                matched = True
                for offset, tok in enumerate(group[1:], 1):
                    if i + offset >= len(sorted_words):
                        matched = False
                        break
                    nw = sorted_words[i + offset]
                    if abs(float(nw.get("top", 0)) - w_top) > 5.0 or str(nw.get("text", "")).lower().strip(" :-*") != tok:
                        matched = False
                        break
                    last_x1 = float(nw.get("x1", 0))
                    last_bot = max(last_bot, float(nw.get("bottom", w_top + 10.0)))
                if not matched:
                    continue

                # Skip if label itself sits inside a seating/passenger phrase
                left_ctx = " ".join(
                    str(rw.get("text", ""))
                    for rw in sorted_words[max(0, i - 4) : i]
                    if abs(float(rw.get("top", 0)) - w_top) <= 5.0
                ).lower()
                if any(k in left_ctx for k in ("seating", "passenger", "tempat duduk", "muatan tempat")):
                    continue

                # 1. Horizontal same-row scan (stop before adjacent column label)
                row_tokens: list[str] = []
                for rw in sorted_words:
                    if abs(float(rw.get("top", 0)) - w_top) <= 6.0 and float(rw.get("x0", 0)) >= last_x1 - 2.0:
                        txt = str(rw.get("text", "")).strip()
                        if not txt or txt == ":":
                            continue
                        low_t = txt.lower().strip(" :-/")
                        if low_t in _SPATIAL_CAP_STOP_TOKENS and row_tokens:
                            break
                        if low_t in {"seating", "tempat", "duduk", "pemandu", "passenger"}:
                            break
                        row_tokens.append(txt)
                        if len(row_tokens) >= 6:
                            break
                row_str = " ".join(row_tokens)
                parsed = VehicleCapacityParser.extract_from_text(row_str)
                if parsed is None and row_str:
                    first_two = " ".join(row_tokens[:2])
                    parsed = VehicleCapacityParser.parse(first_two, explicit_unit=unit_hint, allow_bare_number=True)
                    if parsed is None and row_tokens:
                        parsed = VehicleCapacityParser.parse(row_tokens[0], explicit_unit=unit_hint, allow_bare_number=True)

                # 2. Vertical column-header scan (value directly below header cell within x-column)
                if parsed is None:
                    col_words = [
                        rw
                        for rw in sorted_words
                        if float(rw.get("top", 0)) > last_bot - 2.0
                        and float(rw.get("top", 0)) <= last_bot + 42.0
                        and float(rw.get("x1", 0)) >= w_x0 - 14.0
                        and float(rw.get("x0", 0)) <= last_x1 + 28.0
                    ]
                    if col_words:
                        first_row_top = float(col_words[0].get("top", 0))
                        cell_words = [cw for cw in col_words if abs(float(cw.get("top", 0)) - first_row_top) <= 6.0]
                        cell_str = " ".join(str(cw.get("text", "")).strip() for cw in cell_words if str(cw.get("text", "")).strip())
                        parsed = VehicleCapacityParser.extract_from_text(cell_str)
                        if parsed is None and cell_str:
                            parsed = VehicleCapacityParser.parse(cell_str, explicit_unit=unit_hint, allow_bare_number=True)

                if parsed is not None:
                    canon = parsed.format_canonical()
                    results.setdefault("engine_cc", []).insert(
                        0,
                        CandidateValue(
                            field="engine_cc",
                            value=canon,
                            source_method="2d_spatial_alignment",
                            score=0.96,
                            page=p,
                            evidence=f"2D capacity ({' '.join(group)} -> {canon})",
                        ),
                    )
                    return


def _clean_model(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" :-")


def _lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]


BILINGUAL_SUBTITLE_LABELS = {
    "pihak diinsuranskan", "no pendaftaran kenderaan", "tahun diperbuat", "no enjin",
    "no casis", "no casis treler", "lebihan", "ekses", "ekses polisi", "nilai yang dipersetujui",
    "jumlah diinsuranskan", "jumlah treler diinsuranskan", "kelas kenderaan", "jenis perlindungan",
    "sewa beli", "premium asas", "semua pemandu", "premium treler", "dtt", "tarikh berkuatkuasa dtt",
    "manfaat tambahan", "buatan & jenis badan", "keupayaan enjin", "muatan tempat duduk termasuk pemandu",
    "muatan tempat duduk", "tempat duduk termasuk pemandu", "tempat duduk", "bilangan tempat duduk", "kapasiti tempat duduk",
    "premium kasar", "cukai perkhidmatan", "setem hasil", "pemandu yang diberi kuasa",
    "jumlah", "akta", "tarikh dikeluarkan", "kawasan geografi", "perniagaan/pekerjaan",
    "no k/p baru/no pendaftaran perniagaan", "no k/p", "no perakuan pendaftaran", "no perakuan",
    "no treler", "no quotation", "no. quotation", "no. akaun / nama ejen", "no akaun", "nama ejen",
    "dipersetujui", "nilai yang", "jumlah diinsuranskan nilai yang"
}


def _is_subtitle_label(text: str) -> bool:
    norm = re.sub(r"[^\w\s/&]+", "", text.lower()).strip()
    if norm in BILINGUAL_SUBTITLE_LABELS:
        return True
    return any(norm == l or norm.startswith(l + " ") or norm.endswith(" " + l) or l in norm for l in BILINGUAL_SUBTITLE_LABELS)


def _clean_code_value(value: str) -> str:
    cleaned = re.split(r"(?i)\s+(?:gross premium|premium kasar|service tax|cukai perkhidmatan|stamp duty|setem hasil|total|jumlah)\b", value)[0].strip()
    return cleaned


def _next_value(lines: list[str], index: int, *, stop_on_field_label: bool = False) -> str:
    for candidate in lines[index + 1 : index + 8]:
        stripped = candidate.strip()
        if not stripped or stripped in {":", "-", "RM", "-/-"}:
            continue
        if _is_subtitle_label(stripped):
            continue
        if stop_on_field_label:
            if _is_field_label_line(stripped):
                return ""
            return _clean_code_value(stripped)
        return _clean_code_value(stripped)
    return ""


def _line_value(line: str, lines: list[str], index: int, *, field: str | None = None) -> str:
    strict_single_line = field in {"vehicle_no", "car_brand", "car_model", "chassis_no", "engine_no"}
    if ":" in line:
        tail = line.split(":", 1)[1].strip()
        if tail and not _is_subtitle_label(tail) and not (strict_single_line and _is_field_label_line(tail)):
            if field == "car_model":
                parts = re.split(r"\s{2,}|(?i:\b(?:vehicle|chassis|engine|year|reg(?:ist|istration)?|premium|ncd|nvic|occupation|cubic|sum|period)\b[\s\-:])", tail)
            else:
                parts = re.split(r"\s{2,}|(?i:\b(?:car|model|vehicle|chassis|engine|year|reg(?:ist|istration)?|premium|ncd|nvic|occupation|cubic|sum|period)\b[\s\-:])", tail)
            raw = parts[0].strip() if parts else tail
            if strict_single_line and _is_field_label_line(raw):
                return ""
            return _clean_code_value(raw)
        if strict_single_line:
            return _next_value(lines, index, stop_on_field_label=True)
    return _next_value(lines, index, stop_on_field_label=strict_single_line)


def _offset(text: str, needle: str) -> int:
    index = text.find(needle)
    return max(0, index)


def _add_line_value(
    results: dict[str, list[CandidateValue]],
    field: str,
    value: str,
    source: str,
    score: float,
    line: str,
    text: str,
    page_text: list[dict],
) -> None:
    start = _offset(text, line)
    _add(results, field, value, source, score, text, start, start + len(line), page_text)


def _semantic_label_map() -> list[tuple[str, str]]:
    return [
        ("applicant", "customer_name"),
        ("insured name", "customer_name"),
        ("the insured", "customer_name"),
        ("the insured / pihak diinsuranskan", "customer_name"),
        ("participant name", "customer_name"),
        ("participant", "customer_name"),
        ("name", "customer_name"),
        ("date of issue / time", "issue_date"),
        ("tarikh dikeluarkan / waktu", "issue_date"),
        ("tarikh dikeluarkan", "issue_date"),
        ("tarikh cadangan atau pengisytiharan", "issue_date"),
        ("tarikh sebutharga", "issue_date"),
        ("tarikh sebut harga", "issue_date"),
        ("quotation date", "issue_date"),
        ("quote date", "issue_date"),
        ("issued date", "issue_date"),
        ("issue date", "issue_date"),
        ("date of issue", "issue_date"),
        ("date issued", "issue_date"),
        ("printed date", "issue_date"),
        ("date printed", "issue_date"),
        ("tarikh dicetak", "issue_date"),
        ("date generated", "issue_date"),
        ("date", "issue_date"),
        ("this quotation will expire on", "valid_until"),
        ("quotation will expire on", "valid_until"),
        ("expire on", "valid_until"),
        ("expiry date", "valid_until"),
        ("tarikh luput", "valid_until"),
        ("valid until", "valid_until"),
        ("validity period", "valid_until"),
        ("validity", "valid_until"),
        ("sah sehingga", "valid_until"),
        ("vehicle registration number", "vehicle_no"),
        ("registration no", "vehicle_no"),
        ("vehicle no", "vehicle_no"),
        ("regist. no", "vehicle_no"),
        ("regist no", "vehicle_no"),
        ("reg. no", "vehicle_no"),
        ("reg no", "vehicle_no"),
        ("vehicle make", "car_brand"),
        ("make", "car_brand"),
        ("make & type of body", "car_model"),
        ("vehicle model", "car_model"),
        ("make & model", "car_model"),
        ("model", "car_model"),
        ("year of manufactured", "vehicle_year"),
        ("year of manufacture", "vehicle_year"),
        ("year of make", "vehicle_year"),
        ("year", "vehicle_year"),
        ("c.c / watts", "engine_cc"),
        ("c.c/watts", "engine_cc"),
        ("cc / watts", "engine_cc"),
        ("c.c.", "engine_cc"),
        ("tonnage", "engine_cc"),
        ("bdm", "engine_cc"),
        ("btm", "engine_cc"),
        ("berat dengan muatan", "engine_cc"),
        ("berat tanpa muatan", "engine_cc"),
        ("carrying capacity", "engine_cc"),
        ("laden weight", "engine_cc"),
        ("gross vehicle weight", "engine_cc"),
        ("gvw", "engine_cc"),
        ("motor output", "engine_cc"),
        ("motor power", "engine_cc"),
        ("kuasa motor", "engine_cc"),
        ("engine capacity", "engine_cc"),
        ("cubic capacity", "engine_cc"),
        ("keupayaan enjin", "engine_cc"),
        ("capacity", "engine_cc"),
        ("chassis number", "chassis_no"),
        ("chassis no", "chassis_no"),
        ("engine/motor no", "engine_no"),
        ("engine no", "engine_no"),
        ("sum covered (rm)", "coverage_amount"),
        ("sum covered", "coverage_amount"),
        ("vehicle agreed value", "coverage_amount"),
        ("est. value incl. accessories & spare parts", "coverage_amount"),
        ("sum insured (agreed value)", "coverage_amount"),
        ("vehicle sum insured", "coverage_amount"),
        ("sum insured", "coverage_amount"),
        ("jumlah diinsuranskan (nilai yang dipersetujui)", "coverage_amount"),
        ("jumlah diinsuranskan", "coverage_amount"),
        ("cover type", "coverage_type"),
        ("coverage type", "coverage_type"),
        ("class of vehicle", "vehicle_class"),
        ("scope of cover", "coverage_type"),
        ("takaful scheme", "coverage_type"),
        ("product type", "product_name"),
        ("basic contribution", "basic_premium_vehicle"),
        ("basic premium", "basic_premium_vehicle"),
        ("premium asas", "basic_premium_vehicle"),
        ("sumbangan asas", "basic_premium_vehicle"),
        ("gross contribution", "premium"),
        ("gross premium", "premium"),
        ("premium kasar", "premium"),
        ("total contribution payable", "total_amount"),
        ("total payable", "total_amount"),
        ("total / jumlah", "total_amount"),
        ("total", "total_amount"),
        ("stamp duty", "stamp_duty"),
        ("duti setem", "stamp_duty"),
        ("setem hasil", "stamp_duty"),
        ("sst", "service_tax"),
        ("service tax", "service_tax"),
        ("cukai perkhidmatan", "service_tax"),
        ("voluntary excess", "excess_amount"),
        ("excess all claims", "excess_amount"),
        ("excess amount", "excess_amount"),
        ("*excess amount", "excess_amount"),
        ("policy excess", "excess_amount"),
        ("excess lebihan", "excess_amount"),
        ("excess / lebihan", "excess_amount"),
        ("excess", "excess_amount"),
        ("lebihan", "excess_amount"),
        ("ekses", "excess_amount"),
        ("ekses polisi", "excess_amount"),
        ("compulsory excess", "compulsory_excess"),
        ("ekses wajib", "compulsory_excess"),
        ("ekses mandatori", "compulsory_excess"),
    ]


def _add_period_of_cover(text: str, lines: list[str], page_text: list[dict], results: dict[str, list[CandidateValue]]) -> None:
    date_token_pat = r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{1,2}\s+[a-zA-Z]{3,9}\s+\d{4}|\d{1,2}-[a-zA-Z]{3,9}-\d{4})"
    patterns = [
        # Catch: Period of Insurance / Insurans / Cover / Takaful, Tempoh Insurans / Takaful / Perlindungan
        rf"(?i)(?:period\s+of\s+(?:insurans?|insurance|cover|takaful)|tempoh\s+(?:insurans?|takaful|perlindungan)|cover\s+period)\s*:?\s*(?:from\s*|drpd\s*|dari\s*)?(?P<start>{date_token_pat})\s*(?:until|sehingga|to|till|hingga|-)\s*(?:to\s*|hingga\s*)?(?P<end>{date_token_pat})",
        rf"(?i)period\s+of\s+(?:insurans?|insurance)\s*:?\s*(?:from\s*)?(?P<start>{date_token_pat})\s*(?:until|to|-|till)\s*(?P<end>{date_token_pat})",
        rf"(?i)tempoh\s+insurans?\s*:?\s*(?:dari\s*)?(?P<start>{date_token_pat})\s*(?:sehingga|hingga|to|-)\s*(?P<end>{date_token_pat})",
        rf"(?i)(?:from|drpd|dari)\s*(?P<start>{date_token_pat})\s*(?:until|sehingga|to|till|hingga|-)\s*(?P<end>{date_token_pat})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            _add(results, "cover_start_date", match.group("start"), "semantic_cover_period", 0.98, text, match.start(), match.end(), page_text)
            _add(results, "cover_end_date", match.group("end"), "semantic_cover_period", 0.98, text, match.start(), match.end(), page_text)
            return

    cover_keywords = {
        "period of cover", "cover period", "period of takaful", "period of insurance",
        "period of insurans", "period of insuran", "tempoh insurans", "tempoh insuran",
        "tempoh takaful", "tempoh perlindungan"
    }
    for index, line in enumerate(lines):
        norm_line = line.lower().strip(" :-")
        if any(norm_line == kw or norm_line.startswith(kw) or f" {kw}" in norm_line for kw in cover_keywords):
            # Check context across the next few lines
            context_block = " ".join(lines[index : min(len(lines), index + 4)])
            dates = _dates(context_block)
            if len(dates) >= 2:
                _add_line_value(results, "cover_start_date", dates[0], "semantic_cover_period", 0.96, line, text, page_text)
                _add_line_value(results, "cover_end_date", dates[1], "semantic_cover_period", 0.96, line, text, page_text)
                return
            value = _next_value(lines, index)
            dates = _dates(value)
            if len(dates) >= 2:
                _add_line_value(results, "cover_start_date", dates[0], "semantic_cover_period", 0.96, line, text, page_text)
                _add_line_value(results, "cover_end_date", dates[1], "semantic_cover_period", 0.96, line, text, page_text)
                return


def _add_semantic_label_values(text: str, page_text: list[dict], results: dict[str, list[CandidateValue]]) -> None:
    lines = _lines(text)
    _add_period_of_cover(text, lines, page_text, results)
    label_map = _semantic_label_map()
    for index, line in enumerate(lines):
        normalized = line.lower().strip(" :-")
        has_colon = ":" in line
        head = line.split(":", 1)[0].lower().strip(" :-") if has_colon else ""
        for label, field in label_map:
            if field == "excess_amount":
                # Reject any line or label that belongs to instructional/narrative clauses
                if any(k in head or k in normalized for k in ["compulsory", "wajib", "mandatori", "is applicable", "shall be borne", "under 21", "bawah 21", "provisional", "percubaan", "learner", "sementara", "if you", "increase to", "penalty", "in the event"]):
                    continue
            if field == "compulsory_excess" and any(k in head or k in normalized for k in ["policy", "polisi", "voluntary"]):
                continue
            if field == "engine_cc" and any(k in head or k in normalized for k in ("seating", "passenger", "seat", "tempat duduk", "pemandu", "penumpang")):
                continue
            if field == "issue_date":
                if any(
                    k in head or k in normalized
                    for k in (
                        "effective", "start", "expiry", "valid until", "validity",
                        "sah sehingga", "tarikh luput", "birth", "lahir",
                        "period of", "tempoh", "ncd", "berkuatkuasa",
                    )
                ):
                    continue
                if label == "date" and (head != "date" if has_colon else normalized != "date"):
                    continue
            matched = False
            if has_colon:
                matched = head == label or head.endswith(label) or head.startswith(label)
            else:
                matched = normalized == label or normalized.startswith(f"{label} ") or normalized.endswith(f" {label}") or normalized.endswith(label) or f" {label} " in normalized or f" {label}:" in normalized
            if matched:
                value = _line_value(line, lines, index, field=field)
                if field == "engine_cc" and value:
                    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

                    val_stripped = value.strip()
                    if (
                        label in {"c.c / watts", "c.c/watts", "cc / watts", "c.c.", "motor output", "motor power", "kuasa motor"}
                        and re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", val_stripped)
                    ):
                        raw_num = float(val_stripped.replace(",", ""))
                        if 16_000.0 < raw_num <= 2_500_000.0:
                            kw_val = raw_num / 1000.0
                            value = f"{int(kw_val) if kw_val == int(kw_val) else kw_val:.1f} kW" if kw_val != int(kw_val) else f"{int(kw_val)} kW"
                    hint_u = (
                        "TON" if label == "tonnage"
                        else "KG" if label in {"bdm", "btm", "berat dengan muatan", "berat tanpa muatan"}
                        else "CC" if label in {"c.c.", "cubic capacity"}
                        else None
                    )
                    parsed_sem = VehicleCapacityParser.extract_from_text(value) or VehicleCapacityParser.parse(
                        value, explicit_unit=hint_u, allow_bare_number=True
                    )
                    value = parsed_sem.format_canonical() if parsed_sem else ""
                if field == "excess_amount":
                    # Check if forward value is from a narrative disclaimer sentence
                    narrative_fwd = False
                    for fwd_line in lines[index : min(len(lines), index + 4)]:
                        if any(k in fwd_line.lower() for k in ["is applicable", "under 21", "shall be borne", "provisional", "learner", "holding", "unnamed driver"]):
                            narrative_fwd = True
                            break
                    # For inverted table layouts (e.g. Sompo: '0.00' \n 'RM' \n 'Voluntary Excess')
                    prev_val = None
                    for pi in range(index - 1, max(-1, index - 4), -1):
                        p_line = lines[pi].strip()
                        if p_line in ("RM", "MYR", ":"):
                            continue
                        m_prev = re.search(r"^\s*(?:RM|MYR)?\s*([\d,]+(?:\.\d{2})?)\s*(?:RM|MYR)?\s*$", p_line, re.IGNORECASE)
                        if m_prev:
                            prev_val = m_prev.group(1)
                            break
                    if narrative_fwd:
                        value = prev_val or "0.00"
                    elif prev_val is not None and (not value or value in ("400.00", "400")):
                        value = prev_val
                if field == "valid_until":
                    dates = _dates(value)
                    value = dates[0] if dates else value.replace("Until", "").strip(" ()")
                if field == "coverage_amount" and "market value" in value.lower():
                    money_values = _money(value)
                    value = money_values[0] if money_values else value
                if field == "vehicle_no":
                    # Ignore values like '-UNREGISTERED-' or currency-like tokens
                    if "unregistered" in value.lower() or value.upper().startswith("RM"):
                        continue
                if field == "quotation_no":
                    clean_q = re.sub(r"^[\s:\-]+", "", value).strip()
                    m_q = re.search(r"([A-Za-z0-9][A-Za-z0-9\-_/]{4,35})", clean_q)
                    if m_q and not clean_q.upper().startswith("RL26") and not clean_q.upper().startswith("RL-"):
                        value = m_q.group(1).strip()
                    else:
                        continue
                if value:
                    _add_line_value(results, field, value, "semantic_label_value", 0.94, line, text, page_text)


def _add_contribution_rows(text: str, page_text: list[dict], results: dict[str, list[CandidateValue]]) -> None:
    lines = _lines(text)
    def row_amount(index: int) -> str | None:
        line = lines[index]
        if "www." in line.lower() or "head office" in line.lower():
            return None
        cleaned_line = re.sub(DATE_RE, "", line)
        cleaned_line = re.sub(r"\(\d+(?:\.\d+)?\s*%\)|\d+(?:\.\d+)?\s*%", "", cleaned_line)
        line_money = _money(cleaned_line)
        if line_money:
            return line_money[0]
        for candidate in lines[index + 1 : min(len(lines), index + 4)]:
            if candidate.strip().upper() in ("RM", "MYR", ":", "-"):
                continue
            cand_lower = candidate.lower()
            if any(k in cand_lower for k in ("effective date", "tarikh berkuatkuasa", "date of issue", "period of", "tempoh", "validity")):
                continue
            cand_clean = re.sub(DATE_RE, "", candidate)
            cand_clean = re.sub(r"\(\d+(?:\.\d+)?\s*%\)|\d+(?:\.\d+)?\s*%", "", cand_clean)
            values = _money(cand_clean)
            if values:
                return values[0]
        return None

    for index, line in enumerate(lines):
        lower = line.lower().strip(" :-")
        window = " ".join(lines[index : index + 5])
        money_values = _money(re.sub(r"\(\d+(?:\.\d+)?\s*%\)", "", window))
        if (
            "ncd" in lower
            or "ncb" in lower
            or "no-claim-discount" in lower
            or "no claim discount" in lower
            or "no-claim-bonus" in lower
            or "no claim bonus" in lower
            or "non claim" in lower
            or "dtt" in lower
            or "diskaun tanpa tuntutan" in lower
        ):
            is_toc_or_wording = bool(
                re.match(r"^(?:section\s+[a-z0-9]+|\d+\.\s+)", lower)
                or any(w in lower for w in ("your ncd", "maximum of 55", "1st year", "2nd year", "3rd year", "4th year", "5th year", "scale of"))
            )
            if not is_toc_or_wording:
                percent = re.search(r"\((?P<ncd>\d{1,2}(?:\.\d+)?)\s*%\)|(?P<ncd2>\d{1,2}(?:\.\d+)?)\s*%", line)
                if not percent:
                    bare_m = re.search(r"(?i:\b(?:ncd|ncb)\b\s*[:=\-]?\s*(?P<ncd3>\d{1,2}(?:\.\d+)?)(?!\s*[-/]\d))", line)
                    if bare_m and bare_m.group("ncd3") in {"0", "0.0", "0.00", "15", "15.0", "15.00", "20", "20.0", "20.00", "25", "25.0", "25.00", "30", "30.0", "30.00", "38.33", "45", "45.0", "45.00", "55", "55.0", "55.00"}:
                        percent = bare_m
                if percent:
                    ncd_raw = percent.group("ncd") if "ncd" in percent.groupdict() and percent.group("ncd") else (
                        percent.group("ncd2") if "ncd2" in percent.groupdict() and percent.group("ncd2") else percent.group("ncd3")
                    )
                    _add_line_value(results, "ncd_percent", ncd_raw, "semantic_contribution_row", 0.96, line, text, page_text)
                if money_values:
                    _add_line_value(results, "ncd_amount", money_values[0], "semantic_contribution_row", 0.9, line, text, page_text)
        if lower.startswith("total payable") or lower.startswith("total amount") or lower.startswith("amount payable") or lower.startswith("total contribution payable") or lower.startswith("jumlah bayaran") or lower.startswith("jumlah perlu dibayar"):
            amount = row_amount(index)
            if amount:
                _add_line_value(results, "total_amount", amount, "semantic_contribution_row", 0.99, line, text, page_text)
        elif lower.startswith("total premium") or lower.startswith("jumlah premium") or lower.startswith("total contribution") or lower.startswith("jumlah caruman"):
            amount = row_amount(index)
            if amount:
                _add_line_value(results, "premium", amount, "semantic_contribution_row", 0.99, line, text, page_text)
                _add_line_value(results, "total_amount", amount, "semantic_contribution_row", 0.94, line, text, page_text)
        elif (
            lower.startswith("basic premium")
            or lower.startswith("premium asas")
            or lower.startswith("basic contribution")
            or lower.startswith("caruman asas")
            or lower.startswith("sumbangan asas")
            or (
                lower.startswith("premium")
                and not any(k in lower for k in ("kasar", "payable", "treler", "trailer", "rider", "driver", "ncd", "ncb", "dtt", "effective", "date", "tarikh"))
            )
        ):
            if not any(k in lower for k in ("treler", "trailer", "rider", "driver")):
                amount = row_amount(index)
                if amount:
                    amt_flt = _to_money_flt(amount)
                    if amt_flt >= 50.0:
                        _add_line_value(results, "basic_premium_vehicle", amount, "semantic_contribution_row", 0.95, line, text, page_text)
        if lower.startswith("gross contribution") or lower.startswith("gross premium") or lower.startswith("premium kasar"):
            amount = row_amount(index)
            if amount:
                _add_line_value(results, "gross_premium", amount, "semantic_contribution_row", 0.95, line, text, page_text)
                _add_line_value(results, "premium", amount, "semantic_contribution_row", 0.92, line, text, page_text)
        if lower.startswith("service tax") or lower.startswith("cukai perkhidmatan") or lower.startswith("sst"):
            amount = row_amount(index)
            if amount:
                _add_line_value(results, "service_tax", amount, "semantic_contribution_row", 0.97, line, text, page_text)
        if lower.startswith("stamp duty") or lower.startswith("duti setem"):
            amount = row_amount(index)
            if amount:
                _add_line_value(results, "stamp_duty", amount, "semantic_contribution_row", 0.95, line, text, page_text)
        if "compulsory excess" in lower or "ekses wajib" in lower or "ekses mandatori" in lower:
            if money_values:
                _add_line_value(results, "compulsory_excess", money_values[0], "semantic_contribution_row", 0.94, line, text, page_text)
        elif "policy excess" in lower or "lebihan" in lower or "ekses" in lower or (lower.startswith("excess") and any(c.isdigit() for c in window)):
            if not any(k in lower or k in window.lower() for k in ["is applicable", "shall be borne", "under 21", "bawah 21", "provisional", "percubaan", "learner", "sementara", "if you", "increase to", "penalty", "in the event", "unnamed driver"]):
                if money_values:
                    _add_line_value(results, "excess_amount", money_values[0], "semantic_contribution_row", 0.92, line, text, page_text)
        if "total optional cover" in lower or "extra benefit" in lower or "manfaat tambahan" in lower:
            amount = row_amount(index)
            if amount:
                _add_line_value(results, "optional_cover_amount", amount, "semantic_contribution_row", 0.94, line, text, page_text)
        if lower.startswith("windscreen"):
            money_match = re.search(r"\((RM\s*[\d,]+(?:\.\d{2})?)\)", line, re.IGNORECASE)
            if money_match:
                _add_line_value(results, "optional_cover_amount", money_match.group(1), "semantic_optional_cover", 0.9, line, text, page_text)

    # BNM Underwriting Formula Mathematical Derivation / Verification:
    # Gross Premium = (Basic Premium * (1 - NCD%)) + Extra Benefits
    # Basic Premium = (Gross Premium - Extra Benefits) / (1 - NCD%)
    try:
        gp_cands = results.get("gross_premium")
        ncd_cands = results.get("ncd_percent")
        opt_cands = results.get("optional_cover_amount")
        if gp_cands and ncd_cands:
            gp_val = _to_money_flt(gp_cands[0].value)
            ncd_pct = _to_money_flt(ncd_cands[0].value)
            opt_val = _to_money_flt(opt_cands[0].value) if opt_cands else 0.0
            if gp_val > 50.0 and 0.0 < ncd_pct < 100.0:
                expected_bp = (gp_val - opt_val) / (1.0 - (ncd_pct / 100.0))
                if expected_bp >= 50.0:
                    bp_cands = results.get("basic_premium_vehicle", [])
                    has_match = any(abs(_to_money_flt(c.value) - expected_bp) <= 1.0 for c in bp_cands)
                    if not has_match or not bp_cands:
                        bp_formatted = f"{expected_bp:.2f}"
                        results["basic_premium_vehicle"].append(
                            CandidateValue(
                                field="basic_premium_vehicle",
                                value=bp_formatted,
                                source_method="bnm_formula_derivation",
                                score=0.96,
                                page=1,
                                evidence=f"Derived from Gross ({gp_val:.2f}) - Extras ({opt_val:.2f}) / (1 - {ncd_pct}%)",
                            )
                        )
    except Exception:
        pass


def _add_optional_covers(text: str, page_text: list[dict], results: dict[str, list[CandidateValue]]) -> None:
    from app.extraction.benefit_lines import is_pds_text
    from app.extraction.page_filter import is_policy_wording_page_text

    # Exclude PDS and Policy Wording pages from regex scanning for quotation riders
    if page_text:
        valid_pages_text = [
            str(p.get("text") or "")
            for idx, p in enumerate(page_text, start=1)
            if not is_pds_text(str(p.get("text") or ""), page_number=int(p.get("page") or idx))
            and not is_policy_wording_page_text(str(p.get("text") or ""), page_number=int(p.get("page") or idx))
        ]
        target_text = "\n".join(valid_pages_text) if valid_pages_text else text
    else:
        target_text = text

    labels = [
        "Windscreen",
        "Legal Liability to Passenger",
        "Legal Liability of Passengers for Negligent Acts",
        "Legal Liability Of Passengers",
        "Legal Liability To Passengers",
        "Passenger Liability",
        "Inclusion of Special Perils",
        "Special Perils",
        "Drive Less Save More",
    ]
    found: list[str] = []
    lower = target_text.lower()
    for label in labels:
        if label.lower() in lower and label not in found:
            found.append(label)
    if found:
        evidence = "; ".join(found)
        _add_static(results, "optional_covers", evidence, "semantic_optional_covers", 0.92, evidence, text, page_text)
        _add_static(results, "benefits_selected", evidence, "semantic_optional_covers", 0.85, evidence, text, page_text)


def _add_messy_compact_text(
    text: str,
    page_text: list[dict],
    results: dict[str, list[CandidateValue]],
    vehicle_models: tuple[str, ...],
) -> None:
    upper_text = text.upper()
    compact = re.sub(r"[^A-Za-z0-9.%/-]", "", upper_text)
    for model in sorted(vehicle_models, key=len, reverse=True):
        token = re.sub(r"[^A-Z0-9]", "", model)
        if token and re.search(rf"(?<![A-Z]){re.escape(token)}(?![A-Z])", compact):
            normalized = "SAGA BLM" if model in {"SAGA BLM", "BLM"} else model
            _add_static(results, "car_model", normalized, "messy_compact_window", 0.82, model, text, page_text)
            break
    compact_coverage_priority = (
        ("THIRD PARTY FIRE AND THEFT", "Third Party Fire & Theft"),
        ("THIRD PARTY FIRE & THEFT", "Third Party Fire & Theft"),
        ("TPFT", "Third Party Fire & Theft"),
        ("COMPREHENSIVE", "Comprehensive"),
        ("KOMPREHENSIF", "Comprehensive"),
        ("THIRD PARTY ONLY", "Third Party"),
        ("MMIP", "Third Party"),
        ("MALAYSIAN MOTOR INSURANCE POOL", "Third Party"),
        ("MALAYSIA MOTOR INSURANCE POOL", "Third Party"),
        ("THIRD PARTY", "Third Party"),
    )
    for coverage, cov_val in compact_coverage_priority:
        token = re.sub(r"[^A-Z0-9]", "", coverage)
        if token and token in compact:
            _add_static(results, "coverage_type", cov_val, "messy_compact_window", 0.82, coverage, text, page_text)
            break
    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    cc_match = re.search(
        r"\b(?P<cc>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)[ \t]*(?P<unit>KG|KGS|KGM|TONNES?|TONS?|TON|MT|CC|C\.C\.?|KILOWATTS?|KW|WATTS?|W)\b",
        text.upper(),
    )
    if not cc_match and "\n" not in text:
        cc_match = re.search(
            r"(?P<cc>\d{3,6}(?:\.\d+)?)[ \t]*(?P<unit>KG|TON|CC|C\.C|KW)(?![A-Z])",
            compact,
        )
    if cc_match:
        parsed_cc = VehicleCapacityParser.parse(cc_match.group(0), allow_bare_number=False)
        if parsed_cc is not None:
            _add_static(results, "engine_cc", parsed_cc.format_canonical(), "messy_compact_window", 0.78, cc_match.group(0), text, page_text)


def _add_amgen_profile(text: str, page_text: list[dict], results: dict[str, list[CandidateValue]]) -> None:
    upper = text.upper()
    if not any(marker in upper for marker in ["AUTO365", "AMASSURANCE", "AMGENERAL", "KURNIA", "LIBERTY GENERAL INSURANCE BERHAD"]):
        return

    _add_static(results, "source_template_category", "Amgen / AmAssurance / Kurnia-style", "document_profile", 0.95, "AmAssurance / auto365 quotation", text, page_text)

    header = re.search(
        r"Insured Name\s+Issued Date\s+Vehicle Class\s+Capacity\s+Vehicle No\s+Trailer\s+No\s+Named Driver\s+"
        r"(?P<name>[A-Z][A-Z0-9 &.,()/''-]{2,100}?)\s+"
        r"(?P<issue>\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*\d{4})\s+"
        r"(?P<class>.+?)\s+"
        r"(?P<cc>\d{1,5}(?:\.\d+)?\s*(?:CC|KG|TON(?:S|NES?)?|KW|W))\s+"
        r"(?P<vehicle>[A-Z]{1,3}\d{1,4}[A-Z]?)\b",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if header:
        evidence = header.group(0)
        _add_static(results, "customer_name", header.group("name"), "profile_header", 0.97, evidence, text, page_text)
        _add_static(results, "issue_date", header.group("issue"), "profile_header", 0.94, evidence, text, page_text)
        _add_static(results, "vehicle_class", header.group("class"), "profile_header", 0.92, evidence, text, page_text)
        _add_static(results, "engine_cc", header.group("cc"), "profile_header", 0.94, evidence, text, page_text)
        _add_static(results, "vehicle_no", header.group("vehicle"), "profile_header", 0.98, evidence, text, page_text)

    valid_until_patterns = [
        r"quotation\s+validity\s*(?:/\s*tarikh\s+sah\s+quotation)?\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"tarikh\s+sah\s+quotation\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"quotation\s+validity\s*\n\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"(?:this\s+)?quotation\s+(?:will\s+)?expire\s+on\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"valid\s+(?:until|to)\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"validity\s*(?:period|date)?\s*:?\s*(?:until\s*)?(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"tarikh\s+luput\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"expiry\s+date\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        r"sah\s+sehingga\s*:?\s*(?P<date>\d{1,2}[/-]\d{1,2}[/-]\d{4})",
    ]
    for v_pat in valid_until_patterns:
        v_match = re.search(v_pat, text, re.IGNORECASE)
        if v_match:
            _add_static(results, "valid_until", v_match.group("date"), "profile_validity", 0.95, v_match.group(0), text, page_text)
            break




    vehicle = re.search(
        r"Make\s*&\s*Model\s+Year of make\s+Vehicle Sum Insured\s+Trailer Sum Insured\s+"
        r"(?P<model>[A-Z0-9 /&().+-]+?)\s+"
        r"(?P<year>(?:19|20)\d{2})\s+"
        r"(?P<expiry>\d{1,2}[/-]\d{1,2}[/-]\d{4})\s+"
        r"(?P<sum>RM\s*[\d,]+\.\d{2})",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if vehicle:
        model = _clean_model(vehicle.group("model"))
        brand = model.split()[0] if model else ""
        evidence = vehicle.group(0)
        if brand:
            _add_static(results, "car_brand", brand, "profile_vehicle", 0.96, evidence, text, page_text)
        _add_static(results, "car_model", model, "profile_vehicle", 0.96, evidence, text, page_text)
        _add_static(results, "vehicle_year", vehicle.group("year"), "profile_vehicle", 0.96, evidence, text, page_text)
        _add_static(results, "cover_end_date", vehicle.group("expiry"), "profile_vehicle", 0.93, evidence, text, page_text)
        _add_static(results, "coverage_amount", vehicle.group("sum"), "profile_vehicle", 0.95, evidence, text, page_text)

    start_window = re.search(r"Start Date\s+Expiry Date(?P<window>.+?)ISM-ABI Market Value", text, re.IGNORECASE | re.DOTALL)
    if start_window:
        policy_dates = _dates(start_window.group("window"))
        normalized = [normalize_date(item) for item in policy_dates]
        normalized = [item for item in normalized if item]
        if len(normalized) >= 2:
            normalized_sorted = sorted(normalized)
            _add_static(results, "cover_start_date", normalized_sorted[0], "profile_policy_dates", 0.95, start_window.group(0), text, page_text)
            _add_static(results, "cover_end_date", normalized_sorted[-1], "profile_policy_dates", 0.95, start_window.group(0), text, page_text)

    for field, pattern, score in [
        ("market_value", r"ISM-ABI Market Value\s+(?P<money>RM\s*[\d,]+\.\d{2})", 0.92),
        ("engine_no", r"Engine/Motor No[ \t]*:?[ \t]*(?P<value>[A-Z0-9-]+)", 0.92),
        ("chassis_no", r"Chassis No\.?[ \t]*:?[ \t]*(?P<value>[A-Z0-9-]+)", 0.94),
        ("excess_amount", r"(?:(?<!Compulsory\s)(?<!Ekses\s)\*?Excess(?:\s+Amount)?|Lebihan|Ekses(?:\s+Polisi)?|Policy\s+Excess)\s*:?\s*(?:RM\s*)?(?P<money>[\d,]+\.\d{2})", 0.92),
        ("compulsory_excess", r"(?:Compulsory\s+Excess|Ekses\s+Wajib|Ekses\s+Mandatori)\s*:?\s*(?:RM\s*)?(?P<money>[\d,]+\.\d{2})", 0.94),
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            _add_static(results, field, match.groupdict().get("money") or match.groupdict().get("value"), f"profile_{field}", score, match.group(0), text, page_text)

    product = re.search(r"\b(auto365\s+[A-Za-z ]+?)\s+Quotation Ref No", text, re.IGNORECASE)
    if product:
        value = re.sub(r"\s+", " ", product.group(1)).strip()
        _add_static(results, "product_name", value, "profile_product", 0.94, product.group(0), text, page_text)
        _add_static(results, "coverage_type", value, "profile_product", 0.9, product.group(0), text, page_text)
        tier_match = re.search(r"\b(Lite|Plus|Premier|Premium)\b", value, re.IGNORECASE)
        if tier_match:
            tier_val = tier_match.group(1).title()
            if tier_val == "Premium":
                tier_val = "Premier"
            _add_static(results, "product_tier", tier_val, "profile_product", 0.95, product.group(0), text, page_text)
            _add_static(results, "tier_name", tier_val, "profile_product", 0.95, product.group(0), text, page_text)
            _add_static(results, "detected_package_name", f"Auto365 Comprehensive {tier_val}", "profile_product", 0.95, product.group(0), text, page_text)

    premium_window = re.search(r"Quotation Ref No\.[A-Z0-9-]+(?P<window>.+?)Service Tax\s+8%", text, re.IGNORECASE | re.DOTALL)
    if premium_window:
        amounts = _rm_money(premium_window.group("window"))
        # Visual table values appear before their labels in this PDF family.
        if len(amounts) >= 6:
            _add_static(results, "total_amount", amounts[0], "profile_premium_table", 0.88, premium_window.group(0), text, page_text)
            _add_static(results, "basic_premium_vehicle", amounts[1], "profile_premium_table", 0.9, premium_window.group(0), text, page_text)
            _add_static(results, "basic_premium_trailer", amounts[2], "profile_premium_table", 0.86, premium_window.group(0), text, page_text)
            _add_static(results, "loading_amount", amounts[3], "profile_premium_table", 0.86, premium_window.group(0), text, page_text)
            _add_static(results, "all_riders_amount", amounts[4], "profile_premium_table", 0.86, premium_window.group(0), text, page_text)
            _add_static(results, "ncd_amount", amounts[5], "profile_premium_table", 0.9, premium_window.group(0), text, page_text)
        if len(amounts) >= 7:
            _add_static(results, "agreed_value", amounts[6], "profile_premium_table", 0.86, premium_window.group(0), text, page_text)

    totals_window = re.search(r"Total Optional Cover Amount.+?Service Tax\s+8%.+?Total Payable", text, re.IGNORECASE | re.DOTALL)
    if totals_window:
        amounts = _rm_money(totals_window.group(0))
        if len(amounts) >= 4:
            _add_static(results, "service_tax", amounts[-4], "profile_total_table", 0.93, totals_window.group(0), text, page_text)
            _add_static(results, "stamp_duty", amounts[-3], "profile_total_table", 0.93, totals_window.group(0), text, page_text)
            _add_static(results, "gross_premium", amounts[-2], "profile_total_table", 0.93, totals_window.group(0), text, page_text)
            _add_static(results, "premium", amounts[-2], "profile_total_table", 0.94, totals_window.group(0), text, page_text)
            _add_static(results, "total_amount", amounts[-1], "profile_total_table", 0.96, totals_window.group(0), text, page_text)
            _add_static(results, "optional_cover_amount", amounts[-4], "profile_total_table", 0.86, totals_window.group(0), text, page_text)

    ncd = re.search(r"\b(?:NCD|NCB)\s+(?P<ncd>\d{1,2}(?:\.\d+)?)\s*%", text, re.IGNORECASE)
    if ncd:
        _add_static(results, "ncd_percent", ncd.group("ncd"), "profile_ncd", 0.95, ncd.group(0), text, page_text)

    optional_window = re.search(r"OPTIONAL COVER LIST(?P<window>.+?)(?:One Touch|www\.amassurance|Head Office)", text, re.IGNORECASE | re.DOTALL)
    if optional_window:
        window = optional_window.group("window")
        covers: list[str] = []
        for label in ["Legal Liability Of Passengers", "Legal Liability To Passengers", "Windscreen Damage"]:
            if re.search(re.escape(label), window, re.IGNORECASE):
                covers.append(label)
        if covers:
            value = "; ".join(covers)
            _add_static(results, "optional_covers", value, "profile_optional_covers", 0.94, optional_window.group(0), text, page_text)
            _add_static(results, "benefits_selected", value, "profile_optional_covers", 0.9, optional_window.group(0), text, page_text)


def _normalized_detection_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _add_company_detection(
    source_filename: str,
    text: str,
    page_text: list[dict],
    results: dict[str, list[CandidateValue]],
    companies: list[dict],
) -> None:
    """Resolve companies exclusively from active database records and aliases."""

    from app.extraction.company_resolution import company_alias_matches

    norm_fn = _normalized_detection_text(source_filename)
    norm_txt = _normalized_detection_text(text)
    if any(
        cue in f" {norm_fn} {norm_txt} "
        for cue in (
            " mmip ",
            " malaysian motor insurance pool ",
            " malaysia motor insurance pool ",
            " motor insurance pool ",
        )
    ):
        _add_static(results, "coverage_type", "Third Party", "mmip_priority", 0.995, "MMIP", text, page_text)
        has_mmip_company = any(
            "mmip" in _normalized_detection_text(str(c.get("name") or ""))
            for c in companies
        )
        if not has_mmip_company:
            _add_static(results, "insurance_company", "MMIP", "mmip_priority", 0.995, "MMIP", text, page_text)

    front_text = "\n".join(
        str(p.get("text") or "")
        for p in (page_text or [])
        if int(p.get("page") or 1) <= 2 and str(p.get("text") or "").strip()
    ).strip()

    matches: list[tuple[int, str, dict, str]] = []
    fn_matches = company_alias_matches(source_filename, companies)
    if fn_matches:
        best_fn_len = max(int(m["length"]) for m in fn_matches)
        for match in fn_matches:
            if int(match["length"]) == best_fn_len:
                matches.append((int(match["length"]), "database_company_filename", match["company"], str(match["alias"])))

    txt_matches = company_alias_matches(front_text, companies) if front_text else []
    best_front_len = max((int(m["length"]) for m in txt_matches), default=0)
    if not txt_matches or best_front_len < 10:
        full_txt_matches = company_alias_matches(text, companies)
        if full_txt_matches:
            best_full_len = max(int(m["length"]) for m in full_txt_matches)
            if best_full_len > best_front_len:
                txt_matches = full_txt_matches
    if txt_matches:
        best_txt_len = max(int(m["length"]) for m in txt_matches)
        for match in txt_matches:
            if int(match["length"]) == best_txt_len:
                matches.append((int(match["length"]), "database_company_text", match["company"], str(match["alias"])))

    if not matches:
        return
    seen: set[tuple[str, str]] = set()
    for _length, method, company, alias in matches:
        name = str(company["name"])
        marker = (name, method)
        if marker in seen:
            continue
        seen.add(marker)
        evidence = source_filename if method.endswith("filename") else alias
        _add_static(results, "insurance_company", name, method, 0.99 if method.endswith("filename") else 0.95, evidence, text, page_text)
        category = str(company.get("source_template_category") or "Other / Unknown")
        _add_static(results, "source_template_category", category, method, 0.94, evidence, text, page_text)


def find_candidates(
    raw_text: str,
    page_text: list[dict],
    words: list[dict] | None = None,
    aliases: dict[str, list[str]] | None = None,
    source_filename: str = "",
    db_brands: list[str] | None = None,
    db_models: list[str] | None = None,
    db_companies: list[dict] | None = None,
) -> dict[str, list[CandidateValue]]:
    text = raw_text or ""
    active_aliases = {**DEFAULT_ALIASES, **(aliases or {})}
    results: dict[str, list[CandidateValue]] = defaultdict(list)

    active_brands = tuple(dict.fromkeys([*(" ".join(item.upper().split()) for item in (db_brands or []) if item), *DEFAULT_VEHICLE_BRANDS]))
    active_models = tuple(dict.fromkeys([*(" ".join(item.upper().split()) for item in (db_models or []) if item), *DEFAULT_VEHICLE_MODELS]))

    _add_company_detection(source_filename, text, page_text, results, db_companies or [])
    _add_amgen_profile(text, page_text, results)
    from app.domain.motor.quotation_validity import (
        extract_issue_date_from_filename,
        extract_issue_date_from_text,
    )

    text_issue_dt, text_issue_src = extract_issue_date_from_text(text)
    if text_issue_dt is not None:
        _add_static(results, "issue_date", text_issue_dt.isoformat(), text_issue_src or "issue_date_label", 0.96, text_issue_dt.isoformat(), text, page_text)
    fn_issue_dt = extract_issue_date_from_filename(source_filename)
    if fn_issue_dt is not None:
        _add_static(results, "issue_date", fn_issue_dt.isoformat(), "filename_issue_date", 0.84, source_filename, text, page_text)
    if words:
        _add_2d_spatial_candidates(words, results, page_text)
    _add_semantic_label_values(text, page_text, results)
    _add_contribution_rows(text, page_text, results)
    _add_optional_covers(text, page_text, results)
    _add_messy_compact_text(text, page_text, results, active_models)

    for field, field_aliases in active_aliases.items():
        for alias in field_aliases:
            pattern = re.compile(rf"(?i)\b{re.escape(alias)}\b[ \t]*[:\-]?[ \t]*(?P<value>[^\n\r]{{1,90}})")
            for match in pattern.finditer(text):
                value = match.group("value")
                if field == "car_model":
                    value = re.split(r"\s{2,}|(?i:\b(vehicle|premium|total|road\s*tax|ncd|sum insured|cover)\b)", value)[0]
                else:
                    value = re.split(r"\s{2,}|(?i:\b(vehicle|model|premium|total|road\s*tax|ncd|sum insured|cover)\b)", value)[0]
                if field == "excess_amount":
                    prefix = text[max(0, match.start() - 20) : match.start()].lower()
                    if any(k in prefix for k in ["compulsory", "wajib", "mandatori"]):
                        continue
                if field == "compulsory_excess":
                    prefix = text[max(0, match.start() - 20) : match.start()].lower()
                    if any(k in prefix for k in ["policy", "polisi"]):
                        continue
                if field == "engine_cc":
                    prefix = text[max(0, match.start() - 25) : match.start()].lower()
                    if any(k in prefix for k in ("seating", "passenger", "seat", "tempat duduk", "pemandu", "penumpang")):
                        continue
                if field in {"sum_insured", "coverage_amount", "market_value", "agreed_value"}:
                    surrounding = text[max(0, match.start() - 30) : min(len(text), match.end() + 30)].lower()
                    if any(k in surrounding for k in ["basic premium", "loading", "trailer", "all riders", "sst", "service tax", "stamp duty"]):
                        continue
                    clean_m = re.findall(r"\d+(?:\.\d+)?", value.replace(",", ""))
                    if clean_m:
                        try:
                            if float(clean_m[0]) < 1000.0:
                                continue
                        except ValueError:
                            pass
                _add(results, field, value, "label_nearby", 0.78, text, match.start(), match.end(), page_text)

    _special_plate_re = (
        r"\b(?:MALAYSIA|PUTRAJAYA|PATRIOT|PERFECT|CHANCELLOR|RIMAU|GOLD|EMADANI|MADANI|"
        r"MERDEKA|SARAWAK|NBOS|VIP|BAMBEE|SUKOM|WAWASAN|PETRA|LOTUS|SATRIA|TIARA|PERDANA|"
        r"JAGUH|KRISS|PROTON|PERODUA|NAZA|VISIT|G1M|1M4U|IM4U|T1M|K1M|M1M|NAAM|UNIMAS|"
        r"UNISZA|UNIMAP|IIUM|UIAM|UITM|USIM|UTEM|UTHM|UPSI|USM|UTM|UKM|UPM|UUM|UMS|UMP|"
        r"UMT|UMK|UPNM|MMU)\s*\d{1,4}\b"
    )

    # Filename vehicle number extraction hint (e.g., 20250604_JJC9250_Quotation_STMB.pdf -> JJC9250)
    if source_filename:
        clean_fn = source_filename.upper().replace("_", " ").replace("-", " ")
        for sp_cand in re.findall(_special_plate_re, clean_fn):
            compact_sp = re.sub(r"\s+", "", sp_cand)
            _add_static(results, "vehicle_no", compact_sp, "filename_vehicle_no", 0.95, source_filename, text, page_text)
        for fn_candidate in re.findall(r"\b[A-Z]{1,3}\d{1,4}[A-Z]?\b", clean_fn):
            if not re.fullmatch(r"20\d{2}|19\d{2}|PDF|REF|STMB|AMGEN|QBE|PDS", fn_candidate):
                _add_static(results, "vehicle_no", fn_candidate, "filename_vehicle_no", 0.95, source_filename, text, page_text)

    non_plate_words = {
        "ACT", "THE", "FOR", "NOT", "AND", "ALL", "BUT", "ANY", "CAN", "MAY", "ARE", "SEE",
        "NEW", "OLD", "CAR", "VAN", "BUS", "FAX", "TEL", "PER", "ONE", "TWO", "SUM", "NET",
        "MAX", "MIN", "STD", "TAX", "SST", "PDS", "REF", "NCD", "JPJ", "CC", "RM", "PIDM",
        "BHD", "SDN", "LTD", "INC", "JAN", "FEB", "MAR", "APR", "JUN", "JUL", "AUG", "SEP",
        "OCT", "NOV", "DEC", "YES", "NO", "WEST", "EAST", "IS", "IN", "IF", "IT", "AT", "BY",
        "ON", "TO", "OF", "OR", "SO", "AS", "HE", "WE", "DO", "GO", "UP", "MY", "AN", "AM",
        "ME", "US",
    }
    for match in re.finditer(_special_plate_re, text.upper()):
        compact_sp = re.sub(r"\s+", "", match.group(0))
        _add(results, "vehicle_no", compact_sp, "pattern_vehicle_no", 0.78, text, match.start(), match.end(), page_text)
    for match in re.finditer(r"\b[A-Z]{1,3}\s?\d{1,4}[A-Z]?\b", text.upper()):
        value = match.group(0)
        norm_val = re.sub(r"\s+", "", value)
        prefix_match = re.match(r"^[A-Z]+", norm_val)
        prefix = prefix_match.group(0) if prefix_match else ""
        if prefix in non_plate_words or norm_val in non_plate_words:
            continue
        if norm_val.startswith("RM") or re.fullmatch(r"20\d{2}|19\d{2}", norm_val):
            continue
        _add(results, "vehicle_no", value, "pattern_vehicle_no", 0.7, text, match.start(), match.end(), page_text)

    for match in re.finditer(r"\b(?:19|20)\d{2}\b", text):
        year = match.group(0)
        if 1980 <= int(year) <= 2035:
            _add(results, "vehicle_year", year, "pattern_year", 0.67, text, match.start(), match.end(), page_text)

    money_pattern = MONEY_RE
    for label, field in [("total payable", "total_amount"), ("amount payable", "total_amount"), ("gross amount", "total_amount"), ("gross premium", "premium"), ("premium", "premium"), ("sum insured", "coverage_amount")]:
        for match in re.finditer(rf"(?i){re.escape(label)}[^\dRM]{{0,25}}(?P<money>{money_pattern})", text):
            _add(results, field, match.group("money"), "label_money", 0.84, text, match.start(), match.end(), page_text)

    # Underwriter quotation number pattern extraction (insurer-specific & multi-line aware)
    _qno_stopwords = {
        "INSURED", "LIBERTY", "TAKAFUL", "POLICYHOLDER", "TOTAL", "PREMIUM",
        "VEHICLE", "DATE", "TIME", "PAGE", "HTTPS", "HTTP", "WWW", "REGISTRATION",
        "MOTOR", "SCHEDULE", "PROPOSAL", "GENERAL", "INSURANCE", "BERHAD", "COMPANY",
    }
    def _is_valid_candidate_qno(c: str) -> bool:
        if not c or len(c.strip()) < 4:
            return False
        cu = c.strip().upper()
        if cu.startswith("RL26") or cu.startswith("RL-") or any(cu.startswith(b) for b in _qno_stopwords):
            return False
        if re.match(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}$", c.strip()):
            return False
        return any(ch.isdigit() for ch in c)

    # 1. Specialized insurer patterns
    q_patterns = [
        (r"\b(QM\d{8})\b", "sompo_quotation_no", 0.96),
        (r"\b(QF\d{7,8}(?:-\d{3})?)\b", "stmb_quotation_no", 0.95),
        (r"qno=(QF\d{7,8}(?:-\d{3})?)", "stmb_url_quotation_no", 0.95),
        (r"\b(FL\d{5,}[A-Z0-9-]*)\b", "etiqa_quotation_no", 0.95),
        (r"\b(MPA-\d{2}-\d{2}-\d{6,8})\b", "qbe_quotation_no", 0.95),
        (r"Quotation\s*Ref(?:\s*No\.?|\s*No|\.?)[:\s]*([A-Z0-9-]{6,30})", "amgen_quotation_no", 0.95),
        (r"\b([Q][BCD]\d{6}(?:-\d{1,3})?)\b", "amgen_code_quotation_no", 0.93),
        (r"\b(QJV[A-Z0-9]+)\b", "lonpac_quotation_no", 0.95),
        (r"\b(QT-[A-Z0-9]{7,12})\b", "tune_quotation_no", 0.95),
        (r"Quotation\s*No\.?\s*[:\-]?\s*(Q\d{6,})", "tune_code_quotation_no", 0.93),
        (r"\b(1000\d{6})\b", "tune_numeric_quotation_no", 0.92),
        (r"\b([A-Za-z0-9][A-Za-z0-9\-_/]{5,25})\s*\r?\n\s*Quotation\s*no\.?", "preceding_quotation_no", 0.94),
        (r"(?i)\b(?:quotation\s*(?:no\.?|number|#)?|quote\s*(?:no\.?|number|#)?|no\.?\s*sebutharga|sebutharga\s*no\.?)\s*(?:\r?\n\s*no\.?\s*(?:quotation|sebut\s*harga))?\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_/]{4,35})", "generic_quotation_no", 0.90),
    ]
    for q_pat, q_src, q_score in q_patterns:
        for match in re.finditer(q_pat, text, re.I):
            cand_q = match.group(1).strip()
            if _is_valid_candidate_qno(cand_q):
                _add(results, "quotation_no", cand_q, q_src, q_score, text, match.start(), match.end(), page_text)

    # 1b. Policy Number patterns for Cover Notes and Policy Schedules
    policy_patterns = [
        (r"(?i)\b(?:policy\s*(?:no\.?|number)|no\.?\s*polisi|cover\s*note\s*(?:no\.?|number)|e-cover\s*note\s*(?:no\.?|number)|certificate\s*(?:no\.?|number)|no\.?\s*sijil)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_/]{5,35})", "generic_policy_no", 0.94),
        (r"\b([A-Z]/\d{2}/[A-Z0-9]+/\d+/[A-Z0-9-]+)\b", "lonpac_policy_no", 0.96),
        (r"\b(\d{2}-[A-Z]{3}-\d{6,8}-\d{2,4})\b", "formatted_policy_no", 0.95),
    ]
    for p_pat, p_src, p_score in policy_patterns:
        for match in re.finditer(p_pat, text):
            cand_p = match.group(1).strip()
            if _is_valid_candidate_qno(cand_p):
                _add(results, "policy_number", cand_p, p_src, p_score, text, match.start(), match.end(), page_text)

    date_pattern = DATE_RE
    dates = list(re.finditer(date_pattern, text))
    for match in dates:
        evidence = _compact_evidence(text, match.start(), match.end()).lower()
        field = "cover_start_date" if any(word in evidence for word in ["from", "start", "effective"]) else "cover_end_date" if any(word in evidence for word in ["to", "end", "expiry"]) else None
        if field:
            _add(results, field, match.group(0), "pattern_date", 0.72, text, match.start(), match.end(), page_text)
    if len(dates) >= 2:
        _add(results, "cover_start_date", dates[0].group(0), "date_order_hint", 0.55, text, dates[0].start(), dates[0].end(), page_text)
        _add(results, "cover_end_date", dates[1].group(0), "date_order_hint", 0.55, text, dates[1].start(), dates[1].end(), page_text)

    upper = text.upper()
    for brand in active_brands:
        match = re.search(rf"\b{re.escape(brand)}\b", upper)
        if match:
            _add(results, "car_brand", brand, "vehicle_dictionary", 0.86, text, match.start(), match.end(), page_text)
            break

    for model in sorted(active_models, key=len, reverse=True):
        match = re.search(rf"\b{re.escape(model)}\b", upper)
        if match:
            normalized = "SAGA BLM" if model in {"SAGA BLM", "BLM"} else model
            _add(results, "car_model", normalized, "vehicle_dictionary", 0.82, text, match.start(), match.end(), page_text)
            break

    messy_name = re.search(r"(?i)\bNAME\s*[:\-]\s*(?P<name>[A-Z0-9 ]{2,60}?)(?=\s+(?:CAR|VEHICLE|MODEL|REG|INSURANCE)\b|$)", text)
    if messy_name:
        _add(results, "customer_name", messy_name.group("name"), "messy_text_window", 0.82, text, messy_name.start(), messy_name.end(), page_text)

    from app.extraction.benefit_lines import is_pds_text
    from app.extraction.page_filter import is_policy_wording_page_text

    if page_text:
        op_pages_ncd = [
            str(p.get("text") or "")
            for idx, p in enumerate(page_text, start=1)
            if not is_pds_text(str(p.get("text") or ""), page_number=int(p.get("page") or idx))
            and not is_policy_wording_page_text(str(p.get("text") or ""), page_number=int(p.get("page") or idx))
        ]
        ncd_search_text = "\n".join(op_pages_ncd) if op_pages_ncd else text
        ncd_search_pages = page_text
    else:
        ncd_search_text = text
        ncd_search_pages = page_text

    for match in re.finditer(r"(?i)\b(?:NCD|NCB|DTT)\b(?:\s*(?:percentage|rate|entitlement))?\s*(?:[:=\-]|\bat\b|\()?\s*(?P<ncd>\d{1,2}(?:\.\d{1,2})?)\s*%", ncd_search_text):
        _add(results, "ncd_percent", match.group("ncd") + "%", "label_percent", 0.85, ncd_search_text, match.start(), match.end(), ncd_search_pages)
    for match in re.finditer(r"(?i)(?P<ncd>\d{1,2}(?:\.\d{1,2})?)\s*%\s*(?:NCD|NCB|DTT)\b", ncd_search_text):
        _add(results, "ncd_percent", match.group("ncd") + "%", "label_percent", 0.88, ncd_search_text, match.start(), match.end(), ncd_search_pages)

    # Valuation type detection (Agreed Value vs Market Value)
    if re.search(r"(?i)\bagreed\s*value\s*[:=\-]?\s*(?:no|tidak|false|0)\b", text):
        _add_static(results, "valuation_type", "Market Value", "pattern_agreed_value_no", 0.98, text, text, page_text)
    elif re.search(r"(?i)\bmarket\s*value\s*[:=\-]?\s*(?:no|tidak|false|0)\b", text):
        _add_static(results, "valuation_type", "Agreed Value", "pattern_market_value_no", 0.98, text, text, page_text)
    elif re.search(r"(?i)\bagreed\s*value\s*[:=\-]?\s*(?:yes|ya|true|1|\bx\b|\[x\])", text):
        _add_static(results, "valuation_type", "Agreed Value", "pattern_agreed_value_yes", 0.96, text, text, page_text)
    elif re.search(r"(?i)\bmarket\s*value\s*[:=\-]?\s*(?:yes|ya|true|1|\bx\b|\[x\])", text):
        _add_static(results, "valuation_type", "Market Value", "pattern_market_value_yes", 0.96, text, text, page_text)
    elif re.search(r"(?i)\b(?:sum\s*insured|coverage)\s*\(\s*agreed\s*value\s*\)", text) or re.search(r"(?i)\bagreed\s*value\s*(?:basis|scheme)", text):
        _add_static(results, "valuation_type", "Agreed Value", "pattern_agreed_value_phrase", 0.92, text, text, page_text)
    elif re.search(r"(?i)\b(?:sum\s*insured|coverage)\s*\(\s*market\s*value\s*\)", text) or re.search(r"(?i)\bmarket\s*value\s*(?:basis|scheme)", text):
        _add_static(results, "valuation_type", "Market Value", "pattern_market_value_phrase", 0.92, text, text, page_text)

    # Authorized Driver detection (All Driver vs Named Driver)
    if re.search(r"(?i)\b(?:named\s*driver|named\s*drivers\s*only|driver(?:s)?\s*named|specified\s*driver)\b", text):
        _add_static(results, "authorized_driver", "Named Driver", "pattern_named_driver", 0.96, text, text, page_text)
    elif re.search(r"(?i)\b(?:all\s*driver(?:s)?|any\s*driver(?:s)?|all\s*authorized\s*driver(?:s)?|unnamed\s*driver(?:s)?|全司机)\b", text):
        _add_static(results, "authorized_driver", "All Driver", "pattern_all_driver", 0.96, text, text, page_text)
    else:
        _add_static(results, "authorized_driver", "All Driver", "default_all_driver", 0.90, text, text, page_text)

    return dict(results)
