export type IntakeBatchStatus = "staging" | "processing" | "needs_review" | "completed" | "cancelled";

export type IntakeItemStatus =
  | "queued"
  | "duplicate_skipped"
  | "classifying"
  | "auto_routed"
  | "needs_verification"
  | "rejected_non_scope"
  | "failed";

export type IntakeDocRole =
  | "past_policy"
  | "active_existing_policy"
  | "renewal_quote"
  | "issued_renewal_policy"
  | "endorsement"
  | "receipt_or_invoice"
  | "misfiled_motor"
  | "unknown";

export interface IntakeItemRecord {
  id: string;
  batch_id: string;
  original_filename: string;
  sha256: string;
  file_size_bytes: number;
  page_count: number;
  has_pdf?: boolean;
  tenure_label?: string | null;
  item_status: IntakeItemStatus;
  detected_doc_role: IntakeDocRole;
  detected_insured_name: string | null;
  detected_policy_no: string | null;
  detected_insurer_name: string | null;
  detected_class_slug: string | null;
  detected_period_from: string | null;
  detected_period_to: string | null;
  match_confidence: "high" | "medium" | "low";
  match_reason: string;
  matched_client_id: string | null;
  matched_program_id: string | null;
  matched_session_id: string | null;
  target_slot: string | null;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface IntakeItemEditPayload {
  detected_insured_name: string | null;
  detected_policy_no: string | null;
  detected_insurer_name: string | null;
  detected_class_slug: string | null;
  detected_period_from: string | null;
  detected_period_to: string | null;
  detected_doc_role: IntakeDocRole;
  target_slot: string;
}

export interface IntakeBatchRecord {
  id: string;
  label: string;
  archive_fast_mode: boolean;
  status: IntakeBatchStatus;
  total_files: number;
  duplicate_count: number;
  processed_count: number;
  needs_review_count: number;
  archive_routed_count: number;
  active_routed_count: number;
  rejected_count: number;
  created_by_email: string | null;
  created_at: string | null;
  updated_at: string | null;
  completed_at: string | null;
  items?: IntakeItemRecord[];
}

export const INTAKE_ROLE_LABELS: Record<IntakeDocRole, string> = {
  past_policy: "Past Policy (Archive)",
  active_existing_policy: "Active Policy",
  renewal_quote: "Renewal Quote",
  issued_renewal_policy: "Issued Renewal Policy",
  endorsement: "Endorsement",
  receipt_or_invoice: "Receipt / Invoice",
  misfiled_motor: "Motor PDF (Wrong Portal)",
  unknown: "Needs Review",
};

export const INTAKE_SLOT_LABELS: Record<string, string> = {
  existing_policy: "01 Master",
  renewal_quotation: "02 Quote",
  renewal_policy: "03 Renewal",
};

export const INTAKE_STATUS_LABELS: Record<IntakeItemStatus, string> = {
  queued: "Waiting",
  duplicate_skipped: "Duplicate Skipped",
  classifying: "Reading…",
  auto_routed: "Confirmed in Ledger",
  needs_verification: "Ready to Confirm",
  rejected_non_scope: "Not Non-Motor",
  failed: "Could Not Read",
};

export const INTAKE_BATCH_STATUS_LABELS: Record<IntakeBatchStatus, string> = {
  staging: "Ready to Read",
  processing: "Reading PDFs…",
  needs_review: "Waiting for Confirmation",
  completed: "Confirmed in Ledger",
  cancelled: "Stopped",
};
