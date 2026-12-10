# RiskLocker Quotation Converter — Master Execution Plan: Universal 4-Surface Field Sync, Motorcycle & Cover Note Editability, 5-Sen Ceiling Round Off, Forward-Only Dual-BRN Extraction, & Ledger Filter UI Repair

> **Document Date:** 2026-12-10
> **Active Branch:** `v34.1` (workspace: `c:\Users\mahmud\Desktop\Code\risklocker\quote_risklocker`)
> **Target Audience:** Any developer or AI coding session picking this up cold in a fresh chat with zero prior conversation context.
> **Strict Rule on Prior Work:** Branch `v34.1` already contains verified, uncommitted fixes from earlier passes (`1522 passed, 7 skipped`, `verify-brain.py` PASS, frontend `tsc`/`lint`/`build` exit 0). **DO NOT** run `git reset`, **DO NOT** revert uncommitted changes on `v34.1`, and **DO NOT** commit, push, or merge to `main` without explicit owner confirmation.

---

## Copy-Paste Kickoff Prompt for a Fresh Chat

Copy and paste the block below into a brand-new chat to start executing this plan right away:

```text
Read `AGENTS.md`, `docs/core/STATE.md`, and the complete execution plan at `docs/plans/2026-12-10-master-universal-sync-rounding-brn-ledger-plan.md`. Follow the plan strictly from Stage 1 through Stage 6 on branch `v34.1` without dropping any requirement or re-asking settled product rules. Use plain, everyday English in all status updates and explanations, and verify every stage before moving on.
```

---

## Section 0 — Fresh-Chat Context, Baseline & Locked-In Product Rules

### 0.1 Environment & Toolchain Facts
- **OS / Shell:** Windows + Windows PowerShell 5.1 (**NOT** bash, **NOT** PowerShell 7).
  - Always chain commands with `;` and check `$LASTEXITCODE` — never use `&&` or `||`.
  - Use PowerShell cmdlets (`Select-String`, `Get-ChildItem`, `Get-Content`) — `rg`, `head`, `tail`, `grep`, `rm -rf` are not guaranteed.
- **Python Test Runner:** `.\.venv\Scripts\python.exe` (e.g. `.\.venv\Scripts\python.exe -m pytest -q --tb=short`).
- **Frontend Build / Checks (from `frontend/`):** `Set-Location frontend; npx tsc --noEmit; npm run lint; npm run build`.
- **Docs / Brain Integrity Check:** `.\.venv\Scripts\python.exe commands\verify-brain.py`.
- **Tech Stack:**
  - Backend: FastAPI + SQLAlchemy 2.0 + Pydantic v2 + PostgreSQL (`backend/app/`)
  - Frontend: Next.js 15 + React 19 + TypeScript + Tailwind CSS (`frontend/src/`)
  - Migrations: Raw idempotent SQL files (`migrations/001..127+.sql`) + test schemas (`tests/`)
  - PDF Rendering: Playwright Chromium (`backend/app/rendering/template_renderer_design2.py`, `backend/app/rendering/template_renderer.py`, `backend/app/rendering/render_context.py`) matched 1:1 with React live canvases (`frontend/src/components/template-canvas/design2-canvas.tsx`, `frontend/src/components/template-canvas/shared.tsx`).

### 0.2 What Is ALREADY Implemented & Verified on `v34.1` (Do NOT Redo or Undo)
1. **Motor Renewal Ledger Edit Parity (`EditVehicleDealModal`):** Full editing inside `/ledger` (vehicle category, ownership `Private`/`Company`, coverage type, road tax, runner fee, NCD, discounts, customer/plate/chassis) + vertically stacked Actions (`Compare`, `Logs`, `Edit`) + calm Search focus styling.
2. **Two-Step Vehicle Classification (`Category` -> `Ownership`):** System classifies `Car`, `Motorcycle`, or `Lorry` first (ignoring policy-wording exclusion text so motorcycles are never flagged as Lorry), then classifies `Private` or `Company` (Lorries default to `Company` without locking out `Private`). Backfill cleanup is in `migrations/126_vehicle_ownership_and_wob_towing_cleanup.sql`.
3. **Motorcycle & Lorry Towing Rule:** Hidden on Quotations; `"Not Included"` in Comparison. *(Note: must only act as default / auto-rule, never blocking explicit user overrides where editable.)*
4. **Percentage-Free Waiver of Betterment (WOB):** Removed `%` everywhere; shows `Yes`, `No`, or `Not Applicable` (`Not Applicable` for Motorcycle, Lorry, TPO, TPFT), with constant Design 2 text: `"Replacement with brand-new original parts without paying extra from own pocket."`
5. **Agreed Value -> Market Value / Not Applicable Fix:** Fixed inline switching and reverting across Quotation, Cover Note, and Historical policy cards (`benefits_extractor.py`, `workspace_sync.py`, `marketing_comparison_service.py`, `comparison.py`, `UnderwriterQuoteCard.tsx`, `PolicyBentoTiles.tsx`).
6. **4-Phase Car Plate No. Overhaul:** Added `JPJ Interchange` vs `Fix Typo` mode UI in `EditCustomerVehicleModal.tsx` and `edit-vehicle-deal-modal.tsx`, accepted commemorative plates (`MALAYSIA2026`), stopped `Close - Win` comparisons from overwriting `TrackedVehicle.vehicle_no` backwards, cleared detached cars' open tenures & drafts to `N/A`, and stopped false `CT9` vs `MALAYSIA2026` alerts via `VehiclePlateHistory`.
7. **Verification Gate & Duplicate Customer Fixes:** Added `motor_premium`, `roadtax`, and `service_fee` to the Verification Gate payload (`388.75` vs `288.75` false warning fixed), auto-downgraded false blocking holds on valid Old-vs-New SSM BRN pairs (`KEJAYA TUNNEL` `1415950-X` vs `202101015650`, `RAMACON` `787273-M` vs `200701029249`), fixed `"Same Company — Link Both BRNs & Proceed"` to merge duplicate same-company rows instead of raising HTTP `409`, hid `"Same Company"` for unrelated entity names (`RAMACON` vs `A L DAKSHNAMOORTHY`), and added `migrations/127_merge_duplicate_dual_brn_and_audit_cleanup.sql` (not yet executed on live DB).

### 0.3 Locked-In User Product Rules (Mandatory — Do NOT Re-Ask User)
1. **5-Sen Ceiling Round Off (`Round Off`):**
   - **Rule:** When Round Off is enabled, ALWAYS round **UP** to the next multiple of RM `0.05` (never round down!):
     - `.00` -> `.00`
     - `.01`, `.02`, `.03`, `.04` -> `.05`
     - `.05` -> `.05`
     - `.06`, `.07`, `.08`, `.09` -> `.10`
     - `.11`, `.12`, `.13`, `.14` -> `.15`
     - `.16`, `.17`, `.18`, `.19` -> `.20`
     - `45.97` -> `46.00`
   - **Scope:** Apply this exact 5-sen ceiling rule everywhere Round Off / 5-cent rounding exists:
     - Quotation Workspace **Review** (`/sessions/[id]/review`)
     - Quotation Workspace **Preview** (`/sessions/[id]/preview`)
     - **Design 2 Live Canvas** (`design2-canvas.tsx`) & **Design 2 Chromium PDF** (`template_renderer_design2.py`)
     - **Classic / Template 1** (`render_context.py`, `template_renderer.py`, `shared.tsx`)
     - **Comparison Workspace `5 Cents`** button & calculation (`currency_rounding.py`, `marketing_comparison_service.py`, `policy_timeline.py`, `whatsapp_teaser_factpack.py`, `comparison-matrix.tsx`)
     *(Note: Keep Comparison's `Whole RM` pill untouched for Comparison, while Quotation Workspace uses the new 5-Sen Ceiling Round Off.)*
2. **Manual `Save & Sync` in Quotation Workspace:**
   - **DO NOT** enable silent background auto-save in Quotation Workspace (`useReviewWorkspaceState.ts` `scheduleSave` stays manual because accidental edits are too risky).
   - Staged edits/toggles (including Round Off, Road Tax toggle, Runner Fee toggle, Discount, Sum Insured, Premium) MUST update the live preview immediately while staged, and clicking **Save & Sync** MUST sync **every** changed field reliably to Comparison, Cover Note, Ledger, and open tabs.
3. **Universal User Edit Sovereignty (All 200+ Editable Fields):**
   - Any AI heuristic, floor, statutory filter, or PDF OCR fallback (`Sum Insured >= 10000`, `Excess == 400 -> 0`, `TPO Sum Insured -> 0`, `Motorcycle Towing -> Not Included`, `Betterment -> Not Applicable`) applies **ONLY** to initial automatic extraction when NO manual user edit exists.
   - Whenever the user manually edits or clears a field from **any** screen (Quotation Workspace, Comparison Matrix, Cover Note modal, or Ledger Edit modal), on **any** vehicle type (`Car`, `Motorcycle`, `Lorry`, `EV`), that manual value MUST win 100% of the time and propagate cleanly everywhere it is stored/displayed.
4. **Forward-Only Dual-BRN Rule:**
   - Whenever a PDF prints **both** Old BRN + New 12-digit SSM BRN (for example STMB cover notes showing `200701029249` + `787273-M`), OR whenever the company already has a 12-digit New BRN in `customer_accounts`, the system MUST:
     1. Save the **New 12-digit BRN** as the primary `ic_or_brn` and `new_brn` on the draft.
     2. Save the Old BRN only as secondary `old_brn` on that **one** single `CustomerAccount`.
     3. Link the session, vehicle, and tenure to the New-BRN company row (never creating a second duplicate row holding the old BRN).
     4. Auto-close old `upload_gate` alerts pointing to an old tenure when `Assign Ledger` moves the session to a different tenure.
5. **Plain-English Communication Style:**
   - Explain all database changes by naming the exact table and what rows change; avoid vague phrases like "DB cleanup" or overly formal/technical jargon when talking to the user.

---

## Section 1 — Coding Style, Architecture Invariants & Project Rules

Every edit in this plan MUST obey these rules from `AGENTS.md`, `backend/AGENTS.md`, `frontend/AGENTS.md`, `migrations/AGENTS.md`, and `.agents/skills/`:

1. **Single-Agent Execution:** Default to **0 subagents** (work sequentially in one agent unless the user asks for subagents).
2. **Money Precision (`Decimal` Only on Backend):**
   - Use `decimal.Decimal` (`q2`, `Numeric(12,2)`) for all backend money, tax, NCD, discount, and rounding math. Never use Python `float` arithmetic on money.
   - If the frontend computes a temporary preview while edits are staged (before clicking `Save & Sync`), keep the calculation in pure integer-cent math inside one shared helper (`quotation-rounding.ts` to be created under `frontend/src/lib/`) matching the backend formula 1:1, and always replace with the authoritative backend snapshot after `Save & Sync`.
3. **API & DB Transaction Rules:**
   - `GET` routes remain strictly read-only (`allow_commit=False`).
   - All mutating routes require `require_role`, CSRF / origin checks, `db.commit()`, and `flag_modified(obj, "<json_column>")` whenever modifying JSON/JSONB columns (`fields`, `scalar_decisions`, `display_options`, `extra_addons`, `manual_overrides`, `stage_history`, `recommended_sum_insured_json`).
4. **Zero Dead UI & Design Tokens:**
   - Reuse existing UI primitives in `frontend/src/components/ui/` and `--rl-*` CSS tokens.
   - No `window.alert`, `window.confirm`, or `window.prompt`. Never swallow errors silently on user actions — show visible error banners/toasts and retain dirty state on failure.
5. **Design 2 1:1 Visual & PDF Parity (`.agents/skills/design2-pdf-parity/SKILL.md`):**
   - Any money formatting or Round Off logic added to `frontend/src/components/template-canvas/design2-canvas.tsx` MUST produce the exact same string and 1-page A4 height as `backend/app/rendering/template_renderer_design2.py`.
6. **Test & Living Documentation Hygiene:**
   - Add tests ONLY to consolidated domain test files (`tests/domain/test_currency_rounding.py`, `tests/unit/test_currency_rounding.py`, `tests/test_comparison_api.py`, `tests/test_chassis_vehicle_tracking.py`, `tests/test_ai_verification_gate.py`, `tests/unit/test_milestone1_save_sync_repairs.py`, `tests/unit/test_v30_8_realtime_and_box_parity.py`). **NEVER** create one-off versioned files like `tests/test_v35_*.py`.
   - After code changes, update `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`, `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md`, and `docs/core/STATE.md` (keeping `STATE.md` <= 80 lines), then run `.\.venv\Scripts\python.exe commands\verify-brain.py`.

---

## Section 2 — System Data Flow & Domino Chains Across All 4 Surfaces

```
                     +-------------------------------+
                     |      CustomerAccount DB       |  <- new_brn (primary 12-digit) + old_brn (alias)
                     |  TrackedVehicle + PlateHist   |  <- vehicle_no (current plate), chassis_no, vehicle_type, ownership_type
                     +---------------+---------------+
                                     |
                                     v
                     +-------------------------------+
                     |        InsuranceTenure        |  <- 1 policy year; road_tax, runner_fee, include_*, ncd_percentage,
                     |  (Motor Renewal Ledger SSOT)  |     quotation_discount, motor_discount_pct, won_premium, covernote_session_id
                     +---+-----------------------+---+
                         |                       |
          +--------------+                       +--------------+
          v                                                     v
+------------------------+                         +------------------------------+
|  TenureComparisonEntry | <=== 2-Way Sync ====>   |  Session + QuotationDraft    |
| (Comparison Columns &  |  workspace_sync.py      |  fields + scalar_decisions   |
|  Cover Note Card Reads)|  quote_sync_engine.py   |  + display_options + benefits|
+------------------------+  covernote_sync.py      +--------------+---------------+
          |                                                       |
          | policy_timeline.py                                    | build_workspace_snapshot / render_context.py
          v                                                       v
+------------------------+                         +------------------------------+
|  Comparison UI Cards   |                         | Review + Preview + PDF/Canvas|
|  & EditCoverNoteModal  |                         | (Design 2 Canvas & A4 PDF)   |
+------------------------+                         +------------------------------+
```

### Critical Domino Realization: Why Quotation Edits Failed to Sync to Comparison & Cover Notes
The Quotation Workspace saves manual edits using:
- `field["status"] = "ready"`
- `field["source"] = "manual"`
- `draft.scalar_decisions[field_name] = {"decision": "edit" | "clear", "decided_by": ..., "decided_at": ...}`

Whereas the Comparison & Cover Note readers (`backend/app/services/marketing_comparison/benefits_extractor.py`, `policy_timeline.py`, `quote_sync_engine.py`) checked ONLY `field["status"] == "manual_override"` (written by Comparison's modal/inline editors) — or didn't check manual flags at all (`_extract_vehicle_sum_insured`, `_extract_excess`)! Fixing that single split-brain contract across all readers + writers makes Quotation Workspace, Comparison Matrix, Cover Notes, and Ledger behave as ONE unified system.

---

## Section 3 — Workstream 1 (Stage 1 / P0 Immediate UI Fix): Motor Renewal Ledger Overlapping Filter Bar

### Problem Observed in User Screenshot
In `/ledger`, the 4 status filter buttons (`All Renewals (496)`, `Issued Policies (352)`, `Awaiting Cover Note (144)`, `Lost Clients & Win-Backs`) stacked vertically underneath the floating Search box and Plate/Subagent dropdowns, making `Issued Policies` and `Awaiting Cover Note` unreadable and unclickable.

### Root Cause
In `frontend/src/components/tenures/LedgerFiltersBar.tsx`:
- Line `405`: Outer 2-row card `<div className="bg-[#f5f5f7] py-2.5 px-3 rounded-[var(--rl-radius)] border border-[#e5e5ea] shadow-xs space-y-2.5 transition-all">`
- Line `407`: Row 1 wrapper `<div className="flex items-center justify-between flex-wrap gap-2">` **is never closed before Row 2 (`line 497`)**!
- Because Row 1 (`flex-wrap`) is still open, Row 2 (`Search` + filters + `Show Superseded` + `Amend Plate` + `Add Vehicle`) renders **inside Row 1**, squeezing the `<div className="... w-fit max-w-full flex-wrap">` button bar at line 409 onto the left while the search bar overlaps it — and line `694` has an extra dangling `</div>`.

### Exact Code Fix
1. File: `frontend/src/components/tenures/LedgerFiltersBar.tsx`
2. Right after line `494` (`</TenureBulkActions>` closing wrapper `</div>`), **close Row 1's wrapper `</div>`**.
3. Keep Row 2 (`{/* Row 2: Search & Filter Controls */}` at lines `496–693`) as a sibling direct child of line `405`'s `space-y-2.5` container, and give Row 2 `w-full` (`<div className="flex items-center justify-between gap-2 flex-wrap pt-2 border-t border-[#e5e5ea]/80 w-full">`).
4. Remove the extra dangling closing `</div>` around line `694` so JSX tag depth balances cleanly (`405` opens container, `407..495` is Row 1, `497..693` is Row 2, `694` closes `405`).
5. Ensure the button container at line `409` uses `w-full sm:w-fit` cleanly without wrapping weirdly at standard desktop widths (`1280px+`).

---

## Section 4 — Workstream 2 (Stage 2 / P0 Core Sync Overhaul): Universal 4-Surface Sync + Motorcycle & Cover Note Editability

### 4.1 All 8 Structural Sync & Edit Blockers Found in Audit

| # | Exact File & Lines | Root Cause in Code | Exact Fix |
|---|---|---|---|
| **S1** | `backend/app/domain/quote_sync_engine.py` + `backend/app/services/marketing_comparison/benefits_extractor.py` (all extractors) + `policy_timeline.py` | Workspace saves `status="ready"`, `source="manual"`, and `draft.scalar_decisions[k] = {"decision": "edit" \| "clear"}`. Comparison extractors check ONLY `status == "manual_override"` (ignoring Quotation Workspace edits completely). | Add shared helper `is_manual_draft_field(fields, key, *, scalar_decisions=None) -> bool` returning `True` if `status == "manual_override"` OR `source == "manual"` OR `scalar_decisions.get(key, {}).get("decision") in {"edit", "clear"}`. Pass `scalar_decisions=getattr(getattr(s_obj, "draft", None), "scalar_decisions", None)` into `_extract_vehicle_sum_insured`, `_extract_vehicle_motor_premium`, `_extract_valuation_type`, `_extract_excess`, `_extract_ncd_from_draft`, and `_resolve_comparison_benefits`. |
| **S2** | `benefits_extractor.py` L672–729 (`_extract_vehicle_sum_insured`) | **3 bugs break Motorcycles & lowered values:** (1) L695 requires `c >= 10000`, so a Motorcycle with RM `4,500` or RM `8,000` sum insured skips L695, falls through to PDF text scan (L702–725), and if PDF prints `"PA RM 10,000"` or similar it grabs the wrong number or loses edits; (2) L676 returns `ZERO` for `Third Party` even if user explicitly overrode Sum Insured; (3) L695–699 takes `max(c_cov, c_mkt, c_agr, c_sum)` across stale `market_value`/`agreed_value`, bouncing lowered values back up! | 1) FIRST check if `sum_insured` or `coverage_amount` is manual via `is_manual_draft_field`: if manual, return that exact non-negative `Decimal` (`sum_insured` preferred if both manual, or latest; never run PDF text scan or `max()` over stale `market_value`/`agreed_value`; if manual `"clear"`, return `ZERO`).<br>2) For non-manual auto-extraction: keep `TPO -> ZERO`, detect Motorcycle via `is_motorcycle_or_lorry` / `car_model` and lower threshold from `10000` to `Decimal("500")` for Motorcycles; prefer explicit `sum_insured` / `coverage_amount` cleanly. |
| **S3** | `frontend/src/components/session-workspace/review-components/useReviewWorkspaceState.ts` L464–468, L514–518, L242 + `backend/app/services/marketing_comparison/workspace_sync.py` L524–530 | Editing `Sum Insured` in Quotation Workspace also wrote that number into `market_value` and `agreed_value`! And `L242` rejected `det < 1000` on small vehicles/clearings. Meanwhile Comparison's `workspace_sync.py` updated `sum_insured`/`coverage_amount` without clearing stale numeric `market_value` / numeric `agreed_value`. | Remove `market_value` and `agreed_value` writes when editing `sum_insured` in `useReviewWorkspaceState.ts` (`L464–468` and `L514–518`). Remove the `numDet < 1000` override at `L242`. In `workspace_sync.py` when `sum_insured` is edited, sync `market_value` only by removing stale numeric `market_value` (pop stale numeric `market_value`, and clear `agreed_value` only if numeric — never wipe boolean `"Yes"`/`"No"`). |
| **S4** | `benefits_extractor.py` L855–895 (`_extract_excess`) | **Scan runs BEFORE fields!** `extract_strict_schedule_excess(operative_txt)` at L867 returns PDF text BEFORE checking user edits in `f`, and L879 blindly zeroes `RM 400` even if the user manually entered RM 400 excess! | Check `is_manual_draft_field` on `excess_amount`, `excess`, `policy_excess` FIRST — BEFORE raw PDF text scanning and BEFORE `ex_amt == 400 -> ZERO`! Handle `"N/A"`, `"NIL"`, `"0"`, `"0.00"` as `ZERO`. |
| **S5** | `benefits_extractor.py` L736–785 (`_extract_vehicle_motor_premium`) & L234–290 (`_extract_ncd_from_draft`) & L788–812 (`_extract_valuation_type`) & L1450–2180 | Only checked `status == "manual_override"`; missed `source == "manual"` and `scalar_decisions` from Quotation Workspace! And allowed manual `0.00` premium to fall back to PDF extracted premium (`if manual_prem > ZERO`). | Replace all `status == "manual_override"` checks with `is_manual_draft_field(...)`. When `premium` is manually edited/cleared to `0.00` (check `"clear"` or explicit `"0"` / `"0.00"`), allow `ZERO` to win instead of falling back to PDF totals. Also honor manual `"clear"` on `windscreen_sum_insured`, `special_perils`, `llp`, `llop`, `towing_limit`. |
| **S6** | `backend/app/domain/quote_sync_engine.py` L495–774 (`sync_comparison_from_workspace`) + `backend/app/services/marketing_comparison/policy_timeline.py` L418–550 + `covernote_sync.py` | **Cover Note Workspace -> Comparison broken when:**<br>1) `all_tenure_entries` is empty or Cover Note is a sibling session without a matching `ce.session_id == session.id` (`L563` only updates `won_premium` and returns, never touching `policy_number`, `winning_company_id`, `coverage_start_date/end_date`, `valuation_type`, or `included_perils`!).<br>2) Even when `ce` exists, `sync_comparison_from_workspace` does not clear stale `included_perils` manual override on `draft.fields`, refuses `0` when `mp_dec == 0` / `si_dec == 0` (`L589`/`L594`), and doesn't bump `tenure.last_activity_at` or `session` dates.<br>3) `policy_timeline.py` L418–550 reads Cover Note fields from `active_sess.draft.fields` via `_extract_*` — once S1–S5 use `is_manual_draft_field`, Cover Note cards immediately reflect Quotation Workspace edits; also honor manual `towing_limit` / `waiver_betterment` when user explicitly overrode them in Cover Note modal or Quotation Workspace! | 1) Always run full Cover Note tenure sync whenever `session.id == tenure.covernote_session_id` OR `session.document_type == "covernote"` (update `tenure.policy_number` from `quotation_reference`/`policy_number`, `tenure.winning_company_id` & `session.detected_company` from `insurance_company`, `session.coverage_start_date`/`end_date` & `tenure.coverage_*`, and `tenure.won_premium`).<br>2) When `changed_paths` explicitly contains `fields.sum_insured` or `fields.premium`, allow `0.00` to sync instead of skipping `<= ZERO`.<br>3) In `sync_comparison_from_workspace`, when `has_benefit_mutation` runs on Quotation Workspace Box 2, rebuild or clear stale `included_perils` (`manual_override`) in `draft.fields` so Comparison Cover Note / Quotation tiles reflect Box 2 benefit changes!<br>4) In `policy_timeline.py` L481–506: if user has a manual override on `towing` or `waiver_of_betterment` (`is_manual_draft_field` or `is_field_overridden`), display the user's explicit value instead of locking out `Motorcycle`/`Lorry`. (Keep `"Not Included"` / `"Not Applicable"` as the automatic default whenever NOT manually overridden.)<br>5) In `covernote_sync.py`: increment `cn_session.draft.revision += 1` whenever `cn_session.draft` is modified, so Quotation Workspace tabs never hit stale revision `409` or miss Cover Note modal updates! |
| **S7** | `backend/app/services/workspace_patch_service.py` L1943–2165 + `frontend/src/components/session-workspace/review-components/policy-fields-card.tsx` + `backend/app/services/tenure_identity_sync_service.py` | 1) Quotation Workspace had **NO Ownership (`Private`/`Company`) selector** at all.<br>2) `sync_field_paths` missed `fields.ownership_type`, `fields.client_type`, `fields.policy_number`, `fields.quotation_reference` (Cover Note ref), and did not pass `ownership_type` to `sync_tenure_identity_transaction`.<br>3) Clearing (`decision == "clear"`) `roadtax`, `service_fee`, `ncd_percent`, `motor_discount_pct`, or `quotation_discount` in Quotation Workspace resulted in `val_rt = None` and silently left old values on `InsuranceTenure`!<br>4) Changing `vehicle_no` to `"N/A"` worked, but changing `vehicle_no` to a valid plate did not pass `plate_change_mode` cleanly (should default `"interchange"` if changing an existing real plate, `"correction"` if unplated/provisional). | 1) Add `ownership_type` (`Private` / `Company`) select control to `policy-fields-card.tsx` `AUXILIARY_VEHICLE_FIELDS` (using `Vehicle Category -> Ownership` rules: Lorry auto-defaults `Company` on switch unless changed by user, never locked).<br>2) Add `"fields.ownership_type"`, `"fields.client_type"`, `"fields.policy_number"`, `"fields.quotation_reference"` to `sync_field_paths` in `workspace_patch_service.py` and forward `ownership_type` to `sync_tenure_identity_transaction`.<br>3) Detect `decision == "clear"` on numeric ledger fields (`roadtax`, `service_fee`, `motor_discount_pct`, `quotation_discount` -> `0.0`, `ncd_percent` -> `None`) when explicitly cleared in Quotation Workspace so clearing actually clears on Ledger & Comparison!<br>4) In `workspace_patch_service.py`, when `fields.vehicle_no` changes from one real plate to another real plate, pass `plate_change_mode="interchange"` (or `"correction"` if previous plate was provisional/`N/A`) into `sync_tenure_identity_transaction`. |
| **S8** | `backend/app/api/routers/sessions.py` L1953 (`draft_workspace_patch`) + `backend/app/api/routers/comparison.py` L2966 (`patch_tenure_covernote`) | `draft_workspace_patch` published realtime SSE events to `extra_scopes=("sessions", "comparison")` — missing `"ledger"`. `patch_tenure_covernote` published to `extra_scopes=("ledger",)` — missing `"workspace"` & `"sessions"`. | Change `draft_workspace_patch` to `extra_scopes=("sessions", "comparison", "ledger")`, and change `patch_tenure_covernote` to `extra_scopes=("ledger", "workspace", "sessions")`. Ensure `Comparison -> Matrix / CoverNote` mutations also sync cleanly when open tabs are idle. |

---

### 4.2 Complete 4-Surface Editable Field Audit Matrix (All Field Groups — Zero Gaps)

During implementation & testing, verify **every single group below** works when edited from ANY surface (Ledger Edit Modal, Comparison Inline/Modal, Cover Note Modal, Quotation Workspace Review/Preview) across `Car`, `Motorcycle`, `Lorry`, and `EV`:

| Field / Group | Storage Column(s) | Must Be Editable On | Sync Rule & Sovereignty Verification |
|---|---|---|---|
| **Customer Name & IC / BRN (`New` + `Old`)** | `customer_accounts.*`, `insurance_tenures.customer_name`, `draft.fields["customer_name", "ic_or_brn", "new_brn", "old_brn"]` | Ledger, Comparison, Workspace | Editing propagates across Tenure, CustomerAccount, Linked Drafts (via `sync_tenure_identity_transaction`), and Comparison. Forward-only BRN preserves `new_brn` primary. |
| **Plate No. (`vehicle_no`) & Chassis / Engine No.** | `tracked_vehicles.*`, `vehicle_plate_history`, `insurance_tenures.vehicle_no`, `draft.fields["vehicle_no", "chassis_no", "engine_no"]` | Ledger (`Amend Plate` / `Edit Deal`), Comparison (`EditCustomerVehicleModal`), Workspace | Chassis-anchored `amend_vehicle_plate_by_chassis` (`interchange` vs `correction`), supports `N/A` & special plates (`MALAYSIA2026`), never overwrites historical `Close - Win` plates backwards. |
| **Brand / Model / Year / Engine CC (`kW`, `W`, `CC`, `KG`, `TON`)** | `tracked_vehicles.*`, `draft.fields["car_brand", "car_model", "vehicle_year", "engine_cc"]` | Ledger, Comparison, Workspace | Manual edits propagate to `TrackedVehicle`, sibling open drafts/tenures, and JPJ Road Tax calculator; unit tokens (`CC`, `kW`, `W`, `KG`, `TON`) preserved cleanly. |
| **Vehicle Category & Ownership (`Private`/`Company`)** | `tracked_vehicles.vehicle_type`, `tracked_vehicles.ownership_type`, `draft.fields["vehicle_type", "ownership_type", "client_type"]` | Ledger, Comparison, Workspace | Step 1 Category (`Car`/`NonSaloon`/`Motorcycle`/`Lorry`/`EV*`) -> Step 2 Ownership (`Private`/`Company`). Lorry auto-defaults `Company` (user can switch to `Private`). |
| **Policy Period (`Start`/`End`) & Coverage Type & Ref / Policy No.** | `insurance_tenures.coverage_*`, `coverage_type`, `policy_number`, `sessions.coverage_*`, `draft.fields` | Ledger, Comparison, Cover Note Modal, Workspace | Updates Tenure, Session, Draft `cover_period` & `quotation_reference`/`policy_number`, and keeps next-year unissued child tenure dates aligned. |
| **Stage / Hit / Miss / Revert / Subagent / Notes / Remarks** | `insurance_tenures.stage`, `status`, `subagent_id`, `comment`, `comparison_remarks`, `draft.fields` | Ledger, Comparison, Subagents | Commits with `db.commit()` and broadcasts to `ledger` + `comparison`. |
| **NCD % (`0–100%`, custom decimals)** | `insurance_tenures.ncd_percentage`, `ncd_source`, `draft.fields["ncd_percent"]`, `tenure_comparison_entries.ncd_percent` | Ledger, Comparison (NCD Modal), Cover Note Modal, Workspace | Strictly per-tenure isolated (`ncd_source = "manual"`), supports `0` to `100` including decimals (`25.5`, `38.33`), syncs Bidirectionally. |
| **Sum Insured (`RM 0` to any amount — incl. Motorcycle `< 10,000`)** | `tenure_comparison_entries.sum_insured`, `draft.fields["sum_insured", "coverage_amount"]` | Comparison Inline/Modal, Cover Note Modal, Workspace, `policy_timeline` | Manual value ALWAYS wins on Car, Motorcycle, Lorry, EV, and Cover Notes — NEVER blocked by `< 10000`, PDF text scans, TPO rule, or stale `market_value`! |
| **Valuation Type (`Agreed Value` / `Market Value` / `N/A`)** | `tenure_comparison_entries.valuation_type`, `agreed_value`, `draft.fields["valuation_type", "agreed_value"]` | Comparison Inline/Modal, Cover Note Modal, Workspace, Historical Tiles | Explicit choice overrides extracted `"Yes"`/`"Agreed"` text and syncs cleanly without erasing `sum_insured`. |
| **Motor Premium / Gross Premium (`RM 0+`)** | `tenure_comparison_entries.motor_premium`, `rate_percentage`, `insurance_tenures.won_premium`, `draft.fields["premium", "motor_premium"]` | Comparison Inline/Modal, Cover Note Modal, Workspace, Ledger `won_premium` | Manual value wins (even `0.00` when cleared), recalculates `rate_percentage`, `net_motor_premium`, `total_payable`, and `won_premium`. |
| **Road Tax / Runner Fee & Include Toggles** | `insurance_tenures.road_tax`, `runner_fee`, `include_*`, `tenure_comparison_entries.*`, `draft.fields` & `display_options` | Ledger, Comparison, Cover Note Modal, Workspace | Syncs explicit `0.00`, `clear`, and include checkboxes across all linked entries and Quotations; respects JPJ override vs manual lock. |
| **Discounts (`%` Motor Discount & Flat `RM` Discount)** | `insurance_tenures.motor_discount_pct`, `quotation_discount`, `tenure_comparison_entries.discount`, `draft.fields` | Ledger, Comparison, Workspace | Single-discount rule on Motor Premium ONLY (never double-subtracted, never discounted off Road Tax/Runner Fee). |
| **Round Off (`5-Sen Ceiling`)** | `draft.display_options["round_total"]`, `tenure_comparison_entries` response `bnm_5cent_*` | Quotation Review, Quotation Preview, Design 2 Canvas/PDF, Comparison `5 Cents` | Rounds **UP** to next RM `0.05` (`0.14->0.15`, `0.17->0.20`, `45.97->46.00`) across preview, saved snapshot, and Chromium PDF 1:1. |
| **Policy Excess (`RM 0+`, incl. `RM 400`!)** | `tenure_comparison_entries.excess`, `draft.fields["excess_amount", "excess", "policy_excess"]` | Comparison Inline/Modal, Cover Note Modal, Workspace | Manual edits beat raw PDF OCR scan AND beat the `RM 400 -> 0` statutory filter. |
| **Windscreen Sum Insured** | `tenure_comparison_entries.windscreen_sum_insured`, `draft.fields["windscreen_sum_insured"]`, `draft_benefit_selections` | Comparison Inline/Modal, Cover Note Modal, Workspace | Manual values & `"Not Included"` / `0` sync cleanly; Box 2 Windscreen selection syncs two-way via `quote_sync_engine.py`. |
| **Towing Limit & Waiver of Betterment** | `tenure_comparison_entries.towing_limit`, `waiver_betterment`, `betterment_display`, `draft.fields`, `draft_benefit_selections` | Comparison Inline/Modal, Cover Note Modal, Workspace | Default for Motorcycle/Lorry is `"Not Included"` / `"Not Applicable"` (`Yes`/`No`/`Not Applicable`, zero `%`); manual edits in Cover Note / Comparison / Workspace stay preserved. |
| **Perils Checklist & Dynamic Add-Ons & Box 1/Box 2 Custom Benefits** | `tenure_comparison_entries.special_perils`, `llp`, `llop`, `extra_addons`, `draft_benefit_selections`, `draft.fields["included_perils"]` | Comparison Inline/Modal, Cover Note Modal, Workspace Box 1/Box 2 | Two-way sync via `workspace_sync.py` & `quote_sync_engine.py`, clearing stale `included_perils` manual override whenever Box 2 changes. |

---

## Section 5 — Workstream 3 (Stage 3 / P0 Financial Accuracy): 5-Sen Ceiling Round Off Across Quotation Workspace & Comparison

### 5.1 Authoritative Backend Formula (`backend/app/domain/motor/currency_rounding.py`)
Create `apply_5sen_ceiling_rounding(amount: NumericType | None) -> Decimal` and update `apply_bnm_cash_rounding(amount: NumericType | None) -> Decimal` to use it (preserving public function names so no callers break, while updating docstrings cleanly):
```python
def apply_5sen_ceiling_rounding(amount: NumericType | None) -> Decimal:
    """Round monetary amount strictly UP (ceiling) to the nearest 5 sen (RM 0.05).

    Examples:
        0.00 -> 0.00
        0.14 -> 0.15
        0.15 -> 0.15
        0.17 -> 0.20
        45.97 -> 46.00
    """
    dec = _to_decimal(amount)
    total_cents = int((dec * 100).to_integral_value(rounding=ROUND_HALF_UP))
    if total_cents == 0:
        return Decimal("0.00")
    if total_cents < 0:
        abs_cents = abs(total_cents)
        rem = abs_cents % 5
        rounded_abs = abs_cents if rem == 0 else abs_cents + (5 - rem)
        return (Decimal(-rounded_abs) / Decimal(100)).quantize(_CENT_QUANTUM)
    rem = total_cents % 5
    rounded_cents = total_cents if rem == 0 else total_cents + (5 - rem)
    return (Decimal(rounded_cents) / Decimal(100)).quantize(_CENT_QUANTUM)
```

### 5.2 Backend Rendering & Workspace Snapshot Parity
1. **`backend/app/rendering/render_context.py` (`adjusted_total_text`, L245–370):**
   - Replace BOTH `Decimal(int(base_prem.quantize(Decimal("1"), rounding="ROUND_HALF_UP")))` (`L274–275`) and `Decimal(int(total.quantize(Decimal("1"), rounding="ROUND_HALF_UP")))` (`L362–363`) with `apply_5sen_ceiling_rounding(...)`.
   - Ensure `adjusted_total_text` formats cleanly with 2 decimal places (`f"{total:,.2f}"`) whenever `round_total=True`.
   - Check discount flow (`L342–350`): when `round_total=True`, apply `apply_5sen_ceiling_rounding` on `net_motor_premium` so the displayed Insurance Premium line and TOTAL PAYABLE line on the quotation match down to the sen!
2. **`backend/app/rendering/template_renderer.py` (L421–435):**
   - Replace `q2(clean_num.to_integral_value(rounding=ROUND_HALF_UP))` and `_round_prem_str`'s `to_integral_value` with `apply_5sen_ceiling_rounding(...)`.
3. **`backend/app/rendering/template_renderer_design2.py` (L233–265 & L658–660):**
   - Currently Design 2 ignores `display_options.round_total`!
   - Read `disp_opts = render_context.get("display_options") or (render_context.get("draft") or {}).get("display_options") or {}` and `round_tot = bool(disp_opts.get("round_total", False))`.
   - When `round_tot` is True: apply `apply_5sen_ceiling_rounding` to `displayed_premium` AND recompute `total_payable` (`apply_5sen_ceiling_rounding(net_motor + eff_rt + eff_rf)` or `apply_5sen_ceiling_rounding(total_payable)` if overridden/fallback), formatting both cleanly with 2 decimal places. Keep A4 container height strictly unchanged (`794x1123px`).
4. **`backend/app/services/workspace_patch_service.py` (`_recompute_total`, around L295–360) & `backend/app/services/workspace_snapshot_service.py` (`L632`):**
   - Check `_recompute_total` in `workspace_patch_service.py`: verify `draft.display_options.get("round_total")` is passed into `adjusted_total_text(..., round_total=bool((draft.display_options or {}).get("round_total", False)))` so saved `fields["total_amount"]` matches the 5-sen ceiling rounded total whenever `round_total` is toggled ON or OFF!

### 5.3 Frontend Quotation Workspace (Review + Preview + Design 2 Canvas) & Comparison UI
1. **Create new helper `quotation-rounding.ts` inside `frontend/src/lib/`:**
   - Export `roundUp5Sen(raw: number | string | null | undefined): number` using pure integer-cent ceiling math (`Math.ceil(cents / 5) * 5 / 100`) + `formatRoundUp5SenMoney(raw)` returning `"X,XXX.XX"` formatted identically to backend `apply_5sen_ceiling_rounding`.
2. **`frontend/src/components/session-workspace/review-components/policy-fields-card.tsx`:**
   - Rename/standardize button text from `"Round Figure"` to **`"Round Off (5 sen)"`** in `TOTAL PAYABLE` AND add the synchronized **`"Round Off (5 sen)"`** toggle pill directly inside the **Premium Summary header bar** (`L1055–1067`, right next to `"Active in Quotation"` so staff can immediately find Round Off without hunting!).
   - Update tooltips to plain English: `"Round up to next 5 sen (e.g. 0.14 -> 0.15, 0.17 -> 0.20, 45.97 -> 46.00). Click Save & Sync to save."`
3. **`frontend/src/components/session-workspace/preview-phase.tsx`:**
   - Add a matching **`Round Off (5 sen)`** toggle button in the Preview Summary panel & top Preview toolbar (wired to `state.roundTotal` & `state.toggleRoundTotal`), showing both `"5-Sen Round Off: ON/OFF"` and reminding `"Click Download / Generate PDF or Save to commit"` (note `handleDownloadPdf` & `renderAuthoritativePreview` already call `await save()` before PDF generation!).
4. **`frontend/src/components/session-workspace/review-components/useReviewWorkspaceState.ts`:**
   - **Keep `scheduleSave` manual** (`() => {}` — NO silent auto-save).
   - **Fix `previewFields` live calculation (`L410–452` & Discount / Road Tax / Runner Fee / Round Off):**
     - Compute staged `effPrem` from `formValues["premium"]`, apply staged percentage/flat discount cleanly (`workspace.discount_summary`), and if `roundTotal` is true apply `roundUp5Sen` to `displayedPremium`.
     - Add staged `roadtax` (when `includeRt`) and `service_fee` (when `includeRf`), and if `!isManualTotal`: compute `effTotal` live (applying `roundUp5Sen` when `roundTotal` is true) instead of letting stale `formValues["total_amount"]` shadow toggled Road Tax, Runner Fee, or Round Off!
     - Also when toggling `roundTotal` ON/OFF (`L218–231`), update `formValues.total_amount` cleanly OR clear manual override if `total_amount` wasn't manually typed as a custom override, so Preview & Review form immediately show the new 5-sen rounded figure while staged!
   - Update toast text to `"5-sen Round Off enabled (staged). Click Save & Sync to apply."`.
5. **`frontend/src/components/template-canvas/design2-canvas.tsx` & `shared.tsx`:**
   - In `shared.tsx` (`L1597–1624`): replace `Math.round` (Whole RM) with `roundUp5Sen`.
   - In `design2-canvas.tsx` (`L382–405`, around `displayedPremium` and `totalPayable`): read `const shouldRound5Sen = displayOptions?.round_total === true;` and apply `roundUp5Sen` to both `displayedPremium` and `totalPayable` identically to `template_renderer_design2.py`.
6. **`frontend/src/components/comparison/comparison-matrix.tsx` (`L2895`):**
   - Update `title` tooltip on `5 Cents (.15)` button to `"Round up to next 5 sen (e.g. 0.14 -> 0.15, 0.17 -> 0.20, 45.97 -> 46.00)"`.

---

## Section 6 — Workstream 4 (Stage 4 / P1 Data Integrity): Forward-Only BRN Extraction & Linking + `Assign Ledger` Alert Cleanup + Historical Owner Guard

### 6.1 Forensic Live-DB Evidence to Keep Clean
| Live Session / Tenure IDs | Exact What Happened in Live Postgres | Exact Code / SQL Fix Needed |
|---|---|---|
| `RAMACON`: `28184a2e` (`200701029249`) vs `55e33562` (`787273M`); sessions `89646828`, `e9f9eea8`, `c02a81fc` | `28184a2e` (`200701029249`) existed since `2026-11-06`. STMB extractor dropped `new_brn` and saved only `787273-M` -> created duplicate `55e33562` on `2026-12-07`. On `c02a81fc` (`20260123_BKJ3772_Covernote_STMB.pdf`), Gate even wrote `verified_new_brn: "200701029249"`, yet draft kept `787273M` and stayed linked to `55e33562`! | Extract both `new_brn` & `old_brn` on STMB/insurer PDFs, ALWAYS prefer `new_brn` as `ic_or_brn`, backfill `draft.fields` from `gate_res.verified_snapshot.verified_new_brn`, prefer `brn_new` row & auto-merge complementary old-BRN peer in `resolve_or_create_customer`, and run Migration 127 to merge `55e33562` -> `28184a2e`. |
| `BKJ3772` (`c02a81fc`) vs `JPR6818` (`00e434b1`, `A L DAKSHNAMOORTHY`); child renewal `878edaa8` | `BKJ3772` PDF was uploaded onto `JPR6818` (`00e434b1`), then reassigned via `Assign Ledger` to `BKJ3772` (`40bd3525`), leaving the old `00e434b1` alert open AND child 2027 renewal `878edaa8` stuck as `"Valued Client"` (`customer_id=None`). | `assign_session_ledger` auto-resolves prior open `upload_gate` findings whose `tenure_id != target_tenure.id`, clears `ledger_plate_mismatch`, and backfills `"Valued Client"` child tenures; Migration 127 SQL repairs `c02a81fc` alert + `878edaa8`. |
| `BNQ1379`: `f91ab8eb` (`2026–2027 Close - Win`, `RAMACON`) vs `ae626e04` (`2027–2028`, `TOP OCEAN MARITIME`) | Ownership changed year-over-year on the same plate (`BNQ1379`). `workspace_value_verifier.py` falsely flagged the 2026 `RAMACON` Cover Note when auditing the 2027 owner. | Only flag `company_name_mismatch` between a session and the exact `tenure_id` it belongs to (never across a sealed `Close - Win` prior year when a newer year changed owner). |
| `KEJAYA TUNNEL` (`297f5e3f`), `MAS8498` (`14b26078`), `CT9` vs `MALAYSIA2026` (`3ad36d64`) | Already fixed in code + Migration 127 SQL on branch `v34.1` (ready to deploy once tested). | Covered by Workstream 3 already on `v34.1` + Migration 127. |

### 6.2 Exact Changes for Workstream 4
1. **`backend/app/extraction/gemini_extractor.py` & `backend/app/extraction/orchestrator.py`:**
   - Clarify Rule #1 (`DUAL SSM BRN EXTRACTION`) for STMB / Takaful Malaysia / Allianz / AmAssurance layouts where Old & New BRN appear together or on adjacent lines in the Insured box: extract **BOTH** `new_brn` (12 digits) and `old_brn` (short ROC/ROB like `787273-M`), and ALWAYS set `ic_or_brn = new_brn` whenever a 12-digit `new_brn` is present on the document.
   - Add deterministic post-check in `orchestrator.py`: when extracted `ic_or_brn` is an Old BRN (`^\d{5,9}-?[A-Z]$`) and `new_brn` is empty, inspect operative text lines near the insured name / old BRN (excluding `_INSURER_OWN_BRNS`, phone numbers, dates, and policy numbers) for a 12-digit Malaysian SSM New BRN (`\b(19|20)\d{10}\b`). If found on the same/adjacent line as the old BRN or insured name, set `new_brn`, promote `ic_or_brn = new_brn`, and retain `old_brn`.
2. **`backend/app/workers/extraction_worker.py` (L1278–1425):**
   - Whenever `gate_res.verified_snapshot` returns a 12-digit `verified_new_brn` OR the linked `cust_account` carries a 12-digit `new_brn` while `draft.fields["ic_or_brn"]` holds an old BRN: promote `draft.fields["ic_or_brn"] = {"value": new_brn_val, "status": "ready", ...}` (preserving `old_brn` in `draft.fields["old_brn"]`, populating `draft.fields["new_brn"]`), call `flag_modified(draft, "fields")`, and update `raw_id = new_brn_val`, `raw_new_brn = new_brn_val`.
3. **`backend/app/services/customer_account_service.py` (L247–386):**
   - In `resolve_or_create_customer`: when matching by ID or company match key (`find_customers_by_match_key`), if multiple non-distinct corporate accounts exist for the same company (for example one `brn_new` row and one `brn_old` row), ALWAYS select the `new_brn` row as keeper first and merge any complementary `old_brn` / `PENDING-` duplicate of the same company (strictly guarded by `not are_distinct_companies(...)` and no conflicting same-format BRN!) cleanly inside a single DB transaction.
4. **`backend/app/api/routers/sessions.py` (`assign_session_ledger`, L1834–1858):**
   - When reassigning `session` onto `target_tenure`:
     1. Auto-resolve open `upload_gate` `company_name_mismatch` and `plate_mismatch` `AIVerificationFinding` rows where `session_id == session.id` and (`tenure_id IS NULL` or `tenure_id != target_tenure.id`), setting `resolution_action = "reassigned_ledger"`, `resolution_note = "Auto-resolved on Assign Ledger."`.
     2. Pop `ledger_plate_mismatch` and stale `ai_verification_status`/`ai_verification_finding_ids` from `draft.display_options` when no open blocking findings remain for `session.id`.
     3. If `target_tenure` has a linked next-year projected child tenure whose `customer_id IS NULL` and (`customer_name` is blank or `"Valued Client"`), backfill `customer_id` and `customer_name` from `target_tenure`.
5. **`backend/app/services/workspace_value_verifier.py` (L270–285, L485–500, L575–595):**
   - Ensure `historical_audit` compares `customer_name` strictly within the same tenure/session identity (`session.tenure_id == tenure.id`) and does NOT flag a sealed `Close - Win` prior policy (`f91ab8eb` RAMACON) simply because a later renewal tenure (`ae626e04` TOP OCEAN MARITIME) on the same vehicle changed owner.
6. **`migrations/127_merge_duplicate_dual_brn_and_audit_cleanup.sql`:**
   - Extend Migration 127 with 2 idempotent blocks:
     - **Block 4:** Auto-resolve open `upload_gate` `company_name_mismatch` / `plate_mismatch` findings where `f.session_id = s.id AND s.tenure_id IS NOT NULL AND f.tenure_id IS NOT NULL AND f.tenure_id <> s.tenure_id`.
     - **Block 5:** Backfill projected next-year child tenures (`t.customer_id IS NULL AND UPPER(COALESCE(t.customer_name, '')) IN ('', 'VALUED CLIENT') AND t.previous_tenure_id IS NOT NULL`) from their parent tenure's real `customer_id` and `customer_name`.

---

## Section 7 — Complete File Manifest & Staged Execution Order

Execute strictly in order **Stage 1 -> Stage 6**. Verify each stage before moving on.

| Stage | Target Files | Purpose |
|---|---|---|
| **Stage 1: Ledger Filter Bar Fix** | `frontend/src/components/tenures/LedgerFiltersBar.tsx` | Close Row 1 `</div>` properly after `TenureBulkActions`, make Row 2 `w-full`, remove stray closing `</div>`. |
| **Stage 2: Universal Sync, Motorcycle & Cover Note Editability** | `backend/app/domain/quote_sync_engine.py`<br>`backend/app/services/marketing_comparison/benefits_extractor.py`<br>`backend/app/services/marketing_comparison/workspace_sync.py`<br>`backend/app/services/marketing_comparison/policy_timeline.py`<br>`backend/app/services/marketing_comparison/covernote_sync.py`<br>`backend/app/services/workspace_patch_service.py`<br>`backend/app/api/routers/sessions.py`<br>`backend/app/api/routers/comparison.py`<br>`frontend/src/components/session-workspace/review-components/useReviewWorkspaceState.ts`<br>`frontend/src/components/session-workspace/review-components/policy-fields-card.tsx` | Unified `is_manual_draft_field`; fix Motorcycle `< 10,000` sum insured & `max()` & stale `market_value`/`agreed_value` aliases; fix `_extract_excess` PDF override & RM 400 filter; full Cover Note Quotation->Comparison sync & manual benefit priority; Ownership dropdown in Workspace; `clear` syncs `0`/`None`; broadcast to `ledger` + `workspace`; bump draft revision on Cover Note modal saves. |
| **Stage 3: 5-Sen Ceiling Round Off + Preview & Design 2 Parity** | `backend/app/domain/motor/currency_rounding.py`<br>`backend/app/rendering/render_context.py`<br>`backend/app/rendering/template_renderer.py`<br>`backend/app/rendering/template_renderer_design2.py`<br>`backend/app/services/workspace_patch_service.py`<br>`quotation-rounding.ts` **(NEW inside `frontend/src/lib/`)**<br>`frontend/src/components/session-workspace/review-components/policy-fields-card.tsx`<br>`frontend/src/components/session-workspace/preview-phase.tsx`<br>`frontend/src/components/session-workspace/review-components/useReviewWorkspaceState.ts`<br>`frontend/src/components/template-canvas/design2-canvas.tsx`<br>`frontend/src/components/template-canvas/shared.tsx`<br>`frontend/src/components/comparison/comparison-matrix.tsx` | Implement pure-`Decimal` 5-sen ceiling rounding (`0.14->0.15`, `0.17->0.20`, `45.97->46.00`); wire `round_total` into Design 2 PDF & Canvas, Template 1, Review `Premium Summary`, Preview panel, live staged `previewFields`, and Comparison `5 Cents` mode. Keep manual `Save & Sync`. |
| **Stage 4: Forward-Only BRN, `Assign Ledger` & Migration 127** | `backend/app/extraction/gemini_extractor.py`<br>`backend/app/extraction/orchestrator.py`<br>`backend/app/workers/extraction_worker.py`<br>`backend/app/services/customer_account_service.py`<br>`backend/app/api/routers/sessions.py`<br>`backend/app/services/workspace_value_verifier.py`<br>`migrations/127_merge_duplicate_dual_brn_and_audit_cleanup.sql` | Always extract & promote `new_brn` over `old_brn`; prefer & merge into `brn_new` row in `resolve_or_create_customer`; auto-close stale `upload_gate` findings & backfill `"Valued Client"` child tenure on `Assign Ledger`; avoid false `company_name_mismatch` across year-over-year owner changes; add SQL cleanup blocks #4 & #5 to Migration 127. |
| **Stage 5: Consolidated Regression Tests** | `tests/domain/test_currency_rounding.py`<br>`tests/unit/test_currency_rounding.py`<br>`tests/test_comparison_api.py`<br>`tests/test_chassis_vehicle_tracking.py`<br>`tests/test_ai_verification_gate.py`<br>`tests/unit/test_milestone1_save_sync_repairs.py`<br>`tests/unit/test_v30_8_realtime_and_box_parity.py` | Update 5-sen ceiling expectations + add regression tests for every fix above (ZERO one-off test files!). |
| **Stage 6: Living Docs & Full Readiness Gate** | `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`<br>`docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md`<br>`docs/core/STATE.md` (<= 80 lines) | Update docs, run `verify-brain.py`, full `pytest -q`, frontend `tsc`/`lint`/`build`, and live/headless browser UI checks. |

---

## Section 8 — Test Matrix, Verification Commands & Known Pitfalls

### 8.1 Mandatory Automated Test Additions (Consolidated Files Only)
1. **`tests/domain/test_currency_rounding.py` & `tests/unit/test_currency_rounding.py`:**
   - Assert `0.00 -> 0.00`, `0.01 -> 0.05`, `0.14 -> 0.15`, `0.15 -> 0.15`, `0.16 -> 0.20`, `0.17 -> 0.20`, `45.97 -> 46.00`, `-0.14 -> -0.15`.
   - Note: Expect existing `0.17 -> 0.15` assertions in both files under the old BNM cash rule — intentionally update those to the owner's new 5-sen ceiling rule (`0.17 -> 0.20`, `0.16 -> 0.20`, `45.97 -> 46.00`).
2. **`tests/test_comparison_api.py` & `tests/unit/test_milestone1_save_sync_repairs.py`:**
   - **Motorcycle Sum Insured Editability:** Create a Motorcycle tenure/session; edit `sum_insured` to `4500.00` (and `1800.00`, and `850.00`) in Quotation Workspace via `PATCH /api/drafts/{id}/workspace`, even when stale `market_value = 12000` or PDF mentions `RM 10,000` PA -> verify Comparison entry AND `build_tenure_policy_card` show exact `4500.00` (`1800.00` / `850.00`). Also verify lowering Car `sum_insured` from `95,000` to `72,000` in Quotation Workspace stays `72,000` in Comparison.
   - **Excess Manual Sovereignty:** Edit Excess to `400.00` or `250.00` or `0.00` in Quotation Workspace -> verify PDF OCR scan and RM 400 statutory zeroing never override manual user values.
   - **Cover Note Quotation Workspace <-> Comparison Sync:** Edit Cover Note `sum_insured`, `motor_premium`, `valuation_type`, `excess`, `windscreen`, `special_perils`, `policy_number`, `ownership_type`, and `towing_limit` in Quotation Workspace (`PATCH /api/drafts/{id}/workspace`) -> assert `GET /api/comparison/{tenure_id}` Cover Note card (`policy_timeline.py`) AND `tenure.won_premium` / `tenure.policy_number` / `tracked_vehicles.ownership_type` reflect EVERY manual edit immediately; and assert editing via `PATCH /api/comparison/{tenure_id}/covernote` bumps `cn_session.draft.revision`.
   - **Design 2 PDF & Snapshot 5-Sen Round Off:** With `round_total=True`, assert `adjusted_total_text`, `_recompute_total`, `template_renderer.py`, AND `template_renderer_design2.py` HTML output all render the exact 5-sen ceiling figures (`0.14 -> 0.15`, `0.17 -> 0.20`, `45.97 -> 46.00`).
3. **`tests/test_ai_verification_gate.py`:**
   - Test STMB Dual-BRN extraction/post-check promoting `new_brn` (`200701029249`) over `old_brn` (`787273-M`) into `ic_or_brn` + `new_brn`, and linking to the `brn_new` `CustomerAccount`.
   - Test `POST /api/sessions/{id}/assign-ledger` closing prior open `upload_gate` findings for an old `tenure_id` and backfilling `"Valued Client"` child tenure.
   - Test `workspace_value_verifier` not flagging a sealed prior-year `Close - Win` RAMACON tenure when the next-year renewal tenure changed owner to `TOP OCEAN MARITIME`.

### 8.2 Full Readiness Verification Gate (Run in PowerShell After All Edits)
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/domain/test_currency_rounding.py tests/unit/test_currency_rounding.py tests/test_comparison_api.py tests/unit/test_milestone1_save_sync_repairs.py tests/test_ai_verification_gate.py tests/test_chassis_vehicle_tracking.py tests/security/test_postgres_schema_contracts.py
.\.venv\Scripts\python.exe -m pytest -q --tb=short
.\.venv\Scripts\python.exe commands\verify-brain.py
Set-Location frontend; npx tsc --noEmit; npm run lint; npm run build
```

### 8.3 Mandatory Manual / Playwright UI Checklist (Before Claiming Complete)
- `/ledger` at `1280px`, `1440px`, `1920px`: Row 1 (`All Renewals`, `Issued Policies`, `Awaiting Cover Note`, `Lost Clients & Win-Backs`) sits cleanly ABOVE Row 2 (`Search`, filters, `Show Superseded`, `Amend Plate`, `Add Vehicle`) with zero text overlap, both idle and while typing in Search.
- `/sessions/[id]/review` + `/preview`:
  - `Round Off (5 sen)` button visible in **Premium Summary** AND on **Preview** screen; toggling it immediately updates live preview (`0.14 -> 0.15`, `0.17 -> 0.20`, `45.97 -> 46.00`) without auto-saving until clicking **Save & Sync** or generating PDF; Design 2 Preview Canvas matches generated PDF 1:1.
  - Editing a **Motorcycle** Sum Insured (e.g. `4,500`) or Cover Note fields (`Sum Insured`, `Premium`, `Excess`, `Ownership`) and clicking **Save & Sync** immediately updates `/comparison` and `/ledger`.

### 8.4 Critical Pitfalls to Watch Out For
1. **Stale `round_total=True` Whole-RM behavior in Design 2 / Template 1:** Grep `to_integral_value` and `Math.round` across both `backend/app/rendering/` and `frontend/src/components/template-canvas/` so NO whole-RM integer rounding hides inside `shared.tsx`, `render_context.py`, or `design2-canvas.tsx`.
2. **Never wipe boolean `agreed_value` (`"Yes"`/`"No"`) or valid `0.00` manual clears:** Keep numeric amounts (`sum_insured`) separate from Valuation Type (`agreed_value`/`market_value`/`not_applicable`), and allow manual `0.00` on `premium`, `roadtax`, `service_fee`, `excess`, `sum_insured`.
3. **Always `flag_modified` after dict/list mutations on SQLAlchemy JSON columns**, and `db.commit()` before returning.
4. **Never mutate the live database during tests:** Always run automated tests against in-memory SQLite or a dedicated isolated local clone (`RL_TEST_POSTGRES_URL`). Migrations `126` and `127` apply to live PostgreSQL only upon explicit deploy approval.
5. **Keep `docs/core/STATE.md` <= 80 lines** or `commands/verify-brain.py` will fail.
