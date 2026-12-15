"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { API_BASE, CLIENT_TAB_ID, api, getCsrfToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export type RealtimeScope = "ledger" | "comparison" | "workspace" | "sessions" | "clients" | "upload_runs" | "subagents";

export interface RealtimeEditor {
  scope: RealtimeScope;
  resource_id: string;
  user_id: string;
  user_email: string;
  user_name: string;
  field?: string | null;
  tab_id?: string | null;
  entered_at?: string;
  updated_at: string;
}

export interface RealtimeUpdateEvent {
  scope: RealtimeScope;
  resource_id: string;
  actor_id?: string | null;
  actor_email?: string | null;
  actor_name?: string | null;
  origin_tab_id?: string | null;
  summary?: string | null;
  changed_fields?: string[];
  entry_id?: string | null;
  action_kind?: string | null;
  replaced_session_ids?: string[];
  replacement_session_id?: string | null;
  version: number;
  timestamp: string;
}

export interface LockRequestItem {
  requester_id: string;
  requester_name: string;
  requester_email: string;
  requested_at: string;
}

export interface RecentChangeMarker {
  actorName: string;
  actionKind?: string | null;
  expiresAt: number;
}

export interface UserActivityItem {
  user_id: string;
  user_email: string;
  user_name: string;
  user_role: string;
  tab_id: string;
  route: string;
  page_kind: string;
  page_label: string;
  portal?: "motor" | "non_motor" | "platform";
  resource_scope?: string | null;
  resource_id?: string | null;
  vehicle_no?: string | null;
  customer_name?: string | null;
  action_label?: string | null;
  flow_id?: string | null;
  flow_started_at?: string | null;
  step_started_at?: string | null;
  updated_at: string;
  is_active_tab?: boolean;
}

export interface UserActivityRealtimeEvent {
  type: "upsert" | "leave";
  activity?: UserActivityItem;
  user_id?: string;
  tab_id?: string | null;
  staff?: UserActivityItem[];
  timestamp: string;
}

type ActivityListener = (payload: UserActivityRealtimeEvent) => void;

interface RealtimePresenceEvent {
  scope: RealtimeScope;
  resource_id: string;
  active_editors: RealtimeEditor[];
  lock_owner_id?: string | null;
  lock_owner_name?: string | null;
  lock_owner_email?: string | null;
  pending_requests?: LockRequestItem[];
  timestamp: string;
}

type Listener = {
  onConnected: (payload: { user_id?: string; version?: number }) => void;
  onPresence: (payload: RealtimePresenceEvent) => void;
  onUpdated: (payload: RealtimeUpdateEvent) => void;
  onConnectionChange: (connected: boolean) => void;
  onErrorCountChange?: (consecutiveErrors: number) => void;
};

// Shared singleton EventSource + BroadcastChannel fan-out across 10+ browser tabs.
class RealtimeClientSingleton {
  private es: EventSource | null = null;
  private bc: BroadcastChannel | null = null;
  private seenKeys = new Set<string>();
  private seenOrder: string[] = [];
  private listeners = new Set<Listener>();
  private activityListeners = new Set<ActivityListener>();
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private teardownTimer: ReturnType<typeof setTimeout> | null = null;
  private backoffMs = 1000;
  private consecutiveErrors = 0;
  private isConnected = false;

  subscribe(listener: Listener): () => void {
    this.cancelTeardown();
    this.listeners.add(listener);
    listener.onConnectionChange(this.isConnected);
    listener.onErrorCountChange?.(this.consecutiveErrors);
    this.ensureBroadcastChannel();
    this.ensureConnected();
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size === 0 && this.activityListeners.size === 0) {
        this.scheduleTeardown();
      }
    };
  }

  subscribeActivity(listener: ActivityListener): () => void {
    this.cancelTeardown();
    this.activityListeners.add(listener);
    this.ensureConnected();
    return () => {
      this.activityListeners.delete(listener);
      if (this.listeners.size === 0 && this.activityListeners.size === 0) {
        this.scheduleTeardown();
      }
    };
  }

  private rememberEvent(payload: RealtimeUpdateEvent): boolean {
    const key = `${payload.version}:${payload.scope}:${payload.resource_id}:${payload.timestamp}`;
    if (this.seenKeys.has(key)) return false;
    this.seenKeys.add(key);
    this.seenOrder.push(key);
    if (this.seenOrder.length > 128) {
      const oldest = this.seenOrder.shift();
      if (oldest) this.seenKeys.delete(oldest);
    }
    return true;
  }

  private ensureBroadcastChannel() {
    if (typeof BroadcastChannel === "undefined" || this.bc) return;
    try {
      const bc = new BroadcastChannel("risklocker-realtime-v1");
      bc.onmessage = (ev: MessageEvent) => {
        const msg = ev?.data;
        if (!msg || msg.sourceTabId === CLIENT_TAB_ID) return;
        if (msg.type === "updated" && msg.payload) {
          const data = msg.payload as RealtimeUpdateEvent;
          if (this.rememberEvent(data)) {
            this.listeners.forEach((l) => l.onUpdated(data));
          }
        }
      };
      this.bc = bc;
    } catch {
      this.bc = null;
    }
  }

  private setConnected(next: boolean) {
    if (this.isConnected === next) return;
    this.isConnected = next;
    this.listeners.forEach((l) => l.onConnectionChange(next));
  }

  private ensureConnected() {
    if (typeof window === "undefined" || this.es) return;
    try {
      const es = new EventSource(`${API_BASE}/realtime/events`, { withCredentials: true });
      this.es = es;

      es.addEventListener("connected", (ev: MessageEvent) => {
        this.backoffMs = 1000;
        this.consecutiveErrors = 0;
        this.listeners.forEach((l) => l.onErrorCountChange?.(0));
        this.setConnected(true);
        try {
          const data = JSON.parse(ev.data || "{}");
          this.listeners.forEach((l) => l.onConnected(data));
        } catch {
          // Ignore malformed frame
        }
      });

      es.addEventListener("presence", (ev: MessageEvent) => {
        try {
          const data = JSON.parse(ev.data || "{}") as RealtimePresenceEvent;
          this.listeners.forEach((l) => l.onPresence(data));
        } catch {
          // Ignore malformed frame
        }
      });

      es.addEventListener("updated", (ev: MessageEvent) => {
        try {
          const data = JSON.parse(ev.data || "{}") as RealtimeUpdateEvent;
          if (!this.rememberEvent(data)) return;
          this.listeners.forEach((l) => l.onUpdated(data));
          try {
            this.bc?.postMessage({ sourceTabId: CLIENT_TAB_ID, type: "updated", payload: data });
          } catch {
            // BroadcastChannel optional
          }
        } catch {
          // Ignore malformed frame
        }
      });

      es.addEventListener("user_activity", (ev: MessageEvent) => {
        try {
          const data = JSON.parse(ev.data || "{}") as UserActivityRealtimeEvent;
          this.activityListeners.forEach((l) => l(data));
        } catch {
          // Ignore malformed frame
        }
      });

      es.addEventListener("session_revoked", (ev: MessageEvent) => {
        let reason = "session_revoked";
        try {
          const data = JSON.parse(ev.data || "{}") as { reason?: string };
          if (data?.reason) reason = data.reason;
        } catch {
          // Default reason
        }
        try {
          const authBc = new BroadcastChannel("risklocker_auth");
          authBc.postMessage({ type: "logout", reason });
          authBc.close();
        } catch {
          // BroadcastChannel optional
        }
        window.dispatchEvent(new Event("rl_auth_expired"));
        this.teardown();
        if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
          window.location.href = `/login?error=session_revoked&reason=${encodeURIComponent(`Session ended (${reason})`)}`;
        }
      });

      es.onerror = () => {
        this.consecutiveErrors += 1;
        this.listeners.forEach((l) => l.onErrorCountChange?.(this.consecutiveErrors));
        this.setConnected(false);
        this.es?.close();
        this.es = null;
        if ((this.listeners.size > 0 || this.activityListeners.size > 0) && !this.reconnectTimer) {
          const wait = this.backoffMs;
          this.backoffMs = Math.min(this.backoffMs * 2, 10000);
          this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null;
            this.ensureConnected();
          }, wait);
        }
      };
    } catch {
      this.setConnected(false);
    }
  }

  private cancelTeardown() {
    if (this.teardownTimer) {
      clearTimeout(this.teardownTimer);
      this.teardownTimer = null;
    }
  }

  private scheduleTeardown() {
    if (this.teardownTimer) return;
    // Grace period keeps EventSource alive across Next.js route switches between AppShell pages.
    this.teardownTimer = setTimeout(() => {
      this.teardownTimer = null;
      if (this.listeners.size === 0 && this.activityListeners.size === 0) {
        this.teardown();
      }
    }, 1500);
  }

  private teardown() {
    this.cancelTeardown();
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.es) {
      this.es.close();
      this.es = null;
    }
    if (this.bc) {
      try {
        this.bc.close();
      } catch {
        // Ignore close error
      }
      this.bc = null;
    }
    this.setConnected(false);
  }
}

const singleton = new RealtimeClientSingleton();

export function subscribeUserActivity(listener: ActivityListener): () => void {
  return singleton.subscribeActivity(listener);
}

export interface UseRealtimeSyncOptions {
  scope: RealtimeScope;
  resourceId?: string;
  hasUnsavedChanges?: boolean;
  onRemoteUpdate?: (event: RealtimeUpdateEvent) => void | Promise<void>;
  enabled?: boolean;
  registerPresenceOnMount?: boolean;
  observerOnly?: boolean;
  paused?: boolean;
  debounceMs?: number;
}

function isUserTypingInInput(): boolean {
  if (typeof document === "undefined") return false;
  const el = document.activeElement as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

export function useRealtimeSync({
  scope,
  resourceId = "all",
  hasUnsavedChanges = false,
  onRemoteUpdate,
  enabled = true,
  registerPresenceOnMount,
  observerOnly = false,
  paused = false,
  debounceMs = 60,
}: UseRealtimeSyncOptions) {
  const { user } = useAuth();
  const isActive = Boolean(enabled && user?.id);
  const [connected, setConnected] = useState(false);
  const [sseDegraded, setSseDegraded] = useState(false);
  const [presenceHealthy, setPresenceHealthy] = useState(false);
  const [activeEditors, setActiveEditors] = useState<RealtimeEditor[]>([]);
  const [lockOwnerId, setLockOwnerId] = useState<string | null>(null);
  const [lockOwnerName, setLockOwnerName] = useState<string | null>(null);
  const [pendingLockRequests, setPendingLockRequests] = useState<LockRequestItem[]>([]);
  const [pendingUpdate, setPendingUpdate] = useState<RealtimeUpdateEvent | null>(null);
  const [pendingUpdateCount, setPendingUpdateCount] = useState(0);
  const [recentChanges, setRecentChanges] = useState<Record<string, RecentChangeMarker>>({});

  const shouldRegisterPresence =
    !observerOnly && (registerPresenceOnMount ?? (scope === "workspace" || scope === "comparison"));

  const observerOnlyRef = useRef(observerOnly);
  observerOnlyRef.current = observerOnly;

  const pausedRef = useRef(paused);
  pausedRef.current = paused;

  const debounceMsRef = useRef(debounceMs);
  debounceMsRef.current = Math.max(0, debounceMs);

  const hasUnsavedRef = useRef(hasUnsavedChanges);
  hasUnsavedRef.current = hasUnsavedChanges;

  const connectedRef = useRef(connected);
  connectedRef.current = connected;

  const canEditRef = useRef(true);

  const onRemoteUpdateRef = useRef(onRemoteUpdate);
  onRemoteUpdateRef.current = onRemoteUpdate;

  const currentUserIdRef = useRef<string | undefined>(user?.id);
  currentUserIdRef.current = user?.id;

  const lastVersionRef = useRef<number>(0);
  const versionInitializedRef = useRef<boolean>(false);
  const refreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastPresenceSentAtRef = useRef<number>(0);
  const lastPresenceFieldRef = useRef<string | null>(null);
  const pollingDisabledRef = useRef<boolean>(false);
  const backoffUntilRef = useRef<number>(0);
  const consecutiveFailuresRef = useRef<number>(0);

  useEffect(() => {
    const keys = Object.keys(recentChanges);
    if (keys.length === 0) return;
    const earliest = Math.min(...Object.values(recentChanges).map((v) => v.expiresAt));
    const waitMs = Math.max(250, earliest - Date.now() + 50);
    const timer = setTimeout(() => {
      const nowTs = Date.now();
      setRecentChanges((prev) => {
        const next: Record<string, RecentChangeMarker> = {};
        let changed = false;
        for (const [k, v] of Object.entries(prev)) {
          if (v.expiresAt > nowTs) {
            next[k] = v;
          } else {
            changed = true;
          }
        }
        return changed ? next : prev;
      });
    }, waitMs);
    return () => clearTimeout(timer);
  }, [recentChanges]);

  useEffect(() => {
    lastVersionRef.current = 0;
    versionInitializedRef.current = false;
    pollingDisabledRef.current = false;
    backoffUntilRef.current = 0;
    consecutiveFailuresRef.current = 0;
    setLockOwnerId(null);
    setLockOwnerName(null);
    setPendingLockRequests([]);
    setPendingUpdate(null);
    setPendingUpdateCount(0);
  }, [scope, resourceId, user?.id]);

  useEffect(() => {
    if (paused && refreshTimerRef.current) {
      clearTimeout(refreshTimerRef.current);
      refreshTimerRef.current = null;
    }
  }, [paused]);

  const matchesTarget = useCallback(
    (eventScope: string, eventResourceId: string) => {
      if (eventScope !== scope) return false;
      if (resourceId === "all" || eventResourceId === "all") return true;
      return eventResourceId === resourceId;
    },
    [scope, resourceId],
  );

  const handleIncomingUpdate = useCallback((payload: RealtimeUpdateEvent) => {
    if (payload.origin_tab_id && payload.origin_tab_id === CLIENT_TAB_ID) {
      return;
    }
    const myId = currentUserIdRef.current;
    if (Array.isArray(payload.changed_fields) && payload.changed_fields.length > 0) {
      const actorName = payload.actor_name || payload.actor_email || "Teammate";
      const expiresAt = Date.now() + 10_000;
      setRecentChanges((prev) => {
        const next: Record<string, RecentChangeMarker> = {};
        const nowTs = Date.now();
        for (const [k, v] of Object.entries(prev)) {
          if (v.expiresAt > nowTs) next[k] = v;
        }
        if (payload.entry_id) {
          next[`entry:${payload.entry_id}`] = { actorName, actionKind: payload.action_kind, expiresAt };
        }
        for (const f of payload.changed_fields || []) {
          const cleanF = String(f || "").trim();
          if (!cleanF) continue;
          const markerKey = payload.entry_id ? `entry:${payload.entry_id}:${cleanF}` : cleanF;
          next[markerKey] = { actorName, actionKind: payload.action_kind, expiresAt };
        }
        return next;
      });
    }
    if (pausedRef.current) {
      if (refreshTimerRef.current) {
        clearTimeout(refreshTimerRef.current);
        refreshTimerRef.current = null;
      }
      setPendingUpdate(payload);
      setPendingUpdateCount((c) => c + 1);
      return;
    }
    if ((observerOnlyRef.current || !hasUnsavedRef.current) && !isUserTypingInInput()) {
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
      refreshTimerRef.current = setTimeout(() => {
        refreshTimerRef.current = null;
        if (pausedRef.current) {
          setPendingUpdate(payload);
          setPendingUpdateCount((c) => c + 1);
          return;
        }
        setPendingUpdate(null);
        setPendingUpdateCount(0);
        void onRemoteUpdateRef.current?.(payload);
      }, debounceMsRef.current);
      return;
    }

    // Never auto-wipe edits when unsaved changes exist or user is actively typing
    setPendingUpdate(payload);
    setPendingUpdateCount((c) => c + 1);
  }, []);

  // Fetch initial presence snapshot & fallback poll when SSE is disconnected.
  const fetchPresenceSnapshot = useCallback(async () => {
    if (!isActive || pollingDisabledRef.current || Date.now() < backoffUntilRef.current) return;
    try {
      const res = await api<{
        version: number;
        last_origin_tab_id?: string | null;
        last_actor_id?: string | null;
        last_actor_name?: string | null;
        last_summary?: string | null;
        active_editors: RealtimeEditor[];
        lock_owner_id?: string | null;
        lock_owner_name?: string | null;
        pending_requests?: LockRequestItem[];
      }>(`/realtime/presence?scope=${encodeURIComponent(scope)}&resource_id=${encodeURIComponent(resourceId)}`);
      consecutiveFailuresRef.current = 0;
      backoffUntilRef.current = 0;
      if (Array.isArray(res?.active_editors)) {
        setActiveEditors(res.active_editors);
      }
      if (res?.lock_owner_id !== undefined) {
        setLockOwnerId(res.lock_owner_id ?? null);
        setLockOwnerName(res.lock_owner_name ?? null);
      }
      if (Array.isArray(res?.pending_requests)) {
        setPendingLockRequests(res.pending_requests);
      }
      setPresenceHealthy(true);
      if (typeof res?.version === "number") {
        if (!versionInitializedRef.current) {
          versionInitializedRef.current = true;
          lastVersionRef.current = res.version;
          return;
        }
        if (res.version > lastVersionRef.current) {
          lastVersionRef.current = res.version;
          if (!connectedRef.current) {
            handleIncomingUpdate({
              scope,
              resource_id: resourceId,
              actor_id: res.last_actor_id,
              actor_name: res.last_actor_name,
              origin_tab_id: res.last_origin_tab_id,
              summary: res.last_summary || "Remote changes detected",
              version: res.version,
              timestamp: new Date().toISOString(),
            });
          }
        }
      }
    } catch (err) {
      const status = (err as { status?: number })?.status;
      const msg = err instanceof Error ? err.message : String(err || "");
      if (status === 401 || status === 403 || status === 422 || /\b(401|403|422)\b/.test(msg)) {
        pollingDisabledRef.current = true;
        return;
      }
      consecutiveFailuresRef.current += 1;
      const waitMs = Math.min(60_000, 10_000 * 2 ** Math.min(consecutiveFailuresRef.current - 1, 3));
      backoffUntilRef.current = Date.now() + waitMs;
    }
  }, [isActive, scope, resourceId, handleIncomingUpdate]);

  useEffect(() => {
    if (!isActive) return;
    if (shouldRegisterPresence) {
      void fetchPresenceSnapshot();
    }

    const unsubscribe = singleton.subscribe({
      onConnectionChange: (isConn) => setConnected(isConn),
      onErrorCountChange: (count) => {
        setSseDegraded(count >= 2);
        if (count >= 2 && !shouldRegisterPresence) {
          void fetchPresenceSnapshot();
        }
      },
      onConnected: (payload) => {
        if (payload?.user_id && !currentUserIdRef.current) {
          currentUserIdRef.current = payload.user_id;
        }
        if (shouldRegisterPresence) {
          void fetchPresenceSnapshot();
        }
      },
      onPresence: (payload) => {
        if (!matchesTarget(payload.scope, payload.resource_id)) return;
        setActiveEditors(Array.isArray(payload.active_editors) ? payload.active_editors : []);
        if (payload.lock_owner_id !== undefined) {
          setLockOwnerId(payload.lock_owner_id ?? null);
          setLockOwnerName(payload.lock_owner_name ?? null);
        }
        if (Array.isArray(payload.pending_requests)) {
          setPendingLockRequests(payload.pending_requests);
        }
      },
      onUpdated: (payload) => {
        if (!matchesTarget(payload.scope, payload.resource_id)) return;
        if (typeof payload.version === "number") {
          lastVersionRef.current = Math.max(lastVersionRef.current, payload.version);
          versionInitializedRef.current = true;
        }
        handleIncomingUpdate(payload);
      },
    });

    const fallbackInterval = setInterval(() => {
      if (
        typeof document !== "undefined" &&
        document.visibilityState === "visible" &&
        (!connectedRef.current || shouldRegisterPresence)
      ) {
        void fetchPresenceSnapshot();
      }
    }, 10000);

    return () => {
      unsubscribe();
      clearInterval(fallbackInterval);
      if (refreshTimerRef.current) {
        clearTimeout(refreshTimerRef.current);
        refreshTimerRef.current = null;
      }
    };
  }, [isActive, shouldRegisterPresence, matchesTarget, fetchPresenceSnapshot, handleIncomingUpdate]);

  const reportEditing = useCallback(
    async (field?: string | null) => {
      if (!isActive || observerOnlyRef.current) return;
      const cleanField = field ? field.slice(0, 120) : null;
      const now = Date.now();
      // Throttle heartbeats unless the focused field changed.
      if (cleanField === lastPresenceFieldRef.current && now - lastPresenceSentAtRef.current < 7000) {
        return;
      }
      lastPresenceFieldRef.current = cleanField;
      lastPresenceSentAtRef.current = now;
      try {
        const res = await api<{
          active_editors?: RealtimeEditor[];
          lock_owner_id?: string | null;
          lock_owner_name?: string | null;
          pending_requests?: LockRequestItem[];
        }>("/realtime/presence", {
          method: "POST",
          body: JSON.stringify({
            scope,
            resource_id: resourceId,
            field: cleanField,
            tab_id: CLIENT_TAB_ID,
          }),
        });
        if (Array.isArray(res?.active_editors)) setActiveEditors(res.active_editors);
        if (res?.lock_owner_id !== undefined) {
          setLockOwnerId(res.lock_owner_id ?? null);
          setLockOwnerName(res.lock_owner_name ?? null);
        }
        if (Array.isArray(res?.pending_requests)) setPendingLockRequests(res.pending_requests);
      } catch {
        // Non-blocking
      }
    },
    [enabled, scope, resourceId],
  );

  const hoverTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reportHoverFocus = useCallback(
    (fieldKey: string | null) => {
      if (!isActive) return;
      if (hoverTimerRef.current) {
        clearTimeout(hoverTimerRef.current);
        hoverTimerRef.current = null;
      }
      if (!fieldKey) {
        hoverTimerRef.current = setTimeout(() => {
          hoverTimerRef.current = null;
          void reportEditing(null);
        }, 250);
        return;
      }
      hoverTimerRef.current = setTimeout(() => {
        hoverTimerRef.current = null;
        void reportEditing(fieldKey);
      }, 220);
    },
    [isActive, reportEditing],
  );

  const reportFocus = useCallback(
    (fieldKey: string | null) => {
      void reportEditing(fieldKey);
    },
    [reportEditing],
  );

  const clearEditing = useCallback(async () => {
    if (!isActive) return;
    lastPresenceFieldRef.current = null;
    lastPresenceSentAtRef.current = 0;
    try {
      await api(`/realtime/presence?scope=${encodeURIComponent(scope)}&resource_id=${encodeURIComponent(resourceId)}`, {
        method: "DELETE",
      });
    } catch {
      // Non-blocking
    }
  }, [isActive, scope, resourceId]);

  useEffect(() => {
    if (!isActive || !shouldRegisterPresence) return;
    const sendHeartbeat = () => {
      void api<{
        active_editors?: RealtimeEditor[];
        lock_owner_id?: string | null;
        lock_owner_name?: string | null;
        pending_requests?: LockRequestItem[];
      }>("/realtime/presence", {
        method: "POST",
        body: JSON.stringify({
          scope,
          resource_id: resourceId,
          field: lastPresenceFieldRef.current,
          tab_id: CLIENT_TAB_ID,
        }),
      })
        .then((res) => {
          if (Array.isArray(res?.active_editors)) setActiveEditors(res.active_editors);
          if (res?.lock_owner_id !== undefined) {
            setLockOwnerId(res.lock_owner_id ?? null);
            setLockOwnerName(res.lock_owner_name ?? null);
          }
          if (Array.isArray(res?.pending_requests)) setPendingLockRequests(res.pending_requests);
        })
        .catch(() => undefined);
    };
    sendHeartbeat();
    const timer = setInterval(sendHeartbeat, 15000);

    const releaseViaBeacon = () => {
      try {
        const csrf = getCsrfToken();
        if (!csrf) return;
        const body = JSON.stringify({ scope, resource_id: resourceId });
        void fetch(`${API_BASE}/realtime/lock/release`, {
          method: "POST",
          credentials: "include",
          keepalive: true,
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
            "X-Client-Tab-Id": CLIENT_TAB_ID,
          },
          body,
        });
      } catch {
        // Ignore beacon failures on unload
      }
    };

    window.addEventListener("pagehide", releaseViaBeacon);
    window.addEventListener("beforeunload", releaseViaBeacon);
    return () => {
      clearInterval(timer);
      window.removeEventListener("pagehide", releaseViaBeacon);
      window.removeEventListener("beforeunload", releaseViaBeacon);
      void clearEditing();
    };
  }, [isActive, shouldRegisterPresence, scope, resourceId, clearEditing]);

  useEffect(() => {
    if (!isActive || shouldRegisterPresence) return;
    if (observerOnly) {
      void clearEditing();
    }
    return () => {
      void clearEditing();
    };
  }, [isActive, shouldRegisterPresence, observerOnly, clearEditing]);

  const sortedActiveEditors = useMemo(() => {
    return [...activeEditors].sort((a, b) => {
      if (lockOwnerId) {
        if (a.user_id === lockOwnerId && b.user_id !== lockOwnerId) return -1;
        if (b.user_id === lockOwnerId && a.user_id !== lockOwnerId) return 1;
      }
      return (a.entered_at || a.updated_at || "").localeCompare(b.entered_at || b.updated_at || "");
    });
  }, [activeEditors, lockOwnerId]);

  const primaryEditor = useMemo(() => {
    return sortedActiveEditors[0] ?? null;
  }, [sortedActiveEditors]);

  const myId = user?.id || currentUserIdRef.current;

  const canEdit = useMemo(() => {
    if (observerOnly) return false;
    if (!myId) return true;
    if (lockOwnerId) return lockOwnerId === myId;
    if (!primaryEditor) return true;
    return primaryEditor.user_id === myId;
  }, [observerOnly, lockOwnerId, primaryEditor, myId]);

  canEditRef.current = canEdit;
  const isPrimaryEditor = canEdit;

  const otherEditors = useMemo(() => {
    return sortedActiveEditors.filter((ed) => !myId || ed.user_id !== myId);
  }, [sortedActiveEditors, myId]);

  const transferControl = useCallback(
    async (targetUserId: string) => {
      if (!enabled || observerOnlyRef.current || !targetUserId) return;
      const res = await api<{
        active_editors?: RealtimeEditor[];
        lock_owner_id?: string | null;
        lock_owner_name?: string | null;
        pending_requests?: LockRequestItem[];
      }>("/realtime/lock/transfer", {
        method: "POST",
        body: JSON.stringify({ scope, resource_id: resourceId, target_user_id: targetUserId }),
      });
      if (Array.isArray(res?.active_editors)) setActiveEditors(res.active_editors);
      setLockOwnerId(res?.lock_owner_id ?? targetUserId);
      setLockOwnerName(res?.lock_owner_name ?? null);
      if (Array.isArray(res?.pending_requests)) setPendingLockRequests(res.pending_requests);
    },
    [enabled, scope, resourceId],
  );

  const forceTakeover = useCallback(async () => {
    if (!enabled || observerOnlyRef.current || !myId) return;
    const res = await api<{
      active_editors?: RealtimeEditor[];
      lock_owner_id?: string | null;
      lock_owner_name?: string | null;
      pending_requests?: LockRequestItem[];
    }>("/realtime/lock/transfer", {
      method: "POST",
      body: JSON.stringify({ scope, resource_id: resourceId, target_user_id: myId, force: true }),
    });
    if (Array.isArray(res?.active_editors)) setActiveEditors(res.active_editors);
    setLockOwnerId(res?.lock_owner_id ?? myId);
    setLockOwnerName(res?.lock_owner_name ?? null);
    if (Array.isArray(res?.pending_requests)) setPendingLockRequests(res.pending_requests);
  }, [enabled, scope, resourceId, myId]);

  const requestControl = useCallback(async () => {
    if (!enabled || observerOnlyRef.current) return;
    const res = await api<{
      active_editors?: RealtimeEditor[];
      lock_owner_id?: string | null;
      lock_owner_name?: string | null;
      pending_requests?: LockRequestItem[];
    }>("/realtime/lock/request", {
      method: "POST",
      body: JSON.stringify({ scope, resource_id: resourceId }),
    });
    if (Array.isArray(res?.active_editors)) setActiveEditors(res.active_editors);
    if (res?.lock_owner_id !== undefined) {
      setLockOwnerId(res.lock_owner_id ?? null);
      setLockOwnerName(res.lock_owner_name ?? null);
    }
    if (Array.isArray(res?.pending_requests)) setPendingLockRequests(res.pending_requests);
  }, [enabled, scope, resourceId]);

  const dismissLockRequest = useCallback(
    async (requesterId?: string) => {
      if (!enabled || observerOnlyRef.current) return;
      const res = await api<{
        pending_requests?: LockRequestItem[];
      }>("/realtime/lock/dismiss", {
        method: "POST",
        body: JSON.stringify({ scope, resource_id: resourceId, requester_id: requesterId }),
      });
      if (Array.isArray(res?.pending_requests)) setPendingLockRequests(res.pending_requests);
    },
    [enabled, scope, resourceId],
  );

  const refreshNow = useCallback(async () => {
    const ev = pendingUpdate ?? {
      scope,
      resource_id: resourceId,
      summary: "Manual refresh",
      version: lastVersionRef.current,
      timestamp: new Date().toISOString(),
    };
    setPendingUpdate(null);
    setPendingUpdateCount(0);
    await onRemoteUpdateRef.current?.(ev);
  }, [pendingUpdate, scope, resourceId]);

  const dismissPendingUpdate = useCallback(() => {
    setPendingUpdate(null);
    setPendingUpdateCount(0);
  }, []);

  const syncMode: "live" | "polling" | "connecting" = connected
    ? "live"
    : sseDegraded && presenceHealthy
      ? "polling"
      : "connecting";

  return {
    connected,
    syncMode,
    activeEditors: sortedActiveEditors,
    primaryEditor,
    isPrimaryEditor,
    canEdit,
    lockOwnerId,
    lockOwnerName: lockOwnerName || primaryEditor?.user_name || primaryEditor?.user_email || null,
    pendingLockRequests,
    otherEditors,
    pendingUpdate,
    pendingUpdateCount,
    recentChanges,
    reportEditing,
    reportFocus,
    reportHoverFocus,
    clearEditing,
    transferControl,
    forceTakeover,
    requestControl,
    dismissLockRequest,
    refreshNow,
    dismissPendingUpdate,
  };
}
