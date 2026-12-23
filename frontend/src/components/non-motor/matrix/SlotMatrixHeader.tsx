"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowsClockwise, ArrowsLeftRight, DotsThree, DownloadSimple, EyeSlash, FilePdf, Play, Stop, Trash, UploadSimple, WarningCircle } from "@phosphor-icons/react";
import { API_BASE } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorDocumentDetail,
  type NonMotorPdfInspectOptions,
  type NonMotorSlotKey,
} from "../types";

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
  cancelling = false,
  removing,
  locked = false,
  isInspected,
  canHide,
  onHideSlot,
  onUploadFile,
  onSwapSlot,
  onTriggerExtract,
  onCancelExtract,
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
  cancelling?: boolean;
  removing: boolean;
  locked?: boolean;
  isInspected: boolean;
  canHide: boolean;
  onHideSlot: () => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onSwapSlot?: (fromSlot: NonMotorSlotKey, toSlot: NonMotorSlotKey) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onCancelExtract?: (slot: NonMotorSlotKey) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [confirmRemoveOpen, setConfirmRemoveOpen] = useState(false);
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setMenuOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);
  const meta = SLOT_META[slot];
  const isExtracting = document?.extraction_status === "extracting" || extractingRequest;
  const isUploaded = document?.extraction_status === "uploaded" && !extractingRequest;
  const isFailed = document?.extraction_status === "failed" && !extractingRequest;
  const progressPct = Math.max(6, Math.min(98, document?.extraction_meta?.progress?.progress_pct ?? 12));
  const isQueued = String(document?.extraction_meta?.progress?.stage || "").toLowerCase() === "queued";
  const rev = document?.revision_number ?? 1;
  const canDrop = !sampleMode && !locked && !uploading && !isExtracting;

  return (
    <div
      data-testid={`nm-slot-header-${slot}`}
      onDragOver={(e) => {
        if (!canDrop) return;
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        if (!canDrop) return;
        e.preventDefault();
        setDragOver(false);
        const file = Array.from(e.dataTransfer.files || []).find(
          (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"),
        );
        if (file) onUploadFile(slot, file);
      }}
      className={`${compact ? "px-2.5 py-2" : "px-3 py-2.5"} border-l border-[var(--rl-border)]/70 min-w-0 space-y-1.5 transition-colors ${
        dragOver ? "bg-[#f0f1f4] ring-2 ring-inset ring-[var(--rl-black)]" : isInspected ? "bg-[#f8f9fa]" : "bg-white"
      }`}
    >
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

      <div className="flex items-center justify-between gap-1.5 min-w-0">
        <div className="flex items-center gap-1 min-w-0">
          <span className="font-mono text-[10px] font-bold text-[var(--rl-text-muted)] shrink-0">{meta.step}</span>
          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate" title={meta.label}>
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
        {document && (
          <Badge variant={document.extraction_status === "ready" ? "success" : document.extraction_status === "failed" ? "danger" : "warning"}>
            {document.extraction_status === "ready" ? "Ready" : document.extraction_status === "failed" ? "Failed" : isExtracting ? "Reading" : "Waiting"}
          </Badge>
        )}
      </div>

      {document ? (
        <div className="space-y-1 min-w-0">
          <div className={`flex ${compact ? "flex-col items-start" : "flex-wrap items-center justify-between"} gap-1 min-w-0`}>
            <span className={`truncate text-[11px] font-medium text-[var(--rl-text-muted)] ${compact ? "w-full" : "min-w-0 flex-1"}`} title={`${document.original_filename} (${document.page_count}p · ${formatBytes(document.file_size_bytes)})`}>
              {document.original_filename}
            </span>
            {!sampleMode && (
              <div className="relative flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => onInspectPage(slot, 1)}
                  title="View PDF"
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer whitespace-nowrap shrink-0"
                >
                  <FilePdf size={11} weight="bold" className="text-[var(--rl-red)] shrink-0" />
                  PDF
                </button>
                <button
                  type="button"
                  onClick={() => setMenuOpen((v) => !v)}
                  aria-label={`${meta.label} actions`}
                  aria-expanded={menuOpen}
                  aria-haspopup="menu"
                  title={`${meta.label} options`}
                  className="inline-flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[4px] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                >
                  <DotsThree size={14} weight="bold" />
                </button>
                {menuOpen && (
                  <>
                    <div className="fixed inset-0 z-30" onClick={() => setMenuOpen(false)} />
                    <div role="menu" className="absolute right-0 top-full z-40 mt-1 max-h-[65dvh] w-52 overflow-y-auto overscroll-contain rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white py-1 shadow-[var(--rl-shadow-lift)] text-[11.5px]">
                      <div className="px-3 py-1 text-[10px] font-mono text-[var(--rl-text-muted)] border-b border-[var(--rl-border)]/60">
                        {document.page_count}p · {formatBytes(document.file_size_bytes)}
                      </div>
                      <button
                        type="button"
                        disabled={isExtracting || locked}
                        onClick={() => { setMenuOpen(false); onTriggerExtract(slot); }}
                        className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
                      >
                        <ArrowsClockwise size={12} weight="bold" />
                        Re-detect
                      </button>
                      <button
                        type="button"
                        disabled={isExtracting || locked}
                        onClick={() => { setMenuOpen(false); onTriggerExtract(slot, { skipTriage: true }); }}
                        className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
                      >
                        <ArrowsClockwise size={12} weight="bold" />
                        Deep Re-detect All Pages
                      </button>
                      {onSwapSlot && !locked && (
                        <div className="border-t border-[var(--rl-border)]/60 mt-1 pt-1">
                          {SLOT_ORDER.filter((t) => t !== slot).map((target) => (
                            <button
                              key={target}
                              type="button"
                              disabled={isExtracting}
                              onClick={() => { setMenuOpen(false); onSwapSlot(slot, target); }}
                              className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
                            >
                              <ArrowsLeftRight size={12} weight="bold" />
                              Move / Swap → {SLOT_META[target].step} {SLOT_META[target].shortLabel}
                            </button>
                          ))}
                        </div>
                      )}
                      <div className="border-t border-[var(--rl-border)]/60 mt-1 pt-1">
                        <button
                          type="button"
                          disabled={uploading || locked}
                          onClick={() => { setMenuOpen(false); inputRef.current?.click(); }}
                          className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] disabled:opacity-45 cursor-pointer"
                        >
                          <UploadSimple size={12} weight="bold" />
                          Replace PDF
                        </button>
                        <a
                          href={`${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf/annotated?download=1`}
                          download={`highlighted_${document.original_filename}`}
                          onClick={() => setMenuOpen(false)}
                          className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)]"
                        >
                          <DownloadSimple size={12} weight="bold" />
                          Download Highlighted
                        </a>
                        {canHide && (
                          <button
                            type="button"
                            onClick={() => { setMenuOpen(false); onHideSlot(); }}
                            className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                          >
                            <EyeSlash size={12} weight="bold" />
                            Hide Column
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={removing || locked}
                          onClick={() => { setMenuOpen(false); setConfirmRemoveOpen(true); }}
                          className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-red)] hover:bg-[var(--rl-red-light)] disabled:opacity-45 cursor-pointer"
                        >
                          <Trash size={12} weight="bold" />
                          Remove PDF
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
          {isExtracting && (
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-1.5 text-[10px] text-[var(--rl-text-muted)]">
                <span className="inline-flex items-center gap-1 min-w-0 truncate">
                  <Spinner size={10} className="text-[var(--rl-red)] shrink-0" />
                  <span className="truncate font-medium tabular-nums">
                    {isQueued ? "Queued…" : `Reading ${progressPct}%`}
                  </span>
                </span>
                {!sampleMode && onCancelExtract && (
                  <button
                    type="button"
                    disabled={cancelling}
                    onClick={() => onCancelExtract(slot)}
                    className="inline-flex items-center gap-0.5 rounded-[3px] border border-[var(--rl-red)]/40 bg-white px-1.5 py-0.2 text-[9.5px] font-semibold text-[var(--rl-red)] hover:bg-[var(--rl-red-light)] cursor-pointer disabled:opacity-50 shrink-0"
                  >
                    <Stop size={8} weight="fill" />
                    {cancelling ? "…" : "Cancel"}
                  </button>
                )}
              </div>
              <div className="h-1 w-full rounded-full bg-[var(--rl-border)]/70 overflow-hidden">
                <div className="h-full rounded-full bg-[var(--rl-red)] transition-all duration-300" style={{ width: `${isQueued ? 8 : progressPct}%` }} />
              </div>
            </div>
          )}
          {!sampleMode && !locked && (isUploaded || isFailed) && (
            <div className="flex items-center justify-between gap-1.5 pt-0.5">
              {isFailed ? (
                <span className="inline-flex items-center gap-1 min-w-0 truncate text-[10px] font-medium text-[var(--rl-red)]" title={document.extraction_error || "Needs retry"}>
                  <WarningCircle size={11} weight="fill" className="shrink-0" />
                  <span className="truncate">{document.extraction_error || "Needs retry"}</span>
                </span>
              ) : (
                <span className="text-[10px] text-[var(--rl-text-muted)] truncate">Not read yet</span>
              )}
              <button
                type="button"
                onClick={() => onTriggerExtract(slot)}
                className={`inline-flex items-center gap-1 rounded-[4px] border px-1.5 py-0.5 text-[10px] font-semibold whitespace-nowrap shrink-0 cursor-pointer ${
                  isFailed
                    ? "border-[var(--rl-red)]/50 bg-[#fef2f2] text-[var(--rl-red)] hover:border-[var(--rl-red)]"
                    : "border-[var(--rl-black)] bg-[var(--rl-black)] text-white hover:opacity-90"
                }`}
              >
                {isFailed ? <ArrowsClockwise size={10} weight="bold" /> : <Play size={9} weight="fill" />}
                {isFailed ? "Retry" : "Read PDF"}
              </button>
            </div>
          )}
        </div>
      ) : (
        <button
          type="button"
          disabled={sampleMode || uploading || locked}
          title={`Upload ${meta.label} (or drag & drop PDF here)`}
          onClick={() => inputRef.current?.click()}
          className="w-full rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] hover:bg-white transition-colors cursor-pointer disabled:opacity-50 whitespace-nowrap"
        >
          {uploading ? "Uploading…" : compact ? "+ Upload" : `+ Upload ${meta.shortLabel}`}
        </button>
      )}
      <ConfirmDialog
        open={confirmRemoveOpen}
        onOpenChange={setConfirmRemoveOpen}
        title={`Remove ${meta.label} PDF?`}
        message={
          document
            ? `This moves "${document.original_filename}" to Non-Motor Trash and resets the comparison. You can restore it anytime from Trash.`
            : undefined
        }
        confirmLabel="Remove PDF"
        loading={removing}
        onConfirm={() => {
          setConfirmRemoveOpen(false);
          onRemoveDocument(slot);
        }}
      />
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
  cancellingSlot = null,
  removingSlot,
  locked = false,
  inspectedSlot,
  onToggleSlot,
  onUploadFile,
  onSwapSlot,
  onTriggerExtract,
  onCancelExtract,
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
  cancellingSlot?: NonMotorSlotKey | null;
  removingSlot: NonMotorSlotKey | null;
  locked?: boolean;
  inspectedSlot: NonMotorSlotKey;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onSwapSlot?: (fromSlot: NonMotorSlotKey, toSlot: NonMotorSlotKey) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onCancelExtract?: (slot: NonMotorSlotKey) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  return (
    <div style={{ gridTemplateColumns }} className="grid sticky top-0 z-20 border-b border-[var(--rl-border)] bg-white shadow-[0_1px_0_var(--rl-border)]">
      <div className="px-3.5 py-2.5 flex flex-col justify-between bg-[#f8f9fa]">
        <span className="font-mono text-[10.5px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-muted)]">
          Schedule Field
        </span>
        <span className="text-[11px] text-[var(--rl-text-muted)]">Click any row to view in PDF</span>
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
          cancelling={cancellingSlot === slot}
          removing={removingSlot === slot}
          locked={locked}
          isInspected={inspectedSlot === slot}
          canHide={shownSlots.length > 1}
          onHideSlot={() => onToggleSlot(slot)}
          onUploadFile={onUploadFile}
          onSwapSlot={onSwapSlot}
          onTriggerExtract={onTriggerExtract}
          onCancelExtract={onCancelExtract}
          onRemoveDocument={onRemoveDocument}
          onInspectPage={onInspectPage}
        />
      ))}
    </div>
  );
}
