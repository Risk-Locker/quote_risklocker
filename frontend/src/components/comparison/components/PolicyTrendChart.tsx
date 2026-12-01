"use client";

import React, { useState } from "react";
import { CaretDown, CaretUp, ChartLineUp } from "@phosphor-icons/react";
import type { PolicyTimelineCardData } from "../types";

export interface PolicyTrendChartProps {
  chronologicalPolicies: PolicyTimelineCardData[];
  defaultExpanded?: boolean;
}

export function PolicyTrendChart({
  chronologicalPolicies,
  defaultExpanded = true,
}: PolicyTrendChartProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const points = chronologicalPolicies.filter(
    (p) => p.has_policy_data && (p.sum_insured > 0 || p.motor_premium > 0 || p.total_payable > 0)
  );

  if (points.length < 2) return null;

  const first = points[0];
  const last = points[points.length - 1];
  const siDeltaPct =
    first.sum_insured > 0 && last.sum_insured > 0
      ? (((last.sum_insured - first.sum_insured) / first.sum_insured) * 100).toFixed(1)
      : null;
  const premDeltaPct =
    first.motor_premium > 0 && last.motor_premium > 0
      ? (((last.motor_premium - first.motor_premium) / first.motor_premium) * 100).toFixed(1)
      : null;

  const width = 300;
  const height = 112;
  const padX = 24;
  const padTop = 14;
  const padBottom = 22;
  const innerW = width - padX * 2;
  const innerH = height - padTop - padBottom;

  const maxSi = Math.max(...points.map((p) => p.sum_insured || 0), 1);
  const maxPrem = Math.max(...points.map((p) => p.motor_premium || p.total_payable || 0), 1);

  const coords = points.map((p, i) => {
    const x = points.length === 1 ? padX + innerW / 2 : padX + (i / (points.length - 1)) * innerW;
    const siVal = p.sum_insured || 0;
    const premVal = p.motor_premium || p.total_payable || 0;
    const barH = siVal > 0 ? Math.max(4, (siVal / maxSi) * innerH) : 0;
    const premY = padTop + innerH - (premVal / maxPrem) * (innerH * 0.9);
    return { p, x, siVal, premVal, barH, premY };
  });

  const polylinePoints = coords.map((c) => `${c.x.toFixed(1)},${c.premY.toFixed(1)}`).join(" ");

  return (
    <div className="rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white p-3.5 shadow-sm">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="w-full flex items-center justify-between gap-2 text-left cursor-pointer"
      >
        <div className="flex items-center gap-1.5 min-w-0">
          <ChartLineUp size={14} weight="bold" className="text-[#ed1c24] shrink-0" />
          <span className="text-xs font-bold uppercase tracking-wider text-[#1b1717] truncate">
            Multi-Year Value vs. Premium
          </span>
        </div>
        <span className="text-neutral-500 shrink-0">
          {expanded ? <CaretUp size={13} weight="bold" /> : <CaretDown size={13} weight="bold" />}
        </span>
      </button>

      {expanded && (
        <div className="mt-2.5 pt-2.5 border-t border-[#e5e5ea] space-y-2">
          <div className="flex items-center justify-between gap-2 text-[10px]">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex items-center gap-1 text-neutral-600 font-semibold">
                <span className="size-2 rounded-xs bg-neutral-300 inline-block" />
                Sum Insured
              </span>
              <span className="inline-flex items-center gap-1 text-[#ed1c24] font-semibold">
                <span className="size-2 rounded-full bg-[#ed1c24] inline-block" />
                Motor Premium
              </span>
            </div>
            <span className="font-mono text-neutral-500">{points.length} Yrs</span>
          </div>

          <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-auto overflow-visible">
            <line
              x1={padX - 8}
              y1={padTop + innerH}
              x2={width - padX + 8}
              y2={padTop + innerH}
              stroke="#e5e7eb"
              strokeWidth="1"
            />
            {coords.map((c) => (
              <g key={c.p.tenure_id}>
                {c.barH > 0 && (
                  <rect
                    x={c.x - 10}
                    y={padTop + innerH - c.barH}
                    width={20}
                    height={c.barH}
                    rx={3}
                    fill={c.p.role === "current" ? "#d1d5db" : "#e5e7eb"}
                  >
                    <title>{`${c.p.year} Sum Insured: RM ${c.siVal.toLocaleString("en-MY")}`}</title>
                  </rect>
                )}
                <text
                  x={c.x}
                  y={height - 5}
                  textAnchor="middle"
                  fontSize="9"
                  fontWeight={c.p.role === "current" ? "700" : "600"}
                  fill={c.p.role === "current" ? "#111827" : "#6b7280"}
                >
                  {c.p.year}
                </text>
              </g>
            ))}
            <polyline
              fill="none"
              stroke="#ed1c24"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={polylinePoints}
            />
            {coords.map((c) => (
              <g key={`pt:${c.p.tenure_id}`}>
                <circle
                  cx={c.x}
                  cy={c.premY}
                  r={c.p.role === "current" ? 4 : 3}
                  fill={c.p.role === "current" ? "#ed1c24" : "#ffffff"}
                  stroke="#ed1c24"
                  strokeWidth="2"
                >
                  <title>{`${c.p.year} Premium: RM ${c.premVal.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`}</title>
                </circle>
              </g>
            ))}
          </svg>

          {(siDeltaPct !== null || premDeltaPct !== null) && (
            <div className="rounded-[var(--rl-radius-sm)] bg-neutral-50 border border-neutral-200/80 px-2.5 py-1.5 text-[10px] text-neutral-700 flex items-center justify-between gap-2">
              {siDeltaPct !== null && (
                <span>
                  Value:{" "}
                  <strong className="font-mono text-neutral-900">
                    {Number(siDeltaPct) > 0 ? `+${siDeltaPct}%` : `${siDeltaPct}%`}
                  </strong>
                </span>
              )}
              {premDeltaPct !== null && (
                <span>
                  Premium:{" "}
                  <strong className={`font-mono ${Number(premDeltaPct) > 0 ? "text-rose-700" : "text-emerald-700"}`}>
                    {Number(premDeltaPct) > 0 ? `+${premDeltaPct}%` : `${premDeltaPct}%`}
                  </strong>
                </span>
              )}
              <span className="font-mono text-neutral-500">
                {first.year}–{last.year}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
