"use client";

import React from "react";
import { Buildings, Plus, User, UserCheck, WhatsappLogo } from "@phosphor-icons/react";
import { normalizeWhatsAppHref, type SubagentMode, type SubagentScope } from "./types";

export interface SubagentBadgeButtonProps {
  id?: string;
  mode?: SubagentMode | string | null;
  subagentName?: string | null;
  whatsappNumber?: string | null;
  scope?: SubagentScope | string | null;
  isBusinessAccount?: boolean;
  highlighted?: boolean;
  compact?: boolean;
  disabled?: boolean;
  onClick?: () => void;
  title?: string;
}

export function SubagentBadgeButton({
  id,
  mode,
  subagentName,
  whatsappNumber,
  scope,
  isBusinessAccount,
  highlighted = false,
  compact = false,
  disabled = false,
  onClick,
  title,
}: SubagentBadgeButtonProps) {
  const effectiveMode: SubagentMode =
    mode === "corporate"
      ? "corporate"
      : mode === "individual"
        ? "individual"
        : mode === "subagent" || Boolean(subagentName && subagentName.trim())
          ? "subagent"
          : "unassigned";

  const waHref = effectiveMode === "subagent" ? normalizeWhatsAppHref(whatsappNumber) : null;

  if (effectiveMode === "unassigned") {
    return (
      <button
        id={id}
        type="button"
        disabled={disabled}
        onClick={onClick}
        title={title || "Click to assign Subagent, Individual, or Corporate"}
        className={`no-print print:hidden inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-dashed font-semibold transition-all cursor-pointer disabled:opacity-50 ${
          compact ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs"
        } ${
          highlighted
            ? "border-[#ed1c24] bg-rose-50 text-[#ed1c24] ring-2 ring-[#ed1c24]/40 animate-pulse shadow-xs"
            : "border-amber-400 bg-amber-50/70 text-amber-900 hover:bg-amber-100 hover:border-amber-600"
        }`}
      >
        <Plus size={12} weight="bold" className="shrink-0" />
        <span>Assign</span>
      </button>
    );
  }

  if (effectiveMode === "corporate") {
    return (
      <button
        id={id}
        type="button"
        disabled={disabled}
        onClick={onClick}
        title={title || "Corporate Direct (Company account) — click to change"}
        className={`no-print print:hidden inline-flex items-start gap-1.5 rounded-[var(--rl-radius-sm)] border border-indigo-200/80 bg-indigo-50/60 text-indigo-900 hover:border-indigo-400 font-semibold text-left transition-colors cursor-pointer disabled:opacity-50 max-w-full ${
          compact ? "px-2 py-1 text-[10.5px]" : "px-2 py-1 text-[11px]"
        } ${highlighted ? "ring-2 ring-[#1b1717]/30" : ""}`}
      >
        <Buildings size={12} weight="bold" className="mt-0.5 shrink-0 text-indigo-600" />
        <span className="leading-tight">
          <span className="block font-bold">Corporate</span>
          <span className="block text-[9.5px] font-medium text-indigo-700/80">Direct</span>
        </span>
      </button>
    );
  }

  if (effectiveMode === "individual") {
    return (
      <button
        id={id}
        type="button"
        disabled={disabled}
        onClick={onClick}
        title={title || "Individual Direct (No Subagent) — click to change"}
        className={`no-print print:hidden inline-flex items-start gap-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] text-[#454545] hover:border-[#1b1717] hover:text-[#1b1717] font-semibold text-left transition-colors cursor-pointer disabled:opacity-50 max-w-full ${
          compact ? "px-2 py-1 text-[10.5px]" : "px-2 py-1 text-[11px]"
        } ${highlighted ? "ring-2 ring-[#1b1717]/30" : ""}`}
      >
        <User size={12} weight="bold" className="mt-0.5 shrink-0 text-neutral-500" />
        <span className="leading-tight">
          <span className="block font-semibold text-[#1b1717]">Individual</span>
          <span className="block text-[9.5px] font-medium text-neutral-500">Direct</span>
        </span>
      </button>
    );
  }

  return (
    <div id={id} className="no-print print:hidden flex flex-col items-start gap-1 max-w-full">
      <button
        type="button"
        disabled={disabled}
        onClick={onClick}
        title={title || `Subagent: ${subagentName} — click to change`}
        className={`inline-flex items-start gap-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white text-[#1b1717] hover:border-[#1b1717] font-semibold text-left transition-colors cursor-pointer max-w-[126px] disabled:opacity-50 ${
          compact ? "px-2 py-1 text-[10.5px]" : "px-2 py-1 text-[11px]"
        } ${highlighted ? "ring-2 ring-[#1b1717]/30" : ""}`}
      >
        <UserCheck size={12} weight="bold" className="mt-0.5 shrink-0 text-neutral-700" />
        <span className="leading-snug line-clamp-2 break-words">{subagentName}</span>
      </button>

      <div className="flex items-center gap-1 flex-wrap">
        {isBusinessAccount && scope === "company" && (
          <span
            className="inline-flex items-center gap-0.5 rounded bg-neutral-100 border border-neutral-200 px-1 py-0 text-[9px] font-bold text-neutral-600 shrink-0"
            title="Assigned across company fleet"
          >
            <Buildings size={9} weight="bold" />
            Co.
          </span>
        )}
        {waHref && (
          <a
            href={waHref}
            target="_blank"
            rel="noopener noreferrer"
            onClick={(e) => e.stopPropagation()}
            title={`WhatsApp ${whatsappNumber}`}
            aria-label={`WhatsApp ${subagentName}`}
            className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100 hover:text-emerald-900 px-1.5 py-0.5 text-[9.5px] font-bold shrink-0 transition-colors"
          >
            <WhatsappLogo size={11} weight="fill" />
            <span>WA</span>
          </a>
        )}
      </div>
    </div>
  );
}
