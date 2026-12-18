import type { PDFDocumentProxy } from "pdfjs-dist";
import type { TextContent } from "pdfjs-dist/types/src/display/api";
import { API_BASE } from "@/lib/api";
import type { NonMotorSlotKey } from "../types";

type PdfJsModule = typeof import("pdfjs-dist");

let pdfJsPromise: Promise<PdfJsModule> | null = null;
const docCache = new Map<string, Promise<PDFDocumentProxy>>();
const textCache = new Map<string, Promise<TextContent>>();
const MAX_CACHED_DOCS = 24;
const MAX_CACHED_TEXT_PAGES = 250;

export async function loadPdfJs(): Promise<PdfJsModule> {
  if (!pdfJsPromise) {
    pdfJsPromise = import("pdfjs-dist").then((mod) => {
      if (typeof window !== "undefined") {
        mod.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
      }
      return mod;
    });
  }
  return pdfJsPromise;
}

export function getCachedPdfDocument(
  sessionId: string,
  slot: NonMotorSlotKey,
  docCacheKey: string,
  retryTick = 0,
): Promise<PDFDocumentProxy> {
  const key = `${sessionId}:${slot}:${docCacheKey}:${retryTick}`;
  const existing = docCache.get(key);
  if (existing) {
    docCache.delete(key);
    docCache.set(key, existing);
    return existing;
  }

  const url = `${API_BASE}/non-motor/sessions/${encodeURIComponent(sessionId)}/documents/${slot}/pdf`;
  const promise = (async () => {
    const [pdfjs, res] = await Promise.all([
      loadPdfJs(),
      fetch(url, { credentials: "include" }),
    ]);
    if (!res.ok) {
      throw new Error(`Failed to fetch PDF (${res.status})`);
    }
    const buffer = await res.arrayBuffer();
    const loadingTask = pdfjs.getDocument({ data: new Uint8Array(buffer) });
    return await loadingTask.promise;
  })().catch((err) => {
    docCache.delete(key);
    throw err;
  });

  if (docCache.size >= MAX_CACHED_DOCS) {
    const oldestKey = docCache.keys().next().value;
    if (oldestKey) docCache.delete(oldestKey);
  }
  docCache.set(key, promise);
  return promise;
}

export function preloadPdfDocument(
  sessionId: string,
  slot: NonMotorSlotKey,
  docCacheKey: string,
): void {
  if (typeof window === "undefined") return;
  void getCachedPdfDocument(sessionId, slot, docCacheKey).catch(() => {
    // Silent background preload; errors surface on explicit render/retry.
  });
}

export function getCachedPageTextContent(
  docKey: string,
  pageNumber: number,
  pdfDoc: PDFDocumentProxy,
): Promise<TextContent> {
  const key = `${docKey}:p${pageNumber}`;
  const existing = textCache.get(key);
  if (existing) {
    textCache.delete(key);
    textCache.set(key, existing);
    return existing;
  }
  const promise = pdfDoc
    .getPage(pageNumber)
    .then((page) => page.getTextContent())
    .catch((err) => {
      textCache.delete(key);
      throw err;
    });
  if (textCache.size >= MAX_CACHED_TEXT_PAGES) {
    const oldestKey = textCache.keys().next().value;
    if (oldestKey) textCache.delete(oldestKey);
  }
  textCache.set(key, promise);
  return promise;
}
