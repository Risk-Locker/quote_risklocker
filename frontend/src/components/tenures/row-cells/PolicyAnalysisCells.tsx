"use client";

import React from "react";
import { ArrowDown, ArrowUp, CheckCircle, PlusCircle, WarningCircle } from "@phosphor-icons/react";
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

function resolveSemanticDisplay(
  metric: PolicyAnalysisMetric,
): { text: string; icon: "positive_check" | "positive_plus" | "good_down" | "good_up" | "bad_alert" } {
  const st = metric.state;
  const fallbackLabel = metric.label || (metric.flag ? "Yes" : "No");
  if (st === "nil") {
    return { text: metric.label || "Nil", icon: "positive_plus" };
  }
  if (st === "maintained") {
    return { text: metric.label || "Maintained", icon: "positive_check" };
  }
  if (st === "decreased") {
    return {
      text: metric.label || "Decreased",
      icon: metric.tone === "bad" ? "bad_alert" : "good_down",
    };
  }
  if (st === "increased") {
    return {
      text: metric.label || "Increased",
      icon: metric.tone === "bad" ? "bad_alert" : "good_up",
    };
  }
  return {
    text: fallbackLabel,
    icon: metric.tone === "bad" ? "bad_alert" : "positive_check",
  };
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
  if (!metric || (metric.flag === null && !metric.state)) {
    return (
      <span
        className="inline-flex items-center justify-center text-[11px] font-mono text-neutral-400"
        title={`${label}: Missing on Rank 1 or Previous Policy`}
      >
        —
      </span>
    );
  }

  const { text, icon } = resolveSemanticDisplay(metric);
  const toneClasses =
    metric.tone === "bad"
      ? "bg-rose-50 text-rose-800 border-rose-200"
      : metric.tone === "good"
        ? "bg-emerald-50 text-emerald-800 border-emerald-200"
        : "bg-neutral-100 text-neutral-700 border-neutral-200";

  const iconSize = isCompact ? 10 : 11;
  const IconEl =
    icon === "bad_alert" ? (
      <WarningCircle size={iconSize} weight="fill" className="text-rose-600 shrink-0" />
    ) : icon === "positive_plus" ? (
      <PlusCircle size={iconSize} weight="fill" className="text-emerald-600 shrink-0" />
    ) : icon === "good_down" ? (
      <ArrowDown size={iconSize} weight="bold" className="text-emerald-600 shrink-0" />
    ) : icon === "good_up" ? (
      <ArrowUp size={iconSize} weight="bold" className="text-emerald-600 shrink-0" />
    ) : (
      <CheckCircle size={iconSize} weight="fill" className="text-emerald-600 shrink-0" />
    );

  return (
    <span
      className={`inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] border font-bold leading-none whitespace-nowrap ${
        isCompact ? "px-1.5 py-0.5 text-[9.5px]" : "px-2 py-1 text-[10.5px]"
      } ${toneClasses}`}
      title={buildMetricTooltip(label, metric, unit, rank1Company)}
    >
      {IconEl}
      <span>{text}</span>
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
        className={`text-center border-r border-[#e1e3ea] bg-neutral-50/40 ${cellPadding}`}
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
        className={`text-center border-r border-[#e1e3ea] bg-neutral-50/40 ${cellPadding}`}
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
      <td className={`text-center border-r border-[#eceef3] ${cellPadding} ${subWidth}`}>
        <MetricBadge
          label="Excess"
          metric={analysis.excess}
          unit="rm"
          rank1Company={analysis.rank1_company}
          isCompact={isCompact}
        />
      </td>
      <td className={`text-center border-r border-[#eceef3] ${cellPadding} ${subWidth}`}>
        <MetricBadge
          label="Basic Premium (pre-NCD)"
          metric={analysis.premium}
          unit="rm"
          rank1Company={analysis.rank1_company}
          isCompact={isCompact}
        />
      </td>
      <td className={`text-center border-r border-[#e1e3ea] ${cellPadding} ${subWidth}`}>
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
