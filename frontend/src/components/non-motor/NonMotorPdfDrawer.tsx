"use client";

import { Columns, FilePdf, Square, X } from "@phosphor-icons/react";
import { PdfSlotPane, type SlotSearchTarget } from "./pdf-viewer/PdfSlotPane";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorDocumentDetail,
  type NonMotorPdfInspectOptions,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "./types";

type NonMotorPdfDrawerProps = {
  sessionId: string;
  session?: NonMotorSessionDetail;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  activeSlot: NonMotorSlotKey;
  pageNumber: number;
  inspectTarget?: (NonMotorPdfInspectOptions & { nonce: number }) | undefined;
  dualMode: boolean;
  onSetDualMode: (dual: boolean) => void;
  onSelectSlot: (slot: NonMotorSlotKey) => void;
  onPageChange?: (page: number) => void;
  onClose: () => void;
};

const COMPARE_SLOTS: NonMotorSlotKey[] = ["renewal_quotation", "renewal_policy"];

export function NonMotorPdfDrawer({
  sessionId,
  session,
  documents,
  activeSlot,
  pageNumber,
  inspectTarget,
  dualMode,
  onSetDualMode,
  onSelectSlot,
  onPageChange,
  onClose,
}: NonMotorPdfDrawerProps) {
  const hasBaseline = Boolean(documents.existing_policy);
  const hasQuoteAndPolicy = Boolean(documents.renewal_quotation && documents.renewal_policy);
  const canDual = hasBaseline || hasQuoteAndPolicy;
  const effectiveDual = dualMode && canDual;
  const leftSlot: NonMotorSlotKey = hasBaseline ? "existing_policy" : "renewal_quotation";
  const rightOptions: NonMotorSlotKey[] = hasBaseline ? COMPARE_SLOTS : ["renewal_policy"];

  const fallbackTargetSlot: NonMotorSlotKey = hasBaseline
    ? (documents.renewal_quotation
        ? "renewal_quotation"
        : documents.renewal_policy
          ? "renewal_policy"
          : "renewal_quotation")
    : "renewal_policy";
  const rightSlot: NonMotorSlotKey =
    activeSlot === leftSlot ? fallbackTargetSlot : activeSlot;

  const nonce = inspectTarget?.nonce || 0;
  const label = inspectTarget?.label ?? null;

  const baselineTarget: SlotSearchTarget = hasBaseline
    ? {
        query:
          activeSlot === "existing_policy"
            ? inspectTarget?.query
            : inspectTarget?.baselineQuery ?? inspectTarget?.counterparts?.existing_policy?.query ?? null,
        fallbackQuery:
          activeSlot === "existing_policy"
            ? inspectTarget?.fallbackQuery
            : inspectTarget?.baselineFallbackQuery ??
              inspectTarget?.counterparts?.existing_policy?.fallbackQuery ??
              null,
        boxes:
          activeSlot === "existing_policy"
            ? inspectTarget?.boxes ?? null
            : inspectTarget?.baselineBoxes ?? inspectTarget?.counterparts?.existing_policy?.boxes ?? null,
        label,
        tone: activeSlot === "existing_policy" ? inspectTarget?.tone || "info" : "info",
        page:
          activeSlot === "existing_policy"
            ? pageNumber
            : inspectTarget?.baselinePage ?? inspectTarget?.counterparts?.existing_policy?.page ?? 1,
        nonce,
      }
    : {
        query: activeSlot === "renewal_quotation" ? inspectTarget?.query : inspectTarget?.counterparts?.renewal_quotation?.query ?? null,
        fallbackQuery: activeSlot === "renewal_quotation" ? inspectTarget?.fallbackQuery : inspectTarget?.counterparts?.renewal_quotation?.fallbackQuery ?? null,
        boxes: activeSlot === "renewal_quotation" ? inspectTarget?.boxes ?? null : inspectTarget?.counterparts?.renewal_quotation?.boxes ?? null,
        label,
        tone: "info",
        page: activeSlot === "renewal_quotation" ? pageNumber : inspectTarget?.counterparts?.renewal_quotation?.page ?? 1,
        nonce,
      };

  const rightCounterpart = inspectTarget?.counterparts?.[rightSlot];
  const rightTarget: SlotSearchTarget =
    activeSlot === rightSlot
      ? {
          query: inspectTarget?.query ?? null,
          fallbackQuery: inspectTarget?.fallbackQuery ?? null,
          boxes: inspectTarget?.boxes ?? null,
          label,
          tone: inspectTarget?.tone || "diff",
          page: pageNumber,
          nonce,
        }
      : {
          query: rightCounterpart?.query ?? null,
          fallbackQuery: rightCounterpart?.fallbackQuery ?? null,
          boxes: rightCounterpart?.boxes ?? null,
          label,
          tone: rightCounterpart?.tone || "info",
          page: rightCounterpart?.page ?? 1,
          nonce,
        };

  const singleTarget: SlotSearchTarget = {
    query: inspectTarget?.query ?? null,
    fallbackQuery: inspectTarget?.fallbackQuery ?? null,
    boxes: inspectTarget?.boxes ?? null,
    label,
    tone: inspectTarget?.tone || "diff",
    page: pageNumber,
    nonce,
  };

  return (
    <aside className="flex h-full min-h-[460px] flex-col bg-[var(--rl-surface)] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--rl-border)] px-3 py-2 bg-[#f8f9fa] shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <FilePdf size={15} weight="bold" className="text-[var(--rl-red)] shrink-0" />
          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate">
            {effectiveDual ? "Dual PDF Workbench" : "PDF Viewer"}
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5">
            <button
              type="button"
              disabled={!canDual}
              onClick={() => onSetDualMode(true)}
              title={canDual ? "View two PDFs side-by-side" : "Upload at least 2 PDFs to enable Dual PDF"}
              className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-0.5 text-[10.5px] font-semibold transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                effectiveDual
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <Columns size={11} weight="bold" />
              Dual PDF
            </button>
            <button
              type="button"
              onClick={() => onSetDualMode(false)}
              title="Show a single PDF pane"
              className={`inline-flex items-center gap-1 rounded-[4px] px-2 py-0.5 text-[10.5px] font-semibold transition-colors cursor-pointer ${
                !effectiveDual
                  ? "bg-[var(--rl-black)] text-white"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              }`}
            >
              <Square size={11} weight="bold" />
              Single PDF
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Hide PDF Viewer"
            title="Hide PDF Viewer"
            className="rounded-[4px] p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
          >
            <X size={14} weight="bold" />
          </button>
        </div>
      </div>

      {effectiveDual ? (
        <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-[var(--rl-border)] flex-1 min-h-0 overflow-hidden">
          <PdfSlotPane
            sessionId={sessionId}
            session={session}
            slot={leftSlot}
            doc={documents[leftSlot]}
            pinnedMaster={hasBaseline}
            target={baselineTarget}
          />
          <PdfSlotPane
            sessionId={sessionId}
            session={session}
            slot={rightSlot}
            doc={documents[rightSlot]}
            switchableSlots={rightOptions}
            documents={documents}
            onSwitchSlot={onSelectSlot}
            target={rightTarget}
            onPageChange={onPageChange}
            emptyMessage="Upload Renewal Quote or Renewal Policy to compare it side-by-side."
          />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-3 gap-1 border-b border-[var(--rl-border)] bg-[#f8f9fa]/70 p-1.5 shrink-0">
            {SLOT_ORDER.map((slot) => {
              const doc = documents[slot];
              const meta = SLOT_META[slot];
              const isSelected = slot === activeSlot;
              return (
                <button
                  key={slot}
                  type="button"
                  disabled={!doc}
                  onClick={() => onSelectSlot(slot)}
                  className={`rounded-[var(--rl-radius-sm)] px-2 py-1 text-left transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                    isSelected ? "bg-[var(--rl-black)] text-white" : "bg-transparent text-[var(--rl-text)] hover:bg-white"
                  }`}
                >
                  <div className="text-[9.5px] font-mono uppercase tracking-wider opacity-75">{meta.step}</div>
                  <div className="text-[11px] font-semibold truncate">{meta.shortLabel}</div>
                </button>
              );
            })}
          </div>
          <PdfSlotPane
            sessionId={sessionId}
            session={session}
            slot={activeSlot}
            doc={documents[activeSlot]}
            target={singleTarget}
            onPageChange={onPageChange}
            emptyMessage="Upload a PDF into any slot (Existing Policy, Renewal Quote, or Renewal Policy) to view it here."
          />
        </>
      )}
    </aside>
  );
}
