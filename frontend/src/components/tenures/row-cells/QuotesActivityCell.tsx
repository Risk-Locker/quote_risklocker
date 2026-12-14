"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import { ClockCounterClockwise, Star } from "@phosphor-icons/react";
import type { TenureRow } from "../types";
import { formatDateTimeSafe } from "../types";
import { HighlightText } from "../HighlightText";

export function QuotesActivityCell({
  tenure,
  isCompact,
  search,
  onOpenWorkspace,
  onOpenChangeLog,
}: {
  tenure: TenureRow;
  isCompact: boolean;
  search: string;
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
  onOpenChangeLog?: (tenure: TenureRow) => void;
}) {
  const quotes = tenure.sourced_quotes || [];
  const cn = tenure.covernote_policy && !tenure.covernote_policy.is_previous_year_policy
    ? tenure.covernote_policy
    : null;
  const changeCount = tenure.change_log_count ?? 0;

  return (
    <div className={`space-y-1.5 min-w-0 ${isCompact ? "max-w-[210px]" : "max-w-[265px]"}`}>
      {/* Row-by-row clickable list of Quotations & Issued Policies */}
      {quotes.length === 0 && !cn ? (
        <div className="text-[11px] text-neutral-400 italic">No quotes uploaded yet</div>
      ) : (
        <div className="space-y-1">
          {quotes.map((q) => {
            const wsUrl = `/sessions/${q.session_id}/review`;
            const shortLabel = q.short_name || q.company;
            const metaLine = q.last_edited_by_name
              ? `Edited by ${q.last_edited_by_name} · ${formatDateTimeSafe(q.last_edited_at, "")}`
              : q.uploaded_by_name
                ? `Uploaded by ${q.uploaded_by_name} · ${formatDateTimeSafe(q.uploaded_at, "")}`
                : null;
            return (
              <div key={q.session_id} className="leading-tight">
                <div className="flex items-center justify-between gap-1.5 min-w-0">
                  <Link
                    href={wsUrl as Route}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => {
                      if (onOpenWorkspace) {
                        e.preventDefault();
                        onOpenWorkspace(wsUrl, tenure, true);
                      }
                    }}
                    className={`inline-flex items-center gap-1 text-[11px] hover:underline truncate ${
                      q.is_winner
                        ? "font-bold text-amber-900"
                        : "font-semibold text-[#1b1717]"
                    }`}
                    title={`Open ${q.company} quotation workspace in new tab`}
                  >
                    {q.is_winner && <Star size={10} weight="fill" className="text-amber-500 shrink-0" />}
                    <span className="truncate">
                      <HighlightText text={shortLabel} query={search} />
                    </span>
                  </Link>
                  {q.total_payable && (
                    <span className="font-mono text-[10.5px] font-bold text-neutral-700 shrink-0">
                      RM {q.total_payable}
                    </span>
                  )}
                </div>
                {!isCompact && metaLine && (
                  <div className="text-[9.5px] text-[#6e6e73] truncate pl-0.5">
                    {metaLine}
                  </div>
                )}
              </div>
            );
          })}

          {cn && (
            <div className="leading-tight pt-0.5 border-t border-neutral-100">
              <div className="flex items-center justify-between gap-1.5 min-w-0">
                {cn.session_id ? (
                  <Link
                    href={`/sessions/${cn.session_id}/review` as Route}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => {
                      if (onOpenWorkspace && cn.session_id) {
                        e.preventDefault();
                        onOpenWorkspace(`/sessions/${cn.session_id}/review`, tenure, true);
                      }
                    }}
                    className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 hover:underline truncate"
                    title={`Open ${cn.company} policy workspace in new tab`}
                  >
                    <span className="truncate">{cn.short_name || cn.company}</span>
                    <span className="rounded bg-emerald-50 border border-emerald-200 px-1 py-0 text-[9px] font-bold text-emerald-800 shrink-0">
                      Policy
                    </span>
                  </Link>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 truncate">
                    <span className="truncate">{cn.short_name || cn.company}</span>
                    <span className="rounded bg-emerald-50 border border-emerald-200 px-1 py-0 text-[9px] font-bold text-emerald-800 shrink-0">
                      Policy
                    </span>
                  </span>
                )}
                {cn.total_payable && (
                  <span className="font-mono text-[10.5px] font-bold text-emerald-900 shrink-0">
                    RM {cn.total_payable}
                  </span>
                )}
              </div>
              {!isCompact && (cn.last_edited_by_name || cn.uploaded_by_name) && (
                <div className="text-[9.5px] text-emerald-700/80 truncate pl-0.5">
                  {cn.last_edited_by_name
                    ? `Edited by ${cn.last_edited_by_name} · ${formatDateTimeSafe(cn.last_edited_at, "")}`
                    : `Uploaded by ${cn.uploaded_by_name} · ${formatDateTimeSafe(cn.uploaded_at, "")}`}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Footer: Comparison link + Serious-Only Change Log trigger */}
      <div className="flex items-center justify-between gap-2 pt-0.5">
        <Link
          href={`/comparison?tenure_id=${tenure.id}` as Route}
          target="_blank"
          rel="noopener noreferrer"
          className="text-[10px] font-bold text-amber-800 hover:text-amber-950 hover:underline shrink-0"
        >
          {quotes.length > 0 ? `Compare (${quotes.length}) →` : "Open comparison →"}
        </Link>

        {onOpenChangeLog && (
          <button
            type="button"
            onClick={() => onOpenChangeLog(tenure)}
            className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-1.5 py-0.5 text-[10px] font-semibold transition-colors cursor-pointer ${
              changeCount > 0
                ? "border-neutral-300 bg-[#fafafa] text-[#1b1717] hover:border-[#1b1717]"
                : "border-transparent text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100"
            }`}
            title="View serious workspace & ledger edit history"
          >
            <ClockCounterClockwise size={11} weight="bold" />
            <span>Change Log{changeCount > 0 ? ` (${changeCount})` : ""}</span>
          </button>
        )}
      </div>
    </div>
  );
}
