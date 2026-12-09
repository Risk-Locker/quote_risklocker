"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  Buildings,
  Car,
  CaretDown,
  CaretRight,
  LinkSimple,
  MagnifyingGlass,
  Plus,
  Truck,
  UserCheck,
  WarningCircle,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Dialog } from "@/components/ui/dialog";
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
import type {
  CompanyFleetItem,
  UnlinkedCommercialVehicle,
} from "@/components/subagents/types";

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

export default function CompaniesPage() {
  const { toast } = useToast();
  const { subagents, reloadSubagents } = useSubagentDirectory(true);

  const [tab, setTab] = useState<"all" | "unassigned" | "commercial">("all");
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [subagentFilter, setSubagentFilter] = useState("all");

  const [data, setData] = useState<CompanyFleetsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [expandedCompanies, setExpandedCompanies] = useState<Record<string, boolean>>({});

  // Subagent assignment dialog state
  const [assignTarget, setAssignTarget] = useState<SubagentAssignTarget | null>(null);
  const [assignOpen, setAssignOpen] = useState(false);

  // Add company modal
  const [addCompanyOpen, setAddCompanyOpen] = useState(false);
  const [companyForm, setCompanyForm] = useState({
    name: "",
    id_number: "",
    phone: "",
    email: "",
    address: "",
    subagent_mode: "unassigned" as "unassigned" | "subagent" | "individual",
    subagent_id: "",
  });
  const [creatingCompany, setCreatingCompany] = useState(false);

  // Assign commercial vehicle to company dialog
  const [linkVehicleTarget, setLinkVehicleTarget] = useState<UnlinkedCommercialVehicle | null>(null);
  const [linkCompanyId, setLinkCompanyId] = useState("");
  const [inheritCompanySubagent, setInheritCompanySubagent] = useState(true);
  const [linkingVehicle, setLinkingVehicle] = useState(false);

  // Merge duplicate companies modal
  const [mergeOpen, setMergeOpen] = useState(false);
  const [mergeKeeperId, setMergeKeeperId] = useState("");
  const [mergeDupId, setMergeDupId] = useState("");
  const [mergePreview, setMergePreview] = useState<MergeCompaniesPreview | null>(null);
  const [mergePreviewLoading, setMergePreviewLoading] = useState(false);
  const [mergingCompanies, setMergingCompanies] = useState(false);
  const [mergeError, setMergeError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search.trim()), 250);
    return () => clearTimeout(t);
  }, [search]);

  const loadCompanies = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (debouncedSearch) qs.set("search", debouncedSearch);
      if (tab === "unassigned") {
        qs.set("subagent_filter", "unassigned");
      } else if (subagentFilter !== "all") {
        qs.set("subagent_filter", subagentFilter);
      }
      if (tab === "commercial") {
        qs.set("only_commercial", "true");
      }
      const queryStr = qs.toString();
      const res = await api<CompanyFleetsResponse>(
        `/subagents/companies${queryStr ? `?${queryStr}` : ""}`
      );
      setData(res);
      setExpandedCompanies((prev) => {
        if (Object.keys(prev).length > 0) return prev;
        const initial: Record<string, boolean> = {};
        for (const c of (res.companies || []).slice(0, 6)) {
          initial[c.id] = true;
        }
        return initial;
      });
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load companies & fleets", "error");
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, subagentFilter, tab, toast]);

  useEffect(() => {
    void loadCompanies();
  }, [loadCompanies]);

  const realtime = useRealtimeSync({
    scope: "subagents",
    resourceId: "all",
    onRemoteUpdate: async () => {
      await Promise.all([loadCompanies(), reloadSubagents()]);
    },
  });

  const handleCreateCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyForm.name.trim()) {
      toast("Company name is required", "error");
      return;
    }
    if (companyForm.subagent_mode === "subagent" && !companyForm.subagent_id) {
      toast("Select a subagent or switch assignment mode", "error");
      return;
    }
    setCreatingCompany(true);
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
          subagent_id:
            companyForm.subagent_mode === "subagent" ? companyForm.subagent_id : null,
        }),
      });
      toast(`Created company ${created.name}`, "success");
      setAddCompanyOpen(false);
      setCompanyForm({
        name: "",
        id_number: "",
        phone: "",
        email: "",
        address: "",
        subagent_mode: "unassigned",
        subagent_id: "",
      });
      await loadCompanies();
      if (linkVehicleTarget) {
        setLinkCompanyId(created.id);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to create company", "error");
    } finally {
      setCreatingCompany(false);
    }
  };

  const handleLinkVehicleToCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!linkVehicleTarget || !linkCompanyId) {
      toast("Select a target company first", "error");
      return;
    }
    setLinkingVehicle(true);
    try {
      const res = await api<{ ok: boolean; company_name: string; updated_open_tenures: number }>(
        `/subagents/companies/vehicles/${linkVehicleTarget.id}/assign-company`,
        {
          method: "PATCH",
          body: JSON.stringify({
            customer_id: linkCompanyId,
            inherit_company_subagent: inheritCompanySubagent,
          }),
        }
      );
      toast(
        `Linked ${linkVehicleTarget.vehicle_no} under ${res.company_name}`,
        "success"
      );
      setLinkVehicleTarget(null);
      setLinkCompanyId("");
      await loadCompanies();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to assign vehicle to company", "error");
    } finally {
      setLinkingVehicle(false);
    }
  };

  useEffect(() => {
    if (!mergeOpen || !mergeKeeperId || !mergeDupId || mergeKeeperId === mergeDupId) {
      setMergePreview(null);
      setMergeError(
        mergeOpen && mergeKeeperId && mergeDupId && mergeKeeperId === mergeDupId
          ? "Primary company and duplicate company must be different."
          : null
      );
      return;
    }
    let cancelled = false;
    setMergePreviewLoading(true);
    setMergeError(null);
    void api<MergeCompaniesPreview>("/subagents/companies/merge", {
      method: "POST",
      body: JSON.stringify({
        keeper_id: mergeKeeperId,
        duplicate_id: mergeDupId,
        dry_run: true,
      }),
    })
      .then((res) => {
        if (!cancelled) setMergePreview(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setMergePreview(null);
          setMergeError(err instanceof Error ? err.message : "Failed to preview merge");
        }
      })
      .finally(() => {
        if (!cancelled) setMergePreviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [mergeOpen, mergeKeeperId, mergeDupId]);

  const handleConfirmMergeCompanies = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mergeKeeperId || !mergeDupId || mergeKeeperId === mergeDupId) {
      setMergeError("Select two different companies to merge.");
      return;
    }
    setMergingCompanies(true);
    setMergeError(null);
    try {
      const res = await api<MergeCompaniesPreview & { merged?: boolean }>("/subagents/companies/merge", {
        method: "POST",
        body: JSON.stringify({
          keeper_id: mergeKeeperId,
          duplicate_id: mergeDupId,
          dry_run: false,
        }),
      });
      toast(`Merged duplicate into ${res.resulting_name}`, "success");
      setMergeOpen(false);
      setMergeKeeperId("");
      setMergeDupId("");
      setMergePreview(null);
      await loadCompanies();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to merge company accounts";
      setMergeError(msg);
      toast(msg, "error");
    } finally {
      setMergingCompanies(false);
    }
  };

  const companies = data?.companies || [];
  const unlinkedCommercial = data?.unlinked_commercial_vehicles || [];
  const summary = data?.summary;

  return (
    <AppShell>
      <div className="space-y-6 pb-12">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-[var(--rl-black)] flex items-center gap-2.5">
              <Buildings size={26} weight="bold" className="text-[var(--rl-red)]" />
              Companies &amp; Commercial Fleets
            </h1>
            <p className="text-xs text-[var(--rl-text-muted)] mt-1">
              Assign a company-wide Subagent to cascade across all vehicles under that company, override individual terms when needed, or group commercial vehicles under a company.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href={"/subagents" as Route}>
              <Button variant="secondary" size="sm">
                <UserCheck size={14} weight="bold" />
                Subagents Directory
              </Button>
            </Link>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setMergeError(null);
                setMergeOpen(true);
              }}
              disabled={companies.length < 2}
            >
              <LinkSimple size={14} weight="bold" />
              Merge Duplicate
            </Button>
            <Button size="sm" onClick={() => setAddCompanyOpen(true)}>
              <Plus size={14} weight="bold" />
              Add Company
            </Button>
          </div>
        </div>

        <RealtimePresenceBanner
          connected={realtime.connected}
          otherEditors={realtime.otherEditors}
          pendingUpdate={realtime.pendingUpdate}
          onRefreshNow={() => void realtime.refreshNow()}
          onDismissPending={realtime.dismissPendingUpdate}
        />

        {/* Summary Strip */}
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <Card className="p-3.5">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Companies
            </div>
            <div className="text-xl font-bold text-[var(--rl-black)] mt-1">
              {summary?.total_companies ?? 0}
            </div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Missing Subagent
            </div>
            <div className="text-xl font-bold text-amber-700 mt-1">
              {summary?.unassigned_companies ?? 0}
            </div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Fleet Vehicles
            </div>
            <div className="text-xl font-bold text-[var(--rl-black)] mt-1">
              {summary?.total_company_vehicles ?? 0}
            </div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Commercial Vehicles
            </div>
            <div className="text-xl font-bold text-[var(--rl-black)] mt-1">
              {summary?.total_commercial_vehicles ?? 0}
            </div>
          </Card>
          <Card className="p-3.5">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Unlinked Commercial
            </div>
            <div className="text-xl font-bold text-rose-700 mt-1">
              {summary?.unlinked_commercial_count ?? 0}
            </div>
          </Card>
        </div>

        {/* Filter Bar */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-white p-1 border border-[var(--rl-border)]">
            <button
              type="button"
              onClick={() => setTab("all")}
              className={`px-3 py-1.5 rounded-[var(--rl-radius-sm)] text-xs font-bold transition-colors cursor-pointer ${
                tab === "all"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-neutral-600 hover:text-[var(--rl-black)]"
              }`}
            >
              All Companies
            </button>
            <button
              type="button"
              onClick={() => setTab("unassigned")}
              className={`px-3 py-1.5 rounded-[var(--rl-radius-sm)] text-xs font-bold transition-colors cursor-pointer ${
                tab === "unassigned"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-neutral-600 hover:text-[var(--rl-black)]"
              }`}
            >
              Missing Subagent
            </button>
            <button
              type="button"
              onClick={() => setTab("commercial")}
              className={`px-3 py-1.5 rounded-[var(--rl-radius-sm)] text-xs font-bold transition-colors cursor-pointer ${
                tab === "commercial"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-neutral-600 hover:text-[var(--rl-black)]"
              }`}
            >
              Commercial Vehicles Only
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-64">
              <MagnifyingGlass
                size={14}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search company or plate..."
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white pl-8 pr-3 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--rl-black)]"
              />
            </div>
            {tab !== "unassigned" && (
              <select
                value={subagentFilter}
                onChange={(e) => setSubagentFilter(e.target.value)}
                className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--rl-black)]"
              >
                <option value="all">All Subagents</option>
                <option value="unassigned">Unassigned Only</option>
                <option value="individual">Individual (No Subagent)</option>
                {subagents.map((sa) => (
                  <option key={sa.id} value={sa.id}>
                    {sa.name}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        {/* Unlinked Commercial Vehicles section */}
        {unlinkedCommercial.length > 0 && (
          <Card className="p-4 border-amber-300 bg-amber-50/40 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Truck size={18} weight="bold" className="text-amber-700" />
                <div>
                  <h2 className="text-xs font-bold text-[var(--rl-black)]">
                    Unlinked Commercial Vehicles ({unlinkedCommercial.length})
                  </h2>
                  <p className="text-[11px] text-neutral-600">
                    These commercial vehicles are not yet grouped under a corporate company account. Assign them to a company to manage fleet subagents together.
                  </p>
                </div>
              </div>
            </div>
            <div className="overflow-x-auto rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white">
              <table className="w-full text-left text-xs border-collapse">
                <thead className="bg-[var(--rl-bg)] border-b border-[var(--rl-border)] text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  <tr>
                    <th className="px-3 py-2">Vehicle</th>
                    <th className="px-3 py-2">Current Name / Owner</th>
                    <th className="px-3 py-2">Type</th>
                    <th className="px-3 py-2">Current Subagent</th>
                    <th className="px-3 py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--rl-border)]">
                  {unlinkedCommercial.map((veh) => (
                    <tr key={veh.id} className="hover:bg-[#fafafa]">
                      <td className="px-3 py-2 font-mono font-bold text-[var(--rl-black)]">
                        {veh.vehicle_no}
                        {(veh.car_brand || veh.car_model) && (
                          <div className="font-sans font-normal text-[11px] text-[var(--rl-text-muted)]">
                            {[veh.car_brand, veh.car_model].filter(Boolean).join(" ")}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2 text-neutral-700">
                        {veh.current_customer_name || "Unassigned"}
                      </td>
                      <td className="px-3 py-2">
                        <Badge variant="warning">{veh.vehicle_type || "Commercial"}</Badge>
                      </td>
                      <td className="px-3 py-2">
                        {veh.subagent_mode === "individual" ? (
                          <Badge variant="default">Individual</Badge>
                        ) : veh.subagent_name ? (
                          <Badge variant="success">{veh.subagent_name}</Badge>
                        ) : (
                          <Badge variant="danger">Unassigned</Badge>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => {
                            setLinkVehicleTarget(veh);
                            setLinkCompanyId(companies[0]?.id || "");
                            setInheritCompanySubagent(true);
                          }}
                        >
                          <LinkSimple size={13} weight="bold" />
                          Assign to Company
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        {/* Corporate Fleet Cards */}
        {loading ? (
          <Card className="p-10 text-center text-xs text-[var(--rl-text-muted)]">
            Loading corporate accounts...
          </Card>
        ) : companies.length === 0 ? (
          <Card className="p-12 text-center space-y-3">
            <Buildings size={32} className="mx-auto text-neutral-300" />
            <div className="text-sm font-bold text-[var(--rl-black)]">
              No matching companies found
            </div>
            <p className="text-xs text-[var(--rl-text-muted)]">
              Create a corporate company account or adjust your filters to inspect commercial fleets.
            </p>
            <Button size="sm" onClick={() => setAddCompanyOpen(true)}>
              <Plus size={14} weight="bold" />
              Add Company
            </Button>
          </Card>
        ) : (
          <div className="space-y-4">
            {companies.map((company) => {
              const isExpanded = Boolean(expandedCompanies[company.id]);
              return (
                <Card key={company.id} className="overflow-hidden">
                  <div className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-3 bg-white">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedCompanies((prev) => ({
                            ...prev,
                            [company.id]: !isExpanded,
                          }))
                        }
                        className="mt-0.5 p-1 rounded hover:bg-[var(--rl-bg)] text-neutral-600 cursor-pointer"
                        aria-label={isExpanded ? "Collapse fleet" : "Expand fleet"}
                      >
                        {isExpanded ? <CaretDown size={15} weight="bold" /> : <CaretRight size={15} weight="bold" />}
                      </button>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-bold text-[var(--rl-black)] truncate">
                            {company.name}
                          </h3>
                          <Badge variant="default">
                            <Car size={11} className="mr-1" />
                            {company.vehicles_count} vehicle{company.vehicles_count === 1 ? "" : "s"}
                          </Badge>
                          {company.commercial_vehicles_count > 0 && (
                            <Badge variant="warning">
                              <Truck size={11} className="mr-1" />
                              {company.commercial_vehicles_count} commercial
                            </Badge>
                          )}
                        </div>
                        <div className="text-[11px] text-[var(--rl-text-muted)] mt-0.5 flex flex-wrap gap-3">
                          {company.id_number && <span className="font-mono">BRN: {company.id_number}</span>}
                          {company.phone && <span>Tel: {company.phone}</span>}
                          {company.email && <span>{company.email}</span>}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                        Company Subagent:
                      </span>
                      <SubagentBadgeButton
                        mode={company.subagent_mode}
                        subagentName={company.subagent_name}
                        whatsappNumber={company.subagent_whatsapp}
                        isBusinessAccount={true}
                        scope="company"
                        onClick={() => {
                          setAssignTarget({
                            companyId: company.id,
                            companyName: company.name,
                            companyVehiclesCount: company.vehicles_count,
                            isBusinessAccount: true,
                            currentMode: company.subagent_mode,
                            currentSubagentId: company.subagent_id,
                            currentScope: "company",
                          });
                          setAssignOpen(true);
                        }}
                      />
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="border-t border-[var(--rl-border)] bg-[#fafafa]">
                      {company.vehicles.length === 0 ? (
                        <div className="px-6 py-4 text-xs text-[var(--rl-text-muted)]">
                          No vehicles matched under this company filter.
                        </div>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs border-collapse">
                            <thead className="bg-[var(--rl-bg)] border-b border-[var(--rl-border)] text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                              <tr>
                                <th className="px-4 py-2">Vehicle</th>
                                <th className="px-4 py-2">Specs</th>
                                <th className="px-4 py-2">Latest Expiry</th>
                                <th className="px-4 py-2">Term Assignment</th>
                                <th className="px-4 py-2 text-right">Workspace</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[var(--rl-border)] bg-white">
                              {company.vehicles.map((v) => (
                                <tr key={v.id} className="hover:bg-[#fafafa]">
                                  <td className="px-4 py-2.5">
                                    <div className="flex items-center gap-1.5">
                                      <span className="font-mono font-bold text-[var(--rl-black)]">
                                        {v.vehicle_no}
                                      </span>
                                      {v.is_commercial && <Badge variant="warning">Commercial</Badge>}
                                    </div>
                                    {(v.car_brand || v.car_model) && (
                                      <div className="text-[11px] text-[var(--rl-text-muted)]">
                                        {[v.car_brand, v.car_model].filter(Boolean).join(" ")}
                                      </div>
                                    )}
                                  </td>
                                  <td className="px-4 py-2.5 text-[11px] text-neutral-600">
                                    {[v.vehicle_type, v.engine_cc ? `${v.engine_cc}cc` : null, v.manufacture_year]
                                      .filter(Boolean)
                                      .join(" · ") || "—"}
                                  </td>
                                  <td className="px-4 py-2.5 text-[11px] text-neutral-700">
                                    {v.latest_expiry_month || "—"}
                                  </td>
                                  <td className="px-4 py-2.5">
                                    <div className="flex items-center gap-2 flex-wrap">
                                      {v.latest_tenure_id ? (
                                        <SubagentBadgeButton
                                          compact
                                          mode={v.subagent_mode}
                                          subagentName={v.subagent_name}
                                          whatsappNumber={v.subagent_whatsapp}
                                          isBusinessAccount={true}
                                          scope={v.has_term_override ? "tenure" : "company"}
                                          onClick={() => {
                                            setAssignTarget({
                                              tenureId: v.latest_tenure_id,
                                              vehicleNo: v.vehicle_no,
                                              customerName: company.name,
                                              companyName: company.name,
                                              companyVehiclesCount: company.vehicles_count,
                                              isBusinessAccount: true,
                                              currentMode: v.subagent_mode,
                                              currentSubagentId: v.subagent_id,
                                              currentScope: v.has_term_override ? "tenure" : "company",
                                            });
                                            setAssignOpen(true);
                                          }}
                                        />
                                      ) : (
                                        <span className="text-[11px] text-neutral-500">
                                          {v.subagent_name || "Inherits company"}
                                        </span>
                                      )}
                                      {v.has_term_override ? (
                                        <span className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">
                                          <WarningCircle size={11} />
                                          Term Override
                                        </span>
                                      ) : company.subagent_mode !== "unassigned" ? (
                                        <span className="text-[10px] text-neutral-500">
                                          Company Default
                                        </span>
                                      ) : null}
                                    </div>
                                  </td>
                                  <td className="px-4 py-2.5 text-right whitespace-nowrap">
                                    {v.latest_tenure_id ? (
                                      <Link
                                        href={`/comparison?tenure_id=${v.latest_tenure_id}` as Route}
                                        className="font-bold text-[var(--rl-red)] hover:underline"
                                      >
                                        Comparison →
                                      </Link>
                                    ) : (
                                      <span className="text-neutral-400">—</span>
                                    )}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        )}
      </div>

      {/* Add Company Modal */}
      <Dialog
        open={addCompanyOpen}
        onOpenChange={setAddCompanyOpen}
        title="Add Corporate Company"
        description="Register a business account so commercial vehicles and future uploads share its default Subagent."
        maxWidth="md"
      >
        <form onSubmit={handleCreateCompany} className="space-y-3 mt-3 text-xs">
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
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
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
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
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
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                Subagent Mode
              </label>
              <select
                value={companyForm.subagent_mode}
                onChange={(e) =>
                  setCompanyForm((p) => ({
                    ...p,
                    subagent_mode: e.target.value as "unassigned" | "subagent" | "individual",
                  }))
                }
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              >
                <option value="unassigned">Unassigned (assign later)</option>
                <option value="subagent">Assign Stored Subagent</option>
                <option value="individual">Direct / Individual (No Subagent)</option>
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
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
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

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--rl-border)]">
            <Button type="button" variant="secondary" size="sm" onClick={() => setAddCompanyOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={creatingCompany}>
              {creatingCompany ? "Creating..." : "Create Company"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Link Unlinked Commercial Vehicle to Company Dialog */}
      <Dialog
        open={Boolean(linkVehicleTarget)}
        onOpenChange={(open) => {
          if (!open) setLinkVehicleTarget(null);
        }}
        title={
          linkVehicleTarget
            ? `Assign ${linkVehicleTarget.vehicle_no} to Company`
            : "Assign Commercial Vehicle"
        }
        description="Group this commercial vehicle under a corporate company account."
        maxWidth="md"
      >
        <form onSubmit={handleLinkVehicleToCompany} className="space-y-3 mt-3 text-xs">
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
              Target Company *
            </label>
            <div className="flex items-center gap-2">
              <select
                required
                value={linkCompanyId}
                onChange={(e) => setLinkCompanyId(e.target.value)}
                className="flex-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              >
                <option value="">-- Select Company --</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.vehicles_count} vehicles)
                  </option>
                ))}
              </select>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setAddCompanyOpen(true)}
              >
                <Plus size={13} />
                New
              </Button>
            </div>
          </div>

          <label className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2 cursor-pointer">
            <input
              type="checkbox"
              checked={inheritCompanySubagent}
              onChange={(e) => setInheritCompanySubagent(e.target.checked)}
              className="rounded border-neutral-300"
            />
            <span className="font-semibold text-[var(--rl-black)]">
              Inherit company&apos;s subagent onto this vehicle &amp; open policy terms
            </span>
          </label>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--rl-border)]">
            <Button type="button" variant="secondary" size="sm" onClick={() => setLinkVehicleTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={linkingVehicle || !linkCompanyId}>
              {linkingVehicle ? "Linking..." : "Assign to Company"}
            </Button>
          </div>
        </form>
      </Dialog>

      <SubagentAssignDialog
        open={assignOpen}
        onOpenChange={setAssignOpen}
        target={assignTarget}
        subagents={subagents}
        onSubagentsChanged={reloadSubagents}
        onAssigned={async () => {
          await loadCompanies();
        }}
      />

      {/* Merge Duplicate Company Accounts Dialog */}
      <Dialog
        open={mergeOpen}
        onOpenChange={(open) => {
          setMergeOpen(open);
          if (!open) {
            setMergeError(null);
            setMergePreview(null);
          }
        }}
        title="Merge Duplicate Company Accounts"
        description="Safely combine duplicate records by moving all vehicles, ledgers, sessions, and verification history onto one primary company account while preserving both New & Old SSM BRNs."
        maxWidth="md"
      >
        <form onSubmit={handleConfirmMergeCompanies} className="space-y-3 mt-3 text-xs">
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-1">
              Keep Primary Company *
            </label>
            <select
              required
              value={mergeKeeperId}
              onChange={(e) => setMergeKeeperId(e.target.value)}
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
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
              value={mergeDupId}
              onChange={(e) => setMergeDupId(e.target.value)}
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
            >
              <option value="">-- Select Duplicate Company to Remove --</option>
              {companies
                .filter((c) => c.id !== mergeKeeperId)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} {c.id_number ? `(${c.id_number})` : ""} · {c.vehicles_count} veh
                  </option>
                ))}
            </select>
          </div>

          {mergePreviewLoading && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-neutral-50 px-3 py-2 text-neutral-600">
              Checking vehicles, ledgers, and BRN compatibility...
            </div>
          )}

          {mergeError && (
            <div
              role="alert"
              className="rounded-[var(--rl-radius-sm)] border border-red-300 bg-red-50 px-3 py-2 text-red-900 font-medium"
            >
              {mergeError}
            </div>
          )}

          {mergePreview && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 space-y-2">
              {mergePreview.warning_distinct_companies && (
                <div className="flex items-start gap-2 rounded border border-amber-300 bg-amber-50 p-2 text-amber-950 font-semibold">
                  <WarningCircle size={16} weight="bold" className="shrink-0 mt-0.5 text-amber-700" />
                  <span>
                    Warning: These company names look like distinct businesses (&ldquo;{mergePreview.keeper_name}&rdquo; vs &ldquo;{mergePreview.duplicate_name}&rdquo;). Only merge if they are genuinely the same legal entity.
                  </span>
                </div>
              )}
              <div className="grid grid-cols-2 gap-2 text-[11px]">
                <div>
                  <span className="text-[var(--rl-text-muted)] block">Resulting Name:</span>
                  <span className="font-bold text-[var(--rl-black)]">{mergePreview.resulting_name}</span>
                </div>
                <div>
                  <span className="text-[var(--rl-text-muted)] block">Resulting BRNs:</span>
                  <span className="font-mono font-semibold text-[var(--rl-black)]">
                    New: {mergePreview.resulting_new_brn || "—"} | Old: {mergePreview.resulting_old_brn || "—"}
                  </span>
                </div>
              </div>
              <div className="text-[11px] text-neutral-700 pt-1 border-t border-[var(--rl-border)]">
                Will re-link <strong>{mergePreview.vehicles_to_move}</strong> vehicle(s),{" "}
                <strong>{mergePreview.tenures_to_move}</strong> ledger(s),{" "}
                <strong>{mergePreview.sessions_to_move}</strong> session(s), and{" "}
                <strong>{mergePreview.findings_to_move}</strong> verification record(s).
              </div>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--rl-border)]">
            <Button type="button" variant="secondary" size="sm" onClick={() => setMergeOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              disabled={mergingCompanies || mergePreviewLoading || !mergePreview}
            >
              {mergingCompanies ? "Merging..." : "Confirm Merge"}
            </Button>
          </div>
        </form>
      </Dialog>
    </AppShell>
  );
}
