"""Deterministic PyMuPDF all-pages occurrence scanner for Non-Motor PDFs."""

from __future__ import annotations

import logging
import re
from typing import Any

import fitz

from app.shared.text_utils import normalize_whitespace

logger = logging.getLogger(__name__)


def _extract_page_texts(pdf_bytes: bytes) -> dict[int, str]:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        return {i + 1: normalize_whitespace(doc[i].get_text("text")) for i in range(doc.page_count)}
    finally:
        doc.close()


def _candidate_phrases(query: str) -> list[str]:
    clean = normalize_whitespace(query)
    if len(clean) < 3:
        return []
    phrases = [clean]
    if "," in clean:
        parts = [p.strip() for p in clean.split(",") if len(p.strip()) >= 4]
        if len(parts) >= 2:
            phrases.append(", ".join(parts[:2]))
        phrases.extend(p for p in parts[:3] if len(p) >= 6)
    tokens = [t for t in re.split(r"\s+", clean) if len(t) >= 5 and re.search(r"[A-Za-z0-9]", t)]
    if len(tokens) >= 3:
        phrases.append(" ".join(tokens[:3]))
    return list(dict.fromkeys(phrases))


def _excerpt_around(page_text: str, match_idx: int, needle_len: int) -> str:
    start = max(0, match_idx - 28)
    end = min(len(page_text), match_idx + needle_len + 44)
    snippet = page_text[start:end].strip()
    if start > 0:
        snippet = f"...{snippet}"
    if end < len(page_text):
        snippet = f"{snippet}..."
    return snippet


def _match_query_pages(page_texts: dict[int, str], query: str, fallback_pages: list[int]) -> list[dict[str, Any]]:
    candidates = _candidate_phrases(query)
    if not candidates:
        return [{"page": p, "snippet": "Visual match on page"} for p in fallback_pages]
    hits: list[dict[str, Any]] = []
    for p_num, txt in page_texts.items():
        low = txt.lower()
        for idx_c, cand in enumerate(candidates):
            pos = low.find(cand.lower())
            if pos >= 0:
                hits.append({"page": p_num, "snippet": _excerpt_around(txt, pos, len(cand)), "exact": idx_c == 0})
                break
    if not hits and fallback_pages:
        return [{"page": p, "snippet": "Scanned image page (visual match)", "exact": False} for p in sorted(set(fallback_pages)) if p > 0]
    return hits


def find_value_occurrences_in_pdf(
    pdf_bytes: bytes | None,
    queries: list[str],
    *,
    fallback_pages: list[int] | None = None,
) -> dict[str, Any]:
    """Scan every page of `pdf_bytes` for each query string and return page numbers + snippets."""
    fb = [int(p) for p in (fallback_pages or []) if isinstance(p, int) and p > 0]
    if not pdf_bytes:
        return {
            "scanned": False,
            "total_pages": 0,
            "matches": {q: [{"page": p, "snippet": "Extracted source page", "exact": False} for p in fb] for q in queries if q},
        }
    try:
        page_texts = _extract_page_texts(pdf_bytes)
    except Exception:
        logger.debug("Non-Motor PyMuPDF occurrence scan skipped on invalid PDF bytes", exc_info=True)
        return {"scanned": False, "total_pages": 0, "matches": {}}
    total_chars = sum(len(t) for t in page_texts.values())
    scanned = total_chars > 20
    matches = {q: _match_query_pages(page_texts, q, fb) for q in dict.fromkeys(queries) if normalize_whitespace(q)}
    return {"scanned": scanned, "total_pages": len(page_texts), "matches": matches}
