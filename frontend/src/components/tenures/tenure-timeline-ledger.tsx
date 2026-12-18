"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowsClockwise, Pause, Play } from "@phosphor-icons/react";
import { useLedgerState } from "./useLedgerState";
import { useLedgerModals } from "./useLedgerModals";
import { LedgerKpiCards } from "./LedgerKpiCards";
import { LedgerFiltersBar } from "./LedgerFiltersBar";
import { LedgerTable } from "./LedgerTable";
import { LedgerCalendarView } from "./LedgerCalendarView";
import { LedgerModalsContainer } from "./LedgerModals";
import { WorkspaceChangeLogDrawer } from "./WorkspaceChangeLogDrawer";
import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { RealtimePresenceBanner } from "@/components/realtime/RealtimePresenceBanner";
import {
  SubagentAssignDialog,
  type SubagentAssignTarget,
} from "@/components/subagents/SubagentAssignDialog";
import { useSubagentWorkspaceGate } from "@/components/subagents/useSubagentWorkspaceGate";
import { openUrlInNewTab } from "@/hooks/useOpenInNewTabPreference";
import type {
  LedgerSortColumn,
  YoYStatItem,
  MonthItem,
  PicItem,
  TenureRow,
  StageSummary,
  VehicleGroup,
  CalendarEvent,
} from "./types";
import {
  STAGE_CONFIGS,
  STAGE_ORDER,
  MONTH_NAMES,
  POPULAR_BRANDS,
  formatDateSafe,
  formatDateTimeSafe,
  formatRelativeTime,
} from "./types";

// Re-export types and domain utilities for full backward compatibility
export type {
  LedgerSortColumn,
  YoYStatItem,
  MonthItem,
  PicItem,
  TenureRow,
  StageSummary,
  VehicleGroup,
  CalendarEvent,
};
export {
  STAGE_CONFIGS,
  STAGE_ORDER,
  MONTH_NAMES,
  POPULAR_BRANDS,
  formatDateSafe,
  formatDateTimeSafe,
  formatRelativeTime,
};

export function TenureTimelineLedger() {
  const router = useRouter();
  const { toast } = useToast();
  const state = useLedgerState();
  const modals = useLedgerModals(state);
  const searchParams = useSearchParams();
  const { requireSubagentBeforeWorkspace } = useSubagentWorkspaceGate();

  // Subagent modal & Quotation Workspace gate state
  const [subagentDialogOpen, setSubagentDialogOpen] = useState(false);
  const [activeChangeLogTenure, setActiveChangeLogTenure] = useState<TenureRow | null>(null);
  const [subagentTarget, setSubagentTarget] = useState<SubagentAssignTarget | null>(null);
  const [subagentGateMessage, setSubagentGateMessage] = useState<string | null>(null);
  const [promptedSubagentTenureId, setPromptedSubagentTenureId] = useState<string | null>(null);
  const [pendingWorkspaceNav, setPendingWorkspaceNav] = useState<{
    url: string;
    openInNewTab: boolean;
  } | null>(null);

  const navigateWorkspaceUrl = useCallback(
    (url: string, openInNewTab: boolean) => {
      if (openInNewTab) {
        openUrlInNewTab(url);
      } else {
        router.push(url as never);
      }
    },
    [router]
  );

  const openSubagentDialogForTenure = useCallback(
    (tenure: TenureRow, gateMsg: string | null = null) => {
      const effectiveMode =
        tenure.subagent?.mode ??
        tenure.subagent_mode ??
        (tenure.sub_agent_name ? "subagent" : "unassigned");
      setSubagentTarget({
        tenureId: tenure.id,
        vehicleNo: tenure.vehicle_no,
        customerName: tenure.customer_name,
        isBusinessAccount: Boolean(tenure.subagent?.is_business_account ?? tenure.is_business_account),
        companyName: tenure.subagent?.company_name ?? tenure.customer_name,
        companyVehiclesCount:
          tenure.subagent?.company_vehicles_count ?? tenure.company_vehicles_count,
        currentMode: effectiveMode,
        currentSubagentId: tenure.subagent?.subagent_id ?? tenure.subagent_id ?? null,
        currentScope: tenure.subagent?.scope ?? tenure.subagent_scope ?? null,
      });
      setSubagentGateMessage(gateMsg);
      setSubagentDialogOpen(true);
    },
    []
  );

  const handleOpenWorkspace = useCallback(
    (url: string, tenure: TenureRow, openInNewTab = true) => {
      const effectiveMode =
        tenure.subagent?.mode ??
        tenure.subagent_mode ??
        (tenure.sub_agent_name ? "subagent" : "unassigned");
      if (requireSubagentBeforeWorkspace && !tenure.is_test && effectiveMode === "unassigned") {
        setPromptedSubagentTenureId(tenure.id);
        setTimeout(() => {
          document
            .getElementById(`ledger-subagent-cell-${tenure.id}`)
            ?.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
        }, 40);
        toast(
          "Assign a Subagent (or mark Individual) in Column 2 before opening the Quotation Workspace",
          "warning"
        );
        setPendingWorkspaceNav({ url, openInNewTab });
        openSubagentDialogForTenure(
          tenure,
          "Assign a Subagent (or mark Individual) before entering the Quotation Workspace."
        );
        return;
      }
      navigateWorkspaceUrl(url, openInNewTab);
    },
    [navigateWorkspaceUrl, openSubagentDialogForTenure, requireSubagentBeforeWorkspace, toast]
  );

  const handleOpenWorkspaceByTenureId = useCallback(
    (url: string, tenureId: string, openInNewTab = true) => {
      const found = state.tenures.find((t) => t.id === tenureId);
      if (found) {
        handleOpenWorkspace(url, found, openInNewTab);
        return;
      }
      navigateWorkspaceUrl(url, openInNewTab);
    },
    [handleOpenWorkspace, navigateWorkspaceUrl, state.tenures]
  );

  // Highlighted tenure row(s) from notifications or Copilot deep-links
  const [highlightedTenureId, setHighlightedTenureId] = useState<string | null>(null);
  const [highlightedTenureIds, setHighlightedTenureIds] = useState<Set<string>>(new Set());
  const pendingSelectIdsRef = useRef<string[]>([]);
  const pendingScrollIdRef = useRef<string | null>(null);
  const [, setTicker] = useState(0);
  const [isHeld, setIsHeld] = useState<boolean>(false);

  useEffect(() => {
    try {
      if (typeof window !== "undefined" && window.sessionStorage.getItem("rl_ledger_hold") === "1") {
        setIsHeld(true);
      }
    } catch {}
  }, []);

  // Refresh relative timestamps once per minute while live (paused while Held to avoid jitter)
  useEffect(() => {
    if (isHeld) return;
    const timer = setInterval(() => setTicker((t) => t + 1), 60000);
    return () => clearInterval(timer);
  }, [isHeld]);

  // Listen for highlight / tenure_ids / select / search deep-link parameters
  useEffect(() => {
    const rawTenureIds = searchParams?.get("tenure_ids");
    const singleHighlight = searchParams?.get("highlight_tenure") || searchParams?.get("highlight");
    const shouldSelect = searchParams?.get("select") === "true" || searchParams?.get("select") === "1";
    const paramYear = searchParams?.get("year");
    const paramCategory = searchParams?.get("category");
    const paramSearch = searchParams?.get("search");

    const parsedIds: string[] = [];
    if (rawTenureIds) {
      rawTenureIds
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
        .forEach((id) => {
          if (!parsedIds.includes(id)) parsedIds.push(id);
        });
    }
    if (singleHighlight && singleHighlight.toLowerCase() !== "all") {
      singleHighlight
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
        .forEach((id) => {
          if (!parsedIds.includes(id)) parsedIds.push(id);
        });
    }

    if (parsedIds.length > 0 || paramSearch) {
      state.setViewMode("ledger");
      if (paramYear) {
        state.setSelectedYear(paramYear);
      } else if (parsedIds.length > 0 || paramSearch) {
        state.setSelectedYear("all");
      }
      if (paramCategory === "active" || paramCategory === "lost" || paramCategory === "all") {
        state.setCategory(paramCategory);
      } else if (parsedIds.length > 0 || paramSearch) {
        state.setCategory("all");
      }
      if (rawTenureIds && parsedIds.length > 0) {
        state.setFocusedTenureIds(parsedIds);
      } else {
        state.setFocusedTenureIds([]);
      }
      if (paramSearch && !rawTenureIds) {
        state.setSearch(paramSearch);
      } else if (rawTenureIds) {
        state.setSearch("");
      }
    }

    if (parsedIds.length > 0) {
      setHighlightedTenureId(parsedIds[0]);
      setHighlightedTenureIds(new Set(parsedIds));
      pendingScrollIdRef.current = parsedIds[0];
      if (shouldSelect) {
        pendingSelectIdsRef.current = parsedIds;
      }

      const clearTimer = setTimeout(() => {
        setHighlightedTenureId(null);
        setHighlightedTenureIds(new Set());
        try {
          const currentUrl = new URL(window.location.href);
          let changed = false;
          for (const k of ["highlight_tenure", "highlight", "t"]) {
            if (currentUrl.searchParams.has(k)) {
              currentUrl.searchParams.delete(k);
              changed = true;
            }
          }
          if (changed) {
            window.history.replaceState(
              {},
              "",
              currentUrl.pathname +
                (currentUrl.search ? `?${currentUrl.searchParams.toString()}` : "")
            );
          }
        } catch {}
      }, 4500);

      return () => clearTimeout(clearTimer);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  // Apply pending auto-selection and smooth scroll once ledger rows finish loading
  useEffect(() => {
    if (state.loadingTenures || state.tenures.length === 0) return;
    const loadedSet = new Set(state.tenures.map((t) => t.id));

    if (pendingSelectIdsRef.current.length > 0) {
      const matched = pendingSelectIdsRef.current.filter((id) => loadedSet.has(id));
      if (matched.length > 0) {
        state.setSelectedTenureIds(matched);
        pendingSelectIdsRef.current = [];
      }
    }

    if (pendingScrollIdRef.current && loadedSet.has(pendingScrollIdRef.current)) {
      const scrollId = pendingScrollIdRef.current;
      pendingScrollIdRef.current = null;
      setTimeout(() => {
        const el = document.getElementById(`tenure-row-${scrollId}`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }, 120);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.loadingTenures, state.tenures]);

  const hasOpenLedgerModal = Boolean(
    modals.activeDrawerTenureId ||
      modals.addVehicleModalOpen ||
      modals.editingTenure ||
      modals.covernoteUploadTenure ||
      modals.hitConfirmTenure ||
      modals.issuePolicyModalTenure ||
      modals.missModalTenure ||
      modals.revertHitModalTenure ||
      modals.amendPlateModalOpen ||
      subagentDialogOpen ||
      activeChangeLogTenure
  );

  const realtime = useRealtimeSync({
    scope: "ledger",
    resourceId: "all",
    paused: isHeld,
    debounceMs: 1500,
    hasUnsavedChanges: hasOpenLedgerModal,
    onRemoteUpdate: () => {
      void state.loadMonths({ silent: true });
      void state.loadStageSummary({ silent: true });
      void state.loadTenures({ silent: true });
      void state.loadPinnedTenures({ silent: true });
      void state.loadYoyStats({ silent: true });
    },
  });

  const handleToggleHold = useCallback(() => {
    const next = !isHeld;
    setIsHeld(next);
    try {
      if (typeof window !== "undefined") {
        if (next) {
          window.sessionStorage.setItem("rl_ledger_hold", "1");
        } else {
          window.sessionStorage.removeItem("rl_ledger_hold");
        }
      }
    } catch {}
    if (next) {
      toast("Ledger held — automatic refreshes paused.", "info");
    } else if (realtime.pendingUpdateCount > 0) {
      void realtime.refreshNow();
      toast("Ledger resumed & synced.", "success");
    } else {
      toast("Ledger resumed live sync.", "info");
    }
  }, [isHeld, realtime, toast]);

  useEffect(() => {
    if (modals.activeDrawerTenureId) {
      void realtime.reportEditing(`tenure:${modals.activeDrawerTenureId}`);
    } else if (modals.addVehicleModalOpen) {
      void realtime.reportEditing("new-vehicle");
    } else {
      void realtime.clearEditing();
    }
  }, [modals.activeDrawerTenureId, modals.addVehicleModalOpen, realtime.reportEditing, realtime.clearEditing]);

  return (
    <div className="space-y-4">
      <RealtimePresenceBanner
        connected={realtime.connected}
        syncMode={realtime.syncMode}
        otherEditors={realtime.otherEditors}
        primaryEditor={realtime.primaryEditor}
        isPrimaryEditor={realtime.isPrimaryEditor}
        pendingUpdate={isHeld ? null : realtime.pendingUpdate}
        onRefreshNow={() => void realtime.refreshNow()}
        onDismissPending={realtime.dismissPendingUpdate}
      />

      {isHeld && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs text-amber-950"
        >
          <div className="flex items-center gap-2 min-w-0">
            <Pause size={14} weight="fill" className="text-amber-700 shrink-0" />
            <span className="font-semibold">
              Ledger Held — automatic background refreshes are paused while you work.
            </span>
            {realtime.pendingUpdateCount > 0 && (
              <span className="rounded bg-white border border-amber-300 px-1.5 py-0.5 text-[10.5px] font-bold text-amber-900">
                {realtime.pendingUpdateCount} update{realtime.pendingUpdateCount === 1 ? "" : "s"} waiting
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => void realtime.refreshNow()}
              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-amber-400 bg-white hover:bg-amber-100 px-2.5 py-1 text-[11px] font-bold text-amber-950 cursor-pointer transition-colors"
            >
              <ArrowsClockwise className={`w-3 h-3 ${state.isRefreshingTenures ? "animate-spin" : ""}`} />
              <span>Refresh Once</span>
            </button>
            <button
              type="button"
              onClick={handleToggleHold}
              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[#1b1717] hover:bg-black px-2.5 py-1 text-[11px] font-bold text-white cursor-pointer transition-colors"
            >
              <Play size={11} weight="fill" />
              <span>Resume Live</span>
            </button>
          </div>
        </div>
      )}

      {state.loadError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-red-300 bg-red-50 px-3.5 py-2.5 text-xs font-semibold text-red-900"
        >
          <span>Could not load ledger data: {state.loadError}</span>
          <button
            type="button"
            onClick={state.retryAll}
            className="rounded border border-red-300 bg-white px-2.5 py-1 text-[11px] font-bold text-red-900 hover:bg-red-100 cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}
      {/* 1. SMART VIEWS BAR */}
      <LedgerKpiCards
        summary={state.summary}
        loadingSummary={state.loadingSummary}
        category={state.category}
        stageFilter={state.stageFilter}
        pendingStaffId={state.pendingStaffId}
        activeTenuresTotal={state.activeTenuresTotal}
        issuedCount={state.issuedCount}
        onSelectSmartView={(viewId) => {
          if (viewId === "all") {
            state.setPendingStaffId("all");
            state.setStageFilter("all");
            state.setCategory("active");
          } else if (viewId === "my_pending") {
            if (state.pendingStaffId === "me") {
              state.setPendingStaffId("all");
            } else {
              state.setPendingStaffId("me");
              state.setCategory("active");
              state.setStageFilter("all");
            }
          } else if (viewId === "Close - Lose") {
            state.setPendingStaffId("all");
            state.setCategory("lost");
            state.setStageFilter("all");
          } else {
            state.setPendingStaffId("all");
            state.setCategory("active");
            state.setStageFilter(state.stageFilter === viewId ? "all" : viewId);
          }
        }}
      />

      {/* 2. DATE RANGES, TABS, SEARCH & BULK ACTIONS CONTROLS */}
      <LedgerFiltersBar
        selectedYear={state.selectedYear}
        onSelectYear={state.setSelectedYear}
        selectedMonth={state.selectedMonth}
        onSelectMonth={state.setSelectedMonth}
        anchor={state.anchor}
        onSelectAnchor={state.setAnchor}
        availableYears={state.availableYears}
        monthsOfYear={state.monthsOfYear}
        allYearsSummary={state.allYearsSummary}
        yoyStats={state.yoyStats}
        loadingMonths={state.loadingMonths}
        onJumpToCurrentMonth={state.handleJumpToCurrentMonth}
        onScrollMonths={state.scrollMonths}
        monthScrollRef={state.monthScrollRef}
        onRefresh={() => {
          void state.loadMonths({ silent: true });
          void state.loadStageSummary({ silent: true });
          void state.loadTenures({ silent: true });
          void state.loadPinnedTenures({ silent: true });
          void state.loadYoyStats({ silent: true });
        }}
        isRefreshing={state.isRefreshingTenures}
        isHeld={isHeld}
        pendingUpdateCount={realtime.pendingUpdateCount}
        onToggleHold={handleToggleHold}
        category={state.category}
        onSelectCategory={state.setCategory}
        policyFilter={state.policyFilter}
        onSelectPolicyFilter={state.setPolicyFilter}
        plateFilter={state.plateFilter}
        onSelectPlateFilter={state.setPlateFilter}
        stageFilter={state.stageFilter}
        onClearStageFilter={() => state.setStageFilter("all")}
        tenuresCount={state.activeTenuresTotal}
        issuedCount={state.issuedCount}
        pendingCount={state.pendingCount}
        search={state.search}
        onSearchChange={state.setSearch}
        subagents={state.subagents}
        subagentFilter={state.subagentFilter}
        onSelectSubagentFilter={state.setSubagentFilter}
        pendingStaffId={state.pendingStaffId}
        onSelectPendingStaffId={state.setPendingStaffId}
        quoteStaffOptions={state.quoteStaffOptions}
        viewMode={state.viewMode}
        onSelectViewMode={state.setViewMode}
        showHidden={state.showHidden}
        onToggleShowHidden={() => state.setShowHidden(!state.showHidden)}
        onOpenAddVehicleModal={() => modals.setAddVehicleModalOpen(true)}
        onOpenAmendPlateModal={() => modals.openAmendPlateModal()}
        selectedTenureIds={state.selectedTenureIds}
        tenures={state.tenures}
        onBulkConfirmHit={state.handleBulkConfirmHit}
        onBulkDelete={state.handleBulkDelete}
        onPinSelected={state.pinSelectedTenures}
        onClearSelection={() => state.setSelectedTenureIds([])}
        confirmingBulk={state.confirmingBulk}
        deletingBulk={state.deletingBulk}
        density={state.density}
        onSelectDensity={state.setDensity}
        hiddenColumns={state.hiddenColumns}
        onToggleColumnVisibility={state.toggleColumnVisibility}
      />

      {/* Copilot Deep-Link Focus Banner */}
      {state.focusedTenureIds.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-950">
          <span className="font-semibold">
            Showing {state.focusedTenureIds.length} vehicle{state.focusedTenureIds.length === 1 ? "" : "s"} selected from AI Copilot
            {state.selectedTenureIds.length > 0 ? ` · ${state.selectedTenureIds.length} checked` : ""}
          </span>
          <button
            type="button"
            onClick={() => {
              pendingSelectIdsRef.current = [];
              pendingScrollIdRef.current = null;
              state.setFocusedTenureIds([]);
              state.setSelectedTenureIds([]);
              try {
                const url = new URL(window.location.href);
                url.searchParams.delete("tenure_ids");
                url.searchParams.delete("select");
                window.history.replaceState({}, "", url.pathname + (url.search ? `?${url.searchParams.toString()}` : ""));
              } catch {}
            }}
            className="rounded border border-emerald-400 bg-white px-2.5 py-1 text-[11px] font-bold text-emerald-900 hover:bg-emerald-100 cursor-pointer"
          >
            Show All Ledger
          </button>
        </div>
      )}

      {/* 3. VIEW 1: EXECUTIVE TABLE LEDGER */}
      {state.viewMode === "ledger" && (
        <LedgerTable
          loadingTenures={state.loadingTenures}
          isRefreshing={state.isRefreshingTenures}
          isHeld={isHeld}
          pendingUpdateCount={realtime.pendingUpdateCount}
          onToggleHold={handleToggleHold}
          onApplyPendingUpdates={() => void realtime.refreshNow()}
          tenures={state.tenures}
          totalTenures={state.totalTenures}
          page={state.page}
          pageSize={state.pageSize}
          onPageChange={state.setPage}
          vehicleGroups={state.vehicleGroups}
          selectedTenureIds={state.selectedTenureIds}
          sortBy={state.sortBy}
          sortDir={state.sortDir}
          category={state.category}
          selectedMonth={state.selectedMonth}
          selectedYear={state.selectedYear}
          highlightedTenureId={highlightedTenureId}
          highlightedTenureIds={highlightedTenureIds}
          promptedSubagentTenureId={promptedSubagentTenureId}
          density={state.density}
          hiddenColumns={state.hiddenColumns}
          search={state.search}
          onSort={state.handleSort}
          onResetSort={state.resetSort}
          onToggleSelectAll={state.handleToggleSelectAll}
          onToggleSelectGroup={state.handleToggleSelectGroup}
          pinnedTenureIds={state.pinnedTenureIds}
          onTogglePinTenure={state.togglePinTenure}
          onPinSelected={state.pinSelectedTenures}
          onClearPinned={state.clearPinnedTenures}
          onBulkDelete={state.handleBulkDelete}
          onClearSelection={() => state.setSelectedTenureIds([])}
          deletingBulk={state.deletingBulk}
          onPatchField={state.patchTenureField}
          onOpenCovernoteUpload={(tenure) => modals.setCovernoteUploadTenure(tenure)}
          onOpenHitModal={modals.handleOpenHitModal}
          onOpenRevertHitModal={modals.handleOpenRevertHitModal}
          onOpenMissModal={modals.handleOpenMissModal}
          onOpenDrawer={(id) => modals.setActiveDrawerTenureId(id)}
          onOpenEditModal={(tenure) => modals.setEditingTenure(tenure)}
          onOpenSubagentAssign={(tenure) => openSubagentDialogForTenure(tenure, null)}
          onOpenWorkspace={handleOpenWorkspace}
          quoteStaffOptions={state.quoteStaffOptions}
          quoteInsurerOptions={state.quoteInsurerOptions}
          stageFilter={state.stageFilter}
          onSelectStageFilter={state.setStageFilter}
          quoteTaskStatus={state.quoteTaskStatus}
          onSelectQuoteTaskStatus={state.setQuoteTaskStatus}
          quoteTaskCompanyId={state.quoteTaskCompanyId}
          onSelectQuoteTaskCompanyId={state.setQuoteTaskCompanyId}
          pendingStaffId={state.pendingStaffId}
          onSelectPendingStaffId={state.setPendingStaffId}
          onUpsertQuoteTask={state.addOrUpdateQuoteTask}
          onRemoveQuoteTask={state.removeQuoteTask}
          onOpenChangeLog={setActiveChangeLogTenure}
          onRequestSaveRecommendedSi={modals.handleRequestSaveRecommendedSi}
          hasActiveFilters={state.hasActiveFilters}
          onResetFilters={state.resetFilters}
        />
      )}

      {/* 4. VIEW 2: VISUAL CALENDAR VIEW */}
      {state.viewMode === "calendar" && (
        <LedgerCalendarView
          calendarData={state.calendarData}
          calendarVehicleFilter={state.calendarVehicleFilter}
          setCalendarVehicleFilter={state.setCalendarVehicleFilter}
          calendarVehicleOptions={state.calendarVehicleOptions}
          loadingCalendar={state.loadingCalendar}
          calendarDisplay={state.calendarDisplay}
          setCalendarDisplay={state.setCalendarDisplay}
          onOpenDrawer={(id) => modals.setActiveDrawerTenureId(id)}
        />
      )}

      {/* 5. DRAWERS & MODALS CONTAINER */}
      <LedgerModalsContainer
        modals={modals}
        state={state}
        onOpenWorkspaceByTenureId={handleOpenWorkspaceByTenureId}
      />

      <SubagentAssignDialog
        open={subagentDialogOpen}
        onOpenChange={(open) => {
          setSubagentDialogOpen(open);
          if (!open) {
            setSubagentGateMessage(null);
            setPendingWorkspaceNav(null);
            setPromptedSubagentTenureId(null);
          }
        }}
        target={subagentTarget}
        subagents={state.subagents}
        gateMessage={subagentGateMessage}
        onSubagentsChanged={state.loadSubagents}
        onAssigned={async () => {
          const pending = pendingWorkspaceNav;
          setPendingWorkspaceNav(null);
          setSubagentGateMessage(null);
          setPromptedSubagentTenureId(null);
          state.loadTenures();
          if (pending) {
            navigateWorkspaceUrl(pending.url, pending.openInNewTab);
          }
        }}
      />

      {/* 6. ACCESSIBLE BULK HIT CONFIRMATION DIALOG (Delete uses DeleteConfirmModal) */}
      <Dialog
        open={state.pendingBulkAction === "hit"}
        onOpenChange={(open) => {
          if (!open && !state.confirmingBulk) {
            state.setPendingBulkAction(null);
          }
        }}
        title={`Confirm HIT for ${state.selectedTenureIds.length} deal(s)?`}
        description="This marks all selected deals as Won / Issued Policy and creates upcoming renewal tenures for next year where applicable."
        onConfirm={state.confirmPendingBulkAction}
        confirmLabel={`Confirm Hit (${state.selectedTenureIds.length})`}
        confirmVariant="primary"
        loading={state.confirmingBulk}
      />

      <WorkspaceChangeLogDrawer
        tenureId={activeChangeLogTenure?.id ?? null}
        vehicleLabel={activeChangeLogTenure?.vehicle_no}
        customerName={activeChangeLogTenure?.customer_name}
        onClose={() => setActiveChangeLogTenure(null)}
      />
    </div>
  );
}
