"use client";

import { useEffect, useMemo, useState } from "react";
import type { Layout, LayoutChangedMeta } from "react-resizable-panels";
import { ALL_COLLAPSIBLE_SECTIONS } from "../columns/aligned-tracks";
import {
  SLOT_ORDER,
  type NonMotorCheckPair,
  type NonMotorIssueSortMode,
  type NonMotorLayoutVariant,
  type NonMotorMatrixDisplayMode,
  type NonMotorSlotKey,
} from "../types";

export type NonMotorDockPaneId = "review" | "pdf";

const MATRIX_MODE_STORAGE_KEY = "rl_nm_matrix_mode_v1";
const PDF_DUAL_STORAGE_KEY = "rl_nm_pdf_dual_v1";
const SORT_STORAGE_KEY = "rl_nm_issue_sort_v1";
const PANES_STORAGE_KEY = "rl_nm_open_panes_v3";
const PANEL_SIZES_KEY = "rl_nm_pane_layouts_v5";

const DEFAULT_SECTION_COLLAPSED: Record<string, boolean> = {
  summary: true, premium: true, clauses: true, excesses: true, audit: true,
};

function normalizeSortKey(raw: string | null): NonMotorIssueSortMode {
  if (raw === "issues_first" || raw === "issues_only" || raw === "all_order") return raw;
  return "issues_first";
}

function normalizeMatrixMode(raw: string | null): NonMotorMatrixDisplayMode {
  return raw === "values" ? "values" : "check";
}

function buildDefaultPanelLayout(dockPanes: Array<{ id: "workspace" | NonMotorDockPaneId; defaultWeight: number }>): Layout {
  const totalWeight = dockPanes.reduce((acc, p) => acc + p.defaultWeight, 0) || 1;
  const out: Layout = {};
  let sumPct = 0;
  dockPanes.forEach((p, idx) => {
    if (idx === dockPanes.length - 1) {
      out[p.id] = Number(Math.max(20, 100 - sumPct).toFixed(2));
    } else {
      const pct = Number(((p.defaultWeight / totalWeight) * 100).toFixed(2));
      out[p.id] = pct;
      sumPct += pct;
    }
  });
  return out;
}

export function useNonMotorWorkspaceLayout(
  sampleMode: boolean,
  toast: (msg: string, type?: "success" | "error" | "info") => void,
) {
  const [isDesktopLg, setIsDesktopLg] = useState(true);
  const [isDesktopXl, setIsDesktopXl] = useState(true);
  const viewMode: NonMotorLayoutVariant = "side_by_side";
  const [matrixDisplayMode, setMatrixDisplayMode] = useState<NonMotorMatrixDisplayMode>("check");
  const [pdfDualMode, setPdfDualMode] = useState<boolean>(false);
  const [checkPair, setCheckPair] = useState<NonMotorCheckPair>("all");
  const [issueSortMode, setIssueSortMode] = useState<NonMotorIssueSortMode>("issues_first");
  const [openPanes, setOpenPanes] = useState<Record<NonMotorDockPaneId, boolean>>({ review: false, pdf: false });
  const [visibleSlots, setVisibleSlots] = useState<NonMotorSlotKey[]>([...SLOT_ORDER]);
  const [sectionCollapsed, setSectionCollapsed] = useState<Record<string, boolean>>(() => ({ ...DEFAULT_SECTION_COLLAPSED }));
  const [savedLayouts, setSavedLayouts] = useState<Record<string, Layout>>({});
  const [layoutBump, setLayoutBump] = useState(0);
  const [collapseAllNonce, setCollapseAllNonce] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mqLg = window.matchMedia("(min-width: 1024px)");
    const mqXl = window.matchMedia("(min-width: 1280px)");
    const sync = () => { setIsDesktopLg(mqLg.matches); setIsDesktopXl(mqXl.matches); };
    sync();
    mqLg.addEventListener("change", sync);
    mqXl.addEventListener("change", sync);
    try {
      setMatrixDisplayMode(normalizeMatrixMode(window.localStorage.getItem(MATRIX_MODE_STORAGE_KEY)));
      const rawDual = window.localStorage.getItem(PDF_DUAL_STORAGE_KEY);
      if (rawDual === "true") setPdfDualMode(true);
      else if (rawDual === "false") setPdfDualMode(false);
      else setPdfDualMode(window.innerWidth >= 1500);
      setIssueSortMode(normalizeSortKey(window.localStorage.getItem(SORT_STORAGE_KEY)));
      const rawPanes = window.localStorage.getItem(PANES_STORAGE_KEY);
      const parsedPanes = rawPanes ? JSON.parse(rawPanes) : null;
      if (parsedPanes && typeof parsedPanes === "object") {
        setOpenPanes({ review: Boolean(parsedPanes.review), pdf: Boolean(parsedPanes.pdf) });
      }
      const rawSizes = window.localStorage.getItem(PANEL_SIZES_KEY);
      const parsedSizes = rawSizes ? JSON.parse(rawSizes) : null;
      if (parsedSizes && typeof parsedSizes === "object") setSavedLayouts(parsedSizes);
    } catch {
      // Ignore malformed localStorage layout cache safely.
    }
    return () => { mqLg.removeEventListener("change", sync); mqXl.removeEventListener("change", sync); };
  }, []);

  useEffect(() => {
    if (!isDragging) return;
    const stopDrag = () => setIsDragging(false);
    window.addEventListener("pointerup", stopDrag);
    window.addEventListener("pointercancel", stopDrag);
    return () => { window.removeEventListener("pointerup", stopDrag); window.removeEventListener("pointercancel", stopDrag); };
  }, [isDragging]);

  const allCollapsed = useMemo(
    () => ALL_COLLAPSIBLE_SECTIONS.every((k) => Boolean(sectionCollapsed[k])),
    [sectionCollapsed],
  );

  const dockPanes = useMemo<Array<{ id: "workspace" | NonMotorDockPaneId; defaultWeight: number }>>(() => {
    const showReview = openPanes.review;
    const showPdf = !sampleMode && openPanes.pdf;
    if (showReview && showPdf) {
      return [
        { id: "workspace", defaultWeight: 36 },
        { id: "review", defaultWeight: 22 },
        { id: "pdf", defaultWeight: 42 },
      ];
    }
    if (showReview) return [{ id: "workspace", defaultWeight: 61.8 }, { id: "review", defaultWeight: 38.2 }];
    if (showPdf) {
      if (pdfDualMode) {
        return matrixDisplayMode === "check"
          ? [{ id: "workspace", defaultWeight: 48 }, { id: "pdf", defaultWeight: 52 }]
          : [{ id: "workspace", defaultWeight: 50 }, { id: "pdf", defaultWeight: 50 }];
      }
      return [{ id: "workspace", defaultWeight: 58 }, { id: "pdf", defaultWeight: 42 }];
    }
    return [{ id: "workspace", defaultWeight: 100 }];
  }, [openPanes.review, openPanes.pdf, sampleMode, pdfDualMode, matrixDisplayMode]);

  const paneSignature = useMemo(() => {
    const base = dockPanes.map((p) => p.id).join("|");
    if (!sampleMode && openPanes.pdf) {
      return `${base}:${pdfDualMode ? "dual" : "single"}:${matrixDisplayMode}`;
    }
    return base;
  }, [dockPanes, sampleMode, openPanes.pdf, pdfDualMode, matrixDisplayMode]);

  const defaultLayout = useMemo(() => buildDefaultPanelLayout(dockPanes), [dockPanes]);
  const savedForSig = savedLayouts[paneSignature];
  const activeLayout: Layout =
    savedForSig && dockPanes.every((p) => typeof savedForSig[p.id] === "number" && savedForSig[p.id] >= 20)
      ? savedForSig
      : defaultLayout;

  function selectMatrixDisplayMode(next: NonMotorMatrixDisplayMode) {
    setMatrixDisplayMode(next);
    try { window.localStorage.setItem(MATRIX_MODE_STORAGE_KEY, next); } catch {}
  }

  function selectPdfDualMode(next: boolean) {
    setPdfDualMode(next);
    try { window.localStorage.setItem(PDF_DUAL_STORAGE_KEY, String(next)); } catch {}
  }

  function selectIssueSortMode(next: NonMotorIssueSortMode) {
    setIssueSortMode(next);
    try { window.localStorage.setItem(SORT_STORAGE_KEY, next); } catch {}
  }

  function togglePane(id: NonMotorDockPaneId) {
    setOpenPanes((prev) => {
      const opening = !prev[id];
      const next = !isDesktopXl && opening
        ? { review: id === "review", pdf: id === "pdf" }
        : { ...prev, [id]: opening };
      try { window.localStorage.setItem(PANES_STORAGE_KEY, JSON.stringify(next)); } catch {}
      return next;
    });
  }

  function closeAllDrawers() {
    setOpenPanes({ review: false, pdf: false });
    try { window.localStorage.setItem(PANES_STORAGE_KEY, JSON.stringify({ review: false, pdf: false })); } catch {}
  }

  function handleResetLayout() {
    setSavedLayouts({});
    try { window.localStorage.removeItem(PANEL_SIZES_KEY); } catch {}
    setOpenPanes({ review: false, pdf: false });
    setCheckPair("all");
    selectMatrixDisplayMode("check");
    selectPdfDualMode(true);
    selectIssueSortMode("issues_first");
    setVisibleSlots([...SLOT_ORDER]);
    setSectionCollapsed({ ...DEFAULT_SECTION_COLLAPSED });
    setLayoutBump((n) => n + 1);
  }

  function toggleSlot(slot: NonMotorSlotKey) {
    setVisibleSlots((prev) => {
      if (prev.includes(slot)) {
        if (prev.length <= 1) { toast("Keep at least one document column visible.", "info"); return prev; }
        return prev.filter((s) => s !== slot);
      }
      return SLOT_ORDER.filter((s) => s === slot || prev.includes(s));
    });
  }

  const toggleSection = (key: string) => setSectionCollapsed((prev) => ({ ...prev, [key]: !prev[key] }));

  function toggleAllSections() {
    const nextVal = !allCollapsed;
    const nextMap: Record<string, boolean> = {};
    for (const k of ALL_COLLAPSIBLE_SECTIONS) nextMap[k] = nextVal;
    setSectionCollapsed(nextMap);
    setCollapseAllNonce((n) => n + 1);
  }

  function handleLayoutChanged(layout: Layout, meta: LayoutChangedMeta) {
    if (!meta.isUserInteraction) return;
    setSavedLayouts((prev) => {
      const next = { ...prev, [paneSignature]: layout };
      try { window.localStorage.setItem(PANEL_SIZES_KEY, JSON.stringify(next)); } catch {}
      return next;
    });
  }

  return {
    isDesktopLg, isDesktopXl, viewMode, matrixDisplayMode, selectMatrixDisplayMode,
    pdfDualMode, selectPdfDualMode, checkPair, setCheckPair, issueSortMode, selectIssueSortMode,
    openPanes, visibleSlots, sectionCollapsed, layoutBump, collapseAllNonce, isDragging, setIsDragging, allCollapsed,
    dockPanes, paneSignature, activeLayout, togglePane, closeAllDrawers,
    handleResetLayout, toggleSlot, toggleSection, toggleAllSections, handleLayoutChanged,
  };
}
