"""Real-time SSE event stream and active-editor presence API router."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import AuthContext, current_auth, current_user, settings_dep
from app.api.routers.common import DecimalNumberAPIRoute
from app.auth.rbac import require_role, resolve_observer_portals
from app.core.client_address import resolve_request_client_ip
from app.core.config import Settings
from app.core.errors import AppError
from app.models.enums import Role
from app.models.tables import User
from app.services.realtime_hub import format_sse_message, realtime_hub

router = APIRouter(prefix="/realtime", tags=["realtime"], route_class=DecimalNumberAPIRoute)

RealtimeScope = Literal["ledger", "comparison", "workspace", "sessions", "clients", "upload_runs", "subagents"]


class PresenceUpdateRequest(BaseModel):
    scope: RealtimeScope
    resource_id: str = Field(default="all", min_length=1, max_length=120)
    field: str | None = Field(default=None, max_length=120)
    tab_id: str | None = Field(default=None, max_length=120)


class PresenceClearRequest(BaseModel):
    scope: RealtimeScope
    resource_id: str = Field(default="all", min_length=1, max_length=120)


class LockTransferRequest(BaseModel):
    scope: RealtimeScope
    resource_id: str = Field(default="all", min_length=1, max_length=120)
    target_user_id: str = Field(min_length=1, max_length=120)
    force: bool = False


class LockActionRequest(BaseModel):
    scope: RealtimeScope
    resource_id: str = Field(default="all", min_length=1, max_length=120)
    requester_id: str | None = Field(default=None, max_length=120)


class UserActivityUpdateRequest(BaseModel):
    tab_id: str = Field(min_length=1, max_length=120)
    route: str = Field(min_length=1, max_length=300)
    page_kind: str = Field(default="other", min_length=1, max_length=60)
    page_label: str = Field(default="Workspace", min_length=1, max_length=120)
    portal: Literal["motor", "non_motor", "platform"] = "motor"
    resource_scope: str | None = Field(default=None, max_length=60)
    resource_id: str | None = Field(default=None, max_length=120)
    vehicle_no: str | None = Field(default=None, max_length=64)
    customer_name: str | None = Field(default=None, max_length=160)
    action_label: str | None = Field(default=None, max_length=160)
    flow_id: str | None = Field(default=None, max_length=120)
    flow_started_at: str | None = Field(default=None, max_length=64)
    step_started_at: str | None = Field(default=None, max_length=64)
    is_active_tab: bool = True


class UserActivityLeaveRequest(BaseModel):
    tab_id: str | None = Field(default=None, max_length=120)


@router.get("/events")
async def stream_realtime_events(
    request: Request,
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(settings_dep),
) -> StreamingResponse:
    """Read-only SSE stream delivering live updates, active editors, and heartbeats."""
    user = auth.user
    loop = asyncio.get_running_loop()
    client_ip = resolve_request_client_ip(request, settings.trusted_proxy_ips)
    sub_id, queue = realtime_hub.subscribe(
        user.id,
        loop,
        session_id=auth.session.id,
        user_email=user.email,
        user_role=getattr(user, "role", None),
        observer_portals=resolve_observer_portals(user),
        ip_address=client_ip,
    )

    async def _event_generator():
        try:
            yield format_sse_message(
                "connected",
                {
                    "user_id": user.id,
                    "user_email": user.email,
                    "version": realtime_hub.current_version(),
                },
            )
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=20.0)
                    if item.get("event") == "__disconnect__":
                        yield format_sse_message(
                            "session_revoked",
                            item.get("data") or {"reason": "session_revoked"},
                        )
                        break
                    yield format_sse_message(item["event"], item["data"])
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            realtime_hub.unsubscribe(sub_id)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/presence")
def get_realtime_presence(
    scope: RealtimeScope = Query(...),
    resource_id: str = Query(default="all", min_length=1, max_length=120),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Read-only snapshot of active editors, edit lock owner, and per-resource realtime revision."""
    _ = user
    rid = resource_id.strip() or "all"
    state = realtime_hub.get_resource_state(scope, rid)
    lock_state = realtime_hub.get_lock_state(scope, rid)
    return {
        "scope": scope,
        "resource_id": rid,
        "version": state["version"],
        "last_origin_tab_id": state["last_origin_tab_id"],
        "last_actor_id": state["last_actor_id"],
        "last_actor_name": state["last_actor_name"],
        "last_summary": state["last_summary"],
        "active_editors": lock_state["active_editors"],
        "lock_owner_id": lock_state["lock_owner_id"],
        "lock_owner_name": lock_state["lock_owner_name"],
        "lock_owner_email": lock_state["lock_owner_email"],
        "pending_requests": lock_state["pending_requests"],
    }


@router.post("/presence")
def update_realtime_presence(
    payload: PresenceUpdateRequest,
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Heartbeat active editor presence for a given scope/resource/field."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    rid = payload.resource_id.strip() or "all"
    realtime_hub.set_presence(
        scope=payload.scope,
        resource_id=rid,
        user_id=user.id,
        user_email=user.email,
        user_name=user.name or user.email,
        field=payload.field.strip() if payload.field else None,
        tab_id=payload.tab_id.strip() if payload.tab_id else None,
    )
    lock_state = realtime_hub.get_lock_state(payload.scope, rid)
    return {
        "ok": True,
        "scope": payload.scope,
        "resource_id": rid,
        "active_editors": lock_state["active_editors"],
        "lock_owner_id": lock_state["lock_owner_id"],
        "lock_owner_name": lock_state["lock_owner_name"],
        "lock_owner_email": lock_state["lock_owner_email"],
        "pending_requests": lock_state["pending_requests"],
    }


@router.delete("/presence")
def clear_realtime_presence(
    payload: PresenceClearRequest | None = None,
    scope: RealtimeScope | None = Query(default=None),
    resource_id: str = Query(default="all", min_length=1, max_length=120),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Clear active editor presence when leaving a page or blurring an editor."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    target_scope = payload.scope if payload else scope
    target_resource = (payload.resource_id if payload else resource_id).strip() or "all"
    if not target_scope:
        return {"ok": True, "active_editors": []}
    realtime_hub.clear_presence(
        scope=target_scope,
        resource_id=target_resource,
        user_id=user.id,
    )
    lock_state = realtime_hub.get_lock_state(target_scope, target_resource)
    return {
        "ok": True,
        "scope": target_scope,
        "resource_id": target_resource,
        "active_editors": lock_state["active_editors"],
        "lock_owner_id": lock_state["lock_owner_id"],
        "lock_owner_name": lock_state["lock_owner_name"],
        "pending_requests": lock_state["pending_requests"],
    }


@router.post("/lock/transfer")
def transfer_realtime_lock(
    payload: LockTransferRequest,
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Hand over workspace edit control to another teammate (or force takeover for DEV)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    rid = payload.resource_id.strip() or "all"
    can_force = bool(payload.force and getattr(user, "role", None) == Role.DEV)
    try:
        lock_state = realtime_hub.transfer_lock(
            scope=payload.scope,
            resource_id=rid,
            from_user_id=user.id,
            to_user_id=payload.target_user_id.strip(),
            to_user_email=user.email if payload.target_user_id.strip() == user.id else None,
            to_user_name=(user.name or user.email) if payload.target_user_id.strip() == user.id else None,
            force=can_force,
        )
        return {"ok": True, "scope": payload.scope, "resource_id": rid, **lock_state}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/lock/request")
def request_realtime_lock(
    payload: LockActionRequest,
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Request edit control from the current workspace lock owner."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    rid = payload.resource_id.strip() or "all"
    lock_state = realtime_hub.request_lock(
        scope=payload.scope,
        resource_id=rid,
        requester_id=user.id,
        requester_name=user.name or user.email,
        requester_email=user.email,
    )
    return {"ok": True, "scope": payload.scope, "resource_id": rid, **lock_state}


@router.post("/lock/dismiss")
def dismiss_realtime_lock_request(
    payload: LockActionRequest,
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Dismiss a pending edit control request."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    rid = payload.resource_id.strip() or "all"
    req_id = (payload.requester_id or user.id).strip()
    lock_state = realtime_hub.dismiss_lock_request(
        scope=payload.scope,
        resource_id=rid,
        requester_id=req_id,
    )
    return {"ok": True, "scope": payload.scope, "resource_id": rid, **lock_state}


@router.post("/lock/release")
async def release_realtime_lock_beacon(
    request: Request,
    scope: RealtimeScope | None = Query(default=None),
    resource_id: str = Query(default="all", min_length=1, max_length=120),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Release presence & edit lock via navigator.sendBeacon (supports JSON or text/plain) or normal POST."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    target_scope = scope
    target_rid = resource_id.strip() or "all"
    try:
        raw_body = await request.body()
        if raw_body:
            data = json.loads(raw_body.decode("utf-8"))
            if isinstance(data, dict):
                target_scope = data.get("scope") or target_scope
                target_rid = str(data.get("resource_id") or target_rid).strip() or "all"
    except Exception:
        pass
    if not target_scope:
        return {"ok": True, "active_editors": []}
    realtime_hub.clear_presence(scope=target_scope, resource_id=target_rid, user_id=user.id)
    lock_state = realtime_hub.get_lock_state(target_scope, target_rid)
    return {"ok": True, "scope": target_scope, "resource_id": target_rid, **lock_state}


@router.post("/activity")
def update_realtime_activity(
    payload: UserActivityUpdateRequest,
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Broadcast current staff navigation/screen activity for admin live spectator follow."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    activity = realtime_hub.set_user_activity(
        user_id=user.id,
        user_email=user.email,
        user_name=user.name or user.email,
        user_role=getattr(user, "role", Role.STAFF.value),
        tab_id=payload.tab_id,
        route=payload.route,
        page_kind=payload.page_kind,
        page_label=payload.page_label,
        portal=payload.portal,
        resource_scope=payload.resource_scope,
        resource_id=payload.resource_id,
        vehicle_no=payload.vehicle_no,
        customer_name=payload.customer_name,
        action_label=payload.action_label,
        flow_id=payload.flow_id,
        flow_started_at=payload.flow_started_at,
        step_started_at=payload.step_started_at,
        is_active_tab=payload.is_active_tab,
    )
    return {"ok": True, "activity": activity}


@router.post("/activity/leave")
async def leave_realtime_activity(
    request: Request,
    tab_id: str | None = Query(default=None, max_length=120),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Clear staff activity on tab close / page unload (supports JSON or sendBeacon text/plain)."""
    require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)
    target_tab_id = tab_id
    try:
        raw_body = await request.body()
        if raw_body:
            data = json.loads(raw_body.decode("utf-8"))
            if isinstance(data, dict) and data.get("tab_id"):
                target_tab_id = str(data.get("tab_id")).strip() or target_tab_id
    except Exception:
        pass
    staff = realtime_hub.clear_user_activity(user.id, tab_id=target_tab_id)
    return {"ok": True, "count": len(staff)}


@router.get("/live-staff")
def get_realtime_live_staff(
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Return active staff navigation snapshot exclusively for admin and dev observers."""
    observer_portals = resolve_observer_portals(user)
    if not observer_portals:
        raise AppError("You do not have permission to view live staff activity.", 403)
    return {
        "staff": realtime_hub.get_live_staff_snapshot(
            exclude_user_id=user.id,
            allowed_portals=observer_portals,
        )
    }
