"""Identity Normalization Service for Malaysian Customer & Corporate Entities.
Provides immutable government ID normalization (NRIC, Passport, SSM BRN) and canonical name standardization.
"""

from __future__ import annotations

import re
from typing import Any

# SSM / Corporate Legal Suffix Standardization Patterns
_CORP_SUFFIX_REPLACEMENTS = [
    (re.compile(r"\bSENDIRIAN\s+BERHAD\b", re.IGNORECASE), "SDN BHD"),
    (re.compile(r"\bSDN\s*\.?\s*BHD\.?\b", re.IGNORECASE), "SDN BHD"),
    (re.compile(r"\bSDNBHD\b", re.IGNORECASE), "SDN BHD"),
    (re.compile(r"\bBERHAD\b", re.IGNORECASE), "BHD"),
    (re.compile(r"\bBHD\.?\b", re.IGNORECASE), "BHD"),
    (re.compile(r"\bENT\.?\b", re.IGNORECASE), "ENTERPRISE"),
    (re.compile(r"\bENTERPRISE\b", re.IGNORECASE), "ENTERPRISE"),
    (re.compile(r"\bPLT\.?\b", re.IGNORECASE), "PLT"),
    (re.compile(r"\bLIMITED\b", re.IGNORECASE), "LTD"),
    (re.compile(r"\bLTD\.?\b", re.IGNORECASE), "LTD"),
    (re.compile(r"\bCORPORATION\b", re.IGNORECASE), "CORP"),
    (re.compile(r"\bCORP\.?\b", re.IGNORECASE), "CORP"),
    (re.compile(r"\bCOMPANY\b", re.IGNORECASE), "CO"),
    (re.compile(r"\bCO\.?\b", re.IGNORECASE), "CO"),
]

# Old SSM ROC format: 5 to 9 digits followed by 1 letter (e.g. 123456-X, 001234567-T)
_OLD_SSM_RE = re.compile(r"^\d{5,9}[A-Z]$")

# Old SSM ROB Enterprise format: 2-letter state prefix + 7 digits + check letter (e.g. JM0436830-U)
_ROB_OLD_SSM_RE = re.compile(r"^(?:AS|BT|CA|CT|IP|JM|JR|KC|KL|KT|LA|MA|NS|PC|PG|RA|SA|SB|SW|TR|UT)\d{7}[A-Z]$")

# Insurer SST numbers (B16-1808-31015443 -> B16180831015443) or agency codes (V10700-00, R36500-00)
_INSURER_SST_OR_AGENCY_RE = re.compile(r"^(?:B\d{14}|[VR]\d{5}00)$")

_PLACEHOLDER_IDS = frozenset({
    "NOTSTATED", "NONSTATED", "NA", "NONE", "UNKNOWN", "NIL", "TBA", "TBC", "NULL", "BLANK",
})

_CORP_IDENTITY_NOISE = frozenset({
    "SDN", "BHD", "BERHAD", "ENTERPRISE", "TRADING", "PLT", "LTD", "CORP", "CO",
    "M", "MALAYSIA", "HOLDINGS", "GROUP", "SERVICES", "SON", "BIN", "BINTI", "AL", "AP",
})

# Insurer's own SSM registration numbers (often printed near company letterheads on cover notes/quotations)
_INSURER_OWN_BRNS = frozenset({
    "197801007153",  # Liberty General Insurance / AmAssurance (formerly AmGeneral)
    "44191P",        # Liberty General Insurance old SSM
    "197801000752",
    "200601015674",  # Allianz General
    "200601012246",  # Zurich General Insurance
    "201701035077",  # Etiqa General Insurance
    "201701042850",  # Etiqa General Takaful
    "200101001522",  # Kurnia Insurans legacy
    "199901018508",  # Tokio Marine
    "197901002705",  # MSIG Insurance
    "198001008821",  # Berjaya Sompo
    "197801000983",  # RHB Insurance
    "197501002042",  # Generali / AXA Affin General
    "198401019089",  # Syarikat Takaful Malaysia
    "200201025412",  # Takaful Ikhlas General
    "200701037463",  # AIG Malaysia
    "197001000564",  # Chubb Insurance
    "197601004719",  # Tune Insurance
    "197201000959",  # Pacific & Orient
    "199401021735",  # Lonpac Insurance
    "197301001061",  # MPI Generali
    "197401001891",  # Progressive Insurance
    "198701002415",  # QBE Insurance (Malaysia)
    "727804H",       # MMIP Services Sdn Bhd (Malaysian Motor Insurance Pool)
})

# PB (Place of Birth) state codes for Malaysian NRIC
_NRIC_STATE_CODES: dict[str, str] = {
    "01": "Johor", "21": "Johor", "22": "Johor", "23": "Johor", "24": "Johor",
    "02": "Kedah", "25": "Kedah", "26": "Kedah", "27": "Kedah",
    "03": "Kelantan", "28": "Kelantan", "29": "Kelantan",
    "04": "Melaka", "30": "Melaka",
    "05": "Negeri Sembilan", "31": "Negeri Sembilan", "59": "Negeri Sembilan",
    "06": "Pahang", "32": "Pahang", "33": "Pahang",
    "07": "Pulau Pinang", "34": "Pulau Pinang", "35": "Pulau Pinang",
    "08": "Perak", "36": "Perak", "37": "Perak", "38": "Perak", "39": "Perak",
    "09": "Perlis", "40": "Perlis",
    "10": "Selangor", "41": "Selangor", "42": "Selangor", "43": "Selangor", "44": "Selangor",
    "11": "Terengganu", "45": "Terengganu", "46": "Terengganu",
    "12": "Sabah", "47": "Sabah", "48": "Sabah", "49": "Sabah",
    "13": "Sarawak", "50": "Sarawak", "51": "Sarawak", "52": "Sarawak", "53": "Sarawak",
    "14": "Wilayah Persekutuan Kuala Lumpur", "54": "Wilayah Persekutuan Kuala Lumpur", "55": "Wilayah Persekutuan Kuala Lumpur", "56": "Wilayah Persekutuan Kuala Lumpur", "57": "Wilayah Persekutuan Kuala Lumpur",
    "15": "Wilayah Persekutuan Labuan", "58": "Wilayah Persekutuan Labuan",
    "16": "Wilayah Persekutuan Putrajaya",
}


def parse_nric_details(nric: str | None) -> dict[str, Any]:
    """Parse 12-digit Malaysian NRIC YYMMDD-PB-###G into demographic details.

    Returns dict with:
        - valid: bool
        - formatted: str (e.g. 700322-08-XXXX)
        - birth_date: str (YYYY-MM-DD)
        - age: int
        - gender: 'male' | 'female'
        - state: str (Malaysian state of birth)
    """
    if not nric:
        return {"valid": False}
    digits, id_type = normalize_government_id(nric)
    if id_type != "nric" or len(digits) != 12 or not digits.isdigit():
        return {"valid": False}

    yy = int(digits[0:2])
    mm = int(digits[2:4])
    dd = int(digits[4:6])
    pb = digits[6:8]
    g = int(digits[11])

    # Reference year: 2026
    from datetime import date
    current_year = date.today().year
    century_cutoff = current_year % 100
    birth_year = (2000 + yy) if yy <= century_cutoff else (1900 + yy)

    try:
        bdate = date(birth_year, mm, dd)
    except ValueError:
        return {"valid": False}

    today = date.today()
    age = today.year - bdate.year - ((today.month, today.day) < (bdate.month, bdate.day))
    gender = "male" if g % 2 != 0 else "female"
    state = _NRIC_STATE_CODES.get(pb, "Malaysia")
    formatted = f"{digits[0:6]}-{digits[6:8]}-{digits[8:12]}"

    return {
        "valid": True,
        "nric": digits,
        "formatted": formatted,
        "birth_date": bdate.isoformat(),
        "age": age,
        "gender": gender,
        "state": state,
    }


def _classify_single_id(
    raw_piece: str | None,
    *,
    customer_name: str | None = None,
    hint: str | None = None,
    has_paired_old_brn: bool = False,
) -> tuple[str, str]:
    """Classify one individual ID segment without ever gluing separate IDs together."""
    if not raw_piece:
        return "", "unknown"

    raw_str = raw_piece.strip()
    if not raw_str:
        return "", "unknown"
    upper_str = raw_str.upper()
    if upper_str.startswith("PENDING-") or "PENDING-" in upper_str:
        return "", "unknown"

    has_brn_cue = bool(
        re.search(r"(?i)\b(?:new|baru|old|lama|brn|roc|rob|ssm)\b", raw_str)
        or hint in {"brn_new", "brn_old"}
    )
    cleaned_note = re.sub(r"(?i)\s*\((?:new|baru|old|lama|c|co|brn|roc|rob|ssm)\)\s*", " ", raw_str).strip()

    # Check explicit hyphenated/spaced NRIC first when not explicitly labeled as a BRN
    m_nric = re.search(r"\b(\d{6})[-\s](\d{2})[-\s](\d{4})\b", cleaned_note)
    if m_nric and not has_brn_cue and not is_corporate_entity(customer_name):
        nric_digits = f"{m_nric.group(1)}{m_nric.group(2)}{m_nric.group(3)}"
        if nric_digits not in _INSURER_OWN_BRNS:
            mm = int(nric_digits[2:4])
            dd = int(nric_digits[4:6])
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                return nric_digits, "nric"

    cleaned = re.sub(r"[^A-Za-z0-9]", "", cleaned_note.upper())
    if (
        not cleaned
        or cleaned in _PLACEHOLDER_IDS
        or cleaned in _INSURER_OWN_BRNS
        or _INSURER_SST_OR_AGENCY_RE.match(cleaned)
    ):
        return "", "unknown"

    if cleaned.startswith("LLP"):
        return cleaned, "llp"

    if len(cleaned) == 12 and cleaned.isdigit():
        year_prefix = int(cleaned[0:4])
        entity_code = cleaned[4:6]
        month = int(cleaned[2:4])
        day = int(cleaned[4:6])
        valid_nric_mmdd = (1 <= month <= 12 and 1 <= day <= 31)
        valid_ssm_struct = (1900 <= year_prefix <= 2035 and entity_code in {"01", "02", "03", "04", "05", "06"})
        is_corp = is_corporate_entity(customer_name)
        if valid_ssm_struct and (
            is_corp
            or hint == "brn_new"
            or has_paired_old_brn
            or has_brn_cue
            or year_prefix >= 2019
            or not valid_nric_mmdd
        ):
            return cleaned, "brn_new"
        if valid_nric_mmdd or hint == "nric":
            return cleaned, "nric"
        return cleaned, "brn_new" if is_corp else "nric"

    if _OLD_SSM_RE.match(cleaned) or _ROB_OLD_SSM_RE.match(cleaned):
        return cleaned, "brn_old"

    if cleaned[0].isalpha() and len(cleaned) >= 6:
        return cleaned, "passport"

    if cleaned[-1].isalpha() and cleaned[:-1].isdigit() and len(cleaned) >= 5:
        return cleaned, "brn_old"

    return cleaned, "unknown"


def extract_dual_government_ids(
    raw_id: str | None = None,
    *,
    new_brn: str | None = None,
    old_brn: str | None = None,
    nric_or_passport: str | None = None,
    customer_name: str | None = None,
) -> dict[str, Any]:
    """Split and classify Malaysian NRIC, Passport, New 12-digit SSM BRN, and Old SSM BRN cleanly."""
    pieces: list[tuple[str, str | None]] = []
    if new_brn and str(new_brn).strip():
        pieces.append((str(new_brn).strip(), "brn_new"))
    if old_brn and str(old_brn).strip():
        pieces.append((str(old_brn).strip(), "brn_old"))
    if nric_or_passport and str(nric_or_passport).strip():
        pieces.append((str(nric_or_passport).strip(), None))

    if raw_id and str(raw_id).strip():
        raw_str = str(raw_id).strip()
        whole_clean = re.sub(r"[^A-Za-z0-9]", "", raw_str.upper())
        if whole_clean not in _PLACEHOLDER_IDS:
            split_ready = re.sub(r"(\((?:new|baru|old|lama)\))\s*(?=[A-Za-z0-9])", r"\1;", raw_str, flags=re.IGNORECASE)
            for seg in re.split(r"[;/,|]+", split_ready):
                seg_c = seg.strip()
                if seg_c:
                    paren_m = re.match(r"^([A-Za-z0-9\-\s]{6,20})\s*\(([^()]{5,20})\)\s*$", seg_c)
                    if paren_m and not re.fullmatch(r"(?i)new|baru|old|lama|c|co|brn|roc|rob|ssm", paren_m.group(2).strip()):
                        pieces.append((paren_m.group(1).strip(), None))
                        pieces.append((paren_m.group(2).strip(), None))
                    else:
                        seg_alnum = re.sub(r"[^A-Za-z0-9]", "", seg_c.upper())
                        glued_m = re.fullmatch(r"((?:19|20)\d{2}0[1-6]\d{6})(\d{5,9}[A-Z])", seg_alnum)
                        if glued_m:
                            pieces.append((glued_m.group(1), "brn_new"))
                            pieces.append((glued_m.group(2), "brn_old"))
                        else:
                            pieces.append((seg_c, None))

    def _is_old_ssm_piece(raw_piece: str) -> bool:
        alnum = re.sub(r"[^A-Za-z0-9]", "", re.sub(r"(?i)\((?:new|baru|old|lama)\)", "", raw_piece).upper())
        return bool(_OLD_SSM_RE.match(alnum) or _ROB_OLD_SSM_RE.match(alnum))

    has_old = any(_is_old_ssm_piece(p) for p, _ in pieces)

    out_new_brn: str | None = None
    out_old_brn: str | None = None
    out_nric: str | None = None
    out_passport: str | None = None
    out_llp: str | None = None
    out_unknown: str | None = None

    for piece, hint in pieces:
        norm_val, id_type = _classify_single_id(
            piece,
            customer_name=customer_name,
            hint=hint,
            has_paired_old_brn=has_old,
        )
        if not norm_val:
            continue
        if id_type == "brn_new" and not out_new_brn:
            out_new_brn = norm_val
        elif id_type == "brn_old" and not out_old_brn:
            out_old_brn = norm_val
        elif id_type == "nric" and not out_nric:
            out_nric = norm_val
        elif id_type == "passport" and not out_passport:
            out_passport = norm_val
        elif id_type == "llp" and not out_llp:
            out_llp = norm_val
        elif id_type == "unknown" and not out_unknown:
            out_unknown = norm_val

    if out_new_brn:
        primary_id, primary_type = out_new_brn, "brn_new"
    elif out_llp:
        primary_id, primary_type = out_llp, "llp"
    elif out_old_brn:
        primary_id, primary_type = out_old_brn, "brn_old"
    elif out_nric:
        primary_id, primary_type = out_nric, "nric"
    elif out_passport:
        primary_id, primary_type = out_passport, "passport"
    elif out_unknown:
        primary_id, primary_type = out_unknown, "unknown"
    else:
        primary_id, primary_type = "", "unknown"

    return {
        "primary_id": primary_id,
        "id_type": primary_type,
        "new_brn": out_new_brn,
        "old_brn": out_old_brn,
        "nric": out_nric,
        "passport": out_passport,
    }


def normalize_government_id(raw_id: str | None, *, customer_name: str | None = None) -> tuple[str, str]:
    """
    Normalize an identification string (NRIC, Passport, or SSM BRN).
    Splits combined New/Old SSM strings instead of gluing them, and rejects placeholder tokens.
    Returns:
        (normalized_id, id_type)
        where id_type is one of: 'nric', 'passport', 'brn_new', 'brn_old', 'llp', 'unknown'
    """
    parsed = extract_dual_government_ids(raw_id, customer_name=customer_name)
    return parsed["primary_id"], parsed["id_type"]


def normalize_display_name(name: str | None) -> str:
    """Standardize a customer/company display name while keeping '&', '-', and '/' intact."""
    if not name:
        return ""
    cleaned = re.sub(r"[\.,_\(\)\[\]\{\}\"\'`@#\$\%^*\~:;!?|]", " ", name.strip().upper())
    cleaned = re.sub(r"\s*&\s*", " & ", cleaned)
    for pattern, replacement in _CORP_SUFFIX_REPLACEMENTS:
        cleaned = pattern.sub(f" {replacement} ", cleaned)
    return " ".join(cleaned.split())


def normalize_match_key(name: str | None) -> str:
    """Normalize company/customer name for resilient matching across '&'/'AND', '(M)', and truncated 'SDN' suffixes."""
    if not name:
        return ""
    norm = normalize_canonical_name(name)
    tokens = [t for t in norm.split() if t not in {"AND", "DAN", "M"}]
    if len(tokens) >= 2 and tokens[-1] == "SDN":
        tokens.append("BHD")
    return " ".join(tokens)


def are_distinct_companies(name_a: str | None, name_b: str | None) -> bool:
    """Return True when two non-empty entity names clearly represent distinct organizations/people."""
    norm_a = normalize_match_key(name_a)
    norm_b = normalize_match_key(name_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return False
    tokens_a = {t for t in re.findall(r"[A-Z0-9]{2,}", norm_a) if t not in _CORP_IDENTITY_NOISE}
    tokens_b = {t for t in re.findall(r"[A-Z0-9]{2,}", norm_b) if t not in _CORP_IDENTITY_NOISE}
    if not tokens_a or not tokens_b:
        return norm_a != norm_b
    return len(tokens_a & tokens_b) == 0


def normalize_canonical_name(name: str | None) -> str:
    """
    Standardize customer or company name into canonical form.
    - Strips all punctuation (. , / \\ - _ ( ) " ')
    - Converts to UPPERCASE
    - Standardizes corporate legal suffixes (SDN BHD, BHD, ENTERPRISE, etc.)
    - Collapses multiple whitespace to single space
    Example:
        'PL INKJET sdn bhd' -> 'PL INKJET SDN BHD'
        'PL Inkjet SDN BHD.' -> 'PL INKJET SDN BHD'
        'PL INKJET SDN. BHD.' -> 'PL INKJET SDN BHD'
    """
    if not name:
        return ""

    # Remove all punctuation and symbols
    cleaned = re.sub(r"[\.,/\\_\-\(\)\[\]\{\}\"\'`@#\$\%^&\*~:;!?|]", " ", name.strip().upper())

    # Standardize corporate suffixes
    for pattern, replacement in _CORP_SUFFIX_REPLACEMENTS:
        cleaned = pattern.sub(f" {replacement} ", cleaned)

    # Collapse multiple whitespaces
    tokens = cleaned.split()
    return " ".join(tokens)


def is_corporate_entity(name: str | None, id_type: str | None = None) -> bool:
    """
    Determine if the entity is a company/business or an individual.
    """
    if id_type in ("brn_new", "brn_old", "llp"):
        return True
    if id_type in ("nric", "passport"):
        return False

    if not name:
        return False

    norm = normalize_canonical_name(name)
    corporate_keywords = {
        "SDN", "BHD", "ENTERPRISE", "TRADING", "PLT", "LTD", "CORP", "CO",
        "HOLDINGS", "GROUP", "VENTURES", "LOGISTICS", "SERVICES", "ENGINEERING",
        "MOTORS", "MANAGEMENT", "RESOURCES", "TRANSPORT", "AGENCY", "PERUSAHAAN",
        "SYARIKAT", "KOPERASI", "YAYASAN", "AUTOMOTIVE", "TOURS", "TRAVEL"
    }
    words = set(norm.split())
    return bool(words.intersection(corporate_keywords))
