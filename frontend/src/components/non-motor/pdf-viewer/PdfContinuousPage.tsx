"use client";

import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import type { NonMotorPdfLocateBox } from "../types";
import { findPageAutoHighlights, type AutoHighlightBox, type AutoHighlightTarget } from "./pdfClientSearch";
import { getCachedPageTextContent, loadPdfJs } from "./pdfDocumentCache";

export type PdfHighlightTone = "diff" | "review" | "match" | "info";

function getHighlightClasses(tone: PdfHighlightTone, isPrimary: boolean) {
  if (tone === "diff") {
    return {
      ring: isPrimary ? "ring-2 ring-[var(--rl-red)]" : "ring-1 ring-[var(--rl-red)]",
      bg: isPrimary ? "rgba(237, 28, 36, 0.22)" : "rgba(237, 28, 36, 0.10)",
    };
  }
  if (tone === "review") {
    return {
      ring: isPrimary ? "ring-2 ring-amber-500" : "ring-1 ring-amber-500",
      bg: isPrimary ? "rgba(245, 158, 11, 0.26)" : "rgba(245, 158, 11, 0.12)",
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

type PdfContinuousPageProps = {
  pdfDoc: PDFDocumentProxy;
  docKey: string;
  pageNumber: number;
  displayCssWidth: number;
  renderCssWidth: number;
  aspectRatio: number;
  focusBoxes: NonMotorPdfLocateBox[];
  activeBoxIndex: number;
  tone: PdfHighlightTone;
  label?: string | null;
  autoTargets: AutoHighlightTarget[];
  registerPageRef: (pageNumber: number, el: HTMLDivElement | null) => void;
  registerActiveBoxRef: (el: HTMLDivElement | null) => void;
  onRenderedPage?: (pageNumber: number) => void;
};

export function PdfContinuousPage({
  pdfDoc,
  docKey,
  pageNumber,
  displayCssWidth,
  renderCssWidth,
  aspectRatio,
  focusBoxes,
  activeBoxIndex,
  tone,
  label,
  autoTargets,
  registerPageRef,
  registerActiveBoxRef,
  onRenderedPage,
}: PdfContinuousPageProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const [inView, setInView] = useState(pageNumber <= 2 || focusBoxes.length > 0);
  const [renderedAspect, setRenderedAspect] = useState<number>(aspectRatio);
  const [renderedScale, setRenderedScale] = useState<number>(1);
  const [rendered, setRendered] = useState(false);
  const [autoBoxes, setAutoBoxes] = useState<AutoHighlightBox[]>([]);

  useEffect(() => {
    setRenderedAspect(aspectRatio);
  }, [aspectRatio]);

  useEffect(() => {
    if (focusBoxes.length > 0) setInView(true);
  }, [focusBoxes.length]);

  useEffect(() => {
    const el = hostRef.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) setInView(true);
      },
      { rootMargin: "320px 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!inView) return;
    let cancelled = false;
    let renderTask: { cancel: () => void; promise: Promise<void> } | null = null;
    let textLayerTask: { cancel: () => void } | null = null;

    (async () => {
      try {
        const [pdfjs, page] = await Promise.all([loadPdfJs(), pdfDoc.getPage(pageNumber)]);
        if (cancelled) return;

        const baseVp = page.getViewport({ scale: 1 });
        const scale = renderCssWidth / Math.max(1, baseVp.width);
        const viewport = page.getViewport({ scale });
        if (baseVp.width > 0) setRenderedAspect(baseVp.height / baseVp.width);
        setRenderedScale(viewport.scale);

        const canvas = canvasRef.current;
        if (!canvas || cancelled) return;
        const dpr = typeof window !== "undefined" ? Math.min(window.devicePixelRatio || 1, 1.75) : 1;
        canvas.width = Math.max(1, Math.floor(viewport.width * dpr));
        canvas.height = Math.max(1, Math.floor(viewport.height * dpr));
        canvas.style.width = "100%";
        canvas.style.height = "100%";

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
          textHost.replaceChildren();
          textHost.style.setProperty("--total-scale-factor", String(viewport.scale));
          const textContent = await getCachedPageTextContent(docKey, pageNumber, pdfDoc);
          if (cancelled) return;
          const tl = new pdfjs.TextLayer({
            textContentSource: textContent,
            container: textHost,
            viewport,
          });
          textLayerTask = tl;
          await tl.render();
        }
        if (!cancelled) {
          setRendered(true);
          onRenderedPage?.(pageNumber);
        }
      } catch (err) {
        if (cancelled) return;
        const name = err && typeof err === "object" && "name" in err ? String((err as { name: unknown }).name) : "";
        if (name === "RenderingCancelledException" || name === "AbortException") return;
      }
    })();

    return () => {
      cancelled = true;
      try { renderTask?.cancel(); } catch {}
      try { textLayerTask?.cancel(); } catch {}
    };
  }, [inView, pdfDoc, docKey, pageNumber, renderCssWidth, onRenderedPage]);

  useEffect(() => {
    if (!inView || !autoTargets.length) {
      setAutoBoxes([]);
      return;
    }
    let alive = true;
    void findPageAutoHighlights(pdfDoc, docKey, pageNumber, autoTargets).then((res) => {
      if (alive) setAutoBoxes(res);
    });
    return () => {
      alive = false;
    };
  }, [inView, pdfDoc, docKey, pageNumber, autoTargets]);

  return (
    <div
      ref={(el) => {
        hostRef.current = el;
        registerPageRef(pageNumber, el);
      }}
      data-page-number={pageNumber}
      data-testid={`pdf-page-${pageNumber}`}
      className="relative mx-auto bg-white border border-[var(--rl-border)] shadow-[var(--rl-shadow)] shrink-0"
      style={{
        width: `${displayCssWidth}px`,
        height: `${Math.round(displayCssWidth * renderedAspect)}px`,
        ["--scale-round-x" as string]: "1px",
        ["--scale-round-y" as string]: "1px",
      }}
    >
      <span className="pointer-events-none absolute top-1.5 right-2 z-20 rounded-[3px] bg-black/55 px-1.5 py-0.2 font-mono text-[9.5px] font-semibold text-white">
        p.{pageNumber}
      </span>

      {inView ? (
        <>
          <canvas ref={canvasRef} className="block" />
          <div
            ref={textLayerRef}
            className="rl-pdf-text-layer"
            style={{ ["--total-scale-factor" as string]: String(renderedScale * (displayCssWidth / Math.max(1, renderCssWidth))) }}
          />
        </>
      ) : (
        <div className="h-full w-full flex items-center justify-center bg-[#f8f9fa] font-mono text-[11px] text-[var(--rl-text-muted)]">
          Page {pageNumber}
        </div>
      )}

      {rendered &&
        autoBoxes.map((ab, idx) => (
          <div
            key={`auto-${idx}-${ab.x0}-${ab.y0}`}
            title={`Difference: ${ab.label}`}
            style={{
              left: `${ab.x0 * 100}%`,
              top: `${ab.y0 * 100}%`,
              width: `${Math.max(0.6, (ab.x1 - ab.x0) * 100)}%`,
              height: `${Math.max(1.0, (ab.y1 - ab.y0) * 100)}%`,
              backgroundColor: ab.tone === "review" ? "rgba(245, 158, 11, 0.16)" : "rgba(237, 28, 36, 0.14)",
            }}
            className={`absolute z-10 pointer-events-none rounded-[2px] ${
              ab.tone === "review" ? "ring-1 ring-amber-500/60" : "ring-1 ring-[var(--rl-red)]/60"
            }`}
          />
        ))}

      {focusBoxes.map((box, idx) => {
        const isPrimary = idx === activeBoxIndex || (activeBoxIndex >= focusBoxes.length && idx === 0);
        const styles = getHighlightClasses(tone, isPrimary);
        return (
          <div
            key={`focus-${box.x0}-${box.y0}-${idx}`}
            ref={isPrimary ? registerActiveBoxRef : undefined}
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
  );
}
