"""PyMuPDF + pdfplumber lossless page text, table, thumbnail, and image extraction."""

from __future__ import annotations

import base64
import io
from typing import Any

import fitz
import pdfplumber


def count_pdf_pages(pdf_bytes: bytes) -> int:
    """Return total readable page count for `pdf_bytes`."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        return int(doc.page_count)
    finally:
        doc.close()


def build_sub_pdf(pdf_bytes: bytes, page_numbers: list[int]) -> bytes:
    """Slice selected 1-based pages into one lossless native PDF preserving vectors and columns."""
    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    dst = fitz.open()
    try:
        seen: set[int] = set()
        for p_num in page_numbers:
            if 1 <= int(p_num) <= src.page_count and int(p_num) not in seen:
                seen.add(int(p_num))
                dst.insert_pdf(src, from_page=int(p_num) - 1, to_page=int(p_num) - 1)
        if dst.page_count == 0 and src.page_count > 0:
            dst.insert_pdf(src, from_page=0, to_page=min(src.page_count - 1, 9))
        return dst.tobytes(deflate=True)
    finally:
        dst.close()
        src.close()


def render_page_thumbnails(
    pdf_bytes: bytes,
    page_limit: int,
    *,
    scale: float = 1.15,
    jpg_quality: int = 70,
) -> list[tuple[int, str]]:
    """Render 1-based `(page_number, base64_jpeg)` thumbnails for visual AI page mapping."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        limit = min(doc.page_count, max(0, int(page_limit)))
        matrix = fitz.Matrix(scale, scale)
        return [
            (
                i + 1,
                base64.b64encode(
                    doc[i].get_pixmap(matrix=matrix, alpha=False).tobytes("jpeg", jpg_quality=jpg_quality)
                ).decode("ascii"),
            )
            for i in range(limit)
        ]
    finally:
        doc.close()


def _format_tables_markdown(tables: list[list[list[Any]]]) -> str:
    blocks: list[str] = []
    for table in tables or []:
        rows_md: list[str] = []
        for row in table:
            cells = [" ".join(str(c or "").split()) for c in (row or [])]
            if any(cells):
                rows_md.append("| " + " | ".join(cells) + " |")
        if rows_md:
            blocks.append("\n".join(rows_md))
    return "\n\n".join(blocks)


def _extract_fitz_page_text(page: fitz.Page) -> str:
    try:
        return page.get_text("text", sort=True) or ""
    except TypeError:
        return page.get_text("text") or ""


def extract_page_texts_and_tables(
    pdf_bytes: bytes,
    page_numbers: list[int] | None = None,
    *,
    include_tables: bool = True,
    max_chars_per_page: int = 12_000,
) -> dict[int, dict[str, Any]]:
    """Extract 1-based physical page text, table markdown, and scanned-page detection."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    plumber_doc = None
    try:
        target_pages = (
            list(range(1, doc.page_count + 1))
            if page_numbers is None
            else sorted({int(p) for p in page_numbers if 1 <= int(p) <= doc.page_count})
        )
        if include_tables and target_pages:
            try:
                plumber_doc = pdfplumber.open(io.BytesIO(pdf_bytes))
            except Exception:
                plumber_doc = None
        results: dict[int, dict[str, Any]] = {}
        for pno in target_pages:
            raw_text = _extract_fitz_page_text(doc[pno - 1])
            char_count = len("".join(raw_text.split()))
            is_scanned = char_count < 40
            table_md = ""
            if plumber_doc is not None and not is_scanned and char_count >= 120 and pno - 1 < len(plumber_doc.pages):
                try:
                    table_md = _format_tables_markdown(plumber_doc.pages[pno - 1].extract_tables() or [])
                except Exception:
                    table_md = ""
            combined = raw_text.strip()
            if table_md:
                combined = f"{combined}\n\n[EXTRACTED TABLES]\n{table_md}".strip()
            if len(combined) > max_chars_per_page:
                combined = combined[:max_chars_per_page]
            results[pno] = {
                "page_number": pno,
                "text": combined,
                "table_markdown": table_md,
                "char_count": char_count,
                "is_scanned": is_scanned,
            }
        return results
    finally:
        if plumber_doc is not None:
            try:
                plumber_doc.close()
            except Exception:
                pass
        doc.close()


def render_page_images_for_extraction(
    pdf_bytes: bytes,
    page_numbers: list[int],
    *,
    scanned_pages: set[int] | None = None,
    max_bytes_per_page: int = 420_000,
) -> dict[int, str]:
    """Render base64 JPEG images tuned for fast upload (crisp 1.65x digital, 2.5x scanned)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    scanned = scanned_pages or set()
    try:
        images: dict[int, str] = {}
        for pno in sorted({int(p) for p in page_numbers if 1 <= int(p) <= doc.page_count}):
            is_sc = pno in scanned
            scale = 2.5 if is_sc else 1.65
            quality = 85 if is_sc else 80
            cap = 750_000 if is_sc else max_bytes_per_page
            page = doc[pno - 1]
            jpeg_bytes = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes("jpeg", jpg_quality=quality)
            for _ in range(2):
                if len(jpeg_bytes) <= cap:
                    break
                scale *= 0.8
                jpeg_bytes = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes("jpeg", jpg_quality=quality)
            images[pno] = base64.b64encode(jpeg_bytes).decode("ascii")
        return images
    finally:
        doc.close()


def render_pdf_page_jpeg(
    pdf_bytes: bytes,
    page_number: int,
    *,
    scale: float = 2.0,
    max_bytes: int = 1_400_000,
) -> tuple[bytes, int, float, float]:
    """Render one 1-based physical PDF page as JPEG bytes plus page count and point size."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = int(doc.page_count)
        if page_number < 1 or page_number > total_pages:
            raise ValueError(f"Page number {page_number} out of range (1..{total_pages}).")
        page = doc[page_number - 1]
        cur_scale = max(1.0, min(2.8, float(scale)))
        jpeg_bytes = page.get_pixmap(matrix=fitz.Matrix(cur_scale, cur_scale), alpha=False).tobytes("jpeg", jpg_quality=86)
        for _ in range(2):
            if len(jpeg_bytes) <= max_bytes:
                break
            cur_scale = max(1.0, cur_scale * 0.8)
            jpeg_bytes = page.get_pixmap(matrix=fitz.Matrix(cur_scale, cur_scale), alpha=False).tobytes("jpeg", jpg_quality=86)
        return jpeg_bytes, total_pages, float(page.rect.width), float(page.rect.height)
    finally:
        doc.close()


def render_cropped_region_jpeg(
    pdf_bytes: bytes,
    page_number: int,
    box: dict[str, float] | None = None,
    *,
    band: str | None = None,
    scale: float = 3.5,
    pad: float = 0.05,
    max_bytes: int = 700_000,
) -> str:
    """Render a high-DPI base64 JPEG crop around a normalized bbox, vertical band, or full page."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if page_number < 1 or page_number > doc.page_count:
            raise ValueError(f"Page number {page_number} out of range (1..{doc.page_count}).")
        page = doc[page_number - 1]
        w, h = float(page.rect.width or 1.0), float(page.rect.height or 1.0)
        clip: fitz.Rect | None = None
        if isinstance(box, dict) and all(k in box for k in ("x0", "y0", "x1", "y1")):
            x0 = max(0.0, float(box["x0"]) - pad)
            y0 = max(0.0, float(box["y0"]) - pad)
            x1 = min(1.0, float(box["x1"]) + pad)
            y1 = min(1.0, float(box["y1"]) + pad)
            if x1 > x0 and y1 > y0:
                clip = fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h)
        elif band in ("top", "middle", "bottom"):
            y_ranges = {"top": (0.0, 0.42), "middle": (0.28, 0.72), "bottom": (0.58, 1.0)}
            yb0, yb1 = y_ranges[band]
            clip = fitz.Rect(0.0, yb0 * h, w, yb1 * h)

        cur_scale = float(scale if clip is not None else min(scale, 3.0))
        pix = page.get_pixmap(matrix=fitz.Matrix(cur_scale, cur_scale), clip=clip, alpha=False)
        jpeg_bytes = pix.tobytes("jpeg", jpg_quality=88)
        for _ in range(2):
            if len(jpeg_bytes) <= max_bytes:
                break
            cur_scale = max(1.2, cur_scale * 0.75)
            pix = page.get_pixmap(matrix=fitz.Matrix(cur_scale, cur_scale), clip=clip, alpha=False)
            jpeg_bytes = pix.tobytes("jpeg", jpg_quality=85)
        return base64.b64encode(jpeg_bytes).decode("ascii")
    finally:
        doc.close()
