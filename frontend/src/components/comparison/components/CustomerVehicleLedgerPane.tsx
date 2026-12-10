"use client";

import React from "react";
import {
  ArrowsClockwise,
  PencilSimple,
  IdentificationCard,
  Phone,
  MapPin,
  CheckCircle,
  FilePdf,
} from "@phosphor-icons/react";
import { fileUrl } from "@/lib/api";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import { formatVehicleCapacity } from "@/lib/vehicle-capacity";
import { EditCustomerVehicleModal } from "./EditCustomerVehicleModal";
import type { ComparisonEntry, TenureSpec } from "../types";

interface CustomerVehicleLedgerPaneProps {
  tenure: TenureSpec;
  covernotePolicy?: any;
  vehicleAge?: number;
  decodedIc: {
    isValid: boolean;
    formattedDob?: string | null;
    age?: number | null;
    gender?: string | null;
  };
  activeWinnerPeriod: string;
  editingFixedCosts: boolean;
  setEditingFixedCosts: (val: boolean) => void;
  refreshingLedger: boolean;
  onRefreshLedger: () => void;
  customerNameInput: string;
  setCustomerNameInput: (v: string) => void;
  icNoInput: string;
  setIcNoInput: (v: string) => void;
  vehicleNoInput: string;
  setVehicleNoInput: (v: string) => void;
  plateChangeMode?: "correction" | "interchange";
  setPlateChangeMode?: (v: "correction" | "interchange") => void;
  carBrandInput: string;
  setCarBrandInput: (v: string) => void;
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
  engineCcInput: string;
  setEngineCcInput: (v: string) => void;
  engineNoInput: string;
  setEngineNoInput: (v: string) => void;
  chassisNoInput: string;
  setChassisNoInput: (v: string) => void;
  vehicleModelInput: string;
  setVehicleModelInput: (v: string) => void;
  vehicleTypeInput: string;
  setVehicleTypeInput: (v: string) => void;
  ownershipTypeInput?: "Private" | "Company";
  setOwnershipTypeInput?: (v: "Private" | "Company") => void;
  coverageTypeInput: string;
  setCoverageTypeInput: (v: string) => void;
  manufactureYearInput: string;
  setManufactureYearInput: (v: string) => void;
  startDateInput: string;
  endDateInput: string;
  onStartDateChange: (v: string) => void;
  onEndDateChange: (v: string) => void;
  savingFixedCosts: boolean;
  onSaveFixedCosts: () => void;
  onPopulateEditInputs: () => void;
  motorDiscountPctInput: string;
  setMotorDiscountPctInput: (v: string) => void;
  entries?: ComparisonEntry[];
  onOpenSubagentModal?: () => void;
  onOpenAmendPlate?: () => void;
  onViewPdf?: (session: { sessionId: string; companyName: string; uploadedFileId?: string | null }) => void;
  activePdfFileId?: string | null;
  isReadOnly?: boolean;
  remoteFocus?: string | null;
}

export function CustomerVehicleLedgerPane({
  tenure,
  covernotePolicy,
  vehicleAge,
  decodedIc,
  activeWinnerPeriod,
  editingFixedCosts,
  setEditingFixedCosts,
  refreshingLedger,
  onRefreshLedger,
  customerNameInput,
  setCustomerNameInput,
  icNoInput,
  setIcNoInput,
  vehicleNoInput,
  setVehicleNoInput,
  plateChangeMode,
  setPlateChangeMode,
  carBrandInput,
  setCarBrandInput,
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
  engineCcInput,
  setEngineCcInput,
  engineNoInput,
  setEngineNoInput,
  chassisNoInput,
  setChassisNoInput,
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
  startDateInput,
  endDateInput,
  onStartDateChange,
  onEndDateChange,
  savingFixedCosts,
  onSaveFixedCosts,
  onPopulateEditInputs,
  motorDiscountPctInput,
  setMotorDiscountPctInput,
  entries,
  onOpenSubagentModal,
  onOpenAmendPlate,
  onViewPdf,
  activePdfFileId = null,
  isReadOnly = false,
  remoteFocus = null,
}: CustomerVehicleLedgerPaneProps) {
  const activeDiscountEntries = (entries || []).filter(
    (e) => !e.is_hidden && Number(e.motor_discount_amount ?? e.effective_discount ?? 0) > 0
  );
  const pctNum = Number(tenure.motor_discount_pct || 0);
  const pctFormatted = pctNum % 1 === 0 ? pctNum.toFixed(0) : String(pctNum);
  const motorDiscountTooltipText =
    pctNum > 0 && activeDiscountEntries.length > 0
      ? `${pctFormatted}% off Motor Premium:\n` +
        activeDiscountEntries
          .map((e) => {
            const amt = Number(e.motor_discount_amount ?? e.effective_discount ?? 0);
            return `${e.company_name}: -RM ${amt.toLocaleString("en-MY", {
              minimumFractionDigits: 2,
              maximumFractionDigits: 2,
            })}`;
          })
          .join("\n")
      : "Applies a % discount strictly to Motor Insurance (excludes Road Tax & Runner Fee)";

  const capacityDisplay = formatVehicleCapacity(tenure.engine_cc, tenure.vehicle_type);

  return (
    <>
      <div
        id="tour-customer-ledger"
        className={`rounded-2xl border bg-white shadow-sm overflow-hidden sticky top-6 print:static print:shadow-none break-inside-avoid transition-all ${
          remoteFocus === "fixed_costs"
            ? "border-amber-400 ring-2 ring-amber-300/60"
            : "border-[#e5e5ea]"
        }`}
      >
        <div className="bg-[#f5f5f7] px-4 py-3 border-b border-[#e5e5ea] flex items-center justify-between">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-xs font-bold uppercase tracking-wider text-[#1b1717]">
              Customer &amp; Vehicle Ledger
            </span>
            {remoteFocus === "fixed_costs" && (
              <span className="text-[9px] font-bold text-amber-800 bg-amber-100 border border-amber-300 px-1.5 py-0.5 rounded no-print print:hidden">
                Editing
              </span>
            )}
          </div>
          {!isReadOnly && (
            <div className="flex items-center gap-1.5 no-print print:hidden">
              <button
                type="button"
                onClick={onRefreshLedger}
                disabled={refreshingLedger}
                className="rounded p-1 text-[#454545] hover:text-[#1b1717] hover:bg-neutral-200 transition-colors disabled:opacity-50 cursor-pointer"
                title="Re-extract Customer & Vehicle Ledger (Single / Selected / All PDFs)"
              >
                <ArrowsClockwise
                  size={15}
                  weight="bold"
                  className={refreshingLedger ? "animate-spin text-[#1b1717]" : ""}
                />
              </button>
              <button
                type="button"
                onClick={() => {
                  onPopulateEditInputs();
                  setEditingFixedCosts(true);
                }}
                className="rounded p-1 text-[#454545] hover:text-[#1b1717] hover:bg-neutral-200 transition-colors cursor-pointer"
                title="Edit customer, vehicle & fixed charges"
              >
                <PencilSimple size={15} weight="bold" />
              </button>
            </div>
          )}
        </div>

        <div className="p-4 space-y-4 text-xs divide-y divide-[#e5e5ea]">
          {/* Ledger Source Provenance & Option 1 Mismatch Notice */}
          {(tenure.ledger_source?.label || (tenure.plate_mismatch_warnings && tenure.plate_mismatch_warnings.length > 0)) && (
            <div className="space-y-1.5 pb-1">
              {tenure.ledger_source?.label && (
                <div className="flex items-center justify-between gap-2 text-[11px] bg-[#f5f5f7] px-2.5 py-1.5 rounded-lg border border-[#e5e5ea]">
                  <span className="text-[#6e6e73] truncate flex items-center gap-1" title={tenure.ledger_source.filename || tenure.ledger_source.label}>
                    <span>Following:</span>
                    <strong className="text-[#1b1717] font-semibold truncate">
                      {tenure.ledger_source.label}
                    </strong>
                    {tenure.ledger_source.is_ref && (
                      <span className="rounded bg-amber-100 text-amber-900 border border-amber-300 px-1 py-0.2 text-[9px] font-bold uppercase shrink-0">
                        REF
                      </span>
                    )}
                    {tenure.ledger_source.filename ? (
                      <span className="text-[#6e6e73] ml-0.5 font-mono text-[10px] truncate">
                        ({tenure.ledger_source.filename})
                      </span>
                    ) : null}
                  </span>
                  {tenure.ledger_source.uploaded_file_id ? (
                    onViewPdf ? (
                      <button
                        type="button"
                        onClick={() =>
                          onViewPdf({
                            sessionId: `ledger-${tenure.id}`,
                            companyName: `${tenure.ledger_source?.company_name || "Ledger"} Source`,
                            uploadedFileId: tenure.ledger_source?.uploaded_file_id,
                          })
                        }
                        className={`inline-flex items-center gap-0.5 font-semibold shrink-0 cursor-pointer ${
                          activePdfFileId === tenure.ledger_source.uploaded_file_id
                            ? "text-emerald-700 underline"
                            : "text-[#1b1717] hover:underline"
                        }`}
                        title="Open authoritative source PDF in side-by-side viewer"
                      >
                        <FilePdf size={12} weight="bold" />
                        <span>{activePdfFileId === tenure.ledger_source.uploaded_file_id ? "Viewing ★" : "PDF"}</span>
                      </button>
                    ) : (
                      <a
                        href={fileUrl(`/uploaded-files/${tenure.ledger_source.uploaded_file_id}/content`)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[#1b1717] hover:underline inline-flex items-center gap-0.5 font-semibold shrink-0"
                        title="Open authoritative source PDF"
                      >
                        <FilePdf size={12} weight="bold" />
                        <span>PDF</span>
                      </a>
                    )
                  ) : null}
                </div>
              )}
              {tenure.plate_mismatch_warnings && tenure.plate_mismatch_warnings.length > 0 && (
                <div className="text-[11px] bg-amber-50 text-amber-950 px-2.5 py-1.5 rounded-lg border border-amber-200 space-y-1">
                  <div className="font-bold">Identity Mismatch Detected (Ledger Preserved)</div>
                  {tenure.plate_mismatch_warnings.map((mw) => (
                    <div key={mw.session_id} className="text-[10px] leading-snug space-y-0.5">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <span className="font-semibold">{mw.company_name || "Upload"}</span>
                          {mw.filename ? ` (${mw.filename})` : ""} differed from this ledger:
                        </div>
                        <a
                          href={`/sessions/${mw.session_id}/review`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="shrink-0 font-bold text-amber-900 hover:underline"
                          title="Open uploaded session in Quotation Workspace to verify or re-assign"
                        >
                          Inspect →
                        </a>
                      </div>
                      {mw.mismatched_fields && mw.mismatched_fields.length > 0 ? (
                        <ul className="pl-3 list-disc space-y-0.5">
                          {mw.mismatched_fields.map((mf, idx) => (
                            <li key={`${mw.session_id}-${mf.field}-${idx}`}>
                              <span className="font-semibold">{mf.field}:</span>{" "}
                              <span className="font-mono font-bold">{mf.extracted}</span> vs ledger{" "}
                              <span className="font-mono font-bold">{mf.ledger}</span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <div>
                          Detected{" "}
                          <span className="font-mono font-bold">
                            {mw.extracted_plate || mw.extracted_chassis || "different vehicle"}
                          </span>{" "}
                          — kept ledger{" "}
                          <span className="font-mono font-bold">
                            {mw.ledger_plate || tenure.vehicle_no}
                          </span>
                          .
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Customer Information Block */}
          <div className="space-y-1.5">
            <span className="text-xs font-bold text-[#6e6e73] uppercase tracking-wider block mb-1">
              Customer Information
            </span>
            <div>
              <p className="font-bold text-sm text-[#1b1717]">{tenure.customer_name}</p>
              {tenure.ic_no ? (
                <div className="mt-1 space-y-1">
                  <div className="flex items-center gap-1.5">
                    <IdentificationCard size={14} className="text-[#6e6e73]" />
                    <span className="font-mono text-xs font-semibold text-[#1b1717] bg-[#f5f5f7] px-2 py-0.5 rounded border border-[#e5e5ea]">
                      {tenure.ic_no}
                    </span>
                  </div>
                  {decodedIc.isValid && decodedIc.formattedDob && (
                    <div className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                      <span>DOB: {decodedIc.formattedDob}</span>
                      <span>•</span>
                      <span>
                        Age {decodedIc.age} yrs{decodedIc.gender ? ` (${decodedIc.gender})` : ""}
                      </span>
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-[#6e6e73] italic">No IC recorded</p>
              )}
              {tenure.phone && (
                <p className="text-xs text-[#454545] mt-1 flex items-center gap-1">
                  <Phone size={12} className="text-[#6e6e73]" />
                  <span>{tenure.phone}</span>
                </p>
              )}
              {tenure.address && (
                <p className="text-xs text-[#6e6e73] mt-1 flex items-start gap-1">
                  <MapPin size={12} className="text-[#6e6e73] shrink-0 mt-0.5" />
                  <span className="truncate" title={tenure.address}>
                    {tenure.address}
                  </span>
                </p>
              )}
            </div>
          </div>

          {/* Period */}
          <div className="pt-3 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#6e6e73] uppercase">
                Insurance Period (保险日期)
              </span>
              {covernotePolicy ? (
                <span className="text-[10px] text-emerald-800 font-bold bg-emerald-50 px-2 py-0.5 rounded border border-emerald-300 flex items-center gap-1">
                  <CheckCircle size={11} weight="fill" /> Issued Cover Note
                </span>
              ) : (
                <span className="text-[10px] text-neutral-600 font-bold bg-neutral-100 px-2 py-0.5 rounded border border-neutral-200">
                  Pending Issue
                </span>
              )}
            </div>
            <div className="space-y-1">
              <p className="font-mono font-bold text-xs text-[#1b1717]">{activeWinnerPeriod}</p>
              {covernotePolicy ? (
                <p className="text-[10px] text-[#6e6e73] flex items-center gap-1">
                  <span>Source:</span>
                  <strong className="text-emerald-900 font-bold">
                    {covernotePolicy.company_name}
                  </strong>
                  <span className="text-neutral-500 font-mono">
                    ({covernotePolicy.policy_number || "Official Issue"})
                  </span>
                  {covernotePolicy.uploaded_file_id && (
                    onViewPdf ? (
                      <button
                        type="button"
                        onClick={() =>
                          onViewPdf({
                            sessionId: covernotePolicy.session_id || `cn-${tenure.id}`,
                            companyName: `${covernotePolicy.company_name || "Policy"} (Cover Note)`,
                            uploadedFileId: covernotePolicy.uploaded_file_id,
                          })
                        }
                        className="text-emerald-700 hover:text-emerald-900 inline-flex items-center gap-0.5 underline font-semibold ml-1 cursor-pointer"
                        title="Open source Cover Note PDF in side-by-side viewer"
                      >
                        <FilePdf size={12} weight="bold" />
                        <span>{activePdfFileId === covernotePolicy.uploaded_file_id ? "Viewing ★" : "PDF"}</span>
                      </button>
                    ) : (
                      <a
                        href={fileUrl(
                          `/uploaded-files/${covernotePolicy.uploaded_file_id}/content`
                        )}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-emerald-700 hover:text-emerald-900 inline-flex items-center gap-0.5 underline font-semibold ml-1"
                        title="Open source Cover Note PDF"
                      >
                        <FilePdf size={12} weight="bold" />
                        <span>PDF</span>
                      </a>
                    )
                  )}
                </p>
              ) : null}
            </div>
          </div>

          {/* Vehicle Information Block */}
          <div className="pt-3 space-y-2">
            <span className="text-xs font-bold text-[#6e6e73] uppercase tracking-wider block">
              Vehicle Specifications
            </span>
            <div className="space-y-1.5">
              <div className="space-y-1">
                <div className="flex justify-between items-center gap-1">
                  <span className="text-[#6e6e73] flex items-center gap-1">
                    <span>Registration No:</span>
                    {tenure.review_flags?.vehicle_no && (
                      <span className="text-[10px] text-amber-700 font-bold" title={tenure.review_flags.vehicle_no}>⚠</span>
                    )}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {tenure.is_plate_undetected || tenure.vehicle_no === "N/A" ? (
                      <span className="inline-flex items-center gap-1.5">
                        <span className="font-mono font-bold text-xs text-[#1b1717]">N/A</span>
                        {tenure.chassis_no ? (
                          <span className="font-sans text-[10px] font-bold text-amber-900 bg-amber-50 px-1.5 py-0.5 rounded border border-amber-200">
                            Chassis Used
                          </span>
                        ) : (
                          <span className="font-sans text-[10px] font-bold text-neutral-700 bg-neutral-100 px-1.5 py-0.5 rounded border border-neutral-200">
                            No Plate
                          </span>
                        )}
                      </span>
                    ) : (
                      <span className="font-mono font-bold text-[#1b1717]">{tenure.vehicle_no}</span>
                    )}
                    {!isReadOnly && onOpenAmendPlate && (
                      <button
                        type="button"
                        onClick={onOpenAmendPlate}
                        className="rounded border border-[#e5e5ea] bg-[#f5f5f7] hover:bg-neutral-200 px-1.5 py-0.5 text-[10px] font-bold text-[#1b1717] transition-colors cursor-pointer no-print print:hidden"
                        title="Amend car plate number by chassis"
                      >
                        Amend
                      </button>
                    )}
                  </div>
                </div>
                {(() => {
                  const curNorm = (tenure.vehicle_no || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
                  const prevPlates = Array.from(
                    new Set(
                      (tenure.plate_history || [])
                        .filter((ph) => ph.effective_to != null || ph.plate_no !== curNorm)
                        .map((ph) => ph.plate_no)
                    )
                  );
                  if (prevPlates.length === 0) return null;
                  return (
                    <div className="flex justify-end">
                      <span className="font-mono text-[10px] text-[#6e6e73] bg-[#f5f5f7] px-1.5 py-0.5 rounded border border-[#e5e5ea]">
                        Prev: {prevPlates.join(", ")}
                      </span>
                    </div>
                  );
                })()}
              </div>
              <div className="flex justify-between items-center gap-1">
                <span className="text-[#6e6e73] flex items-center gap-1">
                  <span>Brand &amp; Model:</span>
                  {tenure.review_flags?.vehicle_model && (
                    <span className="text-[10px] text-amber-700 font-bold" title={tenure.review_flags.vehicle_model}>⚠</span>
                  )}
                </span>
                <span className="font-semibold text-[#1b1717]">
                  {(() => {
                    const brand = (tenure.car_brand || "").trim();
                    const model = (tenure.vehicle_model || "").trim();
                    if (!brand) return model || "Motor Vehicle";
                    if (!model) return brand;
                    if (model.toLowerCase().startsWith(brand.toLowerCase())) {
                      return model;
                    }
                    return `${brand} ${model}`;
                  })()}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#6e6e73]">Vehicle Type:</span>
                <span className="font-semibold text-[#1b1717]">
                  {tenure.vehicle_type === "NonSaloonCar"
                    ? "Non-Saloon (SUV / MPV)"
                    : tenure.vehicle_type === "CompanyCar"
                    ? "Company Car"
                    : tenure.vehicle_type === "Motorcycle"
                    ? "Motorcycle"
                    : tenure.vehicle_type === "CompanyMotorcycle"
                    ? "Company Motorcycle"
                    : tenure.vehicle_type === "Lorry"
                    ? "Lorry / Commercial"
                    : tenure.vehicle_type?.startsWith("EV")
                    ? `EV (${tenure.vehicle_type})`
                    : tenure.vehicle_type || "Private Car"}
                </span>
              </div>
              {tenure.coverage_type && (
                <div className="flex justify-between">
                  <span className="text-[#6e6e73]">Coverage Type:</span>
                  <span className="font-semibold text-[#1b1717]">{tenure.coverage_type}</span>
                </div>
              )}
              <div className="flex justify-between items-center gap-1">
                <span className="text-[#6e6e73] flex items-center gap-1">
                  <span>Year of Make:</span>
                  {tenure.review_flags?.manufacture_year && (
                    <span className="text-[10px] text-amber-700 font-bold" title={tenure.review_flags.manufacture_year}>⚠</span>
                  )}
                </span>
                <span className="font-semibold text-[#1b1717]">
                  {tenure.manufacture_year || "Not Recorded"}
                  {vehicleAge ? ` (${vehicleAge} yrs)` : ""}
                </span>
              </div>
              <div className="flex justify-between items-center gap-1">
                <span className="text-[#6e6e73] flex items-center gap-1">
                  <span>Engine Capacity:</span>
                  {tenure.review_flags?.engine_cc && (
                    <span className="text-[10px] text-amber-700 font-bold" title={tenure.review_flags.engine_cc}>⚠</span>
                  )}
                </span>
                {capacityDisplay ? (
                  <span className="font-semibold text-[#1b1717]">{capacityDisplay}</span>
                ) : (
                  <span className="text-[#6e6e73] italic">Not Recorded</span>
                )}
              </div>
              {tenure.engine_no && (
                <div className="flex justify-between">
                  <span className="text-[#6e6e73]">Engine No:</span>
                  <span className="font-mono text-[#1b1717]">{tenure.engine_no}</span>
                </div>
              )}
              {tenure.chassis_no && (
                <div className="flex justify-between">
                  <span className="text-[#6e6e73]">Chassis / VIN:</span>
                  <span className="font-mono text-[#1b1717]">{tenure.chassis_no}</span>
                </div>
              )}
              <div className="flex justify-between items-center gap-2">
                <span className="text-[#6e6e73]">Target Windscreen:</span>
                {tenure.windscreen_target && tenure.windscreen_target > 0 ? (
                  <span className="font-mono font-bold text-[#1b1717]">
                    {`RM ${tenure.windscreen_target.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`}
                  </span>
                ) : !tenure.windscreen_target_cleared && tenure.windscreen_auto_calc_amount ? (
                  <span className="inline-flex items-center gap-1.5">
                    <span className="font-mono font-bold text-[#1b1717]">
                      {`RM ${tenure.windscreen_auto_calc_amount.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`}
                    </span>
                    <span
                      className="rounded bg-sky-50 border border-sky-200 px-1.5 py-0.5 text-[10px] font-semibold text-sky-700 shrink-0 cursor-help"
                      title={`Vehicle costing estimate from Windscreen2U (${tenure.windscreen_auto_calc_label || "matched model"}; est. 15% add-on RM ${(tenure.windscreen_auto_calc_premium ?? tenure.windscreen_auto_calc_amount * 0.15).toLocaleString("en-MY", { minimumFractionDigits: 2 })}) — open Edit to clear`}
                    >
                      (auto calc.)
                    </span>
                  </span>
                ) : (
                  <span className="font-mono text-[#6e6e73]">None</span>
                )}
              </div>
              <div className="flex justify-between items-center">
                <span className="text-[#6e6e73]">Motor Discount (%):</span>
                {tenure.motor_discount_pct && tenure.motor_discount_pct > 0 ? (
                  <div className="relative group inline-flex items-center">
                    <span
                      title={motorDiscountTooltipText}
                      className="cursor-help font-mono font-bold text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-300 text-[11px]"
                    >
                      -{pctFormatted}% (Motor Only)
                    </span>
                    <div className="invisible opacity-0 group-hover:visible group-hover:opacity-100 transition-opacity pointer-events-none absolute right-0 bottom-full mb-1.5 z-30 w-56 rounded-lg border border-emerald-200 bg-white p-2.5 shadow-lg text-[11px] text-[#1b1717]">
                      <p className="font-bold text-emerald-800 mb-1.5">
                        {pctFormatted}% off Motor Premium
                      </p>
                      {activeDiscountEntries.length > 0 ? (
                        <div className="space-y-1">
                          {activeDiscountEntries.map((e) => {
                            const amt = Number(e.motor_discount_amount ?? e.effective_discount ?? 0);
                            return (
                              <div key={e.id} className="flex items-center justify-between gap-2">
                                <span className="text-[#6e6e73] truncate">{e.company_name}</span>
                                <span className="font-mono font-bold text-emerald-700 shrink-0">
                                  -RM {amt.toLocaleString("en-MY", {
                                    minimumFractionDigits: 2,
                                    maximumFractionDigits: 2,
                                  })}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      ) : (
                        <p className="text-[#6e6e73]">
                          Applied to Motor Premium only (excludes Road Tax &amp; Runner Fee)
                        </p>
                      )}
                    </div>
                  </div>
                ) : (
                  <span className="font-mono text-[#6e6e73]">0%</span>
                )}
              </div>
              <div className="flex justify-between">
                <span className="text-[#6e6e73]">Road Tax:</span>
                <span className="font-mono font-bold text-[#1b1717]">
                  {tenure.include_road_tax !== false
                    ? `RM ${tenure.road_tax.toFixed(2)}`
                    : "Excluded (RM 0.00)"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#6e6e73]">Runner Fee:</span>
                <span className="font-mono font-bold text-[#1b1717]">
                  {tenure.include_runner_fee !== false
                    ? `RM ${tenure.runner_fee.toFixed(2)}`
                    : "Excluded (RM 0.00)"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#6e6e73]">NCD Status:</span>
                <span className="font-bold text-[#1b1717]">
                  {tenure.ncd_percentage != null
                    ? `${
                        tenure.ncd_percentage % 1 === 0
                          ? tenure.ncd_percentage.toFixed(0)
                          : tenure.ncd_percentage.toFixed(2)
                      }%`
                    : "Not Detected"}
                </span>
              </div>
              <div className={`no-print print:hidden flex items-center justify-between pt-2 mt-2 border-t border-[#e5e5ea] ${isReadOnly ? "opacity-65 pointer-events-none" : ""}`}>
                <span className="text-[#6e6e73]">Subagent (Internal):</span>
                <SubagentBadgeButton
                  compact
                  mode={tenure.subagent?.mode || "unassigned"}
                  subagentName={tenure.subagent?.subagent_name}
                  whatsappNumber={tenure.subagent?.whatsapp_number}
                  scope={tenure.subagent?.scope}
                  isBusinessAccount={tenure.subagent?.is_business_account}
                  onClick={isReadOnly ? undefined : onOpenSubagentModal}
                />
              </div>
            </div>
          </div>
        </div>
      </div>

      <EditCustomerVehicleModal
        isOpen={editingFixedCosts}
        onClose={() => setEditingFixedCosts(false)}
        tenureId={tenure.id}
        customerNameInput={customerNameInput}
        setCustomerNameInput={setCustomerNameInput}
        icNoInput={icNoInput}
        setIcNoInput={setIcNoInput}
        startDateInput={startDateInput}
        endDateInput={endDateInput}
        onStartDateChange={onStartDateChange}
        onEndDateChange={onEndDateChange}
        vehicleNoInput={vehicleNoInput}
        setVehicleNoInput={setVehicleNoInput}
        initialVehicleNo={tenure.vehicle_no || ""}
        plateChangeMode={plateChangeMode}
        setPlateChangeMode={setPlateChangeMode}
        carBrandInput={carBrandInput}
        setCarBrandInput={setCarBrandInput}
        vehicleModelInput={vehicleModelInput}
        setVehicleModelInput={setVehicleModelInput}
        vehicleTypeInput={vehicleTypeInput}
        setVehicleTypeInput={setVehicleTypeInput}
        ownershipTypeInput={ownershipTypeInput}
        setOwnershipTypeInput={setOwnershipTypeInput}
        coverageTypeInput={coverageTypeInput}
        setCoverageTypeInput={setCoverageTypeInput}
        manufactureYearInput={manufactureYearInput}
        setManufactureYearInput={setManufactureYearInput}
        engineCcInput={engineCcInput}
        setEngineCcInput={setEngineCcInput}
        engineNoInput={engineNoInput}
        setEngineNoInput={setEngineNoInput}
        chassisNoInput={chassisNoInput}
        setChassisNoInput={setChassisNoInput}
        roadTaxInput={roadTaxInput}
        setRoadTaxInput={setRoadTaxInput}
        includeRoadTaxInput={includeRoadTaxInput}
        setIncludeRoadTaxInput={setIncludeRoadTaxInput}
        runnerFeeInput={runnerFeeInput}
        setRunnerFeeInput={setRunnerFeeInput}
        includeRunnerFeeInput={includeRunnerFeeInput}
        setIncludeRunnerFeeInput={setIncludeRunnerFeeInput}
        windscreenInput={windscreenInput}
        setWindscreenInput={setWindscreenInput}
        setWindscreenTouched={setWindscreenTouched}
        motorDiscountPctInput={motorDiscountPctInput}
        setMotorDiscountPctInput={setMotorDiscountPctInput}
        savingFixedCosts={savingFixedCosts}
        onSaveFixedCosts={onSaveFixedCosts}
      />
    </>
  );
}
