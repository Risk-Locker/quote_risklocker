"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { CaretDown, CaretUp, CheckCircle, SpinnerGap, Stop, WarningCircle, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { hasPortalAccess, useAuth } from "@/lib/auth";
import { useToast } from "@/components/ui/toast";

export interface NonMotorActivityItem {
  id: string;
  kind: "extraction" | "comparison";
  session_id: string;
  session_title: string;
  slot: string | null;
  slot_label: string;
  filename: string;
  page_count: number;
  status: string;
  queue_state?: "running" | "queued" | "stale" | null;
  progress_pct: number;
  stage_label: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string | null;
  duration_seconds: number | null;
  error: string | null;
}

export interface NonMotorActivityResponse {
  running: NonMotorActivityItem[];
  recent: NonMotorActivityItem[];
  running_count: number;
  active_reading_count?: number;
  queued_count?: number;
  stale_count?: number;
}

const ACTIVITY_PING_EVENT = "rl-nm-activity-ping";

export function pingNonMotorActivity() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(ACTIVITY_PING_EVENT));
  }
}

export function NonMotorActivityTray() {
  const pathname = usePathname() || "/";
  const { user } = useAuth();
  const { toast } = useToast();
  const [data, setData] = useState<NonMotorActivityResponse>({ running: [], recent: [], running_count: 0 });
  const [expanded, setExpanded] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const [cancellingAll, setCancellingAll] = useState(false);
  const hadRunningRef = useRef(false);
  const [showJustDone, setShowJustDone] = useState(false);

  const enabled = Boolean(user && hasPortalAccess(user, "non_motor") && pathname !== "/non-motor/activity");

  const fetchActivity = useCallback(async () => {
    if (!enabled) return 0;
    try {
      const res = await api<NonMotorActivityResponse>("/non-motor/activity?limit=12");
      const nextRunning = res.running_count || (res.running || []).length;
      if (nextRunning > 0) {
        hadRunningRef.current = true;
        setDismissed(false);
        setShowJustDone(false);
      } else if (hadRunningRef.current) {
        hadRunningRef.current = false;
        setShowJustDone(true);
        if (typeof window !== "undefined") {
          window.dispatchEvent(new Event("rl-nm-activity-updated"));
        }
        window.setTimeout(() => setShowJustDone(false), 60_000);
      }
      setData({
        running: res.running || [],
        recent: res.recent || [],
        running_count: nextRunning,
        active_reading_count: res.active_reading_count,
        queued_count: res.queued_count,
        stale_count: res.stale_count,
      });
      return nextRunning;
    } catch {
      return 0;
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const loop = async (delayMs: number) => {
      if (!alive) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!alive) return;
        if (typeof document !== "undefined" && document.hidden) {
          void loop(5000);
          return;
        }
        const activeCount = await fetchActivity();
        void loop(activeCount > 0 ? 3000 : 30000);
      }, delayMs);
    };

    const onPing = () => {
      setDismissed(false);
      void fetchActivity().then((cnt) => void loop(cnt > 0 ? 3000 : 4000));
    };

    const onVis = () => {
      if (typeof document !== "undefined" && !document.hidden && alive) {
        void fetchActivity().then((cnt) => void loop(cnt > 0 ? 3000 : 30000));
      }
    };

    void fetchActivity().then((cnt) => void loop(cnt > 0 ? 3000 : 30000));
    window.addEventListener(ACTIVITY_PING_EVENT, onPing);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      window.removeEventListener(ACTIVITY_PING_EVENT, onPing);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [enabled, fetchActivity]);

  async function handleCancelItem(item: NonMotorActivityItem) {
    setCancellingId(item.id);
    try {
      const path = item.slot
        ? `/non-motor/sessions/${encodeURIComponent(item.session_id)}/documents/${item.slot}/cancel`
        : `/non-motor/sessions/${encodeURIComponent(item.session_id)}/cancel-all`;
      await api(path, { method: "POST" });
      toast(`Cancelled ${item.filename}.`, "info");
      await fetchActivity();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not cancel task.", "error");
    } finally {
      setCancellingId(null);
    }
  }

  async function handleCancelAll() {
    setCancellingAll(true);
    try {
      const res = await api<{ cancelled_extractions: number; cancelled_comparisons: number; activity?: NonMotorActivityResponse }>(
        "/non-motor/activity/cancel-all",
        { method: "POST" },
      );
      toast(`Stopped ${res.cancelled_extractions + res.cancelled_comparisons} task(s).`, "info");
      if (res.activity) {
        setData({
          running: res.activity.running || [],
          recent: res.activity.recent || [],
          running_count: res.activity.running_count || 0,
          active_reading_count: res.activity.active_reading_count,
          queued_count: res.activity.queued_count,
          stale_count: res.activity.stale_count,
        });
      } else {
        await fetchActivity();
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not cancel running tasks.", "error");
    } finally {
      setCancellingAll(false);
    }
  }

  if (!enabled || dismissed || (data.running.length === 0 && !showJustDone)) return null;

  const isSessionRoute = pathname.startsWith("/non-motor/sessions/");
  const posClass = isSessionRoute ? "fixed bottom-5 right-5 z-40" : "fixed bottom-20 right-5 z-40";
  const avgPct = data.running.length > 0
    ? Math.round(data.running.reduce((sum, j) => sum + (j.progress_pct || 0), 0) / data.running.length)
    : 100;
  const activeRead = data.active_reading_count ?? 0;
  const queued = data.queued_count ?? 0;
  const stale = data.stale_count ?? 0;
  const headerLabel =
    data.running.length === 0
      ? "Finished reading PDFs"
      : stale > 0 && activeRead === 0 && queued === 0
        ? `${stale} stuck task${stale === 1 ? "" : "s"} — cancel to clear`
        : queued > 0
          ? `Reading ${Math.max(1, activeRead)} · ${queued} queued · ${avgPct}%`
          : `Reading ${data.running.length} ${data.running.length === 1 ? "item" : "items"} · ${avgPct}%`;
  const shownItems = data.running.length > 0 ? data.running.slice(0, 6) : data.recent.slice(0, 2);

  return (
    <div
      data-testid="nm-activity-tray"
      className={`${posClass} ${expanded ? "w-[330px]" : "w-auto"} max-w-[calc(100vw-2rem)] rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white shadow-[var(--rl-shadow-lift)] overflow-hidden transition-[width,opacity]`}
    >
      <div className="flex items-center justify-between gap-2 bg-[var(--rl-black)] px-3 py-2 text-white">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="flex items-center gap-2 min-w-0 text-left cursor-pointer flex-1"
        >
          {data.running.length > 0 ? (
            stale > 0 && activeRead === 0 ? (
              <WarningCircle size={14} weight="fill" className="text-amber-400 shrink-0" />
            ) : (
              <SpinnerGap size={14} weight="bold" className="animate-spin text-white shrink-0" />
            )
          ) : (
            <CheckCircle size={14} weight="fill" className="text-[#4ade80] shrink-0" />
          )}
          <span className="truncate text-[12px] font-semibold tabular-nums">{headerLabel}</span>
        </button>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            aria-label={expanded ? "Minimize progress tray" : "Expand progress tray"}
            className="rounded p-0.5 text-white/80 hover:text-white cursor-pointer"
          >
            {expanded ? <CaretDown size={13} weight="bold" /> : <CaretUp size={13} weight="bold" />}
          </button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            aria-label="Hide progress tray"
            className="rounded p-0.5 text-white/80 hover:text-white cursor-pointer"
          >
            <X size={13} weight="bold" />
          </button>
        </div>
      </div>

      {expanded && (
        <div className="max-h-[55dvh] overflow-y-auto overscroll-contain divide-y divide-[var(--rl-border)]/70">
          {shownItems.map((item) => (
            <div key={item.id} className="px-3 py-2.5 space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12px] font-semibold text-[var(--rl-text-strong)]">
                    {item.session_title}
                  </div>
                  <div className="truncate text-[11px] text-[var(--rl-text-muted)]">
                    {item.slot_label} · {item.stage_label}
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  {(item.status === "extracting" || item.status === "running") && (
                    <button
                      type="button"
                      disabled={cancellingId === item.id || cancellingAll}
                      onClick={() => void handleCancelItem(item)}
                      className="inline-flex items-center gap-0.5 rounded-[4px] border border-[var(--rl-red)]/50 bg-white px-1.5 py-0.5 text-[10.5px] font-semibold text-[var(--rl-red)] hover:bg-[var(--rl-red-light)] cursor-pointer disabled:opacity-50"
                    >
                      <Stop size={9} weight="fill" />
                      {cancellingId === item.id ? "…" : "Cancel"}
                    </button>
                  )}
                  <Link
                    href={`/non-motor/sessions/${item.session_id}` as Route}
                    className="rounded-[4px] border border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
                  >
                    Open
                  </Link>
                </div>
              </div>
              {item.status === "extracting" || item.status === "running" ? (
                <div className="h-1.5 w-full rounded-full bg-[var(--rl-bg)] overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-[width] duration-300 ${
                      item.queue_state === "stale" ? "bg-[#f59e0b]" : "bg-[var(--rl-red)]"
                    }`}
                    style={{ width: `${Math.max(8, item.progress_pct || 12)}%` }}
                  />
                </div>
              ) : item.status === "failed" ? (
                <div className="flex items-center gap-1 text-[10.5px] text-[var(--rl-red)]">
                  <WarningCircle size={11} weight="fill" />
                  <span className="truncate">{item.error || "Could not finish"}</span>
                </div>
              ) : null}
            </div>
          ))}
          <div className="flex items-center justify-between gap-2 bg-[#f8f9fa] px-3 py-1.5 text-[11px]">
            {data.running.length > 0 ? (
              <button
                type="button"
                disabled={cancellingAll}
                onClick={() => void handleCancelAll()}
                className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-red)]/50 bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-red)] hover:bg-[var(--rl-red-light)] cursor-pointer disabled:opacity-50"
              >
                <Stop size={10} weight="fill" />
                {cancellingAll ? "Stopping…" : "Cancel All"}
              </button>
            ) : (
              <span className="text-[var(--rl-text-muted)]">All caught up.</span>
            )}
            <Link href={"/non-motor/activity" as Route} className="font-semibold text-[var(--rl-text-strong)] hover:underline">
              View all activity
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
