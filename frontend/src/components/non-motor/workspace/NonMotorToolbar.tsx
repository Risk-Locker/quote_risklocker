"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowCounterClockwise, FilePdf, LockOpen, ShieldCheck, SlidersHorizontal, Sparkle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import {
  SLOT_ORDER,
  type NonMotorCheckPair,
  type NonMotorIssueSortMode,
  type NonMotorMatrixDisplayMode,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
  type NonMotorWorkflowStage,
} from "../types";
import { CopyIssuesButton } from "./CopyIssuesButton";
import { ToolbarIdentityGroup } from "./ToolbarIdentityGroup";
import { ToolbarOverflowMenu } from "./ToolbarOverflowMenu";
import type { NonMotorDockPaneId } from "./useNonMotorWorkspaceLayout";

export type { NonMotorDockPaneId };

type NonMotorToolbarProps = {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  matrixDisplayMode: NonMotorMatrixDisplayMode;
  issueSortMode: NonMotorIssueSortMode;
  checkPair?: NonMotorCheckPair;
  openPanes: Record<NonMotorDockPaneId, boolean>;
  visibleSlots: NonMotorSlotKey[];
  allCollapsed: boolean;
  editingTitle: boolean;
  titleDraft: string;
  savingTitle: boolean;
  runningCompare: boolean;
  extractingAll?: boolean;
  anyExtracting?: boolean;
  verifyingStage?: boolean;
  notesOpen: boolean;
  hasNotes: boolean;
  deletingSession?: boolean;
  onTitleDraftChange: (v: string) => void;
  onStartEditTitle: () => void;
  onCancelEditTitle: () => void;
  onSaveTitle: () => void;
  onToggleSample: () => void;
  onRunCompare: () => void;
  onTriggerExtractAll?: (options?: { skipTriage?: boolean; onlyUnextracted?: boolean }) => void;
  onOpenQuickSettings?: () => void;
  onOpenApproveDialog?: () => void;
  onToggleNotes: () => void;
  onSelectMatrixDisplayMode: (m: NonMotorMatrixDisplayMode) => void;
  onSelectIssueSortMode: (m: NonMotorIssueSortMode) => void;
  onTogglePane: (id: NonMotorDockPaneId) => void;
  onInspectSlot: (slot: NonMotorSlotKey) => void;
  onVerifyStage?: (stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) => void;
  onOpenCopilot: () => void;
  onResetLayout: () => void;
  onCopyQuoteSheet?: () => void;
  onDeleteSession?: () => void;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onToggleAllSections: () => void;
  onUpdateSessionClasses?: (classIds: string[]) => Promise<boolean>;
  onToggleLock?: (locked: boolean) => Promise<boolean>;
  mutatingOverride?: boolean;
};

function PrimaryToolbarAction({
  session,
  sampleMode,
  isLocked,
  anyExtracting,
  extractingAll,
  verifyingStage,
  onTriggerExtractAll,
  onVerifyStage,
  onOpenApprove,
}: Pick<NonMotorToolbarProps, "session" | "sampleMode" | "anyExtracting" | "extractingAll" | "verifyingStage" | "onTriggerExtractAll" | "onVerifyStage"> & {
  isLocked: boolean;
  onOpenApprove: () => void;
}) {
  if (sampleMode) return null;
  const pendingCount = SLOT_ORDER.filter((s) => {
    const st = session.documents[s]?.extraction_status;
    return st === "uploaded" || st === "failed";
  }).length;

  if (pendingCount > 0 && !anyExtracting && onTriggerExtractAll && !isLocked) {
    return (
      <Button
        size="sm"
        variant="primary"
        loading={extractingAll}
        icon={<Sparkle size={12} weight="fill" />}
        onClick={() => onTriggerExtractAll({ onlyUnextracted: true })}
      >
        Read Pending ({pendingCount})
      </Button>
    );
  }

  if (!onVerifyStage) return null;
  const quoteReady = session.documents.renewal_quotation?.extraction_status === "ready";
  const polReady = session.documents.renewal_policy?.extraction_status === "ready";
  const quoteVerified = ["quote_verified", "policy_uploaded", "verified_complete"].includes(session.workflow_stage);
  const policyVerified = session.workflow_stage === "verified_complete";

  if (session.workflow_stage === "not_renewing") {
    return (
      <Button size="sm" variant="secondary" loading={verifyingStage} icon={<ArrowCounterClockwise size={12} weight="bold" />} onClick={() => onVerifyStage("reactivate")}>
        Reactivate
      </Button>
    );
  }
  if (polReady && !policyVerified) {
    return (
      <Button size="sm" variant="primary" loading={verifyingStage} icon={<ShieldCheck size={12} weight="bold" />} onClick={onOpenApprove}>
        Approve Issued Policy
      </Button>
    );
  }
  if (quoteReady && !quoteVerified) {
    return (
      <Button size="sm" variant="primary" loading={verifyingStage} icon={<ShieldCheck size={12} weight="bold" />} onClick={() => onVerifyStage("quote_verified")}>
        Mark Quote Checked
      </Button>
    );
  }
  if (policyVerified) {
    return (
      <Button size="sm" variant="ghost" disabled={verifyingStage} icon={<LockOpen size={12} weight="bold" />} onClick={() => onVerifyStage("policy_uploaded")}>
        Unlock Policy
      </Button>
    );
  }
  return null;
}

export function NonMotorToolbar(props: NonMotorToolbarProps) {
  const isLocked = Boolean(props.session.final_locked_at);

  return (
    <header data-testid="nm-top-chrome" className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white px-3 py-2 shrink-0">
      <div className="flex flex-wrap min-[1360px]:flex-nowrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <ToolbarIdentityGroup {...props} />
          {props.session.next_session_id && (
            <Link
              href={`/non-motor/sessions/${props.session.next_session_id}` as Route}
              className="rounded-[4px] border border-[var(--rl-black)] bg-[var(--rl-black)] px-2 py-0.5 text-[11px] font-semibold text-white hover:opacity-90 shrink-0 whitespace-nowrap"
            >
              Open Next Cycle
            </Link>
          )}
        </div>

        <div className="flex flex-wrap min-[1360px]:flex-nowrap items-center gap-1.5 min-w-0 max-w-full">
          <PrimaryToolbarAction
            session={props.session}
            sampleMode={props.sampleMode}
            isLocked={isLocked}
            anyExtracting={props.anyExtracting}
            extractingAll={props.extractingAll}
            verifyingStage={props.verifyingStage}
            onTriggerExtractAll={props.onTriggerExtractAll}
            onVerifyStage={props.onVerifyStage}
            onOpenApprove={() => props.onOpenApproveDialog?.()}
          />
          {!props.sampleMode && props.session.ready_count >= 2 && (
            <CopyIssuesButton
              session={props.session}
              sampleMode={props.sampleMode}
              checkPair={props.checkPair || "all"}
              compact
            />
          )}
          {props.session.ready_count >= 2 && (
            <button
              type="button"
              onClick={() => props.onTogglePane("review")}
              className={`inline-flex h-8 items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 text-[12px] font-semibold transition-colors cursor-pointer whitespace-nowrap ${
                props.openPanes.review
                  ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                  : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
              }`}
            >
              <Sparkle size={13} weight={props.openPanes.review ? "fill" : "bold"} />
              AI Review
            </button>
          )}
          {props.onOpenQuickSettings && (
            <Button size="sm" variant="secondary" icon={<SlidersHorizontal size={12} weight="bold" />} onClick={props.onOpenQuickSettings}>
              <span className="hidden 2xl:inline">Customize Checks</span>
              <span className="2xl:hidden">Checks</span>
            </Button>
          )}
          {!props.sampleMode && (
            <button
              type="button"
              onClick={() => props.onTogglePane("pdf")}
              className={`inline-flex h-8 items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 text-[12px] font-semibold transition-colors cursor-pointer whitespace-nowrap ${
                props.openPanes.pdf
                  ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                  : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
              }`}
            >
              <FilePdf size={13} weight={props.openPanes.pdf ? "fill" : "bold"} />
              PDF
            </button>
          )}
          <ToolbarOverflowMenu
            sampleMode={props.sampleMode}
            uploadedCount={props.session.uploaded_count}
            readyCount={props.session.ready_count}
            isLocked={isLocked}
            anyExtracting={Boolean(props.anyExtracting)}
            runningCompare={props.runningCompare || props.session.comparison_status === "running"}
            comparisonReady={props.session.comparison_status === "ready"}
            reviewOpen={props.openPanes.review}
            canCopyQuoteSheet={Boolean(props.session.comparison_summary?.quote_input_sheet)}
            notesOpen={props.notesOpen}
            hasNotes={props.hasNotes}
            allCollapsed={props.allCollapsed}
            isNotRenewing={props.session.workflow_stage === "not_renewing"}
            deletingSession={props.deletingSession}
            onTriggerExtractAll={props.onTriggerExtractAll}
            onRunCompare={props.onRunCompare}
            onToggleReviewPane={() => props.onTogglePane("review")}
            onOpenCopilot={props.onOpenCopilot}
            onToggleLock={props.onToggleLock ? () => void props.onToggleLock?.(!isLocked) : undefined}
            onToggleNotes={props.onToggleNotes}
            onToggleAllSections={props.onToggleAllSections}
            onCopyQuoteSheet={props.onCopyQuoteSheet}
            onToggleSample={props.onToggleSample}
            onResetLayout={props.onResetLayout}
            onToggleNotRenewing={() => props.onVerifyStage?.(props.session.workflow_stage === "not_renewing" ? "reactivate" : "not_renewing")}
            onDeleteSession={props.onDeleteSession}
          />
        </div>
      </div>
    </header>
  );
}
