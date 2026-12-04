"use client";

import React from "react";
import { Eye, EyeSlash } from "@phosphor-icons/react";

export interface FieldVisibilityEyeControlsProps {
  fieldKey: string;
  fieldLabel: string;
  hideRow: boolean;
  hideValue: boolean;
  onToggle: (fieldKey: string, mode: "hide_row" | "hide_value") => void;
  disabled?: boolean;
}

export function FieldVisibilityEyeControls({
  fieldKey,
  fieldLabel,
  hideRow,
  hideValue,
  onToggle,
  disabled = false,
}: FieldVisibilityEyeControlsProps) {
  return (
    <span className="inline-flex items-center gap-0.5 shrink-0" role="group" aria-label={`${fieldLabel} visibility`}>
      <button
        type="button"
        disabled={disabled}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          onToggle(fieldKey, "hide_row");
        }}
        title={
          hideRow
            ? `Show entire "${fieldLabel}" line on quotation`
            : `Hide entire "${fieldLabel}" line on quotation (collapses row)`
        }
        aria-label={hideRow ? `Show row for ${fieldLabel}` : `Hide row for ${fieldLabel}`}
        aria-pressed={hideRow}
        className={`inline-flex items-center justify-center rounded px-1 py-0.5 text-[10px] border transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
          hideRow
            ? "bg-red-50 text-red-700 border-red-300 font-bold"
            : "bg-white text-[var(--rl-text-muted)] border-[var(--rl-border)] hover:text-[var(--rl-text-strong)] hover:bg-neutral-50"
        }`}
      >
        {hideRow ? <EyeSlash size={11} weight="bold" /> : <Eye size={11} weight="regular" />}
      </button>
      <button
        type="button"
        disabled={disabled}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          onToggle(fieldKey, "hide_value");
        }}
        title={
          hideValue
            ? `Show value for "${fieldLabel}" on quotation`
            : `Hide value only for "${fieldLabel}" on quotation (keeps label)`
        }
        aria-label={hideValue ? `Show value for ${fieldLabel}` : `Hide value for ${fieldLabel}`}
        aria-pressed={hideValue}
        className={`inline-flex items-center justify-center rounded px-1 py-0.5 text-[10px] border transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
          hideValue
            ? "bg-amber-50 text-amber-800 border-amber-300 font-bold"
            : "bg-white text-[var(--rl-text-muted)] border-[var(--rl-border)] hover:text-[var(--rl-text-strong)] hover:bg-neutral-50"
        }`}
      >
        {hideValue ? <EyeSlash size={11} weight="bold" /> : <Eye size={11} weight="regular" />}
      </button>
    </span>
  );
}

export function FieldQuickPresetChips({
  presets,
  currentValue,
  onSelect,
  disabled = false,
}: {
  presets: string[];
  currentValue: string;
  onSelect: (preset: string) => void;
  disabled?: boolean;
}) {
  const curUpper = String(currentValue || "").trim().toUpperCase();
  return (
    <span className="inline-flex items-center gap-1 shrink-0">
      {presets.map((preset) => {
        const active = curUpper === preset.toUpperCase();
        return (
          <button
            key={preset}
            type="button"
            disabled={disabled}
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              onSelect(preset);
            }}
            className={`rounded border px-1.5 py-0.5 text-[9px] font-bold transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              active
                ? "bg-[var(--rl-black)] text-white border-[var(--rl-black)]"
                : "bg-neutral-50 text-[var(--rl-text-muted)] border-[var(--rl-border)] hover:bg-neutral-100 hover:text-[var(--rl-text-strong)]"
            }`}
            title={`Set value to ${preset}`}
          >
            {preset}
          </button>
        );
      })}
    </span>
  );
}
