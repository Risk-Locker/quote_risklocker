"""Universal Plan Mode & Audited Side-by-Side Approval Executor for AI Copilot."""

from __future__ import annotations

import io
import zipfile
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.auth.rbac import can_manage_target
from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import (
    AuditEvent,
    BenefitConcept,
    CatalogOffering,
    CompanyBenefitCondition,
    CopilotActionPlan,
    CopilotArtifact,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    SecurityBan,
    SecurityPolicy,
    Session as SessionModel,
    TrackedVehicle,
    User,
    new_id,
)
from app.services.copilot_excel_service import COPILOT_EXPORTS_DIR
from app.services.copilot_file_service import resolve_stored_file_record

_ADMIN_ROLES = {Role.DEV.value, Role.ADMIN.value}

_CUSTOMER_ALLOWLIST = {
    "canonical_name",
    "entity_type",
    "id_type",
    "id_number",
    "new_brn",
    "old_brn",
    "phone",
    "email",
    "is_fleet",
}
_TENURE_ALLOWLIST = {
    "customer_name",
    "vehicle_no",
    "stage",
    "comment",
    "miss_reason",
    "loss_reason_category",
    "sub_agent_name",
    "client_payment_received",
    "agency_payment_done",
    "key_in_ucd",
    "print_roadtax",
}
_VEHICLE_ALLOWLIST = {
    "car_brand",
    "car_model",
    "engine_cc",
    "manufacture_year",
    "chassis_no",
    "customer_id",
}
_SECURITY_POLICY_ALLOWLIST = {
    "otp_ttl_seconds",
    "max_otp_attempts",
    "otp_resend_cooldown_seconds",
    "login_failure_threshold",
    "login_lockout_minutes",
    "ip_auto_ban_threshold",
    "ip_ban_duration_minutes",
    "session_idle_timeout_minutes",
    "session_max_lifetime_days",
    "max_concurrent_sessions_per_user",
    "notify_user_on_login",
}


def _require_admin(user: User, action_desc: str) -> None:
    if (user.role or "").lower() not in _ADMIN_ROLES:
        raise AppError(f"Only Admin or Dev can approve '{action_desc}'.", 403)


def serialize_plan(plan: CopilotActionPlan) -> dict[str, Any]:
    return {
        "type": "action_plan",
        "plan_id": str(plan.id),
        "thread_id": str(plan.thread_id),
        "message_id": str(plan.message_id) if plan.message_id else None,
        "title": plan.title,
        "summary": plan.summary,
        "plan_kind": plan.plan_kind,
        "status": plan.status,
        "items": list(plan.items_json or []),
        "execution_result": dict(plan.execution_result_json or {}),
        "approved_by_user_id": str(plan.approved_by_user_id) if plan.approved_by_user_id else None,
        "executed_at": plan.executed_at.isoformat() if plan.executed_at else None,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
    }


def create_action_plan(
    db: Session,
    *,
    user: User,
    thread_id: str,
    message_id: str | None = None,
    title: str,
    summary: str = "",
    plan_kind: str = "generic",
    items: list[dict[str, Any]],
) -> CopilotActionPlan:
    if not isinstance(items, list) or not items:
        raise AppError("A plan requires at least 1 action item.", 422)
    if len(items) > 200:
        raise AppError("A single plan supports up to 200 items.", 422)

    normalized_items: list[dict[str, Any]] = []
    for idx, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            continue
        item_id = str(raw.get("item_id") or f"item_{idx}")[:64]
        action_type = str(raw.get("action_type") or "").strip()
        if not action_type:
            raise AppError(f"Plan item {idx} is missing action_type.", 422)
        ev_links = raw.get("evidence_links") or []
        if not isinstance(ev_links, list):
            ev_links = []
        normalized_items.append(
            {
                "item_id": item_id,
                "action_type": action_type,
                "label": str(raw.get("label") or f"Item {idx}")[:200],
                "target_entity": str(raw.get("target_entity") or "")[:80],
                "target_id": str(raw.get("target_id") or "")[:120],
                "field": str(raw.get("field") or "")[:100],
                "current_value": raw.get("current_value"),
                "proposed_value": raw.get("proposed_value"),
                "reason": str(raw.get("reason") or "")[:400],
                "evidence_links": ev_links[:6],
                "payload": raw.get("payload") if isinstance(raw.get("payload"), dict) else {},
                "checked_by_default": bool(raw.get("checked_by_default", True)),
            }
        )

    plan = CopilotActionPlan(
        thread_id=thread_id,
        message_id=message_id,
        user_id=str(user.id),
        title=(title or "Proposed Action Plan").strip()[:255],
        summary=(summary or "").strip()[:4000],
        plan_kind=(plan_kind or "generic").strip()[:40],
        status="pending",
        items_json=normalized_items,
        execution_result_json={},
    )
    db.add(plan)
    db.add(
        AuditEvent(
            actor_id=str(user.id),
            action="copilot.plan.create",
            entity_type="copilot_action_plans",
            entity_id=str(plan.id),
            details={"title": plan.title, "plan_kind": plan.plan_kind, "item_count": len(normalized_items)},
        )
    )
    db.commit()
    db.refresh(plan)
    return plan


def _apply_patch_fields(obj: Any, updates: dict[str, Any], allowlist: set[str]) -> dict[str, dict[str, Any]]:
    diff: dict[str, dict[str, Any]] = {}
    for k, new_val in updates.items():
        if k not in allowlist:
            raise AppError(f"Field '{k}' is not editable via Plan Mode.", 422)
        old_val = getattr(obj, k, None)
        if k in {"is_fleet", "client_payment_received", "agency_payment_done", "key_in_ucd", "print_roadtax", "notify_user_on_login"}:
            new_val = bool(new_val)
        elif k in {"engine_cc", "manufacture_year", "otp_ttl_seconds", "max_otp_attempts", "otp_resend_cooldown_seconds", "login_failure_threshold", "login_lockout_minutes", "ip_auto_ban_threshold", "ip_ban_duration_minutes", "session_idle_timeout_minutes", "session_max_lifetime_days", "max_concurrent_sessions_per_user"} and new_val is not None:
            new_val = int(new_val)
        setattr(obj, k, new_val)
        diff[k] = {"old": old_val, "new": new_val}
    return diff


def _execute_single_item(
    db: Session,
    settings: Any,
    user: User,
    plan: CopilotActionPlan,
    item: dict[str, Any],
) -> dict[str, Any]:
    atype = item["action_type"]
    payload = dict(item.get("payload") or {})
    target_id = str(payload.get("target_id") or item.get("target_id") or "").strip()

    if atype == "update_customer_account":
        _require_admin(user, atype)
        cust = db.get(CustomerAccount, target_id)
        if not cust:
            raise AppError(f"CustomerAccount '{target_id}' not found.", 404)
        updates = payload.get("updates") or (
            {item["field"]: item["proposed_value"]} if item.get("field") else {}
        )
        diff = _apply_patch_fields(cust, updates, _CUSTOMER_ALLOWLIST)
        if payload.get("sync_tenures") and "canonical_name" in updates:
            tenures = list(
                db.scalars(
                    select(InsuranceTenure).where(
                        InsuranceTenure.customer_id == cust.id,
                        InsuranceTenure.deleted_at.is_(None),
                    )
                ).all()
            )
            for ten in tenures:
                ten.customer_name = cust.canonical_name
            diff["_synced_tenures_count"] = {"old": 0, "new": len(tenures)}
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_customer", entity_type="customer_accounts", entity_id=str(cust.id), details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "update_insurance_tenure":
        _require_admin(user, atype)
        ten = db.get(InsuranceTenure, target_id)
        if not ten or ten.deleted_at is not None:
            raise AppError(f"InsuranceTenure '{target_id}' not found.", 404)
        updates = payload.get("updates") or (
            {item["field"]: item["proposed_value"]} if item.get("field") else {}
        )
        diff = _apply_patch_fields(ten, updates, _TENURE_ALLOWLIST)
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_tenure", entity_type="insurance_tenures", entity_id=str(ten.id), details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "update_draft_fields":
        _require_admin(user, atype)
        draft = db.get(QuotationDraft, target_id)
        if not draft or draft.deleted_at is not None:
            raise AppError(f"QuotationDraft '{target_id}' not found.", 404)
        updates = payload.get("updates") or (
            {item["field"]: item["proposed_value"]} if item.get("field") else {}
        )
        fields = deepcopy(draft.fields or {})
        diff: dict[str, Any] = {}
        for k, new_val in updates.items():
            cur = fields.get(k)
            old_val = cur.get("value") if isinstance(cur, dict) else cur
            if isinstance(cur, dict):
                cur["value"] = new_val
                cur["status"] = "ready"
                fields[k] = cur
            else:
                fields[k] = {"value": new_val, "status": "ready", "message": ""}
            diff[k] = {"old": old_val, "new": new_val}
        draft.fields = fields
        flag_modified(draft, "fields")
        draft.reviewed_at = datetime.now(timezone.utc)
        draft.reviewed_by = str(user.id)
        sess = db.scalar(select(SessionModel).where(SessionModel.draft_id == draft.id))
        if sess:
            sess.last_edited_by_id = str(user.id)
            sess.last_edited_at = datetime.now(timezone.utc)
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_draft_fields", entity_type="quotation_drafts", entity_id=str(draft.id), details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "update_tracked_vehicle":
        _require_admin(user, atype)
        tv = db.get(TrackedVehicle, target_id)
        if not tv:
            raise AppError(f"TrackedVehicle '{target_id}' not found.", 404)
        updates = payload.get("updates") or (
            {item["field"]: item["proposed_value"]} if item.get("field") else {}
        )
        diff = _apply_patch_fields(tv, updates, _VEHICLE_ALLOWLIST)
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_vehicle", entity_type="tracked_vehicles", entity_id=str(tv.id), details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "update_user_account":
        _require_admin(user, atype)
        target_user = db.get(User, target_id)
        if not target_user:
            raise AppError(f"User '{target_id}' not found.", 404)
        if not can_manage_target(user, target_user):
            raise AppError("You do not have permission to manage this user.", 403)
        updates = payload.get("updates") or (
            {item["field"]: item["proposed_value"]} if item.get("field") else {}
        )
        diff = _apply_patch_fields(target_user, updates, {"name", "status", "role"})
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_user", entity_type="users", entity_id=str(target_user.id), details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "update_security_policy":
        _require_admin(user, atype)
        pol = db.get(SecurityPolicy, 1)
        if not pol:
            raise AppError("SecurityPolicy row not found.", 404)
        updates = payload.get("updates") or (
            {item["field"]: item["proposed_value"]} if item.get("field") else {}
        )
        diff = _apply_patch_fields(pol, updates, _SECURITY_POLICY_ALLOWLIST)
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_security_policy", entity_type="security_policies", entity_id="1", details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "revoke_security_ban":
        _require_admin(user, atype)
        ban = db.get(SecurityBan, target_id)
        if not ban:
            raise AppError(f"SecurityBan '{target_id}' not found.", 404)
        ban.is_active = False
        ban.revoked_at = datetime.now(timezone.utc)
        ban.revoked_by = str(user.id)
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.revoke_ban", entity_type="security_bans", entity_id=str(ban.id), details={"target": ban.target_value}))
        return {"status": "applied", "revoked_ban_id": str(ban.id)}

    if atype == "update_benefit_or_catalog":
        _require_admin(user, atype)
        entity = str(payload.get("entity") or item.get("target_entity") or "benefit_concept").lower()
        updates = payload.get("updates") or ({item["field"]: item["proposed_value"]} if item.get("field") else {})
        if entity in {"benefit_concept", "benefit_concepts"}:
            obj = db.get(BenefitConcept, target_id)
            if not obj:
                raise AppError("BenefitConcept not found.", 404)
            diff = _apply_patch_fields(obj, updates, {"label", "description", "category"})
        elif entity in {"company_benefit_condition", "company_benefit_conditions"}:
            obj = db.get(CompanyBenefitCondition, target_id)
            if not obj:
                raise AppError("CompanyBenefitCondition not found.", 404)
            diff = _apply_patch_fields(obj, updates, {"is_active", "notes"})
        elif entity in {"catalog_offering", "catalog_offerings"}:
            obj = db.get(CatalogOffering, target_id)
            if not obj:
                raise AppError("CatalogOffering not found.", 404)
            diff = _apply_patch_fields(obj, updates, {"display_value", "description_override", "status", "role"})
        else:
            raise AppError(f"Unsupported catalog entity '{entity}'.", 422)
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.update_benefit", entity_type=entity, entity_id=target_id, details=diff))
        return {"status": "applied", "diff": diff}

    if atype == "trash_sessions":
        _require_admin(user, atype)
        from app.services.copilot_chat_service import execute_session_cleanup

        sids = payload.get("session_ids") or ([target_id] if target_id else [])
        res = execute_session_cleanup(db, settings, user, [str(s) for s in sids if s])
        return {"status": "applied", **res}

    if atype == "bundle_files_to_zip":
        # Handled as batch artifact when multiple bundle_files_to_zip items are approved together
        return {"status": "queued_for_zip"}

    raise AppError(f"Unsupported plan action_type '{atype}'.", 422)


def execute_action_plan(
    db: Session,
    settings: Any,
    user: User,
    plan_id: str,
    *,
    approved_item_ids: list[str] | None = None,
    reject: bool = False,
) -> dict[str, Any]:
    """Execute checked items (or reject) on a CopilotActionPlan with full RBAC & AuditEvent trail."""
    plan = db.get(CopilotActionPlan, plan_id)
    if not plan:
        raise AppError("Action plan not found.", 404)
    if str(plan.user_id) != str(user.id) and not _is_admin_check(user):
        raise AppError("You do not have permission to act on this plan.", 403)
    if plan.status in {"applied", "rejected"}:
        raise AppError(f"This plan has already been {plan.status}.", 409)

    if reject:
        plan.status = "rejected"
        plan.approved_by_user_id = str(user.id)
        plan.executed_at = datetime.now(timezone.utc)
        plan.execution_result_json = {"rejected": True, "item_results": {}}
        flag_modified(plan, "execution_result_json")
        db.add(AuditEvent(actor_id=str(user.id), action="copilot.plan.reject", entity_type="copilot_action_plans", entity_id=str(plan.id), details={"title": plan.title}))
        db.commit()
        db.refresh(plan)
        return serialize_plan(plan)

    items = list(plan.items_json or [])
    approved_set = set(approved_item_ids or [])
    if not approved_set:
        raise AppError("Select at least one item checkbox to approve.", 422)

    item_results: dict[str, dict[str, Any]] = {}
    zip_items: list[dict[str, Any]] = []
    applied_count = 0
    failed_count = 0

    for item in items:
        iid = str(item.get("item_id"))
        if iid not in approved_set:
            item_results[iid] = {"status": "skipped", "reason": "Unchecked by user"}
            continue
        if item.get("action_type") == "bundle_files_to_zip":
            zip_items.append(item)
            continue
        try:
            with db.begin_nested():
                res = _execute_single_item(db, settings, user, plan, item)
            item_results[iid] = res
            applied_count += 1
        except Exception as exc:
            item_results[iid] = {"status": "failed", "error": str(exc)}
            failed_count += 1

    created_artifacts: list[dict[str, Any]] = []
    if zip_items:
        buf = io.BytesIO()
        zip_entries: list[dict[str, Any]] = []
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            used_names: set[str] = set()
            for idx, item in enumerate(zip_items, start=1):
                iid = str(item.get("item_id"))
                payload = dict(item.get("payload") or {})
                sid = payload.get("session_id")
                vid = payload.get("version_id")
                fid = payload.get("file_id") or (item.get("target_id") if not sid and not vid else None)
                try:
                    _, raw_bytes, fname, _ = resolve_stored_file_record(
                        db, user, file_id=fid, session_id=sid, version_id=vid
                    )
                    arc_name = Path(fname).name or f"document_{idx}.pdf"
                    if arc_name in used_names:
                        arc_name = f"{Path(arc_name).stem}_{idx}{Path(arc_name).suffix or '.pdf'}"
                    used_names.add(arc_name)
                    zf.writestr(arc_name, raw_bytes)
                    zip_entries.append({"name": arc_name, "size": len(raw_bytes)})
                    item_results[iid] = {"status": "applied", "archived_as": arc_name}
                    applied_count += 1
                except Exception as exc:
                    item_results[iid] = {"status": "failed", "error": str(exc)}
                    failed_count += 1

        if zip_entries:
            COPILOT_EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
            artifact_id = new_id()
            zip_filename = f"approved_bundle_{len(zip_entries)}_files.zip"
            dest_path = (COPILOT_EXPORTS_DIR / f"{artifact_id}.zip").resolve()
            raw_zip = buf.getvalue()
            dest_path.write_bytes(raw_zip)
            art = CopilotArtifact(
                id=artifact_id,
                thread_id=str(plan.thread_id),
                message_id=plan.message_id,
                owner_id=str(user.id),
                kind="zip",
                filename=zip_filename,
                mime_type="application/zip",
                row_count=len(zip_entries),
                size_bytes=len(raw_zip),
                storage_path=str(dest_path),
                preview_json={"entries": zip_entries},
                expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            )
            db.add(art)
            db.flush()
            created_artifacts.append(
                {
                    "id": artifact_id,
                    "filename": zip_filename,
                    "kind": "zip",
                    "size_bytes": len(raw_zip),
                    "row_count": len(zip_entries),
                    "download_url": f"/api/copilot/artifacts/{artifact_id}/download",
                }
            )

    if applied_count > 0 and failed_count == 0:
        plan.status = "applied"
    elif applied_count > 0 and failed_count > 0:
        plan.status = "partially_applied"
    else:
        plan.status = "failed"

    plan.approved_by_user_id = str(user.id)
    plan.executed_at = datetime.now(timezone.utc)
    plan.execution_result_json = {
        "applied_count": applied_count,
        "failed_count": failed_count,
        "item_results": item_results,
        "artifacts": created_artifacts,
    }
    flag_modified(plan, "execution_result_json")
    db.add(
        AuditEvent(
            actor_id=str(user.id),
            action="copilot.plan.execute",
            entity_type="copilot_action_plans",
            entity_id=str(plan.id),
            details={"applied_count": applied_count, "failed_count": failed_count, "status": plan.status},
        )
    )
    db.commit()
    db.refresh(plan)
    return serialize_plan(plan)


def _is_admin_check(user: User) -> bool:
    return (user.role or "").lower() in _ADMIN_ROLES
