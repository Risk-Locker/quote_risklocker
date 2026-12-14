"use client";

import React, { useEffect, useState } from "react";
import { Plus, UserCircle, WarningCircle, X } from "@phosphor-icons/react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import type {
  CompanyFleetItem,
  SubagentItem,
  SubagentMode,
  UnlinkedCommercialVehicle,
} from "@/components/subagents/types";

export interface ClientDossierItem {
  client_id: string;
  customer_account_id?: string | null;
  name: string;
  client_type: "individual" | "corporate";
  id_number?: string | null;
  phone?: string | null;
  email?: string | null;
  active_vehicles_count: number;
  total_policies: number;
  coverage_preference_notes?: string | null;
  latest_tenure_id?: string | null;
  latest_expiry_month?: string | null;
  subagent_mode?: SubagentMode;
  subagent_id?: string | null;
  subagent_name?: string | null;
  subagent_whatsapp?: string | null;
}

interface MergeCompaniesPreview {
  dry_run: boolean;
  keeper_id: string;
  duplicate_id: string;
  keeper_name: string;
  duplicate_name: string;
  vehicles_to_move: number;
  tenures_to_move: number;
  sessions_to_move: number;
  findings_to_move: number;
  resulting_name: string;
  resulting_new_brn: string | null;
  resulting_old_brn: string | null;
  warning_distinct_companies: boolean;
}

/* -------------------------------------------------------------------------- */
/* 1. Edit Customer Account Modal                                             */
/* -------------------------------------------------------------------------- */
export function EditCustomerModal({
  client,
  onClose,
  onSaved,
}: {
  client: ClientDossierItem | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const { toast } = useToast();
  const [formData, setFormData] = useState({
    canonical_name: "",
    id_number: "",
    phone: "",
    email: "",
    notes: "",
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (client) {
      setFormData({
        canonical_name: client.name || "",
        id_number: client.id_number || "",
        phone: client.phone || "",
        email: client.email || "",
        notes: client.coverage_preference_notes || "",
      });
    }
  }, [client]);

  if (!client) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formData.canonical_name.trim()) return;
    const accountId = client.customer_account_id || client.client_id;
    setSaving(true);
    try {
      await api(`/insights/customers/${accountId}`, {
        method: "PATCH",
        body: JSON.stringify(formData),
      });
      toast(`Updated customer ${formData.canonical_name}`, "success");
      onClose();
      await onSaved();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to update client account.", "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 overflow-y-auto">
      <div className="relative w-full max-w-lg bg-white rounded-xl shadow-2xl border border-[#e5e5ea] overflow-hidden my-8">
        <div className="flex items-center justify-between px-6 py-4 border-b border-[#e5e5ea] bg-[#fafafa]">
          <div className="flex items-center gap-2">
            <div className="p-2 rounded-lg bg-[#1b1717] text-white">
              <UserCircle size={18} weight="bold" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[#1b1717]">Edit Customer Profile</h2>
              <p className="text-xs text-[#6e6e73]">
                Propagates across all tenures, quotations, and ledger records
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-200/60 transition-colors cursor-pointer"
          >
            <X size={18} weight="bold" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div className="p-3 rounded-lg bg-blue-50/60 border border-blue-100 text-xs text-blue-900 leading-relaxed">
            <strong>Master Customer Record:</strong> Updating this name or IC synchronizes across all policy tenures, comparison matrices, and quotations for this customer.
          </div>

          <div>
            <label className="text-xs font-bold text-[#1b1717] block mb-1">
              Customer / Client Full Name *
            </label>
            <input
              type="text"
              required
              value={formData.canonical_name}
              onChange={(e) => setFormData({ ...formData, canonical_name: e.target.value })}
              placeholder="e.g. TAN JIN AUN"
              className="w-full rounded-lg border border-[#e5e5ea] px-3 py-2 text-xs focus:ring-1 focus:ring-[#1b1717] focus:outline-none"
            />
          </div>

          <div>
            <label className="text-xs font-bold text-[#1b1717] block mb-1">
              Government ID / IC / Passport / BRN
            </label>
            <input
              type="text"
              value={formData.id_number}
              onChange={(e) => setFormData({ ...formData, id_number: e.target.value })}
              placeholder="e.g. 821021085432"
              className="w-full font-mono rounded-lg border border-[#e5e5ea] px-3 py-2 text-xs focus:ring-1 focus:ring-[#1b1717] focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-bold text-[#1b1717] block mb-1">Phone Number</label>
              <input
                type="text"
                value={formData.phone}
                onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                placeholder="e.g. +60123456789"
                className="w-full rounded-lg border border-[#e5e5ea] px-3 py-2 text-xs focus:ring-1 focus:ring-[#1b1717] focus:outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-bold text-[#1b1717] block mb-1">Email Address</label>
              <input
                type="email"
                value={formData.email}
                onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                placeholder="e.g. client@example.com"
                className="w-full rounded-lg border border-[#e5e5ea] px-3 py-2 text-xs focus:ring-1 focus:ring-[#1b1717] focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-bold text-[#1b1717] block mb-1">
              Notes / Habitual Preferences
            </label>
            <textarea
              rows={2}
              value={formData.notes}
              onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
              placeholder="e.g. Always requests windscreen RM1,700 and flood cover"
              className="w-full rounded-lg border border-[#e5e5ea] px-3 py-2 text-xs focus:ring-1 focus:ring-[#1b1717] focus:outline-none"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#e5e5ea]">
            <Button type="button" variant="secondary" size="sm" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={saving}
              className="bg-[#1b1717] hover:bg-black text-white text-xs font-semibold px-5"
            >
              {saving ? "Saving..." : "Save & Propagate"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* 2. Add Corporate Company Modal                                             */
/* -------------------------------------------------------------------------- */
export function AddCompanyModal({
  open,
  onOpenChange,
  subagents,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  subagents: SubagentItem[];
  onCreated: (createdId: string) => Promise<void>;
}) {
  const { toast } = useToast();
  const [companyForm, setCompanyForm] = useState({
    name: "",
    id_number: "",
    phone: "",
    email: "",
    address: "",
    subagent_mode: "corporate" as SubagentMode,
    subagent_id: "",
  });
  const [creating, setCreating] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyForm.name.trim()) {
      toast("Company name is required", "error");
      return;
    }
    if (companyForm.subagent_mode === "subagent" && !companyForm.subagent_id) {
      toast("Select a subagent or switch channel mode", "error");
      return;
    }
    setCreating(true);
    try {
      const created = await api<{ id: string; name: string }>("/subagents/companies", {
        method: "POST",
        body: JSON.stringify({
          name: companyForm.name.trim(),
          id_number: companyForm.id_number.trim() || null,
          phone: companyForm.phone.trim() || null,
          email: companyForm.email.trim() || null,
          address: companyForm.address.trim() || null,
          subagent_mode: companyForm.subagent_mode,
          subagent_id: companyForm.subagent_mode === "subagent" ? companyForm.subagent_id : null,
        }),
      });
      toast(`Created company ${created.name}`, "success");
      onOpenChange(false);
      setCompanyForm({
        name: "",
        id_number: "",
        phone: "",
        email: "",
        address: "",
        subagent_mode: "corporate",
        subagent_id: "",
      });
      await onCreated(created.id);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to create company", "error");
    } finally {
      setCreating(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add Corporate Account"
      description="Register a business account so fleet vehicles share its default channel or Subagent."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-3 mt-3 text-xs">
        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
            Company Name *
          </label>
          <input
            type="text"
            required
            value={companyForm.name}
            onChange={(e) => setCompanyForm((p) => ({ ...p, name: e.target.value }))}
            placeholder="e.g. ABC Logistics Sdn Bhd"
            className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
          />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
              BRN / Registration No. (Optional)
            </label>
            <input
              type="text"
              value={companyForm.id_number}
              onChange={(e) => setCompanyForm((p) => ({ ...p, id_number: e.target.value }))}
              placeholder="e.g. 201901012345"
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
              Phone (Optional)
            </label>
            <input
              type="text"
              value={companyForm.phone}
              onChange={(e) => setCompanyForm((p) => ({ ...p, phone: e.target.value }))}
              placeholder="Company contact number"
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            />
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
              Channel / Subagent Mode
            </label>
            <select
              value={companyForm.subagent_mode}
              onChange={(e) =>
                setCompanyForm((p) => ({
                  ...p,
                  subagent_mode: e.target.value as SubagentMode,
                }))
              }
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            >
              <option value="corporate">Corporate (Direct)</option>
              <option value="subagent">Assign Stored Subagent</option>
              <option value="individual">Individual (Direct)</option>
              <option value="unassigned">Unassigned (assign later)</option>
            </select>
          </div>
          {companyForm.subagent_mode === "subagent" && (
            <div>
              <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                Select Subagent *
              </label>
              <select
                value={companyForm.subagent_id}
                onChange={(e) => setCompanyForm((p) => ({ ...p, subagent_id: e.target.value }))}
                className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
              >
                <option value="">-- Choose Subagent --</option>
                {subagents.map((sa) => (
                  <option key={sa.id} value={sa.id}>
                    {sa.name} {sa.whatsapp_number ? `(${sa.whatsapp_number})` : ""}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#e5e5ea]">
          <Button type="button" variant="secondary" size="sm" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={creating}>
            {creating ? "Creating..." : "Create Company"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/* -------------------------------------------------------------------------- */
/* 3. Merge Duplicate Companies Modal                                         */
/* -------------------------------------------------------------------------- */
export function MergeCompaniesModal({
  open,
  onOpenChange,
  companies,
  onMerged,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  companies: CompanyFleetItem[];
  onMerged: () => Promise<void>;
}) {
  const { toast } = useToast();
  const [keeperId, setKeeperId] = useState("");
  const [dupId, setDupId] = useState("");
  const [preview, setPreview] = useState<MergeCompaniesPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [merging, setMerging] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !keeperId || !dupId || keeperId === dupId) {
      setPreview(null);
      setErrorMsg(
        open && keeperId && dupId && keeperId === dupId
          ? "Primary company and duplicate company must be different."
          : null
      );
      return;
    }
    let cancelled = false;
    setPreviewLoading(true);
    setErrorMsg(null);
    void api<MergeCompaniesPreview>("/subagents/companies/merge", {
      method: "POST",
      body: JSON.stringify({ keeper_id: keeperId, duplicate_id: dupId, dry_run: true }),
    })
      .then((res) => {
        if (!cancelled) setPreview(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setPreview(null);
          setErrorMsg(err instanceof Error ? err.message : "Failed to preview merge");
        }
      })
      .finally(() => {
        if (!cancelled) setPreviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, keeperId, dupId]);

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!keeperId || !dupId || keeperId === dupId) return;
    setMerging(true);
    setErrorMsg(null);
    try {
      const res = await api<MergeCompaniesPreview & { merged?: boolean }>("/subagents/companies/merge", {
        method: "POST",
        body: JSON.stringify({ keeper_id: keeperId, duplicate_id: dupId, dry_run: false }),
      });
      toast(`Merged duplicate into ${res.resulting_name}`, "success");
      onOpenChange(false);
      setKeeperId("");
      setDupId("");
      setPreview(null);
      await onMerged();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to merge company accounts";
      setErrorMsg(msg);
      toast(msg, "error");
    } finally {
      setMerging(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) {
          setErrorMsg(null);
          setPreview(null);
        }
      }}
      title="Merge Duplicate Company Accounts"
      description="Combine duplicate company accounts by moving all vehicles, ledgers, sessions, and verification history onto one primary company account."
      maxWidth="md"
    >
      <form onSubmit={handleConfirm} className="space-y-3 mt-3 text-xs">
        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
            Keep Primary Company *
          </label>
          <select
            required
            value={keeperId}
            onChange={(e) => setKeeperId(e.target.value)}
            className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
          >
            <option value="">-- Select Primary Company to Keep --</option>
            {companies.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} {c.id_number ? `(${c.id_number})` : ""} · {c.vehicles_count} veh
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
            Merge &amp; Remove Duplicate Company *
          </label>
          <select
            required
            value={dupId}
            onChange={(e) => setDupId(e.target.value)}
            className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
          >
            <option value="">-- Select Duplicate Company to Remove --</option>
            {companies
              .filter((c) => c.id !== keeperId)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} {c.id_number ? `(${c.id_number})` : ""} · {c.vehicles_count} veh
                </option>
              ))}
          </select>
        </div>

        {previewLoading && (
          <div className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-neutral-50 px-3 py-2 text-neutral-600">
            Checking vehicles, ledgers, and BRN compatibility...
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="rounded-[var(--rl-radius-sm)] border border-red-300 bg-red-50 px-3 py-2 text-red-900 font-medium"
          >
            {errorMsg}
          </div>
        )}

        {preview && (
          <div className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#fafafa] p-3 space-y-2">
            {preview.warning_distinct_companies && (
              <div className="flex items-start gap-2 rounded border border-amber-300 bg-amber-50 p-2 text-amber-950 font-semibold">
                <WarningCircle size={16} weight="bold" className="shrink-0 mt-0.5 text-amber-700" />
                <span>
                  Warning: These names look distinct (&ldquo;{preview.keeper_name}&rdquo; vs &ldquo;{preview.duplicate_name}&rdquo;). Only merge if they are genuinely the same legal entity.
                </span>
              </div>
            )}
            <div className="grid grid-cols-2 gap-2 text-[11px]">
              <div>
                <span className="text-[#6e6e73] block">Resulting Name:</span>
                <span className="font-bold text-[#1b1717]">{preview.resulting_name}</span>
              </div>
              <div>
                <span className="text-[#6e6e73] block">Resulting BRNs:</span>
                <span className="font-mono font-semibold text-[#1b1717]">
                  New: {preview.resulting_new_brn || "—"} | Old: {preview.resulting_old_brn || "—"}
                </span>
              </div>
            </div>
            <div className="text-[11px] text-neutral-700 pt-1 border-t border-[#e5e5ea]">
              Will re-link <strong>{preview.vehicles_to_move}</strong> vehicle(s),{" "}
              <strong>{preview.tenures_to_move}</strong> ledger(s),{" "}
              <strong>{preview.sessions_to_move}</strong> session(s), and{" "}
              <strong>{preview.findings_to_move}</strong> verification record(s).
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#e5e5ea]">
          <Button type="button" variant="secondary" size="sm" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            type="submit"
            size="sm"
            disabled={merging || previewLoading || !preview}
          >
            {merging ? "Merging..." : "Confirm Merge"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/* -------------------------------------------------------------------------- */
/* 4. Link Commercial Vehicle Modal                                           */
/* -------------------------------------------------------------------------- */
export function LinkCommercialVehicleModal({
  target,
  companies,
  onClose,
  onRequestNewCompany,
  onLinked,
}: {
  target: UnlinkedCommercialVehicle | null;
  companies: CompanyFleetItem[];
  onClose: () => void;
  onRequestNewCompany: () => void;
  onLinked: () => Promise<void>;
}) {
  const { toast } = useToast();
  const [linkCompanyId, setLinkCompanyId] = useState("");
  const [inheritCompanySubagent, setInheritCompanySubagent] = useState(true);
  const [linking, setLinking] = useState(false);

  useEffect(() => {
    if (target) {
      setLinkCompanyId(companies[0]?.id || "");
      setInheritCompanySubagent(true);
    }
  }, [target, companies]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!target || !linkCompanyId) return;
    setLinking(true);
    try {
      const res = await api<{ ok: boolean; company_name: string }>(
        `/subagents/companies/vehicles/${target.id}/assign-company`,
        {
          method: "PATCH",
          body: JSON.stringify({
            customer_id: linkCompanyId,
            inherit_company_subagent: inheritCompanySubagent,
          }),
        }
      );
      toast(`Linked ${target.vehicle_no} under ${res.company_name}`, "success");
      onClose();
      await onLinked();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to assign vehicle to company", "error");
    } finally {
      setLinking(false);
    }
  };

  return (
    <Dialog
      open={Boolean(target)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={target ? `Assign ${target.vehicle_no} to Company` : "Assign Commercial Vehicle"}
      description="Group this commercial vehicle under a corporate company account."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-3 mt-3 text-xs">
        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
            Target Company *
          </label>
          <div className="flex items-center gap-2">
            <select
              required
              value={linkCompanyId}
              onChange={(e) => setLinkCompanyId(e.target.value)}
              className="flex-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            >
              <option value="">-- Select Company --</option>
              {companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.vehicles_count} vehicles)
                </option>
              ))}
            </select>
            <Button type="button" size="sm" variant="secondary" onClick={onRequestNewCompany}>
              <Plus size={13} />
              New
            </Button>
          </div>
        </div>

        <label className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#fafafa] px-3 py-2 cursor-pointer">
          <input
            type="checkbox"
            checked={inheritCompanySubagent}
            onChange={(e) => setInheritCompanySubagent(e.target.checked)}
            className="rounded border-neutral-300"
          />
          <span className="font-semibold text-[#1b1717]">
            Inherit company&apos;s channel/subagent onto this vehicle &amp; open terms
          </span>
        </label>

        <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#e5e5ea]">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={linking || !linkCompanyId}>
            {linking ? "Linking..." : "Assign to Company"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/* -------------------------------------------------------------------------- */
/* 5. Add / Edit Subagent Modal & Delete Subagent Dialog                      */
/* -------------------------------------------------------------------------- */
export function SubagentFormModal({
  open,
  onOpenChange,
  editing,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editing: SubagentItem | null;
  onSaved: () => Promise<void>;
}) {
  const { toast } = useToast();
  const [formData, setFormData] = useState({
    name: "",
    whatsapp_number: "",
    phone: "",
    email: "",
    agency_group: "",
    commission_rate: "0",
    notes: "",
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      if (editing) {
        setFormData({
          name: editing.name || "",
          whatsapp_number: editing.whatsapp_number || "",
          phone: editing.phone || "",
          email: editing.email || "",
          agency_group: editing.agency_group || "",
          commission_rate: String(editing.commission_rate ?? 0),
          notes: editing.notes || "",
        });
      } else {
        setFormData({
          name: "",
          whatsapp_number: "",
          phone: "",
          email: "",
          agency_group: "",
          commission_rate: "0",
          notes: "",
        });
      }
    }
  }, [open, editing]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formData.name.trim()) {
      toast("Subagent name is required", "error");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        name: formData.name.trim(),
        whatsapp_number: formData.whatsapp_number.trim() || null,
        phone: formData.phone.trim() || null,
        email: formData.email.trim() || null,
        agency_group: formData.agency_group.trim() || null,
        commission_rate: Number.parseFloat(formData.commission_rate || "0") || 0,
        notes: formData.notes.trim() || null,
      };
      if (editing) {
        await api(`/subagents/${editing.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        toast(`Updated ${payload.name}`, "success");
      } else {
        await api("/subagents", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        toast(`Added subagent ${payload.name}`, "success");
      }
      onOpenChange(false);
      await onSaved();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save subagent", "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? `Edit Subagent — ${editing.name}` : "Add Subagent"}
      description="Name and WhatsApp number are the main details. Other fields are optional."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-3 mt-3 text-xs">
        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
            Subagent Name *
          </label>
          <input
            type="text"
            required
            value={formData.name}
            onChange={(e) => setFormData((p) => ({ ...p, name: e.target.value }))}
            placeholder="e.g. Ali / Kelvin Motors"
            className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
          />
        </div>
        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
            WhatsApp Number
          </label>
          <input
            type="text"
            value={formData.whatsapp_number}
            onChange={(e) => setFormData((p) => ({ ...p, whatsapp_number: e.target.value }))}
            placeholder="e.g. 60123456789"
            className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
          />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">Phone</label>
            <input
              type="text"
              value={formData.phone}
              onChange={(e) => setFormData((p) => ({ ...p, phone: e.target.value }))}
              placeholder="Optional"
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">Email</label>
            <input
              type="email"
              value={formData.email}
              onChange={(e) => setFormData((p) => ({ ...p, email: e.target.value }))}
              placeholder="name@example.com"
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            />
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">Agency / Group</label>
            <input
              type="text"
              value={formData.agency_group}
              onChange={(e) => setFormData((p) => ({ ...p, agency_group: e.target.value }))}
              placeholder="Agency or team"
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">Commission %</label>
            <input
              type="number"
              min="0"
              max="100"
              step="0.5"
              value={formData.commission_rate}
              onChange={(e) => setFormData((p) => ({ ...p, commission_rate: e.target.value }))}
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
            />
          </div>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-neutral-600 mb-1">Notes</label>
          <textarea
            rows={2}
            value={formData.notes}
            onChange={(e) => setFormData((p) => ({ ...p, notes: e.target.value }))}
            placeholder="Optional internal notes..."
            className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-xs"
          />
        </div>
        <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#e5e5ea]">
          <Button type="button" variant="secondary" size="sm" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={saving}>
            {saving ? "Saving..." : editing ? "Save Changes" : "Create Subagent"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function DeleteSubagentDialog({
  target,
  onClose,
  onDeleted,
}: {
  target: SubagentItem | null;
  onClose: () => void;
  onDeleted: () => Promise<void>;
}) {
  const { toast } = useToast();
  const [deleting, setDeleting] = useState(false);

  const handleConfirmDelete = async () => {
    if (!target) return;
    setDeleting(true);
    try {
      const res = await api<{ ok: boolean; unlinked_open_tenures: number }>(
        `/subagents/${target.id}`,
        { method: "DELETE" }
      );
      toast(
        `Removed ${target.name} (${res.unlinked_open_tenures} open policy term(s) returned to Unassigned)`,
        "success"
      );
      onClose();
      await onDeleted();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to remove subagent", "error");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Dialog
      open={Boolean(target)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={target ? `Remove "${target.name}"?` : "Remove Subagent"}
      description="Closed historical records keep their saved name snapshot. Any open companies, vehicles, or active policy terms return to Unassigned."
      confirmLabel={deleting ? "Removing..." : "Remove Subagent"}
      confirmVariant="danger"
      loading={deleting}
      onConfirm={() => void handleConfirmDelete()}
      maxWidth="sm"
    >
      {target && (
        <div className="rounded-[var(--rl-radius-sm)] bg-rose-50 border border-rose-200 p-3 text-xs text-rose-900 space-y-1">
          <div>Assigned companies: <strong>{target.companies_count ?? 0}</strong></div>
          <div>Assigned vehicles: <strong>{target.vehicles_count ?? 0}</strong></div>
          <div>Policy terms: <strong>{target.tenures_count ?? 0}</strong></div>
        </div>
      )}
    </Dialog>
  );
}
