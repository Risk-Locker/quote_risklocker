import type { NonMotorLayoutVariant, NonMotorSlotKey, NonMotorWorkflowStage } from "./types-extraction";

export const SLOT_META: Record<
  NonMotorSlotKey,
  {
    step: string;
    label: string;
    shortLabel: string;
    subtitle: string;
    accentBar: string;
    pillClass: string;
  }
> = {
  existing_policy: {
    step: "01",
    label: "Existing Policy",
    shortLabel: "Existing",
    subtitle: "Baseline source of truth",
    accentBar: "bg-[#111318]",
    pillClass: "bg-[#f4f5f7] text-[#111318] border-[#d8dae0]",
  },
  renewal_quotation: {
    step: "02",
    label: "Renewal Quote",
    shortLabel: "Quote",
    subtitle: "Check against Existing",
    accentBar: "bg-[#3f3f46]",
    pillClass: "bg-[#f4f5f7] text-[#3f3f46] border-[#d8dae0]",
  },
  renewal_policy: {
    step: "03",
    label: "Renewal Policy",
    shortLabel: "Renewal",
    subtitle: "Final paper check vs Baseline & Quote",
    accentBar: "bg-[#111318]",
    pillClass: "bg-[#f4f5f7] text-[#111318] border-[#d8dae0]",
  },
};

export const SLOT_ORDER: NonMotorSlotKey[] = [
  "existing_policy",
  "renewal_quotation",
  "renewal_policy",
];

export const LAYOUT_OPTIONS: Array<{
  key: NonMotorLayoutVariant;
  shortLabel: string;
  name: string;
  tagline: string;
}> = [
  { key: "side_by_side", shortLabel: "Side-by-Side", name: "Aligned Side-by-Side", tagline: "Row-locked 3-column comparison with Issues-First ordering" },
  { key: "changes", shortLabel: "Issues Triage", name: "Issues Triage & Copy List", tagline: "Flagged problems at the top with multi-page PDF finder & Notepad copy" },
  { key: "brief", shortLabel: "Brief & Export", name: "Executive Brief", tagline: "One-page broker summary, action checklist & client update draft" },
];

export const WORKFLOW_STAGE_META: Record<
  NonMotorWorkflowStage,
  { label: string; variant: "default" | "warning" | "success" | "danger" }
> = {
  draft: { label: "Draft", variant: "default" },
  baseline_ready: { label: "Baseline Ready", variant: "default" },
  quote_uploaded: { label: "Quote Uploaded", variant: "warning" },
  quote_verified: { label: "Quote Verified", variant: "success" },
  policy_uploaded: { label: "Final Policy Check", variant: "warning" },
  verified_complete: { label: "Verified & Closed", variant: "success" },
  not_renewing: { label: "Not Renewing", variant: "danger" },
};

export const POLICY_CLASS_PRESETS: string[] = [
  "Fire & Property",
  "Public Liability",
  "Contractors All Risks",
  "Burglary & Money",
  "Group PA / Medical",
  "Marine & Transit",
  "General Commercial",
];
