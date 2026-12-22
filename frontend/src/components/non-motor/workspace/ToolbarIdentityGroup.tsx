"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowLeft, Check, PencilSimple } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { WORKFLOW_STAGE_META, type NonMotorSessionDetail } from "../types";

export function ToolbarIdentityGroup({
  session,
  sampleMode,
  editingTitle,
  titleDraft,
  savingTitle,
  onTitleDraftChange,
  onStartEditTitle,
  onCancelEditTitle,
  onSaveTitle,
}: {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  editingTitle: boolean;
  titleDraft: string;
  savingTitle: boolean;
  onTitleDraftChange: (v: string) => void;
  onStartEditTitle: () => void;
  onCancelEditTitle: () => void;
  onSaveTitle: () => void;
}) {
  const stageInfo = WORKFLOW_STAGE_META[session.workflow_stage || "draft"] || WORKFLOW_STAGE_META.draft;
  return (
    <div className="flex items-center gap-2 min-w-0 flex-1">
      <Link
        href={"/non-motor" as Route}
        className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1 text-[11.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] shrink-0"
      >
        <ArrowLeft size={12} weight="bold" />
        Ledger
      </Link>
      {session.existing_policy_no && (
        <span
          className="hidden 2xl:inline-block rounded-[4px] border border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--rl-text-strong)] shrink-0"
          title="Baseline Existing Policy No."
        >
          {session.existing_policy_no}
        </span>
      )}
      {editingTitle && !sampleMode ? (
        <div className="flex items-center gap-1.5 min-w-0">
          <input
            type="text"
            autoFocus
            value={titleDraft}
            onChange={(e) => onTitleDraftChange(e.target.value)}
            onBlur={onSaveTitle}
            onKeyDown={(e) => {
              if (e.key === "Enter") onSaveTitle();
              if (e.key === "Escape") onCancelEditTitle();
            }}
            className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)] bg-white px-2 py-0.5 text-[15px] font-bold text-[var(--rl-text-strong)] focus:outline-none min-w-[180px]"
          />
          <Button type="button" size="sm" variant="primary" loading={savingTitle} onClick={onSaveTitle}>
            <Check size={12} weight="bold" />
          </Button>
        </div>
      ) : (
        <button
          type="button"
          disabled={sampleMode}
          onClick={onStartEditTitle}
          className="group flex items-center gap-1 text-left cursor-pointer disabled:cursor-default min-w-0 flex-1"
        >
          <h1 className="text-[16px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate tracking-[-0.015em]">
            {session.title}
          </h1>
          {!sampleMode && (
            <PencilSimple size={12} weight="bold" className="text-[var(--rl-text-muted)] opacity-0 group-hover:opacity-100 shrink-0" />
          )}
        </button>
      )}
      <Badge variant={stageInfo.variant}>{stageInfo.label}</Badge>
      {sampleMode && <Badge variant="warning">Demo</Badge>}
    </div>
  );
}
