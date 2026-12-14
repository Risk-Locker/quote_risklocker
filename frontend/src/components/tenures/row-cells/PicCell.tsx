"use client";

import React from "react";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import type { TenureRow, UploadLogItem } from "../types";
import { formatDateSafe, formatDateTimeSafe, formatRelativeTime } from "../types";
import { formatMalaysiaDate } from "@/lib/date-format";

export function SubagentCell({
  tenure,
  isCompact,
  highlighted = false,
  onOpenAssign,
}: {
  tenure: TenureRow;
  isCompact: boolean;
  highlighted?: boolean;
  onOpenAssign: (tenure: TenureRow) => void;
}) {
  const effectiveMode =
    tenure.subagent?.mode ??
    tenure.subagent_mode ??
    (tenure.sub_agent_name ? "subagent" : "unassigned");
  const effectiveName = tenure.subagent?.subagent_name ?? tenure.subagent_name ?? tenure.sub_agent_name ?? null;
  const effectiveWa = tenure.subagent?.whatsapp_number ?? tenure.subagent_whatsapp ?? null;
  const effectiveScope = tenure.subagent?.scope ?? tenure.subagent_scope ?? null;
  const isBiz = Boolean(tenure.subagent?.is_business_account ?? tenure.is_business_account);

  return (
    <div className="min-w-0 flex items-center">
      <SubagentBadgeButton
        id={`ledger-subagent-cell-${tenure.id}`}
        mode={effectiveMode}
        subagentName={effectiveName}
        whatsappNumber={effectiveWa}
        scope={effectiveScope}
        isBusinessAccount={isBiz}
        highlighted={highlighted}
        compact={isCompact}
        onClick={() => onOpenAssign(tenure)}
      />
    </div>
  );
}

export function CreatedAtCell({
  createdAt,
  uploadLog,
}: {
  createdAt?: string;
  uploadLog?: UploadLogItem[];
}) {
  if (!createdAt && (!uploadLog || uploadLog.length === 0)) {
    return <span className="text-neutral-400 italic text-[11px]">—</span>;
  }
  const parsed = createdAt ? new Date(createdAt) : null;
  const label = !createdAt
    ? "—"
    : parsed && !Number.isNaN(parsed.getTime())
      ? formatMalaysiaDate(parsed)
      : formatDateSafe(createdAt);

  return (
    <div className="space-y-1 min-w-0">
      {createdAt && (
        <div
          className="text-[11px] font-mono font-semibold text-[#1b1717]"
          title={`Ledger created: ${formatDateTimeSafe(createdAt)}`}
        >
          {label}
          <span className="ml-1 text-[9.5px] font-normal text-neutral-400">
            {formatRelativeTime(createdAt)}
          </span>
        </div>
      )}

      {uploadLog && uploadLog.length > 0 && (
        <div className="space-y-0.5 border-t border-neutral-100 pt-1">
          {uploadLog.slice(0, 4).map((u) => {
            const labelName =
              u.document_type === "covernote"
                ? `${u.short_name || u.company} (Policy)`
                : u.short_name || u.company;
            return (
              <div
                key={u.session_id}
                className="text-[9.5px] text-neutral-600 leading-tight truncate"
                title={`${labelName}${u.uploaded_by_name ? ` uploaded by ${u.uploaded_by_name}` : ""}${u.uploaded_at ? ` on ${formatDateTimeSafe(u.uploaded_at)}` : ""}`}
              >
                <span className="font-semibold text-neutral-800">{labelName}</span>
                {u.uploaded_by_name ? ` · ${u.uploaded_by_name}` : ""}
                {u.uploaded_at ? ` · ${formatDateTimeSafe(u.uploaded_at, "")}` : ""}
              </div>
            );
          })}
          {uploadLog.length > 4 && (
            <div className="text-[9px] text-neutral-400">+{uploadLog.length - 4} more</div>
          )}
        </div>
      )}
    </div>
  );
}
