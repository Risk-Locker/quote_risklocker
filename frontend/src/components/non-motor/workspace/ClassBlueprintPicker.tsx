"use client";

import { useState } from "react";
import { Check, Stack } from "@phosphor-icons/react";
import type { NonMotorBlueprintClassOption } from "../types";

export function ClassBlueprintPicker({
  availableClasses,
  selectedClassIds,
  locked,
  busy,
  onSave,
}: {
  availableClasses: NonMotorBlueprintClassOption[];
  selectedClassIds: string[];
  locked: boolean;
  busy: boolean;
  onSave: (ids: string[]) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  if (!availableClasses.length) return null;

  const selectedNames = availableClasses
    .filter((c) => selectedClassIds.includes(c.slug) || selectedClassIds.includes(c.id))
    .map((c) => c.name);
  const label = selectedNames.length ? selectedNames.join(" + ") : "Auto-detect Class";

  async function toggleSlug(slug: string) {
    const exists = selectedClassIds.includes(slug);
    const next = exists
      ? selectedClassIds.filter((x) => x !== slug)
      : [...selectedClassIds, slug];
    await onSave(next);
  }

  return (
    <div className="relative inline-block">
      <button
        type="button"
        disabled={locked || busy}
        onClick={() => setOpen((v) => !v)}
        title={locked ? "Unlock session to change insurance class template" : "Switch or combine insurance class templates"}
        className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] disabled:opacity-55 cursor-pointer max-w-[220px]"
      >
        <Stack size={11} weight="bold" className="shrink-0" />
        <span className="truncate">{label}</span>
      </button>
      {open && !locked && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute left-0 top-full z-50 mt-1 w-64 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-1.5 shadow-[var(--rl-shadow-lift)]">
            <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Insurance Class Blueprint(s)
            </div>
            {availableClasses.map((c) => {
              const active = selectedClassIds.includes(c.slug) || selectedClassIds.includes(c.id);
              return (
                <button
                  key={c.id}
                  type="button"
                  disabled={busy}
                  onClick={() => void toggleSlug(c.slug)}
                  className={`w-full flex items-center justify-between gap-2 rounded px-2 py-1.5 text-left text-[12px] cursor-pointer ${
                    active ? "bg-[#f4f4f5] font-semibold text-[var(--rl-text-strong)]" : "text-[var(--rl-text)] hover:bg-[#fafafa]"
                  }`}
                >
                  <span className="truncate">{c.name}</span>
                  {active && <Check size={12} weight="bold" className="text-[var(--rl-black)] shrink-0" />}
                </button>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
