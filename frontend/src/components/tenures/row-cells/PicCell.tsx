"use client";

import React from "react";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import type { TenureRow } from "../types";
import { formatDateSafe, formatDateTimeSafe, formatRelativeTime } from "../types";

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
    <div className="min-w-[120px] flex items-center">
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

export function CreatedAtCell({ createdAt }: { createdAt?: string }) {
  if (!createdAt) return <span className="text-neutral-400 italic text-[11px]">—</span>;
  const parsed = new Date(createdAt);
  const label = Number.isNaN(parsed.getTime())
    ? formatDateSafe(createdAt)
    : parsed.toLocaleDateString("en-MY", { day: "2-digit", month: "short", year: "numeric" });
  return (
    <div>
      <div className="text-xs font-mono font-medium text-neutral-800" title={`Full Timestamp: ${formatDateTimeSafe(createdAt)}`}>
        {label}
      </div>
      <div className="text-[10px] text-neutral-400 font-mono mt-0.5">{formatRelativeTime(createdAt)}</div>
    </div>
  );
}
