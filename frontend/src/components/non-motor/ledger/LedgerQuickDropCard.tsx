"use client";

import type { RefObject } from "react";
import { CloudArrowUp, WarningCircle, X } from "@phosphor-icons/react";
import { Spinner } from "@/components/ui/spinner";

interface LedgerQuickDropCardProps {
  quickUploading: boolean;
  dragActive: boolean;
  errorBanner: string | null;
  quickDropInputRef: RefObject<HTMLInputElement | null>;
  onDragActiveChange: (active: boolean) => void;
  onDropFiles: (files: FileList | null) => void;
  onDismissError: () => void;
}

export function LedgerQuickDropCard({
  quickUploading,
  dragActive,
  errorBanner,
  quickDropInputRef,
  onDragActiveChange,
  onDropFiles,
  onDismissError,
}: LedgerQuickDropCardProps) {
  return (
    <div className="space-y-2.5">
      {errorBanner && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/35 bg-[var(--rl-red-light)] px-3.5 py-2.5 text-[12.5px] text-[var(--rl-red)]"
        >
          <div className="flex items-center gap-2 font-semibold">
            <WarningCircle size={16} weight="fill" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={onDismissError}
            aria-label="Dismiss error"
            className="rounded p-1 hover:bg-white/60 cursor-pointer"
          >
            <X size={14} weight="bold" />
          </button>
        </div>
      )}

      <div
        onDragOver={(e) => {
          e.preventDefault();
          onDragActiveChange(true);
        }}
        onDragLeave={() => onDragActiveChange(false)}
        onDrop={(e) => {
          e.preventDefault();
          onDragActiveChange(false);
          onDropFiles(e.dataTransfer.files);
        }}
        onClick={() => !quickUploading && quickDropInputRef.current?.click()}
        className={`rounded-[var(--rl-radius)] border-2 border-dashed px-4 py-3 flex flex-wrap items-center justify-between gap-3 cursor-pointer transition-colors ${
          dragActive
            ? "border-[var(--rl-red)] bg-[var(--rl-red-light)]/60"
            : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-black)]"
        }`}
      >
        <div className="flex items-center gap-2.5 text-[12.5px]">
          {quickUploading ? (
            <Spinner size={18} className="text-[var(--rl-red)]" />
          ) : (
            <CloudArrowUp size={19} weight="bold" className="text-[var(--rl-text-strong)]" />
          )}
          <span className="font-semibold text-[var(--rl-text-strong)]">
            {quickUploading
              ? "Creating ledger deal(s) & starting Vision extraction…"
              : "Drop Existing Policy PDF(s) here to create a Policy-No-anchored Ledger deal automatically"}
          </span>
        </div>
        <span className="text-[11px] font-mono text-[var(--rl-text-muted)]">
          Detects Policy / Cert No. · Checks Duplicates · Tracks Flexible Expiry
        </span>
      </div>
    </div>
  );
}
