"use client";

import type { NonMotorCoverageItem, NonMotorPropertyItemDiff, NonMotorSlotKey } from "../types";
import { PagePill } from "../workspace/progress-primitives";
import { normCompareText } from "./aligned-tracks";
import { AlignedSectionHeader } from "./AlignedTrackRow";

export function PropertyItemsTrackCard({
  slot,
  open,
  coverageItems,
  propertyItemDiffs,
  onToggleSection,
  onInspectPage,
}: {
  slot: NonMotorSlotKey;
  open: boolean;
  coverageItems: NonMotorCoverageItem[];
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
}) {
  return (
    <div className="px-3 pb-2 bg-[var(--rl-bg)]/35 flex flex-col">
      <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
        <AlignedSectionHeader
          sectionKey="coverage"
          title="Property Insured & Sums Insured"
          count={coverageItems.length}
          open={open}
          onToggle={onToggleSection}
        />
        {open && (
          <div className="p-2.5 space-y-1.5 flex-1">
            {propertyItemDiffs.length === 0 && coverageItems.length === 0 ? (
              <p className="text-[11.5px] text-[var(--rl-text-muted)]">No itemized property lines extracted.</p>
            ) : propertyItemDiffs.length > 0 ? (
              propertyItemDiffs.map((row, idx) => {
                const val = row.values[slot];
                const changed = slot !== "existing_policy" && normCompareText(val) !== normCompareText(row.values.existing_policy);
                return (
                  <div
                    key={`${row.key}-${idx}`}
                    className={`rounded-[var(--rl-radius-sm)] border p-2 text-[11.5px] space-y-0.5 ${
                      changed ? "border-amber-300 bg-amber-50/70" : "border-[var(--rl-border)] bg-[var(--rl-bg)]/45"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2 font-semibold text-[var(--rl-text-strong)]">
                      <span className="truncate">{row.descriptions[slot] || `${row.item_no} ${row.title}`}</span>
                      <span className="font-mono shrink-0">{val || "Not listed"}</span>
                    </div>
                  </div>
                );
              })
            ) : (
              coverageItems.map((item, idx) => (
                <div key={idx} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 p-2 space-y-0.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-[11.5px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                      {item.item_no ? <span className="font-mono text-[10px] text-[var(--rl-text-muted)] mr-1">{item.item_no}</span> : null}
                      {item.title}
                    </div>
                    <PagePill page={item.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                  </div>
                  <div className="font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)]">SI: {item.sum_insured || "—"}</div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
