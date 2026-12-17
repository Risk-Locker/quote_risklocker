"use client";

import { CheckCircle, Clock } from "@phosphor-icons/react";
import { Spinner } from "@/components/ui/spinner";
import type { NonMotorDocumentDetail, NonMotorProgressMeta } from "../types";
import { computeEtaText, formatClock, useElapsedSeconds } from "./progress-primitives";

const STEP_STAGES = [
  { key: "downloading", label: "Download" },
  { key: "scanning_pages", label: "Triage Pages" },
  { key: "rendering_pages", label: "Render High-DPI" },
  { key: "extracting_details", label: "Extract Fields" },
  { key: "checking_totals", label: "Verify Math" },
];

const SECTION_LABELS: Record<string, string> = {
  summary: "Policy Summary",
  risk: "Risk & Location",
  premium: "Premium & Tax",
  coverage: "Property Items",
  perils: "Perils",
  excesses: "Excesses",
  clauses: "Clauses",
};

function PageTelemetryStrip({ prog, totalPages }: { prog: NonMotorProgressMeta | undefined; totalPages: number }) {
  const selected = prog?.pages_selected;
  const skipped = prog?.pages_skipped_boilerplate;
  const readSoFar = prog?.pages_read_so_far;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] font-mono text-[var(--rl-text-muted)] bg-[var(--rl-bg)]/70 rounded px-2 py-1 border border-[var(--rl-border)]">
      <span>Total: {totalPages}p</span>
      {typeof selected === "number" && (
        <>
          <span>·</span>
          <span className="text-[var(--rl-text-strong)] font-semibold">Operative: {selected}p</span>
        </>
      )}
      {typeof skipped === "number" && skipped > 0 && (
        <>
          <span>·</span>
          <span>Boilerplate skipped: {skipped}p</span>
        </>
      )}
      {typeof readSoFar === "number" && typeof selected === "number" && (
        <>
          <span>·</span>
          <span>Read: {readSoFar}/{selected}p</span>
        </>
      )}
      {typeof prog?.batches_done === "number" && typeof prog?.batches_total === "number" && (
        <>
          <span>·</span>
          <span>Batch {prog.batches_done}/{prog.batches_total}</span>
        </>
      )}
    </div>
  );
}

export function SlotProgressCard({ document }: { document: NonMotorDocumentDetail }) {
  const prog = document.extraction_meta?.progress;
  const elapsed = useElapsedSeconds(prog?.started_at || document.updated_at, true);
  const pct = Math.min(98, Math.max(8, prog?.progress_pct || 12));
  const stageLabel = prog?.stage_label || `Reading ${document.page_count} pages with AI Vision…`;
  const etaText = computeEtaText(prog, elapsed, document.page_count);
  const currentIdx = Math.max(0, STEP_STAGES.findIndex((s) => s.key === prog?.stage));
  const confirmed = Array.isArray(prog?.confirmed_sections) ? prog.confirmed_sections : [];
  const totalPages = prog?.pages_total ?? document.page_count;

  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Spinner size={18} className="text-[var(--rl-red)] shrink-0" />
          <div className="min-w-0">
            <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">
              Reading {totalPages} Page{totalPages === 1 ? "" : "s"}…
            </div>
            <div className="text-[11.5px] text-[var(--rl-text-muted)] truncate">{stageLabel}</div>
          </div>
        </div>
        <span className="font-mono text-[12px] font-bold text-[var(--rl-text-strong)] shrink-0">{pct}%</span>
      </div>
      <PageTelemetryStrip prog={prog} totalPages={totalPages} />
      <div className="h-2 w-full rounded-[4px] bg-[var(--rl-bg)] overflow-hidden border border-[var(--rl-border)]">
        <div className="h-full bg-[var(--rl-red)] transition-all duration-500" style={{ width: `${pct}%` }} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-[var(--rl-text-muted)]">
        <span className="inline-flex items-center gap-1 text-[var(--rl-text-strong)] font-semibold">
          <Clock size={12} weight="bold" />
          Elapsed {formatClock(elapsed)}
        </span>
        <span>{etaText}</span>
      </div>
      {confirmed.length > 0 && (
        <div className="flex flex-wrap gap-1 pt-1 border-t border-[var(--rl-border)]">
          {confirmed.map((sec) => (
            <span
              key={sec}
              className="inline-flex items-center gap-1 rounded bg-[var(--rl-success-light)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--rl-success)]"
            >
              <CheckCircle size={10} weight="fill" />
              {SECTION_LABELS[sec] || sec}
            </span>
          ))}
        </div>
      )}
      <div className="grid grid-cols-5 gap-1 pt-1 border-t border-[var(--rl-border)]">
        {STEP_STAGES.map((st, idx) => {
          const done = idx < currentIdx;
          const active = idx === currentIdx;
          return (
            <div
              key={st.key}
              className={`rounded px-1.5 py-1 text-center text-[10px] font-semibold truncate ${
                done
                  ? "bg-[var(--rl-success-light)] text-[var(--rl-success)]"
                  : active
                    ? "bg-[var(--rl-red-light)] text-[var(--rl-red)] ring-1 ring-[var(--rl-red)]/30"
                    : "bg-[var(--rl-bg)] text-[var(--rl-text-muted)]"
              }`}
              title={st.label}
            >
              {done ? "✓ " : ""}
              {st.label}
            </div>
          );
        })}
      </div>
    </div>
  );
}
