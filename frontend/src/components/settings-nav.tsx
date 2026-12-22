"use client";

import { Suspense } from "react";
import Link from "next/link";
import type { Route } from "next";
import { usePathname, useSearchParams } from "next/navigation";
import { useActivePortal } from "@/hooks/useActivePortal";
import { hasPortalAdmin, useAuth } from "@/lib/auth";
import { isAdminOrDev } from "@/lib/roles";

type SettingsNavItem = {
  href: Route;
  label: string;
  adminOnly?: boolean;
  matchTab?: string;
};

const motorItems: SettingsNavItem[] = [
  { href: "/settings/security" as Route, label: "Security & Access", adminOnly: true },
  { href: "/settings/users" as Route, label: "Users" },
  { href: "/settings/ai-engine" as Route, label: "Gemini AI Fleet" },
  { href: "/settings/backups" as Route, label: "Backups & Staging", adminOnly: true },
  { href: "/settings/system-checks" as Route, label: "System Checks" },
  { href: "/settings/storage" as Route, label: "Storage" },
  { href: "/settings/workflow" as Route, label: "Workflow" },
  { href: "/settings/quote-assignments" as Route, label: "Quote Assignments" },
];

const nonMotorOnlySettingsItems: SettingsNavItem[] = [
  { href: "/non-motor/settings?tab=windows" as Route, label: "Renewal Windows", matchTab: "windows" },
  { href: "/non-motor/settings?tab=brain" as Route, label: "AI & Brain", matchTab: "brain" },
];

const nonMotorPlatformSettingsItems: SettingsNavItem[] = [
  { href: "/settings/users" as Route, label: "Users" },
  { href: "/settings/backups" as Route, label: "Backups & Staging", adminOnly: true },
  { href: "/settings/system-checks" as Route, label: "System Checks" },
  { href: "/settings/storage" as Route, label: "Storage" },
];

function SettingsNavInner() {
  const pathname = usePathname() || "";
  const searchParams = useSearchParams();
  const { user } = useAuth();
  const { isNonMotorPortal } = useActivePortal();
  const isPlatformAdmin = isAdminOrDev(user?.role);
  const canAdminPortal = isNonMotorPortal ? (isPlatformAdmin || hasPortalAdmin(user, "non_motor")) : isPlatformAdmin;
  const activeNmTab = searchParams.get("tab") || "windows";

  // Dedicated sidebar entries (/settings/security and /settings/ai-engine) own their own sub-tabs;
  // avoid stacking a duplicate top-level SettingsNav above them inside the Non-Motor portal.
  if (isNonMotorPortal && (pathname.startsWith("/settings/security") || pathname.startsWith("/settings/ai-engine"))) {
    return null;
  }

  const items = isNonMotorPortal
    ? pathname.startsWith("/non-motor/settings")
      ? nonMotorOnlySettingsItems
      : nonMotorPlatformSettingsItems
    : motorItems;
  const visibleItems = items.filter((item) => {
    if (!item.adminOnly) return true;
    if (isNonMotorPortal && !isPlatformAdmin && (item.href === "/settings/security" || item.href === "/settings/backups")) {
      return false;
    }
    return canAdminPortal;
  });

  return (
    <nav className="flex max-w-full gap-6 overflow-x-auto border-b border-[var(--rl-border)]" aria-label="Settings sections">
      {visibleItems.map((item) => {
        const basePath = String(item.href).split("?")[0];
        const active = item.matchTab
          ? pathname === "/non-motor/settings" && activeNmTab === item.matchTab
          : pathname === basePath || pathname.startsWith(`${basePath}/`);
        return (
          <Link
            key={String(item.href)}
            href={item.href}
            className={`border-b-2 px-0 py-3 text-[13px] font-semibold whitespace-nowrap transition-colors
            ${active
                ? "border-[var(--rl-red)] text-[var(--rl-text-strong)]"
                : "border-transparent text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function SettingsNav() {
  return (
    <Suspense fallback={<div className="h-[45px] border-b border-[var(--rl-border)]" />}>
      <SettingsNavInner />
    </Suspense>
  );
}
