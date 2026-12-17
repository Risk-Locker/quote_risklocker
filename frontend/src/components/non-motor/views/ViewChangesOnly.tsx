"use client";

import { useEffect, useMemo, useState } from "react";
import { CaretDown, CaretRight, CheckCircle, FileMagnifyingGlass, Sparkle, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CopyIssuesButton } from "../workspace/CopyIssuesButton";
import { resolveActiveCheckPair, resolvePairSlice } from "../workspace/pair-summary-utils";
import { SLOT_META, type NonMotorAmendmentReport, type NonMotorPdfOccurrence, type NonMotorSlotKey, type WorkspaceLayoutProps } from "../types";
import { IssueDiffCard } from "./IssueDiffCard";

type IssueFilterTab = "all" | "critical" | "must_check" | "fields" | "perils" | "property";

export function ViewChangesOnly({
  session,
  sampleMode,
  checkPair,
  runningCompare,
  onRunCompare,
  onInspectPage,
}: WorkspaceLayoutProps) {
  const [filterTab, setFilterTab] = useState<IssueFilterTab>("all");
  const [matchedOpen, setMatchedOpen] = useState(false);
  const [report, setReport] = useState<NonMotorAmendmentReport | null>(null);
  const [scanningPdf, setScanningPdf] = useState(false);

  const activePair = resolveActiveCheckPair(session, checkPair);
  const pairSlice = useMemo(() => resolvePairSlice(session.comparison_summary, activePair), [session.comparison_summary, activePair]);
  const aiComp = session.comparison_summary?.ai_comparison || null;

  useEffect(() => {
    if (sampleMode || session.ready_count < 2) {
      setReport(null);
      return;
    }
    let alive = true;
    setScanningPdf(true);
    const param = activePair === "all" ? "auto" : activePair;
    void api<NonMotorAmendmentReport>(`/non-motor/sessions/${encodeURIComponent(session.id)}/amendment-report?pair=${encodeURIComponent(param)}`)
      .then((res) => { if (alive) setReport(res); })
      .catch(() => { if (alive) setReport(null); })
      .finally(() => { if (alive) setScanningPdf(false); });
    return () => { alive = false; };
  }, [session.id, session.ready_count, session.updated_at, activePair, sampleMode]);

  if (session.ready_count < 2) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-2">
        <div className="text-[14px] font-bold text-[var(--rl-text-strong)]">Issues Triage needs 2+ extracted PDFs</div>
        <p className="text-[12.5px] text-[var(--rl-text-muted)] max-w-md mx-auto">
          Switch to <strong>Side-by-Side</strong> to upload and extract at least two documents, then return here to review only flagged problems on top.
        </p>
      </div>
    );
  }

  const baseSlot: NonMotorSlotKey = pairSlice.baseSlot;
  const targetSlot: NonMotorSlotKey =
    pairSlice.targetSlot || (session.documents.renewal_policy?.extraction_status === "ready" ? "renewal_policy" : "renewal_quotation");
  const occMap = new Map<string, NonMotorPdfOccurrence[]>((report?.issues || []).map((i) => [i.id, i.occurrences || []]));

  const badMc = pairSlice.mustCheckRows.filter((r) => r.status === "mismatch" || r.status === "changed" || r.status === "critical");
  const okMc = pairSlice.mustCheckRows.filter((r) => r.status === "match" || r.status === "baseline");
  const mcLabels = new Set(pairSlice.mustCheckRows.map((r) => r.label));
  const mcKeys = new Set(pairSlice.mustCheckRows.map((r) => r.key));
  const isFieldMat = (f: typeof pairSlice.fieldDiffs[number]) =>
    typeof f.is_material === "boolean" ? f.is_material : Boolean(f.changed && !f.expected_to_differ);
  const badFields = pairSlice.fieldDiffs.filter(
    (f) => isFieldMat(f) && !mcLabels.has(f.label) && !(f.key && mcKeys.has(f.key)),
  );
  const okFields = pairSlice.fieldDiffs.filter((f) => !isFieldMat(f));
  const badPerils = pairSlice.perilDiffs.filter((p) => p.status !== "match" && p.status !== "baseline");
  const badProps = pairSlice.propertyItemDiffs.filter((p) => p.status === "changed");

  const aiFindings = Array.isArray(aiComp?.crucial_findings) ? aiComp.crucial_findings.filter((f) => f.severity === "critical" || f.severity === "warning") : [];
  const rawFallbackCards = [
    ...badMc.map((r) => ({
      id: `mc:${r.key}`,
      group: "must_check" as const,
      title: r.label,
      category: "Must-Check",
      severity: (r.key === "chargeable_perils" || r.key === "policy_period" || r.key === "situation_of_risk" || r.key === "sum_insured_totals" ? "critical" : "warning") as "critical" | "warning",
      found: r.values[targetSlot],
      expected: r.values[baseSlot],
      deltaText: r.delta_text,
      occurrences: occMap.get(`mc:${r.key}`) || [],
    })),
    ...badFields.map((f) => ({
      id: `fd:${f.label}`,
      group: "fields" as const,
      title: f.label,
      category: "Policy Field",
      severity: "warning" as const,
      found: f.values[targetSlot],
      expected: f.values[baseSlot],
      deltaText: null,
      occurrences: occMap.get(`fd:${f.label}`) || [],
    })),
    ...badPerils.map((p) => ({
      id: `pr:${p.key}`,
      group: "perils" as const,
      title: `${p.canonical_code ? `${p.canonical_code} · ` : ""}${p.title}`,
      category: p.charge_type === "chargeable" ? "Chargeable Peril" : "Clause / Peril",
      severity: (p.charge_type === "chargeable" ? "critical" : "warning") as "critical" | "warning",
      found: p.values[targetSlot] || "Not Included",
      expected: p.values[baseSlot] || "Not Included",
      deltaText: p.status.toUpperCase(),
      occurrences: occMap.get(`pr:${p.key}`) || [],
    })),
    ...badProps.map((p) => ({
      id: `pi:${p.key}`,
      group: "property" as const,
      title: `${p.item_no} ${p.title}`.trim(),
      category: "Property Item",
      severity: "warning" as const,
      found: p.values[targetSlot],
      expected: p.values[baseSlot],
      deltaText: "CHANGED",
      occurrences: occMap.get(`pi:${p.key}`) || [],
    })),
  ];

  const flaggedCards = aiFindings.length > 0
    ? aiFindings.map((f, idx) => ({
        id: f.id || `ai-${idx}`,
        group: "must_check" as const,
        title: f.title,
        category: f.category || "AI Underwriter Audit",
        severity: (f.severity === "critical" ? "critical" : "warning") as "critical" | "warning",
        found: f.found_in_target || f.detail || null,
        expected: f.expected_from_baseline || f.impact || null,
        deltaText: f.target_label || null,
        occurrences: (f.citations || [])
          .filter((c) => c.page_number > 0)
          .map((c) => ({ page: c.page_number, snippet: c.label || f.title, exact: true })),
      }))
    : rawFallbackCards;

  const visibleCards = flaggedCards.filter((c) => {
    if (filterTab === "all") return true;
    if (filterTab === "critical") return c.severity === "critical";
    return c.group === filterTab;
  });

  return (
    <div className="space-y-4">
      <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[15px] font-bold text-[#111318]">
                {aiFindings.length > 0 ? "AI Underwriter Audit Findings" : "Flagged Issues & Differences"} ({flaggedCards.length})
              </h2>
              {report?.pdf_scanned && (
                <span className="inline-flex items-center gap-1 rounded-[4px] bg-[#f8f9fa] border border-[var(--rl-border)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)]">
                  <FileMagnifyingGlass size={12} weight="bold" />
                  All {report.total_pages} PDF pages scanned
                </span>
              )}
              {scanningPdf && (
                <span className="text-[10.5px] font-mono text-[#64748b]">Loading citations…</span>
              )}
            </div>
            <p className="text-[12px] text-[var(--rl-text-muted)]">
              Comparing <strong>{SLOT_META[baseSlot].label}</strong> → <strong>{SLOT_META[targetSlot].label}</strong> · Correct items are tucked at the bottom.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <CopyIssuesButton session={session} sampleMode={sampleMode} checkPair={activePair} />
            {!sampleMode && (
              <Button size="sm" variant="primary" loading={runningCompare || session.comparison_status === "running"} icon={<Sparkle size={13} weight="bold" />} onClick={onRunCompare}>
                {aiComp ? "Refresh AI Review" : "Run AI Review"}
              </Button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1 pt-2 border-t border-[var(--rl-border)]/70">
          {(
            [
              { key: "all", label: `All Issues (${flaggedCards.length})` },
              { key: "critical", label: `Critical (${flaggedCards.filter((c) => c.severity === "critical").length})` },
              { key: "must_check", label: `Must-Check (${badMc.length})` },
              { key: "fields", label: `Fields (${badFields.length})` },
              { key: "perils", label: `Perils & Clauses (${badPerils.length})` },
              { key: "property", label: `Property (${badProps.length})` },
            ] as const
          ).map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => setFilterTab(t.key)}
              className={`rounded-[4px] px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
                filterTab === t.key ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* TOP PRIORITY: FLAGGED ISSUES */}
      {visibleCards.length === 0 ? (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-6 text-center space-y-1.5">
          <div className="inline-flex items-center gap-1.5 text-[14px] font-bold text-[var(--rl-text-strong)]">
            <CheckCircle size={18} weight="fill" className="text-[var(--rl-success)]" /> All Checked Fields Match Cleanly!
          </div>
          <p className="text-[12px] text-[var(--rl-text-muted)]">Zero discrepancies in this filter between {SLOT_META[baseSlot].label} and {SLOT_META[targetSlot].label}.</p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {visibleCards.map((c) => (
            <IssueDiffCard
              key={c.id}
              title={c.title}
              category={c.category}
              severity={c.severity}
              foundValue={c.found}
              expectedValue={c.expected}
              foundLabel={SLOT_META[targetSlot].shortLabel}
              expectedLabel={SLOT_META[baseSlot].shortLabel}
              deltaText={c.deltaText}
              targetSlot={targetSlot}
              occurrences={c.occurrences}
              onInspectPage={onInspectPage}
            />
          ))}
        </div>
      )}

      {/* AI Missing / Not Printed warnings if present */}
      {aiComp && aiComp.missing_or_not_found.length > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2">
          <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            <WarningCircle size={14} weight="fill" className="text-[var(--rl-warning)]" />
            Missing / Not Printed ({aiComp.missing_or_not_found.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {aiComp.missing_or_not_found.map((m, i) => (
              <div key={i} className="rounded border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 text-[12px]">
                <div className="font-semibold text-[var(--rl-text-strong)]">{m.item}</div>
                <div className="text-[11.5px] text-[var(--rl-text-muted)] mt-0.5">{m.note}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* BOTTOM COLLAPSIBLE: VERIFIED / MATCHING ITEMS */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden">
        <button
          type="button"
          onClick={() => setMatchedOpen((v) => !v)}
          className="w-full flex items-center justify-between gap-2 px-4 py-3 text-left hover:bg-[var(--rl-bg)]/50 transition-colors cursor-pointer"
        >
          <div className="flex items-center gap-2">
            {matchedOpen ? <CaretDown size={14} weight="bold" /> : <CaretRight size={14} weight="bold" />}
            <CheckCircle size={15} weight="fill" className="text-[var(--rl-success)]" />
            <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">
              Verified &amp; Matching Items ({okMc.length + okFields.length})
            </span>
          </div>
          <span className="text-[11px] font-medium text-[var(--rl-text-muted)]">{matchedOpen ? "Hide matching rows" : "Click to inspect matching items"}</span>
        </button>
        {matchedOpen && (
          <div className="border-t border-[var(--rl-border)] overflow-x-auto">
            <table className="w-full text-left text-[12px] border-collapse">
              <tbody className="divide-y divide-[var(--rl-border)]/60">
                {okMc.map((row) => (
                  <tr key={row.key}>
                    <td className="py-2 px-3 font-semibold text-[var(--rl-text-strong)] whitespace-nowrap">{row.label}</td>
                    <td className="py-2 px-3 text-[var(--rl-text)]">{row.values[baseSlot] || "—"}</td>
                    <td className="py-2 px-3 text-[var(--rl-text)]">{row.values[targetSlot] || "—"}</td>
                    <td className="py-2 px-3 whitespace-nowrap text-right"><Badge variant="success">{row.delta_text || "Match"}</Badge></td>
                  </tr>
                ))}
                {okFields.filter((f) => !mcLabels.has(f.label)).map((row) => (
                  <tr key={row.label}>
                    <td className="py-2 px-3 font-semibold text-[var(--rl-text-muted)] whitespace-nowrap">{row.label}</td>
                    <td className="py-2 px-3 text-[var(--rl-text)]">{row.values[baseSlot] || "—"}</td>
                    <td className="py-2 px-3 text-[var(--rl-text)]">{row.values[targetSlot] || "—"}</td>
                    <td className="py-2 px-3 whitespace-nowrap text-right"><Badge variant="success">Match</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
