"""Gemini AI copywriting, numeric-verified rewrite, and cross-ledger template compiler."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings, resolve_active_gemini_model
from app.domain.motor.money import ZERO
from app.services.gemini_account_service import GeminiAccountManager, get_key_pool
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    ALLOWED_TEMPLATE_TOKENS,
    ALLOWED_TOKEN_SET,
    _TOKEN_RE,
    _fmt_rm,
    normalize_teaser_options,
    verify_teaser_numbers,
)
from app.services.marketing_comparison.whatsapp_teaser_renderer import (
    _roadtax_included_tag,
    render_blueprint,
    render_builtin_teaser,
)

logger = logging.getLogger(__name__)


def _call_gemini_text(
    *,
    system_instruction: str,
    user_prompt: str,
    temperature: float = 0.35,
    max_output_tokens: int = 900,
    response_mime_type: str | None = None,
    purpose: str = "whatsapp_teaser",
    actor_user_id: str | None = None,
) -> str | None:
    pool = get_key_pool()
    all_keys = pool.get_all_keys() if pool else []
    if not all_keys:
        return None

    gen_cfg: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_output_tokens,
        "thinkingConfig": {"thinkingBudget": 0},
    }
    if response_mime_type:
        gen_cfg["responseMimeType"] = response_mime_type

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": gen_cfg,
    }

    def _parse_text(raw_data: dict[str, Any]) -> str | None:
        candidates = raw_data.get("candidates") or []
        if not candidates:
            return None
        parts = (candidates[0].get("content") or {}).get("parts") or []
        if not parts:
            return None
        non_thought = [
            str(p.get("text") or "")
            for p in parts
            if isinstance(p, dict) and "text" in p and not p.get("thought")
        ]
        txt = "".join(non_thought).strip()
        return txt or None

    try:
        if isinstance(pool, GeminiAccountManager):
            from app.services.ai_fleet_gateway import get_fleet_gateway

            return get_fleet_gateway().execute_gemini_request(
                payload=payload,
                timeout_seconds=20.0,
                max_attempts=3,
                max_wait_seconds=12.0,
                purpose=purpose,
                actor_user_id=actor_user_id,
                priority=15,
                allow_quota_raise=False,
                parse_fn=_parse_text,
            )

        api_key = pool.get_next_key()
        settings = get_settings()
        model_name = resolve_active_gemini_model(getattr(settings, "gemini_model", None))
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        with httpx.Client(timeout=15.0) as client:
            res = client.post(url, json=payload)
            if res.status_code == 200:
                txt = _parse_text(res.json())
                if txt:
                    pool.record_request()
                return txt
    except Exception as exc:
        logger.warning("Gemini request failed for %s: %s", purpose, exc)
    return None


def _fact_pack_for_prompt(fact_pack: dict[str, Any], opts: dict[str, Any]) -> dict[str, Any]:
    """Serialize clean, non-internal Fact Pack JSON for AI copywriting."""
    show_disc = opts["discount_mode"] == "show_savings"
    inc_np = bool(opts.get("include_no_perils"))
    fixed_pos = (fact_pack.get("fixed_costs_total") or ZERO) > ZERO
    rt_included_lbl = _roadtax_included_tag(fact_pack, opts["language"], opts) or None
    return {
        "quote_mode": fact_pack["quote_mode"],
        "plate": fact_pack["plate"],
        "customer_name": fact_pack["customer_name"],
        "vehicle_model": fact_pack["vehicle_model"],
        "engine_cc": fact_pack["engine_cc"] or None,
        "coverage_period": fact_pack["period"],
        "ncd": fact_pack["ncd_str"] or None,
        "roadtax_mode": opts["roadtax_mode"],
        "roadtax_included_in_total_label": rt_included_lbl,
        "include_no_perils": inc_np,
        "road_tax_rm": str(fact_pack["road_tax"]) if fact_pack["road_tax"] > ZERO else None,
        "runner_fee_rm": str(fact_pack["runner_fee"]) if fact_pack["runner_fee"] > ZERO else None,
        "roadtax_and_runner_total_rm": str(fact_pack["fixed_costs_total"]) if fact_pack["fixed_costs_total"] > ZERO else None,
        "previous_policy": (
            {
                "insurer": fact_pack["prev_insurer"] or None,
                "last_year_total_rm": str(fact_pack["prev_total_payable"]),
                "delta_rm": str(fact_pack["yoy_savings_abs"]),
                "direction": fact_pack["yoy_direction"],
            }
            if opts.get("include_yoy") and fact_pack["prev_total_payable"] > ZERO
            else None
        ),
        "options": [
            {
                "index": e["index"],
                "insurer": e["display_company_name"],
                "is_recommended": e["is_recommended"],
                "sum_insured_rm": str(e["sum_insured"]) if e["sum_insured"] > ZERO else None,
                "valuation_type": e["valuation_type"],
                "coverage_type": e["coverage_type"],
                "motor_premium_rm": str(e["net_motor_premium"] if (e["has_discount"] and not show_disc) else e["motor_premium"]),
                "net_motor_premium_rm": str(e["net_motor_premium"]) if show_disc else None,
                "gross_total_payable_rm": str(e["total_payable"]) if show_disc else None,
                "discount_rm": str(e["discount_amount"]) if (e["has_discount"] and show_disc) else None,
                "discount_pct": e["discount_pct_str"] if (e["has_discount"] and show_disc and e["discount_pct"] > ZERO) else None,
                "final_payable_rm": str(e["final_payable"]),
                "no_perils_motor_premium_rm": (
                    str(
                        e["no_perils_net_motor_premium"]
                        if (e["has_discount"] and (e.get("no_perils_discount_amount") or ZERO) > ZERO)
                        else e["no_perils_motor_premium"]
                    )
                    if (inc_np and e.get("has_no_perils_option"))
                    else None
                ),
                "no_perils_total_payable_rm": (
                    str(e["no_perils_final_payable"])
                    if (inc_np and e.get("has_no_perils_option") and fixed_pos)
                    else None
                ),
                "no_perils_final_payable_rm": (
                    str(e["no_perils_final_payable"])
                    if (inc_np and e.get("has_no_perils_option"))
                    else None
                ),
                "towing_limit": e["towing_limit"] if opts.get("include_specs") else None,
                "betterment_waiver": e["betterment"] if opts.get("include_specs") else None,
                "excess_rm": str(e["excess"]) if opts.get("include_specs") else None,
                "addons_and_perils": e["perils"] if opts.get("include_perils") else [],
                "advantage_note": e["notes"] or None,
            }
            for e in fact_pack["entries"]
        ],
    }


def generate_ai_teaser(
    fact_pack: dict[str, Any],
    *,
    options: dict[str, Any] | None = None,
    instruction: str = "",
    current_draft: str | None = None,
    example_output: str | None = None,
    previous_variants: list[str] | None = None,
    regenerate: bool = False,
    actor_user_id: str | None = None,
    fallback_text: str | None = None,
) -> dict[str, Any]:
    """Generate or rewrite a WhatsApp teaser via Gemini using only verified Fact Pack numbers."""
    opts = normalize_teaser_options(options)
    baseline = fallback_text or render_builtin_teaser(fact_pack, opts)

    lang_desc = {
        "en": "Clear Malaysian Business English",
        "bm": "Natural Bahasa Melayu",
        "manglish": "Friendly Malaysian casual English/Manglish",
        "zh": "Clear Simplified Chinese (中文) with RM amounts and English insurer/plate names",
        "en_bm": "Bilingual English + Bahasa Melayu",
    }[opts["language"]]

    sys_prompt = (
        "You write WhatsApp motor insurance messages for Risk-Locker Malaysia.\n"
        "STRICT RULES:\n"
        "1. Use ONLY exact numbers, RM amounts, insurer names, plate number, and facts present in the JSON Fact Pack.\n"
        "2. NEVER recalculate, invent, round, or alter any RM amount. Format money as `RM 1,234.50`.\n"
        "3. Use WhatsApp markdown only (*bold*, _italic_). No HTML, no markdown headers (#), no code fences.\n"
        "4. Respect quote_mode: if 'single', write as a direct single-insurer proposal (no numbered comparison list). "
        "If 'multi', present a clean comparison across all entries in options.\n"
        "5. If roadtax_mode is 'hide' or roadtax_and_runner_total_rm is null, do NOT mention roadtax or RM 0.00. "
        "When roadtax_included_in_total_label is present, clearly indicate that Total Payable includes Roadtax / Runner Fee.\n"
        "6. If discount_rm is null, do NOT mention discounts.\n"
        "7. If include_no_perils is true and any option has no_perils_motor_premium_rm, NEVER mix no-perils figures inside "
        "the main insurer breakdown. Instead, add a SEPARATE section after the main insurer comparison introduced naturally "
        "in the requested tone & language (e.g. 'In case you are interested in purchasing basic motor insurance only without "
        "add-ons/perils...'), listing each insurer's exact no_perils_motor_premium_rm (and no_perils_total_payable_rm when "
        "present) highlighted in *bold*. Always highlight Motor Insurance and Total Payable in *bold*. If include_no_perils is "
        "false or null, NEVER mention a no-perils price.\n"
        "8. Return ONLY the final WhatsApp message text ready to send."
    )

    prompt_parts: list[str] = [
        f"Style format: {opts['format']} | Tone: {opts['tone']} | Audience: {opts['audience']}",
        f"Language: {lang_desc} | Emoji level: {opts['emoji_level']} | CTA mode: {opts['cta_mode']}",
        f"Verified Fact Pack JSON:\n{json.dumps(_fact_pack_for_prompt(fact_pack, opts), ensure_ascii=False)}",
    ]
    if example_output and example_output.strip():
        prompt_parts.append(
            "Follow the rhythm, structure, and voice of this reference style example "
            "(adapt all names, plates, and numbers strictly from the Fact Pack):\n"
            f"---\n{example_output.strip()[:1500]}\n---"
        )
    if current_draft and current_draft.strip():
        prompt_parts.append(f"Current draft to refine/rewrite:\n---\n{current_draft.strip()[:2500]}\n---")
    if instruction.strip():
        prompt_parts.append(f"User instruction: {instruction.strip()}")
    if opts["custom_instruction"]:
        prompt_parts.append(f"Saved style instruction: {opts['custom_instruction']}")
    if regenerate:
        prompt_parts.append(
            "REGENERATE: Produce a fresh phrasing/variation while keeping every Fact Pack number 100% identical."
        )
    if previous_variants:
        recent = "\n===\n".join(v.strip()[:600] for v in previous_variants[-2:] if v and v.strip())
        if recent:
            prompt_parts.append(f"Avoid repeating the exact wording of these prior drafts:\n{recent}")

    user_prompt = "\n\n".join(prompt_parts)
    temp = 0.65 if regenerate else 0.35

    ai_text = _call_gemini_text(
        system_instruction=sys_prompt,
        user_prompt=user_prompt,
        temperature=temp,
        max_output_tokens=1200,
        purpose="whatsapp_teaser",
        actor_user_id=actor_user_id,
    )

    if not ai_text:
        chosen_text = baseline
        fallback_msg = "AI rewrite unavailable right now; rendered using verified deterministic template."
        if regenerate:
            prior_set = {v.strip() for v in (previous_variants or []) if v and v.strip()}
            if current_draft and current_draft.strip():
                prior_set.add(current_draft.strip())
            alt_combos = [
                ("conversational", "friendly"),
                ("short_ping", "direct"),
                ("value_pitch", "friendly"),
                ("executive_points", "casual"),
                ("executive_points", "professional"),
                ("conversational", "casual"),
            ]
            for alt_fmt, alt_tone in alt_combos:
                cand_opts = {**opts, "format": alt_fmt, "tone": alt_tone}
                cand_text = render_builtin_teaser(fact_pack, cand_opts).strip()
                if cand_text and cand_text not in prior_set:
                    chosen_text = cand_text
                    fallback_msg = "AI is currently busy — generated an alternate verified layout."
                    break
            else:
                # Cycle to a non-identical layout if all presets already appeared
                for alt_fmt, alt_tone in alt_combos:
                    cand_text = render_builtin_teaser(fact_pack, {**opts, "format": alt_fmt, "tone": alt_tone}).strip()
                    if cand_text and cand_text != (current_draft or "").strip():
                        chosen_text = cand_text
                        fallback_msg = "AI is currently busy — generated an alternate verified layout."
                        break
        elif chosen_text.strip() == (current_draft or "").strip():
            fallback_msg = (
                "AI rewrite is busy right now — kept your current verified draft. "
                "Try again in a few seconds or switch Style/Language on the left."
            )

        ver = verify_teaser_numbers(chosen_text, fact_pack)
        return {
            "teaser_text": chosen_text,
            "ai_used": False,
            "ai_fallback_reason": fallback_msg,
            **ver,
        }

    cleaned = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", ai_text.strip(), flags=re.DOTALL).strip()
    ver = verify_teaser_numbers(cleaned, fact_pack)

    if not ver["math_verified"]:
        retry_prompt = (
            f"{user_prompt}\n\n"
            f"CORRECTION REQUIRED: Your previous draft failed numeric verification:\n"
            f"- {'; '.join(ver['math_warnings'])}\n"
            f"Fix ONLY the numbers/plate so every RM figure matches the Verified Fact Pack JSON exactly:\n"
            f"Previous draft:\n{cleaned}"
        )
        retry_text = _call_gemini_text(
            system_instruction=sys_prompt,
            user_prompt=retry_prompt,
            temperature=0.1,
            max_output_tokens=1200,
            purpose="whatsapp_teaser_verify_retry",
            actor_user_id=actor_user_id,
        )
        if retry_text:
            cleaned_retry = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", retry_text.strip(), flags=re.DOTALL).strip()
            ver_retry = verify_teaser_numbers(cleaned_retry, fact_pack)
            if ver_retry["math_verified"] or len(ver_retry["math_warnings"]) < len(ver["math_warnings"]):
                cleaned = cleaned_retry
                ver = ver_retry

    return {"teaser_text": cleaned, "ai_used": True, "ai_fallback_reason": None, **ver}


def _deterministic_compile_template(sample_text: str, fact_pack: dict[str, Any]) -> tuple[str, str]:
    """Deterministic fallback compiler that parameterizes sample_text into cross-ledger tokens."""
    tpl = sample_text.strip()
    replacements: list[tuple[str, str]] = []

    raw_plate_val = str(fact_pack["plate"] or "").strip()
    if raw_plate_val and raw_plate_val.upper() not in {"N/A", "NA", "TBA", "TBD", "NONE", "UNPLATED", "UNKNOWN"}:
        replacements.append((raw_plate_val, "{{plate}}"))
    if fact_pack["customer_name"]:
        replacements.append((fact_pack["customer_name"], "{{customer_name}}"))
    if fact_pack["vehicle_model"]:
        replacements.append((fact_pack["vehicle_model"], "{{vehicle_model}}"))
    if fact_pack["engine_cc"]:
        replacements.append((f"({fact_pack['engine_cc']})", ""))
        replacements.append((fact_pack["engine_cc"], "{{engine_cc}}"))
    if fact_pack["period"]:
        replacements.append((fact_pack["period"], "{{period}}"))
    if fact_pack["ncd_str"]:
        replacements.append((fact_pack["ncd_str"], "{{ncd}}"))
    if fact_pack["fixed_costs_total"] > ZERO:
        replacements.append((_fmt_rm(fact_pack["fixed_costs_total"]), "{{roadtax_runner_total}}"))

    replacements.sort(key=lambda pair: len(pair[0]), reverse=True)
    for literal, token in replacements:
        if literal:
            tpl = tpl.replace(literal, token)

    entries = fact_pack["entries"]
    if len(entries) == 1:
        e = entries[0]
        entry_reps = [
            (e["display_company_name"], "{{display_company_name}}"),
            (e["company_name"], "{{company_name}}"),
            (_fmt_rm(e["sum_insured"]), "{{sum_insured}}"),
            (e["valuation_type"], "{{valuation_type}}"),
            (_fmt_rm(e["final_payable"]), "{{final_payable}}"),
            (_fmt_rm(e["total_payable"]), "{{total_payable}}"),
            (_fmt_rm(e["motor_premium"]), "{{motor_premium}}"),
            (e["towing_limit"], "{{towing_limit}}"),
            (e["betterment"], "{{betterment}}"),
            (_fmt_rm(e["excess"]), "{{excess}}"),
        ]
        if e["has_discount"]:
            entry_reps.append((_fmt_rm(e["discount_amount"]), "{{discount_amount}}"))
        entry_reps.sort(key=lambda pair: len(pair[0]), reverse=True)
        for literal, token in entry_reps:
            if literal:
                tpl = tpl.replace(literal, token)

        # Universalize single-quote sample into {{entries_block}} + entry_block_body so it works for 1 OR N quotes
        entry_markers = (
            "{{display_company_name}}",
            "{{company_name}}",
            "{{final_payable}}",
            "{{total_payable}}",
            "{{net_total_payable}}",
            "{{sum_insured}}",
            "{{motor_premium}}",
            "{{net_motor_premium}}",
            "{{discount_amount}}",
            "{{towing_limit}}",
            "{{betterment}}",
            "{{excess}}",
        )
        tpl_lines = tpl.splitlines()
        entry_idxs = [i for i, ln in enumerate(tpl_lines) if any(tok in ln for tok in entry_markers)]
        if entry_idxs:
            first_i, last_i = entry_idxs[0], entry_idxs[-1]
            span = list(tpl_lines[first_i : last_i + 1])
            for idx_s, sln in enumerate(span):
                if "{{display_company_name}}" in sln or "{{company_name}}" in sln:
                    if "{{entry_prefix}}" not in sln and "{{index}}" not in sln:
                        if sln.lstrip().startswith("*"):
                            lead = sln[: len(sln) - len(sln.lstrip())]
                            rest = sln.lstrip()[1:]
                            span[idx_s] = f"{lead}*{{{{entry_prefix}}}}{rest}"
                        else:
                            lead = sln[: len(sln) - len(sln.lstrip())]
                            span[idx_s] = f"{lead}{{{{entry_prefix}}}}{sln.lstrip()}"
                    break
            entry_block = "\n".join(span)
            root_body = "\n".join(tpl_lines[:first_i] + ["{{entries_block}}"] + tpl_lines[last_i + 1 :])
            return root_body, entry_block
        return tpl, ""

    entry_block = (
        "*{{entry_prefix}}{{display_company_name}}{{rec_tag}}*\n"
        "   • Sum Insured: {{sum_insured}} ({{valuation_type}})\n"
        "   • Motor Insurance: {{motor_premium}}\n"
        "   • {{discount_line}}\n"
        "   • *TOTAL PAYABLE: {{final_payable}}*\n"
        "   • {{perils_line}}\n"
        "   • {{specs_line}}"
    )
    return (
        "🚗 *{{header_title}}*\n"
        "👤 {{customer_name}} | {{vehicle_line}}\n"
        "📅 {{period}} | NCD: {{ncd}}\n"
        "{{roadtax_line}}\n"
        "{{yoy_line}}\n\n"
        "{{entries_block}}\n\n"
        "{{recommended_summary}}\n"
        "{{cta_line}}",
        entry_block,
    )


def _scrub_leaked_identifiers(text: str, fact_pack: dict[str, Any]) -> str:
    """Ensure compiled templates never hardcode the source ledger's plate or customer name."""
    out = text
    plate = str(fact_pack.get("plate") or "").strip()
    cust = str(fact_pack.get("customer_name") or "").strip()
    if plate and len(plate) >= 3 and plate.upper() not in {"N/A", "NA", "TBA", "TBD", "NONE", "UNPLATED", "UNKNOWN"}:
        out = re.sub(re.escape(plate), "{{plate}}", out, flags=re.IGNORECASE)
    if cust and len(cust) >= 3:
        out = re.sub(re.escape(cust), "{{customer_name}}", out, flags=re.IGNORECASE)
    return out


def compile_style_to_template(
    sample_text: str,
    fact_pack: dict[str, Any],
    *,
    options: dict[str, Any] | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Compile a liked WhatsApp teaser into a reusable cross-ledger `{{token}}` blueprint."""
    opts = normalize_teaser_options(options)
    token_doc = ", ".join(f"{{{{{t['token']}}}}}" for t in ALLOWED_TEMPLATE_TOKENS)

    sys_prompt = (
        "You convert a sample WhatsApp motor insurance teaser into a reusable cross-ledger template.\n"
        "Return ONLY valid JSON with keys: `template_body` (string), `entry_block_body` (string), `style_summary` (string).\n"
        f"Allowed placeholders ONLY: {token_doc}\n"
        "Rules:\n"
        "1. NEVER leave any customer name, plate number, vehicle model, coverage date, or RM amount hardcoded.\n"
        "2. ALWAYS make the template universal for BOTH 1 quotation and multiple quotations: put the repeating insurer "
        "section inside `entry_block_body` using `{{entry_prefix}}{{display_company_name}}{{rec_tag}}` and reference "
        "`{{entries_block}}` once inside `template_body`.\n"
        "3. Prefer `{{header_title}}` for the top heading so it adapts cleanly between single-quote and multi-quote ledgers.\n"
        "4. Put optional lines like `{{roadtax_line}}`, `{{yoy_line}}`, `{{perils_line}}`, `{{specs_line}}`, `{{discount_line}}`, "
        "`{{recommended_summary}}`, `{{cta_line}}` on their own lines so they auto-hide when not applicable on other ledgers."
    )
    user_prompt = (
        f"Quote mode of sample: {fact_pack['quote_mode']}\n"
        f"Source Ledger Context:\n{json.dumps(_fact_pack_for_prompt(fact_pack, opts), ensure_ascii=False)}\n\n"
        f"Liked Sample Message:\n---\n{sample_text.strip()[:3000]}\n---"
    )

    raw_resp = _call_gemini_text(
        system_instruction=sys_prompt,
        user_prompt=user_prompt,
        temperature=0.1,
        max_output_tokens=1200,
        response_mime_type="application/json",
        purpose="whatsapp_template_compile",
        actor_user_id=actor_user_id,
    )

    template_body = ""
    entry_block_body = ""
    style_summary = "Compiled from liked message style"
    used_ai = False

    if raw_resp:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_resp.strip(), flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and isinstance(parsed.get("template_body"), str) and parsed["template_body"].strip():
                template_body = _scrub_leaked_identifiers(parsed["template_body"].strip(), fact_pack)
                entry_block_body = _scrub_leaked_identifiers(str(parsed.get("entry_block_body") or "").strip(), fact_pack)
                style_summary = str(parsed.get("style_summary") or style_summary).strip()[:200]
                used_ai = True
        except (ValueError, TypeError):
            used_ai = False

    if not used_ai:
        template_body, entry_block_body = _deterministic_compile_template(sample_text, fact_pack)
        template_body = _scrub_leaked_identifiers(template_body, fact_pack)
        entry_block_body = _scrub_leaked_identifiers(entry_block_body, fact_pack)

    detected_tokens = sorted(
        {t for t in _TOKEN_RE.findall(template_body + "\n" + entry_block_body) if t in ALLOWED_TOKEN_SET}
    )
    test_preview = render_blueprint(template_body, entry_block_body, fact_pack, opts)
    return {
        "template_body": template_body,
        "entry_block_body": entry_block_body,
        "style_summary": style_summary,
        "used_ai": used_ai,
        "detected_tokens": detected_tokens,
        "test_rendered_preview": test_preview,
    }
