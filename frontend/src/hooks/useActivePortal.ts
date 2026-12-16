"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { hasPortalAccess, useAuth } from "@/lib/auth";

export type ActivePortalMode = "motor" | "non_motor";

/**
 * Resolve the active portal across shared /settings/* and /inbox routes
 * using sticky sessionStorage (`rl_active_portal`) and user portal access.
 */
export function useActivePortal() {
  const pathname = usePathname() || "";
  const { user, loading: authLoading } = useAuth();
  const [storedPortal, setStoredPortal] = useState<ActivePortalMode>("motor");
  const [portalSynced, setPortalSynced] = useState(false);

  const canMotor = hasPortalAccess(user, "motor");
  const canNonMotor = hasPortalAccess(user, "non_motor");
  const isNonMotorRoute = pathname.startsWith("/non-motor");
  const isSettingsRoute = pathname.startsWith("/settings");
  const isSharedSystemRoute = isSettingsRoute || pathname === "/inbox";

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      if (isNonMotorRoute) {
        window.sessionStorage.setItem("rl_active_portal", "non_motor");
        setStoredPortal("non_motor");
      } else if (!isSharedSystemRoute && !pathname.startsWith("/hub")) {
        window.sessionStorage.setItem("rl_active_portal", "motor");
        setStoredPortal("motor");
      } else {
        const raw = window.sessionStorage.getItem("rl_active_portal");
        if (raw === "non_motor" || raw === "motor") {
          setStoredPortal(raw);
        }
      }
    } catch {
      // Best effort sessionStorage read/write.
    } finally {
      setPortalSynced(true);
    }
  }, [pathname, isNonMotorRoute, isSharedSystemRoute]);

  const isNonMotorPortal =
    isNonMotorRoute ||
    (isSharedSystemRoute && canNonMotor && (!canMotor || storedPortal === "non_motor"));

  return {
    activePortal: (isNonMotorPortal ? "non_motor" : "motor") as ActivePortalMode,
    isNonMotorPortal,
    isNonMotorRoute,
    isSettingsRoute,
    isSharedSystemRoute,
    portalSynced,
    canMotor,
    canNonMotor,
    user,
    authLoading,
  };
}
