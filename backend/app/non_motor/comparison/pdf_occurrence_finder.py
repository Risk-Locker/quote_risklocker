"""Zero-regex AI citation page resolver for Non-Motor documents (no PyMuPDF text dump)."""

from __future__ import annotations

from typing import Any

from app.non_motor.extraction.page_telemetry import count_pdf_pages


def find_value_occurrences_in_pdf(
    pdf_bytes: bytes | None,
    queries: list[str],
    *,
    fallback_pages: list[int] | None = None,
    page_logs: list[dict[str, Any]] | None = None,
    ai_citations: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Resolve page citations from AI comparison/extraction logs without regex or text copy-paste."""
    fb = sorted({int(p) for p in (fallback_pages or []) if isinstance(p, int) and p > 0})
    total_pages = count_pdf_pages(pdf_bytes) if pdf_bytes else 0
    log_by_page = {
        int(row["page_number"]): str(row.get("detected_summary") or row.get("page_role") or "AI audited page")
        for row in (page_logs or [])
        if isinstance(row, dict) and isinstance(row.get("page_number"), int)
    }

    matches: dict[str, list[dict[str, Any]]] = {}
    for q in dict.fromkeys(str(x).strip() for x in queries if str(x or "").strip()):
        cited = (ai_citations or {}).get(q)
        if cited:
            matches[q] = cited
            continue
        q_low = q.lower()
        log_hits = [
            {"page": pno, "snippet": desc, "exact": False}
            for pno, desc in sorted(log_by_page.items())
            if q_low in desc.lower()
        ]
        matches[q] = log_hits or [{"page": p, "snippet": log_by_page.get(p) or "AI source page", "exact": False} for p in fb]

    return {
        "scanned": bool(total_pages > 0 or log_by_page or ai_citations),
        "total_pages": total_pages,
        "matches": matches,
    }
