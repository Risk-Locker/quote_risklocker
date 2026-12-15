import type { NonMotorChatMessage, NonMotorSessionDetail } from "./types";

/**
 * In-memory preview session modeled on real Liberty Fire PDFs (`JBNAR-004156` + `QUOF00009220`).
 * Never written to rl_nonmotor; lets the owner test all 4 workspace layouts immediately.
 */
export function buildSamplePreviewSession(realSessionId: string): NonMotorSessionDetail {
  return {
    id: realSessionId,
    title: "BCB HEIGHTS SDN. BHD. — Fire Enhanced Renewal 2027 (Sample Preview)",
    policy_class: "Fire & Property",
    status: "in_progress",
    workflow_stage: "quote_uploaded",
    comparison_status: "ready",
    comparison_error: null,
    notes: "Sample preview loaded in memory from the BCB Heights Liberty Fire Enhanced pair.",
    created_by_email: "preview@risklocker.com",
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    uploaded_count: 2,
    ready_count: 2,
    documents: {
      existing_policy: {
        id: "sample-doc-existing",
        session_id: realSessionId,
        slot: "existing_policy",
        original_filename: "JBNAR-004156_Fire_Enhanced_2026_2027.pdf",
        storage_bucket: "risklocker-nonmotor-pdfs",
        file_size_bytes: 412000,
        sha256: "sample",
        page_count: 4,
        extraction_status: "ready",
        extraction_error: null,
        uploaded_by_email: "preview@risklocker.com",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        extraction_meta: {
          schema_version: "nm_v3",
          total_pages: 4,
          pages_scanned: 4,
          total_tokens: 1840,
          math_verified: true,
        },
        extracted_payload: {
          policy_summary: {
            insurer: "Liberty General Insurance Berhad",
            policy_or_quote_no: "JBNAR-004156",
            document_type: "Policy Schedule (ORIGINAL)",
            date_of_issue: "07/01/2026",
            account_code: "JBAN418",
            product_code: "F-01E",
            invoice_no: "RXTI2601000015",
            insured_name: "BCB HEIGHTS SDN. BHD.",
            policy_class: "Fire Enhanced",
            risk_location: "S36-02, S37-01, S37-02 & S38-02, Pusat Komersial Visi Medini, 79250 Johore",
            construction_class: "1A",
            occupied_as: "Office",
            piam_code: "1204",
            basic_rate: "0.032900%",
            period_from: "07/01/2026",
            period_to: "06/01/2027",
            currency: "MYR",
            total_sum_insured: "RM 1,000,000.00",
            total_payable: "RM 690.40",
            source_pages: [1, 2, 4],
          },
          coverage_items: [
            { item_no: "1.01", title: "On building (excluding foundation) and extensions", sum_insured: "RM 800,000.00", page_number: 1 },
            { item_no: "1.02", title: "On furniture, fixtures and fittings", sum_insured: "RM 200,000.00", page_number: 1 },
          ],
          perils_covered: [
            { code: "FP006", title: "Impact Damage - Including insured own vehicles", page_number: 2 },
            { code: "FP007", title: "Bursting or Overflowing of Water Tanks Apparatus Or Pipes - Others", page_number: 2 },
            { code: "FP003", title: "Storm, Tempest", page_number: 2 },
            { code: "FP012", title: "Riot Strike and Malicious Damage - Other than Residential Properties", page_number: 2 },
            { code: "FP005C", title: "Explosion - Non-industrial without boilers", page_number: 2 },
          ],
          premium_breakdown: {
            gross_premium: "RM 630.00",
            service_tax_pct: "8.00%",
            service_tax_amount: "RM 50.40",
            stamp_duty: "RM 10.00",
            adjustment_amount: "RM 0.00",
            total_payable: "RM 690.40",
            math_check_note: "Verified (690.40 vs 690.40)",
            page_number: 4,
          },
          excesses_and_deductibles: [],
          clauses_and_warranties: [
            { code: "FC002B", title: "Removal of Debris (without separate sum insured)", category: "clause", page_number: 2 },
            { code: "FC016A", title: "Reinstatement Value Clause", category: "clause", page_number: 2 },
            { code: "FW1D", title: "Restriction of Merchandise Warranty", category: "warranty", sub_limit_or_note: "Not exceeding 50% of total floor area", page_number: 2 },
            { code: "FW26", title: "Premium Warranty", category: "warranty", page_number: 2 },
            { code: "F-PL1", title: "Public Liability Extension", category: "extension", sub_limit_or_note: "Limit: RM100,000 any one accident & aggregate", page_number: 2 },
          ],
          not_found_or_missing: [
            { field_or_item: "Insured Registration / BRN", reason: "Not printed on Policy Schedule or e-Invoice" },
            { field_or_item: "Excess / Deductible Schedule", reason: "Only referenced via FC041 clause; RM amounts not printed" },
          ],
          key_highlights: ["e-Invoice RXTI2601000015 validated 07-01-2026", "Basic Rate printed as 0.032900%"],
        },
      },
      renewal_quotation: {
        id: "sample-doc-quote",
        session_id: realSessionId,
        slot: "renewal_quotation",
        original_filename: "QUOF00009220_Renewal_Quote_2027_2028.pdf",
        storage_bucket: "risklocker-nonmotor-pdfs",
        file_size_bytes: 215000,
        sha256: "sample2",
        page_count: 2,
        extraction_status: "ready",
        extraction_error: null,
        uploaded_by_email: "preview@risklocker.com",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        extraction_meta: {
          schema_version: "nm_v3",
          total_pages: 2,
          pages_scanned: 2,
          total_tokens: 1320,
          math_verified: true,
        },
        extracted_payload: {
          policy_summary: {
            insurer: "Liberty General Insurance Berhad",
            policy_or_quote_no: "QUOF00009220",
            document_type: "Quotation",
            date_of_issue: "11/11/2026",
            account_code: "JBAN418",
            insured_name: "BCB HEIGHTS SDN. BHD.",
            policy_class: "FIRE MATERIAL DAMAGE (ENHANCED)",
            scope_of_cover: "De-tariff product covering Fire with Public Liability Extension (Limit: RM100,000 any one accident and in the aggregate).",
            risk_location: "No. S36-02, S37-01, S37-02 & S38-02, Pusat Komersial Visi Medini, 79250 Johore Malaysia",
            construction_class: "1A",
            occupied_as: "Office Buildings and contents - with not more than 50 of the total floor area occupied for retail trading purposes",
            piam_code: "1204",
            period_from: "07/01/2027",
            period_to: "06/01/2028",
            currency: "MYR",
            total_sum_insured: "RM 1,000,000.00",
            total_payable: "RM 690.40",
            source_pages: [1, 2],
          },
          coverage_items: [
            { item_no: "1.01", title: "On building (excluding foundation) and extensions", sum_insured: "RM 800,000.00", page_number: 1 },
            { item_no: "1.02", title: "On furniture, fixtures and fittings", sum_insured: "RM 200,000.00", page_number: 1 },
          ],
          perils_covered: [
            { code: "FP003", title: "STORM, TEMPEST", page_number: 2 },
            { code: "FP005C", title: "EXPLOSION - NON-INDUSTRIAL WITHOUT BOILERS", page_number: 2 },
            { code: "FP006B", title: "IMPACT DAMAGE - INCLUDING INSURED OWN VEHICLES", page_number: 2 },
            { code: "FP007B", title: "BURSTING OR OVERFLOWING OF WATER TANKS APPARATUS OR PIPES - OTHERS", page_number: 2 },
            { code: "FP012B", title: "RIOT STRIKE AND MALICIOUS DAMAGE - OTHER THAN RESIDENTIAL PROPERTIES", page_number: 2 },
          ],
          premium_breakdown: {
            gross_premium: "RM 630.00",
            service_tax_pct: "8.00%",
            service_tax_amount: "RM 50.40",
            stamp_duty: "RM 10.00",
            adjustment_amount: "RM 0.00",
            total_payable: "RM 690.40",
            math_check_note: "Verified (690.40 vs 690.40)",
            page_number: 1,
          },
          excesses_and_deductibles: [],
          clauses_and_warranties: [
            { code: "FC002B", title: "REMOVAL OF DEBRIS (WITHOUT SEPARATE SUM INSURED)", category: "clause", page_number: 2 },
            { code: "FC010", title: "COMPUTER SYSTEMS RECORDS", category: "clause", page_number: 2 },
            { code: "FC016A", title: "REINSTATEMENT VALUE CLAUSE", category: "clause", page_number: 2 },
            { code: "FC023", title: "BRAND, LABEL AND TRADEMARK CLAUSE", category: "clause", page_number: 2 },
            { code: "FC030", title: "VEHICLE LOAD CLAUSE", category: "clause", page_number: 2 },
            { code: "FW1D", title: "RESTRICTION OF MERCHANDISE WARRANTY", category: "warranty", sub_limit_or_note: "NOT EXCEEDING 50% OF TOTAL FLOOR AREA", page_number: 2 },
            { code: "FW26", title: "PREMIUM WARRANTY", category: "warranty", page_number: 2 },
            { code: "F-PL1", title: "PUBLIC LIABILITY EXTENSION", category: "extension", sub_limit_or_note: "LIMIT: RM100,000 ANY ONE ACCIDENT AND IN THE AGGREGATE", page_number: 2 },
          ],
          not_found_or_missing: [
            { field_or_item: "Insured Registration / BRN", reason: "Not printed on Renewal Quotation" },
            { field_or_item: "Basic Rate (%)", reason: "Shown on 2026 Policy (0.032900%) but omitted on Renewal Quotation" },
            { field_or_item: "Excess / Deductible Schedule", reason: "Only referenced via FC041 clause; RM amounts not printed" },
          ],
          key_highlights: ["Valid 60 calendar days from 11/11/2026", "3 additional standard clauses included"],
        },
      },
      renewal_policy: null,
    },
    comparison_summary: {
      available: true,
      ready_slots: ["existing_policy", "renewal_quotation"],
      metrics: [
        {
          label: "Total Payable",
          pair: "Existing → Quote",
          left_formatted: "RM 690.40",
          right_formatted: "RM 690.40",
          delta_formatted: "RM 0.00",
          delta_pct: 0,
          direction: "same",
        },
        {
          label: "Sum Insured",
          pair: "Existing → Quote",
          left_formatted: "RM 1,000,000.00",
          right_formatted: "RM 1,000,000.00",
          delta_formatted: "RM 0.00",
          delta_pct: 0,
          direction: "same",
        },
      ],
      ai_comparison: {
        executive_verdict:
          "Pricing and Total Sum Insured remain identical at RM 690.40 and RM 1,000,000.00. No coverages or warranties were dropped, 3 standard clauses (FC010, FC023, FC030) were added, and Occupied As wording expanded to note <= 50% retail trading floor area.",
        whats_better: [
          "Added FC010 Computer Systems Records extension at no extra premium.",
          "Added FC023 Brand, Label and Trademark Clause + FC030 Vehicle Load Clause.",
          "Total Sum Insured (RM 1,000,000.00) and Total Payable (RM 690.40) held flat.",
        ],
        whats_worse_or_risky: [
          "Occupied As narrowed to explicitly state <= 50% retail trading floor area (FW1D).",
          "Basic Rate (0.032900% on 2026 Policy) is omitted on the 2027 Renewal Quote.",
          "Excess RM figures under clause FC041 are not printed on either schedule.",
        ],
        broker_action_items: [
          "Confirm with client that retail trading floor area remains <= 50% (FW1D compliance).",
          "Ask underwriter to print exact RM excess schedule for FC041 and confirm Basic Rate on final policy.",
          "Verify client SSM/BRN appears on the issued renewal policy.",
        ],
        client_summary_draft:
          "Hi, here is a quick update on your Fire policy renewal (RM 1,000,000 Sum Insured):\n\n• Premium remains unchanged at RM 690.40 (incl. 8% ST & RM 10 stamp duty).\n• Three helpful clauses (Computer Systems Records, Brand/Label/Trademark, Vehicle Load) were added at no extra cost.\n• Please confirm your office retail floor share stays under 50% to comply with Warranty FW1D.\n\nLet us know once we may proceed with renewal!",
        crucial_findings: [
          {
            id: "f-occ",
            severity: "warning",
            title: "Occupancy Description Expanded in Renewal Quotation",
            detail: "2026 Policy states 'Office'; 2027 Quote expands to 'Office Buildings and contents - with not more than 50% of total floor area occupied for retail trading purposes'.",
            impact: "Confirm retail floor area does not exceed 50% to align with Warranty FW1D.",
            target_label: "Occupied As",
            citations: [
              { slot: "existing_policy", page_number: 1, label: "Existing p.1" },
              { slot: "renewal_quotation", page_number: 1, label: "Quote p.1" },
            ],
          },
          {
            id: "f-clauses",
            severity: "info",
            title: "3 Standard Clauses Added (FC010, FC023, FC030)",
            detail: "Computer Systems Records, Brand/Label/Trademark, and Vehicle Load clauses appear in the 2027 Quotation.",
            impact: "Broadens operational clarity with zero premium increase.",
            target_label: "Added Clauses",
            citations: [{ slot: "renewal_quotation", page_number: 2, label: "Quote p.2" }],
          },
          {
            id: "f-missing",
            severity: "warning",
            title: "Excess Amounts & Basic Rate Not Printed on Quote",
            detail: "FC041 Deductibles & Excess Clause is listed without printed RM excess figures; Basic Rate (0.032900%) is omitted on the quotation.",
            impact: "Confirm standard policy excess schedule before client sign-off.",
            target_label: "Basic Rate",
            citations: [{ slot: "renewal_quotation", page_number: 1, label: "Quote p.1" }],
          },
        ],
        aligned_rows: [
          {
            section: "overview",
            label: "Insurer",
            values: { existing_policy: "Liberty General Insurance Berhad", renewal_quotation: "Liberty General Insurance Berhad", renewal_policy: null },
            status: "unchanged",
            citations: [{ slot: "existing_policy", page_number: 1 }],
          },
          {
            section: "overview",
            label: "Policy / Quote No.",
            values: { existing_policy: "JBNAR-004156", renewal_quotation: "QUOF00009220", renewal_policy: null },
            status: "changed",
            citations: [{ slot: "renewal_quotation", page_number: 1 }],
          },
          {
            section: "overview",
            label: "Policy Period",
            values: { existing_policy: "07/01/2026 to 06/01/2027", renewal_quotation: "07/01/2027 to 06/01/2028", renewal_policy: null },
            status: "changed",
            note: "Standard +1 year renewal cycle",
            citations: [{ slot: "renewal_quotation", page_number: 1 }],
          },
          {
            section: "risk",
            label: "Occupied As",
            values: {
              existing_policy: "Office",
              renewal_quotation: "Office Buildings and contents - <= 50% retail trading",
              renewal_policy: null,
            },
            status: "risk",
            note: "Verify retail floor share <= 50% (FW1D)",
            citations: [{ slot: "renewal_quotation", page_number: 1 }],
          },
          {
            section: "risk",
            label: "Basic Rate",
            values: { existing_policy: "0.032900%", renewal_quotation: "Not printed", renewal_policy: null },
            status: "not_found",
            note: "Omitted on quotation sheet",
            citations: [{ slot: "existing_policy", page_number: 1 }],
          },
          {
            section: "coverage",
            label: "Total Sum Insured",
            values: { existing_policy: "RM 1,000,000.00", renewal_quotation: "RM 1,000,000.00", renewal_policy: null },
            status: "unchanged",
            citations: [{ slot: "renewal_quotation", page_number: 1 }],
          },
          {
            section: "coverage",
            label: "Public Liability Extension",
            values: { existing_policy: "RM 100,000 any one accident & aggregate", renewal_quotation: "RM 100,000 any one accident & aggregate", renewal_policy: null },
            status: "unchanged",
            citations: [{ slot: "renewal_quotation", page_number: 2 }],
          },
          {
            section: "pricing",
            label: "Total Payable (Incl. 8% ST + RM 10 Stamp)",
            values: { existing_policy: "RM 690.40", renewal_quotation: "RM 690.40", renewal_policy: null },
            status: "unchanged",
            citations: [{ slot: "existing_policy", page_number: 4 }, { slot: "renewal_quotation", page_number: 1 }],
          },
        ],
        clause_and_peril_diff: {
          omitted: [],
          added: [
            { code: "FC010", title: "Computer Systems Records", category: "clause", pair: "Existing → Quote", impact: "Covers restoration of electronic business records", slot: "renewal_quotation", page_number: 2 },
            { code: "FC023", title: "Brand, Label and Trademark Clause", category: "clause", pair: "Existing → Quote", impact: "Protects branded salvage handling", slot: "renewal_quotation", page_number: 2 },
            { code: "FC030", title: "Vehicle Load Clause", category: "clause", pair: "Existing → Quote", impact: "Extends cover to loaded vehicles on premises", slot: "renewal_quotation", page_number: 2 },
          ],
          modified: [],
          equivalent_variants: [
            { base_ref: "FP006", target_ref: "FP006B", title: "Impact Damage - Including insured own vehicles", note: "Same peril with updated Liberty code suffix" },
            { base_ref: "FP007", target_ref: "FP007B", title: "Bursting or Overflowing of Water Tanks Apparatus or Pipes", note: "Same peril with updated Liberty code suffix" },
            { base_ref: "FP012", target_ref: "FP012B", title: "Riot Strike and Malicious Damage (Non-Residential)", note: "Same peril with updated Liberty code suffix" },
          ],
          matched_count: 25,
        },
        missing_or_not_found: [
          { item: "Excess / Deductible RM Figures", missing_in_slots: ["existing_policy", "renewal_quotation"], severity: "warning", note: "FC041 is listed by code, but RM excess values are not printed on either schedule." },
          { item: "Insured SSM / BRN", missing_in_slots: ["existing_policy", "renewal_quotation"], severity: "info", note: "Not printed on schedule or invoice." },
          { item: "Basic Rate (%)", missing_in_slots: ["renewal_quotation"], severity: "info", note: "Printed as 0.032900% on 2026 Policy, omitted on 2027 Quotation." },
        ],
      },
    },
  };
}

export const SAMPLE_INITIAL_CHAT: NonMotorChatMessage[] = [
  {
    id: "sample-msg-1",
    session_id: "sample",
    role: "assistant",
    content:
      "Sample Preview active (BCB Heights Liberty Fire Enhanced). I compared your 2026–2027 Existing Policy (JBNAR-004156) against your 2027–2028 Renewal Quotation (QUOF00009220). Ask me about pricing, warranties, missing items, or upload your Renewal Policy to complete the 3-way audit.",
    citations: [
      { slot: "existing_policy", page_number: 1, label: "Existing p.1" },
      { slot: "renewal_quotation", page_number: 2, label: "Quote p.2" },
    ],
    created_at: new Date().toISOString(),
  },
];

export function answerSampleChatQuestion(question: string): { content: string; citations: NonMotorChatMessage["citations"] } {
  const q = question.toLowerCase();
  if (q.includes("missing") || q.includes("not found")) {
    return {
      content:
        "Three items are not printed on the uploaded schedules: (1) Excess RM amounts under clause FC041, (2) Insured SSM/BRN on both documents, and (3) Basic Rate (0.032900% is shown on the 2026 Policy p.1, omitted on the 2027 Quotation).",
      citations: [
        { slot: "existing_policy", page_number: 1, label: "Existing p.1" },
        { slot: "renewal_quotation", page_number: 2, label: "Quote p.2" },
      ],
    };
  }
  if (q.includes("warrant") || q.includes("fw")) {
    return {
      content:
        "Both documents carry FW1D (Restriction of Merchandise Warranty — max 50% of total floor area) and FW26 (Premium Warranty). Notice the 2027 Quotation also updates 'Occupied As' to explicitly match the 50% retail floor limit.",
      citations: [{ slot: "renewal_quotation", page_number: 2, label: "Quote p.2" }],
    };
  }
  return {
    content:
      "Total Sum Insured (RM 1,000,000.00) and Total Payable (RM 690.40) are unchanged. Three clauses (FC010, FC023, FC030) were added in the 2027 Quotation, zero coverages were dropped, and FP006/FP007/FP012 simply carry 'B' suffixes in the quote.",
    citations: [
      { slot: "existing_policy", page_number: 4, label: "Existing p.4" },
      { slot: "renewal_quotation", page_number: 2, label: "Quote p.2" },
    ],
  };
}
