"use client";

import React, { useEffect, useState } from "react";
import { FloppyDisk, ShieldCheck } from "@phosphor-icons/react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { WindscreenCalcButton } from "@/components/ui/windscreen-calc-button";
import {
  BettermentEditorControls,
  type BettermentModeSelection,
} from "./BettermentEditorControls";
import { isMotorcycleOrLorryType } from "@/lib/vehicle-classification";
import { DEFAULT_DYNAMIC_ADDON_CATALOG } from "./DynamicAddonsControl";
import { PerilsChecklistEditor } from "./PerilsChecklistEditor";
import { TowingLimitSelector } from "./TowingLimitSelector";
import type { CompanyAddonCatalog, DynamicAddonDefinition, SelectedBundleState } from "../types";

export interface EditCoverNoteModalProps {
  isOpen: boolean;
  onClose: () => void;
  covernotePolicy: Record<string, any> | null | undefined;
  roadTax: number;
  runnerFee: number;
  includeRoadTax?: boolean;
  includeRunnerFee?: boolean;
  vehicleModel?: string;
  carBrand?: string | null;
  vehicleType?: string | null;
  tenureId?: string | null;
  manufactureYear?: number | null;
  dynamicAddonCatalog?: DynamicAddonDefinition[];
  companyCatalog?: CompanyAddonCatalog | null;
  onAddCustomAddon?: (label: string) => Promise<void>;
  title?: string;
  subtitle?: string;
  onSave: (patch: Record<string, any>) => Promise<void>;
}

const ADDON_KEY_TO_PERIL_TAG: Record<string, string> = {
  ehailing: "E-HAILING",
  srcc: "SRCC",
  child_seat: "CHILD SEAT",
  respray: "RESPRAY",
  ev_battery: "EV BATTERY",
  ev_other: "EV CHARGE",
};

/**
 * Complete Issued Cover Note editor dialog supporting Policy #, Insurer, Dates,
 * Model/YOM, Sum Insured, Motor Premium, Total Payable, Fixed Costs toggles,
 * 3-option Towing, Betterment modes/schedule, Interactive Included Perils, and Extra Add-ons.
 */
export function EditCoverNoteModal({
  isOpen,
  onClose,
  covernotePolicy,
  roadTax,
  runnerFee,
  includeRoadTax = true,
  includeRunnerFee = true,
  vehicleModel = "",
  carBrand = null,
  vehicleType = null,
  tenureId = null,
  manufactureYear = null,
  dynamicAddonCatalog = DEFAULT_DYNAMIC_ADDON_CATALOG,
  companyCatalog = null,
  onAddCustomAddon,
  title,
  subtitle,
  onSave,
}: EditCoverNoteModalProps) {
  const [policyNumber, setPolicyNumber] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [modelInput, setModelInput] = useState("");
  const [yomInput, setYomInput] = useState("");
  const [sumInsured, setSumInsured] = useState("");
  const [motorPremium, setMotorPremium] = useState("");
  const [totalPayableInput, setTotalPayableInput] = useState("");
  const [lastEditedFinancial, setLastEditedFinancial] = useState<"motor" | "total">("motor");
  const [rtInput, setRtInput] = useState("0");
  const [rfInput, setRfInput] = useState("0");
  const [incRt, setIncRt] = useState(true);
  const [incRf, setIncRf] = useState(true);
  const [valuationType, setValuationType] = useState<"agreed_value" | "market_value" | "not_applicable">("market_value");
  const [excess, setExcess] = useState("");
  const [ncdInput, setNcdInput] = useState("");
  const [windscreen, setWindscreen] = useState("");
  const [wsCalcStatus, setWsCalcStatus] = useState<{ info: string | null; error: string | null }>({
    info: null,
    error: null,
  });
  const [towingLimit, setTowingLimit] = useState("Unlimited");
  const [specialPerils, setSpecialPerils] = useState<"Included" | "Not Included">("Not Included");
  const [llp, setLlp] = useState<"Included" | "Not Included">("Not Included");
  const [llop, setLlop] = useState<"Included" | "Not Included">("Not Included");
  const [waiverBetterment, setWaiverBetterment] = useState(false);
  const [bettermentRate, setBettermentRate] = useState<number | null>(null);
  const [bettermentMode, setBettermentMode] = useState<"auto" | "waived" | "no" | "not_applicable">("auto");
  const [bettermentDisplay, setBettermentDisplay] = useState<string>("");
  const [includedPerils, setIncludedPerils] = useState<string[]>([]);
  const [extraAddons, setExtraAddons] = useState<Record<string, string>>({});
  const [selectedBundle, setSelectedBundle] = useState<SelectedBundleState | null>(null);
  const [clearBundle, setClearBundle] = useState(false);
  const [customAddonInput, setCustomAddonInput] = useState("");
  const [creatingCustomAddon, setCreatingCustomAddon] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen || !covernotePolicy) return;
    setPolicyNumber(String(covernotePolicy.policy_number || ""));
    setCompanyName(String(covernotePolicy.company_name || ""));
    setStartDate(String(covernotePolicy.coverage_start_date || "").slice(0, 10));
    setEndDate(String(covernotePolicy.coverage_end_date || "").slice(0, 10));
    setModelInput(String(covernotePolicy.vehicle_model || vehicleModel || ""));
    const yomVal = covernotePolicy.manufacture_year ?? manufactureYear;
    setYomInput(yomVal != null ? String(yomVal) : "");
    setSumInsured(covernotePolicy.sum_insured != null ? String(covernotePolicy.sum_insured) : "0");

    const mp = covernotePolicy.exact_motor_premium ?? covernotePolicy.motor_premium ?? 0;
    const tp = covernotePolicy.exact_total_payable ?? covernotePolicy.total_payable ?? mp;
    setMotorPremium(String(mp));
    setTotalPayableInput(String(tp));
    setLastEditedFinancial("motor");

    const effRtVal = covernotePolicy.road_tax ?? roadTax ?? 0;
    const effRfVal = covernotePolicy.runner_fee ?? runnerFee ?? 0;
    setRtInput(String(effRtVal));
    setRfInput(String(effRfVal));
    setIncRt(covernotePolicy.include_road_tax !== undefined ? Boolean(covernotePolicy.include_road_tax) : includeRoadTax !== false);
    setIncRf(covernotePolicy.include_runner_fee !== undefined ? Boolean(covernotePolicy.include_runner_fee) : includeRunnerFee !== false);

    setValuationType(
      covernotePolicy.agreed_value || covernotePolicy.valuation_type === "agreed_value"
        ? "agreed_value"
        : covernotePolicy.valuation_type === "not_applicable"
          ? "not_applicable"
          : "market_value"
    );
    setExcess(covernotePolicy.excess != null ? String(covernotePolicy.excess) : "0");
    setNcdInput(covernotePolicy.ncd_percentage != null ? String(covernotePolicy.ncd_percentage) : "");
    setWindscreen(covernotePolicy.windscreen_sum_insured != null ? String(covernotePolicy.windscreen_sum_insured) : "0");
    setWsCalcStatus({ info: null, error: null });
    const isMotoOrLorry = isMotorcycleOrLorryType(vehicleType);
    setTowingLimit(String(covernotePolicy.towing_limit || covernotePolicy.towing_km || (isMotoOrLorry ? "Not Included" : "Unlimited")));
    setSpecialPerils(
      covernotePolicy.special_perils && !String(covernotePolicy.special_perils).toLowerCase().includes("not")
        ? "Included"
        : "Not Included"
    );
    setLlp(
      covernotePolicy.llp && !String(covernotePolicy.llp).toLowerCase().includes("not")
        ? "Included"
        : "Not Included"
    );
    setLlop(
      covernotePolicy.llop && !String(covernotePolicy.llop).toLowerCase().includes("not")
        ? "Included"
        : "Not Included"
    );
    const wb = Boolean(covernotePolicy.waiver_betterment);
    const disp = String(covernotePolicy.betterment_display || (wb ? "Yes" : isMotoOrLorry ? "Not Applicable" : "No"));
    const isNA = disp.trim().toLowerCase() === "not applicable" || disp.trim().toLowerCase() === "n/a";
    setWaiverBetterment(wb);
    setBettermentRate(null);
    setBettermentDisplay(disp);
    setBettermentMode(
      covernotePolicy.betterment_is_auto ? "auto" : wb ? "waived" : isNA ? "not_applicable" : "no"
    );
    setIncludedPerils(Array.isArray(covernotePolicy.canonical_perils) ? [...covernotePolicy.canonical_perils] : []);
    setExtraAddons(
      covernotePolicy.extra_addons && typeof covernotePolicy.extra_addons === "object"
        ? { ...covernotePolicy.extra_addons }
        : {}
    );
    setSelectedBundle(covernotePolicy.selected_bundle || null);
    setClearBundle(false);
    setCustomAddonInput("");
    setError(null);
  }, [isOpen, covernotePolicy, roadTax, runnerFee, includeRoadTax, includeRunnerFee, vehicleModel, manufactureYear]);

  if (!covernotePolicy) return null;

  const parsedRt = parseFloat(rtInput || "0") || 0;
  const parsedRf = parseFloat(rfInput || "0") || 0;
  const activeFixed = (incRt ? parsedRt : 0) + (incRf ? parsedRf : 0);

  const handleMotorChange = (val: string) => {
    setMotorPremium(val);
    setLastEditedFinancial("motor");
    const num = parseFloat(val);
    if (Number.isFinite(num) && num >= 0) {
      setTotalPayableInput((num + activeFixed).toFixed(2));
    }
  };

  const handleTotalChange = (val: string) => {
    setTotalPayableInput(val);
    setLastEditedFinancial("total");
    const num = parseFloat(val);
    if (Number.isFinite(num) && num >= 0) {
      setMotorPremium(Math.max(0, num - activeFixed).toFixed(2));
    }
  };

  const handleBettermentSelect = (sel: BettermentModeSelection) => {
    setBettermentMode(sel.mode);
    setBettermentRate(null);
    if (sel.mode === "waived") {
      setWaiverBetterment(true);
      setBettermentDisplay("Yes");
      setIncludedPerils((prev) => Array.from(new Set([...prev, "BETTERMENT"])));
    } else if (sel.mode === "not_applicable") {
      setWaiverBetterment(false);
      setBettermentDisplay("Not Applicable");
      setIncludedPerils((prev) => prev.filter((p) => p !== "BETTERMENT"));
    } else if (sel.mode === "no") {
      setWaiverBetterment(false);
      setBettermentDisplay("No");
      setIncludedPerils((prev) => prev.filter((p) => p !== "BETTERMENT"));
    } else {
      setBettermentDisplay("");
    }
  };

  const handlePerilsChange = (nextPerils: string[]) => {
    setIncludedPerils(nextPerils);
    const upperSet = new Set(nextPerils.map((p) => p.toUpperCase()));
    setSpecialPerils(upperSet.has("FLOOD") ? "Included" : "Not Included");
    setLlp(upperSet.has("LLP") ? "Included" : "Not Included");
    setLlop(upperSet.has("LLOP") ? "Included" : "Not Included");
    if (!upperSet.has("WINDSCREEN")) {
      setWindscreen("0");
    }
    if (!upperSet.has("TOWING")) {
      setTowingLimit("Not Included");
    } else if (["no towing", "not included"].includes(towingLimit.trim().toLowerCase())) {
      setTowingLimit("Unlimited");
    }
    setExtraAddons((prev) => {
      const next = { ...prev };
      for (const [k, tag] of Object.entries(ADDON_KEY_TO_PERIL_TAG)) {
        next[k] = upperSet.has(tag) ? "Yes" : "No";
      }
      return next;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const parsedSi = parseFloat(sumInsured || "0");
    const parsedPrem = parseFloat(motorPremium || "0");
    const parsedTotal = parseFloat(totalPayableInput || "0");
    const parsedEx = parseFloat(excess || "0");
    const trimmedNcd = ncdInput.trim();
    const parsedNcd = trimmedNcd !== "" ? parseFloat(trimmedNcd) : null;
    const parsedWs = parseFloat(windscreen || "0");
    const parsedYom = yomInput.trim() ? parseInt(yomInput.trim(), 10) : null;

    if (!Number.isFinite(parsedSi) || parsedSi < 0) {
      setError("Sum Insured must be a non-negative amount.");
      return;
    }
    if (!Number.isFinite(parsedPrem) || parsedPrem < 0) {
      setError("Motor Premium must be a non-negative amount.");
      return;
    }
    if (!Number.isFinite(parsedTotal) || parsedTotal < 0) {
      setError("Total Payable must be a non-negative amount.");
      return;
    }
    if (!Number.isFinite(parsedEx) || parsedEx < 0) {
      setError("Excess must be a non-negative amount.");
      return;
    }
    if (parsedNcd !== null && (!Number.isFinite(parsedNcd) || parsedNcd < 0 || parsedNcd > 100)) {
      setError("NCD percentage must be between 0 and 100%.");
      return;
    }
    if (!Number.isFinite(parsedWs) || parsedWs < 0) {
      setError("Windscreen limit must be a non-negative amount.");
      return;
    }
    if (parsedYom !== null && (isNaN(parsedYom) || parsedYom < 1950 || parsedYom > 2050)) {
      setError("YOM must be a valid 4-digit year.");
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      setError("Cover End Date cannot be earlier than Cover Start Date.");
      return;
    }

    const patchPayload: Record<string, any> = {
      policy_number: policyNumber.trim(),
      company_name: companyName.trim() || covernotePolicy.company_name,
      ...(startDate ? { coverage_start_date: startDate } : {}),
      ...(endDate ? { coverage_end_date: endDate } : {}),
      ...(modelInput.trim() ? { vehicle_model: modelInput.trim() } : {}),
      ...(parsedYom !== null ? { manufacture_year: parsedYom } : {}),
      sum_insured: parsedSi,
      road_tax: parsedRt,
      runner_fee: parsedRf,
      include_road_tax: incRt,
      include_runner_fee: incRf,
      agreed_value: valuationType === "agreed_value",
      valuation_type: valuationType,
      excess: parsedEx,
      ...(parsedNcd !== null && parsedNcd !== Number(covernotePolicy.ncd_percentage ?? NaN) ? { ncd_percentage: parsedNcd } : {}),
      windscreen_sum_insured: parsedWs,
      towing_limit: towingLimit.trim() || (isMotorcycleOrLorryType(vehicleType) ? "Not Included" : "Unlimited"),
      special_perils: specialPerils,
      llp: llp,
      llop: llop,
      llp_llop: llp === "Included" || llop === "Included" ? "Included" : "Not Included",
      included_perils: includedPerils,
      extra_addons: extraAddons,
      ...(selectedBundle
        ? { selected_bundle: selectedBundle }
        : clearBundle
          ? { clear_selected_bundle: true }
          : {}),
      betterment_mode: bettermentMode,
    };

    if (lastEditedFinancial === "total") {
      patchPayload.total_payable = parsedTotal;
      patchPayload.is_net_total_payable = false;
    } else {
      patchPayload.motor_premium = parsedPrem;
    }

    if (bettermentMode !== "auto") {
      patchPayload.waiver_betterment = waiverBetterment;
      patchPayload.betterment_rate = null;
      patchPayload.betterment_display = bettermentDisplay || undefined;
    }

    try {
      setSaving(true);
      await onSave(patchPayload);
      onClose();
    } catch (err: any) {
      setError(err?.message || "Failed to update Cover Note details.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(next) => {
        if (!next && !saving) onClose();
      }}
      title={title || "Edit Issued Cover Note"}
      description={
        subtitle ||
        "Changes apply strictly to this Cover Note and linked vehicle tenure ledger — competing underwriter quotations remain untouched."
      }
      maxWidth="2xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="max-h-[68vh] overflow-y-auto pr-1 space-y-4">
          {/* Identity & Period */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Cover Note / Policy #
              </label>
              <Input
                value={policyNumber}
                onChange={(e) => setPolicyNumber(e.target.value)}
                placeholder="e.g. TMCA7642479"
                className="font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Underwriter / Insurer
              </label>
              <Input
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                placeholder="e.g. Takaful Malaysia"
                className="text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Cover Start Date
              </label>
              <Input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Cover End Date
              </label>
              <Input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="font-mono text-xs"
              />
            </div>
          </div>

          {/* Vehicle Model & YOM */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Vehicle Model
              </label>
              <Input
                value={modelInput}
                onChange={(e) => setModelInput(e.target.value)}
                placeholder="e.g. Proton Saga Premium AT"
                className="text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                YOM
              </label>
              <Input
                type="number"
                min="1950"
                max="2050"
                value={yomInput}
                onChange={(e) => setYomInput(e.target.value)}
                placeholder="2021"
                className="font-mono text-xs"
              />
            </div>
          </div>

          {/* Financials & Fixed Costs */}
          <div className="grid grid-cols-1 sm:grid-cols-5 gap-3">
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Sum Insured (RM)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={sumInsured}
                onChange={(e) => setSumInsured(e.target.value)}
                className="font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Motor Premium (RM)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={motorPremium}
                onChange={(e) => handleMotorChange(e.target.value)}
                className="font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Premium Payable (RM)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={totalPayableInput}
                onChange={(e) => handleTotalChange(e.target.value)}
                className="font-mono text-xs font-bold"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Excess (RM)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={excess}
                onChange={(e) => setExcess(e.target.value)}
                className="font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                NCD (%)
              </label>
              <Input
                type="number"
                step="any"
                min="0"
                max="100"
                value={ncdInput}
                onChange={(e) => setNcdInput(e.target.value)}
                placeholder="e.g. 12.56"
                className="font-mono text-xs"
              />
            </div>
          </div>

          {/* Road Tax & Runner Fee toggles */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-[#f5f5f7] p-2.5">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-[#1b1717] flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={incRt} onChange={(e) => setIncRt(e.target.checked)} />
                Include Road Tax (RM)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={rtInput}
                onChange={(e) => setRtInput(e.target.value)}
                className="w-24 h-8 font-mono text-xs bg-white"
              />
            </div>
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-[#1b1717] flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={incRf} onChange={(e) => setIncRf(e.target.checked)} />
                Include Runner Fee (RM)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={rfInput}
                onChange={(e) => setRfInput(e.target.value)}
                className="w-24 h-8 font-mono text-xs bg-white"
              />
            </div>
          </div>

          {/* Agreed Value & Windscreen / Special Perils / LLP */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Valuation Type
              </label>
              <div className="grid grid-cols-3 gap-1.5">
                <button
                  type="button"
                  onClick={() => setValuationType("agreed_value")}
                  className={`py-2 px-2 rounded-[var(--rl-radius-sm)] text-xs font-semibold border cursor-pointer ${
                    valuationType === "agreed_value" ? "bg-[#1b1717] text-white border-[#1b1717]" : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea]"
                  }`}
                >
                  Agreed
                </button>
                <button
                  type="button"
                  onClick={() => setValuationType("market_value")}
                  className={`py-2 px-2 rounded-[var(--rl-radius-sm)] text-xs font-semibold border cursor-pointer ${
                    valuationType === "market_value" ? "bg-[#1b1717] text-white border-[#1b1717]" : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea]"
                  }`}
                >
                  Market
                </button>
                <button
                  type="button"
                  onClick={() => setValuationType("not_applicable")}
                  className={`py-2 px-2 rounded-[var(--rl-radius-sm)] text-xs font-semibold border cursor-pointer ${
                    valuationType === "not_applicable" ? "bg-[#1b1717] text-white border-[#1b1717]" : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea]"
                  }`}
                >
                  N/A
                </button>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between gap-2 mb-1">
                <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  Windscreen (RM)
                </label>
                <WindscreenCalcButton
                  compact
                  label="Calculate"
                  lookupPayload={{
                    tenure_id: covernotePolicy?.tenure_id || tenureId,
                    session_id: covernotePolicy?.session_id,
                    brand: carBrand || undefined,
                    model: modelInput.trim() || vehicleModel || undefined,
                    manufacture_year: yomInput.trim() || manufactureYear || undefined,
                    vehicle_type: vehicleType || undefined,
                  }}
                  onCalculated={(res) => {
                    if (res.coverage_amount != null) {
                      setWindscreen(String(res.coverage_amount));
                      setIncludedPerils((prev) => Array.from(new Set([...prev, "WINDSCREEN"])));
                    }
                  }}
                  onStatusChange={setWsCalcStatus}
                />
              </div>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={windscreen}
                onChange={(e) => {
                  const v = e.target.value;
                  setWindscreen(v);
                  setWsCalcStatus({ info: null, error: null });
                  const num = parseFloat(v || "0");
                  setIncludedPerils((prev) =>
                    Number.isFinite(num) && num > 0
                      ? Array.from(new Set([...prev, "WINDSCREEN"]))
                      : prev.filter((p) => p !== "WINDSCREEN")
                  );
                }}
                className="font-mono text-xs"
              />
              {wsCalcStatus.error && (
                <p className="mt-1 text-[10px] font-medium text-red-600">{wsCalcStatus.error}</p>
              )}
              {wsCalcStatus.info && (
                <p className="mt-1 text-[10px] font-medium text-blue-700">{wsCalcStatus.info}</p>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                Special Perils
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                {(["Included", "Not Included"] as const).map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => {
                      setSpecialPerils(opt);
                      setIncludedPerils((prev) =>
                        opt === "Included"
                          ? Array.from(new Set([...prev, "FLOOD"]))
                          : prev.filter((p) => p !== "FLOOD")
                      );
                    }}
                    className={`py-2 px-2 rounded-[var(--rl-radius-sm)] text-xs font-semibold border cursor-pointer ${
                      specialPerils === opt ? "bg-[#1b1717] text-white border-[#1b1717]" : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea]"
                    }`}
                  >
                    {opt}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                LLP (To Passengers)
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                {(["Included", "Not Included"] as const).map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => {
                      setLlp(opt);
                      setIncludedPerils((prev) =>
                        opt === "Included"
                          ? Array.from(new Set([...prev, "LLP"]))
                          : prev.filter((p) => p !== "LLP")
                      );
                    }}
                    className={`py-2 px-2 rounded-[var(--rl-radius-sm)] text-xs font-semibold border cursor-pointer ${
                      llp === opt ? "bg-[#1b1717] text-white border-[#1b1717]" : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea]"
                    }`}
                  >
                    {opt}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
                LLOP (Of Passengers)
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                {(["Included", "Not Included"] as const).map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => {
                      setLlop(opt);
                      setIncludedPerils((prev) =>
                        opt === "Included"
                          ? Array.from(new Set([...prev, "LLOP"]))
                          : prev.filter((p) => p !== "LLOP")
                      );
                    }}
                    className={`py-2 px-2 rounded-[var(--rl-radius-sm)] text-xs font-semibold border cursor-pointer ${
                      llop === opt ? "bg-[#1b1717] text-white border-[#1b1717]" : "bg-[#f5f5f7] text-[#1b1717] border-[#e5e5ea]"
                    }`}
                  >
                    {opt}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* 4-Option Towing Selector */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
              Towing Limit (RM / KM / Unlimited / Not Included)
            </label>
            <TowingLimitSelector
              value={towingLimit}
              onChange={(val) => {
                setTowingLimit(val);
                const low = val.trim().toLowerCase();
                const active = Boolean(low) && !["not included", "no towing", "none", "0", "0 km", "rm 0"].includes(low);
                setIncludedPerils((prev) =>
                  active
                    ? Array.from(new Set([...prev, "TOWING"]))
                    : prev.filter((p) => p !== "TOWING")
                );
              }}
            />
          </div>

          {/* Betterment Waiver Mode & Schedule */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
              Betterment Waiver
            </label>
            <BettermentEditorControls
              waiverBetterment={waiverBetterment}
              bettermentRate={bettermentRate}
              bettermentDisplay={bettermentDisplay}
              isAuto={bettermentMode === "auto"}
              companyName={companyName}
              manufactureYear={yomInput ? parseInt(yomInput, 10) : manufactureYear}
              onSelect={handleBettermentSelect}
            />
          </div>

          {/* Interactive Included Perils Checklist */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1.5">
              Included Perils (Added vs Not Added)
            </label>
            <PerilsChecklistEditor selectedPerils={includedPerils} onChange={handlePerilsChange} />
          </div>

          {/* Per-Insurer Bundle / PA Plan Selector (only shown when insurer has DB bundles or active selection) */}
          {((companyCatalog?.bundles?.length ?? 0) > 0 || Boolean(selectedBundle)) && (
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1.5">
                Bundle / PA Plan (Drives Default Towing)
              </label>
              <div className="space-y-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/60 p-2.5">
                {(companyCatalog?.bundles || []).map((bundle) => (
                  <div key={bundle.bundle_id} className="space-y-1">
                    <div className="text-[11px] font-bold text-[#1b1717]">{bundle.name}</div>
                    <div className="flex flex-wrap gap-1.5">
                      {bundle.tiers.map((tier) => {
                        const isSelected =
                          !clearBundle &&
                          selectedBundle?.bundle_id === bundle.bundle_id &&
                          selectedBundle?.tier_id === tier.tier_id;
                        return (
                          <button
                            key={tier.tier_id}
                            type="button"
                            onClick={() => {
                              setClearBundle(false);
                              setSelectedBundle({
                                bundle_id: bundle.bundle_id,
                                bundle_key: bundle.bundle_key,
                                bundle_name: bundle.name,
                                tier_id: tier.tier_id,
                                tier_key: tier.tier_key,
                                tier_label: tier.label,
                                towing_effect: tier.towing_effect ?? null,
                              });
                              if (tier.towing_effect) {
                                setTowingLimit(tier.towing_effect);
                              }
                            }}
                            className={`rounded-[var(--rl-radius-sm)] border px-2 py-1 text-[11px] font-semibold cursor-pointer transition-colors ${
                              isSelected
                                ? "bg-emerald-700 text-white border-emerald-700"
                                : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-emerald-50"
                            }`}
                          >
                            {tier.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
                {selectedBundle && (
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedBundle(null);
                      setClearBundle(true);
                    }}
                    className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-[11px] font-semibold text-[#6e6e73] hover:bg-neutral-100 cursor-pointer"
                  >
                    Clear Bundle / Not Included
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Extra Conditional Add-ons (Per-Insurer Catalog Gated + Custom Add-ons) */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1.5">
              Additional Add-ons (Shown in Matrix When Active)
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {dynamicAddonCatalog.map((addon) => {
                const cur = extraAddons[addon.key] || "No";
                const isYes = cur === "Yes";
                const isOffered =
                  !companyCatalog?.has_published_catalog ||
                  Boolean(addon.is_custom) ||
                  companyCatalog.offered_keys.includes(addon.key) ||
                  isYes;
                return (
                  <button
                    key={addon.key}
                    type="button"
                    disabled={!isOffered}
                    title={!isOffered ? "Not offered in this insurer's published catalog" : undefined}
                    onClick={() => {
                      const nextVal = isYes ? "No" : "Yes";
                      setExtraAddons((prev) => ({
                        ...prev,
                        [addon.key]: nextVal,
                      }));
                      const tag = ADDON_KEY_TO_PERIL_TAG[addon.key];
                      if (tag) {
                        setIncludedPerils((prev) =>
                          nextVal === "Yes"
                            ? Array.from(new Set([...prev, tag]))
                            : prev.filter((p) => p !== tag)
                        );
                      }
                    }}
                    className={`flex items-center justify-between rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                      !isOffered
                        ? "bg-neutral-100 border-[#e5e5ea] text-[#8e8e93] cursor-not-allowed opacity-70"
                        : isYes
                          ? "bg-emerald-50 border-emerald-300 text-emerald-900 cursor-pointer"
                          : "bg-[#f5f5f7] border-[#e5e5ea] text-[#6e6e73] cursor-pointer"
                    }`}
                  >
                    <span className="truncate">{addon.label}</span>
                    <span className={isYes ? "text-emerald-700 font-bold" : "text-[#8e8e93]"}>
                      {!isOffered ? "Not Offered" : isYes ? "Included" : "Not Included"}
                    </span>
                  </button>
                );
              })}
            </div>
            {onAddCustomAddon && (
              <div className="mt-2 flex items-center gap-2">
                <Input
                  value={customAddonInput}
                  onChange={(e) => setCustomAddonInput(e.target.value)}
                  placeholder="Add custom add-on for this tenure..."
                  className="h-8 text-xs flex-1"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  loading={creatingCustomAddon}
                  disabled={!customAddonInput.trim()}
                  onClick={async () => {
                    const clean = customAddonInput.trim();
                    if (!clean) return;
                    setCreatingCustomAddon(true);
                    setError(null);
                    try {
                      await onAddCustomAddon(clean);
                      setCustomAddonInput("");
                    } catch (err: any) {
                      setError(err?.message || "Failed to add custom add-on.");
                    } finally {
                      setCreatingCustomAddon(false);
                    }
                  }}
                >
                  + Add Custom
                </Button>
              </div>
            )}
          </div>

          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2 flex items-center justify-between text-xs">
            <span className="font-semibold text-[var(--rl-text)] flex items-center gap-1.5">
              <ShieldCheck size={14} weight="bold" className="text-emerald-700" />
              Total Payable (incl. RM {activeFixed.toFixed(2)} Roadtax + Runner Fee):
            </span>
            <span className="font-mono font-bold text-sm text-[var(--rl-text-strong)]">
              RM {(parseFloat(totalPayableInput || "0") || 0).toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </span>
          </div>
        </div>

        {error && <p className="text-xs font-semibold text-[#ed1c24]">{error}</p>}

        <div className="flex justify-end gap-2 pt-2 border-t border-[var(--rl-border)]">
          <Button type="button" variant="secondary" size="sm" disabled={saving} onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="sm" loading={saving}>
            <FloppyDisk size={14} weight="bold" />
            <span>Save Cover Note</span>
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
