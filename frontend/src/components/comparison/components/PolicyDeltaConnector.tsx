"use client";

import React from "react";
import { ArrowDown, ArrowsLeftRight, TrendDown, TrendUp } from "@phosphor-icons/react";
import { formatShortInsurerName } from "@/lib/benefit-utils";
import type { PolicyDeltaData } from "../types";

export interface PolicyDeltaConnectorProps {
  delta: PolicyDeltaData;
}

function fmtSignedMoney(val: number): string {
  const abs = Math.abs(val).toLocaleString("en-MY", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });
  return `${val >= 0 ? "+" : "-"}RM ${abs}`;
}

export function PolicyDeltaConnector({ delta }: PolicyDeltaConnectorProps) {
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
    <div className="relative flex items-center justify-center py-0.5">
      <div className="w-full rounded-[var(--rl-radius-sm)] border border-neutral-200/90 bg-neutral-50/90 px-2.5 py-1.5 text-[10px] space-y-1">
        <div className="flex items-center justify-between gap-1.5 text-neutral-600 font-semibold">
          <span className="inline-flex items-center gap-1 text-[9px] uppercase tracking-wider text-neutral-500">
            <ArrowDown size={10} weight="bold" />
            YoY Change
          </span>
          <div className="flex items-center gap-1.5 flex-wrap justify-end">
            {delta.sum_insured_diff !== null && delta.sum_insured_diff !== 0 && (
              <span
                className={`inline-flex items-center gap-0.5 font-mono font-bold ${
                  delta.sum_insured_diff < 0 ? "text-amber-700" : "text-sky-700"
                }`}
                title={`Sum Insured change: ${fmtSignedMoney(delta.sum_insured_diff)}`}
              >
                {delta.sum_insured_diff < 0 ? (
                  <TrendDown size={10} weight="bold" />
                ) : (
                  <TrendUp size={10} weight="bold" />
                )}
                SI {fmtSignedMoney(delta.sum_insured_diff)}
                {delta.sum_insured_pct != null ? ` (${delta.sum_insured_pct > 0 ? "+" : ""}${delta.sum_insured_pct}%)` : ""}
              </span>
            )}
            {delta.motor_premium_diff !== null && delta.motor_premium_diff !== 0 && (
              <span
                className={`inline-flex items-center gap-0.5 font-mono font-bold ${
                  delta.motor_premium_diff > 0 ? "text-rose-700" : "text-emerald-700"
                }`}
                title={`Motor Premium change: ${fmtSignedMoney(delta.motor_premium_diff)}`}
              >
                Prem {fmtSignedMoney(delta.motor_premium_diff)}
                {delta.motor_premium_pct != null ? ` (${delta.motor_premium_pct > 0 ? "+" : ""}${delta.motor_premium_pct}%)` : ""}
              </span>
            )}
          </div>
        </div>

        {(delta.ncd_diff !== null && delta.ncd_diff !== 0) ||
        delta.insurer_changed ||
        delta.addons_added.length > 0 ||
        delta.addons_removed.length > 0 ||
        delta.windscreen_diff !== null ? (
          <div className="flex flex-wrap items-center gap-1 pt-0.5">
            {delta.ncd_diff !== null && delta.ncd_diff !== 0 && delta.ncd_from != null && delta.ncd_to != null && (
              <span className="rounded bg-emerald-50 text-emerald-800 border border-emerald-200 px-1.5 py-0.5 font-mono font-bold text-[9px]">
                NCD {delta.ncd_from}% → {delta.ncd_to}%
              </span>
            )}
            {delta.insurer_changed && delta.insurer_from && delta.insurer_to && (
              <span className="inline-flex items-center gap-0.5 rounded bg-sky-50 text-sky-900 border border-sky-200 px-1.5 py-0.5 font-semibold text-[9px]">
                <ArrowsLeftRight size={9} weight="bold" />
                {formatShortInsurerName(delta.insurer_from)} → {formatShortInsurerName(delta.insurer_to)}
              </span>
            )}
            {delta.windscreen_diff !== null && delta.windscreen_diff !== 0 && (
              <span className="rounded bg-neutral-100 text-neutral-700 border border-neutral-200 px-1.5 py-0.5 font-mono font-semibold text-[9px]">
                WS {fmtSignedMoney(delta.windscreen_diff)}
              </span>
            )}
            {delta.addons_added.slice(0, 3).map((lbl) => (
              <span
                key={`add:${lbl}`}
                className="rounded bg-emerald-50 text-emerald-800 border border-emerald-200 px-1.5 py-0.5 font-semibold text-[9px]"
              >
                + {lbl}
              </span>
            ))}
            {delta.addons_removed.slice(0, 3).map((lbl) => (
              <span
                key={`rem:${lbl}`}
                className="rounded bg-rose-50 text-rose-800 border border-rose-200 px-1.5 py-0.5 font-semibold text-[9px]"
              >
                - {lbl}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}
