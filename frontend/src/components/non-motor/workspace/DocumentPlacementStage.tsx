"use client";

import { useRef, useState } from "react";
import { ArrowsLeftRight, CheckCircle, FilePdf, Sparkle, SpinnerGap, Trash, UploadSimple, WarningCircle } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SLOT_META, SLOT_ORDER, type NonMotorSessionDetail, type NonMotorSlotKey } from "../types";

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentPlacementStage({
  session,
  sampleMode,
  smartUploading = false,
  uploadingSlot,
  swappingSlot,
  extractingAll = false,
  removingSlot,
  locked = false,
  onSmartUploadFiles,
  onUploadFile,
  onSwapSlot,
  onRemoveDocument,
  onInspectPage,
  onTriggerExtractAll,
  onClose,
}: {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  smartUploading?: boolean;
  uploadingSlot: NonMotorSlotKey | null;
  swappingSlot?: NonMotorSlotKey | null;
  extractingAll?: boolean;
  removingSlot: NonMotorSlotKey | null;
  locked?: boolean;
  onSmartUploadFiles?: (files: File[]) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onSwapSlot?: (fromSlot: NonMotorSlotKey, toSlot: NonMotorSlotKey) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onTriggerExtractAll?: (options?: { skipTriage?: boolean; onlyUnextracted?: boolean }) => void;
  onClose?: () => void;
}) {
  const smartInputRef = useRef<HTMLInputElement | null>(null);
  const slotInputRefs = useRef<Record<NonMotorSlotKey, HTMLInputElement | null>>({
    existing_policy: null,
    renewal_quotation: null,
    renewal_policy: null,
  });
  const [dragOver, setDragOver] = useState(false);

  const pendingDocs = SLOT_ORDER.filter((s) => {
    const st = session.documents[s]?.extraction_status;
    return st === "uploaded" || st === "failed";
  });
  const anyExtracting = SLOT_ORDER.some((s) => session.documents[s]?.extraction_status === "extracting");
  const canClose = Boolean(onClose && session.ready_count > 0);

  return (
    <div
      data-testid="nm-placement-stage"
      className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            {session.ready_count === 0 ? "Upload Your Policy PDFs" : "Add or Rearrange Policy PDFs"}
          </h2>
          <p className="text-[12.5px] text-[var(--rl-text-muted)]">
            Drop 1, 2, or all 3 PDFs below — we&apos;ll place each one into its box. Double-check the boxes, then click <strong>Extract with AI</strong>.
          </p>
        </div>
        {canClose && (
          <Button size="sm" variant="ghost" onClick={onClose}>
            Done
          </Button>
        )}
      </div>

      {!sampleMode && !locked && (
        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const dropped = Array.from(e.dataTransfer.files || []).filter(
              (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"),
            );
            if (dropped.length > 0) onSmartUploadFiles?.(dropped);
          }}
          className={`flex flex-wrap items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border-2 border-dashed px-4 py-3.5 transition-colors ${
            dragOver ? "border-[var(--rl-black)] bg-[#f4f5f7]" : "border-[var(--rl-border)] bg-[#fafafa]"
          }`}
        >
          <input
            ref={smartInputRef}
            type="file"
            accept="application/pdf,.pdf"
            multiple
            className="hidden"
            onChange={(e) => {
              const files = Array.from(e.target.files || []);
              if (files.length > 0) onSmartUploadFiles?.(files);
              e.target.value = "";
            }}
          />
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="flex h-9 w-9 items-center justify-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] shrink-0">
              {smartUploading ? <SpinnerGap size={18} className="animate-spin text-[var(--rl-red)]" /> : <UploadSimple size={18} weight="bold" />}
            </div>
            <div className="min-w-0">
              <div className="text-[13px] font-semibold text-[var(--rl-text-strong)]">
                {smartUploading ? "Sorting your PDFs into the right boxes…" : "Drop 1, 2, or all 3 PDFs together"}
              </div>
              <div className="text-[11.5px] text-[var(--rl-text-muted)]">
                Or upload one by one into any box below. Nothing runs until you click Extract with AI.
              </div>
            </div>
          </div>
          <Button
            size="sm"
            variant="secondary"
            loading={smartUploading}
            icon={<UploadSimple size={13} weight="bold" />}
            onClick={() => smartInputRef.current?.click()}
          >
            Choose PDFs
          </Button>
        </div>
      )}

      <div className="grid gap-3 md:grid-cols-3">
        {SLOT_ORDER.map((slot) => {
          const meta = SLOT_META[slot];
          const doc = session.documents[slot];
          const isUploading = uploadingSlot === slot;
          const isSwapping = swappingSlot === slot;
          const isRemoving = removingSlot === slot;
          const status = doc?.extraction_status;
          const reason = doc?.extraction_meta?.placement?.reason;

          return (
            <div
              key={slot}
              data-testid={`nm-placement-card-${slot}`}
              className="flex flex-col justify-between rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-3.5 gap-3"
            >
              <input
                ref={(el) => { slotInputRefs.current[slot] = el; }}
                type="file"
                accept="application/pdf,.pdf"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) onUploadFile(slot, file);
                  e.target.value = "";
                }}
              />

              <div className="space-y-2 min-w-0">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="font-mono text-[10.5px] font-bold text-[var(--rl-text-muted)]">{meta.step}</span>
                    <span className="text-[13px] font-bold text-[var(--rl-text-strong)] truncate">{meta.label}</span>
                  </div>
                  {doc && (
                    <Badge
                      variant={
                        status === "ready" ? "success" : status === "failed" ? "danger" : status === "extracting" ? "warning" : "default"
                      }
                    >
                      {status === "ready" ? "Ready" : status === "failed" ? "Failed" : status === "extracting" ? "Reading…" : "Waiting"}
                    </Badge>
                  )}
                </div>

                {doc ? (
                  <div className="space-y-1.5">
                    <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)]/70 bg-[#fafafa] px-2.5 py-2">
                      <FilePdf size={16} weight="fill" className="text-[var(--rl-red)] shrink-0 mt-0.5" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12px] font-semibold text-[var(--rl-text-strong)]" title={doc.original_filename}>
                          {doc.original_filename}
                        </div>
                        <div className="text-[10.5px] font-mono text-[var(--rl-text-muted)]">
                          {doc.page_count}p · {formatBytes(doc.file_size_bytes)}
                        </div>
                      </div>
                    </div>
                    {reason && status === "uploaded" && (
                      <p className="text-[11px] text-[var(--rl-text-muted)] leading-snug">{reason}</p>
                    )}
                    {status === "ready" && (
                      <p className="inline-flex items-center gap-1 text-[11px] font-medium text-[#15803d]">
                        <CheckCircle size={12} weight="fill" /> Extracted
                      </p>
                    )}
                    {status === "failed" && (
                      <p className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--rl-red)]">
                        <WarningCircle size={12} weight="fill" /> {doc.extraction_error || "Needs retry"}
                      </p>
                    )}
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={sampleMode || locked || isUploading}
                    onClick={() => slotInputRefs.current[slot]?.click()}
                    className="w-full rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[#fafafa] px-3 py-5 text-[12px] font-semibold text-[var(--rl-text-muted)] hover:border-[var(--rl-black)] hover:text-[var(--rl-text-strong)] hover:bg-white transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {isUploading ? "Uploading…" : `+ Upload ${meta.shortLabel} PDF`}
                  </button>
                )}
              </div>

              {doc && !sampleMode && (
                <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-[var(--rl-border)]/70">
                  <button
                    type="button"
                    onClick={() => onInspectPage(slot, 1)}
                    className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                  >
                    <FilePdf size={12} weight="bold" className="text-[var(--rl-red)]" /> View
                  </button>
                  {onSwapSlot && !locked && (
                    <label className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[11px] font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]">
                      <ArrowsLeftRight size={11} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
                      <select
                        aria-label={`Move ${meta.label} PDF to another box`}
                        disabled={isSwapping || status === "extracting"}
                        value={slot}
                        onChange={(e) => onSwapSlot(slot, e.target.value as NonMotorSlotKey)}
                        className="bg-transparent text-[11px] font-semibold focus:outline-none cursor-pointer"
                      >
                        {SLOT_ORDER.map((target) => (
                          <option key={target} value={target}>
                            {target === slot ? `In ${SLOT_META[target].step}` : `Move → ${SLOT_META[target].step} ${SLOT_META[target].shortLabel}`}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {!locked && (
                    <>
                      <button
                        type="button"
                        disabled={isUploading}
                        onClick={() => slotInputRefs.current[slot]?.click()}
                        className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-1 text-[11px] font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer disabled:opacity-50"
                      >
                        Replace
                      </button>
                      <button
                        type="button"
                        disabled={isRemoving}
                        aria-label={`Remove ${meta.label} PDF`}
                        onClick={() => onRemoveDocument(slot)}
                        className="ml-auto rounded-[4px] p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-50"
                      >
                        <Trash size={13} weight="bold" />
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {!sampleMode && !locked && pendingDocs.length > 0 && onTriggerExtractAll && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] px-4 py-3">
          <div className="text-[12px] text-[var(--rl-text)]">
            <strong>{pendingDocs.length} PDF{pendingDocs.length === 1 ? "" : "s"} ready to read.</strong>{" "}
            <span className="text-[var(--rl-text-muted)]">
              Double-check each box above, then start reading. You can safely switch to other policies while it runs.
            </span>
          </div>
          <Button
            size="md"
            variant="primary"
            loading={extractingAll}
            disabled={anyExtracting}
            icon={<Sparkle size={14} weight="fill" />}
            onClick={() => onTriggerExtractAll({ onlyUnextracted: true })}
          >
            Extract with AI ({pendingDocs.length} PDF{pendingDocs.length === 1 ? "" : "s"})
          </Button>
        </div>
      )}
    </div>
  );
}
