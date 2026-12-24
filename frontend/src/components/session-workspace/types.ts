import type { SubagentAssignmentState } from "@/components/subagents/types";

export type ScalarDecision = "confirm" | "edit" | "clear" | "keep_check_needed";

export type WorkspaceField = {
  value?: string | null;
  detected_value?: string | null;
  status: string;
  message?: string;
  source?: string | null;
  base_date?: string | null;
  decision?: { decision: ScalarDecision } | null;
};

export type GenerationBlocker = { code: string; path: string; message: string };

export type BenefitCardSummary = {
  card_key: string;
  selection_id: string | null;
  offering_id: string;
  offering_key: string;
  concept_id: string;
  concept_key: string;
  label: string;
  description?: string | null;
  value: string;
  cost_status: string | null;
  branch_key?: string | null;
  asset_id?: string | null;
  asset_url?: string | null;
  is_detected?: boolean;
  is_custom?: boolean;
  group_id?: string | null;
  sort_order?: number;
  typed_value?: Record<string, unknown> | null;
  hide_coverage?: boolean;
  has_manual_value_override?: boolean;
  is_extra?: boolean;
  price?: { amount?: number | string; currency?: string } | null;
  optional_price?: { amount?: number | string; currency?: string } | null;
  initial_price?: { amount?: number | string; currency?: string } | null;
  detected_cost?: string | number | null;
  detected_limit?: string | number | null;
  value_source?: "detected" | "auto_calc" | "manual" | null;
  auto_calc_detail?: string | null;
  icon_hint?: string | null;
  is_upgrade_edge?: boolean;
  is_bundle?: boolean;
  has_plan_tiers?: boolean;
  is_bundle_effect?: boolean;
  is_bundle_preview?: boolean;
  bundle_id?: string | null;
  bundle_name?: string | null;
  parent_bundle_id?: string | null;
  parent_bundle_tier_id?: string | null;
  parent_bundle_name?: string | null;
  parent_offering_id?: string | null;
  parent_concept_id?: string | null;
  selected_bundle_tier_id?: string | null;
  selected_bundle_tier_label?: string | null;
  available_bundle_tiers?: Array<{
    id: string;
    tier_key: string;
    label: string;
    display_title?: string | null;
    display_description?: string | null;
    is_default_fallback?: boolean;
    effects?: Array<{
      target_concept_id: string;
      effect_type: string;
      display_title?: string | null;
      display_value?: string | null;
      display_description?: string | null;
      icon_hint?: string | null;
    }>;
  }>;
  plan_tier_uncertain?: boolean;
  needs_review_reason?: string | null;
  bundle_parent_selection_id?: string | null;
  bundle_parent_label?: string | null;
};


export type WorkspaceCapabilities = {
  can_edit_fields: boolean;
  can_edit_selections: boolean;
  can_edit_layout: boolean;
  can_generate: boolean;
  can_manage_catalogs: boolean;
  can_manage_templates: boolean;
  can_manage_assets: boolean;
  can_view_all_records: boolean;
  can_manage_users: boolean;
  can_manage_security: boolean;
  can_view_audit: boolean;
  can_manage_ip_controls: boolean;
  can_transfer_primary_admin: boolean;
};

export type WorkspaceSnapshot = {
  session_id: string;
  draft_id: string;
  uploaded_file_id: string;
  revision: number;
  status: string;
  tenure_id?: string | null;
  tenure_stage?: string | null;
  tenure_checked_at?: string | null;
  tenure_checked_by?: string | null;
  tenure_checked_session_id?: string | null;
  session_checked_at?: string | null;
  session_checked_by?: string | null;
  is_session_checked?: boolean;
  is_auto_checked_by_policy?: boolean;
  document_type?: "quotation" | "covernote" | string;
  is_referred_case?: boolean;
  is_test?: boolean;
  subagent?: SubagentAssignmentState | null;
  discount_summary?: {
    motor_discount_pct: string;
    pct_discount_amount: string;
    flat_discount_amount: string;
    effective_discount: string;
    gross_motor_premium: string;
    net_motor_premium: string;
  };
  created_by?: string | null;
  created_by_email?: string | null;
  created_at?: string | null;
  last_edited_by?: string | null;
  last_edited_by_email?: string | null;
  last_edited_at?: string | null;
  fields: Record<string, WorkspaceField>;
  benefits: Array<Record<string, unknown> & { id: string; selection_key: string; label?: string | null; state: string; cost_status: string }>;
  benefit_cards: {
    current_benefits: BenefitCardSummary[];
    available_addons: BenefitCardSummary[];
    groups?: Array<{ plan_id: string; plan_key: string; plan_label: string; cards: BenefitCardSummary[] }>;
  };
  extras: Array<{
    selection_id: string;
    label: string;
    price?: { amount?: number | string; currency?: string };
    sort_order?: number;
    included_in_premium?: boolean;
    unapplied_amount?: string;
  }>;
  total_premium_adjusted: string;
  packs: Array<{
    package_id: string;
    package_key: string;
    name: string;
    plans: Array<{
      plan_id: string;
      plan_key: string;
      name: string;
      sort_order: number;
      members: Array<{ offering_id: string; label: string; typed_value_override?: Record<string, unknown> | null }>;
    }>;
  }>;
  package_tiers: Array<{
    package_id: string;
    package_key: string;
    name: string;
    sort_order: number;
    catalog_id: string;
    catalog_revision_id: string;
    defaults_count: number;
    addons_count: number;
    is_current: boolean;
  }>;
  source_lines: Array<Record<string, unknown> & {
    source_line_id: string;
    raw_label: string;
    disposition: string;
    candidate_mappings: Array<{ concept_id: string; label: string; matched_alias: string }>;
    extracted_value: Record<string, unknown> | null;
  }>;
  pinned: Record<string, string | null>;
  pinned_names: { company_name: string | null; product_name: string | null; tier_name: string | null; package_name?: string | null };
  quotation_ref?: string | null;
  display_options?: Record<string, boolean> | null;
  hierarchy?: {
    company_name?: string | null;
    product_name?: string | null;
    vehicle_category?: string | null;
    segment?: string | null;
    coverage_type?: string | null;
    car_model?: string | null;
  };
  catalog: {
    defaults: Array<{ offering_id: string; label: string; value: string }>;
    addons: Array<{ offering_id: string; label: string; value: string }>;
  };
  template: { id: string; revision_id: string; revision_number: number; config_hash: string } | null;
  layout_override: Record<string, unknown> | null;
  layout_binding: { template_id: string | null; template_revision_id: string | null; base_hash: string | null };
  generation_blockers: GenerationBlocker[];
  versions: Array<{ id: string; version_number: number; draft_revision: number; stale: boolean; generated_at: string }>;
  extracted_benefits_section?: {
    detected_package?: { name: string; matching_package_id: string | null; is_active_tier: boolean };
    total_optional_cover_amount?: string;
    extras?: Array<{
      id: string;
      label: string;
      raw_text: string;
      coverage_limit?: string;
      cost?: string;
      is_optional_cover?: boolean;
      concept_key?: string;
      concept_id?: string | null;
      is_applied?: boolean;
      selection_id?: string | null;
      source?: string;
    }>;
    detected_packs?: Array<{ package_name: string; plan_name?: string; raw_text?: string }>;
  };
  capabilities: WorkspaceCapabilities;
};

export type WorkspaceOperation = Record<string, unknown> & { op: string };

export type MutationState = {
  dirty: boolean;
  dirtyPaths: string[];
  saving: boolean;
  saveError: string | null;
  lastSavedAt: string | null;
};
