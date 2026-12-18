"""Universal single/multi-quote cross-ledger blueprint renderer for WhatsApp teasers."""

from __future__ import annotations

import re
from typing import Any

from app.domain.motor.money import ZERO
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    _TOKEN_RE,
    _fmt_rm,
    normalize_teaser_options,
)

_ENTRY_LEVEL_TOKENS: frozenset[str] = frozenset(
    {
        "display_company_name",
        "company_name",
        "final_payable",
        "total_payable",
        "net_total_payable",
        "sum_insured",
        "motor_premium",
        "net_motor_premium",
        "discount_line",
        "discount_amount",
        "discount_pct",
        "perils_line",
        "perils_summary",
        "specs_line",
        "towing_limit",
        "betterment",
        "excess",
        "valuation_type",
        "coverage_type",
        "roadtax_included_tag",
        "no_perils_motor_premium",
        "no_perils_total_payable",
        "no_perils_line",
        "rec_tag",
        "entry_prefix",
        "index",
    }
)

_EMOJI_STRIP_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "]+",
    flags=re.UNICODE,
)


def strip_teaser_emojis(text: str) -> str:
    """Remove decorative Unicode emojis while preserving stars/symbols and line layout."""
    cleaned_lines: list[str] = []
    for ln in (text or "").splitlines():
        no_emoji = _EMOJI_STRIP_RE.sub("", ln)
        no_emoji = re.sub(r" {2,}", " ", no_emoji.lstrip()) if ln and not ln[0].isspace() else re.sub(r" {2,}", " ", no_emoji.rstrip())
        cleaned_lines.append(no_emoji.rstrip())
    return "\n".join(cleaned_lines).strip()


def _entry_token_map(
    e: dict[str, Any],
    opts: dict[str, Any],
    single: bool,
    fact_pack: dict[str, Any] | None = None,
) -> dict[str, str]:
    from app.services.marketing_comparison import whatsapp_teaser_renderer as _renderer

    lang = opts["language"]
    show_disc = opts["discount_mode"] == "show_savings"
    rec_tag = " ★ (RECOMMENDED)" if (e["is_recommended"] and not single) else ""
    disc_line = (
        f"Motor Discount ({e['discount_pct_str']}%): - {_fmt_rm(e['discount_amount'])}"
        if (e["has_discount"] and show_disc and e["discount_pct"] > ZERO)
        else f"Motor Discount: - {_fmt_rm(e['discount_amount'])}"
        if (e["has_discount"] and show_disc)
        else ""
    )
    perils_str = ", ".join(e["perils"])
    perils_line = f"Add-ons: {perils_str}" if (opts.get("include_perils", True) and perils_str) else ""
    specs_line = (
        f"Towing: {e['towing_limit']} | Betterment: {e['betterment']} | Excess: {_fmt_rm(e['excess'])}"
        if opts.get("include_specs", True)
        else ""
    )
    eff_motor = _fmt_rm(e["net_motor_premium"]) if (e["has_discount"] and not show_disc) else _fmt_rm(e["motor_premium"])
    rt_tag = _renderer._roadtax_included_tag(fact_pack, lang, opts)

    has_np = bool(opts.get("include_no_perils") and e.get("has_no_perils_option"))
    np_motor_str = ""
    np_total_str = ""
    np_line = ""
    if has_np:
        has_np_disc = bool(e.get("has_discount") and (e.get("no_perils_discount_amount") or ZERO) > ZERO)
        eff_np_motor = e["no_perils_net_motor_premium"] if has_np_disc else e["no_perils_motor_premium"]
        np_motor_str = _fmt_rm(eff_np_motor)
        np_total_str = _fmt_rm(e["no_perils_final_payable"])
        fixed = (fact_pack or {}).get("fixed_costs_total") or ZERO
        rt_phrase = _renderer._roadtax_included_phrase(fact_pack, lang, opts)
        if fixed > ZERO and rt_phrase:
            np_line = f"Motor Insurance (Without Add-ons / Perils): *{np_motor_str}* (*Total {np_total_str}* — {rt_phrase})"
        elif fixed > ZERO:
            np_line = f"Motor Insurance (Without Add-ons / Perils): *{np_motor_str}* (*Total {np_total_str}*)"
        else:
            np_line = f"Motor Insurance (Without Add-ons / Perils): *{np_motor_str}*"

    return {
        "index": str(e["index"]),
        "entry_prefix": "" if single else f"{e['index']}. ",
        "company_name": e["company_name"],
        "display_company_name": e["display_company_name"],
        "rec_tag": rec_tag,
        "sum_insured": _fmt_rm(e["sum_insured"]),
        "valuation_type": e["valuation_type"],
        "coverage_type": e["coverage_type"],
        "motor_premium": eff_motor,
        "net_motor_premium": _fmt_rm(e["net_motor_premium"]),
        "total_payable": _fmt_rm(e["total_payable"]),
        "net_total_payable": _fmt_rm(e["net_total_payable"]),
        "final_payable": _fmt_rm(e["final_payable"]),
        "discount_amount": _fmt_rm(e["discount_amount"]) if (e["has_discount"] and show_disc) else "",
        "discount_pct": f"{e['discount_pct_str']}%" if (e["discount_pct"] > ZERO and show_disc) else "",
        "discount_line": disc_line,
        "towing_limit": e["towing_limit"],
        "betterment": e["betterment"],
        "excess": _fmt_rm(e["excess"]),
        "perils_summary": perils_str if opts.get("include_perils", True) else "",
        "perils_line": perils_line,
        "specs_line": specs_line,
        "roadtax_included_tag": rt_tag,
        "no_perils_motor_premium": np_motor_str,
        "no_perils_total_payable": np_total_str,
        "no_perils_line": np_line,
    }


def _substitute_tokens(template_str: str, token_map: dict[str, str]) -> str:
    """Safely substitute whitelisted `{{token}}` placeholders and prune orphaned blank token lines."""
    out_lines: list[str] = []
    for raw_line in (template_str or "").splitlines():
        tokens_in_line = _TOKEN_RE.findall(raw_line)
        if not tokens_in_line:
            out_lines.append(raw_line)
            continue

        resolved = _TOKEN_RE.sub(lambda m: token_map.get(m.group(1), ""), raw_line)
        all_empty = all(not token_map.get(t, "").strip() for t in tokens_in_line)
        stripped_text = re.sub(r"[•\-\*\|:\s]+", "", resolved)
        if all_empty or not stripped_text:
            continue
        out_lines.append(resolved.rstrip())

    text = "\n".join(out_lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _adapt_entry_block_for_single(entry_block_body: str) -> str:
    """Strip multi-quote index numbering from a legacy entry block when rendering 1 quote."""
    lines = entry_block_body.splitlines()
    if not lines:
        return entry_block_body
    # Replace leading `*{{index}}. ` -> `*` or `{{index}}. ` -> `` on the first line
    lines[0] = re.sub(r"^(\s*\*?)\{\{index\}\}\.\s*", r"\1", lines[0])
    return "\n".join(lines)


def _adapt_single_template_header(header_line: str, single: bool) -> str:
    """Keep single vs multi terminology accurate when reusing a template across modes."""
    if single:
        out = re.sub(r"\bRenewal Comparison\b", "Renewal Quotation", header_line, flags=re.IGNORECASE)
        out = re.sub(r"\bInsurance Renewal Comparison\b", "Insurance Renewal Quotation", out, flags=re.IGNORECASE)
        out = re.sub(r"\bUNDERWRITER COMPARISON\b", "QUOTATION SUMMARY", out)
        return out
    out = re.sub(r"\bRenewal Quotation\b", "Renewal Comparison", header_line, flags=re.IGNORECASE)
    out = re.sub(r"\bInsurance Renewal Quotation\b", "Insurance Renewal Comparison", out, flags=re.IGNORECASE)
    return out


def _expand_legacy_single_template_for_multi(
    template_body: str,
    entries: list[dict[str, Any]],
    opts: dict[str, Any],
    fallback_entries_block: str,
    fact_pack: dict[str, Any] | None = None,
) -> str:
    """Expand a saved single-quote template (without {{entries_block}}) to render ALL selected quotes."""
    lines = (template_body or "").splitlines()
    entry_line_indices = [
        idx
        for idx, ln in enumerate(lines)
        if any(tok in _ENTRY_LEVEL_TOKENS for tok in _TOKEN_RE.findall(ln))
    ]
    if not entry_line_indices:
        # No entry tokens present in template_body; insert entries_block before trailing CTA/empty lines
        if "{{cta_line}}" in template_body:
            return template_body.replace("{{cta_line}}", f"{fallback_entries_block}\n\n{{{{cta_line}}}}", 1)
        return f"{template_body.strip()}\n\n{fallback_entries_block}".strip()

    first_idx = entry_line_indices[0]
    last_idx = entry_line_indices[-1]
    header_part = "\n".join(lines[:first_idx]).strip()
    span_lines = lines[first_idx : last_idx + 1]
    footer_part = "\n".join(lines[last_idx + 1 :]).strip()

    span_text = "\n".join(span_lines)
    has_prefix = "{{index}}" in span_text or "{{entry_prefix}}" in span_text
    rendered_spans: list[str] = []
    for e in entries:
        emap = _entry_token_map(e, opts, single=False, fact_pack=fact_pack)
        block = _substitute_tokens(span_text, emap)
        if not block:
            continue
        if not has_prefix:
            block_lines = block.splitlines()
            # Prepend clean numeric prefix on the first line containing insurer or price
            target_i = next(
                (i for i, bl in enumerate(block_lines) if e["display_company_name"] in bl or e["company_name"] in bl),
                0,
            )
            block_lines[target_i] = f"*{e['index']}.* {block_lines[target_i].lstrip()}"
            block = "\n".join(block_lines)
        rendered_spans.append(block)

    expanded_block = "\n\n".join(rendered_spans)
    pieces = [p for p in (header_part, expanded_block, footer_part) if p]
    return "\n\n".join(pieces)


def _inject_separate_no_perils_section(eff_body: str, np_section: str) -> str:
    """Insert {{no_perils_section}} cleanly as a separate block after main options, before footer/CTA."""
    if not np_section:
        return eff_body
    for marker in ("{{recommended_summary}}", "{{cta_line}}"):
        if marker in eff_body:
            return eff_body.replace(marker, f"{{{{no_perils_section}}}}\n\n{marker}", 1)
    if "{{entries_block}}" in eff_body:
        return eff_body.replace("{{entries_block}}", "{{entries_block}}\n\n{{no_perils_section}}", 1)
    return f"{eff_body.rstrip()}\n\n{{{{no_perils_section}}}}"


def render_blueprint(
    template_body: str,
    entry_block_body: str,
    fact_pack: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> str:
    """Render a saved cross-ledger template cleanly for BOTH single & multi quotations."""
    from app.services.marketing_comparison import whatsapp_teaser_renderer as _renderer

    opts = normalize_teaser_options(options)
    entries = fact_pack["entries"]
    if not entries:
        return "No active quotations selected."
    single = fact_pack["quote_mode"] == "single"

    rendered_blocks: list[str] = []
    eff_entry_block = entry_block_body.strip()
    if eff_entry_block and single:
        eff_entry_block = _adapt_entry_block_for_single(eff_entry_block)

    for e in entries:
        emap = _entry_token_map(e, opts, single=single, fact_pack=fact_pack)
        if eff_entry_block:
            rendered_blocks.append(_substitute_tokens(eff_entry_block, emap))
        else:
            rendered_blocks.append("\n".join(_renderer._format_entry_executive(e, opts, single=single, fact_pack=fact_pack)))

    entries_block = "\n\n".join(b for b in rendered_blocks if b.strip())
    no_perils_section = _renderer._build_no_perils_section(fact_pack, opts)
    cc_suffix = f" ({fact_pack['engine_cc']})" if fact_pack["engine_cc"] else ""

    eff_body = template_body or ""
    if not single and "{{entries_block}}" not in eff_body:
        eff_body = _expand_legacy_single_template_for_multi(eff_body, entries, opts, entries_block, fact_pack=fact_pack)
    elif single:
        body_lines = eff_body.splitlines()
        if body_lines:
            body_lines[0] = _adapt_single_template_header(body_lines[0], single=True)
            eff_body = "\n".join(body_lines)
    else:
        body_lines = eff_body.splitlines()
        if body_lines:
            body_lines[0] = _adapt_single_template_header(body_lines[0], single=False)
            eff_body = "\n".join(body_lines)

    has_explicit_np = any(
        tok in eff_body or tok in eff_entry_block
        for tok in ("{{no_perils_section}}", "{{no_perils_line}}", "{{no_perils_motor_premium}}")
    )
    if opts.get("include_no_perils") and no_perils_section and not has_explicit_np:
        eff_body = _inject_separate_no_perils_section(eff_body, no_perils_section)

    root_tokens: dict[str, str] = {
        "customer_name": fact_pack["customer_name"],
        "plate": fact_pack["plate"],
        "vehicle_model": fact_pack["vehicle_model"],
        "engine_cc": fact_pack["engine_cc"],
        "vehicle_line": f"{fact_pack['vehicle_model']}{cc_suffix}",
        "period": fact_pack["period"],
        "ncd": fact_pack["ncd_str"],
        "roadtax_runner_total": _fmt_rm(fact_pack["fixed_costs_total"]) if fact_pack["fixed_costs_total"] > ZERO else "",
        "roadtax_amount": _fmt_rm(fact_pack["road_tax"]) if fact_pack["road_tax"] > ZERO else "",
        "runner_fee_amount": _fmt_rm(fact_pack["runner_fee"]) if fact_pack["runner_fee"] > ZERO else "",
        "roadtax_line": _renderer._build_roadtax_line(fact_pack, opts),
        "yoy_line": _renderer._build_yoy_line(fact_pack, opts),
        "no_perils_section": no_perils_section,
        "quote_count": str(fact_pack["quote_count"]),
        "header_title": _renderer._build_header_title(fact_pack, opts),
        "entries_block": entries_block,
        "recommended_summary": _renderer._build_recommended_footer(fact_pack, opts),
        "cta_line": _renderer._build_cta_line(fact_pack, opts),
    }
    root_tokens.update(_entry_token_map(entries[0], opts, single=single, fact_pack=fact_pack))
    out = _substitute_tokens(eff_body, root_tokens)
    if opts["emoji_level"] == "none":
        return strip_teaser_emojis(out)
    return out
