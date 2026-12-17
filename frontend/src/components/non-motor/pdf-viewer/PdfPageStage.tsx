"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowCounterClockwise } from "@phosphor-icons/react";
import { API_BASE } from "@/lib/api";
import { Button } from "@/components/ui/button";
import type { NonMotorPdfLocateBox, NonMotorSlotKey } from "../types";

type PdfPageStageProps = {
  sessionId: string;
  slot: NonMotorSlotKey;
  pageNumber: number;
  zoomPct: number;
  fitWidth: boolean;
  boxes: NonMotorPdfLocateBox[];
  activeBoxIndex: number;
  tone: "diff" | "match" | "info";
  highlightNonce: number;
  label?: string | null;
  filename: string;
};

export function PdfPageStage({
  sessionId,
  slot,
  pageNumber,
  zoomPct,
  fitWidth,
  boxes,
  activeBoxIndex,
  tone,
  highlightNonce,
  label,
  filename,
}: PdfPageStageProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const activeBoxRef = useRef<HTMLDivElement | null>(null);
  const [imgState, setImgState] = useState<"loading" | "loaded" | "error">("loading");
  const [retryTick, setRetryTick] = useState(0);

  const pageUrl = `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf/page/${pageNumber}?scale=2.0${retryTick ? `&r=${retryTick}` : ""}`;

  useEffect(() => {
    setImgState("loading");
  }, [pageUrl]);

  useEffect(() => {
    if (imgState !== "loaded") return;
    if (boxes.length > 0 && activeBoxRef.current) {
      const raf = requestAnimationFrame(() => {
        activeBoxRef.current?.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      });
      return () => cancelAnimationFrame(raf);
    }
    if (boxes.length === 0 && scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = 0;
    }
  }, [imgState, boxes, activeBoxIndex, highlightNonce, pageNumber]);

  const primaryRing = tone === "diff" ? "ring-2 ring-[var(--rl-red)]" : "ring-2 ring-[var(--rl-black)]";
  const secondaryRing = tone === "diff" ? "ring-1 ring-[var(--rl-red)]" : "ring-1 ring-[var(--rl-black)]";
  const boxFill = (isPrimary: boolean) =>
    tone === "diff"
      ? isPrimary ? "rgba(237, 28, 36, 0.18)" : "rgba(237, 28, 36, 0.08)"
      : isPrimary ? "rgba(27, 23, 23, 0.14)" : "rgba(27, 23, 23, 0.07)";

  return (
    <div
      ref={scrollContainerRef}
      className="flex-1 min-h-0 overflow-auto bg-[#f0f1f4] p-3.5 flex justify-center items-start"
    >
      <div
        className={`relative bg-white border border-[var(--rl-border)] shadow-[var(--rl-shadow)] ${
          fitWidth ? "w-full" : "inline-block shrink-0"
        }`}
        style={fitWidth ? undefined : { width: `${Math.round((zoomPct / 100) * 680)}px` }}
      >
        {imgState === "loading" && (
          <div className="min-h-[420px] w-full animate-pulse bg-[#f5f5f7] flex items-center justify-center text-[12px] font-mono text-[var(--rl-text-muted)]">
            Rendering page {pageNumber}…
          </div>
        )}
        {imgState === "error" ? (
          <div className="min-h-[320px] w-full flex flex-col items-center justify-center gap-2.5 p-6 text-center">
            <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Could not render page {pageNumber}
            </div>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              icon={<ArrowCounterClockwise size={13} weight="bold" />}
              onClick={() => setRetryTick((n) => n + 1)}
            >
              Retry Page
            </Button>
          </div>
        ) : (
          <img
            src={pageUrl}
            alt={`${filename} page ${pageNumber}`}
            onLoad={() => setImgState("loaded")}
            onError={() => setImgState("error")}
            className={`block select-none ${fitWidth ? "w-full h-auto" : "w-full h-auto"} ${
              imgState === "loading" ? "opacity-0 h-0 overflow-hidden" : "opacity-100"
            }`}
          />
        )}

        {imgState === "loaded" &&
          boxes.map((box, idx) => {
            const isPrimary = idx === activeBoxIndex || (activeBoxIndex >= boxes.length && idx === 0);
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
                  backgroundColor: boxFill(isPrimary),
                }}
                className={`absolute pointer-events-none rounded-[2px] transition-all duration-200 ${
                  isPrimary ? primaryRing : secondaryRing
                }`}
              >
                {isPrimary && label && (
                  <span className="absolute -top-5 left-0 max-w-[220px] truncate rounded-[3px] bg-[var(--rl-black)] px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-white shadow-sm">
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
