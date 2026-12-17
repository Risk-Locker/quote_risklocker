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
    <div className="px-3 pb-2 bg-[#f4f5f7]/60 flex flex-col">
      <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white overflow-hidden">
        <AlignedSectionHeader
          sectionKey="coverage"
          title="Property Insured & Sums Insured"
          count={coverageItems.length}
          open={open}
          onToggle={onToggleSection}
        />
        {open && (
          <div className="p-2.5 space-y-1.5 flex-1">
            {coverageItems.length > 0 ? (
              coverageItems.map((item, idx) => (
                <div key={idx} className="rounded-[var(--rl-radius-sm)] border border-[#e2e4ea] bg-[#f8f9fb] p-2 space-y-0.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-[11.5px] font-semibold text-[#111318] leading-snug">
                      {item.item_no ? <span className="font-mono text-[10px] font-bold text-[#475569] mr-1.5">{item.item_no}</span> : null}
                      {item.title}
                    </div>
                    <PagePill page={item.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10.5px] font-semibold text-[#111318] tabular-nums">
                    <span>SI: {item.sum_insured || "—"}</span>
                    {(item.rate || item.premium) && (
                      <span className="text-[#475569]">
                        {[item.rate ? `Rate ${item.rate}` : null, item.premium ? `Prem ${item.premium}` : null].filter(Boolean).join(" · ")}
                      </span>
                    )}
                  </div>
                </div>
              ))
            ) : propertyItemDiffs.length > 0 ? (
              propertyItemDiffs.map((row, idx) => {
                const val = row.values[slot];
                const changed = slot !== "existing_policy" && normCompareText(val) !== normCompareText(row.values.existing_policy);
                return (
                  <div
                    key={`${row.key}-${idx}`}
                    className={`rounded-[var(--rl-radius-sm)] border p-2 text-[11.5px] ${
                      changed ? "border-[var(--rl-black)] bg-white" : "border-[#e2e4ea] bg-[#f8f9fb]"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2 font-semibold text-[#111318]">
                      <span className="truncate">{row.descriptions[slot] || `${row.item_no} ${row.title}`}</span>
                      <span className="font-mono shrink-0 tabular-nums">{val || "Not listed"}</span>
                    </div>
                  </div>
                );
              })
            ) : (
              <p className="text-[11.5px] text-[#64748b]">No itemized property lines extracted.</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
