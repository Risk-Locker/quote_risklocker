"use client";

import React, { useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowsClockwise,
  ArrowSquareOut,
  FilePdf,
  Sparkle,
  Trash,
  Warning,
} from "@phosphor-icons/react";
import { fileUrl } from "@/lib/api";
import { Button } from "@/components/ui/button";
import type { RefComparisonEntry } from "../types";

export interface RefQuotationsSectionProps {
  refEntries: RefComparisonEntry[];
  isReadOnly?: boolean;
  busySessionId?: string | null;
  onConvertToQuote: (sessionId: string) => Promise<void>;
  onDeleteRef: (sessionId: string) => Promise<void>;
  onRedetectRef?: (sessionId: string) => Promise<void>;
  onOpenWorkspace?: (url: string, sessionId: string) => void;
}

function fmtRm(val: number | null | undefined): string {
  const num = Number(val || 0);
  return `RM ${num.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function RefQuotationsSection({
  refEntries,
  isReadOnly = false,
  busySessionId = null,
  onConvertToQuote,
  onDeleteRef,
  onRedetectRef,
  onOpenWorkspace,
}: RefQuotationsSectionProps) {
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  if (!refEntries || refEntries.length === 0) {
    return null;
  }

  return (
    <div className="mt-4 rounded-2xl border border-amber-200/80 bg-amber-50/35 p-3.5 space-y-3 no-print print:hidden">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-md bg-amber-100 border border-amber-300 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-950">
            Referred Cases (Ref) · {refEntries.length}
          </span>
          <span className="text-[11px] text-[#6e6e73]">
            Pricing-only reference uploads. Hydrates customer &amp; vehicle specs from this ledger without modifying it.
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {refEntries.map((entry) => {
          const isBusy = busySessionId === entry.session_id;
          const wsUrl = `/sessions/${entry.session_id}/review`;
          const isConfirmingDelete = confirmDeleteId === entry.session_id;

          return (
            <div
              key={entry.session_id}
              className="rounded-xl border border-[#e5e5ea] bg-white p-3 shadow-2xs flex flex-col justify-between gap-2.5"
            >
              <div className="space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-xs font-bold text-[#1b1717] truncate">
                        {entry.company_name}
                      </span>
                      <span className="rounded bg-amber-100 text-amber-900 border border-amber-200 px-1.5 py-0.5 text-[9px] font-bold uppercase">
                        REF
                      </span>
                      {entry.converted_from_image && (
                        <span className="rounded bg-neutral-100 text-neutral-700 border border-neutral-200 px-1.5 py-0.5 text-[9px] font-semibold">
                          Image→PDF
                        </span>
                      )}
                    </div>
                    {entry.original_filename && (
                      <p className="text-[10px] font-mono text-[#6e6e73] truncate mt-0.5" title={entry.original_filename}>
                        {entry.original_filename}
                      </p>
                    )}
                  </div>
                  {entry.uploaded_file_id && (
                    <a
                      href={fileUrl(`/uploaded-files/${entry.uploaded_file_id}/content`)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 hover:bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700 shrink-0"
                      title="Open source file in new tab"
                    >
                      <FilePdf size={11} weight="fill" />
                      <span>PDF</span>
                    </a>
                  )}
                </div>

                {entry.full_quote_hint && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 px-2 py-1 text-[10px] text-amber-950 flex items-center gap-1.5">
                    <Warning size={12} weight="bold" className="shrink-0 text-amber-700" />
                    <span>Full quotation details detected — you can convert this to a normal quote column.</span>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] pt-1 border-t border-neutral-100">
                  <div>
                    <span className="text-[10px] text-[#6e6e73] block">Sum Insured</span>
                    <span className="font-mono font-bold text-[#1b1717]">
                      {entry.sum_insured > 0 ? fmtRm(entry.sum_insured) : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-[#6e6e73] block">Motor Premium</span>
                    <span className="font-mono font-bold text-[#1b1717]">
                      {entry.motor_premium > 0 ? fmtRm(entry.motor_premium) : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-[#6e6e73] block">Total Payable</span>
                    <span className="font-mono font-semibold text-emerald-800">
                      {entry.total_payable > 0 ? fmtRm(entry.total_payable) : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-[#6e6e73] block">
                      {entry.compulsory_excess > 0 && entry.excess === 0 ? "Compulsory Excess" : "Excess"}
                    </span>
                    <span className="font-mono text-[#1b1717]">
                      {entry.excess > 0
                        ? fmtRm(entry.excess)
                        : entry.compulsory_excess > 0
                          ? fmtRm(entry.compulsory_excess)
                          : "RM 0.00"}
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1.5 flex-wrap pt-2 border-t border-neutral-100">
                <Link
                  href={wsUrl as Route}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => {
                    if (onOpenWorkspace) {
                      e.preventDefault();
                      onOpenWorkspace(wsUrl, entry.session_id);
                    }
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-[#1b1717] hover:bg-black text-white px-2.5 py-1 text-[10px] font-bold transition-colors"
                  title="Open standalone Quotation Workspace with ledger details auto-filled"
                >
                  <span>Open Quotation</span>
                  <ArrowSquareOut size={11} weight="bold" />
                </Link>

                {!isReadOnly && (
                  <>
                    {onRedetectRef && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={isBusy}
                        onClick={() => void onRedetectRef(entry.session_id)}
                        icon={<ArrowsClockwise size={11} weight="bold" className={isBusy ? "animate-spin" : ""} />}
                        className="h-6 px-2 text-[10px]"
                        title="Re-detect pricing figures from this Ref file"
                      >
                        Re-detect
                      </Button>
                    )}

                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isBusy}
                      onClick={() => void onConvertToQuote(entry.session_id)}
                      icon={<Sparkle size={11} weight="bold" />}
                      className="h-6 px-2 text-[10px]"
                      title="Move this Ref quote into the main underwriter comparison columns"
                    >
                      Move to Comparison
                    </Button>

                    {isConfirmingDelete ? (
                      <div className="inline-flex items-center gap-1 ml-auto">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={async () => {
                            await onDeleteRef(entry.session_id);
                            setConfirmDeleteId(null);
                          }}
                          className="rounded bg-rose-600 hover:bg-rose-700 text-white px-2 py-0.5 text-[10px] font-bold cursor-pointer"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded border border-neutral-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-neutral-600 cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => setConfirmDeleteId(entry.session_id)}
                        className="ml-auto inline-flex items-center justify-center rounded-md p-1 text-neutral-400 hover:text-rose-600 hover:bg-rose-50 transition-colors cursor-pointer"
                        title="Remove this Ref upload"
                        aria-label="Remove Ref upload"
                      >
                        <Trash size={12} weight="bold" />
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
