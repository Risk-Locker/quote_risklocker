"use client";

import React, { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import type { Route } from "next";
import { ArrowSquareOut, Clock, Eye, X } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAdminFollow } from "./AdminFollowProvider";

function formatElapsed(iso?: string | null, nowMs?: number): string | null {
  if (!iso || !nowMs) return null;
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return null;
  const sec = Math.max(0, Math.floor((nowMs - ts) / 1000));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s.toString().padStart(2, "0")}s`;
  return `${s}s`;
}

export function AdminFollowHud() {
  const { isFollowing, isObserverRole, followedActivity, stopFollowing } = useAdminFollow();
  const pathname = usePathname() || "/";
  const router = useRouter();
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    if (!isFollowing) return;
    setNowMs(Date.now());
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isFollowing]);

  if (!isObserverRole || !isFollowing) return null;

  const currentFull =
    typeof window !== "undefined" ? `${pathname}${window.location.search || ""}` : pathname;
  const targetRoute = followedActivity?.route || null;
  const isOffTarget = Boolean(targetRoute && targetRoute !== currentFull && targetRoute.startsWith("/"));
  const stepElapsed = formatElapsed(followedActivity?.step_started_at, nowMs);
  const flowElapsed = formatElapsed(followedActivity?.flow_started_at, nowMs);

  return (
    <aside
      aria-label="Admin Live Follow Overlay"
      className="fixed bottom-4 right-4 z-50 w-[340px] max-w-[calc(100vw-2rem)] rounded-[var(--rl-radius-md)] border border-[var(--rl-border-strong)] bg-[var(--rl-surface)] shadow-xl p-3 space-y-2 no-print print:hidden"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="size-2.5 rounded-full bg-emerald-500 animate-pulse shrink-0" />
          <Eye size={14} weight="bold" className="text-[var(--rl-text-strong)] shrink-0" />
          <span className="text-xs font-bold text-[var(--rl-text-strong)] truncate">
            {followedActivity ? `Following ${followedActivity.user_name}` : "Following Staff"}
          </span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <Badge variant="default" className="text-[10px] py-0 px-1.5">
            View Only
          </Badge>
          <button
            type="button"
            onClick={stopFollowing}
            className="p-1 rounded-[var(--rl-radius-sm)] text-[var(--rl-text-muted)] hover:bg-black/5 hover:text-[var(--rl-text-strong)] cursor-pointer"
            title="Stop following"
            aria-label="Stop following"
          >
            <X size={13} weight="bold" />
          </button>
        </div>
      </div>

      {followedActivity ? (
        <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-surface-muted)] px-2.5 py-2 space-y-1.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 min-w-0">
              <span
                className={`rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide shrink-0 ${
                  followedActivity.portal === "non_motor"
                    ? "bg-[var(--rl-red)] text-white"
                    : followedActivity.portal === "platform"
                      ? "bg-black/10 text-[var(--rl-text-strong)]"
                      : "bg-[var(--rl-black)] text-white"
                }`}
              >
                {followedActivity.portal === "non_motor"
                  ? "Non-Motor"
                  : followedActivity.portal === "platform"
                    ? "Platform"
                    : "Motor"}
              </span>
              <span className="font-semibold text-[var(--rl-text-strong)] truncate">
                {followedActivity.page_label}
              </span>
            </div>
            {followedActivity.vehicle_no && (
              <span className="rounded bg-white border border-[var(--rl-border)] px-1.5 py-0.5 font-mono text-[10px] font-bold text-[var(--rl-text-strong)] shrink-0">
                {followedActivity.vehicle_no}
              </span>
            )}
          </div>
          {(followedActivity.customer_name || followedActivity.action_label) && (
            <p className="text-[11px] text-[var(--rl-text-muted)] truncate">
              {[followedActivity.customer_name, followedActivity.action_label].filter(Boolean).join(" · ")}
            </p>
          )}
          {(stepElapsed || flowElapsed) && (
            <div className="flex flex-wrap items-center gap-3 pt-0.5 text-[11px] text-[var(--rl-text-muted)] font-mono">
              {stepElapsed && (
                <span className="inline-flex items-center gap-1" title="Time on current page">
                  <Clock size={12} weight="bold" /> Page: {stepElapsed}
                </span>
              )}
              {flowElapsed && (
                <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold" title="Total workflow elapsed time since upload/workspace start">
                  Flow: {flowElapsed}
                </span>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-surface-muted)] px-2.5 py-2 text-[11px] text-[var(--rl-text-muted)]">
          User closed tab or returned offline.
        </div>
      )}

      <div className="flex items-center justify-end gap-2">
        {isOffTarget && targetRoute && (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            className="h-7 px-2.5 text-[11px]"
            icon={<ArrowSquareOut size={12} weight="bold" />}
            onClick={() => router.push(targetRoute as Route)}
          >
            Jump to screen
          </Button>
        )}
        <Button
          type="button"
          size="sm"
          variant="primary"
          className="h-7 px-2.5 text-[11px]"
          onClick={stopFollowing}
        >
          Stop Following
        </Button>
      </div>
    </aside>
  );
}
