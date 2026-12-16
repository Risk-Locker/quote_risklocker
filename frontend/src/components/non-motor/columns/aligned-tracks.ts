import type { NonMotorExtractedPayload, NonMotorIssueSortMode, NonMotorSlotKey } from "../types";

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

export const MUST_CHECK_ORDERED_KEYS = [
  "policy_period",
  "location_no",
  "risk_location",
  "construction_class",
  "occupied_as",
  "piam_code",
  "sum_insured_totals",
  "gross_premium",
  "total_due",
  "property_items",
  "chargeable_perils",
] as const;

const BACKEND_TO_TRACK_KEY: Record<string, string> = {
  situation_of_risk: "risk_location",
  property_insured_items: "property_items",
};

const SUMMARY_TRACK_IDS = [
  "summary:insurer",
  "summary:policy_or_quote_no",
  "summary:insured_name",
  "summary:interested_parties",
  "summary:policy_class",
  "summary:scope_of_cover",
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

export function toTrackMustCheckKey(key: string): string {
  return BACKEND_TO_TRACK_KEY[key] || key;
}

export function getOrderedMustCheckKeys(
  issueSortMode: NonMotorIssueSortMode = "all_order",
  mismatchedKeys?: Set<string>,
): string[] {
  const keys = [...MUST_CHECK_ORDERED_KEYS];
  if (issueSortMode === "all_order" || !mismatchedKeys || mismatchedKeys.size === 0) {
    return issueSortMode === "issues_only" && mismatchedKeys?.size === 0 ? ["total_due"] : keys;
  }
  const normalizedSet = new Set(Array.from(mismatchedKeys, toTrackMustCheckKey));
  const flagged = keys.filter((k) => normalizedSet.has(k));
  if (issueSortMode === "issues_only") {
    return flagged.length > 0 ? flagged : ["total_due"];
  }
  const ok = keys.filter((k) => !normalizedSet.has(k));
  return [...flagged, ...ok];
}

/**
 * Deterministic ordered CSS Grid subgrid track specs across all visible columns.
 * Track count depends solely on `sectionCollapsed` + shared `issueSortMode`/`mismatchedKeys`.
 */
export function getAlignedTrackSpecs(
  sectionCollapsed: Record<string, boolean>,
  opts?: { issueSortMode?: NonMotorIssueSortMode; mismatchedKeys?: Set<string> },
): string[] {
  const tracks: string[] = ["header", "must_check:header"];
  if (!sectionCollapsed.must_check) {
    const orderedKeys = getOrderedMustCheckKeys(opts?.issueSortMode, opts?.mismatchedKeys);
    tracks.push(...orderedKeys.map((k) => `must_check:${k === "policy_period" ? "period" : k === "sum_insured_totals" ? "total_sum_insured" : k === "total_due" ? "total_payable" : k}`));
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

export function countAlignedTracks(
  sectionCollapsed: Record<string, boolean>,
  opts?: { issueSortMode?: NonMotorIssueSortMode; mismatchedKeys?: Set<string> },
): number {
  return getAlignedTrackSpecs(sectionCollapsed, opts).length;
}

export function normalizeWhitespace(val: string | null | undefined): string {
  return String(val || "").replace(/\s+/g, " ").trim();
}

export function normCompareText(val: string | null | undefined): string {
  const clean = normalizeWhitespace(val).toLowerCase();
  const numericOnly = clean.replace(/^(rm|myr)\s*/i, "").replace(/,/g, "");
  if (numericOnly && /^\d+(\.\d+)?$/.test(numericOnly)) {
    return Number(numericOnly).toFixed(2);
  }
  return clean.replace(/[^a-z0-9]+/g, " ").trim();
}

export function isDifferentFromBaseline(
  slot: NonMotorSlotKey,
  currentVal: string | null | undefined,
  baselineVal: string | null | undefined,
  baselineSlot: NonMotorSlotKey = "existing_policy",
): boolean {
  if (slot === baselineSlot) return false;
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
