"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowSquareOut,
  Buildings,
  Car,
  CircleNotch,
  Envelope,
  LinkSimple,
  MagnifyingGlass,
  PencilSimple,
  Phone,
  Plus,
  Sparkle,
  Tag,
  Trash,
  Truck,
  UserCheck,
  UserCircle,
  Users,
  WhatsappLogo,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { RealtimePresenceBanner } from "@/components/realtime/RealtimePresenceBanner";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import {
  SubagentAssignDialog,
  type SubagentAssignTarget,
} from "@/components/subagents/SubagentAssignDialog";
import { useSubagentDirectory } from "@/components/subagents/useSubagentDirectory";
import {
  normalizeWhatsAppHref,
  type CompanyFleetItem,
  type SubagentItem,
  type UnlinkedCommercialVehicle,
} from "@/components/subagents/types";
import { CompanyFleetDrawer } from "./CompanyFleetDrawer";
import { SubagentPortfolioDrawer } from "./SubagentPortfolioDrawer";
import {
  AddCompanyModal,
  DeleteSubagentDialog,
  EditCustomerModal,
  LinkCommercialVehicleModal,
  MergeCompaniesModal,
  SubagentFormModal,
  type ClientDossierItem,
} from "./AccountsModals";

export type AccountsSmartTab = "all" | "corporate" | "individuals" | "subagents" | "unassigned";

interface ClientsDossierResponse {
  clients: ClientDossierItem[];
  pagination?: {
    page: number;
    page_size: number;
    total_clients: number;
    total_pages: number;
  };
  summary?: {
    total_unique_clients: number;
    total_corporate_clients: number;
    total_individual_clients: number;
    total_unassigned_clients?: number;
    total_unassigned_individual_clients?: number;
    total_unassigned_corporate_clients?: number;
  };
}

interface CompanyFleetsResponse {
  companies: CompanyFleetItem[];
  unlinked_commercial_vehicles: UnlinkedCommercialVehicle[];
  summary: {
    total_companies: number;
    unassigned_companies: number;
    total_company_vehicles: number;
    total_commercial_vehicles: number;
    unlinked_commercial_count: number;
  };
}

export function AccountsPartnersHub() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const { subagents, reloadSubagents } = useSubagentDirectory(true);

  const initialTabParam = (searchParams.get("tab") || "all").toLowerCase();
  const validTabs: AccountsSmartTab[] = ["all", "corporate", "individuals", "subagents", "unassigned"];
  const [activeTab, setActiveTab] = useState<AccountsSmartTab>(
    validTabs.includes(initialTabParam as AccountsSmartTab)
      ? (initialTabParam as AccountsSmartTab)
      : "all"
  );

  const [search, setSearch] = useState(() => searchParams.get("search") || "");
  const [debouncedSearch, setDebouncedSearch] = useState(() => (searchParams.get("search") || "").trim());
  const [channelFilter, setChannelFilter] = useState<string>("all");
  const [onlyCommercial, setOnlyCommercial] = useState(false);

  const [clients, setClients] = useState<ClientDossierItem[]>([]);
  const [clientPage, setClientPage] = useState(1);
  const [clientsPagination, setClientsPagination] = useState({
    page: 1,
    page_size: 100,
    total_clients: 0,
    total_pages: 1,
  });
  const [clientsSummary, setClientsSummary] = useState<ClientsDossierResponse["summary"] | null>(null);
  const [companiesData, setCompaniesData] = useState<CompanyFleetsResponse | null>(null);
  const [loadingClients, setLoadingClients] = useState(false);
  const [loadingCompanies, setLoadingCompanies] = useState(false);

  // Slide-over drawers
  const [inspectCompanyId, setInspectCompanyId] = useState<string | null>(null);
  const [inspectSubagentId, setInspectSubagentId] = useState<string | null>(null);

  // Highlight from query param
  const [highlightedClientId, setHighlightedClientId] = useState<string | null>(null);

  // Modals
  const [assignTarget, setAssignTarget] = useState<SubagentAssignTarget | null>(null);
  const [assignOpen, setAssignOpen] = useState(false);
  const [editingClient, setEditingClient] = useState<ClientDossierItem | null>(null);
  const [addCompanyOpen, setAddCompanyOpen] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [linkVehicleTarget, setLinkVehicleTarget] = useState<UnlinkedCommercialVehicle | null>(null);
  const [subagentModalOpen, setSubagentModalOpen] = useState(false);
  const [editingSubagent, setEditingSubagent] = useState<SubagentItem | null>(null);
  const [deleteSubagentTarget, setDeleteSubagentTarget] = useState<SubagentItem | null>(null);

  const needsClientsList = activeTab === "all" || activeTab === "individuals" || activeTab === "unassigned";
  const needsCompaniesList = activeTab === "corporate" || activeTab === "unassigned";

  const clientsTypeParam = activeTab === "individuals" || activeTab === "unassigned" ? "individual" : "all";
  const clientsSubagentFilter = activeTab === "unassigned" ? "unassigned" : channelFilter;
  const companiesSubagentFilter = activeTab === "unassigned" ? "unassigned" : channelFilter;
  const companiesOnlyCommercial = Boolean(onlyCommercial && activeTab === "corporate");

  const clientsReqIdRef = useRef(0);
  const companiesReqIdRef = useRef(0);
  const lastClientsQueryKeyRef = useRef<string | null>(null);
  const lastCompaniesQueryKeyRef = useRef<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search.trim()), 240);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    setClientPage(1);
  }, [debouncedSearch, clientsTypeParam, clientsSubagentFilter]);

  useEffect(() => {
    const t = (searchParams.get("tab") || "").toLowerCase();
    if (validTabs.includes(t as AccountsSmartTab)) {
      setActiveTab(t as AccountsSmartTab);
    }
    const q = searchParams.get("search");
    if (q !== null) setSearch(q);
    const hc = searchParams.get("highlight_client");
    if (hc) {
      setHighlightedClientId(hc);
      const timer = setTimeout(() => setHighlightedClientId(null), 4500);
      return () => clearTimeout(timer);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const handleSelectTab = (tab: AccountsSmartTab) => {
    setActiveTab(tab);
    try {
      const url = new URL(window.location.href);
      if (tab === "all") url.searchParams.delete("tab");
      else url.searchParams.set("tab", tab);
      window.history.replaceState({}, "", url.pathname + (url.search ? `?${url.searchParams.toString()}` : ""));
    } catch {
      // ignore
    }
  };

  const loadClients = useCallback(async (force = false) => {
    const qs = new URLSearchParams();
    if (debouncedSearch) qs.set("search", debouncedSearch);
    if (clientsTypeParam === "individual") qs.set("client_type", "individual");
    if (clientsSubagentFilter !== "all") qs.set("subagent_filter", clientsSubagentFilter);
    qs.set("page", String(clientPage));
    qs.set("page_size", "100");
    const queryKey = qs.toString();
    if (!force && lastClientsQueryKeyRef.current === queryKey) {
      return;
    }

    const reqId = ++clientsReqIdRef.current;
    setLoadingClients(true);
    try {
      const res = await api<ClientsDossierResponse>(`/insights/clients?${queryKey}`);
      if (reqId !== clientsReqIdRef.current) return;
      lastClientsQueryKeyRef.current = queryKey;
      setClients(res.clients || []);
      if (res.pagination) setClientsPagination(res.pagination);
      if (res.summary) setClientsSummary(res.summary);
    } catch (err) {
      if (reqId === clientsReqIdRef.current) {
        toast(err instanceof Error ? err.message : "Failed to load client accounts", "error");
      }
    } finally {
      if (reqId === clientsReqIdRef.current) {
        setLoadingClients(false);
      }
    }
  }, [debouncedSearch, clientsTypeParam, clientsSubagentFilter, clientPage, toast]);

  const loadCompanies = useCallback(async (force = false) => {
    const qs = new URLSearchParams();
    if (debouncedSearch) qs.set("search", debouncedSearch);
    if (companiesSubagentFilter !== "all") {
      qs.set("subagent_filter", companiesSubagentFilter);
    }
    if (companiesOnlyCommercial) {
      qs.set("only_commercial", "true");
    }
    const queryStr = qs.toString();
    if (!force && lastCompaniesQueryKeyRef.current === queryStr) {
      return;
    }

    const reqId = ++companiesReqIdRef.current;
    setLoadingCompanies(true);
    try {
      const res = await api<CompanyFleetsResponse>(`/subagents/companies${queryStr ? `?${queryStr}` : ""}`);
      if (reqId !== companiesReqIdRef.current) return;
      lastCompaniesQueryKeyRef.current = queryStr;
      setCompaniesData(res);
    } catch (err) {
      if (reqId === companiesReqIdRef.current) {
        toast(err instanceof Error ? err.message : "Failed to load corporate fleets", "error");
      }
    } finally {
      if (reqId === companiesReqIdRef.current) {
        setLoadingCompanies(false);
      }
    }
  }, [debouncedSearch, companiesSubagentFilter, companiesOnlyCommercial, toast]);

  const refreshAll = useCallback(async () => {
    await Promise.all([loadClients(true), loadCompanies(true), reloadSubagents()]);
  }, [loadClients, loadCompanies, reloadSubagents]);

  useEffect(() => {
    if (!needsClientsList && clientsSummary !== null) return;
    void loadClients();
  }, [loadClients, needsClientsList, clientsSummary]);

  useEffect(() => {
    if (!needsCompaniesList && companiesData !== null) return;
    void loadCompanies();
  }, [loadCompanies, needsCompaniesList, companiesData]);

  const realtime = useRealtimeSync({
    scope: "clients",
    resourceId: "all",
    onRemoteUpdate: refreshAll,
  });

  const companies = useMemo(() => companiesData?.companies || [], [companiesData]);
  const unlinkedCommercial = companiesData?.unlinked_commercial_vehicles || [];
  const summary = companiesData?.summary;

  const inspectCompany = useMemo(
    () => (inspectCompanyId ? companies.find((c) => c.id === inspectCompanyId) || null : null),
    [companies, inspectCompanyId]
  );

  const filteredClients = useMemo(() => {
    return clients.filter((c) => {
      if (activeTab === "individuals" && c.client_type !== "individual") return false;
      if (activeTab === "unassigned") {
        const mode = c.subagent_mode || "unassigned";
        if (mode !== "unassigned") return false;
      } else if (channelFilter !== "all") {
        const mode = c.subagent_mode || "unassigned";
        if (channelFilter === "unassigned" && mode !== "unassigned") return false;
        if (channelFilter === "corporate" && mode !== "corporate") return false;
        if (channelFilter === "individual" && mode !== "individual") return false;
        if (
          !["unassigned", "corporate", "individual"].includes(channelFilter) &&
          c.subagent_id !== channelFilter
        ) {
          return false;
        }
      }
      return true;
    });
  }, [clients, activeTab, channelFilter]);

  const filteredSubagents = useMemo(() => {
    const q = debouncedSearch.toLowerCase();
    if (!q) return subagents;
    return subagents.filter((sa) =>
      [sa.name, sa.whatsapp_number, sa.phone, sa.email, sa.agency_group, sa.notes]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(q))
    );
  }, [subagents, debouncedSearch]);

  const openClientChannelAssign = (c: ClientDossierItem) => {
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
  };

  const unassignedCount =
    (summary?.unassigned_companies ?? 0) +
    unlinkedCommercial.length +
    (clientsSummary?.total_unassigned_individual_clients ?? 0);

  const smartTabs: Array<{ id: AccountsSmartTab; label: string; count?: number; alert?: boolean }> = [
    { id: "all", label: "All Clients", count: clientsSummary?.total_unique_clients ?? clientsPagination.total_clients ?? clients.length },
    { id: "corporate", label: "Corporate & Fleets", count: summary?.total_companies ?? companies.length },
    { id: "individuals", label: "Individuals", count: clientsSummary?.total_individual_clients ?? clients.filter((c) => c.client_type === "individual").length },
    { id: "subagents", label: "Subagents", count: subagents.length },
    {
      id: "unassigned",
      label: "Needs Assignment",
      count: unassignedCount,
      alert: unassignedCount > 0,
    },
  ];

  const renderClientDossiersCard = (sectionTitle?: string, emptyLabel?: string) => (
    <div className="rounded-xl border border-[#e5e5ea] bg-white overflow-hidden">
      {sectionTitle && (
        <div className="px-4 py-2.5 border-b border-[#e5e5ea] bg-[#fafafa] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-bold text-[#1b1717]">
            <UserCircle size={15} weight="bold" />
            <span>{sectionTitle}</span>
            <span className="rounded-full bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.2 text-[10px] font-mono text-[#6e6e73]">
              {clientsPagination.total_clients || filteredClients.length}
            </span>
          </div>
        </div>
      )}
      {loadingClients ? (
        <div className="flex h-48 items-center justify-center gap-2 text-xs text-[#6e6e73]">
          <CircleNotch size={18} className="animate-spin" />
          <span>Loading accounts directory...</span>
        </div>
      ) : filteredClients.length === 0 ? (
        <div className="p-10 text-center space-y-2.5">
          <Users size={28} className="mx-auto text-neutral-300" />
          <div className="text-sm font-bold text-[#1b1717]">{emptyLabel || "No Client Accounts Found"}</div>
          <p className="text-xs text-[#6e6e73]">
            Clients appear automatically when quotations or renewals are uploaded.
          </p>
          <Button
            size="sm"
            onClick={() => router.push("/upload?mode=comparison" as Route)}
            className="bg-[#1b1717] text-white"
          >
            New Quotation Deal
          </Button>
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="bg-[#f9f9fb] border-b border-[#e5e5ea] text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                <tr>
                  <th className="px-4 py-2.5">Account Name</th>
                  <th className="px-4 py-2.5">Entity</th>
                  <th className="px-4 py-2.5">ID / BRN &amp; Contact</th>
                  <th className="px-4 py-2.5">Vehicles</th>
                  <th className="px-4 py-2.5">Channel / Subagent</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#f2f2f7]">
                {filteredClients.map((c) => {
                  const isCorporate = c.client_type === "corporate";
                  const isSpot = highlightedClientId === c.client_id;
                  const canAssign = (isCorporate && Boolean(c.customer_account_id)) || Boolean(c.latest_tenure_id);
                  const matchedCompany = isCorporate && c.customer_account_id
                    ? companies.find((co) => co.id === c.customer_account_id)
                    : null;

                  return (
                    <tr
                      id={`client-row-${c.client_id}`}
                      key={c.client_id}
                      className={`hover:bg-[#fafafa] transition-colors ${
                        isSpot ? "bg-emerald-50/70" : ""
                      }`}
                    >
                      <td className="px-4 py-2.5 align-top max-w-[260px]">
                        <div className="font-bold text-[#1b1717] break-words line-clamp-2">{c.name}</div>
                        {c.coverage_preference_notes && (
                          <div className="text-[10.5px] text-[#6e6e73] mt-0.5 line-clamp-1">
                            Habit: {c.coverage_preference_notes}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-2.5 align-top whitespace-nowrap">
                        {isCorporate ? (
                          <span className="inline-flex items-center gap-1 rounded bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.5 text-[10px] font-bold text-[#1b1717]">
                            <Buildings size={11} weight="bold" />
                            Corporate
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded bg-sky-50 border border-sky-200 px-1.5 py-0.5 text-[10px] font-bold text-sky-900">
                            <UserCircle size={11} weight="bold" />
                            Individual
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 align-top text-[11px] text-[#6e6e73]">
                        {c.id_number && <div className="font-mono text-[#1b1717]">{c.id_number}</div>}
                        <div className="flex flex-wrap gap-2">
                          {c.phone && <span>{c.phone}</span>}
                          {c.email && <span>{c.email}</span>}
                          {!c.id_number && !c.phone && !c.email && <span>—</span>}
                        </div>
                      </td>
                      <td className="px-4 py-2.5 align-top whitespace-nowrap">
                        <span className="font-mono font-bold text-[#1b1717]">{c.active_vehicles_count}</span>
                        <span className="text-[10.5px] text-[#6e6e73] ml-1">
                          ({c.total_policies} term{c.total_policies === 1 ? "" : "s"})
                        </span>
                        {c.latest_expiry_month && (
                          <div className="text-[10px] text-[#6e6e73]">Latest: {c.latest_expiry_month}</div>
                        )}
                      </td>
                      <td className="px-4 py-2.5 align-top">
                        <SubagentBadgeButton
                          compact
                          mode={c.subagent_mode || "unassigned"}
                          subagentName={c.subagent_name}
                          whatsappNumber={c.subagent_whatsapp}
                          isBusinessAccount={isCorporate}
                          scope={isCorporate ? "company" : "vehicle"}
                          disabled={!canAssign}
                          onClick={() => openClientChannelAssign(c)}
                        />
                      </td>
                      <td className="px-4 py-2.5 align-top text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          {matchedCompany && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setInspectCompanyId(matchedCompany.id)}
                            >
                              Fleet →
                            </Button>
                          )}
                          {c.customer_account_id && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setEditingClient(c)}
                              title="Edit Customer Profile"
                            >
                              <PencilSimple size={14} />
                            </Button>
                          )}
                          {c.latest_tenure_id && (
                            <Link
                              href={`/comparison?tenure_id=${c.latest_tenure_id}` as Route}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-50 px-2 py-1 text-[11px] font-bold text-[#1b1717]"
                            >
                              <span>Matrix</span>
                              <ArrowSquareOut size={12} weight="bold" />
                            </Link>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {clientsPagination.total_pages > 1 && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e5e5ea] bg-[#fafafa] px-4 py-2.5 text-xs text-[#6e6e73]">
              <span>
                Page <strong className="text-[#1b1717]">{clientsPagination.page}</strong> of{" "}
                <strong className="text-[#1b1717]">{clientsPagination.total_pages}</strong> &middot;{" "}
                {clientsPagination.total_clients} clients
              </span>
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={clientPage <= 1 || loadingClients}
                  onClick={() => setClientPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={clientPage >= clientsPagination.total_pages || loadingClients}
                  onClick={() => setClientPage((p) => Math.min(clientsPagination.total_pages, p + 1))}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );

  return (
    <div className="grid w-full max-w-7xl mx-auto gap-4 pb-12">
      {/* Crisp Attio Header */}
      <header className="flex flex-wrap items-start justify-between gap-4 pb-3 border-b border-[#e5e5ea]">
        <div>
          <h1 className="font-[var(--font-manrope)] text-[22px] font-bold tracking-tight text-[#1b1717] flex items-center gap-2">
            <Users size={22} weight="bold" className="text-[#1b1717]" />
            <span>Clients &amp; Subagents</span>
          </h1>
          <p className="mt-0.5 text-xs text-[#6e6e73]">
            Manage individual clients, corporate fleets, and subagents in one place.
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
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setMergeOpen(true)}
            disabled={companies.length < 2}
            icon={<LinkSimple size={14} weight="bold" />}
          >
            Merge Duplicate
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setAddCompanyOpen(true)}
            icon={<Buildings size={14} weight="bold" />}
          >
            + Add Company
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setEditingSubagent(null);
              setSubagentModalOpen(true);
            }}
            icon={<UserCheck size={14} weight="bold" />}
          >
            + Add Subagent
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => router.push("/upload?mode=comparison" as Route)}
            icon={<Sparkle size={14} weight="bold" />}
            className="bg-[#1b1717] hover:bg-black text-white text-xs font-semibold"
          >
            New Deal
          </Button>
        </div>
      </header>

      {/* Hairline Smart Views Bar (Zero boxy KPI cards) */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e5e5ea]">
        <nav className="flex items-center gap-1 overflow-x-auto" aria-label="Clients and Subagents views">
          {smartTabs.map((tab) => {
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => handleSelectTab(tab.id)}
                className={`relative px-3 py-2 text-xs font-semibold whitespace-nowrap transition-colors cursor-pointer flex items-center gap-1.5 border-b-2 -mb-px ${
                  isActive
                    ? "border-[#1b1717] text-[#1b1717]"
                    : "border-transparent text-[#6e6e73] hover:text-[#1b1717]"
                }`}
              >
                <span>{tab.label}</span>
                {typeof tab.count === "number" && (
                  <span
                    className={`rounded-full px-1.5 py-0.2 text-[10px] font-mono font-bold ${
                      isActive
                        ? "bg-[#1b1717] text-white"
                        : tab.alert
                          ? "bg-amber-100 text-amber-900"
                          : "bg-neutral-100 text-[#6e6e73]"
                    }`}
                  >
                    {tab.count}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Unified Search & Channel Filter */}
        <div className="flex flex-wrap items-center gap-2 pb-2">
          <div className="relative w-64">
            <MagnifyingGlass size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#6e6e73]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={
                activeTab === "subagents"
                  ? "Search subagent name, WhatsApp..."
                  : "Search name, plate, IC/BRN..."
              }
              className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white pl-8 pr-3 py-1.5 text-xs text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
            />
          </div>

          {activeTab !== "subagents" && activeTab !== "unassigned" && (
            <select
              value={channelFilter}
              onChange={(e) => setChannelFilter(e.target.value)}
              className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1b1717]"
              aria-label="Filter by channel"
            >
              <option value="all">All Channels</option>
              <option value="corporate">Corporate (Direct)</option>
              <option value="individual">Individual (Direct)</option>
              <option value="unassigned">Unassigned Only</option>
              {subagents.map((sa) => (
                <option key={sa.id} value={sa.id}>
                  Subagent: {sa.name}
                </option>
              ))}
            </select>
          )}

          {activeTab === "corporate" && (
            <label className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1b1717] cursor-pointer">
              <input
                type="checkbox"
                checked={onlyCommercial}
                onChange={(e) => setOnlyCommercial(e.target.checked)}
                className="rounded border-neutral-300"
              />
              <span>Commercial Only</span>
            </label>
          )}
        </div>
      </div>

      {/* Unlinked Commercial Vehicles Inline Alert Strip (shown when relevant) */}
      {(activeTab === "corporate" || activeTab === "unassigned") && unlinkedCommercial.length > 0 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50/50 overflow-hidden">
          <div className="px-4 py-2.5 border-b border-amber-200 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <Truck size={16} weight="bold" className="text-amber-700" />
              <span className="font-bold text-[#1b1717]">
                Unlinked Commercial Vehicles ({unlinkedCommercial.length})
              </span>
              <span className="text-[11px] text-[#6e6e73] hidden sm:inline">
                Link commercial vehicles under a corporate account to share fleet settings
              </span>
            </div>
          </div>
          <div className="overflow-x-auto bg-white">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="bg-[#fafafa] border-b border-[#e5e5ea] text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                <tr>
                  <th className="px-3.5 py-2">Vehicle</th>
                  <th className="px-3.5 py-2">Current Owner</th>
                  <th className="px-3.5 py-2">Type</th>
                  <th className="px-3.5 py-2">Channel</th>
                  <th className="px-3.5 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#f2f2f7]">
                {unlinkedCommercial.map((veh) => (
                  <tr key={veh.id} className="hover:bg-[#fafafa]">
                    <td className="px-3.5 py-2 font-mono font-bold text-[#1b1717]">
                      {veh.vehicle_no}
                      {(veh.car_brand || veh.car_model) && (
                        <div className="font-sans font-normal text-[11px] text-[#6e6e73]">
                          {[veh.car_brand, veh.car_model].filter(Boolean).join(" ")}
                        </div>
                      )}
                    </td>
                    <td className="px-3.5 py-2 text-neutral-700">
                      {veh.current_customer_name || "Unassigned"}
                    </td>
                    <td className="px-3.5 py-2">
                      <Badge variant="warning">{veh.vehicle_type || "Commercial"}</Badge>
                    </td>
                    <td className="px-3.5 py-2">
                      <SubagentBadgeButton
                        compact
                        mode={veh.subagent_mode || "unassigned"}
                        subagentName={veh.subagent_name}
                      />
                    </td>
                    <td className="px-3.5 py-2 text-right whitespace-nowrap">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setLinkVehicleTarget(veh)}
                        icon={<LinkSimple size={13} weight="bold" />}
                      >
                        Assign to Company
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* VIEW A: Subagents Directory Table */}
      {activeTab === "subagents" ? (
        <div className="rounded-xl border border-[#e5e5ea] bg-white overflow-hidden">
          {filteredSubagents.length === 0 ? (
            <div className="p-10 text-center space-y-2.5">
              <UserCheck size={28} className="mx-auto text-neutral-300" />
              <div className="text-sm font-bold text-[#1b1717]">
                {debouncedSearch ? "No matching subagents" : "No subagents registered"}
              </div>
              <p className="text-xs text-[#6e6e73]">
                Subagents handle multiple corporate and individual clients, plus their own vehicles.
              </p>
              <Button
                size="sm"
                onClick={() => {
                  setEditingSubagent(null);
                  setSubagentModalOpen(true);
                }}
                icon={<Plus size={14} weight="bold" />}
              >
                Add Subagent
              </Button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead className="bg-[#f9f9fb] border-b border-[#e5e5ea] text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                  <tr>
                    <th className="px-4 py-2.5">Partner / Subagent</th>
                    <th className="px-4 py-2.5">WhatsApp</th>
                    <th className="px-4 py-2.5">Contact</th>
                    <th className="px-4 py-2.5">Portfolio</th>
                    <th className="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f2f7]">
                  {filteredSubagents.map((sa) => {
                    const waHref = normalizeWhatsAppHref(sa.whatsapp_number || sa.phone);
                    return (
                      <tr key={sa.id} className="hover:bg-[#fafafa] transition-colors">
                        <td className="px-4 py-2.5 align-top">
                          <div className="font-bold text-[#1b1717]">{sa.name}</div>
                          {sa.agency_group && (
                            <span className="inline-flex items-center gap-1 mt-0.5 text-[10px] font-semibold text-neutral-600 bg-neutral-100 px-1.5 py-0.5 rounded">
                              <Tag size={10} />
                              {sa.agency_group}
                            </span>
                          )}
                          {sa.notes && (
                            <div className="text-[11px] text-[#6e6e73] mt-0.5 line-clamp-1 max-w-xs">
                              {sa.notes}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-2.5 align-top whitespace-nowrap">
                          {sa.whatsapp_number ? (
                            waHref ? (
                              <a
                                href={waHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:underline bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded text-[11px]"
                              >
                                <WhatsappLogo size={13} weight="fill" />
                                {sa.whatsapp_number}
                              </a>
                            ) : (
                              <span className="font-mono">{sa.whatsapp_number}</span>
                            )
                          ) : (
                            <span className="text-neutral-400">—</span>
                          )}
                        </td>
                        <td className="px-4 py-2.5 align-top space-y-0.5 text-[11px] text-[#6e6e73]">
                          {sa.phone && (
                            <div className="flex items-center gap-1">
                              <Phone size={11} />
                              <span>{sa.phone}</span>
                            </div>
                          )}
                          {sa.email && (
                            <div className="flex items-center gap-1">
                              <Envelope size={11} />
                              <span>{sa.email}</span>
                            </div>
                          )}
                          {!sa.phone && !sa.email && <span className="text-neutral-400">—</span>}
                        </td>
                        <td className="px-4 py-2.5 align-top">
                          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                            <span className="rounded bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.5 font-semibold text-[#1b1717]">
                              {sa.companies_count ?? 0} companies
                            </span>
                            <span className="rounded bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.5 font-semibold text-[#1b1717]">
                              {sa.vehicles_count ?? 0} vehicles
                            </span>
                            <span className="text-[10.5px] text-[#6e6e73]">
                              ({sa.tenures_count ?? 0} terms)
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-2.5 align-top text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setInspectSubagentId(sa.id)}
                            >
                              Portfolio →
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setEditingSubagent(sa);
                                setSubagentModalOpen(true);
                              }}
                              title="Edit subagent"
                            >
                              <PencilSimple size={14} />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setDeleteSubagentTarget(sa)}
                              className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                              title="Remove subagent"
                            >
                              <Trash size={14} />
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : activeTab === "corporate" || activeTab === "unassigned" ? (
        /* VIEW B: Corporate Fleets + (on Needs Assignment) Unassigned Individual Clients */
        <div className="grid gap-4">
          {(activeTab === "corporate" || loadingCompanies || companies.length > 0 || filteredClients.length === 0) && (
            <div className="rounded-xl border border-[#e5e5ea] bg-white overflow-hidden">
              {activeTab === "unassigned" && (
                <div className="px-4 py-2.5 border-b border-[#e5e5ea] bg-[#fafafa] flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-bold text-[#1b1717]">
                    <Buildings size={15} weight="bold" />
                    <span>Corporate &amp; Fleet Accounts Pending Assignment</span>
                    <span className="rounded-full bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.2 text-[10px] font-mono text-[#6e6e73]">
                      {companies.length}
                    </span>
                  </div>
                </div>
              )}
              {loadingCompanies ? (
                <div className="flex h-48 items-center justify-center gap-2 text-xs text-[#6e6e73]">
                  <CircleNotch size={18} className="animate-spin" />
                  <span>Loading corporate fleet accounts...</span>
                </div>
              ) : companies.length === 0 ? (
                <div className="p-10 text-center space-y-2.5">
                  <Buildings size={28} className="mx-auto text-neutral-300" />
                  <div className="text-sm font-bold text-[#1b1717]">
                    {activeTab === "unassigned" ? "No companies pending assignment" : "No matching corporate accounts"}
                  </div>
                  <p className="text-xs text-[#6e6e73]">
                    Create a corporate account or clear search filters.
                  </p>
                  <Button size="sm" onClick={() => setAddCompanyOpen(true)} icon={<Plus size={14} weight="bold" />}>
                    Add Company
                  </Button>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead className="bg-[#f9f9fb] border-b border-[#e5e5ea] text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                      <tr>
                        <th className="px-4 py-2.5">Company / Fleet Account</th>
                        <th className="px-4 py-2.5">BRN &amp; Contact</th>
                        <th className="px-4 py-2.5">Fleet Size</th>
                        <th className="px-4 py-2.5">Channel / Subagent</th>
                        <th className="px-4 py-2.5 text-right">Inspect</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#f2f2f7]">
                      {companies.map((c) => (
                        <tr key={c.id} className="hover:bg-[#fafafa] transition-colors">
                          <td className="px-4 py-2.5 align-top">
                            <button
                              type="button"
                              onClick={() => setInspectCompanyId(c.id)}
                              className="font-bold text-[#1b1717] hover:underline text-left cursor-pointer"
                            >
                              {c.name}
                            </button>
                          </td>
                          <td className="px-4 py-2.5 align-top text-[11px] text-[#6e6e73]">
                            {c.id_number && <div className="font-mono text-[#1b1717]">{c.id_number}</div>}
                            <div className="flex flex-wrap gap-2">
                              {c.phone && <span>{c.phone}</span>}
                              {c.email && <span>{c.email}</span>}
                              {!c.id_number && !c.phone && !c.email && <span>—</span>}
                            </div>
                          </td>
                          <td className="px-4 py-2.5 align-top">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="inline-flex items-center gap-1 rounded bg-neutral-100 border border-[#e5e5ea] px-1.5 py-0.5 text-[11px] font-semibold text-[#1b1717]">
                                <Car size={11} weight="bold" />
                                {c.vehicles_count}
                              </span>
                              {c.commercial_vehicles_count > 0 && (
                                <Badge variant="warning">
                                  <Truck size={10} className="mr-1" />
                                  {c.commercial_vehicles_count} commercial
                                </Badge>
                              )}
                            </div>
                          </td>
                          <td className="px-4 py-2.5 align-top">
                            <SubagentBadgeButton
                              compact
                              mode={c.subagent_mode}
                              subagentName={c.subagent_name}
                              whatsappNumber={c.subagent_whatsapp}
                              isBusinessAccount={true}
                              scope="company"
                              onClick={() => {
                                setAssignTarget({
                                  companyId: c.id,
                                  companyName: c.name,
                                  companyVehiclesCount: c.vehicles_count,
                                  isBusinessAccount: true,
                                  currentMode: c.subagent_mode,
                                  currentSubagentId: c.subagent_id,
                                  currentScope: "company",
                                });
                                setAssignOpen(true);
                              }}
                            />
                          </td>
                          <td className="px-4 py-2.5 align-top text-right whitespace-nowrap">
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setInspectCompanyId(c.id)}
                            >
                              Inspect Fleet →
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {activeTab === "unassigned" &&
            renderClientDossiersCard(
              "Individual Clients Pending Assignment",
              "No individual clients pending assignment",
            )}
        </div>
      ) : (
        /* VIEW C: Unified All Accounts / Individuals Hairline Table */
        renderClientDossiersCard()
      )}

      {/* Slide-over Drawers */}
      <CompanyFleetDrawer
        company={inspectCompany}
        onClose={() => setInspectCompanyId(null)}
        onAssignChannel={(target) => {
          setAssignTarget(target);
          setAssignOpen(true);
        }}
      />

      <SubagentPortfolioDrawer
        subagentId={inspectSubagentId}
        onClose={() => setInspectSubagentId(null)}
      />

      {/* Unified Channel & Subagent Dialog */}
      <SubagentAssignDialog
        open={assignOpen}
        onOpenChange={setAssignOpen}
        target={assignTarget}
        subagents={subagents}
        onSubagentsChanged={reloadSubagents}
        onAssigned={refreshAll}
      />

      {/* Modals */}
      <EditCustomerModal
        client={editingClient}
        onClose={() => setEditingClient(null)}
        onSaved={refreshAll}
      />

      <AddCompanyModal
        open={addCompanyOpen}
        onOpenChange={setAddCompanyOpen}
        subagents={subagents}
        onCreated={async () => {
          await refreshAll();
        }}
      />

      <MergeCompaniesModal
        open={mergeOpen}
        onOpenChange={setMergeOpen}
        companies={companies}
        onMerged={refreshAll}
      />

      <LinkCommercialVehicleModal
        target={linkVehicleTarget}
        companies={companies}
        onClose={() => setLinkVehicleTarget(null)}
        onRequestNewCompany={() => setAddCompanyOpen(true)}
        onLinked={refreshAll}
      />

      <SubagentFormModal
        open={subagentModalOpen}
        onOpenChange={setSubagentModalOpen}
        editing={editingSubagent}
        onSaved={refreshAll}
      />

      <DeleteSubagentDialog
        target={deleteSubagentTarget}
        onClose={() => setDeleteSubagentTarget(null)}
        onDeleted={refreshAll}
      />
    </div>
  );
}
