"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowSquareOut,
  CaretDown,
  CaretUp,
  CheckCircle,
  DownloadSimple,
  FilePdf,
  LinkBreak,
  PencilSimple,
  UploadSimple,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { fileUrl } from "@/lib/api";
import { formatBenefitCoverage, formatShortInsurerName } from "@/lib/benefit-utils";
import {
  formatLlpLlop,
  formatMoneyWithRounding,
  isLlpLlopIncluded,
} from "../types";
import type {
  DynamicAddonDefinition,
  PolicyTimelineCardData,
  RoundingMode,
} from "../types";
import { DynamicAddonsControl } from "./DynamicAddonsControl";
import { InlineComparisonFieldEditor } from "./InlineComparisonFieldEditor";
import { CANONICAL_PERIL_CATALOG, PerilsChecklistEditor } from "./PerilsChecklistEditor";

export interface PolicyTimelineCardProps {
  card: PolicyTimelineCardData;
  roundingMode?: RoundingMode;
  defaultExpanded?: boolean;
  dynamicAddonCatalog?: DynamicAddonDefinition[];
  isReadOnly?: boolean;
  isUploading?: boolean;
  remoteFocus?: string | null;
  onPatchTimelinePolicy?: (
    targetTenureId: string,
    patch: Record<string, any>,
    periodLabel: string
  ) => Promise<void>;
  onOpenEditModal?: (card: PolicyTimelineCardData) => void;
  onUploadPolicyPdf?: (
    file: File,
    direction: "previous" | "future",
    targetTenureId?: string,
    targetYear?: number
  ) => Promise<void>;
  onUnlinkTimelineCovernote?: (targetTenureId: string, periodLabel: string) => Promise<void>;
  onOpenWorkspace?: (url: string, openInNewTab?: boolean) => void;
  onViewPdf?: (session: { sessionId: string; companyName: string; uploadedFileId?: string | null }) => void;
  activePdfFileId?: string | null;
  onFocusField?: (fieldKey: string | null) => void;
}

export function PolicyTimelineCard({
  card,
  roundingMode = "exact",
  defaultExpanded = true,
  dynamicAddonCatalog = [],
  isReadOnly = false,
  isUploading = false,
  remoteFocus,
  onPatchTimelinePolicy,
  onOpenEditModal,
  onUploadPolicyPdf,
  onUnlinkTimelineCovernote,
  onOpenWorkspace,
  onViewPdf,
  activePdfFileId = null,
  onFocusField,
}: PolicyTimelineCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [confirmUnlink, setConfirmUnlink] = useState(false);
  const [unlinking, setUnlinking] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const isPrev = card.role === "previous";
  const isFocusedByTeammate = Boolean(
    remoteFocus &&
      (remoteFocus.startsWith(`timeline:${card.tenure_id}`) ||
        remoteFocus.startsWith(`covernote:${card.tenure_id}`))
  );

  const canEditCard =
    !isReadOnly &&
    Boolean(onPatchTimelinePolicy) &&
    (card.source_kind === "covernote" || Boolean(card.session_id) || card.has_policy_data);

  const savePatch = async (patch: Record<string, any>) => {
    if (!onPatchTimelinePolicy) return;
    onFocusField?.(`covernote:${card.tenure_id}:${Object.keys(patch)[0] || "edit"}`);
    try {
      await onPatchTimelinePolicy(card.tenure_id, patch, card.period);
    } finally {
      onFocusField?.(null);
    }
  };

  const roleBadge = isPrev
    ? `Prev ${card.step_offset}`
    : card.step_offset === 1
      ? "Next +1"
      : `Future +${card.step_offset}`;

  const sourceBadge =
    card.source_kind === "covernote"
      ? "Issued Cover Note"
      : card.source_kind === "quotation"
        ? `Quotation${card.quote_count > 1 ? ` (${card.quote_count})` : ""}`
        : card.source_kind === "manual_ledger"
          ? "Ledger Record"
          : "Scheduled Renewal";

  const cardShellClass = isPrev
    ? "border-neutral-200 bg-white"
    : card.source_kind === "covernote"
      ? "border-sky-300 bg-sky-50/20"
      : "border-neutral-200 bg-neutral-50/50";

  const motorDisplay = formatMoneyWithRounding(
    roundingMode === "whole"
      ? (card.whole_motor_premium ?? card.exact_motor_premium ?? card.motor_premium)
      : roundingMode === "5cent" || roundingMode === "bnm5"
        ? (card.bnm_5cent_motor_premium ?? card.exact_motor_premium ?? card.motor_premium)
        : (card.exact_motor_premium ?? card.motor_premium),
    roundingMode
  );

  const totalDisplay = formatMoneyWithRounding(
    roundingMode === "whole"
      ? (card.whole_total_payable ?? card.exact_total_payable ?? card.total_payable)
      : roundingMode === "5cent" || roundingMode === "bnm5"
        ? (card.bnm_5cent_total_payable ?? card.exact_total_payable ?? card.total_payable)
        : (card.exact_total_payable ?? card.total_payable),
    roundingMode
  );

  const cardAddonKeys = Object.entries(card.extra_addons || {})
    .filter(([, val]) => String(val).trim().toLowerCase() === "yes")
    .map(([k]) => k);
  const checklistLabels = new Set(CANONICAL_PERIL_CATALOG.map((c) => c.label.toLowerCase()));
  const visibleAddons = dynamicAddonCatalog.filter(
    (def) => cardAddonKeys.includes(def.key) && !checklistLabels.has(def.label.toLowerCase())
  );

  const rawBet = card.betterment_display || (card.waiver_betterment ? "Yes" : "");
  const rawBetLow = rawBet.trim().toLowerCase();
  const betDisp = !rawBet
    ? ""
    : rawBetLow === "not applicable" || rawBetLow === "n/a"
      ? "Not Applicable"
      : rawBetLow.startsWith("yes") || Boolean(card.waiver_betterment)
        ? "Yes"
        : "No";

  return (
    <div
      className={`rounded-[var(--rl-radius)] border p-3.5 shadow-sm transition-all ${cardShellClass} ${
        isFocusedByTeammate ? "ring-2 ring-amber-400 border-amber-400" : ""
      }`}
    >
      {/* Card Header */}
      <div className="flex items-start justify-between gap-2 pb-2 border-b border-neutral-200/80">
        <div className="min-w-0 space-y-1">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[11px] font-bold uppercase tracking-wider text-neutral-900">
              {isPrev ? `Previous (${card.year})` : `Future (${card.year})`}
            </span>
            <span className="rounded-[var(--rl-radius-sm)] bg-neutral-100 text-neutral-700 font-bold px-1.5 py-0.5 text-[9px] uppercase border border-neutral-200">
              {roleBadge}
            </span>
            {card.source_kind === "covernote" ? (
              <span className="rounded-[var(--rl-radius-sm)] bg-emerald-700 text-white font-bold px-1.5 py-0.5 text-[9px] uppercase inline-flex items-center gap-0.5">
                <CheckCircle size={9} weight="fill" /> {sourceBadge}
              </span>
            ) : (
              <span className="rounded-[var(--rl-radius-sm)] bg-neutral-100 text-neutral-600 font-semibold px-1.5 py-0.5 text-[9px] border border-neutral-200">
                {sourceBadge}
              </span>
            )}
          </div>
          <div className="text-[11px] font-mono font-semibold text-neutral-700 truncate">
            {card.period}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {card.insurer && (
            <span
              className="rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-bold text-neutral-800 border border-neutral-200 uppercase max-w-[92px] truncate"
              title={card.insurer}
            >
              {formatShortInsurerName(card.insurer)}
            </span>
          )}
          {canEditCard && card.source_kind === "covernote" && onOpenEditModal && (
            <button
              type="button"
              onClick={() => {
                onFocusField?.(`covernote:${card.tenure_id}:modal`);
                onOpenEditModal(card);
              }}
              className="p-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-white hover:bg-neutral-100 text-neutral-700 cursor-pointer"
              title={`Edit all fields on ${card.period} ledger`}
            >
              <PencilSimple size={11} weight="bold" />
            </button>
          )}
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="p-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-white hover:bg-neutral-100 text-neutral-600 cursor-pointer"
            title={expanded ? "Collapse policy card" : "Expand full policy analysis"}
          >
            {expanded ? <CaretUp size={11} weight="bold" /> : <CaretDown size={11} weight="bold" />}
          </button>
        </div>
      </div>

      {/* Empty Shell View */}
      {!card.has_policy_data ? (
        <div className="pt-2.5 space-y-2 text-[11px] text-neutral-600">
          <div className="flex items-center justify-between">
            <span>{isPrev ? "No document uploaded yet" : "Ready for renewal quotes"}</span>
            {card.quote_count > 0 && (
              <span className="font-mono font-bold text-neutral-800">{card.quote_count} Quotes</span>
            )}
          </div>
          <div className="flex items-center gap-1.5 flex-wrap">
            {onUploadPolicyPdf && !isReadOnly && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={isUploading}
                onClick={() => fileInputRef.current?.click()}
                icon={<UploadSimple size={11} weight="bold" />}
                className="text-[11px] h-7 px-2.5 bg-[#1b1717] hover:bg-black text-white flex-1"
                title="Upload Policy PDF or Image — auto-assigns directly under this ledger timeline slot"
              >
                <span>{isUploading ? "Uploading..." : "Upload PDF"}</span>
              </Button>
            )}
            <Link
              href={`/comparison?tenure_id=${card.tenure_id}` as Route}
              className="h-7 px-2.5 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-white hover:bg-neutral-100 text-[11px] font-semibold text-neutral-800 inline-flex items-center gap-1"
            >
              <span>Open</span>
              <ArrowSquareOut size={11} weight="bold" />
            </Link>
          </div>
        </div>
      ) : !expanded ? (
        /* Compact Collapsed Summary */
        <div className="pt-2 space-y-1.5 text-[11px]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-neutral-500">Sum Insured:</span>
            <span className="font-mono font-bold text-neutral-900">
              {card.sum_insured > 0
                ? `RM ${card.sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}${card.agreed_value ? " [A]" : ""}`
                : "—"}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-neutral-500">Motor Premium:</span>
            <span className="font-mono font-bold text-neutral-900">
              {card.motor_premium > 0 ? `RM ${motorDisplay}` : "—"}
            </span>
          </div>
          <div className="pt-1 flex items-center justify-between gap-1.5">
            <button
              type="button"
              onClick={() => setExpanded(true)}
              className="text-[10px] font-bold text-neutral-700 hover:text-black underline cursor-pointer"
            >
              Expand Full Specs &amp; Add-ons
            </button>
            <Link
              href={`/comparison?tenure_id=${card.tenure_id}` as Route}
              className="text-[10px] font-semibold text-neutral-700 hover:text-black inline-flex items-center gap-0.5"
            >
              <span>Comparison</span>
              <ArrowSquareOut size={10} weight="bold" />
            </Link>
          </div>
        </div>
      ) : (
        /* Full Expanded Policy Specs & Inline Editing */
        <div className="pt-2.5 space-y-2 text-xs text-[#454545]">
          {card.policy_number && (
            <div className="flex justify-between items-center text-[11px]">
              <span className="text-neutral-500">Policy / Ref #:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="policy_number"
                  label="Cover Note / Policy #"
                  currentValue={card.policy_number}
                  onSave={savePatch}
                >
                  <span className="font-mono font-bold text-neutral-900">{card.policy_number}</span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className="font-mono font-bold text-neutral-900">{card.policy_number}</span>
              )}
            </div>
          )}

          <div className="flex justify-between items-center">
            <span className="text-neutral-500">NCD:</span>
            <span className="font-mono font-bold text-neutral-900">
              {card.ncd_percentage != null ? `${card.ncd_percentage}%` : "—"}
            </span>
          </div>

          <div className="flex justify-between items-center">
            <span className="text-neutral-500">Sum Insured:</span>
            <div className="flex items-center gap-1">
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="sum_insured"
                  label="Sum Insured (RM)"
                  currentValue={card.sum_insured}
                  onSave={savePatch}
                >
                  <span className="font-mono font-bold text-neutral-900">
                    {card.sum_insured > 0
                      ? `RM ${card.sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                      : "—"}
                  </span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className="font-mono font-bold text-neutral-900">
                  {card.sum_insured > 0
                    ? `RM ${card.sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                    : "—"}
                </span>
              )}
              {card.sum_insured > 0 && (
                <span className="text-[10px] text-neutral-500 font-semibold">
                  ({card.valuation_type === "agreed_value" || card.agreed_value ? "Agreed" : card.valuation_type === "not_applicable" ? "N/A" : "Market"})
                </span>
              )}
            </div>
          </div>

          <div className="flex justify-between items-center">
            <span className="text-neutral-500">Motor Premium:</span>
            {canEditCard && card.source_kind === "covernote" ? (
              <InlineComparisonFieldEditor
                field="motor_premium"
                label="Motor Premium (RM)"
                currentValue={card.exact_motor_premium ?? card.motor_premium}
                onSave={savePatch}
              >
                <span className="font-mono font-bold text-neutral-900">
                  {card.motor_premium > 0 ? `RM ${motorDisplay}` : "—"}
                </span>
              </InlineComparisonFieldEditor>
            ) : (
              <span className="font-mono font-bold text-neutral-900">
                {card.motor_premium > 0 ? `RM ${motorDisplay}` : "—"}
              </span>
            )}
          </div>

          {card.total_payable > 0 && (
            <div className="flex justify-between items-center">
              <span className="text-neutral-500">Total Payable:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="total_payable"
                  label="Total Payable (RM)"
                  currentValue={card.exact_total_payable ?? card.total_payable}
                  onSave={savePatch}
                >
                  <span className="font-mono font-bold text-neutral-900">RM {totalDisplay}</span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className="font-mono font-bold text-neutral-900">RM {totalDisplay}</span>
              )}
            </div>
          )}

          {/* Included Perils Chips */}
          <div className="space-y-1.5 pt-1.5 border-t border-neutral-100">
            <div className="flex justify-between items-center gap-2">
              <span className="text-neutral-500 text-[11px] font-semibold">Included Perils:</span>
              {canEditCard && card.source_kind === "covernote" && (
                <InlineComparisonFieldEditor
                  field="included_perils"
                  label="Edit Included Perils"
                  currentValue={(card.canonical_perils || []).join(", ")}
                  canonicalPerils={card.canonical_perils || []}
                  onSave={savePatch}
                >
                  <span className="text-[10px] font-semibold text-neutral-800 hover:underline">
                    Edit ({(card.canonical_perils || []).length})
                  </span>
                </InlineComparisonFieldEditor>
              )}
            </div>
            <PerilsChecklistEditor readOnly compact selectedPerils={card.canonical_perils || []} />
          </div>

          {/* All Riders & Dynamic Add-ons */}
          <div className="pt-1 space-y-1 text-[11px]">
            <div className="flex justify-between items-center">
              <span className="text-neutral-500">Windscreen:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="windscreen_sum_insured"
                  label="Windscreen (RM)"
                  currentValue={card.windscreen_sum_insured ?? 0}
                  windscreenLookupContext={{
                    tenure_id: card.tenure_id,
                    session_id: card.session_id,
                    model: card.vehicle_model,
                    manufacture_year: card.manufacture_year,
                  }}
                  onSave={savePatch}
                >
                  <span className="font-mono font-medium text-neutral-800">
                    {card.windscreen_sum_insured
                      ? `RM ${Number(card.windscreen_sum_insured).toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                      : "Not Included"}
                  </span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className="font-mono font-medium text-neutral-800">
                  {card.windscreen_sum_insured
                    ? `RM ${Number(card.windscreen_sum_insured).toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                    : "Not Included"}
                </span>
              )}
            </div>

            <div className="flex justify-between items-center">
              <span className="text-neutral-500">Towing:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="towing_limit"
                  label="Towing Limit"
                  currentValue={card.towing_limit || card.towing_km || ""}
                  onSave={savePatch}
                >
                  <span className="font-mono font-medium text-neutral-800">
                    {card.towing || card.towing_limit
                      ? formatBenefitCoverage(card.towing || card.towing_limit || "", undefined, card.insurer || undefined)
                      : "—"}
                  </span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className="font-mono font-medium text-neutral-800">
                  {card.towing || card.towing_limit
                    ? formatBenefitCoverage(card.towing || card.towing_limit || "", undefined, card.insurer || undefined)
                    : "—"}
                </span>
              )}
            </div>

            <div className="flex justify-between items-center">
              <span className="text-neutral-500">Special Perils:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="special_perils"
                  label="Special Perils"
                  currentValue={card.special_perils || "Not Included"}
                  onSave={savePatch}
                >
                  <span className="font-medium text-neutral-800">
                    {card.special_perils || "Not Included"}
                  </span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className="font-medium text-neutral-800">
                  {card.special_perils || "Not Included"}
                </span>
              )}
            </div>

            <div className="flex justify-between items-center">
              <span className="text-neutral-500">LLP:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="llp"
                  label="LLP"
                  currentValue={card.llp || "Not Included"}
                  onSave={savePatch}
                >
                  <span className={`font-medium ${isLlpLlopIncluded(card.llp) ? "text-neutral-900" : "text-neutral-500"}`}>
                    {formatLlpLlop(card.llp)}
                  </span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className={`font-medium ${isLlpLlopIncluded(card.llp) ? "text-neutral-900" : "text-neutral-500"}`}>
                  {formatLlpLlop(card.llp)}
                </span>
              )}
            </div>

            <div className="flex justify-between items-center">
              <span className="text-neutral-500">LLOP:</span>
              {canEditCard && card.source_kind === "covernote" ? (
                <InlineComparisonFieldEditor
                  field="llop"
                  label="LLOP"
                  currentValue={card.llop || "Not Included"}
                  onSave={savePatch}
                >
                  <span className={`font-medium ${isLlpLlopIncluded(card.llop) ? "text-neutral-900" : "text-neutral-500"}`}>
                    {formatLlpLlop(card.llop)}
                  </span>
                </InlineComparisonFieldEditor>
              ) : (
                <span className={`font-medium ${isLlpLlopIncluded(card.llop) ? "text-neutral-900" : "text-neutral-500"}`}>
                  {formatLlpLlop(card.llop)}
                </span>
              )}
            </div>

            {card.selected_bundle && (
              <div className="flex justify-between items-center">
                <span className="text-neutral-500">Bundle / PA Plan:</span>
                <span className="font-bold text-emerald-700">
                  {card.selected_bundle.tier_label && card.selected_bundle.tier_label.toLowerCase() !== "default"
                    ? `${card.selected_bundle.bundle_name} · ${card.selected_bundle.tier_label}`
                    : card.selected_bundle.bundle_name}
                </span>
              </div>
            )}

            {visibleAddons.map((addon) => {
              const val = (card.extra_addons && card.extra_addons[addon.key]) || "No";
              const disp = val === "Yes" ? "Included" : "Not Included";
              return (
                <div key={addon.key} className="flex justify-between items-center">
                  <span className="text-neutral-500">{addon.label}:</span>
                  {canEditCard && card.source_kind === "covernote" ? (
                    <InlineComparisonFieldEditor
                      field={`extra_addon:${addon.key}`}
                      label={addon.label}
                      currentValue={val}
                      onSave={savePatch}
                    >
                      <span className={`font-bold ${val === "Yes" ? "text-emerald-700" : "text-neutral-500"}`}>
                        {disp}
                      </span>
                    </InlineComparisonFieldEditor>
                  ) : (
                    <span className={`font-bold ${val === "Yes" ? "text-emerald-700" : "text-neutral-500"}`}>
                      {disp}
                    </span>
                  )}
                </div>
              );
            })}

            {canEditCard && card.source_kind === "covernote" && (
              <div className="flex justify-between items-center pt-0.5">
                <span className="text-neutral-500">Extra Add-ons:</span>
                <DynamicAddonsControl
                  currentExtraAddons={card.extra_addons}
                  catalog={dynamicAddonCatalog}
                  onSetAddon={(key, val) => savePatch({ extra_addons: { [key]: val } })}
                />
              </div>
            )}

            {betDisp && (
              <div className="flex justify-between items-center">
                <span className="text-neutral-500">Betterment Waiver:</span>
                <span className="font-mono font-medium text-neutral-800">{betDisp}</span>
              </div>
            )}
            {card.excess != null && (
              <div className="flex justify-between items-center">
                <span className="text-neutral-500">Excess:</span>
                <span className="font-mono font-medium text-neutral-800">
                  RM {Number(card.excess).toLocaleString("en-MY", { minimumFractionDigits: 2 })}
                </span>
              </div>
            )}
          </div>

          {/* Action Footer */}
          <div className="pt-2 border-t border-neutral-100 flex flex-wrap items-center gap-1.5 text-[10px]">
            {card.uploaded_file_id && (
              <>
                {onViewPdf ? (
                  <button
                    type="button"
                    onClick={() =>
                      onViewPdf({
                        sessionId: card.session_id || `file-${card.uploaded_file_id}`,
                        companyName: `${card.insurer || card.company_name || "Policy"} (${card.year})`,
                        uploadedFileId: card.uploaded_file_id,
                      })
                    }
                    className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-1 font-semibold cursor-pointer ${
                      activePdfFileId === card.uploaded_file_id
                        ? "bg-[#1b1717] text-white border-[#1b1717]"
                        : "border-neutral-200 bg-neutral-50 hover:bg-neutral-100 text-neutral-800"
                    }`}
                    title="Open source PDF in side-by-side viewer"
                  >
                    <FilePdf
                      size={11}
                      weight="bold"
                      className={activePdfFileId === card.uploaded_file_id ? "text-amber-300" : "text-[#ed1c24]"}
                    />
                    <span>{activePdfFileId === card.uploaded_file_id ? "Viewing PDF ★" : "PDF"}</span>
                  </button>
                ) : (
                  <a
                    href={fileUrl(`/uploaded-files/${card.uploaded_file_id}/content`)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50 hover:bg-neutral-100 px-2 py-1 font-semibold text-neutral-800"
                  >
                    <FilePdf size={11} weight="bold" className="text-[#ed1c24]" />
                    <span>PDF</span>
                  </a>
                )}
                <a
                  href={fileUrl(`/uploaded-files/${card.uploaded_file_id}/content`)}
                  download={card.uploaded_file_name || `${card.insurer || "policy"}_${card.year}.pdf`}
                  className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50 hover:bg-neutral-100 px-2 py-1 font-semibold text-neutral-800"
                  title="Download PDF"
                >
                  <DownloadSimple size={11} weight="bold" />
                </a>
              </>
            )}
            {card.session_id && (
              <Link
                href={`/sessions/${card.session_id}/review` as Route}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  if (onOpenWorkspace) {
                    e.preventDefault();
                    onOpenWorkspace(`/sessions/${card.session_id}/review`, true);
                  }
                }}
                className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50 hover:bg-neutral-100 px-2 py-1 font-semibold text-neutral-800"
              >
                <span>Workspace</span>
                <ArrowSquareOut size={10} weight="bold" />
              </Link>
            )}
            <Link
              href={`/comparison?tenure_id=${card.tenure_id}` as Route}
              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50 hover:bg-neutral-100 px-2 py-1 font-semibold text-neutral-800"
            >
              <span>Comparison</span>
              <ArrowSquareOut size={10} weight="bold" />
            </Link>
            {onUploadPolicyPdf && !isReadOnly && (
              <button
                type="button"
                disabled={isUploading}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-white hover:bg-neutral-100 px-2 py-1 font-semibold text-neutral-800 cursor-pointer disabled:opacity-50"
              >
                <UploadSimple size={11} weight="bold" />
                <span>{isUploading ? "Uploading..." : "Replace"}</span>
              </button>
            )}
            {card.source_kind === "covernote" && onUnlinkTimelineCovernote && !isReadOnly && (
              !confirmUnlink ? (
                <button
                  type="button"
                  onClick={() => setConfirmUnlink(true)}
                  className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 hover:bg-rose-100 px-2 py-1 font-semibold text-rose-700 cursor-pointer"
                >
                  <LinkBreak size={11} weight="bold" />
                  <span>Unlink</span>
                </button>
              ) : (
                <div className="w-full flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] border border-rose-300 bg-rose-50 px-2 py-1 mt-1">
                  <span className="text-[10px] font-bold text-rose-900">
                    Unlink {card.year} cover note?
                  </span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={unlinking}
                      onClick={async () => {
                        setUnlinking(true);
                        try {
                          await onUnlinkTimelineCovernote(card.tenure_id, card.period);
                          setConfirmUnlink(false);
                        } finally {
                          setUnlinking(false);
                        }
                      }}
                      className="rounded bg-rose-700 text-white px-2 py-0.5 font-bold cursor-pointer disabled:opacity-50"
                    >
                      {unlinking ? "..." : "Confirm"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmUnlink(false)}
                      className="rounded border border-neutral-300 bg-white px-1.5 py-0.5 font-semibold text-neutral-700 cursor-pointer"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )
            )}
          </div>
        </div>
      )}

      {onUploadPolicyPdf && !isReadOnly && (
        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,image/*"
          className="hidden"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) {
              await onUploadPolicyPdf(
                file,
                isPrev ? "previous" : "future",
                card.tenure_id,
                card.year
              );
            }
          }}
        />
      )}
    </div>
  );
}
