"use client";

import { useEffect, useState } from "react";
import { CaretDown, CaretRight, CheckCircle, Clock, Sparkle } from "@phosphor-icons/react";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorDocumentDetail,
  type NonMotorProgressMeta,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "./types";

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

export function computeEtaText(progress: NonMotorProgressMeta | undefined, elapsedSec: number, pageCount = 0): string {
  const estTotal = progress?.estimated_total_seconds || Math.max(18, Math.min(95, 14 + (pageCount || 4) * 3));
  const remaining = estTotal - elapsedSec;
  if (remaining > 5) return `Est. ~${remaining}s left`;
  return "Still working (large or detailed document)…";
}

export function SectionAccordion({
  sectionKey,
  title,
  count,
  defaultOpen = true,
  collapsedMap,
  onToggleSection,
  children,
}: {
  sectionKey?: string;
  title: string;
  count?: number;
  defaultOpen?: boolean;
  collapsedMap?: Record<string, boolean>;
  onToggleSection?: (key: string) => void;
  children: React.ReactNode;
}) {
  const [localOpen, setLocalOpen] = useState(defaultOpen);
  const isControlled = Boolean(sectionKey && collapsedMap && onToggleSection);
  const open = isControlled && sectionKey ? !(collapsedMap?.[sectionKey] ?? !defaultOpen) : localOpen;

  function handleToggle() {
    if (isControlled && sectionKey && onToggleSection) {
      onToggleSection(sectionKey);
    } else {
      setLocalOpen((v) => !v);
    }
  }

  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
      <button
        type="button"
        onClick={handleToggle}
        className="w-full flex items-center justify-between gap-2 px-3 py-2 text-left bg-[var(--rl-bg)]/60 hover:bg-[var(--rl-bg)] transition-colors cursor-pointer"
      >
        <div className="flex items-center gap-1.5 min-w-0">
          {open ? (
            <CaretDown size={13} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
          ) : (
            <CaretRight size={13} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
          )}
          <span className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)] truncate">
            {title}
          </span>
        </div>
        {typeof count === "number" && (
          <span className="rounded-full bg-[var(--rl-surface)] border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-muted)] shrink-0">
            {count}
          </span>
        )}
      </button>
      {open && <div className="p-3 border-t border-[var(--rl-border)]">{children}</div>}
    </div>
  );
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

const STEP_STAGES = [
  { key: "downloading", label: "Download PDF" },
  { key: "scanning_pages", label: "Scan Pages" },
  { key: "rendering_pages", label: "Prepare Clarity" },
  { key: "extracting_details", label: "Extract Details" },
  { key: "checking_totals", label: "Verify Totals" },
];

export function SlotProgressCard({ document }: { document: NonMotorDocumentDetail }) {
  const prog = document.extraction_meta?.progress;
  const elapsed = useElapsedSeconds(prog?.started_at || document.updated_at, true);
  const pct = Math.min(98, Math.max(8, prog?.progress_pct || 12));
  const stageLabel = prog?.stage_label || `Reading ${document.page_count} pages with AI Vision…`;
  const etaText = computeEtaText(prog, elapsed, document.page_count);
  const currentIdx = Math.max(
    0,
    STEP_STAGES.findIndex((s) => s.key === prog?.stage),
  );

  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Spinner size={18} className="text-[var(--rl-red)] shrink-0" />
          <div className="min-w-0">
            <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">
              Reading {document.page_count} Pages…
            </div>
            <div className="text-[11.5px] text-[var(--rl-text-muted)] truncate">{stageLabel}</div>
          </div>
        </div>
        <span className="font-mono text-[12px] font-bold text-[var(--rl-text-strong)] shrink-0">
          {pct}%
        </span>
      </div>

      {/* Progress Bar */}
      <div className="h-2 w-full rounded-full bg-[var(--rl-bg)] overflow-hidden border border-[var(--rl-border)]">
        <div
          className="h-full bg-[var(--rl-red)] transition-all duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* Elapsed & ETA */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-[var(--rl-text-muted)]">
        <span className="inline-flex items-center gap-1 text-[var(--rl-text-strong)] font-semibold">
          <Clock size={12} weight="bold" />
          Elapsed {formatClock(elapsed)}
        </span>
        <span>{etaText}</span>
      </div>

      {/* Step Checklist */}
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

export function NonMotorProgressBanner({ session }: { session: NonMotorSessionDetail }) {
  const extractingDocs = SLOT_ORDER.map((slot) => ({
    slot,
    doc: session.documents[slot],
  })).filter((x): x is { slot: NonMotorSlotKey; doc: NonMotorDocumentDetail } => x.doc?.extraction_status === "extracting");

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
              <span key={slot} className="inline-flex items-center gap-1.5 font-medium text-[var(--rl-text-strong)]">
                <strong>{SLOT_META[slot].label}:</strong>
                <span>{prog?.stage_label || `Reading ${doc.page_count} pages…`}</span>
                <span className="font-mono font-bold text-[var(--rl-red)]">({pct}%)</span>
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
