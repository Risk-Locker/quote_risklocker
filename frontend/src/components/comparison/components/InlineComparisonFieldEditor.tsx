"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowCounterClockwise, Check, PencilSimple, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { WindscreenCalcButton } from "@/components/ui/windscreen-calc-button";
import type { WindscreenLookupPayload } from "@/lib/windscreen-calculator";
import { useFloatingPopover } from "../hooks/useFloatingPopover";
import {
  BettermentEditorControls,
  type BettermentModeSelection,
} from "./BettermentEditorControls";
import {
  InlineDatePeriodPanel,
  InlineFixedCostsPanel,
  InlinePerilsPanel,
} from "./InlineComparisonPopoverPanels";
import { TowingLimitSelector } from "./TowingLimitSelector";
import type { CompanyBundleOption, ManualOverrideMeta, SelectedBundleState } from "../types";

export type InlineEditableFieldKey =
  | "policy_number"
  | "company_name"
  | "sum_insured"
  | "motor_premium"
  | "total_payable"
  | "fixed_costs"
  | "coverage_period"
  | "included_perils"
  | "vehicle_model"
  | "manufacture_year"
  | "agreed_value"
  | "waiver_betterment"
  | "towing_limit"
  | "special_perils"
  | "llp"
  | "llop"
  | "llp_llop"
  | "selected_bundle"
  | "excess"
  | "windscreen_sum_insured"
  | "notes"
  | `extra_addon:${string}`;

interface InlineComparisonFieldEditorProps {
  field: InlineEditableFieldKey;
  label: string;
  currentValue: string | number | null | undefined;
  isOverridden?: boolean;
  overrideMeta?: ManualOverrideMeta | null;
  disabled?: boolean;
  companyName?: string;
  companyBundles?: CompanyBundleOption[];
  selectedBundle?: SelectedBundleState | null;
  manufactureYear?: number | null;
  waiverBetterment?: boolean;
  bettermentRate?: number | null;
  isBettermentAuto?: boolean;
  coverageStartDate?: string | null;
  coverageEndDate?: string | null;
  canonicalPerils?: string[];
  roadTax?: number;
  runnerFee?: number;
  includeRoadTax?: boolean;
  includeRunnerFee?: boolean;
  windscreenLookupContext?: WindscreenLookupPayload;
  onSave: (patch: Record<string, any>) => Promise<void>;
  children: React.ReactNode;
}

const TOGGLE_PRESETS = ["Included", "Not Included"];
const ADDON_PRESETS = ["Yes", "No"];

const AGREED_VALUE_OPTIONS = [
  {
    label: "Yes (Agreed)",
    isActive: (cur: string) => cur.toLowerCase() === "yes" || cur.toLowerCase() === "true" || cur.toLowerCase().includes("agreed"),
    patch: { agreed_value: true, valuation_type: "agreed_value" },
  },
  {
    label: "No (Market)",
    isActive: (cur: string) => cur.toLowerCase() === "no" || cur.toLowerCase() === "false" || cur.toLowerCase().includes("market") || cur === "",
    patch: { agreed_value: false, valuation_type: "market_value" },
  },
  {
    label: "Not Applicable",
    isActive: (cur: string) => cur.toLowerCase().includes("not applicable") || cur.toLowerCase() === "n/a" || cur.toLowerCase() === "not_applicable",
    patch: { agreed_value: false, valuation_type: "not_applicable" },
  },
];

/**
 * Popover-based inline editor supporting scalar fields, 3-option Towing Limit,
 * formula-aware Betterment modes, Perils checklist, Date range, Fixed Costs, and Extra Add-ons.
 */
export function InlineComparisonFieldEditor({
  field,
  label,
  currentValue,
  isOverridden = false,
  overrideMeta = null,
  disabled = false,
  companyName,
  companyBundles = [],
  selectedBundle = null,
  manufactureYear,
  waiverBetterment,
  bettermentRate,
  isBettermentAuto = false,
  coverageStartDate,
  coverageEndDate,
  canonicalPerils,
  roadTax = 0,
  runnerFee = 0,
  includeRoadTax = true,
  includeRunnerFee = true,
  windscreenLookupContext,
  onSave,
  children,
}: InlineComparisonFieldEditorProps) {
  const [open, setOpen] = useState(false);
  const [draftValue, setDraftValue] = useState<string>("");
  const [startDateDraft, setStartDateDraft] = useState<string>("");
  const [endDateDraft, setEndDateDraft] = useState<string>("");
  const [perilsDraft, setPerilsDraft] = useState<string[]>([]);
  const [rtDraft, setRtDraft] = useState<string>("0");
  const [rfDraft, setRfDraft] = useState<string>("0");
  const [incRtDraft, setIncRtDraft] = useState<boolean>(true);
  const [incRfDraft, setIncRfDraft] = useState<boolean>(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wsCalcInfo, setWsCalcInfo] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);

  const isExtraAddonField = field.startsWith("extra_addon:");
  const isSelectedBundleField = field === "selected_bundle";
  const isTowingField = field === "towing_limit";
  const isBettermentField = field === "waiver_betterment";
  const isDatePeriodField = field === "coverage_period";
  const isPerilsField = field === "included_perils";
  const isFixedCostsField = field === "fixed_costs";

  const popoverWidthPx = isPerilsField
    ? 320
    : isTowingField || isBettermentField || isFixedCostsField || isDatePeriodField
      ? 288
      : 256;

  const handleClose = useCallback(() => setOpen(false), []);
  const { triggerRef, portalRef, coords } = useFloatingPopover(open, handleClose, popoverWidthPx);

  useEffect(() => {
    if (!open) return;
    const initStr =
      currentValue === null || currentValue === undefined
        ? field === "special_perils" || field === "llp" || field === "llop" || field === "llp_llop"
          ? "Not Included"
          : isExtraAddonField
            ? "No"
            : ""
        : String(currentValue);
    setDraftValue(initStr);
    setStartDateDraft(String(coverageStartDate || "").slice(0, 10));
    setEndDateDraft(String(coverageEndDate || "").slice(0, 10));
    setPerilsDraft(Array.isArray(canonicalPerils) ? [...canonicalPerils] : []);
    setRtDraft(String(roadTax ?? 0));
    setRfDraft(String(runnerFee ?? 0));
    setIncRtDraft(includeRoadTax !== false);
    setIncRfDraft(includeRunnerFee !== false);
    setError(null);
    setWsCalcInfo(null);
    const timer = setTimeout(() => inputRef.current?.focus(), 20);
    return () => clearTimeout(timer);
  }, [
    open,
    currentValue,
    field,
    isExtraAddonField,
    coverageStartDate,
    coverageEndDate,
    canonicalPerils,
    roadTax,
    runnerFee,
    includeRoadTax,
    includeRunnerFee,
  ]);

  const isNumericField =
    field === "excess" ||
    field === "windscreen_sum_insured" ||
    field === "sum_insured" ||
    field === "motor_premium" ||
    field === "total_payable";

  const isToggleField =
    field === "special_perils" || field === "llp" || field === "llop" || field === "llp_llop";
  const isAgreedField = field === "agreed_value";

  const handleCommit = async (overrideVal?: string) => {
    setError(null);
    setWsCalcInfo(null);

    if (isDatePeriodField) {
      if (!startDateDraft || !endDateDraft) {
        setError("Both start and end dates are required.");
        return;
      }
      if (endDateDraft < startDateDraft) {
        setError("End date cannot be earlier than start date.");
        return;
      }
      try {
        setSaving(true);
        await onSave({
          coverage_start_date: startDateDraft,
          coverage_end_date: endDateDraft,
        });
        setOpen(false);
      } catch (err: any) {
        setError(err?.message || "Failed to update dates");
      } finally {
        setSaving(false);
      }
      return;
    }

    if (isPerilsField) {
      try {
        setSaving(true);
        await onSave({ included_perils: perilsDraft });
        setOpen(false);
      } catch (err: any) {
        setError(err?.message || "Failed to update perils");
      } finally {
        setSaving(false);
      }
      return;
    }

    if (isFixedCostsField) {
      const parsedRt = parseFloat(rtDraft || "0");
      const parsedRf = parseFloat(rfDraft || "0");
      if (isNaN(parsedRt) || parsedRt < 0 || isNaN(parsedRf) || parsedRf < 0) {
        setError("Road tax and runner fee must be non-negative.");
        return;
      }
      try {
        setSaving(true);
        await onSave({
          road_tax: parsedRt,
          runner_fee: parsedRf,
          include_road_tax: incRtDraft,
          include_runner_fee: incRfDraft,
        });
        setOpen(false);
      } catch (err: any) {
        setError(err?.message || "Failed to save fixed costs");
      } finally {
        setSaving(false);
      }
      return;
    }

    const raw = (overrideVal !== undefined ? overrideVal : draftValue).trim();

    if (field === "notes" && raw.length > 160) {
      setError("Notes must be 160 characters or fewer.");
      return;
    }
    if ((field === "special_perils" || field === "llp" || field === "llop" || field === "llp_llop") && raw.length > 50) {
      setError("Value must be 50 characters or fewer.");
      return;
    }
    if (field === "towing_limit" && raw.length > 100) {
      setError("Towing limit must be 100 characters or fewer.");
      return;
    }
    if (field === "manufacture_year") {
      const yom = parseInt(raw, 10);
      if (isNaN(yom) || yom < 1950 || yom > 2050) {
        setError("Enter a valid 4-digit year (e.g. 2021).");
        return;
      }
      try {
        setSaving(true);
        await onSave({ manufacture_year: yom });
        setOpen(false);
      } catch (err: any) {
        setError(err?.message || "Failed to save YOM");
      } finally {
        setSaving(false);
      }
      return;
    }

    if (isExtraAddonField) {
      const addonKey = field.slice("extra_addon:".length);
      try {
        setSaving(true);
        await onSave({ extra_addons: { [addonKey]: raw } });
        setOpen(false);
      } catch (err: any) {
        setError(err?.message || "Failed to save add-on");
      } finally {
        setSaving(false);
      }
      return;
    }

    let payloadVal: string | number | null = raw;
    if (isNumericField) {
      if (!raw || raw.toLowerCase() === "not included") {
        payloadVal = 0;
      } else {
        const parsed = parseFloat(raw.replace(/[^0-9.-]/g, ""));
        if (isNaN(parsed) || parsed < 0) {
          setError("Enter a valid non-negative amount.");
          return;
        }
        payloadVal = parsed;
      }
    }

    try {
      setSaving(true);
      await onSave({ [field]: payloadVal });
      setOpen(false);
    } catch (err: any) {
      setError(err?.message || "Failed to save override");
    } finally {
      setSaving(false);
    }
  };

  const handlePatchSave = async (patch: Record<string, any>) => {
    try {
      setSaving(true);
      setError(null);
    setWsCalcInfo(null);
      await onSave(patch);
      setOpen(false);
    } catch (err: any) {
      setError(err?.message || "Failed to save override");
    } finally {
      setSaving(false);
    }
  };

  const handleBettermentSelect = async (sel: BettermentModeSelection) => {
    if (sel.mode === "auto") {
      await handlePatchSave({ betterment_mode: "auto" });
      return;
    }
    await handlePatchSave({
      betterment_mode: sel.mode,
      waiver_betterment: sel.waiver_betterment,
      betterment_rate: null,
      betterment_display: sel.betterment_display,
    });
  };

  const handleRevert = async () => {
    try {
      setSaving(true);
      setError(null);
    setWsCalcInfo(null);
      await onSave({ clear_override_field: field });
      setOpen(false);
    } catch (err: any) {
      setError(err?.message || "Failed to revert override");
    } finally {
      setSaving(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
    } else if (e.key === "Enter" && !e.shiftKey && !isPerilsField && !isDatePeriodField) {
      e.preventDefault();
      handleCommit();
    }
  };

  const popoverWidthClass = isPerilsField || isTowingField
    ? "w-80"
    : isBettermentField || isFixedCostsField || isDatePeriodField
      ? "w-72"
      : "w-64";

  const formatOverrideTime = (iso?: string | null): string => {
    if (!iso) return "";
    try {
      const dt = new Date(iso);
      if (Number.isNaN(dt.getTime())) return "";
      return new Intl.DateTimeFormat("en-MY", {
        day: "numeric",
        month: "short",
        hour: "numeric",
        minute: "2-digit",
      }).format(dt);
    } catch {
      return "";
    }
  };
  const overrideTimeText = formatOverrideTime(overrideMeta?.edited_at);
  const overrideTooltip = isOverridden
    ? overrideMeta?.actor_name
      ? `Edited by ${overrideMeta.actor_name}: ${overrideMeta.before_value || "—"} → ${overrideMeta.after_value || "—"}${overrideTimeText ? ` (${overrideTimeText})` : ""} — click to edit or revert`
      : `Edit ${label} (Manual override active)`
    : `Edit ${label}`;

  return (
    <div className="relative inline-flex items-center gap-1 group max-w-full" ref={triggerRef}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        title={overrideTooltip}
        className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] px-1.5 -mx-1.5 py-0.5 hover:bg-[#f5f5f7] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1b1717] transition-colors cursor-pointer text-right"
      >
        {children}
        {isOverridden ? (
          <span className="ml-0.5 max-w-[92px] truncate rounded-[4px] bg-amber-100 text-amber-900 border border-amber-300 px-1 py-0 text-[9px] font-bold uppercase tracking-tight shrink-0">
            {overrideMeta?.actor_name ? `Manual · ${overrideMeta.actor_name}` : "Manual"}
          </span>
        ) : (
          <PencilSimple
            size={11}
            weight="bold"
            className="text-[#6e6e73] opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity shrink-0 no-print"
          />
        )}
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={portalRef}
            role="dialog"
            aria-label={`Edit ${label}`}
            onKeyDown={handleKeyDown}
            style={{ top: `${coords.top}px`, left: `${coords.left}px` }}
            className={`fixed z-[70] ${popoverWidthClass} rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white p-3 shadow-xl text-left space-y-2.5 no-print`}
          >
          <div className="flex items-center justify-between gap-2 pb-1 border-b border-[#e5e5ea]">
            <span className="text-[11px] font-bold text-[#1b1717]">{label}</span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-[#6e6e73] hover:text-[#1b1717] p-0.5 rounded-[var(--rl-radius-sm)] cursor-pointer"
              aria-label="Close inline editor"
            >
              <X size={12} weight="bold" />
            </button>
          </div>

          {isAgreedField && (
            <div className="grid grid-cols-2 gap-1.5">
              {AGREED_VALUE_OPTIONS.map((opt) => {
                const active = opt.isActive(draftValue);
                return (
                  <button
                    key={opt.label}
                    type="button"
                    disabled={saving}
                    onClick={() => handlePatchSave(opt.patch)}
                    className={`px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer ${
                      active
                        ? "bg-[#1b1717] text-white border-[#1b1717]"
                        : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea] hover:bg-[#e5e5ea]"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          )}

          {isBettermentField && (
            <BettermentEditorControls
              waiverBetterment={waiverBetterment ?? draftValue.trim().toLowerCase().startsWith("yes")}
              bettermentRate={bettermentRate}
              bettermentDisplay={String(currentValue ?? draftValue)}
              isAuto={isBettermentAuto}
              companyName={companyName}
              manufactureYear={manufactureYear}
              onSelect={handleBettermentSelect}
              disabled={saving}
              compact
            />
          )}

          {isToggleField && (
            <div className="grid grid-cols-2 gap-1.5">
              {TOGGLE_PRESETS.map((opt) => {
                const active = draftValue.toLowerCase() === opt.toLowerCase();
                return (
                  <button
                    key={opt}
                    type="button"
                    disabled={saving}
                    onClick={() => handleCommit(opt)}
                    className={`px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer ${
                      active
                        ? "bg-[#1b1717] text-white border-[#1b1717]"
                        : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea] hover:bg-[#e5e5ea]"
                    }`}
                  >
                    {opt}
                  </button>
                );
              })}
            </div>
          )}

          {isExtraAddonField && (
            <div className="grid grid-cols-2 gap-1.5">
              {ADDON_PRESETS.map((opt) => {
                const active = draftValue.toLowerCase() === opt.toLowerCase();
                return (
                  <button
                    key={opt}
                    type="button"
                    disabled={saving}
                    onClick={() => handleCommit(opt)}
                    className={`px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer ${
                      active
                        ? "bg-[#1b1717] text-white border-[#1b1717]"
                        : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea] hover:bg-[#e5e5ea]"
                    }`}
                  >
                    {opt === "Yes" ? "Included" : "Not Included"}
                  </button>
                );
              })}
            </div>
          )}

          {isSelectedBundleField && (
            <div className="space-y-1.5 max-h-60 overflow-y-auto pr-0.5">
              <button
                type="button"
                disabled={saving}
                onClick={() => handlePatchSave({ clear_selected_bundle: true })}
                className={`w-full text-left px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer ${
                  !selectedBundle
                    ? "bg-[#1b1717] text-white border-[#1b1717]"
                    : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea] hover:bg-[#e5e5ea]"
                }`}
              >
                Not Included (Base Policy)
              </button>
              {companyBundles.map((b) => (
                <div key={b.bundle_id} className="space-y-1 pt-1 border-t border-[#e5e5ea]">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-[#6e6e73] px-1">
                    {b.name}
                  </div>
                  <div className="space-y-1">
                    {b.tiers.map((t) => {
                      const isActive =
                        selectedBundle?.bundle_id === b.bundle_id &&
                        selectedBundle?.tier_id === t.tier_id;
                      const tierText =
                        b.has_plan_tiers && t.label.toLowerCase() !== "default"
                          ? t.label
                          : b.name;
                      return (
                        <button
                          key={t.tier_id}
                          type="button"
                          disabled={saving}
                          onClick={() =>
                            handlePatchSave({
                              selected_bundle: {
                                bundle_id: b.bundle_id,
                                bundle_key: b.bundle_key,
                                bundle_name: b.name,
                                tier_id: t.tier_id,
                                tier_key: t.tier_key,
                                tier_label: t.label,
                                towing_effect: t.towing_effect ?? null,
                              },
                            })
                          }
                          className={`w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer ${
                            isActive
                              ? "bg-emerald-700 text-white border-emerald-700"
                              : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-emerald-50"
                          }`}
                        >
                          <span className="truncate">{tierText}</span>
                          {t.towing_effect && (
                            <span
                              className={`text-[9.5px] font-mono shrink-0 ${
                                isActive ? "text-emerald-100" : "text-[#6e6e73]"
                              }`}
                            >
                              Tow: {t.towing_effect}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}

          {isTowingField && (
            <div className="space-y-2">
              <TowingLimitSelector
                value={draftValue}
                onChange={setDraftValue}
                disabled={saving}
                compact
              />
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={saving}
                onClick={() => handleCommit(draftValue)}
                className="w-full"
              >
                <Check size={12} weight="bold" />
                Save Towing Limit
              </Button>
            </div>
          )}

          {isDatePeriodField && (
            <InlineDatePeriodPanel
              startDate={startDateDraft}
              endDate={endDateDraft}
              onStartDateChange={setStartDateDraft}
              onEndDateChange={setEndDateDraft}
              onSave={() => handleCommit()}
              saving={saving}
            />
          )}

          {isPerilsField && (
            <InlinePerilsPanel
              perils={perilsDraft}
              onChange={setPerilsDraft}
              onSave={() => handleCommit()}
              saving={saving}
            />
          )}

          {isFixedCostsField && (
            <InlineFixedCostsPanel
              incRt={incRtDraft}
              incRf={incRfDraft}
              rtDraft={rtDraft}
              rfDraft={rfDraft}
              onIncRtChange={setIncRtDraft}
              onIncRfChange={setIncRfDraft}
              onRtChange={setRtDraft}
              onRfChange={setRfDraft}
              onSave={() => handleCommit()}
              saving={saving}
            />
          )}

          {!isAgreedField &&
            !isBettermentField &&
            !isTowingField &&
            !isExtraAddonField &&
            !isSelectedBundleField &&
            !isDatePeriodField &&
            !isPerilsField &&
            !isFixedCostsField && (
              <div className="space-y-1.5">
                {field === "windscreen_sum_insured" && windscreenLookupContext && (
                  <div className="flex items-center justify-end">
                    <WindscreenCalcButton
                      compact
                      label="Auto-calc"
                      lookupPayload={windscreenLookupContext}
                      onCalculated={(res) => {
                        if (res.coverage_amount != null) {
                          setDraftValue(String(res.coverage_amount));
                        }
                      }}
                      onStatusChange={({ info, error: calcErr }) => {
                        setWsCalcInfo(info);
                        if (calcErr) setError(calcErr);
                        else setError(null);
                      }}
                    />
                  </div>
                )}
                <div className="flex items-center gap-1.5">
                  {field === "notes" ? (
                    <textarea
                      ref={(el) => {
                        inputRef.current = el;
                      }}
                      rows={2}
                      maxLength={160}
                      value={draftValue}
                      onChange={(e) => setDraftValue(e.target.value)}
                      placeholder="Enter note (max 160 chars)..."
                      className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-xs text-[#1b1717] focus:border-[#1b1717] focus:outline-none"
                    />
                  ) : (
                    <input
                      ref={(el) => {
                        inputRef.current = el;
                      }}
                      type={isNumericField || field === "manufacture_year" ? "number" : "text"}
                      step={field === "manufacture_year" ? "1" : isNumericField ? "0.01" : undefined}
                      min={isNumericField ? "0" : field === "manufacture_year" ? "1950" : undefined}
                      value={draftValue}
                      onChange={(e) => {
                        setDraftValue(e.target.value);
                        if (wsCalcInfo) setWsCalcInfo(null);
                      }}
                      placeholder={isNumericField ? "0.00" : `Enter ${label.toLowerCase()}...`}
                      className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-xs text-[#1b1717] focus:border-[#1b1717] focus:outline-none"
                    />
                  )}
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => handleCommit()}
                    title="Save (Enter)"
                    className="shrink-0 rounded-[var(--rl-radius-sm)] bg-[#1b1717] text-white p-1.5 hover:bg-black disabled:opacity-50 cursor-pointer"
                  >
                    <Check size={12} weight="bold" />
                  </button>
                </div>
                {wsCalcInfo && <p className="text-[10px] font-medium text-blue-700">{wsCalcInfo}</p>}
              </div>
            )}

          {error && <p className="text-[10px] font-semibold text-[#ed1c24]">{error}</p>}

          {isOverridden && overrideMeta?.actor_name && (
            <div className="rounded-[var(--rl-radius-sm)] border border-amber-200 bg-amber-50/80 px-2 py-1.5 text-[10px] text-amber-950 space-y-0.5">
              <div className="font-bold">
                Manually edited by {overrideMeta.actor_name}
                {overrideTimeText ? ` · ${overrideTimeText}` : ""}
              </div>
              <div className="font-mono text-[9.5px] text-amber-900/90 truncate">
                {overrideMeta.before_value || "—"} → {overrideMeta.after_value || "—"}
              </div>
            </div>
          )}

          {isOverridden && (
            <button
              type="button"
              disabled={saving}
              onClick={handleRevert}
              className="w-full inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] px-2 py-1 text-[10px] font-semibold text-[#6e6e73] hover:text-[#1b1717] hover:bg-[#e5e5ea] cursor-pointer"
            >
              <ArrowCounterClockwise size={11} weight="bold" />
              <span>Revert to extracted</span>
            </button>
          )}
        </div>,
          document.body
        )}
    </div>
  );
}
