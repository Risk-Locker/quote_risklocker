"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowsInSimple, ArrowsOutSimple, Cpu, FilePdf, NotePencil, Robot, Sparkle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import {
  LAYOUT_OPTIONS,
  SLOT_META,
  SLOT_ORDER,
  type NonMotorCheckPair,
  type NonMotorIssueSortMode,
  type NonMotorLayoutVariant,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "../types";
import { CopyIssuesButton } from "./CopyIssuesButton";
import { countPairMismatches, resolveActiveCheckPair } from "./pair-summary-utils";
import { ToolbarIdentityGroup } from "./ToolbarIdentityGroup";
import { ToolbarOverflowMenu } from "./ToolbarOverflowMenu";
import type { NonMotorDockPaneId } from "./useNonMotorWorkspaceLayout";

export type { NonMotorDockPaneId };

type NonMotorToolbarProps = {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  viewMode: NonMotorLayoutVariant;
  checkPair: NonMotorCheckPair;
  issueSortMode: NonMotorIssueSortMode;
  openPanes: Record<NonMotorDockPaneId, boolean>;
  visibleSlots: NonMotorSlotKey[];
  allCollapsed: boolean;
  editingTitle: boolean;
  titleDraft: string;
  savingTitle: boolean;
  runningCompare: boolean;
  notesOpen: boolean;
  hasNotes: boolean;
  deletingSession?: boolean;
  onTitleDraftChange: (v: string) => void;
  onStartEditTitle: () => void;
  onCancelEditTitle: () => void;
  onSaveTitle: () => void;
  onToggleSample: () => void;
  onRunCompare: () => void;
  onToggleNotes: () => void;
  onSelectView: (v: NonMotorLayoutVariant) => void;
  onSelectCheckPair: (p: NonMotorCheckPair) => void;
  onSelectIssueSortMode: (m: NonMotorIssueSortMode) => void;
  onTogglePane: (id: NonMotorDockPaneId) => void;
  onOpenCopilot: () => void;
  onResetLayout: () => void;
  onCopyQuoteSheet?: () => void;
  onToggleNotRenewing?: () => void;
  onDeleteSession?: () => void;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onToggleAllSections: () => void;
};

function ToolbarRightDock({
  session, sampleMode, checkPair, openPanes, runningCompare, notesOpen, hasNotes, deletingSession,
  onRunCompare, onTogglePane, onOpenCopilot, onToggleNotes, onCopyQuoteSheet, onToggleSample, onResetLayout, onToggleNotRenewing, onDeleteSession,
}: Pick<NonMotorToolbarProps, "session" | "sampleMode" | "checkPair" | "openPanes" | "runningCompare" | "notesOpen" | "hasNotes" | "deletingSession" | "onRunCompare" | "onTogglePane" | "onOpenCopilot" | "onToggleNotes" | "onCopyQuoteSheet" | "onToggleSample" | "onResetLayout" | "onToggleNotRenewing" | "onDeleteSession">) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <CopyIssuesButton session={session} sampleMode={sampleMode} checkPair={checkPair} />
      {!sampleMode && session.ready_count >= 2 && (
        <Button size="sm" variant="primary" loading={runningCompare || session.comparison_status === "running"} icon={<Sparkle size={12} weight="bold" />} onClick={onRunCompare}>
          {session.comparison_status === "ready" ? "Refresh AI" : "Run AI Review"}
        </Button>
      )}
      <div className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-[#f4f5f7] p-0.5 gap-0.5">
        <button type="button" onClick={() => onTogglePane("review")} className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold cursor-pointer ${openPanes.review ? "bg-[#111318] text-white" : "text-[#475569] hover:text-[#111318]"}`}>
          <Sparkle size={12} weight={openPanes.review ? "fill" : "regular"} /> Review
        </button>
        {!sampleMode && (
          <button type="button" onClick={() => onTogglePane("pdf")} className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold cursor-pointer ${openPanes.pdf ? "bg-[#111318] text-white" : "text-[#475569] hover:text-[#111318]"}`}>
            <FilePdf size={12} weight={openPanes.pdf ? "fill" : "regular"} /> PDF
          </button>
        )}
        <button type="button" onClick={onOpenCopilot} className="inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold bg-[#111318] text-white hover:bg-black cursor-pointer" title="Open Non-Motor AI Copilot with this policy loaded">
          <Robot size={12} weight="fill" /> Copilot
        </button>
        <Link href={"/settings/ai-engine" as Route} title="Open AI Fleet Monitor" className="inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold text-[#475569] hover:text-[#111318]">
          <Cpu size={12} weight="bold" /> Fleet
        </Link>
      </div>
      {!sampleMode && (
        <Button size="sm" variant={notesOpen ? "primary" : "secondary"} icon={<NotePencil size={13} weight="bold" />} onClick={onToggleNotes}>
          Notes{hasNotes ? " •" : ""}
        </Button>
      )}
      <ToolbarOverflowMenu
        sampleMode={sampleMode} canCopyQuoteSheet={Boolean(session.comparison_summary?.quote_input_sheet)}
        isNotRenewing={session.workflow_stage === "not_renewing"} deletingSession={deletingSession}
        onCopyQuoteSheet={onCopyQuoteSheet} onToggleSample={onToggleSample} onResetLayout={onResetLayout}
        onToggleNotRenewing={onToggleNotRenewing} onDeleteSession={onDeleteSession}
      />
    </div>
  );
}

export function NonMotorToolbar(props: NonMotorToolbarProps) {
  const activePair = resolveActiveCheckPair(props.session, props.checkPair);
  const mismatchCount = countPairMismatches(props.session.comparison_summary, activePair);
  const hasEq = Boolean(props.session.comparison_summary?.pair_views?.existing_vs_quote);
  const hasQp = Boolean(props.session.comparison_summary?.pair_views?.quote_vs_policy);

  return (
    <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white px-3.5 py-2.5 space-y-2 shrink-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ToolbarIdentityGroup {...props} />
        <ToolbarRightDock {...props} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--rl-border)]">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex flex-wrap rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5">
            {LAYOUT_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                onClick={() => props.onSelectView(opt.key)}
                title={opt.tagline}
                className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-semibold transition-colors cursor-pointer ${
                  props.viewMode === opt.key ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
              >
                {opt.key === "changes" && mismatchCount > 0 ? `${opt.shortLabel} (${mismatchCount})` : opt.shortLabel}
              </button>
            ))}
          </div>

          {(hasEq || hasQp) && (
            <div className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5 text-[11px]">
              <button type="button" onClick={() => props.onSelectCheckPair("all")} className={`rounded-[4px] px-2 py-1 font-semibold cursor-pointer ${activePair === "all" ? "bg-white text-[var(--rl-text-strong)] shadow-2xs" : "text-[var(--rl-text-muted)]"}`}>
                All 3
              </button>
              {hasEq && (
                <button type="button" onClick={() => props.onSelectCheckPair("existing_vs_quote")} className={`rounded-[4px] px-2 py-1 font-semibold cursor-pointer ${activePair === "existing_vs_quote" ? "bg-white text-[var(--rl-text-strong)] shadow-2xs" : "text-[var(--rl-text-muted)]"}`}>
                  Existing → Quote
                </button>
              )}
              {hasQp && (
                <button type="button" onClick={() => props.onSelectCheckPair("quote_vs_policy")} className={`rounded-[4px] px-2 py-1 font-semibold cursor-pointer ${activePair === "quote_vs_policy" ? "bg-white text-[var(--rl-text-strong)] shadow-2xs" : "text-[var(--rl-text-muted)]"}`}>
                  Quote → Policy
                </button>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {props.viewMode === "side_by_side" && (
            <>
              <div className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5 text-[11px]">
                {(
                  [
                    { key: "issues_first", label: "Issues First" },
                    { key: "issues_only", label: "Issues Only" },
                    { key: "all_order", label: "Standard" },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.key}
                    type="button"
                    onClick={() => props.onSelectIssueSortMode(m.key)}
                    className={`rounded-[4px] px-2 py-1 font-semibold cursor-pointer ${
                      props.issueSortMode === m.key ? "bg-[#111318] text-white" : "text-[#475569] hover:text-[#111318]"
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
              <div className="inline-flex items-center gap-1">
                {SLOT_ORDER.map((slot) => {
                  const shown = props.visibleSlots.includes(slot);
                  return (
                    <button key={slot} type="button" onClick={() => props.onToggleSlot(slot)} title={shown ? `Hide ${SLOT_META[slot].label}` : `Show ${SLOT_META[slot].label}`} className={`rounded border px-2 py-1 text-[11px] font-semibold cursor-pointer ${shown ? "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)]" : "border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] opacity-60"}`}>
                      {SLOT_META[slot].step}
                    </button>
                  );
                })}
                <button type="button" onClick={props.onToggleAllSections} className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer">
                  {props.allCollapsed ? <ArrowsOutSimple size={12} weight="bold" /> : <ArrowsInSimple size={12} weight="bold" />}
                  {props.allCollapsed ? "Expand" : "Collapse"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
