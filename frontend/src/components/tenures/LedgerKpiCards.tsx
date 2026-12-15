"use client";

import React from "react";
import { ArrowsClockwise, ListChecks } from "@phosphor-icons/react";
import type { StageSummary } from "./types";

export interface LedgerKpiCardsProps {
  summary: StageSummary | null;
  loadingSummary: boolean;
  category: "active" | "lost" | "all";
  stageFilter: string;
  pendingStaffId: string;
  activeTenuresTotal: number;
  issuedCount: number;
  onSelectSmartView: (viewId: string) => void;
}

interface SmartViewTab {
  id: string;
  label: string;
  count?: number;
  active: boolean;
  accent?: "emerald" | "rose" | "amber";
}

export function LedgerKpiCards({
  summary,
  loadingSummary,
  category,
  stageFilter,
  pendingStaffId,
  activeTenuresTotal,
  issuedCount,
  onSelectSmartView,
}: LedgerKpiCardsProps) {
  const isMyPending = pendingStaffId === "me";
  const tabs: SmartViewTab[] = [
    {
      id: "all",
      label: "All Active",
      count: activeTenuresTotal || summary?.total,
      active: category === "active" && stageFilter === "all" && !isMyPending,
    },
    {
      id: "my_pending",
      label: "My Pending Quotes",
      active: isMyPending,
      accent: "amber",
    },
    {
      id: "Quotations",
      label: "Quotations & Check",
      count: summary?.quotations ?? 0,
      active: category === "active" && stageFilter === "Quotations" && !isMyPending,
    },
    {
      id: "Checked",
      label: "Checked",
      count: summary?.checked ?? 0,
      active: category === "active" && stageFilter === "Checked" && !isMyPending,
    },
    {
      id: "Material to Client",
      label: "Material to Client",
      count: summary?.material_to_client ?? 0,
      active: category === "active" && stageFilter === "Material to Client" && !isMyPending,
    },
    {
      id: "Follow Up",
      label: "Follow Up",
      count: summary?.follow_up ?? 0,
      active: category === "active" && stageFilter === "Follow Up" && !isMyPending,
      accent: "amber",
    },
    {
      id: "Client Approved",
      label: "Client Approved",
      count: summary?.client_approved ?? 0,
      active: category === "active" && stageFilter === "Client Approved" && !isMyPending,
      accent: "emerald",
    },
    {
      id: "Close - Win",
      label: "HIT · Issued",
      count: summary?.close_win ?? issuedCount,
      active: category === "active" && stageFilter === "Close - Win" && !isMyPending,
      accent: "emerald",
    },
    {
      id: "Close - Lose",
      label: "Lost",
      count: (summary?.close_lose ?? 0) + (summary?.others ?? 0),
      active: category === "lost",
      accent: "rose",
    },
  ];

  return (
    <div className="flex items-center justify-between gap-3 border-b border-[#e5e5ea] overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
      <nav className="flex items-center gap-1 min-w-max" aria-label="Ledger smart views">
        {tabs.map((tab) => {
          const activeClass =
            tab.accent === "emerald"
              ? "border-emerald-600 text-emerald-950 font-bold"
              : tab.accent === "rose"
                ? "border-rose-600 text-rose-900 font-bold"
                : tab.accent === "amber"
                  ? "border-amber-600 text-amber-950 font-bold"
                  : "border-[#1b1717] text-[#1b1717] font-bold";

          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onSelectSmartView(tab.id)}
              className={`relative inline-flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-[12.5px] whitespace-nowrap transition-colors cursor-pointer ${
                tab.active
                  ? activeClass
                  : "border-transparent text-[#6e6e73] hover:text-[#1b1717] font-medium"
              }`}
            >
              {tab.id === "my_pending" && <ListChecks size={14} weight="bold" className="text-amber-600 shrink-0" />}
              <span>{tab.label}</span>
              {typeof tab.count === "number" && (
                <span
                  className={`rounded-full px-1.5 py-0.2 text-[10.5px] font-mono font-semibold ${
                    tab.active
                      ? "bg-[#1b1717]/10 text-[#1b1717]"
                      : "bg-[#f2f2f7] text-[#6e6e73]"
                  }`}
                >
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {loadingSummary && (
        <div className="flex items-center gap-1.5 pr-1 text-[11px] text-[#8e8e93] shrink-0">
          <ArrowsClockwise size={13} className="animate-spin" />
          <span className="hidden sm:inline">Syncing</span>
        </div>
      )}
    </div>
  );
}
