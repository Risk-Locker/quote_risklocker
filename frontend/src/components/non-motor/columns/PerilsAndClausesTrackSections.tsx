"use client";

import { useMemo } from "react";
import {
  SLOT_META,
  type NonMotorClauseItem,
  type NonMotorExtractedPayload,
  type NonMotorPerilDiffRow,
  type NonMotorSlotKey,
} from "../types";
import { AlignedSectionHeader } from "./AlignedTrackRow";
import { FreeClausesCard } from "./FreeClausesCard";

function ChargeablePerilsCard({
  slot,
  open,
  chargeablePerils,
  onToggleSection,
}: {
  slot: NonMotorSlotKey;
  open: boolean;
  chargeablePerils: NonMotorPerilDiffRow[];
  onToggleSection: (k: string) => void;
}) {
  const meta = SLOT_META[slot];
  return (
    <div className="px-3 pb-2 bg-[#f4f5f7]/60 flex flex-col">
      <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white overflow-hidden">
        <AlignedSectionHeader
          sectionKey="chargeable_perils"
          title="Chargeable Perils & Extensions"
          badgeText="Chargeable"
          count={chargeablePerils.filter((p) => p.values[slot]).length}
          open={open}
          onToggle={onToggleSection}
        />
        {open && (
          <div className="p-2.5 space-y-1.5 flex-1">
            {chargeablePerils.length === 0 ? (
              <p className="text-[11.5px] text-[#64748b]">No chargeable perils detected.</p>
            ) : (
              chargeablePerils.map((p) => {
                const val = p.values[slot];
                const inBase = Boolean(p.values.existing_policy);
                const missing = slot !== "existing_policy" && inBase && !val;
                const added = slot !== "existing_policy" && !inBase && Boolean(val);
                const toneClass = missing
                  ? "border-[var(--rl-red)] bg-white"
                  : added
                    ? "border-[var(--rl-black)] bg-[#f8f9fb]"
                    : val
                      ? "border-[#e2e4ea] bg-[#f8f9fb]"
                      : "border-dashed border-[#cbd5e1] opacity-60";

                return (
                  <div key={p.key} className={`rounded-[var(--rl-radius-sm)] border p-2 text-[11.5px] flex items-start justify-between gap-2 ${toneClass}`}>
                    <div className="min-w-0">
                      <div className="font-semibold text-[#111318] leading-snug">
                        {p.canonical_code && (
                          <span className="font-mono text-[10px] rounded bg-[#111318] text-white px-1 py-0.5 mr-1.5">
                            {p.canonical_code}
                          </span>
                        )}
                        {p.title}
                      </div>
                      {missing && (
                        <div className="text-[10px] font-bold text-[#ed1c24] mt-0.5">
                          Missing from {meta.shortLabel} (present in Existing)
                        </div>
                      )}
                      {added && (
                        <div className="text-[10px] font-bold text-amber-800 mt-0.5">Newly added vs Existing</div>
                      )}
                    </div>
                    <span className="font-mono text-[10px] font-semibold shrink-0 text-[#475569] tabular-nums">
                      {val ? "Included" : "—"}
                    </span>
                  </div>
                );
              })
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function PerilsAndClausesTrackSections({
  slot, payload, chargeablePerils, freePerils, chargeableOpen, clausesOpen, onToggleSection, onInspectPage,
}: {
  slot: NonMotorSlotKey;
  payload: NonMotorExtractedPayload | null;
  chargeablePerils: NonMotorPerilDiffRow[];
  freePerils: NonMotorPerilDiffRow[];
  chargeableOpen: boolean;
  clausesOpen: boolean;
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
}) {
  const clauses: NonMotorClauseItem[] = useMemo(
    () => (Array.isArray(payload?.clauses_and_warranties) ? payload.clauses_and_warranties : []),
    [payload],
  );

  return (
    <>
      <ChargeablePerilsCard slot={slot} open={chargeableOpen} chargeablePerils={chargeablePerils} onToggleSection={onToggleSection} />
      <FreeClausesCard slot={slot} open={clausesOpen} clauses={clauses} freePerils={freePerils} onToggleSection={onToggleSection} onInspectPage={onInspectPage} />
    </>
  );
}
