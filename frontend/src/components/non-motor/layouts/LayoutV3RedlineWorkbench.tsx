"use client";

import { useRef, useState } from "react";
import {
  CloudArrowUp,
  Eye,
  FilePdf,
  Question,
  Robot,
  Sparkle,
  Swap,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { NonMotorChatPanel } from "../NonMotorChatPanel";
import { NonMotorPdfDrawer } from "../NonMotorPdfDrawer";
import { SLOT_META, SLOT_ORDER, type NonMotorSlotKey, type WorkspaceLayoutProps } from "../types";

export function LayoutV3RedlineWorkbench(props: WorkspaceLayoutProps) {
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
    onUploadFile,
    onTriggerExtract,
    onRemoveDocument,
    onRunCompare,
    onInspectPage,
    onSelectSlot,
    onCloseDrawer,
  } = props;

  const [rightPane, setRightPane] = useState<"chat" | "pdf">("chat");
  const fileRefs = useRef<Record<NonMotorSlotKey, HTMLInputElement | null>>({
    existing_policy: null,
    renewal_quotation: null,
    renewal_policy: null,
  });

  const aiComp = session.comparison_summary?.ai_comparison || null;
  const activeRight = drawerOpen && !sampleMode ? "pdf" : rightPane;
  const changedRows = (aiComp?.aligned_rows || []).filter((r) => r.status !== "unchanged");

  return (
    <div className="grid gap-4 items-start xl:grid-cols-[260px_minmax(0,1fr)_360px]">
      {/* Left Rail: Sources & Section Outline (NotebookLM style) */}
      <aside className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-3.5 shadow-card space-y-4 xl:sticky xl:top-4">
        <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
          Session Sources (3 Slots)
        </div>
        <div className="space-y-2.5">
          {SLOT_ORDER.map((slot) => {
            const meta = SLOT_META[slot];
            const doc = session.documents[slot];
            const isExtracting = doc?.extraction_status === "extracting" || extractingSlot === slot;
            return (
              <div
                key={slot}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (!sampleMode && e.dataTransfer.files?.[0]) onUploadFile(slot, e.dataTransfer.files[0]);
                }}
                className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 space-y-2"
              >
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
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-[12px] font-bold text-[var(--rl-text-strong)]">
                    {meta.step} {meta.shortLabel}
                  </span>
                  {doc ? (
                    <span className="font-mono text-[10.5px] text-[var(--rl-text-muted)]">{doc.page_count}p</span>
                  ) : null}
                </div>

                {uploadingSlot === slot ? (
                  <div className="flex items-center gap-1.5 text-[11.5px] text-[var(--rl-text-muted)]">
                    <Spinner size={12} /> Uploading…
                  </div>
                ) : !doc ? (
                  <button
                    type="button"
                    disabled={sampleMode}
                    onClick={() => fileRefs.current[slot]?.click()}
                    className="w-full flex items-center justify-center gap-1.5 rounded border border-dashed border-[var(--rl-border)] bg-white py-2 text-[11.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer disabled:opacity-50"
                  >
                    <CloudArrowUp size={13} weight="bold" /> Upload PDF
                  </button>
                ) : (
                  <>
                    <div className="flex items-center gap-1.5 text-[11.5px] text-[var(--rl-text-strong)] truncate">
                      <FilePdf size={13} weight="fill" className="text-[var(--rl-red)] shrink-0" />
                      <span className="truncate">{doc.original_filename}</span>
                    </div>
                    {!sampleMode && (
                      <div className="flex items-center gap-1">
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => {
                            onInspectPage(slot, 1);
                            setRightPane("pdf");
                          }}
                        >
                          View
                        </Button>
                        <Button
                          size="sm"
                          variant={doc.extraction_status === "ready" ? "secondary" : "primary"}
                          loading={isExtracting}
                          onClick={() => onTriggerExtract(slot)}
                        >
                          {doc.extraction_status === "ready" ? "Re-run" : "Extract"}
                        </Button>
                        <button
                          type="button"
                          disabled={removingSlot === slot}
                          onClick={() => onRemoveDocument(slot)}
                          className="ml-auto rounded p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"
                        >
                          <Trash size={12} weight="bold" />
                        </button>
                      </div>
                    )}
                  </>
                )}
              </div>
            );
          })}
        </div>

        <div className="pt-2 border-t border-[var(--rl-border)] space-y-1">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] pb-1">
            Audit Sections
          </div>
          <a href="#v3-brief" className="block rounded px-2 py-1 text-[12px] font-medium hover:bg-[var(--rl-bg)]">
            • AI Executive Brief
          </a>
          <a href="#v3-redlines" className="block rounded px-2 py-1 text-[12px] font-medium hover:bg-[var(--rl-bg)]">
            • Redline Changes ({changedRows.length})
          </a>
          <a href="#v3-clauses" className="block rounded px-2 py-1 text-[12px] font-medium hover:bg-[var(--rl-bg)]">
            • Clauses &amp; Perils Diff
          </a>
          <a href="#v3-missing" className="block rounded px-2 py-1 text-[12px] font-medium hover:bg-[var(--rl-bg)]">
            • Not Found / Missing ({aiComp?.missing_or_not_found?.length ?? 0})
          </a>
        </div>
      </aside>

      {/* Center Canvas: Editorial Brief + Legal Redlines + Not Found */}
      <div className="space-y-4">
        <div id="v3-brief" className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkle size={17} weight="fill" className="text-[var(--rl-red)]" />
              <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                AI Renewal Analysis &amp; Redline Brief
              </h2>
            </div>
            {!sampleMode && session.ready_count >= 2 && (
              <Button size="sm" variant="secondary" loading={runningCompare} onClick={onRunCompare}>
                {aiComp ? "Refresh Brief" : "Generate Brief"}
              </Button>
            )}
          </div>
          <p className="text-[13.5px] text-[var(--rl-text-strong)] leading-relaxed">
            {aiComp?.executive_verdict ||
              "Upload and extract at least 2 documents on the left rail to generate a clause-by-clause redline brief."}
          </p>
          {aiComp && aiComp.crucial_findings.length > 0 && (
            <div className="grid gap-2 sm:grid-cols-2 pt-1">
              {aiComp.crucial_findings.map((f) => (
                <div
                  key={f.id}
                  className={`rounded-[var(--rl-radius-sm)] border p-3 text-[12px] space-y-1 ${
                    f.severity === "critical"
                      ? "border-[var(--rl-red)]/40 bg-[var(--rl-red-light)]/70"
                      : "border-amber-300 bg-amber-50/70"
                  }`}
                >
                  <div className="font-bold text-[var(--rl-text-strong)]">{f.title}</div>
                  <div className="text-[var(--rl-text)]">{f.detail}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Redline Before/After Cards */}
        <div id="v3-redlines" className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-card space-y-3">
          <h3 className="text-[14px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Redline Field Shifts ({changedRows.length})
          </h3>
          {changedRows.length === 0 ? (
            <p className="text-[13px] text-[var(--rl-text-muted)]">
              No changed schedule fields detected yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {changedRows.map((row) => {
                const beforeVal = row.values.existing_policy || "—";
                const afterVal = row.values.renewal_policy || row.values.renewal_quotation || "—";
                return (
                  <div key={row.label} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] overflow-hidden">
                    <div className="flex items-center justify-between gap-2 bg-[var(--rl-bg)] px-3 py-1.5 text-[12px] font-bold text-[var(--rl-text-strong)]">
                      <span>{row.label}</span>
                      <div className="flex items-center gap-1.5">
                        <Badge variant={row.status === "risk" ? "danger" : "warning"}>{row.status}</Badge>
                        {!sampleMode &&
                          row.citations?.map((c, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => {
                                onInspectPage(c.slot, c.page_number);
                                setRightPane("pdf");
                              }}
                              className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10px] cursor-pointer"
                            >
                              {SLOT_META[c.slot]?.shortLabel} p.{c.page_number}
                            </button>
                          ))}
                      </div>
                    </div>
                    <div className="grid sm:grid-cols-2 divide-y sm:divide-y-0 sm:divide-x divide-[var(--rl-border)] text-[12.5px]">
                      <div className="bg-[var(--rl-red-light)]/45 p-3 space-y-1">
                        <div className="font-mono text-[10.5px] font-bold text-[var(--rl-red)]">− BEFORE (EXISTING)</div>
                        <div className="text-[var(--rl-text-strong)]">{beforeVal}</div>
                      </div>
                      <div className="bg-[var(--rl-success-light)]/60 p-3 space-y-1">
                        <div className="font-mono text-[10.5px] font-bold text-[var(--rl-success)]">+ AFTER (RENEWAL)</div>
                        <div className="text-[var(--rl-text-strong)]">{afterVal}</div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Clauses & Not Found */}
        <div id="v3-clauses" className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-card space-y-3">
          <h3 className="text-[14px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Clauses &amp; Endorsements Diff
          </h3>
          {aiComp ? (
            <div className="space-y-2.5 text-[12.5px]">
              {aiComp.clause_and_peril_diff.omitted.map((c, i) => (
                <div key={`om-${i}`} className="rounded border border-[var(--rl-red)]/35 bg-[var(--rl-red-light)] px-3 py-2">
                  <strong className="text-[var(--rl-red)]">− OMITTED:</strong> {c.code ? `[${c.code}] ` : ""}{c.title}
                </div>
              ))}
              {aiComp.clause_and_peril_diff.added.map((c, i) => (
                <div key={`ad-${i}`} className="rounded border border-amber-300 bg-amber-50/70 px-3 py-2">
                  <strong className="text-amber-800">+ ADDED:</strong> {c.code ? `[${c.code}] ` : ""}{c.title}
                </div>
              ))}
              {aiComp.clause_and_peril_diff.equivalent_variants.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  <span className="inline-flex items-center gap-1 text-[11.5px] text-[var(--rl-text-muted)] mr-1">
                    <Swap size={13} weight="bold" /> Equivalent code variants:
                  </span>
                  {aiComp.clause_and_peril_diff.equivalent_variants.map((v, i) => (
                    <Badge key={i} variant="info">
                      {v.base_ref} ↔ {v.target_ref}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <p className="text-[12.5px] text-[var(--rl-text-muted)]">Run AI analysis to compare clauses semantically.</p>
          )}
        </div>

        <div id="v3-missing" className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-card space-y-2.5">
          <div className="flex items-center gap-1.5 text-[13px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            <Question size={15} weight="bold" />
            Not Found / Missing Audit
          </div>
          {aiComp?.missing_or_not_found?.length ? (
            <div className="space-y-2">
              {aiComp.missing_or_not_found.map((m, i) => (
                <div key={i} className="flex items-start gap-2 rounded border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 text-[12px]">
                  <WarningCircle size={15} weight="fill" className="text-[var(--rl-warning)] shrink-0 mt-0.5" />
                  <div>
                    <div className="font-bold text-[var(--rl-text-strong)]">{m.item}</div>
                    <div className="text-[var(--rl-text-muted)]">{m.note}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[12.5px] text-[var(--rl-text-muted)]">No missing items flagged.</p>
          )}
        </div>
      </div>

      {/* Right Pane: Tabbed AI Chat | Live PDF */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-110px)] flex flex-col">
        <div className="grid grid-cols-2 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-1 gap-1">
          <button
            type="button"
            onClick={() => {
              if (drawerOpen) onCloseDrawer();
              setRightPane("chat");
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-[var(--rl-radius-sm)] py-1.5 text-[12px] font-bold cursor-pointer ${
              activeRight === "chat" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
            }`}
          >
            <Robot size={13} weight="bold" /> AI Chat
          </button>
          <button
            type="button"
            disabled={sampleMode}
            onClick={() => {
              onInspectPage(inspectedSlot, inspectedPage);
              setRightPane("pdf");
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-[var(--rl-radius-sm)] py-1.5 text-[12px] font-bold cursor-pointer disabled:opacity-45 ${
              activeRight === "pdf" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
            }`}
          >
            <Eye size={13} weight="bold" /> Live PDF
          </button>
        </div>

        <div className="flex-1 overflow-y-auto">
          {activeRight === "pdf" && !sampleMode ? (
            <NonMotorPdfDrawer
              sessionId={session.id}
              documents={session.documents}
              activeSlot={inspectedSlot}
              pageNumber={inspectedPage}
              onSelectSlot={onSelectSlot}
              onClose={() => {
                onCloseDrawer();
                setRightPane("chat");
              }}
            />
          ) : (
            <NonMotorChatPanel
              sessionId={session.id}
              sampleMode={sampleMode}
              readyCount={session.ready_count}
              onInspectPage={(s, p) => {
                onInspectPage(s, p);
                setRightPane("pdf");
              }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
