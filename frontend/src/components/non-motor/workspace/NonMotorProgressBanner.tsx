"use client";

import { Clock, Sparkle } from "@phosphor-icons/react";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_META, SLOT_ORDER, type NonMotorDocumentDetail, type NonMotorSessionDetail, type NonMotorSlotKey } from "../types";
import { computeEtaText, formatClock, useElapsedSeconds } from "./progress-primitives";

export { computeEtaText, ExtractionDoneBadge, formatClock, PagePill, useElapsedSeconds } from "./progress-primitives";
export { SlotProgressCard } from "./SlotProgressCard";

export function NonMotorProgressBanner({ session }: { session: NonMotorSessionDetail }) {
  const extractingDocs = SLOT_ORDER.map((slot) => ({ slot, doc: session.documents[slot] })).filter(
    (x): x is { slot: NonMotorSlotKey; doc: NonMotorDocumentDetail } => x.doc?.extraction_status === "extracting",
  );
  const isComparing = session.comparison_status === "running";
  const firstStart =
    extractingDocs[0]?.doc.extraction_meta?.progress?.started_at ||
    extractingDocs[0]?.doc.updated_at ||
    session.comparison_meta?.progress?.started_at ||
    session.updated_at;
  const active = extractingDocs.length > 0 || isComparing;
  const elapsed = useElapsedSeconds(firstStart, active);

  if (!active) return null;

  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/30 bg-[var(--rl-red-light)]/60 px-3.5 py-2 flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-3 min-w-0">
        <Spinner size={15} className="text-[var(--rl-red)] shrink-0" />
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          {extractingDocs.map(({ slot, doc }) => {
            const prog = doc.extraction_meta?.progress;
            const pct = prog?.progress_pct ?? 12;
            const eta = computeEtaText(prog, elapsed, doc.page_count);
            return (
              <span key={slot} className="inline-flex flex-wrap items-center gap-1.5 font-medium text-[var(--rl-text-strong)]">
                <strong>{SLOT_META[slot].label}:</strong>
                <span>{prog?.stage_label || `Reading ${doc.page_count} pages…`}</span>
                <span className="font-mono font-bold text-[var(--rl-red)]">({pct}%)</span>
                {typeof prog?.pages_selected === "number" && (
                  <span className="rounded border border-[var(--rl-border)] bg-white/80 px-1.5 py-0.5 font-mono text-[10px]">
                    Operative {prog.pages_selected}p
                    {typeof prog.pages_skipped_boilerplate === "number" && prog.pages_skipped_boilerplate > 0
                      ? ` · Skipped ${prog.pages_skipped_boilerplate}p`
                      : ""}
                  </span>
                )}
                {typeof prog?.batches_done === "number" && typeof prog?.batches_total === "number" && (
                  <span className="rounded border border-[var(--rl-border)] bg-white/80 px-1.5 py-0.5 font-mono text-[10px]">
                    Batch {prog.batches_done}/{prog.batches_total}
                  </span>
                )}
                <span className="text-[var(--rl-text-muted)]">· {eta}</span>
              </span>
            );
          })}
          {isComparing && (
            <span className="inline-flex items-center gap-1.5 font-medium text-[var(--rl-text-strong)]">
              <Sparkle size={13} weight="fill" className="text-[var(--rl-red)]" />
              <strong>AI Review:</strong>
              <span>{session.comparison_meta?.progress?.stage_label || "Comparing documents & drafting summary…"}</span>
            </span>
          )}
        </div>
      </div>
      <div className="inline-flex items-center gap-1.5 rounded bg-white/90 border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[11px] font-bold text-[var(--rl-text-strong)] shrink-0">
        <Clock size={12} weight="bold" />
        {formatClock(elapsed)}
      </div>
    </div>
  );
}
