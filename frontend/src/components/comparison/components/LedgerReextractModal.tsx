"use client";

import React, { useEffect, useMemo, useState } from "react";
import { ArrowsClockwise, Check, CheckCircle, FilePdf, WarningCircle } from "@phosphor-icons/react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { api, fileUrl } from "@/lib/api";
import type { ComparisonEntry } from "../types";

type ReextractMode = "single" | "selected" | "all";

interface PreviewCandidate {
  session_id: string;
  uploaded_file_id?: string | null;
  company_name: string;
  filename?: string | null;
  is_ref: boolean;
  label: string;
  uploaded_at?: string | null;
  values: Record<string, string>;
}

interface ProposedFieldItem {
  value: string;
  source_session_id: string | null;
  source_label: string | null;
  reason: string;
  changed: boolean;
}

interface PreviewResponse {
  tenure_id: string;
  mode: ReextractMode;
  needs_confirmation: boolean;
  fields: string[];
  candidates: PreviewCandidate[];
  current_values: Record<string, string>;
  proposed: Record<string, ProposedFieldItem>;
  top_source: {
    kind: string;
    label: string;
    company_name?: string | null;
    session_id?: string | null;
    uploaded_file_id?: string | null;
    filename?: string | null;
    is_ref?: boolean;
    completeness_score?: number | null;
  } | null;
}

const FIELD_LABELS: Record<string, string> = {
  customer_name: "Customer / Business Name",
  ic_or_brn: "NRIC / BRN",
  vehicle_no: "Registration / Plate No.",
  car_model: "Car Model",
  engine_cc: "Engine CC / Capacity",
  manufacture_year: "Year of Make",
  vehicle_type: "Vehicle Type",
  powertrain: "Powertrain",
  chassis_no: "Chassis No.",
  engine_no: "Engine No.",
};

export interface LedgerReextractModalProps {
  isOpen: boolean;
  onClose: () => void;
  tenureId: string;
  entries: ComparisonEntry[];
  onApplied: (updatedComparison: any, sourceLabel?: string) => void;
}

export function LedgerReextractModal({
  isOpen,
  onClose,
  tenureId,
  entries,
  onApplied,
}: LedgerReextractModalProps) {
  const quoteSources = useMemo(() => {
    const seen = new Set<string>();
    const list: Array<{
      sessionId: string;
      companyName: string;
      isRef: boolean;
      uploadedFileId?: string | null;
      filename?: string | null;
    }> = [];
    for (const e of entries) {
      if (!e.session_id || seen.has(e.session_id)) continue;
      seen.add(e.session_id);
      list.push({
        sessionId: e.session_id,
        companyName: e.company_name || "Quotation",
        isRef: Boolean(e.is_referred_case),
        uploadedFileId: e.uploaded_file_id,
        filename: (e as any).uploaded_file_name || e.source_quotation_no || e.quotation_ref || null,
      });
    }
    return list;
  }, [entries]);

  const [mode, setMode] = useState<ReextractMode>("single");
  const [singleSessionId, setSingleSessionId] = useState<string>("");
  const [selectedSessionIds, setSelectedSessionIds] = useState<string[]>([]);
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [editedValues, setEditedValues] = useState<Record<string, string>>({});
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setPreview(null);
    setError(null);
    if (quoteSources.length > 0) {
      setSingleSessionId(quoteSources[0].sessionId);
      setSelectedSessionIds(quoteSources.slice(0, 2).map((s) => s.sessionId));
      setMode(quoteSources.length === 1 ? "single" : "single");
    } else {
      setSingleSessionId("");
      setSelectedSessionIds([]);
    }
  }, [isOpen, quoteSources]);

  const toggleSelected = (sid: string) => {
    setSelectedSessionIds((prev) =>
      prev.includes(sid) ? prev.filter((x) => x !== sid) : [...prev, sid]
    );
  };

  const handleRunPreview = async () => {
    if (!tenureId) return;
    setError(null);
    const session_ids =
      mode === "single"
        ? (singleSessionId ? [singleSessionId] : [])
        : mode === "selected"
          ? selectedSessionIds
          : quoteSources.map((q) => q.sessionId);

    if (mode === "single" && session_ids.length !== 1) {
      setError("Please select 1 quotation to extract from.");
      return;
    }
    if (mode === "selected" && session_ids.length < 2) {
      setError("Please select at least 2 quotations/refs to compare.");
      return;
    }

    try {
      setLoadingPreview(true);
      const res = await api<PreviewResponse>(`/comparison/${tenureId}/ledger-reextract/preview`, {
        method: "POST",
        body: JSON.stringify({ mode, session_ids }),
      });
      if (mode === "single" && !res.needs_confirmation) {
        // Single mode applies directly after extracting
        const directFields: Record<string, string> = {};
        for (const fk of res.fields) {
          directFields[fk] = res.proposed?.[fk]?.value ?? "";
        }
        const applied = await api<any>(`/comparison/${tenureId}/ledger-reextract/apply`, {
          method: "POST",
          body: JSON.stringify({
            mode,
            source_session_ids: session_ids,
            fields: directFields,
            top_source: res.top_source,
          }),
        });
        onApplied(applied, res.top_source?.label);
        onClose();
        return;
      }

      const initialEdits: Record<string, string> = {};
      for (const fk of res.fields) {
        initialEdits[fk] = res.proposed?.[fk]?.value ?? "";
      }
      setEditedValues(initialEdits);
      setPreview(res);
    } catch (err: any) {
      setError(err?.message || "Failed to analyze quotations.");
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleConfirmApply = async () => {
    if (!preview) return;
    setError(null);
    try {
      setApplying(true);
      const sourceIds = preview.candidates.map((c) => c.session_id);
      const applied = await api<any>(`/comparison/${tenureId}/ledger-reextract/apply`, {
        method: "POST",
        body: JSON.stringify({
          mode: preview.mode,
          source_session_ids: sourceIds,
          fields: editedValues,
          top_source: preview.top_source,
        }),
      });
      onApplied(applied, preview.top_source?.label);
      onClose();
    } catch (err: any) {
      setError(err?.message || "Failed to update Customer & Vehicle Ledger.");
    } finally {
      setApplying(false);
    }
  };

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title="Re-extract Customer & Vehicle Ledger"
      description="Choose how to extract or verify customer and vehicle specifications from your uploaded PDFs."
      maxWidth={preview ? "5xl" : "xl"}
    >
      {error && (
        <div className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
          <WarningCircle size={15} weight="bold" className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {!preview ? (
        <div className="space-y-4">
          {quoteSources.length === 0 ? (
            <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-4 text-xs text-neutral-600">
              No PDF quotations or Ref cases are attached to this ledger yet.
            </div>
          ) : (
            <>
              {/* 3 Mode Selector Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <button
                  type="button"
                  onClick={() => setMode("single")}
                  className={`text-left rounded-xl border p-3 transition-all cursor-pointer ${
                    mode === "single"
                      ? "border-[#1b1717] bg-[#f5f5f7] ring-1 ring-[#1b1717]"
                      : "border-[#e5e5ea] bg-white hover:border-neutral-400"
                  }`}
                >
                  <div className="text-xs font-bold text-[#1b1717]">1. Single Quotation</div>
                  <div className="text-[11px] text-[#6e6e73] mt-1">
                    Extract customer &amp; vehicle specs directly from 1 selected PDF.
                  </div>
                </button>

                <button
                  type="button"
                  disabled={quoteSources.length < 2}
                  onClick={() => setMode("selected")}
                  className={`text-left rounded-xl border p-3 transition-all cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                    mode === "selected"
                      ? "border-[#1b1717] bg-[#f5f5f7] ring-1 ring-[#1b1717]"
                      : "border-[#e5e5ea] bg-white hover:border-neutral-400"
                  }`}
                >
                  <div className="text-xs font-bold text-[#1b1717]">2. Compare Selected PDFs</div>
                  <div className="text-[11px] text-[#6e6e73] mt-1">
                    Pick 2+ quotations/refs — AI compares side-by-side before confirming.
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => setMode("all")}
                  className={`text-left rounded-xl border p-3 transition-all cursor-pointer ${
                    mode === "all"
                      ? "border-[#1b1717] bg-[#f5f5f7] ring-1 ring-[#1b1717]"
                      : "border-[#e5e5ea] bg-white hover:border-neutral-400"
                  }`}
                >
                  <div className="text-xs font-bold text-[#1b1717]">3. All Quotations Equally</div>
                  <div className="text-[11px] text-[#6e6e73] mt-1">
                    Compare all uploaded quotations &amp; refs side-by-side and pick the best values.
                  </div>
                </button>
              </div>

              {/* PDF Picker */}
              <div className="rounded-xl border border-[#e5e5ea] bg-white p-3 space-y-2 max-h-60 overflow-y-auto">
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73]">
                  {mode === "single"
                    ? "Select 1 Source PDF"
                    : mode === "selected"
                      ? "Select Quotations / Refs to Compare"
                      : "Included Quotations & Refs"}
                </div>
                {quoteSources.map((src) => {
                  const checked =
                    mode === "single"
                      ? singleSessionId === src.sessionId
                      : mode === "all"
                        ? true
                        : selectedSessionIds.includes(src.sessionId);
                  return (
                    <label
                      key={src.sessionId}
                      className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs transition-colors ${
                        mode === "all" ? "cursor-default bg-neutral-50 border-neutral-200" : "cursor-pointer hover:bg-neutral-50 border-neutral-200"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <input
                          type={mode === "single" ? "radio" : "checkbox"}
                          name="ledger-reextract-source"
                          checked={checked}
                          disabled={mode === "all"}
                          onChange={() => {
                            if (mode === "single") {
                              setSingleSessionId(src.sessionId);
                            } else if (mode === "selected") {
                              toggleSelected(src.sessionId);
                            }
                          }}
                        />
                        <span className="font-bold text-[#1b1717] truncate">{src.companyName}</span>
                        {src.isRef && (
                          <span className="rounded bg-amber-100 text-amber-900 border border-amber-300 px-1.5 py-0.5 text-[9px] font-bold uppercase shrink-0">
                            REF
                          </span>
                        )}
                        {src.filename && (
                          <span className="text-[11px] text-[#6e6e73] font-mono truncate">
                            ({src.filename})
                          </span>
                        )}
                      </div>
                      {src.uploadedFileId && (
                        <a
                          href={fileUrl(`/uploaded-files/${src.uploadedFileId}/content`)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-[11px] font-semibold text-[#1b1717] hover:underline inline-flex items-center gap-1 shrink-0"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <FilePdf size={12} weight="bold" />
                          PDF
                        </a>
                      )}
                    </label>
                  );
                })}
              </div>
            </>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              loading={loadingPreview}
              disabled={quoteSources.length === 0}
              onClick={handleRunPreview}
            >
              <ArrowsClockwise size={14} weight="bold" />
              {mode === "single" ? "Extract & Apply Now" : "Compare Side-by-Side"}
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {preview.top_source && (
            <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-950">
              <div className="flex items-center gap-1.5 min-w-0">
                <CheckCircle size={15} weight="fill" className="text-emerald-700 shrink-0" />
                <span className="truncate">
                  Top Recommended Source:{" "}
                  <strong>{preview.top_source.label}</strong>
                  {preview.top_source.filename ? ` (${preview.top_source.filename})` : ""}
                </span>
              </div>
              <span className="text-[10px] font-semibold text-emerald-800 shrink-0">
                Click any cell below to choose or edit
              </span>
            </div>
          )}

          <div className="overflow-x-auto max-h-[55vh] rounded-xl border border-[#e5e5ea]">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-[#f5f5f7] sticky top-0 z-10 border-b border-[#e5e5ea]">
                <tr>
                  <th className="p-2.5 font-bold text-[#1b1717] whitespace-nowrap">Field</th>
                  <th className="p-2.5 font-bold text-[#6e6e73] whitespace-nowrap">Current Ledger</th>
                  {preview.candidates.map((c) => (
                    <th key={c.session_id} className="p-2.5 font-bold text-[#1b1717] min-w-[140px]">
                      <div className="flex items-center gap-1">
                        <span className="truncate">{c.company_name}</span>
                        {c.is_ref && (
                          <span className="rounded bg-amber-100 text-amber-900 border border-amber-300 px-1 py-0.2 text-[9px] font-bold">
                            REF
                          </span>
                        )}
                      </div>
                      {c.filename && (
                        <div className="text-[10px] font-normal font-mono text-[#6e6e73] truncate max-w-[160px]">
                          {c.filename}
                        </div>
                      )}
                    </th>
                  ))}
                  <th className="p-2.5 font-bold text-[#1b1717] min-w-[200px] bg-emerald-50/60">
                    Recommended (Editable)
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e5ea] bg-white">
                {preview.fields.map((fk) => {
                  const prop = preview.proposed[fk];
                  const curVal = preview.current_values[fk] || "";
                  const finalVal = editedValues[fk] ?? "";
                  return (
                    <tr key={fk} className={prop?.changed ? "bg-amber-50/20" : undefined}>
                      <td className="p-2.5 font-semibold text-[#1b1717] whitespace-nowrap">
                        {FIELD_LABELS[fk] || fk}
                      </td>
                      <td className="p-2.5 font-mono text-[#6e6e73] break-words max-w-[160px]">
                        {curVal || <span className="text-neutral-300 italic">Blank</span>}
                      </td>
                      {preview.candidates.map((c) => {
                        const cellVal = c.values[fk] || "";
                        const isPicked = Boolean(cellVal) && cellVal === finalVal;
                        return (
                          <td key={c.session_id} className="p-2">
                            {cellVal ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setEditedValues((prev) => ({ ...prev, [fk]: cellVal }))
                                }
                                className={`w-full text-left rounded-md px-2 py-1 font-mono text-[11px] border transition-colors cursor-pointer ${
                                  isPicked
                                    ? "bg-emerald-50 border-emerald-400 text-emerald-950 font-bold"
                                    : "bg-white border-neutral-200 text-[#1b1717] hover:bg-neutral-50"
                                }`}
                                title="Click to use this value"
                              >
                                {cellVal}
                              </button>
                            ) : (
                              <span className="text-neutral-300 italic text-[11px] px-2">—</span>
                            )}
                          </td>
                        );
                      })}
                      <td className="p-2 bg-emerald-50/25">
                        <input
                          type="text"
                          value={finalVal}
                          onChange={(e) =>
                            setEditedValues((prev) => ({ ...prev, [fk]: e.target.value }))
                          }
                          placeholder="Leave blank or type value"
                          className="w-full rounded-md border border-[#d2d2d7] bg-white px-2 py-1 font-mono text-[11px] text-[#1b1717] focus:outline-none focus:border-[#1b1717]"
                        />
                        {prop?.reason && (
                          <div className="text-[10px] text-[#6e6e73] mt-0.5 truncate" title={prop.reason}>
                            {prop.source_label ? `${prop.source_label}: ` : ""}
                            {prop.reason}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between gap-2 pt-2">
            <Button type="button" variant="secondary" size="sm" onClick={() => setPreview(null)}>
              Back to Modes
            </Button>
            <div className="flex items-center gap-2">
              <Button type="button" variant="secondary" size="sm" onClick={onClose}>
                Cancel
              </Button>
              <Button type="button" variant="primary" size="sm" loading={applying} onClick={handleConfirmApply}>
                <Check size={14} weight="bold" />
                Confirm &amp; Apply to Ledger
              </Button>
            </div>
          </div>
        </div>
      )}
    </Dialog>
  );
}
