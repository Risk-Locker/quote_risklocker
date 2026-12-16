"use client";

import { Fragment } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { PageLoading } from "@/components/ui/page-loading";
import { DealProgressStepper } from "./workspace/DealProgressStepper";
import { NonMotorProgressBanner } from "./workspace/NonMotorProgressBanner";
import { NonMotorToolbar } from "./workspace/NonMotorToolbar";
import { useNonMotorWorkspaceController } from "./workspace/useNonMotorWorkspaceController";
import { SessionNotesDrawer, UnavailableSessionState, WorkspaceDockPaneContent } from "./workspace/WorkspaceDockContent";
import type { WorkspaceLayoutProps } from "./types";

export function NonMotorWorkspace({ sessionId }: { sessionId: string }) {
  const ctrl = useNonMotorWorkspaceController(sessionId);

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
    checkPair: ctrl.checkPair,
    issueSortMode: ctrl.issueSortMode,
    visibleSlots: ctrl.visibleSlots,
    sectionCollapsed: ctrl.sectionCollapsed,
    uploadingSlot: ctrl.uploadingSlot,
    extractingSlot: ctrl.extractingSlot,
    removingSlot: ctrl.removingSlot,
    runningCompare: ctrl.runningCompare,
    verifyingStage: ctrl.verifyingStage,
    inspectedSlot: ctrl.inspectedSlot,
    focusedLabel: ctrl.focusedLabel,
    onSetCheckPair: ctrl.setCheckPair,
    onSetIssueSortMode: ctrl.selectIssueSortMode,
    onFocusLabel: ctrl.setFocusedLabel,
    onToggleSection: ctrl.toggleSection,
    onToggleSlot: ctrl.toggleSlot,
    onUploadFile: ctrl.handleUploadFile,
    onTriggerExtract: ctrl.handleTriggerExtract,
    onRemoveDocument: ctrl.handleRemoveDocument,
    onRunCompare: ctrl.handleRunCompare,
    onInspectPage: ctrl.handleInspectPage,
    onVerifyStage: ctrl.handleVerifyStage,
    onChainNextRenewal: ctrl.handleChainNextRenewal,
    onResolveWarning: ctrl.handleResolveWarning,
    onDeleteSession: ctrl.handleDeleteCurrentSession,
    onCopyQuoteInputSheet: ctrl.handleCopyQuoteInputSheet,
  };

  const renderPane = (paneId: "workspace" | "review" | "pdf") => (
    <WorkspaceDockPaneContent
      paneId={paneId}
      viewMode={ctrl.viewMode}
      currentSession={activeSession}
      layoutProps={layoutProps}
      sampleMode={ctrl.sampleMode}
      runningCompare={ctrl.runningCompare}
      inspectedSlot={ctrl.inspectedSlot}
      inspectedPage={ctrl.inspectedPage}
      isDragging={ctrl.isDragging}
      onRunCompare={ctrl.handleRunCompare}
      onFocusLabel={ctrl.setFocusedLabel}
      onInspectPage={ctrl.handleInspectPage}
      onSelectPdfSlot={(s) => {
        ctrl.setInspectedSlot(s);
        ctrl.setInspectedPage(1);
      }}
      onClosePane={ctrl.togglePane}
    />
  );

  return (
    <section className="flex flex-col gap-2.5 lg:h-[calc(100vh-84px)] lg:min-h-[600px]">
      <NonMotorToolbar
        session={activeSession}
        sampleMode={ctrl.sampleMode}
        viewMode={ctrl.viewMode}
        checkPair={ctrl.checkPair}
        issueSortMode={ctrl.issueSortMode}
        openPanes={ctrl.openPanes}
        visibleSlots={ctrl.visibleSlots}
        allCollapsed={ctrl.allCollapsed}
        editingTitle={ctrl.editingTitle}
        titleDraft={ctrl.titleDraft}
        savingTitle={ctrl.savingTitle}
        runningCompare={ctrl.runningCompare}
        notesOpen={ctrl.notesOpen}
        hasNotes={Boolean(session.notes?.trim())}
        deletingSession={ctrl.deletingSession}
        onTitleDraftChange={ctrl.setTitleDraft}
        onStartEditTitle={() => {
          ctrl.setTitleDraft(session.title);
          ctrl.setEditingTitle(true);
        }}
        onCancelEditTitle={() => {
          ctrl.setTitleDraft(session.title);
          ctrl.setEditingTitle(false);
        }}
        onSaveTitle={ctrl.handleSaveTitle}
        onToggleSample={() => ctrl.setSampleMode((v) => !v)}
        onRunCompare={ctrl.handleRunCompare}
        onToggleNotes={() => {
          if (!ctrl.notesOpen) ctrl.setNotesDraft(session.notes || "");
          ctrl.setNotesOpen((v) => !v);
        }}
        onSelectView={ctrl.selectView}
        onSelectCheckPair={ctrl.setCheckPair}
        onSelectIssueSortMode={ctrl.selectIssueSortMode}
        onTogglePane={ctrl.togglePane}
        onOpenCopilot={ctrl.handleOpenCopilot}
        onResetLayout={ctrl.handleResetLayout}
        onCopyQuoteSheet={ctrl.handleCopyQuoteInputSheet}
        onToggleNotRenewing={() => void ctrl.handleVerifyStage(activeSession.workflow_stage === "not_renewing" ? "reactivate" : "not_renewing")}
        onDeleteSession={() => void ctrl.handleDeleteCurrentSession()}
        onToggleSlot={ctrl.toggleSlot}
        onToggleAllSections={ctrl.toggleAllSections}
      />

      <DealProgressStepper
        session={activeSession}
        sampleMode={ctrl.sampleMode}
        verifyingStage={ctrl.verifyingStage}
        activeCheckPair={ctrl.checkPair}
        onInspectSlot={(slot) => ctrl.handleInspectPage(slot, 1)}
        onVerifyStage={(st, opts) => void ctrl.handleVerifyStage(st, opts)}
        onSelectCheckPair={ctrl.setCheckPair}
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

      {!ctrl.sampleMode && <NonMotorProgressBanner session={activeSession} />}

      {ctrl.isDesktopLg ? (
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
                    className="relative w-2.5 mx-0.5 self-stretch flex items-center justify-center group cursor-col-resize select-none"
                  >
                    <div className={`pointer-events-none absolute inset-y-0 left-1/2 -translate-x-1/2 w-[1.5px] transition-colors ${ctrl.isDragging ? "bg-black" : "bg-[#52525b] group-hover:bg-black"}`} />
                    <div className={`relative z-10 w-1.5 h-16 rounded-full transition-colors ${ctrl.isDragging ? "bg-black" : "bg-[#3f3f46] group-hover:bg-black"}`} />
                  </Separator>
                )}
                <Panel id={pane.id} defaultSize={`${ctrl.activeLayout[pane.id]}%`} minSize="15%" className="min-w-0 h-full">
                  {renderPane(pane.id)}
                </Panel>
              </Fragment>
            ))}
          </Group>
        </div>
      ) : (
        <div className="space-y-3">
          {ctrl.dockPanes.map((pane) => (
            <div key={pane.id} className={pane.id === "workspace" ? "" : "h-[520px]"}>
              {renderPane(pane.id)}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
