"use client";

import { useEffect, useMemo, useState } from "react";
import type { Layout, LayoutChangedMeta } from "react-resizable-panels";
import { ALL_COLLAPSIBLE_SECTIONS } from "../columns/aligned-tracks";
import {
  SLOT_ORDER, type NonMotorCheckPair, type NonMotorIssueSortMode, type NonMotorLayoutVariant, type NonMotorSlotKey,
} from "../types";

export type NonMotorDockPaneId = "review" | "pdf";

const VIEW_STORAGE_KEY = "rl_nm_view_v3";
const SORT_STORAGE_KEY = "rl_nm_issue_sort_v1";
const PANES_STORAGE_KEY = "rl_nm_open_panes_v3";
const PANEL_SIZES_KEY = "rl_nm_pane_layouts_v3";

function normalizeViewKey(raw: string | null): NonMotorLayoutVariant {
  if (raw === "side_by_side" || raw === "changes" || raw === "brief") return raw;
  if (raw === "v3_redline") return "changes";
  if (raw === "v4_stepper") return "brief";
  return "side_by_side";
}

function normalizeSortKey(raw: string | null): NonMotorIssueSortMode {
  if (raw === "issues_first" || raw === "issues_only" || raw === "all_order") return raw;
  return "issues_first";
}

function buildDefaultPanelLayout(dockPanes: Array<{ id: "workspace" | NonMotorDockPaneId; defaultWeight: number }>): Layout {
  const totalWeight = dockPanes.reduce((acc, p) => acc + p.defaultWeight, 0) || 1;
  const out: Layout = {};
  let sumPct = 0;
  dockPanes.forEach((p, idx) => {
    if (idx === dockPanes.length - 1) {
      out[p.id] = Number(Math.max(15, 100 - sumPct).toFixed(2));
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
  const [viewMode, setViewMode] = useState<NonMotorLayoutVariant>("side_by_side");
  const [checkPair, setCheckPair] = useState<NonMotorCheckPair>("all");
  const [issueSortMode, setIssueSortMode] = useState<NonMotorIssueSortMode>("issues_first");
  const [openPanes, setOpenPanes] = useState<Record<NonMotorDockPaneId, boolean>>({ review: false, pdf: false });
  const [visibleSlots, setVisibleSlots] = useState<NonMotorSlotKey[]>([...SLOT_ORDER]);
  const [sectionCollapsed, setSectionCollapsed] = useState<Record<string, boolean>>({});
  const [savedLayouts, setSavedLayouts] = useState<Record<string, Layout>>({});
  const [layoutBump, setLayoutBump] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mq = window.matchMedia("(min-width: 1024px)");
    const sync = () => setIsDesktopLg(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    try {
      setViewMode(normalizeViewKey(window.localStorage.getItem(VIEW_STORAGE_KEY)));
      setIssueSortMode(normalizeSortKey(window.localStorage.getItem(SORT_STORAGE_KEY)));
      const rawPanes = window.localStorage.getItem(PANES_STORAGE_KEY);
      if (rawPanes) {
        const parsed = JSON.parse(rawPanes);
        if (parsed && typeof parsed === "object") {
          setOpenPanes({ review: Boolean(parsed.review), pdf: Boolean(parsed.pdf) });
        }
      }
      const rawSizes = window.localStorage.getItem(PANEL_SIZES_KEY);
      if (rawSizes) {
        const parsedSizes = JSON.parse(rawSizes);
        if (parsedSizes && typeof parsedSizes === "object") setSavedLayouts(parsedSizes);
      }
    } catch {
      // Ignore malformed localStorage layout cache safely.
    }
    return () => mq.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (!isDragging) return;
    const stopDrag = () => setIsDragging(false);
    window.addEventListener("pointerup", stopDrag);
    window.addEventListener("pointercancel", stopDrag);
    return () => {
      window.removeEventListener("pointerup", stopDrag);
      window.removeEventListener("pointercancel", stopDrag);
    };
  }, [isDragging]);

  const allCollapsed = useMemo(
    () => ALL_COLLAPSIBLE_SECTIONS.every((k) => Boolean(sectionCollapsed[k])),
    [sectionCollapsed],
  );

  const dockPanes = useMemo<Array<{ id: "workspace" | NonMotorDockPaneId; defaultWeight: number }>>(
    () => [
      { id: "workspace", defaultWeight: 64 },
      ...(openPanes.review ? [{ id: "review" as const, defaultWeight: 26 }] : []),
      ...(!sampleMode && openPanes.pdf ? [{ id: "pdf" as const, defaultWeight: 32 }] : []),
    ],
    [openPanes.review, openPanes.pdf, sampleMode],
  );

  const paneSignature = useMemo(() => dockPanes.map((p) => p.id).join("|"), [dockPanes]);
  const defaultLayout = useMemo(() => buildDefaultPanelLayout(dockPanes), [dockPanes]);
  const savedForSig = savedLayouts[paneSignature];
  const activeLayout: Layout =
    savedForSig && dockPanes.every((p) => typeof savedForSig[p.id] === "number" && savedForSig[p.id] >= 12)
      ? savedForSig
      : defaultLayout;

  function selectView(next: NonMotorLayoutVariant) {
    setViewMode(next);
    try { window.localStorage.setItem(VIEW_STORAGE_KEY, next); } catch {}
  }

  function selectIssueSortMode(next: NonMotorIssueSortMode) {
    setIssueSortMode(next);
    try { window.localStorage.setItem(SORT_STORAGE_KEY, next); } catch {}
  }

  function togglePane(id: NonMotorDockPaneId) {
    setOpenPanes((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      try { window.localStorage.setItem(PANES_STORAGE_KEY, JSON.stringify(next)); } catch {}
      return next;
    });
  }

  function handleResetLayout() {
    setSavedLayouts({});
    try { window.localStorage.removeItem(PANEL_SIZES_KEY); } catch {}
    setOpenPanes({ review: false, pdf: false });
    setCheckPair("all");
    selectIssueSortMode("issues_first");
    setVisibleSlots([...SLOT_ORDER]);
    setSectionCollapsed({});
    setLayoutBump((n) => n + 1);
  }

  function toggleSlot(slot: NonMotorSlotKey) {
    setVisibleSlots((prev) => {
      if (prev.includes(slot)) {
        if (prev.length <= 1) {
          toast("Keep at least one document column visible.", "info");
          return prev;
        }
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
  }

  function handleLayoutChanged(layout: Layout, meta: LayoutChangedMeta) {
    if (!meta.isUserInteraction) return;
    setSavedLayouts((prev) => {
      const next = { ...prev, [paneSignature]: layout };
      try {
        window.localStorage.setItem(PANEL_SIZES_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });
  }

  return {
    isDesktopLg, viewMode, checkPair, setCheckPair, issueSortMode, selectIssueSortMode,
    openPanes, visibleSlots, sectionCollapsed, layoutBump, isDragging,
    setIsDragging, allCollapsed, dockPanes, paneSignature, activeLayout,
    selectView, togglePane, handleResetLayout, toggleSlot, toggleSection, toggleAllSections, handleLayoutChanged,
  };
}
