"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  Lock,
  Upload,
  Wrench,
  Gear,
  Users,
  Bell,
  Trash,
  SignOut,
  SquaresFour,
  FunnelSimple,
  Brain,
  SidebarSimple,
  List,
  X,
  ChartLineUp,
  CalendarBlank,
  Columns,
  ClockCounterClockwise,
  Robot,
  ShieldCheck,
  Car,
  Stack,
  SlidersHorizontal,
  FilePlus,
  HardDrives,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import {
  clearAuthCache,
  hasPortalAccess,
  hasPortalAdmin,
  useAuth,
} from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import { CopilotProvider } from "@/components/copilot/CopilotProvider";
import { GlobalAiCopilot } from "@/components/global-ai-copilot";
import { NonMotorCopilotProvider } from "@/components/non-motor/copilot/NonMotorCopilotProvider";
import { GlobalNonMotorCopilot } from "@/components/non-motor/copilot/GlobalNonMotorCopilot";
import { GeminiHeaderMeter } from "@/components/gemini-header-meter";
import { AdminFollowProvider } from "@/components/realtime/AdminFollowProvider";
import { AdminFollowHud } from "@/components/realtime/AdminFollowHud";
import { AdminLiveStaffMenu } from "@/components/realtime/AdminLiveStaffMenu";

interface NavItem {
  href: Route;
  label: string;
  icon: typeof Upload;
  staffRestricted?: boolean;
}

interface NavSection {
  title?: string;
  staffRestricted?: boolean;
  items: NavItem[];
}

const navSections: NavSection[] = [
  {
    title: "OPERATIONS",
    items: [
      { href: "/ledger" as Route, label: "Motor Renewal Ledger", icon: CalendarBlank },
      { href: "/sessions" as Route, label: "Sessions", icon: ClockCounterClockwise },
      { href: "/upload/marketing-comparison" as Route, label: "Upload & Intake", icon: Upload },
      { href: "/clients" as Route, label: "Clients & Subagents", icon: Users },
      { href: "/verification" as Route, label: "AI Verification", icon: ShieldCheck },
      { href: "/copilot" as Route, label: "AI Copilot", icon: Robot },
    ],
  },
  {
    title: "STUDIO & CONFIG",
    staffRestricted: true,
    items: [
      { href: "/builder/templates/quotation-templates" as Route, label: "Studio", icon: Wrench, staffRestricted: true },
      { href: "/extraction/company-detection" as Route, label: "Extraction & Aliases", icon: FunnelSimple, staffRestricted: true },
      { href: "/settings/system-checks", label: "Settings", icon: Gear, staffRestricted: true },
    ],
  },
  {
    title: "SYSTEM",
    staffRestricted: true,
    items: [
      { href: "/settings/security" as Route, label: "Security Monitor", icon: ShieldCheck, staffRestricted: true },
      { href: "/inbox", label: "Inbox", icon: Bell, staffRestricted: true },
      { href: "/trash", label: "Trash", icon: Trash, staffRestricted: true },
    ],
  },
];

const platformOnlySections: NavSection[] = [
  {
    title: "PLATFORM",
    staffRestricted: true,
    items: [
      { href: "/settings/ai-engine" as Route, label: "AI Engine", icon: Robot, staffRestricted: true },
      { href: "/settings/security" as Route, label: "Security Monitor", icon: ShieldCheck, staffRestricted: true },
      { href: "/settings/users" as Route, label: "Users & Portals", icon: Users, staffRestricted: true },
      { href: "/settings/backups" as Route, label: "Backups & Staging", icon: HardDrives, staffRestricted: true },
      { href: "/settings/system-checks" as Route, label: "System Checks", icon: Gear, staffRestricted: true },
    ],
  },
];

const nonMotorNavSections: NavSection[] = [
  {
    title: "NON-MOTOR OPERATIONS",
    items: [
      { href: "/non-motor" as Route, label: "Renewal Ledger", icon: CalendarBlank },
      { href: "/non-motor/compare" as Route, label: "Comparison Workspace", icon: Columns },
      { href: "/non-motor/copilot" as Route, label: "AI Copilot", icon: Robot },
    ],
  },
  {
    title: "CONFIGURATION",
    staffRestricted: true,
    items: [
      { href: "/non-motor/settings" as Route, label: "Non-Motor Settings", icon: SlidersHorizontal, staffRestricted: true },
    ],
  },
  {
    title: "SYSTEM",
    staffRestricted: true,
    items: [
      { href: "/settings/security" as Route, label: "Security Monitor", icon: ShieldCheck, staffRestricted: true },
      { href: "/inbox" as Route, label: "Inbox", icon: Bell, staffRestricted: true },
      { href: "/non-motor/trash" as Route, label: "Trash", icon: Trash, staffRestricted: true },
    ],
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const [signingOut, setSigningOut] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [activePortal, setActivePortal] = useState<"motor" | "non_motor">("motor");
  const [portalSynced, setPortalSynced] = useState(false);
  const [latestPolicyIssue, setLatestPolicyIssue] = useState<{
    tenure_id?: string;
    vehicle_no?: string;
    company?: string;
    timestamp?: number;
    count?: number;
    vehicles?: string[];
  } | null>(null);

  useEffect(() => {
    try {
      const stored = localStorage.getItem("rl_latest_policy_issue");
      if (stored) {
        const parsed = JSON.parse(stored);
        // Only show if generated within the last 8 seconds
        if (parsed && parsed.timestamp && Date.now() - parsed.timestamp < 8000) {
          setLatestPolicyIssue(parsed);
        } else {
          localStorage.removeItem("rl_latest_policy_issue");
        }
      }
    } catch {}

    const handlePolicyIssued = (e: Event) => {
      const customEvent = e as CustomEvent;
      if (customEvent.detail) {
        setLatestPolicyIssue(customEvent.detail);
      }
    };

    window.addEventListener("rl_policy_issued", handlePolicyIssued);
    return () => {
      window.removeEventListener("rl_policy_issued", handlePolicyIssued);
    };
  }, []);

  // Auto-dismiss notification after 7 seconds
  useEffect(() => {
    if (!latestPolicyIssue) return;
    const timer = setTimeout(() => {
      setLatestPolicyIssue(null);
      try {
        localStorage.removeItem("rl_latest_policy_issue");
      } catch {}
    }, 7000);
    return () => clearTimeout(timer);
  }, [latestPolicyIssue]);

  useEffect(() => {
    try {
      const stored = localStorage.getItem("rl_sidebar_collapsed");
      if (stored !== null) {
        setIsCollapsed(stored === "true");
      }
    } catch {
      // Best effort
    }
  }, []);

  const toggleCollapse = () => {
    setIsCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("rl_sidebar_collapsed", String(next));
      } catch {
        // Best effort
      }
      return next;
    });
  };

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login");
    }
  }, [authLoading, user, router]);

  const stageLabel = user?.stage_label || "";

  const isNonMotorRoute = Boolean(pathname?.startsWith("/non-motor"));
  const isSettingsRoute = Boolean(pathname?.startsWith("/settings"));
  const isSharedSystemRoute = isSettingsRoute || pathname === "/inbox";
  const canMotor = hasPortalAccess(user, "motor");
  const canNonMotor = hasPortalAccess(user, "non_motor");
  const isPlatformAdmin = user?.role === "dev" || user?.role === "admin";
  const isStaff = user?.role === "staff";

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      if (isNonMotorRoute) {
        window.sessionStorage.setItem("rl_active_portal", "non_motor");
        setActivePortal("non_motor");
      } else if (!isSharedSystemRoute && !pathname?.startsWith("/hub")) {
        window.sessionStorage.setItem("rl_active_portal", "motor");
        setActivePortal("motor");
      } else if (isSharedSystemRoute) {
        const stored = window.sessionStorage.getItem("rl_active_portal");
        if (stored === "non_motor" || stored === "motor") {
          setActivePortal(stored);
        }
      }
    } catch {
      // Best effort
    } finally {
      setPortalSynced(true);
    }
  }, [pathname, isNonMotorRoute, isSharedSystemRoute]);

  // Client-side route guard:
  // 1) Staff users cannot view platform admin/builder/settings/extraction/system pages
  // 2) Portal-specific users cannot open a hidden portal (Motor vs Non-Motor)
  const isRestrictedPlatformRoute =
    Boolean(isStaff) &&
    (pathname.startsWith("/builder") ||
      pathname.startsWith("/extraction") ||
      pathname.startsWith("/settings") ||
      pathname.startsWith("/admin") ||
      pathname.startsWith("/ai-context") ||
      pathname === "/inbox" ||
      pathname === "/trash");

  const isMotorRoute = !isNonMotorRoute && !isSharedSystemRoute && !pathname?.startsWith("/hub");
  const isPortalDenied =
    Boolean(user) &&
    ((isNonMotorRoute && !canNonMotor) || (isMotorRoute && !canMotor));

  const useNonMotorSidebar =
    isNonMotorRoute ||
    (isSharedSystemRoute && canNonMotor && (!canMotor || activePortal === "non_motor"));

  const isRestrictedForStaff = isRestrictedPlatformRoute || isPortalDenied;

  useEffect(() => {
    if (!authLoading && user && isRestrictedForStaff) {
      if (isPortalDenied) {
        router.replace("/hub" as Route);
      } else if (useNonMotorSidebar) {
        router.replace("/non-motor" as Route);
      } else {
        router.replace("/upload/marketing-comparison" as Route);
      }
    }
  }, [authLoading, user, isRestrictedForStaff, isPortalDenied, useNonMotorSidebar, router]);

  // Close mobile drawer on route navigation
  useEffect(() => {
    setMobileNavOpen(false);
  }, [pathname]);

  const loadUnread = useCallback(async () => {
    try {
      const portalParam = useNonMotorSidebar ? "non_motor" : "motor";
      const result = await api<{ unread_count: number }>(
        `/notifications/unread-count?portal=${portalParam}`,
      );
      setUnreadCount(result.unread_count);
    } catch {
      setUnreadCount(0);
    }
  }, [useNonMotorSidebar]);

  useEffect(() => {
    if (!authLoading && user && portalSynced) {
      loadUnread();
    }
  }, [loadUnread, pathname, authLoading, user, portalSynced]);

  async function signOut() {
    setSigningOut(true);
    try {
      await api<void>("/auth/logout", { method: "POST" });
    } catch {
      // Session already invalid – still redirect.
    } finally {
      setSigningOut(false);
      clearAuthCache();
      router.replace("/login");
    }
  }

  if (authLoading || !user) {
    return (
      <div className="grid min-h-screen place-items-center bg-[var(--rl-bg)]">
        <p className="text-sm text-[var(--rl-text-muted)]">Checking session…</p>
      </div>
    );
  }

  if (isRestrictedForStaff) {
    return (
      <div className="grid min-h-screen place-items-center bg-[var(--rl-bg)]">
        <div className="text-center p-6 bg-white border border-[var(--rl-border)] rounded-lg shadow-sm max-w-sm">
          <Lock size={28} className="mx-auto text-[var(--rl-text-muted)] mb-2" />
          <h2 className="text-sm font-semibold text-[var(--rl-text-strong)]">Access Restricted</h2>
          <p className="text-xs text-[var(--rl-text-muted)] mt-1">This workspace is restricted to administrators and engineering staff.</p>
        </div>
      </div>
    );
  }

  const filteredSections =
    isSettingsRoute && !canMotor && !canNonMotor
      ? platformOnlySections
      : useNonMotorSidebar
        ? nonMotorNavSections
        : navSections;
  const isSessionWorkspace = /^\/sessions\/[^/]+/.test(pathname || "");
  const isComparisonWorkspace = Boolean(
    pathname?.startsWith("/comparison") ||
      pathname?.startsWith("/non-motor/compare") ||
      pathname?.startsWith("/non-motor/sessions/")
  );
  const showPortalSwitcher = Boolean((canMotor && canNonMotor) || isPlatformAdmin);
  const logoHref = (
    showPortalSwitcher
      ? "/hub?choose=1"
      : isNonMotorRoute || (!canMotor && canNonMotor)
        ? "/non-motor"
        : "/upload/marketing-comparison"
  ) as Route;
  const showMotorCopilot = !useNonMotorSidebar && !isNonMotorRoute && !isSettingsRoute && canMotor;
  const showNonMotorCopilot = useNonMotorSidebar && canNonMotor;

  return (
    <CopilotProvider>
    <NonMotorCopilotProvider>
    <AdminFollowProvider>
    <div className="min-h-screen bg-[var(--rl-bg)]">
      {stageLabel ? (
        <div className="w-full bg-[var(--rl-red)] text-white px-4 py-1.5 text-center text-[11px] font-bold uppercase tracking-wider">
          {stageLabel} ENVIRONMENT — ISOLATED TEST DATABASE (PRODUCTION UNTOUCHED)
        </div>
      ) : null}
      {/* Header */}
      <header className="relative z-40 w-full border-b border-[var(--rl-border)] bg-[var(--rl-surface)]">
        <div className={`mx-auto flex w-full items-center justify-between ${isSessionWorkspace ? "h-[44px] px-3" : "h-[56px] px-4 sm:px-5"}`}>
          <div className="flex items-center gap-2.5 sm:gap-3">
            {/* Mobile menu hamburger button */}
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open mobile navigation"
              className="grid size-9 place-items-center rounded-[var(--rl-radius-sm)] text-[var(--rl-text-muted)] hover:bg-black/5 hover:text-[var(--rl-text-strong)] transition-colors md:hidden cursor-pointer"
            >
              <List size={20} weight="bold" />
            </button>

            <Link href={logoHref} className="flex items-center gap-2.5">
              <img
                src="/assets/brand/logo-black.png"
                alt="Risklocker"
                className={`${isSessionWorkspace ? "h-5" : "h-6"} w-auto`}
              />
            </Link>

            {showPortalSwitcher && (
              <div
                className="hidden sm:inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5 ml-1"
                role="navigation"
                aria-label="Portal switcher"
              >
                <Link
                  href={"/hub?choose=1" as Route}
                  title="Portal Hub"
                  className="grid size-7 place-items-center rounded-[4px] text-[var(--rl-text-muted)] hover:bg-white hover:text-[var(--rl-text-strong)] transition-colors"
                >
                  <SquaresFour size={14} weight="bold" />
                </Link>
                {canMotor && (
                  <Link
                    href={"/upload/marketing-comparison" as Route}
                    className={`inline-flex items-center gap-1.5 rounded-[4px] px-2.5 py-1 text-[11.5px] font-bold transition-colors ${
                      !useNonMotorSidebar && !isSettingsRoute
                        ? "bg-[var(--rl-black)] text-white"
                        : "text-[var(--rl-text-muted)] hover:bg-white hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    <Car size={13} weight="bold" />
                    <span>Motor</span>
                  </Link>
                )}
                {canNonMotor && (
                  <Link
                    href={"/non-motor" as Route}
                    className={`inline-flex items-center gap-1.5 rounded-[4px] px-2.5 py-1 text-[11.5px] font-bold transition-colors ${
                      useNonMotorSidebar
                        ? "bg-[var(--rl-red)] text-white"
                        : "text-[var(--rl-text-muted)] hover:bg-white hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    <Stack size={13} weight="bold" />
                    <span>Non-Motor</span>
                  </Link>
                )}
              </div>
            )}

            {/* Sidebar toggle button (desktop) */}
            <button
              type="button"
              onClick={toggleCollapse}
              aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="hidden md:grid size-8 place-items-center rounded-[var(--rl-radius-sm)] text-[var(--rl-text-muted)] hover:bg-black/5 hover:text-[var(--rl-text-strong)] transition-colors ml-0.5 cursor-pointer"
            >
              <SidebarSimple size={18} weight={isCollapsed ? "fill" : "bold"} />
            </button>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            {showMotorCopilot ? (
              isStaff ? (
                <span
                  className="hidden sm:inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-black/[0.03] px-2.5 py-1 text-[11px] font-medium text-[var(--rl-text-muted)] opacity-60 select-none"
                  title="AI Fleet metrics are restricted to administrators"
                >
                  AI Engine: Managed
                </span>
              ) : (
                <GeminiHeaderMeter />
              )
            ) : null}
            <AdminLiveStaffMenu />
            <span className="text-[13px] font-medium text-[var(--rl-text-strong)] hidden sm:inline">
              {user?.name || user?.email}
            </span>
            <Button
              variant="ghost"
              size="sm"
              loading={signingOut}
              icon={<SignOut weight="bold" size={16} />}
              onClick={signOut}
            >
              <span className="hidden sm:inline">Sign out</span>
            </Button>
          </div>
        </div>
      </header>

      {/* Top Banner: Real-time Policy Issued Notification (Motor portal only, suppressed in workspace and builder) */}
      {showMotorCopilot && latestPolicyIssue && !(pathname?.startsWith("/workspace") || pathname?.startsWith("/builder") || pathname?.includes("/review")) && (
        <aside
          aria-label="Policy Issued Notification"
          className="sticky top-0 z-30 w-full bg-emerald-900 border-b border-emerald-700 text-white px-4 py-2 shadow-md flex items-center justify-between gap-3 text-xs transition-all animate-fade-in"
        >
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-base select-none">🎉</span>
            <span className="font-semibold truncate">
              {latestPolicyIssue.count && latestPolicyIssue.count > 1 ? (
                <>
                  <strong className="font-mono text-emerald-200 bg-emerald-950/60 px-1.5 py-0.5 rounded border border-emerald-700/50">
                    {latestPolicyIssue.count} Policies Issued
                  </strong>
                  <span className="ml-1.5 text-emerald-100">
                    ({latestPolicyIssue.vehicles?.slice(0, 3).join(", ") || latestPolicyIssue.vehicle_no}
                    {latestPolicyIssue.vehicles && latestPolicyIssue.vehicles.length > 3 ? "…" : ""})
                  </span>
                </>
              ) : (
                <>
                  Policy Issued for{" "}
                  <strong className="font-mono text-emerald-200 bg-emerald-950/60 px-1.5 py-0.5 rounded border border-emerald-700/50">
                    {latestPolicyIssue.vehicle_no || "Vehicle"}
                  </strong>
                  {latestPolicyIssue.company ? ` (${latestPolicyIssue.company})` : ""}
                </>
              )}
            </span>
            <span className="text-emerald-300 text-[11px] font-medium hidden sm:inline">· Just now</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => {
                const target = latestPolicyIssue.tenure_id;
                setLatestPolicyIssue(null);
                try {
                  localStorage.removeItem("rl_latest_policy_issue");
                } catch {}
                router.push(`/ledger?highlight_tenure=${target || ""}&t=${Date.now()}` as Route);
              }}
              className="inline-flex items-center gap-1.5 bg-emerald-100 hover:bg-white text-emerald-950 font-bold px-3 py-1 rounded text-xs transition-colors cursor-pointer shadow-2xs"
            >
              <span>Open Motor Renewal Ledger</span>
              <span className="text-xs">↗</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setLatestPolicyIssue(null);
                try {
                  localStorage.removeItem("rl_latest_policy_issue");
                } catch {}
              }}
              className="p-1 rounded text-emerald-300 hover:text-white hover:bg-emerald-800/60 transition-colors cursor-pointer"
              title="Dismiss notification"
              aria-label="Dismiss notification"
            >
              <X size={14} weight="bold" />
            </button>
          </div>
        </aside>
      )}

      {/* Mobile slide-over drawer overlay & sheet */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 md:hidden animate-fade-in">
          {/* Backdrop */}
          <div
            className="fixed inset-0 bg-black/40 backdrop-blur-xs"
            onClick={() => setMobileNavOpen(false)}
            aria-hidden="true"
          />

          {/* Drawer panel */}
          <div className="fixed inset-y-0 left-0 w-[270px] max-w-[85vw] bg-white border-r border-[var(--rl-border)] p-4 flex flex-col justify-between shadow-lift z-50 overflow-y-auto">
            <div>
              <div className="flex items-center justify-between pb-4 border-b border-[var(--rl-border)] mb-4">
                <img
                  src="/assets/brand/logo-black.png"
                  alt="Risklocker"
                  className="h-7 w-auto"
                />
                <button
                  type="button"
                  onClick={() => setMobileNavOpen(false)}
                  aria-label="Close navigation"
                  className="grid size-8 place-items-center rounded-[var(--rl-radius-sm)] text-[var(--rl-text-muted)] hover:bg-black/5"
                >
                  <X size={18} weight="bold" />
                </button>
              </div>

              <nav className="flex flex-col gap-4">
                {filteredSections.map((section, sIdx) => {
                  const isSectionLocked =
                    Boolean(section.staffRestricted) &&
                    (useNonMotorSidebar
                      ? section.title === "CONFIGURATION"
                        ? !hasPortalAdmin(user, "non_motor")
                        : isStaff
                      : isStaff);
                  return (
                    <div
                      key={sIdx}
                      className={`space-y-1 ${
                        isSectionLocked ? "opacity-25 pointer-events-none select-none grayscale cursor-not-allowed" : ""
                      }`}
                    >
                      {section.title && (
                        <div className="flex items-center justify-between px-3">
                          <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] block select-none">
                            {section.title}
                          </span>
                          {isSectionLocked && (
                            <span className="inline-flex items-center gap-1 text-[9px] font-semibold text-[var(--rl-text-muted)]">
                              <Lock size={10} weight="bold" /> Admin
                            </span>
                          )}
                        </div>
                      )}
                      {section.items.map((item) => {
                        const Icon = item.icon;
                        const isBuilder = item.href.startsWith("/builder");
                        const isUpload = item.href.startsWith("/upload");
                        const isAccountsHub = item.href === "/clients";
                        const isNonMotorSessionsRoot = item.href === "/non-motor";
                        const isNonMotorCompare = item.href === "/non-motor/compare";
                        const active = !isSectionLocked && (
                          isBuilder
                            ? pathname.startsWith("/builder")
                            : isUpload
                            ? pathname.startsWith("/upload")
                            : isAccountsHub
                            ? pathname.startsWith("/clients") ||
                              pathname.startsWith("/client-records") ||
                              pathname.startsWith("/companies") ||
                              pathname.startsWith("/subagents")
                            : isNonMotorSessionsRoot
                            ? pathname === "/non-motor"
                            : isNonMotorCompare
                            ? pathname === "/non-motor/compare" ||
                              pathname.startsWith("/non-motor/compare/") ||
                              pathname.startsWith("/non-motor/sessions/")
                            : pathname === item.href || pathname.startsWith(`${item.href}/`)
                        );
                        return (
                          <Link
                            key={item.href}
                            href={isSectionLocked ? "#" : item.href}
                            tabIndex={isSectionLocked ? -1 : undefined}
                            onClick={() => !isSectionLocked && setMobileNavOpen(false)}
                            className={`relative flex items-center gap-3 rounded-[var(--rl-radius-sm)] px-3 py-2 text-[13px] font-medium transition-colors ${
                              active
                                ? useNonMotorSidebar
                                  ? "bg-[var(--rl-red)] text-white shadow-card"
                                  : "bg-[var(--rl-black)] text-white shadow-card"
                                : "text-[var(--rl-text)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)]"
                            }`}
                          >
                            <Icon aria-hidden="true" size={17} weight={active ? "fill" : "regular"} />
                            <span>{item.label}</span>
                            {isSectionLocked && (
                              <Lock size={12} weight="bold" className="ml-auto text-[var(--rl-text-muted)]" />
                            )}
                            {!isSectionLocked && item.href === "/inbox" && unreadCount > 0 ? (
                              <span className="ml-auto flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[var(--rl-red)] px-1.5 text-[11px] font-bold text-white">
                                {unreadCount}
                              </span>
                            ) : null}
                          </Link>
                        );
                      })}
                    </div>
                  );
                })}
              </nav>
            </div>

            <div className="pt-4 border-t border-[var(--rl-border)] flex items-center justify-between text-xs text-[var(--rl-text-muted)]">
              <span className="truncate max-w-[150px]">{user?.email}</span>
              <Button
                variant="ghost"
                size="sm"
                icon={<SignOut weight="bold" size={14} />}
                onClick={signOut}
              >
                Sign out
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Main Grid Container */}
      <div
        className={`mx-auto grid w-full transition-[grid-template-columns] duration-200 ${
          isSessionWorkspace
            ? "gap-0 px-0 py-0"
            : isComparisonWorkspace
              ? "gap-2 sm:gap-3 px-2 sm:px-3 py-3 sm:py-4"
              : "gap-4 sm:gap-6 px-3 sm:px-5 py-4 sm:py-6"
        } ${
          isCollapsed
            ? "grid-cols-1 md:grid-cols-[64px_minmax(0,1fr)]"
            : "grid-cols-1 md:grid-cols-[220px_minmax(0,1fr)]"
        }`}
      >
        {/* Desktop Sidebar */}
        <aside className={`hidden md:block ${isSessionWorkspace ? "py-2 pl-1.5 pr-1 border-r border-[var(--rl-border)] bg-[var(--rl-surface)]/50" : ""}`}>
          <nav className={`flex flex-col gap-3 sticky ${isSessionWorkspace ? "top-2" : "top-4"}`}>
            {filteredSections.map((section, sIdx) => {
              const isSectionLocked =
                Boolean(section.staffRestricted) &&
                (useNonMotorSidebar
                  ? section.title === "CONFIGURATION"
                    ? !hasPortalAdmin(user, "non_motor")
                    : isStaff
                  : isStaff);
              return (
                <div
                  key={sIdx}
                  className={`space-y-1 ${
                    isSectionLocked ? "opacity-25 pointer-events-none select-none grayscale cursor-not-allowed" : ""
                  }`}
                >
                  {!isCollapsed && section.title && (
                    <div className="flex items-center justify-between px-3 pt-1 pb-0.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] block select-none">
                        {section.title}
                      </span>
                      {isSectionLocked && (
                        <span className="inline-flex items-center gap-1 text-[9px] font-semibold text-[var(--rl-text-muted)]">
                          <Lock size={10} weight="bold" /> Admin
                        </span>
                      )}
                    </div>
                  )}
                  {isCollapsed && sIdx > 0 && (
                    <div className="my-1.5 mx-2 border-t border-[var(--rl-border)]" />
                  )}
                  {section.items.map((item) => {
                    const Icon = item.icon;
                    const isBuilder = item.href.startsWith("/builder");
                    const isUpload = item.href.startsWith("/upload");
                    const isAccountsHub = item.href === "/clients" || item.href === "/client-records";
                    const isNonMotorSessionsRoot = item.href === "/non-motor";
                    const isNonMotorCompare = item.href === "/non-motor/compare";
                    const active = !isSectionLocked && (
                      isBuilder
                        ? pathname.startsWith("/builder")
                        : isUpload
                        ? pathname.startsWith("/upload")
                        : isAccountsHub
                        ? pathname.startsWith("/clients") ||
                          pathname.startsWith("/client-records") ||
                          pathname.startsWith("/companies") ||
                          pathname.startsWith("/subagents")
                        : isNonMotorSessionsRoot
                        ? pathname === "/non-motor"
                        : isNonMotorCompare
                        ? pathname === "/non-motor/compare" ||
                          pathname.startsWith("/non-motor/compare/") ||
                          pathname.startsWith("/non-motor/sessions/")
                        : pathname === item.href || pathname.startsWith(`${item.href}/`)
                    );

                    const navLink = (
                      <Link
                        key={item.href}
                        href={isSectionLocked ? "#" : item.href}
                        tabIndex={isSectionLocked ? -1 : undefined}
                        className={`relative flex items-center rounded-[var(--rl-radius-sm)] transition-all ${
                          isCollapsed
                            ? "justify-center px-2 py-2"
                            : "gap-3 px-3 py-2 text-[13px] font-medium"
                        } ${
                          active
                            ? useNonMotorSidebar
                              ? "bg-[var(--rl-red)] text-white shadow-card"
                              : "bg-[var(--rl-black)] text-white shadow-card"
                            : "text-[var(--rl-text)] hover:bg-[var(--rl-surface)] hover:text-[var(--rl-text-strong)]"
                        }`}
                      >
                        <Icon aria-hidden="true" size={18} weight={active ? "fill" : "regular"} className="shrink-0" />
                        {!isCollapsed ? (
                          <>
                            <span className="truncate">{item.label}</span>
                            {isSectionLocked ? (
                              <Lock size={12} weight="bold" className="ml-auto text-[var(--rl-text-muted)]" />
                            ) : item.href === "/inbox" && unreadCount > 0 ? (
                              <span className="ml-auto flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[var(--rl-red)] px-1.5 text-[11px] font-bold text-white">
                                {unreadCount}
                              </span>
                            ) : null}
                          </>
                        ) : isSectionLocked ? (
                          <span className="absolute top-1.5 right-1.5">
                            <Lock size={10} weight="bold" className="text-[var(--rl-text-muted)]" />
                          </span>
                        ) : item.href === "/inbox" && unreadCount > 0 ? (
                          <span className="absolute top-1.5 right-1.5 size-2 rounded-full bg-[var(--rl-red)]" />
                        ) : null}
                      </Link>
                    );

                    if (isCollapsed) {
                      return (
                        <Tooltip key={item.href} content={isSectionLocked ? `${item.label} (Admin only)` : item.label}>
                          {navLink}
                        </Tooltip>
                      );
                    }

                    return navLink;
                  })}
                </div>
              );
            })}
          </nav>
        </aside>
        {/* Main Content Area */}
        <main className="min-w-0 w-full animate-fade-in">{children}</main>
      </div>
      {/* Global AI Copilot & Admin Live Follow Overlay */}
      {showMotorCopilot ? <GlobalAiCopilot /> : null}
      {showNonMotorCopilot ? <GlobalNonMotorCopilot /> : null}
      <AdminFollowHud />
    </div>
    </AdminFollowProvider>
    </NonMotorCopilotProvider>
    </CopilotProvider>
  );
}
