"use client";

import { useMemo } from "react";
import { Eye } from "@phosphor-icons/react";
import { MatrixCoreSection } from "../matrix/MatrixCoreSection";
import { MatrixSecondarySections } from "../matrix/MatrixSecondarySections";
import { SlotMatrixHeader } from "../matrix/SlotMatrixHeader";
import { VerificationWarningsBanner } from "../workspace/VerificationWarningsBanner";
import { resolveActiveCheckPair, resolvePairSlice } from "../workspace/pair-summary-utils";
import { SLOT_META, SLOT_ORDER, type WorkspaceLayoutProps } from "../types";

export function ViewSideBySide({
  session,
  sampleMode,
  checkPair,
  issueSortMode,
  visibleSlots,
  sectionCollapsed,
  uploadingSlot,
  extractingSlot,
  removingSlot,
  inspectedSlot,
  focusedLabel,
  onToggleSection,
  onToggleSlot,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
  onResolveWarning,
  onDeleteSession,
}: WorkspaceLayoutProps) {
  const activePair = resolveActiveCheckPair(session, checkPair);
  const pairSlice = useMemo(() => resolvePairSlice(session.comparison_summary, activePair), [session.comparison_summary, activePair]);

  const pairSlots = activePair === "existing_vs_quote"
    ? SLOT_ORDER.filter((s) => s !== "renewal_policy" && visibleSlots.includes(s))
    : activePair === "quote_vs_policy"
      ? SLOT_ORDER.filter((s) => s !== "existing_policy" && visibleSlots.includes(s))
      : visibleSlots;
  const shownSlots = pairSlots.length > 0 ? pairSlots : visibleSlots.length > 0 ? visibleSlots : SLOT_ORDER;
  const hiddenSlots = SLOT_ORDER.filter((s) => !shownSlots.includes(s));
  const openWarnings = session.open_warnings || [];
  const gridTemplateColumns = `210px repeat(${shownSlots.length}, minmax(220px, 1fr))`;

  return (
    <div className="space-y-2.5">
      <VerificationWarningsBanner
        warnings={openWarnings}
        onResolve={sampleMode ? undefined : (wid, act, ref) => onResolveWarning?.(wid, act, ref)}
        onDeleteSession={sampleMode ? undefined : onDeleteSession}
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
        <div style={{ minWidth: `${210 + shownSlots.length * 220}px` }}>
          <SlotMatrixHeader
            shownSlots={shownSlots}
            baselineSlot={pairSlice.baseSlot}
            gridTemplateColumns={gridTemplateColumns}
            documents={session.documents}
            sampleMode={sampleMode}
            uploadingSlot={uploadingSlot}
            extractingSlot={extractingSlot}
            removingSlot={removingSlot}
            inspectedSlot={inspectedSlot}
            onToggleSlot={onToggleSlot}
            onUploadFile={onUploadFile}
            onTriggerExtract={onTriggerExtract}
            onRemoveDocument={onRemoveDocument}
            onInspectPage={onInspectPage}
          />
          <MatrixCoreSection
            shownSlots={shownSlots}
            baselineSlot={pairSlice.baseSlot}
            gridTemplateColumns={gridTemplateColumns}
            documents={session.documents}
            summary={session.comparison_summary}
            mustCheckRows={pairSlice.mustCheckRows}
            propertyItemDiffs={pairSlice.propertyItemDiffs}
            perilDiffs={pairSlice.perilDiffs}
            issueSortMode={issueSortMode}
            focusedLabel={focusedLabel}
            onInspectPage={onInspectPage}
          />
          <MatrixSecondarySections
            shownSlots={shownSlots}
            gridTemplateColumns={gridTemplateColumns}
            documents={session.documents}
            fieldDiffs={pairSlice.fieldDiffs}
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
