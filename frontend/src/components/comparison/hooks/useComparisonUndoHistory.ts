"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

export type UndoableComparisonCommand = {
  id: string;
  label: string;
  undo: () => Promise<void>;
  redo: () => Promise<void>;
};

export interface UseComparisonUndoHistoryOptions {
  tenureId: string;
  canEdit: boolean;
  onAfterReplay: () => Promise<void>;
  triggerStatus: (type: "success" | "error", title: string, message: string) => void;
}

export function useComparisonUndoHistory({
  tenureId,
  canEdit,
  onAfterReplay,
  triggerStatus,
}: UseComparisonUndoHistoryOptions) {
  const [undoStack, setUndoStack] = useState<UndoableComparisonCommand[]>([]);
  const [redoStack, setRedoStack] = useState<UndoableComparisonCommand[]>([]);
  const [replaying, setReplaying] = useState(false);

  // Reset stacks whenever switching tenures
  useEffect(() => {
    setUndoStack([]);
    setRedoStack([]);
  }, [tenureId]);

  const pushCommand = useCallback(
    (cmd: Omit<UndoableComparisonCommand, "id">) => {
      if (!canEdit) return;
      const entry: UndoableComparisonCommand = {
        ...cmd,
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      };
      setUndoStack((prev) => [...prev.slice(-29), entry]);
      setRedoStack([]);
    },
    [canEdit]
  );

  const undo = useCallback(async () => {
    if (!canEdit || replaying || undoStack.length === 0) return;
    const cmd = undoStack[undoStack.length - 1];
    setReplaying(true);
    try {
      await cmd.undo();
      setUndoStack((prev) => prev.slice(0, -1));
      setRedoStack((prev) => [...prev, cmd]);
      await onAfterReplay();
      triggerStatus("success", "Undone", `Reverted: ${cmd.label}`);
    } catch (err: any) {
      triggerStatus("error", "Undo Failed", err?.message || String(err));
    } finally {
      setReplaying(false);
    }
  }, [canEdit, replaying, undoStack, onAfterReplay, triggerStatus]);

  const redo = useCallback(async () => {
    if (!canEdit || replaying || redoStack.length === 0) return;
    const cmd = redoStack[redoStack.length - 1];
    setReplaying(true);
    try {
      await cmd.redo();
      setRedoStack((prev) => prev.slice(0, -1));
      setUndoStack((prev) => [...prev, cmd]);
      await onAfterReplay();
      triggerStatus("success", "Redone", `Re-applied: ${cmd.label}`);
    } catch (err: any) {
      triggerStatus("error", "Redo Failed", err?.message || String(err));
    } finally {
      setReplaying(false);
    }
  }, [canEdit, replaying, redoStack, onAfterReplay, triggerStatus]);

  const resetSession = useCallback(async () => {
    if (!canEdit || replaying || undoStack.length === 0) return;
    setReplaying(true);
    try {
      const reversed = [...undoStack].reverse();
      for (const cmd of reversed) {
        await cmd.undo();
      }
      setUndoStack([]);
      setRedoStack([]);
      await onAfterReplay();
      triggerStatus("success", "Session Reset", `Reverted ${reversed.length} edit(s) back to session start.`);
    } catch (err: any) {
      triggerStatus("error", "Reset Failed", err?.message || String(err));
    } finally {
      setReplaying(false);
    }
  }, [canEdit, replaying, undoStack, onAfterReplay, triggerStatus]);

  const clearHistory = useCallback(() => {
    setUndoStack([]);
    setRedoStack([]);
  }, []);

  return {
    canUndo: canEdit && undoStack.length > 0 && !replaying,
    canRedo: canEdit && redoStack.length > 0 && !replaying,
    undoCount: undoStack.length,
    redoCount: redoStack.length,
    lastActionLabel: undoStack[undoStack.length - 1]?.label ?? null,
    replaying,
    pushCommand,
    undo,
    redo,
    resetSession,
    clearHistory,
  };
}

/** Build a clean snapshot patch of editable entry fields before mutating an entry. */
export function buildEntryInversePatch(
  entry: Record<string, any>,
  nextPatch: Record<string, any>
): Record<string, any> {
  const inverse: Record<string, any> = {};
  for (const key of Object.keys(nextPatch)) {
    if (key === "expected_version" || key === "clear_override_field" || key === "confirm_review_fields") {
      continue;
    }
    if (key === "selected_bundle" || key === "clear_selected_bundle") {
      if (entry.selected_bundle) {
        inverse.selected_bundle = entry.selected_bundle;
      } else {
        inverse.clear_selected_bundle = true;
      }
      continue;
    }
    if (key === "extra_addons" && typeof nextPatch.extra_addons === "object") {
      const prevMap = entry.extra_addons || {};
      const invMap: Record<string, string> = {};
      for (const k of Object.keys(nextPatch.extra_addons)) {
        invMap[k] = prevMap[k] || "No";
      }
      inverse.extra_addons = invMap;
    } else if (key === "betterment_mode") {
      const dispLow = String(entry.betterment_display || "").trim().toLowerCase();
      inverse.betterment_mode = entry.betterment_is_auto
        ? "auto"
        : entry.waiver_betterment
          ? "waived"
          : dispLow === "not applicable" || dispLow === "n/a"
            ? "not_applicable"
            : "no";
      if (!entry.betterment_is_auto) {
        inverse.waiver_betterment = Boolean(entry.waiver_betterment);
        inverse.betterment_rate = null;
      }
    } else {
      inverse[key] = entry[key] ?? null;
    }
  }
  return inverse;
}

/** Build a clean inverse patch for a Cover Note / Timeline Policy edit. */
export function buildCovernoteInversePatch(
  cn: Record<string, any>,
  nextPatch: Record<string, any>
): Record<string, any> {
  const inverse: Record<string, any> = {};
  for (const key of Object.keys(nextPatch)) {
    if (key === "is_net_total_payable") continue;
    if (key === "selected_bundle" || key === "clear_selected_bundle") {
      if (cn.selected_bundle) {
        inverse.selected_bundle = cn.selected_bundle;
      } else {
        inverse.clear_selected_bundle = true;
      }
      continue;
    }
    if (key === "extra_addons" && typeof nextPatch.extra_addons === "object") {
      const prevMap = cn.extra_addons || {};
      const invMap: Record<string, string> = {};
      for (const k of Object.keys(nextPatch.extra_addons)) {
        invMap[k] = prevMap[k] || "No";
      }
      inverse.extra_addons = invMap;
    } else if (key === "included_perils") {
      inverse.included_perils = Array.isArray(cn.canonical_perils) ? [...cn.canonical_perils] : [];
    } else if (key === "betterment_mode") {
      const dispLow = String(cn.betterment_display || "").trim().toLowerCase();
      inverse.betterment_mode = cn.betterment_is_auto
        ? "auto"
        : cn.waiver_betterment
          ? "waived"
          : dispLow === "not applicable" || dispLow === "n/a"
            ? "not_applicable"
            : "no";
      if (!cn.betterment_is_auto) {
        inverse.waiver_betterment = Boolean(cn.waiver_betterment);
        inverse.betterment_rate = null;
      }
    } else if (key === "windscreen_sum_insured") {
      inverse[key] = cn.windscreen_sum_insured ?? 0;
    } else if (key === "special_perils" || key === "llp" || key === "llop" || key === "llp_llop") {
      inverse[key] = cn[key] || "Not Included";
    } else {
      inverse[key] = cn[key] ?? null;
    }
  }
  return inverse;
}

export async function replayCovernotePatch(targetTenureId: string, patch: Record<string, any>) {
  await api(`/comparison/${targetTenureId}/covernote`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}
