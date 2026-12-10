"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import { X, ShieldCheck, CloudArrowUp, ArrowCounterClockwise, ArrowSquareOut, Warning } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";

interface NcdEntitlementModalProps {
  isOpen: boolean;
  onClose: () => void;
  tenureId: string;
  ncdData?: {
    current?: number | null;
    previous?: number | null;
    next?: number | null;
    future?: number | null;
    source?: string | null;
    pdf_ncd?: number | null;
    conflict?: {
      has_conflict: boolean;
      values: number[];
      by_company?: Array<{ company: string; ncd: number; session_id?: string | null }>;
      message?: string;
    } | null;
    previous_tenure_id?: string | null;
    future_tenure_id?: string | null;
    current_period?: string;
    previous_period?: string;
    next_period?: string;
    future_period?: string;
  };
  editCurrentNcd?: string;
  setEditCurrentNcd?: (val: string) => void;
  editNextNcd: string;
  setEditNextNcd: (val: string) => void;
  pastingPolicyText?: string;
  setPastingPolicyText?: (val: string) => void;
  onSave: () => void;
  onResetToPdf?: () => Promise<void> | void;
  isSaving: boolean;
  onUploadPreviousPolicy?: (file: File) => Promise<void>;
  isUploadingPrevPolicy?: boolean;
}

export function NcdEntitlementModal({
  isOpen,
  onClose,
  tenureId,
  ncdData,
  editNextNcd,
  setEditNextNcd,
  onSave,
  onResetToPdf,
  isSaving,
  onUploadPreviousPolicy,
  isUploadingPrevPolicy = false,
}: NcdEntitlementModalProps) {
  if (!isOpen) return null;

  const formatNcdPct = (val: number | null | undefined): string =>
    val == null ? "—" : `${parseFloat(Number(val).toFixed(2))}%`;

  const prevNcdVal = ncdData?.previous ?? ncdData?.current;
  const futureNcdVal = ncdData?.future;
  const sourceLabel =
    ncdData?.source === "covernote"
      ? "From Cover Note PDF"
      : ncdData?.source === "manual"
        ? "Manual Override"
        : ncdData?.source === "quotation"
          ? "From Quotations"
          : "Not Detected";

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4 no-print animate-in fade-in duration-200">
      <div className="bg-white rounded-3xl shadow-2xl border border-neutral-200 max-w-lg w-full overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-[#e5e5ea] bg-[#f5f5f7]">
          <div>
            <h3 className="text-base font-bold text-[#1b1717] flex items-center gap-2">
              <ShieldCheck size={20} weight="fill" className="text-emerald-600" />
              NCD Entitlement (This Policy Year)
            </h3>
            <p className="text-xs text-[#6e6e73]">
              Changes apply strictly to this tenure only — previous and future years are isolated.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-xl border border-neutral-300 hover:bg-neutral-200 text-neutral-600 transition-colors cursor-pointer"
          >
            <X size={18} weight="bold" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          {/* Previous Year Policy NCD (Read-Only Reference) */}
          <div className="rounded-xl border border-[#e5e5ea] bg-[#f5f5f7]/80 p-3 flex items-center justify-between gap-3">
            <div className="min-w-0">
              <span className="text-[10px] font-bold uppercase tracking-wider text-[#6e6e73] block">
                Previous Policy Year (Read-Only)
              </span>
              <span className="text-xs font-mono text-[#6e6e73] block">
                {(ncdData?.previous_period || ncdData?.current_period)
                  ? `Period: ${ncdData.previous_period || ncdData.current_period}`
                  : "No prior policy period"}
              </span>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span className="font-mono text-sm font-black text-[#1b1717] px-2.5 py-1 rounded-lg bg-white border border-[#e5e5ea]">
                {formatNcdPct(prevNcdVal)}
              </span>
              {ncdData?.previous_tenure_id && (
                <Link
                  href={`/comparison?tenure_id=${ncdData.previous_tenure_id}` as Route}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:underline"
                  title="Open previous year's comparison to edit that year's NCD directly"
                >
                  <span>Open</span>
                  <ArrowSquareOut size={11} weight="bold" />
                </Link>
              )}
            </div>
          </div>

          {/* Current Policy Year NCD (Editable — defaults to Cover Note / Quotation PDF value) */}
          <div>
            <div className="flex justify-between items-baseline mb-1.5 gap-2">
              <label className="text-xs font-bold text-[#1b1717]">
                Current Policy NCD (%)
              </label>
              <div className="flex items-center gap-1.5">
                <span className="text-[10.5px] font-semibold px-2 py-0.5 rounded bg-neutral-100 text-[#454545] border border-[#e5e5ea]">
                  {sourceLabel}
                </span>
                <span className="text-[11px] font-mono text-[#6e6e73]">
                  {ncdData?.next_period ? ncdData.next_period : ""}
                </span>
              </div>
            </div>
            <div className="flex items-center gap-2 mb-1.5">
              <input
                type="number"
                step="any"
                min="0"
                max="100"
                value={editNextNcd}
                onChange={(e) => setEditNextNcd(e.target.value)}
                placeholder="e.g. 12.56"
                className="w-28 h-9 px-3 rounded-lg border border-neutral-300 font-mono text-sm font-bold text-center focus:border-[#1b1717] outline-none"
              />
              <span className="text-sm font-bold text-neutral-500">%</span>
              <div className="flex-1 flex gap-1 flex-wrap">
                {[0, 15, 20, 25, 30, 38.33, 45, 55].map((val) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => setEditNextNcd(String(val))}
                    className={`px-2 py-1 rounded text-xs font-mono font-bold transition-all cursor-pointer ${
                      parseFloat(editNextNcd) === val
                        ? "bg-emerald-700 text-white"
                        : "bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200"
                    }`}
                  >
                    {val}%
                  </button>
                ))}
              </div>
            </div>
            <p className="text-[10.5px] text-[#6e6e73] mb-1">
              Follows uploaded quotations / Cover Note automatically unless you enter any custom percentage (0–100%, e.g. 12.56%).
            </p>

            {ncdData?.source === "manual" && ncdData?.pdf_ncd != null && onResetToPdf && (
              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px] text-amber-800">
                  Manually overridden (PDF extracted{" "}
                  <strong>{formatNcdPct(ncdData.pdf_ncd)}</strong>)
                </span>
                <button
                  type="button"
                  disabled={isSaving}
                  onClick={onResetToPdf}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#1b1717] bg-neutral-100 hover:bg-neutral-200 border border-neutral-300 px-2.5 py-1 rounded-lg cursor-pointer disabled:opacity-50"
                >
                  <ArrowCounterClockwise size={12} weight="bold" />
                  <span>Reset to PDF</span>
                </button>
              </div>
            )}
          </div>

          {/* Next / Future Renewal Year NCD (Read-Only Reference) */}
          <div className="rounded-xl border border-[#e5e5ea] bg-[#f5f5f7]/80 p-3 flex items-center justify-between gap-3">
            <div className="min-w-0">
              <span className="text-[10px] font-bold uppercase tracking-wider text-[#6e6e73] block">
                Next Policy Year (Read-Only)
              </span>
              <span className="text-xs font-mono text-[#6e6e73] block">
                {ncdData?.future_period
                  ? `Period: ${ncdData.future_period}`
                  : "Not set yet — awaits quotation"}
              </span>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span className="font-mono text-sm font-black text-[#1b1717] px-2.5 py-1 rounded-lg bg-white border border-[#e5e5ea]">
                {formatNcdPct(futureNcdVal)}
              </span>
              {ncdData?.future_tenure_id && (
                <Link
                  href={`/comparison?tenure_id=${ncdData.future_tenure_id}` as Route}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:underline"
                  title="Open next year's comparison to edit that year's NCD directly"
                >
                  <span>Open</span>
                  <ArrowSquareOut size={11} weight="bold" />
                </Link>
              )}
            </div>
          </div>

          {ncdData?.conflict?.has_conflict && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 flex items-start gap-2">
              <Warning size={15} weight="fill" className="text-amber-600 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <p className="font-bold">Uploaded quotations disagree on NCD</p>
                {ncdData.conflict.by_company && ncdData.conflict.by_company.length > 0 && (
                  <p className="text-[11px] font-mono">
                    {ncdData.conflict.by_company.map((item) => `${item.company}: ${item.ncd}%`).join(" · ")}
                  </p>
                )}
              </div>
            </div>
          )}

          {/* Upload Previous Policy PDF */}
          <div className="rounded-xl border border-dashed border-neutral-300 p-3 bg-neutral-50 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold text-neutral-700 block">
                Upload Previous Policy (PNG / PDF) for Comparison
              </span>
              {onUploadPreviousPolicy && (
                <label className="inline-flex items-center gap-1 text-[10px] font-semibold text-neutral-700 bg-white border border-neutral-300 hover:bg-neutral-100 px-2 py-0.5 rounded cursor-pointer transition-colors shadow-2xs shrink-0">
                  <CloudArrowUp size={12} weight="bold" />
                  <span>{isUploadingPrevPolicy ? "Extracting..." : "Choose File"}</span>
                  <input
                    type="file"
                    accept="image/*,application/pdf"
                    disabled={isUploadingPrevPolicy}
                    className="hidden"
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (file) {
                        await onUploadPreviousPolicy(file);
                        onClose();
                      }
                    }}
                  />
                </label>
              )}
            </div>
            <div className="flex items-center justify-between text-[10px] text-neutral-500">
              <span>Uploading a previous policy updates only the previous year&apos;s card.</span>
              <Link
                href={`/upload?mode=comparison&tenure_id=${tenureId}` as Route}
                className="text-blue-600 hover:underline font-semibold flex items-center gap-1 shrink-0"
                target="_blank"
              >
                <span>Full Intake Upload ↗</span>
              </Link>
            </div>
          </div>
        </div>

        <div className="px-6 py-3 border-t border-[#e5e5ea] bg-[#f5f5f7] flex items-center justify-end gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={onClose}
            disabled={isSaving}
          >
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={onSave}
            loading={isSaving}
            className="bg-[#1b1717] hover:bg-black text-white font-bold"
          >
            Save This Policy NCD
          </Button>
        </div>
      </div>
    </div>
  );
}
