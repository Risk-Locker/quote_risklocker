"use client";

import type {
  NonMotorComparisonSummary,
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorIssueSortMode,
  NonMotorMustCheckRow,
  NonMotorPdfInspectOptions,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSlotKey,
} from "../types";
import { extractDisplayPayload } from "../columns/aligned-tracks";
import { MatrixRow, type MatrixRowCell } from "./MatrixPrimitives";
import { MatrixPropertyAndBenefits } from "./MatrixPropertyAndBenefits";
import { formatMatrixPeriod, formatMatrixPiam, getFieldProvenance, isRowMaterialDiff, TOP_11_ORDER } from "./matrix-utils";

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
  documents,
  summary,
  mustCheckRows,
  propertyItemDiffs,
  perilDiffs,
  issueSortMode,
  focusedLabel,
  onInspectPage,
}: {
  shownSlots: NonMotorSlotKey[];
  baselineSlot: NonMotorSlotKey;
  gridTemplateColumns: string;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  summary?: NonMotorComparisonSummary;
  mustCheckRows: NonMotorMustCheckRow[];
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  perilDiffs: NonMotorPerilDiffRow[];
  issueSortMode: NonMotorIssueSortMode;
  focusedLabel?: string | null;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const payloads = Object.fromEntries(shownSlots.map((s) => [s, extractDisplayPayload(documents[s]).payload])) as Record<NonMotorSlotKey, NonMotorExtractedPayload | null>;
  const mcByKey = Object.fromEntries(mustCheckRows.map((r) => [r.key, r])) as Record<string, NonMotorMustCheckRow>;
  const scalarKeys = TOP_11_ORDER.filter((k) => k !== "property_insured_items" && k !== "chargeable_perils");
  const orderedScalars = issueSortMode === "issues_first"
    ? [...scalarKeys].sort((a, b) => Number(isRowMaterialDiff(mcByKey[b]?.status, mcByKey[b]?.semantic_verdict)) - Number(isRowMaterialDiff(mcByKey[a]?.status, mcByKey[a]?.semantic_verdict)))
    : scalarKeys;

  return (
    <div>
      {orderedScalars.map((key) => {
        const cfg = SCALAR_CONFIGS[key];
        const row = mcByKey[key];
        const isMat = isRowMaterialDiff(row?.status, row?.semantic_verdict);
        if (issueSortMode === "issues_only" && !isMat) return null;
        const cells: MatrixRowCell[] = shownSlots.map((slot) => {
          const val = row?.values?.[slot] ?? cfg.getVal(payloads[slot]) ?? null;
          const prov = getFieldProvenance(payloads[slot], key);
          const cont = key === "policy_period" ? (row?.period_continuity_by_slot?.[slot] || summary?.period_continuity_by_slot?.[slot]) : undefined;
          const delta = slot !== baselineSlot ? (row?.delta_by_slot?.[slot] ?? null) : null;
          return {
            slot,
            value: val,
            subText: key === "policy_period" ? cont?.text || null : delta,
            subTone: cont?.is_mismatch ? "danger" : "muted",
            page: prov.page,
            query: prov.quote || val,
            fallbackQuery: val,
            hasDoc: Boolean(documents[slot]),
          };
        });
        return (
          <MatrixRow
            key={key}
            label={cfg.label}
            gridTemplateColumns={gridTemplateColumns}
            cells={cells}
            isMaterial={isMat}
            semanticVerdict={row?.semantic_verdict}
            semanticReason={row?.semantic_reason}
            mono={cfg.mono}
            highlighted={Boolean(focusedLabel && focusedLabel.toLowerCase() === cfg.label.toLowerCase())}
            onInspectPage={onInspectPage}
          />
        );
      })}

      <MatrixPropertyAndBenefits
        shownSlots={shownSlots}
        documents={documents}
        payloads={payloads}
        propertyItemDiffs={propertyItemDiffs}
        perilDiffs={perilDiffs}
        gridTemplateColumns={gridTemplateColumns}
        issueSortMode={issueSortMode}
        onInspectPage={onInspectPage}
      />
    </div>
  );
}
