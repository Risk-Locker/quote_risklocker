"use client";

import React from "react";
import { Plus } from "@phosphor-icons/react";
import type { PolicyTimelineCardData } from "../types";

export interface PolicyYearTabsProps {
  label: string;
  cards: PolicyTimelineCardData[];
  selectedTenureId: string | null;
  onSelect: (tenureId: string) => void;
  canAdd?: boolean;
  addYear?: number;
  showAddSlot?: boolean;
  onToggleAddSlot?: () => void;
  emptyHint?: string;
}

export function PolicyYearTabs({
  label,
  cards,
  selectedTenureId,
  onSelect,
  canAdd = false,
  addYear,
  showAddSlot = false,
  onToggleAddSlot,
  emptyHint,
}: PolicyYearTabsProps) {
  return (
    <div className="flex items-center justify-between gap-2 px-0.5 min-w-0">
      <div className="flex items-center gap-1.5 shrink-0">
        <span className="text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
          {label}
        </span>
        {cards.length > 0 && (
          <span className="rounded-[var(--rl-radius-sm)] bg-[#e5e5ea]/80 text-[#1b1717] font-mono font-bold px-1.5 py-0.5 text-[9px] leading-none">
            {cards.length}
          </span>
        )}
      </div>

      <div className="flex items-center gap-1 min-w-0 justify-end">
        {cards.length > 0 ? (
          <div
            role="tablist"
            aria-label={label}
            className="flex items-center gap-1 overflow-x-auto no-scrollbar min-w-0 py-0.5"
          >
            {cards.map((card) => {
              const isSelected = card.tenure_id === selectedTenureId;
              const dotClass = !card.has_policy_data
                ? "border border-neutral-400 bg-transparent"
                : card.source_kind === "covernote"
                  ? "bg-emerald-500"
                  : "bg-neutral-400";
              return (
                <button
                  key={card.tenure_id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  onClick={() => onSelect(card.tenure_id)}
                  title={`${card.year} · ${card.period}${card.insurer ? ` · ${card.insurer}` : ""}`}
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[11px] font-mono font-bold whitespace-nowrap transition-colors cursor-pointer shrink-0 ${
                    isSelected
                      ? "bg-[#1b1717] text-white border-[#1b1717] shadow-2xs"
                      : "bg-white text-[#454545] border-[#e5e5ea] hover:border-[#1b1717] hover:text-[#1b1717]"
                  }`}
                >
                  <span className={`size-1.5 rounded-full shrink-0 ${dotClass}`} />
                  <span>{card.year}</span>
                </button>
              );
            })}
          </div>
        ) : (
          emptyHint && (
            <span className="text-[10px] text-[#6e6e73] font-medium truncate">
              {emptyHint}
            </span>
          )
        )}

        {canAdd && onToggleAddSlot && (
          <button
            type="button"
            onClick={onToggleAddSlot}
            className={`inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border px-1.5 py-0.5 text-[10px] font-bold whitespace-nowrap transition-colors cursor-pointer shrink-0 ${
              showAddSlot
                ? "bg-[#1b1717] text-white border-[#1b1717]"
                : "border-dashed border-neutral-300 bg-white hover:border-[#1b1717] text-[#1b1717]"
            }`}
            title={addYear ? `Add policy for ${addYear}` : "Add policy"}
          >
            <Plus size={10} weight="bold" />
            <span>{addYear ? `Add ${addYear}` : "Add"}</span>
          </button>
        )}
      </div>
    </div>
  );
}
