"use client";

import React from "react";
import { PushPin } from "@phosphor-icons/react";
import { getVehicleDisplayName } from "@/lib/vehicle-utils";
import type {
  LedgerDensity,
  PendingRecommendedSiEdit,
  QuoteInsurerOption,
  QuoteStaffOption,
  VehicleGroup,
  TenureRow,
} from "./types";
import { STAGE_CONFIGS } from "./types";
import { TenureStageSelector } from "./TenureStageSelector";
import { resolveLedgerColumns, stickyVehicleOffset } from "./ledger-columns";
import { VehicleCustomerCell } from "./row-cells/VehicleCustomerCell";
import { CoveragePeriodCell } from "./row-cells/CoveragePeriodCell";
import { PolicyAnalysisCells } from "./row-cells/PolicyAnalysisCells";
import { SumInsuredCells } from "./row-cells/SumInsuredCell";
import { QuotesActivityCell } from "./row-cells/QuotesActivityCell";
import { CreatedAtCell, SubagentCell } from "./row-cells/PicCell";
import { ToQuoteCell } from "./row-cells/ToQuoteCell";
import { RowActionsCell } from "./row-cells/RowActionsCell";

export interface TenureRowProps {
  group: VehicleGroup;
  rowIndex?: number;
  selectedTenureIds: string[];
  onToggleSelectGroup: (ids: string[], isSelected: boolean) => void;
  isPinned?: boolean;
  onTogglePin?: (tenure: TenureRow) => void;
  highlightedTenureId: string | null;
  highlightedTenureIds?: Set<string>;
  promptedSubagentTenureId?: string | null;
  density?: LedgerDensity;
  hiddenColumns?: string[];
  search?: string;
  onPatchField: (tenureId: string, updates: Partial<TenureRow>) => Promise<void>;
  onOpenCovernoteUpload: (tenure: TenureRow) => void;
  onOpenHitModal: (tenure: TenureRow) => void;
  onOpenRevertHitModal: (tenure: TenureRow) => void;
  onOpenMissModal: (tenure: TenureRow) => void;
  onOpenDrawer: (tenureId: string) => void;
  onOpenEditModal: (tenure: TenureRow) => void;
  onOpenSubagentAssign: (tenure: TenureRow) => void;
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
  quoteStaffOptions?: QuoteStaffOption[];
  quoteInsurerOptions?: QuoteInsurerOption[];
  onUpsertQuoteTask?: (
    tenureId: string,
    companyId: string,
    payload: { assigned_user_id?: string | null; status?: "pending" | "uploaded" | "skipped" }
  ) => Promise<void>;
  onRemoveQuoteTask?: (tenureId: string, companyId: string) => Promise<void>;
  onOpenChangeLog?: (tenure: TenureRow) => void;
  onRequestSaveRecommendedSi?: (edit: PendingRecommendedSiEdit) => void;
}

export function TenureRowComponent({
  group,
  rowIndex = 0,
  selectedTenureIds,
  onToggleSelectGroup,
  isPinned = false,
  onTogglePin,
  highlightedTenureId,
  highlightedTenureIds,
  promptedSubagentTenureId,
  density = "comfortable",
  hiddenColumns = [],
  search = "",
  onPatchField,
  onOpenCovernoteUpload,
  onOpenHitModal,
  onOpenRevertHitModal,
  onOpenMissModal,
  onOpenDrawer,
  onOpenEditModal,
  onOpenSubagentAssign,
  onOpenWorkspace,
  quoteStaffOptions = [],
  quoteInsurerOptions = [],
  onUpsertQuoteTask,
  onRemoveQuoteTask,
  onOpenChangeLog,
  onRequestSaveRecommendedSi,
}: TenureRowProps) {
  const mainTenure = group.mainTenure;
  const layout = resolveLedgerColumns(density, hiddenColumns);
  const vehicleStickyLeft = stickyVehicleOffset(layout.isCompact);

  const stageConf = STAGE_CONFIGS[mainTenure.stage] || {
    label: mainTenure.stage,
    bg: "bg-neutral-50",
    text: "text-neutral-700",
    border: "border-neutral-200",
    badge: "bg-neutral-100 text-neutral-800 border-neutral-200",
  };

  const isOverdue =
    (mainTenure.stage === "Quotations" && mainTenure.days_in_stage > 7) ||
    (mainTenure.stage === "Checked" && mainTenure.days_in_stage > 5) ||
    (mainTenure.stage === "Material to Client" && mainTenure.days_in_stage > 5) ||
    (mainTenure.stage === "Follow Up" && mainTenure.days_in_stage > 5) ||
    (mainTenure.stage === "Client Approved" && mainTenure.days_in_stage > 3);

  const isGroupSelected = group.tenures.some((t) => selectedTenureIds.includes(t.id));
  const displayName = getVehicleDisplayName(group.vehicle_no, group.chassis_no, group.engine_no);
  const isHighlighted =
    highlightedTenureId === mainTenure.id || Boolean(highlightedTenureIds?.has(mainTenure.id));
  const isLost = stageConf.isLost;
  const isAltRow = rowIndex % 2 === 1;
  const stickyBg = isHighlighted
    ? "bg-emerald-50/95"
    : isPinned
      ? "bg-[#fffbeb] group-hover:bg-amber-100/75"
      : isLost
        ? "bg-[#fff7f7]"
        : isAltRow
          ? "bg-[#f8f9fb] group-hover:bg-[#eef1f6]"
          : "bg-white group-hover:bg-[#eef1f6]";

  return (
    <tr
      id={`tenure-row-${mainTenure.id}`}
      className={`transition-colors group ${
        isHighlighted
          ? "bg-emerald-50/90 ring-2 ring-emerald-500/80 ring-inset shadow-md transition-all duration-1000"
          : isPinned
            ? "bg-amber-50/45 hover:bg-amber-100/50"
            : isLost
              ? "bg-rose-50/25 hover:bg-rose-50/45"
              : isAltRow
                ? "bg-[#f8f9fb] hover:bg-[#eef1f6]"
                : "bg-white hover:bg-[#eef1f6]"
      }`}
    >
      {/* 0. Select Checkbox & Pin/Lock (Sticky) */}
      <td
        className={`${layout.widths.select} text-center sticky left-0 z-20 border-r border-[#e1e3ea] ${
          isPinned ? "border-l-[3px] border-l-amber-500" : ""
        } ${stickyBg} ${
          layout.isCompact ? "py-1.5 px-1" : "py-2.5 px-1"
        }`}
      >
        <div className="flex flex-col items-center justify-center gap-1">
          <input
            type="checkbox"
            checked={isGroupSelected}
            onChange={() => {
              const ids = group.tenures.map((t) => t.id);
              onToggleSelectGroup(ids, isGroupSelected);
            }}
            className="w-3.5 h-3.5 rounded border-neutral-300 text-neutral-900 focus:ring-neutral-900 cursor-pointer"
            title={`Select ${displayName}`}
            aria-label={`Select ${displayName}`}
          />
          {onTogglePin && (
            <button
              type="button"
              onClick={() => onTogglePin(mainTenure)}
              aria-pressed={isPinned}
              className={`flex size-5 items-center justify-center rounded transition-colors cursor-pointer ${
                isPinned
                  ? "bg-amber-100 text-amber-800 border border-amber-300 hover:bg-amber-200"
                  : "text-neutral-400 hover:text-amber-700 hover:bg-amber-50"
              }`}
              title={
                isPinned
                  ? `Pinned at top — click to unpin ${displayName}`
                  : `Pin / lock ${displayName} at top so it won't move`
              }
              aria-label={isPinned ? `Unpin ${displayName}` : `Pin ${displayName} to top`}
            >
              <PushPin size={12} weight={isPinned ? "fill" : "regular"} />
            </button>
          )}
        </div>
      </td>

      {/* 1. Customer & Vehicle (Sticky) */}
      <td
        className={`sticky ${vehicleStickyLeft} z-20 border-r border-[#c8cad2] shadow-[4px_0_6px_-2px_rgba(0,0,0,0.06)] ${stickyBg} ${layout.cellPadding} ${layout.widths.vehicle}`}
      >
        <VehicleCustomerCell
          group={group}
          mainTenure={mainTenure}
          isCompact={layout.isCompact}
          search={search}
          onOpenChangeLog={onOpenChangeLog}
        />
      </td>

      {/* 2. Subagent */}
      <td className={`border-r border-[#e1e3ea] ${layout.cellPadding} ${layout.widths.subagent}`}>
        <SubagentCell
          tenure={mainTenure}
          isCompact={layout.isCompact}
          highlighted={promptedSubagentTenureId === mainTenure.id}
          onOpenAssign={onOpenSubagentAssign}
        />
      </td>

      {/* 2b. To Quote */}
      {layout.showToQuote && (
        <td className={`border-r border-[#e1e3ea] ${layout.cellPadding} ${layout.widths.toQuote}`}>
          <ToQuoteCell
            tenure={mainTenure}
            isCompact={layout.isCompact}
            staffOptions={quoteStaffOptions}
            insurerOptions={quoteInsurerOptions}
            onUpsertTask={onUpsertQuoteTask ?? (async () => {})}
            onRemoveTask={onRemoveQuoteTask ?? (async () => {})}
          />
        </td>
      )}

      {/* 3. Policy Period */}
      <td className={`border-r border-[#e1e3ea] ${layout.cellPadding} ${layout.widths.coverage}`}>
        <CoveragePeriodCell tenure={mainTenure} isCompact={layout.isCompact} />
      </td>

      {/* 4. Timeline & Stage */}
      <td className={`border-r border-[#e1e3ea] ${layout.cellPadding} ${layout.widths.stage}`}>
        <TenureStageSelector
          tenure={mainTenure}
          compact={layout.isCompact}
          isOverdue={isOverdue}
          onPatchField={onPatchField}
          onOpenCovernoteUpload={onOpenCovernoteUpload}
          onOpenHitModal={onOpenHitModal}
          onOpenRevertHitModal={onOpenRevertHitModal}
          onOpenMissModal={onOpenMissModal}
          onOpenWorkspace={onOpenWorkspace}
        />
      </td>

      {/* 5. Policy Analysis (Excess | Premium | NCD) */}
      {layout.showPolicyAnalysis && (
        <PolicyAnalysisCells
          analysis={mainTenure.policy_analysis}
          isCompact={layout.isCompact}
          cellPadding={layout.cellPadding}
          subWidth={layout.widths.analysisSub}
        />
      )}

      {/* 5b. Sum Insured (Detected | Recommended) */}
      {layout.showSumInsured && (
        <SumInsuredCells
          tenure={mainTenure}
          isCompact={layout.isCompact}
          cellPadding={layout.cellPadding}
          detectedWidth={layout.widths.sumInsuredDetected}
          recommendedWidth={layout.widths.sumInsuredRecommended}
          search={search}
          quoteInsurerOptions={quoteInsurerOptions}
          onOpenWorkspace={onOpenWorkspace}
          onRequestSaveRecommendedSi={onRequestSaveRecommendedSi}
        />
      )}

      {/* 6. Latest Quote & Workspace */}
      {layout.showQuotes && (
        <td className={`border-r border-[#e1e3ea] ${layout.cellPadding} ${layout.widths.quotes}`}>
          <QuotesActivityCell
            tenure={mainTenure}
            isCompact={layout.isCompact}
            search={search}
            onOpenWorkspace={onOpenWorkspace}
            onOpenChangeLog={onOpenChangeLog}
          />
        </td>
      )}

      {/* 6. Ledger Created */}
      {layout.showCreatedAt && (
        <td className={`border-r border-[#e1e3ea] ${layout.cellPadding} ${layout.widths.createdAt}`}>
          <CreatedAtCell createdAt={mainTenure.created_at} uploadLog={mainTenure.upload_log} />
        </td>
      )}

      {/* 7. Actions (Sticky Right) */}
      <td className={`text-right sticky right-0 z-20 border-l border-[#c8cad2] shadow-[-4px_0_6px_-2px_rgba(0,0,0,0.05)] ${stickyBg} ${layout.cellPadding} ${layout.widths.actions}`}>
        <RowActionsCell
          tenure={mainTenure}
          isCompact={layout.isCompact}
          onOpenDrawer={onOpenDrawer}
          onOpenEditModal={onOpenEditModal}
        />
      </td>
    </tr>
  );
}
