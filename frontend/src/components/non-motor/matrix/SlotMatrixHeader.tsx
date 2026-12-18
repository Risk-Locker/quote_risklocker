"use client";

import { useRef } from "react";
import { ArrowsClockwise, DownloadSimple, EyeSlash, FilePdf, SpinnerGap, Trash, UploadSimple } from "@phosphor-icons/react";
import { API_BASE } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  type NonMotorDocumentDetail,
  type NonMotorPdfInspectOptions,
  type NonMotorSlotKey,
} from "../types";
import { ExtractionDoneBadge } from "../workspace/progress-primitives";

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function SlotHeaderCell({
  sessionId,
  slot,
  isBaseline,
  compact,
  document,
  sampleMode,
  uploading,
  extractingRequest,
  removing,
  isInspected,
  canHide,
  onHideSlot,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
}: {
  sessionId: string;
  slot: NonMotorSlotKey;
  isBaseline: boolean;
  compact: boolean;
  document: NonMotorDocumentDetail | null;
  sampleMode: boolean;
  uploading: boolean;
  extractingRequest: boolean;
  removing: boolean;
  isInspected: boolean;
  canHide: boolean;
  onHideSlot: () => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const meta = SLOT_META[slot];
  const isExtracting = document?.extraction_status === "extracting" || extractingRequest;
  const rev = document?.revision_number ?? 1;

  return (
    <div className={`${compact ? "px-2 py-2" : "px-3.5 py-2.5"} border-l border-[var(--rl-border)]/70 min-w-0 space-y-1.5 ${isInspected ? "bg-[#f8f9fa]" : "bg-white"}`}>
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onUploadFile(slot, file);
          e.target.value = "";
        }}
      />

      <div className="flex items-center justify-between gap-1 min-w-0">
        <div className="flex items-center gap-1 min-w-0">
          <span className="font-mono text-[10px] font-bold text-[var(--rl-text-muted)] shrink-0">{meta.step}</span>
          <span className="text-[12px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate" title={meta.label}>
            {meta.shortLabel}
          </span>
          {isBaseline && (
            <span className="rounded-[3px] bg-[var(--rl-black)] px-1 py-0.2 text-[9px] font-bold uppercase text-white shrink-0">
              Master
            </span>
          )}
          {rev > 1 && (
            <span className="rounded-[3px] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-1 py-0.2 font-mono text-[9px] font-semibold text-[var(--rl-text-strong)] shrink-0">
              Rev {rev}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {!compact && document && (
            <Badge variant={document.extraction_status === "ready" ? "success" : document.extraction_status === "failed" ? "danger" : "warning"}>
              {document.extraction_status === "ready" ? "Ready" : document.extraction_status === "failed" ? "Failed" : isExtracting ? "Reading" : "Uploaded"}
            </Badge>
          )}
          {compact && document && (
            <span
              title={document.extraction_status}
              className={`h-2 w-2 rounded-full ${
                document.extraction_status === "ready"
                  ? "bg-emerald-500"
                  : document.extraction_status === "failed"
                    ? "bg-[var(--rl-red)]"
                    : "bg-amber-500 animate-pulse"
              }`}
            />
          )}
          {canHide && (
            <button type="button" onClick={onHideSlot} aria-label={`Hide ${meta.label} column`} title={`Hide ${meta.label}`} className="rounded-[4px] p-0.5 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer">
              <EyeSlash size={12} weight="bold" />
            </button>
          )}
        </div>
      </div>

      {document ? (
        <div className="space-y-1">
          {!compact && (
            <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--rl-text-muted)] min-w-0">
              <span className="truncate font-medium text-[var(--rl-text-strong)]" title={document.original_filename}>{document.original_filename}</span>
              <span className="font-mono text-[10px] shrink-0 tabular-nums">
                {document.page_count}p · {formatBytes(document.file_size_bytes)}
              </span>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-1 text-[10.5px]">
            {!compact && document.extraction_status === "ready" && <ExtractionDoneBadge doc={document} />}
            {!sampleMode && (
              <>
                <button
                  type="button"
                  disabled={uploading}
                  onClick={() => inputRef.current?.click()}
                  title="Replace PDF"
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                >
                  <UploadSimple size={11} weight="bold" />
                  {!compact && "Replace"}
                </button>
                <button
                  type="button"
                  disabled={isExtracting}
                  onClick={() => onTriggerExtract(slot)}
                  title="Re-Read PDF"
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                >
                  {isExtracting ? <SpinnerGap size={11} className="animate-spin" /> : <ArrowsClockwise size={11} weight="bold" />}
                  {!compact && (isExtracting ? "Reading…" : "Re-Read")}
                </button>
                <button
                  type="button"
                  onClick={() => onInspectPage(slot, 1)}
                  title="Inspect PDF"
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                >
                  <FilePdf size={11} weight="bold" className="text-[var(--rl-red)]" />
                  {!compact && "PDF"}
                </button>
                <a
                  href={`${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf/annotated?download=1`}
                  download={`highlighted_${document.original_filename}`}
                  title="Download PDF with highlighted differences"
                  aria-label={`Download highlighted ${meta.label} PDF`}
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
                >
                  <DownloadSimple size={11} weight="bold" />
                </a>
                <button
                  type="button"
                  disabled={removing}
                  onClick={() => onRemoveDocument(slot)}
                  aria-label={`Remove ${meta.label}`}
                  title={`Remove ${meta.label}`}
                  className="rounded-[4px] p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"
                >
                  <Trash size={12} weight="bold" />
                </button>
              </>
            )}
          </div>
          {isExtracting && document.extraction_meta?.progress?.stage_label && (
            <div className="flex items-center gap-1.5 text-[10px] font-mono text-[var(--rl-text-muted)]">
              <Spinner size={10} className="text-[var(--rl-red)]" />
              <span className="truncate">{document.extraction_meta.progress.stage_label}</span>
            </div>
          )}
        </div>
      ) : (
        <button
          type="button"
          disabled={sampleMode || uploading}
          onClick={() => inputRef.current?.click()}
          className="w-full rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-1.5 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] hover:bg-white transition-colors cursor-pointer disabled:opacity-50"
        >
          {uploading ? "Uploading…" : compact ? "+ Upload" : `+ Upload ${meta.shortLabel} PDF`}
        </button>
      )}
    </div>
  );
}

export function SlotMatrixHeader({
  sessionId,
  shownSlots,
  baselineSlot,
  gridTemplateColumns,
  compactNonBase = false,
  documents,
  sampleMode,
  uploadingSlot,
  extractingSlot,
  removingSlot,
  inspectedSlot,
  onToggleSlot,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
}: {
  sessionId: string;
  shownSlots: NonMotorSlotKey[];
  baselineSlot: NonMotorSlotKey;
  gridTemplateColumns: string;
  compactNonBase?: boolean;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  sampleMode: boolean;
  uploadingSlot: NonMotorSlotKey | null;
  extractingSlot: NonMotorSlotKey | null;
  removingSlot: NonMotorSlotKey | null;
  inspectedSlot: NonMotorSlotKey;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  return (
    <div style={{ gridTemplateColumns }} className="grid sticky top-0 z-10 border-b border-[var(--rl-border)] bg-white">
      <div className="px-3.5 py-2.5 flex flex-col justify-between bg-[#f8f9fa]">
        <span className="font-mono text-[10.5px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-muted)]">
          Schedule Field
        </span>
        <span className="text-[11px] text-[var(--rl-text-muted)]">Click value or p.X to highlight</span>
      </div>
      {shownSlots.map((slot) => (
        <SlotHeaderCell
          key={slot}
          sessionId={sessionId}
          slot={slot}
          isBaseline={slot === baselineSlot}
          compact={compactNonBase && slot !== baselineSlot}
          document={documents[slot]}
          sampleMode={sampleMode}
          uploading={uploadingSlot === slot}
          extractingRequest={extractingSlot === slot}
          removing={removingSlot === slot}
          isInspected={inspectedSlot === slot}
          canHide={shownSlots.length > 1}
          onHideSlot={() => onToggleSlot(slot)}
          onUploadFile={onUploadFile}
          onTriggerExtract={onTriggerExtract}
          onRemoveDocument={onRemoveDocument}
          onInspectPage={onInspectPage}
        />
      ))}
    </div>
  );
}
