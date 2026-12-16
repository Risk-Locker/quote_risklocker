"use client";

import Link from "next/link";
import type { Route } from "next";
import { useState } from "react";
import { ArrowCounterClockwise, ArrowSquareOut, ArrowsClockwise, CheckCircle, Copy, Eye, LockOpen, ShieldCheck, Sparkle, Trash } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ApprovePolicyDialog } from "../workspace/ApprovePolicyDialog";
import {
  SLOT_META,
  type NonMotorDocumentDetail,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
  type NonMotorWorkflowStage,
} from "../types";

type SlotActionControlsProps = {
  slot: NonMotorSlotKey;
  session: NonMotorSessionDetail;
  document: NonMotorDocumentDetail;
  sampleMode: boolean;
  isInspected: boolean;
  isExtracting: boolean;
  uploading: boolean;
  removing: boolean;
  verifyingStage?: boolean;
  onReplaceClick: () => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onVerifyStage?: (stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) => void;
  onChainNextRenewal?: () => void;
  onCopyQuoteInputSheet?: () => void;
};

export function SlotActionControls({
  slot, session, document, sampleMode, isInspected, isExtracting, uploading, removing, verifyingStage,
  onReplaceClick, onInspectPage, onTriggerExtract, onRemoveDocument,
  onVerifyStage, onChainNextRenewal, onCopyQuoteInputSheet,
}: SlotActionControlsProps) {
  const [confirmRemoveOpen, setConfirmRemoveOpen] = useState(false);
  const [approveOpen, setApproveOpen] = useState(false);
  const meta = SLOT_META[slot];
  const isReady = document.extraction_status === "ready";
  const quoteVerified =
    session.workflow_stage === "quote_verified" ||
    session.workflow_stage === "policy_uploaded" ||
    session.workflow_stage === "verified_complete";

  return (
    <>
      <div className="flex flex-wrap items-center gap-1 pt-1 border-t border-[var(--rl-border)]">
        <Button type="button" size="sm" variant={isInspected ? "primary" : "secondary"} icon={<Eye size={12} weight="bold" />} onClick={() => onInspectPage(slot, 1)}>
          PDF
        </Button>
        <Button type="button" size="sm" variant={isReady ? "secondary" : "primary"} loading={isExtracting} icon={<Sparkle size={12} weight="bold" />} onClick={() => onTriggerExtract(slot)}>
          {isReady ? "Re-Read" : "Extract"}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={isExtracting || uploading} icon={<ArrowsClockwise size={12} weight="bold" />} onClick={onReplaceClick}>
          Replace
        </Button>
        {!sampleMode && slot === "existing_policy" && isReady && onCopyQuoteInputSheet && (
          <Button type="button" size="sm" variant="secondary" icon={<Copy size={12} weight="bold" />} onClick={onCopyQuoteInputSheet}>
            Quote Sheet
          </Button>
        )}
        {!sampleMode && slot === "renewal_quotation" && isReady && onVerifyStage && (
          quoteVerified ? (
            <div className="inline-flex items-center gap-1">
              <span className="inline-flex items-center gap-1 rounded bg-[var(--rl-success-light)] px-2 py-0.5 text-[10.5px] font-bold text-[var(--rl-success)]">
                <CheckCircle size={12} weight="fill" /> Quote Verified
              </span>
              {session.workflow_stage === "quote_verified" && (
                <Button type="button" size="sm" variant="ghost" disabled={verifyingStage} icon={<ArrowCounterClockwise size={11} weight="bold" />} onClick={() => onVerifyStage("quote_uploaded")}>
                  Re-open
                </Button>
              )}
            </div>
          ) : (
            <Button type="button" size="sm" variant="primary" loading={verifyingStage} icon={<ShieldCheck size={12} weight="bold" />} onClick={() => onVerifyStage("quote_verified")}>
              Verify Quote
            </Button>
          )
        )}
        {!sampleMode && slot === "renewal_policy" && isReady && onVerifyStage && (
          session.workflow_stage === "verified_complete" ? (
            <div className="flex flex-wrap items-center gap-1">
              <span className="inline-flex items-center gap-1 rounded bg-[var(--rl-success-light)] px-2 py-0.5 text-[10.5px] font-bold text-[var(--rl-success)]">
                <CheckCircle size={12} weight="fill" /> Sealed
              </span>
              <Button type="button" size="sm" variant="ghost" disabled={verifyingStage} icon={<LockOpen size={11} weight="bold" />} onClick={() => onVerifyStage("policy_uploaded")}>
                Unlock
              </Button>
              {session.next_session_id ? (
                <Link href={`/non-motor/sessions/${session.next_session_id}` as Route} className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]">
                  Next Cycle <ArrowSquareOut size={11} weight="bold" />
                </Link>
              ) : onChainNextRenewal ? (
                <Button type="button" size="sm" variant="secondary" onClick={onChainNextRenewal}>
                  Next Year
                </Button>
              ) : null}
            </div>
          ) : (
            <Button type="button" size="sm" variant="primary" loading={verifyingStage} icon={<ShieldCheck size={12} weight="bold" />} onClick={() => setApproveOpen(true)}>
              Approve Policy
            </Button>
          )
        )}
        <button
          type="button"
          disabled={isExtracting || removing}
          onClick={() => setConfirmRemoveOpen(true)}
          title="Remove document from this column"
          className="ml-auto rounded-[var(--rl-radius-sm)] p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-red-light)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40"
        >
          <Trash size={13} weight="bold" />
        </button>
      </div>
      <ConfirmDialog
        open={confirmRemoveOpen}
        onOpenChange={setConfirmRemoveOpen}
        title={`Remove ${meta.label} PDF?`}
        message="This moves the PDF into Non-Motor Trash so it can be restored if needed."
        confirmLabel="Remove PDF"
        loading={removing}
        onConfirm={() => {
          setConfirmRemoveOpen(false);
          onRemoveDocument(slot);
        }}
      />
      <ApprovePolicyDialog
        open={approveOpen}
        onOpenChange={setApproveOpen}
        loading={verifyingStage}
        alreadyChained={Boolean(session.next_session_id)}
        onConfirm={(autoChain) => {
          setApproveOpen(false);
          onVerifyStage?.("verified_complete", { autoChainNextRenewal: autoChain });
        }}
      />
    </>
  );
}
