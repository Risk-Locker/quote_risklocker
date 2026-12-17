"use client";

import Link from "next/link";
import type { Route } from "next";
import { CheckCircle, CircleDashed, FilePdf, SpinnerGap, Warning } from "@phosphor-icons/react";
import { SLOT_META, SLOT_ORDER, type NonMotorSessionDetail, type NonMotorSlotKey } from "../types";

interface DealProgressStepperProps {
  session: NonMotorSessionDetail;
  onInspectSlot: (slot: NonMotorSlotKey) => void;
}

export function DealProgressStepper({
  session,
  onInspectSlot,
}: DealProgressStepperProps) {
  const eqIssues = session.comparison_summary?.pair_views?.existing_vs_quote?.material_diff_count
    ?? session.comparison_summary?.pair_views?.existing_vs_quote?.mismatch_count
    ?? 0;
  const epIssues = session.comparison_summary?.pair_views?.existing_vs_policy?.material_diff_count
    ?? session.comparison_summary?.pair_views?.existing_vs_policy?.mismatch_count
    ?? 0;

  const quoteVerified =
    session.workflow_stage === "quote_verified" ||
    session.workflow_stage === "policy_uploaded" ||
    session.workflow_stage === "verified_complete";
  const policyVerified = session.workflow_stage === "verified_complete";

  return (
    <div className="flex flex-wrap items-center gap-1">
      {SLOT_ORDER.map((slot, idx) => {
        const doc = session.documents[slot];
        const meta = SLOT_META[slot];
        const ready = doc?.extraction_status === "ready";
        const extracting = doc?.extraction_status === "extracting";
        const stageDone =
          (slot === "existing_policy" && ready) ||
          (slot === "renewal_quotation" && quoteVerified) ||
          (slot === "renewal_policy" && policyVerified);
        const stepIssues = slot === "renewal_quotation" ? eqIssues : slot === "renewal_policy" ? epIssues : 0;

        return (
          <div key={slot} className="flex items-center gap-1">
            {idx > 0 && <span className="text-[var(--rl-border)] text-[11px]">→</span>}
            <button
              type="button"
              onClick={() => { if (doc) onInspectSlot(slot); }}
              title={doc ? `${meta.label}: ${doc.original_filename}` : `${meta.label}: Awaiting upload`}
              className={`inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-[11px] font-medium transition-colors cursor-pointer ${
                ready
                  ? "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
                  : "border-dashed border-[var(--rl-border)] bg-transparent text-[var(--rl-text-muted)]"
              }`}
            >
              {stageDone ? (
                <CheckCircle size={12} weight="fill" className="text-[var(--rl-success)] shrink-0" />
              ) : extracting ? (
                <SpinnerGap size={12} className="animate-spin text-[var(--rl-warning)] shrink-0" />
              ) : ready ? (
                <FilePdf size={12} weight="fill" className="text-[var(--rl-text-strong)] shrink-0" />
              ) : (
                <CircleDashed size={12} className="text-[var(--rl-text-muted)] shrink-0" />
              )}
              <span className="font-mono text-[10px] text-[var(--rl-text-muted)]">{meta.step}</span>
              <span>{meta.shortLabel}</span>
              {(doc?.revision_number ?? 1) > 1 && (
                <span className="rounded-[3px] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-1 font-mono text-[9.5px] font-semibold text-[var(--rl-text-strong)]">
                  R{doc?.revision_number}
                </span>
              )}
              {ready && slot !== "existing_policy" && (
                stepIssues > 0 ? (
                  <span className="inline-flex items-center gap-0.5 font-mono text-[10px] font-bold text-[var(--rl-red)] tabular-nums">
                    <Warning size={10} weight="fill" />
                    {stepIssues}
                  </span>
                ) : (
                  <span className="font-mono text-[10px] font-semibold text-[var(--rl-success)]">✓</span>
                )
              )}
            </button>
          </div>
        );
      })}
      {session.next_session_id && (
        <Link
          href={`/non-motor/sessions/${session.next_session_id}` as Route}
          className="ml-1 inline-flex items-center rounded-[4px] border border-[var(--rl-black)] bg-[var(--rl-black)] px-2 py-0.5 text-[10.5px] font-semibold text-white hover:opacity-90"
        >
          Open Next Cycle
        </Link>
      )}
    </div>
  );
}
