"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowsClockwise,
  CheckCircle,
  Robot,
  ShieldCheck,
  ShieldWarning,
  StopCircle,
  Warning,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { useAuth } from "@/lib/auth";
import { getAllowedActions, type VerificationFindingItem } from "./workspace-verification-bar";

interface FindingsPageData {
  items: VerificationFindingItem[];
  total: number;
  open_blocking_count: number;
  open_warning_count: number;
}

interface AuditRunItem {
  id: string;
  mode: string;
  status: string;
  total_targets: number;
  processed_count: number;
  verified_clean_count: number;
  findings_count: number;
  error_count: number;
  started_at?: string | null;
  finished_at?: string | null;
  by_conflict_type?: Record<string, number>;
  by_severity?: Record<string, number>;
}

export function VerificationQueueClient() {
  const { user } = useAuth();
  const canStartAudit = ["dev", "admin"].includes((user?.role || "").toLowerCase());

  const [findings, setFindings] = useState<VerificationFindingItem[]>([]);
  const [total, setTotal] = useState(0);
  const [openBlocking, setOpenBlocking] = useState(0);
  const [openWarning, setOpenWarning] = useState(0);
  const [auditRuns, setAuditRuns] = useState<AuditRunItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("open");
  const [scopeFilter, setScopeFilter] = useState("all");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [startingMode, setStartingMode] = useState<string | null>(null);
  const [cancellingRunId, setCancellingRunId] = useState<string | null>(null);
  const [resolvingKey, setResolvingKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const p = new URLSearchParams({ status: statusFilter, limit: "100" });
      if (scopeFilter !== "all") p.set("scope", scopeFilter);
      if (severityFilter !== "all") p.set("severity", severityFilter);
      const [fRes, aRes] = await Promise.all([
        api<FindingsPageData>(`/verification/findings?${p.toString()}`),
        api<{ items: AuditRunItem[] }>("/verification/audit-runs?limit=8"),
      ]);
      setFindings(Array.isArray(fRes.items) ? fRes.items : []);
      setTotal(Number(fRes.total || 0));
      setOpenBlocking(Number(fRes.open_blocking_count || 0));
      setOpenWarning(Number(fRes.open_warning_count || 0));
      setAuditRuns(Array.isArray(aRes.items) ? aRes.items : []);
    } catch (err) {
      setErrorMsg(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, scopeFilter, severityFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const activeRun = auditRuns.find((r) => r.status === "running" || r.status === "queued");
  useEffect(() => {
    if (!activeRun) return;
    const t = setInterval(() => {
      void loadAll();
    }, 4000);
    return () => clearInterval(t);
  }, [activeRun, loadAll]);

  const handleStartAudit = async (mode: "deterministic_only" | "multimodal_suspicious" | "multimodal_full") => {
    setStartingMode(mode);
    setErrorMsg(null);
    try {
      await api("/verification/audit-runs", {
        method: "POST",
        body: JSON.stringify({
          mode,
          max_sessions: mode === "multimodal_full" ? 200 : 25,
          pace_seconds: 1.5,
        }),
      });
      await loadAll();
    } catch (err) {
      setErrorMsg(apiErrorMessage(err));
    } finally {
      setStartingMode(null);
    }
  };

  const handleCancelRun = async (runId: string) => {
    setCancellingRunId(runId);
    setErrorMsg(null);
    try {
      await api(`/verification/audit-runs/${encodeURIComponent(runId)}/cancel`, { method: "POST" });
      await loadAll();
    } catch (err) {
      setErrorMsg(apiErrorMessage(err));
    } finally {
      setCancellingRunId(null);
    }
  };

  const handleResolve = async (findingId: string, action: string) => {
    setResolvingKey(`${findingId}:${action}`);
    setErrorMsg(null);
    try {
      await api(`/verification/findings/${encodeURIComponent(findingId)}/resolve`, {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      await loadAll();
    } catch (err) {
      setErrorMsg(apiErrorMessage(err));
    } finally {
      setResolvingKey(null);
    }
  };

  const latestRun = auditRuns[0];

  return (
    <div className="space-y-5">
      {errorMsg ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 px-4 py-2.5 bg-red-50 border border-red-300 rounded-[var(--rl-radius-md)] text-xs text-red-900"
        >
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="font-semibold underline">
            Dismiss
          </button>
        </div>
      ) : null}

      {/* Summary KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-4 bg-white border border-[var(--rl-border)] rounded-[var(--rl-radius-md)]">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Open Blocking Holds
          </div>
          <div className="mt-1 flex items-center gap-2 text-2xl font-bold text-red-700">
            <ShieldWarning size={22} weight="bold" />
            <span>{openBlocking}</span>
          </div>
        </div>
        <div className="p-4 bg-white border border-[var(--rl-border)] rounded-[var(--rl-radius-md)]">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Open Value Warnings
          </div>
          <div className="mt-1 flex items-center gap-2 text-2xl font-bold text-amber-700">
            <Warning size={22} weight="bold" />
            <span>{openWarning}</span>
          </div>
        </div>
        <div className="p-4 bg-white border border-[var(--rl-border)] rounded-[var(--rl-radius-md)]">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Filtered Findings
          </div>
          <div className="mt-1 flex items-center gap-2 text-2xl font-bold text-[var(--rl-text)]">
            <ShieldCheck size={22} weight="bold" className="text-emerald-600" />
            <span>{total}</span>
          </div>
        </div>
        <div className="p-4 bg-white border border-[var(--rl-border)] rounded-[var(--rl-radius-md)]">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Latest Purity Audit
          </div>
          <div className="mt-1 text-xs font-semibold text-[var(--rl-text)]">
            {latestRun
              ? `${latestRun.mode} (${latestRun.status}) — ${latestRun.processed_count}/${latestRun.total_targets}`
              : "No audit runs yet"}
          </div>
        </div>
      </div>

      {/* Read-Only Purity Audit Controls */}
      <div className="p-4 bg-white border border-[var(--rl-border)] rounded-[var(--rl-radius-md)] space-y-3">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-[var(--rl-text)] flex items-center gap-2">
              <Robot size={18} weight="bold" />
              <span>Read-Only Historical Purity Audit</span>
            </h2>
            <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
              Audits existing customers, tenures, comparison entries, and PDF drafts read-only without changing production records.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!canStartAudit || startingMode !== null || Boolean(activeRun)}
              onClick={() => handleStartAudit("deterministic_only")}
              className="text-xs h-8"
            >
              {startingMode === "deterministic_only" ? "Scanning DB..." : "Run Full DB Purity Scan"}
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={!canStartAudit || startingMode !== null || Boolean(activeRun)}
              onClick={() => handleStartAudit("multimodal_suspicious")}
              className="text-xs h-8"
            >
              {startingMode === "multimodal_suspicious" ? "Starting..." : "Run AI Vision Audit (25 Flagged)"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!canStartAudit || startingMode !== null || Boolean(activeRun)}
              onClick={() => handleStartAudit("multimodal_full")}
              className="text-xs h-8"
            >
              {startingMode === "multimodal_full" ? "Starting..." : "Run Paced AI Sweep (200)"}
            </Button>
          </div>
        </div>

        {activeRun ? (
          <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-blue-50 border border-blue-200 rounded-[var(--rl-radius-sm)] text-xs text-blue-950">
            <div className="flex items-center gap-2">
              <ArrowsClockwise size={15} className="animate-spin shrink-0" />
              <span>
                Running <strong>{activeRun.mode}</strong>: {activeRun.processed_count}/{activeRun.total_targets} checked ({activeRun.findings_count} findings, {activeRun.error_count} errors)
              </span>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={cancellingRunId === activeRun.id}
              onClick={() => handleCancelRun(activeRun.id)}
              className="text-xs h-7 px-2.5 border-blue-300 bg-white"
            >
              <StopCircle size={14} className="mr-1" />
              {cancellingRunId === activeRun.id ? "Stopping..." : "Cancel"}
            </Button>
          </div>
        ) : null}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 bg-white p-3 border border-[var(--rl-border)] rounded-[var(--rl-radius-md)] text-xs">
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="border border-[var(--rl-border)] rounded px-2.5 py-1.5 bg-white"
        >
          <option value="open">Status: Open</option>
          <option value="resolved">Status: Resolved</option>
          <option value="auto_applied">Status: Auto-Upgraded</option>
          <option value="dismissed">Status: Dismissed</option>
          <option value="all">Status: All</option>
        </select>
        <select
          aria-label="Filter by scope"
          value={scopeFilter}
          onChange={(e) => setScopeFilter(e.target.value)}
          className="border border-[var(--rl-border)] rounded px-2.5 py-1.5 bg-white"
        >
          <option value="all">Scope: All</option>
          <option value="upload_gate">Upload AI Gate</option>
          <option value="workspace_input">Quotation Workspace Input</option>
          <option value="comparison_input">Comparison Workspace Input</option>
          <option value="ledger_input">Ledger Input</option>
          <option value="historical_audit">Historical Purity Audit</option>
        </select>
        <select
          aria-label="Filter by severity"
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="border border-[var(--rl-border)] rounded px-2.5 py-1.5 bg-white"
        >
          <option value="all">Severity: All</option>
          <option value="blocking">Blocking</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
        </select>
        <Button type="button" variant="secondary" size="sm" onClick={() => void loadAll()} className="ml-auto text-xs h-8">
          <ArrowsClockwise size={14} className="mr-1" />
          Refresh
        </Button>
      </div>

      {/* Findings List */}
      {loading ? (
        <div className="p-8 text-center text-xs text-[var(--rl-text-muted)]">Loading verification queue...</div>
      ) : findings.length === 0 ? (
        <div className="p-8 bg-white border border-[var(--rl-border)] rounded-[var(--rl-radius-md)] text-center space-y-1">
          <CheckCircle size={28} weight="fill" className="mx-auto text-emerald-600" />
          <div className="text-sm font-semibold">No matching findings</div>
          <div className="text-xs text-[var(--rl-text-muted)]">All checked records satisfy identity, BRN, and math gates.</div>
        </div>
      ) : (
        <div className="space-y-3">
          {findings.map((f) => (
            <div
              key={f.id}
              className={`p-4 bg-white border rounded-[var(--rl-radius-md)] space-y-2.5 ${
                f.severity === "blocking" && f.status === "open"
                  ? "border-red-300"
                  : f.severity === "warning" && f.status === "open"
                  ? "border-amber-300"
                  : "border-[var(--rl-border)]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span
                    className={`px-2 py-0.5 rounded font-bold uppercase ${
                      f.severity === "blocking"
                        ? "bg-red-100 text-red-900"
                        : f.severity === "warning"
                        ? "bg-amber-100 text-amber-900"
                        : "bg-emerald-100 text-emerald-900"
                    }`}
                  >
                    {f.severity}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-neutral-100 font-mono text-neutral-700">
                    {f.conflict_type}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-neutral-100 text-neutral-600">{f.scope}</span>
                </div>
                <div className="flex items-center gap-3 text-xs">
                  {f.session_id ? (
                    <Link href={`/sessions/${f.session_id}` as Route} className="font-semibold text-blue-700 underline">
                      Open Session
                    </Link>
                  ) : null}
                  {f.tenure_id ? (
                    <Link href={`/comparison?tenure_id=${f.tenure_id}` as Route} className="font-semibold text-blue-700 underline">
                      Open Comparison
                    </Link>
                  ) : null}
                </div>
              </div>

              <div className="text-sm font-semibold text-[var(--rl-text)]">{f.summary}</div>

              {f.evidence?.pdf_value || f.evidence?.extracted_value || f.evidence?.db_value ? (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 p-2.5 bg-neutral-50 rounded border border-[var(--rl-border)] text-xs">
                  <div>
                    <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">PDF Source</div>
                    <div className="font-mono break-words">{f.evidence?.pdf_value || "—"}</div>
                  </div>
                  <div>
                    <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Input / Extracted</div>
                    <div className="font-mono break-words">{f.evidence?.extracted_value || "—"}</div>
                  </div>
                  <div>
                    <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Ledger Database</div>
                    <div className="font-mono break-words">{f.evidence?.db_value || "—"}</div>
                  </div>
                </div>
              ) : null}

              {f.status === "open" ? (
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {(() => {
                    const allowed = getAllowedActions(f);
                    return (
                      <>
                        {allowed.includes("link_same_company_proceed") ? (
                          <Button
                            type="button"
                            variant="primary"
                            size="sm"
                            disabled={resolvingKey !== null}
                            onClick={() => handleResolve(f.id, "link_same_company_proceed")}
                            className="text-xs h-7 px-2.5"
                            title="Same legal company: link both Old and New SSM BRNs onto one account and proceed to ledger"
                          >
                            {resolvingKey === `${f.id}:link_same_company_proceed`
                              ? "Linking..."
                              : "Same Company — Link Both BRNs & Proceed"}
                          </Button>
                        ) : null}
                        {allowed.includes("use_pdf_identity") ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={resolvingKey !== null}
                            onClick={() => handleResolve(f.id, "use_pdf_identity")}
                            className="text-xs h-7 px-2.5"
                          >
                            Use PDF Identity
                          </Button>
                        ) : null}
                        {allowed.includes("keep_existing_ledger") ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={resolvingKey !== null}
                            onClick={() => handleResolve(f.id, "keep_existing_ledger")}
                            className="text-xs h-7 px-2.5"
                          >
                            Keep Existing Ledger
                          </Button>
                        ) : null}
                        {allowed.includes("keep_separate") ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={resolvingKey !== null}
                            onClick={() => handleResolve(f.id, "keep_separate")}
                            className="text-xs h-7 px-2.5 border-red-300 text-red-900 hover:bg-red-100"
                            title="Creates a separate company account — only use if genuinely different legal entity"
                          >
                            {resolvingKey === `${f.id}:keep_separate` ? "Saving..." : "Keep Separate Customer"}
                          </Button>
                        ) : null}
                        {allowed.includes("apply_brn_split") ? (
                          <Button
                            type="button"
                            variant="primary"
                            size="sm"
                            disabled={resolvingKey !== null}
                            onClick={() => handleResolve(f.id, "apply_brn_split")}
                            className="text-xs h-7 px-2.5"
                          >
                            {resolvingKey === `${f.id}:apply_brn_split` ? "Splitting..." : "Apply BRN Split"}
                          </Button>
                        ) : null}
                        {allowed.includes("merge_into_primary") ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={resolvingKey !== null}
                            onClick={() => handleResolve(f.id, "merge_into_primary")}
                            className="text-xs h-7 px-2.5"
                          >
                            Merge Accounts
                          </Button>
                        ) : null}
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={resolvingKey !== null}
                          onClick={() => handleResolve(f.id, "dismiss")}
                          className="text-xs h-7 px-2"
                        >
                          Dismiss
                        </Button>
                      </>
                    );
                  })()}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
