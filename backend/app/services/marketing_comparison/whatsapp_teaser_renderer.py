"""Deterministic built-in and cross-ledger blueprint renderer for WhatsApp teasers."""

from __future__ import annotations

import re
from typing import Any

from app.domain.motor.money import ZERO
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    _TOKEN_RE,
    _fmt_rm,
    normalize_teaser_options,
)


def _emoji(opts: dict[str, Any], clean_e: str, exp_e: str | None = None) -> str:
    lvl = opts["emoji_level"]
    if lvl == "none":
        return ""
    if lvl == "expressive" and exp_e:
        return f"{exp_e} "
    return f"{clean_e} "


def _build_roadtax_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    mode = opts["roadtax_mode"]
    if mode == "hide":
        return ""
    fixed = fact_pack["fixed_costs_total"]
    rt = fact_pack["road_tax"]
    rf = fact_pack["runner_fee"]
    if mode == "auto" and fixed <= ZERO:
        return ""

    lang = opts["language"]
    prefix = _emoji(opts, "🛣️")
    if mode == "split" and (rt > ZERO or rf > ZERO):
        parts: list[str] = []
        if rt > ZERO:
            lbl_rt = "Cukai Jalan" if lang == "bm" else "路税" if lang == "zh" else "Roadtax"
            parts.append(f"{lbl_rt}: {_fmt_rm(rt)}")
        if rf > ZERO:
            lbl_rf = "Servis Runner" if lang == "bm" else "代办费" if lang == "zh" else "Runner Fee"
            parts.append(f"{lbl_rf}: {_fmt_rm(rf)}")
        return f"{prefix}{' | '.join(parts)}" if parts else ""

    if lang == "bm":
        return f"{prefix}Cukai Jalan & Servis Runner: {_fmt_rm(fixed)}"
    if lang == "zh":
        return f"{prefix}路税与代办费: {_fmt_rm(fixed)}"
    if opts["format"] == "executive_points" and lang == "en" and opts["audience"] == "client":
        return f"{prefix}Roadtax and Runner fee : {_fmt_rm(fixed)}"
    return f"{prefix}Roadtax & Runner Fee: {_fmt_rm(fixed)}"


def _build_yoy_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    if not opts.get("include_yoy") or fact_pack["prev_total_payable"] <= ZERO:
        return ""
    prev_tot = _fmt_rm(fact_pack["prev_total_payable"])
    prev_ins = fact_pack["prev_insurer"]
    ins_suffix = f" ({prev_ins})" if prev_ins else ""
    diff = fact_pack["yoy_savings_abs"]
    direction = fact_pack["yoy_direction"]
    lang = opts["language"]
    prefix = _emoji(opts, "📉" if direction == "lower" else "📊")

    if lang == "bm":
        if direction == "lower" and diff > ZERO:
            return f"{prefix}Tahun lepas{ins_suffix}: {prev_tot} (Jimat {_fmt_rm(diff)} tahun ini)"
        return f"{prefix}Tahun lepas{ins_suffix}: {prev_tot}"
    if lang == "zh":
        if direction == "lower" and diff > ZERO:
            return f"{prefix}去年保费{ins_suffix}: {prev_tot} (今年节省 {_fmt_rm(diff)})"
        return f"{prefix}去年保费{ins_suffix}: {prev_tot}"
    if direction == "lower" and diff > ZERO:
        return f"{prefix}Last year{ins_suffix}: {prev_tot} (Save {_fmt_rm(diff)} this renewal)"
    return f"{prefix}Last year{ins_suffix}: {prev_tot}"


def _build_cta_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    cta = opts["cta_mode"]
    if cta == "none":
        return ""
    lang = opts["language"]
    aud = opts["audience"]
    single = fact_pack["quote_mode"] == "single"
    prefix = _emoji(opts, "💡", "✨")

    if cta == "pdf_attached":
        if lang == "bm":
            return f"{prefix}*Sebut harga rasmi PDF dilampirkan untuk rujukan anda. Sila maklumkan jika ingin teruskan.*"
        if lang == "zh":
            return f"{prefix}*官方报价单 PDF 已附上供您参考，确认后请回复我们即可安排出单。*"
        if lang == "manglish":
            return f"{prefix}Official quotation PDF attached below ya. Let me know once ready to proceed!"
        return f"{prefix}*Official Risk-Locker quotation PDF is attached for your review. Let us know once you're ready to proceed!*"

    if cta == "ready_confirm":
        if lang == "bm":
            return f"{prefix}*Balas SAHKAN beserta pilihan insurans anda untuk kami proses pengeluaran polisi.*"
        if lang == "zh":
            return f"{prefix}*请回复确认您的首选保险公司，我们将立即为您安排出单及付款详情。*"
        if lang == "manglish":
            return f"{prefix}Reply CONFIRM with your preferred insurer & we'll process your covernote right away!"
        return f"{prefix}*Reply CONFIRM with your preferred option and we'll proceed with issuance right away.*"

    if aud == "subagent":
        return f"{prefix}Let us know which option to lock in & issue."
    if lang == "bm":
        if single:
            return f"{prefix}*Sila maklumkan jika anda ingin meneruskan sebut harga rasmi Risk-Locker ini.*"
        return f"{prefix}*Sila maklumkan syarikat insurans pilihan anda untuk kami keluarkan sebut harga rasmi Risk-Locker!*"
    if lang == "zh":
        if single:
            return f"{prefix}*如同意此方案，请通知我们为您签发正式 Risk-Locker 报价单。*"
        return f"{prefix}*请告知您心仪的保险公司，我们将为您签发正式 Risk-Locker 报价单！*"
    if lang == "manglish":
        if single:
            return f"{prefix}Let me know if okay with this quote, we can issue the official Risk-Locker quotation anytime!"
        return f"{prefix}Let me know which insurer you prefer ya, so we can issue your official Risk-Locker quotation!"
    if single:
        return f"{prefix}*Please let us know if you would like to proceed with this official Risk-Locker quotation!*"
    return f"{prefix}*Please let us know your preferred insurer so we can issue your official Risk-Locker quotation!*"


def _build_recommended_footer(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    if not opts.get("include_recommendation", True) or fact_pack["quote_mode"] == "single":
        return ""
    rec_winners = fact_pack["recommended_entries"]
    if not rec_winners:
        return ""
    lang = opts["language"]
    prefix = _emoji(opts, "🏆", "🏆✨")
    show_disc = opts["discount_mode"] == "show_savings"

    if len(rec_winners) == 1:
        w = rec_winners[0]
        amt = _fmt_rm(w["final_payable"])
        lbl = f"Net: {amt}" if (w["has_discount"] and show_disc) else f"Total: {amt}" if show_disc else amt
        if lang == "bm":
            return f"{prefix}*Pilihan Disyorkan:* {w['display_company_name']} ({lbl})"
        if lang == "zh":
            return f"{prefix}*推荐方案:* {w['display_company_name']} ({lbl})"
        return f"{prefix}*Recommended Choice:* {w['display_company_name']} ({lbl})"

    items = [
        f"{w['display_company_name']} (Net {_fmt_rm(w['final_payable'])})"
        if (w["has_discount"] and show_disc)
        else f"{w['display_company_name']} ({_fmt_rm(w['final_payable'])})"
        for w in rec_winners
    ]
    if lang == "bm":
        return f"{prefix}*Pilihan Disenarai Pendek ({len(rec_winners)}):* {', '.join(items)}"
    if lang == "zh":
        return f"{prefix}*精选推荐 ({len(rec_winners)}):* {', '.join(items)}"
    return f"{prefix}*Shortlisted Options ({len(rec_winners)}):* {', '.join(items)}"


def _entry_sum_insured_text(e: dict[str, Any]) -> str:
    if e["valuation_type"] == "Not Applicable" and e["sum_insured"] <= ZERO:
        return f"{e['coverage_type']}"
    return f"{_fmt_rm(e['sum_insured'])} ({e['valuation_type']})"


def _format_entry_executive(e: dict[str, Any], opts: dict[str, Any], single: bool) -> list[str]:
    lang = opts["language"]
    show_disc = opts["discount_mode"] == "show_savings"
    rec_tag = " ★ (RECOMMENDED)" if (e["is_recommended"] and not single) else ""
    header = f"*{e['display_company_name']}*" if single else f"*{e['index']}. {e['display_company_name']}{rec_tag}*"

    if lang == "bm":
        si_lbl, motor_lbl, tot_lbl, disc_lbl, net_lbl, tow_lbl, bet_lbl, exc_lbl, peril_lbl = (
            "Jumlah Diinsuranskan", "Insurans Motor", "Jumlah Perlu Dibayar",
            "Diskaun Motor", "JUMLAH BERSIH", "Towing", "Pengecualian Betterment", "Ekses", "Perlindungan Tambahan"
        )
    elif lang == "zh":
        si_lbl, motor_lbl, tot_lbl, disc_lbl, net_lbl, tow_lbl, bet_lbl, exc_lbl, peril_lbl = (
            "保额", "车险保费", "应付总额",
            "车险折扣", "净应付总额", "拖车服务", "免折旧费 (Betterment)", "自付额 (Excess)", "附加保障"
        )
    else:
        si_lbl, motor_lbl, tot_lbl, disc_lbl, net_lbl, tow_lbl, bet_lbl, exc_lbl, peril_lbl = (
            "Sum Insured", "Motor Insurance", "Total Payable",
            "Motor Discount", "NET TOTAL PAYABLE", "Towing", "Betterment Waiver", "Excess", "Add-ons"
        )

    lines = [header]
    if not (e["valuation_type"] == "Not Applicable" and e["sum_insured"] <= ZERO):
        lines.append(f"   • {si_lbl}: {_entry_sum_insured_text(e)}")
    else:
        lines.append(f"   • Coverage: {e['coverage_type']}")

    if e["has_discount"] and show_disc:
        pct_lbl = f" ({e['discount_pct_str']}%)" if e["discount_pct"] > ZERO else ""
        if e["discount_pct"] > ZERO and e["net_motor_premium"] < e["motor_premium"]:
            lines.append(
                f"   • {motor_lbl}: {_fmt_rm(e['motor_premium'])} → *{_fmt_rm(e['net_motor_premium'])}* (-{e['discount_pct_str']}%)"
            )
        else:
            lines.append(f"   • {motor_lbl}: {_fmt_rm(e['motor_premium'])}")
        lines.append(f"   • {tot_lbl}: {_fmt_rm(e['total_payable'])}")
        lines.append(f"   • {disc_lbl}{pct_lbl}: - {_fmt_rm(e['discount_amount'])}")
        lines.append(f"   • *{net_lbl}: {_fmt_rm(e['net_total_payable'])}*")
    elif e["has_discount"] and not show_disc:
        lines.append(f"   • {motor_lbl}: {_fmt_rm(e['net_motor_premium'])}")
        lines.append(f"   • *{tot_lbl.upper() if lang == 'en' else tot_lbl}: {_fmt_rm(e['net_total_payable'])}*")
    else:
        lines.append(f"   • {motor_lbl}: {_fmt_rm(e['motor_premium'])}")
        lines.append(f"   • *{tot_lbl.upper() if lang == 'en' else tot_lbl}: {_fmt_rm(e['total_payable'])}*")

    if opts.get("include_perils") and e["perils"]:
        lines.append(f"   • {peril_lbl}: {', '.join(e['perils'])}")

    if opts.get("include_specs", True):
        lines.append(f"   • {tow_lbl}: {e['towing_limit']}")
        lines.append(f"   • {bet_lbl}: {e['betterment']} | {exc_lbl}: {_fmt_rm(e['excess'])}")

    return lines


def render_builtin_teaser(
    fact_pack: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> str:
    """Deterministically render any built-in style in Single or Multi mode."""
    opts = normalize_teaser_options(options)
    fmt = opts["format"]
    lang = opts["language"]
    aud = opts["audience"]
    single = fact_pack["quote_mode"] == "single"
    entries = fact_pack["entries"]
    if not entries:
        return "No active quotations selected for WhatsApp teaser."

    plate = fact_pack["plate"]
    customer = fact_pack["customer_name"]
    model = fact_pack["vehicle_model"]
    cc_suffix = f" ({fact_pack['engine_cc']})" if fact_pack["engine_cc"] else ""
    vehicle_line = f"{model}{cc_suffix}"
    period = fact_pack["period"]
    ncd_part = f" | NCD: {fact_pack['ncd_str']}" if fact_pack["ncd_str"] else ""
    rt_line = _build_roadtax_line(fact_pack, opts)
    yoy_line = _build_yoy_line(fact_pack, opts)
    cta_line = _build_cta_line(fact_pack, opts)
    rec_footer = _build_recommended_footer(fact_pack, opts)

    if fmt == "short_ping":
        e_car = _emoji(opts, "🚗")
        if lang == "bm":
            greet = f"Salam/Hai {customer}," if aud == "client" else f"Update {plate}:"
            intro = f"{e_car}Sebut harga insurans *{plate}* ({vehicle_line}{ncd_part}):"
        elif lang == "zh":
            greet = f"您好 {customer}，" if aud == "client" else f"{plate} 报价:"
            intro = f"{e_car}*{plate}* ({vehicle_line}{ncd_part}) 车险报价："
        elif lang == "manglish":
            greet = f"Hi {customer}," if aud == "client" else f"Update {plate}:"
            intro = f"{e_car}Here's the renewal quote for *{plate}* ({vehicle_line}{ncd_part}):"
        else:
            greet = f"Hi {customer}," if aud == "client" else f"Quote summary for *{plate}*:"
            intro = (
                f"{e_car}Your renewal quotation for *{plate}* ({vehicle_line}{ncd_part}):"
                if single
                else f"{e_car}Renewal options for *{plate}* ({vehicle_line}{ncd_part}):"
            )

        lines = [greet, intro] if aud == "client" else [intro]
        if period:
            lines.append(f"{_emoji(opts, '📅')}{period}")

        for e in entries:
            star = " ★" if (e["is_recommended"] and not single) else ""
            si_txt = f"SI {_fmt_rm(e['sum_insured'])} {e['valuation_type']}" if e["sum_insured"] > ZERO else e["coverage_type"]
            amt_txt = f"*{_fmt_rm(e['final_payable'])}*"
            if e["has_discount"] and opts["discount_mode"] == "show_savings":
                amt_txt = f"*{_fmt_rm(e['final_payable'])}* (after {_fmt_rm(e['discount_amount'])} disc)"
            if single:
                lines.extend([
                    f"• Insurer: *{e['display_company_name']}*",
                    f"• {si_txt}",
                    f"• Net Total Payable: {amt_txt}" if e["has_discount"] else f"• Total Payable: {amt_txt}",
                ])
            else:
                lines.append(f"• *{e['display_company_name']}{star}* — {amt_txt} ({si_txt})")
            if opts.get("include_perils") and e["perils"]:
                lines.append(f"  + {', '.join(e['perils'])}")

        if rt_line:
            lines.append(rt_line)
        if yoy_line:
            lines.append(yoy_line)
        if cta_line:
            lines.extend(["", cta_line])
        return "\n".join(lines).strip()

    if fmt == "conversational":
        if lang == "bm":
            opener = (
                f"Hai {customer}, ini sebut harga pembaharuan insurans untuk *{plate}* ({vehicle_line}, tempoh {period})."
                if single
                else f"Hai {customer}, saya sudah semak beberapa pilihan insurans terbaik untuk *{plate}* ({vehicle_line}, tempoh {period})."
            )
        elif lang == "zh":
            opener = (
                f"您好 {customer}，这是 *{plate}* ({vehicle_line}，保障期 {period}) 的续保报价："
                if single
                else f"您好 {customer}，已为您整理好 *{plate}* ({vehicle_line}，保障期 {period}) 的保险对比方案："
            )
        elif lang == "manglish":
            opener = (
                f"Hi {customer}, ni quote renewal untuk *{plate}* ({vehicle_line}, {period}) ya."
                if single
                else f"Hi {customer}, I dah check beberapa option untuk *{plate}* ({vehicle_line}, {period}). Ni summary dia:"
            )
        else:
            opener = (
                f"Hi {customer}, here is your motor renewal quotation for *{plate}* ({vehicle_line}) covering {period}."
                if single
                else f"Hi {customer}, I've put together the top renewal options for *{plate}* ({vehicle_line}) covering {period}:"
            )
        if aud == "corporate":
            opener = f"Dear {customer}, please find the renewal quotation summary for *{plate}* ({vehicle_line}, {period}):"
        elif aud == "subagent":
            opener = f"Hi team, quote summary for *{plate}* ({vehicle_line} | {period}):"

        lines = [opener, ""]
        if single:
            e = entries[0]
            si_part = f"Sum Insured {_fmt_rm(e['sum_insured'])} ({e['valuation_type']})" if e["sum_insured"] > ZERO else e["coverage_type"]
            if e["has_discount"] and opts["discount_mode"] == "show_savings":
                lines.append(
                    f"With *{e['display_company_name']}*, {si_part}, the motor premium is {_fmt_rm(e['motor_premium'])} "
                    f"and after your {_fmt_rm(e['discount_amount'])} discount the net total payable is *{_fmt_rm(e['final_payable'])}*."
                )
            else:
                lines.append(f"With *{e['display_company_name']}*, {si_part}, the total payable is *{_fmt_rm(e['final_payable'])}*.")
            if opts.get("include_perils") and e["perils"]:
                lines.append(f"Included benefits: {', '.join(e['perils'])}.")
            if opts.get("include_specs"):
                lines.append(f"Towing: {e['towing_limit']} | Betterment: {e['betterment']} | Excess: {_fmt_rm(e['excess'])}.")
        else:
            for e in entries:
                rec_note = " — Recommended" if e["is_recommended"] else ""
                si_part = f"{_fmt_rm(e['sum_insured'])} {e['valuation_type']}" if e["sum_insured"] > ZERO else e["coverage_type"]
                disc_note = f" (saved {_fmt_rm(e['discount_amount'])})" if (e["has_discount"] and opts["discount_mode"] == "show_savings") else ""
                lines.append(f"• *{e['display_company_name']}*{rec_note}: *{_fmt_rm(e['final_payable'])}*{disc_note} for {si_part}")
                if opts.get("include_perils") and e["perils"]:
                    lines.append(f"  Includes {', '.join(e['perils'])}")

        if rt_line or yoy_line:
            lines.append("")
            if rt_line:
                lines.append(rt_line)
            if yoy_line:
                lines.append(yoy_line)
        if rec_footer:
            lines.extend(["", rec_footer])
        if cta_line:
            lines.extend(["", cta_line])
        return "\n".join(lines).strip()

    if fmt == "value_pitch":
        e_car = _emoji(opts, "🚗")
        e_shield = _emoji(opts, "🛡️")
        lines = [
            f"{e_car}*{'Renewal Proposal' if single else 'Renewal Comparison & Value Summary'} — {plate}*",
            f"{_emoji(opts, '👤')}{customer} | {vehicle_line}",
            f"{_emoji(opts, '📅')}{period}{ncd_part}",
        ]
        if rt_line:
            lines.append(rt_line)
        if yoy_line:
            lines.append(yoy_line)
        lines.extend(["", "━━━━━━━━━━━━━━━━━━━━━━"])
        for e in entries:
            lines.extend(_format_entry_executive(e, opts, single=single))
            if e["notes"]:
                lines.append(f"   {e_shield}_{e['notes']}_")
            lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━")
        if rec_footer:
            lines.append(rec_footer)
        if cta_line:
            lines.append(cta_line)
        return "\n".join(lines).strip()

    # Executive Points (default)
    e_car, e_user, e_veh, e_cal, e_list = (
        _emoji(opts, "🚗"), _emoji(opts, "👤"), _emoji(opts, "🚘"), _emoji(opts, "📅"), _emoji(opts, "📋")
    )
    if single:
        e = entries[0]
        title = (
            f"{e_car}*Sebut Harga Pembaharuan Insurans untuk {plate}*" if lang == "bm"
            else f"{e_car}*{plate} 车险续保报价单*" if lang == "zh"
            else f"{e_car}*Insurance Renewal Quotation for {plate}*"
        )
        section_hdr = (
            f"{e_list}*BUTIRAN PERLINDUNGAN ({e['display_company_name']}):*" if lang == "bm"
            else f"{e_list}*保障详情 ({e['display_company_name']}):*" if lang == "zh"
            else f"{e_list}*QUOTATION SUMMARY:*"
        )
    else:
        title = (
            f"{e_car}*Perbandingan Pembaharuan Insurans untuk {plate}*" if lang == "bm"
            else f"{e_car}*{plate} 车险续保方案对比*" if lang == "zh"
            else f"{e_car}*Insurance Renewal Comparison for {plate}*"
        )
        section_hdr = (
            f"{e_list}*PERBANDINGAN SYARIKAT INSURANS:*" if lang == "bm"
            else f"{e_list}*保险公司对比:*" if lang == "zh"
            else f"{e_list}*UNDERWRITER COMPARISON:*"
        )

    ncd_display = fact_pack["ncd_str"] or ("Not Detected" if (lang == "en" and opts["format"] == "executive_points") else "")
    ncd_seg = f" | NCD: {ncd_display}" if ncd_display else ""
    cust_lbl = "Pelanggan" if lang == "bm" else "客户" if lang == "zh" else "Customer"
    veh_lbl = "Kenderaan" if lang == "bm" else "车型" if lang == "zh" else "Vehicle"
    per_lbl = "Tempoh" if lang == "bm" else "保障期" if lang == "zh" else "Period"

    lines = [
        title,
        f"{e_user}{cust_lbl}: {customer}",
        f"{e_veh}{veh_lbl}: {vehicle_line}",
        f"{e_cal}{per_lbl}: {period}{ncd_seg}",
    ]
    if rt_line:
        lines.append(rt_line)
    if yoy_line:
        lines.append(yoy_line)

    lines.extend(["", section_hdr, "━━━━━━━━━━━━━━━━━━━━━━"])
    for e in entries:
        lines.extend(_format_entry_executive(e, opts, single=single))
        lines.append("")
    lines.append("━━━━━━━━━━━━━━━━━━━━━━")
    if rec_footer:
        lines.extend([rec_footer, ""])
    if cta_line:
        lines.append(cta_line)

    return "\n".join(lines).strip()


def _entry_token_map(e: dict[str, Any], opts: dict[str, Any], single: bool) -> dict[str, str]:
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
    return {
        "index": str(e["index"]),
        "company_name": e["company_name"],
        "display_company_name": e["display_company_name"],
        "rec_tag": rec_tag,
        "sum_insured": _fmt_rm(e["sum_insured"]),
        "valuation_type": e["valuation_type"],
        "coverage_type": e["coverage_type"],
        "motor_premium": _fmt_rm(e["motor_premium"]),
        "net_motor_premium": _fmt_rm(e["net_motor_premium"]),
        "total_payable": _fmt_rm(e["total_payable"]),
        "net_total_payable": _fmt_rm(e["net_total_payable"]),
        "final_payable": _fmt_rm(e["final_payable"]),
        "discount_amount": _fmt_rm(e["discount_amount"]) if e["has_discount"] else "",
        "discount_pct": f"{e['discount_pct_str']}%" if e["discount_pct"] > ZERO else "",
        "discount_line": disc_line,
        "towing_limit": e["towing_limit"],
        "betterment": e["betterment"],
        "excess": _fmt_rm(e["excess"]),
        "perils_summary": perils_str,
        "perils_line": f"Add-ons: {perils_str}" if perils_str else "",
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


def render_blueprint(
    template_body: str,
    entry_block_body: str,
    fact_pack: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> str:
    """Render a saved cross-ledger template cleanly against any tenure's Fact Pack."""
    opts = normalize_teaser_options(options)
    entries = fact_pack["entries"]
    if not entries:
        return "No active quotations selected."
    single = fact_pack["quote_mode"] == "single"

    rendered_blocks: list[str] = []
    for e in entries:
        emap = _entry_token_map(e, opts, single=single)
        if entry_block_body.strip():
            rendered_blocks.append(_substitute_tokens(entry_block_body, emap))
        else:
            rendered_blocks.append("\n".join(_format_entry_executive(e, opts, single=single)))

    entries_block = "\n\n".join(b for b in rendered_blocks if b.strip())
    cc_suffix = f" ({fact_pack['engine_cc']})" if fact_pack["engine_cc"] else ""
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
        "roadtax_line": _build_roadtax_line(fact_pack, opts),
        "yoy_line": _build_yoy_line(fact_pack, opts),
        "quote_count": str(fact_pack["quote_count"]),
        "entries_block": entries_block,
        "recommended_summary": _build_recommended_footer(fact_pack, opts),
        "cta_line": _build_cta_line(fact_pack, opts),
    }
    root_tokens.update(_entry_token_map(entries[0], opts, single=single))
    return _substitute_tokens(template_body, root_tokens)
