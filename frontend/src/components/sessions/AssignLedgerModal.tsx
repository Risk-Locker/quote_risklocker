"use client";

import React, { useEffect, useState } from "react";
import { MagnifyingGlass, Plus, CheckCircle, WarningCircle } from "@phosphor-icons/react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { useToast } from "@/components/ui/toast";

export interface AssignLedgerResult {
  status: string;
  session_id: string;
  tenure_id: string;
  vehicle_no: string;
  customer_name: string;
  is_referred_case: boolean;
}

export interface AssignLedgerModalProps {
  open: boolean;
  onClose: () => void;
  sessionId: string;
  filename?: string | null;
  initialVehicleNo?: string | null;
  initialChassisNo?: string | null;
  initialCustomerName?: string | null;
  initialIsRef?: boolean;
  candidateTenureIds?: string[];
  unassignedReason?: string | null;
  onAssigned: (result: AssignLedgerResult) => void | Promise<void>;
}

interface LedgerSearchItem {
  id: string;
  vehicle_no: string;
  customer_name?: string | null;
  chassis_no?: string | null;
  car_brand?: string | null;
  car_model?: string | null;
  expiry_month?: string | null;
  coverage_start_date?: string | null;
  coverage_end_date?: string | null;
  stage?: string | null;
}

function fmtShortDate(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "2-digit", year: "numeric" });
}

export function AssignLedgerModal({
  open,
  onClose,
  sessionId,
  filename,
  initialVehicleNo,
  initialChassisNo,
  initialCustomerName,
  initialIsRef = true,
  candidateTenureIds = [],
  unassignedReason,
  onAssigned,
}: AssignLedgerModalProps) {
  const { toast } = useToast();
  const [mode, setMode] = useState<"existing" | "create">("existing");
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [ledgers, setLedgers] = useState<LedgerSearchItem[]>([]);
  const [loadingLedgers, setLoadingLedgers] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [selectedTenureId, setSelectedTenureId] = useState<string>("");

  const cleanInitPlate =
    initialVehicleNo && initialVehicleNo.toUpperCase() !== "UNPLATED" ? initialVehicleNo : "";

  const [vehicleNo, setVehicleNo] = useState(cleanInitPlate);
  const [chassisNo, setChassisNo] = useState(initialChassisNo || "");
  const [customerName, setCustomerName] = useState(initialCustomerName || "");
  const [carBrand, setCarBrand] = useState("");
  const [carModel, setCarModel] = useState("");
  const [engineCc, setEngineCc] = useState("");
  const [manufactureYear, setManufactureYear] = useState("");
  const [coverageStartDate, setCoverageStartDate] = useState("");
  const [asRef, setAsRef] = useState<boolean>(Boolean(initialIsRef));

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  useEffect(() => {
    if (!open) return;
    setMode("existing");
    setSearchQuery(cleanInitPlate);
    setDebouncedQuery(cleanInitPlate);
    setSelectedTenureId("");
    setVehicleNo(cleanInitPlate);
    setChassisNo(initialChassisNo || "");
    setCustomerName(initialCustomerName || "");
    setCarBrand("");
    setCarModel("");
    setEngineCc("");
    setManufactureYear("");
    setCoverageStartDate("");
    setAsRef(Boolean(initialIsRef));
    setSubmitError("");
  }, [open, sessionId, cleanInitPlate, initialChassisNo, initialCustomerName, initialIsRef]);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => setDebouncedQuery(searchQuery.trim()), 250);
    return () => clearTimeout(t);
  }, [open, searchQuery]);

  useEffect(() => {
    if (!open || mode !== "existing") return;
    let active = true;
    setLoadingLedgers(true);
    setLoadError("");
    const params = new URLSearchParams({
      page: "1",
      page_size: debouncedQuery ? "25" : candidateTenureIds.length > 0 ? "50" : "10",
    });
    if (debouncedQuery) params.set("search", debouncedQuery);

    const candSet = new Set(candidateTenureIds);
    api<{ items?: LedgerSearchItem[] }>(`/tenures?${params.toString()}`)
      .then((res) => {
        if (!active) return;
        const rawRows = res.items || [];
        const rows =
          candSet.size > 0
            ? [...rawRows].sort((a, b) => Number(candSet.has(b.id)) - Number(candSet.has(a.id)))
            : rawRows;
        setLedgers(rows);
        if (rows.length > 0 && !selectedTenureId) {
          setSelectedTenureId(rows[0].id);
        }
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(apiErrorMessage(err));
        setLedgers([]);
      })
      .finally(() => {
        if (active) setLoadingLedgers(false);
      });

    return () => {
      active = false;
    };
  }, [open, mode, debouncedQuery]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setSubmitError("");

    if (mode === "existing") {
      if (!selectedTenureId) {
        setSubmitError("Please select an existing ledger row first.");
        return;
      }
    } else if (!vehicleNo.trim() && !chassisNo.trim()) {
      setSubmitError("Please enter at least a Vehicle Plate No. or Chassis / VIN.");
      return;
    }

    const body: Record<string, unknown> =
      mode === "existing"
        ? {
            mode: "existing",
            tenure_id: selectedTenureId,
            as_ref: asRef,
          }
        : {
            mode: "create",
            vehicle_no: vehicleNo.trim() || null,
            chassis_no: chassisNo.trim() || null,
            customer_name: customerName.trim() || null,
            car_brand: carBrand.trim() || null,
            car_model: carModel.trim() || null,
            engine_cc: engineCc.trim() || null,
            manufacture_year: manufactureYear.trim() ? Number(manufactureYear.trim()) : null,
            coverage_start_date: coverageStartDate.trim() || null,
            as_ref: asRef,
          };

    try {
      setSubmitting(true);
      const res = await api<AssignLedgerResult>(`/sessions/${sessionId}/assign-ledger`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      toast(`Assigned to ledger ${res.vehicle_no}`, "success");
      await onAssigned(res);
      onClose();
    } catch (err) {
      const msg = apiErrorMessage(err);
      setSubmitError(msg);
      toast(msg, "error");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => {
        if (!isOpen && !submitting) onClose();
      }}
      title="Assign Upload to Ledger"
      description={
        filename
          ? `Choose which vehicle ledger "${filename}" belongs to, or create a new ledger row.`
          : "Choose an existing vehicle ledger for this upload, or create a new ledger row."
      }
      maxWidth="xl"
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        {unassignedReason === "ref_multiple_tenures" ? (
          <div className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
            <strong>Multiple policy years / ledgers found</strong>
            {cleanInitPlate ? ` for ${cleanInitPlate}` : ""}. Please choose the exact policy year below or create a new renewal ledger.
          </div>
        ) : unassignedReason === "ref_no_matching_ledger" ? (
          <div className="rounded-xl border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-950">
            No matching vehicle ledger was found automatically{cleanInitPlate ? ` for ${cleanInitPlate}` : ""}. Pick an existing ledger below or switch to &quot;Create New Ledger&quot;.
          </div>
        ) : null}

        {/* Mode Switch */}
        <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-neutral-100 p-1 border border-[var(--rl-border)]">
          <button
            type="button"
            onClick={() => {
              setMode("existing");
              setSubmitError("");
            }}
            className={`px-3 py-2 rounded-lg text-xs font-bold transition-colors cursor-pointer ${
              mode === "existing"
                ? "bg-[#1b1717] text-white shadow-2xs"
                : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            Attach to Existing Ledger
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("create");
              setSubmitError("");
            }}
            className={`px-3 py-2 rounded-lg text-xs font-bold transition-colors cursor-pointer inline-flex items-center justify-center gap-1.5 ${
              mode === "create"
                ? "bg-[#1b1717] text-white shadow-2xs"
                : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            <Plus size={13} weight="bold" />
            Create New Ledger
          </button>
        </div>

        {mode === "existing" ? (
          <div className="space-y-2.5">
            <div className="relative">
              <MagnifyingGlass
                size={15}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)] pointer-events-none"
              />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by plate number, chassis, or customer name..."
                className="w-full h-9 pl-9 pr-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] focus:outline-none focus:border-[#1b1717]"
              />
            </div>

            {loadError ? (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {loadError}
              </div>
            ) : loadingLedgers ? (
              <div className="py-6 text-center text-xs text-[var(--rl-text-muted)]">
                Searching ledgers...
              </div>
            ) : ledgers.length === 0 ? (
              <div className="rounded-lg border border-dashed border-neutral-300 bg-neutral-50 px-3 py-5 text-center text-xs text-[var(--rl-text-muted)]">
                No matching ledger rows found. Switch to &quot;Create New Ledger&quot; to make one now.
              </div>
            ) : (
              <div className="max-h-60 overflow-y-auto divide-y divide-neutral-100 rounded-xl border border-[var(--rl-border)] bg-white">
                {ledgers.map((item) => {
                  const selected = selectedTenureId === item.id;
                  const isCandidateMatch = candidateTenureIds.includes(item.id);
                  const startFmt = fmtShortDate(item.coverage_start_date);
                  const endFmt = fmtShortDate(item.coverage_end_date);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setSelectedTenureId(item.id)}
                      className={`w-full text-left px-3 py-2.5 transition-colors cursor-pointer flex items-start justify-between gap-2 ${
                        selected ? "bg-amber-50/80" : "hover:bg-neutral-50"
                      }`}
                    >
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono font-bold text-xs text-[#1b1717]">
                            {item.vehicle_no}
                          </span>
                          {isCandidateMatch && (
                            <span className="rounded bg-amber-100 border border-amber-300 px-1.5 py-0.5 text-[10px] font-bold text-amber-950">
                              Matching Vehicle
                            </span>
                          )}
                          {item.stage && (
                            <span className="rounded bg-neutral-100 border border-neutral-200 px-1.5 py-0.5 text-[10px] font-semibold text-neutral-700">
                              {item.stage}
                            </span>
                          )}
                          {item.expiry_month && (
                            <span className="text-[10px] font-mono text-[var(--rl-text-muted)]">
                              Exp {item.expiry_month}
                            </span>
                          )}
                        </div>
                        <div className="text-xs font-medium text-[#1b1717] truncate">
                          {item.customer_name || "Unnamed Client"}
                        </div>
                        <div className="text-[10px] text-[var(--rl-text-muted)] flex items-center gap-2 flex-wrap">
                          {item.chassis_no && <span className="font-mono">VIN: {item.chassis_no}</span>}
                          {(item.car_brand || item.car_model) && (
                            <span>
                              {[item.car_brand, item.car_model].filter(Boolean).join(" ")}
                            </span>
                          )}
                          {startFmt && endFmt && (
                            <span>
                              {startFmt} - {endFmt}
                            </span>
                          )}
                        </div>
                      </div>
                      {selected && (
                        <CheckCircle size={17} weight="fill" className="text-emerald-600 shrink-0 mt-0.5" />
                      )}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="block text-[11px] font-bold text-[#1b1717]">
                  Vehicle Plate No. <span className="text-[var(--rl-text-muted)] font-normal">(or Chassis below)</span>
                </label>
                <button
                  type="button"
                  onClick={() => setVehicleNo("N/A")}
                  className="rounded border border-[var(--rl-border)] bg-neutral-50 hover:bg-neutral-100 px-1.5 py-0.5 text-[10px] font-bold text-[#1b1717] cursor-pointer"
                >
                  Set N/A
                </button>
              </div>
              <input
                type="text"
                value={vehicleNo}
                onChange={(e) => setVehicleNo(e.target.value)}
                placeholder="e.g. TJA7706 or N/A"
                className="w-full h-9 px-3 text-xs font-mono uppercase rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Chassis / VIN</label>
              <input
                type="text"
                value={chassisNo}
                onChange={(e) => setChassisNo(e.target.value)}
                placeholder="e.g. PL9CANSLL4C025204"
                className="w-full h-9 px-3 text-xs font-mono uppercase rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Customer / Business Name</label>
              <input
                type="text"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                placeholder="Optional — e.g. ZARIQ ZAKARIYA ENTERPRISE"
                className="w-full h-9 px-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Vehicle Brand</label>
              <input
                type="text"
                value={carBrand}
                onChange={(e) => setCarBrand(e.target.value)}
                placeholder="Optional — e.g. HINO"
                className="w-full h-9 px-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Vehicle Model</label>
              <input
                type="text"
                value={carModel}
                onChange={(e) => setCarModel(e.target.value)}
                placeholder="Optional — e.g. 500 SERIES"
                className="w-full h-9 px-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Engine CC / Tonnage</label>
              <input
                type="text"
                value={engineCc}
                onChange={(e) => setEngineCc(e.target.value)}
                placeholder="Optional — e.g. 1496 CC or 35 TON"
                className="w-full h-9 px-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Year of Make</label>
              <input
                type="number"
                min={1970}
                max={2040}
                value={manufactureYear}
                onChange={(e) => setManufactureYear(e.target.value)}
                placeholder="Optional — e.g. 2024"
                className="w-full h-9 px-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">Coverage Start Date</label>
              <input
                type="date"
                value={coverageStartDate}
                onChange={(e) => setCoverageStartDate(e.target.value)}
                className="w-full h-9 px-3 text-xs rounded-lg border border-[var(--rl-border)] bg-white focus:outline-none focus:border-[#1b1717]"
              />
            </div>
          </div>
        )}

        {/* Ref toggle */}
        <label className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3 cursor-pointer">
          <input
            type="checkbox"
            checked={asRef}
            onChange={(e) => setAsRef(e.target.checked)}
            className="mt-0.5 size-4 accent-[#1b1717] cursor-pointer"
          />
          <span className="text-xs text-amber-950 leading-snug">
            <strong>Keep as Referred Case (Ref)</strong> — extracts pricing only and hydrates customer &amp; vehicle specs from the ledger without ever changing ledger identity.
          </span>
        </label>

        {submitError && (
          <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
            <WarningCircle size={15} weight="bold" className="shrink-0" />
            <span>{submitError}</span>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 pt-2 border-t border-[var(--rl-border)]">
          <Button type="button" variant="secondary" size="sm" disabled={submitting} onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="sm" loading={submitting}>
            {mode === "existing" ? "Assign to Selected Ledger" : "Create Ledger & Assign"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
