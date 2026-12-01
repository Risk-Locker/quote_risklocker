"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowsOutSimple, ArrowsInSimple, Check, WarningCircle } from "@phosphor-icons/react";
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
  const latestValueRef = useRef<string>(initialValue);
  const isFocusedRef = useRef(false);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const savedBadgeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    lastPersistedRef.current = initialValue.trim();
    if (!isFocusedRef.current) {
      setValue(initialValue);
      latestValueRef.current = initialValue;
    }
  }, [initialValue, tenureId]);

  useEffect(() => {
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
      if (savedBadgeTimerRef.current) clearTimeout(savedBadgeTimerRef.current);
    };
  }, []);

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
        onSaved?.(saved);
        setSaveState("saved");
        if (savedBadgeTimerRef.current) clearTimeout(savedBadgeTimerRef.current);
        savedBadgeTimerRef.current = setTimeout(() => setSaveState("idle"), 1800);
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
    latestValueRef.current = next;
    if (isReadOnly) return;
    setSaveState("idle");
    if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    debounceTimerRef.current = setTimeout(() => {
      void persistRemarks(latestValueRef.current);
    }, 700);
  };

  const handleBlur = () => {
    isFocusedRef.current = false;
    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
      debounceTimerRef.current = null;
    }
    void persistRemarks(latestValueRef.current);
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
        <label
          htmlFor={`comparison-remarks-${tenureId}`}
          className="text-[11px] font-bold text-[#1b1717] tracking-tight"
        >
          Remarks
        </label>
        <div className="flex items-center gap-1.5">
          {saveState === "saving" && (
            <span className="text-[10px] font-medium text-[#6e6e73]">Saving...</span>
          )}
          {saveState === "saved" && !saving && (
            <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-emerald-700">
              <Check size={10} weight="bold" />
              Saved
            </span>
          )}
          {saveState === "error" && (
            <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-[var(--rl-red)]">
              <WarningCircle size={10} weight="bold" />
              Retry
            </span>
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
        onChange={(e) => handleChange(e.target.value)}
        onBlur={handleBlur}
        placeholder="Quick remarks for this comparison..."
        className={`${
          expanded ? "w-[280px] sm:w-[340px]" : "w-[220px] sm:w-[250px]"
        } rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/60 focus:bg-white px-2.5 py-1.5 text-xs text-[#1b1717] placeholder:text-[#8e8e93] leading-snug resize-y focus:outline-none focus:ring-1 focus:ring-[#1b1717] focus:border-[#1b1717] disabled:bg-neutral-100 disabled:text-neutral-400 transition-[width] duration-150`}
      />
    </div>
  );
}
