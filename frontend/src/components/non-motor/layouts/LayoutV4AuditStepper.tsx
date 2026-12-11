"use client";

import { useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  CloudArrowUp,
  Eye,
  Robot,
  Sparkle,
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

export function LayoutV4AuditStepper(props: WorkspaceLayoutProps) {
  const {
    session,
    sampleMode,
    uploadingSlot,
    extractingSlot,
    removingSlot: _removingSlot,
    runningCompare,
    inspectedSlot,
    inspectedPage,
    drawerOpen,
    onFocusLabel,
    onUploadFile,
    onTriggerExtract,
    onRunCompare,
    onInspectPage,
    onSelectSlot,
    onCloseDrawer,
  } = props;

  void _removingSlot;

  const [stage, setStage] = useState<"step_a" | "step_b" | "all">("step_a");
  const [rightTab, setRightTab] = useState<"analysis" | "chat" | "pdf">("analysis");
  const fileRefs = useRef<Record<NonMotorSlotKey, HTMLInputElement | null>>({
    existing_policy: null,
    renewal_quotation: null,
    renewal_policy: null,
  });

  const activeRight = drawerOpen && !sampleMode ? "pdf" : rightTab;

  const visibleSlots: NonMotorSlotKey[] =
    stage === "step_a"
      ? ["existing_policy", "renewal_quotation"]
      : stage === "step_b"
        ? ["renewal_quotation", "renewal_policy"]
        : SLOT_ORDER;

  const aiComp = session.comparison_summary?.ai_comparison || null;
  const rows: NonMotorAlignedRow[] = useMemo(() => {
    if (aiComp?.aligned_rows?.length) return aiComp.aligned_rows;
    return (session.comparison_summary?.field_diffs || []).map((r) => ({
      section: r.section,
      label: r.label,
      values: r.values,
      status: r.changed ? "changed" : "unchanged",
      citations: [],
    }));
  }, [aiComp, session.comparison_summary]);

  return (
    <div className="space-y-4">
      {/* Interactive Journey Stepper */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            Renewal Audit Journey
          </div>
          <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5">
            <button
              type="button"
              onClick={() => setStage("step_a")}
              className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer ${
                stage === "step_a" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
              }`}
            >
              Step A: Existing → Quote
            </button>
            <button
              type="button"
              onClick={() => setStage("step_b")}
              className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer ${
                stage === "step_b" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
              }`}
            >
              Step B: Quote → Policy
            </button>
            <button
              type="button"
              onClick={() => setStage("all")}
              className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer ${
                stage === "all" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
              }`}
            >
              All 3 Overview
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-[1fr_auto_1fr_auto_1fr] items-center gap-2">
          {SLOT_ORDER.map((slot, idx) => {
            const meta = SLOT_META[slot];
            const doc = session.documents[slot];
            const isHighlighted = visibleSlots.includes(slot);
            const isExtracting = doc?.extraction_status === "extracting" || extractingSlot === slot;
            return (
              <div key={slot} className="contents">
                <div
                  className={`rounded-[var(--rl-radius-sm)] border p-3 transition-all ${
                    isHighlighted
                      ? "border-[var(--rl-black)] bg-[var(--rl-surface)] shadow-sm"
                      : "border-[var(--rl-border)] bg-[var(--rl-bg)]/50 opacity-75"
                  }`}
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
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">
                      {meta.step} · {meta.label}
                    </span>
                    <Badge variant={doc?.extraction_status === "ready" ? "success" : doc ? "default" : "info"}>
                      {doc ? `${doc.page_count}p` : "Empty"}
                    </Badge>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    {uploadingSlot === slot ? (
                      <span className="inline-flex items-center gap-1 text-[11.5px] text-[var(--rl-text-muted)]">
                        <Spinner size={12} /> Uploading…
                      </span>
                    ) : !doc ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={sampleMode}
                        icon={<CloudArrowUp size={12} weight="bold" />}
                        onClick={() => fileRefs.current[slot]?.click()}
                      >
                        Upload PDF
                      </Button>
                    ) : (
                      <>
                        <span className="text-[11px] text-[var(--rl-text-muted)] truncate max-w-[140px]">
                          {doc.original_filename}
                        </span>
                        {!sampleMode && (
                          <Button
                            size="sm"
                            variant={doc.extraction_status === "ready" ? "ghost" : "primary"}
                            loading={isExtracting}
                            onClick={() => onTriggerExtract(slot)}
                          >
                            {doc.extraction_status === "ready" ? "Re-run" : "Extract"}
                          </Button>
                        )}
                      </>
                    )}
                  </div>
                </div>
                {idx < 2 && <ArrowRight size={16} weight="bold" className="hidden md:block text-[var(--rl-text-muted)] mx-auto" />}
              </div>
            );
          })}
        </div>
      </div>

      {/* Main Split: 62% Spacious 2-Way Comparison | 38% AI Findings / Chat / PDF */}
      <div className="grid gap-4 items-start xl:grid-cols-[minmax(0,1fr)_390px]">
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden">
          <div className="border-b border-[var(--rl-border)] px-4 py-3 bg-[var(--rl-bg)]/50 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-[15px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                {stage === "step_a"
                  ? "Step A: Existing Policy vs. Renewal Quotation"
                  : stage === "step_b"
                    ? "Step B: Renewal Quotation vs. Issued Renewal Policy"
                    : "All 3 Documents Overview"}
              </h2>
              <p className="text-[12px] text-[var(--rl-text-muted)]">
                Spacious comparison focused strictly on the active renewal step.
              </p>
            </div>
          </div>

          {session.ready_count < 2 ? (
            <div className="p-10 text-center text-[13px] text-[var(--rl-text-muted)]">
              Upload and extract at least 2 documents in the stepper above to inspect side-by-side differences.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse">
                <thead>
                  <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]">
                    <th className="px-4 py-2.5 text-left text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] w-48">
                      Attribute
                    </th>
                    {visibleSlots.map((slot) => (
                      <th key={slot} className="px-4 py-2.5 text-left text-[12.5px] font-bold text-[var(--rl-text-strong)]">
                        {SLOT_META[slot].step} {SLOT_META[slot].label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.label}
                      className={`border-t border-[var(--rl-border)] align-top ${
                        row.status === "risk"
                          ? "bg-[var(--rl-red-light)]/55"
                          : row.status !== "unchanged"
                            ? "bg-amber-50/45"
                            : "bg-[var(--rl-surface)]"
                      }`}
                    >
                      <td className="px-4 py-3 text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
                        <div>{row.label}</div>
                        {row.note && <div className="text-[11px] font-normal text-[var(--rl-text-muted)]">{row.note}</div>}
                      </td>
                      {visibleSlots.map((slot) => (
                        <td key={slot} className="px-4 py-3 text-[13px] text-[var(--rl-text-strong)] leading-snug">
                          {row.values[slot] || <span className="text-[var(--rl-text-muted)]">—</span>}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Right 38%: Findings | Chat | PDF */}
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-hidden xl:sticky xl:top-4 xl:h-[calc(100vh-110px)] flex flex-col">
          <div className="grid grid-cols-3 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-1 gap-1">
            <button
              type="button"
              onClick={() => {
                if (drawerOpen) onCloseDrawer();
                setRightTab("analysis");
              }}
              className={`inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] py-1.5 text-[11.5px] font-bold cursor-pointer ${
                activeRight === "analysis" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
              }`}
            >
              <Sparkle size={12} weight="bold" /> Findings
            </button>
            <button
              type="button"
              onClick={() => {
                if (drawerOpen) onCloseDrawer();
                setRightTab("chat");
              }}
              className={`inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] py-1.5 text-[11.5px] font-bold cursor-pointer ${
                activeRight === "chat" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
              }`}
            >
              <Robot size={12} weight="bold" /> Chat
            </button>
            <button
              type="button"
              disabled={sampleMode}
              onClick={() => {
                onInspectPage(inspectedSlot, inspectedPage);
                setRightTab("pdf");
              }}
              className={`inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] py-1.5 text-[11.5px] font-bold cursor-pointer disabled:opacity-45 ${
                activeRight === "pdf" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"
              }`}
            >
              <Eye size={12} weight="bold" /> PDF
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
                  setRightTab("analysis");
                }}
              />
            ) : activeRight === "chat" ? (
              <NonMotorChatPanel
                sessionId={session.id}
                sampleMode={sampleMode}
                readyCount={session.ready_count}
                onInspectPage={(s, p) => {
                  onInspectPage(s, p);
                  setRightTab("pdf");
                }}
              />
            ) : (
              <NonMotorAnalysisPanel
                session={session}
                sampleMode={sampleMode}
                runningCompare={runningCompare}
                onRunCompare={onRunCompare}
                onFocusLabel={onFocusLabel}
                onInspectPage={(s, p) => {
                  onInspectPage(s, p);
                  setRightTab("pdf");
                }}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
