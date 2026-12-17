"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import { Star } from "@phosphor-icons/react";
import type { InsurerSumInsuredItem, TenureRow } from "../types";
import { HighlightText } from "../HighlightText";

interface SumInsuredCellProps {
  tenure: TenureRow;
  isCompact: boolean;
  search: string;
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
}

function getValuationMeta(valuationType?: string | null): {
  shortTag: string | null;
  fullLabel: string;
  tagClass: string;
} {
  if (valuationType === "agreed_value") {
    return {
      shortTag: "AV",
      fullLabel: "Agreed Value",
      tagClass: "border-neutral-300 bg-neutral-100 text-[#1b1717]",
    };
  }
  if (valuationType === "not_applicable") {
    return {
      shortTag: null,
      fullLabel: "Not Applicable",
      tagClass: "",
    };
  }
  return {
    shortTag: "MV",
    fullLabel: "Market Value",
    tagClass: "border-neutral-200 bg-white text-neutral-500",
  };
}

function resolveItems(tenure: TenureRow): InsurerSumInsuredItem[] {
  if (Array.isArray(tenure.insurer_sum_insured)) {
    return tenure.insurer_sum_insured;
  }
  const items: InsurerSumInsuredItem[] = (tenure.sourced_quotes || []).map((q) => ({
    key: `q:${q.session_id}`,
    session_id: q.session_id,
    company: q.company,
    short_name: q.short_name || q.company,
    sum_insured: q.sum_insured,
    sum_insured_display: q.sum_insured_display ?? q.sum_insured ?? null,
    valuation_type: q.valuation_type ?? "market_value",
    is_tpo: Boolean(q.is_tpo),
    is_winner: Boolean(q.is_winner),
    is_policy: false,
    source: "quotation",
  }));
  const cn =
    tenure.covernote_policy && !tenure.covernote_policy.is_previous_year_policy
      ? tenure.covernote_policy
      : null;
  if (cn) {
    items.push({
      key: `p:${cn.session_id || tenure.id}`,
      session_id: cn.session_id,
      company: cn.company,
      short_name: cn.short_name || cn.company,
      sum_insured: cn.sum_insured != null ? String(cn.sum_insured) : null,
      sum_insured_display:
        cn.sum_insured_display ?? (cn.sum_insured != null ? String(cn.sum_insured) : null),
      valuation_type: cn.valuation_type ?? "market_value",
      is_tpo: Boolean(cn.is_tpo),
      is_winner: true,
      is_policy: true,
      source: "covernote",
    });
  }
  return items;
}

function SumInsuredAmountBadge({
  item,
  isCompact,
  isPolicy,
}: {
  item: InsurerSumInsuredItem;
  isCompact: boolean;
  isPolicy: boolean;
}) {
  if (item.is_tpo) {
    return (
      <span
        className="font-mono text-[10px] font-semibold text-neutral-500 shrink-0"
        title={`${item.company}: Third Party Only — Sum Insured Not Applicable`}
      >
        TPO · N/A
      </span>
    );
  }

  const displayAmt = item.sum_insured_display;
  if (!displayAmt) {
    return (
      <span
        className="font-mono text-[10.5px] text-neutral-400 shrink-0"
        title={`${item.company}: Sum Insured not detected`}
      >
        —
      </span>
    );
  }

  const valMeta = getValuationMeta(item.valuation_type);
  const showTag = Boolean(valMeta.shortTag && (!isCompact || item.valuation_type === "agreed_value"));

  return (
    <span
      className="inline-flex items-center gap-1 shrink-0"
      title={`${item.company}: RM ${displayAmt} (${valMeta.fullLabel})`}
    >
      <span
        className={`font-mono font-bold ${
          isCompact ? "text-[10px]" : "text-[10.5px]"
        } ${isPolicy ? "text-emerald-900" : "text-[#1b1717]"}`}
      >
        RM {displayAmt}
      </span>
      {showTag && valMeta.shortTag && (
        <span
          className={`rounded-[var(--rl-radius-sm)] border px-1 py-0 text-[8.5px] font-bold leading-tight ${valMeta.tagClass}`}
        >
          {valMeta.shortTag}
        </span>
      )}
    </span>
  );
}

export function SumInsuredCell({
  tenure,
  isCompact,
  search,
  onOpenWorkspace,
}: SumInsuredCellProps) {
  const items = resolveItems(tenure);
  const quoteItems = items.filter((item) => !item.is_policy);
  const policyItems = items.filter((item) => item.is_policy);
  const prevCn = tenure.previous_covernote_policy;
  const prevSiDisplay = prevCn?.sum_insured_display ?? (prevCn?.sum_insured ? String(prevCn.sum_insured) : null);

  if (quoteItems.length === 0 && policyItems.length === 0) {
    if (prevCn && prevSiDisplay) {
      return (
        <div className={`space-y-0.5 min-w-0 ${isCompact ? "max-w-[198px]" : "max-w-[238px]"}`}>
          <div className="text-[10px] text-neutral-400 italic leading-tight">No quotes yet</div>
          <div
            className="flex items-center justify-between gap-1.5 min-w-0 text-[10px] text-neutral-500 leading-tight"
            title={`Last year's policy (${prevCn.company}): RM ${prevSiDisplay}`}
          >
            <span className="truncate">Prev · {prevCn.short_name || prevCn.company}</span>
            <span className="font-mono font-semibold shrink-0">RM {prevSiDisplay}</span>
          </div>
        </div>
      );
    }
    return <span className="text-[11px] font-mono text-neutral-400">—</span>;
  }

  return (
    <div className={`space-y-1 min-w-0 ${isCompact ? "max-w-[198px]" : "max-w-[238px]"}`}>
      {quoteItems.map((item) => {
        const shortLabel = item.short_name || item.company;
        const targetUrl = item.session_id
          ? `/sessions/${item.session_id}/review`
          : `/comparison?tenure_id=${tenure.id}`;
        const valMeta = getValuationMeta(item.valuation_type);
        const linkTitle = item.sum_insured_display
          ? `${item.company} — RM ${item.sum_insured_display} (${valMeta.fullLabel})`
          : `${item.company} — ${item.is_tpo ? "Third Party Only (N/A)" : "Sum Insured not set"}`;

        return (
          <div key={item.key} className="flex items-center justify-between gap-1.5 min-w-0 leading-tight">
            <Link
              href={targetUrl as Route}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                if (item.session_id && onOpenWorkspace) {
                  e.preventDefault();
                  onOpenWorkspace(targetUrl, tenure, true);
                }
              }}
              className={`inline-flex items-center gap-1 text-[11px] hover:underline truncate ${
                item.is_winner ? "font-bold text-amber-900" : "font-semibold text-[#1b1717]"
              }`}
              title={linkTitle}
            >
              {item.is_winner && <Star size={10} weight="fill" className="text-amber-500 shrink-0" />}
              <span className="truncate">
                <HighlightText text={shortLabel} query={search} />
              </span>
            </Link>
            <SumInsuredAmountBadge item={item} isCompact={isCompact} isPolicy={false} />
          </div>
        );
      })}

      {policyItems.map((item) => {
        const shortLabel = item.short_name || item.company;
        const targetUrl = item.session_id ? `/sessions/${item.session_id}/review` : null;
        return (
          <div
            key={item.key}
            className={`leading-tight ${quoteItems.length > 0 ? "pt-0.5 border-t border-neutral-100" : ""}`}
          >
            <div className="flex items-center justify-between gap-1.5 min-w-0">
              {targetUrl ? (
                <Link
                  href={targetUrl as Route}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => {
                    if (onOpenWorkspace) {
                      e.preventDefault();
                      onOpenWorkspace(targetUrl, tenure, true);
                    }
                  }}
                  className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 hover:underline truncate"
                  title={`Open ${item.company} policy workspace in new tab`}
                >
                  <span className="truncate">
                    <HighlightText text={shortLabel} query={search} />
                  </span>
                  <span className="rounded bg-emerald-50 border border-emerald-200 px-1 py-0 text-[9px] font-bold text-emerald-800 shrink-0">
                    Policy
                  </span>
                </Link>
              ) : (
                <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 truncate">
                  <span className="truncate">
                    <HighlightText text={shortLabel} query={search} />
                  </span>
                  <span className="rounded bg-emerald-50 border border-emerald-200 px-1 py-0 text-[9px] font-bold text-emerald-800 shrink-0">
                    Policy
                  </span>
                </span>
              )}
              <SumInsuredAmountBadge item={item} isCompact={isCompact} isPolicy={true} />
            </div>
          </div>
        );
      })}
    </div>
  );
}
