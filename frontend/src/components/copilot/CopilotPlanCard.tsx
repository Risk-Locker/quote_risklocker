"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowSquareOut,
  Check,
  CheckSquare,
  DownloadSimple,
  FileArchive,
  Prohibit,
  ShieldCheck,
  Square,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, API_BASE } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import type { CopilotActionPlan } from "./types";

function formatVal(val: unknown): string {
  if (val === null || val === undefined || val === "") return "—";
  if (typeof val === "object") {
    try {
      return JSON.stringify(val);
    } catch {
      return String(val);
    }
  }
  return String(val);
}

export function CopilotPlanCard({
  plan: initialPlan,
  readOnly = false,
  onNavigateDeepLink,
}: {
  plan: CopilotActionPlan;
  readOnly?: boolean;
  onNavigateDeepLink?: () => void;
}) {
  const [plan, setPlan] = useState<CopilotActionPlan>(initialPlan);
  const [selected, setSelected] = useState<Set<string>>(() => {
    const init = new Set<string>();
    for (const it of initialPlan.items || []) {
      if (it.checked_by_default !== false) {
        init.add(it.item_id);
      }
    }
    return init;
  });
  const [busy, setBusy] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const isPending = plan.status === "pending";
  const itemResults = plan.execution_result?.item_results || {};
  const producedArtifacts = plan.execution_result?.artifacts || [];

  const allIds = useMemo(() => (plan.items || []).map((i) => i.item_id), [plan.items]);
  const selectedCount = selected.size;

  function toggleOne(id: string) {
    if (!isPending || readOnly) return;
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleAll() {
    if (!isPending || readOnly) return;
    if (selected.size === allIds.length) {
      setSelected(new Set());
    } else {
      setSelected(new Set(allIds));
    }
  }

  async function handleExecute(reject: boolean) {
    if (!isPending || readOnly || busy) return;
    if (!reject && selectedCount === 0) {
      setErrMsg("Select at least one checkbox to approve.");
      return;
    }
    setBusy(true);
    setErrMsg(null);
    try {
      const res = await api<{ plan: CopilotActionPlan }>(`/copilot/plans/${plan.plan_id}/execute`, {
        method: "POST",
        body: JSON.stringify({
          approved_item_ids: reject ? [] : Array.from(selected),
          reject,
        }),
      });
      if (res?.plan) {
        setPlan(res.plan);
      }
    } catch (err) {
      setErrMsg(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDownloadArtifact(urlPath: string, filename: string) {
    const url = urlPath.startsWith("/api/") ? urlPath : `${API_BASE}${urlPath}`;
    const res = await fetch(url, { credentials: "include" });
    if (!res.ok) {
      setErrMsg(`Download failed (${res.status})`);
      return;
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  }

  const statusVariant =
    plan.status === "applied"
      ? "success"
      : plan.status === "rejected" || plan.status === "failed"
      ? "danger"
      : "default";

  return (
    <Card className="p-3.5 border border-[var(--rl-border)] bg-neutral-50/70 flex flex-col gap-3">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2 min-w-0">
          <ShieldCheck size={18} weight="fill" className="text-[var(--rl-black)] shrink-0 mt-0.5" />
          <div className="min-w-0">
            <div className="text-xs font-bold text-[var(--rl-text-strong)]">{plan.title}</div>
            {plan.summary && (
              <p className="text-[11px] text-[var(--rl-text-muted)] mt-0.5 leading-relaxed">{plan.summary}</p>
            )}
          </div>
        </div>
        <Badge variant={statusVariant} className="text-[10px] uppercase tracking-wide shrink-0">
          {plan.status.replace(/_/g, " ")}
        </Badge>
      </div>

      {/* Selection controls */}
      {isPending && !readOnly && (
        <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--rl-text-muted)] border-y border-neutral-200 py-1.5">
          <button
            type="button"
            onClick={toggleAll}
            className="inline-flex items-center gap-1.5 font-semibold text-[var(--rl-text-strong)] hover:underline cursor-pointer"
          >
            {selectedCount === allIds.length ? <CheckSquare size={14} weight="fill" /> : <Square size={14} />}
            <span>{selectedCount === allIds.length ? "Deselect All" : "Select All"}</span>
          </button>
          <span className="font-mono">
            {selectedCount} / {allIds.length} selected
          </span>
        </div>
      )}

      {/* Side-by-Side Comparison & Evidence Table */}
      <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white overflow-x-auto max-h-[380px]">
        <table className="w-full text-left text-[11px] border-collapse">
          <thead className="sticky top-0 z-10 bg-neutral-50 border-b border-[var(--rl-border)] text-[var(--rl-text-muted)] uppercase text-[10px]">
            <tr>
              <th className="px-2.5 py-2 w-8">Pick</th>
              <th className="px-2.5 py-2">Target / Field</th>
              <th className="px-2.5 py-2">Current Value</th>
              <th className="px-2.5 py-2">Proposed Value</th>
              <th className="px-2.5 py-2">Evidence &amp; Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100">
            {(plan.items || []).map((item) => {
              const checked = selected.has(item.item_id);
              const res = itemResults[item.item_id];
              return (
                <tr key={item.item_id} className={checked && isPending ? "bg-emerald-50/20" : "hover:bg-neutral-50/60"}>
                  <td className="px-2.5 py-2 align-top">
                    <button
                      type="button"
                      disabled={!isPending || readOnly}
                      onClick={() => toggleOne(item.item_id)}
                      className="text-[var(--rl-text-strong)] disabled:opacity-50 cursor-pointer disabled:cursor-default"
                      aria-label={`Select ${item.label}`}
                    >
                      {checked ? <CheckSquare size={15} weight="fill" /> : <Square size={15} />}
                    </button>
                  </td>
                  <td className="px-2.5 py-2 align-top min-w-[150px]">
                    <div className="font-semibold text-[var(--rl-text-strong)]">{item.label}</div>
                    {item.field && (
                      <div className="text-[10px] font-mono text-[var(--rl-text-muted)]">{item.field}</div>
                    )}
                    {item.reason && (
                      <div className="text-[10px] text-[var(--rl-text-muted)] mt-0.5">{item.reason}</div>
                    )}
                  </td>
                  <td className="px-2.5 py-2 align-top text-rose-700 font-mono break-all max-w-[180px]">
                    {formatVal(item.current_value)}
                  </td>
                  <td className="px-2.5 py-2 align-top text-emerald-800 font-semibold font-mono break-all max-w-[180px]">
                    {formatVal(item.proposed_value)}
                  </td>
                  <td className="px-2.5 py-2 align-top min-w-[140px]">
                    <div className="flex flex-col gap-1">
                      {(item.evidence_links || []).map((lnk, lIdx) => {
                        const isApi = lnk.href.startsWith("/api/");
                        if (isApi) {
                          return (
                            <a
                              key={lIdx}
                              href={lnk.href}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-[10px] font-semibold text-blue-700 hover:underline"
                            >
                              <span>{lnk.label}</span>
                              <ArrowSquareOut size={10} weight="bold" />
                            </a>
                          );
                        }
                        return (
                          <Link
                            key={lIdx}
                            href={lnk.href as Route}
                            onClick={() => onNavigateDeepLink?.()}
                            className="inline-flex items-center gap-1 text-[10px] font-semibold text-blue-700 hover:underline"
                          >
                            <span>{lnk.label}</span>
                            <ArrowSquareOut size={10} weight="bold" />
                          </Link>
                        );
                      })}
                      {res && (
                        <span
                          className={`inline-flex items-center gap-1 text-[10px] font-semibold ${
                            res.status === "applied"
                              ? "text-emerald-700"
                              : res.status === "failed"
                              ? "text-rose-700"
                              : "text-neutral-500"
                          }`}
                        >
                          {res.status === "applied" && <Check size={11} weight="bold" />}
                          {res.status}
                          {res.error ? `: ${res.error}` : ""}
                        </span>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {errMsg && (
        <div role="alert" className="flex items-center gap-1.5 rounded bg-rose-50 border border-rose-200 px-2.5 py-1.5 text-[11px] text-rose-700">
          <WarningCircle size={13} weight="fill" className="shrink-0" />
          <span>{errMsg}</span>
        </div>
      )}

      {/* Produced Artifacts (e.g., approved ZIP bundle) */}
      {producedArtifacts.length > 0 && (
        <div className="flex flex-col gap-1.5">
          {producedArtifacts.map((art) => (
            <div
              key={art.id}
              className="rounded-[var(--rl-radius-sm)] border border-emerald-200 bg-emerald-50/70 px-3 py-2 flex items-center justify-between gap-2"
            >
              <div className="flex items-center gap-2 text-xs font-semibold text-emerald-950 min-w-0">
                <FileArchive size={16} weight="fill" className="text-emerald-700 shrink-0" />
                <span className="truncate">{art.filename}</span>
                <span className="text-[10px] font-mono text-emerald-800 shrink-0">
                  ({art.row_count} files · {(art.size_bytes / 1024).toFixed(1)} KB)
                </span>
              </div>
              <Button
                type="button"
                size="sm"
                onClick={() => handleDownloadArtifact(art.download_url, art.filename)}
                icon={<DownloadSimple size={12} weight="bold" />}
                className="h-7 text-[11px] shrink-0"
              >
                Download .{art.kind}
              </Button>
            </div>
          ))}
        </div>
      )}

      {/* Action Buttons */}
      {isPending && !readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            loading={busy}
            disabled={selectedCount === 0}
            onClick={() => handleExecute(false)}
            icon={<Check size={13} weight="bold" />}
            className="h-8 text-xs"
          >
            Approve Selected ({selectedCount})
          </Button>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => handleExecute(true)}
            icon={<Prohibit size={13} weight="bold" />}
            className="h-8 text-xs"
          >
            Reject Plan
          </Button>
        </div>
      )}
    </Card>
  );
}
