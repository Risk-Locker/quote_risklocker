/**
 * Canonical benefit and catalog domain type definitions for Risklocker v7.
 */

export type AssetSummary = {
  id: string;
  label: string;
  asset_kind: string;
  status: string;
  url: string;
};

export type BettermentPolicyRule = {
  auto_waive_without_peril: boolean;
  allow_addon_purchase: boolean;
  free_exemption_years: number;
  max_waiver_years: number;
  default_display?: string | null;
  free_display?: string | null;
};

export type CompanySummary = {
  id: string;
  name: string;
  slug?: string | null;
  revision: number;
  status: string;
  policy_rules?: { betterment?: Partial<BettermentPolicyRule>; [key: string]: unknown } | null;
  betterment_rule?: BettermentPolicyRule | null;
  logo?: AssetSummary | null;
};

export type ProductSummary = {
  id: string;
  company_id: string;
  product_key: string;
  name: string;
  channel?: string | null;
  revision: number;
  status: string;
};

export type TierSummary = {
  id: string;
  product_id: string;
  tier_key: string;
  name: string;
  sort_order: number;
  revision: number;
  status: string;
};

export type CatalogRevisionSummary = {
  id: string;
  revision_number: number;
  state: string;
  content_hash: string;
  published_at?: string | null;
};

export type PackageSummary = {
  id: string;
  package_key: string;
  name: string;
  package_kind: string;
  sort_order: number;
  revision?: number;
  status?: string;
};

export type CatalogSummary = {
  id: string;
  company_id: string;
  product_id?: string | null;
  tier_id?: string | null;
  package_id?: string | null;
  package?: PackageSummary | null;
  segment_id?: string | null;
  vehicle_category_id?: string | null;
  vehicle_subcategory_id?: string | null;
  coverage_type_id?: string | null;
  engine_type?: "ice" | "ev" | string | null;
  name: string;
  revision: number;
  status: string;
  revisions: CatalogRevisionSummary[];
};

export type HierarchyItem = {
  id: string;
  key: string;
  name: string;
  sort_order: number;
  status: string;
};

export type ConceptSummary = {
  id: string;
  concept_key: string;
  label: string;
  category?: "default" | "addon";
  variants?: string[];
  sort_order?: number;
  value_schema: { type?: string; category?: string; variants?: string[] };
  display_template: string;
  required_variables: string[];
  description?: string | null;
  default_asset?: AssetSummary | null;
  status: string;
};

export type OfferingSummary = {
  id: string;
  catalog_revision_id: string;
  offering_key: string;
  concept_id: string;
  offering_kind: string;
  applies_to_type?: string | null;
  applies_to_id?: string | null;
  role?: string | null;
  label_override?: string | null;
  description_override?: string | null;
  display_value?: string | null;
  typed_value?: { type?: string; display_text?: string; [key: string]: unknown } | null;
  optional_price?: { type?: string; value?: number; amount?: string | number; currency?: string; display_text?: string; formula?: string; [key: string]: unknown } | null;
  source_document_id?: string | null;
  source_citation: Record<string, unknown>;
  source_aliases: string[];
  presentation_facet_ids: string[];
  sort_order: number;
  status: string;
  concept?: ConceptSummary | null;
};

export type PackageEntity = {
  id: string;
  catalog_revision_id: string;
  package_key: string;
  name: string;
  package_kind: string;
  sort_order: number;
  revision: number;
  status: string;
};

export type BenefitProfile = {
  id: string;
  name: string;
  version_number: number;
  is_active: boolean;
  status: "active" | "draft" | "archived" | string;
  notes?: string | null;
  configs_count?: number;
  conditions_count?: number;
  bundles_count?: number;
  created_at?: string | null;
  updated_at?: string | null;
};

export type CompanyBenefitProfile = BenefitProfile;

export type CompanyBenefitConfig = {
  id?: string;
  company_id: string;
  profile_id?: string;
  concept_id: string;
  is_enabled: boolean;
  baseline_description?: string | null;
  baseline_cost?: string | null;
  concept?: ConceptSummary | null;
};

export type CompanyBenefitCondition = {
  id: string;
  company_id: string;
  profile_id?: string;
  name: string;
  trigger_concept_id: string;
  trigger_plan_filter?: string | null;
  target_concept_id: string;
  action_type?: "promote_to_addon" | "replace_description" | "hide_target";
  replacement_description: string;
  replacement_title?: string | null;
  replacement_value?: string | null;
  is_active: boolean;
  sort_order?: number;
  trigger_concept?: ConceptSummary | null;
  target_concept?: ConceptSummary | null;
};

export type CompanyBenefitBundleEffect = {
  id?: string;
  tier_id?: string;
  target_concept_id: string;
  effect_type: "upgrade_to_box2" | "add_to_box2" | "hide_from_box1";
  display_title?: string | null;
  display_value?: string | null;
  display_description?: string | null;
  icon_hint?: string | null;
  comparison_value?: string | null;
  show_unchecked_in_box2?: boolean;
  sort_order?: number;
};

export type CompanyBenefitBundleTier = {
  id?: string;
  bundle_id?: string;
  tier_key?: string;
  label: string;
  display_title?: string | null;
  display_description?: string | null;
  match_tokens: string[];
  is_default_fallback: boolean;
  sort_order?: number;
  effects: CompanyBenefitBundleEffect[];
};

export type CompanyBenefitBundle = {
  id: string;
  company_id: string;
  profile_id?: string | null;
  bundle_key: string;
  name: string;
  primary_concept_id: string;
  trigger_concept_ids: string[];
  match_aliases: string[];
  catalog_scope?: string | null;
  force_box2: boolean;
  has_plan_tiers: boolean;
  is_active: boolean;
  sort_order?: number;
  tiers: CompanyBenefitBundleTier[];
};

export type CompanyWorkspaceData = {
  company: CompanySummary;
  products: ProductSummary[];
  tiers: TierSummary[];
  catalogs: CatalogSummary[];
};

export type CatalogWorkspaceData = {
  catalog: CatalogSummary;
  active_revision: { id: string; revision_number: number; state: string; content_hash: string };
  offerings: OfferingSummary[];
  packages: PackageEntity[];
  relations: Array<Record<string, unknown>>;
  plans: Array<Record<string, unknown>>;
  plan_items: Array<Record<string, unknown>>;
};
