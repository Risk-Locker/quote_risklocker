export type TeaserQuoteMode = "single" | "multi";
export type TeaserTemplateScope = "personal" | "team";
export type TeaserTemplateQuoteScope = "single" | "multi" | "both";
export type RoadtaxPresetKey = "12m" | "6m" | "max";
export type TeaserPricingPrecision = "exact" | "5cent" | "whole";

export type TeaserOptions = {
  format: "executive_points" | "short_ping" | "conversational" | "value_pitch";
  tone: "friendly" | "professional" | "direct" | "casual";
  audience: "client" | "corporate" | "subagent";
  language: "en" | "bm" | "manglish" | "zh" | "en_bm";
  emoji_level: "none" | "clean" | "expressive";
  roadtax_mode: "auto" | "combined" | "split" | "hide";
  discount_mode: "show_savings" | "net_only";
  include_perils: boolean;
  include_no_perils: boolean;
  include_specs: boolean;
  include_yoy: boolean;
  include_recommendation: boolean;
  cta_mode: "ask_preference" | "ready_confirm" | "pdf_attached" | "none";
  pricing_precision: TeaserPricingPrecision;
  custom_instruction: string;
};

export type BuiltinTeaserStyle = {
  id: TeaserOptions["format"];
  name: string;
  description: string;
  default_options: Partial<TeaserOptions>;
};

export type WhatsAppTeaserTemplate = {
  id: string;
  name: string;
  description: string | null;
  quote_mode: TeaserTemplateQuoteScope;
  scope: TeaserTemplateScope;
  created_by_user_id: string | null;
  is_owner: boolean;
  is_default_single: boolean;
  is_default_multi: boolean;
  render_mode: "deterministic" | "ai_styled" | "hybrid";
  template_body: string;
  entry_block_body: string;
  style_config: Partial<TeaserOptions>;
  example_output: string | null;
  usage_count: number;
  created_at: string | null;
  updated_at: string | null;
};

export type ConfirmedTeaserRecord = {
  tenure_id: string;
  teaser_text: string;
  quote_mode: TeaserQuoteMode;
  selected_entry_ids: string[];
  template_id: string | null;
  builtin_style_id: string | null;
  options_snapshot: Partial<TeaserOptions>;
  pricing_fingerprint: string;
  source_mode: "deterministic" | "ai" | "manual_edit" | "saved_template";
  confirmed_by_user_id: string | null;
  confirmed_by_name: string | null;
  confirmed_at: string | null;
  updated_at: string | null;
  is_stale: boolean;
};

export type TeaserStudioEntry = {
  id: string;
  session_id: string | null;
  company_name: string;
  display_company_name: string;
  is_recommended: boolean;
  sum_insured: number;
  valuation_type: string;
  final_payable: number;
  has_discount: boolean;
  discount_amount: number;
  has_no_perils_option?: boolean;
  no_perils_motor_premium?: number | null;
  no_perils_final_payable?: number | null;
  perils: string[];
};

export type AllowedTeaserToken = {
  token: string;
  scope: "ledger" | "entry";
  label: string;
};

export type TeaserRenderResult = {
  teaser_text: string;
  quote_mode: TeaserQuoteMode;
  selected_entry_ids: string[];
  template_id: string | null;
  builtin_style_id: string | null;
  options: TeaserOptions;
  pricing_fingerprint: string;
  source_mode: "deterministic" | "ai" | "manual_edit" | "saved_template";
  ai_used: boolean;
  ai_fallback_reason: string | null;
  math_verified: boolean;
  math_warnings: string[];
};

export type TeaserStudioState = {
  tenure: {
    id: string;
    vehicle_no: string;
    customer_name: string;
    customer_ic_no?: string;
    vehicle_model: string;
    engine_cc: string;
    coverage_end_date?: string | null;
    insurance_expiry_formatted?: string;
    coverage_period_formatted: string;
    ncd_percentage: number | null;
    fixed_costs_total: number;
    road_tax: number;
    road_tax_12m?: number;
    road_tax_6m?: number;
    runner_fee: number;
    include_road_tax: boolean;
    include_runner_fee: boolean;
  };
  roadtax_presets?: Record<RoadtaxPresetKey, string>;
  whatsapp_contacts: {
    client_name: string;
    client_phone: string | null;
    subagent_name: string | null;
    subagent_whatsapp: string | null;
  };
  entries: TeaserStudioEntry[];
  all_entries_count: number;
  hidden_entries_count: number;
  has_previous_policy: boolean;
  confirmed: ConfirmedTeaserRecord | null;
  builtin_styles: BuiltinTeaserStyle[];
  templates: WhatsAppTeaserTemplate[];
  allowed_tokens: AllowedTeaserToken[];
  resolved_default_template_id: string | null;
  initial_render: TeaserRenderResult;
};

export type CompilePreviewResponse = {
  template_body: string;
  entry_block_body: string;
  style_summary: string;
  used_ai: boolean;
  detected_tokens: string[];
  test_rendered_preview: string;
};
