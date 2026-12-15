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
  const expiryVariant =
    session.urgency === "expired" || session.urgency === "urgent_30"
      ? "danger"
      : session.urgency === "issue_window_60" || session.urgency === "prepare_90"
        ? "warning"
        : "default";

  return (
    <div className="flex flex-wrap items-center gap-2 min-w-0">
      <Link
        href={"/non-motor" as Route}
        className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-1 text-[11.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
      >
        <ArrowLeft size={12} weight="bold" />
        Ledger
      </Link>
      {session.existing_policy_no && (
        <span
          className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)]/20 bg-[var(--rl-bg)] px-2 py-0.5 font-mono text-[11.5px] font-bold text-[var(--rl-text-strong)]"
          title="Baseline Existing Policy No."
        >
          {session.existing_policy_no}
        </span>
      )}
      {editingTitle && !sampleMode ? (
        <div className="flex items-center gap-1.5">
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
            className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)] bg-white px-2 py-0.5 text-[14.5px] font-bold text-[var(--rl-text-strong)] focus:outline-none min-w-[210px]"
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
          className="group flex items-center gap-1.5 text-left cursor-pointer disabled:cursor-default min-w-0"
        >
          <h1 className="text-[15.5px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate max-w-[300px]">
            {session.title}
          </h1>
          {!sampleMode && (
            <PencilSimple size={13} weight="bold" className="text-[var(--rl-text-muted)] opacity-0 group-hover:opacity-100 shrink-0" />
          )}
        </button>
      )}
      {session.policy_class && <Badge variant="default">{session.policy_class}</Badge>}
      <Badge variant={stageInfo.variant}>{stageInfo.label}</Badge>
      {session.urgency_label && session.urgency !== "unknown" && <Badge variant={expiryVariant}>{session.urgency_label}</Badge>}
      {sampleMode && <Badge variant="warning">Demo Data</Badge>}
    </div>
  );
}
