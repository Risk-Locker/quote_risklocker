"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import {
  ArrowDown,
  ArrowSquareOut,
  ArrowsClockwise,
  CalendarBlank,
  CaretDown,
  CaretRight,
  Check,
  CheckCircle,
  Columns,
  Copy,
  DownloadSimple,
  FilePdf,
  FileText,
  HourglassMedium,
  Robot,
  ShieldCheck,
  Sparkle,
  ThumbsDown,
  ThumbsUp,
  Trash,
  Users,
  WarningCircle,
  WhatsappLogo,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, API_BASE } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { useAuth } from "@/lib/auth";
import { CopilotMarkdown } from "./CopilotMarkdown";
import { CopilotPlanCard } from "./CopilotPlanCard";
import { artifactIcon } from "./CopilotArtifactPane";
import type {
  CopilotActionPlan,
  CopilotArtifact,
  CopilotMessage,
  CopilotPageContext,
  CopilotQueueStatus,
  CopilotVerifiedLink,
} from "./types";

type CopilotMessageStreamProps = {
  messages: CopilotMessage[];
  loading: boolean;
  streaming: boolean;
  queueStatus?: CopilotQueueStatus | null;
  readOnly?: boolean;
  centered?: boolean;
  pageContext: CopilotPageContext;
  onSelectStarterPrompt: (prompt: string) => void;
  onOpenArtifact: (artifact: CopilotArtifact) => void;
  onFeedback: (messageId: string, feedback: "up" | "down" | null) => Promise<void>;
  onRegenerate: (promptText: string) => void;
  onNavigateDeepLink?: () => void;
};

function stripMarkdownForWhatsApp(md: string): string {
  return (md || "")
    .replace(/^#{1,3}\s+/gm, "*")
    .replace(/\*\*([^*]+)\*\*/g, "*$1*")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
}

function getContextStarterPrompts(ctx: CopilotPageContext): Array<{ label: string; prompt: string }> {
  if (ctx.pathname.startsWith("/comparison") && ctx.anchor_id) {
    return [
      { label: "Explain Winner & Best Value", prompt: "Compare all quotes for this car and explain which insurer gives the best overall value." },
      { label: "Draft WhatsApp Pitch", prompt: "Write a short, polite WhatsApp comparison summary for the client using the exact quotes for this car." },
      { label: "Check Prior Years YoY", prompt: "Compare this car's current quotes against all previous policy years on record." },
    ];
  }
  if (ctx.pathname.startsWith("/ledger")) {
    return [
      { label: "Search Plate Substring", prompt: "How many cars got '88' in their number plates? Show links to select them in the ledger." },
      { label: "Pending Renewals Without Quotes", prompt: "Which upcoming renewals still have 0 comparison quotes uploaded?" },
      { label: "Export Whole Ledger to Excel", prompt: "Export the full motor renewal ledger across all years to an Excel workbook." },
    ];
  }
  return [
    { label: "Find & Download PDFs", prompt: "Find all source PDFs, cover notes, and generated quotation PDFs for " },
    { label: "Bulk Check Pasted Plates", prompt: "Check which of these vehicle plates exist in our database and which are missing:\n" },
    { label: "Top Insurer Quote Share", prompt: "Which insurance companies had the most quotes and highest Hit rate across our database?" },
    { label: "Export Full Comparison Excel", prompt: "Generate an Excel workbook of all comparison quotes with premiums, towing, and totals." },
  ];
}

function isPdfDocumentLink(lnk: CopilotVerifiedLink): boolean {
  if (lnk.kind === "source_pdf" || lnk.kind === "covernote_pdf" || lnk.kind === "generated_pdf") {
    return true;
  }
  return /^\/api\/(?:sessions\/[^/]+\/(?:source-pdf|pdf)|versions\/[^/]+\/pdf|generated-versions\/[^/]+\/content|uploaded-files\/[^/]+\/content)/.test(
    lnk.href || ""
  );
}

function resolvePdfDownloadHref(lnk: CopilotVerifiedLink): string {
  if (lnk.download_href) return lnk.download_href;
  const href = lnk.href || "";
  if (href.includes("download=")) return href;
  return `${href}${href.includes("?") ? "&" : "?"}download=true`;
}

function pdfBadgeLabel(kind: string): string {
  if (kind === "covernote_pdf") return "Cover Note";
  if (kind === "generated_pdf") return "Quotation PDF";
  return "Source PDF";
}

function linkIcon(kind: string) {
  switch (kind) {
    case "ledger_batch":
    case "ledger":
      return <CalendarBlank size={13} weight="bold" />;
    case "comparison":
      return <Columns size={13} weight="bold" />;
    case "client":
      return <Users size={13} weight="bold" />;
    case "source_pdf":
    case "covernote_pdf":
    case "generated_pdf":
    case "session":
      return <FileText size={13} weight="bold" />;
    default:
      return <ArrowSquareOut size={13} weight="bold" />;
  }
}

export function CopilotMessageStream({
  messages,
  loading,
  streaming,
  queueStatus,
  readOnly = false,
  centered = false,
  pageContext,
  onSelectStarterPrompt,
  onOpenArtifact,
  onFeedback,
  onRegenerate,
  onNavigateDeepLink,
}: CopilotMessageStreamProps) {
  const { user } = useAuth();
  const isAdmin = !!user && ["dev", "admin"].includes(user.role);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const [expandedSql, setExpandedSql] = useState<Record<string, boolean>>({});
  const [expandedUserMsgs, setExpandedUserMsgs] = useState<Record<string, boolean>>({});
  const [isAtBottom, setIsAtBottom] = useState(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [waCopiedId, setWaCopiedId] = useState<string | null>(null);
  const [copiedLinkKey, setCopiedLinkKey] = useState<string | null>(null);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<{ messageId: string; message: string } | null>(null);
  const [actionBusy, setActionBusy] = useState<Record<string, boolean>>({});
  const [actionResult, setActionResult] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<Record<string, string>>({});

  const lastMsg = messages[messages.length - 1];
  const streamProgressKey = lastMsg
    ? `${lastMsg.id}:${lastMsg.content_markdown.length}:${lastMsg.tool_trace.length}:${lastMsg.verified_links.length}:${lastMsg.artifacts.length}`
    : "";

  function handleScroll() {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    setIsAtBottom(distance < 90);
  }

  useEffect(() => {
    if (isAtBottom) {
      endRef.current?.scrollIntoView({ behavior: streaming ? "auto" : "smooth" });
    }
  }, [messages.length, streamProgressKey, streaming, isAtBottom]);

  function jumpToLatest() {
    setIsAtBottom(true);
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }

  async function copyAbsoluteUrl(messageId: string, key: string, href: string) {
    setDownloadError(null);
    const absUrl =
      typeof window !== "undefined" && href.startsWith("/") ? `${window.location.origin}${href}` : href;
    try {
      await navigator.clipboard.writeText(absUrl);
      setCopiedLinkKey(key);
      window.setTimeout(() => setCopiedLinkKey((cur) => (cur === key ? null : cur)), 1800);
    } catch {
      setDownloadError({ messageId, message: "Could not copy URL to clipboard." });
    }
  }

  async function downloadFileFromUrl(messageId: string, key: string, urlPath: string, fallbackFilename: string) {
    setDownloadingKey(key);
    setDownloadError(null);
    try {
      const url = urlPath.startsWith("/api/") || urlPath.startsWith("http") ? urlPath : `${API_BASE}${urlPath}`;
      const res = await fetch(url, { credentials: "include" });
      if (!res.ok) {
        let errText = `Download failed (${res.status})`;
        try {
          const j = await res.json();
          errText = j?.error?.message || j?.detail || errText;
        } catch {}
        throw new Error(errText);
      }
      const cd = res.headers.get("content-disposition") || "";
      const fnMatch = cd.match(/filename\*?=(?:UTF-8''|")?([^";\r\n"]+)/i);
      const resolvedName = fnMatch?.[1] ? decodeURIComponent(fnMatch[1].trim()) : fallbackFilename;
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = resolvedName || fallbackFilename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
    } catch (err) {
      setDownloadError({
        messageId,
        message: err instanceof Error ? err.message : "Could not download file.",
      });
    } finally {
      setDownloadingKey((cur) => (cur === key ? null : cur));
    }
  }

  async function handleDownloadArtifact(messageId: string, art: CopilotArtifact) {
    await downloadFileFromUrl(
      messageId,
      `art_${art.id}`,
      art.download_url,
      art.filename || `risklocker_export.${art.kind || "xlsx"}`
    );
  }

  async function handleCleanDuplicates(actionKey: string, sessionIds: string[]) {
    if (!sessionIds.length) return;
    setActionBusy((prev) => ({ ...prev, [actionKey]: true }));
    setActionError((prev) => ({ ...prev, [actionKey]: "" }));
    try {
      const res = await api<{ message: string; cleaned_count: number }>(
        "/copilot/sessions/cleanup-duplicates",
        {
          method: "POST",
          body: JSON.stringify({ session_ids: sessionIds }),
        }
      );
      setActionResult((prev) => ({
        ...prev,
        [actionKey]: res.message || `Moved ${res.cleaned_count} duplicate session(s) to Trash.`,
      }));
    } catch (err) {
      setActionError((prev) => ({ ...prev, [actionKey]: apiErrorMessage(err) }));
    } finally {
      setActionBusy((prev) => ({ ...prev, [actionKey]: false }));
    }
  }

  const starters = getContextStarterPrompts(pageContext);

  if (loading && messages.length === 0) {
    return (
      <div className="flex-1 flex items-center justify-center p-6 text-sm text-[var(--rl-text-muted)]">
        <ArrowsClockwise size={18} className="animate-spin mr-2" />
        Loading conversation...
      </div>
    );
  }

  return (
    <div className="relative flex-1 min-h-0 flex flex-col">
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 sm:px-6 py-5"
      >
        <div className={`flex flex-col gap-5 ${centered ? "mx-auto max-w-3xl" : "w-full"}`}>
          {messages.length === 0 && (
            <div className="mx-auto max-w-xl py-8 text-center flex flex-col items-center gap-4">
              <div className="size-12 rounded-[var(--rl-radius-md)] bg-[var(--rl-black)] text-white grid place-items-center shadow-sm">
                <Robot size={24} weight="fill" />
              </div>
              <div className="flex flex-col gap-1.5">
                <h4 className="text-base font-bold text-[var(--rl-text-strong)]">
                  RiskLocker Intelligence Copilot
                </h4>
                <p className="text-sm text-[var(--rl-text-muted)] leading-relaxed">
                  {readOnly
                    ? "Select a conversation from the left sidebar to inspect messages, SQL steps, and exported workbooks."
                    : "Ask anything across your motor ledger, comparison matrices, clients, plates, or paste up to 400+ entries for instant cross-checking."}
                </p>
              </div>
              {!readOnly && (
                <div className="grid sm:grid-cols-2 gap-2.5 text-left w-full pt-1">
                  {starters.map((s, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => onSelectStarterPrompt(s.prompt)}
                      className="w-full rounded-[var(--rl-radius-md)] border border-[var(--rl-border)] bg-white px-3.5 py-2.5 text-left hover:border-[var(--rl-black)] hover:bg-neutral-50 transition-colors cursor-pointer group"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-[var(--rl-text-strong)]">{s.label}</span>
                        <span className="text-[10px] text-[var(--rl-text-muted)] group-hover:text-[var(--rl-text-strong)]">
                          Use ↵
                        </span>
                      </div>
                      <div className="mt-1 text-xs text-[var(--rl-text-muted)] line-clamp-1">{s.prompt}</div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {messages.map((m, idx) => {
            const isUser = m.role === "user";
            const prevUserText =
              !isUser && idx > 0 && messages[idx - 1]?.role === "user"
                ? messages[idx - 1].content_markdown
                : "";
            const stepsOpen = expandedSteps[m.id] ?? !!m.isStreaming;
            const pdfLinks = (m.verified_links || []).filter(isPdfDocumentLink);
            const navLinks = (m.verified_links || []).filter((lnk) => !isPdfDocumentLink(lnk));

            // Collapsible long user pasted prompt (>6 lines or >500 chars)
            const userLines = isUser ? m.content_markdown.split(/\r?\n/).length : 0;
            const isLongUserPrompt = isUser && (userLines > 6 || m.content_markdown.length > 500);
            const userExpanded = !!expandedUserMsgs[m.id];

            if (isUser) {
              return (
                <div key={m.id} className="flex justify-end">
                  <div className="max-w-[85%] rounded-2xl bg-[var(--rl-black)] text-white px-4 py-2.5 shadow-xs text-sm leading-relaxed">
                    {isLongUserPrompt && !userExpanded ? (
                      <div className="flex flex-col gap-1.5">
                        <div className="flex items-center justify-between gap-3">
                          <span className="font-semibold text-xs text-neutral-200">
                            Bulk Prompt · {userLines.toLocaleString()} lines ({m.content_markdown.length.toLocaleString()} chars)
                          </span>
                          <button
                            type="button"
                            onClick={() => setExpandedUserMsgs((p) => ({ ...p, [m.id]: true }))}
                            className="text-xs font-semibold underline text-emerald-300 hover:text-emerald-200 cursor-pointer shrink-0"
                          >
                            Show full
                          </button>
                        </div>
                        <div className="text-xs text-neutral-300 line-clamp-2 whitespace-pre-wrap">
                          {m.content_markdown}
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-col gap-1.5">
                        <div className="whitespace-pre-wrap">{m.content_markdown}</div>
                        {isLongUserPrompt && (
                          <button
                            type="button"
                            onClick={() => setExpandedUserMsgs((p) => ({ ...p, [m.id]: false }))}
                            className="self-end text-[11px] font-medium underline text-neutral-300 hover:text-white cursor-pointer"
                          >
                            Collapse
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              );
            }

            return (
              <div key={m.id} className="flex flex-col items-start w-full">
                <div className="w-full flex flex-col gap-2.5 rounded-2xl bg-white border border-[var(--rl-border)] px-4 py-3.5 shadow-2xs text-[var(--rl-text-strong)]">
                  {/* Live Queue / Busy Wait Banner */}
                  {m.isStreaming && queueStatus && (
                    <div className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                      <HourglassMedium size={14} weight="fill" className="text-amber-600 animate-pulse shrink-0" />
                      <span>
                        {queueStatus.reason === "barrel_reload"
                          ? `AI is momentarily busy — resuming in ~${queueStatus.wait_seconds ?? 5}s...`
                          : `Waiting for your turn (#${queueStatus.position ?? 1} in queue)...`}
                      </span>
                    </div>
                  )}

                  {/* Thinking & Tool Steps */}
                  {m.tool_trace && m.tool_trace.length > 0 && (
                    <div className="rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50/80 px-3 py-2">
                      <button
                        type="button"
                        onClick={() => setExpandedSteps((p) => ({ ...p, [m.id]: !stepsOpen }))}
                        className="w-full flex items-center justify-between text-xs font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                      >
                        <span className="flex items-center gap-1.5">
                          {m.isStreaming ? (
                            <ArrowsClockwise size={13} className="animate-spin text-emerald-600" />
                          ) : (
                            <Sparkle size={13} weight="fill" className="text-emerald-600" />
                          )}
                          {m.isStreaming
                            ? "Investigating database..."
                            : `Checked ${m.tool_trace.length} live step${m.tool_trace.length === 1 ? "" : "s"}`}
                        </span>
                        {stepsOpen ? <CaretDown size={13} /> : <CaretRight size={13} />}
                      </button>

                      {stepsOpen && (
                        <div className="mt-2 flex flex-col gap-1.5 border-t border-neutral-200 pt-2">
                          {m.tool_trace.map((step) => {
                            const sqlKey = `${m.id}_${step.step_id}`;
                            const showSql = !!expandedSql[sqlKey];
                            return (
                              <div key={step.step_id} className="text-xs">
                                <div className="flex items-center justify-between gap-2">
                                  <div className="flex items-center gap-1.5 min-w-0">
                                    {step.status === "running" ? (
                                      <ArrowsClockwise size={12} className="animate-spin text-blue-600 shrink-0" />
                                    ) : step.status === "error" ? (
                                      <WarningCircle size={12} weight="fill" className="text-rose-600 shrink-0" />
                                    ) : (
                                      <CheckCircle size={12} weight="fill" className="text-emerald-600 shrink-0" />
                                    )}
                                    <span className="truncate text-[var(--rl-text)]">{step.label}</span>
                                  </div>
                                  <div className="flex items-center gap-2 shrink-0 font-mono text-[11px] text-[var(--rl-text-muted)]">
                                    {step.row_count !== null && step.row_count !== undefined && (
                                      <span>{step.row_count} rows</span>
                                    )}
                                    {step.elapsed_ms !== null && step.elapsed_ms !== undefined && (
                                      <span>{step.elapsed_ms}ms</span>
                                    )}
                                    {isAdmin && step.sql && (
                                      <button
                                        type="button"
                                        onClick={() => setExpandedSql((p) => ({ ...p, [sqlKey]: !showSql }))}
                                        className="text-blue-700 hover:underline cursor-pointer"
                                      >
                                        {showSql ? "Hide SQL" : "SQL"}
                                      </button>
                                    )}
                                  </div>
                                </div>
                                {isAdmin && showSql && step.sql && (
                                  <pre className="mt-1.5 overflow-x-auto rounded bg-neutral-900 p-2 font-mono text-[11px] text-neutral-100">
                                    {step.sql}
                                  </pre>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Message Body */}
                  {m.content_markdown ? (
                    <CopilotMarkdown content={m.content_markdown} onNavigateDeepLink={onNavigateDeepLink} />
                  ) : m.isStreaming ? (
                    <div className="flex items-center gap-2 py-1 text-sm text-[var(--rl-text-muted)]">
                      <span className="inline-block size-2 rounded-full bg-emerald-500 animate-ping" />
                      <span>Thinking...</span>
                    </div>
                  ) : null}

                  {/* Verified Document & PDF Quick-Action Cards */}
                  {pdfLinks.length > 0 && (
                    <div className="pt-2.5 border-t border-neutral-100 flex flex-col gap-2">
                      {pdfLinks.map((lnk, pIdx) => {
                        const docKey = `${m.id}_pdf_${pIdx}`;
                        const dlHref = resolvePdfDownloadHref(lnk);
                        const fallbackName = lnk.filename || `${lnk.kind || "document"}.pdf`;
                        const badgeText = pdfBadgeLabel(lnk.kind);
                        const isBusy = downloadingKey === docKey;
                        const isCopied = copiedLinkKey === docKey;
                        return (
                          <div
                            key={docKey}
                            className="rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50/80 px-3 py-2 flex flex-wrap items-center justify-between gap-2"
                          >
                            <div className="flex items-center gap-2.5 min-w-0">
                              <div className="size-8 rounded bg-[var(--rl-black)] text-white grid place-items-center shrink-0">
                                <FilePdf size={17} weight="fill" />
                              </div>
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span className="rounded border border-neutral-300 bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--rl-text-strong)]">
                                    {badgeText}
                                  </span>
                                  <span className="text-xs font-bold text-[var(--rl-text-strong)] truncate">
                                    {lnk.filename || lnk.label}
                                  </span>
                                </div>
                                {lnk.subtitle && (
                                  <div className="text-[11px] text-[var(--rl-text-muted)] truncate mt-0.5">
                                    {lnk.subtitle}
                                  </div>
                                )}
                              </div>
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <a
                                href={lnk.href}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 text-xs font-medium text-[var(--rl-text-strong)] hover:bg-neutral-100 transition-colors"
                              >
                                <ArrowSquareOut size={12} weight="bold" />
                                <span>Open</span>
                              </a>
                              <Button
                                type="button"
                                size="sm"
                                loading={isBusy}
                                onClick={() => void downloadFileFromUrl(m.id, docKey, dlHref, fallbackName)}
                                icon={<DownloadSimple size={13} weight="bold" />}
                                className="h-7 text-xs"
                              >
                                Download
                              </Button>
                              <button
                                type="button"
                                onClick={() => void copyAbsoluteUrl(m.id, docKey, lnk.href)}
                                className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 text-xs font-medium text-[var(--rl-text-strong)] hover:bg-neutral-100 transition-colors cursor-pointer"
                              >
                                {isCopied ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
                                <span>{isCopied ? "Copied" : "Copy Link"}</span>
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {/* Verified Navigation & Auto-Select Deep-Links */}
                  {navLinks.length > 0 && (
                    <div className="pt-2.5 border-t border-neutral-100 flex flex-wrap gap-1.5">
                      {navLinks.map((lnk, lIdx) => {
                        const isBatch = lnk.kind === "ledger_batch";
                        const isApiOrExternal =
                          lnk.href.startsWith("/api/") || lnk.href.startsWith("http://") || lnk.href.startsWith("https://");
                        const cls = `inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors ${
                          isBatch
                            ? "border-emerald-600 bg-emerald-600 text-white hover:bg-emerald-700"
                            : "border-neutral-200 bg-neutral-50 hover:bg-neutral-900 hover:text-white hover:border-neutral-900 text-[var(--rl-text-strong)]"
                        }`;
                        if (isApiOrExternal) {
                          return (
                            <a
                              key={lIdx}
                              href={lnk.href}
                              target="_blank"
                              rel="noopener noreferrer"
                              className={cls}
                            >
                              {linkIcon(lnk.kind)}
                              <span>{lnk.label}</span>
                              <ArrowSquareOut size={11} weight="bold" />
                            </a>
                          );
                        }
                        return (
                          <Link
                            key={lIdx}
                            href={lnk.href as Route}
                            onClick={() => onNavigateDeepLink?.()}
                            className={cls}
                          >
                            {linkIcon(lnk.kind)}
                            <span>{lnk.label}</span>
                            <ArrowSquareOut size={11} weight="bold" />
                          </Link>
                        );
                      })}
                    </div>
                  )}

                  {/* Multi-Format Artifacts (xlsx, docx, pptx, pdf, zip, json, png, svg, html) */}
                  {m.artifacts && m.artifacts.length > 0 && (
                    <div className="flex flex-col gap-2">
                      {m.artifacts.map((art) => {
                        const artKey = `art_${art.id}`;
                        const isArtBusy = downloadingKey === artKey;
                        const isArtCopied = copiedLinkKey === artKey;
                        const dlUrl = art.download_url.startsWith("/api/")
                          ? art.download_url
                          : `${API_BASE}${art.download_url}`;
                        const artKind = (art.kind || "").toLowerCase();
                        const previewHref =
                          art.preview?.preview_url || `/api/copilot/artifacts/${art.id}/preview`;
                        const canOpenNewTab = ["md", "pdf", "html", "png", "svg"].includes(artKind);
                        return (
                          <div
                            key={art.id}
                            className="rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50/70 p-3 flex flex-wrap items-center justify-between gap-2"
                          >
                            <div className="flex items-center gap-2.5 min-w-0">
                              <div className="size-8 rounded bg-[var(--rl-black)] text-white grid place-items-center shrink-0">
                                {artifactIcon(art.kind, 18)}
                              </div>
                              <div className="min-w-0">
                                <div className="text-xs font-bold text-[var(--rl-text-strong)] truncate">{art.filename}</div>
                                <div className="text-[11px] text-[var(--rl-text-muted)] font-mono">
                                  {art.kind.toUpperCase()}
                                  {art.row_count > 0 ? ` · ${art.row_count.toLocaleString()} items` : ""} ·{" "}
                                  {(art.size_bytes / 1024).toFixed(1)} KB
                                </div>
                              </div>
                            </div>
                            <div className="flex items-center gap-1.5 flex-wrap">
                              {canOpenNewTab && (
                                <a
                                  href={previewHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] px-2.5 text-xs font-semibold text-white hover:opacity-90 transition-opacity"
                                >
                                  <ArrowSquareOut size={12} weight="bold" />
                                  <span>Open New Tab</span>
                                </a>
                              )}
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => onOpenArtifact(art)}
                                className="h-7 text-xs"
                              >
                                Preview
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                loading={isArtBusy}
                                onClick={() => void handleDownloadArtifact(m.id, art)}
                                icon={<DownloadSimple size={13} weight="bold" />}
                                className="h-7 text-xs"
                              >
                                Download .{art.kind || "file"}
                              </Button>
                              <button
                                type="button"
                                onClick={() => void copyAbsoluteUrl(m.id, artKey, dlUrl)}
                                className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 text-xs font-medium text-[var(--rl-text-strong)] hover:bg-neutral-100 transition-colors cursor-pointer"
                              >
                                {isArtCopied ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
                                <span>{isArtCopied ? "Copied" : "Copy Link"}</span>
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {downloadError?.messageId === m.id && (
                    <div role="alert" className="rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-700">
                      {downloadError.message}
                    </div>
                  )}

                  {/* Human-in-the-Loop Action Cards & Universal Plan Mode */}
                  {m.action_cards && m.action_cards.length > 0 && (
                    <div className="flex flex-col gap-2">
                      {m.action_cards.map((act, aIdx) => {
                        const aKey = `${m.id}_${aIdx}`;
                        if (act.type === "action_plan" && typeof act.plan_id === "string" && act.plan_id) {
                          return (
                            <CopilotPlanCard
                              key={act.plan_id}
                              plan={act as unknown as CopilotActionPlan}
                              readOnly={readOnly}
                              onNavigateDeepLink={onNavigateDeepLink}
                            />
                          );
                        }
                        if (act.type === "session_cleanup") {
                          const cleanupTitle = typeof act.title === "string" ? act.title : "";
                          const redundantCount = typeof act.redundant_count === "number" ? act.redundant_count : 0;
                          const sessionIdsToTrash = Array.isArray(act.session_ids_to_trash)
                            ? act.session_ids_to_trash.map(String)
                            : [];
                          return (
                            <Card key={aIdx} className="p-3 border border-[var(--rl-border)] bg-neutral-50 flex flex-col gap-2">
                              <div className="flex items-center justify-between gap-2">
                                <div className="flex items-center gap-2">
                                  <ShieldCheck size={16} weight="fill" className="text-[var(--rl-black)]" />
                                  <span className="text-xs font-bold text-[var(--rl-text-strong)]">
                                    {cleanupTitle || `Clean ${redundantCount} Duplicate Uploads`}
                                  </span>
                                </div>
                                <Badge variant="default" className="text-[10px]">
                                  {redundantCount} Redundant
                                </Badge>
                              </div>
                              {actionResult[aKey] ? (
                                <div className="text-xs text-emerald-700 font-medium">{actionResult[aKey]}</div>
                              ) : (
                                <div className="flex flex-col gap-1.5">
                                  {actionError[aKey] && (
                                    <div className="text-xs text-rose-700">{actionError[aKey]}</div>
                                  )}
                                  {!readOnly && (
                                    <Button
                                      type="button"
                                      size="sm"
                                      loading={!!actionBusy[aKey]}
                                      onClick={() => handleCleanDuplicates(aKey, sessionIdsToTrash)}
                                      icon={<Trash size={13} />}
                                      className="h-7 text-xs w-fit"
                                    >
                                      Confirm &amp; Move {redundantCount} Duplicates to Trash
                                    </Button>
                                  )}
                                </div>
                              )}
                            </Card>
                          );
                        }
                        return null;
                      })}
                    </div>
                  )}

                  {/* Assistant Footer Toolbar */}
                  {!m.isStreaming && m.content_markdown && (
                    <div className="pt-2 border-t border-neutral-100 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--rl-text-muted)]">
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            navigator.clipboard.writeText(m.content_markdown);
                            setCopiedId(m.id);
                            setTimeout(() => setCopiedId(null), 1500);
                          }}
                          className="inline-flex items-center gap-1 rounded px-2 py-1 hover:bg-neutral-100 hover:text-[var(--rl-text-strong)] cursor-pointer"
                        >
                          {copiedId === m.id ? <Check size={13} className="text-emerald-600" /> : <Copy size={13} />}
                          <span>{copiedId === m.id ? "Copied" : "Copy"}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            navigator.clipboard.writeText(stripMarkdownForWhatsApp(m.content_markdown));
                            setWaCopiedId(m.id);
                            setTimeout(() => setWaCopiedId(null), 1500);
                          }}
                          className="inline-flex items-center gap-1 rounded px-2 py-1 hover:bg-emerald-50 hover:text-emerald-700 cursor-pointer"
                        >
                          <WhatsappLogo size={13} weight="fill" />
                          <span>{waCopiedId === m.id ? "WhatsApp Ready!" : "WhatsApp"}</span>
                        </button>
                        {!readOnly && prevUserText && (
                          <button
                            type="button"
                            disabled={streaming}
                            onClick={() => onRegenerate(prevUserText)}
                            className="inline-flex items-center gap-1 rounded px-2 py-1 hover:bg-neutral-100 hover:text-[var(--rl-text-strong)] cursor-pointer disabled:opacity-40"
                          >
                            <ArrowsClockwise size={13} />
                            <span>Retry</span>
                          </button>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5">
                        {m.model_used === "direct-db-verified" ? (
                          <span className="font-mono text-[11px] text-emerald-700 font-medium">
                            0 tok · Direct DB Verified
                          </span>
                        ) : typeof m.total_tokens === "number" && m.total_tokens > 0 ? (
                          <span className="font-mono text-[11px] text-neutral-400">
                            {m.total_tokens.toLocaleString()} tok{m.model_used ? ` · ${m.model_used.replace("gemini-", "")}` : ""}
                          </span>
                        ) : null}
                        {!readOnly && (
                          <>
                            <button
                              type="button"
                              onClick={() => onFeedback(m.id, m.feedback === "up" ? null : "up")}
                              className={`p-1 rounded cursor-pointer ${
                                m.feedback === "up"
                                  ? "bg-emerald-100 text-emerald-700"
                                  : "hover:bg-neutral-100 text-neutral-400"
                              }`}
                              title="Helpful"
                            >
                              <ThumbsUp size={13} weight={m.feedback === "up" ? "fill" : "regular"} />
                            </button>
                            <button
                              type="button"
                              onClick={() => onFeedback(m.id, m.feedback === "down" ? null : "down")}
                              className={`p-1 rounded cursor-pointer ${
                                m.feedback === "down"
                                  ? "bg-rose-100 text-rose-700"
                                  : "hover:bg-neutral-100 text-neutral-400"
                              }`}
                              title="Needs improvement"
                            >
                              <ThumbsDown size={13} weight={m.feedback === "down" ? "fill" : "regular"} />
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
          <div ref={endRef} />
        </div>
      </div>

      {/* Jump to Latest Button when user scrolled up */}
      {!isAtBottom && messages.length > 0 && (
        <button
          type="button"
          onClick={jumpToLatest}
          className="absolute bottom-3 left-1/2 -translate-x-1/2 z-10 inline-flex items-center gap-1.5 rounded-full border border-[var(--rl-border)] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--rl-text-strong)] shadow-md hover:bg-neutral-50 cursor-pointer"
        >
          <ArrowDown size={13} weight="bold" />
          <span>Jump to latest</span>
        </button>
      )}
    </div>
  );
}
