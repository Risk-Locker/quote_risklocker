"use client";

import { useState } from "react";
import { api } from "@/lib/api";

interface UseNcdHistoryOptions {
  tenureId?: string;
  roadTax?: number;
  runnerFee?: number;
  windscreenTarget?: number | null;
  initialCurrentNcd?: number | null;
  initialNextNcd?: number | null;
  onSuccess: () => Promise<void> | void;
  triggerStatus: (type: "success" | "error", title: string, message: string) => void;
}

export function useNcdHistory({
  tenureId,
  roadTax,
  runnerFee,
  windscreenTarget,
  initialCurrentNcd,
  initialNextNcd,
  onSuccess,
  triggerStatus,
}: UseNcdHistoryOptions) {
  const [showNcdModal, setShowNcdModal] = useState(false);
  const [editCurrentNcd, setEditCurrentNcd] = useState<string>("");
  const [editNextNcd, setEditNextNcd] = useState<string>("");
  const [pastingPolicyText, setPastingPolicyText] = useState("");
  const [savingNcd, setSavingNcd] = useState(false);

  const handleOpenNcdModal = () => {
    setEditCurrentNcd(initialCurrentNcd != null ? String(initialCurrentNcd) : "");
    setEditNextNcd(initialNextNcd != null ? String(initialNextNcd) : "");
    setPastingPolicyText("");
    setShowNcdModal(true);
  };

  const handleSaveNcd = async () => {
    if (!tenureId) return;
    try {
      setSavingNcd(true);
      const nextVal = editNextNcd.trim() !== "" ? parseFloat(editNextNcd) : null;
      if (nextVal !== null && (Number.isNaN(nextVal) || nextVal < 0 || nextVal > 100)) {
        triggerStatus("error", "Invalid NCD", "NCD percentage must be between 0% and 100%.");
        return;
      }

      await api(`/comparison/${tenureId}/fixed-costs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          road_tax: roadTax ?? 0,
          runner_fee: runnerFee ?? 0,
          windscreen_target: windscreenTarget ?? null,
          ncd_percentage: nextVal,
        }),
      });

      triggerStatus(
        "success",
        "NCD Entitlement Updated",
        "This policy year's NCD was updated without altering other years."
      );
      setShowNcdModal(false);
      await onSuccess();
    } catch (err: any) {
      triggerStatus("error", "Failed to Save NCD", err.message || String(err));
    } finally {
      setSavingNcd(false);
    }
  };

  const handleResetNcdToPdf = async () => {
    if (!tenureId) return;
    try {
      setSavingNcd(true);
      await api(`/comparison/${tenureId}/fixed-costs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          road_tax: roadTax ?? 0,
          runner_fee: runnerFee ?? 0,
          windscreen_target: windscreenTarget ?? null,
          reset_ncd_to_pdf: true,
        }),
      });
      triggerStatus(
        "success",
        "NCD Reset to PDF",
        "Restored this policy year's NCD from its uploaded PDF."
      );
      setShowNcdModal(false);
      await onSuccess();
    } catch (err: any) {
      triggerStatus("error", "Failed to Reset NCD", err.message || String(err));
    } finally {
      setSavingNcd(false);
    }
  };

  return {
    showNcdModal,
    setShowNcdModal,
    editCurrentNcd,
    setEditCurrentNcd,
    editNextNcd,
    setEditNextNcd,
    pastingPolicyText,
    setPastingPolicyText,
    savingNcd,
    handleOpenNcdModal,
    handleSaveNcd,
    handleResetNcdToPdf,
  };
}
