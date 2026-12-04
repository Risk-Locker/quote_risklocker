"""WhatsApp Teaser Formatter for Underwriter Marketing Comparison."""

from __future__ import annotations

from typing import Any, Callable
from sqlalchemy.orm import Session

from app.services.marketing_comparison.whatsapp_teaser_service import (
    build_teaser_fact_pack,
    render_builtin_teaser,
)


def format_whatsapp_teaser_from_data(data: dict[str, Any]) -> str:
    """Format a clean, executive WhatsApp teaser message from raw comparison data dict."""
    fact_pack = build_teaser_fact_pack(data)
    return render_builtin_teaser(fact_pack, {"format": "executive_points"})


def format_whatsapp_teaser(
    db: Session,
    tenure_id: str,
    get_comparison_fn: Callable[[Session, str], dict[str, Any]],
) -> str:
    """Format a clean, executive WhatsApp teaser message comparing all underwriters for client messaging."""
    data = get_comparison_fn(db, tenure_id)
    return format_whatsapp_teaser_from_data(data)
