"""Deterministic physical-page grounding & verbatim quote verification (zero regex)."""

from __future__ import annotations

from typing import Any

_STOPWORDS = frozenset({"the", "of", "to", "for", "and", "in", "on", "or", "a", "an", "by", "with", "as", "at", "is", "be"})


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
    for cand in candidates:
        if cand is None:
            continue
        nq = normalize_tokens_str(str(cand))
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
        prov[key] = {
            "page_number": chosen,
            "all_pages": hits,
            "evidence_quote": quote or (str(val)[:160] if chosen else None),
            "verification": mode,
        }
    return prov


def ground_extracted_payload(
    payload: dict[str, Any],
    *,
    page_texts: dict[int, dict[str, Any]],
    operative_pages: list[int],
    total_pages: int,
) -> dict[str, Any]:
    """Deterministically verify and correct all page numbers in `payload` against the real PDF."""
    norm_by_page, _raw_by_page, scanned_pages = build_page_token_index(page_texts)
    ctx = {
        "norm_by_page": norm_by_page,
        "scanned_pages": scanned_pages,
        "op_set": set(operative_pages),
        "total_pages": total_pages,
        "has_any_text": any(bool(v) for v in norm_by_page.values()),
    }
    ps = payload.get("policy_summary") if isinstance(payload.get("policy_summary"), dict) else {}
    pb = payload.get("premium_breakdown") if isinstance(payload.get("premium_breakdown"), dict) else {}
    sum_ev = payload.pop("_summary_field_evidence", {}) or {}
    prem_ev = payload.pop("_premium_field_evidence", {}) or {}

    ps_prov = _ground_section_provenance(ps, sum_ev, **ctx)
    pb_prov = _ground_section_provenance(pb, prem_ev, **ctx)
    payload["policy_summary_provenance"] = ps_prov
    payload["premium_breakdown_provenance"] = pb_prov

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

    verified_pages = sorted({
        int(entry["page_number"])
        for entry in ps_prov.values()
        if isinstance(entry.get("page_number"), int) and entry["page_number"] > 0
    })
    if not verified_pages:
        verified_pages = [p for p in (ps.get("source_pages") or []) if isinstance(p, int) and p in ctx["op_set"]]
    ps["source_pages"] = verified_pages
    return payload
