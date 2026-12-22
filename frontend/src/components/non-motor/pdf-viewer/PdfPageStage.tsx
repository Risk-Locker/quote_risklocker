"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { ArrowCounterClockwise } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorPdfLocateBox, NonMotorSlotKey } from "../types";
import type { AutoHighlightTarget } from "./pdfClientSearch";
import { PdfContinuousPage, type PdfHighlightTone } from "./PdfContinuousPage";
import { getCachedPdfDocument } from "./pdfDocumentCache";

export type { PdfHighlightTone };

type PdfPageStageProps = {
  sessionId: string;
  slot: NonMotorSlotKey;
  docCacheKey: string;
  focusPage: number;
  scrollNonce: number;
  zoomPct: number;
  fitWidth: boolean;
  boxes: NonMotorPdfLocateBox[];
  activeBoxIndex: number;
  tone: PdfHighlightTone;
  highlightNonce: number;
  label?: string | null;
  filename: string;
  autoTargets?: AutoHighlightTarget[];
  onTotalPages?: (total: number) => void;
  onVisiblePageChange?: (page: number) => void;
  onPdfLoaded?: (pdfDoc: PDFDocumentProxy) => void;
  onFitZoomPctChange?: (pct: number) => void;
};

export function PdfPageStage({
  sessionId,
  slot,
  docCacheKey,
  focusPage,
  scrollNonce,
  zoomPct,
  fitWidth,
  boxes,
  activeBoxIndex,
  tone,
  highlightNonce,
  label,
  autoTargets = [],
  onTotalPages,
  onVisiblePageChange,
  onPdfLoaded,
  onFitZoomPctChange,
}: PdfPageStageProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const pageRefs = useRef<Map<number, HTMLDivElement>>(new Map());
  const activeBoxRef = useRef<HTMLDivElement | null>(null);

  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [loadState, setLoadState] = useState<"loading" | "loaded" | "error">("loading");
  const [aspectRatio, setAspectRatio] = useState<number>(1.414);
  const [containerWidth, setContainerWidth] = useState<number>(620);
  const [retryTick, setRetryTick] = useState(0);
  const [renderedTick, setRenderedTick] = useState(0);

  const onTotalPagesRef = useRef(onTotalPages);
  const onPdfLoadedRef = useRef(onPdfLoaded);
  const onFitZoomPctChangeRef = useRef(onFitZoomPctChange);
  useEffect(() => {
    onTotalPagesRef.current = onTotalPages;
    onPdfLoadedRef.current = onPdfLoaded;
    onFitZoomPctChangeRef.current = onFitZoomPctChange;
  }, [onTotalPages, onPdfLoaded, onFitZoomPctChange]);

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const initW = el.clientWidth;
    if (initW > 80) setContainerWidth(Math.floor(initW));
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect?.width;
      if (w && w > 80) {
        setContainerWidth((prev) => (Math.abs(prev - w) >= 4 ? Math.floor(w) : prev));
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const displayCssWidth = fitWidth
    ? Math.max(160, containerWidth - 24)
    : Math.max(160, Math.round((zoomPct / 100) * 680));

  const [renderCssWidth, setRenderCssWidth] = useState<number>(displayCssWidth);

  useEffect(() => {
    const fitPct = Math.max(40, Math.min(200, Math.round(((containerWidth - 28) / 680) * 100)));
    onFitZoomPctChangeRef.current?.(fitPct);
  }, [containerWidth]);

  // Debounce heavy PDF.js canvas redraws by 200ms while CSS scales instantaneously at 60fps
  useEffect(() => {
    const t = setTimeout(() => {
      setRenderCssWidth((prev) => (Math.abs(prev - displayCssWidth) >= 2 ? displayCssWidth : prev));
    }, 200);
    return () => clearTimeout(t);
  }, [displayCssWidth]);

  useEffect(() => {
    let alive = true;
    setLoadState("loading");
    setPdfDoc(null);
    pageRefs.current.clear();

    void getCachedPdfDocument(sessionId, slot, docCacheKey, retryTick)
      .then(async (doc) => {
        if (!alive) return;
        onTotalPagesRef.current?.(doc.numPages);
        onPdfLoadedRef.current?.(doc);
        try {
          const p1 = await doc.getPage(1);
          const vp = p1.getViewport({ scale: 1 });
          if (alive && vp.width > 0) setAspectRatio(vp.height / vp.width);
        } catch {}
        if (alive) {
          setPdfDoc(doc);
          setLoadState("loaded");
        }
      })
      .catch(() => {
        if (alive) setLoadState("error");
      });
    return () => {
      alive = false;
    };
  }, [sessionId, slot, docCacheKey, retryTick]);

  // Track visible page while scrolling normally
  useEffect(() => {
    const root = scrollContainerRef.current;
    if (!root || !pdfDoc || typeof IntersectionObserver === "undefined") return;
    const ratios = new Map<number, number>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          const p = Number(e.target.getAttribute("data-page-number") || 0);
          if (p > 0) ratios.set(p, e.intersectionRatio);
        }
        let bestPage = 0;
        let bestRatio = 0;
        ratios.forEach((r, p) => {
          if (r > bestRatio) {
            bestRatio = r;
            bestPage = p;
          }
        });
        if (bestPage > 0 && bestRatio > 0.15) onVisiblePageChange?.(bestPage);
      },
      { root, threshold: [0.15, 0.4, 0.7] },
    );
    pageRefs.current.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [pdfDoc, onVisiblePageChange]);

  // Immediate scroll to target page on click/page navigation
  useEffect(() => {
    if (loadState !== "loaded" || !pdfDoc) return;
    const pageEl = pageRefs.current.get(Math.max(1, Math.min(pdfDoc.numPages, focusPage)));
    if (pageEl) {
      pageEl.scrollIntoView({ behavior: "auto", block: "start" });
    }
  }, [loadState, pdfDoc, focusPage, scrollNonce]);

  // Smooth-center the exact highlight box once available
  useEffect(() => {
    if (loadState !== "loaded" || !boxes.length || !activeBoxRef.current) return;
    const raf = requestAnimationFrame(() => {
      activeBoxRef.current?.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    });
    return () => cancelAnimationFrame(raf);
  }, [loadState, boxes, activeBoxIndex, highlightNonce, renderedTick]);

  const registerPageRef = useCallback((pno: number, el: HTMLDivElement | null) => {
    if (el) pageRefs.current.set(pno, el);
    else pageRefs.current.delete(pno);
  }, []);

  const registerActiveBoxRef = useCallback((el: HTMLDivElement | null) => {
    activeBoxRef.current = el;
  }, []);

  const handleRenderedPage = useCallback((pno: number) => {
    if (pno === focusPage) setRenderedTick((n) => n + 1);
  }, [focusPage]);

  const pageNumbers = pdfDoc ? Array.from({ length: pdfDoc.numPages }, (_, i) => i + 1) : [];

  return (
    <div
      ref={scrollContainerRef}
      className="flex-1 min-h-0 overflow-auto overscroll-contain bg-[#f0f1f4] p-3 flex flex-col items-center gap-3"
    >
      {loadState === "loading" && (
        <div className="min-h-[360px] w-full flex items-center justify-center text-[11.5px] font-mono text-[var(--rl-text-muted)]">
          Loading PDF…
        </div>
      )}

      {loadState === "error" && (
        <div className="min-h-[260px] w-full flex flex-col items-center justify-center gap-2.5 p-6 text-center bg-white border border-[var(--rl-border)]">
          <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Could not load PDF document</div>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            icon={<ArrowCounterClockwise size={13} weight="bold" />}
            onClick={() => setRetryTick((n) => n + 1)}
          >
            Retry PDF
          </Button>
        </div>
      )}

      {loadState === "loaded" &&
        pdfDoc &&
        pageNumbers.map((pno) => (
          <PdfContinuousPage
            key={`${docCacheKey}-p${pno}`}
            pdfDoc={pdfDoc}
            docKey={`${sessionId}:${slot}:${docCacheKey}`}
            pageNumber={pno}
            displayCssWidth={displayCssWidth}
            renderCssWidth={renderCssWidth}
            aspectRatio={aspectRatio}
            focusBoxes={pno === focusPage ? boxes : []}
            activeBoxIndex={activeBoxIndex}
            tone={tone}
            label={label}
            autoTargets={autoTargets}
            registerPageRef={registerPageRef}
            registerActiveBoxRef={registerActiveBoxRef}
            onRenderedPage={handleRenderedPage}
          />
        ))}
    </div>
  );
}
