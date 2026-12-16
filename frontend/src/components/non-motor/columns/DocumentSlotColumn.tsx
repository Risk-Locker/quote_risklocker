"use client";

import { useMemo, useRef } from "react";
import type {
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorIssueSortMode,
  NonMotorMustCheckRow,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSessionDetail,
  NonMotorSlotKey,
  NonMotorWorkflowStage,
} from "../types";
import { extractDisplayPayload } from "./aligned-tracks";
import { ExcessesAndAuditTrackSections } from "./ExcessesAndAuditTrackSections";
import { MustCheckTrackSection } from "./MustCheckTrackSection";
import { PerilsAndClausesTrackSections } from "./PerilsAndClausesTrackSections";
import { PropertyAndPremiumTrackSections } from "./PropertyAndPremiumTrackSections";
import { SlotColumnHeader, SlotEmptyOrPendingBody } from "./SlotHeaderAndDropzone";

type DocumentSlotColumnProps = {
  slot: NonMotorSlotKey;
  baselineSlot?: NonMotorSlotKey;
  issueSortMode?: NonMotorIssueSortMode;
  session: NonMotorSessionDetail;
  document: NonMotorDocumentDetail | null;
  baselinePayload: NonMotorExtractedPayload | null;
  mustCheckRows: NonMotorMustCheckRow[];
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  perilDiffs: NonMotorPerilDiffRow[];
  sampleMode: boolean;
  uploading: boolean;
  extractingRequest: boolean;
  removing: boolean;
  verifyingStage?: boolean;
  isInspected: boolean;
  highlightedLabel?: string | null;
  sectionCollapsed: Record<string, boolean>;
  onToggleSection: (key: string) => void;
  onHideSlot?: () => void;
  onHoverLabel?: (label: string | null) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onVerifyStage?: (stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) => void;
  onChainNextRenewal?: () => void;
  onCopyQuoteInputSheet?: () => void;
};

export function DocumentSlotColumn({
  slot, baselineSlot = "existing_policy", issueSortMode = "all_order", session, document, baselinePayload,
  mustCheckRows, propertyItemDiffs, perilDiffs, sampleMode, uploading, extractingRequest, removing,
  verifyingStage, isInspected, highlightedLabel, sectionCollapsed, onToggleSection, onHideSlot,
  onHoverLabel, onUploadFile, onTriggerExtract, onRemoveDocument, onInspectPage, onVerifyStage,
  onChainNextRenewal, onCopyQuoteInputSheet,
}: DocumentSlotColumnProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const isExtracting = document?.extraction_status === "extracting" || extractingRequest;
  const { payload, isPartial } = extractDisplayPayload(document);
  const hasReadyOrPartial = Boolean(payload) && !uploading;

  const mcMap = useMemo(() => {
    const m: Record<string, NonMotorMustCheckRow> = {};
    for (const r of mustCheckRows) m[r.key] = r;
    return m;
  }, [mustCheckRows]);

  const chargeablePerils = useMemo(() => perilDiffs.filter((p) => p.charge_type === "chargeable"), [perilDiffs]);
  const freePerils = useMemo(() => perilDiffs.filter((p) => p.charge_type !== "chargeable"), [perilDiffs]);

  function handleFilesSelected(files: FileList | null) {
    if (files && files.length > 0) onUploadFile(slot, files[0]);
  }

  return (
    <div
      className={`flex flex-col lg:grid lg:grid-rows-[subgrid] lg:[grid-row:1/-1] rounded-[var(--rl-radius)] border bg-[var(--rl-surface)] shadow-card overflow-hidden transition-all ${
        isInspected ? "border-[var(--rl-black)] ring-1 ring-[var(--rl-black)]/10" : "border-[var(--rl-border)]"
      }`}
    >
      <SlotColumnHeader
        slot={slot} session={session} document={document} sampleMode={sampleMode}
        uploading={uploading} isExtracting={isExtracting} isPartial={isPartial} removing={removing}
        verifyingStage={verifyingStage} isInspected={isInspected} fileInputRef={fileInputRef}
        onFilesSelected={handleFilesSelected} onHideSlot={onHideSlot} onTriggerExtract={onTriggerExtract}
        onRemoveDocument={onRemoveDocument} onInspectPage={onInspectPage} onVerifyStage={onVerifyStage}
        onChainNextRenewal={onChainNextRenewal} onCopyQuoteInputSheet={onCopyQuoteInputSheet}
      />
      {!hasReadyOrPartial ? (
        <SlotEmptyOrPendingBody
          slot={slot} document={document} uploading={uploading} isExtracting={isExtracting}
          extractingRequest={extractingRequest} fileInputRef={fileInputRef}
          onFilesSelected={handleFilesSelected} onTriggerExtract={onTriggerExtract}
        />
      ) : (
        <>
          <MustCheckTrackSection
            slot={slot} baselineSlot={baselineSlot} payload={payload} baselinePayload={baselinePayload} mcMap={mcMap}
            chargeablePerils={chargeablePerils} aiComparison={session.comparison_summary?.ai_comparison}
            open={!sectionCollapsed.must_check} isPartial={isPartial}
            issueSortMode={issueSortMode} highlightedLabel={highlightedLabel} onHoverLabel={onHoverLabel}
            onToggleSection={onToggleSection}
          />
          <PropertyAndPremiumTrackSections
            slot={slot} baselineSlot={baselineSlot} document={document} payload={payload} baselinePayload={baselinePayload}
            propertyItemDiffs={propertyItemDiffs} summaryOpen={!sectionCollapsed.summary}
            coverageOpen={!sectionCollapsed.coverage} premiumOpen={!sectionCollapsed.premium}
            isPartial={isPartial} highlightedLabel={highlightedLabel} onHoverLabel={onHoverLabel}
            onToggleSection={onToggleSection} onInspectPage={onInspectPage}
          />
          <PerilsAndClausesTrackSections
            slot={slot} payload={payload} chargeablePerils={chargeablePerils} freePerils={freePerils}
            chargeableOpen={!sectionCollapsed.chargeable_perils} clausesOpen={!sectionCollapsed.clauses}
            onToggleSection={onToggleSection} onInspectPage={onInspectPage}
          />
          <ExcessesAndAuditTrackSections
            slot={slot} document={document} payload={payload}
            excessesOpen={!sectionCollapsed.excesses} auditOpen={!sectionCollapsed.audit}
            sampleMode={sampleMode} isExtracting={isExtracting}
            onToggleSection={onToggleSection} onInspectPage={onInspectPage} onTriggerExtract={onTriggerExtract}
          />
        </>
      )}
    </div>
  );
}
