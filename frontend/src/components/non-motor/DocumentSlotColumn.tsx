"use client";

import { useMemo, useRef, useState } from "react";
import {
  ArrowsClockwise,
  CaretDown,
  CaretRight,
  CheckCircle,
  CloudArrowUp,
  Eye,
  FilePdf,
  MagnifyingGlass,
  Sparkle,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import {
  SLOT_META,
  type NonMotorClauseItem,
  type NonMotorDocumentDetail,
  type NonMotorSlotKey,
} from "./types";

type DocumentSlotColumnProps = {
  slot: NonMotorSlotKey;
  document: NonMotorDocumentDetail | null;
  uploading: boolean;
  extractingRequest: boolean;
  removing: boolean;
  isInspected: boolean;
  highlightedLabel?: string | null;
  onHoverLabel?: (label: string | null) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onTriggerExtract: (slot: NonMotorSlotKey) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
};

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function SectionAccordion({
  title,
  count,
  defaultOpen = true,
  children,
}: {
  title: string;
  count?: number;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2 text-left bg-[var(--rl-bg)]/60 hover:bg-[var(--rl-bg)] transition-colors cursor-pointer"
      >
        <div className="flex items-center gap-1.5">
          {open ? (
            <CaretDown size={13} weight="bold" className="text-[var(--rl-text-muted)]" />
          ) : (
            <CaretRight size={13} weight="bold" className="text-[var(--rl-text-muted)]" />
          )}
          <span className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            {title}
          </span>
        </div>
        {typeof count === "number" && (
          <span className="rounded-full bg-[var(--rl-surface)] border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-muted)]">
            {count}
          </span>
        )}
      </button>
      {open && <div className="p-3 border-t border-[var(--rl-border)]">{children}</div>}
    </div>
  );
}

function PagePill({
  page,
  onClick,
}: {
  page?: number | null;
  onClick: (p: number) => void;
}) {
  if (!page || page < 1) return null;
  return (
    <button
      type="button"
      onClick={() => onClick(page)}
      title={`Jump to page ${page}`}
      className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] hover:bg-white transition-colors cursor-pointer shrink-0"
    >
      p.{page}
    </button>
  );
}

export function DocumentSlotColumn({
  slot,
  document,
  uploading,
  extractingRequest,
  removing,
  isInspected,
  highlightedLabel,
  onHoverLabel,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
}: DocumentSlotColumnProps) {
  const meta = SLOT_META[slot];
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [confirmRemoveOpen, setConfirmRemoveOpen] = useState(false);
  const [clauseQuery, setClauseQuery] = useState("");
  const [clauseFilter, setClauseFilter] = useState<string>("all");

  const payload = document?.extracted_payload;
  const summary = payload?.policy_summary || {};
  const locations = Array.isArray(payload?.locations_and_risks) ? payload.locations_and_risks : [];
  const dynamicSections = Array.isArray(payload?.dynamic_sections) ? payload.dynamic_sections : [];
  const coverageItems = Array.isArray(payload?.coverage_items) ? payload.coverage_items : [];
  const perilsCovered = Array.isArray(payload?.perils_covered) ? payload.perils_covered : [];
  const premium = payload?.premium_breakdown || {};
  const excesses = Array.isArray(payload?.excesses_and_deductibles) ? payload.excesses_and_deductibles : [];
  const clauses: NonMotorClauseItem[] = useMemo(
    () => (Array.isArray(payload?.clauses_and_warranties) ? payload.clauses_and_warranties : []),
    [payload],
  );
  const notFoundItems = Array.isArray(payload?.not_found_or_missing) ? payload.not_found_or_missing : [];
  const uncertainItems = Array.isArray(payload?.uncertain_or_low_clarity) ? payload.uncertain_or_low_clarity : [];
  const skippedPages = Array.isArray(document?.extraction_meta?.skipped_boilerplate_pages)
    ? document.extraction_meta.skipped_boilerplate_pages
    : [];
  const highlights = Array.isArray(payload?.key_highlights) ? payload.key_highlights : [];

  const filteredClauses = useMemo(() => {
    const q = clauseQuery.trim().toLowerCase();
    return clauses.filter((cl) => {
      if (clauseFilter !== "all" && (cl.category || "clause").toLowerCase() !== clauseFilter) {
        return false;
      }
      if (!q) return true;
      return (
        String(cl.title || "").toLowerCase().includes(q) ||
        String(cl.code || "").toLowerCase().includes(q) ||
        String(cl.summary || "").toLowerCase().includes(q)
      );
    });
  }, [clauses, clauseQuery, clauseFilter]);

  function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    const file = files[0];
    onUploadFile(slot, file);
  }

  const isExtracting = document?.extraction_status === "extracting" || extractingRequest;

  const summaryRows: Array<{ label: string; value: string | null | undefined; mono?: boolean }> = [
    { label: "Insurer", value: summary.insurer },
    { label: "Ref / Policy No.", value: summary.policy_or_quote_no, mono: true },
    { label: "Date of Issue", value: summary.date_of_issue, mono: true },
    { label: "Insured", value: summary.insured_name },
    { label: "Interested Parties", value: summary.interested_parties },
    { label: "Class", value: summary.policy_class },
    {
      label: "Period",
      value:
        summary.period_from || summary.period_to
          ? `${summary.period_from || "?"} → ${summary.period_to || "?"}`
          : null,
      mono: true,
    },
    { label: "Total Sum Insured", value: summary.total_sum_insured, mono: true },
    { label: "Total Payable", value: summary.total_payable || premium.total_payable, mono: true },
  ];

  const riskRows: Array<{ label: string; value: string | null | undefined; mono?: boolean }> = [
    { label: "Situation of Risk", value: summary.risk_location },
    { label: "Occupied As", value: summary.occupied_as },
    { label: "Construction Class", value: summary.construction_class, mono: true },
    {
      label: "PIAM / Trade Code",
      value:
        summary.piam_code && summary.tariff_group
          ? `${summary.piam_code} (${summary.tariff_group})`
          : summary.piam_code || summary.tariff_group,
      mono: true,
    },
    { label: "Basic Rate", value: summary.basic_rate, mono: true },
    { label: "Scope of Cover", value: summary.scope_of_cover },
    {
      label: "Account / Product / Inv.",
      value: [summary.account_code, summary.product_code, summary.invoice_no].filter(Boolean).join(" · ") || null,
      mono: true,
    },
  ];

  const premiumRows: Array<{ label: string; value: string | null | undefined }> = [
    { label: "Basic Premium", value: premium.basic_premium },
    { label: "Extensions", value: premium.extensions_total },
    { label: "Discount / Loading", value: premium.discount_or_loading },
    { label: "Gross Premium", value: premium.gross_premium },
    {
      label: premium.service_tax_pct ? `Service Tax (${premium.service_tax_pct})` : "Service Tax",
      value: premium.service_tax_amount,
    },
    { label: "Stamp Duty", value: premium.stamp_duty },
    { label: "Adjustment Amount", value: premium.adjustment_amount },
  ];

  return (
    <div
      className={`flex flex-col rounded-[var(--rl-radius)] border bg-[var(--rl-surface)] shadow-card overflow-hidden transition-all ${
        isInspected ? "border-[var(--rl-black)] ring-1 ring-[var(--rl-black)]/10" : "border-[var(--rl-border)]"
      }`}
    >
      {/* Top accent strip */}
      <div className={`h-1.5 w-full ${meta.accentBar}`} />

      {/* Column Header */}
      <div className="px-4 py-3 border-b border-[var(--rl-border)] bg-[var(--rl-surface)]">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-[11px] font-bold text-[var(--rl-text-muted)]">
                {meta.step}
              </span>
              <h2 className="text-[15.5px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                {meta.label}
              </h2>
            </div>
            <p className="text-[12px] text-[var(--rl-text-muted)] mt-0.5">{meta.subtitle}</p>
          </div>

          {document ? (
            <Badge
              variant={
                document.extraction_status === "ready"
                  ? "success"
                  : document.extraction_status === "failed"
                    ? "danger"
                    : document.extraction_status === "extracting"
                      ? "warning"
                      : "default"
              }
            >
              {document.extraction_status === "ready"
                ? "Extracted"
                : document.extraction_status === "extracting"
                  ? "Reading…"
                  : document.extraction_status === "failed"
                    ? "Failed"
                    : "Uploaded"}
            </Badge>
          ) : (
            <span className={`inline-flex items-center rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[11px] font-semibold ${meta.pillClass}`}>
              Awaiting PDF
            </span>
          )}
        </div>
      </div>

      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = "";
        }}
      />

      {/* Column Body */}
      <div className="flex-1 p-3.5 space-y-3 bg-[var(--rl-bg)]/45">
        {uploading ? (
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-2.5">
            <Spinner size={24} className="mx-auto text-[var(--rl-red)]" />
            <div className="text-[13.5px] font-semibold text-[var(--rl-text-strong)]">
              Securing &amp; uploading PDF…
            </div>
            <p className="text-[12px] text-[var(--rl-text-muted)]">
              Checking PDF safety and storing in isolated Non-Motor vault.
            </p>
          </div>
        ) : !document ? (
          <div
            role="button"
            tabIndex={0}
            onClick={() => fileInputRef.current?.click()}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              handleFiles(e.dataTransfer.files);
            }}
            className={`group rounded-[var(--rl-radius)] border-2 border-dashed p-7 text-center transition-all cursor-pointer select-none ${
              dragActive
                ? "border-[var(--rl-red)] bg-[var(--rl-red-light)] scale-[0.99]"
                : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-black)] hover:shadow-sm"
            }`}
          >
            <div className="mx-auto grid size-11 place-items-center rounded-full bg-[var(--rl-bg)] border border-[var(--rl-border)] text-[var(--rl-text-strong)] group-hover:scale-105 transition-transform">
              <CloudArrowUp size={22} weight="bold" />
            </div>
            <div className="mt-3 text-[13.5px] font-bold text-[var(--rl-text-strong)]">
              Drop {meta.label} PDF
            </div>
            <p className="mt-1 text-[12px] text-[var(--rl-text-muted)] leading-relaxed">
              Supports 13–30+ page schedules, quotations, and issued policy packs.
            </p>
            <div className="mt-3">
              <span className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-1.5 text-[12px] font-semibold text-[var(--rl-text-strong)] group-hover:bg-[var(--rl-black)] group-hover:text-white group-hover:border-[var(--rl-black)] transition-colors">
                Browse PDF File
              </span>
            </div>
          </div>
        ) : (
          <>
            {/* Uploaded File Control Card */}
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-3 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2 min-w-0">
                  <FilePdf size={18} weight="fill" className="text-[var(--rl-red)] shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <div
                      className="text-[13px] font-bold text-[var(--rl-text-strong)] truncate"
                      title={document.original_filename}
                    >
                      {document.original_filename}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-[11px] text-[var(--rl-text-muted)]">
                      <span>{document.page_count} pages</span>
                      <span>·</span>
                      <span>{formatBytes(document.file_size_bytes)}</span>
                      {document.extraction_meta?.total_tokens ? (
                        <>
                          <span>·</span>
                          <span>{document.extraction_meta.total_tokens.toLocaleString()} tok</span>
                        </>
                      ) : null}
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-[var(--rl-border)]">
                <Button
                  type="button"
                  size="sm"
                  variant={isInspected ? "primary" : "secondary"}
                  icon={<Eye size={13} weight="bold" />}
                  onClick={() => onInspectPage(slot, 1)}
                >
                  Inspect PDF
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={document.extraction_status === "ready" ? "secondary" : "primary"}
                  loading={isExtracting}
                  icon={<Sparkle size={13} weight="bold" />}
                  onClick={() => onTriggerExtract(slot)}
                >
                  {document.extraction_status === "ready" ? "Re-Extract" : "Extract"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={isExtracting || uploading}
                  icon={<ArrowsClockwise size={13} weight="bold" />}
                  onClick={() => fileInputRef.current?.click()}
                >
                  Replace
                </Button>
                <button
                  type="button"
                  disabled={isExtracting || removing}
                  onClick={() => setConfirmRemoveOpen(true)}
                  title="Remove document from this slot"
                  className="ml-auto rounded-[var(--rl-radius-sm)] p-1.5 text-[var(--rl-text-muted)] hover:bg-[var(--rl-red-light)] hover:text-[var(--rl-red)] transition-colors cursor-pointer disabled:opacity-40"
                >
                  <Trash size={14} weight="bold" />
                </button>
              </div>
            </div>

            {/* Extraction States */}
            {isExtracting ? (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-6 text-center space-y-2">
                <Spinner size={22} className="mx-auto text-[var(--rl-red)]" />
                <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">
                  Vision Extraction Running ({document.page_count} pages)
                </div>
                <p className="text-[12px] text-[var(--rl-text-muted)]">
                  Reading schedule tables, sums insured, excesses, and warranties with dedicated Non-Motor AI capacity…
                </p>
              </div>
            ) : document.extraction_status === "failed" ? (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] p-3.5 space-y-2">
                <div className="flex items-center gap-1.5 text-[12.5px] font-bold text-[var(--rl-red)]">
                  <WarningCircle size={16} weight="fill" />
                  Extraction Failed
                </div>
                <p className="text-[12px] text-[var(--rl-text-strong)] leading-snug break-words">
                  {document.extraction_error || "AI Vision could not extract this PDF."}
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="danger"
                  loading={extractingRequest}
                  onClick={() => onTriggerExtract(slot)}
                >
                  Retry Extraction
                </Button>
              </div>
            ) : document.extraction_status === "uploaded" ? (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 text-center space-y-2.5">
                <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">
                  Ready for AI Vision Reading
                </div>
                <p className="text-[12px] text-[var(--rl-text-muted)]">
                  Click <strong>Extract</strong> to read all {document.page_count} pages and save the structured breakdown to this session.
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  loading={extractingRequest}
                  icon={<Sparkle size={14} weight="bold" />}
                  onClick={() => onTriggerExtract(slot)}
                >
                  Run AI Vision Extraction
                </Button>
              </div>
            ) : (
              /* Extracted Payload Views */
              <div className="space-y-2.5">
                {/* 1. Policy Snapshot */}
                <SectionAccordion title="Policy Snapshot" defaultOpen={true}>
                  <dl className="grid grid-cols-1 gap-2">
                    {summaryRows.map((r) => (
                      <div key={r.label} className="flex items-baseline justify-between gap-3 text-[12px]">
                        <dt className="text-[var(--rl-text-muted)] shrink-0">{r.label}</dt>
                        <dd
                          className={`text-right text-[var(--rl-text-strong)] break-words ${
                            r.mono ? "font-mono font-semibold" : "font-medium"
                          }`}
                        >
                          {r.value || "—"}
                        </dd>
                      </div>
                    ))}
                  </dl>
                  {Array.isArray(summary.source_pages) && summary.source_pages.length > 0 && (
                    <div className="mt-2.5 pt-2 border-t border-[var(--rl-border)] flex flex-wrap items-center gap-1">
                      <span className="text-[10.5px] text-[var(--rl-text-muted)] mr-1">Pages:</span>
                      {summary.source_pages.slice(0, 8).map((p) => (
                        <PagePill key={p} page={p} onClick={(pg) => onInspectPage(slot, pg)} />
                      ))}
                    </div>
                  )}
                </SectionAccordion>

                {/* 2. Risk & Property Details */}
                {riskRows.some((r) => Boolean(r.value)) && (
                  <SectionAccordion title="Risk & Property Details" defaultOpen={true}>
                    <dl className="grid grid-cols-1 gap-2">
                      {riskRows
                        .filter((r) => Boolean(r.value))
                        .map((r) => {
                          const isHl = highlightedLabel && highlightedLabel.toLowerCase() === r.label.toLowerCase();
                          return (
                            <div
                              key={r.label}
                              onMouseEnter={() => onHoverLabel?.(r.label)}
                              onMouseLeave={() => onHoverLabel?.(null)}
                              className={`flex items-baseline justify-between gap-3 text-[12px] rounded px-1.5 py-0.5 transition-colors ${
                                isHl ? "bg-amber-100/80 ring-1 ring-amber-400" : ""
                              }`}
                            >
                              <dt className="text-[var(--rl-text-muted)] shrink-0">{r.label}</dt>
                              <dd
                                className={`text-right text-[var(--rl-text-strong)] break-words ${
                                  r.mono ? "font-mono font-semibold" : "font-medium"
                                }`}
                              >
                                {r.value}
                              </dd>
                            </div>
                          );
                        })}
                    </dl>
                  </SectionAccordion>
                )}

                {/* 3. Premium & Tax */}
                <SectionAccordion title="Premium & Tax Breakdown" defaultOpen={true}>
                  <dl className="grid grid-cols-1 gap-1.5">
                    {premiumRows.map((r) => (
                      <div key={r.label} className="flex items-baseline justify-between gap-2 text-[12px]">
                        <dt className="text-[var(--rl-text-muted)]">{r.label}</dt>
                        <dd className="font-mono text-[var(--rl-text-strong)]">{r.value || "—"}</dd>
                      </div>
                    ))}
                    <div className="mt-1 pt-1.5 border-t border-[var(--rl-border)] flex items-baseline justify-between gap-2 text-[12.5px]">
                      <dt className="font-bold text-[var(--rl-text-strong)]">Total Payable</dt>
                      <dd className="font-mono font-bold text-[var(--rl-text-strong)]">
                        {premium.total_payable || summary.total_payable || "—"}
                      </dd>
                    </div>
                  </dl>
                  {premium.math_check_note && (
                    <div
                      className={`mt-2.5 flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] px-2.5 py-1.5 text-[11px] font-medium ${
                        document.extraction_meta?.math_verified
                          ? "bg-[var(--rl-success-light)] text-[var(--rl-success)]"
                          : "bg-[var(--rl-warning-light)] text-[var(--rl-warning)]"
                      }`}
                    >
                      <CheckCircle size={13} weight="fill" className="shrink-0" />
                      <span>{premium.math_check_note}</span>
                      {premium.page_number ? (
                        <span className="ml-auto">
                          <PagePill page={premium.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                        </span>
                      ) : null}
                    </div>
                  )}
                </SectionAccordion>

                {/* 4. Perils Covered */}
                {perilsCovered.length > 0 && (
                  <SectionAccordion title="Perils Covered" count={perilsCovered.length} defaultOpen={true}>
                    <div className="space-y-1.5">
                      {perilsCovered.map((peril, idx) => (
                        <div
                          key={`${peril.code || peril.title}-${idx}`}
                          className="flex items-start justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2"
                        >
                          <div className="space-y-0.5 min-w-0">
                            <div className="text-[12px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                              {peril.code && (
                                <span className="font-mono text-[10.5px] rounded bg-white border border-[var(--rl-border)] px-1 py-0.5 mr-1.5">
                                  {peril.code}
                                </span>
                              )}
                              {peril.title}
                            </div>
                            {peril.excess_note && (
                              <div className="font-mono text-[11px] text-[var(--rl-red)]">{peril.excess_note}</div>
                            )}
                          </div>
                          <PagePill page={peril.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                        </div>
                      ))}
                    </div>
                  </SectionAccordion>
                )}

                {/* 5. Coverage & Sums Insured */}
                <SectionAccordion title="Coverage & Sums Insured" count={coverageItems.length} defaultOpen={true}>
                  {coverageItems.length === 0 ? (
                    <p className="text-[12px] text-[var(--rl-text-muted)]">No itemized coverage lines extracted.</p>
                  ) : (
                    <div className="space-y-2">
                      {coverageItems.map((item, idx) => (
                        <div
                          key={`${item.title}-${idx}`}
                          className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 space-y-1"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                              {item.item_no ? <span className="font-mono text-[11px] text-[var(--rl-text-muted)] mr-1.5">{item.item_no}</span> : null}
                              {item.title}
                            </div>
                            <PagePill page={item.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                          </div>
                          {item.description && (
                            <p className="text-[11.5px] text-[var(--rl-text-muted)] leading-snug">{item.description}</p>
                          )}
                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-0.5 font-mono text-[11px]">
                            {item.sum_insured && (
                              <span className="font-semibold text-[var(--rl-text-strong)]">SI: {item.sum_insured}</span>
                            )}
                            {item.premium && <span className="text-[var(--rl-text-muted)]">Prem: {item.premium}</span>}
                            {item.rate && <span className="text-[var(--rl-text-muted)]">Rate: {item.rate}</span>}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </SectionAccordion>

                {/* 4. Excesses & Deductibles */}
                <SectionAccordion title="Excesses & Deductibles" count={excesses.length} defaultOpen={excesses.length > 0}>
                  {excesses.length === 0 ? (
                    <p className="text-[12px] text-[var(--rl-text-muted)]">No specific excesses extracted.</p>
                  ) : (
                    <div className="space-y-2">
                      {excesses.map((exc, idx) => (
                        <div
                          key={`${exc.title}-${idx}`}
                          className="flex items-start justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2"
                        >
                          <div className="space-y-0.5">
                            <div className="text-[12px] font-semibold text-[var(--rl-text-strong)]">{exc.title}</div>
                            <div className="font-mono text-[11.5px] font-semibold text-[var(--rl-red)]">
                              {exc.amount_or_formula}
                            </div>
                            {exc.applies_to && (
                              <div className="text-[11px] text-[var(--rl-text-muted)]">{exc.applies_to}</div>
                            )}
                          </div>
                          <PagePill page={exc.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                        </div>
                      ))}
                    </div>
                  )}
                </SectionAccordion>

                {/* 5. Clauses, Endorsements & Warranties */}
                <SectionAccordion title="Clauses & Warranties" count={clauses.length} defaultOpen={true}>
                  {clauses.length === 0 ? (
                    <p className="text-[12px] text-[var(--rl-text-muted)]">No clauses or warranties extracted.</p>
                  ) : (
                    <div className="space-y-2">
                      <div className="relative">
                        <MagnifyingGlass
                          size={13}
                          weight="bold"
                          className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
                        />
                        <Input
                          value={clauseQuery}
                          onChange={(e) => setClauseQuery(e.target.value)}
                          placeholder="Filter clauses or codes…"
                          className="pl-7 h-8 text-[12px]"
                        />
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {["all", "warranty", "extension", "endorsement", "clause", "exclusion", "subjectivity"].map((cat) => (
                          <button
                            key={cat}
                            type="button"
                            onClick={() => setClauseFilter(cat)}
                            className={`rounded-[4px] px-2 py-0.5 text-[10.5px] font-semibold capitalize transition-colors cursor-pointer ${
                              clauseFilter === cat
                                ? "bg-[var(--rl-black)] text-white"
                                : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                            }`}
                          >
                            {cat}
                          </button>
                        ))}
                      </div>
                      <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-0.5">
                        {filteredClauses.map((cl, idx) => (
                          <div
                            key={`${cl.code || cl.title}-${idx}`}
                            className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 p-2 space-y-1"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="text-[12px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                                {cl.code && (
                                  <span className="font-mono text-[10.5px] rounded bg-white border border-[var(--rl-border)] px-1 py-0.5 mr-1.5">
                                    {cl.code}
                                  </span>
                                )}
                                {cl.title}
                              </div>
                              <PagePill page={cl.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                            </div>
                            {cl.sub_limit_or_note && (
                              <div className="font-mono text-[10.5px] text-[var(--rl-text-strong)] bg-white/80 border border-[var(--rl-border)] rounded px-1.5 py-0.5 inline-block">
                                {cl.sub_limit_or_note}
                              </div>
                            )}
                            {cl.summary && (
                              <p className="text-[11.5px] text-[var(--rl-text-muted)] leading-snug">{cl.summary}</p>
                            )}
                          </div>
                        ))}
                        {filteredClauses.length === 0 && (
                          <p className="text-[11.5px] text-[var(--rl-text-muted)] py-2 text-center">
                            No matching clauses.
                          </p>
                        )}
                      </div>
                    </div>
                  )}
                </SectionAccordion>

                {/* 6. Key Highlights */}
                {highlights.length > 0 && (
                  <SectionAccordion title="Key Highlights" count={highlights.length} defaultOpen={false}>
                    <ul className="space-y-1.5 list-disc pl-4 text-[12px] text-[var(--rl-text-strong)]">
                      {highlights.map((h, i) => (
                        <li key={i} className="leading-snug">
                          {h}
                        </li>
                      ))}
                    </ul>
                  </SectionAccordion>
                )}

                {/* 7. Multi-Location & Class-Specific Schedules */}
                {locations.length > 1 && (
                  <SectionAccordion title="Risk Locations" count={locations.length} defaultOpen={false}>
                    <div className="space-y-2">
                      {locations.map((loc, i) => (
                        <div key={i} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2 text-[11.5px] space-y-0.5">
                          <div className="flex items-center justify-between gap-2 font-semibold text-[var(--rl-text-strong)]">
                            <span>{loc.location_no ? `Loc ${loc.location_no}` : `Location ${i + 1}`}</span>
                            <PagePill page={loc.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                          </div>
                          <div>{loc.address_or_site}</div>
                          {loc.occupancy_or_business && (
                            <div className="text-[var(--rl-text-muted)]">{loc.occupancy_or_business}</div>
                          )}
                        </div>
                      ))}
                    </div>
                  </SectionAccordion>
                )}

                {dynamicSections.map((sec) => (
                  <SectionAccordion key={sec.section_title} title={sec.section_title} count={sec.rows.length} defaultOpen={false}>
                    <dl className="space-y-1.5">
                      {sec.rows.map((r, i) => (
                        <div key={`${r.label}-${i}`} className="flex items-baseline justify-between gap-2 text-[11.5px]">
                          <dt className="text-[var(--rl-text-muted)]">{r.label}</dt>
                          <dd className="text-right font-medium text-[var(--rl-text-strong)] flex items-center gap-1.5">
                            <span>{r.value}</span>
                            <PagePill page={r.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </SectionAccordion>
                ))}

                {/* 8. Not Found / Unclear / Skipped Transparency Audit */}
                {(notFoundItems.length > 0 || uncertainItems.length > 0 || skippedPages.length > 0) && (
                  <SectionAccordion
                    title="Missing & Audit Log"
                    count={notFoundItems.length + uncertainItems.length}
                    defaultOpen={notFoundItems.length > 0}
                  >
                    <div className="space-y-2 text-[11.5px]">
                      {notFoundItems.map((nf, i) => (
                        <div key={`nf-${i}`} className="rounded border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 px-2.5 py-1.5">
                          <div className="font-semibold text-[var(--rl-text-strong)]">Not Found: {nf.field_or_item}</div>
                          <div className="text-[var(--rl-text-muted)]">{nf.reason}</div>
                        </div>
                      ))}
                      {uncertainItems.map((u, i) => (
                        <div key={`unc-${i}`} className="rounded border border-amber-300 bg-amber-50/70 px-2.5 py-1.5">
                          <div className="font-semibold text-amber-900">Needs Check: {u.item}</div>
                          <div className="text-amber-800">{u.note}</div>
                        </div>
                      ))}
                      {skippedPages.length > 0 && (
                        <div className="text-[11px] text-[var(--rl-text-muted)] pt-1">
                          Skipped {skippedPages.length} generic boilerplate wording page(s):{" "}
                          <span className="font-mono">
                            {skippedPages.map((p) => `p.${p.page_number}`).join(", ")}
                          </span>
                        </div>
                      )}
                    </div>
                  </SectionAccordion>
                )}
              </div>
            )}
          </>
        )}
      </div>

      <ConfirmDialog
        open={confirmRemoveOpen}
        onOpenChange={setConfirmRemoveOpen}
        title={`Remove ${meta.label} PDF?`}
        message="This removes the uploaded PDF and its extracted output from this column. You can upload another PDF anytime."
        confirmLabel="Remove PDF"
        loading={removing}
        onConfirm={() => {
          setConfirmRemoveOpen(false);
          onRemoveDocument(slot);
        }}
      />
    </div>
  );
}
