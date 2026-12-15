import type { NonMotorExtractedPayload, NonMotorSlotKey } from "../types";

export const ALL_COLLAPSIBLE_SECTIONS = [
  "must_check",
  "summary",
  "coverage",
  "premium",
  "chargeable_perils",
  "clauses",
  "excesses",
  "audit",
] as const;

const MUST_CHECK_TRACK_IDS = [
  "must_check:period",
  "must_check:location_no",
  "must_check:risk_location",
  "must_check:occupied_as",
  "must_check:piam_code",
  "must_check:total_sum_insured",
  "must_check:gross_premium",
  "must_check:total_payable",
  "must_check:property_items",
  "must_check:chargeable_perils",
] as const;

const SUMMARY_TRACK_IDS = [
  "summary:insurer",
  "summary:policy_or_quote_no",
  "summary:date_of_issue",
  "summary:insured_name",
  "summary:interested_parties",
  "summary:policy_class",
  "summary:scope_of_cover",
  "summary:construction_class",
  "summary:basic_rate",
  "summary:account_product_inv",
] as const;

const PREMIUM_TRACK_IDS = [
  "premium:basic_premium",
  "premium:extensions_total",
  "premium:discount_or_loading",
  "premium:gross_premium",
  "premium:service_tax",
  "premium:stamp_duty",
  "premium:adjustment_amount",
  "premium:total_due",
] as const;

/**
 * Deterministic ordered CSS Grid subgrid track specs across all visible columns.
 * Track count depends solely on `sectionCollapsed`, never on slot payload values.
 */
export function getAlignedTrackSpecs(sectionCollapsed: Record<string, boolean>): string[] {
  const tracks: string[] = ["header", "must_check:header"];
  if (!sectionCollapsed.must_check) {
    tracks.push(...MUST_CHECK_TRACK_IDS);
  }
  tracks.push("summary:header");
  if (!sectionCollapsed.summary) {
    tracks.push(...SUMMARY_TRACK_IDS);
  }
  tracks.push("coverage:card", "premium:header");
  if (!sectionCollapsed.premium) {
    tracks.push(...PREMIUM_TRACK_IDS);
  }
  tracks.push("chargeable_perils:card", "clauses:card", "excesses:card", "audit:card");
  return tracks;
}

export function countAlignedTracks(sectionCollapsed: Record<string, boolean>): number {
  return getAlignedTrackSpecs(sectionCollapsed).length;
}

export function normalizeWhitespace(val: string | null | undefined): string {
  return String(val || "").replace(/\s+/g, " ").trim();
}

export function normCompareText(val: string | null | undefined): string {
  return normalizeWhitespace(val).toLowerCase();
}

export function isDifferentFromBaseline(
  slot: NonMotorSlotKey,
  currentVal: string | null | undefined,
  baselineVal: string | null | undefined,
): boolean {
  if (slot === "existing_policy") return false;
  const a = normCompareText(baselineVal);
  const b = normCompareText(currentVal);
  if (!a && !b) return false;
  return a !== b;
}

export function extractDisplayPayload(
  doc: {
    extraction_status: string;
    extracted_payload: NonMotorExtractedPayload;
    extraction_meta?: { progress?: { partial_payload?: NonMotorExtractedPayload } };
  } | null,
): { payload: NonMotorExtractedPayload | null; isPartial: boolean } {
  if (!doc) return { payload: null, isPartial: false };
  if (doc.extraction_status === "ready") {
    return { payload: doc.extracted_payload || {}, isPartial: false };
  }
  if (doc.extraction_status === "extracting" && doc.extraction_meta?.progress?.partial_payload) {
    return { payload: doc.extraction_meta.progress.partial_payload, isPartial: true };
  }
  return { payload: null, isPartial: false };
}
