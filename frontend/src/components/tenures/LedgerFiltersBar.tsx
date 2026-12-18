"use client";

import React, { useMemo } from "react";
import {
  CalendarBlank,
  CaretLeft,
  CaretRight,
  ArrowsClockwise,
  ArrowsLeftRight,
  Archive,
  Columns,
  Pause,
  Play,
  Table,
  Plus,
} from "@phosphor-icons/react";
import type { SubagentItem } from "@/components/subagents/types";
import type { LedgerAnchor, YoYStatItem, TenureRow, QuoteStaffOption } from "./types";
import { TenureBulkActions } from "./TenureBulkActions";
import { LedgerSearchInput } from "./LedgerSearchInput";

export interface MonthDisplayItem {
  month: string;
  label: string;
  start_count: number;
  end_count: number;
  total: number;
  cars: number;
}

export interface LedgerFiltersBarProps {
  // Year & Month filters
  selectedYear: string;
  onSelectYear: (year: string) => void;
  selectedMonth: string;
  onSelectMonth: (month: string) => void;
  anchor: LedgerAnchor;
  onSelectAnchor: (anchor: LedgerAnchor) => void;
  availableYears: string[];
  monthsOfYear: MonthDisplayItem[];
  allYearsSummary: { total: number; cars: number; active: number; lost: number } | null;
  yoyStats: YoYStatItem[];
  loadingMonths: boolean;
  onJumpToCurrentMonth: () => void;
  onScrollMonths: (direction: "left" | "right") => void;
  monthScrollRef: React.RefObject<HTMLDivElement | null>;
  onRefresh: () => void;
  isRefreshing?: boolean;
  isHeld?: boolean;
  pendingUpdateCount?: number;
  onToggleHold?: () => void;

  // Category & Policy status
  category: "active" | "lost" | "all";
  onSelectCategory: (category: "active" | "lost" | "all") => void;
  policyFilter: "all" | "issued" | "pending";
  onSelectPolicyFilter: (filter: "all" | "issued" | "pending") => void;
  plateFilter?: "all" | "plated" | "unplated";
  onSelectPlateFilter?: (filter: "all" | "plated" | "unplated") => void;
  stageFilter: string;
  onClearStageFilter: () => void;

  // Search & Counts
  tenuresCount: number;
  issuedCount: number;
  pendingCount: number;
  search: string;
  onSearchChange: (search: string) => void;
  subagents?: SubagentItem[];
  subagentFilter?: string;
  onSelectSubagentFilter?: (value: string) => void;
  pendingStaffId?: string;
  onSelectPendingStaffId?: (value: string) => void;
  quoteStaffOptions?: QuoteStaffOption[];

  // View modes & toggles
  viewMode: "ledger" | "calendar";
  onSelectViewMode: (mode: "ledger" | "calendar") => void;
  showHidden: boolean;
  onToggleShowHidden: () => void;
  onOpenAddVehicleModal: () => void;
  onOpenAmendPlateModal?: () => void;

  // Density & Column compression
  density?: "comfortable" | "compact";
  onSelectDensity?: (density: "comfortable" | "compact") => void;
  hiddenColumns?: string[];
  onToggleColumnVisibility?: (col: string) => void;

  // Bulk actions
  selectedTenureIds: string[];
  tenures: TenureRow[];
  onBulkConfirmHit: () => Promise<void>;
  onBulkDelete: () => Promise<void>;
  onPinSelected?: () => void;
  onClearSelection: () => void;
  confirmingBulk?: boolean;
  deletingBulk?: boolean;
}

const OPTIONAL_COLUMNS = [
  { id: "to_quote", label: "To Quote (Checklist & PIC)" },
  { id: "policy_analysis", label: "Policy Analysis (Excess / Basic Prem / NCD)" },
  { id: "sum_insured", label: "Sum Insured (Detected / Recommended)" },
  { id: "last_activity", label: "Latest Quote & Workspace" },
  { id: "created_at", label: "Ledger Created" },
];

export function LedgerFiltersBar({
  selectedYear,
  onSelectYear,
  selectedMonth,
  onSelectMonth,
  anchor,
  onSelectAnchor,
  availableYears,
  monthsOfYear,
  allYearsSummary,
  yoyStats,
  loadingMonths,
  onJumpToCurrentMonth,
  onScrollMonths,
  monthScrollRef,
  onRefresh,
  isRefreshing = false,
  isHeld = false,
  pendingUpdateCount = 0,
  onToggleHold,

  category,
  onSelectCategory,
  policyFilter,
  onSelectPolicyFilter,
  plateFilter = "all",
  onSelectPlateFilter,
  stageFilter,
  onClearStageFilter,

  tenuresCount,
  issuedCount,
  pendingCount,
  search,
  onSearchChange,
  subagents = [],
  subagentFilter = "all",
  onSelectSubagentFilter,
  pendingStaffId = "all",
  onSelectPendingStaffId,
  quoteStaffOptions = [],

  viewMode,
  onSelectViewMode,
  showHidden,
  onToggleShowHidden,
  onOpenAddVehicleModal,
  onOpenAmendPlateModal,

  density = "comfortable",
  onSelectDensity,
  hiddenColumns = [],
  onToggleColumnVisibility,

  selectedTenureIds,
  tenures,
  onBulkConfirmHit,
  onBulkDelete,
  onPinSelected,
  onClearSelection,
  confirmingBulk = false,
  deletingBulk = false,
}: LedgerFiltersBarProps) {
  const [colMenuOpen, setColMenuOpen] = React.useState(false);
  const currentYear = useMemo(() => new Date().getFullYear().toString(), []);
  const currentMonthKey = useMemo(() => {
    return `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, "0")}`;
  }, []);

  return (
    <div className="space-y-2.5">
      {/* Compact Attio Date & Month Timeline Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={() => {
              onSelectYear("all");
              onSelectMonth("all");
              onSelectPolicyFilter("all");
            }}
            className={`px-2.5 py-1 rounded-[var(--rl-radius-sm)] text-[11.5px] font-medium transition-colors cursor-pointer flex items-center gap-1.5 ${
              selectedYear === "all"
                ? "bg-[#1b1717] text-white font-bold"
                : "bg-white text-[#454545] hover:bg-[#f2f2f7] border border-[#e5e5ea]"
            }`}
          >
            <span>All Years</span>
            {allYearsSummary && (
              <span className={`font-mono text-[10px] ${selectedYear === "all" ? "text-neutral-300" : "text-neutral-500"}`}>
                {allYearsSummary.total}
              </span>
            )}
          </button>

          {availableYears.map((yr) => {
            const isSelected = selectedYear === yr;
            const stat = yoyStats.find((s) => s.year === yr);
            const totalPolicies = stat ? stat.total : 0;
            const totalCars = stat ? stat.cars : 0;
            return (
              <button
                key={yr}
                type="button"
                onClick={() => {
                  onSelectYear(yr);
                  onSelectMonth("all");
                  onSelectPolicyFilter("all");
                }}
                className={`px-2.5 py-1 rounded-[var(--rl-radius-sm)] text-[11.5px] font-medium transition-colors cursor-pointer flex items-center gap-1.5 ${
                  isSelected
                    ? "bg-[#1b1717] text-white font-bold"
                    : "bg-white text-[#454545] hover:bg-[#f2f2f7] border border-[#e5e5ea]"
                }`}
                title={`${yr}: ${totalPolicies} policies · ${totalCars} cars`}
              >
                <span className="font-mono font-bold">{yr}</span>
                {yr === currentYear && (
                  <span className="text-[9px] text-amber-500" title="Current Year">
                    ●
                  </span>
                )}
                {totalPolicies > 0 && (
                  <span className={`font-mono text-[10px] ${isSelected ? "text-neutral-300" : "text-neutral-500"}`}>
                    {totalPolicies}
                  </span>
                )}
              </button>
            );
          })}

          <div
            className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white p-0.5 ml-1"
            role="group"
            aria-label="Date lens"
          >
            {(
              [
                { id: "all", label: "All", tip: "Policies starting or expiring without a renewal deal yet" },
                { id: "expiring", label: "Expiring", tip: "Policies expiring in this period (renewal pipeline)" },
                { id: "starting", label: "Starting", tip: "Policies starting in this period" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => onSelectAnchor(opt.id)}
                title={opt.tip}
                className={`px-2 py-0.5 rounded-[var(--rl-radius-sm)] text-[10.5px] font-semibold transition-colors cursor-pointer ${
                  anchor === opt.id
                    ? "bg-[#1b1717] text-white font-bold"
                    : "text-neutral-600 hover:text-neutral-900"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onJumpToCurrentMonth}
            className="text-[11px] font-semibold text-[#6e6e73] hover:text-[#1b1717] transition-colors px-2 py-1 rounded-[var(--rl-radius-sm)] bg-white hover:bg-[#f2f2f7] border border-[#e5e5ea] cursor-pointer"
          >
            Current Month
          </button>
          <div className="flex items-center rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white p-0.5">
            <button
              type="button"
              onClick={() => onScrollMonths("left")}
              className="p-0.5 hover:bg-[#f2f2f7] rounded text-[#6e6e73] hover:text-[#1b1717] cursor-pointer"
              aria-label="Scroll months left"
            >
              <CaretLeft size={12} weight="bold" />
            </button>
            <button
              type="button"
              onClick={() => onScrollMonths("right")}
              className="p-0.5 hover:bg-[#f2f2f7] rounded text-[#6e6e73] hover:text-[#1b1717] cursor-pointer"
              aria-label="Scroll months right"
            >
              <CaretRight size={12} weight="bold" />
            </button>
          </div>
          {onToggleHold && (
            <button
              type="button"
              onClick={onToggleHold}
              aria-pressed={isHeld}
              className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[11px] font-bold transition-colors cursor-pointer ${
                isHeld
                  ? "border-amber-400 bg-amber-100 text-amber-950 hover:bg-amber-200"
                  : "border-[#e5e5ea] bg-white text-[#454545] hover:text-[#1b1717] hover:bg-[#f2f2f7]"
              }`}
              title={
                isHeld
                  ? "Ledger is held (automatic refreshes paused). Click to resume live sync."
                  : "Hold the ledger to pause automatic background refreshes"
              }
            >
              {isHeld ? <Play size={11} weight="fill" /> : <Pause size={11} weight="fill" />}
              <span>
                {isHeld
                  ? pendingUpdateCount > 0
                    ? `Held (${pendingUpdateCount} new)`
                    : "Held"
                  : "Hold Ledger"}
              </span>
            </button>
          )}
          <button
            type="button"
            onClick={onRefresh}
            className="text-[11px] font-medium text-[#6e6e73] hover:text-[#1b1717] flex items-center gap-1 px-1.5 py-1 cursor-pointer"
          >
            <ArrowsClockwise className={`w-3 h-3 ${isRefreshing ? "animate-spin text-[#1b1717]" : ""}`} /> Refresh
          </button>
        </div>
      </div>

      {/* Month Strip */}
      {loadingMonths ? (
        <div className="h-7 flex items-center text-xs text-[#8e8e93]">Loading month timeline...</div>
      ) : (
        <div
          ref={monthScrollRef}
          className="flex items-center gap-1 overflow-x-auto pb-0.5 scroll-smooth [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          <button
            type="button"
            onClick={() => onSelectMonth("all")}
            className={`shrink-0 min-w-max px-2.5 py-1 rounded-[var(--rl-radius-sm)] text-[11.5px] font-semibold whitespace-nowrap transition-colors cursor-pointer ${
              selectedMonth === "all"
                ? "bg-[#1b1717] text-white font-bold"
                : "bg-white text-[#6e6e73] hover:bg-[#f2f2f7] border border-[#e5e5ea]"
            }`}
          >
            {selectedYear === "all" ? "All Months" : `All ${selectedYear}`}
          </button>

          {monthsOfYear.map((m) => {
            const isActive = selectedMonth === m.month;
            const isCurrent = m.month === currentMonthKey;
            const tooltipText = `${m.label} ${
              selectedYear === "all" ? "(All Years)" : selectedYear
            }\n• ${m.start_count} Starting\n• ${m.end_count} Expiring\n${m.total} Matching Deals · ${m.cars} Cars`;
            return (
              <button
                key={m.month}
                type="button"
                data-month={m.month}
                onClick={() => onSelectMonth(m.month)}
                className={`shrink-0 min-w-max px-2.5 py-1 rounded-[var(--rl-radius-sm)] text-[11.5px] font-medium whitespace-nowrap transition-colors flex items-center gap-1 cursor-pointer ${
                  isActive
                    ? "bg-[#1b1717] text-white font-bold"
                    : "bg-white text-[#454545] hover:bg-[#f2f2f7] border border-[#e5e5ea]"
                } ${isCurrent && !isActive ? "ring-1 ring-[#007aff]/50 font-semibold" : ""}`}
                title={tooltipText}
              >
                <span>{m.label}</span>
                {m.total > 0 && (
                  <span
                    className={`font-mono text-[10px] font-bold ${
                      isActive ? "text-neutral-300" : "text-neutral-500"
                    }`}
                  >
                    {m.total}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Single Clean Toolbar: Search + Dropdown Filters + Actions */}
      <div className="flex items-center justify-between gap-2 flex-wrap pt-1 w-full">
        <div className="flex items-center gap-2 flex-wrap">
          <LedgerSearchInput
            value={search}
            onChange={onSearchChange}
            placeholder="Search plate, client, IC, chassis..."
          />

          {onSelectPendingStaffId && (
            <select
              value={pendingStaffId}
              onChange={(e) => onSelectPendingStaffId(e.target.value)}
              aria-label="Filter by Pending Staff Task"
              className={`rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-xs font-semibold transition-colors max-w-[165px] cursor-pointer ${
                pendingStaffId !== "all"
                  ? "bg-amber-50 text-amber-950 border-amber-300 font-bold"
                  : "bg-white text-neutral-700 border-[#e5e5ea] hover:text-neutral-900"
              }`}
            >
              <option value="all">All To Quote</option>
              <option value="me">My Pending Quotes</option>
              {quoteStaffOptions.map((st) => (
                <option key={st.id} value={st.id}>
                  Pending: {st.name}
                </option>
              ))}
            </select>
          )}

          {onSelectSubagentFilter && (
            <select
              value={subagentFilter}
              onChange={(e) => onSelectSubagentFilter(e.target.value)}
              aria-label="Filter by Channel or Subagent"
              className={`rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-xs font-semibold transition-colors max-w-[165px] cursor-pointer ${
                subagentFilter !== "all"
                  ? "bg-indigo-50 text-indigo-950 border-indigo-300 font-bold"
                  : "bg-white text-neutral-700 border-[#e5e5ea] hover:text-neutral-900"
              }`}
            >
              <option value="all">All Channels</option>
              <option value="unassigned">Unassigned (+ Assign)</option>
              <option value="corporate">Corporate (Direct)</option>
              <option value="individual">Individual (Direct)</option>
              {subagents.map((sa) => (
                <option key={sa.id} value={sa.id}>
                  {sa.name}
                </option>
              ))}
            </select>
          )}

          {onSelectPlateFilter && (
            <select
              value={plateFilter}
              onChange={(e) => onSelectPlateFilter(e.target.value as "all" | "plated" | "unplated")}
              aria-label="Filter by Car Plate Status"
              className={`rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                plateFilter !== "all"
                  ? "bg-amber-50 text-amber-900 border-amber-300 font-bold"
                  : "bg-white text-neutral-700 border-[#e5e5ea] hover:text-neutral-900"
              }`}
            >
              <option value="all">All Plates</option>
              <option value="unplated">No Plate (N/A)</option>
              <option value="plated">Has Car Plate</option>
            </select>
          )}

          <div className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white p-0.5 text-[11px] font-semibold">
            {(
              [
                { id: "all", label: `All (${tenuresCount})` },
                { id: "issued", label: `Issued (${issuedCount})` },
                { id: "pending", label: `Pending (${pendingCount})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => {
                  onSelectCategory("active");
                  onSelectPolicyFilter(opt.id);
                  if (stageFilter === "Close - Lose" || stageFilter === "Others") {
                    onClearStageFilter();
                  }
                }}
                className={`px-2 py-1 rounded-[var(--rl-radius-sm)] transition-colors cursor-pointer ${
                  category === "active" && policyFilter === opt.id
                    ? "bg-[#1b1717] text-white font-bold"
                    : "text-neutral-600 hover:text-neutral-900"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <TenureBulkActions
            selectedTenureIds={selectedTenureIds}
            tenures={tenures}
            onBulkConfirmHit={onBulkConfirmHit}
            onBulkDelete={onBulkDelete}
            onPinSelected={onPinSelected}
            onClearSelection={onClearSelection}
            confirmingBulk={confirmingBulk}
            deletingBulk={deletingBulk}
          />
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <div className="flex items-center gap-0.5 bg-white p-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] shrink-0">
            <button
              type="button"
              onClick={() => onSelectViewMode("ledger")}
              className={`p-1.5 rounded-[var(--rl-radius-sm)] text-xs transition-all cursor-pointer ${
                viewMode === "ledger"
                  ? "bg-[#1b1717] text-white"
                  : "text-neutral-500 hover:text-neutral-800"
              }`}
              title="Table Ledger View"
            >
              <Table size={15} weight={viewMode === "ledger" ? "bold" : "regular"} />
            </button>
            <button
              type="button"
              onClick={() => onSelectViewMode("calendar")}
              className={`p-1.5 rounded-[var(--rl-radius-sm)] text-xs transition-all cursor-pointer ${
                viewMode === "calendar"
                  ? "bg-[#1b1717] text-white"
                  : "text-neutral-500 hover:text-neutral-800"
              }`}
              title="Calendar Expiry View"
            >
              <CalendarBlank size={15} weight={viewMode === "calendar" ? "bold" : "regular"} />
            </button>
          </div>

          {viewMode === "ledger" && onSelectDensity && (
            <div className="flex items-center gap-0.5 bg-white p-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] shrink-0">
              <button
                type="button"
                onClick={() => onSelectDensity("comfortable")}
                className={`px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-all cursor-pointer ${
                  density === "comfortable"
                    ? "bg-[#1b1717] text-white font-bold"
                    : "text-neutral-500 hover:text-neutral-800"
                }`}
              >
                Normal
              </button>
              <button
                type="button"
                onClick={() => onSelectDensity("compact")}
                className={`px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-all cursor-pointer ${
                  density === "compact"
                    ? "bg-[#1b1717] text-white font-bold"
                    : "text-neutral-500 hover:text-neutral-800"
                }`}
              >
                Compact
              </button>
            </div>
          )}

          {viewMode === "ledger" && onToggleColumnVisibility && (
            <div className="relative">
              <button
                type="button"
                onClick={() => setColMenuOpen((v) => !v)}
                className={`flex items-center gap-1 px-2.5 py-1.5 rounded-[var(--rl-radius-sm)] text-xs font-semibold transition-all border cursor-pointer ${
                  hiddenColumns.length > 0
                    ? "bg-amber-50 text-amber-900 border-amber-300 font-bold"
                    : "bg-white text-neutral-700 border-[#e5e5ea] hover:text-neutral-900"
                }`}
              >
                <Columns size={13} weight="bold" />
                <span>
                  Cols{hiddenColumns.length > 0 ? ` (${OPTIONAL_COLUMNS.length - hiddenColumns.length}/${OPTIONAL_COLUMNS.length})` : ""}
                </span>
              </button>

              {colMenuOpen && (
                <>
                  <div className="fixed inset-0 z-40" onClick={() => setColMenuOpen(false)} />
                  <div className="absolute right-0 top-full mt-1 w-64 bg-white rounded-lg border border-neutral-200 shadow-lg p-2 z-50 space-y-1 text-xs">
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-neutral-400 border-b border-neutral-100">
                      Visible Columns
                    </div>
                    {OPTIONAL_COLUMNS.map((col) => {
                      const isVisible = !hiddenColumns.includes(col.id);
                      return (
                        <label
                          key={col.id}
                          className="flex items-center gap-2 px-2 py-1.5 hover:bg-neutral-50 rounded cursor-pointer select-none text-neutral-700"
                        >
                          <input
                            type="checkbox"
                            checked={isVisible}
                            onChange={() => onToggleColumnVisibility(col.id)}
                            className="w-3.5 h-3.5 rounded border-neutral-300 text-neutral-900 focus:ring-neutral-900 cursor-pointer"
                          />
                          <span className={isVisible ? "font-semibold text-neutral-900" : "text-neutral-500"}>
                            {col.label}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                </>
              )}
            </div>
          )}

          <button
            type="button"
            onClick={onToggleShowHidden}
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-[var(--rl-radius-sm)] text-xs font-semibold transition-all border cursor-pointer ${
              showHidden
                ? "bg-amber-100 text-amber-900 border-amber-300"
                : "bg-white text-neutral-600 border-[#e5e5ea] hover:text-neutral-900"
            }`}
          >
            <Archive size={13} weight={showHidden ? "fill" : "regular"} />
            <span>{showHidden ? "Hide Superseded" : "Superseded"}</span>
          </button>

          {onOpenAmendPlateModal && (
            <button
              type="button"
              onClick={onOpenAmendPlateModal}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] text-neutral-800 text-xs font-semibold transition-colors cursor-pointer"
            >
              <ArrowsLeftRight size={13} weight="bold" />
              <span>Amend Plate</span>
            </button>
          )}

          <button
            type="button"
            onClick={onOpenAddVehicleModal}
            className="flex items-center gap-1 px-3 py-1.5 rounded-[var(--rl-radius-sm)] bg-[#1b1717] hover:bg-black text-white text-xs font-bold transition-colors cursor-pointer"
          >
            <Plus size={13} weight="bold" />
            <span>Add Vehicle</span>
          </button>
        </div>
      </div>

      {category === "lost" && (
        <div className="flex items-center justify-between px-3.5 py-2 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50/70 text-xs text-rose-900">
          <div className="flex items-center gap-2">
            <Archive size={15} className="text-rose-700 shrink-0" />
            <span>
              <strong>Lost Clients Panel:</strong> Policies closed as <em>Close - Lose</em> or <em>Others</em> are archived here while keeping win-back history intact.
            </span>
          </div>
          <button
            type="button"
            onClick={() => onSelectCategory("active")}
            className="text-xs font-bold underline hover:no-underline text-rose-800 shrink-0 ml-2 cursor-pointer"
          >
            Back to Active
          </button>
        </div>
      )}
    </div>
  );
}
