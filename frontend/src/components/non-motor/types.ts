export * from "./types-extraction";
export * from "./types-constants";
export * from "./types-blueprint";

import type {
  NonMotorBlueprintClassOption,
  NonMotorBlueprintSection,
  NonMotorGreenLightSummary,
  NonMotorPdfLocateBox,
  NonMotorRowOverride,
} from "./types-blueprint";

import type {
  NonMotorCheckPair,
  NonMotorComparisonStatus,
  NonMotorExtractedPayload,
  NonMotorExtractionStatus,
  NonMotorFleetCallLog,
  NonMotorIssueSortMode,
  NonMotorLayoutVariant,
  NonMotorMatrixDisplayMode,
  NonMotorPageLogEntry,
  NonMotorSlotKey,
  NonMotorWorkflowStage,
} from "./types-extraction";

export interface NonMotorPdfInspectOptions {
  query?: string | null;
  fallbackQuery?: string | null;
  label?: string | null;
  tone?: "diff" | "review" | "match" | "info";
  boxes?: NonMotorPdfLocateBox[] | null;
  baselinePage?: number | null;
  baselineQuery?: string | null;
  baselineFallbackQuery?: string | null;
  baselineBoxes?: NonMotorPdfLocateBox[] | null;
  counterparts?: Partial<
    Record<
      NonMotorSlotKey,
      {
        page?: number | null;
        query?: string | null;
        fallbackQuery?: string | null;
        boxes?: NonMotorPdfLocateBox[] | null;
        tone?: "diff" | "review" | "match" | "info";
      }
    >
  >;
}

export interface NonMotorPairViewSummary {
  base_slot: NonMotorSlotKey;
  target_slot: NonMotorSlotKey;
  mismatch_count: number;
  material_diff_count?: number;
  must_check_rows: NonMotorMustCheckRow[];
  field_diffs: Array<{
    key?: string;
    section: string;
    label: string;
    base_value: string | null;
    target_value: string | null;
    changed: boolean;
    expected_to_differ?: boolean;
    is_material?: boolean;
    semantic_verdict?: string;
    semantic_reason?: string;
  }>;
  property_item_diffs: NonMotorPropertyItemDiff[];
  peril_diffs: NonMotorPerilDiffRow[];
}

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
  skipped_boilerplate_pages?: Array<{
    page_number: number;
    page_type?: string;
    reason?: string;
    brief_label: string;
    has_deal_specific_data?: boolean;
  }>;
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
  revision_number?: number;
  delete_reason?: string;
  extraction_status: NonMotorExtractionStatus;
  updated_at: string | null;
}

export interface NonMotorPicOption {
  id: string;
  name: string;
  email: string;
  portal_role: string;
}

export interface NonMotorSessionListItem {
  id: string;
  title: string;
  policy_class: string | null;
  class_ids?: string[];
  client_id?: string | null;
  program_id?: string | null;
  cycle_year?: number | null;
  is_historical_archive?: boolean;
  archive_reason?: "expired_past_year" | "superseded_by_renewal" | "manual_archive" | null;
  archived_at?: string | null;
  final_locked_at?: string | null;
  final_locked_by?: string | null;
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
  interested_parties?: string | null;
  risk_locations_count?: number;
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
  urgency?: "expired" | "urgent_30" | "issue_window_60" | "prepare_90" | "healthy" | "archived" | "unknown";
  urgency_label?: string;
  previous_session_id?: string | null;
  next_session_id?: string | null;
  assigned_pic_user_id?: string | null;
  assigned_pic_name?: string | null;
  created_by_email: string | null;
  created_at: string | null;
  updated_at: string | null;
  uploaded_count: number;
  ready_count: number;
  slots: Record<NonMotorSlotKey, NonMotorSlotSummary | null>;
}

export interface NonMotorExtractionMeta {
  schema_version?: string;
  extracted_at?: string;
  duration_seconds?: number;
  sec_per_batch?: number;
  total_pages?: number;
  pages_scanned?: number;
  operative_pages?: number[];
  pages_skipped_boilerplate?: number;
  skipped_boilerplate_pages?: Array<{
    page_number: number;
    page_type?: string;
    reason?: string;
    brief_label: string;
    has_deal_specific_data?: boolean;
  }>;
  page_logs?: NonMotorPageLogEntry[];
  fleet_calls?: NonMotorFleetCallLog[];
  triage_bypassed?: boolean;
  batches_processed?: number;
  models_used?: string[];
  total_tokens?: number;
  math_verified?: boolean;
  progress?: NonMotorProgressMeta;
  placement?: {
    reason?: string;
    detected_role?: string;
    period_end?: string | null;
    is_scanned?: boolean;
  };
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
  revision_number?: number;
  delete_reason?: string;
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
  key?: string;
  section: "overview" | "risk" | "pricing";
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  changed: boolean;
  expected_to_differ?: boolean;
  is_material?: boolean;
  semantic_verdict?: string;
  semantic_reason?: string;
}

export interface NonMotorMustCheckRow {
  key: string;
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  status: "match" | "mismatch" | "changed" | "critical" | "review" | "baseline" | "pending";
  delta_text?: string | null;
  delta_by_slot?: Partial<Record<NonMotorSlotKey, string | null>>;
  period_continuity_by_slot?: Partial<Record<NonMotorSlotKey, { text: string | null; is_mismatch: boolean }>>;
  semantic_verdict?: "equivalent" | "minor_wording" | "material_diff" | "expected_diff";
  semantic_reason?: string;
}

export interface NonMotorPropertyItemDiff {
  key: string;
  item_no: string;
  title: string;
  values: Record<NonMotorSlotKey, string | null>;
  descriptions: Record<NonMotorSlotKey, string | null>;
  status: "match" | "changed" | "baseline";
  semantic_verdict?: string;
  semantic_reason?: string;
  is_hidden?: boolean;
  user_hidden?: boolean;
  user_resolution?: "kept" | "fixed" | null;
  override_note?: string | null;
}

export interface NonMotorPerilDiffRow {
  key: string;
  canonical_code?: string | null;
  title: string;
  charge_type: "chargeable" | "free" | "warranty" | "exclusion";
  values: Record<NonMotorSlotKey, string | null>;
  status: "match" | "changed" | "critical" | "baseline" | "dropped" | "added";
  severity?: string;
  semantic_verdict?: string;
  semantic_reason?: string;
  merged_keys?: string[];
  is_hidden?: boolean;
  user_hidden?: boolean;
  user_resolution?: "kept" | "fixed" | null;
  override_note?: string | null;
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
  category?: string;
  title: string;
  found_in_target?: string | null;
  expected_from_baseline?: string | null;
  detail: string;
  impact?: string;
  target_label?: string | null;
  citations?: NonMotorCitation[];
}

export interface NonMotorAlignedRow {
  key?: string;
  section: "overview" | "risk" | "coverage" | "pricing" | "terms";
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  status: "match" | "unchanged" | "changed" | "critical" | "risk" | "improved" | "not_found" | "info";
  delta_text?: string | null;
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
  policy_class_detected?: string | null;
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
  class_ids?: string[];
  client_id?: string | null;
  program_id?: string | null;
  cycle_year?: number | null;
  is_historical_archive?: boolean;
  archive_reason?: "expired_past_year" | "superseded_by_renewal" | "manual_archive" | null;
  archived_at?: string | null;
  row_overrides?: Record<string, NonMotorRowOverride>;
  final_locked_at?: string | null;
  final_locked_by?: string | null;
  available_classes?: NonMotorBlueprintClassOption[];
  status: "draft" | "in_progress" | "completed" | "archived";
  workflow_stage: NonMotorWorkflowStage;
  comparison_status?: NonMotorComparisonStatus;
  comparison_error?: string | null;
  comparison_payload?: NonMotorAiComparison | Record<string, never>;
  comparison_meta?: {
    compared_at?: string;
    duration_seconds?: number;
    slots_compared?: NonMotorSlotKey[];
    native_pdf_attached?: boolean;
    models_used?: string[];
    total_tokens?: number;
    fleet_calls?: NonMotorFleetCallLog[];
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
  interested_parties?: string | null;
  risk_locations_count?: number;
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
  urgency?: "expired" | "urgent_30" | "issue_window_60" | "prepare_90" | "healthy" | "archived" | "unknown";
  urgency_label?: string;
  quote_verified_by?: string | null;
  quote_verified_at?: string | null;
  policy_verified_by?: string | null;
  policy_verified_at?: string | null;
  previous_session_id?: string | null;
  next_session_id?: string | null;
  assigned_pic_user_id?: string | null;
  assigned_pic_name?: string | null;
  open_warnings?: NonMotorVerificationWarning[];
  created_by_email: string | null;
  created_at: string | null;
  updated_at: string | null;
  uploaded_count: number;
  ready_count: number;
  documents: Record<NonMotorSlotKey, NonMotorDocumentDetail | null>;
  comparison_summary?: NonMotorComparisonSummary;
}

export interface NonMotorComparisonSummary {
  available: boolean;
  base_slot?: NonMotorSlotKey;
  ready_slots: NonMotorSlotKey[];
  metrics: NonMotorComparisonMetric[];
  field_diffs?: NonMotorFieldDiffRow[];
  must_check_rows?: NonMotorMustCheckRow[];
  property_item_diffs?: NonMotorPropertyItemDiff[];
  peril_diffs?: NonMotorPerilDiffRow[];
  quote_input_sheet?: string;
  ai_comparison?: NonMotorAiComparison | null;
  period_continuity_by_slot?: Partial<Record<NonMotorSlotKey, { text: string | null; is_mismatch: boolean }>>;
  blueprint_sections?: NonMotorBlueprintSection[];
  blueprint_classes?: Array<{ id: string; slug: string; name: string }>;
  green_light_summary?: NonMotorGreenLightSummary;
  material_diff_count?: number;
  critical_alert_count?: number;
  minor_wording_count?: number;
  issue_counts?: {
    material_diff_count: number;
    critical_alert_count: number;
    minor_wording_count: number;
    structured_material_count: number;
    ai_findings_count?: number;
  };
  pair_views?: Partial<Record<"existing_vs_quote" | "existing_vs_policy" | "quote_vs_policy", NonMotorPairViewSummary>>;
}

export interface WorkspaceLayoutProps {
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  matrixDisplayMode: NonMotorMatrixDisplayMode;
  checkPair: NonMotorCheckPair;
  issueSortMode: NonMotorIssueSortMode;
  visibleSlots: NonMotorSlotKey[];
  sectionCollapsed: Record<string, boolean>;
  uploadingSlot: NonMotorSlotKey | null;
  smartUploading?: boolean;
  swappingSlot?: NonMotorSlotKey | null;
  extractingSlot: NonMotorSlotKey | null;
  extractingAll?: boolean;
  cancellingSlot?: NonMotorSlotKey | null;
  cancellingAll?: boolean;
  removingSlot: NonMotorSlotKey | null;
  runningCompare: boolean;
  verifyingStage?: boolean;
  inspectedSlot: NonMotorSlotKey;
  focusedLabel: string | null;
  scrollTargetKey?: string | null;
  scrollTargetNonce?: number;
  collapseAllNonce?: number;
  allCollapsed?: boolean;
  onSetMatrixDisplayMode: (mode: NonMotorMatrixDisplayMode) => void;
  onSetCheckPair: (pair: NonMotorCheckPair) => void;
  onSetIssueSortMode: (mode: NonMotorIssueSortMode) => void;
  onFocusLabel: (label: string | null) => void;
  onToggleSection: (key: string) => void;
  onToggleSlot: (slot: NonMotorSlotKey) => void;
  onUploadFile: (slot: NonMotorSlotKey, file: File) => void;
  onSmartUploadFiles?: (files: File[]) => void;
  onSwapSlot?: (fromSlot: NonMotorSlotKey, toSlot: NonMotorSlotKey) => void;
  onTriggerExtract: (slot: NonMotorSlotKey, options?: { skipTriage?: boolean }) => void;
  onTriggerExtractAll?: (options?: { skipTriage?: boolean; onlyUnextracted?: boolean }) => void;
  onCancelExtract?: (slot: NonMotorSlotKey) => void;
  onCancelAll?: () => void;
  onRemoveDocument: (slot: NonMotorSlotKey) => void;
  onRunCompare: () => void;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
  onVerifyStage?: (stage: NonMotorWorkflowStage | "reactivate", options?: { autoChainNextRenewal?: boolean }) => void;
  onChainNextRenewal?: () => void;
  onResolveWarning?: (warningId: string, action: "dismiss" | "keep_separate_ref" | "resolve", overridePolicyNo?: string) => void;
  onDeleteSession?: () => void;
  onCopyQuoteInputSheet?: () => void;
  onPatchRowOverride?: (payload: {
    row_key: string;
    hidden?: boolean;
    kept?: boolean;
    fixed_values?: Partial<Record<NonMotorSlotKey, string | null>>;
  note?: string | null;
  clear?: boolean;
  save_as_studio_hint?: boolean;
  hint_instruction?: string | null;
  auto_learn?: boolean;
}) => Promise<boolean>;
  onUpdateSessionClasses?: (classIds: string[]) => Promise<boolean>;
  onToggleLock?: (locked: boolean) => Promise<boolean>;
  onSaveDiscoveredClass?: (className?: string) => Promise<boolean>;
  mutatingOverride?: boolean;
}
export interface NonMotorChatCitation { slot: NonMotorSlotKey; page_number: number; label?: string; }
export interface NonMotorChatMessage { id: string; session_id: string; role: "user" | "assistant"; content: string; citations: NonMotorChatCitation[]; created_at: string | null; }
export interface NonMotorClauseRule {
  id: string; code: string; normalized_code: string; aliases: string[]; title: string;
  charge_type: "chargeable" | "free" | "warranty" | "exclusion";
  match_base_prefix: boolean; notes: string; is_active: boolean;
}
export interface NonMotorSettingsPayload {
  settings: { renewal_thresholds: { prepare_days: number; issue_window_days: number; urgent_days: number; }; must_check_policy: { strict_char_diff_fields: string[]; }; };
  clause_rules: NonMotorClauseRule[];
  ai_engine: NonMotorAiEngineStatus;
}
