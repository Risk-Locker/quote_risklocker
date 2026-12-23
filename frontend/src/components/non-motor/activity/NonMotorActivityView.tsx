"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowsClockwise, CheckCircle, MagnifyingGlass, SpinnerGap, Stop, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import {
  pingNonMotorActivity,
  type NonMotorActivityItem,
  type NonMotorActivityResponse,
} from "./NonMotorActivityTray";

function formatDuration(sec: number | null): string {
  if (sec === null || !Number.isFinite(sec) || sec <= 0) return "—";
  if (sec < 60) return `${Math.round(sec)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}m ${s}s`;
}

function formatWhen(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function NonMotorActivityView() {
  const { toast } = useToast();
  const [data, setData] = useState<NonMotorActivityResponse>({ running: [], recent: [], running_count: 0 });
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<"all" | "ready" | "failed">("all");
  const [search, setSearch] = useState("");
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const [cancellingAll, setCancellingAll] = useState(false);

  const loadActivity = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await api<NonMotorActivityResponse>("/non-motor/activity?limit=80");
      setData({
        running: res.running || [],
        recent: res.recent || [],
        running_count: res.running_count || (res.running || []).length,
        active_reading_count: res.active_reading_count,
        queued_count: res.queued_count,
        stale_count: res.stale_count,
      });
      return res.running_count || (res.running || []).length;
    } catch (err) {
      if (!silent) toast(err instanceof Error ? err.message : "Could not load Activity.", "error");
      return 0;
    } finally {
      if (!silent) setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const schedule = (ms: number) => {
      if (!alive) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!alive) return;
        const cnt = await loadActivity(true);
        schedule(cnt > 0 ? 3000 : 12000);
      }, ms);
    };
    void loadActivity(false).then((cnt) => schedule(cnt > 0 ? 3000 : 12000));
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [loadActivity]);

  async function handleRetry(item: NonMotorActivityItem) {
    if (!item.slot) return;
    setRetryingId(item.id);
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(item.session_id)}/documents/${item.slot}/extract`, {
        method: "POST",
      });
      toast(`Started reading ${item.filename} again.`, "info");
      pingNonMotorActivity();
      await loadActivity(true);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not retry extraction.", "error");
    } finally {
      setRetryingId(null);
    }
  }

  async function handleCancelItem(item: NonMotorActivityItem) {
    setCancellingId(item.id);
    try {
      const path = item.slot
        ? `/non-motor/sessions/${encodeURIComponent(item.session_id)}/documents/${item.slot}/cancel`
        : `/non-motor/sessions/${encodeURIComponent(item.session_id)}/cancel-all`;
      await api(path, { method: "POST" });
      toast(`Cancelled ${item.filename}.`, "info");
      pingNonMotorActivity();
      await loadActivity(true);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not cancel task.", "error");
    } finally {
      setCancellingId(null);
    }
  }

  async function handleCancelAll() {
    setCancellingAll(true);
    try {
      const res = await api<{
        cancelled_extractions: number;
        cancelled_comparisons: number;
        activity?: NonMotorActivityResponse;
      }>("/non-motor/activity/cancel-all", { method: "POST" });
      toast(`Stopped ${res.cancelled_extractions + res.cancelled_comparisons} background task(s).`, "info");
      pingNonMotorActivity();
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
        await loadActivity(true);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not stop running tasks.", "error");
    } finally {
      setCancellingAll(false);
    }
  }

  const filteredRecent = useMemo(() => {
    const q = search.trim().toLowerCase();
    return data.recent.filter((item) => {
      if (filter === "ready" && item.status !== "ready") return false;
      if (filter === "failed" && item.status !== "failed") return false;
      if (q) {
        const hay = `${item.session_title} ${item.filename} ${item.slot_label}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [data.recent, filter, search]);

  return (
    <section className="mx-auto max-w-6xl space-y-5 pb-24">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] tracking-[-0.02em] text-balance">
            Activity
          </h1>
          <p className="text-[13px] text-[var(--rl-text-muted)]">
            Track ongoing PDF readings in the background and review finished or failed tasks.
          </p>
        </div>
        <Button
          size="sm"
          variant="secondary"
          icon={<ArrowsClockwise size={13} weight="bold" />}
          loading={loading}
          onClick={() => void loadActivity(false)}
        >
          Refresh
        </Button>
      </div>

      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-[14px] font-bold text-[var(--rl-text-strong)]">Running Now</h2>
            <Badge variant={data.running.length > 0 ? "warning" : "default"}>
              {data.running.length > 0 ? `${data.running.length} active` : "Idle"}
            </Badge>
          </div>
          {data.running.length > 0 && (
            <Button
              size="sm"
              variant="danger"
              data-testid="nm-activity-cancel-all"
              icon={<Stop size={12} weight="fill" />}
              loading={cancellingAll}
              onClick={() => void handleCancelAll()}
            >
              Cancel All
            </Button>
          )}
        </div>

        {data.running.length === 0 ? (
          <p className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[#fafafa] px-4 py-5 text-center text-[12.5px] text-[var(--rl-text-muted)]">
            Nothing is running right now. When you click <strong>Extract with AI</strong> inside any policy, live progress will appear here and in the bottom-right corner.
          </p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {data.running.map((item) => (
              <div key={item.id} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#fafafa] p-3.5 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 text-[13px] font-bold text-[var(--rl-text-strong)] truncate">
                      {item.queue_state === "stale" ? (
                        <WarningCircle size={14} weight="fill" className="text-amber-600 shrink-0" />
                      ) : (
                        <SpinnerGap size={14} weight="bold" className="animate-spin text-[var(--rl-red)] shrink-0" />
                      )}
                      <span className="truncate">{item.session_title}</span>
                      <Badge variant={item.queue_state === "stale" ? "danger" : item.queue_state === "queued" ? "default" : "warning"}>
                        {item.queue_state === "stale" ? "Stuck" : item.queue_state === "queued" ? "Queued" : "Reading"}
                      </Badge>
                    </div>
                    <div className="text-[11.5px] text-[var(--rl-text-muted)] truncate">
                      {item.slot_label} · {item.filename}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button
                      size="sm"
                      variant="danger"
                      icon={<Stop size={11} weight="fill" />}
                      loading={cancellingId === item.id}
                      disabled={cancellingAll}
                      onClick={() => void handleCancelItem(item)}
                    >
                      Cancel
                    </Button>
                    <Link href={`/non-motor/sessions/${item.session_id}` as Route}>
                      <Button size="sm" variant="secondary">Open</Button>
                    </Link>
                  </div>
                </div>
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-[11px] text-[var(--rl-text-muted)]">
                    <span className="truncate">{item.stage_label}</span>
                    <span className="font-mono font-bold text-[var(--rl-text-strong)] tabular-nums shrink-0 ml-2">{item.progress_pct}%</span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-[var(--rl-border)]/70 overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${
                        item.queue_state === "stale" ? "bg-[#f59e0b]" : "bg-[var(--rl-red)]"
                      }`}
                      style={{ width: `${Math.max(8, item.progress_pct)}%` }}
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--rl-border)] px-4 py-3">
          <div className="flex items-center gap-2">
            <h2 className="text-[14px] font-bold text-[var(--rl-text-strong)]">Past Activity</h2>
            <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-0.5 text-[11px]">
              {(["all", "ready", "failed"] as const).map((key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilter(key)}
                  className={`rounded-[4px] px-2.5 py-0.5 font-semibold cursor-pointer ${
                    filter === key ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  {key === "all" ? "All" : key === "ready" ? "Finished" : "Failed"}
                </button>
              ))}
            </div>
          </div>
          <div className="relative w-full sm:w-64">
            <MagnifyingGlass size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search policy or PDF…"
              className="h-8 pl-8 text-[12px]"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-[12.5px]">
            <thead className="border-b border-[var(--rl-border)] bg-[#f8f9fa] text-[11px] font-bold uppercase tracking-[0.04em] text-[var(--rl-text-muted)]">
              <tr>
                <th className="px-4 py-2.5">Policy</th>
                <th className="px-4 py-2.5">Document</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Time Taken</th>
                <th className="px-4 py-2.5">Updated</th>
                <th className="px-4 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rl-border)]/70">
              {filteredRecent.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-[var(--rl-text-muted)]">
                    No past activity matches this filter yet.
                  </td>
                </tr>
              ) : (
                filteredRecent.map((item) => (
                  <tr key={item.id} className="hover:bg-[#fafafa]">
                    <td className="px-4 py-2.5 font-semibold text-[var(--rl-text-strong)] max-w-[240px] truncate" title={item.session_title}>
                      {item.session_title}
                    </td>
                    <td className="px-4 py-2.5 max-w-[260px]">
                      <div className="truncate font-medium text-[var(--rl-text)]" title={item.filename}>{item.filename}</div>
                      <div className="text-[11px] text-[var(--rl-text-muted)]">{item.slot_label}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      {item.status === "ready" ? (
                        <Badge variant="success">
                          <CheckCircle size={11} weight="fill" className="mr-1" />
                          Finished
                        </Badge>
                      ) : (
                        <Badge variant="danger">
                          <WarningCircle size={11} weight="fill" className="mr-1" />
                          Failed
                        </Badge>
                      )}
                      {item.error && (
                        <div className="mt-0.5 text-[10.5px] text-[var(--rl-red)] max-w-[240px] truncate" title={item.error}>
                          {item.error}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11.5px] text-[var(--rl-text-muted)] tabular-nums">
                      {formatDuration(item.duration_seconds)}
                    </td>
                    <td className="px-4 py-2.5 text-[11.5px] text-[var(--rl-text-muted)] whitespace-nowrap tabular-nums">
                      {formatWhen(item.completed_at || item.updated_at)}
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap space-x-1.5">
                      {item.status === "failed" && item.slot && (
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={retryingId === item.id}
                          onClick={() => void handleRetry(item)}
                        >
                          Retry
                        </Button>
                      )}
                      <Link href={`/non-motor/sessions/${item.session_id}` as Route}>
                        <Button size="sm" variant="ghost">Open</Button>
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
