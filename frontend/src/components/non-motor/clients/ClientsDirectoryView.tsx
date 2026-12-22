"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Buildings, MagicWand, MagnifyingGlass, Plus, UploadSimple, WarningCircle, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { ClientPortfolioDrawer } from "./ClientPortfolioDrawer";
import type { NonMotorClientPortfolio, NonMotorClientSummary } from "./types";

export function ClientsDirectoryView() {
  const { toast } = useToast();
  const searchParams = useSearchParams();
  const [clients, setClients] = useState<NonMotorClientSummary[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [selectedClientId, setSelectedClientId] = useState<string | null>(null);
  const [autoLinking, setAutoLinking] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newBrn, setNewBrn] = useState("");
  const [creating, setCreating] = useState(false);

  const loadClients = useCallback(async (q = search) => {
    setLoading(true);
    try {
      const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
      const res = await api<{ clients: NonMotorClientSummary[] }>(`/non-motor/clients${qs}`);
      setClients(res.clients || []);
      setErrorBanner(null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not load clients.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setLoading(false);
    }
  }, [search, toast]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadClients(search);
    }, 150);
    return () => clearTimeout(t);
  }, [search, loadClients]);

  useEffect(() => {
    const deepClient = searchParams.get("client");
    if (deepClient) setSelectedClientId(deepClient);
  }, [searchParams]);

  async function handleAutoLink() {
    setAutoLinking(true);
    try {
      const res = await api<{ linked_sessions: number; clients_created: number }>("/non-motor/clients/auto-link", {
        method: "POST",
      });
      toast(`Organized ${res.linked_sessions} policy record(s) into ${res.clients_created} new client account(s).`, "success");
      await loadClients(search);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not organize existing policies.", "error");
    } finally {
      setAutoLinking(false);
    }
  }

  async function handleCreateClient() {
    if (!newName.trim()) {
      toast("Enter a client or company name.", "error");
      return;
    }
    setCreating(true);
    try {
      const created = await api<NonMotorClientPortfolio>("/non-motor/clients", {
        method: "POST",
        body: JSON.stringify({ display_name: newName.trim(), brn_or_nric: newBrn.trim() || null }),
      });
      setCreateOpen(false);
      setNewName("");
      setNewBrn("");
      toast("Client account created.", "success");
      await loadClients(search);
      setSelectedClientId(created.client.id);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not create client.", "error");
    } finally {
      setCreating(false);
    }
  }

  return (
    <section className="w-full max-w-full min-w-0 space-y-4 pb-24">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-[22px] font-bold tracking-tight text-[#111318] font-[var(--font-manrope)] text-balance">
            Non-Motor Clients
          </h1>
          <p className="text-[12.5px] text-[#64748b]">
            Click any company to see all active policies and multi-year history across Fire, Liability, Engineering, and more.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={autoLinking}
            icon={<MagicWand size={14} weight="bold" />}
            onClick={() => void handleAutoLink()}
          >
            Organize Existing Policies
          </Button>
          <Link href={"/non-motor/intake" as Route}>
            <Button type="button" variant="secondary" size="sm" icon={<UploadSimple size={14} weight="bold" />}>
              Bulk Upload
            </Button>
          </Link>
          <Button type="button" variant="primary" size="sm" icon={<Plus size={14} weight="bold" />} onClick={() => setCreateOpen(true)}>
            Add Client
          </Button>
        </div>
      </div>

      {errorBanner && (
        <div role="alert" className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[#ed1c24]/40 bg-[var(--rl-red-light)] px-3.5 py-2 text-[12px] text-[#ed1c24]">
          <div className="flex items-center gap-2 font-semibold">
            <WarningCircle size={15} weight="fill" />
            <span>{errorBanner}</span>
          </div>
          <button type="button" onClick={() => setErrorBanner(null)} aria-label="Dismiss error" className="cursor-pointer">
            <X size={13} weight="bold" />
          </button>
        </div>
      )}

      <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white px-3.5 py-2.5 flex items-center gap-2">
        <div className="relative w-full max-w-md">
          <MagnifyingGlass size={14} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#64748b]" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search company name, BRN, policy number, or location…"
            className="pl-8 pr-7 h-8 bg-[#f4f5f7]/70 border-[#d8dae0] text-[12px]"
          />
          {search && (
            <button type="button" onClick={() => setSearch("")} aria-label="Clear search" className="absolute right-2 top-1/2 -translate-y-1/2 text-[#64748b] cursor-pointer">
              <X size={12} weight="bold" />
            </button>
          )}
        </div>
        <span className="ml-auto font-mono text-[11px] text-[#64748b] tabular-nums">{clients.length} client{clients.length === 1 ? "" : "s"}</span>
      </div>

      {loading ? (
        <div className="grid place-items-center py-16"><Spinner size={26} /></div>
      ) : clients.length === 0 ? (
        <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-10 text-center space-y-2.5">
          <Buildings size={28} weight="bold" className="mx-auto text-[#94a3b8]" />
          <h2 className="text-[16px] font-bold text-[#111318]">No client accounts yet</h2>
          <p className="text-[12.5px] text-[#64748b] max-w-lg mx-auto">
            Click <strong>Organize Existing Policies</strong> to group your current Ledger deals by company, or upload mixed PDFs via <strong>Bulk Upload</strong>.
          </p>
        </div>
      ) : (
        <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white max-h-[calc(100dvh-260px)] min-h-[320px] overflow-auto overscroll-contain">
          <table className="w-full text-left border-collapse text-[12px] tabular-nums">
            <thead>
              <tr className="text-[10.5px] font-bold uppercase tracking-wider text-[#475569]">
                <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2.5 px-3 border-r border-[#e2e4ea]">Client / Company</th>
                <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2.5 px-3 border-r border-[#e2e4ea]">Insurance Types</th>
                <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2.5 px-3 border-r border-[#e2e4ea]">Active / Archive</th>
                <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2.5 px-3 border-r border-[#e2e4ea]">Next Expiry</th>
                <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2.5 px-3 border-r border-[#e2e4ea] text-right">Active Sum Insured</th>
                <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2.5 px-3 text-right">Active Total Due</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e2e4ea]">
              {clients.map((c) => (
                <tr
                  key={c.id}
                  onClick={() => setSelectedClientId(c.id)}
                  className="hover:bg-[#f8f9fb] cursor-pointer"
                >
                  <td className="py-3 px-3 border-r border-[#e5e7eb]">
                    <div className="font-bold text-[#111318]">{c.display_name}</div>
                    {c.brn_or_nric && <div className="font-mono text-[10.5px] text-[#64748b]">{c.brn_or_nric}</div>}
                  </td>
                  <td className="py-3 px-3 border-r border-[#e5e7eb]">
                    <div className="flex flex-wrap gap-1">
                      {c.classes.length > 0 ? c.classes.map((cls) => <Badge key={cls} variant="default">{cls}</Badge>) : <span className="text-[#94a3b8]">—</span>}
                    </div>
                  </td>
                  <td className="py-3 px-3 border-r border-[#e5e7eb] font-mono text-[11px]">
                    <span className="font-bold text-[#111318]">{c.active_cycle_count} active</span>
                    <span className="text-[#64748b]"> · {c.archived_cycle_count} archived</span>
                  </td>
                  <td className="py-3 px-3 border-r border-[#e5e7eb] font-mono text-[11px] text-[#475569]">
                    {c.earliest_active_expiry || "—"}
                  </td>
                  <td className="py-3 px-3 border-r border-[#e5e7eb] text-right font-mono font-semibold text-[#111318]">
                    {c.total_active_sum_insured}
                  </td>
                  <td className="py-3 px-3 text-right font-mono text-[#475569]">
                    {c.total_active_due}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ClientPortfolioDrawer
        clientId={selectedClientId}
        allClients={clients}
        onClose={() => setSelectedClientId(null)}
        onChanged={async (nextId) => {
          await loadClients(search);
          if (nextId !== undefined) setSelectedClientId(nextId);
        }}
      />

      <Dialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="Add Client Account"
        description="Create a company or individual account to track all Non-Motor policies across years."
        confirmLabel="Create Client"
        loading={creating}
        onConfirm={() => void handleCreateClient()}
      >
        <div className="space-y-3">
          <Input autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Company or Client Name" />
          <Input value={newBrn} onChange={(e) => setNewBrn(e.target.value)} placeholder="BRN / SSM / NRIC (optional)" />
        </div>
      </Dialog>
    </section>
  );
}
