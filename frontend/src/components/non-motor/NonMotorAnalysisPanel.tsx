"use client";

import { useState } from "react";
import {
  Check,
  CheckCircle,
  Copy,
  ListChecks,
  Question,
  Sparkle,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { formatClock, useElapsedSeconds } from "./workspace/progress-primitives";
import {
  SLOT_META,
  type NonMotorPdfInspectOptions,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "./types";

type NonMotorAnalysisPanelProps = {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  runningCompare: boolean;
  onRunCompare: () => void;
  onFocusLabel: (label: string | null) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
  onClose?: () => void;
};

export function NonMotorAnalysisPanel({
  session,
  sampleMode,
  runningCompare,
  onRunCompare,
  onFocusLabel,
  onInspectPage,
  onClose,
}: NonMotorAnalysisPanelProps) {
  const { toast } = useToast();
  const [copiedDraft, setCopiedDraft] = useState(false);

  const aiComp = session.comparison_summary?.ai_comparison || null;
  const compStatus = session.comparison_status || "idle";
  const isRunning = compStatus === "running" || runningCompare;
  const elapsed = useElapsedSeconds(
    session.comparison_meta?.progress?.started_at || session.updated_at,
    isRunning,
  );

  async function handleCopyDraft(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedDraft(true);
      toast("Client update draft copied.", "success");
      setTimeout(() => setCopiedDraft(false), 1800);
    } catch {
      toast("Could not copy to clipboard.", "error");
    }
  }

  return (
    <div className="flex flex-col h-full bg-[var(--rl-surface)]">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-[#d8dae0] px-3.5 py-2.5 bg-[#f4f5f7] shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <Sparkle size={15} weight="fill" className="text-[#111318] shrink-0" />
          <span className="text-[12.5px] font-bold text-[#111318] truncate">
            AI Underwriter Audit
          </span>
          {session.comparison_meta?.duration_seconds ? (
            <span className="font-mono text-[10.5px] text-[#64748b] tabular-nums">
              ({Math.round(session.comparison_meta.duration_seconds)}s)
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {!sampleMode && session.ready_count >= 2 && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loading={isRunning}
              onClick={onRunCompare}
            >
              {aiComp ? "Refresh" : "Run Review"}
            </Button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Hide AI Review"
              title="Hide AI Review"
              className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
            >
              <X size={14} weight="bold" />
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto overscroll-contain p-3.5 space-y-4">
        {session.ready_count < 2 ? (
          <div className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-4 text-[12px] text-[var(--rl-text-muted)] space-y-2">
            <div className="font-bold text-[var(--rl-text-strong)]">Extract 2+ PDFs for AI Review</div>
            <p className="leading-relaxed">
              Once at least two documents (e.g., <strong>Existing Policy</strong> and{" "}
              <strong>Renewal Quote</strong>) finish extracting, AI Review will highlight what got better,
              what got worse, missing info, action items, and a ready-to-send client draft.
            </p>
          </div>
        ) : (
          <>
            {isRunning && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/30 bg-[var(--rl-red-light)]/50 p-3 flex items-center justify-between gap-2 text-[12px] text-[var(--rl-text-strong)]">
                <div className="flex items-center gap-2 min-w-0">
                  <Spinner size={15} className="text-[var(--rl-red)] shrink-0" />
                  <span className="truncate">
                    {session.comparison_meta?.progress?.stage_label || "Comparing policies & writing review…"}
                  </span>
                </div>
                <span className="font-mono text-[11px] font-bold shrink-0">{formatClock(elapsed)}</span>
              </div>
            )}

            {compStatus === "failed" && session.comparison_error && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] p-3 text-[12px] text-[var(--rl-red)]">
                {session.comparison_error}
              </div>
            )}

            {aiComp?.executive_verdict && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/70 p-3 space-y-1">
                <div className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  Quick Verdict
                </div>
                <p className="text-[12.5px] text-[var(--rl-text-strong)] leading-relaxed">
                  {aiComp.executive_verdict}
                </p>
              </div>
            )}

            {aiComp && Array.isArray(aiComp.whats_better) && aiComp.whats_better.length > 0 && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-3 space-y-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                  <CheckCircle size={13} weight="fill" className="text-[var(--rl-success)]" />
                  What Got Better ({aiComp.whats_better.length})
                </div>
                <ul className="space-y-1 text-[12px] text-[var(--rl-text)] list-disc pl-4">
                  {aiComp.whats_better.map((item, idx) => (
                    <li key={idx} className="leading-snug">{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {aiComp && Array.isArray(aiComp.whats_worse_or_risky) && aiComp.whats_worse_or_risky.length > 0 && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-3 space-y-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                  <WarningCircle size={13} weight="fill" className="text-[var(--rl-warning)]" />
                  Watch Out / Narrowed ({aiComp.whats_worse_or_risky.length})
                </div>
                <ul className="space-y-1 text-[12px] text-[var(--rl-text)] list-disc pl-4">
                  {aiComp.whats_worse_or_risky.map((item, idx) => (
                    <li key={idx} className="leading-snug">{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {aiComp && aiComp.crucial_findings.length > 0 && (
              <div className="space-y-2">
                <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  Must-Check Findings ({aiComp.crucial_findings.length})
                </div>
                {aiComp.crucial_findings.map((f) => (
                  <div
                    key={f.id}
                    onClick={() => {
                      onFocusLabel(f.target_label || null);
                      const firstCit = f.citations?.[0];
                      if (!sampleMode && firstCit && firstCit.page_number > 0) {
                        onInspectPage(firstCit.slot, firstCit.page_number, {
                          query: f.found_in_target || firstCit.label || f.title,
                          fallbackQuery: firstCit.label || f.title,
                          label: f.title,
                          tone: f.severity === "info" ? "info" : "diff",
                        });
                      }
                    }}
                    className={`rounded-[var(--rl-radius-sm)] border bg-white p-3 space-y-1.5 transition-colors cursor-pointer ${
                      f.severity === "critical"
                        ? "border-[var(--rl-red)]/55 hover:border-[var(--rl-red)]"
                        : "border-[var(--rl-border)] hover:border-[var(--rl-black)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant={f.severity === "critical" ? "danger" : f.severity === "warning" ? "warning" : "default"}>
                        {f.severity === "critical" ? "Critical" : f.severity === "warning" ? "Attention" : "Info"}
                      </Badge>
                      {f.citations && f.citations.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {f.citations.map((cit, i) => (
                            <button
                              key={i}
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                if (!sampleMode) {
                                  onInspectPage(cit.slot, cit.page_number, {
                                    query: f.found_in_target || cit.label || f.title,
                                    fallbackQuery: cit.label || f.title,
                                    label: f.title,
                                    tone: f.severity === "info" ? "info" : "diff",
                                  });
                                }
                              }}
                              className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                            >
                              {cit.label || `${SLOT_META[cit.slot]?.shortLabel || cit.slot} p.${cit.page_number}`}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                    <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)] leading-snug">
                      {f.title}
                    </div>
                    <p className="text-[11.5px] text-[var(--rl-text)] leading-snug">{f.detail}</p>
                    {f.impact && (
                      <p className="text-[11.5px] font-semibold text-[var(--rl-text-strong)]">
                        Next step: {f.impact}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}

            {aiComp && Array.isArray(aiComp.broker_action_items) && aiComp.broker_action_items.length > 0 && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3 space-y-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                  <ListChecks size={14} weight="bold" />
                  Broker Action Checklist
                </div>
                <ul className="space-y-1 text-[12px] text-[var(--rl-text-strong)] list-disc pl-4">
                  {aiComp.broker_action_items.map((item, idx) => (
                    <li key={idx} className="leading-snug">{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {aiComp?.client_summary_draft && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                    Client Update Draft
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    icon={copiedDraft ? <Check size={12} weight="bold" /> : <Copy size={12} weight="bold" />}
                    onClick={() => handleCopyDraft(aiComp.client_summary_draft || "")}
                  >
                    {copiedDraft ? "Copied" : "Copy Draft"}
                  </Button>
                </div>
                <pre className="whitespace-pre-wrap font-sans text-[11.5px] text-[var(--rl-text)] leading-relaxed bg-white rounded border border-[var(--rl-border)] p-2.5">
                  {aiComp.client_summary_draft}
                </pre>
              </div>
            )}

            {aiComp && aiComp.missing_or_not_found.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  <Question size={13} weight="bold" />
                  Missing / Not Printed ({aiComp.missing_or_not_found.length})
                </div>
                {aiComp.missing_or_not_found.map((m, idx) => (
                  <div
                    key={`${m.item}-${idx}`}
                    className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 space-y-1 text-[12px]"
                  >
                    <div className="flex items-center gap-1.5 font-semibold text-[var(--rl-text-strong)]">
                      <WarningCircle size={13} weight="fill" className="text-[var(--rl-warning)] shrink-0" />
                      {m.item}
                    </div>
                    <p className="text-[11.5px] text-[var(--rl-text-muted)] leading-snug">{m.note}</p>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
