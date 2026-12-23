"use client";

import React, { useEffect, useRef, useState } from "react";
import { ChatText, PencilSimple, SpinnerGap, Trash, X } from "@phosphor-icons/react";
import { formatMalaysiaDateTime } from "@/lib/date-format";

const QUICK_REMARK_CHIPS = [
  "Insurer rejected",
  "Pending underwriting",
  "Waiting client docs",
  "NCD / claim issue",
] as const;

export interface InsurerRemarkControlProps {
  remark?: string | null;
  updatedByName?: string | null;
  updatedAt?: string | null;
  isReadOnly?: boolean;
  busy?: boolean;
  /** Optional controlled edit state (used when an external header icon toggles the editor). */
  editing?: boolean;
  onEditingChange?: (editing: boolean) => void;
  /** When true, hides the empty "+ Remark" trigger button (useful when Track 2 already has the button). */
  hideEmptyTrigger?: boolean;
  onSave: (remark: string | null) => Promise<void>;
}

export function InsurerRemarkControl({
  remark,
  updatedByName,
  updatedAt,
  isReadOnly = false,
  busy = false,
  editing,
  onEditingChange,
  hideEmptyTrigger = false,
  onSave,
}: InsurerRemarkControlProps) {
  const [internalEditing, setInternalEditing] = useState(false);
  const isControlled = editing !== undefined;
  const isEditing = isControlled ? editing : internalEditing;
  const setIsEditing = (next: boolean) => {
    if (!isControlled) setInternalEditing(next);
    onEditingChange?.(next);
  };

  const trimmedExisting = (remark || "").trim();
  const [draft, setDraft] = useState(trimmedExisting);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (isEditing) {
      setDraft(trimmedExisting);
      setErrorMsg(null);
      requestAnimationFrame(() => {
        textareaRef.current?.focus();
        const len = textareaRef.current?.value.length ?? 0;
        textareaRef.current?.setSelectionRange(len, len);
      });
    }
  }, [isEditing, trimmedExisting]);

  const isDisabled = isReadOnly || busy || saving;

  const handleSave = async (overrideValue?: string | null) => {
    if (isDisabled) return;
    const raw = overrideValue === undefined ? draft : overrideValue ?? "";
    const cleaned = raw.trim();
    if (cleaned.length > 500) {
      setErrorMsg("Remark must be 500 characters or fewer.");
      return;
    }
    setSaving(true);
    setErrorMsg(null);
    try {
      await onSave(cleaned || null);
      setIsEditing(false);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Could not save remark.");
    } finally {
      setSaving(false);
    }
  };

  const handleApplyChip = (chip: string) => {
    setDraft((prev) => {
      const cur = prev.trim();
      if (!cur) return chip;
      if (cur.toLowerCase().includes(chip.toLowerCase())) return prev;
      const combined = `${cur} — ${chip}`;
      return combined.slice(0, 500);
    });
    textareaRef.current?.focus();
  };

  if (isEditing && !isReadOnly) {
    return (
      <div className="rounded-lg border border-amber-300 bg-amber-50/80 p-2 space-y-1.5 text-left no-print print:hidden">
        <div className="flex items-center justify-between gap-1">
          <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-900">
            <ChatText size={11} weight="bold" />
            Insurer Remark
          </span>
          <button
            type="button"
            disabled={saving}
            onClick={() => {
              setErrorMsg(null);
              setIsEditing(false);
            }}
            className="p-0.5 rounded text-amber-800/70 hover:text-amber-950 hover:bg-amber-100 cursor-pointer disabled:opacity-50"
            aria-label="Cancel remark edit"
          >
            <X size={12} weight="bold" />
          </button>
        </div>

        <textarea
          ref={textareaRef}
          rows={2}
          maxLength={500}
          disabled={saving}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            if (errorMsg) setErrorMsg(null);
          }}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
              e.preventDefault();
              void handleSave();
            } else if (e.key === "Escape") {
              e.preventDefault();
              setErrorMsg(null);
              setIsEditing(false);
            }
          }}
          placeholder="e.g. Rejected — vehicle >15 yrs, waiting underwriting..."
          className="w-full rounded-md border border-amber-300/90 bg-white px-2 py-1.5 text-[11px] leading-snug text-[#1b1717] placeholder:text-neutral-400 focus:outline-none focus:ring-1 focus:ring-amber-600 resize-y disabled:opacity-60"
        />

        <div className="flex flex-wrap gap-1">
          {QUICK_REMARK_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={saving}
              onClick={() => handleApplyChip(chip)}
              className="rounded border border-amber-200 bg-white px-1.5 py-0.5 text-[9.5px] font-medium text-amber-900 hover:bg-amber-100 cursor-pointer disabled:opacity-50 transition-colors"
            >
              {chip}
            </button>
          ))}
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="rounded border border-rose-200 bg-rose-50 px-2 py-1 text-[10px] font-medium text-rose-800"
          >
            {errorMsg}
          </div>
        )}

        <div className="flex items-center justify-between gap-1.5 pt-0.5">
          <span className="text-[9.5px] text-amber-800/80 font-mono">
            {draft.length}/500
          </span>
          <div className="flex items-center gap-1">
            {trimmedExisting && (
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSave(null)}
                className="inline-flex items-center gap-0.5 rounded border border-rose-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-rose-700 hover:bg-rose-50 cursor-pointer disabled:opacity-50"
                title="Clear remark"
              >
                <Trash size={10} weight="bold" />
                Clear
              </button>
            )}
            <button
              type="button"
              disabled={saving}
              onClick={() => {
                setErrorMsg(null);
                setIsEditing(false);
              }}
              className="rounded border border-[#e5e5ea] bg-white px-2 py-0.5 text-[10px] font-semibold text-[#454545] hover:bg-neutral-50 cursor-pointer disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="inline-flex items-center gap-1 rounded bg-[#1b1717] px-2.5 py-0.5 text-[10px] font-bold text-white hover:bg-black cursor-pointer disabled:opacity-60"
            >
              {saving && <SpinnerGap size={10} className="animate-spin" />}
              Save
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (trimmedExisting) {
    const formattedTs = updatedAt ? formatMalaysiaDateTime(updatedAt) : null;
    const metaLabel = [updatedByName, formattedTs].filter(Boolean).join(" · ");
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50/90 px-2.5 py-1.5 text-left space-y-0.5">
        <div className="flex items-start justify-between gap-1.5">
          <div className="flex items-start gap-1 min-w-0">
            <ChatText size={11} weight="fill" className="text-amber-700 shrink-0 mt-0.5" />
            <p className="text-[10.5px] leading-snug text-amber-950 font-medium whitespace-pre-line break-words">
              {trimmedExisting}
            </p>
          </div>
          {!isReadOnly && (
            <button
              type="button"
              disabled={busy}
              onClick={() => setIsEditing(true)}
              className="p-0.5 rounded text-amber-800/70 hover:text-amber-950 hover:bg-amber-100 shrink-0 cursor-pointer disabled:opacity-50 no-print print:hidden"
              title="Edit insurer remark"
              aria-label="Edit insurer remark"
            >
              <PencilSimple size={11} weight="bold" />
            </button>
          )}
        </div>
        {metaLabel && (
          <div className="pl-4 text-[9px] text-amber-800/80 truncate" title={metaLabel}>
            {metaLabel}
          </div>
        )}
      </div>
    );
  }

  if (isReadOnly || hideEmptyTrigger) {
    return null;
  }

  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => setIsEditing(true)}
      className="inline-flex items-center gap-1 rounded-md border border-dashed border-neutral-300 bg-white/80 px-2 py-0.5 text-[10px] font-medium text-[#6e6e73] hover:border-amber-400 hover:bg-amber-50/70 hover:text-amber-900 transition-colors cursor-pointer disabled:opacity-50 no-print print:hidden"
      title="Add a remark for this insurer (visible before and after upload)"
    >
      <ChatText size={11} weight="bold" />
      <span>+ Remark</span>
    </button>
  );
}
