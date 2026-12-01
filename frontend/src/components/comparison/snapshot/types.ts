export type SnapshotTemplateId = "executive_v1";

export interface SnapshotTemplateMeta {
  id: SnapshotTemplateId;
  name: string;
  description: string;
}

export const SNAPSHOT_TEMPLATES: SnapshotTemplateMeta[] = [
  {
    id: "executive_v1",
    name: "Executive Standard",
    description: "Landscape comparison grid with inline valuation and configurable coverage rows.",
  },
];

export type SnapshotSectionKey =
  | "customer_name"
  | "vehicle_no"
  | "vehicle_summary"
  | "roadtax_runner_fee"
  | "discounts"
  | "coverage_period"
  | "contact_qr"
  | "insurer_logo"
  | "rank_badge"
  | "quote_ref"
  | "insurer_name"
  | "sum_insured"
  | "valuation_badge"
  | "payable_sublabel"
  | "towing"
  | "ncd"
  | "windscreen"
  | "flood_perils"
  | "betterment_waiver"
  | "llp"
  | "llop"
  | "tagline"
  | "footer_banner";

export type SnapshotVisibilityMap = Record<SnapshotSectionKey, boolean>;

export const DEFAULT_SNAPSHOT_VISIBILITY: SnapshotVisibilityMap = {
  customer_name: true,
  vehicle_no: true,
  vehicle_summary: true,
  roadtax_runner_fee: true,
  discounts: true,
  coverage_period: true,
  contact_qr: true,
  insurer_logo: true,
  rank_badge: true,
  quote_ref: true,
  insurer_name: true,
  sum_insured: true,
  valuation_badge: true,
  payable_sublabel: true,
  towing: true,
  ncd: true,
  windscreen: true,
  flood_perils: true,
  betterment_waiver: true,
  llp: true,
  llop: true,
  tagline: true,
  footer_banner: true,
};

export interface SnapshotPreferencesState {
  template_id: SnapshotTemplateId;
  visibility: SnapshotVisibilityMap;
  hidden_addons: Record<string, boolean>;
}

export interface SnapshotProfile extends SnapshotPreferencesState {
  id: string;
  name: string;
  created_by_id: string | null;
  created_by_name: string | null;
  created_at: string | null;
  updated_by_id: string | null;
  updated_by_name: string | null;
  updated_by_email: string | null;
  updated_at: string | null;
}

export interface SnapshotPreferencesResponse extends SnapshotPreferencesState {
  active_profile_id?: string | null;
  profiles?: SnapshotProfile[];
  profile?: SnapshotProfile;
  is_customized: boolean;
  updated_by_id: string | null;
  updated_by_name: string | null;
  updated_by_email: string | null;
  updated_at: string | null;
  templates?: SnapshotTemplateMeta[];
}

export interface SnapshotDefaultMeta {
  isCustomized: boolean;
  updatedByName: string | null;
  updatedByEmail: string | null;
  updatedAt: string | null;
}

export interface SnapshotToggleGroup {
  id: string;
  title: string;
  items: Array<{
    key: SnapshotSectionKey;
    label: string;
  }>;
}

export const SNAPSHOT_TOGGLE_GROUPS: SnapshotToggleGroup[] = [
  {
    id: "header",
    title: "Header & Customer Info",
    items: [
      { key: "customer_name", label: "Customer Name" },
      { key: "vehicle_no", label: "Vehicle / Chassis No" },
      { key: "vehicle_summary", label: "Vehicle Model & CC" },
      { key: "roadtax_runner_fee", label: "Roadtax & Runner Fee" },
      { key: "discounts", label: "Discounts" },
      { key: "coverage_period", label: "Coverage Period" },
      { key: "contact_qr", label: "Contact Us & QR Code" },
    ],
  },
  {
    id: "card",
    title: "Insurer Card & Pricing",
    items: [
      { key: "insurer_logo", label: "Insurer Logo" },
      { key: "rank_badge", label: "Rank Badge & #1 Border" },
      { key: "quote_ref", label: "Ref Number" },
      { key: "insurer_name", label: "Insurer Name" },
      { key: "sum_insured", label: "Sum Insured" },
      { key: "valuation_badge", label: "Valuation Tag (Market / Agreed)" },
      { key: "payable_sublabel", label: "Payable Sublabel" },
    ],
  },
  {
    id: "specs",
    title: "Coverage Specification Rows",
    items: [
      { key: "towing", label: "1. Towing Limit" },
      { key: "ncd", label: "2. NCD" },
      { key: "windscreen", label: "3. Windscreen" },
      { key: "flood_perils", label: "4. Flood/Perils" },
      { key: "betterment_waiver", label: "5. Betterment Waiver" },
      { key: "llp", label: "6. LLP" },
      { key: "llop", label: "7. LLOP" },
    ],
  },
  {
    id: "footer",
    title: "Footer & Branding",
    items: [
      { key: "tagline", label: "Tagline" },
      { key: "footer_banner", label: "Red Footer Banner" },
    ],
  },
];

export const TEMPLATE_TOGGLE_GROUPS: Record<SnapshotTemplateId, SnapshotToggleGroup[]> = {
  executive_v1: SNAPSHOT_TOGGLE_GROUPS,
};

export function getToggleGroupsForTemplate(
  templateId: SnapshotTemplateId
): SnapshotToggleGroup[] {
  return TEMPLATE_TOGGLE_GROUPS[templateId] ?? SNAPSHOT_TOGGLE_GROUPS;
}

export const ALL_SNAPSHOT_SECTION_KEYS = Object.keys(
  DEFAULT_SNAPSHOT_VISIBILITY
) as SnapshotSectionKey[];

export function mergeVisibilityWithDefaults(
  raw?: Partial<Record<string, boolean>> | null
): SnapshotVisibilityMap {
  const merged = { ...DEFAULT_SNAPSHOT_VISIBILITY };
  if (!raw || typeof raw !== "object") {
    return merged;
  }
  for (const key of ALL_SNAPSHOT_SECTION_KEYS) {
    if (typeof raw[key] === "boolean") {
      merged[key] = raw[key] as boolean;
    }
  }
  return merged;
}

export function normalizeTemplateId(raw?: string | null): SnapshotTemplateId {
  if (raw === "executive_v1") return raw;
  return "executive_v1";
}

export function normalizeHiddenAddons(
  raw?: Record<string, boolean> | null
): Record<string, boolean> {
  if (!raw || typeof raw !== "object") return {};
  const cleaned: Record<string, boolean> = {};
  for (const [key, val] of Object.entries(raw)) {
    const trimmed = key.trim();
    if (trimmed && val === true) {
      cleaned[trimmed] = true;
    }
  }
  return cleaned;
}

export function normalizeSnapshotProfile(raw: SnapshotProfile): SnapshotProfile {
  return {
    id: String(raw.id),
    name: String(raw.name || "").trim() || "Untitled Profile",
    template_id: normalizeTemplateId(raw.template_id),
    visibility: mergeVisibilityWithDefaults(raw.visibility),
    hidden_addons: normalizeHiddenAddons(raw.hidden_addons),
    created_by_id: raw.created_by_id ?? null,
    created_by_name: raw.created_by_name ?? null,
    created_at: raw.created_at ?? null,
    updated_by_id: raw.updated_by_id ?? null,
    updated_by_name: raw.updated_by_name ?? null,
    updated_by_email: raw.updated_by_email ?? null,
    updated_at: raw.updated_at ?? null,
  };
}

export function arePreferencesEqual(
  a: SnapshotPreferencesState,
  b: SnapshotPreferencesState,
  activeAddonKeys: string[] = []
): boolean {
  if (a.template_id !== b.template_id) return false;
  for (const key of ALL_SNAPSHOT_SECTION_KEYS) {
    if (Boolean(a.visibility[key]) !== Boolean(b.visibility[key])) {
      return false;
    }
  }
  const allAddonKeys = new Set([
    ...activeAddonKeys,
    ...Object.keys(a.hidden_addons),
    ...Object.keys(b.hidden_addons),
  ]);
  for (const addonKey of allAddonKeys) {
    if (Boolean(a.hidden_addons[addonKey]) !== Boolean(b.hidden_addons[addonKey])) {
      return false;
    }
  }
  return true;
}
