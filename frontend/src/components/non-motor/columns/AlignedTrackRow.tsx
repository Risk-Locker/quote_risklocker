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
  aiStatus?: string | null;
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
  label, value, baselineValue, slot, baselineSlot = "existing_policy", aiStatus, mono, isLast, wordDiff,
  deltaBadge, critical, highlightedLabel, onHoverLabel, pending,
}: AlignedTrackRowProps) {
  const aiSaysMatch = aiStatus === "match" || aiStatus === "unchanged" || aiStatus === "improved" || aiStatus === "info";
  const aiSaysDiff = aiStatus === "changed" || aiStatus === "critical" || aiStatus === "risk";
  const diff =
    slot !== baselineSlot &&
    (aiSaysMatch ? false : aiSaysDiff ? true : isDifferentFromBaseline(slot, value, baselineValue, baselineSlot));
  const isCrit = diff && (critical || aiStatus === "critical" || aiStatus === "risk");
  const isHl = Boolean(highlightedLabel && highlightedLabel.toLowerCase() === label.toLowerCase());

  const bgClass = isHl
    ? "bg-[#eef1f6]"
    : isCrit
      ? "bg-[#f8f9fa]"
      : diff
        ? "bg-[#fafafa]"
        : "bg-white";

  return (
    <div
      onMouseEnter={() => onHoverLabel?.(label)}
      onMouseLeave={() => onHoverLabel?.(null)}
      className={`border-x border-[#d8dae0] px-3 py-1.5 flex items-baseline justify-between gap-2 text-[11.5px] transition-colors ${
        isLast ? "border-b rounded-b-[var(--rl-radius-sm)] mb-2" : "border-b border-b-[#e5e7eb]"
      } ${bgClass}`}
    >
      <dt className="text-[#475569] shrink-0 flex items-center gap-1.5 font-medium">
        <span>{label}</span>
        {diff && (
          <span
            className={`rounded-[4px] px-1 py-0.2 text-[9px] font-bold uppercase ${
              isCrit ? "bg-[#ed1c24] text-white" : "border border-[#d8dae0] bg-white text-[#111318]"
            }`}
          >
            {isCrit ? "Check" : "Diff"}
          </span>
        )}
      </dt>
      <dd className={`text-right text-[#111318] break-words min-w-0 tabular-nums ${mono ? "font-mono font-semibold" : "font-medium"}`}>
        {pending && !value ? (
          <span className="inline-block h-3 w-20 animate-pulse rounded bg-[#f4f5f7]" />
        ) : wordDiff ? (
          <TokenDiffText text={value} baselineText={baselineValue} active={diff} />
        ) : (
          value || <span className="text-[#94a3b8]">—</span>
        )}
        {deltaBadge && slot !== baselineSlot && (
          <div className="mt-0.5 font-mono text-[10px] font-bold text-[#111318]">{deltaBadge}</div>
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
      className={`w-full flex items-center justify-between gap-2 px-3 py-2 text-left border border-[#d8dae0] bg-[#f2f3f6] hover:bg-[#eaecf0] transition-colors cursor-pointer ${
        open ? "rounded-t-[var(--rl-radius-sm)]" : "rounded-[var(--rl-radius-sm)] mb-2"
      }`}
    >
      <div className="flex items-center gap-1.5 min-w-0">
        {open ? (
          <CaretDown size={13} weight="bold" className="text-[#475569] shrink-0" />
        ) : (
          <CaretRight size={13} weight="bold" className="text-[#475569] shrink-0" />
        )}
        <span className="text-[11px] font-bold uppercase tracking-wider text-[#111318] truncate">
          {title}
        </span>
      </div>
      <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
        {badgeText && (
          <span className="rounded bg-[#111318] px-1.5 py-0.5 text-[9.5px] font-bold uppercase text-white">
            {badgeText}
          </span>
        )}
        {typeof count === "number" && (
          <span className="rounded-[4px] bg-white border border-[#d8dae0] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[#475569]">
            {count}
          </span>
        )}
      </div>
    </button>
  );
}
