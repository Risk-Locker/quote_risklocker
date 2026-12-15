"use client";

import { useMemo, useState } from "react";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { Input } from "@/components/ui/input";
import type { NonMotorClauseItem, NonMotorPerilDiffRow, NonMotorSlotKey } from "../types";
import { PagePill } from "../workspace/progress-primitives";
import { AlignedSectionHeader } from "./AlignedTrackRow";

const CLAUSE_CATEGORIES = ["all", "warranty", "extension", "endorsement", "clause", "exclusion"] as const;

export function FreeClausesCard({
  slot,
  open,
  clauses,
  freePerils,
  onToggleSection,
  onInspectPage,
}: {
  slot: NonMotorSlotKey;
  open: boolean;
  clauses: NonMotorClauseItem[];
  freePerils: NonMotorPerilDiffRow[];
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
}) {
  const [clauseQuery, setClauseQuery] = useState("");
  const [clauseFilter, setClauseFilter] = useState<string>("all");

  const filteredClauses = useMemo(() => {
    const q = clauseQuery.trim().toLowerCase();
    return clauses.filter((cl) => {
      if (clauseFilter !== "all" && (cl.category || "clause").toLowerCase() !== clauseFilter) return false;
      if (!q) return true;
      return (
        String(cl.title || "").toLowerCase().includes(q) ||
        String(cl.code || "").toLowerCase().includes(q) ||
        String(cl.summary || "").toLowerCase().includes(q)
      );
    });
  }, [clauses, clauseQuery, clauseFilter]);

  const activeFreePerils = freePerils.filter((p) => p.values[slot]);

  return (
    <div className="px-3 pb-2 bg-[var(--rl-bg)]/35 flex flex-col">
      <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
        <AlignedSectionHeader
          sectionKey="clauses"
          title="Free Clauses, Warranties & Other Perils"
          count={clauses.length + activeFreePerils.length}
          open={open}
          onToggle={onToggleSection}
        />
        {open && (
          <div className="p-2.5 space-y-2 flex-1">
            {activeFreePerils.length > 0 && (
              <div className="space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">Other Perils</div>
                {activeFreePerils.map((p) => (
                  <div key={p.key} className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 px-2 py-1 text-[11px]">
                    {p.canonical_code && <span className="font-mono text-[10px] mr-1 font-semibold">{p.canonical_code}</span>}
                    {p.title}
                  </div>
                ))}
              </div>
            )}
            {clauses.length === 0 ? (
              <p className="text-[11.5px] text-[var(--rl-text-muted)]">No free clauses or warranties extracted.</p>
            ) : (
              <>
                <div className="relative">
                  <MagnifyingGlass size={12} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
                  <Input value={clauseQuery} onChange={(e) => setClauseQuery(e.target.value)} placeholder="Filter clauses…" className="pl-7 h-7 text-[11px]" />
                </div>
                <div className="flex flex-wrap gap-1">
                  {CLAUSE_CATEGORIES.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setClauseFilter(cat)}
                      className={`rounded-[4px] px-1.5 py-0.5 text-[10px] font-semibold capitalize cursor-pointer ${
                        clauseFilter === cat ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)]"
                      }`}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
                <div className="space-y-1.5 max-h-[260px] overflow-y-auto pr-0.5">
                  {filteredClauses.map((cl, idx) => (
                    <div key={`${cl.code || cl.title}-${idx}`} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 p-2 space-y-1">
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-[11px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                          {cl.code && <span className="font-mono text-[9.5px] rounded bg-white border border-[var(--rl-border)] px-1 py-0.5 mr-1">{cl.code}</span>}
                          {cl.title}
                        </div>
                        <PagePill page={cl.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                      </div>
                      {cl.sub_limit_or_note && (
                        <div className="font-mono text-[10px] text-[var(--rl-text-strong)] bg-white border border-[var(--rl-border)] rounded px-1.5 py-0.5 inline-block">
                          {cl.sub_limit_or_note}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
