"use client";

import { useState } from "react";
import { Sparkle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { NonMotorDocumentDetail, NonMotorExtractedPayload, NonMotorSlotKey } from "../types";
import { PagePill } from "../workspace/progress-primitives";
import { AlignedSectionHeader } from "./AlignedTrackRow";

export function ExcessesAndAuditTrackSections({
  slot, document, payload, excessesOpen, auditOpen, sampleMode, isExtracting,
  onToggleSection, onInspectPage, onTriggerExtract,
}: {
  slot: NonMotorSlotKey;
  document: NonMotorDocumentDetail | null;
  payload: NonMotorExtractedPayload | null;
  excessesOpen: boolean;
  auditOpen: boolean;
  sampleMode?: boolean;
  isExtracting?: boolean;
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onTriggerExtract?: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
}) {
  const [logsExpanded, setLogsExpanded] = useState(false);
  const excesses = Array.isArray(payload?.excesses_and_deductibles) ? payload.excesses_and_deductibles : [];
  const locations = Array.isArray(payload?.locations_and_risks) ? payload.locations_and_risks : [];
  const endorsements = Array.isArray(payload?.endorsements) ? payload.endorsements : [];
  const dynamicSections = Array.isArray(payload?.dynamic_sections) ? payload.dynamic_sections : [];
  const pageLogs = Array.isArray(document?.extraction_meta?.page_logs)
    ? document.extraction_meta.page_logs
    : Array.isArray(payload?.page_logs) ? payload.page_logs : [];
  const fleetCalls = Array.isArray(document?.extraction_meta?.fleet_calls) ? document.extraction_meta.fleet_calls : [];
  const legacySkipped = Array.isArray(document?.extraction_meta?.skipped_boilerplate_pages) ? document.extraction_meta.skipped_boilerplate_pages : [];
  const triageBypassed = Boolean(document?.extraction_meta?.triage_bypassed);
  const skippedCount = pageLogs.filter((p) => p.status === "skipped").length;
  const canSkipTriage = !sampleMode && Boolean(onTriggerExtract) && (skippedCount > 0 || legacySkipped.length > 0 || ((document?.page_count || 0) >= 13 && !triageBypassed));

  return (
    <>
      <div className="px-3 pb-2 bg-[#f4f5f7]/60 flex flex-col">
        <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white overflow-hidden">
          <AlignedSectionHeader sectionKey="excesses" title="Excesses & Deductibles" count={excesses.length} open={excessesOpen} onToggle={onToggleSection} />
          {excessesOpen && (
            <div className="p-2.5 space-y-1.5 flex-1">
              {excesses.length === 0 ? (
                <p className="text-[11.5px] text-[#64748b]">No standalone excesses printed.</p>
              ) : (
                excesses.map((exc, idx) => (
                  <div key={idx} className="flex items-start justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[#e2e4ea] bg-[#f8f9fb] p-2">
                    <div className="space-y-0.5">
                      <div className="text-[11px] font-semibold text-[#111318]">{exc.title}</div>
                      <div className="font-mono text-[10.5px] font-semibold text-[#ed1c24] tabular-nums">{exc.amount_or_formula}</div>
                    </div>
                    <PagePill page={exc.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      <div className="px-3 pb-3 bg-[#f4f5f7]/60 flex flex-col">
        <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white overflow-hidden">
          <AlignedSectionHeader
            sectionKey="audit"
            title="Endorsements, Class Details & Page Logs"
            count={endorsements.length + dynamicSections.length + pageLogs.length + legacySkipped.length}
            open={auditOpen}
            onToggle={onToggleSection}
          />
          {auditOpen && (
            <div className="p-2.5 space-y-2 text-[11px] flex-1">
              {endorsements.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-[#475569]">Endorsements ({endorsements.length})</div>
                  {endorsements.map((end, i) => (
                    <div key={i} className="rounded border border-[#d8dae0] bg-[#f8f9fb] p-2 space-y-0.5">
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="font-mono font-bold text-[#111318]">{end.endorsement_no || `Endorsement #${i + 1}`}</span>
                        <PagePill page={end.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                      </div>
                      <div className="text-[#475569]">{end.summary}</div>
                      {(end.effective_date || end.additional_or_refund_due) && (
                        <div className="font-mono text-[10px] text-[#64748b] tabular-nums">
                          {[end.effective_date, end.additional_or_refund_due].filter(Boolean).join(" · ")}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {dynamicSections.map((sec) => (
                <div key={sec.section_title} className="space-y-1 border-t border-[#e5e7eb] pt-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-[#475569]">{sec.section_title}</div>
                  {sec.rows.map((r, i) => (
                    <div key={i} className="flex items-baseline justify-between gap-2 text-[10.5px]">
                      <span className="text-[#64748b]">{r.label}</span>
                      <span className="font-medium text-[#111318] text-right tabular-nums">{r.value}</span>
                    </div>
                  ))}
                </div>
              ))}

              {locations.length > 1 && (
                <div className="space-y-1 border-t border-[#e5e7eb] pt-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-[#475569]">All Risk Locations ({locations.length})</div>
                  {locations.slice(0, 10).map((loc, i) => (
                    <div key={i} className="rounded border border-[#e2e4ea] bg-[#f8f9fb] p-1.5 text-[10.5px]">
                      <span className="font-mono font-bold text-[#111318]">{loc.location_no ? `Loc ${loc.location_no}: ` : ""}</span>
                      {loc.address_or_site}
                    </div>
                  ))}
                </div>
              )}

              {(pageLogs.length > 0 || fleetCalls.length > 0) && (
                <div className="rounded border border-[#d8dae0] bg-[#f8f9fb] p-2 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-[#111318]">
                      Per-Page AI Log ({pageLogs.filter((p) => p.status === "read").length} read · {skippedCount} skipped)
                    </span>
                    <button type="button" onClick={() => setLogsExpanded((v) => !v)} className="text-[10.5px] font-semibold text-[#111318] underline cursor-pointer">
                      {logsExpanded ? "Hide Pages" : "Inspect Pages"}
                    </button>
                  </div>
                  {fleetCalls.length > 0 && (
                    <div className="flex flex-wrap gap-1 font-mono text-[9.5px] text-[#475569] tabular-nums">
                      {fleetCalls.slice(0, 4).map((fc, idx) => (
                        <span key={idx} className="rounded border border-[#d8dae0] bg-white px-1.5 py-0.5">
                          {fc.model || "gemini"} · {fc.lane_id || "lane"} · {fc.total_tokens || 0}t · {fc.latency_ms || 0}ms
                        </span>
                      ))}
                    </div>
                  )}
                  {logsExpanded && (
                    <div className="space-y-1 max-h-48 overflow-y-auto pr-0.5">
                      {pageLogs.map((log) => (
                        <div key={log.page_number} className="flex items-start justify-between gap-1.5 rounded border border-[#e2e4ea] bg-white px-2 py-1 text-[10.5px]">
                          <div className="min-w-0">
                            <span className={`font-mono font-bold mr-1.5 ${log.status === "read" ? "text-[#111318]" : "text-[#64748b]"}`}>
                              {log.status === "read" ? "READ" : "SKIP"}
                            </span>
                            <span className="text-[#475569]">{log.detected_summary}</span>
                          </div>
                          <PagePill page={log.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {legacySkipped.length > 0 && (
                <div className="rounded border border-[#d8dae0] bg-[#f8f9fb] p-2 space-y-1">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-[#475569]">Skipped Boilerplate Pages ({legacySkipped.length})</div>
                  {legacySkipped.map((sp) => (
                    <div key={sp.page_number} className="flex items-center justify-between gap-2 text-[10.5px] text-[#475569]">
                      <span className="truncate">{sp.reason || sp.brief_label}</span>
                      <PagePill page={sp.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                    </div>
                  ))}
                </div>
              )}

              {canSkipTriage && onTriggerExtract && (
                <Button type="button" size="sm" variant="secondary" loading={Boolean(isExtracting)} icon={<Sparkle size={12} weight="bold" />} onClick={() => onTriggerExtract(slot, { skipTriage: true })}>
                  Re-Read All Pages (No Skip)
                </Button>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
