"""In-process real-time SSE event hub and active-editor presence registry."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

PRESENCE_TTL_SECONDS = 30.0
SUBSCRIBER_QUEUE_MAXSIZE = 256


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class PresenceEntry:
    scope: str
    resource_id: str
    user_id: str
    user_email: str
    user_name: str
    field: str | None
    updated_at_mono: float
    updated_at_iso: str
    entered_at_mono: float = 0.0
    entered_at_iso: str = ""
    tab_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "resource_id": self.resource_id,
            "user_id": self.user_id,
            "user_email": self.user_email,
            "user_name": self.user_name,
            "field": self.field,
            "tab_id": self.tab_id,
            "entered_at": self.entered_at_iso or self.updated_at_iso,
            "updated_at": self.updated_at_iso,
        }


@dataclass
class _Subscriber:
    sub_id: int
    user_id: str
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[dict[str, Any]]
    session_id: str | None = None
    user_email: str | None = None
    ip_address: str | None = None
    connected_at: str = ""


class RealtimeHub:
    """Thread-safe + asyncio-safe pub/sub hub for multi-user live sync & presence."""

    def __init__(self, *, presence_ttl: float = PRESENCE_TTL_SECONDS, max_queue_size: int = SUBSCRIBER_QUEUE_MAXSIZE) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[int, _Subscriber] = {}
        self._next_sub_id = 1
        self._version = 0
        self._presence_ttl = presence_ttl
        self._max_queue_size = max_queue_size
        self._presence: dict[tuple[str, str, str], PresenceEntry] = {}
        self._lock_owners: dict[tuple[str, str], str] = {}
        self._lock_requests: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._resource_versions: dict[tuple[str, str], int] = {}
        self._resource_meta: dict[tuple[str, str], dict[str, Any]] = {}

    def subscribe(
        self,
        user_id: str,
        loop: asyncio.AbstractEventLoop,
        *,
        session_id: str | None = None,
        user_email: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[int, asyncio.Queue[dict[str, Any]]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self._max_queue_size)
        with self._lock:
            sub_id = self._next_sub_id
            self._next_sub_id += 1
            self._subscribers[sub_id] = _Subscriber(
                sub_id=sub_id,
                user_id=user_id,
                loop=loop,
                queue=queue,
                session_id=session_id,
                user_email=user_email,
                ip_address=ip_address,
                connected_at=_utc_iso(),
            )
        return sub_id, queue

    def unsubscribe(self, sub_id: int) -> None:
        with self._lock:
            self._subscribers.pop(sub_id, None)

    def disconnect_session(self, session_id: str) -> int:
        """Immediately signal any live SSE streams bound to a revoked session to close."""
        if not session_id:
            return 0
        with self._lock:
            targets = [sub for sub in self._subscribers.values() if sub.session_id == session_id]
        for sub in targets:
            self._enqueue_on_subscriber(sub, {"event": "__disconnect__", "data": {"reason": "session_revoked"}})
        return len(targets)

    def disconnect_user(self, user_id: str, *, except_session_id: str | None = None) -> int:
        """Immediately signal all live SSE streams for a user (optionally keeping one session) to close."""
        if not user_id:
            return 0
        with self._lock:
            targets = [
                sub
                for sub in self._subscribers.values()
                if sub.user_id == user_id and (except_session_id is None or sub.session_id != except_session_id)
            ]
        for sub in targets:
            self._enqueue_on_subscriber(sub, {"event": "__disconnect__", "data": {"reason": "session_revoked"}})
        return len(targets)

    def get_active_subscribers_snapshot(self) -> list[dict[str, Any]]:
        """Read-only snapshot of active SSE stream subscribers."""
        with self._lock:
            return [
                {
                    "sub_id": sub.sub_id,
                    "user_id": sub.user_id,
                    "user_email": sub.user_email,
                    "session_id": sub.session_id,
                    "ip_address": sub.ip_address,
                    "connected_at": sub.connected_at,
                }
                for sub in self._subscribers.values()
            ]

    def _enqueue_on_subscriber(self, sub: _Subscriber, event: dict[str, Any]) -> None:
        if sub.loop.is_closed():
            return

        def _deliver() -> None:
            if sub.queue.full():
                try:
                    sub.queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                sub.queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        try:
            sub.loop.call_soon_threadsafe(_deliver)
        except RuntimeError:
            # Event loop already closed during shutdown.
            pass

    def _broadcast_locked(self, event: dict[str, Any]) -> None:
        for sub in list(self._subscribers.values()):
            self._enqueue_on_subscriber(sub, event)

    def _prune_expired_locked(self, now_mono: float) -> list[tuple[str, str]]:
        expired_keys = [
            key for key, entry in self._presence.items() if (now_mono - entry.updated_at_mono) > self._presence_ttl
        ]
        affected_scopes: list[tuple[str, str]] = []
        for key in expired_keys:
            self._presence.pop(key, None)
            if (key[0], key[1]) not in affected_scopes:
                affected_scopes.append((key[0], key[1]))
        for sc, rid in affected_scopes:
            self._reconcile_lock_owner_locked(sc, rid)
        return affected_scopes

    def _reconcile_lock_owner_locked(self, scope: str, resource_id: str) -> str | None:
        rkey = (scope, resource_id)
        matched = [
            entry
            for (s, r, _uid), entry in self._presence.items()
            if s == scope and r == resource_id
        ]
        if not matched:
            self._lock_owners.pop(rkey, None)
            self._lock_requests.pop(rkey, None)
            return None
        matched.sort(key=lambda item: (item.entered_at_mono, item.entered_at_iso))
        active_ids = {item.user_id for item in matched}
        cur_owner = self._lock_owners.get(rkey)
        if cur_owner and cur_owner in active_ids:
            return cur_owner
        promoted = matched[0].user_id
        self._lock_owners[rkey] = promoted
        reqs = self._lock_requests.get(rkey)
        if reqs:
            self._lock_requests[rkey] = [req for req in reqs if req.get("requester_id") != promoted]
        return promoted

    def _snapshot_presence_locked(self, scope: str, resource_id: str) -> list[dict[str, Any]]:
        matched = [
            entry
            for (s, r, _uid), entry in self._presence.items()
            if s == scope and r == resource_id
        ]
        owner_id = self._reconcile_lock_owner_locked(scope, resource_id)
        # Current lock owner is always index 0, followed by earliest entry time
        matched.sort(key=lambda item: (0 if item.user_id == owner_id else 1, item.entered_at_mono, item.entered_at_iso))
        return [item.to_dict() for item in matched]

    def _lock_state_locked(self, scope: str, resource_id: str) -> dict[str, Any]:
        editors = self._snapshot_presence_locked(scope, resource_id)
        owner_id = self._lock_owners.get((scope, resource_id))
        owner_entry = self._presence.get((scope, resource_id, owner_id)) if owner_id else None
        reqs = list(self._lock_requests.get((scope, resource_id), ()))
        return {
            "lock_owner_id": owner_id,
            "lock_owner_name": (owner_entry.user_name if owner_entry else None),
            "lock_owner_email": (owner_entry.user_email if owner_entry else None),
            "pending_requests": reqs,
            "active_editors": editors,
        }

    def _broadcast_presence_locked(self, scope: str, resource_id: str, timestamp: str | None = None) -> dict[str, Any]:
        lock_state = self._lock_state_locked(scope, resource_id)
        self._broadcast_locked(
            {
                "event": "presence",
                "data": {
                    "scope": scope,
                    "resource_id": resource_id,
                    "active_editors": lock_state["active_editors"],
                    "lock_owner_id": lock_state["lock_owner_id"],
                    "lock_owner_name": lock_state["lock_owner_name"],
                    "lock_owner_email": lock_state["lock_owner_email"],
                    "pending_requests": lock_state["pending_requests"],
                    "timestamp": timestamp or _utc_iso(),
                },
            }
        )
        return lock_state

    def get_presence(self, scope: str, resource_id: str) -> list[dict[str, Any]]:
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            return self._snapshot_presence_locked(scope, resource_id)

    def get_lock_state(self, scope: str, resource_id: str) -> dict[str, Any]:
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            return self._lock_state_locked(scope, resource_id)

    def assert_can_edit(self, scope: str, resource_id: str, user_id: str) -> tuple[bool, dict[str, Any] | None]:
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            owner_id = self._reconcile_lock_owner_locked(scope, resource_id)
            if owner_id is None or owner_id == user_id:
                return True, None
            owner_entry = self._presence.get((scope, resource_id, owner_id))
            return False, {
                "lock_owner_id": owner_id,
                "lock_owner_name": (owner_entry.user_name if owner_entry else "Another user"),
                "lock_owner_email": (owner_entry.user_email if owner_entry else None),
                "entered_at": (owner_entry.entered_at_iso if owner_entry else None),
            }

    def transfer_lock(
        self,
        *,
        scope: str,
        resource_id: str,
        from_user_id: str,
        to_user_id: str,
        to_user_email: str | None = None,
        to_user_name: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        now_mono = time.monotonic()
        now_iso = _utc_iso()
        with self._lock:
            self._prune_expired_locked(now_mono)
            cur_owner = self._reconcile_lock_owner_locked(scope, resource_id)
            if not force and cur_owner is not None and cur_owner != from_user_id:
                raise PermissionError("Only the current edit control holder can hand over control.")
            target_key = (scope, resource_id, to_user_id)
            if target_key not in self._presence:
                if not force:
                    raise ValueError("Target teammate is no longer viewing this workspace.")
                self._presence[target_key] = PresenceEntry(
                    scope=scope,
                    resource_id=resource_id,
                    user_id=to_user_id,
                    user_email=to_user_email or "",
                    user_name=to_user_name or to_user_email or "Admin",
                    field=None,
                    updated_at_mono=now_mono,
                    updated_at_iso=now_iso,
                    entered_at_mono=now_mono,
                    entered_at_iso=now_iso,
                )
            rkey = (scope, resource_id)
            self._lock_owners[rkey] = to_user_id
            reqs = self._lock_requests.get(rkey)
            if reqs:
                self._lock_requests[rkey] = [req for req in reqs if req.get("requester_id") != to_user_id]
            return self._broadcast_presence_locked(scope, resource_id, timestamp=now_iso)

    def request_lock(
        self,
        *,
        scope: str,
        resource_id: str,
        requester_id: str,
        requester_name: str,
        requester_email: str,
    ) -> dict[str, Any]:
        now_mono = time.monotonic()
        now_iso = _utc_iso()
        with self._lock:
            self._prune_expired_locked(now_mono)
            owner_id = self._reconcile_lock_owner_locked(scope, resource_id)
            if owner_id is None or owner_id == requester_id:
                self._lock_owners[(scope, resource_id)] = requester_id
                return self._broadcast_presence_locked(scope, resource_id, timestamp=now_iso)
            rkey = (scope, resource_id)
            reqs = [r for r in self._lock_requests.get(rkey, ()) if r.get("requester_id") != requester_id]
            reqs.append({
                "requester_id": requester_id,
                "requester_name": requester_name,
                "requester_email": requester_email,
                "requested_at": now_iso,
            })
            self._lock_requests[rkey] = reqs
            return self._broadcast_presence_locked(scope, resource_id, timestamp=now_iso)

    def dismiss_lock_request(
        self,
        *,
        scope: str,
        resource_id: str,
        requester_id: str,
    ) -> dict[str, Any]:
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            rkey = (scope, resource_id)
            reqs = [r for r in self._lock_requests.get(rkey, ()) if r.get("requester_id") != requester_id]
            if reqs:
                self._lock_requests[rkey] = reqs
            else:
                self._lock_requests.pop(rkey, None)
            return self._broadcast_presence_locked(scope, resource_id)

    def get_resource_state(self, scope: str, resource_id: str) -> dict[str, Any]:
        key = (str(scope or "").strip(), str(resource_id or "all").strip() or "all")
        with self._lock:
            meta = self._resource_meta.get(key)
            if meta is not None:
                return dict(meta)
            return {
                "version": self._resource_versions.get(key, 0),
                "last_origin_tab_id": None,
                "last_actor_id": None,
                "last_actor_name": None,
                "last_summary": None,
                "updated_at": None,
            }

    def set_presence(
        self,
        *,
        scope: str,
        resource_id: str,
        user_id: str,
        user_email: str,
        user_name: str,
        field: str | None = None,
        tab_id: str | None = None,
    ) -> list[dict[str, Any]]:
        now_mono = time.monotonic()
        now_iso = _utc_iso()
        key = (scope, resource_id, user_id)
        with self._lock:
            self._prune_expired_locked(now_mono)
            existing = self._presence.get(key)
            entered_mono = existing.entered_at_mono if existing and existing.entered_at_mono > 0 else now_mono
            entered_iso = existing.entered_at_iso if existing and existing.entered_at_iso else now_iso
            entry = PresenceEntry(
                scope=scope,
                resource_id=resource_id,
                user_id=user_id,
                user_email=user_email,
                user_name=user_name,
                field=field,
                updated_at_mono=now_mono,
                updated_at_iso=now_iso,
                entered_at_mono=entered_mono,
                entered_at_iso=entered_iso,
                tab_id=tab_id or (existing.tab_id if existing else None),
            )
            self._presence[key] = entry
            lock_state = self._broadcast_presence_locked(scope, resource_id, timestamp=entry.updated_at_iso)
            return lock_state["active_editors"]

    def clear_presence(self, *, scope: str, resource_id: str, user_id: str) -> list[dict[str, Any]]:
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            removed = self._presence.pop((scope, resource_id, user_id), None)
            rkey = (scope, resource_id)
            if self._lock_owners.get(rkey) == user_id:
                self._lock_owners.pop(rkey, None)
            reqs = self._lock_requests.get(rkey)
            if reqs:
                self._lock_requests[rkey] = [r for r in reqs if r.get("requester_id") != user_id]
            self._reconcile_lock_owner_locked(scope, resource_id)
            editors = self._snapshot_presence_locked(scope, resource_id)
            if removed is not None:
                self._broadcast_presence_locked(scope, resource_id)
            return editors

    def publish_update(
        self,
        *,
        scope: str,
        resource_id: str = "all",
        actor_id: str | None = None,
        actor_email: str | None = None,
        actor_name: str | None = None,
        summary: str | None = None,
        extra_scopes: Iterable[str] | None = None,
        targets: Sequence[tuple[str, str]] | None = None,
        origin_tab_id: str | None = None,
        changed_fields: Sequence[str] | None = None,
        entry_id: str | None = None,
        action_kind: str | None = None,
        extra_payload: dict[str, Any] | None = None,
    ) -> int:
        """Broadcast a post-commit resource_updated event to all connected tabs & workers."""
        effective_targets: list[tuple[str, str]] = []
        seen_targets: set[tuple[str, str]] = set()

        def _add_target(t_scope: str | None, t_rid: str | None) -> None:
            s_clean = str(t_scope or "").strip()
            r_clean = str(t_rid or "all").strip() or "all"
            if s_clean and (s_clean, r_clean) not in seen_targets:
                seen_targets.add((s_clean, r_clean))
                effective_targets.append((s_clean, r_clean))

        base_rid = str(resource_id or "all")
        _add_target(scope, base_rid)
        if extra_scopes:
            for extra_s in extra_scopes:
                _add_target(extra_s, base_rid)
        if targets:
            for t_scope, t_rid in targets:
                _add_target(t_scope, t_rid)

        clean_changed = [str(f).strip() for f in (changed_fields or ()) if str(f).strip()]
        ts = _utc_iso()
        envelopes: list[dict[str, Any]] = []
        with self._lock:
            self._version += 1
            global_version = self._version
            for target_scope, target_rid in effective_targets:
                res_key = (target_scope, target_rid)
                res_version = self._resource_versions.get(res_key, 0) + 1
                self._resource_versions[res_key] = res_version
                resolved_actor_name = actor_name or actor_email or "Teammate"
                self._resource_meta[res_key] = {
                    "version": res_version,
                    "last_origin_tab_id": origin_tab_id,
                    "last_actor_id": actor_id,
                    "last_actor_name": resolved_actor_name,
                    "last_summary": summary or "Updated",
                    "updated_at": ts,
                }
                data_payload: dict[str, Any] = {
                    "scope": target_scope,
                    "resource_id": target_rid,
                    "actor_id": actor_id,
                    "actor_email": actor_email,
                    "actor_name": resolved_actor_name,
                    "origin_tab_id": origin_tab_id,
                    "summary": summary or "Updated",
                    "version": res_version,
                    "global_version": global_version,
                    "timestamp": ts,
                }
                if clean_changed:
                    data_payload["changed_fields"] = clean_changed
                if entry_id:
                    data_payload["entry_id"] = str(entry_id)
                if action_kind:
                    data_payload["action_kind"] = str(action_kind)
                if isinstance(extra_payload, dict) and extra_payload:
                    for ek, ev in extra_payload.items():
                        if ek not in data_payload and ev is not None:
                            data_payload[ek] = ev
                envelope = {
                    "event": "updated",
                    "data": data_payload,
                }
                envelopes.append(envelope)
                self._broadcast_locked(envelope)

        from app.services.realtime_pg_bridge import notify_pg_realtime

        for env in envelopes:
            notify_pg_realtime(env)
        return global_version

    def deliver_external_event(self, envelope: dict[str, Any]) -> None:
        """Deliver an external cross-worker realtime envelope to local SSE subscribers."""
        if not isinstance(envelope, dict):
            return
        with self._lock:
            self._version += 1
            if envelope.get("event") == "updated" and isinstance(envelope.get("data"), dict):
                d = envelope["data"]
                t_scope = str(d.get("scope") or "").strip()
                t_rid = str(d.get("resource_id") or "all").strip() or "all"
                if t_scope:
                    res_key = (t_scope, t_rid)
                    res_version = self._resource_versions.get(res_key, 0) + 1
                    self._resource_versions[res_key] = res_version
                    self._resource_meta[res_key] = {
                        "version": res_version,
                        "last_origin_tab_id": d.get("origin_tab_id"),
                        "last_actor_id": d.get("actor_id"),
                        "last_actor_name": d.get("actor_name"),
                        "last_summary": d.get("summary"),
                        "updated_at": d.get("timestamp"),
                    }
            self._broadcast_locked(envelope)

    def current_version(self) -> int:
        with self._lock:
            return self._version

    def reset_for_tests(self) -> None:
        with self._lock:
            self._subscribers.clear()
            self._presence.clear()
            self._lock_owners.clear()
            self._lock_requests.clear()
            self._resource_versions.clear()
            self._resource_meta.clear()
            self._version = 0


realtime_hub = RealtimeHub()


def build_tenure_sync_targets(db: Any, tenure_id: str | None) -> list[tuple[str, str]]:
    """Build exact multi-scope SSE targets for a Tenure and every linked Session + Draft."""
    tid = str(tenure_id or "").strip()
    if not tid:
        return []
    targets: list[tuple[str, str]] = [("comparison", tid), ("ledger", tid), ("ledger", "all")]
    try:
        from sqlalchemy import select
        from app.models.tables import Session as SessionModel

        rows = db.execute(
            select(SessionModel.id, SessionModel.draft_id).where(
                SessionModel.tenure_id == tid,
                SessionModel.status != "trash",
            )
        ).all()
        for sid, did in rows:
            if sid:
                targets.append(("workspace", str(sid)))
                targets.append(("sessions", str(sid)))
            if did:
                targets.append(("workspace", str(did)))
    except Exception:
        pass
    return targets


def build_session_sync_targets(session: Any) -> list[tuple[str, str]]:
    """Build exact multi-scope SSE targets for a Session, its Draft, and its linked Tenure."""
    if session is None:
        return []
    targets: list[tuple[str, str]] = []
    sid = getattr(session, "id", None)
    did = getattr(session, "draft_id", None)
    tid = getattr(session, "tenure_id", None)
    if sid:
        targets.append(("workspace", str(sid)))
        targets.append(("sessions", str(sid)))
    if did:
        targets.append(("workspace", str(did)))
    targets.append(("sessions", "all"))
    if tid:
        targets.append(("comparison", str(tid)))
        targets.append(("ledger", str(tid)))
        targets.append(("ledger", "all"))
    return targets


def publish_realtime_update(
    *,
    scope: str,
    resource_id: str = "all",
    actor: Any = None,
    summary: str | None = None,
    extra_scopes: Iterable[str] | None = None,
    targets: Sequence[tuple[str, str]] | None = None,
    origin_tab_id: str | None = None,
    changed_fields: Sequence[str] | None = None,
    entry_id: str | None = None,
    action_kind: str | None = None,
    extra_payload: dict[str, Any] | None = None,
) -> int:
    """Convenience helper for routers to emit updates right after db.commit()."""
    actor_id = getattr(actor, "id", None) if actor is not None else None
    actor_email = getattr(actor, "email", None) if actor is not None else None
    actor_name = getattr(actor, "name", None) if actor is not None else None
    clean_tab = origin_tab_id.strip() if isinstance(origin_tab_id, str) and origin_tab_id.strip() else None
    return realtime_hub.publish_update(
        scope=scope,
        resource_id=str(resource_id or "all"),
        actor_id=actor_id,
        actor_email=actor_email,
        actor_name=actor_name or actor_email,
        summary=summary,
        extra_scopes=extra_scopes,
        targets=targets,
        origin_tab_id=clean_tab,
        changed_fields=changed_fields,
        entry_id=entry_id,
        action_kind=action_kind,
        extra_payload=extra_payload,
    )


def format_sse_message(event_name: str, payload: dict[str, Any]) -> str:
    """Serialize an SSE frame safely (UTF-8 JSON)."""
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
