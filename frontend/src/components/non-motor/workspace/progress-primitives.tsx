"use client";

import { useEffect, useState } from "react";
import { CheckCircle } from "@phosphor-icons/react";
import type { NonMotorDocumentDetail, NonMotorProgressMeta } from "../types";

export function formatClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function useElapsedSeconds(startedAt: string | null | undefined, active: boolean): number {
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    if (!active) return;
    setNowMs(Date.now());
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);

  if (!active || !startedAt) return 0;
  const startMs = Date.parse(startedAt);
  if (Number.isNaN(startMs)) return 0;
  return Math.max(0, Math.floor((nowMs - startMs) / 1000));
}

export function computeEtaText(
  progress: NonMotorProgressMeta | undefined,
  elapsedSec: number,
  pageCount = 0,
): string {
  if (typeof progress?.estimated_remaining_seconds === "number") {
    const rem = Math.max(1, Math.round(progress.estimated_remaining_seconds));
    const low = Math.max(1, Math.floor(rem * 0.8));
    const high = Math.max(low + 2, Math.ceil(rem * 1.25));
    return `Est. ~${low}–${high}s left`;
  }
  const estTotal = progress?.estimated_total_seconds || Math.max(6, Math.min(75, Math.round(4 + (pageCount || 2) * 1.4)));
  const remaining = estTotal - elapsedSec;
  if (remaining > 3) {
    const low = Math.max(1, Math.floor(remaining * 0.8));
    const high = Math.max(low + 2, Math.ceil(remaining * 1.25));
    return `Est. ~${low}–${high}s left`;
  }
  return "Finalizing details…";
}

export function PagePill({
  page,
  onClick,
}: {
  page?: number | null;
  onClick: (p: number) => void;
}) {
  if (!page || page < 1) return null;
  return (
    <button
      type="button"
      onClick={() => onClick(page)}
      title={`Jump to page ${page}`}
      className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] hover:bg-white transition-colors cursor-pointer shrink-0"
    >
      p.{page}
    </button>
  );
}

export function ExtractionDoneBadge({ doc }: { doc: NonMotorDocumentDetail }) {
  const secs = doc.extraction_meta?.duration_seconds ?? doc.extraction_meta?.progress?.duration_seconds;
  if (!secs) return null;
  return (
    <span className="inline-flex items-center gap-1 text-[10.5px] font-mono text-[var(--rl-success)]">
      <CheckCircle size={11} weight="fill" />
      {Math.round(secs)}s
    </span>
  );
}
