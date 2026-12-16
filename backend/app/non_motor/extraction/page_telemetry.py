"""Advisory PyMuPDF text, column-alignment, and image-coverage telemetry for Non-Motor PDFs."""

from __future__ import annotations

import re
from typing import Any

import fitz

_DEAL_TOKEN_RE = re.compile(
    r"(?:RM|MYR|\b\d{1,3}(?:,\d{3})+\.\d{2}\b|policy\s*no|cover\s*note|"
    r"sum\s*insured|debit\s*note|e-?invoice|endorsement|schedule|"
    r"period\s+of\s+insurance|piam)",
    re.IGNORECASE,
)


def _group_words_into_lines(words: list[tuple[Any, ...]]) -> list[list[tuple[float, float, str]]]:
    sorted_w = sorted(words, key=lambda w: (round(float(w[1]) / 3.5), float(w[0])))
    lines: list[list[tuple[float, float, str]]] = []
    cur_y: float | None = None
    for w in sorted_w:
        x0, y0, x1, txt = float(w[0]), float(w[1]), float(w[2]), str(w[4]).strip()
        if not txt:
            continue
        if cur_y is None or abs(y0 - cur_y) > 3.5:
            lines.append([])
            cur_y = y0
        lines[-1].append((x0, x1, txt))
    for ln in lines:
        ln.sort(key=lambda item: item[0])
    return lines


def _count_multi_col_lines(lines: list[list[tuple[float, float, str]]]) -> int:
    multi = 0
    for ln in lines:
        if len(ln) < 2:
            continue
        gaps = sum(1 for idx in range(1, len(ln)) if (ln[idx][0] - ln[idx - 1][1]) >= 36.0)
        if gaps >= 1:
            multi += 1
    return multi


def _compute_image_coverage(page: fitz.Page) -> tuple[int, float]:
    rect = page.rect
    page_area = max(1.0, float(rect.width * rect.height))
    covered = 0.0
    imgs = page.get_images(full=True)
    for info in page.get_image_info(xrefs=False):
        bbox = info.get("bbox")
        if bbox and len(bbox) == 4:
            covered += max(0.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
    return len(imgs), min(1.0, round(covered / page_area, 3))


def analyze_pdf_page_telemetry(page: fitz.Page) -> dict[str, Any]:
    """Compute advisory layout, tabular alignment, and image-density metrics for one PDF page."""
    raw_text = page.get_text("text") or ""
    char_count = len(raw_text.strip())
    words = page.get_text("words") or []
    lines = _group_words_into_lines(words)
    multi_col_lines = _count_multi_col_lines(lines)
    image_count, img_ratio = _compute_image_coverage(page)
    is_tabular = multi_col_lines >= 4
    has_tokens = bool(_DEAL_TOKEN_RE.search(raw_text))

    if char_count < 80 and image_count == 0:
        hint = "sparse_or_blank"
    elif (img_ratio >= 0.45 or (image_count >= 2 and char_count < 700)) and not has_tokens:
        hint = "image_heavy_brochure"
    elif is_tabular:
        hint = "tabular_schedule"
    elif char_count >= 900:
        hint = "dense_text"
    else:
        hint = "mixed_document"

    tok_note = "RM/policy tokens present" if has_tokens else "no RM/policy tokens"
    tag = f"{hint} | {char_count} chars | img {int(img_ratio * 100)}% | {tok_note}"
    return {
        "char_count": char_count,
        "word_count": len(words),
        "line_count": len(lines),
        "image_count": image_count,
        "image_coverage_ratio": img_ratio,
        "is_tabular_or_multi_col": is_tabular,
        "has_currency_or_policy_tokens": has_tokens,
        "layout_hint": hint,
        "telemetry_tag": tag,
    }


def extract_aligned_page_text(page: fitz.Page, *, max_chars: int = 3200) -> str:
    """Render column-aligned digital text (separating gaps >= 22pt with ' | ') or '' for image-only pages."""
    raw_text = page.get_text("text") or ""
    if len(raw_text.strip()) < 80:
        return ""
    lines = _group_words_into_lines(page.get_text("words") or [])
    rendered: list[str] = []
    for ln in lines:
        if not ln:
            continue
        parts = [ln[0][2]]
        for idx in range(1, len(ln)):
            gap = ln[idx][0] - ln[idx - 1][1]
            parts.append(" | " if gap >= 22.0 else " ")
            parts.append(ln[idx][2])
        rendered.append("".join(parts))
    joined = "\n".join(rendered).strip()
    return joined[:max_chars] if len(joined) > max_chars else joined


def build_pdf_telemetry_map(pdf_bytes: bytes, page_limit: int) -> dict[int, dict[str, Any]]:
    """Analyze advisory layout telemetry for pages 1..page_limit."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        limit = min(doc.page_count, max(0, page_limit))
        return {idx + 1: analyze_pdf_page_telemetry(doc[idx]) for idx in range(limit)}
    finally:
        doc.close()


def extract_structured_text_for_pages(pdf_bytes: bytes, page_numbers: list[int]) -> dict[int, str]:
    """Extract column-aligned digital text for selected operative 1-based page numbers."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        out: dict[int, str] = {}
        for p_num in page_numbers:
            if 1 <= p_num <= doc.page_count:
                aligned = extract_aligned_page_text(doc[p_num - 1])
                if aligned:
                    out[p_num] = aligned
        return out
    finally:
        doc.close()
