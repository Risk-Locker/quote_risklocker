"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowsClockwise, Plus } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import type { GeminiQuotaStats } from "@/components/gemini-header-meter";
import {
  MountainTelemetryChart,
  type CycleInfo,
  type SelectedTimeWindow,
  type Summary60m,
  type TimeseriesResponse,
} from "@/components/ai-fleet/MountainTelemetryChart";
import { CallLedgerPanel } from "@/components/ai-fleet/CallLedgerPanel";
import { RateLimitParityTable } from "@/components/ai-fleet/RateLimitParityTable";
import { KeysAndModelsTab } from "@/components/ai-fleet/KeysAndModelsTab";

interface NotificationItem {
  id: string;
  event_type: string;
  title: string;
  body: string;
  read_at: string | null;
  created_at: string;
}

interface CopilotGovernanceSummary {
  policy: {
    enabled: boolean;
    shared_copilot_rpd_pct: number;
    shared_interactive_reserve_pct: number;
    staff_daily_turns: number;
    staff_daily_tokens: number;
    admin_daily_turns: number;
    admin_daily_tokens: number;
    max_tool_hops: number;
    max_input_tokens_per_turn: number;
    copilot_allow_shared_spillover: boolean;
  };
  pt_cycle_date: string;
  active_keys_count: number;
  shared_keys_count: number;
  dedicated_copilot_keys_count: number;
  dedicated_extraction_keys_count: number;
  dedicated_non_motor_keys_count?: number;
  total_fleet_rpd: number;
  dedicated_copilot_rpd?: number;
  shared_copilot_cap_rpd?: number;
  copilot_can_use_shared?: boolean;
  copilot_spillover_active?: boolean;
  copilot_eligible_keys_count?: number;
  copilot_rpd_limit: number;
  copilot_rpd_used: number;
  copilot_rpd_remaining: number;
  copilot_tokens_today: number;
  extraction_rpd_limit: number;
  extraction_rpd_used: number;
  extraction_tokens_today: number;
  non_motor_rpd_limit?: number;
  non_motor_rpd_used?: number;
  non_motor_tokens_today?: number;
  shared_reserve_rpd: number;
  per_user_today: Array<{
    user_id: string;
    name: string;
    email: string;
    role: string;
    turns_today: number;
    llm_calls_today: number;
    tokens_today: number;
    excel_exports_today: number;
    daily_turn_limit: number;
    daily_token_limit: number;
  }>;
}

type FleetTab = "telemetry" | "parity" | "keys" | "governance";

export default function SettingsAiEnginePage() {
  const { toast } = useToast();
  const [activeTab, setActiveTab] = useState<FleetTab>("telemetry");
  const [stats, setStats] = useState<GeminiQuotaStats | null>(null);
  const [modelAlerts, setModelAlerts] = useState<NotificationItem[]>([]);
  const [copilotGov, setCopilotGov] = useState<CopilotGovernanceSummary | null>(null);
  const [savingPolicy, setSavingPolicy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [probingFleet, setProbingFleet] = useState(false);
  const [error, setError] = useState("");
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [addKeyModalOpen, setAddKeyModalOpen] = useState(false);

  // Synchronized telemetry state from MountainTelemetryChart
  const [summary60m, setSummary60m] = useState<Summary60m | null>(null);
  const [cycleInfo, setCycleInfo] = useState<CycleInfo | null>(null);
  const [secondsRemaining, setSecondsRemaining] = useState(0);
  const [selectedWindow, setSelectedWindow] = useState<SelectedTimeWindow | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api<{ gemini?: GeminiQuotaStats }>("/settings/limits");
      if (res?.gemini) setStats(res.gemini);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Gemini fleet settings.");
    } finally {
      setLoading(false);
    }

    try {
      const notifRes = await api<{ notifications: NotificationItem[] }>("/notifications");
      if (notifRes?.notifications) {
        setModelAlerts(
          notifRes.notifications.filter((n) => n.event_type === "ai_model_alert" && !n.read_at)
        );
      }
    } catch {
      // Optional
    }

    try {
      const govRes = await api<CopilotGovernanceSummary>("/settings/copilot-policy");
      if (govRes?.policy) setCopilotGov(govRes);
    } catch {
      // Non-admin or unavailable
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Countdown tick
  useEffect(() => {
    if (secondsRemaining <= 0) return;
    const timer = setInterval(() => {
      setSecondsRemaining((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [secondsRemaining]);

  const countdownFormatted = useMemo(() => {
    const h = Math.floor(secondsRemaining / 3600);
    const m = Math.floor((secondsRemaining % 3600) / 60);
    return `${h}h ${m}m`;
  }, [secondsRemaining]);

  const resetTimeMyt = useMemo(() => {
    if (!cycleInfo?.next_reset_myt) return "16:00 MYT";
    try {
      return (
        new Date(cycleInfo.next_reset_myt).toLocaleTimeString("en-MY", {
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        }) + " MYT"
      );
    } catch {
      return "16:00 MYT";
    }
  }, [cycleInfo?.next_reset_myt]);

  const handleTelemetryLoaded = useCallback((res: TimeseriesResponse) => {
    setSummary60m(res.summary_60m);
    setCycleInfo(res.current_cycle);
    setSecondsRemaining(res.current_cycle.seconds_until_reset || 0);
  }, []);

  async function handleProbeFleet() {
    setProbingFleet(true);
    try {
      const res = await api<{ ok: boolean; radar?: { alerts?: string[] } }>(
        "/settings/gemini/quota-radar?refresh=true"
      );
      const alertCount = res?.radar?.alerts?.length ?? 0;
      toast(
        alertCount > 0
          ? `Fleet probe completed — ${alertCount} diagnostic alert(s) detected.`
          : "Fleet probe completed against Google AI Studio.",
        alertCount > 0 ? "warning" : "success"
      );
      await loadData();
      setRefreshNonce((n) => n + 1);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Fleet probe failed.", "error");
    } finally {
      setProbingFleet(false);
    }
  }

  async function handleDismissAlert(notifId: string) {
    try {
      await api(`/notifications/${notifId}/read`, { method: "PATCH" });
      setModelAlerts((prev) => prev.filter((n) => n.id !== notifId));
      toast("Alert dismissed.", "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to dismiss alert.", "error");
    }
  }

  async function handleSaveCopilotPolicy(patch: Partial<CopilotGovernanceSummary["policy"]>) {
    if (!copilotGov) return;
    setSavingPolicy(true);
    try {
      const updated = await api<CopilotGovernanceSummary>("/settings/copilot-policy", {
        method: "PUT",
        body: JSON.stringify(patch),
      });
      setCopilotGov(updated);
      toast("Copilot governance policy saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save Copilot policy.", "error");
    } finally {
      setSavingPolicy(false);
    }
  }

  const accounts = useMemo(() => stats?.accounts || [], [stats?.accounts]);
  const poolRpdUsed = stats?.pool_rpd_used ?? 0;
  const poolRpdLimit = stats?.pool_rpd_limit ?? accounts.length * 480;
  const poolPct = poolRpdLimit > 0 ? Math.min(100, (poolRpdUsed / poolRpdLimit) * 100) : 0;

  const modelList = useMemo(() => {
    const fromStats = stats?.models && stats.models.length > 0 ? stats.models : ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"];
    return Array.from(new Set(fromStats));
  }, [stats?.models]);

  const scopeSummary = useMemo(() => {
    let shared = 0;
    let copilot = 0;
    let nonMotor = 0;
    let extraction = 0;
    for (const a of accounts) {
      const s = a.workload_scope || "all";
      if (s === "copilot_only") copilot += 1;
      else if (s === "non_motor_only") nonMotor += 1;
      else if (s === "extraction_only") extraction += 1;
      else shared += 1;
    }
    const parts: string[] = [];
    if (shared > 0) parts.push(`${shared} shared`);
    if (extraction > 0) parts.push(`${extraction} motor`);
    if (copilot > 0) parts.push(`${copilot} copilot`);
    if (nonMotor > 0) parts.push(`${nonMotor} non-motor`);
    return parts.join(" · ") || "No active keys";
  }, [accounts]);

  const missingWorkloadScopes = useMemo(() => {
    if (accounts.length === 0) return [];
    const active = accounts.filter(
      (a) => !a.is_paused && a.status !== "denied" && a.status !== "invalid_key"
    );
    const missing: string[] = [];
    if (!active.some((a) => (a.workload_scope || "all") === "all" || a.workload_scope === "extraction_only")) {
      missing.push("Motor Extraction");
    }
    if (!active.some((a) => (a.workload_scope || "all") === "all" || a.workload_scope === "copilot_only")) {
      missing.push("Copilot");
    }
    if (!active.some((a) => (a.workload_scope || "all") === "all" || a.workload_scope === "non_motor_only")) {
      missing.push("Non-Motor");
    }
    return missing;
  }, [accounts]);

  const isUpstreamDegraded =
    (summary60m?.errors ?? 0) >= 3 && (summary60m?.success_rate_pct ?? 100) < 80;

  const tabs: Array<{ id: FleetTab; label: string }> = [
    { id: "telemetry", label: "Telemetry & Call Ledger" },
    { id: "parity", label: "Rate-Limit Parity" },
    { id: "keys", label: `Keys & Models (${accounts.length})` },
    { id: "governance", label: "Copilot Governance" },
  ];

  return (
    <AppShell>
      <section className="grid gap-5">
        {/* Quiet Operational Header */}
        <div className="flex flex-wrap items-end justify-between gap-4 pb-4 border-b border-[var(--rl-border)]">
          <div>
            <h1 className="text-[24px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] tracking-tight">
              Gemini AI Fleet &amp; Telemetry
            </h1>
            <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
              Pacific Time quota cycle, live error diagnostics, and rate-limit parity.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <div className="flex items-center gap-2">
              <span
                className={`inline-block w-2 h-2 rounded-full ${
                  isUpstreamDegraded ? "bg-[var(--rl-red)]" : "bg-[var(--rl-black)]"
                }`}
              />
              <span className="font-semibold text-[var(--rl-text-strong)]">
                {isUpstreamDegraded ? "Upstream Degraded" : "Operational"}
              </span>
              {summary60m && summary60m.errors > 0 ? (
                <span className="font-mono tabular-nums text-[var(--rl-text-muted)]">
                  {summary60m.errors} err (1h)
                </span>
              ) : null}
            </div>

            <span className="text-[var(--rl-border)] hidden sm:inline">|</span>

            {cycleInfo ? (
              <div className="font-mono tabular-nums text-[var(--rl-text-muted)]">
                PT Cycle <span className="text-[var(--rl-text-strong)]">{cycleInfo.pt_date}</span> · Resets{" "}
                <span className="text-[var(--rl-text-strong)]">{resetTimeMyt}</span> ({countdownFormatted})
              </div>
            ) : null}

            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                loading={probingFleet}
                onClick={handleProbeFleet}
              >
                {probingFleet ? "Probing..." : "Probe Fleet"}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                icon={<ArrowsClockwise size={14} weight="bold" className={loading ? "animate-spin" : ""} />}
                onClick={() => {
                  loadData();
                  setRefreshNonce((n) => n + 1);
                }}
              >
                Refresh
              </Button>
              <Button
                variant="primary"
                size="sm"
                icon={<Plus size={14} weight="bold" />}
                onClick={() => {
                  setActiveTab("keys");
                  setAddKeyModalOpen(true);
                }}
              >
                Add Key
              </Button>
            </div>
          </div>
        </div>

        <SettingsNav />

        {error ? (
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)] px-3 py-2 text-xs font-medium text-[var(--rl-red)]">
            {error}
          </div>
        ) : null}

        {missingWorkloadScopes.length > 0 ? (
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-amber)] bg-[var(--rl-surface)] px-3.5 py-2.5 text-xs text-[var(--rl-text-strong)]">
            <span className="font-semibold text-[var(--rl-amber)]">Workload Coverage Warning:</span>{" "}
            {missingWorkloadScopes.join(", ")} currently {missingWorkloadScopes.length === 1 ? "has" : "have"} 0 eligible unpaused keys under active Workload Scope assignments.
          </div>
        ) : null}

        {/* Model Shift Alert Banner (Monochrome hairline + red border) */}
        {modelAlerts.length > 0 ? (
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-red)] bg-[var(--rl-surface)] p-4 space-y-3">
            {modelAlerts.map((alert) => (
              <div key={alert.id} className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="text-xs font-bold uppercase tracking-wider text-[var(--rl-red)]">
                    {alert.title}
                  </div>
                  <p className="text-xs font-mono text-[var(--rl-text-strong)] whitespace-pre-line">
                    {alert.body}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setActiveTab("keys")}
                  >
                    Review Models
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => handleDismissAlert(alert.id)}
                  >
                    Dismiss
                  </Button>
                </div>
              </div>
            ))}
          </div>
        ) : null}

        {/* Single Architectural 4-Column Hairline KPI Strip */}
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-[var(--rl-border)]">
          <div className="p-4">
            <div className="text-xs text-[var(--rl-text-muted)]">Today PT Quota (RPD)</div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <span className="text-2xl font-semibold font-mono tabular-nums text-[var(--rl-text-strong)]">
                {poolRpdUsed.toLocaleString()}
              </span>
              <span className="text-xs font-mono tabular-nums text-[var(--rl-text-muted)]">
                / {poolRpdLimit.toLocaleString()} ({poolPct.toFixed(1)}%)
              </span>
            </div>
            <div className="mt-2.5 h-[2px] w-full bg-[var(--rl-border)]">
              <div
                className={`h-full ${poolPct >= 90 ? "bg-[var(--rl-red)]" : "bg-[var(--rl-black)]"}`}
                style={{ width: `${poolPct}%` }}
              />
            </div>
          </div>

          <div className="p-4">
            <div className="text-xs text-[var(--rl-text-muted)]">Success Rate (Last 60m)</div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <span
                className={`text-2xl font-semibold font-mono tabular-nums ${
                  isUpstreamDegraded ? "text-[var(--rl-red)]" : "text-[var(--rl-text-strong)]"
                }`}
              >
                {summary60m ? `${summary60m.success_rate_pct.toFixed(1)}%` : "—"}
              </span>
              {summary60m ? (
                <span className="text-xs font-mono tabular-nums text-[var(--rl-text-muted)]">
                  {summary60m.success_calls} ok · {summary60m.errors} err
                </span>
              ) : null}
            </div>
            <div className="mt-2 text-xs font-mono text-[var(--rl-text-muted)]">
              {summary60m
                ? summary60m.errors > 0
                  ? `${summary60m.error_503}× 503 · ${summary60m.error_504}× 504 · ${summary60m.error_429}× 429`
                  : `${summary60m.calls} calls · ${(summary60m.tokens / 1000).toFixed(1)}k tok`
                : "Loading 60m window..."}
            </div>
          </div>

          <div className="p-4">
            <div className="text-xs text-[var(--rl-text-muted)]">Active Models &amp; Safe Caps</div>
            <div className="mt-1.5 text-sm font-semibold font-mono text-[var(--rl-text-strong)] break-all">
              {stats?.model || "gemini-3.5-flash-lite"}
            </div>
            <div className="mt-2 text-xs font-mono tabular-nums text-[var(--rl-text-muted)]">
              480 RPD · 13 RPM · 220k TPM / lane
            </div>
          </div>

          <div className="p-4">
            <div className="text-xs text-[var(--rl-text-muted)]">Active Topology</div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <span className="text-2xl font-semibold font-mono tabular-nums text-[var(--rl-text-strong)]">
                {stats?.fleet_endpoints_count ?? accounts.length * modelList.length}
              </span>
              <span className="text-xs text-[var(--rl-text-muted)]">
                lanes ({accounts.length} keys × {modelList.length} models)
              </span>
            </div>
            <div className="mt-2 text-xs font-mono text-[var(--rl-text-muted)]">{scopeSummary}</div>
          </div>
        </div>

        {/* Linear-Style Underline Navigation */}
        <div className="flex items-center gap-6 border-b border-[var(--rl-border)] text-xs font-medium overflow-x-auto whitespace-nowrap">
          {tabs.map((t) => {
            const isActive = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                className={`pb-2.5 border-b-2 transition-colors cursor-pointer ${
                  isActive
                    ? "border-[var(--rl-black)] text-[var(--rl-text-strong)] font-semibold"
                    : "border-transparent text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                {t.label}
              </button>
            );
          })}
        </div>

        {/* Tab 1: Telemetry & Call Ledger */}
        {activeTab === "telemetry" ? (
          <div className="space-y-5">
            <MountainTelemetryChart
              refreshNonce={refreshNonce}
              activeWindow={selectedWindow}
              onSelectWindow={setSelectedWindow}
              onClearWindow={() => setSelectedWindow(null)}
              onTelemetryLoaded={handleTelemetryLoaded}
            />
            <CallLedgerPanel
              refreshNonce={refreshNonce}
              activeWindow={selectedWindow}
              onClearWindow={() => setSelectedWindow(null)}
              modelOptions={modelList}
            />
          </div>
        ) : null}

        {/* Tab 2: Rate-Limit Parity */}
        {activeTab === "parity" ? <RateLimitParityTable refreshNonce={refreshNonce} /> : null}

        {/* Tab 3: Keys & Models */}
        {activeTab === "keys" ? (
          <KeysAndModelsTab
            accounts={accounts}
            poolRpdLimit={poolRpdLimit}
            addKeyModalOpen={addKeyModalOpen}
            onAddKeyModalOpenChange={setAddKeyModalOpen}
            onStatsUpdated={setStats}
            onRefreshAll={() => {
              loadData();
              setRefreshNonce((n) => n + 1);
            }}
            onModelTested={() => setRefreshNonce((n) => n + 1)}
          />
        ) : null}

        {/* Tab 4: Copilot Governance */}
        {activeTab === "governance" ? (
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 space-y-5">
            {!copilotGov ? (
              <div className="py-6 text-center text-xs text-[var(--rl-text-muted)]">
                Copilot governance policy unavailable.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--rl-border)]">
                  <div>
                    <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
                      Workload Ring-Fence &amp; Per-User Governance
                    </h2>
                    <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
                      Derived from {copilotGov.active_keys_count} active key(s) (
                      {copilotGov.total_fleet_rpd.toLocaleString()} RPD fleet cap).
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant={copilotGov.policy.enabled ? "secondary" : "primary"}
                    loading={savingPolicy}
                    onClick={() => handleSaveCopilotPolicy({ enabled: !copilotGov.policy.enabled })}
                  >
                    {copilotGov.policy.enabled ? "Pause Copilot (Extraction-Only)" : "Resume AI Copilot"}
                  </Button>
                </div>

                {/* Hairline Budget Grid */}
                <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-[var(--rl-border)] border border-[var(--rl-border)] rounded-[var(--rl-radius-sm)]">
                  <div className="p-3.5">
                    <div className="text-xs text-[var(--rl-text-muted)]">Motor Extraction</div>
                    <div className="font-mono tabular-nums text-base font-semibold text-[var(--rl-text-strong)] mt-1">
                      {copilotGov.extraction_rpd_used.toLocaleString()} /{" "}
                      {copilotGov.extraction_rpd_limit.toLocaleString()} RPD
                    </div>
                    <div className="font-mono text-xs text-[var(--rl-text-muted)] mt-0.5">
                      {copilotGov.extraction_tokens_today.toLocaleString()} tok ·{" "}
                      {copilotGov.dedicated_extraction_keys_count} dedicated
                    </div>
                  </div>

                  <div className="p-3.5">
                    <div className="text-xs text-[var(--rl-text-muted)]">Non-Motor Extraction</div>
                    <div className="font-mono tabular-nums text-base font-semibold text-[var(--rl-text-strong)] mt-1">
                      {(copilotGov.non_motor_rpd_used ?? 0).toLocaleString()} /{" "}
                      {(copilotGov.non_motor_rpd_limit ?? 0).toLocaleString()} RPD
                    </div>
                    <div className="font-mono text-xs text-[var(--rl-text-muted)] mt-0.5">
                      {(copilotGov.non_motor_tokens_today ?? 0).toLocaleString()} tok ·{" "}
                      {copilotGov.dedicated_non_motor_keys_count ?? 0} dedicated
                    </div>
                  </div>

                  <div className="p-3.5">
                    <div className="text-xs text-[var(--rl-text-muted)]">Copilot Chat Budget</div>
                    <div className="font-mono tabular-nums text-base font-semibold text-[var(--rl-text-strong)] mt-1">
                      {copilotGov.copilot_rpd_used.toLocaleString()} /{" "}
                      {copilotGov.copilot_rpd_limit.toLocaleString()} RPD
                    </div>
                    <div className="font-mono text-xs text-[var(--rl-text-muted)] mt-0.5">
                      {copilotGov.copilot_tokens_today.toLocaleString()} tok ·{" "}
                      {copilotGov.dedicated_copilot_keys_count > 0 && !copilotGov.policy.copilot_allow_shared_spillover
                        ? `${copilotGov.dedicated_copilot_keys_count} dedicated (isolated)`
                        : copilotGov.dedicated_copilot_keys_count > 0 &&
                            copilotGov.policy.copilot_allow_shared_spillover &&
                            copilotGov.shared_keys_count > 0
                          ? `${copilotGov.dedicated_copilot_keys_count} dedicated + ${copilotGov.policy.shared_copilot_rpd_pct}% of ${copilotGov.shared_keys_count} shared`
                          : copilotGov.dedicated_copilot_keys_count === 0 && copilotGov.shared_keys_count > 0
                            ? `${copilotGov.policy.shared_copilot_rpd_pct}% of ${copilotGov.shared_keys_count} shared`
                            : `${copilotGov.dedicated_copilot_keys_count} dedicated`}
                    </div>
                  </div>

                  <div className="p-3.5">
                    <div className="text-xs text-[var(--rl-text-muted)]">Interactive Reserve Floor</div>
                    <div className="font-mono tabular-nums text-base font-semibold text-[var(--rl-text-strong)] mt-1">
                      {copilotGov.shared_reserve_rpd.toLocaleString()} RPD
                    </div>
                    <div className="font-mono text-xs text-[var(--rl-text-muted)] mt-0.5">
                      {copilotGov.dedicated_copilot_keys_count > 0 &&
                      !copilotGov.policy.copilot_allow_shared_spillover &&
                      copilotGov.shared_keys_count > 0
                        ? `0% reserved · ${copilotGov.shared_keys_count} shared key(s) 100% extraction`
                        : `${copilotGov.shared_keys_count} shared key(s) · ${copilotGov.policy.shared_interactive_reserve_pct}% floor`}
                    </div>
                  </div>
                </div>

                {/* Shared Key Spillover Control */}
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3.5 py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="space-y-0.5 max-w-2xl">
                    <div className="text-xs font-semibold text-[var(--rl-text-strong)]">
                      Shared Key Spillover (Dedicated &rarr; Shared)
                    </div>
                    <p className="text-xs text-[var(--rl-text-muted)]">
                      {copilotGov.dedicated_copilot_keys_count === 0
                        ? `No dedicated Copilot Only key is assigned, so Copilot currently draws from Shared (All) keys up to ${copilotGov.policy.shared_copilot_rpd_pct}% (${(copilotGov.shared_copilot_cap_rpd ?? 0).toLocaleString()} RPD).`
                        : copilotGov.shared_keys_count === 0
                          ? "No Shared (All) keys are currently active for spillover."
                          : copilotGov.policy.copilot_allow_shared_spillover
                            ? `Active — Copilot always uses your ${copilotGov.dedicated_copilot_keys_count} dedicated Copilot Only key(s) first and borrows up to ${copilotGov.policy.shared_copilot_rpd_pct}% (${(copilotGov.shared_copilot_cap_rpd ?? 0).toLocaleString()} RPD) from Shared (All) keys only when dedicated lanes are busy or cooling.`
                            : `Isolated — Copilot is locked strictly to your ${copilotGov.dedicated_copilot_keys_count} dedicated Copilot Only key(s) (${(copilotGov.dedicated_copilot_rpd ?? copilotGov.copilot_rpd_limit).toLocaleString()} RPD). Turn ON to allow controlled spillover onto Shared (All) keys during bursts.`}
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant={copilotGov.policy.copilot_allow_shared_spillover ? "primary" : "secondary"}
                    loading={savingPolicy}
                    onClick={() =>
                      handleSaveCopilotPolicy({
                        copilot_allow_shared_spillover: !copilotGov.policy.copilot_allow_shared_spillover,
                      })
                    }
                  >
                    {copilotGov.policy.copilot_allow_shared_spillover
                      ? "Spillover: ON (Dedicated First)"
                      : "Spillover: OFF (Strict Isolated)"}
                  </Button>
                </div>

                {/* Policy Controls */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div>
                    <label className="text-xs font-medium text-[var(--rl-text-muted)] block mb-1">
                      Shared Copilot Cap (%)
                    </label>
                    <Input
                      type="number"
                      min={5}
                      max={80}
                      value={copilotGov.policy.shared_copilot_rpd_pct}
                      onChange={(e) =>
                        setCopilotGov((prev) =>
                          prev
                            ? {
                                ...prev,
                                policy: { ...prev.policy, shared_copilot_rpd_pct: Number(e.target.value) },
                              }
                            : prev
                        )
                      }
                      className="text-xs font-mono"
                    />
                    {copilotGov.dedicated_copilot_keys_count > 0 && !copilotGov.policy.copilot_allow_shared_spillover ? (
                      <p className="text-[11px] text-[var(--rl-text-muted)] mt-1">
                        Applies when Shared Spillover is ON.
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <label className="text-xs font-medium text-[var(--rl-text-muted)] block mb-1">
                      Batch Reserve Floor (%)
                    </label>
                    <Input
                      type="number"
                      min={0}
                      max={40}
                      value={copilotGov.policy.shared_interactive_reserve_pct}
                      onChange={(e) =>
                        setCopilotGov((prev) =>
                          prev
                            ? {
                                ...prev,
                                policy: {
                                  ...prev.policy,
                                  shared_interactive_reserve_pct: Number(e.target.value),
                                },
                              }
                            : prev
                        )
                      }
                      className="text-xs font-mono"
                    />
                    {copilotGov.dedicated_copilot_keys_count > 0 && !copilotGov.policy.copilot_allow_shared_spillover ? (
                      <p className="text-[11px] text-[var(--rl-text-muted)] mt-1">
                        Applies when Shared Spillover is ON.
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <label className="text-xs font-medium text-[var(--rl-text-muted)] block mb-1">
                      Staff Turns / Day
                    </label>
                    <Input
                      type="number"
                      min={5}
                      max={500}
                      value={copilotGov.policy.staff_daily_turns}
                      onChange={(e) =>
                        setCopilotGov((prev) =>
                          prev
                            ? { ...prev, policy: { ...prev.policy, staff_daily_turns: Number(e.target.value) } }
                            : prev
                        )
                      }
                      className="text-xs font-mono"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-medium text-[var(--rl-text-muted)] block mb-1">
                      Admin Turns / Day
                    </label>
                    <Input
                      type="number"
                      min={10}
                      max={1000}
                      value={copilotGov.policy.admin_daily_turns}
                      onChange={(e) =>
                        setCopilotGov((prev) =>
                          prev
                            ? { ...prev, policy: { ...prev.policy, admin_daily_turns: Number(e.target.value) } }
                            : prev
                        )
                      }
                      className="text-xs font-mono"
                    />
                  </div>
                </div>

                <div className="flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    loading={savingPolicy}
                    onClick={() => handleSaveCopilotPolicy(copilotGov.policy)}
                  >
                    Save Policy
                  </Button>
                </div>

                {/* Per-User Usage Table */}
                {copilotGov.per_user_today.length > 0 ? (
                  <div className="overflow-x-auto border border-[var(--rl-border)] rounded-[var(--rl-radius-sm)]">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead className="bg-[var(--rl-bg)] text-[var(--rl-text-muted)] uppercase tracking-wider border-b border-[var(--rl-border)]">
                        <tr>
                          <th className="py-2 px-3 font-medium">User</th>
                          <th className="py-2 px-3 font-medium">Role</th>
                          <th className="py-2 px-3 font-medium">Chats Today</th>
                          <th className="py-2 px-3 font-medium">LLM Hops</th>
                          <th className="py-2 px-3 font-medium">Tokens Used</th>
                          <th className="py-2 px-3 font-medium">Excel Exports</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--rl-border)] font-mono tabular-nums">
                        {copilotGov.per_user_today.map((u) => (
                          <tr key={u.user_id} className="hover:bg-[var(--rl-bg)]">
                            <td className="py-2 px-3 font-sans font-medium text-[var(--rl-text-strong)]">
                              {u.name}
                            </td>
                            <td className="py-2 px-3 text-[var(--rl-text-muted)]">{u.role}</td>
                            <td className="py-2 px-3">
                              {u.turns_today} / {u.daily_turn_limit}
                            </td>
                            <td className="py-2 px-3">{u.llm_calls_today}</td>
                            <td className="py-2 px-3">
                              {u.tokens_today.toLocaleString()} / {u.daily_token_limit.toLocaleString()}
                            </td>
                            <td className="py-2 px-3">{u.excel_exports_today}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </>
            )}
          </div>
        ) : null}
      </section>
    </AppShell>
  );
}
