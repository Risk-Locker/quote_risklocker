"use client";

import { ArrowRight, CheckCircle, Checks, Lock, ShieldCheck, TextAa, Warning } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorIssueSortMode, NonMotorMatrixDisplayMode } from "../types";
import type { NonMotorGreenLightSummary } from "../types-blueprint";

interface GreenLightReadinessBarProps {
  summary?: NonMotorGreenLightSummary;
  locked: boolean;
  canApprovePolicy: boolean;
  busy: boolean;
  showViewControls?: boolean;
  matrixDisplayMode?: NonMotorMatrixDisplayMode;
  issueSortMode?: NonMotorIssueSortMode;
  onSelectMatrixDisplayMode?: (m: NonMotorMatrixDisplayMode) => void;
  onSelectIssueSortMode?: (m: NonMotorIssueSortMode) => void;
  onJumpNextIssue: () => void;
  onApproveAndLock: () => void;
}

function ViewSwitches({
  matrixDisplayMode,
  issueSortMode,
  onSelectMatrixDisplayMode,
  onSelectIssueSortMode,
}: {
  matrixDisplayMode?: NonMotorMatrixDisplayMode;
  issueSortMode?: NonMotorIssueSortMode;
  onSelectMatrixDisplayMode?: (m: NonMotorMatrixDisplayMode) => void;
  onSelectIssueSortMode?: (m: NonMotorIssueSortMode) => void;
}) {
  if (!onSelectMatrixDisplayMode || !onSelectIssueSortMode) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
      <div
        role="group"
        aria-label="Filter fields"
        className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5 text-[10.5px]"
      >
        {([
          { key: "issues_first", label: "Problems First" },
          { key: "issues_only", label: "Problems Only" },
          { key: "all_order", label: "All" },
        ] as const).map((m) => (
          <button
            key={m.key}
            type="button"
            onClick={() => onSelectIssueSortMode(m.key)}
            className={`rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap shrink-0 ${
              issueSortMode === m.key ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>
      <div
        role="group"
        aria-label="Side-by-Side display mode"
        className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5 text-[10.5px]"
      >
        <button
          type="button"
          onClick={() => onSelectMatrixDisplayMode("check")}
          className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap shrink-0 ${
            matrixDisplayMode === "check" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
          }`}
        >
          <Checks size={11} weight="bold" className="shrink-0" />
          Checkmarks
        </button>
        <button
          type="button"
          onClick={() => onSelectMatrixDisplayMode("values")}
          className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap shrink-0 ${
            matrixDisplayMode === "values" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
          }`}
        >
          <TextAa size={11} weight="bold" className="shrink-0" />
          Side-by-Side Text
        </button>
      </div>
    </div>
  );
}

export function GreenLightReadinessBar({
  summary,
  locked,
  canApprovePolicy,
  busy,
  showViewControls = false,
  matrixDisplayMode,
  issueSortMode,
  onSelectMatrixDisplayMode,
  onSelectIssueSortMode,
  onJumpNextIssue,
  onApproveAndLock,
}: GreenLightReadinessBarProps) {
  if (!summary || summary.awaiting_renewal_doc) {
    if (!showViewControls) return null;
    return (
      <div
        data-testid="nm-green-light-bar"
        className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[#f8f9fa] px-3.5 py-2 text-[12px] text-[var(--rl-text-muted)] shrink-0"
      >
        <div className="flex items-center gap-2 min-w-0">
          <ShieldCheck size={16} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
          <span className="truncate">Upload a Renewal Quote or Renewal Policy PDF to run the required checks.</span>
        </div>
        <ViewSwitches
          matrixDisplayMode={matrixDisplayMode}
          issueSortMode={issueSortMode}
          onSelectMatrixDisplayMode={onSelectMatrixDisplayMode}
          onSelectIssueSortMode={onSelectIssueSortMode}
        />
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
          <span className="font-bold">All Required Checks Green ✓ — Ready to Send to Client</span>
          <span className="hidden sm:inline font-mono text-[11px] text-[#047857] tabular-nums">
            ({summary.required_green}/{summary.required_total})
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {showViewControls && (
            <ViewSwitches
              matrixDisplayMode={matrixDisplayMode}
              issueSortMode={issueSortMode}
              onSelectMatrixDisplayMode={onSelectMatrixDisplayMode}
              onSelectIssueSortMode={onSelectIssueSortMode}
            />
          )}
          {locked ? (
            <span className="inline-flex items-center gap-1 rounded-[4px] bg-[#065f46] px-2.5 py-1 text-[11px] font-semibold text-white shrink-0">
              <Lock size={11} weight="fill" />
              Approved &amp; Locked
            </span>
          ) : (
            <Button size="sm" variant="primary" loading={busy} icon={<ShieldCheck size={13} weight="bold" />} onClick={onApproveAndLock}>
              {canApprovePolicy ? "Approve Policy & Lock" : "Approve & Lock"}
            </Button>
          )}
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
    <div
      data-testid="nm-green-light-bar"
      className={`flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border px-3.5 py-2 text-[12px] shrink-0 ${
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
      {showViewControls && (
        <ViewSwitches
          matrixDisplayMode={matrixDisplayMode}
          issueSortMode={issueSortMode}
          onSelectMatrixDisplayMode={onSelectMatrixDisplayMode}
          onSelectIssueSortMode={onSelectIssueSortMode}
        />
      )}
    </div>
  );
}
