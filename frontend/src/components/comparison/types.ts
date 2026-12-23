import type { SubagentAssignmentState } from "@/components/subagents/types";
import type {
  QuoteInsurerOption,
  QuoteStaffOption,
  TenureQuoteTasks,
} from "@/components/tenures/types";

export interface ComparisonMatrixProps {
  tenureId: string;
  highlightEntryId?: string | null;
  highlightCompany?: string | null;
}

export interface TenureSpec {
  id: string;
  tracked_vehicle_id?: string | null;
  vehicle_no: string;
  plate_history?: Array<{
    plate_no: string;
    effective_from?: string | null;
    effective_to?: string | null;
  }>;
  is_test?: boolean;
  is_plate_undetected?: boolean;
  tracking_by_chassis?: boolean;
  customer_name: string;
  ic_no?: string;
  formatted_ic?: string;
  birth_date?: string;
  customer_age?: number;
  customer_gender?: string;
  nric_state?: string;
  phone?: string;
  email?: string;
  address?: string;
  engine_no?: string;
  chassis_no?: string;
  manufacture_year?: number;
  seating_capacity?: string;
  coverage_start_date: string;
  coverage_end_date: string;
  coverage_period_formatted: string;
  expiry_month: string;
  status: string;
  stage?: string | null;
  is_policy_confirmed?: boolean;
  road_tax: number;
  runner_fee: number;
  include_road_tax?: boolean;
  include_runner_fee?: boolean;
  runner_fee_type?: string;
  fixed_costs_total: number;
  quotation_discount?: number;
  motor_discount_pct?: number;
  comparison_remarks?: string | null;
  windscreen_target: number | null;
  windscreen_target_cleared?: boolean;
  windscreen_auto_calc_amount?: number | null;
  windscreen_auto_calc_premium?: number | null;
  windscreen_auto_calc_label?: string | null;
  ncd_percentage: number | null;
  ncd_source?: string | null;
  engine_cc: string;
  car_brand?: string | null;
  vehicle_model: string;
  vehicle_type: string;
  ownership_type?: string | null;
  coverage_type?: string | null;
  coverage_type_code?: string | null;
  winning_file_id?: string | null;
  winning_file_name?: string | null;
  policy_number?: string | null;
  covernote_session_id?: string | null;
  review_flags?: Record<string, string>;
  ledger_source?: {
    kind: string;
    label: string;
    company_name?: string | null;
    session_id?: string | null;
    uploaded_file_id?: string | null;
    filename?: string | null;
    completeness_score?: number | null;
    is_ref?: boolean;
    mode?: string;
    updated_at?: string | null;
    updated_by?: string | null;
  } | null;
  plate_mismatch_warnings?: Array<{
    session_id: string;
    company_name?: string | null;
    filename?: string | null;
    extracted_plate?: string | null;
    extracted_chassis?: string | null;
    ledger_plate?: string | null;
    ledger_chassis?: string | null;
    mismatched_fields?: Array<{
      field: string;
      extracted: string;
      ledger: string;
    }>;
  }>;
  last_edited_by_id?: string | null;
  last_edited_by_name?: string | null;
  last_edited_at?: string | null;
  change_log_count?: number;
  subagent?: SubagentAssignmentState;
}

export interface DynamicAddonDefinition {
  key: string;
  label: string;
  concept_id?: string | null;
  concept_key?: string | null;
  is_custom?: boolean;
  is_pinned?: boolean;
  offered_company_ids?: string[];
  offered_company_names?: string[];
  source?: string;
}

export interface CompanyBundleTierOption {
  tier_id: string;
  tier_key: string;
  label: string;
  display_title?: string | null;
  towing_effect?: string | null;
}

export interface CompanyBundleOption {
  bundle_id: string;
  bundle_key: string;
  name: string;
  has_plan_tiers?: boolean;
  tiers: CompanyBundleTierOption[];
}

export interface CompanyAddonCatalog {
  has_published_catalog: boolean;
  offered_keys: string[];
  bundles: CompanyBundleOption[];
  company_code?: string;
}

export interface SelectedBundleState {
  bundle_id?: string | null;
  bundle_key: string;
  bundle_name: string;
  tier_id?: string | null;
  tier_key?: string | null;
  tier_label?: string | null;
  towing_effect?: string | null;
}

export interface TenureAddonConfig {
  pinned_keys?: string[];
  hidden_keys?: string[];
  show_bundle_row?: boolean | null;
  custom_addons?: Array<{ key: string; label: string; is_custom?: boolean }>;
}

export interface RedetectConflict {
  detected: unknown;
  manual: unknown;
}

export interface ManualOverrideMeta {
  actor_name: string;
  before_value?: string | null;
  after_value?: string | null;
  edited_at?: string | null;
}

export type InsurerLogoOverride =
  | {
      mode: "asset";
      asset_id: string;
      source?: "studio" | "upload";
      label?: string | null;
    }
  | {
      mode: "text";
      text: string;
    };

export interface StoredCompanyLogoOption {
  asset_id: string;
  label: string;
  original_filename: string;
  company_id: string | null;
  company_name: string | null;
  url: string;
}

export interface ComparisonEntry {
  id: string;
  tenure_id: string;
  session_id: string | null;
  company_name: string;
  company_id: string | null;
  sum_insured: number;
  valuation_type: string;
  motor_premium: number;
  rounded_motor_premium?: number | null;
  exact_motor_premium?: number | null;
  bnm_5cent_motor_premium?: number | null;
  whole_motor_premium?: number | null;
  road_tax: number;
  runner_fee: number;
  include_road_tax?: boolean;
  include_runner_fee?: boolean;
  discount?: number | null;
  motor_discount_pct?: number | null;
  motor_discount_amount?: number | null;
  effective_discount?: number | null;
  net_motor_premium?: number | null;
  rounded_net_motor_premium?: number | null;
  bnm_5cent_net_motor_premium?: number | null;
  whole_net_motor_premium?: number | null;
  total_payable: number;
  rounded_total_payable?: number | null;
  exact_total_payable?: number | null;
  bnm_5cent_total_payable?: number | null;
  whole_total_payable?: number | null;
  net_total_payable?: number;
  rounded_net_total_payable?: number;
  bnm_5cent_net_total_payable?: number;
  whole_net_total_payable?: number | null;
  towing_limit: string;
  towing_km?: string;
  agreed_value: boolean;
  waiver_betterment: boolean;
  betterment_rate?: number | null;
  betterment_is_auto?: boolean;
  betterment_display?: string;
  excess: number;
  basic_figure_name?: string | null;
  basic_figure_amount?: number | null;
  rate_factor?: number | null;
  rate_factor_formatted?: string | null;
  rate_percentage: number | null;
  windscreen_sum_insured: number | null;
  windscreen_source?: "detected" | "auto_calc" | "manual" | null;
  windscreen_auto_calc_amount?: number | null;
  windscreen_auto_calc_premium?: number | null;
  windscreen_auto_calc_label?: string | null;
  special_perils: string | null;
  llp?: string | null;
  llop?: string | null;
  llp_llop: string | null;
  extra_addons?: Record<string, string>;
  selected_bundle?: SelectedBundleState | null;
  canonical_perils?: string[];
  canonical_perils_formatted?: string;
  is_recommended: boolean;
  is_manual: boolean;
  manual_overrides?: string[];
  manual_override_meta?: Record<string, ManualOverrideMeta>;
  review_flags?: Record<string, string>;
  redetect_conflicts?: Record<string, RedetectConflict>;
  is_hidden?: boolean;
  manual_rank?: number | null;
  sort_order: number;
  rank?: number;
  version?: number;
  uploaded_at?: string;
  notes: string | null;
  insurer_remark?: string | null;
  insurer_remark_updated_by_name?: string | null;
  insurer_remark_updated_at?: string | null;
  logo_override?: InsurerLogoOverride | null;
  studio_logo_asset_id?: string | null;
  ranking_explanation?: string | null;
  quotation_ref?: string | null;
  source_quotation_no?: string | null;
  is_takaful?: boolean;
  ncd_percentage?: number | null;
  customer_name?: string | null;
  customer_address?: string | null;
  ic_or_brn?: string | null;
  vehicle_no?: string | null;
  engine_no?: string | null;
  chassis_no?: string | null;
  vehicle_year?: string | null;
  engine_cc?: string | null;
  vehicle_age?: number | null;
  detailed_perils?: Array<{
    name: string;
    coverage_limit?: string | number | null;
    premium_cost?: number;
    has_cost?: boolean;
    is_included?: boolean;
  }>;
  coverage_start_date?: string | null;
  coverage_end_date?: string | null;
  coverage_period_formatted?: string | null;
  uploaded_file_id?: string | null;
  original_filename?: string | null;
  is_referred_case?: boolean;
  ref_full_quote_hint?: boolean;
  converted_from_image?: boolean;
}

export interface PolicyTimelineCardData {
  id: string;
  tenure_id: string;
  role: "previous" | "current" | "future";
  step_offset: number;
  source_kind: "covernote" | "quotation" | "manual_ledger" | "empty_shell";
  has_policy_data: boolean;
  quote_count: number;
  stage: string;
  status: string;
  year: number;
  period: string;
  coverage_start_date: string | null;
  coverage_end_date: string | null;
  coverage_period_formatted: string;
  insurer: string | null;
  company_name: string | null;
  company_id: string | null;
  policy_number: string | null;
  document_type: string | null;
  ncd_percentage: number | null;
  ncd_source?: string | null;
  sum_insured: number;
  valuation_type: string;
  agreed_value: boolean;
  insurance_premium: number;
  motor_premium: number;
  exact_motor_premium: number;
  rounded_motor_premium?: number | null;
  bnm_5cent_motor_premium?: number | null;
  whole_motor_premium?: number | null;
  motor_discount_pct?: number;
  motor_discount_amount?: number;
  effective_discount?: number;
  net_motor_premium?: number;
  rounded_net_motor_premium?: number | null;
  bnm_5cent_net_motor_premium?: number | null;
  whole_net_motor_premium?: number | null;
  road_tax: number;
  runner_fee: number;
  include_road_tax: boolean;
  include_runner_fee: boolean;
  total_payable: number;
  exact_total_payable: number;
  rounded_total_payable?: number | null;
  bnm_5cent_total_payable?: number | null;
  whole_total_payable?: number | null;
  net_total_payable?: number;
  rounded_net_total_payable?: number | null;
  bnm_5cent_net_total_payable?: number | null;
  whole_net_total_payable?: number | null;
  excess: number | null;
  rate_percentage: number | null;
  waiver_betterment: boolean;
  betterment_rate: number | null;
  betterment_display: string;
  betterment_is_auto?: boolean;
  windscreen: number | null;
  windscreen_sum_insured: number | null;
  windscreen_source?: "detected" | "auto_calc" | "manual" | null;
  windscreen_auto_calc_amount?: number | null;
  windscreen_auto_calc_premium?: number | null;
  windscreen_auto_calc_label?: string | null;
  towing: string | null;
  towing_limit: string | null;
  towing_km: string | null;
  special_perils: string | null;
  llp: string | null;
  llop: string | null;
  llp_llop: string | null;
  extra_addons?: Record<string, string>;
  selected_bundle?: SelectedBundleState | null;
  canonical_perils?: string[];
  canonical_perils_formatted?: string;
  perils?: string;
  model?: string;
  vehicle_model?: string | null;
  yom?: number | null;
  manufacture_year?: number | null;
  sub_agent?: string;
  session_id: string | null;
  uploaded_file_id: string | null;
  uploaded_file_name?: string | null;
  extraction_warnings?: string[];
}

export interface PolicyDeltaData {
  from_tenure_id: string;
  to_tenure_id: string;
  from_label: string;
  to_label: string;
  sum_insured_diff: number | null;
  sum_insured_pct: number | null;
  motor_premium_diff: number | null;
  motor_premium_pct: number | null;
  total_payable_diff: number | null;
  total_payable_pct: number | null;
  ncd_from: number | null;
  ncd_to: number | null;
  ncd_diff: number | null;
  insurer_from: string | null;
  insurer_to: string | null;
  insurer_changed: boolean;
  addons_added: string[];
  addons_removed: string[];
  windscreen_diff: number | null;
  towing_changed: boolean;
}

export interface PolicyTimelinePayload {
  previous_policies: PolicyTimelineCardData[];
  future_policies: PolicyTimelineCardData[];
  deltas: PolicyDeltaData[];
  total_previous_count: number;
  total_future_count: number;
}

export interface RefComparisonEntry {
  session_id: string;
  tenure_id: string;
  company_name: string;
  company_id?: string | null;
  quotation_ref?: string | null;
  uploaded_file_id?: string | null;
  original_filename?: string | null;
  draft_status?: string;
  sum_insured: number;
  valuation_type: string;
  agreed_value: boolean;
  basic_premium: number;
  gross_premium: number;
  service_tax: number;
  motor_premium: number;
  road_tax: number;
  runner_fee: number;
  total_payable: number;
  excess: number;
  compulsory_excess: number;
  windscreen_sum_insured?: number | null;
  special_perils?: string | null;
  towing_limit?: string | null;
  extra_addons?: Record<string, string>;
  is_referred_case: boolean;
  full_quote_hint?: boolean;
  converted_from_image?: boolean;
  created_at?: string | null;
}

export interface DetectedSumInsuredItem {
  entry_id?: string | null;
  company_id?: string | null;
  company_name: string;
  short_name: string;
  sum_insured: number | null;
  sum_insured_display: string | null;
  valuation_type?: string | null;
  is_tpo?: boolean;
  is_winner?: boolean;
  rank?: number | null;
}

export interface ManualRecommendedSumInsured {
  mode: "single" | "per_insurer";
  is_commercial: boolean;
  single_amount: string | null;
  single_display: string | null;
  by_insurer: Record<string, string>;
  by_insurer_display: Record<string, string>;
}

export interface ComparisonMatrixData {
  tenure: TenureSpec;
  entries: ComparisonEntry[];
  ref_entries?: RefComparisonEntry[];
  needs_materialize?: boolean;
  previous_policy: any;
  covernote_policy?: any;
  policy_timeline?: PolicyTimelinePayload;
  active_dynamic_addons?: DynamicAddonDefinition[];
  dynamic_addon_catalog?: DynamicAddonDefinition[];
  change_log_count?: number;
  quote_tasks?: TenureQuoteTasks | null;
  available_staff?: QuoteStaffOption[];
  available_insurers?: QuoteInsurerOption[];
  recommended_sum_insured: Record<string, number>;
  detected_sum_insured?: DetectedSumInsuredItem[];
  manual_recommended_sum_insured?: ManualRecommendedSumInsured | null;
  ncd: {
    current: number | null;
    next: number | null;
    current_period?: string;
    next_period?: string;
    has_previous_policy?: boolean;
  };
  pending_jobs_count?: number;
  vehicle_age?: number;
  upload_sessions?: Array<{
    session_id: string;
    batch_index: number;
    uploaded_at: string | null;
    quotes: Array<{
      session_id: string;
      company_name: string;
      version: number;
    }>;
  }>;
  duplicate_alerts?: Array<{
    id: string;
    session_id: string;
    company_name: string;
    original_session_id: string;
    original_version: number;
    original_date?: string | null;
    new_version: number;
    new_date?: string | null;
    file_name?: string;
    total_payable?: number;
    quotation_date?: string | null;
  }>;
  disqualified_documents?: Array<{
    id: string;
    session_id: string;
    file_name: string;
    reason: string;
    detected_reg_no?: string;
    expected_reg_no?: string;
  }>;
}

export function formatExpiryDateDisplay(tenure?: any, prevPolicy?: any): string {
  if (prevPolicy?.coverage_end_date) {
    const d = new Date(prevPolicy.coverage_end_date);
    if (!isNaN(d.getTime())) {
      const day = String(d.getDate()).padStart(2, "0");
      const month = String(d.getMonth() + 1).padStart(2, "0");
      return `${day}/${month}/${d.getFullYear()}`;
    }
  }
  if (tenure?.coverage_end_date) {
    const d = new Date(tenure.coverage_end_date);
    if (!isNaN(d.getTime())) {
      const day = String(d.getDate()).padStart(2, "0");
      const month = String(d.getMonth() + 1).padStart(2, "0");
      return `${day}/${month}/${d.getFullYear()}`;
    }
  }
  if (tenure?.expiry_month && tenure.expiry_month.includes("-")) {
    const [y, m] = tenure.expiry_month.split("-");
    if (y && m) return `${m.padStart(2, "0")}/${y}`;
  }
  return tenure?.expiry_month || "—";
}

export function formatLlpLlop(val: string | null | undefined): string {
  if (!val) return "Not Included";
  const trimmed = val.trim();
  if (
    !trimmed ||
    trimmed === "-" ||
    trimmed === "—" ||
    trimmed.toLowerCase() === "none" ||
    trimmed.toLowerCase() === "not included"
  ) {
    return "Not Included";
  }
  return trimmed;
}

export function isLlpLlopIncluded(val: string | null | undefined): boolean {
  if (!val) return false;
  const trimmed = val.trim().toLowerCase();
  return (
    trimmed !== "" &&
    trimmed !== "-" &&
    trimmed !== "—" &&
    trimmed !== "none" &&
    trimmed !== "not included"
  );
}

export type RoundingMode = "exact" | "5cent" | "whole" | "bnm5";

export function formatMoneyWithRounding(
  val: number | null | undefined,
  mode: RoundingMode = "exact"
): string {
  if (val == null || isNaN(val)) return "0.00";
  if (mode === "whole") {
    const ceiled = Math.ceil(val);
    return ceiled.toLocaleString("en-MY", { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  }
  if (mode === "5cent" || mode === "bnm5") {
    const cents = Math.round(val * 100);
    const lastDigit = Math.abs(cents) % 10;
    const deltaMap: Record<number, number> = { 0: 0, 1: -1, 2: -2, 3: 2, 4: 1, 5: 0, 6: -1, 7: -2, 8: 2, 9: 1 };
    const roundedCents = cents + (deltaMap[lastDigit] ?? 0);
    return (roundedCents / 100).toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return val.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
