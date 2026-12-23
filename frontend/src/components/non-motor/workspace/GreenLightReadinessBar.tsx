"use client";

import { ArrowRight, CheckCircle, Lock, ShieldCheck, Warning } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorGreenLightSummary } from "../types-blueprint";

interface GreenLightReadinessBarProps {
  summary?: NonMotorGreenLightSummary;
  locked: boolean;
  policyVerified?: boolean;
  canApprovePolicy: boolean;
  canVerifyQuote?: boolean;
  busy: boolean;
  onJumpNextIssue: () => void;
  onOpenApproveDialog: () => void;
  onVerifyQuote?: () => void;
}

export function GreenLightReadinessBar({
  summary,
  locked,
  policyVerified = false,
  canApprovePolicy,
  canVerifyQuote = false,
  busy,
  onJumpNextIssue,
  onOpenApproveDialog,
  onVerifyQuote,
}: GreenLightReadinessBarProps) {
  if (!summary || summary.awaiting_renewal_doc) {
    return null;
  }

  const missingMasterBanner = summary.missing_master_key ? (
    <div
      data-testid="nm-missing-master-banner"
      className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-[#fde68a] bg-[#fffbeb] px-3 py-1.5 text-[11.5px] font-medium text-[#92400e] shrink-0"
    >
      <Warning size={14} weight="fill" className="text-[#d97706] shrink-0" />
      <span>
        Master Key (01 Existing Policy) not uploaded yet — comparing Quote vs Renewal Policy only.
      </span>
    </div>
  ) : null;

  if (summary.ready_to_send) {
    return (
      <div className="space-y-1.5 shrink-0">
        {missingMasterBanner}
        <div
          data-testid="nm-green-light-bar"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[#a7f3d0] bg-[#ecfdf5] px-3.5 py-2 text-[12.5px] text-[#065f46]"
        >
          <div className="flex items-center gap-2 min-w-0">
            <CheckCircle size={18} weight="fill" className="text-[#15803d] shrink-0" />
            <span className="font-bold">All Required Checks Green ✓ — Ready to Send to Client</span>
            <span className="hidden sm:inline font-mono text-[11px] text-[#047857] tabular-nums">
              ({summary.required_green}/{summary.required_total})
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {policyVerified || locked ? (
              <span className="inline-flex items-center gap-1 rounded-[4px] bg-[#065f46] px-2.5 py-1 text-[11px] font-semibold text-white shrink-0">
                <Lock size={11} weight="fill" />
                Approved &amp; Locked
              </span>
            ) : canApprovePolicy ? (
              <Button size="sm" variant="primary" loading={busy} icon={<ShieldCheck size={13} weight="bold" />} onClick={onOpenApproveDialog}>
                Approve Issued Policy
              </Button>
            ) : canVerifyQuote && onVerifyQuote ? (
              <Button size="sm" variant="primary" loading={busy} icon={<ShieldCheck size={13} weight="bold" />} onClick={onVerifyQuote}>
                Mark Quote Checked
              </Button>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  const parts: string[] = [];
  if (summary.mismatch_count > 0) parts.push(`${summary.mismatch_count} Different`);
  if (summary.missing_count > 0) parts.push(`${summary.missing_count} Missing`);
  if (summary.review_count > 0) parts.push(`${summary.review_count} Minor Review`);
  const hasHard = summary.mismatch_count > 0 || summary.missing_count > 0;

  return (
    <div className="space-y-1.5 shrink-0">
      {missingMasterBanner}
      <div
        data-testid="nm-green-light-bar"
        className={`flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border px-3.5 py-2 text-[12px] ${
          hasHard
            ? "border-[#fecaca] bg-[#fef2f2] text-[#991b1b]"
            : "border-[#fde68a] bg-[#fffbeb] text-[#92400e]"
        }`}
      >
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <Warning size={17} weight="fill" className={`${hasHard ? "text-[#dc2626]" : "text-[#d97706]"} shrink-0`} />
          <span className="font-bold tabular-nums">
            {summary.required_green} of {summary.required_total} Required Checks Green — {summary.attention_count} Need Attention
          </span>
          {parts.length > 0 && (
            <span className="hidden xl:inline font-mono text-[11px] opacity-85 tabular-nums">({parts.join(" · ")})</span>
          )}
          {summary.attention_keys.length > 0 && (
            <button
              type="button"
              onClick={onJumpNextIssue}
              className="inline-flex items-center gap-1 rounded-[4px] border border-current/25 bg-white/80 px-2 py-0.5 text-[11px] font-semibold hover:bg-white cursor-pointer"
            >
              Next Issue <ArrowRight size={11} weight="bold" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
