"""Chronological multi-year timeline auto-linker & Verification Gate confidence rules."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.non_motor.clients.client_portfolio_service import normalize_brn, normalize_client_name
from app.non_motor.comparison.semantic_matcher import classify_soft_text_match
from app.non_motor.domain.policy_identifiers import normalize_policy_no
from app.non_motor.ledger.cycle_and_stage_helper import (
    archive_session_record,
    find_cycle_policy_conflict,
)
from app.non_motor.models import NonMotorClient, NonMotorPolicyProgram, NonMotorSession

_CORP_STOP_TOKENS = frozenset({"sdn", "bhd", "berhad", "sendirian", "plt", "enterprise", "ent", "trading", "co", "the", "of", "and"})


def _name_tokens(raw: str | None) -> set[str]:
    norm = normalize_client_name(raw)
    if not norm:
        return set()
    toks = {t for t in norm.split() if t not in _CORP_STOP_TOKENS}
    return toks or set(norm.split())


def _jaccard_overlap(a: str | None, b: str | None) -> float:
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def _insurers_match(
    existing_ins: str | None,
    candidate_ins: str | None,
    insurer_profiles: list[dict[str, Any]] | None,
) -> bool:
    if not existing_ins or not candidate_ins:
        return True
    verdict, _reason = classify_soft_text_match(
        existing_ins,
        candidate_ins,
        field_key="insurer",
        compare_mode="party",
        insurer_profiles=insurer_profiles,
    )
    return verdict == "match"


def relink_program_chronology(db: Session, program_id: str) -> list[NonMotorSession]:
    """Chain all non-deleted cycles under a Policy Program chronologically (oldest -> newest)."""
    sessions = list(
        db.scalars(
            select(NonMotorSession).where(
                NonMotorSession.program_id == program_id,
                NonMotorSession.deleted_at.is_(None),
            )
        ).all()
    )
    if not sessions:
        return []
    sessions.sort(
        key=lambda s: (
            s.existing_period_from or s.existing_period_to or date(1900, 1, 1),
            str(s.created_at or ""),
        )
    )
    for idx, sess in enumerate(sessions):
        if sess.existing_period_from:
            sess.cycle_year = sess.existing_period_from.year
        elif sess.existing_period_to:
            sess.cycle_year = sess.existing_period_to.year
        sess.previous_session_id = str(sessions[idx - 1].id) if idx > 0 else None

    latest = sessions[-1]
    if len(sessions) > 1 and not bool(getattr(latest, "is_historical_archive", False)) and (latest.workflow_stage or "") != "not_renewing":
        for older in sessions[:-1]:
            if not bool(getattr(older, "is_historical_archive", False)) and (older.workflow_stage or "") != "not_renewing":
                archive_session_record(older, reason="superseded_by_renewal")
    db.flush()
    return sessions


def _find_best_fuzzy_client(
    db: Session,
    insured_name: str,
    exclude_norm: str,
) -> tuple[NonMotorClient | None, float]:
    best: NonMotorClient | None = None
    best_score = 0.0
    for c in db.scalars(select(NonMotorClient).where(NonMotorClient.deleted_at.is_(None))).all():
        if c.normalized_name == exclude_norm:
            continue
        score = _jaccard_overlap(insured_name, c.display_name)
        if score > best_score:
            best_score = score
            best = c
    return best, best_score


def _evaluate_renewal_doc_routing(
    db: Session,
    *,
    target_slot: str,
    insured_name: str | None,
    norm_name: str,
    norm_brn: str | None,
    norm_pol: str | None,
    insurer_name: str | None,
    class_slug: str | None,
    period_from: date | None,
    insurer_profiles: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    active_sessions = list(
        db.scalars(
            select(NonMotorSession).where(
                NonMotorSession.deleted_at.is_(None),
                NonMotorSession.is_historical_archive.is_(False),
                NonMotorSession.workflow_stage != "not_renewing",
            )
        ).all()
    )
    candidate: NonMotorSession | None = None
    tier_reason = ""
    if norm_pol:
        for s in active_sessions:
            if s.existing_policy_no_norm == norm_pol:
                candidate = s
                tier_reason = f"Exact Policy No. match ({s.existing_policy_no})."
                break
    if candidate is None and (norm_brn or norm_name):
        exact_client: NonMotorClient | None = None
        if norm_brn:
            exact_client = db.scalar(
                select(NonMotorClient).where(NonMotorClient.brn_or_nric == norm_brn, NonMotorClient.deleted_at.is_(None))
            )
        if exact_client is None and norm_name:
            exact_client = db.scalar(
                select(NonMotorClient).where(NonMotorClient.normalized_name == norm_name, NonMotorClient.deleted_at.is_(None))
            )
        if exact_client is not None:
            for s in active_sessions:
                if str(s.client_id or "") != str(exact_client.id):
                    continue
                same_cls = not class_slug or not s.policy_class or class_slug.lower() in s.policy_class.lower() or class_slug in (getattr(s, "class_ids", None) or [])
                if same_cls and period_from and s.existing_period_to:
                    gap = (period_from - s.existing_period_to).days
                    if 0 <= gap <= 2:
                        candidate = s
                        tier_reason = f"Exact client, class & contiguous renewal dates ({s.existing_period_to.isoformat()} → {period_from.isoformat()})."
                        break

    if candidate is not None:
        if not _insurers_match(candidate.insurer_name, insurer_name, insurer_profiles):
            return {
                "confidence": "medium",
                "action": "needs_verification",
                "target_slot": target_slot,
                "matched_client_id": str(candidate.client_id) if candidate.client_id else None,
                "matched_program_id": str(candidate.program_id) if candidate.program_id else None,
                "matched_session_id": str(candidate.id),
                "should_archive": False,
                "reason": f"Insurer changed from '{candidate.insurer_name}' to '{insurer_name}' — please confirm if this renews the same policy.",
            }
        return {
            "confidence": "high",
            "action": "attach_slot",
            "target_slot": target_slot,
            "matched_client_id": str(candidate.client_id) if candidate.client_id else None,
            "matched_program_id": str(candidate.program_id) if candidate.program_id else None,
            "matched_session_id": str(candidate.id),
            "should_archive": False,
            "reason": tier_reason,
        }

    # Fuzzy suggestion fallback — NEVER auto-merge!
    best_sess: NonMotorSession | None = None
    best_score = 0.0
    if insured_name:
        for s in active_sessions:
            sc = _jaccard_overlap(insured_name, s.insured_name or s.title)
            if sc > best_score:
                best_score = sc
                best_sess = s
    if best_sess is not None and best_score >= 0.55:
        return {
            "confidence": "medium",
            "action": "needs_verification",
            "target_slot": target_slot,
            "matched_client_id": str(best_sess.client_id) if best_sess.client_id else None,
            "matched_program_id": str(best_sess.program_id) if best_sess.program_id else None,
            "matched_session_id": str(best_sess.id),
            "should_archive": False,
            "reason": f"Similar company name to '{best_sess.insured_name or best_sess.title}' — please confirm link before filing.",
        }
    return {
        "confidence": "low",
        "action": "needs_verification",
        "target_slot": target_slot,
        "matched_client_id": None,
        "matched_program_id": None,
        "matched_session_id": None,
        "should_archive": False,
        "reason": "Could not find the matching existing policy — confirm link or create as new.",
    }


def evaluate_intake_routing(
    db: Session,
    *,
    detected_doc_role: str,
    insured_name: str | None,
    brn_or_nric: str | None,
    policy_no: str | None,
    insurer_name: str | None,
    class_slug: str | None,
    period_from: date | None,
    period_to: date | None,
    risk_location_short: str | None,
    insurer_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Decide whether an intake PDF can auto-file or must pause in Verification Gate."""
    _ = risk_location_short
    norm_name = normalize_client_name(insured_name)
    norm_brn = normalize_brn(brn_or_nric)
    norm_pol = normalize_policy_no(policy_no)

    if not norm_name and not norm_pol:
        return {
            "confidence": "low",
            "action": "needs_verification",
            "target_slot": "existing_policy",
            "matched_client_id": None,
            "matched_program_id": None,
            "matched_session_id": None,
            "should_archive": detected_doc_role == "past_policy",
            "reason": "Could not read company name or policy number — please confirm where to file.",
        }
    if not period_from and not period_to:
        return {
            "confidence": "low",
            "action": "needs_verification",
            "target_slot": "renewal_quotation" if detected_doc_role == "renewal_quote" else "existing_policy",
            "matched_client_id": None,
            "matched_program_id": None,
            "matched_session_id": None,
            "should_archive": detected_doc_role == "past_policy",
            "reason": "Missing policy dates — please confirm which year/deal this belongs to.",
        }

    if detected_doc_role in ("renewal_quote", "issued_renewal_policy"):
        slot = "renewal_quotation" if detected_doc_role == "renewal_quote" else "renewal_policy"
        return _evaluate_renewal_doc_routing(
            db,
            target_slot=slot,
            insured_name=insured_name,
            norm_name=norm_name,
            norm_brn=norm_brn,
            norm_pol=norm_pol,
            insurer_name=insurer_name,
            class_slug=class_slug,
            period_from=period_from,
            insurer_profiles=insurer_profiles,
        )

    # past_policy or active_existing_policy
    should_archive = detected_doc_role == "past_policy"
    if norm_pol:
        conflict = find_cycle_policy_conflict(db, session_id="", norm_policy_no=norm_pol, period_to=period_to)
        if conflict is not None:
            return {
                "confidence": "medium",
                "action": "needs_verification",
                "target_slot": "existing_policy",
                "matched_client_id": str(conflict.client_id) if conflict.client_id else None,
                "matched_program_id": str(conflict.program_id) if conflict.program_id else None,
                "matched_session_id": str(conflict.id),
                "should_archive": should_archive,
                "reason": f"A policy for {policy_no} with expiry {period_to or 'same date'} already exists ('{conflict.title}').",
            }

    exact_client: NonMotorClient | None = None
    if norm_brn:
        exact_client = db.scalar(
            select(NonMotorClient).where(NonMotorClient.brn_or_nric == norm_brn, NonMotorClient.deleted_at.is_(None))
        )
    if exact_client is None and norm_name:
        exact_client = db.scalar(
            select(NonMotorClient).where(NonMotorClient.normalized_name == norm_name, NonMotorClient.deleted_at.is_(None))
        )

    matched_prog: NonMotorPolicyProgram | None = None
    if norm_pol:
        matched_prog = db.scalar(
            select(NonMotorPolicyProgram).where(
                NonMotorPolicyProgram.master_policy_no_norm == norm_pol,
                NonMotorPolicyProgram.deleted_at.is_(None),
            )
        )
    if matched_prog is not None and not _insurers_match(matched_prog.insurer_name, insurer_name, insurer_profiles):
        return {
            "confidence": "medium",
            "action": "needs_verification",
            "target_slot": "existing_policy",
            "matched_client_id": str(matched_prog.client_id) if matched_prog.client_id else (str(exact_client.id) if exact_client else None),
            "matched_program_id": str(matched_prog.id),
            "matched_session_id": None,
            "should_archive": should_archive,
            "reason": f"Insurer changed from '{matched_prog.insurer_name}' to '{insurer_name}' — please confirm before linking to this policy history.",
        }

    if exact_client is None and insured_name:
        fuzzy_client, fuzzy_score = _find_best_fuzzy_client(db, insured_name, norm_name)
        if fuzzy_client is not None and fuzzy_score >= 0.55:
            return {
                "confidence": "medium",
                "action": "needs_verification",
                "target_slot": "existing_policy",
                "matched_client_id": str(fuzzy_client.id),
                "matched_program_id": None,
                "matched_session_id": None,
                "should_archive": should_archive,
                "reason": f"Company name is very similar to existing client '{fuzzy_client.display_name}' — confirm link or create separate.",
            }

    reason_prefix = "Expired past-year policy filed in Archive" if should_archive else "Active policy filed in Renewal Ledger"
    if matched_prog is not None:
        return {
            "confidence": "high",
            "action": "create_cycle",
            "target_slot": "existing_policy",
            "matched_client_id": str(matched_prog.client_id) if matched_prog.client_id else (str(exact_client.id) if exact_client else None),
            "matched_program_id": str(matched_prog.id),
            "matched_session_id": None,
            "should_archive": should_archive,
            "reason": f"{reason_prefix} and linked to policy history ({matched_prog.program_name}).",
        }
    return {
        "confidence": "high",
        "action": "create_cycle",
        "target_slot": "existing_policy",
        "matched_client_id": str(exact_client.id) if exact_client else None,
        "matched_program_id": None,
        "matched_session_id": None,
        "should_archive": should_archive,
        "reason": f"{reason_prefix}.",
    }
