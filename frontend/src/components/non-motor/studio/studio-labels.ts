import type {
  StudioCompareMode,
  StudioPatternType,
  StudioSectionKind,
  StudioValueType,
} from "./types";

export interface PlainEnglishOption<T extends string> {
  value: T;
  label: string;
  helper: string;
}

export const VALUE_TYPE_OPTIONS: Array<PlainEnglishOption<StudioValueType>> = [
  { value: "text", label: "Text", helper: "Words, names, reference codes, or short notes." },
  { value: "money", label: "Money (RM)", helper: "Ringgit amounts compared down to the sen." },
  { value: "date_period", label: "Date", helper: "Policy start/end dates or issue dates." },
  { value: "percentage", label: "Percentage (%)", helper: "Rates, taxes, or deductible percentages." },
  { value: "address", label: "Address", helper: "Property address or insured risk location." },
  { value: "list", label: "List / Table", helper: "Multiple locations, items, or schedules." },
  { value: "clauses_perils", label: "Clauses & Perils", helper: "Perils, extensions, warranties, or endorsements." },
];

export const COMPARE_MODE_OPTIONS: Array<PlainEnglishOption<StudioCompareMode>> = [
  { value: "semantic", label: "Same meaning", helper: "Marks Green if both mean the same thing even with slightly different wording." },
  { value: "exact", label: "Exact wording", helper: "Every letter, number, and symbol must match identically." },
  { value: "money_delta", label: "Compare RM amount", helper: "Checks Ringgit amount; tiny 1–5 sen rounding is marked Minor Review." },
  { value: "period_continuity", label: "Dates continue smoothly", helper: "Checks renewal starts the day after last year ends." },
  { value: "address", label: "Compare address", helper: "Checks location while ignoring minor spacing or abbreviations." },
  { value: "party", label: "Compare company / name", helper: "Checks insurer or company names cleanly across punctuation." },
  { value: "expected_diff", label: "Always different (e.g. Quote No.)", helper: "Shown for reference only because it changes every year." },
  { value: "info_only", label: "Info only (don't flag)", helper: "Displays the value without turning the row red or amber." },
];

export const SECTION_KIND_OPTIONS: Array<PlainEnglishOption<StudioSectionKind>> = [
  { value: "scalar_fields", label: "Simple Details", helper: "Single values such as dates, names, or addresses." },
  { value: "itemized_table", label: "List / Table", helper: "Repeated items such as buildings, stock, or machines." },
  { value: "perils_clauses", label: "Clauses & Perils", helper: "Covered perils, extensions, warranties, or exclusions." },
  { value: "excesses", label: "Excesses & Deductibles", helper: "Out-of-pocket amounts the client pays on a claim." },
  { value: "financials", label: "Price & Tax Breakdown", helper: "Premium, tax, stamp duty, and total payable." },
  { value: "endorsements", label: "Endorsements", helper: "Added notes or mid-term changes printed on the policy." },
];

export const PATTERN_TYPE_LABELS: Record<StudioPatternType, string> = {
  layout_map: "Page Layout Rule",
  field_hint: "Reading Tip",
  clause_alias: "Same Meaning Word",
  correction_example: "Saved Correction",
};

export function getValueTypeLabel(value: string): string {
  return VALUE_TYPE_OPTIONS.find((o) => o.value === value)?.label || "Text";
}

export function getCompareModeLabel(value: string): string {
  return COMPARE_MODE_OPTIONS.find((o) => o.value === value)?.label || "Same meaning";
}

export function getSectionKindLabel(value: string): string {
  return SECTION_KIND_OPTIONS.find((o) => o.value === value)?.label || "Simple Details";
}
