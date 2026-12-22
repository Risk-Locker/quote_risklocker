"use client";

import { useState } from "react";
import { ArrowCounterClockwise, ArrowsClockwise, CaretDown, Checks, FilePdf, Lock, LockOpen, Robot, ShieldCheck, SlidersHorizontal, Sparkle, TextAa } from "@phosphor-icons/react";
import { ClassBlueprintPicker } from "./ClassBlueprintPicker";
import { Button } from "@/components/ui/button";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorIssueSortMode,
  type NonMotorMatrixDisplayMode,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
  type NonMotorWorkflowStage,
} from "../types";
import { ApprovePolicyDialog } from "./ApprovePolicyDialog";
import { DealProgressStepper } from "./DealProgressStepper";
import { ToolbarIdentityGroup } from "./ToolbarIdentityGroup";
import { ToolbarOverflowMenu } from "./ToolbarOverflowMenu";
import type { NonMotorDockPaneId } from "./useNonMotorWorkspaceLayout";

export type { NonMotorDockPaneId };

type NonMotorToolbarProps = {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  matrixDisplayMode: NonMotorMatrixDisplayMode;
  issueSortMode: NonMotorIssueSortMode;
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
  onTriggerExtractAll?: (options?: { skipTriage?: boolean }) => void;
  onOpenQuickSettings?: () => void;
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

function PrimaryStageAction({
  session, sampleMode, verifyingStage, onVerifyStage, onOpenApprove,
}: Pick<NonMotorToolbarProps, "session" | "sampleMode" | "verifyingStage" | "onVerifyStage"> & { onOpenApprove: () => void }) {
  if (sampleMode || !onVerifyStage) return null;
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
  const [approveOpen, setApproveOpen] = useState(false);
  const [redetectMenuOpen, setRedetectMenuOpen] = useState(false);
  const isLocked = Boolean(props.session.final_locked_at);

  return (
    <header data-testid="nm-top-chrome" className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white px-3 py-2 shrink-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ToolbarIdentityGroup {...props} />
        <div className="flex flex-wrap items-center gap-1.5">
          <PrimaryStageAction {...props} onOpenApprove={() => setApproveOpen(true)} />
          {!props.sampleMode && props.session.uploaded_count >= 1 && props.onTriggerExtractAll && (
            <div className="relative inline-flex items-stretch">
              <Button
                size="sm"
                variant="secondary"
                disabled={isLocked || props.anyExtracting}
                loading={props.extractingAll}
                icon={<ArrowsClockwise size={12} weight="bold" />}
                onClick={() => props.onTriggerExtractAll?.()}
                className="rounded-r-none"
                title={isLocked ? "Unlock policy before re-detecting PDFs" : "Re-detect values from all uploaded PDFs"}
              >
                Re-detect All
              </Button>
              <button
                type="button"
                disabled={isLocked || props.anyExtracting || props.extractingAll}
                onClick={() => setRedetectMenuOpen((v) => !v)}
                aria-label="More Re-detect All options"
                className="inline-flex items-center rounded-r-[var(--rl-radius-sm)] border border-l-0 border-[var(--rl-border)] bg-white px-1.5 text-[var(--rl-text-strong)] hover:bg-[#f4f5f7] disabled:opacity-45 cursor-pointer"
              >
                <CaretDown size={11} weight="bold" />
              </button>
              {redetectMenuOpen && !isLocked && (
                <>
                  <div className="fixed inset-0 z-30" onClick={() => setRedetectMenuOpen(false)} />
                  <div className="absolute right-0 top-full z-40 mt-1 w-56 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white py-1 shadow-[var(--rl-shadow-lift)] text-[11.5px]">
                    <button
                      type="button"
                      onClick={() => { setRedetectMenuOpen(false); props.onTriggerExtractAll?.(); }}
                      className="w-full px-3 py-1.5 text-left hover:bg-[var(--rl-bg)] cursor-pointer"
                    >
                      <div className="font-semibold text-[var(--rl-text-strong)]">Re-detect All PDFs</div>
                      <div className="text-[10px] text-[var(--rl-text-muted)]">Fast read of key schedule pages</div>
                    </button>
                    <button
                      type="button"
                      onClick={() => { setRedetectMenuOpen(false); props.onTriggerExtractAll?.({ skipTriage: true }); }}
                      className="w-full px-3 py-1.5 text-left hover:bg-[var(--rl-bg)] border-t border-[var(--rl-border)]/60 cursor-pointer"
                    >
                      <div className="font-semibold text-[var(--rl-text-strong)]">Deep Re-detect All Pages</div>
                      <div className="text-[10px] text-[var(--rl-text-muted)]">Reads every page without skipping</div>
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
          {!props.sampleMode && props.session.ready_count >= 2 && (
            <Button size="sm" variant="secondary" loading={props.runningCompare || props.session.comparison_status === "running"} icon={<Sparkle size={12} weight="bold" />} onClick={props.onRunCompare}>
              {props.session.comparison_status === "ready" ? "Refresh Comparison" : "Run Comparison"}
            </Button>
          )}
          {props.onOpenQuickSettings && (
            <Button size="sm" variant="secondary" icon={<SlidersHorizontal size={12} weight="bold" />} onClick={props.onOpenQuickSettings}>
              Customize Checks
            </Button>
          )}
          <div className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-0.5 gap-0.5">
            <button type="button" onClick={() => props.onTogglePane("review")} className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold cursor-pointer ${props.openPanes.review ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"}`}>
              <Sparkle size={12} weight={props.openPanes.review ? "fill" : "regular"} /> Review
            </button>
            {!props.sampleMode && (
              <button type="button" onClick={() => props.onTogglePane("pdf")} className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold cursor-pointer ${props.openPanes.pdf ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"}`}>
                <FilePdf size={12} weight={props.openPanes.pdf ? "fill" : "regular"} /> PDF
              </button>
            )}
            <button type="button" onClick={props.onOpenCopilot} className="inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:bg-white cursor-pointer" title="Open Non-Motor AI Copilot">
              <Robot size={12} weight="bold" /> Copilot
            </button>
          </div>
          <ToolbarOverflowMenu
            sampleMode={props.sampleMode}
            canCopyQuoteSheet={Boolean(props.session.comparison_summary?.quote_input_sheet)}
            notesOpen={props.notesOpen}
            hasNotes={props.hasNotes}
            allCollapsed={props.allCollapsed}
            isNotRenewing={props.session.workflow_stage === "not_renewing"}
            deletingSession={props.deletingSession}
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

      <div className="flex flex-wrap items-center justify-between gap-1.5 border-t border-[var(--rl-border)]/70 pt-1.5 mt-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <div
            role="group"
            aria-label="Side-by-Side display mode"
            className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-0.5 gap-0.5"
          >
            <button
              type="button"
              onClick={() => props.onSelectMatrixDisplayMode("check")}
              title="Show Existing Policy details + simple status checkmarks"
              className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[10.5px] font-semibold transition-colors cursor-pointer ${
                props.matrixDisplayMode === "check"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <Checks size={11} weight="bold" />
              Checkmarks
            </button>
            <button
              type="button"
              onClick={() => props.onSelectMatrixDisplayMode("values")}
              title="Show exact extracted wording side by side"
              className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[10.5px] font-semibold transition-colors cursor-pointer ${
                props.matrixDisplayMode === "values"
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <TextAa size={11} weight="bold" />
              Side-by-Side Text
            </button>
          </div>

          <DealProgressStepper session={props.session} onInspectSlot={props.onInspectSlot} />
          {!props.sampleMode && props.onUpdateSessionClasses && (props.session.available_classes?.length || 0) > 0 && (
            <ClassBlueprintPicker
              availableClasses={props.session.available_classes || []}
              selectedClassIds={props.session.class_ids || []}
              locked={Boolean(props.session.final_locked_at)}
              busy={Boolean(props.mutatingOverride)}
              onSave={props.onUpdateSessionClasses}
            />
          )}
          {!props.sampleMode && props.onToggleLock && (
            <button
              type="button"
              disabled={Boolean(props.mutatingOverride)}
              onClick={() => void props.onToggleLock?.(!props.session.final_locked_at)}
              title={props.session.final_locked_at ? `Locked by ${props.session.final_locked_by || "operator"} — click to unlock (Admin)` : "Lock this comparison as the final reviewed version"}
              className={`inline-flex items-center gap-1 rounded-[4px] border px-1.5 py-0.5 text-[10.5px] font-semibold cursor-pointer disabled:opacity-50 ${
                props.session.final_locked_at
                  ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                  : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
              }`}
            >
              {props.session.final_locked_at ? <Lock size={11} weight="fill" /> : <LockOpen size={11} weight="bold" />}
              {props.session.final_locked_at ? "Locked" : "Lock as Final"}
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-0.5 gap-0.5 text-[10.5px]">
            {([
              { key: "issues_first", label: "Problems First" },
              { key: "issues_only", label: "Problems Only" },
              { key: "all_order", label: "All Fields" },
            ] as const).map((m) => (
              <button key={m.key} type="button" onClick={() => props.onSelectIssueSortMode(m.key)} className={`rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap ${props.issueSortMode === m.key ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"}`}>
                {m.label}
              </button>
            ))}
          </div>
          <div className="inline-flex items-center gap-0.5 text-[10.5px]">
            {SLOT_ORDER.map((slot) => {
              const shown = props.visibleSlots.includes(slot);
              return (
                <button key={slot} type="button" onClick={() => props.onToggleSlot(slot)} title={shown ? `Hide ${SLOT_META[slot].label}` : `Show ${SLOT_META[slot].label}`} className={`rounded-[4px] border px-1.5 py-0.5 text-[10px] font-semibold cursor-pointer ${shown ? "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)]" : "border-dashed border-[var(--rl-border)] text-[var(--rl-text-muted)] opacity-60"}`}>
                  {SLOT_META[slot].shortLabel}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <ApprovePolicyDialog
        open={approveOpen}
        onOpenChange={setApproveOpen}
        loading={Boolean(props.verifyingStage)}
        alreadyChained={Boolean(props.session.next_session_id)}
        onConfirm={(autoChain) => {
          setApproveOpen(false);
          props.onVerifyStage?.("verified_complete", { autoChainNextRenewal: autoChain });
        }}
      />
    </header>
  );
}
