"use client";

import React, { useState, useEffect, useRef } from "react";
import {
  ArrowsClockwise,
  Car,
  CheckCircle,
  User,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { addOnePolicyYear } from "@/lib/date-format";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { WindscreenCalcButton } from "@/components/ui/windscreen-calc-button";
import { VehicleClassificationFields } from "@/components/ui/vehicle-classification-fields";
import {
  formatCapacityInput,
  getCapacityConversionHint,
  getDefaultUnitForVehicleType,
  getFamilyForUnit,
  parseVehicleCapacity,
  type CapacityUnit,
} from "@/lib/vehicle-capacity";
import {
  splitVehicleType,
  type OwnershipTypeValue,
} from "@/lib/vehicle-classification";
import type { SubagentItem } from "@/components/subagents/types";
import type { TenureRow } from "./tenure-timeline-ledger";
import { STAGE_ORDER } from "./tenure-timeline-ledger";

interface EditVehicleDealModalProps {
  isOpen: boolean;
  onClose: () => void;
  tenure: TenureRow | null;
  subagents?: SubagentItem[];
  onOpenAmendPlate?: (tenure: TenureRow) => void;
  onSave: (tenureId: string, updates: Partial<TenureRow>) => Promise<void>;
}

const CAPACITY_UNITS: { unit: CapacityUnit; label: string; title: string }[] = [
  { unit: "cc", label: "CC", title: "Combustion Engine Displacement (CC)" },
  { unit: "kw", label: "kW", title: "Electric Vehicle Power (kW)" },
  { unit: "w", label: "W", title: "Electric Vehicle Power (Watts)" },
  { unit: "kg", label: "KG", title: "Commercial Weight BDM/BTM (KG)" },
  { unit: "ton", label: "TON", title: "Commercial Tonnage (TON)" },
];

const INPUT_CLS =
  "w-full h-8 px-2.5 text-xs font-medium rounded border border-neutral-300 bg-white text-neutral-900 focus:border-black focus:ring-1 focus:ring-black outline-none";

interface InitialDealSnapshot {
  customer_name: string;
  customer_ic_no: string;
  coverage_start_date: string;
  coverage_end_date: string;
  vehicle_no: string;
  vehicle_type: string;
  ownership_type: OwnershipTypeValue;
  coverage_type: string;
  car_brand: string;
  car_model: string;
  manufacture_year: string;
  engine_cc: string;
  chassis_no: string;
  engine_no: string;
  stage: string;
  business_type: string;
  road_tax: string;
  include_road_tax: boolean;
  runner_fee: string;
  include_runner_fee: boolean;
  windscreen_target: string;
  motor_discount_pct: string;
  quotation_discount: string;
  ncd_percentage: string;
  winning_quotation_ref: string;
  won_premium: string;
  comment: string;
  client_preference_notes: string;
}

export function EditVehicleDealModal({
  isOpen,
  onClose,
  tenure,
  subagents = [],
  onOpenAmendPlate,
  onSave,
}: EditVehicleDealModalProps) {
  const { toast } = useToast();
  const initialRef = useRef<InitialDealSnapshot | null>(null);

  // Customer & Policy Dates
  const [customerName, setCustomerName] = useState("");
  const [customerIcNo, setCustomerIcNo] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  // Vehicle & Classification
  const [vehicleNo, setVehicleNo] = useState("");
  const [plateChangeMode, setPlateChangeMode] = useState<"correction" | "interchange">("interchange");
  const [vehicleType, setVehicleType] = useState("Car");
  const [ownershipType, setOwnershipType] = useState<OwnershipTypeValue>("Private");
  const [coverageType, setCoverageType] = useState("Comprehensive");
  const [carBrand, setCarBrand] = useState("");
  const [carModel, setCarModel] = useState("");
  const [manufactureYear, setManufactureYear] = useState("");
  const [chassisNo, setChassisNo] = useState("");
  const [engineNo, setEngineNo] = useState("");

  // Capacity & Unit controls
  const [engineCc, setEngineCc] = useState("");
  const [draftNum, setDraftNum] = useState("");
  const [selectedUnit, setSelectedUnit] = useState<CapacityUnit>("cc");
  const [unitPrompt, setUnitPrompt] = useState<{
    targetUnit: CapacityUnit;
    targetVehicleType: string;
    targetVehicleLabel: string;
  } | null>(null);

  // Charges & Financials
  const [roadTax, setRoadTax] = useState("0");
  const [includeRoadTax, setIncludeRoadTax] = useState(true);
  const [runnerFee, setRunnerFee] = useState("0");
  const [includeRunnerFee, setIncludeRunnerFee] = useState(true);
  const [windscreenTarget, setWindscreenTarget] = useState("");
  const [motorDiscountPct, setMotorDiscountPct] = useState("0");
  const [quotationDiscount, setQuotationDiscount] = useState("0");
  const [ncdPercentage, setNcdPercentage] = useState("");

  // Pipeline & Notes
  const [stage, setStage] = useState("Quotations");
  const [businessType, setBusinessType] = useState("Renewal");
  const [subagentChoice, setSubagentChoice] = useState<string>("__unassigned__");
  const [winningQuotationRef, setWinningQuotationRef] = useState("");
  const [wonPremium, setWonPremium] = useState("");
  const [comment, setComment] = useState("");
  const [clientPreferenceNotes, setClientPreferenceNotes] = useState("");

  // Async states
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [recalculatingTax, setRecalculatingTax] = useState(false);
  const [taxError, setTaxError] = useState<string | null>(null);
  const [wsCalcStatus, setWsCalcStatus] = useState<{ info: string | null; error: string | null }>({
    info: null,
    error: null,
  });

  useEffect(() => {
    if (!isOpen || !tenure) return;
    const rawVt = tenure.vehicle_type || "Car";
    const split = splitVehicleType(rawVt, tenure.ownership_type);
    const parsedCap = parseVehicleCapacity(tenure.engine_cc || "", rawVt);
    const sDate = (tenure.coverage_start_date || "").split("T")[0];
    const eDate = (tenure.coverage_end_date || "").split("T")[0];
    const yomStr = tenure.manufacture_year != null ? String(tenure.manufacture_year) : "";
    const wsStr = tenure.windscreen_target != null ? String(tenure.windscreen_target) : "";
    const ncdStr = tenure.ncd_percentage != null ? String(tenure.ncd_percentage) : "";
    const wonPremStr = tenure.won_premium != null ? String(tenure.won_premium) : "";
    const rtStr = String(tenure.road_tax ?? 0);
    const rfStr = String(tenure.runner_fee ?? 0);
    const incRt = tenure.include_road_tax !== false;
    const incRf = tenure.include_runner_fee !== false;
    const discPctStr = String(tenure.motor_discount_pct ?? 0);
    const flatDiscStr = String(tenure.quotation_discount ?? 0);
    const covType = tenure.coverage_type || "Comprehensive";
    const vNo = tenure.vehicle_no || "N/A";
    const prefNotes = tenure.client_preference_notes || tenure.notes || "";

    setCustomerName(tenure.customer_name || "");
    setCustomerIcNo(tenure.customer_ic_no || "");
    setStartDate(sDate);
    setEndDate(eDate);
    setVehicleNo(vNo);
    const normInitV = vNo.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    setPlateChangeMode(normInitV && !["NA", "UNPLATED", "UNKNOWN", "NONE"].includes(normInitV) ? "interchange" : "correction");
    setVehicleType(rawVt);
    setOwnershipType(split.ownership);
    setCoverageType(covType);
    setCarBrand(tenure.car_brand || "");
    setCarModel(tenure.car_model || "");
    setManufactureYear(yomStr);
    setChassisNo(tenure.chassis_no || "");
    setEngineNo(tenure.engine_no || "");
    setEngineCc(tenure.engine_cc || "");
    setDraftNum(parsedCap.num);
    setSelectedUnit(parsedCap.unit);
    setUnitPrompt(null);
    setRoadTax(rtStr);
    setIncludeRoadTax(incRt);
    setRunnerFee(rfStr);
    setIncludeRunnerFee(incRf);
    setWindscreenTarget(wsStr);
    setMotorDiscountPct(discPctStr);
    setQuotationDiscount(flatDiscStr);
    setNcdPercentage(ncdStr);
    setStage(tenure.stage || "Quotations");
    setBusinessType(tenure.business_type || "Renewal");
    setWinningQuotationRef(tenure.winning_quotation_ref || "");
    setWonPremium(wonPremStr);
    setComment(tenure.comment || "");
    setClientPreferenceNotes(prefNotes);
    setSaveError(null);
    setTaxError(null);
    setWsCalcStatus({ info: null, error: null });

    const effMode = tenure.subagent?.mode ?? tenure.subagent_mode ?? "unassigned";
    const effSubId = tenure.subagent?.subagent_id ?? tenure.subagent_id;
    if (effMode === "individual") {
      setSubagentChoice("__individual__");
    } else if (effMode === "subagent" && effSubId) {
      setSubagentChoice(effSubId);
    } else {
      setSubagentChoice("__unassigned__");
    }

    initialRef.current = {
      customer_name: (tenure.customer_name || "").trim(),
      customer_ic_no: (tenure.customer_ic_no || "").trim(),
      coverage_start_date: sDate,
      coverage_end_date: eDate,
      vehicle_no: vNo.trim().toUpperCase(),
      vehicle_type: rawVt,
      ownership_type: split.ownership,
      coverage_type: covType,
      car_brand: (tenure.car_brand || "").trim(),
      car_model: (tenure.car_model || "").trim(),
      manufacture_year: yomStr,
      engine_cc: (tenure.engine_cc || "").trim(),
      chassis_no: (tenure.chassis_no || "").trim().toUpperCase(),
      engine_no: (tenure.engine_no || "").trim().toUpperCase(),
      stage: tenure.stage || "Quotations",
      business_type: tenure.business_type || "Renewal",
      road_tax: rtStr,
      include_road_tax: incRt,
      runner_fee: rfStr,
      include_runner_fee: incRf,
      windscreen_target: wsStr,
      motor_discount_pct: discPctStr,
      quotation_discount: flatDiscStr,
      ncd_percentage: ncdStr,
      winning_quotation_ref: (tenure.winning_quotation_ref || "").trim(),
      won_premium: wonPremStr,
      comment: (tenure.comment || "").trim(),
      client_preference_notes: prefNotes.trim(),
    };
  }, [isOpen, tenure]);

  if (!isOpen || !tenure) return null;

  const cleanCapNum = draftNum.replace(/\.$/, "");
  const conversionHint = getCapacityConversionHint(cleanCapNum, selectedUnit);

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

  const handleStartDateChange = (nextStart: string) => {
    setStartDate(nextStart);
    if (nextStart) {
      setEndDate(addOnePolicyYear(nextStart));
    }
  };

  const handleRecalculateRoadTax = async (
    capNum: string,
    unit: CapacityUnit,
    vType: string
  ) => {
    if (!capNum) return;
    setTaxError(null);
    try {
      setRecalculatingTax(true);
      const res = await api<{ road_tax: number }>(`/comparison/calculate-road-tax`, {
        method: "POST",
        body: JSON.stringify({ capacity: capNum, unit, vehicle_type: vType }),
      });
      if (res && typeof res.road_tax === "number") {
        setRoadTax(res.road_tax.toFixed(2));
      }
    } catch (err: unknown) {
      setTaxError(err instanceof Error ? err.message : "Failed to recalculate road tax.");
    } finally {
      setRecalculatingTax(false);
    }
  };

  const handleClassificationChange = (
    nextVt: string,
    nextOwn: OwnershipTypeValue,
    prevCat: string,
    nextCat: string
  ) => {
    setVehicleType(nextVt);
    setOwnershipType(nextOwn);
    setUnitPrompt(null);

    if (prevCat !== nextCat) {
      const curFamily = getFamilyForUnit(selectedUnit);
      let targetUnit = selectedUnit;
      if ((nextCat === "Lorry" || nextCat === "EVCommercial") && curFamily !== "commercial") {
        targetUnit = "kg";
      } else if (nextCat.startsWith("EV") && curFamily !== "ev") {
        targetUnit = "kw";
      } else if (!nextCat.startsWith("EV") && nextCat !== "Lorry" && curFamily !== "ice") {
        targetUnit = getDefaultUnitForVehicleType(nextVt);
      }
      setSelectedUnit(targetUnit);
      setEngineCc(cleanCapNum ? formatCapacityInput(cleanCapNum, targetUnit) : "");
      if (cleanCapNum) {
        void handleRecalculateRoadTax(cleanCapNum, targetUnit, nextVt);
      }
    }
  };

  const handleUnitSelect = (newUnit: CapacityUnit) => {
    setSelectedUnit(newUnit);
    setEngineCc(cleanCapNum ? formatCapacityInput(cleanCapNum, newUnit) : "");

    const targetFamily = getFamilyForUnit(newUnit);
    const isCurrentLorry = vehicleType === "Lorry" || vehicleType === "EVCommercial";
    const isCurrentEV = vehicleType.startsWith("EV");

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
        targetVehicleLabel: "Electric Car (EV Saloon)",
      });
    } else if (targetFamily === "ice" && (isCurrentEV || isCurrentLorry)) {
      setUnitPrompt({
        targetUnit: newUnit,
        targetVehicleType: "Car",
        targetVehicleLabel: "Passenger Car (Petrol)",
      });
    } else if (cleanCapNum) {
      void handleRecalculateRoadTax(cleanCapNum, newUnit, vehicleType);
    }
  };

  const confirmUnitPrompt = () => {
    if (!unitPrompt) return;
    const nextVt = unitPrompt.targetVehicleType;
    setVehicleType(nextVt);
    if (nextVt === "Lorry") {
      setOwnershipType("Company");
    } else if (nextVt === "Car" && ownershipType === "Company") {
      setOwnershipType("Private");
    }
    if (cleanCapNum) {
      void handleRecalculateRoadTax(cleanCapNum, unitPrompt.targetUnit, nextVt);
    }
    setUnitPrompt(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaveError(null);

    const cleanCustomer = customerName.trim();
    const rawVno = vehicleNo.trim().toUpperCase();
    const effectiveVno = rawVno || "N/A";
    const cleanChassis = chassisNo.trim().toUpperCase();
    const cleanEngineNo = engineNo.trim().toUpperCase();

    if (!cleanCustomer) {
      setSaveError("Customer Name is required.");
      return;
    }
    if (effectiveVno === "N/A" && !cleanChassis && !cleanEngineNo) {
      setSaveError("Enter a Vehicle Plate, or provide a Chassis / Engine No. when marking N/A.");
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      setSaveError("Coverage End Date cannot be earlier than Start Date.");
      return;
    }

    let parsedYom: number | undefined;
    if (manufactureYear.trim()) {
      const yr = parseInt(manufactureYear.trim(), 10);
      if (Number.isNaN(yr) || yr < 1950 || yr > 2050) {
        setSaveError("Year of Make must be a 4-digit year between 1950 and 2050.");
        return;
      }
      parsedYom = yr;
    }

    if (ncdPercentage.trim()) {
      const ncdNum = parseFloat(ncdPercentage);
      if (Number.isNaN(ncdNum) || ncdNum < 0 || ncdNum > 100) {
        setSaveError("NCD percentage must be between 0 and 100.");
        return;
      }
    }

    setSaving(true);
    try {
      const nextMode =
        subagentChoice === "__individual__"
          ? "individual"
          : subagentChoice === "__unassigned__"
            ? "unassigned"
            : "subagent";
      const nextSubId = nextMode === "subagent" ? subagentChoice : null;
      const curMode = tenure.subagent?.mode ?? tenure.subagent_mode ?? "unassigned";
      const curSubId = tenure.subagent?.subagent_id ?? tenure.subagent_id ?? null;

      if (nextMode !== curMode || nextSubId !== curSubId) {
        await api(`/tenures/${tenure.id}/subagent`, {
          method: "PATCH",
          body: JSON.stringify({
            mode: nextMode,
            subagent_id: nextSubId,
            scope: "auto",
          }),
        });
      }

      const init = initialRef.current;
      const diff: Partial<TenureRow> = {};

      if (!init || cleanCustomer !== init.customer_name) {
        diff.customer_name = cleanCustomer;
      }
      const cleanIc = customerIcNo.trim();
      if (!init || cleanIc !== init.customer_ic_no) {
        if (cleanIc || init?.customer_ic_no) diff.customer_ic_no = cleanIc;
      }
      if (!init || startDate !== init.coverage_start_date) {
        if (startDate) diff.coverage_start_date = startDate;
      }
      if (!init || endDate !== init.coverage_end_date) {
        if (endDate) diff.coverage_end_date = endDate;
      }
      if (!init || effectiveVno !== init.vehicle_no) {
        diff.vehicle_no = effectiveVno;
        diff.plate_change_mode = plateChangeMode;
      }
      if (!init || vehicleType !== init.vehicle_type) {
        diff.vehicle_type = vehicleType;
      }
      if (!init || ownershipType !== init.ownership_type) {
        diff.ownership_type = ownershipType;
      }
      if (!init || coverageType !== init.coverage_type) {
        diff.coverage_type = coverageType;
      }
      const cleanBrand = carBrand.trim();
      if (!init || cleanBrand !== init.car_brand) {
        if (cleanBrand || init?.car_brand) diff.car_brand = cleanBrand;
      }
      const cleanModel = carModel.trim();
      if (!init || cleanModel !== init.car_model) {
        if (cleanModel || init?.car_model) diff.car_model = cleanModel;
      }
      if (!init || manufactureYear.trim() !== init.manufacture_year) {
        if (parsedYom !== undefined) diff.manufacture_year = parsedYom;
      }
      const cleanCc = engineCc.trim();
      if (!init || cleanCc !== init.engine_cc) {
        if (cleanCc || init?.engine_cc) diff.engine_cc = cleanCc;
      }
      if (!init || cleanChassis !== init.chassis_no) {
        if (cleanChassis || init?.chassis_no) diff.chassis_no = cleanChassis;
      }
      if (!init || cleanEngineNo !== init.engine_no) {
        if (cleanEngineNo || init?.engine_no) diff.engine_no = cleanEngineNo;
      }
      if (!init || stage !== init.stage) {
        diff.stage = stage;
      }
      if (!init || businessType !== init.business_type) {
        diff.business_type = businessType;
      }
      if (!init || roadTax !== init.road_tax) {
        diff.road_tax = parseFloat(roadTax) || 0;
      }
      if (!init || includeRoadTax !== init.include_road_tax) {
        diff.include_road_tax = includeRoadTax;
      }
      if (!init || runnerFee !== init.runner_fee) {
        diff.runner_fee = parseFloat(runnerFee) || 0;
      }
      if (!init || includeRunnerFee !== init.include_runner_fee) {
        diff.include_runner_fee = includeRunnerFee;
      }
      if (!init || windscreenTarget.trim() !== init.windscreen_target) {
        diff.windscreen_target = windscreenTarget.trim() === "" ? 0 : parseFloat(windscreenTarget) || 0;
      }
      if (!init || motorDiscountPct !== init.motor_discount_pct) {
        diff.motor_discount_pct = Math.min(100, Math.max(0, parseFloat(motorDiscountPct) || 0));
      }
      if (!init || quotationDiscount !== init.quotation_discount) {
        diff.quotation_discount = Math.max(0, parseFloat(quotationDiscount) || 0);
      }
      if (!init || ncdPercentage.trim() !== init.ncd_percentage) {
        if (ncdPercentage.trim() !== "") {
          diff.ncd_percentage = parseFloat(ncdPercentage);
        }
      }
      const cleanQuoteRef = winningQuotationRef.trim();
      if (!init || cleanQuoteRef !== init.winning_quotation_ref) {
        if (cleanQuoteRef || init?.winning_quotation_ref) diff.winning_quotation_ref = cleanQuoteRef;
      }
      if (!init || wonPremium.trim() !== init.won_premium) {
        if (wonPremium.trim() !== "") {
          diff.won_premium = parseFloat(wonPremium) || 0;
        }
      }
      const cleanComment = comment.trim();
      if (!init || cleanComment !== init.comment) {
        if (cleanComment || init?.comment) diff.comment = cleanComment;
      }
      const cleanPrefNotes = clientPreferenceNotes.trim();
      if (!init || cleanPrefNotes !== init.client_preference_notes) {
        if (cleanPrefNotes || init?.client_preference_notes) diff.client_preference_notes = cleanPrefNotes;
      }

      if (Object.keys(diff).length > 0) {
        await onSave(tenure.id, diff);
      }
      toast("Deal & vehicle details updated.", "success");
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to save changes.";
      setSaveError(msg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 overflow-y-auto">
      <div className="relative w-full max-w-3xl bg-white rounded-xl shadow-2xl border border-neutral-200 overflow-hidden my-6 flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-neutral-200 bg-neutral-50/80 shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-black text-white">
              <Car size={18} weight="bold" />
            </div>
            <div>
              <h2 className="text-base font-bold text-neutral-900">
                Edit Deal, Customer &amp; Vehicle Ledger
              </h2>
              <p className="text-xs text-neutral-500 font-mono">
                {tenure.vehicle_no} · Expiry: {tenure.expiry_month}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="p-1.5 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-200/60 transition-colors cursor-pointer"
          >
            <X size={18} weight="bold" />
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-6 space-y-5 overflow-y-auto flex-1">
          {saveError && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-900"
            >
              <WarningCircle size={15} weight="fill" className="text-red-600 shrink-0 mt-0.5" />
              <span>{saveError}</span>
            </div>
          )}

          {/* Customer & Coverage Period */}
          <div className="p-4 rounded-lg bg-blue-50/50 border border-blue-100 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-bold text-blue-900 uppercase tracking-wide">
                <User size={14} weight="bold" />
                <span>Customer &amp; Coverage Period</span>
              </div>
              <span className="text-[10px] text-indigo-700 font-bold bg-indigo-50 px-2 py-0.5 rounded border border-indigo-200">
                Auto 1-Year Sync
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Customer / Policyholder Name *
                </label>
                <input
                  type="text"
                  required
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  placeholder="e.g. TAN JIN AUN"
                  className={INPUT_CLS}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  IC / Passport / BRN
                </label>
                <input
                  type="text"
                  value={customerIcNo}
                  onChange={(e) => setCustomerIcNo(e.target.value)}
                  placeholder="e.g. 821021-08-5432 or 202001012345"
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Coverage Start Date
                </label>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => handleStartDateChange(e.target.value)}
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Coverage End Date
                </label>
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>
            </div>
          </div>

          {/* Vehicle Classification & Specs */}
          <div className="p-4 rounded-lg bg-neutral-50 border border-neutral-200 space-y-3">
            <span className="text-[11px] font-bold text-neutral-700 uppercase tracking-wide flex items-center gap-1.5">
              <Car size={13} weight="bold" />
              <span>Vehicle Category, Ownership &amp; Specifications</span>
            </span>

            <VehicleClassificationFields
              vehicleType={vehicleType}
              ownershipType={ownershipType}
              onChange={handleClassificationChange}
              inputClassName={`${INPUT_CLS} cursor-pointer`}
            />

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <div className="flex items-center justify-between gap-1 mb-1">
                  <label className="block text-[11px] font-semibold text-neutral-700">
                    Vehicle Plate No
                  </label>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setVehicleNo("N/A")}
                      className="rounded border border-neutral-300 bg-white hover:bg-neutral-100 px-1.5 py-0.5 text-[10px] font-bold text-neutral-700 cursor-pointer"
                    >
                      Set N/A
                    </button>
                    {onOpenAmendPlate && (
                      <button
                        type="button"
                        onClick={() => onOpenAmendPlate(tenure)}
                        className="text-[10px] font-bold text-indigo-700 hover:text-indigo-900 underline cursor-pointer"
                      >
                        Amend
                      </button>
                    )}
                  </div>
                </div>
                <input
                  type="text"
                  value={vehicleNo}
                  onChange={(e) => setVehicleNo(e.target.value.toUpperCase())}
                  placeholder="e.g. JYH8773 or N/A"
                  className={`${INPUT_CLS} font-mono font-bold`}
                />
                {(() => {
                  const normInit = (initialRef.current?.vehicle_no || "").trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
                  const normCur = vehicleNo.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
                  const hadRealPlate = Boolean(normInit && !["NA", "UNPLATED", "UNKNOWN", "NONE"].includes(normInit));
                  const hasNewRealPlate = Boolean(normCur && !["NA", "UNPLATED", "UNKNOWN", "NONE"].includes(normCur));
                  if (!hadRealPlate || !hasNewRealPlate || normInit === normCur) {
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

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Coverage Type
                </label>
                <select
                  value={coverageType}
                  onChange={(e) => setCoverageType(e.target.value)}
                  className={`${INPUT_CLS} cursor-pointer`}
                >
                  <option value="Comprehensive">Comprehensive</option>
                  <option value="Third Party Fire & Theft">Third Party Fire &amp; Theft (TPFT)</option>
                  <option value="Third Party">Third Party (TPO)</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Year of Make (YOM)
                </label>
                <input
                  type="number"
                  min={1950}
                  max={2050}
                  value={manufactureYear}
                  onChange={(e) => setManufactureYear(e.target.value)}
                  placeholder="e.g. 2020"
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Brand / Make
                </label>
                <input
                  type="text"
                  value={carBrand}
                  onChange={(e) => setCarBrand(e.target.value)}
                  placeholder="e.g. YAMAHA / HONDA / ISUZU"
                  className={INPUT_CLS}
                />
              </div>

              <div className="sm:col-span-2">
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Model
                </label>
                <input
                  type="text"
                  value={carModel}
                  onChange={(e) => setCarModel(e.target.value)}
                  placeholder="e.g. Y15ZR / VIOS 1.5G / NPR"
                  className={INPUT_CLS}
                />
              </div>
            </div>

            {/* Engine Capacity / Weight + Unit Pills */}
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-[11px] font-semibold text-neutral-700">
                  Engine Capacity / EV Power / Commercial Weight
                </label>
                <span className="text-[10px] font-mono text-neutral-500">
                  {conversionHint || "ICE: CC · EV: kW/W · Lorry: KG/TON"}
                </span>
              </div>
              <div className="flex flex-wrap sm:flex-nowrap items-stretch rounded border border-neutral-300 bg-white overflow-hidden focus-within:ring-1 focus-within:ring-black">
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
                      setEngineCc(normalizedNum ? formatCapacityInput(normalizedNum, selectedUnit) : "");
                    }}
                    placeholder={placeholderText}
                    className="w-full h-8 px-2.5 text-xs font-mono text-neutral-900 focus:outline-none pr-7"
                  />
                  {(draftNum !== "" || engineCc.trim() !== "") && (
                    <button
                      type="button"
                      onClick={() => {
                        setDraftNum("");
                        setEngineCc("");
                      }}
                      className="absolute right-1.5 p-1 rounded text-neutral-400 hover:text-neutral-800 hover:bg-neutral-100 cursor-pointer"
                      title="Clear capacity"
                    >
                      <X size={12} weight="bold" />
                    </button>
                  )}
                </div>
                <div className="flex items-stretch bg-neutral-100 border-t sm:border-t-0 sm:border-l border-neutral-300 text-[11px] font-bold">
                  {CAPACITY_UNITS.map(({ unit, label, title }) => (
                    <button
                      key={unit}
                      type="button"
                      onClick={() => handleUnitSelect(unit)}
                      title={title}
                      className={`px-2.5 py-1.5 transition-colors cursor-pointer ${
                        selectedUnit === unit
                          ? "bg-black text-white"
                          : "text-neutral-600 hover:text-black hover:bg-neutral-200"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {unitPrompt && (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-950">
                <p className="font-semibold mb-0.5">
                  Switch vehicle category to {unitPrompt.targetVehicleLabel}?
                </p>
                <p className="text-[11px] text-amber-800 mb-2">
                  You selected <strong className="uppercase">{unitPrompt.targetUnit}</strong>. Update the vehicle category and recalculate JPJ road tax?
                </p>
                <div className="flex items-center gap-2 flex-wrap">
                  <button
                    type="button"
                    onClick={confirmUnitPrompt}
                    className="px-2.5 py-1 rounded bg-amber-950 text-white text-[11px] font-bold hover:bg-black cursor-pointer"
                  >
                    Yes, Switch &amp; Recalculate
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (cleanCapNum) {
                        void handleRecalculateRoadTax(cleanCapNum, unitPrompt.targetUnit, vehicleType);
                      }
                      setUnitPrompt(null);
                    }}
                    className="px-2.5 py-1 rounded bg-white text-amber-950 text-[11px] font-semibold border border-amber-300 hover:bg-amber-100 cursor-pointer"
                  >
                    Keep Current Category
                  </button>
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Chassis / VIN Number
                </label>
                <input
                  type="text"
                  value={chassisNo}
                  onChange={(e) => setChassisNo(e.target.value.toUpperCase())}
                  placeholder="e.g. PRBDB21B5KD..."
                  className={`${INPUT_CLS} font-mono uppercase`}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Engine Number
                </label>
                <input
                  type="text"
                  value={engineNo}
                  onChange={(e) => setEngineNo(e.target.value.toUpperCase())}
                  placeholder="e.g. 2NR-FE..."
                  className={`${INPUT_CLS} font-mono uppercase`}
                />
              </div>
            </div>
          </div>

          {/* Charges, Discounts & Coverage Targets */}
          <div className="p-4 rounded-lg bg-neutral-50 border border-neutral-200 space-y-3">
            <span className="text-[11px] font-bold text-neutral-700 uppercase tracking-wide block">
              Road Tax, Runner Fee, Windscreen &amp; Discounts
            </span>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-neutral-700">Road Tax (RM)</label>
                  <label className="flex items-center gap-1 text-[11px] text-neutral-600 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeRoadTax}
                      onChange={(e) => setIncludeRoadTax(e.target.checked)}
                      className="rounded border-neutral-300 text-black focus:ring-0 size-3.5"
                    />
                    <span>Include</span>
                  </label>
                </div>
                <input
                  type="number"
                  step="0.01"
                  disabled={!includeRoadTax}
                  value={roadTax}
                  onChange={(e) => setRoadTax(e.target.value)}
                  className={`${INPUT_CLS} font-mono disabled:bg-neutral-100 disabled:text-neutral-400`}
                />
                <div className="mt-1 flex items-center justify-between gap-2">
                  <button
                    type="button"
                    disabled={recalculatingTax || !cleanCapNum}
                    onClick={() => void handleRecalculateRoadTax(cleanCapNum, selectedUnit, vehicleType)}
                    className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-blue-700 hover:text-blue-900 cursor-pointer disabled:opacity-50"
                  >
                    <ArrowsClockwise size={11} className={recalculatingTax ? "animate-spin" : ""} />
                    <span>Recalculate JPJ</span>
                  </button>
                  {taxError && <span className="text-[10px] text-red-600">{taxError}</span>}
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-neutral-700">Runner Fee (RM)</label>
                  <label className="flex items-center gap-1 text-[11px] text-neutral-600 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeRunnerFee}
                      onChange={(e) => setIncludeRunnerFee(e.target.checked)}
                      className="rounded border-neutral-300 text-black focus:ring-0 size-3.5"
                    />
                    <span>Include</span>
                  </label>
                </div>
                <input
                  type="number"
                  step="0.01"
                  disabled={!includeRunnerFee}
                  value={runnerFee}
                  onChange={(e) => setRunnerFee(e.target.value)}
                  className={`${INPUT_CLS} font-mono disabled:bg-neutral-100 disabled:text-neutral-400`}
                />
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-neutral-700">Windscreen Target (RM)</label>
                  <WindscreenCalcButton
                    compact
                    label="Calc"
                    lookupPayload={{
                      tenure_id: tenure.id,
                      brand: carBrand.trim() || undefined,
                      model: carModel.trim() || undefined,
                      manufacture_year: manufactureYear.trim() || undefined,
                      vehicle_type: vehicleType || undefined,
                    }}
                    onCalculated={(res) => {
                      if (res.coverage_amount != null) {
                        setWindscreenTarget(String(res.coverage_amount));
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
                    value={windscreenTarget}
                    onChange={(e) => {
                      setWindscreenTarget(e.target.value);
                      setWsCalcStatus({ info: null, error: null });
                    }}
                    placeholder="Blank for None"
                    className={`${INPUT_CLS} font-mono pr-7`}
                  />
                  {windscreenTarget !== "" && (
                    <button
                      type="button"
                      onClick={() => {
                        setWindscreenTarget("");
                        setWsCalcStatus({ info: null, error: null });
                      }}
                      className="absolute right-1.5 p-1 rounded text-neutral-400 hover:text-neutral-800 cursor-pointer"
                      title="Clear windscreen target"
                    >
                      <X size={12} weight="bold" />
                    </button>
                  )}
                </div>
                {wsCalcStatus.error && <p className="mt-1 text-[10px] text-red-600">{wsCalcStatus.error}</p>}
                {wsCalcStatus.info && <p className="mt-1 text-[10px] text-blue-700">{wsCalcStatus.info}</p>}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Motor Discount (%)
                </label>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="100"
                  value={motorDiscountPct}
                  onChange={(e) => setMotorDiscountPct(e.target.value)}
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Quotation Flat Discount (RM)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={quotationDiscount}
                  onChange={(e) => setQuotationDiscount(e.target.value)}
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  NCD Override (%)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="100"
                  value={ncdPercentage}
                  onChange={(e) => setNcdPercentage(e.target.value)}
                  placeholder="Leave blank if auto"
                  className={`${INPUT_CLS} font-mono`}
                />
              </div>
            </div>
          </div>

          {/* Pipeline Stage, Subagent, Policy Ref & Notes */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                Lifecycle Stage
              </label>
              <select
                value={stage}
                onChange={(e) => setStage(e.target.value)}
                className={`${INPUT_CLS} cursor-pointer`}
              >
                {STAGE_ORDER.map((st: string) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                Business Type
              </label>
              <select
                value={businessType}
                onChange={(e) => setBusinessType(e.target.value)}
                className={`${INPUT_CLS} cursor-pointer`}
              >
                <option value="Renewal">Renewal</option>
                <option value="New Business">New Business</option>
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                Subagent Assignment
              </label>
              <select
                value={subagentChoice}
                onChange={(e) => setSubagentChoice(e.target.value)}
                className={`${INPUT_CLS} cursor-pointer`}
              >
                <option value="__unassigned__">Unassigned (+ Assign)</option>
                <option value="__individual__">Individual (No Subagent)</option>
                {subagents.map((sa) => (
                  <option key={sa.id} value={sa.id}>
                    {sa.name} {sa.whatsapp_number ? `(${sa.whatsapp_number})` : ""}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                Winning Quotation Ref
              </label>
              <input
                type="text"
                value={winningQuotationRef}
                onChange={(e) => setWinningQuotationRef(e.target.value)}
                placeholder="e.g. RL-2026-0012"
                className={`${INPUT_CLS} font-mono`}
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                Won Premium (RM)
              </label>
              <input
                type="number"
                step="0.01"
                value={wonPremium}
                onChange={(e) => setWonPremium(e.target.value)}
                placeholder="Optional"
                className={`${INPUT_CLS} font-mono`}
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                Operational Comment
              </label>
              <input
                type="text"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="e.g. Sent via WhatsApp"
                className={INPUT_CLS}
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
              Habitual / Preference Notes
            </label>
            <input
              type="text"
              value={clientPreferenceNotes}
              onChange={(e) => setClientPreferenceNotes(e.target.value)}
              placeholder="e.g. Needs windscreen RM1,700 and flood cover"
              className={INPUT_CLS}
            />
          </div>

          {/* Modal Actions */}
          <div className="flex items-center justify-end gap-3 pt-3 border-t border-neutral-200">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={onClose}
              disabled={saving}
              className="text-xs"
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={saving}
              icon={<CheckCircle size={15} weight="bold" />}
              className="bg-black hover:bg-neutral-800 text-white text-xs font-semibold shadow-xs"
            >
              {saving ? "Saving Changes..." : "Save & Propagate Everywhere"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
