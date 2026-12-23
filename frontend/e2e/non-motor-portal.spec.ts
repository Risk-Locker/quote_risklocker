import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const SCREENSHOT_DIR = process.env.V36_SCREENSHOT_DIR || "";
async function snap(page: Page, filename: string) {
  if (!SCREENSHOT_DIR) return;
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, filename), fullPage: false });
}

const MOCK_ADMIN_USER = {
  id: "nm-admin-1",
  email: "nm.admin@risklocker.test",
  name: "NM Admin",
  role: "admin",
  portal_roles: { motor: "admin", non_motor: "admin" },
};

const MOCK_RULE = {
  id: "rule-fp012b",
  code: "FP012B",
  normalized_code: "FP012B",
  aliases: ["FPO12B"],
  title: "Flood / Storm & Tempest Peril",
  charge_type: "chargeable",
  match_base_prefix: false,
  notes: "",
  is_active: true,
};

const MOCK_SESSION_ITEM = {
  id: "sess-1",
  title: "BCB HEIGHTS SDN BHD",
  policy_class: "Fire & Property",
  status: "in_progress",
  workflow_stage: "quote_uploaded",
  comparison_status: "ready",
  notes: "",
  existing_policy_no: "JKW000237/26-01",
  existing_policy_no_norm: "JKW000237/26-01",
  insured_name: "BCB HEIGHTS SDN. BHD.",
  insurer_name: "Liberty General Insurance Berhad",
  interested_parties: "MAYBANK ISLAMIC BERHAD",
  risk_locations_count: 2,
  assigned_pic_user_id: "u-pic-1",
  assigned_pic_name: "Aisyah NM",
  existing_duration_label: "11 days",
  existing_total_due: "RM 1,000.00",
  renewal_total_due: "RM 1,250.00",
  mismatch_count: 2,
  critical_alert_count: 1,
  open_warnings_count: 0,
  days_until_expiry: 18,
  urgency: "urgent_30",
  urgency_label: "18d left",
  uploaded_count: 2,
  ready_count: 2,
  slots: {
    existing_policy: { id: "doc-1", slot: "existing_policy", original_filename: "existing.pdf", page_count: 2, file_size_bytes: 10240, revision_number: 1, extraction_status: "ready", updated_at: "2026-12-15T10:00:00Z" },
    renewal_quotation: { id: "doc-2", slot: "renewal_quotation", original_filename: "quote.pdf", page_count: 5, file_size_bytes: 12000, revision_number: 2, extraction_status: "ready", updated_at: "2026-12-15T10:00:00Z" },
    renewal_policy: { id: "doc-3", slot: "renewal_policy", original_filename: "policy.pdf", page_count: 4, file_size_bytes: 12000, revision_number: 1, extraction_status: "ready", updated_at: "2026-12-15T10:00:00Z" },
  },
  updated_at: "2026-12-15T10:00:00Z",
};

const MOCK_ARCHIVED_ITEM = {
  ...MOCK_SESSION_ITEM,
  id: "sess-arch-1",
  title: "BCB HEIGHTS SDN BHD (2022)",
  existing_policy_no: "JKW000237/22-01",
  existing_policy_no_norm: "JKW000237/22-01",
  status: "archived",
  workflow_stage: "verified_complete",
  cycle_year: 2022,
  is_historical_archive: true,
  archive_reason: "expired_past_year",
  days_until_expiry: null,
  urgency: "archived",
  urgency_label: "Archived · 2022",
  existing_period_from: "2022-01-01",
  existing_period_to: "2022-12-31",
  existing_duration_label: "1 year",
  mismatch_count: 0,
  critical_alert_count: 0,
  open_warnings_count: 0,
  client_id: "client-1",
};

const MOCK_BLUEPRINT_SECTION = {
  section_id: "sec-id",
  slug: "identity",
  title: "Policy Details",
  section_kind: "scalar_fields",
  default_collapsed: false,
  class_slug: "fire",
  diff_count: 1,
  rows: [
    {
      row_id: "row-pol",
      section_id: "sec-id",
      field_key: "policy_no",
      label: "Policy / Quote No.",
      value_type: "text",
      compare_mode: "exact",
      is_must_check: true,
      hide_when_empty: false,
      ai_extraction_hint: "Copy exact policy or quote number.",
      values: { existing_policy: "JKW000237/26-01", renewal_quotation: "Q-2027-01", renewal_policy: "JKW000237/27-01" },
      provenance: {
        existing_policy: { page_number: 1, evidence_quote: "JKW000237/26-01" },
        renewal_quotation: { page_number: 1, evidence_quote: "Q-2027-01" },
      },
      cell_statuses: { existing_policy: "baseline", renewal_quotation: "expected_diff", renewal_policy: "expected_diff" },
      cell_reasons: { renewal_quotation: "Changes each year", renewal_policy: "Changes each year" },
      delta_by_slot: {},
      status: "match",
      auto_hidden: false,
      is_hidden: false,
      user_hidden: false,
    },
    {
      row_id: "row-ins",
      section_id: "sec-id",
      field_key: "insurer",
      label: "Insurer",
      value_type: "text",
      compare_mode: "party",
      is_must_check: true,
      hide_when_empty: false,
      ai_extraction_hint: "Must match existing insurer unless switched.",
      values: { existing_policy: "Liberty", renewal_quotation: "Liberty", renewal_policy: "Liberty" },
      provenance: { existing_policy: { page_number: 1, evidence_quote: "Liberty" } },
      cell_statuses: { existing_policy: "baseline", renewal_quotation: "match", renewal_policy: "match" },
      cell_reasons: { renewal_quotation: "Same insurer", renewal_policy: "Same insurer" },
      delta_by_slot: {},
      status: "match",
      auto_hidden: false,
      is_hidden: false,
      user_hidden: false,
    },
    {
      row_id: "row-loc",
      section_id: "sec-id",
      field_key: "location_no",
      label: "Location No.",
      value_type: "text",
      compare_mode: "exact",
      is_must_check: true,
      hide_when_empty: false,
      ai_extraction_hint: "Check exact location code.",
      values: { existing_policy: "Loc 01", renewal_quotation: "Loc 02", renewal_policy: "Loc 01" },
      provenance: {
        existing_policy: { page_number: 1, evidence_quote: "Loc 01", boxes: [{ x0: 0.1, y0: 0.15, x1: 0.42, y1: 0.22 }] },
        renewal_quotation: { page_number: 1, evidence_quote: "Loc 02", boxes: [{ x0: 0.1, y0: 0.15, x1: 0.42, y1: 0.22 }] },
      },
      cell_statuses: { existing_policy: "baseline", renewal_quotation: "mismatch", renewal_policy: "match" },
      cell_reasons: { renewal_quotation: "Different location number", renewal_policy: "Matches" },
      delta_by_slot: {},
      status: "mismatch",
      auto_hidden: false,
      is_hidden: false,
      user_hidden: false,
    },
    {
      row_id: "row-risk",
      section_id: "sec-id",
      field_key: "situation_of_risk",
      label: "Situation of Risk",
      value_type: "address",
      compare_mode: "address",
      is_must_check: true,
      hide_when_empty: false,
      ai_extraction_hint: "Compare street address.",
      values: { existing_policy: "Lot 453, Jalan Industri", renewal_quotation: "Lot 453, Jln Industri", renewal_policy: "Lot 453, Jalan Industri" },
      provenance: {},
      cell_statuses: { existing_policy: "baseline", renewal_quotation: "review", renewal_policy: "match" },
      cell_reasons: { renewal_quotation: "Minor wording difference — quick check recommended" },
      delta_by_slot: {},
      status: "review",
      auto_hidden: false,
      is_hidden: false,
      user_hidden: false,
    },
    {
      row_id: "row-due",
      section_id: "sec-id",
      field_key: "total_due",
      label: "Total Due",
      value_type: "money",
      compare_mode: "money_delta",
      is_must_check: true,
      hide_when_empty: false,
      ai_extraction_hint: "Final amount payable.",
      values: { existing_policy: "RM 1,000.00", renewal_quotation: "RM 1,250.00", renewal_policy: "RM 1,250.00" },
      provenance: {
        existing_policy: { page_number: 1, evidence_quote: "RM 1,000.00" },
        renewal_quotation: { page_number: 1, evidence_quote: "RM 1,250.00" },
      },
      cell_statuses: { existing_policy: "baseline", renewal_quotation: "mismatch", renewal_policy: "mismatch" },
      cell_reasons: { renewal_quotation: "Amount differs by RM 250.00" },
      delta_by_slot: { renewal_quotation: "+RM 250.00", renewal_policy: "+RM 250.00" },
      status: "mismatch",
      auto_hidden: false,
      is_hidden: false,
      user_hidden: false,
    },
    {
      row_id: "row-piam",
      section_id: "sec-id",
      field_key: "piam_code",
      label: "PIAM Code",
      value_type: "text",
      compare_mode: "exact",
      is_must_check: true,
      hide_when_empty: false,
      ai_extraction_hint: "PIAM tariff code.",
      values: { existing_policy: "1204", renewal_quotation: "1204", renewal_policy: "1204" },
      provenance: {},
      cell_statuses: { existing_policy: "baseline", renewal_quotation: "match", renewal_policy: "match" },
      cell_reasons: {},
      delta_by_slot: {},
      status: "match",
      auto_hidden: false,
      is_hidden: false,
      user_hidden: false,
    },
  ],
};

const MOCK_SESSION_DETAIL = {
  ...MOCK_SESSION_ITEM,
  available_classes: [{ id: "cls-fire", slug: "fire", name: "Fire & Property", category_group: "property" }],
  class_ids: ["fire"],
  client_id: "client-1",
  comparison_error: null,
  open_warnings: [],
  documents: {
    existing_policy: {
      id: "doc-1",
      session_id: "sess-1",
      slot: "existing_policy",
      original_filename: "existing.pdf",
      storage_bucket: "risklocker-nonmotor-pdfs",
      file_size_bytes: 10240,
      sha256: "a".repeat(64),
      page_count: 2,
      extraction_status: "ready",
      extraction_error: null,
      extracted_payload: {
        policy_summary: {
          insurer: "Liberty",
          policy_or_quote_no: "JKW000237/26-01",
          location_no: "Loc 01",
          risk_location: "Lot 453, Jalan Industri, Johor Bahru",
          occupied_as: "Warehouse",
          piam_code: "1204",
          period_from: "01/01/2026",
          period_to: "11/01/2026",
          total_sum_insured: "RM 1,000,000.00",
          total_payable: "RM 1,000.00",
        },
        premium_breakdown: { gross_premium: "RM 916.67", total_payable: "RM 1,000.00" },
        coverage_items: [{ item_no: "1", title: "Building", sum_insured: "RM 1,000,000.00", page_number: 1 }],
        perils_covered: [{ code: "FP012B", title: "Flood / Storm & Tempest" }],
        clauses_and_warranties: [],
        policy_summary_provenance: {
          location_no: { page_number: 1, evidence_quote: "Loc 01", status: "text_verified" },
          total_sum_insured: { page_number: 1, evidence_quote: "RM 1,000,000.00", status: "text_verified" },
        },
        premium_breakdown_provenance: {
          gross_premium: { page_number: 2, evidence_quote: "RM 916.67", status: "text_verified" },
          total_payable: { page_number: 2, evidence_quote: "RM 1,000.00", status: "text_verified" },
        },
      },
      extraction_meta: { pages_scanned: 2, total_pages: 2 },
      uploaded_by_email: "nm.admin@risklocker.test",
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-15T10:00:00Z",
    },
    renewal_quotation: {
      id: "doc-2",
      session_id: "sess-1",
      slot: "renewal_quotation",
      original_filename: "quote.pdf",
      storage_bucket: "risklocker-nonmotor-pdfs",
      file_size_bytes: 12000,
      sha256: "b".repeat(64),
      page_count: 5,
      revision_number: 2,
      extraction_status: "ready",
      extraction_error: null,
      extracted_payload: {
        policy_summary: {
          insurer: "Liberty",
          policy_or_quote_no: "Q-2027-01",
          location_no: "Loc 02",
          risk_location: "Lot 453, Jalan Industri, Johor Bahru",
          occupied_as: "Warehouse",
          piam_code: "1204",
          period_from: "12/01/2026",
          period_to: "11/01/2027",
          total_sum_insured: "RM 1,000,000.00",
          total_payable: "RM 1,250.00",
        },
        premium_breakdown: { gross_premium: "RM 1,148.15", total_payable: "RM 1,250.00" },
        coverage_items: [{ item_no: "1", title: "Building", sum_insured: "RM 1,000,000.00" }],
        perils_covered: [],
        clauses_and_warranties: [],
      },
      extraction_meta: {
        pages_scanned: 3,
        total_pages: 5,
        skipped_boilerplate_pages: [
          { page_number: 2, page_type: "promotional_marketing_brochure", reason: "Promotional / Marketing Brochure", brief_label: "Insurer Promo Flyer" },
        ],
      },
      uploaded_by_email: "nm.admin@risklocker.test",
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-15T10:00:00Z",
    },
    renewal_policy: {
      id: "doc-3",
      session_id: "sess-1",
      slot: "renewal_policy",
      original_filename: "policy.pdf",
      storage_bucket: "risklocker-nonmotor-pdfs",
      file_size_bytes: 12000,
      sha256: "c".repeat(64),
      page_count: 4,
      revision_number: 1,
      extraction_status: "ready",
      extraction_error: null,
      extracted_payload: {
        policy_summary: {
          insurer: "Liberty",
          policy_or_quote_no: "JKW000237/27-01",
          location_no: "Loc 01",
          risk_location: "Lot 453, Jalan Industri, Johor Bahru",
          occupied_as: "Warehouse",
          piam_code: "1204",
          period_from: "12/01/2026",
          period_to: "11/01/2027",
          total_sum_insured: "RM 1,000,000.00",
          total_payable: "RM 1,250.00",
        },
        premium_breakdown: { gross_premium: "RM 1,148.15", total_payable: "RM 1,250.00" },
        coverage_items: [{ item_no: "1", title: "Building", sum_insured: "RM 1,000,000.00", page_number: 1 }],
        perils_covered: [{ code: "FP012B", title: "Flood / Storm & Tempest" }],
        clauses_and_warranties: [],
        policy_summary_provenance: {
          location_no: { page_number: 1, evidence_quote: "Loc 01", status: "text_verified" },
          total_sum_insured: { page_number: 1, evidence_quote: "RM 1,000,000.00", status: "text_verified" },
        },
        premium_breakdown_provenance: {
          gross_premium: { page_number: 2, evidence_quote: "RM 916.67", status: "text_verified" },
          total_payable: { page_number: 2, evidence_quote: "RM 1,000.00", status: "text_verified" },
        },
      },
      extraction_meta: { pages_scanned: 4, total_pages: 4 },
      uploaded_by_email: "nm.admin@risklocker.test",
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-15T10:00:00Z",
    },
  },
  comparison_summary: {
    available: true,
    ready_slots: ["existing_policy", "renewal_quotation"],
    green_light_summary: {
      required_total: 10,
      required_green: 6,
      attention_count: 4,
      mismatch_count: 3,
      missing_count: 1,
      review_count: 0,
      attention_keys: ["location_no", "gross_premium"],
      ready_to_send: false,
      awaiting_renewal_doc: false,
    },
    blueprint_sections: [MOCK_BLUEPRINT_SECTION],
    blueprint_classes: [{ id: "cls-fire", slug: "fire", name: "Fire & Property" }],
    metrics: [{ label: "Total Payable", pair: "Existing → Quote", left_formatted: "RM 1,000.00", right_formatted: "RM 1,250.00", delta_formatted: "+RM 250.00", delta_pct: 25, direction: "up" }],
    field_diffs: [],
    must_check_rows: [
      { key: "policy_period", label: "Policy Period", values: { existing_policy: "01/01/2026 → 11/01/2026", renewal_quotation: "12/01/2026 → 11/01/2027", renewal_policy: null }, status: "match", delta_text: "Continuous", period_continuity_by_slot: { renewal_quotation: { text: "Continuous (+1d)", is_mismatch: false }, renewal_policy: { text: null, is_mismatch: false } } },
      { key: "location_no", label: "Location No.", values: { existing_policy: "Loc 01", renewal_quotation: "Loc 02", renewal_policy: null }, status: "mismatch", delta_text: null },
      { key: "situation_of_risk", label: "Situation of Risk", values: { existing_policy: "Lot 453", renewal_quotation: "Lot 453", renewal_policy: null }, status: "match", delta_text: null },
      { key: "construction_class", label: "Construction", values: { existing_policy: "C1A", renewal_quotation: "C1A", renewal_policy: null }, status: "match", delta_text: null },
      { key: "occupied_as", label: "Occupied As", values: { existing_policy: "Warehouse", renewal_quotation: "Warehouse", renewal_policy: null }, status: "match", delta_text: null },
      { key: "piam_code", label: "PIAM Code", values: { existing_policy: "1204", renewal_quotation: "1204", renewal_policy: null }, status: "match", delta_text: null },
      { key: "property_insured_items", label: "Property Insured Items", values: { existing_policy: "1 item(s)", renewal_quotation: "1 item(s)", renewal_policy: null }, status: "match", delta_text: "1 item(s)" },
      { key: "sum_insured_totals", label: "Total Sum Insured", values: { existing_policy: "RM 1,000,000.00", renewal_quotation: "RM 1,000,000.00", renewal_policy: null }, status: "match", delta_text: "RM 0.00", delta_by_slot: { renewal_quotation: "RM 0.00", renewal_policy: null } },
      { key: "gross_premium", label: "Gross Premium", values: { existing_policy: "RM 916.67", renewal_quotation: "RM 1,148.15", renewal_policy: null }, status: "mismatch", delta_text: "+RM 231.48", delta_by_slot: { renewal_quotation: "+RM 231.48", renewal_policy: null } },
      { key: "total_due", label: "Total Due", values: { existing_policy: "RM 1,000.00", renewal_quotation: "RM 1,250.00", renewal_policy: null }, status: "mismatch", delta_text: "+RM 250.00", delta_by_slot: { renewal_quotation: "+RM 250.00", renewal_policy: null } },
      { key: "chargeable_perils", label: "Chargeable Perils", values: { existing_policy: "1 chargeable", renewal_quotation: "0 chargeable", renewal_policy: null }, status: "mismatch", delta_text: "Mismatch!" },
    ],
    issue_counts: { material_diff_count: 5, critical_alert_count: 2, minor_wording_count: 1, structured_material_count: 5 },
    material_diff_count: 5,
    critical_alert_count: 2,
    property_item_diffs: [],
    peril_diffs: [
      { key: "FP012B", canonical_code: "FP012B", title: "Flood / Storm & Tempest", charge_type: "chargeable", values: { existing_policy: "FP012B · Included", renewal_quotation: null, renewal_policy: null }, status: "dropped", severity: "critical" },
    ],
    pair_views: {
      existing_vs_quote: {
        base_slot: "existing_policy",
        target_slot: "renewal_quotation",
        mismatch_count: 4,
        material_diff_count: 4,
        must_check_rows: [
          { key: "policy_period", label: "Policy Period", values: { existing_policy: "01/01/2026 → 11/01/2026", renewal_quotation: "12/01/2026 → 11/01/2027", renewal_policy: null }, status: "match", delta_text: "Continuous", period_continuity_by_slot: { renewal_quotation: { text: "Continuous (+1d)", is_mismatch: false } } },
          { key: "location_no", label: "Location No.", values: { existing_policy: "Loc 01", renewal_quotation: "Loc 02", renewal_policy: null }, status: "mismatch", delta_text: null },
          { key: "situation_of_risk", label: "Situation of Risk", values: { existing_policy: "Lot 453, Jalan Industri, Johor Bahru", renewal_quotation: "Lot 453, Jln Industri, Johor Bahru", renewal_policy: null }, status: "match", semantic_verdict: "minor_wording", semantic_reason: "Minor abbreviation nuance", delta_text: null },
          { key: "construction_class", label: "Construction", values: { existing_policy: "C1A", renewal_quotation: "C1A", renewal_policy: null }, status: "match", delta_text: null },
          { key: "occupied_as", label: "Occupied As", values: { existing_policy: "Warehouse", renewal_quotation: "Warehouse", renewal_policy: null }, status: "match", delta_text: null },
          { key: "piam_code", label: "PIAM Code", values: { existing_policy: "1204", renewal_quotation: "1204", renewal_policy: null }, status: "match", delta_text: null },
          { key: "sum_insured_totals", label: "Total Sum Insured", values: { existing_policy: "RM 1,000,000.00", renewal_quotation: "RM 1,000,000.00", renewal_policy: null }, status: "match", delta_text: "RM 0.00" },
          { key: "gross_premium", label: "Gross Premium", values: { existing_policy: "RM 916.67", renewal_quotation: "RM 1,148.15", renewal_policy: null }, status: "mismatch", delta_text: "+RM 231.48" },
          { key: "total_due", label: "Total Due", values: { existing_policy: "RM 1,000.00", renewal_quotation: "RM 1,250.00", renewal_policy: null }, status: "mismatch", delta_text: "+RM 250.00" },
        ],
        field_diffs: [],
        property_item_diffs: [],
        peril_diffs: [],
      },
      existing_vs_policy: {
        base_slot: "existing_policy",
        target_slot: "renewal_policy",
        mismatch_count: 2,
        material_diff_count: 2,
        must_check_rows: [
          { key: "policy_period", label: "Policy Period", values: { existing_policy: "01/01/2026 → 11/01/2026", renewal_quotation: null, renewal_policy: "12/01/2026 → 11/01/2027" }, status: "match", delta_text: "Continuous", period_continuity_by_slot: { renewal_policy: { text: "Continuous (+1d)", is_mismatch: false } } },
          { key: "location_no", label: "Location No.", values: { existing_policy: "Loc 01", renewal_quotation: null, renewal_policy: "Loc 01" }, status: "match", delta_text: null },
          { key: "situation_of_risk", label: "Situation of Risk", values: { existing_policy: "Lot 453, Jalan Industri, Johor Bahru", renewal_quotation: null, renewal_policy: "Lot 453, Jalan Industri, Johor Bahru" }, status: "match", delta_text: null },
          { key: "construction_class", label: "Construction", values: { existing_policy: "C1A", renewal_quotation: null, renewal_policy: "C1A" }, status: "match", delta_text: null },
          { key: "occupied_as", label: "Occupied As", values: { existing_policy: "Warehouse", renewal_quotation: null, renewal_policy: "Warehouse" }, status: "match", delta_text: null },
          { key: "piam_code", label: "PIAM Code", values: { existing_policy: "1204", renewal_quotation: null, renewal_policy: "1204" }, status: "match", delta_text: null },
          { key: "sum_insured_totals", label: "Total Sum Insured", values: { existing_policy: "RM 1,000,000.00", renewal_quotation: null, renewal_policy: "RM 1,000,000.00" }, status: "match", delta_text: "RM 0.00" },
          { key: "gross_premium", label: "Gross Premium", values: { existing_policy: "RM 916.67", renewal_quotation: null, renewal_policy: "RM 1,148.15" }, status: "mismatch", delta_text: "+RM 231.48" },
          { key: "total_due", label: "Total Due", values: { existing_policy: "RM 1,000.00", renewal_quotation: null, renewal_policy: "RM 1,250.00" }, status: "mismatch", delta_text: "+RM 250.00" },
        ],
        field_diffs: [],
        property_item_diffs: [],
        peril_diffs: [],
      },
      quote_vs_policy: {
        base_slot: "renewal_quotation",
        target_slot: "renewal_policy",
        mismatch_count: 1,
        material_diff_count: 1,
        must_check_rows: [
          { key: "location_no", label: "Location No.", values: { existing_policy: null, renewal_quotation: "Loc 02", renewal_policy: "Loc 01" }, status: "mismatch", delta_text: null },
          { key: "total_due", label: "Total Due", values: { existing_policy: null, renewal_quotation: "RM 1,250.00", renewal_policy: "RM 1,250.00" }, status: "match", delta_text: "RM 0.00" },
        ],
        field_diffs: [],
        property_item_diffs: [],
        peril_diffs: [],
      },
    },
    ai_comparison: null,
  },
};

const TINY_PDF = Buffer.from(
  "JVBERi0xLjcKJcK1wrYKCjEgMCBvYmoKPDwvVHlwZS9DYXRhbG9nL1BhZ2VzIDIgMCBSPj4KZW5kb2JqCgoyIDAgb2JqCjw8L1R5cGUvUGFnZXMvQ291bnQgMS9LaWRzWzQgMCBSXT4+CmVuZG9iagoKMyAwIG9iago8PC9Gb250PDwvaGVsdiA1IDAgUj4+Pj4KZW5kb2JqCgoyIDAgb2Jq".slice(0, 0) +
    "JVBERi0xLjcKJcK1wrYKCjEgMCBvYmoKPDwvVHlwZS9DYXRhbG9nL1BhZ2VzIDIgMCBSPj4KZW5kb2JqCgoyIDAgb2JqCjw8L1R5cGUvUGFnZXMvQ291bnQgMS9LaWRzWzQgMCBSXT4+CmVuZG9iagoKMyAwIG9iago8PC9Gb250PDwvaGVsdiA1IDAgUj4+Pj4KZW5kb2JqCgo0IDAgb2JqCjw8L1R5cGUvUGFnZS9NZWRpYUJveFswIDAgNDAwIDUwMF0vUm90YXRlIDAvUmVzb3VyY2VzIDMgMCBSL1BhcmVudCAyIDAgUi9Db250ZW50c1s2IDAgUl0+PgplbmRvYmoKCjUgMCBvYmoKPDwvVHlwZS9Gb250L1N1YnR5cGUvVHlwZTEvQmFzZUZvbnQvSGVsdmV0aWNhL0VuY29kaW5nL1dpbkFuc2lFbmNvZGluZz4+CmVuZG9iagoKNiAwIG9iago8PC9MZW5ndGggMTM4L0ZpbHRlci9GbGF0ZURlY29kZT4+CnN0cmVhbQp42kWMuwoCQQxF+3xF/sC8JrMLYrFgYydMJxayzmChhY3f710bSXGTcw+hNy2NlAWjXIRDhNuLdo/+/LAat8GXfaw50lNr5Iytm0TP4TfkrzFxcTMpEnNo3MEdPLJsjqsb+kBf8cOy5JSjlupZwGzzXW2FFz5ZR/75jCvB0uvh2k50bHSmL764KQkKZW5kc3RyZWFtCmVuZG9iagoKeHJlZgowIDcKMDAwMDAwMDAwMCAwMDAwMSBmIAowMDAwMDAwMDE2IDAwMDAwIG4gCjAwMDAwMDAwNjIgMDAwMDAgbiAKMDAwMDAwMDExNCAwMDAwMCBuIAowMDAwMDAwMTU1IDAwMDAwIG4gCjAwMDAwMDAyNjIgMDAwMDAgbiAKMDAwMDAwMDM1MSAwMDAwMCBuIAoKdHJhaWxlcgo8PC9TaXplIDcvUm9vdCAxIDAgUi9JRFs8NjJDMkE0MUUxNTA0MTZDMkJENzIyRTE4QzM5QzNGQzI+PDc3NjVEQzk5ODZERDdENDFBRUUxRUVEODE3Q0Q1RjYyPl0+PgpzdGFydHhyZWYKNTU4CiUlRU9GCg==",
  "base64",
);

async function installNonMotorMocks(
  page: Page,
  tracker: {
    rulePutBodies: Array<Record<string, unknown>>;
    deleteForeverCalled: boolean;
    notifQueries: string[];
    verifyBodies?: Array<Record<string, unknown>>;
    extractUrls?: string[];
    extractAllUrls?: string[];
    bulkBodies?: Array<Record<string, unknown>>;
    locateQueries?: string[];
    intakeResolved?: Array<Record<string, unknown>>;
  },
) {
  let currentRule = { ...MOCK_RULE };
  let intakeItems = [
    {
      id: "item-ok-1",
      batch_id: "batch-1",
      original_filename: "BCB_Fire_2026_Active.pdf",
      sha256: "1".repeat(64),
      file_size_bytes: 245760,
      page_count: 4,
      has_pdf: true,
      tenure_label: "1 year",
      item_status: "auto_routed",
      detected_doc_role: "active_existing_policy",
      detected_insured_name: "BCB HEIGHTS SDN. BHD.",
      detected_policy_no: "JKW000237/26-01",
      detected_insurer_name: "Liberty General",
      detected_class_slug: "fire",
      detected_period_from: "2026-01-01",
      detected_period_to: "2026-12-31",
      match_confidence: "high",
      match_reason: "Active policy filed in Renewal Ledger.",
      matched_client_id: "client-1",
      matched_program_id: "prog-1",
      matched_session_id: "sess-1",
      target_slot: "existing_policy",
      error_message: null,
      created_at: "2026-12-22T02:00:00Z",
      updated_at: "2026-12-22T02:01:00Z",
    },
    {
      id: "item-dup-1",
      batch_id: "batch-1",
      original_filename: "BCB_Fire_2026_Copy.pdf",
      sha256: "1".repeat(64),
      file_size_bytes: 245760,
      page_count: 4,
      item_status: "duplicate_skipped",
      detected_doc_role: "unknown",
      detected_insured_name: null,
      detected_policy_no: null,
      detected_insurer_name: null,
      detected_class_slug: null,
      detected_period_from: null,
      detected_period_to: null,
      match_confidence: "high",
      match_reason: "Already uploaded in 'BCB HEIGHTS SDN BHD' — skipped duplicate.",
      matched_client_id: null,
      matched_program_id: null,
      matched_session_id: null,
      target_slot: null,
      error_message: null,
      created_at: "2026-12-22T02:00:01Z",
      updated_at: "2026-12-22T02:00:01Z",
    },
    {
      id: "item-rev-1",
      batch_id: "batch-1",
      original_filename: "BCB_Fire_2027_Quote_QBE.pdf",
      sha256: "2".repeat(64),
      file_size_bytes: 192000,
      page_count: 3,
      has_pdf: true,
      tenure_label: "1 year",
      item_status: "needs_verification",
      detected_doc_role: "renewal_quote",
      detected_insured_name: "BCB HEIGHTS SDN. BHD.",
      detected_policy_no: "JKW000237/26-01",
      detected_insurer_name: "QBE Insurance",
      detected_class_slug: "fire",
      detected_period_from: "2027-01-01",
      detected_period_to: "2027-12-31",
      match_confidence: "medium",
      match_reason: "Insurer changed from 'Liberty General' to 'QBE Insurance' — please confirm if this renews the same policy.",
      matched_client_id: "client-1",
      matched_program_id: "prog-1",
      matched_session_id: "sess-1",
      target_slot: "renewal_quotation",
      error_message: null,
      created_at: "2026-12-22T02:00:02Z",
      updated_at: "2026-12-22T02:01:02Z",
    },
    {
      id: "item-motor-1",
      batch_id: "batch-1",
      original_filename: "WXY1234_PrivateCar.pdf",
      sha256: "3".repeat(64),
      file_size_bytes: 118000,
      page_count: 2,
      item_status: "rejected_non_scope",
      detected_doc_role: "misfiled_motor",
      detected_insured_name: null,
      detected_policy_no: null,
      detected_insurer_name: "Etiqa",
      detected_class_slug: null,
      detected_period_from: null,
      detected_period_to: null,
      match_confidence: "high",
      match_reason: "This looks like a Motor Insurance PDF — please upload it in the Motor Portal.",
      matched_client_id: null,
      matched_program_id: null,
      matched_session_id: null,
      target_slot: null,
      error_message: null,
      created_at: "2026-12-22T02:00:03Z",
      updated_at: "2026-12-22T02:01:03Z",
    },
  ];
  const makeBatchPayload = () => {
    const reviewCnt = intakeItems.filter((i) => i.item_status === "needs_verification").length;
    return {
      id: "batch-1",
      label: "BCB Folder 2022–2027",
      archive_fast_mode: true,
      status: reviewCnt > 0 ? "needs_review" : "completed",
      total_files: intakeItems.length,
      duplicate_count: intakeItems.filter((i) => i.item_status === "duplicate_skipped").length,
      processed_count: intakeItems.filter((i) => i.item_status !== "queued" && i.item_status !== "duplicate_skipped").length,
      needs_review_count: reviewCnt,
      archive_routed_count: 0,
      active_routed_count: intakeItems.filter((i) => i.item_status === "auto_routed").length,
      rejected_count: intakeItems.filter((i) => i.item_status === "rejected_non_scope").length,
      created_by_email: "nm.admin@risklocker.test",
      created_at: "2026-12-22T02:00:00Z",
      updated_at: "2026-12-22T02:01:05Z",
      completed_at: null,
      items: intakeItems,
    };
  };
  const MOCK_CLIENTS = [
    {
      id: "client-1",
      display_name: "BCB HEIGHTS SDN. BHD.",
      brn_or_nric: "201801002345",
      primary_contact_name: "Tan Wei Ming",
      primary_contact_email: "admin@bcbheights.my",
      primary_contact_phone: "07-5558899",
      notes: "Annual Fire renewal every January.",
      program_count: 1,
      active_cycle_count: 1,
      archived_cycle_count: 2,
      total_active_sum_insured: "RM 1,000,000.00",
      total_active_due: "RM 1,250.00",
      earliest_active_expiry: "2026-12-31",
      classes: ["Fire & Property"],
      insurers: ["Liberty General"],
      updated_at: "2026-12-22T02:00:00Z",
    },
    {
      id: "client-2",
      display_name: "BCB Heights Sdn Bhd (Old)",
      brn_or_nric: null,
      primary_contact_name: null,
      primary_contact_email: null,
      primary_contact_phone: null,
      notes: "",
      program_count: 0,
      active_cycle_count: 0,
      archived_cycle_count: 0,
      total_active_sum_insured: "RM 0.00",
      total_active_due: "RM 0.00",
      earliest_active_expiry: null,
      classes: [],
      insurers: [],
      updated_at: "2026-12-20T02:00:00Z",
    },
  ];
  await page.route("**/api/**", (route) => {
    const url = route.request().url();
    const method = route.request().method();
    if (url.includes("/pdf/locate")) {
      tracker.locateQueries?.push(url);
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          page: 1,
          total_pages: 1,
          match_kind: "exact",
          query_used: "Loc 02",
          boxes: [{ x0: 0.1, y0: 0.15, x1: 0.42, y1: 0.22 }],
          all_matches: [{ page: 1, count: 1, first_y: 0.15 }],
        }),
      });
    }
    if (url.includes("/pdf/annotated") || url.endsWith("/pdf")) {
      return route.fulfill({ status: 200, contentType: "application/pdf", body: TINY_PDF });
    }
    if (url.includes("/api/auth/me")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_ADMIN_USER) });
    if (url.includes("/api/notifications/unread-count")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ unread_count: 1 }) });
    if (url.includes("/api/notifications")) {
      tracker.notifQueries.push(url);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ notifications: [{ id: "n1", event_type: "renewal_alert", title: "Fire Renewal Due", body: "JKW000237/26-01", portal: "non_motor", read_at: null, delivery_state: "sent", created_at: "2026-12-15T10:00:00Z" }] }) });
    }
    if (url.includes("/api/realtime/live-staff")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ staff: [] }) });
    if (url.includes("/api/realtime/events")) return route.fulfill({ status: 200, contentType: "text/event-stream", body: "retry: 60000\n: ok\n\n" });
    if (url.includes("/api/realtime/activity")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true }) });
    if (url.includes("/api/users")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ users: [] }) });
    if (url.includes("/api/non-motor/health")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "Ready", portal: "non_motor", database_isolated: true, schema_stage: "ledger_v3", storage_bucket: "risklocker-nonmotor-pdfs", ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    if (url.includes("/api/non-motor/activity")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          running_count: 1,
          running: [
            {
              id: "doc:doc-run-1",
              kind: "extraction",
              session_id: "sess-1",
              session_title: "BCB HEIGHTS SDN BHD",
              slot: "renewal_quotation",
              slot_label: "02 Renewal Quote",
              filename: "quote.pdf",
              page_count: 5,
              status: "extracting",
              progress_pct: 58,
              stage_label: "Reading PDF pages...",
              started_at: "2026-12-22T07:00:00Z",
              completed_at: null,
              updated_at: "2026-12-22T07:00:20Z",
              duration_seconds: null,
              error: null,
            },
          ],
          recent: [
            {
              id: "doc:doc-done-1",
              kind: "extraction",
              session_id: "sess-1",
              session_title: "BCB HEIGHTS SDN BHD",
              slot: "existing_policy",
              slot_label: "01 Existing Policy",
              filename: "existing.pdf",
              page_count: 2,
              status: "ready",
              progress_pct: 100,
              stage_label: "Finished",
              started_at: "2026-12-22T06:58:00Z",
              completed_at: "2026-12-22T06:58:18Z",
              updated_at: "2026-12-22T06:58:18Z",
              duration_seconds: 18,
              error: null,
            },
            {
              id: "doc:doc-fail-1",
              kind: "extraction",
              session_id: "sess-1",
              session_title: "Old Fire Deal",
              slot: "renewal_policy",
              slot_label: "03 Renewal Policy",
              filename: "broken.pdf",
              page_count: 3,
              status: "failed",
              progress_pct: 0,
              stage_label: "Needs attention",
              started_at: "2026-12-22T06:50:00Z",
              completed_at: null,
              updated_at: "2026-12-22T06:50:10Z",
              duration_seconds: null,
              error: "Temporary timeout — please retry.",
            },
          ],
        }),
      });
    }
    if (url.includes("/api/non-motor/sessions/sess-new/documents/swap") && method === "POST") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...MOCK_SESSION_DETAIL,
          id: "sess-new",
          title: "Fresh Policy Deal",
          ready_count: 0,
          uploaded_count: 2,
          comparison_status: "idle",
          comparison_summary: undefined,
          documents: {
            existing_policy: { ...MOCK_SESSION_DETAIL.documents.renewal_quotation, id: "n-2", slot: "existing_policy", extraction_status: "uploaded", extraction_meta: { placement: { reason: "Swapped into 01 Existing Policy" } } },
            renewal_quotation: { ...MOCK_SESSION_DETAIL.documents.existing_policy, id: "n-1", slot: "renewal_quotation", extraction_status: "uploaded", extraction_meta: { placement: { reason: "Swapped into 02 Renewal Quote" } } },
            renewal_policy: null,
          },
        }),
      });
    }
    if (url.includes("/api/non-motor/sessions/sess-new")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...MOCK_SESSION_DETAIL,
          id: "sess-new",
          title: "Fresh Policy Deal",
          ready_count: 0,
          uploaded_count: 2,
          comparison_status: "idle",
          comparison_summary: undefined,
          documents: {
            existing_policy: { ...MOCK_SESSION_DETAIL.documents.existing_policy, id: "n-1", extraction_status: "uploaded", extraction_meta: { placement: { reason: "Earlier policy date (31/12/2025)" } } },
            renewal_quotation: { ...MOCK_SESSION_DETAIL.documents.renewal_quotation, id: "n-2", extraction_status: "uploaded", extraction_meta: { placement: { reason: "Detected as a Quotation / Renewal Offer" } } },
            renewal_policy: null,
          },
        }),
      });
    }
    if (url.includes("/api/non-motor/pics")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ pics: [{ id: "u-pic-1", name: "Aisyah NM", email: "aisyah@risklocker.test", portal_role: "admin" }] }) });
    if (url.includes("/api/non-motor/ledger")) {
      const isArchive = url.includes("urgency=archive");
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          sessions: isArchive ? [MOCK_ARCHIVED_ITEM] : [MOCK_SESSION_ITEM],
          counts: { all: 1, expiring_90: 1, urgent_60: 1, urgent_30: 1, open_warnings: 0, quote_check: 1, policy_check: 0, verified: 0, archive: 1, not_renewing: 0 },
        }),
      });
    }
    if (url.includes("/api/non-motor/sessions/bulk") && method === "POST") {
      const body = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
      tracker.bulkBodies?.push(body);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, action: body.action, affected_count: 1 }) });
    }
    if (url.includes("/api/non-motor/sessions/sess-1/extract-all") && method === "POST") {
      tracker.extractAllUrls?.push(url);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SESSION_DETAIL) });
    }
    if (url.includes("/api/non-motor/intake/items/") && url.endsWith("/pdf")) {
      return route.fulfill({ status: 200, contentType: "application/pdf", body: TINY_PDF });
    }
    if (url.includes("/api/non-motor/intake/items/") && method === "PATCH") {
      const id = url.split("/api/non-motor/intake/items/")[1].split("?")[0];
      const body = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
      intakeItems = intakeItems.map((it) => (it.id === id ? { ...it, ...body } : it));
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(makeBatchPayload()) });
    }
    if (url.includes("/api/non-motor/intake/items/") && method === "DELETE") {
      const id = url.split("/api/non-motor/intake/items/")[1].split("?")[0];
      intakeItems = intakeItems.filter((it) => it.id !== id);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(makeBatchPayload()) });
    }
    if (url.includes("/api/non-motor/intake/batches/batch-1/confirm-all") && method === "POST") {
      intakeItems = intakeItems.map((it) =>
        it.item_status === "needs_verification"
          ? { ...it, item_status: "auto_routed", match_reason: "Confirmed and added to Ledger." }
          : it,
      );
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ batch: makeBatchPayload(), confirmed_count: 1 }) });
    }
    if (url.includes("/api/non-motor/intake/items/") && url.endsWith("/resolve") && method === "POST") {
      const body = JSON.parse(route.request().postData() || "{}") as { action?: string };
      tracker.intakeResolved?.push(body);
      intakeItems = intakeItems.map((it) =>
        it.id === "item-rev-1" && body.action === "confirm_link"
          ? { ...it, item_status: "auto_routed", match_reason: "Confirmed and linked by staff." }
          : it,
      );
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(makeBatchPayload()) });
    }
    if (url.includes("/api/non-motor/intake/batches/batch-1")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(makeBatchPayload()) });
    }
    if (url.includes("/api/non-motor/intake/batches")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ batches: [makeBatchPayload()] }) });
    }
    if (url.includes("/api/non-motor/clients/client-1")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          client: MOCK_CLIENTS[0],
          programs: [
            {
              id: "prog-1",
              program_name: "Fire & Property · Lot 453, Johor Bahru",
              class_slug: "fire",
              master_policy_no_norm: "JKW000237",
              insurer_name: "Liberty General Insurance Berhad",
              risk_location_short: "Lot 453, Jalan Industri",
              is_active: true,
              cycles: [
                { id: "sess-2023", title: "Cycle 2023", policy_class: "Fire & Property", policy_no: "JKW000237/23-01", existing_policy_no: "JKW000237/23-01", renewal_quote_no: null, renewal_policy_no: null, insurer_name: "Liberty General", risk_location_short: "Lot 453", cycle_year: 2023, period_from: "2023-01-01", period_to: "2023-12-31", sum_insured: "RM 850,000.00", total_due: "RM 920.00", workflow_stage: "verified_complete", status: "archived", is_historical_archive: true, archive_reason: "superseded_by_renewal", final_locked: true, previous_session_id: null, mismatch_count: 0, open_warnings_count: 0, days_until_expiry: null, urgency: "archived", urgency_label: "Archived · 2023" },
                { id: "sess-2024", title: "Cycle 2024", policy_class: "Fire & Property", policy_no: "JKW000237/24-01", existing_policy_no: "JKW000237/24-01", renewal_quote_no: null, renewal_policy_no: null, insurer_name: "Liberty General", risk_location_short: "Lot 453", cycle_year: 2024, period_from: "2024-01-01", period_to: "2024-12-31", sum_insured: "RM 950,000.00", total_due: "RM 980.00", workflow_stage: "verified_complete", status: "archived", is_historical_archive: true, archive_reason: "superseded_by_renewal", final_locked: true, previous_session_id: "sess-2023", mismatch_count: 0, open_warnings_count: 0, days_until_expiry: null, urgency: "archived", urgency_label: "Archived · 2024" },
                { id: "sess-1", title: "Cycle 2026", policy_class: "Fire & Property", policy_no: "JKW000237/26-01", existing_policy_no: "JKW000237/26-01", renewal_quote_no: "Q-2027-01", renewal_policy_no: null, insurer_name: "Liberty General", risk_location_short: "Lot 453", cycle_year: 2026, period_from: "2026-01-01", period_to: "2026-12-31", sum_insured: "RM 1,000,000.00", total_due: "RM 1,250.00", workflow_stage: "quote_uploaded", status: "in_progress", is_historical_archive: false, archive_reason: null, final_locked: false, previous_session_id: "sess-2024", mismatch_count: 2, open_warnings_count: 0, days_until_expiry: 18, urgency: "urgent_30", urgency_label: "18d left" },
              ],
            },
          ],
        }),
      });
    }
    if (url.includes("/api/non-motor/clients")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clients: MOCK_CLIENTS, total: MOCK_CLIENTS.length }) });
    }
    if (url.includes("/api/non-motor/sessions/sess-1/verify-stage") && method === "POST") {
      const body = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
      tracker.verifyBodies?.push(body);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...MOCK_SESSION_DETAIL, workflow_stage: body.stage || "verified_complete", next_session_id: "sess-next-1" }) });
    }
    if (url.includes("/api/non-motor/sessions/sess-1/documents/renewal_quotation/extract") && method === "POST") {
      tracker.extractUrls?.push(url);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SESSION_DETAIL) });
    }
    if (url.includes("/api/non-motor/sessions/sess-1/amendment-report")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          session_id: "sess-1",
          pair: "existing_vs_quote",
          base_slot: "existing_policy",
          target_slot: "renewal_quotation",
          pdf_scanned: true,
          total_pages: 14,
          issue_count: 1,
          matched_count: 9,
          issues: [
            {
              id: "mc:location_no",
              category: "Must-Check",
              severity: "warning",
              field: "Location No.",
              found: "Loc 02",
              expected: "Loc 01",
              delta: null,
              occurrences: [
                { page: 1, snippet: "Location No. Loc 02" },
                { page: 3, snippet: "Location No. Loc 02" },
                { page: 8, snippet: "Location No. Loc 02" },
                { page: 14, snippet: "Location No. Loc 02" },
              ],
              occurrence_count: 4,
            },
          ],
          notepad_text: "1. Location No. [4 place(s): p.1, p.3, p.8, p.14]",
          email_text: "1. Location No.: update Loc 02 to Loc 01",
          tsv_text: "#\tField\tFound\tShould Be\tPages Found\n1\tLocation No.\tLoc 02\tLoc 01\tp.1, p.3, p.8, p.14",
        }),
      });
    }
    if (url.includes("/api/non-motor/sessions/sess-1/lock") && method === "POST") {
      const body = JSON.parse(route.request().postData() || "{}") as { locked?: boolean };
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...MOCK_SESSION_DETAIL,
          final_locked_at: body.locked ? "2026-12-21T08:00:00Z" : null,
          final_locked_by: body.locked ? "nm.admin@risklocker.test" : null,
        }),
      });
    }
    if (url.includes("/api/non-motor/sessions/sess-1")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SESSION_DETAIL) });
    if (url.includes("/api/non-motor/settings/clause-rules/") && method === "PUT") {
      const body = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
      tracker.rulePutBodies.push(body);
      currentRule = { ...currentRule, match_base_prefix: Boolean(body.match_base_prefix) };
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ settings: { renewal_thresholds: { prepare_days: 90, issue_window_days: 60, urgent_days: 30 }, must_check_policy: { strict_char_diff_fields: [] } }, clause_rules: [currentRule], ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    }
    if (url.includes("/api/non-motor/studio/clause-rules/") && method === "PUT") {
      const body = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
      tracker.rulePutBodies.push(body);
      currentRule = { ...currentRule, match_base_prefix: Boolean(body.match_base_prefix) };
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          classes: [
            {
              id: "cls-fire",
              slug: "fire",
              name: "Fire & Property",
              category_group: "property",
              description: "Fire & Industrial All Risks",
              detection_hints: ["Fire Insurance"],
              is_system: true,
              is_active: true,
              display_order: 10,
              sections: [
                {
                  id: "sec-id",
                  class_id: "cls-fire",
                  slug: "identity",
                  title: "Policy Identity",
                  section_kind: "scalar_fields",
                  is_core: true,
                  is_active: true,
                  default_collapsed: false,
                  display_order: 10,
                  rows: [
                    {
                      id: "row-pol",
                      section_id: "sec-id",
                      field_key: "policy_no",
                      label: "Policy / Quote No.",
                      value_type: "text",
                      is_must_check: true,
                      compare_mode: "exact",
                      hide_when_empty: false,
                      ai_extraction_hint: "Extract exact policy or quotation number.",
                      is_active: true,
                      display_order: 10,
                    },
                  ],
                },
              ],
            },
          ],
          clause_rules: [{ ...currentRule, class_id: "cls-fire", class_slug: "fire", class_name: "Fire & Property", insurer_slug: null }],
          insurer_profiles: [
            {
              id: "prof-liberty",
              slug: "liberty",
              name: "Liberty General",
              aliases: ["Liberty"],
              producer_hints: ["PDFium"],
              layout_notes: "Base-14 Helvetica portal schedules.",
              is_active: true,
            },
          ],
          learned_patterns: [],
        }),
      });
    }
    if (url.includes("/api/non-motor/studio/bootstrap")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          classes: [
            {
              id: "cls-fire",
              slug: "fire",
              name: "Fire & Property",
              category_group: "property",
              description: "Fire & Industrial All Risks",
              detection_hints: ["Fire Insurance"],
              is_system: true,
              is_active: true,
              display_order: 10,
              sections: [
                {
                  id: "sec-id",
                  class_id: "cls-fire",
                  slug: "identity",
                  title: "Policy Identity",
                  section_kind: "scalar_fields",
                  is_core: true,
                  is_active: true,
                  default_collapsed: false,
                  display_order: 10,
                  rows: [
                    {
                      id: "row-pol",
                      section_id: "sec-id",
                      field_key: "policy_no",
                      label: "Policy / Quote No.",
                      value_type: "text",
                      is_must_check: true,
                      compare_mode: "exact",
                      hide_when_empty: false,
                      ai_extraction_hint: "Extract exact policy or quotation number.",
                      is_active: true,
                      display_order: 10,
                    },
                  ],
                },
              ],
            },
          ],
          clause_rules: [{ ...currentRule, class_id: "cls-fire", class_slug: "fire", class_name: "Fire & Property", insurer_slug: null }],
          insurer_profiles: [
            {
              id: "prof-liberty",
              slug: "liberty",
              name: "Liberty General",
              aliases: ["Liberty"],
              producer_hints: ["PDFium"],
              layout_notes: "Base-14 Helvetica portal schedules.",
              is_active: true,
            },
          ],
          learned_patterns: [],
        }),
      });
    }
    if (url.includes("/api/non-motor/settings")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ settings: { renewal_thresholds: { prepare_days: 90, issue_window_days: 60, urgent_days: 30 }, must_check_policy: { strict_char_diff_fields: [] } }, clause_rules: [currentRule], ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    if (url.includes("/api/non-motor/trash/delete-forever")) {
      tracker.deleteForeverCalled = true;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, deleted: 1 }) });
    }
    if (url.includes("/api/non-motor/trash")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ sessions: [{ id: "tr-1", title: "Trashed Fire Deal", existing_policy_no: "POL-OLD-99", policy_class: "Fire & Property", deleted_at: "2026-12-15T09:00:00Z" }], documents: [{ id: "td-1", session_id: "sess-1", session_title: "BCB HEIGHTS SDN BHD", existing_policy_no: "JKW000237/26-01", slot: "renewal_quotation", original_filename: "quote_v1.pdf", page_count: 5, revision_number: 1, delete_reason: "replaced_revision", has_active_slot_doc: true, active_slot_filename: "quote.pdf", active_slot_revision: 2, deleted_at: "2026-12-15T09:30:00Z" }] }) });
    if (url.includes("/api/non-motor/copilot/status")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ai_ready: true, dedicated_non_motor_keys_count: 1, total_rpd_remaining: 480 }) });
    if (url.includes("/api/non-motor/copilot/threads")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ threads: [] }) });
    if (url.includes("/api/non-motor/copilot/memories")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ memories: [] }) });
    if (url.includes("/api/non-motor/copilot/skills")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ skills: [] }) });
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({}) });
  });
}

test.describe("Non-Motor Portal E2E Verification", () => {
  test("Ledger, Settings 4 tabs + Family Match toggle, and Trash ConfirmDialog purge work cleanly", async ({ page, context }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    page.on("response", (r) => { if (r.status() >= 500) serverErrors.push(`${r.status()} ${r.url()}`); });

    await context.addCookies([{ name: "risklocker_session", value: "mock-nm", domain: "127.0.0.1", path: "/", httpOnly: true, sameSite: "Lax" }]);
    const tracker: { rulePutBodies: Array<Record<string, unknown>>; deleteForeverCalled: boolean; notifQueries: string[]; verifyBodies?: Array<Record<string, unknown>>; extractUrls?: string[] } = {
      rulePutBodies: [],
      deleteForeverCalled: false,
      notifQueries: [],
      verifyBodies: [],
      extractUrls: [],
    };
    await installNonMotorMocks(page, tracker);

    await page.goto("/non-motor");
    await expect(page.getByText("JKW000237/26-01")).toBeVisible();
    await expect(page.getByText("11 days")).toBeVisible();
    await expect(page.getByText("Expiry Timeline")).toBeVisible();
    await expect(page.getByLabel("Filter by insurer")).toBeVisible();
    await expect(page.getByText("NON-MOTOR OPERATIONS")).toBeVisible();
    await expect(page.getByRole("button", { name: "Open", exact: true }).first()).toBeInViewport();
    const tableOverflow = await page.evaluate(() => {
      const wrap = document.querySelector("table")?.parentElement;
      return wrap ? wrap.scrollWidth - wrap.clientWidth : 0;
    });
    expect(tableOverflow).toBeLessThanOrEqual(2);

    await page.goto("/non-motor/settings");
    await expect(page.getByRole("heading", { name: "Non-Motor Settings" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Non-Motor Renewal Reminder Windows" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Open Non-Motor Studio" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name: "Gemini AI Fleet" })).toHaveCount(0);
    await expect(page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name: "Workflow" })).toHaveCount(0);
    await page.getByRole("link", { name: "AI & Brain" }).click();
    await expect(page.getByText(/Saved Notes for AI Copilot/)).toBeVisible();

    await page.goto("/non-motor/studio");
    await expect(page.getByRole("heading", { name: "Non-Motor Studio" })).toBeVisible();
    await expect(page.getByRole("button", { name: /Insurance Types & Checklists/i })).toBeVisible();
    await expect(page.getByText("Policy / Quote No.").first()).toBeVisible();
    await expect(page.getByText("Field Name").first()).toBeVisible();
    await expect(page.getByText("Kind of Info").first()).toBeVisible();
    await expect(page.getByText("How to Check").first()).toBeVisible();
    await page.getByRole("button", { name: /Perils & Clauses/i }).click();
    await expect(page.getByRole("cell", { name: "FP012B", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Exact", exact: true }).click();
    await expect.poll(() => tracker.rulePutBodies.length).toBe(1);
    expect(tracker.rulePutBodies[0].match_base_prefix).toBe(true);
    await page.getByRole("button", { name: /Insurers & Learned Rules/i }).click();
    await expect(page.getByText("Liberty General").first()).toBeVisible();
    await expect(page.getByText("NON-MOTOR STUDIO", { exact: true })).toBeVisible();

    await page.goto("/non-motor/trash");
    await expect(page.getByText("Trashed Fire Deal")).toBeVisible();
    await page.getByRole("button", { name: "Delete Forever" }).click();
    await expect(page.getByText("Permanently delete from Non-Motor?")).toBeVisible();
    await page.getByRole("dialog").getByRole("button", { name: "Delete Forever" }).click();
    await expect.poll(() => tracker.deleteForeverCalled).toBe(true);
    expect(pageErrors).toEqual([]);
    expect(serverErrors).toEqual([]);
  });

  test("Phase 2 & 3 Workspace/Ledger/Trash controls: Rev 2, Approve auto-chain modal, skip_triage, Swap Restore & Bulk", async ({ page, context }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    await context.addCookies([{ name: "risklocker_session", value: "mock-nm", domain: "127.0.0.1", path: "/", httpOnly: true, sameSite: "Lax" }]);
    const tracker: { rulePutBodies: Array<Record<string, unknown>>; deleteForeverCalled: boolean; notifQueries: string[]; verifyBodies: Array<Record<string, unknown>>; extractUrls: string[] } = {
      rulePutBodies: [],
      deleteForeverCalled: false,
      notifQueries: [],
      verifyBodies: [],
      extractUrls: [],
    };
    await installNonMotorMocks(page, tracker);

    await page.goto("/non-motor");
    await expect(page.getByText("Interested: MAYBANK ISLAMIC BERHAD")).toBeVisible();
    await expect(page.getByText("2 sites")).toBeVisible();
    await expect(page.getByText("R2")).toBeVisible();
    await expect(page.getByRole("button", { name: /Not Renewing/i })).toBeVisible();
    await page.getByLabel("Select all visible deals").check();
    await expect(page.getByText("1 selected")).toBeVisible();

    await page.goto("/non-motor/sessions/sess-1");
    await expect(page.getByText("Rev 2").first()).toBeVisible();
    await page.getByRole("button", { name: /Endorsements, Class Details & Audit Log/i }).click();
    await expect(page.getByText("Promotional / Marketing Brochure")).toBeVisible();
    await page.getByRole("button", { name: "Re-Read All Pages (No Skip)" }).first().click();
    await expect.poll(() => tracker.extractUrls.some((u) => u.includes("skip_triage=true"))).toBe(true);

    await page.getByRole("button", { name: "Approve Issued Policy" }).click();
    await expect(page.getByText("Auto-create Next Renewal Cycle")).toBeVisible();
    await page.getByRole("dialog").getByRole("button", { name: "Approve & Seal Policy" }).click();
    await expect.poll(() => tracker.verifyBodies.length).toBe(1);
    expect(tracker.verifyBodies[0].auto_chain_next_renewal).toBe(true);
    await expect(page.getByRole("link", { name: /Open Next Cycle/i })).toBeVisible();

    await page.goto("/non-motor/trash");
    await page.getByRole("button", { name: /Replaced Revisions \(1\)/i }).click();
    await expect(page.getByText("quote_v1.pdf")).toBeVisible();
    await page.getByRole("button", { name: "Restore" }).click();
    await expect(page.getByText("Replace Active Slot PDF on Restore?")).toBeVisible();
    await page.keyboard.press("Escape");
    expect(pageErrors).toEqual([]);
  });

  test("Sticky rl_active_portal preserves Non-Motor sidebar on /inbox and Workspace renders 10 Must-Checks + Changes Only", async ({ page, context }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    await context.addCookies([{ name: "risklocker_session", value: "mock-nm", domain: "127.0.0.1", path: "/", httpOnly: true, sameSite: "Lax" }]);
    const tracker: { rulePutBodies: Array<Record<string, unknown>>; deleteForeverCalled: boolean; notifQueries: string[]; verifyBodies?: Array<Record<string, unknown>>; extractUrls?: string[]; locateQueries?: string[] } = {
      rulePutBodies: [],
      deleteForeverCalled: false,
      notifQueries: [],
      verifyBodies: [],
      extractUrls: [],
      locateQueries: [],
    };
    await installNonMotorMocks(page, tracker);

    await page.goto("/non-motor");
    await expect(page.getByText("NON-MOTOR OPERATIONS")).toBeVisible();
    await page.getByRole("link", { name: "Inbox" }).click();
    await expect(page.getByRole("heading", { name: "Inbox" })).toBeVisible();
    await expect(page.getByText("NON-MOTOR OPERATIONS")).toBeVisible();
    await expect(page.getByText("Fire Renewal Due")).toBeVisible();
    expect(tracker.notifQueries.some((u) => u.includes("portal=non_motor"))).toBe(true);

    await page.goto("/non-motor/sessions/sess-1");
    await expect(page.getByRole("button", { name: /Issues Triage/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Brief & Export/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Checkmarks/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Side-by-Side Text/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Problems First/i })).toBeVisible();
    await page.getByRole("button", { name: "More workspace actions" }).click();
    await expect(page.getByRole("button", { name: "Re-detect All PDFs" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Lock as Final" })).toBeVisible();
    await page.getByRole("button", { name: "Lock as Final" }).click();
    await page.getByRole("button", { name: "More workspace actions" }).click();
    await expect(page.getByRole("button", { name: "Unlock Final Version" })).toBeVisible();
    await page.getByRole("button", { name: "Unlock Final Version" }).click();
    await page.getByRole("button", { name: "Existing Policy actions" }).click();
    await expect(page.getByRole("button", { name: "Re-detect", exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.mouse.click(10, 10);
    await expect(page.getByLabel("Open Non-Motor AI Copilot")).toHaveCount(0);

    // Checkmarks mode shows crisp symbols + compact diff previews for Quote/Renewal and full Master Key text for Existing Policy
    await expect(page.getByText("1204").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-status-match").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-status-mismatch").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-status-review").first()).toBeVisible();
    await expect(page.getByText("Loc 02").first()).toBeVisible();
    await expect(page.getByText("+RM 250.00").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Copy Issues" })).toBeVisible();
    await expect(page.getByRole("button", { name: "AI Review" })).toBeVisible();
    await expect(page.getByRole("group", { name: /Compare 03 Renewal Policy against/i })).toBeVisible();

    const chromeHeight = await page.getByTestId("nm-top-chrome").evaluate((el) => el.getBoundingClientRect().height);
    expect(chromeHeight).toBeLessThanOrEqual(85);
    for (const vp of [{ width: 1440, height: 900 }, { width: 1280, height: 720 }, { width: 1107, height: 938 }]) {
      await page.setViewportSize(vp);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(2);
    }
    await page.setViewportSize({ width: 1440, height: 900 });

    // Side-by-Side Text mode hides symbols and shows color-coded extracted text
    await page.getByRole("button", { name: /Side-by-Side Text/i }).click();
    await expect(page.getByTestId("nm-cell-status-match")).toHaveCount(0);
    await expect(page.getByTestId("nm-cell-value-match").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-value-mismatch").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-value-review").first()).toBeVisible();
    await expect(page.getByText("+RM 250.00").first()).toBeVisible();

    // Clicking a cell opens PDF Workbench (at 1440px Single PDF opens by default; Dual PDF toggle switches cleanly)
    await page.getByTestId("nm-cell-value-mismatch").first().click();
    await expect(page.getByTestId("pdf-pane-renewal_quotation")).toBeVisible();
    await expect(page.locator("iframe")).toHaveCount(0);
    await expect(page.getByTestId("pdf-page-1").first()).toBeVisible();
    await expect(page.getByTestId("pdf-highlight-box").first()).toBeVisible();
    await expect(page.locator(".rl-pdf-text-layer").first()).toBeVisible();
    await expect(page.getByRole("link", { name: /^Download$/i }).first()).toHaveAttribute("href", /\/pdf\/annotated\?.*download=1/);
    await expect(page.getByRole("link", { name: /Highlighted PDF/i }).first()).toHaveAttribute("href", /\/pdf\/annotated/);

    // Toggle to Dual PDF and back to Single PDF cleanly
    await page.getByRole("button", { name: /Dual PDF/i }).click();
    await expect(page.getByTestId("pdf-pane-existing_policy")).toBeVisible();
    await expect(page.getByTestId("pdf-pane-renewal_quotation")).toBeVisible();
    await page.getByRole("button", { name: /Single PDF/i }).click();
    await expect(page.getByTestId("pdf-pane-existing_policy")).toHaveCount(0);
    expect(pageErrors).toEqual([]);
  });

  test("v36 visual audit: Archive tab, Green Light bar, Ctrl+Scroll PDF zoom, Quick Settings, Plain-English Studio, Bulk Intake & Clients", async ({ page, context }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    page.on("response", (r) => { if (r.status() >= 500) serverErrors.push(`${r.status()} ${r.url()}`); });

    await context.addCookies([{ name: "risklocker_session", value: "mock-nm", domain: "127.0.0.1", path: "/", httpOnly: true, sameSite: "Lax" }]);
    const tracker = {
      rulePutBodies: [] as Array<Record<string, unknown>>,
      deleteForeverCalled: false,
      notifQueries: [] as string[],
      verifyBodies: [] as Array<Record<string, unknown>>,
      extractUrls: [] as string[],
      extractAllUrls: [] as string[],
      bulkBodies: [] as Array<Record<string, unknown>>,
      locateQueries: [] as string[],
      intakeResolved: [] as Array<Record<string, unknown>>,
    };
    await installNonMotorMocks(page, tracker);

    // 1. Ledger + Archive tab (direct Upload Policy PDF + New Policy Deal + Bulk Upload sidebar link + inline PIC selector)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/non-motor");
    await expect(page.getByRole("button", { name: "Upload Policy PDF" })).toBeVisible();
    await expect(page.getByRole("button", { name: "New Policy Deal" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Bulk Upload" })).toBeVisible();
    await expect(page.getByLabel(/Assign PIC for BCB HEIGHTS/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Archive/i })).toBeVisible();
    await page.getByRole("button", { name: /Archive/i }).click();
    await expect(page.getByText("Archived · 2022")).toBeVisible();
    await page.getByLabel("Select all visible deals").check();
    await expect(page.getByRole("button", { name: "Restore to Active" })).toBeVisible();
    await snap(page, "v36-ledger-archive.png");

    // 2. Workspace at 1440x900 with decluttered 1-row toolbar, Green Light bar & 3 clean slot headers
    await page.goto("/non-motor/sessions/sess-1");
    await expect(page.getByTestId("nm-green-light-bar")).toBeVisible();
    await expect(page.getByText(/6 of 10 Required Checks Green/i)).toBeVisible();
    await expect(page.getByTestId("nm-activity-tray")).toBeVisible();
    await expect(page.getByRole("button", { name: "PDF", exact: true })).toHaveCount(4); // 3 slot headers + toolbar PDF toggle
    await expect(page.getByText("Ready", { exact: true })).toHaveCount(3);
    await snap(page, "v36-workspace-1440.png");

    // 2b. Fresh pending policy renders direct 3-slot workspace with inline Read PDF + slot menu Swap (zero Placement Stage trap!)
    await page.goto("/non-motor/sessions/sess-new");
    await expect(page.getByTestId("nm-placement-stage")).toHaveCount(0);
    await expect(page.getByTestId("nm-three-slot-canvas")).toBeVisible();
    await expect(page.getByRole("button", { name: "Read PDF" }).first()).toBeVisible();
    await snap(page, "v36-1-placement-stage.png");
    await page.getByRole("button", { name: "Existing Policy actions" }).click();
    await page.getByRole("button", { name: /Move \/ Swap → 02 Quote/i }).click();
    await expect(page.getByText(/Swapped into 01 Existing Policy/i)).toBeVisible();
    // Confirm dialog guards destructive PDF removal
    await page.getByRole("button", { name: "Existing Policy actions" }).click();
    await page.getByRole("button", { name: "Remove PDF" }).click();
    await expect(page.getByText("Remove Existing Policy PDF?")).toBeVisible();
    await page.keyboard.press("Escape");

    // 2c. Activity page shows Running Now + Past Activity + Retry
    // 2b. Cancel All button on Activity page
    await page.goto("/non-motor/activity");
    await expect(page.getByRole("heading", { name: "Activity", exact: true })).toBeVisible();
    await expect(page.getByText("Running Now")).toBeVisible();
    await expect(page.getByTestId("nm-activity-cancel-all")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Past Activity", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
    await snap(page, "v36-1-activity-page.png");
    await page.goto("/non-motor/sessions/sess-1");

    // 3. Workspace at 1280x720 (zero horizontal clipping)
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.waitForTimeout(200);
    const overflow1280 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow1280).toBeLessThanOrEqual(2);
    await snap(page, "v36-workspace-1280.png");

    // 4. Quick Settings Slide-Over Drawer
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole("button", { name: /Checks$/i }).click();
    await expect(page.getByRole("heading", { name: /Customize Checks/i })).toBeVisible();
    await snap(page, "v36-quick-settings.png");
    await page.keyboard.press("Escape");

    // 5. Ctrl + Scroll PDF zoom IN & OUT + true left-edge reachability (scrollLeft = 0)
    await page.getByTestId("nm-cell-status-mismatch").first().click();
    const pdfPane = page.getByTestId("pdf-pane-renewal_quotation");
    await expect(pdfPane).toBeVisible();
    await expect(page.getByTestId("pdf-page-1").first()).toBeVisible();
    const beforeScale = await page.evaluate(() => window.visualViewport?.scale ?? 1);
    const zoomBtn = pdfPane.getByRole("button", { name: /^(Fit|\d+%)$/ });
    const zoomInBtn = pdfPane.getByRole("button", { name: "Zoom in" });
    await pdfPane.getByTestId("pdf-page-1").first().dispatchEvent("wheel", {
      deltaY: -120,
      ctrlKey: true,
      bubbles: true,
      cancelable: true,
    });
    await expect(zoomBtn).toHaveText(/\d+%/);
    // Zoom way in and verify scrollLeft=0 reaches the true left margin (never clipped by flex items-center)
    for (let i = 0; i < 6; i++) await zoomInBtn.click();
    await page.waitForTimeout(150);
    const peakPct = parseInt((await zoomBtn.innerText()).replace("%", ""), 10);
    const leftEdgeCheck = await pdfPane.evaluate((pane) => {
      const pageEl = pane.querySelector('[data-testid="pdf-page-1"]') as HTMLElement | null;
      const stage = pageEl?.parentElement as HTMLElement | null;
      if (!pageEl || !stage) return { ok: false, reason: "missing" };
      stage.scrollLeft = 0;
      const sr = stage.getBoundingClientRect();
      const pr = pageEl.getBoundingClientRect();
      return {
        ok: pr.left >= sr.left - 2 && stage.scrollWidth > stage.clientWidth,
        prLeft: pr.left,
        srLeft: sr.left,
        sw: stage.scrollWidth,
        cw: stage.clientWidth,
      };
    });
    expect(leftEdgeCheck.ok, JSON.stringify(leftEdgeCheck)).toBe(true);
    await pdfPane.getByTestId("pdf-page-1").first().dispatchEvent("wheel", {
      deltaY: 120,
      ctrlKey: true,
      bubbles: true,
      cancelable: true,
    });
    await expect.poll(async () => parseInt((await zoomBtn.innerText()).replace("%", ""), 10)).toBeLessThan(peakPct);
    const afterScale = await page.evaluate(() => window.visualViewport?.scale ?? 1);
    expect(afterScale).toBe(beforeScale);
    await snap(page, "v36-workspace-pdf-zoom.png");

    // 6. Plain-English Studio (zero developer jargon visible)
    await page.goto("/non-motor/studio");
    await expect(page.getByText("Field Name").first()).toBeVisible();
    await expect(page.getByText("Required for Green Light").first()).toBeVisible();
    const studioText = await page.locator("main").innerText();
    for (const bad of ["layout_signature", "verbatim", "canonical", "NLI"]) {
      expect(studioText.toLowerCase()).not.toContain(bad.toLowerCase());
    }
    await snap(page, "v36-studio-plain-english.png");

    // 7. Upload Policies & Confirm Ledger (/non-motor/intake) — Option A
    await page.goto("/non-motor/intake");
    await expect(page.getByRole("heading", { name: "Upload Policies & Confirm Ledger" })).toBeVisible();
    await expect(page.getByText("Fast Mode for Past-Year Policies")).toBeVisible();
    await expect(page.getByText("BCB_Fire_2027_Quote_QBE.pdf")).toBeVisible();
    await expect(page.getByRole("button", { name: /Confirm All/i })).toBeVisible();
    await expect(page.getByRole("button", { name: "View PDF" }).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Edit" }).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Remove" }).first()).toBeVisible();
    await snap(page, "v36-bulk-intake.png");
    await page.getByRole("button", { name: "Confirm Link" }).click();
    await expect.poll(() => tracker.intakeResolved.length).toBe(1);

    // 8. Client Portfolio & Multi-Year Timeline (/non-motor/clients)
    await page.goto("/non-motor/clients");
    await expect(page.getByRole("heading", { name: "Non-Motor Clients" })).toBeVisible();
    await page.getByText("BCB HEIGHTS SDN. BHD.").click();
    await expect(page.getByText("JKW000237/23-01")).toBeVisible();
    await expect(page.getByText("JKW000237/24-01")).toBeVisible();
    await expect(page.getByText("JKW000237/26-01")).toBeVisible();
    await snap(page, "v36-clients-timeline.png");

    expect(pageErrors).toEqual([]);
    expect(serverErrors).toEqual([]);
  });
});
