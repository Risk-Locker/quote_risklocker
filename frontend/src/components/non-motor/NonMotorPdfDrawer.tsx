"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ArrowSquareOut,
  CaretLeft,
  CaretRight,
  FilePdf,
  MagnifyingGlass,
  MagnifyingGlassMinus,
  MagnifyingGlassPlus,
  X,
} from "@phosphor-icons/react";
import { API_BASE, api } from "@/lib/api";
import { Spinner } from "@/components/ui/spinner";
import { PdfPageStage } from "./pdf-viewer/PdfPageStage";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorDocumentDetail,
  type NonMotorPdfLocateResult,
  type NonMotorSlotKey,
} from "./types";

type NonMotorPdfDrawerProps = {
  sessionId: string;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  activeSlot: NonMotorSlotKey;
  pageNumber: number;
  inspectQuery?: string | null;
  inspectFallbackQuery?: string | null;
  inspectLabel?: string | null;
  inspectTone?: "diff" | "match" | "info";
  inspectNonce?: number;
  onSelectSlot: (slot: NonMotorSlotKey) => void;
  onPageChange?: (page: number) => void;
  onClose: () => void;
};

export function NonMotorPdfDrawer({
  sessionId,
  documents,
  activeSlot,
  pageNumber,
  inspectQuery,
  inspectFallbackQuery,
  inspectLabel,
  inspectTone = "diff",
  inspectNonce = 0,
  onSelectSlot,
  onPageChange,
  onClose,
}: NonMotorPdfDrawerProps) {
  const activeDoc = documents[activeSlot];
  const [locateResult, setLocateResult] = useState<NonMotorPdfLocateResult | null>(null);
  const totalPages = Math.max(1, activeDoc?.page_count || 0, locateResult?.total_pages || 0);
  const [viewPage, setViewPage] = useState<number>(Math.max(1, Math.min(totalPages, pageNumber || 1)));
  const [pageDraft, setPageDraft] = useState<string>(String(Math.max(1, pageNumber || 1)));
  const [fitWidth, setFitWidth] = useState(true);
  const [zoomPct, setZoomPct] = useState(110);
  const [searchDraft, setSearchDraft] = useState("");
  const [activeSearch, setActiveSearch] = useState<{ q: string; fq: string; label?: string | null; tone: "diff" | "match" | "info"; pageHint?: number; nonce: number } | null>(null);
  const [locating, setLocating] = useState(false);

  const clampPage = useCallback((p: number, maxLimit = totalPages) => Math.max(1, Math.min(Math.max(1, maxLimit), Math.round(p || 1))), [totalPages]);

  useEffect(() => {
    setLocateResult(null);
  }, [activeSlot]);

  useEffect(() => {
    const q = (inspectQuery || "").trim();
    const fq = (inspectFallbackQuery || "").trim();
    const hasSearch = Boolean(q || fq);
    const maxAllowed = hasSearch ? Math.max(totalPages, pageNumber || 1) : totalPages;
    const clamped = clampPage(pageNumber, maxAllowed);
    setViewPage(clamped);
    setPageDraft(String(clamped));
  }, [pageNumber, activeSlot, inspectNonce, inspectQuery, inspectFallbackQuery, totalPages, clampPage]);

  useEffect(() => {
    const q = (inspectQuery || "").trim();
    const fq = (inspectFallbackQuery || "").trim();
    if (q || fq) {
      setActiveSearch({ q, fq, label: inspectLabel, tone: inspectTone, pageHint: pageNumber > 0 ? pageNumber : undefined, nonce: inspectNonce });
    } else {
      setActiveSearch(null);
      setLocateResult(null);
    }
  }, [inspectQuery, inspectFallbackQuery, inspectLabel, inspectTone, inspectNonce, activeSlot, pageNumber]);

  useEffect(() => {
    if (!activeDoc || !activeSearch || (!activeSearch.q && !activeSearch.fq)) return;
    let alive = true;
    setLocating(true);
    const params = new URLSearchParams();
    if (activeSearch.q) params.set("q", activeSearch.q);
    if (activeSearch.fq) params.set("fallback_q", activeSearch.fq);
    if (activeSearch.pageHint) params.set("page", String(activeSearch.pageHint));
    void api<NonMotorPdfLocateResult>(`/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${activeSlot}/pdf/locate?${params.toString()}`)
      .then((res) => {
        if (!alive) return;
        setLocateResult(res);
        const effTotal = Math.max(1, activeDoc?.page_count || 0, res.total_pages || 0);
        const nextP = Math.max(1, Math.min(effTotal, Math.round(res.page || 1)));
        setViewPage(nextP);
        setPageDraft(String(nextP));
        onPageChange?.(nextP);
      })
      .catch(() => { if (alive) setLocateResult(null); })
      .finally(() => { if (alive) setLocating(false); });
    return () => { alive = false; };
  }, [activeDoc, activeSlot, activeSearch, sessionId, onPageChange]);

  useEffect(() => {
    if (!activeDoc || typeof window === "undefined") return;
    for (const neighbor of [viewPage - 1, viewPage + 1]) {
      if (neighbor >= 1 && neighbor <= totalPages && neighbor !== viewPage) {
        const img = new window.Image();
        img.src = `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${activeSlot}/pdf/page/${neighbor}?scale=2.0`;
      }
    }
  }, [activeDoc, activeSlot, sessionId, viewPage, totalPages]);

  function goToPage(next: number) {
    const clamped = clampPage(next);
    setViewPage(clamped);
    setPageDraft(String(clamped));
    onPageChange?.(clamped);
    if (locateResult && locateResult.page !== clamped) setLocateResult(null);
  }

  function runManualSearch() {
    const q = searchDraft.trim();
    if (!q) return;
    setActiveSearch({ q, fq: "", label: q, tone: "info", nonce: Date.now() });
  }

  function stepMatch(delta: number) {
    const matches = locateResult?.all_matches || [];
    if (!matches.length || !activeSearch) return;
    const curIdx = Math.max(0, matches.findIndex((m) => m.page === viewPage));
    const nextIdx = (curIdx + delta + matches.length) % matches.length;
    setActiveSearch({ ...activeSearch, pageHint: matches[nextIdx].page, nonce: Date.now() });
  }

  const pdfNewTabUrl = activeDoc
    ? `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${activeSlot}/pdf#page=${viewPage}`
    : "";
  const matches = locateResult?.all_matches || [];
  const matchIdx = Math.max(0, matches.findIndex((m) => m.page === viewPage));

  return (
    <aside className="flex h-full min-h-[460px] flex-col bg-[var(--rl-surface)] overflow-hidden">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] px-3 py-2 bg-[#f8f9fa] shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <FilePdf size={15} weight="bold" className="text-[var(--rl-red)] shrink-0" />
          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate">PDF Viewer</span>
          {activeDoc && (
            <span className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)] tabular-nums shrink-0">
              p.{viewPage} / {totalPages}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {pdfNewTabUrl && (
            <a href={pdfNewTabUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]">
              <ArrowSquareOut size={12} weight="bold" /> New Tab
            </a>
          )}
          <button type="button" onClick={onClose} aria-label="Hide PDF Viewer" title="Hide PDF Viewer" className="rounded-[4px] p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer">
            <X size={14} weight="bold" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-1 border-b border-[var(--rl-border)] bg-[#f8f9fa]/70 p-1.5 shrink-0">
        {SLOT_ORDER.map((slot) => {
          const doc = documents[slot];
          const meta = SLOT_META[slot];
          const isSelected = slot === activeSlot;
          return (
            <button key={slot} type="button" disabled={!doc} onClick={() => onSelectSlot(slot)} className={`rounded-[var(--rl-radius-sm)] px-2 py-1 text-left transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${isSelected ? "bg-[var(--rl-black)] text-white" : "bg-transparent text-[var(--rl-text)] hover:bg-white"}`}>
              <div className="text-[9.5px] font-mono uppercase tracking-wider opacity-75">{meta.step}</div>
              <div className="text-[11px] font-semibold truncate">{meta.shortLabel}</div>
            </button>
          );
        })}
      </div>

      {activeDoc ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-1.5 border-b border-[var(--rl-border)] px-3 py-1.5 bg-white shrink-0 text-[11px]">
            <div className="flex items-center gap-1 font-mono tabular-nums">
              <button type="button" disabled={viewPage <= 1} onClick={() => goToPage(viewPage - 1)} aria-label="Previous page" className="rounded-[4px] border border-[var(--rl-border)] p-1 text-[var(--rl-text-strong)] disabled:opacity-40 hover:border-[var(--rl-black)] cursor-pointer">
                <CaretLeft size={12} weight="bold" />
              </button>
              <input
                type="text"
                inputMode="numeric"
                aria-label="Page number"
                value={pageDraft}
                onChange={(e) => setPageDraft(e.target.value)}
                onBlur={() => goToPage(Number(pageDraft))}
                onKeyDown={(e) => { if (e.key === "Enter") goToPage(Number(pageDraft)); }}
                className="w-10 rounded-[4px] border border-[var(--rl-border)] px-1 py-0.5 text-center font-mono text-[11px] font-semibold text-[var(--rl-text-strong)]"
              />
              <span className="text-[var(--rl-text-muted)]">/ {totalPages}</span>
              <button type="button" disabled={viewPage >= totalPages} onClick={() => goToPage(viewPage + 1)} aria-label="Next page" className="rounded-[4px] border border-[var(--rl-border)] p-1 text-[var(--rl-text-strong)] disabled:opacity-40 hover:border-[var(--rl-black)] cursor-pointer">
                <CaretRight size={12} weight="bold" />
              </button>
            </div>
            <div className="flex items-center gap-1">
              <button type="button" onClick={() => { setFitWidth(false); setZoomPct((z) => Math.max(70, z - 20)); }} aria-label="Zoom out" className="rounded-[4px] border border-[var(--rl-border)] p-1 hover:border-[var(--rl-black)] cursor-pointer"><MagnifyingGlassMinus size={12} weight="bold" /></button>
              <button type="button" onClick={() => setFitWidth((v) => !v)} className="rounded-[4px] border border-[var(--rl-border)] px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer">{fitWidth ? "Fit" : `${zoomPct}%`}</button>
              <button type="button" onClick={() => { setFitWidth(false); setZoomPct((z) => Math.min(200, z + 20)); }} aria-label="Zoom in" className="rounded-[4px] border border-[var(--rl-border)] p-1 hover:border-[var(--rl-black)] cursor-pointer"><MagnifyingGlassPlus size={12} weight="bold" /></button>
            </div>
            <div className="flex items-center gap-1 flex-1 min-w-[120px] max-w-[190px]">
              <input
                type="text"
                value={searchDraft}
                onChange={(e) => setSearchDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") runManualSearch(); }}
                placeholder="Find in PDF…"
                className="w-full rounded-[4px] border border-[var(--rl-border)] px-2 py-0.5 text-[11px] text-[var(--rl-text-strong)] focus:border-[var(--rl-black)] focus:outline-none"
              />
              <button type="button" onClick={runManualSearch} aria-label="Find in PDF" className="rounded-[4px] border border-[var(--rl-border)] p-1 hover:border-[var(--rl-black)] cursor-pointer"><MagnifyingGlass size={12} weight="bold" /></button>
            </div>
          </div>

          {(locating || activeSearch) && (
            <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] bg-[#f8f9fa] px-3 py-1 text-[11px] shrink-0">
              <div className="flex items-center gap-1.5 min-w-0 truncate text-[var(--rl-text-strong)]">
                {locating && <Spinner size={12} className="shrink-0" />}
                <span className="truncate font-medium">
                  {locating
                    ? `Locating "${activeSearch?.label || activeSearch?.q}"…`
                    : locateResult?.match_kind === "page_only"
                      ? `Page ${viewPage} · scanned / no exact text match`
                      : `Highlighted: ${activeSearch?.label || locateResult?.query_used} (${locateResult?.match_kind || "match"})`}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0 font-mono text-[10.5px]">
                {matches.length > 1 && (
                  <>
                    <button type="button" onClick={() => stepMatch(-1)} className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 hover:border-[var(--rl-black)] cursor-pointer">Prev</button>
                    <span className="text-[var(--rl-text-muted)] px-0.5 tabular-nums">{matchIdx + 1}/{matches.length}</span>
                    <button type="button" onClick={() => stepMatch(1)} className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 hover:border-[var(--rl-black)] cursor-pointer">Next</button>
                  </>
                )}
                <button type="button" onClick={() => { setActiveSearch(null); setLocateResult(null); }} className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer">Clear</button>
              </div>
            </div>
          )}

          <PdfPageStage
            sessionId={sessionId}
            slot={activeSlot}
            pageNumber={viewPage}
            zoomPct={zoomPct}
            fitWidth={fitWidth}
            boxes={locateResult?.page === viewPage ? locateResult.boxes : []}
            activeBoxIndex={0}
            tone={activeSearch?.tone || "diff"}
            highlightNonce={activeSearch?.nonce || inspectNonce}
            label={activeSearch?.label}
            filename={activeDoc.original_filename}
          />
        </>
      ) : (
        <div className="flex-1 grid place-items-center p-6 text-center text-[12.5px] text-[var(--rl-text-muted)]">
          Upload a PDF into any slot (Existing Policy, Renewal Quote, or Renewal Policy) to view it side-by-side here.
        </div>
      )}
    </aside>
  );
}
