"use client";

import { useEffect } from "react";
import { ArrowSquareOut, DownloadSimple, FilePdf, X } from "@phosphor-icons/react";
import { API_BASE } from "@/lib/api";
import { Button } from "@/components/ui/button";
import type { IntakeItemRecord } from "./types";

interface IntakePdfPreviewModalProps {
  item: IntakeItemRecord | null;
  onClose: () => void;
}

export function IntakePdfPreviewModal({ item, onClose }: IntakePdfPreviewModalProps) {
  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [item, onClose]);

  if (!item) return null;

  const pdfUrl = `${API_BASE}/non-motor/intake/items/${encodeURIComponent(item.id)}/pdf`;
  const downloadUrl = `${pdfUrl}?download=1`;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-3 sm:p-5"
      role="dialog"
      aria-modal="true"
      aria-label={`Preview ${item.original_filename}`}
      onClick={onClose}
    >
      <div
        className="flex h-[88vh] w-full max-w-5xl flex-col overflow-hidden rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#d8dae0] bg-[#f8f9fb] px-4 py-2.5">
          <div className="flex items-center gap-2 min-w-0">
            <FilePdf size={18} weight="bold" className="text-[#ed1c24] shrink-0" />
            <div className="min-w-0">
              <div className="truncate text-[13.5px] font-bold text-[#111318]" title={item.original_filename}>
                {item.original_filename}
              </div>
              <div className="text-[11px] font-mono text-[#64748b]">
                {item.page_count > 0 ? `${item.page_count} page${item.page_count === 1 ? "" : "s"}` : "PDF"} ·{" "}
                {Math.max(1, Math.round(item.file_size_bytes / 1024))} KB
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <a href={pdfUrl} target="_blank" rel="noopener noreferrer">
              <Button type="button" variant="secondary" size="sm" icon={<ArrowSquareOut size={13} weight="bold" />}>
                Open in New Tab
              </Button>
            </a>
            <a href={downloadUrl} download={item.original_filename}>
              <Button type="button" variant="secondary" size="sm" icon={<DownloadSimple size={13} weight="bold" />}>
                Download
              </Button>
            </a>
            <Button type="button" variant="ghost" size="sm" onClick={onClose} icon={<X size={14} weight="bold" />}>
              Close
            </Button>
          </div>
        </div>

        <div className="flex-1 min-h-0 bg-[#525659]">
          <object data={pdfUrl} type="application/pdf" className="h-full w-full">
            <div className="flex h-full flex-col items-center justify-center gap-3 bg-white p-6 text-center text-[13px] text-[#475569]">
              <p>Your browser could not show this PDF inline.</p>
              <a href={pdfUrl} target="_blank" rel="noopener noreferrer">
                <Button type="button" variant="primary" size="sm" icon={<ArrowSquareOut size={13} weight="bold" />}>
                  Open PDF in New Tab
                </Button>
              </a>
            </div>
          </object>
        </div>
      </div>
    </div>
  );
}
