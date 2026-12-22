"use client";

import Link from "next/link";
import type { Route } from "next";
import type { RefObject } from "react";
import { ArrowsClockwise, CloudArrowUp, Cpu, Plus, UploadSimple } from "@phosphor-icons/react";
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

const SMART_VIEWS: Array<{ key: UrgencyTab; label: string; critical?: boolean }> = [
  { key: "all", label: "All Active" },
  { key: "urgent_30", label: "≤ 30d Urgent", critical: true },
  { key: "urgent_60", label: "≤ 60d Must Issue" },
  { key: "expiring_90", label: "≤ 90d Prepare" },
  { key: "open_warnings", label: "Open Warnings", critical: true },
  { key: "quote_check", label: "Quote Check" },
  { key: "policy_check", label: "Policy Check" },
  { key: "verified", label: "Verified" },
  { key: "archive", label: "Archive" },
  { key: "not_renewing", label: "Not Renewing" },
];

export function LedgerKpiAndAiStrip({
  health, counts, activeTab, quickUploading, loading, quickDropInputRef,
  onSelectTab, onRefresh, onQuickDropFiles, onOpenCreate,
}: LedgerKpiAndAiStripProps) {
  const aiMode = health?.ai_engine?.mode;
  const dedicatedCount = health?.ai_engine?.dedicated_keys_count ?? 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[22px] font-bold tracking-tight text-[#111318] font-[var(--font-manrope)] text-balance">
              Non-Motor Renewal Ledger
            </h1>
            {health && (
              <Link
                href={"/settings/ai-engine" as Route}
                title="Open AI Fleet & Key Allocation"
                className="inline-flex items-center gap-1.5 rounded-[4px] border border-[#d8dae0] bg-white px-2.5 py-0.5 text-[11px] font-semibold text-[#111318] hover:border-[#111318] transition-colors"
              >
                <span
                  className={`size-1.5 rounded-[2px] ${
                    aiMode === "dedicated" ? "bg-[var(--rl-success)]" : aiMode === "shared_fallback" ? "bg-[var(--rl-warning)]" : "bg-[#ed1c24]"
                  }`}
                />
                <Cpu size={12} weight="bold" className="text-[#64748b]" />
                <span>
                  {aiMode === "dedicated" ? `AI Fleet · ${dedicatedCount} Key` : aiMode === "shared_fallback" ? "AI Fleet · Shared" : "AI Unconfigured"}
                </span>
              </Link>
            )}
          </div>
          <p className="text-[12.5px] text-[#64748b] text-pretty">
            Policy-No.-anchored renewal register — track <strong className="text-[#111318]">Existing Policy</strong> → <strong className="text-[#111318]">Renewal Quote</strong> → <strong className="text-[#111318]">Issued Policy</strong> across renewal cycles.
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
            aria-label="Sync Non-Motor ledger"
            title="Refresh ledger"
            className="inline-flex h-8 items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white px-2.5 text-[12px] font-semibold text-[#111318] hover:border-[#111318] transition-colors cursor-pointer disabled:opacity-50"
          >
            <ArrowsClockwise size={14} weight="bold" className={loading ? "animate-spin" : ""} />
            <span className="hidden sm:inline">Sync</span>
          </button>
          <Link href={"/non-motor/intake" as Route}>
            <Button type="button" variant="secondary" size="sm" icon={<UploadSimple size={15} weight="bold" />}>
              Upload Policies
            </Button>
          </Link>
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

      <div className="flex items-center justify-between gap-3 border-b border-[#d8dae0] overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        <nav className="flex items-center gap-1 min-w-max" aria-label="Non-Motor Ledger smart views">
          {SMART_VIEWS.map((view) => {
            const active = activeTab === view.key;
            const count = counts[view.key] ?? 0;
            const isCriticalCount = Boolean(view.critical && count > 0);
            return (
              <button
                key={view.key}
                type="button"
                onClick={() => onSelectTab(view.key)}
                className={`relative inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-[12.5px] whitespace-nowrap transition-colors cursor-pointer ${
                  active
                    ? isCriticalCount
                      ? "border-[#ed1c24] text-[#ed1c24] font-bold"
                      : "border-[#111318] text-[#111318] font-bold"
                    : "border-transparent text-[#64748b] hover:text-[#111318] font-medium"
                }`}
              >
                <span>{view.label}</span>
                <span
                  className={`rounded-[4px] px-1.5 py-0.2 font-mono text-[10.5px] font-bold tabular-nums transition-colors ${
                    active
                      ? isCriticalCount
                        ? "bg-[#ed1c24] text-white"
                        : "bg-[#111318] text-white"
                      : isCriticalCount
                        ? "bg-white text-[#ed1c24] border border-[#ed1c24]/45"
                        : "bg-[#f4f5f7] text-[#475569] border border-[#e2e4ea]"
                  }`}
                >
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
