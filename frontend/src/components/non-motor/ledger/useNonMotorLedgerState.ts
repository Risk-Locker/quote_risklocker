"use client";

import type { Route } from "next";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import type { NonMotorHealthResponse, NonMotorSessionDetail, NonMotorSessionListItem } from "../types";

export type UrgencyTab = "all" | "expiring_90" | "urgent_60" | "urgent_30" | "open_warnings" | "quote_check" | "policy_check" | "verified";
export type LedgerCounts = Record<UrgencyTab, number>;

const EMPTY_COUNTS: LedgerCounts = { all: 0, expiring_90: 0, urgent_60: 0, urgent_30: 0, open_warnings: 0, quote_check: 0, policy_check: 0, verified: 0 };

export function useNonMotorLedgerState() {
  const router = useRouter();
  const { toast } = useToast();
  const quickDropInputRef = useRef<HTMLInputElement | null>(null);

  const [sessions, setSessions] = useState<NonMotorSessionListItem[]>([]);
  const [counts, setCounts] = useState<LedgerCounts>(EMPTY_COUNTS);
  const [health, setHealth] = useState<NonMotorHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [activeTab, setActiveTab] = useState<UrgencyTab>("all");
  const [quickUploading, setQuickUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newClass, setNewClass] = useState("");
  const [creating, setCreating] = useState(false);

  const [renameTarget, setRenameTarget] = useState<NonMotorSessionListItem | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [renameClass, setRenameClass] = useState("");
  const [renaming, setRenaming] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<NonMotorSessionListItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const reportError = useCallback((err: unknown, fallback: string) => {
    const msg = err instanceof Error ? err.message : fallback;
    setErrorBanner(msg);
    toast(msg, "error");
  }, [toast]);

  const loadSessions = useCallback(async (tab = activeTab, q = search) => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (tab !== "all") qs.set("urgency", tab);
      if (q.trim()) qs.set("q", q.trim());
      const [sessRes, healthRes] = await Promise.all([
        api<{ sessions: NonMotorSessionListItem[]; counts?: Partial<LedgerCounts> }>(`/non-motor/ledger${qs.toString() ? `?${qs.toString()}` : ""}`),
        api<NonMotorHealthResponse>("/non-motor/health").catch(() => null),
      ]);
      setSessions(sessRes.sessions || []);
      if (sessRes.counts) setCounts({ ...EMPTY_COUNTS, ...sessRes.counts });
      if (healthRes) setHealth(healthRes);
      setErrorBanner(null);
    } catch (err) {
      reportError(err, "Failed to load Non-Motor Renewal Ledger.");
    } finally {
      setLoading(false);
    }
  }, [activeTab, search, reportError]);

  useEffect(() => {
    const t = setTimeout(() => { void loadSessions(activeTab, search); }, 150);
    return () => clearTimeout(t);
  }, [activeTab, search, loadSessions]);

  async function handleQuickDropFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setQuickUploading(true);
    setErrorBanner(null);
    let lastId: string | null = null;
    try {
      for (const f of Array.from(files)) {
        const form = new FormData();
        form.append("file", f);
        form.append("auto_extract", "true");
        const created = await api<NonMotorSessionDetail>("/non-motor/sessions/quick-upload", { method: "POST", body: form });
        lastId = created.id;
      }
      toast(files.length === 1 ? "Existing Policy uploaded — reading details…" : `${files.length} Existing Policies uploaded — extracting…`, "success");
      if (files.length === 1 && lastId) router.push(`/non-motor/sessions/${lastId}` as Route);
      else await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Quick upload failed.");
    } finally {
      setQuickUploading(false);
    }
  }

  async function handleCreateSession() {
    setCreating(true);
    setErrorBanner(null);
    try {
      const created = await api<NonMotorSessionDetail>("/non-motor/sessions", {
        method: "POST",
        body: JSON.stringify({ title: newTitle.trim() || "Untitled Session", policy_class: newClass.trim() || null }),
      });
      setCreateOpen(false);
      setNewTitle("");
      setNewClass("");
      router.push(`/non-motor/sessions/${created.id}` as Route);
    } catch (err) {
      reportError(err, "Could not create session.");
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
        body: JSON.stringify({ title: trimmed, policy_class: renameClass.trim() || null, clear_policy_class: !renameClass.trim() }),
      });
      setRenameTarget(null);
      toast("Deal updated.", "success");
      await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Failed to update deal.");
    } finally {
      setRenaming(false);
    }
  }

  async function handleDeleteSession() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(deleteTarget.id)}`, { method: "DELETE" });
      setDeleteTarget(null);
      toast("Moved to Non-Motor Trash.", "success");
      await loadSessions(activeTab, search);
    } catch (err) {
      reportError(err, "Failed to delete deal.");
    } finally {
      setDeleting(false);
    }
  }

  const hasAny = useMemo(() => counts.all > 0 || sessions.length > 0, [counts.all, sessions.length]);

  return {
    quickDropInputRef, sessions, counts, health, loading, errorBanner, clearErrorBanner: () => setErrorBanner(null),
    search, setSearch, activeTab, setActiveTab, quickUploading, dragActive, setDragActive, hasAny,
    createOpen, setCreateOpen, newTitle, setNewTitle, newClass, setNewClass, creating,
    renameTarget, setRenameTarget, renameTitle, setRenameTitle, renameClass, setRenameClass, renaming,
    deleteTarget, setDeleteTarget, deleting,
    handleQuickDropFiles, handleCreateSession, handleRenameSession, handleDeleteSession,
  };
}
