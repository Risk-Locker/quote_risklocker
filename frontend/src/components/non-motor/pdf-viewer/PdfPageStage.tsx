"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowCounterClockwise } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorPdfLocateBox, NonMotorSlotKey } from "../types";
import { getCachedPdfDocument, loadPdfJs } from "./pdfDocumentCache";

export type PdfHighlightTone = "diff" | "review" | "match" | "info";

type PdfPageStageProps = {
  sessionId: string;
  slot: NonMotorSlotKey;
  docCacheKey: string;
  pageNumber: number;
  zoomPct: number;
  fitWidth: boolean;
  boxes: NonMotorPdfLocateBox[];
  activeBoxIndex: number;
  tone: PdfHighlightTone;
  highlightNonce: number;
  label?: string | null;
  filename: string;
  onTotalPages?: (total: number) => void;
};

function getHighlightClasses(tone: PdfHighlightTone, isPrimary: boolean) {
  if (tone === "diff") {
    return {
      ring: isPrimary ? "ring-2 ring-[var(--rl-red)]" : "ring-1 ring-[var(--rl-red)]",
      bg: isPrimary ? "rgba(237, 28, 36, 0.20)" : "rgba(237, 28, 36, 0.10)",
    };
  }
  if (tone === "review") {
    return {
      ring: isPrimary ? "ring-2 ring-amber-500" : "ring-1 ring-amber-500",
      bg: isPrimary ? "rgba(245, 158, 11, 0.24)" : "rgba(245, 158, 11, 0.12)",
    };
  }
  if (tone === "match") {
    return {
      ring: isPrimary ? "ring-2 ring-emerald-600" : "ring-1 ring-emerald-600",
      bg: isPrimary ? "rgba(16, 185, 129, 0.20)" : "rgba(16, 185, 129, 0.10)",
    };
  }
  return {
    ring: isPrimary ? "ring-2 ring-[var(--rl-black)]" : "ring-1 ring-[var(--rl-black)]",
    bg: isPrimary ? "rgba(27, 23, 23, 0.14)" : "rgba(27, 23, 23, 0.07)",
  };
}

export function PdfPageStage({
  sessionId,
  slot,
  docCacheKey,
  pageNumber,
  zoomPct,
  fitWidth,
  boxes,
  activeBoxIndex,
  tone,
  highlightNonce,
  label,
  filename,
  onTotalPages,
}: PdfPageStageProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const activeBoxRef = useRef<HTMLDivElement | null>(null);

  const [renderState, setRenderState] = useState<"loading" | "loaded" | "error">("loading");
  const [pageSize, setPageSize] = useState<{ width: number; height: number; scale: number }>({
    width: 620,
    height: 840,
    scale: 1,
  });
  const [containerWidth, setContainerWidth] = useState<number>(620);
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect?.width;
      if (w && w > 80) {
        setContainerWidth((prev) => (Math.abs(prev - w) >= 4 ? Math.floor(w) : prev));
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    let cancelled = false;
    let renderTask: { cancel: () => void; promise: Promise<void> } | null = null;
    let textLayerTask: { cancel: () => void } | null = null;

    setRenderState("loading");

    (async () => {
      try {
        const [pdfjs, pdfDoc] = await Promise.all([
          loadPdfJs(),
          getCachedPdfDocument(sessionId, slot, docCacheKey, retryTick),
        ]);
        if (cancelled) return;
        onTotalPages?.(pdfDoc.numPages);

        const safePage = Math.max(1, Math.min(pdfDoc.numPages, Math.round(pageNumber || 1)));
        const page = await pdfDoc.getPage(safePage);
        if (cancelled) return;

        const baseViewport = page.getViewport({ scale: 1 });
        const targetCssWidth = fitWidth
          ? Math.max(240, containerWidth - 28)
          : Math.max(240, Math.round((zoomPct / 100) * 680));
        const scale = targetCssWidth / Math.max(1, baseViewport.width);
        const viewport = page.getViewport({ scale });

        const canvas = canvasRef.current;
        if (!canvas || cancelled) return;
        const dpr = typeof window !== "undefined" ? Math.min(window.devicePixelRatio || 1, 2.5) : 1;
        canvas.width = Math.max(1, Math.floor(viewport.width * dpr));
        canvas.height = Math.max(1, Math.floor(viewport.height * dpr));
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;

        setPageSize({ width: viewport.width, height: viewport.height, scale: viewport.scale });

        const task = page.render({
          canvas,
          viewport,
          transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined,
        });
        renderTask = task;
        await task.promise;
        if (cancelled) return;

        const textHost = textLayerRef.current;
        if (textHost) {
          textHost.innerHTML = "";
          textHost.style.setProperty("--total-scale-factor", String(viewport.scale));
          const textContent = await page.getTextContent();
          if (cancelled) return;
          const tl = new pdfjs.TextLayer({
            textContentSource: textContent,
            container: textHost,
            viewport,
          });
          textLayerTask = tl;
          await tl.render();
        }

        if (!cancelled) setRenderState("loaded");
      } catch (err) {
        if (cancelled) return;
        const name = err && typeof err === "object" && "name" in err ? String((err as { name: unknown }).name) : "";
        if (name === "RenderingCancelledException" || name === "AbortException") return;
        setRenderState("error");
      }
    })();

    return () => {
      cancelled = true;
      try { renderTask?.cancel(); } catch {}
      try { textLayerTask?.cancel(); } catch {}
    };
  }, [sessionId, slot, docCacheKey, pageNumber, zoomPct, fitWidth, containerWidth, retryTick, onTotalPages]);

  useEffect(() => {
    if (renderState !== "loaded") return;
    if (boxes.length > 0 && activeBoxRef.current) {
      const raf = requestAnimationFrame(() => {
        activeBoxRef.current?.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      });
      return () => cancelAnimationFrame(raf);
    }
    if (boxes.length === 0 && scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = 0;
    }
  }, [renderState, boxes, activeBoxIndex, highlightNonce, pageNumber]);

  return (
    <div
      ref={scrollContainerRef}
      className="flex-1 min-h-0 overflow-auto bg-[#f0f1f4] p-3 flex justify-center items-start"
    >
      <div
        aria-label={`${filename} page ${pageNumber}`}
        className="relative bg-white border border-[var(--rl-border)] shadow-[var(--rl-shadow)] shrink-0"
        style={{
          width: `${pageSize.width}px`,
          minHeight: renderState === "error" ? "260px" : `${pageSize.height}px`,
          ["--scale-round-x" as string]: "1px",
          ["--scale-round-y" as string]: "1px",
        }}
      >
        {renderState === "loading" && (
          <div className="absolute inset-0 z-10 bg-[#f8f9fa]/85 flex items-center justify-center text-[11.5px] font-mono text-[var(--rl-text-muted)]">
            Rendering page {pageNumber}…
          </div>
        )}

        {renderState === "error" ? (
          <div className="min-h-[260px] w-full flex flex-col items-center justify-center gap-2.5 p-6 text-center">
            <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Could not load PDF page {pageNumber}
            </div>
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
        ) : (
          <>
            <canvas ref={canvasRef} className="block" />
            <div
              ref={textLayerRef}
              className="rl-pdf-text-layer"
              style={{ ["--total-scale-factor" as string]: String(pageSize.scale) }}
            />
          </>
        )}

        {renderState !== "error" &&
          boxes.map((box, idx) => {
            const isPrimary = idx === activeBoxIndex || (activeBoxIndex >= boxes.length && idx === 0);
            const styles = getHighlightClasses(tone, isPrimary);
            return (
              <div
                key={`${box.x0}-${box.y0}-${idx}`}
                ref={isPrimary ? activeBoxRef : undefined}
                data-testid="pdf-highlight-box"
                style={{
                  left: `${box.x0 * 100}%`,
                  top: `${box.y0 * 100}%`,
                  width: `${Math.max(0.6, (box.x1 - box.x0) * 100)}%`,
                  height: `${Math.max(1.0, (box.y1 - box.y0) * 100)}%`,
                  backgroundColor: styles.bg,
                }}
                className={`absolute z-10 pointer-events-none rounded-[2px] transition-all duration-150 ${styles.ring}`}
              >
                {isPrimary && label && (
                  <span className="absolute -top-5 left-0 max-w-[210px] truncate rounded-[3px] bg-[var(--rl-black)] px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-white shadow-sm">
                    {label}
                  </span>
                )}
              </div>
            );
          })}
      </div>
    </div>
  );
}
