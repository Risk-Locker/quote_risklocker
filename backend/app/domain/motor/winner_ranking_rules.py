"""Winner ranking domain rules for Malaysian motor comparison.

Implements domain-specific actuarial advantage adjustments:
- STMB vs Amgen RM 40 Towing Rule:
  When STMB is lowest price, but AmAssurance/Amgen has 365 km towing and its
  total payable is within RM 40.00 of STMB, promote Amgen as recommended winner.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import re
from typing import Any, Sequence

MAX_AMGEN_TOWING_DELTA = Decimal("40.00")
_TWO_DP = Decimal("0.01")
_ZERO = Decimal("0.00")
_NEGATIVE_MARKERS = {"", "-", "—", "none", "nil", "no", "not included", "not covered", "tiada"}


def _is_stmb(company_name: str | None) -> bool:
    name = (company_name or "").upper()
    return "STMB" in name or "TAKAFUL MALAYSIA" in name


def _is_amgen(company_name: str | None) -> bool:
    name = (company_name or "").upper()
    return any(tok in name for tok in ("AMASSURANCE", "AMGEN", "AMGENERAL", "KURNIA", "LIBERTY"))


def _has_365km_towing(entry: Any) -> bool:
    towing = str(getattr(entry, "towing_km", "") or getattr(entry, "towing_limit", "")).lower()
    return "365" in towing


def apply_towing_advantage_rule(entries: Sequence[Any]) -> list[Any]:
    """Applies the STMB vs Amgen RM 40 towing-advantage ranking rule.

    If STMB is the lowest-priced candidate but an AmAssurance/Amgen quote with
    365km towing is within RM 40.00, Amgen is promoted to Rank #1.
    """
    if not entries or len(entries) < 2:
        return list(entries)

    items = list(entries)

    # Find the lowest-priced valid STMB entry
    stmb_idx = -1
    for idx, e in enumerate(items):
        if _is_stmb(getattr(e, "company_name", None)):
            stmb_idx = idx
            break

    # If STMB is not the leader or not present, no advantage swap needed
    if stmb_idx != 0:
        return items

    stmb_entry = items[0]
    stmb_price = Decimal(str(getattr(stmb_entry, "total_payable", 0) or 0))
    if stmb_price <= 0:
        return items

    # Look for an Amgen candidate with 365km towing
    amgen_idx = -1
    for idx in range(1, len(items)):
        candidate = items[idx]
        if _is_amgen(getattr(candidate, "company_name", None)) and _has_365km_towing(candidate):
            amgen_idx = idx
            break

    if amgen_idx == -1:
        return items

    amgen_entry = items[amgen_idx]
    amgen_price = Decimal(str(getattr(amgen_entry, "total_payable", 0) or 0))

    delta = amgen_price - stmb_price
    if Decimal("0.00") <= delta <= MAX_AMGEN_TOWING_DELTA:
        # Promote Amgen over STMB
        amgen_entry.rank = 1
        amgen_entry.is_recommended = True
        if hasattr(amgen_entry, "recommendation_reason"):
            amgen_entry.recommendation_reason = "Best Value: 365km Towing (within RM 40 difference)"
        if hasattr(amgen_entry, "notes"):
            amgen_entry.notes = "Best Value: 365km Towing (within RM 40 difference)"

        stmb_entry.rank = 2
        stmb_entry.is_recommended = False

        # Reorder list: pop amgen and insert at index 0
        items.pop(amgen_idx)
        items.insert(0, amgen_entry)

    return items


def _has_betterment_waiver(entry: Any) -> bool:
    """Return True strictly when Betterment Waiver (0% co-pay) applies, never for bare 'No' / TPO."""
    if bool(getattr(entry, "waiver_betterment", False)):
        return True
    disp = str(getattr(entry, "betterment_display", "") or "").strip().lower()
    if disp in ("no", "n/a", "n/a (third party)"):
        return False
    raw_rate = getattr(entry, "betterment_rate", None)
    return raw_rate is not None and float(raw_rate) <= 0.0


def _entry_strengths(entry: Any) -> list[str]:
    """Extract key underwriting protection strengths for an entry."""
    strengths: list[str] = []
    if bool(getattr(entry, "agreed_value", False)) or str(getattr(entry, "valuation_type", "")).lower() == "agreed_value":
        strengths.append("Agreed Value")
    tow = str(getattr(entry, "towing_km", "") or getattr(entry, "towing_limit", "") or "").strip()
    tow_l = tow.lower()
    if "unlimited" in tow_l:
        strengths.append("Unlimited Towing")
    elif any(k in tow_l for k in ("365", "300", "500")):
        strengths.append(f"{tow} Towing")
    exc = float(getattr(entry, "excess", 0) or 0)
    if exc <= 0.0:
        strengths.append("RM 0 Excess")
    if _has_betterment_waiver(entry):
        strengths.append("Betterment Waiver (0%)")
    sp = str(getattr(entry, "special_perils", "") or "").strip()
    if sp and sp.lower() not in ("", "-", "—", "none", "not included"):
        strengths.append("Flood / Special Perils")
    return strengths


def _to_dec(val: Any, default: Decimal = _ZERO) -> Decimal:
    """Parse arbitrary numeric value cleanly into Decimal."""
    if val is None or val == "":
        return default
    if isinstance(val, Decimal):
        return val
    try:
        return Decimal(str(val).replace(",", "").strip())
    except (InvalidOperation, ValueError, TypeError):
        return default


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _fmt_rm(val: Decimal) -> str:
    return f"RM {_q2(val):,.2f}"


def _has_cover(v: Any) -> bool:
    s = str(v or "").strip().lower()
    return bool(s and s not in _NEGATIVE_MARKERS)


def _towing_score_and_label(entry: Any) -> tuple[int, str]:
    """Return comparable towing score and crisp human label for an entry."""
    tow = str(getattr(entry, "towing_km", "") or getattr(entry, "towing_limit", "") or "").strip()
    tow_l = tow.lower()
    if "unlimited" in tow_l:
        return (10000, "Unlimited towing")
    if not tow_l or "no towing" in tow_l or tow_l in _NEGATIVE_MARKERS:
        return (0, "no towing")
    m = re.search(r"(\d+)", tow_l.replace(",", ""))
    if not m:
        return (0, "no towing")
    num = int(m.group(1))
    if num <= 0:
        return (0, "no towing")
    if "rm" in tow_l:
        return (int(num * 0.5), f"RM {num} towing")
    return (num, f"{num} km towing")


def _join_items(items: Sequence[str]) -> str:
    cleaned = [str(x).strip() for x in items if str(x).strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} & {cleaned[1]}"
    return f"{', '.join(cleaned[:-1])} & {cleaned[-1]}"


def _group_liab_items(items: Sequence[str]) -> list[str]:
    """Collapse separate 'LLP' and 'LLOP' tokens into 'LLP & LLOP' while keeping order."""
    out: list[str] = []
    has_llp = "LLP" in items
    has_llop = "LLOP" in items
    added_pair = False
    for item in items:
        if item in ("LLP", "LLOP"):
            if has_llp and has_llop:
                if not added_pair:
                    out.append("LLP & LLOP")
                    added_pair = True
            else:
                out.append(item)
        else:
            out.append(item)
    return out


def _extract_extra_addons(raw: Any) -> set[str]:
    if not isinstance(raw, dict):
        return set()
    return {
        str(k).strip()
        for k, v in raw.items()
        if str(v).strip().lower() in ("yes", "true", "1", "included")
    }


def _extract_entry_profile(entry: Any) -> dict[str, Any]:
    """Normalize underwriting traits for a comparison entry (excluding Sum Insured)."""
    towing_score, towing_label = _towing_score_and_label(entry)
    excess = _q2(_to_dec(getattr(entry, "excess", 0)))
    raw_llp = getattr(entry, "llp", None)
    raw_llop = getattr(entry, "llop", None)
    llp = _has_cover(raw_llp) or (
        raw_llp is None and raw_llop is None and _has_cover(getattr(entry, "llp_llop", None))
    )
    llop = _has_cover(raw_llop) or (
        raw_llp is None and raw_llop is None and _has_cover(getattr(entry, "llp_llop", None))
    )
    return {
        "total_payable": _q2(_to_dec(getattr(entry, "total_payable", 0))),
        "motor_premium": _q2(_to_dec(getattr(entry, "motor_premium", 0))),
        "excess": excess,
        "zero_excess": excess <= _ZERO,
        "agreed_value": bool(getattr(entry, "agreed_value", False))
        or str(getattr(entry, "valuation_type", "")).strip().lower() == "agreed_value",
        "betterment_waiver": _has_betterment_waiver(entry),
        "towing_score": towing_score,
        "towing_label": towing_label,
        "special_perils": _has_cover(getattr(entry, "special_perils", None)),
        "windscreen": _q2(_to_dec(getattr(entry, "windscreen_sum_insured", 0))),
        "llp": llp,
        "llop": llop,
        "extra_addons": _extract_extra_addons(getattr(entry, "extra_addons", None)),
        "company_short": (str(getattr(entry, "company_name", "") or "Quote").split() or ["Quote"])[0],
    }


def _extract_prev_policy_profile(prev_policy: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize previous tenure policy traits for symmetric YoY diffing (excluding Sum Insured)."""
    if not isinstance(prev_policy, dict) or not prev_policy:
        return None
    prev_tot = _q2(_to_dec(prev_policy.get("total_payable")))
    prev_prem = _q2(_to_dec(prev_policy.get("insurance_premium") or prev_policy.get("motor_premium")))
    if prev_tot <= _ZERO and prev_prem <= _ZERO:
        return None
    perils_txt = str(prev_policy.get("perils") or "").lower()
    raw_llp = prev_policy.get("llp")
    raw_llop = prev_policy.get("llop")
    llp = _has_cover(raw_llp) or (
        raw_llp is None
        and raw_llop is None
        and (_has_cover(prev_policy.get("llp_llop")) or ("llp" in perils_txt))
    )
    llop = _has_cover(raw_llop) or ("llop" in perils_txt) or (
        raw_llp is None and raw_llop is None and _has_cover(prev_policy.get("llp_llop"))
    )
    return {
        "total_payable": prev_tot,
        "motor_premium": prev_prem,
        "special_perils": _has_cover(prev_policy.get("special_perils")) or ("special perils" in perils_txt),
        "windscreen": _q2(_to_dec(prev_policy.get("windscreen") or prev_policy.get("windscreen_sum_insured"))),
        "llp": llp,
        "llop": llop,
        "extra_addons": _extract_extra_addons(prev_policy.get("extra_addons")),
    }


def build_comparative_facts(
    entry: Any,
    all_visible: Sequence[Any],
    rank: int,
    prev_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute exception-based comparative facts across visible peers and the previous policy."""
    visible = [e for e in all_visible if _to_dec(getattr(e, "total_payable", 0)) > _ZERO]
    is_manual = getattr(entry, "manual_rank", None) is not None and int(getattr(entry, "manual_rank", 0)) > 0
    if not visible:
        return {"empty": True, "rank": int(rank or 1), "is_manual": is_manual}

    my_prof = _extract_entry_profile(entry)
    peer_profs = [_extract_entry_profile(e) for e in visible]
    other_profs = [_extract_entry_profile(e) for e in visible if e is not entry and getattr(e, "id", None) != getattr(entry, "id", object())]

    cheapest_idx = min(range(len(visible)), key=lambda i: peer_profs[i]["total_payable"])
    cheapest_prof = peer_profs[cheapest_idx]
    leader_idx = next((i for i, e in enumerate(visible) if int(getattr(e, "rank", 99) or 99) == 1), 0)
    leader_prof = peer_profs[leader_idx]

    my_price = my_prof["total_payable"]
    cheapest_price = cheapest_prof["total_payable"]
    leader_price = leader_prof["total_payable"]
    delta_vs_cheapest = _q2(my_price - cheapest_price)
    is_cheapest = delta_vs_cheapest <= Decimal("0.05")
    leader_is_cheapest = _q2(leader_price - cheapest_price) <= Decimal("0.05")

    peer_advantages: list[str] = []
    winning_edges_vs_cheapest: list[str] = []
    unique_advantages_vs_leader: list[str] = []
    peer_missing_perils: list[str] = []
    peer_gaps: list[str] = []

    if len(peer_profs) >= 2:
        all_zero_excess = all(p["zero_excess"] for p in peer_profs)
        all_agreed = all(p["agreed_value"] for p in peer_profs)
        all_betterment = all(p["betterment_waiver"] for p in peer_profs)
        towing_scores = [p["towing_score"] for p in peer_profs]
        all_same_towing = len(set(towing_scores)) <= 1

        if my_prof["zero_excess"] and not all_zero_excess:
            zero_cnt = sum(1 for p in peer_profs if p["zero_excess"])
            peer_advantages.append("only quote with RM 0 Excess" if zero_cnt == 1 else "RM 0 Excess")
        else:
            zero_cnt = 0
        if my_prof["agreed_value"] and not all_agreed:
            agreed_cnt = sum(1 for p in peer_profs if p["agreed_value"])
            peer_advantages.append("only quote with Agreed Value" if agreed_cnt == 1 else "Agreed Value")
        else:
            agreed_cnt = 0
        if my_prof["betterment_waiver"] and not all_betterment:
            peer_advantages.append("0% Betterment Waiver")
        if (
            not all_same_towing
            and my_prof["towing_score"] > min(towing_scores)
            and (my_prof["towing_score"] >= max(towing_scores) or my_prof["towing_score"] > cheapest_prof["towing_score"])
        ):
            peer_advantages.append(my_prof["towing_label"])

        # Edges vs cheapest (for Rank #1 Best Value)
        if not is_cheapest:
            if my_prof["towing_score"] > cheapest_prof["towing_score"]:
                winning_edges_vs_cheapest.append(my_prof["towing_label"])
            if my_prof["zero_excess"] and not cheapest_prof["zero_excess"]:
                winning_edges_vs_cheapest.append("RM 0 Excess")
            if my_prof["agreed_value"] and not cheapest_prof["agreed_value"]:
                winning_edges_vs_cheapest.append("Agreed Value")
            if my_prof["betterment_waiver"] and not cheapest_prof["betterment_waiver"]:
                winning_edges_vs_cheapest.append("0% Betterment Waiver")
            if my_prof["special_perils"] and not cheapest_prof["special_perils"]:
                winning_edges_vs_cheapest.append("Special Perils")
            if my_prof["windscreen"] > _ZERO and cheapest_prof["windscreen"] <= _ZERO:
                winning_edges_vs_cheapest.append("Windscreen")

        # Unique advantages vs Rank #1 leader (for Rank #2+)
        if my_prof["zero_excess"] and not leader_prof["zero_excess"] and not all_zero_excess:
            unique_advantages_vs_leader.append("only quote with RM 0 Excess" if zero_cnt == 1 else "RM 0 Excess")
        if my_prof["agreed_value"] and not leader_prof["agreed_value"] and not all_agreed:
            unique_advantages_vs_leader.append("only quote with Agreed Value" if agreed_cnt == 1 else "Agreed Value")
        if my_prof["betterment_waiver"] and not leader_prof["betterment_waiver"] and not all_betterment:
            unique_advantages_vs_leader.append("0% Betterment Waiver")
        if not all_same_towing and my_prof["towing_score"] > leader_prof["towing_score"]:
            unique_advantages_vs_leader.append(my_prof["towing_label"])
        if my_prof["special_perils"] and not leader_prof["special_perils"]:
            unique_advantages_vs_leader.append("Special Perils")
        if my_prof["windscreen"] > _ZERO and leader_prof["windscreen"] <= _ZERO:
            unique_advantages_vs_leader.append("Windscreen")

        # Missing perils that majority/all of other peers have
        if other_profs:
            n_others = len(other_profs)
            if not my_prof["special_perils"] and sum(1 for p in other_profs if p["special_perils"]) > n_others / 2:
                peer_missing_perils.append("Special Perils")
            if my_prof["windscreen"] <= _ZERO and sum(1 for p in other_profs if p["windscreen"] > _ZERO) > n_others / 2:
                peer_missing_perils.append("Windscreen")
            if not my_prof["llp"] and sum(1 for p in other_profs if p["llp"]) > n_others / 2:
                peer_missing_perils.append("LLP")
            if not my_prof["llop"] and sum(1 for p in other_profs if p["llop"]) > n_others / 2:
                peer_missing_perils.append("LLOP")
            peer_missing_perils = _group_liab_items(peer_missing_perils)

            if not my_prof["zero_excess"] and not all_zero_excess and any(p["zero_excess"] for p in other_profs):
                peer_gaps.append(f"carries RM {my_prof['excess']:,.0f} excess")
            if not my_prof["agreed_value"] and (
                leader_prof["agreed_value"] or sum(1 for p in other_profs if p["agreed_value"]) > n_others / 2
            ):
                peer_gaps.append("Market Value")
            if not all_same_towing and my_prof["towing_score"] < leader_prof["towing_score"]:
                peer_gaps.append("shorter towing")

    # Year-over-Year comparison vs previous policy
    prev_prof = _extract_prev_policy_profile(prev_policy)
    has_yoy = False
    yoy_direction: str | None = None
    yoy_abs_str: str | None = None
    yoy_added_perils: list[str] = []
    yoy_removed_perils: list[str] = []
    yoy_windscreen_change: str | None = None

    if prev_prof is not None:
        if prev_prof["total_payable"] > _ZERO and my_prof["total_payable"] > _ZERO:
            curr_ref, prev_ref = my_prof["total_payable"], prev_prof["total_payable"]
        elif prev_prof["motor_premium"] > _ZERO and my_prof["motor_premium"] > _ZERO:
            curr_ref, prev_ref = my_prof["motor_premium"], prev_prof["motor_premium"]
        else:
            curr_ref, prev_ref = _ZERO, _ZERO

        if prev_ref > _ZERO and curr_ref > _ZERO:
            has_yoy = True
            yoy_delta = _q2(curr_ref - prev_ref)
            yoy_abs_str = f"{abs(yoy_delta):,.2f}"
            if yoy_delta <= Decimal("-0.50"):
                yoy_direction = "cheaper"
            elif yoy_delta >= Decimal("0.50"):
                yoy_direction = "more"
            else:
                yoy_direction = "same"

            # Symmetric peril diff
            if my_prof["special_perils"] and not prev_prof["special_perils"]:
                yoy_added_perils.append("Special Perils")
            elif prev_prof["special_perils"] and not my_prof["special_perils"]:
                yoy_removed_perils.append("Special Perils")

            curr_ws, prev_ws = my_prof["windscreen"], prev_prof["windscreen"]
            if curr_ws > _ZERO and prev_ws <= _ZERO:
                yoy_added_perils.append(f"Windscreen (RM {curr_ws:,.0f})")
            elif curr_ws <= _ZERO and prev_ws > _ZERO:
                yoy_removed_perils.append("Windscreen")
            elif curr_ws > _ZERO and prev_ws > _ZERO and abs(curr_ws - prev_ws) >= Decimal("100.00"):
                yoy_windscreen_change = "higher Windscreen" if curr_ws > prev_ws else "lower Windscreen"

            if my_prof["llp"] and not prev_prof["llp"]:
                yoy_added_perils.append("LLP")
            elif prev_prof["llp"] and not my_prof["llp"]:
                yoy_removed_perils.append("LLP")

            if my_prof["llop"] and not prev_prof["llop"]:
                yoy_added_perils.append("LLOP")
            elif prev_prof["llop"] and not my_prof["llop"]:
                yoy_removed_perils.append("LLOP")

            for k in sorted(my_prof["extra_addons"] - prev_prof["extra_addons"])[:2]:
                yoy_added_perils.append(k.replace("_", " ").title())
            for k in sorted(prev_prof["extra_addons"] - my_prof["extra_addons"])[:2]:
                yoy_removed_perils.append(k.replace("_", " ").title())

            yoy_added_perils = _group_liab_items(yoy_added_perils)
            yoy_removed_perils = _group_liab_items(yoy_removed_perils)

    # Cross-deduplicate between YoY perils and Peer alerts
    removed_norm = {x.lower() for x in yoy_removed_perils}
    if "llp & llop" in removed_norm:
        removed_norm.update({"llp", "llop"})
    peer_missing_perils = [
        p
        for p in peer_missing_perils
        if p.lower() not in removed_norm
        and not (p.lower() == "llp & llop" and ("llp" in removed_norm or "llop" in removed_norm))
    ]
    added_norm = " ".join(yoy_added_perils).lower()
    peer_advantages = [
        a
        for a in peer_advantages
        if not (a == "Special Perils" and "special perils" in added_norm)
        and not (a == "Windscreen" and "windscreen" in added_norm)
    ]

    return {
        "empty": False,
        "rank": int(rank or 1),
        "is_manual": is_manual,
        "my_price": f"{my_price:,.2f}",
        "delta_vs_cheapest": f"{delta_vs_cheapest:,.2f}",
        "is_cheapest": is_cheapest,
        "leader_is_cheapest": leader_is_cheapest,
        "cheapest_name": cheapest_prof["company_short"],
        "leader_name": leader_prof["company_short"],
        "has_yoy": has_yoy,
        "yoy_direction": yoy_direction,
        "yoy_abs": yoy_abs_str,
        "yoy_added_perils": yoy_added_perils,
        "yoy_removed_perils": yoy_removed_perils,
        "yoy_windscreen_change": yoy_windscreen_change,
        "peer_advantages": peer_advantages,
        "winning_edges_vs_cheapest": winning_edges_vs_cheapest,
        "unique_advantages_vs_leader": unique_advantages_vs_leader,
        "peer_missing_perils": peer_missing_perils,
        "peer_gaps": peer_gaps,
    }


def compute_comparative_fingerprint(facts: dict[str, Any]) -> str:
    """Compute deterministic cache fingerprint for structured comparative facts."""
    return hashlib.sha256(
        json.dumps(facts, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]


def _format_yoy_price_phrase(facts: dict[str, Any], capitalize: bool = False) -> str:
    direction = facts.get("yoy_direction")
    amt = facts.get("yoy_abs") or "0.00"
    if direction == "cheaper":
        phrase = f"RM {amt} cheaper than last year"
    elif direction == "more":
        phrase = f"RM {amt} more than last year"
    else:
        phrase = "same price as last year"
    return phrase[0].upper() + phrase[1:] if capitalize and phrase[0].islower() else phrase


def _format_yoy_peril_clause(facts: dict[str, Any]) -> str:
    added = list(facts.get("yoy_added_perils") or [])
    removed = list(facts.get("yoy_removed_perils") or [])
    ws_change = facts.get("yoy_windscreen_change")
    direction = facts.get("yoy_direction")

    if added and removed:
        return f"includes {_join_items(added[:2])}, without last year's {_join_items(removed[:2])}"
    if removed:
        prefix = "but excludes last year's" if direction == "cheaper" else "without last year's"
        return f"{prefix} {_join_items(removed[:2])}"
    if added:
        if direction == "more":
            return f"with {_join_items(added[:2])} added"
        return f"includes {_join_items(added[:2])}"
    if ws_change:
        return str(ws_change)
    return ""


def format_comparative_explanation(facts: dict[str, Any]) -> str:
    """Render structured comparative facts into one crisp, easy-to-read English sentence."""
    if facts.get("empty"):
        return "Standard comparison option."

    rank = int(facts.get("rank") or 1)
    is_manual = bool(facts.get("is_manual"))
    is_cheapest = bool(facts.get("is_cheapest"))
    has_yoy = bool(facts.get("has_yoy"))

    if is_manual:
        header = f"Manual Rank #{rank}:"
    elif rank == 1 and is_cheapest:
        header = "Ranked #1 (Best Overall):"
    elif rank == 1:
        header = "Ranked #1 (Best Value):"
    else:
        header = f"Ranked #{rank}:"

    yoy_peril = _format_yoy_peril_clause(facts) if has_yoy else ""
    peer_adv = list(facts.get("peer_advantages") or [])
    peer_missing = list(facts.get("peer_missing_perils") or [])
    peer_gaps = list(facts.get("peer_gaps") or [])

    # 1. Rank #1 Best Overall (or Manual Rank when cheapest)
    if (rank == 1 and is_cheapest) or (is_manual and is_cheapest):
        if has_yoy:
            yoy_head = _format_yoy_price_phrase(facts, capitalize=True)
            tail_parts: list[str] = []
            if yoy_peril:
                tail_parts.append(yoy_peril)
            if peer_missing:
                tail_parts.append(f"missing {_join_items(peer_missing[:2])} included in other quotes")
            elif peer_adv:
                tail_parts.extend(peer_adv[:2])
            elif peer_gaps and not yoy_peril:
                tail_parts.append(peer_gaps[0])

            if not tail_parts:
                return f"{header} {yoy_head} on matching coverage."
            return f"{header} {yoy_head}, {', '.join(tail_parts[:2])}."

        # No previous policy
        if peer_adv:
            return f"{header} Lowest price, {', '.join(peer_adv[:2])}."
        if peer_missing:
            return f"{header} Lowest price, though missing {_join_items(peer_missing[:2])} included in other quotes."
        if peer_gaps:
            return f"{header} Lowest price, though {peer_gaps[0]}."
        return f"{header} Lowest price at RM {facts['my_price']}."

    # 2. Rank #1 Best Value (not cheapest)
    if rank == 1 and not is_cheapest:
        edges = list(facts.get("winning_edges_vs_cheapest") or []) or peer_adv or ["stronger coverage"]
        edge_str = _join_items(edges[:2])
        if has_yoy:
            yoy_head = _format_yoy_price_phrase(facts, capitalize=True)
            peril_tail = f", {yoy_peril}" if yoy_peril else ""
            return f"{header} {yoy_head}; +RM {facts['delta_vs_cheapest']} vs {facts['cheapest_name']} for {edge_str}{peril_tail}."
        return f"{header} +RM {facts['delta_vs_cheapest']} vs {facts['cheapest_name']} for {edge_str}."

    # 3. Rank #2+ (cheapest quote, beaten by Best Value #1)
    if is_cheapest:
        missing_as_gaps = [f"no {p}" for p in peer_missing]
        gaps = (missing_as_gaps + peer_gaps)[:2] or ["narrower coverage"]
        gap_str = _join_items(gaps)
        if has_yoy:
            yoy_lower = _format_yoy_price_phrase(facts, capitalize=False)
            peril_tail = f", {yoy_peril}" if yoy_peril else ""
            return f"{header} Lowest price ({yoy_lower}), behind {facts['leader_name']} due to {gap_str}{peril_tail}."
        return f"{header} Lowest price, behind {facts['leader_name']} due to {gap_str}."

    # 4. Rank #2+ (higher than cheapest) or Manual Rank not cheapest
    peer_ref = "#1" if facts.get("leader_is_cheapest") else "lowest"
    yoy_paren = f" ({_format_yoy_price_phrase(facts, capitalize=False)})" if has_yoy else ""
    base = f"{header} +RM {facts['delta_vs_cheapest']} vs {peer_ref}{yoy_paren}"

    unique_adv = list(facts.get("unique_advantages_vs_leader") or [])
    notes: list[str] = []
    if yoy_peril:
        notes.append(yoy_peril)
    if unique_adv:
        notes.extend(unique_adv[:2])
    elif peer_missing:
        notes.append(f"missing {_join_items(peer_missing[:2])} included in other quotes")
    elif peer_gaps and not yoy_peril:
        notes.append(peer_gaps[0])

    if notes:
        return f"{base}, {', '.join(notes[:2])}."
    return f"{base}."


def build_underwriter_ranking_explanation(
    entry: Any,
    all_visible: Sequence[Any],
    rank: int,
    prev_policy: dict[str, Any] | None = None,
) -> str:
    """Generate a concise comparative explanation covering peer differences and YoY change vs previous policy."""
    facts = build_comparative_facts(entry, all_visible, rank, prev_policy=prev_policy)
    return format_comparative_explanation(facts)


def evaluate_logical_value_rerank(
    entries: list[Any],
    prev_policy: dict[str, Any] | None = None,
) -> list[Any]:
    """ logically rerank visible entries by weighing minor price deltas (<= RM 65) against tangible protection advantages."""
    visible = [e for e in entries if not getattr(e, "is_hidden", False)]
    hidden = [e for e in entries if getattr(e, "is_hidden", False)]
    if not visible:
        return entries

    manual = [e for e in visible if getattr(e, "manual_rank", None) is not None and int(e.manual_rank) > 0]
    auto = [e for e in visible if not (getattr(e, "manual_rank", None) is not None and int(e.manual_rank) > 0)]

    def risk_adjusted_score(e: Any) -> tuple[float, float]:
        price = float(getattr(e, "total_payable", 0) or 0)
        if price <= 0:
            return (float("inf"), float("inf"))
        bonus = 0.0
        if bool(getattr(e, "agreed_value", False)) or str(getattr(e, "valuation_type", "")).lower() == "agreed_value":
            bonus += 25.0
        tow_l = str(getattr(e, "towing_km", "") or getattr(e, "towing_limit", "") or "").lower()
        if "unlimited" in tow_l:
            bonus += 35.0
        elif "365" in tow_l or "500" in tow_l:
            bonus += 25.0
        exc = float(getattr(e, "excess", 0) or 0)
        if exc > 0:
            bonus -= min(exc * 0.10, 50.0)
        if _has_betterment_waiver(e):
            bonus += 20.0
        sp = str(getattr(e, "special_perils", "") or "").strip().lower()
        if sp and sp not in ("", "-", "—", "none", "not included"):
            bonus += 20.0
        return (price - bonus, price)

    auto_sorted = sorted(auto, key=risk_adjusted_score)
    auto_sorted = apply_towing_advantage_rule(auto_sorted)

    used_ranks: set[int] = {int(e.manual_rank) for e in manual if e.manual_rank is not None}
    for e in manual:
        e.rank = int(e.manual_rank)

    curr = 1
    for e in auto_sorted:
        while curr in used_ranks:
            curr += 1
        e.rank = curr
        used_ranks.add(curr)
        curr += 1

    base_hidden = max(used_ranks, default=0) + 1
    for idx, e in enumerate(hidden):
        e.rank = base_hidden + idx

    all_sorted = sorted(entries, key=lambda x: getattr(x, "rank", 999) or 999)
    visible_sorted = [e for e in all_sorted if not getattr(e, "is_hidden", False)]
    for e in visible_sorted:
        reason = build_underwriter_ranking_explanation(e, visible_sorted, int(e.rank or 1), prev_policy=prev_policy)
        e.notes = reason

    return all_sorted

