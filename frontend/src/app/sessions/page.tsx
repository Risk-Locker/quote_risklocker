"use client";

import React, { Suspense, useState, useEffect, useCallback, useMemo } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import type { Route } from "next";
import {
  Car,
  ClockCounterClockwise,
  MagnifyingGlass,
  Columns,
  ArrowsClockwise,
  ArrowSquareOut,
  FilePdf,
  ArrowRight,
  ShieldCheck,
  Plus,
  Flask,
  Trash,
  FileText,
  CaretLeft,
  CaretRight,
  FunnelSimple,
  X,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { MALAYSIA_TIME_ZONE, formatMalaysiaDateTime } from "@/lib/date-format";
import { getVehicleDisplayName } from "@/lib/vehicle-utils";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { RealtimePresenceBanner } from "@/components/realtime/RealtimePresenceBanner";
import { OpenInNewTabToggle, useOpenInNewTabPreference } from "@/hooks/useOpenInNewTabPreference";
import { DeepRedetectProgressBanner } from "@/components/redetect/DeepRedetectProgressBanner";
import { useDeepRedetect } from "@/components/redetect/useDeepRedetect";
import { StagingBatchesTab } from "@/components/sessions/StagingBatchesTab";
import { AssignLedgerModal } from "@/components/sessions/AssignLedgerModal";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import {
  SubagentAssignDialog,
  type SubagentAssignTarget,
} from "@/components/subagents/SubagentAssignDialog";
import { useSubagentDirectory } from "@/components/subagents/useSubagentDirectory";
import { useSubagentWorkspaceGate } from "@/components/subagents/useSubagentWorkspaceGate";
import type { SubagentAssignmentState } from "@/components/subagents/types";

interface SessionItem {
  id: string;
  owner_id?: string;
  is_test: boolean;
  created_by?: string;
  created_by_email?: string;
  last_edited_by?: string | null;
  last_edited_by_name?: string | null;
  last_edited_by_email?: string | null;
  last_edited_at?: string | null;
  uploaded_file_id?: string | null;
  draft_id?: string | null;
  template_id?: string | null;
  template_name?: string | null;
  tenure_id?: string | null;
  customer_id?: string | null;
  tracked_vehicle_id?: string | null;
  detected_company?: string | null;
  quotation_ref?: string | null;
  filename?: string | null;
  status: string;
  draft_status?: string | null;
  document_type?: string | null;
  is_referred_case?: boolean;
  needs_ledger_assignment?: boolean;
  unassigned_reason?: string | null;
  converted_from_image?: boolean;
  policy_number?: string | null;
  insured_name?: string | null;
  vehicle_plate?: string | null;
  chassis_no?: string | null;
  vehicle_model?: string | null;
  total_premium?: string | null;
  quotation_status?: string;
  coverage_start_date?: string | null;
  coverage_end_date?: string | null;
  subagent?: SubagentAssignmentState | null;
  created_at: string;
  updated_at: string;
}

interface StaffOption {
  id: string;
  name: string;
  email: string;
}

interface TabCounts {
  all: number;
  live: number;
  quotations: number;
  covernotes: number;
  unassigned?: number;
  test: number;
  staging_batches?: number;
}

type ActiveTab = "all" | "live" | "quotation" | "covernote" | "unassigned" | "test" | "batches";
type SortOption = "date_desc" | "edited_desc" | "vehicle" | "ref_desc";

const PAGE_SIZE = 50;

function formatRelativeOrExactDate(dateStr?: string | null): { relative: string; exact: string; bucket: string } {
  if (!dateStr) return { relative: "—", exact: "—", bucket: "Earlier" };
  try {
    const dt = new Date(dateStr);
    if (isNaN(dt.getTime())) return { relative: dateStr, exact: dateStr, bucket: "Earlier" };
    const now = new Date();
    const diffSec = Math.max(0, Math.floor((now.getTime() - dt.getTime()) / 1000));

    let relative = "";
    if (diffSec < 60) relative = "Just now";
    else if (diffSec < 3600) relative = `${Math.floor(diffSec / 60)}m ago`;
    else if (diffSec < 86400) relative = `${Math.floor(diffSec / 3600)}h ago`;
    else if (diffSec < 86400 * 7) relative = `${Math.floor(diffSec / 86400)}d ago`;

    const exact = formatMalaysiaDateTime(dt, dateStr);

    const dayKeyFmt = new Intl.DateTimeFormat("en-CA", {
      timeZone: MALAYSIA_TIME_ZONE,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
    const todayStr = dayKeyFmt.format(now);
    const yestStr = dayKeyFmt.format(new Date(now.getTime() - 86400_000));
    const dtDayKey = dayKeyFmt.format(dt);

    let bucket = "Earlier";
    if (dtDayKey === todayStr) bucket = "Today";
    else if (dtDayKey === yestStr) bucket = "Yesterday";
    else if (diffSec < 86400 * 7) bucket = "Earlier This Week";

    return { relative: relative || exact, exact, bucket };
  } catch {
    return { relative: dateStr, exact: dateStr, bucket: "Earlier" };
  }
}

function SessionsPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const { subagents, reloadSubagents } = useSubagentDirectory(true);
  const { requireSubagentBeforeWorkspace } = useSubagentWorkspaceGate();
  const [subagentModalOpen, setSubagentModalOpen] = useState(false);
  const [subagentTarget, setSubagentTarget] = useState<SubagentAssignTarget | null>(null);
  const [subagentGateMessage, setSubagentGateMessage] = useState<string | null>(null);
  const [pendingWorkspaceNav, setPendingWorkspaceNav] = useState<{
    url: string;
    newTab: boolean;
  } | null>(null);
  const initialTab = searchParams.get("tab") === "batches" ? "batches" : "all";
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [tabCounts, setTabCounts] = useState<TabCounts>({
    all: 0,
    live: 0,
    quotations: 0,
    covernotes: 0,
    unassigned: 0,
    test: 0,
    staging_batches: 0,
  });
  const [assignModalSession, setAssignModalSession] = useState<SessionItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [activeTab, setActiveTab] = useState<ActiveTab>(initialTab);
  const [sortBy, setSortBy] = useState<SortOption>("date_desc");
  const [staffFilter, setStaffFilter] = useState<string>("all");
  const [companyFilter, setCompanyFilter] = useState<string>("all");
  const [staffOptions, setStaffOptions] = useState<StaffOption[]>([]);
  const [companyOptions, setCompanyOptions] = useState<string[]>([]);
  const [page, setPage] = useState(0);
  const [redetectingId, setRedetectingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SessionItem | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [purgeDialogOpen, setPurgeDialogOpen] = useState(false);
  const [purgingSandbox, setPurgingSandbox] = useState(false);
  const { openInNewTab, setOpenInNewTab } = useOpenInNewTabPreference();

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search.trim());
      setPage(0);
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);

  const fetchSessions = useCallback(async () => {
    try {
      setLoading(true);
      const params = new URLSearchParams();
      params.set("limit", String(PAGE_SIZE));
      params.set("offset", String(page * PAGE_SIZE));
      params.set("sort_by", sortBy);
      if (debouncedSearch) params.set("search", debouncedSearch);
      if (activeTab !== "all" && activeTab !== "batches") params.set("type_filter", activeTab);
      if (staffFilter !== "all") params.set("staff_id", staffFilter);
      if (companyFilter !== "all") params.set("company", companyFilter);

      const res = await api<{
        sessions: SessionItem[];
        total: number;
        tab_counts?: TabCounts;
        filter_options?: { staff?: StaffOption[]; companies?: string[] };
      }>(`/sessions?${params.toString()}`);

      setSessions(res.sessions || []);
      setTotalCount(res.total || 0);
      if (res.tab_counts) setTabCounts(res.tab_counts);
      if (res.filter_options?.staff?.length) setStaffOptions(res.filter_options.staff);
      if (res.filter_options?.companies?.length) setCompanyOptions(res.filter_options.companies);
    } catch (err) {
      console.error("Failed to load sessions:", err);
      setSessions([]);
      setTotalCount(0);
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, activeTab, sortBy, staffFilter, companyFilter, page]);

  useEffect(() => {
    fetchSessions();
  }, [fetchSessions]);

  const realtime = useRealtimeSync({
    scope: "sessions",
    resourceId: "all",
    onRemoteUpdate: () => fetchSessions(),
  });

  const deepRedetect = useDeepRedetect({
    onCompleted: async (completedJob) => {
      setRedetectingId(null);
      const changedCount = (completedJob.result_summary?.changed_fields as string[] | undefined)?.length || 0;
      toast(
        changedCount > 0
          ? `Deep re-detected quotation (${changedCount} field(s) updated).`
          : "Deep re-detection completed and verified.",
        "success"
      );
      await fetchSessions();
    },
    onCancelled: () => {
      setRedetectingId(null);
      toast("Re-detection cancelled safely.", "info");
    },
    onFailed: (msg) => {
      setRedetectingId(null);
      toast("Re-detection failed: " + msg, "error");
    },
  });

  const handleRedetectSession = async (sessionId: string) => {
    setRedetectingId(sessionId);
    try {
      await deepRedetect.startSessionRedetect(sessionId);
    } catch (err: any) {
      toast("Re-detection failed: " + (err?.message || "Server error"), "error");
      setRedetectingId(null);
    }
  };

  const handlePurgeTestSandbox = async () => {
    setPurgingSandbox(true);
    try {
      const res = await api<{ status: string; purged_count: number }>("/sessions/test-sandbox/purge", {
        method: "POST",
      });
      toast(`Cleared ${res?.purged_count || 0} test sandbox session(s) to Trash.`, "success");
      setPurgeDialogOpen(false);
      setPage(0);
      await fetchSessions();
    } catch (err: any) {
      toast("Failed to clear test sandbox: " + (err?.message || "Server error"), "error");
    } finally {
      setPurgingSandbox(false);
    }
  };

  const groupedSessions = useMemo(() => {
    if (sortBy !== "date_desc" && sortBy !== "edited_desc") {
      return [{ label: "Matching Sessions", items: sessions }];
    }
    const groups: Array<{ label: string; items: SessionItem[] }> = [];
    const map = new Map<string, SessionItem[]>();
    for (const item of sessions) {
      const refDate = sortBy === "edited_desc" ? (item.last_edited_at || item.created_at) : item.created_at;
      const { bucket } = formatRelativeOrExactDate(refDate);
      if (!map.has(bucket)) {
        const arr: SessionItem[] = [];
        map.set(bucket, arr);
        groups.push({ label: bucket, items: arr });
      }
      map.get(bucket)!.push(item);
    }
    return groups;
  }, [sessions, sortBy]);

  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  return (
    <AppShell>
      <div className="max-w-[1440px] mx-auto px-4 sm:px-6 py-6 space-y-5">
        {/* Header Bar */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-[var(--rl-border)] pb-4">
          <div>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mb-1">
              <ClockCounterClockwise size={15} weight="bold" />
              <span>Upload Activity &amp; Session Log</span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-[var(--rl-text-strong)]">
              Recent Uploads &amp; Quotations
            </h1>
            <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
              Chronological feed of every uploaded quotation, issued cover note, and isolated sandbox test session.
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

          <div className="flex items-center gap-2 flex-wrap">
            {activeTab === "test" && tabCounts.test > 0 ? (
              <Button
                type="button"
                variant="danger"
                size="sm"
                icon={<Trash size={14} weight="bold" />}
                onClick={() => setPurgeDialogOpen(true)}
              >
                Empty Sandbox ({tabCounts.test})
              </Button>
            ) : null}
            <OpenInNewTabToggle checked={openInNewTab} onChange={setOpenInNewTab} />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              icon={<ArrowsClockwise size={14} weight="bold" className={loading ? "animate-spin" : ""} />}
              onClick={() => fetchSessions()}
            >
              Refresh
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              icon={<Plus size={14} weight="bold" />}
              onClick={() => router.push("/upload" as Route)}
            >
              Upload New PDF
            </Button>
          </div>
        </div>

        {/* Sandbox Isolation Notice when viewing Test Sessions */}
        {activeTab === "test" && (
          <Card className="p-4 border border-amber-300 bg-amber-50/70 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-start gap-3">
              <div className="size-8 rounded-[var(--rl-radius-sm)] bg-amber-600 text-white flex items-center justify-center shrink-0 mt-0.5">
                <Flask size={17} weight="fill" />
              </div>
              <div>
                <h2 className="text-xs font-bold uppercase tracking-wider text-amber-950">
                  Isolated Test Sandbox Dump (Zero Ledger Contamination)
                </h2>
                <p className="text-xs text-amber-900 mt-0.5">
                  Sessions uploaded in Test Mode use <code className="font-mono font-bold">TEST-RL</code> references and are strictly blocked from creating or modifying Monthly Renewal Ledger rows, Customer Records, or Vehicle Tracking.
                </p>
              </div>
            </div>
            {tabCounts.test > 0 && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                icon={<Trash size={13} weight="bold" />}
                onClick={() => setPurgeDialogOpen(true)}
                className="shrink-0 border-amber-300 text-amber-950 hover:bg-amber-100"
              >
                Clear All Test Sessions
              </Button>
            )}
          </Card>
        )}

        <DeepRedetectProgressBanner
          job={deepRedetect.job}
          elapsedSeconds={deepRedetect.elapsedSeconds}
          cancelling={deepRedetect.cancelling}
          onCancel={() => void deepRedetect.cancelRedetect()}
          onDismiss={deepRedetect.dismissBanner}
        />

        {/* Filter Tabs & Search/Sort Controls */}
        <div className="flex flex-col gap-3">
          <div
            role="tablist"
            aria-label="Session categories"
            className="flex flex-wrap items-center gap-1 bg-white p-1 rounded-[var(--rl-radius)] border border-[var(--rl-border)] shadow-2xs w-fit max-w-full"
          >
            {(
              [
                { key: "all", label: "All Uploads", count: tabCounts.all },
                { key: "live", label: "Live Production", count: tabCounts.live },
                { key: "quotation", label: "Quotations", count: tabCounts.quotations },
                { key: "covernote", label: "Cover Notes", count: tabCounts.covernotes },
                { key: "unassigned", label: "Needs Ledger", count: tabCounts.unassigned ?? 0 },
                { key: "test", label: "Test Sandbox", count: tabCounts.test },
                { key: "batches", label: "Staging Batches", count: tabCounts.staging_batches ?? 0 },
              ] as Array<{ key: ActiveTab; label: string; count: number }>
            ).map((tab) => {
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => {
                    setActiveTab(tab.key);
                    setPage(0);
                  }}
                  className={`shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--rl-radius-sm)] text-xs font-semibold transition-all cursor-pointer whitespace-nowrap ${
                    isActive
                      ? "bg-[var(--rl-black)] text-white shadow-2xs"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:bg-neutral-100"
                  }`}
                >
                  <span className="shrink-0">{tab.label}</span>
                  <span
                    className={`shrink-0 px-1.5 py-0.5 rounded-[4px] font-mono tabular-nums text-[10px] font-bold leading-none ${
                      isActive ? "bg-white/20 text-white" : "bg-neutral-100 text-[var(--rl-text-muted)]"
                    }`}
                  >
                    {tab.count}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Search & Dropdown Filters */}
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Sort sessions"
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value as SortOption);
                setPage(0);
              }}
              className="h-9 px-2.5 text-xs font-semibold rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)] cursor-pointer"
            >
              <option value="date_desc">Sort: Newest Uploaded First</option>
              <option value="edited_desc">Sort: Recently Edited First</option>
              <option value="vehicle">Sort: Vehicle Plate (A–Z)</option>
              <option value="ref_desc">Sort: Quotation Reference</option>
            </select>

            <select
              aria-label="Filter by insurer"
              value={companyFilter}
              onChange={(e) => {
                setCompanyFilter(e.target.value);
                setPage(0);
              }}
              className="h-9 px-2.5 text-xs font-semibold rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)] cursor-pointer"
            >
              <option value="all">All Insurers</option>
              {companyOptions.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by staff member"
              value={staffFilter}
              onChange={(e) => {
                setStaffFilter(e.target.value);
                setPage(0);
              }}
              className="h-9 px-2.5 text-xs font-semibold rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)] cursor-pointer"
            >
              <option value="all">All Staff</option>
              {staffOptions.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>

            <div className="relative w-full sm:w-64">
              <MagnifyingGlass
                size={14}
                weight="bold"
                className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search plate, client, insurer, ref..."
                className="w-full h-9 pl-8 pr-7 text-xs rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)]"
              />
              {search ? (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  aria-label="Clear search"
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                >
                  <X size={13} weight="bold" />
                </button>
              ) : null}
            </div>
          </div>
        </div>

        {/* Sessions Stream or Staging Batches */}
        {activeTab === "batches" ? (
          <StagingBatchesTab searchQuery={debouncedSearch} />
        ) : loading ? (
          <Card className="p-14 text-center text-xs text-[var(--rl-text-muted)]">
            <ArrowsClockwise size={22} className="animate-spin mx-auto mb-2 text-[var(--rl-text-muted)]" />
            <span>Loading recent uploads...</span>
          </Card>
        ) : sessions.length === 0 ? (
          <Card className="p-14 text-center flex flex-col items-center justify-center gap-3">
            <div className="size-11 rounded-[var(--rl-radius)] bg-neutral-100 text-[var(--rl-text-strong)] flex items-center justify-center">
              <FunnelSimple size={22} weight="bold" />
            </div>
            <h3 className="text-sm font-bold text-[var(--rl-text-strong)]">No Matching Sessions Found</h3>
            <p className="text-xs text-[var(--rl-text-muted)] max-w-sm">
              {debouncedSearch || companyFilter !== "all" || staffFilter !== "all"
                ? "No uploads match your active filters. Clear the filters to view all recent uploads."
                : activeTab === "test"
                ? "The Test Sandbox Dump is clean. Enable 'Test Upload Mode' when uploading a PDF to test without touching live records."
                : "Upload a quotation or policy schedule PDF to get started."}
            </p>
            {(debouncedSearch || companyFilter !== "all" || staffFilter !== "all") && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setSearch("");
                  setCompanyFilter("all");
                  setStaffFilter("all");
                }}
              >
                Reset Filters
              </Button>
            )}
          </Card>
        ) : (
          <div className="space-y-5">
            {groupedSessions.map((group) => (
              <div key={group.label} className="space-y-2">
                <div className="sticky top-0 z-10 flex items-center justify-between bg-[var(--rl-bg)]/95 backdrop-blur-xs py-1.5 px-1">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                    {group.label}
                  </span>
                  <span className="text-[11px] font-mono text-[var(--rl-text-muted)]">
                    {group.items.length} {group.items.length === 1 ? "session" : "sessions"}
                  </span>
                </div>

                <div className="divide-y divide-[var(--rl-border)] rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white shadow-2xs overflow-hidden">
                  {group.items.map((s) => {
                    const vehicleDisplay = getVehicleDisplayName(s.vehicle_plate, s.chassis_no);
                    const isBlank = vehicleDisplay === "No Plate (Blank)";
                    const isCoverNote = s.document_type === "covernote";
                    const timeInfo = formatRelativeOrExactDate(s.created_at);

                    return (
                      <div
                        key={s.id}
                        className="p-3.5 hover:bg-neutral-50/80 transition-colors flex flex-col xl:flex-row xl:items-center justify-between gap-3"
                      >
                        {/* Left: Plate, Client & Upload Timestamp */}
                        <div className="flex items-start gap-3 min-w-0 flex-1">
                          <div className="size-9 rounded-[var(--rl-radius-sm)] bg-neutral-100 border border-[var(--rl-border)] flex items-center justify-center text-[var(--rl-text-strong)] shrink-0 mt-0.5">
                            {s.is_test ? (
                              <Flask size={18} weight="bold" className="text-amber-700" />
                            ) : isCoverNote ? (
                              <ShieldCheck size={18} weight="bold" className="text-emerald-700" />
                            ) : (
                              <Car size={18} weight="bold" />
                            )}
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span
                                className={`font-mono font-bold text-sm ${
                                  isBlank ? "text-[var(--rl-text-muted)] italic" : "text-[var(--rl-text-strong)]"
                                }`}
                              >
                                {vehicleDisplay}
                              </span>
                              {s.is_test ? (
                                <Badge variant="warning">Sandbox Test</Badge>
                              ) : isCoverNote ? (
                                <Badge variant="success">Cover Note</Badge>
                              ) : (
                                <Badge variant="default">Quotation</Badge>
                              )}
                              {s.is_referred_case && (
                                <span
                                  className="rounded bg-amber-100 text-amber-950 border border-amber-300 px-1.5 py-0.5 text-[10px] font-bold uppercase"
                                  title="Referred Case (Ref): pricing-only, never alters ledger identity"
                                >
                                  REF
                                </span>
                              )}
                              {s.needs_ledger_assignment && !s.tenure_id && (
                                <span
                                  className="rounded bg-rose-100 text-rose-900 border border-rose-300 px-1.5 py-0.5 text-[10px] font-bold"
                                  title={s.unassigned_reason || "This upload needs to be assigned to an existing or new ledger."}
                                >
                                  Needs Ledger
                                </span>
                              )}
                              {s.detected_company && (
                                <span className="text-[11px] font-bold text-[var(--rl-text-strong)] px-2 py-0.5 rounded-[var(--rl-radius-sm)] bg-neutral-100 border border-[var(--rl-border)]">
                                  {s.detected_company}
                                </span>
                              )}
                              {!s.is_test && s.tenure_id && (
                                <SubagentBadgeButton
                                  compact
                                  mode={s.subagent?.mode || "unassigned"}
                                  subagentName={s.subagent?.subagent_name}
                                  whatsappNumber={s.subagent?.whatsapp_number}
                                  scope={s.subagent?.scope}
                                  isBusinessAccount={s.subagent?.is_business_account}
                                  onClick={() => {
                                    setSubagentGateMessage(null);
                                    setPendingWorkspaceNav(null);
                                    setSubagentTarget({
                                      tenureId: s.tenure_id,
                                      vehicleNo: s.vehicle_plate,
                                      customerName: s.insured_name,
                                      isBusinessAccount: Boolean(s.subagent?.is_business_account),
                                      companyName: s.subagent?.company_name ?? s.insured_name,
                                      companyVehiclesCount: s.subagent?.company_vehicles_count,
                                      currentMode: s.subagent?.mode ?? "unassigned",
                                      currentSubagentId: s.subagent?.subagent_id ?? null,
                                      currentScope: s.subagent?.scope ?? null,
                                    });
                                    setSubagentModalOpen(true);
                                  }}
                                />
                              )}
                            </div>

                            <div className="flex items-center gap-2 flex-wrap mt-1 text-xs">
                              <span className="font-semibold text-[var(--rl-text-strong)] truncate max-w-[260px]">
                                {s.insured_name || "Unassigned Client"}
                              </span>
                              {s.vehicle_model && (
                                <span className="text-[var(--rl-text-muted)] truncate max-w-[220px]">
                                  · {s.vehicle_model}
                                </span>
                              )}
                            </div>

                            <div className="flex items-center gap-2 flex-wrap mt-1 text-[11px] text-[var(--rl-text-muted)]">
                              <span title={timeInfo.exact}>
                                Uploaded <strong className="text-[var(--rl-text-strong)]">{timeInfo.relative}</strong> ({timeInfo.exact}) by{" "}
                                <strong className="text-[var(--rl-text-strong)]">{s.created_by || "Staff"}</strong>
                              </span>
                              {s.last_edited_at && (() => {
                                const editTime = formatRelativeOrExactDate(s.last_edited_at);
                                return (
                                  <span title={editTime.exact} className="text-[var(--rl-text-strong)]">
                                    · Last worked <strong>{editTime.relative}</strong> by{" "}
                                    <strong>{s.last_edited_by_name || s.last_edited_by || "Staff"}</strong>
                                  </span>
                                );
                              })()}
                              {s.filename && (
                                <span className="font-mono text-[10px] text-[var(--rl-text-muted)] truncate max-w-[220px]" title={s.filename}>
                                  · {s.filename}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        {/* Middle: Reference & Total Payable */}
                        <div className="flex items-center gap-4 lg:justify-end shrink-0">
                          <div className="text-left lg:text-right">
                            {s.quotation_ref && (
                              <div className="font-mono text-xs font-bold text-[var(--rl-text-strong)]">
                                {s.quotation_ref}
                              </div>
                            )}
                            {s.total_premium ? (
                              <div className="font-mono text-sm font-bold text-[var(--rl-red)]">
                                RM {s.total_premium}
                              </div>
                            ) : (
                              <div className="text-[11px] text-[var(--rl-text-muted)] italic">Pending price</div>
                            )}
                          </div>

                          {/* Right: Action Buttons */}
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              loading={redetectingId === s.id}
                              disabled={deepRedetect.isRunning}
                              icon={<ArrowsClockwise size={13} weight="bold" />}
                              onClick={() => handleRedetectSession(s.id)}
                              title="Run multi-pass visual logo & deep AI verification on this PDF"
                            >
                              {redetectingId === s.id ? "Re-detecting..." : "Re-detect"}
                            </Button>

                            <div className="inline-flex items-center">
                              <Link
                                href={(s.is_test ? `/sessions/sandbox/${s.id}` : `/sessions/${s.id}`) as Route}
                                target={openInNewTab ? "_blank" : undefined}
                                rel={openInNewTab ? "noopener noreferrer" : undefined}
                                onClick={(e) => {
                                  if (
                                    requireSubagentBeforeWorkspace &&
                                    !s.is_test &&
                                    s.tenure_id &&
                                    (s.subagent?.mode ?? "unassigned") === "unassigned"
                                  ) {
                                    e.preventDefault();
                                    toast(
                                      "Assign a Subagent (or mark Individual) before opening the Quotation Workspace",
                                      "warning"
                                    );
                                    setPendingWorkspaceNav({
                                      url: `/sessions/${s.id}`,
                                      newTab: openInNewTab,
                                    });
                                    setSubagentGateMessage(
                                      "Assign a Subagent (or mark Individual) before entering the Quotation Workspace."
                                    );
                                    setSubagentTarget({
                                      tenureId: s.tenure_id,
                                      vehicleNo: s.vehicle_plate,
                                      customerName: s.insured_name,
                                      isBusinessAccount: Boolean(s.subagent?.is_business_account),
                                      companyName: s.subagent?.company_name ?? s.insured_name,
                                      companyVehiclesCount: s.subagent?.company_vehicles_count,
                                      currentMode: "unassigned",
                                      currentSubagentId: null,
                                      currentScope: null,
                                    });
                                    setSubagentModalOpen(true);
                                  }
                                }}
                                className={`inline-flex items-center gap-1.5 h-8 px-3 bg-[var(--rl-black)] hover:bg-black text-white text-xs font-semibold transition-colors ${
                                  openInNewTab ? "rounded-[var(--rl-radius-sm)]" : "rounded-l-[var(--rl-radius-sm)]"
                                }`}
                              >
                                <FileText size={13} weight="bold" />
                                <span>Workspace</span>
                                {openInNewTab && <ArrowSquareOut size={11} weight="bold" />}
                              </Link>
                              {!openInNewTab && (
                                <Link
                                  href={(s.is_test ? `/sessions/sandbox/${s.id}` : `/sessions/${s.id}`) as Route}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  onClick={(e) => {
                                    if (
                                      requireSubagentBeforeWorkspace &&
                                      !s.is_test &&
                                      s.tenure_id &&
                                      (s.subagent?.mode ?? "unassigned") === "unassigned"
                                    ) {
                                      e.preventDefault();
                                      toast(
                                        "Assign a Subagent (or mark Individual) before opening the Quotation Workspace",
                                        "warning"
                                      );
                                      setPendingWorkspaceNav({
                                        url: `/sessions/${s.id}`,
                                        newTab: true,
                                      });
                                      setSubagentGateMessage(
                                        "Assign a Subagent (or mark Individual) before entering the Quotation Workspace."
                                      );
                                      setSubagentTarget({
                                        tenureId: s.tenure_id,
                                        vehicleNo: s.vehicle_plate,
                                        customerName: s.insured_name,
                                        isBusinessAccount: Boolean(s.subagent?.is_business_account),
                                        companyName: s.subagent?.company_name ?? s.insured_name,
                                        companyVehiclesCount: s.subagent?.company_vehicles_count,
                                        currentMode: "unassigned",
                                        currentSubagentId: null,
                                        currentScope: null,
                                      });
                                      setSubagentModalOpen(true);
                                    }
                                  }}
                                  className="inline-flex items-center justify-center h-8 px-1.5 rounded-r-[var(--rl-radius-sm)] border border-l-0 border-[var(--rl-black)] bg-neutral-800 hover:bg-black text-white transition-colors"
                                  title="Open Workspace in new tab"
                                  aria-label="Open Workspace in new tab"
                                >
                                  <ArrowSquareOut size={12} weight="bold" />
                                </Link>
                              )}
                            </div>

                            {!s.is_test && !s.tenure_id && s.needs_ledger_assignment && (
                              <Button
                                type="button"
                                variant="primary"
                                size="sm"
                                onClick={() => setAssignModalSession(s)}
                                className="h-8 px-2.5 text-xs bg-amber-500 hover:bg-amber-600 text-slate-950 font-bold"
                                title={s.unassigned_reason || "Assign this upload to an existing or new vehicle ledger"}
                              >
                                Assign to Ledger
                              </Button>
                            )}

                            {s.tenure_id && !s.is_test && (
                              <div className="inline-flex items-center">
                                <Link
                                  href={`/comparison?tenure_id=${s.tenure_id}` as Route}
                                  target={openInNewTab ? "_blank" : undefined}
                                  rel={openInNewTab ? "noopener noreferrer" : undefined}
                                  className={`inline-flex items-center gap-1 h-8 px-2.5 border border-[var(--rl-border)] bg-white hover:bg-neutral-50 text-[var(--rl-text-strong)] text-xs font-semibold transition-colors ${
                                    openInNewTab ? "rounded-[var(--rl-radius-sm)]" : "rounded-l-[var(--rl-radius-sm)]"
                                  }`}
                                  title="Open multi-insurer comparison matrix for this vehicle"
                                >
                                  <Columns size={13} weight="bold" />
                                  <span>Compare</span>
                                  {openInNewTab ? <ArrowSquareOut size={11} weight="bold" /> : <ArrowRight size={11} weight="bold" />}
                                </Link>
                                {!openInNewTab && (
                                  <Link
                                    href={`/comparison?tenure_id=${s.tenure_id}` as Route}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center justify-center h-8 px-1.5 rounded-r-[var(--rl-radius-sm)] border border-l-0 border-[var(--rl-border)] bg-white hover:bg-neutral-50 text-[var(--rl-text-strong)] transition-colors"
                                    title="Open Comparison in new tab"
                                    aria-label="Open Comparison in new tab"
                                  >
                                    <ArrowSquareOut size={12} weight="bold" />
                                  </Link>
                                )}
                              </div>
                            )}

                            {s.uploaded_file_id && (
                              <a
                                href={`/api/uploaded-files/${s.uploaded_file_id}/content`}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 h-8 px-2.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white hover:bg-neutral-50 text-[var(--rl-text-strong)] text-xs font-semibold transition-colors"
                                title="Open source PDF in new tab"
                              >
                                <FilePdf size={14} weight="bold" className="text-[var(--rl-red)]" />
                                <span>Source PDF</span>
                              </a>
                            )}

                            {!isCoverNote && (
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                disabled={deletingId === s.id}
                                icon={<Trash size={13} weight="bold" className="text-red-600" />}
                                onClick={() => setDeleteTarget(s)}
                                className="h-8 px-2.5 border-red-200 hover:bg-red-50 text-red-700"
                                title="Permanently delete this session"
                                aria-label={`Delete ${s.filename || vehicleDisplay}`}
                              >
                                Delete
                              </Button>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}

            {/* Pagination Footer */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-2 border-t border-[var(--rl-border)] text-xs text-[var(--rl-text-muted)]">
              <span>
                Showing <strong className="text-[var(--rl-text-strong)]">{page * PAGE_SIZE + 1}</strong>–
                <strong className="text-[var(--rl-text-strong)]">
                  {Math.min((page + 1) * PAGE_SIZE, totalCount)}
                </strong>{" "}
                of <strong className="text-[var(--rl-text-strong)]">{totalCount}</strong> sessions
              </span>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={page === 0}
                  icon={<CaretLeft size={13} weight="bold" />}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  Previous
                </Button>
                <span className="font-mono text-xs font-semibold text-[var(--rl-text-strong)] px-2">
                  Page {page + 1} / {totalPages}
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={page + 1 >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  <span>Next</span>
                  <CaretRight size={13} weight="bold" />
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Radix Confirmation Dialog for Permanent Session Deletion */}
      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open && !deletingId) setDeleteTarget(null);
        }}
        title="Permanently Delete Session?"
        description={`This will permanently delete "${deleteTarget?.filename || deleteTarget?.vehicle_plate || "this session"}" and its extracted records from the system.`}
        onConfirm={async () => {
          if (!deleteTarget) return;
          const target = deleteTarget;
          try {
            setDeletingId(target.id);
            await api(`/sessions/${target.id}?permanent=true`, { method: "DELETE" });
            setSessions((prev) => prev.filter((item) => item.id !== target.id));
            setTotalCount((prev) => Math.max(0, prev - 1));
            setDeleteTarget(null);
            toast("Session permanently deleted.", "success");
          } catch (err: any) {
            toast(err?.message || "Failed to delete session.", "error");
          } finally {
            setDeletingId(null);
          }
        }}
        confirmLabel="Delete Permanently"
        confirmVariant="danger"
        loading={Boolean(deletingId)}
      />

      {/* Radix Confirmation Dialog for Emptying Test Sandbox */}
      <Dialog
        open={purgeDialogOpen}
        onOpenChange={setPurgeDialogOpen}
        title="Empty Test Sandbox Dump?"
        description={`This will move all ${tabCounts.test} isolated Test Sandbox session(s) to Trash. Live production quotations and customer records will not be affected.`}
        onConfirm={handlePurgeTestSandbox}
        confirmLabel="Empty Sandbox"
        confirmVariant="danger"
        loading={purgingSandbox}
      />

      <SubagentAssignDialog
        open={subagentModalOpen}
        onOpenChange={(open) => {
          setSubagentModalOpen(open);
          if (!open) {
            setSubagentGateMessage(null);
            setPendingWorkspaceNav(null);
          }
        }}
        target={subagentTarget}
        subagents={subagents}
        gateMessage={subagentGateMessage}
        onSubagentsChanged={reloadSubagents}
        onAssigned={async () => {
          const pending = pendingWorkspaceNav;
          setPendingWorkspaceNav(null);
          setSubagentGateMessage(null);
          await fetchSessions();
          if (pending) {
            if (pending.newTab) {
              const win = window.open(pending.url, "_blank", "noopener,noreferrer");
              if (!win) router.push(pending.url as Route);
            } else {
              router.push(pending.url as Route);
            }
          }
        }}
      />

      {assignModalSession && (
        <AssignLedgerModal
          open={Boolean(assignModalSession)}
          onClose={() => setAssignModalSession(null)}
          sessionId={assignModalSession.id}
          filename={assignModalSession.filename}
          initialVehicleNo={assignModalSession.vehicle_plate}
          initialChassisNo={assignModalSession.chassis_no}
          initialCustomerName={assignModalSession.insured_name}
          initialIsRef={Boolean(assignModalSession.is_referred_case)}
          onAssigned={async () => {
            await fetchSessions();
          }}
        />
      )}
    </AppShell>
  );
}

export default function SessionsPage() {
  return (
    <Suspense
      fallback={
        <AppShell>
          <div className="max-w-[1440px] mx-auto px-4 sm:px-6 py-12 text-center text-xs text-[var(--rl-text-muted)]">
            Loading sessions...
          </div>
        </AppShell>
      }
    >
      <SessionsPageContent />
    </Suspense>
  );
}
