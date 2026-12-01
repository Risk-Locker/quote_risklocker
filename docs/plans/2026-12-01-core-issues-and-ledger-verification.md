# Core Issues Forensics, Prioritized Fix Roadmap & Live Ledger Verification Tracker

> **Created:** 2026-12-01 | **Status:** P0-A, P0-B, and P0-C Implemented & Automated Suite Verified (Pending Deploy & Live Ledger Checks)  
> **Purpose:** Single persistent tracker for all verified root causes across Production Console Stability, Vehicle/Customer Ledger Extraction & Provenance, Betterment Waiver Rules, and the Security/Code-Hygiene Audit Waves (`commands/security-audit.py`). After each fix phase, verify every checkbox below against live ledgers in RiskLocker.

---

## 1. Executive Priority Order (Immediate P0 vs Phased Waves)

### Immediate P0 (Fix First — Active Data Corruption, Broken Core Workflows & Production Errors)
1. **P0-A — Production Stability & Console Noise**
   - Eliminate `422` polling storm on `/api/realtime/presence?scope=subagents&resource_id=workflow-policy`.
   - Stop unnecessary background polling when SSE is healthy or user is unauthenticated, and back off on `401`/`422`/`502`.
   - Mitigate `502 Bad Gateway` / `ERR_HTTP2_PROTOCOL_ERROR` on save & SSE endpoints (process memory/reload stability + deploy alignment).
   - Add `favicon.ico` / app icon to eliminate `404` console noise.
2. **P0-B — Vehicle & Customer Ledger Protection, Placeholder Guard & Source Provenance**
   - Eliminate `"Not Stated"` / `"Non Stated"` / `"N/A"` overwrites in extraction, customer resolution, ownership conflict gate, and comparison ledger waterfall.
   - Anchor in-tenure uploads (`session.tenure_id` already present) directly to the existing `InsuranceTenure` / `TrackedVehicle` / `CustomerAccount` first.
   - Replace blind newest-first waterfall overwriting with **completeness-first source selection + non-destructive fill-blanks** and expose which quotation PDF (or manual edit) the ledger is following.
3. **P0-C — Betterment Waiver Strict 4-Rule Engine**
   - Enforce exact 4-rule placement & sync across **Comparison Matrix**, **Quotation Workspace (Box 1 vs Box 2)**, and **Design 2 A4 PDF**:
     1. Completed age `< 5` years (any insurer, Private Car Comprehensive) -> **Box 1** (Free Added Coverage).
     2. Completed age `5–10` years -> **QBE** in **Box 1**; **all other insurers** in **Box 2** (unchecked by default).
     3. Completed age `5–10` years (non-QBE) with betterment peril bought -> **Box 2 checked** (never Box 1).
     4. Completed age `> 10` years (11+ yrs) -> **Hidden from both Box 1 and Box 2** (likewise hidden for Commercial/Lorry/Motorcycle/TPO/TPFT).

### Hardening Waves (P1–P3 — `commands/security-audit.py` Baseline: `CRITICAL=91, HIGH=461, MEDIUM=108`)
- **Wave 1 (Quick Surgical Security & Correctness):** `NO_DUNDER_IMPORT` (10 spots), `STDOUT_PRINT` (10 spots), `LEAP_YEAR_DAYS` (8 spots), `PLAYWRIGHT_NO_SSRF_GUARD` (2 spots), `SSRF_UNGUARDED_HTTP` (1 spot), `FORMULA_POW_DOS` + `SSRF_IN_FORMULA` (3 spots).
- **Wave 2 (API Security & RBAC):** `MISSING_RBAC` (67 endpoints across `backend/app/api/routers/catalogs.py`, `backend/app/api/routers/copilot.py`, `backend/app/api/routers/insights.py`, `backend/app/api/routers/pic.py`, `backend/app/api/routers/sessions.py`, `backend/app/api/routers/system.py`, `backend/app/api/routers/templates.py`) + `UNTYPED_ADMIN_PAYLOAD` (8 routes in `backend/app/api/routers/copilot.py` & `backend/app/api/routers/system.py`).
- **Wave 3 (Storage & Read-Only GET Invariants):** `STORAGE_BYPASS` (14 spots) + `MUTATING_GET` (8 endpoints across `catalogs.py`, `comparison.py`, `sessions.py`, `templates.py`).
- **Wave 4 (Frontend Security & UI Polish):** `XSS_DOM_SINK` (4 spots) + `NATIVE_DIALOG` (8 `window.alert`/`confirm`/`prompt` calls).
- **Wave 5 (Gradual `Decimal` & Modularity Refactor):** Migrate `FLOAT_MONEY` to `Decimal` module-by-module (starting with `backend/app/services/road_tax_engine.py`, `backend/app/services/formula_evaluator.py`, and `backend/app/services/marketing_comparison_service.py`), and split `MONOLITH_PY` / `MONOLITH_TS` files opportunistically when actively working inside them.

---

## 2. Verified Forensic Root Causes

### Track A — Production Console Errors (`422`, `502`, `ERR_HTTP2_PROTOCOL_ERROR`, `404`, `401`)

| Symptom | Verified Root Cause & Code Location |
| :--- | :--- |
| **`422` on `/api/realtime/presence?scope=subagents&resource_id=workflow-policy`** | 1. **Frontend/Backend Deploy Drift:** `frontend/src/components/subagents/useSubagentWorkspaceGate.ts` (added in `27afbee`) subscribes with `scope: "subagents"`, `resourceId: "workflow-policy"`, `registerPresenceOnMount: false`. `backend/app/api/routers/realtime.py` only added `"subagents"` to `RealtimeScope` later in `d4c28cf`, so a live VPS running pre-`d4c28cf` backend rejects `"subagents"` with `422`.<br>2. **Unconditional 10s Polling:** `frontend/src/hooks/useRealtimeSync.ts` (lines 313–413) calls `GET /realtime/presence` on mount and every `10s` even when `registerPresenceOnMount === false` and even when SSE is connected, without gating on authenticated `user` or stopping/backing off on `422`/`401`/`502`. |
| **`502 Bad Gateway` burst + `net::ERR_HTTP2_PROTOCOL_ERROR` on `/api/realtime/events`** | `ecosystem.config.cjs` runs a single `rl-quote-api` uvicorn worker with `max_memory_restart: "600M"`, and `.github/workflows/deploy.yml` reloads it in-place (`pm2 startOrReload ecosystem.config.cjs --update-env || true`). When `rl-quote-api` restarts (due to 600M RSS cap or deploy reload), `127.0.0.1:8100` temporarily refuses connections, causing Nginx (`deploy/nginx-quote-risklocker.conf`) to return `502` on active requests (`/api/comparison/.../entries/...`, `/api/settings/limits`, `/api/realtime/presence`) and sever open HTTP/2 SSE streams. |
| **`404` on `/favicon.ico`** | No `favicon.ico` exists under `frontend/` public assets and no `icon.*` metadata route exists in `frontend/src/app/layout.tsx` or `frontend/src/app/`. |
| **`401` on `/api/auth/me`** | Expected when loading unauthenticated, amplified by background hooks firing before auth state settles. |

---

### Track B — Ledger `"Not Stated"` Overwrites, Missing Source Provenance & In-Tenure Upload Bugs

1. **B-1 — Gemini extracts `"Not Stated"` / `"Non Stated"` on cropped screenshots:**  
   `GEMINI_EXTRACTION_SCHEMA` in `backend/app/extraction/gemini_extractor.py` does not explicitly instruct Gemini to output `""` when `customer_name`, `ic_or_brn`, `vehicle_no`, `car_brand`, `car_model`, `vehicle_year`, `chassis_no`, or `engine_no` are not printed on a cropped pricing screenshot.
2. **B-2 — Placeholder filters omit customer fields & `"Non Stated"`:**  
   - `backend/app/extraction/orchestrator.py` and `backend/app/workers/extraction_worker.py` only run `is_blocked_vehicle_field_value()` on vehicle keys (`vehicle_no`, `car_brand`, `car_model`, `chassis_no`, `engine_no`), **never** on `customer_name` or `ic_or_brn`.  
   - `BLOCKED_VEHICLE_FIELD_VALUES` in `backend/app/extraction/candidate_finder.py` includes `"NOT STATED"` / `"NOTSTATED"` but is missing `"NON STATED"`, `"NONSTATED"`, `"NOT AVAILABLE"`, and `"NOT PROVIDED"`.
3. **B-3 — In-tenure uploads ignore the existing ledger:**  
   In `backend/app/workers/extraction_worker.py`, `resolve_or_create_customer()` and `get_or_create_vehicle_tracking()` run **before** checking `session.tenure_id`. A cropped AmGen screenshot uploaded *inside* an existing `JX111` ledger creates a bogus `CustomerAccount` (`"NOT STATED"`) and a provisional `TrackedVehicle` (`UNPLATED*`), causing auto-hydration to pull empty values from the dummy vehicle instead of `JX111`.
4. **B-4 — Blind newest-first waterfall clobbers complete PDFs & writes back to DB:**  
   In `backend/app/services/marketing_comparison_service.py` (`get_marketing_comparison`), sessions are sorted strictly newest-to-oldest (`sessions_desc`):
   - Customer name waterfall only skips strings starting with `"UNSPECIFIED"`, so `"Not Stated"` / `"Non Stated"` from a newer screenshot wins and stops checking older complete quotations (e.g., QBE/STMB).
   - Plate waterfall skip list omits `NOTSTATED` / `NONSTATED`, grabs `"NOT STATED"` from the newer screenshot, and later `is_plate_undetected` replaces it with `"N/A"` without falling back to QBE.
   - Model/brand/chassis/engine waterfalls similarly stop on `"Not Stated"` / `"Non Stated"` and wipe chassis/engine to `""` without falling back.
   - Lines 1167–1247 then **persist** the corrupted values directly onto `InsuranceTenure`, `CustomerAccount`, and `TrackedVehicle`.
   - There is zero source-document provenance tracking showing which quotation PDF (or manual edit) owns the ledger identity.
5. **B-5 — False Ownership Conflict Gate & `⚠` ledger warnings:**  
   - `_PLACEHOLDER_CUSTOMER_NAMES` in `backend/app/services/vehicle_tracking_service.py` is missing `"not stated"` / `"non stated"`, and `check_vehicle_ownership_conflict()` has no placeholder guard. `is_same_customer("REAL OWNER", "Not Stated")` returns `False`, locking PDF export via `frontend/src/components/session-workspace/review-components/review-modals.tsx` and `frontend/src/components/session-workspace/review-components/review-banners.tsx`, while `backend/app/services/customer_account_service.py` emits `"Alternative name spelling detected: 'NOT STATED'"`.
   - `extract_tenure_review_flags()` in `backend/app/services/marketing_comparison/benefits_extractor.py` marks the whole ledger `⚠` whenever *any* partial screenshot has `status == "check_needed"`, even when another complete PDF in the tenure already supplied verified specs.

---

### Track C — Betterment Waiver Strict 4-Rule Breakdown (7 Root Causes)

1. **C-1 — Company-owned Private Cars falsely treated as Commercial/Lorry:**  
   `resolve_draft_betterment_policy_context()` in `backend/app/domain/betterment_engine.py` includes `"company"` inside `is_commercial_or_moto`, suppressing betterment for all `client_type="Company"` or `vehicle_type="CompanyCar"` private passenger cars.
2. **C-2 — `box2_optional` incomplete + synced Box 2 betterment misclassified into Box 1:**  
   - `resolve_benefit_cards()` in `backend/app/rendering/render_context.py` does not synthesize a Box 2 card when the catalog lacks an optional betterment offering and does not demote an existing Box 1 betterment card to Box 2 when `placement == "box2_optional"`.
   - `sync_session_draft_from_comparison()` in `backend/app/services/marketing_comparison/workspace_sync.py` activates betterment with `cost_status="included"`. Because `isPaidExtraBenefitCard()` in `frontend/src/components/template-canvas/shared.tsx` (used by `frontend/src/components/session-workspace/review-components/useBenefitOperations.ts`) treats `cost_status="included"` as Box 1 (`focCards`), purchased betterment lands in **Box 1** instead of **Box 2 checked** (`purchasedAddonCards`).
3. **C-3 — `placement == "hidden"` (>10 yrs) fails to hide auto-synced/extracted betterment:**  
   `_is_explicit_bet_card()` in `backend/app/rendering/render_context.py` treats `comparison_sync`, `extraction`, `extracted`, and any row with `selected_by` (stamped on auto-extracted rows in `backend/app/services/catalog_review_service.py`) as an explicit manual override, bypassing hiding on `11+`-year-old cars.
4. **C-4 — False positives & missed selections in peril detection:**  
   `check_has_betterment_peril()` in `backend/app/services/marketing_comparison/ncd_evaluator.py` matches the bare substring `"betterment"` anywhere in PDF disclaimer text (`combined_text` or `f.values()`), while `backend/app/api/routers/comparison.py` and `backend/app/services/marketing_comparison/covernote_sync.py` invoke it without inspecting active `DraftBenefitSelection` rows.
5. **C-5 — Broken Comparison <-> Workspace sync & uneditable synthetic `policy:` IDs:**  
   - `sync_comparison_from_workspace()` in `backend/app/domain/quote_sync_engine.py` sets `ce.waiver_betterment = has_bet_active` even for `<5yo` or QBE policies where Box 1 betterment is rendered synthetically (`selection=None`, `id="policy:..."`), overwriting valid `Yes (0%)` to `No` on unrelated workspace edits.
   - Synthetic `policy:...` cards in `frontend/src/components/session-workspace/review-components/benefits-manager-panel.tsx` cannot be toggled/edited cleanly via `benefit_update` / `select_catalog_offering` because they are not persisted DB rows.
6. **C-6 — Stale YOM & missing-YOM fallbacks:**  
   - `resolve_draft_vehicle_age()` in `backend/app/domain/betterment_engine.py` reads potentially stale/empty `draft.fields["vehicle_year"]` before authoritative `tracked_vehicle.manufacture_year` (falling back to `box2_optional` when age is `None`).
   - Unchecking betterment in `backend/app/api/routers/comparison.py` computes `veh_age = max(0, quote_year - (veh_yom or quote_year))` -> `0` -> `"Yes (0%)"` whenever YOM is missing, and line 1464 references non-existent `s_rev.company_id`.
7. **C-7 — Extraction order runs betterment seeding before vehicle age is resolved:**  
   In `backend/app/workers/extraction_worker.py`, `auto_apply_extracted_benefits()` / `seed_base_benefits()` execute before `TrackedVehicle` and `InsuranceTenure` are resolved and linked onto the session.

---

## 3. Phased Remediation Plan

| Phase | Scope | Target Files (High-Level) |
| :--- | :--- | :--- |
| **Phase P0-A** | Stop `422` presence polling loop, gate `useRealtimeSync` on auth + SSE/visibility + backoff, align VPS deploy commit check, add favicon/icon, inspect API RSS & reload behavior. | `frontend/src/hooks/useRealtimeSync.ts`, `frontend/src/app/layout.tsx`, `ecosystem.config.cjs`, `.github/workflows/deploy.yml` |
| **Phase P0-B** | Unified placeholder sanitizer (`Not Stated`, `Non Stated`, etc.), Gemini empty-string guard, in-tenure anchoring in `extraction_worker.py`, completeness-first non-destructive ledger resolver + source provenance badge/selector in `CustomerVehicleLedgerPane.tsx`, smart `extract_tenure_review_flags`. | `backend/app/extraction/candidate_finder.py`, `backend/app/extraction/gemini_extractor.py`, `backend/app/extraction/orchestrator.py`, `backend/app/workers/extraction_worker.py`, `backend/app/services/vehicle_tracking_service.py`, `backend/app/services/customer_account_service.py`, `backend/app/services/marketing_comparison_service.py`, `backend/app/services/marketing_comparison/benefits_extractor.py`, `frontend/src/components/comparison/components/CustomerVehicleLedgerPane.tsx` |
| **Phase P0-C** | Strict 4-rule Betterment Engine: fix `CompanyCar` classification, YOM priority, `check_has_betterment_peril` precision, Box 1 vs Box 2 checked (`paid`) vs Box 2 unchecked vs Hidden (`>10yo` / Commercial / Moto / TPO / TPFT), synthetic-to-persisted handling, and two-way Comparison <-> Workspace <-> Design 2 PDF parity. | `backend/app/domain/betterment_engine.py`, `backend/app/services/marketing_comparison/ncd_evaluator.py`, `backend/app/rendering/render_context.py`, `backend/app/services/marketing_comparison/workspace_sync.py`, `backend/app/domain/quote_sync_engine.py`, `backend/app/api/routers/comparison.py`, `backend/app/services/marketing_comparison/covernote_sync.py`, `backend/app/workers/extraction_worker.py` |
| **Waves 1–5** | Execute `commands/security-audit.py` remediation in 5 isolated waves (`NO_DUNDER_IMPORT` / `STDOUT_PRINT` / `LEAP_YEAR_DAYS` / SSRF -> `MISSING_RBAC` / Pydantic schemas -> `STORAGE_BYPASS` / `MUTATING_GET` -> `XSS_DOM_SINK` / `NATIVE_DIALOG` -> `FLOAT_MONEY` `Decimal` & monolith slicing). | See `commands/security-audit.py` output per wave |

---

## 4. Live Ledger Verification Matrix (Post-Fix Audit Checklist)

> **Instructions:** After each fix phase is deployed/run, test against real RiskLocker ledgers and record the exact Vehicle Plate / Tenure ID, result (`[x]` Pass / `[ ]` Fail), and notes below.

### 4.1 Ledger Extraction, Placeholder Guard & Provenance Checks

| Test ID | Scenario / Ledger Setup | Expected Outcome | Verified On Ledger / Plate | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **L-01** | Upload complete **QBE / STMB** PDF first -> then upload cropped **AmGen** pricing screenshot *inside* that ledger. | Ledger preserves 100% of QBE customer name, IC/BRN, plate, model, YOM, chassis & engine; zero `"Not Stated"` / `"Non Stated"`; zero Ownership Conflict Gate; zero false `⚠` ledger flags; Ledger pane shows source quotation (e.g., `QBE`). | | `[ ]` Pending | |
| **L-02** | Manually edit Customer Name / Model / YOM / CC in Ledger modal -> upload another partial quotation screenshot. | Manual edits are never overwritten by subsequent partial PDFs; source badge reflects `Manual Edit`. | | `[ ]` Pending | |
| **L-03** | Inside existing ledger (e.g., `JX111`), upload a PDF belonging to a **different** real plate or chassis (e.g., `ABC999`). | System refuses silent overwrite of `JX111` ledger identity and surfaces clear plate/chassis mismatch notice. | | `[ ]` Pending | |
| **L-04** | Company fleet with 5 identical cars: upload 1 full quotation per car (or shared base specs) + partial screenshots inside each specific car's ledger. | Each ledger keeps its own plate/chassis/specs cleanly isolated with zero cross-ledger contamination. | | `[ ]` Pending | |

### 4.2 Betterment Waiver Strict 4-Rule Checks

| Test ID | Scenario / Ledger Setup | Expected Outcome | Verified On Ledger / Plate | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **B-01** | Private Car `< 5` yrs (e.g., 2024 YOM, 2026 quote = 2 yrs), **non-QBE** (Etiqa / STMB / AmGen / Allianz / Lonpac / Sompo / Tune). | Comparison shows `Yes (0%)`; Quotation Workspace shows Waiver of Betterment in **Box 1** (`Up to 5 Years`), **NOT** in Box 2; Design 2 PDF Free Coverage matches Box 1. | | `[ ]` Pending | |
| **B-02** | Private Car `< 5` yrs, **QBE**. | Comparison shows `Yes (0%)`; Workspace shows Waiver of Betterment in **Box 1** (`Up to 10 Years`), **NOT** in Box 2; Design 2 PDF matches Box 1. | | `[ ]` Pending | |
| **B-03** | Private Car `5–10` yrs (e.g., 2019 YOM, 2026 quote = 7 yrs), **QBE**. | Comparison shows `Yes (0%)`; Workspace shows Waiver of Betterment in **Box 1** (`Up to 10 Years`), **NOT** in Box 2; Design 2 PDF matches Box 1. | | `[ ]` Pending | |
| **B-04** | Private Car `5–10` yrs (e.g., 2019 YOM = 7 yrs), **non-QBE**, NO betterment peril purchased (even if PDF footer mentions word `"betterment"`). | Comparison shows `No (25%)`; Workspace shows Waiver of Betterment **unchecked in Box 2** (`Up to 10 Years`), **NOT** in Box 1; Design 2 PDF omits Betterment. | | `[ ]` Pending | |
| **B-05** | Private Car `5–10` yrs, **non-QBE**, betterment peril **BOUGHT** (Endt 113 / 030 in PDF OR toggled Yes in Comparison). | Comparison shows `Yes (0%)`; Workspace shows Waiver of Betterment **checked in Box 2** (`purchasedAddonCards`), **NOT** in Box 1; unticking in Workspace syncs back to Comparison `No (X%)` and vice versa. | | `[ ]` Pending | |
| **B-06** | Private Car `> 10` yrs (e.g., 2014 YOM, 2026 quote = 12 yrs), **both QBE & non-QBE**. | Comparison shows `No (40%)`; Workspace **hides** Waiver of Betterment from **BOTH Box 1 and Box 2**; Design 2 PDF omits Betterment. | | `[ ]` Pending | |
| **B-07** | **Company-owned Private Car** (`SDN BHD`, `client_type="Company"` / `vehicle_type="CompanyCar"`), `< 5` yrs and `5–10` yrs. | Follows Private Car betterment rules (B-01..B-06), NOT falsely hidden as Commercial Lorry. | | `[ ]` Pending | |
| **B-08** | Commercial Lorry / Motorcycle / TPO / TPFT (any age). | Hidden from **BOTH Box 1 and Box 2** in Workspace; Comparison shows `No`. | | `[ ]` Pending | |

### 4.3 Console, Realtime & Security Audit Progression

| Test ID | Check Target | Expected Outcome | Baseline / Evidence | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **P-01** | Browser Console & Network tab on `quote.risklocker.com` (Comparison, Workspace, Subagents, Login). | Zero `422` on `/api/realtime/presence`, zero `404` on `/favicon.ico`, no 10s polling spam on `workflow-policy`, no `502` drops on entry edits. | Local `tsc`/`lint`/`build` & PM2 `768M`/`600M` ready | `[ ]` Pending | Deploy `v33.3` -> `main` to close live VPS console checks. |
| **A-01** | Audit Wave 1 (`python commands/security-audit.py`) | `NO_DUNDER_IMPORT=0`, `STDOUT_PRINT=0`, `LEAP_YEAR_DAYS=0`, `PLAYWRIGHT_NO_SSRF_GUARD=0`, `SSRF_UNGUARDED_HTTP=0`, `FORMULA_POW_DOS=0`, `SSRF_IN_FORMULA=0`. | Baseline: `CRITICAL=91, HIGH=461, MEDIUM=108` | `[ ]` Pending | |
| **A-02** | Audit Wave 2 (`python commands/security-audit.py`) | `MISSING_RBAC=0`, `UNTYPED_ADMIN_PAYLOAD=0`. | Baseline: `MISSING_RBAC=67`, `UNTYPED_ADMIN_PAYLOAD=8` | `[ ]` Pending | |
| **A-03** | Audit Wave 3 (`python commands/security-audit.py`) | `STORAGE_BYPASS=0`, `MUTATING_GET=0`. | Baseline: `STORAGE_BYPASS=14`, `MUTATING_GET=8` | `[ ]` Pending | |
| **A-04** | Audit Wave 4 (`python commands/security-audit.py`) | `XSS_DOM_SINK=0`, `NATIVE_DIALOG=0`. | Baseline: `XSS_DOM_SINK=4`, `NATIVE_DIALOG=8` | `[ ]` Pending | |
| **A-05** | Audit Wave 5 (`python commands/security-audit.py`) | `FLOAT_MONEY=0` across monetary/actuarial engines + opportunistic monolith reduction. | Baseline: `FLOAT_MONEY` cluster | `[ ]` Pending | |
