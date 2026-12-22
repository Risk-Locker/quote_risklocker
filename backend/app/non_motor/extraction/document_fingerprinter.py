"""Zero-token Stage 0 universal geometry & layout fingerprinter (zero regex, zero keyword lists)."""

from __future__ import annotations

from typing import Any

import fitz

from app.non_motor.extraction.page_telemetry import _extract_fitz_page_text


def _normalize_font_name(raw: str) -> str:
    name = str(raw or "").strip()
    if "+" in name and len(name.split("+", 1)[0]) == 6:
        name = name.split("+", 1)[1]
    return name.strip()


def _normalize_producer_token(producer: str, creator: str) -> str:
    blob = f"{producer} {creator}".strip().lower()
    if not blob:
        return "unknown"
    cleaned = "".join(ch if ch.isalnum() or ch in (" ", "_", "-") else " " for ch in blob)
    parts = [p for p in cleaned.split() if len(p) >= 2]
    return "_".join(parts[:3])[:48] or "unknown"


def _page_band(total_pages: int) -> str:
    if total_pages <= 2:
        return "tiny_1_2p"
    if total_pages <= 5:
        return "short_3_5p"
    if total_pages <= 20:
        return "medium_6_20p"
    if total_pages <= 50:
        return "long_21_50p"
    return "packet_50plus"


def _count_numeric_and_table_lines(text: str) -> tuple[int, int, int]:
    numeric_lines = 0
    table_lines = 0
    nonempty_lines = 0
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        nonempty_lines += 1
        digits = sum(1 for ch in line if ch.isdigit())
        if digits >= 2:
            numeric_lines += 1
        if "  " in raw_line.strip() and len([seg for seg in raw_line.split("  ") if seg.strip()]) >= 3:
            table_lines += 1
    return nonempty_lines, numeric_lines, table_lines


def _collect_geometry_signals(
    doc: fitz.Document,
) -> tuple[list[dict[str, Any]], list[int], list[str], dict[str, int]]:
    page_metrics: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    font_counts: dict[str, int] = {}
    sample_indices = set(
        list(range(min(doc.page_count, 8)))
        + list(range(max(0, doc.page_count - 2), doc.page_count))
    )

    for idx in range(doc.page_count):
        page = doc[idx]
        txt = _extract_fitz_page_text(page)
        compact = "".join(txt.split())
        char_count = len(compact)
        digit_count = sum(1 for ch in compact if ch.isdigit())
        digit_ratio = round(digit_count / max(1, char_count), 4)
        line_count, numeric_lines, table_lines = _count_numeric_and_table_lines(txt)
        is_scanned = char_count < 40
        if is_scanned:
            scanned_pages.append(idx + 1)
        density_score = round((numeric_lines * 1.5) + (table_lines * 2.0) + (digit_ratio * 30.0), 2)
        page_metrics.append({
            "page_number": idx + 1,
            "char_count": char_count,
            "digit_count": digit_count,
            "digit_ratio": digit_ratio,
            "line_count": line_count,
            "numeric_lines": numeric_lines,
            "table_lines": table_lines,
            "is_scanned": is_scanned,
            "density_score": density_score,
        })
        if idx in sample_indices:
            try:
                for font in page.get_fonts(full=False) or []:
                    if len(font) >= 4 and font[3]:
                        norm_f = _normalize_font_name(str(font[3]))
                        if norm_f:
                            font_counts[norm_f] = font_counts.get(norm_f, 0) + 1
            except Exception:
                pass

    sorted_fonts = sorted(font_counts.items(), key=lambda item: (-item[1], item[0]))
    return page_metrics, scanned_pages, [f for f, _ in sorted_fonts], font_counts


def _classify_editability(
    producer: str,
    creator: str,
    fonts: list[str],
    scanned_count: int,
    total_pages: int,
) -> str:
    if total_pages > 0 and (scanned_count / total_pages) > 0.5:
        return "readonly_scanned"
    font_blob = " ".join(fonts).lower()
    meta_blob = f"{producer} {creator}".lower()
    if any(f.upper().startswith("EX_CFF_") for f in fonts) or "stagsans" in font_blob or "stag_sans" in font_blob:
        return "readonly_proprietary_font"
    if "cidfont" in font_blob or "print to pdf" in meta_blob:
        return "medium_typed_cid"
    return "high_typed_digital"


def _match_db_producer_profile(
    producer: str,
    creator: str,
    insurer_profiles: list[dict[str, Any]] | None,
) -> str | None:
    if not insurer_profiles:
        return None
    meta_blob = f"{producer} {creator}".lower()
    if not meta_blob.strip():
        return None
    for prof in insurer_profiles:
        slug = str(prof.get("slug") or "").strip().lower()
        if not slug:
            continue
        hints = [str(h).strip().lower() for h in (prof.get("producer_hints") or []) if len(str(h).strip()) >= 3]
        if any(h in meta_blob for h in hints):
            return slug
    return None


def _build_layout_signature(producer: str, creator: str, fonts: list[str], total_pages: int) -> str:
    prod_tok = _normalize_producer_token(producer, creator)
    top_fonts = [
        "".join(ch for ch in f.lower() if ch.isalnum() or ch == "-")[:20]
        for f in fonts[:3]
    ]
    fonts_tok = ",".join(f for f in top_fonts if f) or "nofont"
    return f"{prod_tok}|{fonts_tok}|{_page_band(total_pages)}"[:160]


def fingerprint_non_motor_pdf(
    pdf_bytes: bytes,
    *,
    filename: str = "",
    studio_classes: list[dict[str, Any]] | None = None,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute language-agnostic PDF geometry, layout_signature, density pins & editability tier."""
    _ = filename, studio_classes
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = int(doc.page_count)
        meta = doc.metadata or {}
        producer = str(meta.get("producer") or "")
        creator = str(meta.get("creator") or "")
        page_metrics, scanned_pages, fonts, _font_counts = _collect_geometry_signals(doc)
    finally:
        doc.close()

    editability_tier = _classify_editability(producer, creator, fonts, len(scanned_pages), total_pages)
    is_scanned_majority = editability_tier == "readonly_scanned"
    layout_signature = _build_layout_signature(producer, creator, fonts, total_pages)
    db_producer_slug = _match_db_producer_profile(producer, creator, insurer_profiles)

    tail_set = {total_pages - 1, total_pages} if total_pages >= 3 else set()
    middle_candidates = [
        m for m in page_metrics
        if m["page_number"] > 1
        and m["page_number"] not in tail_set
        and not m["is_scanned"]
        and (m["numeric_lines"] >= 4 or m["digit_ratio"] >= 0.08)
    ]
    middle_candidates.sort(key=lambda m: (-m["density_score"], m["page_number"]))
    pin_budget = 4 if total_pages <= 10 else (6 if total_pages <= 25 else 8)
    scores_sorted = sorted(float(m["density_score"]) for m in page_metrics if not m["is_scanned"])
    median_density = scores_sorted[len(scores_sorted) // 2] if scores_sorted else 0.0
    spike_pages = [
        m["page_number"] for m in middle_candidates
        if median_density > 0 and m["density_score"] >= (1.5 * median_density) and m["numeric_lines"] >= 4
    ]
    high_density_pages = [m["page_number"] for m in middle_candidates[: max(6, pin_budget)]]

    pinned: set[int] = {1} if total_pages >= 1 else set()
    if total_pages >= 2 and page_metrics[1]["char_count"] >= 40:
        pinned.add(2)
    pinned.update(tail_set)
    pinned.update(high_density_pages[:pin_budget])
    pinned.update(spike_pages[:4])

    return {
        "total_pages": total_pages,
        "producer": producer,
        "creator": creator,
        "fonts_sample": fonts[:25],
        "layout_signature": layout_signature,
        "scanned_pages": scanned_pages,
        "is_scanned_majority": is_scanned_majority,
        "page_metrics": page_metrics,
        "high_density_pages": high_density_pages,
        "pinned_pages": sorted(pinned),
        "editability_tier": editability_tier,
        "archetype": "readonly_scanned" if is_scanned_majority else "universal_digital",
        "gatekeeper_flag": "ok",
        "gatekeeper_reason": None,
        "insurer_slug": db_producer_slug,
        "detected_insurer_name": None,
        "detected_class_slugs": [],
        "selected_sections": [],
        "excluded_sections": [],
        "unregistered_class_name": None,
    }
