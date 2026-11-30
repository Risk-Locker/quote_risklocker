"use client";

import React, { Suspense, useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import type { Route } from "next";
import { useToast } from "@/components/ui/toast";
import {
  Users,
  UserCheck,
  Buildings,
  MagnifyingGlass,
  PencilSimple,
  Columns,
  Sparkle,
  CircleNotch,
  X,
  UserCircle,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { RealtimePresenceBanner } from "@/components/realtime/RealtimePresenceBanner";
import { useOpenInNewTabPreference } from "@/hooks/useOpenInNewTabPreference";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import {
  SubagentAssignDialog,
  type SubagentAssignTarget,
} from "@/components/subagents/SubagentAssignDialog";
import { useSubagentDirectory } from "@/components/subagents/useSubagentDirectory";
import type { SubagentMode } from "@/components/subagents/types";

function ClientMatrixLink({ tenureId }: { tenureId: string }) {
  const { openInNewTab } = useOpenInNewTabPreference();
  return (
    <Link
      href={`/comparison?tenure_id=${tenureId}` as Route}
      target={openInNewTab ? "_blank" : undefined}
      rel={openInNewTab ? "noopener noreferrer" : undefined}
      className="font-bold text-[var(--rl-black)] hover:underline inline-flex items-center gap-1 text-xs"
    >
      <Columns size={13} weight="bold" />
      Open Matrix →
    </Link>
  );
}

interface ClientDossierItem {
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

function ClientRecordsContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const { subagents, reloadSubagents } = useSubagentDirectory(true);

  const [clientFilter, setClientFilter] = useState<"all" | "individual" | "corporate">("all");
  const [clientSearch, setClientSearch] = useState("");
  const [clients, setClients] = useState<ClientDossierItem[]>([]);
  const [loadingClients, setLoadingClients] = useState(false);
  const [highlightedClientId, setHighlightedClientId] = useState<string | null>(null);

  // Subagent assign dialog
  const [assignTarget, setAssignTarget] = useState<SubagentAssignTarget | null>(null);
  const [assignOpen, setAssignOpen] = useState(false);

  // Modal State for Edit Client
  const [isClientModalOpen, setIsClientModalOpen] = useState(false);
  const [editingClient, setEditingClient] = useState<ClientDossierItem | null>(null);
  const [clientFormData, setClientFormData] = useState({
    canonical_name: "",
    id_number: "",
    phone: "",
    email: "",
    notes: "",
  });
  const [savingClient, setSavingClient] = useState(false);

  const loadClients = useCallback(async () => {
    setLoadingClients(true);
    try {
      const params = new URLSearchParams();
      if (clientSearch.trim()) params.set("search", clientSearch.trim());
      if (clientFilter !== "all") params.set("client_type", clientFilter);
      params.set("page_size", "100");

      const res = await api<{ clients: ClientDossierItem[] }>(`/insights/clients?${params.toString()}`);
      setClients(res.clients || []);
    } catch (err) {
      toast(
        err instanceof Error ? err.message : "Failed to load client records",
        "error"
      );
    } finally {
      setLoadingClients(false);
    }
  }, [clientSearch, clientFilter, toast]);

  useEffect(() => {
    const q = searchParams.get("search");
    const hc = searchParams.get("highlight_client");
    if (q) {
      setClientSearch(q);
    }
    if (hc) {
      setHighlightedClientId(hc);
      const t = setTimeout(() => setHighlightedClientId(null), 4500);
      return () => clearTimeout(t);
    }
  }, [searchParams]);

  useEffect(() => {
    if (!highlightedClientId || loadingClients || clients.length === 0) return;
    const target = clients.find((c) => c.client_id === highlightedClientId);
    if (target) {
      setTimeout(() => {
        document.getElementById(`client-row-${target.client_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 100);
    }
  }, [highlightedClientId, loadingClients, clients]);

  useEffect(() => {
    void loadClients();
  }, [loadClients]);

  const realtime = useRealtimeSync({
    scope: "clients",
    resourceId: "all",
    onRemoteUpdate: () => loadClients(),
  });

  function handleOpenEditClient(client: ClientDossierItem) {
    setEditingClient(client);
    setClientFormData({
      canonical_name: client.name || "",
      id_number: client.id_number || "",
      phone: client.phone || "",
      email: client.email || "",
      notes: client.coverage_preference_notes || "",
    });
    setIsClientModalOpen(true);
  }

  async function handleSaveClient(e: React.FormEvent) {
    e.preventDefault();
    if (!editingClient || !clientFormData.canonical_name.trim()) return;
    const accountId = editingClient.customer_account_id || editingClient.client_id;
    setSavingClient(true);
    try {
      await api(`/insights/customers/${accountId}`, {
        method: "PATCH",
        body: JSON.stringify(clientFormData),
      });
      toast(`Updated customer ${clientFormData.canonical_name}`, "success");
      setIsClientModalOpen(false);
      await loadClients();
    } catch (err) {
      toast(
        err instanceof Error ? err.message : "Failed to update client account.",
        "error"
      );
    } finally {
      setSavingClient(false);
    }
  }

  function handleOpenSubagentAssign(c: ClientDossierItem) {
    const isCorporate = c.client_type === "corporate" && Boolean(c.customer_account_id);
    if (!isCorporate && !c.latest_tenure_id) {
      toast("No linked policy term found for this client yet.", "error");
      return;
    }
    setAssignTarget({
      companyId: isCorporate ? c.customer_account_id : null,
      tenureId: !isCorporate ? c.latest_tenure_id : null,
      customerName: c.name,
      companyName: isCorporate ? c.name : null,
      companyVehiclesCount: isCorporate ? c.active_vehicles_count : undefined,
      isBusinessAccount: isCorporate,
      currentMode: c.subagent_mode || "unassigned",
      currentSubagentId: c.subagent_id || null,
      currentScope: isCorporate ? "company" : "vehicle",
    });
    setAssignOpen(true);
  }

  return (
    <AppShell>
      <div className="grid w-full max-w-7xl mx-auto gap-6 pb-12">
        {/* Header */}
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--rl-border)] pb-4">
          <div>
            <h1 className="font-[var(--font-manrope)] text-[26px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2.5">
              <Users size={28} weight="bold" className="text-[var(--rl-text-strong)]" />
              Client Records &amp; Directory
            </h1>
            <p className="mt-1 text-sm text-[var(--rl-text-muted)]">
              Unified customer directory for Individual Clients and Corporate Accounts. Manage subagent profiles on the dedicated Subagents page.
            </p>
            <RealtimePresenceBanner
              connected={realtime.connected}
              otherEditors={realtime.otherEditors}
              pendingUpdate={realtime.pendingUpdate}
              onRefreshNow={() => void realtime.refreshNow()}
              onDismissPending={realtime.dismissPendingUpdate}
              className="mt-2"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link href={"/subagents" as Route}>
              <Button variant="secondary" size="sm">
                <UserCheck size={14} weight="bold" />
                Subagents
              </Button>
            </Link>
            <Link href={"/companies" as Route}>
              <Button variant="secondary" size="sm">
                <Buildings size={14} weight="bold" />
                Companies &amp; Fleets
              </Button>
            </Link>
            <Button
              variant="primary"
              size="md"
              onClick={() => router.push("/upload?mode=comparison" as Route)}
              icon={<Sparkle size={16} weight="bold" />}
              className="bg-[var(--rl-black)] hover:bg-black text-white font-semibold text-xs gap-1.5 shadow-xs"
            >
              New Quotation Deal
            </Button>
          </div>
        </header>

        <div className="grid gap-5">
          {/* Filter Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-3.5 rounded-[var(--rl-radius)] border border-[var(--rl-border)] shadow-xs">
            <div className="flex items-center gap-1 rounded-lg border border-[var(--rl-border)] bg-[var(--rl-bg-surface)] p-1">
              <button
                type="button"
                onClick={() => setClientFilter("all")}
                className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-all cursor-pointer ${
                  clientFilter === "all"
                    ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                    : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                All Clients
              </button>
              <button
                type="button"
                onClick={() => setClientFilter("individual")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition-all cursor-pointer ${
                  clientFilter === "individual"
                    ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                    : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                <UserCircle size={14} weight="bold" />
                Individual
              </button>
              <button
                type="button"
                onClick={() => setClientFilter("corporate")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition-all cursor-pointer ${
                  clientFilter === "corporate"
                    ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                    : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                <Buildings size={14} weight="bold" />
                Corporate Fleet
              </button>
            </div>

            <div className="relative w-72">
              <MagnifyingGlass size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
              <input
                type="text"
                value={clientSearch}
                onChange={(e) => setClientSearch(e.target.value)}
                placeholder="Search by client name, IC, BRN..."
                className="w-full rounded-lg border border-[var(--rl-border)] bg-[var(--rl-bg)] pl-9 pr-3 py-1.5 text-xs text-[var(--rl-text-strong)] focus:outline-none focus:ring-1 focus:ring-[var(--rl-black)]"
              />
            </div>
          </div>

          {/* Clients Grid / Empty State */}
          {loadingClients ? (
            <div className="flex h-64 items-center justify-center">
              <CircleNotch className="size-8 animate-spin text-[var(--rl-text-muted)]" />
            </div>
          ) : clients.length === 0 ? (
            <Card className="p-12 text-center border border-[var(--rl-border)] bg-white space-y-3">
              <div className="size-12 rounded-full bg-neutral-100 flex items-center justify-center mx-auto text-neutral-500">
                <Users size={24} />
              </div>
              <h3 className="text-base font-bold text-[var(--rl-text-strong)]">No Client Records Found</h3>
              <p className="text-xs text-[var(--rl-text-muted)] max-w-md mx-auto">
                Clients are automatically registered when you intake quotations or create new deals in Marketing Comparison.
              </p>
              <Button
                size="sm"
                onClick={() => router.push("/upload?mode=comparison" as Route)}
                className="bg-[var(--rl-black)] hover:bg-black text-white text-xs font-semibold"
              >
                Start First Comparison Deal
              </Button>
            </Card>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {clients.map((c) => {
                const isSpot = highlightedClientId === c.client_id;
                const isCorporate = c.client_type === "corporate";
                const canAssignSubagent = (isCorporate && Boolean(c.customer_account_id)) || Boolean(c.latest_tenure_id);
                return (
                  <Card
                    id={`client-row-${c.client_id}`}
                    key={c.client_id}
                    className={`p-4 border bg-white hover:border-black/40 hover:shadow-md transition-all flex flex-col justify-between gap-3 ${
                      isSpot
                        ? "border-emerald-600 ring-4 ring-emerald-500/30 shadow-lg"
                        : "border-[var(--rl-border)]"
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2 mb-2">
                        <Badge
                          variant={isCorporate ? "default" : "info"}
                          className="text-[10px] uppercase font-bold"
                        >
                          {isCorporate ? "Corporate Fleet" : "Individual"}
                        </Badge>
                        <span className="font-mono text-xs font-bold text-[var(--rl-text-muted)]">
                          {c.active_vehicles_count} Vehicle{c.active_vehicles_count === 1 ? "" : "s"}
                        </span>
                      </div>

                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-bold text-[var(--rl-text-strong)] line-clamp-1">{c.name}</h3>
                          {c.id_number && (
                            <p className="font-mono text-xs text-[var(--rl-text-muted)] mt-0.5">{c.id_number}</p>
                          )}
                        </div>
                        {c.customer_account_id && (
                          <button
                            type="button"
                            onClick={() => handleOpenEditClient(c)}
                            className="p-1 rounded text-neutral-400 hover:text-neutral-900 hover:bg-neutral-100 transition-colors cursor-pointer shrink-0"
                            title="Edit Customer Profile (propagates to all tenures & quotes)"
                          >
                            <PencilSimple size={14} weight="bold" />
                          </button>
                        )}
                      </div>

                      {/* Subagent Assignment */}
                      <div className="mt-3 flex items-center gap-2 text-xs">
                        <span className="text-[var(--rl-text-muted)] font-medium">Subagent:</span>
                        <SubagentBadgeButton
                          compact
                          mode={c.subagent_mode || "unassigned"}
                          subagentName={c.subagent_name}
                          whatsappNumber={c.subagent_whatsapp}
                          isBusinessAccount={isCorporate}
                          scope={isCorporate ? "company" : "vehicle"}
                          disabled={!canAssignSubagent}
                          onClick={() => handleOpenSubagentAssign(c)}
                        />
                      </div>

                      {c.coverage_preference_notes && (
                        <div className="mt-2.5 p-2 rounded bg-neutral-50 border border-neutral-100 text-[11px] text-[var(--rl-text-muted)]">
                          <strong>Habit:</strong> {c.coverage_preference_notes}
                        </div>
                      )}
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-[var(--rl-border)] text-xs">
                      <span className="text-[var(--rl-text-muted)] text-[11px]">
                        {c.latest_expiry_month ? `Exp: ${c.latest_expiry_month}` : "No active tenure"}
                      </span>

                      {c.latest_tenure_id ? (
                        <ClientMatrixLink tenureId={c.latest_tenure_id} />
                      ) : (
                        <span className="text-neutral-400 text-xs">No Matrix</span>
                      )}
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </div>

        {/* Edit Client Account Modal */}
        {isClientModalOpen && editingClient && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 overflow-y-auto">
            <div className="relative w-full max-w-lg bg-white rounded-xl shadow-2xl border border-[var(--rl-border)] overflow-hidden my-8 animate-in fade-in zoom-in-95 duration-200">
              <div className="flex items-center justify-between px-6 py-4 border-b border-[var(--rl-border)] bg-[var(--rl-bg-surface)]">
                <div className="flex items-center gap-2">
                  <div className="p-2 rounded-lg bg-[var(--rl-black)] text-white">
                    <UserCircle size={18} weight="bold" />
                  </div>
                  <div>
                    <h2 className="text-base font-bold text-[var(--rl-text-strong)]">
                      Edit Customer Profile
                    </h2>
                    <p className="text-xs text-[var(--rl-text-muted)]">
                      Propagates across all tenures, quotations, and ledger records
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setIsClientModalOpen(false)}
                  className="p-1.5 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-200/60 transition-colors cursor-pointer"
                >
                  <X size={18} weight="bold" />
                </button>
              </div>

              <form onSubmit={handleSaveClient} className="p-6 space-y-4">
                <div className="p-3.5 rounded-lg bg-blue-50/60 border border-blue-100 text-xs text-blue-900 leading-relaxed">
                  <strong>Master Customer Record:</strong> Updating this name or IC will synchronize across all policy tenures, marketing comparison matrices, and generated quotes for this customer.
                </div>

                <div>
                  <label className="text-xs font-bold text-[var(--rl-text-strong)] block mb-1">
                    Customer / Client Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={clientFormData.canonical_name}
                    onChange={(e) => setClientFormData({ ...clientFormData, canonical_name: e.target.value })}
                    placeholder="e.g. TAN JIN AUN"
                    className="w-full rounded-lg border border-[var(--rl-border)] px-3 py-2 text-xs focus:ring-1 focus:ring-[var(--rl-black)] focus:outline-none"
                  />
                </div>

                <div>
                  <label className="text-xs font-bold text-[var(--rl-text-strong)] block mb-1">
                    Government ID / IC / Passport / BRN
                  </label>
                  <input
                    type="text"
                    value={clientFormData.id_number}
                    onChange={(e) => setClientFormData({ ...clientFormData, id_number: e.target.value })}
                    placeholder="e.g. 821021085432"
                    className="w-full font-mono rounded-lg border border-[var(--rl-border)] px-3 py-2 text-xs focus:ring-1 focus:ring-[var(--rl-black)] focus:outline-none"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-bold text-[var(--rl-text-strong)] block mb-1">
                      Phone Number
                    </label>
                    <input
                      type="text"
                      value={clientFormData.phone}
                      onChange={(e) => setClientFormData({ ...clientFormData, phone: e.target.value })}
                      placeholder="e.g. +60123456789"
                      className="w-full rounded-lg border border-[var(--rl-border)] px-3 py-2 text-xs focus:ring-1 focus:ring-[var(--rl-black)] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-bold text-[var(--rl-text-strong)] block mb-1">
                      Email Address
                    </label>
                    <input
                      type="email"
                      value={clientFormData.email}
                      onChange={(e) => setClientFormData({ ...clientFormData, email: e.target.value })}
                      placeholder="e.g. client@example.com"
                      className="w-full rounded-lg border border-[var(--rl-border)] px-3 py-2 text-xs focus:ring-1 focus:ring-[var(--rl-black)] focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label className="text-xs font-bold text-[var(--rl-text-strong)] block mb-1">
                    Notes / Habitual Preferences
                  </label>
                  <textarea
                    rows={2}
                    value={clientFormData.notes}
                    onChange={(e) => setClientFormData({ ...clientFormData, notes: e.target.value })}
                    placeholder="e.g. Always requests windscreen RM1,700 and flood cover"
                    className="w-full rounded-lg border border-[var(--rl-border)] px-3 py-2 text-xs focus:ring-1 focus:ring-[var(--rl-black)] focus:outline-none"
                  />
                </div>

                <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--rl-border)]">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => setIsClientModalOpen(false)}
                    disabled={savingClient}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    disabled={savingClient}
                    className="bg-[var(--rl-black)] hover:bg-black text-white text-xs font-semibold px-5"
                  >
                    {savingClient ? "Saving..." : "Save & Propagate Everywhere"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        <SubagentAssignDialog
          open={assignOpen}
          onOpenChange={setAssignOpen}
          target={assignTarget}
          subagents={subagents}
          onSubagentsChanged={reloadSubagents}
          onAssigned={async () => {
            await loadClients();
          }}
        />
      </div>
    </AppShell>
  );
}

export default function ClientRecordsPage() {
  return (
    <Suspense fallback={<AppShell><div className="p-12 text-center text-xs text-neutral-400">Loading client records...</div></AppShell>}>
      <ClientRecordsContent />
    </Suspense>
  );
}
