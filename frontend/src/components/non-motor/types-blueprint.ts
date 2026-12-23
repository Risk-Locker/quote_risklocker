import type { NonMotorNormBox, NonMotorSlotKey } from "./types-extraction";

export type NonMotorCellMarkerState =
  | "baseline"
  | "match"
  | "mismatch"
  | "missing"
  | "review"
  | "added"
  | "expected_diff"
  | "info"
  | "empty";

export interface NonMotorBlueprintClassOption {
  id: string;
  slug: string;
  name: string;
  category_group?: string;
}

export interface NonMotorRowOverride {
  hidden?: boolean;
  kept?: boolean;
  fixed_values?: Partial<Record<NonMotorSlotKey, string | null>>;
  note?: string | null;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface NonMotorBlueprintRow {
  row_id?: string | null;
  section_id?: string | null;
  ai_extraction_hint?: string;
  field_key: string;
  label: string;
  value_type: string;
  is_must_check: boolean;
  compare_mode: string;
  hide_when_empty: boolean;
  values: Record<NonMotorSlotKey, string | null>;
  provenance: Partial<
    Record<
      NonMotorSlotKey,
      {
        page_number?: number | null;
        evidence_quote?: string | null;
        verification?: string | null;
        boxes?: NonMotorNormBox[] | null;
        manual_override?: boolean;
      }
    >
  >;
  cell_statuses: Record<NonMotorSlotKey, NonMotorCellMarkerState>;
  cell_reasons: Partial<Record<NonMotorSlotKey, string | null>>;
  delta_by_slot: Partial<Record<NonMotorSlotKey, string | null>>;
  status: string;
  auto_hidden: boolean;
  is_hidden: boolean;
  user_hidden: boolean;
  user_resolution?: "kept" | "fixed" | null;
  override_note?: string | null;
}

export interface NonMotorPdfLocateBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface NonMotorPdfLocateResult {
  page: number;
  total_pages: number;
  match_kind: "exact" | "fallback" | "partial" | "page_only";
  query_used: string;
  boxes: NonMotorPdfLocateBox[];
  all_matches: Array<{ page: number; count: number; first_y: number }>;
}

export interface NonMotorPdfOccurrence {
  page: number;
  snippet: string;
  exact?: boolean;
}

export interface NonMotorAmendmentIssue {
  id: string;
  category: string;
  severity: "critical" | "warning" | "info";
  field: string;
  found: string;
  expected: string;
  delta?: string | null;
  occurrences: NonMotorPdfOccurrence[];
  occurrence_count: number;
}

export interface NonMotorAmendmentReport {
  session_id: string;
  pair: string;
  base_slot: NonMotorSlotKey;
  target_slot: NonMotorSlotKey;
  pdf_scanned: boolean;
  total_pages?: number;
  issue_count: number;
  matched_count: number;
  issues: NonMotorAmendmentIssue[];
  notepad_text: string;
  email_text: string;
  tsv_text: string;
}

export interface NonMotorGreenLightSummary {
  required_total: number;
  required_green: number;
  mismatch_count: number;
  missing_count: number;
  review_count: number;
  attention_count: number;
  attention_keys: string[];
  attention_labels: string[];
  ready_to_send: boolean;
  awaiting_renewal_doc: boolean;
  missing_master_key?: boolean;
}

export interface NonMotorBlueprintSection {
  section_id?: string | null;
  slug: string;
  title: string;
  section_kind: string;
  default_collapsed: boolean;
  class_slug: string;
  diff_count: number;
  rows: NonMotorBlueprintRow[];
}
