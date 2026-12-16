"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowsClockwise,
  ArrowSquareOut,
  CaretDown,
  CaretLeft,
  CaretRight,
  CaretUp,
  CheckCircle,
  PencilSimple,
  ShieldCheck,
  UploadSimple,
  Warning,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { formatBenefitCoverage, formatShortInsurerName } from "@/lib/benefit-utils";
import { CANONICAL_PERIL_CATALOG, PerilsChecklistEditor } from "./PerilsChecklistEditor";
import { InlineComparisonFieldEditor } from "./InlineComparisonFieldEditor";
import { PolicyBentoTiles } from "./PolicyBentoTiles";
import { formatMoneyWithRounding } from "../types";
import type {
  CompanyAddonCatalog,
  DynamicAddonDefinition,
  PolicyTimelineCardData,
  RoundingMode,
  TenureAddonConfig,
  TenureSpec,
} from "../types";

export interface PolicyBentoCardProps {
  role: "previous" | "current" | "future";
  card?: PolicyTimelineCardData;
  covernote?: any;
  tenure?: TenureSpec;
  tenureId: string;
  currentYear: number;
  ncdPct?: number | null;
  roundingMode?: RoundingMode;
  activeDynamicAddons?: DynamicAddonDefinition[];
  dynamicAddonCatalog?: DynamicAddonDefinition[];
  companyCatalog?: CompanyAddonCatalog | null;
  tenureAddonConfig?: TenureAddonConfig | null;
  showBundleRow?: boolean;
  hasAnyBundles?: boolean;
  onUpdateAddonConfig?: (patch: Record<string, any>) => Promise<void>;
  isReadOnly?: boolean;
  isUploading?: boolean;
  isUnlinkingCovernote?: boolean;
  isTogglingPolicyIssue?: boolean;
  remoteFocus?: string | null;
  onTogglePolicyIssued?: (confirmIssued: boolean) => Promise<void>;
  onPatchCovernoteField?: (patch: Record<string, any>) => Promise<void>;
  onPatchTimelinePolicy?: (
    targetTenureId: string,
    patch: Record<string, any>,
    periodLabel: string
  ) => Promise<void>;
  onOpenEditCovernote?: () => void;
  onOpenEditTimelineCard?: (card: PolicyTimelineCardData) => void;
  onUploadPolicyPdf?: (
    file: File,
    direction: "previous" | "future",
    targetTenureId?: string,
    targetYear?: number
  ) => Promise<void>;
  onUnlinkCovernote?: () => void;
  onUnlinkTimelineCovernote?: (targetTenureId: string, periodLabel: string) => Promise<void>;
  onRedetectPolicy?: (sessionId: string) => void;
  redetectingSessionId?: string | null;
  onOpenWorkspace?: (url: string, openInNewTab?: boolean) => void;
  onViewPdf?: (session: { sessionId: string; companyName: string; uploadedFileId?: string | null }) => void;
  activePdfFileId?: string | null;
  onFocusField?: (fieldKey: string | null) => void;
}

function pickRounded(
  mode: RoundingMode,
  exactVal: number | null | undefined,
  bnm5Val: number | null | undefined,
  wholeVal: number | null | undefined,
  fallbackVal: number | null | undefined
): string {
  const raw =
    mode === "whole"
      ? (wholeVal ?? exactVal ?? fallbackVal ?? 0)
      : mode === "5cent" || mode === "bnm5"
        ? (bnm5Val ?? exactVal ?? fallbackVal ?? 0)
        : (exactVal ?? fallbackVal ?? 0);
  return formatMoneyWithRounding(raw, mode);
}

export function PolicyBentoCard({
  role,
  card,
  covernote,
  tenure,
  tenureId,
  currentYear,
  ncdPct,
  roundingMode = "exact",
  activeDynamicAddons = [],
  dynamicAddonCatalog = [],
  companyCatalog = null,
  tenureAddonConfig = null,
  showBundleRow = false,
  hasAnyBundles = false,
  onUpdateAddonConfig,
  isReadOnly = false,
  isUploading = false,
  isUnlinkingCovernote = false,
  isTogglingPolicyIssue = false,
  remoteFocus,
  onTogglePolicyIssued,
  onPatchCovernoteField,
  onPatchTimelinePolicy,
  onOpenEditCovernote,
  onOpenEditTimelineCard,
  onUploadPolicyPdf,
  onUnlinkCovernote,
  onUnlinkTimelineCovernote,
  onRedetectPolicy,
  redetectingSessionId = null,
  onOpenWorkspace,
  onViewPdf,
  activePdfFileId = null,
  onFocusField,
}: PolicyBentoCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [confirmUnlink, setConfirmUnlink] = useState(false);
  const [unlinking, setUnlinking] = useState(false);
  const [canScrollLeft, setCanScrollLeft] = useState(false);
  const [canScrollRight, setCanScrollRight] = useState(false);
  const stripRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const isCurrent = role === "current";
  const isPrev = role === "previous";
  const targetTenureId = isCurrent ? tenureId : (card?.tenure_id ?? tenureId);

  const updateScrollArrows = useCallback(() => {
    const el = stripRef.current;
    if (!el) return;
    setCanScrollLeft(el.scrollLeft > 4);
    setCanScrollRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 4);
  }, []);

  useEffect(() => {
    updateScrollArrows();
    const el = stripRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const obs = new ResizeObserver(() => updateScrollArrows());
    obs.observe(el);
    return () => obs.disconnect();
  }, [updateScrollArrows, expanded, role, targetTenureId]);

  const scrollStrip = (dir: -1 | 1) => {
    stripRef.current?.scrollBy({ left: dir * 210, behavior: "smooth" });
  };

  const src = isCurrent ? covernote : card;
  if (!src) return null;

  const yearLabel = isCurrent ? currentYear : (card?.year ?? currentYear);
  const periodText = isCurrent ? (covernote.coverage_period_formatted || "—") : (card?.period || "—");
  const companyName: string = isCurrent ? (covernote.company_name || "") : (card?.insurer || card?.company_name || "");
  const policyNo: string = isCurrent ? (covernote.policy_number || tenure?.policy_number || "CN-ISSUED") : (card?.policy_number || "");
  const sourceKind = isCurrent ? "covernote" : (card?.source_kind || "empty_shell");
  const hasPolicyData = isCurrent ? true : Boolean(card?.has_policy_data);

  const isFocusedByTeammate = Boolean(
    remoteFocus &&
      (remoteFocus.startsWith(`covernote:${targetTenureId}`) ||
        remoteFocus.startsWith(`timeline:${targetTenureId}`))
  );

  const canEdit = isCurrent
    ? !isReadOnly && Boolean(onPatchCovernoteField)
    : !isReadOnly &&
      Boolean(onPatchTimelinePolicy) &&
      sourceKind === "covernote" &&
      Boolean(card?.session_id || hasPolicyData);

  const handleSave = async (patch: Record<string, any>) => {
    if (isCurrent) {
      if (onPatchCovernoteField) await onPatchCovernoteField(patch);
      return;
    }
    if (!onPatchTimelinePolicy || !card) return;
    onFocusField?.(`covernote:${card.tenure_id}:${Object.keys(patch)[0] || "edit"}`);
    try {
      await onPatchTimelinePolicy(card.tenure_id, patch, card.period);
    } finally {
      onFocusField?.(null);
    }
  };

  const sumInsured = Number(src.sum_insured || 0);
  const isAgreed = Boolean(src.agreed_value || src.valuation_type === "agreed_value");
  const motorPremNum = Number(src.motor_premium || 0);
  const totalPayNum = Number(src.total_payable || 0);
  const hasDiscount =
    Number(src.effective_discount || 0) > 0 &&
    src.net_motor_premium != null &&
    src.net_motor_premium < (src.exact_motor_premium ?? motorPremNum);
  const hasPayDiscount = Number(src.effective_discount || 0) > 0 && src.net_total_payable != null;
  const discPct = Number(src.motor_discount_pct || 0);

  const motorDisp = pickRounded(roundingMode, src.exact_motor_premium, src.bnm_5cent_motor_premium, src.whole_motor_premium, motorPremNum);
  const netMotorDisp = pickRounded(roundingMode, src.net_motor_premium, src.bnm_5cent_net_motor_premium, src.whole_net_motor_premium, motorPremNum);
  const grossPayDisp = pickRounded(roundingMode, src.exact_total_payable, src.bnm_5cent_total_payable, src.whole_total_payable, totalPayNum);
  const netPayDisp = pickRounded(roundingMode, src.net_total_payable, src.bnm_5cent_net_total_payable, src.whole_net_total_payable, totalPayNum);

  const fixedCostsVal = isCurrent
    ? ((covernote.include_road_tax === false || tenure?.include_road_tax === false ? 0 : covernote.road_tax ?? tenure?.road_tax) || 0) +
      ((covernote.include_runner_fee === false || tenure?.include_runner_fee === false ? 0 : covernote.runner_fee ?? tenure?.runner_fee) || 0)
    : null;

  const displayNcd = isCurrent ? (ncdPct ?? covernote.ncd_percentage ?? null) : (card?.ncd_percentage ?? null);
  const windscreenVal = Number(src.windscreen_sum_insured || 0);
  const rawTowing = isCurrent ? (covernote.towing_limit || covernote.towing_km || "") : (card?.towing || card?.towing_limit || card?.towing_km || "");
  const towingDisp = rawTowing ? formatBenefitCoverage(rawTowing, undefined, companyName || undefined) : "—";

  const rawBet = src.betterment_display || (src.waiver_betterment ? "Yes" : "No");
  const betLow = rawBet.trim().toLowerCase();
  const isBetNA = betLow === "not applicable" || betLow === "n/a";
  const isBetWaived = !isBetNA && (Boolean(src.waiver_betterment) || betLow.startsWith("yes"));
  const betDisp = isBetNA ? "Not Applicable" : isBetWaived ? "Yes" : "No";
  const betColorClass = isBetWaived ? "text-emerald-700" : isBetNA ? "text-[#6e6e73]" : "text-amber-700";

  const canonicalPerils: string[] = Array.isArray(src.canonical_perils) ? src.canonical_perils : [];
  const extraAddonsMap: Record<string, string> = src.extra_addons || {};
  const checklistLabels = new Set(CANONICAL_PERIL_CATALOG.map((c) => c.label.toLowerCase()));
  const visibleAddons = (isCurrent
    ? activeDynamicAddons
    : dynamicAddonCatalog.filter((def) => String(extraAddonsMap[def.key] || "").trim().toLowerCase() === "yes")
  ).filter((def) => !checklistLabels.has(def.label.toLowerCase()));

  const extractionWarnings: string[] = Array.isArray(src.extraction_warnings)
    ? src.extraction_warnings
    : [];

  const uploadedFileId = src.uploaded_file_id as string | null | undefined;
  const uploadedFileName =
    (src.uploaded_file_name as string | undefined) ||
    (src.file_name as string | undefined) ||
    `${companyName || "policy"}_${yearLabel}.pdf`;
  const sessionId = src.session_id as string | null | undefined;
  const isRedetectingThis = Boolean(sessionId && redetectingSessionId === sessionId);

  const isPolicyConfirmed = isCurrent
    ? Boolean(tenure?.is_policy_confirmed ?? (tenure?.stage === "Close - Win" || tenure?.status === "hit"))
    : true;

  const shellClass = isCurrent
    ? isPolicyConfirmed
      ? "border-2 border-emerald-600 bg-gradient-to-b from-emerald-50/25 to-white shadow-sm"
      : "border-2 border-amber-500 bg-gradient-to-b from-amber-50/35 to-white shadow-sm"
    : sourceKind === "covernote"
      ? "border border-emerald-300 bg-white shadow-2xs"
      : "border border-[#e5e5ea] bg-white shadow-2xs";

  const statusLabel =
    sourceKind === "covernote"
      ? "Issued CN"
      : sourceKind === "quotation"
        ? `Quote${card && card.quote_count > 1 ? ` (${card.quote_count})` : ""}`
        : sourceKind === "manual_ledger"
          ? "Ledger"
          : "Scheduled";

  const titleLabel = isCurrent ? `Current (${yearLabel})` : isPrev ? `Previous (${yearLabel})` : `Future (${yearLabel})`;

  if (!isCurrent && !hasPolicyData && card) {
    return (
      <div
        className={`rounded-[var(--rl-radius)] border border-dashed border-neutral-300 bg-neutral-50/70 p-2.5 min-w-0 ${
          isFocusedByTeammate ? "ring-2 ring-amber-400 border-amber-400" : ""
        }`}
      >
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#1b1717]">{titleLabel}</span>
              <span className="rounded-[var(--rl-radius-sm)] bg-neutral-200/80 text-[#454545] font-semibold px-1.5 py-0.5 text-[9px] uppercase">
                {statusLabel}
              </span>
            </div>
            <div className="text-[10px] font-mono text-[#6e6e73] truncate mt-0.5">
              {card.period} · {isPrev ? "No document uploaded yet" : "Ready for renewal quotes"}
              {card.quote_count > 0 ? ` · ${card.quote_count} Quotes` : ""}
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {onUploadPolicyPdf && !isReadOnly && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={isUploading}
                onClick={() => fileInputRef.current?.click()}
                icon={<UploadSimple size={11} weight="bold" />}
                className="min-h-[28px] h-7 px-2.5 text-[11px] bg-[#1b1717] hover:bg-black text-white"
                title={
                  isPrev
                    ? "Upload Previous Policy PDF or Image — auto-assigns to this previous policy slot without altering current ledger"
                    : "Upload Future Policy PDF or Image — auto-assigns to this future policy slot"
                }
              >
                <span>{isUploading ? "Uploading..." : "Upload PDF"}</span>
              </Button>
            )}
            <Link
              href={`/comparison?tenure_id=${card.tenure_id}` as Route}
              className="h-7 px-2.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] text-[11px] font-semibold text-[#1b1717] inline-flex items-center gap-1"
            >
              <span>Open</span>
              <ArrowSquareOut size={11} weight="bold" />
            </Link>
          </div>
        </div>
        {onUploadPolicyPdf && !isReadOnly && (
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,image/*"
            className="hidden"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) await onUploadPolicyPdf(file, isPrev ? "previous" : "future", card.tenure_id, card.year);
            }}
          />
        )}
      </div>
    );
  }

  return (
    <div
      className={`rounded-[var(--rl-radius)] p-2.5 min-w-0 transition-all ${shellClass} ${
        isFocusedByTeammate ? "ring-2 ring-amber-400 border-amber-500" : ""
      }`}
    >
      {/* Compact Header Strip */}
      <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-[#e5e5ea]/80 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
          <span className={`text-[11px] font-bold uppercase tracking-wider shrink-0 ${isCurrent ? "text-emerald-950" : "text-[#1b1717]"}`}>
            {titleLabel}
          </span>
          {sourceKind === "covernote" ? (
            isCurrent && !isReadOnly && onTogglePolicyIssued ? (
              <button
                type="button"
                disabled={isTogglingPolicyIssue}
                onClick={() => void onTogglePolicyIssued(!isPolicyConfirmed)}
                title={
                  isPolicyConfirmed
                    ? "Policy Confirmed (HIT) — click to revert to Pending Policy Confirmation for rechecking (keeps PDF)"
                    : "Pending Policy Confirmation — click to confirm this Cover Note PDF as the official Issued Policy (HIT)"
                }
                className={`rounded-[var(--rl-radius-sm)] font-bold px-2 py-0.5 text-[9.5px] uppercase inline-flex items-center gap-1 shrink-0 transition-colors cursor-pointer disabled:opacity-60 ${
                  isPolicyConfirmed
                    ? "bg-emerald-700 hover:bg-emerald-800 text-white shadow-2xs ring-1 ring-emerald-500/40"
                    : "bg-amber-400 hover:bg-amber-500 text-[#1b1717] font-extrabold shadow-xs ring-2 ring-amber-300/80"
                }`}
              >
                {isPolicyConfirmed ? (
                  <>
                    <CheckCircle size={10} weight="fill" />
                    <span>{isTogglingPolicyIssue ? "Updating..." : "Policy Issued"}</span>
                  </>
                ) : (
                  <>
                    <ShieldCheck size={10} weight="fill" />
                    <span>{isTogglingPolicyIssue ? "Issuing..." : "Issue Policy?"}</span>
                  </>
                )}
              </button>
            ) : (
              <span className="rounded-[var(--rl-radius-sm)] bg-emerald-700 text-white font-bold px-1.5 py-0.5 text-[9px] uppercase inline-flex items-center gap-0.5 shrink-0">
                <CheckCircle size={9} weight="fill" />
                {statusLabel}
              </span>
            )
          ) : (
            <span className="rounded-[var(--rl-radius-sm)] bg-[#f5f5f7] text-[#454545] border border-[#e5e5ea] font-semibold px-1.5 py-0.5 text-[9px] uppercase shrink-0">
              {statusLabel}
            </span>
          )}
          {companyName &&
            (isCurrent && canEdit ? (
              <InlineComparisonFieldEditor field="company_name" label="Underwriter / Insurer" currentValue={companyName} onSave={handleSave}>
                <span className="rounded-[var(--rl-radius-sm)] bg-emerald-900 px-1.5 py-0.5 text-[9.5px] font-bold text-white uppercase truncate max-w-[110px]">
                  {formatShortInsurerName(companyName)}
                </span>
              </InlineComparisonFieldEditor>
            ) : (
              <span className="rounded-[var(--rl-radius-sm)] bg-[#1b1717] px-1.5 py-0.5 text-[9.5px] font-bold text-white uppercase truncate max-w-[110px]" title={companyName}>
                {formatShortInsurerName(companyName)}
              </span>
            ))}
          {policyNo && (
            <span className="text-[10px] font-mono font-bold text-[#1b1717] truncate max-w-[130px]">
              {canEdit ? (
                <InlineComparisonFieldEditor field="policy_number" label="Cover Note / Policy #" currentValue={policyNo} onSave={handleSave}>
                  <span className="truncate">{policyNo}</span>
                </InlineComparisonFieldEditor>
              ) : (
                policyNo
              )}
            </span>
          )}
          <span className="text-[10px] font-mono text-[#6e6e73] whitespace-nowrap">
            {isCurrent && canEdit ? (
              <InlineComparisonFieldEditor
                field="coverage_period"
                label="Insurance Period"
                currentValue={periodText}
                coverageStartDate={covernote.coverage_start_date}
                coverageEndDate={covernote.coverage_end_date}
                onSave={handleSave}
              >
                <span>{periodText}</span>
              </InlineComparisonFieldEditor>
            ) : (
              periodText
            )}
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {isCurrent && onOpenEditCovernote && !isReadOnly && (
            <button
              type="button"
              onClick={() => {
                onFocusField?.(`covernote:${tenureId}:modal`);
                onOpenEditCovernote();
              }}
              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-white hover:bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-900 cursor-pointer"
              title="Edit all Cover Note details"
            >
              <PencilSimple size={10} weight="bold" />
              <span>Edit All</span>
            </button>
          )}
          {!isCurrent && canEdit && card && onOpenEditTimelineCard && (
            <button
              type="button"
              onClick={() => {
                onFocusField?.(`covernote:${card.tenure_id}:modal`);
                onOpenEditTimelineCard(card);
              }}
              className="p-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] text-[#1b1717] cursor-pointer"
              title={`Edit all fields on ${card.period}`}
            >
              <PencilSimple size={11} weight="bold" />
            </button>
          )}
          {sessionId && uploadedFileId && onRedetectPolicy && !isReadOnly && (
            <button
              type="button"
              disabled={Boolean(redetectingSessionId)}
              onClick={() => onRedetectPolicy(sessionId)}
              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] px-1.5 py-0.5 text-[10px] font-semibold text-[#1b1717] cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              title="Re-detect policy fields and optional covers from this uploaded PDF"
            >
              <ArrowsClockwise
                size={10}
                weight="bold"
                className={isRedetectingThis ? "animate-spin text-[#ed1c24]" : "text-[#ed1c24]"}
              />
              <span>{isRedetectingThis ? "Re-detecting..." : "Re-detect"}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] px-1.5 py-0.5 text-[10px] font-semibold text-[#1b1717] cursor-pointer"
            title={expanded ? "Compact view" : "Expand full perils & add-ons"}
          >
            <span>{expanded ? "Compact" : "Expand"}</span>
            {expanded ? <CaretUp size={10} weight="bold" /> : <CaretDown size={10} weight="bold" />}
          </button>
        </div>
      </div>

      {/* Extraction Verification Warning Strip (never silent) */}
      {extractionWarnings.length > 0 && (
        <div
          role="alert"
          className="mb-2 rounded-[var(--rl-radius-sm)] border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[10.5px] text-amber-950 flex items-start gap-1.5"
        >
          <Warning size={13} weight="fill" className="text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-0.5 min-w-0">
            {extractionWarnings.map((w, idx) => (
              <p key={idx} className="leading-snug font-medium">
                {w}
              </p>
            ))}
          </div>
        </div>
      )}

      {/* Horizontal Bento Tile Rail */}
      <div className="relative min-w-0 group/rail">
        {canScrollLeft && (
          <button
            type="button"
            onClick={() => scrollStrip(-1)}
            aria-label="Scroll policy details left"
            className="absolute left-0 top-1/2 -translate-y-1/2 z-10 size-6 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white/95 shadow-sm flex items-center justify-center text-[#1b1717] hover:bg-[#1b1717] hover:text-white transition-colors cursor-pointer"
          >
            <CaretLeft size={12} weight="bold" />
          </button>
        )}
        {canScrollRight && (
          <button
            type="button"
            onClick={() => scrollStrip(1)}
            aria-label="Scroll policy details right"
            className="absolute right-0 top-1/2 -translate-y-1/2 z-10 size-6 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white/95 shadow-sm flex items-center justify-center text-[#1b1717] hover:bg-[#1b1717] hover:text-white transition-colors cursor-pointer"
          >
            <CaretRight size={12} weight="bold" />
          </button>
        )}

        <div ref={stripRef} onScroll={updateScrollArrows} className="flex flex-nowrap gap-2 overflow-x-auto pb-1 scroll-smooth min-w-0">
          <PolicyBentoTiles
            isCurrent={isCurrent}
            isPrev={isPrev}
            canEdit={canEdit}
            isReadOnly={isReadOnly}
            isUploading={isUploading}
            isUnlinkingCovernote={isUnlinkingCovernote}
            src={src}
            card={card}
            covernote={covernote}
            tenure={tenure}
            companyName={companyName}
            sumInsured={sumInsured}
            isAgreed={isAgreed}
            motorPremNum={motorPremNum}
            totalPayNum={totalPayNum}
            hasDiscount={hasDiscount}
            hasPayDiscount={hasPayDiscount}
            discPct={discPct}
            motorDisp={motorDisp}
            netMotorDisp={netMotorDisp}
            grossPayDisp={grossPayDisp}
            netPayDisp={netPayDisp}
            fixedCostsVal={fixedCostsVal}
            displayNcd={displayNcd}
            windscreenVal={windscreenVal}
            rawTowing={rawTowing}
            towingDisp={towingDisp}
            betDisp={betDisp}
            betColorClass={betColorClass}
            canonicalPerils={canonicalPerils}
            extraAddonsMap={extraAddonsMap}
            dynamicAddonCatalog={dynamicAddonCatalog}
            companyCatalog={companyCatalog}
            tenureAddonConfig={tenureAddonConfig}
            showBundleRow={showBundleRow}
            hasAnyBundles={hasAnyBundles}
            onUpdateAddonConfig={onUpdateAddonConfig}
            uploadedFileId={uploadedFileId}
            uploadedFileName={uploadedFileName}
            sessionId={sessionId}
            sourceKind={sourceKind}
            confirmUnlink={confirmUnlink}
            unlinking={unlinking}
            onSetConfirmUnlink={setConfirmUnlink}
            onSetUnlinking={setUnlinking}
            onSave={handleSave}
            onTriggerReplace={() => fileInputRef.current?.click()}
            onUnlinkCovernote={onUnlinkCovernote}
            onUnlinkTimelineCovernote={onUnlinkTimelineCovernote}
            onOpenWorkspace={onOpenWorkspace}
            onViewPdf={onViewPdf}
            activePdfFileId={activePdfFileId}
            canTriggerReplace={Boolean(onUploadPolicyPdf)}
          />
        </div>
      </div>

      {/* Modest Expanded Shelf */}
      {expanded && (
        <div className="mt-2 pt-2 border-t border-[#e5e5ea] space-y-2">
          <PerilsChecklistEditor readOnly compact selectedPerils={canonicalPerils} />
          {isCurrent && (showBundleRow || Boolean(src.selected_bundle)) && (
            <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
              <span className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7] px-2 py-0.5 text-[#1b1717]">
                <span className="text-[#6e6e73]">Bundle / PA Plan:</span>
                {canEdit && (companyCatalog?.bundles?.length ?? 0) > 0 ? (
                  <InlineComparisonFieldEditor
                    field="selected_bundle"
                    label="Bundle / PA Plan"
                    currentValue={
                      src.selected_bundle
                        ? src.selected_bundle.tier_label && src.selected_bundle.tier_label.toLowerCase() !== "default"
                          ? `${src.selected_bundle.bundle_name} · ${src.selected_bundle.tier_label}`
                          : src.selected_bundle.bundle_name
                        : "Not Included"
                    }
                    companyBundles={companyCatalog?.bundles || []}
                    selectedBundle={src.selected_bundle}
                    onSave={handleSave}
                  >
                    <span className={`font-bold ${src.selected_bundle ? "text-emerald-800" : "text-[#6e6e73]"}`}>
                      {src.selected_bundle
                        ? src.selected_bundle.tier_label && src.selected_bundle.tier_label.toLowerCase() !== "default"
                          ? `${src.selected_bundle.bundle_name} · ${src.selected_bundle.tier_label}`
                          : src.selected_bundle.bundle_name
                        : "Not Included"}
                    </span>
                  </InlineComparisonFieldEditor>
                ) : (
                  <span className={`font-bold ${src.selected_bundle ? "text-emerald-800" : "text-[#6e6e73]"}`}>
                    {src.selected_bundle
                      ? src.selected_bundle.tier_label && src.selected_bundle.tier_label.toLowerCase() !== "default"
                        ? `${src.selected_bundle.bundle_name} · ${src.selected_bundle.tier_label}`
                        : src.selected_bundle.bundle_name
                      : (companyCatalog?.bundles?.length ?? 0) > 0
                        ? "Not Included"
                        : "—"}
                  </span>
                )}
              </span>
            </div>
          )}
          {visibleAddons.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
              {visibleAddons.map((addon) => {
                const val = extraAddonsMap[addon.key] || "No";
                const isYes = val === "Yes";
                const isOffered =
                  !companyCatalog?.has_published_catalog ||
                  Boolean(addon.is_custom) ||
                  companyCatalog.offered_keys.includes(addon.key) ||
                  isYes;
                const displayVal = !isOffered ? "Not Offered" : isYes ? "Included" : "Not Included";
                return (
                  <span
                    key={addon.key}
                    className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 ${
                      isYes
                        ? "border-emerald-300 bg-emerald-50 text-emerald-800 font-bold"
                        : "border-[#e5e5ea] bg-[#f5f5f7] text-[#6e6e73]"
                    }`}
                  >
                    <span>{addon.label}:</span>
                    {canEdit && isOffered ? (
                      <InlineComparisonFieldEditor field={`extra_addon:${addon.key}`} label={addon.label} currentValue={val} onSave={handleSave}>
                        <span>{displayVal}</span>
                      </InlineComparisonFieldEditor>
                    ) : (
                      <span>{displayVal}</span>
                    )}
                  </span>
                );
              })}
            </div>
          )}
          {isCurrent && (
            <div className="text-center text-[10px] font-bold text-emerald-800 bg-emerald-100/70 rounded-[var(--rl-radius-sm)] py-1 border border-emerald-200/80">
              ✓ Policy Issued · Verified Binding Terms
            </div>
          )}
        </div>
      )}

      {!isCurrent && onUploadPolicyPdf && !isReadOnly && card && (
        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,image/*"
          className="hidden"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) await onUploadPolicyPdf(file, isPrev ? "previous" : "future", card.tenure_id, card.year);
          }}
        />
      )}
    </div>
  );
}
