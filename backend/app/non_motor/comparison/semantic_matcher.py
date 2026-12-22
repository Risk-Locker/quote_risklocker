"""Stage 1 deterministic semantic candidate alignment & Stage 2 packet builder (zero regex)."""

from __future__ import annotations

from typing import Any

from app.non_motor.extraction.clause_classifier import extract_clause_family_prefix, normalize_clause_code
from app.non_motor.extraction.math_auditor import run_decimal_math_audit
from app.non_motor.models import VALID_SLOTS

_MY_TOKEN_ALIASES: dict[str, str] = {
    "jln": "jalan",
    "tmn": "taman",
    "lrg": "lorong",
    "psrn": "persiaran",
    "bdr": "bandar",
    "kg": "kampung",
    "bhd": "berhad",
    "blk": "block",
    "flr": "floor",
    "lvl": "level",
    "kl": "kuala lumpur",
    "jb": "johor bahru",
    "pj": "petaling jaya",
}
_LEGAL_SUFFIX_TOKENS = frozenset({
    "sdn", "bhd", "berhad", "m", "malaysia", "general", "insurance",
    "takaful", "am", "co", "company", "limited", "ltd",
})
_PARTY_SUFFIX_TOKENS = frozenset({"sdn", "bhd", "berhad", "m", "malaysia", "co", "company", "limited", "ltd"})
_STOPWORDS = frozenset({"of", "to", "for", "the", "in", "on", "at", "by", "with", "and", "or", "a", "an", "as", "is", "be", "from", "per"})
_GENERIC_PERIL_WORDS = frozenset({"endorsement", "peril", "perils", "clause", "extension", "damage", "cover", "coverage", "benefit", "warranty", "fire"})
_NEGATION_WORDS = frozenset({"no", "not", "without", "exclude", "excludes", "excluded", "excluding", "except", "exempt", "nil", "none", "non", "never", "neither", "nor", "unless", "other"})

_PROV_FIELD_MAP: dict[str, tuple[str, str]] = {
    "policy_period": ("policy_summary", "period_from"),
    "location_no": ("policy_summary", "location_no"),
    "situation_of_risk": ("policy_summary", "risk_location"),
    "construction_class": ("policy_summary", "construction_class"),
    "occupied_as": ("policy_summary", "occupied_as"),
    "piam_code": ("policy_summary", "piam_code"),
    "sum_insured_totals": ("policy_summary", "total_sum_insured"),
    "insured_name": ("policy_summary", "insured_name"),
    "interested_parties": ("policy_summary", "interested_parties"),
    "policy_class": ("policy_summary", "policy_class"),
    "scope_of_cover": ("policy_summary", "scope_of_cover"),
    "gross_premium": ("premium_breakdown", "gross_premium"),
    "service_tax_amount": ("premium_breakdown", "service_tax_amount"),
    "stamp_duty": ("premium_breakdown", "stamp_duty"),
    "total_due": ("premium_breakdown", "total_payable"),
}


def _scan_alnum_tokens(raw: str) -> list[tuple[str, bool]]:
    """Split into (alnum_token, followed_by_dot) pairs without regex."""
    tokens: list[tuple[str, bool]] = []
    buf: list[str] = []
    for ch in raw:
        if ch.isalnum():
            buf.append(ch)
        elif buf:
            tokens.append(("".join(buf), ch == "."))
            buf = []
    if buf:
        tokens.append(("".join(buf), False))
    return tokens


def normalize_compare_tokens(text: Any, *, drop_stopwords: bool = False) -> list[str]:
    """Tokenize with light Malaysian alias normalization; keeps negations and numbers intact."""
    raw = str(text or "").replace("&", " and ").lower()
    raw = " ".join("sdn bhd" if w.strip(".,;:()[]{}") == "s/b" else w for w in raw.split())
    raw = raw.replace("sdn.bhd.", " sdn bhd ").replace("sdn. bhd.", " sdn bhd ").replace("sdnbhd", " sdn bhd ")
    pieces = _scan_alnum_tokens(raw)
    out: list[str] = []
    for idx, (tok, has_dot) in enumerate(pieces):
        nxt = pieces[idx + 1][0] if idx + 1 < len(pieces) else ""
        if tok == "no" and has_dot and nxt and nxt[0].isdigit():
            continue
        mapped = _MY_TOKEN_ALIASES.get(tok, tok)
        for sub in mapped.split():
            if drop_stopwords and sub in _STOPWORDS:
                continue
            out.append(sub)
    return out


def _numbers_and_negations(tokens: list[str]) -> tuple[list[str], list[str]]:
    nums = [t for t in tokens if any(ch.isdigit() for ch in t)]
    negs = [t for t in tokens if t in _NEGATION_WORDS]
    return nums, negs


def are_texts_trivially_equivalent(left: Any, right: Any) -> bool:
    """True only for cosmetic formatting (`NO. 2` vs `2`, `&` vs `and`, `Jln` vs `Jalan`)."""
    t_left = normalize_compare_tokens(left, drop_stopwords=False)
    t_right = normalize_compare_tokens(right, drop_stopwords=False)
    if not t_left or not t_right:
        return not t_left and not t_right
    if _numbers_and_negations(t_left) != _numbers_and_negations(t_right):
        return False
    return t_left == t_right


def are_piam_codes_equivalent(left: Any, right: Any) -> bool:
    """Match PIAM trade codes across 4-digit quote format and 6-digit zero-padded policy format (zero regex)."""
    def _lead_digits(raw: Any) -> str:
        s = str(raw or "").strip()
        buf: list[str] = []
        started = False
        for ch in s:
            if ch.isdigit():
                buf.append(ch)
                started = True
            elif started:
                break
        return "".join(buf)

    a, b = _lead_digits(left), _lead_digits(right)
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) == 4 and len(b) == 6 and b == a + "00":
        return True
    if len(b) == 4 and len(a) == 6 and a == b + "00":
        return True
    return False


def _extract_english_peril_segment(raw: Any) -> str:
    txt = str(raw or "").strip()
    if "/" in txt:
        head = txt.split("/", 1)[0].strip()
        if any(ch.isalpha() for ch in head) and len(head) >= 4:
            return head
    return txt


def are_peril_titles_semantically_aligned(left: Any, right: Any) -> bool:
    """Align bilingual coded policy peril titles with uncoded English quote peril titles (zero regex)."""
    s_left = _extract_english_peril_segment(left)
    s_right = _extract_english_peril_segment(right)
    full_l = normalize_compare_tokens(s_left, drop_stopwords=False)
    full_r = normalize_compare_tokens(s_right, drop_stopwords=False)
    if not full_l or not full_r:
        return False
    # Never equate negated/excluded clauses with included perils
    if _numbers_and_negations(full_l)[1] != _numbers_and_negations(full_r)[1]:
        return False
    core_l = _peril_core_tokens(s_left)
    core_r = _peril_core_tokens(s_right)
    if not core_l or not core_r:
        return False
    if core_l == core_r:
        return True
    inter = core_l & core_r
    if not inter:
        return False
    smaller = min(len(core_l), len(core_r))
    containment = len(inter) / smaller
    if smaller == 1 and len(inter) == 1:
        tok = next(iter(inter))
        return tok in {"flood", "explosion", "earthquake", "subsidence", "landslip", "impact", "storm", "tempest", "riot"}
    return len(inter) >= 2 and containment >= 0.85


def are_peril_titles_trivially_equivalent(left: Any, right: Any) -> bool:
    """True when peril/clause titles match after dropping conjunctions/stopwords, preserving numbers & negations."""
    full_l, full_r = normalize_compare_tokens(left, drop_stopwords=False), normalize_compare_tokens(right, drop_stopwords=False)
    if not full_l or not full_r or _numbers_and_negations(full_l) != _numbers_and_negations(full_r):
        return False
    core_l = [t for t in full_l if t not in _STOPWORDS]
    core_r = [t for t in full_r if t not in _STOPWORDS]
    return bool(core_l) and core_l == core_r


def _match_insurer_profile_slug(raw: Any, insurer_profiles: list[dict[str, Any]] | None) -> str | None:
    if not insurer_profiles:
        return None
    tokens = normalize_compare_tokens(raw, drop_stopwords=True)
    if not tokens:
        return None
    blob = f" {' '.join(tokens)} "
    for prof in insurer_profiles:
        slug = str(prof.get("slug") or "").strip().lower()
        if not slug or not prof.get("is_active", True):
            continue
        candidates = [prof.get("name"), slug, *(prof.get("aliases") or [])]
        for cand in candidates:
            c_toks = normalize_compare_tokens(cand, drop_stopwords=True)
            if not c_toks:
                continue
            if c_toks == tokens:
                return slug
            c_phrase = f" {' '.join(c_toks)} "
            if len(c_toks) >= 2 and c_phrase in blob:
                return slug
            if len(c_toks) == 1 and len(c_toks[0]) >= 3 and c_toks[0] in tokens:
                return slug
    return None


def classify_soft_text_match(
    left: Any,
    right: Any,
    *,
    field_key: str = "",
    compare_mode: str = "semantic",
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    """Classify Insurer identity & minor wording differences without regex (never softens numbers or negations)."""
    s_left, s_right = str(left or "").strip(), str(right or "").strip()
    if not s_left or not s_right:
        return None, None
    fk_low = (field_key or "").strip().lower()
    if fk_low == "insurer":
        slug_l = _match_insurer_profile_slug(s_left, insurer_profiles)
        slug_r = _match_insurer_profile_slug(s_right, insurer_profiles)
        if slug_l and slug_r:
            if slug_l == slug_r:
                return "match", "Same insurer"
            return "mismatch", "Different insurer from Existing Policy — confirm whether the insurer changed"
        core_l = [t for t in normalize_compare_tokens(s_left, drop_stopwords=True) if t not in _LEGAL_SUFFIX_TOKENS]
        core_r = [t for t in normalize_compare_tokens(s_right, drop_stopwords=True) if t not in _LEGAL_SUFFIX_TOKENS]
        if core_l and core_r:
            if core_l == core_r:
                return "match", "Same insurer"
            set_l, set_r = set(core_l), set(core_r)
            inter = set_l & set_r
            if not inter:
                return "mismatch", "Different insurer from Existing Policy — confirm whether the insurer changed"
            jaccard = len(inter) / len(set_l | set_r)
            containment = len(inter) / min(len(set_l), len(set_r))
            if jaccard >= 0.65 or containment >= 0.80:
                return "review", "Slightly different insurer name wording — quick check recommended"
        return "mismatch", "Different insurer from Existing Policy — confirm whether the insurer changed"

    if compare_mode not in ("semantic", "address", "party"):
        return None, None
    t_left = normalize_compare_tokens(s_left, drop_stopwords=False)
    t_right = normalize_compare_tokens(s_right, drop_stopwords=False)
    if not t_left or not t_right:
        return None, None
    # Hard safety lock: never soften changed numbers or negation flips
    if _numbers_and_negations(t_left) != _numbers_and_negations(t_right):
        return None, None

    core_l = [t for t in t_left if t not in _STOPWORDS]
    core_r = [t for t in t_right if t not in _STOPWORDS]
    if compare_mode == "party":
        p_l = [t for t in core_l if t not in _PARTY_SUFFIX_TOKENS]
        p_r = [t for t in core_r if t not in _PARTY_SUFFIX_TOKENS]
        if p_l and p_r and p_l == p_r:
            return "review", "Minor company name wording difference — looks like the same party"
    set_l, set_r = set(core_l), set(core_r)
    if not set_l or not set_r:
        return None, None
    inter = set_l & set_r
    if not inter:
        return None, None
    jaccard = len(inter) / len(set_l | set_r)
    containment = len(inter) / min(len(set_l), len(set_r))
    if jaccard >= 0.65 or (min(len(set_l), len(set_r)) >= 2 and containment >= 0.80):
        return "review", "Minor wording difference — core details look the same"
    return None, None


def _code_digits(code: str | None) -> str:
    norm = normalize_clause_code(code)
    if not norm:
        return ""
    digits = "".join(ch for ch in norm if ch.isdigit()).lstrip("0")
    return digits if (digits and (norm.startswith("FP") or norm.startswith("P"))) else ""


def _peril_core_tokens(title: str) -> set[str]:
    toks = set(normalize_compare_tokens(title, drop_stopwords=True))
    core = toks - _GENERIC_PERIL_WORDS
    return core if core else toks


def _candidate_pair_score(row_a: dict[str, Any], row_b: dict[str, Any]) -> tuple[float, str]:
    code_a, code_b = row_a.get("canonical_code"), row_b.get("canonical_code")
    if code_a and code_b:
        fam_a, fam_b = extract_clause_family_prefix(code_a), extract_clause_family_prefix(code_b)
        if fam_a and fam_a == fam_b:
            return 0.96, "same_family_code"
        dig_a, dig_b = _code_digits(code_a), _code_digits(code_b)
        if dig_a and dig_a == dig_b:
            core_a, core_b = _peril_core_tokens(row_a["title"]), _peril_core_tokens(row_b["title"])
            if core_a & core_b:
                return 0.92, "same_numeric_tariff_code"
    if are_peril_titles_trivially_equivalent(row_a["title"], row_b["title"]):
        return 0.95, "identical_normalized_title"
    core_a, core_b = _peril_core_tokens(row_a["title"]), _peril_core_tokens(row_b["title"])
    if not core_a or not core_b:
        return 0.0, ""
    inter = core_a & core_b
    if not inter:
        return 0.0, ""
    jaccard = len(inter) / len(core_a | core_b)
    containment = len(inter) / min(len(core_a), len(core_b))
    score = max(jaccard, 0.85 * containment) if (len(inter) >= 2 or min(len(core_a), len(core_b)) == 1) else jaccard
    return (score, "token_overlap") if score >= 0.45 else (0.0, "")


def find_peril_candidate_pairs(peril_diffs: list[dict[str, Any]], *, max_pairs: int = 60) -> list[dict[str, Any]]:
    """Pair disjoint unmatched perils/clauses for Stage 2 bidirectional entailment."""
    unmatched = [r for r in peril_diffs if r.get("status") in ("dropped", "added")]
    scored: list[tuple[float, str, int, int, list[str], list[str]]] = []
    for i in range(len(unmatched)):
        slots_a = [s for s in VALID_SLOTS if (unmatched[i].get("values") or {}).get(s)]
        if not slots_a:
            continue
        for j in range(i + 1, len(unmatched)):
            slots_b = [s for s in VALID_SLOTS if (unmatched[j].get("values") or {}).get(s)]
            if not slots_b or (set(slots_a) & set(slots_b)):
                continue
            score, signal = _candidate_pair_score(unmatched[i], unmatched[j])
            if score >= 0.45:
                scored.append((score, signal, i, j, slots_a, slots_b))
    scored.sort(key=lambda item: (-item[0], item[2], item[3]))
    parent = list(range(len(unmatched)))
    group_slots = [{s for s in VALID_SLOTS if (r.get("values") or {}).get(s)} for r in unmatched]

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pairs: list[dict[str, Any]] = []
    for score, signal, i, j, slots_a, slots_b in scored:
        ri, rj = _find(i), _find(j)
        if ri == rj or (group_slots[ri] & group_slots[rj]):
            continue
        parent[rj] = ri
        group_slots[ri] = group_slots[ri] | group_slots[rj]
        ra, rb = unmatched[i], unmatched[j]
        pairs.append({
            "pair_id": f"cp-{len(pairs) + 1}",
            "left_key": ra["key"], "left_code": ra.get("canonical_code"), "left_title": ra["title"],
            "left_charge_type": ra.get("charge_type"), "left_slots": slots_a,
            "left_values": {s: ra["values"][s] for s in slots_a},
            "right_key": rb["key"], "right_code": rb.get("canonical_code"), "right_title": rb["title"],
            "right_charge_type": rb.get("charge_type"), "right_slots": slots_b,
            "right_values": {s: rb["values"][s] for s in slots_b},
            "signal": signal, "score": round(score, 2),
        })
        if len(pairs) >= max_pairs:
            break
    return pairs


def _field_evidence(payload: dict[str, Any], key: str) -> dict[str, Any] | None:
    specs = [(_PROV_FIELD_MAP[key])] if key in _PROV_FIELD_MAP else []
    if key == "total_due":
        specs.append(("policy_summary", "total_payable"))
    for section, field in specs:
        prov = payload.get(f"{section}_provenance") or {}
        entry = prov.get(field) if isinstance(prov, dict) else None
        if isinstance(entry, dict):
            return {"page_number": entry.get("page_number"), "evidence_quote": entry.get("evidence_quote") or entry.get("quote")}
    return None


def collect_readonly_math_audits(slot_payloads: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Return authoritative Python Decimal math audit snapshots per ready slot."""
    out: dict[str, dict[str, Any]] = {}
    for slot, payload in slot_payloads.items():
        if not isinstance(payload, dict) or not payload:
            continue
        audit = payload.get("math_audit") if isinstance(payload.get("math_audit"), dict) else run_decimal_math_audit(payload)
        out[slot] = {
            "verified": bool(audit.get("verified")),
            "summary_note": str(audit.get("summary_note") or ""),
            "issues": list(audit.get("issues") or []),
            "anomalies": list(audit.get("anomalies") or []),
        }
    return out


def build_stage2_comparison_packet(
    slot_payloads: dict[str, dict[str, Any]],
    baseline_bundle: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Assemble a compact, focused JSON packet for the Stage 2 Flash-Lite semantic judge."""
    summary = baseline_bundle.get("comparison_summary") or {}
    math_audits = collect_readonly_math_audits(slot_payloads)
    slots = [s for s in VALID_SLOTS if s in slot_payloads]
    seen_keys: set[str] = set()
    differing_fields: list[dict[str, Any]] = []

    for row in summary.get("must_check_rows") or []:
        key = row.get("key")
        if key in ("property_insured_items", "chargeable_perils") or row.get("status") not in ("mismatch", "changed", "critical"):
            continue
        seen_keys.add(key)
        differing_fields.append({
            "key": key, "label": row["label"], "values": {s: (row.get("values") or {}).get(s) for s in slots},
            "delta_by_slot": row.get("delta_by_slot"),
            "evidence": {s: _field_evidence(slot_payloads[s], key) for s in slots if _field_evidence(slot_payloads[s], key)},
        })
    for row in summary.get("field_diffs") or []:
        key = row.get("key")
        if not key or key in seen_keys or row.get("expected_to_differ") or not row.get("is_material"):
            continue
        seen_keys.add(key)
        differing_fields.append({
            "key": key, "label": row["label"], "values": {s: (row.get("values") or {}).get(s) for s in slots},
            "evidence": {s: _field_evidence(slot_payloads[s], key) for s in slots if _field_evidence(slot_payloads[s], key)},
        })

    peril_diffs = summary.get("peril_diffs") or []
    cand_pairs = find_peril_candidate_pairs(peril_diffs)
    paired_keys = {p["left_key"] for p in cand_pairs} | {p["right_key"] for p in cand_pairs}
    unmatched_perils = [
        {"key": r["key"], "code": r.get("canonical_code"), "title": r["title"], "charge_type": r.get("charge_type"), "status": r.get("status"), "values": {s: r["values"].get(s) for s in slots if r["values"].get(s)}}
        for r in peril_diffs if r.get("status") in ("dropped", "added") and r["key"] not in paired_keys
    ][:60]
    diff_props = [
        {"key": p["key"], "item_no": p.get("item_no"), "title": p.get("title"), "values": {s: p["values"].get(s) for s in slots}, "descriptions": {s: p["descriptions"].get(s) for s in slots}}
        for p in (summary.get("property_item_diffs") or []) if p.get("status") == "changed"
    ][:60]
    endorsements = {
        s: [{"no": e.get("endorsement_no"), "date": e.get("effective_date"), "due": e.get("additional_or_refund_due"), "summary": str(e.get("summary") or "")[:240], "page": e.get("page_number")} for e in (slot_payloads[s].get("endorsements") or [])[:20] if isinstance(e, dict)]
        for s in slots if slot_payloads[s].get("endorsements")
    }
    parties = {
        s: {"insured_name": (slot_payloads[s].get("policy_summary") or {}).get("insured_name"), "interested_parties": (slot_payloads[s].get("policy_summary") or {}).get("interested_parties")}
        for s in slots
    }
    packet = {
        "slots_present": slots,
        "period_continuity_by_slot": summary.get("period_continuity_by_slot") or {},
        "math_audits_readonly": math_audits,
        "parties_context": parties,
        "differing_fields": differing_fields,
        "candidate_peril_pairs": cand_pairs,
        "unmatched_perils_and_clauses": unmatched_perils,
        "differing_property_items": diff_props,
        "endorsements_by_slot": endorsements,
    }
    return packet, math_audits
