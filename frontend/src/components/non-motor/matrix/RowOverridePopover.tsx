"use client";

import { useEffect, useState } from "react";
import { Check, EyeSlash, PencilSimple, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SLOT_META, type NonMotorBlueprintRow, type NonMotorSlotKey } from "../types";

export function RowOverridePopover({
  row,
  shownSlots,
  locked,
  busy,
  onPatch,
}: {
  row: NonMotorBlueprintRow;
  shownSlots: NonMotorSlotKey[];
  locked: boolean;
  busy: boolean;
  onPatch: (payload: {
    row_key: string;
    hidden?: boolean;
    kept?: boolean;
    fixed_values?: Partial<Record<NonMotorSlotKey, string | null>>;
    note?: string | null;
    clear?: boolean;
    save_as_studio_hint?: boolean;
    hint_instruction?: string | null;
    auto_learn?: boolean;
  }) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  const [drafts, setDrafts] = useState<Partial<Record<NonMotorSlotKey, string>>>({});
  const [note, setNote] = useState(row.override_note || "");
  const [autoLearn, setAutoLearn] = useState(true);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (locked) return null;

  function openEditor() {
    const init: Partial<Record<NonMotorSlotKey, string>> = {};
    for (const s of shownSlots) {
      init[s] = row.values[s] || "";
    }
    setDrafts(init);
    setNote(row.override_note || "");
    setAutoLearn(true);
    setOpen(true);
  }

  async function saveFix() {
    const fixed: Partial<Record<NonMotorSlotKey, string | null>> = {};
    for (const s of shownSlots) {
      const nextVal = (drafts[s] ?? "").trim();
      const origVal = (row.values[s] ?? "").trim();
      if (nextVal !== origVal) {
        fixed[s] = nextVal || null;
      }
    }
    const ok = await onPatch({
      row_key: row.field_key,
      fixed_values: fixed,
      note: note.trim() || null,
      auto_learn: autoLearn,
    });
    if (ok) setOpen(false);
  }

  return (
    <div className="relative inline-flex items-center gap-0.5">
      <button
        type="button"
        disabled={busy}
        title={`Edit or accept ${row.label}`}
        aria-label={`Edit ${row.label}`}
        onClick={(e) => { e.stopPropagation(); openEditor(); }}
        className="rounded p-0.5 text-[var(--rl-text-muted)] hover:bg-[#e5e7eb] hover:text-[var(--rl-text-strong)] cursor-pointer disabled:opacity-40"
      >
        <PencilSimple size={11} weight="bold" />
      </button>
      {row.status !== "match" && row.status !== "pending" && row.status !== "expected_diff" && row.status !== "info" && (
        <button
          type="button"
          disabled={busy}
          title={`Accept ${row.label} as okay (turns Green)`}
          aria-label={`Accept ${row.label}`}
          onClick={(e) => { e.stopPropagation(); void onPatch({ row_key: row.field_key, kept: true, auto_learn: true }); }}
          className="inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-[10px] font-semibold text-[#15803d] hover:bg-[#ecfdf5] cursor-pointer disabled:opacity-40"
        >
          <Check size={10} weight="bold" />
          OK
        </button>
      )}
      <button
        type="button"
        disabled={busy}
        title={`Hide ${row.label} from this comparison`}
        aria-label={`Hide ${row.label}`}
        onClick={(e) => { e.stopPropagation(); void onPatch({ row_key: row.field_key, hidden: true }); }}
        className="rounded p-0.5 text-[var(--rl-text-muted)] hover:bg-[#e5e7eb] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40"
      >
        <EyeSlash size={11} weight="bold" />
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/25 p-4"
          onClick={() => setOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Override ${row.label}`}
            className="w-full max-w-md max-h-[90dvh] overflow-y-auto overscroll-contain rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4 shadow-[var(--rl-shadow-lift)] space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] pb-2">
              <div className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">Edit / Accept: {row.label}</div>
              <button type="button" aria-label="Close" onClick={() => setOpen(false)} className="text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer">
                <X size={14} weight="bold" />
              </button>
            </div>
            <div className="space-y-2">
              {shownSlots.map((slot) => (
                <label key={slot} className="block space-y-1">
                  <span className="text-[11px] font-semibold text-[var(--rl-text-muted)]">{SLOT_META[slot].label}</span>
                  <Input
                    value={drafts[slot] ?? ""}
                    onChange={(e) => setDrafts((prev) => ({ ...prev, [slot]: e.target.value }))}
                    placeholder="Value..."
                    className="h-8 text-[12px]"
                  />
                </label>
              ))}
              <label className="block space-y-1">
                <span className="text-[11px] font-semibold text-[var(--rl-text-muted)]">Note / Reminder for AI</span>
                <Input
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Optional reason or note for future checks..."
                  className="h-8 text-[12px]"
                />
              </label>
              <label className="flex items-center gap-2 text-[11.5px] text-[var(--rl-text)] cursor-pointer pt-1">
                <input type="checkbox" checked={autoLearn} onChange={(e) => setAutoLearn(e.target.checked)} />
                Remember this correction automatically for similar PDFs
              </label>
              <p className="text-[10.5px] text-[var(--rl-text-muted)] leading-snug">
                Admins can review, explain in plain English, or turn off any learned rule anytime in Non-Motor Studio.
              </p>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--rl-border)]">
              {row.user_resolution || row.override_note ? (
                <Button size="sm" variant="ghost" disabled={busy} onClick={async () => { if (await onPatch({ row_key: row.field_key, clear: true })) setOpen(false); }}>
                  Reset
                </Button>
              ) : <span />}
              <div className="flex items-center gap-1.5">
                <Button size="sm" variant="secondary" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button>
                <Button size="sm" variant="primary" loading={busy} onClick={() => void saveFix()}>Save Fix</Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
