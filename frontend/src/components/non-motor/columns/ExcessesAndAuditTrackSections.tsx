"use client";

import type { NonMotorDocumentDetail, NonMotorExtractedPayload, NonMotorSlotKey } from "../types";
import { PagePill } from "../workspace/progress-primitives";
import { AlignedSectionHeader } from "./AlignedTrackRow";

export function ExcessesAndAuditTrackSections({
  slot,
  document,
  payload,
  excessesOpen,
  auditOpen,
  onToggleSection,
  onInspectPage,
}: {
  slot: NonMotorSlotKey;
  document: NonMotorDocumentDetail | null;
  payload: NonMotorExtractedPayload | null;
  excessesOpen: boolean;
  auditOpen: boolean;
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
}) {
  const excesses = Array.isArray(payload?.excesses_and_deductibles) ? payload.excesses_and_deductibles : [];
  const locations = Array.isArray(payload?.locations_and_risks) ? payload.locations_and_risks : [];
  const dynamicSections = Array.isArray(payload?.dynamic_sections) ? payload.dynamic_sections : [];
  const notFoundItems = Array.isArray(payload?.not_found_or_missing) ? payload.not_found_or_missing : [];
  const uncertainItems = Array.isArray(payload?.uncertain_or_low_clarity) ? payload.uncertain_or_low_clarity : [];
  const skippedPages = Array.isArray(document?.extraction_meta?.skipped_boilerplate_pages)
    ? document.extraction_meta.skipped_boilerplate_pages
    : [];

  return (
    <>
      <div className="px-3 pb-2 bg-[var(--rl-bg)]/35 flex flex-col">
        <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
          <AlignedSectionHeader sectionKey="excesses" title="Excesses & Deductibles" count={excesses.length} open={excessesOpen} onToggle={onToggleSection} />
          {excessesOpen && (
            <div className="p-2.5 space-y-1.5 flex-1">
              {excesses.length === 0 ? (
                <p className="text-[11.5px] text-[var(--rl-text-muted)]">No specific excesses extracted.</p>
              ) : (
                excesses.map((exc, idx) => (
                  <div key={idx} className="flex items-start justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 p-2">
                    <div className="space-y-0.5">
                      <div className="text-[11px] font-semibold text-[var(--rl-text-strong)]">{exc.title}</div>
                      <div className="font-mono text-[10.5px] font-semibold text-[var(--rl-red)]">{exc.amount_or_formula}</div>
                    </div>
                    <PagePill page={exc.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      <div className="px-3 pb-3 bg-[var(--rl-bg)]/35 flex flex-col">
        <div className="flex-1 flex flex-col rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] overflow-hidden">
          <AlignedSectionHeader
            sectionKey="audit"
            title="Locations, Extra & Audit Log"
            count={notFoundItems.length + uncertainItems.length + locations.length}
            open={auditOpen}
            onToggle={onToggleSection}
          />
          {auditOpen && (
            <div className="p-2.5 space-y-1.5 text-[11px] flex-1">
              {locations.length > 1 && (
                <div className="space-y-1">
                  <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">All Locations ({locations.length})</div>
                  {locations.map((loc, i) => (
                    <div key={i} className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 p-1.5">
                      <span className="font-semibold">{loc.location_no ? `Loc ${loc.location_no}: ` : ""}</span>
                      {loc.address_or_site}
                    </div>
                  ))}
                </div>
              )}
              {dynamicSections.map((sec) => (
                <div key={sec.section_title} className="space-y-1 pt-1">
                  <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">{sec.section_title}</div>
                  {sec.rows.map((r, i) => (
                    <div key={i} className="flex justify-between gap-2 text-[10.5px]">
                      <span className="text-[var(--rl-text-muted)]">{r.label}</span>
                      <span className="font-medium text-right">{r.value}</span>
                    </div>
                  ))}
                </div>
              ))}
              {notFoundItems.map((nf, i) => (
                <div key={`nf-${i}`} className="rounded border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 px-2 py-1">
                  <div className="font-semibold text-[var(--rl-text-strong)]">Not Found: {nf.field_or_item}</div>
                  <div className="text-[var(--rl-text-muted)]">{nf.reason}</div>
                </div>
              ))}
              {uncertainItems.map((u, i) => (
                <div key={`unc-${i}`} className="rounded border border-amber-300 bg-amber-50/70 px-2 py-1">
                  <div className="font-semibold text-amber-900">Needs Check: {u.item}</div>
                  <div className="text-amber-800">{u.note}</div>
                </div>
              ))}
              {skippedPages.length > 0 && (
                <div className="text-[10px] text-[var(--rl-text-muted)] pt-1">
                  Skipped {skippedPages.length} boilerplate page(s):{" "}
                  <span className="font-mono">{skippedPages.map((p) => `p.${p.page_number}`).join(", ")}</span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
