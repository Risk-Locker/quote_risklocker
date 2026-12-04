export type FieldVisibilityRule = {
  hide_row?: boolean;
  hide_value?: boolean;
};

export type FieldVisibilityMap = Record<string, FieldVisibilityRule>;

const FIELD_VISIBILITY_ALIASES: Record<string, string[]> = {
  customer_name: ["customer_name", "insured_name", "policyholder_name", "client_name"],
  quotation_reference: ["quotation_reference", "quotation_ref", "quote_ref", "reference_no", "quote_no"],
  valid_until: ["valid_until", "quotation_validity", "validity_date", "expiry_date"],
  vehicle_no: ["vehicle_no", "vehicle_plate", "car_plate", "plate_no", "registration_no"],
  insurance_company: ["insurance_company", "company_name", "insurer_name"],
  car_model: ["car_model", "vehicle_model"],
  cover_period: ["cover_period"],
  coverage_type: ["coverage_type"],
  ncd_percent: ["ncd_percent", "ncd_percentage"],
  valuation_type: ["valuation_type", "valuation_basis", "sum_insured_type"],
  excess_amount: ["excess_amount", "policy_excess", "excess"],
  coverage_amount: ["coverage_amount", "sum_insured", "market_value", "agreed_value"],
  premium: ["premium", "coverage_premium", "basic_premium_vehicle"],
  roadtax: ["roadtax", "road_tax_amount"],
  runner_fee: ["runner_fee", "service_fee"],
  quotation_discount: ["quotation_discount", "motor_discount_pct", "discount_amount", "effective_discount"],
  total_amount: ["total_amount", "total_premium_adjusted", "gross_premium"],
};

export function getFieldVisibility(
  displayOptions: Record<string, unknown> | undefined | null,
  fieldKey: string,
): { hideRow: boolean; hideValue: boolean } {
  const rawMap =
    displayOptions && typeof displayOptions === "object"
      ? (displayOptions.field_visibility as Record<string, unknown> | undefined)
      : undefined;
  if (!rawMap || typeof rawMap !== "object") {
    return { hideRow: false, hideValue: false };
  }
  const aliases = FIELD_VISIBILITY_ALIASES[fieldKey] || [fieldKey];
  for (const alias of aliases) {
    const rule = rawMap[alias];
    if (rule && typeof rule === "object") {
      const r = rule as FieldVisibilityRule;
      return {
        hideRow: Boolean(r.hide_row),
        hideValue: Boolean(r.hide_value),
      };
    }
  }
  return { hideRow: false, hideValue: false };
}

export function sanitizeDownloadToken(raw: string | null | undefined, fallback = "NA"): string {
  const trimmed = String(raw || "").trim();
  if (!trimmed) return fallback;
  const upper = trimmed.toUpperCase();
  if (upper === "N/A" || upper === "NA") return "NA";
  const cleaned = trimmed.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^_+|_+$/g, "");
  return cleaned || fallback;
}
