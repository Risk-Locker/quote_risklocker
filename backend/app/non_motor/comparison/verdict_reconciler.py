"""Stage 2 verdict reconciliation, math-audit guard & unified issue counts (zero regex)."""

from __future__ import annotations

from typing import Any

_VALID_VERDICTS = frozenset({"equivalent", "minor_wording", "material_diff"})
_CRITICAL_MC_KEYS = frozenset({"policy_period", "situation_of_risk", "sum_insured_totals"})
_TAX_ERROR_TERMS = ("mismatch", "incorrect", "wrong", "should be", "error", "discrepancy", "miscalculat", "undercharged", "overcharged", "does not add up", "does not match", "shortfall", "excess tax")
_TAX_SUBJECT_TERMS = ("service tax", "sst", "gst", "taxable", "8%", "6%", "total payable", "math", "arithmetic", "calculation")
_STAMP_TAX_CLAIM_TERMS = (
    "plus stamp", "stamp duty) *", "stamp duty)*", "stamp duty *", "tax on stamp",
    "stamp duty should be taxed", "stamp duty is taxable", "stamp duty taxable",
    "taxing stamp", "taxed on stamp", "include stamp duty", "including stamp duty",
    "stamp duty omitted from tax", "stamp duty omitted from service tax",
    "stamp duty not taxed", "excluded stamp duty from tax", "mismatch on stamp duty",
)
_CROSS_SLOT_TERMS = (
    "vs quote", "vs existing", "vs renewal", "vs policy", "vs. quote", "vs. existing",
    "between quote", "between existing", "between renewal", "from quote", "from existing",
    "compared to", "match quote", "match existing", "match the quote", "match the existing",
    "differs from quote", "differs from existing", "increased from", "decreased from",
    "changed from", "higher than", "lower than", "waived",
)
_HARD_MATH_TERMS = (
    "does not add up", "doesn't add up", "miscalculat", "arithmetic", "calculation error",
    "math error", "wrong tax", "incorrect tax", "incorrect service tax", "undercharged", "overcharged",
)


def coerce_optional_bool(raw: Any) -> bool | None:
    """Coerce JSON booleans (and occasional LLM string booleans) without regex."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
    return None


def normalize_verdict_value(raw: Any, *, forward_entails: Any = None, backward_entails: Any = None, severity: str = "info") -> str:
    """Normalize verdict label and enforce bidirectional entailment consistency."""
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {"match": "equivalent", "same": "equivalent", "unchanged": "equivalent", "minor": "minor_wording", "wording": "minor_wording", "material": "material_diff", "changed": "material_diff", "critical": "material_diff", "mismatch": "material_diff"}
    verdict = mapping.get(val, val)
    if verdict not in _VALID_VERDICTS:
        verdict = "material_diff"
    fwd, bwd = coerce_optional_bool(forward_entails), coerce_optional_bool(backward_entails)
    if verdict == "equivalent" and (fwd is False or bwd is False):
        if (fwd is False and bwd is False) or severity in ("critical", "warning"):
            verdict = "material_diff"
        else:
            verdict = "minor_wording"
    return verdict


def _is_bogus_math_finding(text: str, cited_slots: list[str], verified_slots: set[str], all_verified: bool) -> bool:
    low = text.lower()
    if "stamp duty" in low and (any(c in low for c in _STAMP_TAX_CLAIM_TERMS) or ("*" in low and any(t in low for t in ("service tax", "sst", "8%", "6%")))):
        return True
    if not (any(s in low for s in _TAX_SUBJECT_TERMS) and any(e in low for e in _TAX_ERROR_TERMS)):
        return False
    has_hard = any(h in low for h in _HARD_MATH_TERMS)
    if any(c in low for c in _CROSS_SLOT_TERMS) and not has_hard:
        return False
    if "total payable" in low and "service tax" not in low and "sst" not in low and not (has_hard or any(t in low for t in ("sum of", "should be", "incorrect", "wrong"))):
        return False
    if cited_slots:
        return all(s in verified_slots for s in cited_slots)
    return all_verified


def apply_math_audit_guard(ai_comp: dict[str, Any], math_audits: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], int]:
    """Suppress AI findings that contradict verified Python Decimal math audits or tax Stamp Duty."""
    verified_slots = {s for s, a in (math_audits or {}).items() if isinstance(a, dict) and a.get("verified")}
    all_verified = bool(math_audits) and len(verified_slots) == len(math_audits)
    suppressed = 0

    kept_findings: list[dict[str, Any]] = []
    for f in ai_comp.get("crucial_findings") or []:
        if not isinstance(f, dict):
            continue
        blob = " ".join(str(f.get(k) or "") for k in ("title", "detail", "impact", "found_in_target", "expected_from_baseline"))
        cited = [str(c.get("slot")) for c in (f.get("citations") or []) if isinstance(c, dict) and c.get("slot")]
        if _is_bogus_math_finding(blob, cited, verified_slots, all_verified):
            suppressed += 1
            continue
        kept_findings.append(f)
    ai_comp["crucial_findings"] = kept_findings

    kept_risks: list[str] = []
    for item in ai_comp.get("whats_worse_or_risky") or []:
        if _is_bogus_math_finding(str(item), [], verified_slots, all_verified):
            suppressed += 1
            continue
        kept_risks.append(str(item))
    ai_comp["whats_worse_or_risky"] = kept_risks
    ai_comp["math_audit_guarded"] = True
    ai_comp["suppressed_math_findings_count"] = suppressed
    return ai_comp, suppressed


def _pair_scope_matches(entry_pair: str, pair_key: str | None) -> bool:
    if pair_key is None:
        return entry_pair in ("", "all", "global")
    return entry_pair in ("", pair_key, "all", "global")


def _index_field_verdicts(ai_comp: dict[str, Any], pair_key: str | None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for entry in ai_comp.get("field_verdicts") or []:
        if not isinstance(entry, dict) or not entry.get("key"):
            continue
        ep = str(entry.get("pair") or "").strip().lower()
        if not _pair_scope_matches(ep, pair_key):
            continue
        key = str(entry["key"]).strip().lower()
        sev = str(entry.get("severity") or "info").strip().lower()
        verdict = normalize_verdict_value(entry.get("verdict"), forward_entails=entry.get("forward_entails"), backward_entails=entry.get("backward_entails"), severity=sev)
        if key not in out or (pair_key and ep == pair_key):
            out[key] = {"verdict": verdict, "severity": sev, "reason": str(entry.get("reason") or "").strip()}
    return out


def _index_property_verdicts(ai_comp: dict[str, Any], pair_key: str | None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for entry in ai_comp.get("property_item_verdicts") or []:
        if not isinstance(entry, dict) or not entry.get("key"):
            continue
        ep = str(entry.get("pair") or "").strip().lower()
        if not _pair_scope_matches(ep, pair_key):
            continue
        key = str(entry["key"])
        sev = str(entry.get("severity") or "info").strip().lower()
        verdict = normalize_verdict_value(entry.get("verdict"), forward_entails=entry.get("forward_entails"), backward_entails=entry.get("backward_entails"), severity=sev)
        if key not in out or (pair_key and ep == pair_key):
            out[key] = {"verdict": verdict, "reason": str(entry.get("reason") or "").strip()}
    return out


def _index_legacy_aligned(ai_comp: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_key: dict[str, dict[str, Any]] = {}
    by_label: dict[str, dict[str, Any]] = {}
    for r in ai_comp.get("aligned_rows") or []:
        if not isinstance(r, dict):
            continue
        k = str(r.get("key") or "").strip().lower()
        lbl = str(r.get("label") or "").strip().lower()
        if k:
            by_key[k] = r
        if lbl:
            by_label[lbl] = r
    return by_key, by_label


def _uf_find(parent: dict[str, str], key: str) -> str:
    parent.setdefault(key, key)
    while parent[key] != key:
        parent[key] = parent[parent[key]]
        key = parent[key]
    return key


def _combine_edge_info(
    left: tuple[str, str],
    right: tuple[str, str],
    verdict: str = "equivalent",
    reason: str = "",
) -> tuple[str, str]:
    lv, lr = left
    rv, rr = right
    merged_v = "minor_wording" if "minor_wording" in (lv, rv, verdict) else "equivalent"
    if merged_v == "minor_wording":
        picked = next((txt for v, txt in ((verdict, reason), (lv, lr), (rv, rr)) if v == "minor_wording" and txt), "")
        return merged_v, picked or reason or lr or rr
    return merged_v, reason or lr or rr


def _build_peril_pair_union(
    pair_verdicts: list[dict[str, Any]],
) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    parent: dict[str, str] = {}
    edge_info: dict[str, tuple[str, str]] = {}
    for pv in pair_verdicts:
        lk, rk = str(pv.get("left_key") or ""), str(pv.get("right_key") or "")
        if not lk or not rk or lk == rk:
            continue
        sev = str(pv.get("severity") or "info").strip().lower()
        verdict = normalize_verdict_value(pv.get("verdict"), forward_entails=pv.get("forward_entails"), backward_entails=pv.get("backward_entails"), severity=sev)
        if verdict not in ("equivalent", "minor_wording"):
            continue
        rl, rr = _uf_find(parent, lk), _uf_find(parent, rk)
        reason = str(pv.get("reason") or "").strip()
        if rl != rr:
            parent[rr] = rl
            edge_info[rl] = _combine_edge_info(edge_info.get(rl, ("equivalent", "")), edge_info.get(rr, ("equivalent", "")), verdict, reason)
        elif verdict == "minor_wording" or rl not in edge_info:
            edge_info[rl] = _combine_edge_info(edge_info.get(rl, ("equivalent", "")), ("equivalent", ""), verdict, reason)
    return parent, edge_info


def _link_peril_row_aliases(
    rows: list[dict[str, Any]],
    parent: dict[str, str],
    edge_info: dict[str, tuple[str, str]],
) -> None:
    for r in rows:
        aliases = [str(r["key"]), *(str(mk) for mk in (r.get("merged_keys") or []) if mk)]
        if r.get("canonical_code"):
            aliases.append(str(r["canonical_code"]))
        if not any(a in parent for a in aliases):
            continue
        root = _uf_find(parent, aliases[0])
        for a in aliases[1:]:
            ra = _uf_find(parent, a)
            if ra != root:
                parent[ra] = root
                if ra in edge_info:
                    edge_info[root] = _combine_edge_info(edge_info.get(root, ("equivalent", "")), edge_info[ra])


def _peril_status_and_severity(target: dict[str, Any], active_slots: list[str], base_slot: str) -> tuple[str, str]:
    in_base = bool(target["values"].get(base_slot))
    others = [bool(target["values"].get(s)) for s in active_slots if s != base_slot]
    status = "baseline" if not others else ("match" if all(f == in_base for f in others) else ("dropped" if in_base else "added"))
    if status in ("baseline", "match"):
        return status, "info"
    ctype = target.get("charge_type")
    if ctype == "chargeable":
        return status, "critical"
    return status, "attention" if ctype in ("warranty", "exclusion") else "info"


def _merge_peril_into_bucket(
    target: dict[str, Any],
    cand: dict[str, Any],
    active_slots: list[str],
    base_slot: str,
    verdict: str,
    reason: str,
) -> None:
    for s in active_slots:
        if not target["values"].get(s) and cand["values"].get(s):
            target["values"][s] = cand["values"][s]
    if cand.get("charge_type") == "chargeable":
        target["charge_type"] = "chargeable"
    target["merged_keys"] = sorted({*target.get("merged_keys", [target["key"]]), *cand.get("merged_keys", [cand["key"]]), cand["key"]})
    target["semantic_reason"] = reason
    target["status"], target["severity"] = _peril_status_and_severity(target, active_slots, base_slot)
    if target["status"] == "match":
        target["semantic_verdict"] = verdict
    else:
        target.pop("semantic_verdict", None)


def _merge_peril_group(
    members: list[dict[str, Any]],
    active_slots: list[str],
    base_slot: str,
    verdict: str,
    reason: str,
) -> list[dict[str, Any]]:
    if len(members) == 1:
        return members
    members.sort(key=lambda r: (0 if r.get("canonical_code") else 1, 0 if r["values"].get(base_slot) else 1, str(r["key"])))
    buckets: list[dict[str, Any]] = []
    for cand in members:
        cs = {s for s in active_slots if cand["values"].get(s)}
        target = next((b for b in buckets if cs and not ({s for s in active_slots if b["values"].get(s)} & cs)), None)
        if target is None:
            buckets.append(cand)
        else:
            _merge_peril_into_bucket(target, cand, active_slots, base_slot, verdict, reason)
    return buckets


def _merge_equivalent_perils(
    peril_diffs: list[dict[str, Any]],
    ai_comp: dict[str, Any],
    active_slots: list[str],
    base_slot: str,
) -> list[dict[str, Any]]:
    pair_verdicts = [v for v in (ai_comp.get("peril_pair_verdicts") or []) if isinstance(v, dict)]
    if not pair_verdicts:
        return peril_diffs
    parent, edge_info = _build_peril_pair_union(pair_verdicts)
    if not parent:
        return peril_diffs

    rows = [dict(r, values=dict(r.get("values") or {})) for r in peril_diffs]
    _link_peril_row_aliases(rows, parent, edge_info)

    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        grp = _uf_find(parent, str(r["key"])) if str(r["key"]) in parent else f"__solo__:{r['key']}"
        groups.setdefault(grp, []).append(r)

    merged: list[dict[str, Any]] = []
    for grp, members in groups.items():
        verdict, reason = edge_info.get(grp, ("equivalent", ""))
        merged.extend(_merge_peril_group(members, active_slots, base_slot, verdict, reason))
    merged.sort(key=lambda r: (0 if r["charge_type"] == "chargeable" else 1, str(r.get("canonical_code") or r["title"])))
    return merged


def _apply_single_must_check(row: dict[str, Any], fv: dict[str, Any] | None, ai_row: dict[str, Any] | None) -> None:
    if row.get("status") in ("baseline", "pending"):
        return
    if fv:
        if fv["verdict"] == "material_diff" and row.get("status") == "match":
            return
        row["semantic_verdict"] = fv["verdict"]
        row["semantic_reason"] = fv["reason"]
        if fv["verdict"] == "equivalent":
            row["status"] = "match"
        elif fv["verdict"] == "minor_wording":
            row["status"] = "review"
        else:
            row["status"] = "critical" if fv["severity"] == "critical" else "mismatch"
        return
    if not ai_row:
        return
    ai_st = str(ai_row.get("status") or "").lower()
    if ai_st in ("match", "unchanged", "improved", "info"):
        row["status"] = "match"
    elif ai_st in ("critical", "changed") and row.get("status") not in ("match", "baseline", "pending"):
        row["status"] = "critical" if ai_st == "critical" else "mismatch"


def _apply_must_check_verdicts(
    must_check_rows: list[dict[str, Any]],
    fv_map: dict[str, dict[str, Any]],
    leg_key: dict[str, dict[str, Any]],
    leg_lbl: dict[str, dict[str, Any]],
) -> None:
    for row in must_check_rows:
        key = str(row.get("key") or "").strip().lower()
        if key in ("property_insured_items", "chargeable_perils", "policy_period"):
            continue
        ai_row = leg_key.get(key) or leg_lbl.get(str(row.get("label") or "").strip().lower())
        _apply_single_must_check(row, fv_map.get(key), ai_row)


def _apply_field_diff_verdicts(field_diffs: list[dict[str, Any]], fv_map: dict[str, dict[str, Any]]) -> None:
    for row in field_diffs:
        key = str(row.get("key") or "").strip().lower()
        if row.get("expected_to_differ") or key == "policy_period":
            continue
        fv = fv_map.get(key)
        if not fv or (fv["verdict"] == "material_diff" and not row.get("changed")):
            continue
        row["semantic_verdict"] = fv["verdict"]
        row["semantic_reason"] = fv["reason"]
        row["is_material"] = fv["verdict"] == "material_diff"


def _apply_property_item_verdicts(
    property_item_diffs: list[dict[str, Any]],
    ai_comp: dict[str, Any],
    pair_key: str | None = None,
) -> None:
    prop_v = _index_property_verdicts(ai_comp, pair_key)
    for prow in property_item_diffs:
        status = prow.get("status")
        if status in ("baseline", "pending"):
            continue
        pv = prop_v.get(str(prow.get("key") or ""))
        if not pv:
            continue
        verdict = pv["verdict"]
        if verdict == "material_diff" and status == "match":
            continue
        prow["semantic_verdict"] = verdict
        prow["semantic_reason"] = pv["reason"]
        if verdict in ("equivalent", "minor_wording"):
            prow["status"] = "match"


def _refresh_aggregate_must_checks(
    must_check_rows: list[dict[str, Any]],
    property_item_diffs: list[dict[str, Any]],
    reconciled_perils: list[dict[str, Any]],
    active_slots: list[str],
) -> None:
    if len(active_slots) < 2:
        return
    has_prop = any(r.get("status") == "changed" for r in property_item_diffs)
    has_peril = any(r.get("charge_type") == "chargeable" and r.get("status") in ("dropped", "added") for r in reconciled_perils)
    for row in must_check_rows:
        if row.get("key") == "property_insured_items":
            row["status"] = "mismatch" if has_prop else "match"
        elif row.get("key") == "chargeable_perils":
            row["status"] = "mismatch" if has_peril else "match"
            row["delta_text"] = "Mismatch!" if has_peril else "Aligned"
            if isinstance(row.get("values"), dict):
                for s in active_slots:
                    row["values"][s] = f"{sum(1 for r in reconciled_perils if r.get('charge_type') == 'chargeable' and (r.get('values') or {}).get(s))} chargeable"


def reconcile_comparison_verdicts(
    must_check_rows: list[dict[str, Any]],
    field_diffs: list[dict[str, Any]],
    property_item_diffs: list[dict[str, Any]],
    peril_diffs: list[dict[str, Any]],
    ai_comp: dict[str, Any] | None,
    *,
    active_slots: list[str],
    base_slot: str = "existing_policy",
    pair_key: str | None = None,
    period_mismatch: bool = False,
) -> list[dict[str, Any]]:
    """Apply Stage 2 verdicts uniformly across must-check, field, property & peril rows."""
    if not isinstance(ai_comp, dict) or not ai_comp:
        return peril_diffs
    fv_map = _index_field_verdicts(ai_comp, pair_key)
    leg_key, leg_lbl = _index_legacy_aligned(ai_comp)
    _apply_must_check_verdicts(must_check_rows, fv_map, leg_key, leg_lbl)
    _apply_field_diff_verdicts(field_diffs, fv_map)
    _apply_property_item_verdicts(property_item_diffs, ai_comp, pair_key)
    reconciled_perils = _merge_equivalent_perils(peril_diffs, ai_comp, active_slots, base_slot)
    _refresh_aggregate_must_checks(must_check_rows, property_item_diffs, reconciled_perils, active_slots)
    return reconciled_perils


def compute_unified_issue_counts(
    must_check_rows: list[dict[str, Any]],
    field_diffs: list[dict[str, Any]],
    property_item_diffs: list[dict[str, Any]],
    peril_diffs: list[dict[str, Any]],
    ai_comp: dict[str, Any] | None = None,
    *,
    blueprint_sections: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """Single source of truth for material diff, critical alert & minor wording counts (zero prose inflation)."""
    visible_perils = [p for p in peril_diffs if not p.get("is_hidden")]
    visible_props = [p for p in property_item_diffs if not p.get("is_hidden")]
    peril_mat = sum(1 for p in visible_perils if p.get("status") in ("dropped", "added", "changed") and p.get("severity") in ("critical", "attention"))
    peril_crit = sum(1 for p in visible_perils if p.get("status") in ("dropped", "added", "changed") and p.get("severity") == "critical")
    prop_mat = sum(1 for p in visible_props if p.get("status") == "changed")

    if blueprint_sections:
        bp_rows = [r for sec in blueprint_sections for r in (sec.get("rows") or []) if not r.get("is_hidden") and r.get("status") != "info"]
        bp_mat = sum(1 for r in bp_rows if r.get("status") in ("mismatch", "missing", "added"))
        bp_crit = sum(1 for r in bp_rows if r.get("status") in ("mismatch", "missing") and r.get("is_must_check"))
        structured_mat = bp_mat + peril_mat + prop_mat
        structured_crit = bp_crit + peril_crit
        minor = sum(1 for r in (*bp_rows, *visible_perils, *visible_props) if r.get("status") == "review" or r.get("semantic_verdict") == "minor_wording")
    else:
        mc_keys = {str(r.get("key") or "") for r in must_check_rows}
        mc_scalar = [r for r in must_check_rows if r.get("key") not in ("property_insured_items", "chargeable_perils") and r.get("status") != "info"]
        mc_mat = sum(1 for r in mc_scalar if r.get("status") in ("mismatch", "changed", "critical"))
        mc_crit = sum(1 for r in mc_scalar if r.get("status") == "critical" or (r.get("status") == "mismatch" and r.get("key") in _CRITICAL_MC_KEYS))
        extra_fd_mat = sum(1 for f in field_diffs if f.get("is_material") and not f.get("expected_to_differ") and str(f.get("key") or "") not in mc_keys)
        structured_mat = mc_mat + peril_mat + prop_mat + extra_fd_mat
        structured_crit = mc_crit + peril_crit
        extra_fd = [f for f in field_diffs if str(f.get("key") or "") not in mc_keys]
        minor = sum(1 for r in (*mc_scalar, *extra_fd, *visible_perils, *visible_props) if r.get("status") == "review" or r.get("semantic_verdict") == "minor_wording")

    findings = ((ai_comp or {}).get("crucial_findings") or []) if isinstance(ai_comp, dict) else []
    ai_warn = sum(1 for f in findings if isinstance(f, dict) and str(f.get("severity") or "").lower() in ("critical", "warning"))
    return {
        "material_diff_count": structured_mat,
        "critical_alert_count": structured_crit,
        "minor_wording_count": minor,
        "structured_material_count": structured_mat,
        "ai_findings_count": ai_warn,
    }
