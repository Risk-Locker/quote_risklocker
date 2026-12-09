"use client";

import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import { clearWorkspaceReferenceCache } from "./workspace-reference-cache";

export type PortalKey = "motor" | "non_motor";
export type PortalRole = "none" | "staff" | "admin";
export type PortalRolesMap = Record<PortalKey, PortalRole>;

export type User = {
  id: string;
  email: string;
  role: string;
  name?: string;
  status?: string;
  stage_label?: string;
  portal_roles?: PortalRolesMap;
  accessible_portals?: PortalKey[];
  google_email?: string | null;
  otp_email?: string | null;
  alert_email?: string | null;
  google_sub_linked?: boolean;
  google_linked_at?: string | null;
  auth_notified_at?: string | null;
};

export function getPortalRole(user: User | null | undefined, portal: PortalKey): PortalRole {
  if (!user) return "none";
  const explicit = user.portal_roles?.[portal];
  if (explicit === "none" || explicit === "staff" || explicit === "admin") {
    return explicit;
  }
  const roleLower = (user.role || "").toLowerCase();
  if (roleLower === "dev" || roleLower === "admin") return "admin";
  if (roleLower === "staff") return "staff";
  return "none";
}

export function hasPortalAccess(user: User | null | undefined, portal: PortalKey): boolean {
  const role = getPortalRole(user, portal);
  return role === "staff" || role === "admin";
}

export function hasPortalAdmin(user: User | null | undefined, portal: PortalKey): boolean {
  if (!user) return false;
  if ((user.role || "").toLowerCase() === "dev") {
    return hasPortalAccess(user, portal);
  }
  return getPortalRole(user, portal) === "admin";
}

export function getAccessiblePortals(user: User | null | undefined): PortalKey[] {
  const out: PortalKey[] = [];
  if (hasPortalAccess(user, "motor")) out.push("motor");
  if (hasPortalAccess(user, "non_motor")) out.push("non_motor");
  return out;
}

export function getDefaultLandingRoute(user: User | null | undefined): string {
  const portals = getAccessiblePortals(user);
  if (portals.length === 1) {
    return portals[0] === "non_motor" ? "/non-motor" : "/upload/marketing-comparison";
  }
  return "/hub";
}

let cachedUser: User | null | undefined;
let cacheTime = 0;
const CACHE_MS = 300_000;

export function clearAuthCache() {
  cachedUser = undefined;
  cacheTime = 0;
  clearWorkspaceReferenceCache();
}

export function useAuth() {
  const [user, setUser] = useState<User | null | undefined>(
    cacheTime && Date.now() - cacheTime < CACHE_MS ? cachedUser : undefined
  );

  useEffect(() => {
    if (cacheTime && Date.now() - cacheTime < CACHE_MS) {
      setUser(cachedUser);
      return;
    }
    let cancelled = false;
    fetch(`${API_BASE}/auth/me`, { credentials: "include", cache: "no-store" })
      .then(async (response) => {
        if (cancelled) return;
        if (response.ok) {
          const data = await response.json();
          cachedUser = data as User;
          cacheTime = Date.now();
          setUser(cachedUser);
        } else {
          // Never cache a negative (logged-out) result: a fresh login in the
          // same session would otherwise keep bouncing back to /login for the
          // cache window. Only successful responses are cached.
          setUser(null);
        }
      })
      .catch(() => {
        if (!cancelled) setUser(null);
      });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    // Re-validate when a page is restored from the browser back/forward cache
    // (bfcache): a logged-out user could otherwise keep seeing a protected
    // page after pressing Back without any navigation event firing.
    function onPageshow(event: PageTransitionEvent) {
      if (!event.persisted) return;
      clearAuthCache();
      fetch(`${API_BASE}/auth/me`, { credentials: "include", cache: "no-store" })
        .then(async (response) => {
          if (response.ok) {
            const data = await response.json();
            cachedUser = data as User;
            cacheTime = Date.now();
            setUser(cachedUser);
          } else {
            setUser(null);
          }
        })
        .catch(() => setUser(null));
    }
    window.addEventListener("pageshow", onPageshow);
    const onAuthExpired = () => {
      clearAuthCache();
      setUser(null);
    };
    window.addEventListener("rl_auth_expired", onAuthExpired);
    let authBc: BroadcastChannel | null = null;
    try {
      authBc = new BroadcastChannel("risklocker_auth");
      authBc.onmessage = (ev: MessageEvent) => {
        if (ev?.data?.type === "logout") {
          clearAuthCache();
          setUser(null);
          if (!window.location.pathname.startsWith("/login")) {
            window.location.href = "/login?error=session_revoked";
          }
        }
      };
    } catch {
      authBc = null;
    }
    return () => {
      window.removeEventListener("pageshow", onPageshow);
      window.removeEventListener("rl_auth_expired", onAuthExpired);
      if (authBc) {
        try {
          authBc.close();
        } catch {
          // Ignore close errors
        }
      }
    };
  }, []);

  return { user, loading: user === undefined };
}
