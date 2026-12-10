"use client";

import React, { useEffect, useRef, useState } from "react";
import { ArrowsClockwise, FloppyDisk, PencilSimple, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { WindscreenCalcButton } from "@/components/ui/windscreen-calc-button";
import { VehicleClassificationFields } from "@/components/ui/vehicle-classification-fields";
import type { OwnershipTypeValue } from "@/lib/vehicle-classification";
import {
  formatCapacityInput,
  getCapacityConversionHint,
  getDefaultUnitForVehicleType,
  getFamilyForUnit,
  parseVehicleCapacity,
  type CapacityUnit,
} from "@/lib/vehicle-capacity";

interface EditCustomerVehicleModalProps {
  isOpen: boolean;
  onClose: () => void;
  tenureId?: string;
  customerNameInput: string;
  setCustomerNameInput: (v: string) => void;
  icNoInput: string;
  setIcNoInput: (v: string) => void;
  startDateInput: string;
  endDateInput: string;
  onStartDateChange: (v: string) => void;
  onEndDateChange: (v: string) => void;
  vehicleNoInput: string;
  setVehicleNoInput: (v: string) => void;
  initialVehicleNo?: string;
  plateChangeMode?: "correction" | "interchange";
  setPlateChangeMode?: (v: "correction" | "interchange") => void;
  carBrandInput: string;
  setCarBrandInput: (v: string) => void;
  vehicleModelInput: string;
  setVehicleModelInput: (v: string) => void;
  vehicleTypeInput: string;
  setVehicleTypeInput: (v: string) => void;
  ownershipTypeInput?: OwnershipTypeValue;
  setOwnershipTypeInput?: (v: OwnershipTypeValue) => void;
  coverageTypeInput: string;
  setCoverageTypeInput: (v: string) => void;
  manufactureYearInput: string;
  setManufactureYearInput: (v: string) => void;
  engineCcInput: string;
  setEngineCcInput: (v: string) => void;
  engineNoInput: string;
  setEngineNoInput: (v: string) => void;
  chassisNoInput: string;
  setChassisNoInput: (v: string) => void;
  roadTaxInput: string;
  setRoadTaxInput: (v: string) => void;
  includeRoadTaxInput: boolean;
  setIncludeRoadTaxInput: (v: boolean) => void;
  runnerFeeInput: string;
  setRunnerFeeInput: (v: string) => void;
  includeRunnerFeeInput: boolean;
  setIncludeRunnerFeeInput: (v: boolean) => void;
  windscreenInput: string;
  setWindscreenInput: (v: string) => void;
  setWindscreenTouched?: (v: boolean) => void;
  motorDiscountPctInput: string;
  setMotorDiscountPctInput: (v: string) => void;
  savingFixedCosts: boolean;
  onSaveFixedCosts: () => void;
}

const CAPACITY_UNITS: { unit: CapacityUnit; label: string; title: string }[] = [
  { unit: "cc", label: "CC", title: "Combustion Engine Displacement (CC)" },
  { unit: "kw", label: "kW", title: "Electric Vehicle Power (kW)" },
  { unit: "w", label: "W", title: "Electric Vehicle Power (Watts)" },
  { unit: "kg", label: "KG", title: "Commercial Weight BDM/BTM (KG)" },
  { unit: "ton", label: "TON", title: "Commercial Tonnage (TON)" },
];

const INPUT_CLS =
  "w-full rounded-lg px-3 py-2 text-xs border border-[#e5e5ea] bg-white text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]";

export function EditCustomerVehicleModal({
  isOpen,
  onClose,
  tenureId,
  customerNameInput,
  setCustomerNameInput,
  icNoInput,
  setIcNoInput,
  startDateInput,
  endDateInput,
  onStartDateChange,
  onEndDateChange,
  vehicleNoInput,
  setVehicleNoInput,
  initialVehicleNo = "",
  plateChangeMode = "interchange",
  setPlateChangeMode,
  carBrandInput,
  setCarBrandInput,
  vehicleModelInput,
  setVehicleModelInput,
  vehicleTypeInput,
  setVehicleTypeInput,
  ownershipTypeInput,
  setOwnershipTypeInput,
  coverageTypeInput,
  setCoverageTypeInput,
  manufactureYearInput,
  setManufactureYearInput,
  engineCcInput,
  setEngineCcInput,
  engineNoInput,
  setEngineNoInput,
  chassisNoInput,
  setChassisNoInput,
  roadTaxInput,
  setRoadTaxInput,
  includeRoadTaxInput,
  setIncludeRoadTaxInput,
  runnerFeeInput,
  setRunnerFeeInput,
  includeRunnerFeeInput,
  setIncludeRunnerFeeInput,
  windscreenInput,
  setWindscreenInput,
  setWindscreenTouched,
  motorDiscountPctInput,
  setMotorDiscountPctInput,
  savingFixedCosts,
  onSaveFixedCosts,
}: EditCustomerVehicleModalProps) {
  const [recalculatingTax, setRecalculatingTax] = useState(false);
  const [taxError, setTaxError] = useState<string | null>(null);
  const [wsCalcStatus, setWsCalcStatus] = useState<{ info: string | null; error: string | null }>({
    info: null,
    error: null,
  });
  const [draftNum, setDraftNum] = useState<string>("");
  const [selectedUnit, setSelectedUnit] = useState<CapacityUnit>(() =>
    parseVehicleCapacity(engineCcInput, vehicleTypeInput).unit
  );
  const [unitPrompt, setUnitPrompt] = useState<{
    targetUnit: CapacityUnit;
    targetVehicleType: string;
    targetVehicleLabel: string;
  } | null>(null);
  const wasOpenRef = useRef(false);

  useEffect(() => {
    if (isOpen && !wasOpenRef.current) {
      const parsed = parseVehicleCapacity(engineCcInput, vehicleTypeInput);
      setTaxError(null);
      setWsCalcStatus({ info: null, error: null });
      setUnitPrompt(null);
      setDraftNum(parsed.num);
      setSelectedUnit(parsed.unit);
    }
    wasOpenRef.current = isOpen;
  }, [isOpen, engineCcInput, vehicleTypeInput]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !savingFixedCosts) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, savingFixedCosts, onClose]);

  if (!isOpen) return null;

  const cleanCapNum = draftNum.replace(/\.$/, "");
  const conversionHint = getCapacityConversionHint(cleanCapNum, selectedUnit);

  const handleRecalculateRoadTax = async (capNum: string, unit: CapacityUnit, vType: string) => {
    if (!capNum) return;
    setTaxError(null);
    try {
      setRecalculatingTax(true);
      const res = await api<{ road_tax: number }>(`/comparison/calculate-road-tax`, {
        method: "POST",
        body: JSON.stringify({ capacity: capNum, unit, vehicle_type: vType }),
      });
      if (res && typeof res.road_tax === "number") {
        setRoadTaxInput(res.road_tax.toFixed(2));
      }
    } catch (err: unknown) {
      setTaxError(err instanceof Error ? err.message : "Failed to recalculate road tax.");
    } finally {
      setRecalculatingTax(false);
    }
  };

  const handleUnitSelect = (newUnit: CapacityUnit) => {
    setSelectedUnit(newUnit);
    setEngineCcInput(cleanCapNum ? formatCapacityInput(cleanCapNum, newUnit) : "");

    const targetFamily = getFamilyForUnit(newUnit);
    const isCurrentLorry = vehicleTypeInput === "Lorry";
    const isCurrentEV = vehicleTypeInput.startsWith("EV");

    if (targetFamily === "commercial" && !isCurrentLorry) {
      setUnitPrompt({
        targetUnit: newUnit,
        targetVehicleType: "Lorry",
        targetVehicleLabel: "Lorry / Commercial Goods Vehicle",
      });
    } else if (targetFamily === "ev" && !isCurrentEV) {
      setUnitPrompt({
        targetUnit: newUnit,
        targetVehicleType: "EVSaloonCar",
        targetVehicleLabel: "Electric Vehicle (EV Saloon)",
      });
    } else if (targetFamily === "ice" && (isCurrentEV || isCurrentLorry)) {
      setUnitPrompt({
        targetUnit: newUnit,
        targetVehicleType: "Car",
        targetVehicleLabel: "Private Car (Petrol)",
      });
    } else if (cleanCapNum) {
      void handleRecalculateRoadTax(cleanCapNum, newUnit, vehicleTypeInput);
    }
  };

  const handleVehicleTypeChange = (newVType: string) => {
    setVehicleTypeInput(newVType);
    const curFamily = getFamilyForUnit(selectedUnit);
    let targetUnit = selectedUnit;
    if (newVType === "Lorry" && curFamily !== "commercial") {
      targetUnit = "kg";
    } else if (newVType.startsWith("EV") && curFamily !== "ev") {
      targetUnit = "kw";
    } else if (!newVType.startsWith("EV") && newVType !== "Lorry" && curFamily !== "ice") {
      targetUnit = getDefaultUnitForVehicleType(newVType);
    }
    setSelectedUnit(targetUnit);
    setEngineCcInput(cleanCapNum ? formatCapacityInput(cleanCapNum, targetUnit) : "");
    if (cleanCapNum) {
      void handleRecalculateRoadTax(cleanCapNum, targetUnit, newVType);
    }
  };

  const confirmUnitPrompt = () => {
    if (!unitPrompt) return;
    setVehicleTypeInput(unitPrompt.targetVehicleType);
    if (unitPrompt.targetVehicleType === "Lorry") {
      setOwnershipTypeInput?.("Company");
    } else if (unitPrompt.targetVehicleType === "Car") {
      setOwnershipTypeInput?.("Private");
    }
    if (cleanCapNum) {
      void handleRecalculateRoadTax(cleanCapNum, unitPrompt.targetUnit, unitPrompt.targetVehicleType);
    }
    setUnitPrompt(null);
  };

  const keepClassUnitPrompt = () => {
    if (!unitPrompt) return;
    if (cleanCapNum) {
      void handleRecalculateRoadTax(cleanCapNum, unitPrompt.targetUnit, vehicleTypeInput);
    }
    setUnitPrompt(null);
  };

  const placeholderText =
    selectedUnit === "kg"
      ? "e.g. 5000"
      : selectedUnit === "ton"
        ? "e.g. 5"
        : selectedUnit === "kw"
          ? "e.g. 150"
          : selectedUnit === "w"
            ? "e.g. 150000"
            : "e.g. 1496";

  return (
    <div
      className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 no-print"
      onClick={() => { if (!savingFixedCosts) onClose(); }}
    >
      <div
        className="bg-white rounded-2xl shadow-2xl border border-[#e5e5ea] max-w-2xl w-full max-h-[90vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 bg-[#f5f5f7] border-b border-[#e5e5ea] flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 rounded-lg bg-white border border-[#e5e5ea] text-[#1b1717]">
              <PencilSimple size={16} weight="bold" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#1b1717]">Edit Customer, Vehicle &amp; Charges</h3>
              <p className="text-[11px] text-[#6e6e73]">Updates sync across this deal, linked quotes, and PDFs</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={savingFixedCosts}
            className="p-1.5 rounded-lg border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] transition-colors cursor-pointer"
            title="Close"
          >
            <X size={16} weight="bold" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-xs">
          {/* Customer & Insurance Period */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73]">
                Customer &amp; Coverage Period
              </span>
              <span className="text-[10px] text-indigo-700 font-bold bg-indigo-50 px-2 py-0.5 rounded border border-indigo-200">
                Auto 1-Year Sync
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-[#f5f5f7] p-4 rounded-xl border border-[#e5e5ea]">
              <div>
                <label className="text-[11px] font-semibold text-[#454545] block mb-1">Customer Name</label>
                <input type="text" value={customerNameInput} onChange={(e) => setCustomerNameInput(e.target.value)} className={INPUT_CLS} />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-[#454545] block mb-1">IC / Passport / BRN</label>
                <input
                  type="text"
                  value={icNoInput}
                  onChange={(e) => setIcNoInput(e.target.value)}
                  placeholder="e.g. 881205-14-5521"
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-[#454545] block mb-1">Start Date (生效日)</label>
                <input type="date" value={startDateInput} onChange={(e) => onStartDateChange(e.target.value)} className={`${INPUT_CLS} font-mono`} />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-[#454545] block mb-1">End Date (截止日)</label>
                <input type="date" value={endDateInput} onChange={(e) => onEndDateChange(e.target.value)} className={`${INPUT_CLS} font-mono`} />
              </div>
            </div>
          </div>

          {/* Vehicle Specifications */}
          <div className="space-y-3">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73] block">
              Vehicle Specifications
            </span>
            <div className="space-y-3 bg-[#f5f5f7] p-4 rounded-xl border border-[#e5e5ea]">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <label className="text-[11px] font-semibold text-[#454545]">Registration No</label>
                    <button
                      type="button"
                      onClick={() => setVehicleNoInput("N/A")}
                      className="rounded border border-[#e5e5ea] bg-white hover:bg-neutral-100 px-1.5 py-0.5 text-[10px] font-bold text-[#454545] cursor-pointer"
                      title="Set car plate to N/A (unplated, tracked by chassis)"
                    >
                      Set N/A
                    </button>
                  </div>
                  <input
                    type="text"
                    value={vehicleNoInput}
                    onChange={(e) => setVehicleNoInput(e.target.value.toUpperCase())}
                    placeholder="e.g. JYH8773 or N/A"
                    className={`${INPUT_CLS} font-mono font-bold`}
                  />
                  {(() => {
                    const normInit = initialVehicleNo.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
                    const normCur = vehicleNoInput.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
                    const hadRealPlate = Boolean(normInit && !["NA", "UNPLATED", "UNKNOWN", "NONE"].includes(normInit));
                    const hasNewRealPlate = Boolean(normCur && !["NA", "UNPLATED", "UNKNOWN", "NONE"].includes(normCur));
                    if (!hadRealPlate || !hasNewRealPlate || normInit === normCur || !setPlateChangeMode) {
                      return null;
                    }
                    return (
                      <div className="mt-1.5 rounded-md border border-amber-200 bg-amber-50/70 p-2 space-y-1">
                        <span className="block text-[10px] font-bold text-amber-950">
                          Plate Change Mode ({normInit} → {normCur})
                        </span>
                        <div className="grid grid-cols-2 gap-1.5">
                          <button
                            type="button"
                            onClick={() => setPlateChangeMode("interchange")}
                            className={`rounded border px-2 py-1 text-left text-[10px] cursor-pointer transition-colors ${
                              plateChangeMode === "interchange"
                                ? "bg-[#1b1717] text-white border-[#1b1717]"
                                : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-neutral-50"
                            }`}
                          >
                            <div className="font-bold">JPJ Interchange</div>
                            <div className={plateChangeMode === "interchange" ? "text-white/80" : "text-[#6e6e73]"}>
                              Keep past Cover Notes on old plate
                            </div>
                          </button>
                          <button
                            type="button"
                            onClick={() => setPlateChangeMode("correction")}
                            className={`rounded border px-2 py-1 text-left text-[10px] cursor-pointer transition-colors ${
                              plateChangeMode === "correction"
                                ? "bg-[#1b1717] text-white border-[#1b1717]"
                                : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-neutral-50"
                            }`}
                          >
                            <div className="font-bold">Fix Typo</div>
                            <div className={plateChangeMode === "correction" ? "text-white/80" : "text-[#6e6e73]"}>
                              Update all past &amp; current records
                            </div>
                          </button>
                        </div>
                      </div>
                    );
                  })()}
                </div>
                <div className="sm:col-span-2">
                  <VehicleClassificationFields
                    vehicleType={vehicleTypeInput}
                    ownershipType={ownershipTypeInput}
                    onChange={(nextVt, nextOwn, prevCat, nextCat) => {
                      setOwnershipTypeInput?.(nextOwn);
                      if (prevCat !== nextCat) {
                        handleVehicleTypeChange(nextVt);
                      } else {
                        setVehicleTypeInput(nextVt);
                      }
                    }}
                    inputClassName={`${INPUT_CLS} cursor-pointer`}
                  />
                </div>
                <div>
                  <label className="text-[11px] font-semibold text-[#454545] block mb-1">Coverage Type (Shared Ledger)</label>
                  <select value={coverageTypeInput} onChange={(e) => setCoverageTypeInput(e.target.value)} className={INPUT_CLS}>
                    <option value="Comprehensive">Comprehensive</option>
                    <option value="Third Party Fire & Theft">Third Party Fire &amp; Theft (TPFT)</option>
                    <option value="Third Party">Third Party (TPO)</option>
                  </select>
                </div>
                <div>
                  <label className="text-[11px] font-semibold text-[#454545] block mb-1">Brand</label>
                  <input type="text" value={carBrandInput} onChange={(e) => setCarBrandInput(e.target.value)} placeholder="e.g. Isuzu" className={INPUT_CLS} />
                </div>
                <div>
                  <label className="text-[11px] font-semibold text-[#454545] block mb-1">Model</label>
                  <input type="text" value={vehicleModelInput} onChange={(e) => setVehicleModelInput(e.target.value)} placeholder="e.g. Isuzu NPR" className={INPUT_CLS} />
                </div>
                <div>
                  <label className="text-[11px] font-semibold text-[#454545] block mb-1">Year of Make</label>
                  <input type="number" value={manufactureYearInput} onChange={(e) => setManufactureYearInput(e.target.value)} placeholder="e.g. 2020" className={INPUT_CLS} />
                </div>
                <div>
                  <label className="text-[11px] font-semibold text-[#454545] block mb-1">Engine No</label>
                  <input type="text" value={engineNoInput} onChange={(e) => setEngineNoInput(e.target.value)} className={`${INPUT_CLS} font-mono`} />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-[#454545]">
                    Engine Capacity / EV Power / Commercial Weight
                  </label>
                  <span className="text-[10px] font-mono text-[#6e6e73]">
                    {conversionHint || "ICE: CC · EV: kW/W · Lorry: KG/TON"}
                  </span>
                </div>
                <div className="flex flex-wrap sm:flex-nowrap items-stretch rounded-lg border border-[#e5e5ea] bg-white overflow-hidden focus-within:ring-1 focus-within:ring-[#1b1717]">
                  <div className="relative flex-1 min-w-[140px] flex items-center">
                    <input
                      type="text"
                      value={draftNum}
                      onChange={(e) => {
                        const raw = e.target.value.replace(/[^\d.]/g, "");
                        const parts = raw.split(".");
                        const val = parts.length > 2 ? `${parts[0]}.${parts.slice(1).join("")}` : raw;
                        setDraftNum(val);
                        const normalizedNum = val.replace(/\.$/, "");
                        setEngineCcInput(normalizedNum ? formatCapacityInput(normalizedNum, selectedUnit) : "");
                      }}
                      placeholder={placeholderText}
                      className="w-full px-3 py-2 text-xs font-mono text-[#1b1717] focus:outline-none pr-7"
                    />
                    {(draftNum !== "" || engineCcInput.trim() !== "") && (
                      <button
                        type="button"
                        onClick={() => {
                          setDraftNum("");
                          setEngineCcInput("");
                        }}
                        className="absolute right-1.5 p-1 rounded text-[#6e6e73] hover:text-[#1b1717] hover:bg-neutral-100 cursor-pointer"
                        title="Clear Engine Capacity"
                      >
                        <X size={12} weight="bold" />
                      </button>
                    )}
                  </div>
                  <div className="flex items-stretch bg-[#f5f5f7] border-t sm:border-t-0 sm:border-l border-[#e5e5ea] text-[11px] font-bold">
                    {CAPACITY_UNITS.map(({ unit, label, title }) => (
                      <button
                        key={unit}
                        type="button"
                        onClick={() => handleUnitSelect(unit)}
                        title={title}
                        className={`px-3 py-2 transition-colors cursor-pointer ${
                          selectedUnit === unit
                            ? "bg-[#1b1717] text-white"
                            : "text-[#6e6e73] hover:text-[#1b1717] hover:bg-neutral-200"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
                <p className="text-[10px] text-[#6e6e73] mt-1">
                  Leave blank if not stated on the source quotation.
                </p>
              </div>

              {unitPrompt && (
                <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-950">
                  <p className="font-semibold mb-0.5">Switch vehicle class to {unitPrompt.targetVehicleLabel}?</p>
                  <p className="text-[11px] text-amber-800 mb-2">
                    You selected <strong className="uppercase">{unitPrompt.targetUnit}</strong>. Update the vehicle type and recalculate standard JPJ road tax?
                  </p>
                  <div className="flex items-center gap-2 flex-wrap">
                    <button type="button" onClick={confirmUnitPrompt} className="px-2.5 py-1 rounded bg-amber-950 text-white text-[11px] font-bold hover:bg-black transition-colors cursor-pointer">
                      Yes, Switch &amp; Recalculate
                    </button>
                    <button type="button" onClick={keepClassUnitPrompt} className="px-2.5 py-1 rounded bg-white text-amber-950 text-[11px] font-semibold border border-amber-300 hover:bg-amber-100 transition-colors cursor-pointer">
                      Keep Current Class
                    </button>
                    <button type="button" onClick={() => setUnitPrompt(null)} className="p-1 text-amber-700 hover:text-amber-950 ml-auto cursor-pointer" title="Dismiss">
                      <X size={14} />
                    </button>
                  </div>
                </div>
              )}

              <div>
                <label className="text-[11px] font-semibold text-[#454545] block mb-1">Chassis / VIN</label>
                <input type="text" value={chassisNoInput} onChange={(e) => setChassisNoInput(e.target.value)} className={`${INPUT_CLS} font-mono`} />
              </div>
            </div>
          </div>

          {/* Charges & Discounts */}
          <div className="space-y-3">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73] block">
              Charges &amp; Discounts
            </span>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-[#f5f5f7] p-4 rounded-xl border border-[#e5e5ea]">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-[#454545]">Road Tax (RM)</label>
                  <label className="flex items-center gap-1.5 text-[11px] text-[#6e6e73] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeRoadTaxInput}
                      onChange={(e) => setIncludeRoadTaxInput(e.target.checked)}
                      className="rounded border-[#e5e5ea] text-[#1b1717] focus:ring-0 size-3.5"
                    />
                    <span>Include</span>
                  </label>
                </div>
                <input
                  type="number"
                  step="0.01"
                  disabled={!includeRoadTaxInput}
                  value={roadTaxInput}
                  onChange={(e) => setRoadTaxInput(e.target.value)}
                  className={`${INPUT_CLS} font-mono disabled:bg-neutral-100 disabled:text-neutral-400`}
                />
                <div className="mt-1.5 flex items-center justify-between gap-2">
                  <button
                    type="button"
                    disabled={recalculatingTax || !cleanCapNum}
                    onClick={() => void handleRecalculateRoadTax(cleanCapNum, selectedUnit, vehicleTypeInput)}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-700 hover:text-blue-900 transition-colors cursor-pointer disabled:opacity-50"
                    title="Recalculate JPJ Road Tax from current capacity and vehicle class"
                  >
                    <ArrowsClockwise size={12} className={recalculatingTax ? "animate-spin" : ""} />
                    <span>Recalculate JPJ</span>
                  </button>
                  {taxError && <span className="text-[10px] text-red-600 font-medium">{taxError}</span>}
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-[#454545]">Runner Fee (RM)</label>
                  <label className="flex items-center gap-1.5 text-[11px] text-[#6e6e73] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeRunnerFeeInput}
                      onChange={(e) => setIncludeRunnerFeeInput(e.target.checked)}
                      className="rounded border-[#e5e5ea] text-[#1b1717] focus:ring-0 size-3.5"
                    />
                    <span>Include</span>
                  </label>
                </div>
                <input
                  type="number"
                  step="0.01"
                  disabled={!includeRunnerFeeInput}
                  value={runnerFeeInput}
                  onChange={(e) => setRunnerFeeInput(e.target.value)}
                  className={`${INPUT_CLS} font-mono disabled:bg-neutral-100 disabled:text-neutral-400`}
                />
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-[#454545]">Target Windscreen (RM)</label>
                  <WindscreenCalcButton
                    compact
                    label="Calculate"
                    lookupPayload={{
                      tenure_id: tenureId,
                      brand: carBrandInput.trim() || undefined,
                      model: vehicleModelInput.trim() || undefined,
                      manufacture_year: manufactureYearInput.trim() || undefined,
                      vehicle_type: vehicleTypeInput || undefined,
                    }}
                    onCalculated={(res) => {
                      if (res.coverage_amount != null) {
                        setWindscreenInput(String(res.coverage_amount));
                        setWindscreenTouched?.(true);
                      }
                    }}
                    onStatusChange={setWsCalcStatus}
                  />
                </div>
                <div className="relative flex items-center">
                  <input
                    type="number"
                    step="100"
                    min="0"
                    value={windscreenInput}
                    onChange={(e) => {
                      setWindscreenInput(e.target.value);
                      setWindscreenTouched?.(true);
                      setWsCalcStatus({ info: null, error: null });
                    }}
                    placeholder="Leave blank for None"
                    className={`${INPUT_CLS} font-mono pr-7`}
                  />
                  {windscreenInput !== "" && (
                    <button
                      type="button"
                      onClick={() => {
                        setWindscreenInput("");
                        setWindscreenTouched?.(true);
                        setWsCalcStatus({ info: null, error: null });
                      }}
                      className="absolute right-1.5 p-1 rounded text-[#6e6e73] hover:text-[#1b1717] hover:bg-neutral-100 cursor-pointer"
                      title="Clear Target Windscreen (sets None)"
                    >
                      <X size={12} weight="bold" />
                    </button>
                  )}
                </div>
                {wsCalcStatus.error && (
                  <p className="mt-1 text-[10px] font-medium text-red-600">{wsCalcStatus.error}</p>
                )}
                {wsCalcStatus.info && (
                  <p className="mt-1 text-[10px] font-medium text-blue-700">{wsCalcStatus.info}</p>
                )}
              </div>

              <div>
                <label className="text-[11px] font-semibold text-emerald-900 block mb-1">Motor Discount (%)</label>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="100"
                  value={motorDiscountPctInput}
                  onChange={(e) => setMotorDiscountPctInput(e.target.value)}
                  placeholder="e.g. 10"
                  className="w-full rounded-lg px-3 py-2 text-xs font-mono border border-emerald-300 bg-emerald-50/40 text-emerald-900 font-bold focus:outline-none focus:ring-1 focus:ring-emerald-600"
                />
              </div>
            </div>
          </div>
        </div>

        <div className="px-6 py-3.5 bg-[#f5f5f7] border-t border-[#e5e5ea] flex items-center justify-end gap-2 shrink-0">
          <button
            type="button"
            onClick={onClose}
            disabled={savingFixedCosts}
            className="px-4 py-2 text-xs rounded-lg border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] font-semibold transition-colors cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onSaveFixedCosts}
            disabled={savingFixedCosts}
            className="px-4 py-2 text-xs rounded-lg bg-[#1b1717] hover:bg-black text-white font-bold inline-flex items-center gap-1.5 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <FloppyDisk size={14} weight="bold" />
            <span>{savingFixedCosts ? "Saving..." : "Save Changes"}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
