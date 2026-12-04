"use client";

import React, { useState, useEffect } from "react";
import {
  Car,
  User,
  X,
  CheckCircle,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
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

export function EditVehicleDealModal({
  isOpen,
  onClose,
  tenure,
  subagents = [],
  onOpenAmendPlate,
  onSave,
}: EditVehicleDealModalProps) {
  const { toast } = useToast();
  const [customerName, setCustomerName] = useState("");
  const [customerIcNo, setCustomerIcNo] = useState("");
  const [vehicleNo, setVehicleNo] = useState("");
  const [chassisNo, setChassisNo] = useState("");
  const [engineNo, setEngineNo] = useState("");
  const [carBrand, setCarBrand] = useState("");
  const [carModel, setCarModel] = useState("");
  const [engineCc, setEngineCc] = useState("");
  const [stage, setStage] = useState("Quotations");
  const [businessType, setBusinessType] = useState("Renewal");
  const [subagentChoice, setSubagentChoice] = useState<string>("__unassigned__");
  const [roadTax, setRoadTax] = useState("0");
  const [runnerFee, setRunnerFee] = useState("0");
  const [comment, setComment] = useState("");
  const [clientPreferenceNotes, setClientPreferenceNotes] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (tenure) {
      setCustomerName(tenure.customer_name || "");
      setCustomerIcNo(tenure.customer_ic_no || "");
      setVehicleNo(tenure.vehicle_no || "");
      setChassisNo(tenure.chassis_no || "");
      setEngineNo(tenure.engine_no || "");
      setCarBrand(tenure.car_brand || "");
      setCarModel(tenure.car_model || "");
      setEngineCc(tenure.engine_cc || "");
      setStage(tenure.stage || "Quotations");
      setBusinessType(tenure.business_type || "Renewal");
      const effMode = tenure.subagent?.mode ?? tenure.subagent_mode ?? "unassigned";
      const effSubId = tenure.subagent?.subagent_id ?? tenure.subagent_id;
      if (effMode === "individual") {
        setSubagentChoice("__individual__");
      } else if (effMode === "subagent" && effSubId) {
        setSubagentChoice(effSubId);
      } else {
        setSubagentChoice("__unassigned__");
      }
      setRoadTax(String(tenure.road_tax || 0));
      setRunnerFee(String(tenure.runner_fee || 0));
      setComment(tenure.comment || "");
      setClientPreferenceNotes(tenure.client_preference_notes || tenure.notes || "");
    }
  }, [tenure]);

  if (!isOpen || !tenure) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanCustomer = customerName.trim();
    const rawVno = vehicleNo.trim().toUpperCase();
    const effectiveVno = rawVno || "N/A";
    if (!cleanCustomer) {
      toast("Customer Name is required.", "error");
      return;
    }
    if (effectiveVno === "N/A" && !chassisNo.trim() && !engineNo.trim()) {
      toast("Enter a Vehicle Plate, or provide a Chassis / Engine No. when marking N/A.", "error");
      return;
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

      await onSave(tenure.id, {
        customer_name: customerName.trim(),
        customer_ic_no: customerIcNo.trim() || undefined,
        vehicle_no: effectiveVno,
        chassis_no: chassisNo.trim() || undefined,
        engine_no: engineNo.trim() || undefined,
        car_brand: carBrand.trim() || undefined,
        car_model: carModel.trim() || undefined,
        engine_cc: engineCc.trim(),
        stage,
        business_type: businessType,
        road_tax: parseFloat(roadTax) || 0,
        runner_fee: parseFloat(runnerFee) || 0,
        comment: comment.trim(),
        client_preference_notes: clientPreferenceNotes.trim(),
      });
      toast("Deal details updated.", "success");
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Unknown error";
      console.error("Failed to update deal:", err);
      toast("Failed to update deal: " + msg, "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 overflow-y-auto">
      <div className="relative w-full max-w-2xl bg-white rounded-xl shadow-2xl border border-neutral-200 overflow-hidden my-8 animate-in fade-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-neutral-200 bg-neutral-50/80">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-black text-white">
              <Car size={18} weight="bold" />
            </div>
            <div>
              <h2 className="text-base font-bold text-neutral-900">
                Edit Deal &amp; Customer Information
              </h2>
              <p className="text-xs text-neutral-500 font-mono">
                {tenure.vehicle_no} · Expiry: {tenure.expiry_month}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-200/60 transition-colors"
          >
            <X size={18} weight="bold" />
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-6 space-y-5">
          {/* Customer Identity Section */}
          <div className="p-4 rounded-lg bg-blue-50/50 border border-blue-100 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold text-blue-900 uppercase tracking-wide">
              <User size={14} weight="bold" />
              <span>Customer Master Profile (Propagates Everywhere)</span>
            </div>
            <p className="text-[11px] text-blue-700 leading-relaxed">
              Modifying the Customer Name or Government IC propagates instantly across all policy tenures, marketing comparisons, and quotation drafts linked to this customer account.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <div>
                <label className="block text-xs font-semibold text-neutral-700 mb-1">
                  Customer / Policyholder Name *
                </label>
                <input
                  type="text"
                  required
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  placeholder="e.g. TAN JIN AUN"
                  className="w-full h-8 px-2.5 text-xs font-medium rounded border border-neutral-300 bg-white focus:border-black focus:ring-1 focus:ring-black outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-neutral-700 mb-1">
                  IC / Passport / BRN
                </label>
                <input
                  type="text"
                  value={customerIcNo}
                  onChange={(e) => setCustomerIcNo(e.target.value)}
                  placeholder="e.g. 821021085432"
                  className="w-full h-8 px-2.5 text-xs font-mono font-medium rounded border border-neutral-300 bg-white focus:border-black focus:ring-1 focus:ring-black outline-none"
                />
              </div>
            </div>
          </div>

          {/* Vehicle & Deal Attributes */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <div className="flex items-center justify-between gap-1 mb-1">
                <label className="block text-xs font-semibold text-neutral-700">
                  Vehicle Plate No
                </label>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setVehicleNo("N/A")}
                    className="rounded border border-neutral-300 bg-neutral-50 hover:bg-neutral-100 px-1.5 py-0.5 text-[10px] font-bold text-neutral-700 cursor-pointer"
                    title="Mark as unplated (N/A) and track by Chassis"
                  >
                    Set N/A
                  </button>
                  {onOpenAmendPlate && (
                    <button
                      type="button"
                      onClick={() => onOpenAmendPlate(tenure)}
                      className="text-[10px] font-bold text-indigo-700 hover:text-indigo-900 underline cursor-pointer"
                      title="Amend plate number anchored by Chassis No."
                    >
                      Amend Plate (by Chassis)
                    </button>
                  )}
                </div>
              </div>
              <input
                type="text"
                value={vehicleNo}
                onChange={(e) => setVehicleNo(e.target.value.toUpperCase())}
                placeholder="e.g. JYH8773 or N/A"
                className="w-full h-8 px-2.5 text-xs font-mono font-bold rounded border border-neutral-300 bg-white focus:border-black focus:ring-1 focus:ring-black outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Lifecycle Stage
              </label>
              <select
                value={stage}
                onChange={(e) => setStage(e.target.value)}
                className="w-full h-8 px-2 text-xs font-semibold rounded border border-neutral-300 bg-white focus:border-black outline-none cursor-pointer"
              >
                {STAGE_ORDER.map((st: string) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Business Type
              </label>
              <select
                value={businessType}
                onChange={(e) => setBusinessType(e.target.value)}
                className="w-full h-8 px-2 text-xs font-semibold rounded border border-neutral-300 bg-white focus:border-black outline-none cursor-pointer"
              >
                <option value="Renewal">Renewal</option>
                <option value="New Business">New Business</option>
              </select>
            </div>
          </div>

          {/* Vehicle Technical Specifications */}
          <div className="p-3.5 rounded-lg bg-neutral-50 border border-neutral-200 space-y-2.5">
            <span className="text-[11px] font-bold text-neutral-700 uppercase tracking-wide flex items-center gap-1.5">
              <Car size={13} weight="bold" />
              <span>Vehicle Specifications &amp; Identifiers</span>
            </span>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                  Chassis / VIN Number
                </label>
                <input
                  type="text"
                  value={chassisNo}
                  onChange={(e) => setChassisNo(e.target.value.toUpperCase())}
                  placeholder="e.g. PRBDB21B5KD..."
                  className="w-full h-8 px-2.5 text-xs font-mono font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none uppercase"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                  Engine Number
                </label>
                <input
                  type="text"
                  value={engineNo}
                  onChange={(e) => setEngineNo(e.target.value.toUpperCase())}
                  placeholder="e.g. 2NR-FE..."
                  className="w-full h-8 px-2.5 text-xs font-mono font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none uppercase"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                  Make &amp; Model
                </label>
                <input
                  type="text"
                  value={carModel}
                  onChange={(e) => setCarModel(e.target.value)}
                  placeholder="e.g. TOYOTA VIOS 1.5G"
                  className="w-full h-8 px-2.5 text-xs font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                  Engine Capacity (CC)
                </label>
                <input
                  type="text"
                  value={engineCc}
                  onChange={(e) => setEngineCc(e.target.value)}
                  placeholder="e.g. 1496"
                  className="w-full h-8 px-2.5 text-xs font-mono font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none"
                />
              </div>
            </div>
          </div>

          {/* Subagent & Cost Details */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Subagent Assignment
              </label>
              <select
                value={subagentChoice}
                onChange={(e) => setSubagentChoice(e.target.value)}
                className="w-full h-8 px-2 text-xs font-semibold rounded border border-neutral-300 bg-white focus:border-black outline-none cursor-pointer"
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
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Road Tax (RM)
              </label>
              <input
                type="number"
                step="0.01"
                value={roadTax}
                onChange={(e) => setRoadTax(e.target.value)}
                className="w-full h-8 px-2.5 text-xs font-mono font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Runner Fee (RM)
              </label>
              <input
                type="number"
                step="0.01"
                value={runnerFee}
                onChange={(e) => setRunnerFee(e.target.value)}
                className="w-full h-8 px-2.5 text-xs font-mono font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none"
              />
            </div>
          </div>

          {/* Operational Comment & Habitual Pattern Notes */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Operational Comment
              </label>
              <input
                type="text"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="e.g. Sent via WhatsApp, awaiting client decision"
                className="w-full h-8 px-2.5 text-xs font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-neutral-700 mb-1">
                Habitual / Preference Notes
              </label>
              <input
                type="text"
                value={clientPreferenceNotes}
                onChange={(e) => setClientPreferenceNotes(e.target.value)}
                placeholder="e.g. Needs windscreen RM1,700 and flood cover"
                className="w-full h-8 px-2.5 text-xs font-medium rounded border border-neutral-300 bg-white focus:border-black outline-none"
              />
            </div>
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
