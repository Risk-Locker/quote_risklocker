"use client";

import Link from "next/link";
import type { Route } from "next";
import { useState } from "react";
import { ArrowCounterClockwise, ArrowSquareOut, CheckCircle, CircleDashed, FilePdf, LockOpen, ShieldCheck, SpinnerGap, Warning } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SLOT_META, SLOT_ORDER, type NonMotorCheckPair, type NonMotorSessionDetail, type NonMotorSlotKey, type NonMotorWorkflowStage } from "../types";
import { ApprovePolicyDialog } from "./ApprovePolicyDialog";
import { countPairMismatches } from "./pair-summary-utils";

interface DealProgressStepperProps {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  verifyingStage: boolean;
  activeCheckPair: NonMotorCheckPair;
  onInspectSlot: (slot: NonMotorSlotKey) => void;
  onVerifyStage: (stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) => void;
  onSelectCheckPair: (pair: NonMotorCheckPair) => void;
}

export function DealProgressStepper({
  session,
  sampleMode,
  verifyingStage,
  activeCheckPair,
  onInspectSlot,
  onVerifyStage,
  onSelectCheckPair,
}: DealProgressStepperProps) {
  const [approveOpen, setApproveOpen] = useState(false);
  const quoteDoc = session.documents.renewal_quotation;
  const polDoc = session.documents.renewal_policy;
  const eqIssues = countPairMismatches(session.comparison_summary, "existing_vs_quote");
  const qpIssues = countPairMismatches(session.comparison_summary, "quote_vs_policy");
  const quoteVerified =
    session.workflow_stage === "quote_verified" ||
    session.workflow_stage === "policy_uploaded" ||
    session.workflow_stage === "verified_complete";
  const policyVerified = session.workflow_stage === "verified_complete";
  const isNotRenewing = session.workflow_stage === "not_renewing";

  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-3 py-2 shadow-card flex flex-wrap items-center justify-between gap-2.5 shrink-0">
      <div className="flex flex-wrap items-center gap-2">
        {SLOT_ORDER.map((slot, idx) => {
          const doc = session.documents[slot];
          const meta = SLOT_META[slot];
          const ready = doc?.extraction_status === "ready";
          const extracting = doc?.extraction_status === "extracting";
          const refNo =
            doc?.extracted_payload?.policy_summary?.policy_or_quote_no ||
            (slot === "existing_policy" ? session.existing_policy_no : slot === "renewal_quotation" ? session.renewal_quote_no : session.renewal_policy_no);
          const stageDone =
            (slot === "existing_policy" && ready) ||
            (slot === "renewal_quotation" && quoteVerified) ||
            (slot === "renewal_policy" && policyVerified);

          const targetPair: NonMotorCheckPair | null =
            slot === "renewal_quotation" && ready && session.documents.existing_policy?.extraction_status === "ready"
              ? "existing_vs_quote"
              : slot === "renewal_policy" && ready && quoteDoc?.extraction_status === "ready"
                ? "quote_vs_policy"
                : null;
          const stepIssues = slot === "renewal_quotation" ? eqIssues : slot === "renewal_policy" ? qpIssues : 0;

          return (
            <div key={slot} className="flex items-center gap-2">
              {idx > 0 && <span className="text-[var(--rl-border)] font-bold hidden sm:inline">→</span>}
              <button
                type="button"
                onClick={() => {
                  if (doc) onInspectSlot(slot);
                  if (targetPair) onSelectCheckPair(activeCheckPair === targetPair ? "all" : targetPair);
                }}
                className={`inline-flex items-center gap-2 rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-left transition-all cursor-pointer ${
                  targetPair && activeCheckPair === targetPair
                    ? "border-[var(--rl-black)] bg-[var(--rl-bg)] shadow-2xs"
                    : ready
                      ? "border-[var(--rl-border)] bg-white hover:border-[var(--rl-black)]"
                      : "border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/40 opacity-75"
                }`}
              >
                {stageDone ? (
                  <CheckCircle size={15} weight="fill" className="text-[var(--rl-success)] shrink-0" />
                ) : extracting ? (
                  <SpinnerGap size={15} className="animate-spin text-amber-600 shrink-0" />
                ) : ready ? (
                  <FilePdf size={15} weight="fill" className="text-[var(--rl-text-strong)] shrink-0" />
                ) : (
                  <CircleDashed size={15} className="text-[var(--rl-text-muted)] shrink-0" />
                )}
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-[11px] font-bold text-[var(--rl-text-strong)] leading-tight">
                    <span>{meta.step} {meta.shortLabel}</span>
                    {(doc?.revision_number ?? 1) > 1 && (
                      <span className="rounded bg-amber-100 px-1 py-0.2 font-mono text-[9px] font-bold text-amber-900">
                        R{doc?.revision_number}
                      </span>
                    )}
                    {ready && slot !== "existing_policy" && (
                      stepIssues > 0 ? (
                        <span className="inline-flex items-center gap-0.5 rounded bg-[var(--rl-red-light)] px-1 py-0.2 font-mono text-[9.5px] font-bold text-[var(--rl-red)]">
                          <Warning size={9} weight="fill" />
                          {stepIssues}
                        </span>
                      ) : (
                        <span className="rounded bg-emerald-50 px-1 py-0.2 font-mono text-[9.5px] font-bold text-emerald-700">✓ Clean</span>
                      )
                    )}
                  </div>
                  <div className="font-mono text-[10px] text-[var(--rl-text-muted)] truncate max-w-[130px]">
                    {refNo || (doc ? doc.original_filename : "Awaiting upload")}
                  </div>
                </div>
              </button>
            </div>
          );
        })}
      </div>

      {!sampleMode && (
        <div className="flex flex-wrap items-center gap-1.5">
          {isNotRenewing ? (
            <>
              <Badge variant="danger">Not Renewing</Badge>
              <Button size="sm" variant="secondary" loading={verifyingStage} icon={<ArrowCounterClockwise size={12} weight="bold" />} onClick={() => onVerifyStage("reactivate")}>
                Reactivate
              </Button>
            </>
          ) : (
            <>
              {quoteDoc?.extraction_status === "ready" && !quoteVerified && (
                <Button size="sm" variant="primary" loading={verifyingStage} icon={<ShieldCheck size={13} weight="bold" />} onClick={() => onVerifyStage("quote_verified")}>
                  Mark Quote Checked
                </Button>
              )}
              {quoteVerified && !policyVerified && (
                <>
                  {polDoc?.extraction_status !== "ready" && (
                    <span className="rounded-[var(--rl-radius-sm)] border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-800">
                      Quote Checked · Pending Issue Policy
                    </span>
                  )}
                  <Button size="sm" variant="ghost" disabled={verifyingStage} icon={<ArrowCounterClockwise size={12} weight="bold" />} onClick={() => onVerifyStage("quote_uploaded")}>
                    Re-open Quote Check
                  </Button>
                </>
              )}
              {polDoc?.extraction_status === "ready" && !policyVerified && (
                <Button size="sm" variant="primary" loading={verifyingStage} icon={<ShieldCheck size={13} weight="bold" />} onClick={() => setApproveOpen(true)}>
                  Approve Issued Policy
                </Button>
              )}
              {policyVerified && (
                <>
                  <Button size="sm" variant="ghost" disabled={verifyingStage} icon={<LockOpen size={12} weight="bold" />} onClick={() => onVerifyStage("policy_uploaded")}>
                    Unlock Policy
                  </Button>
                  {session.next_session_id && (
                    <Link href={`/non-motor/sessions/${session.next_session_id}` as Route} className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)] bg-[var(--rl-black)] px-2.5 text-[11px] font-semibold text-white hover:opacity-90">
                      Open Next Cycle <ArrowSquareOut size={12} weight="bold" />
                    </Link>
                  )}
                </>
              )}
            </>
          )}
        </div>
      )}
      <ApprovePolicyDialog
        open={approveOpen}
        onOpenChange={setApproveOpen}
        loading={verifyingStage}
        alreadyChained={Boolean(session.next_session_id)}
        onConfirm={(autoChain) => {
          setApproveOpen(false);
          onVerifyStage("verified_complete", { autoChainNextRenewal: autoChain });
        }}
      />
    </div>
  );
}
