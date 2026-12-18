"""Deterministic built-in renderer for WhatsApp teasers honoring all language, tone, audience, emoji & toggle options."""

from __future__ import annotations

from typing import Any

from app.domain.motor.money import ZERO
from app.services.marketing_comparison.whatsapp_teaser_blueprint import (  # noqa: F401
    render_blueprint,
    strip_teaser_emojis,
)
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    _fmt_rm,
    normalize_teaser_options,
)

_AUDIENCE_HEADERS: dict[tuple[str, str], tuple[str, str]] = {
    ("corporate", "bm"): ("Sebut Harga Pembaharuan Fleet — {plate}", "Perbandingan Insurans Fleet — {plate}"),
    ("corporate", "zh"): ("{plate} 企业车队续保报价", "{plate} 企业车队车险对比"),
    ("corporate", "en_bm"): ("Fleet Renewal / Sebut Harga Fleet — {plate}", "Fleet Renewal / Sebut Harga Fleet — {plate}"),
    ("subagent", "bm"): ("Nota Sebut Harga Subagent — {plate}", "Jadual Perbandingan Subagent — {plate}"),
    ("subagent", "zh"): ("代理报价摘要 — {plate}", "代理车险对比表 — {plate}"),
    ("subagent", "en_bm"): ("Subagent Quote / Sebut Harga Subagent — {plate}", "Subagent Quote / Sebut Harga Subagent — {plate}"),
}

_CLIENT_LANG_HEADERS: dict[str, tuple[str, str]] = {
    "bm": ("Sebut Harga Pembaharuan Insurans untuk {plate}", "Perbandingan Pembaharuan Insurans untuk {plate}"),
    "zh": ("{plate} 车险续保报价单", "{plate} 车险续保方案对比"),
    "manglish": ("Motor Renewal Quote for {plate}", "Motor Renewal Options for {plate}"),
    "en_bm": ("Renewal Quotation / Sebut Harga Insurans — {plate}", "Renewal Comparison / Perbandingan Insurans — {plate}"),
}

_OPENER_TEMPLATES: dict[tuple[str, str], str] = {
    ("friendly", "bm"): "Hai {customer}! Harap anda sihat selalu. Ini sebut harga pembaharuan untuk *{plate}*:",
    ("friendly", "zh"): "您好 {customer}！很高兴为您整理好 *{plate}* 的续保报价：",
    ("friendly", "manglish"): "Hi {customer}! Hope you're doing well — sharing the renewal details for *{plate}*:",
    ("friendly", "en_bm"): "Hi {customer}! Hope all is well / Harap anda sihat — berikut butiran untuk *{plate}*:",
    ("friendly", "en"): "Hi {customer}! Happy to share your renewal breakdown for *{plate}*:",
    ("casual", "bm"): "Salam/Hai {customer}, ni quote renewal terbaru untuk *{plate}* ya:",
    ("casual", "zh"): "嗨 {customer}，这是 *{plate}* 的最新续保报价：",
    ("casual", "manglish"): "Hey {customer}, ni summary quote renewal untuk *{plate}* ya!",
    ("casual", "en_bm"): "Hey {customer}, here's the quote / ni sebut harga untuk *{plate}*:",
    ("casual", "en"): "Hey {customer}, sharing the latest renewal numbers for *{plate}*:",
    ("direct", "bm"): "Ringkasan terus untuk {customer} (*{plate}*):",
    ("direct", "zh"): "{customer} — *{plate}* 重点报价摘要：",
    ("direct", "manglish"): "Quick numbers for {customer} (*{plate}*):",
    ("direct", "en_bm"): "Summary / Ringkasan — {customer} (*{plate}*):",
    ("direct", "en"): "Direct summary for {customer} (*{plate}*):",
}

_EXEC_LABELS: dict[str, tuple[str, ...]] = {
    "bm": ("Jumlah Diinsuranskan", "Insurans Motor", "Jumlah Perlu Dibayar", "Diskaun Motor", "JUMLAH BERSIH", "Towing", "Pengecualian Betterment", "Ekses", "Perlindungan Tambahan"),
    "zh": ("保额", "车险保费", "应付总额", "车险折扣", "净应付总额", "拖车服务", "免折旧费 (Betterment)", "自付额 (Excess)", "附加保障"),
    "en_bm": ("Sum Insured / Jumlah Diinsuranskan", "Motor / Insurans Motor", "Total / Jumlah", "Discount / Diskaun", "NET PAYABLE / BERSIH", "Towing", "Betterment", "Excess", "Add-ons / Tambahan"),
    "default": ("Sum Insured", "Motor Insurance", "Total Payable", "Motor Discount", "NET TOTAL PAYABLE", "Towing", "Betterment Waiver", "Excess", "Add-ons"),
}


def _emoji(opts: dict[str, Any], clean_e: str, exp_e: str | None = None) -> str:
    lvl = opts["emoji_level"]
    if lvl == "none":
        return ""
    return f"{exp_e or clean_e + '✨'} " if lvl == "expressive" else f"{clean_e} "


def _build_header_title(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    single = fact_pack["quote_mode"] == "single"
    idx = 0 if single else 1
    plate = fact_pack["plate"]
    lang, aud, tone = opts["language"], opts["audience"], opts["tone"]

    if aud in {"corporate", "subagent"}:
        pair = _AUDIENCE_HEADERS.get((aud, lang)) or (
            ("Fleet Motor Renewal Quotation — {plate}", "Fleet Motor Renewal Comparison — {plate}")
            if aud == "corporate"
            else ("Subagent Quote Sheet — {plate}", "Subagent Comparison Sheet — {plate}")
        )
        return pair[idx].format(plate=plate)

    if lang == "bm" and tone == "direct":
        return (f"Sebut Harga: {plate}" if single else f"Perbandingan Harga: {plate}")
    if lang in _CLIENT_LANG_HEADERS:
        return _CLIENT_LANG_HEADERS[lang][idx].format(plate=plate)
    if tone == "direct":
        return f"Renewal Quote — {plate}" if single else f"Renewal Options — {plate}"
    if tone in {"friendly", "casual"}:
        return f"Your Renewal Quote for {plate}" if single else f"Your Renewal Options for {plate}"
    return f"Insurance Renewal Quotation for {plate}" if single else f"Insurance Renewal Comparison for {plate}"


def _build_opener_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    customer, plate = fact_pack["customer_name"], fact_pack["plate"]
    lang, aud, tone = opts["language"], opts["audience"], opts["tone"]
    if tone == "professional" and aud == "client":
        return ""
    if aud == "corporate":
        tpl = {
            "bm": "Kepada {customer} (PIC Fleet), berikut ringkasan rasmi pembaharuan untuk *{plate}*:",
            "zh": "尊敬的 {customer}（车队负责人），以下为 *{plate}* 的正式续保方案：",
            "en_bm": "Dear {customer} (PIC), renewal summary / ringkasan pembaharuan untuk *{plate}*:",
        }.get(lang, "Dear {customer} (Fleet PIC), please find the corporate renewal summary for *{plate}*:")
        return tpl.format(customer=customer, plate=plate)
    if aud == "subagent":
        tpl = {
            "bm": "Hai team, ini kiraan sebut harga subagent untuk *{plate}*:",
            "zh": "代理伙伴您好，以下是 *{plate}* 的报价汇总：",
        }.get(lang, "Hi partner, net breakdown & options for *{plate}*:")
        return tpl.format(customer=customer, plate=plate)
    tpl = _OPENER_TEMPLATES.get((tone, lang)) or _OPENER_TEMPLATES.get((tone, "en"), "")
    return tpl.format(customer=customer, plate=plate) if tpl else ""


def _build_roadtax_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    mode = opts["roadtax_mode"]
    fixed, rt, rf = fact_pack["fixed_costs_total"], fact_pack["road_tax"], fact_pack["runner_fee"]
    if mode == "hide" or (mode == "auto" and fixed <= ZERO):
        return ""
    lang = opts["language"]
    prefix = _emoji(opts, "🛣️", "🛣️💨")
    if mode == "split" and (rt > ZERO or rf > ZERO):
        rt_lbl = {"bm": "Cukai Jalan", "zh": "路税", "en_bm": "Roadtax / Cukai Jalan"}.get(lang, "Roadtax")
        rf_lbl = {"bm": "Servis Runner", "zh": "代办费", "en_bm": "Runner / Servis"}.get(lang, "Runner Fee")
        parts = ([f"{rt_lbl}: {_fmt_rm(rt)}"] if rt > ZERO else []) + ([f"{rf_lbl}: {_fmt_rm(rf)}"] if rf > ZERO else [])
        return f"{prefix}{' | '.join(parts)}" if parts else ""
    if opts["format"] == "executive_points" and lang == "en" and opts["audience"] == "client":
        return f"{prefix}Roadtax and Runner fee : {_fmt_rm(fixed)}"
    lbl = {"bm": "Cukai Jalan & Servis Runner", "zh": "路税与代办费", "en_bm": "Roadtax & Runner / Cukai Jalan"}.get(lang, "Roadtax & Runner Fee")
    return f"{prefix}{lbl}: {_fmt_rm(fixed)}"


def _build_yoy_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    if not opts.get("include_yoy") or fact_pack["prev_total_payable"] <= ZERO:
        return ""
    prev_tot = _fmt_rm(fact_pack["prev_total_payable"])
    ins_suffix = f" ({fact_pack['prev_insurer']})" if fact_pack["prev_insurer"] else ""
    diff, direction, lang = fact_pack["yoy_savings_abs"], fact_pack["yoy_direction"], opts["language"]
    prefix = _emoji(opts, "📉" if direction == "lower" else "📊", "📉✨" if direction == "lower" else "📊✨")
    base_lbl = {"bm": "Tahun lepas", "zh": "去年保费", "en_bm": "Last year / Tahun lepas"}.get(lang, "Last year")
    if direction == "lower" and diff > ZERO:
        save_note = {
            "bm": f" (Jimat {_fmt_rm(diff)} tahun ini)",
            "zh": f" (今年节省 {_fmt_rm(diff)})",
            "en_bm": f" (Save / Jimat {_fmt_rm(diff)})",
            "manglish": f" (Save {_fmt_rm(diff)} this round!)",
        }.get(lang, f" (Save {_fmt_rm(diff)} this renewal)")
        return f"{prefix}{base_lbl}{ins_suffix}: {prev_tot}{save_note}"
    return f"{prefix}{base_lbl}{ins_suffix}: {prev_tot}"


def _build_cta_line(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    cta, lang, aud, tone = opts["cta_mode"], opts["language"], opts["audience"], opts["tone"]
    single = fact_pack["quote_mode"] == "single"
    if cta == "none":
        return ""
    prefix = _emoji(opts, "💡", "💬✨")
    if cta == "pdf_attached":
        msg = {
            "bm": "*Sebut harga rasmi PDF dilampirkan untuk rujukan anda. Sila maklumkan jika ingin teruskan.*",
            "zh": "*官方报价单 PDF 已附上供您参考，确认后请回复我们即可安排出单。*",
            "manglish": "Official quotation PDF attached below ya. Let me know once ready to proceed!",
            "en_bm": "*Quotation PDF attached / Sebut harga PDF dilampirkan. Let us know when ready / Maklumkan jika setuju.*",
        }.get(lang, "*Official Risk-Locker quotation PDF is attached for your review. Let us know once you're ready to proceed!*")
        return f"{prefix}{msg}"
    if cta == "ready_confirm":
        msg = {
            "bm": "*Balas SAHKAN beserta pilihan insurans anda untuk kami proses pengeluaran polisi.*",
            "zh": "*请回复确认您的首选保险公司，我们将立即为您安排出单及付款详情。*",
            "manglish": "Reply CONFIRM with your preferred insurer & we'll process your covernote right away!",
            "en_bm": "*Reply CONFIRM / Balas SAHKAN with your chosen option to issue covernote.*",
        }.get(lang, "*Reply CONFIRM with your preferred option and we'll proceed with issuance right away.*")
        return f"{prefix}{msg}"
    if aud == "subagent":
        msg = {"bm": "Maklumkan pilihan untuk kami lock & proses pengeluaran covernote.", "zh": "请告知选定方案，我们将立即锁定并安排出单。"}.get(
            lang, "Let us know which option to lock in & issue."
        )
        return f"{prefix}{msg}"
    if aud == "corporate":
        msg = {"bm": "Sila sahkan kelulusan pihak pengurusan bagi meneruskan pembaharuan polisi.", "zh": "请审批确认后通知我们，以便安排正式续保出单。"}.get(
            lang, "*Kindly confirm management approval so we may proceed with policy issuance.*"
        )
        return f"{prefix}{msg}"

    by_lang = {
        "bm": ("*Sila maklumkan jika anda ingin meneruskan sebut harga rasmi Risk-Locker ini.*", "*Sila maklumkan syarikat insurans pilihan anda untuk kami keluarkan sebut harga rasmi Risk-Locker!*"),
        "zh": ("*如同意此方案，请通知我们为您签发正式 Risk-Locker 报价单。*", "*请告知您心仪的保险公司，我们将为您签发正式 Risk-Locker 报价单！*"),
        "manglish": ("Let me know if okay with this quote, we can issue the official Risk-Locker quotation anytime!", "Let me know which insurer you prefer ya, so we can issue your official Risk-Locker quotation!"),
        "en_bm": ("*Let us know your preferred option / Sila maklumkan pilihan anda untuk teruskan!*", "*Let us know your preferred option / Sila maklumkan pilihan anda untuk teruskan!*"),
    }
    if lang in by_lang:
        return f"{prefix}{by_lang[lang][0 if single else 1]}"
    if tone == "casual":
        return f"{prefix}Just let me know which one you prefer & I'll sort out the covernote for you!"
    if tone == "direct":
        return f"{prefix}*Reply CONFIRM to proceed.*" if single else f"{prefix}*Reply with your chosen insurer to proceed.*"
    if tone == "friendly":
        msg = "Feel free to ask any questions — let me know whenever you're ready to proceed!" if single else "Happy to walk through any option — let me know which insurer feels best for you!"
        return f"{prefix}{msg}"
    return (
        f"{prefix}*Please let us know if you would like to proceed with this official Risk-Locker quotation!*"
        if single
        else f"{prefix}*Please let us know your preferred insurer so we can issue your official Risk-Locker quotation!*"
    )


def _build_recommended_footer(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    if not opts.get("include_recommendation", True) or fact_pack["quote_mode"] == "single":
        return ""
    rec_winners = fact_pack["recommended_entries"]
    if not rec_winners:
        return ""
    lang, prefix, show_disc = opts["language"], _emoji(opts, "🏆", "🏆✨"), opts["discount_mode"] == "show_savings"
    if len(rec_winners) == 1:
        w = rec_winners[0]
        amt = _fmt_rm(w["final_payable"])
        lbl = f"Net: {amt}" if (w["has_discount"] and show_disc) else f"Total: {amt}" if show_disc else amt
        hdr = {"bm": "Pilihan Disyorkan", "zh": "推荐方案", "en_bm": "Recommended / Pilihan Disyorkan", "manglish": "Top Pick"}.get(lang, "Recommended Choice")
        return f"{prefix}*{hdr}:* {w['display_company_name']} ({lbl})"
    items = [
        f"{w['display_company_name']} (Net {_fmt_rm(w['final_payable'])})" if (w["has_discount"] and show_disc) else f"{w['display_company_name']} ({_fmt_rm(w['final_payable'])})"
        for w in rec_winners
    ]
    hdr = {"bm": f"Pilihan Disenarai Pendek ({len(rec_winners)})", "zh": f"精选推荐 ({len(rec_winners)})", "en_bm": f"Shortlisted / Pilihan ({len(rec_winners)})"}.get(
        lang, f"Shortlisted Options ({len(rec_winners)})"
    )
    return f"{prefix}*{hdr}:* {', '.join(items)}"


def _roadtax_included_phrase(
    fact_pack: dict[str, Any] | None,
    lang: str,
    opts: dict[str, Any] | None = None,
) -> str:
    """Return localized inner phrase for included Roadtax/Runner Fee (empty when fixed costs == 0 or hidden)."""
    if not fact_pack:
        return ""
    if opts and opts.get("roadtax_mode") == "hide":
        return ""
    fixed = fact_pack.get("fixed_costs_total") or ZERO
    if fixed <= ZERO:
        return ""
    rt = fact_pack.get("road_tax") or ZERO
    rf = fact_pack.get("runner_fee") or ZERO
    has_rt = rt > ZERO
    has_rf = rf > ZERO
    if has_rt and has_rf:
        return {
            "bm": "Termasuk Cukai Jalan & Runner",
            "zh": "含路税与代办费",
            "en_bm": "Roadtax & Runner Fee Included",
        }.get(lang, "Roadtax & Runner Fee Included")
    if has_rt:
        return {
            "bm": "Termasuk Cukai Jalan",
            "zh": "含路税",
            "en_bm": "Roadtax Included",
        }.get(lang, "Roadtax Included")
    if has_rf:
        return {
            "bm": "Termasuk Servis Runner",
            "zh": "含代办费",
            "en_bm": "Runner Fee Included",
        }.get(lang, "Runner Fee Included")
    return {
        "bm": "Termasuk Cukai Jalan & Runner",
        "zh": "含路税与代办费",
        "en_bm": "Roadtax & Runner Fee Included",
    }.get(lang, "Roadtax & Runner Fee Included")


def _roadtax_included_tag(
    fact_pack: dict[str, Any] | None,
    lang: str,
    opts: dict[str, Any] | None = None,
) -> str:
    phrase = _roadtax_included_phrase(fact_pack, lang, opts)
    return f"({phrase})" if phrase else ""


def _eff_motor_amount(e: dict[str, Any], show_disc: bool) -> Any:
    return e["net_motor_premium"] if (e["has_discount"] and not show_disc) else e["motor_premium"]


def _eff_no_perils_motor(e: dict[str, Any]) -> Any:
    has_np_disc = bool(e.get("has_discount") and (e.get("no_perils_discount_amount") or ZERO) > ZERO)
    return e["no_perils_net_motor_premium"] if has_np_disc else e["no_perils_motor_premium"]


def _no_perils_section_header(lang: str) -> str:
    return {
        "bm": "INSURANS MOTOR ASAS SAHAJA (TANPA ADD-ON / PERIL):",
        "zh": "基础车险选项（不含附加保障 / Perils）：",
        "en_bm": "BASIC MOTOR INSURANCE ONLY (WITHOUT ADD-ONS / PERILS):",
    }.get(lang, "BASIC MOTOR INSURANCE ONLY (WITHOUT ADD-ONS / PERILS):")


def _no_perils_intro(lang: str, tone: str, aud: str, single: bool) -> str:
    if aud == "corporate":
        return {
            "bm": "Sekiranya pihak syarikat memilih perlindungan asas sahaja tanpa add-on atau peril, berikut ialah kadar asasnya:",
            "zh": "如贵公司仅需基础车险（不含任何附加保障），以下为各家保费参考：",
            "en_bm": "Should management prefer basic cover only / insurans asas tanpa add-on atau peril:",
        }.get(lang, "Should management prefer basic motor insurance only without any add-ons or perils, here are the figures:")
    if aud == "subagent":
        return {
            "bm": "Jika pelanggan mahu insurans motor asas sahaja tanpa add-on/peril:",
            "zh": "如客户仅需基础车险（不含附加保障），以下为净价：",
            "en_bm": "Basic motor insurance only (without add-ons / perils):",
        }.get(lang, "In case the client prefers basic motor insurance only without add-ons or perils:")

    by_tone_lang: dict[tuple[str, str], tuple[str, str]] = {
        ("professional", "en"): (
            "Should you prefer to purchase basic motor insurance only without any add-ons or perils, here is the breakdown:",
            "Should you prefer to purchase basic motor insurance only without any add-ons or perils, here are the rates:",
        ),
        ("professional", "bm"): (
            "Sekiranya anda memilih untuk membeli insurans motor asas sahaja tanpa sebarang add-on atau peril, berikut ialah kadarnya:",
            "Sekiranya anda memilih untuk membeli insurans motor asas sahaja tanpa sebarang add-on atau peril, berikut ialah perbandingan kadar:",
        ),
        ("professional", "zh"): (
            "如果您希望仅投保基础车险（不含任何附加保障），以下为具体保费：",
            "如果您希望仅投保基础车险（不含任何附加保障），以下为各家保险公司的基础保费：",
        ),
        ("professional", "manglish"): (
            "In case you'd like to purchase basic motor insurance only without any add-ons or perils, here is the rate:",
            "In case you'd like to purchase basic motor insurance only without any add-ons or perils, you may refer to these rates:",
        ),
        ("professional", "en_bm"): (
            "Should you prefer basic motor insurance only / insurans asas tanpa add-on atau peril:",
            "Should you prefer basic motor insurance only / insurans asas tanpa add-on atau peril:",
        ),
        ("friendly", "en"): (
            "In case you're interested in just purchasing the basic motor insurance without any add-ons or perils, here's what it comes to:",
            "In case you're interested in just purchasing the basic motor insurance without any add-ons or perils, you can check out these options:",
        ),
        ("friendly", "bm"): (
            "Kalau anda berminat untuk ambil insurans motor asas sahaja tanpa add-on atau peril, ini jumlah untuk rujukan anda:",
            "Kalau anda berminat untuk ambil insurans motor asas sahaja tanpa add-on atau peril, anda boleh semak pilihan di bawah:",
        ),
        ("friendly", "zh"): (
            "如果您只想购买基础车险、不需要任何附加保障，这里也为您附上报价参考：",
            "如果您只想购买基础车险、不需要任何附加保障，可以参考以下几家的基础价格：",
        ),
        ("friendly", "manglish"): (
            "In case you just want basic motor insurance without any add-ons or perils, this is the amount ya:",
            "In case you just want basic motor insurance without any add-ons or perils, can check these options ya:",
        ),
        ("friendly", "en_bm"): (
            "In case you want basic motor insurance only / kalau nak insurans asas tanpa add-on atau peril:",
            "In case you want basic motor insurance only / kalau nak insurans asas tanpa add-on atau peril:",
        ),
        ("direct", "en"): (
            "Basic motor insurance only (without add-ons / perils):",
            "Basic motor insurance only (without add-ons / perils):",
        ),
        ("direct", "bm"): (
            "Insurans motor asas sahaja (tanpa add-on / peril):",
            "Insurans motor asas sahaja (tanpa add-on / peril):",
        ),
        ("direct", "zh"): (
            "仅基础车险（不含附加保障）：",
            "仅基础车险（不含附加保障）：",
        ),
        ("direct", "manglish"): (
            "Basic motor insurance only (no add-ons / perils):",
            "Basic motor insurance only (no add-ons / perils):",
        ),
        ("direct", "en_bm"): (
            "Basic only / Asas sahaja (without add-ons / perils):",
            "Basic only / Asas sahaja (without add-ons / perils):",
        ),
        ("casual", "en"): (
            "If you just want to go with basic motor insurance without any add-ons or perils, it'll be:",
            "If you just want to get basic motor insurance without any add-ons or perils, here's what each one costs:",
        ),
        ("casual", "bm"): (
            "Kalau nak ambil insurans asas je tanpa apa-apa add-on atau peril, harga dia:",
            "Kalau nak ambil insurans asas je tanpa apa-apa add-on atau peril, ni harga untuk setiap pilihan:",
        ),
        ("casual", "zh"): (
            "如果只买基础车险、不加任何附加险的话，价格是：",
            "如果只买基础车险、不加任何附加险的话，各家价格如下：",
        ),
        ("casual", "manglish"): (
            "If you just wanna take basic insurance only without any add-ons or perils, the price is:",
            "If you just wanna take basic insurance only without any add-ons or perils, here are the prices:",
        ),
        ("casual", "en_bm"): (
            "If just basic only / kalau nak asas je tanpa add-on atau peril:",
            "If just basic only / kalau nak asas je tanpa add-on atau peril:",
        ),
    }
    pair = by_tone_lang.get((tone, lang)) or by_tone_lang.get((tone, "en")) or by_tone_lang[("professional", "en")]
    return pair[0 if single else 1]


def _build_no_perils_section(fact_pack: dict[str, Any], opts: dict[str, Any]) -> str:
    """Build a clearly separated section for basic motor insurance (without add-ons/perils)."""
    if not opts.get("include_no_perils"):
        return ""
    np_entries = [e for e in fact_pack.get("entries") or [] if e.get("has_no_perils_option")]
    if not np_entries:
        return ""

    fmt = opts["format"]
    lang = opts["language"]
    tone = opts["tone"]
    aud = opts["audience"]
    single = fact_pack["quote_mode"] == "single"
    show_disc = opts["discount_mode"] == "show_savings"
    fixed = fact_pack.get("fixed_costs_total") or ZERO
    rt_phrase = _roadtax_included_phrase(fact_pack, lang, opts)
    rt_tag = _roadtax_included_tag(fact_pack, lang, opts)
    rt_suffix = f" {rt_tag}" if rt_tag else ""
    intro = _no_perils_intro(lang, tone, aud, single)

    motor_lbl = {"bm": "Insurans Motor", "zh": "车险保费", "en_bm": "Motor Insurance"}.get(lang, "Motor Insurance")
    tot_lbl = (
        {"bm": "Jumlah Bersih", "zh": "净应付总额", "en_bm": "Net Total"}.get(lang, "Net Total")
        if show_disc
        else {"bm": "Jumlah", "zh": "应付总额", "en_bm": "Total"}.get(lang, "Total")
    )

    def _entry_prices(e: dict[str, Any]) -> tuple[str, str, bool]:
        has_disc = bool(e.get("has_discount") and (e.get("no_perils_discount_amount") or ZERO) > ZERO)
        gross_m = _fmt_rm(e["no_perils_motor_premium"])
        net_m = _fmt_rm(e["no_perils_net_motor_premium"])
        if has_disc and show_disc and e.get("discount_pct", ZERO) > ZERO and e["no_perils_net_motor_premium"] < e["no_perils_motor_premium"]:
            motor_txt = f"{gross_m} → *{net_m}* (-{e['discount_pct_str']}%)"
        else:
            disp_m = net_m if (has_disc and not show_disc) else gross_m
            motor_txt = f"*{disp_m}*"
        tot_txt = f"*{_fmt_rm(e['no_perils_final_payable'])}*"
        return motor_txt, tot_txt, has_disc

    if fmt == "conversational":
        if single:
            e = np_entries[0]
            motor_txt, tot_txt, _ = _entry_prices(e)
            if fixed > ZERO and rt_phrase:
                if lang == "bm":
                    return f"{intro} Dengan *{e['display_company_name']}*, insurans motor ialah {motor_txt} dan jumlah perlu dibayar ({rt_phrase}) ialah {tot_txt}."
                if lang == "zh":
                    return f"{intro} *{e['display_company_name']}* 基础车险保费为 {motor_txt}，应付总额（{rt_phrase}）为 {tot_txt}。"
                return f"{intro} With *{e['display_company_name']}*, motor insurance is {motor_txt} and total payable ({rt_phrase}) is {tot_txt}."
            if fixed > ZERO:
                return f"{intro} With *{e['display_company_name']}*, motor insurance is {motor_txt} and total payable is {tot_txt}."
            return f"{intro} With *{e['display_company_name']}*, motor insurance is {motor_txt}."

        lines = [intro]
        for e in np_entries:
            motor_txt, tot_txt, _ = _entry_prices(e)
            tot_val = _fmt_rm(e["no_perils_final_payable"])
            if fixed > ZERO and rt_phrase:
                lines.append(f"• *{e['display_company_name']}*: {motor_lbl} {motor_txt} | *{tot_lbl}: {tot_val}* ({rt_phrase})")
            elif fixed > ZERO:
                lines.append(f"• *{e['display_company_name']}*: {motor_lbl} {motor_txt} | *{tot_lbl}: {tot_val}*")
            else:
                lines.append(f"• *{e['display_company_name']}*: {motor_lbl} {motor_txt}")
        return "\n".join(lines)

    if fmt == "short_ping":
        e_pin = _emoji(opts, "📌", "📌✨")
        lines = [f"{e_pin}*{intro}*"] if tone == "direct" else [f"{e_pin}*{_no_perils_section_header(lang)}*", f"_{intro}_"]
        for e in np_entries:
            motor_txt, tot_txt, _ = _entry_prices(e)
            tot_val = _fmt_rm(e["no_perils_final_payable"])
            if fixed > ZERO:
                lines.append(f"• *{e['display_company_name']}* — {motor_lbl} {motor_txt} | *{tot_lbl}: {tot_val}*{rt_suffix}")
            else:
                lines.append(f"• *{e['display_company_name']}* — {motor_lbl} {motor_txt}")
        return "\n".join(lines)

    # executive_points & value_pitch
    e_pin = _emoji(opts, "📌", "📌✨")
    lines = [f"{e_pin}*{_no_perils_section_header(lang)}*"]
    if tone != "direct" or aud != "client":
        lines.append(f"_{intro}_")
    for e in np_entries:
        motor_txt, tot_txt, has_disc = _entry_prices(e)
        tot_val = _fmt_rm(e["no_perils_final_payable"])
        if fixed > ZERO:
            eff_tot_lbl = (
                {"bm": "Jumlah Bersih", "zh": "净应付总额", "en_bm": "Net Total Payable"}.get(lang, "Net Total Payable")
                if (has_disc and show_disc)
                else {"bm": "Jumlah Perlu Dibayar", "zh": "应付总额", "en_bm": "Total Payable"}.get(lang, "Total Payable")
            )
            lines.append(f"• *{e['display_company_name']}* — {motor_lbl}: {motor_txt} | *{eff_tot_lbl}{rt_suffix}: {tot_val}*")
        else:
            lines.append(f"• *{e['display_company_name']}* — {motor_lbl}: {motor_txt}")
    return "\n".join(lines)


def _entry_sum_insured_text(e: dict[str, Any]) -> str:
    return f"{e['coverage_type']}" if (e["valuation_type"] == "Not Applicable" and e["sum_insured"] <= ZERO) else f"{_fmt_rm(e['sum_insured'])} ({e['valuation_type']})"


def _format_entry_executive(
    e: dict[str, Any],
    opts: dict[str, Any],
    single: bool,
    fact_pack: dict[str, Any] | None = None,
) -> list[str]:
    lang, show_disc = opts["language"], opts["discount_mode"] == "show_savings"
    rec_tag = " ★ (RECOMMENDED)" if (e["is_recommended"] and not single) else ""
    header = f"*{e['display_company_name']}*" if single else f"*{e['index']}. {e['display_company_name']}{rec_tag}*"
    si_lbl, motor_lbl, tot_lbl, disc_lbl, net_lbl, tow_lbl, bet_lbl, exc_lbl, peril_lbl = _EXEC_LABELS.get(lang, _EXEC_LABELS["default"])
    rt_tag = _roadtax_included_tag(fact_pack, lang, opts)
    rt_suffix = f" {rt_tag}" if rt_tag else ""

    lines = [header]
    if not (e["valuation_type"] == "Not Applicable" and e["sum_insured"] <= ZERO):
        lines.append(f"   • {si_lbl}: {_entry_sum_insured_text(e)}")
    else:
        lines.append(f"   • Coverage: {e['coverage_type']}")

    if e["has_discount"] and show_disc:
        pct_lbl = f" ({e['discount_pct_str']}%)" if e["discount_pct"] > ZERO else ""
        if e["discount_pct"] > ZERO and e["net_motor_premium"] < e["motor_premium"]:
            lines.append(f"   • {motor_lbl}: {_fmt_rm(e['motor_premium'])} → *{_fmt_rm(e['net_motor_premium'])}* (-{e['discount_pct_str']}%)")
        else:
            lines.append(f"   • {motor_lbl}: *{_fmt_rm(e['motor_premium'])}*")
        lines.append(f"   • {tot_lbl}{rt_suffix}: *{_fmt_rm(e['total_payable'])}*")
        lines.append(f"   • {disc_lbl}{pct_lbl}: - {_fmt_rm(e['discount_amount'])}")
        lines.append(f"   • *{net_lbl}{rt_suffix}: {_fmt_rm(e['net_total_payable'])}*")
    else:
        motor_amt = _fmt_rm(e["net_motor_premium"]) if (e["has_discount"] and not show_disc) else _fmt_rm(e["motor_premium"])
        final_amt = _fmt_rm(e["net_total_payable"]) if (e["has_discount"] and not show_disc) else _fmt_rm(e["total_payable"])
        lines.append(f"   • {motor_lbl}: *{motor_amt}*")
        lines.append(f"   • *{tot_lbl.upper() if lang in {'en', 'manglish'} else tot_lbl}{rt_suffix}: {final_amt}*")

    if opts.get("include_perils") and e["perils"]:
        lines.append(f"   • {peril_lbl}: {', '.join(e['perils'])}")
    if opts.get("include_specs", True):
        lines.append(f"   • {tow_lbl}: {e['towing_limit']}")
        lines.append(f"   • {bet_lbl}: {e['betterment']} | {exc_lbl}: {_fmt_rm(e['excess'])}")
    return lines


def _render_short_ping(
    fact_pack: dict[str, Any],
    opts: dict[str, Any],
    vehicle_line: str,
    ncd_part: str,
    rt_line: str,
    yoy_line: str,
    no_perils_section: str,
    rec_footer: str,
    cta_line: str,
) -> str:
    single = fact_pack["quote_mode"] == "single"
    plate, customer, period, lang, aud, tone = fact_pack["plate"], fact_pack["customer_name"], fact_pack["period"], opts["language"], opts["audience"], opts["tone"]
    show_disc = opts["discount_mode"] == "show_savings"
    fixed = fact_pack.get("fixed_costs_total") or ZERO
    e_car = _emoji(opts, "🚗", "🚗💨")
    rt_tag = _roadtax_included_tag(fact_pack, lang, opts)
    rt_phrase = _roadtax_included_phrase(fact_pack, lang, opts)
    if aud == "corporate":
        greet = f"Dear {customer} (Fleet PIC),"
    elif aud == "subagent":
        greet = f"Partner Quote — {plate}:"
    else:
        greet = {
            "bm": f"{'Hai' if tone in {'friendly', 'casual'} else 'Salam/Hai'} {customer},",
            "zh": f"{'嗨' if tone == 'casual' else '您好'} {customer}，",
            "en_bm": f"Hi / Hai {customer},",
        }.get(lang, f"{'Hey' if tone == 'casual' else 'Hi'} {customer},")

    intro = {
        "bm": f"{e_car}Sebut harga insurans *{plate}* ({vehicle_line}{ncd_part}):",
        "zh": f"{e_car}*{plate}* ({vehicle_line}{ncd_part}) 车险报价：",
        "en_bm": f"{e_car}Renewal quote / Sebut harga *{plate}* ({vehicle_line}{ncd_part}):",
        "manglish": f"{e_car}Here's the renewal quote for *{plate}* ({vehicle_line}{ncd_part}):",
    }.get(lang, f"{e_car}Your renewal quotation for *{plate}* ({vehicle_line}{ncd_part}):" if single else f"{e_car}Renewal options for *{plate}* ({vehicle_line}{ncd_part}):")

    lines = [intro] if (tone == "direct" and aud == "client") else [greet, intro]
    if period:
        lines.append(f"{_emoji(opts, '📅', '🗓️')}{period}")
    for e in fact_pack["entries"]:
        star = " ★" if (e["is_recommended"] and not single) else ""
        si_txt = f"SI {_fmt_rm(e['sum_insured'])} {e['valuation_type']}" if e["sum_insured"] > ZERO else e["coverage_type"]
        eff_motor = _fmt_rm(_eff_motor_amount(e, show_disc))
        disc_sfx = f" (after {_fmt_rm(e['discount_amount'])} disc)" if (e["has_discount"] and show_disc) else ""
        amt_txt = f"*{_fmt_rm(e['final_payable'])}*{disc_sfx}"
        if single:
            tot_lbl = "Net Total Payable" if e["has_discount"] else "Total Payable"
            rt_suffix = f" {rt_tag}" if rt_tag else ""
            lines.extend([f"• Insurer: *{e['display_company_name']}*", f"• {si_txt}"])
            if fixed > ZERO:
                lines.append(f"• Motor Insurance: *{eff_motor}*")
            lines.append(f"• *{tot_lbl}{rt_suffix}*: {amt_txt}")
        else:
            meta_txt = f"{si_txt} | {rt_phrase}" if rt_phrase else si_txt
            if fixed > ZERO:
                lines.append(f"• *{e['display_company_name']}{star}* — Motor *{eff_motor}* | *Total: {_fmt_rm(e['final_payable'])}*{disc_sfx} ({meta_txt})")
            else:
                lines.append(f"• *{e['display_company_name']}{star}* — {amt_txt} ({si_txt})")
        if opts.get("include_perils") and e["perils"]:
            lines.append(f"  + {', '.join(e['perils'])}")
        if opts.get("include_specs"):
            lines.append(f"  • Towing: {e['towing_limit']} | Betterment: {e['betterment']} | Excess: {_fmt_rm(e['excess'])}")
    lines.extend([x for x in (rt_line, yoy_line) if x])
    if no_perils_section:
        lines.extend(["", no_perils_section])
    if rec_footer:
        lines.extend(["", rec_footer] if no_perils_section else [rec_footer])
    if cta_line:
        lines.extend(["", cta_line])
    return "\n".join(lines).strip()


def _render_conversational(
    fact_pack: dict[str, Any],
    opts: dict[str, Any],
    vehicle_line: str,
    rt_line: str,
    yoy_line: str,
    no_perils_section: str,
    rec_footer: str,
    cta_line: str,
) -> str:
    single = fact_pack["quote_mode"] == "single"
    plate, customer, period, lang, aud, tone = fact_pack["plate"], fact_pack["customer_name"], fact_pack["period"], opts["language"], opts["audience"], opts["tone"]
    show_disc = opts["discount_mode"] == "show_savings"
    fixed = fact_pack.get("fixed_costs_total") or ZERO
    e_wave = _emoji(opts, "", "👋✨")
    rt_tag = _roadtax_included_tag(fact_pack, lang, opts)
    rt_tag_sp = f" {rt_tag}" if rt_tag else ""
    if aud == "corporate":
        opener = f"{e_wave}Dear {customer}, please find the corporate renewal summary for *{plate}* ({vehicle_line}, {period}):"
    elif aud == "subagent":
        opener = f"{e_wave}Hi team, subagent quote summary for *{plate}* ({vehicle_line} | {period}):"
    elif lang == "bm":
        gw = "Hai" if tone != "casual" else "Salam/Hai"
        opener = f"{e_wave}{gw} {customer}, ini sebut harga pembaharuan insurans untuk *{plate}* ({vehicle_line}, tempoh {period})." if single else f"{e_wave}{gw} {customer}, saya sudah semak beberapa pilihan insurans terbaik untuk *{plate}* ({vehicle_line}, tempoh {period})."
    elif lang == "zh":
        opener = f"{e_wave}您好 {customer}，这是 *{plate}* ({vehicle_line}，保障期 {period}) 的续保报价：" if single else f"{e_wave}您好 {customer}，已为您整理好 *{plate}* ({vehicle_line}，保障期 {period}) 的保险对比方案："
    elif lang == "manglish":
        opener = f"{e_wave}Hi {customer}, ni quote renewal untuk *{plate}* ({vehicle_line}, {period}) ya." if single else f"{e_wave}Hi {customer}, I dah check beberapa option untuk *{plate}* ({vehicle_line}, {period}). Ni summary dia:"
    elif lang == "en_bm":
        opener = f"{e_wave}Hi / Hai {customer}, here is the renewal quote / sebut harga pembaharuan untuk *{plate}* ({vehicle_line}, {period}):"
    elif tone == "direct":
        opener = f"Renewal summary for {customer} — *{plate}* ({vehicle_line}, {period}):"
    else:
        gw = "Hey" if tone == "casual" else "Hi"
        opener = f"{e_wave}{gw} {customer}, here is your motor renewal quotation for *{plate}* ({vehicle_line}) covering {period}." if single else f"{e_wave}{gw} {customer}, I've put together the top renewal options for *{plate}* ({vehicle_line}) covering {period}:"

    lines = [opener, ""]
    if single:
        e = fact_pack["entries"][0]
        si_part = f"Sum Insured {_fmt_rm(e['sum_insured'])} ({e['valuation_type']})" if e["sum_insured"] > ZERO else e["coverage_type"]
        eff_motor = _fmt_rm(_eff_motor_amount(e, show_disc))
        if e["has_discount"] and show_disc:
            lines.append(f"With *{e['display_company_name']}*, {si_part}, the motor premium is *{_fmt_rm(e['motor_premium'])}* and after your {_fmt_rm(e['discount_amount'])} discount the net total payable{rt_tag_sp} is *{_fmt_rm(e['final_payable'])}*.")
        elif fixed > ZERO:
            lines.append(f"With *{e['display_company_name']}*, {si_part}, the motor insurance is *{eff_motor}* and the total payable{rt_tag_sp} is *{_fmt_rm(e['final_payable'])}*.")
        else:
            lines.append(f"With *{e['display_company_name']}*, {si_part}, the total payable is *{_fmt_rm(e['final_payable'])}*.")
        if opts.get("include_perils") and e["perils"]:
            lines.append(f"Included benefits: {', '.join(e['perils'])}.")
        if opts.get("include_specs"):
            lines.append(f"Towing: {e['towing_limit']} | Betterment: {e['betterment']} | Excess: {_fmt_rm(e['excess'])}.")
    else:
        for e in fact_pack["entries"]:
            rec_note = " — Recommended" if e["is_recommended"] else ""
            si_part = f"{_fmt_rm(e['sum_insured'])} {e['valuation_type']}" if e["sum_insured"] > ZERO else e["coverage_type"]
            eff_motor = _fmt_rm(_eff_motor_amount(e, show_disc))
            disc_note = f" (saved {_fmt_rm(e['discount_amount'])})" if (e["has_discount"] and show_disc) else ""
            if fixed > ZERO:
                lines.append(f"• *{e['display_company_name']}*{rec_note}: Motor *{eff_motor}* | *Total: {_fmt_rm(e['final_payable'])}*{rt_tag_sp}{disc_note} for {si_part}")
            else:
                lines.append(f"• *{e['display_company_name']}*{rec_note}: *{_fmt_rm(e['final_payable'])}*{disc_note} for {si_part}")
            if opts.get("include_perils") and e["perils"]:
                lines.append(f"  Includes {', '.join(e['perils'])}")
            if opts.get("include_specs"):
                lines.append(f"  Towing: {e['towing_limit']} | Betterment: {e['betterment']} | Excess: {_fmt_rm(e['excess'])}")

    extra_lines = [x for x in (rt_line, yoy_line) if x]
    if extra_lines:
        lines.extend(["", *extra_lines])
    if no_perils_section:
        lines.extend(["", no_perils_section])
    if rec_footer:
        lines.extend(["", rec_footer])
    if cta_line:
        lines.extend(["", cta_line])
    return "\n".join(lines).strip()


def render_builtin_teaser(
    fact_pack: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> str:
    """Deterministically render any built-in style in Single or Multi mode honoring every option."""
    opts = normalize_teaser_options(options)
    fmt, lang, single = opts["format"], opts["language"], fact_pack["quote_mode"] == "single"
    entries = fact_pack["entries"]
    if not entries:
        return "No active quotations selected for WhatsApp teaser."

    plate, customer, period = fact_pack["plate"], fact_pack["customer_name"], fact_pack["period"]
    cc_suffix = f" ({fact_pack['engine_cc']})" if fact_pack["engine_cc"] else ""
    vehicle_line = f"{fact_pack['vehicle_model']}{cc_suffix}"
    ncd_part = f" | NCD: {fact_pack['ncd_str']}" if fact_pack["ncd_str"] else ""
    rt_line, yoy_line = _build_roadtax_line(fact_pack, opts), _build_yoy_line(fact_pack, opts)
    no_perils_section = _build_no_perils_section(fact_pack, opts)
    cta_line, rec_footer, opener_line = _build_cta_line(fact_pack, opts), _build_recommended_footer(fact_pack, opts), _build_opener_line(fact_pack, opts)

    if fmt == "short_ping":
        return _render_short_ping(fact_pack, opts, vehicle_line, ncd_part, rt_line, yoy_line, no_perils_section, rec_footer, cta_line)
    if fmt == "conversational":
        return _render_conversational(fact_pack, opts, vehicle_line, rt_line, yoy_line, no_perils_section, rec_footer, cta_line)

    if fmt == "value_pitch":
        e_car, e_shield = _emoji(opts, "🚗", "🚗🔥"), _emoji(opts, "🛡️", "🛡️✨")
        hdr = f"{e_car}*{'Value Proposal' if single else 'Value Comparison'} — {plate}*" if lang == "en" else f"{e_car}*{_build_header_title(fact_pack, opts)}*"
        lines = ([opener_line] if opener_line else []) + [hdr, f"{_emoji(opts, '👤', '👤✨')}{customer} | {vehicle_line}", f"{_emoji(opts, '📅', '🗓️')}{period}{ncd_part}"]
        lines.extend([x for x in (rt_line, yoy_line) if x])
        lines.extend(["", "━━━━━━━━━━━━━━━━━━━━━━"])
        for e in entries:
            lines.extend(_format_entry_executive(e, opts, single=single, fact_pack=fact_pack))
            if e["notes"]:
                lines.append(f"   {e_shield}_{e['notes']}_")
            lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━")
        if no_perils_section:
            lines.extend(["", no_perils_section, ""])
        lines.extend([x for x in (rec_footer, cta_line) if x])
        return "\n".join(lines).strip()

    # Executive Points (default)
    e_car, e_user, e_veh, e_cal, e_list = _emoji(opts, "🚗", "🚗✨"), _emoji(opts, "👤", "👤✨"), _emoji(opts, "🚘", "🚘✨"), _emoji(opts, "📅", "🗓️"), _emoji(opts, "📋", "📋✨")
    if single:
        cname = entries[0]["display_company_name"]
        section_hdr = {"bm": f"{e_list}*BUTIRAN PERLINDUNGAN ({cname}):*", "zh": f"{e_list}*保障详情 ({cname}):*", "en_bm": f"{e_list}*QUOTATION / BUTIRAN ({cname}):*"}.get(lang, f"{e_list}*QUOTATION SUMMARY:*")
    else:
        section_hdr = {"bm": f"{e_list}*PERBANDINGAN SYARIKAT INSURANS:*", "zh": f"{e_list}*保险公司对比:*", "en_bm": f"{e_list}*COMPARISON / PERBANDINGAN:*"}.get(lang, f"{e_list}*UNDERWRITER COMPARISON:*")

    ncd_display = fact_pack["ncd_str"] or ("Not Detected" if (lang == "en" and fmt == "executive_points") else "")
    ncd_seg = f" | NCD: {ncd_display}" if ncd_display else ""
    cust_lbl = {"bm": "Pelanggan", "zh": "客户", "en_bm": "Customer / Pelanggan"}.get(lang, "Customer")
    veh_lbl = {"bm": "Kenderaan", "zh": "车型", "en_bm": "Vehicle / Kenderaan"}.get(lang, "Vehicle")
    per_lbl = {"bm": "Tempoh", "zh": "保障期", "en_bm": "Period / Tempoh"}.get(lang, "Period")

    lines = ([opener_line] if opener_line else []) + [
        f"{e_car}*{_build_header_title(fact_pack, opts)}*",
        f"{e_user}{cust_lbl}: {customer}",
        f"{e_veh}{veh_lbl}: {vehicle_line}",
        f"{e_cal}{per_lbl}: {period}{ncd_seg}",
    ]
    lines.extend([x for x in (rt_line, yoy_line) if x])
    lines.extend(["", section_hdr, "━━━━━━━━━━━━━━━━━━━━━━"])
    for e in entries:
        lines.extend(_format_entry_executive(e, opts, single=single, fact_pack=fact_pack))
        lines.append("")
    lines.append("━━━━━━━━━━━━━━━━━━━━━━")
    if no_perils_section:
        lines.extend(["", no_perils_section, ""])
    if rec_footer:
        lines.extend([rec_footer, ""])
    if cta_line:
        lines.append(cta_line)
    return "\n".join(lines).strip()
