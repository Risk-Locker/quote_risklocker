"use client";

import React from "react";
import { TenureTimelineDrawer } from "@/components/tenures/tenure-timeline-drawer";
import { EditVehicleDealModal } from "@/components/tenures/edit-vehicle-deal-modal";
import type { useLedgerState } from "./useLedgerState";
import type { useLedgerModals } from "./useLedgerModals";

// Re-export modular modal components for backward compatibility
export { MissModal, type MissModalProps } from "./modals/RecordMissModal";
export { IssuePolicyModal, type IssuePolicyModalProps } from "./modals/IssuePolicyModal";
export { HitConfirmModal, type HitConfirmModalProps } from "./modals/ConfirmHitModal";
export { DeleteConfirmModal, type DeleteConfirmModalProps, type DeleteTargetItem } from "./modals/DeleteConfirmModal";
export { CoverNoteUploadModal, type CoverNoteUploadModalProps } from "./modals/UploadCoverNoteModal";
export { AddCustomVehicleModal, type AddCustomVehicleModalProps } from "./modals/NewVehicleModal";
export { RevertHitModal, type RevertHitModalProps } from "./modals/RevertHitModal";
export { ConfirmRecommendedSiModal, type ConfirmRecommendedSiModalProps } from "./modals/ConfirmRecommendedSiModal";

import { MissModal } from "./modals/RecordMissModal";
import { IssuePolicyModal } from "./modals/IssuePolicyModal";
import { HitConfirmModal } from "./modals/ConfirmHitModal";
import { DeleteConfirmModal, type DeleteTargetItem } from "./modals/DeleteConfirmModal";
import { CoverNoteUploadModal } from "./modals/UploadCoverNoteModal";
import { AddCustomVehicleModal } from "./modals/NewVehicleModal";
import { RevertHitModal } from "./modals/RevertHitModal";
import { ConfirmRecommendedSiModal } from "./modals/ConfirmRecommendedSiModal";
import { AmendPlateModal } from "@/components/vehicles/AmendPlateModal";

// =========================================================================
// COMPOSITE MODALS CONTAINER (<150 Lines)
// =========================================================================

export interface LedgerModalsContainerProps {
  modals: ReturnType<typeof useLedgerModals>;
  state: ReturnType<typeof useLedgerState>;
  onOpenWorkspaceByTenureId?: (url: string, tenureId: string, openInNewTab?: boolean) => void;
}

export function LedgerModalsContainer({
  modals,
  state,
  onOpenWorkspaceByTenureId,
}: LedgerModalsContainerProps) {
  const deleteLookup = new Map<string, (typeof state.tenures)[number]>();
  state.pinnedTenures.forEach((t) => deleteLookup.set(t.id, t));
  state.tenures.forEach((t) => deleteLookup.set(t.id, t));
  const selectedDeleteItems: DeleteTargetItem[] =
    state.pendingBulkAction === "delete"
      ? state.selectedTenureIds.map((id) => {
          const row = deleteLookup.get(id);
          return {
            id,
            vehicleNo: row?.vehicle_no || row?.chassis_no || "Selected Deal",
            customerName: row?.customer_name || null,
          };
        })
      : [];

  return (
    <>
      {modals.activeDrawerTenureId && (
        <TenureTimelineDrawer
          tenureId={modals.activeDrawerTenureId}
          isOpen={Boolean(modals.activeDrawerTenureId)}
          onClose={() => modals.setActiveDrawerTenureId(null)}
          onOpenWorkspace={onOpenWorkspaceByTenureId}
          onUpdate={async () => {
            state.loadTenures();
            state.loadStageSummary();
            state.loadMonths();
            state.loadYoyStats();
          }}
        />
      )}

      {modals.editingTenure && (
        <EditVehicleDealModal
          isOpen={Boolean(modals.editingTenure)}
          onClose={() => modals.setEditingTenure(null)}
          tenure={modals.editingTenure}
          subagents={state.subagents}
          onOpenAmendPlate={(t) => {
            modals.setEditingTenure(null);
            modals.openAmendPlateModal({
              chassisNo: t.chassis_no,
              tenureId: t.id,
              trackedVehicleId: t.tracked_vehicle_id,
              currentPlate: t.vehicle_no,
            });
          }}
          onSave={async (id, updates) => {
            await state.patchTenureField(id, updates, { throwOnError: true });
            state.loadTenures();
            modals.setEditingTenure(null);
          }}
        />
      )}

      <AmendPlateModal
        isOpen={modals.amendPlateModalOpen}
        onClose={modals.closeAmendPlateModal}
        initialChassisNo={modals.amendPlateTarget?.chassisNo}
        initialTenureId={modals.amendPlateTarget?.tenureId}
        initialTrackedVehicleId={modals.amendPlateTarget?.trackedVehicleId}
        initialCurrentPlate={modals.amendPlateTarget?.currentPlate}
        onAmended={async () => {
          state.loadTenures();
          state.loadStageSummary();
        }}
      />

      <MissModal
        tenure={modals.missModalTenure}
        keepClientChoice={modals.keepClientChoice}
        setKeepClientChoice={modals.setKeepClientChoice}
        createNextYearDeal={modals.createNextYearDeal}
        setCreateNextYearDeal={modals.setCreateNextYearDeal}
        externalInsurer={modals.externalInsurer}
        setExternalInsurer={modals.setExternalInsurer}
        missReason={modals.missReason}
        setMissReason={modals.setMissReason}
        savingMissOutcome={modals.savingMissOutcome}
        onConfirmMiss={modals.handleConfirmMiss}
        onClose={() => modals.setMissModalTenure(null)}
      />

      <IssuePolicyModal
        tenure={modals.issuePolicyModalTenure}
        selectedWinnerQuote={modals.selectedWinnerQuote}
        setSelectedWinnerQuote={modals.setSelectedWinnerQuote}
        policyStartDate={modals.policyStartDate}
        setPolicyStartDate={modals.setPolicyStartDate}
        savingIssuePolicy={modals.savingIssuePolicy}
        onConfirmIssuePolicy={modals.handleConfirmIssuePolicy}
        onClose={() => modals.setIssuePolicyModalTenure(null)}
      />

      <HitConfirmModal
        tenure={modals.hitConfirmTenure}
        hitConfirmedInsurer={modals.hitConfirmedInsurer}
        setHitConfirmedInsurer={modals.setHitConfirmedInsurer}
        hitConfirmedStartDate={modals.hitConfirmedStartDate}
        setHitConfirmedStartDate={modals.setHitConfirmedStartDate}
        hitConfirmedEndDate={modals.hitConfirmedEndDate}
        setHitConfirmedEndDate={modals.setHitConfirmedEndDate}
        savingHitConfirm={modals.savingHitConfirm}
        onConfirmHit={modals.handleConfirmHit}
        onClose={() => modals.setHitConfirmTenure(null)}
      />

      <DeleteConfirmModal
        open={state.pendingBulkAction === "delete" && selectedDeleteItems.length > 0}
        items={selectedDeleteItems}
        deleting={state.deletingBulk}
        onConfirmDelete={state.confirmPendingBulkAction}
        onClose={() => {
          if (!state.deletingBulk) state.setPendingBulkAction(null);
        }}
      />

      <CoverNoteUploadModal
        tenure={modals.covernoteUploadTenure}
        uploadingCovernote={modals.uploadingCovernote}
        onUploadCovernote={modals.handleUploadCovernoteForTenure}
        onClose={() => modals.setCovernoteUploadTenure(null)}
      />

      <RevertHitModal
        tenure={modals.revertHitModalTenure}
        loading={modals.revertingHit}
        error={modals.revertHitError}
        onJustResetHit={modals.handleRevertJustHit}
        onRecheckInComparison={modals.handleRevertAndRecheckComparison}
        onReplaceCovernote={modals.handleRevertAndReplaceCovernote}
        onUnlinkCovernote={modals.handleRevertAndUnlinkCovernote}
        onClose={modals.handleCloseRevertHitModal}
      />

      <ConfirmRecommendedSiModal
        pendingEdit={modals.pendingRecommendedSiEdit}
        saving={modals.savingRecommendedSi}
        error={modals.recommendedSiError}
        onConfirm={modals.handleConfirmRecommendedSiEdit}
        onClose={modals.handleCloseRecommendedSiModal}
      />

      <AddCustomVehicleModal
        isOpen={modals.addVehicleModalOpen}
        onClose={() => modals.setAddVehicleModalOpen(false)}
        newVehPlate={modals.newVehPlate}
        setNewVehPlate={modals.setNewVehPlate}
        newVehChassis={modals.newVehChassis}
        setNewVehChassis={modals.setNewVehChassis}
        newVehCustomerName={modals.newVehCustomerName}
        setNewVehCustomerName={modals.setNewVehCustomerName}
        newVehIcNo={modals.newVehIcNo}
        setNewVehIcNo={modals.setNewVehIcNo}
        newVehBrand={modals.newVehBrand}
        setNewVehBrand={modals.setNewVehBrand}
        newVehCustomBrand={modals.newVehCustomBrand}
        setNewVehCustomBrand={modals.setNewVehCustomBrand}
        newVehModel={modals.newVehModel}
        setNewVehModel={modals.setNewVehModel}
        newVehVehicleType={modals.newVehVehicleType}
        setNewVehVehicleType={modals.setNewVehVehicleType}
        newVehOwnership={modals.newVehOwnership}
        setNewVehOwnership={modals.setNewVehOwnership}
        newVehYom={modals.newVehYom}
        setNewVehYom={modals.setNewVehYom}
        newVehEngineCc={modals.newVehEngineCc}
        setNewVehEngineCc={modals.setNewVehEngineCc}
        newVehStartDate={modals.newVehStartDate}
        onStartDateChange={modals.handleNewVehStartDateChange}
        newVehEndDate={modals.newVehEndDate}
        onEndDateChange={modals.handleNewVehEndDateChange}
        newVehWindscreen={modals.newVehWindscreen}
        setNewVehWindscreen={modals.setNewVehWindscreen}
        newVehSubagent={modals.newVehSubagent}
        setNewVehSubagent={modals.setNewVehSubagent}
        subagents={state.subagents}
        savingNewVehicle={modals.savingNewVehicle}
        onCreateVehicle={modals.handleCreateCustomVehicle}
      />
    </>
  );
}
