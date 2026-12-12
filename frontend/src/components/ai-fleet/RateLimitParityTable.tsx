"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export type AnalyticsTimeRange = "today" | "last-7-days" | "last-28-days" | "last-90-days";

interface ParityRow {
  account_id: string;
  account_label?: string;
  masked_key?: string;
  model: string;
  category: string;
  call_count: number;
  success_calls?: number;
  error_calls?: number;
  error_rate_pct?: number;
  total_tokens: number;
  peak_rpm: number;
  rpm_limit: number;
  peak_tpm: number;
  tpm_limit: number;
  rpd_limit: number;
  period_days?: number;
  period_rpd_limit?: number;
  peak_daily_rpd?: number;
  daily_rpd_limit?: number;
  status: string;
}

interface AnalyticsResponse {
  time_range: AnalyticsTimeRange;
  period_days?: number;
  limits?: {
    rpm: number;
    tpm: number;
    rpd_daily: number;
    rpd_period: number;
  };
  summary: {
    total_calls: number;
    success_calls?: number;
    error_calls?: number;
    error_rate_pct?: number;
    total_tokens: number;
    models_active: number;
  };
  table: ParityRow[];
}

function formatCompact(num: number): string {
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(1)}M`;
  if (num >= 1_000) return `${(num / 1_000).toFixed(1)}k`;
  return String(num);
}

const RANGE_TABS: Array<{ value: AnalyticsTimeRange; label: string }> = [
  { value: "today", label: "Today (1d)" },
  { value: "last-7-days", label: "7 Days" },
  { value: "last-28-days", label: "28 Days" },
  { value: "last-90-days", label: "90 Days" },
];

export function RateLimitParityTable({ refreshNonce = 0 }: { refreshNonce?: number }) {
  const [timeRange, setTimeRange] = useState<AnalyticsTimeRange>("last-28-days");
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const res = await api<AnalyticsResponse>(`/settings/gemini/analytics?time_range=${timeRange}`);
        if (active && res) setData(res);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load rate-limit parity analytics.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [timeRange, refreshNonce]);

  const periodDays = data?.period_days ?? (timeRange === "today" ? 1 : timeRange === "last-7-days" ? 7 : timeRange === "last-28-days" ? 28 : 90);
  const limits = data?.limits ?? { rpm: 13, tpm: 220_000, rpd_daily: 480, rpd_period: periodDays * 480 };

  return (
    <div className="space-y-4">
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)]">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-[var(--rl-border)]">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
              Rate-Limit Parity — Period Total vs. Single-Day Ceiling
            </h2>
            <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
              Period totals compare against <span className="font-mono">({periodDays}d × {limits.rpd_daily} = {limits.rpd_period.toLocaleString()})</span>; daily status compares Peak Single-Day RPD against <span className="font-mono">{limits.rpd_daily}/day</span>.
            </p>
          </div>

          <div className="flex items-center border border-[var(--rl-border)] rounded-[var(--rl-radius-sm)] p-0.5 text-xs font-mono">
            {RANGE_TABS.map((r) => (
              <button
                key={r.value}
                type="button"
                onClick={() => setTimeRange(r.value)}
                className={`px-2.5 py-0.5 rounded-[4px] cursor-pointer transition-colors ${
                  timeRange === r.value
                    ? "bg-[var(--rl-black)] text-white"
                    : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
        </div>

        {/* Summary Strip */}
        {data?.summary ? (
          <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-[var(--rl-border)] border-b border-[var(--rl-border)] bg-[var(--rl-bg)] text-xs">
            <div className="p-3.5">
              <div className="text-[var(--rl-text-muted)]">Period API Calls</div>
              <div className="font-mono tabular-nums text-lg font-semibold text-[var(--rl-text-strong)] mt-0.5">
                {data.summary.total_calls.toLocaleString()}
              </div>
            </div>
            <div className="p-3.5">
              <div className="text-[var(--rl-text-muted)]">Success / Errors</div>
              <div className="font-mono tabular-nums text-lg font-semibold text-[var(--rl-text-strong)] mt-0.5">
                {(data.summary.success_calls ?? data.summary.total_calls).toLocaleString()} /{" "}
                <span className={(data.summary.error_calls ?? 0) > 0 ? "text-[var(--rl-red)]" : ""}>
                  {(data.summary.error_calls ?? 0).toLocaleString()}
                </span>
                <span className="text-xs font-normal text-[var(--rl-text-muted)] ml-1.5">
                  ({(data.summary.error_rate_pct ?? 0).toFixed(1)}%)
                </span>
              </div>
            </div>
            <div className="p-3.5">
              <div className="text-[var(--rl-text-muted)]">Tokens Consumed</div>
              <div className="font-mono tabular-nums text-lg font-semibold text-[var(--rl-text-strong)] mt-0.5">
                {formatCompact(data.summary.total_tokens)}
              </div>
            </div>
            <div className="p-3.5">
              <div className="text-[var(--rl-text-muted)]">Enforced Lane Ceilings</div>
              <div className="font-mono tabular-nums text-sm font-semibold text-[var(--rl-text-strong)] mt-1.5">
                {limits.rpm} RPM · {formatCompact(limits.tpm)} TPM · {limits.rpd_daily} RPD
              </div>
            </div>
          </div>
        ) : null}

        {error ? (
          <div className="m-4 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)] px-3 py-2 text-xs text-[var(--rl-red)]">
            {error}
          </div>
        ) : null}

        {/* Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] uppercase tracking-wider">
                <th className="py-2.5 px-4 font-medium">Account &amp; Model</th>
                <th className="py-2.5 px-4 font-medium">Period Usage / {periodDays}d Cap</th>
                <th className="py-2.5 px-4 font-medium">Peak Single-Day RPD / {limits.rpd_daily}</th>
                <th className="py-2.5 px-4 font-medium">Peak RPM / {limits.rpm}</th>
                <th className="py-2.5 px-4 font-medium">Peak TPM / {formatCompact(limits.tpm)}</th>
                <th className="py-2.5 px-4 font-medium text-right">Error Rate</th>
                <th className="py-2.5 px-4 font-medium text-right">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rl-border)] font-mono tabular-nums">
              {loading && !data ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center font-sans text-[var(--rl-text-muted)]">
                    Loading analytics...
                  </td>
                </tr>
              ) : !data?.table || data.table.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center font-sans text-[var(--rl-text-muted)]">
                    No API calls recorded in this time window.
                  </td>
                </tr>
              ) : (
                data.table.map((row, idx) => {
                  const periodCap = row.period_rpd_limit ?? limits.rpd_period;
                  const dailyCap = row.daily_rpd_limit ?? row.rpd_limit ?? limits.rpd_daily;
                  const peakDay = row.peak_daily_rpd ?? row.call_count;
                  const periodPct = periodCap > 0 ? Math.min(100, (row.call_count / periodCap) * 100) : 0;
                  const dailyPct = dailyCap > 0 ? Math.min(100, (peakDay / dailyCap) * 100) : 0;
                  const errRate = row.error_rate_pct ?? 0;
                  const isRedStatus = row.status === "At Daily Cap" || row.status === "Degraded";

                  return (
                    <tr key={`${row.account_id}-${row.model}-${idx}`} className="hover:bg-[var(--rl-bg)] transition-colors">
                      <td className="py-3 px-4 font-sans">
                        <div className="font-semibold text-[var(--rl-text-strong)]">
                          {row.account_label || row.account_id} ·{" "}
                          <span className="font-mono font-normal">{row.model}</span>
                        </div>
                        <div className="font-mono text-xs text-[var(--rl-text-muted)]">
                          {row.masked_key || row.account_id}
                        </div>
                      </td>

                      <td className="py-3 px-4">
                        <div className="text-[var(--rl-text-strong)]">
                          {row.call_count.toLocaleString()} / {periodCap.toLocaleString()}{" "}
                          <span className="text-[var(--rl-text-muted)]">({periodPct.toFixed(1)}%)</span>
                        </div>
                        <div className="mt-1.5 h-[2px] w-32 bg-[var(--rl-border)]">
                          <div className="h-full bg-[var(--rl-black)]" style={{ width: `${periodPct}%` }} />
                        </div>
                      </td>

                      <td className="py-3 px-4">
                        <div className={dailyPct >= 90 ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"}>
                          {peakDay.toLocaleString()} / {dailyCap}{" "}
                          <span className="text-[var(--rl-text-muted)] font-normal">({dailyPct.toFixed(1)}%)</span>
                        </div>
                        <div className="mt-1.5 h-[2px] w-28 bg-[var(--rl-border)]">
                          <div
                            className={`h-full ${dailyPct >= 90 ? "bg-[var(--rl-red)]" : "bg-[var(--rl-black)]"}`}
                            style={{ width: `${dailyPct}%` }}
                          />
                        </div>
                      </td>

                      <td className="py-3 px-4">
                        <span className={row.peak_rpm >= row.rpm_limit ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"}>
                          {row.peak_rpm} / {row.rpm_limit}
                        </span>
                      </td>

                      <td className="py-3 px-4">
                        <span className={row.peak_tpm >= row.tpm_limit ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"}>
                          {formatCompact(row.peak_tpm)} / {formatCompact(row.tpm_limit)}
                        </span>
                      </td>

                      <td className={`py-3 px-4 text-right ${errRate >= 10 ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"}`}>
                        {errRate.toFixed(1)}%
                      </td>

                      <td className="py-3 px-4 text-right font-sans">
                        <span className={isRedStatus ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"}>
                          {row.status}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
