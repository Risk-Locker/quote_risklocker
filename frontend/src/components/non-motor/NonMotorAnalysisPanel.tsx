"use client";

import { Question, Sparkle, WarningCircle } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "./types";

type NonMotorAnalysisPanelProps = {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  runningCompare: boolean;
  onRunCompare: () => void;
  onFocusLabel: (label: string | null) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
};

export function NonMotorAnalysisPanel({
  session,
  sampleMode,
  runningCompare,
  onRunCompare,
  onFocusLabel,
  onInspectPage,
}: NonMotorAnalysisPanelProps) {
  const aiComp = session.comparison_summary?.ai_comparison || null;
  const compStatus = session.comparison_status || "idle";
  const isRunning = compStatus === "running" || runningCompare;

  if (session.ready_count < 2) {
    return (
      <div className="p-4 text-[12.5px] text-[var(--rl-text-muted)] space-y-2">
        <div className="font-bold text-[var(--rl-text-strong)]">Waiting for 2+ Extracted PDFs</div>
        <p className="leading-relaxed">
          Upload and extract at least two slots (for example, <strong>Existing Policy</strong> and{" "}
          <strong>Renewal Quotation</strong>) to generate the AI Semantic Comparison &amp; Crucial Findings audit.
        </p>
      </div>
    );
  }

  return (
    <div className="p-3.5 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
          <Sparkle size={14} weight="fill" className="text-[var(--rl-red)]" />
          AI Analyst Findings
        </div>
        {!sampleMode && (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            loading={isRunning}
            onClick={onRunCompare}
          >
            {aiComp ? "Refresh AI" : "Run AI"}
          </Button>
        )}
      </div>

      {isRunning && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 flex items-center gap-2 text-[12px] text-[var(--rl-text-strong)]">
          <Spinner size={15} />
          Comparing policies semantically across slots…
        </div>
      )}

      {compStatus === "failed" && session.comparison_error && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] p-3 text-[12px] text-[var(--rl-red)]">
          {session.comparison_error}
        </div>
      )}

      {aiComp?.executive_verdict && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/70 p-3 text-[12.5px] text-[var(--rl-text-strong)] leading-relaxed">
          {aiComp.executive_verdict}
        </div>
      )}

      {/* Crucial Findings */}
      {aiComp && aiComp.crucial_findings.length > 0 && (
        <div className="space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Crucial Points ({aiComp.crucial_findings.length})
          </div>
          {aiComp.crucial_findings.map((f) => (
            <div
              key={f.id}
              onClick={() => onFocusLabel(f.target_label || null)}
              className={`rounded-[var(--rl-radius-sm)] border p-3 space-y-1.5 transition-colors cursor-pointer ${
                f.severity === "critical"
                  ? "border-[var(--rl-red)]/40 bg-[var(--rl-red-light)]/70 hover:border-[var(--rl-red)]"
                  : f.severity === "warning"
                    ? "border-amber-300 bg-amber-50/70 hover:border-amber-500"
                    : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-black)]"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <Badge variant={f.severity === "critical" ? "danger" : f.severity === "warning" ? "warning" : "default"}>
                  {f.severity === "critical" ? "Critical" : f.severity === "warning" ? "Attention" : "Info"}
                </Badge>
                {f.citations && f.citations.length > 0 && (
                  <div className="flex gap-1">
                    {f.citations.map((cit, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (!sampleMode) onInspectPage(cit.slot, cit.page_number);
                        }}
                        className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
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
              <p className="text-[12px] text-[var(--rl-text)] leading-snug">{f.detail}</p>
              {f.impact && (
                <p className="text-[11.5px] font-medium text-[var(--rl-text-strong)]">
                  Action: {f.impact}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Missing / Not Found */}
      {aiComp && aiComp.missing_or_not_found.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            <Question size={13} weight="bold" />
            Not Found / Missing ({aiComp.missing_or_not_found.length})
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
    </div>
  );
}
