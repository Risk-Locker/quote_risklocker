"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, WarningCircle, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { BulkUploadDropzone } from "./BulkUploadDropzone";
import { IntakeBatchProgress } from "./IntakeBatchProgress";
import { IntakeItemEditModal } from "./IntakeItemEditModal";
import { IntakePdfPreviewModal } from "./IntakePdfPreviewModal";
import { IntakeVerificationTable } from "./IntakeVerificationTable";
import type { IntakeBatchRecord, IntakeItemEditPayload, IntakeItemRecord } from "./types";

const UPLOAD_CHUNK_SIZE = 5;

export function NonMotorIntakeShell() {
  const { toast } = useToast();
  const [batches, setBatches] = useState<IntakeBatchRecord[]>([]);
  const [activeBatch, setActiveBatch] = useState<IntakeBatchRecord | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadDone, setUploadDone] = useState(0);
  const [uploadTotal, setUploadTotal] = useState(0);
  const [busyAction, setBusyAction] = useState(false);
  const [confirmingAll, setConfirmingAll] = useState(false);
  const [resolvingItemId, setResolvingItemId] = useState<string | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [previewItem, setPreviewItem] = useState<IntakeItemRecord | null>(null);
  const [editingItem, setEditingItem] = useState<IntakeItemRecord | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const loadBatches = useCallback(async (selectId?: string) => {
    try {
      const res = await api<{ batches: IntakeBatchRecord[] }>("/non-motor/intake/batches");
      const list = res.batches || [];
      setBatches(list);
      const targetId = selectId || (list.length > 0 ? list[0].id : null);
      if (targetId) {
        const detail = await api<IntakeBatchRecord>(`/non-motor/intake/batches/${encodeURIComponent(targetId)}`);
        setActiveBatch(detail);
      } else {
        setActiveBatch(null);
      }
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not load uploaded policies.");
    }
  }, []);

  const refreshActiveBatch = useCallback(async (batchId: string) => {
    try {
      const detail = await api<IntakeBatchRecord>(`/non-motor/intake/batches/${encodeURIComponent(batchId)}`);
      setActiveBatch(detail);
      setBatches((prev) => prev.map((b) => (b.id === detail.id ? { ...b, ...detail } : b)));
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not refresh upload status.");
    }
  }, []);

  useEffect(() => {
    void loadBatches();
  }, [loadBatches]);

  useEffect(() => {
    if (!activeBatch || activeBatch.status !== "processing") return;
    const t = setInterval(() => {
      void refreshActiveBatch(activeBatch.id);
    }, 2500);
    return () => clearInterval(t);
  }, [activeBatch, refreshActiveBatch]);

  async function handleUploadBatch(files: File[], label: string, archiveFastMode: boolean) {
    setUploading(true);
    setUploadDone(0);
    setUploadTotal(files.length);
    setErrorBanner(null);
    try {
      const created = await api<IntakeBatchRecord>("/non-motor/intake/batches", {
        method: "POST",
        body: JSON.stringify({ label, archive_fast_mode: archiveFastMode }),
      });
      setActiveBatch(created);

      for (let i = 0; i < files.length; i += UPLOAD_CHUNK_SIZE) {
        const chunk = files.slice(i, i + UPLOAD_CHUNK_SIZE);
        const form = new FormData();
        for (const f of chunk) form.append("files", f);
        const chunkRes = await api<{ batch: IntakeBatchRecord }>(
          `/non-motor/intake/batches/${encodeURIComponent(created.id)}/files`,
          { method: "POST", body: form },
        );
        setActiveBatch(chunkRes.batch);
        setUploadDone(Math.min(files.length, i + chunk.length));
      }

      const started = await api<IntakeBatchRecord>(
        `/non-motor/intake/batches/${encodeURIComponent(created.id)}/start`,
        { method: "POST" },
      );
      setActiveBatch(started);
      await loadBatches(started.id);
      toast(`Uploaded ${files.length} PDF(s) — reading details for your confirmation.`, "success");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Upload failed.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setUploading(false);
    }
  }

  async function handleStartBatch() {
    if (!activeBatch) return;
    setBusyAction(true);
    try {
      const started = await api<IntakeBatchRecord>(
        `/non-motor/intake/batches/${encodeURIComponent(activeBatch.id)}/start`,
        { method: "POST" },
      );
      setActiveBatch(started);
      toast("Reading PDFs started.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not start reading PDFs.", "error");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleCancelBatch() {
    if (!activeBatch) return;
    setBusyAction(true);
    try {
      const cancelled = await api<IntakeBatchRecord>(
        `/non-motor/intake/batches/${encodeURIComponent(activeBatch.id)}/cancel`,
        { method: "POST" },
      );
      setActiveBatch(cancelled);
      toast("Upload reading stopped.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not stop reading.", "error");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleDeleteBatch() {
    if (!activeBatch) return;
    setBusyAction(true);
    try {
      await api(`/non-motor/intake/batches/${encodeURIComponent(activeBatch.id)}`, { method: "DELETE" });
      toast("Removed upload batch.", "success");
      await loadBatches();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not remove this upload.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleResolveItem(
    itemId: string,
    action: "confirm_link" | "create_new" | "file_in_archive" | "switch_slot" | "skip",
    targetSlot?: string,
  ) {
    setResolvingItemId(itemId);
    try {
      const updated = await api<IntakeBatchRecord>(
        `/non-motor/intake/items/${encodeURIComponent(itemId)}/resolve`,
        {
          method: "POST",
          body: JSON.stringify({ action, target_slot: targetSlot ?? null }),
        },
      );
      setActiveBatch(updated);
      setBatches((prev) => prev.map((b) => (b.id === updated.id ? { ...b, ...updated } : b)));
      toast(
        action === "file_in_archive" ? "Confirmed and added to Archive." : "Confirmed and added to Ledger.",
        "success",
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not update this file.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setResolvingItemId(null);
    }
  }

  async function handleConfirmAll(itemIds?: string[], triggerExtract = false) {
    if (!activeBatch) return;
    setConfirmingAll(true);
    setErrorBanner(null);
    try {
      const res = await api<{ batch: IntakeBatchRecord; confirmed_count: number }>(
        `/non-motor/intake/batches/${encodeURIComponent(activeBatch.id)}/confirm-all`,
        {
          method: "POST",
          body: JSON.stringify({ item_ids: itemIds ?? null, trigger_extract: triggerExtract }),
        },
      );
      setActiveBatch(res.batch);
      setBatches((prev) => prev.map((b) => (b.id === res.batch.id ? { ...b, ...res.batch } : b)));
      toast(
        triggerExtract
          ? `Confirmed ${res.confirmed_count} file(s) and started AI reading in background.`
          : `Confirmed ${res.confirmed_count} file(s) into your Ledger.`,
        "success",
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not confirm files.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setConfirmingAll(false);
    }
  }

  async function handleSaveItemEdit(itemId: string, payload: IntakeItemEditPayload) {
    setSavingEdit(true);
    try {
      const updated = await api<IntakeBatchRecord>(
        `/non-motor/intake/items/${encodeURIComponent(itemId)}`,
        {
          method: "PATCH",
          body: JSON.stringify(payload),
        },
      );
      setActiveBatch(updated);
      setBatches((prev) => prev.map((b) => (b.id === updated.id ? { ...b, ...updated } : b)));
      setEditingItem(null);
      toast("Saved policy details & tenure.", "success");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not save changes.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleDeleteItem(itemId: string) {
    setResolvingItemId(itemId);
    try {
      const updated = await api<IntakeBatchRecord>(
        `/non-motor/intake/items/${encodeURIComponent(itemId)}`,
        { method: "DELETE" },
      );
      setActiveBatch(updated);
      setBatches((prev) => prev.map((b) => (b.id === updated.id ? { ...b, ...updated } : b)));
      if (previewItem?.id === itemId) setPreviewItem(null);
      if (editingItem?.id === itemId) setEditingItem(null);
      toast("Removed uploaded file.", "success");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not remove this file.";
      setErrorBanner(msg);
      toast(msg, "error");
    } finally {
      setResolvingItemId(null);
    }
  }

  return (
    <section className="w-full max-w-full min-w-0 space-y-4 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-[22px] font-bold tracking-tight text-[#111318] font-[var(--font-manrope)]">
            Upload Policies &amp; Confirm Ledger
          </h1>
          <p className="text-[12.5px] text-[#64748b]">
            Upload 1 policy or a whole folder of PDFs. Review the client, insurer, tenure, and destination below — nothing enters your Ledger until you confirm.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link href={"/non-motor/clients" as Route}>
            <Button type="button" variant="secondary" size="sm">View Clients</Button>
          </Link>
          <Link href={"/non-motor" as Route}>
            <Button type="button" variant="secondary" size="sm" icon={<ArrowLeft size={13} weight="bold" />}>
              Back to Ledger
            </Button>
          </Link>
        </div>
      </div>

      {errorBanner && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[#ed1c24]/40 bg-[var(--rl-red-light)] px-3.5 py-2 text-[12px] text-[#ed1c24]"
        >
          <div className="flex items-center gap-2 font-semibold">
            <WarningCircle size={15} weight="fill" />
            <span>{errorBanner}</span>
          </div>
          <button type="button" onClick={() => setErrorBanner(null)} aria-label="Dismiss error" className="cursor-pointer">
            <X size={13} weight="bold" />
          </button>
        </div>
      )}

      <BulkUploadDropzone
        uploading={uploading}
        uploadDone={uploadDone}
        uploadTotal={uploadTotal}
        onUploadBatch={handleUploadBatch}
      />

      <IntakeBatchProgress
        batches={batches}
        activeBatch={activeBatch}
        busyAction={busyAction}
        onSelectBatch={(id) => void refreshActiveBatch(id)}
        onStartBatch={() => void handleStartBatch()}
        onCancelBatch={() => void handleCancelBatch()}
        onDeleteBatch={() => void handleDeleteBatch()}
        onRefresh={() => activeBatch && void refreshActiveBatch(activeBatch.id)}
      />

      {activeBatch && (
        <IntakeVerificationTable
          items={activeBatch.items || []}
          resolvingItemId={resolvingItemId}
          confirmingAll={confirmingAll}
          onResolveItem={handleResolveItem}
          onConfirmAll={handleConfirmAll}
          onPreviewPdf={setPreviewItem}
          onEditItem={setEditingItem}
          onDeleteItem={handleDeleteItem}
        />
      )}

      <IntakePdfPreviewModal item={previewItem} onClose={() => setPreviewItem(null)} />
      <IntakeItemEditModal
        item={editingItem}
        saving={savingEdit}
        onClose={() => setEditingItem(null)}
        onSave={handleSaveItemEdit}
      />
    </section>
  );
}
