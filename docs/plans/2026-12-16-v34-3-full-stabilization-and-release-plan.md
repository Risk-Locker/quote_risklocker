# v34.3 Full System Stabilization, Blocker Remediation & Release Plan

**Created:** 2026-12-16  
**Active Branch:** `v34.3` (branched from `main` @ `c9e68ff`)  
**Target Outcome:** Zero open bugs, zero CI/security blockers, full dual-DB migration parity, clean Strict Readiness Gate, and ready-to-merge release to `main`.

> **Execution Note for Fresh Chat:** Work strictly in phase order (`Phase 1` → `Phase 7`). Never touch live production databases (use isolated local PostgreSQL / clone only). Do not commit, push to `main`, or merge until Phase 6 passes 100% and the owner explicitly confirms Phase 7.

---

## Baseline Snapshot (Observed on 2026-12-16)

- **Git State:** `213` uncommitted entries on local-only branch `v34.3` (`0` staged, `0` ahead/behind on prior branches `main` and `v8`–`v34.2` vs `origin`). Combines the Motor `v34.3` sprint (`M134`, Renewal Ledger, WhatsApp Teaser Studio Phase 1, AI Key Governance Phase 2, QRL Copilot Phase 3, MapLibre worker & SOC/E2E) + Non-Motor Overhaul Plans 01–06 (`M135`, `migrations_non_motor/004` & `005`, `app.shared`, modular `backend/app/non_motor/` & `frontend/src/components/non-motor/`).
- **Already Passing on Current Tree:**
  - `python commands/verify-brain.py` (`EXIT=0`)
  - `python commands/sync-agent-bridges.py --check` (`EXIT=0`)
  - `python commands/skills-manager.py doctor --check` (`EXIT=0`)
  - `frontend`: `npx tsc --noEmit` (`EXIT=0`), `npm run lint` (`EXIT=0`), `npm run build` (standalone bundle + `maplibre-gl-worker.mjs` verified)
  - `pytest -q tests/non_motor/ tests/security/test_portal_isolation_boundary.py tests/unit/test_ai_fleet_gateway.py` (`27 passed`)
  - `pytest -q tests/harness/test_security_audit_and_tripwire.py` (`4 passed`)
  - `PYTHONPATH=backend pytest -q backend/tests/test_copilot_agent.py` (`29 passed`)
  - Design 2 PDF tests (`3 passed` locally after installing `.venv` Playwright Chromium `v1148`)
- **8 Open Blockers / Gaps Tracked by This Plan:**
  1. **PostgreSQL `NUL (0x00)` crash** on STMB / corrupted-font PDF extraction & Re-detect (`20260519_VBT8329_CoverNote_STMB.pdf`).
  2. **Gemini AI Fleet model connection bugs** (`probe_single_key` masking HTTP 404 as 200 OK; 503/504 not spilling over to sibling model; empty `eligible_account_lanes` misreported as daily RPD exhaustion; live Call Ledger diagnosis).
  3. **`commands/security-audit.py`: 29 `CRITICAL MISSING_RBAC`** findings across the 5 new Non-Motor sub-routers.
  4. **`.agents/hooks/daily_radar.py --offline --dry-run --strict`: `EXIT=1`** due to 20 alerts in `.agents/logs/tripwire-alerts.log` (including stale deleted `copilot_sql.py` and dummy Postgres URLs in `tests/security/test_portal_isolation_boundary.py`).
  5. **`commands/update-code-map.py --check`: `EXIT=1`** (`docs/generated/CODEBASE-MAP.md` stale after Non-Motor overhaul).
  6. **Playwright E2E (`frontend/e2e/a11y-and-responsive.spec.ts` L289):** `liveStaffFetches` expects `1` but receives `2` locally under `next dev` React StrictMode.
  7. **Legacy `backend/tests/` gap:** `pytest.ini` (`testpaths = tests`) excludes `backend/tests/test_copilot_agent.py` from CI, and 2 untouched legacy files in `backend/tests/` fail (`9 failed` total across `test_conditional_box2_promotion.py` and `test_snapshot_preferences.py`).
  8. **Dual-DB PostgreSQL migration replay & schema contracts** (`migrations/134_*`, `migrations/135_*`, `migrations_non_motor/004_*`, `migrations_non_motor/005_*`, `tests/security/test_postgres_schema_contracts.py`) not yet executed against local Postgres, plus Motor-only vs unified `v34.3` release decision.

---

## Phase 1 (P0): Fix PostgreSQL `NUL (0x00)` Byte Extraction & Persistence Crash

### Root Cause
- In `backend/app/extraction/native_pdf.py`, PyMuPDF (`fitz`) and `pdfplumber` decode raw PDF font streams verbatim. On PDFs with broken/custom ToUnicode CMaps (observed on `20260519_VBT8329_CoverNote_STMB.pdf`), extracted text/blocks/words contain control bytes including `\x00` (NUL).
- Local SQLite unit tests accept `\x00`, whereas production **PostgreSQL (`psycopg`) strictly rejects `0x00`** in `TEXT`, `VARCHAR`, `JSON`, and `JSONB` columns, crashing at Re-detect step `5. Apply & Sync` (`95%`) in `backend/app/services/redetect_job_service.py` with:
  `(psycopg.DataError) PostgreSQL text fields cannot contain NUL (0x00) bytes [SQL: INSERT INTO extraction_records ...]`.

### Exact Changes
1. **Add recursive NUL sanitizer in `backend/app/shared/text_utils.py`:**
   - Implement `strip_nul_bytes(value: Any) -> Any`:
     - If `isinstance(value, str)`: return `value.replace("\x00", "")`
     - If `isinstance(value, list)`: return `[strip_nul_bytes(v) for v in value]`
     - If `isinstance(value, tuple)`: return `tuple(strip_nul_bytes(v) for v in value)`
     - If `isinstance(value, dict)`: return `{strip_nul_bytes(k): strip_nul_bytes(v) for k, v in value.items()}`
     - Otherwise return `value`.
2. **Sanitize at extraction source in `backend/app/extraction/native_pdf.py`:**
   - Wrap extracted `page.get_text("text")`, `blocks`, `words`, `pdfplumber` `extract_text()` / `extract_words()` / `extract_tables()`, and the joined `raw_text` with `strip_nul_bytes(...)` inside `extract_native()`.
3. **Add defensive DB-write guards at all Motor & Non-Motor persistence sites:**
   - `backend/app/services/redetect_job_service.py` (L233–253): sanitize `result.native_raw_text` (and JSON fields passed to `ExtractionRecord`) before `db.add(rec)` / `db.flush()`.
   - `backend/app/services/session_rescan_service.py` (L906–957): sanitize `doc_text` and `_record_values(full)` before `ExtractionRecord` insert/update.
   - `backend/app/workers/extraction_worker.py` (L424–433): sanitize `values` (`raw_text`, `ocr_text`, `page_text`, `words`, `blocks`, `tables`, `candidates`, `benefit_lines`, `warnings`) before `ExtractionRecord` insert/update.
   - `backend/app/services/upload_service.py` (L104–119): sanitize `full` fields before `ExtractionRecord(...)`.
   - `backend/app/non_motor/sessions/extraction_orchestrator.py`: sanitize `extracted_json` / text payloads before committing to `rl_nonmotor` JSONB/Text columns.
4. **Add Regression Tests:**
   - Add tests in `tests/test_extraction_regression.py` (and `tests/test_deep_redetect_engine.py`) simulating `\x00` inside PyMuPDF/native text, blocks, words, and deep re-detect results, asserting zero `\x00` characters survive in `ExtractionBundle` or `ExtractionRecord`.

### Verification
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_extraction_regression.py tests/test_deep_redetect_engine.py tests/test_extraction_worker.py
```
- Expected: `0` failures; all new NUL-byte regression tests pass.

---

## Phase 2 (P0): Fix Gemini AI Fleet Model Connection Bugs & Honest Diagnostics

### Step 2.1 — Confirm Live Error Code First (Before Touching Model Allowlists)
- Inspect live `/settings/ai-engine` -> **Telemetry & Call Ledger** (or probe Google AI Studio `/v1beta/models` with an active key) and record the exact failing HTTP status codes:
  - `404` -> Model ID mismatch / upstream retirement on `gemini-3.1-flash-lite` or `gemini-3.5-flash-lite`
  - `503` / `504` -> Google AI Studio upstream overload / timeout
  - `429` -> Per-minute / daily quota saturation
  - `400` / `401` / `403` -> Invalid/revoked key or restricted GCP project (triggers 1h `quarantined_auth`)
  - `500` -> Outbound DNS/TLS/network failure from host
- **Rule:** Do NOT alter `ALLOWED_PRODUCTION_MODELS` in `backend/app/extraction/model_discovery_service.py` unless live Google `/v1beta/models` output proves a model ID was retired or renamed.

### Step 2.2 — Fix `probe_single_key` Masking `404` as Green `200 OK`
- File: `backend/app/services/gemini_account_service.py` (L896–959).
- **Bug:** When `GET /v1beta/models/{target_model}` returns `404`, `probe_single_key` falls back to `GET /v1beta/models` and returns `{"ok": True, "status_code": 200}`, hiding model availability failures behind a false green status.
- **Fix:**
  - Never return `ok: True` for a specific model probe when `GET /v1beta/models/{target_model}` returned `404`.
  - Only use `GET /v1beta/models` as a secondary diagnostic when `target_model` returns `404` to tell the operator whether the **API key is valid** while the **model returned HTTP 404 (not found / retired)**, and return `ok: False, status_code: 404, error: f"Model '{target_model}' returned HTTP 404 (not available for this key/endpoint)."`
  - Record `model_not_found` cleanly in `probe_model` results so `/settings/ai-engine` surfaces the exact `404` error.

### Step 2.3 — Fix Sibling Model Failover & Misleading "Daily Quota" Errors
- File: `backend/app/services/ai_fleet_gateway.py`.
- **Fix 1 (503/504 Spillover):** In `execute_gemini_request` (L1587) and `execute_gemini_stream_request` (L1902), clear `requested_model = None` on `(404, 429, 503, 504)` instead of only `(404, 429)` so transient overload/timeout on one Flash-Lite model immediately fails over to the healthy sibling model on the next attempt.
- **Fix 2 (Honest Unavailable Reason):** In `_select_lane` (L701–702) and `reserve_lane` (L1427–1437), distinguish `eligible_account_lanes == []` (zero configured keys, all keys paused, all keys quarantined `401/403`, or zero keys matching workload scope) from true `rpd_available == []` (`is_daily=True`). Return an accurate diagnostic message (e.g., `"No active Gemini keys eligible for '<purpose>' (check paused keys, 401/403 auth quarantine, or workload scope assignments)."`) instead of falsely claiming daily RPD exhaustion.

### Step 2.4 — Frontend Clarity on `/settings/ai-engine`
- Files: `frontend/src/components/ai-fleet/KeysAndModelsTab.tsx`, `frontend/src/app/settings/ai-engine/page.tsx`.
- Ensure per-model probe failures render the exact HTTP status & upstream message (`404`, `503`, `403`, `504`) and show an inline warning banner if any active workload (`Motor Extraction`, `Copilot`, `Non-Motor`) currently has `0` eligible unpaused keys under its configured Workload Scope.

### Step 2.5 — Regression Tests
- Add unit tests in `tests/unit/test_ai_fleet_gateway.py` and `tests/test_gemini_account_manager.py` verifying:
  1. `probe_single_key` returns `ok=False, status_code=404` when `{target_model}` 404s even if `/v1beta/models` succeeds.
  2. Gateway clears `requested_model` and succeeds on the sibling model after a `503` or `504`.
  3. Empty `eligible_account_lanes` due to `copilot_only` / `non_motor_only` scope mismatch or `quarantined_auth` returns a non-RPD error message.

### Verification
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_ai_fleet_gateway.py tests/test_gemini_account_manager.py tests/integration/test_system_eligible_models_api.py
```
- Expected: `0` failures.

---

## Phase 3 (P0): Remediate All 29 `CRITICAL MISSING_RBAC` Security Audit Findings

### Root Cause
- `commands/security-audit.py` currently fails with **29 `CRITICAL MISSING_RBAC`** findings across all 5 new Non-Motor routers (`backend/app/non_motor/routers/copilot_router.py`, `backend/app/non_motor/routers/ledger_router.py`, `backend/app/non_motor/routers/sessions_router.py`, `backend/app/non_motor/routers/settings_router.py`, `backend/app/non_motor/routers/trash_router.py`) because:
  1. The Non-Motor routers rely on router-level `Depends(require_nonmotor_portal_user)` (`current_user` + `require_portal_access`) and private `_require_nonmotor_admin` helpers, which are not in `security-audit.py`'s `ADMIN_GUARD_NAMES` / `BUSINESS_GUARD_NAMES`, and they lack explicit `require_role(...)` / canonical portal-admin guards.
  2. `GET /non-motor/settings` (`backend/app/non_motor/routers/settings_router.py` L53–58) has only `_auth: AuthContext = Depends(current_auth)` with no admin guard, triggering `Privileged GET /settings lacks admin-tier RBAC guard`.

### Exact Changes
1. **Add canonical portal-admin dependencies in `backend/app/api/deps.py`:**
   - Add `require_nonmotor_portal_admin(user: User = Depends(current_user)) -> User` that enforces `require_portal_access(user, "non_motor")` AND `has_portal_admin(user, "non_motor")` (raising `403` otherwise).
   - Optionally add matching `require_motor_portal_admin` for symmetry if useful.
2. **Harden all 5 Non-Motor routers explicitly (without weakening `security-audit.py`):**
   - `backend/app/non_motor/routers/settings_router.py`: Replace private `_require_nonmotor_admin(auth)` with `Depends(require_nonmotor_portal_admin)` on `PUT /settings`, `POST /settings/clause-rules`, `PUT /settings/clause-rules/{rule_id}`, `DELETE /settings/clause-rules/{rule_id}`. For `GET /settings`, decide intentionally: if Non-Motor Staff needs read-only access to renewal thresholds in the UI, keep Staff read access via a non-`/settings` read route or verify UI usage; if `/settings` is admin-only (matching Motor `/settings`), guard `GET /settings` with `Depends(require_nonmotor_portal_admin)`.
   - `backend/app/non_motor/routers/trash_router.py`: Replace `_require_nonmotor_admin(auth)` on `delete-forever` and `empty` with `Depends(require_nonmotor_portal_admin)`, and enforce `require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)` on `restore` routes.
   - `backend/app/non_motor/routers/copilot_router.py`, `backend/app/non_motor/routers/ledger_router.py`, `backend/app/non_motor/routers/sessions_router.py`: Enforce explicit `require_role(auth.user, Role.DEV, Role.ADMIN, Role.STAFF)` (or a shared `require_nonmotor_operator` dependency that calls `require_portal_access(user, "non_motor")` + `require_role(user, Role.DEV, Role.ADMIN, Role.STAFF)`) on every mutating `POST`/`PUT`/`PATCH`/`DELETE` route, matching `AGENTS.md` Section 2 ("Every mutating POST/PUT/PATCH/DELETE route enforces `require_role` + CSRF").
3. **Register canonical portal guards in `commands/security-audit.py`:**
   - Add `"require_nonmotor_portal_admin"` (and `"require_motor_portal_admin"`) to `ADMIN_GUARD_NAMES`, and `"require_nonmotor_portal_user"` / `"require_motor_portal_user"` / `"require_nonmotor_operator"` appropriately to `BUSINESS_GUARD_NAMES` only after confirming each function actually enforces real portal + role checks in `backend/app/api/deps.py`.

### Verification
```powershell
.\.venv\Scripts\python.exe commands\security-audit.py --strict
.\.venv\Scripts\python.exe -m pytest -q tests/security/test_portal_isolation_boundary.py tests/harness/test_security_audit_and_tripwire.py
```
- Expected: `Security & Static Audit Summary: CRITICAL=0, HIGH=0` (`EXIT=0`) and all security/isolation tests pass.

---

## Phase 4 (P0): Clear Tripwire Alerts & Regenerate `CODEBASE-MAP.md` (`6/6` CI Integrity Gates Green)

### Root Cause
- `.agents/hooks/daily_radar.py --offline --dry-run --strict` currently exits `1` because `.agents/logs/tripwire-alerts.log` has 20 accumulated entries (including stale deleted `copilot_sql.py` and 4 `PII_OR_SECRET` hits on dummy DB URLs in `tests/security/test_portal_isolation_boundary.py` L92–98).
- `commands/update-code-map.py --check` exits `1` because `docs/generated/CODEBASE-MAP.md` has not been regenerated after Non-Motor Overhaul Plans 01–06.

### Exact Changes
1. **Fix `PII_OR_SECRET` test fixtures in `tests/security/test_portal_isolation_boundary.py` (L92–98):**
   - Replace `postgres:secret@host.docker.internal:54322` / `rl_nonmotor_app:secret@127.0.0.1:54322` with the `commands/security-audit.py`-allowlisted CI dummy format (`postgresql://postgres:ci@127.0.0.1:5432/postgres` vs `.../rl_nonmotor`), while keeping the exact same distinct-DB assertion intact.
2. **Verify `backend/app/non_motor/copilot/tool_declarations.py` & `tests/security/test_portal_isolation_boundary.py` pass tripwire cleanly** (confirm why lines 26 & 143 of `tool_declarations.py` were flagged previously — line 143 no longer exists in the 135-line file, and line 26 is plain docstring/tool text).
3. **Clear `.agents/logs/tripwire-alerts.log`** (truncate to empty) only after verifying `security-audit.py --strict` produces `0` `CRITICAL` and `0` `HIGH` findings.
4. **Regenerate code map:**
   ```powershell
   .\.venv\Scripts\python.exe commands\update-code-map.py --write
   ```
5. **Re-run all 6 CI Security & Integrity Gates:**
   ```powershell
   .\.venv\Scripts\python.exe commands\verify-brain.py
   .\.venv\Scripts\python.exe commands\security-audit.py --strict
   .\.venv\Scripts\python.exe commands\update-code-map.py --check
   .\.venv\Scripts\python.exe commands\sync-agent-bridges.py --check
   .\.venv\Scripts\python.exe commands\skills-manager.py doctor --check
   .\.venv\Scripts\python.exe .agents\hooks\daily_radar.py --offline --dry-run --strict
   ```
   - Expected: All 6 commands exit `0` (`daily_radar` outputs `"status": "NOOP"`).

---

## Phase 5 (P1): Fix Playwright E2E StrictMode Flake & Reconcile `backend/tests/`

### 5.1 — Fix Playwright E2E `liveStaffFetches` Assertion
- File: `frontend/e2e/a11y-and-responsive.spec.ts` (L289–291).
- **Root Cause:** `frontend/playwright.config.ts` starts `npx next dev` locally (React StrictMode enabled -> double-mounts `useEffect` -> `liveStaffFetches === 2`), whereas CI runs `node .next/standalone/server.js` (`NODE_ENV=production` -> `liveStaffFetches === 1`).
- **Fix:** Keep the strict single-fetch guarantee under production (`process.env.CI ? expect(liveStaffFetches).toBe(1)`), and allow `1..2` under local `next dev` (or verify `AppShell` mounts only once via DOM assertion so duplicate-`AppShell` bugs are still caught in both modes).
- **Verification (both modes):**
  1. Local `next dev`: `npx playwright test e2e/a11y-and-responsive.spec.ts --project=chromium` -> `4 passed` (`EXIT=0`).
  2. Production standalone (mirroring CI): inside `frontend/`, run `npm run build`, set `$env:CI = "true"`, run `npx playwright test e2e/a11y-and-responsive.spec.ts --project=chromium` -> `4 passed` (`EXIT=0`).

### 5.2 — Fix Broken `backend/tests/` & Ensure CI Covers `test_copilot_agent.py`
- Currently `pytest.ini` has `testpaths = tests`, so CI never runs `backend/tests/test_copilot_agent.py` (29 passing tests), and 2 untouched legacy files in `backend/tests/` have 9 failures:
  1. `backend/tests/test_snapshot_preferences.py` (7 failures: `sqlite3.OperationalError: no such table: user_portal_roles`): Update its SQLite test table-creation fixture to include `UserPortalRole.__table__` (or `Base.metadata.create_all` matching `tests/` fixtures).
  2. `backend/tests/test_conditional_box2_promotion.py` (2 failures: `assert '' == 'Up to 10 Years'`): Inspect `render_context.py` / `betterment_engine.py` vs v34 percentage-free betterment rules to confirm whether empty `""` vs `"Up to 10 Years"` is the intended current display behavior, and fix either the regression or the stale test assertion cleanly.
  3. **CI Coverage Parity:** Either consolidate `backend/tests/*.py` into `tests/` (matching `AGENTS.md` Test Hygiene) or add `backend/tests` to `pytest.ini` (`testpaths = tests backend/tests`, `pythonpath = backend`) so CI executes all 1,650+ tests automatically.
- **Verification:**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q
  $env:PYTHONPATH = "backend"; .\.venv\Scripts\python.exe -m pytest backend/tests -q
  node tests/non_motor/test_subgrid_alignment.mjs
  ```
  - Expected: `0` failures across all three.

---

## Phase 6 (P1): Dual-DB PostgreSQL Migration Replay, Living Docs Sync & Full Strict Readiness Gate

1. **Isolated PostgreSQL Dual-DB Migration Replay & Contract Tests:**
   - Start or point to a dedicated **local/isolated** PostgreSQL instance (never live production!), provision `rl_motor` + `rl_nonmotor` test databases, and replay:
     - `PYTHONPATH=backend .\.venv\Scripts\python.exe -m app.db.migrations --allow-local` (must cleanly apply `134_per_quotation_checked_and_task_override.sql` and `135_notification_portal_scope.sql`).
     - `PYTHONPATH=backend .\.venv\Scripts\python.exe -m app.db.migrations --target non_motor --allow-local` (must cleanly apply `004_non_motor_ledger_rules_and_verification.sql` and `005_non_motor_copilot_and_artifacts.sql`).
     - Verify schema readiness via `verify_schema_version()` and `verify_nonmotor_schema_version()`.
     - Run `RL_TEST_POSTGRES_URL=... .\.venv\Scripts\python.exe -m pytest -q tests/security/test_postgres_schema_contracts.py` -> must pass with `0` skipped and `0` failed.
2. **Living Documentation Sync:**
   - Update `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md` (if any new constraints/tables from M134/M135 or Phase 1/2/3 changed).
   - Update `docs/core/STATE.md` (keep `<= 80` lines; archive older bullets into `docs/history/` if needed so `verify-brain.py` stays green).
   - Re-run `.\.venv\Scripts\python.exe commands\update-code-map.py --write`.
3. **Full Strict Readiness Gate (Zero Failures Allowed):**
   - Backend full suite: `.\.venv\Scripts\python.exe -m pytest -q` -> `0` failed
   - Non-Motor subgrid JS test: `node tests/non_motor/test_subgrid_alignment.mjs` -> `0` failed
   - All 6 CI Security & Integrity scripts (`verify-brain.py`, `security-audit.py --strict`, `update-code-map.py --check`, `sync-agent-bridges.py --check`, `skills-manager.py doctor --check`, `daily_radar.py --offline --dry-run --strict`) -> all `EXIT=0`
   - Frontend (inside `frontend/`):
     - `npm run lint` -> `0` errors
     - `npx next typegen` -> `EXIT=0`
     - `npx tsc --noEmit` -> `EXIT=0`
     - `npm run build` -> `EXIT=0` + confirm `.next/standalone/server.js`, `.next/standalone/.next/static`, `public/maplibre-gl-worker.mjs`
     - `npx playwright test e2e/a11y-and-responsive.spec.ts --project=chromium` -> `4 passed` (`EXIT=0`)

---

## Phase 7: Git Commit, Push & Release (Requires Owner Confirmation)

Choose **one** release path after Phase 6 passes 100%:

- **Option A — Unified `v34.3` Release (Recommended once all 6 phases pass):**
  1. Stage all verified changes on `v34.3`, commit cleanly, and publish `git push -u origin v34.3`.
  2. **Only after explicit owner confirmation:** merge `v34.3` (`--no-ff`) into `main`, push `origin/main`, stay checked out on `v34.3`, and monitor GitHub Actions `Deploy` workflow (`gh run watch`) until both `Test backend and build frontend` and `Deploy main to VPS` finish green.
- **Option B — Motor-Only Release First (if owner wants Motor deployed before Non-Motor):**
  1. Commit Motor files + Phase 1/Phase 2 fixes (`migrations/134_*`, `tables.py` M134 hunks only, Motor backend/frontend/tests, `deploy.yml`, `.gitignore`) while keeping Non-Motor Overhaul + `migrations/135_*` + `notification_service.py` + `app-shell.tsx` + `inbox/page.tsx` uncommitted or on a separate `v34.4` branch.
  2. Regenerate `docs/generated/CODEBASE-MAP.md` against the Motor-only tree and re-run the entire Strict Readiness Gate before pushing/merging `v34.3`.
