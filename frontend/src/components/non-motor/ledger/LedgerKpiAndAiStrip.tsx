"use client";

import type { RefObject } from "react";
import { ArrowsClockwise, CloudArrowUp, Plus } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorHealthResponse } from "../types";
import type { LedgerCounts, UrgencyTab } from "./useNonMotorLedgerState";

interface LedgerKpiAndAiStripProps {
  health: NonMotorHealthResponse | null;
  counts: LedgerCounts;
  activeTab: UrgencyTab;
  quickUploading: boolean;
  loading: boolean;
  quickDropInputRef: RefObject<HTMLInputElement | null>;
  onSelectTab: (tab: UrgencyTab) => void;
  onRefresh: () => void;
  onQuickDropFiles: (files: FileList | null) => void;
  onOpenCreate: () => void;
}

const SMART_VIEWS: Array<{
  key: UrgencyTab;
  label: string;
  accent?: "emerald" | "rose" | "amber";
}> = [
  { key: "all", label: "All Active" },
  { key: "urgent_30", label: "≤ 30d Urgent", accent: "rose" },
  { key: "urgent_60", label: "≤ 60d Must Issue", accent: "amber" },
  { key: "expiring_90", label: "≤ 90d Prepare", accent: "amber" },
  { key: "open_warnings", label: "Open Warnings", accent: "rose" },
  { key: "quote_check", label: "Quote Check" },
  { key: "policy_check", label: "Policy Check" },
  { key: "verified", label: "Verified", accent: "emerald" },
  { key: "not_renewing", label: "Not Renewing", accent: "rose" },
];

export function LedgerKpiAndAiStrip({
  health,
  counts,
  activeTab,
  quickUploading,
  loading,
  quickDropInputRef,
  onSelectTab,
  onRefresh,
  onQuickDropFiles,
  onOpenCreate,
}: LedgerKpiAndAiStripProps) {
  const aiMode = health?.ai_engine?.mode;
  const dedicatedCount = health?.ai_engine?.dedicated_keys_count ?? 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[24px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Non-Motor Renewal Ledger
            </h1>
            {health && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                  aiMode === "dedicated"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : aiMode === "shared_fallback"
                      ? "border-amber-200 bg-amber-50 text-amber-800"
                      : "border-rose-200 bg-rose-50 text-rose-700"
                }`}
              >
                <span
                  className={`size-1.5 rounded-full ${
                    aiMode === "dedicated" ? "bg-emerald-500" : aiMode === "shared_fallback" ? "bg-amber-500" : "bg-rose-500"
                  }`}
                />
                {aiMode === "dedicated"
                  ? `${dedicatedCount} Dedicated AI Key`
                  : aiMode === "shared_fallback"
                    ? "Shared AI Fleet"
                    : "AI Unconfigured"}
              </span>
            )}
          </div>
          <p className="text-[12.5px] text-[var(--rl-text-muted)]">
            Track commercial renewals by Policy No. — compare <strong>Existing Policy</strong> → <strong>Renewal Quote</strong> → <strong>Issued Policy</strong>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={quickDropInputRef}
            type="file"
            multiple
            accept="application/pdf,.pdf"
            className="hidden"
            onChange={(e) => {
              onQuickDropFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            title="Refresh ledger"
            className="inline-flex h-8 items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-2.5 text-[12px] font-semibold text-[var(--rl-text)] hover:border-[var(--rl-black)] transition-colors cursor-pointer disabled:opacity-50"
          >
            <ArrowsClockwise size={14} weight="bold" className={loading ? "animate-spin" : ""} />
            <span className="hidden sm:inline">Sync</span>
          </button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={quickUploading}
            icon={<CloudArrowUp size={15} weight="bold" />}
            onClick={() => quickDropInputRef.current?.click()}
          >
            Quick Drop Existing PDF
          </Button>
          <Button type="button" variant="primary" size="sm" icon={<Plus size={15} weight="bold" />} onClick={onOpenCreate}>
            New Deal
          </Button>
        </div>
      </div>

      {/* Motor-style bottom-border Smart Views navigation bar */}
      <div className="flex items-center justify-between gap-3 border-b border-[var(--rl-border)] overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        <nav className="flex items-center gap-1 min-w-max" aria-label="Non-Motor Ledger smart views">
          {SMART_VIEWS.map((view) => {
            const active = activeTab === view.key;
            const count = counts[view.key] ?? 0;
            const activeBorder =
              view.accent === "emerald"
                ? "border-emerald-600 text-emerald-950 font-bold"
                : view.accent === "rose"
                  ? "border-[var(--rl-red)] text-[var(--rl-red)] font-bold"
                  : view.accent === "amber"
                    ? "border-amber-600 text-amber-950 font-bold"
                    : "border-[var(--rl-black)] text-[var(--rl-text-strong)] font-bold";

            const badgeTone = active
              ? view.accent === "rose"
                ? "bg-[var(--rl-red)] text-white"
                : view.accent === "emerald"
                  ? "bg-emerald-600 text-white"
                  : view.accent === "amber"
                    ? "bg-amber-600 text-white"
                    : "bg-[var(--rl-black)] text-white"
              : count > 0 && view.accent === "rose"
                ? "bg-rose-100 text-rose-700"
                : "bg-[var(--rl-bg)] text-[var(--rl-text-muted)]";

            return (
              <button
                key={view.key}
                type="button"
                onClick={() => onSelectTab(view.key)}
                className={`relative inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-[12.5px] whitespace-nowrap transition-colors cursor-pointer ${
                  active ? activeBorder : "border-transparent text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] font-medium"
                }`}
              >
                <span>{view.label}</span>
                <span className={`rounded-full px-1.5 py-0.2 font-mono text-[10.5px] font-bold tabular-nums transition-colors ${badgeTone}`}>
                  {count}
                </span>
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
