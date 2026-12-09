"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import type { Route } from "next";
import { API_BASE, CLIENT_TAB_ID, api } from "@/lib/api";
import { hasPortalAdmin, useAuth } from "@/lib/auth";
import { subscribeUserActivity, type UserActivityItem } from "@/hooks/useRealtimeSync";

export interface PartialActivityReport {
  page_kind?: string;
  page_label?: string;
  resource_scope?: string | null;
  resource_id?: string | null;
  vehicle_no?: string | null;
  customer_name?: string | null;
  action_label?: string | null;
}

interface AdminFollowContextValue {
  liveStaff: UserActivityItem[];
  followedUserId: string | null;
  followedActivity: UserActivityItem | null;
  isFollowing: boolean;
  isObserverRole: boolean;
  followUser: (userId: string) => void;
  stopFollowing: () => void;
  reportActivity: (partial: PartialActivityReport) => void;
}

const NOOP_FOLLOW_CTX: AdminFollowContextValue = {
  liveStaff: [],
  followedUserId: null,
  followedActivity: null,
  isFollowing: false,
  isObserverRole: false,
  followUser: () => undefined,
  stopFollowing: () => undefined,
  reportActivity: () => undefined,
};

const AdminFollowContext = createContext<AdminFollowContextValue>(NOOP_FOLLOW_CTX);

const FOLLOW_STORAGE_KEY = "rl_admin_follow_user_id";
const WORKFLOW_PAGE_KINDS = new Set(["upload", "staging", "comparison", "quotation"]);

function classifyRoute(pathname: string): {
  pageKind: string;
  pageLabel: string;
  portal: "motor" | "non_motor" | "platform";
  resourceScope: string | null;
  resourceId: string | null;
} {
  const path = pathname || "/";
  if (path.startsWith("/non-motor/compare")) {
    return {
      pageKind: "comparison",
      pageLabel: "Non-Motor Comparison",
      portal: "non_motor",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path.startsWith("/non-motor/ledger")) {
    return {
      pageKind: "ledger",
      pageLabel: "Non-Motor Ledger",
      portal: "non_motor",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path.startsWith("/non-motor/intake")) {
    return {
      pageKind: "upload",
      pageLabel: "Non-Motor Intake",
      portal: "non_motor",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path.startsWith("/non-motor/structure")) {
    return {
      pageKind: "other",
      pageLabel: "Non-Motor Structure",
      portal: "non_motor",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path.startsWith("/non-motor")) {
    return {
      pageKind: "dashboard",
      pageLabel: "Non-Motor Overview",
      portal: "non_motor",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path === "/hub" || path.startsWith("/hub?")) {
    return {
      pageKind: "dashboard",
      pageLabel: "Portal Hub",
      portal: "platform",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path.startsWith("/upload/batches/") || path.startsWith("/upload/runs/")) {
    const parts = path.split("/").filter(Boolean);
    return {
      pageKind: "staging",
      pageLabel: "Upload Staging",
      portal: "motor",
      resourceScope: "upload_runs",
      resourceId: parts[2] || null,
    };
  }
  if (path.startsWith("/upload")) {
    return {
      pageKind: "upload",
      pageLabel: "Upload Screen",
      portal: "motor",
      resourceScope: "upload",
      resourceId: null,
    };
  }
  if (path.startsWith("/comparison")) {
    const parts = path.split("/").filter(Boolean);
    return {
      pageKind: "comparison",
      pageLabel: "Comparison Workspace",
      portal: "motor",
      resourceScope: "comparison",
      resourceId: parts[1] || null,
    };
  }
  if (/^\/sessions\/(sandbox\/)?[^/]+/.test(path)) {
    const parts = path.split("/").filter(Boolean);
    const sid = parts[1] === "sandbox" ? parts[2] : parts[1];
    return {
      pageKind: "quotation",
      pageLabel: "Quotation Workspace",
      portal: "motor",
      resourceScope: "workspace",
      resourceId: sid || null,
    };
  }
  if (path.startsWith("/ledger") || path.startsWith("/tenures")) {
    return {
      pageKind: "ledger",
      pageLabel: "Motor Renewal Ledger",
      portal: "motor",
      resourceScope: "ledger",
      resourceId: "all",
    };
  }
  if (path === "/" || path === "/dashboard" || path === "/sessions") {
    return {
      pageKind: "dashboard",
      pageLabel: path === "/sessions" ? "Sessions Directory" : "Main Page",
      portal: "motor",
      resourceScope: null,
      resourceId: null,
    };
  }
  if (path.startsWith("/client-records")) {
    return { pageKind: "other", pageLabel: "Client Records", portal: "motor", resourceScope: null, resourceId: null };
  }
  if (path.startsWith("/settings")) {
    return { pageKind: "other", pageLabel: "Platform Settings", portal: "platform", resourceScope: null, resourceId: null };
  }
  return { pageKind: "other", pageLabel: "Workspace", portal: "motor", resourceScope: null, resourceId: null };
}

export function AdminFollowProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const { user } = useAuth();

  const roleLower = (user?.role || "").toLowerCase();
  const isObserverRole =
    roleLower === "dev" ||
    roleLower === "admin" ||
    hasPortalAdmin(user, "motor") ||
    hasPortalAdmin(user, "non_motor");

  const [liveStaff, setLiveStaff] = useState<UserActivityItem[]>([]);
  const [followedUserId, setFollowedUserId] = useState<string | null>(null);

  const flowIdRef = useRef<string | null>(null);
  const flowStartedAtRef = useRef<string | null>(null);
  const stepStartedAtRef = useRef<string>(new Date().toISOString());
  const lastRouteRef = useRef<string>("");
  const contextMetaRef = useRef<PartialActivityReport>({});
  const lastAutoNavRouteRef = useRef<string | null>(null);
  const sendActivityRef = useRef<() => void>(() => undefined);

  // Restore stored follow target & read ?follow=<userId> without useSearchParams (Next 15 Suspense-safe)
  useEffect(() => {
    if (!isObserverRole || typeof window === "undefined") {
      setFollowedUserId(null);
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const paramFollow = params.get("follow");
    if (paramFollow && paramFollow.trim()) {
      const cleanId = paramFollow.trim();
      setFollowedUserId(cleanId);
      try {
        sessionStorage.setItem(FOLLOW_STORAGE_KEY, cleanId);
      } catch {
        // Ignore storage restrictions
      }
      return;
    }
    try {
      const saved = sessionStorage.getItem(FOLLOW_STORAGE_KEY);
      if (saved && saved.trim()) {
        setFollowedUserId(saved.trim());
      }
    } catch {
      // Ignore storage restrictions
    }
  }, [isObserverRole]);

  const followUser = useCallback(
    (targetUserId: string) => {
      if (!isObserverRole || !targetUserId) return;
      lastAutoNavRouteRef.current = null;
      setFollowedUserId(targetUserId);
      try {
        sessionStorage.setItem(FOLLOW_STORAGE_KEY, targetUserId);
      } catch {
        // Ignore storage restrictions
      }
    },
    [isObserverRole],
  );

  const stopFollowing = useCallback(() => {
    lastAutoNavRouteRef.current = null;
    setFollowedUserId(null);
    try {
      sessionStorage.removeItem(FOLLOW_STORAGE_KEY);
    } catch {
      // Ignore storage restrictions
    }
  }, []);

  // Admin / Dev observer feed
  useEffect(() => {
    if (!isObserverRole || !user?.id) {
      setLiveStaff([]);
      return;
    }
    let cancelled = false;
    api<{ staff: UserActivityItem[] }>("/realtime/live-staff")
      .then((res) => {
        if (!cancelled && Array.isArray(res?.staff)) {
          setLiveStaff(res.staff.filter((item) => item.user_id !== user.id));
        }
      })
      .catch(() => undefined);

    const unsubscribe = subscribeUserActivity((ev) => {
      if (Array.isArray(ev?.staff)) {
        setLiveStaff(ev.staff.filter((item) => item.user_id !== user.id));
      } else if (ev?.type === "upsert" && ev.activity && ev.activity.user_id !== user.id) {
        const nextItem = ev.activity;
        setLiveStaff((prev) => {
          const rest = prev.filter((item) => item.user_id !== nextItem.user_id);
          return [...rest, nextItem].sort((a, b) => a.user_name.localeCompare(b.user_name));
        });
      } else if (ev?.type === "leave" && ev.user_id) {
        setLiveStaff((prev) => prev.filter((item) => item.user_id !== ev.user_id));
      }
    });

    const refreshInterval = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        api<{ staff: UserActivityItem[] }>("/realtime/live-staff")
          .then((res) => {
            if (!cancelled && Array.isArray(res?.staff)) {
              setLiveStaff(res.staff.filter((item) => item.user_id !== user.id));
            }
          })
          .catch(() => undefined);
      }
    }, 30000);

    return () => {
      cancelled = true;
      unsubscribe();
      window.clearInterval(refreshInterval);
    };
  }, [isObserverRole, user?.id]);

  // Report current user screen + timing to backend
  const sendCurrentActivity = useCallback(() => {
    if (!user?.id || typeof window === "undefined") return;
    if (pathname === "/login" || pathname.startsWith("/auth")) return;

    const search = window.location.search || "";
    const fullRoute = `${pathname}${search}`;
    const routeChanged = fullRoute !== lastRouteRef.current;
    const base = classifyRoute(pathname);
    const override = routeChanged ? {} : contextMetaRef.current;

    const pageKind = override.page_kind || base.pageKind;
    const pageLabel = override.page_label || base.pageLabel;
    const inWorkflow = WORKFLOW_PAGE_KINDS.has(pageKind);

    if (routeChanged) {
      lastRouteRef.current = fullRoute;
      contextMetaRef.current = {};
      stepStartedAtRef.current = new Date().toISOString();
      if (inWorkflow) {
        if (!flowStartedAtRef.current) {
          flowIdRef.current = `flow_${Date.now()}`;
          flowStartedAtRef.current = stepStartedAtRef.current;
        }
      } else {
        flowIdRef.current = null;
        flowStartedAtRef.current = null;
      }
    }

    const searchTenureId = new URLSearchParams(search).get("tenure_id");
    const resourceScope = override.resource_scope ?? base.resourceScope;
    const resourceId = override.resource_id ?? searchTenureId ?? base.resourceId;
    const isActiveTab = typeof document === "undefined" ? true : document.visibilityState === "visible";

    void api("/realtime/activity", {
      method: "POST",
      body: JSON.stringify({
        tab_id: CLIENT_TAB_ID,
        route: fullRoute.slice(0, 300),
        page_kind: pageKind,
        page_label: pageLabel,
        portal: base.portal,
        resource_scope: resourceScope,
        resource_id: resourceId,
        vehicle_no: override.vehicle_no || null,
        customer_name: override.customer_name || null,
        action_label: followedUserId ? "Following staff" : override.action_label || null,
        flow_id: flowIdRef.current,
        flow_started_at: flowStartedAtRef.current,
        step_started_at: stepStartedAtRef.current,
        is_active_tab: isActiveTab,
      }),
    }).catch(() => undefined);
  }, [user?.id, pathname, followedUserId]);

  sendActivityRef.current = sendCurrentActivity;

  const reportActivity = useCallback((partial: PartialActivityReport) => {
    contextMetaRef.current = { ...contextMetaRef.current, ...partial };
    sendActivityRef.current();
  }, []);

  useEffect(() => {
    if (!user?.id) return;
    sendCurrentActivity();

    const timer = window.setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        sendCurrentActivity();
      }
    }, 25000);

    const onVisibility = () => {
      sendCurrentActivity();
    };

    const sendLeaveBeacon = () => {
      try {
        const body = JSON.stringify({ tab_id: CLIENT_TAB_ID });
        if (typeof navigator !== "undefined" && typeof navigator.sendBeacon === "function") {
          const blob = new Blob([body], { type: "text/plain;charset=UTF-8" });
          navigator.sendBeacon(`${API_BASE}/realtime/activity/leave`, blob);
        } else {
          void fetch(`${API_BASE}/realtime/activity/leave`, {
            method: "POST",
            credentials: "include",
            keepalive: true,
            headers: { "Content-Type": "application/json" },
            body,
          });
        }
      } catch {
        // Ignore beacon failures
      }
    };

    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", sendLeaveBeacon);
    window.addEventListener("beforeunload", sendLeaveBeacon);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", sendLeaveBeacon);
      window.removeEventListener("beforeunload", sendLeaveBeacon);
    };
  }, [user?.id, sendCurrentActivity]);

  const followedActivity = useMemo(() => {
    if (!followedUserId) return null;
    return liveStaff.find((item) => item.user_id === followedUserId) || null;
  }, [liveStaff, followedUserId]);

  const isFollowing = Boolean(isObserverRole && followedUserId);

  // Spectator auto-navigation: follow staff screen transitions cleanly (never acquires lock)
  useEffect(() => {
    if (!isFollowing || !followedActivity?.route || typeof window === "undefined") return;
    const targetRoute = followedActivity.route;
    if (!targetRoute.startsWith("/") || targetRoute.startsWith("/login") || targetRoute.startsWith("/settings/security")) {
      return;
    }
    if (lastAutoNavRouteRef.current === targetRoute) return;
    lastAutoNavRouteRef.current = targetRoute;
    const currentFull = `${pathname}${window.location.search || ""}`;
    if (currentFull !== targetRoute) {
      router.push(targetRoute as Route);
    }
  }, [isFollowing, followedActivity?.route, pathname, router]);

  const value = useMemo<AdminFollowContextValue>(
    () => ({
      liveStaff,
      followedUserId,
      followedActivity,
      isFollowing,
      isObserverRole,
      followUser,
      stopFollowing,
      reportActivity,
    }),
    [liveStaff, followedUserId, followedActivity, isFollowing, isObserverRole, followUser, stopFollowing, reportActivity],
  );

  return <AdminFollowContext.Provider value={value}>{children}</AdminFollowContext.Provider>;
}

export function useAdminFollow(): AdminFollowContextValue {
  return useContext(AdminFollowContext);
}
