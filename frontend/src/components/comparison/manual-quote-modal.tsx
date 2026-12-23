"use client";

import { useState, useEffect, useRef } from "react";
import {
  X,
  FloppyDisk,
  FilePdf,
  CloudArrowUp,
  Spinner,
  CheckCircle,
  WarningCircle,
  FileText,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { WindscreenCalcButton } from "@/components/ui/windscreen-calc-button";
import { api } from "@/lib/api";
import { extractDateFromFilename } from "@/components/upload/upload-workspace";
import {
  BettermentEditorControls,
  type BettermentModeSelection,
} from "./components/BettermentEditorControls";
import { isMotorcycleOrLorryType } from "@/lib/vehicle-classification";
import { DEFAULT_DYNAMIC_ADDON_CATALOG } from "./components/DynamicAddonsControl";
import { TowingLimitSelector } from "./components/TowingLimitSelector";
import { InsurerLogoOverrideControl } from "./components/InsurerLogoOverrideControl";
import type { DynamicAddonDefinition, InsurerLogoOverride } from "./types";

interface ManualQuoteModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSave: (payload: any) => Promise<void>;
  initialData?: any;
  tenureId?: string;
  tenureStartDate?: string;
  vehicleType?: string | null;
  dynamicAddonCatalog?: DynamicAddonDefinition[];
  onUploadSuccess?: () => void;
  defaultCompanyName?: string | null;
  defaultTab?: "upload" | "manual";
}

const COMMON_INSURERS = [
  "AmAssurance",
  "Berjaya Sompo",
  "Etiqa Insurance",
  "Kurnia",
  "Lonpac Insurance",
  "QBE Insurance",
  "STMB Insurance",
  "Tune Protect",
  "Liberty Insurance",
  "Allianz General",
  "MMIP",
];

export function ManualQuoteModal({
  isOpen,
  onClose,
  onSave,
  initialData,
  tenureId,
  tenureStartDate,
  vehicleType,
  dynamicAddonCatalog = DEFAULT_DYNAMIC_ADDON_CATALOG,
  onUploadSuccess,
  defaultCompanyName,
  defaultTab,
}: ManualQuoteModalProps) {
  const isMotoOrLorry = isMotorcycleOrLorryType(vehicleType);
  const [activeTab, setActiveTab] = useState<"upload" | "manual">(defaultTab || "upload");

  // Manual Form States
  const [companyName, setCompanyName] = useState("AmAssurance");
  const [customCompany, setCustomCompany] = useState("");
  const [sumInsured, setSumInsured] = useState("");
  const [valuationType, setValuationType] = useState("agreed_value");
  const [motorPremium, setMotorPremium] = useState("");
  const [towingLimit, setTowingLimit] = useState(isMotoOrLorry ? "Not Included" : "Unlimited");
  const [agreedValue, setAgreedValue] = useState(true);
  const [waiverBetterment, setWaiverBetterment] = useState(!isMotoOrLorry);
  const [bettermentRate, setBettermentRate] = useState<number | null>(null);
  const [bettermentMode, setBettermentMode] = useState<"auto" | "waived" | "no" | "not_applicable">("auto");
  const [bettermentDisplay, setBettermentDisplay] = useState<string>("");
  const [extraAddons, setExtraAddons] = useState<Record<string, string>>({});
  const [excess, setExcess] = useState("0");
  const [windscreen, setWindscreen] = useState("");
  const [wsCalcStatus, setWsCalcStatus] = useState<{ info: string | null; error: string | null }>({
    info: null,
    error: null,
  });
  const [specialPerils, setSpecialPerils] = useState("");
  const [llp, setLlp] = useState("");
  const [llop, setLlop] = useState("");
  const [notes, setNotes] = useState("");
  const [logoOverride, setLogoOverride] = useState<InsurerLogoOverride | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Advanced Breakdown & Rating States
  const [isAdvancedExpanded, setIsAdvancedExpanded] = useState(false);
  const [basicFigureAmount, setBasicFigureAmount] = useState("");
  const [basicFigureName, setBasicFigureName] = useState("Basic Premium");
  const [netRateFactor, setNetRateFactor] = useState("");
  const [sourceQuotationNo, setSourceQuotationNo] = useState("");

  // Upload States
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<string>("");
  const [uploadError, setUploadError] = useState<string>("");
  const [documentMode, setDocumentMode] = useState<"auto" | "quotation" | "covernote" | "ref">("auto");
  const [isTestUpload, setIsTestUpload] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (initialData) {
      setActiveTab("manual");
      setCompanyName(initialData.company_name || "AmAssurance");
      const siStr = initialData.sum_insured !== undefined && initialData.sum_insured !== null ? String(initialData.sum_insured) : "0";
      setSumInsured(siStr);
      const initVt = initialData.valuation_type || (initialData.agreed_value ? "agreed_value" : "market_value");
      setValuationType(initVt);
      setMotorPremium(initialData.motor_premium !== undefined && initialData.motor_premium !== null ? String(initialData.motor_premium) : "0");
      setTowingLimit(initialData.towing_limit || (isMotoOrLorry ? "Not Included" : "Unlimited"));
      setAgreedValue(initVt === "agreed_value");
      const wb = Boolean(initialData.waiver_betterment ?? !isMotoOrLorry);
      const disp = String(initialData.betterment_display || (wb ? "Yes" : isMotoOrLorry ? "Not Applicable" : "No"));
      const isNA = disp.trim().toLowerCase() === "not applicable" || disp.trim().toLowerCase() === "n/a";
      setWaiverBetterment(wb);
      setBettermentRate(null);
      setBettermentDisplay(disp);
      setBettermentMode(
        initialData.betterment_is_auto ? "auto" : wb ? "waived" : isNA ? "not_applicable" : "no"
      );
      setExtraAddons(
        initialData.extra_addons && typeof initialData.extra_addons === "object"
          ? { ...initialData.extra_addons }
          : {}
      );
      setFormError(null);
      setWsCalcStatus({ info: null, error: null });
      setExcess(initialData.excess !== undefined && initialData.excess !== null ? String(initialData.excess) : "0");
      setWindscreen(initialData.windscreen_sum_insured ? String(initialData.windscreen_sum_insured) : "");
      setSpecialPerils(initialData.special_perils || "");
      setLlp(initialData.llp || "");
      setLlop(initialData.llop || "");
      setNotes(initialData.notes || "");
      setLogoOverride(initialData.logo_override ?? null);

      // Breakdown & Rating fields
      const bfVal = initialData.basic_figure_amount != null ? String(initialData.basic_figure_amount) : "";
      setBasicFigureAmount(bfVal);
      setBasicFigureName(initialData.basic_figure_name || (initialData.is_takaful ? "Basic Contribution" : "Basic Premium"));
      if (initialData.rate_factor != null) {
        setNetRateFactor(Number(initialData.rate_factor).toFixed(6));
      } else if (initialData.sum_insured > 0 && initialData.basic_figure_amount != null) {
        setNetRateFactor((Number(initialData.basic_figure_amount) / Number(initialData.sum_insured)).toFixed(6));
      } else {
        setNetRateFactor("");
      }
      setSourceQuotationNo(initialData.source_quotation_no || initialData.quotation_ref || "");
    } else {
      const targetTab = defaultTab || "upload";
      setActiveTab(targetTab);
      if (defaultCompanyName && defaultCompanyName.trim()) {
        const lowerDef = defaultCompanyName.trim().toLowerCase();
        const matched = COMMON_INSURERS.find(
          (ins) =>
            ins.toLowerCase() === lowerDef ||
            ins.toLowerCase().includes(lowerDef) ||
            lowerDef.includes(ins.toLowerCase().split(" ")[0])
        );
        if (matched) {
          setCompanyName(matched);
          setCustomCompany("");
        } else {
          setCompanyName(defaultCompanyName.trim());
          setCustomCompany("");
        }
      } else {
        setCompanyName("AmAssurance");
        setCustomCompany("");
      }
      setSumInsured("");
      setValuationType("agreed_value");
      setMotorPremium("");
      setTowingLimit(isMotoOrLorry ? "Not Included" : "Unlimited");
      setAgreedValue(true);
      setWaiverBetterment(!isMotoOrLorry);
      setBettermentRate(null);
      setBettermentDisplay(isMotoOrLorry ? "Not Applicable" : "");
      setBettermentMode(isMotoOrLorry ? "not_applicable" : "auto");
      setExtraAddons({});
      setFormError(null);
      setWsCalcStatus({ info: null, error: null });
      setExcess("0");
      setWindscreen("");
      setSpecialPerils("");
      setLlp("");
      setLlop("");
      setNotes("");
      setLogoOverride(null);
      setBasicFigureAmount("");
      setBasicFigureName("Basic Premium");
      setNetRateFactor("");
      setSourceQuotationNo("");
      setIsAdvancedExpanded(false);
      setUploadFile(null);
      setUploadError("");
      setUploadProgress("");
    }
  }, [initialData, isOpen, tenureId, defaultCompanyName, defaultTab, isMotoOrLorry]);

  // Dynamic Mathematical Rate & Sum Insured Coupling
  const handleSumInsuredChange = (newSiStr: string) => {
    setSumInsured(newSiStr);
    const newSi = parseFloat(newSiStr);
    const currentBf = parseFloat(basicFigureAmount);
    if (!isNaN(newSi) && newSi > 0 && !isNaN(currentBf) && currentBf > 0) {
      setNetRateFactor((currentBf / newSi).toFixed(6));
    }
  };

  const handleRateFactorChange = (newRateStr: string) => {
    setNetRateFactor(newRateStr);
    const newRate = parseFloat(newRateStr);
    const currentSi = parseFloat(sumInsured);
    // When rate changes, sum insured remains constant, and basic figure dynamically updates
    if (!isNaN(newRate) && newRate > 0 && !isNaN(currentSi) && currentSi > 0) {
      setBasicFigureAmount((currentSi * newRate).toFixed(2));
    }
  };

  const handleBasicFigureChange = (newBfStr: string) => {
    setBasicFigureAmount(newBfStr);
    const newBf = parseFloat(newBfStr);
    const currentSi = parseFloat(sumInsured);
    if (!isNaN(newBf) && newBf > 0 && !isNaN(currentSi) && currentSi > 0) {
      setNetRateFactor((newBf / currentSi).toFixed(6));
    }
  };

  const handleReset = async () => {
    if (!tenureId || !initialData?.id || initialData.is_manual) return;
    try {
      setSaving(true);
      setFormError(null);
      await api(`/comparison/${tenureId}/entry/${initialData.id}/reset`, { method: "POST" });
      onClose();
      if (onUploadSuccess) onUploadSuccess();
    } catch (err: any) {
      setFormError("Failed to reset entry: " + err.message);
    } finally {
      setSaving(false);
    }
  };

  if (!isOpen) return null;

  const handleBettermentSelect = (sel: BettermentModeSelection) => {
    setBettermentMode(sel.mode);
    setBettermentRate(null);
    if (sel.mode === "waived") {
      setWaiverBetterment(true);
      setBettermentDisplay("Yes");
    } else if (sel.mode === "not_applicable") {
      setWaiverBetterment(false);
      setBettermentDisplay("Not Applicable");
    } else if (sel.mode === "no") {
      setWaiverBetterment(false);
      setBettermentDisplay("No");
    } else {
      setBettermentDisplay("");
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFormError(null);
    try {
      const finalCompany = companyName === "Other" ? (customCompany.trim() || "Other Insurer") : companyName;
      await onSave({
        id: initialData?.id,
        company_name: finalCompany,
        sum_insured: parseFloat(sumInsured) || 0,
        valuation_type: valuationType,
        motor_premium: parseFloat(motorPremium) || 0,
        towing_limit: towingLimit,
        agreed_value: agreedValue,
        waiver_betterment: waiverBetterment,
        betterment_mode: bettermentMode,
        ...(bettermentMode !== "auto" ? { betterment_rate: null, betterment_display: bettermentDisplay || undefined } : {}),
        ...(Object.keys(extraAddons).length > 0 ? { extra_addons: extraAddons } : {}),
        excess: parseFloat(excess) || 0,
        windscreen_sum_insured: windscreen ? parseFloat(windscreen) : null,
        special_perils: specialPerils || null,
        llp: llp || null,
        llop: llop || null,
        llp_llop: llp || llop ? "Included" : null,
        notes: notes || null,
        logo_override: logoOverride,
        basic_figure_amount: basicFigureAmount ? parseFloat(basicFigureAmount) : undefined,
        source_quotation_no: sourceQuotationNo ? sourceQuotationNo.trim() : undefined,
        is_manual: true,
      });
      onClose();
    } catch (err: any) {
      setFormError(err?.message || "Failed to save quote entry");
    } finally {
      setSaving(false);
    }
  };

  function isSupportedUploadFile(f: File): boolean {
    const low = f.name.toLowerCase();
    return low.endsWith(".pdf") || low.endsWith(".png") || low.endsWith(".jpg") || low.endsWith(".jpeg") || low.endsWith(".webp");
  }

  const handleFileDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (uploading) return;
    const files = Array.from(e.dataTransfer.files || []);
    const picked = files.find(isSupportedUploadFile);
    if (picked) {
      setUploadFile(picked);
      setUploadError("");
    } else {
      setUploadError("Please drop a valid PDF or screenshot image (PNG, JPG, WEBP).");
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      if (!isSupportedUploadFile(file)) {
        setUploadError("Please select a PDF or screenshot image (PNG, JPG, WEBP).");
        return;
      }
      setUploadFile(file);
      setUploadError("");
    }
  };

  const handleUploadSubmit = async () => {
    if (!uploadFile || !tenureId || uploading) return;
    setUploading(true);
    setUploadError("");
    setUploadProgress("Uploading document to this ledger...");

    try {
      const form = new FormData();
      form.append("file", uploadFile);
      form.append("is_test", String(isTestUpload));
      form.append("document_mode", documentMode);

      const data = await api<{
        status: string;
        session_id: string | null;
        job_id: string | null;
        uploaded_file_id: string | null;
      }>(`/comparison/${tenureId}/upload-quote`, {
        method: "POST",
        body: form,
      });

      setUploadProgress("Scanning document & extracting quotation terms...");

      // Poll extraction job if returned
      let jobCompleted = !data?.job_id;
      if (data?.job_id) {
        let attempts = 0;
        const maxAttempts = 180; // 180 * 1000ms = 3 minutes
        while (attempts < maxAttempts) {
          attempts++;
          await new Promise((r) => setTimeout(r, 1000));
          try {
            const jobData = await api<{
              job: {
                state: string;
                progress?: number;
                phase?: string;
                paused_reason?: string;
                error?: { message?: string };
                safe_error?: { message?: string };
              };
            }>(`/jobs/${data.job_id}`);
            const state = jobData?.job?.state;
            const pct = typeof jobData?.job?.progress === "number" ? ` (${jobData.job.progress}%)` : "";

            if (state === "completed") {
              setUploadProgress("Finalizing comparison matrix column...");
              jobCompleted = true;
              break;
            }
            if (state === "failed" || state === "cancelled") {
              const reason =
                jobData?.job?.error?.message ||
                jobData?.job?.safe_error?.message ||
                (state === "cancelled" ? "Quotation extraction was cancelled." : "Quotation extraction failed.");
              throw new Error(reason);
            }
            if (state === "paused_quota" || state === "paused_user") {
              setUploadProgress(
                jobData?.job?.paused_reason ||
                  `Extraction paused (${state === "paused_quota" ? "daily quota" : "by user"}). Waiting...${pct}`
              );
            } else {
              const phaseLabel = jobData?.job?.phase
                ? jobData.job.phase.replace(/_/g, " ")
                : "scanning document & extracting quotation terms";
              setUploadProgress(`Processing: ${phaseLabel}${pct}...`);
            }
          } catch (pollErr: any) {
            if (
              pollErr instanceof Error &&
              (pollErr.message.includes("failed") ||
                pollErr.message.includes("cancelled") ||
                pollErr.message.includes("conflict") ||
                pollErr.message.includes("unavailable") ||
                pollErr.message.includes("error"))
            ) {
              throw pollErr;
            }
          }
        }
      }

      if (!jobCompleted) {
        setUploadError(
          "Document was uploaded to this ledger, but extraction is still running in the background. Please close this dialog and refresh the comparison matrix shortly."
        );
        if (onUploadSuccess) {
          onUploadSuccess();
        }
        return;
      }

      if (onUploadSuccess) {
        onUploadSuccess();
      }
      onClose();
    } catch (err: any) {
      setUploadError(err.message || "Failed to process quote PDF");
    } finally {
      setUploading(false);
      setUploadProgress("");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4">
      <div className="relative w-full max-w-lg rounded-2xl bg-white border border-[#e5e5ea] shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#e5e5ea] px-6 py-4 bg-[#f5f5f7]">
          <div>
            <h3 className="text-base font-bold text-[#1b1717]">
              {initialData ? "Edit Underwriter Quote" : "Add Insurer Quote"}
            </h3>
            <p className="text-xs text-[#6e6e73] mt-0.5">
              {initialData
                ? "Adjust quote figures directly in the comparison matrix"
                : "Upload an underwriter quote PDF or key in portal numbers manually"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-[#6e6e73] hover:text-[#1b1717] hover:bg-neutral-200 transition-colors cursor-pointer"
          >
            <X size={18} weight="bold" />
          </button>
        </div>

        {/* Tab Switcher (Only when adding a new quote) */}
        {!initialData && (
          <div className="flex border-b border-[#e5e5ea] bg-white px-6 pt-3">
            <button
              type="button"
              onClick={() => setActiveTab("upload")}
              className={`pb-2.5 px-3 text-xs font-bold transition-all border-b-2 flex items-center gap-1.5 cursor-pointer ${
                activeTab === "upload"
                  ? "border-[#1b1717] text-[#1b1717]"
                  : "border-transparent text-[#6e6e73] hover:text-[#1b1717]"
              }`}
            >
              <FilePdf size={16} weight="bold" className={activeTab === "upload" ? "text-[#ed1c24]" : ""} />
              <span>Upload Quotation PDF</span>
              <span className="ml-1 rounded-full bg-emerald-50 text-emerald-700 px-1.5 py-0.2 text-[10px] font-semibold border border-emerald-200">
                Recommended
              </span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("manual")}
              className={`pb-2.5 px-3 text-xs font-bold transition-all border-b-2 flex items-center gap-1.5 cursor-pointer ${
                activeTab === "manual"
                  ? "border-[#1b1717] text-[#1b1717]"
                  : "border-transparent text-[#6e6e73] hover:text-[#1b1717]"
              }`}
            >
              <FileText size={16} weight="bold" />
              <span>Manual Portal Entry</span>
            </button>
          </div>
        )}

        {/* Tab 1: Upload Document */}
        {activeTab === "upload" && !initialData && (
          <div className="p-6 space-y-4">
            {defaultCompanyName && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-xs text-amber-950 flex items-center justify-between">
                <span>
                  Uploading quotation for slot: <strong className="font-bold">{defaultCompanyName}</strong>
                </span>
                <span className="text-[10px] font-semibold uppercase tracking-wider text-amber-700">
                  To Quote
                </span>
              </div>
            )}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73]">
                  Upload Mode (Auto-Assigned to This Ledger)
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                {(
                  [
                    { key: "auto", label: "Auto (Detect)" },
                    { key: "quotation", label: "Quotation" },
                    { key: "covernote", label: "Cover Note" },
                    { key: "ref", label: "Ref Quote" },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => setDocumentMode(opt.key)}
                    className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                      documentMode === opt.key
                        ? "bg-[#1b1717] text-white border-[#1b1717]"
                        : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-neutral-50"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <p className="text-[10.5px] text-[#6e6e73]">
                {documentMode === "ref"
                  ? "Ref Quote: extracts pricing/addons only and fills ledger customer/vehicle details without changing the ledger."
                  : documentMode === "covernote"
                    ? "Cover Note: binds and seals this policy directly inside the current ledger."
                    : documentMode === "quotation"
                      ? "Quotation: adds/updates the insurer column in this ledger regardless of filename date."
                      : "Auto: detects Quotation, Cover Note, or Ref (from filename) and keeps it inside this ledger."}
              </p>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={handleFileDrop}
              onClick={() => fileInputRef.current?.click()}
              className={`border-2 border-dashed rounded-2xl p-6 text-center transition-all cursor-pointer ${
                isDragging
                  ? "border-[#1b1717] bg-[#f5f5f7] scale-[1.01]"
                  : uploadFile
                  ? "border-emerald-300 bg-emerald-50/40"
                  : "border-[#e5e5ea] hover:border-neutral-400 bg-white"
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,application/pdf,image/png,image/jpeg,image/webp"
                className="hidden"
                onChange={handleFileChange}
              />

              {uploadFile ? (
                <div className="flex flex-col items-center gap-2">
                  <div className="size-12 rounded-xl bg-white border border-emerald-200 flex items-center justify-center text-emerald-600 shadow-xs">
                    <FilePdf size={28} weight="bold" />
                  </div>
                  <div>
                    <p className="text-sm font-bold text-[#1b1717]">{uploadFile.name}</p>
                    <p className="text-xs text-[#6e6e73]">
                      {(uploadFile.size / 1024 / 1024).toFixed(2)} MB · Ready for extraction
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setUploadFile(null);
                    }}
                    className="mt-1 text-xs text-rose-600 hover:text-rose-800 font-semibold underline cursor-pointer"
                  >
                    Choose different file
                  </button>
                </div>
              ) : (
                <div className="flex flex-col items-center gap-2">
                  <div className="size-12 rounded-xl bg-[#f5f5f7] flex items-center justify-center text-[#454545]">
                    <CloudArrowUp size={28} weight="bold" />
                  </div>
                  <div>
                    <p className="text-sm font-bold text-[#1b1717]">
                      Drop underwriter quote PDF here
                    </p>
                    <p className="text-xs text-[#6e6e73] mt-0.5">
                      or click to browse from your computer
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center justify-center gap-1.5 mt-2 max-w-sm">
                    {COMMON_INSURERS.slice(0, 6).map((ins) => (
                      <span
                        key={ins}
                        className="rounded-md bg-[#f5f5f7] px-2 py-0.5 text-[10px] font-medium text-[#454545]"
                      >
                        {ins}
                      </span>
                    ))}
                  </div>
                  <p className="text-[11px] text-[#6e6e73] mt-1 italic">
                    Supports multiple peril variants of the same insurer (e.g. Basic vs Plus)
                  </p>
                </div>
              )}
            </div>

            {uploadError && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 flex items-start gap-2.5 text-xs text-rose-800">
                <WarningCircle size={16} weight="bold" className="shrink-0 mt-0.5 text-rose-600" />
                <span>{uploadError}</span>
              </div>
            )}

            {uploadProgress && (
              <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900 space-y-2">
                <div className="flex items-center gap-2">
                  <Spinner size={16} className="animate-spin text-blue-600 shrink-0" weight="bold" />
                  <span className="font-semibold">{uploadProgress}</span>
                </div>
                <div className="h-1.5 w-full bg-blue-200 rounded-full overflow-hidden">
                  <div className="h-full bg-blue-600 rounded-full animate-pulse w-3/4" />
                </div>
              </div>
            )}

            {/* Test Sandbox Option */}
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 flex items-center justify-between gap-3">
              <label className="flex items-center gap-2.5 cursor-pointer flex-1 min-w-0">
                <input
                  type="checkbox"
                  checked={isTestUpload}
                  onChange={(e) => setIsTestUpload(e.target.checked)}
                  disabled={uploading}
                  className="h-4 w-4 accent-amber-600 rounded shrink-0 cursor-pointer"
                />
                <div>
                  <span className="text-xs font-bold text-amber-900 block">
                    Test Upload Mode (Sandbox)
                  </span>
                  <span className="text-[11px] text-amber-700 block">
                    Saves quote for comparison testing only; will not record to client records or analytics.
                  </span>
                </div>
              </label>
              <span className="rounded bg-amber-200 text-amber-900 text-[10px] font-bold px-2 py-0.5 shrink-0 uppercase tracking-wider">
                Sandbox
              </span>
            </div>

            {/* Actions */}
            <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#e5e5ea]">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={onClose}
                disabled={uploading}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={handleUploadSubmit}
                disabled={!uploadFile || uploading}
                className="bg-[#1b1717] hover:bg-black text-white"
                icon={
                  uploading ? (
                    <Spinner size={14} className="animate-spin" />
                  ) : (
                    <CloudArrowUp size={14} weight="bold" />
                  )
                }
              >
                {uploading ? "Extracting..." : "Upload & Extract Quote"}
              </Button>
            </div>
          </div>
        )}

        {/* Tab 2: Manual Portal Entry Form */}
        {(activeTab === "manual" || initialData) && (
          <form onSubmit={handleManualSubmit} className="p-6 space-y-4 max-h-[75vh] overflow-y-auto">
            {/* Insurer Selection & Quotation Ref */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Underwriter Company
                </label>
                <select
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm font-medium text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                >
                  {companyName && !COMMON_INSURERS.includes(companyName) && companyName !== "Other" && (
                    <option value={companyName}>{companyName}</option>
                  )}
                  {COMMON_INSURERS.map((ins) => (
                    <option key={ins} value={ins}>
                      {ins}
                    </option>
                  ))}
                  <option value="Other">Other / Custom Insurer</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Quotation Ref No.
                </label>
                <input
                  type="text"
                  value={sourceQuotationNo}
                  onChange={(e) => setSourceQuotationNo(e.target.value)}
                  placeholder="e.g. QM12390133, QC590226-001"
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm font-mono text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>
            </div>

            {companyName === "Other" && (
              <div>
                <label className="block text-xs font-semibold text-[#454545] mb-1">
                  Custom Insurer Name
                </label>
                <input
                  type="text"
                  value={customCompany}
                  onChange={(e) => setCustomCompany(e.target.value)}
                  placeholder="e.g. MSIG, Pacific & Orient"
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>
            )}

            {/* Per-Quote Insurer Logo Override (Comparison Snapshot + Quotation) */}
            <InsurerLogoOverrideControl
              companyName={companyName === "Other" ? customCompany.trim() : companyName}
              studioLogoAssetId={initialData?.studio_logo_asset_id ?? null}
              resetKey={initialData?.id ?? "new"}
              initialOverride={initialData?.logo_override ?? null}
              value={logoOverride}
              onChange={setLogoOverride}
              isOpen={isOpen}
            />

            {/* Sum Insured & Valuation Type */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Sum Insured (RM)
                </label>
                <input
                  type="text"
                  step="0.01"
                  placeholder="e.g. 85000"
                  value={sumInsured}
                  onChange={(e) => handleSumInsuredChange(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm font-mono text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Valuation Type
                </label>
                <select
                  value={valuationType}
                  onChange={(e) => {
                    setValuationType(e.target.value);
                    setAgreedValue(e.target.value === "agreed_value");
                  }}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                >
                  <option value="agreed_value">Agreed Value (约定价值)</option>
                  <option value="market_value">Market Value (市场价值)</option>
                  <option value="not_applicable">Not Applicable (不适用 / N/A)</option>
                </select>
              </div>
            </div>

            {/* Financials: Net Motor Premium & Policy Excess */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Net Motor Premium (RM)
                </label>
                <input
                  type="text"
                  step="0.01"
                  placeholder="e.g. 1850.50"
                  value={motorPremium}
                  onChange={(e) => setMotorPremium(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm font-mono text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Policy Excess (RM)
                </label>
                <input
                  type="text"
                  step="0.01"
                  placeholder="0.00"
                  value={excess}
                  onChange={(e) => setExcess(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm font-mono text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>
            </div>
            <span className="text-[11px] text-[#6e6e73] block -mt-2">
              Total payable is calculated automatically: Net Premium + Road Tax + Runner Fee (RM 20.00)
            </span>

            {/* Key Perils & Endorsements */}
            <div className="space-y-3 pt-1">
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Towing Limit (RM / KM / Unlimited / Not Included)
                </label>
                <TowingLimitSelector value={towingLimit} onChange={setTowingLimit} compact />
              </div>

              <div>
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73]">
                    Windscreen Coverage (RM)
                  </label>
                  <WindscreenCalcButton
                    compact
                    label="Calculate"
                    lookupPayload={{
                      tenure_id: tenureId,
                      session_id: initialData?.session_id,
                    }}
                    onCalculated={(res) => {
                      if (res.coverage_amount != null) {
                        setWindscreen(String(res.coverage_amount));
                      }
                    }}
                    onStatusChange={setWsCalcStatus}
                  />
                </div>
                <input
                  type="text"
                  step="0.01"
                  placeholder="e.g. 1500"
                  value={windscreen}
                  onChange={(e) => {
                    setWindscreen(e.target.value);
                    setWsCalcStatus({ info: null, error: null });
                  }}
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3 py-2 text-sm font-mono text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
                {wsCalcStatus.error && (
                  <p className="mt-1 text-[10px] font-medium text-red-600">{wsCalcStatus.error}</p>
                )}
                {wsCalcStatus.info && (
                  <p className="mt-1 text-[10px] font-medium text-blue-700">{wsCalcStatus.info}</p>
                )}
              </div>
            </div>

            {/* Special Perils & Legal Liability */}
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Special Perils / Flood
                </label>
                <input
                  type="text"
                  placeholder="e.g. Included or 0.20%"
                  value={specialPerils}
                  onChange={(e) => setSpecialPerils(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  LLP (To Passengers)
                </label>
                <input
                  type="text"
                  placeholder="e.g. Included"
                  value={llp}
                  onChange={(e) => setLlp(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  LLOP (Of Passengers)
                </label>
                <input
                  type="text"
                  placeholder="e.g. Included"
                  value={llop}
                  onChange={(e) => setLlop(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
                />
              </div>
            </div>

            {/* Notes / Endorsements */}
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                Notes / Endorsements
              </label>
              <input
                type="text"
                placeholder="e.g. Workshop panel only, 24/7 hotline"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full rounded-lg border border-[#e5e5ea] bg-white px-3 py-2 text-sm text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
              />
            </div>

            {/* Agreed Value & Betterment Formula Controls */}
            <div className="space-y-3 pt-2">
              <label className="flex items-center gap-2 text-xs font-medium text-[#1b1717] cursor-pointer">
                <input
                  type="checkbox"
                  checked={agreedValue}
                  onChange={(e) => {
                    setAgreedValue(e.target.checked);
                    setValuationType(e.target.checked ? "agreed_value" : "market_value");
                  }}
                  className="rounded border-[#e5e5ea] text-[#1b1717] focus:ring-[#1b1717]"
                />
                <span>Agreed Value (约定价值)</span>
              </label>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Betterment Waiver
                </label>
                <BettermentEditorControls
                  waiverBetterment={waiverBetterment}
                  bettermentRate={bettermentRate}
                  bettermentDisplay={bettermentDisplay}
                  isAuto={bettermentMode === "auto"}
                  companyName={companyName === "Other" ? customCompany : companyName}
                  onSelect={handleBettermentSelect}
                  compact
                />
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-[#6e6e73] mb-1.5">
                  Conditional Add-ons (Shown When Active)
                </label>
                <div className="grid grid-cols-3 gap-1.5">
                  {dynamicAddonCatalog.map((addon) => {
                    const cur = extraAddons[addon.key] || "No";
                    const isYes = cur === "Yes";
                    return (
                      <button
                        key={addon.key}
                        type="button"
                        onClick={() =>
                          setExtraAddons((prev) => ({
                            ...prev,
                            [addon.key]: isYes ? "No" : "Yes",
                          }))
                        }
                        className={`flex items-center justify-between rounded-[var(--rl-radius-sm)] border px-2 py-1 text-[11px] font-semibold cursor-pointer ${
                          isYes
                            ? "bg-emerald-50 border-emerald-300 text-emerald-900"
                            : "bg-[#f5f5f7] border-[#e5e5ea] text-[#6e6e73]"
                        }`}
                      >
                        <span className="truncate">{addon.label}</span>
                        <span>{cur}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            {formError && (
              <p className="rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-[#ed1c24]">
                {formError}
              </p>
            )}

            {/* Expandable Advanced Breakdown, Rating & PDF Detection Audit */}
            <div className="pt-2 border-t border-[#e5e5ea]">
              <button
                type="button"
                onClick={() => setIsAdvancedExpanded(!isAdvancedExpanded)}
                className="w-full flex items-center justify-between py-2 px-3 rounded-lg bg-[#f5f5f7] hover:bg-neutral-200 text-xs font-bold text-[#1b1717] transition-colors cursor-pointer"
              >
                <div className="flex items-center gap-2">
                  <FileText size={16} weight="bold" className="text-[#6e6e73]" />
                  <span>Advanced Breakdown, Rating &amp; Detection Audit</span>
                </div>
                <span className="text-xs text-[#6e6e73] font-mono">
                  {isAdvancedExpanded ? "▲ Collapse" : "▼ Expand to View & Edit"}
                </span>
              </button>

              {isAdvancedExpanded && (
                <div className="mt-3 p-3.5 rounded-xl bg-neutral-50 border border-[#e5e5ea] space-y-4 text-xs">
                  {/* 1. Dynamic Rating & Tariff Math */}
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between border-b border-[#e5e5ea] pb-1">
                      <span className="font-bold text-[#1b1717] uppercase tracking-wider text-[11px]">
                        Dynamic Rating &amp; Tariff Math
                      </span>
                      <span className="text-[10px] text-[#6e6e73]">
                        Auto-calculates rate factor and basic premium
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-2.5">
                      <div>
                        <label className="block text-[10px] font-bold text-[#6e6e73] uppercase mb-1">
                          {basicFigureName || "Basic Premium"} (RM)
                        </label>
                        <input
                          type="text"
                          step="0.01"
                          value={basicFigureAmount}
                          onChange={(e) => handleBasicFigureChange(e.target.value)}
                          placeholder="e.g. 5436.88"
                          className="w-full rounded-md border border-[#e5e5ea] bg-white px-2 py-1.5 text-xs font-mono font-bold text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
                        />
                      </div>

                      <div>
                        <label className="block text-[10px] font-bold text-[#6e6e73] uppercase mb-1">
                          Sum Insured (RM)
                        </label>
                        <input
                          type="text"
                          step="0.01"
                          value={sumInsured}
                          onChange={(e) => handleSumInsuredChange(e.target.value)}
                          placeholder="e.g. 199000"
                          className="w-full rounded-md border border-[#e5e5ea] bg-white px-2 py-1.5 text-xs font-mono font-bold text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
                        />
                      </div>

                      <div>
                        <label className="block text-[10px] font-bold text-[#6e6e73] uppercase mb-1">
                          Net Rate Factor (6 dec)
                        </label>
                        <input
                          type="text"
                          step="0.000001"
                          value={netRateFactor}
                          onChange={(e) => handleRateFactorChange(e.target.value)}
                          placeholder="e.g. 0.027321"
                          className="w-full rounded-md border border-[#e5e5ea] bg-white px-2 py-1.5 text-xs font-mono font-bold text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717]"
                        />
                        {netRateFactor && parseFloat(netRateFactor) > 0 && (
                          <span className="text-[10px] text-[#6e6e73] block mt-0.5 font-mono">
                            Rate: {(parseFloat(netRateFactor) * 100).toFixed(4)}%
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* 2. Underwriting & Betterment Attributes */}
                  <div className="space-y-2 pt-1 border-t border-[#e5e5ea]">
                    <div className="flex items-center justify-between border-b border-[#e5e5ea] pb-1">
                      <span className="font-bold text-[#1b1717] uppercase tracking-wider text-[11px]">
                        Underwriting &amp; Betterment Rules
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-xs">
                      <div className="p-2 rounded-lg bg-white border border-[#e5e5ea]">
                        <span className="text-[10px] text-[#6e6e73] block">Vehicle Age</span>
                        <span className="font-bold text-[#1b1717]">
                          {initialData?.vehicle_age != null ? `${initialData.vehicle_age} Years` : "—"}
                        </span>
                      </div>

                      <div className="p-2 rounded-lg bg-white border border-[#e5e5ea]">
                        <span className="text-[10px] text-[#6e6e73] block">Betterment Waiver</span>
                        <span className="font-bold text-[#1b1717]">
                          {bettermentDisplay || initialData?.betterment_display || (waiverBetterment ? "Yes" : "No")}
                        </span>
                      </div>

                      <div className="p-2 rounded-lg bg-white border border-[#e5e5ea]">
                        <span className="text-[10px] text-[#6e6e73] block">Waiver Status</span>
                        <span className={`font-bold ${waiverBetterment ? "text-emerald-700" : bettermentMode === "not_applicable" ? "text-neutral-600" : "text-amber-700"}`}>
                          {waiverBetterment ? "Yes" : bettermentMode === "not_applicable" ? "Not Applicable" : "No"}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* 3. Detected Perils & Benefits List */}
                  {initialData?.detailed_perils && initialData.detailed_perils.length > 0 && (
                    <div className="space-y-2 pt-1 border-t border-[#e5e5ea]">
                      <div className="flex items-center justify-between border-b border-[#e5e5ea] pb-1">
                        <span className="font-bold text-[#1b1717] uppercase tracking-wider text-[11px]">
                          Detected Riders &amp; Perils ({initialData.detailed_perils.length})
                        </span>
                        <span className="text-[10px] text-[#6e6e73]">
                          Extracted from underwriter schedule
                        </span>
                      </div>
                      <div className="p-2 rounded-lg bg-white border border-[#e5e5ea] space-y-1">
                        <div className="space-y-1 max-h-36 overflow-y-auto">
                          {initialData.detailed_perils.map((dp: any, idx: number) => (
                            <div key={idx} className="flex items-center justify-between text-[11px] py-0.5 border-b border-neutral-100 last:border-0">
                              <span className="text-[#1b1717] font-medium">{dp.name}</span>
                              <div className="flex items-center gap-2">
                                {dp.coverage_limit && (
                                  <span className="text-[10px] text-[#6e6e73] font-mono">
                                    {String(dp.coverage_limit)}
                                  </span>
                                )}
                                <span className="font-mono text-[#1b1717]">
                                  {dp.premium_cost ? `RM ${Number(dp.premium_cost).toFixed(2)}` : "Included"}
                                </span>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Actions */}
            <div className="flex items-center justify-end gap-2 pt-4 border-t border-[#e5e5ea]">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={onClose}
                disabled={saving}
              >
                Cancel
              </Button>
              {initialData && !initialData.is_manual && tenureId && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={handleReset}
                  disabled={saving}
                  className="text-red-600 hover:text-red-700 hover:bg-red-50 border-red-200"
                >
                  Reset to Detected
                </Button>
              )}
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={saving}
                className="bg-[#1b1717] hover:bg-black text-white"
                icon={<FloppyDisk size={14} weight="bold" />}
              >
                {saving ? "Saving..." : initialData ? "Save Changes" : "Add to Comparison"}
              </Button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
