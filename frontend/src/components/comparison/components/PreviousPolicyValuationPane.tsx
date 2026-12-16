"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import { PencilSimple, ShieldCheck, UploadSimple } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type {
  CompanyAddonCatalog,
  DynamicAddonDefinition,
  PolicyTimelineCardData,
  PolicyTimelinePayload,
  RoundingMode,
  TenureAddonConfig,
  TenureSpec,
} from "../types";
import { PolicyBentoCard } from "./PolicyBentoCard";
import { PolicyYearTabs } from "./PolicyYearTabs";

export interface PreviousPolicyValuationPaneProps {
  tenure: TenureSpec;
  previous_policy?: any;
  covernote_policy?: any;
  policy_timeline?: PolicyTimelinePayload;
  recommended_sum_insured: Record<string, number>;
  ncd?: {
    current: number | null;
    previous?: number | null;
    next: number | null;
    future?: number | null;
    source?: string | null;
    pdf_ncd?: number | null;
    conflict?: {
      has_conflict: boolean;
      values: number[];
      by_company?: Array<{ company: string; ncd: number; session_id?: string | null }>;
      message?: string;
    } | null;
    previous_tenure_id?: string | null;
    future_tenure_id?: string | null;
    current_period?: string;
    previous_period?: string;
    next_period?: string;
    future_period?: string;
    has_previous_policy?: boolean;
  } | null;
  tenureId: string;
  isUnlinkingCovernote: boolean;
  roundingMode?: RoundingMode;
  activeDynamicAddons?: DynamicAddonDefinition[];
  dynamicAddonCatalog?: DynamicAddonDefinition[];
  companyAddonCatalogs?: Record<string, CompanyAddonCatalog>;
  tenureAddonConfig?: TenureAddonConfig | null;
  showBundleRow?: boolean;
  hasAnyBundles?: boolean;
  onUpdateAddonConfig?: (patch: Record<string, any>) => Promise<void>;
  isReadOnly?: boolean;
  remoteFocus?: string | null;
  onFocusField?: (fieldKey: string | null) => void;
  onOpenNcdModal: () => void;
  onUploadPreviousPolicy?: (file: File) => Promise<void>;
  onUploadTimelinePolicy?: (
    file: File,
    direction: "previous" | "future",
    targetTenureId?: string,
    targetYear?: number
  ) => Promise<void>;
  isUploadingPrevPolicy?: boolean;
  onUnlinkCovernote: () => void;
  onUnlinkTimelineCovernote?: (targetTenureId: string, periodLabel: string) => Promise<void>;
  isTogglingPolicyIssue?: boolean;
  onTogglePolicyIssued?: (confirmIssued: boolean) => Promise<void>;
  onOpenEditCovernote?: () => void;
  onOpenEditTimelineCard?: (card: PolicyTimelineCardData) => void;
  onPatchCovernoteField?: (patch: Record<string, any>) => Promise<void>;
  onPatchTimelinePolicy?: (
    targetTenureId: string,
    patch: Record<string, any>,
    periodLabel: string
  ) => Promise<void>;
  onRedetectPolicy?: (sessionId: string) => void;
  redetectingSessionId?: string | null;
  onOpenWorkspace?: (url: string, openInNewTab?: boolean) => void;
  onViewPdf?: (session: { sessionId: string; companyName: string; uploadedFileId?: string | null }) => void;
  activePdfFileId?: string | null;
  onActiveTabChange?: (selection: {
    prevTenureId: string | null;
    futureTenureId: string | null;
  }) => void;
}

export function PreviousPolicyValuationPane({
  tenure,
  previous_policy,
  covernote_policy,
  policy_timeline,
  recommended_sum_insured,
  ncd,
  tenureId,
  isUnlinkingCovernote,
  roundingMode = "exact",
  activeDynamicAddons = [],
  dynamicAddonCatalog,
  companyAddonCatalogs = {},
  tenureAddonConfig = null,
  showBundleRow = false,
  hasAnyBundles = false,
  onUpdateAddonConfig,
  isReadOnly = false,
  remoteFocus,
  onFocusField,
  onOpenNcdModal,
  onUploadPreviousPolicy,
  onUploadTimelinePolicy,
  isUploadingPrevPolicy = false,
  onUnlinkCovernote,
  onUnlinkTimelineCovernote,
  isTogglingPolicyIssue = false,
  onTogglePolicyIssued,
  onOpenEditCovernote,
  onOpenEditTimelineCard,
  onPatchCovernoteField,
  onPatchTimelinePolicy,
  onRedetectPolicy,
  redetectingSessionId = null,
  onOpenWorkspace,
  onViewPdf,
  activePdfFileId = null,
  onActiveTabChange,
}: PreviousPolicyValuationPaneProps) {
  const formatNcdPct = (val: number | null | undefined): string =>
    val == null ? "—" : `${parseFloat(Number(val).toFixed(2))}%`;
  const prevFileInputRef = React.useRef<HTMLInputElement>(null);
  const addPrevBoxFileRef = React.useRef<HTMLInputElement>(null);
  const addFutureBoxFileRef = React.useRef<HTMLInputElement>(null);
  const [showAddPrevSlot, setShowAddPrevSlot] = React.useState(false);
  const [showAddFutureSlot, setShowAddFutureSlot] = React.useState(false);

  const priorYear = tenure.coverage_start_date
    ? new Date(tenure.coverage_start_date).getFullYear() - 1
    : new Date().getFullYear() - 1;
  const currentYear = tenure.coverage_start_date
    ? new Date(tenure.coverage_start_date).getFullYear()
    : new Date().getFullYear();
  const cn = covernote_policy;

  const prevCardsAll: PolicyTimelineCardData[] = React.useMemo(() => {
    if (policy_timeline?.previous_policies) return policy_timeline.previous_policies;
    if (
      previous_policy &&
      (previous_policy.insurer ||
        previous_policy.sum_insured > 0 ||
        previous_policy.ncd_percentage != null)
    ) {
      return [previous_policy as PolicyTimelineCardData];
    }
    return [];
  }, [policy_timeline, previous_policy]);

  const futureCardsAll: PolicyTimelineCardData[] = React.useMemo(
    () => policy_timeline?.future_policies || [],
    [policy_timeline]
  );

  // Chronological order for tabs: oldest left -> immediate prior right (e.g. 2024, 2025)
  const prevChrono = React.useMemo(() => [...prevCardsAll].reverse(), [prevCardsAll]);
  const futureChrono = futureCardsAll;

  const [selectedPrevTenureId, setSelectedPrevTenureId] = React.useState<string | null>(
    () => prevCardsAll[0]?.tenure_id ?? null
  );
  const [selectedFutureTenureId, setSelectedFutureTenureId] = React.useState<string | null>(
    () => futureCardsAll[0]?.tenure_id ?? null
  );
  const prevIdsRef = React.useRef<Set<string>>(new Set(prevCardsAll.map((c) => c.tenure_id)));
  const futureIdsRef = React.useRef<Set<string>>(new Set(futureCardsAll.map((c) => c.tenure_id)));

  // Keep selected Previous tab valid & auto-select newly uploaded years
  React.useEffect(() => {
    const newlyAdded = prevCardsAll.find((c) => !prevIdsRef.current.has(c.tenure_id));
    prevIdsRef.current = new Set(prevCardsAll.map((c) => c.tenure_id));
    if (newlyAdded) {
      setSelectedPrevTenureId(newlyAdded.tenure_id);
      return;
    }
    if (!selectedPrevTenureId || !prevCardsAll.some((c) => c.tenure_id === selectedPrevTenureId)) {
      setSelectedPrevTenureId(prevCardsAll[0]?.tenure_id ?? null);
    }
  }, [prevCardsAll, selectedPrevTenureId]);

  // Keep selected Future tab valid & auto-select newly uploaded years
  React.useEffect(() => {
    const newlyAdded = futureCardsAll.find((c) => !futureIdsRef.current.has(c.tenure_id));
    futureIdsRef.current = new Set(futureCardsAll.map((c) => c.tenure_id));
    if (newlyAdded) {
      setSelectedFutureTenureId(newlyAdded.tenure_id);
      return;
    }
    if (
      !selectedFutureTenureId ||
      !futureCardsAll.some((c) => c.tenure_id === selectedFutureTenureId)
    ) {
      setSelectedFutureTenureId(futureCardsAll[0]?.tenure_id ?? null);
    }
  }, [futureCardsAll, selectedFutureTenureId]);

  React.useEffect(() => {
    onActiveTabChange?.({
      prevTenureId: selectedPrevTenureId,
      futureTenureId: selectedFutureTenureId,
    });
  }, [selectedPrevTenureId, selectedFutureTenureId, onActiveTabChange]);

  const activePrevCard =
    prevChrono.find((c) => c.tenure_id === selectedPrevTenureId) ?? prevCardsAll[0] ?? null;
  const activeFutureCard =
    futureChrono.find((c) => c.tenure_id === selectedFutureTenureId) ?? futureCardsAll[0] ?? null;

  const earliestPrevYear = prevChrono.length > 0 ? prevChrono[0].year - 1 : priorYear;
  const latestFutureYear =
    futureChrono.length > 0 ? futureChrono[futureChrono.length - 1].year + 1 : currentYear + 1;

  const handleUploadTimelineWrapper = async (
    file: File,
    direction: "previous" | "future",
    targetTenureId?: string,
    targetYear?: number
  ) => {
    if (onUploadTimelinePolicy) {
      await onUploadTimelinePolicy(file, direction, targetTenureId, targetYear);
    } else if (direction === "previous" && onUploadPreviousPolicy) {
      await onUploadPreviousPolicy(file);
    }
  };

  const canUploadPrev = Boolean(!isReadOnly && (onUploadTimelinePolicy || onUploadPreviousPolicy));
  const canUploadFuture = Boolean(!isReadOnly && onUploadTimelinePolicy);
  const resolveCompanyCatalog = (companyId?: string | null, companyName?: string | null): CompanyAddonCatalog | null => {
    if (companyId && companyAddonCatalogs[companyId]) {
      return companyAddonCatalogs[companyId];
    }
    const clean = String(companyName || "").trim().toLowerCase();
    if (!clean) return null;
    for (const cat of Object.values(companyAddonCatalogs)) {
      if (cat?.company_code && cat.company_code.toLowerCase() === clean) return cat;
    }
    return null;
  };

  return (
    <div id="tour-current-policy" className="space-y-2.5 min-w-0 w-full">
      {/* =================================================================== */}
      {/* ROW 1: PREVIOUS POLICY (Single active card + Year Tabs)             */}
      {/* =================================================================== */}
      <div className="space-y-1.5 min-w-0">
        <PolicyYearTabs
          label="Previous Policy"
          cards={prevChrono}
          selectedTenureId={activePrevCard?.tenure_id ?? null}
          onSelect={setSelectedPrevTenureId}
          canAdd={canUploadPrev && prevChrono.length > 0}
          addYear={earliestPrevYear}
          showAddSlot={showAddPrevSlot}
          onToggleAddSlot={() => setShowAddPrevSlot((v) => !v)}
          emptyHint={`Prior (${priorYear})`}
        />

        {showAddPrevSlot && canUploadPrev && (
          <div className="rounded-[var(--rl-radius)] border border-dashed border-neutral-300 bg-neutral-50/90 px-3 py-2 flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold text-[#1b1717] truncate">
              Add {earliestPrevYear} Policy PDF
            </span>
            <div className="flex items-center gap-1.5 shrink-0">
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={isUploadingPrevPolicy}
                onClick={() => addPrevBoxFileRef.current?.click()}
                icon={<UploadSimple size={11} weight="bold" />}
                className="min-h-[26px] h-7 px-2.5 text-[11px] bg-[#1b1717] hover:bg-black text-white"
                title="Upload Previous Policy PDF or Image — auto-assigns to this prior-year slot"
              >
                <span>{isUploadingPrevPolicy ? "Extracting..." : "Upload PDF"}</span>
              </Button>
              <button
                type="button"
                onClick={() => setShowAddPrevSlot(false)}
                className="text-[10px] font-semibold text-[#6e6e73] hover:text-[#1b1717] px-1 cursor-pointer"
              >
                Close
              </button>
            </div>
            <input
              ref={addPrevBoxFileRef}
              type="file"
              accept="application/pdf,image/*"
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) {
                  await handleUploadTimelineWrapper(file, "previous", undefined, earliestPrevYear);
                  setShowAddPrevSlot(false);
                }
              }}
            />
          </div>
        )}

        {activePrevCard ? (
          <PolicyBentoCard
            key={activePrevCard.tenure_id}
            role="previous"
            card={activePrevCard}
            tenureId={tenureId}
            currentYear={currentYear}
            roundingMode={roundingMode}
            dynamicAddonCatalog={dynamicAddonCatalog}
            companyCatalog={resolveCompanyCatalog(activePrevCard.company_id, activePrevCard.company_name || activePrevCard.insurer)}
            isReadOnly={isReadOnly}
            isUploading={isUploadingPrevPolicy}
            remoteFocus={remoteFocus}
            onPatchTimelinePolicy={onPatchTimelinePolicy}
            onOpenEditTimelineCard={onOpenEditTimelineCard}
            onUploadPolicyPdf={handleUploadTimelineWrapper}
            onUnlinkTimelineCovernote={onUnlinkTimelineCovernote}
            onRedetectPolicy={onRedetectPolicy}
            redetectingSessionId={redetectingSessionId}
            onOpenWorkspace={onOpenWorkspace}
            onFocusField={onFocusField}
          />
        ) : (
          <div className="rounded-[var(--rl-radius)] border border-dashed border-neutral-300 bg-neutral-50/70 p-3 min-w-0">
            <div className="flex items-center justify-between gap-2 pb-1.5 mb-2 border-b border-neutral-200/80">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#1b1717]">
                Previous Policy ({priorYear})
              </span>
              <span className="rounded-[var(--rl-radius-sm)] bg-neutral-200 text-[#454545] font-bold px-1.5 py-0.5 text-[9px] uppercase">
                No Record
              </span>
            </div>
            <p className="text-[11px] text-[#6e6e73] leading-snug mb-2">
              Upload last year&apos;s Cover Note or Quotation PDF to auto-extract baseline &amp; NCD.
            </p>
            {!isReadOnly && (
              <div className="flex items-center gap-1.5 flex-wrap">
                {canUploadPrev && (
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    loading={isUploadingPrevPolicy}
                    onClick={() => prevFileInputRef.current?.click()}
                    icon={<UploadSimple size={11} weight="bold" />}
                    className="min-h-[28px] h-7 px-2.5 text-[11px] bg-[#1b1717] hover:bg-black text-white flex-1"
                    title="Upload last year's Cover Note or Quotation PDF/Image — auto-assigns to Previous Policy"
                  >
                    <span>{isUploadingPrevPolicy ? "Extracting..." : "Upload Policy PDF"}</span>
                  </Button>
                )}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={onOpenNcdModal}
                  icon={<PencilSimple size={11} weight="bold" />}
                  className="min-h-[28px] h-7 px-2.5 text-[11px]"
                >
                  <span>Edit NCD</span>
                </Button>
              </div>
            )}
          </div>
        )}
      </div>

      {canUploadPrev && (
        <input
          ref={prevFileInputRef}
          type="file"
          accept="application/pdf,image/*"
          className="hidden"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) await handleUploadTimelineWrapper(file, "previous");
          }}
        />
      )}

      {/* =================================================================== */}
      {/* ROW 2: CURRENT POLICY                                               */}
      {/* =================================================================== */}
      {cn ? (
        <PolicyBentoCard
          role="current"
          covernote={cn}
          tenure={tenure}
          tenureId={tenureId}
          currentYear={currentYear}
          ncdPct={cn.ncd_percentage ?? tenure.ncd_percentage ?? null}
          roundingMode={roundingMode}
          activeDynamicAddons={activeDynamicAddons}
          dynamicAddonCatalog={dynamicAddonCatalog}
          companyCatalog={resolveCompanyCatalog(cn.company_id, cn.company_name)}
          tenureAddonConfig={tenureAddonConfig}
          showBundleRow={showBundleRow}
          hasAnyBundles={hasAnyBundles}
          onUpdateAddonConfig={onUpdateAddonConfig}
          isReadOnly={isReadOnly}
          isUnlinkingCovernote={isUnlinkingCovernote}
          isTogglingPolicyIssue={isTogglingPolicyIssue}
          remoteFocus={remoteFocus}
          onTogglePolicyIssued={onTogglePolicyIssued}
          onPatchCovernoteField={onPatchCovernoteField}
          onOpenEditCovernote={onOpenEditCovernote}
          onUnlinkCovernote={onUnlinkCovernote}
          onRedetectPolicy={onRedetectPolicy}
          redetectingSessionId={redetectingSessionId}
          onOpenWorkspace={onOpenWorkspace}
          onViewPdf={onViewPdf}
          activePdfFileId={activePdfFileId}
          onFocusField={onFocusField}
        />
      ) : (
        <div className="rounded-[var(--rl-radius)] border border-dashed border-neutral-300 bg-neutral-50/80 p-3 min-w-0">
          <div className="flex items-center justify-between gap-2 pb-1.5 mb-2 border-b border-neutral-200/80">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#1b1717]">
                Current Policy ({currentYear})
              </span>
              <span className="rounded-[var(--rl-radius-sm)] bg-neutral-200 text-[#1b1717] font-bold px-1.5 py-0.5 text-[9px] uppercase">
                Pending Issue
              </span>
            </div>
            <span className="rounded-[var(--rl-radius-sm)] bg-white text-[#6e6e73] px-1.5 py-0.5 text-[9.5px] font-semibold border border-[#e5e5ea]">
              Awaiting Cover Note
            </span>
          </div>
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-2 min-w-0">
              <div className="size-8 rounded-[var(--rl-radius-sm)] bg-white border border-[#e5e5ea] flex items-center justify-center text-[#6e6e73] shrink-0">
                <ShieldCheck size={17} weight="duotone" />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-bold text-[#1b1717]">No Official Policy Issued Yet</p>
                <p className="text-[10.5px] text-[#6e6e73] leading-snug">
                  Upload an issued Cover Note PDF to bind the {currentYear} policy.
                </p>
              </div>
            </div>
            <Link
              href={`/upload?mode=comparison&tenure_id=${tenureId}` as Route}
              className="min-h-[28px] h-7 px-2.5 rounded-[var(--rl-radius-sm)] bg-[#1b1717] hover:bg-black text-white text-[11px] font-semibold inline-flex items-center gap-1.5 shrink-0"
              title="Upload Cover Note, Quotation, or Ref (PDF/Image) — auto-assigns directly under this ledger"
            >
              <UploadSimple size={11} weight="bold" />
              <span>Upload Cover Note</span>
            </Link>
          </div>
        </div>
      )}

      {/* =================================================================== */}
      {/* ROW 3: FUTURE / RENEWAL POLICY (Single active card + Year Tabs)     */}
      {/* =================================================================== */}
      {(futureChrono.length > 0 || showAddFutureSlot || canUploadFuture) && (
        <div className="space-y-1.5 min-w-0">
          <PolicyYearTabs
            label="Future / Renewal"
            cards={futureChrono}
            selectedTenureId={activeFutureCard?.tenure_id ?? null}
            onSelect={setSelectedFutureTenureId}
            canAdd={canUploadFuture}
            addYear={latestFutureYear}
            showAddSlot={showAddFutureSlot}
            onToggleAddSlot={() => setShowAddFutureSlot((v) => !v)}
            emptyHint={`Next (${latestFutureYear})`}
          />

          {showAddFutureSlot && canUploadFuture && (
            <div className="rounded-[var(--rl-radius)] border border-dashed border-neutral-300 bg-neutral-50/90 px-3 py-2 flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold text-[#1b1717] truncate">
                Add {latestFutureYear} Renewal Policy PDF
              </span>
              <div className="flex items-center gap-1.5 shrink-0">
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  loading={isUploadingPrevPolicy}
                  onClick={() => addFutureBoxFileRef.current?.click()}
                  icon={<UploadSimple size={11} weight="bold" />}
                  className="min-h-[26px] h-7 px-2.5 text-[11px] bg-[#1b1717] hover:bg-black text-white"
                  title="Upload Future Policy PDF or Image — auto-assigns to this future-year slot"
                >
                  <span>{isUploadingPrevPolicy ? "Extracting..." : "Upload PDF"}</span>
                </Button>
                <button
                  type="button"
                  onClick={() => setShowAddFutureSlot(false)}
                  className="text-[10px] font-semibold text-[#6e6e73] hover:text-[#1b1717] px-1 cursor-pointer"
                >
                  Close
                </button>
              </div>
              <input
                ref={addFutureBoxFileRef}
                type="file"
                accept="application/pdf,image/*"
                className="hidden"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) {
                    await handleUploadTimelineWrapper(file, "future", undefined, latestFutureYear);
                    setShowAddFutureSlot(false);
                  }
                }}
              />
            </div>
          )}

          {activeFutureCard ? (
            <PolicyBentoCard
              key={activeFutureCard.tenure_id}
              role="future"
              card={activeFutureCard}
              tenureId={tenureId}
              currentYear={currentYear}
              roundingMode={roundingMode}
              dynamicAddonCatalog={dynamicAddonCatalog}
              companyCatalog={resolveCompanyCatalog(activeFutureCard.company_id, activeFutureCard.company_name || activeFutureCard.insurer)}
              isReadOnly={isReadOnly}
              isUploading={isUploadingPrevPolicy}
              remoteFocus={remoteFocus}
              onPatchTimelinePolicy={onPatchTimelinePolicy}
              onOpenEditTimelineCard={onOpenEditTimelineCard}
              onUploadPolicyPdf={handleUploadTimelineWrapper}
              onUnlinkTimelineCovernote={onUnlinkTimelineCovernote}
              onRedetectPolicy={onRedetectPolicy}
              redetectingSessionId={redetectingSessionId}
              onOpenWorkspace={onOpenWorkspace}
              onViewPdf={onViewPdf}
              activePdfFileId={activePdfFileId}
              onFocusField={onFocusField}
            />
          ) : !showAddFutureSlot ? (
            <div className="rounded-[var(--rl-radius)] border border-dashed border-neutral-300 bg-neutral-50/70 px-3 py-2 flex items-center justify-between gap-2">
              <span className="text-[11px] text-[#6e6e73]">
                No future renewal policy recorded yet ({latestFutureYear}).
              </span>
              {canUploadFuture && (
                <button
                  type="button"
                  onClick={() => setShowAddFutureSlot(true)}
                  className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[#1b1717] hover:bg-black text-white px-2.5 py-1 text-[10.5px] font-semibold cursor-pointer shrink-0"
                >
                  <UploadSimple size={11} weight="bold" />
                  <span>Add {latestFutureYear}</span>
                </button>
              )}
            </div>
          ) : null}
        </div>
      )}

      {/* =================================================================== */}
      {/* COMPACT UTILITY BENTO FOOTER: Recommended SI + NCD Entitlement      */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-0.5">
        <div className="rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white p-2.5 shadow-2xs">
          <span className="block text-[10px] font-bold uppercase tracking-wider text-[#1b1717] border-b border-[#e5e5ea] pb-1 mb-1.5">
            Recommended Sum Insured
          </span>
          <div className="space-y-1 text-[11px]">
            {Object.keys(recommended_sum_insured).length > 0 ? (
              Object.entries(recommended_sum_insured).map(([insurerKey, sumVal]) => (
                <div key={insurerKey} className="flex justify-between items-center gap-1">
                  <span className="text-[#454545] font-semibold truncate">{insurerKey}</span>
                  <span className="font-mono font-bold text-[#1b1717] shrink-0">
                    RM{" "}
                    {Number(sumVal).toLocaleString("en-MY", {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2,
                    })}
                  </span>
                </div>
              ))
            ) : (
              <p className="text-[10.5px] text-[#6e6e73] py-1">No underwriter sums recorded</p>
            )}
          </div>
        </div>

        <div className="rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white p-2.5 shadow-2xs space-y-1.5">
          <div className="flex items-center justify-between border-b border-[#e5e5ea] pb-1 gap-1">
            <span className="text-[10px] font-bold uppercase tracking-wider text-[#1b1717]">
              NCD Entitlement
            </span>
            <div className="flex items-center gap-1">
              {ncd?.source && (
                <span
                  className={`rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                    ncd.source === "covernote"
                      ? "bg-emerald-100 text-emerald-800"
                      : ncd.source === "manual"
                        ? "bg-amber-100 text-amber-800"
                        : "bg-neutral-100 text-[#454545]"
                  }`}
                  title={`NCD source for this policy: ${ncd.source}`}
                >
                  {ncd.source === "covernote" ? "CN" : ncd.source === "manual" ? "Manual" : "Quote"}
                </span>
              )}
              {!isReadOnly && (
                <button
                  type="button"
                  onClick={onOpenNcdModal}
                  className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] hover:border-[#1b1717] px-1.5 py-0.5 text-[10px] font-semibold text-[#1b1717] cursor-pointer"
                  title="Edit this policy's NCD (isolated to this year only)"
                >
                  <PencilSimple size={10} weight="bold" />
                  <span>Edit</span>
                </button>
              )}
            </div>
          </div>
          <div className="grid grid-cols-3 gap-1.5 text-center">
            <div
              className="rounded-[var(--rl-radius-sm)] bg-[#f5f5f7] p-1.5 border border-[#e5e5ea] cursor-default"
              title="Previous policy year's NCD (read-only reference)"
            >
              <span className="text-[9px] text-[#6e6e73] block font-bold uppercase">Previous</span>
              <span className="font-mono font-black text-xs text-[#1b1717] block">
                {formatNcdPct(activePrevCard?.ncd_percentage ?? ncd?.previous ?? ncd?.current ?? null)}
              </span>
            </div>
            <div
              onClick={() => {
                if (!isReadOnly) onOpenNcdModal();
              }}
              className={`rounded-[var(--rl-radius-sm)] bg-emerald-50/80 p-1.5 border border-emerald-200 ${
                isReadOnly ? "cursor-default" : "cursor-pointer hover:border-emerald-400"
              }`}
              title={isReadOnly ? "View-Only Mode" : "Click to edit current policy's NCD"}
            >
              <span className="text-[9px] text-emerald-800 block font-bold uppercase">Current</span>
              <span className="font-mono font-black text-xs text-emerald-800 block">
                {formatNcdPct(ncd?.next ?? tenure.ncd_percentage ?? null)}
              </span>
            </div>
            <div
              className="rounded-[var(--rl-radius-sm)] bg-[#f5f5f7] p-1.5 border border-[#e5e5ea] cursor-default"
              title="Next renewal policy year's NCD (populated from next year's quotation/cover note)"
            >
              <span className="text-[9px] text-[#6e6e73] block font-bold uppercase">Next</span>
              <span className="font-mono font-black text-xs text-[#1b1717] block">
                {formatNcdPct(activeFutureCard?.ncd_percentage ?? ncd?.future ?? null)}
              </span>
            </div>
          </div>
          {ncd?.conflict?.has_conflict && (
            <p className="text-[9.5px] font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 leading-tight">
              {ncd.conflict.message || `Quotes differ on NCD (${ncd.conflict.values.join("%, ")}%)`}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
