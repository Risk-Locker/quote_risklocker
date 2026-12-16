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
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
}

const NODES = [
  { id: "Quotations", short: "Upload", full: "Upload Quotations" },
  { id: "Checked", short: "Check", full: "Quotation Checked" },
  { id: "Material to Client", short: "Material", full: "Material to Client" },
  { id: "Follow Up", short: "Follow Up", full: "Follow Up with Client / Client Approved" },
  { id: "Issue Policy", short: "Policy", full: "Issue Policy (Auto-HIT)" },
] as const;

const STAGE_ORDER_INDEX: Record<string, number> = {
  Quotations: 0,
  Checked: 1,
  "Material to Client": 2,
  "Follow Up": 3,
  "Client Approved": 4,
  "Issue Policy": 5,
  "Close - Win": 6,
};

export function TenureStageSelector({
  tenure: t,
  compact = false,
  isOverdue = false,
  onPatchField,
  onOpenCovernoteUpload,
  onOpenRevertHitModal,
  onOpenMissModal,
  onOpenWorkspace,
}: TenureStageSelectorProps) {
  const { toast } = useToast();
  const isHit = t.stage === "Close - Win" || t.status === "hit";
  const isMiss = t.stage === "Close - Lose" || t.status === "miss";
  const hasCn = Boolean(t.covernote_session_id || t.covernote_policy || t.is_covernote_issued);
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
      if (isHit && hitTs) return `${fullLabel}\nIssued / HIT: ${formatDateTimeSafe(hitTs)}`;
      return hasCn
        ? `${fullLabel}\nCover Note attached — click to confirm Policy Issued · HIT`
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
    if (stId === "Follow Up") {
      const fuTs = t.stage_history?.["Follow Up"];
      const appTs = t.stage_history?.["Client Approved"];
      const lines = [fullLabel];
      if (fuTs) lines.push(`Follow Up: ${formatDateTimeSafe(fuTs)}`);
      if (appTs) lines.push(`Client Approved: ${formatDateTimeSafe(appTs)}`);
      if (!fuTs && !appTs) lines.push("Post-MTC client follow-up & approval");
      return lines.join("\n");
    }
    if (ts) return `${fullLabel}\nUpdated: ${formatDateTimeSafe(ts)}`;
    return `${fullLabel}\nNot reached yet`;
  };

  // Determine stage rank & explicit node completion on the 5-node string
  const stageRank = isHit ? 6 : (STAGE_ORDER_INDEX[t.stage] ?? 0);
  const isFollowUp = t.stage === "Follow Up";
  const isClientApproved = t.stage === "Client Approved";
  const uploadDone = isHit || quoteCount > 0 || stageRank > 0;
  // Checked is ONLY done when (1) Policy is already updated/issued OR (2) Checked inside Quotation Workspace
  const hasWorkspaceCheckedQuote = Boolean(
    (t.checked_at && t.checked_session_id) ||
      (t.quote_tasks?.checked_count ?? 0) > 0,
  );
  const checkDone = isHit || hasWorkspaceCheckedQuote || stageRank >= 1;
  const materialDone = isHit || stageRank > 2;
  const followUpDone = isHit || isClientApproved || t.stage === "Issue Policy";
  const policyDone = isHit;
  const doneByIdx = [uploadDone, checkDone, materialDone, followUpDone, policyDone];
  // Once >=1 quote PDF exists and isn't checked yet, highlight Check as the active next milestone
  const currentIdx =
    isHit || isMiss
      ? -1
      : t.stage === "Issue Policy"
        ? 4
        : isFollowUp || isClientApproved
          ? 3
          : stageRank === 2
            ? 2
            : stageRank === 1
              ? 1
              : quoteCount > 0 && !checkDone
                ? 1
                : stageRank;

  const openQuoteForChecking = () => {
    const uncheckedTasks = (t.quote_tasks?.tasks || []).filter(
      (qt) => qt.status === "uploaded" && qt.uploaded_session_id,
    );
    const quoteSessions = (t.sourced_quotes || []).filter(
      (q) => q.document_type !== "covernote" && q.session_id,
    );
    if (uncheckedTasks.length === 1 && uncheckedTasks[0].uploaded_session_id) {
      const targetUrl = `/sessions/${uncheckedTasks[0].uploaded_session_id}/review`;
      toast("Open the quotation workspace and click 'Mark Checked' inside it to complete Check.", "info");
      if (onOpenWorkspace) {
        onOpenWorkspace(targetUrl, t, true);
      } else if (typeof window !== "undefined") {
        window.open(targetUrl, "_blank", "noopener,noreferrer");
      }
      return;
    }
    if (quoteSessions.length === 1 && quoteSessions[0].session_id && !checkDone) {
      const targetUrl = `/sessions/${quoteSessions[0].session_id}/review`;
      toast("Open the quotation workspace and click 'Mark Checked' inside it to complete Check.", "info");
      if (onOpenWorkspace) {
        onOpenWorkspace(targetUrl, t, true);
      } else if (typeof window !== "undefined") {
        window.open(targetUrl, "_blank", "noopener,noreferrer");
      }
      return;
    }
    const compUrl = `/comparison?tenure_id=${t.id}`;
    toast(
      quoteCount > 0
        ? "Open a quotation from Comparison and click 'Mark Checked' inside its workspace."
        : "Upload a quotation first, then open it and click 'Mark Checked' inside its workspace.",
      "info",
    );
    if (onOpenWorkspace) {
      onOpenWorkspace(compUrl, t, true);
    } else if (typeof window !== "undefined") {
      window.open(compUrl, "_blank", "noopener,noreferrer");
    }
  };

  const handleNodeClick = (nodeId: (typeof NODES)[number]["id"]) => {
    if (isHit) {
      onOpenRevertHitModal(t);
      return;
    }
    if (nodeId === "Issue Policy") {
      if (!hasCn) {
        onOpenCovernoteUpload(t);
        return;
      }
      // Confirm attached Cover Note PDF as Policy Issued · HIT
      void onPatchField(t.id, { stage: "Issue Policy", status: "hit" });
      return;
    }
    if (nodeId === "Checked" && !hasWorkspaceCheckedQuote && stageRank === 0) {
      openQuoteForChecking();
      return;
    }
    if (nodeId === "Quotations" && stageRank >= 1) {
      void onPatchField(t.id, { stage: "Quotations", status: "draft", clear_checked: true });
      return;
    }
    void onPatchField(t.id, { stage: nodeId, status: "draft" });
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
                  : node.id === "Follow Up" && (isClientApproved || isHit)
                    ? "Approved"
                    : compact && node.id === "Material to Client"
                      ? "MTC"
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
    centerTitle = hasCn ? "Pending Policy Confirm" : "Policy Issue Pending";
    centerSub = hasCn ? "Cover Note attached · Click Issue Policy to confirm" : "Upload Cover Note PDF";
    boxClass = "border-amber-300 bg-amber-50/85 text-amber-950";
  } else if (isClientApproved) {
    centerTitle = "Client Approved · Proceed Policy";
    centerSub = hasCn ? "Cover Note attached · Confirm Policy Issued → HIT" : "Approved — upload Cover Note to issue policy";
    boxClass = "border-emerald-200 bg-emerald-50/75 text-emerald-950";
  } else if (isFollowUp) {
    centerTitle = "Follow Up with Client";
    centerSub = hasCn ? "CN attached (recheck) · Follow up for approval" : "No reply yet — follow up for client approval";
    boxClass = "border-amber-200 bg-amber-50/75 text-amber-950";
  } else if (t.stage === "Material to Client") {
    centerTitle = "Material Sent to Client";
    centerSub = hasCn ? "CN attached (recheck) · Follow up or Client Approved" : "Follow up for reply or mark Client Approved";
    boxClass = "border-indigo-200 bg-indigo-50/75 text-indigo-950";
  } else if (t.stage === "Checked") {
    centerTitle = "Quotation Checked";
    centerSub = hasCn ? "CN attached (recheck) · Ready for Material to Client" : "Ready to send Material to Client";
    boxClass = "border-teal-200 bg-teal-50/75 text-teal-950";
  } else if (quoteCount > 0 || hasCn) {
    centerTitle = hasCn ? "Recheck Quote / Cover Note" : "Awaiting Quotation Check";
    centerSub = hasCn
      ? "Cover Note still attached · Re-check before confirming Policy"
      : `${quoteCount} quote${quoteCount === 1 ? "" : "s"} uploaded`;
    boxClass = "border-amber-200 bg-amber-50/65 text-amber-950";
  }

  // Primary + secondary next-step actions
  let nextActionLabel: string | null = null;
  let nextActionClass = "bg-[#1b1717] hover:bg-black text-white";
  let onNextAction: (() => void) | null = null;
  let secondaryActionLabel: string | null = null;
  let secondaryActionClass =
    "border border-neutral-200 bg-white hover:bg-neutral-100 text-neutral-800";
  let onSecondaryAction: (() => void) | null = null;

  if (!isHit && !isMiss) {
    if (t.stage === "Quotations" || !t.stage) {
      nextActionLabel = quoteCount > 0 ? "Check Quote" : "Upload Quote";
      onNextAction = () => openQuoteForChecking();
    } else if (t.stage === "Checked") {
      nextActionLabel = "Material Sent";
      onNextAction = () => handleNodeClick("Material to Client");
    } else if (t.stage === "Material to Client") {
      nextActionLabel = "Follow Up";
      onNextAction = () => handleNodeClick("Follow Up");
      secondaryActionLabel = "Client Approved";
      secondaryActionClass =
        "border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-900";
      onSecondaryAction = () => void onPatchField(t.id, { stage: "Client Approved" });
    } else if (isFollowUp) {
      nextActionLabel = "Client Approved";
      nextActionClass = "bg-emerald-700 hover:bg-emerald-800 text-white";
      onNextAction = () => void onPatchField(t.id, { stage: "Client Approved" });
    } else if (isClientApproved) {
      nextActionLabel = "Issue Policy";
      onNextAction = () => handleNodeClick("Issue Policy");
      secondaryActionLabel = "Follow Up";
      secondaryActionClass =
        "border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-900";
      onSecondaryAction = () => handleNodeClick("Follow Up");
    } else if (t.stage === "Issue Policy") {
      nextActionLabel = hasCn ? "Confirm Policy Issued" : "Issue Policy";
      nextActionClass = hasCn
        ? "bg-emerald-700 hover:bg-emerald-800 text-white"
        : "bg-[#1b1717] hover:bg-black text-white";
      onNextAction = () => handleNodeClick("Issue Policy");
      secondaryActionLabel = "Follow Up";
      secondaryActionClass =
        "border border-neutral-200 bg-white hover:bg-neutral-100 text-neutral-700";
      onSecondaryAction = () => handleNodeClick("Follow Up");
    }
  }

  return (
    <div className={`flex flex-col gap-1.5 ${compact ? "min-w-[232px]" : "min-w-[268px]"}`}>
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
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] px-2 py-0.5 text-[10px] font-bold transition-colors cursor-pointer whitespace-nowrap ${nextActionClass}`}
                >
                  {(isClientApproved || t.stage === "Issue Policy") && !hasCn ? (
                    <UploadSimple size={10} weight="bold" />
                  ) : (
                    <ArrowRight size={10} weight="bold" />
                  )}
                  <span>{nextActionLabel}</span>
                </button>
              )}
              {secondaryActionLabel && onSecondaryAction && (
                <button
                  type="button"
                  onClick={onSecondaryAction}
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-[10px] font-bold transition-colors cursor-pointer whitespace-nowrap ${secondaryActionClass}`}
                >
                  <Check size={10} weight="bold" />
                  <span>{secondaryActionLabel}</span>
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
