"use client";

import { useState } from "react";
import { ArrowCounterClockwise, Copy, DotsThree, Eye, Prohibit, Trash } from "@phosphor-icons/react";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

type ToolbarOverflowMenuProps = {
  sampleMode: boolean;
  canCopyQuoteSheet: boolean;
  isNotRenewing?: boolean;
  deletingSession?: boolean;
  onCopyQuoteSheet?: () => void;
  onToggleSample: () => void;
  onResetLayout: () => void;
  onToggleNotRenewing?: () => void;
  onDeleteSession?: () => void;
};

export function ToolbarOverflowMenu({
  sampleMode,
  canCopyQuoteSheet,
  isNotRenewing = false,
  deletingSession = false,
  onCopyQuoteSheet,
  onToggleSample,
  onResetLayout,
  onToggleNotRenewing,
  onDeleteSession,
}: ToolbarOverflowMenuProps) {
  const [open, setOpen] = useState(false);
  const [confirmTrashOpen, setConfirmTrashOpen] = useState(false);

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title="More workspace actions"
        aria-label="More workspace actions"
        className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:border-[var(--rl-black)] cursor-pointer"
      >
        <DotsThree size={16} weight="bold" />
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div className="absolute right-0 mt-1 z-40 w-56 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white py-1 shadow-lg text-[12px]">
            {onCopyQuoteSheet && canCopyQuoteSheet && (
              <button
                type="button"
                onClick={() => { setOpen(false); onCopyQuoteSheet(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <Copy size={13} weight="bold" />
                Copy Quote Input Sheet
              </button>
            )}
            <button
              type="button"
              onClick={() => { setOpen(false); onToggleSample(); }}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
            >
              <Eye size={13} weight="bold" />
              {sampleMode ? "Exit Demo Data" : "Load Demo Data"}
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
