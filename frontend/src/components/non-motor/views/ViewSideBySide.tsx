"use client";

import { useMemo, useRef, useState } from "react";
import { ArrowsClockwise, Checks, Eye, FilePdf, Play, SpinnerGap, Stop, TextAa, UploadSimple, WarningCircle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { MatrixCoreSection } from "../matrix/MatrixCoreSection";
import { MatrixSecondarySections } from "../matrix/MatrixSecondarySections";
import { SlotMatrixHeader } from "../matrix/SlotMatrixHeader";
import { VerificationWarningsBanner } from "../workspace/VerificationWarningsBanner";
import { SLOT_META, SLOT_ORDER, type NonMotorSlotKey, type WorkspaceLayoutProps } from "../types";

function EmptyOrPendingSlotsRow({
  session,
  shownSlots,
  gridTemplateColumns,
  sampleMode,
  locked,
  uploadingSlot,
  smartUploading,
  extractingSlot,
  cancellingSlot,
  onUploadFile,
  onSmartUploadFiles,
  onTriggerExtract,
  onCancelExtract,
  onInspectPage,
}: Pick<
  WorkspaceLayoutProps,
  | "session"
  | "sampleMode"
  | "uploadingSlot"
  | "smartUploading"
  | "extractingSlot"
  | "cancellingSlot"
  | "onUploadFile"
  | "onSmartUploadFiles"
  | "onTriggerExtract"
  | "onCancelExtract"
  | "onInspectPage"
> & {
  shownSlots: NonMotorSlotKey[];
  gridTemplateColumns: string;
  locked: boolean;
}) {
  const slotInputRefs = useRef<Record<NonMotorSlotKey, HTMLInputElement | null>>({
    existing_policy: null,
    renewal_quotation: null,
    renewal_policy: null,
  });
  const smartInputRef = useRef<HTMLInputElement | null>(null);
  const [dragSlot, setDragSlot] = useState<NonMotorSlotKey | null>(null);
  const [smartDrag, setSmartDrag] = useState(false);

  return (
    <div data-testid="nm-three-slot-canvas" className="divide-y divide-[var(--rl-border)]">
      <div style={{ gridTemplateColumns }} className="grid bg-white">
        <div className="px-3.5 py-5 bg-[#fafafa] flex flex-col justify-center gap-1">
          <span className="text-[11px] font-bold uppercase tracking-[0.05em] text-[var(--rl-text-strong)]">
            3 Simple Slots
          </span>
          <span className="text-[11px] text-[var(--rl-text-muted)] leading-snug">
            Drop 1 PDF anytime — AI starts reading immediately in the background.
          </span>
        </div>

        {shownSlots.map((slot) => {
          const meta = SLOT_META[slot];
          const doc = session.documents[slot];
          const st = doc?.extraction_status;
          const isExtracting = st === "extracting" || extractingSlot === slot;
          const isQueued = String(doc?.extraction_meta?.progress?.stage || "").toLowerCase() === "queued";
          const pct = Math.max(6, Math.min(98, doc?.extraction_meta?.progress?.progress_pct ?? 12));
          const isDrag = dragSlot === slot;

          return (
            <div
              key={slot}
              onDragOver={(e) => {
                if (sampleMode || locked || isExtracting) return;
                e.preventDefault();
                setDragSlot(slot);
              }}
              onDragLeave={() => setDragSlot(null)}
              onDrop={(e) => {
                if (sampleMode || locked || isExtracting) return;
                e.preventDefault();
                setDragSlot(null);
                const file = Array.from(e.dataTransfer.files || []).find(
                  (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"),
                );
                if (file) onUploadFile(slot, file);
              }}
              className={`border-l border-[var(--rl-border)]/70 p-4 flex flex-col items-center justify-center text-center gap-2.5 min-h-[168px] transition-colors ${
                isDrag ? "bg-[#f0f1f4] ring-2 ring-inset ring-[var(--rl-black)]" : "bg-white"
              }`}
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

              {!doc ? (
                <>
                  <div className="flex h-9 w-9 items-center justify-center rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[#fafafa] text-[var(--rl-text-muted)]">
                    <UploadSimple size={17} weight="bold" />
                  </div>
                  <div className="space-y-0.5">
                    <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">
                      {meta.label}
                    </div>
                    <div className="text-[11px] text-[var(--rl-text-muted)]">{meta.subtitle}</div>
                  </div>
                  <Button
                    size="sm"
                    variant={slot === "existing_policy" ? "primary" : "secondary"}
                    loading={uploadingSlot === slot}
                    disabled={sampleMode || locked}
                    onClick={() => slotInputRefs.current[slot]?.click()}
                  >
                    + Upload PDF
                  </Button>
                </>
              ) : isExtracting ? (
                <>
                  <SpinnerGap size={22} weight="bold" className="animate-spin text-[var(--rl-red)]" />
                  <div className="space-y-0.5 max-w-full">
                    <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate max-w-[210px]" title={doc.original_filename}>
                      {isQueued ? "Queued — waiting turn…" : `Reading PDF (${pct}%)…`}
                    </div>
                    <div className="text-[11px] text-[var(--rl-text-muted)]">
                      {doc.extraction_meta?.progress?.stage_label || "You can safely leave this page."}
                    </div>
                  </div>
                  <div className="h-1.5 w-full max-w-[180px] rounded-full bg-[var(--rl-border)]/70 overflow-hidden">
                    <div className="h-full rounded-full bg-[var(--rl-red)] transition-all duration-300" style={{ width: `${isQueued ? 8 : pct}%` }} />
                  </div>
                  {onCancelExtract && !sampleMode && (
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={cancellingSlot === slot}
                      icon={<Stop size={11} weight="fill" />}
                      onClick={() => onCancelExtract(slot)}
                    >
                      Cancel
                    </Button>
                  )}
                </>
              ) : st === "failed" ? (
                <>
                  <WarningCircle size={22} weight="fill" className="text-[var(--rl-red)]" />
                  <div className="space-y-0.5 max-w-full">
                    <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">Could not finish reading</div>
                    <div className="text-[11px] text-[var(--rl-red)] line-clamp-2 max-w-[220px]">
                      {doc.extraction_error || "Please retry reading this PDF."}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant="primary"
                    icon={<ArrowsClockwise size={12} weight="bold" />}
                    onClick={() => onTriggerExtract(slot)}
                  >
                    Retry
                  </Button>
                </>
              ) : (
                <>
                  <FilePdf size={22} weight="fill" className="text-[var(--rl-red)]" />
                  <div className="space-y-0.5 max-w-full">
                    <div className="text-[12px] font-bold text-[var(--rl-text-strong)] truncate max-w-[210px]" title={doc.original_filename}>
                      {doc.original_filename}
                    </div>
                    <div className="text-[11px] text-[var(--rl-text-muted)]">
                      {doc.extraction_meta?.placement?.reason || "Uploaded — ready to read with AI."}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="primary"
                      icon={<Play size={11} weight="fill" />}
                      onClick={() => onTriggerExtract(slot)}
                    >
                      Read PDF
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => onInspectPage(slot, 1)}
                    >
                      View
                    </Button>
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>

      {!sampleMode && !locked && onSmartUploadFiles && (
        <div
          onDragOver={(e) => { e.preventDefault(); setSmartDrag(true); }}
          onDragLeave={() => setSmartDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setSmartDrag(false);
            const dropped = Array.from(e.dataTransfer.files || []).filter(
              (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"),
            );
            if (dropped.length > 0) onSmartUploadFiles(dropped);
          }}
          className={`flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-[11.5px] transition-colors ${
            smartDrag ? "bg-[#f0f1f4]" : "bg-[#fafafa]"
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
              if (files.length > 0) onSmartUploadFiles(files);
              e.target.value = "";
            }}
          />
          <span className="text-[var(--rl-text-muted)]">
            {smartUploading
              ? "Sorting and starting AI readers…"
              : "Or drop 2–3 mixed PDFs together here to auto-place into empty slots and start reading."}
          </span>
          <Button
            size="sm"
            variant="secondary"
            loading={smartUploading}
            icon={<UploadSimple size={12} weight="bold" />}
            onClick={() => smartInputRef.current?.click()}
          >
            Auto-Place 2–3 PDFs
          </Button>
        </div>
      )}
    </div>
  );
}

export function ViewSideBySide({
  session,
  sampleMode,
  matrixDisplayMode,
  checkPair,
  issueSortMode,
  visibleSlots,
  sectionCollapsed,
  allCollapsed = false,
  collapseAllNonce = 0,
  uploadingSlot,
  smartUploading,
  extractingSlot,
  cancellingSlot,
  removingSlot,
  inspectedSlot,
  focusedLabel,
  scrollTargetKey,
  scrollTargetNonce,
  onSetMatrixDisplayMode,
  onSetCheckPair,
  onSetIssueSortMode,
  onToggleSection,
  onToggleSlot,
  onUploadFile,
  onSmartUploadFiles,
  onSwapSlot,
  onTriggerExtract,
  onCancelExtract,
  onRemoveDocument,
  onInspectPage,
  onResolveWarning,
  onDeleteSession,
  onPatchRowOverride,
  onSaveDiscoveredClass,
  mutatingOverride,
}: WorkspaceLayoutProps) {
  const shownSlots = visibleSlots.length > 0 ? visibleSlots : SLOT_ORDER;
  const hiddenSlots = SLOT_ORDER.filter((s) => !shownSlots.includes(s));
  const openWarnings = session.open_warnings || [];
  const summary = session.comparison_summary;
  const baselineSlot: NonMotorSlotKey = summary?.base_slot || "existing_policy";
  const hasBaselineDoc = Boolean(session.documents.existing_policy);
  const canTogglePolicyCompare = Boolean(
    session.documents.renewal_quotation?.extraction_status === "ready" &&
    session.documents.renewal_policy?.extraction_status === "ready" &&
    summary?.pair_views?.quote_vs_policy,
  );

  const isCheckMode = matrixDisplayMode === "check" && hasBaselineDoc;
  const gridTemplateColumns = useMemo(() => {
    if (!isCheckMode) {
      return `minmax(124px, 150px) repeat(${shownSlots.length}, minmax(150px, 1fr))`;
    }
    const slotTracks = shownSlots
      .map((s) => (s === baselineSlot ? "minmax(150px, 1.35fr)" : "minmax(126px, 0.95fr)"))
      .join(" ");
    return `minmax(120px, 148px) ${slotTracks}`;
  }, [isCheckMode, shownSlots, baselineSlot]);

  const tableMinWidth = useMemo(() => {
    if (!isCheckMode) return 124 + shownSlots.length * 150;
    return 120 + shownSlots.reduce((sum, s) => sum + (s === baselineSlot ? 150 : 126), 0);
  }, [isCheckMode, shownSlots, baselineSlot]);

  const showMatrixRows = sampleMode || session.ready_count > 0;
  const blueprintFieldKeys = useMemo(() => {
    const keys = new Set<string>();
    for (const sec of summary?.blueprint_sections || []) {
      for (const row of sec.rows || []) {
        if (row.field_key) keys.add(row.field_key.toLowerCase());
      }
    }
    return keys;
  }, [summary?.blueprint_sections]);

  return (
    <div className="h-full min-h-0 flex flex-col gap-2">
      <div className="shrink-0">
        <VerificationWarningsBanner
          warnings={openWarnings}
          onResolve={sampleMode ? undefined : (wid, act, ref) => onResolveWarning?.(wid, act, ref)}
          onDeleteSession={sampleMode ? undefined : onDeleteSession}
          onSaveDiscoveredClass={sampleMode ? undefined : onSaveDiscoveredClass}
        />
      </div>

      {(showMatrixRows || hiddenSlots.length > 0) && (
        <div
          data-testid="nm-matrix-controls"
          className="shrink-0 flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] px-2.5 py-1.5"
        >
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            {showMatrixRows && (
              <>
                <div
                  role="group"
                  aria-label="Filter fields"
                  className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5 text-[10.5px]"
                >
                  {([
                    { key: "issues_first", label: "Problems First" },
                    { key: "issues_only", label: "Problems Only" },
                    { key: "all_order", label: "All" },
                  ] as const).map((m) => (
                    <button
                      key={m.key}
                      type="button"
                      onClick={() => onSetIssueSortMode(m.key)}
                      className={`rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap shrink-0 ${
                        issueSortMode === m.key ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>

                <div
                  role="group"
                  aria-label="Side-by-Side display mode"
                  className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5 text-[10.5px]"
                >
                  <button
                    type="button"
                    onClick={() => onSetMatrixDisplayMode("check")}
                    className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap shrink-0 ${
                      matrixDisplayMode === "check" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    <Checks size={11} weight="bold" className="shrink-0" />
                    Checkmarks
                  </button>
                  <button
                    type="button"
                    onClick={() => onSetMatrixDisplayMode("values")}
                    className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap shrink-0 ${
                      matrixDisplayMode === "values" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    <TextAa size={11} weight="bold" className="shrink-0" />
                    Side-by-Side Text
                  </button>
                </div>

                {canTogglePolicyCompare && (
                  <div
                    role="group"
                    aria-label="Compare 03 Renewal Policy against"
                    className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5 text-[10.5px]"
                  >
                    <span className="px-1.5 text-[10px] font-semibold text-[var(--rl-text-muted)] whitespace-nowrap">
                      03 vs:
                    </span>
                    <button
                      type="button"
                      onClick={() => onSetCheckPair("all")}
                      className={`rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap ${
                        checkPair !== "quote_vs_policy" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                      }`}
                    >
                      Master Key
                    </button>
                    <button
                      type="button"
                      onClick={() => onSetCheckPair("quote_vs_policy")}
                      className={`rounded-[4px] px-1.5 py-0.5 font-semibold cursor-pointer whitespace-nowrap ${
                        checkPair === "quote_vs_policy" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                      }`}
                    >
                      Quote
                    </button>
                  </div>
                )}
              </>
            )}
          </div>

          {hiddenSlots.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--rl-text-muted)]">
              <span>Hidden:</span>
              {hiddenSlots.map((slot) => (
                <button
                  key={slot}
                  type="button"
                  onClick={() => onToggleSlot(slot)}
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                >
                  <Eye size={11} weight="bold" />
                  Show {SLOT_META[slot].shortLabel}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex-1 min-h-0 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-auto overscroll-contain scroll-pt-[84px]">
        <div style={{ minWidth: `${tableMinWidth}px` }}>
          <SlotMatrixHeader
            sessionId={session.id}
            shownSlots={shownSlots}
            baselineSlot={baselineSlot}
            gridTemplateColumns={gridTemplateColumns}
            compactNonBase={isCheckMode}
            documents={session.documents}
            sampleMode={sampleMode}
            uploadingSlot={uploadingSlot}
            extractingSlot={extractingSlot}
            cancellingSlot={cancellingSlot}
            removingSlot={removingSlot}
            locked={Boolean(session.final_locked_at)}
            inspectedSlot={inspectedSlot}
            onToggleSlot={onToggleSlot}
            onUploadFile={onUploadFile}
            onSwapSlot={onSwapSlot}
            onTriggerExtract={onTriggerExtract}
            onCancelExtract={onCancelExtract}
            onRemoveDocument={onRemoveDocument}
            onInspectPage={onInspectPage}
          />

          {showMatrixRows ? (
            <>
              <MatrixCoreSection
                shownSlots={shownSlots}
                baselineSlot={baselineSlot}
                gridTemplateColumns={gridTemplateColumns}
                displayMode={isCheckMode ? "check" : "values"}
                checkPair={checkPair}
                hasBaselineDoc={hasBaselineDoc}
                documents={session.documents}
                summary={summary}
                mustCheckRows={summary?.must_check_rows || []}
                propertyItemDiffs={summary?.property_item_diffs || []}
                perilDiffs={summary?.peril_diffs || []}
                issueSortMode={issueSortMode}
                focusedLabel={focusedLabel}
                scrollTargetKey={scrollTargetKey}
                scrollTargetNonce={scrollTargetNonce}
                allCollapsed={allCollapsed}
                collapseAllNonce={collapseAllNonce}
                locked={Boolean(session.final_locked_at)}
                busy={Boolean(mutatingOverride)}
                onInspectPage={onInspectPage}
                onPatchRowOverride={sampleMode ? undefined : onPatchRowOverride}
              />
              <MatrixSecondarySections
                shownSlots={shownSlots}
                gridTemplateColumns={gridTemplateColumns}
                displayMode={isCheckMode ? "check" : "values"}
                documents={session.documents}
                summary={summary}
                fieldDiffs={summary?.field_diffs || []}
                blueprintFieldKeys={blueprintFieldKeys}
                sectionCollapsed={sectionCollapsed}
                issueSortMode={issueSortMode}
                sampleMode={sampleMode}
                extractingSlot={extractingSlot}
                onToggleSection={onToggleSection}
                onInspectPage={onInspectPage}
                onTriggerExtract={onTriggerExtract}
              />
            </>
          ) : (
            <EmptyOrPendingSlotsRow
              session={session}
              shownSlots={shownSlots}
              gridTemplateColumns={gridTemplateColumns}
              sampleMode={sampleMode}
              locked={Boolean(session.final_locked_at)}
              uploadingSlot={uploadingSlot}
              smartUploading={smartUploading}
              extractingSlot={extractingSlot}
              cancellingSlot={cancellingSlot}
              onUploadFile={onUploadFile}
              onSmartUploadFiles={onSmartUploadFiles}
              onTriggerExtract={onTriggerExtract}
              onCancelExtract={onCancelExtract}
              onInspectPage={onInspectPage}
            />
          )}
        </div>
      </div>
    </div>
  );
}
