from __future__ import annotations

from decimal import Decimal
import html as html_lib
import logging
import re
from typing import Any
import urllib.parse
import urllib.request

from app.domain.motor.money import ZERO, q2, to_decimal

logger = logging.getLogger(__name__)

WINDSCREEN2U_URL = "https://www.windscreen2u.com/windscreen-price-list-in-malaysia/"
_ALLOWED_HOST = "www.windscreen2u.com"
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

_BRAND_ALIAS_MAP: dict[str, tuple[str, str]] = {
    "perodua": ("Perodua", "perodua"),
    "proton": ("Proton", "proton"),
    "honda": ("Honda", "honda"),
    "toyota": ("Toyota", "toyota"),
    "nissan": ("Nissan", "nissan"),
    "mitsubishi": ("Mitsubishi", "mitsubishi"),
    "mazda": ("Mazda", "mazda"),
    "subaru": ("Subaru", "subaru"),
    "isuzu": ("Isuzu", "isuzu"),
    "volkswagen": ("Volkswagen", "volkswagen"),
    "vw": ("Volkswagen", "volkswagen"),
    "bmw": ("BMW", "bmw"),
    "mercedes": ("Mercedes", "mercedes"),
    "mercedes-benz": ("Mercedes", "mercedes"),
    "mercedes benz": ("Mercedes", "mercedes"),
    "peugeot": ("Peugeot", "peugeot"),
    "kia": ("Kia", "kia"),
    "naza": ("Naza", "naza"),
    "citroen": ("Citroen", "citroen"),
    "citroën": ("Citroen", "citroen"),
    "suzuki": ("Suzuki", "suzuki"),
    "hyundai": ("Hyundai", "hyundai"),
    "volvo": ("Volvo", "volvo"),
    "ford": ("Ford", "ford"),
    "byd": ("BYD", "byd"),
    "chery": ("Chery", "chery"),
    "dongfeng": ("Dongfeng", "dongfeng"),
    "jaecoo": ("Jaecoo", "jaecoo"),
    "gwm": ("GWM", "gwm"),
    "great wall": ("GWM", "gwm"),
    "ora": ("ORA", "ora"),
    "haval": ("Haval", "haval"),
    "chevrolet": ("Chevrolet", "chevrolet"),
    "lexus": ("Lexus", "lexus"),
    "audi": ("Audi", "audi"),
    "bentley": ("Bentley", "bentley"),
    "range rover": ("Range Rover", "rangerover"),
    "ranger rover": ("Range Rover", "rangerover"),
    "land rover": ("Range Rover", "rangerover"),
    "aston martin": ("Aston Martin", "astonmartin"),
    "maserati": ("Maserati", "maserati"),
    "porsche": ("Porsche", "porsche"),
    "ferrari": ("Ferrari", "ferrari"),
    "jaguar": ("Jaguar", "jaguar"),
    "tesla": ("Tesla", "tesla"),
    "rolls-royce": ("Rolls-Royce", "rollsroyce"),
    "rolls royce": ("Rolls-Royce", "rollsroyce"),
}

_VARIANT_TAG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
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
    ("variants", re.compile(r"\bvariants?\b", re.IGNORECASE)),
    ("p85d", re.compile(r"\bp85d\b", re.IGNORECASE)),
    ("p90d", re.compile(r"\bp90d\b", re.IGNORECASE)),
)

_CHASSIS_CODE_RE = re.compile(
    r"\b("
    r"d55l|d74a|blm|fl|"
    r"sr4|eg|so4|ek|s5a|et|fe|fk8|s9a|3c4|"
    r"sv4|s84|ua|sda|tao|t2a|sx8|gd8|mn|gm2|tmo|gm6|t9a|gn|"
    r"cv20|cv31|cv35|acv40|acv51|xv70|anh10|agh20|"
    r"n17|n18|c22|j32|j33|t30|t31|t32|b14|n16|c23|c24|c26|c27|a31|a32|a33|d22|d40|e25|r34|r35|r36|"
    r"sj|sk|rt50|mu-?7|mk5|mk6|mk7|"
    r"e39|e60|e90|f10|f30|g20|g30|e89|g29|"
    r"w220|w221|w222|w169|w177|w245|w246|w203|w204|w205|w210|w211|w212|w213|"
    r"w218|w219|x253|w163|w164|c117|c118|w903|wdb463|"
    r"p24|ka4|cn7|xd|md|ad|"
    r"xe20|gse20|xe10|xf40|xf50|xv60|xz10|az10|al20|agl20|ala10|alh10|zwa10|j200|mzaa10|mzah10|l10|ggh31|"
    r"l538|l551|l320|l494|j35c|tb|tc|lw|ly|"
    r"b5|b6|b7|b8|b9|c5|c6|c7|c8|4m"
    r")\b",
    re.IGNORECASE,
)

_MODEL_TYPO_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcayanne\b", re.IGNORECASE), "cayenne"),
    (re.compile(r"\bcarerra\b", re.IGNORECASE), "carrera"),
    (re.compile(r"\bvoque\b", re.IGNORECASE), "vogue"),
    (re.compile(r"\bspinter\b", re.IGNORECASE), "sprinter"),
    (re.compile(r"\bm-glass\b", re.IGNORECASE), "m class"),
    (re.compile(r"\bg-class\b", re.IGNORECASE), "g class"),
)


def _clean_html_text(text: str) -> str:
    cleaned = html_lib.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return " ".join(cleaned.split()).strip()


def canonicalize_windscreen_brand(raw_brand: str | None) -> tuple[str, str] | None:
    """Return (display_brand, brand_key) if known, or normalized key for custom headings."""
    if not raw_brand:
        return None
    s = " ".join(raw_brand.strip().split()).lower()
    if s in _BRAND_ALIAS_MAP:
        return _BRAND_ALIAS_MAP[s]
    for alias, pair in sorted(_BRAND_ALIAS_MAP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if s == alias or s.startswith(alias + " "):
            return pair
    cleaned = re.sub(r"[^a-z0-9]", "", s)
    if not cleaned:
        return None
    return (raw_brand.strip(), cleaned)


def _brand_from_heading(heading: str) -> tuple[str, str] | None:
    h = heading.strip()
    h = re.sub(r"^windscreen\s+price\s+for\s+", "", h, flags=re.IGNORECASE)
    h = re.sub(r"\s+windscreen\s+price\s+list.*$", "", h, flags=re.IGNORECASE)
    h = h.strip(" :-–—")
    return canonicalize_windscreen_brand(h)


def _brand_from_row_prefix(row_label: str) -> tuple[str, str] | None:
    s = re.sub(r"^(?:all-new|facelifted)\s+", "", row_label.strip(), flags=re.IGNORECASE)
    s_low = s.lower()
    # Special case: "Kia / Naza Forte" -> Kia
    if s_low.startswith("kia / naza") or s_low.startswith("kia/naza"):
        return ("Kia", "kia")
    # Special case: "Mazda2", "Mazda3", "Mazda5", "Mazda6"
    if re.match(r"^mazda\d\b", s_low):
        return ("Mazda", "mazda")
    for alias in sorted(_BRAND_ALIAS_MAP.keys(), key=len, reverse=True):
        if re.match(rf"^{re.escape(alias)}(?:\b|[^a-z])", s_low):
            return _BRAND_ALIAS_MAP[alias]
    return None


def _parse_year_bounds(label: str) -> tuple[int | None, int | None]:
    # 1. Explicit range: (2009-2021), (2014–2021), 2009-2021
    m = re.search(r"\b((?:19|20)\d{2})\s*[-–]\s*((?:19|20)\d{2})\b", label)
    if m:
        y1, y2 = int(m.group(1)), int(m.group(2))
        return (min(y1, y2), max(y1, y2))

    # 2. Open-ended range: (2022+), 2018+, (2012-Present), (2018-New), (2024 onwards)
    m_open = re.search(r"\b((?:19|20)\d{2})\s*(?:\+|[-–]\s*(?:present|new)\b|\s+onwards\b)", label, flags=re.IGNORECASE)
    if m_open:
        return (int(m_open.group(1)), None)

    # 3. Single parenthetical year: (2014)
    m_single = re.search(r"\(\s*((?:19|20)\d{2})\s*\)", label)
    if m_single:
        y = int(m_single.group(1))
        return (y, y)

    return (None, None)


def _parse_coverage_bounds(raw_cov: str) -> tuple[Decimal, Decimal, bool] | None:
    s = (raw_cov or "").upper().replace("RM", "").replace("MYR", "").replace(",", "").strip()
    m_range = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)", s)
    if m_range:
        lo = q2(to_decimal(m_range.group(1), ZERO))
        hi = q2(to_decimal(m_range.group(2), ZERO))
        if lo > ZERO and hi >= lo:
            return (lo, hi, True)
        return None
    m_single = re.fullmatch(r"(\d+(?:\.\d+)?)", s)
    if m_single:
        amt = q2(to_decimal(m_single.group(1), ZERO))
        if amt > ZERO:
            return (amt, amt, False)
    return None


def _extract_variant_tags(label: str) -> list[str]:
    tags: list[str] = []
    for tag_name, pattern in _VARIANT_TAG_PATTERNS:
        if pattern.search(label):
            if tag_name == "sensor" and "rain sensor" in tags:
                continue
            if tag_name not in tags:
                tags.append(tag_name)
    return tags


def _extract_chassis_codes(label: str) -> list[str]:
    found: list[str] = []
    for m in _CHASSIS_CODE_RE.finditer(label):
        code = m.group(1).lower().replace("-", "")
        if code not in found:
            found.append(code)
    return found


def normalize_model_for_catalog(raw_label: str, brand: str) -> str:
    s = raw_label.strip().strip('"').strip("'").strip()
    s = re.sub(r"\b(?:all-new|facelifted)\b", " ", s, flags=re.IGNORECASE)
    # Remove leading brand words
    brand_prefixes = [
        brand,
        "Range Rover",
        "Ranger Rover",
        "Rolls-Royce",
        "Rolls Royce",
        "Kia / Naza",
        "Kia/Naza",
        "Citroën",
        "Citroen",
        "Naza",
    ]
    for pref in sorted(set(brand_prefixes), key=len, reverse=True):
        s = re.sub(rf"^\s*{re.escape(pref)}(?=\b|\d)", " ", s, flags=re.IGNORECASE)
    # Apply typo fixes
    for pat, repl in _MODEL_TYPO_FIXES:
        s = pat.sub(repl, s)
    # Remove parenthetical year/variant/alias groups
    s = re.sub(r"\([^)]*\)", " ", s)
    # Remove unparenthesized year range tokens like 2018+, 2003-2010, 2024 onwards (keep model numbers like 2008, 3008, 5008!)
    s = re.sub(r"\b(?:19|20)\d{2}\s*(?:\+|[-–]\s*(?:(?:19|20)\d{2}|present|new)\b|\s+onwards\b)", " ", s, flags=re.IGNORECASE)
    # Remove "with ..." trailing variant clauses (e.g. "with Honda SENSING", "with HUD", "with ADAS Camera Sensor")
    s = re.sub(r"\bwith\s+.*$", " ", s, flags=re.IGNORECASE)
    # Remove engine displacement / transmission / hybrid noise
    s = re.sub(r"\b\d+(?:\.\d+)?\s*[lL]\b", " ", s)
    s = re.sub(r"\b(?:ivt|cvt|at|mt|dct|s-?hybrid)\b", " ", s, flags=re.IGNORECASE)
    # Remove trim/variant tags from normalized base model
    s = re.sub(r"\b(?:prime|standard|executive|premium|flagship|variants?|camera|sensor|hud|mc1)\b", " ", s, flags=re.IGNORECASE)
    # Remove chassis codes from base model when another model name exists
    without_chassis = _CHASSIS_CODE_RE.sub(" ", s)
    if re.sub(r"[^a-z0-9]", "", without_chassis.lower()):
        s = without_chassis
    s = re.sub(r"[,/]+", " ", s)
    s = re.sub(r"[^a-zA-Z0-9\s-]", " ", s)
    s = s.replace("-", " ")
    return " ".join(s.lower().split()).strip()


def fetch_windscreen2u_html(timeout: int = 15) -> str:
    """Fetch Windscreen2U Malaysia price list HTML with strict HTTPS host check."""
    parsed = urllib.parse.urlparse(WINDSCREEN2U_URL)
    if parsed.scheme != "https" or parsed.hostname != _ALLOWED_HOST:
        raise ValueError(f"Blocked unexpected windscreen pricelist URL: {WINDSCREEN2U_URL}")
    req = urllib.request.Request(
        WINDSCREEN2U_URL,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="ignore")


def parse_windscreen2u_html(html_text: str) -> list[dict[str, Any]]:
    """Parse Windscreen2U HTML into structured car windscreen coverage rows.

    Always ignores the webpage's 3rd 'Price to Pay' column during pricing and relies
    on deterministic backend Decimal(0.15) calculation from Coverage Value (RM).
    """
    if not html_text:
        return []

    parts = re.split(r"(<table\b.*?</table>)", html_text, flags=re.IGNORECASE | re.DOTALL)
    entries: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for idx in range(1, len(parts), 2):
        before_html = parts[idx - 1]
        table_html = parts[idx]
        headings = re.findall(r"<h[1-4][^>]*>(.*?)</h[1-4]>", before_html, flags=re.IGNORECASE | re.DOTALL)
        heading_brand = _brand_from_heading(_clean_html_text(headings[-1])) if headings else None

        raw_rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.IGNORECASE | re.DOTALL)
        if not raw_rows:
            continue

        parsed_rows: list[list[str]] = []
        for tr in raw_rows:
            cells = [_clean_html_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.IGNORECASE | re.DOTALL)]
            if cells:
                parsed_rows.append(cells)

        if len(parsed_rows) < 2:
            continue

        header = [c.lower() for c in parsed_rows[0]]
        if len(header) < 2 or "model" not in header[0] or "coverage" not in header[1]:
            continue

        for cells in parsed_rows[1:]:
            if len(cells) < 2:
                continue
            raw_label = cells[0].strip().strip('"').strip("'").strip()
            if not raw_label:
                continue

            cov_bounds = _parse_coverage_bounds(cells[1])
            if cov_bounds is None:
                continue
            cov_min, cov_max, is_range = cov_bounds

            row_brand = _brand_from_row_prefix(raw_label)
            eff_brand_pair = row_brand or heading_brand
            if eff_brand_pair is None:
                continue
            brand_name, brand_key = eff_brand_pair

            dedup_key = (brand_key, raw_label.lower())
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            year_from, year_to = _parse_year_bounds(raw_label)
            variant_tags = _extract_variant_tags(raw_label)
            chassis_codes = _extract_chassis_codes(raw_label)
            norm_model = normalize_model_for_catalog(raw_label, brand_name)
            if not norm_model and chassis_codes:
                norm_model = chassis_codes[0]
            if not norm_model:
                continue

            entries.append(
                {
                    "brand": brand_name,
                    "brand_key": brand_key,
                    "raw_model_label": raw_label,
                    "normalized_model": norm_model,
                    "chassis_codes": chassis_codes,
                    "year_from": year_from,
                    "year_to": year_to,
                    "variant_tags": variant_tags,
                    "coverage_min": cov_min,
                    "coverage_max": cov_max,
                    "is_range": is_range,
                    "source_url": WINDSCREEN2U_URL,
                }
            )

    return entries


class WindscreenScraper:
    """Compatibility wrapper around Windscreen2U HTML parser."""

    URL = WINDSCREEN2U_URL

    def __init__(self, html_text: str | None = None):
        self.rows = parse_windscreen2u_html(html_text if html_text is not None else fetch_windscreen2u_html())
