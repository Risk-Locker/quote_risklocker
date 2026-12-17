"use client";

import { useState } from "react";
import { Check, CheckCircle, Copy, ListChecks, Sparkle, WarningCircle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import type { WorkspaceLayoutProps } from "../types";

export function ViewExecutiveBrief({
  session,
  sampleMode,
  runningCompare,
  onRunCompare,
}: WorkspaceLayoutProps) {
  const { toast } = useToast();
  const [copied, setCopied] = useState(false);
  const aiComp = session.comparison_summary?.ai_comparison || null;
  const metrics = session.comparison_summary?.metrics || [];

  async function copyDraft(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      toast("Client update draft copied.", "success");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast("Could not copy draft.", "error");
    }
  }

  if (session.ready_count < 2) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-2">
        <div className="text-[14px] font-bold text-[var(--rl-text-strong)]">Executive Brief needs 2+ extracted PDFs</div>
        <p className="text-[12.5px] text-[var(--rl-text-muted)] max-w-md mx-auto">
          Upload and extract at least two PDFs in <strong>Side-by-Side</strong> to generate a one-page renewal summary and client draft.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-4 flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 flex-1 min-w-[240px]">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
            Executive Renewal Brief
          </div>
          <p className="text-[13.5px] font-medium text-[#111318] leading-relaxed text-pretty">
            {aiComp?.executive_verdict || "Click Run AI Review to generate your one-page executive verdict, pros/cons, and client update draft."}
          </p>
        </div>
        {!sampleMode && (
          <Button
            size="sm"
            variant="primary"
            loading={runningCompare || session.comparison_status === "running"}
            icon={<Sparkle size={13} weight="bold" />}
            onClick={onRunCompare}
          >
            {aiComp ? "Refresh Brief" : "Run AI Review"}
          </Button>
        )}
      </div>

      {metrics.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {metrics.map((m, idx) => (
            <div key={idx} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-3 shadow-sm">
              <div className="text-[11px] font-semibold text-[var(--rl-text-muted)]">
                {m.pair} · {m.label}
              </div>
              <div className="mt-1 font-mono text-[15px] font-bold text-[var(--rl-text-strong)]">
                {m.right_formatted}
              </div>
              <div className="mt-0.5 font-mono text-[11.5px] text-[var(--rl-text-muted)]">
                Diff: {m.delta_formatted}
                {m.delta_pct !== null ? ` (${m.delta_pct > 0 ? "+" : ""}${m.delta_pct}%)` : ""}
              </div>
            </div>
          ))}
        </div>
      )}

      {aiComp && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4 space-y-2">
            <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
              <CheckCircle size={14} weight="fill" className="text-[var(--rl-success)]" />
              What Got Better
            </div>
            {aiComp.whats_better && aiComp.whats_better.length > 0 ? (
              <ul className="list-disc pl-4 space-y-1 text-[12.5px] text-[var(--rl-text)]">
                {aiComp.whats_better.map((x, i) => <li key={i}>{x}</li>)}
              </ul>
            ) : (
              <p className="text-[12px] text-[var(--rl-text-muted)]">No new improvements flagged.</p>
            )}
          </div>

          <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-[#f8f9fb] p-4 space-y-2">
            <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wider text-[#111318]">
              <WarningCircle size={14} weight="fill" className="text-amber-600" />
              Watch Out / Narrowed
            </div>
            {aiComp.whats_worse_or_risky && aiComp.whats_worse_or_risky.length > 0 ? (
              <ul className="list-disc pl-4 space-y-1 text-[12.5px] text-[#111318]">
                {aiComp.whats_worse_or_risky.map((x, i) => <li key={i}>{x}</li>)}
              </ul>
            ) : (
              <p className="text-[12px] text-[#64748b]">No major restrictions flagged.</p>
            )}
          </div>
        </div>
      )}

      {aiComp && aiComp.broker_action_items && aiComp.broker_action_items.length > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2">
          <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            <ListChecks size={15} weight="bold" />
            Broker Action Checklist
          </div>
          <ul className="list-disc pl-4 space-y-1 text-[12.5px] text-[var(--rl-text-strong)]">
            {aiComp.broker_action_items.map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        </div>
      )}

      {aiComp?.client_summary_draft && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
              Ready-to-Send Client Summary
            </span>
            <Button
              size="sm"
              variant="secondary"
              icon={copied ? <Check size={13} weight="bold" /> : <Copy size={13} weight="bold" />}
              onClick={() => copyDraft(aiComp.client_summary_draft || "")}
            >
              {copied ? "Copied" : "Copy Message"}
            </Button>
          </div>
          <pre className="whitespace-pre-wrap font-sans text-[12.5px] text-[var(--rl-text)] leading-relaxed rounded border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3">
            {aiComp.client_summary_draft}
          </pre>
        </div>
      )}
    </div>
  );
}
