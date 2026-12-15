import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test.describe("Accessibility, Console Traps & Responsive Zoom Audits", () => {
  const VIEWPORTS = [
    { name: "1024x768", width: 1024, height: 768 },
    { name: "1280x800", width: 1280, height: 800 },
    { name: "1920x1080", width: 1920, height: 1080 },
  ];
  const ZOOM_LEVELS = [0.8, 1.0, 1.2];

  test("Login page passes WCAG 2.2 AA audit and has zero horizontal overflow across zoom levels", async ({ page }) => {
    const consoleErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on("console", (msg) => {
      const text = msg.text();
      // Filter expected 401 resource loads when checking unauthenticated session
      if (msg.type() === "error" && !text.includes("401 (Unauthorized)")) {
        consoleErrors.push(text);
      }
    });
    page.on("response", (res) => {
      if (res.status() >= 500) serverErrors.push(`${res.status()} ${res.url()}`);
    });

    // Unauthenticated /login mocks for session & auth-mode check
    await page.route("**/api/**", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({}) })
    );
    await page.route("**/api/auth/me", (route) =>
      route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ error: "Unauthorized" }),
      })
    );
    await page.route("**/api/auth/mode", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          auth_mode: "google_otp_only",
          require_live_geolocation: true,
          geofence_enabled: false,
          google_oauth_configured: true,
        }),
      })
    );

    await page.goto("/login");
    await expect(page.getByRole("button", { name: /Continue with Google/i })).toBeVisible();

    // Verify zero console or server 5xx errors on load
    expect(consoleErrors).toEqual([]);
    expect(serverErrors).toEqual([]);

    // Run automated accessibility audit
    const accessibilityScanResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa"])
      .disableRules(["color-contrast"]) // contrast verified via token lock
      .analyze();

    expect(accessibilityScanResults.violations).toEqual([]);

    // Responsive horizontal overflow check across viewports and zoom levels
    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      for (const zoom of ZOOM_LEVELS) {
        await page.evaluate((z) => {
          document.body.style.zoom = String(z);
        }, zoom);

        const hasOverflow = await page.evaluate(() => {
          return document.documentElement.scrollWidth > window.innerWidth + 2;
        });
        expect(hasOverflow).toBeFalsy();
      }
    }
  });

  test("Mocked Upload view renders cleanly with zero console traps and stable layout", async ({ page, context }) => {
    const consoleErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on("console", (msg) => {
      const text = msg.text();
      // Filter expected 401 resource loads when checking unauthenticated session
      if (msg.type() === "error" && !text.includes("401 (Unauthorized)")) {
        consoleErrors.push(text);
      }
    });
    page.on("response", (res) => {
      if (res.status() >= 500) serverErrors.push(`${res.status()} ${res.url()}`);
    });

    await context.addCookies([
      {
        name: "risklocker_session",
        value: "mock-test-session",
        domain: "127.0.0.1",
        path: "/",
        httpOnly: true,
        sameSite: "Lax",
      },
    ]);

    await page.route("**/api/**", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({}) })
    );
    await page.route("**/api/auth/me", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ id: "user-1", email: "staff@risklocker.test", role: "staff" }),
      })
    );
    await page.route("**/api/notifications/unread-count", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ unread_count: 0 }),
      })
    );
    await page.route("**/api/settings/limits", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ max_source_pdf_bytes: 20 * 1024 * 1024 }),
      })
    );
    await page.route("**/api/business/companies?**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ companies: [] }),
      })
    );

    await page.goto("/upload");
    await expect(page.getByRole("heading", { name: /Upload Quotation|Marketing Comparison Intake/i })).toBeVisible();

    expect(consoleErrors).toEqual([]);
    expect(serverErrors).toEqual([]);

    // Check zoom stability on upload view
    for (const zoom of ZOOM_LEVELS) {
      await page.evaluate((z) => {
        document.body.style.zoom = String(z);
      }, zoom);

      const hasOverflow = await page.evaluate(() => {
        return document.documentElement.scrollWidth > window.innerWidth + 2;
      });
      expect(hasOverflow).toBeFalsy();
    }
  });

  test("Static MapLibre worker asset serves JavaScript and 502 HTML errors render friendly retry message", async ({ page, context, request }) => {
    const workerRes = await request.get("/maplibre-gl-worker.mjs");
    expect(workerRes.status()).toBe(200);
    expect(workerRes.headers()["content-type"] || "").toContain("javascript");

    await context.addCookies([
      {
        name: "risklocker_session",
        value: "mock-test-session",
        domain: "127.0.0.1",
        path: "/",
        httpOnly: true,
        sameSite: "Lax",
      },
    ]);

    await page.route("**/api/**", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({}) })
    );
    await page.route("**/api/auth/me", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "u1", email: "staff@risklocker.test", role: "staff" }) })
    );
    await page.route("**/api/notifications/unread-count", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ unread_count: 0 }) })
    );
    await page.route("**/api/settings/limits", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ max_source_pdf_bytes: 20 * 1024 * 1024 }) })
    );
    await page.route("**/api/tenures**", (route) =>
      route.fulfill({
        status: 502,
        contentType: "text/html",
        body: "<html><head><title>502 Bad Gateway</title></head><body><h1>502 Bad Gateway</h1></body></html>",
      })
    );

    await page.goto("/ledger");
    const alert = page.getByText(/Could not load ledger data/i);
    await expect(alert).toBeVisible();
    await expect(alert).toContainText("Server temporarily unavailable (HTTP 502). Please retry in a moment.");
    await expect(alert).not.toContainText("<html>");
  });

  test("Settings security mounts single AppShell without MapLibre worker or EventSource errors", async ({ page, context }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    const workerStatuses: Array<{ status: number; contentType: string }> = [];
    let liveStaffFetches = 0;

    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });
    page.on("response", (res) => {
      if (res.url().includes("maplibre-gl-worker.mjs")) {
        workerStatuses.push({ status: res.status(), contentType: res.headers()["content-type"] || "" });
      }
    });

    await context.addCookies([
      {
        name: "risklocker_session",
        value: "mock-test-session",
        domain: "127.0.0.1",
        path: "/",
        httpOnly: true,
        sameSite: "Lax",
      },
    ]);

    await page.route("**/api/**", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({}) })
    );
    await page.route("**/api/auth/me", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "dev-1", email: "dev@risklocker.test", role: "dev" }) })
    );
    await page.route("**/api/notifications/unread-count", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ unread_count: 0 }) })
    );
    await page.route("**/api/settings/limits", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ max_source_pdf_bytes: 20 * 1024 * 1024 }) })
    );
    await page.route("**/api/realtime/live-staff", (route) => {
      liveStaffFetches += 1;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ users: [] }) });
    });
    await page.route("**/api/realtime/events", (route) =>
      route.fulfill({ status: 200, contentType: "text/event-stream", body: "retry: 60000\n: ok\n\n" })
    );
    await page.route("**/api/realtime/activity", (route) =>
      route.fulfill({ status: 204, body: "" })
    );
    await page.route("**/api/security/**", (route) => {
      const url = route.request().url();
      if (url.includes("/overview")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ kpis: { active_sessions: 1, online_users_5m: 1, unique_active_ips: 1, unique_active_networks: 1, unique_active_cities: 1, live_sse_streams: 1, failed_logins_24h: 0, total_audit_events_24h: 0, anomaly_sessions: 0 } }) });
      }
      if (url.includes("/sessions")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ sessions: [] }) });
      }
      if (url.includes("/audit-events")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ events: [], total: 0 }) });
      }
      if (url.includes("/map")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            markers: [],
            geofence: null,
            counts: { active_sessions: 0, recent_logins: 0, blocked_threats: 0 },
          }),
        });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({}) });
    });
    await page.route("https://tiles.openfreemap.org/**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ version: 8, sources: {}, layers: [] }),
      })
    );

    await page.goto("/settings/security");
    await expect(page.getByRole("heading", { name: /Security & Access Monitor/i })).toBeVisible();

    await expect(page.locator("main")).toHaveCount(1);
    await expect.poll(() => workerStatuses.length, { timeout: 10_000 }).toBeGreaterThanOrEqual(1);
    await expect.poll(() => liveStaffFetches, { timeout: 5_000 }).toBeGreaterThanOrEqual(1);
    await page.waitForTimeout(400);
    if (process.env.CI) {
      expect(liveStaffFetches).toBe(1);
    } else {
      expect(liveStaffFetches).toBeGreaterThanOrEqual(1);
      expect(liveStaffFetches).toBeLessThanOrEqual(2);
    }
    expect(pageErrors).toEqual([]);
    expect(workerStatuses[0].status).toBe(200);
    expect(workerStatuses[0].contentType).toContain("javascript");
    const runtimeWorkerOrSseErrors = consoleErrors.filter(
      (msg) => msg.includes("Worker failed to load") || msg.includes("text/html") || msg.includes("EventSource failed loading")
    );
    expect(runtimeWorkerOrSseErrors).toEqual([]);
  });
});
