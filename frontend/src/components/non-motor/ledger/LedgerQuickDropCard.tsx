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
    <div className="space-y-2">
      {errorBanner && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/35 bg-[var(--rl-red-light)] px-3.5 py-2 text-[12px] text-[var(--rl-red)]"
        >
          <div className="flex items-center gap-2 font-semibold">
            <WarningCircle size={15} weight="fill" />
            <span>{errorBanner}</span>
          </div>
          <button type="button" onClick={onDismissError} aria-label="Dismiss error" className="rounded p-1 hover:bg-white/60 cursor-pointer">
            <X size={13} weight="bold" />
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
        className={`rounded-[var(--rl-radius-sm)] border border-dashed px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 cursor-pointer transition-all ${
          dragActive
            ? "border-[var(--rl-red)] bg-[var(--rl-red-light)]/70 scale-[1.003]"
            : "border-[var(--rl-border)] bg-[var(--rl-surface)]/75 hover:border-[var(--rl-black)] hover:bg-[var(--rl-surface)]"
        }`}
      >
        <div className="flex items-center gap-2 text-[12px]">
          {quickUploading ? (
            <Spinner size={15} className="text-[var(--rl-red)]" />
          ) : (
            <CloudArrowUp size={16} weight="bold" className="text-[var(--rl-red)]" />
          )}
          <span className="font-semibold text-[var(--rl-text-strong)]">
            {quickUploading
              ? "Creating renewal tracker(s) & starting Gemini Vision…"
              : "Drop Existing Policy PDF(s) anywhere here to initiate a deal"}
          </span>
        </div>
        <span className="text-[11px] font-mono text-[var(--rl-text-muted)]">
          Auto Policy No. · Duplicate Guard · Flexible Expiry
        </span>
      </div>
    </div>
  );
}
