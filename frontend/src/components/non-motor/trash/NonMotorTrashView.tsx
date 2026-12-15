"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowCounterClockwise, FilePdf, Trash } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { hasPortalAdmin, useAuth } from "@/lib/auth";
import { formatMalaysiaDateTime } from "@/lib/date-format";

type TrashedSession = {
  id: string;
  title: string;
  existing_policy_no?: string | null;
  policy_class?: string | null;
  deleted_at?: string | null;
};

type TrashedDoc = {
  id: string;
  session_id: string;
  slot: string;
  original_filename: string;
  page_count: number;
  deleted_at?: string | null;
};

type NonMotorTrashPayload = { sessions: TrashedSession[]; documents: TrashedDoc[] };

export function NonMotorTrashView() {
  const { user } = useAuth();
  const { toast } = useToast();
  const isAdmin = hasPortalAdmin(user, "non_motor");
  const [data, setData] = useState<NonMotorTrashPayload>({ sessions: [], documents: [] });
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<"sessions" | "documents">("sessions");
  const [restoringId, setRestoringId] = useState<string | null>(null);
  const [confirmForever, setConfirmForever] = useState<{ entity_type: "session" | "document"; entity_id: string; label: string } | null>(null);
  const [confirmEmpty, setConfirmEmpty] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api<NonMotorTrashPayload>("/non-motor/trash"));
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not load Non-Motor Trash.", "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRestore(kind: "session" | "document", id: string) {
    setRestoringId(id);
    try {
      const path = kind === "session" ? `/non-motor/trash/sessions/${encodeURIComponent(id)}/restore` : `/non-motor/trash/documents/${encodeURIComponent(id)}/restore`;
      const res = await api<{ duplicate_policy_warning?: boolean }>(path, { method: "POST" });
      toast(
        kind === "document"
          ? "PDF restored to its slot."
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

  const renderRowActions = (kind: "session" | "document", id: string, label: string) => (
    <div className="flex items-center gap-2">
      <Button size="sm" variant="secondary" loading={restoringId === id} icon={<ArrowCounterClockwise size={13} weight="bold" />} onClick={() => void handleRestore(kind, id)}>
        Restore
      </Button>
      {isAdmin && (
        <Button size="sm" variant="danger" icon={<Trash size={13} weight="bold" />} onClick={() => setConfirmForever({ entity_type: kind, entity_id: id, label })}>
          Delete Forever
        </Button>
      )}
    </div>
  );

  const totalCount = data.sessions.length + data.documents.length;

  return (
    <section className="mx-auto max-w-5xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">Non-Motor Trash</h1>
          <p className="mt-1 text-[13.5px] text-[var(--rl-text-muted)]">
            Soft-deleted Non-Motor Ledger deals and PDFs inside <code>rl_nonmotor</code> remain recoverable until permanently purged.
          </p>
        </div>
        {isAdmin && totalCount > 0 && (
          <Button variant="danger" size="sm" icon={<Trash size={14} weight="bold" />} onClick={() => setConfirmEmpty(true)}>
            Empty Non-Motor Trash
          </Button>
        )}
      </div>

      <div className="flex gap-2">
        {(
          [
            { key: "sessions", label: `Deleted Policies / Deals (${data.sessions.length})` },
            { key: "documents", label: `Deleted PDFs (${data.documents.length})` },
          ] as const
        ).map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setTab(item.key)}
            className={`rounded-[var(--rl-radius-sm)] px-3.5 py-2 text-[12.5px] font-semibold cursor-pointer ${
              tab === item.key ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)]"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {loading ? (
        <PageLoading />
      ) : tab === "sessions" ? (
        data.sessions.length === 0 ? (
          <Card className="p-8 text-center text-[13px] text-[var(--rl-text-muted)]">No deleted Non-Motor deals in Trash.</Card>
        ) : (
          <div className="grid gap-3">
            {data.sessions.map((s) => (
              <Card key={s.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-0.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {s.existing_policy_no && <span className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 font-mono text-[11px] font-bold">{s.existing_policy_no}</span>}
                    <span className="font-bold text-[14px] text-[var(--rl-text-strong)]">{s.title}</span>
                  </div>
                  <div className="text-[12px] text-[var(--rl-text-muted)]">{s.policy_class || "General"} · Deleted {s.deleted_at ? formatMalaysiaDateTime(s.deleted_at) : ""}</div>
                </div>
                {renderRowActions("session", s.id, s.title)}
              </Card>
            ))}
          </div>
        )
      ) : data.documents.length === 0 ? (
        <Card className="p-8 text-center text-[13px] text-[var(--rl-text-muted)]">No deleted Non-Motor PDFs in Trash.</Card>
      ) : (
        <div className="grid gap-3">
          {data.documents.map((d) => (
            <Card key={d.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <FilePdf size={20} weight="fill" className="text-[var(--rl-red)] shrink-0" />
                <div className="min-w-0">
                  <div className="font-bold text-[13.5px] text-[var(--rl-text-strong)] truncate">{d.original_filename}</div>
                  <div className="text-[11.5px] font-mono text-[var(--rl-text-muted)]">{d.slot} · {d.page_count}p · Deleted {d.deleted_at ? formatMalaysiaDateTime(d.deleted_at) : ""}</div>
                </div>
              </div>
              {renderRowActions("document", d.id, d.original_filename)}
            </Card>
          ))}
        </div>
      )}

      <ConfirmDialog open={Boolean(confirmForever)} onOpenChange={(o) => !o && setConfirmForever(null)} title="Permanently delete from Non-Motor?" message={confirmForever ? `"${confirmForever.label}" and its PDF storage object will be purged permanently.` : undefined} confirmLabel="Delete Forever" loading={busy} onConfirm={() => void deleteForever()} />
      <ConfirmDialog open={confirmEmpty} onOpenChange={setConfirmEmpty} title="Empty Non-Motor Trash?" message="All soft-deleted Non-Motor deals and PDFs will be permanently purged." confirmLabel="Empty Trash" loading={busy} onConfirm={() => void emptyTrash()} />
    </section>
  );
}
