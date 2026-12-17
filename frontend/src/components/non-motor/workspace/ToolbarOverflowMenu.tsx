"use client";

import Link from "next/link";
import type { Route } from "next";
import { useState } from "react";
import {
  ArrowCounterClockwise,
  ArrowsInSimple,
  ArrowsOutSimple,
  Copy,
  Cpu,
  DotsThree,
  Eye,
  NotePencil,
  Prohibit,
  Trash,
} from "@phosphor-icons/react";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

type ToolbarOverflowMenuProps = {
  sampleMode: boolean;
  canCopyQuoteSheet: boolean;
  notesOpen?: boolean;
  hasNotes?: boolean;
  allCollapsed?: boolean;
  isNotRenewing?: boolean;
  deletingSession?: boolean;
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
  canCopyQuoteSheet,
  notesOpen = false,
  hasNotes = false,
  allCollapsed = false,
  isNotRenewing = false,
  deletingSession = false,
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
          <div className="absolute right-0 mt-1 z-40 w-56 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white py-1 shadow-[var(--rl-shadow-lift)] text-[12px]">
            {!sampleMode && onToggleNotes && (
              <button
                type="button"
                onClick={() => { setOpen(false); onToggleNotes(); }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <NotePencil size={13} weight="bold" />
                {notesOpen ? "Hide Notes" : `Session Notes${hasNotes ? " •" : ""}`}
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
                Copy Quote Input Sheet
              </button>
            )}
            <Link
              href={"/settings/ai-engine" as Route}
              onClick={() => setOpen(false)}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)]"
            >
              <Cpu size={13} weight="bold" />
              AI Fleet Monitor
            </Link>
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
