"use client";

import { CalendarBlank, FunnelSimple, MagnifyingGlass, SortAscending, X } from "@phosphor-icons/react";
import { Input } from "@/components/ui/input";
import type { LedgerSortKey, MonthBucket } from "./useNonMotorLedgerState";

interface LedgerUrgencyFilterBarProps {
  availableYears: string[];
  monthsOfYear: MonthBucket[];
  selectedYear: string;
  selectedMonth: string;
  search: string;
  insurerFilter: string;
  classFilter: string;
  sortBy: LedgerSortKey;
  insurerOptions: string[];
  classOptions: string[];
  classCounts?: Record<string, number>;
  activeFilterCount: number;
  visibleCount: number;
  totalCount: number;
  onSelectYear: (year: string) => void;
  onSelectMonth: (month: string) => void;
  onJumpToThisMonth: () => void;
  onSearchChange: (value: string) => void;
  onInsurerFilterChange: (value: string) => void;
  onClassFilterChange: (value: string) => void;
  onSortByChange: (value: LedgerSortKey) => void;
  onResetFilters: () => void;
}

export function LedgerUrgencyFilterBar({
  availableYears, monthsOfYear, selectedYear, selectedMonth, search,
  insurerFilter, classFilter, sortBy, insurerOptions, classOptions, classCounts = {},
  activeFilterCount, visibleCount, totalCount,
  onSelectYear, onSelectMonth, onJumpToThisMonth, onSearchChange,
  onInsurerFilterChange, onClassFilterChange, onSortByChange, onResetFilters,
}: LedgerUrgencyFilterBarProps) {
  return (
    <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white px-3.5 py-2.5 space-y-2.5">
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-[#e2e4ea]">
        <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto overscroll-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          <span className="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-[#64748b] mr-1 shrink-0">
            <CalendarBlank size={13} weight="bold" />
            Expiry Timeline
          </span>
          <button
            type="button"
            onClick={() => { onSelectYear("all"); onSelectMonth("all"); }}
            className={`rounded-[4px] px-2 py-0.5 text-[11px] font-bold transition-colors cursor-pointer shrink-0 ${
              selectedYear === "all" ? "bg-[#111318] text-white" : "border border-[#d8dae0] bg-[#f4f5f7] text-[#475569] hover:text-[#111318]"
            }`}
          >
            All Years
          </button>
          {availableYears.map((yr) => (
            <button
              key={yr}
              type="button"
              onClick={() => onSelectYear(selectedYear === yr ? "all" : yr)}
              className={`rounded-[4px] px-2 py-0.5 font-mono tabular-nums text-[11px] font-bold transition-colors cursor-pointer shrink-0 ${
                selectedYear === yr ? "bg-[#111318] text-white" : "border border-[#d8dae0] bg-[#f4f5f7] text-[#111318] hover:border-[#111318]"
              }`}
            >
              {yr}
            </button>
          ))}
          <span className="h-4 w-px bg-[#d8dae0] mx-1 shrink-0" />
          <div className="flex items-center gap-1 shrink-0">
            {monthsOfYear.map((m) => {
              const active = selectedMonth === m.month;
              return (
                <button
                  key={m.month}
                  type="button"
                  onClick={() => onSelectMonth(active ? "all" : m.month)}
                  className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-0.5 text-[11px] font-semibold transition-colors cursor-pointer shrink-0 ${
                    active
                      ? "bg-[#111318] text-white"
                      : m.isCurrent
                        ? "border border-[#111318]/45 bg-white text-[#111318] hover:border-[#111318]"
                        : m.count > 0
                          ? "border border-[#d8dae0] bg-white text-[#111318] hover:border-[#111318]"
                          : "text-[#64748b] hover:bg-[#f4f5f7]"
                  }`}
                >
                  <span>{m.label}</span>
                  {m.count > 0 && (
                    <span className={`font-mono text-[9.5px] font-bold tabular-nums ${active ? "text-white/90" : m.urgentCount > 0 ? "text-[#ed1c24]" : "text-[#64748b]"}`}>
                      {m.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <button type="button" onClick={onJumpToThisMonth} className="text-[11px] font-semibold text-[#111318] hover:underline cursor-pointer shrink-0">
          This Month
        </button>
      </div>

      {classOptions.length > 0 && (
        <div className="flex items-center gap-1.5 overflow-x-auto pb-2 border-b border-[#e2e4ea] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          <span className="text-[10.5px] font-bold uppercase tracking-wider text-[#64748b] mr-1 shrink-0">
            Insurance Class
          </span>
          <button
            type="button"
            onClick={() => onClassFilterChange("all")}
            className={`inline-flex items-center gap-1 rounded-[4px] border px-2 py-0.5 text-[11px] font-semibold transition-colors cursor-pointer shrink-0 ${
              classFilter === "all"
                ? "border-[#111318] bg-[#111318] text-white"
                : "border-[#d8dae0] bg-white text-[#111318] hover:border-[#111318]"
            }`}
          >
            <span>All Classes</span>
            <span className={`font-mono text-[9.5px] tabular-nums ${classFilter === "all" ? "text-white/80" : "text-[#64748b]"}`}>
              {totalCount}
            </span>
          </button>
          {classOptions.map((cls) => {
            const active = classFilter === cls;
            return (
              <button
                key={cls}
                type="button"
                onClick={() => onClassFilterChange(active ? "all" : cls)}
                className={`inline-flex items-center gap-1 rounded-[4px] border px-2 py-0.5 text-[11px] font-semibold transition-colors cursor-pointer shrink-0 ${
                  active
                    ? "border-[#111318] bg-[#111318] text-white"
                    : "border-[#d8dae0] bg-white text-[#111318] hover:border-[#111318]"
                }`}
              >
                <span>{cls}</span>
                {typeof classCounts[cls] === "number" && (
                  <span className={`font-mono text-[9.5px] tabular-nums ${active ? "text-white/80" : "text-[#64748b]"}`}>
                    {classCounts[cls]}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
          <div className="relative w-full sm:w-56 xl:w-64">
            <MagnifyingGlass size={14} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#64748b]" />
            <Input
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search Policy No., Insured, Insurer, Location…"
              className="pl-8 pr-7 h-8 bg-[#f4f5f7]/70 border-[#d8dae0] text-[12px]"
            />
            {search && (
              <button
                type="button"
                onClick={() => onSearchChange("")}
                aria-label="Clear search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[#64748b] hover:text-[#111318] cursor-pointer"
              >
                <X size={12} weight="bold" />
              </button>
            )}
          </div>

          <div className="inline-flex items-center gap-1.5 text-[11.5px]">
            <FunnelSimple size={13} weight="bold" className="text-[#64748b]" />
            <select
              aria-label="Filter by insurer"
              value={insurerFilter}
              onChange={(e) => onInsurerFilterChange(e.target.value)}
              className="h-8 max-w-[155px] rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-[#f4f5f7]/70 px-2 text-[11.5px] font-medium text-[#111318] cursor-pointer"
            >
              <option value="all">All Insurers</option>
              {insurerOptions.map((ins) => <option key={ins} value={ins}>{ins}</option>)}
            </select>

            <select
              aria-label="Filter by policy class"
              value={classFilter}
              onChange={(e) => onClassFilterChange(e.target.value)}
              className="h-8 max-w-[155px] rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-[#f4f5f7]/70 px-2 text-[11.5px] font-medium text-[#111318] cursor-pointer"
            >
              <option value="all">All Classes</option>
              {classOptions.map((cls) => <option key={cls} value={cls}>{cls}</option>)}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1.5 text-[11.5px]">
            <SortAscending size={14} weight="bold" className="text-[#64748b]" />
            <select
              aria-label="Sort ledger deals"
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value as LedgerSortKey)}
              className="h-8 rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-[#f4f5f7]/70 px-2 text-[11.5px] font-medium text-[#111318] cursor-pointer"
            >
              <option value="expiry_asc">Sort: Expiry Soonest</option>
              <option value="issues_desc">Sort: Most Issues</option>
              <option value="sum_insured_desc">Sort: Sum Insured</option>
              <option value="total_due_desc">Sort: Total Due</option>
              <option value="updated_desc">Sort: Recently Updated</option>
            </select>
          </div>

          <span className="font-mono text-[11px] text-[#64748b] tabular-nums">{visibleCount}/{totalCount}</span>

          {activeFilterCount > 0 && (
            <button
              type="button"
              onClick={onResetFilters}
              className="rounded-[4px] border border-[#d8dae0] bg-white px-2 py-1 text-[11px] font-semibold text-[#111318] hover:border-[#111318] cursor-pointer"
            >
              Reset
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
