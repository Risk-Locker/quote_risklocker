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

export type NonMotorLayoutVariant = "side_by_side" | "changes" | "brief";

export interface NonMotorProgressMeta {
  stage?: string;
  stage_label?: string;
  progress_pct?: number;
  started_at?: string | null;
  completed_at?: string | null;
  pages_total?: number;
  pages_selected?: number;
  pages_skipped_boilerplate?: number;
  pages_read_so_far?: number;
  skipped_boilerplate_pages?: Array<{ page_number: number; brief_label: string }>;
  batches_done?: number;
  batches_total?: number;
  estimated_total_seconds?: number;
  estimated_remaining_seconds?: number;
  duration_seconds?: number;
  confirmed_sections?: string[];
  partial_payload?: NonMotorExtractedPayload;
}

export interface NonMotorAiEngineStatus {
  ai_ready: boolean;
  mode: "dedicated" | "shared_fallback" | "unconfigured";
  dedicated_keys_count: number;
  shared_fallback_keys_count: number;
  key_labels: string[];
}

export interface NonMotorHealthResponse {
  status: string;
  portal: string;
  database_isolated: boolean;
  schema_stage: string;
  storage_bucket: string;
  ai_engine?: NonMotorAiEngineStatus;
}

export interface NonMotorSlotSummary {
  id: string;
  slot: NonMotorSlotKey;
  original_filename: string;
  page_count: number;
  file_size_bytes: number;
  extraction_status: NonMotorExtractionStatus;
  updated_at: string | null;
}

export interface NonMotorSessionListItem {
  id: string;
  title: string;
  policy_class: string | null;
  status: "draft" | "in_progress" | "completed" | "archived";
  workflow_stage: NonMotorWorkflowStage;
  comparison_status?: NonMotorComparisonStatus;
  notes: string;
  existing_policy_no?: string | null;
  existing_policy_no_norm?: string | null;
  renewal_quote_no?: string | null;
  renewal_policy_no?: string | null;
  insured_name?: string | null;
  insurer_name?: string | null;
  location_no?: string | null;
  risk_location_short?: string | null;
  occupied_as?: string | null;
  piam_code?: string | null;
  existing_period_from?: string | null;
  existing_period_to?: string | null;
  existing_duration_label?: string | null;
  renewal_period_from?: string | null;
  renewal_period_to?: string | null;
  existing_total_sum_insured?: string | null;
  renewal_total_sum_insured?: string | null;
  existing_gross_premium?: string | null;
  renewal_gross_premium?: string | null;
  existing_total_due?: string | null;
  renewal_total_due?: string | null;
  mismatch_count?: number;
  critical_alert_count?: number;
  open_warnings_count?: number;
  days_until_expiry?: number | null;
  urgency?: "expired" | "urgent_30" | "issue_window_60" | "prepare_90" | "healthy" | "unknown";
  urgency_label?: string;
  previous_session_id?: string | null;
  created_by_email: string | null;
  created_at: string | null;
  updated_at: string | null;
  uploaded_count: number;
  ready_count: number;
  slots: Record<NonMotorSlotKey, NonMotorSlotSummary | null>;
}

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

export interface NonMotorCoverageItem {
  item_no?: string | null;
  title: string;
  description?: string | null;
  sum_insured?: string | null;
  rate?: string | null;
  premium?: string | null;
  basis?: string | null;
  page_number?: number | null;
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

export interface NonMotorExtractedPayload {
  policy_summary?: NonMotorPolicySummary;
  locations_and_risks?: NonMotorLocationRisk[];
  dynamic_sections?: NonMotorDynamicSection[];
  coverage_items?: NonMotorCoverageItem[];
  perils_covered?: NonMotorPerilItem[];
  premium_breakdown?: NonMotorPremiumBreakdown;
  excesses_and_deductibles?: NonMotorExcessItem[];
  clauses_and_warranties?: NonMotorClauseItem[];
  not_found_or_missing?: NonMotorMissingAuditItem[];
  uncertain_or_low_clarity?: NonMotorUncertainItem[];
  key_highlights?: string[];
  page_index?: Array<{ page_number: number; page_type: string; brief_label: string }>;
}

export interface NonMotorExtractionMeta {
  schema_version?: string;
  extracted_at?: string;
  duration_seconds?: number;
  sec_per_batch?: number;
  total_pages?: number;
  pages_scanned?: number;
  pages_skipped_boilerplate?: number;
  skipped_boilerplate_pages?: Array<{ page_number: number; brief_label: string }>;
  batches_processed?: number;
  models_used?: string[];
  total_tokens?: number;
  math_verified?: boolean;
  progress?: NonMotorProgressMeta;
}

export interface NonMotorDocumentDetail {
  id: string;
  session_id: string;
  slot: NonMotorSlotKey;
  original_filename: string;
  storage_bucket: string;
  file_size_bytes: number;
  sha256: string;
  page_count: number;
  extraction_status: NonMotorExtractionStatus;
  extraction_error: string | null;
  extracted_payload: NonMotorExtractedPayload;
  extraction_meta: NonMotorExtractionMeta;
  uploaded_by_email: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface NonMotorComparisonMetric {
  label: string;
  pair: string;
  left_formatted: string;
  right_formatted: string;
  delta_formatted: string;
  delta_pct: number | null;
  direction: "up" | "down" | "same";
}

export interface NonMotorFieldDiffRow {
  section: "overview" | "risk" | "pricing";
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  changed: boolean;
}

export interface NonMotorMustCheckRow {
  key: string;
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  status: "match" | "mismatch" | "changed" | "critical" | "baseline" | "pending";
  delta_text?: string | null;
}

export interface NonMotorPropertyItemDiff {
  key: string;
  item_no: string;
  title: string;
  values: Record<NonMotorSlotKey, string | null>;
  descriptions: Record<NonMotorSlotKey, string | null>;
  status: "match" | "changed" | "baseline";
}

export interface NonMotorPerilDiffRow {
  key: string;
  canonical_code?: string | null;
  title: string;
  charge_type: "chargeable" | "free" | "warranty" | "exclusion";
  values: Record<NonMotorSlotKey, string | null>;
  status: "match" | "changed" | "critical" | "baseline";
}

export interface NonMotorVerificationWarning {
  id: string;
  session_id: string;
  document_id?: string | null;
  warning_type: string;
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  conflicting_session_id?: string | null;
  payload?: Record<string, unknown>;
  status: "open" | "resolved" | "dismissed";
  resolved_by_email?: string | null;
  resolved_at?: string | null;
  created_at?: string | null;
}

export interface NonMotorCitation {
  slot: NonMotorSlotKey;
  page_number: number;
  label?: string;
}

export interface NonMotorCrucialFinding {
  id: string;
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  impact?: string;
  target_label?: string | null;
  citations?: NonMotorCitation[];
}

export interface NonMotorAlignedRow {
  section: "overview" | "risk" | "coverage" | "pricing" | "terms";
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  status: "unchanged" | "changed" | "risk" | "improved" | "not_found";
  note?: string | null;
  citations?: NonMotorCitation[];
}

export interface NonMotorAiClauseDiffEntry {
  code?: string | null;
  title: string;
  category?: string | null;
  pair?: string;
  impact?: string;
  slot?: NonMotorSlotKey;
  page_number?: number | null;
}

export interface NonMotorAiComparison {
  executive_verdict: string;
  whats_better?: string[];
  whats_worse_or_risky?: string[];
  broker_action_items?: string[];
  client_summary_draft?: string;
  crucial_findings: NonMotorCrucialFinding[];
  aligned_rows: NonMotorAlignedRow[];
  clause_and_peril_diff: {
    omitted: NonMotorAiClauseDiffEntry[];
    added: NonMotorAiClauseDiffEntry[];
    modified: Array<{
      title: string;
      before: string;
      after: string;
      pair?: string;
      impact?: string;
      citations?: NonMotorCitation[];
    }>;
    equivalent_variants: Array<{
      base_ref: string;
      target_ref: string;
      title: string;
      note?: string;
    }>;
    matched_count: number;
  };
  missing_or_not_found: Array<{
    item: string;
    missing_in_slots?: string[];
    severity?: "warning" | "info";
    note: string;
  }>;
}

export interface NonMotorSessionDetail {
  id: string;
  title: string;
  policy_class: string | null;
  status: "draft" | "in_progress" | "completed" | "archived";
  workflow_stage: NonMotorWorkflowStage;
  comparison_status?: NonMotorComparisonStatus;
  comparison_error?: string | null;
  comparison_payload?: NonMotorAiComparison | Record<string, never>;
  comparison_meta?: {
    compared_at?: string;
    duration_seconds?: number;
    slots_compared?: NonMotorSlotKey[];
    models_used?: string[];
    total_tokens?: number;
    progress?: NonMotorProgressMeta;
  };
  notes: string;
  existing_policy_no?: string | null;
  existing_policy_no_norm?: string | null;
  renewal_quote_no?: string | null;
  renewal_policy_no?: string | null;
  insured_name?: string | null;
  insurer_name?: string | null;
  location_no?: string | null;
  risk_location_short?: string | null;
  occupied_as?: string | null;
  piam_code?: string | null;
  existing_period_from?: string | null;
  existing_period_to?: string | null;
  existing_duration_label?: string | null;
  renewal_period_from?: string | null;
  renewal_period_to?: string | null;
  existing_total_sum_insured?: string | null;
  renewal_total_sum_insured?: string | null;
  existing_gross_premium?: string | null;
  renewal_gross_premium?: string | null;
  existing_total_due?: string | null;
  renewal_total_due?: string | null;
  mismatch_count?: number;
  critical_alert_count?: number;
  days_until_expiry?: number | null;
  urgency?: "expired" | "urgent_30" | "issue_window_60" | "prepare_90" | "healthy" | "unknown";
  urgency_label?: string;
  quote_verified_by?: string | null;
  quote_verified_at?: string | null;
  policy_verified_by?: string | null;
  policy_verified_at?: string | null;
  previous_session_id?: string | null;
  open_warnings?: NonMotorVerificationWarning[];
  created_by_email: string | null;
  created_at: string | null;
  updated_at: string | null;
  uploaded_count: number;
  ready_count: number;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  comparison_summary?: {
    available: boolean;
    ready_slots: NonMotorSlotKey[];
    metrics: NonMotorComparisonMetric[];
    field_diffs?: NonMotorFieldDiffRow[];
    must_check_rows?: NonMotorMustCheckRow[];
    property_item_diffs?: NonMotorPropertyItemDiff[];
    peril_diffs?: NonMotorPerilDiffRow[];
    quote_input_sheet?: string;
    ai_comparison?: NonMotorAiComparison | null;
  };
}

export interface WorkspaceLayoutProps {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  visibleSlots: NonMotorSlotKey[];
  sectionCollapsed: Record<string, boolean>;
  uploadingSlot: NonMotorSlotKey | null;
  extractingSlot: NonMotorSlotKey | null;
  removingSlot: NonMotorSlotKey | null;
  runningCompare: boolean;
  verifyingStage?: boolean;
  inspectedSlot: NonMotorSlotKey;
  focusedLabel: string | null;
  onFocusLabel: (label: string | null) => void;
  onToggleSection: (key: string) => void;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onTriggerExtract: (slot: NonMotorSlotKey) => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onRunCompare: () => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onVerifyStage?: (stage: NonMotorWorkflowStage) => void;
  onChainNextRenewal?: () => void;
  onResolveWarning?: (warningId: string, action: "dismiss" | "keep_separate_ref" | "resolve", overridePolicyNo?: string) => void;
  onCopyQuoteInputSheet?: () => void;
}

export interface NonMotorChatCitation {
  slot: NonMotorSlotKey;
  page_number: number;
  label?: string;
}

export interface NonMotorChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  citations: NonMotorChatCitation[];
  created_at: string | null;
}

export interface NonMotorClauseRule {
  id: string;
  code: string;
  normalized_code: string;
  aliases: string[];
  title: string;
  charge_type: "chargeable" | "free" | "warranty" | "exclusion";
  match_base_prefix: boolean;
  notes: string;
  is_active: boolean;
}

export interface NonMotorSettingsPayload {
  settings: {
    renewal_thresholds: {
      prepare_days: number;
      issue_window_days: number;
      urgent_days: number;
    };
    must_check_policy: {
      strict_char_diff_fields: string[];
    };
  };
  clause_rules: NonMotorClauseRule[];
  ai_engine: NonMotorAiEngineStatus;
}

export const SLOT_META: Record<
  NonMotorSlotKey,
  {
    step: string;
    label: string;
    shortLabel: string;
    subtitle: string;
    accentBar: string;
    pillClass: string;
  }
> = {
  existing_policy: {
    step: "01",
    label: "Existing Policy",
    shortLabel: "Existing",
    subtitle: "Baseline source of truth",
    accentBar: "bg-[var(--rl-black)]",
    pillClass: "bg-[var(--rl-black)]/8 text-[var(--rl-text-strong)] border-[var(--rl-border)]",
  },
  renewal_quotation: {
    step: "02",
    label: "Renewal Quote",
    shortLabel: "Quote",
    subtitle: "Check against Existing",
    accentBar: "bg-[var(--rl-red)]",
    pillClass: "bg-[var(--rl-red-light)] text-[var(--rl-red)] border-[var(--rl-red)]/25",
  },
  renewal_policy: {
    step: "03",
    label: "Renewal Policy",
    shortLabel: "Renewal",
    subtitle: "Final paper check vs Baseline & Quote",
    accentBar: "bg-[var(--rl-success)]",
    pillClass: "bg-[var(--rl-success-light)] text-[var(--rl-success)] border-[var(--rl-success)]/25",
  },
};

export const SLOT_ORDER: NonMotorSlotKey[] = [
  "existing_policy",
  "renewal_quotation",
  "renewal_policy",
];

export const LAYOUT_OPTIONS: Array<{
  key: NonMotorLayoutVariant;
  shortLabel: string;
  name: string;
  tagline: string;
}> = [
  { key: "side_by_side", shortLabel: "Side-by-Side", name: "Aligned Side-by-Side", tagline: "Row-locked 3-column comparison anchored to Existing Policy" },
  { key: "changes", shortLabel: "Changes Only", name: "Changes & Risks", tagline: "Focused Before → After matrix of Must-Check diffs, items & clauses" },
  { key: "brief", shortLabel: "Brief & Export", name: "Executive Brief", tagline: "One-page broker summary, action checklist & client update draft" },
];

export const WORKFLOW_STAGE_META: Record<
  NonMotorWorkflowStage,
  { label: string; variant: "default" | "warning" | "success" | "danger" }
> = {
  draft: { label: "Draft", variant: "default" },
  baseline_ready: { label: "Baseline Ready", variant: "default" },
  quote_uploaded: { label: "Quote Uploaded", variant: "warning" },
  quote_verified: { label: "Quote Verified", variant: "success" },
  policy_uploaded: { label: "Final Policy Check", variant: "warning" },
  verified_complete: { label: "Verified & Closed", variant: "success" },
  not_renewing: { label: "Not Renewing", variant: "danger" },
};

export const POLICY_CLASS_PRESETS: string[] = [
  "Fire & Property",
  "Public Liability",
  "Contractors All Risks",
  "Burglary & Money",
  "Group PA / Medical",
  "Marine & Transit",
  "General Commercial",
];
