"use client";

import Link from "next/link";
import type { Route } from "next";
import {
  ArrowLeft,
  ArrowsInSimple,
  ArrowsOutSimple,
  Check,
  Columns,
  Eye,
  FilePdf,
  NotePencil,
  PencilSimple,
  Robot,
  Sparkle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  LAYOUT_OPTIONS,
  SLOT_META,
  SLOT_ORDER,
  type NonMotorLayoutVariant,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "./types";

export type NonMotorPaneId = "workspace" | "review" | "chat" | "pdf";

type NonMotorToolbarProps = {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  viewMode: NonMotorLayoutVariant;
  openPanes: Record<NonMotorPaneId, boolean>;
  visibleSlots: NonMotorSlotKey[];
  allCollapsed: boolean;
  editingTitle: boolean;
  titleDraft: string;
  savingTitle: boolean;
  runningCompare: boolean;
  notesOpen: boolean;
  hasNotes: boolean;
  onTitleDraftChange: (v: string) => void;
  onStartEditTitle: () => void;
  onCancelEditTitle: () => void;
  onSaveTitle: () => void;
  onToggleSample: () => void;
  onRunCompare: () => void;
  onToggleNotes: () => void;
  onSelectView: (v: NonMotorLayoutVariant) => void;
  onTogglePane: (id: NonMotorPaneId) => void;
  onApplyPreset: (preset: "balanced" | "wide_pdf" | "chat_focus" | "reset") => void;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onToggleAllSections: () => void;
};

export function NonMotorToolbar({
  session,
  sampleMode,
  viewMode,
  openPanes,
  visibleSlots,
  allCollapsed,
  editingTitle,
  titleDraft,
  savingTitle,
  runningCompare,
  notesOpen,
  hasNotes,
  onTitleDraftChange,
  onStartEditTitle,
  onCancelEditTitle,
  onSaveTitle,
  onToggleSample,
  onRunCompare,
  onToggleNotes,
  onSelectView,
  onTogglePane,
  onApplyPreset,
  onToggleSlot,
  onToggleAllSections,
}: NonMotorToolbarProps) {
  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-3.5 py-2.5 shadow-card space-y-2 shrink-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <Link
            href={"/non-motor" as Route}
            className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-1 text-[11.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
          >
            <ArrowLeft size={12} weight="bold" />
            Sessions
          </Link>

          {editingTitle && !sampleMode ? (
            <div className="flex items-center gap-1.5">
              <input
                type="text"
                autoFocus
                value={titleDraft}
                onChange={(e) => onTitleDraftChange(e.target.value)}
                onBlur={onSaveTitle}
                onKeyDown={(e) => {
                  if (e.key === "Enter") onSaveTitle();
                  if (e.key === "Escape") onCancelEditTitle();
                }}
                className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)] bg-white px-2 py-0.5 text-[15px] font-bold text-[var(--rl-text-strong)] focus:outline-none min-w-[220px]"
              />
              <Button type="button" size="sm" variant="primary" loading={savingTitle} onClick={onSaveTitle}>
                <Check size={12} weight="bold" />
              </Button>
            </div>
          ) : (
            <button
              type="button"
              disabled={sampleMode}
              onClick={onStartEditTitle}
              className="group flex items-center gap-1.5 text-left cursor-pointer disabled:cursor-default"
            >
              <h1 className="text-[16px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate max-w-[340px]">
                {session.title}
              </h1>
              {!sampleMode && <PencilSimple size={13} weight="bold" className="text-[var(--rl-text-muted)] opacity-0 group-hover:opacity-100" />}
            </button>
          )}

          <span className="font-mono text-[11px] text-[var(--rl-text-muted)]">
            {session.uploaded_count}/3 PDFs · {session.ready_count}/3 Ready
          </span>
          {session.policy_class && <Badge variant="default">{session.policy_class}</Badge>}
          {sampleMode && <Badge variant="warning">Demo Data</Badge>}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {!sampleMode && session.ready_count >= 2 && (
            <Button
              size="sm"
              variant="primary"
              loading={runningCompare || session.comparison_status === "running"}
              icon={<Sparkle size={12} weight="bold" />}
              onClick={onRunCompare}
            >
              {session.comparison_status === "ready" ? "Refresh AI Review" : "Run AI Review"}
            </Button>
          )}
          {!sampleMode && (
            <Button
              size="sm"
              variant={notesOpen ? "primary" : "secondary"}
              icon={<NotePencil size={13} weight="bold" />}
              onClick={onToggleNotes}
            >
              Notes{hasNotes ? " •" : ""}
            </Button>
          )}
          <button
            type="button"
            onClick={onToggleSample}
            className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer ${
              sampleMode
                ? "border-amber-400 bg-amber-50 text-amber-900"
                : "border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:border-[var(--rl-black)]"
            }`}
          >
            <Eye size={12} weight="bold" />
            {sampleMode ? "Exit Demo" : "Demo Data"}
          </button>
        </div>
      </div>

      {/* Row 2: Views + Show/Hide Panes + Resize Presets + Columns/Fold */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--rl-border)]">
        <div className="inline-flex flex-wrap rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5">
          {LAYOUT_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              type="button"
              onClick={() => onSelectView(opt.key)}
              title={opt.tagline}
              className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-semibold transition-colors cursor-pointer ${
                viewMode === opt.key
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              {opt.shortLabel}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="inline-flex flex-wrap items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-0.5">
            {(
              [
                { id: "workspace", label: "Workspace", icon: Columns },
                { id: "review", label: "AI Review", icon: Sparkle },
                { id: "chat", label: "AI Chat", icon: Robot },
                { id: "pdf", label: "PDF Viewer", icon: FilePdf },
              ] as const
            ).map(({ id, label, icon: Icon }) => {
              if (sampleMode && id === "pdf") return null;
              const active = openPanes[id];
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => onTogglePane(id)}
                  className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
                    active
                      ? "bg-[var(--rl-red)] text-white"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  <Icon size={12} weight={active ? "fill" : "regular"} />
                  {label}
                </button>
              );
            })}
          </div>

          <div className="hidden xl:inline-flex items-center gap-1 text-[11px]">
            <button type="button" onClick={() => onApplyPreset("balanced")} className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1 font-medium hover:border-[var(--rl-black)] cursor-pointer">
              Balanced
            </button>
            {!sampleMode && (
              <button type="button" onClick={() => onApplyPreset("wide_pdf")} className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1 font-medium hover:border-[var(--rl-black)] cursor-pointer">
                Wide PDF
              </button>
            )}
            <button type="button" onClick={() => onApplyPreset("chat_focus")} className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1 font-medium hover:border-[var(--rl-black)] cursor-pointer">
              Chat Focus
            </button>
            <button type="button" onClick={() => onApplyPreset("reset")} className="rounded border border-[var(--rl-border)] px-2 py-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer">
              Reset
            </button>
          </div>

          {openPanes.workspace && (viewMode === "side_by_side" || viewMode === "table") && (
            <div className="inline-flex items-center gap-1">
              {SLOT_ORDER.map((slot) => {
                const shown = visibleSlots.includes(slot);
                return (
                  <button
                    key={slot}
                    type="button"
                    onClick={() => onToggleSlot(slot)}
                    title={shown ? `Hide ${SLOT_META[slot].label}` : `Show ${SLOT_META[slot].label}`}
                    className={`rounded border px-2 py-1 text-[11px] font-semibold cursor-pointer ${
                      shown
                        ? "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)]"
                        : "border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] opacity-60"
                    }`}
                  >
                    {SLOT_META[slot].shortLabel}
                  </button>
                );
              })}
              <button
                type="button"
                onClick={onToggleAllSections}
                className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
              >
                {allCollapsed ? <ArrowsOutSimple size={12} weight="bold" /> : <ArrowsInSimple size={12} weight="bold" />}
                {allCollapsed ? "Expand All" : "Collapse All"}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
