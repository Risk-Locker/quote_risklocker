"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { Layout, LayoutChangedMeta } from "react-resizable-panels";
import { useGroupRef } from "react-resizable-panels";

export type WorkspacePanelKey = "pdf" | "form" | "preview" | "benefits";

const PANEL_ORDER: WorkspacePanelKey[] = ["pdf", "form", "preview", "benefits"];

const DEFAULT_WEIGHTS: Record<WorkspacePanelKey, number> = {
  pdf: 22,
  form: 26,
  preview: 30,
  benefits: 24,
};

export const PANEL_SIZE_LIMITS: Record<
  WorkspacePanelKey,
  { min: string; max: string }
> = {
  pdf: { min: "14%", max: "65%" },
  form: { min: "15%", max: "55%" },
  preview: { min: "18%", max: "75%" },
  benefits: { min: "15%", max: "55%" },
};

const LAYOUT_STORAGE_KEY = "rl:review-panel-sizes-v1";

function loadSavedLayouts(): Record<string, Layout> {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(LAYOUT_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

export function useWorkspaceResizer() {
  const groupRef = useGroupRef();
  const [pdfOpen, setPdfOpen] = useState(false);
  const [formCollapsed, setFormCollapsed] = useState(false);
  const [previewColCollapsed, setPreviewColCollapsed] = useState(false);
  const [benefitsColCollapsed, setBenefitsColCollapsed] = useState(false);
  const [isDesktop, setIsDesktop] = useState(true);
  const [isDragging, setIsDragging] = useState(false);
  const [savedLayouts, setSavedLayouts] = useState<Record<string, Layout>>(() =>
    loadSavedLayouts()
  );

  const visiblePanels = useMemo<WorkspacePanelKey[]>(() => {
    const openMap: Record<WorkspacePanelKey, boolean> = {
      pdf: pdfOpen,
      form: !formCollapsed,
      preview: !previewColCollapsed,
      benefits: !benefitsColCollapsed,
    };
    return PANEL_ORDER.filter((key) => openMap[key]);
  }, [pdfOpen, formCollapsed, previewColCollapsed, benefitsColCollapsed]);

  const layoutSignature = visiblePanels.join("|");

  const defaultNormalizedLayout = useMemo<Layout>(() => {
    const total = visiblePanels.reduce((acc, k) => acc + DEFAULT_WEIGHTS[k], 0) || 1;
    const out: Layout = {};
    let running = 0;
    visiblePanels.forEach((key, idx) => {
      if (idx === visiblePanels.length - 1) {
        out[key] = Number(Math.max(0, 100 - running).toFixed(2));
      } else {
        const pct = Number(((DEFAULT_WEIGHTS[key] / total) * 100).toFixed(2));
        out[key] = pct;
        running += pct;
      }
    });
    return out;
  }, [visiblePanels]);

  const activeDefaultLayout = useMemo<Layout>(() => {
    const saved = savedLayouts[layoutSignature];
    if (
      saved &&
      visiblePanels.every((k) => typeof saved[k] === "number" && saved[k] > 0) &&
      Object.keys(saved).length === visiblePanels.length
    ) {
      return saved;
    }
    return defaultNormalizedLayout;
  }, [savedLayouts, layoutSignature, visiblePanels, defaultNormalizedLayout]);

  const hasCustomLayout = Boolean(savedLayouts[layoutSignature]);

  useEffect(() => {
    const handleResize = () => {
      setIsDesktop(typeof window !== "undefined" ? window.innerWidth >= 1024 : true);
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    if (!isDragging) return;
    const endDrag = () => setIsDragging(false);
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("pointerup", endDrag);
    window.addEventListener("pointercancel", endDrag);
    return () => {
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("pointerup", endDrag);
      window.removeEventListener("pointercancel", endDrag);
    };
  }, [isDragging]);

  const startSeparatorDrag = useCallback(() => {
    setIsDragging(true);
  }, []);

  const handleLayoutChanged = useCallback(
    (layout: Layout, meta: LayoutChangedMeta) => {
      if (!meta.isUserInteraction) return;
      setSavedLayouts((prev) => {
        const next = { ...prev, [layoutSignature]: layout };
        try {
          localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(next));
        } catch {
          // ignore storage errors
        }
        return next;
      });
    },
    [layoutSignature]
  );

  const resetLayout = useCallback(() => {
    setSavedLayouts((prev) => {
      const next = { ...prev };
      delete next[layoutSignature];
      try {
        localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
    groupRef.current?.setLayout(defaultNormalizedLayout);
  }, [defaultNormalizedLayout, groupRef, layoutSignature]);

  return {
    groupRef,
    pdfOpen,
    setPdfOpen,
    formCollapsed,
    setFormCollapsed,
    previewColCollapsed,
    setPreviewColCollapsed,
    benefitsColCollapsed,
    setBenefitsColCollapsed,
    visiblePanels,
    layoutSignature,
    activeDefaultLayout,
    defaultNormalizedLayout,
    hasCustomLayout,
    isDesktop,
    isDragging,
    startSeparatorDrag,
    handleLayoutChanged,
    resetLayout,
  };
}
