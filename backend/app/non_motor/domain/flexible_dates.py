"""Flexible Non-Motor policy date parsing, duration labeling, and expiry urgency."""

from __future__ import annotations

from datetime import date, datetime, timezone
import re
from typing import Any

DEFAULT_THRESHOLDS: dict[str, int] = {
    "prepare_days": 90,
    "issue_window_days": 60,
    "urgent_days": 30,
}

_DATE_FORMATS: tuple[str, ...] = (
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%m/%d/%Y",
)


def parse_flexible_policy_date(raw: str | None) -> date | None:
    """Parse Malaysian & ISO dates flexibly (supports any policy duration)."""
    txt = str(raw or "").strip()
    if not txt:
        return None
    txt = re.sub(r"\s+\d{1,2}:\d{2}(:\d{2})?.*$", "", txt).split("T")[0].strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    return None


def compute_duration_days(start: date | None, end: date | None) -> int | None:
    """Return inclusive calendar day span between start and end dates."""
    if not start or not end or end < start:
        return None
    return (end - start).days + 1


def format_duration_label(days: int | None) -> str:
    """Format exact duration label for short-term and annual policies (9d, 11d, 2w, 3m, 1y)."""
    if days is None or days <= 0:
        return ""
    if 360 <= days <= 367:
        return "1 year"
    if days % 7 == 0 and days <= 56:
        weeks = days // 7
        return f"{weeks} week{'s' if weeks != 1 else ''}"
    if 28 <= days <= 32:
        return "1 month"
    if 88 <= days <= 93:
        return "3 months"
    if 178 <= days <= 185:
        return "6 months"
    if days == 1:
        return "1 day"
    return f"{days} days"


def compute_expiry_info(
    expiry_date: date | None,
    thresholds: dict[str, int] | None = None,
    *,
    today: date | None = None,
    prepare_days: int = 90,
    issue_window_days: int = 60,
    urgent_days: int = 30,
) -> dict[str, Any]:
    """Classify policy expiry into expired / urgent_30 / issue_window_60 / prepare_90 / healthy."""
    ref_today = today or datetime.now(timezone.utc).date()
    if expiry_date is None:
        return {"days_until_expiry": None, "urgency": "unknown", "urgency_label": "No expiry date"}

    t = thresholds or {}
    urgent_d = int(t.get("urgent_days", urgent_days))
    issue_d = int(t.get("issue_window_days", issue_window_days))
    prep_d = int(t.get("prepare_days", prepare_days))
    days = (expiry_date - ref_today).days

    if days < 0:
        return {"days_until_expiry": days, "urgency": "expired", "urgency_label": f"Expired {abs(days)}d ago"}
    if days == 0:
        return {"days_until_expiry": 0, "urgency": "urgent_30", "urgency_label": "Expires today"}
    if days <= urgent_d:
        return {"days_until_expiry": days, "urgency": "urgent_30", "urgency_label": f"{days}d left (Urgent)"}
    if days <= issue_d:
        return {"days_until_expiry": days, "urgency": "issue_window_60", "urgency_label": f"{days}d left (Issue window)"}
    if days <= prep_d:
        return {"days_until_expiry": days, "urgency": "prepare_90", "urgency_label": f"{days}d left (Prepare)"}
    return {"days_until_expiry": days, "urgency": "healthy", "urgency_label": f"{days}d left"}
