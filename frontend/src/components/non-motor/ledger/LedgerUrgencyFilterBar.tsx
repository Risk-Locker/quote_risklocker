"use client";

import { MagnifyingGlass } from "@phosphor-icons/react";
import { Input } from "@/components/ui/input";
import type { LedgerCounts, UrgencyTab } from "./useNonMotorLedgerState";

const SMART_TABS: Array<{ key: UrgencyTab; label: string }> = [
  { key: "all", label: "All Active" },
  { key: "expiring_90", label: "≤ 90d Prepare" },
  { key: "urgent_60", label: "≤ 60d Must Issue" },
  { key: "urgent_30", label: "≤ 30d Urgent" },
  { key: "open_warnings", label: "Open Warnings" },
  { key: "quote_check", label: "Quote Check" },
  { key: "policy_check", label: "Final Policy Check" },
  { key: "verified", label: "Verified" },
];

interface LedgerUrgencyFilterBarProps {
  activeTab: UrgencyTab;
  counts: LedgerCounts;
  search: string;
  onSelectTab: (tab: UrgencyTab) => void;
  onSearchChange: (value: string) => void;
}

export function LedgerUrgencyFilterBar({
  activeTab,
  counts,
  search,
  onSelectTab,
  onSearchChange,
}: LedgerUrgencyFilterBarProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-1">
        {SMART_TABS.map((t) => {
          const active = activeTab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => onSelectTab(t.key)}
              className={`inline-flex items-center gap-1.5 rounded-[4px] px-2.5 py-1 text-[12px] font-semibold transition-colors cursor-pointer ${
                active
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <span>{t.label}</span>
              <span
                className={`rounded-full px-1.5 py-0.2 font-mono text-[10px] tabular-nums ${
                  active ? "bg-white/20 text-white" : "bg-[var(--rl-bg)] text-[var(--rl-text-strong)]"
                }`}
              >
                {counts[t.key] ?? 0}
              </span>
            </button>
          );
        })}
      </div>

      <div className="relative w-full sm:w-80">
        <MagnifyingGlass
          size={14}
          weight="bold"
          className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
        />
        <Input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search Policy No., Insured, Location, PIAM…"
          className="pl-8 bg-[var(--rl-surface)] h-8 text-[12.5px]"
        />
      </div>
    </div>
  );
}
