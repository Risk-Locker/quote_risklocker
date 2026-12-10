"use client";

import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowsClockwise } from "@phosphor-icons/react";
import type { LedgerDensity, LedgerSortColumn, VehicleGroup, TenureRow } from "./types";
import { TenureRowComponent } from "./TenureRow";
import { resolveLedgerColumns, stickyVehicleOffset } from "./ledger-columns";
import { LedgerScrollRail } from "./LedgerScrollRail";
import { ColumnSortHeader, type SortOption } from "./ColumnSortPopover";

export interface LedgerTableProps {
  loadingTenures: boolean;
  tenures: TenureRow[];
  totalTenures?: number;
  page?: number;
  pageSize?: number;
  onPageChange?: (nextPage: number) => void;
  vehicleGroups: VehicleGroup[];
  selectedTenureIds: string[];
  sortBy: LedgerSortColumn;
  sortDir: "asc" | "desc";
  category: "active" | "lost" | "all";
  selectedMonth: string;
  selectedYear: string;
  highlightedTenureId: string | null;
  highlightedTenureIds?: Set<string>;
  promptedSubagentTenureId?: string | null;
  density?: LedgerDensity;
  hiddenColumns?: string[];
  search?: string;
  onSort: (column: LedgerSortColumn, dir?: "asc" | "desc") => void;
  onResetSort?: () => void;
  onToggleSelectAll: () => void;
  onToggleSelectGroup: (ids: string[], isSelected: boolean) => void;
  onDeleteTarget: (target: { id: string; vehicleNo: string; allIds: string[] }) => void;
  onPatchField: (tenureId: string, updates: Partial<TenureRow>) => Promise<void>;
  onOpenCovernoteUpload: (tenure: TenureRow) => void;
  onOpenHitModal: (tenure: TenureRow) => void;
  onOpenRevertHitModal: (tenure: TenureRow) => void;
  onOpenMissModal: (tenure: TenureRow) => void;
  onOpenDrawer: (id: string) => void;
  onOpenEditModal: (tenure: TenureRow) => void;
  onOpenSubagentAssign: (tenure: TenureRow) => void;
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
  hasActiveFilters?: boolean;
  onResetFilters?: () => void;
}

const CUSTOMER_VEHICLE_SORT_OPTIONS: SortOption[] = [
  { key: "customer_name", label: "Customer Name", shortBadge: "Name", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
  { key: "vehicle_no", label: "Vehicle Plate No.", shortBadge: "Plate", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
  { key: "car_model", label: "Brand / Model", shortBadge: "Model", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
  { key: "manufacture_year", label: "Year of Manufacture (YOM)", shortBadge: "YOM", ascLabel: "Oldest", descLabel: "Newest", defaultDir: "desc" },
  { key: "created_by", label: "Created By (Staff)", shortBadge: "Staff", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
];

const SUBAGENT_SORT_OPTIONS: SortOption[] = [
  { key: "subagent", label: "Subagent Name", shortBadge: "Name", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
  { key: "subagent_status", label: "Assignment Status", shortBadge: "Status", ascLabel: "Assigned 1st", descLabel: "Unassigned 1st", defaultDir: "desc" },
];

const COVERAGE_SORT_OPTIONS: SortOption[] = [
  { key: "coverage_end_date", label: "Expiry Date", shortBadge: "Expiry", ascLabel: "Soonest", descLabel: "Latest", defaultDir: "asc" },
  { key: "coverage_start_date", label: "Start Date", shortBadge: "Start", ascLabel: "Earliest", descLabel: "Latest", defaultDir: "asc" },
  { key: "policy_status", label: "Policy Status", shortBadge: "Status", ascLabel: "Issued 1st", descLabel: "Pending 1st", defaultDir: "asc" },
];

const STAGE_SORT_OPTIONS: SortOption[] = [
  { key: "stage_order", label: "Pipeline Order", shortBadge: "Pipe", ascLabel: "Start → End", descLabel: "End → Start", defaultDir: "asc" },
  { key: "days_in_stage", label: "Days in Stage", shortBadge: "Days", ascLabel: "Shortest", descLabel: "Longest", defaultDir: "desc" },
  { key: "stage", label: "Stage Name (A–Z)", shortBadge: "A–Z", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
];

const EXCESS_SORT_OPTIONS: SortOption[] = [
  { key: "analysis_excess", label: "Excess vs Last Policy", shortBadge: "Excess", ascLabel: "Good (Green) 1st", descLabel: "Alert (Red) 1st", defaultDir: "desc" },
];

const PREMIUM_SORT_OPTIONS: SortOption[] = [
  { key: "analysis_premium", label: "Premium vs Last Policy", shortBadge: "Prem", ascLabel: "Good (Green) 1st", descLabel: "Alert (Red) 1st", defaultDir: "desc" },
];

const NCD_SORT_OPTIONS: SortOption[] = [
  { key: "analysis_ncd", label: "NCD vs Last Policy", shortBadge: "NCD", ascLabel: "Good (Green) 1st", descLabel: "Alert (Red) 1st", defaultDir: "desc" },
];

const QUOTES_SORT_OPTIONS: SortOption[] = [
  { key: "last_activity", label: "Latest Activity", shortBadge: "Recent", ascLabel: "Oldest", descLabel: "Newest", defaultDir: "desc" },
  { key: "quote_amount", label: "Rank 1 Amount (RM)", shortBadge: "RM", ascLabel: "Lowest RM", descLabel: "Highest RM", defaultDir: "asc" },
  { key: "insurer_name", label: "Insurer Name", shortBadge: "Insurer", ascLabel: "A → Z", descLabel: "Z → A", defaultDir: "asc" },
  { key: "quote_count", label: "Quote Count", shortBadge: "Count", ascLabel: "Fewest", descLabel: "Most", defaultDir: "desc" },
];

const CREATED_AT_SORT_OPTIONS: SortOption[] = [
  { key: "created_at", label: "Ledger Created Date", shortBadge: "Date", ascLabel: "Oldest", descLabel: "Newest", defaultDir: "desc" },
];

export function LedgerTable({
  loadingTenures,
  tenures,
  totalTenures,
  page = 1,
  pageSize = 100,
  onPageChange,
  vehicleGroups,
  selectedTenureIds,
  sortBy,
  sortDir,
  category,
  selectedMonth,
  selectedYear,
  highlightedTenureId,
  highlightedTenureIds,
  promptedSubagentTenureId,
  density = "comfortable",
  hiddenColumns = [],
  search = "",
  onSort,
  onResetSort,
  onToggleSelectAll,
  onToggleSelectGroup,
  onDeleteTarget,
  onPatchField,
  onOpenCovernoteUpload,
  onOpenHitModal,
  onOpenRevertHitModal,
  onOpenMissModal,
  onOpenDrawer,
  onOpenEditModal,
  onOpenSubagentAssign,
  onOpenWorkspace,
  hasActiveFilters = false,
  onResetFilters,
}: LedgerTableProps) {
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const subHeaderRef = useRef<HTMLDivElement>(null);
  const tableRef = useRef<HTMLTableElement>(null);
  const theadRef = useRef<HTMLTableSectionElement>(null);
  const pinnedHeaderScrollRef = useRef<HTMLDivElement>(null);
  const syncingHorizontalRef = useRef<"body" | "header" | null>(null);

  const [isHeaderPinned, setIsHeaderPinned] = useState(false);
  const [colMetrics, setColMetrics] = useState<{ tableWidth: number; leafWidths: number[] }>({
    tableWidth: 0,
    leafWidths: [],
  });

  const layout = resolveLedgerColumns(density, hiddenColumns);
  const vehicleStickyLeft = stickyVehicleOffset(layout.isCompact);
  const headerRowSpan = layout.showPolicyAnalysis ? 2 : 1;

  const orderedLeafKeys = useMemo(() => {
    const keys = ["select", "vehicle", "subagent", "coverage", "stage"];
    if (layout.showPolicyAnalysis) keys.push("excess", "premium", "ncd");
    if (layout.showQuotes) keys.push("quotes");
    if (layout.showCreatedAt) keys.push("created_at");
    keys.push("actions");
    return keys;
  }, [layout.showPolicyAnalysis, layout.showQuotes, layout.showCreatedAt]);

  const measureMetrics = useCallback(() => {
    const tbl = tableRef.current;
    const thd = theadRef.current;
    if (!tbl || !thd) return;
    const tableWidth = tbl.getBoundingClientRect().width;
    const leafWidths = orderedLeafKeys.map((key) => {
      const cell = thd.querySelector<HTMLElement>(`[data-col-key="${key}"]`);
      return cell ? cell.getBoundingClientRect().width : 0;
    });
    if (tableWidth <= 0 || leafWidths.some((w) => w <= 0)) return;
    setColMetrics((prev) => {
      if (
        Math.abs(prev.tableWidth - tableWidth) < 0.5 &&
        prev.leafWidths.length === leafWidths.length &&
        prev.leafWidths.every((w, idx) => Math.abs(w - leafWidths[idx]) < 0.5)
      ) {
        return prev;
      }
      return { tableWidth, leafWidths };
    });
  }, [orderedLeafKeys]);

  const updatePinnedState = useCallback(() => {
    const sub = subHeaderRef.current;
    const thd = theadRef.current;
    const tbl = tableRef.current;
    if (!sub || !thd || !tbl) {
      setIsHeaderPinned(false);
      return;
    }
    const subBottom = sub.getBoundingClientRect().bottom;
    const thdRect = thd.getBoundingClientRect();
    const tblRect = tbl.getBoundingClientRect();
    const shouldPin = thdRect.top < subBottom - 1 && tblRect.bottom > subBottom + thdRect.height + 16;
    setIsHeaderPinned((prev) => (prev === shouldPin ? prev : shouldPin));
  }, []);

  useEffect(() => {
    measureMetrics();
    updatePinnedState();

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(() => {
        measureMetrics();
        updatePinnedState();
      });
      if (tableRef.current) ro.observe(tableRef.current);
      if (scrollContainerRef.current) ro.observe(scrollContainerRef.current);
    }

    const onViewportChange = () => {
      updatePinnedState();
    };
    const onResize = () => {
      measureMetrics();
      updatePinnedState();
    };

    window.addEventListener("scroll", onViewportChange, { passive: true });
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("scroll", onViewportChange);
      window.removeEventListener("resize", onResize);
      ro?.disconnect();
    };
  }, [measureMetrics, updatePinnedState, density, hiddenColumns, tenures.length, loadingTenures]);

  useLayoutEffect(() => {
    const bodyEl = scrollContainerRef.current;
    const headEl = pinnedHeaderScrollRef.current;
    if (bodyEl && headEl && Math.abs(headEl.scrollLeft - bodyEl.scrollLeft) > 0.5) {
      headEl.scrollLeft = bodyEl.scrollLeft;
    }
  }, [isHeaderPinned, colMetrics]);

  const handleBodyScroll = useCallback(() => {
    if (syncingHorizontalRef.current === "header") return;
    const bodyEl = scrollContainerRef.current;
    const headEl = pinnedHeaderScrollRef.current;
    if (!bodyEl || !headEl) return;
    syncingHorizontalRef.current = "body";
    headEl.scrollLeft = bodyEl.scrollLeft;
    requestAnimationFrame(() => {
      syncingHorizontalRef.current = null;
    });
  }, []);

  const handlePinnedHeaderScroll = useCallback(() => {
    if (syncingHorizontalRef.current === "body") return;
    const bodyEl = scrollContainerRef.current;
    const headEl = pinnedHeaderScrollRef.current;
    if (!bodyEl || !headEl) return;
    syncingHorizontalRef.current = "header";
    bodyEl.scrollLeft = headEl.scrollLeft;
    requestAnimationFrame(() => {
      syncingHorizontalRef.current = null;
    });
  }, []);

  const renderHeaderRows = () => (
    <>
      <tr>
        <th
          data-col-key="select"
          rowSpan={headerRowSpan}
          className={`${layout.widths.select} text-center sticky left-0 z-30 bg-[#f9f9fb] align-middle ${layout.isCompact ? "py-1.5 px-1" : "py-2.5 px-1"}`}
        >
          <div className="flex items-center justify-center">
            <input
              type="checkbox"
              checked={tenures.length > 0 && selectedTenureIds.length === tenures.length}
              onChange={onToggleSelectAll}
              className="w-3.5 h-3.5 rounded border-neutral-300 text-neutral-900 focus:ring-neutral-900 cursor-pointer"
              title="Select all policies on this page"
              aria-label="Select all policies on this page"
            />
          </div>
        </th>

        <th
          data-col-key="vehicle"
          rowSpan={headerRowSpan}
          className={`sticky ${vehicleStickyLeft} z-30 bg-[#f9f9fb] border-r border-neutral-200/90 shadow-[4px_0_6px_-2px_rgba(0,0,0,0.06)] align-middle ${layout.cellPadding} ${layout.widths.vehicle}`}
        >
          <ColumnSortHeader
            label="Customer & Vehicle"
            options={CUSTOMER_VEHICLE_SORT_OPTIONS}
            sortBy={sortBy}
            sortDir={sortDir}
            onSelectSort={onSort}
            onResetSort={onResetSort}
            compact={layout.isCompact}
            title="Sort by Customer Name, Plate, Brand/Model, YOM, or Staff"
          />
        </th>

        <th
          data-col-key="subagent"
          rowSpan={headerRowSpan}
          className={`align-middle ${layout.cellPadding} ${layout.widths.subagent}`}
        >
          <ColumnSortHeader
            label="Subagent"
            options={SUBAGENT_SORT_OPTIONS}
            sortBy={sortBy}
            sortDir={sortDir}
            onSelectSort={onSort}
            onResetSort={onResetSort}
            compact={layout.isCompact}
            title="Sort by Subagent Name or Assignment Status"
          />
        </th>

        <th
          data-col-key="coverage"
          rowSpan={headerRowSpan}
          className={`align-middle ${layout.cellPadding} ${layout.widths.coverage}`}
        >
          <ColumnSortHeader
            label="Period / Expiry"
            options={COVERAGE_SORT_OPTIONS}
            sortBy={sortBy}
            sortDir={sortDir}
            onSelectSort={onSort}
            onResetSort={onResetSort}
            compact={layout.isCompact}
            title="Sort by Expiry Date, Start Date, or Policy Status"
          />
        </th>

        <th
          data-col-key="stage"
          rowSpan={headerRowSpan}
          className={`align-middle ${layout.cellPadding} ${layout.widths.stage}`}
        >
          <ColumnSortHeader
            label="Timeline & Stage"
            options={STAGE_SORT_OPTIONS}
            sortBy={sortBy}
            sortDir={sortDir}
            onSelectSort={onSort}
            onResetSort={onResetSort}
            compact={layout.isCompact}
            title="Sort by Pipeline Order, Days in Stage, or Stage Name"
          />
        </th>

        {layout.showPolicyAnalysis && (
          <th
            colSpan={3}
            className={`text-center border-x border-neutral-200/80 border-b border-b-neutral-200/80 bg-[#f3f3f6] text-neutral-800 ${
              layout.isCompact ? "py-1 px-2 text-[10px]" : "py-1.5 px-2 text-[10.5px]"
            }`}
            title="Rank 1 quotation vs Previous Policy comparison"
          >
            Policy Analysis
          </th>
        )}

        {layout.showQuotes && (
          <th
            data-col-key="quotes"
            rowSpan={headerRowSpan}
            className={`align-middle ${layout.cellPadding} ${layout.widths.quotes}`}
          >
            <ColumnSortHeader
              label="Latest Quote & Link"
              options={QUOTES_SORT_OPTIONS}
              sortBy={sortBy}
              sortDir={sortDir}
              onSelectSort={onSort}
              onResetSort={onResetSort}
              compact={layout.isCompact}
              title="Sort by Latest Activity, Amount, Insurer, or Quote Count"
            />
          </th>
        )}

        {layout.showCreatedAt && (
          <th
            data-col-key="created_at"
            rowSpan={headerRowSpan}
            className={`align-middle ${layout.cellPadding} ${layout.widths.createdAt}`}
          >
            <ColumnSortHeader
              label="Ledger Created"
              options={CREATED_AT_SORT_OPTIONS}
              sortBy={sortBy}
              sortDir={sortDir}
              onSelectSort={onSort}
              onResetSort={onResetSort}
              compact={layout.isCompact}
              title="Sort by Ledger Created Date"
            />
          </th>
        )}

        <th
          data-col-key="actions"
          rowSpan={headerRowSpan}
          className={`text-right sticky right-0 z-30 bg-[#f9f9fb] border-l border-neutral-200/80 shadow-[-4px_0_6px_-2px_rgba(0,0,0,0.05)] align-middle ${layout.cellPadding} ${layout.widths.actions}`}
        >
          Actions
        </th>
      </tr>

      {layout.showPolicyAnalysis && (
        <tr className="bg-[#f6f6f9] text-[10px] font-bold uppercase tracking-wider text-neutral-600">
          <th
            data-col-key="excess"
            className={`text-center border-l border-neutral-200/80 ${layout.isCompact ? "py-1 px-1" : "py-1.5 px-1.5"} ${layout.widths.analysisSub}`}
          >
            <ColumnSortHeader
              label="Excess"
              options={EXCESS_SORT_OPTIONS}
              sortBy={sortBy}
              sortDir={sortDir}
              onSelectSort={onSort}
              onResetSort={onResetSort}
              align="center"
              compact
              title="Is Rank 1 Excess >= Previous Policy? (Yes = Red, No = Green)"
            />
          </th>
          <th
            data-col-key="premium"
            className={`text-center border-l border-neutral-200/60 ${layout.isCompact ? "py-1 px-1" : "py-1.5 px-1.5"} ${layout.widths.analysisSub}`}
          >
            <ColumnSortHeader
              label="Premium"
              options={PREMIUM_SORT_OPTIONS}
              sortBy={sortBy}
              sortDir={sortDir}
              onSelectSort={onSort}
              onResetSort={onResetSort}
              align="center"
              compact
              title="Is Rank 1 Insurance Premium >= Previous Policy? (Yes = Red, No = Green)"
            />
          </th>
          <th
            data-col-key="ncd"
            className={`text-center border-l border-neutral-200/60 border-r border-r-neutral-200/80 ${layout.isCompact ? "py-1 px-1" : "py-1.5 px-1.5"} ${layout.widths.analysisSub}`}
          >
            <ColumnSortHeader
              label="NCD"
              options={NCD_SORT_OPTIONS}
              sortBy={sortBy}
              sortDir={sortDir}
              onSelectSort={onSort}
              onResetSort={onResetSort}
              align="center"
              compact
              title="Is Rank 1 NCD >= Previous Policy? (Yes = Green, No = Red)"
            />
          </th>
        </tr>
      )}
    </>
  );

  const showPinnedColumnBar =
    isHeaderPinned &&
    colMetrics.tableWidth > 0 &&
    colMetrics.leafWidths.length === orderedLeafKeys.length;

  return (
    <div className="bg-white border border-neutral-200/90 rounded-[var(--rl-radius)] overflow-clip shadow-2xs flex flex-col">
      {/* Sticky Table Sub-Header & Pinned Column Bar */}
      <div
        ref={subHeaderRef}
        className="sticky top-0 z-40 bg-[#f9f9fb] border-b border-neutral-200/80 shadow-2xs"
      >
        <div className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-bold text-neutral-800 text-[11px] uppercase tracking-wider">
              {category === "lost" ? "Lost Client Records" : "Active Renewal Policies"} ({totalTenures ?? tenures.length})
            </span>
            {layout.isCompact && (
              <span
                className="px-1.5 py-0.5 rounded-[var(--rl-radius-sm)] bg-neutral-200/80 text-neutral-800 text-[10px] font-bold"
                title="Compact layout compresses padding and hides Ledger Created. Switch to Normal for Ledger Created column."
              >
                Compact View · {layout.visibleGroupCount} Cols
              </span>
            )}
            {hiddenColumns.length > 0 && (
              <span className="px-1.5 py-0.5 rounded-[var(--rl-radius-sm)] bg-amber-100 text-amber-900 text-[10px] font-bold">
                {hiddenColumns.length} col{hiddenColumns.length === 1 ? "" : "s"} hidden
              </span>
            )}
          </div>
          {layout.isCompact && (
            <span className="text-[10.5px] text-neutral-400 hidden sm:inline">
              Secondary metadata (Ledger Created) available in Normal mode
            </span>
          )}
        </div>

        {showPinnedColumnBar && (
          <div className="absolute top-full left-0 right-0 z-40 bg-[#f9f9fb] border-b border-neutral-300/90 shadow-sm">
            <div
              ref={pinnedHeaderScrollRef}
              onScroll={handlePinnedHeaderScroll}
              className="overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden relative"
            >
              <table
                className="table-fixed text-left text-xs whitespace-nowrap"
                style={{ width: `${colMetrics.tableWidth}px` }}
              >
                <colgroup>
                  {colMetrics.leafWidths.map((w, idx) => (
                    <col key={orderedLeafKeys[idx]} style={{ width: `${w}px` }} />
                  ))}
                </colgroup>
                <thead className="bg-[#f9f9fb] text-[11px] font-bold uppercase tracking-wider text-neutral-600">
                  {renderHeaderRows()}
                </thead>
              </table>
            </div>
          </div>
        )}
      </div>

      <div
        ref={scrollContainerRef}
        onScroll={handleBodyScroll}
        className="overflow-x-auto scrollbar-thin relative"
      >
        <table ref={tableRef} className="w-full text-left text-xs whitespace-nowrap">
          <thead
            ref={theadRef}
            className="bg-[#f9f9fb] border-b border-neutral-200/80 text-[11px] font-bold uppercase tracking-wider text-neutral-600"
          >
            {renderHeaderRows()}
          </thead>

          <tbody className="divide-y divide-neutral-100">
            {loadingTenures ? (
              <tr>
                <td colSpan={layout.columnCount} className="py-14 text-center text-neutral-400">
                  <ArrowsClockwise className="w-5 h-5 animate-spin mx-auto mb-2 text-neutral-500" />
                  Loading Motor Renewal Ledger...
                </td>
              </tr>
            ) : tenures.length === 0 || vehicleGroups.length === 0 ? (
              <tr>
                <td colSpan={layout.columnCount} className="py-14 text-center text-neutral-500">
                  <div className="flex flex-col items-center gap-2.5">
                    <span>
                      {category === "lost"
                        ? "No lost client records found matching the active filters."
                        : `No active renewal policies found for ${selectedMonth === "all" ? selectedYear : selectedMonth}.`}
                    </span>
                    {hasActiveFilters && onResetFilters && (
                      <button
                        type="button"
                        onClick={onResetFilters}
                        className="rounded-md border border-neutral-300 bg-white px-3 py-1 text-xs font-semibold text-neutral-800 hover:bg-neutral-50 cursor-pointer shadow-2xs"
                      >
                        Reset Filters
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ) : (
              vehicleGroups.map((group) => (
                <TenureRowComponent
                  key={group.mainTenure.id}
                  group={group}
                  selectedTenureIds={selectedTenureIds}
                  onToggleSelectGroup={onToggleSelectGroup}
                  onDeleteTarget={onDeleteTarget}
                  highlightedTenureId={highlightedTenureId}
                  highlightedTenureIds={highlightedTenureIds}
                  promptedSubagentTenureId={promptedSubagentTenureId}
                  density={density}
                  hiddenColumns={hiddenColumns}
                  search={search}
                  onPatchField={onPatchField}
                  onOpenCovernoteUpload={onOpenCovernoteUpload}
                  onOpenHitModal={onOpenHitModal}
                  onOpenRevertHitModal={onOpenRevertHitModal}
                  onOpenMissModal={onOpenMissModal}
                  onOpenDrawer={onOpenDrawer}
                  onOpenEditModal={onOpenEditModal}
                  onOpenSubagentAssign={onOpenSubagentAssign}
                  onOpenWorkspace={onOpenWorkspace}
                />
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Viewport-sticky Horizontal Pan Rail (visible whenever table overflows viewport width) */}
      <LedgerScrollRail
        scrollTargetRef={scrollContainerRef}
        recomputeDeps={[tenures.length, density, hiddenColumns.join(","), loadingTenures]}
      />

      {/* Server Pagination Footer */}
      {(totalTenures ?? tenures.length) > pageSize && onPageChange && (
        <div className="flex items-center justify-between px-3 py-2 bg-[#f9f9fb] border-t border-neutral-200/80 text-xs text-neutral-600">
          <span>
            Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, totalTenures ?? tenures.length)} of{" "}
            {totalTenures ?? tenures.length} policies
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1 || loadingTenures}
              onClick={() => onPageChange(page - 1)}
              className="px-2.5 py-1 rounded border border-neutral-200 bg-white hover:bg-neutral-50 disabled:opacity-40 cursor-pointer font-semibold"
            >
              Prev
            </button>
            <span className="px-2 font-mono font-bold text-neutral-800">
              Page {page} / {Math.max(1, Math.ceil((totalTenures ?? tenures.length) / pageSize))}
            </span>
            <button
              type="button"
              disabled={page * pageSize >= (totalTenures ?? tenures.length) || loadingTenures}
              onClick={() => onPageChange(page + 1)}
              className="px-2.5 py-1 rounded border border-neutral-200 bg-white hover:bg-neutral-50 disabled:opacity-40 cursor-pointer font-semibold"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
