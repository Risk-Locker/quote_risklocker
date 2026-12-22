"use client";

import Link from "next/link";
import type { Route } from "next";
import { Clock } from "@phosphor-icons/react";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_ORDER, type NonMotorDocumentDetail, type NonMotorSessionDetail, type NonMotorSlotKey } from "../types";
import { formatClock, useElapsedSeconds } from "./progress-primitives";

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

  const avgPct = extractingDocs.length > 0
    ? Math.round(
        extractingDocs.reduce((sum, x) => sum + (x.doc.extraction_meta?.progress?.progress_pct ?? 18), 0) /
          extractingDocs.length,
      )
    : session.comparison_meta?.progress?.progress_pct ?? 55;

  const headline =
    extractingDocs.length > 0
      ? `Reading ${extractingDocs.length} PDF${extractingDocs.length === 1 ? "" : "s"} in the background…`
      : "Comparing policies and preparing your summary…";

  return (
    <div
      data-testid="nm-calm-progress-banner"
      className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[#f8f9fa] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 shrink-0"
    >
      <div className="flex items-center gap-2.5 min-w-0 flex-1">
        <Spinner size={15} className="text-[var(--rl-red)] shrink-0" />
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-[12.5px]">
            <span className="font-semibold text-[var(--rl-text-strong)]">{headline}</span>
            <span className="font-mono text-[11px] font-bold text-[var(--rl-red)] tabular-nums">{avgPct}%</span>
            <span className="hidden md:inline text-[11.5px] text-[var(--rl-text-muted)]">
              You can safely work on other policies and check progress in the bottom-right corner or{" "}
              <Link href={"/non-motor/activity" as Route} className="font-semibold text-[var(--rl-text-strong)] underline">
                Activity
              </Link>.
            </span>
          </div>
          <div className="h-1.5 w-full max-w-md rounded-full bg-[var(--rl-border)]/70 overflow-hidden">
            <div
              className="h-full rounded-full bg-[var(--rl-red)] transition-all duration-300"
              style={{ width: `${Math.max(8, Math.min(98, avgPct))}%` }}
            />
          </div>
        </div>
      </div>
      <div className="inline-flex items-center gap-1.5 rounded-[4px] bg-white border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--rl-text-strong)] shrink-0 tabular-nums">
        <Clock size={12} weight="bold" />
        {formatClock(elapsed)}
      </div>
    </div>
  );
}
