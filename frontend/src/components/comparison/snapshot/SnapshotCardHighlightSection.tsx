"use client";

import React from "react";
import { Check, Highlighter } from "@phosphor-icons/react";
import { formatTitleCaseInsurerName } from "@/lib/company-logos";
import type { ComparisonEntry, RoundingMode, TenureSpec } from "../types";
import { resolveSnapshotCardPayable } from "./formatters";

interface SnapshotCardHighlightSectionProps {
  cards: ComparisonEntry[];
  visibleRanksMap: Record<string, number>;
  tenure: TenureSpec;
  roundingMode: RoundingMode;
  rankBadgeVisible: boolean;
  highlightedCardIds: ReadonlySet<string>;
  onToggleHighlightCard: (cardId: string) => void;
  onClearHighlights: () => void;
  onDisableRankBadge: () => void;
}

export function SnapshotCardHighlightSection({
  cards,
  visibleRanksMap,
  tenure,
  roundingMode,
  rankBadgeVisible,
  highlightedCardIds,
  onToggleHighlightCard,
  onClearHighlights,
  onDisableRankBadge,
}: SnapshotCardHighlightSectionProps) {
  const selectedCount = cards.filter((card) => highlightedCardIds.has(card.id)).length;
  const topRankCard = cards.find(
    (card, idx) => (visibleRanksMap[card.id] || card.rank || idx + 1) === 1
  );
  const showRankOverrideHint =
    rankBadgeVisible &&
    selectedCount > 0 &&
    Boolean(topRankCard && !highlightedCardIds.has(topRankCard.id));

  return (
    <section className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] flex items-center gap-1.5">
          <Highlighter size={13} weight="bold" className="text-[var(--rl-red)]" />
          <span>Highlight Cards</span>
          {selectedCount > 0 && (
            <span className="rounded-[4px] bg-[#fff1f2] border border-[#fecdd3] px-1.5 py-0.5 text-[10px] font-bold tabular-nums text-[var(--rl-red)] leading-none">
              {selectedCount}/{cards.length}
            </span>
          )}
        </span>
        {selectedCount > 0 && (
          <button
            type="button"
            onClick={onClearHighlights}
            className="text-[10.5px] font-semibold text-[var(--rl-red)] hover:underline cursor-pointer"
          >
            Clear
          </button>
        )}
      </div>

      <p className="text-[10.5px] text-[var(--rl-text-muted)] leading-snug">
        Spotlight specific insurers in red for this snapshot only (not saved in profiles).
      </p>

      {cards.length === 0 ? (
        <div className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2 text-[11px] text-[var(--rl-text-muted)]">
          No visible cards to highlight.
        </div>
      ) : (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white divide-y divide-[#f1f1f4] overflow-hidden">
          {cards.map((card, idx) => {
            const rankNum = visibleRanksMap[card.id] || card.rank || idx + 1;
            const isSelected = highlightedCardIds.has(card.id);
            const isAutoTop = rankBadgeVisible && rankNum === 1;
            const displayInsurer = formatTitleCaseInsurerName(card.company_name);
            const { formattedPayable } = resolveSnapshotCardPayable(
              card,
              tenure,
              roundingMode
            );

            return (
              <button
                key={card.id}
                type="button"
                aria-pressed={isSelected}
                onClick={() => onToggleHighlightCard(card.id)}
                className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 text-left transition-colors cursor-pointer ${
                  isSelected
                    ? "bg-[#fff5f6] shadow-[inset_3px_0_0_var(--rl-red)]"
                    : "hover:bg-[var(--rl-bg)]"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="text-[10.5px] font-bold tabular-nums text-[var(--rl-text-muted)] shrink-0">
                      {idx + 1}.
                    </span>
                    <span
                      className={`text-[12px] truncate ${
                        isSelected
                          ? "font-bold text-[var(--rl-text-strong)]"
                          : "font-semibold text-[var(--rl-text-strong)]"
                      }`}
                      title={card.company_name}
                    >
                      {displayInsurer}
                    </span>
                  </div>
                  <div className="text-[10.5px] tabular-nums text-[var(--rl-text-muted)] pl-4 truncate">
                    MYR {formattedPayable}
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  {isAutoTop && !isSelected && (
                    <span
                      title="Highlighted by Rank #1 badge"
                      className="rounded-[4px] bg-[#fff1f2] border border-[#fecdd3] px-1.5 py-0.5 text-[9.5px] font-bold text-[var(--rl-red)] leading-none"
                    >
                      Auto #1
                    </span>
                  )}
                  <span
                    className={`h-4 w-4 rounded-[4px] border flex items-center justify-center transition-colors ${
                      isSelected
                        ? "bg-[var(--rl-red)] border-[var(--rl-red)] text-white"
                        : "bg-white border-[#d1d1d6] text-transparent"
                    }`}
                  >
                    <Check size={10} weight="bold" />
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {showRankOverrideHint && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[#fecdd3] bg-[#fff5f6] px-2.5 py-1.5 flex items-center justify-between gap-2">
          <span className="text-[10.5px] font-medium text-[#9f1239] leading-snug">
            Rank #1 also stays red while Rank is on.
          </span>
          <button
            type="button"
            onClick={onDisableRankBadge}
            className="shrink-0 rounded-[4px] bg-[var(--rl-red)] px-2 py-0.5 text-[10px] font-bold text-white hover:bg-[var(--rl-red-hover)] cursor-pointer transition-colors"
          >
            Hide Rank
          </button>
        </div>
      )}
    </section>
  );
}
