"""Pure PyMuPDF lossless sub-PDF slicing and thumbnail rendering (zero regex, zero text dump)."""

from __future__ import annotations

import base64

import fitz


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
    scale: float = 0.85,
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
                    doc[i].get_pixmap(matrix=matrix, alpha=False).tobytes("jpeg", jpg_quality=72)
                ).decode("ascii"),
            )
            for i in range(limit)
        ]
    finally:
        doc.close()
