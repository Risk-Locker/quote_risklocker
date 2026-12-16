"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowSquareOut,
  Check,
  DownloadSimple,
  FilePdf,
  Trash,
  UploadSimple,
} from "@phosphor-icons/react";
import { fileUrl } from "@/lib/api";
import { CANONICAL_PERIL_CATALOG } from "./PerilsChecklistEditor";
import { DynamicAddonsControl } from "./DynamicAddonsControl";
import { InlineComparisonFieldEditor } from "./InlineComparisonFieldEditor";
import { formatLlpLlop, isLlpLlopIncluded } from "../types";
import type {
  CompanyAddonCatalog,
  DynamicAddonDefinition,
  PolicyTimelineCardData,
  TenureAddonConfig,
  TenureSpec,
} from "../types";

const PERIL_LABEL_BY_CODE = new Map(CANONICAL_PERIL_CATALOG.map((c) => [c.code, c.label]));

export interface PolicyBentoTilesProps {
  isCurrent: boolean; isPrev: boolean; canEdit: boolean; isReadOnly: boolean;
  isUploading: boolean; isUnlinkingCovernote: boolean; src: Record<string, any>;
  card?: PolicyTimelineCardData; covernote?: Record<string, any>; tenure?: TenureSpec;
  companyName: string; sumInsured: number; isAgreed: boolean;
  motorPremNum: number; totalPayNum: number; hasDiscount: boolean; hasPayDiscount: boolean;
  discPct: number; motorDisp: string; netMotorDisp: string; grossPayDisp: string; netPayDisp: string;
  fixedCostsVal: number | null; displayNcd: number | null; windscreenVal: number;
  rawTowing: string; towingDisp: string; betDisp: string; betColorClass: string;
  canonicalPerils: string[]; extraAddonsMap: Record<string, string>;
  dynamicAddonCatalog: DynamicAddonDefinition[]; uploadedFileId?: string | null;
  companyCatalog?: CompanyAddonCatalog | null;
  tenureAddonConfig?: TenureAddonConfig | null;
  showBundleRow?: boolean;
  hasAnyBundles?: boolean;
  onUpdateAddonConfig?: (patch: Record<string, any>) => Promise<void>;
  uploadedFileName: string; sessionId?: string | null; sourceKind: string;
  confirmUnlink: boolean; unlinking: boolean;
  onSetConfirmUnlink: (v: boolean) => void; onSetUnlinking: (v: boolean) => void;
  onSave: (patch: Record<string, any>) => Promise<void>;
  onTriggerReplace: () => void; onUnlinkCovernote?: () => void;
  onUnlinkTimelineCovernote?: (targetTenureId: string, periodLabel: string) => Promise<void>;
  onOpenWorkspace?: (url: string, openInNewTab?: boolean) => void;
  onViewPdf?: (session: { sessionId: string; companyName: string; uploadedFileId?: string | null }) => void;
  activePdfFileId?: string | null;
  canTriggerReplace: boolean;
}

export function PolicyBentoTiles({
  isCurrent,
  canEdit,
  isReadOnly,
  isUploading,
  isUnlinkingCovernote,
  src,
  card,
  covernote,
  tenure,
  companyName,
  sumInsured,
  isAgreed,
  motorPremNum,
  totalPayNum,
  hasDiscount,
  hasPayDiscount,
  discPct,
  motorDisp,
  netMotorDisp,
  grossPayDisp,
  netPayDisp,
  fixedCostsVal,
  displayNcd,
  windscreenVal,
  rawTowing,
  towingDisp,
  betDisp,
  betColorClass,
  canonicalPerils,
  extraAddonsMap,
  dynamicAddonCatalog,
  companyCatalog = null,
  tenureAddonConfig = null,
  showBundleRow = false,
  hasAnyBundles = false,
  onUpdateAddonConfig,
  uploadedFileId,
  uploadedFileName,
  sessionId,
  sourceKind,
  confirmUnlink,
  unlinking,
  onSetConfirmUnlink,
  onSetUnlinking,
  onSave,
  onTriggerReplace,
  onUnlinkCovernote,
  onUnlinkTimelineCovernote,
  onOpenWorkspace,
  onViewPdf,
  activePdfFileId,
  canTriggerReplace,
}: PolicyBentoTilesProps) {
  const isViewingThisPdf = Boolean(activePdfFileId && uploadedFileId && activePdfFileId === uploadedFileId);
  return (
    <>
      {/* Tile 1: Financials */}
      <div className="min-w-[196px] w-[200px] shrink-0 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/75 p-2 space-y-1 text-[11px]">
        <div className="text-[9.5px] font-bold uppercase tracking-wider text-[#6e6e73]">
          Financials
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Sum Insured</span>
          <span className="font-mono font-bold text-[#1b1717] text-right">
            {canEdit ? (
              <InlineComparisonFieldEditor
                field="sum_insured"
                label="Sum Insured (RM)"
                currentValue={sumInsured}
                onSave={onSave}
              >
                <span>
                  {sumInsured > 0
                    ? `RM ${sumInsured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                    : "—"}
                </span>
              </InlineComparisonFieldEditor>
            ) : sumInsured > 0 ? (
              `RM ${sumInsured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
            ) : (
              "—"
            )}
          </span>
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Valuation</span>
          {canEdit ? (
            <InlineComparisonFieldEditor
              field="agreed_value"
              label="Agreed Value / Valuation"
              currentValue={isAgreed ? "Yes" : src.valuation_type === "not_applicable" ? "Not Applicable" : "No"}
              onSave={onSave}
            >
              <span className="text-[10px] font-semibold text-[#1b1717]">
                {isAgreed ? "Agreed" : src.valuation_type === "not_applicable" ? "N/A" : "Market"}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className="text-[10px] font-semibold text-[#1b1717]">
              {sumInsured > 0 ? (isAgreed ? "Agreed" : src.valuation_type === "not_applicable" ? "N/A" : "Market") : "—"}
            </span>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Motor Prem</span>
          {canEdit ? (
            <InlineComparisonFieldEditor
              field="motor_premium"
              label="Motor Premium (RM)"
              currentValue={src.exact_motor_premium ?? motorPremNum}
              onSave={onSave}
            >
              <span className="font-mono font-bold text-[#1b1717]">
                {hasDiscount
                  ? `RM ${netMotorDisp}${discPct > 0 ? ` (-${discPct % 1 === 0 ? discPct.toFixed(0) : discPct}%)` : ""}`
                  : motorPremNum > 0
                    ? `RM ${motorDisp}`
                    : "—"}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className="font-mono font-bold text-[#1b1717]">
              {motorPremNum > 0 ? `RM ${hasDiscount ? netMotorDisp : motorDisp}` : "—"}
            </span>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">{isCurrent ? "Payable" : "Total"}</span>
          {canEdit ? (
            <InlineComparisonFieldEditor
              field="total_payable"
              label="Premium Payable (RM)"
              currentValue={src.exact_total_payable ?? totalPayNum}
              onSave={onSave}
            >
              <span className={`font-mono font-bold ${isCurrent ? "text-emerald-700" : "text-[#1b1717]"}`}>
                {totalPayNum > 0 ? `RM ${hasPayDiscount ? netPayDisp : grossPayDisp}` : "—"}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className={`font-mono font-bold ${isCurrent ? "text-emerald-700" : "text-[#1b1717]"}`}>
              {totalPayNum > 0 ? `RM ${hasPayDiscount ? netPayDisp : grossPayDisp}` : "—"}
            </span>
          )}
        </div>
        {isCurrent && fixedCostsVal !== null && (
          <div className="flex justify-between items-center gap-1">
            <span className="text-[#6e6e73]">Tax + Run</span>
            {canEdit ? (
              <InlineComparisonFieldEditor
                field="fixed_costs"
                label="Fixed Costs (Road Tax + Runner)"
                currentValue={fixedCostsVal.toFixed(2)}
                roadTax={covernote?.road_tax ?? tenure?.road_tax ?? 0}
                runnerFee={covernote?.runner_fee ?? tenure?.runner_fee ?? 0}
                includeRoadTax={covernote?.include_road_tax !== false && tenure?.include_road_tax !== false}
                includeRunnerFee={covernote?.include_runner_fee !== false && tenure?.include_runner_fee !== false}
                onSave={onSave}
              >
                <span className="font-mono font-medium text-[#1b1717]">
                  RM {fixedCostsVal.toFixed(2)}
                </span>
              </InlineComparisonFieldEditor>
            ) : (
              <span className="font-mono font-medium text-[#1b1717]">
                RM {fixedCostsVal.toFixed(2)}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Tile 2: Core Terms */}
      <div className="min-w-[178px] w-[184px] shrink-0 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/75 p-2 space-y-1 text-[11px]">
        <div className="text-[9.5px] font-bold uppercase tracking-wider text-[#6e6e73]">
          Core Terms
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">NCD</span>
          <span className="font-mono font-bold text-[#1b1717]">
            {displayNcd != null ? `${parseFloat(Number(displayNcd).toFixed(2))}%` : "—"}
          </span>
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Windscreen</span>
          {canEdit ? (
            <InlineComparisonFieldEditor
              field="windscreen_sum_insured"
              label="Windscreen (RM)"
              currentValue={windscreenVal}
              windscreenLookupContext={{
                tenure_id: card?.tenure_id || tenure?.id,
                session_id: sessionId || card?.session_id,
                brand: tenure?.car_brand,
                model: card?.vehicle_model || tenure?.vehicle_model,
                manufacture_year: card?.manufacture_year ?? tenure?.manufacture_year,
                vehicle_type: tenure?.vehicle_type,
              }}
              onSave={onSave}
            >
              <span className="font-mono font-medium text-[#1b1717]">
                {windscreenVal > 0
                  ? `RM ${windscreenVal.toLocaleString("en-MY", { minimumFractionDigits: 0 })}`
                  : "Not Included"}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className="font-mono font-medium text-[#1b1717]">
              {windscreenVal > 0
                ? `RM ${windscreenVal.toLocaleString("en-MY", { minimumFractionDigits: 0 })}`
                : "Not Included"}
            </span>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Towing</span>
          {canEdit ? (
            <InlineComparisonFieldEditor
              field="towing_limit"
              label="Towing Limit"
              currentValue={rawTowing}
              onSave={onSave}
            >
              <span className="font-mono font-medium text-[#1b1717] truncate max-w-[100px]">
                {towingDisp}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className="font-mono font-medium text-[#1b1717] truncate max-w-[100px]">
              {towingDisp}
            </span>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Betterment</span>
          {isCurrent && canEdit ? (
            <InlineComparisonFieldEditor
              field="waiver_betterment"
              label="Betterment Waiver"
              currentValue={betDisp}
              companyName={companyName}
              manufactureYear={covernote?.manufacture_year || tenure?.manufacture_year}
              waiverBetterment={covernote?.waiver_betterment}
              bettermentRate={covernote?.betterment_rate}
              isBettermentAuto={covernote?.betterment_is_auto}
              onSave={onSave}
            >
              <span className={`font-bold ${betColorClass}`}>{betDisp}</span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className={`font-bold ${betColorClass}`}>{betDisp}</span>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Excess</span>
          {isCurrent && canEdit ? (
            <InlineComparisonFieldEditor
              field="excess"
              label="Excess (RM)"
              currentValue={src.excess ?? 0}
              onSave={onSave}
            >
              <span className="font-mono font-medium text-[#1b1717]">
                RM {Number(src.excess || 0).toFixed(2)}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className="font-mono font-medium text-[#1b1717]">
              {src.excess != null ? `RM ${Number(src.excess).toFixed(2)}` : "—"}
            </span>
          )}
        </div>
      </div>

      {/* Tile 3: Perils & Riders */}
      <div className="min-w-[214px] w-[224px] shrink-0 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/75 p-2 space-y-1 text-[11px]">
        <div className="flex items-center justify-between gap-1">
          <span className="text-[9.5px] font-bold uppercase tracking-wider text-[#6e6e73]">
            Perils ({canonicalPerils.length})
          </span>
          {canEdit && (
            <InlineComparisonFieldEditor
              field="included_perils"
              label="Edit Included Perils"
              currentValue={canonicalPerils.join(", ")}
              canonicalPerils={canonicalPerils}
              onSave={onSave}
            >
              <span className="text-[10px] font-semibold text-emerald-800 hover:underline">
                Edit
              </span>
            </InlineComparisonFieldEditor>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">Special Perils</span>
          {canEdit ? (
            <InlineComparisonFieldEditor
              field="special_perils"
              label="Special Perils"
              currentValue={src.special_perils || "Not Included"}
              onSave={onSave}
            >
              <span className="font-medium text-[#1b1717] truncate max-w-[110px]">
                {src.special_perils || "Not Included"}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className="font-medium text-[#1b1717] truncate max-w-[110px]">
              {src.special_perils || "Not Included"}
            </span>
          )}
        </div>
        <div className="flex justify-between items-center gap-1">
          <span className="text-[#6e6e73]">LLP / LLOP</span>
          <div className="flex items-center gap-1 font-medium text-[10.5px]">
            {canEdit ? (
              <>
                <InlineComparisonFieldEditor
                  field="llp"
                  label="LLP"
                  currentValue={src.llp || "Not Included"}
                  onSave={onSave}
                >
                  <span className={isLlpLlopIncluded(src.llp) ? "text-[#1b1717]" : "text-[#6e6e73]"}>
                    {isLlpLlopIncluded(src.llp) ? "LLP✓" : "LLP—"}
                  </span>
                </InlineComparisonFieldEditor>
                <span className="text-[#d1d1d6]">/</span>
                <InlineComparisonFieldEditor
                  field="llop"
                  label="LLOP"
                  currentValue={src.llop || "Not Included"}
                  onSave={onSave}
                >
                  <span className={isLlpLlopIncluded(src.llop) ? "text-[#1b1717]" : "text-[#6e6e73]"}>
                    {isLlpLlopIncluded(src.llop) ? "LLOP✓" : "LLOP—"}
                  </span>
                </InlineComparisonFieldEditor>
              </>
            ) : (
              <span className="text-[#1b1717]">
                {formatLlpLlop(src.llp) === "Not Included" ? "No" : "Yes"} /{" "}
                {formatLlpLlop(src.llop) === "Not Included" ? "No" : "Yes"}
              </span>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1 pt-0.5">
          {canonicalPerils.slice(0, 3).map((code) => (
            <span
              key={code}
              className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-1.5 py-0 text-[9.5px] font-semibold text-emerald-800"
            >
              <Check size={8} weight="bold" />
              {PERIL_LABEL_BY_CODE.get(String(code).toUpperCase()) || code}
            </span>
          ))}
          {canonicalPerils.length > 3 && (
            <span className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-1.5 py-0 text-[9.5px] font-bold text-[#1b1717]">
              +{canonicalPerils.length - 3}
            </span>
          )}
          {/* Collapsed Cover Note shows ONLY included Bundle / Extra Add-ons */}
          {src.selected_bundle && (
            canEdit && (companyCatalog?.bundles?.length ?? 0) > 0 ? (
              <InlineComparisonFieldEditor
                field="selected_bundle"
                label="Bundle / PA Plan"
                currentValue={
                  src.selected_bundle.tier_label && src.selected_bundle.tier_label.toLowerCase() !== "default"
                    ? `${src.selected_bundle.bundle_name} · ${src.selected_bundle.tier_label}`
                    : src.selected_bundle.bundle_name
                }
                companyBundles={companyCatalog?.bundles || []}
                selectedBundle={src.selected_bundle}
                onSave={onSave}
              >
                <span className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-1.5 py-0 text-[9.5px] font-bold text-emerald-800">
                  <Check size={8} weight="bold" />
                  {src.selected_bundle.tier_label && src.selected_bundle.tier_label.toLowerCase() !== "default"
                    ? `${src.selected_bundle.bundle_name} · ${src.selected_bundle.tier_label}`
                    : src.selected_bundle.bundle_name}
                </span>
              </InlineComparisonFieldEditor>
            ) : (
              <span className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-1.5 py-0 text-[9.5px] font-bold text-emerald-800">
                <Check size={8} weight="bold" />
                {src.selected_bundle.tier_label && src.selected_bundle.tier_label.toLowerCase() !== "default"
                  ? `${src.selected_bundle.bundle_name} · ${src.selected_bundle.tier_label}`
                  : src.selected_bundle.bundle_name}
              </span>
            )
          )}
          {dynamicAddonCatalog
            .filter((def) => String(extraAddonsMap[def.key] || "").trim().toLowerCase() === "yes")
            .map((def) => (
              <span
                key={def.key}
                className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-1.5 py-0 text-[9.5px] font-bold text-emerald-800"
                title={`${def.label}: Included`}
              >
                <Check size={8} weight="bold" />
                {def.label}
              </span>
            ))}
          {canEdit && (
            <DynamicAddonsControl
              currentExtraAddons={extraAddonsMap}
              catalog={dynamicAddonCatalog}
              pinnedKeys={isCurrent ? (tenureAddonConfig?.pinned_keys || []) : []}
              offeredKeys={companyCatalog?.has_published_catalog ? companyCatalog.offered_keys : null}
              onSetAddon={(key, val) => onSave({ extra_addons: { [key]: val } })}
              onPinToggle={
                isCurrent && onUpdateAddonConfig
                  ? (key, pin) => onUpdateAddonConfig(pin ? { pin_key: key } : { unpin_key: key })
                  : undefined
              }
              onAddCustomAddon={
                isCurrent && onUpdateAddonConfig
                  ? (addonLabel) =>
                      onUpdateAddonConfig({
                        add_custom_addon: { label: addonLabel, apply_to_covernote: true },
                      })
                  : undefined
              }
              showBundleRow={isCurrent ? showBundleRow : false}
              hasBundles={isCurrent ? hasAnyBundles : false}
              onToggleBundleRow={
                isCurrent && onUpdateAddonConfig
                  ? (show) => onUpdateAddonConfig({ show_bundle_row: show })
                  : undefined
              }
              label="+ Add-on"
            />
          )}
        </div>
      </div>

      {/* Tile 4: Vehicle & Actions */}
      <div className="min-w-[164px] w-[170px] shrink-0 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-[#f5f5f7]/75 p-2 flex flex-col justify-between gap-1.5 text-[10.5px]">
        <div className="space-y-1">
          <div className="text-[9.5px] font-bold uppercase tracking-wider text-[#6e6e73]">
            {isCurrent ? "Vehicle & Actions" : "Documents & Actions"}
          </div>
          {isCurrent && (
            <>
              <div className="flex justify-between items-center gap-1 text-[10.5px]">
                <span className="text-[#6e6e73] shrink-0">Model</span>
                {canEdit ? (
                  <InlineComparisonFieldEditor
                    field="vehicle_model"
                    label="Vehicle Model"
                    currentValue={covernote?.vehicle_model || tenure?.vehicle_model || ""}
                    onSave={onSave}
                  >
                    <span className="font-medium text-[#1b1717] truncate max-w-[96px]">
                      {covernote?.vehicle_model || tenure?.vehicle_model || "—"}
                    </span>
                  </InlineComparisonFieldEditor>
                ) : (
                  <span className="font-medium text-[#1b1717] truncate max-w-[96px]">
                    {covernote?.vehicle_model || tenure?.vehicle_model || "—"}
                  </span>
                )}
              </div>
              <div className="flex justify-between items-center gap-1 text-[10.5px]">
                <span className="text-[#6e6e73]">YOM</span>
                {canEdit ? (
                  <InlineComparisonFieldEditor
                    field="manufacture_year"
                    label="Year of Manufacture (YOM)"
                    currentValue={covernote?.manufacture_year || tenure?.manufacture_year || ""}
                    onSave={onSave}
                  >
                    <span className="font-mono font-medium text-[#1b1717]">
                      {covernote?.manufacture_year || tenure?.manufacture_year || "—"}
                    </span>
                  </InlineComparisonFieldEditor>
                ) : (
                  <span className="font-mono font-medium text-[#1b1717]">
                    {covernote?.manufacture_year || tenure?.manufacture_year || "—"}
                  </span>
                )}
              </div>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {uploadedFileId && (
            <>
              {onViewPdf ? (
                <button
                  type="button"
                  onClick={() =>
                    onViewPdf({
                      sessionId: sessionId || `file-${uploadedFileId}`,
                      companyName: `${companyName || "Policy"} (${isCurrent ? "Cover Note" : card?.year ?? "Policy"})`,
                      uploadedFileId,
                    })
                  }
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 font-semibold cursor-pointer ${
                    isViewingThisPdf
                      ? "bg-[#1b1717] text-white border-[#1b1717]"
                      : isCurrent
                        ? "bg-emerald-700 hover:bg-emerald-800 text-white border-emerald-700"
                        : "bg-white hover:border-[#1b1717] text-[#1b1717] border-[#e5e5ea]"
                  }`}
                  title="Open source PDF in side-by-side viewer"
                >
                  <FilePdf
                    size={11}
                    weight="bold"
                    className={isViewingThisPdf ? "text-amber-300" : isCurrent ? "text-white" : "text-[#ed1c24]"}
                  />
                  <span>{isViewingThisPdf ? "Viewing PDF ★" : "PDF"}</span>
                </button>
              ) : (
                <a
                  href={fileUrl(`/uploaded-files/${uploadedFileId}/content`)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 font-semibold ${
                    isCurrent
                      ? "bg-emerald-700 hover:bg-emerald-800 text-white border-emerald-700"
                      : "bg-white hover:border-[#1b1717] text-[#1b1717] border-[#e5e5ea]"
                  }`}
                >
                  <FilePdf size={11} weight="bold" className={isCurrent ? "text-white" : "text-[#ed1c24]"} />
                  <span>PDF</span>
                </a>
              )}
              <a
                href={fileUrl(`/uploaded-files/${uploadedFileId}/content`)}
                download={uploadedFileName}
                className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] px-1.5 py-0.5 font-semibold text-[#1b1717]"
                title="Download PDF"
              >
                <DownloadSimple size={11} weight="bold" />
              </a>
            </>
          )}
          {sessionId && (
            <Link
              href={`/sessions/${sessionId}/review` as Route}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                if (onOpenWorkspace) {
                  e.preventDefault();
                  onOpenWorkspace(`/sessions/${sessionId}/review`, true);
                }
              }}
              className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] px-2 py-0.5 font-semibold text-[#1b1717]"
            >
              <span>Wksp</span>
              <ArrowSquareOut size={10} weight="bold" />
            </Link>
          )}
          {!isCurrent && card && (
            <Link
              href={`/comparison?tenure_id=${card.tenure_id}` as Route}
              className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] px-2 py-0.5 font-semibold text-[#1b1717]"
            >
              <span>Compare</span>
              <ArrowSquareOut size={10} weight="bold" />
            </Link>
          )}
          {!isCurrent && canTriggerReplace && !isReadOnly && (
            <button
              type="button"
              disabled={isUploading}
              onClick={onTriggerReplace}
              className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:border-[#1b1717] px-2 py-0.5 font-semibold text-[#1b1717] cursor-pointer disabled:opacity-50"
            >
              <UploadSimple size={10} weight="bold" />
              <span>{isUploading ? "..." : "Replace"}</span>
            </button>
          )}
          {isCurrent && !isReadOnly && onUnlinkCovernote && (
            <button
              type="button"
              disabled={isUnlinkingCovernote}
              onClick={onUnlinkCovernote}
              className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 hover:bg-rose-100 px-2 py-0.5 font-semibold text-rose-700 cursor-pointer disabled:opacity-50"
              title="Delete Cover Note (moves to Trash)"
            >
              <Trash size={10} weight="bold" />
              <span>{isUnlinkingCovernote ? "..." : "Delete"}</span>
            </button>
          )}
          {!isCurrent && sourceKind === "covernote" && onUnlinkTimelineCovernote && !isReadOnly && card && (
            !confirmUnlink ? (
              <button
                type="button"
                onClick={() => onSetConfirmUnlink(true)}
                className="inline-flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 hover:bg-rose-100 px-2 py-0.5 font-semibold text-rose-700 cursor-pointer"
                title="Delete Cover Note (moves to Trash)"
              >
                <Trash size={10} weight="bold" />
                <span>Delete</span>
              </button>
            ) : (
              <div className="w-full flex items-center justify-between gap-1 rounded-[var(--rl-radius-sm)] border border-rose-300 bg-rose-50 px-1.5 py-0.5">
                <button
                  type="button"
                  disabled={unlinking}
                  onClick={async () => {
                    onSetUnlinking(true);
                    try {
                      await onUnlinkTimelineCovernote(card.tenure_id, card.period);
                      onSetConfirmUnlink(false);
                    } finally {
                      onSetUnlinking(false);
                    }
                  }}
                  className="rounded bg-rose-700 text-white px-1.5 py-0.5 text-[9.5px] font-bold cursor-pointer disabled:opacity-50"
                >
                  {unlinking ? "..." : "Confirm"}
                </button>
                <button
                  type="button"
                  onClick={() => onSetConfirmUnlink(false)}
                  className="rounded border border-neutral-300 bg-white px-1.5 py-0.5 text-[9.5px] font-semibold text-[#1b1717] cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            )
          )}
        </div>
      </div>
    </>
  );
}
