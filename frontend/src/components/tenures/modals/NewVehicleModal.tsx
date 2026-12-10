"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import { Car, XCircle, FilePdf, ArrowRight, ArrowsClockwise, Sparkle } from "@phosphor-icons/react";
import { WindscreenCalcButton } from "@/components/ui/windscreen-calc-button";
import { VehicleClassificationFields } from "@/components/ui/vehicle-classification-fields";
import { type OwnershipTypeValue } from "@/lib/vehicle-classification";
import type { SubagentItem } from "@/components/subagents/types";
import { POPULAR_BRANDS } from "../types";

export interface AddCustomVehicleModalProps {
  isOpen: boolean;
  onClose: () => void;
  newVehPlate: string;
  setNewVehPlate: (val: string) => void;
  newVehChassis: string;
  setNewVehChassis: (val: string) => void;
  newVehCustomerName: string;
  setNewVehCustomerName: (val: string) => void;
  newVehIcNo: string;
  setNewVehIcNo: (val: string) => void;
  newVehBrand: string;
  setNewVehBrand: (val: string) => void;
  newVehCustomBrand: string;
  setNewVehCustomBrand: (val: string) => void;
  newVehModel: string;
  setNewVehModel: (val: string) => void;
  newVehVehicleType?: string;
  setNewVehVehicleType?: (val: string) => void;
  newVehOwnership?: OwnershipTypeValue;
  setNewVehOwnership?: (val: OwnershipTypeValue) => void;
  newVehYom: string;
  setNewVehYom: (val: string) => void;
  newVehEngineCc: string;
  setNewVehEngineCc: (val: string) => void;
  newVehStartDate: string;
  onStartDateChange: (val: string) => void;
  newVehEndDate: string;
  onEndDateChange: (val: string) => void;
  newVehWindscreen: string;
  setNewVehWindscreen: (val: string) => void;
  newVehSubagent?: string;
  setNewVehSubagent?: (val: string) => void;
  subagents?: SubagentItem[];
  savingNewVehicle: boolean;
  onCreateVehicle: (openComparison: boolean) => Promise<void>;
}

export function AddCustomVehicleModal({
  isOpen,
  onClose,
  newVehPlate,
  setNewVehPlate,
  newVehChassis,
  setNewVehChassis,
  newVehCustomerName,
  setNewVehCustomerName,
  newVehIcNo,
  setNewVehIcNo,
  newVehBrand,
  setNewVehBrand,
  newVehCustomBrand,
  setNewVehCustomBrand,
  newVehModel,
  setNewVehModel,
  newVehVehicleType = "Car",
  setNewVehVehicleType,
  newVehOwnership = "Private",
  setNewVehOwnership,
  newVehYom,
  setNewVehYom,
  newVehEngineCc,
  setNewVehEngineCc,
  newVehStartDate,
  onStartDateChange,
  newVehEndDate,
  onEndDateChange,
  newVehWindscreen,
  setNewVehWindscreen,
  newVehSubagent = "unassigned",
  setNewVehSubagent,
  subagents = [],
  savingNewVehicle,
  onCreateVehicle,
}: AddCustomVehicleModalProps) {
  const [wsCalcStatus, setWsCalcStatus] = useState<{ info: string | null; error: string | null }>({
    info: null,
    error: null,
  });
  useEffect(() => {
    if (isOpen) {
      setWsCalcStatus({ info: null, error: null });
    }
  }, [isOpen]);
  if (!isOpen) return null;

  const effectiveBrand = newVehBrand === "Other" ? newVehCustomBrand.trim() : newVehBrand.trim();

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs animate-in fade-in duration-150"
      onClick={() => !savingNewVehicle && onClose()}
    >
      <div
        className="bg-white rounded-[var(--rl-radius-md)] border border-neutral-200 shadow-xl w-full max-w-2xl overflow-hidden animate-in zoom-in-95 duration-150 flex flex-col max-h-[90vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-4 bg-neutral-900 text-white flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-full bg-white/10 flex items-center justify-center text-white">
              <Car size={18} weight="bold" />
            </div>
            <div>
              <h3 className="text-sm font-bold tracking-tight">Add Custom Vehicle &amp; Policy</h3>
              <p className="text-[11px] text-neutral-300">
                Register a vehicle to track on the renewal ledger and start marketing comparison quotes.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={savingNewVehicle}
            aria-label="Close modal"
            data-testid="close-add-vehicle-btn"
            className="text-neutral-400 hover:text-white p-1 rounded-sm cursor-pointer transition-colors"
          >
            <XCircle size={18} weight="bold" />
          </button>
        </div>

        <div className="p-5 space-y-4 overflow-y-auto">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <div className="flex items-center justify-between gap-2 mb-1">
                <label className="block text-xs font-bold text-neutral-800">
                  Vehicle Reg. No (Plate){" "}
                  {(!newVehPlate.trim() || newVehPlate.trim().toUpperCase() === "N/A") ? null : (
                    <span className="text-rose-500">*</span>
                  )}
                </label>
                <button
                  type="button"
                  onClick={() => setNewVehPlate("N/A")}
                  className="text-[10px] font-bold px-1.5 py-0.5 rounded-sm border border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100 transition-colors cursor-pointer"
                >
                  No Plate (N/A)
                </button>
              </div>
              <input
                type="text"
                value={newVehPlate}
                onChange={(e) => setNewVehPlate(e.target.value.toUpperCase().replace(/\s+/g, ""))}
                placeholder="e.g. WVV1234 or N/A"
                className="w-full px-3 py-2 text-xs font-mono font-bold uppercase rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
                autoFocus
              />
              <span className="text-[10px] text-neutral-400 mt-0.5 block">
                Use <span className="font-semibold text-neutral-600">N/A</span> with Chassis / VIN below if plate is not yet registered.
              </span>
            </div>

            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Chassis / VIN{" "}
                {(!newVehPlate.trim() || newVehPlate.trim().toUpperCase() === "N/A") && (
                  <span className="text-rose-500">*</span>
                )}
              </label>
              <input
                type="text"
                value={newVehChassis}
                onChange={(e) => setNewVehChassis(e.target.value.toUpperCase().replace(/\s+/g, ""))}
                placeholder="e.g. PM2B200S003123456"
                className="w-full px-3 py-2 text-xs font-mono uppercase rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
              <span className="text-[10px] text-neutral-400 mt-0.5 block">
                Required anchor when car plate is N/A or unavailable.
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Customer / Policyholder Name <span className="text-rose-500">*</span>
              </label>
              <input
                type="text"
                value={newVehCustomerName}
                onChange={(e) => setNewVehCustomerName(e.target.value)}
                placeholder="e.g. Tan Ah Kow or ABC Logistics Sdn Bhd"
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
              <span className="text-[10px] text-neutral-400 mt-0.5 block">
                Individual policyholder or commercial enterprise name.
              </span>
            </div>

            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                IC / Passport / Company Reg No.
              </label>
              <input
                type="text"
                value={newVehIcNo}
                onChange={(e) => setNewVehIcNo(e.target.value)}
                placeholder="e.g. 901010-14-1234 or 202301012345"
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
            </div>
          </div>

          {setNewVehVehicleType && setNewVehOwnership && (
            <div className="p-3 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50/70">
              <VehicleClassificationFields
                vehicleType={newVehVehicleType}
                ownershipType={newVehOwnership}
                onChange={(nextVt, nextOwn, _prevCat, nextCat) => {
                  setNewVehVehicleType(nextVt);
                  setNewVehOwnership(nextOwn);
                  if ((nextCat === "Lorry" || nextCat === "EVCommercial") && !/kg|ton/i.test(newVehEngineCc)) {
                    setNewVehEngineCc("5000 KG");
                  } else if ((nextCat === "EVSaloonCar" || nextCat === "EVNonSaloonCar" || nextCat === "EVMotorcycle") && !/k?w\b/i.test(newVehEngineCc)) {
                    setNewVehEngineCc("150 kW");
                  } else if (!nextCat.startsWith("EV") && nextCat !== "Lorry" && /kg|ton|k?w\b/i.test(newVehEngineCc)) {
                    setNewVehEngineCc("1496 CC");
                  }
                }}
                inputClassName="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Brand / Manufacturer
              </label>
              <div className="flex gap-2">
                <select
                  value={newVehBrand}
                  onChange={(e) => setNewVehBrand(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
                >
                  {POPULAR_BRANDS.map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </select>
                {newVehBrand === "Other" && (
                  <input
                    type="text"
                    value={newVehCustomBrand}
                    onChange={(e) => setNewVehCustomBrand(e.target.value)}
                    placeholder="Specify Make"
                    className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
                  />
                )}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">Model</label>
              <input
                type="text"
                value={newVehModel}
                onChange={(e) => setNewVehModel(e.target.value)}
                placeholder="e.g. Myvi 1.5 AV or City V"
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Year of Make (YOM)
              </label>
              <input
                type="number"
                min="1980"
                max={new Date().getFullYear() + 1}
                value={newVehYom}
                onChange={(e) => setNewVehYom(e.target.value)}
                placeholder="e.g. 2022"
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Engine Capacity (CC)
              </label>
              <input
                type="text"
                value={newVehEngineCc}
                onChange={(e) => setNewVehEngineCc(e.target.value)}
                placeholder="e.g. 1496 CC"
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Coverage Start Date
              </label>
              <input
                type="date"
                value={newVehStartDate}
                onChange={(e) => onStartDateChange(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
              <span className="text-[10px] text-neutral-400 mt-0.5 block">
                Auto-calculates expiry (+1 yr -1 day).
              </span>
            </div>

            <div>
              <label className="block text-xs font-bold text-neutral-800 mb-1">
                Coverage End Date (Expiry)
              </label>
              <input
                type="date"
                value={newVehEndDate}
                onChange={(e) => onEndDateChange(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
            </div>

            <div>
              <div className="flex items-center justify-between gap-2 mb-1">
                <label className="block text-xs font-bold text-neutral-800">
                  Target Windscreen (RM)
                </label>
                <WindscreenCalcButton
                  compact
                  label="Calculate"
                  lookupPayload={{
                    brand: effectiveBrand || undefined,
                    model: newVehModel.trim() || undefined,
                    manufacture_year: newVehYom.trim() || undefined,
                  }}
                  onCalculated={(res) => {
                    if (res.coverage_amount != null) {
                      setNewVehWindscreen(String(res.coverage_amount));
                    }
                  }}
                  onStatusChange={setWsCalcStatus}
                />
              </div>
              <input
                type="number"
                step="100"
                value={newVehWindscreen}
                onChange={(e) => {
                  setNewVehWindscreen(e.target.value);
                  setWsCalcStatus({ info: null, error: null });
                }}
                placeholder="e.g. 1000 or 1500"
                className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900"
              />
              {wsCalcStatus.error && (
                <p className="mt-1 text-[10px] font-medium text-red-600">{wsCalcStatus.error}</p>
              )}
              {wsCalcStatus.info && (
                <p className="mt-1 text-[10px] font-medium text-blue-700">{wsCalcStatus.info}</p>
              )}
            </div>

            {setNewVehSubagent && (
              <div className="sm:col-span-2">
                <label className="block text-xs font-bold text-neutral-800 mb-1">
                  Subagent Assignment (Optional)
                </label>
                <select
                  value={newVehSubagent}
                  onChange={(e) => setNewVehSubagent(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-[var(--rl-radius-sm)] border border-neutral-300 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:border-neutral-900 cursor-pointer"
                >
                  <option value="unassigned">Unassigned (prompt before Quotation Workspace)</option>
                  <option value="individual">Individual (No Subagent)</option>
                  {subagents.map((sa) => (
                    <option key={sa.id} value={sa.id}>
                      {sa.name} {sa.whatsapp_number ? `(${sa.whatsapp_number})` : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          <div className="p-3 rounded-[var(--rl-radius-sm)] bg-neutral-50 border border-neutral-200 flex items-center justify-between text-xs text-neutral-600">
            <div className="flex items-center gap-2">
              <FilePdf size={16} className="text-neutral-500 shrink-0" />
              <span>Already have quotation PDFs from insurers?</span>
            </div>
            <Link
              href={"/upload/marketing-comparison" as Route}
              onClick={onClose}
              className="font-bold text-neutral-900 hover:underline flex items-center gap-1"
            >
              <span>Upload PDFs directly</span>
              <ArrowRight size={12} weight="bold" />
            </Link>
          </div>
        </div>

        <div className="p-4 bg-neutral-50 border-t border-neutral-200 flex flex-col sm:flex-row items-center justify-end gap-2.5 shrink-0">
          <button
            type="button"
            onClick={onClose}
            disabled={savingNewVehicle}
            data-testid="cancel-add-vehicle-btn"
            className="w-full sm:w-auto px-4 py-2 text-xs font-semibold text-neutral-600 hover:text-neutral-900 transition-colors cursor-pointer disabled:opacity-50"
          >
            Cancel
          </button>

          <button
            type="button"
            onClick={() => onCreateVehicle(false)}
            disabled={savingNewVehicle}
            className="w-full sm:w-auto px-4 py-2 text-xs font-bold rounded-[var(--rl-radius-sm)] bg-white hover:bg-neutral-100 text-neutral-800 border border-neutral-300 transition-all shadow-2xs cursor-pointer disabled:opacity-50"
          >
            {savingNewVehicle ? "Saving..." : "Save to Ledger Only"}
          </button>

          <button
            type="button"
            onClick={() => onCreateVehicle(true)}
            disabled={savingNewVehicle}
            className="w-full sm:w-auto px-4 py-2 text-xs font-bold rounded-[var(--rl-radius-sm)] bg-neutral-900 hover:bg-neutral-800 text-white transition-all shadow-xs cursor-pointer flex items-center justify-center gap-1.5 disabled:opacity-50"
          >
            {savingNewVehicle ? (
              <>
                <ArrowsClockwise size={14} className="animate-spin" />
                <span>Creating Vehicle...</span>
              </>
            ) : (
              <>
                <Sparkle size={14} weight="bold" className="text-amber-400" />
                <span>Save &amp; Build Comparison Matrix</span>
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
