"use client";

import React, { useState } from "react";
import { ArrowsClockwise } from "@phosphor-icons/react";
import {
  calculateWindscreenFromCatalog,
  type WindscreenLookupPayload,
  type WindscreenLookupResponse,
} from "@/lib/windscreen-calculator";

interface WindscreenCalcButtonProps {
  lookupPayload: WindscreenLookupPayload;
  onCalculated: (result: WindscreenLookupResponse) => void;
  onStatusChange?: (status: { info: string | null; error: string | null }) => void;
  disabled?: boolean;
  label?: string;
  compact?: boolean;
  className?: string;
}

/**
 * On-demand Windscreen2U calculator helper button for manual windscreen inputs.
 */
export function WindscreenCalcButton({
  lookupPayload,
  onCalculated,
  onStatusChange,
  disabled = false,
  label = "Calculate",
  compact = false,
  className = "",
}: WindscreenCalcButtonProps) {
  const [calculating, setCalculating] = useState(false);

  const handleClick = async () => {
    if (calculating || disabled) return;
    onStatusChange?.({ info: null, error: null });
    try {
      setCalculating(true);
      const res = await calculateWindscreenFromCatalog(lookupPayload);
      if (res.matched && res.coverage_amount != null) {
        onCalculated(res);
        const premStr =
          res.premium_amount != null
            ? ` · Est. 15%: RM ${Number(res.premium_amount).toLocaleString("en-MY", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}`
            : "";
        onStatusChange?.({
          info: `Windscreen2U: ${res.matched_label || "Matched"}${premStr}`,
          error: null,
        });
      } else {
        onStatusChange?.({
          info: null,
          error: res.reason || "No exact Windscreen2U match — enter amount manually.",
        });
      }
    } catch (err: unknown) {
      onStatusChange?.({
        info: null,
        error: err instanceof Error ? err.message : "Failed to calculate windscreen coverage.",
      });
    } finally {
      setCalculating(false);
    }
  };

  return (
    <button
      type="button"
      disabled={disabled || calculating}
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => void handleClick()}
      title="Look up Windscreen2U standard coverage for this vehicle"
      className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-blue-200 bg-blue-50/70 font-semibold text-blue-700 hover:bg-blue-100 hover:text-blue-900 transition-colors cursor-pointer disabled:opacity-50 shrink-0 ${
        compact ? "px-1.5 py-0.5 text-[10px]" : "px-2 py-1 text-[11px]"
      } ${className}`}
    >
      <ArrowsClockwise size={compact ? 11 : 12} className={calculating ? "animate-spin" : ""} />
      <span>{calculating ? "Calculating..." : label}</span>
    </button>
  );
}
