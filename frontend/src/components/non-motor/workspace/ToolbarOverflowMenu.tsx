"use client";

import { useState } from "react";
import { Copy, DotsThree, Eye } from "@phosphor-icons/react";

type ToolbarOverflowMenuProps = {
  sampleMode: boolean;
  canCopyQuoteSheet: boolean;
  onCopyQuoteSheet?: () => void;
  onToggleSample: () => void;
  onResetLayout: () => void;
};

export function ToolbarOverflowMenu({
  sampleMode,
  canCopyQuoteSheet,
  onCopyQuoteSheet,
  onToggleSample,
  onResetLayout,
}: ToolbarOverflowMenuProps) {
  const [open, setOpen] = useState(false);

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
          <div className="absolute right-0 mt-1 z-40 w-52 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white py-1 shadow-lg text-[12px]">
            {onCopyQuoteSheet && canCopyQuoteSheet && (
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onCopyQuoteSheet();
                }}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
              >
                <Copy size={13} weight="bold" />
                Copy Quote Input Sheet
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onToggleSample();
              }}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] cursor-pointer"
            >
              <Eye size={13} weight="bold" />
              {sampleMode ? "Exit Demo Data" : "Load Demo Data"}
            </button>
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onResetLayout();
              }}
              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
            >
              Reset Pane Sizes
            </button>
          </div>
        </>
      )}
    </div>
  );
}
