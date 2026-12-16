"use client";

import { CaretDown, CaretRight } from "@phosphor-icons/react";
import type { NonMotorSlotKey } from "../types";
import { isDifferentFromBaseline } from "./aligned-tracks";
import { TokenDiffText } from "./TokenDiffText";

export type AlignedTrackRowProps = {
  label: string;
  value: string | null | undefined;
  baselineValue?: string | null | undefined;
  slot: NonMotorSlotKey;
  baselineSlot?: NonMotorSlotKey;
  mono?: boolean;
  isLast?: boolean;
  wordDiff?: boolean;
  deltaBadge?: string | null;
  critical?: boolean;
  highlightedLabel?: string | null;
  onHoverLabel?: (label: string | null) => void;
  pending?: boolean;
};

export function AlignedTrackRow({
  label, value, baselineValue, slot, baselineSlot = "existing_policy", mono, isLast, wordDiff,
  deltaBadge, critical, highlightedLabel, onHoverLabel, pending,
}: AlignedTrackRowProps) {
  const diff = isDifferentFromBaseline(slot, value, baselineValue, baselineSlot);
  const isHl = Boolean(highlightedLabel && highlightedLabel.toLowerCase() === label.toLowerCase());

  const bgClass = isHl
    ? "bg-amber-100/80"
    : diff
      ? critical
        ? "bg-[var(--rl-red-light)]/55"
        : "bg-amber-50/70"
      : "bg-[var(--rl-surface)]";

  return (
    <div
      onMouseEnter={() => onHoverLabel?.(label)}
      onMouseLeave={() => onHoverLabel?.(null)}
      className={`border-x border-[var(--rl-border)] px-3 py-1.5 flex items-baseline justify-between gap-2 text-[11.5px] transition-colors ${
        isLast ? "border-b rounded-b-[var(--rl-radius-sm)] mb-2" : "border-b border-b-[var(--rl-border)]/50"
      } ${bgClass}`}
    >
      <dt className="text-[var(--rl-text-muted)] shrink-0 flex items-center gap-1.5">
        <span>{label}</span>
        {diff && (
          <span
            className={`rounded px-1 py-0.2 text-[9px] font-bold uppercase ${
              critical ? "bg-[var(--rl-red)] text-white" : "bg-amber-300/70 text-amber-950"
            }`}
          >
            {critical ? "Check" : "Diff"}
          </span>
        )}
      </dt>
      <dd className={`text-right text-[var(--rl-text-strong)] break-words min-w-0 ${mono ? "font-mono font-semibold" : "font-medium"}`}>
        {pending && !value ? (
          <span className="inline-block h-3 w-20 animate-pulse rounded bg-[var(--rl-bg)]" />
        ) : wordDiff ? (
          <TokenDiffText text={value} baselineText={baselineValue} active={diff} />
        ) : (
          value || <span className="text-[var(--rl-text-muted)]">—</span>
        )}
        {deltaBadge && slot !== baselineSlot && (
          <div className="mt-0.5 font-mono text-[10px] font-bold text-[var(--rl-red)]">{deltaBadge}</div>
        )}
      </dd>
    </div>
  );
}

export function AlignedSectionHeader({
  sectionKey,
  title,
  count,
  badgeText,
  open,
  onToggle,
}: {
  sectionKey: string;
  title: string;
  count?: number;
  badgeText?: string;
  open: boolean;
  onToggle: (k: string) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onToggle(sectionKey)}
      className={`w-full flex items-center justify-between gap-2 px-3 py-2 text-left border border-[var(--rl-border)] bg-[var(--rl-bg)]/80 hover:bg-[var(--rl-bg)] transition-colors cursor-pointer ${
        open ? "rounded-t-[var(--rl-radius-sm)]" : "rounded-[var(--rl-radius-sm)] mb-2"
      }`}
    >
      <div className="flex items-center gap-1.5 min-w-0">
        {open ? (
          <CaretDown size={13} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
        ) : (
          <CaretRight size={13} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
        )}
        <span className="text-[11.5px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)] truncate">
          {title}
        </span>
      </div>
      <div className="flex items-center gap-1.5 shrink-0">
        {badgeText && (
          <span className="rounded bg-[var(--rl-black)] px-1.5 py-0.5 text-[9.5px] font-bold uppercase text-white">
            {badgeText}
          </span>
        )}
        {typeof count === "number" && (
          <span className="rounded-full bg-[var(--rl-surface)] border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-muted)]">
            {count}
          </span>
        )}
      </div>
    </button>
  );
}
