"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowLeft, FloppyDisk } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { NonMotorAnalysisPanel } from "../NonMotorAnalysisPanel";
import { NonMotorPdfDrawer } from "../NonMotorPdfDrawer";
import { ViewChangesOnly } from "../views/ViewChangesOnly";
import { ViewExecutiveBrief } from "../views/ViewExecutiveBrief";
import { ViewSideBySide } from "../views/ViewSideBySide";
import type {
  NonMotorLayoutVariant,
  NonMotorPdfInspectOptions,
  NonMotorSessionDetail,
  NonMotorSlotKey,
  WorkspaceLayoutProps,
} from "../types";
import type { PdfInspectTarget } from "./useNonMotorWorkspaceController";
import type { NonMotorDockPaneId } from "./useNonMotorWorkspaceLayout";

export function UnavailableSessionState({ loadError }: { loadError: string }) {
  return (
    <div className="mx-auto max-w-xl rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-3">
      <h1 className="text-[18px] font-bold text-[var(--rl-text-strong)]">Session Unavailable</h1>
      <p className="text-[13.5px] text-[var(--rl-text-muted)]">{loadError || "Session not found."}</p>
      <Link href={"/non-motor" as Route}>
        <Button variant="primary" size="sm" icon={<ArrowLeft size={14} weight="bold" />}>
          Back to Ledger
        </Button>
      </Link>
    </div>
  );
}

export function SessionNotesDrawer({
  notesDraft, notesDirty, savingNotes, onChange, onSave,
}: {
  notesDraft: string;
  notesDirty: boolean;
  savingNotes: boolean;
  onChange: (val: string) => void;
  onSave: () => void;
}) {
  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-3 shadow-card space-y-2 shrink-0">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12px] font-bold text-[var(--rl-text-strong)]">Session Notes</span>
        <Button size="sm" variant="primary" disabled={!notesDirty} loading={savingNotes} icon={<FloppyDisk size={12} weight="bold" />} onClick={onSave}>
          {notesDirty ? "Save Notes" : "Saved"}
        </Button>
      </div>
      <Textarea rows={2} value={notesDraft} onChange={(e) => onChange(e.target.value)} placeholder="Write broker notes or client follow-up reminders…" />
    </div>
  );
}

export function WorkspaceDockPaneContent({
  paneId,
  viewMode,
  currentSession,
  layoutProps,
  sampleMode,
  runningCompare,
  inspectedSlot,
  inspectedPage,
  inspectTarget,
  onRunCompare,
  onFocusLabel,
  onInspectPage,
  onSelectPdfSlot,
  onPageChange,
  onClosePane,
}: {
  paneId: "workspace" | NonMotorDockPaneId;
  viewMode: NonMotorLayoutVariant;
  currentSession: NonMotorSessionDetail;
  layoutProps: WorkspaceLayoutProps;
  sampleMode: boolean;
  runningCompare: boolean;
  inspectedSlot: NonMotorSlotKey;
  inspectedPage: number;
  inspectTarget?: PdfInspectTarget;
  onRunCompare: () => void;
  onFocusLabel: (l: string | null) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
  onSelectPdfSlot: (slot: NonMotorSlotKey) => void;
  onPageChange?: (page: number) => void;
  onClosePane: (id: NonMotorDockPaneId) => void;
}) {
  if (paneId === "workspace") {
    return (
      <div className="h-full overflow-y-auto pr-0.5 space-y-3">
        {viewMode === "side_by_side" ? (
          <ViewSideBySide {...layoutProps} />
        ) : viewMode === "changes" ? (
          <ViewChangesOnly {...layoutProps} />
        ) : (
          <ViewExecutiveBrief {...layoutProps} />
        )}
      </div>
    );
  }
  if (paneId === "review") {
    return (
      <div className="h-full rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-hidden">
        <NonMotorAnalysisPanel
          session={currentSession}
          sampleMode={sampleMode}
          runningCompare={runningCompare}
          onRunCompare={onRunCompare}
          onFocusLabel={onFocusLabel}
          onInspectPage={onInspectPage}
          onClose={() => onClosePane("review")}
        />
      </div>
    );
  }
  return (
    <div className="h-full rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-hidden">
      <NonMotorPdfDrawer
        sessionId={currentSession.id}
        documents={currentSession.documents}
        activeSlot={inspectedSlot}
        pageNumber={inspectedPage}
        inspectQuery={inspectTarget?.query}
        inspectFallbackQuery={inspectTarget?.fallbackQuery}
        inspectLabel={inspectTarget?.label}
        inspectTone={inspectTarget?.tone}
        inspectNonce={inspectTarget?.nonce}
        onSelectSlot={onSelectPdfSlot}
        onPageChange={onPageChange}
        onClose={() => onClosePane("pdf")}
      />
    </div>
  );
}
