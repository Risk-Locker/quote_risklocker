"use client";

import { useEffect, useState } from "react";
import { Eye, EyeSlash, Plus } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import type { GeminiAccountItem, GeminiQuotaStats } from "@/components/gemini-header-meter";

interface EligibleModelItem {
  id: string;
  display_name: string;
  rpd_limit: number;
  rpm_limit: number;
  tpm_limit: number;
  description?: string;
}

interface BannedModelItem {
  id: string;
  display_name: string;
  reason: string;
}

interface EligibleModelsResponse {
  ok: boolean;
  source?: string;
  primary_model: string;
  parallel_models: string[];
  eligible_models: EligibleModelItem[];
  banned_models: BannedModelItem[];
}

interface ModelProbeAccountResult {
  account_id: string;
  label: string;
  masked_key: string;
  model: string;
  ok: boolean;
  status_code: number;
  latency_ms: number;
  error?: string | null;
}

interface ModelProbeResult {
  model: string;
  overall_ok: boolean;
  all_ok: boolean;
  tested_count: number;
  results: ModelProbeAccountResult[];
}

type WorkloadScope = "all" | "extraction_only" | "copilot_only" | "non_motor_only";

export function KeysAndModelsTab({
  accounts,
  poolRpdLimit,
  addKeyModalOpen,
  onAddKeyModalOpenChange,
  onStatsUpdated,
  onRefreshAll,
  onModelTested,
}: {
  accounts: GeminiAccountItem[];
  poolRpdLimit: number;
  addKeyModalOpen: boolean;
  onAddKeyModalOpenChange: (open: boolean) => void;
  onStatsUpdated: (stats: GeminiQuotaStats) => void;
  onRefreshAll: () => void;
  onModelTested?: () => void;
}) {
  const { toast } = useToast();

  // Key actions state
  const [scopingId, setScopingId] = useState<string | null>(null);
  const [testingIdx, setTestingIdx] = useState<number | null>(null);
  const [pausingId, setPausingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<{ id: string; label: string } | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Add key modal state
  const [newKey, setNewKey] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newScope, setNewScope] = useState<WorkloadScope>("all");
  const [showKey, setShowKey] = useState(false);
  const [validating, setValidating] = useState(false);
  const [validationError, setValidationError] = useState("");

  // Models state
  const [primaryModel, setPrimaryModel] = useState("gemini-3.1-flash-lite");
  const [parallelModels, setParallelModels] = useState<string[]>(["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]);
  const [eligibleModels, setEligibleModels] = useState<EligibleModelItem[]>([]);
  const [bannedModels, setBannedModels] = useState<BannedModelItem[]>([]);
  const [loadingModels, setLoadingModels] = useState(false);
  const [savingModel, setSavingModel] = useState(false);
  const [testingModel, setTestingModel] = useState<string | null>(null);
  const [probeResults, setProbeResults] = useState<Record<string, ModelProbeResult>>({});

  async function loadModels() {
    setLoadingModels(true);
    try {
      const res = await api<EligibleModelsResponse>("/settings/gemini/eligible-models");
      if (res?.ok) {
        setPrimaryModel(res.primary_model || "gemini-3.1-flash-lite");
        setParallelModels(res.parallel_models || ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]);
        if (res.eligible_models) setEligibleModels(res.eligible_models);
        if (res.banned_models) setBannedModels(res.banned_models);
      }
    } catch {
      // keep existing state
    } finally {
      setLoadingModels(false);
    }
  }

  useEffect(() => {
    loadModels();
  }, []);

  async function handleChangeWorkloadScope(keyId: string, workload_scope: WorkloadScope) {
    setScopingId(keyId);
    try {
      const res = await api<{ ok: boolean; gemini: GeminiQuotaStats }>(`/settings/gemini/keys/${keyId}/workload-scope`, {
        method: "POST",
        body: JSON.stringify({ workload_scope }),
      });
      if (res?.gemini) onStatsUpdated(res.gemini);
      onRefreshAll();
      toast("Key workload scope updated.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to update key workload scope.", "error");
    } finally {
      setScopingId(null);
    }
  }

  async function handleTogglePause(keyId: string, currentPaused: boolean) {
    setPausingId(keyId);
    try {
      const res = await api<{ ok: boolean; is_paused: boolean; gemini: GeminiQuotaStats }>(
        `/settings/gemini/keys/${keyId}/toggle-pause`,
        {
          method: "POST",
          body: JSON.stringify({ paused: !currentPaused }),
        }
      );
      if (res?.ok) {
        toast(res.is_paused ? "Account paused." : "Account resumed.", "info");
        if (res.gemini) onStatsUpdated(res.gemini);
        else onRefreshAll();
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to update account state.", "error");
    } finally {
      setPausingId(null);
    }
  }

  async function handleVerifyKey(idx: number) {
    setTestingIdx(idx);
    try {
      const res = await api<{ gemini: GeminiQuotaStats }>("/settings/gemini/probe", {
        method: "POST",
        body: JSON.stringify({ account_index: idx }),
      });
      if (res?.gemini) {
        onStatsUpdated(res.gemini);
        const acc = res.gemini.accounts?.[idx];
        toast(
          acc?.status === "ready" ? `Account ${idx + 1} verified: HTTP 200 OK` : `Account ${idx + 1}: ${acc?.status_label || acc?.status}`,
          acc?.status === "ready" ? "success" : "warning"
        );
        onModelTested?.();
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Probe failed.", "error");
    } finally {
      setTestingIdx(null);
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await api<{ ok: boolean; message: string; gemini: GeminiQuotaStats }>(
        `/settings/gemini/keys/${deleteTarget.id}`,
        { method: "DELETE" }
      );
      if (res?.ok) {
        toast(res.message || "Key removed from pool.", "info");
        if (res.gemini) onStatsUpdated(res.gemini);
        else onRefreshAll();
        setDeleteTarget(null);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not delete key.", "error");
    } finally {
      setDeleting(false);
    }
  }

  async function handleAddKeySubmit(e: React.FormEvent) {
    e.preventDefault();
    setValidationError("");
    const trimmedKey = newKey.trim();
    if (!trimmedKey) {
      setValidationError("Please paste a Google Gemini API key.");
      return;
    }
    if (trimmedKey.length < 20) {
      setValidationError("Invalid key format. Google API keys are at least 20 characters.");
      return;
    }
    setValidating(true);
    try {
      const res = await api<{ ok: boolean; message: string; gemini: GeminiQuotaStats }>("/settings/gemini/keys", {
        method: "POST",
        body: JSON.stringify({
          key: trimmedKey,
          label: newLabel.trim() || undefined,
          workload_scope: newScope,
        }),
      });
      if (res?.ok) {
        toast(res.message || "Key verified and added.", "success");
        setNewKey("");
        setNewLabel("");
        setNewScope("all");
        onAddKeyModalOpenChange(false);
        if (res.gemini) onStatsUpdated(res.gemini);
        onRefreshAll();
      }
    } catch (err) {
      setValidationError(err instanceof Error ? err.message : "Google rejected this key.");
    } finally {
      setValidating(false);
    }
  }

  async function updateModelConfig(nextPrimary: string, nextParallel: string[]) {
    if (nextParallel.length === 0) {
      toast("At least one model must remain active in the fleet pool.", "warning");
      return;
    }
    const safePrimary = nextParallel.includes(nextPrimary) ? nextPrimary : nextParallel[0];
    setSavingModel(true);
    try {
      const res = await api<{ ok: boolean; primary_model: string; parallel_models: string[]; gemini?: GeminiQuotaStats }>(
        "/settings/gemini/model-config",
        {
          method: "POST",
          body: JSON.stringify({
            primary_model: safePrimary,
            parallel_models: nextParallel,
          }),
        }
      );
      if (res?.ok) {
        setPrimaryModel(res.primary_model);
        setParallelModels(res.parallel_models);
        toast(`Primary model set to ${res.primary_model}.`, "success");
        if (res.gemini) onStatsUpdated(res.gemini);
        onRefreshAll();
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save model configuration.", "error");
    } finally {
      setSavingModel(false);
    }
  }

  async function handleTestModel(modelId: string) {
    setTestingModel(modelId);
    try {
      const res = await api<{ gemini?: GeminiQuotaStats; probe_result?: ModelProbeResult }>("/settings/gemini/probe", {
        method: "POST",
        body: JSON.stringify({ model: modelId }),
      });
      if (res?.probe_result) {
        const pr = res.probe_result;
        setProbeResults((prev) => ({ ...prev, [modelId]: pr }));
        const okCount = pr.results.filter((r) => r.ok).length;
        toast(
          pr.all_ok
            ? `${modelId}: ${okCount}/${pr.tested_count} keys 200 OK`
            : `${modelId}: ${okCount}/${pr.tested_count} keys passed`,
          pr.all_ok ? "success" : "warning"
        );
      }
      if (res?.gemini) onStatsUpdated(res.gemini);
      onModelTested?.();
    } catch (err) {
      toast(err instanceof Error ? err.message : `Failed to test ${modelId}.`, "error");
    } finally {
      setTestingModel(null);
    }
  }

  const unpausedHealthy = accounts.filter(
    (a) => !a.is_paused && a.status !== "denied" && a.status !== "invalid_key"
  );
  const missingWorkloads: string[] = [];
  if (accounts.length > 0) {
    if (!unpausedHealthy.some((a) => (a.workload_scope || "all") === "all" || a.workload_scope === "extraction_only")) {
      missingWorkloads.push("Motor Extraction");
    }
    if (!unpausedHealthy.some((a) => (a.workload_scope || "all") === "all" || a.workload_scope === "copilot_only")) {
      missingWorkloads.push("Copilot");
    }
    if (!unpausedHealthy.some((a) => (a.workload_scope || "all") === "all" || a.workload_scope === "non_motor_only")) {
      missingWorkloads.push("Non-Motor");
    }
  }

  return (
    <div className="space-y-5">
      {missingWorkloads.length > 0 ? (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-amber)] bg-[var(--rl-surface)] px-4 py-3 text-xs text-[var(--rl-text-strong)]">
          <span className="font-semibold text-[var(--rl-amber)]">Workload Key Gap:</span>{" "}
          {missingWorkloads.join(", ")} currently {missingWorkloads.length === 1 ? "has" : "have"} 0 eligible unpaused keys under active Workload Scope assignments (check paused keys, 401/403 auth quarantine, or key scope).
        </div>
      ) : null}

      {/* Configured Fleet Keys Table */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)]">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-[var(--rl-border)]">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
              Configured Fleet Keys ({accounts.length} / 16)
            </h2>
            <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
              Encrypted in Postgres · {poolRpdLimit.toLocaleString()} RPD total daily fleet cap.
            </p>
          </div>
          <Button
            size="sm"
            variant="primary"
            icon={<Plus size={14} weight="bold" />}
            onClick={() => onAddKeyModalOpenChange(true)}
          >
            Add Key
          </Button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] uppercase tracking-wider">
                <th className="py-2.5 px-4 font-medium">Account</th>
                <th className="py-2.5 px-4 font-medium">Masked Key</th>
                <th className="py-2.5 px-4 font-medium">Workload Scope</th>
                <th className="py-2.5 px-4 font-medium">Status</th>
                <th className="py-2.5 px-4 font-medium">Today RPD</th>
                <th className="py-2.5 px-4 font-medium">Burst RPM</th>
                <th className="py-2.5 px-4 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rl-border)]">
              {accounts.map((acc, idx) => {
                const isPaused = !!acc.is_paused;
                const isErr = !isPaused && acc.status_color === "red";
                const rpdPct = acc.rpd_limit > 0 ? Math.min(100, Math.round((acc.rpd_used / acc.rpd_limit) * 100)) : 0;

                return (
                  <tr
                    key={acc.id}
                    className={`transition-colors hover:bg-[var(--rl-bg)] ${isPaused ? "opacity-60" : ""}`}
                  >
                    <td className="py-3 px-4">
                      <div className="font-semibold text-[var(--rl-text-strong)]">{acc.label}</div>
                      {acc.last_switch_reason ? (
                        <div className="text-xs text-[var(--rl-text-muted)] truncate max-w-xs">
                          {acc.last_switch_reason}
                        </div>
                      ) : null}
                    </td>

                    <td className="py-3 px-4 font-mono text-[var(--rl-text-muted)]">
                      {acc.masked_key || "—"}
                    </td>

                    <td className="py-3 px-4">
                      <select
                        value={acc.workload_scope || "all"}
                        disabled={scopingId === acc.id}
                        aria-label={`Workload scope for ${acc.label}`}
                        onChange={(e) => handleChangeWorkloadScope(acc.id, e.target.value as WorkloadScope)}
                        className="border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text-strong)] rounded-[4px] px-2 py-1 text-xs cursor-pointer"
                      >
                        <option value="all">Shared (All)</option>
                        <option value="extraction_only">Extraction Only</option>
                        <option value="non_motor_only">Non-Motor Only</option>
                        <option value="copilot_only">Copilot Only</option>
                      </select>
                    </td>

                    <td className="py-3 px-4">
                      <span
                        className={`inline-flex items-center gap-1.5 ${
                          isErr ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"
                        }`}
                      >
                        <span
                          className={`w-1.5 h-1.5 rounded-full ${
                            isErr
                              ? "bg-[var(--rl-red)]"
                              : isPaused
                              ? "bg-[var(--rl-text-muted)] opacity-40"
                              : "bg-[var(--rl-black)]"
                          }`}
                        />
                        {isPaused ? "Paused" : isErr ? acc.status_label || "Error" : "Active"}
                      </span>
                    </td>

                    <td className="py-3 px-4 font-mono tabular-nums">
                      <div>
                        {acc.rpd_used} / {acc.rpd_limit}{" "}
                        <span className="text-[var(--rl-text-muted)]">({rpdPct}%)</span>
                      </div>
                      <div className="mt-1.5 h-[2px] w-24 bg-[var(--rl-border)]">
                        <div
                          className={`h-full ${rpdPct >= 90 ? "bg-[var(--rl-red)]" : "bg-[var(--rl-black)]"}`}
                          style={{ width: `${rpdPct}%` }}
                        />
                      </div>
                    </td>

                    <td className="py-3 px-4 font-mono tabular-nums text-[var(--rl-text-muted)]">
                      {acc.rpm_used} / {acc.rpm_limit}
                    </td>

                    <td className="py-3 px-4 text-right whitespace-nowrap space-x-3">
                      <button
                        type="button"
                        disabled={testingIdx === idx || isPaused}
                        onClick={() => handleVerifyKey(idx)}
                        className="underline text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                      >
                        {testingIdx === idx ? "Verifying..." : "Verify"}
                      </button>
                      <button
                        type="button"
                        disabled={pausingId === acc.id}
                        onClick={() => handleTogglePause(acc.id, isPaused)}
                        className="underline text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] disabled:opacity-40 cursor-pointer"
                      >
                        {pausingId === acc.id ? "..." : isPaused ? "Resume" : "Pause"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteTarget({ id: acc.id, label: acc.label })}
                        className="underline text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"
                      >
                        Remove
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Active Models Pool */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--rl-border)]">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
              Active Model Pool
            </h2>
            <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
              Qualified production models meeting ≥13 RPM, ≥200k TPM, ≥480 RPD limits.
            </p>
          </div>
          <button
            type="button"
            onClick={loadModels}
            disabled={loadingModels}
            className="text-xs underline text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
          >
            {loadingModels ? "Refreshing..." : "Refresh Catalog"}
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {eligibleModels.map((m) => {
            const isPrimary = primaryModel === m.id;
            const isParallel = parallelModels.includes(m.id);
            const pr = probeResults[m.id];

            return (
              <div
                key={m.id}
                className={`rounded-[var(--rl-radius-sm)] border p-4 space-y-3 ${
                  isPrimary ? "border-[var(--rl-black)]" : "border-[var(--rl-border)]"
                } ${!isParallel ? "opacity-65" : ""}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-sm text-[var(--rl-text-strong)]">{m.display_name}</span>
                      {isPrimary ? (
                        <span className="font-mono text-xs px-1.5 py-0.5 border border-[var(--rl-black)] rounded-[4px] text-[var(--rl-text-strong)]">
                          PRIMARY
                        </span>
                      ) : isParallel ? (
                        <span className="font-mono text-xs text-[var(--rl-text-muted)]">IN POOL</span>
                      ) : null}
                    </div>
                    <div className="font-mono text-xs text-[var(--rl-text-muted)] mt-0.5">{m.id}</div>
                  </div>

                  {/* Monochrome Switch */}
                  <button
                    type="button"
                    role="switch"
                    aria-checked={isParallel}
                    aria-label={`Toggle ${m.id} in round-robin pool`}
                    disabled={savingModel}
                    onClick={() => {
                      const nextList = isParallel
                        ? parallelModels.filter((x) => x !== m.id)
                        : Array.from(new Set([...parallelModels, m.id]));
                      updateModelConfig(primaryModel, nextList);
                    }}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full transition-colors ${
                      isParallel ? "bg-[var(--rl-black)]" : "bg-[var(--rl-border)]"
                    }`}
                  >
                    <span
                      className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                        isParallel ? "translate-x-4" : "translate-x-1"
                      }`}
                    />
                  </button>
                </div>

                <div className="font-mono tabular-nums text-xs text-[var(--rl-text-muted)]">
                  {m.rpd_limit} RPD · {m.rpm_limit} RPM · {Math.round(m.tpm_limit / 1000)}k TPM
                </div>

                <div className="flex items-center gap-2 pt-2 border-t border-[var(--rl-border)]">
                  <button
                    type="button"
                    disabled={testingModel !== null}
                    onClick={() => handleTestModel(m.id)}
                    className="px-2.5 py-1 text-xs border border-[var(--rl-border)] hover:border-[var(--rl-black)] rounded-[4px] cursor-pointer disabled:opacity-40"
                  >
                    {testingModel === m.id ? "Testing..." : "Test Model"}
                  </button>
                  {!isPrimary && isParallel ? (
                    <button
                      type="button"
                      disabled={savingModel}
                      onClick={() => updateModelConfig(m.id, parallelModels)}
                      className="px-2.5 py-1 text-xs border border-[var(--rl-border)] hover:border-[var(--rl-black)] rounded-[4px] cursor-pointer disabled:opacity-40"
                    >
                      Set Primary
                    </button>
                  ) : null}
                </div>

                {pr ? (
                  <div className="pt-2 border-t border-[var(--rl-border)] space-y-1.5 text-xs font-mono">
                    {pr.results.map((r) => (
                      <div key={r.account_id} className="space-y-0.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[var(--rl-text-muted)]">
                            {r.label} ({r.masked_key})
                          </span>
                          <span className={r.ok ? "text-[var(--rl-text-strong)]" : "text-[var(--rl-red)] font-semibold"}>
                            {r.ok ? `200 OK · ${r.latency_ms}ms` : `HTTP ${r.status_code} · ${r.latency_ms}ms`}
                          </span>
                        </div>
                        {!r.ok && r.error ? (
                          <div className="text-[11px] text-[var(--rl-red)] break-words">
                            {r.error}
                          </div>
                        ) : null}
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>

        {bannedModels.length > 0 ? (
          <details className="pt-2 border-t border-[var(--rl-border)] text-xs text-[var(--rl-text-muted)]">
            <summary className="cursor-pointer hover:text-[var(--rl-text-strong)] select-none">
              Blocked low-quota models ({bannedModels.length})
            </summary>
            <div className="mt-2 space-y-1 font-mono pl-3">
              {bannedModels.map((b) => (
                <div key={b.id}>
                  <span className="text-[var(--rl-text-strong)]">{b.id}</span> — {b.reason}
                </div>
              ))}
            </div>
          </details>
        ) : null}
      </div>

      {/* Add Key Modal */}
      <Dialog
        open={addKeyModalOpen}
        onOpenChange={(open) => {
          onAddKeyModalOpenChange(open);
          if (!open) setValidationError("");
        }}
        title="Add Gemini API Key"
        description="Validated live against Google AI Studio before storing encrypted in Postgres."
      >
        <form onSubmit={handleAddKeySubmit} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold text-[var(--rl-text-strong)] mb-1">
              Google Gemini API Key
            </label>
            <div className="relative">
              <Input
                type={showKey ? "text" : "password"}
                value={newKey}
                onChange={(e) => setNewKey(e.target.value)}
                placeholder="AIzaSy... or AQ..."
                className="font-mono text-xs pr-9"
                disabled={validating}
              />
              <button
                type="button"
                onClick={() => setShowKey((s) => !s)}
                aria-label={showKey ? "Hide API key" : "Show API key"}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
              >
                {showKey ? <EyeSlash size={15} /> : <Eye size={15} />}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-[var(--rl-text-strong)] mb-1">
                Account Label
              </label>
              <Input
                type="text"
                value={newLabel}
                onChange={(e) => setNewLabel(e.target.value)}
                placeholder={`acc${accounts.length + 1}`}
                className="text-xs"
                disabled={validating}
              />
            </div>

            <div>
              <label className="block font-semibold text-[var(--rl-text-strong)] mb-1">
                Workload Scope
              </label>
              <Select
                value={newScope}
                onChange={(e) => setNewScope(e.target.value as WorkloadScope)}
                disabled={validating}
                className="text-xs"
              >
                <option value="all">Shared (All)</option>
                <option value="extraction_only">Extraction Only</option>
                <option value="non_motor_only">Non-Motor Only</option>
                <option value="copilot_only">Copilot Only</option>
              </Select>
            </div>
          </div>

          {validationError ? (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)] px-3 py-2 text-xs text-[var(--rl-red)]">
              {validationError}
            </div>
          ) : null}

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--rl-border)]">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => onAddKeyModalOpenChange(false)}
              disabled={validating}
            >
              Cancel
            </Button>
            <Button type="submit" size="sm" loading={validating} disabled={!newKey.trim() || validating}>
              {validating ? "Verifying..." : "Verify & Save"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Delete Confirmation Dialog (Replaces window.confirm) */}
      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title="Remove Gemini API Key"
        message={
          deleteTarget
            ? `Remove '${deleteTarget.label}' from the active database fleet pool?`
            : undefined
        }
        confirmLabel="Remove Key"
        loading={deleting}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
