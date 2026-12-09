"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import { ArrowsClockwise, ShieldCheck, ShieldWarning, Warning } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";

export interface VerificationFindingItem {
  id: string;
  scope: string;
  status: string;
  severity: "blocking" | "warning" | "info";
  conflict_type: string;
  allowed_actions?: string[];
  session_id?: string | null;
  tenure_id?: string | null;
  customer_id?: string | null;
  candidate_customer_id?: string | null;
  summary: string;
  evidence?: {
    field?: string;
    pdf_value?: string;
    extracted_value?: string;
    db_value?: string;
  };
}

export function getAllowedActions(item: VerificationFindingItem): string[] {
  if (Array.isArray(item.allowed_actions) && item.allowed_actions.length > 0) {
    return item.allowed_actions;
  }
  if (item.conflict_type === "company_name_mismatch" || item.conflict_type === "brn_owner_collision") {
    return ["link_same_company_proceed", "use_pdf_identity", "keep_existing_ledger", "keep_separate", "dismiss"];
  }
  if (item.conflict_type === "duplicate_company_candidate") {
    return item.candidate_customer_id ? ["merge_into_primary", "dismiss"] : ["dismiss"];
  }
  if (item.conflict_type === "old_to_new_brn_upgrade") {
    return ["apply_brn_split", "dismiss"];
  }
  return ["dismiss"];
}

interface FindingsResponse {
  items: VerificationFindingItem[];
  total: number;
  open_blocking_count: number;
  open_warning_count: number;
}

export interface WorkspaceVerificationBarProps {
  tenureId?: string;
  sessionId?: string;
  scopeLabel?: string;
  compactSummary?: boolean;
  onChanged?: () => Promise<void> | void;
}

export function WorkspaceVerificationBar({
  tenureId,
  sessionId,
  scopeLabel = "Workspace",
  compactSummary = false,
  onChanged,
}: WorkspaceVerificationBarProps) {
  const [items, setItems] = useState<VerificationFindingItem[]>([]);
  const [blockingTotal, setBlockingTotal] = useState(0);
  const [warningTotal, setWarningTotal] = useState(0);
  const [loadingAction, setLoadingAction] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadFindings = useCallback(async () => {
    try {
      const params = new URLSearchParams({ status: "open", limit: "25" });
      if (tenureId) params.set("tenure_id", tenureId);
      if (sessionId) params.set("session_id", sessionId);
      const data = await api<FindingsResponse>(`/verification/findings?${params.toString()}`);
      setItems(Array.isArray(data.items) ? data.items : []);
      setBlockingTotal(Number(data.open_blocking_count || 0));
      setWarningTotal(Number(data.open_warning_count || 0));
    } catch {
      // Non-fatal background check; manual actions surface errors explicitly
    }
  }, [tenureId, sessionId]);

  useEffect(() => {
    void loadFindings();
  }, [loadFindings]);

  useEffect(() => {
    const onUpdated = () => {
      void loadFindings();
    };
    window.addEventListener("rl:verification-updated", onUpdated);
    return () => window.removeEventListener("rl:verification-updated", onUpdated);
  }, [loadFindings]);

  useRealtimeSync({
    scope: tenureId ? "comparison" : "ledger",
    resourceId: tenureId || "all",
    observerOnly: true,
    enabled: Boolean(tenureId || compactSummary),
    onRemoteUpdate: () => {
      void loadFindings();
    },
  });

  const handleResolve = async (findingId: string, action: string) => {
    setLoadingAction(`${findingId}:${action}`);
    setErrorMsg(null);
    try {
      await api(`/verification/findings/${encodeURIComponent(findingId)}/resolve`, {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      await loadFindings();
      if (onChanged) await onChanged();
    } catch (err) {
      setErrorMsg(apiErrorMessage(err));
    } finally {
      setLoadingAction(null);
    }
  };

  const handleVerifyNow = async () => {
    setVerifying(true);
    setErrorMsg(null);
    try {
      if (tenureId) {
        await api(`/verification/tenures/${encodeURIComponent(tenureId)}/verify`, { method: "POST" });
      } else if (sessionId) {
        await api(`/verification/sessions/${encodeURIComponent(sessionId)}/verify`, { method: "POST" });
      }
      await loadFindings();
      if (onChanged) await onChanged();
    } catch (err) {
      setErrorMsg(apiErrorMessage(err));
    } finally {
      setVerifying(false);
    }
  };

  if (compactSummary) {
    if (blockingTotal === 0 && warningTotal === 0 && !errorMsg) {
      return null;
    }
    return (
      <div
        role="status"
        className={`flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 rounded-[var(--rl-radius-md)] border text-xs ${
          blockingTotal > 0
            ? "bg-red-50 border-red-300 text-red-950"
            : "bg-amber-50 border-amber-300 text-amber-950"
        }`}
      >
        <div className="flex items-center gap-2.5">
          {blockingTotal > 0 ? (
            <ShieldWarning size={16} weight="bold" className="text-red-700 shrink-0" />
          ) : (
            <Warning size={16} weight="bold" className="text-amber-700 shrink-0" />
          )}
          <span>
            <strong>AI Verification Queue:</strong> {blockingTotal} blocking conflict(s) and {warningTotal} warning(s) flagged across workspaces.
          </span>
        </div>
        <Link
          href={"/verification" as Route}
          className="inline-flex items-center gap-1.5 font-semibold underline hover:opacity-80 shrink-0"
        >
          Open AI Verification Queue
        </Link>
      </div>
    );
  }

  const blockingItems = items.filter((f) => f.severity === "blocking");
  const warningItems = items.filter((f) => f.severity !== "blocking");
  const hasAny = items.length > 0;

  if (!hasAny && !errorMsg && !tenureId && !sessionId) {
    return null;
  }

  return (
    <div className="space-y-2 no-print print:hidden">
      {errorMsg ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 px-3.5 py-2 bg-red-50 border border-red-300 rounded-[var(--rl-radius-sm)] text-xs text-red-900"
        >
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="font-semibold underline">
            Dismiss
          </button>
        </div>
      ) : null}

      {hasAny ? (
        <div
          role="alert"
          className={`flex flex-col gap-2.5 p-3.5 rounded-[var(--rl-radius-md)] border ${
            blockingItems.length > 0
              ? "bg-red-50 border-red-300 text-red-950"
              : "bg-amber-50 border-amber-300 text-amber-950"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold">
              {blockingItems.length > 0 ? (
                <ShieldWarning size={16} weight="bold" className="text-red-700 shrink-0" />
              ) : (
                <Warning size={16} weight="bold" className="text-amber-700 shrink-0" />
              )}
              <span>
                {scopeLabel} Verification ({blockingItems.length} blocking, {warningItems.length} warnings)
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={verifying}
                onClick={handleVerifyNow}
                className="text-xs h-7 px-2.5 bg-white"
              >
                <ArrowsClockwise size={13} className="mr-1" />
                {verifying ? "Checking..." : "Re-check Values"}
              </Button>
              <Link
                href={"/verification" as Route}
                className="text-xs font-semibold underline px-1.5"
              >
                Review Queue
              </Link>
            </div>
          </div>

          {items.map((item) => (
            <div
              key={item.id}
              className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-2.5 bg-white/90 rounded-[var(--rl-radius-sm)] border border-black/10 text-xs"
            >
              <div className="space-y-0.5 min-w-0">
                <div className="font-semibold">{item.summary}</div>
                {item.evidence?.pdf_value || item.evidence?.extracted_value || item.evidence?.db_value ? (
                  <div className="flex flex-wrap gap-3 text-[11px] opacity-80">
                    {item.evidence?.pdf_value ? <span><strong>PDF:</strong> {item.evidence.pdf_value}</span> : null}
                    {item.evidence?.extracted_value ? <span><strong>Input:</strong> {item.evidence.extracted_value}</span> : null}
                    {item.evidence?.db_value ? <span><strong>Ledger DB:</strong> {item.evidence.db_value}</span> : null}
                  </div>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                {(() => {
                  const allowed = getAllowedActions(item);
                  return (
                    <>
                      {allowed.includes("link_same_company_proceed") ? (
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          disabled={loadingAction !== null}
                          onClick={() => handleResolve(item.id, "link_same_company_proceed")}
                          className="text-[11px] h-7 px-2.5"
                          title="Same legal company: preserve both Old and New SSM BRNs on one account and proceed to ledger"
                        >
                          {loadingAction === `${item.id}:link_same_company_proceed`
                            ? "Linking..."
                            : "Same Company — Link Both BRNs & Proceed"}
                        </Button>
                      ) : null}
                      {allowed.includes("keep_existing_ledger") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={loadingAction !== null}
                          onClick={() => handleResolve(item.id, "keep_existing_ledger")}
                          className="text-[11px] h-7 px-2"
                        >
                          Keep Ledger
                        </Button>
                      ) : null}
                      {allowed.includes("apply_brn_split") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={loadingAction !== null}
                          onClick={() => handleResolve(item.id, "apply_brn_split")}
                          className="text-[11px] h-7 px-2"
                        >
                          {loadingAction === `${item.id}:apply_brn_split` ? "Splitting..." : "Apply BRN Split"}
                        </Button>
                      ) : null}
                      {allowed.includes("keep_separate") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={loadingAction !== null}
                          onClick={() => handleResolve(item.id, "keep_separate")}
                          className="text-[11px] h-7 px-2 border-red-300 text-red-900 hover:bg-red-100"
                          title="Creates a separate company account — only use if this is a genuinely different legal entity"
                        >
                          {loadingAction === `${item.id}:keep_separate` ? "Saving..." : "Keep Separate"}
                        </Button>
                      ) : null}
                      {allowed.includes("merge_into_primary") ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={loadingAction !== null}
                          onClick={() => handleResolve(item.id, "merge_into_primary")}
                          className="text-[11px] h-7 px-2"
                        >
                          Merge Accounts
                        </Button>
                      ) : null}
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={loadingAction !== null}
                        onClick={() => handleResolve(item.id, "dismiss")}
                        className="text-[11px] h-7 px-2"
                      >
                        {loadingAction === `${item.id}:dismiss` ? "..." : "Dismiss"}
                      </Button>
                    </>
                  );
                })()}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="flex items-center justify-between gap-2 px-3 py-1.5 bg-emerald-50/80 border border-emerald-200 rounded-[var(--rl-radius-sm)] text-[11px] text-emerald-900">
          <div className="flex items-center gap-1.5">
            <ShieldCheck size={14} weight="fill" className="text-emerald-600 shrink-0" />
            <span className="font-medium">{scopeLabel}: values &amp; cross-workspace parity verified</span>
          </div>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={verifying}
            onClick={handleVerifyNow}
            className="text-[11px] h-6 px-2 bg-white border-emerald-200 text-emerald-900"
          >
            {verifying ? "Checking..." : "Verify Values Now"}
          </Button>
        </div>
      )}
    </div>
  );
}
