"use client";

import type { RefObject } from "react";
import { CloudArrowUp, Plus } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorHealthResponse } from "../types";
import type { LedgerCounts, UrgencyTab } from "./useNonMotorLedgerState";

interface LedgerKpiAndAiStripProps {
  health: NonMotorHealthResponse | null;
  counts: LedgerCounts;
  activeTab: UrgencyTab;
  quickUploading: boolean;
  quickDropInputRef: RefObject<HTMLInputElement | null>;
  onSelectTab: (tab: UrgencyTab) => void;
  onQuickDropFiles: (files: FileList | null) => void;
  onOpenCreate: () => void;
}

export function LedgerKpiAndAiStrip({
  health,
  counts,
  activeTab,
  quickUploading,
  quickDropInputRef,
  onSelectTab,
  onQuickDropFiles,
  onOpenCreate,
}: LedgerKpiAndAiStripProps) {
  const aiMode = health?.ai_engine?.mode;
  const dedicatedCount = health?.ai_engine?.dedicated_keys_count ?? 0;

  const kpis: Array<{ key: UrgencyTab; label: string; value: number; tone: string }> = [
    { key: "all", label: "All Active Deals", value: counts.all, tone: "text-[var(--rl-text-strong)]" },
    { key: "expiring_90", label: "≤ 90d Prepare", value: counts.expiring_90, tone: "text-amber-700" },
    { key: "urgent_60", label: "≤ 60d Must Issue", value: counts.urgent_60, tone: "text-amber-800" },
    { key: "urgent_30", label: "≤ 30d Urgent", value: counts.urgent_30, tone: "text-[var(--rl-red)]" },
    { key: "open_warnings", label: "Open Warnings", value: counts.open_warnings, tone: counts.open_warnings > 0 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-muted)]" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[26px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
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
                  ? `Isolated DB · ${dedicatedCount} Dedicated AI Key`
                  : aiMode === "shared_fallback"
                    ? "Isolated DB · Shared AI Fleet"
                    : "Isolated DB · AI Key Unconfigured"}
              </span>
            )}
          </div>
          <p className="text-[13.5px] text-[var(--rl-text-muted)]">
            Every renewal deal is anchored to its unique <strong>Existing Policy / Certificate No.</strong> Track flexible durations, compare Renewal Quotes against Existing Policy, and audit issued Renewal Policies.
          </p>
        </div>

        <div className="flex items-center gap-2">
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
          <Button
            type="button"
            variant="secondary"
            loading={quickUploading}
            icon={<CloudArrowUp size={15} weight="bold" />}
            onClick={() => quickDropInputRef.current?.click()}
          >
            Quick Drop Existing PDF
          </Button>
          <Button type="button" variant="primary" icon={<Plus size={15} weight="bold" />} onClick={onOpenCreate}>
            New Deal
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
        {kpis.map((kpi) => {
          const active = activeTab === kpi.key;
          return (
            <button
              key={kpi.key}
              type="button"
              onClick={() => onSelectTab(kpi.key)}
              className={`rounded-[var(--rl-radius-sm)] border px-3 py-2.5 text-left transition-colors cursor-pointer ${
                active
                  ? "border-[var(--rl-black)] bg-[var(--rl-surface)] shadow-card"
                  : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-black)]/50"
              }`}
            >
              <div className="text-[11px] font-semibold text-[var(--rl-text-muted)]">{kpi.label}</div>
              <div className={`mt-0.5 text-[20px] font-bold tabular-nums font-[var(--font-manrope)] ${kpi.tone}`}>
                {kpi.value}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
