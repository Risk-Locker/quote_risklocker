"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Buildings,
  Check,
  MagnifyingGlass,
  Plus,
  User,
  UserCheck,
  WarningCircle,
  WhatsappLogo,
} from "@phosphor-icons/react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import type { SubagentAssignmentState, SubagentItem, SubagentMode } from "./types";

export interface SubagentAssignTarget {
  /** Provide tenureId for ledger/comparison/workspace/sessions, or companyId for company-wide assignment on /companies or /client-records */
  tenureId?: string | null;
  companyId?: string | null;
  vehicleNo?: string | null;
  customerName?: string | null;
  isBusinessAccount?: boolean;
  companyName?: string | null;
  companyVehiclesCount?: number;
  currentMode?: SubagentMode;
  currentSubagentId?: string | null;
  currentScope?: string | null;
}

export interface SubagentAssignDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  target: SubagentAssignTarget | null;
  subagents: SubagentItem[];
  onSubagentsChanged?: () => void | Promise<unknown>;
  onAssigned?: (result: {
    mode: SubagentMode;
    subagent_id: string | null;
    subagent_name: string | null;
    whatsapp_number: string | null;
    subagent?: SubagentAssignmentState;
  }) => void | Promise<void>;
  /** Non-null when triggered by the Quotation Workspace gate on an unassigned car */
  gateMessage?: string | null;
}

export function SubagentAssignDialog({
  open,
  onOpenChange,
  target,
  subagents,
  onSubagentsChanged,
  onAssigned,
  gateMessage = null,
}: SubagentAssignDialogProps) {
  const { toast } = useToast();
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const [search, setSearch] = useState("");
  const [scope, setScope] = useState<"company" | "tenure" | "vehicle">("vehicle");
  const [creatingMode, setCreatingMode] = useState(false);
  const [newName, setNewName] = useState("");
  const [newWhatsapp, setNewWhatsapp] = useState("");
  const [showExtraFields, setShowExtraFields] = useState(false);
  const [newPhone, setNewPhone] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newGroup, setNewGroup] = useState("");
  const [newNotes, setNewNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const isCompanyOnlyTarget = Boolean(target?.companyId && !target?.tenureId);
  const isBusiness = Boolean(target?.isBusinessAccount || isCompanyOnlyTarget);

  useEffect(() => {
    if (open) {
      setSearch("");
      setCreatingMode(false);
      setNewName("");
      setNewWhatsapp("");
      setShowExtraFields(false);
      setNewPhone("");
      setNewEmail("");
      setNewGroup("");
      setNewNotes("");
      setErrorMsg(null);
      setScope(isBusiness ? "company" : "vehicle");
      const timer = setTimeout(() => {
        searchInputRef.current?.focus();
      }, 40);
      return () => clearTimeout(timer);
    }
  }, [open, isBusiness]);

  const filteredSubagents = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return subagents;
    return subagents.filter((s) =>
      [s.name, s.whatsapp_number, s.phone, s.agency_group, s.email]
        .filter(Boolean)
        .some((val) => String(val).toLowerCase().includes(q))
    );
  }, [subagents, search]);

  const commitAssignment = async (mode: SubagentMode, subagentId: string | null) => {
    if (!target) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      if (isCompanyOnlyTarget && target.companyId) {
        const res = await api<{
          ok: boolean;
          mode: SubagentMode;
          subagent_id: string | null;
          subagent_name: string | null;
          whatsapp_number: string | null;
          updated_vehicles_count: number;
        }>(`/subagents/companies/${target.companyId}/subagent`, {
          method: "PATCH",
          body: JSON.stringify({ mode, subagent_id: subagentId }),
        });
        toast(
          mode === "subagent"
            ? `Assigned ${res.subagent_name} to ${target.companyName || "company"} (${res.updated_vehicles_count} vehicle(s))`
            : mode === "corporate"
              ? `Updated ${target.companyName || "company"} to Corporate (Direct)`
              : `Updated ${target.companyName || "company"} to ${mode === "individual" ? "Individual (Direct)" : "Unassigned"}`,
          "success"
        );
        onOpenChange(false);
        if (onAssigned) {
          await onAssigned({
            mode: res.mode,
            subagent_id: res.subagent_id,
            subagent_name: res.subagent_name,
            whatsapp_number: res.whatsapp_number,
          });
        }
      } else if (target.tenureId) {
        const effectiveScope = isBusiness ? scope : "vehicle";
        const res = await api<{
          ok: boolean;
          updated_tenures_count: number;
          updated_vehicles_count: number;
          subagent: SubagentAssignmentState;
        }>(`/tenures/${target.tenureId}/subagent`, {
          method: "PATCH",
          body: JSON.stringify({
            mode,
            subagent_id: subagentId,
            scope: effectiveScope,
          }),
        });
        const sa = res.subagent;
        toast(
          sa.mode === "subagent"
            ? `Assigned ${sa.subagent_name}${effectiveScope === "company" ? ` across ${target.companyName || "company"}` : ""}`
            : sa.mode === "corporate"
              ? `Marked as Corporate (Direct)${effectiveScope === "company" ? ` across ${target.companyName || "company"}` : ""}`
              : sa.mode === "individual"
                ? "Marked as Individual (Direct)"
                : "Cleared channel / subagent assignment",
          "success"
        );
        onOpenChange(false);
        if (onAssigned) {
          await onAssigned({
            mode: sa.mode,
            subagent_id: sa.subagent_id,
            subagent_name: sa.subagent_name,
            whatsapp_number: sa.whatsapp_number || null,
            subagent: sa,
          });
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save subagent assignment";
      setErrorMsg(msg);
      toast(msg, "error");
    } finally {
      setSaving(false);
    }
  };

  const handleCreateAndAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newName.trim();
    if (!trimmed) {
      setErrorMsg("Please enter a Subagent name.");
      return;
    }
    setSaving(true);
    setErrorMsg(null);
    try {
      const created = await api<SubagentItem>("/subagents", {
        method: "POST",
        body: JSON.stringify({
          name: trimmed,
          whatsapp_number: newWhatsapp.trim() || null,
          phone: newPhone.trim() || null,
          email: newEmail.trim() || null,
          agency_group: newGroup.trim() || null,
          notes: newNotes.trim() || null,
        }),
      });
      if (onSubagentsChanged) {
        await onSubagentsChanged();
      }
      await commitAssignment("subagent", created.id);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to create subagent";
      setErrorMsg(msg);
      toast(msg, "error");
      setSaving(false);
    }
  };

  if (!target) return null;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!saving) onOpenChange(next);
      }}
      title="Assign Channel & Subagent"
      description={
        [target.vehicleNo, target.customerName || target.companyName]
          .filter(Boolean)
          .join(" · ") || "Choose Corporate (Direct), Individual (Direct), or assign a Subagent."
      }
      maxWidth="md"
    >
      <div className="space-y-3.5 text-xs">
        {gateMessage && (
          <div className="rounded-[var(--rl-radius-sm)] border border-amber-300 bg-amber-50 px-3 py-2.5 text-amber-950 flex items-start gap-2">
            <WarningCircle size={16} weight="fill" className="text-amber-600 shrink-0 mt-0.5" />
            <span className="font-medium leading-snug">{gateMessage}</span>
          </div>
        )}

        {isBusiness && (
          <div className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] p-2.5 space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold text-[#1b1717]">
              <Buildings size={14} weight="bold" className="text-neutral-700 shrink-0" />
              <span className="truncate">
                Business Account: {target.companyName || target.customerName}
                {typeof target.companyVehiclesCount === "number" && target.companyVehiclesCount > 0
                  ? ` (${target.companyVehiclesCount} vehicle${target.companyVehiclesCount === 1 ? "" : "s"})`
                  : ""}
              </span>
            </div>
            {!isCompanyOnlyTarget && target.tenureId && (
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() => setScope("company")}
                  className={`px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer text-left ${
                    scope === "company"
                      ? "bg-[#1b1717] text-white border-[#1b1717]"
                      : "bg-white text-[#454545] border-[#e5e5ea] hover:border-[#1b1717]"
                  }`}
                >
                  All cars under company
                </button>
                <button
                  type="button"
                  onClick={() => setScope("tenure")}
                  className={`px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold border transition-colors cursor-pointer text-left ${
                    scope === "tenure"
                      ? "bg-[#1b1717] text-white border-[#1b1717]"
                      : "bg-white text-[#454545] border-[#e5e5ea] hover:border-[#1b1717]"
                  }`}
                >
                  This policy term only
                </button>
              </div>
            )}
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="rounded-[var(--rl-radius-sm)] border border-rose-300 bg-rose-50 px-3 py-2 text-rose-900 font-semibold"
          >
            {errorMsg}
          </div>
        )}

        {!creatingMode ? (
          <>
            {/* Search existing subagents */}
            <div className="relative">
              <MagnifyingGlass
                size={14}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
              />
              <input
                ref={searchInputRef}
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search subagent by name or WhatsApp..."
                className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white pl-8 pr-3 py-2 text-xs text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
              />
            </div>

            {/* Option list: Corporate (Direct), Individual (Direct), + stored Subagents */}
            <div className="max-h-[280px] overflow-y-auto rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] divide-y divide-[#f2f2f7]">
              <button
                type="button"
                disabled={saving}
                onClick={() => void commitAssignment("corporate", null)}
                className={`w-full px-3 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-[#f5f5f7] transition-colors cursor-pointer disabled:opacity-50 ${
                  target.currentMode === "corporate" ? "bg-[#f5f5f7]" : "bg-white"
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="size-7 rounded-[var(--rl-radius-sm)] bg-indigo-50 border border-indigo-200 flex items-center justify-center shrink-0">
                    <Buildings size={14} weight="bold" className="text-indigo-700" />
                  </div>
                  <div className="min-w-0">
                    <div className="font-bold text-[#1b1717]">Corporate (Direct)</div>
                    <div className="text-[11px] text-[#6e6e73]">
                      Company handles directly — no external subagent
                    </div>
                  </div>
                </div>
                {target.currentMode === "corporate" && (
                  <Check size={14} weight="bold" className="text-emerald-600 shrink-0" />
                )}
              </button>

              <button
                type="button"
                disabled={saving}
                onClick={() => void commitAssignment("individual", null)}
                className={`w-full px-3 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-[#f5f5f7] transition-colors cursor-pointer disabled:opacity-50 ${
                  target.currentMode === "individual" ? "bg-[#f5f5f7]" : "bg-white"
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="size-7 rounded-[var(--rl-radius-sm)] bg-neutral-100 border border-[#e5e5ea] flex items-center justify-center shrink-0">
                    <User size={14} weight="bold" className="text-neutral-700" />
                  </div>
                  <div className="min-w-0">
                    <div className="font-bold text-[#1b1717]">Individual (Direct)</div>
                    <div className="text-[11px] text-[#6e6e73]">
                      Personal direct client — no external subagent
                    </div>
                  </div>
                </div>
                {target.currentMode === "individual" && (
                  <Check size={14} weight="bold" className="text-emerald-600 shrink-0" />
                )}
              </button>

              {filteredSubagents.length === 0 ? (
                <div className="px-3 py-5 text-center text-[11px] text-[#6e6e73]">
                  {search.trim()
                    ? `No stored subagent matches "${search.trim()}".`
                    : "No stored subagents yet. Create one below."}
                </div>
              ) : (
                filteredSubagents.map((sa) => {
                  const isSelected =
                    target.currentMode === "subagent" && target.currentSubagentId === sa.id;
                  return (
                    <button
                      key={sa.id}
                      type="button"
                      disabled={saving}
                      onClick={() => void commitAssignment("subagent", sa.id)}
                      className={`w-full px-3 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-[#f5f5f7] transition-colors cursor-pointer disabled:opacity-50 ${
                        isSelected ? "bg-[#f5f5f7]" : "bg-white"
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="size-7 rounded-[var(--rl-radius-sm)] bg-[#1b1717] text-white flex items-center justify-center shrink-0">
                          <UserCheck size={14} weight="bold" />
                        </div>
                        <div className="min-w-0">
                          <div className="font-bold text-[#1b1717] truncate flex items-center gap-1.5">
                            <span>{sa.name}</span>
                            {sa.agency_group && (
                              <span className="text-[9.5px] font-semibold bg-neutral-100 border border-[#e5e5ea] px-1 rounded text-[#6e6e73]">
                                {sa.agency_group}
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-[#6e6e73] flex items-center gap-2">
                            {sa.whatsapp_number ? (
                              <span className="inline-flex items-center gap-1 font-mono">
                                <WhatsappLogo size={11} weight="fill" className="text-emerald-600" />
                                {sa.whatsapp_number}
                              </span>
                            ) : (
                              <span>No WhatsApp</span>
                            )}
                            {typeof sa.vehicles_count === "number" && sa.vehicles_count > 0 && (
                              <span>· {sa.vehicles_count} car{sa.vehicles_count === 1 ? "" : "s"}</span>
                            )}
                          </div>
                        </div>
                      </div>
                      {isSelected && (
                        <Check size={14} weight="bold" className="text-emerald-600 shrink-0" />
                      )}
                    </button>
                  );
                })
              )}
            </div>

            {/* Option 2: Instant Create New Subagent */}
            <div className="flex items-center justify-between gap-2 pt-1">
              <button
                type="button"
                onClick={() => {
                  setNewName(search.trim());
                  setCreatingMode(true);
                  setErrorMsg(null);
                }}
                className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[#1b1717] bg-white hover:bg-[#1b1717] hover:text-white text-[#1b1717] px-3 py-1.5 text-xs font-bold transition-colors cursor-pointer"
              >
                <Plus size={13} weight="bold" />
                <span>
                  {search.trim() ? `Create "${search.trim()}" as New Subagent` : "Create New Subagent"}
                </span>
              </button>

              {target.currentMode && target.currentMode !== "unassigned" && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void commitAssignment("unassigned", null)}
                  className="text-[11px] font-semibold text-[#6e6e73] hover:text-[#ed1c24] cursor-pointer"
                >
                  Clear assignment
                </button>
              )}
            </div>
          </>
        ) : (
          <form onSubmit={handleCreateAndAssign} className="space-y-3 bg-[#f5f5f7] p-3.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea]">
            <div className="flex items-center justify-between">
              <span className="font-bold text-[#1b1717] text-xs">New Subagent</span>
              <button
                type="button"
                onClick={() => {
                  setCreatingMode(false);
                  setErrorMsg(null);
                }}
                className="text-[11px] font-semibold text-[#6e6e73] hover:text-[#1b1717] cursor-pointer"
              >
                ← Back to search
              </button>
            </div>

            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">
                Subagent Name <span className="text-[#ed1c24]">*</span>
              </label>
              <input
                type="text"
                required
                autoFocus
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="e.g. Ashley"
                className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
              />
            </div>

            <div>
              <label className="block text-[11px] font-bold text-[#1b1717] mb-1">
                WhatsApp Number
              </label>
              <input
                type="text"
                value={newWhatsapp}
                onChange={(e) => setNewWhatsapp(e.target.value)}
                placeholder="e.g. +60123456789"
                className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-mono text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
              />
            </div>

            <button
              type="button"
              onClick={() => setShowExtraFields((v) => !v)}
              className="text-[11px] font-semibold text-[#6e6e73] hover:text-[#1b1717] cursor-pointer"
            >
              {showExtraFields ? "− Hide optional details" : "+ Add optional Phone, Email, Group or Notes"}
            </button>

            {showExtraFields && (
              <div className="space-y-2 pt-1">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10.5px] font-semibold text-[#454545] mb-0.5">Phone</label>
                    <input
                      type="text"
                      value={newPhone}
                      onChange={(e) => setNewPhone(e.target.value)}
                      placeholder="Optional"
                      className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[10.5px] font-semibold text-[#454545] mb-0.5">Email</label>
                    <input
                      type="email"
                      value={newEmail}
                      onChange={(e) => setNewEmail(e.target.value)}
                      placeholder="Optional"
                      className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-xs"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-[10.5px] font-semibold text-[#454545] mb-0.5">Group / Team</label>
                  <input
                    type="text"
                    value={newGroup}
                    onChange={(e) => setNewGroup(e.target.value)}
                    placeholder="Optional (e.g. BNI)"
                    className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] font-semibold text-[#454545] mb-0.5">Notes</label>
                  <input
                    type="text"
                    value={newNotes}
                    onChange={(e) => setNewNotes(e.target.value)}
                    placeholder="Optional notes"
                    className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-1 text-xs"
                  />
                </div>
              </div>
            )}

            <div className="flex items-center justify-end gap-2 pt-1">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={saving}
                onClick={() => setCreatingMode(false)}
              >
                Cancel
              </Button>
              <Button type="submit" variant="primary" size="sm" loading={saving}>
                Create &amp; Assign
              </Button>
            </div>
          </form>
        )}
      </div>
    </Dialog>
  );
}
