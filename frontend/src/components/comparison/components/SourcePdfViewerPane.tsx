"use client";

import React from "react";
import { ArrowSquareOut, FilePdf, SidebarSimple, X } from "@phosphor-icons/react";
import { fileUrl } from "@/lib/api";

interface SourcePdfViewerPaneProps {
  activePdfSession: {
    sessionId: string;
    companyName: string;
    uploadedFileId?: string | null;
  } | null;
  dockMode: "docked" | "floating";
  panelWidth: number;
  embedded?: boolean;
  isResizing?: boolean;
  onSetDockMode: (mode: "docked" | "floating") => void;
  onSelectWidthPreset?: (pct: string) => void;
  onClose: () => void;
  onStartResizing: () => void;
}

export function SourcePdfViewerPane({
  activePdfSession,
  dockMode,
  panelWidth,
  embedded = false,
  isResizing = false,
  onSetDockMode,
  onSelectWidthPreset,
  onClose,
  onStartResizing,
}: SourcePdfViewerPaneProps) {
  if (!activePdfSession) return null;

  const pdfSrc = activePdfSession.uploadedFileId
    ? fileUrl(`/uploaded-files/${activePdfSession.uploadedFileId}/content`)
    : fileUrl(`/sessions/${activePdfSession.sessionId}/source-pdf`);
  const iframeKey = activePdfSession.uploadedFileId || activePdfSession.sessionId;

  if (dockMode === "docked") {
    return (
      <div
        style={embedded ? undefined : { width: panelWidth }}
        className={`${
          embedded ? "w-full" : "shrink-0"
        } sticky top-4 h-[calc(100vh-2rem)] border border-[#e5e5ea] bg-white rounded-2xl shadow-xl flex flex-col overflow-hidden relative no-print print:hidden`}
      >
        {!embedded && (
          <div
            onMouseDown={onStartResizing}
            className="absolute top-0 bottom-0 -left-1.5 w-3 cursor-col-resize hover:bg-black/15 transition-colors z-30 flex items-center justify-center group"
            title="Click & drag to resize PDF viewer"
          >
            <div className={`w-1 h-12 rounded-full transition-colors ${isResizing ? "bg-black" : "bg-[#52525b] group-hover:bg-black"}`} />
          </div>
        )}

        <div className="flex items-center justify-between gap-2 p-2.5 border-b border-[#e5e5ea] bg-[#f5f5f7]">
          <div className="flex items-center gap-2 min-w-0">
            <FilePdf size={20} className="text-[#ed1c24] shrink-0" weight="bold" />
            <div className="min-w-0">
              <h4 className="text-xs font-bold text-[#1b1717] truncate">
                {activePdfSession.companyName} Source PDF
              </h4>
              <p className="text-[10.5px] text-[#6e6e73] truncate">
                Side-by-side verification (drag divider or pick width)
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1 shrink-0 flex-wrap">
            {embedded && onSelectWidthPreset && (
              <div className="hidden sm:flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white p-0.5">
                {["20%", "35%", "50%"].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    onClick={() => onSelectWidthPreset(pct)}
                    className="px-1.5 py-0.5 text-[10px] font-semibold rounded text-[#454545] hover:bg-[#f5f5f7] hover:text-[#1b1717] cursor-pointer transition-colors"
                    title={`Resize PDF panel to ${pct}`}
                  >
                    {pct}
                  </button>
                ))}
              </div>
            )}
            <button
              type="button"
              onClick={() => onSetDockMode("floating")}
              className="px-2 py-1 text-[11px] font-semibold rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] flex items-center gap-1 transition-colors cursor-pointer"
              title="Switch to floating overlay drawer"
            >
              <SidebarSimple size={13} weight="bold" />
              <span className="hidden sm:inline">Float</span>
            </button>
            <a
              href={pdfSrc}
              target="_blank"
              rel="noopener noreferrer"
              className="p-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] transition-colors inline-flex items-center"
              title="Open PDF in new tab"
            >
              <ArrowSquareOut size={14} weight="bold" />
            </a>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] transition-colors cursor-pointer"
              title="Close PDF Panel"
            >
              <X size={14} weight="bold" />
            </button>
          </div>
        </div>
        <div className="flex-1 bg-neutral-100 p-2 overflow-hidden">
          <iframe
            key={iframeKey}
            src={pdfSrc}
            className={`w-full h-full rounded-lg border border-[#e5e5ea] bg-white ${
              isResizing ? "pointer-events-none" : ""
            }`}
            title="Underwriter Source PDF"
          />
        </div>
      </div>
    );
  }

  return (
    <div
      style={{ width: panelWidth }}
      className="fixed inset-y-0 right-0 z-50 bg-white border-l border-[#e5e5ea] shadow-2xl flex flex-col no-print print:hidden"
    >
      {/* Draggable Resize Divider on Left Edge */}
      <div
        onMouseDown={onStartResizing}
        className="absolute top-0 bottom-0 -left-1.5 w-3 cursor-col-resize hover:bg-black/15 transition-colors z-30 flex items-center justify-center group"
        title="Click & drag to resize PDF viewer"
      >
        <div className={`w-1 h-16 rounded-full transition-colors ${isResizing ? "bg-black" : "bg-[#52525b] group-hover:bg-black"}`} />
      </div>

      <div className="flex items-center justify-between p-3.5 border-b border-[#e5e5ea] bg-[#f5f5f7]">
        <div className="flex items-center gap-2.5 min-w-0">
          <FilePdf size={20} className="text-[#ed1c24] shrink-0" weight="bold" />
          <div className="min-w-0">
            <h4 className="text-sm font-bold text-[#1b1717] truncate">
              {activePdfSession.companyName} Source PDF
            </h4>
            <p className="text-xs text-[#6e6e73] truncate">
              Verify extracted values directly against source document
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => onSetDockMode("docked")}
            className="px-2.5 py-1 text-xs font-semibold rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#1b1717] flex items-center gap-1.5 transition-colors cursor-pointer"
            title="Dock side-by-side with matrix table"
          >
            <SidebarSimple size={14} weight="bold" />
            <span>Side-by-Side</span>
          </button>
          <a
            href={pdfSrc}
            target="_blank"
            rel="noopener noreferrer"
            className="p-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] transition-colors inline-flex items-center"
            title="Open PDF in new tab"
          >
            <ArrowSquareOut size={16} weight="bold" />
          </a>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white hover:bg-neutral-100 text-[#454545] transition-colors cursor-pointer"
            title="Close PDF Panel"
          >
            <X size={16} weight="bold" />
          </button>
        </div>
      </div>
      <div className="flex-1 bg-neutral-100 p-2 overflow-hidden">
        <iframe
          key={iframeKey}
          src={pdfSrc}
          className={`w-full h-full rounded-lg border border-[#e5e5ea] bg-white ${
            isResizing ? "pointer-events-none" : ""
          }`}
          title="Underwriter Source PDF"
        />
      </div>
    </div>
  );
}
