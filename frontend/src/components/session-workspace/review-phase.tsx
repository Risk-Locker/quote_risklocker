"use client";

import React, { useEffect, useRef, useState } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { ArrowSquareOut, ArrowsClockwise, DownloadSimple, Flask, X } from "@phosphor-icons/react";
import {
  useWorkspaceActions,
  useWorkspaceData,
  useWorkspaceMutation,
  useWorkspaceRealtime,
} from "@/components/session-workspace/provider";
import { RealtimePresenceBanner } from "@/components/realtime/RealtimePresenceBanner";
import { useAdminFollow } from "@/components/realtime/AdminFollowProvider";
import { useToast } from "@/components/ui/toast";
import { SubagentAssignDialog } from "@/components/subagents/SubagentAssignDialog";
import { AssignLedgerModal } from "@/components/sessions/AssignLedgerModal";
import { WorkspaceChangeLogDrawer } from "@/components/tenures/WorkspaceChangeLogDrawer";
import { useSubagentDirectory } from "@/components/subagents/useSubagentDirectory";
import { useSubagentWorkspaceGate } from "@/components/subagents/useSubagentWorkspaceGate";
import type { SubagentAssignmentState } from "@/components/subagents/types";
import { api, fileUrl } from "@/lib/api";
import { getBenefitConceptsCached } from "@/lib/workspace-reference-cache";
import { sanitizeDownloadToken } from "@/lib/quotation-field-visibility";

import { WorkspaceLoadingSkeleton } from "./review-components/WorkspaceLoadingSkeleton";

import { ReviewHeaderCard } from "./review-components/ReviewHeaderCard";
import { useReviewWorkspaceState } from "./review-components/useReviewWorkspaceState";
import { PANEL_SIZE_LIMITS, useWorkspaceResizer, type WorkspacePanelKey } from "./review-components/useWorkspaceResizer";
import { useQuotationExports } from "./review-components/useQuotationExports";
import {
  useBenefitOperations,
  GLOBAL_BENEFIT_KEYS,
  type GlobalConcept,
} from "./review-components/useBenefitOperations";
import { useReviewCatalogAndTemplate } from "./review-components/useReviewCatalogAndTemplate";
import { useQuotationConflictAndAi } from "./review-components/useQuotationConflictAndAi";
import { TemplateConfigCard } from "./review-components/TemplateConfigCard";
import { LivePreviewCard } from "./review-components/LivePreviewCard";
import { PolicyFieldsCard } from "./review-components/policy-fields-card";
import { ExtractedBenefitsCard } from "./review-components/extracted-benefits-card";
import { BenefitsManagerPanel } from "./review-components/benefits-manager-panel";
import { ReviewBanners } from "./review-components/review-banners";
import { ReviewAttentionBar } from "./review-components/review-attention-bar";
import { ReviewModals } from "./review-components/review-modals";
import { UnsavedChangesBar } from "./review-components/UnsavedChangesBar";
import { DeepRedetectProgressBanner } from "@/components/redetect/DeepRedetectProgressBanner";
import type { BenefitCardSummary } from "./types";
import { useDeepRedetect } from "@/components/redetect/useDeepRedetect";

export function ReviewPhase({
  id,
  highlightField,
  onNext,
  onBack,
}: {
  id: string;
  highlightField?: string;
  onNext?: () => void;
  onBack?: () => void;
}) {
  const { workspace, loading, syncingRemote, loadError, remoteSyncNotice, dismissRemoteSyncNotice } = useWorkspaceData();
  const { queueOperation, reload, save, discard, decideField } = useWorkspaceActions();
  const mutation = useWorkspaceMutation();
  const realtime = useWorkspaceRealtime();
  const { isFollowing } = useAdminFollow();
  const { toast } = useToast();
  const { subagents, reloadSubagents } = useSubagentDirectory(true);
  const { requireSubagentBeforeWorkspace } = useSubagentWorkspaceGate();

  const [subagentOverride, setSubagentOverride] = useState<SubagentAssignmentState | null>(null);
  const [subagentModalOpen, setSubagentModalOpen] = useState(false);
  const [assignLedgerOpen, setAssignLedgerOpen] = useState(false);
  const [changeLogOpen, setChangeLogOpen] = useState(false);
  const [subagentGateMessage, setSubagentGateMessage] = useState<string | null>(null);
  const autoPromptedSessionRef = useRef<string | null>(null);

  const effectiveSubagent = subagentOverride ?? workspace?.subagent ?? null;
  const isUnassignedLiveSession = Boolean(
    workspace &&
      !workspace.is_test &&
      workspace.tenure_id &&
      (effectiveSubagent?.mode ?? "unassigned") === "unassigned"
  );
  const enforceSubagentGate = Boolean(requireSubagentBeforeWorkspace && isUnassignedLiveSession);

  useEffect(() => {
    setSubagentOverride(workspace?.subagent ?? null);
  }, [workspace?.session_id, workspace?.subagent]);

  useEffect(() => {
    if (
      requireSubagentBeforeWorkspace &&
      !loading &&
      workspace &&
      !workspace.is_test &&
      workspace.tenure_id &&
      (effectiveSubagent?.mode ?? "unassigned") === "unassigned" &&
      autoPromptedSessionRef.current !== workspace.session_id
    ) {
      autoPromptedSessionRef.current = workspace.session_id;
      setSubagentGateMessage(
        "Assign a Subagent (or mark Individual) for this vehicle before proceeding."
      );
      setSubagentModalOpen(true);
    }
  }, [loading, workspace, effectiveSubagent?.mode, requireSubagentBeforeWorkspace]);

  const [globalConcepts, setGlobalConcepts] = useState<GlobalConcept[]>([]);
  const [templateCollapsed, setTemplateCollapsed] = useState(false);
  const [extractedValuesCollapsed, setExtractedValuesCollapsed] = useState(false);
  const [extractedBenefitsCollapsed, setExtractedBenefitsCollapsed] = useState(false);
  const [previewCollapsed, setPreviewCollapsed] = useState(false);
  const [previewExpanded, setPreviewExpanded] = useState(false);
  const [highlightedFieldKey, setHighlightedFieldKey] = useState<string | null>(null);
  const [highlightedSelectionId, setHighlightedSelectionId] = useState<string | null>(null);
  const highlightTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const resizer = useWorkspaceResizer();

  const state = useReviewWorkspaceState({
    id,
    pinCatalog: async (compId, prodId, tierId, opts) => {
      await catalog.pinCatalog(compId, prodId, tierId, opts);
    },
  });

  const { formValues, setFormValues, previewFields } = state;

  const benefits = useBenefitOperations({
    workspace,
    formValues,
    queueOperation,
    scheduleSave: state.scheduleSave,
    setToastMessage: state.setToastMessage,
  });

  const catalog = useReviewCatalogAndTemplate({
    id,
    workspace,
    formValues,
    setFormValues,
    currentVehicleCategory: benefits.currentVehicleCategory,
    currentCards: benefits.currentCards,
    addonCards: benefits.addonCards,
    showDesign2Schedule: state.showDesign2Schedule,
    extrasDisplayMode: state.extrasDisplayMode,
    queueOperation,
    save,
    commitFieldDirectly: state.commitFieldDirectly,
    setSyncHighlight: state.setSyncHighlight,
    decideField,
    onQueue: benefits.onQueue,
  });

  const conflictAndAi = useQuotationConflictAndAi({
    id,
    reload,
    setToastMessage: state.setToastMessage,
  });

  const deepRedetect = useDeepRedetect({
    onCompleted: async (completedJob) => {
      const changedCount = (completedJob.result_summary?.changed_fields as string[] | undefined)?.length || 0;
      await reload();
      state.setToastMessage(
        changedCount > 0
          ? `Deep Re-detect finished (${changedCount} field(s) updated).`
          : "Deep Re-detect completed and verified."
      );
    },
    onCancelled: () => {
      state.setToastMessage("Re-detection cancelled safely.");
    },
    onFailed: (msg) => {
      state.setActionError(msg);
    },
  });

  const exports = useQuotationExports({
    id,
    workspace,
    mutation,
    save,
    formValues,
    previewFields,
    previewTemplate: catalog.previewTemplate,
    canvasH: catalog.canvasH,
    ownershipConflict: conflictAndAi.ownershipConflict,
    setConflictModalOpen: conflictAndAi.setConflictModalOpen,
    setToastMessage: state.setToastMessage,
    setActionError: state.setActionError,
    onTenureStageSynced: state.handleSyncTenureFromActivity,
  });

  useEffect(() => {
    let cancelled = false;
    getBenefitConceptsCached<GlobalConcept>()
      .then((items) => {
        if (!cancelled) setGlobalConcepts(items);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!remoteSyncNotice) return;
    state.setToastMessage(remoteSyncNotice);
    dismissRemoteSyncNotice();
  }, [remoteSyncNotice, dismissRemoteSyncNotice, state]);

  useEffect(() => {
    if (highlightField && !loading) {
      setHighlightedFieldKey(highlightField);
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
      highlightTimerRef.current = setTimeout(() => setHighlightedFieldKey(null), 4500);
    }
  }, [highlightField, loading]);

  useEffect(() => {
    return () => {
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
    };
  }, []);

  const approveFieldAndPersist = (fieldName: string, val: string) => {
    decideField(fieldName, "confirm", val);
    void save().catch((err) => {
      state.setActionError(err instanceof Error ? err.message : "Could not approve field");
    });
  };

  const approveBenefitAndPersist = (card: BenefitCardSummary) => {
    const selId = card.selection_id || card.card_key;
    if (!selId) return;
    if (card.cost_status === "unknown") {
      const hasPrice = Boolean(card.price?.amount && Number(card.price.amount) > 0);
      queueOperation(
        {
          op: "benefit_update",
          selection_id: selId,
          cost_status: hasPrice ? "paid" : "included",
          confirm_plan_tier: true,
        },
        `benefits.${selId}.approve`
      );
    } else {
      queueOperation(
        { op: "benefit_update", selection_id: selId, confirm_plan_tier: true },
        `benefits.${selId}.plan_tier`
      );
    }
    void save().catch((err) => {
      state.setActionError(err instanceof Error ? err.message : "Could not approve benefit");
    });
  };

  if (loading) return <WorkspaceLoadingSkeleton />;
  if (loadError || !workspace) {
    return (
      <Card className="grid gap-3 p-6 m-4" role="alert">
        <h1 className="text-xl font-bold text-[var(--rl-text-strong)]">Could not load quotation</h1>
        <p className="text-sm text-[var(--rl-text)]">{loadError || "The quotation workspace is unavailable."}</p>
        <Button className="w-fit" onClick={() => reload().catch(() => undefined)}>Retry</Button>
      </Card>
    );
  }

  const companyName = workspace.pinned_names?.company_name;
  const visibleCols = resizer.visiblePanels;

  const renderPanelContent = (panelKey: WorkspacePanelKey) => {
    if (panelKey === "pdf") {
      return (
        <div className="w-full min-w-0 lg:h-full lg:overflow-hidden">
          <Card className="h-[520px] lg:h-full p-2 flex flex-col">
            <div className="flex items-center justify-between px-1 pb-1.5 border-b border-[var(--rl-border)] mb-1 shrink-0">
              <span className="text-xs font-bold text-[var(--rl-text-strong)]">Source Quotation PDF</span>
              <div className="flex items-center gap-1">
                {workspace.uploaded_file_id && (
                  <>
                    <a
                      href={fileUrl(`/uploaded-files/${workspace.uploaded_file_id}/content`)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 h-6 px-2 text-[11px] font-semibold rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:bg-neutral-50 hover:border-neutral-400 shadow-2xs transition-colors cursor-pointer"
                      title="Open uploaded PDF in full browser tab"
                    >
                      <ArrowSquareOut size={12} weight="bold" />
                      <span>Open Tab</span>
                    </a>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="h-6 px-2 text-[11px] gap-1 cursor-pointer"
                      onClick={() => {
                        const srcUrl = fileUrl(`/uploaded-files/${workspace.uploaded_file_id}/content?download=true`);
                        const dlToken = sanitizeDownloadToken(formValues.vehicle_no || id, id.slice(0, 8));
                        exports.triggerDownload(srcUrl, `source_quotation_${dlToken}.pdf`);
                      }}
                      title="Download original uploaded PDF"
                    >
                      <DownloadSimple size={12} weight="bold" /> Download
                    </Button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => resizer.setPdfOpen(false)}
                  className="p-1 text-gray-400 hover:text-gray-900 rounded cursor-pointer"
                  title="Close PDF panel"
                  aria-label="Close PDF panel"
                >
                  <X size={14} weight="bold" />
                </button>
              </div>
            </div>
            {workspace.uploaded_file_id ? (
              <iframe
                title="Source quotation PDF"
                src={fileUrl(`/uploaded-files/${workspace.uploaded_file_id}/content`)}
                className={`flex-1 min-h-0 w-full rounded border bg-white ${resizer.isDragging ? "pointer-events-none" : ""}`}
              />
            ) : (
              <div className="flex-1 min-h-0 w-full rounded border border-dashed border-[var(--rl-border)] bg-neutral-50/70 flex flex-col items-center justify-center p-6 text-center text-xs text-[var(--rl-text-muted)]">
                <p className="font-semibold text-[var(--rl-text-strong)] mb-1">No source quotation PDF attached</p>
                <p>This quotation was created manually or without an uploaded source PDF.</p>
              </div>
            )}
          </Card>
        </div>
      );
    }

    if (panelKey === "form") {
      return (
        <div className="w-full min-w-0 lg:h-full lg:overflow-y-auto pr-0 lg:pr-0.5">
          <section aria-label="Template configuration and extracted values" className="grid grid-cols-1 gap-3 content-start pb-6">
            {/* Compact Context Overview Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-2.5 py-1.5 text-xs shadow-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] text-[var(--rl-text-muted)]">Insurer: <strong className="rounded bg-gray-100 px-1.5 py-0.5 font-bold text-gray-900 border">{companyName || "Standard"}</strong></span>
                <span className="text-[11px] text-[var(--rl-text-muted)]">Vehicle: <strong className="rounded bg-blue-50 px-1.5 py-0.5 font-bold text-blue-700 border">{formValues.vehicle_type || "Car"}</strong></span>
                <span className="text-[11px] text-[var(--rl-text-muted)]">Model: <strong className="truncate font-bold text-gray-900 max-w-[140px]">{formValues.car_model || "—"}</strong></span>
                {workspace?.is_referred_case && (
                  <span
                    className="rounded bg-amber-100 text-amber-950 border border-amber-300 px-1.5 py-0.5 text-[10px] font-bold uppercase"
                    title="Referred Case: customer & vehicle specs are auto-filled from the ledger. Client PDF exports look like a normal standalone quotation."
                  >
                    REF · Ledger Hydrated
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => resizer.setFormCollapsed(true)}
                className="hidden lg:flex p-1 text-gray-400 hover:text-gray-900 cursor-pointer"
                title="Close Form panel"
                aria-label="Close Form panel"
              >
                <X size={14} weight="bold" />
              </button>
            </div>

            {!workspace?.is_test && !workspace?.tenure_id && Boolean(workspace?.display_options?.needs_ledger_assignment) && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
                <span>
                  This upload is unassigned — assign it to an existing or new ledger to hydrate specs.
                </span>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => setAssignLedgerOpen(true)}
                  className="h-7 px-2.5 text-[11px] bg-[#1b1717] hover:bg-black text-white font-bold"
                >
                  Assign to Ledger
                </Button>
              </div>
            )}

            <TemplateConfigCard
              workspace={workspace}
              templateCollapsed={templateCollapsed}
              setTemplateCollapsed={setTemplateCollapsed}
              publishedTemplates={catalog.publishedTemplates}
              selectedRevisionId={catalog.selectedRevisionId}
              templatesLoading={catalog.templatesLoading}
              selectTemplateDirectly={catalog.selectTemplateDirectly}
              templateError={catalog.templateError}
              templateImpact={catalog.templateImpact}
              confirmTemplateSelection={() => {
                if (catalog.templateImpact) catalog.selectTemplateDirectly(catalog.templateImpact.target.template_revision_id);
              }}
              setTemplateImpact={catalog.setTemplateImpact}
              companyName={companyName}
              companies={catalog.companies}
              pinLoading={catalog.pinLoading}
              pinCatalog={catalog.pinCatalog}
              productOptions={catalog.productOptions}
              categorizedProducts={catalog.categorizedProducts}
              handlePackageSelect={catalog.handlePackageSelect}
              syncHighlight={state.syncHighlight}
              formatProductLabel={(name) => name}
              pinPackageTier={catalog.pinPackageTier}
              allBenefitPresets={catalog.allBenefitPresets}
              selectedBenefitPreset={catalog.selectedBenefitPreset}
              handleSelectBenefitPreset={catalog.handleSelectBenefitPreset}
              extrasDisplayMode={state.extrasDisplayMode}
              handleExtrasDisplayModeChange={state.handleExtrasDisplayModeChange}
              isDesign2={catalog.isDesign2}
              showDesign2Schedule={state.showDesign2Schedule}
              toggleDesign2Schedule={state.toggleDesign2Schedule}
            />

            <PolicyFieldsCard
              workspace={workspace}
              formValues={formValues}
              setFormValues={setFormValues}
              previousValuesRef={state.previousValuesRef}
              extractedValuesCollapsed={extractedValuesCollapsed}
              setExtractedValuesCollapsed={setExtractedValuesCollapsed}
              copiedInfo={exports.copiedInfo}
              handleCopyExtractedInfo={exports.handleCopyExtractedInfo}
              geminiQuotaInfo={conflictAndAi.geminiQuotaInfo}
              previewFields={previewFields}
              savingDiscount={state.savingDiscount}
              onApplyMotorDiscountPct={state.handleApplyMotorDiscountPct}
              companies={catalog.companies}
              roundTotal={state.roundTotal}
              toggleRoundTotal={state.toggleRoundTotal}
              isFieldModified={state.isFieldModified}
              getDetectedValue={state.getDetectedValue}
              handleResetField={state.handleResetField}
              commitField={state.commitField}
              commitFieldDirectly={state.commitFieldDirectly}
              syncHighlight={state.syncHighlight}
              setSyncHighlight={state.setSyncHighlight}
              companyWorkspace={catalog.companyWorkspace}
              categorizedProducts={catalog.categorizedProducts}
              pinCatalog={catalog.pinCatalog}
              highlightedFieldKey={highlightedFieldKey}
              onConfirmField={approveFieldAndPersist}
              fieldVisibility={state.fieldVisibility}
              onToggleFieldVisibility={state.toggleFieldVisibility}
              isReadOnly={Boolean(realtime && !realtime.canEdit)}
              remoteFocus={realtime?.primaryEditor?.field ?? null}
              remoteEditorName={realtime?.primaryEditor?.user_name || realtime?.primaryEditor?.user_email || realtime?.lockOwnerName || null}
              recentChanges={realtime?.recentChanges || {}}
              onHoverFocus={realtime?.canEdit ? realtime.reportHoverFocus : undefined}
            />

            <ExtractedBenefitsCard
              workspace={workspace}
              extractedBenefitsCollapsed={extractedBenefitsCollapsed}
              setExtractedBenefitsCollapsed={setExtractedBenefitsCollapsed}
              pinLoading={catalog.pinLoading}
              pinPackageTier={catalog.pinPackageTier}
              globalConcepts={globalConcepts}
              addConceptAsBenefit={benefits.addConceptAsBenefit}
              onQueue={benefits.onQueue}
              queueOperation={queueOperation}
              scheduleSave={state.scheduleSave}
              setToastMessage={state.setToastMessage}
            />
          </section>
        </div>
      );
    }

    if (panelKey === "preview") {
      return (
        <div className="w-full min-w-0 lg:h-full lg:overflow-hidden">
          <LivePreviewCard
            previewCollapsed={previewCollapsed}
            setPreviewCollapsed={setPreviewCollapsed}
            previewExpanded={previewExpanded}
            setPreviewExpanded={setPreviewExpanded}
            setPreviewColCollapsed={resizer.setPreviewColCollapsed}
            previewZoom={catalog.previewZoom}
            setPreviewZoom={catalog.setPreviewZoom}
            isDesign2={catalog.isDesign2}
            showDesign2Schedule={state.showDesign2Schedule}
            toggleDesign2Schedule={state.toggleDesign2Schedule}
            design2CardCount={catalog.design2CardCount}
            selectedBenefitPreset={catalog.selectedBenefitPreset}
            handleSelectBenefitPreset={catalog.handleSelectBenefitPreset}
            allBenefitPresets={catalog.allBenefitPresets}
            previewScrollRef={catalog.previewScrollRef}
            previewLoading={catalog.previewLoading}
            previewTemplate={catalog.previewTemplate}
            canvasH={catalog.canvasH}
            previewFields={previewFields}
            currentCards={benefits.currentCards}
            addonCards={benefits.addonCards}
            companyName={companyName}
            previewTemplateAssets={catalog.previewTemplateAssets}
            companyWorkspace={catalog.companyWorkspace}
            companies={catalog.companies}
            workspace={workspace}
            balancedElements={catalog.balancedElements}
            displayOptions={state.effectiveDisplayOptions}
            conceptAssets={{}}
            handleOpenNewQuotationTab={exports.handleOpenNewQuotationTab}
            openingPreviewTab={exports.openingPreviewTab}
          />
        </div>
      );
    }

    return (
      <div className="w-full min-w-0 lg:h-full lg:overflow-y-auto pl-0 lg:pl-0.5">
        <div className="pb-6">
          <BenefitsManagerPanel
            companyName={companyName}
            vehicleType={formValues.vehicle_type}
            onClosePanel={() => resizer.setBenefitsColCollapsed(true)}
            benefitsCollapsed={benefits.benefitsCollapsed}
            setBenefitsCollapsed={benefits.setBenefitsCollapsed}
            benefitsViewMode={benefits.benefitsViewMode}
            setBenefitsViewMode={benefits.setBenefitsViewMode}
            currentCards={benefits.currentCards}
            addonCards={benefits.addonCards}
            focCards={benefits.focCards}
            purchasedAddonCards={benefits.purchasedAddonCards}
            handleReset={benefits.handleReset}
            handleUndo={benefits.handleUndo}
            handleRedo={benefits.handleRedo}
            undoStack={benefits.undoStack}
            redoStack={benefits.redoStack}
            setModalTarget={benefits.setModalTarget}
            setShowGlobalModal={benefits.setShowGlobalModal}
            workspace={workspace}
            globalConcepts={globalConcepts}
            conceptAssets={{}}
            onQueue={benefits.onQueue}
            packPlanSelections={benefits.packPlanSelections}
            setPackPlanSelections={benefits.setPackPlanSelections}
            removePack={benefits.removePack}
            addPack={benefits.addPack}
            customLabel={benefits.customLabel}
            setCustomLabel={benefits.setCustomLabel}
            customValue={benefits.customValue}
            setCustomValue={benefits.setCustomValue}
            customPrice={benefits.customPrice}
            setCustomPrice={benefits.setCustomPrice}
            addCustomBenefit={benefits.addCustomBenefit}
            highlightedSelectionId={highlightedSelectionId}
            onApproveBenefit={approveBenefitAndPersist}
          />
        </div>
      </div>
    );
  };

  return (
    <div className="flex flex-col lg:h-[calc(100dvh-45px)] lg:overflow-hidden">
      {workspace.is_test ? (
        <div
          role="status"
          className="shrink-0 flex flex-wrap items-center justify-between gap-2 bg-amber-50 border-b border-amber-300 px-3 py-1.5 text-xs font-semibold text-amber-950"
        >
          <span className="inline-flex items-center gap-1.5">
            <Flask size={14} weight="bold" className="text-amber-700 shrink-0" />
            <span>SANDBOX TEST SESSION — Isolated from live Client Records, Tenures &amp; Hit/Miss Tracking</span>
          </span>
          <span className="rounded bg-amber-200/70 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-950">
            /sessions/sandbox/{workspace.session_id}
          </span>
        </div>
      ) : null}
      <ReviewHeaderCard
        workspace={
          subagentOverride ? { ...workspace, subagent: subagentOverride } : workspace
        }
        companyName={companyName}
        mutation={mutation}
        formValues={formValues}
        previewFields={previewFields}
        onBack={onBack}
        pdfOpen={resizer.pdfOpen}
        setPdfOpen={resizer.setPdfOpen}
        formCollapsed={resizer.formCollapsed}
        setFormCollapsed={resizer.setFormCollapsed}
        previewColCollapsed={resizer.previewColCollapsed}
        setPreviewColCollapsed={resizer.setPreviewColCollapsed}
        benefitsColCollapsed={resizer.benefitsColCollapsed}
        setBenefitsColCollapsed={resizer.setBenefitsColCollapsed}
        saveAndCheckLearning={state.saveAndCheckLearning}
        copiedPng={exports.copiedPng}
        copyingPng={exports.copyingPng}
        handleCopyPng={() => {
          if (enforceSubagentGate) {
            toast("Assign a Subagent (or mark Individual) before exporting.", "warning");
            setSubagentGateMessage("Assign a Subagent (or mark Individual) before exporting.");
            setSubagentModalOpen(true);
            return;
          }
          exports.handleCopyPng();
        }}
        downloadingPng={exports.downloadingPng}
        handleDownloadPng={() => {
          if (enforceSubagentGate) {
            toast("Assign a Subagent (or mark Individual) before exporting.", "warning");
            setSubagentGateMessage("Assign a Subagent (or mark Individual) before exporting.");
            setSubagentModalOpen(true);
            return;
          }
          exports.handleDownloadPng();
        }}
        ownershipConflict={conflictAndAi.ownershipConflict}
        handleDownloadPdf={() => {
          if (enforceSubagentGate) {
            toast("Assign a Subagent (or mark Individual) before exporting PDF.", "warning");
            setSubagentGateMessage("Assign a Subagent (or mark Individual) before exporting PDF.");
            setSubagentModalOpen(true);
            return;
          }
          exports.handleDownloadPdf();
        }}
        pdfLoading={exports.pdfLoading}
        handleCopySummary={exports.handleCopyExtractedInfo}
        copiedSummary={exports.copiedInfo}
        redetecting={deepRedetect.isRunning}
        onStartRedetect={() => void deepRedetect.startSessionRedetect(workspace.session_id)}
        onResetLayout={resizer.resetLayout}
        hasCustomLayout={resizer.hasCustomLayout}
        subagentHighlighted={enforceSubagentGate}
        onOpenSubagentModal={() => {
          setSubagentGateMessage(null);
          setSubagentModalOpen(true);
        }}
        tenureStage={state.effectiveTenureStage}
        tenureCheckedAt={state.effectiveCheckedAt}
        tenureCheckedBy={state.effectiveCheckedBy}
        sessionCheckedAt={state.effectiveSessionCheckedAt}
        sessionCheckedBy={state.effectiveSessionCheckedBy}
        isSessionChecked={state.isCurrentSessionChecked}
        isAutoCheckedByPolicy={state.isAutoCheckedByPolicy}
        markingChecked={state.markingChecked}
        onMarkChecked={() => state.setMarkCheckedModalOpen(true)}
        onOpenChangeLog={workspace?.tenure_id ? () => setChangeLogOpen(true) : undefined}
      />

      <section className="flex flex-col flex-1 min-h-0 gap-1 w-full px-1.5 py-1">
        <div className="shrink-0 flex flex-col gap-1.5 empty:hidden">
          <DeepRedetectProgressBanner
            job={deepRedetect.job}
            elapsedSeconds={deepRedetect.elapsedSeconds}
            cancelling={deepRedetect.cancelling}
            onCancel={() => void deepRedetect.cancelRedetect()}
            onDismiss={deepRedetect.dismissBanner}
          />
          {syncingRemote && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-indigo-200 bg-indigo-50 px-3 py-1 text-[11px] font-semibold text-indigo-800"
            >
              <ArrowsClockwise size={13} weight="bold" className="animate-spin shrink-0" />
              <span>Syncing latest ledger &amp; quotation changes...</span>
            </div>
          )}
          {realtime && (
            <RealtimePresenceBanner
              connected={realtime.connected}
              otherEditors={realtime.otherEditors}
              primaryEditor={realtime.primaryEditor}
              isPrimaryEditor={realtime.isPrimaryEditor}
              pendingUpdate={realtime.pendingUpdate}
              observerOnly={isFollowing}
              onRefreshNow={() => void realtime.refreshNow()}
              onDismissPending={realtime.dismissPendingUpdate}
            />
          )}
          {state.actionError || mutation.saveError ? (
            <div role="alert" className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] p-2.5 text-xs font-semibold text-[var(--rl-red)]">
              {state.actionError || mutation.saveError}
            </div>
          ) : null}

          <ReviewBanners
            ownershipConflict={conflictAndAi.ownershipConflict}
            setConflictModalOpen={conflictAndAi.setConflictModalOpen}
            formValues={formValues}
            workspace={workspace}
            onRefresh={() => reload({ silent: true })}
            onDismissOwnerChangeAlert={async () => {
              queueOperation(
                { op: "update_display_options", options: { owner_change_alert: null } },
                "display_options.owner_change_alert"
              );
              await save();
            }}
          />

          <ReviewAttentionBar
            workspace={workspace}
            currentCards={benefits.currentCards}
            addonCards={benefits.addonCards}
            formValues={formValues}
            onConfirmField={approveFieldAndPersist}
            onConfirmBundleTier={(selectionId) => {
              queueOperation(
                { op: "benefit_update", selection_id: selectionId, confirm_plan_tier: true },
                `benefits.${selectionId}.plan_tier`
              );
              void save().catch((err) => {
                state.setActionError(err instanceof Error ? err.message : "Could not approve benefit");
              });
            }}
            onApproveBenefit={approveBenefitAndPersist}
            onJumpToItem={(item) => {
              // Auto-open Source PDF on the left so staff can verify immediately
              resizer.setPdfOpen(true);
              if (item.kind === "field" && item.fieldKey) {
                resizer.setFormCollapsed(false);
                setExtractedValuesCollapsed(false);
                setHighlightedFieldKey(item.fieldKey);
                setHighlightedSelectionId(null);
                if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
                highlightTimerRef.current = setTimeout(() => setHighlightedFieldKey(null), 2500);
                const fieldKey = item.fieldKey;
                requestAnimationFrame(() => {
                  setTimeout(() => {
                    const el =
                      document.querySelector(`[data-field-key="${fieldKey}"]`) ||
                      document.getElementById(`workspace-field-${fieldKey}`);
                    if (el instanceof HTMLElement) {
                      el.scrollIntoView({ behavior: "smooth", block: "center" });
                      const input = el.querySelector("input, select, textarea");
                      if (input instanceof HTMLElement) {
                        input.focus({ preventScroll: true });
                      }
                    }
                  }, 60);
                });
                return;
              }
              if (item.kind === "bundle" && item.selectionId) {
                resizer.setBenefitsColCollapsed(false);
                benefits.setBenefitsCollapsed(false);
                setHighlightedSelectionId(item.selectionId);
                setHighlightedFieldKey(null);
                if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
                highlightTimerRef.current = setTimeout(() => setHighlightedSelectionId(null), 2500);
                const selId = item.selectionId;
                requestAnimationFrame(() => {
                  setTimeout(() => {
                    const el =
                      document.querySelector(`[data-selection-id="${selId}"]`) ||
                      document.getElementById(`workspace-benefit-${selId}`);
                    if (el instanceof HTMLElement) {
                      el.scrollIntoView({ behavior: "smooth", block: "center" });
                    }
                  }, 60);
                });
              }
            }}
          />
        </div>

        {/* 4-Column Horizontal Workspace: Source PDF | Form | Preview | Benefit Edit */}
        <div className="flex flex-col flex-1 min-h-0 w-full relative">
          {visibleCols.length === 0 ? (
            <Card className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
              <p className="text-sm font-semibold text-[var(--rl-text-strong)]">All workspace panels are closed.</p>
              <div className="flex flex-wrap items-center justify-center gap-2">
                <Button size="sm" variant="secondary" onClick={() => resizer.setPdfOpen(true)}>Show Source PDF</Button>
                <Button size="sm" variant="secondary" onClick={() => resizer.setFormCollapsed(false)}>Show Form</Button>
                <Button size="sm" variant="secondary" onClick={() => resizer.setPreviewColCollapsed(false)}>Show Preview</Button>
                <Button size="sm" variant="primary" onClick={() => resizer.setBenefitsColCollapsed(false)}>Show Benefit Edit</Button>
              </div>
            </Card>
          ) : resizer.isDesktop ? (
            <Group
              key={resizer.layoutSignature}
              groupRef={resizer.groupRef}
              orientation="horizontal"
              defaultLayout={resizer.activeDefaultLayout}
              onLayoutChanged={resizer.handleLayoutChanged}
              className={`flex-1 min-h-0 w-full items-stretch ${resizer.isDragging ? "select-none" : ""}`}
            >
              {visibleCols.map((panelKey, idx) => {
                const prevKey = idx > 0 ? visibleCols[idx - 1] : null;
                const limits = PANEL_SIZE_LIMITS[panelKey];
                return (
                  <React.Fragment key={panelKey}>
                    {prevKey ? (
                      <Separator
                        onPointerDown={resizer.startSeparatorDrag}
                        aria-label={`Resize ${prevKey} and ${panelKey} panels`}
                        title="Drag to resize column (double-click to reset)"
                        className="group relative w-2.5 mx-0.5 flex items-center justify-center cursor-col-resize self-stretch z-10 shrink-0 select-none"
                      >
                        <div
                          className={`pointer-events-none absolute inset-y-0 left-1/2 -translate-x-1/2 w-[1.5px] transition-colors ${
                            resizer.isDragging ? "bg-black" : "bg-[#52525b] group-hover:bg-black"
                          }`}
                        />
                        <div
                          className={`relative z-10 w-1.5 h-20 rounded-full transition-colors ${
                            resizer.isDragging ? "bg-black" : "bg-[#3f3f46] group-hover:bg-black"
                          }`}
                        />
                      </Separator>
                    ) : null}
                    <Panel
                      id={panelKey}
                      defaultSize={`${resizer.activeDefaultLayout[panelKey]}%`}
                      minSize={limits.min}
                      maxSize={limits.max}
                      className="min-w-0 h-full"
                    >
                      {renderPanelContent(panelKey)}
                    </Panel>
                  </React.Fragment>
                );
              })}
            </Group>
          ) : (
            <div className="flex flex-col gap-2 w-full">
              {visibleCols.map((panelKey) => (
                <React.Fragment key={panelKey}>
                  {renderPanelContent(panelKey)}
                </React.Fragment>
              ))}
            </div>
          )}
        </div>

        <ReviewModals
          showGlobalModal={benefits.showGlobalModal}
          setShowGlobalModal={benefits.setShowGlobalModal}
          modalTarget={benefits.modalTarget}
          globalSearch={benefits.globalSearch}
          setGlobalSearch={benefits.setGlobalSearch}
          modalFilter={benefits.modalFilter}
          setModalFilter={benefits.setModalFilter}
          companyName={companyName}
          globalConcepts={globalConcepts}
          isExcludedForVehicle={benefits.isExcludedForVehicle}
          insurerConceptKeys={benefits.insurerConceptKeys}
          GLOBAL_BENEFIT_KEYS={GLOBAL_BENEFIT_KEYS}
          filteredConcepts={globalConcepts.filter((c) => {
            if (benefits.isExcludedForVehicle(c)) return false;
            if (benefits.modalFilter === "insurer") {
              if (!benefits.insurerConceptKeys.has(c.concept_key) && !benefits.insurerConceptKeys.has(c.id)) return false;
            } else if (benefits.modalFilter === "global") {
              if (!GLOBAL_BENEFIT_KEYS.has(c.concept_key)) return false;
            } else if (benefits.modalFilter === "addons") {
              if (GLOBAL_BENEFIT_KEYS.has(c.concept_key)) return false;
            }
            const q = benefits.globalSearch.trim().toLowerCase();
            if (!q) return true;
            return (
              c.label.toLowerCase().includes(q) ||
              c.concept_key.toLowerCase().includes(q) ||
              (c.description || "").toLowerCase().includes(q)
            );
          })}
          fileUrl={fileUrl}
          addConceptAsBenefit={benefits.addConceptAsBenefit}
          conflictModalOpen={conflictAndAi.conflictModalOpen}
          setConflictModalOpen={conflictAndAi.setConflictModalOpen}
          ownershipConflict={conflictAndAi.ownershipConflict}
          selectedResolution={conflictAndAi.selectedResolution}
          setSelectedResolution={conflictAndAi.setSelectedResolution}
          resolutionNotes={conflictAndAi.resolutionNotes}
          setResolutionNotes={conflictAndAi.setResolutionNotes}
          resolvingConflict={conflictAndAi.resolvingConflict}
          handleResolveConflict={conflictAndAi.handleResolveConflict}
          toastMessage={state.toastMessage}
          onDismissToast={() => state.setToastMessage(null)}
          pendingExportAction={exports.pendingExportAction}
          setPendingExportAction={exports.setPendingExportAction}
          confirmAndExecuteExport={exports.confirmAndExecuteExport}
          markCheckedModalOpen={state.markCheckedModalOpen}
          setMarkCheckedModalOpen={state.setMarkCheckedModalOpen}
          markingChecked={state.markingChecked}
          markCheckedError={state.markCheckedError}
          onConfirmMarkChecked={state.handleConfirmMarkChecked}
        />

        <UnsavedChangesBar
          mutation={mutation}
          onSave={state.saveAndCheckLearning}
          onDiscard={discard}
        />

        {workspace.tenure_id && !workspace.is_test && (
          <SubagentAssignDialog
            open={subagentModalOpen}
            onOpenChange={(open) => {
              setSubagentModalOpen(open);
              if (!open) setSubagentGateMessage(null);
            }}
            target={{
              tenureId: workspace.tenure_id,
              vehicleNo: formValues.vehicle_no || undefined,
              customerName: formValues.customer_name || undefined,
              isBusinessAccount: Boolean(effectiveSubagent?.is_business_account),
              companyName: effectiveSubagent?.company_name ?? formValues.customer_name ?? undefined,
              companyVehiclesCount: effectiveSubagent?.company_vehicles_count,
              currentMode: effectiveSubagent?.mode ?? "unassigned",
              currentSubagentId: effectiveSubagent?.subagent_id ?? null,
              currentScope: effectiveSubagent?.scope ?? null,
            }}
            subagents={subagents}
            gateMessage={subagentGateMessage}
            onSubagentsChanged={reloadSubagents}
            onAssigned={async (result) => {
              setSubagentGateMessage(null);
              if (result.subagent) {
                setSubagentOverride(result.subagent);
              } else {
                setSubagentOverride({
                  mode: result.mode,
                  subagent_id: result.subagent_id,
                  subagent_name: result.subagent_name,
                  whatsapp_number: result.whatsapp_number,
                });
              }
              await reload();
            }}
          />
        )}

        <AssignLedgerModal
          open={assignLedgerOpen}
          onClose={() => setAssignLedgerOpen(false)}
          sessionId={workspace.session_id}
          initialVehicleNo={formValues.vehicle_no || null}
          initialChassisNo={formValues.chassis_no || null}
          initialCustomerName={formValues.customer_name || null}
          initialIsRef={Boolean(workspace.is_referred_case)}
          onAssigned={async () => {
            await reload();
          }}
        />

        <WorkspaceChangeLogDrawer
          tenureId={changeLogOpen ? (workspace?.tenure_id ?? null) : null}
          vehicleLabel={formValues.vehicle_no || null}
          customerName={formValues.customer_name || null}
          onClose={() => setChangeLogOpen(false)}
        />
      </section>
    </div>
  );
}
