"use client";

import { useEffect, useState } from "react";
import { FloppyDisk, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  INTAKE_ROLE_LABELS,
  type IntakeDocRole,
  type IntakeItemEditPayload,
  type IntakeItemRecord,
} from "./types";

interface IntakeItemEditModalProps {
  item: IntakeItemRecord | null;
  saving: boolean;
  onClose: () => void;
  onSave: (itemId: string, payload: IntakeItemEditPayload) => Promise<void>;
}

const EDITABLE_ROLES: IntakeDocRole[] = [
  "active_existing_policy",
  "renewal_quote",
  "issued_renewal_policy",
  "past_policy",
  "endorsement",
];

const CLASS_OPTIONS = [
  { value: "", label: "Select class…" },
  { value: "fire", label: "Fire / Property" },
  { value: "burglary", label: "Burglary & Theft" },
  { value: "money", label: "Money" },
  { value: "public_liability", label: "Public Liability" },
  { value: "workmen_comp", label: "Workmen's Compensation" },
  { value: "fidelity_guarantee", label: "Fidelity Guarantee" },
  { value: "plate_glass", label: "Plate Glass" },
  { value: "all_risks", label: "All Risks" },
  { value: "engineering", label: "Engineering" },
];

export function IntakeItemEditModal({ item, saving, onClose, onSave }: IntakeItemEditModalProps) {
  const [insuredName, setInsuredName] = useState("");
  const [policyNo, setPolicyNo] = useState("");
  const [insurerName, setInsurerName] = useState("");
  const [classSlug, setClassSlug] = useState("");
  const [periodFrom, setPeriodFrom] = useState("");
  const [periodTo, setPeriodTo] = useState("");
  const [docRole, setDocRole] = useState<IntakeDocRole>("active_existing_policy");
  const [targetSlot, setTargetSlot] = useState("existing_policy");
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!item) return;
    setInsuredName(item.detected_insured_name || "");
    setPolicyNo(item.detected_policy_no || "");
    setInsurerName(item.detected_insurer_name || "");
    setClassSlug(item.detected_class_slug || "");
    setPeriodFrom(item.detected_period_from || "");
    setPeriodTo(item.detected_period_to || "");
    setDocRole(EDITABLE_ROLES.includes(item.detected_doc_role) ? item.detected_doc_role : "active_existing_policy");
    setTargetSlot(item.target_slot || "existing_policy");
    setFormError(null);
  }, [item]);

  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [item, onClose]);

  if (!item) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!item) return;
    if (periodFrom && periodTo && periodTo < periodFrom) {
      setFormError("Policy end date must be on or after the start date.");
      return;
    }
    setFormError(null);
    await onSave(item.id, {
      detected_insured_name: insuredName.trim() || null,
      detected_policy_no: policyNo.trim() || null,
      detected_insurer_name: insurerName.trim() || null,
      detected_class_slug: classSlug || null,
      detected_period_from: periodFrom || null,
      detected_period_to: periodTo || null,
      detected_doc_role: docRole,
      target_slot: docRole === "past_policy" ? "existing_policy" : targetSlot,
    });
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={`Edit details for ${item.original_filename}`}
      onClick={onClose}
    >
      <form
        onSubmit={(e) => void handleSubmit(e)}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg overflow-hidden rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white shadow-2xl"
      >
        <div className="flex items-center justify-between gap-2 border-b border-[#d8dae0] bg-[#f8f9fb] px-4 py-3">
          <div className="min-w-0">
            <h2 className="text-[14.5px] font-bold text-[#111318]">Edit Policy Details &amp; Tenure</h2>
            <p className="truncate text-[11px] text-[#64748b]" title={item.original_filename}>
              {item.original_filename}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close editor"
            className="rounded-[4px] p-1 text-[#64748b] hover:bg-[#e2e4ea] hover:text-[#111318] cursor-pointer"
          >
            <X size={15} weight="bold" />
          </button>
        </div>

        <div className="p-4 space-y-3 text-[12px]">
          {formError && (
            <div className="rounded-[4px] border border-[#ed1c24]/40 bg-[var(--rl-red-light)] px-3 py-2 font-semibold text-[#ed1c24]">
              {formError}
            </div>
          )}

          <div className="space-y-1">
            <label htmlFor="edit-insured" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
              Client / Insured Name
            </label>
            <Input id="edit-insured" value={insuredName} onChange={(e) => setInsuredName(e.target.value)} className="h-9" />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="edit-policy-no" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
                Policy / Quote No.
              </label>
              <Input id="edit-policy-no" value={policyNo} onChange={(e) => setPolicyNo(e.target.value)} className="h-9 font-mono" />
            </div>
            <div className="space-y-1">
              <label htmlFor="edit-class" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
                Insurance Class
              </label>
              <select
                id="edit-class"
                value={classSlug}
                onChange={(e) => setClassSlug(e.target.value)}
                className="h-9 w-full rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white px-2.5 text-[12.5px] text-[#111318]"
              >
                {CLASS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="space-y-1">
            <label htmlFor="edit-insurer" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
              Insurer
            </label>
            <Input id="edit-insurer" value={insurerName} onChange={(e) => setInsurerName(e.target.value)} className="h-9" />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="edit-from" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
                Tenure Start Date
              </label>
              <Input id="edit-from" type="date" value={periodFrom} onChange={(e) => setPeriodFrom(e.target.value)} className="h-9 font-mono" />
            </div>
            <div className="space-y-1">
              <label htmlFor="edit-to" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
                Tenure End Date
              </label>
              <Input id="edit-to" type="date" value={periodTo} onChange={(e) => setPeriodTo(e.target.value)} className="h-9 font-mono" />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="edit-role" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
                Document Type &amp; Destination
              </label>
              <select
                id="edit-role"
                value={docRole}
                onChange={(e) => setDocRole(e.target.value as IntakeDocRole)}
                className="h-9 w-full rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white px-2.5 text-[12.5px] text-[#111318]"
              >
                {EDITABLE_ROLES.map((r) => (
                  <option key={r} value={r}>{INTAKE_ROLE_LABELS[r]}</option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label htmlFor="edit-slot" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
                Policy Column
              </label>
              <select
                id="edit-slot"
                value={docRole === "past_policy" ? "existing_policy" : targetSlot}
                disabled={docRole === "past_policy"}
                onChange={(e) => setTargetSlot(e.target.value)}
                className="h-9 w-full rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white px-2.5 text-[12.5px] text-[#111318] disabled:bg-[#f4f5f7] disabled:text-[#64748b]"
              >
                <option value="existing_policy">01 Master (Existing Policy)</option>
                <option value="renewal_quotation">02 Quote (Renewal Quotation)</option>
                <option value="renewal_policy">03 Renewal (Issued Policy)</option>
              </select>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-[#d8dae0] bg-[#f8f9fb] px-4 py-3">
          <Button type="button" variant="secondary" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="sm" loading={saving} icon={<FloppyDisk size={13} weight="bold" />}>
            Save Details
          </Button>
        </div>
      </form>
    </div>
  );
}
