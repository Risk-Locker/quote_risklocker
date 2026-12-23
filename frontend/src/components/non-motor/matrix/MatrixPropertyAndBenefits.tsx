"use client";

import { Check, EyeSlash } from "@phosphor-icons/react";
import type {
  NonMotorCheckPair,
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
  checkPair = "all",
  documents,
  payloads,
  summary,
  propertyItemDiffs,
  perilDiffs,
  gridTemplateColumns,
  issueSortMode,
  locked = false,
  busy = false,
  onInspectPage,
  onPatchRowOverride,
}: {
  shownSlots: NonMotorSlotKey[];
  displayMode: NonMotorMatrixDisplayMode;
  checkPair?: NonMotorCheckPair;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  payloads: Record<NonMotorSlotKey, NonMotorExtractedPayload | null>;
  summary?: NonMotorComparisonSummary;
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  perilDiffs: NonMotorPerilDiffRow[];
  gridTemplateColumns: string;
  issueSortMode: NonMotorIssueSortMode;
  locked?: boolean;
  busy?: boolean;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
  onPatchRowOverride?: (payload: {
    row_key: string;
    hidden?: boolean;
    kept?: boolean;
    clear?: boolean;
    auto_learn?: boolean;
  }) => Promise<boolean>;
}) {
  const quoteProps = Object.fromEntries(
    (summary?.pair_views?.existing_vs_quote?.property_item_diffs || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPropertyItemDiff>;
  const policyPropSlice =
    checkPair === "quote_vs_policy" && summary?.pair_views?.quote_vs_policy
      ? summary.pair_views.quote_vs_policy.property_item_diffs
      : summary?.pair_views?.existing_vs_policy?.property_item_diffs;
  const policyProps = Object.fromEntries(
    (policyPropSlice || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPropertyItemDiff>;

  const quotePerils = Object.fromEntries(
    (summary?.pair_views?.existing_vs_quote?.peril_diffs || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPerilDiffRow>;
  const policyPerilSlice =
    checkPair === "quote_vs_policy" && summary?.pair_views?.quote_vs_policy
      ? summary.pair_views.quote_vs_policy.peril_diffs
      : summary?.pair_views?.existing_vs_policy?.peril_diffs;
  const policyPerils = Object.fromEntries(
    (policyPerilSlice || []).map((r) => [r.key, r]),
  ) as Record<string, NonMotorPerilDiffRow>;

  const basePayload = extractDisplayPayload(documents.existing_policy).payload;

  const renderQuickOverride = (
    rowKey: string,
    label: string,
    hasAttention: boolean,
    userResolution?: "kept" | "fixed" | null,
  ) => {
    if (!onPatchRowOverride || locked) return undefined;
    return (
      <div className="inline-flex items-center gap-1">
        {userResolution === "kept" ? (
          <button
            type="button"
            disabled={busy}
            onClick={(e) => { e.stopPropagation(); void onPatchRowOverride({ row_key: rowKey, clear: true }); }}
            className="rounded px-1 py-0.5 text-[10px] font-medium text-[var(--rl-text-muted)] hover:bg-[#e5e7eb] hover:text-[var(--rl-text-strong)] cursor-pointer disabled:opacity-40"
          >
            Reset
          </button>
        ) : hasAttention ? (
          <button
            type="button"
            disabled={busy}
            title={`Accept ${label} as okay`}
            aria-label={`Accept ${label}`}
            onClick={(e) => { e.stopPropagation(); void onPatchRowOverride({ row_key: rowKey, kept: true, auto_learn: false }); }}
            className="inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-[10px] font-semibold text-[#15803d] hover:bg-[#ecfdf5] cursor-pointer disabled:opacity-40"
          >
            <Check size={10} weight="bold" />
            OK
          </button>
        ) : null}
        <button
          type="button"
          disabled={busy}
          title={`Hide ${label}`}
          aria-label={`Hide ${label}`}
          onClick={(e) => { e.stopPropagation(); void onPatchRowOverride({ row_key: rowKey, hidden: true }); }}
          className="rounded p-0.5 text-[var(--rl-text-muted)] hover:bg-[#e5e7eb] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40"
        >
          <EyeSlash size={11} weight="bold" />
        </button>
      </div>
    );
  };

  const propEntries = propertyItemDiffs.filter((item) => !item.is_hidden).map((item) => {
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
      .filter((p) => !p.is_hidden)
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
        visibleProps.map(({ item, cells, attention }) => (
          <MatrixRow
            key={`prop-${item.key}`}
            label={`Property Item ${item.item_no}`}
            subLabel={item.user_resolution === "kept" ? `${item.title} · Accepted` : item.title}
            gridTemplateColumns={gridTemplateColumns}
            cells={cells}
            displayMode={displayMode}
            isMaterial={cells.some((c) => c.status === "mismatch")}
            semanticVerdict={item.semantic_verdict}
            semanticReason={item.semantic_reason}
            rowActions={renderQuickOverride(`prop:${item.key}`, `Property Item ${item.item_no}`, attention, item.user_resolution)}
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
            {grp.list.map(({ p, cells, attention }) => (
              <MatrixRow
                key={`peril-${p.key}`}
                label={p.title}
                subLabel={p.user_resolution === "kept" ? `${p.canonical_code ? `${p.canonical_code} · ` : ""}Accepted` : p.canonical_code}
                gridTemplateColumns={gridTemplateColumns}
                cells={cells}
                displayMode={displayMode}
                isMaterial={cells.some((c) => c.status === "mismatch")}
                semanticVerdict={p.semantic_verdict}
                semanticReason={p.semantic_reason}
                rowActions={renderQuickOverride(`peril:${p.key}`, p.title, attention, p.user_resolution)}
                onInspectPage={onInspectPage}
              />
            ))}
          </div>
        ),
      )}
    </>
  );
}
