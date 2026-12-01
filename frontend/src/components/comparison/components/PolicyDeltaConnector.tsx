"use client";

import React from "react";
import { ArrowsLeftRight, TrendDown, TrendUp } from "@phosphor-icons/react";
import { formatShortInsurerName } from "@/lib/benefit-utils";
import type { PolicyDeltaData } from "../types";

export interface PolicyDeltaConnectorProps {
  delta: PolicyDeltaData;
  highlighted?: boolean;
}

function fmtSignedMoney(val: number): string {
  const abs = Math.abs(val).toLocaleString("en-MY", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });
  return `${val >= 0 ? "+" : "-"}RM ${abs}`;
}

export function PolicyDeltaConnector({
  delta,
  highlighted = false,
}: PolicyDeltaConnectorProps) {
  const hasAnySignal =
    delta.sum_insured_diff !== null ||
    delta.motor_premium_diff !== null ||
    delta.ncd_diff !== null ||
    delta.insurer_changed ||
    delta.addons_added.length > 0 ||
    delta.addons_removed.length > 0 ||
    delta.windscreen_diff !== null;

  if (!hasAnySignal) return null;

  return (
    <div
      className={`w-full rounded-[var(--rl-radius-sm)] border px-2.5 py-2 text-[11px] space-y-1.5 transition-colors ${
        highlighted
          ? "border-[#1b1717] border-l-[3px] border-l-[#ed1c24] bg-white shadow-xs"
          : "border-[#e5e5ea] bg-[#f5f5f7]/70"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-[#1b1717] font-mono truncate">
          {delta.from_label} → {delta.to_label}
        </span>
        {highlighted && (
          <span className="rounded-[var(--rl-radius-sm)] bg-[#1b1717] text-white px-1.5 py-0.5 text-[9px] font-bold uppercase shrink-0">
            Active Tab
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 flex-wrap">
        {delta.sum_insured_diff !== null && delta.sum_insured_diff !== 0 && (
          <span
            className={`inline-flex items-center gap-0.5 font-mono font-bold text-[10.5px] ${
              delta.sum_insured_diff < 0 ? "text-amber-800" : "text-[#1b1717]"
            }`}
            title={`Sum Insured change: ${fmtSignedMoney(delta.sum_insured_diff)}`}
          >
            {delta.sum_insured_diff < 0 ? (
              <TrendDown size={11} weight="bold" />
            ) : (
              <TrendUp size={11} weight="bold" />
            )}
            SI {fmtSignedMoney(delta.sum_insured_diff)}
            {delta.sum_insured_pct != null
              ? ` (${delta.sum_insured_pct > 0 ? "+" : ""}${delta.sum_insured_pct}%)`
              : ""}
          </span>
        )}
        {delta.motor_premium_diff !== null && delta.motor_premium_diff !== 0 && (
          <span
            className={`inline-flex items-center gap-0.5 font-mono font-bold text-[10.5px] ${
              delta.motor_premium_diff > 0 ? "text-[#ed1c24]" : "text-emerald-700"
            }`}
            title={`Motor Premium change: ${fmtSignedMoney(delta.motor_premium_diff)}`}
          >
            Prem {fmtSignedMoney(delta.motor_premium_diff)}
            {delta.motor_premium_pct != null
              ? ` (${delta.motor_premium_pct > 0 ? "+" : ""}${delta.motor_premium_pct}%)`
              : ""}
          </span>
        )}
      </div>

      {((delta.ncd_diff !== null && delta.ncd_diff !== 0) ||
        delta.insurer_changed ||
        delta.addons_added.length > 0 ||
        delta.addons_removed.length > 0 ||
        delta.windscreen_diff !== null) && (
        <div className="flex flex-wrap items-center gap-1 pt-0.5">
          {delta.ncd_diff !== null &&
            delta.ncd_diff !== 0 &&
            delta.ncd_from != null &&
            delta.ncd_to != null && (
              <span className="rounded-[var(--rl-radius-sm)] bg-emerald-50 text-emerald-800 border border-emerald-200 px-1.5 py-0.5 font-mono font-bold text-[9.5px]">
                NCD {delta.ncd_from}% → {delta.ncd_to}%
              </span>
            )}
          {delta.insurer_changed && delta.insurer_from && delta.insurer_to && (
            <span className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] bg-white text-[#1b1717] border border-[#e5e5ea] px-1.5 py-0.5 font-semibold text-[9.5px]">
              <ArrowsLeftRight size={9} weight="bold" />
              {formatShortInsurerName(delta.insurer_from)} → {formatShortInsurerName(delta.insurer_to)}
            </span>
          )}
          {delta.windscreen_diff !== null && delta.windscreen_diff !== 0 && (
            <span className="rounded-[var(--rl-radius-sm)] bg-white text-[#454545] border border-[#e5e5ea] px-1.5 py-0.5 font-mono font-semibold text-[9.5px]">
              WS {fmtSignedMoney(delta.windscreen_diff)}
            </span>
          )}
          {delta.addons_added.slice(0, 4).map((lbl) => (
            <span
              key={`add:${lbl}`}
              className="rounded-[var(--rl-radius-sm)] bg-emerald-50 text-emerald-800 border border-emerald-200 px-1.5 py-0.5 font-semibold text-[9.5px]"
            >
              + {lbl}
            </span>
          ))}
          {delta.addons_removed.slice(0, 4).map((lbl) => (
            <span
              key={`rem:${lbl}`}
              className="rounded-[var(--rl-radius-sm)] bg-rose-50 text-rose-800 border border-rose-200 px-1.5 py-0.5 font-semibold text-[9.5px]"
            >
              - {lbl}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
