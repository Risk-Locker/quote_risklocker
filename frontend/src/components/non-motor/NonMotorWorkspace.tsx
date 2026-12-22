"use client";

import { Fragment, useEffect } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { PageLoading } from "@/components/ui/page-loading";
import { GreenLightReadinessBar } from "./workspace/GreenLightReadinessBar";
import { NonMotorProgressBanner } from "./workspace/NonMotorProgressBanner";
import { NonMotorToolbar } from "./workspace/NonMotorToolbar";
import { QuickSettingsDrawer } from "./workspace/QuickSettingsDrawer";
import { useNonMotorWorkspaceController } from "./workspace/useNonMotorWorkspaceController";
import { SessionNotesDrawer, UnavailableSessionState, WorkspaceDockPaneContent } from "./workspace/WorkspaceDockContent";
import { SLOT_ORDER, type WorkspaceLayoutProps } from "./types";

export function NonMotorWorkspace({ sessionId }: { sessionId: string }) {
  const ctrl = useNonMotorWorkspaceController(sessionId);
  const sheetPane = !ctrl.isDesktopXl
    ? (!ctrl.sampleMode && ctrl.openPanes.pdf ? "pdf" : ctrl.openPanes.review ? "review" : null)
    : null;

  useEffect(() => {
    if (!sheetPane) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") ctrl.closeAllDrawers(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sheetPane, ctrl]);

  if (ctrl.loading) return <PageLoading />;
  if (ctrl.loadError || !ctrl.activeSession || !ctrl.session) {
    return <UnavailableSessionState loadError={ctrl.loadError} />;
  }

  const session = ctrl.session;
  const activeSession = ctrl.activeSession;
  const notesDirty = ctrl.notesDraft !== (session.notes || "");

  const layoutProps: WorkspaceLayoutProps = {
    session: activeSession,
    sampleMode: ctrl.sampleMode,
    matrixDisplayMode: ctrl.matrixDisplayMode,
    checkPair: ctrl.checkPair,
    issueSortMode: ctrl.issueSortMode,
    visibleSlots: ctrl.visibleSlots,
    sectionCollapsed: ctrl.sectionCollapsed,
    uploadingSlot: ctrl.uploadingSlot,
    smartUploading: ctrl.smartUploading,
    swappingSlot: ctrl.swappingSlot,
    extractingSlot: ctrl.extractingSlot,
    extractingAll: ctrl.extractingAll,
    cancellingSlot: ctrl.cancellingSlot,
    cancellingAll: ctrl.cancellingAll,
    removingSlot: ctrl.removingSlot,
    runningCompare: ctrl.runningCompare,
    verifyingStage: ctrl.verifyingStage,
    inspectedSlot: ctrl.inspectedSlot,
    focusedLabel: ctrl.focusedLabel,
    scrollTargetKey: ctrl.scrollTargetKey,
    scrollTargetNonce: ctrl.scrollTargetNonce,
    placementOpen: ctrl.placementOpen,
    onSetPlacementOpen: ctrl.setPlacementOpen,
    onSetMatrixDisplayMode: ctrl.selectMatrixDisplayMode,
    onSetCheckPair: ctrl.setCheckPair,
    onSetIssueSortMode: ctrl.selectIssueSortMode,
    onFocusLabel: ctrl.setFocusedLabel,
    onToggleSection: ctrl.toggleSection,
    onToggleSlot: ctrl.toggleSlot,
    onUploadFile: ctrl.handleUploadFile,
    onSmartUploadFiles: ctrl.handleSmartUploadFiles,
    onSwapSlot: ctrl.handleSwapSlot,
    onTriggerExtract: ctrl.handleTriggerExtract,
    onTriggerExtractAll: ctrl.handleTriggerExtractAll,
    onCancelExtract: ctrl.handleCancelExtract,
    onCancelAll: ctrl.handleCancelAllInSession,
    onRemoveDocument: ctrl.handleRemoveDocument,
    onRunCompare: ctrl.handleRunCompare,
    onInspectPage: ctrl.handleInspectPage,
    onVerifyStage: ctrl.handleVerifyStage,
    onChainNextRenewal: ctrl.handleChainNextRenewal,
    onResolveWarning: ctrl.handleResolveWarning,
    onDeleteSession: ctrl.handleDeleteCurrentSession,
    onCopyQuoteInputSheet: ctrl.handleCopyQuoteInputSheet,
    onPatchRowOverride: ctrl.handlePatchRowOverride,
    onUpdateSessionClasses: ctrl.handleUpdateSessionClasses,
    onToggleLock: ctrl.handleToggleLock,
    onSaveDiscoveredClass: ctrl.handleSaveDiscoveredClass,
    mutatingOverride: ctrl.mutatingOverride,
  };

  const renderPane = (paneId: "workspace" | "review" | "pdf") => (
    <WorkspaceDockPaneContent
      paneId={paneId}
      currentSession={activeSession}
      layoutProps={layoutProps}
      sampleMode={ctrl.sampleMode}
      runningCompare={ctrl.runningCompare}
      inspectedSlot={ctrl.inspectedSlot}
      inspectedPage={ctrl.inspectedPage}
      inspectTarget={ctrl.inspectTarget}
      pdfDualMode={ctrl.pdfDualMode}
      onSetPdfDualMode={ctrl.selectPdfDualMode}
      onRunCompare={ctrl.handleRunCompare}
      onFocusLabel={ctrl.setFocusedLabel}
      onInspectPage={ctrl.handleInspectPage}
      onSelectPdfSlot={ctrl.clearInspectTargetAndSelectSlot}
      onPageChange={ctrl.setInspectedPage}
      onClosePane={ctrl.togglePane}
    />
  );

  const sheetWidthClass =
    sheetPane === "pdf" && ctrl.pdfDualMode
      ? "w-[min(96vw,960px)]"
      : "w-[min(94vw,540px)]";

  const anyExtracting = SLOT_ORDER.some((s) => activeSession.documents[s]?.extraction_status === "extracting");
  const canApprovePolicy =
    activeSession.documents.renewal_policy?.extraction_status === "ready" &&
    activeSession.workflow_stage !== "verified_complete";

  return (
    <section className="flex flex-col gap-2 lg:h-[calc(100dvh-90px)] lg:min-h-[520px] lg:overflow-hidden">
      <NonMotorToolbar
        session={activeSession}
        sampleMode={ctrl.sampleMode}
        matrixDisplayMode={ctrl.matrixDisplayMode}
        issueSortMode={ctrl.issueSortMode}
        openPanes={ctrl.openPanes}
        visibleSlots={ctrl.visibleSlots}
        allCollapsed={ctrl.allCollapsed}
        editingTitle={ctrl.editingTitle}
        titleDraft={ctrl.titleDraft}
        savingTitle={ctrl.savingTitle}
        runningCompare={ctrl.runningCompare}
        extractingAll={ctrl.extractingAll}
        anyExtracting={anyExtracting}
        verifyingStage={ctrl.verifyingStage}
        notesOpen={ctrl.notesOpen}
        hasNotes={Boolean(session.notes?.trim())}
        deletingSession={ctrl.deletingSession}
        placementOpen={ctrl.placementOpen}
        onTitleDraftChange={ctrl.setTitleDraft}
        onStartEditTitle={() => { ctrl.setTitleDraft(session.title); ctrl.setEditingTitle(true); }}
        onCancelEditTitle={() => { ctrl.setTitleDraft(session.title); ctrl.setEditingTitle(false); }}
        onSaveTitle={ctrl.handleSaveTitle}
        onToggleSample={() => ctrl.setSampleMode((v) => !v)}
        onRunCompare={ctrl.handleRunCompare}
        onTriggerExtractAll={ctrl.handleTriggerExtractAll}
        onOpenQuickSettings={() => ctrl.setQuickSettingsOpen(true)}
        onTogglePlacement={() => ctrl.setPlacementOpen((v) => !v)}
        onToggleNotes={() => {
          if (!ctrl.notesOpen) ctrl.setNotesDraft(session.notes || "");
          ctrl.setNotesOpen((v) => !v);
        }}
        onSelectMatrixDisplayMode={ctrl.selectMatrixDisplayMode}
        onSelectIssueSortMode={ctrl.selectIssueSortMode}
        onTogglePane={ctrl.togglePane}
        onInspectSlot={(slot) => ctrl.handleInspectPage(slot, 1)}
        onVerifyStage={(st, opts) => void ctrl.handleVerifyStage(st, opts)}
        onOpenCopilot={ctrl.handleOpenCopilot}
        onResetLayout={ctrl.handleResetLayout}
        onCopyQuoteSheet={ctrl.handleCopyQuoteInputSheet}
        onDeleteSession={() => void ctrl.handleDeleteCurrentSession()}
        onToggleSlot={ctrl.toggleSlot}
        onToggleAllSections={ctrl.toggleAllSections}
        onUpdateSessionClasses={ctrl.handleUpdateSessionClasses}
        onToggleLock={ctrl.handleToggleLock}
        mutatingOverride={ctrl.mutatingOverride}
      />

      {ctrl.notesOpen && !ctrl.sampleMode && (
        <SessionNotesDrawer
          notesDraft={ctrl.notesDraft}
          notesDirty={notesDirty}
          savingNotes={ctrl.savingNotes}
          onChange={ctrl.setNotesDraft}
          onSave={ctrl.handleSaveNotes}
        />
      )}

      {!ctrl.sampleMode && (
        <NonMotorProgressBanner
          session={activeSession}
          cancelling={ctrl.cancellingAll}
          onCancelAll={() => void ctrl.handleCancelAllInSession()}
        />
      )}

      <GreenLightReadinessBar
        summary={activeSession.comparison_summary?.green_light_summary}
        locked={Boolean(activeSession.final_locked_at)}
        canApprovePolicy={canApprovePolicy}
        busy={Boolean(ctrl.mutatingOverride || ctrl.verifyingStage)}
        showViewControls={ctrl.sampleMode || activeSession.ready_count > 0}
        matrixDisplayMode={ctrl.matrixDisplayMode}
        issueSortMode={ctrl.issueSortMode}
        onSelectMatrixDisplayMode={ctrl.selectMatrixDisplayMode}
        onSelectIssueSortMode={ctrl.selectIssueSortMode}
        onJumpNextIssue={ctrl.handleJumpNextIssue}
        onApproveAndLock={() => {
          if (!ctrl.sampleMode) void ctrl.handleToggleLock(true);
        }}
      />

      {ctrl.isDesktopXl ? (
        <div className="flex-1 min-h-0">
          <Group
            key={`${ctrl.paneSignature}-${ctrl.layoutBump}`}
            orientation="horizontal"
            defaultLayout={ctrl.activeLayout}
            onLayoutChanged={ctrl.handleLayoutChanged}
            className={`h-full w-full ${ctrl.isDragging ? "select-none" : ""}`}
          >
            {ctrl.dockPanes.map((pane, idx) => (
              <Fragment key={pane.id}>
                {idx > 0 && (
                  <Separator
                    onPointerDown={() => ctrl.setIsDragging(true)}
                    title="Drag to resize panes"
                    className="relative w-2 mx-0.5 self-stretch flex items-center justify-center group cursor-col-resize select-none"
                  >
                    <div className={`pointer-events-none absolute inset-y-0 left-1/2 -translate-x-1/2 w-px transition-colors ${ctrl.isDragging ? "bg-[var(--rl-black)]" : "bg-[var(--rl-border)] group-hover:bg-[var(--rl-black)]"}`} />
                  </Separator>
                )}
                <Panel
                  id={pane.id}
                  defaultSize={`${ctrl.activeLayout[pane.id]}%`}
                  minSize={pane.id === "workspace" ? "36%" : pane.id === "pdf" ? "26%" : "22%"}
                  className="min-w-0 h-full"
                >
                  {renderPane(pane.id)}
                </Panel>
              </Fragment>
            ))}
          </Group>
        </div>
      ) : (
        <div className="flex-1 min-h-0 overflow-hidden">{renderPane("workspace")}</div>
      )}

      {sheetPane && (
        <>
          <div className="fixed inset-0 z-30 bg-black/20" onClick={ctrl.closeAllDrawers} />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={sheetPane === "pdf" ? "PDF Viewer" : "AI Review Panel"}
            className={`fixed inset-y-0 right-0 z-40 h-dvh overscroll-contain ${sheetWidthClass} bg-white border-l border-[var(--rl-border)] shadow-[var(--rl-shadow-lift)] p-2`}
          >
            {renderPane(sheetPane)}
          </div>
        </>
      )}

      <QuickSettingsDrawer
        open={ctrl.quickSettingsOpen}
        onClose={() => ctrl.setQuickSettingsOpen(false)}
        session={activeSession}
        sampleMode={ctrl.sampleMode}
        busy={Boolean(ctrl.mutatingOverride)}
        onUpdateSessionClasses={ctrl.sampleMode ? undefined : ctrl.handleUpdateSessionClasses}
        onPatchRowOverride={ctrl.sampleMode ? undefined : ctrl.handlePatchRowOverride}
        onRefreshSession={ctrl.refreshSession}
      />
    </section>
  );
}
