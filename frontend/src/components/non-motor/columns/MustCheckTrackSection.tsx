"use client";

import type {
  NonMotorExtractedPayload,
  NonMotorIssueSortMode,
  NonMotorMustCheckRow,
  NonMotorPerilDiffRow,
  NonMotorSlotKey,
} from "../types";
import { AlignedSectionHeader, AlignedTrackRow } from "./AlignedTrackRow";
import { getOrderedMustCheckKeys, toTrackMustCheckKey } from "./aligned-tracks";

type MustCheckSpec = {
  key: string;
  label: string;
  value: string | null | undefined;
  baselineValue?: string | null | undefined;
  mono?: boolean;
  wordDiff?: boolean;
  critical?: boolean;
  deltaBadge?: string | null;
  isLast?: boolean;
};

function formatPeriod(from?: string | null, to?: string | null): string | null {
  return from || to ? `${from || "?"} → ${to || "?"}` : null;
}

function formatPiam(code?: string | null, tariff?: string | null): string | null {
  if (code && tariff) return `${code} (${tariff})`;
  return code || tariff || null;
}

function buildMustCheckRowSpecs({
  slot,
  baselineSlot,
  payload,
  baselinePayload,
  mcMap,
  chargeablePerils,
  issueSortMode,
  mismatchedKeys,
}: {
  slot: NonMotorSlotKey;
  baselineSlot: NonMotorSlotKey;
  payload: NonMotorExtractedPayload | null;
  baselinePayload: NonMotorExtractedPayload | null;
  mcMap: Record<string, NonMotorMustCheckRow>;
  chargeablePerils: NonMotorPerilDiffRow[];
  issueSortMode: NonMotorIssueSortMode;
  mismatchedKeys?: Set<string>;
}): MustCheckSpec[] {
  const s = payload?.policy_summary || {};
  const bs = baselinePayload?.policy_summary || {};
  const p = payload?.premium_breakdown || {};
  const bp = baselinePayload?.premium_breakdown || {};
  const covCount = Array.isArray(payload?.coverage_items) ? payload.coverage_items.length : 0;
  const baseCovCount = Array.isArray(baselinePayload?.coverage_items) ? baselinePayload.coverage_items.length : 0;

  const byKey: Record<string, MustCheckSpec> = {
    policy_period: {
      key: "policy_period", label: "Policy Period", mono: true,
      value: mcMap.policy_period?.values?.[slot] || formatPeriod(s.period_from, s.period_to),
      baselineValue: mcMap.policy_period?.values?.[baselineSlot] || formatPeriod(bs.period_from, bs.period_to),
      deltaBadge: mcMap.policy_period?.delta_text,
      critical: mcMap.policy_period?.status === "mismatch" || mcMap.policy_period?.status === "critical",
    },
    location_no: { key: "location_no", label: "Location No.", value: s.location_no, baselineValue: bs.location_no, mono: true, critical: true },
    risk_location: { key: "risk_location", label: "Situation of Risk", value: s.risk_location, baselineValue: bs.risk_location, wordDiff: true, critical: true },
    occupied_as: { key: "occupied_as", label: "Occupied As", value: s.occupied_as, baselineValue: bs.occupied_as, wordDiff: true, critical: true },
    piam_code: { key: "piam_code", label: "PIAM Code", value: formatPiam(s.piam_code, s.tariff_group), baselineValue: formatPiam(bs.piam_code, bs.tariff_group), mono: true, critical: true },
    sum_insured_totals: { key: "sum_insured_totals", label: "Total Sum Insured", value: s.total_sum_insured, baselineValue: bs.total_sum_insured, mono: true, critical: true, deltaBadge: mcMap.sum_insured_totals?.delta_text },
    gross_premium: { key: "gross_premium", label: "Gross Premium", value: p.gross_premium, baselineValue: bp.gross_premium, mono: true, deltaBadge: mcMap.gross_premium?.delta_text },
    total_due: { key: "total_due", label: "Total Due", value: p.total_payable || s.total_payable, baselineValue: bp.total_payable || bs.total_payable, mono: true, deltaBadge: mcMap.total_due?.delta_text },
    property_items: {
      key: "property_items", label: "Property Items", mono: true,
      value: covCount > 0 ? `${covCount} item(s)` : null,
      baselineValue: baseCovCount > 0 ? `${baseCovCount} item(s)` : null,
      deltaBadge: mcMap.property_insured_items?.delta_text,
      critical: mcMap.property_insured_items?.status === "mismatch",
    },
    chargeable_perils: {
      key: "chargeable_perils", label: "Chargeable Perils", mono: true,
      value: mcMap.chargeable_perils?.values?.[slot] || `${chargeablePerils.filter((x) => x.values[slot]).length} chargeable`,
      baselineValue: mcMap.chargeable_perils?.values?.[baselineSlot],
      critical: mcMap.chargeable_perils?.status === "mismatch" || mcMap.chargeable_perils?.status === "critical",
      deltaBadge: mcMap.chargeable_perils?.delta_text,
    },
  };

  const orderedKeys = getOrderedMustCheckKeys(issueSortMode, mismatchedKeys);
  return orderedKeys.map((k, idx) => ({ ...byKey[k], isLast: idx === orderedKeys.length - 1 }));
}

export function MustCheckTrackSection({
  slot,
  baselineSlot = "existing_policy",
  payload,
  baselinePayload,
  mcMap,
  chargeablePerils,
  open,
  isPartial,
  issueSortMode = "all_order",
  highlightedLabel,
  onHoverLabel,
  onToggleSection,
}: {
  slot: NonMotorSlotKey;
  baselineSlot?: NonMotorSlotKey;
  payload: NonMotorExtractedPayload | null;
  baselinePayload: NonMotorExtractedPayload | null;
  mcMap: Record<string, NonMotorMustCheckRow>;
  chargeablePerils: NonMotorPerilDiffRow[];
  open: boolean;
  isPartial: boolean;
  issueSortMode?: NonMotorIssueSortMode;
  highlightedLabel?: string | null;
  onHoverLabel?: (label: string | null) => void;
  onToggleSection: (key: string) => void;
}) {
  const mismatchedKeys = new Set(
    Object.values(mcMap)
      .filter((r) => r.status === "mismatch" || r.status === "changed" || r.status === "critical")
      .map((r) => toTrackMustCheckKey(r.key)),
  );
  const rows = buildMustCheckRowSpecs({
    slot,
    baselineSlot,
    payload,
    baselinePayload,
    mcMap,
    chargeablePerils,
    issueSortMode,
    mismatchedKeys,
  });

  return (
    <>
      <div className="px-3 pt-2.5 bg-[var(--rl-bg)]/35">
        <AlignedSectionHeader
          sectionKey="must_check"
          title="Must-Check Key Points"
          badgeText={issueSortMode === "issues_only" ? `${rows.length} Flagged` : mismatchedKeys.size > 0 ? `${mismatchedKeys.size} Issue${mismatchedKeys.size === 1 ? "" : "s"} Top` : "10 Checks"}
          open={open}
          onToggle={onToggleSection}
        />
      </div>
      {open &&
        rows.map((row) => (
          <div key={row.key} className="px-3 bg-[var(--rl-bg)]/35">
            <AlignedTrackRow
              slot={slot}
              baselineSlot={baselineSlot}
              label={row.label}
              value={row.value}
              baselineValue={row.baselineValue}
              mono={row.mono}
              wordDiff={row.wordDiff}
              critical={row.critical}
              deltaBadge={row.deltaBadge}
              isLast={row.isLast}
              highlightedLabel={highlightedLabel}
              onHoverLabel={onHoverLabel}
              pending={isPartial}
            />
          </div>
        ))}
    </>
  );
}
