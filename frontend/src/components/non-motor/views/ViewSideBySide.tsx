"use client";

import { useMemo, useState } from "react";
import { Eye } from "@phosphor-icons/react";
import { countAlignedTracks } from "../columns/aligned-tracks";
import { DocumentSlotColumn } from "../columns/DocumentSlotColumn";
import { VerificationWarningsBanner } from "../workspace/VerificationWarningsBanner";
import { SLOT_META, SLOT_ORDER, type WorkspaceLayoutProps } from "../types";

export function ViewSideBySide({
  session,
  sampleMode,
  visibleSlots,
  sectionCollapsed,
  uploadingSlot,
  extractingSlot,
  removingSlot,
  verifyingStage,
  inspectedSlot,
  focusedLabel,
  onToggleSection,
  onToggleSlot,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
  onVerifyStage,
  onChainNextRenewal,
  onResolveWarning,
  onCopyQuoteInputSheet,
}: WorkspaceLayoutProps) {
  const [hoveredLabel, setHoveredLabel] = useState<string | null>(null);
  const shownSlots = visibleSlots.length > 0 ? visibleSlots : SLOT_ORDER;
  const hiddenSlots = SLOT_ORDER.filter((s) => !shownSlots.includes(s));

  const gridColsClass =
    shownSlots.length === 1
      ? "grid-cols-1"
      : shownSlots.length === 2
        ? "grid-cols-1 lg:grid-cols-2"
        : "grid-cols-1 lg:grid-cols-3";

  const totalTracks = useMemo(() => countAlignedTracks(sectionCollapsed), [sectionCollapsed]);
  const baselineDoc = session.documents.existing_policy;
  const baselinePayload =
    baselineDoc?.extraction_status === "ready"
      ? baselineDoc.extracted_payload
      : baselineDoc?.extraction_meta?.progress?.partial_payload || null;

  const mustCheckRows = session.comparison_summary?.must_check_rows || [];
  const propertyItemDiffs = session.comparison_summary?.property_item_diffs || [];
  const perilDiffs = session.comparison_summary?.peril_diffs || [];
  const openWarnings = session.open_warnings || [];

  return (
    <div className="space-y-3">
      <VerificationWarningsBanner
        warnings={openWarnings}
        onResolve={
          sampleMode
            ? undefined
            : (wid, act, ref) => onResolveWarning?.(wid, act, ref)
        }
      />

      {hiddenSlots.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] px-3 py-1.5 text-[11.5px] text-[var(--rl-text-muted)]">
          <span>Hidden columns:</span>
          {hiddenSlots.map((slot) => (
            <button
              key={slot}
              type="button"
              onClick={() => onToggleSlot(slot)}
              className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
            >
              <Eye size={11} weight="bold" />
              Show {SLOT_META[slot].shortLabel}
            </button>
          ))}
        </div>
      )}

      {/* CSS Grid with synchronized row tracks across all visible columns */}
      <div
        className={`grid ${gridColsClass} gap-x-3.5 gap-y-3 lg:gap-y-0 items-stretch`}
        style={{ gridTemplateRows: `repeat(${totalTracks}, auto)` }}
      >
        {shownSlots.map((slot) => (
          <DocumentSlotColumn
            key={slot}
            slot={slot}
            session={session}
            document={session.documents[slot]}
            baselinePayload={baselinePayload}
            mustCheckRows={mustCheckRows}
            propertyItemDiffs={propertyItemDiffs}
            perilDiffs={perilDiffs}
            sampleMode={sampleMode}
            uploading={uploadingSlot === slot}
            extractingRequest={extractingSlot === slot}
            removing={removingSlot === slot}
            verifyingStage={verifyingStage}
            isInspected={inspectedSlot === slot}
            highlightedLabel={hoveredLabel || focusedLabel}
            sectionCollapsed={sectionCollapsed}
            onToggleSection={onToggleSection}
            onHideSlot={shownSlots.length > 1 ? () => onToggleSlot(slot) : undefined}
            onHoverLabel={setHoveredLabel}
            onUploadFile={onUploadFile}
            onTriggerExtract={onTriggerExtract}
            onRemoveDocument={onRemoveDocument}
            onInspectPage={onInspectPage}
            onVerifyStage={onVerifyStage}
            onChainNextRenewal={onChainNextRenewal}
            onCopyQuoteInputSheet={onCopyQuoteInputSheet}
          />
        ))}
      </div>
    </div>
  );
}
