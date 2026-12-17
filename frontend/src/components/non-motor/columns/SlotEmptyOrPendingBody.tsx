"use client";

import { useState, type RefObject } from "react";
import { CloudArrowUp, Sparkle, WarningCircle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_META, type NonMotorDocumentDetail, type NonMotorSlotKey } from "../types";
import { SlotProgressCard } from "../workspace/SlotProgressCard";

export function SlotEmptyOrPendingBody({
  slot,
  document,
  uploading,
  isExtracting,
  extractingRequest,
  fileInputRef,
  onFilesSelected,
  onTriggerExtract,
}: {
  slot: NonMotorSlotKey;
  document: NonMotorDocumentDetail | null;
  uploading: boolean;
  isExtracting: boolean;
  extractingRequest: boolean;
  fileInputRef: RefObject<HTMLInputElement | null>;
  onFilesSelected: (files: FileList | null) => void;
  onTriggerExtract: (slot: NonMotorSlotKey) => void;
}) {
  const [dragActive, setDragActive] = useState(false);
  const meta = SLOT_META[slot];

  return (
    <div className="lg:[grid-row:2/-1] p-3 bg-[var(--rl-bg)]/45">
      {uploading ? (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-7 text-center space-y-2">
          <Spinner size={22} className="mx-auto text-[var(--rl-red)]" />
          <div className="text-[13px] font-semibold text-[var(--rl-text-strong)]">Securing &amp; uploading PDF…</div>
          <p className="text-[11.5px] text-[var(--rl-text-muted)]">Saving to Non-Motor document vault.</p>
        </div>
      ) : !document ? (
        <div
          role="button"
          tabIndex={0}
          onClick={() => fileInputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            onFilesSelected(e.dataTransfer.files);
          }}
          className={`group rounded-[var(--rl-radius)] border-2 border-dashed p-6 text-center transition-all cursor-pointer select-none ${
            dragActive
              ? "border-[var(--rl-red)] bg-[var(--rl-red-light)] scale-[0.99]"
              : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-black)] hover:shadow-sm"
          }`}
        >
          <div className="mx-auto grid size-10 place-items-center rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] border border-[var(--rl-border)] text-[var(--rl-text-strong)]">
            <CloudArrowUp size={20} weight="bold" />
          </div>
          <div className="mt-2.5 text-[13px] font-bold text-[var(--rl-text-strong)]">Upload {meta.label} PDF</div>
          <p className="mt-1 text-[11.5px] text-[var(--rl-text-muted)]">Drop any policy schedule or quotation PDF here.</p>
          <div className="mt-2.5">
            <span className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-1 text-[11.5px] font-semibold text-[var(--rl-text-strong)] group-hover:bg-[var(--rl-black)] group-hover:text-white transition-colors">
              Browse File
            </span>
          </div>
        </div>
      ) : isExtracting ? (
        <SlotProgressCard document={document} />
      ) : document.extraction_status === "failed" ? (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-[12px] font-bold text-[var(--rl-red)]">
            <WarningCircle size={15} weight="fill" />
            Extraction Failed
          </div>
          <p className="text-[11.5px] text-[var(--rl-text-strong)] break-words">{document.extraction_error || "AI could not read this PDF."}</p>
          <Button type="button" size="sm" variant="danger" loading={extractingRequest} onClick={() => onTriggerExtract(slot)}>
            Retry Extraction
          </Button>
        </div>
      ) : (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 text-center space-y-2">
          <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">Ready to Extract</div>
          <p className="text-[11.5px] text-[var(--rl-text-muted)]">
            {document.page_count} page{document.page_count === 1 ? "" : "s"} uploaded.
          </p>
          <Button type="button" size="sm" variant="primary" loading={extractingRequest} icon={<Sparkle size={13} weight="bold" />} onClick={() => onTriggerExtract(slot)}>
            Start Extraction
          </Button>
        </div>
      )}
    </div>
  );
}
