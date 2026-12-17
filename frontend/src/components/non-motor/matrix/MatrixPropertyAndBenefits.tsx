"use client";

import type {
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorIssueSortMode,
  NonMotorPdfInspectOptions,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSlotKey,
} from "../types";
import { MatrixRow, type MatrixRowCell } from "./MatrixPrimitives";
import { findItemCitation, isRowMaterialDiff } from "./matrix-utils";

export function MatrixPropertyAndBenefits({
  shownSlots,
  documents,
  payloads,
  propertyItemDiffs,
  perilDiffs,
  gridTemplateColumns,
  issueSortMode,
  onInspectPage,
}: {
  shownSlots: NonMotorSlotKey[];
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  payloads: Record<NonMotorSlotKey, NonMotorExtractedPayload | null>;
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  perilDiffs: NonMotorPerilDiffRow[];
  gridTemplateColumns: string;
  issueSortMode: NonMotorIssueSortMode;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const propRows = propertyItemDiffs.filter((r) => issueSortMode !== "issues_only" || isRowMaterialDiff(r.status, r.semantic_verdict));
  const chargeable = perilDiffs.filter((p) => p.charge_type === "chargeable" && (issueSortMode !== "issues_only" || isRowMaterialDiff(p.status, p.semantic_verdict)));
  const nonChargeable = perilDiffs.filter((p) => p.charge_type !== "chargeable" && (issueSortMode !== "issues_only" || isRowMaterialDiff(p.status, p.semantic_verdict)));

  return (
    <>
      {propRows.length === 0 ? (
        issueSortMode !== "issues_only" && (
          <MatrixRow
            label="Description of Property Insured"
            gridTemplateColumns={gridTemplateColumns}
            cells={shownSlots.map((slot) => ({ slot, value: `${payloads[slot]?.coverage_items?.length || 0} item(s)`, hasDoc: Boolean(documents[slot]) }))}
            onInspectPage={onInspectPage}
          />
        )
      ) : (
        propRows.map((item) => {
          const isMat = isRowMaterialDiff(item.status, item.semantic_verdict);
          const cells: MatrixRowCell[] = shownSlots.map((slot) => {
            const cit = findItemCitation(payloads[slot], "coverage", item.key || item.title);
            const desc = item.descriptions?.[slot];
            const si = item.values?.[slot];
            return {
              slot,
              value: desc ? (si ? `${desc} — ${si}` : desc) : si,
              page: cit.page,
              query: cit.quote || si || desc,
              fallbackQuery: si || item.title,
              hasDoc: Boolean(documents[slot]),
            };
          });
          return (
            <MatrixRow
              key={`prop-${item.key}`}
              label={`Property Item ${item.item_no}`}
              subLabel={item.title}
              gridTemplateColumns={gridTemplateColumns}
              cells={cells}
              isMaterial={isMat}
              semanticVerdict={item.semantic_verdict}
              semanticReason={item.semantic_reason}
              onInspectPage={onInspectPage}
            />
          );
        })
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
            {grp.list.map((p) => {
              const isMat = isRowMaterialDiff(p.status, p.semantic_verdict);
              const cells: MatrixRowCell[] = shownSlots.map((slot) => {
                const val = p.values?.[slot];
                const cit = findItemCitation(payloads[slot], "peril", p.title, p.canonical_code);
                return {
                  slot,
                  value: val ? "Included" : "Not included",
                  subText: val && val !== "Included" ? val : null,
                  subTone: isMat && !val ? "danger" : "muted",
                  page: cit.page,
                  query: cit.quote || p.title,
                  fallbackQuery: p.canonical_code || p.title,
                  hasDoc: Boolean(documents[slot]),
                };
              });
              return (
                <MatrixRow
                  key={`peril-${p.key}`}
                  label={p.title}
                  subLabel={p.canonical_code}
                  gridTemplateColumns={gridTemplateColumns}
                  cells={cells}
                  isMaterial={isMat}
                  semanticVerdict={p.semantic_verdict}
                  semanticReason={p.semantic_reason}
                  onInspectPage={onInspectPage}
                />
              );
            })}
          </div>
        ),
      )}
    </>
  );
}
