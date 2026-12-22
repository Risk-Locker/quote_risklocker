"use client";

import Link from "next/link";
import type { Route } from "next";
import { useEffect, useState } from "react";
import {
  ArrowCounterClockwise,
  ArrowsClockwise,
  ArrowsInSimple,
  ArrowsOutSimple,
  Copy,
  DotsThree,
  Eye,
  Lock,
  LockOpen,
  NotePencil,
  Prohibit,
  Robot,
  Sparkle,
  Trash,
  UploadSimple,
} from "@phosphor-icons/react";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

type ToolbarOverflowMenuProps = {
  sampleMode: boolean;
  uploadedCount?: number;
  readyCount?: number;
  isLocked?: boolean;
  anyExtracting?: boolean;
  runningCompare?: boolean;
  comparisonReady?: boolean;
  reviewOpen?: boolean;
  canCopyQuoteSheet: boolean;
  notesOpen?: boolean;
  hasNotes?: boolean;
  allCollapsed?: boolean;
  isNotRenewing?: boolean;
  deletingSession?: boolean;
  placementOpen?: boolean;
  onTogglePlacement?: () => void;
  onTriggerExtractAll?: (options?: { skipTriage?: boolean; onlyUnextracted?: boolean }) => void;
  onRunCompare?: () => void;
  onToggleReviewPane?: () => void;
  onOpenCopilot?: () => void;
  onToggleLock?: () => void;
  onToggleNotes?: () => void;
  onToggleAllSections?: () => void;
  onCopyQuoteSheet?: () => void;
  onToggleSample: () => void;
  onResetLayout: () => void;
  onToggleNotRenewing?: () => void;
  onDeleteSession?: () => void;
};

export function ToolbarOverflowMenu({
  sampleMode,
  uploadedCount = 0,
  readyCount = 0,
  isLocked = false,
  anyExtracting = false,
  runningCompare = false,
  comparisonReady = false,
  reviewOpen = false,
  canCopyQuoteSheet,
  notesOpen = false,
  hasNotes = false,
  allCollapsed = false,
  isNotRenewing = false,
  deletingSession = false,
  placementOpen = false,
  onTogglePlacement,
  onTriggerExtractAll,
  onRunCompare,
  onToggleReviewPane,
  onOpenCopilot,
  onToggleLock,
  onToggleNotes,
  onToggleAllSections,
  onCopyQuoteSheet,
  onToggleSample,
  onResetLayout,
  onToggleNotRenewing,
  onDeleteSession,
}: ToolbarOverflowMenuProps) {
  const [open, setOpen] = useState(false);
  const [confirmTrashOpen, setConfirmTrashOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title="More actions"
        aria-label="More workspace actions"
        aria-expanded={open}
        aria-haspopup="menu"
        className="inline-flex h-8 w-8 items-center justify-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text)] hover:border-[var(--rl-black)] cursor-pointer"
      >
        <DotsThree size={17} weight="bold" />
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div role="menu" className="absolute right-0 mt-1 z-40 max-h-[75dvh] w-60 overflow-y-auto overscroll-contain rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white py-1 shadow-[var(--rl-shadow-lift)] text-[12px]">
            {!sampleMode && onTogglePlacement && (
              <button
                type="button"
                onClick={() => { setOpen(false); onTogglePlacement(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <UploadSimple size={13} weight="bold" />
                {placementOpen ? "Hide PDF Upload Boxes" : "Add / Swap PDFs"}
              </button>
            )}
            {!sampleMode && uploadedCount >= 1 && onTriggerExtractAll && (
              <>
                <button
                  type="button"
                  disabled={isLocked || anyExtracting}
                  onClick={() => { setOpen(false); onTriggerExtractAll(); }}
                  className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
                >
                  <ArrowsClockwise size={13} weight="bold" />
                  Re-detect All PDFs
                </button>
                <button
                  type="button"
                  disabled={isLocked || anyExtracting}
                  onClick={() => { setOpen(false); onTriggerExtractAll({ skipTriage: true }); }}
                  className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
                >
                  <ArrowsClockwise size={13} weight="bold" />
                  Deep Re-detect All Pages
                </button>
              </>
            )}
            {!sampleMode && readyCount >= 2 && onRunCompare && (
              <button
                type="button"
                disabled={runningCompare}
                onClick={() => { setOpen(false); onRunCompare(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
              >
                <Sparkle size={13} weight="bold" />
                {comparisonReady ? "Refresh Comparison" : "Run Comparison"}
              </button>
            )}
            <div className="my-1 border-t border-[var(--rl-border)]/70" />
            {onToggleReviewPane && (
              <button
                type="button"
                onClick={() => { setOpen(false); onToggleReviewPane(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <Sparkle size={13} weight={reviewOpen ? "fill" : "bold"} />
                {reviewOpen ? "Hide AI Review Panel" : "Show AI Review Panel"}
              </button>
            )}
            {onOpenCopilot && (
              <button
                type="button"
                onClick={() => { setOpen(false); onOpenCopilot(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <Robot size={13} weight="bold" />
                Ask AI Copilot
              </button>
            )}
            {!sampleMode && onToggleLock && (
              <button
                type="button"
                onClick={() => { setOpen(false); onToggleLock(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                {isLocked ? <LockOpen size={13} weight="bold" /> : <Lock size={13} weight="bold" />}
                {isLocked ? "Unlock Final Version" : "Lock as Final"}
              </button>
            )}
            {!sampleMode && onToggleNotes && (
              <button
                type="button"
                onClick={() => { setOpen(false); onToggleNotes(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <NotePencil size={13} weight="bold" />
                {notesOpen ? "Hide Notes" : `Policy Notes${hasNotes ? " •" : ""}`}
              </button>
            )}
            {onToggleAllSections && (
              <button
                type="button"
                onClick={() => { setOpen(false); onToggleAllSections(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                {allCollapsed ? <ArrowsOutSimple size={13} weight="bold" /> : <ArrowsInSimple size={13} weight="bold" />}
                {allCollapsed ? "Expand All Sections" : "Collapse All Sections"}
              </button>
            )}
            {onCopyQuoteSheet && canCopyQuoteSheet && (
              <button
                type="button"
                onClick={() => { setOpen(false); onCopyQuoteSheet(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <Copy size={13} weight="bold" />
                Copy Quote Summary
              </button>
            )}
            <Link
              href={"/non-motor/activity" as Route}
              onClick={() => setOpen(false)}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)]"
            >
              View Background Activity
            </Link>
            <button
              type="button"
              onClick={() => { setOpen(false); onToggleSample(); }}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
            >
              <Eye size={13} weight="bold" />
              {sampleMode ? "Exit Demo Data" : "Preview Demo Data"}
            </button>
            <button
              type="button"
              onClick={() => { setOpen(false); onResetLayout(); }}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
            >
              Reset Pane Sizes
            </button>
            {!sampleMode && onToggleNotRenewing && (
              <button
                type="button"
                onClick={() => { setOpen(false); onToggleNotRenewing(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] border-t border-[var(--rl-border)]/70 mt-1 pt-2 cursor-pointer"
              >
                {isNotRenewing ? <ArrowCounterClockwise size={13} weight="bold" /> : <Prohibit size={13} weight="bold" />}
                {isNotRenewing ? "Reactivate Deal" : "Mark Not Renewing"}
              </button>
            )}
            {!sampleMode && onDeleteSession && (
              <button
                type="button"
                onClick={() => { setOpen(false); setConfirmTrashOpen(true); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-red)] hover:bg-[var(--rl-red-light)] cursor-pointer"
              >
                <Trash size={13} weight="bold" />
                Move Deal to Trash
              </button>
            )}
          </div>
        </>
      )}

      <ConfirmDialog
        open={confirmTrashOpen}
        onOpenChange={setConfirmTrashOpen}
        title="Move Deal to Non-Motor Trash?"
        message="This soft-deletes the deal and its active slot PDFs into Non-Motor Trash where they can still be restored."
        confirmLabel="Move to Trash"
        loading={deletingSession}
        onConfirm={() => {
          setConfirmTrashOpen(false);
          onDeleteSession?.();
        }}
      />
    </div>
  );
}
