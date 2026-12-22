"use client";

import type { Route } from "next";
import { useRouter } from "next/navigation";
import { useState, type Dispatch, type SetStateAction } from "react";
import { api } from "@/lib/api";
import { pingNonMotorActivity } from "../activity/NonMotorActivityTray";
import { formatStageVerifyToast } from "./pair-summary-utils";
import { SLOT_META, SLOT_ORDER, type NonMotorSessionDetail, type NonMotorSlotKey, type NonMotorWorkflowStage } from "../types";

export function useNonMotorWorkspaceMutations({
  session,
  activeSession,
  sampleMode,
  setSession,
  setInspectedSlot,
  setInspectedPage,
  openReviewPane,
  toast,
}: {
  session: NonMotorSessionDetail | null;
  activeSession: NonMotorSessionDetail | null;
  sampleMode: boolean;
  setSession: Dispatch<SetStateAction<NonMotorSessionDetail | null>>;
  setInspectedSlot: Dispatch<SetStateAction<NonMotorSlotKey>>;
  setInspectedPage: Dispatch<SetStateAction<number>>;
  openReviewPane: () => void;
  toast: (msg: string, type?: "success" | "error" | "info") => void;
}) {
  const router = useRouter();
  const [uploadingSlot, setUploadingSlot] = useState<NonMotorSlotKey | null>(null);
  const [smartUploading, setSmartUploading] = useState(false);
  const [swappingSlot, setSwappingSlot] = useState<NonMotorSlotKey | null>(null);
  const [extractingSlot, setExtractingSlot] = useState<NonMotorSlotKey | null>(null);
  const [extractingAll, setExtractingAll] = useState(false);
  const [cancellingSlot, setCancellingSlot] = useState<NonMotorSlotKey | null>(null);
  const [cancellingAll, setCancellingAll] = useState(false);
  const [removingSlot, setRemovingSlot] = useState<NonMotorSlotKey | null>(null);
  const [runningCompare, setRunningCompare] = useState(false);
  const [verifyingStage, setVerifyingStage] = useState(false);
  const [deletingSession, setDeletingSession] = useState(false);
  const [mutatingOverride, setMutatingOverride] = useState(false);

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

  async function handleSmartUploadFiles(files: File[]) {
    if (!session || sampleMode || files.length === 0) return;
    if (files.length > 3) {
      toast("Upload up to 3 PDFs at a time (Existing, Quote, and Renewal).", "error");
      return;
    }
    setSmartUploading(true);
    try {
      const form = new FormData();
      for (const f of files) form.append("files", f);
      const res = await api<{
        session: NonMotorSessionDetail;
        placements: Array<{ filename: string; slot: NonMotorSlotKey; slot_label: string; reason: string }>;
      }>(`/non-motor/sessions/${encodeURIComponent(session.id)}/documents/smart-upload`, {
        method: "POST",
        body: form,
      });
      setSession(res.session);
      const firstPlaced = res.placements?.[0]?.slot;
      if (firstPlaced) {
        setInspectedSlot(firstPlaced);
        setInspectedPage(1);
      }
      toast(
        res.placements.length === 1
          ? `Placed in ${res.placements[0].slot_label}. Check box, then click Extract with AI.`
          : `Sorted ${res.placements.length} PDFs into boxes. Check placement, then click Extract with AI.`,
        "success",
      );
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not upload PDFs.", "error");
    } finally {
      setSmartUploading(false);
    }
  }

  async function handleSwapSlot(fromSlot: NonMotorSlotKey, toSlot: NonMotorSlotKey) {
    if (!session || sampleMode || fromSlot === toSlot) return;
    setSwappingSlot(fromSlot);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/documents/swap`,
        { method: "POST", body: JSON.stringify({ from_slot: fromSlot, to_slot: toSlot }) },
      );
      setSession(updated);
      toast(`Moved to ${SLOT_META[toSlot].label}.`, "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not move PDF to that box.", "error");
    } finally {
      setSwappingSlot(null);
    }
  }

  async function handleTriggerExtract(slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) {
    if (!session || sampleMode) return;
    setExtractingSlot(slot);
    try {
      const qs = options?.skipTriage ? "?skip_triage=true" : "";
      const updated = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(session.id)}/documents/${slot}/extract${qs}`, { method: "POST" });
      setSession(updated);
      pingNonMotorActivity();
      toast(options?.skipTriage ? `Deep reading all pages of ${SLOT_META[slot].label} in background…` : `Reading ${SLOT_META[slot].label} in the background…`, "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not start reading PDF.", "error");
    } finally {
      setExtractingSlot(null);
    }
  }

  async function handleTriggerExtractAll(options?: { skipTriage?: boolean; onlyUnextracted?: boolean }) {
    if (!session || sampleMode) return;
    setExtractingAll(true);
    try {
      const params = new URLSearchParams();
      if (options?.skipTriage) params.set("skip_triage", "true");
      if (options?.onlyUnextracted) params.set("only_unextracted", "true");
      const qs = params.toString() ? `?${params.toString()}` : "";
      const updated = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(session.id)}/extract-all${qs}`, { method: "POST" });
      setSession(updated);
      pingNonMotorActivity();
      toast(
        options?.onlyUnextracted
          ? "Reading PDFs in the background — track progress anytime in the bottom-right corner."
          : options?.skipTriage
            ? "Deep reading all pages across PDFs in the background…"
            : "Re-detecting all uploaded PDFs in the background…",
        "info",
      );
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not start AI reading.", "error");
    } finally {
      setExtractingAll(false);
    }
  }

  async function handleCancelExtract(slot: NonMotorSlotKey) {
    if (!session || sampleMode) return;
    setCancellingSlot(slot);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/documents/${slot}/cancel`,
        { method: "POST" },
      );
      setSession(updated);
      pingNonMotorActivity();
      toast(`Cancelled reading ${SLOT_META[slot].label}.`, "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not cancel PDF reading.", "error");
    } finally {
      setCancellingSlot(null);
    }
  }

  async function handleCancelAllInSession() {
    if (!session || sampleMode) return;
    setCancellingAll(true);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/cancel-all`,
        { method: "POST" },
      );
      setSession(updated);
      pingNonMotorActivity();
      toast("Stopped active background readings for this policy.", "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not cancel background readings.", "error");
    } finally {
      setCancellingAll(false);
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
      const nextAvail = SLOT_ORDER.find((s) => updated.documents[s] !== null);
      if (nextAvail) setInspectedSlot((prev) => (prev === slot ? nextAvail : prev));
      toast(`${SLOT_META[slot].label} PDF moved to Trash.`, "success");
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
      pingNonMotorActivity();
      openReviewPane();
      toast("Running AI Review…", "info");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to start AI Review.", "error");
    } finally {
      setRunningCompare(false);
    }
  }

  async function handleVerifyStage(stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) {
    if (!session || sampleMode) return;
    setVerifyingStage(true);
    try {
      const updated = await api<NonMotorSessionDetail>(`/non-motor/sessions/${encodeURIComponent(session.id)}/verify-stage`, {
        method: "POST",
        body: JSON.stringify({ stage, auto_chain_next_renewal: options?.autoChainNextRenewal ?? true }),
      });
      setSession(updated);
      toast(formatStageVerifyToast(stage, Boolean(updated.next_session_id)), "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to update verification stage.", "error");
    } finally {
      setVerifyingStage(false);
    }
  }

  async function handleDeleteCurrentSession() {
    if (!session || sampleMode) return;
    setDeletingSession(true);
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(session.id)}`, { method: "DELETE" });
      toast("Deal moved to Non-Motor Trash.", "success");
      router.push("/non-motor" as Route);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to move deal to Trash.", "error");
    } finally {
      setDeletingSession(false);
    }
  }

  async function handleChainNextRenewal() {
    if (!session || sampleMode) return;
    try {
      const nextSess = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/chain-next-renewal`,
        { method: "POST" },
      );
      toast("Created next renewal session.", "success");
      router.push(`/non-motor/sessions/${nextSess.id}` as Route);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to chain next renewal.", "error");
    }
  }

  async function handleResolveWarning(
    warningId: string,
    action: "dismiss" | "keep_separate_ref" | "resolve",
    overridePolicyNo?: string,
  ) {
    if (!session || sampleMode) return;
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/warnings/${encodeURIComponent(warningId)}/resolve`,
        { method: "POST", body: JSON.stringify({ action, override_policy_no: overridePolicyNo || null }) },
      );
      setSession(updated);
      toast("Verification warning updated.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not resolve warning.", "error");
    }
  }

  async function handleCopyQuoteInputSheet() {
    const txt = activeSession?.comparison_summary?.quote_input_sheet;
    if (!txt) {
      toast("Extract Existing Policy first to generate the Quote Input Sheet.", "info");
      return;
    }
    try {
      await navigator.clipboard.writeText(txt);
      toast("Quote Input Sheet copied to clipboard.", "success");
    } catch {
      toast("Could not copy Quote Input Sheet.", "error");
    }
  }

  async function handlePatchRowOverride(payload: {
    row_key: string;
    hidden?: boolean;
    kept?: boolean;
    fixed_values?: Partial<Record<NonMotorSlotKey, string | null>>;
    note?: string | null;
    clear?: boolean;
    save_as_studio_hint?: boolean;
    hint_instruction?: string | null;
    auto_learn?: boolean;
  }): Promise<boolean> {
    if (!session || sampleMode) return false;
    setMutatingOverride(true);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/row-overrides`,
        { method: "PATCH", body: JSON.stringify(payload) },
      );
      setSession(updated);
      const hasFix = Boolean(payload.fixed_values && Object.values(payload.fixed_values).some((v) => v && String(v).trim()));
      const msg = payload.clear
        ? "Override reset."
        : hasFix && payload.auto_learn !== false
          ? "Fix saved & remembered for future similar PDFs."
          : payload.kept && payload.auto_learn !== false
            ? "Kept & remembered as equivalent wording."
            : payload.save_as_studio_hint
              ? "Override saved & hint sent to Studio."
              : "Row updated.";
      toast(msg, "success");
      return true;
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not update row.", "error");
      return false;
    } finally {
      setMutatingOverride(false);
    }
  }

  async function handleSaveDiscoveredClass(className?: string): Promise<boolean> {
    if (!session || sampleMode) return false;
    setMutatingOverride(true);
    try {
      const res = await api<{ created_class?: { name?: string }; session: NonMotorSessionDetail }>(
        `/non-motor/studio/classes/from-session/${encodeURIComponent(session.id)}`,
        { method: "POST", body: JSON.stringify({ class_name: className || null }) },
      );
      setSession(res.session);
      toast(`Saved "${res.created_class?.name || className || "New Class"}" to Non-Motor Studio.`, "success");
      return true;
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not save class to Studio.", "error");
      return false;
    } finally {
      setMutatingOverride(false);
    }
  }

  async function handleUpdateSessionClasses(classIds: string[]): Promise<boolean> {
    if (!session || sampleMode) return false;
    setMutatingOverride(true);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/classes`,
        { method: "PATCH", body: JSON.stringify({ class_ids: classIds }) },
      );
      setSession(updated);
      toast("Insurance class blueprint updated.", "success");
      return true;
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not update class template.", "error");
      return false;
    } finally {
      setMutatingOverride(false);
    }
  }

  async function handleToggleLock(locked: boolean): Promise<boolean> {
    if (!session || sampleMode) return false;
    setMutatingOverride(true);
    try {
      const updated = await api<NonMotorSessionDetail>(
        `/non-motor/sessions/${encodeURIComponent(session.id)}/lock`,
        { method: "POST", body: JSON.stringify({ locked }) },
      );
      setSession(updated);
      toast(locked ? "Comparison locked as final version." : "Comparison unlocked for editing.", "success");
      return true;
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not update lock state.", "error");
      return false;
    } finally {
      setMutatingOverride(false);
    }
  }

  return {
    uploadingSlot, smartUploading, swappingSlot, extractingSlot, extractingAll, cancellingSlot, cancellingAll, removingSlot, runningCompare, verifyingStage, deletingSession, mutatingOverride,
    handleUploadFile, handleSmartUploadFiles, handleSwapSlot, handleTriggerExtract, handleTriggerExtractAll, handleCancelExtract, handleCancelAllInSession, handleRemoveDocument, handleRunCompare,
    handleVerifyStage, handleChainNextRenewal, handleResolveWarning, handleDeleteCurrentSession, handleCopyQuoteInputSheet,
    handlePatchRowOverride, handleUpdateSessionClasses, handleToggleLock, handleSaveDiscoveredClass,
  };
}
