"use client";

import { ArrowRight, CheckCircle, Lock, ShieldCheck, Warning } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorGreenLightSummary } from "../types-blueprint";

interface GreenLightReadinessBarProps {
  summary?: NonMotorGreenLightSummary;
  locked: boolean;
  canApprovePolicy: boolean;
  busy: boolean;
  onJumpNextIssue: () => void;
  onApproveAndLock: () => void;
}

export function GreenLightReadinessBar({
  summary,
  locked,
  canApprovePolicy,
  busy,
  onJumpNextIssue,
  onApproveAndLock,
}: GreenLightReadinessBarProps) {
  if (!summary || summary.awaiting_renewal_doc) {
    return (
      <div
        data-testid="nm-green-light-bar"
        className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[#f8f9fa] px-3.5 py-2 text-[12px] text-[var(--rl-text-muted)] shrink-0"
      >
        <div className="flex items-center gap-2 min-w-0">
          <ShieldCheck size={16} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
          <span className="truncate">Upload a Renewal Quote or Renewal Policy PDF to run the required checks.</span>
        </div>
      </div>
    );
  }

  if (summary.ready_to_send) {
    return (
      <div
        data-testid="nm-green-light-bar"
        className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[#a7f3d0] bg-[#ecfdf5] px-3.5 py-2 text-[12.5px] text-[#065f46] shrink-0"
      >
        <div className="flex items-center gap-2 min-w-0">
          <CheckCircle size={18} weight="fill" className="text-[#15803d] shrink-0" />
          <span className="font-bold">
            All Required Checks Green ✓ — Ready to Send to Client
          </span>
          <span className="hidden sm:inline font-mono text-[11px] text-[#047857] tabular-nums">
            ({summary.required_green}/{summary.required_total} passed)
          </span>
        </div>
        {locked ? (
          <span className="inline-flex items-center gap-1 rounded-[4px] bg-[#065f46] px-2.5 py-1 text-[11px] font-semibold text-white shrink-0">
            <Lock size={11} weight="fill" />
            Approved &amp; Locked
          </span>
        ) : (
          <Button
            size="sm"
            variant="primary"
            loading={busy}
            icon={<ShieldCheck size={13} weight="bold" />}
            onClick={onApproveAndLock}
          >
            {canApprovePolicy ? "Approve Policy & Lock" : "Approve & Lock"}
          </Button>
        )}
      </div>
    );
  }

  const parts: string[] = [];
  if (summary.mismatch_count > 0) parts.push(`${summary.mismatch_count} Different`);
  if (summary.missing_count > 0) parts.push(`${summary.missing_count} Missing`);
  if (summary.review_count > 0) parts.push(`${summary.review_count} Minor Review`);
  const hasHard = summary.mismatch_count > 0 || summary.missing_count > 0;

  return (
    <div
      data-testid="nm-green-light-bar"
      className={`flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border px-3.5 py-2 text-[12px] shrink-0 ${
        hasHard
          ? "border-[#fecaca] bg-[#fef2f2] text-[#991b1b]"
          : "border-[#fde68a] bg-[#fffbeb] text-[#92400e]"
      }`}
    >
      <div className="flex flex-wrap items-center gap-2 min-w-0">
        <Warning
          size={17}
          weight="fill"
          className={`${hasHard ? "text-[#dc2626]" : "text-[#d97706]"} shrink-0`}
        />
        <span className="font-bold">
          {summary.required_green} of {summary.required_total} Required Checks Green — {summary.attention_count} Need Attention
        </span>
        {parts.length > 0 && (
          <span className="font-mono text-[11px] opacity-85 tabular-nums">
            ({parts.join(" · ")})
          </span>
        )}
      </div>
      {summary.attention_keys.length > 0 && (
        <Button
          size="sm"
          variant="secondary"
          icon={<ArrowRight size={12} weight="bold" />}
          onClick={onJumpNextIssue}
        >
          Jump to Next Issue
        </Button>
      )}
    </div>
  );
}
