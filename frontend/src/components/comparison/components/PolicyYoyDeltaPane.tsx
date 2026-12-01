"use client";

import React from "react";
import { TrendUp, X } from "@phosphor-icons/react";
import type { PolicyTimelineCardData, PolicyTimelinePayload } from "../types";
import { PolicyDeltaConnector } from "./PolicyDeltaConnector";
import { PolicyTrendChart } from "./PolicyTrendChart";

export interface PolicyYoyDeltaPaneProps {
  tenureId: string;
  currentYear: number;
  covernote_policy?: any;
  previous_policy?: any;
  policy_timeline?: PolicyTimelinePayload;
  selectedPrevTenureId?: string | null;
  selectedFutureTenureId?: string | null;
  showFocusTip?: boolean;
  onClose: () => void;
}

export function PolicyYoyDeltaPane({
  tenureId,
  currentYear,
  covernote_policy,
  previous_policy,
  policy_timeline,
  selectedPrevTenureId,
  selectedFutureTenureId,
  showFocusTip = false,
  onClose,
}: PolicyYoyDeltaPaneProps) {
  const prevCardsAll: PolicyTimelineCardData[] = React.useMemo(() => {
    if (policy_timeline?.previous_policies) return policy_timeline.previous_policies;
    if (
      previous_policy &&
      (previous_policy.insurer ||
        previous_policy.sum_insured > 0 ||
        previous_policy.ncd_percentage != null)
    ) {
      return [previous_policy as PolicyTimelineCardData];
    }
    return [];
  }, [policy_timeline, previous_policy]);

  const futureCardsAll: PolicyTimelineCardData[] = React.useMemo(
    () => policy_timeline?.future_policies || [],
    [policy_timeline]
  );

  const trendChronoPolicies = React.useMemo(() => {
    const currentAsTimeline: PolicyTimelineCardData | null = covernote_policy
      ? ({
          ...(covernote_policy as any),
          id: tenureId,
          tenure_id: tenureId,
          role: "current",
          step_offset: 0,
          source_kind: "covernote",
          has_policy_data: true,
          year: currentYear,
        } as PolicyTimelineCardData)
      : null;
    const list: PolicyTimelineCardData[] = [...prevCardsAll].reverse();
    if (currentAsTimeline) list.push(currentAsTimeline);
    list.push(...futureCardsAll);
    return list;
  }, [prevCardsAll, covernote_policy, tenureId, currentYear, futureCardsAll]);

  const deltas = policy_timeline?.deltas || [];

  return (
    <div className="space-y-2.5 min-w-0 w-full">
      {/* Header */}
      <div className="rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white p-3 shadow-2xs flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <TrendUp size={15} weight="bold" className="text-[#ed1c24] shrink-0" />
          <div className="min-w-0">
            <h3 className="text-xs font-bold uppercase tracking-wider text-[#1b1717] truncate">
              YoY Delta &amp; Trend
            </h3>
            <p className="text-[10px] text-[#6e6e73] truncate">
              {deltas.length} transition{deltas.length === 1 ? "" : "s"} recorded
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] hover:border-[#1b1717] text-[#1b1717] cursor-pointer shrink-0"
          title="Hide YoY Delta panel"
          aria-label="Hide YoY Delta panel"
        >
          <X size={12} weight="bold" />
        </button>
      </div>

      {showFocusTip && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] px-2.5 py-1.5 text-[10.5px] text-[#454545] leading-snug">
          Tip: Toggle off <strong className="text-[#1b1717]">Ledger</strong> or{" "}
          <strong className="text-[#1b1717]">Matrix</strong> in the top toolbar for a wider
          side-by-side Policies + YoY view.
        </div>
      )}

      {/* Multi-Year Value vs Premium Chart */}
      <PolicyTrendChart chronologicalPolicies={trendChronoPolicies} defaultExpanded={true} />

      {/* Adjacent YoY Transition List */}
      <div className="rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white p-3 shadow-2xs space-y-2">
        <div className="flex items-center justify-between border-b border-[#e5e5ea] pb-1.5">
          <span className="text-[10.5px] font-bold uppercase tracking-wider text-[#1b1717]">
            Year-over-Year Changes
          </span>
          <span className="font-mono text-[10px] font-bold text-[#6e6e73]">{deltas.length}</span>
        </div>

        {deltas.length > 0 ? (
          <div className="space-y-2">
            {deltas.map((delta) => {
              const isHighlighted = Boolean(
                (selectedPrevTenureId &&
                  (delta.from_tenure_id === selectedPrevTenureId ||
                    delta.to_tenure_id === selectedPrevTenureId)) ||
                  (selectedFutureTenureId &&
                    (delta.from_tenure_id === selectedFutureTenureId ||
                      delta.to_tenure_id === selectedFutureTenureId))
              );
              return (
                <PolicyDeltaConnector
                  key={`${delta.from_tenure_id}->${delta.to_tenure_id}`}
                  delta={delta}
                  highlighted={isHighlighted}
                />
              );
            })}
          </div>
        ) : (
          <p className="text-[11px] text-[#6e6e73] leading-relaxed py-2 text-center">
            Upload a previous or future policy PDF to view year-over-year Sum Insured, Premium,
            NCD, and Add-on deltas.
          </p>
        )}
      </div>
    </div>
  );
}
