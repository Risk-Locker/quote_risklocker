export type StudioSectionKind =
  | "scalar_fields"
  | "itemized_table"
  | "perils_clauses"
  | "excesses"
  | "financials"
  | "endorsements";

export type StudioValueType =
  | "text"
  | "money"
  | "date_period"
  | "percentage"
  | "address"
  | "list"
  | "clauses_perils";

export type StudioCompareMode =
  | "semantic"
  | "money_delta"
  | "period_continuity"
  | "address"
  | "party"
  | "expected_diff"
  | "exact"
  | "info_only";

export type StudioPatternType = "layout_map" | "field_hint" | "clause_alias" | "correction_example";
export type StudioPatternStatus = "pending_review" | "approved" | "rejected";

export interface StudioTemplateRow {
  id: string;
  section_id: string;
  field_key: string;
  label: string;
  value_type: StudioValueType;
  is_must_check: boolean;
  compare_mode: StudioCompareMode;
  hide_when_empty: boolean;
  ai_extraction_hint: string;
  display_order: number;
  is_system: boolean;
  is_active: boolean;
}

export interface StudioTemplateSection {
  id: string;
  class_id: string;
  slug: string;
  title: string;
  section_kind: StudioSectionKind;
  display_order: number;
  default_collapsed: boolean;
  is_active: boolean;
  rows: StudioTemplateRow[];
}

export interface StudioInsuranceClass {
  id: string;
  slug: string;
  name: string;
  category_group: string;
  description: string;
  detection_hints: string[];
  is_active: boolean;
  display_order: number;
  sections: StudioTemplateSection[];
}

export interface StudioClauseRule {
  id: string;
  class_id: string | null;
  class_slug: string | null;
  class_name: string;
  insurer_slug: string | null;
  code: string;
  normalized_code: string;
  aliases: string[];
  title: string;
  charge_type: "chargeable" | "free" | "warranty" | "exclusion";
  match_base_prefix: boolean;
  notes: string;
  is_active: boolean;
}

export interface StudioInsurerProfile {
  id: string;
  slug: string;
  name: string;
  aliases: string[];
  producer_hints: string[];
  layout_notes: string;
  is_active: boolean;
}

export interface StudioLearnedPattern {
  id: string;
  insurer_profile_id: string | null;
  insurer_name: string;
  class_id: string | null;
  class_name: string;
  producer_signature: string;
  pattern_type: StudioPatternType;
  field_key: string | null;
  title: string;
  instruction: string;
  sample_evidence: Record<string, unknown>;
  status: StudioPatternStatus;
  created_by_email: string | null;
  approved_by_email: string | null;
}

export interface StudioBootstrapPayload {
  classes: StudioInsuranceClass[];
  clause_rules: StudioClauseRule[];
  insurer_profiles: StudioInsurerProfile[];
  learned_patterns: StudioLearnedPattern[];
}
