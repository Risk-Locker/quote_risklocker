"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowsOutSimple, ArrowsInSimple, Check, FloppyDisk, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";

interface ComparisonRemarksBoxProps {
  tenureId: string;
  initialValue: string;
  isReadOnly?: boolean;
  onSaved?: (savedValue: string) => void;
}

const EXPANDED_STORAGE_KEY = "rl:comparison-remarks-expanded";

export function ComparisonRemarksBox({
  tenureId,
  initialValue,
  isReadOnly = false,
  onSaved,
}: ComparisonRemarksBoxProps) {
  const { toast } = useToast();
  const [value, setValue] = useState(initialValue);
  const [saving, setSaving] = useState(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [expanded, setExpanded] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      return localStorage.getItem(EXPANDED_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });

  const lastPersistedRef = useRef<string>(initialValue.trim());
  const isFocusedRef = useRef(false);
  const savedBadgeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    lastPersistedRef.current = initialValue.trim();
    if (!isFocusedRef.current) {
      setValue(initialValue);
      setSaveState("idle");
    }
  }, [initialValue, tenureId]);

  useEffect(() => {
    return () => {
      if (savedBadgeTimerRef.current) clearTimeout(savedBadgeTimerRef.current);
    };
  }, []);

  const isDirty = value.trim() !== lastPersistedRef.current;

  const persistRemarks = useCallback(
    async (raw: string) => {
      if (isReadOnly) return;
      const trimmed = raw.trim();
      if (trimmed === lastPersistedRef.current) {
        return;
      }
      try {
        setSaving(true);
        setSaveState("saving");
        const res = await api<{ tenure_id: string; comparison_remarks: string }>(
          `/comparison/${tenureId}/remarks`,
          {
            method: "PATCH",
            body: JSON.stringify({ remarks: raw }),
          }
        );
        const saved = res?.comparison_remarks ?? trimmed;
        lastPersistedRef.current = saved.trim();
        setValue(saved);
        onSaved?.(saved);
        setSaveState("saved");
        if (savedBadgeTimerRef.current) clearTimeout(savedBadgeTimerRef.current);
        savedBadgeTimerRef.current = setTimeout(() => setSaveState("idle"), 2000);
      } catch (err) {
        setSaveState("error");
        toast(
          err instanceof Error ? err.message : "Failed to save remarks",
          "error"
        );
      } finally {
        setSaving(false);
      }
    },
    [isReadOnly, onSaved, tenureId, toast]
  );

  const handleChange = (next: string) => {
    setValue(next);
    if (isReadOnly) return;
    if (saveState === "saved" || saveState === "error") {
      setSaveState("idle");
    }
  };

  const toggleExpanded = () => {
    setExpanded((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(EXPANDED_STORAGE_KEY, String(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  return (
    <div className="flex flex-col gap-1 min-w-0 shrink-0">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <label
            htmlFor={`comparison-remarks-${tenureId}`}
            className="text-[11px] font-bold text-[#1b1717] tracking-tight"
          >
            Remarks
          </label>
          {isDirty && saveState !== "saving" && saveState !== "error" && (
            <span className="rounded-[var(--rl-radius-sm)] bg-amber-50 border border-amber-200 px-1 py-0 text-[9.5px] font-semibold text-amber-800">
              Unsaved
            </span>
          )}
          {saveState === "saving" && (
            <span className="text-[10px] font-medium text-[#6e6e73]">Saving...</span>
          )}
          {saveState === "saved" && !saving && !isDirty && (
            <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-emerald-700">
              <Check size={10} weight="bold" />
              Saved
            </span>
          )}
          {saveState === "error" && (
            <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-[var(--rl-red)]">
              <WarningCircle size={10} weight="bold" />
              Error
            </span>
          )}
        </div>
        <div className="flex items-center gap-1">
          {!isReadOnly && (
            <button
              type="button"
              disabled={!isDirty || saving}
              onClick={() => void persistRemarks(value)}
              className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[10px] font-semibold transition-colors ${
                isDirty && !saving
                  ? "bg-[#1b1717] text-white border-[#1b1717] hover:bg-black cursor-pointer"
                  : "bg-[#f5f5f7] text-[#8e8e93] border-[#e5e5ea] cursor-not-allowed"
              }`}
              title="Save Remarks (Ctrl+Enter)"
            >
              <FloppyDisk size={10} weight="bold" />
              <span>{saving ? "Saving" : "Save"}</span>
            </button>
          )}
          <button
            type="button"
            onClick={toggleExpanded}
            className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] hover:bg-neutral-200/70 px-1.5 py-0.5 text-[10px] font-semibold text-[#454545] hover:text-[#1b1717] transition-colors cursor-pointer"
            title={expanded ? "Collapse Remarks box" : "Expand Remarks box"}
          >
            {expanded ? (
              <>
                <ArrowsInSimple size={10} weight="bold" />
                <span>Compact</span>
              </>
            ) : (
              <>
                <ArrowsOutSimple size={10} weight="bold" />
                <span>Expand</span>
              </>
            )}
          </button>
        </div>
      </div>
      <textarea
        id={`comparison-remarks-${tenureId}`}
        rows={expanded ? 6 : 2}
        disabled={isReadOnly}
        value={value}
        onFocus={() => {
          isFocusedRef.current = true;
        }}
        onBlur={() => {
          isFocusedRef.current = false;
        }}
        onChange={(e) => handleChange(e.target.value)}
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && isDirty && !saving) {
            e.preventDefault();
            void persistRemarks(value);
          }
        }}
        placeholder="Quick remarks for this comparison..."
        className={`${
          expanded ? "w-[280px] sm:w-[340px]" : "w-[220px] sm:w-[250px]"
        } rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/60 focus:bg-white px-2.5 py-1.5 text-xs text-[#1b1717] placeholder:text-[#8e8e93] leading-snug resize-y focus:outline-none focus:ring-1 focus:ring-[#1b1717] focus:border-[#1b1717] disabled:bg-neutral-100 disabled:text-neutral-400 transition-[width] duration-150`}
      />
    </div>
  );
}
