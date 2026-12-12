import { formatBenefitCoverage } from "@/lib/benefit-utils";
import { formatVehicleCapacity } from "@/lib/vehicle-capacity";
import { formatLlpLlop, formatMoneyWithRounding, isLlpLlopIncluded } from "../types";
import type {
  CompanyAddonCatalog,
  ComparisonEntry,
  DynamicAddonDefinition,
  RoundingMode,
  TenureSpec,
} from "../types";
import {
  DEFAULT_BETTERMENT_NOTES,
  type BettermentNoteCase,
  type BettermentNotesConfig,
  type SnapshotVisibilityMap,
} from "./types";

const MONTHS_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

export function formatSingleDateToken(token: string): string | null {
  const trimmed = token.trim();
  const dmy = trimmed.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (dmy) {
    const day = Number(dmy[1]);
    const monthIdx = Number(dmy[2]) - 1;
    const year = Number(dmy[3]);
    if (monthIdx >= 0 && monthIdx < 12 && day >= 1 && day <= 31) {
      return `${String(day).padStart(2, "0")} ${MONTHS_SHORT[monthIdx]} ${year}`;
    }
  }
  const iso = trimmed.match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?:T.*)?$/);
  if (iso) {
    const year = Number(iso[1]);
    const monthIdx = Number(iso[2]) - 1;
    const day = Number(iso[3]);
    if (monthIdx >= 0 && monthIdx < 12 && day >= 1 && day <= 31) {
      return `${String(day).padStart(2, "0")} ${MONTHS_SHORT[monthIdx]} ${year}`;
    }
  }
  return null;
}

export function formatCoveragePeriodLong(raw: string): string {
  if (!raw || raw === "—") return "—";
  const parts = raw.split(/\s+(?:-|to)\s+/i);
  if (parts.length === 2) {
    const start = formatSingleDateToken(parts[0]);
    const end = formatSingleDateToken(parts[1]);
    if (start && end) {
      return `${start} - ${end}`;
    }
  }
  return raw;
}

export function formatVehicleSummary(tenure: TenureSpec): string {
  const brand = (tenure.car_brand || "").trim();
  const model = (tenure.vehicle_model || "").trim();
  const cc = formatVehicleCapacity(tenure.engine_cc, tenure.vehicle_type);

  let modelPart = model;
  if (brand && modelPart) {
    if (!modelPart.toLowerCase().startsWith(brand.toLowerCase())) {
      modelPart = `${brand} ${modelPart}`;
    }
  } else if (brand && !modelPart) {
    modelPart = brand;
  }

  return [modelPart, cc].filter(Boolean).join(" · ") || "Motor Vehicle";
}

export function formatSnapshotTowing(raw: string): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "Standard";
  if (/^(?:not\s*included|not\s*covered|no\s*towing|without\s*towing|none|tiada|nil)$/i.test(trimmed)) {
    return "Not Included";
  }
  if (/^unlimited/i.test(trimmed)) return "Unlimited";
  return trimmed.replace(/^RM\s+/i, "MYR ").replace(/\s+km$/i, " KM");
}

export function isFloodPerilsCovered(val?: string | null): boolean {
  if (!val) return false;
  const normalized = val.trim().toLowerCase();
  return ![
    "0",
    "none",
    "not included",
    "not covered",
    "nil",
    "no",
    "-",
    "—",
    "tiada",
    "tidak termasuk",
  ].includes(normalized);
}

export function resolveCardRef(card: ComparisonEntry): string {
  if (card.source_quotation_no) return card.source_quotation_no;
  if (card.quotation_ref && !card.quotation_ref.startsWith("RL")) return card.quotation_ref;
  if (card.notes) return card.notes;
  if (card.session_id) return card.session_id.slice(0, 8).toUpperCase();
  return "N/A";
}

export function resolveHeaderVehicleField(tenure: TenureSpec): { label: string; value: string } {
  const isUndetected = Boolean(
    tenure.is_plate_undetected ||
      !tenure.vehicle_no ||
      ["N/A", "NA", "TBA", "TBD", "UNKNOWN", "UNPLATED"].includes(
        String(tenure.vehicle_no).trim().toUpperCase()
      )
  );
  if (isUndetected) {
    return { label: "Vehicle No :", value: "N/A" };
  }
  return { label: "Vehicle No :", value: tenure.vehicle_no.toUpperCase() };
}

export interface SnapshotSpecRowItem {
  key: string;
  label: string;
  value: string;
  subtext?: string;
  color: string;
  weightClass: string;
  tabular?: boolean;
}

export function normalizeSnapshotBettermentDisplay(
  rawDisplay?: string | null,
  waiver?: boolean
): "Yes" | "No" | "Not Applicable" {
  const s = (rawDisplay || "").trim().toLowerCase();
  if (s === "not applicable" || s === "n/a") {
    return "Not Applicable";
  }
  if (Boolean(waiver) || s.startsWith("yes")) {
    return "Yes";
  }
  return "No";
}

export function resolveCardBettermentCase(card: ComparisonEntry): {
  caseKey: BettermentNoteCase;
  rateText: string | null;
} {
  const normalized = normalizeSnapshotBettermentDisplay(
    card.betterment_display,
    Boolean(card.waiver_betterment)
  );
  if (normalized === "Yes") {
    return { caseKey: "waived", rateText: null };
  }
  if (normalized === "Not Applicable") {
    return { caseKey: "not_covered", rateText: null };
  }
  return { caseKey: "copay", rateText: null };
}

function stripBalancedOuterParens(input: string): string {
  let current = input.trim();
  while (current.startsWith("(") && current.endsWith(")")) {
    let depth = 0;
    let closesAtEnd = true;
    for (let i = 0; i < current.length; i += 1) {
      if (current[i] === "(") depth += 1;
      else if (current[i] === ")") depth -= 1;
      if (depth === 0 && i < current.length - 1) {
        closesAtEnd = false;
        break;
      }
    }
    if (!closesAtEnd || depth !== 0) break;
    current = current.slice(1, -1).trim();
  }
  return current;
}

export function formatBettermentSubtext(
  templateText: string | undefined | null,
  rateText: string | null
): string | undefined {
  let text = (templateText ?? "").trim().replace(/\s+/g, " ");
  if (!text) return undefined;

  if (rateText) {
    text = text
      .replace(/\{rate\}(?:\s*%)?/gi, rateText)
      .replace(/\{pct\}(?:\s*%)?/gi, rateText)
      .replace(/\{percent\}(?:\s*%)?/gi, rateText);
  } else {
    text = text
      .replace(/\{rate\}(?:\s*%)?/gi, "")
      .replace(/\{pct\}(?:\s*%)?/gi, "")
      .replace(/\{percent\}(?:\s*%)?/gi, "");
  }

  text = stripBalancedOuterParens(text.replace(/\s+/g, " ").trim());
  if (!text) return undefined;
  return `(${text})`;
}

/**
 * Build ordered coverage specification rows for a snapshot card:
 * 1. Towing, 2. NCD, 3. Windscreen, 4. Flood/Perils, 5. Betterment Waiver,
 * 6. LLP, 7. LLOP, 8+. Active dynamic add-ons.
 */
export function buildCardSpecRows(
  card: ComparisonEntry,
  ncdValue: number,
  visibility: SnapshotVisibilityMap,
  visibleDynamicAddons: DynamicAddonDefinition[],
  bettermentNotes: BettermentNotesConfig = DEFAULT_BETTERMENT_NOTES,
  companyCatalog: CompanyAddonCatalog | null = null,
  showBundleRow = false
): SnapshotSpecRowItem[] {
  const rows: SnapshotSpecRowItem[] = [];

  if (visibility.towing) {
    const rawTowingSource = (card.towing_limit || card.towing_km || "").trim();
    const isExplicitNotIncluded = /^(not\s*included|not\s*covered|no\s*towing|none|tiada|nil)$/i.test(rawTowingSource);
    const rawTowing = isExplicitNotIncluded
      ? "Not Included"
      : formatBenefitCoverage(
          rawTowingSource || "Standard",
          undefined,
          card.company_name
        );
    const towingLabel = formatSnapshotTowing(rawTowing || "Standard");
    const isUnlimitedTowing = /^unlimited/i.test(towingLabel);
    const isNoTowing = towingLabel === "Not Included" || towingLabel === "No Towing";
    rows.push({
      key: "towing",
      label: "Towing Limit:",
      value: towingLabel,
      color: isUnlimitedTowing ? "#1F7A2E" : isNoTowing ? "#52525B" : "#1B1717",
      weightClass: isNoTowing ? "font-semibold" : "font-bold",
    });
  }

  if (visibility.ncd) {
    rows.push({
      key: "ncd",
      label: "NCD:",
      value: `${ncdValue}%`,
      color: "#1B1717",
      weightClass: "font-bold",
      tabular: true,
    });
  }

  if (visibility.windscreen) {
    const hasWindscreen = Boolean(card.windscreen_sum_insured && card.windscreen_sum_insured > 0);
    rows.push({
      key: "windscreen",
      label: "Windscreen:",
      value: hasWindscreen
        ? `MYR ${card.windscreen_sum_insured!.toLocaleString("en-MY")}`
        : "None",
      color: hasWindscreen ? "#1B1717" : "#52525B",
      weightClass: "font-bold",
      tabular: true,
    });
  }

  if (visibility.flood_perils) {
    const floodCovered = isFloodPerilsCovered(card.special_perils);
    rows.push({
      key: "flood_perils",
      label: "Flood/Perils:",
      value: floodCovered ? "Covered" : "Not Included",
      color: floodCovered ? "#1F7A2E" : "#52525B",
      weightClass: floodCovered ? "font-bold" : "font-semibold",
    });
  }

  if (visibility.betterment_waiver) {
    let subtext: string | undefined;
    if (visibility.betterment_waiver_note) {
      const { caseKey, rateText } = resolveCardBettermentCase(card);
      subtext = formatBettermentSubtext(bettermentNotes[caseKey], rateText);
    }
    rows.push({
      key: "betterment_waiver",
      label: "Betterment Waiver:",
      value: normalizeSnapshotBettermentDisplay(
        card.betterment_display,
        Boolean(card.waiver_betterment)
      ),
      subtext,
      color: "#1B1717",
      weightClass: "font-bold",
    });
  }

  if (visibility.llp) {
    const llpIncluded = isLlpLlopIncluded(card.llp);
    rows.push({
      key: "llp",
      label: "LLP:",
      value: formatLlpLlop(card.llp),
      color: llpIncluded ? "#1B1717" : "#52525B",
      weightClass: llpIncluded ? "font-bold" : "font-semibold",
    });
  }

  if (visibility.llop) {
    const llopIncluded = isLlpLlopIncluded(card.llop);
    rows.push({
      key: "llop",
      label: "LLOP:",
      value: formatLlpLlop(card.llop),
      color: llopIncluded ? "#1B1717" : "#52525B",
      weightClass: llopIncluded ? "font-bold" : "font-semibold",
    });
  }

  if (showBundleRow || Boolean(card.selected_bundle)) {
    const sb = card.selected_bundle;
    const bundleText = sb
      ? sb.tier_label && sb.tier_label.toLowerCase() !== "default"
        ? `${sb.bundle_name} · ${sb.tier_label}`
        : sb.bundle_name
      : companyCatalog?.bundles?.length
        ? "Not Included"
        : "—";
    rows.push({
      key: "bundle",
      label: "Bundle / PA Plan:",
      value: bundleText,
      color: sb ? "#1F7A2E" : "#52525B",
      weightClass: sb ? "font-bold" : "font-semibold",
    });
  }

  for (const addon of visibleDynamicAddons) {
    const addonVal = card.extra_addons?.[addon.key];
    const hasVal = Boolean(
      addonVal &&
        !["not included", "none", "no", "-", "—"].includes(String(addonVal).trim().toLowerCase())
    );
    const isOffered =
      !companyCatalog?.has_published_catalog ||
      Boolean(addon.is_custom) ||
      companyCatalog.offered_keys.includes(addon.key) ||
      hasVal;
    const formattedAddonVal = !isOffered
      ? "Not Offered"
      : hasVal
        ? String(addonVal).trim().toLowerCase() === "yes"
          ? "Included"
          : String(addonVal)
        : "Not Included";
    rows.push({
      key: `addon:${addon.key}`,
      label: `${addon.label}:`,
      value: formattedAddonVal,
      color: hasVal ? "#1F7A2E" : !isOffered ? "#71717A" : "#52525B",
      weightClass: hasVal ? "font-bold" : "font-semibold",
    });
  }

  return rows;
}

export function resolveSnapshotCardPayable(
  card: ComparisonEntry,
  tenure: TenureSpec,
  roundingMode: RoundingMode
): {
  grossTotal: number;
  effectiveDiscount: number;
  netTotal: number;
  formattedPayable: string;
} {
  const grossTotal =
    roundingMode === "whole"
      ? (card.whole_total_payable ?? card.exact_total_payable ?? card.total_payable)
      : roundingMode === "5cent" || roundingMode === "bnm5"
        ? (card.bnm_5cent_total_payable ?? card.exact_total_payable ?? card.total_payable)
        : (card.exact_total_payable ?? card.total_payable);

  const effectiveDiscount = card.effective_discount ?? tenure.quotation_discount ?? 0;

  const netTotal =
    roundingMode === "whole"
      ? (card.whole_net_total_payable ?? card.net_total_payable ?? grossTotal)
      : roundingMode === "5cent" || roundingMode === "bnm5"
        ? (card.bnm_5cent_net_total_payable ?? card.net_total_payable ?? grossTotal)
        : (card.net_total_payable ?? grossTotal);

  const formattedPayable = formatMoneyWithRounding(
    effectiveDiscount > 0 ? netTotal : grossTotal,
    roundingMode
  );

  return {
    grossTotal,
    effectiveDiscount,
    netTotal,
    formattedPayable,
  };
}
