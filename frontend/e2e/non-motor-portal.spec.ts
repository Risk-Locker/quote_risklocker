import { expect, test, type Page } from "@playwright/test";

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

const MOCK_SESSION_DETAIL = {
  ...MOCK_SESSION_ITEM,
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
    locateQueries?: string[];
  },
) {
  let currentRule = { ...MOCK_RULE };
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
    if (url.includes("/api/realtime/activity")) return route.fulfill({ status: 204, body: "" });
    if (url.includes("/api/users")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ users: [] }) });
    if (url.includes("/api/non-motor/health")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "Ready", portal: "non_motor", database_isolated: true, schema_stage: "ledger_v3", storage_bucket: "risklocker-nonmotor-pdfs", ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    if (url.includes("/api/non-motor/pics")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ pics: [{ id: "u-pic-1", name: "Aisyah NM", email: "aisyah@risklocker.test", portal_role: "admin" }] }) });
    if (url.includes("/api/non-motor/ledger")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ sessions: [MOCK_SESSION_ITEM], counts: { all: 1, expiring_90: 1, urgent_60: 1, urgent_30: 1, open_warnings: 0, quote_check: 1, policy_check: 0, verified: 0, not_renewing: 0 } }) });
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
    await expect(page.getByRole("button", { name: "Open" }).first()).toBeInViewport();
    const tableOverflow = await page.evaluate(() => {
      const wrap = document.querySelector("table")?.parentElement;
      return wrap ? wrap.scrollWidth - wrap.clientWidth : 0;
    });
    expect(tableOverflow).toBeLessThanOrEqual(2);

    await page.goto("/non-motor/settings");
    await expect(page.getByRole("heading", { name: "Non-Motor Settings" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Non-Motor Renewal Alert Windows" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Open Non-Motor Studio" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name: "Gemini AI Fleet" })).toHaveCount(0);
    await expect(page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name: "Workflow" })).toHaveCount(0);
    await page.getByRole("link", { name: "AI & Brain" }).click();
    await expect(page.getByText(/Non-Motor Copilot Memories/)).toBeVisible();

    await page.goto("/non-motor/studio");
    await expect(page.getByRole("heading", { name: "Non-Motor Studio" })).toBeVisible();
    await expect(page.getByRole("button", { name: /Classes & Templates/i })).toBeVisible();
    await expect(page.getByText("Policy / Quote No.").first()).toBeVisible();
    await page.getByRole("button", { name: /Per-Class Perils & Clauses/i }).click();
    await expect(page.getByRole("cell", { name: "FP012B", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Exact", exact: true }).click();
    await expect.poll(() => tracker.rulePutBodies.length).toBe(1);
    expect(tracker.rulePutBodies[0].match_base_prefix).toBe(true);
    await page.getByRole("button", { name: /Insurer Profiles & Patterns/i }).click();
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
    await expect(page.getByRole("button", { name: /Quick Check/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Full Values/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Issues First/i })).toBeVisible();
    await expect(page.getByLabel("Open Non-Motor AI Copilot")).toHaveCount(0);

    // Quick Check mode shows crisp symbols for Quote/Renewal and full Master Key text for Existing Policy
    await expect(page.getByText("1204").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-status-match").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-status-mismatch").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-status-review").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Lock Final" })).toBeVisible();
    await page.getByRole("button", { name: "Lock Final" }).click();
    await expect(page.getByRole("button", { name: "Locked" })).toBeVisible();
    await page.getByRole("button", { name: "Locked" }).click();
    await expect(page.getByRole("button", { name: "Lock Final" })).toBeVisible();

    const chromeHeight = await page.getByTestId("nm-top-chrome").evaluate((el) => el.getBoundingClientRect().height);
    expect(chromeHeight).toBeLessThanOrEqual(125);
    for (const vp of [{ width: 1440, height: 900 }, { width: 1280, height: 800 }, { width: 1107, height: 938 }]) {
      await page.setViewportSize(vp);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(2);
    }
    await page.setViewportSize({ width: 1440, height: 900 });

    // Full Values mode hides symbols and shows color-coded extracted text
    await page.getByRole("button", { name: /Full Values/i }).click();
    await expect(page.getByTestId("nm-cell-status-match")).toHaveCount(0);
    await expect(page.getByTestId("nm-cell-value-match").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-value-mismatch").first()).toBeVisible();
    await expect(page.getByTestId("nm-cell-value-review").first()).toBeVisible();
    await expect(page.getByText("+RM 250.00").first()).toBeVisible();

    // Clicking a cell opens Dual PDF Workbench (Existing Policy pinned left + clicked target right) with continuous PDF.js pages + selectable text
    await page.getByTestId("nm-cell-value-mismatch").first().click();
    await expect(page.getByTestId("pdf-pane-existing_policy")).toBeVisible();
    await expect(page.getByTestId("pdf-pane-renewal_quotation")).toBeVisible();
    await expect(page.locator("iframe")).toHaveCount(0);
    await expect(page.getByTestId("pdf-page-1").first()).toBeVisible();
    await expect(page.getByTestId("pdf-highlight-box").first()).toBeVisible();
    await expect(page.locator(".rl-pdf-text-layer").first()).toBeVisible();
    await expect(page.getByRole("link", { name: /^Download$/i }).first()).toHaveAttribute("href", /\/pdf\/annotated\?.*download=1/);
    await expect(page.getByRole("link", { name: /Highlighted PDF/i }).first()).toHaveAttribute("href", /\/pdf\/annotated/);

    // Toggle to Single PDF and back to Dual PDF cleanly
    await page.getByRole("button", { name: /Single PDF/i }).click();
    await expect(page.getByTestId("pdf-pane-existing_policy")).toHaveCount(0);
    await page.getByRole("button", { name: /Dual PDF/i }).click();
    await expect(page.getByTestId("pdf-pane-existing_policy")).toBeVisible();
    expect(pageErrors).toEqual([]);
  });
});
