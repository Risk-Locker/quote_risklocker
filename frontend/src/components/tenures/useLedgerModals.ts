"use client";

import { useState, useEffect } from "react";
import { api } from "@/lib/api";
import { addOnePolicyYear } from "@/lib/date-format";
import type { OwnershipTypeValue } from "@/lib/vehicle-classification";
import { useToast } from "@/components/ui/toast";
import type { PendingRecommendedSiEdit, TenureRow } from "./types";
import type { useLedgerState } from "./useLedgerState";

function todayLocalYyyyMmDd(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function useLedgerModals(state: ReturnType<typeof useLedgerState>) {
  const { toast } = useToast();
  // Drawer & Edit Modal State
  const [activeDrawerTenureId, setActiveDrawerTenureId] = useState<string | null>(null);
  const [editingTenure, setEditingTenure] = useState<TenureRow | null>(null);

  // Miss Outcome Modal State
  const [missModalTenure, setMissModalTenure] = useState<TenureRow | null>(null);
  const [keepClientChoice, setKeepClientChoice] = useState<"keep" | "discard">("keep");
  const [createNextYearDeal, setCreateNextYearDeal] = useState<boolean>(true);
  const [externalInsurer, setExternalInsurer] = useState<string>("");
  const [missReason, setMissReason] = useState<string>("");
  const [savingMissOutcome, setSavingMissOutcome] = useState<boolean>(false);

  // Issue Policy Confirmation Modal State
  const [issuePolicyModalTenure, setIssuePolicyModalTenure] = useState<TenureRow | null>(null);
  const [selectedWinnerQuote, setSelectedWinnerQuote] = useState<string>("");
  const [policyStartDate, setPolicyStartDate] = useState<string>("");
  const [savingIssuePolicy, setSavingIssuePolicy] = useState<boolean>(false);

  // Hit Confirmation Modal State
  const [hitConfirmTenure, setHitConfirmTenure] = useState<TenureRow | null>(null);
  const [hitConfirmedStartDate, setHitConfirmedStartDate] = useState<string>("");
  const [hitConfirmedEndDate, setHitConfirmedEndDate] = useState<string>("");
  const [hitConfirmedInsurer, setHitConfirmedInsurer] = useState<string>("");
  const [savingHitConfirm, setSavingHitConfirm] = useState<boolean>(false);

  // Cover Note Upload Modal State
  const [covernoteUploadTenure, setCovernoteUploadTenure] = useState<TenureRow | null>(null);
  const [uploadingCovernote, setUploadingCovernote] = useState(false);

  // Revert Hit Modal State
  const [revertHitModalTenure, setRevertHitModalTenure] = useState<TenureRow | null>(null);
  const [revertingHit, setRevertingHit] = useState(false);
  const [revertHitError, setRevertHitError] = useState<string | null>(null);

  // Recommended Sum Insured Confirmation Modal State
  const [pendingRecommendedSiEdit, setPendingRecommendedSiEdit] =
    useState<PendingRecommendedSiEdit | null>(null);
  const [savingRecommendedSi, setSavingRecommendedSi] = useState(false);
  const [recommendedSiError, setRecommendedSiError] = useState<string | null>(null);

  const handleRequestSaveRecommendedSi = (edit: PendingRecommendedSiEdit) => {
    setRecommendedSiError(null);
    setPendingRecommendedSiEdit(edit);
  };

  const handleCloseRecommendedSiModal = () => {
    if (savingRecommendedSi) return;
    setPendingRecommendedSiEdit(null);
    setRecommendedSiError(null);
  };

  const handleConfirmRecommendedSiEdit = async () => {
    if (!pendingRecommendedSiEdit) return;
    const { tenure, isCommercial, companyId, newAmountNormalized } = pendingRecommendedSiEdit;
    setSavingRecommendedSi(true);
    setRecommendedSiError(null);
    try {
      if (isCommercial) {
        await state.patchRecommendedSumInsured(tenure.id, {
          single_amount: newAmountNormalized,
        });
      } else if (companyId) {
        await state.patchRecommendedSumInsured(tenure.id, {
          company_id: companyId,
          amount: newAmountNormalized,
        });
      }
      setPendingRecommendedSiEdit(null);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setRecommendedSiError(msg || "Failed to save Recommended Sum Insured.");
      toast("Failed to save Recommended Sum Insured: " + msg, "error");
    } finally {
      setSavingRecommendedSi(false);
    }
  };

  // Chassis-Anchored Plate Amendment Modal State
  const [amendPlateModalOpen, setAmendPlateModalOpen] = useState(false);
  const [amendPlateTarget, setAmendPlateTarget] = useState<{
    chassisNo?: string | null;
    tenureId?: string | null;
    trackedVehicleId?: string | null;
    currentPlate?: string | null;
  } | null>(null);

  const openAmendPlateModal = (target?: {
    chassisNo?: string | null;
    tenureId?: string | null;
    trackedVehicleId?: string | null;
    currentPlate?: string | null;
  }) => {
    setAmendPlateTarget(target ?? null);
    setAmendPlateModalOpen(true);
  };

  const closeAmendPlateModal = () => {
    setAmendPlateModalOpen(false);
    setAmendPlateTarget(null);
  };

  // Add Custom Vehicle Modal State
  const [addVehicleModalOpen, setAddVehicleModalOpen] = useState(false);
  const [newVehPlate, setNewVehPlate] = useState("");
  const [newVehChassis, setNewVehChassis] = useState("");
  const [newVehCustomerName, setNewVehCustomerName] = useState("");
  const [newVehIcNo, setNewVehIcNo] = useState("");
  const [newVehBrand, setNewVehBrand] = useState("Perodua");
  const [newVehCustomBrand, setNewVehCustomBrand] = useState("");
  const [newVehModel, setNewVehModel] = useState("");
  const [newVehVehicleType, setNewVehVehicleType] = useState("Car");
  const [newVehOwnership, setNewVehOwnership] = useState<OwnershipTypeValue>("Private");
  const [newVehYom, setNewVehYom] = useState(String(new Date().getFullYear()));
  const [newVehEngineCc, setNewVehEngineCc] = useState("1496 CC");
  const [newVehStartDate, setNewVehStartDate] = useState(() => todayLocalYyyyMmDd());
  const [newVehEndDate, setNewVehEndDate] = useState(() => addOnePolicyYear(todayLocalYyyyMmDd()));
  const [newVehWindscreen, setNewVehWindscreen] = useState("");
  const [newVehSubagent, setNewVehSubagent] = useState("unassigned");
  const [savingNewVehicle, setSavingNewVehicle] = useState(false);

  const handleNewVehStartDateChange = (val: string) => {
    setNewVehStartDate(val);
    if (!val) return;
    setNewVehEndDate(addOnePolicyYear(val));
  };

  const handleNewVehEndDateChange = (val: string) => {
    setNewVehEndDate(val);
    if (!val) return;
    try {
      const parts = val.split("-");
      if (parts.length === 3) {
        const y = parseInt(parts[0], 10);
        const m = parseInt(parts[1], 10);
        const d = parseInt(parts[2], 10);
        if (!isNaN(y) && !isNaN(m) && !isNaN(d)) {
          const dt = new Date(Date.UTC(y - 1, m - 1, d));
          dt.setUTCDate(dt.getUTCDate() + 1);
          setNewVehStartDate(dt.toISOString().split("T")[0]);
        }
      }
    } catch { }
  };

  useEffect(() => {
    if (!addVehicleModalOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !savingNewVehicle) {
        setAddVehicleModalOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [addVehicleModalOpen, savingNewVehicle]);

  // Modal Action Handlers
  const handleConfirmMiss = async () => {
    if (!missModalTenure) return;
    setSavingMissOutcome(true);
    try {
      await api(`/tenures/${missModalTenure.id}/ledger-fields`, {
        method: "PATCH",
        body: JSON.stringify({
          stage: "Close - Lose",
          status: "miss",
          is_discarded: keepClientChoice === "discard",
          create_next_year_deal: keepClientChoice === "keep" ? createNextYearDeal : false,
          external_insurer: externalInsurer.trim() || undefined,
          miss_reason: missReason.trim() || undefined,
        }),
      });
      toast("Deal outcome saved.", "success");
      setMissModalTenure(null);
      state.loadTenures();
      state.loadStageSummary();
      state.loadMonths();
      state.loadYoyStats();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast("Failed to record miss outcome: " + msg, "error");
    } finally {
      setSavingMissOutcome(false);
    }
  };

  const handleConfirmIssuePolicy = async () => {
    if (!issuePolicyModalTenure) return;
    if (!policyStartDate) {
      toast("Please select an insurance start date.", "warning");
      return;
    }
    setSavingIssuePolicy(true);
    try {
      const startStr = policyStartDate.split("T")[0];
      const endStr = addOnePolicyYear(startStr);

      await state.patchTenureField(issuePolicyModalTenure.id, {
        stage: "Issue Policy",
        coverage_start_date: startStr,
        coverage_end_date: endStr,
      });

      toast("Policy period updated to Issue Policy.", "success");
      setIssuePolicyModalTenure(null);
      state.loadTenures();
      state.loadStageSummary();
      state.loadMonths();
      state.loadYoyStats();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast("Failed to confirm issue policy: " + msg, "error");
    } finally {
      setSavingIssuePolicy(false);
    }
  };

  const handleConfirmHit = async () => {
    if (!hitConfirmTenure) return;
    setSavingHitConfirm(true);
    try {
      const tenureId = hitConfirmTenure.id;
      await api(`/tenures/${tenureId}/ledger-fields`, {
        method: "PATCH",
        body: JSON.stringify({
          stage: "Close - Win",
          status: "hit",
          coverage_start_date: hitConfirmedStartDate ? hitConfirmedStartDate.split("T")[0] : undefined,
          coverage_end_date: hitConfirmedEndDate ? hitConfirmedEndDate.split("T")[0] : undefined,
          winning_company_name: hitConfirmedInsurer.trim() || undefined,
        }),
      });
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("rl_policy_issued", { detail: { tenureId } }));
      }
      toast("Deal confirmed as HIT! Next-year renewal updated.", "success");
      setHitConfirmTenure(null);
      state.loadTenures();
      state.loadStageSummary();
      state.loadMonths();
      state.loadYoyStats();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast("Failed to confirm hit: " + msg, "error");
    } finally {
      setSavingHitConfirm(false);
    }
  };

  const handleUploadCovernoteForTenure = async (file: File) => {
    if (!covernoteUploadTenure) return;
    setUploadingCovernote(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("document_type", "covernote");
      formData.append("tenure_id", covernoteUploadTenure.id);

      const idempotencyKey =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `cn-${Date.now()}-${Math.random().toString(36).slice(2)}`;

      const uploadRes = await api<{ session_id?: string; job_id?: string }>(
        "/uploads",
        {
          method: "POST",
          headers: { "Idempotency-Key": idempotencyKey },
          body: formData,
        }
      );

      toast("Cover Note queued for extraction. Opening workspace...", "success");
      setCovernoteUploadTenure(null);
      state.loadTenures();
      state.loadStageSummary();
      state.loadMonths();
      state.loadYoyStats();

      if (uploadRes?.session_id) {
        window.open(`/sessions/${uploadRes.session_id}/review`, "_blank");
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast("Cover Note upload failed: " + msg, "error");
    } finally {
      setUploadingCovernote(false);
    }
  };

  const handleCreateCustomVehicle = async (openComparison: boolean) => {
    const cleanPlate = newVehPlate.trim().toUpperCase().replace(/\s+/g, "");
    const cleanChassis = newVehChassis.trim().toUpperCase().replace(/\s+/g, "");
    const cleanName = newVehCustomerName.trim();
    const isUnplated =
      !cleanPlate ||
      cleanPlate === "N/A" ||
      cleanPlate === "NA" ||
      cleanPlate === "UNPLATED" ||
      cleanPlate === "TBA" ||
      cleanPlate === "TBD";
    if (isUnplated && !cleanChassis) {
      toast("Please enter a vehicle plate number, or enter a Chassis / VIN number when plate is N/A.", "warning");
      return;
    }
    if (!cleanName) {
      toast("Please enter the customer / policyholder name.", "warning");
      return;
    }

    setSavingNewVehicle(true);
    try {
      const finalBrand =
        newVehBrand === "Other" ? newVehCustomBrand.trim() : newVehBrand.trim();
      const payload: Record<string, unknown> = {
        vehicle_no: isUnplated ? "N/A" : cleanPlate,
        chassis_no: cleanChassis || undefined,
        customer_name: cleanName,
        ic_no: newVehIcNo.trim() || undefined,
        car_brand: finalBrand || undefined,
        car_model: newVehModel.trim() || undefined,
        vehicle_type: newVehVehicleType || "Car",
        ownership_type: newVehOwnership || "Private",
        manufacture_year: newVehYom ? parseInt(newVehYom, 10) : undefined,
        engine_cc: newVehEngineCc.trim() || undefined,
        coverage_start_date: newVehStartDate || undefined,
        coverage_end_date: newVehEndDate || undefined,
        windscreen_target: newVehWindscreen ? parseFloat(newVehWindscreen) : undefined,
      };

      const res = await api<{ id?: string; tenure?: { id: string } }>("/tenures", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const createdId = res?.id || res?.tenure?.id;
      if (createdId && newVehSubagent && newVehSubagent !== "unassigned") {
        try {
          await api(`/tenures/${createdId}/subagent`, {
            method: "PATCH",
            body: JSON.stringify({
              mode: newVehSubagent === "individual" ? "individual" : "subagent",
              subagent_id: newVehSubagent === "individual" ? null : newVehSubagent,
              scope: "auto",
            }),
          });
        } catch (subErr) {
          toast(
            subErr instanceof Error
              ? `Vehicle added, but subagent save failed: ${subErr.message}`
              : "Vehicle added, but subagent assignment failed.",
            "warning"
          );
        }
      }
      setNewVehPlate("");
      setNewVehChassis("");
      setNewVehCustomerName("");
      setNewVehIcNo("");
      setNewVehVehicleType("Car");
      setNewVehOwnership("Private");
      setNewVehSubagent("unassigned");
      toast("Vehicle added to ledger.", "success");
      setAddVehicleModalOpen(false);
      state.loadTenures();
      state.loadMonths();
      state.loadStageSummary();
      state.loadYoyStats();

      if (openComparison && createdId) {
        window.open(`/comparison?tenure_id=${createdId}`, "_blank");
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast("Failed to create vehicle: " + msg, "error");
    } finally {
      setSavingNewVehicle(false);
    }
  };

  const handleOpenHitModal = (tenure: TenureRow) => {
    setHitConfirmTenure(tenure);
    const winningQ = tenure.sourced_quotes?.find(
      (q) =>
        q.is_winner ||
        q.company === tenure.winning_company_name ||
        q.company === tenure.winning_company_id
    );
    const startCandidate = (
      tenure.covernote_policy?.coverage_start_date ||
      winningQ?.coverage_start_date ||
      tenure.coverage_start_date ||
      todayLocalYyyyMmDd()
    ).split("T")[0];
    setHitConfirmedStartDate(startCandidate);
    const endCandidate =
      tenure.covernote_policy?.coverage_end_date ||
      winningQ?.coverage_end_date ||
      tenure.coverage_end_date;
    if (endCandidate) {
      setHitConfirmedEndDate(endCandidate.split("T")[0]);
    } else {
      setHitConfirmedEndDate(addOnePolicyYear(startCandidate));
    }
    setHitConfirmedInsurer(
      tenure.covernote_policy?.company ||
      tenure.winning_company_name ||
      tenure.winning_company_id ||
      winningQ?.company ||
      tenure.sourced_quotes?.[0]?.company ||
      ""
    );
  };

  const handleOpenMissModal = (tenure: TenureRow) => {
    setMissModalTenure(tenure);
    setKeepClientChoice("keep");
    setCreateNextYearDeal(true);
    setExternalInsurer("");
    setMissReason("");
  };

  const handleOpenRevertHitModal = (tenure: TenureRow) => {
    setRevertHitError(null);
    setRevertHitModalTenure(tenure);
  };

  const handleCloseRevertHitModal = () => {
    if (revertingHit) return;
    setRevertHitError(null);
    setRevertHitModalTenure(null);
  };

  const _refreshLedgerAfterHitRevert = () => {
    state.loadTenures();
    state.loadStageSummary();
    state.loadMonths();
    state.loadYoyStats();
  };

  const handleRevertJustHit = async () => {
    if (!revertHitModalTenure) return;
    setRevertingHit(true);
    setRevertHitError(null);
    try {
      await state.patchTenureField(
        revertHitModalTenure.id,
        { stage: "Issue Policy", status: "draft" },
        { throwOnError: true },
      );
      toast("Hit reverted to Pending Policy Confirmation (Cover Note kept for recheck).", "success");
      setRevertHitModalTenure(null);
      _refreshLedgerAfterHitRevert();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setRevertHitError(msg || "Failed to revert Hit status.");
      toast("Failed to revert Hit status: " + msg, "error");
    } finally {
      setRevertingHit(false);
    }
  };

  const handleRevertAndRecheckComparison = async () => {
    if (!revertHitModalTenure) return;
    const target = revertHitModalTenure;
    setRevertingHit(true);
    setRevertHitError(null);
    try {
      await state.patchTenureField(
        target.id,
        { stage: "Issue Policy", status: "draft" },
        { throwOnError: true },
      );
      setRevertHitModalTenure(null);
      _refreshLedgerAfterHitRevert();
      if (typeof window !== "undefined") {
        window.open(`/comparison?tenure_id=${target.id}`, "_blank", "noopener,noreferrer");
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setRevertHitError(msg || "Failed to reset Hit status.");
      toast("Failed to reset Hit status: " + msg, "error");
    } finally {
      setRevertingHit(false);
    }
  };

  const handleRevertAndReplaceCovernote = async () => {
    if (!revertHitModalTenure) return;
    const target = revertHitModalTenure;
    setRevertingHit(true);
    setRevertHitError(null);
    try {
      await state.patchTenureField(
        target.id,
        { stage: "Issue Policy", status: "draft" },
        { throwOnError: true },
      );
      setRevertHitModalTenure(null);
      _refreshLedgerAfterHitRevert();
      setCovernoteUploadTenure(target);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setRevertHitError(msg || "Failed to reset Hit status.");
      toast("Failed to reset Hit status: " + msg, "error");
    } finally {
      setRevertingHit(false);
    }
  };

  const handleRevertAndUnlinkCovernote = async () => {
    if (!revertHitModalTenure) return;
    setRevertingHit(true);
    setRevertHitError(null);
    try {
      await api(`/comparison/${revertHitModalTenure.id}/covernote`, { method: "DELETE" });
      toast("Cover note deleted to Trash and deal reset.", "success");
      setRevertHitModalTenure(null);
      _refreshLedgerAfterHitRevert();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setRevertHitError(msg || "Failed to delete cover note.");
      toast("Failed to delete cover note: " + msg, "error");
    } finally {
      setRevertingHit(false);
    }
  };

  return {
    activeDrawerTenureId,
    setActiveDrawerTenureId,
    editingTenure,
    setEditingTenure,

    missModalTenure,
    setMissModalTenure,
    keepClientChoice,
    setKeepClientChoice,
    createNextYearDeal,
    setCreateNextYearDeal,
    externalInsurer,
    setExternalInsurer,
    missReason,
    setMissReason,
    savingMissOutcome,
    handleConfirmMiss,
    handleOpenMissModal,

    issuePolicyModalTenure,
    setIssuePolicyModalTenure,
    selectedWinnerQuote,
    setSelectedWinnerQuote,
    policyStartDate,
    setPolicyStartDate,
    savingIssuePolicy,
    handleConfirmIssuePolicy,

    hitConfirmTenure,
    setHitConfirmTenure,
    hitConfirmedStartDate,
    setHitConfirmedStartDate,
    hitConfirmedEndDate,
    setHitConfirmedEndDate,
    hitConfirmedInsurer,
    setHitConfirmedInsurer,
    savingHitConfirm,
    handleConfirmHit,
    handleOpenHitModal,

    covernoteUploadTenure,
    setCovernoteUploadTenure,
    uploadingCovernote,
    handleUploadCovernoteForTenure,

    revertHitModalTenure,
    revertingHit,
    revertHitError,
    handleOpenRevertHitModal,
    handleCloseRevertHitModal,
    handleRevertJustHit,
    handleRevertAndRecheckComparison,
    handleRevertAndReplaceCovernote,
    handleRevertAndUnlinkCovernote,

    addVehicleModalOpen,
    setAddVehicleModalOpen,
    newVehPlate,
    setNewVehPlate,
    newVehChassis,
    setNewVehChassis,
    newVehCustomerName,
    setNewVehCustomerName,
    newVehIcNo,
    setNewVehIcNo,
    newVehBrand,
    setNewVehBrand,
    newVehCustomBrand,
    setNewVehCustomBrand,
    newVehModel,
    setNewVehModel,
    newVehVehicleType,
    setNewVehVehicleType,
    newVehOwnership,
    setNewVehOwnership,
    newVehYom,
    setNewVehYom,
    newVehEngineCc,
    setNewVehEngineCc,
    newVehStartDate,
    handleNewVehStartDateChange,
    newVehEndDate,
    handleNewVehEndDateChange,
    newVehWindscreen,
    setNewVehWindscreen,
    newVehSubagent,
    setNewVehSubagent,
    savingNewVehicle,
    handleCreateCustomVehicle,

    amendPlateModalOpen,
    amendPlateTarget,
    openAmendPlateModal,
    closeAmendPlateModal,

    pendingRecommendedSiEdit,
    savingRecommendedSi,
    recommendedSiError,
    handleRequestSaveRecommendedSi,
    handleCloseRecommendedSiModal,
    handleConfirmRecommendedSiEdit,
  };
}
