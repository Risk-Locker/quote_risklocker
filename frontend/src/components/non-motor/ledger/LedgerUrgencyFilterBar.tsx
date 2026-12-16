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
  availableYears,
  monthsOfYear,
  selectedYear,
  selectedMonth,
  search,
  insurerFilter,
  classFilter,
  sortBy,
  insurerOptions,
  classOptions,
  activeFilterCount,
  visibleCount,
  totalCount,
  onSelectYear,
  onSelectMonth,
  onJumpToThisMonth,
  onSearchChange,
  onInsurerFilterChange,
  onClassFilterChange,
  onSortByChange,
  onResetFilters,
}: LedgerUrgencyFilterBarProps) {
  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-3.5 py-2.5 shadow-card space-y-2.5">
      {/* Row 1: Motor-inspired Year & 12-Month Expiry Timeline Ribbon */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--rl-border)]/70">
        <div className="flex items-center gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          <span className="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mr-1 shrink-0">
            <CalendarBlank size={13} weight="bold" />
            Expiry Timeline
          </span>
          <button
            type="button"
            onClick={() => {
              onSelectYear("all");
              onSelectMonth("all");
            }}
            className={`rounded-[4px] px-2 py-0.5 text-[11px] font-bold transition-colors cursor-pointer shrink-0 ${
              selectedYear === "all" ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            All Years
          </button>
          {availableYears.map((yr) => (
            <button
              key={yr}
              type="button"
              onClick={() => onSelectYear(selectedYear === yr ? "all" : yr)}
              className={`rounded-[4px] px-2 py-0.5 font-mono text-[11px] font-bold transition-colors cursor-pointer shrink-0 ${
                selectedYear === yr ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text)] hover:border-[var(--rl-black)]"
              }`}
            >
              {yr}
            </button>
          ))}
          <span className="h-4 w-px bg-[var(--rl-border)] mx-1 shrink-0" />
          <div className="flex items-center gap-1">
            {monthsOfYear.map((m) => {
              const active = selectedMonth === m.month;
              return (
                <button
                  key={m.month}
                  type="button"
                  onClick={() => onSelectMonth(active ? "all" : m.month)}
                  className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-0.5 text-[11px] font-semibold transition-all cursor-pointer shrink-0 ${
                    active
                      ? "bg-[var(--rl-red)] text-white shadow-xs"
                      : m.isCurrent
                        ? "border border-[var(--rl-black)]/40 bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
                        : m.count > 0
                          ? "border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
                          : "text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)]"
                  }`}
                >
                  <span>{m.label}</span>
                  {m.count > 0 && (
                    <span className={`font-mono text-[9.5px] font-bold tabular-nums ${active ? "text-white/90" : m.urgentCount > 0 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-muted)]"}`}>
                      {m.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <button
          type="button"
          onClick={onJumpToThisMonth}
          className="text-[11px] font-semibold text-[var(--rl-red)] hover:underline cursor-pointer shrink-0"
        >
          This Month
        </button>
      </div>

      {/* Row 2: Search, Facet Dropdowns & Sort */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[260px]">
          <div className="relative w-full sm:w-72">
            <MagnifyingGlass size={14} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
            <Input
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search Policy No., Insured, Insurer, Location, PIAM…"
              className="pl-8 pr-7 h-8 bg-[var(--rl-bg)]/60 text-[12px]"
            />
            {search && (
              <button
                type="button"
                onClick={() => onSearchChange("")}
                aria-label="Clear search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
              >
                <X size={12} weight="bold" />
              </button>
            )}
          </div>

          <div className="inline-flex items-center gap-1.5 text-[11.5px]">
            <FunnelSimple size={13} weight="bold" className="text-[var(--rl-text-muted)]" />
            <select
              aria-label="Filter by insurer"
              value={insurerFilter}
              onChange={(e) => onInsurerFilterChange(e.target.value)}
              className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 px-2 text-[11.5px] font-medium text-[var(--rl-text-strong)] cursor-pointer"
            >
              <option value="all">All Insurers</option>
              {insurerOptions.map((ins) => (
                <option key={ins} value={ins}>{ins}</option>
              ))}
            </select>

            <select
              aria-label="Filter by policy class"
              value={classFilter}
              onChange={(e) => onClassFilterChange(e.target.value)}
              className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 px-2 text-[11.5px] font-medium text-[var(--rl-text-strong)] cursor-pointer"
            >
              <option value="all">All Classes</option>
              {classOptions.map((cls) => (
                <option key={cls} value={cls}>{cls}</option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1.5 text-[11.5px]">
            <SortAscending size={14} weight="bold" className="text-[var(--rl-text-muted)]" />
            <select
              aria-label="Sort ledger deals"
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value as LedgerSortKey)}
              className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 px-2 text-[11.5px] font-medium text-[var(--rl-text-strong)] cursor-pointer"
            >
              <option value="expiry_asc">Sort: Expiry Soonest</option>
              <option value="issues_desc">Sort: Most Issues</option>
              <option value="sum_insured_desc">Sort: Sum Insured</option>
              <option value="total_due_desc">Sort: Total Due</option>
              <option value="updated_desc">Sort: Recently Updated</option>
            </select>
          </div>

          <span className="font-mono text-[11px] text-[var(--rl-text-muted)] tabular-nums">
            {visibleCount}/{totalCount}
          </span>

          {activeFilterCount > 0 && (
            <button
              type="button"
              onClick={onResetFilters}
              className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-red)]/30 bg-[var(--rl-red-light)] px-2 py-1 text-[11px] font-semibold text-[var(--rl-red)] hover:bg-rose-100 cursor-pointer"
            >
              <X size={11} weight="bold" />
              Reset ({activeFilterCount})
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
