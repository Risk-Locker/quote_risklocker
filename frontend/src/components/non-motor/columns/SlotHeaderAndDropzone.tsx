"use client";

import type { RefObject } from "react";
import { EyeSlash, FilePdf } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  type NonMotorDocumentDetail,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
  type NonMotorWorkflowStage,
} from "../types";
import { ExtractionDoneBadge } from "../workspace/progress-primitives";
import { SlotActionControls } from "./SlotActionControls";

export { SlotEmptyOrPendingBody } from "./SlotEmptyOrPendingBody";

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function getStatusBadge(doc: NonMotorDocumentDetail): { variant: "success" | "danger" | "warning" | "default"; label: string } {
  if (doc.extraction_status === "ready") return { variant: "success", label: "Ready" };
  if (doc.extraction_status === "failed") return { variant: "danger", label: "Failed" };
  if (doc.extraction_status === "extracting") return { variant: "warning", label: "Reading…" };
  return { variant: "default", label: "Uploaded" };
}

export function SlotColumnHeader({
  slot, session, document, sampleMode, uploading, isExtracting, isPartial, removing,
  verifyingStage, isInspected, fileInputRef, onFilesSelected, onHideSlot,
  onTriggerExtract, onRemoveDocument, onInspectPage, onVerifyStage, onChainNextRenewal, onCopyQuoteInputSheet,
}: {
  slot: NonMotorSlotKey;
  session: NonMotorSessionDetail;
  document: NonMotorDocumentDetail | null;
  sampleMode: boolean;
  uploading: boolean;
  isExtracting: boolean;
  isPartial: boolean;
  removing: boolean;
  verifyingStage?: boolean;
  isInspected: boolean;
  fileInputRef: RefObject<HTMLInputElement | null>;
  onFilesSelected: (files: FileList | null) => void;
  onHideSlot?: () => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onVerifyStage?: (stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) => void;
  onChainNextRenewal?: () => void;
  onCopyQuoteInputSheet?: () => void;
}) {
  const meta = SLOT_META[slot];
  const badge = document ? getStatusBadge(document) : null;

  return (
    <div className="flex flex-col border-b border-[var(--rl-border)] bg-[var(--rl-surface)]">
      <div className={`h-1.5 w-full ${meta.accentBar}`} />
      <div className="px-3.5 py-2.5 space-y-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-[11px] font-bold text-[var(--rl-text-muted)]">{meta.step}</span>
              <h2 className="text-[14.5px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate">{meta.label}</h2>
              {slot === "existing_policy" && (
                <span className="rounded bg-[var(--rl-black)] px-1.5 py-0.5 text-[9.5px] font-bold uppercase text-white">Baseline</span>
              )}
            </div>
            <p className="text-[11px] text-[var(--rl-text-muted)] mt-0.5">{meta.subtitle}</p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {document && badge ? (
              <div className="flex flex-col items-end gap-0.5">
                <Badge variant={badge.variant}>{badge.label}</Badge>
                {document.extraction_status === "ready" && <ExtractionDoneBadge doc={document} />}
              </div>
            ) : (
              <span className={`inline-flex items-center rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[11px] font-semibold ${meta.pillClass}`}>Empty</span>
            )}
            {onHideSlot && (
              <button type="button" onClick={onHideSlot} title={`Hide ${meta.label} column`} className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer">
                <EyeSlash size={14} weight="bold" />
              </button>
            )}
          </div>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => {
            onFilesSelected(e.target.files);
            e.target.value = "";
          }}
        />
        {document && (
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2 space-y-1.5">
            <div className="flex items-start gap-2 min-w-0">
              <FilePdf size={16} weight="fill" className="text-[var(--rl-red)] shrink-0 mt-0.5" />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5 min-w-0">
                  <div className="text-[12px] font-bold text-[var(--rl-text-strong)] truncate" title={document.original_filename}>
                    {document.original_filename}
                  </div>
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.2 font-mono text-[9.5px] font-bold ${
                      (document.revision_number ?? 1) > 1
                        ? "bg-amber-100 text-amber-900 border border-amber-300"
                        : "bg-[var(--rl-surface)] text-[var(--rl-text-muted)] border border-[var(--rl-border)]"
                    }`}
                  >
                    Rev {document.revision_number ?? 1}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-[var(--rl-text-muted)]">
                  <span>{document.page_count}p</span>
                  <span>·</span>
                  <span>{formatBytes(document.file_size_bytes)}</span>
                  {document.extraction_meta?.total_tokens ? (
                    <>
                      <span>·</span>
                      <span>{document.extraction_meta.total_tokens.toLocaleString()} tok</span>
                    </>
                  ) : null}
                </div>
              </div>
            </div>
            <SlotActionControls
              slot={slot} session={session} document={document} sampleMode={sampleMode} isInspected={isInspected}
              isExtracting={isExtracting} uploading={uploading} removing={removing} verifyingStage={verifyingStage}
              onReplaceClick={() => fileInputRef.current?.click()} onInspectPage={onInspectPage}
              onTriggerExtract={onTriggerExtract} onRemoveDocument={onRemoveDocument}
              onVerifyStage={onVerifyStage} onChainNextRenewal={onChainNextRenewal} onCopyQuoteInputSheet={onCopyQuoteInputSheet}
            />
            {isPartial && (
              <div className="flex items-center justify-between gap-2 rounded bg-[var(--rl-red-light)]/70 px-2 py-1 text-[10.5px] font-medium text-[var(--rl-text-strong)]">
                <span className="inline-flex items-center gap-1.5">
                  <Spinner size={12} className="text-[var(--rl-red)]" />
                  {document.extraction_meta?.progress?.stage_label || "Extracting remaining batches…"}
                </span>
                <span className="font-mono font-bold text-[var(--rl-red)]">{document.extraction_meta?.progress?.progress_pct || 50}%</span>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
