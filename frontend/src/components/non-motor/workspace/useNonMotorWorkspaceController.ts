"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { useNonMotorCopilot } from "../copilot/NonMotorCopilotProvider";
import { buildSamplePreviewSession } from "../sample-preview-data";
import { preloadPdfDocument } from "../pdf-viewer/pdfDocumentCache";
import { SLOT_ORDER, type NonMotorPdfInspectOptions, type NonMotorSessionDetail, type NonMotorSlotKey } from "../types";
import { useNonMotorWorkspaceLayout } from "./useNonMotorWorkspaceLayout";
import { useNonMotorWorkspaceMutations } from "./useNonMotorWorkspaceMutations";

export type PdfInspectTarget = NonMotorPdfInspectOptions & { nonce: number };

export function useNonMotorWorkspaceController(sessionId: string) {
  const { toast } = useToast();
  const { openWithContext, setExplicitContext } = useNonMotorCopilot();

  const [session, setSession] = useState<NonMotorSessionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [sampleMode, setSampleMode] = useState(false);

  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [savingTitle, setSavingTitle] = useState(false);
  const [notesOpen, setNotesOpen] = useState(false);
  const [notesDraft, setNotesDraft] = useState("");
  const [savingNotes, setSavingNotes] = useState(false);

  const [inspectedSlot, setInspectedSlot] = useState<NonMotorSlotKey>("existing_policy");
  const [inspectedPage, setInspectedPage] = useState<number>(1);
  const [inspectTarget, setInspectTarget] = useState<PdfInspectTarget>({ nonce: 0 });
  const [focusedLabel, setFocusedLabel] = useState<string | null>(null);
  const [quickSettingsOpen, setQuickSettingsOpen] = useState(false);
  const [placementOpen, setPlacementOpen] = useState(false);
  const [scrollTargetKey, setScrollTargetKey] = useState<string | null>(null);
  const [scrollTargetNonce, setScrollTargetNonce] = useState(0);
  const [issueJumpIdx, setIssueJumpIdx] = useState(0);

  const layout = useNonMotorWorkspaceLayout(sampleMode, toast);

  const fetchSession = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const res = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(sessionId)}`);
        setSession(res);
        setExplicitContext({
          pathname: `/non-motor/sessions/${res.id}`,
          session_id: res.id,
          policy_no: res.existing_policy_no || res.renewal_quote_no || null,
        });
        if (typeof window !== "undefined" && res?.id) {
          try {
            window.localStorage.setItem("rl_nm_last_session_id", res.id);
          } catch {}
        }
        setTitleDraft((prev) => (editingTitle ? prev : res.title));
        setNotesDraft((prev) => (notesOpen ? prev : res.notes || ""));
        setLoadError("");
      } catch (err) {
        if (!silent) setLoadError(err instanceof Error ? err.message : "Could not load Non-Motor session.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [sessionId, editingTitle, notesOpen, setExplicitContext],
  );

  useEffect(() => {
    fetchSession(false);
  }, [fetchSession]);

  const docsSignature = useMemo(() => {
    if (!session || sampleMode) return "";
    return SLOT_ORDER.map((s) => `${s}:${session.documents[s]?.sha256 || session.documents[s]?.id || ""}`).join("|");
  }, [session, sampleMode]);

  useEffect(() => {
    if (!session || sampleMode || !docsSignature) return;
    for (const slot of SLOT_ORDER) {
      const doc = session.documents[slot];
      if (doc) preloadPdfDocument(session.id, slot, doc.sha256 || doc.id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [docsSignature, sampleMode]);

  const anyBackgroundRunning = useMemo(() => {
    if (!session || sampleMode) return false;
    return (
      SLOT_ORDER.some((s) => session.documents[s]?.extraction_status === "extracting") ||
      session.comparison_status === "running"
    );
  }, [session, sampleMode]);

  useEffect(() => {
    if (!anyBackgroundRunning) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const schedule = (delayMs: number) => {
      if (!alive) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!alive) return;
        if (typeof document !== "undefined" && document.hidden) {
          schedule(3000);
          return;
        }
        await fetchSession(true);
        schedule(2500);
      }, delayMs);
    };
    const onVisibility = () => {
      if (typeof document !== "undefined" && !document.hidden && alive) {
        void fetchSession(true);
        schedule(2500);
      }
    };
    schedule(2500);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibility);
    }
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibility);
      }
    };
  }, [anyBackgroundRunning, fetchSession]);

  const activeSession = useMemo(() => {
    if (!session) return null;
    return sampleMode ? buildSamplePreviewSession(session.id) : session;
  }, [session, sampleMode]);

  const mutations = useNonMotorWorkspaceMutations({
    session, activeSession, sampleMode, setSession, setInspectedSlot, setInspectedPage,
    openReviewPane: () => { if (!layout.openPanes.review) layout.togglePane("review"); },
    toast,
  });

  async function handleSaveTitle() {
    if (!session) return;
    const trimmed = titleDraft.trim();
    if (!trimmed || trimmed === session.title) {
      setTitleDraft(session.title);
      setEditingTitle(false);
      return;
    }
    setSavingTitle(true);
    try {
      const updated = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(session.id)}`, {
        method: "PATCH", body: JSON.stringify({ title: trimmed }),
      });
      setSession(updated);
      setTitleDraft(updated.title);
      setEditingTitle(false);
      toast("Session renamed.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to rename session.", "error");
    } finally {
      setSavingTitle(false);
    }
  }

  async function handleSaveNotes() {
    if (!session) return;
    setSavingNotes(true);
    try {
      const updated = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(session.id)}`, {
        method: "PATCH", body: JSON.stringify({ notes: notesDraft }),
      });
      setSession(updated);
      setNotesDraft(updated.notes || "");
      toast("Notes saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save notes.", "error");
    } finally {
      setSavingNotes(false);
    }
  }

  function handleInspectPage(slot: NonMotorSlotKey, page = 1, opts?: NonMotorPdfInspectOptions) {
    setInspectedSlot(slot);
    setInspectedPage(Math.max(1, page));
    setInspectTarget((prev) => ({
      query: opts?.query ?? null,
      fallbackQuery: opts?.fallbackQuery ?? null,
      label: opts?.label ?? null,
      tone: opts?.tone ?? "diff",
      boxes: opts?.boxes ?? null,
      baselinePage: opts?.baselinePage ?? null,
      baselineQuery: opts?.baselineQuery ?? null,
      baselineFallbackQuery: opts?.baselineFallbackQuery ?? null,
      baselineBoxes: opts?.baselineBoxes ?? null,
      counterparts: opts?.counterparts,
      nonce: prev.nonce + 1,
    }));
    if (!sampleMode && !layout.openPanes.pdf) layout.togglePane("pdf");
  }

  function clearInspectTargetAndSelectSlot(slot: NonMotorSlotKey) {
    setInspectedSlot(slot);
    setInspectedPage(1);
    setInspectTarget((prev) => ({ nonce: prev.nonce + 1 }));
  }

  function handleOpenCopilot() {
    if (!session) return;
    openWithContext({
      pathname: `/non-motor/sessions/${session.id}`,
      session_id: session.id,
      policy_no: session.existing_policy_no || session.renewal_quote_no || null,
    });
  }

  function handleJumpNextIssue() {
    const keys = activeSession?.comparison_summary?.green_light_summary?.attention_keys || [];
    if (!keys.length) return;
    const idx = issueJumpIdx % keys.length;
    setScrollTargetKey(keys[idx]);
    setScrollTargetNonce((n) => n + 1);
    setIssueJumpIdx(idx + 1);
  }

  const refreshSession = useCallback(async () => {
    await fetchSession(true);
  }, [fetchSession]);

  return {
    ...layout, ...mutations,
    session, activeSession, loading, loadError, sampleMode, setSampleMode,
    editingTitle, setEditingTitle, titleDraft, setTitleDraft, savingTitle,
    notesOpen, setNotesOpen, notesDraft, setNotesDraft, savingNotes,
    quickSettingsOpen, setQuickSettingsOpen,
    placementOpen, setPlacementOpen,
    scrollTargetKey, scrollTargetNonce, handleJumpNextIssue, refreshSession,
    inspectedSlot, setInspectedSlot, inspectedPage, setInspectedPage,
    inspectTarget, clearInspectTargetAndSelectSlot, focusedLabel, setFocusedLabel,
    handleSaveTitle, handleSaveNotes, handleInspectPage, handleOpenCopilot,
  };
}
