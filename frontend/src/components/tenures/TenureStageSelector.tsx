"use client";

import React from "react";
import { CheckCircle, XCircle, Check, UploadSimple } from "@phosphor-icons/react";
import { useToast } from "@/components/ui/toast";
import type { TenureRow } from "./types";
import { formatDateTimeSafe } from "./types";

export interface TenureStageSelectorProps {
  tenure: TenureRow;
  compact?: boolean;
  isOverdue?: boolean;
  onPatchField: (tenureId: string, updates: Partial<TenureRow>) => Promise<void>;
  onOpenCovernoteUpload: (tenure: TenureRow) => void;
  onOpenHitModal: (tenure: TenureRow) => void;
  onOpenRevertHitModal: (tenure: TenureRow) => void;
  onOpenMissModal: (tenure: TenureRow) => void;
}

export function TenureStageSelector({
  tenure: t,
  compact = false,
  isOverdue = false,
  onPatchField,
  onOpenCovernoteUpload,
  onOpenHitModal,
  onOpenRevertHitModal,
  onOpenMissModal,
}: TenureStageSelectorProps) {
  const { toast } = useToast();
  const isHit = t.stage === "Close - Win";
  const isMiss = t.stage === "Close - Lose";
  const canHit = t.stage === "Issue Policy";
  const daysBadge = (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-bold font-mono shrink-0 ${
        isOverdue
          ? "bg-rose-100 text-rose-800 border border-rose-200"
          : "bg-neutral-100 text-neutral-700"
      }`}
      title={`Days in stage: ${t.days_in_stage || 0}`}
    >
      {t.days_in_stage || 0}d
    </span>
  );

  const linearStages = [
    { id: "Quotations", label: "Quotations", shortLabel: "Quotes" },
    { id: "Checked", label: "Checked", shortLabel: "Checked" },
    { id: "Material to Client", label: "Material to Client", shortLabel: "Sent" },
    { id: "Issue Policy", label: "Issue Policy", shortLabel: "Policy" },
  ];

  const currentIdx = linearStages.findIndex((s) => s.id === t.stage);

  const getStageTimestamp = (stId: string) => {
    if (stId === "Checked" && t.checked_at) {
      return t.checked_at;
    }
    return t.stage_history?.[stId] || (t.stage === stId ? t.stage_updated_at : null);
  };

  const getStageTooltip = (stId: string, label: string) => {
    const ts = getStageTimestamp(stId);
    if (stId === "Checked") {
      if (ts) {
        const lines = [label];
        if (t.checked_by_name) lines.push(`Checked by: ${t.checked_by_name}`);
        if (t.checked_company_name) lines.push(`Quotation: ${t.checked_company_name}`);
        lines.push(`Checked at: ${formatDateTimeSafe(ts)}`);
        return lines.join("\n");
      }
      return `${label}\nStatus: Not checked yet`;
    }
    if (ts) {
      return `${label}\nUpdated: ${formatDateTimeSafe(ts)}`;
    }
    return `${label}\nStatus: Not reached yet`;
  };

  if (isHit) {
    const hitTs = t.stage_history?.["Close - Win"] || t.stage_updated_at;
    return (
      <div className="flex items-center gap-1.5">
        <span
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-100 text-emerald-900 border border-emerald-300 text-[11px] font-bold shadow-2xs cursor-help"
          title={`✓ HIT (Won)\nUpdated: ${formatDateTimeSafe(hitTs)}`}
        >
          <CheckCircle size={13} weight="fill" className="text-emerald-700" />
          <span>✓ HIT (Won)</span>
        </span>
        <button
          type="button"
          onClick={() => onOpenRevertHitModal(t)}
          className="text-[10px] text-neutral-400 hover:text-neutral-700 underline cursor-pointer"
          title="Reset Hit status or check/replace Cover Note"
        >
          Revert
        </button>
        {daysBadge}
      </div>
    );
  }

  if (isMiss) {
    const missTs = t.stage_history?.["Close - Lose"] || t.stage_updated_at;
    return (
      <div className="flex items-center gap-1.5">
        <span
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-rose-100 text-rose-900 border border-rose-300 text-[11px] font-bold shadow-2xs cursor-help"
          title={`✕ MISS (Lost)\nUpdated: ${formatDateTimeSafe(missTs)}`}
        >
          <XCircle size={13} weight="fill" className="text-rose-700" />
          <span>✕ MISS (Lost)</span>
        </span>
        <button
          type="button"
          onClick={() => onPatchField(t.id, { stage: "Quotations", status: "draft" })}
          className="text-[10px] text-neutral-400 hover:text-neutral-700 underline cursor-pointer"
          title="Reopen quote"
        >
          Reopen
        </button>
        {daysBadge}
      </div>
    );
  }

  const snakePassed = currentIdx > 1;
  const snakeBorderColor = snakePassed ? "border-emerald-400" : "border-neutral-300";
  const snakeArrowColor = snakePassed ? "text-emerald-500" : "text-neutral-400";

  const renderStageButton = (st: (typeof linearStages)[number], idx: number) => {
    const isActive = t.stage === st.id;
    const isCompleted = currentIdx > idx;
    const tooltipText = getStageTooltip(st.id, st.label);

    return (
      <button
        key={st.id}
        type="button"
        onClick={() => {
          if (st.id === "Issue Policy") {
            const hasCn = Boolean(t.covernote_policy || t.is_covernote_issued);
            if (!hasCn) {
              onOpenCovernoteUpload(t);
              return;
            }
            onPatchField(t.id, { stage: "Issue Policy" });
          } else {
            const isPolicyIssued = Boolean(
              t.covernote_policy ||
                t.is_covernote_issued ||
                t.stage === "Issue Policy" ||
                t.stage === "Close - Win" ||
                t.status === "hit"
            );
            if (
              isPolicyIssued &&
              (st.id === "Quotations" || st.id === "Checked" || st.id === "Material to Client")
            ) {
              toast(
                `Policy pipeline is locked for ${t.vehicle_no || "this vehicle"} because an official Cover Note was issued. Unlink the Cover Note in Comparison first.`,
                "warning"
              );
              return;
            }
            onPatchField(t.id, { stage: st.id });
          }
        }}
        className={`${compact ? "px-1.5 py-0.5" : "px-2 py-0.5"} rounded transition-all cursor-pointer flex items-center gap-1 ${
          isActive
            ? st.id === "Checked"
              ? "bg-teal-50 text-teal-900 shadow-2xs font-bold border border-teal-300"
              : "bg-white text-neutral-900 shadow-2xs font-bold border border-neutral-300/80"
            : isCompleted
            ? "text-emerald-700 hover:text-emerald-900 font-medium"
            : "text-neutral-400 hover:text-neutral-700"
        }`}
        title={
          st.id === "Issue Policy" && !Boolean(t.covernote_policy || t.is_covernote_issued)
            ? "Official Cover Note PDF required to reach Issue Policy stage. Click to upload."
            : Boolean(t.covernote_policy || t.is_covernote_issued) &&
              (st.id === "Quotations" || st.id === "Checked" || st.id === "Material to Client")
            ? "Cover Note is active. Unlink Cover Note in Marketing Comparison first to revert stage."
            : tooltipText
        }
      >
        {(isCompleted || (isActive && st.id === "Checked")) && (
          <Check
            size={10}
            weight="bold"
            className={isActive && st.id === "Checked" ? "text-teal-700 shrink-0" : "text-emerald-600 shrink-0"}
          />
        )}
        <span>{compact ? st.shortLabel : st.label}</span>
        {st.id === "Issue Policy" && !Boolean(t.covernote_policy || t.is_covernote_issued) && (
          <UploadSimple size={10} className="text-amber-600 shrink-0" />
        )}
      </button>
    );
  };

  return (
    <div className="inline-flex flex-col items-start gap-1.5">
      {/* 2-Row Snake Stage Progress Bar */}
      <div className="inline-flex flex-col items-start bg-neutral-100/90 py-1 px-1.5 rounded border border-neutral-200 text-[10px] font-semibold">
        {/* Row 1: Quotations -> Checked + snake drop line */}
        <div className="relative inline-flex items-center pl-3 pr-2 pb-[7px]">
          {renderStageButton(linearStages[0], 0)}
          <span className="text-neutral-300 px-0.5 select-none font-bold">→</span>
          {renderStageButton(linearStages[1], 1)}

          <span
            aria-hidden="true"
            className={`pointer-events-none absolute right-0 top-[calc((100%-7px)/2)] bottom-0 w-2 border-t-[1.5px] border-r-[1.5px] border-b-[1.5px] rounded-tr-[4px] rounded-br-[4px] ${snakeBorderColor}`}
          />
          <span
            aria-hidden="true"
            className={`pointer-events-none absolute left-[5px] right-[4px] bottom-0 border-b-[1.5px] ${snakeBorderColor}`}
          />
        </div>

        {/* Row 2: Snake return arrow -> Material to Client -> Issue Policy */}
        <div className="relative inline-flex items-center pl-3 pt-[1px]">
          <span
            aria-hidden="true"
            className={`pointer-events-none absolute left-[2px] -top-[1.5px] h-[calc(50%+1.5px)] w-[7px] border-t-[1.5px] border-l-[1.5px] border-b-[1.5px] rounded-tl-[4px] rounded-bl-[4px] ${snakeBorderColor}`}
          />
          <svg
            aria-hidden="true"
            width="5"
            height="7"
            viewBox="0 0 5 7"
            className={`pointer-events-none absolute left-[7px] top-[calc(50%-0.5px)] -translate-y-1/2 ${snakeArrowColor}`}
          >
            <path d="M0 0.5L4.5 3.5L0 6.5Z" fill="currentColor" />
          </svg>
          {renderStageButton(linearStages[2], 2)}
          <span className="text-neutral-300 px-0.5 select-none font-bold">→</span>
          {renderStageButton(linearStages[3], 3)}
        </div>
      </div>

      {/* Row 3: HIT & MISS Buttons */}
      <div className="flex items-center gap-1.5">
        {/* HIT Button: Only clickable if Policy is Issued */}
        {canHit ? (
          <button
            type="button"
            onClick={() => onOpenHitModal(t)}
            className="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-[10px] shadow-2xs cursor-pointer transition-colors flex items-center gap-1"
            title="Policy is issued! Click to review policy details and mark as HIT (won)"
          >
            <CheckCircle size={11} weight="bold" />
            <span>Hit</span>
          </button>
        ) : (
          <button
            type="button"
            disabled
            className="px-2 py-1 rounded bg-neutral-100 text-neutral-400 border border-neutral-200 text-[10px] font-medium cursor-not-allowed opacity-60 flex items-center gap-1"
            title="Policy must be in 'Issue Policy' stage before marking as Hit"
          >
            <svg className="w-2.5 h-2.5 text-neutral-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
              <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
            </svg>
            <span>Hit</span>
          </button>
        )}

        {/* MISS Button: Always accessible anytime */}
        <button
          type="button"
          onClick={() => onOpenMissModal(t)}
          className="px-2 py-1 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 hover:text-rose-900 border border-rose-200 hover:border-rose-300 font-bold text-[10px] cursor-pointer transition-colors flex items-center gap-0.5"
          title="Deal lost / Miss (choose to keep client or drop)"
        >
          <XCircle size={11} weight="bold" />
          <span>Miss</span>
        </button>
        {daysBadge}
      </div>
    </div>
  );
}
