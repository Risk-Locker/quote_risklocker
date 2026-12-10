"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import { FilePdf } from "@phosphor-icons/react";
import { fileUrl } from "@/lib/api";
import type { TenureRow } from "../types";
import { HighlightText } from "../HighlightText";

type QuoteStatusTone = "covernote" | "previous" | "winner" | "awaiting" | "none";

const STATUS_CHIP: Record<QuoteStatusTone, { label: string; className: string }> = {
  covernote: { label: "Cover Note", className: "bg-emerald-50 text-emerald-800 border-emerald-200" },
  previous: { label: "Previous Policy", className: "bg-blue-50 text-blue-800 border-blue-200" },
  winner: { label: "Winner Selected · Awaiting CN", className: "bg-amber-50 text-amber-800 border-amber-200" },
  awaiting: { label: "Comparing Quotes", className: "bg-neutral-100 text-neutral-700 border-neutral-200" },
  none: { label: "No quotes yet", className: "bg-neutral-100 text-neutral-600 border-neutral-200" },
};

interface QuoteHeadline {
  company: string | null;
  amount: string | null;
  tone: QuoteStatusTone;
  pdf: { fileId: string; label: string; title: string } | null;
}

function toDisplayAmount(value: number | string | null | undefined): string | null {
  if (value === null || value === undefined || value === "") return null;
  return String(value);
}

/** Resolve the single headline (insurer, amount, status, PDF) shown for a tenure. Display-only. */
function resolveQuoteHeadline(t: TenureRow): QuoteHeadline {
  const cn = t.covernote_policy;
  if (cn) {
    return {
      company: cn.company,
      amount: toDisplayAmount(cn.total_payable),
      tone: cn.is_previous_year_policy ? "previous" : "covernote",
      pdf: cn.uploaded_file_id
        ? { fileId: cn.uploaded_file_id, label: cn.file_name || "Cover Note PDF", title: "Open Cover Note PDF in new tab" }
        : null,
    };
  }
  const quotes = tenureOrNull(t.sourced_quotes);
  if (quotes.length === 0) {
    if (t.has_selected_winner || t.winning_company_name || t.won_premium !== null) {
      return {
        company: t.winning_company_name || null,
        amount: toDisplayAmount(t.won_premium),
        tone: "winner",
        pdf: t.winning_file_id
          ? { fileId: t.winning_file_id, label: t.winning_file_name || "Won PDF", title: "Open Won Quotation PDF" }
          : null,
      };
    }
    return { company: null, amount: null, tone: "none", pdf: null };
  }
  const winner = quotes.find((q) => q.is_winner);
  const leading = winner || quotes[0];
  const isSealed = Boolean(winner?.is_winner || t.has_selected_winner || t.stage === "Close - Win" || t.status === "hit");
  let pdf: QuoteHeadline["pdf"] = null;
  if (t.winning_file_id) {
    pdf = { fileId: t.winning_file_id, label: "Won PDF", title: "Open Won Quotation PDF" };
  } else if (leading?.uploaded_file_id) {
    pdf = {
      fileId: leading.uploaded_file_id,
      label: isSealed ? "Accepted PDF" : "Leading PDF",
      title: `Open ${isSealed ? "Accepted" : "Leading"} Quotation PDF (${leading.company})`,
    };
  }
  return {
    company: t.winning_company_name || leading.company,
    amount: toDisplayAmount(t.won_premium) ?? toDisplayAmount(leading.total_payable),
    tone: isSealed ? "winner" : "awaiting",
    pdf,
  };
}

function tenureOrNull<T>(arr: T[] | undefined | null): T[] {
  return Array.isArray(arr) ? arr : [];
}

function ComparisonLink({ tenureId, count }: { tenureId: string; count: number }) {
  return (
    <Link
      href={`/comparison?tenure_id=${tenureId}` as Route}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center text-[10px] font-bold text-amber-800 hover:text-amber-950 hover:underline shrink-0"
      title="Open Marketing Comparison in new tab"
    >
      {count > 0 ? `${count} quote${count === 1 ? "" : "s"} →` : "Open comparison →"}
    </Link>
  );
}

function PdfLink({ pdf, search, compact }: { pdf: NonNullable<QuoteHeadline["pdf"]>; search: string; compact: boolean }) {
  return (
    <a
      href={fileUrl(`/uploaded-files/${pdf.fileId}/content`)}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-[10px] font-bold text-rose-700 hover:text-rose-900 bg-rose-50 hover:bg-rose-100 px-1.5 rounded border border-rose-200 transition-colors min-w-0"
      title={pdf.title}
      aria-label={pdf.title}
    >
      <FilePdf size={11} weight="fill" className="shrink-0" />
      {!compact && (
        <span className="truncate max-w-[120px]">
          <HighlightText text={pdf.label} query={search} />
        </span>
      )}
    </a>
  );
}

function CoverNoteKeyTerms({ policy }: { policy: NonNullable<TenureRow["covernote_policy"]> }) {
  const rawTowing = (policy.towing || "").trim();
  const showTowing =
    Boolean(rawTowing) &&
    !/^(not\s*included|not\s*covered|no\s*towing|none|no|tiada|nil|-)$/i.test(rawTowing);
  const terms = [
    policy.sum_insured ? `SI: RM ${policy.sum_insured}` : null,
    policy.windscreen ? `WS: RM ${policy.windscreen}` : null,
    showTowing ? `Tow: ${rawTowing}` : null,
  ].filter(Boolean);
  if (terms.length === 0) return null;
  return (
    <div className="text-[9.5px] text-neutral-500 font-medium truncate" title={terms.join(" · ")}>
      {terms.join(" · ")}
    </div>
  );
}

export function QuotesActivityCell({
  tenure,
  isCompact,
  search,
  onOpenWorkspace,
}: {
  tenure: TenureRow;
  isCompact: boolean;
  search: string;
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
}) {
  const headline = resolveQuoteHeadline(tenure);
  const chip = STATUS_CHIP[headline.tone];
  const quotes = tenure.sourced_quotes || [];
  const prevPolicy = !tenure.is_covernote_issued ? tenure.previous_covernote_policy : null;
  const awaitingQuotes = (headline.tone === "previous" || (headline.tone === "none" && Boolean(prevPolicy))) && quotes.length === 0;

  return (
    <div className={`space-y-1 min-w-0 ${isCompact ? "max-w-[170px]" : "max-w-[260px]"}`}>
      <div className="flex items-center gap-1 min-w-0">
        {headline.company ? (
          <span className="font-bold text-xs text-neutral-900 truncate" title={headline.company}>
            <HighlightText text={headline.company} query={search} />
          </span>
        ) : null}
        {headline.amount ? (
          <span className="ml-auto text-neutral-900 font-mono font-bold text-[11px] bg-neutral-100 px-1 rounded border border-neutral-200 shrink-0">
            RM {headline.amount}
          </span>
        ) : null}
      </div>

      <div className="flex items-center gap-1 min-w-0 flex-wrap">
        <span className={`inline-flex items-center px-1 rounded text-[9px] font-bold border shrink-0 ${chip.className}`}>
          {chip.label}
        </span>
        {headline.pdf ? <PdfLink pdf={headline.pdf} search={search} compact={isCompact} /> : null}
        {awaitingQuotes ? (
          <>
            <Link
              href={`/upload?tenure_id=${tenure.id}` as Route}
              target="_blank"
              className="text-[10px] font-bold text-neutral-700 hover:text-black hover:underline shrink-0"
            >
              + Add quotes
            </Link>
            <ComparisonLink tenureId={tenure.id} count={0} />
          </>
        ) : (
          <ComparisonLink tenureId={tenure.id} count={quotes.length} />
        )}
      </div>

      {quotes.length === 0 && !tenure.is_covernote_issued && prevPolicy && (
        <div className="flex items-center gap-1 min-w-0 flex-wrap text-[10px] text-neutral-600">
          <span className="truncate" title={`${prevPolicy.company}${prevPolicy.policy_number ? ` · ${prevPolicy.policy_number}` : ""}`}>
            Prev: <HighlightText text={prevPolicy.company} query={search} />
            {!isCompact && prevPolicy.policy_number ? ` (${prevPolicy.policy_number})` : ""}
          </span>
          {prevPolicy.uploaded_file_id ? (
            <PdfLink
              pdf={{
                fileId: prevPolicy.uploaded_file_id,
                label: prevPolicy.file_name || "Prev Policy PDF",
                title: "Open Previous Cover Note PDF in new tab",
              }}
              search={search}
              compact={isCompact}
            />
          ) : null}
        </div>
      )}

      {!isCompact && tenure.covernote_policy && (
        <CoverNoteKeyTerms policy={tenure.covernote_policy} />
      )}

      {!isCompact && quotes.length > 0 && (
        <div className="flex items-center gap-1 flex-wrap pt-0.5">
          {quotes.map((q) => {
            const wsUrl = `/sessions/${q.session_id}/review`;
            return (
              <Link
                key={q.session_id}
                href={wsUrl as Route}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  if (onOpenWorkspace) {
                    e.preventDefault();
                    onOpenWorkspace(wsUrl, tenure, true);
                  }
                }}
                className={`inline-flex items-center gap-1 px-1.5 rounded text-[10px] transition-colors border hover:border-neutral-900 ${
                  q.is_winner
                    ? "bg-amber-50 text-amber-900 border-amber-300 font-bold"
                    : "bg-white text-neutral-700 border-neutral-200 hover:bg-neutral-50 font-medium"
                }`}
                title={`Open ${q.company} quote workspace in new tab${q.total_payable ? ` · RM ${q.total_payable}` : ""}`}
              >
                {q.company}
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
