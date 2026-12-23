"use client";

import { Sparkle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { extractDisplayPayload } from "../columns/aligned-tracks";
import type {
  NonMotorComparisonSummary,
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorFieldDiffRow,
  NonMotorIssueSortMode,
  NonMotorMatrixDisplayMode,
  NonMotorPdfInspectOptions,
  NonMotorSlotKey,
} from "../types";
import { CitationBadge, MatrixRow, MatrixSectionBar, type MatrixRowCell } from "./MatrixPrimitives";
import { isRowAnyAttention, resolveScalarCellStatus } from "./matrix-cell-status";
import { formatFriendlyFleetLabel, getFieldProvenance } from "./matrix-utils";

const SUMMARY_KEYS = [
  { key: "insurer", label: "Insurer", get: (p: NonMotorExtractedPayload | null) => p?.policy_summary?.insurer, expectedDiff: true },
  { key: "policy_or_quote_no", label: "Policy / Quote No.", get: (p: NonMotorExtractedPayload | null) => p?.policy_summary?.policy_or_quote_no, mono: true, expectedDiff: true },
  { key: "insured_name", label: "Insured Name", get: (p: NonMotorExtractedPayload | null) => p?.policy_summary?.insured_name },
  { key: "interested_parties", label: "Interested Parties", get: (p: NonMotorExtractedPayload | null) => p?.policy_summary?.interested_parties },
  { key: "policy_class", label: "Policy Class", get: (p: NonMotorExtractedPayload | null) => p?.policy_summary?.policy_class },
  { key: "scope_of_cover", label: "Scope of Cover", get: (p: NonMotorExtractedPayload | null) => p?.policy_summary?.scope_of_cover },
];

const PREMIUM_KEYS = [
  { key: "basic_premium", label: "Basic Premium", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.basic_premium },
  { key: "extensions_total", label: "Extensions / Perils", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.extensions_total },
  { key: "discount_or_loading", label: "Discount / Loading", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.discount_or_loading },
  { key: "gross_premium", label: "Gross Premium", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.gross_premium },
  { key: "service_tax_amount", label: "Service Tax", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.service_tax_amount },
  { key: "stamp_duty", label: "Stamp Duty", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.stamp_duty },
  { key: "adjustment_amount", label: "Rounding / Adj.", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.adjustment_amount },
  { key: "total_due", label: "Total Due", get: (p: NonMotorExtractedPayload | null) => p?.premium_breakdown?.total_payable || p?.policy_summary?.total_payable },
];

type PairFieldEntry = NonNullable<NonNullable<NonMotorComparisonSummary["pair_views"]>["existing_vs_quote"]>["field_diffs"][number];

function indexPairFields(list?: PairFieldEntry[]) {
  const out: Record<string, PairFieldEntry> = {};
  for (const f of list || []) {
    if (f.key) out[f.key.toLowerCase()] = f;
    if (f.label) out[f.label.toLowerCase()] = f;
  }
  return out;
}

export function MatrixSecondarySections({
  shownSlots,
  gridTemplateColumns,
  displayMode,
  documents,
  summary,
  fieldDiffs,
  blueprintFieldKeys,
  sectionCollapsed,
  issueSortMode,
  sampleMode,
  extractingSlot,
  onToggleSection,
  onInspectPage,
  onTriggerExtract,
}: {
  shownSlots: NonMotorSlotKey[];
  gridTemplateColumns: string;
  displayMode: NonMotorMatrixDisplayMode;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  summary?: NonMotorComparisonSummary;
  fieldDiffs: NonMotorFieldDiffRow[];
  blueprintFieldKeys?: Set<string>;
  sectionCollapsed: Record<string, boolean>;
  issueSortMode: NonMotorIssueSortMode;
  sampleMode: boolean;
  extractingSlot: NonMotorSlotKey | null;
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
}) {
  const payloads = Object.fromEntries(shownSlots.map((s) => [s, extractDisplayPayload(documents[s]).payload])) as Record<NonMotorSlotKey, NonMotorExtractedPayload | null>;
  const basePayload = extractDisplayPayload(documents.existing_policy).payload;
  const fdByKey = Object.fromEntries(fieldDiffs.map((f) => [(f.key || f.label).toLowerCase(), f]));
  const quoteFdByKey = indexPairFields(summary?.pair_views?.existing_vs_quote?.field_diffs);
  const policyFdByKey = indexPairFields(summary?.pair_views?.existing_vs_policy?.field_diffs);

  const buildRows = (specs: typeof SUMMARY_KEYS, forceMono?: boolean) =>
    specs
      .map((spec) => {
        const fd = fdByKey[spec.key] || fdByKey[spec.label.toLowerCase()];
        const baseVal = fd?.values?.existing_policy ?? spec.get(basePayload) ?? null;

        const cells: MatrixRowCell[] = shownSlots.map((slot) => {
          const pairFd =
            slot === "renewal_quotation"
              ? quoteFdByKey[spec.key] || quoteFdByKey[spec.label.toLowerCase()]
              : slot === "renewal_policy"
                ? policyFdByKey[spec.key] || policyFdByKey[spec.label.toLowerCase()]
                : null;
          const val =
            slot === "existing_policy"
              ? baseVal
              : pairFd?.target_value ?? fd?.values?.[slot] ?? spec.get(payloads[slot]) ?? null;
          const prov = getFieldProvenance(payloads[slot], spec.key);
          const resolved = resolveScalarCellStatus({
            slot,
            docReady: documents[slot]?.extraction_status === "ready",
            value: val,
            baseValue: baseVal,
            pairRow: pairFd || (slot !== "existing_policy" && !summary?.pair_views ? fd : null),
            expectedToDiffer: Boolean(spec.expectedDiff || fd?.expected_to_differ),
          });
          return {
            slot,
            value: val,
            page: prov.page,
            query: prov.quote || val,
            fallbackQuery: val,
            boxes: prov.boxes,
            hasDoc: Boolean(documents[slot]),
            status: resolved.status,
            statusReason: resolved.reason,
          };
        });

        const attention = isRowAnyAttention(cells.map((c) => c.status));
        return { spec, fd, cells, attention, forceMono };
      })
      .filter((r) => issueSortMode !== "issues_only" || r.attention);

  const bpHas = (key: string) => {
    if (!blueprintFieldKeys || blueprintFieldKeys.size === 0) return false;
    const low = key.toLowerCase();
    if (blueprintFieldKeys.has(low)) return true;
    if (low === "policy_or_quote_no" && blueprintFieldKeys.has("policy_no")) return true;
    return false;
  };
  const filteredSummarySpecs = SUMMARY_KEYS.filter((s) => !bpHas(s.key));
  const filteredPremiumSpecs = PREMIUM_KEYS.filter((s) => !bpHas(s.key));
  const summaryRows = buildRows(filteredSummarySpecs);
  const premiumRows = buildRows(filteredPremiumSpecs, true);

  const totalClauses = shownSlots.reduce((acc, s) => acc + (payloads[s]?.clauses_and_warranties?.length || 0), 0);
  const totalExcesses = shownSlots.reduce((acc, s) => acc + (payloads[s]?.excesses_and_deductibles?.length || 0), 0);
  const totalAudit = shownSlots.reduce(
    (acc, s) =>
      acc +
      (payloads[s]?.endorsements?.length || 0) +
      (payloads[s]?.dynamic_sections?.length || 0) +
      (documents[s]?.extraction_meta?.skipped_boilerplate_pages?.length || 0),
    0,
  );

  const renderFieldBand = (rows: ReturnType<typeof buildRows>) =>
    rows.map(({ spec, fd, cells, forceMono }) => (
      <MatrixRow
        key={spec.key}
        label={spec.label}
        gridTemplateColumns={gridTemplateColumns}
        cells={cells}
        displayMode={displayMode}
        isMaterial={cells.some((c) => c.status === "mismatch")}
        semanticVerdict={fd?.semantic_verdict}
        semanticReason={fd?.semantic_reason}
        mono={forceMono || ("mono" in spec && Boolean(spec.mono))}
        onInspectPage={onInspectPage}
      />
    ));

  return (
    <div>
      {filteredSummarySpecs.length > 0 && (issueSortMode !== "issues_only" || summaryRows.length > 0) && (
        <>
          <MatrixSectionBar sectionKey="summary" title="Parties & Policy Scope" count={filteredSummarySpecs.length} open={!sectionCollapsed.summary} onToggle={onToggleSection} />
          {!sectionCollapsed.summary && renderFieldBand(summaryRows)}
        </>
      )}

      {(issueSortMode !== "issues_only" || premiumRows.length > 0) && (
        <>
          <MatrixSectionBar sectionKey="premium" title="Premium & Tax Breakdown" count={filteredPremiumSpecs.length + 1} open={!sectionCollapsed.premium} onToggle={onToggleSection} />
          {!sectionCollapsed.premium && (
            <>
              {renderFieldBand(premiumRows)}
              <MatrixRow
                label="Decimal Math Audit"
                gridTemplateColumns={gridTemplateColumns}
                displayMode={displayMode}
                cells={shownSlots.map((slot) => {
                  const doc = documents[slot];
                  const p = payloads[slot];
                  const mathOk = doc?.extraction_meta?.math_verified;
                  const note = p?.math_audit?.summary_note || p?.premium_breakdown?.math_check_note || "—";
                  return {
                    slot,
                    value: note,
                    page: p?.premium_breakdown?.page_number,
                    hasDoc: Boolean(doc),
                    status:
                      slot === "existing_policy"
                        ? "baseline"
                        : doc?.extraction_status !== "ready"
                          ? "empty"
                          : mathOk === false
                            ? "mismatch"
                            : "match",
                    statusReason: note !== "—" ? note : undefined,
                  };
                })}
                onInspectPage={onInspectPage}
              />
            </>
          )}
        </>
      )}

      {issueSortMode !== "issues_only" && (
        <>
          <MatrixSectionBar sectionKey="clauses" title="Standard Clauses & Warranties" count={totalClauses} open={!sectionCollapsed.clauses} onToggle={onToggleSection} />
          {!sectionCollapsed.clauses && (
            <div style={{ gridTemplateColumns }} className="grid border-b border-[var(--rl-border)] bg-white">
              <div className="px-3.5 py-3 text-[12px] font-medium text-[var(--rl-text-muted)]">Clauses & Warranties</div>
              {shownSlots.map((slot) => {
                const list = payloads[slot]?.clauses_and_warranties || [];
                if (slot !== "existing_policy" && displayMode === "check") {
                  const first = list[0];
                  return (
                    <div key={slot} className="px-2 py-3 border-l border-[var(--rl-border)]/70 flex items-center justify-center">
                      {list.length > 0 ? (
                        <button
                          type="button"
                          onClick={() => onInspectPage(slot, first?.page_number || 1, { query: first?.evidence_quote || first?.title, fallbackQuery: first?.title, label: "Clauses & Warranties", tone: "info" })}
                          className="rounded-[4px] border border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                          title="Inspect clauses in PDF"
                        >
                          {list.length} item{list.length === 1 ? "" : "s"}
                        </button>
                      ) : (
                        <span className="text-[var(--rl-text-muted)]">—</span>
                      )}
                    </div>
                  );
                }
                return (
                  <div key={slot} className="px-3.5 py-3 border-l border-[var(--rl-border)]/70 space-y-1.5 text-[12px]">
                    {list.slice(0, 24).map((c, idx) => (
                      <div key={idx} className="flex items-start justify-between gap-2">
                        <span className="text-[var(--rl-text-strong)]">{c.code ? <span className="font-mono text-[10.5px] text-[var(--rl-text-muted)] mr-1">{c.code}</span> : null}{c.title}</span>
                        <CitationBadge page={c.page_number} onClick={() => onInspectPage(slot, c.page_number || 1, { query: c.evidence_quote || c.title, fallbackQuery: c.title, label: c.title, tone: "info" })} />
                      </div>
                    ))}
                    {!list.length && <span className="text-[var(--rl-text-muted)]">—</span>}
                  </div>
                );
              })}
            </div>
          )}

          <MatrixSectionBar sectionKey="excesses" title="Excesses & Deductibles" count={totalExcesses} open={!sectionCollapsed.excesses} onToggle={onToggleSection} />
          {!sectionCollapsed.excesses && (
            <div style={{ gridTemplateColumns }} className="grid border-b border-[var(--rl-border)] bg-white">
              <div className="px-3.5 py-3 text-[12px] font-medium text-[var(--rl-text-muted)]">Standalone Excesses</div>
              {shownSlots.map((slot) => {
                const list = payloads[slot]?.excesses_and_deductibles || [];
                if (slot !== "existing_policy" && displayMode === "check") {
                  const first = list[0];
                  return (
                    <div key={slot} className="px-2 py-3 border-l border-[var(--rl-border)]/70 flex items-center justify-center">
                      {list.length > 0 ? (
                        <button
                          type="button"
                          onClick={() => onInspectPage(slot, first?.page_number || 1, { query: first?.evidence_quote || first?.title, fallbackQuery: first?.title, label: "Excesses", tone: "info" })}
                          className="rounded-[4px] border border-[var(--rl-border)] bg-[#f8f9fa] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                        >
                          {list.length} item{list.length === 1 ? "" : "s"}
                        </button>
                      ) : (
                        <span className="text-[var(--rl-text-muted)]">—</span>
                      )}
                    </div>
                  );
                }
                return (
                  <div key={slot} className="px-3.5 py-3 border-l border-[var(--rl-border)]/70 space-y-1.5 text-[12px]">
                    {list.map((ex, idx) => (
                      <div key={idx} className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-medium text-[var(--rl-text-strong)]">{ex.title}</div>
                          <div className="font-mono text-[11px] text-[var(--rl-text-muted)]">{ex.amount_or_formula}</div>
                        </div>
                        <CitationBadge page={ex.page_number} onClick={() => onInspectPage(slot, ex.page_number || 1, { query: ex.evidence_quote || ex.amount_or_formula || ex.title, fallbackQuery: ex.title, label: ex.title, tone: "info" })} />
                      </div>
                    ))}
                    {!list.length && <span className="text-[var(--rl-text-muted)]">None printed</span>}
                  </div>
                );
              })}
            </div>
          )}

          <MatrixSectionBar sectionKey="audit" title="Endorsements, Class Details & Audit Log" count={totalAudit} open={!sectionCollapsed.audit} onToggle={onToggleSection} />
          {!sectionCollapsed.audit && (
            <div style={{ gridTemplateColumns }} className="grid border-b border-[var(--rl-border)] bg-white">
              <div className="px-3.5 py-3 text-[12px] font-medium text-[var(--rl-text-muted)]">Endorsements & Logs</div>
              {shownSlots.map((slot) => {
                const doc = documents[slot];
                const p = payloads[slot];
                const skipped = doc?.extraction_meta?.skipped_boilerplate_pages || [];
                const pageLogs = doc?.extraction_meta?.page_logs || p?.page_logs || [];
                const fleet = doc?.extraction_meta?.fleet_calls || [];
                const canReread = !sampleMode && doc && (skipped.length > 0 || pageLogs.some((l) => l.status === "skipped") || ((doc.page_count || 0) >= 13 && !doc.extraction_meta?.triage_bypassed));
                return (
                  <div key={slot} className="px-3 py-3 border-l border-[var(--rl-border)]/70 space-y-2 text-[11.5px] min-w-0">
                    {(p?.endorsements || []).map((e, i) => (
                      <div key={i} className="flex items-start justify-between gap-1.5 border-b border-[var(--rl-border)]/60 pb-1.5">
                        <div className="min-w-0">
                          <div className="font-mono font-semibold text-[var(--rl-text-strong)] truncate">{e.endorsement_no || `Endorsement #${i + 1}`}</div>
                          <div className="text-[var(--rl-text-muted)] break-words">{e.summary}</div>
                        </div>
                        <CitationBadge page={e.page_number} onClick={() => onInspectPage(slot, e.page_number || 1, { query: e.evidence_quote || e.endorsement_no || e.summary, fallbackQuery: e.summary, label: e.endorsement_no || "Endorsement", tone: "info" })} />
                      </div>
                    ))}
                    {skipped.map((sp) => (
                      <div key={sp.page_number} className="flex items-center justify-between gap-1.5 text-[var(--rl-text-muted)]">
                        <span className="truncate">{sp.reason || sp.brief_label}</span>
                        <CitationBadge page={sp.page_number} onClick={() => onInspectPage(slot, sp.page_number)} />
                      </div>
                    ))}
                    {canReread && (
                      <Button type="button" size="sm" variant="secondary" loading={extractingSlot === slot} icon={<Sparkle size={12} weight="bold" />} onClick={() => onTriggerExtract(slot, { skipTriage: true })}>
                        Re-Read All Pages (No Skip)
                      </Button>
                    )}
                    {(pageLogs.length > 0 || fleet.length > 0) && (
                      <details className="text-[11px] text-[var(--rl-text-muted)]">
                        <summary className="cursor-pointer font-medium text-[var(--rl-text-strong)]">AI Run Details ({pageLogs.length}p)</summary>
                        <div className="mt-1.5 space-y-1">
                          {fleet.slice(0, 4).map((fc, idx) => (
                            <div key={idx} className="font-mono text-[10px]">{formatFriendlyFleetLabel(fc, idx)} · {fc.latency_ms || 0}ms</div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
