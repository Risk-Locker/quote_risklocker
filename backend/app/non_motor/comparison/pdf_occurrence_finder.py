"""Deterministic PDF occurrence & AI-citation page resolver (zero regex, real PDF search)."""

from __future__ import annotations

from typing import Any

import fitz

from app.non_motor.extraction.page_grounder import (
    build_page_token_index,
    extract_snippet,
    find_quote_pages,
)
from app.non_motor.extraction.page_telemetry import count_pdf_pages, extract_page_texts_and_tables

_LOCATE_STOPWORDS = frozenset({"the", "of", "to", "for", "and", "in", "on", "or", "a", "an", "by", "with", "as", "at", "is", "be"})


def _validate_ai_citations(raw_cits: list[dict[str, Any]] | None, total_pages: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in raw_cits or []:
        if not isinstance(item, dict):
            continue
        pno = item.get("page") or item.get("page_number")
        if isinstance(pno, bool) or not isinstance(pno, int) or pno < 1:
            continue
        if total_pages > 0 and pno > total_pages:
            continue
        out.append({
            "page": pno,
            "snippet": str(item.get("snippet") or item.get("label") or "AI citation"),
            "exact": False,
        })
    return out


def find_value_occurrences_in_pdf(
    pdf_bytes: bytes | None,
    queries: list[str],
    *,
    fallback_pages: list[int] | None = None,
    page_logs: list[dict[str, Any]] | None = None,
    ai_citations: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Resolve physical page occurrences from actual PDF text first, then scanned/AI fallback."""
    _ = fallback_pages  # Kept for API compatibility; never return fake unverified fallback pages.
    total_pages = count_pdf_pages(pdf_bytes) if pdf_bytes else 0
    norm_by_page: dict[int, str] = {}
    raw_by_page: dict[int, str] = {}
    scanned_pages: set[int] = set()
    if pdf_bytes:
        try:
            page_texts = extract_page_texts_and_tables(pdf_bytes, include_tables=False)
            norm_by_page, raw_by_page, scanned_pages = build_page_token_index(page_texts)
        except Exception:
            norm_by_page, raw_by_page, scanned_pages = {}, {}, set()

    log_by_page = {
        int(row["page_number"]): str(row.get("detected_summary") or row.get("page_role") or "AI audited page")
        for row in (page_logs or [])
        if isinstance(row, dict) and isinstance(row.get("page_number"), int)
    }

    matches: dict[str, list[dict[str, Any]]] = {}
    for q in dict.fromkeys(str(x).strip() for x in queries if str(x or "").strip()):
        if norm_by_page:
            hits = find_quote_pages(norm_by_page, q)
            if hits:
                matches[q] = [
                    {"page": p, "snippet": extract_snippet(raw_by_page.get(p, ""), q), "exact": True}
                    for p in hits
                ]
                continue
        cited = _validate_ai_citations((ai_citations or {}).get(q), total_pages)
        if cited:
            matches[q] = cited
            continue
        q_low = q.lower()
        can_use_logs = (pdf_bytes is None) or bool(scanned_pages)
        log_hits = [
            {"page": pno, "snippet": desc, "exact": False}
            for pno, desc in sorted(log_by_page.items())
            if can_use_logs and (pdf_bytes is None or pno in scanned_pages) and q_low in desc.lower()
        ]
        matches[q] = log_hits

    return {
        "scanned": bool(total_pages > 0 or log_by_page or ai_citations),
        "total_pages": total_pages,
        "matches": matches,
    }


def _strip_currency_prefix(text: str) -> str:
    low = text.lower()
    for pfx in ("rm ", "myr ", "rm", "myr"):
        if low.startswith(pfx):
            rest = text[len(pfx):].strip()
            if rest and rest[0].isdigit():
                return rest
    return ""


def _add_subphrase_candidates(src: str, base_kind: str, add_fn: Any) -> None:
    stripped = _strip_currency_prefix(src)
    if stripped:
        add_fn(stripped, base_kind)
    words = src.split()
    for win_len in (5, 3):
        added_win = 0
        if len(words) <= win_len:
            continue
        for idx in range(0, len(words) - win_len + 1):
            win = words[idx : idx + win_len]
            if any(w.strip(".,;:()[]{}").lower() not in _LOCATE_STOPWORDS and len(w) >= 3 for w in win):
                add_fn(" ".join(win), "partial")
                added_win += 1
                if added_win >= 4:
                    break
    for tok in words:
        cleaned_num = tok.strip(".,;:()[]{}")
        if sum(1 for ch in cleaned_num if ch.isdigit()) >= 4:
            add_fn(cleaned_num, "partial")


def _build_locate_candidates(query: str, fallback_query: str) -> list[tuple[str, str]]:
    cands: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(term: str, kind: str) -> None:
        clean = " ".join(str(term or "").split())
        low = clean.lower()
        if len(clean) >= 2 and low not in seen:
            seen.add(low)
            cands.append((clean, kind))

    q_clean = " ".join(str(query or "").split())
    fb_clean = " ".join(str(fallback_query or "").split())
    if q_clean:
        _add(q_clean, "exact")
    if fb_clean and fb_clean.lower() != q_clean.lower():
        _add(fb_clean, "fallback")
    for src, base_kind in ((q_clean, "partial"), (fb_clean, "fallback")):
        if src:
            _add_subphrase_candidates(src, base_kind, _add)
    return cands


def _search_page_boxes(page: fitz.Page, term: str) -> list[dict[str, float]]:
    w, h = float(page.rect.width or 1.0), float(page.rect.height or 1.0)
    flags = getattr(fitz, "TEXT_DEHYPHENATE", 0)
    rects = sorted(page.search_for(term, flags=flags), key=lambda r: (round(r.y0, 1), r.x0))
    if not rects:
        return []
    merged: list[list[float]] = []
    for r in rects:
        if merged and abs(merged[-1][1] - r.y0) <= 4.0 and r.x0 <= merged[-1][2] + 14.0:
            merged[-1][0] = min(merged[-1][0], float(r.x0))
            merged[-1][1] = min(merged[-1][1], float(r.y0))
            merged[-1][2] = max(merged[-1][2], float(r.x1))
            merged[-1][3] = max(merged[-1][3], float(r.y1))
        else:
            merged.append([float(r.x0), float(r.y0), float(r.x1), float(r.y1)])
    boxes: list[dict[str, float]] = []
    for x0, y0, x1, y1 in merged[:12]:
        nx0 = round(max(0.0, (x0 - 3.0) / w), 5)
        ny0 = round(max(0.0, (y0 - 2.0) / h), 5)
        nx1 = round(min(1.0, (x1 + 3.0) / w), 5)
        ny1 = round(min(1.0, (y1 + 2.0) / h), 5)
        boxes.append({"x0": nx0, "y0": ny0, "x1": nx1, "y1": ny1})
    return boxes


def locate_text_boxes_in_pdf(
    pdf_bytes: bytes,
    query: str = "",
    *,
    fallback_query: str = "",
    preferred_page: int | None = None,
    max_scan_pages: int = 50,
) -> dict[str, Any]:
    """Locate normalized [0..1] PyMuPDF text bounding boxes for exact line highlighting."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = int(doc.page_count)
        if total_pages == 0:
            return {"page": 1, "total_pages": 0, "match_kind": "page_only", "query_used": "", "boxes": [], "all_matches": []}
        cands = _build_locate_candidates(query, fallback_query)
        target_page = preferred_page if (preferred_page and 1 <= preferred_page <= total_pages) else None
        match_kind, query_used, boxes = "page_only", "", []
        if target_page and cands:
            for term, kind in cands:
                found = _search_page_boxes(doc[target_page - 1], term)
                if found:
                    match_kind, query_used, boxes = kind, term, found
                    break

        scan_limit = min(total_pages, max(1, int(max_scan_pages)))
        all_matches: list[dict[str, Any]] = []
        if boxes and target_page:
            all_matches.append({"page": target_page, "count": len(boxes), "first_y": boxes[0]["y0"]})
        scan_terms = [(query_used, match_kind)] if query_used else cands[:4]
        max_hits = 12 if boxes else 20
        for pno in range(1, scan_limit + 1):
            if boxes and pno == target_page:
                continue
            for term, kind in scan_terms:
                p_boxes = _search_page_boxes(doc[pno - 1], term)
                if p_boxes:
                    all_matches.append({"page": pno, "count": len(p_boxes), "first_y": p_boxes[0]["y0"]})
                    if not boxes:
                        target_page, match_kind, query_used, boxes = pno, kind, term, p_boxes
                    break
            if len(all_matches) >= max_hits:
                break
        all_matches.sort(key=lambda m: m["page"])

        return {
            "page": target_page or 1,
            "total_pages": total_pages,
            "match_kind": match_kind if boxes else "page_only",
            "query_used": query_used if boxes else "",
            "boxes": boxes,
            "all_matches": all_matches,
        }
    finally:
        doc.close()
