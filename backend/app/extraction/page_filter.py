"""Shared page-level Product Disclosure Sheet (PDS) classifier and PDF page slicer.

Single source of truth used across extraction, deep re-detection, token preflight,
and marketing comparison so multi-page PDS attachments never pollute quotation fields,
benefits, or AI prompt budgets while Cover Notes and endorsement schedules remain intact.
"""

from __future__ import annotations

import re
from typing import Any


ACTIVE_SCHEDULE_MARKERS: tuple[str, ...] = (
    "motor insurance quotation slip",
    "premium computation",
    "private car schedule",
    "jadual kereta persendirian",
    "schedule / jadual",
    "the schedule\njadual",
    "only the extensions, endorsement",
    "gross contribution",
    "total contribution payable",
    "sum insured / jumlah diinsuranskan",
    "quotation schedule",
    "e-cover note",
    "class of policy:",
    "endorsements attached:",
)

_STANDALONE_SCHEDULE_HEADING_RE = re.compile(r"(?m)^\s*(?:THE\s+SCHEDULE|JADUAL)\s*$")

_COVERNOTE_SCHEDULE_MARKERS: tuple[str, ...] = (
    "jadual polisi",
    "private car schedule",
    "jadual kereta persendirian",
    "gross premium / premium kasar",
    "total due / jumlah berbayar",
    "diskaun tanpa tuntutan",
    "cukai perkhidmatan",
    "certificate of insurance / sijil insurans",
    "sijil insurans",
)

def _has_active_schedule_marker(text: str, low: str) -> bool:
    return any(marker in low for marker in ACTIVE_SCHEDULE_MARKERS) or bool(
        _STANDALONE_SCHEDULE_HEADING_RE.search(text or "")
    )

PDS_FORM_CODE_RE = re.compile(r"\b(?:\d{2}/prn/pds/|pds/vc\b|pds/vp\d*\b)", re.IGNORECASE)

PDS_QA_MARKERS: tuple[str, ...] = (
    "know your coverage",
    "know your obligations",
    "as an illustration",
    "can i cancel my policy",
    "what is this product",
    "what is private car",
    "what is commercial vehicle",
    "what is e-assist",
    "apakah produk ini",
    "apakah perlindungan",
    "important information you should know",
)

_PDS_TITLE_MARKERS: tuple[str, ...] = (
    "product disclosure sheet",
    "lembaran maklumat produk",
    "lembaran pendedahan produk",
)

_STANDALONE_PDS_HEADING_RE = re.compile(
    r"(?m)^\s*(?:product\s+disclosure\s+sheet|lembaran\s+(?:maklumat|pendedahan)\s+produk)\s*$",
    re.IGNORECASE,
)


def is_pds_page_text(text: str, *, page_number: int | None = None) -> bool:
    """Return True when a page's text represents a non-operative PDS or brochure page."""
    low = (text or "").lower()
    if not low.strip():
        return False

    if _has_active_schedule_marker(text or "", low):
        return False

    qa_hits = sum(1 for marker in PDS_QA_MARKERS if marker in low)
    has_form_code = bool(PDS_FORM_CODE_RE.search(low))

    if (
        ("refer to the product disclosure sheet at http" in low or "rujuk lembaran pendedahan produk di http" in low)
        and qa_hits == 0
        and not has_form_code
    ):
        return False

    if has_form_code:
        return True

    has_pds_title = any(title in low for title in _PDS_TITLE_MARKERS)
    has_standalone_pds_heading = bool(_STANDALONE_PDS_HEADING_RE.search(low))

    if has_pds_title and (qa_hits >= 1 or has_standalone_pds_heading):
        return True

    if qa_hits >= 2 and (page_number is None or page_number > 1):
        return True

    return False


is_pds_text = is_pds_page_text


_POLICY_WORDING_SECTION_MARKERS: tuple[str, ...] = (
    "section a - loss or damage",
    "section a: loss or damage",
    "section b - liability to third parties",
    "section b: liability to third parties",
    "general exceptions",
    "general exclusions",
    "general conditions",
    "pengecualian am",
    "meaning of words",
    "ombudsman for financial services",
    "standard motor policy",
    "policy wording",
    "claims procedure",
    "how to make a claim",
    "how to claim from own",
    "quick guide to motor insurance claims",
    "privacy clause",
    "enhanced private car policy",
    "key benefits and features",
    "who we cover",
    "what we insure",
    "cover effective period",
    "your insurance contract",
    "consumer insurance contracts",
    "this table provides you with the summary of insurance we offer",
    "the following are a list of optional covers available",
    "to determine the rate of betterment to be applied",
    "we have given special meaning to the following words",
    "criminal breach of trust",
    "section 405 of the penal code",
    "changes you can make",
    "making a claim",
    "you may refer to the policy wording",
    "for an additional premium,",
    "this section spells out the reward system",
    "in cases where the valuation of the franchise-holder",
    "the conditions above also apply to anyone else",
    "if you misrepresented any fact to us",
    "under the road transport act 1987, this policy shall not be required",
    "the first payment will be paid to you after we have assessed",
    "dedicated ‘friend on the roadside’",
    "dedicated 'friend on the roadside'",
    "extension of cover for ferry transit",
    "legal liability for death or bodily injury to any passenger in the specified caravan",
    "a private car insurance which is based on individual risk price",
    "policy documents",
    "avoidance of certain terms and right of recovery",
    "particular of proposer",
    "where is the vehicle normally garaged",
    "have you or any named driver made a claim",
    "has any insurer declined, cancelled or refused",
)

_OPERATIVE_PRICING_KEEP_MARKERS: tuple[str, ...] = (
    "basic premium",
    "basic contribution",
    "premium asas",
    "gross premium",
    "gross contribution",
    "premium kasar",
    "total payable",
    "total amount due",
    "total due",
    "extra benefit",
    "endorsement clauses",
)

_ENDORSEMENT_HEADING_RE = re.compile(
    r"(?im)^\s*(?:endorsement|endorsmen)\s+[0-9a-zA-Z]+\s*[:\-–]"
)

_LEGAL_BOILERPLATE_MARKERS: tuple[str, ...] = (
    "in consideration of the payment",
    "it is hereby understood and agreed",
    "we will indemnify",
    "this policy does not cover",
    "subject otherwise to the terms",
)


def is_policy_wording_page_text(text: str, *, page_number: int | None = None) -> bool:
    """Return True when a page (2+) is standard Policy Wording / Endorsement definitions boilerplate."""
    if page_number == 1:
        return False
    low = (text or "").lower()
    if not low.strip():
        return False

    if _has_active_schedule_marker(text or "", low) or any(
        marker in low for marker in _COVERNOTE_SCHEDULE_MARKERS
    ) or any(marker in low for marker in _OPERATIVE_PRICING_KEEP_MARKERS):
        return False

    if any(marker in low for marker in _POLICY_WORDING_SECTION_MARKERS):
        return True

    if "important notice" in low and any(
        k in low for k in ("policy", "conditions", "memorandum", "terms", "complaint")
    ):
        return True

    endorsement_headings = _ENDORSEMENT_HEADING_RE.findall(low)
    if len(endorsement_headings) >= 2 and any(
        m in low for m in _LEGAL_BOILERPLATE_MARKERS
    ):
        return True

    return False


def split_operative_pages(page_text: list[dict[str, Any]] | None) -> tuple[list[dict[str, Any]], set[int]]:
    """Split page dicts into (operative_pages, excluded_pds_page_numbers).

    Excludes both Product Disclosure Sheet (PDS) pages and standard multi-page
    Policy Wording / Endorsement definition booklet pages.
    Safety invariant: if all pages would be excluded (e.g. a standalone PDS upload),
    returns the original pages so extraction never blanks out completely.
    """
    if not page_text:
        return [], set()

    operative_pages: list[dict[str, Any]] = []
    excluded_page_numbers: set[int] = set()

    for idx, page in enumerate(page_text, start=1):
        if not isinstance(page, dict):
            continue
        raw_pno = page.get("page")
        try:
            page_num = int(raw_pno) if raw_pno is not None else idx
        except (TypeError, ValueError):
            page_num = idx
        txt = str(page.get("text") or "")
        if is_pds_page_text(txt, page_number=page_num) or is_policy_wording_page_text(
            txt, page_number=page_num
        ):
            excluded_page_numbers.add(page_num)
        else:
            operative_pages.append(page)

    if not operative_pages:
        return list(page_text), set()

    # On digital/hybrid PDFs, strip 0-text scanned appendix pages (page 2+) to cut token bloat.
    # Purely scanned PDFs (digital_page_count == 0) keep all pages intact.
    digital_page_count = sum(
        1 for p in operative_pages if len(str(p.get("text") or "").strip()) >= 80
    )
    if digital_page_count >= 1:
        filtered_operative: list[dict[str, Any]] = []
        for idx, p in enumerate(operative_pages, start=1):
            raw_pno = p.get("page")
            try:
                pno = int(raw_pno) if raw_pno is not None else idx
            except (TypeError, ValueError):
                pno = idx
            if pno > 1 and len(str(p.get("text") or "").strip()) < 20:
                excluded_page_numbers.add(pno)
            else:
                filtered_operative.append(p)
        if filtered_operative:
            operative_pages = filtered_operative

    return operative_pages, excluded_page_numbers


def score_operative_page(text: str) -> dict[str, int]:
    """Score a PDF page for pricing, vehicle spec, and schedule content."""
    low = (text or "").lower()
    if not low.strip():
        return {"pricing": 0, "vehicle": 0, "schedule": 0, "total": 0}

    pricing = 0
    if any(k in low for k in ("basic premium", "basic contribution", "premium asas")):
        pricing += 6
    if any(k in low for k in ("ncd", "ncb", "no claim discount", "diskaun tanpa tuntutan")):
        pricing += 5
    if any(k in low for k in ("gross premium", "gross contribution", "premium kasar")):
        pricing += 5
    if any(k in low for k in ("extra benefit", "optional cover", "perlindungan tambahan", "windscreen", "special peril")):
        pricing += 5
    if any(k in low for k in ("stamp duty", "duti setem")):
        pricing += 3
    if any(k in low for k in ("service tax", "cukai perkhidmatan", "sst")):
        pricing += 2
    if any(k in low for k in ("total payable", "total amount due", "total due", "jumlah berbayar")):
        pricing += 3

    is_midterm_debit_note = (
        "withdraw / recover ncd" in low
        or ("debit note" in low and "endorsement" in low)
        or ("ncd" in low and "withdrawn" in low)
    )
    has_full_schedule_base = any(
        k in low for k in ("basic premium", "basic contribution", "premium asas", "sum insured")
    )
    if is_midterm_debit_note and not has_full_schedule_base:
        pricing = max(0, pricing - 8)

    vehicle = 0
    if any(k in low for k in ("sum insured", "jumlah diinsuranskan", "agreed value", "market value")):
        vehicle += 5
    veh_spec_hits = sum(
        3
        for k in ("chassis", "engine no", "cubic capacity", "keupayaan", "year of manufacture", "make &", "make and")
        if k in low
    )
    vehicle += min(12, veh_spec_hits)
    if any(k in low for k in ("registration no", "vehicle no", "no. pendaftaran")):
        vehicle += 2

    schedule = 0
    if any(k in low for k in ("policy schedule", "private car schedule", "jadual kereta persendirian", "quotation slip", "quotation schedule")):
        schedule += 4
    if any(k in low for k in ("endorsement clauses", "authorised driver")):
        schedule += 2

    total = pricing + vehicle + schedule
    return {"pricing": pricing, "vehicle": vehicle, "schedule": schedule, "total": total}


def format_page_labeled_operative_text(
    operative_pages: list[dict[str, Any]] | None,
    *,
    max_chars: int = 24000,
) -> str:
    """Format operative pages as crisp `=== PAGE N ===` blocks prioritizing high-score schedule pages."""
    if not operative_pages:
        return ""

    non_ocr = [
        (idx, p)
        for idx, p in enumerate(operative_pages, start=1)
        if isinstance(p, dict)
        and str(p.get("source_method") or "").lower() != "ocr"
        and str(p.get("text") or "").strip()
    ]
    candidates = non_ocr or [
        (idx, p)
        for idx, p in enumerate(operative_pages, start=1)
        if isinstance(p, dict) and str(p.get("text") or "").strip()
    ]
    if not candidates:
        return ""

    entries: list[tuple[int, int, str]] = []
    for pos_idx, (orig_idx, p) in enumerate(candidates):
        raw_pno = p.get("page")
        try:
            pno = int(raw_pno) if raw_pno is not None else orig_idx
        except (TypeError, ValueError):
            pno = orig_idx
        cleaned_lines = [ln.rstrip() for ln in str(p.get("text") or "").splitlines()]
        cleaned_txt = re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned_lines)).strip()
        if not cleaned_txt:
            continue
        block = f"=== PAGE {pno} ===\n{cleaned_txt}"
        score = score_operative_page(cleaned_txt)["total"]
        entries.append((pos_idx, score, block))

    if not entries:
        return ""

    joined = "\n\n".join(b for _, _, b in entries)
    if len(joined) <= max_chars:
        return joined

    ranked = sorted(entries, key=lambda item: (-item[1], item[0]))
    selected: list[tuple[int, str]] = []
    running_len = 0
    for pos_idx, _score, block in ranked:
        sep = 2 if selected else 0
        if running_len + sep + len(block) <= max_chars or not selected:
            selected.append((pos_idx, block))
            running_len += sep + len(block)

    selected.sort(key=lambda item: item[0])
    out = "\n\n".join(block for _, block in selected)
    return out[:max_chars] if len(out) > max_chars else out


def extract_operative_text_from_record(
    *,
    page_text: list[dict[str, Any]] | None,
    raw_text: str | None = "",
    ocr_text: str | None = "",
) -> tuple[str, set[int]]:
    """Build operative combined text from page_text (excluding PDS pages) plus OCR fallback."""
    if isinstance(page_text, list) and page_text:
        operative_pages, pds_pages = split_operative_pages(page_text)
        parts = [str(p.get("text") or "") for p in operative_pages if isinstance(p, dict) and str(p.get("text") or "").strip()]
        if ocr_text and str(ocr_text).strip():
            parts.append(str(ocr_text).strip())
        return "\n".join(parts).strip(), pds_pages

    fallback = "\n".join(part for part in [ocr_text or "", raw_text or ""] if part and str(part).strip()).strip()
    return fallback, set()


def slice_pdf_bytes_excluding_pages(pdf_bytes: bytes, excluded_pages: set[int]) -> bytes:
    """Return PDF bytes with 1-based excluded_pages removed, or original bytes on no-op/error."""
    if not pdf_bytes or not excluded_pages:
        return pdf_bytes

    try:
        import fitz  # type: ignore

        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            keep = [i for i in range(doc.page_count) if (i + 1) not in excluded_pages]
            if not keep or len(keep) == doc.page_count:
                return pdf_bytes
            doc.select(keep)
            return doc.tobytes(garbage=4, deflate=True)
    except Exception:
        return pdf_bytes
