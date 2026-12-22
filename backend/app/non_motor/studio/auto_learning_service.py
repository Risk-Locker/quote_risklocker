"""Option A silent auto-learning from staff Fix/Keep + Option B plain-English AI Rule Coach & 1-click class discovery."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.non_motor.comparison.blueprint_diff_engine import _norm_equiv_token, _resolve_raw_value_and_prov
from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
from app.non_motor.models import VALID_SLOTS, utcnow
from app.non_motor.sessions.session_crud_service import get_active_session, get_session_detail
from app.non_motor.studio.studio_service import (
    create_insurance_class,
    create_template_row,
    create_template_section,
    get_studio_bootstrap,
    slugify_key,
)
from app.non_motor.studio_models import (
    VALID_PATTERN_TYPES,
    NonMotorInsuranceClass,
    NonMotorInsurerProfile,
    NonMotorLearnedPattern,
)
from app.services.ai_fleet_gateway import get_fleet_gateway
from app.shared.gemini_parts import extract_json_object

_DISABLE_PHRASES = (
    "wrong rule", "stop using", "disable", "turn off", "delete this", "remove this",
    "don't use", "dont use", "not right", "no longer", "ignore this rule", "reject this",
)


def _active_docs_map(sess: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for doc in getattr(sess, "documents", None) or []:
        if getattr(doc, "deleted_at", None) is None and getattr(doc, "slot", None) in VALID_SLOTS:
            out[doc.slot] = doc
    return out


def _resolve_class_and_profile_ids(db: Session, sess: Any, doc: Any) -> tuple[str | None, str | None, str]:
    first_slug = (list(getattr(sess, "class_ids", None) or []) or [None])[0]
    cls_row = db.scalar(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.slug == first_slug)) if first_slug else None
    meta = doc.extraction_meta if (doc is not None and isinstance(doc.extraction_meta, dict)) else {}
    fp = meta.get("structural_fingerprint") if isinstance(meta.get("structural_fingerprint"), dict) else {}
    ins_slug = str(fp.get("insurer_slug") or "").strip().lower()
    prof_row = db.scalar(select(NonMotorInsurerProfile).where(NonMotorInsurerProfile.slug == ins_slug)) if ins_slug else None
    layout_sig = str(fp.get("layout_signature") or "").strip()[:160]
    return (str(cls_row.id) if cls_row else None), (str(prof_row.id) if prof_row else None), layout_sig


def record_auto_learn_from_fix(
    db: Session,
    sess: Any,
    *,
    row_key: str,
    fixed_values: dict[str, str | None],
    note: str | None = None,
    actor_email: str | None = None,
) -> list[str]:
    """Option A: Silently learn an immediately active layout correction from a staff Fix."""
    docs = _active_docs_map(sess)
    saved_ids: list[str] = []
    for slot, raw_new in (fixed_values or {}).items():
        if slot not in VALID_SLOTS:
            continue
        new_val = str(raw_new or "").strip()
        if not new_val:
            continue
        doc = docs.get(slot)
        payload = doc.extracted_payload if (doc is not None and isinstance(doc.extracted_payload, dict)) else {}
        orig_val, prov = _resolve_raw_value_and_prov(payload, row_key)
        snippet = str(prov.get("evidence_quote") or "").strip()[:240]
        class_id, profile_id, layout_sig = _resolve_class_and_profile_ids(db, sess, doc)

        existing = db.scalar(
            select(NonMotorLearnedPattern).where(
                NonMotorLearnedPattern.pattern_type == "correction_example",
                NonMotorLearnedPattern.producer_signature == layout_sig,
                NonMotorLearnedPattern.class_id == class_id,
                NonMotorLearnedPattern.field_key == row_key,
            )
        )
        instr = (str(note or "").strip() or f"For this PDF layout, `{row_key}` should be read as `{new_val}` (not `{orig_val or 'empty'}`).")[:1500]
        now_iso = utcnow().isoformat()
        if existing is not None:
            ev = dict(existing.sample_evidence or {})
            history = list(ev.get("revision_history") or [])
            if ev.get("human_after") and ev.get("human_after") != new_val:
                history.append({"title": existing.title, "instruction": existing.instruction, "human_after": ev.get("human_after"), "revised_by": actor_email, "revised_at": now_iso})
            ev.update({
                "auto_learned": True, "source": "auto_staff_fix", "ai_before": orig_val, "human_after": new_val,
                "pdf_snippet": snippet, "session_id": str(sess.id), "slot": slot,
                "hit_count": int(ev.get("hit_count") or 1) + 1, "revision_history": history[-10:],
            })
            existing.instruction = instr
            existing.sample_evidence = ev
            existing.status = "approved"
            existing.approved_by_email = actor_email
            existing.updated_at = utcnow()
            flag_modified(existing, "sample_evidence")
            saved_ids.append(str(existing.id))
        else:
            row = NonMotorLearnedPattern(
                insurer_profile_id=profile_id, class_id=class_id, producer_signature=layout_sig,
                pattern_type="correction_example", field_key=row_key,
                title=f"Auto-Fix: {row_key}"[:180], instruction=instr,
                sample_evidence={
                    "auto_learned": True, "source": "auto_staff_fix", "ai_before": orig_val, "human_after": new_val,
                    "pdf_snippet": snippet, "session_id": str(sess.id), "slot": slot,
                    "hit_count": 1, "revision_history": [],
                },
                status="approved", created_by_email=actor_email, approved_by_email=actor_email,
            )
            db.add(row)
            db.flush()
            saved_ids.append(str(row.id))
    return saved_ids


def record_auto_learn_from_keep(
    db: Session,
    sess: Any,
    *,
    row_key: str,
    actor_email: str | None = None,
) -> str | None:
    """Option A: Silently learn an equivalence pair when staff click Keep on a differing wording."""
    docs = _active_docs_map(sess)
    base_doc = docs.get("existing_policy")
    target_doc = docs.get("renewal_policy") or docs.get("renewal_quotation")
    if base_doc is None or target_doc is None:
        return None
    left_raw, _ = _resolve_raw_value_and_prov(base_doc.extracted_payload or {}, row_key)
    right_raw, _ = _resolve_raw_value_and_prov(target_doc.extracted_payload or {}, row_key)
    ln, rn = _norm_equiv_token(left_raw), _norm_equiv_token(right_raw)
    if not left_raw or not right_raw or not ln or not rn or ln == rn:
        return None

    class_id, profile_id, layout_sig = _resolve_class_and_profile_ids(db, sess, target_doc)
    candidates = list(db.scalars(select(NonMotorLearnedPattern).where(
        NonMotorLearnedPattern.pattern_type == "clause_alias",
        NonMotorLearnedPattern.field_key == row_key,
    )).all())
    for cand in candidates:
        ev = dict(cand.sample_evidence or {})
        el, er = str(ev.get("left_norm") or ""), str(ev.get("right_norm") or "")
        if (el == ln and er == rn) or (el == rn and er == ln):
            ev["hit_count"] = int(ev.get("hit_count") or 1) + 1
            cand.sample_evidence = ev
            cand.status = "approved"
            cand.approved_by_email = actor_email
            cand.updated_at = utcnow()
            flag_modified(cand, "sample_evidence")
            return str(cand.id)

    row = NonMotorLearnedPattern(
        insurer_profile_id=profile_id, class_id=class_id, producer_signature=layout_sig,
        pattern_type="clause_alias", field_key=row_key,
        title=f"Same Meaning: {row_key}"[:180],
        instruction=f'Treat "{left_raw[:100]}" and "{right_raw[:100]}" as equivalent for `{row_key}`.',
        sample_evidence={
            "auto_learned": True, "source": "auto_staff_keep",
            "left_raw": left_raw[:250], "right_raw": right_raw[:250],
            "left_norm": ln[:250], "right_norm": rn[:250],
            "session_id": str(sess.id), "hit_count": 1, "revision_history": [],
        },
        status="approved", created_by_email=actor_email, approved_by_email=actor_email,
    )
    db.add(row)
    db.flush()
    return str(row.id)


def load_approved_equivalences(db: Session, *, class_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """Read-only fetch of approved equivalence wording pairs for comparison suppression."""
    rows = list(db.scalars(select(NonMotorLearnedPattern).where(
        NonMotorLearnedPattern.pattern_type == "clause_alias",
        NonMotorLearnedPattern.status == "approved",
    )).all())
    allowed = {str(cid) for cid in (class_ids or []) if cid}
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.class_id and allowed and str(r.class_id) not in allowed:
            continue
        ev = r.sample_evidence if isinstance(r.sample_evidence, dict) else {}
        if ev.get("left_norm") and ev.get("right_norm"):
            out.append({
                "id": str(r.id),
                "field_key": r.field_key,
                "left_norm": str(ev["left_norm"]),
                "right_norm": str(ev["right_norm"]),
            })
    return out


def _call_coach_llm(prompt: str, *, actor_user_id: str | None) -> dict[str, Any] | None:
    try:
        res = get_fleet_gateway().execute_gemini_request(
            payload={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1024, "responseMimeType": "application/json"},
            },
            purpose="non_motor_studio_coach",
            filename="studio_rule_coach",
            actor_user_id=actor_user_id,
            timeout_seconds=35.0,
            max_attempts=2,
            max_wait_seconds=45.0,
            parse_fn=lambda d: extract_json_object(d) or None,
        )
        return res if isinstance(res, dict) else None
    except Exception:
        return None


def _is_disable_intent(text: str) -> bool:
    low = " ".join(str(text or "").lower().split())
    return any(p in low for p in _DISABLE_PHRASES)


def coach_learned_pattern(
    db: Session,
    pattern_id: str,
    *,
    feedback: str,
    actor_email: str | None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Option B: Let anyone explain in plain English why a rule is wrong or how to change it."""
    clean_fb = str(feedback or "").strip()[:1500]
    if not clean_fb:
        raise AppError("Please explain in plain English what should change about this rule.", 400)
    row = db.get(NonMotorLearnedPattern, pattern_id)
    if row is None:
        raise AppError("Learned rule not found.", 404)

    prompt = (
        "You are a friendly insurance AI rule coach. A non-technical user (think of a 14-year-old) is telling you "
        "what is wrong with an existing rule or how to change it.\n"
        f"Current rule:\n{json.dumps({'title': row.title, 'pattern_type': row.pattern_type, 'field_key': row.field_key, 'instruction': row.instruction, 'status': row.status}, ensure_ascii=False)}\n"
        f"User feedback: {clean_fb!r}\n\n"
        "Decide whether to `disable` the rule (if they say it's wrong / stop using / delete / turn off) or `update` it with a clear, exact rewritten rule.\n"
        "Write `ai_reply` in 1-2 super simple, reassuring sentences confirming what you changed.\n"
        'Return strict JSON: {"action": "update"|"disable", "title": string, "instruction": string, '
        '"field_key": string|null, "pattern_type": "layout_map"|"field_hint"|"clause_alias"|"correction_example", "ai_reply": string}'
    )
    llm_out = _call_coach_llm(prompt, actor_user_id=actor_user_id)
    if isinstance(llm_out, dict) and llm_out.get("action") in ("update", "disable"):
        action = str(llm_out["action"])
        new_title = str(llm_out.get("title") or row.title).strip()[:180]
        new_instr = str(llm_out.get("instruction") or clean_fb).strip()[:1500]
        new_fk = (str(llm_out.get("field_key") or "").strip()[:80] or None) if "field_key" in llm_out else row.field_key
        cand_pt = str(llm_out.get("pattern_type") or row.pattern_type).strip().lower()
        new_pt = cand_pt if cand_pt in VALID_PATTERN_TYPES else row.pattern_type
        ai_reply = str(llm_out.get("ai_reply") or "Got it! I updated this rule for you.").strip()[:400]
    else:
        action = "disable" if _is_disable_intent(clean_fb) else "update"
        new_title, new_instr, new_fk, new_pt = row.title, (row.instruction if action == "disable" else clean_fb), row.field_key, row.pattern_type
        ai_reply = (
            "Got it — I turned this rule off so the AI will stop using it on future PDFs."
            if action == "disable"
            else "Got it — I updated this rule using your plain-English note and turned it back on."
        )

    ev = dict(row.sample_evidence or {})
    history = list(ev.get("revision_history") or [])
    history.append({
        "title": row.title, "instruction": row.instruction, "status": row.status,
        "feedback": clean_fb, "revised_by": actor_email, "revised_at": utcnow().isoformat(),
    })
    ev["revision_history"] = history[-15:]
    ev["last_coach_reply"] = ai_reply
    row.title = new_title
    row.instruction = new_instr
    row.field_key = new_fk
    row.pattern_type = new_pt
    row.status = "rejected" if action == "disable" else "approved"
    if row.status == "approved":
        row.approved_by_email = actor_email
    row.sample_evidence = ev
    row.updated_at = utcnow()
    flag_modified(row, "sample_evidence")
    db.commit()
    return {"ai_reply": ai_reply, "action": action, "pattern_id": str(row.id), "studio": get_studio_bootstrap(db)}


def coach_new_learned_pattern(
    db: Session,
    *,
    feedback: str,
    insurer_profile_id: str | None = None,
    class_id: str | None = None,
    actor_email: str | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Option B: Turn a plain-English explanation into a structured active AI rule."""
    clean_fb = str(feedback or "").strip()[:1500]
    if not clean_fb:
        raise AppError("Please type what you want the AI to remember.", 400)
    prompt = (
        "You are a friendly insurance AI rule coach. A user wants to teach the system a new rule in plain English:\n"
        f"{clean_fb!r}\n\n"
        "Convert it into a clear, short rule (`title`, `instruction`, optional `field_key`, `pattern_type`). "
        "Write `ai_reply` in 1-2 simple sentences confirming what the AI will do from now on.\n"
        'Return strict JSON: {"title": string, "instruction": string, "field_key": string|null, '
        '"pattern_type": "layout_map"|"field_hint"|"clause_alias"|"correction_example", "ai_reply": string}'
    )
    llm_out = _call_coach_llm(prompt, actor_user_id=actor_user_id)
    if isinstance(llm_out, dict) and llm_out.get("instruction"):
        title = str(llm_out.get("title") or clean_fb[:60]).strip()[:180]
        instr = str(llm_out["instruction"]).strip()[:1500]
        fk = str(llm_out.get("field_key") or "").strip()[:80] or None
        cand_pt = str(llm_out.get("pattern_type") or "field_hint").strip().lower()
        pt = cand_pt if cand_pt in VALID_PATTERN_TYPES else "field_hint"
        ai_reply = str(llm_out.get("ai_reply") or "Got it! I saved this rule and will follow it on matching PDFs.").strip()[:400]
    else:
        title = clean_fb[:72]
        instr = clean_fb
        fk = None
        pt = "field_hint"
        ai_reply = "Got it! I saved your plain-English rule and turned it on for future PDFs."

    row = NonMotorLearnedPattern(
        insurer_profile_id=insurer_profile_id or None, class_id=class_id or None,
        producer_signature="", pattern_type=pt, field_key=fk, title=title, instruction=instr,
        sample_evidence={"coached_in_plain_english": True, "original_feedback": clean_fb, "last_coach_reply": ai_reply, "hit_count": 0, "revision_history": []},
        status="approved", created_by_email=actor_email, approved_by_email=actor_email,
    )
    db.add(row)
    db.commit()
    return {"ai_reply": ai_reply, "pattern_id": str(row.id), "studio": get_studio_bootstrap(db)}


def create_class_from_session(
    db: Session,
    session_id: str,
    *,
    class_name: str | None = None,
    actor_email: str | None = None,
) -> dict[str, Any]:
    """1-click onboard a newly discovered insurance class + sections/rows straight from a session."""
    _ = actor_email
    sess = get_active_session(db, session_id)
    docs = _active_docs_map(sess)
    anchor_doc = docs.get("existing_policy") or docs.get("renewal_quotation") or docs.get("renewal_policy")
    discovered_name = str(class_name or "").strip()
    if not discovered_name and anchor_doc and isinstance(anchor_doc.extraction_meta, dict):
        fp = anchor_doc.extraction_meta.get("structural_fingerprint") or {}
        discovered_name = str(fp.get("unregistered_class_name") or "").strip()
    if not discovered_name:
        discovered_name = str(sess.policy_class or "Discovered Commercial Class").strip()

    slug = slugify_key(discovered_name, fallback="discovered_class")
    existing = db.scalar(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.slug == slug))
    if existing is None:
        create_insurance_class(db, name=discovered_name, slug=slug, category_group="commercial", description=f"Auto-discovered from session '{sess.title}'.")
        cls_obj = db.scalar(select(NonMotorInsuranceClass).where(NonMotorInsuranceClass.slug == slug))
    else:
        cls_obj = existing

    # Add universal policy identity/location/financials + discovered dynamic_sections as real template sections/rows
    if cls_obj is not None:
        if existing is None:
            u_boot = create_template_section(db, class_id=str(cls_obj.id), title="Policy Basics & Totals", section_kind="scalar_fields")
            u_cls = next((c for c in u_boot["classes"] if c["id"] == str(cls_obj.id)), None)
            u_sec = next((s for s in (u_cls or {}).get("sections", []) if s["slug"] == "policy_basics_totals"), None)
            if u_sec is not None:
                for lbl, fkey, vtype, must_chk, cmode in (
                    ("Insured Name", "insured_name", "text", True, "party"),
                    ("Policy Period", "policy_period", "date_period", True, "period_continuity"),
                    ("Risk Location", "risk_location", "text", True, "address"),
                    ("Total Sum Insured", "total_sum_insured", "money", True, "money_delta"),
                    ("Gross Premium", "gross_premium", "money", True, "money_delta"),
                    ("Total Payable", "total_payable", "money", True, "money_delta"),
                ):
                    create_template_row(
                        db, section_id=u_sec["id"], label=lbl, field_key=fkey,
                        value_type=vtype, is_must_check=must_chk, compare_mode=cmode, hide_when_empty=True,
                    )
        seen_sec_slugs: set[str] = set()
        for doc in docs.values():
            payload = doc.extracted_payload if isinstance(doc.extracted_payload, dict) else {}
            for sec in payload.get("dynamic_sections") or []:
                if not isinstance(sec, dict):
                    continue
                stitle = str(sec.get("section_title") or "Discovered Details").strip()[:120]
                sslug = slugify_key(stitle, fallback="discovered_details")
                if sslug in seen_sec_slugs:
                    continue
                seen_sec_slugs.add(sslug)
                boot = create_template_section(db, class_id=str(cls_obj.id), title=stitle, section_kind="scalar_fields")
                created_cls = next((c for c in boot["classes"] if c["id"] == str(cls_obj.id)), None)
                created_sec = next((s for s in (created_cls or {}).get("sections", []) if s["slug"] == sslug), None)
                if created_sec is not None:
                    seen_labels: set[str] = set()
                    for r in (sec.get("rows") or [])[:20]:
                        lbl = str((r or {}).get("label") or "").strip()[:120]
                        if lbl and lbl.lower() not in seen_labels:
                            seen_labels.add(lbl.lower())
                            create_template_row(db, section_id=created_sec["id"], label=lbl, value_type="text", hide_when_empty=True)

        cur_ids = list(getattr(sess, "class_ids", None) or [])
        if slug not in cur_ids:
            sess.class_ids = [*cur_ids, slug]
            flag_modified(sess, "class_ids")
        sess.policy_class = discovered_name[:80]
        sess.updated_at = utcnow()
        db.flush()
        sync_session_ledger_fields(db, sess)
        db.commit()

    return {
        "created_class": {"id": str(cls_obj.id), "slug": cls_obj.slug, "name": cls_obj.name} if cls_obj else None,
        "studio": get_studio_bootstrap(db),
        "session": get_session_detail(db, session_id),
    }
