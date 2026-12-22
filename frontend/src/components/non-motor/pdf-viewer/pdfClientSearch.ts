import type { PDFDocumentProxy } from "pdfjs-dist";
import type { TextItem } from "pdfjs-dist/types/src/display/api";
import type { NonMotorPdfLocateBox, NonMotorPdfLocateResult, NonMotorSessionDetail, NonMotorSlotKey } from "../types";
import { getCachedPageTextContent, loadPdfJs } from "./pdfDocumentCache";

const STOPWORDS = new Set(["the", "of", "to", "for", "and", "in", "on", "or", "a", "an", "by", "with", "as", "at", "is", "be"]);

export type AutoHighlightTarget = {
  label: string;
  tone: "diff" | "review";
  pageHint?: number;
  query: string;
  fallbackQuery?: string;
};

export type AutoHighlightBox = NonMotorPdfLocateBox & {
  tone: "diff" | "review";
  label: string;
};

function normText(s: string): string {
  return s.replace(/\s+/g, " ").trim().toLowerCase();
}

function stripCurrency(src: string): string {
  const low = src.toLowerCase();
  for (const pfx of ["rm ", "myr ", "rm", "myr"]) {
    if (low.startsWith(pfx)) {
      const rest = src.slice(pfx.length).trim();
      if (rest && /\d/.test(rest[0])) return rest;
    }
  }
  return "";
}

export function buildLocateCandidates(
  query: string,
  fallbackQuery: string,
): Array<{ term: string; kind: "exact" | "fallback" | "partial" }> {
  const out: Array<{ term: string; kind: "exact" | "fallback" | "partial" }> = [];
  const seen = new Set<string>();
  const add = (term: string, kind: "exact" | "fallback" | "partial") => {
    const clean = term.replace(/\s+/g, " ").trim();
    const low = clean.toLowerCase();
    if (clean.length >= 2 && !seen.has(low)) {
      seen.add(low);
      out.push({ term: clean, kind });
    }
  };
  const q = query.replace(/\s+/g, " ").trim();
  const fb = fallbackQuery.replace(/\s+/g, " ").trim();
  const addArrowSplit = (src: string, kind: "exact" | "fallback" | "partial") => {
    if (!src.includes("→")) return;
    for (const part of src.split("→")) {
      const cleaned = part.replace(/\([^)]*\)\s*$/, "").trim();
      if (cleaned.length >= 4) add(cleaned, kind);
    }
  };
  if (q) {
    if (q.includes("→")) addArrowSplit(q, "exact");
    add(q, "exact");
  }
  if (fb && fb.toLowerCase() !== q.toLowerCase()) {
    if (fb.includes("→")) addArrowSplit(fb, "fallback");
    add(fb, "fallback");
  }
  for (const [src, baseKind] of [
    [q, "partial"],
    [fb, "fallback"],
  ] as const) {
    if (!src) continue;
    const stripped = stripCurrency(src);
    if (stripped) add(stripped, baseKind);
    const words = src.split(" ");
    for (const winLen of [5, 3]) {
      if (words.length <= winLen) continue;
      let added = 0;
      for (let i = 0; i <= words.length - winLen; i++) {
        const win = words.slice(i, i + winLen);
        if (win.some((w) => !STOPWORDS.has(w.replace(/[.,;:()[\]{}]/g, "").toLowerCase()) && w.length >= 3)) {
          add(win.join(" "), "partial");
          if (++added >= 4) break;
        }
      }
    }
    for (const tok of words) {
      const cleaned = tok.replace(/^[.,;:()[\]{}]+|[.,;:()[\]{}]+$/g, "");
      if ((cleaned.match(/\d/g) || []).length >= 4) add(cleaned, "partial");
    }
  }
  return out;
}

export async function searchPageBoxesClient(
  pdfDoc: PDFDocumentProxy,
  docKey: string,
  pageNumber: number,
  term: string,
): Promise<NonMotorPdfLocateBox[]> {
  const needle = normText(term);
  if (needle.length < 2) return [];
  const [pdfjs, page, tc] = await Promise.all([
    loadPdfJs(),
    pdfDoc.getPage(pageNumber),
    getCachedPageTextContent(docKey, pageNumber, pdfDoc),
  ]);
  const viewport = page.getViewport({ scale: 1 });
  const vw = Math.max(1, viewport.width);
  const vh = Math.max(1, viewport.height);

  type SpanSeg = { start: number; end: number; item: TextItem };
  const segs: SpanSeg[] = [];
  let joined = "";
  for (const raw of tc.items) {
    const item = raw as TextItem;
    if (!item || typeof item.str !== "string") continue;
    const clean = item.str.replace(/\s+/g, " ");
    if (!clean.trim()) continue;
    if (joined.length > 0 && !joined.endsWith(" ") && !clean.startsWith(" ")) joined += " ";
    const start = joined.length;
    joined += clean;
    segs.push({ start, end: joined.length, item });
  }
  const haystack = joined.toLowerCase();
  if (!haystack.includes(needle)) return [];

  const rawBoxes: NonMotorPdfLocateBox[] = [];
  let pos = 0;
  while (rawBoxes.length < 16) {
    const idx = haystack.indexOf(needle, pos);
    if (idx === -1) break;
    const matchEnd = idx + needle.length;
    for (const seg of segs) {
      if (seg.end <= idx || seg.start >= matchEnd) continue;
      const segLen = Math.max(1, seg.end - seg.start);
      const fracStart = Math.max(0, (idx - seg.start) / segLen);
      const fracEnd = Math.min(1, (matchEnd - seg.start) / segLen);
      const m = pdfjs.Util.transform(viewport.transform, seg.item.transform);
      const fontH = Math.max(6, Math.hypot(seg.item.transform[2], seg.item.transform[3]) || seg.item.height || 10);
      const fullW = Math.max(4, seg.item.width * viewport.scale);
      const xStart = m[4] + fullW * fracStart;
      const xEnd = m[4] + fullW * fracEnd;
      const yBottom = m[5];
      const yTop = yBottom - fontH * viewport.scale;
      rawBoxes.push({
        x0: Math.max(0, (xStart - 3) / vw),
        y0: Math.max(0, (yTop - 2) / vh),
        x1: Math.min(1, (xEnd + 3) / vw),
        y1: Math.min(1, (yBottom + 2) / vh),
      });
    }
    pos = matchEnd;
  }

  rawBoxes.sort((a, b) => (Math.abs(a.y0 - b.y0) <= 0.008 ? a.x0 - b.x0 : a.y0 - b.y0));
  const merged: NonMotorPdfLocateBox[] = [];
  for (const b of rawBoxes) {
    const prev = merged[merged.length - 1];
    if (prev && Math.abs(prev.y0 - b.y0) <= 0.014 && b.x0 <= prev.x1 + 0.03) {
      prev.x0 = Math.min(prev.x0, b.x0);
      prev.y0 = Math.min(prev.y0, b.y0);
      prev.x1 = Math.max(prev.x1, b.x1);
      prev.y1 = Math.max(prev.y1, b.y1);
    } else {
      merged.push({ ...b });
    }
  }
  return merged.slice(0, 12);
}

export async function locateTextInPdfDocument(
  pdfDoc: PDFDocumentProxy,
  docKey: string,
  query: string,
  fallbackQuery: string,
  preferredPage?: number,
): Promise<NonMotorPdfLocateResult> {
  const totalPages = pdfDoc.numPages;
  const cands = buildLocateCandidates(query, fallbackQuery);
  const targetPage = preferredPage && preferredPage >= 1 && preferredPage <= totalPages ? preferredPage : 0;

  if (targetPage && cands.length) {
    for (const c of cands) {
      const found = await searchPageBoxesClient(pdfDoc, docKey, targetPage, c.term);
      if (found.length) {
        return {
          page: targetPage,
          total_pages: totalPages,
          match_kind: c.kind,
          query_used: c.term,
          boxes: found,
          all_matches: [{ page: targetPage, count: found.length, first_y: found[0].y0 }],
        };
      }
    }
  }

  const allMatches: NonMotorPdfLocateResult["all_matches"] = [];
  const scanLimit = Math.min(totalPages, 35);
  const scanTerms = cands.slice(0, 4);

  for (let pno = 1; pno <= scanLimit; pno++) {
    if (pno === targetPage) continue;
    for (const c of scanTerms) {
      const pBoxes = await searchPageBoxesClient(pdfDoc, docKey, pno, c.term);
      if (pBoxes.length) {
        return {
          page: pno,
          total_pages: totalPages,
          match_kind: c.kind as NonMotorPdfLocateResult["match_kind"],
          query_used: c.term,
          boxes: pBoxes,
          all_matches: [{ page: pno, count: pBoxes.length, first_y: pBoxes[0].y0 }],
        };
      }
    }
  }

  return {
    page: targetPage || 1,
    total_pages: totalPages,
    match_kind: "page_only",
    query_used: "",
    boxes: [],
    all_matches: allMatches,
  };
}

export async function findAllMatchesInPdfDocument(
  pdfDoc: PDFDocumentProxy,
  docKey: string,
  term: string,
  initialPage: number,
  maxPages = 35,
): Promise<NonMotorPdfLocateResult["all_matches"]> {
  const clean = term.trim();
  if (clean.length < 2) return [];
  const hits: NonMotorPdfLocateResult["all_matches"] = [];
  const limit = Math.min(pdfDoc.numPages, maxPages);
  for (let pno = 1; pno <= limit; pno++) {
    const pBoxes = await searchPageBoxesClient(pdfDoc, docKey, pno, clean);
    if (pBoxes.length) {
      hits.push({ page: pno, count: pBoxes.length, first_y: pBoxes[0].y0 });
      if (hits.length >= 12) break;
    }
  }
  if (!hits.some((h) => h.page === initialPage) && initialPage >= 1) {
    hits.push({ page: initialPage, count: 1, first_y: 0 });
  }
  hits.sort((a, b) => a.page - b.page);
  return hits;
}

export function collectAutoHighlightTargets(
  session: NonMotorSessionDetail | undefined,
  slot: NonMotorSlotKey,
): AutoHighlightTarget[] {
  const summary = session?.comparison_summary;
  if (!summary) return [];
  const pv =
    slot === "renewal_quotation"
      ? summary.pair_views?.existing_vs_quote
      : slot === "renewal_policy"
        ? summary.pair_views?.existing_vs_policy
        : summary.pair_views?.existing_vs_quote || summary.pair_views?.existing_vs_policy;
  const mcRows = pv?.must_check_rows || summary.must_check_rows || [];
  const fdRows = pv?.field_diffs || summary.field_diffs || [];
  const out: AutoHighlightTarget[] = [];
  const seen = new Set<string>();

  const pushTarget = (label: string, tone: "diff" | "review", val?: string | null) => {
    const q = String(val || "").trim();
    if (q.length < 2) return;
    const key = `${label}|${q}`.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ label, tone, query: q });
  };

  for (const r of mcRows) {
    if (r.key === "property_insured_items" || r.key === "chargeable_perils") continue;
    const v = r.semantic_verdict;
    const tone =
      v === "minor_wording"
        ? "review"
        : v === "material_diff" || r.status === "mismatch" || r.status === "changed" || r.status === "critical"
          ? "diff"
          : null;
    if (tone) pushTarget(r.label, tone, r.values?.[slot]);
  }
  for (const f of fdRows) {
    if (f.expected_to_differ || f.semantic_verdict === "expected_diff") continue;
    const tone =
      f.semantic_verdict === "minor_wording"
        ? "review"
        : f.semantic_verdict === "material_diff" || f.is_material
          ? "diff"
          : null;
    if (!tone) continue;
    const val = "values" in f ? f.values?.[slot] : slot === "existing_policy" ? f.base_value : f.target_value;
    pushTarget(f.label, tone, val);
  }
  return out.slice(0, 18);
}

export async function findPageAutoHighlights(
  pdfDoc: PDFDocumentProxy,
  docKey: string,
  pageNumber: number,
  targets: AutoHighlightTarget[],
): Promise<AutoHighlightBox[]> {
  if (!targets.length || pageNumber > 35) return [];
  const out: AutoHighlightBox[] = [];
  for (const t of targets) {
    const boxes = await searchPageBoxesClient(pdfDoc, docKey, pageNumber, t.query);
    for (const b of boxes.slice(0, 4)) {
      out.push({ ...b, tone: t.tone, label: t.label });
    }
  }
  return out;
}
