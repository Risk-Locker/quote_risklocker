"""Authoritative Quotation Validity Date domain engine.

In the Quotation Workspace, validity is computed dynamically from the current calendar
date in Malaysia (`Asia/Kuala_Lumpur`) whenever the workspace is opened or rendered,
independent of source PDF upload/issue dates or tenure years:
- STMB (`Syarikat Takaful Malaysia Am Berhad` / `Takaful Malaysia` / `STMB`): 1 day
  inclusive (present date only, `today + 0 days`).
- All other companies: 7 days inclusive (`today + 6 days`).
Same-day manual overrides/clears are respected for the rest of that Malaysia day.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from typing import Any
from zoneinfo import ZoneInfo

QUOTATION_VALIDITY_INCLUSIVE_DAYS = 7
STMB_QUOTATION_VALIDITY_INCLUSIVE_DAYS = 1
AUTO_WORKSPACE_VALIDITY_SOURCES = frozenset({
    "workspace_today_plus_6d",
    "workspace_today_stmb_1d",
})
_STMB_WORD_RE = re.compile(r"\bSTMB\b")
_MALAYSIA_TZ = ZoneInfo("Asia/Kuala_Lumpur")
_MYT_FALLBACK_TZ = timezone(timedelta(hours=8))

MONTH_NAMES: tuple[str, ...] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

_MONTH_LOOKUP: dict[str, int] = {
    "jan": 1, "january": 1, "januari": 1,
    "feb": 2, "february": 2, "februari": 2,
    "mar": 3, "march": 3, "mac": 3,
    "apr": 4, "april": 4,
    "may": 5, "mei": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7, "julai": 7,
    "aug": 8, "august": 8, "ogos": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "okt": 10, "oktober": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12, "dis": 12, "disember": 12,
}

_DATE_EXTRACT_RE = re.compile(
    r"(?:"
    r"\d{4}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,2}"
    r"|\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{4}"
    r"|\d{1,2}[\s\-]+[A-Za-z]{3,10}[\s\-]+\d{4}"
    r")"
)

_ISSUE_LABELS: tuple[str, ...] = (
    "date of issue / time",
    "tarikh dikeluarkan / waktu",
    "tarikh cadangan atau pengisytiharan",
    "tarikh dikeluarkan",
    "date of issue",
    "issued date",
    "issue date",
    "date issued",
    "quotation date",
    "quote date",
    "tarikh sebutharga",
    "tarikh sebut harga",
    "tarikh quotation",
    "tarikh cadangan",
    "date of proposal",
    "printed date",
    "date printed",
    "tarikh dicetak",
    "date generated",
    "generated date",
)

_SUBTITLE_SKIP_PHRASES: tuple[str, ...] = (
    "tarikh cadangan",
    "pengisytiharan",
    "date of issue",
    "tarikh dikeluarkan",
    "issued date",
    "quotation date",
    "tarikh sebutharga",
    "tarikh sebut harga",
    "date printed",
    "printed date",
    "tarikh dicetak",
    "date generated",
    "generated date",
    "waktu",
    "time",
)

_EXCLUDED_CONTEXT_PHRASES: tuple[str, ...] = (
    "period of insurance",
    "period of insurans",
    "tempoh insurans",
    "tempoh takaful",
    "period of cover",
    "period of takaful",
    "start date",
    "expiry date",
    "effective date",
    "tarikh berkuatkuasa",
    "valid until",
    "validity",
    "sah sehingga",
    "tarikh luput",
    "date of birth",
    "tarikh lahir",
    "ncd effective",
)


def _valid_year(year: int) -> bool:
    return 2000 <= year <= 2099


def _safe_date(year: int, month: int, day: int) -> date | None:
    if not _valid_year(year):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _strip_time_suffix(text: str) -> str:
    s = text.strip()
    s = re.sub(r"[T\s]+\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:\s*(?:AM|PM|UTC|GMT|MYT|[+-]\d{2}:?\d{2})|Z)?\s*$", "", s, flags=re.IGNORECASE)
    return s.strip()


def parse_source_date(raw: date | datetime | str | None) -> date | None:
    """Parse Malaysian DMY, ISO YMD, named-month (EN/BM), or 8-digit compact dates strictly.

    Never interprets US MM-DD-YYYY and enforces 4-digit years in 2000..2099 so NRICs
    and quotation/policy IDs are never misread as dates.
    """
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date() if _valid_year(raw.year) else None
    if isinstance(raw, date):
        return raw if _valid_year(raw.year) else None

    s = str(raw).strip()
    if not s:
        return None
    s = _strip_time_suffix(s)
    # Collapse loose spacing around separators (e.g. "2026 - 01 -07" or "30 -11-2026")
    s = re.sub(r"\s*([-/.])\s*", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()

    # 1. YMD: YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD
    m_ymd = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m_ymd:
        return _safe_date(int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3)))

    # 2. DMY: DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY
    m_dmy = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)
    if m_dmy:
        return _safe_date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))

    # 3. Named month: D Month YYYY / DD-MMM-YYYY / DD Month, YYYY (EN & Malay)
    m_named = re.fullmatch(r"(\d{1,2})[\s\-]+([A-Za-z]+),?[\s\-]+(\d{4})", s)
    if m_named:
        month_num = _MONTH_LOOKUP.get(m_named.group(2).lower())
        if month_num:
            return _safe_date(int(m_named.group(3)), month_num, int(m_named.group(1)))

    # 4. Compact 8-digit: YYYYMMDD or DDMMYYYY (2000..2099 only)
    if re.fullmatch(r"\d{8}", s):
        if s[:2] == "20":
            dt = _safe_date(int(s[:4]), int(s[4:6]), int(s[6:8]))
            if dt:
                return dt
        if s[4:6] == "20":
            return _safe_date(int(s[4:8]), int(s[2:4]), int(s[:2]))

    return None


def _first_date_in_segment(segment: str) -> date | None:
    for match in _DATE_EXTRACT_RE.finditer(segment):
        parsed = parse_source_date(match.group(0))
        if parsed is not None:
            return parsed
    return None


def _is_excluded_line(line_lower: str) -> bool:
    return any(excl in line_lower for excl in _EXCLUDED_CONTEXT_PHRASES)


def _is_issue_label_line(line_lower: str) -> bool:
    if _is_excluded_line(line_lower):
        return False
    norm = re.sub(r"\s+", " ", line_lower.strip(" :-\t"))
    return any(lbl in norm for lbl in _ISSUE_LABELS)


def extract_issue_date_from_text(text: str | None) -> tuple[date | None, str]:
    """Extract the source PDF generation/issue date across Malaysian insurer formats."""
    if not text or not str(text).strip():
        return None, ""

    raw_text = str(text)

    # Strategy 1: AmAssurance / Kurnia / Liberty column-stacked table
    # e.g. Insured Name \n Issued Date \n Vehicle Class ... \n NAME \n 22-05-2026 ...
    amgen_header = re.search(
        r"Insured\s+Name\s+Issued\s+Date\s+Vehicle\s+Class\s+Capacity\s+Vehicle\s+No\s+Trailer\s+No\s+Named\s+Driver\s+"
        r"(?P<name>[A-Z][A-Z0-9 &.,()/''-]{2,100}?)\s+"
        r"(?P<issue>\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*\d{4})",
        raw_text,
        re.IGNORECASE | re.DOTALL,
    )
    if amgen_header:
        dt = parse_source_date(amgen_header.group("issue"))
        if dt is not None:
            return dt, "amgen_table_issued_date"

    lines = [ln.strip() for ln in raw_text.splitlines()]
    non_empty_indices = [idx for idx, ln in enumerate(lines) if ln]

    # Strategy 2 & 3: Same-line label OR stacked bilingual labels + timestamped values
    for pos, idx in enumerate(non_empty_indices):
        line = lines[idx]
        low = line.lower()
        if not _is_issue_label_line(low):
            continue

        # Check after ":" or directly on same line after the matched label
        candidate_tail = line.split(":", 1)[1].strip() if ":" in line else line
        same_line_dt = _first_date_in_segment(candidate_tail)
        if same_line_dt is not None:
            return same_line_dt, "issue_date_same_line"

        # Look ahead up to 6 non-empty lines, skipping subtitle headers & bare colons
        looked = 0
        for next_idx in non_empty_indices[pos + 1 :]:
            nxt = lines[next_idx]
            nxt_low = nxt.lower()
            if nxt in {":", "-", "/"}:
                continue
            if _is_excluded_line(nxt_low):
                break
            looked += 1
            nxt_dt = _first_date_in_segment(nxt)
            if nxt_dt is not None:
                return nxt_dt, "issue_date_stacked_label"
            # Skip paired EN/BM subtitle lines (e.g. "Pengisytiharan", "Tarikh Dikeluarkan / Waktu")
            if any(sub in nxt_low for sub in _SUBTITLE_SKIP_PHRASES):
                if looked >= 6:
                    break
                continue
            if looked >= 6:
                break

    # Strategy 4: Berjaya Sompo inverted value-above-label row (e.g. "07-05-2026\nIssued date")
    for pos, idx in enumerate(non_empty_indices):
        if pos == 0:
            continue
        low = lines[idx].lower().strip(" :-\t")
        if low in {"issued date", "issue date", "quotation date", "date of issue", "tarikh dikeluarkan"}:
            prev_line = lines[non_empty_indices[pos - 1]]
            if not _is_excluded_line(prev_line.lower()):
                prev_dt = _first_date_in_segment(prev_line)
                if prev_dt is not None:
                    return prev_dt, "issue_date_inverted_row"

    return None, ""


def extract_issue_date_from_filename(filename: str | None) -> date | None:
    """Fallback extraction of source PDF issue date from the uploaded filename."""
    if not filename or not str(filename).strip():
        return None
    stem = str(filename).strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    stem = re.sub(r"\.pdf$", "", stem, flags=re.IGNORECASE)

    # 1. Delimited dates in filename (e.g. 2026-01-07_DEW56.pdf, 07-01-2026_Quote.pdf)
    for match in re.finditer(r"(?<![A-Za-z0-9])(\d{4}[-.]\d{1,2}[-.]\d{1,2}|\d{1,2}[-.]\d{1,2}[-.]\d{4})(?![A-Za-z0-9])", stem):
        dt = parse_source_date(match.group(1))
        if dt is not None:
            return dt

    # 2. Compact 8-digit tokens split on non-alphanumeric separators (ignores QM12351901 / RL260001732)
    for token in re.split(r"[^A-Za-z0-9]+", stem):
        if re.fullmatch(r"\d{8}", token):
            dt = parse_source_date(token)
            if dt is not None:
                return dt

    return None


def compute_quotation_validity_date(
    issue_date: date | datetime | str | None,
    *,
    inclusive_days: int = QUOTATION_VALIDITY_INCLUSIVE_DAYS,
) -> date | None:
    """Compute inclusive N-day quotation validity date (`base_date + (N - 1) days`)."""
    parsed = parse_source_date(issue_date)
    if parsed is None:
        return None
    return parsed + timedelta(days=max(0, inclusive_days - 1))


def get_malaysia_today() -> date:
    """Return today's calendar date in Malaysia (`Asia/Kuala_Lumpur`, UTC+8)."""
    try:
        return datetime.now(_MALAYSIA_TZ).date()
    except Exception:
        return datetime.now(_MYT_FALLBACK_TZ).date()


def compute_today_validity_date(
    today: date | None = None,
    *,
    inclusive_days: int = QUOTATION_VALIDITY_INCLUSIVE_DAYS,
) -> date:
    """Compute Quotation Workspace validity date from today (`today + (N - 1) days`)."""
    base_dt = today if today is not None else get_malaysia_today()
    return base_dt + timedelta(days=max(0, inclusive_days - 1))


def _iso_timestamp_to_malaysia_date(raw_ts: str | None) -> date | None:
    """Convert an ISO-8601 decision timestamp into its Malaysia (`Asia/Kuala_Lumpur`) date."""
    if not raw_ts or not str(raw_ts).strip():
        return None
    text = str(raw_ts).strip()
    iso_candidate = f"{text[:-1]}+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError:
        return parse_source_date(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        return dt.astimezone(_MALAYSIA_TZ).date()
    except Exception:
        return dt.astimezone(_MYT_FALLBACK_TZ).date()


def is_stmb_company(
    *,
    company: Any | None = None,
    company_name: str | None = None,
    fields: dict[str, Any] | None = None,
) -> bool:
    """Return True strictly when the quotation is assigned to STMB / Takaful Malaysia.

    Never matches generic Takaful operators such as Etiqa General Takaful or Zurich General Takaful.
    When an explicit assigned `company` is supplied, its attributes are authoritative so stale
    extracted text never overrides the assigned insurer.
    """
    candidates: list[str] = []
    if company is not None:
        getter = company.get if isinstance(company, dict) else (lambda k: getattr(company, k, None))
        for attr in ("slug", "company_key", "name"):
            val = str(getter(attr) or "").strip()
            if val:
                candidates.append(val)
    elif company_name is not None and str(company_name).strip():
        candidates.append(str(company_name).strip())
    else:
        for key in ("insurance_company", "insurer", "company_name", "insurer_name"):
            val = _extract_field_scalar(fields, key)
            if val:
                candidates.append(val)

    for candidate in candidates:
        norm = re.sub(r"[^A-Z0-9]+", " ", candidate.upper()).strip()
        if (
            _STMB_WORD_RE.search(norm)
            or "SYARIKAT TAKAFUL" in norm
            or norm == "TAKAFUL MALAYSIA"
            or norm.startswith("TAKAFUL MALAYSIA ")
        ):
            return True
    return False


def get_workspace_validity_inclusive_days(
    *,
    company: Any | None = None,
    company_name: str | None = None,
    fields: dict[str, Any] | None = None,
) -> int:
    """Return 1 inclusive day for STMB (present date only) and 7 (+6 days) for all others."""
    if is_stmb_company(company=company, company_name=company_name, fields=fields):
        return STMB_QUOTATION_VALIDITY_INCLUSIVE_DAYS
    return QUOTATION_VALIDITY_INCLUSIVE_DAYS


def resolve_workspace_validity_field(
    fields: dict[str, Any] | None,
    scalar_decisions: dict[str, Any] | None = None,
    *,
    today: date | None = None,
    company: Any | None = None,
    company_name: str | None = None,
) -> dict[str, Any]:
    """Resolve the dynamic `valid_until` field strictly for Quotation Workspace & export.

    Defaults on every workspace open/render to `today (MYT)` for STMB (1 day inclusive)
    or `today (MYT) + 6 days` (7 days inclusive) for all other insurers, regardless of
    source PDF issue dates, upload dates, cover notes, or tenure years. Manual edits or
    clears made on the same Malaysia calendar day remain active for that day and reset
    automatically to the company rule on any subsequent calendar day.
    """
    today_dt = today if today is not None else get_malaysia_today()
    inclusive_days = get_workspace_validity_inclusive_days(
        company=company,
        company_name=company_name,
        fields=fields,
    )
    auto_iso = compute_today_validity_date(today_dt, inclusive_days=inclusive_days).isoformat()
    auto_source = (
        "workspace_today_stmb_1d"
        if inclusive_days == STMB_QUOTATION_VALIDITY_INCLUSIVE_DAYS
        else "workspace_today_plus_6d"
    )
    today_iso = today_dt.isoformat()

    decision_meta = (scalar_decisions or {}).get("valid_until")
    if isinstance(decision_meta, dict) and _iso_timestamp_to_malaysia_date(decision_meta.get("decided_at")) == today_dt:
        decision_kind = decision_meta.get("decision")
        if decision_kind == "clear":
            return {
                "value": "",
                "detected_value": auto_iso,
                "base_date": today_iso,
                "status": "ready",
                "warnings": [],
                "message": "",
                "source": "manual_clear",
            }
        if decision_kind == "edit":
            existing_raw = _extract_field_scalar(fields, "valid_until")
            if existing_raw == "":
                return {
                    "value": "",
                    "detected_value": auto_iso,
                    "base_date": today_iso,
                    "status": "ready",
                    "warnings": [],
                    "message": "",
                    "source": "manual_clear",
                }
            if existing_raw.upper() in {"N/A", "TBA"}:
                return {
                    "value": existing_raw.upper(),
                    "detected_value": auto_iso,
                    "base_date": today_iso,
                    "status": "ready",
                    "warnings": [],
                    "message": "",
                    "source": "manual",
                }
            existing_dt = parse_source_date(existing_raw)
            if existing_dt is not None:
                existing_iso = existing_dt.isoformat()
                return {
                    "value": existing_iso,
                    "detected_value": auto_iso,
                    "base_date": today_iso,
                    "status": "ready",
                    "warnings": [],
                    "message": "",
                    "source": auto_source if existing_iso == auto_iso else "manual",
                }
            return {
                "value": existing_raw,
                "detected_value": auto_iso,
                "base_date": today_iso,
                "status": "ready",
                "warnings": [],
                "message": "",
                "source": "manual",
            }

    return {
        "value": auto_iso,
        "detected_value": auto_iso,
        "base_date": today_iso,
        "status": "ready",
        "warnings": [],
        "message": "",
        "source": auto_source,
    }


def format_quotation_validity_display(raw: date | datetime | str | None) -> str:
    """Format a validity date as `6 December 2026` (no leading zero on single-digit day)."""
    if raw is None:
        return ""
    raw_str = raw.isoformat() if isinstance(raw, (date, datetime)) else str(raw).strip()
    if not raw_str:
        return ""
    parsed = parse_source_date(raw)
    if parsed is None:
        return raw_str
    return f"{parsed.day} {MONTH_NAMES[parsed.month - 1]} {parsed.year}"


def _extract_field_scalar(fields: dict[str, Any] | None, key: str) -> str:
    if not fields:
        return ""
    raw = fields.get(key)
    val = raw.get("value") if isinstance(raw, dict) else raw
    return str(val or "").strip()


def resolve_quotation_validity(
    fields: dict[str, Any] | None,
    *,
    raw_text: str = "",
    source_filename: str = "",
) -> tuple[date | None, date | None, str]:
    """Resolve `(issue_date, valid_until, source)` using strict source-PDF precedence."""
    field_issue = parse_source_date(_extract_field_scalar(fields, "issue_date"))
    if field_issue is not None:
        return field_issue, compute_quotation_validity_date(field_issue), "issue_date_field"

    text_issue, text_source = extract_issue_date_from_text(raw_text)
    if text_issue is not None:
        return text_issue, compute_quotation_validity_date(text_issue), text_source or "issue_date_text"

    fn_issue = extract_issue_date_from_filename(source_filename)
    if fn_issue is not None:
        return fn_issue, compute_quotation_validity_date(fn_issue), "filename_issue_date"

    return None, None, ""


def apply_quotation_validity_to_fields(
    fields: dict[str, Any],
    *,
    raw_text: str = "",
    source_filename: str = "",
) -> dict[str, Any]:
    """Populate `issue_date` and `valid_until` (`issue_date + 6 days`) on draft fields.

    If neither the source PDF nor its filename provides an issue date, sets `valid_until`
    to empty with `status="check_needed"` instead of falling back to system/cover dates.
    """
    issue_dt, validity_dt, source = resolve_quotation_validity(
        fields,
        raw_text=raw_text,
        source_filename=source_filename,
    )
    if issue_dt is not None and validity_dt is not None:
        issue_iso = issue_dt.isoformat()
        valid_iso = validity_dt.isoformat()
        fields["issue_date"] = {
            "value": issue_iso,
            "detected_value": issue_iso,
            "status": "ready",
            "warnings": [],
            "message": "",
            "source": source,
        }
        fields["valid_until"] = {
            "value": valid_iso,
            "detected_value": valid_iso,
            "status": "ready",
            "warnings": [],
            "message": "",
            "source": f"derived_from_{source}",
        }
        if "quotation_validity" in fields:
            fields["quotation_validity"] = {
                "value": valid_iso,
                "detected_value": valid_iso,
                "status": "ready",
                "warnings": [],
                "message": "",
            }
    else:
        fields["valid_until"] = {
            "value": "",
            "detected_value": "",
            "status": "check_needed",
            "warnings": ["Source PDF issue date not detected."],
            "message": "Please enter Quotation Validity Date.",
        }
        if "quotation_validity" in fields:
            fields["quotation_validity"] = {
                "value": "",
                "detected_value": "",
                "status": "check_needed",
                "warnings": ["Source PDF issue date not detected."],
                "message": "Please enter Quotation Validity Date.",
            }
    return fields
