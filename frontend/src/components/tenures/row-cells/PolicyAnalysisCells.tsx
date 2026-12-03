"use client";

import React from "react";
import type { PolicyAnalysisData, PolicyAnalysisMetric } from "../types";

interface PolicyAnalysisCellsProps {
  analysis?: PolicyAnalysisData | null;
  isCompact: boolean;
  cellPadding: string;
  subWidth: string;
}

function buildMetricTooltip(
  label: string,
  metric: PolicyAnalysisMetric,
  unit: "rm" | "pct",
  rank1Company?: string | null,
): string {
  const prefix = rank1Company ? `Rank 1 (${rank1Company})` : "Rank 1";
  const formatVal = (v: string | null) => {
    if (v === null) return "—";
    return unit === "rm" ? `RM ${v}` : `${v}%`;
  };
  const formatDelta = (d: string | null) => {
    if (d === null) return "";
    const isNeg = d.startsWith("-");
    const clean = isNeg ? d.slice(1) : d;
    const sign = isNeg ? "-" : "+";
    return unit === "rm" ? ` (${sign}RM ${clean})` : ` (${sign}${clean}%)`;
  };
  return `${label}: ${prefix} ${formatVal(metric.current)} vs Last Policy ${formatVal(metric.previous)}${formatDelta(metric.delta)}`;
}

function MetricBadge({
  label,
  metric,
  unit,
  rank1Company,
  isCompact,
}: {
  label: string;
  metric: PolicyAnalysisMetric | null;
  unit: "rm" | "pct";
  rank1Company?: string | null;
  isCompact: boolean;
}) {
  if (!metric || metric.flag === null) {
    return (
      <span
        className="inline-flex items-center justify-center text-[11px] font-mono text-neutral-400"
        title={`${label}: Missing on Rank 1 or Previous Policy`}
      >
        —
      </span>
    );
  }

  const text = metric.flag ? "Yes" : "No";
  const toneClasses =
    metric.tone === "bad"
      ? "bg-rose-100 text-rose-800 border-rose-200"
      : metric.tone === "good"
        ? "bg-emerald-100 text-emerald-800 border-emerald-200"
        : "bg-neutral-100 text-neutral-700 border-neutral-200";

  return (
    <span
      className={`inline-flex items-center justify-center rounded-[var(--rl-radius-sm)] border font-bold leading-none ${
        isCompact ? "px-1.5 py-0.5 text-[10px] min-w-[30px]" : "px-2 py-1 text-[11px] min-w-[36px]"
      } ${toneClasses}`}
      title={buildMetricTooltip(label, metric, unit, rank1Company)}
    >
      {text}
    </span>
  );
}

export function PolicyAnalysisCells({
  analysis,
  isCompact,
  cellPadding,
  subWidth,
}: PolicyAnalysisCellsProps) {
  if (!analysis || analysis.status === "prev_na") {
    return (
      <td
        colSpan={3}
        className={`text-center border-x border-neutral-200/70 bg-neutral-50/40 ${cellPadding}`}
      >
        <span
          className={`inline-flex items-center justify-center rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-100/90 text-neutral-600 font-semibold whitespace-nowrap ${
            isCompact ? "px-1.5 py-0.5 text-[10px]" : "px-2 py-0.5 text-[11px]"
          }`}
          title="No previous year policy on record to compare against"
        >
          {isCompact ? "Prev Policy N/A" : "Previous Policy N/A"}
        </span>
      </td>
    );
  }

  if (analysis.status === "no_quotes") {
    return (
      <td
        colSpan={3}
        className={`text-center border-x border-neutral-200/70 bg-neutral-50/40 ${cellPadding}`}
      >
        <span
          className={`inline-flex items-center justify-center rounded-[var(--rl-radius-sm)] border border-amber-200/80 bg-amber-50/70 text-amber-800 font-semibold whitespace-nowrap ${
            isCompact ? "px-1.5 py-0.5 text-[10px]" : "px-2 py-0.5 text-[11px]"
          }`}
          title="Previous policy found, waiting for current renewal quotations to compare"
        >
          Awaiting Quotes
        </span>
      </td>
    );
  }

  return (
    <>
      <td className={`text-center border-l border-neutral-200/70 ${cellPadding} ${subWidth}`}>
        <MetricBadge
          label="Excess"
          metric={analysis.excess}
          unit="rm"
          rank1Company={analysis.rank1_company}
          isCompact={isCompact}
        />
      </td>
      <td className={`text-center border-l border-neutral-100 ${cellPadding} ${subWidth}`}>
        <MetricBadge
          label="Insurance Premium"
          metric={analysis.premium}
          unit="rm"
          rank1Company={analysis.rank1_company}
          isCompact={isCompact}
        />
      </td>
      <td className={`text-center border-l border-neutral-100 border-r border-r-neutral-200/70 ${cellPadding} ${subWidth}`}>
        <MetricBadge
          label="NCD"
          metric={analysis.ncd}
          unit="pct"
          rank1Company={analysis.rank1_company}
          isCompact={isCompact}
        />
      </td>
    </>
  );
}
