"use client";

import React from "react";
import { RotateCcw } from "lucide-react";

export type BettermentModeSelection = {
  mode: "auto" | "waived" | "no" | "not_applicable";
  waiver_betterment?: boolean;
  betterment_rate?: number | null;
  betterment_display?: string;
};

export interface BettermentEditorControlsProps {
  waiverBetterment: boolean;
  bettermentRate?: number | null;
  bettermentDisplay?: string | null;
  isAuto?: boolean;
  companyName?: string | null;
  manufactureYear?: number | null;
  onSelect: (selection: BettermentModeSelection) => void;
  disabled?: boolean;
  compact?: boolean;
}

/**
 * Shared Betterment Waiver control used in comparison inline editing,
 * Manual Quote modal, and Cover Note / Timeline policy modal.
 *
 * Uses strict percentage-free modes:
 * - Auto (Rule Engine)
 * - Yes (Waived / Exempt)
 * - No (Not waived / applicable vehicle can top up)
 * - Not Applicable (Motorcycle, Lorry, 10+ yrs, TPO/TPFT)
 */
export function BettermentEditorControls({
  waiverBetterment,
  bettermentDisplay,
  isAuto = false,
  onSelect,
  disabled = false,
  compact = false,
}: BettermentEditorControlsProps) {
  const dispLow = (bettermentDisplay || "").trim().toLowerCase();
  const isNA = dispLow === "not applicable" || dispLow === "n/a";
  const isWaived = !isAuto && !isNA && (waiverBetterment || dispLow.startsWith("yes"));
  const isNo = !isAuto && !isNA && !isWaived;

  const btnBase = compact
    ? "px-2 py-1 text-[10.5px] font-semibold rounded-[var(--rl-radius-sm)] border transition-colors cursor-pointer disabled:opacity-50"
    : "px-2.5 py-1.5 text-[11px] font-semibold rounded-[var(--rl-radius-sm)] border transition-colors cursor-pointer disabled:opacity-50";

  return (
    <div className="space-y-2">
      <div className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#fafafa] px-2.5 py-1.5 text-[10.5px] leading-snug text-[#6e6e73]">
        <div className="font-semibold text-[#1b1717]">Betterment Waiver Status:</div>
        <div>
          <strong>Yes</strong> if eligible/waived ·{" "}
          <strong>No</strong> if not waived ·{" "}
          <strong>Not Applicable</strong> for Motorcycle, Lorry, 10+ yrs, or TPO/TPFT
        </div>
      </div>

      <div className="grid grid-cols-2 gap-1.5">
        <button
          type="button"
          disabled={disabled}
          onClick={() => onSelect({ mode: "auto", betterment_rate: null })}
          className={`${btnBase} flex items-center justify-center gap-1 ${
            isAuto
              ? "bg-[#1b1717] text-white border-[#1b1717]"
              : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-[#f5f5f7]"
          }`}
          title="Recalculate automatically using vehicle type, age, and insurer rules"
        >
          <RotateCcw className="w-3 h-3" />
          Auto
        </button>

        <button
          type="button"
          disabled={disabled}
          onClick={() =>
            onSelect({
              mode: "waived",
              waiver_betterment: true,
              betterment_rate: null,
              betterment_display: "Yes",
            })
          }
          className={`${btnBase} ${
            isWaived
              ? "bg-emerald-700 text-white border-emerald-700"
              : "bg-emerald-50/70 text-emerald-800 border-emerald-200 hover:bg-emerald-100"
          }`}
        >
          Yes
        </button>

        <button
          type="button"
          disabled={disabled}
          onClick={() =>
            onSelect({
              mode: "no",
              waiver_betterment: false,
              betterment_rate: null,
              betterment_display: "No",
            })
          }
          className={`${btnBase} ${
            isNo
              ? "bg-[#1b1717] text-white border-[#1b1717]"
              : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-[#f5f5f7]"
          }`}
        >
          No
        </button>

        <button
          type="button"
          disabled={disabled}
          onClick={() =>
            onSelect({
              mode: "not_applicable",
              waiver_betterment: false,
              betterment_rate: null,
              betterment_display: "Not Applicable",
            })
          }
          className={`${btnBase} ${
            isNA
              ? "bg-amber-700 text-white border-amber-700"
              : "bg-amber-50/70 text-amber-900 border-amber-200 hover:bg-amber-100"
          }`}
        >
          Not Applicable
        </button>
      </div>
    </div>
  );
}
