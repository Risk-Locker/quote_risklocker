"use client";

import React from "react";
import type { TenureRow } from "../types";
import { formatDateSafe } from "../types";

export function isTenurePolicyIssued(t: TenureRow): boolean {
  return Boolean(
    t.is_covernote_issued ||
      (t.covernote_policy && !t.covernote_policy.is_previous_year_policy) ||
      t.stage === "Close - Win" ||
      t.status === "hit",
  );
}

/** Resolve authoritative policy start and end dates for the row (no status/issued chips or redundant expiry string). */
function resolvePolicyDates(t: TenureRow): { start: string | null | undefined; end: string | null | undefined } {
  const cn = t.covernote_policy;
  if (t.is_upcoming_renewal || cn?.is_previous_year_policy) {
    return { start: t.coverage_start_date, end: t.coverage_end_date };
  }
  if (isTenurePolicyIssued(t) && (cn?.coverage_start_date || t.coverage_start_date)) {
    return {
      start: cn?.coverage_start_date || t.coverage_start_date,
      end: cn?.coverage_end_date || t.coverage_end_date,
    };
  }
  if (t.external_policy_start_date) {
    return { start: t.external_policy_start_date, end: t.external_policy_end_date };
  }
  return { start: t.coverage_start_date, end: t.coverage_end_date };
}

export function CoveragePeriodCell({ tenure, isCompact }: { tenure: TenureRow; isCompact: boolean }) {
  const { start, end } = resolvePolicyDates(tenure);
  const hasDates = Boolean(start || end);

  if (!hasDates) {
    return <div className="text-neutral-400 font-mono text-xs">—</div>;
  }

  return (
    <div className="font-mono leading-snug space-y-0.5">
      <div className={`text-neutral-600 font-medium ${isCompact ? "text-[10.5px]" : "text-[11px]"}`}>
        {formatDateSafe(start)} —
      </div>
      <div className={`text-[#1b1717] font-bold ${isCompact ? "text-[11px]" : "text-[11.5px]"}`}>
        {formatDateSafe(end)}
      </div>
    </div>
  );
}
