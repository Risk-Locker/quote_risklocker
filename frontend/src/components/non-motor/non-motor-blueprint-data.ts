export type RiskDomainKey = "property" | "people" | "projects" | "operations";

export type NonMotorSectionKey =
  | "overview"
  | "limits"
  | "pricing"
  | "terms";

export interface BlueprintCitation {
  docLabel: string;
  pageNumber: number;
  totalPages: number;
  clauseRef: string;
  excerpt: string;
}

export interface BlueprintDifferenceAlert {
  id: string;
  severity: "critical" | "warning" | "info";
  rowKey: string;
  title: string;
  detail: string;
  citation: BlueprintCitation;
}

export interface BlueprintComparisonRow {
  rowKey: string;
  section: NonMotorSectionKey;
  label: string;
  helper?: string;
  valuesByColumn: Record<string, string>;
  hasVariance: boolean;
  varianceNote?: string;
  citation?: BlueprintCitation;
}

export interface BlueprintColumn {
  id: string;
  label: string;
  subLabel: string;
  periodLabel: string;
  tag?: "Expiring" | "Historical" | "Current Quote" | "Target";
}

export interface BlueprintYearEntry {
  year: "2023" | "2024" | "2025" | "2026";
  insurer: string;
  policyNo: string;
  totalPayable: string;
  keyChange: string;
  status: "Sealed" | "Expiring" | "Comparing";
  pagesCount: number;
}

export interface BlueprintAccountCase {
  id: string;
  accountName: string;
  accountCode: string;
  domain: RiskDomainKey;
  domainLabel: string;
  policyLineLabel: string;
  subjectSummary: string;
  renewalDate: string;
  flaggedCount: number;
  years: BlueprintYearEntry[];
  historyColumns: BlueprintColumn[];
  quoteColumns: BlueprintColumn[];
  differences: BlueprintDifferenceAlert[];
  rows: BlueprintComparisonRow[];
  defaultAnalystNote: string;
}

export const RISK_DOMAIN_META: Record<
  RiskDomainKey,
  { label: string; description: string; examples: string }
> = {
  property: {
    label: "Buildings & Premises",
    description: "Multi-location buildings, strata properties, retail premises & contents",
    examples: "Premises schedules, occupancy rules, replacement limits, deductibles",
  },
  people: {
    label: "People & Group Cover",
    description: "Workforce, group medical, personal accident & statutory human cover",
    examples: "Headcount tiers, inpatient/outpatient caps, pre-existing terms, exclusions",
  },
  projects: {
    label: "Projects & Works",
    description: "Multi-year construction, engineering, installation & liability periods",
    examples: "Contract sums, maintenance periods, third-party limits, site warranties",
  },
  operations: {
    label: "Operations & Assets",
    description: "Stock, machinery, liability, crime/theft & specialty commercial risks",
    examples: "First-loss limits, security warranties, territorial scope, sub-limits",
  },
};

export const BLUEPRINT_CASES: BlueprintAccountCase[] = [
  {
    id: "acc-meridian-tower",
    accountName: "Meridian Management Corp",
    accountCode: "NM-2026-014",
    domain: "property",
    domainLabel: "Buildings & Premises",
    policyLineLabel: "Multi-Premises Building & Asset Schedule",
    subjectSummary: "3 Commercial Lots · Strata & Retail Podium",
    renewalDate: "15/01/2027",
    flaggedCount: 3,
    years: [
      { year: "2023", insurer: "Insurer Alpha", policyNo: "POL-23-8810", totalPayable: "RM 41,200.00", keyChange: "Baseline schedule", status: "Sealed", pagesCount: 34 },
      { year: "2024", insurer: "Insurer Alpha", policyNo: "POL-24-8810", totalPayable: "RM 43,850.00", keyChange: "+6% valuation index", status: "Sealed", pagesCount: 36 },
      { year: "2025", insurer: "Insurer Alpha", policyNo: "POL-25-8810", totalPayable: "RM 46,400.00", keyChange: "Water damage limit RM 250k", status: "Expiring", pagesCount: 38 },
      { year: "2026", insurer: "3 Quotes Received", policyNo: "RNW-26-014", totalPayable: "RM 45,980 – 52,310", keyChange: "3 crucial variances flagged", status: "Comparing", pagesCount: 42 },
    ],
    historyColumns: [
      { id: "y2023", label: "2023 Policy", subLabel: "Insurer Alpha", periodLabel: "01/01/2023 – 31/12/2023", tag: "Historical" },
      { id: "y2024", label: "2024 Policy", subLabel: "Insurer Alpha", periodLabel: "01/01/2024 – 31/12/2024", tag: "Historical" },
      { id: "y2025", label: "2025 Expiring", subLabel: "Insurer Alpha", periodLabel: "01/01/2025 – 31/12/2025", tag: "Expiring" },
      { id: "y2026_a", label: "2026 Renewal A", subLabel: "Insurer Alpha", periodLabel: "01/01/2026 – 31/12/2026", tag: "Current Quote" },
    ],
    quoteColumns: [
      { id: "exp_2025", label: "2025 Expiring", subLabel: "Insurer Alpha", periodLabel: "Baseline Reference", tag: "Expiring" },
      { id: "q_alpha", label: "Quote A", subLabel: "Insurer Alpha", periodLabel: "Renewal Option", tag: "Current Quote" },
      { id: "q_beta", label: "Quote B", subLabel: "Insurer Beta", periodLabel: "Alt. Market Option", tag: "Current Quote" },
      { id: "q_gamma", label: "Quote C", subLabel: "Insurer Gamma", periodLabel: "Alt. Market Option", tag: "Current Quote" },
    ],
    differences: [
      {
        id: "diff-1",
        severity: "critical",
        rowKey: "excess_water",
        title: "Weather / Water Deductible Increased 4x in Quote B",
        detail: "Expiring 2025 deductible was RM 2,500 flat; Quote B raises it to 1% of loss min RM 10,000.",
        citation: {
          docLabel: "Quote B · Insurer Beta Schedule.pdf",
          pageNumber: 14,
          totalPages: 42,
          clauseRef: "Section 4 — Excess & Deductibles",
          excerpt: "Deductible applicable to Flood, Storm, Tempest & Burst Pipe claims: 1.00% of total claim amount subject to a minimum of RM 10,000.00 any one occurrence.",
        },
      },
      {
        id: "diff-2",
        severity: "critical",
        rowKey: "warranty_guard",
        title: "New Restrictive Compliance Clause Inserted in Quote C",
        detail: "Quote C adds a continuous 24-hour physical monitoring & inspection log condition not present in 2023–2025.",
        citation: {
          docLabel: "Quote C · Insurer Gamma Wording.pdf",
          pageNumber: 29,
          totalPages: 39,
          clauseRef: "Endorsement W-19 (Special Condition)",
          excerpt: "Warranted that premises remain under continuous logged security & alarm monitoring out of operating hours; breach suspends indemnity under this section.",
        },
      },
      {
        id: "diff-3",
        severity: "warning",
        rowKey: "limit_debris",
        title: "Removal / Cleanup Sub-Limit Reduced in Quote B",
        detail: "Reduced from 10% of Total Sum Insured (RM 1.8M) down to fixed RM 500,000 cap.",
        citation: {
          docLabel: "Quote B · Insurer Beta Schedule.pdf",
          pageNumber: 9,
          totalPages: 42,
          clauseRef: "Item 3 — Extensions & Sub-Limits",
          excerpt: "Debris removal and professional fees extension capped at RM 500,000.00 in the aggregate per policy period.",
        },
      },
    ],
    rows: [
      {
        rowKey: "named_entity",
        section: "overview",
        label: "Named Insured & Interest",
        valuesByColumn: {
          y2023: "Meridian Management Corp",
          y2024: "Meridian Management Corp",
          y2025: "Meridian Management Corp & Chargee Bank",
          y2026_a: "Meridian Management Corp & Chargee Bank",
          exp_2025: "Meridian Management Corp & Chargee Bank",
          q_alpha: "Meridian Management Corp & Chargee Bank",
          q_beta: "Meridian Management Corp (Chargee Omitted!)",
          q_gamma: "Meridian Management Corp & Chargee Bank",
        },
        hasVariance: true,
        varianceNote: "Quote B omitted Chargee Bank interest",
        citation: {
          docLabel: "Quote B · Insurer Beta Schedule.pdf",
          pageNumber: 2,
          totalPages: 42,
          clauseRef: "Schedule Header — Insured Details",
          excerpt: "Insured: Meridian Management Corp. Interested Parties: None declared on schedule.",
        },
      },
      {
        rowKey: "risk_locations",
        section: "overview",
        label: "Covered Locations / Scope",
        valuesByColumn: {
          y2023: "Lot A, Lot B (2 blocks)",
          y2024: "Lot A, Lot B, Podium C",
          y2025: "Lot A, Lot B, Podium C",
          y2026_a: "Lot A, Lot B, Podium C",
          exp_2025: "Lot A, Lot B, Podium C",
          q_alpha: "Lot A, Lot B, Podium C",
          q_beta: "Lot A, Lot B, Podium C",
          q_gamma: "Lot A, Lot B, Podium C",
        },
        hasVariance: false,
      },
      {
        rowKey: "sum_insured_total",
        section: "limits",
        label: "Total Declared Sum Insured",
        valuesByColumn: {
          y2023: "RM 15,500,000.00",
          y2024: "RM 17,200,000.00",
          y2025: "RM 18,000,000.00",
          y2026_a: "RM 19,200,000.00",
          exp_2025: "RM 18,000,000.00",
          q_alpha: "RM 19,200,000.00",
          q_beta: "RM 19,200,000.00",
          q_gamma: "RM 18,000,000.00 (Unindexed)",
        },
        hasVariance: true,
        varianceNote: "Quote C kept old 2025 sum insured",
        citation: {
          docLabel: "Quote C · Insurer Gamma Schedule.pdf",
          pageNumber: 4,
          totalPages: 39,
          clauseRef: "Schedule of Sums Insured",
          excerpt: "Total Sum Insured carried forward at RM 18,000,000.00 without 2026 reinstatement revaluation.",
        },
      },
      {
        rowKey: "limit_debris",
        section: "limits",
        label: "Cleanup & Professional Fees Limit",
        valuesByColumn: {
          y2023: "10% of Sum Insured",
          y2024: "10% of Sum Insured",
          y2025: "10% of Sum Insured",
          y2026_a: "10% of Sum Insured",
          exp_2025: "10% of Sum Insured",
          q_alpha: "10% of Sum Insured",
          q_beta: "Capped at RM 500,000.00",
          q_gamma: "10% of Sum Insured",
        },
        hasVariance: true,
        varianceNote: "Quote B caps extension at RM 500k",
      },
      {
        rowKey: "net_premium",
        section: "pricing",
        label: "Gross / Net Premium (Before Tax)",
        valuesByColumn: {
          y2023: "RM 38,858.49",
          y2024: "RM 40,592.59",
          y2025: "RM 42,953.70",
          y2026_a: "RM 44,750.00",
          exp_2025: "RM 42,953.70",
          q_alpha: "RM 44,750.00",
          q_beta: "RM 42,564.81",
          q_gamma: "RM 48,425.93",
        },
        hasVariance: true,
      },
      {
        rowKey: "statutory_tax",
        section: "pricing",
        label: "Service Tax (8%) & Stamp Duty",
        valuesByColumn: {
          y2023: "RM 2,341.51 (6% + RM10)",
          y2024: "RM 3,257.41 (8% + RM10)",
          y2025: "RM 3,446.30 (8% + RM10)",
          y2026_a: "RM 3,590.00 (8% + RM10)",
          exp_2025: "RM 3,446.30 (8% + RM10)",
          q_alpha: "RM 3,590.00 (8% + RM10)",
          q_beta: "RM 3,415.19 (8% + RM10)",
          q_gamma: "RM 3,884.07 (8% + RM10)",
        },
        hasVariance: true,
      },
      {
        rowKey: "total_payable",
        section: "pricing",
        label: "Total Payable",
        valuesByColumn: {
          y2023: "RM 41,200.00",
          y2024: "RM 43,850.00",
          y2025: "RM 46,400.00",
          y2026_a: "RM 48,340.00",
          exp_2025: "RM 46,400.00",
          q_alpha: "RM 48,340.00",
          q_beta: "RM 45,980.00",
          q_gamma: "RM 52,310.00",
        },
        hasVariance: true,
      },
      {
        rowKey: "excess_water",
        section: "terms",
        label: "Weather / Water Perils Deductible",
        valuesByColumn: {
          y2023: "RM 2,500.00",
          y2024: "RM 2,500.00",
          y2025: "RM 2,500.00",
          y2026_a: "RM 2,500.00",
          exp_2025: "RM 2,500.00",
          q_alpha: "RM 2,500.00",
          q_beta: "1% min RM 10,000.00",
          q_gamma: "RM 5,000.00",
        },
        hasVariance: true,
        varianceNote: "4x higher minimum excess in Quote B",
      },
      {
        rowKey: "warranty_guard",
        section: "terms",
        label: "Special Conditions & Warranties",
        valuesByColumn: {
          y2023: "Standard Maintenance Only",
          y2024: "Standard Maintenance Only",
          y2025: "Standard Maintenance Only",
          y2026_a: "Standard Maintenance Only",
          exp_2025: "Standard Maintenance Only",
          q_alpha: "Standard Maintenance Only",
          q_beta: "60-Day Payment Warranty",
          q_gamma: "24/7 Logged Guard + Alarm Warranty",
        },
        hasVariance: true,
        varianceNote: "Restrictive compliance warranty in Quote C",
      },
    ],
    defaultAnalystNote:
      "Quote B is cheapest on headline premium (RM 45,980) but omits the Chargee Bank endorsement, caps cleanup at RM 500k, and raises flood excess to min RM 10,000. Quote A preserves 2023–2025 continuity.",
  },
  {
    id: "acc-veritas-staff",
    accountName: "Veritas Tech Workforce Sdn Bhd",
    accountCode: "NM-2026-029",
    domain: "people",
    domainLabel: "People & Group Cover",
    policyLineLabel: "Workforce Medical & Personal Protection",
    subjectSummary: "148 Employees · 3 Benefit Tiers",
    renewalDate: "01/02/2027",
    flaggedCount: 2,
    years: [
      { year: "2023", insurer: "Insurer Delta", policyNo: "GP-23-104", totalPayable: "RM 112,400.00", keyChange: "115 staff covered", status: "Sealed", pagesCount: 31 },
      { year: "2024", insurer: "Insurer Delta", policyNo: "GP-24-104", totalPayable: "RM 128,900.00", keyChange: "132 staff · +Dental", status: "Sealed", pagesCount: 33 },
      { year: "2025", insurer: "Insurer Delta", policyNo: "GP-25-104", totalPayable: "RM 141,200.00", keyChange: "140 staff · Zero co-pay", status: "Expiring", pagesCount: 35 },
      { year: "2026", insurer: "2 Quotes Received", policyNo: "RNW-26-029", totalPayable: "RM 154,600 – 162,100", keyChange: "Co-pay & waiting-period diff", status: "Comparing", pagesCount: 37 },
    ],
    historyColumns: [
      { id: "y2023", label: "2023 Policy", subLabel: "Insurer Delta", periodLabel: "01/02/2023 – 31/01/2024", tag: "Historical" },
      { id: "y2024", label: "2024 Policy", subLabel: "Insurer Delta", periodLabel: "01/02/2024 – 31/01/2025", tag: "Historical" },
      { id: "y2025", label: "2025 Expiring", subLabel: "Insurer Delta", periodLabel: "01/02/2025 – 31/01/2026", tag: "Expiring" },
      { id: "y2026_a", label: "2026 Renewal A", subLabel: "Insurer Delta", periodLabel: "01/02/2026 – 31/01/2027", tag: "Current Quote" },
    ],
    quoteColumns: [
      { id: "exp_2025", label: "2025 Expiring", subLabel: "Insurer Delta", periodLabel: "Baseline Reference", tag: "Expiring" },
      { id: "q_delta", label: "Quote A", subLabel: "Insurer Delta", periodLabel: "Incumbent Renewal", tag: "Current Quote" },
      { id: "q_epsilon", label: "Quote B", subLabel: "Insurer Epsilon", periodLabel: "Challenger Option", tag: "Current Quote" },
    ],
    differences: [
      {
        id: "diff-p1",
        severity: "critical",
        rowKey: "copay_clause",
        title: "20% Co-Insurance Introduced on Non-Panel Admissions in Quote B",
        detail: "2023–2025 and Quote A have 0% co-payment; Quote B applies 20% co-pay outside panel hospitals.",
        citation: {
          docLabel: "Quote B · Insurer Epsilon Benefit Schedule.pdf",
          pageNumber: 18,
          totalPages: 37,
          clauseRef: "Benefit Schedule — Non-Panel Clause",
          excerpt: "Admissions to non-panel medical facilities shall be subject to 20% co-insurance borne by the insured member.",
        },
      },
      {
        id: "diff-p2",
        severity: "warning",
        rowKey: "headcount_sync",
        title: "Headcount Count Variance (140 vs 148 Active Staff)",
        detail: "Quote A priced against 148 updated census members; Quote B priced only 140 expiring members.",
        citation: {
          docLabel: "Quote B · Insurer Epsilon Census Summary.pdf",
          pageNumber: 5,
          totalPages: 37,
          clauseRef: "Member Census Table",
          excerpt: "Total Covered Lives: 140 Principal Employees (based on prior year census).",
        },
      },
    ],
    rows: [
      {
        rowKey: "headcount_sync",
        section: "overview",
        label: "Covered Headcount",
        valuesByColumn: {
          y2023: "115 Employees",
          y2024: "132 Employees",
          y2025: "140 Employees",
          y2026_a: "148 Employees",
          exp_2025: "140 Employees",
          q_delta: "148 Employees (Updated)",
          q_epsilon: "140 Employees (Outdated)",
        },
        hasVariance: true,
        varianceNote: "Quote B missing 8 new hires",
      },
      {
        rowKey: "annual_limit",
        section: "limits",
        label: "Overall Annual Limit (Tier 1 / Tier 2)",
        valuesByColumn: {
          y2023: "RM 150k / RM 80k",
          y2024: "RM 150k / RM 80k",
          y2025: "RM 180k / RM 100k",
          y2026_a: "RM 180k / RM 100k",
          exp_2025: "RM 180k / RM 100k",
          q_delta: "RM 180k / RM 100k",
          q_epsilon: "RM 200k / RM 100k",
        },
        hasVariance: true,
      },
      {
        rowKey: "total_payable",
        section: "pricing",
        label: "Total Annual Contribution / Payable",
        valuesByColumn: {
          y2023: "RM 112,400.00",
          y2024: "RM 128,900.00",
          y2025: "RM 141,200.00",
          y2026_a: "RM 162,100.00",
          exp_2025: "RM 141,200.00",
          q_delta: "RM 162,100.00",
          q_epsilon: "RM 154,600.00",
        },
        hasVariance: true,
      },
      {
        rowKey: "copay_clause",
        section: "terms",
        label: "Co-Payment / Deductible Terms",
        valuesByColumn: {
          y2023: "0% Co-Pay",
          y2024: "0% Co-Pay",
          y2025: "0% Co-Pay",
          y2026_a: "0% Co-Pay",
          exp_2025: "0% Co-Pay",
          q_delta: "0% Co-Pay (As Expiring)",
          q_epsilon: "20% Non-Panel Co-Pay",
        },
        hasVariance: true,
      },
    ],
    defaultAnalystNote:
      "Adjust Quote B census to 148 lives before price comparison and confirm whether HR accepts 20% non-panel co-pay.",
  },
  {
    id: "acc-apex-infra",
    accountName: "Apex Civil & Infra Works",
    accountCode: "NM-2026-041",
    domain: "projects",
    domainLabel: "Projects & Works",
    policyLineLabel: "Project Contract & Site Liability",
    subjectSummary: "24-Month Site Works + 12-Month Maintenance",
    renewalDate: "10/02/2027",
    flaggedCount: 1,
    years: [
      { year: "2023", insurer: "Insurer Alpha", policyNo: "PRJ-23-511", totalPayable: "RM 29,400.00", keyChange: "Phase 1 works", status: "Sealed", pagesCount: 30 },
      { year: "2024", insurer: "Insurer Alpha", policyNo: "PRJ-24-511", totalPayable: "RM 31,100.00", keyChange: "Extension +6 months", status: "Sealed", pagesCount: 32 },
      { year: "2025", insurer: "Insurer Alpha", policyNo: "PRJ-25-511", totalPayable: "RM 33,800.00", keyChange: "Completed Phase 1", status: "Expiring", pagesCount: 31 },
      { year: "2026", insurer: "2 Quotes Received", policyNo: "PRJ-26-041", totalPayable: "RM 64,200 – 68,900", keyChange: "Section II TPL mismatch", status: "Comparing", pagesCount: 44 },
    ],
    historyColumns: [
      { id: "y2023", label: "2023 Phase 1", subLabel: "Insurer Alpha", periodLabel: "Year 1", tag: "Historical" },
      { id: "y2024", label: "2024 Extension", subLabel: "Insurer Alpha", periodLabel: "Year 2", tag: "Historical" },
      { id: "y2025", label: "2025 Maintenance", subLabel: "Insurer Alpha", periodLabel: "Defects Period", tag: "Expiring" },
      { id: "y2026_a", label: "2026 Phase 2 Quote", subLabel: "Insurer Alpha", periodLabel: "24 Months", tag: "Current Quote" },
    ],
    quoteColumns: [
      { id: "exp_2025", label: "Contract Spec", subLabel: "Tender Baseline", periodLabel: "Target Requirements", tag: "Target" },
      { id: "q_alpha", label: "Quote A", subLabel: "Insurer Alpha", periodLabel: "Option 1", tag: "Current Quote" },
      { id: "q_zeta", label: "Quote B", subLabel: "Insurer Zeta", periodLabel: "Option 2", tag: "Current Quote" },
    ],
    differences: [
      {
        id: "diff-j1",
        severity: "critical",
        rowKey: "tpl_limit",
        title: "Third-Party Liability Below Tender Minimum in Quote B",
        detail: "Tender requires RM 5,000,000 any one occurrence; Quote B quoted RM 2,000,000.",
        citation: {
          docLabel: "Quote B · Insurer Zeta Project Slip.pdf",
          pageNumber: 7,
          totalPages: 44,
          clauseRef: "Section II — Third Party Liability",
          excerpt: "Limit of Indemnity under Section II: RM 2,000,000.00 any one accident and in the aggregate.",
        },
      },
    ],
    rows: [
      {
        rowKey: "contract_sum",
        section: "limits",
        label: "Contract Value / Works Limit",
        valuesByColumn: {
          y2023: "RM 12,000,000.00",
          y2024: "RM 12,000,000.00",
          y2025: "RM 12,000,000.00",
          y2026_a: "RM 24,500,000.00",
          exp_2025: "RM 24,500,000.00",
          q_alpha: "RM 24,500,000.00",
          q_zeta: "RM 24,500,000.00",
        },
        hasVariance: false,
      },
      {
        rowKey: "tpl_limit",
        section: "limits",
        label: "Third-Party Liability (Section II)",
        valuesByColumn: {
          y2023: "RM 2,000,000.00",
          y2024: "RM 2,000,000.00",
          y2025: "RM 2,000,000.00",
          y2026_a: "RM 5,000,000.00",
          exp_2025: "RM 5,000,000.00 (Tender Min)",
          q_alpha: "RM 5,000,000.00",
          q_zeta: "RM 2,000,000.00 (Shortfall)",
        },
        hasVariance: true,
        varianceNote: "Below tender requirement",
      },
      {
        rowKey: "total_payable",
        section: "pricing",
        label: "Total Payable",
        valuesByColumn: {
          y2023: "RM 29,400.00",
          y2024: "RM 31,100.00",
          y2025: "RM 33,800.00",
          y2026_a: "RM 68,900.00",
          exp_2025: "Target Budget RM 70,000",
          q_alpha: "RM 68,900.00",
          q_zeta: "RM 64,200.00",
        },
        hasVariance: true,
      },
    ],
    defaultAnalystNote:
      "Quote B fails tender Section II limit (RM 2M vs RM 5M required). Request revised Quote B with RM 5M TPL before binding.",
  },
  {
    id: "acc-harbor-logistics",
    accountName: "Harbor Distribution Group",
    accountCode: "NM-2026-052",
    domain: "operations",
    domainLabel: "Operations & Assets",
    policyLineLabel: "Commercial Operations & Asset Protection",
    subjectSummary: "4 Distribution Depots · Stock & Transit",
    renewalDate: "28/02/2027",
    flaggedCount: 1,
    years: [
      { year: "2023", insurer: "Insurer Beta", policyNo: "OP-23-772", totalPayable: "RM 22,100.00", keyChange: "3 depots", status: "Sealed", pagesCount: 30 },
      { year: "2024", insurer: "Insurer Beta", policyNo: "OP-24-772", totalPayable: "RM 25,600.00", keyChange: "+Depot 4", status: "Sealed", pagesCount: 32 },
      { year: "2025", insurer: "Insurer Beta", policyNo: "OP-25-772", totalPayable: "RM 27,300.00", keyChange: "RM 4M peak stock", status: "Expiring", pagesCount: 34 },
      { year: "2026", insurer: "2 Quotes Received", policyNo: "OP-26-052", totalPayable: "RM 26,900 – 29,100", keyChange: "Transit territory check", status: "Comparing", pagesCount: 36 },
    ],
    historyColumns: [
      { id: "y2023", label: "2023 Policy", subLabel: "Insurer Beta", periodLabel: "Year 2023", tag: "Historical" },
      { id: "y2024", label: "2024 Policy", subLabel: "Insurer Beta", periodLabel: "Year 2024", tag: "Historical" },
      { id: "y2025", label: "2025 Expiring", subLabel: "Insurer Beta", periodLabel: "Year 2025", tag: "Expiring" },
      { id: "y2026_a", label: "2026 Renewal A", subLabel: "Insurer Beta", periodLabel: "Year 2026", tag: "Current Quote" },
    ],
    quoteColumns: [
      { id: "exp_2025", label: "2025 Expiring", subLabel: "Insurer Beta", periodLabel: "Baseline", tag: "Expiring" },
      { id: "q_beta", label: "Quote A", subLabel: "Insurer Beta", periodLabel: "Renewal", tag: "Current Quote" },
      { id: "q_alpha", label: "Quote B", subLabel: "Insurer Alpha", periodLabel: "Alternative", tag: "Current Quote" },
    ],
    differences: [
      {
        id: "diff-o1",
        severity: "warning",
        rowKey: "territory",
        title: "East Malaysia Transit Excluded in Quote B",
        detail: "2023–2025 covered Malaysia-wide including Sabah/Sarawak; Quote B restricts to Peninsular Malaysia.",
        citation: {
          docLabel: "Quote B · Insurer Alpha Schedule.pdf",
          pageNumber: 11,
          totalPages: 36,
          clauseRef: "Territorial Limits",
          excerpt: "Territorial Scope: Within Peninsular Malaysia only unless endorsed in writing.",
        },
      },
    ],
    rows: [
      {
        rowKey: "territory",
        section: "overview",
        label: "Territorial / Operational Scope",
        valuesByColumn: {
          y2023: "Malaysia-wide",
          y2024: "Malaysia-wide",
          y2025: "Malaysia-wide",
          y2026_a: "Malaysia-wide",
          exp_2025: "Malaysia-wide",
          q_beta: "Malaysia-wide",
          q_alpha: "Peninsular Malaysia Only",
        },
        hasVariance: true,
        varianceNote: "Sabah/Sarawak omitted in Quote B",
      },
      {
        rowKey: "total_payable",
        section: "pricing",
        label: "Total Payable",
        valuesByColumn: {
          y2023: "RM 22,100.00",
          y2024: "RM 25,600.00",
          y2025: "RM 27,300.00",
          y2026_a: "RM 29,100.00",
          exp_2025: "RM 27,300.00",
          q_beta: "RM 29,100.00",
          q_alpha: "RM 26,900.00",
        },
        hasVariance: true,
      },
    ],
    defaultAnalystNote: "Confirm whether Sabah/Sarawak shipments remain active in 2026 before considering Quote B.",
  },
];
