"use client";

import { useMemo } from "react";
import { Eye, UploadSimple } from "@phosphor-icons/react";
import { MatrixCoreSection } from "../matrix/MatrixCoreSection";
import { MatrixSecondarySections } from "../matrix/MatrixSecondarySections";
import { SlotMatrixHeader } from "../matrix/SlotMatrixHeader";
import { DocumentPlacementStage } from "../workspace/DocumentPlacementStage";
import { VerificationWarningsBanner } from "../workspace/VerificationWarningsBanner";
import { SLOT_META, SLOT_ORDER, type WorkspaceLayoutProps } from "../types";

export function ViewSideBySide({
  session,
  sampleMode,
  matrixDisplayMode,
  issueSortMode,
  visibleSlots,
  sectionCollapsed,
  uploadingSlot,
  smartUploading,
  swappingSlot,
  extractingSlot,
  extractingAll,
  cancellingSlot,
  removingSlot,
  inspectedSlot,
  focusedLabel,
  scrollTargetKey,
  scrollTargetNonce,
  placementOpen,
  onSetPlacementOpen,
  onToggleSection,
  onToggleSlot,
  onUploadFile,
  onSmartUploadFiles,
  onSwapSlot,
  onTriggerExtract,
  onTriggerExtractAll,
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

  const isCheckMode = matrixDisplayMode === "check";
  const gridTemplateColumns = useMemo(() => {
    if (!isCheckMode) {
      return `minmax(120px, 144px) repeat(${shownSlots.length}, minmax(144px, 1fr))`;
    }
    const slotTracks = shownSlots
      .map((s) => (s === "existing_policy" ? "minmax(150px, 1.45fr)" : "minmax(108px, 0.78fr)"))
      .join(" ");
    return `minmax(116px, 144px) ${slotTracks}`;
  }, [isCheckMode, shownSlots]);

  const tableMinWidth = useMemo(() => {
    if (!isCheckMode) return 120 + shownSlots.length * 144;
    return 116 + shownSlots.reduce((sum, s) => sum + (s === "existing_policy" ? 150 : 108), 0);
  }, [isCheckMode, shownSlots]);

  const hasPendingDocs = SLOT_ORDER.some((s) => {
    const st = session.documents[s]?.extraction_status;
    return st === "uploaded" || st === "failed";
  });
  const showPlacement = !sampleMode && (session.ready_count === 0 || hasPendingDocs || Boolean(placementOpen));
  const showMatrix = sampleMode || session.ready_count > 0;

  const rootClass = showPlacement
    ? "h-full min-h-0 overflow-y-auto overscroll-contain pr-0.5 space-y-2.5"
    : "h-full min-h-0 flex flex-col gap-2";

  const matrixWrapperClass = showPlacement
    ? "max-h-[65dvh] min-h-[380px] rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-auto overscroll-contain scroll-pt-[84px]"
    : "flex-1 min-h-0 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-auto overscroll-contain scroll-pt-[84px]";

  return (
    <div className={rootClass}>
      <div className="shrink-0">
        <VerificationWarningsBanner
          warnings={openWarnings}
          onResolve={sampleMode ? undefined : (wid, act, ref) => onResolveWarning?.(wid, act, ref)}
          onDeleteSession={sampleMode ? undefined : onDeleteSession}
          onSaveDiscoveredClass={sampleMode ? undefined : onSaveDiscoveredClass}
        />
      </div>

      {showPlacement ? (
        <DocumentPlacementStage
          session={session}
          sampleMode={sampleMode}
          smartUploading={smartUploading}
          uploadingSlot={uploadingSlot}
          swappingSlot={swappingSlot}
          extractingAll={extractingAll}
          removingSlot={removingSlot}
          locked={Boolean(session.final_locked_at)}
          onSmartUploadFiles={onSmartUploadFiles}
          onUploadFile={onUploadFile}
          onSwapSlot={onSwapSlot}
          onRemoveDocument={onRemoveDocument}
          onInspectPage={onInspectPage}
          onTriggerExtractAll={onTriggerExtractAll}
          onClose={onSetPlacementOpen ? () => onSetPlacementOpen(false) : undefined}
        />
      ) : !sampleMode && onSetPlacementOpen ? (
        <div className="shrink-0 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => onSetPlacementOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-[var(--rl-text-muted)] hover:border-[var(--rl-black)] hover:text-[var(--rl-text-strong)] cursor-pointer"
          >
            <UploadSimple size={12} weight="bold" />
            Add or Swap PDFs
          </button>
          {hiddenSlots.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-[var(--rl-text-muted)]">
              <span>Hidden:</span>
              {hiddenSlots.map((slot) => (
                <button
                  key={slot}
                  type="button"
                  onClick={() => onToggleSlot(slot)}
                  className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-0.5 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                >
                  <Eye size={11} weight="bold" />
                  Show {SLOT_META[slot].shortLabel}
                </button>
              ))}
            </div>
          )}
        </div>
      ) : null}

      {showMatrix && (
        <div className={matrixWrapperClass}>
          <div style={{ minWidth: `${tableMinWidth}px` }}>
            <SlotMatrixHeader
              sessionId={session.id}
              shownSlots={shownSlots}
              baselineSlot="existing_policy"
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
            <MatrixCoreSection
              shownSlots={shownSlots}
              baselineSlot="existing_policy"
              gridTemplateColumns={gridTemplateColumns}
              displayMode={matrixDisplayMode}
              documents={session.documents}
              summary={summary}
              mustCheckRows={summary?.must_check_rows || []}
              propertyItemDiffs={summary?.property_item_diffs || []}
              perilDiffs={summary?.peril_diffs || []}
              issueSortMode={issueSortMode}
              focusedLabel={focusedLabel}
              scrollTargetKey={scrollTargetKey}
              scrollTargetNonce={scrollTargetNonce}
              locked={Boolean(session.final_locked_at)}
              busy={Boolean(mutatingOverride)}
              onInspectPage={onInspectPage}
              onPatchRowOverride={sampleMode ? undefined : onPatchRowOverride}
            />
            <MatrixSecondarySections
              shownSlots={shownSlots}
              gridTemplateColumns={gridTemplateColumns}
              displayMode={matrixDisplayMode}
              documents={session.documents}
              summary={summary}
              fieldDiffs={summary?.field_diffs || []}
              sectionCollapsed={sectionCollapsed}
              issueSortMode={issueSortMode}
              sampleMode={sampleMode}
              extractingSlot={extractingSlot}
              onToggleSection={onToggleSection}
              onInspectPage={onInspectPage}
              onTriggerExtract={onTriggerExtract}
            />
          </div>
        </div>
      )}
    </div>
  );
}
