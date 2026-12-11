"use client";

import { useMemo, useState } from "react";
import { CheckCircle, MagnifyingGlass } from "@phosphor-icons/react";
import { Input } from "@/components/ui/input";
import { PagePill, SectionAccordion } from "./NonMotorProgressBanner";
import type {
  NonMotorClauseItem,
  NonMotorDocumentDetail,
  NonMotorSlotKey,
} from "./types";

type DocumentSlotSectionsProps = {
  slot: NonMotorSlotKey;
  document: NonMotorDocumentDetail;
  highlightedLabel?: string | null;
  sectionCollapsed?: Record<string, boolean>;
  onToggleSection?: (key: string) => void;
  onHoverLabel?: (label: string | null) => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
};

export function DocumentSlotSections({
  slot,
  document,
  highlightedLabel,
  sectionCollapsed,
  onToggleSection,
  onHoverLabel,
  onInspectPage,
}: DocumentSlotSectionsProps) {
  const [clauseQuery, setClauseQuery] = useState("");
  const [clauseFilter, setClauseFilter] = useState<string>("all");

  const payload = document.extracted_payload;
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
  const skippedPages = Array.isArray(document.extraction_meta?.skipped_boilerplate_pages)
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
    <div className="space-y-2">
      <SectionAccordion
        sectionKey="summary"
        title="Policy Summary"
        defaultOpen={true}
        collapsedMap={sectionCollapsed}
        onToggleSection={onToggleSection}
      >
        <dl className="grid grid-cols-1 gap-1.5">
          {summaryRows.map((r) => (
            <div key={r.label} className="flex items-baseline justify-between gap-2 text-[11.5px]">
              <dt className="text-[var(--rl-text-muted)] shrink-0">{r.label}</dt>
              <dd className={`text-right text-[var(--rl-text-strong)] break-words ${r.mono ? "font-mono font-semibold" : "font-medium"}`}>
                {r.value || "—"}
              </dd>
            </div>
          ))}
        </dl>
        {Array.isArray(summary.source_pages) && summary.source_pages.length > 0 && (
          <div className="mt-2 pt-2 border-t border-[var(--rl-border)] flex flex-wrap items-center gap-1">
            <span className="text-[10.5px] text-[var(--rl-text-muted)] mr-1">Pages:</span>
            {summary.source_pages.slice(0, 8).map((p) => (
              <PagePill key={p} page={p} onClick={(pg) => onInspectPage(slot, pg)} />
            ))}
          </div>
        )}
      </SectionAccordion>

      {riskRows.some((r) => Boolean(r.value)) && (
        <SectionAccordion
          sectionKey="risk"
          title="Risk & Location"
          defaultOpen={true}
          collapsedMap={sectionCollapsed}
          onToggleSection={onToggleSection}
        >
          <dl className="grid grid-cols-1 gap-1.5">
            {riskRows
              .filter((r) => Boolean(r.value))
              .map((r) => {
                const isHl = highlightedLabel && highlightedLabel.toLowerCase() === r.label.toLowerCase();
                return (
                  <div
                    key={r.label}
                    onMouseEnter={() => onHoverLabel?.(r.label)}
                    onMouseLeave={() => onHoverLabel?.(null)}
                    className={`flex items-baseline justify-between gap-2 text-[11.5px] rounded px-1 py-0.5 ${
                      isHl ? "bg-amber-100/80 ring-1 ring-amber-400" : ""
                    }`}
                  >
                    <dt className="text-[var(--rl-text-muted)] shrink-0">{r.label}</dt>
                    <dd className={`text-right text-[var(--rl-text-strong)] break-words ${r.mono ? "font-mono font-semibold" : "font-medium"}`}>
                      {r.value}
                    </dd>
                  </div>
                );
              })}
          </dl>
        </SectionAccordion>
      )}

      <SectionAccordion
        sectionKey="premium"
        title="Premium & Tax"
        defaultOpen={true}
        collapsedMap={sectionCollapsed}
        onToggleSection={onToggleSection}
      >
        <dl className="grid grid-cols-1 gap-1.5">
          {premiumRows.map((r) => (
            <div key={r.label} className="flex items-baseline justify-between gap-2 text-[11.5px]">
              <dt className="text-[var(--rl-text-muted)]">{r.label}</dt>
              <dd className="font-mono text-[var(--rl-text-strong)]">{r.value || "—"}</dd>
            </div>
          ))}
          <div className="mt-1 pt-1.5 border-t border-[var(--rl-border)] flex items-baseline justify-between gap-2 text-[12px]">
            <dt className="font-bold text-[var(--rl-text-strong)]">Total Payable</dt>
            <dd className="font-mono font-bold text-[var(--rl-text-strong)]">
              {premium.total_payable || summary.total_payable || "—"}
            </dd>
          </div>
        </dl>
        {premium.math_check_note && (
          <div
            className={`mt-2 flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] px-2 py-1.5 text-[10.5px] font-medium ${
              document.extraction_meta?.math_verified
                ? "bg-[var(--rl-success-light)] text-[var(--rl-success)]"
                : "bg-[var(--rl-warning-light)] text-[var(--rl-warning)]"
            }`}
          >
            <CheckCircle size={12} weight="fill" className="shrink-0" />
            <span>{premium.math_check_note}</span>
            {premium.page_number ? (
              <span className="ml-auto">
                <PagePill page={premium.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
              </span>
            ) : null}
          </div>
        )}
      </SectionAccordion>

      {perilsCovered.length > 0 && (
        <SectionAccordion
          sectionKey="perils"
          title="Perils Covered"
          count={perilsCovered.length}
          defaultOpen={true}
          collapsedMap={sectionCollapsed}
          onToggleSection={onToggleSection}
        >
          <div className="space-y-1.5">
            {perilsCovered.map((peril, idx) => (
              <div
                key={`${peril.code || peril.title}-${idx}`}
                className="flex items-start justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="text-[11.5px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                    {peril.code && (
                      <span className="font-mono text-[10px] rounded bg-white border border-[var(--rl-border)] px-1 py-0.5 mr-1">
                        {peril.code}
                      </span>
                    )}
                    {peril.title}
                  </div>
                  {peril.excess_note && <div className="font-mono text-[10.5px] text-[var(--rl-red)]">{peril.excess_note}</div>}
                </div>
                <PagePill page={peril.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
              </div>
            ))}
          </div>
        </SectionAccordion>
      )}

      <SectionAccordion
        sectionKey="coverage"
        title="Coverage & Sums Insured"
        count={coverageItems.length}
        defaultOpen={true}
        collapsedMap={sectionCollapsed}
        onToggleSection={onToggleSection}
      >
        {coverageItems.length === 0 ? (
          <p className="text-[11.5px] text-[var(--rl-text-muted)]">No itemized coverage lines extracted.</p>
        ) : (
          <div className="space-y-1.5">
            {coverageItems.map((item, idx) => (
              <div key={`${item.title}-${idx}`} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2 space-y-1">
                <div className="flex items-start justify-between gap-2">
                  <div className="text-[12px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                    {item.item_no ? <span className="font-mono text-[10.5px] text-[var(--rl-text-muted)] mr-1">{item.item_no}</span> : null}
                    {item.title}
                  </div>
                  <PagePill page={item.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                </div>
                {item.description && <p className="text-[11px] text-[var(--rl-text-muted)] leading-snug">{item.description}</p>}
                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 font-mono text-[10.5px]">
                  {item.sum_insured && <span className="font-semibold text-[var(--rl-text-strong)]">SI: {item.sum_insured}</span>}
                  {item.premium && <span className="text-[var(--rl-text-muted)]">Prem: {item.premium}</span>}
                  {item.rate && <span className="text-[var(--rl-text-muted)]">Rate: {item.rate}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionAccordion>

      <SectionAccordion
        sectionKey="excesses"
        title="Excesses & Deductibles"
        count={excesses.length}
        defaultOpen={excesses.length > 0}
        collapsedMap={sectionCollapsed}
        onToggleSection={onToggleSection}
      >
        {excesses.length === 0 ? (
          <p className="text-[11.5px] text-[var(--rl-text-muted)]">No specific excesses extracted.</p>
        ) : (
          <div className="space-y-1.5">
            {excesses.map((exc, idx) => (
              <div key={`${exc.title}-${idx}`} className="flex items-start justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2">
                <div className="space-y-0.5">
                  <div className="text-[11.5px] font-semibold text-[var(--rl-text-strong)]">{exc.title}</div>
                  <div className="font-mono text-[11px] font-semibold text-[var(--rl-red)]">{exc.amount_or_formula}</div>
                  {exc.applies_to && <div className="text-[10.5px] text-[var(--rl-text-muted)]">{exc.applies_to}</div>}
                </div>
                <PagePill page={exc.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
              </div>
            ))}
          </div>
        )}
      </SectionAccordion>

      <SectionAccordion
        sectionKey="clauses"
        title="Clauses & Warranties"
        count={clauses.length}
        defaultOpen={true}
        collapsedMap={sectionCollapsed}
        onToggleSection={onToggleSection}
      >
        {clauses.length === 0 ? (
          <p className="text-[11.5px] text-[var(--rl-text-muted)]">No clauses or warranties extracted.</p>
        ) : (
          <div className="space-y-2">
            <div className="relative">
              <MagnifyingGlass size={13} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
              <Input
                value={clauseQuery}
                onChange={(e) => setClauseQuery(e.target.value)}
                placeholder="Filter clauses…"
                className="pl-7 h-7 text-[11.5px]"
              />
            </div>
            <div className="flex flex-wrap gap-1">
              {["all", "warranty", "extension", "endorsement", "clause", "exclusion", "subjectivity"].map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setClauseFilter(cat)}
                  className={`rounded-[4px] px-1.5 py-0.5 text-[10px] font-semibold capitalize cursor-pointer ${
                    clauseFilter === cat
                      ? "bg-[var(--rl-black)] text-white"
                      : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
            <div className="space-y-1.5 max-h-[300px] overflow-y-auto pr-0.5">
              {filteredClauses.map((cl, idx) => (
                <div key={`${cl.code || cl.title}-${idx}`} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/45 p-2 space-y-1">
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-[11.5px] font-semibold text-[var(--rl-text-strong)] leading-snug">
                      {cl.code && (
                        <span className="font-mono text-[10px] rounded bg-white border border-[var(--rl-border)] px-1 py-0.5 mr-1">
                          {cl.code}
                        </span>
                      )}
                      {cl.title}
                    </div>
                    <PagePill page={cl.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                  </div>
                  {cl.sub_limit_or_note && (
                    <div className="font-mono text-[10px] text-[var(--rl-text-strong)] bg-white/80 border border-[var(--rl-border)] rounded px-1.5 py-0.5 inline-block">
                      {cl.sub_limit_or_note}
                    </div>
                  )}
                  {cl.summary && <p className="text-[11px] text-[var(--rl-text-muted)] leading-snug">{cl.summary}</p>}
                </div>
              ))}
            </div>
          </div>
        )}
      </SectionAccordion>

      {highlights.length > 0 && (
        <SectionAccordion
          sectionKey="highlights"
          title="Key Highlights"
          count={highlights.length}
          defaultOpen={false}
          collapsedMap={sectionCollapsed}
          onToggleSection={onToggleSection}
        >
          <ul className="space-y-1 list-disc pl-4 text-[11.5px] text-[var(--rl-text-strong)]">
            {highlights.map((h, i) => (
              <li key={i}>{h}</li>
            ))}
          </ul>
        </SectionAccordion>
      )}

      {locations.length > 1 && (
        <SectionAccordion
          sectionKey="locations"
          title="Risk Locations"
          count={locations.length}
          defaultOpen={false}
          collapsedMap={sectionCollapsed}
          onToggleSection={onToggleSection}
        >
          <div className="space-y-1.5">
            {locations.map((loc, i) => (
              <div key={i} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2 text-[11px] space-y-0.5">
                <div className="flex items-center justify-between gap-2 font-semibold text-[var(--rl-text-strong)]">
                  <span>{loc.location_no ? `Loc ${loc.location_no}` : `Location ${i + 1}`}</span>
                  <PagePill page={loc.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                </div>
                <div>{loc.address_or_site}</div>
                {loc.occupancy_or_business && <div className="text-[var(--rl-text-muted)]">{loc.occupancy_or_business}</div>}
              </div>
            ))}
          </div>
        </SectionAccordion>
      )}

      {dynamicSections.map((sec) => (
        <SectionAccordion
          key={sec.section_title}
          sectionKey={`dyn:${sec.section_title}`}
          title={sec.section_title}
          count={sec.rows.length}
          defaultOpen={false}
          collapsedMap={sectionCollapsed}
          onToggleSection={onToggleSection}
        >
          <dl className="space-y-1.5">
            {sec.rows.map((r, i) => (
              <div key={`${r.label}-${i}`} className="flex items-baseline justify-between gap-2 text-[11px]">
                <dt className="text-[var(--rl-text-muted)]">{r.label}</dt>
                <dd className="text-right font-medium text-[var(--rl-text-strong)] flex items-center gap-1">
                  <span>{r.value}</span>
                  <PagePill page={r.page_number} onClick={(pg) => onInspectPage(slot, pg)} />
                </dd>
              </div>
            ))}
          </dl>
        </SectionAccordion>
      ))}

      {(notFoundItems.length > 0 || uncertainItems.length > 0 || skippedPages.length > 0) && (
        <SectionAccordion
          sectionKey="audit"
          title="Missing & Audit Log"
          count={notFoundItems.length + uncertainItems.length}
          defaultOpen={notFoundItems.length > 0}
          collapsedMap={sectionCollapsed}
          onToggleSection={onToggleSection}
        >
          <div className="space-y-1.5 text-[11px]">
            {notFoundItems.map((nf, i) => (
              <div key={`nf-${i}`} className="rounded border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 px-2 py-1.5">
                <div className="font-semibold text-[var(--rl-text-strong)]">Not Found: {nf.field_or_item}</div>
                <div className="text-[var(--rl-text-muted)]">{nf.reason}</div>
              </div>
            ))}
            {uncertainItems.map((u, i) => (
              <div key={`unc-${i}`} className="rounded border border-amber-300 bg-amber-50/70 px-2 py-1.5">
                <div className="font-semibold text-amber-900">Needs Check: {u.item}</div>
                <div className="text-amber-800">{u.note}</div>
              </div>
            ))}
            {skippedPages.length > 0 && (
              <div className="text-[10.5px] text-[var(--rl-text-muted)] pt-1">
                Skipped {skippedPages.length} boilerplate page(s):{" "}
                <span className="font-mono">{skippedPages.map((p) => `p.${p.page_number}`).join(", ")}</span>
              </div>
            )}
          </div>
        </SectionAccordion>
      )}
    </div>
  );
}
