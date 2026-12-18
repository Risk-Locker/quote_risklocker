"use client";

import { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { MALAYSIA_TIME_ZONE } from "@/lib/date-format";
import type { SubagentItem } from "@/components/subagents/types";
import type {
  LedgerAnchor,
  LedgerSortColumn,
  LedgerDensity,
  QuoteTaskStatusFilter,
  YoYStatItem,
  MonthItem,
  MonthSummaryByNum,
  TenureRow,
  StageSummary,
  VehicleGroup,
  CalendarEvent,
  CalendarSession,
  QuoteStaffOption,
  QuoteInsurerOption,
  TenureQuoteTasks,
  ManualRecommendedSumInsured,
} from "./types";
import { MONTH_NAMES } from "./types";

export function useLedgerState() {
  const { toast } = useToast();
  const currentYear = useMemo(() => new Date().getFullYear().toString(), []);

  const [selectedYear, setSelectedYearState] = useState<string>(currentYear);
  const [selectedMonth, setSelectedMonth] = useState<string>("all");
  const setSelectedYear = useCallback((nextYear: string) => {
    setSelectedYearState(nextYear);
    setSelectedMonth("all");
  }, []);
  const [loadError, setLoadError] = useState<string | null>(null);
  const yoySeqRef = useRef(0);
  const monthsSeqRef = useRef(0);
  const summarySeqRef = useRef(0);
  const tenuresSeqRef = useRef(0);
  const calendarSeqRef = useRef(0);
  const yoyAbortRef = useRef<AbortController | null>(null);
  const monthsAbortRef = useRef<AbortController | null>(null);
  const summaryAbortRef = useRef<AbortController | null>(null);
  const tenuresAbortRef = useRef<AbortController | null>(null);
  const calendarAbortRef = useRef<AbortController | null>(null);
  const [anchor, setAnchor] = useState<LedgerAnchor>("all");
  const [months, setMonths] = useState<MonthItem[]>([]);
  const [summaryByMonth, setSummaryByMonth] = useState<MonthSummaryByNum[]>([]);
  const [loadingMonths, setLoadingMonths] = useState(true);

  // Category toggle: 'active' (default) vs 'lost' vs 'all'
  const [category, setCategory] = useState<"active" | "lost" | "all">("active");

  // Selected Stage Filter from KPI Cards
  const [stageFilter, setStageFilter] = useState<string>("all");

  // Stage Summary Counts
  const [summary, setSummary] = useState<StageSummary | null>(null);
  const [loadingSummary, setLoadingSummary] = useState(false);

  // Dual View Mode: Ledger Table vs Visual Calendar
  const [viewMode, setViewMode] = useState<"ledger" | "calendar">("ledger");
  const [calendarDisplay, setCalendarDisplay] = useState<"grid" | "agenda">("grid");

  // Tenures Data, Pagination & Filters
  const [tenures, setTenures] = useState<TenureRow[]>([]);
  const [totalTenures, setTotalTenures] = useState(0);
  const [tabCounts, setTabCounts] = useState<{ all: number; issued: number; pending: number }>({
    all: 0,
    issued: 0,
    pending: 0,
  });
  const [page, setPage] = useState(1);
  const pageSize = 100;
  const [loadingTenures, setLoadingTenures] = useState(false);
  const [isRefreshingTenures, setIsRefreshingTenures] = useState(false);
  const hasLoadedTenuresRef = useRef(false);
  const hasLoadedMonthsRef = useRef(false);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [focusedTenureIds, setFocusedTenureIds] = useState<string[]>([]);
  const [statusFilter, setStatusFilter] = useState("all");
  const [policyFilter, setPolicyFilter] = useState<"all" | "issued" | "pending">("all");
  const [plateFilter, setPlateFilter] = useState<"all" | "plated" | "unplated">("all");
  const [subagentFilter, setSubagentFilter] = useState<string>("all");
  const [pendingStaffId, setPendingStaffId] = useState<string>("all");
  const [quoteTaskStatus, setQuoteTaskStatus] = useState<QuoteTaskStatusFilter>("all");
  const [quoteTaskCompanyId, setQuoteTaskCompanyId] = useState<string>("all");
  const [quoteStaffOptions, setQuoteStaffOptions] = useState<QuoteStaffOption[]>([]);
  const [quoteInsurerOptions, setQuoteInsurerOptions] = useState<QuoteInsurerOption[]>([]);

  // Debounce search input by 300ms to eliminate server pressure and race conditions
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput);
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Sorting state (default: last_activity desc)
  const [sortBy, setSortBy] = useState<LedgerSortColumn>("last_activity");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  // Selection & Pinned / Locked Tenures (stays at top regardless of sort/page)
  const [selectedTenureIds, setSelectedTenureIds] = useState<string[]>([]);
  const [pinnedTenureIds, setPinnedTenureIds] = useState<string[]>([]);
  const pinnedIdsRef = useRef<string[]>([]);
  pinnedIdsRef.current = pinnedTenureIds;
  const [pinnedTenures, setPinnedTenures] = useState<TenureRow[]>([]);
  const pinnedSeqRef = useRef(0);
  const pinnedAbortRef = useRef<AbortController | null>(null);
  const [deletingBulk, setDeletingBulk] = useState(false);
  const [confirmingBulk, setConfirmingBulk] = useState(false);
  const [pendingBulkAction, setPendingBulkAction] = useState<"delete" | "hit" | null>(null);

  const persistPinnedIds = useCallback((ids: string[]) => {
    try {
      if (ids.length > 0) {
        localStorage.setItem("rl_ledger_pinned_ids", JSON.stringify(ids));
      } else {
        localStorage.removeItem("rl_ledger_pinned_ids");
      }
    } catch {}
  }, []);

  useEffect(() => {
    try {
      const raw = localStorage.getItem("rl_ledger_pinned_ids");
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          const clean = parsed.filter((x): x is string => typeof x === "string" && x.trim().length > 0);
          if (clean.length > 0) {
            setPinnedTenureIds(clean);
          }
        }
      }
    } catch {}
  }, []);

  const [showHidden, setShowHidden] = useState<boolean>(false);

  // Density compression: 'comfortable' vs 'compact'
  const [density, setDensityState] = useState<LedgerDensity>("comfortable");

  useEffect(() => {
    try {
      const stored = localStorage.getItem("rl_ledger_density");
      if (stored === "compact" || stored === "comfortable") {
        setDensityState(stored as LedgerDensity);
      } else if (typeof window !== "undefined" && window.innerWidth < 1536) {
        setDensityState("compact");
      }
    } catch {}
  }, []);

  const setDensity = useCallback((mode: LedgerDensity) => {
    setDensityState(mode);
    try {
      localStorage.setItem("rl_ledger_density", mode);
    } catch {}
  }, []);

  // Hidden optional columns for extra horizontal compression
  const [hiddenColumns, setHiddenColumnsState] = useState<string[]>([]);

  useEffect(() => {
    try {
      const stored = localStorage.getItem("rl_ledger_hidden_cols");
      if (stored) {
        setHiddenColumnsState(JSON.parse(stored));
      }
    } catch {}
  }, []);

  const toggleColumnVisibility = useCallback((col: string) => {
    setHiddenColumnsState((prev) => {
      const next = prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col];
      try {
        localStorage.setItem("rl_ledger_hidden_cols", JSON.stringify(next));
      } catch {}
      return next;
    });
  }, []);

  // Subagents directory for dropdown selection & filters
  const [subagents, setSubagents] = useState<SubagentItem[]>([]);

  // YoY Statistics Ribbon State
  const [yoyStats, setYoyStats] = useState<YoYStatItem[]>([]);
  const [allYearsSummary, setAllYearsSummary] = useState<{
    total: number;
    cars: number;
    active: number;
    lost: number;
  } | null>(null);
  const [loadingYoy, setLoadingYoy] = useState(false);

  // Calendar Quotation Sessions
  const [calendarSessions, setCalendarSessions] = useState<CalendarSession[]>([]);
  const [calendarVehicleFilter, setCalendarVehicleFilter] = useState<string>("all");
  const [loadingCalendar, setLoadingCalendar] = useState(false);

  const monthScrollRef = useRef<HTMLDivElement>(null);

  // Issued & Pending counts (server-computed across all pages, matching active period/search/anchor)
  const issuedCount = tabCounts.issued;
  const pendingCount = tabCounts.pending;
  const activeTenuresTotal = tabCounts.all;

  // Reset to page 1 when filters or sort change
  useEffect(() => {
    setPage(1);
  }, [
    selectedYear,
    selectedMonth,
    anchor,
    category,
    stageFilter,
    debouncedSearch,
    focusedTenureIds,
    statusFilter,
    policyFilter,
    plateFilter,
    subagentFilter,
    pendingStaffId,
    quoteTaskStatus,
    quoteTaskCompanyId,
    showHidden,
    sortBy,
    sortDir,
  ]);

  const handleSort = useCallback(
    (column: LedgerSortColumn, explicitDir?: "asc" | "desc") => {
      if (explicitDir) {
        setSortBy(column);
        setSortDir(explicitDir);
        return;
      }
      if (sortBy === column) {
        setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
      } else {
        setSortBy(column);
        setSortDir(
          column === "customer_name" ||
            column === "subagent" ||
            column === "vehicle_no" ||
            column === "car_model" ||
            column === "created_by" ||
            column === "coverage_period" ||
            column === "coverage_end_date" ||
            column === "coverage_start_date" ||
            column === "policy_status" ||
            column === "stage_order" ||
            column === "stage_mtc_first" ||
            column === "stage_follow_up_first" ||
            column === "stage_approved_first" ||
            column === "stage_policy_first" ||
            column === "stage_checked_first" ||
            column === "stage_quotations_first" ||
            column === "to_quote_pending_first" ||
            column === "to_quote_uploaded_first" ||
            column === "to_quote_checked_first" ||
            column === "to_quote_policy_first" ||
            column === "to_quote_progress" ||
            column === "insurer_name" ||
            column === "quote_amount"
            ? "asc"
            : "desc"
        );
      }
    },
    [sortBy],
  );

  const resetSort = useCallback(() => {
    setSortBy("last_activity");
    setSortDir("desc");
  }, []);

  // Load YoY stats
  const loadYoyStats = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++yoySeqRef.current;
    yoyAbortRef.current?.abort();
    const controller = new AbortController();
    yoyAbortRef.current = controller;
    if (!opts?.silent) setLoadingYoy(true);
    try {
      const params = new URLSearchParams();
      params.set("anchor", anchor);
      params.set("category", category);
      if (stageFilter && stageFilter !== "all") params.set("stage", stageFilter);
      if (statusFilter && statusFilter !== "all") params.set("status", statusFilter);
      if (policyFilter !== "all") params.set("policy_status", policyFilter);
      if (plateFilter !== "all") params.set("plate_filter", plateFilter);
      if (subagentFilter && subagentFilter !== "all") params.set("subagent_filter", subagentFilter);
      if (debouncedSearch.trim()) params.set("search", debouncedSearch.trim());
      if (showHidden) params.set("show_hidden", "true");
      const res = await api<{
        years: YoYStatItem[];
        all_years?: { total: number; cars: number; active: number; lost: number };
        all_years_summary?: { total: number; cars: number; active: number; lost: number };
      }>(`/tenures/yoy-stats?${params.toString()}`, { signal: controller.signal });
      if (seq !== yoySeqRef.current) return;
      setYoyStats(res.years || []);
      setAllYearsSummary(res.all_years ?? res.all_years_summary ?? null);
      setLoadError(null);
    } catch (err: any) {
      if (err?.name === "AbortError" || seq !== yoySeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load year statistics.");
    } finally {
      if (seq === yoySeqRef.current) setLoadingYoy(false);
    }
  }, [anchor, category, stageFilter, statusFilter, policyFilter, plateFilter, subagentFilter, debouncedSearch, showHidden]);

  // Load Subagents directory
  const loadSubagents = useCallback(async () => {
    try {
      const res = await api<SubagentItem[]>("/subagents");
      setSubagents(Array.isArray(res) ? res : []);
    } catch {
      // Non-critical directory lookup
    }
  }, []);

  // Load Months timeline
  const loadMonths = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++monthsSeqRef.current;
    monthsAbortRef.current?.abort();
    const controller = new AbortController();
    monthsAbortRef.current = controller;
    if (!opts?.silent && !hasLoadedMonthsRef.current) {
      setLoadingMonths(true);
    }
    try {
      const params = new URLSearchParams();
      params.set("anchor", anchor);
      params.set("category", category);
      if (stageFilter && stageFilter !== "all") params.set("stage", stageFilter);
      if (statusFilter && statusFilter !== "all") params.set("status", statusFilter);
      if (policyFilter !== "all") params.set("policy_status", policyFilter);
      if (plateFilter !== "all") params.set("plate_filter", plateFilter);
      if (subagentFilter && subagentFilter !== "all") params.set("subagent_filter", subagentFilter);
      if (debouncedSearch.trim()) params.set("search", debouncedSearch.trim());
      if (showHidden) params.set("show_hidden", "true");
      const res = await api<{
        months: MonthItem[];
        summary_by_month?: MonthSummaryByNum[];
      }>(`/tenures/months?${params.toString()}`, { signal: controller.signal });
      if (seq !== monthsSeqRef.current) return;
      hasLoadedMonthsRef.current = true;
      setMonths(res.months || []);
      setSummaryByMonth(res.summary_by_month || []);
      setLoadError(null);
    } catch (err: any) {
      if (err?.name === "AbortError" || seq !== monthsSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load month timeline.");
    } finally {
      if (seq === monthsSeqRef.current) setLoadingMonths(false);
    }
  }, [anchor, category, stageFilter, statusFilter, policyFilter, plateFilter, subagentFilter, debouncedSearch, showHidden]);

  // Load 5-Stage KPI Summary
  const loadStageSummary = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++summarySeqRef.current;
    summaryAbortRef.current?.abort();
    const controller = new AbortController();
    summaryAbortRef.current = controller;
    if (!opts?.silent) setLoadingSummary(true);
    try {
      const params = new URLSearchParams();
      params.set("anchor", anchor);
      params.set("category", category);
      if (selectedMonth && selectedMonth !== "all") {
        if (selectedMonth.includes("-")) {
          const parts = selectedMonth.split("-");
          params.set("year", parts[0]);
          params.set("month", String(parseInt(parts[1], 10)));
        } else {
          params.set("month", String(parseInt(selectedMonth, 10)));
        }
      } else if (selectedYear && selectedYear !== "all") {
        params.set("year", selectedYear);
      }
      if (debouncedSearch.trim()) params.set("search", debouncedSearch.trim());
      if (policyFilter !== "all") params.set("policy_status", policyFilter);
      if (plateFilter !== "all") params.set("plate_filter", plateFilter);
      if (subagentFilter && subagentFilter !== "all") params.set("subagent_filter", subagentFilter);
      if (showHidden) params.set("show_hidden", "true");
      const data = await api<StageSummary>(`/tenures/stage-summary?${params.toString()}`, {
        signal: controller.signal,
      });
      if (seq !== summarySeqRef.current) return;
      setSummary(data);
      setLoadError(null);
    } catch (err: any) {
      if (err?.name === "AbortError" || seq !== summarySeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load stage summary.");
    } finally {
      if (seq === summarySeqRef.current) setLoadingSummary(false);
    }
  }, [selectedYear, selectedMonth, anchor, category, debouncedSearch, policyFilter, plateFilter, subagentFilter, showHidden]);

  // Load Tenures
  const loadTenures = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++tenuresSeqRef.current;
    tenuresAbortRef.current?.abort();
    const controller = new AbortController();
    tenuresAbortRef.current = controller;
    const isSilent = Boolean(opts?.silent) || hasLoadedTenuresRef.current;
    if (isSilent) {
      setIsRefreshingTenures(true);
    } else {
      setLoadingTenures(true);
    }
    try {
      const params = new URLSearchParams();
      params.set("anchor", anchor);
      params.set("category", category);
      if (selectedMonth && selectedMonth !== "all") {
        if (selectedMonth.includes("-")) {
          const parts = selectedMonth.split("-");
          params.set("year", parts[0]);
          params.set("month", String(parseInt(parts[1], 10)));
        } else {
          params.set("month", String(parseInt(selectedMonth, 10)));
        }
      } else if (selectedYear && selectedYear !== "all") {
        params.set("year", selectedYear);
      }

      if (stageFilter && stageFilter !== "all") {
        params.set("stage", stageFilter);
      }
      if (policyFilter !== "all") {
        params.set("policy_status", policyFilter);
      }
      if (plateFilter !== "all") {
        params.set("plate_filter", plateFilter);
      }
      if (subagentFilter && subagentFilter !== "all") {
        params.set("subagent_filter", subagentFilter);
      }
      if (pendingStaffId && pendingStaffId !== "all") {
        params.set("pending_staff_id", pendingStaffId);
      }
      if (quoteTaskStatus && quoteTaskStatus !== "all") {
        params.set("quote_task_status", quoteTaskStatus);
      }
      if (quoteTaskCompanyId && quoteTaskCompanyId !== "all") {
        params.set("quote_task_company_id", quoteTaskCompanyId);
      }
      if (debouncedSearch.trim()) {
        params.set("search", debouncedSearch.trim());
      }
      if (focusedTenureIds.length > 0) {
        params.set("tenure_ids", focusedTenureIds.join(","));
      }
      if (statusFilter && statusFilter !== "all") {
        params.set("status", statusFilter);
      }
      if (showHidden) {
        params.set("show_hidden", "true");
      }
      params.set("sort_by", sortBy);
      params.set("sort_dir", sortDir);
      params.set("page", String(page));
      params.set("page_size", String(pageSize));

      const res = await api<{
        items: TenureRow[];
        total: number;
        active_total?: number;
        issued_count?: number;
        pending_count?: number;
      }>(`/tenures?${params.toString()}`, { signal: controller.signal });
      if (seq !== tenuresSeqRef.current) return;
      hasLoadedTenuresRef.current = true;
      setTenures(res.items || []);
      setTotalTenures(res.total ?? (res.items || []).length);
      setTabCounts({
        all: res.active_total ?? res.total ?? (res.items || []).length,
        issued: res.issued_count ?? 0,
        pending: res.pending_count ?? 0,
      });
      setLoadError(null);
    } catch (err: any) {
      if (err?.name === "AbortError" || seq !== tenuresSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load renewal ledger.");
    } finally {
      if (seq === tenuresSeqRef.current) {
        setLoadingTenures(false);
        setIsRefreshingTenures(false);
      }
    }
  }, [
    selectedYear,
    selectedMonth,
    anchor,
    category,
    stageFilter,
    policyFilter,
    plateFilter,
    subagentFilter,
    pendingStaffId,
    quoteTaskStatus,
    quoteTaskCompanyId,
    debouncedSearch,
    focusedTenureIds,
    statusFilter,
    showHidden,
    sortBy,
    sortDir,
    page,
    pageSize,
  ]);

  // Load Pinned / Locked Tenures so they stay pinned in front of the user across sorts/pages
  const loadPinnedTenures = useCallback(
    async (opts?: { silent?: boolean }) => {
      void opts;
      if (pinnedTenureIds.length === 0) {
        setPinnedTenures([]);
        return;
      }
      const seq = ++pinnedSeqRef.current;
      pinnedAbortRef.current?.abort();
      const controller = new AbortController();
      pinnedAbortRef.current = controller;
      try {
        const params = new URLSearchParams();
        params.set("tenure_ids", pinnedTenureIds.join(","));
        params.set("category", "all");
        params.set("show_hidden", "true");
        params.set("page", "1");
        params.set("page_size", String(Math.max(50, pinnedTenureIds.length)));
        const res = await api<{ items: TenureRow[] }>(`/tenures?${params.toString()}`, {
          signal: controller.signal,
        });
        if (seq !== pinnedSeqRef.current) return;
        const byId = new Map((res.items || []).map((it) => [it.id, it]));
        const ordered = pinnedTenureIds
          .map((id) => byId.get(id))
          .filter((item): item is TenureRow => Boolean(item));
        setPinnedTenures(ordered);
        const survivingIds = ordered.map((item) => item.id);
        if (survivingIds.length !== pinnedTenureIds.length) {
          setPinnedTenureIds(survivingIds);
          persistPinnedIds(survivingIds);
        }
      } catch (err: any) {
        if (err?.name === "AbortError" || seq !== pinnedSeqRef.current) return;
      }
    },
    [pinnedTenureIds, persistPinnedIds],
  );

  // Load Calendar Quotation Sessions
  const loadCalendarSessions = useCallback(async () => {
    if (viewMode !== "calendar") return;
    const seq = ++calendarSeqRef.current;
    calendarAbortRef.current?.abort();
    const controller = new AbortController();
    calendarAbortRef.current = controller;
    setLoadingCalendar(true);
    try {
      const params = new URLSearchParams();
      if (selectedYear && selectedYear !== "all") {
        params.set("year", selectedYear);
      }
      if (selectedMonth && selectedMonth !== "all") {
        const mPart = selectedMonth.includes("-") ? selectedMonth.split("-")[1] : selectedMonth;
        params.set("month", String(parseInt(mPart, 10)));
      }
      if (calendarVehicleFilter && calendarVehicleFilter !== "all") {
        params.set("vehicle_no", calendarVehicleFilter);
      }
      const res = await api<{ sessions: CalendarSession[]; total: number }>(
        `/tenures/calendar-sessions?${params.toString()}`,
        { signal: controller.signal }
      );
      if (seq !== calendarSeqRef.current) return;
      setCalendarSessions(res.sessions || []);
      setLoadError(null);
    } catch (err: any) {
      if (err?.name === "AbortError" || seq !== calendarSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load calendar sessions.");
    } finally {
      if (seq === calendarSeqRef.current) setLoadingCalendar(false);
    }
  }, [viewMode, selectedYear, selectedMonth, calendarVehicleFilter]);

  // Handle live inline edit patch
  const patchTenureField = async (
    tenureId: string,
    updates: Partial<TenureRow>,
    opts?: { throwOnError?: boolean }
  ) => {
    try {
      const applyOptimisticRow = (rows: TenureRow[]) => {
        const targetTenure = rows.find((t) => t.id === tenureId);
        const custId = targetTenure?.customer_id;
        const oldName = targetTenure?.customer_name;
        const isCustomerUpdate = Boolean(updates.customer_name || updates.customer_ic_no);

        return rows.map((t) => {
          if (t.id === tenureId) {
            return { ...t, ...updates };
          }
          if (
            isCustomerUpdate &&
            ((custId && t.customer_id === custId) ||
              (!custId && oldName && t.customer_name === oldName))
          ) {
            return {
              ...t,
              ...(updates.customer_name ? { customer_name: updates.customer_name } : {}),
              ...(updates.customer_ic_no ? { customer_ic_no: updates.customer_ic_no } : {}),
            };
          }
          return t;
        });
      };

      setTenures(applyOptimisticRow);
      setPinnedTenures(applyOptimisticRow);

      await api(`/tenures/${tenureId}/ledger-fields`, {
        method: "PATCH",
        body: JSON.stringify(updates),
      });

      loadStageSummary();
      if (updates.stage || updates.status || updates.is_discarded !== undefined) {
        loadTenures();
        void loadPinnedTenures({ silent: true });
        loadMonths();
        loadYoyStats();
      }
    } catch (err: unknown) {
      loadTenures();
      void loadPinnedTenures({ silent: true });
      if (opts?.throwOnError) {
        throw err;
      }
      const msg = err instanceof Error ? err.message : String(err);
      toast("Failed to update tenure: " + msg, "error");
    }
  };

  const togglePinTenure = useCallback(
    (tenure: TenureRow) => {
      const label = tenure.vehicle_no || tenure.customer_name || "Ledger";
      const prev = pinnedIdsRef.current;
      if (prev.includes(tenure.id)) {
        const next = prev.filter((id) => id !== tenure.id);
        pinnedIdsRef.current = next;
        setPinnedTenureIds(next);
        persistPinnedIds(next);
        setPinnedTenures((rows) => rows.filter((r) => r.id !== tenure.id));
        toast(`Unpinned ${label}.`, "info");
        return;
      }
      const next = [tenure.id, ...prev];
      pinnedIdsRef.current = next;
      setPinnedTenureIds(next);
      persistPinnedIds(next);
      setPinnedTenures((rows) => [tenure, ...rows.filter((r) => r.id !== tenure.id)]);
      toast(`Pinned ${label} to top — it will stay in front of you.`, "success");
    },
    [persistPinnedIds, toast],
  );

  const pinSelectedTenures = useCallback(() => {
    if (selectedTenureIds.length === 0) return;
    const availableMap = new Map<string, TenureRow>();
    pinnedTenures.forEach((t) => availableMap.set(t.id, t));
    tenures.forEach((t) => availableMap.set(t.id, t));

    const toAdd = selectedTenureIds.filter((id) => !pinnedTenureIds.includes(id));
    if (toAdd.length === 0) {
      toast("Selected row(s) are already pinned.", "info");
      return;
    }
    const nextIds = [...toAdd, ...pinnedTenureIds];
    setPinnedTenureIds(nextIds);
    persistPinnedIds(nextIds);
    setPinnedTenures((prev) => {
      const addedRows = toAdd
        .map((id) => availableMap.get(id))
        .filter((row): row is TenureRow => Boolean(row));
      return [...addedRows, ...prev.filter((r) => !toAdd.includes(r.id))];
    });
    toast(`Pinned ${toAdd.length} ledger(s) to top.`, "success");
  }, [selectedTenureIds, pinnedTenureIds, pinnedTenures, tenures, persistPinnedIds, toast]);

  const clearPinnedTenures = useCallback(() => {
    setPinnedTenureIds([]);
    setPinnedTenures([]);
    persistPinnedIds([]);
    toast("Cleared all pinned ledgers.", "info");
  }, [persistPinnedIds, toast]);

  // Selection & Bulk Delete Operations
  const handleToggleSelectAll = () => {
    if (selectedTenureIds.length > 0) {
      setSelectedTenureIds([]);
    } else {
      const allIds = Array.from(
        new Set([
          ...pinnedTenureIds,
          ...tenures.map((t) => t.id),
        ]),
      );
      setSelectedTenureIds(allIds);
    }
  };

  const handleToggleSelectGroup = (ids: string[], isSelected: boolean) => {
    if (isSelected) {
      setSelectedTenureIds((prev) => prev.filter((id) => !ids.includes(id)));
    } else {
      setSelectedTenureIds((prev) => [...prev, ...ids]);
    }
  };

  const handleBulkDelete = async () => {
    if (selectedTenureIds.length === 0) return;
    setPendingBulkAction("delete");
  };

  const handleBulkConfirmHit = async () => {
    if (selectedTenureIds.length === 0) return;
    setPendingBulkAction("hit");
  };

  const confirmPendingBulkAction = async () => {
    const action = pendingBulkAction;
    if (!action || selectedTenureIds.length === 0) {
      setPendingBulkAction(null);
      return;
    }
    const count = selectedTenureIds.length;
    if (action === "delete") {
      setDeletingBulk(true);
      try {
        await api("/tenures/bulk", {
          method: "DELETE",
          body: JSON.stringify({ tenure_ids: selectedTenureIds }),
        });
        const deletedSet = new Set(selectedTenureIds);
        setPinnedTenureIds((prev) => {
          const next = prev.filter((id) => !deletedSet.has(id));
          persistPinnedIds(next);
          return next;
        });
        setPinnedTenures((prev) => prev.filter((r) => !deletedSet.has(r.id)));
        setSelectedTenureIds([]);
        setPendingBulkAction(null);
        toast(`Moved ${count} deal(s) to Trash.`, "success");
        loadTenures();
        void loadPinnedTenures({ silent: true });
        loadStageSummary();
        loadMonths();
        loadYoyStats();
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast("Bulk delete failed: " + msg, "error");
        setPendingBulkAction(null);
      } finally {
        setDeletingBulk(false);
      }
      return;
    }

    setConfirmingBulk(true);
    try {
      await api("/tenures/bulk-confirm-hit", {
        method: "POST",
        body: JSON.stringify({ tenure_ids: selectedTenureIds }),
      });
      setSelectedTenureIds([]);
      setPendingBulkAction(null);
      toast(`Confirmed ${count} deal(s) as HIT.`, "success");
      loadTenures();
      loadStageSummary();
      loadMonths();
      loadYoyStats();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast("Bulk confirm hit failed: " + msg, "error");
      setPendingBulkAction(null);
    } finally {
      setConfirmingBulk(false);
    }
  };

  // Scroll active month into view
  const scrollMonths = (direction: "left" | "right") => {
    if (monthScrollRef.current) {
      const delta = direction === "left" ? -320 : 320;
      monthScrollRef.current.scrollBy({ left: delta, behavior: "smooth" });
    }
  };

  const handleJumpToCurrentMonth = () => {
    const now = new Date();
    const currMonthStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    setSelectedYearState(now.getFullYear().toString());
    setSelectedMonth(currMonthStr);
  };

  const hasActiveFilters = useMemo(
    () =>
      selectedMonth !== "all" ||
      anchor !== "all" ||
      category !== "active" ||
      stageFilter !== "all" ||
      statusFilter !== "all" ||
      policyFilter !== "all" ||
      plateFilter !== "all" ||
      subagentFilter !== "all" ||
      pendingStaffId !== "all" ||
      quoteTaskStatus !== "all" ||
      quoteTaskCompanyId !== "all" ||
      searchInput.trim() !== "" ||
      focusedTenureIds.length > 0 ||
      showHidden,
    [selectedMonth, anchor, category, stageFilter, statusFilter, policyFilter, plateFilter, subagentFilter, pendingStaffId, quoteTaskStatus, quoteTaskCompanyId, searchInput, focusedTenureIds, showHidden]
  );

  const resetFilters = useCallback(() => {
    setSelectedYearState(currentYear);
    setSelectedMonth("all");
    setAnchor("all");
    setCategory("active");
    setStageFilter("all");
    setStatusFilter("all");
    setPolicyFilter("all");
    setPlateFilter("all");
    setSubagentFilter("all");
    setPendingStaffId("all");
    setQuoteTaskStatus("all");
    setQuoteTaskCompanyId("all");
    setSearchInput("");
    setDebouncedSearch("");
    setFocusedTenureIds([]);
    setShowHidden(false);
    setPage(1);
  }, [currentYear]);

  const loadQuoteMetadata = useCallback(async () => {
    try {
      const res = await api<{
        insurers: QuoteInsurerOption[];
        staff: QuoteStaffOption[];
      }>("/tenures/quote-assignment-directory");
      setQuoteInsurerOptions(res.insurers || []);
      setQuoteStaffOptions(res.staff || []);
    } catch {
      // Non-blocking: To Quote cell still displays resolved backend tasks
    }
  }, []);

  const addOrUpdateQuoteTask = useCallback(
    async (
      tenureId: string,
      companyId: string,
      payload: { assigned_user_id?: string | null; status?: "pending" | "uploaded" | "skipped" },
    ) => {
      try {
        const res = await api<{ tenure_id: string; quote_tasks: TenureQuoteTasks }>(
          `/tenures/${tenureId}/quote-tasks`,
          {
            method: "POST",
            body: JSON.stringify({ company_id: companyId, ...payload }),
          },
        );
        setTenures((prev) =>
          prev.map((row) =>
            row.id === tenureId ? { ...row, quote_tasks: res.quote_tasks } : row,
          ),
        );
        setPinnedTenures((prev) =>
          prev.map((row) =>
            row.id === tenureId ? { ...row, quote_tasks: res.quote_tasks } : row,
          ),
        );
        toast("To Quote assignment updated.", "success");
        if (
          pendingStaffId !== "all" ||
          quoteTaskStatus !== "all" ||
          quoteTaskCompanyId !== "all" ||
          sortBy.startsWith("to_quote_")
        ) {
          void loadTenures();
        }
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast("Failed to update To Quote assignment: " + msg, "error");
        throw err;
      }
    },
    [toast, pendingStaffId, quoteTaskStatus, quoteTaskCompanyId, sortBy, loadTenures],
  );

  const removeQuoteTask = useCallback(
    async (tenureId: string, companyId: string) => {
      try {
        const res = await api<{ tenure_id: string; quote_tasks: TenureQuoteTasks }>(
          `/tenures/${tenureId}/quote-tasks/${companyId}`,
          { method: "DELETE" },
        );
        setTenures((prev) =>
          prev.map((row) =>
            row.id === tenureId ? { ...row, quote_tasks: res.quote_tasks } : row,
          ),
        );
        setPinnedTenures((prev) =>
          prev.map((row) =>
            row.id === tenureId ? { ...row, quote_tasks: res.quote_tasks } : row,
          ),
        );
        toast("Insurer slot removed.", "success");
        if (
          pendingStaffId !== "all" ||
          quoteTaskStatus !== "all" ||
          quoteTaskCompanyId !== "all" ||
          sortBy.startsWith("to_quote_")
        ) {
          void loadTenures();
        }
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast("Failed to remove quote task: " + msg, "error");
        throw err;
      }
    },
    [toast, pendingStaffId, quoteTaskStatus, quoteTaskCompanyId, sortBy, loadTenures],
  );

  const patchRecommendedSumInsured = useCallback(
    async (
      tenureId: string,
      payload: {
        single_amount?: string | null;
        company_id?: string | null;
        amount?: string | null;
        by_insurer?: Record<string, string | null>;
      },
    ) => {
      const res = await api<{
        tenure_id: string;
        manual_recommended_sum_insured: ManualRecommendedSumInsured;
      }>(`/tenures/${tenureId}/recommended-sum-insured`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      setTenures((prev) =>
        prev.map((row) =>
          row.id === tenureId
            ? { ...row, manual_recommended_sum_insured: res.manual_recommended_sum_insured }
            : row,
        ),
      );
      setPinnedTenures((prev) =>
        prev.map((row) =>
          row.id === tenureId
            ? { ...row, manual_recommended_sum_insured: res.manual_recommended_sum_insured }
            : row,
        ),
      );
      toast("Recommended Sum Insured updated.", "success");
      return res.manual_recommended_sum_insured;
    },
    [toast],
  );

  const retryAll = useCallback(() => {
    setLoadError(null);
    void loadMonths();
    void loadStageSummary();
    void loadTenures();
    void loadPinnedTenures({ silent: true });
    void loadYoyStats();
    if (viewMode === "calendar") void loadCalendarSessions();
  }, [loadMonths, loadStageSummary, loadTenures, loadPinnedTenures, loadYoyStats, loadCalendarSessions, viewMode]);

  // Available years dynamically computed
  const availableYears = useMemo(() => {
    const nextYear = (parseInt(currentYear, 10) + 1).toString();
    const yearsSet = new Set<string>([currentYear, nextYear]);
    yoyStats.forEach((s) => yearsSet.add(s.year));
    return Array.from(yearsSet).sort();
  }, [currentYear, yoyStats]);

  // 12 Clean Month list for selected year (or aggregated across all years when selectedYear === "all")
  const monthsOfYear = useMemo(() => {
    if (selectedYear === "all") {
      return MONTH_NAMES.map((name, idx) => {
        const mNum = idx + 1;
        const mKey = String(mNum).padStart(2, "0");
        const existing = summaryByMonth.find((m) => m.month_num === mNum);
        return {
          month: mKey,
          label: name,
          total: existing?.total || 0,
          start_count: existing?.start_count || 0,
          end_count: existing?.end_count || 0,
          cars: existing?.cars || 0,
        };
      });
    }
    return MONTH_NAMES.map((name, idx) => {
      const mStr = `${selectedYear}-${String(idx + 1).padStart(2, "0")}`;
      const existing = months.find((m) => m.month === mStr);
      return {
        month: mStr,
        label: name,
        total: existing?.total || 0,
        start_count: existing?.start_count || 0,
        end_count: existing?.end_count || 0,
        cars: existing?.cars || 0,
      };
    });
  }, [selectedYear, months, summaryByMonth]);

  // Calendar Geometry for Visual View
  const calendarData = useMemo(() => {
    const now = new Date();
    let yr = selectedYear !== "all" ? parseInt(selectedYear, 10) : now.getFullYear();
    let mo = now.getMonth();

    if (selectedMonth && selectedMonth !== "all") {
      if (selectedMonth.includes("-")) {
        const parts = selectedMonth.split("-");
        yr = parseInt(parts[0], 10);
        mo = parseInt(parts[1], 10) - 1;
      } else {
        mo = Math.max(0, Math.min(11, parseInt(selectedMonth, 10) - 1));
      }
    } else if (selectedYear !== "all" && yr !== now.getFullYear()) {
      const firstActiveIdx = monthsOfYear.findIndex((m) => m.total > 0);
      mo = firstActiveIdx >= 0 ? firstActiveIdx : 0;
    }

    const firstDay = new Date(yr, mo, 1).getDay();
    const daysInMonth = new Date(yr, mo + 1, 0).getDate();
    const monthLabel = new Date(yr, mo, 1).toLocaleDateString("en-GB", {
      timeZone: MALAYSIA_TIME_ZONE,
      month: "long",
      year: "numeric",
    });

    const dayMap: Record<number, CalendarEvent[]> = {};
    for (let d = 1; d <= daysInMonth; d++) {
      dayMap[d] = [];
    }

    // 1. Add uploaded quotation sessions plotted by quotation_date
    calendarSessions.forEach((s) => {
      if (s.quotation_date) {
        const parts = s.quotation_date.split("-");
        if (parts.length === 3) {
          const itemYr = parseInt(parts[0], 10);
          const itemMo = parseInt(parts[1], 10) - 1;
          const itemDay = parseInt(parts[2], 10);
          if (itemYr === yr && itemMo === mo && itemDay >= 1 && itemDay <= daysInMonth) {
            if (
              calendarVehicleFilter === "all" ||
              s.vehicle_no?.toUpperCase().trim() === calendarVehicleFilter.toUpperCase().trim()
            ) {
              dayMap[itemDay].push({ type: "session", session: s });
            }
          }
        }
      }
    });

    // 2. Include all active non-discarded non-lost tenures in calendar view (never gate on is_main)
    const calendarTenures = tenures.filter(
      (t) => !t.is_discarded && t.stage !== "Close - Lose" && t.stage !== "Others"
    );
    calendarTenures.forEach((t) => {
      // Check start date
      if (t.coverage_start_date) {
        const datePart = t.coverage_start_date.split("T")[0];
        const parts = datePart.split("-");
        if (parts.length === 3) {
          const itemYr = parseInt(parts[0], 10);
          const itemMo = parseInt(parts[1], 10) - 1;
          const itemDay = parseInt(parts[2], 10);
          if (itemYr === yr && itemMo === mo && itemDay >= 1 && itemDay <= daysInMonth) {
            if (
              calendarVehicleFilter === "all" ||
              t.vehicle_no?.toUpperCase().trim() === calendarVehicleFilter.toUpperCase().trim()
            ) {
              dayMap[itemDay].push({ type: "start", tenure: t });
            }
          }
        }
      }

      // Check end date
      if (t.coverage_end_date) {
        const datePart = t.coverage_end_date.split("T")[0];
        const parts = datePart.split("-");
        if (parts.length === 3) {
          const itemYr = parseInt(parts[0], 10);
          const itemMo = parseInt(parts[1], 10) - 1;
          const itemDay = parseInt(parts[2], 10);
          if (itemYr === yr && itemMo === mo && itemDay >= 1 && itemDay <= daysInMonth) {
            if (
              calendarVehicleFilter === "all" ||
              t.vehicle_no?.toUpperCase().trim() === calendarVehicleFilter.toUpperCase().trim()
            ) {
              dayMap[itemDay].push({ type: "end", tenure: t });
            }
          }
        }
      }
    });

    const agendaDays: Array<{ day: number; dateStr: string; items: CalendarEvent[] }> = [];
    for (let d = 1; d <= daysInMonth; d++) {
      if (dayMap[d].length > 0) {
        const dt = new Date(yr, mo, d);
        const dateStr = dt.toLocaleDateString("en-GB", {
          timeZone: MALAYSIA_TIME_ZONE,
          weekday: "short",
          day: "2-digit",
          month: "short",
          year: "numeric",
        });
        agendaDays.push({ day: d, dateStr, items: dayMap[d] });
      }
    }

    return {
      firstDay,
      daysInMonth,
      monthLabel,
      year: yr,
      month: mo,
      dayMap,
      agendaDays,
    };
  }, [selectedYear, selectedMonth, monthsOfYear, calendarSessions, tenures, calendarVehicleFilter]);

  // Unique vehicle list for calendar filter dropdown
  const calendarVehicleOptions = useMemo(() => {
    const set = new Set<string>();
    tenures.forEach((t) => {
      if (t.vehicle_no) set.add(t.vehicle_no.trim().toUpperCase());
    });
    calendarSessions.forEach((s) => {
      if (s.vehicle_no) set.add(s.vehicle_no.trim().toUpperCase());
    });
    return Array.from(set).sort();
  }, [tenures, calendarSessions]);

  const toVehicleGroup = (t: TenureRow): VehicleGroup => ({
    vehicle_no: (t.vehicle_no || "N/A").trim().toUpperCase(),
    customer_name: t.customer_name,
    customer_ic_no: t.customer_ic_no,
    car_brand: t.car_brand,
    car_model: t.car_model,
    engine_cc: t.engine_cc,
    manufacture_year: t.manufacture_year,
    chassis_no: t.chassis_no,
    engine_no: t.engine_no,
    mainTenure: t,
    tenures: [t],
  });

  // 1 row per policy term (never collapse 2026 & 2027 terms into one hidden row under All Years)
  const vehicleGroups = useMemo(() => {
    const freshById = new Map<string, TenureRow>();
    pinnedTenures.forEach((t) => freshById.set(t.id, t));
    tenures.forEach((t) => freshById.set(t.id, t));

    const pinnedSet = new Set(pinnedTenureIds);
    const pinnedGroups: VehicleGroup[] = pinnedTenureIds
      .map((id) => freshById.get(id))
      .filter((t): t is TenureRow => Boolean(t))
      .map(toVehicleGroup);

    const groups: VehicleGroup[] = tenures
      .filter((t) => !pinnedSet.has(t.id))
      .map(toVehicleGroup);

    // 1. Instant client-side search filtering (0ms latency while typing, before debounced network query)
    const query = searchInput.trim().toLowerCase();
    const compactQuery = query.replace(/\s+/g, "");
    const searched = query
      ? groups.filter((g) => {
          const matchVehicle =
            (g.vehicle_no || "").toLowerCase().includes(query) ||
            (compactQuery.length > 0 &&
              (g.vehicle_no || "").toLowerCase().replace(/\s+/g, "").includes(compactQuery));
          const matchCustomer = (g.customer_name || "").toLowerCase().includes(query);
          const matchIc = (g.customer_ic_no || "").toLowerCase().includes(query);
          const matchChassis = (g.chassis_no || "").toLowerCase().includes(query);
          const matchEngine = (g.engine_no || "").toLowerCase().includes(query);
          const matchBrand = (g.car_brand || "").toLowerCase().includes(query);
          const matchModel = (g.car_model || "").toLowerCase().includes(query);
          const matchPolicy =
            (g.mainTenure?.policy_number || "").toLowerCase().includes(query) ||
            (g.mainTenure?.covernote_policy?.policy_number || "").toLowerCase().includes(query) ||
            (g.mainTenure?.previous_covernote_policy?.policy_number || "").toLowerCase().includes(query);
          const matchCompany =
            (g.mainTenure?.winning_company_name || "").toLowerCase().includes(query) ||
            (g.mainTenure?.covernote_policy?.company || "").toLowerCase().includes(query) ||
            (g.mainTenure?.previous_covernote_policy?.company || "").toLowerCase().includes(query);
          const matchSubagent = (g.mainTenure?.sub_agent_name || "").toLowerCase().includes(query);
          const matchNotes =
            (g.mainTenure?.notes || "").toLowerCase().includes(query) ||
            (g.mainTenure?.comment || "").toLowerCase().includes(query) ||
            (g.mainTenure?.client_preference_notes || "").toLowerCase().includes(query);
          const matchQuotes = g.tenures.some((t) =>
            (t.policy_number || "").toLowerCase().includes(query) ||
            (t.covernote_policy?.policy_number || "").toLowerCase().includes(query) ||
            t.sourced_quotes?.some((q) => (q.company || "").toLowerCase().includes(query))
          );
          return (
            matchVehicle ||
            matchCustomer ||
            matchIc ||
            matchChassis ||
            matchEngine ||
            matchBrand ||
            matchModel ||
            matchPolicy ||
            matchCompany ||
            matchSubagent ||
            matchNotes ||
            matchQuotes
          );
        })
      : groups;

    const filtered = searched.filter((g) => {
      if (policyFilter === "all") return true;
      const t = g.mainTenure;
      const hasPolicy = Boolean(
        t.is_covernote_issued ||
          (t.covernote_policy && !t.covernote_policy.is_previous_year_policy) ||
          t.stage === "Close - Win" ||
          t.status === "hit"
      );
      if (policyFilter === "issued") return hasPolicy;
      if (policyFilter === "pending") return !hasPolicy;
      return true;
    });

    return [...pinnedGroups, ...filtered];
  }, [tenures, pinnedTenures, pinnedTenureIds, policyFilter, searchInput]);

  // Mount-only directory lookups
  useEffect(() => {
    loadSubagents();
    void loadQuoteMetadata();
  }, [loadSubagents, loadQuoteMetadata]);

  // Period/filter-scoped summary loads
  useEffect(() => {
    void loadMonths();
    void loadYoyStats();
  }, [loadMonths, loadYoyStats]);

  useEffect(() => {
    void loadStageSummary();
  }, [loadStageSummary]);

  useEffect(() => {
    void loadTenures();
  }, [loadTenures]);

  useEffect(() => {
    void loadPinnedTenures({ silent: true });
  }, [loadPinnedTenures]);

  useEffect(() => {
    loadCalendarSessions();
  }, [loadCalendarSessions]);

  return {
    currentYear,
    selectedYear,
    setSelectedYear,
    selectedMonth,
    setSelectedMonth,
    anchor,
    setAnchor,
    months,
    loadingMonths,
    category,
    setCategory,
    stageFilter,
    setStageFilter,
    summary,
    loadingSummary,
    viewMode,
    setViewMode,
    calendarDisplay,
    setCalendarDisplay,
    tenures,
    totalTenures,
    page,
    setPage,
    pageSize,
    activeTenuresTotal,
    loadingTenures,
    isRefreshingTenures,
    search: searchInput,
    setSearch: setSearchInput,
    debouncedSearch,
    focusedTenureIds,
    setFocusedTenureIds,
    statusFilter,
    setStatusFilter,
    policyFilter,
    setPolicyFilter,
    plateFilter,
    setPlateFilter,
    sortBy,
    setSortBy,
    sortDir,
    setSortDir,
    handleSort,
    resetSort,
    selectedTenureIds,
    setSelectedTenureIds,
    pinnedTenureIds,
    pinnedTenures,
    togglePinTenure,
    pinSelectedTenures,
    clearPinnedTenures,
    loadPinnedTenures,
    handleToggleSelectAll,
    handleToggleSelectGroup,
    handleBulkDelete,
    handleBulkConfirmHit,
    pendingBulkAction,
    setPendingBulkAction,
    confirmPendingBulkAction,
    deletingBulk,
    confirmingBulk,
    showHidden,
    setShowHidden,
    subagents,
    loadSubagents,
    subagentFilter,
    setSubagentFilter,
    pendingStaffId,
    setPendingStaffId,
    quoteTaskStatus,
    setQuoteTaskStatus,
    quoteTaskCompanyId,
    setQuoteTaskCompanyId,
    quoteStaffOptions,
    quoteInsurerOptions,
    addOrUpdateQuoteTask,
    removeQuoteTask,
    yoyStats,
    allYearsSummary,
    loadingYoy,
    calendarSessions,
    calendarVehicleFilter,
    setCalendarVehicleFilter,
    calendarVehicleOptions,
    loadingCalendar,
    monthScrollRef,
    scrollMonths,
    handleJumpToCurrentMonth,
    issuedCount,
    pendingCount,
    availableYears,
    monthsOfYear,
    calendarData,
    vehicleGroups,
    loadMonths,
    loadStageSummary,
    loadTenures,
    loadYoyStats,
    loadCalendarSessions,
    patchTenureField,
    patchRecommendedSumInsured,
    density,
    setDensity,
    hiddenColumns,
    toggleColumnVisibility,
    loadError,
    retryAll,
    hasActiveFilters,
    resetFilters,
  };
}
