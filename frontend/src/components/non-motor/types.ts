export type NonMotorSlotKey = "existing_policy" | "renewal_quotation" | "renewal_policy";

export type NonMotorExtractionStatus = "uploaded" | "extracting" | "ready" | "failed";

export type NonMotorComparisonStatus = "idle" | "running" | "ready" | "failed";

export type NonMotorLayoutVariant = "side_by_side" | "table" | "changes" | "reader" | "brief";

export interface NonMotorProgressMeta {
  stage?: string;
  stage_label?: string;
  progress_pct?: number;
  started_at?: string | null;
  completed_at?: string | null;
  pages_total?: number;
  pages_selected?: number;
  batches_done?: number;
  batches_total?: number;
  estimated_total_seconds?: number;
  duration_seconds?: number;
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
  comparison_status?: NonMotorComparisonStatus;
  notes: string;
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
  total_pages?: number;
  pages_scanned?: number;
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

export interface NonMotorChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  citations: NonMotorCitation[];
  created_at: string | null;
}

export interface NonMotorSessionDetail {
  id: string;
  title: string;
  policy_class: string | null;
  status: "draft" | "in_progress" | "completed" | "archived";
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
    subtitle: "Current active policy",
    accentBar: "bg-[var(--rl-black)]",
    pillClass: "bg-[var(--rl-black)]/8 text-[var(--rl-text-strong)] border-[var(--rl-border)]",
  },
  renewal_quotation: {
    step: "02",
    label: "Renewal Quote",
    shortLabel: "Quote",
    subtitle: "Proposed renewal terms",
    accentBar: "bg-[var(--rl-red)]",
    pillClass: "bg-[var(--rl-red-light)] text-[var(--rl-red)] border-[var(--rl-red)]/25",
  },
  renewal_policy: {
    step: "03",
    label: "Renewal Policy",
    shortLabel: "Renewal",
    subtitle: "Final issued policy",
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
  { key: "side_by_side", shortLabel: "Side-by-Side", name: "Side-by-Side Cards", tagline: "Compare all 3 documents column by column" },
  { key: "table", shortLabel: "Table View", name: "Comparison Table", tagline: "Spreadsheet comparison with Changes Only filter" },
  { key: "changes", shortLabel: "Changes Only", name: "Changes & Risks", tagline: "Focused Before -> After summary of what changed" },
  { key: "reader", shortLabel: "Document Reader", name: "Single Document Reader", tagline: "Read one policy in detail alongside its PDF" },
  { key: "brief", shortLabel: "Executive Brief", name: "Executive Summary", tagline: "One-page broker summary, action checklist & client draft" },
];

export const POLICY_CLASS_PRESETS: string[] = [
  "Fire & Property",
  "Public Liability",
  "Contractors All Risks",
  "Burglary & Money",
  "Group PA / Medical",
  "Marine & Transit",
  "General Commercial",
];
