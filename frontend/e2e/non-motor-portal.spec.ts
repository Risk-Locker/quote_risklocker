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
  slots: {},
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
        coverage_items: [{ item_no: "1", title: "Building", sum_insured: "RM 1,000,000.00" }],
        perils_covered: [{ code: "FP012B", title: "Flood / Storm & Tempest" }],
        clauses_and_warranties: [],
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
      page_count: 2,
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
      extraction_meta: { pages_scanned: 2, total_pages: 2 },
      uploaded_by_email: "nm.admin@risklocker.test",
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-15T10:00:00Z",
    },
    renewal_policy: null,
  },
  comparison_summary: {
    available: true,
    ready_slots: ["existing_policy", "renewal_quotation"],
    metrics: [{ label: "Total Payable", pair: "Existing → Quote", left_formatted: "RM 1,000.00", right_formatted: "RM 1,250.00", delta_formatted: "+RM 250.00", delta_pct: 25, direction: "up" }],
    field_diffs: [],
    must_check_rows: [
      { key: "policy_period", label: "Policy Period", values: { existing_policy: "01/01/2026 → 11/01/2026", renewal_quotation: "12/01/2026 → 11/01/2027", renewal_policy: null }, status: "match", delta_text: "Continuous" },
      { key: "location_no", label: "Location No.", values: { existing_policy: "Loc 01", renewal_quotation: "Loc 02", renewal_policy: null }, status: "mismatch", delta_text: null },
      { key: "situation_of_risk", label: "Situation of Risk", values: { existing_policy: "Lot 453", renewal_quotation: "Lot 453", renewal_policy: null }, status: "match", delta_text: null },
      { key: "occupied_as", label: "Occupied As", values: { existing_policy: "Warehouse", renewal_quotation: "Warehouse", renewal_policy: null }, status: "match", delta_text: null },
      { key: "piam_code", label: "PIAM Code", values: { existing_policy: "1204", renewal_quotation: "1204", renewal_policy: null }, status: "match", delta_text: null },
      { key: "property_insured_items", label: "Property Insured Items", values: { existing_policy: "1 item(s)", renewal_quotation: "1 item(s)", renewal_policy: null }, status: "match", delta_text: "1 item(s)" },
      { key: "sum_insured_totals", label: "Total Sum Insured", values: { existing_policy: "RM 1,000,000.00", renewal_quotation: "RM 1,000,000.00", renewal_policy: null }, status: "match", delta_text: "RM 0.00" },
      { key: "gross_premium", label: "Gross Premium", values: { existing_policy: "RM 916.67", renewal_quotation: "RM 1,148.15", renewal_policy: null }, status: "mismatch", delta_text: "+RM 231.48" },
      { key: "total_due", label: "Total Due", values: { existing_policy: "RM 1,000.00", renewal_quotation: "RM 1,250.00", renewal_policy: null }, status: "mismatch", delta_text: "+RM 250.00" },
      { key: "chargeable_perils", label: "Chargeable Perils", values: { existing_policy: "1 chargeable", renewal_quotation: "0 chargeable", renewal_policy: null }, status: "mismatch", delta_text: "Mismatch!" },
    ],
    property_item_diffs: [],
    peril_diffs: [
      { key: "FP012B", canonical_code: "FP012B", title: "Flood / Storm & Tempest", charge_type: "chargeable", values: { existing_policy: "FP012B · Included", renewal_quotation: null, renewal_policy: null }, status: "dropped", severity: "critical" },
    ],
    ai_comparison: null,
  },
};

async function installNonMotorMocks(page: Page, tracker: { rulePutBodies: Array<Record<string, unknown>>; deleteForeverCalled: boolean; notifQueries: string[] }) {
  let currentRule = { ...MOCK_RULE };
  await page.route("**/api/**", (route) => {
    const url = route.request().url();
    const method = route.request().method();
    if (url.includes("/api/auth/me")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_ADMIN_USER) });
    if (url.includes("/api/notifications/unread-count")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ unread_count: 1 }) });
    if (url.includes("/api/notifications")) {
      tracker.notifQueries.push(url);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ notifications: [{ id: "n1", event_type: "renewal_alert", title: "Fire Renewal Due", body: "JKW000237/26-01", portal: "non_motor", read_at: null, delivery_state: "sent", created_at: "2026-12-15T10:00:00Z" }] }) });
    }
    if (url.includes("/api/realtime/live-staff")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ staff: [] }) });
    if (url.includes("/api/realtime/events")) return route.fulfill({ status: 200, contentType: "text/event-stream", body: "retry: 60000\n: ok\n\n" });
    if (url.includes("/api/realtime/activity")) return route.fulfill({ status: 204, body: "" });
    if (url.includes("/api/non-motor/health")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "Ready", portal: "non_motor", database_isolated: true, schema_stage: "ledger_v3", storage_bucket: "risklocker-nonmotor-pdfs", ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    if (url.includes("/api/non-motor/ledger")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ sessions: [MOCK_SESSION_ITEM], counts: { all: 1, expiring_90: 1, urgent_60: 1, urgent_30: 1, open_warnings: 0, quote_check: 1, policy_check: 0, verified: 0 } }) });
    if (url.includes("/api/non-motor/sessions/sess-1")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SESSION_DETAIL) });
    if (url.includes("/api/non-motor/settings/clause-rules/") && method === "PUT") {
      const body = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
      tracker.rulePutBodies.push(body);
      currentRule = { ...currentRule, match_base_prefix: Boolean(body.match_base_prefix) };
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ settings: { renewal_thresholds: { prepare_days: 90, issue_window_days: 60, urgent_days: 30 }, must_check_policy: { strict_char_diff_fields: [] } }, clause_rules: [currentRule], ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    }
    if (url.includes("/api/non-motor/settings")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ settings: { renewal_thresholds: { prepare_days: 90, issue_window_days: 60, urgent_days: 30 }, must_check_policy: { strict_char_diff_fields: [] } }, clause_rules: [currentRule], ai_engine: { ai_ready: true, mode: "dedicated", dedicated_keys_count: 1, shared_fallback_keys_count: 0, key_labels: ["NM-1"] } }) });
    if (url.includes("/api/non-motor/trash/delete-forever")) {
      tracker.deleteForeverCalled = true;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, deleted: 1 }) });
    }
    if (url.includes("/api/non-motor/trash")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ sessions: [{ id: "tr-1", title: "Trashed Fire Deal", existing_policy_no: "POL-OLD-99", policy_class: "Fire & Property", deleted_at: "2026-12-15T09:00:00Z" }], documents: [] }) });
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
    const tracker: { rulePutBodies: Array<Record<string, unknown>>; deleteForeverCalled: boolean; notifQueries: string[] } = {
      rulePutBodies: [],
      deleteForeverCalled: false,
      notifQueries: [],
    };
    await installNonMotorMocks(page, tracker);

    await page.goto("/non-motor");
    await expect(page.getByText("JKW000237/26-01")).toBeVisible();
    await expect(page.getByText("11 days")).toBeVisible();
    await expect(page.getByText("NON-MOTOR OPERATIONS")).toBeVisible();

    await page.goto("/non-motor/settings");
    await expect(page.getByRole("heading", { name: "Non-Motor Settings" })).toBeVisible();
    await expect(page.getByRole("cell", { name: "FP012B", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Exact only" }).click();
    await expect.poll(() => tracker.rulePutBodies.length).toBe(1);
    expect(tracker.rulePutBodies[0].match_base_prefix).toBe(true);
    await page.getByRole("button", { name: "Renewal Windows" }).click();
    await expect(page.getByText("Non-Motor Renewal Alert Windows")).toBeVisible();
    await page.getByRole("button", { name: "Non-Motor AI & Brain" }).click();
    await expect(page.getByText(/Non-Motor Copilot Memories/)).toBeVisible();
    await page.getByRole("button", { name: "Shared Platform" }).click();
    await expect(page.getByText("AI Engine & Dedicated Keys")).toBeVisible();

    await page.goto("/non-motor/trash");
    await expect(page.getByText("Trashed Fire Deal")).toBeVisible();
    await page.getByRole("button", { name: "Delete Forever" }).click();
    await expect(page.getByText("Permanently delete from Non-Motor?")).toBeVisible();
    await page.getByRole("dialog").getByRole("button", { name: "Delete Forever" }).click();
    await expect.poll(() => tracker.deleteForeverCalled).toBe(true);
    expect(pageErrors).toEqual([]);
    expect(serverErrors).toEqual([]);
  });

  test("Sticky rl_active_portal preserves Non-Motor sidebar on /inbox and Workspace renders 10 Must-Checks + Changes Only", async ({ page, context }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    await context.addCookies([{ name: "risklocker_session", value: "mock-nm", domain: "127.0.0.1", path: "/", httpOnly: true, sameSite: "Lax" }]);
    const tracker: { rulePutBodies: Array<Record<string, unknown>>; deleteForeverCalled: boolean; notifQueries: string[] } = {
      rulePutBodies: [],
      deleteForeverCalled: false,
      notifQueries: [],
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
    await expect(page.getByText("10 Checks").first()).toBeVisible();
    await expect(page.getByText("+RM 250.00").first()).toBeVisible();
    await page.getByRole("button", { name: /Changes Only/i }).click();
    await expect(page.getByText("10 Must-Check Verification Summary (Baseline: Existing Policy)")).toBeVisible();
    await expect(page.getByText("Mismatch!")).toBeVisible();
    expect(pageErrors).toEqual([]);
  });
});
