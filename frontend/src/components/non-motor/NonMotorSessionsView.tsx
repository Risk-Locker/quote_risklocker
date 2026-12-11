"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle,
  Columns,
  FilePdf,
  MagnifyingGlass,
  PencilSimple,
  Plus,
  Trash,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import {
  POLICY_CLASS_PRESETS,
  SLOT_META,
  SLOT_ORDER,
  type NonMotorHealthResponse,
  type NonMotorSessionDetail,
  type NonMotorSessionListItem,
} from "./types";

function formatRelativeTime(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diffMin = Math.floor((Date.now() - date.getTime()) / 60000);
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return date.toLocaleDateString("en-MY", { day: "2-digit", month: "short", year: "numeric" });
}

export function NonMotorSessionsView() {
  const router = useRouter();
  const { toast } = useToast();

  const [sessions, setSessions] = useState<NonMotorSessionListItem[]>([]);
  const [health, setHealth] = useState<NonMotorHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  // Create session dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newClass, setNewClass] = useState("");
  const [creating, setCreating] = useState(false);

  // Rename session dialog
  const [renameTarget, setRenameTarget] = useState<NonMotorSessionListItem | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [renameClass, setRenameClass] = useState("");
  const [renaming, setRenaming] = useState(false);

  // Delete session confirmation
  const [deleteTarget, setDeleteTarget] = useState<NonMotorSessionListItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadSessions = useCallback(async () => {
    setLoading(true);
    try {
      const [sessRes, healthRes] = await Promise.all([
        api<{ sessions: NonMotorSessionListItem[] }>("/non-motor/sessions"),
        api<NonMotorHealthResponse>("/non-motor/health").catch(() => null),
      ]);
      setSessions(sessRes.sessions || []);
      if (healthRes) setHealth(healthRes);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load Non-Motor sessions.", "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter(
      (s) =>
        s.title.toLowerCase().includes(q) ||
        (s.policy_class || "").toLowerCase().includes(q) ||
        (s.notes || "").toLowerCase().includes(q),
    );
  }, [sessions, search]);

  async function handleCreateSession() {
    setCreating(true);
    try {
      const created = await api<NonMotorSessionDetail>("/non-motor/sessions", {
        method: "POST",
        body: JSON.stringify({
          title: newTitle.trim() || "Untitled Session",
          policy_class: newClass.trim() || null,
        }),
      });
      setCreateOpen(false);
      setNewTitle("");
      setNewClass("");
      router.push(`/non-motor/sessions/${created.id}` as Route);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not create session.", "error");
      setCreating(false);
    }
  }

  async function handleRenameSession() {
    if (!renameTarget) return;
    const trimmed = renameTitle.trim();
    if (!trimmed) {
      toast("Session title cannot be empty.", "error");
      return;
    }
    setRenaming(true);
    try {
      await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(renameTarget.id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: trimmed,
          policy_class: renameClass.trim() || null,
          clear_policy_class: !renameClass.trim(),
        }),
      });
      setRenameTarget(null);
      toast("Session updated.", "success");
      loadSessions();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to update session.", "error");
    } finally {
      setRenaming(false);
    }
  }

  async function handleDeleteSession() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(deleteTarget.id)}`, {
        method: "DELETE",
      });
      setDeleteTarget(null);
      toast("Session removed.", "success");
      loadSessions();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to delete session.", "error");
    } finally {
      setDeleting(false);
    }
  }

  const aiMode = health?.ai_engine?.mode;
  const dedicatedCount = health?.ai_engine?.dedicated_keys_count ?? 0;

  return (
    <section className="mx-auto max-w-6xl space-y-6">
      {/* Clean Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[28px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Non-Motor Sessions
            </h1>
            {health && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                  aiMode === "dedicated"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : aiMode === "shared_fallback"
                      ? "border-amber-200 bg-amber-50 text-amber-800"
                      : "border-rose-200 bg-rose-50 text-rose-700"
                }`}
              >
                <span
                  className={`size-1.5 rounded-full ${
                    aiMode === "dedicated"
                      ? "bg-emerald-500"
                      : aiMode === "shared_fallback"
                        ? "bg-amber-500"
                        : "bg-rose-500"
                  }`}
                />
                {aiMode === "dedicated"
                  ? `Isolated DB · ${dedicatedCount} Dedicated AI Key`
                  : aiMode === "shared_fallback"
                    ? "Isolated DB · Shared AI Fleet"
                    : "Isolated DB · AI Key Unconfigured"}
              </span>
            )}
          </div>
          <p className="text-[14px] text-[var(--rl-text-muted)]">
            Create a session, upload your Existing Policy, Renewal Quotation, and Renewal Policy PDFs side-by-side, and review saved Vision extractions anytime.
          </p>
        </div>

        <Button
          type="button"
          variant="primary"
          icon={<Plus size={16} weight="bold" />}
          onClick={() => setCreateOpen(true)}
        >
          New Session
        </Button>
      </div>

      {/* Search Strip */}
      {sessions.length > 0 && (
        <div className="relative max-w-md">
          <MagnifyingGlass
            size={15}
            weight="bold"
            className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
          />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search sessions by client name, class, or notes…"
            className="pl-9 bg-[var(--rl-surface)]"
          />
        </div>
      )}

      {/* Sessions Content */}
      {loading ? (
        <div className="grid place-items-center py-20">
          <Spinner size={26} />
        </div>
      ) : sessions.length === 0 ? (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 sm:p-10 shadow-card space-y-6">
          <div className="max-w-xl space-y-2">
            <Badge variant="default">3-Column Comparison Workspace</Badge>
            <h2 className="text-[20px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Start your first Non-Motor comparison session
            </h2>
            <p className="text-[13.5px] text-[var(--rl-text-muted)] leading-relaxed">
              Every session keeps all three 13–30 page renewal documents and their extracted breakdowns saved neatly in one place — simple as a ChatGPT thread.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            {SLOT_ORDER.map((slot) => {
              const meta = SLOT_META[slot];
              return (
                <div
                  key={slot}
                  className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-4 space-y-1.5"
                >
                  <div className={`h-1 w-10 rounded-full ${meta.accentBar}`} />
                  <div className="font-mono text-[11px] font-bold text-[var(--rl-text-muted)] pt-1">
                    STEP {meta.step}
                  </div>
                  <div className="text-[14px] font-bold text-[var(--rl-text-strong)]">{meta.label}</div>
                  <p className="text-[12px] text-[var(--rl-text-muted)]">{meta.subtitle}</p>
                </div>
              );
            })}
          </div>

          <div>
            <Button
              type="button"
              variant="primary"
              icon={<Plus size={16} weight="bold" />}
              onClick={() => setCreateOpen(true)}
            >
              Create First Session
            </Button>
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center text-[13.5px] text-[var(--rl-text-muted)]">
          No sessions match &ldquo;{search}&rdquo;.
        </div>
      ) : (
        <div className="grid gap-3.5">
          {filtered.map((item) => (
            <div
              key={item.id}
              className="group rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 sm:p-5 shadow-card hover:border-[var(--rl-black)] transition-colors space-y-3.5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      href={`/non-motor/sessions/${item.id}` as Route}
                      className="text-[17px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)] hover:underline truncate"
                    >
                      {item.title}
                    </Link>
                    {item.policy_class && <Badge variant="default">{item.policy_class}</Badge>}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[12px] text-[var(--rl-text-muted)]">
                    <span className="font-mono">
                      {item.uploaded_count}/3 PDFs · {item.ready_count}/3 extracted
                    </span>
                    {item.updated_at && (
                      <>
                        <span>·</span>
                        <span>Updated {formatRelativeTime(item.updated_at)}</span>
                      </>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    title="Rename session"
                    onClick={() => {
                      setRenameTarget(item);
                      setRenameTitle(item.title);
                      setRenameClass(item.policy_class || "");
                    }}
                    className="rounded-[var(--rl-radius-sm)] p-2 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] transition-colors cursor-pointer"
                  >
                    <PencilSimple size={15} weight="bold" />
                  </button>
                  <button
                    type="button"
                    title="Delete session"
                    onClick={() => setDeleteTarget(item)}
                    className="rounded-[var(--rl-radius-sm)] p-2 text-[var(--rl-text-muted)] hover:bg-[var(--rl-red-light)] hover:text-[var(--rl-red)] transition-colors cursor-pointer"
                  >
                    <Trash size={15} weight="bold" />
                  </button>
                  <Link href={`/non-motor/sessions/${item.id}` as Route}>
                    <Button variant="primary" size="sm" icon={<ArrowRight size={14} weight="bold" />}>
                      Open Workspace
                    </Button>
                  </Link>
                </div>
              </div>

              {/* 3-Slot Pipeline Strip */}
              <div className="grid gap-2 sm:grid-cols-3">
                {SLOT_ORDER.map((slot) => {
                  const meta = SLOT_META[slot];
                  const doc = item.slots[slot];
                  return (
                    <Link
                      key={slot}
                      href={`/non-motor/sessions/${item.id}` as Route}
                      className={`flex items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border px-3 py-2 text-[12px] transition-colors ${
                        doc
                          ? "border-[var(--rl-border)] bg-[var(--rl-bg)]/60 hover:border-[var(--rl-black)]"
                          : "border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-text-muted)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-mono text-[10.5px] font-bold text-[var(--rl-text-muted)] shrink-0">
                          {meta.step}
                        </span>
                        <div className="min-w-0">
                          <div className="font-semibold text-[var(--rl-text-strong)] truncate">
                            {meta.label}
                          </div>
                          <div className="text-[11px] text-[var(--rl-text-muted)] truncate">
                            {doc ? doc.original_filename : "No PDF uploaded"}
                          </div>
                        </div>
                      </div>
                      {doc ? (
                        <div className="flex items-center gap-1 shrink-0 font-mono text-[11px]">
                          {doc.extraction_status === "ready" ? (
                            <CheckCircle size={14} weight="fill" className="text-[var(--rl-success)]" />
                          ) : (
                            <FilePdf size={14} weight="bold" className="text-[var(--rl-red)]" />
                          )}
                          <span>{doc.page_count}p</span>
                        </div>
                      ) : (
                        <Columns size={13} className="text-[var(--rl-text-muted)] shrink-0 opacity-60" />
                      )}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* New Session Dialog */}
      <Dialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="New Non-Motor Session"
        description="Start a dedicated 3-column comparison workspace for an Existing Policy, Renewal Quotation, and Renewal Policy."
        confirmLabel="Create & Open"
        loading={creating}
        onConfirm={handleCreateSession}
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Session Name
            </label>
            <Input
              autoFocus
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleCreateSession();
                }
              }}
              placeholder="e.g. Syarikat Maju — Fire & Liability 2026"
            />
          </div>

          <div className="space-y-2">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Policy Class <span className="font-normal text-[var(--rl-text-muted)]">(optional)</span>
            </label>
            <Input
              value={newClass}
              onChange={(e) => setNewClass(e.target.value)}
              placeholder="Choose a preset below or type custom class…"
            />
            <div className="flex flex-wrap gap-1.5 pt-0.5">
              {POLICY_CLASS_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setNewClass(newClass === preset ? "" : preset)}
                  className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
                    newClass === preset
                      ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                      : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text)] hover:border-[var(--rl-black)]"
                  }`}
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>
        </div>
      </Dialog>

      {/* Rename Session Dialog */}
      <Dialog
        open={Boolean(renameTarget)}
        onOpenChange={(open) => {
          if (!open) setRenameTarget(null);
        }}
        title="Rename Session"
        confirmLabel="Save"
        loading={renaming}
        onConfirm={handleRenameSession}
      >
        <div className="space-y-3">
          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Session Name
            </label>
            <Input
              autoFocus
              value={renameTitle}
              onChange={(e) => setRenameTitle(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Policy Class <span className="font-normal text-[var(--rl-text-muted)]">(optional)</span>
            </label>
            <Input
              value={renameClass}
              onChange={(e) => setRenameClass(e.target.value)}
              placeholder="e.g. Fire & Property"
            />
          </div>
        </div>
      </Dialog>

      {/* Delete Session Confirmation */}
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title="Delete this session?"
        message={
          deleteTarget
            ? `This removes "${deleteTarget.title}" and its saved slot documents from your Non-Motor sessions list.`
            : undefined
        }
        confirmLabel="Delete Session"
        loading={deleting}
        onConfirm={handleDeleteSession}
      />
    </section>
  );
}
