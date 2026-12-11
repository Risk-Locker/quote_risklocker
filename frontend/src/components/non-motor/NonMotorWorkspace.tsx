"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Check,
  Eye,
  FloppyDisk,
  NotePencil,
  PencilSimple,
  Sparkle,
  TrendDown,
  TrendUp,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageLoading } from "@/components/ui/page-loading";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { LayoutV1CommandMatrix } from "./layouts/LayoutV1CommandMatrix";
import { LayoutV2LinkedColumns } from "./layouts/LayoutV2LinkedColumns";
import { LayoutV3RedlineWorkbench } from "./layouts/LayoutV3RedlineWorkbench";
import { LayoutV4AuditStepper } from "./layouts/LayoutV4AuditStepper";
import { buildSamplePreviewSession } from "./sample-preview-data";
import {
  LAYOUT_OPTIONS,
  SLOT_META,
  SLOT_ORDER,
  type NonMotorLayoutVariant,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
  type WorkspaceLayoutProps,
} from "./types";

const LAYOUT_STORAGE_KEY = "rl_nm_layout_variant";

export function NonMotorWorkspace({ sessionId }: { sessionId: string }) {
  const { toast } = useToast();
  const [session, setSession] = useState<NonMotorSessionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  // 4-version layout switcher & opt-in sample preview
  const [layoutVariant, setLayoutVariant] = useState<NonMotorLayoutVariant>("v1_matrix");
  const [sampleMode, setSampleMode] = useState(false);

  // Inline title edit
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [savingTitle, setSavingTitle] = useState(false);

  // Notes drawer
  const [notesOpen, setNotesOpen] = useState(false);
  const [notesDraft, setNotesDraft] = useState("");
  const [savingNotes, setSavingNotes] = useState(false);

  // Per-slot & comparison busy flags
  const [uploadingSlot, setUploadingSlot] = useState<NonMotorSlotKey | null>(null);
  const [extractingSlot, setExtractingSlot] = useState<NonMotorSlotKey | null>(null);
  const [removingSlot, setRemovingSlot] = useState<NonMotorSlotKey | null>(null);
  const [runningCompare, setRunningCompare] = useState(false);

  // PDF inspector & cross-panel focus
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [inspectedSlot, setInspectedSlot] = useState<NonMotorSlotKey>("existing_policy");
  const [inspectedPage, setInspectedPage] = useState<number>(1);
  const [focusedLabel, setFocusedLabel] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const saved = window.localStorage.getItem(LAYOUT_STORAGE_KEY);
    if (
      saved === "v1_matrix" ||
      saved === "v2_columns" ||
      saved === "v3_redline" ||
      saved === "v4_stepper"
    ) {
      setLayoutVariant(saved);
    }
  }, []);

  function handleSelectLayout(variant: NonMotorLayoutVariant) {
    setLayoutVariant(variant);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(LAYOUT_STORAGE_KEY, variant);
    }
  }

  const fetchSession = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const res = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(sessionId)}`);
        setSession(res);
        if (typeof window !== "undefined" && res?.id) {
          try {
            window.localStorage.setItem("rl_nm_last_session_id", res.id);
          } catch {}
        }
        setTitleDraft((prev) => (editingTitle ? prev : res.title));
        setNotesDraft((prev) => (notesOpen ? prev : res.notes || ""));
        setLoadError("");
      } catch (err) {
        if (!silent) {
          setLoadError(err instanceof Error ? err.message : "Could not load Non-Motor session.");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [sessionId, editingTitle, notesOpen],
  );

  useEffect(() => {
    fetchSession(false);
  }, [fetchSession]);

  // Poll cleanly while any slot is extracting or AI comparison is running
  const anyBackgroundRunning = useMemo(() => {
    if (!session || sampleMode) return false;
    const docRunning = SLOT_ORDER.some((s) => session.documents[s]?.extraction_status === "extracting");
    const cmpRunning = session.comparison_status === "running";
    return docRunning || cmpRunning;
  }, [session, sampleMode]);

  useEffect(() => {
    if (!anyBackgroundRunning) return;
    const timer = setInterval(() => {
      fetchSession(true);
    }, 2500);
    return () => clearInterval(timer);
  }, [anyBackgroundRunning, fetchSession]);

  async function handleSaveTitle() {
    if (!session) return;
    const trimmed = titleDraft.trim();
    if (!trimmed) {
      setTitleDraft(session.title);
      setEditingTitle(false);
      return;
    }
    if (trimmed === session.title) {
      setEditingTitle(false);
      return;
    }
    setSavingTitle(true);
    try {
      const updated = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(session.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ title: trimmed }),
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
        method: "PATCH",
        body: JSON.stringify({ notes: notesDraft }),
      });
      setSession(updated);
      setNotesDraft(updated.notes || "");
      toast("Session notes saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save session notes.", "error");
    } finally {
      setSavingNotes(false);
    }
  }

  async function handleUploadFile(slot: NonMotorSlotKey, file: File) {
    if (!session || sampleMode) return;
    setUploadingSlot(slot);
    try {
      const form = new FormData();
      form.append("file", file);
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/documents/${slot}`,
        { method: "POST", body: form },
      );
      setSession(updated);
      setInspectedSlot(slot);
      setInspectedPage(1);
      toast(`${SLOT_META[slot].label} PDF uploaded.`, "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to upload PDF.", "error");
    } finally {
      setUploadingSlot(null);
    }
  }

  async function handleTriggerExtract(slot: NonMotorSlotKey) {
    if (!session || sampleMode) return;
    setExtractingSlot(slot);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/documents/${slot}/extract`,
        { method: "POST" },
      );
      setSession(updated);
      toast(`Started 2-Pass AI Vision extraction for ${SLOT_META[slot].label}.`, "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not start extraction.", "error");
    } finally {
      setExtractingSlot(null);
    }
  }

  async function handleRemoveDocument(slot: NonMotorSlotKey) {
    if (!session || sampleMode) return;
    setRemovingSlot(slot);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/documents/${slot}`,
        { method: "DELETE" },
      );
      setSession(updated);
      if (drawerOpen && inspectedSlot === slot) {
        const nextAvail = SLOT_ORDER.find((s) => updated.documents[s] !== null);
        if (nextAvail) {
          setInspectedSlot(nextAvail);
          setInspectedPage(1);
        } else {
          setDrawerOpen(false);
        }
      }
      toast(`${SLOT_META[slot].label} PDF removed.`, "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to remove PDF.", "error");
    } finally {
      setRemovingSlot(null);
    }
  }

  async function handleRunCompare() {
    if (!session || sampleMode) return;
    setRunningCompare(true);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/compare`,
        { method: "POST" },
      );
      setSession(updated);
      toast("Running AI semantic comparison across extracted slots…", "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to start AI comparison.", "error");
    } finally {
      setRunningCompare(false);
    }
  }

  function handleInspectPage(slot: NonMotorSlotKey, page = 1) {
    setInspectedSlot(slot);
    setInspectedPage(Math.max(1, page));
    setDrawerOpen(true);
  }

  const activeSession = useMemo(() => {
    if (!session) return null;
    return sampleMode ? buildSamplePreviewSession(session.id) : session;
  }, [session, sampleMode]);

  if (loading) return <PageLoading />;

  if (loadError || !activeSession || !session) {
    return (
      <div className="mx-auto max-w-xl rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-3">
        <h1 className="text-[18px] font-bold text-[var(--rl-text-strong)]">Session Unavailable</h1>
        <p className="text-[13.5px] text-[var(--rl-text-muted)]">{loadError || "Session not found."}</p>
        <Link href={"/non-motor" as Route}>
          <Button variant="primary" size="sm" icon={<ArrowLeft size={14} weight="bold" />}>
            Back to Sessions
          </Button>
        </Link>
      </div>
    );
  }

  const hasAnyDocument = SLOT_ORDER.some((s) => activeSession.documents[s] !== null);
  const notesDirty = notesDraft !== (session.notes || "");
  const comparison = activeSession.comparison_summary;
  const activeLayoutMeta = LAYOUT_OPTIONS.find((l) => l.key === layoutVariant) || LAYOUT_OPTIONS[0];

  const layoutProps: WorkspaceLayoutProps = {
    session: activeSession,
    sampleMode,
    uploadingSlot,
    extractingSlot,
    removingSlot,
    runningCompare,
    inspectedSlot,
    inspectedPage,
    drawerOpen,
    focusedLabel,
    onFocusLabel: setFocusedLabel,
    onUploadFile: handleUploadFile,
    onTriggerExtract: handleTriggerExtract,
    onRemoveDocument: handleRemoveDocument,
    onRunCompare: handleRunCompare,
    onInspectPage: handleInspectPage,
    onSelectSlot: (s) => {
      setInspectedSlot(s);
      setInspectedPage(1);
    },
    onCloseDrawer: () => setDrawerOpen(false),
  };

  return (
    <section className="space-y-4">
      {/* Compact Top Workspace Bar + 4-Structure Switcher */}
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-4 py-3 shadow-card space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3 min-w-0">
            <Link
              href={"/non-motor" as Route}
              className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-1.5 text-[12px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] transition-colors"
            >
              <ArrowLeft size={13} weight="bold" />
              Sessions
            </Link>

            <div className="min-w-0">
              {editingTitle && !sampleMode ? (
                <div className="flex items-center gap-1.5">
                  <input
                    type="text"
                    autoFocus
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    onBlur={handleSaveTitle}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") handleSaveTitle();
                      if (e.key === "Escape") {
                        setTitleDraft(session.title);
                        setEditingTitle(false);
                      }
                    }}
                    className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)] bg-white px-2.5 py-1 text-[17px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] focus:outline-none min-w-[260px]"
                  />
                  <Button type="button" size="sm" variant="primary" loading={savingTitle} onClick={handleSaveTitle}>
                    <Check size={13} weight="bold" />
                  </Button>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={sampleMode}
                  onClick={() => {
                    setTitleDraft(session.title);
                    setEditingTitle(true);
                  }}
                  title={sampleMode ? "Sample Preview Active" : "Click to rename session"}
                  className="group flex items-center gap-2 text-left cursor-pointer disabled:cursor-default"
                >
                  <h1 className="text-[18.5px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] truncate max-w-[480px]">
                    {activeSession.title}
                  </h1>
                  {!sampleMode && (
                    <PencilSimple
                      size={14}
                      weight="bold"
                      className="text-[var(--rl-text-muted)] opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
                    />
                  )}
                </button>
              )}
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11.5px] text-[var(--rl-text-muted)]">
                {activeSession.policy_class && <Badge variant="default">{activeSession.policy_class}</Badge>}
                <span className="font-mono">
                  {activeSession.uploaded_count}/3 PDFs · {activeSession.ready_count}/3 extracted
                </span>
                {sampleMode && <Badge variant="warning">Sample Preview (In-Memory)</Badge>}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setSampleMode((v) => !v)}
              title="Toggle sample Liberty Fire data to preview all 4 layouts immediately"
              className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-[12px] font-semibold transition-colors cursor-pointer ${
                sampleMode
                  ? "border-amber-400 bg-amber-50 text-amber-900"
                  : "border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)] hover:border-[var(--rl-black)]"
              }`}
            >
              <Eye size={13} weight="bold" />
              {sampleMode ? "Exit Sample Preview" : "Sample Preview"}
            </button>

            {!sampleMode && activeSession.ready_count >= 2 && (
              <Button
                type="button"
                size="sm"
                variant="primary"
                loading={runningCompare || activeSession.comparison_status === "running"}
                icon={<Sparkle size={13} weight="bold" />}
                onClick={handleRunCompare}
              >
                {activeSession.comparison_status === "ready" ? "Re-Run AI Compare" : "Run AI Compare"}
              </Button>
            )}

            {!sampleMode && (
              <Button
                type="button"
                size="sm"
                variant={notesOpen ? "primary" : "secondary"}
                icon={<NotePencil size={14} weight="bold" />}
                onClick={() => {
                  if (!notesOpen) setNotesDraft(session.notes || "");
                  setNotesOpen((v) => !v);
                }}
              >
                Notes{session.notes?.trim() ? " •" : ""}
              </Button>
            )}
          </div>
        </div>

        {/* 4 Switchable UI Structure Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--rl-border)]">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mr-1">
              Workspace Structure:
            </span>
            <div className="inline-flex flex-wrap rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 gap-0.5">
              {LAYOUT_OPTIONS.map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  onClick={() => handleSelectLayout(opt.key)}
                  className={`rounded-[4px] px-2.5 py-1 text-[12px] font-bold transition-colors cursor-pointer ${
                    layoutVariant === opt.key
                      ? "bg-[var(--rl-black)] text-white"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  {opt.shortLabel}
                </button>
              ))}
            </div>
          </div>
          <span className="text-[11.5px] text-[var(--rl-text-muted)]">
            <strong className="text-[var(--rl-text-strong)]">{activeLayoutMeta.name}:</strong>{" "}
            {activeLayoutMeta.tagline}
          </span>
        </div>
      </div>

      {/* Collapsible Session Notes Scratchpad */}
      {notesOpen && !sampleMode && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">Session Analyst Notes</span>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={!notesDirty}
              loading={savingNotes}
              icon={<FloppyDisk size={13} weight="bold" />}
              onClick={handleSaveNotes}
            >
              {notesDirty ? "Save Notes" : "Saved"}
            </Button>
          </div>
          <Textarea
            rows={3}
            value={notesDraft}
            onChange={(e) => setNotesDraft(e.target.value)}
            placeholder="Record key renewal observations, client instructions, or broker reminders for this session…"
          />
        </div>
      )}

      {/* Pure-Decimal Financial Delta Strip */}
      {comparison?.available && comparison.metrics.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {comparison.metrics.map((m, idx) => (
            <div
              key={`${m.pair}-${m.label}-${idx}`}
              className="inline-flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-3 py-1.5 text-[12px] shadow-sm"
            >
              <span className="text-[var(--rl-text-muted)] font-medium">
                {m.pair} · {m.label}:
              </span>
              <span
                className={`inline-flex items-center gap-1 font-mono font-bold ${
                  m.direction === "up"
                    ? "text-[var(--rl-red)]"
                    : m.direction === "down"
                      ? "text-[var(--rl-success)]"
                      : "text-[var(--rl-text-strong)]"
                }`}
              >
                {m.direction === "up" ? (
                  <TrendUp size={13} weight="bold" />
                ) : m.direction === "down" ? (
                  <TrendDown size={13} weight="bold" />
                ) : null}
                {m.delta_formatted}
                {m.delta_pct !== null ? ` (${m.delta_pct > 0 ? "+" : ""}${m.delta_pct}%)` : ""}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* Render Selected Layout Structure */}
      {layoutVariant === "v1_matrix" ? (
        <LayoutV1CommandMatrix {...layoutProps} />
      ) : layoutVariant === "v2_columns" ? (
        <LayoutV2LinkedColumns {...layoutProps} />
      ) : layoutVariant === "v3_redline" ? (
        <LayoutV3RedlineWorkbench {...layoutProps} />
      ) : (
        <LayoutV4AuditStepper {...layoutProps} />
      )}

      {/* Keep unused variable guard clean if no doc uploaded */}
      {!hasAnyDocument && sampleMode && null}
    </section>
  );
}
