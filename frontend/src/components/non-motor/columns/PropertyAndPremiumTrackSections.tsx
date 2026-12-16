"use client";

import type {
  NonMotorDocumentDetail,
  NonMotorExtractedPayload,
  NonMotorPropertyItemDiff,
  NonMotorSlotKey,
} from "../types";
import { PagePill } from "../workspace/progress-primitives";
import { AlignedSectionHeader, AlignedTrackRow } from "./AlignedTrackRow";
import { PropertyItemsTrackCard } from "./PropertyItemsTrackCard";

type RowSpec = {
  key: string;
  label: string;
  value: string | null | undefined;
  baselineValue?: string | null | undefined;
  mono?: boolean;
  wordDiff?: boolean;
  critical?: boolean;
  isLast?: boolean;
};

function buildSummaryRowSpecs(payload: NonMotorExtractedPayload | null, baselinePayload: NonMotorExtractedPayload | null): RowSpec[] {
  const s = payload?.policy_summary || {};
  const b = baselinePayload?.policy_summary || {};
  return [
    { key: "insurer", label: "Insurer", value: s.insurer, baselineValue: b.insurer },
    { key: "policy_or_quote_no", label: "Policy / Quote No.", value: s.policy_or_quote_no, mono: true },
    { key: "date_of_issue", label: "Date of Issue", value: s.date_of_issue, mono: true },
    { key: "insured_name", label: "Insured Name", value: s.insured_name, baselineValue: b.insured_name },
    { key: "interested_parties", label: "Interested Parties", value: s.interested_parties, baselineValue: b.interested_parties, critical: true },
    { key: "policy_class", label: "Policy Class", value: s.policy_class, baselineValue: b.policy_class },
    { key: "scope_of_cover", label: "Scope of Cover", value: s.scope_of_cover, baselineValue: b.scope_of_cover, wordDiff: true },
    { key: "construction_class", label: "Construction Class", value: s.construction_class, baselineValue: b.construction_class, mono: true },
    { key: "basic_rate", label: "Basic Rate", value: s.basic_rate, baselineValue: b.basic_rate, mono: true },
    {
      key: "account_product_inv", label: "Account / Product / Inv.", mono: true, isLast: true,
      value: [s.account_code, s.product_code, s.invoice_no].filter(Boolean).join(" · ") || null,
    },
  ];
}

function buildPremiumRowSpecs(payload: NonMotorExtractedPayload | null, baselinePayload: NonMotorExtractedPayload | null): RowSpec[] {
  const p = payload?.premium_breakdown || {};
  const b = baselinePayload?.premium_breakdown || {};
  return [
    { key: "basic_premium", label: "Basic Premium", value: p.basic_premium, baselineValue: b.basic_premium, mono: true },
    { key: "extensions_total", label: "Extensions Total", value: p.extensions_total, baselineValue: b.extensions_total, mono: true },
    { key: "discount_or_loading", label: "Discount / Loading", value: p.discount_or_loading, baselineValue: b.discount_or_loading, mono: true },
    { key: "gross_premium", label: "Gross Premium", value: p.gross_premium, baselineValue: b.gross_premium, mono: true },
    { key: "service_tax", label: p.service_tax_pct ? `Service Tax (${p.service_tax_pct})` : "Service Tax", value: p.service_tax_amount, baselineValue: b.service_tax_amount, mono: true },
    { key: "stamp_duty", label: "Stamp Duty", value: p.stamp_duty, baselineValue: b.stamp_duty, mono: true },
    { key: "adjustment_amount", label: "Adjustment Amount", value: p.adjustment_amount, baselineValue: b.adjustment_amount, mono: true },
  ];
}

function TotalDueTrackRow({
  slot, payload, document, onInspectPage,
}: {
  slot: NonMotorSlotKey;
  payload: NonMotorExtractedPayload | null;
  document: NonMotorDocumentDetail | null;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
}) {
  const premium = payload?.premium_breakdown || {};
  const summary = payload?.policy_summary || {};
  return (
    <div className="px-3 bg-[var(--rl-bg)]/35">
      <div className="border-x border-b border-[var(--rl-border)] rounded-b-[var(--rl-radius-sm)] mb-2 bg-[var(--rl-surface)] px-3 py-2 space-y-1.5">
        <div className="flex items-baseline justify-between gap-2 text-[12px]">
          <span className="font-bold text-[var(--rl-text-strong)]">Total Due</span>
          <span className="font-mono font-bold text-[var(--rl-text-strong)]">{premium.total_payable || summary.total_payable || "—"}</span>
        </div>
        {premium.math_check_note && (
          <div
            className={`flex items-center gap-1.5 rounded px-2 py-1 text-[10px] font-medium ${
              document?.extraction_meta?.math_verified ? "bg-[var(--rl-success-light)] text-[var(--rl-success)]" : "bg-[var(--rl-warning-light)] text-[var(--rl-warning)]"
            }`}
          >
            <span className="truncate">{premium.math_check_note}</span>
            {premium.page_number ? (
              <span className="ml-auto">
                <PagePill page={premium.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
              </span>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}

export function PropertyAndPremiumTrackSections({
  slot, baselineSlot = "existing_policy", document, payload, baselinePayload, propertyItemDiffs,
  summaryOpen, coverageOpen, premiumOpen, isPartial, highlightedLabel, onHoverLabel, onToggleSection, onInspectPage,
}: {
  slot: NonMotorSlotKey;
  baselineSlot?: NonMotorSlotKey;
  document: NonMotorDocumentDetail | null;
  payload: NonMotorExtractedPayload | null;
  baselinePayload: NonMotorExtractedPayload | null;
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  summaryOpen: boolean;
  coverageOpen: boolean;
  premiumOpen: boolean;
  isPartial: boolean;
  highlightedLabel?: string | null;
  onHoverLabel?: (label: string | null) => void;
  onToggleSection: (k: string) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
}) {
  const summaryRows = buildSummaryRowSpecs(payload, baselinePayload);
  const premiumRows = buildPremiumRowSpecs(payload, baselinePayload);
  const coverageItems = Array.isArray(payload?.coverage_items) ? payload.coverage_items : [];

  return (
    <>
      <div className="px-3 bg-[var(--rl-bg)]/35">
        <AlignedSectionHeader sectionKey="summary" title="Policy Summary & Schedule" open={summaryOpen} onToggle={onToggleSection} />
      </div>
      {summaryOpen &&
        summaryRows.map((row) => (
          <div key={row.key} className="px-3 bg-[var(--rl-bg)]/35">
            <AlignedTrackRow slot={slot} baselineSlot={baselineSlot} label={row.label} value={row.value} baselineValue={row.baselineValue} mono={row.mono} wordDiff={row.wordDiff} critical={row.critical} isLast={row.isLast} highlightedLabel={highlightedLabel} onHoverLabel={onHoverLabel} pending={isPartial} />
          </div>
        ))}
      <PropertyItemsTrackCard slot={slot} open={coverageOpen} coverageItems={coverageItems} propertyItemDiffs={propertyItemDiffs} onToggleSection={onToggleSection} onInspectPage={onInspectPage} />
      <div className="px-3 bg-[var(--rl-bg)]/35">
        <AlignedSectionHeader sectionKey="premium" title="Premium & Tax" open={premiumOpen} onToggle={onToggleSection} />
      </div>
      {premiumOpen && (
        <>
          {premiumRows.map((row) => (
            <div key={row.key} className="px-3 bg-[var(--rl-bg)]/35">
              <AlignedTrackRow slot={slot} baselineSlot={baselineSlot} label={row.label} value={row.value} baselineValue={row.baselineValue} mono={row.mono} highlightedLabel={highlightedLabel} onHoverLabel={onHoverLabel} pending={isPartial} />
            </div>
          ))}
          <TotalDueTrackRow slot={slot} payload={payload} document={document} onInspectPage={onInspectPage} />
        </>
      )}
    </>
  );
}
