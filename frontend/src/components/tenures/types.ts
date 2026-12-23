import type { SubagentAssignmentState, SubagentMode, SubagentScope } from "@/components/subagents/types";
import { formatMalaysiaDateTime } from "@/lib/date-format";

export type LedgerSortColumn =
  | "customer_name"
  | "vehicle_no"
  | "car_model"
  | "manufacture_year"
  | "created_by"
  | "subagent"
  | "subagent_status"
  | "coverage_end_date"
  | "coverage_start_date"
  | "coverage_period"
  | "policy_status"
  | "stage_order"
  | "stage_mtc_first"
  | "stage_follow_up_first"
  | "stage_approved_first"
  | "stage_policy_first"
  | "stage_checked_first"
  | "stage_quotations_first"
  | "to_quote_pending_first"
  | "to_quote_uploaded_first"
  | "to_quote_checked_first"
  | "to_quote_policy_first"
  | "to_quote_progress"
  | "days_in_stage"
  | "stage"
  | "analysis_excess"
  | "analysis_premium"
  | "analysis_ncd"
  | "sum_insured"
  | "last_activity"
  | "quote_amount"
  | "insurer_name"
  | "quote_count"
  | "created_at";

export type QuoteTaskStatusFilter = "all" | "pending" | "uploaded" | "checked" | "policy_issued" | "empty";

export type LedgerDensity = "comfortable" | "compact";
export type LedgerOptionalColumn = "to_quote" | "policy_analysis" | "sum_insured" | "last_activity" | "created_at";
export type LedgerAnchor = "all" | "expiring" | "starting";
export type PlateFilter = "all" | "plated" | "unplated";

export interface PolicyAnalysisMetric {
  flag: boolean | null;
  state?: "nil" | "maintained" | "decreased" | "increased";
  label?: string;
  tone: "good" | "bad" | "neutral";
  current: string | null;
  previous: string | null;
  delta: string | null;
}

export interface QuoteTaskItem {
  id: string | null;
  company_id: string;
  company_name: string;
  short_name: string;
  compact_name: string;
  assigned_user_id: string | null;
  assigned_user_name: string | null;
  assignment_overridden?: boolean;
  reassigned_after_upload?: boolean;
  status: "pending" | "uploaded" | "checked" | "policy_issued" | "skipped" | "closed" | string;
  is_done?: boolean;
  stage_label?: string | null;
  pending_phase?:
    | "pending_upload"
    | "pending_check"
    | "pending_mtc"
    | "pending_followup"
    | "pending_policy"
    | "done"
    | "closed"
    | "skipped"
    | string;
  pending_phase_label?: string | null;
  source: "template" | "custom" | "seeded" | "uploaded" | "suggested" | string;
  uploaded_session_id: string | null;
  uploaded_by_id: string | null;
  uploaded_by_name: string | null;
  uploaded_at: string | null;
  checked_at?: string | null;
  checked_by_name?: string | null;
  auto_checked_by_policy?: boolean;
  policy_issued_by_name?: string | null;
  display_actor?: string | null;
  remark?: string | null;
  remark_updated_by_name?: string | null;
  remark_updated_at?: string | null;
}

export interface TenureQuoteTasks {
  scenario: "renewal" | "new" | string;
  scenario_label: string;
  vehicle_bucket: "private_car" | "private_motor" | "commercial" | string;
  bucket_label: string;
  window_id?: string | null;
  window_name?: string | null;
  applied_rule_label?: string | null;
  tasks: QuoteTaskItem[];
  suggested_tasks?: QuoteTaskItem[];
  suggested_rule_label?: string | null;
  pending_count: number;
  uploaded_count: number;
  checked_count?: number;
  policy_issued_count?: number;
  total_required: number;
}

export interface UploadLogItem {
  session_id: string;
  company: string;
  short_name: string;
  document_type: string;
  uploaded_by_name: string | null;
  uploaded_at: string | null;
}

export interface QuoteStaffOption {
  id: string;
  name: string;
  role: string;
}

export interface QuoteInsurerOption {
  id: string;
  name: string;
  short_name: string;
  compact_name: string;
  assigned_user_id: string | null;
  assigned_user_name: string | null;
}

export interface PolicyAnalysisData {
  status: "ready" | "prev_na" | "no_quotes";
  rank1_company?: string | null;
  excess: PolicyAnalysisMetric | null;
  premium: PolicyAnalysisMetric | null;
  ncd: PolicyAnalysisMetric | null;
}

export interface MonthSummaryByNum {
  month_num: number;
  month: string;
  total: number;
  start_count: number;
  end_count: number;
  cars: number;
  hit: number;
  miss: number;
  pending: number;
}

export interface YoYStatItem {
  year: string;
  total: number;
  cars: number;
  active: number;
  lost: number;
  growth_percentage: number | null;
}

export interface MonthItem {
  month: string;
  total: number;
  start_count: number;
  end_count: number;
  cars: number;
  hit: number;
  miss: number;
  pending: number;
}

export interface PicItem {
  id: string;
  name: string;
  type: "subagent" | "company_personnel" | "client_self" | "external_contact";
  agency_group: string | null;
  commission_rate: number;
  phone: string | null;
  email: string | null;
  whatsapp_number?: string | null;
  is_owner?: boolean;
}

export interface CovernotePolicyInfo {
  session_id: string | null;
  company: string;
  short_name?: string | null;
  policy_number?: string | null;
  total_payable?: number | string | null;
  sum_insured?: number | string | null;
  sum_insured_display?: string | null;
  valuation_type?: string | null;
  is_tpo?: boolean;
  coverage_start_date?: string | null;
  coverage_end_date?: string | null;
  coverage_period_formatted?: string | null;
  perils?: string | null;
  windscreen?: number | string | null;
  towing?: string | null;
  uploaded_file_id?: string | null;
  file_name?: string | null;
  uploaded_by_name?: string | null;
  uploaded_at?: string | null;
  last_edited_by_name?: string | null;
  last_edited_at?: string | null;
  is_previous_year_policy?: boolean;
  previous_policy_year?: number | null;
}

export interface InsurerSumInsuredItem {
  key: string;
  session_id: string | null;
  company_id?: string | null;
  company: string;
  short_name: string;
  sum_insured: string | null;
  sum_insured_display: string | null;
  valuation_type?: string | null;
  is_tpo?: boolean;
  is_winner?: boolean;
  is_policy?: boolean;
  source: "quotation" | "comparison" | "covernote" | string;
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

export interface PendingRecommendedSiEdit {
  tenure: TenureRow;
  isCommercial: boolean;
  companyId?: string | null;
  insurerLabel: string;
  oldDisplay: string | null;
  newAmountNormalized: string | null;
  newDisplay: string | null;
}

export interface TenureRow {
  id: string;
  tracked_vehicle_id?: string | null;
  vehicle_no: string;
  is_plate_undetected?: boolean;
  is_provisional?: boolean;
  plate_history?: string[];
  customer_name: string;
  coverage_start_date: string;
  coverage_end_date: string;
  expiry_month: string;
  status: string;
  stage: string;
  business_type: string;
  pic_id: string | null;
  sub_agent_name: string;
  pic_agency: string;
  key_in_ucd: boolean;
  date_of_key_in: string | null;
  print_roadtax: string;
  roadtax_receipt: string;
  client_payment_received: boolean;
  agency_payment_done: boolean;
  comment: string;
  notes: string;
  client_preference_notes: string;
  days_in_stage: number;
  winning_company_id: string | null;
  winning_company_name: string;
  winning_quotation_ref: string | null;
  winning_file_id?: string | null;
  winning_file_name?: string | null;
  won_premium: number | null;
  miss_reason: string | null;
  loss_reason_category: string | null;
  road_tax: number;
  runner_fee: number;
  covernote_session_id?: string | null;
  policy_number?: string | null;
  covernote_policy?: CovernotePolicyInfo | null;
  previous_covernote_policy?: CovernotePolicyInfo | null;
  is_covernote_issued?: boolean;
  has_selected_winner?: boolean;
  is_upcoming_renewal?: boolean;
  upcoming_renewal_start?: string | null;
  upcoming_renewal_end?: string | null;
  previous_tenure_id?: string | null;
  sourced_quotes: Array<{
    session_id: string;
    company: string;
    short_name?: string | null;
    version: number;
    total_payable: string | null;
    sum_insured: string | null;
    sum_insured_display?: string | null;
    valuation_type?: string | null;
    is_tpo?: boolean;
    uploaded_file_id?: string | null;
    file_name?: string | null;
    coverage_start_date?: string | null;
    coverage_end_date?: string | null;
    coverage_period_formatted?: string | null;
    document_type?: string;
    policy_number?: string | null;
    is_winner?: boolean;
    uploaded_by_name?: string | null;
    uploaded_at?: string | null;
    last_edited_by_name?: string | null;
    last_edited_at?: string | null;
  }>;
  insurer_sum_insured?: InsurerSumInsuredItem[];
  manual_recommended_sum_insured?: ManualRecommendedSumInsured | null;
  generated_quotations: Array<{
    session_id: string;
    quotation_ref: string;
    company: string;
    status: string;
  }>;
  customer_id?: string | null;
  customer_ic_no?: string | null;
  chassis_no?: string | null;
  engine_no?: string | null;
  car_brand?: string | null;
  car_model?: string | null;
  engine_cc?: string | null;
  vehicle_type?: string | null;
  ownership_type?: string | null;
  coverage_type?: string | null;
  include_road_tax?: boolean;
  include_runner_fee?: boolean;
  windscreen_target?: number | null;
  motor_discount_pct?: number | null;
  quotation_discount?: number | null;
  ncd_percentage?: number | null;
  ncd_source?: string | null;
  plate_change_mode?: "correction" | "interchange";
  manufacture_year?: number | null;
  is_projected?: boolean;
  is_hidden?: boolean;
  tenure_type?: string;
  superseded_by_tenure_id?: string | null;
  created_at?: string;
  is_main?: boolean;
  stage_history?: Record<string, string>;
  stage_updated_at?: string;
  checked_at?: string | null;
  checked_by_id?: string | null;
  checked_by_name?: string | null;
  checked_session_id?: string | null;
  checked_company_name?: string | null;
  last_activity_at?: string | null;
  is_discarded?: boolean;
  clear_checked?: boolean;
  external_policy_start_date?: string | null;
  external_policy_end_date?: string | null;
  created_by_id?: string | null;
  created_by_email?: string | null;
  created_by_name?: string | null;
  last_edited_by_id?: string | null;
  last_edited_by_name?: string | null;
  last_edited_at?: string | null;
  change_log_count?: number;
  quote_tasks?: TenureQuoteTasks | null;
  upload_log?: UploadLogItem[];
  is_test?: boolean;
  subagent_id?: string | null;
  subagent_mode?: SubagentMode;
  subagent_name?: string | null;
  subagent_whatsapp?: string | null;
  subagent_scope?: SubagentScope;
  is_business_account?: boolean;
  company_vehicles_count?: number;
  subagent?: SubagentAssignmentState;
  policy_analysis?: PolicyAnalysisData | null;
}

export interface VehicleGroup {
  vehicle_no: string;
  customer_name: string;
  customer_ic_no?: string | null;
  car_brand?: string | null;
  car_model?: string | null;
  engine_cc?: string | null;
  vehicle_type?: string | null;
  ownership_type?: string | null;
  coverage_type?: string | null;
  include_road_tax?: boolean;
  include_runner_fee?: boolean;
  windscreen_target?: number | null;
  motor_discount_pct?: number | null;
  quotation_discount?: number | null;
  ncd_percentage?: number | null;
  ncd_source?: string | null;
  plate_change_mode?: "correction" | "interchange";
  manufacture_year?: number | null;
  chassis_no?: string | null;
  engine_no?: string | null;
  mainTenure: TenureRow;
  tenures: TenureRow[];
}

export interface CalendarSession {
  session_id?: string;
  vehicle_no?: string;
  detected_company?: string;
  company?: string;
  customer_name?: string;
  quotation_date?: string;
  total_payable?: number | string;
  sum_insured?: number | string;
  created_at?: string;
  [key: string]: any;
}

export type CalendarEvent =
  | {
      type: "start" | "end";
      tenure: TenureRow;
    }
  | {
      type: "session";
      session: CalendarSession;
    };

export interface StageSummary {
  quotations: number;
  checked: number;
  material_to_client: number;
  follow_up?: number;
  client_approved?: number;
  close_win: number;
  issue_policy: number;
  close_lose: number;
  others?: number;
  total: number;
}

export const STAGE_CONFIGS: Record<
  string,
  { label: string; bg: string; text: string; border: string; badge: string; isLost?: boolean }
> = {
  Quotations: {
    label: "Quotations",
    bg: "bg-blue-50/60",
    text: "text-blue-900",
    border: "border-blue-200",
    badge: "bg-blue-100 text-blue-800 border-blue-200",
  },
  Checked: {
    label: "Checked",
    bg: "bg-teal-50/60",
    text: "text-teal-900",
    border: "border-teal-200",
    badge: "bg-teal-100 text-teal-800 border-teal-200",
  },
  "Material to Client": {
    label: "Material to Client",
    bg: "bg-purple-50/60",
    text: "text-purple-900",
    border: "border-purple-200",
    badge: "bg-purple-100 text-purple-800 border-purple-200",
  },
  "Follow Up": {
    label: "Follow Up with Client",
    bg: "bg-amber-50/60",
    text: "text-amber-900",
    border: "border-amber-200",
    badge: "bg-amber-100 text-amber-800 border-amber-200",
  },
  "Client Approved": {
    label: "Client Approved",
    bg: "bg-emerald-50/60",
    text: "text-emerald-900",
    border: "border-emerald-200",
    badge: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
  "Close - Win": {
    label: "Close - Win",
    bg: "bg-emerald-50/60",
    text: "text-emerald-900",
    border: "border-emerald-200",
    badge: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
  "Issue Policy": {
    label: "Issue Policy",
    bg: "bg-amber-50/60",
    text: "text-amber-900",
    border: "border-amber-200",
    badge: "bg-amber-100 text-amber-800 border-amber-200",
  },
  "Close - Lose": {
    label: "Close - Lose",
    bg: "bg-rose-50/60",
    text: "text-rose-900",
    border: "border-rose-200",
    badge: "bg-rose-100 text-rose-800 border-rose-200",
    isLost: true,
  },
};

export const STAGE_ORDER = [
  "Quotations",
  "Checked",
  "Material to Client",
  "Follow Up",
  "Client Approved",
  "Close - Win",
  "Issue Policy",
  "Close - Lose",
];

export const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const POPULAR_BRANDS = [
  "Perodua",
  "Proton",
  "Toyota",
  "Honda",
  "Nissan",
  "Mazda",
  "Mercedes-Benz",
  "BMW",
  "Hyundai",
  "Kia",
  "BYD",
  "Tesla",
  "Mitsubishi",
  "Subaru",
  "Volkswagen",
  "Audi",
  "Volvo",
  "Ford",
  "Isuzu",
  "Other",
];

export function formatDateSafe(dateStr?: string | null): string {
  if (!dateStr) return "—";
  const datePart = dateStr.split("T")[0];
  const parts = datePart.split("-");
  if (parts.length === 3) {
    const [y, m, d] = parts;
    const monthIdx = parseInt(m, 10) - 1;
    const monthName = MONTH_NAMES[monthIdx] || m;
    return `${parseInt(d, 10)} ${monthName} ${y}`;
  }
  return dateStr;
}

export function formatDateTimeSafe(dateStr?: string | null, fallback = "—"): string {
  return formatMalaysiaDateTime(dateStr, fallback);
}

export function formatRelativeTime(dateStr?: string | null): string {
  if (!dateStr) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000));
  if (diffSec < 5) return "Just now";
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHour = Math.floor(diffMin / 60);
  if (diffHour < 24) return `${diffHour}h ago`;
  const diffDays = Math.floor(diffHour / 24);
  return `${diffDays}d ago`;
}
