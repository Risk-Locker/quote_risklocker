"use client";

import React from "react";
import { ArrowsClockwise } from "@phosphor-icons/react";
import { Card } from "@/components/ui/card";

export function WorkspaceLoadingSkeleton() {
  return (
    <div
      className="flex flex-col gap-3 p-3 lg:h-[calc(100dvh-45px)]"
      role="status"
      aria-live="polite"
    >
      {/* Clear syncing banner so users know live ledger + quotation data is loading */}
      <div className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-md)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-4 py-2.5 shadow-xs">
        <div className="flex items-center gap-2.5">
          <ArrowsClockwise size={16} weight="bold" className="animate-spin text-[var(--rl-red)] shrink-0" />
          <div className="flex flex-col">
            <span className="text-xs font-bold text-[var(--rl-text-strong)]">
              Syncing latest ledger &amp; quotation data — just a second...
            </span>
            <span className="text-[11px] text-[var(--rl-text-muted)]">
              Loading customer details, road tax, runner fee, and insurer benefits
            </span>
          </div>
        </div>
        <div className="hidden sm:flex items-center gap-2">
          <div className="h-7 w-24 rounded-[var(--rl-radius-sm)] bg-neutral-200/80 animate-pulse" />
          <div className="h-7 w-28 rounded-[var(--rl-radius-sm)] bg-neutral-200/80 animate-pulse" />
        </div>
      </div>

      {/* Main 3-column workspace skeleton */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 flex-1 min-h-0">
        {/* Left: Extracted fields & shared ledger skeleton */}
        <Card className="lg:col-span-4 p-4 flex flex-col gap-3 overflow-hidden">
          <div className="flex items-center justify-between">
            <div className="h-4 w-40 rounded bg-neutral-200 animate-pulse" />
            <div className="h-4 w-16 rounded bg-neutral-200 animate-pulse" />
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            {Array.from({ length: 10 }).map((_, idx) => (
              <div key={idx} className="space-y-1.5">
                <div className="h-2.5 w-20 rounded bg-neutral-200/80 animate-pulse" />
                <div className="h-8 w-full rounded-[var(--rl-radius-sm)] bg-neutral-100 border border-[var(--rl-border)] animate-pulse" />
              </div>
            ))}
          </div>
          <div className="mt-2 pt-3 border-t border-[var(--rl-border)] space-y-2">
            <div className="h-3.5 w-32 rounded bg-neutral-200 animate-pulse" />
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="h-9 w-full rounded-[var(--rl-radius-sm)] bg-neutral-100 border border-[var(--rl-border)] animate-pulse" />
            ))}
          </div>
        </Card>

        {/* Center: Live A4 Preview skeleton */}
        <Card className="lg:col-span-5 p-4 flex flex-col gap-3 items-center justify-start bg-neutral-50/70 overflow-hidden">
          <div className="w-full flex items-center justify-between">
            <div className="h-4 w-32 rounded bg-neutral-200 animate-pulse" />
            <div className="h-6 w-20 rounded bg-neutral-200 animate-pulse" />
          </div>
          <div className="w-full max-w-[480px] flex-1 rounded-md border border-[var(--rl-border)] bg-white p-6 shadow-xs space-y-4">
            <div className="flex justify-between items-start">
              <div className="h-8 w-32 rounded bg-neutral-200 animate-pulse" />
              <div className="space-y-1.5 items-end flex flex-col">
                <div className="h-3 w-28 rounded bg-neutral-200 animate-pulse" />
                <div className="h-3 w-20 rounded bg-neutral-100 animate-pulse" />
              </div>
            </div>
            <div className="h-24 w-full rounded bg-neutral-100 animate-pulse" />
            <div className="h-36 w-full rounded bg-neutral-100 animate-pulse" />
            <div className="h-20 w-full rounded bg-neutral-100 animate-pulse" />
          </div>
        </Card>

        {/* Right: Benefits panel skeleton */}
        <Card className="lg:col-span-3 p-4 flex flex-col gap-3 overflow-hidden">
          <div className="h-4 w-36 rounded bg-neutral-200 animate-pulse" />
          {Array.from({ length: 7 }).map((_, idx) => (
            <div key={idx} className="h-12 w-full rounded-[var(--rl-radius-sm)] bg-neutral-100 border border-[var(--rl-border)] animate-pulse" />
          ))}
        </Card>
      </div>
    </div>
  );
}
