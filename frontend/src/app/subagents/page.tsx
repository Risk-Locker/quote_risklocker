"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  Buildings,
  Car,
  Envelope,
  Eye,
  MagnifyingGlass,
  PencilSimple,
  Phone,
  Plus,
  Tag,
  Trash,
  UserCheck,
  WhatsappLogo,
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
import { normalizeWhatsAppHref, type SubagentItem } from "@/components/subagents/types";

interface SubagentDetail extends SubagentItem {
  companies: Array<{
    id: string;
    name: string;
    id_number: string | null;
    vehicles_count: number;
  }>;
  vehicles: Array<{
    id: string;
    vehicle_no: string;
    car_brand: string | null;
    car_model: string | null;
    customer_name: string | null;
    is_commercial: boolean;
  }>;
  tenures: Array<{
    id: string;
    vehicle_no: string;
    customer_name: string;
    expiry_month: string | null;
    coverage_end_date: string | null;
    stage: string;
    status: string;
  }>;
}

export default function SubagentsPage() {
  const { toast } = useToast();
  const [subagents, setSubagents] = useState<SubagentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  // Add / Edit modal
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<SubagentItem | null>(null);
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

  // Portfolio view modal
  const [portfolioOpen, setPortfolioOpen] = useState(false);
  const [portfolioLoading, setPortfolioLoading] = useState(false);
  const [portfolio, setPortfolio] = useState<SubagentDetail | null>(null);

  // Delete confirmation modal
  const [deleteTarget, setDeleteTarget] = useState<SubagentItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search.trim()), 250);
    return () => clearTimeout(t);
  }, [search]);

  const loadSubagents = useCallback(async () => {
    setLoading(true);
    try {
      const qs = debouncedSearch ? `?search=${encodeURIComponent(debouncedSearch)}` : "";
      const rows = await api<SubagentItem[]>(`/subagents${qs}`);
      setSubagents(Array.isArray(rows) ? rows : []);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load subagents", "error");
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, toast]);

  useEffect(() => {
    void loadSubagents();
  }, [loadSubagents]);

  const realtime = useRealtimeSync({
    scope: "subagents",
    resourceId: "all",
    onRemoteUpdate: () => loadSubagents(),
  });

  const totals = useMemo(() => {
    return subagents.reduce(
      (acc, item) => {
        acc.subagents += 1;
        acc.companies += item.companies_count || 0;
        acc.vehicles += item.vehicles_count || 0;
        acc.tenures += item.tenures_count || 0;
        return acc;
      },
      { subagents: 0, companies: 0, vehicles: 0, tenures: 0 }
    );
  }, [subagents]);

  const openCreateModal = () => {
    setEditing(null);
    setFormData({
      name: "",
      whatsapp_number: "",
      phone: "",
      email: "",
      agency_group: "",
      commission_rate: "0",
      notes: "",
    });
    setFormOpen(true);
  };

  const openEditModal = (sa: SubagentItem) => {
    setEditing(sa);
    setFormData({
      name: sa.name || "",
      whatsapp_number: sa.whatsapp_number || "",
      phone: sa.phone || "",
      email: sa.email || "",
      agency_group: sa.agency_group || "",
      commission_rate: String(sa.commission_rate ?? 0),
      notes: sa.notes || "",
    });
    setFormOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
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
      setFormOpen(false);
      await loadSubagents();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save subagent", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleOpenPortfolio = async (sa: SubagentItem) => {
    setPortfolioOpen(true);
    setPortfolioLoading(true);
    setPortfolio(null);
    try {
      const detail = await api<SubagentDetail>(`/subagents/${sa.id}`);
      setPortfolio(detail);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load portfolio", "error");
      setPortfolioOpen(false);
    } finally {
      setPortfolioLoading(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await api<{ ok: boolean; unlinked_open_tenures: number }>(
        `/subagents/${deleteTarget.id}`,
        { method: "DELETE" }
      );
      toast(
        `Removed ${deleteTarget.name} (${res.unlinked_open_tenures} open policy term(s) returned to Unassigned)`,
        "success"
      );
      setDeleteTarget(null);
      await loadSubagents();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to remove subagent", "error");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-6 pb-12">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-[var(--rl-black)] flex items-center gap-2.5">
              <UserCheck size={26} weight="bold" className="text-[var(--rl-red)]" />
              Subagents Directory
            </h1>
            <p className="text-xs text-[var(--rl-text-muted)] mt-1">
              Manage external subagents (name, WhatsApp &amp; optional contact details) and see assigned vehicles and companies. Internal only — never printed on quotations.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href={"/companies" as Route}>
              <Button variant="secondary" size="sm">
                <Buildings size={14} weight="bold" />
                Companies &amp; Fleets
              </Button>
            </Link>
            <Button size="sm" onClick={openCreateModal}>
              <Plus size={14} weight="bold" />
              Add Subagent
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

        {/* Summary metrics + search */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Card className="p-4">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Active Subagents
            </div>
            <div className="text-2xl font-bold text-[var(--rl-black)] mt-1">{totals.subagents}</div>
          </Card>
          <Card className="p-4">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Assigned Companies
            </div>
            <div className="text-2xl font-bold text-[var(--rl-black)] mt-1">{totals.companies}</div>
          </Card>
          <Card className="p-4">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Tracked Vehicles
            </div>
            <div className="text-2xl font-bold text-[var(--rl-black)] mt-1">{totals.vehicles}</div>
          </Card>
          <Card className="p-4">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Assigned Policy Terms
            </div>
            <div className="text-2xl font-bold text-[var(--rl-black)] mt-1">{totals.tenures}</div>
          </Card>
        </div>

        <div className="flex items-center justify-between gap-3">
          <div className="relative w-full max-w-md">
            <MagnifyingGlass
              size={15}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
            />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search subagent by name, WhatsApp, phone, group..."
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white pl-9 pr-3 py-2 text-xs text-[var(--rl-black)] focus:outline-none focus:ring-1 focus:ring-[var(--rl-black)]"
            />
          </div>
        </div>

        {/* Subagents list */}
        <Card className="overflow-hidden">
          {loading ? (
            <div className="p-10 text-center text-xs text-[var(--rl-text-muted)]">
              Loading subagents...
            </div>
          ) : subagents.length === 0 ? (
            <div className="p-12 text-center space-y-3">
              <UserCheck size={32} className="mx-auto text-neutral-300" />
              <div className="text-sm font-bold text-[var(--rl-black)]">
                {debouncedSearch ? "No matching subagents" : "No subagents yet"}
              </div>
              <p className="text-xs text-[var(--rl-text-muted)] max-w-md mx-auto">
                Add subagents here or create them inline whenever you click + Assign on a vehicle or company.
              </p>
              <Button size="sm" onClick={openCreateModal}>
                <Plus size={14} weight="bold" />
                Add First Subagent
              </Button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead className="bg-[var(--rl-bg)] border-b border-[var(--rl-border)] text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  <tr>
                    <th className="px-4 py-3">Subagent</th>
                    <th className="px-4 py-3">WhatsApp</th>
                    <th className="px-4 py-3">Other Contact</th>
                    <th className="px-4 py-3">Portfolio</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--rl-border)] bg-white">
                  {subagents.map((sa) => {
                    const waHref = normalizeWhatsAppHref(sa.whatsapp_number || sa.phone);
                    return (
                      <tr key={sa.id} className="hover:bg-[#fafafa] transition-colors">
                        <td className="px-4 py-3 align-top">
                          <div className="font-bold text-[var(--rl-black)] text-xs">{sa.name}</div>
                          {sa.agency_group && (
                            <div className="inline-flex items-center gap-1 mt-1 text-[10px] font-semibold text-neutral-600 bg-neutral-100 px-1.5 py-0.5 rounded-[var(--rl-radius-sm)]">
                              <Tag size={10} />
                              {sa.agency_group}
                            </div>
                          )}
                          {sa.notes && (
                            <div className="text-[11px] text-[var(--rl-text-muted)] mt-1 line-clamp-1 max-w-xs">
                              {sa.notes}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 align-top whitespace-nowrap">
                          {sa.whatsapp_number ? (
                            waHref ? (
                              <a
                                href={waHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1.5 font-semibold text-emerald-700 hover:underline bg-emerald-50 border border-emerald-200 px-2 py-1 rounded-[var(--rl-radius-sm)]"
                              >
                                <WhatsappLogo size={14} weight="fill" />
                                {sa.whatsapp_number}
                              </a>
                            ) : (
                              <span className="font-medium text-neutral-700">{sa.whatsapp_number}</span>
                            )
                          ) : (
                            <span className="text-neutral-400">—</span>
                          )}
                        </td>
                        <td className="px-4 py-3 align-top space-y-1 text-[11px] text-neutral-600">
                          {sa.phone && (
                            <div className="flex items-center gap-1.5">
                              <Phone size={12} className="text-neutral-400 shrink-0" />
                              <span>{sa.phone}</span>
                            </div>
                          )}
                          {sa.email && (
                            <div className="flex items-center gap-1.5">
                              <Envelope size={12} className="text-neutral-400 shrink-0" />
                              <span>{sa.email}</span>
                            </div>
                          )}
                          {!sa.phone && !sa.email && <span className="text-neutral-400">—</span>}
                        </td>
                        <td className="px-4 py-3 align-top">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="default">
                              <Buildings size={11} className="mr-1" />
                              {sa.companies_count ?? 0} companies
                            </Badge>
                            <Badge variant="default">
                              <Car size={11} className="mr-1" />
                              {sa.vehicles_count ?? 0} vehicles
                            </Badge>
                            <span className="text-[10px] text-[var(--rl-text-muted)]">
                              ({sa.tenures_count ?? 0} terms)
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-3 align-top text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => void handleOpenPortfolio(sa)}
                              title="View assigned companies & vehicles"
                            >
                              <Eye size={14} />
                              Portfolio
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => openEditModal(sa)}
                              title="Edit subagent"
                            >
                              <PencilSimple size={14} />
                              Edit
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setDeleteTarget(sa)}
                              className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                              title="Delete subagent"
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
        </Card>
      </div>

      {/* Add / Edit Dialog */}
      <Dialog
        open={formOpen}
        onOpenChange={setFormOpen}
        title={editing ? `Edit Subagent — ${editing.name}` : "Add Subagent"}
        description="Name and WhatsApp number are the main details. Phone, email, and other fields are optional."
        maxWidth="md"
      >
        <form onSubmit={handleSave} className="space-y-3 mt-3 text-xs">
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
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--rl-black)]"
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
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--rl-black)]"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                Phone (Optional)
              </label>
              <input
                type="text"
                value={formData.phone}
                onChange={(e) => setFormData((p) => ({ ...p, phone: e.target.value }))}
                placeholder="Alternative phone"
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                Email (Optional)
              </label>
              <input
                type="email"
                value={formData.email}
                onChange={(e) => setFormData((p) => ({ ...p, email: e.target.value }))}
                placeholder="name@example.com"
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                Agency / Group (Optional)
              </label>
              <input
                type="text"
                value={formData.agency_group}
                onChange={(e) => setFormData((p) => ({ ...p, agency_group: e.target.value }))}
                placeholder="Agency or team"
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
                Commission % (Optional)
              </label>
              <input
                type="number"
                min="0"
                max="100"
                step="0.5"
                value={formData.commission_rate}
                onChange={(e) => setFormData((p) => ({ ...p, commission_rate: e.target.value }))}
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-neutral-600 mb-1">
              Notes (Optional)
            </label>
            <textarea
              rows={2}
              value={formData.notes}
              onChange={(e) => setFormData((p) => ({ ...p, notes: e.target.value }))}
              placeholder="Any notes for internal staff..."
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-xs"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--rl-border)]">
            <Button type="button" variant="secondary" size="sm" onClick={() => setFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={saving}>
              {saving ? "Saving..." : editing ? "Save Changes" : "Create Subagent"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Portfolio Dialog */}
      <Dialog
        open={portfolioOpen}
        onOpenChange={setPortfolioOpen}
        title={portfolio ? `${portfolio.name} — Portfolio` : "Subagent Portfolio"}
        description={
          portfolio?.whatsapp_number
            ? `WhatsApp: ${portfolio.whatsapp_number}`
            : "Assigned corporate accounts, vehicles, and policy terms"
        }
        maxWidth="3xl"
      >
        {portfolioLoading ? (
          <div className="py-10 text-center text-xs text-[var(--rl-text-muted)]">
            Loading portfolio...
          </div>
        ) : portfolio ? (
          <div className="space-y-4 mt-3 max-h-[65vh] overflow-y-auto pr-1 text-xs">
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] p-3 border border-[var(--rl-border)]">
                <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Companies</div>
                <div className="text-lg font-bold text-[var(--rl-black)]">{portfolio.companies.length}</div>
              </div>
              <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] p-3 border border-[var(--rl-border)]">
                <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Vehicles</div>
                <div className="text-lg font-bold text-[var(--rl-black)]">{portfolio.vehicles.length}</div>
              </div>
              <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] p-3 border border-[var(--rl-border)]">
                <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Policy Terms</div>
                <div className="text-lg font-bold text-[var(--rl-black)]">{portfolio.tenures.length}</div>
              </div>
            </div>

            {portfolio.companies.length > 0 && (
              <div>
                <h4 className="text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-2">
                  Assigned Companies
                </h4>
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] divide-y divide-[var(--rl-border)]">
                  {portfolio.companies.map((c) => (
                    <div key={c.id} className="px-3 py-2 flex items-center justify-between gap-2 bg-white">
                      <div>
                        <div className="font-bold text-[var(--rl-black)]">{c.name}</div>
                        {c.id_number && (
                          <div className="text-[10px] font-mono text-[var(--rl-text-muted)]">{c.id_number}</div>
                        )}
                      </div>
                      <Badge variant="default">{c.vehicles_count} vehicle(s)</Badge>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-2">
                Assigned Vehicles ({portfolio.vehicles.length})
              </h4>
              {portfolio.vehicles.length === 0 ? (
                <div className="text-neutral-500 italic">No vehicles assigned yet.</div>
              ) : (
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] divide-y divide-[var(--rl-border)]">
                  {portfolio.vehicles.map((v) => (
                    <div key={v.id} className="px-3 py-2 flex items-center justify-between gap-2 bg-white">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-[var(--rl-black)]">{v.vehicle_no}</span>
                          {v.is_commercial && <Badge variant="warning">Commercial</Badge>}
                        </div>
                        <div className="text-[11px] text-[var(--rl-text-muted)]">
                          {[v.customer_name, v.car_brand, v.car_model].filter(Boolean).join(" · ") || "—"}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-neutral-600 mb-2">
                Recent Policy Terms ({portfolio.tenures.length})
              </h4>
              {portfolio.tenures.length === 0 ? (
                <div className="text-neutral-500 italic">No policy terms assigned yet.</div>
              ) : (
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] divide-y divide-[var(--rl-border)]">
                  {portfolio.tenures.slice(0, 25).map((t) => (
                    <div key={t.id} className="px-3 py-2 flex items-center justify-between gap-2 bg-white">
                      <div>
                        <div className="font-bold text-[var(--rl-black)]">
                          {t.customer_name}{" "}
                          <span className="font-mono font-semibold text-neutral-600">({t.vehicle_no})</span>
                        </div>
                        <div className="text-[10px] text-[var(--rl-text-muted)]">
                          Expiry: {t.expiry_month || t.coverage_end_date || "—"} · Stage: {t.stage}
                        </div>
                      </div>
                      <Link
                        href={`/comparison?tenure_id=${t.id}` as Route}
                        className="text-[11px] font-bold text-[var(--rl-red)] hover:underline shrink-0"
                      >
                        Open Comparison →
                      </Link>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : null}
      </Dialog>

      {/* Delete Confirmation Dialog */}
      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title={deleteTarget ? `Remove "${deleteTarget.name}"?` : "Remove Subagent"}
        description="Closed historical records keep their saved name snapshot. Any open companies, vehicles, or active policy terms will return to Unassigned."
        confirmLabel={deleting ? "Removing..." : "Remove Subagent"}
        confirmVariant="danger"
        loading={deleting}
        onConfirm={() => void handleConfirmDelete()}
        maxWidth="sm"
      >
        {deleteTarget && (
          <div className="rounded-[var(--rl-radius-sm)] bg-rose-50 border border-rose-200 p-3 text-xs text-rose-900 space-y-1">
            <div>
              Assigned companies: <strong>{deleteTarget.companies_count ?? 0}</strong>
            </div>
            <div>
              Assigned vehicles: <strong>{deleteTarget.vehicles_count ?? 0}</strong>
            </div>
            <div>
              Policy terms: <strong>{deleteTarget.tenures_count ?? 0}</strong>
            </div>
          </div>
        )}
      </Dialog>
    </AppShell>
  );
}
