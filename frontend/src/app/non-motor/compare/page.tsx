"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ArrowCounterClockwise,
  CheckCircle,
  Eye,
  FilePdf,
  Funnel,
  NotePencil,
  PencilSimple,
  WarningCircle,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { NonMotorBlueprintBanner } from "@/components/non-motor/NonMotorBlueprintBanner";
import {
  BLUEPRINT_CASES,
  type BlueprintCitation,
  type NonMotorSectionKey,
} from "@/components/non-motor/non-motor-blueprint-data";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";

const SECTION_TABS: Array<{ key: "all" | NonMotorSectionKey; label: string }> = [
  { key: "all", label: "All Sections" },
  { key: "overview", label: "Overview & Scope" },
  { key: "limits", label: "Limits & Coverage" },
  { key: "pricing", label: "Pricing & Taxes" },
  { key: "terms", label: "Terms, Excesses & Clauses" },
];

export default function NonMotorComparePage() {
  const [selectedCaseId, setSelectedCaseId] = useState<string>(BLUEPRINT_CASES[0].id);
  const [lens, setLens] = useState<"history" | "quotes">("quotes");
  const [sectionFilter, setSectionFilter] = useState<"all" | NonMotorSectionKey>("all");
  const [onlyDifferences, setOnlyDifferences] = useState(false);
  const [quickInputMode, setQuickInputMode] = useState(false);
  const [showDocPane, setShowDocPane] = useState(true);
  const [focusedRowKey, setFocusedRowKey] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<BlueprintCitation | null>(
    BLUEPRINT_CASES[0].differences[0]?.citation ?? null,
  );
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [analystNotes, setAnalystNotes] = useState<Record<string, string>>({});

  useEffect(() => {
    if (typeof window === "undefined") return;
    const cid = new URLSearchParams(window.location.search).get("case");
    if (cid && BLUEPRINT_CASES.some((c) => c.id === cid)) {
      setSelectedCaseId(cid);
    }
  }, []);

  const currentCase = useMemo(
    () => BLUEPRINT_CASES.find((c) => c.id === selectedCaseId) || BLUEPRINT_CASES[0],
    [selectedCaseId],
  );

  useEffect(() => {
    setFocusedRowKey(null);
    setActiveCitation(currentCase.differences[0]?.citation ?? null);
  }, [currentCase]);

  const columns = lens === "history" ? currentCase.historyColumns : currentCase.quoteColumns;

  const visibleRows = useMemo(() => {
    return currentCase.rows.filter((row) => {
      if (sectionFilter !== "all" && row.section !== sectionFilter) return false;
      if (onlyDifferences && !row.hasVariance) return false;
      return true;
    });
  }, [currentCase, sectionFilter, onlyDifferences]);

  const cellKey = (rowKey: string, colId: string) => `${currentCase.id}:${rowKey}:${colId}`;
  const hasEdits = Object.keys(overrides).some((k) => k.startsWith(`${currentCase.id}:`));
  const noteValue = analystNotes[currentCase.id] ?? currentCase.defaultAnalystNote;

  function resetCasePreview() {
    setOverrides((prev) => {
      const next: Record<string, string> = {};
      for (const [k, v] of Object.entries(prev)) {
        if (!k.startsWith(`${currentCase.id}:`)) next[k] = v;
      }
      return next;
    });
    setAnalystNotes((prev) => {
      const next = { ...prev };
      delete next[currentCase.id];
      return next;
    });
  }

  return (
    <AppShell>
      <section className="grid gap-4">
        {/* Top Header + Controls */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[26px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Non-Motor Side-by-Side Comparison
            </h1>
            <p className="text-[13.5px] text-[var(--rl-text-muted)]">
              Compare last 3 years &amp; current insurer quotes together, isolate crucial differences, enter manual adjustments, and verify cited PDF pages.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-64">
              <Select
                aria-label="Select client ledger account"
                value={selectedCaseId}
                onChange={(e) => setSelectedCaseId(e.target.value)}
              >
                {BLUEPRINT_CASES.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.accountCode} · {c.accountName}
                  </option>
                ))}
              </Select>
            </div>
            <Button
              variant={showDocPane ? "primary" : "secondary"}
              size="sm"
              icon={<FilePdf size={15} weight="bold" />}
              onClick={() => setShowDocPane((v) => !v)}
            >
              {showDocPane ? "Hide Document Pane" : "Show Document Pane"}
            </Button>
          </div>
        </div>

        <NonMotorBlueprintBanner />

        {/* Crucial Differences Strip */}
        {currentCase.differences.length > 0 && (
          <Card className="p-4 border-l-4 border-l-[var(--rl-red)] space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <WarningCircle size={17} weight="fill" className="text-[var(--rl-red)]" />
                <span className="text-[13px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                  Crucial Differences &amp; Attention Points ({currentCase.differences.length})
                </span>
              </div>
              <span className="text-[11.5px] text-[var(--rl-text-muted)]">
                Click any item to highlight row &amp; jump to cited PDF page
              </span>
            </div>

            <div className="grid gap-2 md:grid-cols-3">
              {currentCase.differences.map((diff) => {
                const isSelected = focusedRowKey === diff.rowKey;
                return (
                  <button
                    key={diff.id}
                    type="button"
                    onClick={() => {
                      setFocusedRowKey(diff.rowKey);
                      setSectionFilter("all");
                      setActiveCitation(diff.citation);
                      setShowDocPane(true);
                    }}
                    className={`text-left rounded-[var(--rl-radius-sm)] border p-2.5 transition-colors cursor-pointer ${
                      isSelected
                        ? "border-[var(--rl-red)] bg-[var(--rl-red-light)]"
                        : "border-[var(--rl-border)] bg-[var(--rl-bg)] hover:border-[var(--rl-black)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <Badge variant={diff.severity === "critical" ? "danger" : "warning"}>
                        {diff.severity === "critical" ? "Critical" : "Variance"}
                      </Badge>
                      <span className="font-mono text-[10.5px] text-[var(--rl-text-muted)]">
                        Page {diff.citation.pageNumber}/{diff.citation.totalPages}
                      </span>
                    </div>
                    <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)] leading-snug">
                      {diff.title}
                    </div>
                    <div className="mt-0.5 text-[11.5px] text-[var(--rl-text-muted)] leading-snug">
                      {diff.detail}
                    </div>
                  </button>
                );
              })}
            </div>
          </Card>
        )}

        {/* Workbench Split Grid */}
        <div className={`grid gap-4 items-start ${showDocPane ? "xl:grid-cols-[minmax(0,1fr)_360px]" : "grid-cols-1"}`}>
          <Card className="p-4 space-y-4 overflow-hidden">
            {/* Lens Switcher & Action Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--rl-border)]">
              <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5">
                <button
                  type="button"
                  onClick={() => setLens("quotes")}
                  className={`rounded-[4px] px-3 py-1.5 text-[12px] font-bold transition-colors cursor-pointer ${
                    lens === "quotes"
                      ? "bg-[var(--rl-black)] text-white"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  Current Insurer Quotes
                </button>
                <button
                  type="button"
                  onClick={() => setLens("history")}
                  className={`rounded-[4px] px-3 py-1.5 text-[12px] font-bold transition-colors cursor-pointer ${
                    lens === "history"
                      ? "bg-[var(--rl-red)] text-white"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  3-Year History (2023 – 2026)
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setOnlyDifferences((v) => !v)}
                  className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-[12px] font-semibold cursor-pointer ${
                    onlyDifferences
                      ? "border-[var(--rl-red)] bg-[var(--rl-red-light)] text-[var(--rl-red)]"
                      : "border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:bg-[var(--rl-bg)]"
                  }`}
                >
                  <Funnel size={13} weight="bold" />
                  Differences Only
                </button>
                <button
                  type="button"
                  onClick={() => setQuickInputMode((v) => !v)}
                  className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-[12px] font-semibold cursor-pointer ${
                    quickInputMode
                      ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                      : "border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:bg-[var(--rl-bg)]"
                  }`}
                >
                  <PencilSimple size={13} weight="bold" />
                  {quickInputMode ? "Quick Value Input: ON" : "Quick Value Input"}
                </button>
                {hasEdits && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    icon={<ArrowCounterClockwise size={13} weight="bold" />}
                    onClick={resetCasePreview}
                  >
                    Reset Preview Edits
                  </Button>
                )}
              </div>
            </div>

            {/* Section Tabs */}
            <div className="flex flex-wrap gap-1.5">
              {SECTION_TABS.map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setSectionFilter(tab.key)}
                  className={`rounded-[var(--rl-radius-sm)] px-2.5 py-1 text-[12px] font-semibold transition-colors cursor-pointer ${
                    sectionFilter === tab.key
                      ? "bg-[var(--rl-black)] text-white"
                      : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {/* Side-by-Side Comparison Matrix */}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[740px] border-collapse">
                <thead>
                  <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]">
                    <th className="px-3 py-2.5 text-left text-[11.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] w-56">
                      Attribute / Item
                    </th>
                    {columns.map((col) => (
                      <th key={col.id} className="px-3 py-2.5 text-left align-top">
                        <div className="flex items-center justify-between gap-1.5">
                          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">{col.label}</span>
                          {col.tag && (
                            <Badge variant={col.tag === "Current Quote" ? "danger" : col.tag === "Expiring" ? "warning" : "default"}>
                              {col.tag}
                            </Badge>
                          )}
                        </div>
                        <div className="text-[11px] font-medium text-[var(--rl-text-muted)]">
                          {col.subLabel} · {col.periodLabel}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((row) => {
                    const isFocused = focusedRowKey === row.rowKey;
                    const linkedDiff = currentCase.differences.find((d) => d.rowKey === row.rowKey);
                    const citation = row.citation || linkedDiff?.citation || null;
                    return (
                      <tr
                        key={row.rowKey}
                        className={`border-t border-[var(--rl-border)] align-top ${
                          isFocused
                            ? "bg-[var(--rl-red-light)]"
                            : row.hasVariance
                              ? "bg-[#fffafa]"
                              : "bg-[var(--rl-surface)]"
                        }`}
                      >
                        <td className="px-3 py-3">
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <div className="text-[13px] font-semibold text-[var(--rl-text-strong)]">{row.label}</div>
                              {row.varianceNote && (
                                <div className="mt-0.5 text-[11px] font-medium text-[var(--rl-red)]">{row.varianceNote}</div>
                              )}
                            </div>
                            {citation && (
                              <button
                                type="button"
                                title="Inspect cited PDF page"
                                onClick={() => {
                                  setFocusedRowKey(row.rowKey);
                                  setActiveCitation(citation);
                                  setShowDocPane(true);
                                }}
                                className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer shrink-0"
                              >
                                <Eye size={11} weight="bold" />
                                p.{citation.pageNumber}
                              </button>
                            )}
                          </div>
                        </td>
                        {columns.map((col) => {
                          const ck = cellKey(row.rowKey, col.id);
                          const baseVal = row.valuesByColumn[col.id] ?? "—";
                          const currentVal = overrides[ck] ?? baseVal;
                          const edited = Object.prototype.hasOwnProperty.call(overrides, ck);
                          return (
                            <td key={col.id} className="px-3 py-2.5 text-[12.5px] text-[var(--rl-text-strong)]">
                              {quickInputMode ? (
                                <input
                                  type="text"
                                  value={currentVal}
                                  onChange={(e) =>
                                    setOverrides((prev) => ({ ...prev, [ck]: e.target.value }))
                                  }
                                  className={`w-full rounded-[var(--rl-radius-sm)] border px-2 py-1 text-[12px] font-mono ${
                                    edited
                                      ? "border-[var(--rl-red)] bg-white"
                                      : "border-[var(--rl-border)] bg-[var(--rl-bg)]"
                                  }`}
                                />
                              ) : (
                                <div className="space-y-0.5">
                                  <span className={row.hasVariance ? "font-medium" : ""}>{currentVal}</span>
                                  {edited && (
                                    <div className="text-[10px] font-semibold text-[var(--rl-red)]">
                                      Preview edited
                                    </div>
                                  )}
                                </div>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Analyst Comparison Notes */}
            <div className="pt-3 border-t border-[var(--rl-border)] space-y-2">
              <div className="flex items-center justify-between">
                <label className="flex items-center gap-1.5 text-[12.5px] font-bold text-[var(--rl-text-strong)]">
                  <NotePencil size={15} weight="bold" />
                  Internal Analyst Notes (Preview Scratchpad)
                </label>
                <span className="text-[11px] text-[var(--rl-text-muted)]">
                  Persists in DB once final Non-Motor schema is locked
                </span>
              </div>
              <Textarea
                rows={3}
                value={noteValue}
                onChange={(e) =>
                  setAnalystNotes((prev) => ({ ...prev, [currentCase.id]: e.target.value }))
                }
              />
            </div>
          </Card>

          {/* Docked Right Document Citation Pane */}
          {showDocPane && (
            <Card className="p-4 space-y-3 sticky top-4">
              <div className="flex items-center justify-between border-b border-[var(--rl-border)] pb-2.5">
                <div className="flex items-center gap-2">
                  <FilePdf size={18} weight="bold" className="text-[var(--rl-red)]" />
                  <span className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">
                    Document Page Citation
                  </span>
                </div>
                {activeCitation && (
                  <Badge variant="default">
                    p. {activeCitation.pageNumber} / {activeCitation.totalPages}
                  </Badge>
                )}
              </div>

              {activeCitation ? (
                <div className="space-y-3">
                  <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 space-y-1">
                    <div className="text-[11px] font-bold uppercase text-[var(--rl-text-muted)]">Source Document</div>
                    <div className="font-mono text-[12px] font-semibold text-[var(--rl-text-strong)] break-all">
                      {activeCitation.docLabel}
                    </div>
                    <div className="text-[11.5px] text-[var(--rl-text-muted)]">{activeCitation.clauseRef}</div>
                  </div>

                  <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)] bg-[var(--rl-surface)] p-3.5 space-y-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase text-[var(--rl-red)]">
                      <CheckCircle size={13} weight="fill" />
                      Extracted Schedule Excerpt
                    </div>
                    <p className="text-[12.5px] leading-relaxed text-[var(--rl-text-strong)]">
                      &ldquo;{activeCitation.excerpt}&rdquo;
                    </p>
                  </div>

                  <p className="text-[11.5px] text-[var(--rl-text-muted)]">
                    In the full Non-Motor backend phase, this pane embeds the actual 30+ page PDF viewer and auto-scrolls directly to page {activeCitation.pageNumber}.
                  </p>
                </div>
              ) : (
                <div className="py-8 text-center text-[12.5px] text-[var(--rl-text-muted)]">
                  Select a flagged alert or page badge (<code className="font-mono">p.14</code>) to inspect its exact clause citation.
                </div>
              )}
            </Card>
          )}
        </div>
      </section>
    </AppShell>
  );
}
