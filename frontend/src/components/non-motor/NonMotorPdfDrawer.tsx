"use client";

import { ArrowSquareOut, FilePdf, X } from "@phosphor-icons/react";
import { API_BASE } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorDocumentDetail,
  type NonMotorSlotKey,
} from "./types";

type NonMotorPdfDrawerProps = {
  sessionId: string;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  activeSlot: NonMotorSlotKey;
  pageNumber: number;
  isResizing?: boolean;
  onSelectSlot: (slot: NonMotorSlotKey) => void;
  onClose: () => void;
};

export function NonMotorPdfDrawer({
  sessionId,
  documents,
  activeSlot,
  pageNumber,
  isResizing = false,
  onSelectSlot,
  onClose,
}: NonMotorPdfDrawerProps) {
  const activeDoc = documents[activeSlot];
  const safePage = Math.max(1, pageNumber || 1);
  const pdfSrc = activeDoc
    ? `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${activeSlot}/pdf#page=${safePage}`
    : "";

  return (
    <aside className="flex h-full min-h-[480px] flex-col bg-[var(--rl-surface)] overflow-hidden">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] px-3.5 py-2.5 bg-[var(--rl-bg)]/60 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <FilePdf size={16} weight="bold" className="text-[var(--rl-red)] shrink-0" />
          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate">
            PDF Viewer
          </span>
          {activeDoc && (
            <Badge variant="default" className="font-mono text-[10.5px] shrink-0">
              p.{safePage} / {activeDoc.page_count}
            </Badge>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {pdfSrc && (
            <a href={pdfSrc} target="_blank" rel="noopener noreferrer">
              <Button variant="ghost" size="sm" icon={<ArrowSquareOut size={13} weight="bold" />}>
                New Tab
              </Button>
            </a>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="Hide PDF Viewer"
            title="Hide PDF Viewer"
            className="rounded-[var(--rl-radius-sm)] p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] transition-colors cursor-pointer"
          >
            <X size={14} weight="bold" />
          </button>
        </div>
      </div>

      {/* Slot switcher */}
      <div className="grid grid-cols-3 gap-1 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/40 p-1.5 shrink-0">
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
                isSelected
                  ? "bg-[var(--rl-black)] text-white shadow-sm"
                  : "bg-transparent text-[var(--rl-text)] hover:bg-[var(--rl-surface)]"
              }`}
            >
              <div className="text-[9.5px] font-mono uppercase tracking-wider opacity-75">
                {meta.step}
              </div>
              <div className="text-[11px] font-semibold truncate">{meta.shortLabel}</div>
            </button>
          );
        })}
      </div>

      {activeDoc ? (
        <>
          <div className="border-b border-[var(--rl-border)] px-3.5 py-1.5 text-[11px] text-[var(--rl-text-muted)] flex items-center justify-between gap-2 bg-[var(--rl-surface)] shrink-0">
            <span className="truncate font-medium text-[var(--rl-text-strong)]" title={activeDoc.original_filename}>
              {activeDoc.original_filename}
            </span>
            <span className="font-mono shrink-0">{activeDoc.page_count}p</span>
          </div>
          <div className="flex-1 bg-[#2b2b2f] min-h-0 relative">
            <iframe
              key={`${activeDoc.id}-${safePage}`}
              src={pdfSrc}
              title={activeDoc.original_filename}
              className={`h-full w-full border-0 ${isResizing ? "pointer-events-none" : ""}`}
            />
          </div>
        </>
      ) : (
        <div className="flex-1 grid place-items-center p-6 text-center text-[12.5px] text-[var(--rl-text-muted)]">
          Upload a PDF into any slot (Existing Policy, Renewal Quote, or Renewal Policy) to view it side-by-side here.
        </div>
      )}
    </aside>
  );
}
