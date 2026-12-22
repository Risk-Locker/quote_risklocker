"use client";

import type {
  NonMotorComparisonSummary,
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorIssueSortMode,
  NonMotorMatrixDisplayMode,
  NonMotorPdfInspectOptions,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSlotKey,
} from "../types";
import { extractDisplayPayload } from "../columns/aligned-tracks";
import { MatrixRow, type MatrixRowCell } from "./MatrixPrimitives";
import {
  isRowAnyAttention,
  resolvePerilCellStatus,
  resolvePropertyCellStatus,
} from "./matrix-cell-status";
import { findItemCitation } from "./matrix-utils";

export function MatrixPropertyAndBenefits({
  shownSlots,
  displayMode,
  documents,
  payloads,
  summary,
  propertyItemDiffs,
  perilDiffs,
  gridTemplateColumns,
  issueSortMode,
  onInspectPage,
}: {
  shownSlots: NonMotorSlotKey[];
  displayMode: NonMotorMatrixDisplayMode;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  payloads: Record<NonMotorSlotKey, NonMotorExtractedPayload | null>;
  summary?: NonMotorComparisonSummary;
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  perilDiffs: NonMotorPerilDiffRow[];
  gridTemplateColumns: string;
  issueSortMode: NonMotorIssueSortMode;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const quoteProps = Object.fromEntries(
    (summary?.pair_views?.existing_vs_quote?.property_item_diffs || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPropertyItemDiff>;
  const policyProps = Object.fromEntries(
    (summary?.pair_views?.existing_vs_policy?.property_item_diffs || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPropertyItemDiff>;

  const quotePerils = Object.fromEntries(
    (summary?.pair_views?.existing_vs_quote?.peril_diffs || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPerilDiffRow>;
  const policyPerils = Object.fromEntries(
    (summary?.pair_views?.existing_vs_policy?.peril_diffs || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPerilDiffRow>;

  const basePayload = extractDisplayPayload(documents.existing_policy).payload;

  const propEntries = propertyItemDiffs.map((item) => {
    const baseSi = item.values?.existing_policy ?? null;
    const cells: MatrixRowCell[] = shownSlots.map((slot) => {
      const cit = findItemCitation(payloads[slot], "coverage", item.key || item.title);
      const pairRow =
        slot === "renewal_quotation" ? quoteProps[item.key] : slot === "renewal_policy" ? policyProps[item.key] : null;
      const desc = pairRow?.descriptions?.[slot] ?? item.descriptions?.[slot];
      const si = pairRow?.values?.[slot] ?? item.values?.[slot];
      const resolved = resolvePropertyCellStatus({
        slot,
        docReady: documents[slot]?.extraction_status === "ready",
        value: si,
        baseValue: baseSi,
        pairRow: pairRow || (slot !== "existing_policy" ? item : null),
      });
      return {
        slot,
        value: desc ? (si ? `${desc} — ${si}` : desc) : si,
        page: cit.page,
        query: cit.quote || si || desc,
        fallbackQuery: si || item.title,
        boxes: cit.boxes,
        hasDoc: Boolean(documents[slot]),
        status: resolved.status,
        statusReason: resolved.reason,
      };
    });
    const attention = isRowAnyAttention(cells.map((c) => c.status));
    return { item, cells, attention };
  });

  const visibleProps = propEntries.filter((e) => issueSortMode !== "issues_only" || e.attention);

  const buildPerilEntries = (list: NonMotorPerilDiffRow[]) =>
    list
      .map((p) => {
        const hasBase = Boolean(p.values?.existing_policy) || Boolean(findItemCitation(basePayload, "peril", p.title, p.canonical_code).quote);
        const cells: MatrixRowCell[] = shownSlots.map((slot) => {
          const pairRow =
            slot === "renewal_quotation" ? quotePerils[p.key] : slot === "renewal_policy" ? policyPerils[p.key] : null;
          const val = pairRow?.values?.[slot] ?? p.values?.[slot];
          const cit = findItemCitation(payloads[slot], "peril", p.title, p.canonical_code);
          const resolved = resolvePerilCellStatus({
            slot,
            docReady: documents[slot]?.extraction_status === "ready",
            hasInSlot: Boolean(val),
            hasInBase: hasBase,
            pairRow: pairRow || (slot !== "existing_policy" ? p : null),
          });
          return {
            slot,
            value: val ? "Included" : "Not included",
            subText: val && val !== "Included" ? val : null,
            subTone: resolved.status === "mismatch" && !val ? "danger" : "muted",
            page: cit.page,
            query: cit.quote || p.title,
            fallbackQuery: p.canonical_code || p.title,
            boxes: cit.boxes,
            hasDoc: Boolean(documents[slot]),
            status: resolved.status,
            statusReason: resolved.reason,
          };
        });
        const attention = isRowAnyAttention(cells.map((c) => c.status));
        return { p, cells, attention };
      })
      .filter((e) => issueSortMode !== "issues_only" || e.attention);

  const chargeable = buildPerilEntries(perilDiffs.filter((p) => p.charge_type === "chargeable"));
  const nonChargeable = buildPerilEntries(perilDiffs.filter((p) => p.charge_type !== "chargeable"));

  return (
    <>
      {visibleProps.length === 0 ? (
        issueSortMode !== "issues_only" && (
          <MatrixRow
            label="Description of Property Insured"
            gridTemplateColumns={gridTemplateColumns}
            displayMode={displayMode}
            cells={shownSlots.map((slot) => {
              const cnt = payloads[slot]?.coverage_items?.length || 0;
              const baseCnt = basePayload?.coverage_items?.length || 0;
              const docReady = documents[slot]?.extraction_status === "ready";
              return {
                slot,
                value: `${cnt} item(s)`,
                hasDoc: Boolean(documents[slot]),
                status:
                  slot === "existing_policy"
                    ? "baseline"
                    : !docReady
                      ? "empty"
                      : cnt === baseCnt
                        ? "match"
                        : "mismatch",
              };
            })}
            onInspectPage={onInspectPage}
          />
        )
      ) : (
        visibleProps.map(({ item, cells }) => (
          <MatrixRow
            key={`prop-${item.key}`}
            label={`Property Item ${item.item_no}`}
            subLabel={item.title}
            gridTemplateColumns={gridTemplateColumns}
            cells={cells}
            displayMode={displayMode}
            isMaterial={cells.some((c) => c.status === "mismatch")}
            semanticVerdict={item.semantic_verdict}
            semanticReason={item.semantic_reason}
            onInspectPage={onInspectPage}
          />
        ))
      )}

      {[
        { title: "Chargeable Benefits", list: chargeable },
        { title: "Non-Chargeable Benefits", list: nonChargeable },
      ].map((grp) =>
        grp.list.length === 0 ? null : (
          <div key={grp.title}>
            <div className="border-b border-[var(--rl-border)] bg-[#f8f9fa]/80 px-4 py-1.5 text-[10.5px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-muted)]">
              {grp.title} ({grp.list.length})
            </div>
            {grp.list.map(({ p, cells }) => (
              <MatrixRow
                key={`peril-${p.key}`}
                label={p.title}
                subLabel={p.canonical_code}
                gridTemplateColumns={gridTemplateColumns}
                cells={cells}
                displayMode={displayMode}
                isMaterial={cells.some((c) => c.status === "mismatch")}
                semanticVerdict={p.semantic_verdict}
                semanticReason={p.semantic_reason}
                onInspectPage={onInspectPage}
              />
            ))}
          </div>
        ),
      )}
    </>
  );
}
