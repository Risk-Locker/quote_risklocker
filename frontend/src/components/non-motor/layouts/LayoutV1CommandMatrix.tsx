"use client";

import { useMemo, useRef, useState } from "react";
import {
  ArrowsClockwise,
  CheckCircle,
  CloudArrowUp,
  Eye,
  FilePdf,
  Funnel,
  Robot,
  Sparkle,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { NonMotorAnalysisPanel } from "../NonMotorAnalysisPanel";
import { NonMotorChatPanel } from "../NonMotorChatPanel";
import { NonMotorPdfDrawer } from "../NonMotorPdfDrawer";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorAlignedRow,
  type NonMotorSlotKey,
  type WorkspaceLayoutProps,
} from "../types";

export function LayoutV1CommandMatrix(props: WorkspaceLayoutProps) {
  const {
    session,
    sampleMode,
    uploadingSlot,
    extractingSlot,
    removingSlot,
    runningCompare,
    inspectedSlot,
    inspectedPage,
    drawerOpen,
    focusedLabel,
    onFocusLabel,
    onUploadFile,
    onTriggerExtract,
    onRemoveDocument,
    onRunCompare,
    onInspectPage,
    onSelectSlot,
    onCloseDrawer,
  } = props;

  const [filterTab, setFilterTab] = useState<"all" | "diffs" | "not_found" | "clauses">("all");
  const [rightTab, setRightTab] = useState<"analysis" | "chat">("analysis");
  const fileRefs = useRef<Record<NonMotorSlotKey, HTMLInputElement | null>>({
    existing_policy: null,
    renewal_quotation: null,
    renewal_policy: null,
  });

  const aiComp = session.comparison_summary?.ai_comparison || null;
  const fallbackRows: NonMotorAlignedRow[] = useMemo(() => {
    if (aiComp?.aligned_rows?.length) return aiComp.aligned_rows;
    return (session.comparison_summary?.field_diffs || []).map((r) => ({
      section: r.section,
      label: r.label,
      values: r.values,
      status: r.changed ? "changed" : "unchanged",
      citations: [],
    }));
  }, [aiComp, session.comparison_summary]);

  const visibleRows = useMemo(() => {
    if (filterTab === "diffs") return fallbackRows.filter((r) => r.status !== "unchanged");
    if (filterTab === "not_found") return fallbackRows.filter((r) => r.status === "not_found");
    return fallbackRows;
  }, [fallbackRows, filterTab]);

  const diffCount = fallbackRows.filter((r) => r.status !== "unchanged").length;
  const notFoundCount =
    (aiComp?.missing_or_not_found?.length ?? 0) +
    fallbackRows.filter((r) => r.status === "not_found").length;

  return (
    <div className="space-y-4">
      {/* Top 3-Slot Compact Upload Dock */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {SLOT_ORDER.map((slot) => {
          const meta = SLOT_META[slot];
          const doc = session.documents[slot];
          const isUploading = uploadingSlot === slot;
          const isExtracting = doc?.extraction_status === "extracting" || extractingSlot === slot;
          return (
            <div
              key={slot}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (!sampleMode && e.dataTransfer.files?.[0]) onUploadFile(slot, e.dataTransfer.files[0]);
              }}
              className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden"
            >
              <div className={`h-1 w-full ${meta.accentBar}`} />
              <div className="p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="font-mono text-[10.5px] font-bold text-[var(--rl-text-muted)]">
                      {meta.step}
                    </span>
                    <span className="text-[13.5px] font-bold text-[var(--rl-text-strong)] truncate">
                      {meta.label}
                    </span>
                  </div>
                  {doc ? (
                    <Badge
                      variant={
                        doc.extraction_status === "ready"
                          ? "success"
                          : doc.extraction_status === "failed"
                            ? "danger"
                            : doc.extraction_status === "extracting"
                              ? "warning"
                              : "default"
                      }
                    >
                      {doc.extraction_status === "ready" ? `${doc.page_count}p Ready` : doc.extraction_status}
                    </Badge>
                  ) : (
                    <Badge variant="info">Empty</Badge>
                  )}
                </div>

                <input
                  ref={(el) => {
                    fileRefs.current[slot] = el;
                  }}
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.[0]) onUploadFile(slot, e.target.files[0]);
                    e.target.value = "";
                  }}
                />

                {isUploading ? (
                  <div className="flex items-center gap-2 text-[12px] text-[var(--rl-text-muted)] py-1.5">
                    <Spinner size={14} /> Uploading PDF…
                  </div>
                ) : !doc ? (
                  <button
                    type="button"
                    disabled={sampleMode}
                    onClick={() => fileRefs.current[slot]?.click()}
                    className="w-full flex items-center justify-center gap-2 rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/60 py-2.5 text-[12px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <CloudArrowUp size={15} weight="bold" />
                    Drop or Upload {meta.shortLabel} PDF
                  </button>
                ) : (
                  <div className="space-y-2">
                    <div className="flex items-center gap-1.5 text-[12px] text-[var(--rl-text-strong)] truncate">
                      <FilePdf size={14} weight="fill" className="text-[var(--rl-red)] shrink-0" />
                      <span className="truncate font-medium" title={doc.original_filename}>
                        {doc.original_filename}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {!sampleMode && (
                        <>
                          <Button
                            size="sm"
                            variant="secondary"
                            icon={<Eye size={12} weight="bold" />}
                            onClick={() => onInspectPage(slot, 1)}
                          >
                            PDF
                          </Button>
                          <Button
                            size="sm"
                            variant={doc.extraction_status === "ready" ? "secondary" : "primary"}
                            loading={isExtracting}
                            icon={<Sparkle size={12} weight="bold" />}
                            onClick={() => onTriggerExtract(slot)}
                          >
                            {doc.extraction_status === "ready" ? "Re-Extract" : "Extract"}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={isExtracting}
                            icon={<ArrowsClockwise size={12} weight="bold" />}
                            onClick={() => fileRefs.current[slot]?.click()}
                          >
                            Swap
                          </Button>
                          <button
                            type="button"
                            disabled={isExtracting || removingSlot === slot}
                            onClick={() => onRemoveDocument(slot)}
                            className="ml-auto rounded p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-red-light)] hover:text-[var(--rl-red)] cursor-pointer"
                            title="Remove PDF"
                          >
                            <Trash size={13} weight="bold" />
                          </button>
                        </>
                      )}
                      {sampleMode && (
                        <span className="text-[11px] text-[var(--rl-text-muted)] font-mono">
                          Sample Preview · {doc.page_count}p
                        </span>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Main Split: 68% Central Aligned Matrix | 32% Docked AI Analyst & Chat */}
      <div className={`grid gap-4 items-start ${drawerOpen ? "xl:grid-cols-[minmax(0,1fr)_340px_400px]" : "xl:grid-cols-[minmax(0,1fr)_360px]"}`}>
        {/* Left: Matrix */}
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--rl-border)] px-4 py-2.5 bg-[var(--rl-bg)]/50">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { id: "all", label: `All Rows (${fallbackRows.length})` },
                  { id: "diffs", label: `Differences (${diffCount})` },
                  { id: "clauses", label: "Clauses & Perils" },
                  { id: "not_found", label: `Not Found (${notFoundCount})` },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilterTab(tab.id)}
                  className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] px-2.5 py-1 text-[12px] font-semibold cursor-pointer transition-colors ${
                    filterTab === tab.id
                      ? "bg-[var(--rl-black)] text-white"
                      : "border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:border-[var(--rl-black)]"
                  }`}
                >
                  {tab.id === "diffs" && <Funnel size={12} weight="bold" />}
                  {tab.label}
                </button>
              ))}
            </div>
            {focusedLabel && (
              <button
                type="button"
                onClick={() => onFocusLabel(null)}
                className="text-[11px] font-semibold text-[var(--rl-red)] hover:underline cursor-pointer"
              >
                Clear highlight ({focusedLabel})
              </button>
            )}
          </div>

          {session.ready_count < 2 ? (
            <div className="p-10 text-center space-y-2">
              <div className="text-[15px] font-bold text-[var(--rl-text-strong)]">
                Upload &amp; Extract at least 2 PDFs above
              </div>
              <p className="text-[13px] text-[var(--rl-text-muted)] max-w-md mx-auto">
                Once 2+ documents are extracted, every field, sum insured, deductible, peril, and warranty aligns row-by-row here automatically.
              </p>
            </div>
          ) : filterTab === "clauses" ? (
            <div className="p-4 space-y-4">
              {!aiComp ? (
                <div className="p-6 text-center text-[13px] text-[var(--rl-text-muted)]">
                  Click <strong>Run AI</strong> on the right panel to generate semantic clause &amp; peril diffs.
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap gap-2">
                    <Badge variant="success">
                      <CheckCircle size={12} weight="fill" className="mr-1" />
                      {aiComp.clause_and_peril_diff.matched_count} Identical
                    </Badge>
                    <Badge variant="danger">
                      {aiComp.clause_and_peril_diff.omitted.length} Omitted
                    </Badge>
                    <Badge variant="warning">
                      {aiComp.clause_and_peril_diff.added.length} Added
                    </Badge>
                    <Badge variant="info">
                      {aiComp.clause_and_peril_diff.equivalent_variants.length} Code Variants
                    </Badge>
                  </div>
                  <div className="grid gap-3 md:grid-cols-2">
                    <div className="space-y-2">
                      <div className="text-[11.5px] font-bold uppercase text-[var(--rl-red)]">
                        Omitted / Dropped ({aiComp.clause_and_peril_diff.omitted.length})
                      </div>
                      {aiComp.clause_and_peril_diff.omitted.length === 0 ? (
                        <p className="text-[12px] text-[var(--rl-text-muted)]">None omitted.</p>
                      ) : (
                        aiComp.clause_and_peril_diff.omitted.map((c, i) => (
                          <div key={i} className="rounded border border-[var(--rl-red)]/30 bg-[var(--rl-red-light)] p-2.5 text-[12px] space-y-1">
                            <div className="font-bold text-[var(--rl-text-strong)]">
                              {c.code ? `[${c.code}] ` : ""}{c.title}
                            </div>
                            {c.impact && <div className="text-[11.5px] text-[var(--rl-text)]">{c.impact}</div>}
                          </div>
                        ))
                      )}
                    </div>
                    <div className="space-y-2">
                      <div className="text-[11.5px] font-bold uppercase text-[var(--rl-warning)]">
                        Added in Renewal ({aiComp.clause_and_peril_diff.added.length})
                      </div>
                      {aiComp.clause_and_peril_diff.added.length === 0 ? (
                        <p className="text-[12px] text-[var(--rl-text-muted)]">None added.</p>
                      ) : (
                        aiComp.clause_and_peril_diff.added.map((c, i) => (
                          <div key={i} className="rounded border border-amber-300 bg-amber-50/70 p-2.5 text-[12px] space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-bold text-[var(--rl-text-strong)]">
                                {c.code ? `[${c.code}] ` : ""}{c.title}
                              </span>
                              {c.slot && c.page_number && !sampleMode && (
                                <button
                                  type="button"
                                  onClick={() => onInspectPage(c.slot!, c.page_number!)}
                                  className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10px] cursor-pointer"
                                >
                                  p.{c.page_number}
                                </button>
                              )}
                            </div>
                            {c.impact && <div className="text-[11.5px] text-[var(--rl-text)]">{c.impact}</div>}
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          ) : filterTab === "not_found" && aiComp?.missing_or_not_found?.length ? (
            <div className="p-4 space-y-2.5">
              {aiComp.missing_or_not_found.map((m, i) => (
                <div key={i} className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3 space-y-1">
                  <div className="flex items-center gap-1.5 text-[13px] font-bold text-[var(--rl-text-strong)]">
                    <WarningCircle size={15} weight="fill" className="text-[var(--rl-warning)]" />
                    {m.item}
                  </div>
                  <p className="text-[12px] text-[var(--rl-text-muted)]">{m.note}</p>
                </div>
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] border-collapse">
                <thead>
                  <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]">
                    <th className="px-3.5 py-2 text-left text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] w-44">
                      Attribute
                    </th>
                    {SLOT_ORDER.map((slot) => (
                      <th key={slot} className="px-3.5 py-2 text-left text-[12px] font-bold text-[var(--rl-text-strong)]">
                        {SLOT_META[slot].step} {SLOT_META[slot].shortLabel}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((row) => {
                    const isFocused = Boolean(focusedLabel && row.label.toLowerCase().includes(focusedLabel.toLowerCase()));
                    const rowBg = isFocused
                      ? "bg-amber-100/80 ring-1 ring-inset ring-amber-400"
                      : row.status === "risk"
                        ? "bg-[var(--rl-red-light)]/55"
                        : row.status === "changed" || row.status === "not_found"
                          ? "bg-amber-50/45"
                          : "bg-[var(--rl-surface)]";
                    return (
                      <tr key={row.label} className={`border-t border-[var(--rl-border)] align-top ${rowBg}`}>
                        <td className="px-3.5 py-2.5 text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
                          <div>{row.label}</div>
                          {row.note && (
                            <div className="text-[11px] font-normal text-[var(--rl-text-muted)] mt-0.5">{row.note}</div>
                          )}
                        </td>
                        {SLOT_ORDER.map((slot) => {
                          const cit = row.citations?.find((c) => c.slot === slot);
                          return (
                            <td key={slot} className="px-3.5 py-2.5 text-[12.5px] text-[var(--rl-text-strong)] break-words">
                              <div className="flex items-start justify-between gap-1.5">
                                <span>{row.values[slot] || <span className="text-[var(--rl-text-muted)]">—</span>}</span>
                                {cit && !sampleMode && (
                                  <button
                                    type="button"
                                    onClick={() => onInspectPage(slot, cit.page_number)}
                                    className="rounded border border-[var(--rl-border)] bg-white px-1 py-0.5 font-mono text-[10px] shrink-0 cursor-pointer hover:border-[var(--rl-black)]"
                                  >
                                    p.{cit.page_number}
                                  </button>
                                )}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Right Sticky Rail: AI Analyst | Session Chat */}
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden xl:sticky xl:top-4 xl:max-h-[calc(100vh-110px)] flex flex-col">
          <div className="grid grid-cols-2 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-1 gap-1">
            <button
              type="button"
              onClick={() => setRightTab("analysis")}
              className={`inline-flex items-center justify-center gap-1.5 rounded-[var(--rl-radius-sm)] py-1.5 text-[12px] font-bold cursor-pointer transition-colors ${
                rightTab === "analysis" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <Sparkle size={13} weight="bold" />
              AI Analysis
            </button>
            <button
              type="button"
              onClick={() => setRightTab("chat")}
              className={`inline-flex items-center justify-center gap-1.5 rounded-[var(--rl-radius-sm)] py-1.5 text-[12px] font-bold cursor-pointer transition-colors ${
                rightTab === "chat" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <Robot size={13} weight="bold" />
              AI Chat
            </button>
          </div>
          <div className="overflow-y-auto flex-1">
            {rightTab === "analysis" ? (
              <NonMotorAnalysisPanel
                session={session}
                sampleMode={sampleMode}
                runningCompare={runningCompare}
                onRunCompare={onRunCompare}
                onFocusLabel={onFocusLabel}
                onInspectPage={onInspectPage}
              />
            ) : (
              <NonMotorChatPanel
                sessionId={session.id}
                sampleMode={sampleMode}
                readyCount={session.ready_count}
                onInspectPage={onInspectPage}
              />
            )}
          </div>
        </div>

        {drawerOpen && !sampleMode && (
          <NonMotorPdfDrawer
            sessionId={session.id}
            documents={session.documents}
            activeSlot={inspectedSlot}
            pageNumber={inspectedPage}
            onSelectSlot={onSelectSlot}
            onClose={onCloseDrawer}
          />
        )}
      </div>
    </div>
  );
}
