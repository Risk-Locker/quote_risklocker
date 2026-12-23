"use client";

import type { Route } from "next";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { pingNonMotorActivity } from "../activity/NonMotorActivityTray";
import { SLOT_ORDER, type NonMotorHealthResponse, type NonMotorPicOption, type NonMotorSessionDetail, type NonMotorSessionListItem } from "../types";

export type UrgencyTab = "all" | "expiring_90" | "urgent_60" | "urgent_30" | "open_warnings" | "quote_check" | "policy_check" | "verified" | "archive" | "not_renewing";
export type LedgerSortKey = "expiry_asc" | "issues_desc" | "sum_insured_desc" | "total_due_desc" | "updated_desc";
export type LedgerCounts = Record<UrgencyTab, number>;

export interface MonthBucket {
  month: string;
  label: string;
  count: number;
  urgentCount: number;
  isCurrent: boolean;
}

const MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const EMPTY_COUNTS: LedgerCounts = { all: 0, expiring_90: 0, urgent_60: 0, urgent_30: 0, open_warnings: 0, quote_check: 0, policy_check: 0, verified: 0, archive: 0, not_renewing: 0 };

function parseMoney(raw?: string | null): number {
  if (!raw) return 0;
  const n = Number(String(raw).replace(/[^0-9.-]/g, ""));
  return Number.isFinite(n) ? n : 0;
}

function extractYearMonth(isoDate?: string | null): { year: string; month: string } | null {
  if (!isoDate || isoDate.length < 7) return null;
  const year = isoDate.slice(0, 4);
  const month = isoDate.slice(5, 7);
  if (!/^\d{4}$/.test(year) || !/^\d{2}$/.test(month)) return null;
  return { year, month };
}

export function useNonMotorLedgerState() {
  const router = useRouter();
  const { toast } = useToast();
  const quickDropInputRef = useRef<HTMLInputElement | null>(null);

  const [sessions, setSessions] = useState<NonMotorSessionListItem[]>([]);
  const [counts, setCounts] = useState<LedgerCounts>(EMPTY_COUNTS);
  const [health, setHealth] = useState<NonMotorHealthResponse | null>(null);
  const [pics, setPics] = useState<NonMotorPicOption[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [assigningPicId, setAssigningPicId] = useState<string | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [activeTab, setActiveTab] = useState<UrgencyTab>("all");
  const [selectedYear, setSelectedYear] = useState<string>("all");
  const [selectedMonth, setSelectedMonth] = useState<string>("all");
  const [insurerFilter, setInsurerFilter] = useState<string>("all");
  const [classFilter, setClassFilter] = useState<string>("all");
  const [sortBy, setSortBy] = useState<LedgerSortKey>("expiry_asc");
  const [quickUploading, setQuickUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [newClientName, setNewClientName] = useState("");
  const [newClientId, setNewClientId] = useState<string | null>(null);
  const [clientOptions, setClientOptions] = useState<Array<{ id: string; display_name: string }>>([]);
  const [newTitle, setNewTitle] = useState("");
  const [newClass, setNewClass] = useState("");
  const [creating, setCreating] = useState(false);

  const [renameTarget, setRenameTarget] = useState<NonMotorSessionListItem | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [renameClass, setRenameClass] = useState("");
  const [renaming, setRenaming] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<NonMotorSessionListItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const reportError = useCallback((err: unknown, fallback: string) => {
    const msg = err instanceof Error ? err.message : fallback;
    setErrorBanner(msg);
    toast(msg, "error");
  }, [toast]);

  const loadSessions = useCallback(async (tab = activeTab, q = search, silent = false) => {
    if (!silent) setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (tab !== "all") qs.set("urgency", tab);
      if (q.trim()) qs.set("q", q.trim());
      const [sessRes, healthRes, picsRes] = await Promise.all([
        api<{ sessions: NonMotorSessionListItem[]; counts?: Partial<LedgerCounts> }>(`/non-motor/ledger${qs.toString() ? `?${qs.toString()}` : ""}`),
        api<NonMotorHealthResponse>("/non-motor/health").catch(() => null),
        api<{ pics?: NonMotorPicOption[] }>("/non-motor/pics").catch(() => null),
      ]);
      const nextList = sessRes.sessions || [];
      setSessions(nextList);
      setSelectedIds((prev) => {
        const valid = new Set(nextList.map((s) => s.id));
        const filtered = new Set(Array.from(prev).filter((id) => valid.has(id)));
        return filtered.size === prev.size ? prev : filtered;
      });
      if (sessRes.counts) setCounts({ ...EMPTY_COUNTS, ...sessRes.counts });
      if (healthRes) setHealth(healthRes);
      if (picsRes?.pics) setPics(picsRes.pics);
      setErrorBanner(null);
    } catch (err) {
      if (!silent) reportError(err, "Failed to load Non-Motor Renewal Ledger.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [activeTab, search, reportError]);

  useEffect(() => {
    const t = setTimeout(() => { void loadSessions(activeTab, search, false); }, 150);
    return () => clearTimeout(t);
  }, [activeTab, search, loadSessions]);

  const anySlotExtracting = useMemo(
    () => sessions.some((s) => SLOT_ORDER.some((slot) => s.slots?.[slot]?.extraction_status === "extracting")),
    [sessions],
  );

  useEffect(() => {
    const onActivityDone = () => {
      void loadSessions(activeTab, search, true);
    };
    window.addEventListener("rl-nm-activity-updated", onActivityDone);
    return () => window.removeEventListener("rl-nm-activity-updated", onActivityDone);
  }, [activeTab, search, loadSessions]);

  useEffect(() => {
    if (!anySlotExtracting) return;
    let alive = true;
    const t = setInterval(() => {
      if (!alive || (typeof document !== "undefined" && document.hidden)) return;
      void loadSessions(activeTab, search, true);
    }, 4000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [anySlotExtracting, activeTab, search, loadSessions]);

  useEffect(() => {
    if (!createOpen) return;
    let alive = true;
    void api<{ clients?: Array<{ id: string; display_name: string }> }>("/non-motor/clients")
      .then((res) => {
        if (alive && Array.isArray(res.clients)) {
          setClientOptions(res.clients.map((c) => ({ id: c.id, display_name: c.display_name })));
        }
      })
      .catch(() => {});
    return () => { alive = false; };
  }, [createOpen]);

  const { availableYears, insurerOptions, classOptions, classCounts, monthsOfYear, visibleSessions } = useMemo(() => {
    const now = new Date();
    const curYear = String(now.getFullYear());
    const curMonth = String(now.getMonth() + 1).padStart(2, "0");
    const yearSet = new Set<string>([curYear]);
    const insurerSet = new Set<string>();
    const classSet = new Set<string>();
    const clsCountMap: Record<string, number> = {};
    const monthStats = MONTH_LABELS.map((label, idx) => {
      const month = String(idx + 1).padStart(2, "0");
      return { month, label, count: 0, urgentCount: 0, isCurrent: month === curMonth && (selectedYear === "all" || selectedYear === curYear) };
    });

    for (const s of sessions) {
      if (s.insurer_name?.trim()) insurerSet.add(s.insurer_name.trim());
      if (s.policy_class?.trim()) {
        const clsName = s.policy_class.trim();
        classSet.add(clsName);
        clsCountMap[clsName] = (clsCountMap[clsName] || 0) + 1;
      }
      const ym = extractYearMonth(s.existing_period_to);
      if (ym) {
        yearSet.add(ym.year);
        if (selectedYear === "all" || ym.year === selectedYear) {
          const b = monthStats[Number(ym.month) - 1];
          if (b) {
            b.count += 1;
            if (s.urgency === "expired" || s.urgency === "urgent_30" || s.urgency === "issue_window_60") b.urgentCount += 1;
          }
        }
      }
    }

    const filtered = sessions.filter((s) => {
      if (insurerFilter !== "all" && (s.insurer_name || "").trim() !== insurerFilter) return false;
      if (classFilter !== "all" && (s.policy_class || "").trim() !== classFilter) return false;
      if (selectedYear !== "all" || selectedMonth !== "all") {
        const ym = extractYearMonth(s.existing_period_to);
        if (!ym) return false;
        if (selectedYear !== "all" && ym.year !== selectedYear) return false;
        if (selectedMonth !== "all" && ym.month !== selectedMonth) return false;
      }
      return true;
    });

    const sorted = [...filtered].sort((a, b) => {
      if (sortBy === "issues_desc") {
        return ((b.critical_alert_count || 0) * 10 + (b.mismatch_count || 0)) - ((a.critical_alert_count || 0) * 10 + (a.mismatch_count || 0));
      }
      if (sortBy === "sum_insured_desc") return parseMoney(b.existing_total_sum_insured) - parseMoney(a.existing_total_sum_insured);
      if (sortBy === "total_due_desc") return parseMoney(b.renewal_total_due || b.existing_total_due) - parseMoney(a.renewal_total_due || a.existing_total_due);
      if (sortBy === "updated_desc") return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
      const da = typeof a.days_until_expiry === "number" ? a.days_until_expiry : 99999;
      const db = typeof b.days_until_expiry === "number" ? b.days_until_expiry : 99999;
      return da !== db ? da - db : String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
    });

    return {
      availableYears: Array.from(yearSet).sort(),
      insurerOptions: Array.from(insurerSet).sort((a, b) => a.localeCompare(b)),
      classOptions: Array.from(classSet).sort((a, b) => a.localeCompare(b)),
      classCounts: clsCountMap,
      monthsOfYear: monthStats,
      visibleSessions: sorted,
    };
  }, [sessions, selectedYear, selectedMonth, insurerFilter, classFilter, sortBy]);

  const activeFilterCount =
    (activeTab !== "all" ? 1 : 0) +
    (selectedYear !== "all" ? 1 : 0) +
    (selectedMonth !== "all" ? 1 : 0) +
    (insurerFilter !== "all" ? 1 : 0) +
    (classFilter !== "all" ? 1 : 0) +
    (search.trim() ? 1 : 0);

  function resetFilters() {
    setActiveTab("all");
    setSelectedYear("all");
    setSelectedMonth("all");
    setInsurerFilter("all");
    setClassFilter("all");
    setSearch("");
  }

  function jumpToThisMonth() {
    const now = new Date();
    setSelectedYear(String(now.getFullYear()));
    setSelectedMonth(String(now.getMonth() + 1).padStart(2, "0"));
  }

  async function handleQuickDropFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setQuickUploading(true);
    setErrorBanner(null);
    let lastId: string | null = null;
    try {
      for (const f of Array.from(files)) {
        const form = new FormData();
        form.append("file", f);
        form.append("auto_extract", "true");
        const created = await api<NonMotorSessionDetail>("/non-motor/sessions/quick-upload", { method: "POST", body: form });
        lastId = created.id;
      }
      pingNonMotorActivity();
      toast(files.length === 1 ? "Policy PDF uploaded — reading in background." : `${files.length} Policy PDFs uploaded — reading in background.`, "success");
      if (files.length === 1 && lastId) router.push(`/non-motor/sessions/${lastId}` as Route);
      else await loadSessions(activeTab, search, true);
    } catch (err) {
      reportError(err, "Quick upload failed.");
    } finally {
      setQuickUploading(false);
    }
  }

  async function handleCreateSession() {
    setCreating(true);
    setErrorBanner(null);
    try {
      const cleanClient = newClientName.trim();
      const cleanClass = newClass.trim();
      const cleanTitle = newTitle.trim();
      const created = await api<NonMotorSessionDetail>("/non-motor/sessions", {
        method: "POST",
        body: JSON.stringify({
          title: cleanTitle || (cleanClient ? `${cleanClient}${cleanClass ? ` — ${cleanClass}` : ""}` : "Untitled Policy"),
          policy_class: cleanClass || null,
          client_id: newClientId || null,
          client_name: newClientId ? null : (cleanClient || null),
        }),
      });
      setCreateOpen(false);
      setNewClientName("");
      setNewClientId(null);
      setNewTitle("");
      setNewClass("");
      router.push(`/non-motor/sessions/${created.id}` as Route);
    } catch (err) {
      reportError(err, "Could not create policy deal.");
      setCreating(false);
    }
  }

  async function handleRenameSession() {
    if (!renameTarget) return;
    const trimmed = renameTitle.trim();
    if (!trimmed) {
      toast("Session title cannot be empty.", "error");
      return;
    }
    setRenaming(true);
    try {
      await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(renameTarget.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ title: trimmed, policy_class: renameClass.trim() || null, clear_policy_class: !renameClass.trim() }),
      });
      setRenameTarget(null);
      toast("Deal updated.", "success");
      await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Failed to update deal.");
    } finally {
      setRenaming(false);
    }
  }

  async function handleDeleteSession() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(deleteTarget.id)}`, { method: "DELETE" });
      setDeleteTarget(null);
      toast("Moved to Non-Motor Trash.", "success");
      await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Failed to delete deal.");
    } finally {
      setDeleting(false);
    }
  }

  function toggleSelect(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleSelectAll(visibleIds: string[]) {
    setSelectedIds((prev) => {
      const allSelected = visibleIds.length > 0 && visibleIds.every((id) => prev.has(id));
      return allSelected ? new Set() : new Set(visibleIds);
    });
  }

  async function handleAssignPic(sessionId: string, picUserId: string | null, picName: string | null) {
    setAssigningPicId(sessionId);
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(sessionId)}/pic`, {
        method: "PATCH",
        body: JSON.stringify({ assigned_pic_user_id: picUserId, assigned_pic_name: picName }),
      });
      toast(picName ? `Assigned PIC: ${picName}` : "PIC unassigned.", "success");
      await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Failed to assign PIC.");
    } finally {
      setAssigningPicId(null);
    }
  }

  async function handleBulkAction(
    action: "move_to_trash" | "assign_pic" | "mark_not_renewing" | "reactivate" | "archive" | "restore_from_archive",
    picUserId?: string | null,
    picName?: string | null,
  ) {
    const ids = Array.from(selectedIds);
    if (ids.length === 0) return;
    setBulkBusy(true);
    try {
      const res = await api<{ affected_count: number }>("/non-motor/sessions/bulk", {
        method: "POST",
        body: JSON.stringify({
          session_ids: ids,
          action,
          assigned_pic_user_id: picUserId ?? null,
          assigned_pic_name: picName ?? null,
        }),
      });
      setSelectedIds(new Set());
      const label =
        action === "move_to_trash"
          ? `Moved ${res.affected_count} deal(s) to Non-Motor Trash.`
          : action === "assign_pic"
            ? `Updated PIC for ${res.affected_count} deal(s).`
            : action === "mark_not_renewing"
              ? `Marked ${res.affected_count} deal(s) as Not Renewing.`
              : action === "archive"
                ? `Moved ${res.affected_count} deal(s) to Archive.`
                : action === "restore_from_archive"
                  ? `Restored ${res.affected_count} deal(s) to Active Ledger.`
                  : `Reactivated ${res.affected_count} deal(s).`;
      toast(label, "success");
      await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Bulk action failed.");
    } finally {
      setBulkBusy(false);
    }
  }

  const hasAny = useMemo(
    () => counts.all > 0 || counts.archive > 0 || counts.not_renewing > 0 || sessions.length > 0,
    [counts.all, counts.archive, counts.not_renewing, sessions.length],
  );

  return {
    quickDropInputRef, sessions, visibleSessions, counts, health, pics, loading, errorBanner,
    clearErrorBanner: () => setErrorBanner(null), search, setSearch, activeTab, setActiveTab,
    selectedYear, setSelectedYear, selectedMonth, setSelectedMonth,
    insurerFilter, setInsurerFilter, classFilter, setClassFilter, sortBy, setSortBy,
    availableYears, monthsOfYear, insurerOptions, classOptions, classCounts, activeFilterCount,
    resetFilters, jumpToThisMonth, refresh: () => loadSessions(activeTab, search),
    quickUploading, dragActive, setDragActive, hasAny,
    selectedIds, toggleSelect, toggleSelectAll, clearSelection: () => setSelectedIds(new Set()),
    assigningPicId, bulkBusy, handleAssignPic, handleBulkAction,
    createOpen, setCreateOpen, newClientName, setNewClientName, newClientId, setNewClientId, clientOptions,
    newTitle, setNewTitle, newClass, setNewClass, creating,
    renameTarget, setRenameTarget, renameTitle, setRenameTitle, renameClass, setRenameClass, renaming,
    deleteTarget, setDeleteTarget, deleting,
    handleQuickDropFiles, handleCreateSession, handleRenameSession, handleDeleteSession,
  };
}
