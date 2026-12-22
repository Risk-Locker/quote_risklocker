"use client";

import { useEffect, useState } from "react";
import { ArrowsMerge, FloppyDisk, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { PolicyYearTimeline } from "./PolicyYearTimeline";
import type { NonMotorClientPortfolio, NonMotorClientSummary } from "./types";

interface ClientPortfolioDrawerProps {
  clientId: string | null;
  allClients: NonMotorClientSummary[];
  onClose: () => void;
  onChanged: (nextSelectedId?: string | null) => Promise<void>;
}

export function ClientPortfolioDrawer({
  clientId,
  allClients,
  onClose,
  onChanged,
}: ClientPortfolioDrawerProps) {
  const { toast } = useToast();
  const [portfolio, setPortfolio] = useState<NonMotorClientPortfolio | null>(null);
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [displayName, setDisplayName] = useState("");
  const [brn, setBrn] = useState("");
  const [contactName, setContactName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [notes, setNotes] = useState("");
  const [mergeOpen, setMergeOpen] = useState(false);
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [merging, setMerging] = useState(false);

  useEffect(() => {
    if (!clientId) {
      setPortfolio(null);
      return;
    }
    let alive = true;
    setLoading(true);
    api<NonMotorClientPortfolio>(`/non-motor/clients/${encodeURIComponent(clientId)}`)
      .then((res) => {
        if (!alive) return;
        setPortfolio(res);
        setDisplayName(res.client.display_name || "");
        setBrn(res.client.brn_or_nric || "");
        setContactName(res.client.primary_contact_name || "");
        setContactEmail(res.client.primary_contact_email || "");
        setContactPhone(res.client.primary_contact_phone || "");
        setNotes(res.client.notes || "");
        setEditing(false);
      })
      .catch((err) => {
        if (!alive) return;
        toast(err instanceof Error ? err.message : "Could not load client history.", "error");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [clientId, toast]);

  useEffect(() => {
    if (!clientId) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !mergeOpen) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [clientId, mergeOpen, onClose]);

  if (!clientId) return null;

  const mergeCandidates = allClients.filter((c) => c.id !== clientId);

  async function handleSave() {
    if (!clientId) return;
    setSaving(true);
    try {
      const updated = await api<NonMotorClientPortfolio>(
        `/non-motor/clients/${encodeURIComponent(clientId)}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            display_name: displayName.trim(),
            brn_or_nric: brn.trim() || null,
            primary_contact_name: contactName.trim() || null,
            primary_contact_email: contactEmail.trim() || null,
            primary_contact_phone: contactPhone.trim() || null,
            notes,
          }),
        },
      );
      setPortfolio(updated);
      setEditing(false);
      toast("Client details saved.", "success");
      await onChanged(clientId);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not save client details.", "error");
    } finally {
      setSaving(false);
    }
  }

  async function handleMerge() {
    if (!clientId || !mergeTargetId) return;
    setMerging(true);
    try {
      await api<NonMotorClientPortfolio>("/non-motor/clients/merge", {
        method: "POST",
        body: JSON.stringify({
          source_client_id: clientId,
          target_client_id: mergeTargetId,
        }),
      });
      setMergeOpen(false);
      toast("Duplicate client merged cleanly.", "success");
      await onChanged(mergeTargetId);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not merge clients.", "error");
    } finally {
      setMerging(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Client Portfolio"
      className="fixed inset-0 z-50 flex justify-end bg-black/30"
      onClick={onClose}
    >
      <aside
        className="h-dvh w-full max-w-2xl bg-white border-l border-[#d8dae0] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#d8dae0] px-5 py-4 bg-[#f8f9fb]">
          <div className="min-w-0 space-y-1">
            <h2 className="text-[18px] font-bold text-[#111318] break-words">
              {portfolio?.client.display_name || "Client Portfolio"}
            </h2>
            {portfolio?.client.brn_or_nric && (
              <div className="font-mono text-[11.5px] text-[#64748b]">BRN / NRIC: {portfolio.client.brn_or_nric}</div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close client portfolio"
            className="rounded p-1.5 text-[#64748b] hover:bg-white hover:text-[#111318] cursor-pointer"
          >
            <X size={18} weight="bold" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto overscroll-contain p-5 space-y-5">
          {loading ? (
            <div className="grid place-items-center py-16">
              <Spinner size={24} />
            </div>
          ) : portfolio ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                {[
                  { label: "Active Policies", value: String(portfolio.client.active_cycle_count) },
                  { label: "Archived Years", value: String(portfolio.client.archived_cycle_count) },
                  { label: "Active Sum Insured", value: portfolio.client.total_active_sum_insured },
                  { label: "Active Total Due", value: portfolio.client.total_active_due },
                ].map((stat) => (
                  <div key={stat.label} className="rounded-[var(--rl-radius-sm)] border border-[#e2e4ea] bg-[#f8f9fb] px-3 py-2">
                    <div className="text-[10.5px] font-semibold text-[#64748b]">{stat.label}</div>
                    <div className="font-mono text-[12px] sm:text-[13px] font-bold text-[#111318] tabular-nums whitespace-nowrap">{stat.value}</div>
                  </div>
                ))}
              </div>

              <div className="rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white p-3.5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-[12px] font-bold uppercase tracking-wider text-[#64748b]">Contact Details</div>
                  <div className="flex items-center gap-2">
                    {mergeCandidates.length > 0 && (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        icon={<ArrowsMerge size={12} weight="bold" />}
                        onClick={() => {
                          setMergeTargetId(mergeCandidates[0].id);
                          setMergeOpen(true);
                        }}
                      >
                        Merge Duplicate
                      </Button>
                    )}
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => setEditing((v) => !v)}
                    >
                      {editing ? "Cancel" : "Edit Details"}
                    </Button>
                  </div>
                </div>

                {editing ? (
                  <div className="space-y-2.5">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="Company / Client Name" />
                      <Input value={brn} onChange={(e) => setBrn(e.target.value)} placeholder="BRN / SSM / NRIC" />
                      <Input value={contactName} onChange={(e) => setContactName(e.target.value)} placeholder="Contact Person" />
                      <Input value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} placeholder="Phone" />
                      <Input value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} placeholder="Email" className="sm:col-span-2" />
                    </div>
                    <textarea
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      rows={2}
                      placeholder="Notes"
                      className="w-full rounded-[var(--rl-radius-sm)] border border-[#d8dae0] px-2.5 py-2 text-[12px] text-[#111318]"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      loading={saving}
                      icon={<FloppyDisk size={13} weight="bold" />}
                      onClick={() => void handleSave()}
                    >
                      Save Details
                    </Button>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[12px] text-[#475569]">
                    <div><strong className="text-[#111318]">Contact:</strong> {portfolio.client.primary_contact_name || "—"}</div>
                    <div><strong className="text-[#111318]">Phone:</strong> {portfolio.client.primary_contact_phone || "—"}</div>
                    <div className="sm:col-span-2"><strong className="text-[#111318]">Email:</strong> {portfolio.client.primary_contact_email || "—"}</div>
                    {portfolio.client.notes && <div className="sm:col-span-2"><strong className="text-[#111318]">Notes:</strong> {portfolio.client.notes}</div>}
                  </div>
                )}
              </div>

              <div className="space-y-3">
                <div className="text-[12px] font-bold uppercase tracking-wider text-[#64748b]">
                  Policy Programs &amp; Yearly History ({portfolio.programs.length})
                </div>
                {portfolio.programs.length === 0 ? (
                  <div className="rounded-[var(--rl-radius-sm)] border border-dashed border-[#cbd5e1] p-6 text-center text-[12.5px] text-[#64748b]">
                    No policies linked to this client yet.
                  </div>
                ) : (
                  portfolio.programs.map((prog) => <PolicyYearTimeline key={prog.id} program={prog} />)
                )}
              </div>
            </>
          ) : null}
        </div>
      </aside>

      <Dialog
        open={mergeOpen}
        onOpenChange={setMergeOpen}
        title="Merge Duplicate Client"
        description={`Move all policies, yearly history, and uploaded records from "${portfolio?.client.display_name || "this client"}" into the client you choose below.`}
        confirmLabel="Merge Clients"
        loading={merging}
        onConfirm={() => void handleMerge()}
      >
        <div className="space-y-2">
          <label className="text-[12px] font-semibold text-[#111318]">Keep this Client Account</label>
          <select
            value={mergeTargetId}
            onChange={(e) => setMergeTargetId(e.target.value)}
            className="w-full h-9 rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white px-2.5 text-[12.5px] text-[#111318]"
          >
            {mergeCandidates.map((c) => (
              <option key={c.id} value={c.id}>
                {c.display_name}{c.brn_or_nric ? ` (${c.brn_or_nric})` : ""}
              </option>
            ))}
          </select>
        </div>
      </Dialog>
    </div>
  );
}
