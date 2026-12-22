export type NonMotorSlotKey = "existing_policy" | "renewal_quotation" | "renewal_policy";

export type NonMotorExtractionStatus = "uploaded" | "extracting" | "ready" | "failed";

export type NonMotorComparisonStatus = "idle" | "running" | "ready" | "failed";

export type NonMotorWorkflowStage =
  | "draft"
  | "baseline_ready"
  | "quote_uploaded"
  | "quote_verified"
  | "policy_uploaded"
  | "verified_complete"
  | "not_renewing";

export type NonMotorLayoutVariant = "side_by_side";
export type NonMotorMatrixDisplayMode = "check" | "values";
export type NonMotorCheckPair = "all" | "existing_vs_quote" | "quote_vs_policy";
export type NonMotorIssueSortMode = "issues_first" | "issues_only" | "all_order";

export interface NonMotorPolicySummary {
  insurer?: string | null;
  policy_or_quote_no?: string | null;
  document_type?: string | null;
  date_of_issue?: string | null;
  account_code?: string | null;
  product_code?: string | null;
  invoice_no?: string | null;
  replacing_policy_no?: string | null;
  insured_name?: string | null;
  insured_brn?: string | null;
  correspondence_address?: string | null;
  interested_parties?: string | null;
  policy_class?: string | null;
  scope_of_cover?: string | null;
  location_no?: string | null;
  risk_location?: string | null;
  construction_class?: string | null;
  occupied_as?: string | null;
  piam_code?: string | null;
  tariff_group?: string | null;
  basic_rate?: string | null;
  period_from?: string | null;
  period_to?: string | null;
  currency?: string | null;
  total_sum_insured?: string | null;
  total_payable?: string | null;
  source_pages?: number[];
}

export interface NonMotorLocationRisk {
  location_no?: string | null;
  address_or_site: string;
  occupancy_or_business?: string | null;
  construction_or_spec?: string | null;
  codes_or_rates?: string | null;
  key_attributes?: Array<{ label: string; value: string }>;
  page_number?: number | null;
}

export interface NonMotorDynamicSection {
  section_title: string;
  rows: Array<{ label: string; value: string; page_number?: number | null }>;
}

export interface NonMotorNormBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface NonMotorCoverageItem {
  item_no?: string | null;
  title: string;
  description?: string | null;
  sum_insured?: string | null;
  rate?: string | null;
  premium?: string | null;
  basis?: string | null;
  page_number?: number | null;
  evidence_quote?: string | null;
  verified?: boolean | string;
  boxes?: NonMotorNormBox[];
}

export interface NonMotorPerilItem {
  code?: string | null;
  raw_code?: string | null;
  canonical_code?: string | null;
  charge_type?: "chargeable" | "free" | "warranty" | "exclusion";
  rule_matched?: boolean;
  title: string;
  excess_note?: string | null;
  page_number?: number | null;
  evidence_quote?: string | null;
  verified?: boolean | string;
  boxes?: NonMotorNormBox[];
}

export interface NonMotorPremiumBreakdown {
  basic_premium?: string | null;
  extensions_total?: string | null;
  discount_or_loading?: string | null;
  gross_premium?: string | null;
  service_tax_pct?: string | null;
  service_tax_amount?: string | null;
  stamp_duty?: string | null;
  adjustment_amount?: string | null;
  total_payable?: string | null;
  math_check_note?: string | null;
  page_number?: number | null;
}

export interface NonMotorExcessItem {
  title: string;
  amount_or_formula: string;
  applies_to?: string | null;
  page_number?: number | null;
  evidence_quote?: string | null;
  verified?: boolean | string;
  boxes?: NonMotorNormBox[];
}

export interface NonMotorClauseItem {
  code?: string | null;
  raw_code?: string | null;
  canonical_code?: string | null;
  charge_type?: "chargeable" | "free" | "warranty" | "exclusion";
  rule_matched?: boolean;
  title: string;
  category?: "warranty" | "clause" | "endorsement" | "extension" | "exclusion" | "subjectivity" | string;
  sub_limit_or_note?: string | null;
  summary?: string | null;
  page_number?: number | null;
  evidence_quote?: string | null;
  verified?: boolean | string;
  boxes?: NonMotorNormBox[];
}

export interface NonMotorMissingAuditItem {
  field_or_item: string;
  reason: string;
}

export interface NonMotorUncertainItem {
  item: string;
  note: string;
  page_number?: number | null;
}

export interface NonMotorEndorsementItem {
  endorsement_no?: string | null;
  effective_date?: string | null;
  additional_or_refund_due?: string | null;
  summary: string;
  page_number?: number | null;
  evidence_quote?: string | null;
  verified?: boolean | string;
  boxes?: NonMotorNormBox[];
}

export interface NonMotorFieldProvenance {
  page_number?: number | null;
  evidence_quote?: string | null;
  quote?: string | null;
  status?: "text_verified" | "visual" | "unverified" | string;
  verification?: string;
  verified?: boolean;
  boxes?: NonMotorNormBox[];
}

export interface NonMotorPageLogEntry {
  page_number: number;
  status: "read" | "skipped";
  page_role: string;
  detected_summary: string;
  items_found?: number;
}

export interface NonMotorFleetCallLog {
  stage?: string | null;
  model?: string | null;
  lane_id?: string | null;
  status_code?: number | null;
  is_success?: boolean;
  total_tokens?: number;
  latency_ms?: number;
  error?: string | null;
}

export interface NonMotorExtractedPayload {
  detected_classes?: string[];
  policy_summary?: NonMotorPolicySummary;
  policy_summary_provenance?: Record<string, NonMotorFieldProvenance>;
  custom_fields?: Record<string, string | null>;
  custom_fields_provenance?: Record<string, NonMotorFieldProvenance>;
  locations_and_risks?: NonMotorLocationRisk[];
  endorsements?: NonMotorEndorsementItem[];
  dynamic_sections?: NonMotorDynamicSection[];
  coverage_items?: NonMotorCoverageItem[];
  perils_covered?: NonMotorPerilItem[];
  premium_breakdown?: NonMotorPremiumBreakdown;
  premium_breakdown_provenance?: Record<string, NonMotorFieldProvenance>;
  math_audit?: {
    verified?: boolean;
    summary_note?: string;
    issues?: string[];
    anomalies?: string[];
  };
  excesses_and_deductibles?: NonMotorExcessItem[];
  clauses_and_warranties?: NonMotorClauseItem[];
  not_found_or_missing?: NonMotorMissingAuditItem[];
  uncertain_or_low_clarity?: NonMotorUncertainItem[];
  key_highlights?: string[];
  page_logs?: NonMotorPageLogEntry[];
  page_index?: Array<{ page_number: number; page_type?: string; brief_label?: string; detected_summary?: string }>;
}
