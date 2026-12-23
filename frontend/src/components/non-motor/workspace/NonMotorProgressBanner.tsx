"use client";

import Link from "next/link";
import type { Route } from "next";
import { Clock, Stop } from "@phosphor-icons/react";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_META, SLOT_ORDER, type NonMotorDocumentDetail, type NonMotorSessionDetail, type NonMotorSlotKey } from "../types";
import { formatClock, useElapsedSeconds } from "./progress-primitives";

export { computeEtaText, ExtractionDoneBadge, formatClock, PagePill, useElapsedSeconds } from "./progress-primitives";
export { SlotProgressCard } from "./SlotProgressCard";

export function NonMotorProgressBanner({
  session,
  cancelling = false,
  onCancelAll,
}: {
  session: NonMotorSessionDetail;
  cancelling?: boolean;
  onCancelAll?: () => void;
}) {
  const extractingDocs = SLOT_ORDER.map((slot) => ({ slot, doc: session.documents[slot] })).filter(
    (x): x is { slot: NonMotorSlotKey; doc: NonMotorDocumentDetail } => x.doc?.extraction_status === "extracting",
  );
  const activeReadingDocs = extractingDocs.filter((x) => {
    const stage = String(x.doc.extraction_meta?.progress?.stage || "").toLowerCase();
    return stage !== "queued" && Boolean(x.doc.extraction_meta?.progress?.started_at);
  });
  const queuedCount = Math.max(0, extractingDocs.length - activeReadingDocs.length);
  const isComparing = session.comparison_status === "running";
  const firstStart =
    activeReadingDocs[0]?.doc.extraction_meta?.progress?.started_at ||
    (isComparing ? session.comparison_meta?.progress?.started_at : null) ||
    null;
  const active = extractingDocs.length > 0 || isComparing;
  const elapsed = useElapsedSeconds(firstStart, Boolean(firstStart) && active);

  if (!active) return null;

  const activeItem = activeReadingDocs[0] || null;
  const activePct = activeItem
    ? Math.max(6, Math.min(98, activeItem.doc.extraction_meta?.progress?.progress_pct ?? 12))
    : extractingDocs.length > 0
      ? 6
      : Math.max(6, Math.min(98, session.comparison_meta?.progress?.progress_pct ?? 55));

  const headline =
    extractingDocs.length > 0
      ? activeItem
        ? queuedCount > 0
          ? `Reading ${SLOT_META[activeItem.slot].step} ${SLOT_META[activeItem.slot].shortLabel} (${queuedCount} queued)…`
          : `Reading ${SLOT_META[activeItem.slot].step} ${SLOT_META[activeItem.slot].label}…`
        : `${queuedCount} PDF${queuedCount === 1 ? "" : "s"} queued — waiting turn…`
      : "Comparing policies and preparing your summary…";

  return (
    <div
      data-testid="nm-calm-progress-banner"
      className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[#f8f9fa] px-3.5 py-2 flex flex-wrap items-center justify-between gap-2.5 shrink-0"
    >
      <div className="flex items-center gap-2.5 min-w-0 flex-1">
        <Spinner size={14} className="text-[var(--rl-red)] shrink-0" />
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            <span className="font-semibold text-[var(--rl-text-strong)]">{headline}</span>
            {activeItem && (
              <span className="hidden lg:inline truncate max-w-[200px] text-[11px] text-[var(--rl-text-muted)]" title={activeItem.doc.original_filename}>
                {activeItem.doc.original_filename}
              </span>
            )}
            <span className="font-mono text-[11px] font-bold text-[var(--rl-red)] tabular-nums">{activePct}%</span>
            <span className="hidden md:inline text-[11px] text-[var(--rl-text-muted)]">
              Check progress anytime in{" "}
              <Link href={"/non-motor/activity" as Route} className="font-semibold text-[var(--rl-text-strong)] underline">
                Activity
              </Link>.
            </span>
          </div>
          <div className="h-1.5 w-full max-w-md rounded-full bg-[var(--rl-border)]/70 overflow-hidden">
            <div
              className="h-full rounded-full bg-[var(--rl-red)] transition-all duration-300"
              style={{ width: `${activePct}%` }}
            />
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        {firstStart && (
          <div className="inline-flex items-center gap-1 rounded-[4px] bg-white border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--rl-text-strong)] tabular-nums">
            <Clock size={12} weight="bold" />
            {formatClock(elapsed)}
          </div>
        )}
        {onCancelAll && (
          <button
            type="button"
            disabled={cancelling}
            onClick={onCancelAll}
            data-testid="nm-cancel-session-extract"
            className="inline-flex h-6 items-center gap-1 rounded-[4px] border border-[var(--rl-red)]/50 bg-white px-2 text-[11px] font-semibold text-[var(--rl-red)] hover:bg-[var(--rl-red-light)] cursor-pointer disabled:opacity-50"
          >
            <Stop size={11} weight="fill" />
            {cancelling ? "Stopping…" : "Cancel"}
          </button>
        )}
      </div>
    </div>
  );
}
