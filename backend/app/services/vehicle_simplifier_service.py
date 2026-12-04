"""Vehicle Brand & Model Simplifier Service.

Combines a persistent PostgreSQL standardization cache, a dedicated Gemini AI
standardization prompt (via the 2D GeminiFleetGateway), and clean deterministic
fallbacks to distill noisy automotive schedule strings into crisp, canonical
Core Brand + Core Model names (e.g. 'Perodua Myvi', 'Honda Civic',
'Audi RS 4 Avant', 'Mercedes-AMG C 63 S').
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.extraction.gemini_extractor import get_key_pool

logger = logging.getLogger(__name__)

STANDARDIZER_PROMPT_VERSION = 1

VEHICLE_STANDARDIZER_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "brand": {"type": "STRING"},
        "model": {"type": "STRING"},
        "combined_name": {"type": "STRING"},
    },
    "required": ["brand", "model", "combined_name"],
}

# Known internal chassis / platform codes to strip from public vehicle display names
KNOWN_CHASSIS_CODES = re.compile(
    r"\b(W222|W221|W223|W205|W206|W204|W213|W212|W214|G20|G30|G01|G05|F30|F10|F20|F48|E90|E46|E60|E39|FC1|FE1|D55L|D20N|D68T|LCI)\b",
    re.IGNORECASE,
)

# Common body types to strip from consumer vehicle names
BODY_TYPE_PATTERNS = re.compile(
    r"\b(?:\d+D\s+|\d+-DOOR\s+)?(SEDAN|HATCHBACK|SALOON|COUPE|STATION\s*WAGON|WAGON|CAB(?:IN)?|DOUBLE\s*CAB(?:IN)?|PICKUP|PICK-UP|SUV|MPV|VAN|LORRY|TRUCK|4-DOOR|5-DOOR)\b",
    re.IGNORECASE,
)

# Transmission descriptions to strip
TRANSMISSION_PATTERNS = re.compile(
    r"\b(?:\d+\s*(?:SP|SPEED)\s+)?(AUTOMATIC|AUTO|MANUAL|7G-DCT|9G-TRONIC|STEPTRONIC|TIPTRONIC|DSG|CVT|DCT|E-CVT|ECVT)\b",
    re.IGNORECASE,
)

# CKD / CBU / Model year / PDF schedule placeholder badges
REGISTRATION_PATTERNS = re.compile(
    r"\((?:CKD|CBU|AT|MT|A|M|COMMERCIAL)\)|"
    r"\b(?:OTHER\s+COMMERCIAL\s+MAKE|ALL\s+MODELS\s*\(?COMMERCIAL\)?|COMMERCIAL\s+MAKE|UNKNOWN\s+MODEL|NOT\s+SPECIFIED|ALL\s+MODELS)\b|"
    r"\b(?:CKD|CBU)\b|\bMY\d{2,4}\b",
    re.IGNORECASE,
)

# Extra engine/drivetrain/gearbox/trim patterns stripped ONLY by the new simple-name fallback
_SIMPLE_ENGINE_TECH_RE = re.compile(
    r"\b\d+\.\d+\s*(?:L|CC|C\.C\.|LITRE|LITER|KW)?\b|"
    r"\b[1-9]\s*(?:L|LITRE|LITER)\b|"
    r"\b\d{3,4}\s*(?:CC|C\.C\.|KW)\b|"
    r"\b(?:V6|V8|V10|V12|I4|I6|BITURBO|TWIN\s*TURBO|TURBO|FSI|TFSI|TGDI|T-GDI|GDI|TSI|TDI|CRDI|BLUEHDI|VTEC|I-VTEC|VVT-I|VVTI|VVT|DOHC|SOHC|HYBRID|PHEV|HEV|MHEV|TC-P|TC)\b",
    re.IGNORECASE,
)

_SIMPLE_DRIVETRAIN_RE = re.compile(
    r"\b(?:AMG\s+SPEEDSHIFT(?:\s+MCT)?(?:\s+\d+-?SPEED)?|SPEEDSHIFT|S\s+TRONIC|STRONIC|MCT|QUATTRO|4MATIC|XDRIVE|AWD|4WD|2WD|RWD|FWD|4X4|4X2|AT|MT)\b|"
    r"\b\d+-?SPEED\b",
    re.IGNORECASE,
)

_SIMPLE_TRIM_RE = re.compile(
    r"\b(?:FLAGSHIP|EXECUTIVE|ADVANCE|PREMIUM|STANDARD|ELEGANCE|AVANTGARDE|LONG\s+RANGE|EXTENDED|PERFORMANCE|M\s+SPORT|M-SPORT|AMG\s+LINE|AV|SE|GLS|GLX|GL)\b",
    re.IGNORECASE,
)

_SIMPLE_YEAR_RE = re.compile(r"\b(?:19[89]\d|20[0-3]\d)\b")

# Acronyms that should stay uppercase in title formatting
PRESERVE_UPPERCASE = {
    "BMW", "BYD", "MG", "GWM", "EV", "HEV", "PHEV", "AWD", "4WD", "4X4", "2WD",
    "CKD", "CBU", "AV", "X", "RS", "GT", "TRD", "GLI", "SE", "V", "E", "G", "J",
    "TGDI", "TSI", "TDI", "VTEC", "M", "AMG", "S", "L", "TC-P", "TC", "VTI",
    "CX", "CR", "HR", "BR", "MX", "GLS", "GLX", "AT", "MT",
    "BLM", "FLX", "SV", "LE", "XLE", "CRF", "TFSI", "CRDI",
    "SANY", "FAW", "UD", "DAF", "MAN", "CAMC", "SYM", "KTM", "HR-V", "CR-V", "WR-V", "BR-V",
}

# Proper brand name capitalizations (multi-word/hyphenated brands ordered before shorter prefixes)
CANONICAL_BRANDS = {
    "MERCEDES-AMG": "Mercedes-AMG",
    "MERCEDES AMG": "Mercedes-AMG",
    "MERCEDES-BENZ": "Mercedes-Benz",
    "MERCEDES BENZ": "Mercedes-Benz",
    "MERCEDES": "Mercedes-Benz",
    "LAND ROVER": "Land Rover",
    "ROLLS-ROYCE": "Rolls-Royce",
    "ROLLS ROYCE": "Rolls-Royce",
    "ALFA ROMEO": "Alfa Romeo",
    "GREAT WALL": "Great Wall",
    "UD TRUCKS": "UD Trucks",
    "BMW": "BMW",
    "HONDA": "Honda",
    "TOYOTA": "Toyota",
    "PROTON": "Proton",
    "PERODUA": "Perodua",
    "MAZDA": "Mazda",
    "NISSAN": "Nissan",
    "HYUNDAI": "Hyundai",
    "KIA": "Kia",
    "VOLVO": "Volvo",
    "VOLKSWAGEN": "Volkswagen",
    "AUDI": "Audi",
    "PORSCHE": "Porsche",
    "LEXUS": "Lexus",
    "SUBARU": "Subaru",
    "MITSUBISHI": "Mitsubishi",
    "SUZUKI": "Suzuki",
    "PEUGEOT": "Peugeot",
    "RENAULT": "Renault",
    "FORD": "Ford",
    "JAGUAR": "Jaguar",
    "MINI": "MINI",
    "CHERY": "Chery",
    "BYD": "BYD",
    "TESLA": "Tesla",
    "ISUZU": "Isuzu",
    "BLUESHARK": "Blueshark",
    "ZEEKR": "Zeekr",
    "XPENG": "Xpeng",
    "JAECOO": "Jaecoo",
    "OMODA": "Omoda",
    "JETOUR": "Jetour",
    "GWM": "GWM",
    "HAVAL": "Haval",
    "ORA": "Ora",
    "TANK": "Tank",
    "DEEPAL": "Deepal",
    "NETA": "Neta",
    "SMART": "smart",
    "DENZA": "Denza",
    "LEAPMOTOR": "Leapmotor",
    "MG": "MG",
    "MAXUS": "Maxus",
    "DAIHATSU": "Daihatsu",
    "HINO": "Hino",
    "FUSO": "Fuso",
    "SCANIA": "Scania",
    "SANY": "SANY",
    "SHACMAN": "Shacman",
    "SINOTRUK": "Sinotruk",
    "HOHAN": "Hohan",
    "FAW": "FAW",
    "CAMC": "CAMC",
    "UD": "UD",
    "DAF": "DAF",
    "MAN": "MAN",
    "YAMAHA": "Yamaha",
    "MODENAS": "Modenas",
    "KAWASAKI": "Kawasaki",
    "VESPA": "Vespa",
    "SYM": "SYM",
    "KTM": "KTM",
    "DUCATI": "Ducati",
    "BENELLI": "Benelli",
    "CHEVROLET": "Chevrolet",
    "CITROEN": "Citroen",
    "FIAT": "Fiat",
    "LOTUS": "Lotus",
    "NAZA": "Naza",
    "INOKOM": "Inokom",
    "CHANGAN": "Changan",
}


def _match_canonical_brand(raw_text: str | None) -> tuple[str, int]:
    """Return (canonical_brand, matched_char_len) if text starts with or equals a known brand."""
    upper = re.sub(r"\s+", " ", (raw_text or "").strip()).upper()
    if not upper:
        return "", 0
    for k, v in CANONICAL_BRANDS.items():
        if upper == k:
            return v, len(k)
        if upper.startswith(k + " "):
            return v, len(k)
    return "", 0


_PLACEHOLDER_FILLER_RE = re.compile(
    r"\b(?:OTHER\s+COMMERCIAL\s+MAKE|ALL\s+MODELS\s*\(?COMMERCIAL\)?|COMMERCIAL\s+MAKE|UNKNOWN\s+MODEL|NOT\s+SPECIFIED|ALL\s+MODELS)\b",
    re.IGNORECASE,
)


def _strip_vehicle_junk_prefix(raw_brand: str | None, raw_model: str | None) -> tuple[str, str]:
    """Strip blocked PDF labels, placeholder filler, and leading field-label prefixes."""
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value

    b = re.sub(r"\s+", " ", (raw_brand or "").strip(" :\t\r\n-")).strip()
    m = re.sub(r"\s+", " ", (raw_model or "").strip(" :\t\r\n-")).strip()

    b = re.sub(r"^(?:(?:vehicle\s+(?:make|brand))|(?:make|brand))\s*[:\-]\s*", "", b, flags=re.IGNORECASE).strip()
    m = re.sub(r"^(?:(?:vehicle\s+(?:model|make))|(?:model|make)\s*[:\-])\s*", "", m, flags=re.IGNORECASE).strip()

    b = _PLACEHOLDER_FILLER_RE.sub(" ", b)
    m = _PLACEHOLDER_FILLER_RE.sub(" ", m)
    b = re.sub(r"\s+", " ", b).strip()
    m = re.sub(r"\s+", " ", m).strip()

    if is_blocked_vehicle_field_value(b):
        b = ""
    if is_blocked_vehicle_field_value(m):
        m = ""
    return b, m


def _normalize_raw_cache_key(raw_brand: str | None, raw_model: str | None) -> str:
    b = re.sub(r"\s+", " ", (raw_brand or "").strip()).upper()
    m = re.sub(r"\s+", " ", (raw_model or "").strip()).upper()
    return f"{b} | {m}"[:255]


def _lookup_cached_vehicle_name(db: Any | None, raw_key: str) -> tuple[str, str, str] | None:
    if db is None or not raw_key or raw_key == " | ":
        return None
    try:
        from app.models.tables import VehicleNameCache

        row = (
            db.query(VehicleNameCache)
            .filter(
                VehicleNameCache.raw_key == raw_key,
                VehicleNameCache.prompt_version == STANDARDIZER_PROMPT_VERSION,
            )
            .first()
        )
        if row and row.combined_name:
            return (
                str(row.standardized_brand or "").strip(),
                str(row.standardized_model or "").strip(),
                str(row.combined_name or "").strip(),
            )
    except Exception as exc:
        logger.debug("VehicleNameCache lookup skipped safely: %s", exc)
    return None


def _persist_cached_vehicle_name(
    db: Any | None,
    *,
    raw_key: str,
    raw_input: str,
    brand: str,
    model: str,
    combined: str,
    source: str = "gemini_ai",
) -> None:
    if db is None or not raw_key or not combined:
        return
    try:
        from app.models.tables import VehicleNameCache

        with db.begin_nested():
            existing = db.get(VehicleNameCache, raw_key)
            if existing is not None:
                existing.raw_input = raw_input[:1000]
                existing.standardized_brand = brand[:120]
                existing.standardized_model = model[:160]
                existing.combined_name = combined[:200]
                existing.source = source[:40]
                existing.prompt_version = STANDARDIZER_PROMPT_VERSION
            else:
                db.add(
                    VehicleNameCache(
                        raw_key=raw_key,
                        raw_input=raw_input[:1000],
                        standardized_brand=brand[:120],
                        standardized_model=model[:160],
                        combined_name=combined[:200],
                        source=source[:40],
                        prompt_version=STANDARDIZER_PROMPT_VERSION,
                    )
                )
            db.flush()
    except Exception as exc:
        logger.debug("VehicleNameCache persist skipped safely: %s", exc)


def _sanitize_ai_vehicle_output(brand: str | None, model: str | None, combined: str | None) -> tuple[str, str, str] | None:
    """Validate and align AI-standardized Brand / Model / Combined Name without regex mangling."""
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value

    def _clean(val: str | None) -> str:
        s = re.sub(r"\s+", " ", (val or "").strip(" \t\r\n\"'")).strip()
        return "" if is_blocked_vehicle_field_value(s) else s

    b = _clean(brand)
    m = _clean(model)
    c = _clean(combined)

    if not c and not m and not b:
        return None

    if b:
        canon_b, _ = _match_canonical_brand(b)
        if canon_b:
            b = canon_b

    if not c:
        if b and m:
            if m.upper().startswith(b.upper()):
                c = m
            else:
                c = f"{b} {m}"
        else:
            c = m or b

    if b:
        c_up = c.upper()
        b_up = b.upper()
        if not (c_up == b_up or c_up.startswith(b_up + " ")):
            c = f"{b} {c}".strip()
        if m.upper().startswith(b_up + " "):
            m = m[len(b):].strip()
        elif m.upper() == b_up:
            m = b
        elif not m:
            rest = c[len(b):].strip() if c.upper().startswith(b_up + " ") else c
            m = rest or b
    else:
        matched_b, matched_len = _match_canonical_brand(c)
        if matched_b:
            b = matched_b
            rest = c[matched_len:].strip()
            c = f"{b} {rest}".strip() if rest else b
            m = rest or b
        elif not m:
            m = c

    return b, m or c, c


def _format_simple_token(tok: str) -> str:
    """Format a single core model token while preserving intentional mixed casing (320i, 740Li, RS, CX-5)."""
    if not tok:
        return ""
    has_upper = any(ch.isupper() for ch in tok)
    has_lower = any(ch.islower() for ch in tok)
    if has_upper and has_lower:
        return tok
    tok_up = tok.upper()
    if tok_up in PRESERVE_UPPERCASE:
        return tok_up
    if "-" in tok:
        parts = [_format_simple_token(p) for p in tok.split("-") if p]
        return "-".join(parts)
    m_bmw = re.fullmatch(r"(\d{3})(LI|I|E|D)", tok_up)
    if m_bmw:
        suffix = "Li" if m_bmw.group(2) == "LI" else m_bmw.group(2).lower()
        return f"{m_bmw.group(1)}{suffix}"
    if len(tok_up) == 1:
        return tok_up
    if re.search(r"[A-Za-z]", tok_up) and re.search(r"\d", tok_up) and len(tok_up) <= 9:
        return tok_up
    if tok_up.isdigit():
        return tok_up
    if len(tok_up) <= 2 and tok_up.isalpha():
        return tok_up
    return tok.capitalize()


def _deterministic_simple_brand_model_fallback(raw_brand: str | None, raw_model: str | None) -> tuple[str, str, str]:
    """Offline fallback that strips litres, gearbox, trim, body, and year to leave Core Brand + Model."""
    clean_raw_brand, clean_raw_model = _strip_vehicle_junk_prefix(raw_brand, raw_model)
    if not clean_raw_brand and not clean_raw_model:
        return "", "", ""

    clean_brand = ""
    if clean_raw_brand:
        matched_b, _ = _match_canonical_brand(clean_raw_brand)
        clean_brand = matched_b or (
            clean_raw_brand if (any(c.islower() for c in clean_raw_brand) and any(c.isupper() for c in clean_raw_brand))
            else clean_raw_brand.title()
        )

    text = clean_raw_model
    if not text:
        return clean_brand, clean_brand, clean_brand

    # Detect known brand prefix from model when brand was not passed separately
    if not clean_brand:
        matched_b, matched_len = _match_canonical_brand(text)
        if matched_b:
            clean_brand = matched_b
            text = text[matched_len:].strip()

    # Strip registration/year/body/transmission/engine/drivetrain/trim junk
    text = REGISTRATION_PATTERNS.sub(" ", text)
    text = KNOWN_CHASSIS_CODES.sub(" ", text)
    text = _SIMPLE_DRIVETRAIN_RE.sub(" ", text)
    text = TRANSMISSION_PATTERNS.sub(" ", text)
    text = BODY_TYPE_PATTERNS.sub(" ", text)
    text = _SIMPLE_ENGINE_TECH_RE.sub(" ", text)
    text = _SIMPLE_TRIM_RE.sub(" ", text)
    text = _SIMPLE_YEAR_RE.sub(" ", text)
    text = re.sub(r"\b\d+D\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b\d+\s*(?:SP|SPEED)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\(\s*\)", " ", text)
    text = re.sub(r"[\(\)]", " ", text)
    text = re.sub(r"(?<!\w)-|-(?!\w)", " ", text)
    text = re.sub(r"[\s_:/]+", " ", text).strip()

    tokens = text.split()
    deduped: list[str] = []
    for tok in tokens:
        if not deduped or deduped[-1].upper() != tok.upper():
            deduped.append(tok)

    if clean_brand and deduped:
        brand_tokens = [b.upper() for b in re.split(r"[\s\-]+", clean_brand) if b]
        matches = 0
        for i, bt in enumerate(brand_tokens):
            if i < len(deduped) and deduped[i].upper() == bt:
                matches += 1
            else:
                break
        if matches > 0:
            deduped = deduped[matches:]

    clean_model = " ".join(_format_simple_token(tok) for tok in deduped).strip()
    if not clean_model and clean_brand:
        clean_model = clean_brand

    if clean_brand and clean_model and not clean_model.upper().startswith(clean_brand.upper()):
        combined = f"{clean_brand} {clean_model}".strip()
    else:
        combined = clean_model or clean_brand

    return clean_brand, clean_model or clean_brand, combined


def clean_vehicle_tokens_deterministic(raw_brand: str | None, raw_model: str | None) -> tuple[str, str, str]:
    """Clean vehicle brand and model deterministically using domain regex rules."""
    brand_str = (raw_brand or "").strip()
    model_str = (raw_model or "").strip()

    # Determine canonical brand
    clean_brand, _ = _match_canonical_brand(brand_str)
    if not clean_brand and brand_str:
        clean_brand = brand_str.title()

    # Work on model string
    text = model_str
    if not text and brand_str:
        return clean_brand, clean_brand, clean_brand

    # Strip CKD, CBU, MY14, etc.
    text = REGISTRATION_PATTERNS.sub(" ", text)

    # Strip known chassis codes (e.g. W222, G20)
    text = KNOWN_CHASSIS_CODES.sub(" ", text)

    # Strip transmission noise (e.g. 7 SP AUTOMATIC)
    text = TRANSMISSION_PATTERNS.sub(" ", text)

    # Strip body styles (e.g. 4D SEDAN)
    text = BODY_TYPE_PATTERNS.sub(" ", text)

    # Clean residual door indicators (e.g. '4D', '5D')
    text = re.sub(r"\b\d+D\b", " ", text, flags=re.IGNORECASE)

    # Clean remaining speed/gear indicators (e.g. '7 SP', '6 SPEED')
    text = re.sub(r"\b\d+\s*(?:SP|SPEED)\b", " ", text, flags=re.IGNORECASE)

    # Clean leftover empty or single parenthesis: '()', '( )'
    text = re.sub(r"\(\s*\)", " ", text)
    text = re.sub(r"[\(\)]", " ", text)

    # Remove isolated or boundary punctuation, but preserve hyphens within model tokens (e.g. TC-P, CX-5)
    text = re.sub(r"(?<!\w)-|-(?!\w)", " ", text)
    text = re.sub(r"[\s_:/]+", " ", text).strip()

    # Split into words and deduplicate adjacent identical tokens
    tokens = text.split()
    deduped: list[str] = []
    for tok in tokens:
        if not deduped or deduped[-1].upper() != tok.upper():
            deduped.append(tok)

    # If model starts with brand, separate or strip brand
    if clean_brand and deduped:
        brand_tokens = [b.upper() for b in re.split(r"[\s\-]+", clean_brand) if b]
        matches = 0
        for i, bt in enumerate(brand_tokens):
            if i < len(deduped) and deduped[i].upper() == bt:
                matches += 1
            else:
                break
        if matches > 0 and matches == len(brand_tokens):
            deduped = deduped[matches:]
        elif matches > 0 and len(deduped) > matches:
            # Partial brand match (e.g. 'MERCEDES' matching 'MERCEDES')
            deduped = deduped[matches:]

    # Format tokens with casing intelligence
    formatted_tokens: list[str] = []
    for tok in deduped:
        tok_up = tok.upper()
        m_code = re.match(r"^([A-Z]\d+)([A-Z]{1,3})$", tok_up)
        if m_code:
            formatted_tokens.append(f"{m_code.group(1)}-{m_code.group(2)}")
        elif tok_up in PRESERVE_UPPERCASE or (len(tok_up) <= 3 and tok_up.isupper() and not tok_up.isdigit()):
            formatted_tokens.append(tok_up)
        elif "-" in tok:
            sub = [p.upper() if (p.upper() in PRESERVE_UPPERCASE or bool(re.search(r"\d", p)) or len(p) <= 3) else p.capitalize() for p in tok.split("-")]
            formatted_tokens.append("-".join(sub))
        elif re.search(r"\d+(?:\.\d+)?kw$", tok, re.IGNORECASE):
            formatted_tokens.append(re.sub(r"(?i)kw$", "kW", tok))
        elif re.search(r"[A-Za-z]", tok) and re.search(r"\d", tok) and len(tok) <= 6:
            # Short alphanumeric model code (e.g. E350, 330i, X50, BLM)
            formatted_tokens.append(tok_up)
        else:
            formatted_tokens.append(tok.capitalize())

    clean_model = " ".join(formatted_tokens).strip()

    # If brand was not provided, detect from model
    if not clean_brand:
        matched_b, matched_len = _match_canonical_brand(clean_model)
        if matched_b:
            clean_brand = matched_b
            clean_model = clean_model[matched_len:].strip()

    if not clean_brand and clean_model:
        first_word = clean_model.split()[0]
        clean_brand = first_word.title()
        clean_model = " ".join(clean_model.split()[1:]).strip() or clean_brand

    # Combined name
    if clean_brand and clean_model and not clean_model.upper().startswith(clean_brand.upper()):
        combined = f"{clean_brand} {clean_model}".strip()
    else:
        combined = clean_model or clean_brand

    return clean_brand, clean_model or clean_brand, combined


def combine_brand_and_model(brand: str | None, model: str | None) -> str:
    """Join brand and model cleanly without duplicating the brand prefix."""
    b = re.sub(r"\s+", " ", (brand or "")).strip()
    m = re.sub(r"\s+", " ", (model or "")).strip()
    if b and m:
        if m.lower().startswith(b.lower()):
            return m
        return f"{b} {m}".strip()
    return m or b


def _build_vehicle_standardizer_prompt(raw_input: str) -> str:
    return (
        "You are an expert Malaysian automotive naming standardizer.\n"
        "Standardize this raw insurance schedule vehicle string into ONLY the clean Core Brand + Core Model:\n"
        f"\"{raw_input}\"\n\n"
        "Strict Rules:\n"
        "1. Output ONLY Core Brand + Core Model (`combined_name`), clean and fresh (~2 to 3 words max for normal cars).\n"
        "2. Strip ALL extra details:\n"
        "   - Engine litres / displacement / CC (e.g. 1.3, 1.5L, 2.0, 4.0L, 4.2, 1496cc)\n"
        "   - Cylinder / turbo / fuel badges (e.g. V8, V6, Biturbo, Turbo, FSI, TFSI, TGDi, Hybrid, TC-P, VVT)\n"
        "   - Everyday trim / grade badges (e.g. AV, SE, G, V, E, GL, GLS, Standard, Premium, Flagship, Executive, M Sport, Long Range)\n"
        "   - Gearbox / drivetrain (e.g. Auto, Manual, (A), (M), CVT, S tronic, SPEEDSHIFT, MCT, 7-Speed, quattro, AWD, 4WD, 2WD, RWD, xDrive, 4MATIC)\n"
        "   - Body types, doors, years, chassis codes, and PDF placeholder filler (Sedan, Hatchback, SUV, MPV, Double Cab, 4D, 2020, MY14, W222, F30, CKD, CBU, OTHER COMMERCIAL MAKE, ALL MODELS (COMMERCIAL))\n"
        "3. Keep iconic performance sub-models intact (e.g. 'RS 4 Avant', 'C 63 S', 'M3', '320i', 'GTI').\n"
        "4. Examples:\n"
        "   - \"PERODUA MYVI 1.5L AV (A) 5D HATCHBACK CKD 2022\" -> {\"brand\": \"Perodua\", \"model\": \"Myvi\", \"combined_name\": \"Perodua Myvi\"}\n"
        "   - \"HONDA CIVIC 1.5 TC-P (A) 2018 SEDAN 4-DOOR\" -> {\"brand\": \"Honda\", \"model\": \"Civic\", \"combined_name\": \"Honda Civic\"}\n"
        "   - \"PROTON X50 1.5 TGDI FLAGSHIP (A)\" -> {\"brand\": \"Proton\", \"model\": \"X50\", \"combined_name\": \"Proton X50\"}\n"
        "   - \"Audi RS 4 Avant 4.2 FSI quattro S tronic\" -> {\"brand\": \"Audi\", \"model\": \"RS 4 Avant\", \"combined_name\": \"Audi RS 4 Avant\"}\n"
        "   - \"Mercedes-AMG C 63 S Sedan 4.0L V8 Biturbo AMG SPEEDSHIFT MCT 7-Speed\" -> {\"brand\": \"Mercedes-AMG\", \"model\": \"C 63 S\", \"combined_name\": \"Mercedes-AMG C 63 S\"}\n"
        "   - \"MERCEDES-BENZ S 400 L HYBRID (CKD) MY14 W222 4D SEDAN 7 SP AUTOMATIC\" -> {\"brand\": \"Mercedes-Benz\", \"model\": \"S 400\", \"combined_name\": \"Mercedes-Benz S 400\"}\n"
        "   - \"SANY OTHER COMMERCIAL MAKE SANY\" -> {\"brand\": \"SANY\", \"model\": \"SANY\", \"combined_name\": \"SANY\"}\n"
        "5. Output strictly valid JSON matching the schema."
    )


def simplify_vehicle_name_with_ai(
    raw_brand: str | None,
    raw_model: str | None,
    *,
    gemini_clean_name: str | None = None,
    allow_live_ai: bool = False,
    db: Any | None = None,
    job_id: str | None = None,
    upload_run_id: str | None = None,
    filename: str | None = None,
    timeout_seconds: float = 12.0,
) -> tuple[str, str, str]:
    """Standardize vehicle brand and model into clean Core Brand + Core Model.

    Order:
    1. Strip blocked labels & placeholder filler.
    2. Check persistent `VehicleNameCache` (0 tokens / 0ms on cache hit).
    3. When `allow_live_ai=True` and Gemini keys exist, run the dedicated Step-2
       standardization prompt via `GeminiFleetGateway` and cache the result.
    4. Fall back cleanly to deterministic core-name simplification when offline
       or when `allow_live_ai=False`.
    """
    clean_raw_brand, clean_raw_model = _strip_vehicle_junk_prefix(raw_brand, raw_model)
    _, clean_gem_name = _strip_vehicle_junk_prefix(None, gemini_clean_name)

    if not clean_raw_brand and not clean_raw_model and not clean_gem_name:
        return "", "", ""

    cache_model_input = clean_raw_model or clean_gem_name
    raw_key = _normalize_raw_cache_key(clean_raw_brand, cache_model_input)
    cached = _lookup_cached_vehicle_name(db, raw_key)
    if cached is not None:
        return cached

    if clean_raw_brand and cache_model_input and not cache_model_input.upper().startswith(clean_raw_brand.upper()):
        raw_input = f"{clean_raw_brand} {cache_model_input}".strip()
    else:
        raw_input = (cache_model_input or clean_raw_brand).strip()

    if allow_live_ai and len(raw_input) >= 2:
        pool = get_key_pool()
        all_keys = pool.get_all_keys() if pool else []
        if all_keys:
            from app.services.ai_fleet_gateway import get_fleet_gateway

            prompt = _build_vehicle_standardizer_prompt(raw_input)
            payload = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": 128,
                    "response_mime_type": "application/json",
                    "response_schema": VEHICLE_STANDARDIZER_SCHEMA,
                },
            }

            def _parse_vehicle(data: dict[str, Any]) -> tuple[str, str, str] | None:
                text_part = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                clean_json = re.sub(r"^```json\s*|\s*```$", "", text_part.strip(), flags=re.MULTILINE)
                parsed = json.loads(clean_json)
                if not isinstance(parsed, dict):
                    return None
                raw_b = parsed.get("brand") or parsed.get("simplified_brand")
                raw_m = parsed.get("model") or parsed.get("simplified_model")
                raw_c = parsed.get("combined_name")
                return _sanitize_ai_vehicle_output(raw_b, raw_m, raw_c)

            try:
                res_tuple = get_fleet_gateway().execute_gemini_request(
                    payload=payload,
                    timeout_seconds=timeout_seconds,
                    max_attempts=2,
                    max_wait_seconds=12.0,
                    purpose="vehicle_simplifier",
                    filename=filename,
                    job_id=job_id,
                    upload_run_id=upload_run_id,
                    priority=60,
                    allow_quota_raise=False,
                    parse_fn=_parse_vehicle,
                )
                if res_tuple:
                    sb, sm, comb = res_tuple
                    _persist_cached_vehicle_name(
                        db,
                        raw_key=raw_key,
                        raw_input=raw_input,
                        brand=sb,
                        model=sm,
                        combined=comb,
                        source="gemini_ai",
                    )
                    return sb, sm, comb
            except Exception as exc:
                logger.warning("Gemini vehicle name standardizer fallback note: %s", exc)

    if clean_gem_name:
        return _deterministic_simple_brand_model_fallback(clean_raw_brand, clean_gem_name)

    return _deterministic_simple_brand_model_fallback(clean_raw_brand, clean_raw_model)
