import type {
  NonMotorExtractedPayload,
  NonMotorFieldProvenance,
  NonMotorFleetCallLog,
} from "../types";

export const TOP_11_ORDER = [
  "policy_period",
  "gross_premium",
  "total_due",
  "location_no",
  "situation_of_risk",
  "construction_class",
  "occupied_as",
  "piam_code",
  "property_insured_items",
  "sum_insured_totals",
  "chargeable_perils",
] as const;

const PROV_FIELD_MAP: Record<string, Array<{ section: "policy_summary" | "premium_breakdown"; key: string }>> = {
  policy_period: [{ section: "policy_summary", key: "period_from" }],
  location_no: [{ section: "policy_summary", key: "location_no" }],
  situation_of_risk: [{ section: "policy_summary", key: "risk_location" }],
  construction_class: [{ section: "policy_summary", key: "construction_class" }],
  occupied_as: [{ section: "policy_summary", key: "occupied_as" }],
  piam_code: [{ section: "policy_summary", key: "piam_code" }, { section: "policy_summary", key: "tariff_group" }],
  sum_insured_totals: [{ section: "policy_summary", key: "total_sum_insured" }],
  insurer: [{ section: "policy_summary", key: "insurer" }],
  policy_or_quote_no: [{ section: "policy_summary", key: "policy_or_quote_no" }],
  insured_name: [{ section: "policy_summary", key: "insured_name" }],
  interested_parties: [{ section: "policy_summary", key: "interested_parties" }],
  policy_class: [{ section: "policy_summary", key: "policy_class" }],
  scope_of_cover: [{ section: "policy_summary", key: "scope_of_cover" }],
  basic_premium: [{ section: "premium_breakdown", key: "basic_premium" }],
  extensions_total: [{ section: "premium_breakdown", key: "extensions_total" }],
  discount_or_loading: [{ section: "premium_breakdown", key: "discount_or_loading" }],
  gross_premium: [{ section: "premium_breakdown", key: "gross_premium" }],
  service_tax_amount: [{ section: "premium_breakdown", key: "service_tax_amount" }],
  stamp_duty: [{ section: "premium_breakdown", key: "stamp_duty" }],
  adjustment_amount: [{ section: "premium_breakdown", key: "adjustment_amount" }],
  total_due: [{ section: "premium_breakdown", key: "total_payable" }, { section: "policy_summary", key: "total_payable" }],
};

function isVerifiedProv(entry: NonMotorFieldProvenance | undefined): number | null {
  if (!entry) return null;
  if (entry.status === "unverified" || entry.verification === "unverified") return null;
  const p = entry.page_number;
  return typeof p === "number" && Number.isInteger(p) && p >= 1 ? p : null;
}

export function getFieldProvenance(
  payload: NonMotorExtractedPayload | null | undefined,
  fieldKey: string,
): { page: number | null; quote: string | null; boxes: Array<{ x0: number; y0: number; x1: number; y1: number }> | null } {
  if (!payload) return { page: null, quote: null, boxes: null };
  const specs = PROV_FIELD_MAP[fieldKey] || [];
  for (const spec of specs) {
    const provMap = spec.section === "premium_breakdown" ? payload.premium_breakdown_provenance : payload.policy_summary_provenance;
    const entry = provMap?.[spec.key];
    const page = isVerifiedProv(entry);
    const quote = (entry?.evidence_quote || entry?.quote || null) as string | null;
    const boxes = Array.isArray(entry?.boxes) && entry.boxes.length > 0 ? entry.boxes : null;
    if (page || quote || boxes) return { page, quote, boxes };
  }
  if (fieldKey.startsWith("gross_") || fieldKey.includes("premium") || fieldKey === "total_due" || fieldKey === "stamp_duty" || fieldKey === "service_tax_amount") {
    const p = payload.premium_breakdown?.page_number;
    if (typeof p === "number" && Number.isInteger(p) && p >= 1) return { page: p, quote: null, boxes: null };
  }
  return { page: null, quote: null, boxes: null };
}

function normMatchKey(s: string | null | undefined): string {
  return String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

export function findItemCitation(
  payload: NonMotorExtractedPayload | null | undefined,
  kind: "coverage" | "peril" | "clause",
  keyOrTitle: string,
  canonicalCode?: string | null,
): { page: number | null; quote: string | null; boxes: Array<{ x0: number; y0: number; x1: number; y1: number }> | null } {
  if (!payload) return { page: null, quote: null, boxes: null };
  const targetTitle = normMatchKey(keyOrTitle);
  const targetCode = normMatchKey(canonicalCode);

  if (kind === "coverage") {
    const items = payload.coverage_items || [];
    const hit = items.find((it) => {
      const no = normMatchKey(it.item_no);
      const t = normMatchKey(it.title);
      return (no && targetTitle === `no:${no}`) || t === targetTitle || `${no} ${t}`.trim() === targetTitle;
    });
    const pg = hit?.page_number;
    const boxes = Array.isArray(hit?.boxes) && hit.boxes.length > 0 ? hit.boxes : null;
    return { page: typeof pg === "number" && pg >= 1 ? pg : null, quote: hit?.evidence_quote || hit?.title || null, boxes };
  }

  const pool = [
    ...(payload.perils_covered || []),
    ...(payload.clauses_and_warranties || []),
  ];
  const hit = pool.find((entry) => {
    const codeMatch = targetCode && (normMatchKey(entry.canonical_code) === targetCode || normMatchKey(entry.code) === targetCode);
    const titleMatch = targetTitle && normMatchKey(entry.title) === targetTitle;
    return Boolean(codeMatch || titleMatch);
  });
  const pg = hit?.page_number;
  const boxes = Array.isArray(hit?.boxes) && hit.boxes.length > 0 ? hit.boxes : null;
  return { page: typeof pg === "number" && pg >= 1 ? pg : null, quote: hit?.evidence_quote || hit?.title || null, boxes };
}

export function formatFriendlyFleetLabel(fc: NonMotorFleetCallLog, idx: number): string {
  const rawModel = String(fc.model || "Flash-Lite")
    .replace(/^gemini-/i, "")
    .replace(/-/g, " ")
    .replace(/\bflash lite\b/i, "Flash-Lite");
  return `Key ${idx + 1} · ${rawModel}`;
}

export function isRowMaterialDiff(
  status: string | undefined,
  semanticVerdict?: string | null,
  expectedToDiffer?: boolean,
): boolean {
  if (expectedToDiffer) return false;
  if (semanticVerdict === "equivalent" || semanticVerdict === "minor_wording" || semanticVerdict === "expected_diff") return false;
  if (semanticVerdict === "material_diff") return true;
  return status === "mismatch" || status === "changed" || status === "critical" || status === "dropped" || status === "added";
}

export function formatMatrixPeriod(from?: string | null, to?: string | null): string | null {
  return from || to ? `${from || "?"} → ${to || "?"}` : null;
}

export function formatMatrixPiam(code?: string | null, tariff?: string | null): string | null {
  if (code && tariff) return `${code} (${tariff})`;
  return code || tariff || null;
}
