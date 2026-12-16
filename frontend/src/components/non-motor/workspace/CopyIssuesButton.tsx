"use client";

import { useState } from "react";
import { CaretDown, Check, Copy, EnvelopeSimple, Eye, Table, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import type { NonMotorAmendmentReport, NonMotorCheckPair, NonMotorSessionDetail } from "../types";
import { resolvePairSlice } from "./pair-summary-utils";

function buildSampleReport(session: NonMotorSessionDetail, pair: NonMotorCheckPair): NonMotorAmendmentReport {
  const slice = resolvePairSlice(session.comparison_summary, pair);
  const targetSlot = slice.targetSlot || (session.documents.renewal_policy ? "renewal_policy" : "renewal_quotation");
  const issues = slice.mustCheckRows
    .filter((r) => r.status === "mismatch" || r.status === "critical")
    .map((r) => ({
      id: `mc:${r.key}`,
      category: "Must-Check",
      severity: "warning" as const,
      field: r.label,
      found: r.values[targetSlot] || "Missing",
      expected: r.values[slice.baseSlot] || "Missing",
      delta: r.delta_text || null,
      occurrences: [{ page: 1, snippet: "Sample document page 1" }],
      occurrence_count: 1,
    }));
  const notepadLines = [
    `NON-MOTOR AMENDMENT / ISSUE LIST (${session.existing_policy_no || session.title})`,
    ...issues.map((i, idx) => `${idx + 1}. ${i.field}: Found "${i.found}" -> Should be "${i.expected}" (p.1)`),
  ];
  return {
    session_id: session.id,
    pair,
    base_slot: slice.baseSlot,
    target_slot: targetSlot,
    pdf_scanned: true,
    issue_count: issues.length,
    matched_count: slice.mustCheckRows.length - issues.length,
    issues,
    notepad_text: notepadLines.join("\n"),
    email_text: notepadLines.join("\n"),
    tsv_text: ["#\tField\tFound\tShould Be", ...issues.map((i, idx) => `${idx + 1}\t${i.field}\t${i.found}\t${i.expected}`)].join("\n"),
  };
}

export function CopyIssuesButton({
  session,
  sampleMode,
  checkPair,
  compact = false,
}: {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  checkPair: NonMotorCheckPair;
  compact?: boolean;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [copiedMode, setCopiedMode] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [previewReport, setPreviewReport] = useState<NonMotorAmendmentReport | null>(null);

  async function fetchReport(): Promise<NonMotorAmendmentReport> {
    if (sampleMode) return buildSampleReport(session, checkPair);
    const param = checkPair === "all" ? "auto" : checkPair;
    return api<NonMotorAmendmentReport>(`/non-motor/sessions/${encodeURIComponent(session.id)}/amendment-report?pair=${encodeURIComponent(param)}`);
  }

  async function copyFormat(format: "notepad" | "email" | "tsv" | "preview") {
    setBusy(true);
    setMenuOpen(false);
    try {
      const report = await fetchReport();
      if (format === "preview") {
        setPreviewReport(report);
        return;
      }
      const txt = format === "email" ? report.email_text : format === "tsv" ? report.tsv_text : report.notepad_text;
      await navigator.clipboard.writeText(txt);
      setCopiedMode(format);
      setTimeout(() => setCopiedMode(null), 2200);
      toast(
        report.issue_count === 0
          ? "Copied clean verification summary to clipboard."
          : `Copied ${report.issue_count} flagged issue${report.issue_count === 1 ? "" : "s"} (${format.toUpperCase()}) with PDF pages.`,
        "success",
      );
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not build amendment report.", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="relative inline-flex items-stretch">
        <Button
          type="button"
          size="sm"
          variant={copiedMode ? "primary" : "secondary"}
          loading={busy}
          disabled={session.ready_count < 2}
          icon={copiedMode ? <Check size={13} weight="bold" /> : <Copy size={13} weight="bold" />}
          onClick={() => void copyFormat("notepad")}
          className="rounded-r-none border-r-0"
        >
          {copiedMode ? "Copied!" : compact ? "Copy Issues" : "Copy Issues (Notepad)"}
        </Button>
        <button
          type="button"
          disabled={busy || session.ready_count < 2}
          onClick={() => setMenuOpen((v) => !v)}
          aria-label="More copy formats"
          className="inline-flex items-center justify-center rounded-r-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-1.5 text-[var(--rl-text)] hover:border-[var(--rl-black)] disabled:opacity-45 cursor-pointer"
        >
          <CaretDown size={11} weight="bold" />
        </button>

        {menuOpen && (
          <>
            <div className="fixed inset-0 z-30" onClick={() => setMenuOpen(false)} />
            <div className="absolute right-0 top-full mt-1 z-40 w-60 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white py-1 shadow-lg text-[12px]">
              <button type="button" onClick={() => void copyFormat("notepad")} className="w-full flex items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--rl-bg)] cursor-pointer">
                <Copy size={13} weight="bold" /> Copy Plain Table (Notepad)
              </button>
              <button type="button" onClick={() => void copyFormat("email")} className="w-full flex items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--rl-bg)] cursor-pointer">
                <EnvelopeSimple size={13} weight="bold" /> Copy for Insurer Email / WhatsApp
              </button>
              <button type="button" onClick={() => void copyFormat("tsv")} className="w-full flex items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--rl-bg)] cursor-pointer">
                <Table size={13} weight="bold" /> Copy TSV Table (Excel)
              </button>
              <div className="my-1 border-t border-[var(--rl-border)]" />
              <button type="button" onClick={() => void copyFormat("preview")} className="w-full flex items-center gap-2 px-3 py-1.5 text-left text-[var(--rl-text-strong)] font-semibold hover:bg-[var(--rl-bg)] cursor-pointer">
                <Eye size={13} weight="bold" /> Preview Amendment Text
              </button>
            </div>
          </>
        )}
      </div>

      {previewReport && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4">
          <div className="w-full max-w-3xl rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white shadow-xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-[var(--rl-border)] px-4 py-3">
              <div>
                <h3 className="text-[14.5px] font-bold text-[var(--rl-text-strong)]">Amendment / Issue Report ({previewReport.issue_count} flagged)</h3>
                <p className="text-[11.5px] text-[var(--rl-text-muted)]">
                  Ready to paste into Notepad, insurer email, or Excel — includes every PDF page where the wrong value appears.
                </p>
              </div>
              <button type="button" onClick={() => setPreviewReport(null)} className="rounded p-1.5 hover:bg-[var(--rl-bg)] cursor-pointer">
                <X size={15} weight="bold" />
              </button>
            </div>
            <div className="p-4">
              <pre className="max-h-[55vh] overflow-auto rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 font-mono text-[11.5px] text-[var(--rl-text-strong)] whitespace-pre-wrap">
                {previewReport.notepad_text}
              </pre>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--rl-border)] px-4 py-2.5 bg-[var(--rl-bg)]/50">
              <Button size="sm" variant="secondary" icon={<EnvelopeSimple size={13} weight="bold" />} onClick={() => void navigator.clipboard.writeText(previewReport.email_text).then(() => toast("Email draft copied.", "success"))}>
                Copy Email Draft
              </Button>
              <Button size="sm" variant="primary" icon={<Copy size={13} weight="bold" />} onClick={() => void navigator.clipboard.writeText(previewReport.notepad_text).then(() => toast("Notepad table copied.", "success"))}>
                Copy Notepad Text
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
