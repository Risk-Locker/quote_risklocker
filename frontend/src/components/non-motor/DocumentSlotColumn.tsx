"use client";

import { useRef, useState } from "react";
import {
  ArrowsClockwise,
  CloudArrowUp,
  Eye,
  EyeSlash,
  FilePdf,
  Sparkle,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Spinner } from "@/components/ui/spinner";
import { DocumentSlotSections } from "./DocumentSlotSections";
import { ExtractionDoneBadge, SlotProgressCard } from "./NonMotorProgressBanner";
import {
  SLOT_META,
  type NonMotorDocumentDetail,
  type NonMotorSlotKey,
} from "./types";

type DocumentSlotColumnProps = {
  slot: NonMotorSlotKey;
  document: NonMotorDocumentDetail | null;
  uploading: boolean;
  extractingRequest: boolean;
  removing: boolean;
  isInspected: boolean;
  highlightedLabel?: string | null;
  sectionCollapsed?: Record<string, boolean>;
  onToggleSection?: (key: string) => void;
  onHideSlot?: () => void;
  onHoverLabel?: (label: string | null) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onTriggerExtract: (slot: NonMotorSlotKey) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
};

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentSlotColumn({
  slot,
  document,
  uploading,
  extractingRequest,
  removing,
  isInspected,
  highlightedLabel,
  sectionCollapsed,
  onToggleSection,
  onHideSlot,
  onHoverLabel,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
}: DocumentSlotColumnProps) {
  const meta = SLOT_META[slot];
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [confirmRemoveOpen, setConfirmRemoveOpen] = useState(false);

  function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    onUploadFile(slot, files[0]);
  }

  const isExtracting = document?.extraction_status === "extracting" || extractingRequest;

  return (
    <div
      className={`flex flex-col rounded-[var(--rl-radius)] border bg-[var(--rl-surface)] shadow-card overflow-hidden transition-all ${
        isInspected ? "border-[var(--rl-black)] ring-1 ring-[var(--rl-black)]/10" : "border-[var(--rl-border)]"
      }`}
    >
      <div className={`h-1.5 w-full ${meta.accentBar}`} />

      <div className="px-3.5 py-2.5 border-b border-[var(--rl-border)] bg-[var(--rl-surface)]">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-[11px] font-bold text-[var(--rl-text-muted)]">{meta.step}</span>
              <h2 className="text-[14.5px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate">
                {meta.label}
              </h2>
            </div>
            <p className="text-[11.5px] text-[var(--rl-text-muted)] mt-0.5">{meta.subtitle}</p>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {document ? (
              <div className="flex flex-col items-end gap-0.5">
                <Badge
                  variant={
                    document.extraction_status === "ready"
                      ? "success"
                      : document.extraction_status === "failed"
                        ? "danger"
                        : document.extraction_status === "extracting"
                          ? "warning"
                          : "default"
                  }
                >
                  {document.extraction_status === "ready"
                    ? "Ready"
                    : document.extraction_status === "extracting"
                      ? "Reading…"
                      : document.extraction_status === "failed"
                        ? "Failed"
                        : "Uploaded"}
                </Badge>
                {document.extraction_status === "ready" && <ExtractionDoneBadge doc={document} />}
              </div>
            ) : (
              <span className={`inline-flex items-center rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[11px] font-semibold ${meta.pillClass}`}>
                Empty
              </span>
            )}
            {onHideSlot && (
              <button
                type="button"
                onClick={onHideSlot}
                title={`Hide ${meta.label} column`}
                className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
              >
                <EyeSlash size={14} weight="bold" />
              </button>
            )}
          </div>
        </div>
      </div>

      <input
        ref={fileInputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = "";
        }}
      />

      <div className="flex-1 p-3 space-y-2.5 bg-[var(--rl-bg)]/45">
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
              handleFiles(e.dataTransfer.files);
            }}
            className={`group rounded-[var(--rl-radius)] border-2 border-dashed p-6 text-center transition-all cursor-pointer select-none ${
              dragActive
                ? "border-[var(--rl-red)] bg-[var(--rl-red-light)] scale-[0.99]"
                : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-black)] hover:shadow-sm"
            }`}
          >
            <div className="mx-auto grid size-10 place-items-center rounded-full bg-[var(--rl-bg)] border border-[var(--rl-border)] text-[var(--rl-text-strong)]">
              <CloudArrowUp size={20} weight="bold" />
            </div>
            <div className="mt-2.5 text-[13px] font-bold text-[var(--rl-text-strong)]">Upload {meta.label} PDF</div>
            <p className="mt-1 text-[11.5px] text-[var(--rl-text-muted)]">
              Drop any policy schedule or quotation PDF here.
            </p>
            <div className="mt-2.5">
              <span className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-1 text-[11.5px] font-semibold text-[var(--rl-text-strong)] group-hover:bg-[var(--rl-black)] group-hover:text-white transition-colors">
                Browse File
              </span>
            </div>
          </div>
        ) : (
          <>
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-2.5 space-y-2">
              <div className="flex items-start gap-2 min-w-0">
                <FilePdf size={17} weight="fill" className="text-[var(--rl-red)] shrink-0 mt-0.5" />
                <div className="min-w-0 flex-1">
                  <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate" title={document.original_filename}>
                    {document.original_filename}
                  </div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[10.5px] text-[var(--rl-text-muted)]">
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

              <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-[var(--rl-border)]">
                <Button
                  type="button"
                  size="sm"
                  variant={isInspected ? "primary" : "secondary"}
                  icon={<Eye size={13} weight="bold" />}
                  onClick={() => onInspectPage(slot, 1)}
                >
                  View PDF
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={document.extraction_status === "ready" ? "secondary" : "primary"}
                  loading={isExtracting}
                  icon={<Sparkle size={13} weight="bold" />}
                  onClick={() => onTriggerExtract(slot)}
                >
                  {document.extraction_status === "ready" ? "Re-Extract" : "Extract"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={isExtracting || uploading}
                  icon={<ArrowsClockwise size={13} weight="bold" />}
                  onClick={() => fileInputRef.current?.click()}
                >
                  Replace
                </Button>
                <button
                  type="button"
                  disabled={isExtracting || removing}
                  onClick={() => setConfirmRemoveOpen(true)}
                  title="Remove document from this column"
                  className="ml-auto rounded-[var(--rl-radius-sm)] p-1.5 text-[var(--rl-text-muted)] hover:bg-[var(--rl-red-light)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40"
                >
                  <Trash size={14} weight="bold" />
                </button>
              </div>
            </div>

            {isExtracting ? (
              <SlotProgressCard document={document} />
            ) : document.extraction_status === "failed" ? (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] p-3 space-y-2">
                <div className="flex items-center gap-1.5 text-[12px] font-bold text-[var(--rl-red)]">
                  <WarningCircle size={15} weight="fill" />
                  Extraction Failed
                </div>
                <p className="text-[11.5px] text-[var(--rl-text-strong)] break-words">
                  {document.extraction_error || "AI could not read this PDF."}
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="danger"
                  loading={extractingRequest}
                  onClick={() => onTriggerExtract(slot)}
                >
                  Retry Extraction
                </Button>
              </div>
            ) : document.extraction_status === "uploaded" ? (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 text-center space-y-2">
                <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">Ready to Extract</div>
                <p className="text-[11.5px] text-[var(--rl-text-muted)]">
                  Read all {document.page_count} pages (usually ~{Math.max(18, Math.min(80, 14 + document.page_count * 3))}s).
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  loading={extractingRequest}
                  icon={<Sparkle size={13} weight="bold" />}
                  onClick={() => onTriggerExtract(slot)}
                >
                  Start Extraction
                </Button>
              </div>
            ) : (
              <DocumentSlotSections
                slot={slot}
                document={document}
                highlightedLabel={highlightedLabel}
                sectionCollapsed={sectionCollapsed}
                onToggleSection={onToggleSection}
                onHoverLabel={onHoverLabel}
                onInspectPage={onInspectPage}
              />
            )}
          </>
        )}
      </div>

      <ConfirmDialog
        open={confirmRemoveOpen}
        onOpenChange={setConfirmRemoveOpen}
        title={`Remove ${meta.label} PDF?`}
        message="This removes the uploaded PDF and its extracted output from this column. You can upload another PDF anytime."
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
