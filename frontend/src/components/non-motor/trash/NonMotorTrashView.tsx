"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowCounterClockwise, FilePdf, MagnifyingGlass, Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { hasPortalAdmin, useAuth } from "@/lib/auth";
import { formatMalaysiaDateTime } from "@/lib/date-format";

type TrashedSession = {
  id: string;
  title: string;
  existing_policy_no?: string | null;
  insured_name?: string | null;
  policy_class?: string | null;
  deleted_at?: string | null;
};

type TrashedDoc = {
  id: string;
  session_id: string;
  session_title?: string | null;
  existing_policy_no?: string | null;
  slot: string;
  original_filename: string;
  page_count: number;
  revision_number?: number;
  delete_reason?: string;
  has_active_slot_doc?: boolean;
  active_slot_filename?: string | null;
  active_slot_revision?: number | null;
  deleted_at?: string | null;
};

type NonMotorTrashPayload = { sessions: TrashedSession[]; documents: TrashedDoc[] };
type TrashTab = "sessions" | "all_docs" | "manual" | "replaced_revision";

const REASON_LABELS: Record<string, string> = {
  manual: "Manual Delete",
  replaced_revision: "Replaced Revision",
  session_deleted: "Deal Deleted",
  restored_swap: "Swapped on Restore",
};

export function NonMotorTrashView() {
  const { user } = useAuth();
  const { toast } = useToast();
  const isAdmin = hasPortalAdmin(user, "non_motor");
  const [data, setData] = useState<NonMotorTrashPayload>({ sessions: [], documents: [] });
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<TrashTab>("sessions");
  const [search, setSearch] = useState("");
  const [slotFilter, setSlotFilter] = useState<string>("all");
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(() => new Set());
  const [restoringId, setRestoringId] = useState<string | null>(null);
  const [confirmSwapDoc, setConfirmSwapDoc] = useState<TrashedDoc | null>(null);
  const [confirmForever, setConfirmForever] = useState<{ entity_type: "session" | "document"; entity_id: string; label: string } | null>(null);
  const [confirmBulkDelete, setConfirmBulkDelete] = useState(false);
  const [confirmEmpty, setConfirmEmpty] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api<NonMotorTrashPayload>("/non-motor/trash"));
      setSelectedKeys(new Set());
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not load Non-Motor Trash.", "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const q = search.trim().toLowerCase();
  const filteredSessions = useMemo(
    () => data.sessions.filter((s) => !q || `${s.title} ${s.existing_policy_no || ""} ${s.insured_name || ""}`.toLowerCase().includes(q)),
    [data.sessions, q],
  );
  const filteredDocs = useMemo(() => {
    return data.documents.filter((d) => {
      if (tab === "manual" && (d.delete_reason || "manual") !== "manual") return false;
      if (tab === "replaced_revision" && d.delete_reason !== "replaced_revision") return false;
      if (slotFilter !== "all" && d.slot !== slotFilter) return false;
      if (q && !`${d.original_filename} ${d.session_title || ""} ${d.existing_policy_no || ""} ${d.slot}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data.documents, tab, slotFilter, q]);

  const manualCount = useMemo(() => data.documents.filter((d) => (d.delete_reason || "manual") === "manual").length, [data.documents]);
  const replacedCount = useMemo(() => data.documents.filter((d) => d.delete_reason === "replaced_revision").length, [data.documents]);

  async function executeRestore(kind: "session" | "document", id: string) {
    setRestoringId(id);
    try {
      const path = kind === "session" ? `/non-motor/trash/sessions/${encodeURIComponent(id)}/restore` : `/non-motor/trash/documents/${encodeURIComponent(id)}/restore`;
      const res = await api<{ duplicate_policy_warning?: boolean; swapped_active?: boolean }>(path, { method: "POST" });
      toast(
        kind === "document"
          ? res.swapped_active
            ? "PDF restored to slot (previous active PDF moved to Trash; stale sign-offs cleared)."
            : "PDF restored to its slot."
          : res.duplicate_policy_warning
            ? "Deal restored with a duplicate Policy No. warning — review it in the Ledger."
            : "Deal restored to Non-Motor Renewal Ledger.",
        res.duplicate_policy_warning ? "info" : "success",
      );
      await load();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Restore failed.", "error");
    } finally {
      setRestoringId(null);
    }
  }

  function toggleKey(key: string) {
    setSelectedKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  async function runBulkAction(action: "restore" | "delete") {
    const items = Array.from(selectedKeys).map((k) => {
      const [entity_type, entity_id] = k.split(":", 2);
      return { entity_type, entity_id };
    });
    if (items.length === 0) return;
    setBusy(true);
    try {
      const endpoint = action === "restore" ? "/non-motor/trash/bulk-restore" : "/non-motor/trash/bulk-delete-forever";
      await api(endpoint, { method: "POST", body: JSON.stringify({ items }) });
      toast(action === "restore" ? `Restored ${items.length} item(s).` : `Permanently deleted ${items.length} item(s).`, "success");
      setConfirmBulkDelete(false);
      await load();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Bulk trash operation failed.", "error");
    } finally {
      setBusy(false);
    }
  }

  async function deleteForever() {
    if (!confirmForever) return;
    setBusy(true);
    try {
      await api("/non-motor/trash/delete-forever", {
        method: "POST",
        body: JSON.stringify({ entity_type: confirmForever.entity_type, entity_id: confirmForever.entity_id }),
      });
      toast("Permanently deleted from Non-Motor vault.", "success");
      setConfirmForever(null);
      await load();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Delete failed.", "error");
    } finally {
      setBusy(false);
    }
  }

  async function emptyTrash() {
    setBusy(true);
    try {
      await api("/non-motor/trash/empty", { method: "POST" });
      toast("Non-Motor Trash emptied.", "success");
      setConfirmEmpty(false);
      await load();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not empty Trash.", "error");
    } finally {
      setBusy(false);
    }
  }

  const totalCount = data.sessions.length + data.documents.length;

  return (
    <section className="w-full max-w-full min-w-0 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">Non-Motor Trash</h1>
          <p className="mt-1 text-[13.5px] text-[var(--rl-text-muted)]">
            Soft-deleted Non-Motor Ledger deals, manual PDF deletes, and replaced slot revisions inside <code>rl_nonmotor</code>.
          </p>
        </div>
        {isAdmin && totalCount > 0 && (
          <Button variant="danger" size="sm" icon={<Trash size={14} weight="bold" />} onClick={() => setConfirmEmpty(true)}>
            Empty Non-Motor Trash
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              { key: "sessions", label: `Deals (${data.sessions.length})` },
              { key: "all_docs", label: `All PDFs (${data.documents.length})` },
              { key: "manual", label: `Manual Deletes (${manualCount})` },
              { key: "replaced_revision", label: `Replaced Revisions (${replacedCount})` },
            ] as const
          ).map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => { setTab(item.key); setSelectedKeys(new Set()); }}
              className={`rounded-[var(--rl-radius-sm)] px-3 py-1.5 text-[12px] font-semibold cursor-pointer ${
                tab === item.key ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)]"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {tab !== "sessions" && (
            <select
              aria-label="Filter trash by slot"
              value={slotFilter}
              onChange={(e) => setSlotFilter(e.target.value)}
              className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-2 text-[12px] font-medium"
            >
              <option value="all">All Slots</option>
              <option value="existing_policy">Existing Policy</option>
              <option value="renewal_quotation">Renewal Quote</option>
              <option value="renewal_policy">Renewal Policy</option>
            </select>
          )}
          <div className="relative w-64">
            <MagnifyingGlass size={13} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search deal, policy no., PDF…" className="pl-7 h-8 text-[12px]" />
          </div>
        </div>
      </div>

      {selectedKeys.size > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-black)] bg-[var(--rl-surface)] px-3.5 py-2 flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[12px] font-bold">{selectedKeys.size} selected</span>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="secondary" loading={busy} icon={<ArrowCounterClockwise size={13} weight="bold" />} onClick={() => void runBulkAction("restore")}>
              Restore Selected ({selectedKeys.size})
            </Button>
            {isAdmin && (
              <Button size="sm" variant="danger" disabled={busy} icon={<Trash size={13} weight="bold" />} onClick={() => setConfirmBulkDelete(true)}>
                Delete Forever ({selectedKeys.size})
              </Button>
            )}
          </div>
        </div>
      )}

      {loading ? (
        <PageLoading />
      ) : tab === "sessions" ? (
        filteredSessions.length === 0 ? (
          <Card className="p-8 text-center text-[13px] text-[var(--rl-text-muted)]">No deleted Non-Motor deals match your filter.</Card>
        ) : (
          <div className="grid gap-3">
            {filteredSessions.map((s) => {
              const key = `session:${s.id}`;
              return (
                <Card key={s.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0">
                    <input type="checkbox" aria-label={`Select ${s.title}`} checked={selectedKeys.has(key)} onChange={() => toggleKey(key)} className="mt-1 h-4 w-4 accent-[var(--rl-black)] cursor-pointer" />
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        {s.existing_policy_no && <span className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 font-mono text-[11px] font-bold">{s.existing_policy_no}</span>}
                        <span className="font-bold text-[14px] text-[var(--rl-text-strong)]">{s.title}</span>
                      </div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">{s.policy_class || "General"} · Deleted {s.deleted_at ? formatMalaysiaDateTime(s.deleted_at) : ""}</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="secondary" loading={restoringId === s.id} icon={<ArrowCounterClockwise size={13} weight="bold" />} onClick={() => void executeRestore("session", s.id)}>Restore</Button>
                    {isAdmin && <Button size="sm" variant="danger" icon={<Trash size={13} weight="bold" />} onClick={() => setConfirmForever({ entity_type: "session", entity_id: s.id, label: s.title })}>Delete Forever</Button>}
                  </div>
                </Card>
              );
            })}
          </div>
        )
      ) : filteredDocs.length === 0 ? (
        <Card className="p-8 text-center text-[13px] text-[var(--rl-text-muted)]">No deleted Non-Motor PDFs match your filter.</Card>
      ) : (
        <div className="grid gap-3">
          {filteredDocs.map((d) => {
            const key = `document:${d.id}`;
            const reasonLabel = REASON_LABELS[d.delete_reason || "manual"] || d.delete_reason || "Manual Delete";
            return (
              <Card key={d.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-start gap-3 min-w-0">
                  <input type="checkbox" aria-label={`Select ${d.original_filename}`} checked={selectedKeys.has(key)} onChange={() => toggleKey(key)} className="mt-1 h-4 w-4 accent-[var(--rl-black)] cursor-pointer" />
                  <FilePdf size={20} weight="fill" className="text-[var(--rl-red)] shrink-0 mt-0.5" />
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-bold text-[13.5px] text-[var(--rl-text-strong)] truncate">{d.original_filename}</span>
                      <Badge variant={(d.revision_number ?? 1) > 1 ? "warning" : "default"}>Rev {d.revision_number ?? 1}</Badge>
                      <Badge variant={d.delete_reason === "replaced_revision" ? "warning" : "default"}>{reasonLabel}</Badge>
                    </div>
                    <div className="text-[11.5px] text-[var(--rl-text-muted)]">
                      {d.existing_policy_no ? <span className="font-mono font-semibold text-[var(--rl-text-strong)] mr-1.5">{d.existing_policy_no}</span> : null}
                      {d.session_title ? <span className="mr-1.5">{d.session_title} ·</span> : null}
                      <span className="font-mono">{d.slot} · {d.page_count}p · Deleted {d.deleted_at ? formatMalaysiaDateTime(d.deleted_at) : ""}</span>
                    </div>
                    {d.has_active_slot_doc && (
                      <div className="text-[11px] text-amber-800">
                        Active slot currently holds: <span className="font-mono">{d.active_slot_filename} (Rev {d.active_slot_revision ?? 1})</span>
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={restoringId === d.id}
                    icon={<ArrowCounterClockwise size={13} weight="bold" />}
                    onClick={() => (d.has_active_slot_doc ? setConfirmSwapDoc(d) : void executeRestore("document", d.id))}
                  >
                    Restore
                  </Button>
                  {isAdmin && (
                    <Button size="sm" variant="danger" icon={<Trash size={13} weight="bold" />} onClick={() => setConfirmForever({ entity_type: "document", entity_id: d.id, label: d.original_filename })}>
                      Delete Forever
                    </Button>
                  )}
                </div>
              </Card>
            );
          })}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(confirmSwapDoc)}
        onOpenChange={(o) => !o && setConfirmSwapDoc(null)}
        title="Replace Active Slot PDF on Restore?"
        message={
          confirmSwapDoc
            ? `Restoring "${confirmSwapDoc.original_filename} (Rev ${confirmSwapDoc.revision_number ?? 1})" will move the currently active "${confirmSwapDoc.active_slot_filename}" to Trash and clear stale Quote/Policy sign-offs.`
            : undefined
        }
        confirmLabel="Swap & Restore PDF"
        loading={Boolean(confirmSwapDoc && restoringId === confirmSwapDoc.id)}
        onConfirm={() => {
          const target = confirmSwapDoc;
          setConfirmSwapDoc(null);
          if (target) void executeRestore("document", target.id);
        }}
      />
      <ConfirmDialog open={Boolean(confirmForever)} onOpenChange={(o) => !o && setConfirmForever(null)} title="Permanently delete from Non-Motor?" message={confirmForever ? `"${confirmForever.label}" and its PDF storage object will be purged permanently.` : undefined} confirmLabel="Delete Forever" loading={busy} onConfirm={() => void deleteForever()} />
      <ConfirmDialog open={confirmBulkDelete} onOpenChange={setConfirmBulkDelete} title={`Permanently Delete ${selectedKeys.size} Item(s)?`} message="Selected deals and PDFs will be purged permanently from rl_nonmotor and storage." confirmLabel="Delete Forever" loading={busy} onConfirm={() => void runBulkAction("delete")} />
      <ConfirmDialog open={confirmEmpty} onOpenChange={setConfirmEmpty} title="Empty Non-Motor Trash?" message="All soft-deleted Non-Motor deals and PDFs will be permanently purged." confirmLabel="Empty Trash" loading={busy} onConfirm={() => void emptyTrash()} />
    </section>
  );
}
