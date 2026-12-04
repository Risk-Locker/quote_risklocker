"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowsLeftRight,
  Car,
  CheckCircle,
  MagnifyingGlass,
  PencilSimple,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";

export interface PlateHistoryEntry {
  id: string;
  plate_no: string;
  chassis_no?: string | null;
  effective_from?: string | null;
  effective_to?: string | null;
  source_tenure_id?: string | null;
}

export interface LookupVehicleTenureItem {
  id: string;
  vehicle_no: string;
  customer_name: string;
  stage?: string | null;
  status?: string | null;
  coverage_start_date?: string | null;
  coverage_end_date?: string | null;
  expiry_month?: string | null;
  is_covernote_issued?: boolean;
}

export interface VehicleLookupResponse {
  found: boolean;
  vehicle: {
    id: string;
    vehicle_no?: string | null;
    chassis_no?: string | null;
    engine_no?: string | null;
    car_brand?: string | null;
    car_model?: string | null;
    engine_cc?: string | null;
    manufacture_year?: number | null;
    is_provisional?: boolean;
    current_owner_name?: string | null;
  } | null;
  plate_history: PlateHistoryEntry[];
  tenures: LookupVehicleTenureItem[];
}

export interface AmendPlateResponse {
  success: boolean;
  mode: "correction" | "interchange";
  old_plate?: string | null;
  new_plate: string;
  chassis_no?: string | null;
  tracked_vehicle_id: string;
  updated_tenure_ids: string[];
  updated_tenures_count: number;
  updated_sessions_count: number;
  preserved_historical_tenures_count: number;
  detached_vehicles: Array<{
    vehicle_id: string;
    chassis_no?: string | null;
    fallback_vehicle_no?: string | null;
  }>;
  merged_vehicle_ids: string[];
  plate_history: PlateHistoryEntry[];
  warning?: string | null;
}

interface AmendPlateModalProps {
  isOpen: boolean;
  onClose: () => void;
  initialChassisNo?: string | null;
  initialTenureId?: string | null;
  initialTrackedVehicleId?: string | null;
  initialCurrentPlate?: string | null;
  onAmended: (result: AmendPlateResponse) => void | Promise<void>;
}

function formatShortDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString("en-MY", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function normalizePlatePreview(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
}

function extractApiError(err: unknown): string {
  if (err && typeof err === "object") {
    const anyErr = err as { message?: string; detail?: unknown };
    if (typeof anyErr.detail === "string" && anyErr.detail) return anyErr.detail;
    if (anyErr.detail && typeof anyErr.detail === "object") {
      const msg = (anyErr.detail as { message?: string }).message;
      if (msg) return msg;
    }
    if (anyErr.message) return anyErr.message;
  }
  return "Operation failed. Please check the details and try again.";
}

export function AmendPlateModal({
  isOpen,
  onClose,
  initialChassisNo,
  initialTenureId,
  initialTrackedVehicleId,
  initialCurrentPlate,
  onAmended,
}: AmendPlateModalProps) {
  const { toast } = useToast();
  const [searchInput, setSearchInput] = useState("");
  const [bindChassisInput, setBindChassisInput] = useState("");
  const [newPlateInput, setNewPlateInput] = useState("");
  const [mode, setMode] = useState<"correction" | "interchange">("correction");
  const [notesInput, setNotesInput] = useState("");

  const [lookingUp, setLookingUp] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lookupData, setLookupData] = useState<VehicleLookupResponse | null>(null);

  const runLookup = useCallback(
    async (opts: {
      chassisNo?: string | null;
      query?: string | null;
      tenureId?: string | null;
      trackedVehicleId?: string | null;
    }) => {
      const params = new URLSearchParams();
      if (opts.chassisNo && opts.chassisNo.trim()) {
        params.set("chassis_no", opts.chassisNo.trim());
      }
      if (opts.query && opts.query.trim()) {
        params.set("query", opts.query.trim());
      }
      if (opts.tenureId && opts.tenureId.trim()) {
        params.set("tenure_id", opts.tenureId.trim());
      }
      if (opts.trackedVehicleId && opts.trackedVehicleId.trim()) {
        params.set("tracked_vehicle_id", opts.trackedVehicleId.trim());
      }
      if (!params.toString()) {
        setLookupData(null);
        return;
      }

      setLookingUp(true);
      setErrorMsg(null);
      try {
        const res = await api<VehicleLookupResponse>(
          `/tenures/vehicles/lookup-by-chassis?${params.toString()}`
        );
        setLookupData(res);
        if (!res.found) {
          setErrorMsg("No matching vehicle found for that chassis / plate.");
          return;
        }
        const v = res.vehicle;
        if (v?.chassis_no) {
          setSearchInput(v.chassis_no);
          setBindChassisInput(v.chassis_no);
        }
        const curPlate = (v?.vehicle_no || "").trim().toUpperCase();
        const ch = (v?.chassis_no || "").trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
        const isProvisionalOrChassis =
          !curPlate ||
          Boolean(v?.is_provisional) ||
          curPlate.startsWith("UNPLATED") ||
          curPlate === ch ||
          curPlate === "N/A";
        setMode(isProvisionalOrChassis ? "correction" : "correction");
      } catch (err) {
        setErrorMsg(extractApiError(err));
      } finally {
        setLookingUp(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    setNewPlateInput("");
    setNotesInput("");
    setSearchInput((initialChassisNo || initialCurrentPlate || "").trim().toUpperCase());
    setBindChassisInput((initialChassisNo || "").trim().toUpperCase());
    setLookupData(null);

    if (initialChassisNo || initialTrackedVehicleId || initialTenureId) {
      void runLookup({
        chassisNo: initialChassisNo,
        tenureId: initialTenureId,
        trackedVehicleId: initialTrackedVehicleId,
      });
    }
  }, [isOpen, initialChassisNo, initialTrackedVehicleId, initialTenureId, initialCurrentPlate, runLookup]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, submitting, onClose]);

  const normalizedPreview = useMemo(() => {
    const trimmed = (newPlateInput || "").trim().toUpperCase();
    if (trimmed === "N/A" || trimmed === "NA" || trimmed === "UNPLATED") return "N/A";
    return normalizePlatePreview(newPlateInput);
  }, [newPlateInput]);

  if (!isOpen) return null;

  const vehicle = lookupData?.found ? lookupData.vehicle : null;
  const effectiveChassis = (vehicle?.chassis_no || bindChassisInput || "").trim().toUpperCase();

  const handleManualSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchInput.trim()) {
      setErrorMsg("Enter a chassis number or existing plate to locate the physical vehicle.");
      return;
    }
    void runLookup({ query: searchInput.trim() });
  };

  const handleSubmitAmend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vehicle && !initialTenureId && !initialTrackedVehicleId) {
      setErrorMsg("Look up the vehicle by chassis number first.");
      return;
    }
    const isSettingUnplated = normalizedPreview === "N/A";
    if (!isSettingUnplated && (!normalizedPreview || normalizedPreview.length < 2)) {
      setErrorMsg("Enter the new car plate number (e.g. MALAYSIA2026 or VAA1234), or click Set N/A.");
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const payload = {
        new_plate: normalizedPreview,
        chassis_no: effectiveChassis || null,
        tracked_vehicle_id: vehicle?.id || initialTrackedVehicleId || null,
        tenure_id: initialTenureId || null,
        mode,
        notes: notesInput.trim() || null,
      };
      const res = await api<AmendPlateResponse>("/tenures/vehicles/amend-plate", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const detachedNote =
        res.detached_vehicles.length > 0
          ? ` Detached ${res.new_plate} from ${res.detached_vehicles.length} other chassis.`
          : "";
      toast(
        `Plate updated to ${res.new_plate} across ${res.updated_tenures_count} ledger${
          res.updated_tenures_count === 1 ? "" : "s"
        } and ${res.updated_sessions_count} draft${res.updated_sessions_count === 1 ? "" : "s"}.${detachedNote}`,
        "success"
      );
      await onAmended(res);
      onClose();
    } catch (err) {
      setErrorMsg(extractApiError(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 overflow-y-auto no-print"
      onClick={() => {
        if (!submitting) onClose();
      }}
    >
      <div
        className="w-full max-w-2xl rounded-2xl bg-white border border-[#e5e5ea] shadow-2xl overflow-hidden my-6 flex flex-col max-h-[90vh]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 bg-[#f5f5f7] border-b border-[#e5e5ea] flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-[#1b1717] text-white">
              <Car size={16} weight="bold" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#1b1717]">
                Amend Car Plate Number (Anchored by Chassis)
              </h3>
              <p className="text-[11px] text-[#6e6e73]">
                Supports standard plates &amp; Malaysian special series (e.g. MALAYSIA2026) via Chassis No.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="p-1.5 rounded-lg border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] transition-colors cursor-pointer"
            title="Close"
          >
            <X size={16} weight="bold" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-xs">
          {/* Step 1: Chassis Lookup */}
          <form onSubmit={handleManualSearch} className="space-y-2">
            <label className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73] block">
              Step 1 · Locate Vehicle by Chassis / VIN (or Current Plate)
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value.toUpperCase())}
                placeholder="e.g. PLB21308062040015"
                className="flex-1 rounded-lg px-3 py-2 text-xs font-mono font-semibold border border-[#e5e5ea] bg-white text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
              />
              <button
                type="submit"
                disabled={lookingUp}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-[#1b1717] bg-[#1b1717] text-white font-bold hover:bg-black transition-colors disabled:opacity-50 cursor-pointer"
              >
                <MagnifyingGlass size={14} weight="bold" />
                <span>{lookingUp ? "Searching..." : "Lookup"}</span>
              </button>
            </div>
          </form>

          {/* Error Banner */}
          {errorMsg && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-rose-900">
              <WarningCircle size={16} weight="fill" className="text-rose-600 shrink-0 mt-0.5" />
              <span className="font-medium leading-relaxed">{errorMsg}</span>
            </div>
          )}

          {/* Resolved Physical Vehicle Summary */}
          {vehicle && (
            <div className="rounded-xl border border-[#e5e5ea] bg-[#f5f5f7] p-4 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs font-bold text-[#1b1717]">
                      {[vehicle.car_brand, vehicle.car_model].filter(Boolean).join(" ") || "Tracked Vehicle"}
                    </span>
                    {vehicle.manufacture_year && (
                      <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-white border border-[#e5e5ea] text-[#454545]">
                        YOM {vehicle.manufacture_year}
                      </span>
                    )}
                    {vehicle.is_provisional && (
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-200">
                        Provisional Plate
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-[#6e6e73] mt-0.5">
                    Owner: <strong className="text-[#1b1717]">{vehicle.current_owner_name || "Unassigned"}</strong>
                    {vehicle.engine_no ? ` · Engine: ${vehicle.engine_no}` : ""}
                  </p>
                </div>

                <div className="text-right">
                  <span className="text-[10px] font-bold uppercase text-[#6e6e73] block">Current Recorded Plate</span>
                  <span className="font-mono font-bold text-xs text-[#1b1717] bg-white px-2 py-0.5 rounded border border-[#e5e5ea] inline-block mt-0.5">
                    {vehicle.vehicle_no || "UNPLATED"}
                  </span>
                </div>
              </div>

              {/* Chassis Anchor Box */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1 border-t border-[#e5e5ea]">
                <div>
                  <span className="text-[10px] font-bold uppercase text-[#6e6e73] block mb-1">
                    Chassis / VIN Anchor
                  </span>
                  {vehicle.chassis_no ? (
                    <span className="inline-flex items-center gap-1 font-mono font-bold text-xs text-emerald-900 bg-emerald-50 border border-emerald-200 px-2.5 py-1 rounded-md">
                      <CheckCircle size={13} weight="fill" className="text-emerald-600" />
                      {vehicle.chassis_no}
                    </span>
                  ) : (
                    <input
                      type="text"
                      value={bindChassisInput}
                      onChange={(e) => setBindChassisInput(e.target.value.toUpperCase())}
                      placeholder="Bind Chassis No (min 8 chars)"
                      className="w-full rounded-md px-2.5 py-1 text-xs font-mono border border-amber-300 bg-white text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
                    />
                  )}
                </div>

                <div>
                  <span className="text-[10px] font-bold uppercase text-[#6e6e73] block mb-1">
                    Plate History ({lookupData?.plate_history?.length || 0})
                  </span>
                  <div className="flex flex-wrap gap-1">
                    {lookupData?.plate_history && lookupData.plate_history.length > 0 ? (
                      lookupData.plate_history.map((ph) => (
                        <span
                          key={ph.id}
                          className={`font-mono text-[10px] px-1.5 py-0.5 rounded border ${
                            !ph.effective_to
                              ? "bg-[#1b1717] text-white border-[#1b1717] font-bold"
                              : "bg-white text-[#6e6e73] border-[#e5e5ea] line-through"
                          }`}
                        >
                          {ph.plate_no}
                        </span>
                      ))
                    ) : (
                      <span className="text-[11px] text-[#6e6e73] italic">No plate history recorded yet</span>
                    )}
                  </div>
                </div>
              </div>

              {/* Linked Tenures Preview */}
              {lookupData?.tenures && lookupData.tenures.length > 0 && (
                <div className="pt-2 border-t border-[#e5e5ea]">
                  <span className="text-[10px] font-bold uppercase text-[#6e6e73] block mb-1.5">
                    Linked Policy Tenures ({lookupData.tenures.length})
                  </span>
                  <div className="max-h-28 overflow-y-auto space-y-1 pr-1">
                    {lookupData.tenures.map((t) => (
                      <div
                        key={t.id}
                        className="flex items-center justify-between gap-2 rounded-lg bg-white border border-[#e5e5ea] px-2.5 py-1.5 text-[11px]"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-mono font-bold text-[#1b1717]">{t.vehicle_no}</span>
                          <span className="text-[#6e6e73] truncate">{t.customer_name}</span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className="text-[10px] text-[#6e6e73] font-mono">
                            {formatShortDate(t.coverage_start_date)} - {formatShortDate(t.coverage_end_date)}
                          </span>
                          <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#f5f5f7] border border-[#e5e5ea] text-[#1b1717]">
                            {t.stage || "Quotations"}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Step 2: New Plate & Mode */}
          <form onSubmit={handleSubmitAmend} className="space-y-4">
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73]">
                  Step 2 · New Car Plate Number *
                </label>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setNewPlateInput("N/A")}
                    className="rounded border border-[#e5e5ea] bg-[#f5f5f7] hover:bg-neutral-200 px-2 py-0.5 text-[10px] font-bold text-[#1b1717] cursor-pointer"
                    title="Clear plate and mark vehicle N/A (tracked by chassis)"
                  >
                    Set N/A (Unplated)
                  </button>
                  {normalizedPreview && (
                    <span className="text-[10px] font-mono font-semibold text-[#454545]">
                      Saved format: <strong className="text-[#1b1717]">{normalizedPreview}</strong>
                    </span>
                  )}
                </div>
              </div>
              <input
                type="text"
                value={newPlateInput}
                onChange={(e) => setNewPlateInput(e.target.value.toUpperCase())}
                placeholder="e.g. MALAYSIA2026, VAA1234, or N/A"
                className="w-full rounded-lg px-3 py-2.5 text-sm font-mono font-bold border border-[#e5e5ea] bg-white text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]/30 focus:border-[#1b1717]"
              />
            </div>

            {/* Amendment Mode Selector */}
            <div className="space-y-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73] block">
                Amendment Mode
              </span>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => setMode("correction")}
                  className={`text-left rounded-xl border p-3 transition-all cursor-pointer ${
                    mode === "correction"
                      ? "border-[#1b1717] bg-[#1b1717]/5 ring-1 ring-[#1b1717]"
                      : "border-[#e5e5ea] bg-white hover:bg-neutral-50"
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-[#1b1717]">
                    <PencilSimple size={14} weight="bold" />
                    <span>Correction (Fix OCR / Unplated)</span>
                  </div>
                  <p className="text-[11px] text-[#6e6e73] mt-1 leading-relaxed">
                    Updates this vehicle and <strong>all linked tenures, cover notes, and drafts</strong> to the right plate.
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => setMode("interchange")}
                  className={`text-left rounded-xl border p-3 transition-all cursor-pointer ${
                    mode === "interchange"
                      ? "border-[#1b1717] bg-[#1b1717]/5 ring-1 ring-[#1b1717]"
                      : "border-[#e5e5ea] bg-white hover:bg-neutral-50"
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-[#1b1717]">
                    <ArrowsLeftRight size={14} weight="bold" />
                    <span>JPJ Plate Change / Interchange</span>
                  </div>
                  <p className="text-[11px] text-[#6e6e73] mt-1 leading-relaxed">
                    Records plate history and updates active/future tenures while <strong>keeping past closed Cover Notes</strong> on the old plate.
                  </p>
                </button>
              </div>
            </div>

            <div>
              <label className="text-[11px] font-semibold text-[#454545] block mb-1">
                Audit Note (Optional)
              </label>
              <input
                type="text"
                value={notesInput}
                onChange={(e) => setNotesInput(e.target.value)}
                placeholder="e.g. Commemorative plate MALAYSIA2026 confirmed on JPJ voc / cover note"
                className="w-full rounded-lg px-3 py-2 text-xs border border-[#e5e5ea] bg-white text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
              />
            </div>

            {/* Footer */}
            <div className="pt-3 border-t border-[#e5e5ea] flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                disabled={submitting}
                className="px-4 py-2 rounded-lg border border-[#e5e5ea] bg-white text-xs font-semibold text-[#454545] hover:bg-neutral-100 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting || !normalizedPreview}
                className="px-4 py-2 rounded-lg bg-[#1b1717] text-white text-xs font-bold hover:bg-black transition-colors disabled:opacity-50 cursor-pointer"
              >
                {submitting ? "Amending Plate..." : `Amend Plate${normalizedPreview ? ` to ${normalizedPreview}` : ""}`}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
