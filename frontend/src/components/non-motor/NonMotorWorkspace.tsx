"use client";

import Link from "next/link";
import type { Route } from "next";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, FloppyDisk } from "@phosphor-icons/react";
import { Group, Panel, Separator, type Layout, type LayoutChangedMeta } from "react-resizable-panels";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { PageLoading } from "@/components/ui/page-loading";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { NonMotorAnalysisPanel } from "./NonMotorAnalysisPanel";
import { NonMotorChatPanel } from "./NonMotorChatPanel";
import { NonMotorPdfDrawer } from "./NonMotorPdfDrawer";
import { NonMotorProgressBanner } from "./NonMotorProgressBanner";
import { NonMotorToolbar, type NonMotorPaneId } from "./NonMotorToolbar";
import { buildSamplePreviewSession } from "./sample-preview-data";
import { ViewChangesOnly } from "./views/ViewChangesOnly";
import { ViewDocumentReader } from "./views/ViewDocumentReader";
import { ViewExecutiveBrief } from "./views/ViewExecutiveBrief";
import { ViewSideBySide } from "./views/ViewSideBySide";
import { ViewTableComparison } from "./views/ViewTableComparison";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorLayoutVariant,
  type NonMotorSessionDetail,
  type NonMotorSlotKey,
  type WorkspaceLayoutProps,
} from "./types";

const VIEW_STORAGE_KEY = "rl_nm_view_v2";
const PANES_STORAGE_KEY = "rl_nm_open_panes_v2";
const PANEL_SIZES_KEY = "rl_nm_pane_layouts_v2";

const PANE_META: Array<{ id: NonMotorPaneId; defaultWeight: number }> = [
  { id: "workspace", defaultWeight: 56 },
  { id: "review", defaultWeight: 24 },
  { id: "chat", defaultWeight: 26 },
  { id: "pdf", defaultWeight: 32 },
];

const SECTION_KEYS = ["summary", "risk", "premium", "perils", "coverage", "excesses", "clauses", "highlights", "locations", "audit"];

function normalizeViewKey(raw: string | null): NonMotorLayoutVariant {
  if (raw === "side_by_side" || raw === "table" || raw === "changes" || raw === "reader" || raw === "brief") {
    return raw;
  }
  if (raw === "v1_matrix") return "table";
  if (raw === "v3_redline") return "changes";
  if (raw === "v4_stepper") return "brief";
  return "side_by_side";
}

export function NonMotorWorkspace({ sessionId }: { sessionId: string }) {
  const { toast } = useToast();
  const [session, setSession] = useState<NonMotorSessionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [isDesktopLg, setIsDesktopLg] = useState(true);

  const [viewMode, setViewMode] = useState<NonMotorLayoutVariant>("side_by_side");
  const [sampleMode, setSampleMode] = useState(false);

  const [openPanes, setOpenPanes] = useState<Record<NonMotorPaneId, boolean>>({
    workspace: true,
    review: false,
    chat: false,
    pdf: false,
  });
  const [visibleSlots, setVisibleSlots] = useState<NonMotorSlotKey[]>([...SLOT_ORDER]);
  const [sectionCollapsed, setSectionCollapsed] = useState<Record<string, boolean>>({});

  const [savedLayouts, setSavedLayouts] = useState<Record<string, Layout>>({});
  const [layoutBump, setLayoutBump] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [savingTitle, setSavingTitle] = useState(false);
  const [notesOpen, setNotesOpen] = useState(false);
  const [notesDraft, setNotesDraft] = useState("");
  const [savingNotes, setSavingNotes] = useState(false);

  const [uploadingSlot, setUploadingSlot] = useState<NonMotorSlotKey | null>(null);
  const [extractingSlot, setExtractingSlot] = useState<NonMotorSlotKey | null>(null);
  const [removingSlot, setRemovingSlot] = useState<NonMotorSlotKey | null>(null);
  const [runningCompare, setRunningCompare] = useState(false);
  const [inspectedSlot, setInspectedSlot] = useState<NonMotorSlotKey>("existing_policy");
  const [inspectedPage, setInspectedPage] = useState<number>(1);
  const [focusedLabel, setFocusedLabel] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mq = window.matchMedia("(min-width: 1024px)");
    const sync = () => setIsDesktopLg(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    try {
      setViewMode(normalizeViewKey(window.localStorage.getItem(VIEW_STORAGE_KEY)));
      const rawPanes = window.localStorage.getItem(PANES_STORAGE_KEY);
      if (rawPanes) {
        const parsed = JSON.parse(rawPanes);
        if (parsed && typeof parsed === "object" && Object.values(parsed).some(Boolean)) {
          setOpenPanes({
            workspace: Boolean(parsed.workspace),
            review: Boolean(parsed.review),
            chat: Boolean(parsed.chat),
            pdf: Boolean(parsed.pdf),
          });
        }
      }
      const rawSizes = window.localStorage.getItem(PANEL_SIZES_KEY);
      if (rawSizes) {
        const parsedSizes = JSON.parse(rawSizes);
        if (parsedSizes && typeof parsedSizes === "object") setSavedLayouts(parsedSizes);
      }
    } catch {}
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

  function selectView(next: NonMotorLayoutVariant) {
    setViewMode(next);
    try {
      window.localStorage.setItem(VIEW_STORAGE_KEY, next);
    } catch {}
  }

  function updateOpenPanes(updater: (prev: Record<NonMotorPaneId, boolean>) => Record<NonMotorPaneId, boolean>) {
    setOpenPanes((prev) => {
      const next = updater(prev);
      if (!Object.values(next).some(Boolean)) {
        toast("Keep at least one pane visible.", "info");
        return prev;
      }
      try {
        window.localStorage.setItem(PANES_STORAGE_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });
  }

  function togglePane(id: NonMotorPaneId) {
    updateOpenPanes((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  function applyPreset(preset: "balanced" | "wide_pdf" | "chat_focus" | "reset") {
    if (preset === "reset") {
      setSavedLayouts({});
      try {
        window.localStorage.removeItem(PANEL_SIZES_KEY);
      } catch {}
      updateOpenPanes(() => ({ workspace: true, review: false, chat: false, pdf: false }));
      setVisibleSlots([...SLOT_ORDER]);
      setSectionCollapsed({});
      setLayoutBump((n) => n + 1);
      return;
    }
    let targetPanes: Record<NonMotorPaneId, boolean>;
    let weights: Record<string, number>;
    if (preset === "wide_pdf") {
      targetPanes = { workspace: true, review: false, chat: false, pdf: true };
      weights = { workspace: 40, pdf: 60 };
    } else if (preset === "chat_focus") {
      targetPanes = { workspace: true, review: false, chat: true, pdf: false };
      weights = { workspace: 45, chat: 55 };
    } else {
      targetPanes = { workspace: true, review: true, chat: true, pdf: false };
      weights = { workspace: 46, review: 27, chat: 27 };
    }
    const sig = PANE_META.filter((p) => targetPanes[p.id]).map((p) => p.id).join("|");
    updateOpenPanes(() => targetPanes);
    setSavedLayouts((prev) => {
      const next = { ...prev, [sig]: weights };
      try {
        window.localStorage.setItem(PANEL_SIZES_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });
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

  function toggleSection(key: string) {
    setSectionCollapsed((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  const allCollapsed = useMemo(
    () => SECTION_KEYS.every((k) => Boolean(sectionCollapsed[k])),
    [sectionCollapsed],
  );

  function toggleAllSections() {
    const nextVal = !allCollapsed;
    const nextMap: Record<string, boolean> = {};
    for (const k of SECTION_KEYS) nextMap[k] = nextVal;
    Object.keys(sectionCollapsed).forEach((k) => {
      nextMap[k] = nextVal;
    });
    setSectionCollapsed(nextMap);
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

  const anyBackgroundRunning = useMemo(() => {
    if (!session || sampleMode) return false;
    return (
      SLOT_ORDER.some((s) => session.documents[s]?.extraction_status === "extracting") ||
      session.comparison_status === "running"
    );
  }, [session, sampleMode]);

  useEffect(() => {
    if (!anyBackgroundRunning) return;
    const timer = setInterval(() => {
      fetchSession(true);
    }, 1500);
    return () => clearInterval(timer);
  }, [anyBackgroundRunning, fetchSession]);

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
      toast("Notes saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save notes.", "error");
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
      toast(`Reading ${SLOT_META[slot].label} PDF…`, "info");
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
      if (inspectedSlot === slot) {
        const nextAvail = SLOT_ORDER.find((s) => updated.documents[s] !== null);
        if (nextAvail) setInspectedSlot(nextAvail);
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
      updateOpenPanes((prev) => ({ ...prev, review: true }));
      toast("Running AI Review…", "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to start AI Review.", "error");
    } finally {
      setRunningCompare(false);
    }
  }

  function handleInspectPage(slot: NonMotorSlotKey, page = 1) {
    setInspectedSlot(slot);
    setInspectedPage(Math.max(1, page));
    if (!sampleMode) {
      updateOpenPanes((prev) => ({ ...prev, pdf: true }));
    }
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

  const notesDirty = notesDraft !== (session.notes || "");
  const layoutProps: WorkspaceLayoutProps = {
    session: activeSession,
    sampleMode,
    visibleSlots,
    sectionCollapsed,
    uploadingSlot,
    extractingSlot,
    removingSlot,
    runningCompare,
    inspectedSlot,
    focusedLabel,
    onFocusLabel: setFocusedLabel,
    onToggleSection: toggleSection,
    onToggleSlot: toggleSlot,
    onUploadFile: handleUploadFile,
    onTriggerExtract: handleTriggerExtract,
    onRemoveDocument: handleRemoveDocument,
    onRunCompare: handleRunCompare,
    onInspectPage: handleInspectPage,
  };

  const activePanes = PANE_META.filter((p) => openPanes[p.id] && (!sampleMode || p.id !== "pdf"));
  const safePanes = activePanes.length > 0 ? activePanes : [PANE_META[0]];
  const paneSignature = safePanes.map((p) => p.id).join("|");

  const totalWeight = safePanes.reduce((acc, p) => acc + p.defaultWeight, 0) || 1;
  const defaultLayout: Layout = {};
  let sumPct = 0;
  safePanes.forEach((p, i) => {
    if (i === safePanes.length - 1) {
      defaultLayout[p.id] = Number(Math.max(10, 100 - sumPct).toFixed(2));
    } else {
      const pct = Number(((p.defaultWeight / totalWeight) * 100).toFixed(2));
      defaultLayout[p.id] = pct;
      sumPct += pct;
    }
  });

  const savedForSig = savedLayouts[paneSignature];
  const activeLayout: Layout =
    savedForSig && safePanes.every((p) => typeof savedForSig[p.id] === "number" && savedForSig[p.id] >= 8)
      ? savedForSig
      : defaultLayout;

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

  function renderPaneContent(id: NonMotorPaneId, currentSession: NonMotorSessionDetail) {
    if (id === "workspace") {
      return (
        <div className="h-full overflow-y-auto pr-0.5 space-y-3">
          {viewMode === "side_by_side" ? (
            <ViewSideBySide {...layoutProps} />
          ) : viewMode === "table" ? (
            <ViewTableComparison {...layoutProps} />
          ) : viewMode === "changes" ? (
            <ViewChangesOnly {...layoutProps} />
          ) : viewMode === "reader" ? (
            <ViewDocumentReader {...layoutProps} />
          ) : (
            <ViewExecutiveBrief {...layoutProps} />
          )}
        </div>
      );
    }
    if (id === "review") {
      return (
        <div className="h-full rounded-[var(--rl-radius)] border border-[var(--rl-border)] overflow-hidden shadow-card">
          <NonMotorAnalysisPanel
            session={currentSession}
            sampleMode={sampleMode}
            runningCompare={runningCompare}
            onRunCompare={handleRunCompare}
            onFocusLabel={setFocusedLabel}
            onInspectPage={handleInspectPage}
            onClose={() => togglePane("review")}
          />
        </div>
      );
    }
    if (id === "chat") {
      return (
        <div className="h-full rounded-[var(--rl-radius)] border border-[var(--rl-border)] overflow-hidden shadow-card">
          <NonMotorChatPanel
            sessionId={currentSession.id}
            sampleMode={sampleMode}
            readyCount={currentSession.ready_count}
            onInspectPage={handleInspectPage}
            onClose={() => togglePane("chat")}
          />
        </div>
      );
    }
    return (
      <div className="h-full rounded-[var(--rl-radius)] border border-[var(--rl-border)] overflow-hidden shadow-card">
        <NonMotorPdfDrawer
          sessionId={currentSession.id}
          documents={currentSession.documents}
          activeSlot={inspectedSlot}
          pageNumber={inspectedPage}
          isResizing={isDragging}
          onSelectSlot={(s) => {
            setInspectedSlot(s);
            setInspectedPage(1);
          }}
          onClose={() => togglePane("pdf")}
        />
      </div>
    );
  }

  return (
    <section className="flex flex-col gap-2.5 lg:h-[calc(100vh-84px)] lg:min-h-[600px]">
      <NonMotorToolbar
        session={activeSession}
        sampleMode={sampleMode}
        viewMode={viewMode}
        openPanes={openPanes}
        visibleSlots={visibleSlots}
        allCollapsed={allCollapsed}
        editingTitle={editingTitle}
        titleDraft={titleDraft}
        savingTitle={savingTitle}
        runningCompare={runningCompare}
        notesOpen={notesOpen}
        hasNotes={Boolean(session.notes?.trim())}
        onTitleDraftChange={setTitleDraft}
        onStartEditTitle={() => {
          setTitleDraft(session.title);
          setEditingTitle(true);
        }}
        onCancelEditTitle={() => {
          setTitleDraft(session.title);
          setEditingTitle(false);
        }}
        onSaveTitle={handleSaveTitle}
        onToggleSample={() => setSampleMode((v) => !v)}
        onRunCompare={handleRunCompare}
        onToggleNotes={() => {
          if (!notesOpen) setNotesDraft(session.notes || "");
          setNotesOpen((v) => !v);
        }}
        onSelectView={selectView}
        onTogglePane={togglePane}
        onApplyPreset={applyPreset}
        onToggleSlot={toggleSlot}
        onToggleAllSections={toggleAllSections}
      />

      {notesOpen && !sampleMode && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-3 shadow-card space-y-2 shrink-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-bold text-[var(--rl-text-strong)]">Session Notes</span>
            <Button
              size="sm"
              variant="primary"
              disabled={!notesDirty}
              loading={savingNotes}
              icon={<FloppyDisk size={12} weight="bold" />}
              onClick={handleSaveNotes}
            >
              {notesDirty ? "Save Notes" : "Saved"}
            </Button>
          </div>
          <Textarea
            rows={2}
            value={notesDraft}
            onChange={(e) => setNotesDraft(e.target.value)}
            placeholder="Write broker notes or client follow-up reminders…"
          />
        </div>
      )}

      {!sampleMode && <NonMotorProgressBanner session={activeSession} />}

      {isDesktopLg ? (
        <div className="flex-1 min-h-0">
          <Group
            key={`${paneSignature}-${layoutBump}`}
            orientation="horizontal"
            defaultLayout={activeLayout}
            onLayoutChanged={handleLayoutChanged}
            className={`h-full w-full ${isDragging ? "select-none" : ""}`}
          >
            {safePanes.map((pane, idx) => (
              <Fragment key={pane.id}>
                {idx > 0 && (
                  <Separator
                    onPointerDown={() => setIsDragging(true)}
                    title="Drag to resize panes"
                    className="w-2.5 mx-0.5 self-stretch flex items-center justify-center group cursor-col-resize select-none"
                  >
                    <div
                      className={`w-1 h-16 rounded-full transition-colors ${
                        isDragging ? "bg-[var(--rl-red)]" : "bg-[#d1d1d6] group-hover:bg-[var(--rl-black)]"
                      }`}
                    />
                  </Separator>
                )}
                <Panel
                  id={pane.id}
                  defaultSize={`${activeLayout[pane.id]}%`}
                  minSize="10%"
                  className="min-w-0 h-full"
                >
                  {renderPaneContent(pane.id, activeSession)}
                </Panel>
              </Fragment>
            ))}
          </Group>
        </div>
      ) : (
        <div className="space-y-3">
          {safePanes.map((pane) => (
            <div key={pane.id} className={pane.id === "workspace" ? "" : "h-[520px]"}>
              {renderPaneContent(pane.id, activeSession)}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
