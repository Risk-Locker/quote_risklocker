"use client";

import React from "react";
import { ArrowRight, Check, CheckCircle, UploadSimple, XCircle } from "@phosphor-icons/react";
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

const NODES = [
  { id: "Quotations", short: "Upload", full: "Upload Quotations" },
  { id: "Checked", short: "Check", full: "Quotation Checked" },
  { id: "Material to Client", short: "Material", full: "Material to Client" },
  { id: "Issue Policy", short: "Policy", full: "Issue Policy (Auto-HIT)" },
] as const;

export function TenureStageSelector({
  tenure: t,
  compact = false,
  isOverdue = false,
  onPatchField,
  onOpenCovernoteUpload,
  onOpenRevertHitModal,
  onOpenMissModal,
}: TenureStageSelectorProps) {
  const { toast } = useToast();
  const isHit = t.stage === "Close - Win" || t.status === "hit";
  const isMiss = t.stage === "Close - Lose" || t.status === "miss";
  const hasCn = Boolean(t.covernote_policy || t.is_covernote_issued);
  const quoteCount = t.sourced_quotes?.length ?? 0;

  const daysBadge = (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 rounded-[var(--rl-radius-sm)] text-[10px] font-bold font-mono shrink-0 ${
        isOverdue
          ? "bg-rose-100 text-rose-800 border border-rose-200"
          : "bg-[#f2f2f7] text-neutral-700 border border-[#e5e5ea]"
      }`}
      title={`Days in stage: ${t.days_in_stage || 0}`}
    >
      {t.days_in_stage || 0}d
    </span>
  );

  const getStageTimestamp = (stId: string) => {
    if (stId === "Checked" && t.checked_at) return t.checked_at;
    return t.stage_history?.[stId] || (t.stage === stId ? t.stage_updated_at : null);
  };

  const getNodeTooltip = (stId: string, fullLabel: string) => {
    const ts = getStageTimestamp(stId);
    if (stId === "Checked") {
      if (ts) {
        const lines = [fullLabel];
        if (t.checked_by_name) lines.push(`Checked by: ${t.checked_by_name}`);
        if (t.checked_company_name) lines.push(`Quotation: ${t.checked_company_name}`);
        lines.push(`Updated: ${formatDateTimeSafe(ts)}`);
        return lines.join("\n");
      }
      return `${fullLabel}\nNot checked yet`;
    }
    if (stId === "Issue Policy") {
      const hitTs = t.stage_history?.["Close - Win"] || ts;
      if (hitTs) return `${fullLabel}\nIssued / HIT: ${formatDateTimeSafe(hitTs)}`;
      return hasCn
        ? `${fullLabel}\nClick to mark Issued & HIT`
        : `${fullLabel}\nUpload Cover Note PDF to issue policy (auto-HIT)`;
    }
    if (stId === "Quotations") {
      if (quoteCount > 0) {
        const lines = [
          fullLabel,
          `${quoteCount} quotation${quoteCount === 1 ? "" : "s"} uploaded`,
        ];
        if (ts) lines.push(`Updated: ${formatDateTimeSafe(ts)}`);
        return lines.join("\n");
      }
      return `${fullLabel}\nNo quotations uploaded yet`;
    }
    if (ts) return `${fullLabel}\nUpdated: ${formatDateTimeSafe(ts)}`;
    return `${fullLabel}\nNot reached yet`;
  };

  // Determine active index & explicit node completion on the 4-node string
  const activeIdx = isHit
    ? 3
    : NODES.findIndex((n) => n.id === t.stage);
  const uploadDone = isHit || quoteCount > 0 || activeIdx > 0;
  const checkDone = isHit || activeIdx > 1;
  const materialDone = isHit || activeIdx > 2;
  const policyDone = isHit;
  const doneByIdx = [uploadDone, checkDone, materialDone, policyDone];
  // Once >=1 quote PDF exists at Quotations, highlight Check as the active next milestone
  const currentIdx =
    isHit || isMiss
      ? -1
      : quoteCount > 0 && activeIdx <= 0
        ? 1
        : activeIdx;

  const handleNodeClick = (nodeId: (typeof NODES)[number]["id"]) => {
    if (isHit && nodeId !== "Issue Policy") {
      onOpenRevertHitModal(t);
      return;
    }
    if (nodeId === "Issue Policy") {
      if (!hasCn) {
        onOpenCovernoteUpload(t);
        return;
      }
      void onPatchField(t.id, { stage: "Issue Policy" });
      return;
    }
    if (hasCn && (nodeId === "Quotations" || nodeId === "Checked" || nodeId === "Material to Client")) {
      toast(
        `Policy pipeline is locked for ${t.vehicle_no || "this vehicle"} because an official Cover Note was issued. Unlink it in Comparison first.`,
        "warning",
      );
      return;
    }
    void onPatchField(t.id, { stage: nodeId, ...(isMiss ? { status: "draft" } : {}) });
  };

  // Concept 1 Connected 4-Node String (preserved across all states so timestamps stay inspectable)
  const milestoneString = (
    <div className="flex items-center w-full gap-0.5">
      {NODES.map((node, idx) => {
        const completed = isHit ? true : doneByIdx[idx];
        const current = currentIdx === idx;
        const segmentDone = isHit ? true : doneByIdx[idx];

        return (
          <React.Fragment key={node.id}>
            <button
              type="button"
              onClick={() => handleNodeClick(node.id)}
              title={getNodeTooltip(node.id, node.full)}
              className={`group inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-[9.5px] font-semibold transition-colors cursor-pointer shrink-0 ${
                current
                  ? "bg-[#1b1717] text-white font-bold shadow-2xs"
                  : completed
                    ? "bg-emerald-50 text-emerald-800 border border-emerald-200 hover:bg-emerald-100"
                    : "text-neutral-500 hover:bg-neutral-100 hover:text-neutral-800"
              }`}
            >
              {completed && !current ? (
                <Check size={9} weight="bold" className="text-emerald-600 shrink-0" />
              ) : (
                <span
                  className={`inline-block size-1.5 rounded-full shrink-0 ${
                    current
                      ? "bg-white"
                      : "bg-neutral-300 group-hover:bg-neutral-500"
                  }`}
                />
              )}
              <span>
                {node.id === "Quotations" && quoteCount > 0
                  ? `${node.short} (${quoteCount})`
                  : node.short}
              </span>
            </button>
            {idx < NODES.length - 1 && (
              <div
                aria-hidden="true"
                className={`h-[1.5px] flex-1 min-w-[6px] ${
                  segmentDone ? "bg-emerald-400" : "bg-neutral-200"
                }`}
              />
            )}
          </React.Fragment>
        );
      })}
    </div>
  );

  // Prominent Center Status Box
  let centerTitle = "Awaiting Upload";
  let centerSub = "Upload insurer PDFs to begin";
  let boxClass = "border-[#e5e5ea] bg-[#fafafa] text-[#1b1717]";

  if (isHit) {
    centerTitle = "Policy Issued · HIT";
    centerSub = t.covernote_policy?.company || t.winning_company_name || "Won & Bound";
    boxClass = "border-emerald-200 bg-emerald-50/75 text-emerald-950";
  } else if (isMiss) {
    centerTitle = "Deal Missed";
    centerSub = t.miss_reason || "Marked lost";
    boxClass = "border-rose-200 bg-rose-50/75 text-rose-950";
  } else if (t.stage === "Issue Policy") {
    centerTitle = "Policy Issue Pending";
    centerSub = hasCn ? "Confirm Cover Note → HIT" : "Upload Cover Note PDF";
    boxClass = "border-amber-200 bg-amber-50/75 text-amber-950";
  } else if (t.stage === "Material to Client") {
    centerTitle = "Material Sent → Policy Pending";
    centerSub = "Awaiting client confirmation / Cover Note";
    boxClass = "border-indigo-200 bg-indigo-50/75 text-indigo-950";
  } else if (t.stage === "Checked") {
    centerTitle = "Quotation Checked";
    centerSub = "Ready to send Material to Client";
    boxClass = "border-teal-200 bg-teal-50/75 text-teal-950";
  } else if (quoteCount > 0) {
    centerTitle = "Awaiting Quotation Check";
    centerSub = `${quoteCount} quote${quoteCount === 1 ? "" : "s"} uploaded`;
    boxClass = "border-amber-200 bg-amber-50/65 text-amber-950";
  }

  // Primary next-step action
  let nextActionLabel: string | null = null;
  let onNextAction: (() => void) | null = null;
  if (!isHit && !isMiss) {
    if (t.stage === "Quotations" || !t.stage) {
      nextActionLabel = "Mark Checked";
      onNextAction = () => handleNodeClick("Checked");
    } else if (t.stage === "Checked") {
      nextActionLabel = "Material Sent";
      onNextAction = () => handleNodeClick("Material to Client");
    } else if (t.stage === "Material to Client" || t.stage === "Issue Policy") {
      nextActionLabel = "Issue Policy";
      onNextAction = () => handleNodeClick("Issue Policy");
    }
  }

  return (
    <div className={`flex flex-col gap-1.5 ${compact ? "min-w-[196px]" : "min-w-[224px]"}`}>
      {milestoneString}

      {/* Center Status Box */}
      <div
        className={`flex items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border px-2.5 ${
          compact ? "py-1" : "py-1.5"
        } ${boxClass}`}
      >
        <div className="min-w-0">
          <div className={`font-bold leading-tight truncate ${compact ? "text-[11px]" : "text-[11.5px]"}`}>
            {centerTitle}
          </div>
          {!compact && (
            <div className="text-[10px] opacity-75 truncate mt-0.5">
              {centerSub}
            </div>
          )}
        </div>
        {isHit ? (
          <CheckCircle size={15} weight="fill" className="text-emerald-600 shrink-0" />
        ) : isMiss ? (
          <XCircle size={15} weight="fill" className="text-rose-600 shrink-0" />
        ) : null}
      </div>

      {/* Action Footer Row */}
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex items-center gap-1">
          {isHit ? (
            <button
              type="button"
              onClick={() => onOpenRevertHitModal(t)}
              className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-0.5 text-[10px] font-semibold text-neutral-600 hover:border-neutral-800 hover:text-neutral-900 cursor-pointer"
              title="Reset Hit status or replace Cover Note"
            >
              Revert
            </button>
          ) : isMiss ? (
            <button
              type="button"
              onClick={() => void onPatchField(t.id, { stage: "Quotations", status: "draft" })}
              className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-0.5 text-[10px] font-semibold text-neutral-700 hover:border-neutral-800 hover:text-neutral-900 cursor-pointer"
              title="Reopen deal back to active pipeline"
            >
              Reopen
            </button>
          ) : (
            <>
              {nextActionLabel && onNextAction && (
                <button
                  type="button"
                  onClick={onNextAction}
                  className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[#1b1717] hover:bg-black text-white px-2 py-0.5 text-[10px] font-bold transition-colors cursor-pointer"
                >
                  {t.stage === "Material to Client" && !hasCn ? (
                    <UploadSimple size={10} weight="bold" />
                  ) : (
                    <ArrowRight size={10} weight="bold" />
                  )}
                  <span>{nextActionLabel}</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => onOpenMissModal(t)}
                className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 px-1.5 py-0.5 text-[10px] font-semibold cursor-pointer"
                title="Mark deal missed / lost"
              >
                <XCircle size={10} weight="bold" />
                <span>Miss</span>
              </button>
            </>
          )}
        </div>

        {daysBadge}
      </div>
    </div>
  );
}
