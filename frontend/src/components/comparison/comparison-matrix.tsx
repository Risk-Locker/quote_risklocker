"use client";

import { Fragment, type ReactNode, useEffect, useState, useMemo, useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Group, Panel, Separator, usePanelRef, type Layout, type LayoutChangedMeta } from "react-resizable-panels";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { RealtimePresenceBanner } from "@/components/realtime/RealtimePresenceBanner";
import { useAdminFollow } from "@/components/realtime/AdminFollowProvider";
import { useAuth } from "@/lib/auth";
import { formatMalaysiaDate, formatMalaysiaTime } from "@/lib/date-format";
import Link from "next/link";
import type { Route } from "next";
import {
  Check,
  Printer,
  Plus,
  PencilSimple,
  Trash,
  Star,
  ChatCircleDots,
  ArrowRight,
  ArrowCounterClockwise,
  ArrowClockwise,
  ArrowsLeftRight,
  ShieldCheck,
  FilePdf,
  X,
  User,
  IdentificationCard,
  Car,
  CalendarBlank,
  MapPin,
  Phone,
  Envelope,
  FloppyDisk,
  SidebarSimple,
  CircleNotch,
  CaretDown,
  CaretLeft,
  CaretUp,
  Columns,
  ArrowsClockwise,
  Eye,
  EyeSlash,
  Camera,
  Copy,
  DownloadSimple,
  Info,
  WarningCircle,
  Warning,
  Clock,
  ClockCounterClockwise,
  DotsSixVertical,
  Sparkle,
  CloudArrowUp,
  ClipboardText,
  CheckCircle,
  XCircle,
  Lightning,
  CurrencyDollar,
  TrendUp,
} from "@phosphor-icons/react";
import { api, fileUrl } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { SubagentBadgeButton } from "@/components/subagents/SubagentBadgeButton";
import { SubagentAssignDialog } from "@/components/subagents/SubagentAssignDialog";
import { useSubagentDirectory } from "@/components/subagents/useSubagentDirectory";
import { useSubagentWorkspaceGate } from "@/components/subagents/useSubagentWorkspaceGate";
import { openUrlInNewTab } from "@/hooks/useOpenInNewTabPreference";
import { DeepRedetectProgressBanner } from "@/components/redetect/DeepRedetectProgressBanner";
import { useDeepRedetect } from "@/components/redetect/useDeepRedetect";
import { Dialog } from "@/components/ui/dialog";
import type {
  CompanyAddonCatalog,
  ComparisonEntry,
  ComparisonMatrixProps,
  DetectedSumInsuredItem,
  DynamicAddonDefinition,
  ManualRecommendedSumInsured,
  PolicyTimelineCardData,
  PolicyTimelinePayload,
  RoundingMode,
  SelectedBundleState,
  TenureAddonConfig,
  TenureSpec,
} from "./types";
import { ManualQuoteModal } from "./manual-quote-modal";
import { FastQuoteModal } from "./components/FastQuoteModal";
import { UnlinkCovernoteModal } from "./components/UnlinkCovernoteModal";
import { LedgerReextractModal } from "./components/LedgerReextractModal";
import { DetectionLogsModal } from "./components/DetectionLogsModal";
import { NcdEntitlementModal } from "./components/NcdEntitlementModal";
import { AdjustFeesModal } from "./components/AdjustFeesModal";
import { EditCoverNoteModal } from "./components/EditCoverNoteModal";
import { AmendPlateModal } from "@/components/vehicles/AmendPlateModal";
import { SnapshotPreviewModal } from "./components/SnapshotPreviewModal";
import { WhatsAppTeaserModal } from "./whatsapp-teaser/WhatsAppTeaserModal";
import { useSnapshotExport } from "./hooks/useSnapshotExport";
import {
  useComparisonUndoHistory,
  buildEntryInversePatch,
  buildCovernoteInversePatch,
  replayCovernotePatch,
} from "./hooks/useComparisonUndoHistory";
import { SourcePdfViewerPane } from "./components/SourcePdfViewerPane";
import { ComparisonRemarksBox } from "./components/ComparisonRemarksBox";
import { UnderwriterQuoteCard } from "./components/UnderwriterQuoteCard";
import { YetToUploadQuoteCard } from "./components/YetToUploadQuoteCard";
import { WorkspaceChangeLogDrawer } from "@/components/tenures/WorkspaceChangeLogDrawer";
import type {
  QuoteInsurerOption,
  QuoteStaffOption,
  QuoteTaskItem,
  TenureQuoteTasks,
} from "@/components/tenures/types";
import { CustomerVehicleLedgerPane } from "./components/CustomerVehicleLedgerPane";
import { PreviousPolicyValuationPane } from "./components/PreviousPolicyValuationPane";
import { PolicyYoyDeltaPane } from "./components/PolicyYoyDeltaPane";
import { decodeMalaysianIC } from "@/lib/mykad";
import { formatBenefitCoverage, formatShortInsurerName } from "@/lib/benefit-utils";
import { formatVehicleCapacity } from "@/lib/vehicle-capacity";

function formatExpiryDateDisplay(tenure?: any, prevPolicy?: any): string {
  if (prevPolicy?.coverage_end_date) {
    const d = new Date(prevPolicy.coverage_end_date);
    if (!isNaN(d.getTime())) {
      const day = String(d.getDate()).padStart(2, "0");
      const month = String(d.getMonth() + 1).padStart(2, "0");
      return `${day}/${month}/${d.getFullYear()}`;
    }
  }
  if (tenure?.coverage_end_date) {
    const d = new Date(tenure.coverage_end_date);
    if (!isNaN(d.getTime())) {
      const day = String(d.getDate()).padStart(2, "0");
      const month = String(d.getMonth() + 1).padStart(2, "0");
      return `${day}/${month}/${d.getFullYear()}`;
    }
  }
  if (tenure?.expiry_month && tenure.expiry_month.includes("-")) {
    const [y, m] = tenure.expiry_month.split("-");
    if (y && m) return `${m.padStart(2, "0")}/${y}`;
  }
  return tenure?.expiry_month || "—";
}

function formatLlpLlop(val: string | null | undefined): string {
  if (!val) return "Not Included";
  const trimmed = val.trim();
  if (
    !trimmed ||
    trimmed === "-" ||
    trimmed === "—" ||
    trimmed.toLowerCase() === "none" ||
    trimmed.toLowerCase() === "not included"
  ) {
    return "Not Included";
  }
  return trimmed;
}

function isLlpLlopIncluded(val: string | null | undefined): boolean {
  if (!val) return false;
  const trimmed = val.trim().toLowerCase();
  return (
    trimmed !== "" &&
    trimmed !== "-" &&
    trimmed !== "—" &&
    trimmed !== "none" &&
    trimmed !== "not included"
  );
}

export function ComparisonMatrix({
  tenureId,
  highlightEntryId = null,
  highlightCompany = null,
}: ComparisonMatrixProps) {
  const router = useRouter();
  const { toast } = useToast();
  const { user } = useAuth();
  const { subagents, reloadSubagents } = useSubagentDirectory(true);
  const { requireSubagentBeforeWorkspace } = useSubagentWorkspaceGate();
  const [subagentModalOpen, setSubagentModalOpen] = useState(false);
  const [subagentGatePrompted, setSubagentGatePrompted] = useState(false);
  const [subagentGateMessage, setSubagentGateMessage] = useState<string | null>(null);
  const [pendingWorkspaceNav, setPendingWorkspaceNav] = useState<{
    url: string;
    openInNewTab: boolean;
  } | null>(null);
  const [spotlightEntryId, setSpotlightEntryId] = useState<string | null>(null);
  const [data, setData] = useState<{
    tenure: TenureSpec;
    entries: ComparisonEntry[];
    previous_policy: any;
    policy_timeline?: PolicyTimelinePayload;
    active_dynamic_addons?: DynamicAddonDefinition[];
    dynamic_addon_catalog?: DynamicAddonDefinition[];
    company_addon_catalogs?: Record<string, CompanyAddonCatalog>;
    tenure_addon_config?: TenureAddonConfig;
    recommended_sum_insured: Record<string, number>;
    detected_sum_insured?: DetectedSumInsuredItem[];
    manual_recommended_sum_insured?: ManualRecommendedSumInsured | null;
    ncd: {
      current: number | null;
      previous?: number | null;
      next: number | null;
      future?: number | null;
      source?: string | null;
      pdf_ncd?: number | null;
      conflict?: {
        has_conflict: boolean;
        values: number[];
        by_company?: Array<{ company: string; ncd: number; session_id?: string | null }>;
        message?: string;
      } | null;
      previous_tenure_id?: string | null;
      future_tenure_id?: string | null;
      current_period?: string;
      previous_period?: string;
      next_period?: string;
      future_period?: string;
      has_previous_policy?: boolean;
    };
    pending_jobs_count?: number;
    vehicle_age?: number;
    upload_sessions?: Array<{
      session_id: string;
      batch_index: number;
      uploaded_at: string | null;
      quotes: Array<{
        session_id: string;
        company_name: string;
        version: number;
      }>;
    }>;
    duplicate_alerts?: Array<{
      id: string;
      session_id: string;
      company_name: string;
      original_session_id: string;
      original_version: number;
      original_date?: string | null;
      new_version: number;
      new_date?: string | null;
      file_name?: string;
      total_payable?: number;
      quotation_date?: string | null;
    }>;
    disqualified_documents?: Array<{
      session_id: string;
      file_name: string;
      extracted_plate: string;
      plate_detected?: string;
      target_plate: string;
      company_name?: string;
      tenure_id?: string;
    }>;
    date_conflict?: {
      has_conflict: boolean;
      majority_date?: string;
      unique_dates?: string[];
      message?: string;
    };
    generated_quotations?: Array<{
      session_id: string;
      reference_number: string;
      quotation_ref?: string;
      company_name: string;
      total_payable: number;
      sum_insured: number;
      status: string;
      version_number?: number;
      created_at: string;
      has_pdf: boolean;
    }>;
    covernote_policy?: {
      session_id: string;
      document_type?: string;
      policy_number?: string | null;
      company_name: string;
      company_id?: string | null;
      sum_insured: number;
      valuation_type: string;
      motor_premium: number;
      rounded_motor_premium?: number | null;
      exact_motor_premium?: number | null;
      road_tax?: number;
      runner_fee?: number;
      include_road_tax?: boolean;
      include_runner_fee?: boolean;
      total_payable: number;
      rounded_total_payable?: number | null;
      exact_total_payable?: number | null;
      towing_limit?: string;
      towing_km?: string;
      agreed_value: boolean;
      waiver_betterment?: boolean;
      betterment_rate?: number | null;
      betterment_display?: string;
      betterment_is_auto?: boolean;
      excess?: number;
      windscreen_sum_insured: number | null;
      special_perils?: string | null;
      llp?: string | null;
      llop?: string | null;
      llp_llop?: string | null;
      extra_addons?: Record<string, string>;
      selected_bundle?: SelectedBundleState | null;
      canonical_perils?: string[];
      canonical_perils_formatted?: string;
      coverage_start_date?: string | null;
      coverage_end_date?: string | null;
      coverage_period_formatted?: string | null;
      uploaded_file_id?: string | null;
      original_filename?: string | null;
      is_covernote?: boolean;
      extraction_warnings?: string[];
    } | null;
    unlinked_covernotes?: Array<{
      session_id: string;
      company_name: string;
      policy_number: string;
      uploaded_file_id: string | null;
      uploaded_file_name: string;
      coverage_period_formatted: string;
      created_at: string | null;
    }>;
    detection_logs?: {
      vehicle?: {
        model?: string;
        engine_capacity?: string;
        propulsion?: string;
        vehicle_type?: string;
        entity_type?: string;
        region?: string;
        calculated_road_tax?: string;
        jpj_status?: string;
      };
      verifications?: Array<{
        company_name?: string;
        version?: number;
        basic_figure?: string;
        sum_insured?: string;
        rate_factor?: string;
        ncd?: string;
        excess?: string;
        excess_note?: string;
        perils_breakdown?: string[];
        math_balanced?: boolean;
      }>;
      pipeline_traces?: Array<{
        company_name?: string;
        version?: number;
        filename?: string;
        session_id?: string | null;
        job_id?: string | null;
        job_state?: string | null;
        reading_quality?: string | null;
        method_summary?: string[];
        warnings?: string[];
        steps?: Array<{
          timestamp: string;
          progress: number;
          stage: string;
          message: string;
        }>;
      }>;
    };
    change_log_count?: number;
    quote_tasks?: TenureQuoteTasks | null;
    available_staff?: QuoteStaffOption[];
    available_insurers?: QuoteInsurerOption[];
  } | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedWhatsapp, setCopiedWhatsapp] = useState(false);
  const [whatsappModalOpen, setWhatsappModalOpen] = useState(false);
  const [whatsappConfirmed, setWhatsappConfirmed] = useState(false);
  const [isManualModalOpen, setIsManualModalOpen] = useState(false);
  const [manualModalDefaults, setManualModalDefaults] = useState<{
    companyName?: string | null;
    tab?: "upload" | "manual";
  }>({});
  const [changeLogOpen, setChangeLogOpen] = useState(false);
  const [busyQuoteTaskCompanyId, setBusyQuoteTaskCompanyId] = useState<string | null>(null);
  const [addingSlotCompanyId, setAddingSlotCompanyId] = useState("");
  const [isFastQuoteModalOpen, setIsFastQuoteModalOpen] = useState(false);
  const [editingEntry, setEditingEntry] = useState<ComparisonEntry | null>(null);
  const [roundingMode, setRoundingMode] = useState<RoundingMode>(() => {
    if (typeof window !== "undefined") {
      const saved = localStorage.getItem("rl_rounding_mode");
      if (saved === "exact" || saved === "5cent" || saved === "whole") return saved as RoundingMode;
      if (saved === "bnm5") return "5cent";
    }
    return "exact";
  });

  const handleToggleRoundingMode = (mode: RoundingMode) => {
    setRoundingMode(mode);
    if (typeof window !== "undefined") {
      localStorage.setItem("rl_rounding_mode", mode);
    }
  };

  const [showAdjustFeesModal, setShowAdjustFeesModal] = useState(false);
  const [togglingFee, setTogglingFee] = useState<"road_tax" | "runner_fee" | null>(null);
  const [savingDiscountPct, setSavingDiscountPct] = useState(false);
  const [editingTimelineCard, setEditingTimelineCard] = useState<PolicyTimelineCardData | null>(null);
  const undoHistoryRef = useRef<ReturnType<typeof useComparisonUndoHistory> | null>(null);
  const { isFollowing, reportActivity } = useAdminFollow();

  // Desktop lg+ & Print detection & Collapsible/Resizable 4-pane (+ docked PDF) workspace controls
  const leftPanelRef = usePanelRef();
  const rightPanelRef = usePanelRef();
  const pdfPanelRef = usePanelRef();
  const [isDesktopXl, setIsDesktopXl] = useState(false);
  const [isPrinting, setIsPrinting] = useState(false);
  const [isPanelDragging, setIsPanelDragging] = useState(false);
  const [savedPanelLayouts, setSavedPanelLayouts] = useState<Record<string, Layout>>(() => {
    if (typeof window === "undefined") return {};
    try {
      const raw = localStorage.getItem("rl:comparison-panel-sizes-v1");
      if (raw) {
        const parsed = JSON.parse(raw);
        return parsed && typeof parsed === "object" ? parsed : {};
      }
    } catch {
      // ignore storage errors
    }
    return {};
  });
  const [selectedTimelineTabs, setSelectedTimelineTabs] = useState<{
    prevTenureId: string | null;
    futureTenureId: string | null;
  }>({ prevTenureId: null, futureTenureId: null });

  const [leftCollapsed, setLeftCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      const raw = localStorage.getItem("rl:comparison-layout-v2");
      if (raw) return Boolean(JSON.parse(raw).leftCollapsed);
    } catch {
      // ignore storage errors
    }
    return false;
  });
  const [matrixCollapsed, setMatrixCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      const raw = localStorage.getItem("rl:comparison-layout-v2");
      if (raw) return Boolean(JSON.parse(raw).matrixCollapsed);
    } catch {
      // ignore storage errors
    }
    return false;
  });
  const [rightCollapsed, setRightCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      const raw = localStorage.getItem("rl:comparison-layout-v2");
      if (raw) return Boolean(JSON.parse(raw).rightCollapsed);
    } catch {
      // ignore storage errors
    }
    return false;
  });
  const [yoyCollapsed, setYoyCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return true;
    try {
      const raw = localStorage.getItem("rl:comparison-layout-v2");
      if (raw && typeof JSON.parse(raw).yoyCollapsed === "boolean") {
        return Boolean(JSON.parse(raw).yoyCollapsed);
      }
    } catch {
      // ignore storage errors
    }
    return true;
  });
  const [rightExpanded, setRightExpanded] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      const raw = localStorage.getItem("rl:comparison-layout-v2");
      if (raw) return Boolean(JSON.parse(raw).rightExpanded);
    } catch {
      // ignore storage errors
    }
    return false;
  });

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mq = window.matchMedia("(min-width: 1024px)");
    const updateMatch = () => setIsDesktopXl(mq.matches);
    updateMatch();
    mq.addEventListener("change", updateMatch);
    const onBeforePrint = () => setIsPrinting(true);
    const onAfterPrint = () => setIsPrinting(false);
    window.addEventListener("beforeprint", onBeforePrint);
    window.addEventListener("afterprint", onAfterPrint);
    return () => {
      mq.removeEventListener("change", updateMatch);
      window.removeEventListener("beforeprint", onBeforePrint);
      window.removeEventListener("afterprint", onAfterPrint);
    };
  }, []);

  useEffect(() => {
    if (!isPanelDragging) return;
    const endDrag = () => setIsPanelDragging(false);
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("pointerup", endDrag);
    window.addEventListener("pointercancel", endDrag);
    return () => {
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("pointerup", endDrag);
      window.removeEventListener("pointercancel", endDrag);
    };
  }, [isPanelDragging]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      localStorage.setItem(
        "rl:comparison-layout-v2",
        JSON.stringify({
          leftCollapsed,
          matrixCollapsed,
          rightCollapsed,
          yoyCollapsed,
          rightExpanded,
        })
      );
    } catch {
      // ignore storage errors
    }
  }, [leftCollapsed, matrixCollapsed, rightCollapsed, yoyCollapsed, rightExpanded]);

  const visiblePaneCount =
    Number(!leftCollapsed) +
    Number(!matrixCollapsed) +
    Number(!rightCollapsed) +
    Number(!yoyCollapsed);

  const toggleLeftPane = () => {
    if (!leftCollapsed && visiblePaneCount <= 1) return;
    setLeftCollapsed((prev) => !prev);
  };

  const toggleMatrixPane = () => {
    if (!matrixCollapsed && visiblePaneCount <= 1) return;
    setMatrixCollapsed((prev) => !prev);
  };

  const toggleRightPane = () => {
    if (!rightCollapsed && visiblePaneCount <= 1) return;
    setRightCollapsed((prev) => !prev);
  };

  const toggleYoyPane = () => {
    if (!yoyCollapsed && visiblePaneCount <= 1) return;
    setYoyCollapsed((prev) => !prev);
  };

  const toggleRightExpanded = () => {
    const nextExpanded = !rightExpanded;
    setRightExpanded(nextExpanded);
    setRightCollapsed(false);
    const rPanel = rightPanelRef.current;
    if (rPanel && !matrixCollapsed) {
      if (rPanel.isCollapsed()) rPanel.expand();
      rPanel.resize(nextExpanded ? "42%" : "26%");
    }
  };

  const resetPaneLayout = () => {
    setLeftCollapsed(false);
    setMatrixCollapsed(false);
    setRightCollapsed(false);
    setYoyCollapsed(true);
    setRightExpanded(false);
    setSavedPanelLayouts({});
    if (typeof window !== "undefined") {
      try {
        localStorage.removeItem("rl:comparison-layout-v2");
        localStorage.removeItem("rl:comparison-panel-sizes-v1");
      } catch {
        // ignore
      }
    }
  };

  const openSubagentAssignModal = (fromGate = false) => {
    setSubagentGatePrompted(fromGate);
    setSubagentGateMessage(
      fromGate
        ? "Please select a Subagent (or mark Individual) in the Subagent box before opening the Quotation Workspace."
        : null
    );
    setSubagentModalOpen(true);
  };

  const navigateComparisonWorkspaceUrl = (url: string, openInNewTab: boolean) => {
    if (openInNewTab) {
      openUrlInNewTab(url);
    } else {
      router.push(url as never);
    }
  };

  const handleOpenQuotationWorkspace = (url: string, openInNewTab = true) => {
    const t = data?.tenure;
    const mode = t?.subagent?.mode ?? "unassigned";
    if (requireSubagentBeforeWorkspace && t && !t.is_test && mode === "unassigned") {
      setSubagentGatePrompted(true);
      setPendingWorkspaceNav({ url, openInNewTab });
      document
        .getElementById("comparison-subagent-box")
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
      toast(
        "Please select a Subagent (or Individual) in the Subagent box at the top before opening the Quotation Workspace",
        "warning"
      );
      openSubagentAssignModal(true);
      return;
    }
    navigateComparisonWorkspaceUrl(url, openInNewTab);
  };

  const handleApplyMotorDiscountPct = async (rawPct: number) => {
    if (!data?.tenure) return;
    const prevPct = Number(data.tenure.motor_discount_pct || 0);
    const clamped = Math.min(100, Math.max(0, Number.isFinite(rawPct) ? rawPct : 0));
    try {
      setSavingDiscountPct(true);
      const updated = await api<any>(`/comparison/${tenureId}/toggle-fees`, {
        method: "POST",
        body: JSON.stringify({
          motor_discount_pct: clamped,
        }),
      });
      setData(updated);
      populateEditInputs(updated.tenure);
      if (Math.abs(prevPct - clamped) > 0.0001) {
        undoHistoryRef.current?.pushCommand({
          label: `Motor Discount ${clamped}%`,
          undo: async () => {
            await api(`/comparison/${tenureId}/toggle-fees`, {
              method: "POST",
              body: JSON.stringify({ motor_discount_pct: prevPct }),
            });
          },
          redo: async () => {
            await api(`/comparison/${tenureId}/toggle-fees`, {
              method: "POST",
              body: JSON.stringify({ motor_discount_pct: clamped }),
            });
          },
        });
      }
      triggerStatus(
        "success",
        clamped > 0 ? "Motor Discount Applied" : "Motor Discount Cleared",
        clamped > 0
          ? `${clamped}% discount applied to Motor Insurance (excludes Road Tax & Runner Fee).`
          : "Motor Insurance discount reset to 0%."
      );
    } catch (err: any) {
      triggerStatus("error", "Failed to update motor discount", err.message || String(err));
    } finally {
      setSavingDiscountPct(false);
    }
  };

  const handleToggleFee = async (feeType: "road_tax" | "runner_fee") => {
    if (!data?.tenure) return;
    const currentIncRt = data.tenure.include_road_tax !== false;
    const currentIncRf = data.tenure.include_runner_fee !== false;
    const nextIncRt = feeType === "road_tax" ? !currentIncRt : currentIncRt;
    const nextIncRf = feeType === "runner_fee" ? !currentIncRf : currentIncRf;
    const rawRt = data.tenure.road_tax;
    const rawRf = data.tenure.runner_fee;

    try {
      setTogglingFee(feeType);
      const updated = await api<any>(`/comparison/${tenureId}/toggle-fees`, {
        method: "POST",
        body: JSON.stringify({
          include_road_tax: nextIncRt,
          include_runner_fee: nextIncRf,
          road_tax: rawRt,
          runner_fee: rawRf,
        }),
      });
      setData(updated);
      populateEditInputs(updated.tenure);
      undoHistoryRef.current?.pushCommand({
        label: feeType === "road_tax" ? "Toggle Road Tax" : "Toggle Runner Fee",
        undo: async () => {
          await api(`/comparison/${tenureId}/toggle-fees`, {
            method: "POST",
            body: JSON.stringify({
              include_road_tax: currentIncRt,
              include_runner_fee: currentIncRf,
              road_tax: rawRt,
              runner_fee: rawRf,
            }),
          });
        },
        redo: async () => {
          await api(`/comparison/${tenureId}/toggle-fees`, {
            method: "POST",
            body: JSON.stringify({
              include_road_tax: nextIncRt,
              include_runner_fee: nextIncRf,
              road_tax: rawRt,
              runner_fee: rawRf,
            }),
          });
        },
      });
      triggerStatus(
        "success",
        feeType === "road_tax" ? "Road Tax Toggled" : "Runner Fee Toggled",
        feeType === "road_tax"
          ? (nextIncRt ? `Road Tax included in totals (RM ${rawRt.toFixed(2)})` : "Road Tax excluded from quotation totals")
          : (nextIncRf ? `Runner Fee included in totals (RM ${rawRf.toFixed(2)})` : "Runner Fee excluded from quotation totals")
      );
    } catch (err: any) {
      triggerStatus("error", "Failed to update fee", err.message || String(err));
    } finally {
      setTogglingFee(null);
    }
  };
  const [isUnlinkingCovernote, setIsUnlinkingCovernote] = useState(false);
  const [isTogglingPolicyIssue, setIsTogglingPolicyIssue] = useState(false);
  const [promotingEntryId, setPromotingEntryId] = useState<string | null>(null);
  const [showUnlinkModal, setShowUnlinkModal] = useState(false);
  const [showEditCovernoteModal, setShowEditCovernoteModal] = useState(false);
  const [confirmDialog, setConfirmDialog] = useState<{
    open: boolean;
    title: string;
    description: string;
    confirmLabel: string;
    variant: "primary" | "danger";
    action: () => Promise<void>;
  } | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const handlePatchCovernote = async (patch: Record<string, any>) => {
    const prevCn = data?.covernote_policy || {};
    const inv = buildCovernoteInversePatch(prevCn, patch);
    const res = await api<any>(`/comparison/${tenureId}/covernote`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
    setData(res);
    if (res?.tenure) {
      populateEditInputs(res.tenure);
    }
    if (Object.keys(inv).length > 0) {
      undoHistoryRef.current?.pushCommand({
        label: "Edit Current Policy",
        undo: () => replayCovernotePatch(tenureId, inv),
        redo: () => replayCovernotePatch(tenureId, patch),
      });
    }
    triggerStatus("success", "Cover Note Updated", "Issued Cover Note details saved and synchronized cleanly.");
  };

  const handlePatchTimelinePolicy = async (
    targetTenureId: string,
    patch: Record<string, any>,
    periodLabel: string,
    sourceCard?: PolicyTimelineCardData
  ) => {
    const timeline = data?.policy_timeline;
    const cardSnapshot =
      sourceCard ||
      timeline?.previous_policies?.find((c) => c.tenure_id === targetTenureId) ||
      timeline?.future_policies?.find((c) => c.tenure_id === targetTenureId) ||
      {};
    const inv = buildCovernoteInversePatch(cardSnapshot, patch);
    await api<any>(`/comparison/${targetTenureId}/covernote`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
    toast(`Updated ${periodLabel} Policy Ledger`, "warning");
    await fetchComparison(true);
    if (Object.keys(inv).length > 0) {
      undoHistoryRef.current?.pushCommand({
        label: `Edit ${periodLabel} Policy`,
        undo: () => replayCovernotePatch(targetTenureId, inv),
        redo: () => replayCovernotePatch(targetTenureId, patch),
      });
    }
  };

  const handleUnlinkTimelineCovernote = async (targetTenureId: string, periodLabel: string) => {
    try {
      setIsUnlinkingCovernote(true);
      await api(`/comparison/${targetTenureId}/covernote`, {
        method: "DELETE",
      });
      toast(`Deleted Cover Note from ${periodLabel} Policy Ledger (moved to Trash)`, "warning");
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Delete Cover Note Failed", err.message || String(err));
    } finally {
      setIsUnlinkingCovernote(false);
    }
  };

  const performUnlink = async () => {
    try {
      setIsUnlinkingCovernote(true);
      await api(`/comparison/${tenureId}/covernote`, {
        method: "DELETE",
      });
      triggerStatus("success", "Cover Note Deleted", "Cover Note moved to Trash and policy stage reset to Quotations.");
      setShowUnlinkModal(false);
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Delete Cover Note Failed", err.message || String(err));
    } finally {
      setIsUnlinkingCovernote(false);
    }
  };

  const handleTogglePolicyIssued = async (confirmIssued: boolean) => {
    try {
      setIsTogglingPolicyIssue(true);
      await api(`/tenures/${tenureId}/ledger-fields`, {
        method: "PATCH",
        body: JSON.stringify({
          stage: "Issue Policy",
          status: confirmIssued ? "hit" : "draft",
        }),
      });
      toast(
        confirmIssued
          ? "Policy confirmed as Issued (HIT) and synced with Renewal Ledger."
          : "Reverted to Pending Policy Confirmation — Cover Note PDF kept attached for rechecking.",
        "success",
      );
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Policy Confirmation Failed", err?.message || String(err));
    } finally {
      setIsTogglingPolicyIssue(false);
    }
  };

  const handleDownloadAndUnlink = () => {
    const cn = data?.covernote_policy;
    if (cn?.uploaded_file_id) {
      const link = document.createElement("a");
      link.href = fileUrl(`/uploaded-files/${cn.uploaded_file_id}/content`);
      link.download = (cn as any).file_name || `${cn.company_name || "policy"}_covernote.pdf`;
      link.target = "_blank";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    }
    setTimeout(() => {
      performUnlink();
    }, 400);
  };

  const handleUnlinkCovernote = () => {
    setShowUnlinkModal(true);
  };

  const handlePromoteToCovernote = async (entry: ComparisonEntry) => {
    if (!entry.session_id) {
      triggerStatus("error", "Missing PDF Session", "This quotation does not have an attached PDF session.");
      return;
    }
    setConfirmDialog({
      open: true,
      title: `Issue ${entry.company_name} Cover Note`,
      description: `Mark ${entry.company_name} as the official issued Cover Note / Policy for this vehicle? This will move it into Current Policy and seal the tenure ledger.`,
      confirmLabel: "Mark as Cover Note",
      variant: "primary",
      action: async () => {
        try {
          setPromotingEntryId(entry.id);
          await api(`/comparison/${tenureId}/sessions/${entry.session_id}/convert-type`, {
            method: "POST",
            body: JSON.stringify({ document_type: "covernote" }),
          });
          triggerStatus("success", "Cover Note Issued", `${entry.company_name} is now designated as the official issued Cover Note.`);
          await fetchComparison(true);
        } catch (err: any) {
          triggerStatus("error", "Conversion Failed", err.message || String(err));
        } finally {
          setPromotingEntryId(null);
        }
      },
    });
  };

  // Source PDF Viewer State & Resizer/Docking
  const [activePdfSession, setActivePdfSession] = useState<{
    sessionId: string;
    companyName: string;
    uploadedFileId?: string | null;
  } | null>(null);

  const [pdfPanelWidth, setPdfPanelWidth] = useState<number>(() => {
    if (typeof window !== "undefined") {
      const saved = localStorage.getItem("rl_comparison_pdf_width");
      if (saved) {
        const parsed = parseInt(saved, 10);
        if (!isNaN(parsed) && parsed >= 240 && parsed <= 1100) return parsed;
      }
    }
    return 460;
  });
  const pdfPanelWidthRef = useRef(pdfPanelWidth);
  pdfPanelWidthRef.current = pdfPanelWidth;

  const [pdfDockMode, setPdfDockMode] = useState<"docked" | "floating">(() => {
    if (typeof window !== "undefined") {
      const saved = localStorage.getItem("rl_comparison_pdf_dock");
      if (saved === "docked" || saved === "floating") return saved;
    }
    return "docked";
  });

  const [isResizing, setIsResizing] = useState(false);

  useEffect(() => {
    if (!isResizing) return;

    const handleMouseMove = (e: MouseEvent) => {
      const minW = Math.max(240, Math.round(window.innerWidth * 0.18));
      const maxW = Math.max(420, Math.round(window.innerWidth * 0.75));
      const newWidth = Math.max(minW, Math.min(maxW, window.innerWidth - e.clientX));
      pdfPanelWidthRef.current = newWidth;
      setPdfPanelWidth(newWidth);
    };

    const handleMouseUp = () => {
      setIsResizing(false);
      localStorage.setItem("rl_comparison_pdf_width", String(pdfPanelWidthRef.current));
    };

    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [isResizing]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      localStorage.setItem("rl_comparison_pdf_dock", pdfDockMode);
    }
  }, [pdfDockMode]);

  // Company-Level Active Versions (supports single view or side-by-side split)
  const [activeVersionsByCompany, setActiveVersionsByCompany] = useState<Record<string, string[]>>({});
  const [splitModeByCompany, setSplitModeByCompany] = useState<Record<string, boolean>>({});
  const [expandedBreakdownId, setExpandedBreakdownId] = useState<Record<string, boolean>>({});
  const [rescanningQuoteId, setRescanningQuoteId] = useState<string | null>(null);
  const [redetectingPolicySessionId, setRedetectingPolicySessionId] = useState<string | null>(null);
  const [busyRefSessionId, setBusyRefSessionId] = useState<string | null>(null);
  const [reranking, setReranking] = useState(false);
  const [showDetectionLogsModal, setShowDetectionLogsModal] = useState(false);

  const deepRedetect = useDeepRedetect({
    onCompleted: async () => {
      setRescanningQuoteId(null);
      setRedetectingPolicySessionId(null);
      setBusyRefSessionId(null);
      await fetchComparison(true);
      triggerStatus(
        "success",
        "Re-detect Complete",
        "All quotations verified across logo, catalog, and mathematical checks."
      );
    },
    onCancelled: () => {
      setRescanningQuoteId(null);
      setBusyRefSessionId(null);
      triggerStatus("info", "Re-detect Cancelled", "Existing comparison values were left unchanged.");
    },
    onFailed: (msg) => {
      setRescanningQuoteId(null);
      setBusyRefSessionId(null);
      triggerStatus("error", "Re-detect Failed", msg);
    },
  });
  const isRescanning = deepRedetect.isRunning && !rescanningQuoteId;
  const rescanElapsedSeconds = deepRedetect.elapsedSeconds;

  // Operational Hard-Timeout Safeguard (clears stuck ranking state after 60s)
  useEffect(() => {
    if (!reranking) return;
    const safetyTimer = setTimeout(() => {
      setReranking(false);
      setOperationStatus((prev) => (prev?.type === "loading" ? null : prev));
    }, 60000);
    return () => clearTimeout(safetyTimer);
  }, [reranking]);

  // 30-Second Real-Time Process Notification Toast
  const [operationStatus, setOperationStatus] = useState<{
    id: string;
    type: "info" | "success" | "loading" | "error";
    title: string;
    message: string;
    step?: string;
  } | null>(null);

  useEffect(() => {
    if (!operationStatus) return;
    // Loading toasts auto-dismiss after 45s safety timeout to prevent stuck analyzing/ranking state
    const timeoutMs = operationStatus.type === "loading" ? 45000 : 30000;
    const timer = setTimeout(() => {
      setOperationStatus(null);
      if (operationStatus.type === "loading") {
        setReranking(false);
      }
    }, timeoutMs);
    return () => clearTimeout(timer);
  }, [operationStatus]);

  const triggerStatus = (
    type: "info" | "success" | "loading" | "error",
    title: string,
    message: string,
    step?: string
  ) => {
    setOperationStatus({
      id: Math.random().toString(),
      type,
      title,
      message,
      step,
    });
  };

  // Card Visibility & Ranking States
  const [showHiddenCards, setShowHiddenCards] = useState(false);
  const [highlightedSessionId, setHighlightedSessionId] = useState<string | null>(null);
  const spotlightAppliedRef = useRef<string | null>(null);

  useEffect(() => {
    const key = highlightEntryId || highlightCompany || "";
    if (!key || loading || !data?.entries?.length || spotlightAppliedRef.current === key) return;
    const match =
      (highlightEntryId && data.entries.find((e) => e.id === highlightEntryId)) ||
      (highlightCompany &&
        data.entries.find((e) =>
          e.company_name.toLowerCase().includes(highlightCompany.toLowerCase())
        ));
    if (!match) return;
    spotlightAppliedRef.current = key;
    setActiveVersionsByCompany((prev) => ({
      ...prev,
      [match.company_name]: [match.id],
    }));
    setSpotlightEntryId(match.id);
    setTimeout(() => {
      document
        .getElementById(`comparison-entry-${match.id}`)
        ?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
    }, 150);
    const timer = setTimeout(() => setSpotlightEntryId(null), 4500);
    return () => clearTimeout(timer);
  }, [highlightEntryId, highlightCompany, loading, data]);
  const [snapshotModalOpen, setSnapshotModalOpen] = useState(false);
  const [resolvingDuplicateId, setResolvingDuplicateId] = useState<string | null>(null);
  const snapshotGridRef = useRef<HTMLDivElement>(null);
  const {
    copyingSnapshot,
    downloadingSnapshot,
    handleCopySnapshot,
    handleDownloadSnapshot,
  } = useSnapshotExport(snapshotGridRef, data?.tenure?.vehicle_no, triggerStatus, () => {
    if (tenureId) {
      api(`/comparison/${tenureId}/touch-activity`, { method: "POST" }).catch(() => {});
    }
  });

  // Edit state for Fixed Costs & Customer/Vehicle Specs
  const [editingFixedCosts, setEditingFixedCosts] = useState(false);
  const [amendPlateOpen, setAmendPlateOpen] = useState(false);
  const [plateChangeMode, setPlateChangeMode] = useState<"correction" | "interchange">("interchange");
  const [refreshingLedger, setRefreshingLedger] = useState(false);
  const [reextractModalOpen, setReextractModalOpen] = useState(false);
  const [customerNameInput, setCustomerNameInput] = useState("");
  const [icNoInput, setIcNoInput] = useState("");
  const [vehicleNoInput, setVehicleNoInput] = useState("");
  const [carBrandInput, setCarBrandInput] = useState("");
  const [roadTaxInput, setRoadTaxInput] = useState("70");
  const [includeRoadTaxInput, setIncludeRoadTaxInput] = useState(true);
  const [runnerFeeInput, setRunnerFeeInput] = useState("50");
  const [includeRunnerFeeInput, setIncludeRunnerFeeInput] = useState(true);
  const [windscreenInput, setWindscreenInput] = useState("");
  const [windscreenTouched, setWindscreenTouched] = useState(false);
  const [motorDiscountPctInput, setMotorDiscountPctInput] = useState<string>("0");
  const [currentPolicyDiscount, setCurrentPolicyDiscount] = useState<number>(0);
  const [previousPolicyDiscount, setPreviousPolicyDiscount] = useState<number>(0);
  const [engineCcInput, setEngineCcInput] = useState("");
  const [engineNoInput, setEngineNoInput] = useState("");
  const [chassisNoInput, setChassisNoInput] = useState("");
  const [vehicleModelInput, setVehicleModelInput] = useState("");
  const [vehicleTypeInput, setVehicleTypeInput] = useState("Car");
  const [ownershipTypeInput, setOwnershipTypeInput] = useState<"Private" | "Company">("Private");
  const [coverageTypeInput, setCoverageTypeInput] = useState("Comprehensive");
  const [manufactureYearInput, setManufactureYearInput] = useState("");
  const [startDateInput, setStartDateInput] = useState("");
  const [endDateInput, setEndDateInput] = useState("");
  const [savingFixedCosts, setSavingFixedCosts] = useState(false);
  const [selectingWinnerId, setSelectingWinnerId] = useState<string | null>(null);
  const [generatingQuoteEntryId, setGeneratingQuoteEntryId] = useState<string | null>(null);
  const [generatingAllQuotes, setGeneratingAllQuotes] = useState(false);
  const [isUploadingPrevPolicy, setIsUploadingPrevPolicy] = useState(false);
  const [editingRankEntryId, setEditingRankEntryId] = useState<string | null>(null);
  const [editingBasicFigureEntryId, setEditingBasicFigureEntryId] = useState<string | null>(null);
  const [basicFigureInput, setBasicFigureInput] = useState<string>("");
  const prevPolicyFileInputRef = useRef<HTMLInputElement>(null);

  // Bi-directional Date Helpers (+1yr -1d / -1yr +1d)
  const handleStartDateChange = (newStart: string) => {
    setStartDateInput(newStart);
    if (!newStart) return;
    try {
      const parts = newStart.split("-");
      if (parts.length === 3) {
        const y = parseInt(parts[0], 10);
        const m = parseInt(parts[1], 10);
        const d = parseInt(parts[2], 10);
        if (!isNaN(y) && !isNaN(m) && !isNaN(d)) {
          const dt = new Date(Date.UTC(y, m - 1, d));
          dt.setUTCFullYear(dt.getUTCFullYear() + 1);
          dt.setUTCDate(dt.getUTCDate() - 1);
          setEndDateInput(dt.toISOString().split("T")[0]);
        }
      }
    } catch {
      // ignore parsing error
    }
  };

  const handleEndDateChange = (newEnd: string) => {
    setEndDateInput(newEnd);
    if (!newEnd) return;
    try {
      const parts = newEnd.split("-");
      if (parts.length === 3) {
        const y = parseInt(parts[0], 10);
        const m = parseInt(parts[1], 10);
        const d = parseInt(parts[2], 10);
        if (!isNaN(y) && !isNaN(m) && !isNaN(d)) {
          const dt = new Date(Date.UTC(y, m - 1, d));
          dt.setUTCDate(dt.getUTCDate() + 1);
          dt.setUTCFullYear(dt.getUTCFullYear() - 1);
          setStartDateInput(dt.toISOString().split("T")[0]);
        }
      }
    } catch {
      // ignore parsing error
    }
  };

  const populateEditInputs = (tenure: TenureSpec) => {
    const cleanInitPlate =
      tenure.vehicle_no && !["UNPLATED", "N/A", "NA"].includes(tenure.vehicle_no.toUpperCase())
        ? tenure.vehicle_no
        : "";
    setVehicleNoInput(cleanInitPlate);
    setPlateChangeMode(cleanInitPlate ? "interchange" : "correction");
    setCarBrandInput(tenure.car_brand || "");
    setCustomerNameInput(tenure.customer_name || "");
    setIcNoInput(tenure.ic_no || "");
    setRoadTaxInput(String(tenure.road_tax));
    setIncludeRoadTaxInput(tenure.include_road_tax !== false);
    setRunnerFeeInput(String(tenure.runner_fee));
    setIncludeRunnerFeeInput(tenure.include_runner_fee !== false);
    setWindscreenInput(
      tenure.windscreen_target != null && tenure.windscreen_target > 0
        ? String(tenure.windscreen_target)
        : !tenure.windscreen_target_cleared && tenure.windscreen_auto_calc_amount
          ? String(tenure.windscreen_auto_calc_amount)
          : ""
    );
    setWindscreenTouched(false);
    setMotorDiscountPctInput(tenure.motor_discount_pct != null ? String(tenure.motor_discount_pct) : "0");
    setEngineCcInput(tenure.engine_cc || "");
    setEngineNoInput(tenure.engine_no || "");
    setChassisNoInput(tenure.chassis_no || "");
    setVehicleModelInput(tenure.vehicle_model || "");
    setVehicleTypeInput(tenure.vehicle_type || "Car");
    setOwnershipTypeInput(
      String(tenure.ownership_type || "").toLowerCase() === "company" ||
        ["CompanyCar", "CompanyMotorcycle", "Lorry", "EVCommercial"].includes(tenure.vehicle_type || "")
        ? "Company"
        : "Private"
    );
    setCoverageTypeInput(tenure.coverage_type_code || tenure.coverage_type || "Comprehensive");
    setManufactureYearInput(tenure.manufacture_year ? String(tenure.manufacture_year) : "");
    if (tenure.coverage_start_date) {
      setStartDateInput(tenure.coverage_start_date.split("T")[0]);
    }
    if (tenure.coverage_end_date) {
      setEndDateInput(tenure.coverage_end_date.split("T")[0]);
    }
  };

  const handleRefreshLedger = async () => {
    if (!tenureId) return;
    try {
      setRefreshingLedger(true);
      const res = await api<any>(`/comparison/${tenureId}/refresh-ledger`, {
        method: "POST",
      });
      setData(res);
      if (res.tenure) {
        populateEditInputs(res.tenure);
      }
    } catch (err: any) {
      triggerStatus("error", "Refresh Ledger Failed", err.message || String(err));
    } finally {
      setRefreshingLedger(false);
    }
  };

  const inFlightComparisonRef = useRef<Promise<void> | null>(null);
  const hasActiveEditFormRef = useRef(false);

  const fetchComparison = async (silent = false) => {
    if (inFlightComparisonRef.current) {
      return inFlightComparisonRef.current;
    }
    const task = (async () => {
      try {
        if (!silent) setLoading(true);
        setError(null);
        let json = await api<any>(`/comparison/${tenureId}`, {
          signal: AbortSignal.timeout(25000),
        });
        if (json?.needs_materialize || (Array.isArray(json?.entries) && json.entries.some((e: any) => !e?.id))) {
          try {
            json = await api<any>(`/comparison/${tenureId}/materialize`, {
              method: "POST",
              signal: AbortSignal.timeout(25000),
            });
          } catch {
            // Fall back to read-only projection if materialize call fails
          }
        }
        setData(json);
        if (!silent || !hasActiveEditFormRef.current) {
          populateEditInputs(json.tenure);
        }
      } catch (err: any) {
        if (!silent) {
          setError(err.message || "Failed to load comparison");
        }
      } finally {
        if (!silent) setLoading(false);
        inFlightComparisonRef.current = null;
      }
    })();
    inFlightComparisonRef.current = task;
    return task;
  };

  // NCD Entitlement & Previous Policy Edit State
  const [showNcdModal, setShowNcdModal] = useState(false);
  const [editCurrentNcd, setEditCurrentNcd] = useState<string>("");
  const [editNextNcd, setEditNextNcd] = useState<string>("");
  const [pastingPolicyText, setPastingPolicyText] = useState("");
  const [savingNcd, setSavingNcd] = useState(false);

  const handleOpenNcdModal = () => {
    if (data?.ncd) {
      setEditCurrentNcd(data.ncd.current != null ? String(data.ncd.current) : "");
      setEditNextNcd(data.ncd.next != null ? String(data.ncd.next) : "");
    }
    setPastingPolicyText("");
    setShowNcdModal(true);
  };

  const handleSaveNcd = async () => {
    if (!data?.tenure) return;
    try {
      setSavingNcd(true);
      const nextVal = editNextNcd.trim() !== "" ? parseFloat(editNextNcd) : null;
      if (nextVal !== null && (Number.isNaN(nextVal) || nextVal < 0 || nextVal > 100)) {
        triggerStatus("error", "Invalid NCD", "NCD percentage must be between 0% and 100%.");
        return;
      }

      await api(`/comparison/${data.tenure.id}/fixed-costs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          road_tax: data.tenure.road_tax,
          runner_fee: data.tenure.runner_fee,
          include_road_tax: data.tenure.include_road_tax !== false,
          include_runner_fee: data.tenure.include_runner_fee !== false,
          windscreen_target: data.tenure.windscreen_target,
          ncd_percentage: nextVal,
        }),
      });

      triggerStatus("success", "NCD Entitlement Updated", "This policy year's NCD was saved without altering other years.");
      setShowNcdModal(false);
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Failed to Save NCD", err.message || String(err));
    } finally {
      setSavingNcd(false);
    }
  };

  const handleResetNcdToPdf = async () => {
    if (!data?.tenure) return;
    try {
      setSavingNcd(true);
      await api(`/comparison/${data.tenure.id}/fixed-costs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          road_tax: data.tenure.road_tax,
          runner_fee: data.tenure.runner_fee,
          include_road_tax: data.tenure.include_road_tax !== false,
          include_runner_fee: data.tenure.include_runner_fee !== false,
          windscreen_target: data.tenure.windscreen_target,
          reset_ncd_to_pdf: true,
        }),
      });
      triggerStatus("success", "NCD Reset to PDF", "Restored this policy year's NCD from its uploaded PDF.");
      setShowNcdModal(false);
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Failed to Reset NCD", err.message || String(err));
    } finally {
      setSavingNcd(false);
    }
  };

  const searchParams = useSearchParams();
  const isFromUpload = searchParams.get("from_upload") === "true";
  const [isCompilingBatch, setIsCompilingBatch] = useState(isFromUpload);

  const hasActiveEditForm =
    editingFixedCosts ||
    isManualModalOpen ||
    isFastQuoteModalOpen ||
    showEditCovernoteModal ||
    Boolean(editingTimelineCard) ||
    showAdjustFeesModal ||
    showNcdModal ||
    Boolean(editingBasicFigureEntryId) ||
    Boolean(editingRankEntryId);
  hasActiveEditFormRef.current = hasActiveEditForm;

  const realtime = useRealtimeSync({
    scope: "comparison",
    resourceId: tenureId || "all",
    enabled: Boolean(tenureId),
    hasUnsavedChanges: hasActiveEditForm,
    observerOnly: isFollowing,
    onRemoteUpdate: async () => {
      await fetchComparison(true);
    },
  });

  useEffect(() => {
    if (!data?.tenure) return;
    reportActivity({
      page_kind: "comparison",
      page_label: "Comparison Workspace",
      resource_scope: "comparison",
      resource_id: data.tenure.id || tenureId || null,
      vehicle_no: data.tenure.vehicle_no || null,
      customer_name: data.tenure.customer_name || null,
      action_label: `${data.entries?.length || 0} insurer quote(s)`,
    });
  }, [data?.tenure?.id, data?.tenure?.vehicle_no, data?.tenure?.customer_name, data?.entries?.length, tenureId, reportActivity]);

  const undoHistory = useComparisonUndoHistory({
    tenureId,
    canEdit: realtime.canEdit,
    onAfterReplay: async () => {
      await fetchComparison(true);
    },
    triggerStatus: (type, title, message) => triggerStatus(type, title, message),
  });
  undoHistoryRef.current = undoHistory;

  useEffect(() => {
    const focusKey = editingFixedCosts
      ? "fixed_costs"
      : showEditCovernoteModal
        ? "covernote"
        : isManualModalOpen
          ? "action:upload_quote"
          : editingTimelineCard
            ? `timeline:${editingTimelineCard.tenure_id}`
            : editingEntry
              ? `entry:${editingEntry.id}`
              : null;
    realtime.reportFocus(focusKey);
  }, [
    editingFixedCosts,
    showEditCovernoteModal,
    isManualModalOpen,
    editingTimelineCard?.tenure_id,
    editingEntry?.id,
  ]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (!realtime.canEdit) return;
      const target = e.target as HTMLElement | null;
      if (target) {
        const tag = target.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable) {
          return;
        }
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) {
          void undoHistoryRef.current?.redo();
        } else {
          void undoHistoryRef.current?.undo();
        }
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        void undoHistoryRef.current?.redo();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [realtime.canEdit]);

  useEffect(() => {
    if (!tenureId) return;
    fetchComparison();
  }, [tenureId]);

  // Non-overlapping sequential polling for remaining background batch extractions
  useEffect(() => {
    if (!tenureId) return;
    const pendingJobs = data?.pending_jobs_count ?? 0;
    const shouldPoll = (isFromUpload && isCompilingBatch) || pendingJobs > 0;
    if (!shouldPoll) {
      if (isCompilingBatch && pendingJobs === 0) setIsCompilingBatch(false);
      return;
    }

    let cancelled = false;
    let count = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const scheduleNext = () => {
      if (cancelled || count >= 12) {
        if (!cancelled) setIsCompilingBatch(false);
        return;
      }
      timer = setTimeout(async () => {
        count++;
        await fetchComparison(true);
        scheduleNext();
      }, 4000);
    };

    scheduleNext();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [tenureId, isFromUpload, isCompilingBatch, data?.pending_jobs_count]);

  const handleSaveFixedCosts = async () => {
    const tPrev = data?.tenure;
    const prevPayload = tPrev
      ? {
          road_tax: tPrev.road_tax,
          runner_fee: tPrev.runner_fee,
          include_road_tax: tPrev.include_road_tax !== false,
          include_runner_fee: tPrev.include_runner_fee !== false,
          windscreen_target:
            tPrev.windscreen_target != null
              ? tPrev.windscreen_target
              : tPrev.windscreen_target_cleared
                ? 0
                : undefined,
          quotation_discount: 0,
          motor_discount_pct: Number(tPrev.motor_discount_pct || 0),
          coverage_start_date: tPrev.coverage_start_date || undefined,
          coverage_end_date: tPrev.coverage_end_date || undefined,
          customer_name: tPrev.customer_name || undefined,
          ic_no: tPrev.ic_no || undefined,
          vehicle_no: tPrev.vehicle_no || undefined,
          car_brand: tPrev.car_brand || undefined,
          engine_cc: String(tPrev.engine_cc ?? ""),
          engine_no: tPrev.engine_no || undefined,
          chassis_no: tPrev.chassis_no || undefined,
          vehicle_model: tPrev.vehicle_model || undefined,
          vehicle_type: tPrev.vehicle_type || undefined,
          ownership_type: tPrev.ownership_type || undefined,
          coverage_type: tPrev.coverage_type_code || tPrev.coverage_type || undefined,
          manufacture_year: tPrev.manufacture_year || undefined,
        }
      : null;
    const nextPayload = {
      road_tax: parseFloat(roadTaxInput) || 0,
      runner_fee: parseFloat(runnerFeeInput) || 0,
      include_road_tax: includeRoadTaxInput,
      include_runner_fee: includeRunnerFeeInput,
      windscreen_target:
        !windscreenTouched && tPrev?.windscreen_target == null && !tPrev?.windscreen_target_cleared
          ? undefined
          : windscreenInput.trim() === ""
            ? 0
            : parseFloat(windscreenInput) || 0,
      quotation_discount: 0,
      motor_discount_pct: Math.min(100, Math.max(0, parseFloat(motorDiscountPctInput) || 0)),
      coverage_start_date: startDateInput || undefined,
      coverage_end_date: endDateInput || undefined,
      customer_name: customerNameInput || undefined,
      ic_no: icNoInput || undefined,
      vehicle_no: vehicleNoInput.trim() ? vehicleNoInput.trim().toUpperCase() : "N/A",
      plate_change_mode: plateChangeMode,
      car_brand: carBrandInput.trim() || undefined,
      engine_cc: engineCcInput.trim(),
      engine_no: engineNoInput || undefined,
      chassis_no: chassisNoInput || undefined,
      vehicle_model: vehicleModelInput || undefined,
      vehicle_type: vehicleTypeInput || undefined,
      ownership_type: ownershipTypeInput || undefined,
      coverage_type: coverageTypeInput || undefined,
      manufacture_year: parseInt(manufactureYearInput, 10) || undefined,
    };
    try {
      setSavingFixedCosts(true);
      const updated = await api<any>(`/comparison/${tenureId}/fixed-costs`, {
        method: "POST",
        body: JSON.stringify(nextPayload),
      });
      setData(updated);
      populateEditInputs(updated.tenure);
      setEditingFixedCosts(false);
      if (prevPayload) {
        undoHistoryRef.current?.pushCommand({
          label: "Customer & Vehicle Ledger",
          undo: async () => {
            await api(`/comparison/${tenureId}/fixed-costs`, {
              method: "POST",
              body: JSON.stringify(prevPayload),
            });
          },
          redo: async () => {
            await api(`/comparison/${tenureId}/fixed-costs`, {
              method: "POST",
              body: JSON.stringify(nextPayload),
            });
          },
        });
      }
    } catch (err: any) {
      triggerStatus("error", "Update Details Failed", err.message || String(err));
    } finally {
      setSavingFixedCosts(false);
    }
  };

  const handleGenerateSingleQuote = async (entryId: string) => {
    try {
      setGeneratingQuoteEntryId(entryId);
      const res = await api<any>(`/comparison/${tenureId}/entry/${entryId}/generate-quote`, {
        method: "POST",
      });
      if (res?.pdf_url) {
        const downloadUrl = fileUrl(res.pdf_url);
        const link = document.createElement("a");
        link.href = downloadUrl;
        link.download = `${res.quotation_ref || "Quotation"}.pdf`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
      } else if (res?.session_id) {
        try {
          const versions = await api<any[]>(`/sessions/${res.session_id}/versions`);
          if (versions && versions.length > 0) {
            const latestVer = versions[0];
            const downloadUrl = fileUrl(`/versions/${latestVer.id}/pdf?download=true`);
            const link = document.createElement("a");
            link.href = downloadUrl;
            link.download = `${res.quotation_ref || "Quotation"}.pdf`;
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
          } else {
            handleOpenQuotationWorkspace(`/sessions/${res.session_id}/review`, true);
          }
        } catch {
          handleOpenQuotationWorkspace(`/sessions/${res.session_id}/review`, true);
        }
      }
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Generate Quotation Failed", err.message || String(err));
    } finally {
      setGeneratingQuoteEntryId(null);
    }
  };

  const handleRescanQuotes = async () => {
    try {
      setRescanningQuoteId(null);
      setRedetectingPolicySessionId(null);
      setOperationStatus(null);
      await deepRedetect.startComparisonRedetect(tenureId);
    } catch (err: any) {
      triggerStatus("error", "Re-detect Failed", err.message || String(err));
    }
  };

  const handleRedetectPolicySession = async (policySessionId: string) => {
    if (!policySessionId) return;
    try {
      setRescanningQuoteId(null);
      setRedetectingPolicySessionId(policySessionId);
      setOperationStatus(null);
      await deepRedetect.startComparisonRedetect(tenureId, policySessionId);
    } catch (err: any) {
      setRedetectingPolicySessionId(null);
      triggerStatus("error", "Policy Re-detect Failed", err.message || String(err));
    }
  };

  const handleConvertRefSession = async (sessionId: string) => {
    if (!sessionId) return;
    try {
      setBusyRefSessionId(sessionId);
      await api(`/comparison/${tenureId}/sessions/${sessionId}/convert-ref`, {
        method: "POST",
        body: JSON.stringify({ is_referred_case: false }),
      });
      await fetchComparison(true);
      toast("Moved Ref quotation into comparison columns.", "success");
    } catch (err: any) {
      toast(err?.message || "Failed to convert Ref quotation.", "error");
    } finally {
      setBusyRefSessionId(null);
    }
  };

  const handleMoveQuoteToRef = async (sessionId: string) => {
    if (!sessionId) return;
    try {
      setBusyRefSessionId(sessionId);
      await api(`/comparison/${tenureId}/sessions/${sessionId}/convert-ref`, {
        method: "POST",
        body: JSON.stringify({ is_referred_case: true }),
      });
      await fetchComparison(true);
      toast("Moved quotation to Referred Cases (Ref).", "success");
    } catch (err: any) {
      toast(err?.message || "Failed to move quotation to Ref.", "error");
    } finally {
      setBusyRefSessionId(null);
    }
  };

  const handleUploadPreviousPolicy = async (file: File) => {
    if (!file) return;
    try {
      setIsUploadingPrevPolicy(true);
      const formData = new FormData();
      formData.append("file", file);
      await api(`/comparison/${tenureId}/upload-previous-policy`, {
        method: "POST",
        body: formData,
      });
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Previous Policy Upload Failed", err.message || String(err));
    } finally {
      setIsUploadingPrevPolicy(false);
      if (prevPolicyFileInputRef.current) {
        prevPolicyFileInputRef.current.value = "";
      }
    }
  };

  const handleUploadTimelinePolicy = async (
    file: File,
    direction: "previous" | "future",
    targetTenureId?: string,
    targetYear?: number
  ) => {
    if (!file) return;
    try {
      setIsUploadingPrevPolicy(true);
      const formData = new FormData();
      formData.append("file", file);
      formData.append("direction", direction);
      if (targetTenureId) formData.append("target_tenure_id", targetTenureId);
      if (targetYear != null) formData.append("target_year", String(targetYear));
      await api(`/comparison/${tenureId}/upload-timeline-policy`, {
        method: "POST",
        body: formData,
      });
      toast(
        targetYear
          ? `Uploaded ${direction === "previous" ? "Previous" : "Future"} Policy (${targetYear})`
          : `Uploaded ${direction === "previous" ? "Earlier" : "Future"} Policy`,
        "warning"
      );
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Timeline Policy Upload Failed", err.message || String(err));
    } finally {
      setIsUploadingPrevPolicy(false);
    }
  };

  const handleGenerateAllQuotes = async () => {
    try {
      setGeneratingAllQuotes(true);
      await api(`/comparison/${tenureId}/generate-all-quotes`, {
        method: "POST",
      });
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Generate Quotations Failed", err.message || String(err));
    } finally {
      setGeneratingAllQuotes(false);
    }
  };

  const handleSaveEntry = async (payload: any) => {
    const updated = await api<any>(`/comparison/${tenureId}/entry`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setData(updated);
    if (payload.id && payload.company_name) {
      const cName = String(payload.company_name).trim();
      setActiveVersionsByCompany((prev) => ({
        ...prev,
        [cName]: [payload.id],
      }));
    }
  };

  const handleDeleteEntry = async (entryId: string, deleteAllVersions: boolean = true) => {
    const promptMsg = deleteAllVersions
      ? "Remove this underwriter and all its quotes from Comparison? Its uploaded quote(s) will move to Trash (recoverable), its To Quote slot on the Ledger will be cleared, and this action will be saved in the Change Log."
      : "Remove this quotation version from Comparison? Its uploaded quote will move to Trash (recoverable) and this action will be saved in the Change Log.";
    setConfirmDialog({
      open: true,
      title: deleteAllVersions ? "Remove Underwriter Column" : "Remove Quotation Version",
      description: promptMsg,
      confirmLabel: "Remove",
      variant: "danger",
      action: async () => {
        try {
          const updated = await api<any>(`/comparison/${tenureId}/entry/${entryId}?all_versions=${deleteAllVersions}`, {
            method: "DELETE",
          });
          setData(updated);
          setActiveVersionsByCompany((prev) => {
            const next = { ...prev };
            for (const [cName, ids] of Object.entries(next)) {
              next[cName] = ids.filter((id) => id !== entryId);
            }
            return next;
          });
          triggerStatus("success", "Removed", "Quotation moved to Trash and synced with Renewal Ledger & Change Log.");
        } catch (err: any) {
          triggerStatus("error", "Delete Failed", err.message || String(err));
        }
      },
    });
  };

  const handleCopyWhatsapp = async () => {
    try {
      const json = await api<{ status: string; teaser_text: string; is_confirmed?: boolean }>(
        `/comparison/${tenureId}/whatsapp-teaser`
      );
      await navigator.clipboard.writeText(json.teaser_text);
      if (typeof json.is_confirmed === "boolean") {
        setWhatsappConfirmed(json.is_confirmed);
      }
      setCopiedWhatsapp(true);
      setTimeout(() => setCopiedWhatsapp(false), 3000);
      if (tenureId) {
        api(`/comparison/${tenureId}/touch-activity`, { method: "POST" }).catch(() => {});
      }
    } catch (err: any) {
      triggerStatus("error", "Copy Summary Failed", err.message || String(err));
    }
  };

  const handleSelectWinner = async (entryId: string) => {
    try {
      setSelectingWinnerId(entryId);

      const target = data?.entries.find((e) => e.id === entryId);
      const isNowRecommended = !target?.is_recommended;

      // Optimistic update so UI toggles instantly
      setData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          entries: prev.entries.map((e) =>
            e.id === entryId ? { ...e, is_recommended: !e.is_recommended } : e
          ),
        };
      });

      await api<any>(`/comparison/${tenureId}/winner`, {
        method: "POST",
        signal: AbortSignal.timeout(25000),
        body: JSON.stringify({ entry_id: entryId }),
      });

      triggerStatus(
        "success",
        isNowRecommended ? "Winner Selected" : "Winner Cleared",
        isNowRecommended
          ? `${target?.company_name || "Underwriter"} designated as the recommended focus policy.`
          : "Winner designation cleared. Natural comparison preserved."
      );
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Winner Update Failed", err.message || "Could not update winner selection.");
      await fetchComparison(true);
    } finally {
      setSelectingWinnerId(null);
    }
  };

  const handleToggleHideEntry = async (entry: ComparisonEntry) => {
    try {
      const nextHidden = !entry.is_hidden;
      setData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          entries: prev.entries.map((e) => (e.id === entry.id ? { ...e, is_hidden: nextHidden } : e)),
        };
      });
      await api(`/comparison/${tenureId}/entries/${entry.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_hidden: nextHidden }),
      });
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Update Visibility Failed", err.message || String(err));
      await fetchComparison(true);
    }
  };

  const handleSetManualRank = async (entry: ComparisonEntry, rankVal: number | null) => {
    try {
      setData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          entries: prev.entries.map((e) => (e.id === entry.id ? { ...e, manual_rank: rankVal } : e)),
        };
      });
      await api(`/comparison/${tenureId}/entries/${entry.id}`, {
        method: "PATCH",
        body: JSON.stringify({ manual_rank: rankVal }),
      });
      await fetchComparison(true);
      triggerStatus("info", "Rank Override Updated", `Manual rank set to #${rankVal || "Auto"} for ${entry.company_name}.`);
    } catch (err: any) {
      triggerStatus("error", "Rank Update Failed", err.message || String(err));
      await fetchComparison(true);
    }
  };

  const handleRerank = async () => {
    try {
      setReranking(true);
      triggerStatus(
        "loading",
        "Re-ranking Quotes",
        "Evaluating natural pricing hierarchy and manual rank overrides...",
        "Ordering columns..."
      );
      await api(`/comparison/${tenureId}/rerank`, { method: "POST" });
      await fetchComparison(true);
      triggerStatus(
        "success",
        "Re-ranking Complete",
        "Quotation ranking hierarchy recalculated and updated."
      );
    } catch (err: any) {
      triggerStatus("error", "Re-ranking Failed", err.message || String(err));
    } finally {
      setReranking(false);
    }
  };

  const handleResolveDuplicate = async (duplicateSessionId: string, action: "replace" | "keep" | "remove") => {
    try {
      setResolvingDuplicateId(duplicateSessionId);
      await api(`/comparison/${tenureId}/duplicates/${duplicateSessionId}/resolve`, {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Duplicate Resolution Failed", err.message || String(err));
    } finally {
      setResolvingDuplicateId(null);
    }
  };

  // Decode Malaysian IC Date of Birth
  const decodedIc = useMemo(() => {
    return decodeMalaysianIC(data?.tenure?.ic_no);
  }, [data?.tenure?.ic_no]);

  const hiddenCount = useMemo(() => {
    return (data?.entries || []).filter((e) => e.is_hidden).length;
  }, [data?.entries]);

  // Group quotes by underwriter company name & Ref status for nested quotations
  const companyGroups = useMemo(() => {
    const quoteEntries = (data?.entries || []).filter((e) => showHiddenCards || !e.is_hidden);
    const map = new Map<
      string,
      {
        groupKey: string;
        companyName: string;
        companyId: string | null;
        entries: ComparisonEntry[];
        hasWinner: boolean;
        isRef: boolean;
      }
    >();
    for (const entry of quoteEntries) {
      const baseName = (entry.company_name || "Unknown Insurer").trim();
      const isRef = Boolean(entry.is_referred_case);
      const groupKey = isRef ? `${baseName}::REF` : baseName;
      if (!map.has(groupKey)) {
        map.set(groupKey, {
          groupKey,
          companyName: baseName,
          companyId: entry.company_id,
          entries: [],
          hasWinner: false,
          isRef,
        });
      }
      const grp = map.get(groupKey)!;
      grp.entries.push(entry);
      if (entry.is_recommended) {
        grp.hasWinner = true;
      }
    }
    const allGroups = Array.from(map.values());
    allGroups.sort((a, b) => Number(a.isRef) - Number(b.isRef));
    return allGroups;
  }, [data?.entries, showHiddenCards]);

  // Helper to get active entry IDs for a company group (single column per insurer, latest version or winner by default)
  const getActiveEntryIdsForGroup = (group: { groupKey: string; companyName: string; entries: ComparisonEntry[] }): string[] => {
    const customIds = activeVersionsByCompany[group.groupKey] ?? activeVersionsByCompany[group.companyName];
    if (customIds && customIds.length > 0) {
      const found = group.entries.find((e) => e.id === customIds[0]);
      if (found) return [found.id];
    }
    const winner = group.entries.find((e) => e.is_recommended);
    if (winner) return [winner.id];
    const sortedByVer = [...group.entries].sort((a, b) => (b.version || 0) - (a.version || 0));
    return sortedByVer[0] ? [sortedByVer[0].id] : [];
  };

  // Quotation cards strictly visible in the UI viewport
  const visibleDisplayEntries = useMemo(() => {
    const list: ComparisonEntry[] = [];
    for (const group of companyGroups) {
      const activeIds = getActiveEntryIdsForGroup(group);
      for (const e of group.entries) {
        if (activeIds.includes(e.id) && (showHiddenCards || !e.is_hidden)) {
          list.push(e);
        }
      }
    }
    return list;
  }, [companyGroups, activeVersionsByCompany, splitModeByCompany, showHiddenCards]);

  // Strict dynamic ranking computed among cards currently visible in the UI
  // Honors manual_rank overrides first, then authoritative backend/AI rank, then total_payable
  const visibleRanksMap = useMemo(() => {
    const sorted = [...visibleDisplayEntries].sort((a, b) => {
      if (a.manual_rank != null && b.manual_rank != null) return a.manual_rank - b.manual_rank;
      if (a.manual_rank != null) return -1;
      if (b.manual_rank != null) return 1;
      if (a.rank != null && b.rank != null && a.rank !== b.rank) return a.rank - b.rank;
      return (a.total_payable || 0) - (b.total_payable || 0);
    });

    const map: Record<string, number> = {};
    sorted.forEach((item, index) => {
      map[item.id] = index + 1;
    });
    return map;
  }, [visibleDisplayEntries]);

  // Snapshot cards strictly bound to visible cards and visible ranks
  const snapshotVisibleCards = useMemo(() => {
    return [...visibleDisplayEntries].sort((a, b) => {
      const rankA = visibleRanksMap[a.id] || 999;
      const rankB = visibleRanksMap[b.id] || 999;
      return rankA - rankB;
    });
  }, [visibleDisplayEntries, visibleRanksMap]);

  // Active winning quotation dynamically feeding Current Policy section
  const currentPolicyWinner = useMemo(() => {
    return (
      (data?.entries || []).find((e) => e.is_recommended) ||
      visibleDisplayEntries.find((e) => visibleRanksMap[e.id] === 1) ||
      visibleDisplayEntries[0] ||
      null
    );
  }, [data?.entries, visibleDisplayEntries, visibleRanksMap]);

  const activeWinnerPeriod = useMemo(() => {
    if (data?.covernote_policy?.coverage_period_formatted) {
      return data.covernote_policy.coverage_period_formatted;
    }
    if (data?.covernote_policy?.coverage_start_date) {
      const s = formatMalaysiaDate(data.covernote_policy.coverage_start_date);
      const e = data.covernote_policy.coverage_end_date
        ? formatMalaysiaDate(data.covernote_policy.coverage_end_date)
        : "";
      return e ? `${s} - ${e}` : s;
    }
    if (currentPolicyWinner?.coverage_period_formatted) {
      return currentPolicyWinner.coverage_period_formatted;
    }
    if (currentPolicyWinner?.coverage_start_date) {
      const s = formatMalaysiaDate(currentPolicyWinner.coverage_start_date);
      const e = currentPolicyWinner.coverage_end_date
        ? formatMalaysiaDate(currentPolicyWinner.coverage_end_date)
        : "";
      return e ? `${s} - ${e}` : s;
    }
    return data?.tenure?.coverage_period_formatted || "—";
  }, [data?.covernote_policy, currentPolicyWinner, data?.tenure?.coverage_period_formatted]);

  if (loading && !data) {
    return (
      <div className="flex h-96 flex-col items-center justify-center gap-3">
        <div className="size-8 animate-spin rounded-full border-2 border-[#1b1717] border-t-transparent" />
        <p className="text-sm font-semibold text-[#6e6e73]">Compiling Marketing Comparison Matrix...</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-center">
        <p className="text-sm font-semibold text-rose-700">{error || "Failed to load comparison"}</p>
        <Button variant="secondary" size="sm" onClick={() => fetchComparison()} className="mt-3">
          Retry
        </Button>
      </div>
    );
  }

  const { tenure, entries, previous_policy, recommended_sum_insured, ncd } = data;
  const winnerEntries = entries.filter((e) => e.is_recommended);
  const hasWinners = winnerEntries.length > 0;

  const companyAddonCatalogs = data.company_addon_catalogs || {};
  const tenureAddonConfig = data.tenure_addon_config || {};
  const hasAnyBundles = Object.values(companyAddonCatalogs).some(
    (c) => (c?.bundles?.length ?? 0) > 0
  );
  const showBundleRow = Boolean(tenureAddonConfig.show_bundle_row);

  const getCompanyCatalogFor = (companyId?: string | null, companyName?: string | null): CompanyAddonCatalog | null => {
    if (companyId && companyAddonCatalogs[companyId]) {
      return companyAddonCatalogs[companyId];
    }
    const cleanName = String(companyName || "").trim().toLowerCase();
    if (!cleanName) return null;
    for (const cat of Object.values(companyAddonCatalogs)) {
      if (cat?.company_code && cat.company_code.toLowerCase() === cleanName) {
        return cat;
      }
    }
    return null;
  };

  const handleUpdateAddonConfig = async (patch: Record<string, any>) => {
    try {
      const updated = await api<any>(`/comparison/${tenureId}/addon-config`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      });
      setData(updated);
    } catch (err: any) {
      triggerStatus("error", "Add-on Config Error", err?.message || String(err));
      throw err;
    }
  };

  const handleSaveRecommendedSumInsured = async (payload: {
    single_amount?: string | null;
    by_insurer?: Record<string, string | null>;
  }) => {
    const res = await api<{
      tenure_id: string;
      manual_recommended_sum_insured: ManualRecommendedSumInsured;
    }>(`/tenures/${tenureId}/recommended-sum-insured`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    setData((prev) =>
      prev
        ? {
            ...prev,
            manual_recommended_sum_insured: res.manual_recommended_sum_insured,
          }
        : prev
    );
    toast("Recommended Sum Insured saved", "success");
  };

  const handleInlinePatchEntry = async (entry: ComparisonEntry, patch: Record<string, any>) => {
    const inv = buildEntryInversePatch(entry, patch);
    try {
      const res = await api<any>(`/comparison/${tenureId}/entries/${entry.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          ...patch,
          expected_version: entry.version ?? 1,
        }),
      });
      setData((prev) => {
        if (!prev) return prev;
        const nextEntries = prev.entries.map((e) =>
          e.id === entry.id
            ? {
                ...e,
                sum_insured: res.sum_insured !== undefined ? res.sum_insured : e.sum_insured,
                motor_premium: res.motor_premium !== undefined ? res.motor_premium : e.motor_premium,
                exact_motor_premium: res.motor_premium !== undefined ? res.motor_premium : e.exact_motor_premium,
                total_payable: res.total_payable !== undefined ? res.total_payable : e.total_payable,
                exact_total_payable: res.total_payable !== undefined ? res.total_payable : e.exact_total_payable,
                rate_percentage: res.rate_percentage !== undefined ? res.rate_percentage : e.rate_percentage,
                agreed_value: res.agreed_value !== undefined ? res.agreed_value : e.agreed_value,
                valuation_type: res.valuation_type !== undefined ? res.valuation_type : e.valuation_type,
                waiver_betterment: res.waiver_betterment !== undefined ? res.waiver_betterment : e.waiver_betterment,
                betterment_rate: res.betterment_rate !== undefined ? res.betterment_rate : e.betterment_rate,
                betterment_display: res.betterment_display !== undefined ? res.betterment_display : e.betterment_display,
                betterment_is_auto: res.betterment_is_auto !== undefined ? res.betterment_is_auto : e.betterment_is_auto,
                towing_limit: res.towing_limit ?? e.towing_limit,
                towing_km: res.towing_km ?? e.towing_km,
                special_perils: res.special_perils !== undefined ? res.special_perils : e.special_perils,
                llp: res.llp !== undefined ? res.llp : e.llp,
                llop: res.llop !== undefined ? res.llop : e.llop,
                llp_llop: res.llp_llop !== undefined ? res.llp_llop : e.llp_llop,
                extra_addons: res.extra_addons !== undefined ? res.extra_addons : e.extra_addons,
                selected_bundle: res.selected_bundle !== undefined ? res.selected_bundle : e.selected_bundle,
                excess: res.excess !== undefined ? res.excess : e.excess,
                windscreen_sum_insured:
                  res.windscreen_sum_insured !== undefined ? res.windscreen_sum_insured : e.windscreen_sum_insured,
                notes: res.notes !== undefined ? res.notes : e.notes,
                is_manual: res.is_manual ?? e.is_manual,
                manual_overrides: res.manual_overrides ?? e.manual_overrides,
                review_flags: res.review_flags !== undefined ? res.review_flags : e.review_flags,
                redetect_conflicts:
                  res.redetect_conflicts !== undefined ? res.redetect_conflicts : e.redetect_conflicts,
                version: res.version ?? (e.version || 1) + 1,
                rank: res.rank ?? e.rank,
              }
            : e
        );
        const catalog = prev.dynamic_addon_catalog || [];
        const pinnedSet = new Set(prev.tenure_addon_config?.pinned_keys || []);
        const hiddenSet = new Set(prev.tenure_addon_config?.hidden_keys || []);
        const nextActiveAddons =
          catalog.length > 0
            ? catalog.filter(
                (def) =>
                  !hiddenSet.has(def.key) &&
                  (pinnedSet.has(def.key) ||
                    nextEntries.some((en) => en.extra_addons?.[def.key] === "Yes") ||
                    prev.covernote_policy?.extra_addons?.[def.key] === "Yes")
              )
            : prev.active_dynamic_addons;
        return {
          ...prev,
          entries: nextEntries,
          active_dynamic_addons: nextActiveAddons,
        };
      });
      if (Object.keys(inv).length > 0) {
        const cleanRedo: Record<string, any> = {};
        for (const k of Object.keys(patch)) {
          if (k !== "expected_version") cleanRedo[k] = patch[k];
        }
        undoHistoryRef.current?.pushCommand({
          label: `Edit ${formatShortInsurerName(entry.company_name)}`,
          undo: async () => {
            await api(`/comparison/${tenureId}/entries/${entry.id}`, {
              method: "PATCH",
              body: JSON.stringify(inv),
            });
          },
          redo: async () => {
            await api(`/comparison/${tenureId}/entries/${entry.id}`, {
              method: "PATCH",
              body: JSON.stringify(cleanRedo),
            });
          },
        });
      }
      if (
        patch.motor_premium !== undefined ||
        patch.sum_insured !== undefined ||
        patch.windscreen_sum_insured !== undefined ||
        patch.extra_addons !== undefined ||
        patch.selected_bundle !== undefined ||
        patch.clear_selected_bundle !== undefined ||
        patch.waiver_betterment !== undefined ||
        patch.betterment_rate !== undefined ||
        patch.betterment_mode !== undefined ||
        patch.clear_override_field !== undefined
      ) {
        void fetchComparison(true);
      }
    } catch (err: any) {
      if (String(err?.message || "").includes("409") || String(err?.message || "").toLowerCase().includes("conflict")) {
        triggerStatus("error", "Version Conflict", "This card was updated in another tab. Refreshing latest data...");
        await fetchComparison(true);
      }
      throw err;
    }
  };

  const isReadOnly = !realtime.canEdit;

  const totalSubgridRows =
    21 +
    (showBundleRow ? 1 : 0) +
    (data?.active_dynamic_addons?.length || 0) +
    (!isReadOnly ? 1 : 0);

  const handleUpsertQuoteTask = async (
    companyId: string,
    payload: { assigned_user_id?: string | null; status?: "pending" | "uploaded" | "skipped" }
  ) => {
    if (!tenureId) return;
    setBusyQuoteTaskCompanyId(companyId);
    try {
      await api(`/tenures/${tenureId}/quote-tasks`, {
        method: "POST",
        body: JSON.stringify({ company_id: companyId, ...payload }),
      });
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Quote Slot Update Failed", err?.message || String(err));
    } finally {
      setBusyQuoteTaskCompanyId(null);
    }
  };

  const handleSkipQuoteTask = async (companyId: string) => {
    await handleUpsertQuoteTask(companyId, { status: "skipped" });
  };

  const handleSaveInsurerRemark = async (
    target: { companyId?: string | null; entryId?: string | null },
    remark: string | null
  ) => {
    if (!tenureId) return;
    const busyKey = target.companyId || target.entryId || null;
    if (busyKey) setBusyQuoteTaskCompanyId(busyKey);
    try {
      await api(`/comparison/${tenureId}/insurer-remark`, {
        method: "PATCH",
        body: JSON.stringify({
          company_id: target.companyId || null,
          entry_id: target.entryId || null,
          remark,
        }),
      });
      await fetchComparison(true);
    } catch (err: any) {
      triggerStatus("error", "Remark Save Failed", err?.message || String(err));
      throw err;
    } finally {
      if (busyKey) setBusyQuoteTaskCompanyId(null);
    }
  };

  const renderUnderwriterCard = (
    entry: ComparisonEntry,
    group: {
      groupKey: string;
      companyName: string;
      companyId: string | null;
      entries: ComparisonEntry[];
      hasWinner: boolean;
      isRef: boolean;
    },
    activeIds: string[]
  ) => {
    return (
      <UnderwriterQuoteCard
        key={entry.id}
        entry={entry}
        group={group}
        activeIds={activeIds}
        isViewingPdf={activePdfSession?.sessionId === entry.session_id}
        isSpotlighted={spotlightEntryId === entry.id}
        visibleRanksMap={visibleRanksMap}
        visibleDisplayEntriesCount={visibleDisplayEntries.length}
        editingRankEntryId={editingRankEntryId}
        tenure={tenure}
        selectingWinnerId={selectingWinnerId}
        promotingEntryId={promotingEntryId}
        rescanningQuoteId={rescanningQuoteId}
        isRescanning={isRescanning}
        isReadOnly={isReadOnly}
        remoteFocus={realtime.primaryEditor?.field ?? null}
        remoteEditorName={realtime.primaryEditor?.user_name || realtime.primaryEditor?.user_email || realtime.lockOwnerName}
        recentChanges={realtime.recentChanges}
        onHoverFocus={realtime.canEdit ? realtime.reportHoverFocus : undefined}
        onToggleHideEntry={handleToggleHideEntry}
        onSetManualRank={handleSetManualRank}
        onSetEditingRankEntryId={setEditingRankEntryId}
        onSelectActiveVersion={(groupKey, id) => {
          setActiveVersionsByCompany((prev) => ({
            ...prev,
            [groupKey]: [id],
          }));
        }}
        onViewPdf={(session) => setActivePdfSession(session)}
        onRescanQuote={async (quoteEntry) => {
          try {
            setOperationStatus(null);
            setRescanningQuoteId(quoteEntry.id);
            await deepRedetect.startComparisonRedetect(tenureId, quoteEntry.session_id || null);
          } catch (err: any) {
            setRescanningQuoteId(null);
            triggerStatus("error", "Re-detect Failed", err.message || String(err));
          }
        }}
        onSelectWinner={handleSelectWinner}
        onEditEntry={(quoteEntry) => {
          setEditingEntry(quoteEntry);
          setIsManualModalOpen(true);
        }}
        onPatchEntryField={isReadOnly ? undefined : handleInlinePatchEntry}
        onSaveInsurerRemark={
          isReadOnly
            ? undefined
            : (quoteEntry, nextRemark) =>
                handleSaveInsurerRemark(
                  { companyId: quoteEntry.company_id, entryId: quoteEntry.id },
                  nextRemark
                )
        }
        onOpenWorkspace={handleOpenQuotationWorkspace}
        onMoveToRef={isReadOnly ? undefined : handleMoveQuoteToRef}
        onConvertFromRef={isReadOnly ? undefined : handleConvertRefSession}
        movingToRefSessionId={busyRefSessionId}
        onPromoteToCovernote={handlePromoteToCovernote}
        onDeleteEntry={handleDeleteEntry}
        roundingMode={roundingMode}
        activeDynamicAddons={data?.active_dynamic_addons}
        dynamicAddonCatalog={data?.dynamic_addon_catalog}
        companyCatalog={getCompanyCatalogFor(entry.company_id || group.companyId, entry.company_name || group.companyName)}
        tenureAddonConfig={tenureAddonConfig}
        showBundleRow={showBundleRow}
        hasAnyBundles={hasAnyBundles}
        onUpdateAddonConfig={isReadOnly ? undefined : handleUpdateAddonConfig}
        subgridRowCount={totalSubgridRows}
      />
    );
  };

  return (
    <div className="flex gap-4 items-start relative w-full">
      <div className="flex-1 min-w-0 space-y-6 pb-12 overflow-x-hidden print:overflow-visible">
        {/* Print-Only Executive Comparison Header */}
        <div className="hidden print:block mb-6 border-b-2 border-[#1b1717] pb-4 space-y-4">
          <div className="relative flex items-center justify-between">
            <div className="flex items-center">
              <img src="/assets/brand/logo-black.png" alt="Risklocker" className="h-9 w-auto object-contain" />
            </div>
            <div className="absolute left-1/2 -translate-x-1/2 text-center pointer-events-none">
              <h1 className="text-xl font-black tracking-tight text-[#1b1717] uppercase">
                MOTOR QUOTATION COMPARISON
              </h1>
            </div>
            <div className="text-right">
              <div className="inline-block bg-[#f5f5f7] border border-[#e5e5ea] px-3.5 py-1 rounded-lg">
                <span className="font-mono font-bold text-base text-[#1b1717]">
                  {tenure.is_plate_undetected || tenure.vehicle_no === "N/A"
                    ? `N/A · Chassis: ${tenure.chassis_no || "N/A"}`
                    : (tenure.vehicle_no || tenure.chassis_no || "Unregistered Vehicle")}
                </span>
              </div>
            </div>
          </div>
          <div className="flex items-end justify-between text-xs pt-1">
            <div className="space-y-0.5">
              <p className="text-xs font-semibold text-[#454545]">
                Commercial General Insurance
              </p>
              <p className="text-[11px] text-[#6e6e73]">
                Your Shield Against The Unexpected
              </p>
              <p className="text-xs text-[#454545]">
                Coverage Period :{" "}
                <span className="font-mono font-bold text-[#1b1717]">{activeWinnerPeriod}</span>
              </p>
            </div>
            <div className="text-right space-y-0.5">
              <p className="font-bold text-xs text-[#1b1717]">{tenure.customer_name} {tenure.ic_no ? `(${tenure.ic_no})` : ""}</p>
              <p className="text-[11px] text-[#6e6e73]">
                {[tenure.vehicle_model, formatVehicleCapacity(tenure.engine_cc, tenure.vehicle_type)].filter(Boolean).join(" · ")}
              </p>
              <p className="text-[11px] font-semibold text-[#454545]">
                Roadtax and Runner fee :{" "}
                <span className="font-mono font-bold text-[#1b1717]">
                  {tenure.include_road_tax === false && tenure.include_runner_fee === false
                    ? "Excluded"
                    : `RM ${(
                      (tenure.include_road_tax !== false ? tenure.road_tax : 0) +
                      (tenure.include_runner_fee !== false ? tenure.runner_fee : 0)
                    ).toFixed(2)}`}
                </span>
              </p>
            </div>
          </div>
        </div>

        {/* Live Batch Extraction Notification Banner */}
        <RealtimePresenceBanner
          connected={realtime.connected}
          syncMode={realtime.syncMode}
          otherEditors={realtime.otherEditors}
          primaryEditor={realtime.primaryEditor}
          isPrimaryEditor={realtime.isPrimaryEditor}
          canEdit={realtime.canEdit}
          lockOwnerName={realtime.lockOwnerName}
          pendingLockRequests={realtime.pendingLockRequests}
          currentUserId={user?.id ?? null}
          isDevAdmin={user?.role === "dev"}
          pendingUpdate={realtime.pendingUpdate}
          onRefreshNow={() => void realtime.refreshNow()}
          onDismissPending={realtime.dismissPendingUpdate}
          onTransferControl={realtime.transferControl}
          onRequestControl={realtime.requestControl}
          onDismissLockRequest={realtime.dismissLockRequest}
          onForceTakeover={realtime.forceTakeover}
          observerOnly={isFollowing}
          className="no-print print:hidden"
        />
        {isCompilingBatch && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 flex items-center justify-between text-xs text-amber-900 font-medium no-print print:hidden">
            <span className="flex items-center gap-2">
              <CircleNotch size={16} className="animate-spin text-amber-700" />
              Scanning and compiling quotations for this vehicle... newly completed quotes will appear automatically.
            </span>
            <span className="text-[11px] text-amber-700 font-bold bg-amber-100/70 border border-amber-200 px-2 py-0.5 rounded">
              {entries.length} quote(s) compiled
            </span>
          </div>
        )}

        {/* 3-Stage Action Stepper Bar */}
        <div id="tour-stepper" className="rounded-2xl border border-[#e5e5ea] bg-white p-3 shadow-xs no-print print:hidden">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
            {/* Stage 1: Compare Underwriters */}
            <div className="flex items-center gap-3 p-3 rounded-xl bg-[#f5f5f7]">
              <span className="size-6 rounded-full bg-[#1b1717] text-white font-bold flex items-center justify-center text-xs shrink-0">
                1
              </span>
              <div className="min-w-0">
                <span className="font-bold text-[#1b1717] block truncate text-xs">Compare Underwriters</span>
                <span className="text-[11px] text-[#6e6e73] block truncate">
                  {entries.length} quote(s) compiled · Review terms &amp; benefits
                </span>
              </div>
            </div>

            {/* Stage 2: Select Recommendation(s) */}
            <div className={`flex items-center gap-3 p-3 rounded-xl transition-colors ${hasWinners ? "bg-emerald-50 border border-emerald-200" : "bg-[#f5f5f7]"}`}>
              <span className={`size-6 rounded-full font-bold flex items-center justify-center text-xs shrink-0 ${hasWinners ? "bg-emerald-600 text-white" : "bg-[#e5e5ea] text-[#454545]"}`}>
                2
              </span>
              <div className="min-w-0">
                <span className={`font-bold block truncate text-xs ${hasWinners ? "text-emerald-950" : "text-[#454545]"}`}>
                  {winnerEntries.length === 0
                    ? "Select Recommendation(s)"
                    : winnerEntries.length === 1
                      ? `Recommended: ${formatShortInsurerName(winnerEntries[0].company_name)}`
                      : `${winnerEntries.length} Recommendations Selected ★`}
                </span>
                <span className="text-[11px] text-[#6e6e73] block truncate">
                  {winnerEntries.length === 0
                    ? "Click any quote to recommend"
                    : winnerEntries.map((w) => formatShortInsurerName(w.company_name)).join(", ")}
                </span>
              </div>
            </div>

            {/* Stage 3: Review & Issue Quotation */}
            <div className={`flex items-center justify-between p-3 rounded-xl transition-colors ${hasWinners ? "bg-rose-50 border border-rose-200" : "bg-[#f5f5f7]"}`}>
              <div className="flex items-center gap-3 min-w-0">
                <span className={`size-6 rounded-full font-bold flex items-center justify-center text-xs shrink-0 ${hasWinners ? "bg-[#ed1c24] text-white" : "bg-[#e5e5ea] text-[#454545]"}`}>
                  3
                </span>
                <div className="min-w-0">
                  <span className="font-bold text-[#1b1717] block truncate text-xs">
                    {winnerEntries.length > 1
                      ? `Issue ${winnerEntries.length} Quotations`
                      : winnerEntries.length === 1
                        ? `Issue ${formatShortInsurerName(winnerEntries[0].company_name)} Quotation`
                        : "Review & Issue Quotation"}
                  </span>
                  <span className="text-[11px] text-[#6e6e73] block truncate">
                    {winnerEntries.length === 0
                      ? "Select recommendation first"
                      : "Client-ready quotation ready to build"}
                  </span>
                </div>
              </div>

              {/* Direct Links for Selected Winners */}
              {winnerEntries.length === 1 && winnerEntries[0].session_id && (
                <Link
                  href={`/sessions/${winnerEntries[0].session_id}/review` as Route}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => {
                    e.preventDefault();
                    handleOpenQuotationWorkspace(`/sessions/${winnerEntries[0].session_id}/review`, true);
                  }}
                  className="inline-flex items-center gap-1.5 text-xs font-bold text-[#ed1c24] hover:text-[#c4171e] px-3 py-1.5 rounded-lg bg-white shadow-xs border border-rose-200 shrink-0 transition-colors hover:bg-rose-50"
                >
                  <span>Open Quote</span>
                  <ArrowRight size={13} weight="bold" />
                </Link>
              )}

              {winnerEntries.length > 1 && (
                <div className="flex items-center gap-1.5 shrink-0">
                  {winnerEntries.map((w) =>
                    w.session_id ? (
                      <Link
                        key={w.id}
                        href={`/sessions/${w.session_id}/review` as Route}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => {
                          e.preventDefault();
                          handleOpenQuotationWorkspace(`/sessions/${w.session_id}/review`, true);
                        }}
                        title={`Open ${w.company_name} quote review`}
                        className="inline-flex items-center gap-1 text-[11px] font-bold text-[#ed1c24] hover:text-[#c4171e] px-2 py-1 rounded-md bg-white shadow-2xs border border-rose-200 transition-colors hover:bg-rose-50"
                      >
                        <span>{formatShortInsurerName(w.company_name)}</span>
                        <ArrowRight size={10} weight="bold" />
                      </Link>
                    ) : null
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Extraction Needs-Review Bar (across Vehicle Ledger & Underwriter Quote Cards) */}
        {(() => {
          const ledgerFlags = Object.entries(tenure.review_flags || {}).filter(([, v]) => Boolean(v));
          const cardFlags = visibleDisplayEntries.flatMap((entry) =>
            Object.entries(entry.review_flags || {})
              .filter(([k, v]) => !k.startsWith("_") && Boolean(v))
              .map(([fieldKey, reason]) => ({ entry, fieldKey, reason }))
          );
          const totalFlags = ledgerFlags.length + cardFlags.length;
          if (totalFlags === 0) return null;
          return (
            <div
              role="region"
              aria-label="Comparison items needing verification"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 shadow-2xs no-print print:hidden"
            >
              <div className="flex flex-wrap items-center gap-2 text-xs text-amber-950">
                <span className="inline-flex items-center gap-1 rounded bg-amber-200/80 px-2 py-0.5 font-bold text-amber-950 shrink-0">
                  <WarningCircle size={14} weight="fill" className="text-amber-700" />
                  Needs Review ({totalFlags})
                </span>
                {ledgerFlags.map(([fieldKey, reason]) => (
                  <button
                    key={`ledger:${fieldKey}`}
                    type="button"
                    onClick={() => {
                      setEditingFixedCosts(true);
                      document.getElementById("tour-customer-ledger")?.scrollIntoView({ behavior: "smooth", block: "center" });
                    }}
                    title={reason}
                    className="inline-flex items-center gap-1 rounded border border-amber-300 bg-white px-2 py-0.5 text-[11px] font-medium text-amber-950 hover:bg-amber-100 cursor-pointer"
                  >
                    <span className="font-semibold">Vehicle {fieldKey.replace(/_/g, " ")}</span>
                    <span className="text-amber-700 font-bold">Fix</span>
                  </button>
                ))}
                {cardFlags.map(({ entry, fieldKey, reason }) => (
                  <span
                    key={`entry:${entry.id}:${fieldKey}`}
                    title={reason}
                    className="inline-flex items-center gap-1 rounded border border-amber-300 bg-white px-2 py-0.5 text-[11px] font-medium text-amber-950"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        document.getElementById(`comparison-entry-${entry.id}`)?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
                      }}
                      className="hover:underline text-left cursor-pointer"
                    >
                      <span className="font-semibold">{formatShortInsurerName(entry.company_name)}</span>
                      <span className="text-neutral-500"> · {fieldKey.replace(/_/g, " ")}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleInlinePatchEntry(entry, { confirm_review_fields: [fieldKey] })}
                      className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-bold text-white hover:bg-emerald-700 cursor-pointer"
                      title={`Confirm ${fieldKey} for ${entry.company_name}`}
                    >
                      ✓ Confirm
                    </button>
                  </span>
                ))}
              </div>
            </div>
          );
        })()}

        {/* Disqualified Documents Due to Plate Mismatch Banner */}
        {data.disqualified_documents && data.disqualified_documents.length > 0 && (
          <div className="rounded-2xl border border-rose-300 bg-rose-50 p-4 text-xs text-rose-950 shadow-xs flex items-start justify-between gap-3 no-print print:hidden">
            <div className="space-y-1">
              <p className="font-bold flex items-center gap-1.5 text-rose-900">
                <WarningCircle size={16} weight="bold" className="text-rose-600" />
                {data.disqualified_documents.length} Uploaded File(s) Disqualified Due to Plate Mismatch
              </p>
              <p className="text-rose-800 leading-relaxed">
                The following file(s) did not match target vehicle plate{" "}
                <strong className="font-mono font-bold text-rose-950">{tenure.vehicle_no}</strong> and were routed out of this matrix to prevent cross-vehicle rate contamination:
              </p>
              <div className="flex flex-wrap gap-2 pt-1 font-mono text-[11px]">
                {data.disqualified_documents.map((doc, idx) => (
                  <span
                    key={idx}
                    className="px-2 py-1 bg-white rounded border border-rose-200 text-rose-900 font-semibold shadow-2xs"
                  >
                    {doc.file_name} → Plate: <span className="font-bold">{doc.plate_detected || doc.extracted_plate || "UNKNOWN"}</span> ({doc.company_name || "Underwriter"})
                  </span>
                ))}
              </div>
            </div>
            <span className="text-[10px] font-bold uppercase tracking-wider text-rose-800 bg-rose-200/70 px-2 py-1 rounded shrink-0">
              Disqualified
            </span>
          </div>
        )}

        {/* Top-Level Session Timeline Ribbon */}
        {data.upload_sessions && data.upload_sessions.filter((b) => b.quotes && b.quotes.length > 0).length > 0 && (
          <div className="rounded-2xl border border-[#e5e5ea] bg-white p-3 shadow-xs flex items-center gap-3 overflow-x-auto no-print print:hidden">
            <div className="flex items-center gap-1.5 text-xs font-bold text-[#1b1717] shrink-0 pl-1">
              <Clock size={16} weight="bold" className="text-[#6e6e73]" />
              <span>Session Timeline:</span>
            </div>
            <div className="flex items-center gap-2">
              {data.upload_sessions
                .filter((batch) => batch.quotes && batch.quotes.length > 0)
                .map((batch, idx) => {
                  const qNames = batch.quotes.map((q) => formatShortInsurerName(q.company_name)).join(", ");
                  const isHighlighted =
                    batch.quotes.some((q) => q.session_id === highlightedSessionId) ||
                    batch.session_id === highlightedSessionId;
                  const firstSid = batch.quotes[0]?.session_id || batch.session_id;

                  return (
                    <button
                      key={batch.session_id}
                      type="button"
                      onClick={() => setHighlightedSessionId(isHighlighted ? null : firstSid)}
                      className={`flex items-center gap-2 px-3 py-1.5 rounded-xl border text-xs cursor-pointer transition-all shrink-0 ${isHighlighted
                        ? "bg-[#1b1717] text-white border-[#1b1717] shadow-sm"
                        : "bg-[#f5f5f7] hover:bg-[#e5e5ea] text-[#1b1717] border-[#e5e5ea]"
                        }`}
                      title={
                        batch.uploaded_at
                          ? `Uploaded at ${formatMalaysiaTime(batch.uploaded_at)}`
                          : `Batch #${batch.batch_index || idx + 1}`
                      }
                    >
                      <span
                        className={`size-4 rounded-full flex items-center justify-center text-[10px] font-bold ${isHighlighted ? "bg-white text-[#1b1717]" : "bg-[#1b1717] text-white"
                          }`}
                      >
                        {batch.batch_index || idx + 1}
                      </span>
                      <span className="font-semibold">{qNames || "Quotation Batch"}</span>
                      <span className={`text-[10px] ${isHighlighted ? "text-neutral-300" : "opacity-70"}`}>
                        ({batch.quotes.length} {batch.quotes.length === 1 ? "quote" : "quotes"})
                      </span>
                    </button>
                  );
                })}
            </div>
          </div>
        )}

        <DeepRedetectProgressBanner
          job={deepRedetect.job}
          elapsedSeconds={deepRedetect.elapsedSeconds}
          cancelling={deepRedetect.cancelling}
          onCancel={() => void deepRedetect.cancelRedetect()}
          onDismiss={deepRedetect.dismissBanner}
        />

        {/* 30-Second Real-Time Process Notification Toast */}
        {operationStatus && (
          <div
            className={`rounded-xl border p-4 shadow-sm flex items-start justify-between gap-3 no-print animate-in fade-in slide-in-from-top-2 duration-200 ${operationStatus.type === "loading"
              ? "bg-amber-50 border-amber-200 text-amber-900"
              : operationStatus.type === "success"
                ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                : operationStatus.type === "error"
                  ? "bg-rose-50 border-rose-200 text-rose-900"
                  : "bg-blue-50 border-blue-200 text-blue-900"
              }`}
          >
            <div className="flex items-start gap-3">
              <div className="mt-0.5 shrink-0">
                {operationStatus.type === "loading" ? (
                  <CircleNotch size={20} weight="bold" className="animate-spin text-amber-600" />
                ) : operationStatus.type === "success" ? (
                  <CheckCircle size={20} weight="fill" className="text-emerald-600" />
                ) : operationStatus.type === "error" ? (
                  <WarningCircle size={20} weight="fill" className="text-rose-600" />
                ) : (
                  <Info size={20} weight="fill" className="text-blue-600" />
                )}
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider">{operationStatus.title}</h4>
                  {operationStatus.step && (
                    <span className="text-[10px] font-semibold bg-white/70 px-2 py-0.5 rounded-full border border-black/5">
                      {operationStatus.step}
                      {operationStatus.type === "loading" && rescanElapsedSeconds > 0
                        ? ` (${String(Math.floor(rescanElapsedSeconds / 60)).padStart(2, "0")}:${String(rescanElapsedSeconds % 60).padStart(2, "0")})`
                        : ""}
                    </span>
                  )}
                </div>
                <p className="text-xs mt-0.5 opacity-90 leading-relaxed font-medium">{operationStatus.message}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOperationStatus(null)}
              className="text-neutral-400 hover:text-neutral-700 p-1 rounded transition-colors cursor-pointer shrink-0"
              title="Dismiss notification"
            >
              <X size={16} weight="bold" />
            </button>
          </div>
        )}

        {/* Compact Top Navigation Bar */}
        {(() => {
          const sessionEntries = visibleDisplayEntries.filter((e) => Boolean(e.session_id));
          const primaryTarget = winnerEntries.find((w) => Boolean(w.session_id)) || (sessionEntries.length === 1 ? sessionEntries[0] : null);
          return (
            <div className="flex flex-wrap items-center justify-between gap-2 no-print print:hidden">
              <Link
                href={"/ledger" as Route}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#e5e5ea] bg-white px-2.5 py-1 text-xs font-semibold text-[#1b1717] hover:border-neutral-400 hover:bg-neutral-50 transition-colors shadow-2xs"
              >
                <CaretLeft size={13} weight="bold" />
                <span>Renewal Ledger</span>
              </Link>

              {sessionEntries.length === 1 && primaryTarget?.session_id ? (
                <Link
                  href={`/sessions/${primaryTarget.session_id}` as Route}
                  onClick={(e) => {
                    e.preventDefault();
                    handleOpenQuotationWorkspace(`/sessions/${primaryTarget.session_id}`, false);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[#e5e5ea] bg-white px-3 py-1 text-xs font-semibold text-[#1b1717] hover:border-neutral-400 hover:bg-neutral-50 transition-colors shadow-2xs"
                >
                  <span>Open Quotation Workspace</span>
                  <ArrowRight size={12} weight="bold" />
                </Link>
              ) : sessionEntries.length > 1 ? (
                <div className="relative group">
                  <button
                    type="button"
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#e5e5ea] bg-white px-3 py-1 text-xs font-semibold text-[#1b1717] hover:border-neutral-400 hover:bg-neutral-50 transition-colors shadow-2xs cursor-pointer"
                  >
                    <span>Open Quotation Workspace</span>
                    <CaretDown size={12} weight="bold" />
                  </button>
                  <div className="invisible opacity-0 group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100 transition-all absolute right-0 top-full mt-1 z-30 min-w-[210px] rounded-xl border border-[#e5e5ea] bg-white p-1.5 shadow-lg">
                    {sessionEntries.map((entryItem) => (
                      <Link
                        key={entryItem.id}
                        href={`/sessions/${entryItem.session_id}` as Route}
                        onClick={(e) => {
                          e.preventDefault();
                          handleOpenQuotationWorkspace(`/sessions/${entryItem.session_id}`, false);
                        }}
                        className="flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#1b1717] hover:bg-[#f5f5f7]"
                      >
                        <span className="truncate">{formatShortInsurerName(entryItem.company_name)}</span>
                        {entryItem.is_recommended && (
                          <span className="text-[10px] font-bold text-emerald-700">★ Winner</span>
                        )}
                      </Link>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          );
        })()}

        {/* Vehicle Info & Action Header */}
        <div className="rounded-2xl border border-[#e5e5ea] bg-white p-5 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-3 flex-wrap">
              {tenure.is_plate_undetected || tenure.vehicle_no === "N/A" ? (
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="rounded-lg bg-neutral-100 px-3 py-1 font-mono text-sm font-bold text-neutral-600 border border-neutral-300">
                    N/A
                  </span>
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold bg-amber-50 text-amber-900 border border-amber-300 shadow-2xs">
                    <span className="size-2 rounded-full bg-amber-500 animate-pulse" />
                    <span>Plate Undetected · Tracking by Chassis: {tenure.chassis_no || "N/A"}</span>
                  </span>
                </div>
              ) : (
                <span className="rounded-lg bg-[#f5f5f7] px-3 py-1 font-mono text-sm font-bold text-[#1b1717] border border-[#e5e5ea]">
                  {tenure.vehicle_no}
                </span>
              )}
              <h1 className="text-xl font-bold tracking-tight text-[#1b1717]">
                {tenure.customer_name}
              </h1>
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-rose-50 px-2.5 py-1 text-xs font-bold text-rose-700 border border-rose-200/90 shadow-2xs">
                <span className="size-1.5 rounded-full bg-rose-500 animate-pulse" />
                <span>Expiry Date: {formatExpiryDateDisplay(tenure, previous_policy)}</span>
              </span>
              {!tenure.is_test && (
                <div
                  id="comparison-subagent-box"
                  className="no-print print:hidden inline-flex items-center gap-1.5 rounded-lg bg-[#f5f5f7] border border-[#e5e5ea] px-2 py-1"
                >
                  <span className="text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                    Subagent:
                  </span>
                  <SubagentBadgeButton
                    compact
                    mode={tenure.subagent?.mode || "unassigned"}
                    subagentName={tenure.subagent?.subagent_name}
                    whatsappNumber={tenure.subagent?.whatsapp_number}
                    scope={tenure.subagent?.scope}
                    isBusinessAccount={tenure.subagent?.is_business_account}
                    highlighted={subagentGatePrompted}
                    onClick={() => openSubagentAssignModal(false)}
                  />
                </div>
              )}
            </div>
            <div className="text-xs text-[#6e6e73] mt-2 flex items-center gap-2 flex-wrap">
              <span>Period: <strong className="text-[#1b1717] font-mono">{activeWinnerPeriod}</strong></span>
              <span>•</span>
              <span>
                Model: <strong className="text-[#1b1717]">{tenure.vehicle_model || "Motor Vehicle"}</strong>
                {formatVehicleCapacity(tenure.engine_cc, tenure.vehicle_type)
                  ? ` (${formatVehicleCapacity(tenure.engine_cc, tenure.vehicle_type)})`
                  : ""}
              </span>
              {(tenure.formatted_ic || tenure.ic_no) && (
                <>
                  <span>•</span>
                  <span>IC: <strong className="text-[#1b1717] font-mono">{tenure.formatted_ic || tenure.ic_no}</strong></span>
                </>
              )}
              {tenure.birth_date && (
                <>
                  <span>•</span>
                  <span>DOB: <strong className="text-[#1b1717] font-mono">{formatMalaysiaDate(tenure.birth_date)}</strong></span>
                </>
              )}
              {tenure.customer_age != null && (
                <span>({tenure.customer_age} yo{tenure.customer_gender ? `, ${tenure.customer_gender}` : ""}{tenure.nric_state ? `, ${tenure.nric_state}` : ""})</span>
              )}
              <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-tight ${(tenure.runner_fee_type === "passport" || tenure.runner_fee >= 20.0)
                ? "bg-purple-100 text-purple-800 border border-purple-200"
                : "bg-blue-100 text-blue-800 border border-blue-200"
                }`}>
                {(tenure.runner_fee_type === "passport" || tenure.runner_fee >= 20.0)
                  ? `Passport (RM ${tenure.runner_fee.toFixed(2)})`
                  : `MyKad (RM ${tenure.runner_fee.toFixed(2)})`}
              </span>
            </div>
          </div>

          {/* Structured Action Clusters */}
          <div className="flex items-center gap-2.5 flex-wrap no-print print:hidden shrink-0">
            {/* Group 1: Client Share & Export Actions */}
            <div className="flex items-center gap-1.5 bg-[#f5f5f7] p-1 rounded-xl border border-[#e5e5ea]">
              <div className="inline-flex items-center rounded-lg overflow-hidden bg-white shadow-2xs border border-[#e5e5ea]">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setWhatsappModalOpen(true)}
                  icon={<ChatCircleDots weight="bold" size={15} className="text-emerald-700" />}
                  className="border-0 rounded-none bg-white hover:bg-neutral-50 text-[#1b1717] text-xs font-semibold shadow-none"
                  title="Open WhatsApp Teaser Studio (single/multi, styles, AI rewrite & templates)"
                >
                  <span>WhatsApp Teaser</span>
                  {whatsappConfirmed && (
                    <span
                      className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-emerald-600"
                      title="Confirmed teaser fixed for this comparison"
                    />
                  )}
                </Button>
                <button
                  type="button"
                  onClick={handleCopyWhatsapp}
                  title="Quick-copy confirmed or default WhatsApp teaser"
                  className={`inline-flex items-center justify-center px-2 min-h-[32px] border-l border-[#e5e5ea] text-xs font-semibold transition-colors ${
                    copiedWhatsapp
                      ? "bg-emerald-50 text-emerald-700"
                      : "bg-white hover:bg-neutral-50 text-neutral-600"
                  }`}
                >
                  {copiedWhatsapp ? <Check weight="bold" size={14} className="text-emerald-600" /> : <Copy weight="bold" size={14} />}
                </button>
              </div>

              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setSnapshotModalOpen(true);
                  if (tenureId) {
                    api(`/comparison/${tenureId}/touch-activity`, { method: "POST" }).catch(() => {});
                  }
                }}
                icon={<Camera size={15} weight="bold" className="text-[#1b1717]" />}
                className="border-transparent bg-white hover:bg-neutral-50 text-[#1b1717] font-semibold text-xs shadow-2xs"
                title="Export high-resolution comparison snapshot grid"
              >
                Snapshot
              </Button>

              <Button
                variant="secondary"
                size="sm"
                onClick={() => setChangeLogOpen(true)}
                icon={<ClockCounterClockwise weight="bold" size={15} className="text-[#1b1717]" />}
                className="border-transparent bg-white hover:bg-neutral-50 text-[#1b1717] font-semibold text-xs shadow-2xs"
                title="View serious workspace & ledger edit change log"
              >
                <span>Change Log</span>
                {(data.change_log_count ?? 0) > 0 && (
                  <span className="ml-1 rounded-full bg-[#1b1717] text-white px-1.5 py-0.2 text-[10px] font-bold">
                    {data.change_log_count}
                  </span>
                )}
              </Button>

              <Button
                variant="secondary"
                size="sm"
                onClick={() => window.print()}
                icon={<Printer weight="bold" size={15} className="text-[#1b1717]" />}
                className="border-transparent bg-white hover:bg-neutral-50 text-[#1b1717] font-semibold text-xs shadow-2xs"
                title="Print executive quotation comparison"
              >
                Print
              </Button>
            </div>

            <div className="h-6 w-px bg-[#e5e5ea] hidden sm:block" />

            {/* Group 2: Primary Quotation Ingestion */}
            <div className="flex items-center gap-1.5">
              <Button
                variant="secondary"
                size="sm"
                disabled={isReadOnly}
                onClick={() => setIsFastQuoteModalOpen(true)}
                icon={<Lightning weight="fill" size={14} className="text-amber-500" />}
                className="border-amber-300 bg-amber-50/70 hover:bg-amber-100/80 text-amber-950 font-bold text-xs shadow-2xs"
                title={isReadOnly ? "Read-only mode" : "Fast 30-second manual quote entry for unreadable scans or portal quotes"}
              >
                + Fast Quote
              </Button>

              {isReadOnly && realtime.primaryEditor?.field === "action:upload_quote" && (
                <span className="rounded-md bg-amber-100 border border-amber-300 px-2 py-1 text-[10px] font-bold text-amber-900">
                  {(realtime.primaryEditor.user_name || realtime.lockOwnerName || "Editor").split(" ")[0]} opening upload...
                </span>
              )}
              <Button
                variant="primary"
                size="sm"
                disabled={isReadOnly}
                onMouseEnter={() => realtime.canEdit && realtime.reportHoverFocus("action:upload_quote")}
                onMouseLeave={() => realtime.canEdit && !isManualModalOpen && realtime.reportHoverFocus(null)}
                onClick={() => {
                  setEditingEntry(null);
                  setManualModalDefaults({});
                  setIsManualModalOpen(true);
                }}
                icon={<Plus weight="bold" size={14} />}
                className="bg-[#1b1717] hover:bg-black text-white font-semibold text-xs shadow-xs"
                title={isReadOnly ? "Read-only mode" : "Upload quotation / Ref PDF or enter quote figures manually"}
              >
                Add Insurer Quote
              </Button>
            </div>
          </div>
        </div>

        {/* Dedicated Pricing Display & Fixed Fee Controls Toolbar */}
        <div className="rounded-2xl border border-[#e5e5ea] bg-white p-3.5 shadow-xs flex flex-col 2xl:flex-row items-stretch 2xl:items-start justify-between gap-3 no-print print:hidden">
          {/* Left: Pricing & Currency Rounding Mode + Fee Quick Toggles */}
          <div className="flex items-center gap-3 flex-wrap min-w-0 flex-1">
            {/* Sub-Group A: Pricing Mode */}
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-[#1b1717] shrink-0">
                <CurrencyDollar size={18} weight="bold" className="text-[#1b1717]" />
                <span>Pricing Display:</span>
              </div>

              <div className="flex items-center p-1 rounded-xl border border-[#e5e5ea] bg-[#f5f5f7] text-xs font-medium shrink-0 gap-1">
                <button
                  type="button"
                  onClick={() => handleToggleRoundingMode("exact")}
                  className={`px-3 py-1.5 rounded-lg transition-all cursor-pointer text-xs ${roundingMode === "exact"
                    ? "bg-white text-[#1b1717] font-bold shadow-2xs border border-black/5"
                    : "text-[#6e6e73] hover:text-[#1b1717]"
                    }`}
                  title="Display exact cents from underwriter quotation (.15)"
                >
                  Exact Cents (.15)
                </button>
                <button
                  type="button"
                  onClick={() => handleToggleRoundingMode("5cent")}
                  className={`px-3 py-1.5 rounded-lg transition-all cursor-pointer text-xs ${roundingMode === "5cent" || (roundingMode as string) === "bnm5"
                    ? "bg-white text-[#1b1717] font-bold shadow-2xs border border-black/5"
                    : "text-[#6e6e73] hover:text-[#1b1717]"
                    }`}
                  title="Round up to next 5 sen (e.g. 0.14 -> 0.15, 0.17 -> 0.20, 45.97 -> 46.00)"
                >
                  5 Cents (.15)
                </button>
                <button
                  type="button"
                  onClick={() => handleToggleRoundingMode("whole")}
                  className={`px-3 py-1.5 rounded-lg transition-all cursor-pointer text-xs ${roundingMode === "whole"
                    ? "bg-white text-[#1b1717] font-bold shadow-2xs border border-black/5"
                    : "text-[#6e6e73] hover:text-[#1b1717]"
                    }`}
                  title="Round up to nearest whole Ringgit without cents (e.g. 1,300.29 -> 1,301)"
                >
                  Whole RM (1,301)
                </button>
              </div>
            </div>

            <div className="h-6 w-px bg-[#e5e5ea] hidden sm:block" />

            {/* Sub-Group B: Road Tax & Runner Fee 1-Click Toggles & Fix Button */}
            <div className="flex items-center gap-1.5 flex-wrap">
              <button
                type="button"
                disabled={isReadOnly || togglingFee !== null}
                onClick={() => handleToggleFee("road_tax")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-semibold border transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${tenure.include_road_tax !== false
                  ? "bg-emerald-50 text-emerald-900 border-emerald-300 hover:bg-emerald-100/80 shadow-2xs"
                  : "bg-[#f5f5f7] text-[#6e6e73] border-dashed border-[#e5e5ea] hover:bg-neutral-200"
                  }`}
                title={isReadOnly ? "Read-only mode" : tenure.include_road_tax !== false ? "Click to exclude Road Tax from comparison totals" : "Click to include Road Tax in comparison totals"}
              >
                {tenure.include_road_tax !== false ? (
                  <>
                    <CheckCircle size={14} weight="fill" className="text-emerald-600" />
                    <span>Road Tax: RM {tenure.road_tax.toFixed(2)}</span>
                  </>
                ) : (
                  <>
                    <XCircle size={14} weight="fill" className="text-neutral-400" />
                    <span className="line-through">Road Tax (Excluded)</span>
                  </>
                )}
              </button>

              <button
                type="button"
                disabled={isReadOnly || togglingFee !== null}
                onClick={() => handleToggleFee("runner_fee")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-semibold border transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${tenure.include_runner_fee !== false
                  ? "bg-emerald-50 text-emerald-900 border-emerald-300 hover:bg-emerald-100/80 shadow-2xs"
                  : "bg-[#f5f5f7] text-[#6e6e73] border-dashed border-[#e5e5ea] hover:bg-neutral-200"
                  }`}
                title={isReadOnly ? "Read-only mode" : tenure.include_runner_fee !== false ? "Click to exclude Runner Fee from comparison totals" : "Click to include Runner Fee in comparison totals"}
              >
                {tenure.include_runner_fee !== false ? (
                  <>
                    <CheckCircle size={14} weight="fill" className="text-emerald-600" />
                    <span>Runner: RM {tenure.runner_fee.toFixed(2)}</span>
                  </>
                ) : (
                  <>
                    <XCircle size={14} weight="fill" className="text-neutral-400" />
                    <span className="line-through">Runner Fee (Excluded)</span>
                  </>
                )}
              </button>

              <Button
                variant="secondary"
                size="sm"
                disabled={isReadOnly}
                onClick={() => setShowAdjustFeesModal(true)}
                icon={<PencilSimple size={14} weight="bold" className="text-[#1b1717]" />}
                className="border-[#e5e5ea] bg-white hover:border-[#1b1717] text-[#1b1717] font-semibold text-xs shadow-2xs"
                title={isReadOnly ? "Read-only mode" : "Fix or adjust Road Tax and Runner Fee amounts, or recalculate JPJ tariff"}
              >
                Fix / Adjust Fees
              </Button>
            </div>

            <div className="h-6 w-px bg-[#e5e5ea] hidden sm:block" />

            {/* Sub-Group C: Motor Insurance Percentage Discount (excludes Road Tax & Runner Fee) */}
            <div
              className="flex items-center gap-1.5 flex-wrap"
              title="Applies a % discount strictly to Motor Insurance (excludes Road Tax & Runner Fee)"
            >
              <span className="text-xs font-bold text-[#1b1717] shrink-0">Motor Disc:</span>
              <div className="flex items-center p-0.5 rounded-xl border border-[#e5e5ea] bg-[#f5f5f7] gap-0.5">
                {[0, 5, 10, 15].map((pctOpt) => {
                  const activePct = Number(tenure.motor_discount_pct || 0);
                  const isActive = Math.abs(activePct - pctOpt) < 0.001;
                  const activePillTitle =
                    isActive && pctOpt > 0
                      ? (data.entries || [])
                          .filter(
                            (e) =>
                              !e.is_hidden &&
                              Number(e.motor_discount_amount ?? e.effective_discount ?? 0) > 0
                          )
                          .map((e) => {
                            const amt = Number(e.motor_discount_amount ?? e.effective_discount ?? 0);
                            return `${e.company_name}: -RM ${amt.toLocaleString("en-MY", {
                              minimumFractionDigits: 2,
                              maximumFractionDigits: 2,
                            })}`;
                          })
                          .join(" | ") || undefined
                      : undefined;
                  return (
                    <button
                      key={pctOpt}
                      type="button"
                      disabled={isReadOnly || savingDiscountPct}
                      title={isReadOnly ? "Read-only mode" : activePillTitle}
                      onClick={() => {
                        setMotorDiscountPctInput(String(pctOpt));
                        handleApplyMotorDiscountPct(pctOpt);
                      }}
                      className={`px-2 py-1 rounded-lg text-[11px] font-bold transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
                        isActive
                          ? pctOpt > 0
                            ? "bg-emerald-600 text-white shadow-2xs"
                            : "bg-white text-[#1b1717] shadow-2xs border border-black/5"
                          : "text-[#6e6e73] hover:text-[#1b1717]"
                      }`}
                    >
                      {pctOpt}%
                    </button>
                  );
                })}
              </div>
              <div className="flex items-center gap-1">
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.5"
                  disabled={isReadOnly}
                  value={motorDiscountPctInput}
                  onChange={(e) => setMotorDiscountPctInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !isReadOnly) {
                      e.preventDefault();
                      handleApplyMotorDiscountPct(parseFloat(motorDiscountPctInput) || 0);
                    }
                  }}
                  aria-label="Motor discount percentage"
                  className="w-14 h-7 rounded-lg px-2 text-xs font-mono font-bold border border-[#e5e5ea] bg-white text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717] disabled:bg-neutral-100 disabled:text-neutral-400"
                />
                <span className="text-[11px] font-bold text-[#6e6e73]">%</span>
                <button
                  type="button"
                  disabled={isReadOnly || savingDiscountPct}
                  onClick={() => handleApplyMotorDiscountPct(parseFloat(motorDiscountPctInput) || 0)}
                  className="h-7 px-2 rounded-lg text-[11px] font-bold bg-[#1b1717] hover:bg-black text-white transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                >
                  {savingDiscountPct ? "..." : "Apply"}
                </button>
              </div>
            </div>

            <div className="h-6 w-px bg-[#e5e5ea] hidden sm:block self-center" />

            {/* Sub-Group D: Quick Remarks for this vehicle comparison */}
            <ComparisonRemarksBox
              tenureId={tenureId}
              initialValue={tenure.comparison_remarks || ""}
              isReadOnly={isReadOnly}
              onSaved={(saved) =>
                setData((prev) =>
                  prev
                    ? {
                        ...prev,
                        tenure: {
                          ...prev.tenure,
                          comparison_remarks: saved,
                        },
                      }
                    : prev
                )
              }
            />
          </div>

          {/* Right: Matrix Utilities, Undo/Redo, Layout Controls & Audit Diagnostics */}
          <div className="flex items-center gap-2 flex-wrap min-w-0">
            {realtime.canEdit && (
              <div className="flex items-center gap-1 p-0.5 rounded-xl border border-[#e5e5ea] bg-[#f5f5f7]">
                <button
                  type="button"
                  disabled={!undoHistory.canUndo}
                  onClick={() => void undoHistory.undo()}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold bg-white text-[#1b1717] border border-black/5 hover:bg-neutral-100 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                  title={
                    undoHistory.lastActionLabel
                      ? `Undo: ${undoHistory.lastActionLabel} (Ctrl+Z)`
                      : "Nothing to undo (Ctrl+Z)"
                  }
                >
                  <ArrowCounterClockwise size={13} weight="bold" />
                  <span>Undo{undoHistory.undoCount > 0 ? ` (${undoHistory.undoCount})` : ""}</span>
                </button>
                <button
                  type="button"
                  disabled={!undoHistory.canRedo}
                  onClick={() => void undoHistory.redo()}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold bg-white text-[#1b1717] border border-black/5 hover:bg-neutral-100 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                  title="Redo last undone edit (Ctrl+Shift+Z)"
                >
                  <ArrowClockwise size={13} weight="bold" />
                  <span>Redo</span>
                </button>
                {undoHistory.undoCount > 0 && (
                  <button
                    type="button"
                    disabled={undoHistory.replaying}
                    onClick={() => void undoHistory.resetSession()}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold text-amber-900 bg-amber-50 hover:bg-amber-100 border border-amber-200 disabled:opacity-40 cursor-pointer"
                    title="Revert all session edits made since opening this workspace"
                  >
                    Reset
                  </button>
                )}
              </div>
            )}

            <div className="hidden lg:flex items-center gap-1 p-0.5 rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-[#f5f5f7]">
              <button
                type="button"
                onClick={toggleLeftPane}
                disabled={!leftCollapsed && visiblePaneCount <= 1}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-40 ${
                  !leftCollapsed
                    ? "bg-[#1b1717] text-white"
                    : "bg-white text-[#6e6e73] border border-black/5 hover:text-[#1b1717]"
                }`}
                title={leftCollapsed ? "Show Customer & Vehicle Ledger" : "Hide Customer & Vehicle Ledger"}
              >
                <SidebarSimple size={12} weight="bold" />
                <span>Ledger</span>
              </button>
              <button
                type="button"
                onClick={toggleMatrixPane}
                disabled={!matrixCollapsed && visiblePaneCount <= 1}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-40 ${
                  !matrixCollapsed
                    ? "bg-[#1b1717] text-white"
                    : "bg-white text-[#6e6e73] border border-black/5 hover:text-[#1b1717]"
                }`}
                title={matrixCollapsed ? "Show Comparison Matrix" : "Hide Comparison Matrix for wider Policy / YoY view"}
              >
                <Columns size={12} weight="bold" />
                <span>Matrix</span>
              </button>
              <button
                type="button"
                onClick={toggleRightPane}
                disabled={!rightCollapsed && visiblePaneCount <= 1}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-40 ${
                  !rightCollapsed
                    ? "bg-[#1b1717] text-white"
                    : "bg-white text-[#6e6e73] border border-black/5 hover:text-[#1b1717]"
                }`}
                title={rightCollapsed ? "Show 3-Row Policy Dock" : "Hide 3-Row Policy Dock"}
              >
                <ShieldCheck size={12} weight="bold" />
                <span>Policies</span>
              </button>
              {!rightCollapsed && !matrixCollapsed && (
                <button
                  type="button"
                  onClick={toggleRightExpanded}
                  className={`hidden lg:inline-flex items-center gap-1 px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-colors cursor-pointer ${
                    rightExpanded
                      ? "bg-[#ed1c24] text-white"
                      : "bg-white text-[#1b1717] border border-black/5 hover:bg-neutral-100"
                  }`}
                  title="Widen or shrink Policy Dock"
                >
                  <ArrowsLeftRight size={12} weight="bold" />
                  <span>{rightExpanded ? "Shrink" : "Widen"}</span>
                </button>
              )}
              <button
                type="button"
                onClick={toggleYoyPane}
                disabled={!yoyCollapsed && visiblePaneCount <= 1}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-40 ${
                  !yoyCollapsed
                    ? "bg-[#1b1717] text-white"
                    : "bg-white text-[#6e6e73] border border-black/5 hover:text-[#1b1717]"
                }`}
                title={yoyCollapsed ? "Show extreme-right YoY Delta & Trend column" : "Hide YoY Delta & Trend column"}
              >
                <TrendUp size={12} weight="bold" />
                <span>YoY Delta</span>
                {(data?.policy_timeline?.deltas?.length ?? 0) > 0 && (
                  <span
                    className={`rounded-[4px] px-1 py-0 text-[9.5px] font-mono font-bold ${
                      !yoyCollapsed
                        ? "bg-white/20 text-white"
                        : "bg-[#f5f5f7] text-[#1b1717] border border-[#e5e5ea]"
                    }`}
                  >
                    {data?.policy_timeline?.deltas?.length}
                  </span>
                )}
              </button>
              {(leftCollapsed || matrixCollapsed || rightCollapsed || rightExpanded || !yoyCollapsed || Object.keys(savedPanelLayouts).length > 0) && (
                <button
                  type="button"
                  onClick={resetPaneLayout}
                  className="px-2 py-1 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold text-[#6e6e73] hover:text-[#1b1717] hover:bg-white cursor-pointer"
                  title="Reset workspace columns to default"
                >
                  Reset
                </button>
              )}
            </div>

            {hiddenCount > 0 && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setShowHiddenCards(!showHiddenCards)}
                icon={showHiddenCards ? <EyeSlash size={14} /> : <Eye size={14} />}
                className="border-neutral-200 text-xs font-semibold bg-[#f5f5f7] hover:bg-neutral-200 text-[#1b1717]"
              >
                {showHiddenCards ? "Hide Inactive" : `${hiddenCount} hidden · Show All`}
              </Button>
            )}

            <Button
              variant="secondary"
              size="sm"
              disabled={isReadOnly}
              onClick={handleRerank}
              loading={reranking}
              icon={<ArrowsClockwise size={14} weight="bold" />}
              className="border-[#e5e5ea] bg-white hover:border-[#1b1717] text-[#1b1717] font-semibold text-xs"
              title={isReadOnly ? "Read-only mode" : "Recalculate dynamic ranking order based on visible cards and manual overrides"}
            >
              Re-Rank
            </Button>

            <Button
              variant="secondary"
              size="sm"
              onClick={handleRescanQuotes}
              loading={deepRedetect.isRunning}
              disabled={isReadOnly || deepRedetect.isRunning}
              icon={<ArrowsClockwise size={14} weight="bold" className={deepRedetect.isRunning ? "animate-spin text-[#ed1c24]" : "text-[#ed1c24]"} />}
              className="border-[#e5e5ea] bg-white hover:border-[#1b1717] text-[#1b1717] font-semibold text-xs"
              title={isReadOnly ? "Read-only mode" : "Run multi-pass visual logo & deep AI verification across all uploaded quotations"}
            >
              {deepRedetect.isRunning ? "Re-detecting..." : "Re-detect"}
            </Button>

            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowDetectionLogsModal(true)}
              icon={<ClipboardText size={14} weight="bold" className="text-blue-600" />}
              className="border-[#e5e5ea] bg-white hover:border-[#1b1717] text-[#1b1717] font-semibold text-xs"
              title="Inspect autonomous detection audit: JPJ road tax math, perils pricing breakdown, and schedule policy excess"
            >
              Detection Logs
            </Button>
          </div>
        </div>

        {/* Date Reconciliation Conflict Banner (Non-blocking) */}
        {data.date_conflict?.has_conflict && (
          <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950 shadow-xs flex items-start justify-between gap-3 no-print print:hidden">
            <div className="space-y-1">
              <p className="font-bold flex items-center gap-1.5 text-amber-900">
                <CalendarBlank size={16} weight="bold" className="text-amber-700" />
                Coverage Date Reconciliation Variance Detected
              </p>
              <p className="text-amber-800 leading-relaxed">
                {data.date_conflict.message}
              </p>
              <div className="flex items-center gap-2 pt-1 font-mono text-[11px]">
                <span className="font-bold text-amber-900">Detected dates:</span>
                {data.date_conflict.unique_dates?.map((d) => (
                  <span key={d} className="px-1.5 py-0.5 bg-amber-100 rounded border border-amber-200">
                    {d}
                  </span>
                ))}
              </div>
            </div>
            <span className="text-[10px] font-bold uppercase tracking-wider text-amber-800 bg-amber-200/70 px-2 py-1 rounded">
              Non-Blocking
            </span>
          </div>
        )}

        {/* Main 3-Pane Excel Comparison Grid */}
        {(() => {
          const leftPane = (
            <CustomerVehicleLedgerPane
              tenure={tenure}
              covernotePolicy={data.covernote_policy}
              vehicleAge={data.vehicle_age}
              decodedIc={decodedIc}
              activeWinnerPeriod={activeWinnerPeriod}
              editingFixedCosts={editingFixedCosts}
              setEditingFixedCosts={setEditingFixedCosts}
              refreshingLedger={refreshingLedger}
              onRefreshLedger={() => setReextractModalOpen(true)}
              customerNameInput={customerNameInput}
              setCustomerNameInput={setCustomerNameInput}
              icNoInput={icNoInput}
              setIcNoInput={setIcNoInput}
              vehicleNoInput={vehicleNoInput}
              setVehicleNoInput={setVehicleNoInput}
              plateChangeMode={plateChangeMode}
              setPlateChangeMode={setPlateChangeMode}
              carBrandInput={carBrandInput}
              setCarBrandInput={setCarBrandInput}
              roadTaxInput={roadTaxInput}
              setRoadTaxInput={setRoadTaxInput}
              includeRoadTaxInput={includeRoadTaxInput}
              setIncludeRoadTaxInput={setIncludeRoadTaxInput}
              runnerFeeInput={runnerFeeInput}
              setRunnerFeeInput={setRunnerFeeInput}
              includeRunnerFeeInput={includeRunnerFeeInput}
              setIncludeRunnerFeeInput={setIncludeRunnerFeeInput}
              windscreenInput={windscreenInput}
              setWindscreenInput={setWindscreenInput}
              setWindscreenTouched={setWindscreenTouched}
              motorDiscountPctInput={motorDiscountPctInput}
              setMotorDiscountPctInput={setMotorDiscountPctInput}
              entries={data.entries}
              engineCcInput={engineCcInput}
              setEngineCcInput={setEngineCcInput}
              engineNoInput={engineNoInput}
              setEngineNoInput={setEngineNoInput}
              chassisNoInput={chassisNoInput}
              setChassisNoInput={setChassisNoInput}
              vehicleModelInput={vehicleModelInput}
              setVehicleModelInput={setVehicleModelInput}
              vehicleTypeInput={vehicleTypeInput}
              setVehicleTypeInput={setVehicleTypeInput}
              ownershipTypeInput={ownershipTypeInput}
              setOwnershipTypeInput={setOwnershipTypeInput}
              coverageTypeInput={coverageTypeInput}
              setCoverageTypeInput={setCoverageTypeInput}
              manufactureYearInput={manufactureYearInput}
              setManufactureYearInput={setManufactureYearInput}
              startDateInput={startDateInput}
              endDateInput={endDateInput}
              onStartDateChange={handleStartDateChange}
              onEndDateChange={handleEndDateChange}
              savingFixedCosts={savingFixedCosts}
              onSaveFixedCosts={handleSaveFixedCosts}
              onPopulateEditInputs={() => populateEditInputs(tenure)}
              onOpenSubagentModal={() => openSubagentAssignModal(false)}
              onOpenAmendPlate={() => setAmendPlateOpen(true)}
              onViewPdf={(session) => setActivePdfSession(session)}
              activePdfFileId={activePdfSession?.uploadedFileId ?? null}
              isReadOnly={isReadOnly}
              remoteFocus={realtime.primaryEditor?.field ?? null}
            />
          );

          const getGroupRankForOrder = (group: (typeof companyGroups)[number]) => {
            const activeIds = getActiveEntryIdsForGroup(group);
            const activeEntry =
              group.entries.find((e) => activeIds.includes(e.id)) ?? group.entries[0];
            if (!activeEntry) return 9999;
            return visibleRanksMap[activeEntry.id] ?? activeEntry.manual_rank ?? activeEntry.rank ?? 9999;
          };

          const regularGroups = companyGroups
            .filter((g) => !g.isRef)
            .sort((a, b) => getGroupRankForOrder(a) - getGroupRankForOrder(b));
          const refGroups = companyGroups
            .filter((g) => g.isRef)
            .sort((a, b) => getGroupRankForOrder(a) - getGroupRankForOrder(b));

          const uploadedCompanyKeys = new Set<string>();
          for (const grp of companyGroups) {
            if (grp.companyId) uploadedCompanyKeys.add(grp.companyId);
            const nm = (grp.companyName || "").trim().toLowerCase();
            if (nm) uploadedCompanyKeys.add(nm);
            const sh = formatShortInsurerName(grp.companyName || "").trim().toLowerCase();
            if (sh) uploadedCompanyKeys.add(sh);
          }

          const allQuoteTasks: QuoteTaskItem[] = data.quote_tasks?.tasks || [];
          const skippedSlotCompanyIds = new Set(
            allQuoteTasks.filter((t) => t.status === "skipped").map((t) => t.company_id)
          );
          const pendingQuoteTasks = allQuoteTasks.filter((t) => {
            if (t.status !== "pending") return false;
            if (uploadedCompanyKeys.has(t.company_id)) return false;
            const cName = (t.company_name || "").trim().toLowerCase();
            const sName = (t.short_name || "").trim().toLowerCase();
            return !uploadedCompanyKeys.has(cName) && !uploadedCompanyKeys.has(sName);
          });

          const rawSuggestedTasks: QuoteTaskItem[] = data.quote_tasks?.suggested_tasks || [];
          const suggestedQuoteTasks = rawSuggestedTasks.filter((t) => {
            if (skippedSlotCompanyIds.has(t.company_id)) return false;
            if (uploadedCompanyKeys.has(t.company_id)) return false;
            const cName = (t.company_name || "").trim().toLowerCase();
            const sName = (t.short_name || "").trim().toLowerCase();
            return !uploadedCompanyKeys.has(cName) && !uploadedCompanyKeys.has(sName);
          });

          const displayPendingSlots =
            pendingQuoteTasks.length > 0
              ? pendingQuoteTasks
              : companyGroups.length === 0 && !data.covernote_policy && suggestedQuoteTasks.length > 0
                ? suggestedQuoteTasks
                : [];

          const assignedSlotCompanyIds = new Set(
            [...allQuoteTasks, ...displayPendingSlots]
              .filter((t) => t.status !== "skipped")
              .map((t) => t.company_id)
          );
          const addableInsurers = (data.available_insurers || []).filter(
            (ins) =>
              !assignedSlotCompanyIds.has(ins.id) &&
              !uploadedCompanyKeys.has(ins.id) &&
              !uploadedCompanyKeys.has(ins.name.trim().toLowerCase()) &&
              !uploadedCompanyKeys.has((ins.short_name || "").trim().toLowerCase())
          );

          const renderGroupCards = (group: (typeof companyGroups)[number]) => {
            const activeIds = getActiveEntryIdsForGroup(group);
            const activeEntries = group.entries.filter(
              (e) => activeIds.includes(e.id) && (showHiddenCards || !e.is_hidden)
            );
            const entriesToRender =
              activeEntries.length > 0
                ? activeEntries
                : group.entries.filter((e) => showHiddenCards || !e.is_hidden).slice(0, 1);

            return entriesToRender.map((entry) =>
              renderUnderwriterCard(entry, group, activeIds)
            );
          };

          const spanAllStyle = { gridRow: `span ${totalSubgridRows} / span ${totalSubgridRows}` };

          const centerPane = (
            <div
              id="tour-comparison-matrix"
              className="min-w-0 rounded-2xl border border-[#e5e5ea] bg-[#fafafa]/70 p-3.5 shadow-2xs print:border-0 print:bg-transparent print:p-0 print:shadow-none print:w-full"
            >
              <div className="flex items-center justify-between gap-2 pb-2.5 mb-3 border-b border-[#e5e5ea] text-[11px] no-print print:hidden">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-bold uppercase tracking-wider text-[#1b1717]">
                    Comparison Matrix
                  </span>
                  <span className="rounded bg-white border border-[#e5e5ea] px-1.5 py-0.5 text-[10px] font-semibold text-[#6e6e73]">
                    Rank #1 → #{Math.max(1, visibleDisplayEntries.length)} (Left to Right)
                  </span>
                  {displayPendingSlots.length > 0 && (
                    <span className="rounded bg-amber-50 border border-amber-200 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
                      {displayPendingSlots.length} Yet to Upload
                    </span>
                  )}
                </div>
                <span className="hidden xl:inline text-[10px] text-[#8e8e93]">
                  Drag vertical handles between panes to resize
                </span>
              </div>

              {companyGroups.length === 0 && displayPendingSlots.length > 0 && (
                <div className="mb-3 rounded-xl border border-amber-200 bg-amber-50/75 px-3.5 py-2.5 text-xs text-amber-950 flex flex-wrap items-center justify-between gap-2 no-print print:hidden">
                  <div className="space-y-0.5">
                    <div className="font-bold text-[11.5px]">
                      Pending {tenure.coverage_start_date ? new Date(tenure.coverage_start_date).getFullYear() : "Renewal"} Quotes — Upload Required Insurers (
                      {displayPendingSlots.map((s) => s.short_name || s.company_name).join(", ")})
                    </div>
                    <p className="text-[11px] text-amber-900/85">
                      Each empty column below shows which insurer quote to upload. Click <strong>Upload Quote PDF</strong> on any column — once extracted, it replaces the placeholder automatically.
                    </p>
                  </div>
                  {data.quote_tasks?.suggested_rule_label && pendingQuoteTasks.length === 0 && (
                    <span className="rounded bg-white border border-amber-200 px-2 py-0.5 text-[10px] font-semibold text-amber-900 shrink-0">
                      {data.quote_tasks.suggested_rule_label}
                    </span>
                  )}
                </div>
              )}

              <div className="overflow-x-auto pb-2 print:overflow-visible print:w-full">
                <div
                  className="grid grid-flow-col auto-cols-max gap-x-5 gap-y-0 min-w-max items-stretch print:flex print:flex-wrap print:min-w-0"
                  style={{ gridTemplateRows: `repeat(${totalSubgridRows}, auto)` }}
                >
                  {regularGroups.map(renderGroupCards)}

                  {regularGroups.length > 0 && refGroups.length > 0 && (
                    <div
                      style={spanAllStyle}
                      className="w-px self-stretch bg-amber-300/80 mx-1 my-2 shrink-0 flex flex-col items-center no-print print:hidden"
                      title="Referred Cases (Ref) — side-by-side comparison cards separated from regular quotes"
                    >
                      <span className="mt-2 rounded bg-amber-100 border border-amber-300 px-1 py-0.5 text-[9px] font-bold uppercase text-amber-900">
                        REF
                      </span>
                    </div>
                  )}

                  {refGroups.map(renderGroupCards)}

                  {displayPendingSlots.map((task) => (
                    <YetToUploadQuoteCard
                      key={`pending-slot-${task.company_id}`}
                      task={task}
                      staffOptions={data.available_staff || []}
                      isReadOnly={isReadOnly}
                      busy={busyQuoteTaskCompanyId === task.company_id}
                      gridRowSpanStyle={spanAllStyle}
                      onUploadPdf={(t) => {
                        setEditingEntry(null);
                        setManualModalDefaults({
                          companyName: t.company_name,
                          tab: "upload",
                        });
                        setIsManualModalOpen(true);
                      }}
                      onManualEntry={(t) => {
                        setEditingEntry(null);
                        setManualModalDefaults({
                          companyName: t.company_name,
                          tab: "manual",
                        });
                        setIsManualModalOpen(true);
                      }}
                      onReassignStaff={async (cid, uid) => {
                        await handleUpsertQuoteTask(cid, { assigned_user_id: uid });
                      }}
                      onSaveRemark={async (cid, nextRemark) => {
                        await handleSaveInsurerRemark({ companyId: cid }, nextRemark);
                      }}
                      onSkipTask={handleSkipQuoteTask}
                    />
                  ))}

                  {/* Empty State: Marketing Comparison Table Dropzone */}
                  {companyGroups.length === 0 && displayPendingSlots.length === 0 && (
                    <div
                      style={spanAllStyle}
                      className="flex-1 min-w-[340px] max-w-[540px] p-8 rounded-2xl border-2 border-dashed border-[#e5e5ea] bg-white text-center flex flex-col items-center justify-center gap-4"
                    >
                      <div className="size-14 rounded-2xl bg-amber-50 text-amber-600 flex items-center justify-center">
                        <Columns size={28} weight="duotone" />
                      </div>
                      <div>
                        <h3 className="text-base font-bold text-[#1b1717]">
                          {isCompilingBatch || (data?.pending_jobs_count && data.pending_jobs_count > 0)
                            ? "Extracting Quotation Documents..."
                            : `${tenure.coverage_start_date ? new Date(tenure.coverage_start_date).getFullYear() : "2027"} Renewal Intake Workspace`}
                        </h3>
                        <p className="text-xs text-[#6e6e73] max-w-sm mt-1 leading-relaxed">
                          {isCompilingBatch || (data?.pending_jobs_count && data.pending_jobs_count > 0)
                            ? "Our extraction pipeline is reading underwriter PDFs, extracting sums insured, motor premiums, and benefit riders. This matrix will refresh automatically."
                            : `Showing previous year policy details as baseline for ${tenure.vehicle_no}. Upload incoming underwriter quotation PDFs or enter portal quotes manually.`}
                        </p>
                      </div>

                      <div className="flex items-center flex-wrap justify-center gap-2 pt-2">
                        {!isReadOnly && (
                          <>
                            <button
                              type="button"
                              onClick={() => setIsFastQuoteModalOpen(true)}
                              className="py-2 px-3 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 text-amber-950 font-bold text-xs flex items-center gap-1.5 transition-colors border border-amber-300 cursor-pointer"
                            >
                              <Lightning size={14} weight="fill" className="text-amber-600" />
                              <span>+ Fast Quote (30s)</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingEntry(null);
                                setManualModalDefaults({});
                                setIsManualModalOpen(true);
                              }}
                              className="py-2 px-3 rounded-xl bg-[#1b1717] hover:bg-black text-white font-bold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
                            >
                              <Plus size={14} weight="bold" />
                              <span>Standard Entry</span>
                            </button>
                          </>
                        )}
                        <Button
                          type="button"
                          variant="secondary"
                          onClick={() => fetchComparison()}
                          className="text-xs font-semibold px-3 py-2 rounded-xl cursor-pointer"
                        >
                          <ArrowsClockwise size={14} weight="bold" className="mr-1" />
                          Refresh
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* "+ Add Insurer Quote" & Add Custom Required Slot Action Card */}
                  {!isReadOnly && (
                    <div
                      style={spanAllStyle}
                      className="w-[240px] shrink-0 rounded-2xl border-2 border-dashed border-[#e5e5ea] p-4 flex flex-col items-center justify-center text-center gap-2.5 bg-white group no-print print:hidden"
                    >
                      <button
                        type="button"
                        onClick={() => setIsFastQuoteModalOpen(true)}
                        className="w-full py-2.5 px-3 rounded-xl bg-amber-500/10 hover:bg-amber-500/20 text-amber-950 font-bold text-xs flex items-center justify-center gap-1.5 transition-colors border border-amber-300 cursor-pointer"
                      >
                        <Lightning size={16} weight="fill" className="text-amber-600" />
                        <span>+ Fast Quote (30s)</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setEditingEntry(null);
                          setManualModalDefaults({});
                          setIsManualModalOpen(true);
                        }}
                        className="w-full py-2 px-3 rounded-xl bg-[#f5f5f7] hover:bg-neutral-200/70 text-[#1b1717] font-semibold text-xs flex items-center justify-center gap-1.5 transition-colors border border-[#e5e5ea] cursor-pointer"
                      >
                        <Plus size={15} weight="bold" />
                        <span>Standard Entry</span>
                      </button>

                      <p className="text-[10px] text-[#8e8e93] leading-tight">
                        Enter portal figures or upload insurer quotation PDFs
                      </p>

                      {addableInsurers.length > 0 && (
                        <div className="w-full pt-2.5 mt-1 border-t border-[#e5e5ea] space-y-1.5 text-left">
                          <span className="block text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
                            + Add Required Insurer Slot
                          </span>
                          <div className="flex items-center gap-1">
                            <select
                              value={addingSlotCompanyId}
                              onChange={(e) => setAddingSlotCompanyId(e.target.value)}
                              className="flex-1 min-w-0 rounded-lg border border-[#e5e5ea] bg-white px-2 py-1 text-[11px] font-medium text-[#1b1717]"
                            >
                              <option value="">Choose insurer...</option>
                              {addableInsurers.map((ins) => (
                                <option key={ins.id} value={ins.id}>
                                  {ins.short_name || ins.name}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              disabled={!addingSlotCompanyId || busyQuoteTaskCompanyId === addingSlotCompanyId}
                              onClick={async () => {
                                if (!addingSlotCompanyId) return;
                                await handleUpsertQuoteTask(addingSlotCompanyId, { status: "pending" });
                                setAddingSlotCompanyId("");
                              }}
                              className="rounded-lg bg-[#1b1717] text-white px-2.5 py-1 text-[11px] font-bold hover:bg-black disabled:opacity-40 cursor-pointer shrink-0"
                            >
                              Add
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          );

          const rightPane = (
            <PreviousPolicyValuationPane
              tenure={tenure}
              previous_policy={previous_policy}
              covernote_policy={data.covernote_policy}
              policy_timeline={data.policy_timeline}
              recommended_sum_insured={recommended_sum_insured}
              detected_sum_insured={data.detected_sum_insured}
              manual_recommended_sum_insured={data.manual_recommended_sum_insured}
              quote_tasks={data.quote_tasks}
              available_insurers={data.available_insurers}
              onSaveRecommendedSumInsured={isReadOnly ? undefined : handleSaveRecommendedSumInsured}
              ncd={ncd}
              tenureId={tenureId}
              isUnlinkingCovernote={isUnlinkingCovernote}
              roundingMode={roundingMode}
              activeDynamicAddons={data.active_dynamic_addons}
              dynamicAddonCatalog={data.dynamic_addon_catalog}
              companyAddonCatalogs={companyAddonCatalogs}
              tenureAddonConfig={tenureAddonConfig}
              showBundleRow={showBundleRow}
              hasAnyBundles={hasAnyBundles}
              onUpdateAddonConfig={isReadOnly ? undefined : handleUpdateAddonConfig}
              isReadOnly={isReadOnly}
              remoteFocus={realtime.primaryEditor?.field ?? null}
              onFocusField={realtime.reportFocus}
              onOpenNcdModal={handleOpenNcdModal}
              onUploadPreviousPolicy={handleUploadPreviousPolicy}
              onUploadTimelinePolicy={handleUploadTimelinePolicy}
              isUploadingPrevPolicy={isUploadingPrevPolicy}
              onUnlinkCovernote={handleUnlinkCovernote}
              onUnlinkTimelineCovernote={handleUnlinkTimelineCovernote}
              isTogglingPolicyIssue={isTogglingPolicyIssue}
              onTogglePolicyIssued={isReadOnly ? undefined : handleTogglePolicyIssued}
              onOpenEditCovernote={() => setShowEditCovernoteModal(true)}
              onOpenEditTimelineCard={(card) => setEditingTimelineCard(card)}
              onPatchCovernoteField={isReadOnly ? undefined : handlePatchCovernote}
              onPatchTimelinePolicy={isReadOnly ? undefined : handlePatchTimelinePolicy}
              onRedetectPolicy={isReadOnly ? undefined : handleRedetectPolicySession}
              redetectingSessionId={redetectingPolicySessionId}
              onOpenWorkspace={handleOpenQuotationWorkspace}
              onViewPdf={(session) => setActivePdfSession(session)}
              activePdfFileId={activePdfSession?.uploadedFileId ?? null}
              onActiveTabChange={setSelectedTimelineTabs}
            />
          );

          const currentPolicyYear = tenure.coverage_start_date
            ? new Date(tenure.coverage_start_date).getFullYear()
            : new Date().getFullYear();

          const yoyPane = (
            <PolicyYoyDeltaPane
              tenureId={tenureId}
              currentYear={currentPolicyYear}
              covernote_policy={data.covernote_policy}
              previous_policy={previous_policy}
              policy_timeline={data.policy_timeline}
              selectedPrevTenureId={selectedTimelineTabs.prevTenureId}
              selectedFutureTenureId={selectedTimelineTabs.futureTenureId}
              showFocusTip={!leftCollapsed && !matrixCollapsed}
              onClose={() => setYoyCollapsed(true)}
            />
          );

          const hasDockedPdf = Boolean(isDesktopXl && !isPrinting && activePdfSession && pdfDockMode === "docked");

          if (isDesktopXl && !isPrinting) {
            const layoutSignature = `${!leftCollapsed}-${!matrixCollapsed}-${!rightCollapsed}-${!yoyCollapsed}-${hasDockedPdf}`;
            const panes: Array<{
              id: string;
              panelRef?: typeof leftPanelRef;
              weight: number;
              minSize: string;
              maxSize?: string;
              node: ReactNode;
              separatorTitle?: string;
            }> = [];

            if (!leftCollapsed) {
              panes.push({
                id: "left-ledger",
                panelRef: leftPanelRef,
                weight: 18,
                minSize: "11%",
                maxSize: "35%",
                node: leftPane,
                separatorTitle: "Drag to resize Customer Ledger",
              });
            }
            if (!matrixCollapsed) {
              panes.push({
                id: "center-matrix",
                weight: hasDockedPdf ? 34 : 56,
                minSize: "20%",
                node: centerPane,
                separatorTitle: "Drag to resize Comparison Matrix",
              });
            }
            if (!rightCollapsed) {
              panes.push({
                id: "right-timeline",
                panelRef: rightPanelRef,
                weight: matrixCollapsed ? 46 : (rightExpanded ? 38 : 26),
                minSize: "15%",
                maxSize: matrixCollapsed ? undefined : "65%",
                node: rightPane,
                separatorTitle: "Drag to resize Policy Dock",
              });
            }
            if (!yoyCollapsed) {
              panes.push({
                id: "far-right-yoy",
                weight: matrixCollapsed ? 32 : 19,
                minSize: "13%",
                maxSize: "45%",
                node: yoyPane,
                separatorTitle: "Drag to resize YoY Delta",
              });
            }
            if (hasDockedPdf && activePdfSession) {
              panes.push({
                id: "source-pdf",
                panelRef: pdfPanelRef,
                weight: 28,
                minSize: "18%",
                maxSize: "65%",
                node: (
                  <SourcePdfViewerPane
                    activePdfSession={activePdfSession}
                    dockMode="docked"
                    panelWidth={pdfPanelWidth}
                    embedded={true}
                    isResizing={isPanelDragging || isResizing}
                    onSetDockMode={setPdfDockMode}
                    onSelectWidthPreset={(pct) => {
                      pdfPanelRef.current?.resize(pct);
                    }}
                    onClose={() => setActivePdfSession(null)}
                    onStartResizing={() => setIsResizing(true)}
                  />
                ),
                separatorTitle: "Drag to resize Source PDF",
              });
            }

            const totalWeight = panes.reduce((acc, p) => acc + p.weight, 0) || 1;
            const normalizedDefaults: Layout = {};
            let runningPct = 0;
            panes.forEach((p, idx) => {
              if (idx === panes.length - 1) {
                normalizedDefaults[p.id] = Number(Math.max(0, 100 - runningPct).toFixed(2));
              } else {
                const pct = Number(((p.weight / totalWeight) * 100).toFixed(2));
                normalizedDefaults[p.id] = pct;
                runningPct += pct;
              }
            });

            const savedForSig = savedPanelLayouts[layoutSignature];
            const activeLayout: Layout =
              savedForSig &&
              panes.every((p) => typeof savedForSig[p.id] === "number" && savedForSig[p.id] > 0) &&
              Object.keys(savedForSig).length === panes.length
                ? savedForSig
                : normalizedDefaults;

            const handlePanelLayoutChanged = (layout: Layout, meta: LayoutChangedMeta) => {
              if (!meta.isUserInteraction) return;
              setSavedPanelLayouts((prev) => {
                const next = { ...prev, [layoutSignature]: layout };
                try {
                  localStorage.setItem("rl:comparison-panel-sizes-v1", JSON.stringify(next));
                } catch {
                  // ignore storage errors
                }
                return next;
              });
            };

            return (
              <Group
                key={layoutSignature}
                orientation="horizontal"
                defaultLayout={activeLayout}
                onLayoutChanged={handlePanelLayoutChanged}
                className={`items-start w-full ${isPanelDragging ? "select-none" : ""}`}
              >
                {panes.map((pane, idx) => (
                  <Fragment key={pane.id}>
                    {idx > 0 && (
                      <Separator
                        onPointerDown={() => setIsPanelDragging(true)}
                        className="relative w-3.5 mx-0.5 self-stretch flex items-start justify-center group cursor-col-resize select-none"
                        title={panes[idx - 1]?.separatorTitle || "Drag border handle to resize"}
                      >
                        <div
                          className={`pointer-events-none absolute inset-y-0 left-1/2 -translate-x-1/2 w-[1.5px] transition-colors ${
                            isPanelDragging ? "bg-black" : "bg-[#52525b] group-hover:bg-black"
                          }`}
                        />
                        <div
                          className={`relative z-10 sticky top-[44vh] h-11 w-4 rounded-full border shadow-xs flex items-center justify-center transition-colors ${
                            isPanelDragging
                              ? "border-black bg-black text-white"
                              : "border-[#52525b] bg-[#3f3f46] text-white group-hover:border-black group-hover:bg-black group-hover:text-white"
                          }`}
                        >
                          <DotsSixVertical size={12} weight="bold" />
                        </div>
                      </Separator>
                    )}
                    <Panel
                      id={pane.id}
                      panelRef={pane.panelRef}
                      defaultSize={`${activeLayout[pane.id]}%`}
                      minSize={pane.minSize}
                      maxSize={pane.maxSize}
                      className="min-w-0"
                    >
                      {pane.node}
                    </Panel>
                  </Fragment>
                ))}
              </Group>
            );
          }

          return (
            <div className="grid grid-cols-1 gap-4 items-start print:grid-cols-[240px_minmax(0,1fr)_280px]">
              {!leftCollapsed && leftPane}
              {!matrixCollapsed && centerPane}
              {!rightCollapsed && rightPane}
              {!yoyCollapsed && !isPrinting && yoyPane}
            </div>
          );
        })()}

        {/* ============================================================== */}
        {/* BOTTOM SECTION: Generated Risk-Locker Quotations               */}
        {/* ============================================================== */}
        {data.generated_quotations && data.generated_quotations.length > 0 && (
          <div className="rounded-2xl border border-[#e5e5ea] bg-white p-6 shadow-sm no-print print:hidden">
            <div className="flex items-center justify-between pb-4 border-b border-[#e5e5ea] mb-4">
              <div>
                <h3 className="text-base font-bold text-[#1b1717] flex items-center gap-2">
                  <FilePdf size={20} weight="fill" className="text-[#ed1c24]" />
                  Generated Risk-Locker Quotations
                </h3>
                <p className="text-xs text-[#6e6e73] mt-0.5">
                  Official branded client quotations generated from this marketing comparison
                </p>
              </div>
              <span className="rounded-full bg-[#f5f5f7] border border-[#e5e5ea] px-3 py-1 text-xs font-bold text-[#1b1717]">
                {data.generated_quotations.length} Issued
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {data.generated_quotations.map((gq) => (
                <div
                  key={gq.session_id}
                  className="p-4 rounded-xl border border-[#e5e5ea] bg-[#f5f5f7]/50 hover:bg-[#f5f5f7] transition-all space-y-3"
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-mono text-xs font-bold text-[#1b1717] bg-white px-2 py-0.5 rounded border border-[#e5e5ea]">
                          {gq.quotation_ref || gq.reference_number || "Draft Quote"}
                        </span>
                        <span className="rounded bg-blue-50 text-blue-700 border border-blue-200 font-bold px-1.5 py-0.5 text-[10px]">
                          v{gq.version_number || 1}
                        </span>
                      </div>
                      <p className="text-xs font-bold text-[#1b1717] mt-1.5 uppercase">
                        {gq.company_name}
                      </p>
                    </div>
                    <div className="text-right flex flex-col items-end gap-1">
                      <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                        {gq.status}
                      </span>
                      {gq.created_at && (
                        <span className="text-[10px] text-[#6e6e73]">
                          {formatMalaysiaTime(gq.created_at, { includeSeconds: false })}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex items-baseline justify-between text-xs pt-1 border-t border-[#e5e5ea]/80">
                    <span className="text-[#6e6e73]">Total Payable:</span>
                    <span className="font-mono font-bold text-sm text-[#1b1717]">
                      RM {Number(gq.total_payable || 0).toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </span>
                  </div>

                  <div className="flex items-center gap-2 pt-1">
                    <Link
                      href={`/sessions/${gq.session_id}/review` as Route}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={(e) => {
                        e.preventDefault();
                        handleOpenQuotationWorkspace(`/sessions/${gq.session_id}/review`, true);
                      }}
                      className="flex-1 text-center py-1.5 px-2.5 rounded-lg text-xs font-bold text-white bg-[#1b1717] hover:bg-black transition-colors"
                    >
                      Review Quote
                    </Link>
                    <a
                      href={`/api/sessions/${gq.session_id}/pdf`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="py-1.5 px-3 rounded-lg text-xs font-bold text-[#1b1717] bg-white hover:bg-neutral-100 border border-[#e5e5ea] transition-colors flex items-center gap-1"
                    >
                      <FilePdf size={14} className="text-[#ed1c24]" />
                      PDF
                    </a>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Source PDF Viewer Pane (Floating Overlay or Mobile Docked Fallback) */}
      {(!isDesktopXl || pdfDockMode === "floating") && (
        <SourcePdfViewerPane
          activePdfSession={activePdfSession}
          dockMode={pdfDockMode}
          panelWidth={pdfPanelWidth}
          isResizing={isResizing}
          onSetDockMode={setPdfDockMode}
          onClose={() => setActivePdfSession(null)}
          onStartResizing={() => setIsResizing(true)}
        />
      )}


      {/* 3-Mode Customer & Vehicle Ledger Re-extract Modal */}
      <LedgerReextractModal
        isOpen={reextractModalOpen}
        onClose={() => setReextractModalOpen(false)}
        tenureId={tenureId}
        entries={data.entries}
        onApplied={(updated, sourceLabel) => {
          setData(updated);
          if (updated?.tenure) {
            populateEditInputs(updated.tenure);
          }
          triggerStatus(
            "success",
            "Ledger Updated",
            sourceLabel
              ? `Updated Customer & Vehicle Ledger from ${sourceLabel}.`
              : "Updated Customer & Vehicle Ledger."
          );
        }}
      />

      {/* High-Resolution NxM Comparison Snapshot Grid Modal */}
      <SnapshotPreviewModal
        isOpen={snapshotModalOpen}
        onClose={() => setSnapshotModalOpen(false)}
        onCopy={handleCopySnapshot}
        isCopying={copyingSnapshot}
        onDownload={handleDownloadSnapshot}
        isDownloading={downloadingSnapshot}
        gridRef={snapshotGridRef}
        tenure={tenure}
        snapshotVisibleCards={snapshotVisibleCards}
        activeWinnerPeriod={activeWinnerPeriod}
        visibleRanksMap={visibleRanksMap}
        ncdData={data?.ncd}
        roundingMode={roundingMode}
        activeDynamicAddons={data?.active_dynamic_addons}
        companyAddonCatalogs={companyAddonCatalogs}
        showBundleRow={showBundleRow}
        onOpenWhatsAppTeaser={() => setWhatsappModalOpen(true)}
        onQuickCopyWhatsApp={handleCopyWhatsapp}
        copiedWhatsApp={copiedWhatsapp}
        whatsappConfirmed={whatsappConfirmed}
      />

      {/* 100% Precision Autonomous Detection Logs Modal */}
      <DetectionLogsModal
        isOpen={showDetectionLogsModal}
        onClose={() => setShowDetectionLogsModal(false)}
        detectionLogs={data.detection_logs}
        tenure={{
          vehicle_model: tenure.vehicle_model,
          engine_cc: tenure.engine_cc,
          road_tax: tenure.road_tax,
        }}
      />

      {/* Add / Edit Insurer Quote Modal (Dual-Mode: Upload PDF + Manual Portal Entry) */}
      <ManualQuoteModal
        isOpen={isManualModalOpen}
        onClose={() => {
          setIsManualModalOpen(false);
          setEditingEntry(null);
          setManualModalDefaults({});
        }}
        onSave={handleSaveEntry}
        initialData={editingEntry ? { ...editingEntry, vehicle_age: editingEntry.vehicle_age ?? data?.vehicle_age } : null}
        defaultCompanyName={manualModalDefaults.companyName}
        defaultTab={manualModalDefaults.tab}
        tenureId={tenureId}
        tenureStartDate={tenure?.coverage_start_date}
        vehicleType={tenure?.vehicle_type}
        dynamicAddonCatalog={data?.dynamic_addon_catalog}
        onUploadSuccess={() => fetchComparison()}
      />

      {/* 30-Second Fast Quote Manual Fallback Modal */}
      <FastQuoteModal
        isOpen={isFastQuoteModalOpen}
        onClose={() => setIsFastQuoteModalOpen(false)}
        tenure={tenure}
        onSuccess={async () => {
          await fetchComparison();
        }}
      />

      {/* Unlink Cover Note Confirmation Modal with Download Option */}
      <UnlinkCovernoteModal
        isOpen={showUnlinkModal}
        onClose={() => setShowUnlinkModal(false)}
        onUnlink={performUnlink}
        onDownloadAndUnlink={handleDownloadAndUnlink}
        isUnlinking={isUnlinkingCovernote}
        vehicleNo={tenure?.vehicle_no}
      />

      {/* NCD Entitlement Modal (Strictly Scoped to This Policy Year) */}
      <NcdEntitlementModal
        isOpen={showNcdModal}
        onClose={() => setShowNcdModal(false)}
        tenureId={tenureId}
        ncdData={{
          current: data?.ncd?.current,
          previous: data?.ncd?.previous,
          next: data?.ncd?.next,
          future: data?.ncd?.future,
          source: data?.ncd?.source,
          pdf_ncd: data?.ncd?.pdf_ncd,
          conflict: data?.ncd?.conflict,
          previous_tenure_id: data?.ncd?.previous_tenure_id,
          future_tenure_id: data?.ncd?.future_tenure_id,
          current_period: data?.ncd?.current_period,
          previous_period: data?.ncd?.previous_period,
          next_period: data?.ncd?.next_period,
          future_period: data?.ncd?.future_period,
        }}
        editCurrentNcd={editCurrentNcd}
        setEditCurrentNcd={setEditCurrentNcd}
        editNextNcd={editNextNcd}
        setEditNextNcd={setEditNextNcd}
        pastingPolicyText={pastingPolicyText}
        setPastingPolicyText={setPastingPolicyText}
        onSave={handleSaveNcd}
        onResetToPdf={handleResetNcdToPdf}
        isSaving={savingNcd}
        onUploadPreviousPolicy={handleUploadPreviousPolicy}
        isUploadingPrevPolicy={isUploadingPrevPolicy}
      />

      {/* Adjust Fees & Road Tax Fast Modal */}
      {tenure && (
        <AdjustFeesModal
          isOpen={showAdjustFeesModal}
          onClose={() => setShowAdjustFeesModal(false)}
          tenureId={tenure.id}
          initialRoadTax={tenure.road_tax}
          initialRunnerFee={tenure.runner_fee}
          initialIncludeRoadTax={tenure.include_road_tax !== false}
          initialIncludeRunnerFee={tenure.include_runner_fee !== false}
          engineCapacity={tenure.engine_cc}
          vehicleType={tenure.vehicle_type}
          onSaved={(updated) => {
            setData(updated);
            populateEditInputs(updated.tenure);
            triggerStatus("success", "Fees Updated", "Road Tax & Runner Fee were successfully updated and all quotes recalculated.");
          }}
        />
      )}

      {/* Full Edit Cover Note / Timeline Policy Modal */}
      {tenure && (
        <EditCoverNoteModal
          isOpen={showEditCovernoteModal || Boolean(editingTimelineCard)}
          onClose={() => {
            setShowEditCovernoteModal(false);
            setEditingTimelineCard(null);
          }}
          covernotePolicy={editingTimelineCard || data?.covernote_policy}
          roadTax={editingTimelineCard ? (editingTimelineCard.road_tax ?? 0) : tenure.road_tax}
          runnerFee={editingTimelineCard ? (editingTimelineCard.runner_fee ?? 0) : tenure.runner_fee}
          includeRoadTax={
            editingTimelineCard ? editingTimelineCard.include_road_tax !== false : tenure.include_road_tax !== false
          }
          includeRunnerFee={
            editingTimelineCard ? editingTimelineCard.include_runner_fee !== false : tenure.include_runner_fee !== false
          }
          vehicleModel={tenure.vehicle_model}
          carBrand={tenure.car_brand}
          vehicleType={tenure.vehicle_type}
          tenureId={tenure.id}
          manufactureYear={tenure.manufacture_year}
          dynamicAddonCatalog={data?.dynamic_addon_catalog}
          companyCatalog={getCompanyCatalogFor(
            (editingTimelineCard || data?.covernote_policy)?.company_id,
            (editingTimelineCard || data?.covernote_policy)?.company_name
          )}
          onAddCustomAddon={
            isReadOnly
              ? undefined
              : async (addonLabel) => {
                  await handleUpdateAddonConfig({
                    add_custom_addon: {
                      label: addonLabel,
                      apply_to_covernote: !editingTimelineCard,
                    },
                  });
                }
          }
          title={
            editingTimelineCard
              ? `Edit ${editingTimelineCard.year} Policy (${editingTimelineCard.period})`
              : undefined
          }
          subtitle={
            editingTimelineCard
              ? `Warning: Edits here update the ${editingTimelineCard.period} policy ledger directly.`
              : undefined
          }
          onSave={async (patch) => {
            if (editingTimelineCard) {
              await handlePatchTimelinePolicy(
                editingTimelineCard.tenure_id,
                patch,
                editingTimelineCard.period,
                editingTimelineCard
              );
            } else {
              await handlePatchCovernote(patch);
            }
          }}
        />
      )}

      {confirmDialog && (
        <Dialog
          open={confirmDialog.open}
          onOpenChange={(next) => {
            if (!next && !confirmBusy) setConfirmDialog(null);
          }}
          title={confirmDialog.title}
          description={confirmDialog.description}
          confirmLabel={confirmDialog.confirmLabel}
          confirmVariant={confirmDialog.variant}
          loading={confirmBusy}
          onConfirm={async () => {
            try {
              setConfirmBusy(true);
              await confirmDialog.action();
              setConfirmDialog(null);
            } finally {
              setConfirmBusy(false);
            }
          }}
        />
      )}

      {tenure && (
        <SubagentAssignDialog
          open={subagentModalOpen}
          onOpenChange={(open) => {
            setSubagentModalOpen(open);
            if (!open) {
              setSubagentGatePrompted(false);
              setSubagentGateMessage(null);
              setPendingWorkspaceNav(null);
            }
          }}
          target={{
            tenureId: tenure.id,
            vehicleNo: tenure.vehicle_no,
            customerName: tenure.customer_name,
            isBusinessAccount: Boolean(tenure.subagent?.is_business_account),
            companyName: tenure.subagent?.company_name ?? tenure.customer_name,
            companyVehiclesCount: tenure.subagent?.company_vehicles_count,
            currentMode: tenure.subagent?.mode ?? "unassigned",
            currentSubagentId: tenure.subagent?.subagent_id ?? null,
            currentScope: tenure.subagent?.scope ?? null,
          }}
          subagents={subagents}
          gateMessage={subagentGateMessage}
          onSubagentsChanged={reloadSubagents}
          onAssigned={async (result) => {
            const pending = pendingWorkspaceNav;
            setPendingWorkspaceNav(null);
            setSubagentGatePrompted(false);
            setSubagentGateMessage(null);
            setData((prev) =>
              prev
                ? {
                    ...prev,
                    tenure: {
                      ...prev.tenure,
                      subagent: result.subagent || {
                        mode: result.mode,
                        subagent_id: result.subagent_id,
                        subagent_name: result.subagent_name,
                        whatsapp_number: result.whatsapp_number,
                      },
                    },
                  }
                : prev
            );
            await fetchComparison(true);
            if (pending) {
              navigateComparisonWorkspaceUrl(pending.url, pending.openInNewTab);
            }
          }}
        />
      )}

      {tenure && (
        <AmendPlateModal
          isOpen={amendPlateOpen}
          onClose={() => setAmendPlateOpen(false)}
          initialChassisNo={tenure.chassis_no}
          initialTenureId={tenure.id}
          initialTrackedVehicleId={tenure.tracked_vehicle_id}
          initialCurrentPlate={tenure.vehicle_no}
          onAmended={async () => {
            await fetchComparison(true);
          }}
        />
      )}

      {tenureId && (
        <WhatsAppTeaserModal
          open={whatsappModalOpen}
          onOpenChange={setWhatsappModalOpen}
          tenureId={tenureId}
          pricingPrecision={
            roundingMode === "whole"
              ? "whole"
              : roundingMode === "5cent" || (roundingMode as string) === "bnm5"
                ? "5cent"
                : "exact"
          }
          onConfirmedChange={(confirmed) => setWhatsappConfirmed(Boolean(confirmed))}
          onNotify={triggerStatus}
        />
      )}

      <WorkspaceChangeLogDrawer
        tenureId={changeLogOpen ? tenureId : null}
        vehicleLabel={tenure?.vehicle_no}
        customerName={tenure?.customer_name}
        onClose={() => setChangeLogOpen(false)}
      />
    </div>
  );
}
