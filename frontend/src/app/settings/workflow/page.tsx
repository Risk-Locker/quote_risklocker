"use client";

import { useCallback, useEffect, useState } from "react";
import { ShieldCheck, SlidersHorizontal } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import {
  setSharedWorkflowPolicy,
  type WorkflowPolicyResponse,
} from "@/components/subagents/useSubagentWorkspaceGate";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatMalaysiaDateTime } from "@/lib/date-format";

export default function SettingsWorkflowPage() {
  const { toast } = useToast();
  const [policy, setPolicy] = useState<WorkflowPolicyResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadPolicy = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api<WorkflowPolicyResponse>("/settings/workflow-policy");
      setPolicy(res);
      setSharedWorkflowPolicy(res.require_subagent_before_workspace, res.updated_at ?? null);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPolicy();
  }, [loadPolicy]);

  async function handleToggleGate() {
    if (!policy || saving || !policy.can_edit) return;
    const nextValue = !policy.require_subagent_before_workspace;
    setSaving(true);
    setError(null);
    try {
      const updated = await api<WorkflowPolicyResponse>("/settings/workflow-policy", {
        method: "PUT",
        body: JSON.stringify({
          require_subagent_before_workspace: nextValue,
        }),
      });
      setPolicy(updated);
      setSharedWorkflowPolicy(updated.require_subagent_before_workspace, updated.updated_at ?? null);
      toast(
        updated.require_subagent_before_workspace
          ? "Subagent gate enabled before Quotation Workspace."
          : "Subagent gate disabled — Quotation Workspace is freely accessible.",
        "success"
      );
    } catch (err) {
      const msg = apiErrorMessage(err);
      setError(msg);
      toast(msg, "error");
    } finally {
      setSaving(false);
    }
  }

  const enabled = Boolean(policy?.require_subagent_before_workspace);
  const canEdit = Boolean(policy?.can_edit);

  return (
    <AppShell>
      <section className="grid gap-6">
        <div>
          <h1 className="text-[30px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Workflow
          </h1>
          <p className="text-[14px] text-[var(--rl-text-muted)]">
            Configure workspace entry gates and operational policies across teams.
          </p>
        </div>

        <SettingsNav />

        {error ? (
          <div
            role="alert"
            className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]"
          >
            {error}
          </div>
        ) : null}

        {loading && !policy ? (
          <PageLoading />
        ) : (
          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="p-5 grid gap-4">
              <div className="flex items-start justify-between gap-4">
                <div className="flex items-start gap-3">
                  <div className="mt-0.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-2 text-[var(--rl-text-strong)]">
                    <SlidersHorizontal size={20} weight="bold" />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold text-[var(--rl-text-strong)]">
                        Require Subagent Before Quotation Workspace
                      </h2>
                      <Badge variant={enabled ? "warning" : "default"}>
                        {enabled ? "On · Strict Gate" : "Off · Free Access"}
                      </Badge>
                    </div>
                    <p className="mt-1 text-[13px] text-[var(--rl-text-muted)] leading-relaxed">
                      Controls whether live sessions require a Subagent (or Individual) assignment
                      before staff can open the Quotation Workspace or export quotations.
                    </p>
                  </div>
                </div>

                <button
                  type="button"
                  role="switch"
                  aria-checked={enabled}
                  aria-label="Require Subagent Before Quotation Workspace"
                  disabled={saving || !canEdit}
                  onClick={() => void handleToggleGate()}
                  className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[var(--rl-radius-sm)] border transition-colors ${
                    enabled
                      ? "border-[var(--rl-red)] bg-[var(--rl-red)]"
                      : "border-[var(--rl-border)] bg-neutral-200"
                  } ${saving || !canEdit ? "opacity-55 cursor-not-allowed" : "cursor-pointer"}`}
                >
                  <span
                    className={`inline-block h-4 w-4 rounded-[4px] bg-white shadow-xs transition-transform ${
                      enabled ? "translate-x-5" : "translate-x-1"
                    }`}
                  />
                </button>
              </div>

              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3.5 grid gap-2 text-[12px] text-[var(--rl-text)]">
                <div className="flex items-start gap-2">
                  <ShieldCheck size={16} weight="bold" className="mt-0.5 shrink-0 text-[var(--rl-text-strong)]" />
                  <div>
                    <span className="font-bold text-[var(--rl-text-strong)]">When Off (Default):</span>{" "}
                    Staff can enter the Quotation Workspace and export quotations immediately without
                    being blocked. Manual Subagent assignment remains available anytime in Ledger,
                    Comparison, Sessions, Staging, and Workspace.
                  </div>
                </div>
                <div className="pl-6">
                  <span className="font-bold text-[var(--rl-text-strong)]">When On:</span>{" "}
                  Opening or exporting a live Quotation Workspace prompts for a Subagent (or
                  Individual) assignment across Ledger, Comparison, Sessions, Staging, and Review.
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--rl-border)] pt-3 text-[11px] text-[var(--rl-text-muted)]">
                <span>
                  {!canEdit
                    ? "Only Administrators can change workflow policy settings."
                    : saving
                    ? "Saving workflow policy..."
                    : "Applies immediately across all active sessions and tabs."}
                </span>
                {policy?.updated_at ? (
                  <span>
                    Updated {formatMalaysiaDateTime(policy.updated_at)}
                  </span>
                ) : null}
              </div>
            </Card>
          </div>
        )}
      </section>
    </AppShell>
  );
}
