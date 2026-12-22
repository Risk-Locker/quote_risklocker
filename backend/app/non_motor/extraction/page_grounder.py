"""Deterministic physical-page grounding & verbatim quote verification (zero regex)."""

from __future__ import annotations

from typing import Any

import fitz

from app.non_motor.domain.flexible_dates import parse_flexible_policy_date
from app.non_motor.extraction.batch_merger import parse_decimal_amount

_STOPWORDS = frozenset({"the", "of", "to", "for", "and", "in", "on", "or", "a", "an", "by", "with", "as", "at", "is", "be"})


def _expand_grounding_candidates(*candidates: Any) -> list[str]:
    """Expand raw candidates with normalized money/decimal & Malaysian date variants (zero regex)."""
    expanded: list[str] = []
    seen: set[str] = set()

    def _push(val: str) -> None:
        clean = " ".join(val.split())
        low = clean.lower()
        if len(clean) >= 2 and low not in seen:
            seen.add(low)
            expanded.append(clean)

    for raw in candidates:
        if raw is None:
            continue
        term = " ".join(str(raw).split())
        if len(term) < 2:
            continue
        _push(term)
        upper_t = term.upper()
        if upper_t.startswith(("RM ", "MYR ")):
            parts = term.split(" ", 1)
            if len(parts) == 2 and parts[1].strip():
                num_part = parts[1].strip()
                _push(f"{parts[0]}{num_part}")
                _push(num_part)
        elif upper_t.startswith(("RM", "MYR")) and len(term) > 3 and any(ch.isdigit() for ch in term[2:4]):
            prefix_len = 3 if upper_t.startswith("MYR") else 2
            num_part = term[prefix_len:].strip()
            if num_part:
                _push(f"{term[:prefix_len]} {num_part}")
                _push(num_part)

        # Pure-number / money candidate expansion (e.g. 690.4 -> "690.40", 1000000.0 -> "1,000,000.00")
        has_alpha_other = any(ch.isalpha() for ch in term.upper().replace("RM", "").replace("MYR", ""))
        if not has_alpha_other and any(ch.isdigit() for ch in term):
            dec = parse_decimal_amount(term)
            if dec is not None:
                _push(f"{dec:,.2f}")
                _push(f"{dec:.2f}")
                if dec == dec.to_integral_value():
                    _push(f"{int(dec):,}")
                    _push(str(int(dec)))

        # Flexible Malaysian date expansion (e.g. "23/12/2026" <-> "23 Dec 2026")
        dt = parse_flexible_policy_date(term)
        if dt is not None:
            for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%Y-%m-%d"):
                formatted = dt.strftime(fmt)
                _push(formatted)
                if formatted.startswith("0"):
                    _push(formatted[1:])
            day_no_zero = str(dt.day)
            _push(f"{day_no_zero} {dt.strftime('%b %Y')}")
            _push(f"{day_no_zero} {dt.strftime('%B %Y')}")
            _push(f"{day_no_zero}-{dt.strftime('%b-%Y')}")

        words = term.split()
        if len(words) >= 5:
            _push(" ".join(words[:4]))
    return expanded


def _compute_normalized_boxes(page: fitz.Page | None, *candidates: Any, max_boxes: int = 4) -> list[dict[str, float]]:
    """Return normalized [0..1] bounding boxes for the first matching candidate on a PyMuPDF page."""
    if page is None:
        return []
    w, h = float(page.rect.width or 1.0), float(page.rect.height or 1.0)
    flags = getattr(fitz, "TEXT_DEHYPHENATE", 0)
    expanded = _expand_grounding_candidates(*candidates)

    for term in expanded:
        rects = sorted(page.search_for(term, flags=flags), key=lambda r: (round(r.y0, 1), r.x0))
        if not rects:
            continue
        merged: list[list[float]] = []
        for r in rects:
            if merged and abs(merged[-1][1] - r.y0) <= 4.0 and r.x0 <= merged[-1][2] + 14.0:
                merged[-1][0] = min(merged[-1][0], float(r.x0))
                merged[-1][1] = min(merged[-1][1], float(r.y0))
                merged[-1][2] = max(merged[-1][2], float(r.x1))
                merged[-1][3] = max(merged[-1][3], float(r.y1))
            else:
                merged.append([float(r.x0), float(r.y0), float(r.x1), float(r.y1)])
        return [
            {
                "x0": round(max(0.0, (x0 - 3.0) / w), 5),
                "y0": round(max(0.0, (y0 - 2.0) / h), 5),
                "x1": round(min(1.0, (x1 + 3.0) / w), 5),
                "y1": round(min(1.0, (y1 + 2.0) / h), 5),
            }
            for x0, y0, x1, y1 in merged[:max_boxes]
        ]
    return []


def normalize_tokens_str(text: str | None) -> str:
    """Lowercase alphanumeric token normalization without regex."""
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in str(text or "")).split())


def build_page_token_index(page_texts: dict[int, dict[str, Any]]) -> tuple[dict[int, str], dict[int, str], set[int]]:
    """Build normalized and raw text maps plus scanned-page set keyed by 1-based physical page."""
    norm_by_page: dict[int, str] = {}
    raw_by_page: dict[int, str] = {}
    scanned_pages: set[int] = set()
    for pno, info in sorted((page_texts or {}).items()):
        if not isinstance(pno, int) or pno < 1 or not isinstance(info, dict):
            continue
        raw = str(info.get("text") or "").strip()
        tbl = str(info.get("table_markdown") or "").strip()
        combined = f"{raw}\n{tbl}".strip() if (tbl and tbl not in raw) else raw
        raw_by_page[pno] = combined
        norm_by_page[pno] = normalize_tokens_str(combined)
        if bool(info.get("is_scanned")):
            scanned_pages.add(pno)
    return norm_by_page, raw_by_page, scanned_pages


def _find_window_hits(norm_by_page: dict[int, str], words: list[str]) -> list[int]:
    if len(words) < 5:
        return []
    distinctive: list[str] = []
    for i in range(0, len(words) - 3):
        win_words = words[i : i + 4]
        if any(w not in _STOPWORDS and len(w) >= 3 for w in win_words):
            distinctive.append(" ".join(win_words))
        if len(distinctive) >= 3:
            break
    hits: set[int] = set()
    for win in distinctive:
        for pno, nt in norm_by_page.items():
            if win in nt:
                hits.add(pno)
    return sorted(hits)


def find_quote_pages(norm_by_page: dict[int, str], *candidates: Any) -> list[int]:
    """Return sorted 1-based physical page numbers matching any non-trivial candidate quote/value."""
    compact_pages: dict[str, str] | None = None
    for cand in _expand_grounding_candidates(*candidates):
        nq = normalize_tokens_str(cand)
        if len(nq) < 2:
            continue
        tokens = nq.split()
        if len(tokens) == 1 and len(nq) < 3 and not any(ch.isdigit() for ch in nq):
            continue
        hits = [p for p, nt in sorted(norm_by_page.items()) if nq in nt]
        if hits:
            return hits
        compact_q = "".join(ch for ch in nq if ch.isalnum())
        if len(compact_q) >= 5 and any(ch.isdigit() for ch in compact_q):
            if compact_pages is None:
                compact_pages = {p: "".join(ch for ch in nt if ch.isalnum()) for p, nt in norm_by_page.items()}
            c_hits = [p for p, ct in sorted(compact_pages.items()) if compact_q in ct]
            if c_hits:
                return c_hits
        w_hits = _find_window_hits(norm_by_page, tokens)
        if w_hits:
            return w_hits
    return []


def extract_snippet(raw_text: str, query: str, radius: int = 90) -> str:
    """Extract a clean single-line snippet centered around `query` without regex."""
    collapsed = " ".join(str(raw_text or "").split())
    if not collapsed:
        return ""
    q_clean = " ".join(str(query or "").split())
    if q_clean:
        idx = collapsed.lower().find(q_clean.lower())
        if idx >= 0:
            start = max(0, idx - radius)
            end = min(len(collapsed), idx + len(q_clean) + radius)
            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(collapsed) else ""
            return f"{prefix}{collapsed[start:end]}{suffix}"
    return collapsed[:160]


def _resolve_entry(
    ai_page: Any,
    quote: Any,
    value: Any,
    *,
    norm_by_page: dict[int, str],
    scanned_pages: set[int],
    op_set: set[int],
    total_pages: int,
    has_any_text: bool,
) -> tuple[int | None, list[int], str]:
    hits = find_quote_pages(norm_by_page, quote, value)
    if hits:
        chosen = ai_page if (isinstance(ai_page, int) and ai_page in hits) else hits[0]
        return chosen, hits, "text_verified"
    if isinstance(ai_page, int) and 1 <= ai_page <= total_pages and ai_page in op_set:
        if ai_page in scanned_pages or not has_any_text:
            return ai_page, [ai_page], "visual"
    return None, [], "unverified"


def _ground_section_provenance(
    section_dict: dict[str, Any],
    ev_map: dict[str, Any],
    *,
    pdf_doc: fitz.Document | None = None,
    **ctx: Any,
) -> dict[str, Any]:
    prov: dict[str, Any] = {}
    for key, val in section_dict.items():
        if key == "source_pages" or val in (None, "", "null"):
            continue
        ev = ev_map.get(key) if isinstance(ev_map.get(key), dict) else {}
        ai_p = ev.get("page_number") or (section_dict.get("page_number") if key in ("gross_premium", "total_payable") else None)
        quote = ev.get("evidence_quote")
        chosen, hits, mode = _resolve_entry(ai_p, quote, val, **ctx)
        entry: dict[str, Any] = {
            "page_number": chosen,
            "all_pages": hits,
            "evidence_quote": quote or (str(val)[:160] if chosen else None),
            "verification": mode,
        }
        if pdf_doc is not None and mode == "text_verified" and isinstance(chosen, int) and 1 <= chosen <= pdf_doc.page_count:
            boxes = _compute_normalized_boxes(pdf_doc[chosen - 1], quote, val)
            if boxes:
                entry["boxes"] = boxes
        prov[key] = entry
    return prov


def _attach_list_boxes(
    pdf_doc: fitz.Document | None,
    row: dict[str, Any],
    chosen: int | None,
    mode: str,
    val: Any,
) -> None:
    if pdf_doc is None or mode != "text_verified" or not isinstance(chosen, int):
        return
    if 1 <= chosen <= pdf_doc.page_count:
        boxes = _compute_normalized_boxes(pdf_doc[chosen - 1], row.get("evidence_quote"), val)
        if boxes:
            row["boxes"] = boxes


def ground_extracted_payload(
    payload: dict[str, Any],
    *,
    page_texts: dict[int, dict[str, Any]],
    operative_pages: list[int],
    total_pages: int,
    pdf_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Deterministically verify and correct all page numbers (and optional bboxes) against the real PDF."""
    norm_by_page, _raw_by_page, scanned_pages = build_page_token_index(page_texts)
    ctx = {
        "norm_by_page": norm_by_page,
        "scanned_pages": scanned_pages,
        "op_set": set(operative_pages),
        "total_pages": total_pages,
        "has_any_text": any(bool(v) for v in norm_by_page.values()),
    }
    pdf_doc: fitz.Document | None = None
    if pdf_bytes:
        try:
            pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        except Exception:
            pdf_doc = None
    try:
        ps = payload.get("policy_summary") if isinstance(payload.get("policy_summary"), dict) else {}
        pb = payload.get("premium_breakdown") if isinstance(payload.get("premium_breakdown"), dict) else {}
        cf = payload.get("custom_fields") if isinstance(payload.get("custom_fields"), dict) else {}
        sum_ev = payload.pop("_summary_field_evidence", {}) or {}
        prem_ev = payload.pop("_premium_field_evidence", {}) or {}
        cust_ev = payload.pop("_custom_field_evidence", {}) or {}

        ps_prov = _ground_section_provenance(ps, sum_ev, pdf_doc=pdf_doc, **ctx)
        pb_prov = _ground_section_provenance(pb, prem_ev, pdf_doc=pdf_doc, **ctx)
        cf_prov = _ground_section_provenance(cf, cust_ev, pdf_doc=pdf_doc, **ctx)
        payload["policy_summary_provenance"] = ps_prov
        payload["premium_breakdown_provenance"] = pb_prov
        if cf or cf_prov:
            payload["custom_fields_provenance"] = cf_prov

        if pb.get("page_number") is not None or pb.get("total_payable"):
            pb_chosen, _, _ = _resolve_entry(pb.get("page_number"), None, pb.get("total_payable") or pb.get("gross_premium"), **ctx)
            pb["page_number"] = pb_chosen or (pb_prov.get("total_payable") or {}).get("page_number") or (pb_prov.get("gross_premium") or {}).get("page_number")

        list_specs = (
            ("locations_and_risks", ("address_or_site", "location_no")),
            ("endorsements", ("endorsement_no", "summary")),
            ("coverage_items", ("title", "sum_insured")),
            ("perils_covered", ("code", "title")),
            ("clauses_and_warranties", ("code", "title")),
            ("excesses_and_deductibles", ("amount_or_formula", "title")),
        )
        for field_name, val_keys in list_specs:
            for row in payload.get(field_name) or []:
                if not isinstance(row, dict):
                    continue
                val = next((row.get(k) for k in val_keys if row.get(k)), None)
                chosen, hits, mode = _resolve_entry(row.get("page_number"), row.get("evidence_quote"), val, **ctx)
                row["page_number"] = chosen
                row["all_pages"] = hits
                row["verified"] = mode
                _attach_list_boxes(pdf_doc, row, chosen, mode, val)

        for sec in payload.get("dynamic_sections") or []:
            if not isinstance(sec, dict):
                continue
            for row in sec.get("rows") or []:
                if not isinstance(row, dict):
                    continue
                val = row.get("value") or row.get("label")
                chosen, hits, mode = _resolve_entry(row.get("page_number"), row.get("evidence_quote"), val, **ctx)
                row["page_number"] = chosen
                row["all_pages"] = hits
                row["verified"] = mode
                _attach_list_boxes(pdf_doc, row, chosen, mode, val)

        verified_pages = sorted({
            int(entry["page_number"])
            for entry in ps_prov.values()
            if isinstance(entry.get("page_number"), int) and entry["page_number"] > 0
        })
        if not verified_pages:
            verified_pages = [p for p in (ps.get("source_pages") or []) if isinstance(p, int) and p in ctx["op_set"]]
        ps["source_pages"] = verified_pages
        return payload
    finally:
        if pdf_doc is not None:
            pdf_doc.close()
