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
  | "betterment_waiver_note"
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
  betterment_waiver_note: true,
  llp: true,
  llop: true,
  tagline: true,
  footer_banner: true,
};

export type BettermentNoteCase = "waived" | "copay" | "not_covered";

export const BETTERMENT_NOTE_CASES: BettermentNoteCase[] = [
  "waived",
  "copay",
  "not_covered",
];

export const MAX_BETTERMENT_NOTE_TEXT_LENGTH = 220;
export const MAX_BETTERMENT_VERSION_LABEL_LENGTH = 50;

export interface BettermentNoteVersion {
  id: string;
  label: string;
  text: string;
  is_builtin?: boolean;
  created_by_name?: string | null;
  updated_by_name?: string | null;
  updated_at?: string | null;
}

export type BettermentNoteVersionsMap = Record<BettermentNoteCase, BettermentNoteVersion[]>;

export interface BettermentNotesConfig {
  waived: string;
  copay: string;
  not_covered: string;
  selected_version_ids: Record<BettermentNoteCase, string | null>;
}

export const DEFAULT_BETTERMENT_NOTE_VERSIONS: BettermentNoteVersionsMap = {
  waived: [
    {
      id: "builtin_waived_v1",
      label: "Standard Waived",
      text: "Betterment charges for new replacement parts are waived.",
      is_builtin: true,
    },
  ],
  copay: [
    {
      id: "builtin_copay_pct",
      label: "Percentage Co-Pay",
      text: "Need to pay {rate} of the cost to replace brand-new original parts.",
      is_builtin: true,
    },
  ],
  not_covered: [
    {
      id: "builtin_not_covered_full",
      label: "Full Cost Wording",
      text: "Need to pay full cost to replace brand new original parts.",
      is_builtin: true,
    },
  ],
};

export const DEFAULT_BETTERMENT_NOTES: BettermentNotesConfig = {
  waived: DEFAULT_BETTERMENT_NOTE_VERSIONS.waived[0].text,
  copay: DEFAULT_BETTERMENT_NOTE_VERSIONS.copay[0].text,
  not_covered: DEFAULT_BETTERMENT_NOTE_VERSIONS.not_covered[0].text,
  selected_version_ids: {
    waived: DEFAULT_BETTERMENT_NOTE_VERSIONS.waived[0].id,
    copay: DEFAULT_BETTERMENT_NOTE_VERSIONS.copay[0].id,
    not_covered: DEFAULT_BETTERMENT_NOTE_VERSIONS.not_covered[0].id,
  },
};

export interface SnapshotPreferencesState {
  template_id: SnapshotTemplateId;
  visibility: SnapshotVisibilityMap;
  hidden_addons: Record<string, boolean>;
  betterment_notes: BettermentNotesConfig;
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
  betterment_note_versions?: BettermentNoteVersionsMap;
  version?: BettermentNoteVersion;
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
      { key: "betterment_waiver_note", label: "5a. Betterment Note" },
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

export function normalizeNoteWhitespace(raw: string): string {
  return raw.trim().replace(/\s+/g, " ").slice(0, MAX_BETTERMENT_NOTE_TEXT_LENGTH);
}

export function normalizeBettermentNotes(
  raw?: Partial<BettermentNotesConfig> | null
): BettermentNotesConfig {
  const source = raw && typeof raw === "object" ? raw : {};
  const rawSelected =
    source.selected_version_ids && typeof source.selected_version_ids === "object"
      ? source.selected_version_ids
      : null;

  const selected_version_ids: Record<BettermentNoteCase, string | null> = {
    waived: DEFAULT_BETTERMENT_NOTES.selected_version_ids.waived,
    copay: DEFAULT_BETTERMENT_NOTES.selected_version_ids.copay,
    not_covered: DEFAULT_BETTERMENT_NOTES.selected_version_ids.not_covered,
  };

  if (rawSelected) {
    for (const caseKey of BETTERMENT_NOTE_CASES) {
      if (caseKey in rawSelected) {
        const candidate = rawSelected[caseKey];
        selected_version_ids[caseKey] =
          typeof candidate === "string" && candidate.trim() ? candidate.trim() : null;
      }
    }
  }

  let copay =
    typeof source.copay === "string"
      ? normalizeNoteWhitespace(source.copay)
      : DEFAULT_BETTERMENT_NOTES.copay;
  if (selected_version_ids.copay === "builtin_copay_full") {
    selected_version_ids.copay = "builtin_copay_pct";
    if (copay === "Need to pay full cost to replace brand new original parts.") {
      copay = DEFAULT_BETTERMENT_NOTES.copay;
    }
  }

  return {
    waived:
      typeof source.waived === "string"
        ? normalizeNoteWhitespace(source.waived)
        : DEFAULT_BETTERMENT_NOTES.waived,
    copay,
    not_covered:
      typeof source.not_covered === "string"
        ? normalizeNoteWhitespace(source.not_covered)
        : DEFAULT_BETTERMENT_NOTES.not_covered,
    selected_version_ids,
  };
}

export function normalizeBettermentVersionsMap(
  raw?: Partial<Record<string, BettermentNoteVersion[]>> | null
): BettermentNoteVersionsMap {
  const result: BettermentNoteVersionsMap = {
    waived: DEFAULT_BETTERMENT_NOTE_VERSIONS.waived.map((v) => ({ ...v })),
    copay: DEFAULT_BETTERMENT_NOTE_VERSIONS.copay.map((v) => ({ ...v })),
    not_covered: DEFAULT_BETTERMENT_NOTE_VERSIONS.not_covered.map((v) => ({ ...v })),
  };

  if (!raw || typeof raw !== "object") {
    return result;
  }

  for (const caseKey of BETTERMENT_NOTE_CASES) {
    const list = raw[caseKey];
    if (!Array.isArray(list) || list.length === 0) continue;
    const cleaned = list
      .filter((item) => item && typeof item.id === "string" && typeof item.label === "string")
      .map((item) => ({
        id: String(item.id).trim(),
        label: String(item.label).trim() || "Untitled Version",
        text: typeof item.text === "string" ? normalizeNoteWhitespace(item.text) : "",
        is_builtin: Boolean(item.is_builtin),
        created_by_name: item.created_by_name ?? null,
        updated_by_name: item.updated_by_name ?? null,
        updated_at: item.updated_at ?? null,
      }))
      .filter(
        (item) =>
          item.id.length > 0 &&
          !(caseKey === "copay" && item.id === "builtin_copay_full")
      );
    if (cleaned.length > 0) {
      result[caseKey] = cleaned;
    }
  }

  return result;
}

export function normalizeSnapshotProfile(raw: SnapshotProfile): SnapshotProfile {
  return {
    id: String(raw.id),
    name: String(raw.name || "").trim() || "Untitled Profile",
    template_id: normalizeTemplateId(raw.template_id),
    visibility: mergeVisibilityWithDefaults(raw.visibility),
    hidden_addons: normalizeHiddenAddons(raw.hidden_addons),
    betterment_notes: normalizeBettermentNotes(raw.betterment_notes),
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
  const notesA = a.betterment_notes;
  const notesB = b.betterment_notes;
  for (const caseKey of BETTERMENT_NOTE_CASES) {
    if (normalizeNoteWhitespace(notesA[caseKey]) !== normalizeNoteWhitespace(notesB[caseKey])) {
      return false;
    }
    if (
      (notesA.selected_version_ids?.[caseKey] ?? null) !==
      (notesB.selected_version_ids?.[caseKey] ?? null)
    ) {
      return false;
    }
  }
  return true;
}
