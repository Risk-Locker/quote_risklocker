"use client";

import { useEffect, useRef, useState } from "react";
import { CaretDown, CaretRight, Eye } from "@phosphor-icons/react";
import type {
  NonMotorBlueprintRow,
  NonMotorBlueprintSection,
  NonMotorCheckPair,
  NonMotorComparisonSummary,
  NonMotorDocumentDetail,
  NonMotorIssueSortMode,
  NonMotorMatrixDisplayMode,
  NonMotorPdfInspectOptions,
  NonMotorSlotKey,
} from "../types";
import { MatrixRow, MatrixSectionBar, type MatrixRowCell } from "./MatrixPrimitives";
import type { MatrixCellStatus } from "./matrix-cell-status";
import { RowOverridePopover } from "./RowOverridePopover";

function MarkerLegendStrip() {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-[var(--rl-border)] bg-[#fafafa] px-3.5 py-1 text-[10.5px] font-medium text-[var(--rl-text-muted)]">
      <span><strong className="text-[#15803d]">✓</strong> Same</span>
      <span><strong className="text-[#dc2626]">✕</strong> Different</span>
      <span><strong className="text-[#475569]">—</strong> Missing</span>
      <span><strong className="text-[#b45309]">⚠</strong> Minor Review</span>
      <span><strong className="text-[#1d4ed8]">+</strong> Added</span>
      <span><strong className="text-[#52525b]">⇄</strong> Changes Each Year</span>
    </div>
  );
}

export function MatrixBlueprintSections({
  sections,
  shownSlots,
  gridTemplateColumns,
  displayMode,
  checkPair = "all",
  pairViews,
  documents,
  issueSortMode,
  focusedLabel,
  scrollTargetKey,
  scrollTargetNonce,
  allCollapsed = false,
  collapseAllNonce = 0,
  locked,
  busy,
  onInspectPage,
  onPatchRowOverride,
}: {
  sections: NonMotorBlueprintSection[];
  shownSlots: NonMotorSlotKey[];
  gridTemplateColumns: string;
  displayMode: NonMotorMatrixDisplayMode;
  checkPair?: NonMotorCheckPair;
  pairViews?: NonMotorComparisonSummary["pair_views"];
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  issueSortMode: NonMotorIssueSortMode;
  focusedLabel?: string | null;
  scrollTargetKey?: string | null;
  scrollTargetNonce?: number;
  allCollapsed?: boolean;
  collapseAllNonce?: number;
  locked: boolean;
  busy: boolean;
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
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(sections.map((s) => [s.slug, Boolean(s.default_collapsed)])),
  );
  const [hiddenOpen, setHiddenOpen] = useState(false);

  useEffect(() => {
    if (!collapseAllNonce) return;
    setCollapsed(Object.fromEntries(sections.map((s) => [s.slug, Boolean(allCollapsed)])));
  }, [collapseAllNonce, allCollapsed, sections]);

  const qpMustCheck =
    checkPair === "quote_vs_policy"
      ? Object.fromEntries((pairViews?.quote_vs_policy?.must_check_rows || []).map((r) => [r.key, r]))
      : null;
  const qpFields =
    checkPair === "quote_vs_policy"
      ? Object.fromEntries((pairViews?.quote_vs_policy?.field_diffs || []).map((f) => [(f.key || f.label).toLowerCase(), f]))
      : null;

  useEffect(() => {
    if (!scrollTargetKey || !scrollTargetNonce) return;
    const owner = sections.find((s) => s.rows.some((r) => r.field_key === scrollTargetKey));
    if (owner && collapsed[owner.slug]) {
      setCollapsed((prev) => ({ ...prev, [owner.slug]: false }));
    }
    const timer = window.setTimeout(() => {
      const el = containerRef.current?.querySelector(`[data-row-key="${scrollTargetKey}"]`);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [scrollTargetKey, scrollTargetNonce, sections, collapsed]);

  const hiddenRows: NonMotorBlueprintRow[] = [];
  for (const s of sections) {
    for (const r of s.rows) {
      if (r.is_hidden) hiddenRows.push(r);
    }
  }

  return (
    <div ref={containerRef}>
      <MarkerLegendStrip />
      {sections.map((sec) => {
        const visibleRows = sec.rows.filter((r) => !r.is_hidden);
        const filtered =
          issueSortMode === "issues_only"
            ? visibleRows.filter((r) => ["mismatch", "missing", "review", "added"].includes(r.status))
            : issueSortMode === "issues_first"
              ? [...visibleRows].sort(
                  (a, b) =>
                    Number(["mismatch", "missing", "review", "added"].includes(b.status)) -
                    Number(["mismatch", "missing", "review", "added"].includes(a.status)),
                )
              : visibleRows;
        if (filtered.length === 0) return null;
        const isOpen = !collapsed[sec.slug];
        return (
          <div key={sec.slug}>
            <MatrixSectionBar
              sectionKey={sec.slug}
              title={sec.title}
              count={filtered.length}
              diffCount={sec.diff_count}
              open={isOpen}
              onToggle={(k) => setCollapsed((prev) => ({ ...prev, [k]: !prev[k] }))}
            />
            {isOpen &&
              filtered.map((row) => {
                const cells: MatrixRowCell[] = shownSlots.map((slot) => {
                  const prov = row.provenance?.[slot];
                  const val = row.values?.[slot] ?? null;
                  let delta = slot !== "existing_policy" ? row.delta_by_slot?.[slot] : null;
                  let cellStatus: MatrixCellStatus = row.cell_statuses?.[slot] || "empty";
                  let statusReason = row.cell_reasons?.[slot] || null;
                  if (slot === "renewal_policy" && checkPair === "quote_vs_policy" && (qpMustCheck || qpFields) && row.user_resolution !== "kept") {
                    const qpr = qpMustCheck?.[row.field_key] || qpFields?.[row.field_key.toLowerCase()] || qpFields?.[row.label.toLowerCase()];
                    if (qpr) {
                      const rawSt = "status" in qpr ? qpr.status : (qpr.changed ? "mismatch" : "match");
                      if (("expected_to_differ" in qpr && qpr.expected_to_differ) || qpr.semantic_verdict === "expected_diff") {
                        cellStatus = "expected_diff";
                        statusReason = qpr.semantic_reason || "Changes between quote and policy";
                      } else if (rawSt === "match" || qpr.semantic_verdict === "equivalent") {
                        cellStatus = "match";
                        statusReason = qpr.semantic_reason || "Matched Renewal Quote";
                      } else if (rawSt === "review" || qpr.semantic_verdict === "minor_wording") {
                        cellStatus = "review";
                        statusReason = qpr.semantic_reason || "Minor difference vs Quote";
                      } else if (rawSt === "mismatch" || rawSt === "changed" || rawSt === "critical" || qpr.semantic_verdict === "material_diff") {
                        cellStatus = "mismatch";
                        statusReason = qpr.semantic_reason || "Differs from Renewal Quote";
                      }
                      if ("delta_text" in qpr && qpr.delta_text) delta = qpr.delta_text;
                    }
                  }
                  return {
                    slot,
                    value: val,
                    subText: delta || (prov?.manual_override ? "Manual fix" : null),
                    subTone: cellStatus === "mismatch" ? "danger" : "muted",
                    page: prov?.page_number ?? null,
                    query: prov?.evidence_quote || val,
                    fallbackQuery: val,
                    boxes: prov?.boxes ?? null,
                    hasDoc: Boolean(documents[slot]),
                    status: cellStatus,
                    statusReason,
                  };
                });
                const subTag = row.user_resolution === "kept"
                  ? "Accepted"
                  : row.user_resolution === "fixed"
                    ? "Edited manually"
                    : row.override_note || null;
                return (
                  <MatrixRow
                    key={`${sec.slug}:${row.field_key}`}
                    dataRowKey={row.field_key}
                    label={row.label}
                    subLabel={subTag}
                    gridTemplateColumns={gridTemplateColumns}
                    cells={cells}
                    displayMode={displayMode}
                    isMaterial={row.status === "mismatch" || row.status === "missing"}
                    mono={row.value_type === "money" || row.value_type === "date_period"}
                    highlighted={Boolean((focusedLabel && focusedLabel.toLowerCase() === row.label.toLowerCase()) || (scrollTargetKey && scrollTargetKey === row.field_key))}
                    rowActions={
                      onPatchRowOverride ? (
                        <RowOverridePopover
                          row={row}
                          shownSlots={shownSlots}
                          locked={locked}
                          busy={busy}
                          onPatch={onPatchRowOverride}
                        />
                      ) : undefined
                    }
                    onInspectPage={onInspectPage}
                  />
                );
              })}
          </div>
        );
      })}

      {hiddenRows.length > 0 && (
        <div className="border-b border-[var(--rl-border)] bg-[#f8f9fa]">
          <button
            type="button"
            onClick={() => setHiddenOpen((v) => !v)}
            className="w-full flex items-center justify-between px-4 py-1.5 text-[11px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
          >
            <span className="inline-flex items-center gap-1.5">
              {hiddenOpen ? <CaretDown size={11} weight="bold" /> : <CaretRight size={11} weight="bold" />}
              Hidden Rows ({hiddenRows.length})
            </span>
            <span className="text-[10px]">Empty auto-hidden & manually hidden</span>
          </button>
          {hiddenOpen && (
            <div className="px-4 pb-2.5 flex flex-wrap gap-1.5">
              {hiddenRows.map((r) => (
                <button
                  key={r.field_key}
                  type="button"
                  disabled={locked || busy || !r.user_hidden}
                  title={r.user_hidden ? `Restore ${r.label}` : `${r.label} is auto-hidden because it is empty across all documents`}
                  onClick={() => onPatchRowOverride?.({ row_key: r.field_key, hidden: false })}
                  className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[11px] text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] disabled:opacity-55 cursor-pointer disabled:cursor-default"
                >
                  {r.user_hidden && <Eye size={11} weight="bold" />}
                  {r.label}
                  {!r.user_hidden && <span className="text-[9.5px] text-[var(--rl-text-muted)]">(empty)</span>}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
