"use client";

import type {
  NonMotorCheckPair,
  NonMotorComparisonSummary,
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorIssueSortMode,
  NonMotorMatrixDisplayMode,
  NonMotorMustCheckRow,
  NonMotorPdfInspectOptions,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSlotKey,
} from "../types";
import { extractDisplayPayload } from "../columns/aligned-tracks";
import { MatrixBlueprintSections } from "./MatrixBlueprintSections";
import { MatrixRow, type MatrixRowCell } from "./MatrixPrimitives";
import { MatrixPropertyAndBenefits } from "./MatrixPropertyAndBenefits";
import {
  getPairSliceForSlot,
  hasAnyMaterialMismatch,
  isRowAnyAttention,
  resolveScalarCellStatus,
} from "./matrix-cell-status";
import { formatMatrixPeriod, formatMatrixPiam, getFieldProvenance, TOP_11_ORDER } from "./matrix-utils";

type CoreRowConfig = { key: string; label: string; mono?: boolean; getVal: (p: NonMotorExtractedPayload | null) => string | null | undefined };

const SCALAR_CONFIGS: Record<string, CoreRowConfig> = {
  policy_period: { key: "policy_period", label: "Policy Period", mono: true, getVal: (p) => formatMatrixPeriod(p?.policy_summary?.period_from, p?.policy_summary?.period_to) },
  gross_premium: { key: "gross_premium", label: "Gross Premium", mono: true, getVal: (p) => p?.premium_breakdown?.gross_premium },
  total_due: { key: "total_due", label: "Total Due", mono: true, getVal: (p) => p?.premium_breakdown?.total_payable || p?.policy_summary?.total_payable },
  location_no: { key: "location_no", label: "Location No.", mono: true, getVal: (p) => p?.policy_summary?.location_no },
  situation_of_risk: { key: "situation_of_risk", label: "Situation of Risk", getVal: (p) => p?.policy_summary?.risk_location },
  construction_class: { key: "construction_class", label: "Construction", getVal: (p) => p?.policy_summary?.construction_class },
  occupied_as: { key: "occupied_as", label: "Occupied As", getVal: (p) => p?.policy_summary?.occupied_as },
  piam_code: { key: "piam_code", label: "PIAM Code", mono: true, getVal: (p) => formatMatrixPiam(p?.policy_summary?.piam_code, p?.policy_summary?.tariff_group) },
  sum_insured_totals: { key: "sum_insured_totals", label: "Sum Insured (Total)", mono: true, getVal: (p) => p?.policy_summary?.total_sum_insured },
};

export function MatrixCoreSection({
  shownSlots,
  baselineSlot,
  gridTemplateColumns,
  displayMode,
  checkPair = "all",
  hasBaselineDoc = true,
  documents,
  summary,
  mustCheckRows,
  propertyItemDiffs,
  perilDiffs,
  issueSortMode,
  focusedLabel,
  scrollTargetKey,
  scrollTargetNonce,
  allCollapsed = false,
  collapseAllNonce = 0,
  locked = false,
  busy = false,
  onInspectPage,
  onPatchRowOverride,
}: {
  shownSlots: NonMotorSlotKey[];
  baselineSlot: NonMotorSlotKey;
  gridTemplateColumns: string;
  displayMode: NonMotorMatrixDisplayMode;
  checkPair?: NonMotorCheckPair;
  hasBaselineDoc?: boolean;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  summary?: NonMotorComparisonSummary;
  mustCheckRows: NonMotorMustCheckRow[];
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  perilDiffs: NonMotorPerilDiffRow[];
  issueSortMode: NonMotorIssueSortMode;
  focusedLabel?: string | null;
  scrollTargetKey?: string | null;
  scrollTargetNonce?: number;
  allCollapsed?: boolean;
  collapseAllNonce?: number;
  locked?: boolean;
  busy?: boolean;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
  onPatchRowOverride?: (payload: {
    row_key: string;
    hidden?: boolean;
    kept?: boolean;
    fixed_values?: Partial<Record<NonMotorSlotKey, string | null>>;
    note?: string | null;
    clear?: boolean;
    save_as_studio_hint?: boolean;
    hint_instruction?: string | null;
    auto_learn?: boolean;
  }) => Promise<boolean>;
}) {
  const payloads = Object.fromEntries(shownSlots.map((s) => [s, extractDisplayPayload(documents[s]).payload])) as Record<NonMotorSlotKey, NonMotorExtractedPayload | null>;
  const basePayload = extractDisplayPayload(documents[baselineSlot]).payload;
  const mcByKey = Object.fromEntries(mustCheckRows.map((r) => [r.key, r])) as Record<string, NonMotorMustCheckRow>;

  const quoteMcByKey = Object.fromEntries(
    (summary?.pair_views?.existing_vs_quote?.must_check_rows || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorMustCheckRow>;
  const policyPairSource =
    checkPair === "quote_vs_policy" && summary?.pair_views?.quote_vs_policy
      ? summary.pair_views.quote_vs_policy
      : summary?.pair_views?.existing_vs_policy;
  const policyMcByKey = Object.fromEntries(
    (policyPairSource?.must_check_rows || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorMustCheckRow>;
  const effDisplayMode: NonMotorMatrixDisplayMode = hasBaselineDoc ? displayMode : "values";

  const scalarKeys = TOP_11_ORDER.filter((k) => k !== "property_insured_items" && k !== "chargeable_perils");

  const builtRows = scalarKeys.map((key) => {
    const cfg = SCALAR_CONFIGS[key];
    const row = mcByKey[key];
    const baseVal = row?.values?.existing_policy ?? cfg.getVal(basePayload) ?? null;

    const cells: MatrixRowCell[] = shownSlots.map((slot) => {
      const slotMc =
        slot === "renewal_quotation"
          ? quoteMcByKey[key]
          : slot === "renewal_policy"
            ? policyMcByKey[key]
            : row;
      const val = slotMc?.values?.[slot] ?? row?.values?.[slot] ?? cfg.getVal(payloads[slot]) ?? null;
      const prov = getFieldProvenance(payloads[slot], key);
      const cont = key === "policy_period" ? (slotMc?.period_continuity_by_slot?.[slot] || row?.period_continuity_by_slot?.[slot] || summary?.period_continuity_by_slot?.[slot]) : undefined;
      const delta = slot !== baselineSlot ? (slotMc?.delta_text ?? row?.delta_by_slot?.[slot] ?? null) : null;
      const docReady = documents[slot]?.extraction_status === "ready";
      const resolved = resolveScalarCellStatus({
        slot,
        docReady,
        value: val,
        baseValue: baseVal,
        pairRow: slotMc || (getPairSliceForSlot(summary?.pair_views, slot) ? null : row),
        periodContinuity: cont,
      });

      return {
        slot,
        value: val,
        subText: key === "policy_period" ? cont?.text || null : delta,
        subTone: cont?.is_mismatch ? "danger" : "muted",
        page: prov.page,
        query: prov.quote || val,
        fallbackQuery: val,
        boxes: prov.boxes,
        hasDoc: Boolean(documents[slot]),
        status: resolved.status,
        statusReason: resolved.reason,
      };
    });

    const statuses = cells.map((c) => c.status);
    const hasAttention = isRowAnyAttention(statuses) || hasAnyMaterialMismatch(row, statuses);
    const hasHardDiff = hasAnyMaterialMismatch(row, statuses);
    return { key, cfg, row, cells, hasAttention, hasHardDiff };
  });

  const orderedRows =
    issueSortMode === "issues_first"
      ? [...builtRows].sort((a, b) => Number(b.hasAttention) - Number(a.hasAttention))
      : issueSortMode === "issues_only"
        ? builtRows.filter((r) => r.hasAttention)
        : builtRows;

  const blueprintSections = summary?.blueprint_sections;
  if (blueprintSections && blueprintSections.length > 0) {
    return (
      <div>
        <MatrixBlueprintSections
          sections={blueprintSections}
          shownSlots={shownSlots}
          gridTemplateColumns={gridTemplateColumns}
          displayMode={effDisplayMode}
          checkPair={checkPair}
          pairViews={summary?.pair_views}
          documents={documents}
          issueSortMode={issueSortMode}
          focusedLabel={focusedLabel}
          scrollTargetKey={scrollTargetKey}
          scrollTargetNonce={scrollTargetNonce}
          allCollapsed={allCollapsed}
          collapseAllNonce={collapseAllNonce}
          locked={locked}
          busy={busy}
          onInspectPage={onInspectPage}
          onPatchRowOverride={onPatchRowOverride}
        />
        <MatrixPropertyAndBenefits
          shownSlots={shownSlots}
          displayMode={effDisplayMode}
          checkPair={checkPair}
          documents={documents}
          payloads={payloads}
          summary={summary}
          propertyItemDiffs={propertyItemDiffs}
          perilDiffs={perilDiffs}
          gridTemplateColumns={gridTemplateColumns}
          issueSortMode={issueSortMode}
          locked={locked}
          busy={busy}
          onInspectPage={onInspectPage}
          onPatchRowOverride={onPatchRowOverride}
        />
      </div>
    );
  }

  return (
    <div>
      {orderedRows.map(({ key, cfg, row, cells, hasHardDiff }) => (
        <MatrixRow
          key={key}
          dataRowKey={key}
          label={cfg.label}
          gridTemplateColumns={gridTemplateColumns}
          cells={cells}
          displayMode={effDisplayMode}
          isMaterial={hasHardDiff}
          semanticVerdict={row?.semantic_verdict}
          semanticReason={row?.semantic_reason}
          mono={cfg.mono}
          highlighted={Boolean((focusedLabel && focusedLabel.toLowerCase() === cfg.label.toLowerCase()) || (scrollTargetKey && scrollTargetKey === key))}
          onInspectPage={onInspectPage}
        />
      ))}

      <MatrixPropertyAndBenefits
        shownSlots={shownSlots}
        displayMode={effDisplayMode}
        checkPair={checkPair}
        documents={documents}
        payloads={payloads}
        summary={summary}
        propertyItemDiffs={propertyItemDiffs}
        perilDiffs={perilDiffs}
        gridTemplateColumns={gridTemplateColumns}
        issueSortMode={issueSortMode}
        locked={locked}
        busy={busy}
        onInspectPage={onInspectPage}
        onPatchRowOverride={onPatchRowOverride}
      />
    </div>
  );
}
