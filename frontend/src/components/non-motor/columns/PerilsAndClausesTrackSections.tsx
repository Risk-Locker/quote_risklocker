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
    <div className="px-3 pb-2 bg-[var(--rl-bg)]/35 flex flex-col">
      <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
        <AlignedSectionHeader
          sectionKey="chargeable_perils"
          title="Chargeable Perils & Benefits"
          badgeText="Chargeable"
          count={chargeablePerils.filter((p) => p.values[slot]).length}
          open={open}
          onToggle={onToggleSection}
        />
        {open && (
          <div className="p-2.5 space-y-1.5 flex-1">
            {chargeablePerils.length === 0 ? (
              <p className="text-[11.5px] text-[var(--rl-text-muted)]">No chargeable perils detected.</p>
            ) : (
              chargeablePerils.map((p) => {
                const val = p.values[slot];
                const inBase = Boolean(p.values.existing_policy);
                const missing = slot !== "existing_policy" && inBase && !val;
                const added = slot !== "existing_policy" && !inBase && Boolean(val);
                const toneClass = missing
                  ? "border-[var(--rl-red)]/50 bg-[var(--rl-red-light)]/60"
                  : added
                    ? "border-amber-300 bg-amber-50/70"
                    : val
                      ? "border-[var(--rl-border)] bg-[var(--rl-bg)]/45"
                      : "border-dashed border-[var(--rl-border)] opacity-55";

                return (
                  <div key={p.key} className={`rounded-[var(--rl-radius-sm)] border p-2 text-[11.5px] flex items-start justify-between gap-2 ${toneClass}`}>
                    <div className="min-w-0">
                      <div className="font-semibold text-[var(--rl-text-strong)] leading-snug">
                        {p.canonical_code && (
                          <span className="font-mono text-[10px] rounded bg-[var(--rl-black)] text-white px-1 py-0.5 mr-1.5">
                            {p.canonical_code}
                          </span>
                        )}
                        {p.title}
                      </div>
                      {missing && (
                        <div className="text-[10px] font-bold text-[var(--rl-red)] mt-0.5">
                          Missing from {meta.shortLabel} (present in Existing)
                        </div>
                      )}
                      {added && (
                        <div className="text-[10px] font-bold text-amber-800 mt-0.5">Newly added vs Existing</div>
                      )}
                    </div>
                    <span className="font-mono text-[10px] font-semibold shrink-0 text-[var(--rl-text-muted)]">
                      {val ? "Included" : "Not Included"}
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
