"""High-DPI PyMuPDF Visual Crop Renderer for Multimodal Gemini Vision.

Renders targeted 300-400 DPI PNG image crops of quotation headers, footers,
schedule pages, and pricing/endorsement tables without injecting noisy OCR
text into Gemini Vision prompts.
"""

from __future__ import annotations

import logging
from typing import Any, Sequence

from app.extraction.page_filter import score_operative_page

logger = logging.getLogger(__name__)

_VEHICLE_SPEC_ANCHOR_TOKENS = (
    "registration",
    "vehicle no",
    "make",
    "model",
    "capacity",
    "cubic capacity",
    "keupayaan",
    "tonnage",
    "bdm",
    "btm",
    "chassis",
    "engine",
    "year of",
    "buatan",
    "watt",
    "kw",
)

_PRICING_ANCHOR_TOKENS = (
    "basic",
    "ncd",
    "ncb",
    "gross",
    "service tax",
    "sst",
    "stamp",
    "total",
    "payable",
    "contribution",
    "optional",
    "extra",
    "endorsement",
    "windscreen",
    "special peril",
    "peril",
    "towing",
    "betterment",
    "loading",
)


def _open_pdf_doc(pdf_bytes: bytes | None) -> Any | None:
    if not pdf_bytes or len(pdf_bytes) < 500 or not pdf_bytes.lstrip().startswith(b"%PDF"):
        return None
    try:
        import fitz

        return fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        logger.debug("Visual cropper could not open PDF bytes: %s", exc)
        return None


def _render_clip_png(
    page: Any,
    clip: Any | None,
    dpi: int,
    *,
    image_format: str = "jpeg",
    jpeg_quality: int = 88,
) -> bytes | None:
    try:
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
        fmt = (image_format or "jpeg").lower()
        data: bytes | None = None
        if fmt in ("jpeg", "jpg"):
            try:
                data = pix.tobytes("jpeg", jpg_quality=jpeg_quality)
            except Exception:
                data = pix.tobytes("png")
        else:
            data = pix.tobytes("png")
        return data if data and len(data) > 100 else None
    except Exception as exc:
        logger.debug("Could not render PDF clip at %ddpi: %s", dpi, exc)
        return None


def render_header_footer_crops(
    pdf_bytes: bytes,
    dpi: int = 200,
) -> list[tuple[bytes, str]]:
    """Render Page 1 header logo strip and bottom footer brand strip at high DPI."""
    doc = _open_pdf_doc(pdf_bytes)
    if doc is None:
        return []
    crops: list[tuple[bytes, str]] = []
    try:
        if len(doc) < 1:
            return []
        import fitz

        page = doc[0]
        rect = page.rect
        w, h = float(rect.width), float(rect.height)
        if w <= 10 or h <= 10:
            return []

        header_rect = fitz.Rect(0, 0, w, h * 0.24)
        header_png = _render_clip_png(page, header_rect, dpi=dpi)
        if header_png:
            crops.append(
                (
                    header_png,
                    "Zoomed Page 1 Header Banner & Logo Crop (300 DPI): verify insurer emblem, brand name, and product tier.",
                )
            )

        footer_rect = fitz.Rect(0, h * 0.82, w, h)
        footer_png = _render_clip_png(page, footer_rect, dpi=dpi)
        if footer_png:
            crops.append(
                (
                    footer_png,
                    "Zoomed Page 1 Footer Strip Crop (300 DPI): verify official underwriter website domain and company registration.",
                )
            )
    finally:
        doc.close()
    return crops


def render_schedule_and_pricing_crops(
    pdf_bytes: bytes,
    *,
    dpi: int = 220,
    zoom_pricing_dpi: int = 300,
    include_pricing_zoom: bool = False,
    max_pages: int = 3,
    page_number_map: Sequence[int] | None = None,
) -> list[tuple[bytes, str]]:
    """Render high-DPI operative schedule images and optional 400-DPI pricing table zooms."""
    doc = _open_pdf_doc(pdf_bytes)
    if doc is None:
        return []
    crops: list[tuple[bytes, str]] = []
    try:
        import fitz

        page_count = len(doc)
        if page_count < 1:
            return []

        def _orig_page_no(p_idx: int) -> int:
            if page_number_map is not None and 0 <= p_idx < len(page_number_map):
                try:
                    return int(page_number_map[p_idx])
                except (TypeError, ValueError):
                    pass
            return p_idx + 1

        page_texts = [doc[i].get_text("text") or "" for i in range(page_count)]
        scores = [score_operative_page(txt) for txt in page_texts]
        limit = max(1, min(page_count, max_pages))

        if page_count <= 2:
            selected = list(range(page_count))
        elif all(len(txt.strip()) < 40 for txt in page_texts):
            selected = list(range(limit))
        else:
            selected_set: set[int] = set()
            best_pricing = max(range(page_count), key=lambda i: (scores[i]["pricing"], scores[i]["total"], -i))
            selected_set.add(best_pricing)
            if len(selected_set) < limit:
                best_vehicle = max(range(page_count), key=lambda i: (scores[i]["vehicle"], scores[i]["total"], -i))
                selected_set.add(best_vehicle)
            for idx in sorted(range(page_count), key=lambda i: (-scores[i]["total"], -scores[i]["pricing"], i)):
                if len(selected_set) >= limit:
                    break
                selected_set.add(idx)
            selected = sorted(selected_set)

        if any(scores[i]["vehicle"] > 0 for i in selected):
            vehicle_crop_idx = max(selected, key=lambda i: (scores[i]["vehicle"], scores[i]["total"], -i))
        else:
            vehicle_crop_idx = selected[0]

        if len(selected) <= 2:
            pricing_zoom_indices = set(selected)
        else:
            top_pricing = sorted(selected, key=lambda i: (-scores[i]["pricing"], -scores[i]["total"], i))[:2]
            pricing_zoom_indices = set(top_pricing)

        for p_idx in selected:
            page = doc[p_idx]
            orig_pno = _orig_page_no(p_idx)
            rect = page.rect
            w, h = float(rect.width), float(rect.height)
            if w <= 10 or h <= 10:
                continue

            full_png = _render_clip_png(page, None, dpi=dpi)
            if full_png:
                crops.append(
                    (
                        full_png,
                        f"Operative Page {orig_pno} High-Resolution Scan ({dpi} DPI): inspect printed and handwritten values carefully.",
                    )
                )

            if p_idx == vehicle_crop_idx:
                try:
                    p_blocks = page.get_text("blocks") or []
                except Exception:
                    p_blocks = []
                v_ymins: list[float] = []
                v_ymaxs: list[float] = []
                for blk in p_blocks:
                    if len(blk) < 5:
                        continue
                    by0, by1, btext = blk[1], blk[3], str(blk[4] or "")
                    low = btext.lower()
                    if any(tok in low for tok in _VEHICLE_SPEC_ANCHOR_TOKENS):
                        v_ymins.append(float(by0))
                        v_ymaxs.append(float(by1))
                if v_ymins and v_ymaxs:
                    v_top = max(0.0, min(v_ymins) - 24.0)
                    v_bot = min(h, max(v_ymaxs) + 32.0)
                    if v_bot - v_top < h * 0.22:
                        v_top = max(0.0, v_top - h * 0.06)
                        v_bot = min(h, v_bot + h * 0.08)
                else:
                    v_top = h * 0.14
                    v_bot = h * 0.56
                spec_png = _render_clip_png(page, fitz.Rect(0, v_top, w, v_bot), dpi=dpi)
                if spec_png:
                    crops.append(
                        (
                            spec_png,
                            f"Page {orig_pno} Vehicle Specification & Capacity Crop ({dpi} DPI): read Registration No, Make/Model, Year, and exact Engine Capacity / BDM KG / Tonnage / EV kW or W verbatim — leave engine_cc empty if blank, never copy Seating Capacity / Tempat Duduk.",
                        )
                    )

            if include_pricing_zoom and p_idx in pricing_zoom_indices:
                y_mins: list[float] = []
                y_maxs: list[float] = []
                try:
                    blocks = page.get_text("blocks") or []
                except Exception:
                    blocks = []
                for blk in blocks:
                    if len(blk) < 5:
                        continue
                    bx0, by0, bx1, by1, btext = blk[0], blk[1], blk[2], blk[3], str(blk[4] or "")
                    low = btext.lower()
                    if any(tok in low for tok in _PRICING_ANCHOR_TOKENS):
                        y_mins.append(float(by0))
                        y_maxs.append(float(by1))
                if y_mins and y_maxs:
                    top_y = max(0.0, min(y_mins) - 28.0)
                    bot_y = min(h, max(y_maxs) + 32.0)
                    if bot_y - top_y < h * 0.25:
                        top_y = max(0.0, top_y - h * 0.10)
                        bot_y = min(h, bot_y + h * 0.10)
                else:
                    top_y = h * 0.32
                    bot_y = h

                pricing_rect = fitz.Rect(0, top_y, w, bot_y)
                zoom_png = _render_clip_png(page, pricing_rect, dpi=zoom_pricing_dpi)
                if zoom_png:
                    crops.append(
                        (
                            zoom_png,
                            f"Page {orig_pno} Ultra-Sharp Pricing & Optional Riders Zoom ({zoom_pricing_dpi} DPI): read exact sen digits, Basic Premium, NCD, Riders, Gross, SST, Stamp Duty, and Final Insurer Payable.",
                        )
                    )
    finally:
        doc.close()
    return crops
