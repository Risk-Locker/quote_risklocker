"use client";

import { useMemo } from "react";
import { Eye } from "@phosphor-icons/react";
import { MatrixCoreSection } from "../matrix/MatrixCoreSection";
import { MatrixSecondarySections } from "../matrix/MatrixSecondarySections";
import { SlotMatrixHeader } from "../matrix/SlotMatrixHeader";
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
  extractingSlot,
  removingSlot,
  inspectedSlot,
  focusedLabel,
  scrollTargetKey,
  scrollTargetNonce,
  onToggleSection,
  onToggleSlot,
  onUploadFile,
  onTriggerExtract,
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
      return `156px repeat(${shownSlots.length}, minmax(176px, 1fr))`;
    }
    return `152px repeat(${shownSlots.length}, minmax(176px, 1fr))`;
  }, [isCheckMode, shownSlots]);

  const tableMinWidth = useMemo(() => {
    if (!isCheckMode) return 156 + shownSlots.length * 176;
    return 152 + shownSlots.length * 176;
  }, [isCheckMode, shownSlots]);

  return (
    <div className="space-y-2.5">
      <VerificationWarningsBanner
        warnings={openWarnings}
        onResolve={sampleMode ? undefined : (wid, act, ref) => onResolveWarning?.(wid, act, ref)}
        onDeleteSession={sampleMode ? undefined : onDeleteSession}
        onSaveDiscoveredClass={sampleMode ? undefined : onSaveDiscoveredClass}
      />

      {hiddenSlots.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-white px-3 py-1.5 text-[11.5px] text-[var(--rl-text-muted)]">
          <span>Hidden columns:</span>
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

      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-x-auto">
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
            removingSlot={removingSlot}
            locked={Boolean(session.final_locked_at)}
            inspectedSlot={inspectedSlot}
            onToggleSlot={onToggleSlot}
            onUploadFile={onUploadFile}
            onTriggerExtract={onTriggerExtract}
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
    </div>
  );
}
