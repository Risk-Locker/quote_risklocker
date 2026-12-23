"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  Star,
  ShieldCheck,
  Eye,
  EyeSlash,
  FilePdf,
  ArrowsClockwise,
  PencilSimple,
  CheckCircle,
  Trash,
  ChatText,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { formatShortInsurerName, formatBenefitCoverage } from "@/lib/benefit-utils";
import { formatLlpLlop, isLlpLlopIncluded, formatMoneyWithRounding } from "../types";
import type {
  CompanyAddonCatalog,
  ComparisonEntry,
  DynamicAddonDefinition,
  ManualOverrideMeta,
  RoundingMode,
  TenureAddonConfig,
  TenureSpec,
} from "../types";
import type { RecentChangeMarker } from "@/hooks/useRealtimeSync";
import { InlineComparisonFieldEditor } from "./InlineComparisonFieldEditor";
import { DynamicAddonsControl } from "./DynamicAddonsControl";
import { InsurerRemarkControl } from "./InsurerRemarkControl";

export interface UnderwriterQuoteCardProps {
  entry: ComparisonEntry;
  group: {
    groupKey?: string;
    companyName: string;
    companyId: string | null;
    entries: ComparisonEntry[];
    hasWinner: boolean;
    isRef?: boolean;
  };
  activeIds: string[];
  isViewingPdf: boolean;
  isSpotlighted?: boolean;
  visibleRanksMap: Record<string, number>;
  visibleDisplayEntriesCount: number;
  editingRankEntryId: string | null;
  tenure: TenureSpec;
  selectingWinnerId: string | null;
  promotingEntryId: string | null;
  rescanningQuoteId: string | null;
  isRescanning: boolean;
  onToggleHideEntry: (entry: ComparisonEntry) => void;
  onSetManualRank: (entry: ComparisonEntry, rank: number) => void;
  onSetEditingRankEntryId: (id: string | null) => void;
  onSelectActiveVersion: (groupKey: string, id: string) => void;
  onViewPdf: (session: { sessionId: string; companyName: string; uploadedFileId?: string | null }) => void;
  onRescanQuote: (entry: ComparisonEntry) => void;
  onSelectWinner: (id: string) => void;
  onEditEntry: (entry: ComparisonEntry) => void;
  onPromoteToCovernote: (entry: ComparisonEntry) => void;
  onDeleteEntry: (id: string, deleteCompany: boolean) => void;
  onPatchEntryField?: (entry: ComparisonEntry, patch: Record<string, any>) => Promise<void>;
  onSaveInsurerRemark?: (entry: ComparisonEntry, remark: string | null) => Promise<void>;
  onOpenWorkspace?: (url: string, openInNewTab?: boolean) => void;
  onMoveToRef?: (sessionId: string) => Promise<void>;
  onConvertFromRef?: (sessionId: string) => Promise<void>;
  movingToRefSessionId?: string | null;
  roundingMode?: RoundingMode;
  activeDynamicAddons?: DynamicAddonDefinition[];
  dynamicAddonCatalog?: DynamicAddonDefinition[];
  companyCatalog?: CompanyAddonCatalog | null;
  tenureAddonConfig?: TenureAddonConfig | null;
  showBundleRow?: boolean;
  hasAnyBundles?: boolean;
  onUpdateAddonConfig?: (patch: Record<string, any>) => Promise<void>;
  isReadOnly?: boolean;
  remoteFocus?: string | null;
  remoteEditorName?: string | null;
  recentChanges?: Record<string, RecentChangeMarker>;
  onHoverFocus?: (focusKey: string | null) => void;
  subgridRowCount?: number;
}

export function UnderwriterQuoteCard({
  entry,
  group,
  activeIds,
  isViewingPdf,
  isSpotlighted = false,
  visibleRanksMap,
  visibleDisplayEntriesCount,
  editingRankEntryId,
  tenure,
  selectingWinnerId,
  promotingEntryId,
  rescanningQuoteId,
  isRescanning,
  onToggleHideEntry,
  onSetManualRank,
  onSetEditingRankEntryId,
  onSelectActiveVersion,
  onViewPdf,
  onRescanQuote,
  onSelectWinner,
  onEditEntry,
  onPromoteToCovernote,
  onDeleteEntry,
  onPatchEntryField,
  onSaveInsurerRemark,
  onOpenWorkspace,
  onMoveToRef,
  onConvertFromRef,
  movingToRefSessionId = null,
  roundingMode = "exact",
  activeDynamicAddons = [],
  dynamicAddonCatalog,
  companyCatalog = null,
  tenureAddonConfig = null,
  showBundleRow = false,
  hasAnyBundles = false,
  onUpdateAddonConfig,
  isReadOnly = false,
  remoteFocus = null,
  remoteEditorName = null,
  recentChanges = {},
  onHoverFocus,
  subgridRowCount,
}: UnderwriterQuoteCardProps) {
  const isRemoteFocused =
    remoteFocus === `entry:${entry.id}` || (Boolean(remoteFocus) && remoteFocus!.startsWith(`entry:${entry.id}:`));
  const renderLiveFieldMarker = (fieldKey: string) => {
    const change = recentChanges?.[`entry:${entry.id}:${fieldKey}`];
    if (change) {
      return (
        <span className="ml-1 inline-flex items-center rounded bg-emerald-100 border border-emerald-300 px-1 py-0.2 text-[9px] font-bold text-emerald-900 animate-pulse normal-case shrink-0">
          Updated by {change.actorName.split(" ")[0]}
        </span>
      );
    }
    if (isReadOnly && remoteFocus === `entry:${entry.id}:${fieldKey}`) {
      return (
        <span className="ml-1 inline-flex items-center rounded bg-amber-100 border border-amber-300 px-1 py-0.2 text-[9px] font-bold text-amber-900 normal-case shrink-0">
          {(remoteEditorName || "Editor").split(" ")[0]} viewing
        </span>
      );
    }
    return null;
  };
  const liveFieldRowCls = (fieldKey: string) => {
    if (recentChanges?.[`entry:${entry.id}:${fieldKey}`]) {
      return "ring-2 ring-emerald-400 bg-emerald-50/50 rounded-md px-1 -mx-1 transition-all duration-300";
    }
    if (isReadOnly && remoteFocus === `entry:${entry.id}:${fieldKey}`) {
      return "ring-1 ring-amber-400 bg-amber-50/50 rounded-md px-1 -mx-1 transition-all duration-150";
    }
    return "";
  };
  const isWinner = entry.is_recommended;
  const isRef = Boolean(entry.is_referred_case);
  const groupKey = group.groupKey || group.companyName;
  const overrides = entry.manual_overrides || [];
  const isFieldOverridden = (field: string) =>
    overrides.includes(field) || (field === "towing_limit" && overrides.includes("towing_km"));
  const getOverrideMeta = (...fields: string[]): ManualOverrideMeta | null => {
    const map = entry.manual_override_meta;
    if (!map) return null;
    for (const f of fields) {
      if (map[f]) return map[f];
    }
    return null;
  };
  const isSpecialPerilsIncluded = Boolean(
    entry.special_perils &&
    !["not included", "not covered", "none", "nil", "no", "-", "—", "tiada", "tidak termasuk"].includes(
      entry.special_perils.trim().toLowerCase()
    )
  );
  const renderReviewFlag = (fieldKey: string, label: string) => {
    const conflict = entry.redetect_conflicts?.[fieldKey];
    const reason = entry.review_flags?.[fieldKey];
    if (!reason && !conflict) return null;

    const formatConflictVal = (val: unknown) => {
      if (val === null || val === undefined || val === "") return "None";
      if (typeof val === "object") {
        const obj = val as Record<string, unknown>;
        if (obj.bundle_name) {
          return obj.tier_label ? `${obj.bundle_name} · ${obj.tier_label}` : String(obj.bundle_name);
        }
        return JSON.stringify(val);
      }
      return String(val);
    };

    const tooltip = conflict
      ? `Re-detect found ${formatConflictVal(conflict.detected)} while manual override is ${formatConflictVal(conflict.manual)}. Confirm (✓) to keep manual or Revert (↺) to accept detected.`
      : reason || "";

    return (
      <span
        className="inline-flex items-center gap-0.5 rounded bg-amber-50 border border-amber-300 px-1 py-0.5 text-[9px] font-bold text-amber-800 normal-case"
        title={tooltip}
      >
        <span>{conflict ? `⚠ PDF: ${formatConflictVal(conflict.detected)}` : "⚠"}</span>
        {!isReadOnly && onPatchEntryField ? (
          <>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onPatchEntryField(entry, { confirm_review_fields: [fieldKey] });
              }}
              className="rounded bg-emerald-600 text-white px-1 hover:bg-emerald-700 cursor-pointer"
              title={`Confirm ${label}`}
            >
              ✓
            </button>
            {conflict && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onPatchEntryField(entry, { clear_override_field: fieldKey });
                }}
                className="rounded bg-amber-600 text-white px-1 hover:bg-amber-700 cursor-pointer"
                title={`Revert ${label} to detected`}
              >
                ↺
              </button>
            )}
          </>
        ) : null}
      </span>
    );
  };

  const headerBgCls = isWinner ? "bg-[#f5f5f7]/60" : "bg-white";
  const [isEditingRemark, setIsEditingRemark] = React.useState(false);
  const hasCalloutBand = Boolean(
    entry.insurer_remark ||
      isEditingRemark ||
      (isRef && entry.ref_full_quote_hint) ||
      entry.ranking_explanation ||
      entry.notes
  );

  return (
    <div
      id={`comparison-entry-${entry.id}`}
      key={entry.id}
      style={subgridRowCount ? { gridRow: `span ${subgridRowCount} / span ${subgridRowCount}` } : undefined}
      className={`w-[286px] shrink-0 rounded-2xl overflow-hidden bg-white ${
        subgridRowCount
          ? "grid grid-rows-subgrid print:flex print:flex-col print:justify-between"
          : "flex flex-col justify-between"
      } transition-colors duration-200 relative break-inside-avoid print:w-auto print:flex-1 print:min-w-[200px] ${
        isRemoteFocused
          ? "border border-amber-400 ring-2 ring-amber-400 shadow-lg"
          : isSpotlighted
            ? "border border-emerald-600 ring-2 ring-emerald-500 shadow-xl"
            : isViewingPdf
              ? "border border-[#1b1717] ring-2 ring-[#1b1717] shadow-xl"
              : isWinner
                ? "border border-[#1b1717] ring-2 ring-[#1b1717] shadow-lg"
                : "border border-[#e5e5ea] shadow-xs hover:border-neutral-400"
      }`}
    >
      {/* Track 1: Equal Height Standardized Top Slot (h-8) */}
      {isSpotlighted ? (
        <div className="h-8 bg-emerald-600 text-white text-xs font-bold px-3 flex items-center justify-between shrink-0">
          <span className="flex items-center gap-1.5">
            <ShieldCheck size={14} weight="fill" />
            REFERENCED BY COPILOT
          </span>
          <span className="text-[10px] font-mono">Rank #{visibleRanksMap[entry.id] ?? entry.rank ?? 1}</span>
        </div>
      ) : isWinner ? (
        <div className="h-8 bg-[#1b1717] text-white text-xs font-bold px-3 flex items-center justify-between shrink-0 print:bg-black print:text-white">
          <span className="flex items-center gap-1.5">
            <Star weight="fill" size={13} className="text-amber-400" />
            RECOMMENDED WINNER
          </span>
          <ShieldCheck size={15} weight="bold" />
        </div>
      ) : isRef ? (
        <div className="h-8 bg-amber-50/90 text-amber-950 px-3 flex items-center justify-between shrink-0 border-b border-amber-200/80">
          <span className="text-[11px] font-bold text-amber-950 flex items-center gap-1.5">
            <span>Ref Quotation</span>
          </span>
          <span className="text-[10px] text-amber-800 font-mono">Rank #{visibleRanksMap[entry.id] ?? entry.rank ?? 1}</span>
        </div>
      ) : (
        <div className="h-8 bg-[#f5f5f7]/80 text-[#6e6e73] px-3 flex items-center justify-between shrink-0 border-b border-[#e5e5ea]/60">
          <span className="text-[11px] font-semibold text-neutral-600">Quotation Option</span>
          <span className="text-[10px] text-neutral-400 font-mono">Rank #{visibleRanksMap[entry.id] ?? entry.rank ?? 1}</span>
        </div>
      )}

      {/* Track 2: Header Row 1 — Company Name + Badges + Controls */}
      <div className={`px-4 pt-4 pb-1 flex items-center justify-between gap-2 ${headerBgCls}`}>
        <div className="flex items-center gap-1 min-w-0">
          <h3 className="font-bold text-sm text-[#1b1717] uppercase tracking-tight truncate whitespace-nowrap" title={entry.company_name}>
            {formatShortInsurerName(entry.company_name)}
          </h3>
          {isRef && (
            <span className="rounded bg-amber-100 text-amber-900 border border-amber-300 px-1.5 py-0.5 text-[9px] font-bold uppercase shrink-0">
              REF
            </span>
          )}
          {entry.converted_from_image && (
            <span className="rounded bg-neutral-100 text-neutral-700 border border-neutral-200 px-1 py-0.5 text-[9px] font-semibold shrink-0">
              IMG
            </span>
          )}
          {renderReviewFlag("company_name", "Insurer Name")}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {isViewingPdf && (
            <span className="rounded bg-[#1b1717] text-white px-1.5 py-0.2 text-[9px] font-bold">
              PDF ★
            </span>
          )}
          <button
            type="button"
            disabled={isReadOnly || rescanningQuoteId === entry.id || isRescanning}
            onClick={() => onRescanQuote(entry)}
            className="p-1 rounded text-neutral-400 hover:text-[#1b1717] hover:bg-neutral-100 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            title={isReadOnly ? "Read-only: active editor holds control" : rescanningQuoteId === entry.id ? "Re-analyzing quotation..." : "Re-extract & re-analyze quote from source PDF"}
          >
            <ArrowsClockwise
              size={15}
              weight="bold"
              className={rescanningQuoteId === entry.id ? "animate-spin text-[#ed1c24]" : ""}
            />
          </button>
          <button
            type="button"
            disabled={isReadOnly}
            onClick={() => onToggleHideEntry(entry)}
            className={`p-1 rounded text-neutral-400 hover:text-[#1b1717] hover:bg-neutral-100 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              entry.is_hidden ? "text-neutral-400 bg-neutral-100" : ""
            }`}
            title={isReadOnly ? "Read-only: active editor holds control" : entry.is_hidden ? "Unhide this quotation card" : "Hide this card from comparison & snapshot"}
          >
            {entry.is_hidden ? <EyeSlash size={15} weight="bold" /> : <Eye size={15} />}
          </button>
        </div>
      </div>

      {/* Track 3: Header Row 2 — Rank Badge & Manual Rank Picker */}
      <div className={`px-4 py-1 flex items-center justify-between gap-1 ${headerBgCls}`}>
        {editingRankEntryId === entry.id && visibleDisplayEntriesCount > 1 ? (
          <div className="flex items-center gap-1 flex-wrap py-0.5">
            <span className="text-[10px] text-[#6e6e73] font-bold mr-0.5">Rank:</span>
            {Array.from({ length: visibleDisplayEntriesCount }, (_, i) => i + 1).map((num) => {
              const currentRank = visibleRanksMap[entry.id] ?? 1;
              return (
                <button
                  key={num}
                  type="button"
                  onClick={() => {
                    onSetManualRank(entry, num);
                    onSetEditingRankEntryId(null);
                  }}
                  className={`w-6 h-6 flex items-center justify-center text-[11px] font-bold rounded border cursor-pointer transition-colors ${
                    currentRank === num
                      ? "bg-[#1b1717] text-white border-[#1b1717] font-black"
                      : "bg-white text-[#454545] border-[#e5e5ea] hover:bg-neutral-100"
                  }`}
                >
                  {num}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => onSetEditingRankEntryId(null)}
              className="text-[11px] text-[#6e6e73] hover:text-[#1b1717] ml-1 cursor-pointer font-bold px-1"
              title="Close"
            >
              ✕
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-1.5">
            {(() => {
              const r = visibleRanksMap[entry.id] ?? 1;
              const canEdit = !isReadOnly && visibleDisplayEntriesCount > 1;
              return (
                <button
                  type="button"
                  disabled={!canEdit}
                  onClick={() => canEdit && onSetEditingRankEntryId(entry.id)}
                  className={`rounded font-bold px-2 py-0.5 text-[11px] transition-colors ${
                    r === 1
                      ? "bg-amber-100 text-amber-950 border border-amber-300"
                      : "bg-neutral-100 text-neutral-800 border border-neutral-300"
                  } ${canEdit ? "hover:bg-amber-200 cursor-pointer" : "cursor-default"}`}
                  title={isReadOnly ? "Read-only mode" : canEdit ? "Click to change rank" : "Only 1 quotation visible"}
                >
                  Rank #{r}
                </button>
              );
            })()}
            {entry.manual_rank != null && (
              <span className="text-[9px] text-[#8e8e93] font-semibold">(Manual)</span>
            )}
            {isWinner && (
              <span className="text-[9px] font-bold text-amber-700 bg-amber-50 px-1.5 py-0.2 rounded border border-amber-200">
                Winner ★
              </span>
            )}
          </div>
        )}
        {editingRankEntryId !== entry.id && !isReadOnly && onSaveInsurerRemark && (
          <button
            type="button"
            onClick={() => setIsEditingRemark((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-medium transition-colors cursor-pointer shrink-0 no-print print:hidden ${
              entry.insurer_remark
                ? "border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100"
                : "border-dashed border-neutral-300 bg-white/80 text-[#6e6e73] hover:border-amber-400 hover:bg-amber-50/70 hover:text-amber-900"
            }`}
            title={entry.insurer_remark ? "Edit insurer remark" : "Add insurer remark"}
            aria-label={entry.insurer_remark ? "Edit insurer remark" : "Add insurer remark"}
          >
            <ChatText size={11} weight={entry.insurer_remark ? "fill" : "bold"} />
            <span>{entry.insurer_remark ? "Remark" : "+ Remark"}</span>
          </button>
        )}
      </div>

      {/* Track 4: Header Row 2.5 — Insurer Remark + Ranking & YoY Comparative Callout */}
      <div className={`${hasCalloutBand ? "px-4 py-1.5 space-y-1.5" : ""} ${headerBgCls}`}>
        {(entry.insurer_remark || (onSaveInsurerRemark && isEditingRemark)) ? (
          <InsurerRemarkControl
            remark={entry.insurer_remark}
            updatedByName={entry.insurer_remark_updated_by_name}
            updatedAt={entry.insurer_remark_updated_at}
            isReadOnly={isReadOnly || !onSaveInsurerRemark}
            editing={isEditingRemark}
            onEditingChange={setIsEditingRemark}
            hideEmptyTrigger
            onSave={
              onSaveInsurerRemark
                ? (nextRemark) => onSaveInsurerRemark(entry, nextRemark)
                : async () => {}
            }
          />
        ) : null}
        {isRef && entry.ref_full_quote_hint ? (
          <div className="rounded-md px-2 py-1 text-[10px] leading-snug border bg-amber-50 border-amber-200 text-amber-950 font-medium">
            Full quotation schedule detected — click Convert to Regular Quote below if this is not a Ref screenshot.
          </div>
        ) : null}
        {entry.ranking_explanation || entry.notes ? (
          <div
            className={`rounded-md px-2 py-1.5 text-[10px] leading-snug border ${
              (visibleRanksMap[entry.id] ?? entry.rank ?? 1) === 1
                ? "bg-amber-50/90 border-amber-200 text-amber-950 font-semibold"
                : "bg-neutral-50 border-neutral-200/80 text-[#454545]"
            }`}
            title={entry.ranking_explanation || entry.notes || undefined}
          >
            <div className="whitespace-pre-line break-words">{entry.ranking_explanation || entry.notes}</div>
          </div>
        ) : null}
      </div>

      {/* Track 5: Header Row 3 — Quotation Version Selector */}
      <div className={`px-4 py-1.5 flex items-center justify-between gap-1.5 ${headerBgCls}`}>
        {group.entries.length > 1 ? (
          <div className="flex items-center gap-1 p-0.5 bg-neutral-100 rounded-lg border border-neutral-200">
            {[...group.entries]
              .sort((a, b) => (a.version || 0) - (b.version || 0))
              .map((q, qIdx) => {
                const isThisSelected = q.id === entry.id;
                const displayVer = qIdx + 1;
                const isLatest = qIdx === group.entries.length - 1;
                return (
                  <button
                    key={q.id}
                    type="button"
                    onClick={() => onSelectActiveVersion(groupKey, q.id)}
                    className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all flex items-center gap-1 cursor-pointer shrink-0 ${
                      isThisSelected
                        ? "bg-[#1b1717] text-white shadow-xs"
                        : "text-neutral-600 hover:text-neutral-900 hover:bg-neutral-200/60"
                    }`}
                    title={`v${displayVer} • RM ${formatMoneyWithRounding(
                      roundingMode === "whole"
                        ? (q.whole_total_payable ?? q.total_payable)
                        : roundingMode === "5cent" || roundingMode === "bnm5"
                          ? (q.bnm_5cent_total_payable ?? q.exact_total_payable ?? q.total_payable)
                          : (q.exact_total_payable ?? q.total_payable),
                      roundingMode
                    )}${isLatest ? " (Latest)" : ""}`}
                  >
                    <span>v{displayVer}</span>
                    {isLatest && <span className="text-[9px] opacity-75 font-normal">Latest</span>}
                    {q.is_recommended && (
                      <Star
                        weight="fill"
                        size={10}
                        className={isThisSelected ? "text-amber-300" : "text-amber-500"}
                      />
                    )}
                  </button>
                );
              })}
          </div>
        ) : (
          <span className="text-[10px] font-semibold text-neutral-500 bg-neutral-100 px-2 py-0.5 rounded border border-neutral-200">
            v1 (Latest)
          </span>
        )}
        <span className="text-[10px] text-neutral-400 font-mono">
          {entry.is_manual && !entry.session_id ? "Portal" : "PDF"}
        </span>
      </div>

      {/* Track 6: Header Row 4 — Valuation & Quotation Reference */}
      <div className={`px-4 py-1.5 border-t border-[#e5e5ea]/80 flex items-center justify-between gap-1.5 ${headerBgCls}`}>
        {onPatchEntryField ? (
          <InlineComparisonFieldEditor
            field="agreed_value"
            label="Agreed Value / Valuation"
            currentValue={
              entry.valuation_type === "agreed_value" || entry.agreed_value
                ? "Yes"
                : entry.valuation_type === "not_applicable"
                  ? "Not Applicable"
                  : "No"
            }
            isOverridden={isFieldOverridden("agreed_value") || isFieldOverridden("valuation_type")}
            overrideMeta={getOverrideMeta("agreed_value", "valuation_type")}
            onSave={(patch) => onPatchEntryField(entry, patch)}
          >
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-xs text-[#6e6e73] font-medium">
                {entry.valuation_type === "agreed_value"
                  ? "Agreed Value"
                  : entry.valuation_type === "not_applicable"
                    ? "Not Applicable"
                    : "Market Value"}
              </span>
              <span className="font-mono text-[10px] text-[#8e8e93]">
                {entry.valuation_type === "agreed_value"
                  ? "[A]"
                  : entry.valuation_type === "not_applicable"
                    ? "[N/A]"
                    : "[M]"}
              </span>
            </div>
          </InlineComparisonFieldEditor>
        ) : (
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-xs text-[#6e6e73] font-medium">
              {entry.valuation_type === "agreed_value"
                ? "Agreed Value"
                : entry.valuation_type === "not_applicable"
                  ? "Not Applicable"
                  : "Market Value"}
            </span>
            <span className="font-mono text-[10px] text-[#8e8e93]">
              {entry.valuation_type === "agreed_value"
                ? "[A]"
                : entry.valuation_type === "not_applicable"
                  ? "[N/A]"
                  : "[M]"}
            </span>
          </div>
        )}
        <span
          className="font-mono text-[10px] text-[#6e6e73] truncate max-w-[130px] shrink-0"
          title={entry.source_quotation_no || entry.quotation_ref || undefined}
        >
          Ref: {entry.source_quotation_no || entry.quotation_ref || "—"}
        </span>
      </div>

      {/* Track 7: Header Row 5 — Policy Period */}
      <div className={`px-4 pt-1.5 pb-3 border-t border-b border-[#e5e5ea] flex items-center justify-between text-[11px] ${headerBgCls}`}>
        <span className="text-[#6e6e73] font-medium flex items-center gap-1">
          {isWinner && <Star size={11} weight="fill" className="text-amber-500" />}
          {isWinner ? "Winner Period:" : "Period:"}
        </span>
        <span className={`font-mono ${isWinner ? "font-bold text-neutral-900" : "text-neutral-800 font-medium"}`}>
          {entry.coverage_period_formatted || tenure.coverage_period_formatted}
        </span>
      </div>

      {/* Track 8: Sum Insured */}
      <div
        className={`px-4 pt-3 pb-2 bg-[#fafafa]/60 flex flex-col justify-center ${liveFieldRowCls("sum_insured")}`}
        onMouseEnter={() => onHoverFocus?.(`entry:${entry.id}:sum_insured`)}
        onMouseLeave={() => onHoverFocus?.(null)}
      >
        <span className="text-[11px] uppercase font-bold text-[#6e6e73] flex items-center gap-1 mb-0.5">
          <span>Sum Insured</span>
          {renderReviewFlag("sum_insured", "Sum Insured")}
          {renderLiveFieldMarker("sum_insured")}
        </span>
        <div className="flex items-baseline gap-1.5">
          {onPatchEntryField ? (
            <InlineComparisonFieldEditor
              field="sum_insured"
              label="Sum Insured (RM)"
              currentValue={entry.sum_insured}
              isOverridden={isFieldOverridden("sum_insured")}
              overrideMeta={getOverrideMeta("sum_insured")}
              onSave={(patch) => onPatchEntryField(entry, patch)}
            >
              <p className="font-mono text-base font-bold text-[#1b1717]">
                RM {entry.sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}
              </p>
            </InlineComparisonFieldEditor>
          ) : (
            <p className="font-mono text-base font-bold text-[#1b1717]">
              RM {entry.sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}
            </p>
          )}
          <span className="text-xs text-[#6e6e73]">
            {entry.valuation_type === "agreed_value"
              ? "[A]"
              : entry.valuation_type === "not_applicable"
                ? "[N/A]"
                : "[M]"}
          </span>
        </div>
      </div>

      {/* Track 9: Motor Premium */}
      <div
        className={`px-4 py-2 bg-[#fafafa]/60 flex flex-col justify-center ${liveFieldRowCls("motor_premium")}`}
        onMouseEnter={() => onHoverFocus?.(`entry:${entry.id}:motor_premium`)}
        onMouseLeave={() => onHoverFocus?.(null)}
      >
        <span className="text-[11px] uppercase font-bold text-[#6e6e73] flex items-center gap-1 mb-0.5">
          <span>Motor Premium</span>
          {renderReviewFlag("motor_premium", "Motor Premium")}
          {renderLiveFieldMarker("motor_premium")}
        </span>
        {(() => {
          const hasMotorDisc =
            entry.net_motor_premium != null &&
            entry.net_motor_premium < (entry.exact_motor_premium ?? entry.motor_premium) &&
            (entry.effective_discount ?? 0) > 0;
          const grossDisplay = formatMoneyWithRounding(
            roundingMode === "whole"
              ? (entry.whole_motor_premium ?? entry.exact_motor_premium ?? entry.motor_premium)
              : roundingMode === "5cent" || roundingMode === "bnm5"
                ? (entry.bnm_5cent_motor_premium ?? entry.exact_motor_premium ?? entry.motor_premium)
                : (entry.exact_motor_premium ?? entry.motor_premium),
            roundingMode
          );
          const netDisplay = formatMoneyWithRounding(
            roundingMode === "whole"
              ? (entry.whole_net_motor_premium ?? entry.net_motor_premium ?? entry.motor_premium)
              : roundingMode === "5cent" || roundingMode === "bnm5"
                ? (entry.bnm_5cent_net_motor_premium ?? entry.net_motor_premium ?? entry.motor_premium)
                : (entry.net_motor_premium ?? entry.motor_premium),
            roundingMode
          );
          const pctVal = Number(entry.motor_discount_pct ?? tenure.motor_discount_pct ?? 0);
          const pctLabel = pctVal > 0 ? `-${pctVal % 1 === 0 ? pctVal.toFixed(0) : pctVal}%` : "";
          const motorEl = hasMotorDisc ? (
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="font-mono text-xs text-neutral-400 line-through">
                RM {grossDisplay}
              </span>
              {pctLabel && (
                <span
                  title={
                    Number(entry.motor_discount_amount ?? entry.effective_discount ?? 0) > 0
                      ? `${pctVal % 1 === 0 ? pctVal.toFixed(0) : pctVal}% Motor Discount: -RM ${Number(entry.motor_discount_amount ?? entry.effective_discount ?? 0).toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                      : undefined
                  }
                  className="cursor-help bg-emerald-50 text-emerald-800 text-[10px] font-bold px-1 py-0.5 rounded border border-emerald-300"
                >
                  {pctLabel}
                </span>
              )}
              <span
                className="font-mono text-sm font-bold text-emerald-700"
                title={
                  entry.net_motor_premium != null
                    ? `Discounted Motor Insurance: RM ${entry.net_motor_premium.toFixed(2)}`
                    : undefined
                }
              >
                RM {netDisplay}
              </span>
            </div>
          ) : (
            <p
              className="font-mono text-sm font-bold text-[#1b1717]"
              title={
                entry.exact_motor_premium
                  ? `Exact cents: RM ${entry.exact_motor_premium.toFixed(2)}`
                  : undefined
              }
            >
              RM {grossDisplay}
            </p>
          );
          return onPatchEntryField ? (
            <InlineComparisonFieldEditor
              field="motor_premium"
              label="Motor Premium (RM)"
              currentValue={entry.exact_motor_premium ?? entry.motor_premium}
              isOverridden={isFieldOverridden("motor_premium")}
              overrideMeta={getOverrideMeta("motor_premium", "discount")}
              onSave={(patch) => onPatchEntryField(entry, patch)}
            >
              {motorEl}
            </InlineComparisonFieldEditor>
          ) : (
            motorEl
          );
        })()}
      </div>

      {/* Track 10: Total Payable Box */}
      <div className="px-4 pt-2 pb-3.5 bg-[#fafafa]/60 border-b border-[#e5e5ea] flex flex-col">
        <div
          className={`rounded-xl p-3.5 border transition-colors min-h-[92px] flex-1 flex flex-col justify-between ${
            isWinner
              ? "border-[#1b1717] ring-1 ring-[#1b1717] bg-[#f5f5f7]"
              : "border-[#e5e5ea] bg-[#f5f5f7]/80"
          }`}
        >
          <span className="text-[11px] uppercase font-bold text-[#454545] block">
            Total Payable
          </span>
          {(entry.effective_discount ?? tenure.quotation_discount ?? 0) > 0 ? (
            <div>
              <div className="flex items-center gap-1.5 mb-0.5">
                <span className="text-xs text-neutral-400 line-through font-mono">
                  RM {formatMoneyWithRounding(
                    roundingMode === "whole"
                      ? (entry.whole_total_payable ?? entry.exact_total_payable ?? entry.total_payable)
                      : roundingMode === "5cent" || roundingMode === "bnm5"
                        ? (entry.bnm_5cent_total_payable ?? entry.exact_total_payable ?? entry.total_payable)
                        : (entry.exact_total_payable ?? entry.total_payable),
                    roundingMode
                  )}
                </span>
                <span className="bg-emerald-50 text-emerald-800 text-[10px] font-bold px-1.5 py-0.5 rounded border border-emerald-300">
                  {(entry.motor_discount_pct ?? tenure.motor_discount_pct ?? 0) > 0
                    ? `-${Number(entry.motor_discount_pct ?? tenure.motor_discount_pct)}% (-RM ${(entry.effective_discount ?? tenure.quotation_discount ?? 0).toFixed(2)})`
                    : `- RM ${(entry.effective_discount ?? tenure.quotation_discount ?? 0).toFixed(2)}`}
                </span>
              </div>
              <p
                className="font-mono text-lg font-black text-emerald-700"
                title={
                  entry.net_total_payable
                    ? `Exact cents: RM ${entry.net_total_payable.toFixed(2)}`
                    : undefined
                }
              >
                RM {formatMoneyWithRounding(
                  roundingMode === "whole"
                    ? (entry.whole_net_total_payable ?? entry.net_total_payable ?? Math.max(0, (entry.whole_total_payable ?? entry.total_payable) - (entry.effective_discount ?? tenure.quotation_discount ?? 0)))
                    : roundingMode === "5cent" || roundingMode === "bnm5"
                      ? (entry.bnm_5cent_net_total_payable ?? entry.net_total_payable ?? Math.max(0, (entry.bnm_5cent_total_payable ?? entry.total_payable) - (entry.effective_discount ?? tenure.quotation_discount ?? 0)))
                      : (entry.net_total_payable ?? Math.max(0, (entry.exact_total_payable ?? entry.total_payable) - (entry.effective_discount ?? tenure.quotation_discount ?? 0))),
                  roundingMode
                )}
              </p>
            </div>
          ) : (
            <p
              className="font-mono text-lg font-black text-[#1b1717]"
              title={
                entry.exact_total_payable
                  ? `Exact cents: RM ${entry.exact_total_payable.toFixed(2)}`
                  : undefined
              }
            >
              RM {formatMoneyWithRounding(
                roundingMode === "whole"
                  ? (entry.whole_total_payable ?? entry.exact_total_payable ?? entry.total_payable)
                  : roundingMode === "5cent" || roundingMode === "bnm5"
                    ? (entry.bnm_5cent_total_payable ?? entry.exact_total_payable ?? entry.total_payable)
                    : (entry.exact_total_payable ?? entry.total_payable),
                roundingMode
              )}
            </p>
          )}
          <span className="text-[11px] text-[#6e6e73] font-medium block">
            {tenure.include_road_tax === false && tenure.include_runner_fee === false
              ? "(Excl. Roadtax & Runner fee)"
              : tenure.include_road_tax === false
                ? `(Incl. RM ${tenure.runner_fee.toFixed(2)} Runner fee only)`
                : tenure.include_runner_fee === false
                  ? `(Incl. RM ${tenure.road_tax.toFixed(2)} Roadtax only)`
                  : `(Incl. RM ${tenure.fixed_costs_total.toFixed(2)} Roadtax & Runner fee)`}
          </span>
        </div>
      </div>

      {/* Track 11: Towing Limit */}
      <div
        className={`px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between ${liveFieldRowCls("towing_limit")}`}
        onMouseEnter={() => onHoverFocus?.(`entry:${entry.id}:towing_limit`)}
        onMouseLeave={() => onHoverFocus?.(null)}
      >
        <span className="text-[#6e6e73] flex items-center gap-1">
          <span>Towing:</span>
          {renderReviewFlag("towing_limit", "Towing Limit")}
          {renderLiveFieldMarker("towing_limit")}
        </span>
        {(() => {
          const rawTowVal = (entry.towing_limit || entry.towing_km || "").trim();
          const effectiveTowVal = !rawTowVal || rawTowVal === "-" || rawTowVal === "—" ? "Not Included" : rawTowVal;
          const formattedTow = formatBenefitCoverage(
            effectiveTowVal,
            undefined,
            isFieldOverridden("towing_limit") ? undefined : entry.company_name
          );
          const isTowExcluded = formattedTow === "Not Included";
          const towTextCls = isTowExcluded ? "font-medium text-[#6e6e73]" : "font-bold text-[#1b1717]";
          return onPatchEntryField ? (
            <InlineComparisonFieldEditor
              field="towing_limit"
              label="Towing Limit"
              currentValue={effectiveTowVal}
              isOverridden={isFieldOverridden("towing_limit")}
              overrideMeta={getOverrideMeta("towing_limit", "towing_km")}
              onSave={(patch) => onPatchEntryField(entry, patch)}
            >
              <span className={towTextCls}>{formattedTow}</span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className={towTextCls}>{formattedTow}</span>
          );
        })()}
      </div>

      {/* Track 12: Agreed Value */}
      <div
        className={`px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between ${liveFieldRowCls("agreed_value") || liveFieldRowCls("valuation_type")}`}
        onMouseEnter={() => onHoverFocus?.(`entry:${entry.id}:agreed_value`)}
        onMouseLeave={() => onHoverFocus?.(null)}
      >
        <span className="text-[#6e6e73] flex items-center gap-1">
          <span>Agreed Value:</span>
          {renderLiveFieldMarker("agreed_value") || renderLiveFieldMarker("valuation_type")}
        </span>
        {onPatchEntryField ? (
          <InlineComparisonFieldEditor
            field="agreed_value"
            label="Agreed Value / Valuation"
            currentValue={
              entry.valuation_type === "agreed_value" || entry.agreed_value
                ? "Yes"
                : entry.valuation_type === "not_applicable"
                  ? "Not Applicable"
                  : "No"
            }
            isOverridden={isFieldOverridden("agreed_value") || isFieldOverridden("valuation_type")}
            overrideMeta={getOverrideMeta("agreed_value", "valuation_type")}
            onSave={(patch) => onPatchEntryField(entry, patch)}
          >
            <span
              className={`font-bold ${
                entry.valuation_type === "agreed_value" || entry.agreed_value
                  ? "text-emerald-700"
                  : entry.valuation_type === "not_applicable"
                    ? "text-slate-500"
                    : "text-[#6e6e73]"
              }`}
            >
              {entry.valuation_type === "agreed_value" || entry.agreed_value
                ? "Yes"
                : entry.valuation_type === "not_applicable"
                  ? "Not Applicable"
                  : "No"}
            </span>
          </InlineComparisonFieldEditor>
        ) : (
          <span className={`font-bold ${entry.agreed_value ? "text-emerald-700" : "text-[#6e6e73]"}`}>
            {entry.agreed_value ? "Yes" : "No"}
          </span>
        )}
      </div>

      {/* Track 13: Betterment Waiver */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <div className="flex items-center gap-1 text-[#6e6e73]">
          <span>Betterment Waiver:</span>
          {renderReviewFlag("waiver_betterment", "Betterment Waiver")}
        </div>
        {(() => {
          const rawBet = entry.betterment_display || (entry.waiver_betterment ? "Yes" : "No");
          const betLow = rawBet.trim().toLowerCase();
          const isNA = betLow === "not applicable" || betLow === "n/a";
          const isWaived = !isNA && (Boolean(entry.waiver_betterment) || betLow.startsWith("yes"));
          const betDisplay = isNA ? "Not Applicable" : isWaived ? "Yes" : "No";
          const colorCls = isWaived
            ? "text-emerald-700"
            : isNA
              ? "text-[#6e6e73]"
              : "text-amber-700";
          const wobTitle =
            "Yes: Covered / exempt (<5 yrs or QBE <=10 yrs or peril added); No: Not covered on vehicle 5-10 yrs; Not Applicable: Motorcycle, Lorry, 10+ yrs, or TPO/TPFT";
          return onPatchEntryField ? (
            <InlineComparisonFieldEditor
              field="waiver_betterment"
              label="Betterment Waiver"
              currentValue={betDisplay}
              isOverridden={isFieldOverridden("waiver_betterment") || isFieldOverridden("betterment_rate")}
              overrideMeta={getOverrideMeta("waiver_betterment", "betterment_rate", "betterment_display")}
              companyName={entry.company_name}
              manufactureYear={tenure.manufacture_year}
              waiverBetterment={entry.waiver_betterment}
              bettermentRate={entry.betterment_rate}
              isBettermentAuto={entry.betterment_is_auto}
              onSave={(patch) => onPatchEntryField(entry, patch)}
            >
              <span className={`font-bold ${colorCls}`} title={wobTitle}>
                {betDisplay}
              </span>
            </InlineComparisonFieldEditor>
          ) : (
            <span className={`font-bold cursor-help ${colorCls}`} title={wobTitle}>
              {betDisplay}
            </span>
          );
        })()}
      </div>

      {/* Track 14: Excess */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <span className="text-[#6e6e73] flex items-center gap-1">
          <span>Excess:</span>
          {renderReviewFlag("excess", "Excess")}
        </span>
        {onPatchEntryField ? (
          <InlineComparisonFieldEditor
            field="excess"
            label="Excess (RM)"
            currentValue={entry.excess}
            isOverridden={isFieldOverridden("excess")}
            overrideMeta={getOverrideMeta("excess")}
            onSave={(patch) => onPatchEntryField(entry, patch)}
          >
            <span className="font-mono font-bold text-[#1b1717]">RM {entry.excess.toFixed(2)}</span>
          </InlineComparisonFieldEditor>
        ) : (
          <span className="font-mono font-bold text-[#1b1717]">
            RM {entry.excess.toFixed(2)}
          </span>
        )}
      </div>

      {/* Track 15: Rate */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <span className="text-[#6e6e73]">Rate:</span>
        <span
          className="font-mono font-bold text-[#1b1717] cursor-help"
          title={`${entry.basic_figure_name || (entry.is_takaful ? "Basic Contribution" : "Basic Premium")} (RM ${(entry.basic_figure_amount || 0).toFixed(2)}) ÷ Sum Insured (RM ${entry.sum_insured.toFixed(2)}) = ${
            entry.sum_insured > 0 && entry.basic_figure_amount != null
              ? (entry.basic_figure_amount / entry.sum_insured).toFixed(6)
              : entry.rate_factor_formatted || "—"
          }`}
        >
          {entry.sum_insured > 0 && entry.basic_figure_amount != null
            ? (entry.basic_figure_amount / entry.sum_insured).toFixed(6)
            : entry.rate_factor_formatted || "—"}
        </span>
      </div>

      {/* Track 16: Windscreen */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <span className="text-[#6e6e73] flex items-center gap-1">
          <span>Windscreen:</span>
          {renderReviewFlag("windscreen_sum_insured", "Windscreen")}
        </span>
        <div className="text-right">
          <div className="inline-flex items-center justify-end gap-1.5">
            {onPatchEntryField ? (
              <InlineComparisonFieldEditor
                field="windscreen_sum_insured"
                label="Windscreen (RM)"
                currentValue={entry.windscreen_sum_insured ?? ""}
                isOverridden={isFieldOverridden("windscreen_sum_insured")}
                overrideMeta={getOverrideMeta("windscreen_sum_insured")}
                windscreenLookupContext={{
                  tenure_id: tenure.id,
                  session_id: entry.session_id,
                  brand: tenure.car_brand,
                  model: tenure.vehicle_model,
                  manufacture_year: tenure.manufacture_year,
                  vehicle_type: tenure.vehicle_type,
                }}
                onSave={(patch) => onPatchEntryField(entry, patch)}
              >
                <span className="font-mono font-bold text-[#1b1717]">
                  {entry.windscreen_sum_insured
                    ? `RM ${entry.windscreen_sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                    : entry.windscreen_source === "auto_calc" && entry.windscreen_auto_calc_amount
                      ? `RM ${entry.windscreen_auto_calc_amount.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                      : "Not Included"}
                </span>
              </InlineComparisonFieldEditor>
            ) : (
              <span className="font-mono font-bold text-[#1b1717]">
                {entry.windscreen_sum_insured
                  ? `RM ${entry.windscreen_sum_insured.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                  : entry.windscreen_source === "auto_calc" && entry.windscreen_auto_calc_amount
                    ? `RM ${entry.windscreen_auto_calc_amount.toLocaleString("en-MY", { minimumFractionDigits: 2 })}`
                    : "Not Included"}
              </span>
            )}
            {entry.windscreen_sum_insured && entry.windscreen_source === "detected" && !isFieldOverridden("windscreen_sum_insured") ? (
              <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800 ring-1 ring-amber-400/50 shrink-0">
                Detected
              </span>
            ) : !entry.windscreen_sum_insured && entry.windscreen_source === "auto_calc" && entry.windscreen_auto_calc_amount ? (
              <span
                className="rounded bg-sky-50 border border-sky-200 px-1.5 py-0.5 text-[10px] font-semibold text-sky-700 shrink-0 cursor-help"
                title={`Windscreen covered on quote without printed sum — auto-calculated from Windscreen2U (${entry.windscreen_auto_calc_label || "matched model"}; est. 15% add-on RM ${(entry.windscreen_auto_calc_premium ?? entry.windscreen_auto_calc_amount * 0.15).toLocaleString("en-MY", { minimumFractionDigits: 2 })})`}
              >
                (auto calc.)
              </span>
            ) : null}
          </div>
          {entry.windscreen_sum_insured && tenure.windscreen_target ? (
            <span
              className={`block text-[10px] font-bold ${
                entry.windscreen_sum_insured >= tenure.windscreen_target
                  ? "text-emerald-700"
                  : "text-amber-600"
              }`}
            >
              {entry.windscreen_sum_insured >= tenure.windscreen_target ? "✓ Target Met" : "Below Target"}
            </span>
          ) : null}
        </div>
      </div>

      {/* Track 17: Special Perils */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <span className="text-[#6e6e73] flex items-center gap-1">
          <span>Special Perils:</span>
          {renderReviewFlag("special_perils", "Special Perils")}
        </span>
        {onPatchEntryField ? (
          <InlineComparisonFieldEditor
            field="special_perils"
            label="Special Perils"
            currentValue={entry.special_perils || "Not Included"}
            isOverridden={isFieldOverridden("special_perils")}
            overrideMeta={getOverrideMeta("special_perils")}
            onSave={(patch) => onPatchEntryField(entry, patch)}
          >
            <span className={`font-bold ${isSpecialPerilsIncluded ? "text-emerald-700" : "text-[#6e6e73]"}`}>
              {isSpecialPerilsIncluded ? formatBenefitCoverage(entry.special_perils, "RM") : "Not Included"}
            </span>
          </InlineComparisonFieldEditor>
        ) : (
          <span className={`font-bold ${isSpecialPerilsIncluded ? "text-emerald-700" : "text-[#6e6e73]"}`}>
            {isSpecialPerilsIncluded ? formatBenefitCoverage(entry.special_perils, "RM") : "Not Included"}
          </span>
        )}
      </div>

      {/* Track 18: LLP */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <span className="text-[#6e6e73]">LLP:</span>
        {onPatchEntryField ? (
          <InlineComparisonFieldEditor
            field="llp"
            label="LLP"
            currentValue={entry.llp || "Not Included"}
            isOverridden={isFieldOverridden("llp")}
            overrideMeta={getOverrideMeta("llp")}
            onSave={(patch) => onPatchEntryField(entry, patch)}
          >
            <span className={`font-bold ${isLlpLlopIncluded(entry.llp) ? "text-[#1b1717]" : "text-[#6e6e73]"}`}>
              {formatLlpLlop(entry.llp)}
            </span>
          </InlineComparisonFieldEditor>
        ) : (
          <span className={`font-bold ${isLlpLlopIncluded(entry.llp) ? "text-[#1b1717]" : "text-[#6e6e73]"}`}>
            {formatLlpLlop(entry.llp)}
          </span>
        )}
      </div>

      {/* Track 19: LLOP */}
      <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
        <span className="text-[#6e6e73]">LLOP:</span>
        {onPatchEntryField ? (
          <InlineComparisonFieldEditor
            field="llop"
            label="LLOP"
            currentValue={entry.llop || "Not Included"}
            isOverridden={isFieldOverridden("llop")}
            overrideMeta={getOverrideMeta("llop")}
            onSave={(patch) => onPatchEntryField(entry, patch)}
          >
            <span className={`font-bold ${isLlpLlopIncluded(entry.llop) ? "text-[#1b1717]" : "text-[#6e6e73]"}`}>
              {formatLlpLlop(entry.llop)}
            </span>
          </InlineComparisonFieldEditor>
        ) : (
          <span className={`font-bold ${isLlpLlopIncluded(entry.llop) ? "text-[#1b1717]" : "text-[#6e6e73]"}`}>
            {formatLlpLlop(entry.llop)}
          </span>
        )}
      </div>

      {/* Optional Track: Bundle / PA Plan */}
      {showBundleRow && (
        <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between gap-2">
          <span className="text-[#6e6e73] flex items-center gap-1">
            <span>Bundle / PA Plan:</span>
            {renderReviewFlag("selected_bundle", "Bundle / PA Plan")}
          </span>
          {(() => {
            const bundles = companyCatalog?.bundles || [];
            const sb = entry.selected_bundle;
            const bundleDisplay = sb
              ? sb.tier_label && sb.tier_label.toLowerCase() !== "default"
                ? `${sb.bundle_name} · ${sb.tier_label}`
                : sb.bundle_name
              : bundles.length > 0
                ? "Not Included"
                : "—";
            if (onPatchEntryField && bundles.length > 0) {
              return (
                <InlineComparisonFieldEditor
                  field="selected_bundle"
                  label="Bundle / PA Plan"
                  currentValue={bundleDisplay}
                  isOverridden={isFieldOverridden("selected_bundle")}
                  overrideMeta={getOverrideMeta("selected_bundle")}
                  companyBundles={bundles}
                  selectedBundle={sb}
                  onSave={(patch) => onPatchEntryField(entry, patch)}
                >
                  <span className={`font-bold text-right ${sb ? "text-emerald-700" : "text-[#6e6e73]"}`}>
                    {bundleDisplay}
                  </span>
                </InlineComparisonFieldEditor>
              );
            }
            return (
              <span className={`font-bold text-right ${sb ? "text-emerald-700" : "text-[#6e6e73]"}`}>
                {bundleDisplay}
              </span>
            );
          })()}
        </div>
      )}

      {/* Optional Tracks: Conditional Dynamic Extra Add-ons */}
      {activeDynamicAddons.map((addon) => {
        const val = (entry.extra_addons && entry.extra_addons[addon.key]) || "No";
        const isYes = val === "Yes";
        const isOffered =
          !companyCatalog?.has_published_catalog ||
          Boolean(addon.is_custom) ||
          companyCatalog.offered_keys.includes(addon.key) ||
          isYes;
        const displayLabel = !isOffered ? "Not Offered" : isYes ? "Included" : "Not Included";
        return (
          <div key={addon.key} className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between gap-2">
            <span className="text-[#6e6e73] truncate">{addon.label}:</span>
            {onPatchEntryField && isOffered ? (
              <InlineComparisonFieldEditor
                field={`extra_addon:${addon.key}`}
                label={addon.label}
                currentValue={val}
                isOverridden={isFieldOverridden("extra_addons")}
                overrideMeta={getOverrideMeta(`extra_addon:${addon.key}`, "extra_addons")}
                onSave={(patch) => onPatchEntryField(entry, patch)}
              >
                <span className={`font-bold ${isYes ? "text-emerald-700" : "text-[#6e6e73]"}`}>
                  {displayLabel}
                </span>
              </InlineComparisonFieldEditor>
            ) : (
              <span
                className={`font-bold ${
                  !isOffered ? "text-[#8e8e93]" : isYes ? "text-emerald-700" : "text-[#6e6e73]"
                }`}
              >
                {displayLabel}
              </span>
            )}
          </div>
        );
      })}

      {/* Optional Track: Extra Add-ons Control */}
      {onPatchEntryField && (
        <div className="px-4 py-2 border-b border-[#e5e5ea] text-xs flex items-center justify-between">
          <span className="text-[10px] text-[#6e6e73] font-semibold flex items-center gap-1">
            <span>Extra Add-ons:</span>
            {renderReviewFlag("extra_addons", "Extra Add-ons")}
          </span>
          <DynamicAddonsControl
            currentExtraAddons={entry.extra_addons}
            catalog={dynamicAddonCatalog}
            pinnedKeys={tenureAddonConfig?.pinned_keys || []}
            offeredKeys={companyCatalog?.has_published_catalog ? companyCatalog.offered_keys : null}
            onSetAddon={(key, val) => onPatchEntryField(entry, { extra_addons: { [key]: val } })}
            onPinToggle={
              onUpdateAddonConfig
                ? (key, pin) => onUpdateAddonConfig(pin ? { pin_key: key } : { unpin_key: key })
                : undefined
            }
            onAddCustomAddon={
              onUpdateAddonConfig
                ? (addonLabel) =>
                    onUpdateAddonConfig({
                      add_custom_addon: { label: addonLabel, apply_to_entry_id: entry.id },
                    })
                : undefined
            }
            showBundleRow={showBundleRow}
            hasBundles={hasAnyBundles}
            onToggleBundleRow={
              onUpdateAddonConfig
                ? (show) => onUpdateAddonConfig({ show_bundle_row: show })
                : undefined
            }
          />
        </div>
      )}

      {/* Track 20: Notes / Endorsements */}
      <div className="px-4 py-3 text-xs">
        <div className="flex items-center justify-between mb-0.5">
          <span className="text-[10px] text-[#6e6e73] font-semibold">Notes:</span>
          {onPatchEntryField && (
            <InlineComparisonFieldEditor
              field="notes"
              label="Card Notes"
              currentValue={entry.notes || ""}
              isOverridden={isFieldOverridden("notes")}
              overrideMeta={getOverrideMeta("notes")}
              onSave={(patch) => onPatchEntryField(entry, patch)}
            >
              <span className="text-[10px] font-semibold text-[#6e6e73] hover:text-[#1b1717]">
                {entry.notes ? "Edit" : "+ Add note"}
              </span>
            </InlineComparisonFieldEditor>
          )}
        </div>
        {entry.notes ? (
          <p
            className="text-[11px] text-[#454545] bg-[#f5f5f7] p-2 rounded border border-[#e5e5ea] leading-tight whitespace-pre-line break-words"
            title={entry.notes}
          >
            {entry.notes}
          </p>
        ) : null}
      </div>

      {/* Track 21: Column Bottom Action Footer */}
      <div className="p-3.5 border-t border-[#e5e5ea] bg-[#f5f5f7]/70 space-y-2 no-print print:hidden flex flex-col justify-end">
        {/* Source PDF Viewing Option */}
        {entry.session_id ? (
          <Button
            type="button"
            variant={isViewingPdf ? "primary" : "secondary"}
            size="sm"
            onClick={() =>
              onViewPdf({
                sessionId: entry.session_id!,
                companyName: entry.company_name,
                uploadedFileId: entry.uploaded_file_id ?? null,
              })
            }
            icon={<FilePdf size={15} weight="bold" className={isViewingPdf ? "text-amber-300" : "text-[#ed1c24]"} />}
            className={`w-full text-xs ${isViewingPdf ? "bg-[#1b1717] hover:bg-black text-white border-[#1b1717]" : ""}`}
            title="View uploaded underwriter quotation PDF to verify values"
          >
            <span>{isViewingPdf ? "Viewing PDF ★" : "View Source PDF"}</span>
          </Button>
        ) : null}

        {/* Winner Selection Button */}
        <Button
          variant={isWinner ? "primary" : "secondary"}
          size="sm"
          disabled={isReadOnly}
          className={`w-full text-xs group ${isWinner
              ? "bg-[#1b1717] hover:bg-black text-white"
              : "bg-white hover:border-[#1b1717] text-[#1b1717]"
            }`}
          loading={selectingWinnerId === entry.id}
          icon={<Star weight={isWinner ? "fill" : "bold"} size={14} className={isWinner ? "text-amber-400" : ""} />}
          onClick={() => onSelectWinner(entry.id)}
          title={isReadOnly ? "Read-only mode" : isWinner ? "Click to deselect / unpick this underwriter" : "Pick as recommended winner"}
        >
          {isWinner ? (
            <>
              <span className="inline group-hover:hidden">Selected Winner ★</span>
              <span className="hidden group-hover:inline text-rose-300">Click to Deselect ✕</span>
            </>
          ) : (
            "Pick as Winner"
          )}
        </Button>

        {/* Direct Quotation Workspace Action */}
        {entry.session_id ? (
          <Link
            href={`/sessions/${entry.session_id}/review` as Route}
            target="_blank"
            rel="noopener noreferrer"
            onClick={(e) => {
              if (onOpenWorkspace) {
                e.preventDefault();
                onOpenWorkspace(`/sessions/${entry.session_id}/review`, true);
              }
            }}
            className={`flex items-center justify-center gap-1.5 w-full min-h-[32px] py-1.5 px-3 rounded-[var(--rl-radius-sm)] text-xs font-semibold transition-colors ${isWinner
                ? "text-[#ed1c24] bg-rose-50 hover:bg-rose-100 border border-rose-200"
                : "text-[#1b1717] bg-white hover:bg-neutral-100 border border-[#e5e5ea]"
              }`}
            title="Open quotation in the unified Quotation Workspace to review benefits, edit draft fields, and preview/generate customer PDF"
          >
            <FilePdf size={14} weight="bold" className={isWinner ? "text-[#ed1c24]" : "text-[#454545]"} />
            <span>{isWinner ? "Open Winner in Quotation Workspace →" : "Edit in Quotation Workspace →"}</span>
          </Link>
        ) : null}

        {/* Edit Quote Details Button */}
        {!isReadOnly && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => onEditEntry(entry)}
            icon={<PencilSimple size={13} weight="bold" />}
            className="w-full text-xs"
            title="Edit underwriter quotation details, sums insured, motor premium, excess, and perils"
          >
            <span>Edit Quote Details</span>
          </Button>
        )}

        {/* Promote to Official Issued Cover Note */}
        {!isReadOnly && entry.session_id && !isRef && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={promotingEntryId === entry.id}
            onClick={() => onPromoteToCovernote(entry)}
            icon={<CheckCircle size={14} weight="bold" className="text-emerald-700" />}
            className="w-full text-xs bg-emerald-50 hover:bg-emerald-100 text-emerald-900 border-emerald-300"
            title="Promote this underwriter quote to official issued Cover Note"
          >
            <span>{promotingEntryId === entry.id ? "Promoting..." : "Mark as Issued Cover Note"}</span>
          </Button>
        )}

        {!isReadOnly && (
          <div className="flex items-center justify-between gap-2 px-1 pt-1 border-t border-neutral-100 mt-1 flex-wrap">
          {entry.session_id && isRef && onConvertFromRef && (
            <button
              type="button"
              disabled={movingToRefSessionId === entry.session_id}
              onClick={() => void onConvertFromRef(entry.session_id!)}
              className="text-[11px] font-semibold text-emerald-800 hover:text-emerald-950 hover:underline cursor-pointer disabled:opacity-50"
              title="Convert this Ref quotation into a regular comparison quotation column"
            >
              {movingToRefSessionId === entry.session_id ? "Converting..." : "Convert to Regular Quote"}
            </button>
          )}
          {entry.session_id && !isRef && onMoveToRef && (
            <button
              type="button"
              disabled={movingToRefSessionId === entry.session_id}
              onClick={() => void onMoveToRef(entry.session_id!)}
              className="text-[11px] font-semibold text-amber-800 hover:text-amber-950 hover:underline cursor-pointer disabled:opacity-50"
              title="Move this quotation to the Referred Cases (Ref) group"
            >
              {movingToRefSessionId === entry.session_id ? "Moving..." : "Move to Ref"}
            </button>
          )}
          {group.entries.length > 1 ? (
            <>
              <button
                type="button"
                onClick={() => onDeleteEntry(entry.id, false)}
                className="text-[11px] font-medium text-neutral-500 hover:text-[#ed1c24] flex items-center gap-1 cursor-pointer"
                title={`Delete only version v${entry.version || 1}`}
              >
                <Trash size={12} />
                Delete v{entry.version || 1}
              </button>
              <button
                type="button"
                onClick={() => onDeleteEntry(entry.id, true)}
                className="text-[11px] font-bold text-[#ed1c24] hover:text-[#c4171e] flex items-center gap-1 cursor-pointer"
                title="Delete this entire underwriter column and all its versions"
              >
                <Trash size={12} weight="bold" />
                Delete Underwriter
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => onDeleteEntry(entry.id, true)}
              className="text-xs font-medium text-[#ed1c24] hover:text-[#c4171e] flex items-center gap-1 cursor-pointer ml-auto"
              title="Delete this underwriter comparison column"
            >
              <Trash size={13} />
              Delete Column
            </button>
          )}
        </div>
        )}
      </div>
    </div>
  );
}
