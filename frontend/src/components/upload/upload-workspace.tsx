"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowsClockwise,
  ArrowSquareOut,
  CheckCircle,
  CircleNotch,
  ClockCountdown,
  Columns,
  Files,
  FileText,
  Flask,
  Lightning,
  Sparkle,
  Trash,
  Upload,
  Warning,
  WarningCircle,
  WarningOctagon,
  X,
  Plus,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { GeminiQuotaInfoButton, type GeminiQuota } from "@/components/gemini-quota-meter";
import { LiveFleetInspector } from "@/components/upload/LiveFleetInspector";
import { QueueProgressBanner } from "@/components/upload/queue-progress-banner";
import { useUploadQueuePoller } from "@/components/upload/useUploadQueuePoller";
import { AssignLedgerModal } from "@/components/sessions/AssignLedgerModal";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAdminFollow } from "@/components/realtime/AdminFollowProvider";
import { apiErrorMessage } from "@/lib/errors";
import { OpenInNewTabToggle, openTargetRoute, useOpenInNewTabPreference } from "@/hooks/useOpenInNewTabPreference";
import {
  saveStagedQueue,
  loadStagedQueue,
  clearStagedQueue,
} from "@/lib/staged-uploads-storage";

export type UploadMode = "single" | "comparison" | "bulk";

const ACCEPTED_UPLOAD_EXTENSIONS = [".pdf", ".png", ".jpg", ".jpeg", ".webp"];
const ACCEPTED_UPLOAD_MIMES = new Set(["application/pdf", "image/png", "image/jpeg", "image/webp"]);
const ACCEPTED_UPLOAD_ATTR = ".pdf,application/pdf,image/png,image/jpeg,image/webp";

function isSupportedUploadFile(f: File): boolean {
  const lower = f.name.toLowerCase();
  return ACCEPTED_UPLOAD_MIMES.has(f.type) || ACCEPTED_UPLOAD_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

interface UploadWorkspaceProps {
  defaultMode?: UploadMode;
}

type UploadLimits = {
  max_source_pdf_bytes: number;
  max_upload_bytes?: number;
  max_bulk_upload_files?: number;
  comparison_upload_limit?: number | null;
  gemini?: GeminiQuota;
};

type UploadResult = { session_id: string; job_id: string; uploaded_file_id: string; created: boolean };

type JobStatus = {
  state: "queued" | "processing" | "paused_quota" | "paused_user" | "completed" | "failed" | "cancelled";
  progress: number;
  phase?: string;
  paused_reason?: string;
  heartbeat_at?: string | null;
  elapsed_seconds?: number;
  queue_position?: number;
  other_users_count?: number;
  active_users_count?: number;
  error?: { message?: string } | null;
};

interface BulkFileItem {
  id: string;
  file: File;
  status: "staged" | "uploading" | "processing" | "paused_quota" | "paused_user" | "completed" | "failed";
  progress: number;
  phase?: string;
  pausedReason?: string;
  sessionId?: string;
  jobId?: string;
  queuePosition?: number;
  otherUsersCount?: number;
  tenureId?: string;
  plate?: string;
  insurer?: string;
  premium?: string | number;
  ref?: string;
  error?: string;
  needsLedgerAssignment?: boolean;
  unassignedReason?: string | null;
  candidateTenureIds?: string[];
  isReferredCase?: boolean;
  hydrated?: boolean;
  estimatedTokens?: number;
  pageCount?: number;
  isEligible?: boolean;
  warning?: string;
}

async function detectPdfPages(file: File): Promise<number> {
  try {
    const slice = file.slice(0, Math.min(file.size, 512 * 1024));
    const arrayBuffer = await slice.arrayBuffer();
    const decoder = new TextDecoder("latin1");
    const text = decoder.decode(arrayBuffer);

    // Look for /Type /Pages /Count (\d+)
    const countMatches = [...text.matchAll(/\/Type\s*\/Pages[\s\S]*?\/Count\s+(\d+)/g)];
    if (countMatches.length > 0) {
      const counts = countMatches.map((m) => parseInt(m[1], 10)).filter((n) => !isNaN(n));
      if (counts.length > 0) return Math.max(...counts);
    }
    const pageMatches = text.match(/\/Type\s*\/Page\b/g);
    if (pageMatches && pageMatches.length > 0) {
      return pageMatches.length;
    }
  } catch {
    // Fall back to size estimate
  }
  return 1;
}

function estimateStagedFileTokens(file: File, explicitPages?: number): {
  estimatedTokens: number;
  pageCount: number;
  isEligible: boolean;
  warning?: string;
} {
  // Use explicit detected pages if available; otherwise conservative 1.5MB/page scan heuristic
  const estPages =
    explicitPages !== undefined && explicitPages > 0
      ? explicitPages
      : Math.min(6, Math.max(1, Math.round(file.size / 1_500_000)));

  // Insurance quotations average ~2,500 text tokens + 2,000 image tokens = 4,500 per page.
  // Allow 43+ page PDFs (e.g. full Cover Note + PDS booklets) through client staging because
  // backend token preflight automatically strips non-operative PDS/policy wording pages.
  const tokensPerPage = 4_500;
  const estimatedTokens = Math.round(8_500 + estPages * tokensPerPage);
  const exceedsHeuristic = estimatedTokens > 200_000;
  return {
    estimatedTokens,
    pageCount: estPages,
    isEligible: true,
    warning: exceedsHeuristic
      ? `Large PDF (~${estPages} pages) — non-operative PDS pages will be filtered server-side`
      : undefined,
  };
}

const MAX_JOB_WAIT_MS = 30 * 60 * 1000;
const STALE_HEARTBEAT_MS = 60 * 1000;

const PIPELINE_STEPS = [
  { key: "validating_source", label: "PDF Verification & Integrity Check" },
  { key: "extracting", label: "Native Document Layout Analysis" },
  { key: "gemini_ai", label: "Gemini Multimodal AI Extraction" },
  { key: "mapping_benefits", label: "Insurer Policy & Benefit Matching" },
  { key: "saving_review", label: "Workspace Draft Finalization" },
];

function formatBytes(value: number) {
  if (value < 1024 * 1024) return `${Math.max(0, value / 1024).toFixed(0)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function formatElapsed(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(total / 60);
  const remainder = total % 60;
  return minutes ? `${minutes}m ${remainder.toString().padStart(2, "0")}s` : `${remainder}s`;
}

export function extractDateFromFilename(filename: string): { raw: string; formatted: string; iso: string; year: number } | null {
  // Matches YYYYMMDD at start or preceded by delimiter, e.g. 20230830_JRW1813_Quotation_STMB.pdf
  const match = filename.match(/(?:^|[_\-\s])(\d{4})(\d{2})(\d{2})(?:[_\-\s]|\.(?:pdf|png|jpe?g|webp))/i);
  if (match) {
    const [, year, month, day] = match;
    const y = parseInt(year, 10);
    const m = parseInt(month, 10);
    const d = parseInt(day, 10);
    if (y >= 2000 && y <= 2050 && m >= 1 && m <= 12 && d >= 1 && d <= 31) {
      return {
        raw: `${year}${month}${day}`,
        formatted: `${day.padStart(2, "0")}/${month.padStart(2, "0")}/${year}`,
        iso: `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`,
        year: y,
      };
    }
  }
  // Fallback: match 4-digit year (e.g. 2025, 2026)
  const yearMatch = filename.match(/(?:^|[_\-\s])(20\d{2})(?:[_\-\s]|\.(?:pdf|png|jpe?g|webp))/i);
  if (yearMatch) {
    const y = parseInt(yearMatch[1], 10);
    return {
      raw: `${y}`,
      formatted: `${y}`,
      iso: `${y}-01-01`,
      year: y,
    };
  }
  return null;
}

const SPECIAL_PLATE_RE =
  /\b(?:MALAYSIA|PUTRAJAYA|PATRIOT|PERFECT|CHANCELLOR|RIMAU|GOLD|EMADANI|MADANI|MERDEKA|SARAWAK|NBOS|VIP|BAMBEE|SUKOM|WAWASAN|PETRA|LOTUS|SATRIA|TIARA|PERDANA|JAGUH|KRISS|PROTON|PERODUA|NAZA|VISIT|G1M|1M4U|IM4U|T1M|K1M|M1M|NAAM|UNIMAS|UNISZA|UNIMAP|IIUM|UIAM|UITM|USIM|UTEM|UTHM|UPSI|USM|UTM|UKM|UPM|UUM|UMS|UMP|UMT|UMK|UPNM|MMU)\s*\d{1,4}\b/g;

export function extractPlateFromFilename(filename: string): string | null {
  if (!filename) return null;
  const stem = filename
    .trim()
    .replace(/\.(?:pdf|png|jpe?g|webp)$/i, "")
    .toUpperCase()
    .replace(/[_\-.]+/g, " ");
  // Strip YYYYMMDD dates so they are not misread as digits
  const scrubbed = stem.replace(/\b(?:19|20)\d{6}\b/g, " ");
  const specialMatches = scrubbed.match(SPECIAL_PLATE_RE) || [];
  for (const m of specialMatches) {
    return m.replace(/\s+/g, "");
  }
  const stdMatches = scrubbed.match(/\b[A-Z]{1,3}\s*\d{1,4}\s*[A-Z]?\b/g) || [];
  for (const cand of stdMatches) {
    const compact = cand.replace(/\s+/g, "");
    if (
      /^(?:20\d{2}|19\d{2}|PDF|REF|STMB|AMGEN|QBE|PDS|MMIP|CN)$/.test(compact) ||
      /^(?:V|P|Q|PAGE|REV|VER|REF)\d{1,2}$/.test(compact)
    ) {
      continue;
    }
    return compact;
  }
  return null;
}

export function UploadWorkspace({ defaultMode = "comparison" }: UploadWorkspaceProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, loading: authLoading } = useAuth();
  const { reportActivity } = useAdminFollow();
  const canManageAiSettings = Boolean(user && ["dev", "admin"].includes(user.role));
  const existingTenureId = searchParams.get("tenure_id");

  const [mode, setMode] = useState<UploadMode>(defaultMode);

  useEffect(() => {
    setMode(defaultMode);
  }, [defaultMode]);

  useEffect(() => {
    const modeLabel =
      mode === "comparison"
        ? "Marketing Comparison Upload"
        : mode === "single"
        ? "Single Quotation Upload"
        : "Fleet Bulk Upload";
    reportActivity({
      page_kind: "upload",
      page_label: "Upload Screen",
      resource_scope: "upload",
      action_label: modeLabel,
    });
  }, [mode, reportActivity]);

  const handleTabChange = (newMode: UploadMode) => {
    setMode(newMode);
    if (newMode === "comparison") {
      router.push("/upload/marketing-comparison" as Route);
    } else if (newMode === "single") {
      router.push("/upload/single" as Route);
    } else if (newMode === "bulk") {
      router.push("/upload/fleet" as Route);
    }
  };

  // Single upload state
  const [file, setFile] = useState<File | null>(null);
  const [enhanced, setEnhanced] = useState(true);
  const [isTestUpload, setIsTestUpload] = useState(false);
  const [uploadDocMode, setUploadDocMode] = useState<"auto" | "quotation" | "covernote" | "ref">("auto");
  const [assignModalItem, setAssignModalItem] = useState<BulkFileItem | null>(null);
  const [singleAssignInfo, setSingleAssignInfo] = useState<{
    sessionId: string;
    filename: string;
    plate?: string | null;
    unassignedReason?: string | null;
    candidateTenureIds?: string[];
  } | null>(null);
  const [refTargetTenure, setRefTargetTenure] = useState<{
    id: string;
    vehicle_no: string;
    customer_name?: string | null;
    coverage_start_date?: string | null;
    coverage_end_date?: string | null;
    stage?: string | null;
  } | null>(null);
  const [refLedgerSearch, setRefLedgerSearch] = useState("");
  const [refLedgerOptions, setRefLedgerOptions] = useState<
    Array<{
      id: string;
      vehicle_no: string;
      customer_name?: string | null;
      coverage_start_date?: string | null;
      coverage_end_date?: string | null;
      stage?: string | null;
    }>
  >([]);
  const [refLedgerLoading, setRefLedgerLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [creatingBlank, setCreatingBlank] = useState(false);
  const [error, setError] = useState("");
  const [limits, setLimits] = useState<UploadLimits | null>(null);
  const [limitsLoading, setLimitsLoading] = useState(true);
  const [limitsFailed, setLimitsFailed] = useState(false);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const dragCounter = useRef(0);
  const mounted = useRef(true);
  const cancelRequested = useRef(false);
  const idempotencyKey = useRef("");
  const pollingStartedAt = useRef(0);
  const activeJobId = useRef<string | null>(null);
  const activeSessionId = useRef<string | null>(null);
  const redirectedRef = useRef(false);

  const [bulkFiles, setBulkFiles] = useState<BulkFileItem[]>([]);
  const [bulkProcessing, setBulkProcessing] = useState(false);
  const [bulkNotice, setBulkNotice] = useState("");
  const [activeUploadRunId, setActiveUploadRunId] = useState<string | null>(null);
  const [redetectingItemId, setRedetectingItemId] = useState<string | null>(null);
  const [bulkStatusFilter, setBulkStatusFilter] = useState<"all" | "failed" | "completed">("all");
  const replaceInputRef = useRef<HTMLInputElement | null>(null);
  const replaceTargetIdRef = useRef<string | null>(null);
  const { toast } = useToast();
  const { openInNewTab, setOpenInNewTab } = useOpenInNewTabPreference();

  const handleRedetectBulkItem = async (item: BulkFileItem) => {
    if (!item.sessionId) return;
    setRedetectingItemId(item.id);
    try {
      const res = await api<{
        success: boolean;
        vehicle_plate?: string;
        detected_company?: string;
        total_premium?: string | number;
        message?: string;
      }>(`/sessions/${item.sessionId}/rescan`, {
        method: "POST",
        body: JSON.stringify({ mode: "in_place", engine: "deep" }),
      });
      if (res?.success) {
        setBulkFiles((prev) =>
          prev.map((i) =>
            i.id === item.id
              ? {
                ...i,
                status: "completed",
                plate: res.vehicle_plate || i.plate,
                insurer: res.detected_company || i.insurer,
                premium: res.total_premium || i.premium,
                error: undefined,
              }
              : i
          )
        );
      }
    } catch (err: any) {
      toast("Re-detection failed: " + (err?.message || "Error"), "error");
    } finally {
      setRedetectingItemId(null);
    }
  };

  const maximum = limits?.max_source_pdf_bytes || limits?.max_upload_bytes || 20 * 1024 * 1024;
  const rawCompLimit = limits?.comparison_upload_limit;
  const maxBulkLimit =
    mode === "comparison"
      ? typeof rawCompLimit === "number" && rawCompLimit >= 1
        ? rawCompLimit
        : Infinity
      : limits?.max_bulk_upload_files || 100;
  const isUnlimitedQueue = !Number.isFinite(maxBulkLimit);
  const gemini = limits?.gemini;
  const aiChecked = !authLoading && !limitsLoading;
  const aiAvailable = Boolean(gemini?.active);
  const enqueuingRef = useRef(false);

  const effectiveTargetTenureId =
    existingTenureId || (uploadDocMode === "ref" ? refTargetTenure?.id || null : null);

  useUploadQueuePoller({
    bulkFiles,
    setBulkFiles,
    existingTenureId: effectiveTargetTenureId,
  });

  useEffect(() => {
    if (uploadDocMode !== "ref" || existingTenureId) return;
    let active = true;
    const timer = window.setTimeout(() => {
      setRefLedgerLoading(true);
      const params = new URLSearchParams({ page: "1", page_size: refLedgerSearch.trim() ? "15" : "8" });
      if (refLedgerSearch.trim()) params.set("search", refLedgerSearch.trim());
      api<{ items?: typeof refLedgerOptions }>(`/tenures?${params.toString()}`)
        .then((res) => {
          if (active) setRefLedgerOptions(res.items || []);
        })
        .catch(() => {
          if (active) setRefLedgerOptions([]);
        })
        .finally(() => {
          if (active) setRefLedgerLoading(false);
        });
    }, 220);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [uploadDocMode, existingTenureId, refLedgerSearch]);

  // Restore staged queue on mount so staged PDFs never vanish (skip when targeting an existing ledger)
  const hasRestoredQueue = useRef(false);
  useEffect(() => {
    if (hasRestoredQueue.current) return;
    hasRestoredQueue.current = true;
    if (existingTenureId) return;

    loadStagedQueue()
      .then((stored) => {
        if (!mounted.current || !stored || stored.length === 0) return;
        const normalized = stored.map((item) =>
          item.status === "uploading" && !item.jobId
            ? { ...item, status: "staged" as const, progress: 0 }
            : item
        );
        setBulkFiles((current) => {
          if (current.length > 0) return current;
          if (
            normalized.some(
              (item) => item.status === "processing" && Boolean(item.jobId)
            )
          ) {
            setBulkProcessing(true);
          }
          return normalized;
        });
      })
      .catch(() => { });
  }, [existingTenureId]);

  // Automatically clear bulkProcessing and handle comparison redirect once all jobs finish
  useEffect(() => {
    if (!bulkProcessing || enqueuingRef.current) return;
    if (bulkFiles.length === 0) {
      setBulkProcessing(false);
      return;
    }
    const stillActive = bulkFiles.some(
      (f) => f.status === "uploading" || f.status === "processing"
    );
    if (!stillActive) {
      setBulkProcessing(false);
      const failedNow = bulkFiles.filter((f) => f.status === "failed").length;
      const doneNow = bulkFiles.filter((f) => f.status === "completed").length;
      if (failedNow > 0) {
        setBulkNotice(
          `${doneNow} of ${bulkFiles.length} uploaded · ${failedNow} failed — retry or replace failed files below without leaving this batch`
        );
        return;
      }
      if (mode === "comparison" && !redirectedRef.current && doneNow > 0) {
        const fallbackTenure = effectiveTargetTenureId || bulkFiles.find((f) => f.tenureId)?.tenureId;
        if (fallbackTenure) {
          redirectedRef.current = true;
          const targetUrl = `/comparison?tenure_id=${fallbackTenure}&from_upload=true`;
          openTargetRoute(targetUrl, {
            openInNewTab,
            router,
            onBlocked: () => setBulkNotice("Upload complete. Pop-up blocked — click Compare below to open in a new tab."),
          });
        }
      }
    }
  }, [bulkFiles, bulkProcessing, existingTenureId, mode, openInNewTab, router]);

  // Persist staged queue across tab reloads/crashes
  useEffect(() => {
    if (!hasRestoredQueue.current) return;
    saveStagedQueue(bulkFiles).catch(() => { });
  }, [bulkFiles]);

  async function fetchLimits() {
    if (authLoading) return;
    setLimitsLoading(true);
    setLimitsFailed(false);
    const limitsEndpoint = canManageAiSettings ? "/settings/limits" : "/upload/limits";
    try {
      const res = await api<UploadLimits>(limitsEndpoint);
      if (mounted.current) {
        setLimits(res);
        setLimitsFailed(false);
      }
    } catch {
      if (mounted.current) {
        setLimits(null);
        setLimitsFailed(true);
      }
    } finally {
      if (mounted.current) {
        setLimitsLoading(false);
      }
    }
  }

  useEffect(() => {
    mounted.current = true;
    if (authLoading) return;
    void fetchLimits();
    return () => {
      mounted.current = false;
      cancelRequested.current = true;
    };
  }, [authLoading, canManageAiSettings]);

  const [probingGemini, setProbingGemini] = useState(false);

  async function handleProbeGemini() {
    setProbingGemini(true);
    try {
      const res = await api<{ gemini: GeminiQuota }>("/settings/gemini/probe", { method: "POST" });
      if (res?.gemini) {
        setLimits((prev) => (prev ? { ...prev, gemini: res.gemini } : prev));
      }
    } catch (err) {
      console.error("Gemini probe failed:", err);
    } finally {
      setProbingGemini(false);
    }
  }

  // --------------------------------------------------------------------------
  // Single Upload Handlers
  // --------------------------------------------------------------------------
  function selectFile(nextFile: File | null) {
    setError("");
    setJob(null);
    activeJobId.current = null;
    cancelRequested.current = false;
    if (nextFile && !isSupportedUploadFile(nextFile)) {
      setFile(null);
      setError("Choose a PDF or image (PNG/JPG/WEBP) quotation.");
      return;
    }
    if (nextFile && nextFile.size > maximum) {
      setFile(null);
      setError(`This PDF exceeds the ${formatBytes(maximum)} upload limit.`);
      return;
    }
    setFile(nextFile);
    idempotencyKey.current = nextFile ? crypto.randomUUID() : "";
  }

  function handleSingleDragEnter(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current += 1;
    if (e.dataTransfer.items && e.dataTransfer.items.length > 0) {
      setIsDragging(true);
    }
  }

  function handleSingleDragOver(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    e.dataTransfer.dropEffect = "copy";
    if (!isDragging) {
      setIsDragging(true);
    }
  }

  function handleSingleDragLeave(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current -= 1;
    if (dragCounter.current <= 0) {
      dragCounter.current = 0;
      setIsDragging(false);
    }
  }

  function handleSingleDrop(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current = 0;
    setIsDragging(false);
    if (loading) return;

    const dropped = Array.from(e.dataTransfer.files || []);
    if (dropped.length > 1) {
      handleTabChange("bulk");
      addBulkFiles(dropped);
      return;
    }

    const droppedFile = dropped[0] || null;
    if (droppedFile) {
      selectFile(droppedFile);
    }
  }

  async function waitForJob(result: UploadResult) {
    activeJobId.current = result.job_id;
    pollingStartedAt.current = Date.now();
    while (mounted.current && !cancelRequested.current) {
      const response = await api<{ job: JobStatus }>(`/jobs/${result.job_id}`);
      if (!mounted.current || cancelRequested.current) return;
      setJob(response.job);
      if (response.job.state !== "paused_quota" && response.job.state !== "paused_user") {
        if (Date.now() - pollingStartedAt.current > MAX_JOB_WAIT_MS) {
          throw new Error("Preparation is taking longer than expected. The job is still safe; open Sessions to check it.");
        }
      }
      if (response.job.state === "completed") {
        if (!isTestUpload && !effectiveTargetTenureId) {
          try {
            const sRes = await api<{
              session: {
                tenure_id?: string | null;
                needs_ledger_assignment?: boolean;
                unassigned_reason?: string | null;
                candidate_tenure_ids?: string[];
                vehicle_plate?: string | null;
                detected_ref_plate?: string | null;
              };
            }>(`/sessions/${result.session_id}`);
            if (sRes?.session?.needs_ledger_assignment && !sRes.session.tenure_id) {
              setSingleAssignInfo({
                sessionId: result.session_id,
                filename: file?.name || "Quotation.pdf",
                plate: sRes.session.detected_ref_plate || sRes.session.vehicle_plate || null,
                unassignedReason: sRes.session.unassigned_reason || null,
                candidateTenureIds: Array.isArray(sRes.session.candidate_tenure_ids)
                  ? sRes.session.candidate_tenure_ids
                  : [],
              });
              return;
            }
          } catch {
            // Fall through to workspace view cleanly
          }
        }
        const targetUrl = isTestUpload
          ? `/sessions/sandbox/${result.session_id}`
          : `/sessions/${result.session_id}`;
        openTargetRoute(targetUrl, {
          openInNewTab,
          router,
          onBlocked: () => setError("Session ready, but pop-up was blocked. Allow pop-ups or open from Sessions."),
        });
        return;
      }
      if (response.job.state === "failed" || response.job.state === "cancelled") {
        const stepName = PIPELINE_STEPS.find((s) => s.key === response.job.phase)?.label;
        const prefix = stepName ? `Failed at [${stepName}]: ` : "";
        throw new Error(prefix + (response.job.error?.message || "The quotation could not be prepared. Try again."));
      }
      if (response.job.state === "processing" && response.job.heartbeat_at) {
        const heartbeatAge = Date.now() - new Date(response.job.heartbeat_at).getTime();
        if (heartbeatAge > STALE_HEARTBEAT_MS) {
          throw new Error("The preparation worker stopped responding. The job can be retried safely from Sessions.");
        }
      }
      await new Promise((resolve) => window.setTimeout(resolve, 800));
    }
  }

  async function submitSingle(event: React.FormEvent) {
    event.preventDefault();
    if (!file || loading) return;
    if (!aiChecked) return;
    if (limitsFailed) {
      setError("Unable to verify AI Engine status. Please retry checking limits before uploading.");
      return;
    }
    if (!aiAvailable) {
      setError("Gemini AI is required for accurate 100% quotation extraction. Please configure an active Gemini key in Settings before uploading.");
      return;
    }
    if (!idempotencyKey.current) idempotencyKey.current = crypto.randomUUID();
    cancelRequested.current = false;
    setLoading(true);
    setError("");
    setJob(null);
    const form = new FormData();
    form.append("file", file);
    form.append("enhanced_reading", String(enhanced));
    form.append("is_test", String(isTestUpload));
    form.append("upload_mode", mode);
    if (uploadDocMode !== "auto") {
      form.append("document_mode", uploadDocMode);
    }
    if (effectiveTargetTenureId) {
      form.append("tenure_id", effectiveTargetTenureId);
    }
    try {
      let runId = activeUploadRunId;
      if (!runId) {
        try {
          const runRes = await api<{ run: { id: string } }>("/upload-runs", {
            method: "POST",
            body: JSON.stringify({
              title: file.name || "Single Quotation",
              mode,
              tenure_id: effectiveTargetTenureId || null,
              is_test: isTestUpload,
              total_files: 1,
            }),
          });
          if (runRes?.run?.id) {
            runId = runRes.run.id;
            setActiveUploadRunId(runId);
          }
        } catch {
          // Non-blocking: upload proceeds even if run creation fails
        }
      }
      if (runId) {
        form.append("upload_run_id", runId);
      }
      const result = await api<UploadResult>("/uploads", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey.current },
        body: form,
      });
      activeSessionId.current = result.session_id;
      await waitForJob(result);
    } catch (err) {
      if (!cancelRequested.current) {
        setError(apiErrorMessage(err));
      }
    } finally {
      if (mounted.current) setLoading(false);
    }
  }

  async function cancelPreparation() {
    cancelRequested.current = true;
    const jobId = activeJobId.current;
    const sessionId = activeSessionId.current;
    activeJobId.current = null;
    activeSessionId.current = null;
    setLoading(false);
    setJob(null);
    setFile(null);
    setError("");
    if (sessionId) {
      try {
        await api(`/sessions/${sessionId}`, { method: "DELETE" });
      } catch {
        if (jobId) {
          api(`/jobs/${jobId}/cancel`, { method: "POST" }).catch(() => { });
        }
      }
    } else if (jobId) {
      try {
        await api(`/jobs/${jobId}/cancel`, { method: "POST" });
      } catch {
        // Ignored
      }
    }
  }

  // --------------------------------------------------------------------------
  // Bulk & Comparison Upload Handlers
  // --------------------------------------------------------------------------
  function addBulkFiles(newFiles: File[]) {
    setBulkNotice("");
    const validPdfs: File[] = [];
    let oversizedCount = 0;
    let nonPdfCount = 0;

    for (const f of newFiles) {
      if (!isSupportedUploadFile(f)) {
        nonPdfCount += 1;
        continue;
      }
      if (f.size > maximum) {
        oversizedCount += 1;
        continue;
      }
      validPdfs.push(f);
    }

    const notices: string[] = [];
    if (nonPdfCount > 0 || oversizedCount > 0) {
      notices.push(
        `Ignored ${nonPdfCount ? `${nonPdfCount} non-PDF/image file(s)` : ""}${nonPdfCount && oversizedCount ? " and " : ""}${oversizedCount ? `${oversizedCount} file(s) exceeding ${formatBytes(maximum)}` : ""
        }.`
      );
    }

    // If all previously staged/queued files are already finished, start a clean fresh batch
    const allExistingFinished =
      bulkFiles.length > 0 &&
      !bulkProcessing &&
      bulkFiles.every((b) => b.status === "completed" || b.status === "failed");
    const retainedBulkFiles = allExistingFinished ? [] : bulkFiles;
    if (allExistingFinished) {
      setActiveUploadRunId(null);
      redirectedRef.current = false;
    }

    const existingNames = new Set(retainedBulkFiles.map((b) => b.file.name.toLowerCase()));
    const eligiblePdfs: File[] = [];
    let duplicateCount = 0;

    for (const f of validPdfs) {
      const lowerName = f.name.toLowerCase();
      // Exact duplicate by filename within the active staged batch
      if (existingNames.has(lowerName)) {
        duplicateCount += 1;
        continue;
      }

      existingNames.add(lowerName);
      eligiblePdfs.push(f);
    }

    if (duplicateCount > 0) {
      notices.push(`Skipped ${duplicateCount} duplicate file(s) with identical filenames.`);
    }

    // Non-blocking informational hint if comparison filenames appear to span multiple plates/years
    if (mode === "comparison" && !existingTenureId && eligiblePdfs.length > 0) {
      const allBatchNames = [...retainedBulkFiles.map((b) => b.file.name), ...eligiblePdfs.map((f) => f.name)];
      const detectedPlates = new Set(allBatchNames.map((n) => extractPlateFromFilename(n)).filter(Boolean));
      const detectedYears = new Set(
        allBatchNames.map((n) => extractDateFromFilename(n)?.year).filter((y): y is number => typeof y === "number")
      );
      if (detectedPlates.size > 1 || detectedYears.size > 1) {
        notices.push(
          "Multiple plates or years detected in filenames — each quotation will automatically match or create its own vehicle comparison ledger."
        );
      }
    }

    if (notices.length > 0) {
      setBulkNotice(notices.join(" "));
    }

    setBulkFiles((prev) => {
      const baseList =
        prev.length > 0 &&
        !bulkProcessing &&
        prev.every((b) => b.status === "completed" || b.status === "failed")
          ? []
          : prev;
      const currentCount = baseList.length;
      const availableSlots = Math.max(0, maxBulkLimit - currentCount);

      if (availableSlots <= 0) {
        setBulkNotice(`Bulk upload limit reached (${maxBulkLimit} PDFs maximum).`);
        return baseList;
      }

      const toAdd = eligiblePdfs.slice(0, availableSlots);
      if (eligiblePdfs.length > availableSlots) {
        setBulkNotice(
          `Added ${availableSlots} PDF(s). Remaining ${eligiblePdfs.length - availableSlots} file(s) omitted (limit is ${maxBulkLimit}).`
        );
      }

      const newItems: BulkFileItem[] = toAdd.map((f) => {
        const est = estimateStagedFileTokens(f);
        return {
          id: crypto.randomUUID(),
          file: f,
          status: "staged",
          progress: 0,
          estimatedTokens: est.estimatedTokens,
          pageCount: est.pageCount,
          isEligible: est.isEligible,
          warning: est.warning,
        };
      });

      // Asynchronously refine page count and token limits via binary PDF inspection
      newItems.forEach((item) => {
        detectPdfPages(item.file)
          .then((detectedPages) => {
            if (detectedPages > 0) {
              setBulkFiles((current) =>
                current.map((curr) => {
                  if (curr.id !== item.id) return curr;
                  const refined = estimateStagedFileTokens(curr.file, detectedPages);
                  return {
                    ...curr,
                    pageCount: refined.pageCount,
                    estimatedTokens: refined.estimatedTokens,
                    isEligible: refined.isEligible,
                    warning: refined.warning,
                  };
                })
              );
            }
          })
          .catch(() => { });
      });

      return [...baseList, ...newItems];
    });
  }

  function removeBulkFile(id: string) {
    if (bulkProcessing) return;
    setBulkFiles((prev) => prev.filter((item) => item.id !== id));
    setBulkNotice("");
  }

  function clearBulkFiles() {
    if (bulkProcessing) return;
    setBulkFiles([]);
    setActiveUploadRunId(null);
    setBulkNotice("");
    clearStagedQueue().catch(() => { });
  }

  async function cancelBulkItem(item: BulkFileItem) {
    setBulkFiles((prev) => prev.filter((i) => i.id !== item.id));
    if (item.sessionId) {
      try {
        await api(`/sessions/${item.sessionId}`, { method: "DELETE" });
      } catch {
        if (item.jobId) {
          api(`/jobs/${item.jobId}/cancel`, { method: "POST" }).catch(() => { });
        }
      }
    } else if (item.jobId) {
      api(`/jobs/${item.jobId}/cancel`, { method: "POST" }).catch(() => { });
    }
  }

  async function cancelAllBulk() {
    cancelRequested.current = true;
    const activeItems = bulkFiles.filter(
      (i) => (i.status === "uploading" || i.status === "processing") && i.sessionId
    );
    setBulkProcessing(false);
    setBulkFiles([]);
    setActiveUploadRunId(null);
    setBulkNotice("Batch stopped. Cancelled sessions have been deleted.");
    clearStagedQueue().catch(() => { });
    for (const item of activeItems) {
      if (item.sessionId) {
        api(`/sessions/${item.sessionId}`, { method: "DELETE" }).catch(() => { });
      }
    }
  }

  async function startBulkUpload() {
    if (bulkFiles.length === 0 || bulkProcessing) return;
    if (!aiChecked) return;
    if (limitsFailed) {
      setBulkNotice("Unable to verify AI Engine status. Please retry checking limits before uploading.");
      return;
    }
    if (!aiAvailable) {
      setBulkNotice("Gemini AI is required for accurate 100% quotation extraction. Please configure an active Gemini key in Settings before uploading.");
      return;
    }
    cancelRequested.current = false;
    enqueuingRef.current = true;
    setBulkProcessing(true);
    setBulkNotice("");

    const stagedItems = bulkFiles.filter(
      (f) => (f.status === "staged" || f.status === "failed") && f.isEligible !== false
    );
    if (stagedItems.length === 0) {
      enqueuingRef.current = false;
      setBulkProcessing(false);
      if (bulkFiles.some((f) => f.isEligible === false)) {
        setBulkNotice("All remaining staged files exceed the 200k TPM safe ceiling and cannot be processed.");
      }
      return;
    }

    setBulkFiles((prev) =>
      prev.map((i) =>
        stagedItems.some((s) => s.id === i.id) ? { ...i, status: "uploading", progress: 10, error: undefined } : i
      )
    );

    const CHUNK_SIZE = 3;
    let queuedCount = 0;

    let batchRunId = activeUploadRunId;
    if (!batchRunId) {
      try {
        const firstFileName = stagedItems[0]?.file?.name || "Batch Upload";
        const defaultTitle =
          stagedItems.length === 1
            ? firstFileName
            : `${mode === "comparison" ? "Comparison" : "Fleet"} Batch (${stagedItems.length} PDFs) · ${firstFileName}`;
        const runRes = await api<{ run: { id: string } }>("/upload-runs", {
          method: "POST",
          body: JSON.stringify({
            title: defaultTitle,
            mode,
            tenure_id: effectiveTargetTenureId || null,
            is_test: isTestUpload,
            total_files: stagedItems.length,
          }),
        });
        if (runRes?.run?.id) {
          batchRunId = runRes.run.id;
          setActiveUploadRunId(batchRunId);
        }
      } catch {
        // Non-blocking fallback
      }
    }

    try {
      for (let c = 0; c < stagedItems.length; c += CHUNK_SIZE) {
        if (!mounted.current || cancelRequested.current) break;
        const currentChunk = stagedItems.slice(c, c + CHUNK_SIZE);

        await Promise.all(
          currentChunk.map(async (item) => {
            let result: UploadResult | null = null;
            let lastErr: any = null;

            // Retry loop for rate limit backoff (including 429 RATE_LIMIT_UPLOAD_ATTEMPTS) and transient errors
            for (let attempt = 1; attempt <= 4; attempt++) {
              if (!mounted.current || cancelRequested.current) break;
              try {
                const form = new FormData();
                form.append("file", item.file);
                form.append("enhanced_reading", String(enhanced));
                form.append("is_test", String(isTestUpload));
                form.append("upload_mode", mode);
                if (uploadDocMode !== "auto") {
                  form.append("document_mode", uploadDocMode);
                }
                if (batchRunId) {
                  form.append("upload_run_id", batchRunId);
                }
                if (effectiveTargetTenureId) {
                  form.append("tenure_id", effectiveTargetTenureId);
                }

                result = await api<UploadResult>("/uploads", {
                  method: "POST",
                  headers: { "Idempotency-Key": crypto.randomUUID() },
                  body: form,
                });
                break;
              } catch (err: any) {
                lastErr = err;
                const errMsg = (err?.message || "").toLowerCase();
                const isRateLimit =
                  err?.status === 429 ||
                  errMsg.includes("429") ||
                  errMsg.includes("too many") ||
                  errMsg.includes("rate") ||
                  errMsg.includes("busy") ||
                  errMsg.includes("capacity") ||
                  errMsg.includes("exhausted") ||
                  errMsg.includes("quota");

                if (attempt < 4 && isRateLimit) {
                  const waitSec = attempt * 5;
                  setBulkNotice(
                    `${queuedCount} of ${stagedItems.length} queued; continuing after rate-limit window (${waitSec}s)...`
                  );
                  setBulkFiles((prev) =>
                    prev.map((i) =>
                      i.id === item.id
                        ? {
                          ...i,
                          status: "uploading",
                          error: `Queue rate-limit window active. Resuming in ${waitSec}s (attempt ${attempt}/4)...`,
                        }
                        : i
                    )
                  );
                  await new Promise((resolve) => setTimeout(resolve, waitSec * 1000));
                } else if (attempt < 3 && !errMsg.includes("exceeds") && !errMsg.includes("invalid")) {
                  await new Promise((resolve) => setTimeout(resolve, 1500));
                } else {
                  break;
                }
              }
            }

            if (result) {
              queuedCount += 1;
              setBulkFiles((prev) =>
                prev.map((i) =>
                  i.id === item.id
                    ? {
                      ...i,
                      sessionId: result!.session_id,
                      jobId: result!.job_id,
                      status: "processing",
                      progress: 25,
                      error: undefined,
                    }
                    : i
                )
              );
            } else {
              setBulkFiles((prev) =>
                prev.map((i) =>
                  i.id === item.id
                    ? { ...i, status: "failed", error: apiErrorMessage(lastErr) }
                    : i
                )
              );
            }
          })
        );

        if (!mounted.current || cancelRequested.current) break;

        if (c + CHUNK_SIZE < stagedItems.length) {
          await new Promise((resolve) => setTimeout(resolve, 400));
        }
      }
    } finally {
      enqueuingRef.current = false;
      if (mounted.current && !cancelRequested.current) {
        setBulkNotice((prev) => (prev.includes("failed") ? prev : ""));
      }
    }
  }

  async function uploadSingleReplacementOrRetry(item: BulkFileItem, fileToUpload: File) {
    const targetTenureId =
      effectiveTargetTenureId ||
      item.tenureId ||
      bulkFiles.find((f) => f.tenureId)?.tenureId ||
      undefined;

    if (item.sessionId) {
      await api(`/sessions/${item.sessionId}`, { method: "DELETE" }).catch(() => undefined);
    }

    setBulkFiles((prev) =>
      prev.map((i) =>
        i.id === item.id
          ? {
              ...i,
              file: fileToUpload,
              status: "uploading",
              progress: 15,
              sessionId: undefined,
              jobId: undefined,
              error: undefined,
            }
          : i
      )
    );
    setBulkProcessing(true);

    try {
      const form = new FormData();
      form.append("file", fileToUpload);
      form.append("enhanced_reading", String(enhanced));
      form.append("is_test", String(isTestUpload));
      form.append("upload_mode", mode);
      if (uploadDocMode !== "auto") {
        form.append("document_mode", uploadDocMode);
      }
      if (activeUploadRunId) {
        form.append("upload_run_id", activeUploadRunId);
      }
      if (targetTenureId) {
        form.append("tenure_id", targetTenureId);
      }
      const res = await api<UploadResult>("/uploads", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: form,
      });
      setBulkFiles((prev) =>
        prev.map((i) =>
          i.id === item.id
            ? {
                ...i,
                sessionId: res.session_id,
                jobId: res.job_id,
                status: "processing",
                progress: 25,
                error: undefined,
              }
            : i
        )
      );
    } catch (err: any) {
      const msg = apiErrorMessage(err);
      setBulkFiles((prev) =>
        prev.map((i) => (i.id === item.id ? { ...i, status: "failed", error: msg } : i))
      );
      toast(`Retry failed for ${fileToUpload.name}: ${msg}`, "error");
    }
  }

  async function handleRetrySingleBulkItem(item: BulkFileItem) {
    if (bulkProcessing) return;
    if (!aiChecked || !aiAvailable) {
      toast(
        limitsFailed
          ? "Unable to verify AI Engine status. Please retry."
          : "Gemini AI is required. Please configure an active Gemini key in Settings.",
        "error"
      );
      return;
    }
    await uploadSingleReplacementOrRetry(item, item.file);
  }

  async function handleRetryFailedBulk() {
    if (bulkProcessing) return;
    if (!aiChecked || !aiAvailable) {
      toast(
        limitsFailed
          ? "Unable to verify AI Engine status. Please retry."
          : "Gemini AI is required. Please configure an active Gemini key in Settings.",
        "error"
      );
      return;
    }
    const failedItems = bulkFiles.filter((f) => f.status === "failed");
    if (failedItems.length === 0) return;

    const serverFailedItems = failedItems.filter((f) => Boolean(f.jobId));
    const preSessionFailedItems = failedItems.filter((f) => !f.jobId);

    setBulkNotice("");
    setBulkProcessing(true);

    if (activeUploadRunId && serverFailedItems.length > 0) {
      try {
        await api(`/upload-runs/${activeUploadRunId}/retry-failed`, { method: "POST" });
        setBulkFiles((prev) =>
          prev.map((i) =>
            i.status === "failed" && i.jobId
              ? { ...i, status: "processing", progress: 15, error: undefined }
              : i
          )
        );
      } catch (err: any) {
        toast("Could not re-queue failed server jobs: " + apiErrorMessage(err), "error");
      }
    } else {
      for (const item of serverFailedItems) {
        await uploadSingleReplacementOrRetry(item, item.file);
      }
    }

    for (const item of preSessionFailedItems) {
      await uploadSingleReplacementOrRetry(item, item.file);
    }
  }

  async function handleReplacePdfPicked(event: React.ChangeEvent<HTMLInputElement>) {
    const newFile = event.target.files?.[0];
    event.target.value = "";
    const targetId = replaceTargetIdRef.current;
    replaceTargetIdRef.current = null;
    if (!newFile || !targetId) return;

    if (!isSupportedUploadFile(newFile)) {
      toast("Please choose a valid PDF or image (PNG/JPG/WEBP) file.", "error");
      return;
    }
    if (newFile.size > maximum) {
      toast(`This PDF exceeds the ${formatBytes(maximum)} upload limit.`, "error");
      return;
    }

    const item = bulkFiles.find((f) => f.id === targetId);
    if (!item) return;
    await uploadSingleReplacementOrRetry(item, newFile);
  }

  async function pollBulkJob(itemId: string, sessionId: string, jobId: string) {
    const start = Date.now();
    while (mounted.current) {
      if (Date.now() - start > MAX_JOB_WAIT_MS) {
        setBulkFiles((prev) =>
          prev.map((i) =>
            i.id === itemId ? { ...i, status: "failed", error: "Extraction timed out." } : i
          )
        );
        return;
      }

      try {
        const res = await api<{ job: JobStatus }>(`/jobs/${jobId}`);
        const currentJob = res.job;

        if (currentJob.state === "completed") {
          try {
            const sRes = await api<{
              session: {
                vehicle_plate?: string;
                detected_company?: string;
                total_premium?: string | number;
                quotation_ref?: string;
                tenure_id?: string;
                document_type?: string;
                is_referred_case?: boolean;
                needs_ledger_assignment?: boolean;
                unassigned_reason?: string | null;
                candidate_tenure_ids?: string[];
                detected_ref_plate?: string | null;
              };
            }>(`/sessions/${sessionId}`);

            const resolvedTenureId = sRes.session.tenure_id || effectiveTargetTenureId;

            const isCoverNote =
              sRes.session.document_type === "covernote" ||
              /cover[\s_-]*note/i.test(bulkFiles.find((f) => f.id === itemId)?.file?.name || "");

            if (isCoverNote && resolvedTenureId) {
              const currentPlate = sRes.session.vehicle_plate || bulkFiles.find((f) => f.id === itemId)?.file?.name || "Vehicle";
              let existingBatch: any = null;
              try {
                const raw = localStorage.getItem("rl_latest_policy_issue");
                if (raw) {
                  const p = JSON.parse(raw);
                  if (p && p.timestamp && Date.now() - p.timestamp < 15000) {
                    existingBatch = p;
                  }
                }
              } catch { }

              const count = (existingBatch?.count || 0) + 1;
              const vehicles = Array.from(new Set([...(existingBatch?.vehicles || []), currentPlate]));
              const eventData = {
                tenure_id: resolvedTenureId,
                vehicle_no: currentPlate,
                company: sRes.session.detected_company || "Underwriter",
                timestamp: Date.now(),
                count,
                vehicles,
              };
              try {
                localStorage.setItem("rl_latest_policy_issue", JSON.stringify(eventData));
                window.dispatchEvent(new CustomEvent("rl_policy_issued", { detail: eventData }));
              } catch { }
            }

            setBulkFiles((prev) =>
              prev.map((i) =>
                i.id === itemId
                  ? {
                    ...i,
                    status: "completed",
                    progress: 100,
                    plate: sRes.session.vehicle_plate || sRes.session.detected_ref_plate || undefined,
                    tenureId: resolvedTenureId || undefined,
                    insurer: sRes.session.detected_company || undefined,
                    premium: sRes.session.total_premium || undefined,
                    ref: sRes.session.quotation_ref || undefined,
                    needsLedgerAssignment: Boolean(sRes.session.needs_ledger_assignment) && !resolvedTenureId,
                    unassignedReason: sRes.session.unassigned_reason || null,
                    candidateTenureIds: Array.isArray(sRes.session.candidate_tenure_ids)
                      ? sRes.session.candidate_tenure_ids
                      : [],
                    isReferredCase: Boolean(sRes.session.is_referred_case),
                  }
                  : i
              )
            );
          } catch {
            setBulkFiles((prev) =>
              prev.map((i) => (i.id === itemId ? { ...i, status: "completed", progress: 100 } : i))
            );
          }
          return;
        }

        if (currentJob.state === "failed" || currentJob.state === "cancelled") {
          setBulkFiles((prev) =>
            prev.map((i) =>
              i.id === itemId
                ? {
                  ...i,
                  status: "failed",
                  error: currentJob.error?.message || "Extraction failed.",
                }
                : i
            )
          );
          return;
        }

        setBulkFiles((prev) =>
          prev.map((i) =>
            i.id === itemId
              ? {
                ...i,
                status: "processing",
                progress: Math.max(i.progress, currentJob.progress || 30),
                phase: currentJob.phase,
                queuePosition: currentJob.queue_position,
                otherUsersCount: currentJob.other_users_count,
              }
              : i
          )
        );
      } catch {
        // Network blip, retry
      }

      await new Promise((resolve) => window.setTimeout(resolve, 1000));
    }
  }

  // Create a blank comparison workspace tenure directly (for manual intake without PDFs)
  async function handleStartBlankComparison() {
    setCreatingBlank(true);
    try {
      const today = new Date().toISOString().split("T")[0];
      const endDate = new Date(Date.now() + 364 * 86400000).toISOString().split("T")[0];
      const res = await api<{ id?: string; tenure?: { id: string } }>("/tenures", {
        method: "POST",
        body: JSON.stringify({
          customer_name: "New Quotation Intake",
          vehicle_no: "UNPLATED",
          coverage_start_date: today,
          coverage_end_date: endDate,
        }),
      });
      const targetId = res?.id || res?.tenure?.id;
      if (targetId) {
        router.push(`/comparison?tenure_id=${targetId}` as Route);
      } else {
        setError("Unable to initialize blank comparison workspace.");
      }
    } catch {
      setError("Failed to initialize blank comparison workspace.");
    } finally {
      setCreatingBlank(false);
    }
  }

  async function openComparisonForItem(item: BulkFileItem, openInNewTab = false) {
    let targetTenureId = item.tenureId || existingTenureId || undefined;
    if (!targetTenureId && item.sessionId) {
      try {
        const sRes = await api<{ session?: { tenure_id?: string } }>(`/sessions/${item.sessionId}`);
        targetTenureId = sRes?.session?.tenure_id || undefined;
        if (targetTenureId) {
          setBulkFiles((prev) =>
            prev.map((curr) => (curr.id === item.id ? { ...curr, tenureId: targetTenureId } : curr))
          );
        }
      } catch {
        // Keep guard below
      }
    }
    if (!targetTenureId) {
      if (item.sessionId && !isTestUpload) {
        setAssignModalItem(item);
      } else {
        toast("This upload is not linked to a ledger yet.", "warning");
      }
      return;
    }
    const url = `/comparison?tenure_id=${targetTenureId}`;
    if (openInNewTab) {
      window.open(url, "_blank");
    } else {
      router.push(url as Route);
    }
  }

  function openAllInNewTabs() {
    const completedItems = bulkFiles.filter((f) => f.status === "completed" && f.sessionId);
    for (const item of completedItems) {
      if (item.sessionId) {
        const prefix = isTestUpload ? "/sessions/sandbox" : "/sessions";
        window.open(`${prefix}/${item.sessionId}`, "_blank");
      }
    }
  }

  const elapsed = job?.elapsed_seconds ?? (pollingStartedAt.current ? (Date.now() - pollingStartedAt.current) / 1000 : 0);
  const currentProgress = job?.progress || 0;

  const completedCount = bulkFiles.filter((f) => f.status === "completed").length;
  const failedCount = bulkFiles.filter((f) => f.status === "failed").length;
  const inProgressCount = bulkFiles.filter((f) => f.status === "uploading" || f.status === "processing").length;
  const isAnyBulkComplete = completedCount > 0;
  const isAllBulkDone = bulkFiles.length > 0 && completedCount + failedCount === bulkFiles.length;

  const renderRefLedgerPicker = () => {
    if (uploadDocMode !== "ref" || existingTenureId) return null;
    return (
      <div className="rounded-xl border border-amber-300 bg-amber-50/70 p-3 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-[11px] font-bold uppercase tracking-wider text-amber-950">
              Target Ledger / Policy Year (Optional for Ref)
            </div>
            <p className="text-[11px] text-amber-900">
              {refTargetTenure
                ? `Selected: ${refTargetTenure.vehicle_no} · ${refTargetTenure.customer_name || "Client"}`
                : "Leave blank to auto-match by filename plate, or pick the exact vehicle/year below."}
            </p>
          </div>
          {refTargetTenure && (
            <button
              type="button"
              onClick={() => setRefTargetTenure(null)}
              className="inline-flex items-center gap-1 rounded-md border border-amber-300 bg-white px-2 py-1 text-[11px] font-semibold text-amber-950 hover:bg-amber-100 cursor-pointer"
            >
              <X size={12} weight="bold" />
              Clear Selection
            </button>
          )}
        </div>
        {!refTargetTenure && (
          <div className="space-y-1.5">
            <input
              type="text"
              value={refLedgerSearch}
              onChange={(e) => setRefLedgerSearch(e.target.value)}
              placeholder="Search vehicle plate, chassis, or customer name..."
              className="w-full h-8 px-2.5 text-xs rounded-lg border border-amber-300 bg-white text-[var(--rl-text-strong)] focus:outline-none focus:border-[#1b1717]"
            />
            {refLedgerLoading ? (
              <div className="text-[11px] text-amber-900 py-1">Searching ledgers...</div>
            ) : refLedgerOptions.length > 0 ? (
              <div className="max-h-36 overflow-y-auto divide-y divide-amber-100 rounded-lg border border-amber-200 bg-white">
                {refLedgerOptions.map((t) => {
                  const sFmt = t.coverage_start_date ? t.coverage_start_date.slice(0, 10) : "";
                  const eFmt = t.coverage_end_date ? t.coverage_end_date.slice(0, 10) : "";
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setRefTargetTenure(t)}
                      className="w-full text-left px-2.5 py-1.5 hover:bg-amber-50 transition-colors flex items-center justify-between gap-2 text-xs cursor-pointer"
                    >
                      <span className="truncate">
                        <strong className="font-mono text-[#1b1717]">{t.vehicle_no}</strong>
                        <span className="text-[var(--rl-text-muted)]"> · {t.customer_name || "Unnamed"}</span>
                        {sFmt && eFmt ? <span className="text-[10px] font-mono text-[var(--rl-text-muted)]"> ({sFmt} → {eFmt})</span> : null}
                      </span>
                      {t.stage && (
                        <span className="shrink-0 rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-semibold text-neutral-700">
                          {t.stage}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            ) : null}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="grid w-full max-w-6xl xl:max-w-7xl 2xl:max-w-[1600px] mx-auto gap-6">
      <header className="border-b border-[var(--rl-border)] pb-4">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="min-w-0 flex-1">
            <h1 className="font-[var(--font-manrope)] text-[24px] font-bold text-[var(--rl-text-strong)] tracking-tight">
              {mode === "comparison"
                ? "Marketing Comparison Intake"
                : mode === "bulk"
                  ? "Corporate Fleet Upload"
                  : "Upload Quotation (Sandbox)"}
            </h1>
            <p className="mt-1 text-[13px] text-[var(--rl-text-muted)] line-clamp-2">
              {mode === "comparison"
                ? isUnlimitedQueue
                  ? "Upload any number of insurer quotation PDFs for the same vehicle (e.g. Etiqa, Berjaya Sompo, Kurnia, AmAssurance) to compile your side-by-side marketing comparison matrix."
                  : `Upload up to ${maxBulkLimit} insurer quotation PDFs for the same vehicle (e.g. Etiqa, Berjaya Sompo, Kurnia, AmAssurance) to compile your side-by-side marketing comparison matrix.`
                : mode === "bulk"
                  ? "High-speed parallel batch intake across 10 concurrent processing slots for corporate fleet deals."
                  : "Single quote preview sandbox. Real client renewal quotes should be compiled in Marketing Comparison for multi-insurer comparisons and ledger tracking."}
            </p>
          </div>

          {/* Mode Switcher & New Tab Toggle */}
          <div className="shrink-0 self-start lg:self-center flex flex-wrap items-center gap-2">
            <LiveFleetInspector uploadRunId={activeUploadRunId} />
            {activeUploadRunId ? (
              <Link
                href={`/upload/batches/${activeUploadRunId}` as Route}
                className="text-[11px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] underline"
              >
                Saved to Staging Batches · Safe to close tab
              </Link>
            ) : null}
            <OpenInNewTabToggle checked={openInNewTab} onChange={setOpenInNewTab} />
            <div className="flex items-center gap-1 rounded-lg border border-[var(--rl-border)] bg-[var(--rl-bg-surface)] p-1 shadow-2xs">
            <button
              type="button"
              onClick={() => handleTabChange("comparison")}
              className={`flex items-center gap-2 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${mode === "comparison"
                  ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
            >
              <Columns size={15} weight={mode === "comparison" ? "bold" : "regular"} />
              <span>Marketing Comparison</span>
              <span className="rounded bg-amber-100 text-amber-900 border border-amber-200/60 px-1.5 py-0.2 text-[10px] font-bold">
                {typeof rawCompLimit === "number" && rawCompLimit >= 1
                  ? `Up to ${rawCompLimit} Quotes`
                  : "Unlimited Quotes"}
              </span>
            </button>
            <button
              type="button"
              onClick={() => handleTabChange("single")}
              className={`flex items-center gap-2 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${mode === "single"
                  ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
            >
              <FileText size={15} weight={mode === "single" ? "bold" : "regular"} />
              <span>Single Quote</span>
            </button>
            <button
              type="button"
              onClick={() => handleTabChange("bulk")}
              className={`flex items-center gap-2 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${mode === "bulk"
                  ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                }`}
            >
              <Files size={15} weight={mode === "bulk" ? "bold" : "regular"} />
              <span>Corporate Fleet</span>
              <span className="rounded bg-emerald-50 text-emerald-800 border border-emerald-200 px-1.5 py-0.2 text-[10px] font-bold">
                10 Slots
              </span>
            </button>
            </div>
          </div>
        </div>
      </header>

      {/* AI Engine Status Banner (admin/dev only — staff see no admin Gemini controls) */}
      {!canManageAiSettings ? null : gemini?.status === "denied" || gemini?.last_error_code === 403 ? (
        <div className="rounded-[var(--rl-radius)] border border-rose-200 bg-rose-50/80 p-4 shadow-xs">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-[var(--rl-radius-sm)] bg-rose-600 text-white shadow-xs">
                <WarningOctagon size={20} weight="fill" />
              </span>
              <div>
                <div className="flex items-center gap-2">
                  <p className="text-sm font-bold text-rose-950">
                    Gemini AI Multimodal Engine · Access Denied (HTTP 403)
                  </p>
                  <span className="rounded-full bg-rose-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                    Project Access Denied
                  </span>
                </div>
                <p className="mt-1 font-mono text-xs font-semibold text-rose-900 break-words">
                  Google API: &ldquo;{gemini.last_error || "Your project has been denied access. Please contact support."}&rdquo;
                </p>
                <p className="mt-1 text-xs text-rose-800/90 leading-relaxed">
                  Google has restricted or suspended this Google Cloud project. Quotation uploads are safely falling back to <strong>offline deterministic regex parsing</strong>.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={handleProbeGemini}
                disabled={probingGemini}
                className="text-xs border-rose-300 bg-white hover:bg-rose-100 text-rose-900 gap-1.5"
              >
                <ArrowsClockwise size={13} className={probingGemini ? "animate-spin" : ""} />
                {probingGemini ? "Testing live key..." : "Test Connection"}
              </Button>
              <a
                href="https://aistudio.google.com/apikey"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs font-semibold bg-rose-600 hover:bg-rose-700 text-white rounded-[var(--rl-radius-sm)] px-2.5 py-1.5 shadow-xs transition-colors"
              >
                Get Free Key
                <ArrowSquareOut size={12} />
              </a>
              <a
                href="https://console.cloud.google.com/billing"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs font-semibold bg-white border border-rose-300 hover:bg-rose-100 text-rose-900 rounded-[var(--rl-radius-sm)] px-2.5 py-1.5 shadow-xs transition-colors"
              >
                Cloud Billing
                <ArrowSquareOut size={12} />
              </a>
            </div>
          </div>
        </div>
      ) : gemini?.status === "rate_limited" || gemini?.last_error_code === 429 ? (
        <div className="rounded-[var(--rl-radius)] border border-amber-200 bg-amber-50/80 p-4 shadow-xs">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-[var(--rl-radius-sm)] bg-amber-600 text-white shadow-xs">
                <Warning size={20} weight="fill" />
              </span>
              <div>
                <div className="flex items-center gap-2">
                  <p className="text-sm font-bold text-amber-950">
                    Gemini AI Multimodal Engine · Rate Limited (HTTP 429)
                  </p>
                  <span className="rounded-full bg-amber-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                    Rate Limited
                  </span>
                </div>
                <p className="mt-1 text-xs text-amber-900/90 leading-relaxed">
                  Daily free quota (1,500 RPD) or minute rate limit (15 RPM) reached. Offline regex fallback is active until reset.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={handleProbeGemini}
                disabled={probingGemini}
                className="text-xs border-amber-300 bg-white hover:bg-amber-100 text-amber-900 gap-1.5"
              >
                <ArrowsClockwise size={13} className={probingGemini ? "animate-spin" : ""} />
                {probingGemini ? "Probing..." : "Re-Check Quota"}
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4 shadow-xs">
          <div className="flex items-center gap-3">
            <span
              className={`grid size-9 place-items-center rounded-[var(--rl-radius-sm)] ${gemini?.active
                  ? "bg-emerald-600 text-white shadow-xs"
                  : (gemini?.key_count ?? 0) > 0
                    ? "bg-amber-100 text-amber-700"
                    : "bg-gray-100 text-gray-500"
                }`}
            >
              <Sparkle size={18} weight="fill" />
            </span>
            <div>
              <div className="flex items-center gap-2">
                <p className="text-sm font-bold text-[var(--rl-text-strong)]">
                  {gemini?.active ? "Gemini AI Multimodal Engine" : "Gemini AI Engine"}
                </p>
                <Badge
                  variant={
                    gemini?.active
                      ? "success"
                      : (gemini?.key_count ?? 0) > 0
                        ? "warning"
                        : "default"
                  }
                >
                  {gemini?.active
                    ? gemini?.status_label || "Ready · Active"
                    : (gemini?.key_count ?? 0) > 0
                      ? gemini?.status_label || "Needs Check"
                      : "Offline"}
                </Badge>
              </div>
              <p className="text-xs text-[var(--rl-text-muted)] mt-0.5">
                {gemini?.active
                  ? `Parallel Fleet: ${gemini.key_count ?? 2} Keys × 2 Models = ${gemini.fleet_summary?.total_parallel_endpoints ?? 4} Parallel Endpoints · Capacity: ${(gemini.fleet_summary?.fleet_rpm_limit ?? 48)} RPM · ${(gemini.fleet_summary?.fleet_tpm_limit ?? 880_000).toLocaleString()} TPM · ${(gemini.fleet_summary?.fleet_rpd_limit ?? 1840).toLocaleString()} RPD (Buffered: 460/endpoint; 2,000 raw)`
                  : (gemini?.key_count ?? 0) > 0
                    ? `Configured with ${gemini?.key_count ?? 1} key${(gemini?.key_count ?? 1) > 1 ? "s" : ""}. Click 'Test Key' to verify live connection.`
                    : "No Gemini API key configured. Add a key in Settings or .env to enable high-speed AI extraction."}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {(gemini?.key_count ?? 0) > 0 ? (
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={handleProbeGemini}
                  disabled={probingGemini}
                  className="text-xs gap-1.5 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                >
                  <ArrowsClockwise size={13} className={probingGemini ? "animate-spin" : ""} />
                  {probingGemini ? "Testing..." : "Test Key"}
                </Button>
                {gemini?.active ? (
                  <span className="text-xs font-semibold text-emerald-600 flex items-center gap-1">
                    <span className="size-1.5 rounded-full bg-emerald-500 animate-pulse" />
                    Auto-Extraction Enabled
                  </span>
                ) : (
                  <Link
                    href={"/settings/ai-engine" as Route}
                    className="inline-flex items-center gap-1 text-xs font-medium text-[var(--rl-primary)] hover:underline"
                  >
                    Manage Keys
                    <ArrowSquareOut size={12} />
                  </Link>
                )}
              </>
            ) : (
              <div className="flex items-center gap-2">
                <Link
                  href={"/settings/ai-engine" as Route}
                  className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-primary)] px-2.5 py-1.5 text-xs font-medium text-white shadow-xs hover:bg-[var(--rl-primary-hover)] transition-colors"
                >
                  Add Key in Settings
                  <ArrowSquareOut size={12} />
                </Link>
                <a
                  href="https://aistudio.google.com/apikey"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-xs font-medium text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:underline"
                >
                  Get Free Key
                  <ArrowSquareOut size={12} />
                </a>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================================================================== */}
      {/* MODE 1: SINGLE UPLOAD (Original Workflow)                          */}
      {/* ================================================================== */}
      {mode === "single" && (
        <Card className="p-6 border border-[var(--rl-border)] shadow-xs">
          <form onSubmit={submitSingle} className="grid gap-5">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3.5 py-2.5">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                  Document Classification Mode
                </div>
                <p className="text-[11px] text-[var(--rl-text-muted)]">
                  {uploadDocMode === "auto"
                    ? "Auto detects Quotation, Cover Note, or Referred Case (Ref) automatically."
                    : uploadDocMode === "ref"
                      ? "Ref mode: extracts pricing only; never creates/alters customer or vehicle identity."
                      : uploadDocMode === "covernote"
                        ? "Forces Cover Note handling even if filename does not say Cover Note."
                        : "Forces Quotation handling."}
                </p>
              </div>
              <div className="inline-flex items-center gap-1 rounded-lg bg-white p-1 border border-[var(--rl-border)]">
                {(
                  [
                    { id: "auto", label: "Auto" },
                    { id: "quotation", label: "Quotation" },
                    { id: "covernote", label: "Cover Note" },
                    { id: "ref", label: "Ref" },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={loading}
                    onClick={() => setUploadDocMode(opt.id)}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                      uploadDocMode === opt.id
                        ? opt.id === "ref"
                          ? "bg-amber-500 text-slate-950 font-bold"
                          : "bg-[#1b1717] text-white"
                        : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
            {renderRefLedgerPicker()}
            <label
              onDragEnter={handleSingleDragEnter}
              onDragOver={handleSingleDragOver}
              onDragLeave={handleSingleDragLeave}
              onDrop={handleSingleDrop}
              className={`rl-tour-dropzone grid min-h-[170px] cursor-pointer place-items-center rounded-[var(--rl-radius)] border-2 border-dashed p-8 text-center transition-all duration-200 ${isDragging
                  ? "border-[var(--rl-black)] bg-[var(--rl-black)]/[0.04] scale-[1.01] ring-4 ring-[var(--rl-black)]/5 shadow-md"
                  : "border-[var(--rl-border)] bg-[var(--rl-bg)] hover:border-[var(--rl-black)]/30 hover:bg-[var(--rl-black)]/[0.01]"
                }`}
            >
              <span className="grid justify-items-center gap-3 pointer-events-none">
                <span
                  className={`grid size-12 place-items-center rounded-[var(--rl-radius)] transition-transform duration-200 ${isDragging
                      ? "bg-[var(--rl-black)] text-white scale-110 shadow-sm"
                      : "bg-[var(--rl-black)]/6 text-[var(--rl-text-strong)]"
                    }`}
                >
                  <Upload aria-hidden="true" size={24} weight="bold" />
                </span>
                <div>
                  <span className="font-[var(--font-manrope)] text-[15px] font-semibold text-[var(--rl-text-strong)] block">
                    {isDragging ? "Drop your PDF or image quotation here" : "Choose one PDF or image quotation"}
                  </span>
                  <span className="text-[13px] text-[var(--rl-text-muted)] block mt-0.5">
                    Drag and drop or browse · PDF or PNG/JPG/WEBP, up to {formatBytes(maximum)}
                  </span>
                </div>
              </span>
              <input
                className="sr-only"
                accept={ACCEPTED_UPLOAD_ATTR}
                type="file"
                disabled={loading}
                onChange={(event) => selectFile(event.target.files?.[0] || null)}
              />
            </label>

            {file ? (
              <div className="flex items-center justify-between gap-4 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-4 py-3">
                <div className="min-w-0">
                  <p className="truncate text-[14px] font-semibold text-[var(--rl-text-strong)]">
                    {file.name}
                  </p>
                  <p className="text-[12px] text-[var(--rl-text-muted)]">{formatBytes(file.size)}</p>
                </div>
                {!loading ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    aria-label="Remove selected PDF"
                    onClick={() => selectFile(null)}
                  >
                    <X aria-hidden="true" size={16} weight="bold" />
                  </Button>
                ) : null}
              </div>
            ) : null}

            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-3.5 flex items-center justify-between gap-3">
              <label className="flex items-center gap-3 cursor-pointer flex-1 min-w-0">
                <input
                  className="h-4 w-4 accent-[var(--rl-black)] rounded shrink-0"
                  type="checkbox"
                  checked={enhanced}
                  disabled={loading}
                  onChange={(event) => setEnhanced(event.target.checked)}
                />
                <div>
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--rl-text-strong)]">
                    <Sparkle
                      aria-hidden="true"
                      size={15}
                      weight="fill"
                      className="text-[var(--rl-text-strong)]"
                    />
                    Multimodal AI Deep Extraction
                  </span>
                  <p className="text-xs text-[var(--rl-text-muted)]">
                    Intelligently reads customer name, exact car model/variant, NCD, and insurer benefit packages.
                  </p>
                </div>
              </label>
              <GeminiQuotaInfoButton quota={limits?.gemini} />
            </div>

            {/* Test Upload Option */}
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-3.5 flex items-center justify-between gap-3">
              <label className="flex items-center gap-3 cursor-pointer flex-1 min-w-0">
                <input
                  className="h-4 w-4 accent-amber-600 rounded shrink-0"
                  type="checkbox"
                  checked={isTestUpload}
                  disabled={loading}
                  onChange={(event) => setIsTestUpload(event.target.checked)}
                />
                <div>
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--rl-text-strong)]">
                    <Flask
                      aria-hidden="true"
                      size={15}
                      weight="bold"
                      className="text-amber-600"
                    />
                    Test Upload Mode (Sandbox / No Client Records)
                  </span>
                  <p className="text-xs text-[var(--rl-text-muted)]">
                    Saves session for preview and quotation editing, but will never record to Hit &amp; Miss analytics or Customer Records.
                  </p>
                </div>
              </label>
              <span className="rounded bg-amber-100 text-amber-900 text-[11px] font-bold px-2 py-0.5 border border-amber-300 shrink-0 uppercase tracking-wider">
                Test / Sandbox
              </span>
            </div>

            {loading ? (
              <div
                role="status"
                aria-live="polite"
                className="rl-tour-progress grid gap-3.5 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4.5 shadow-xs"
              >
                <div className="flex items-center justify-between gap-4">
                  <span className="font-semibold text-sm text-[var(--rl-text-strong)] flex items-center gap-2">
                    <CircleNotch size={16} weight="bold" className="animate-spin text-[var(--rl-black)]" />
                    {job?.phase === "retry_wait" ? "Retrying step..." : "Preparing Quotation with AI"}
                  </span>
                  <span className="inline-flex items-center gap-1.5 font-mono text-[12px] text-[var(--rl-text-muted)]">
                    <ClockCountdown aria-hidden="true" size={14} /> Elapsed {formatElapsed(elapsed)}
                  </span>
                </div>

                <div
                  role="progressbar"
                  aria-label="Quotation preparation"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={currentProgress}
                  className="h-2 overflow-hidden rounded-[2px] bg-gray-100"
                >
                  <div
                    className="h-full bg-[var(--rl-black)] transition-[width] duration-300"
                    style={{ width: `${Math.max(currentProgress, 5)}%` }}
                  />
                </div>

                <div className="grid gap-2 border-t border-[var(--rl-border)] pt-3 text-xs">
                  {PIPELINE_STEPS.map((step, idx) => {
                    const stepProgress = (idx + 1) * 20;
                    const isDone = currentProgress >= stepProgress;
                    const isCurrent = currentProgress >= stepProgress - 20 && currentProgress < stepProgress;
                    return (
                      <div key={step.key} className="flex items-center justify-between text-[12px]">
                        <span
                          className={`flex items-center gap-2 ${isDone
                              ? "text-[var(--rl-text-strong)] font-medium"
                              : isCurrent
                                ? "text-[var(--rl-black)] font-bold"
                                : "text-[var(--rl-text-muted)] opacity-60"
                            }`}
                        >
                          {isDone ? (
                            <CheckCircle size={14} weight="fill" className="text-emerald-600" />
                          ) : isCurrent ? (
                            <CircleNotch size={14} weight="bold" className="animate-spin text-[var(--rl-black)]" />
                          ) : (
                            <span className="size-3.5 rounded-full border border-gray-300 inline-block" />
                          )}
                          {step.label}
                        </span>
                        <span className="font-mono text-[11px] text-[var(--rl-text-muted)]">
                          {isDone ? "Done" : isCurrent ? "Processing..." : "Pending"}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {error ? (
              <div
                role="alert"
                className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] border border-[var(--rl-red)]/20 px-4 py-3 text-[13px] font-semibold text-[var(--rl-red)]"
              >
                {error}
              </div>
            ) : null}

            {loading ? (
              <QueueProgressBanner
                currentProcessingIndex={1}
                totalItems={1}
                queuePosition={job?.queue_position ?? 1}
                otherUsersCount={job?.other_users_count ?? 0}
                activePhase={job?.phase || "extracting"}
                isFairShareActive={true}
              />
            ) : null}

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button
                type="submit"
                loading={loading}
                disabled={!file || loading || !aiChecked || limitsFailed || !aiAvailable}
                size="md"
                className="bg-[var(--rl-black)] hover:bg-black text-white font-semibold px-6 shadow-xs gap-2"
              >
                <Sparkle aria-hidden="true" size={16} weight="fill" />
                {!aiChecked
                  ? "Checking AI Engine..."
                  : limitsFailed
                    ? "Unable to check AI Engine"
                    : !aiAvailable
                      ? "AI Engine Unavailable — Key Required"
                      : loading
                        ? "Preparing & Extracting with AI..."
                        : error && file
                          ? "Retry Upload"
                          : "Upload & Extract"}
              </Button>
              {limitsFailed ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="md"
                  onClick={() => void fetchLimits()}
                  className="gap-1.5"
                >
                  <ArrowsClockwise size={15} weight="bold" />
                  Retry Check
                </Button>
              ) : null}
              {loading ? (
                <Button type="button" variant="secondary" size="md" onClick={cancelPreparation}>
                  Cancel preparation
                </Button>
              ) : null}
            </div>
          </form>
        </Card>
      )}

      {/* ================================================================== */}
      {/* MODE 2: MULTI-QUOTE COMPARISON OR BULK UPLOAD                       */}
      {/* ================================================================== */}
      {(mode === "bulk" || mode === "comparison") && (
        <div className="grid gap-5">
          {/* Direct Link to Start Blank 3-Column Comparison Matrix */}
          {mode === "comparison" && (
            <div className="rounded-xl border border-amber-200/80 bg-amber-50/60 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs shadow-2xs">
              <div className="space-y-0.5">
                <span className="font-bold text-slate-900 block text-sm">
                  Working with manual figures from portal logins?
                </span>
                <span className="text-slate-600 block">
                  You do not need to wait for PDFs. You can open the 3-column Marketing Comparison workspace right now to input customer and underwriter figures directly.
                </span>
              </div>
              <Button
                type="button"
                onClick={handleStartBlankComparison}
                disabled={creatingBlank}
                className="bg-neutral-900 hover:bg-black text-white font-bold text-xs gap-1.5 shrink-0 px-4 py-2 cursor-pointer shadow-xs"
              >
                {creatingBlank ? (
                  <CircleNotch size={14} weight="bold" className="animate-spin" />
                ) : (
                  <Plus size={14} weight="bold" />
                )}
                <span>Open Blank 3-Column Matrix →</span>
              </Button>
            </div>
          )}

          {/* Test Upload Option */}
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-3.5 flex items-center justify-between gap-3 shadow-xs">
            <label className="flex items-center gap-3 cursor-pointer flex-1 min-w-0">
              <input
                className="h-4 w-4 accent-amber-600 rounded shrink-0 cursor-pointer"
                type="checkbox"
                checked={isTestUpload}
                disabled={bulkProcessing}
                onChange={(event) => setIsTestUpload(event.target.checked)}
              />
              <div>
                <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--rl-text-strong)]">
                  <Flask
                    aria-hidden="true"
                    size={15}
                    weight="bold"
                    className="text-amber-600"
                  />
                  Test Sandbox Mode (Excluded from Customer Records &amp; Analytics)
                </span>
                <p className="text-xs text-[var(--rl-text-muted)]">
                  {mode === "comparison"
                    ? "Uploaded quotes will compile into comparison matrix for testing without contaminating live DB metrics."
                    : "Saves sessions for preview and batch testing without recording to Hit & Miss analytics or live records."}
                </p>
              </div>
            </label>
            <span className="rounded bg-amber-100 text-amber-900 text-[11px] font-bold px-2 py-0.5 border border-amber-300 shrink-0 uppercase tracking-wider">
              Test / Sandbox
            </span>
          </div>

          {/* Document Mode Selector (Bulk / Comparison) */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--rl-border)] bg-white px-4 py-2.5 shadow-2xs">
            <div>
              <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                Document Classification Mode
              </div>
              <p className="text-[11px] text-[var(--rl-text-muted)]">
                {uploadDocMode === "auto"
                  ? "Auto-classifies each upload as Quotation, Cover Note, or Referred Case (Ref)."
                  : uploadDocMode === "ref"
                    ? "Marks every file in this batch as Referred Case (Ref) pricing-only."
                    : uploadDocMode === "covernote"
                      ? "Forces Cover Note classification for this batch."
                      : "Forces standard Quotation classification for this batch."}
              </p>
            </div>
            <div className="inline-flex items-center gap-1 rounded-lg bg-[var(--rl-bg)] p-1 border border-[var(--rl-border)]">
              {(
                [
                  { id: "auto", label: "Auto" },
                  { id: "quotation", label: "Quotation" },
                  { id: "covernote", label: "Cover Note" },
                  { id: "ref", label: "Ref" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  disabled={bulkProcessing}
                  onClick={() => setUploadDocMode(opt.id)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                    uploadDocMode === opt.id
                      ? opt.id === "ref"
                        ? "bg-amber-500 text-slate-950 font-bold"
                        : "bg-[#1b1717] text-white"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {renderRefLedgerPicker()}

          {/* Bulk / Comparison Dropzone */}
          {!bulkProcessing && bulkFiles.length < maxBulkLimit && (
            <Card className="p-6 border border-[var(--rl-border)] shadow-xs">
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  e.dataTransfer.dropEffect = "copy";
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  addBulkFiles(Array.from(e.dataTransfer.files || []));
                }}
                className="grid min-h-[160px] cursor-pointer place-items-center rounded-[var(--rl-radius)] border-2 border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)] p-8 text-center transition-all hover:border-[var(--rl-black)]/30 hover:bg-[var(--rl-black)]/[0.01]"
              >
                <span className="grid justify-items-center gap-3 pointer-events-none">
                  <span className="grid size-12 place-items-center rounded-[var(--rl-radius)] bg-[var(--rl-black)]/6 text-[var(--rl-text-strong)]">
                    {mode === "comparison" ? (
                      <Columns aria-hidden="true" size={24} weight="bold" />
                    ) : (
                      <Files aria-hidden="true" size={24} weight="bold" />
                    )}
                  </span>
                  <div>
                    <span className="font-[var(--font-manrope)] text-[15px] font-semibold text-[var(--rl-text-strong)] block">
                      {mode === "comparison"
                        ? isUnlimitedQueue
                          ? "Drag and drop quotation PDFs for this vehicle (No file limit)"
                          : `Drag and drop 1 to ${maxBulkLimit} quotation PDFs for this vehicle`
                        : "Drag and drop multiple quotation PDFs here"}
                    </span>
                    <span className="text-[13px] text-[var(--rl-text-muted)] block mt-0.5">
                      {mode === "comparison"
                        ? isUnlimitedQueue
                          ? `Upload quotes from different underwriters (Etiqa, Berjaya Sompo, Kurnia, Allianz, Zurich, etc.) · Unlimited queue · Up to ${formatBytes(maximum)} each`
                          : `Upload quotes from different underwriters (Etiqa, Berjaya Sompo, Kurnia, Allianz, Zurich, etc.) · Up to ${maxBulkLimit} files`
                        : `Upload up to ${maxBulkLimit} PDFs at once · Up to ${formatBytes(maximum)} each`}
                    </span>
                  </div>
                </span>
                <input
                  className="sr-only"
                  accept={ACCEPTED_UPLOAD_ATTR}
                  type="file"
                  multiple
                  disabled={bulkProcessing}
                  onChange={(event) => {
                    if (event.target.files) {
                      addBulkFiles(Array.from(event.target.files));
                    }
                  }}
                />
              </label>
            </Card>
          )}

          {/* Bulk Notice Banner */}
          {bulkNotice && (
            <div className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-amber-200 bg-amber-50 px-4 py-2.5 text-[13px] font-medium text-amber-800">
              <WarningCircle size={17} weight="bold" className="shrink-0" />
              <span>{bulkNotice}</span>
            </div>
          )}

          {/* Staged / In-Flight Files List */}
          {bulkFiles.length > 0 && (
            <Card className="p-5 border border-[var(--rl-border)] bg-white shadow-xs grid gap-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--rl-border)] pb-3">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-bold text-[var(--rl-text-strong)]">
                    {mode === "comparison" ? "Marketing Comparison Queue" : "Corporate Fleet Queue"}{" "}
                    {isUnlimitedQueue
                      ? `(${bulkFiles.length} Staged)`
                      : `(${bulkFiles.length} of ${maxBulkLimit} Max)`}
                  </h2>
                  {isAllBulkDone ? (
                    <Badge variant="success">All Finished</Badge>
                  ) : bulkProcessing ? (
                    <Badge variant="default">
                      <CircleNotch size={12} weight="bold" className="animate-spin mr-1" />
                      Extracting {inProgressCount} in progress
                    </Badge>
                  ) : (
                    <Badge variant="default">Ready to Upload</Badge>
                  )}
                </div>

                {!bulkProcessing && (
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={clearBulkFiles}
                      className="text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] text-xs gap-1.5"
                    >
                      <Trash size={14} /> Clear All
                    </Button>
                  </div>
                )}
              </div>

              {/* Live Staging Fleet Meter */}
              {bulkFiles.some((f) => f.status === "staged") && (
                <div className="flex flex-wrap items-center gap-3 p-3 rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] border border-[var(--rl-border)] text-xs text-[var(--rl-text-muted)]">
                  <div className="flex items-center gap-1.5 font-semibold text-[var(--rl-text-strong)]">
                    <Sparkle size={14} weight="fill" className="text-amber-500" />
                    <span>Live Staging Fleet Meter:</span>
                  </div>
                  <span>
                    Total Staged: <strong className="text-[var(--rl-text-strong)] font-mono">{bulkFiles.filter((f) => f.status === "staged").length} files</strong>
                  </span>
                  <span>·</span>
                  <span>
                    Estimated Batch Tokens: <strong className="text-[var(--rl-text-strong)] font-mono">~{Math.round(bulkFiles.filter((f) => f.status === "staged").reduce((acc, f) => acc + (f.estimatedTokens || 12000), 0) / 1000)}k</strong>
                  </span>
                  <span>·</span>
                  <span>
                    Safe Processing Cadence: <strong className="text-emerald-700 font-mono">~{(Math.max(1, Math.ceil(bulkFiles.filter((f) => f.status === "staged").length / 52)) * 1.0).toFixed(1)} min</strong>
                  </span>
                  {bulkFiles.some((f) => f.isEligible === false) && (
                    <span className="text-[var(--rl-red)] font-semibold flex items-center gap-1">
                      (⚠️ {bulkFiles.filter((f) => f.isEligible === false).length} disqualified file{bulkFiles.filter((f) => f.isEligible === false).length > 1 ? "s" : ""} over 200k tokens)
                    </span>
                  )}
                </div>
              )}
              {/* Fair-Share Elevator Queue Progress Banner */}
              {bulkFiles.some((f) => f.status === "processing" || f.status === "uploading") && (
                <div className="mb-2">
                  {(() => {
                    const activeItem = bulkFiles.find((f) => f.status === "processing" || f.status === "uploading");
                    const activeIdx = bulkFiles.findIndex((f) => f.status === "processing" || f.status === "uploading");
                    return (
                      <QueueProgressBanner
                        currentProcessingIndex={activeIdx !== -1 ? activeIdx + 1 : 1}
                        totalItems={bulkFiles.length}
                        queuePosition={activeItem?.queuePosition ?? 1}
                        otherUsersCount={activeItem?.otherUsersCount ?? 0}
                        activePhase={activeItem?.phase || "extracting"}
                        isFairShareActive={true}
                      />
                    );
                  })()}
                </div>
              )}

              {/* Checklist Filter Pills */}
              {(bulkFiles.length > 5 || failedCount > 0) && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setBulkStatusFilter("all")}
                    className={`rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors cursor-pointer ${
                      bulkStatusFilter === "all"
                        ? "bg-[#1b1717] text-white border-[#1b1717]"
                        : "bg-white text-[var(--rl-text-muted)] border-[var(--rl-border)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    All ({bulkFiles.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setBulkStatusFilter("failed")}
                    className={`rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors cursor-pointer ${
                      bulkStatusFilter === "failed"
                        ? "bg-[var(--rl-red)] text-white border-[var(--rl-red)]"
                        : "bg-white text-[var(--rl-red)] border-red-200 hover:bg-red-50"
                    }`}
                  >
                    Failed ({failedCount})
                  </button>
                  <button
                    type="button"
                    onClick={() => setBulkStatusFilter("completed")}
                    className={`rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors cursor-pointer ${
                      bulkStatusFilter === "completed"
                        ? "bg-emerald-600 text-white border-emerald-600"
                        : "bg-white text-emerald-700 border-emerald-200 hover:bg-emerald-50"
                    }`}
                  >
                    Completed ({completedCount})
                  </button>
                </div>
              )}

              <input
                ref={replaceInputRef}
                type="file"
                accept={ACCEPTED_UPLOAD_ATTR}
                className="sr-only"
                onChange={handleReplacePdfPicked}
              />

              {/* Checklist Rows */}
              <div className="grid gap-2.5">
                {bulkFiles
                  .filter((item) => {
                    if (bulkStatusFilter === "failed") return item.status === "failed";
                    if (bulkStatusFilter === "completed") return item.status === "completed";
                    return true;
                  })
                  .map((item, idx) => {
                  const isDone = item.status === "completed";
                  const isFailed = item.status === "failed";
                  const isPausedQuota = item.status === "paused_quota" || item.status === "paused_user";
                  const isWorking = item.status === "uploading" || item.status === "processing";

                  return (
                    <div
                      key={item.id}
                      className={`flex flex-wrap items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border p-3.5 transition-colors ${isDone
                          ? "border-emerald-200 bg-emerald-50/40"
                          : isFailed
                            ? "border-red-200 bg-red-50/40"
                            : isWorking
                              ? "border-blue-200 bg-blue-50/20"
                              : "border-[var(--rl-border)] bg-[var(--rl-bg)]"
                        }`}
                    >
                      {/* File details & extracted info */}
                      <div className="flex items-center gap-3 min-w-0 flex-1">
                        <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-white text-xs font-mono font-bold text-[var(--rl-text-muted)] border border-[var(--rl-border)]">
                          {idx + 1}
                        </span>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <p className="truncate text-[13px] font-semibold text-[var(--rl-text-strong)]">
                              {item.file.name}
                            </p>
                            {item.status === "staged" && item.isEligible === false && (
                              <span
                                className="inline-flex items-center gap-1 rounded bg-red-50 border border-red-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-red-700"
                                title={item.warning || "Exceeds safe 200k TPM quota window"}
                              >
                                ⚠️ Disqualified: ~{Math.round((item.estimatedTokens || 240000) / 1000)}k tokens exceeds 200k/min safe ceiling
                              </span>
                            )}
                            {item.status === "staged" && item.isEligible !== false && (
                              <>
                                <span className="inline-flex items-center gap-1 rounded bg-slate-100 border border-slate-200/80 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-700" title="Estimated pre-flight token weight">
                                  ~{Math.round((item.estimatedTokens || 12000) / 1000)}k tokens ({item.pageCount || 1}p)
                                </span>
                                <span className="inline-flex items-center gap-1 rounded bg-indigo-50 border border-indigo-200/70 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-indigo-800" title="Assigned parallel model endpoint">
                                  <Sparkle size={10} weight="fill" className="text-amber-500" />
                                  {(() => {
                                    const totalSlots = gemini?.fleet_summary?.total_parallel_endpoints || gemini?.endpoints?.length || 4;
                                    const slotIdx = idx % totalSlots;
                                    const ep = gemini?.endpoints?.[slotIdx];
                                    if (ep) {
                                      return `${ep.account_label.replace("Account ", "Key ")} · ${ep.model.replace("gemini-", "")}`;
                                    }
                                    const keyNum = Math.floor(slotIdx / 2) + 1;
                                    const modelStr = slotIdx % 2 === 0 ? "3.1-lite" : "3.5-lite";
                                    return `Key ${keyNum} · ${modelStr}`;
                                  })()}
                                </span>
                              </>
                            )}
                            {item.plate && (
                              <span className="rounded bg-black px-1.5 py-0.5 font-mono text-[11px] font-bold text-white uppercase tracking-wider">
                                {item.plate}
                              </span>
                            )}
                            {item.insurer && (
                              <span className="rounded bg-gray-200 px-1.5 py-0.5 text-[10px] font-bold text-gray-800">
                                {item.insurer}
                              </span>
                            )}
                            {item.premium && (
                              <span className="font-mono text-[11px] font-bold text-emerald-700">
                                RM {Number(item.premium).toLocaleString("en-MY", { minimumFractionDigits: 2 })}
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 mt-0.5 text-[11px] text-[var(--rl-text-muted)]">
                            <span>{formatBytes(item.file.size)}</span>
                            {item.ref && <span>· Ref: {item.ref}</span>}
                            {item.error && <span className="text-[var(--rl-red)] font-semibold">· {item.error}</span>}
                          </div>
                        </div>
                      </div>

                      {/* Status badge & Individual Actions */}
                      <div className="flex items-center gap-2 shrink-0">
                        {item.status === "staged" && (
                          <>
                            <span className="text-xs font-medium text-[var(--rl-text-muted)]">Staged</span>
                            {!bulkProcessing && (
                              <button
                                type="button"
                                onClick={() => removeBulkFile(item.id)}
                                className="flex size-8 items-center justify-center rounded-[var(--rl-radius-sm)] text-[var(--rl-text-muted)] hover:bg-red-50 hover:text-[var(--rl-red)] transition-colors cursor-pointer"
                                title="Remove file"
                                aria-label="Remove file"
                              >
                                <X size={16} weight="bold" />
                              </button>
                            )}
                          </>
                        )}

                        {isPausedQuota && (
                          <div className="flex items-center gap-2">
                            <Badge variant="warning" className="text-[10px]">
                              {item.status === "paused_quota" ? "Paused · Quota (Auto-Resume)" : "Paused"}
                            </Badge>
                          </div>
                        )}

                        {isWorking && (
                          <div className="flex items-center gap-3">
                            <div className="flex items-center gap-2 font-mono text-xs text-blue-700">
                              <CircleNotch size={14} weight="bold" className="animate-spin text-blue-600" />
                              <span>{item.status === "uploading" ? "Uploading..." : `Extracting (${item.progress}%)`}</span>
                            </div>
                            <button
                              type="button"
                              onClick={() => cancelBulkItem(item)}
                              className="flex size-8 items-center justify-center rounded-[var(--rl-radius-sm)] border border-red-200 bg-red-50 text-[var(--rl-red)] hover:bg-red-100 transition-colors cursor-pointer"
                              title="Stop and delete this session"
                              aria-label="Stop and delete this session"
                            >
                              <X size={15} weight="bold" />
                            </button>
                          </div>
                        )}

                        {isDone && item.sessionId && (
                          <div className="flex items-center gap-2">
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              onClick={() => handleRedetectBulkItem(item)}
                              disabled={redetectingItemId === item.id}
                              className="min-h-[34px] px-2.5 text-xs font-semibold gap-1 cursor-pointer bg-white"
                              title="Re-run AI & PDF detection on this uploaded quotation"
                            >
                              <ArrowsClockwise
                                size={13}
                                weight="bold"
                                className={redetectingItemId === item.id ? "animate-spin text-amber-600" : ""}
                              />
                              {redetectingItemId === item.id ? "Re-detecting..." : "Re-detect"}
                            </Button>

                            {mode === "comparison" && item.tenureId ? (
                              <Button
                                type="button"
                                size="sm"
                                onClick={() =>
                                  openTargetRoute(`/comparison?tenure_id=${item.tenureId}`, {
                                    openInNewTab,
                                    router,
                                  })
                                }
                                className="min-h-[34px] px-3.5 text-xs font-bold bg-amber-500 hover:bg-amber-600 text-slate-950 gap-1.5 cursor-pointer shadow-2xs"
                              >
                                <Columns size={13} weight="bold" />
                                Compare
                              </Button>
                            ) : !item.tenureId && !isTestUpload ? (
                              <Button
                                type="button"
                                size="sm"
                                onClick={() => setAssignModalItem(item)}
                                className="min-h-[34px] px-3 text-xs font-bold bg-amber-500 hover:bg-amber-600 text-slate-950 cursor-pointer shadow-2xs"
                                title="Assign this unassigned upload to an existing or new vehicle ledger"
                              >
                                Assign to Ledger
                              </Button>
                            ) : (
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => void openComparisonForItem(item, openInNewTab)}
                                className="min-h-[34px] px-3 text-xs font-semibold cursor-pointer"
                              >
                                Compare Matrix
                              </Button>
                            )}
                            <button
                              type="button"
                              onClick={() => void openComparisonForItem(item, true)}
                              className="flex size-8 items-center justify-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-black/40 hover:bg-[var(--rl-bg)] hover:text-black shadow-xs transition-all active:scale-95 cursor-pointer"
                              title="Open in new tab"
                              aria-label="Open in new tab"
                            >
                              <ArrowSquareOut size={16} weight="bold" />
                            </button>
                          </div>
                        )}

                        {isFailed && (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="danger" className="text-[10px]">
                              Failed
                            </Badge>
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              onClick={() => void handleRetrySingleBulkItem(item)}
                              disabled={bulkProcessing}
                              className="min-h-[30px] px-2 text-xs font-semibold gap-1 cursor-pointer bg-white border-red-200 text-[var(--rl-red)] hover:bg-red-50"
                              title="Retry uploading & extracting this PDF"
                            >
                              <ArrowsClockwise size={12} weight="bold" />
                              Retry
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              onClick={() => {
                                replaceTargetIdRef.current = item.id;
                                replaceInputRef.current?.click();
                              }}
                              disabled={bulkProcessing}
                              className="min-h-[30px] px-2 text-xs font-semibold gap-1 cursor-pointer bg-white"
                              title="Replace with a corrected PDF file in this batch"
                            >
                              <Upload size={12} weight="bold" />
                              Replace PDF
                            </Button>
                            {item.sessionId && (
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => handleRedetectBulkItem(item)}
                                disabled={redetectingItemId === item.id}
                                className="min-h-[30px] px-2 text-xs font-semibold gap-1 cursor-pointer bg-white"
                                title="Re-run AI & PDF detection on this file"
                              >
                                <ArrowsClockwise
                                  size={12}
                                  weight="bold"
                                  className={redetectingItemId === item.id ? "animate-spin text-amber-600" : ""}
                                />
                                {redetectingItemId === item.id ? "Re-detecting..." : "Re-detect"}
                              </Button>
                            )}
                            <button
                              type="button"
                              onClick={() => cancelBulkItem(item)}
                              className="flex size-7 items-center justify-center rounded text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"
                              title="Remove from list"
                            >
                              <X size={14} weight="bold" />
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Batch Action Bar */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--rl-border)] pt-4">
                <div className="flex flex-wrap items-center gap-2">
                  {!bulkProcessing && failedCount > 0 && (
                    <Button
                      type="button"
                      onClick={() => void handleRetryFailedBulk()}
                      disabled={!aiChecked || limitsFailed || !aiAvailable}
                      className="bg-[var(--rl-red)] hover:bg-red-700 text-white font-semibold px-5 gap-2 cursor-pointer"
                    >
                      <ArrowsClockwise size={16} weight="bold" />
                      <span>Retry Failed ({failedCount})</span>
                    </Button>
                  )}

                  {!bulkProcessing && bulkFiles.some((f) => f.status === "staged") && (
                    <Button
                      type="button"
                      onClick={startBulkUpload}
                      disabled={!aiChecked || limitsFailed || !aiAvailable || bulkFiles.length === 0}
                      className="bg-[var(--rl-black)] hover:bg-black text-white font-semibold px-6 gap-2"
                    >
                      <Sparkle size={16} weight="fill" />
                      {!aiChecked
                        ? "Checking AI Engine..."
                        : limitsFailed
                          ? "Unable to check AI Engine"
                          : !aiAvailable
                            ? "AI Engine Unavailable — Key Required"
                            : `Upload & Extract All (${bulkFiles.length} Quotation${bulkFiles.length > 1 ? "s" : ""})`}
                    </Button>
                  )}
                  {!bulkProcessing && limitsFailed && (
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => void fetchLimits()}
                      className="gap-1.5"
                    >
                      <ArrowsClockwise size={15} weight="bold" />
                      Retry Check
                    </Button>
                  )}

                  {bulkProcessing && (
                    <div className="flex flex-wrap items-center gap-3">
                      {bulkFiles.some((f) => f.status === "paused_quota") &&
                      !bulkFiles.some((f) => f.status === "uploading" || f.status === "processing") ? (
                        <div className="flex items-center gap-2 text-sm font-semibold text-amber-800">
                          <ClockCountdown size={16} weight="bold" className="text-amber-700" />
                          Daily quota reached — {bulkFiles.filter((f) => f.status === "paused_quota").length} file(s) paused safely (auto-resumes at 4:00 PM MYT).
                        </div>
                      ) : (
                        <div className="flex items-center gap-2 text-sm font-semibold text-[var(--rl-text-strong)]">
                          <CircleNotch size={16} weight="bold" className="animate-spin text-[var(--rl-black)]" />
                          Extracting batch in parallel ({completedCount} of {bulkFiles.length} ready)...
                        </div>
                      )}
                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        onClick={cancelAllBulk}
                        className="text-xs font-semibold gap-1.5"
                        title="Stop and delete all remaining uploads"
                      >
                        <X size={14} weight="bold" />
                        Stop &amp; Cancel All
                      </Button>
                    </div>
                  )}
                </div>

                {/* Post-completion actions */}
                {isAnyBulkComplete && (
                  <div className="flex flex-wrap items-center gap-2">
                    {mode === "comparison" ? (
                      <Button
                        type="button"
                        onClick={() => {
                          const targetItem = bulkFiles.find((f) => f.tenureId) || bulkFiles.find((f) => f.sessionId);
                          if (targetItem) {
                            void openComparisonForItem(targetItem, false);
                          }
                        }}
                        className="bg-[#1b1717] hover:bg-black text-white font-bold gap-2 text-xs shadow-xs min-h-[36px] px-5 cursor-pointer"
                      >
                        <Columns size={16} weight="bold" />
                        <span>
                          {failedCount > 0
                            ? `Open Comparison (${completedCount} ready) →`
                            : "Open Marketing Comparison Matrix →"}
                        </span>
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        onClick={openAllInNewTabs}
                        className="bg-emerald-600 hover:bg-emerald-700 text-white font-semibold gap-2 text-xs shadow-xs min-h-[36px] px-4 cursor-pointer"
                      >
                        <ArrowSquareOut size={18} weight="bold" />
                        <span>Open Comparison Tab ({completedCount})</span>
                      </Button>
                    )}

                    {mode !== "comparison" && (
                      <Button
                        type="button"
                        variant="secondary"
                        onClick={() => router.push("/ledger" as Route)}
                        className="text-xs font-semibold cursor-pointer"
                      >
                        View in Motor Renewal Ledger
                      </Button>
                    )}

                    {isAllBulkDone && (
                      <Button
                        type="button"
                        variant="ghost"
                        onClick={() => {
                          setBulkFiles([]);
                          setActiveUploadRunId(null);
                          setBulkNotice("");
                        }}
                        className="text-xs font-medium text-[var(--rl-text-muted)] cursor-pointer"
                      >
                        Upload Another Batch
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </Card>
          )}
        </div>
      )}

      {assignModalItem?.sessionId && (
        <AssignLedgerModal
          open={Boolean(assignModalItem)}
          onClose={() => setAssignModalItem(null)}
          sessionId={assignModalItem.sessionId}
          filename={assignModalItem.file?.name}
          initialVehicleNo={assignModalItem.plate || null}
          initialIsRef={Boolean(assignModalItem.isReferredCase ?? uploadDocMode === "ref")}
          candidateTenureIds={assignModalItem.candidateTenureIds || []}
          unassignedReason={assignModalItem.unassignedReason || null}
          onAssigned={(res) => {
            setBulkFiles((prev) =>
              prev.map((curr) =>
                curr.id === assignModalItem.id
                  ? {
                      ...curr,
                      tenureId: res.tenure_id,
                      plate: res.vehicle_no || curr.plate,
                      needsLedgerAssignment: false,
                      unassignedReason: null,
                      candidateTenureIds: [],
                      isReferredCase: res.is_referred_case,
                    }
                  : curr
              )
            );
          }}
        />
      )}

      {singleAssignInfo && (
        <AssignLedgerModal
          open={Boolean(singleAssignInfo)}
          onClose={() => setSingleAssignInfo(null)}
          sessionId={singleAssignInfo.sessionId}
          filename={singleAssignInfo.filename}
          initialVehicleNo={singleAssignInfo.plate || null}
          initialIsRef={true}
          candidateTenureIds={singleAssignInfo.candidateTenureIds || []}
          unassignedReason={singleAssignInfo.unassignedReason || null}
          onAssigned={(res) => {
            const targetUrl =
              mode === "comparison"
                ? `/comparison?tenure_id=${res.tenure_id}`
                : `/sessions/${singleAssignInfo.sessionId}`;
            openTargetRoute(targetUrl, {
              openInNewTab,
              router,
              onBlocked: () =>
                setError("Assigned to ledger, but pop-up was blocked. Allow pop-ups or open from Sessions."),
            });
          }}
        />
      )}
    </div>
  );
}
