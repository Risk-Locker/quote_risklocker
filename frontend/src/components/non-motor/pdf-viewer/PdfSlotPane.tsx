"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import {
  ArrowSquareOut,
  CaretLeft,
  CaretRight,
  DownloadSimple,
  Highlighter,
  MagnifyingGlass,
  MagnifyingGlassMinus,
  MagnifyingGlassPlus,
  PushPin,
} from "@phosphor-icons/react";
import { API_BASE, api } from "@/lib/api";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  type NonMotorDocumentDetail,
  type NonMotorPdfLocateBox,
  type NonMotorPdfLocateResult,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
} from "../types";
import { collectAutoHighlightTargets, findAllMatchesInPdfDocument, locateTextInPdfDocument } from "./pdfClientSearch";
import { getCachedPdfDocument } from "./pdfDocumentCache";
import { PdfPageStage, type PdfHighlightTone } from "./PdfPageStage";

export type SlotSearchTarget = {
  query?: string | null;
  fallbackQuery?: string | null;
  label?: string | null;
  tone?: PdfHighlightTone;
  page?: number;
  boxes?: NonMotorPdfLocateBox[] | null;
  nonce: number;
};

type PdfSlotPaneProps = {
  sessionId: string;
  session?: NonMotorSessionDetail;
  slot: NonMotorSlotKey;
  doc: NonMotorDocumentDetail | null;
  pinnedMaster?: boolean;
  switchableSlots?: NonMotorSlotKey[];
  documents?: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  onSwitchSlot?: (slot: NonMotorSlotKey) => void;
  target: SlotSearchTarget;
  onPageChange?: (page: number) => void;
  emptyMessage?: string;
};

export function PdfSlotPane({
  sessionId,
  session,
  slot,
  doc,
  pinnedMaster = false,
  switchableSlots,
  documents,
  onSwitchSlot,
  target,
  onPageChange,
  emptyMessage,
}: PdfSlotPaneProps) {
  const [locateResult, setLocateResult] = useState<NonMotorPdfLocateResult | null>(null);
  const [detectedPages, setDetectedPages] = useState<number>(0);
  const totalPages = Math.max(1, doc?.page_count || 0, detectedPages, locateResult?.total_pages || 0);
  const [viewPage, setViewPage] = useState<number>(Math.max(1, Math.min(totalPages, target.page || 1)));
  const [focusPage, setFocusPage] = useState<number>(Math.max(1, Math.min(totalPages, target.page || 1)));
  const [scrollNonce, setScrollNonce] = useState<number>(0);
  const [pageDraft, setPageDraft] = useState<string>(String(Math.max(1, target.page || 1)));
  const [fitWidth, setFitWidth] = useState(true);
  const [zoomPct, setZoomPct] = useState(100);
  const fitWidthRef = useRef<boolean>(true);
  const fitBasePctRef = useRef<number>(100);
  useEffect(() => {
    fitWidthRef.current = fitWidth;
  }, [fitWidth]);
  const paneRef = useRef<HTMLDivElement | null>(null);
  const [searchDraft, setSearchDraft] = useState("");
  const [activeSearch, setActiveSearch] = useState<{
    q: string;
    fq: string;
    label?: string | null;
    tone: PdfHighlightTone;
    pageHint?: number;
    nonce: number;
  } | null>(null);
  const [locating, setLocating] = useState(false);
  const pdfDocRef = useRef<PDFDocumentProxy | null>(null);
  const totalPagesRef = useRef(totalPages);
  const detectedPagesRef = useRef(detectedPages);
  const onPageChangeRef = useRef(onPageChange);
  useEffect(() => {
    totalPagesRef.current = totalPages;
    detectedPagesRef.current = detectedPages;
    onPageChangeRef.current = onPageChange;
  }, [totalPages, detectedPages, onPageChange]);

  const docCacheKey = doc ? doc.sha256 || doc.id : "";
  const fullDocKey = `${sessionId}:${slot}:${docCacheKey}`;
  const autoTargetsKey = `${session?.id || ""}:${slot}:${session?.comparison_status || ""}:${session?.updated_at || ""}:${session?.comparison_summary?.material_diff_count ?? 0}:${session?.comparison_summary?.minor_wording_count ?? 0}`;
  const autoTargets = useMemo(
    () => collectAutoHighlightTargets(session, slot),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [autoTargetsKey],
  );

  const clampPage = useCallback(
    (p: number, maxLimit?: number) => Math.max(1, Math.min(Math.max(1, maxLimit ?? totalPagesRef.current), Math.round(p || 1))),
    [],
  );

  const handlePdfLoaded = useCallback((d: PDFDocumentProxy) => {
    pdfDocRef.current = d;
  }, []);

  useEffect(() => {
    setLocateResult(null);
    setDetectedPages(0);
    pdfDocRef.current = null;
  }, [slot, doc?.id]);

  useEffect(() => {
    const q = (target.query || "").trim();
    const fq = (target.fallbackQuery || "").trim();
    const preBoxes = Array.isArray(target.boxes) && target.boxes.length > 0 ? target.boxes : null;
    const hasSearch = Boolean(q || fq || preBoxes);
    const maxAllowed = hasSearch ? Math.max(totalPagesRef.current, target.page || 1) : totalPagesRef.current;
    const clamped = clampPage(target.page || 1, maxAllowed);
    setViewPage(clamped);
    setFocusPage(clamped);
    setScrollNonce((n) => n + 1);
    setPageDraft(String(clamped));
    if (preBoxes && target.page && target.page >= 1) {
      // Zero-latency path: pre-computed extraction bbox skips client/server text search completely.
      setLocating(false);
      setLocateResult({
        page: clamped,
        total_pages: Math.max(totalPagesRef.current, clamped),
        match_kind: "exact",
        query_used: q || fq || target.label || "",
        boxes: preBoxes,
        all_matches: [{ page: clamped, count: preBoxes.length, first_y: preBoxes[0].y0 }],
      });
      setActiveSearch(null);
      return;
    }
    if (q || fq) {
      setActiveSearch({
        q,
        fq,
        label: target.label,
        tone: target.tone || "diff",
        pageHint: target.page && target.page > 0 ? target.page : undefined,
        nonce: target.nonce,
      });
    } else {
      setActiveSearch(null);
      setLocateResult(null);
    }
  }, [target.query, target.fallbackQuery, target.label, target.tone, target.page, target.boxes, target.nonce, slot, clampPage]);

  useEffect(() => {
    if (!doc || !activeSearch || (!activeSearch.q && !activeSearch.fq)) return;
    let alive = true;
    setLocating(true);

    (async () => {
      try {
        const pdfDoc = pdfDocRef.current || (await getCachedPdfDocument(sessionId, slot, docCacheKey));
        if (!alive) return;
        pdfDocRef.current = pdfDoc;
        const clientRes = await locateTextInPdfDocument(
          pdfDoc,
          fullDocKey,
          activeSearch.q,
          activeSearch.fq,
          activeSearch.pageHint,
        );
        if (!alive) return;
        if (clientRes.boxes.length > 0) {
          setLocateResult(clientRes);
          const effTotal = Math.max(1, doc.page_count || 0, clientRes.total_pages || 0);
          const nextP = Math.max(1, Math.min(effTotal, Math.round(clientRes.page || 1)));
          setViewPage(nextP);
          setFocusPage(nextP);
          setScrollNonce((n) => n + 1);
          setPageDraft(String(nextP));
          onPageChangeRef.current?.(nextP);
          setLocating(false);
          if (clientRes.query_used) {
            void findAllMatchesInPdfDocument(pdfDoc, fullDocKey, clientRes.query_used, nextP).then((hits) => {
              if (alive && hits.length > 1) {
                setLocateResult((prev) =>
                  prev && prev.page === nextP && prev.query_used === clientRes.query_used
                    ? { ...prev, all_matches: hits }
                    : prev,
                );
              }
            });
          }
          return;
        }
      } catch {
        // Fall through to server locate if client PDF search fails.
      }

      const params = new URLSearchParams();
      if (activeSearch.q) params.set("q", activeSearch.q);
      if (activeSearch.fq) params.set("fallback_q", activeSearch.fq);
      if (activeSearch.pageHint) params.set("page", String(activeSearch.pageHint));
      try {
        const res = await api<NonMotorPdfLocateResult>(
          `/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf/locate?${params.toString()}`,
        );
        if (!alive) return;
        setLocateResult(res);
        const effTotal = Math.max(1, doc?.page_count || 0, detectedPagesRef.current, res.total_pages || 0);
        const nextP = Math.max(1, Math.min(effTotal, Math.round(res.page || 1)));
        setViewPage(nextP);
        setFocusPage(nextP);
        setScrollNonce((n) => n + 1);
        setPageDraft(String(nextP));
        onPageChangeRef.current?.(nextP);
      } catch {
        if (alive) setLocateResult(null);
      } finally {
        if (alive) setLocating(false);
      }
    })();

    return () => {
      alive = false;
    };
  }, [doc, docCacheKey, fullDocKey, slot, activeSearch, sessionId]);

  function goToPage(next: number) {
    const clamped = clampPage(next);
    setViewPage(clamped);
    setFocusPage(clamped);
    setScrollNonce((n) => n + 1);
    setPageDraft(String(clamped));
    onPageChange?.(clamped);
    if (locateResult && locateResult.page !== clamped) setLocateResult(null);
  }

  const handleVisiblePageChange = useCallback((p: number) => {
    setViewPage(p);
    setPageDraft(String(p));
  }, []);

  const applyZoomDelta = useCallback((deltaPct: number) => {
    if (fitWidthRef.current) {
      fitWidthRef.current = false;
      setFitWidth(false);
      setZoomPct(Math.max(50, Math.min(300, Math.round(fitBasePctRef.current + deltaPct))));
      return;
    }
    setZoomPct((z) => Math.max(50, Math.min(300, Math.round(z + deltaPct))));
  }, []);

  const handleFitZoomPctChange = useCallback((pct: number) => {
    fitBasePctRef.current = pct;
  }, []);

  useEffect(() => {
    const el = paneRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      e.stopPropagation();
      const rawStep = -e.deltaY * 0.25;
      const step =
        rawStep > 0
          ? Math.max(5, Math.min(20, Math.round(rawStep)))
          : Math.min(-5, Math.max(-20, Math.round(rawStep)));
      applyZoomDelta(step);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [applyZoomDelta]);

  function runManualSearch() {
    const q = searchDraft.trim();
    if (!q) return;
    setActiveSearch({ q, fq: "", label: q, tone: "info", nonce: Date.now() });
  }

  function stepMatch(delta: number) {
    const allM = locateResult?.all_matches || [];
    if (!allM.length || !activeSearch) return;
    const curIdx = Math.max(0, allM.findIndex((m) => m.page === viewPage));
    const nextIdx = (curIdx + delta + allM.length) % allM.length;
    setActiveSearch({ ...activeSearch, pageHint: allM[nextIdx].page, nonce: Date.now() });
  }

  const meta = SLOT_META[slot];
  const annotatedParams = new URLSearchParams();
  if (activeSearch?.q) annotatedParams.set("q", activeSearch.q);
  if (activeSearch?.fq) annotatedParams.set("fallback_q", activeSearch.fq);
  if (activeSearch?.label) annotatedParams.set("label", activeSearch.label);
  if (viewPage > 0) annotatedParams.set("page", String(viewPage));
  const annotatedBase = doc
    ? `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf/annotated`
    : "";
  const annotatedOpenUrl = doc
    ? `${annotatedBase}${annotatedParams.toString() ? `?${annotatedParams.toString()}` : ""}#page=${viewPage}`
    : "";
  const downloadParams = new URLSearchParams(annotatedParams);
  downloadParams.set("download", "1");
  const annotatedDownloadUrl = doc ? `${annotatedBase}?${downloadParams.toString()}` : "";
  const rawPdfUrl = doc
    ? `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf#page=${viewPage}`
    : "";

  const matches = locateResult?.all_matches || [];
  const matchIdx = Math.max(0, matches.findIndex((m) => m.page === viewPage));

  return (
    <div ref={paneRef} data-testid={`pdf-pane-${slot}`} className="flex h-full min-h-0 flex-col bg-white overflow-hidden">
      <div className="flex flex-col gap-1.5 border-b border-[var(--rl-border)] bg-[#f8f9fa] px-2.5 py-1.5 shrink-0">
        <div className="flex items-center gap-1.5 w-full min-w-0">
          {pinnedMaster ? (
            <span className="inline-flex items-center gap-1 rounded-[4px] bg-[var(--rl-black)] px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white whitespace-nowrap shrink-0">
              <PushPin size={10} weight="fill" />
              {meta.shortLabel} · Master Key
            </span>
          ) : switchableSlots && switchableSlots.length > 0 && onSwitchSlot ? (
            <div className="inline-flex items-center rounded-[4px] border border-[var(--rl-border)] bg-white p-0.5 gap-0.5 shrink-0">
              {switchableSlots.map((s) => {
                const sDoc = documents?.[s];
                const active = s === slot;
                return (
                  <button
                    key={s}
                    type="button"
                    disabled={!sDoc}
                    onClick={() => onSwitchSlot(s)}
                    className={`rounded-[3px] px-1.5 py-0.5 text-[10.5px] font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                      active
                        ? "bg-[var(--rl-black)] text-white"
                        : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    {SLOT_META[s].step} {SLOT_META[s].shortLabel}
                  </button>
                );
              })}
            </div>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[10.5px] font-bold text-[var(--rl-text-strong)]">
              {meta.step} {meta.shortLabel}
            </span>
          )}
          {doc && (
            <span className="truncate min-w-0 flex-1 text-[10.5px] text-[var(--rl-text-muted)]" title={doc.original_filename}>
              {doc.original_filename}
            </span>
          )}
        </div>

        {doc && (
          <div className="flex items-center gap-1 shrink-0">
            <a
              href={annotatedDownloadUrl}
              download={`highlighted_${doc.original_filename}`}
              title="Download PDF with all differences automatically highlighted"
              className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-black)] bg-[var(--rl-black)] px-1.5 py-0.5 text-[10.5px] font-semibold text-white whitespace-nowrap shrink-0 hover:opacity-90"
            >
              <DownloadSimple size={11} weight="bold" className="shrink-0" />
              Download
            </a>
            <a
              href={annotatedOpenUrl}
              target="_blank"
              rel="noopener noreferrer"
              title="Open PDF with highlighted differences in a new tab"
              className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)] whitespace-nowrap shrink-0 hover:border-[var(--rl-black)]"
            >
              <Highlighter size={11} weight="bold" className="text-[var(--rl-red)] shrink-0" />
              Highlighted PDF
            </a>
            <a
              href={rawPdfUrl}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Open original PDF in a new tab"
              title="Open original PDF in a new tab"
              className="inline-flex items-center rounded-[4px] border border-[var(--rl-border)] bg-white p-1 shrink-0 text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
            >
              <ArrowSquareOut size={11} weight="bold" />
            </a>
          </div>
        )}
      </div>

      {doc ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-1 border-b border-[var(--rl-border)] bg-white px-2.5 py-1 text-[10.5px] shrink-0">
            <div className="flex items-center gap-1 font-mono tabular-nums">
              <button
                type="button"
                disabled={viewPage <= 1}
                onClick={() => goToPage(viewPage - 1)}
                aria-label={`Previous page (${meta.shortLabel})`}
                className="rounded-[4px] border border-[var(--rl-border)] p-0.5 text-[var(--rl-text-strong)] disabled:opacity-40 hover:border-[var(--rl-black)] cursor-pointer"
              >
                <CaretLeft size={11} weight="bold" />
              </button>
              <input
                type="text"
                inputMode="numeric"
                aria-label={`Page number (${meta.shortLabel})`}
                value={pageDraft}
                onChange={(e) => setPageDraft(e.target.value)}
                onBlur={() => goToPage(Number(pageDraft))}
                onKeyDown={(e) => {
                  if (e.key === "Enter") goToPage(Number(pageDraft));
                }}
                className="w-8 rounded-[4px] border border-[var(--rl-border)] px-1 py-0.2 text-center font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)]"
              />
              <span className="text-[var(--rl-text-muted)]">/ {totalPages}</span>
              <button
                type="button"
                disabled={viewPage >= totalPages}
                onClick={() => goToPage(viewPage + 1)}
                aria-label={`Next page (${meta.shortLabel})`}
                className="rounded-[4px] border border-[var(--rl-border)] p-0.5 text-[var(--rl-text-strong)] disabled:opacity-40 hover:border-[var(--rl-black)] cursor-pointer"
              >
                <CaretRight size={11} weight="bold" />
              </button>
            </div>

            <div className="flex items-center gap-0.5">
              <button
                type="button"
                onClick={() => applyZoomDelta(-15)}
                aria-label="Zoom out"
                title="Zoom out (or hold Ctrl + Scroll)"
                className="rounded-[4px] border border-[var(--rl-border)] p-0.5 hover:border-[var(--rl-black)] cursor-pointer"
              >
                <MagnifyingGlassMinus size={11} weight="bold" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setFitWidth((v) => {
                    if (v) setZoomPct(Math.max(50, Math.min(300, fitBasePctRef.current)));
                    return !v;
                  });
                }}
                title="Fit Width (or hold Ctrl + Scroll to zoom 50%–300%)"
                className="rounded-[4px] border border-[var(--rl-border)] px-1.5 py-0.2 font-mono text-[10px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
              >
                {fitWidth ? "Fit" : `${zoomPct}%`}
              </button>
              <button
                type="button"
                onClick={() => applyZoomDelta(15)}
                aria-label="Zoom in"
                title="Zoom in (or hold Ctrl + Scroll)"
                className="rounded-[4px] border border-[var(--rl-border)] p-0.5 hover:border-[var(--rl-black)] cursor-pointer"
              >
                <MagnifyingGlassPlus size={11} weight="bold" />
              </button>
            </div>

            <div className="flex items-center gap-1 flex-1 min-w-[100px] max-w-[160px]">
              <input
                type="text"
                value={searchDraft}
                onChange={(e) => setSearchDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") runManualSearch();
                }}
                placeholder="Find…"
                className="w-full rounded-[4px] border border-[var(--rl-border)] px-1.5 py-0.2 text-[10.5px] text-[var(--rl-text-strong)] focus:border-[var(--rl-black)] focus:outline-none"
              />
              <button
                type="button"
                onClick={runManualSearch}
                aria-label="Find in PDF"
                className="rounded-[4px] border border-[var(--rl-border)] p-0.5 hover:border-[var(--rl-black)] cursor-pointer"
              >
                <MagnifyingGlass size={11} weight="bold" />
              </button>
            </div>
          </div>

          {(locating || activeSearch) && (
            <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] bg-[#f8f9fa] px-2.5 py-1 text-[10.5px] shrink-0">
              <div className="flex items-center gap-1.5 min-w-0 truncate text-[var(--rl-text-strong)]">
                {locating && <Spinner size={11} className="shrink-0" />}
                <span className="truncate font-medium">
                  {locating
                    ? `Locating "${activeSearch?.label || activeSearch?.q}"…`
                    : locateResult?.match_kind === "page_only"
                      ? `p.${focusPage} · no exact text match`
                      : `${activeSearch?.label || locateResult?.query_used} (${locateResult?.match_kind || "match"})`}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0 font-mono text-[10px]">
                {matches.length > 1 && (
                  <>
                    <button type="button" onClick={() => stepMatch(-1)} className="rounded-[3px] border border-[var(--rl-border)] bg-white px-1 py-0.2 hover:border-[var(--rl-black)] cursor-pointer">
                      Prev
                    </button>
                    <span className="text-[var(--rl-text-muted)] tabular-nums">
                      {matchIdx + 1}/{matches.length}
                    </span>
                    <button type="button" onClick={() => stepMatch(1)} className="rounded-[3px] border border-[var(--rl-border)] bg-white px-1 py-0.2 hover:border-[var(--rl-black)] cursor-pointer">
                      Next
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setActiveSearch(null);
                    setLocateResult(null);
                  }}
                  className="rounded-[3px] border border-[var(--rl-border)] bg-white px-1 py-0.2 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                >
                  Clear
                </button>
              </div>
            </div>
          )}

          <PdfPageStage
            sessionId={sessionId}
            slot={slot}
            docCacheKey={docCacheKey}
            focusPage={focusPage}
            scrollNonce={scrollNonce}
            zoomPct={zoomPct}
            fitWidth={fitWidth}
            boxes={locateResult?.page === focusPage ? locateResult.boxes : []}
            activeBoxIndex={0}
            tone={activeSearch?.tone || "diff"}
            highlightNonce={activeSearch?.nonce || target.nonce}
            label={activeSearch?.label}
            filename={doc.original_filename}
            autoTargets={autoTargets}
            onTotalPages={setDetectedPages}
            onVisiblePageChange={handleVisiblePageChange}
            onPdfLoaded={handlePdfLoaded}
            onFitZoomPctChange={handleFitZoomPctChange}
          />
        </>
      ) : (
        <div className="flex-1 grid place-items-center p-5 text-center text-[12px] text-[var(--rl-text-muted)]">
          {emptyMessage || `Upload a PDF into ${meta.label} to inspect it here.`}
        </div>
      )}
    </div>
  );
}
