# RiskLocker Non-Motor v36 Master Plan — Lifecycle AMS, UX Overhaul, Re-detect, PDF Zoom & Plain-English Studio

> **Status:** Milestones 1, 2 & 3 Complete Locally (Full `pytest -q`: 1733 passed, 9 skipped · Isolated PG 18 Replay `001`–`008` `PG18_REPLAY_OK` · `tsc`/`lint`/`build` Passed · Chromium Playwright Visual Audit `4/4 passed`, 8 screenshots inspected)
> **Branch:** `v36` (branched from clean `v35` @ `ed49ed7`, pushed to `origin/v36`; uncommitted locally, not merged to `main`)
> **Isolation Boundary:** Strictly isolated inside `rl_nonmotor`, `migrations_non_motor/`, `backend/app/non_motor/`, `frontend/src/app/non-motor/`, and `frontend/src/components/non-motor/`. Zero Motor tables, routes, or extraction logic touched.
> **Hard Constraints:** `0` subagents by default · `< 600` lines per file · **Zero regex** (`import re` / `from re`) in `backend/app/non_motor/{extraction,comparison}/` · `.get_text(` restricted to `{page_telemetry.py, page_grounder.py, pdf_occurrence_finder.py}` · All monetary/tax math in backend `Decimal` (`Numeric(12,2)` / `Numeric(14,2)`) · Zero developer jargon in user-facing UI · Zero unsolicited live Gemini API calls (all extraction/AI coaching uses RiskLocker backend `/settings/ai-engine` keys, never IDE subscriptions).

---

## 1. Product Vision — OVH Cloud VPS Renewal Checker + Automated Commercial AMS

1. **Unmistakable Renewal Checking:** Checking a commercial insurance renewal should feel like verifying an OVH Cloud VPS renewal — last year's policy is the exact specification sheet. Staff should see clear green ticks on every carried-over item, instant red/amber callouts on drops or changes, and one unmistakable top **Green Light Readiness Bar**:
   - While unresolved: **`X of Y Required Checks Green — N Need Attention`** (clicking jumps straight to the first unresolved row).
   - Once every required row is Green ✓ (or explicitly accepted/fixed): **`All Required Checks Green ✓ — Ready to Send to Client`** with 1-click **Approve & Lock**.
2. **Drop 80–200 Mixed PDFs Once, Stay Organized Forever:** Staff drop an entire messy client folder (past policies, active policies, renewal quotes, issued renewals, endorsements, payment receipts, stray Motor PDFs) in one shot. The system deduplicates by SHA-256, sorts each file, files expired/superseded past years into a searchable **Historical Archive** (zero fake Urgent/Overdue alerts), links multi-year client timelines (`2022 → 2026`), and cleanly populates the active Renewal Ledger.
3. **Plain English Everywhere:** Anyone who works at an insurance agency — with zero coding knowledge — should understand every Studio column, dropdown, comparison button, and rule setting on sight.

### What `v35` Already Shipped (Do Not Rebuild)
- Isolated Non-Motor Studio (`/non-motor/studio`, `migrations_non_motor/007_non_motor_studio_templates_and_memory.sql`, 9 separated classes, Template Builder, per-class Perils/Clauses, 8 Insurer Profiles).
- Universal zero-hardcoding `nm_v7_consensus_grounded` pipeline (pure geometry fingerprinter + `layout_signature`, Stage-1 zero-shot Vision classifier + 1-click `Save as Studio Class`, closed-loop 3.5x crop self-correction in `self_corrector.py`, blind dual-reader consensus + crop tie-breaker + strict abstention gate in `consensus_verifier.py`).
- Dynamic blueprint diff + 6-state markers (`✓ ✕ — ⚠ + ⇄`), Fix/Keep/Hide + Lock Final Version, Option A silent auto-learning from Fix/Keep, Option B Studio trimming + plain-English AI Rule Coach (`LearnedRulesPanel.tsx`), and 0ms pre-computed bounding-box PDF jump.

---

## 2. Pre-Design Impact Gate (4-Question Plain-English Check)

### Question 1 — Real-World Insurance Business Process Check
- In a Malaysian commercial insurance agency, one client (company or individual) typically holds **multiple policies across different classes** (Fire, Burglary, CAR, EAR, Workmen's Comp, Public Liability, etc.) renewing year after year (`2022 → 2026`).
- During renewal season or onboarding a new client, staff frequently receive a ZIP/folder of **80–200 unsorted PDFs**. Putting expired 2022–2024 policies directly into an active Renewal Ledger buries real upcoming renewals under false "Overdue" noise. They belong in a searchable **Historical Archive** attached to that client's multi-year timeline.

### Question 2 — System Fit & Domain Health Check
- All requested upgrades live naturally inside the isolated `rl_nonmotor` database and Non-Motor routes/components — **zero** risk of polluting Motor road tax, NCD, betterment, or Design 2 templates.
- `frontend/src/app/non-motor/intake/page.tsx` already exists as an unused legacy redirect to `/non-motor`, so repurposing it as the **Bulk Smart Upload Dropzone** keeps URLs clean.
- `nm_sessions.status` already permits `'archived'`, and `nm_sessions.previous_session_id` already exists. Adding `nm_clients`, `nm_policy_programs`, `nm_intake_batches`, and `nm_intake_items` in **`migrations_non_motor/008_non_motor_ams_lifecycle_and_intake.sql`** extends the existing schema cleanly while keeping `uq_nm_sessions_existing_policy_cycle` intact for multi-year cycles sharing one master policy number.
- `nm_template_rows` currently restricts `value_type` to `('text','money','date_period','percentage','list')` and `compare_mode` to `('semantic','money_delta','period_continuity','address','party','expected_diff','exact')`. Migration `008` also extends both CHECK constraints (`+ 'address', 'clauses_perils'` on `value_type`; `+ 'info_only'` on `compare_mode`) so every Plain-English Studio dropdown option is genuinely backed by the database and diff engine (zero fake labels).

### Question 3 — Domino Impact Check (`docs/testing/`)
| Domino Area | Concrete Impact Verified in Repo | Safeguard Required in `v36` |
| :--- | :--- | :--- |
| **1. Workspace Zoom, PDF Viewer & Lock** | `ViewSideBySide.tsx` sets `minWidth = 780px` in Full Values mode (clips at 100% browser zoom beside sidebar + Dual PDF); `SlotMatrixHeader.tsx` hides `"Re-Read"` text in compact mode (`!compact`); `PdfSlotPane.tsx` caps zoom at `70%–200%` with no `Ctrl+Scroll` handler; `sessions_router.py` `non_motor_extract_document` does **not** block Re-detect on locked deals (`final_locked_at`). | Responsive column min-widths & adaptive Dual/Single PDF auto-switch; visible **Re-detect** + **Deep Re-detect All Pages** + top-level **Re-detect All**; `409` lock guard on Re-detect endpoints. |
| **2. Template Builder & Diff Engine** | `blueprint_diff_engine.py` lines 289–291 skip sections of kind `itemized_table`, `perils_clauses`, `excesses`, `endorsements`. Custom rows in those sections never appear or count toward Green Light. | Render custom scalar rows under those sections cleanly (or surface them in an attached sub-group) and compute `green_light_summary` solely in backend Python so Workspace, Quick Settings drawer, and Ledger agree 100%. |
| **3. Extraction & Blind Consensus** | `consensus_verifier.py` & `self_corrector.py` pass `exclude_slot_ids` and exit silently on single-key AI fleets; `document_classifier.py` silently defaults `gatekeeper_flag = "ok"` when Vision blips; `document_fingerprinter.py` only pins top-4 middle high-density pages; `extraction_orchestrator.py` spawns raw unbounded `threading.Thread`s (unsafe for 80–200 PDFs). | Explicit verification telemetry warnings when blind read / self-correction / classifier cannot run; smarter multi-class & endorsement page pinning; bounded DB-backed background intake queue for Milestone 3. |
| **4. Renewal Ledger & Alerts** | `session_crud_service.py` (`_apply_urgency_filter`, `list_sessions`, `list_sessions_ledger`) treats every session with `workflow_stage != 'not_renewing'` as active, so archived past policies would trigger false `urgent_30` / `urgent_60` / `expired` alerts. | Filter `is_historical_archive IS FALSE AND status != 'archived'` out of all active urgency buckets & counts; keep archived policies searchable via `Archive` tab, `/non-motor/clients`, and Non-Motor Copilot. |
| **5. DB Constraints, RLS & SQLite Tests** | Migration `007` enforces RLS + role-safe `anon`/`authenticated` `REVOKE`s. Tests run hermetically against SQLite via `@compiles(UUID/JSONB, "sqlite")`. | Write `008` with identical RLS + role-safe `REVOKE` blocks, `Numeric(12,2)`/`Numeric(14,2)` precision (zero floats), partial unique indexes, and matching SQLite-compatible ORM definitions in `models.py` / `studio_models.py`. |
| **6. Living Docs** | Every completed milestone changes screens, buttons, extraction/diff rules, and DB tables. | Sync `docs/core/STATE.md`, `docs/non-motor/00-NON-MOTOR-ARCHITECTURE-AND-ISOLATION.md`, `docs/testing/{00,01,03,04}-*.md`, and `docs/generated/CODEBASE-MAP.md`. |

### Question 4 — Architectural Options (Owner Decision)
- **Option A (Recommended — Atomic `v36` in 3 Verified Milestones):** Execute Milestone 1 (WS1 + WS2 + minimal `008` enum extension if included, or keep `008` unified and applied cleanly before testing), Milestone 2 (WS3 Detection Hardening after owner shares real misses), and Milestone 3 (WS4 Bulk Intake + Historical Archive + Client Portfolio `/non-motor/clients`), pausing for owner verification after each milestone.
- **Option B (Two-Release Split — `v36` UX/Studio, `v36.1` AMS Bulk Intake):** Ship Milestone 1 + Milestone 2 first to put the cleaner workspace & Green Light bar in staff hands faster, then ship Migration `008` AMS hierarchy + Bulk Intake on `v36.1`. *(Only `address`/`clauses_perils`/`info_only` enum additions would go into a tiny `008_template_row_modes.sql` first.)*
- **Intake Processing Choice inside Milestone 3 (Recommended):** **DB-backed paced worker queue** (`nm_intake_items` processed by a bounded concurrency worker, e.g. 2–3 PDFs at a time, resumable across server restarts, with optional **Archive Fast Mode** for historical expired PDFs) — never raw fire-and-forget threads.

---

## 3. Out of Scope — Deferred to `v37+` (Do Not Build in `v36`)
- Team task assignment workflows & per-staff/per-client visibility rules ("who can see what").
- Multi-insurer competing quotations inside a single renewal cycle (comparing Insurer A vs Insurer B vs Insurer C quotes side-by-side).
- Mid-term endorsements lifecycle management (standalone endorsement issuance & pro-rata tracking).
- 60-day Premium Warranty alerts & payment follow-up timers.
- Phase 6 Typed-PDF Smart Editor (explicitly gated until 100% extraction/comparison accuracy is confirmed by owner).

---

## 4. Milestone 1 — Workstream 1 (Workspace UX, Re-detect, PDF Zoom & Quick Settings) + Workstream 2 (Plain-English Studio & Settings)

### Workstream 1A — 100% Browser Zoom Fit Audit & Fixes
*Goal: Zero horizontal clipping, hidden buttons, or squeezed text at **100% browser zoom** on `1280×720`, `1366×768`, and `1440×900` screens.*

| File | Exact Changes |
| :--- | :--- |
| `frontend/src/components/non-motor/workspace/useNonMotorWorkspaceLayout.ts` | Lower default Dual PDF auto-activation threshold so laptops `< 1440px` don't squeeze 3+ panes horizontally; change `minSize` balance in `dockPanes` (`workspace: 46%`, `pdf: 54%` in Single/Dual smart mode); stop persisting cramped narrow splits when container shrinks. |
| `frontend/src/components/non-motor/NonMotorWorkspace.tsx` | Adjust `<Panel minSize=...>` ratios (`workspace` min `38%` when PDF open, `pdf` min `26%`), ensure `<section>` uses responsive height (`lg:h-[calc(100vh-72px)]`) with clean vertical/horizontal overflow containment, and mount the **Green Light Readiness Bar** + **Quick Settings Slide-Over Drawer**. |
| `frontend/src/components/non-motor/views/ViewSideBySide.tsx` | Shrink overly wide `Full Values` column minimums (`155px` label + `minmax(155px, 1fr)` per slot instead of `195px` flat — cuts minimum 4-col width from `780px` down to `~620px`) and `Quick Check` (`155px` label + `minmax(170px, 1.2fr)` Master + `minmax(118px, 136px)` target cols so **visible `"Re-detect"` text fits cleanly** without clipping!). Keep sticky table horizontal scrollbar clear inside the card. |
| `frontend/src/components/non-motor/workspace/NonMotorToolbar.tsx` | Simplify crowded 2-row toolbar into plain-English groups that wrap cleanly at 100% zoom (`1280px`) without overflowing right edges or colliding with sidebar. |

### Workstream 1B — Unmistakable Re-detect Buttons (Per-Slot + Deep All Pages + Top-Level Re-detect All)
*Goal: Never hide "Re-detect" behind an unlabeled 11px icon again. Clearly separate **Re-detect** (re-reads the PDFs from scratch) from **Refresh Comparison** (re-checks already-read values against each other).*

| File | Exact Changes |
| :--- | :--- |
| `frontend/src/components/non-motor/matrix/SlotMatrixHeader.tsx` | **Remove** `{!compact && ...}` hiding text on the Re-Read button! Show visible **`Re-detect`** label + spinner in **both** `Quick Check` and `Full Values` modes. Add compact caret menu on every uploaded PDF slot with two clear choices: **(1) Re-detect** (normal fast scan) and **(2) Deep Re-detect All Pages** (`skip_triage=true`, reads every single page including skipped pages). Rename icon tooltips cleanly (`Replace PDF`, `View PDF`, `Download Highlighted PDF`, `Remove PDF`). Keep compact mode tidy using a 2-line action row if needed so zero text overlaps at 100% zoom. |
| `frontend/src/components/non-motor/workspace/NonMotorToolbar.tsx` | Add unmistakable top-level **`Re-detect All`** button (with dropdown for **`Deep Re-detect All Pages`**) whenever `uploaded_count >= 1`, separate from **`Refresh Comparison`** (renamed from `Refresh AI` / `Run AI Review`). Disabled with tooltip when locked (`final_locked_at`) or while any slot is actively reading. |
| `frontend/src/components/non-motor/workspace/useNonMotorWorkspaceMutations.ts` | Add `handleTriggerExtractAll(options?: { skipTriage?: boolean })` calling new backend `POST /non-motor/sessions/{id}/extract-all` (or sequential-safe per-slot trigger if preferred — backend single endpoint is cleaner & atomic), showing visible progress toast and error feedback on failure. |
| `backend/app/non_motor/routers/sessions_router.py` | Guard `POST /sessions/{id}/documents/{slot}/extract` with `_assert_unlocked(sess)` (`409` if locked — prevents silent changes behind a locked final policy). Add `POST /sessions/{id}/extract-all?skip_triage=false` (enforces `require_nonmotor_operator` + unlocked guard, starts re-detect for all uploaded active slots, commits state, returns updated session detail). |
| `backend/app/non_motor/sessions/extraction_orchestrator.py` | Add `start_all_slots_extraction(...)` helper (reuses existing `_mark_doc_extracting` + single-doc launcher; respects bounded executor/lock in WS4). |

### Workstream 1C — Plain-English Toolbar & Top "Green Light" Readiness Bar
| File | Exact Changes |
| :--- | :--- |
| `backend/app/non_motor/comparison/blueprint_diff_engine.py` | Compute and return backend SSOT `green_light_summary`: `{ required_total, required_green, attention_count, mismatch_count, missing_count, review_count, attention_keys: [...], ready_to_send: bool, awaiting_renewal_doc: bool }`. Rule: a required (`is_must_check`) non-hidden, non-`info_only`, non-`expected_diff` row counts as Green when every active renewal slot is `"match"` (or explicitly accepted via `Keep` / `Fix`). Never count `both empty`, `unverified`, or `disputed_abstain` as Green! |
| `backend/app/non_motor/comparison/baseline_diff_engine.py` & `backend/app/non_motor/sessions/serializers.py` | Pass `green_light_summary` straight through inside `comparison_summary` (and fallback computation when no custom class blueprint is attached yet). |
| *(planned new)* frontend/src/components/non-motor/workspace/GreenLightReadinessBar.tsx (~120L) | Mount immediately below `NonMotorToolbar` (and above the matrix). Three crystal-clear plain-English states: (1) **Awaiting Document** (gray/neutral): *"Upload a Renewal Quote or Renewal Policy PDF to run the check"*; (2) **Needs Attention** (amber/red left accent): **`X of Y Required Checks Green — N Need Attention`** with clickable **`Jump to Next Issue`** button (scrolls to & focuses first unresolved row in `MatrixBlueprintSections`); (3) **All Green ✓** (crisp emerald): **`All Required Checks Green ✓ — Ready to Send to Client`** with 1-click **`Approve & Lock`** button (locks final version + triggers stage verification confirmation when applicable). |
| `frontend/src/components/non-motor/workspace/NonMotorToolbar.tsx` | Replace cryptic/jargon labels: `Issues First` → **`Problems First`**, `Issues Only` → **`Problems Only`**, `Standard` → **`All Fields`**, `Quick Check` → **`Checkmarks`**, `Full Values` → **`Side-by-Side Text`**, `Lock Final` → **`Lock as Final`**, `Refresh AI` / `Run AI Review` → **`Refresh Comparison`** / **`Run Comparison`**. Replace raw `01`/`02`/`03` tiny step toggles with clear **`Columns: Existing · Quote · Renewal`**. Add **`Customize Checks`** button opening the Quick Settings Slide-Over Drawer. |
| `frontend/src/components/non-motor/workspace/ClassBlueprintPicker.tsx` | Rename `"Insurance Class Blueprint(s)"` → **`Insurance Type(s)`** and `"Auto-detect Class"` → **`Auto-Detect Type`**. |
| `frontend/src/components/non-motor/matrix/MatrixBlueprintSections.tsx` | Keep 6-state legend in everyday English (`✓ Same`, `✕ Different`, `— Missing`, `⚠ Double-Check`, `+ Added`, `⇄ Changes Each Year`). Support `scrollTargetKey` prop so clicking **`Jump to Next Issue`** in the Green Light bar smoothly scrolls to and briefly highlights the target row. |

### Workstream 1D — Ctrl + Scroll (and Trackpad Pinch) Zoom Inside the PDF Viewer
| File | Exact Changes |
| :--- | :--- |
| `frontend/src/components/non-motor/pdf-viewer/PdfPageStage.tsx` | Add `onWheelZoom?: (deltaPct: number) => void` prop. Attach a native `wheel` listener on `scrollContainerRef.current` with **`{ passive: false }`**: whenever `e.ctrlKey || e.metaKey`, call `e.preventDefault(); e.stopPropagation();` so the **PDF zooms smoothly (`50%`–`300%`) instead of zooming the entire browser tab**, preserving scroll focal position as smoothly as possible across canvas resizes. Normal scrolling (without `Ctrl`/`Cmd`) stays untouched for continuous vertical paging. |
| `frontend/src/components/non-motor/pdf-viewer/PdfSlotPane.tsx` | Expand zoom bounds from `70%–200%` to **`50%–300%`**. Add `handleWheelZoom` switching `fitWidth = false` and stepping smoothly by wheel/pinch magnitude (clamped `50..300`, rounded sensibly, debouncing tiny micro-steps so canvas renders stay crisp and fast). Update zoom readout button tooltip: **`Fit Width (or hold Ctrl + Scroll to zoom)`**. |

### Workstream 1E — In-Workspace Quick Settings Slide-Over Drawer
*Goal: Staff/Admins tweak checklist rows, required flags, custom rows, and Notes for AI right inside the policy comparison without losing their place.*

| File | Exact Changes |
| :--- | :--- |
| *(planned new)* frontend/src/components/non-motor/workspace/QuickSettingsDrawer.tsx (~240L) | Accessible slide-over drawer triggered by **`Customize Checks`** in `NonMotorToolbar` (reuses `Dialog`/overlay pattern, Esc closes, zero `window.alert`/`confirm`). Shows rows grouped by section for the current policy's active insurance type(s): (a) **Show/Hide toggle** (persisted via `row_overrides[key].hidden` for this policy, or Admin toggle *"Update for all future [Class] policies"*), (b) **`Required for Green Light`** toggle (calls `PATCH /non-motor/studio/rows/{rowId}` — Admin only; staff see read-only lock note or per-deal override), (c) **`Note for AI`** inline edit (saves immediately to Studio row hint or deal note), (d) **`+ Add Custom Field`** quick form (Field Name, Kind of Info, How to Check, Required for Green Light, Note for AI — calls `POST /non-motor/studio/sections/{sectionId}/rows`). Shows clear loading spinners and error toasts; immediately refreshes session detail & Green Light counts on save! |
| `backend/app/non_motor/sessions/session_crud_service.py` | Ensure `get_session_detail` includes `blueprint_sections_meta` (`section_id`, `row_id`, `ai_extraction_hint`, `is_active`, `is_must_check`, `value_type`, `compare_mode`, `hide_when_empty`) so `QuickSettingsDrawer` can edit live rows without an extra waterfall request. |
| `frontend/src/components/non-motor/types-blueprint.ts` | Add TypeScript interfaces for `green_light_summary` and row metadata (`row_id`, `section_id`, `ai_extraction_hint`). |

---

### Workstream 2 — Plain-English Studio & Settings (Zero Developer Jargon)

#### Exact Label & Dropdown Mapping Table
| Old Technical Label | New Plain-English Label | 1-Line Helper Text | Underlying Backend Value |
| :--- | :--- | :--- | :--- |
| `Row Label` | **Field Name** | *What you want to see on the comparison table (e.g. Retroactive Date).* | `label` |
| `Type` | **Kind of Info** | *Helps the AI format and check this item properly.* | `value_type` |
| `text` | **Text** | *Words, names, reference codes, or short notes.* | `"text"` |
| `money` | **Money (RM)** | *Ringgit amounts compared down to the sen.* | `"money"` |
| `date_period` | **Date** | *Policy start/end dates or issue dates.* | `"date_period"` |
| `percentage` | **Percentage (%)** | *Rates, taxes, or deductible percentages.* | `"percentage"` |
| *(new)* | **Address** | *Street address or property location (ignores minor spacing/comma differences).* | `"address"` *(new in `008`)* |
| `list` | **List / Table** | *Multiple locations, insured items, or schedules.* | `"list"` |
| *(new)* | **Clauses & Perils** | *Policy perils, extensions, warranties, or endorsements.* | `"clauses_perils"` *(new in `008`)* |
| `Compare` | **How to Check** | *Choose how strictly to compare last year vs renewal.* | `compare_mode` |
| `Semantic` | **Same meaning** | *Marks Green if both mean the same thing even with slightly different wording.* | `"semantic"` |
| `Exact` / `verbatim` | **Exact wording** | *Every letter, number, and symbol must match identically.* | `"exact"` |
| `Money ±RM` | **Compare RM amount** | *Checks Ringgit value and shows the +/- RM difference.* | `"money_delta"` |
| `Period (+1d)` | **Dates continue smoothly** | *Checks renewal starts the day after last year ends (no gap or overlap).* | `"period_continuity"` |
| `Address` | **Compare address** | *Checks location while ignoring minor formatting like "No." vs "Lot".* | `"address"` |
| `Party/Name` | **Compare company/name** | *Checks insured or bank name while ignoring "Sdn. Bhd." punctuation.* | `"party"` |
| `Expected Diff` | **Always different (e.g. Quote No.)** | *Shown for reference only because it naturally changes every year.* | `"expected_diff"` |
| *(new)* | **Info only (don't flag)** | *Displays the value on screen without turning the row red or amber.* | `"info_only"` *(new in `008`)* |
| `Must` | **Required for Green Light** | *Must pass (or be accepted) before the policy gets a Green Light.* | `is_must_check` |
| `Hide Empty` | **Hide When Blank** | *Automatically tucks this row away if nothing is printed in the PDF.* | `hide_when_empty` |
| `AI Reading Hint` | **Note for AI** | *Tell the AI where to look on the PDF or what to ignore.* | `ai_extraction_hint` |
| `Order / Del` | **Move / Remove** | *Reorder up/down or remove this row.* | `display_order` / delete |

#### Workstream 2 Files to Update
- *(planned new)* frontend/src/components/non-motor/studio/studio-labels.ts (~95L): Single source of truth for Plain-English **Kind of Info**, **How to Check**, **Section Kind**, **Rule Type**, and 1-line tooltips shared by both `/non-motor/studio` and the In-Workspace `QuickSettingsDrawer`.
- `frontend/src/components/non-motor/studio/TemplateSectionCard.tsx`: Apply full plain-English headers, dropdowns, 1-line helper hints, and remove raw `field_key` code line from normal view (move into subtle tooltip only).
- `frontend/src/components/non-motor/studio/TemplateBuilderPane.tsx`: Rename `"Scalar Fields"` → **`Simple Details`**, `"Itemized Schedule Table"` → **`List / Table`**, `"Perils & Clauses"` → **`Clauses & Perils`**, `"Financial Breakdown"` → **`Price & Tax Breakdown`**, remove raw `cls.slug` chip from visible header.
- `frontend/src/components/non-motor/studio/ClassListSidebar.tsx` & `TemplatePreviewTable.tsx`: Clean plain-English labels (`"Must-Check"` → `"Required for Green Light"`, `"9r"` → `"9 fields"`).
- `frontend/src/components/non-motor/studio/PerClassClausesTab.tsx`: Replace `"Insurer slug (optional)"` → **`Insurer Name (optional)`**, `"Aliases (comma sep)"` → **`Other spellings (comma-separated)`**, `"Match base family suffix variants (e.g. FP006 ↔ FP006B)"` → **`Match similar code endings (e.g. FP006 = FP006B)`**, `"Family"` → **`Match Endings`**.
- `frontend/src/components/non-motor/studio/InsurerProfilesTab.tsx`: Remove raw `p.slug` chip, replace `"PDF generators (e.g. PDFium, PyPDF2, OpenText Exstream)"` → **`Document source style (optional — helps spot layout automatically)`**, `"Aliases"` → **`Other names for this insurer`**.
- `frontend/src/components/non-motor/studio/LearnedRulesPanel.tsx`: Map internal `pattern_type` codes (`layout_map` → `Page Layout Rule`, `field_hint` → `Reading Tip`, `clause_alias` → `Same Meaning Word`, `correction_example` → `Saved Correction`).
- `frontend/src/components/non-motor/studio/NonMotorStudioShell.tsx`: Rewrite intro subtitle and tab labels in everyday English (zero `"patterns"`, `"blueprint"`, `"canonical"`, `"semantic"`, `"NLI"`, `"verbatim"`, `"layout_signature"`).
- `frontend/src/components/non-motor/matrix/RowOverridePopover.tsx`: Ensure plain-English labels (`"Fix / Keep"` → **`Edit / Accept`**, `"Reviewer Note / AI Hint"` → **`Note / Reminder for AI`**).
- `frontend/src/app/non-motor/settings/page.tsx` & `RenewalThresholdsTab.tsx` & `NonMotorBrainTab.tsx`: Remove developer jargon (`"RPD left"` → **`Daily AI reads left`**, `"Dedicated AI Key"` → **`Dedicated Non-Motor AI Key`**, plain-English descriptions for alert windows and AI instructions).
- `backend/app/non_motor/studio_models.py`, `backend/app/non_motor/comparison/blueprint_diff_engine.py`, `frontend/src/components/non-motor/studio/types.ts`: Support `value_type` values `"address"` and `"clauses_perils"` and `compare_mode` value `"info_only"` (`return "info", "Shown for reference only", delta_txt` — never flagged red/amber, excluded from Green Light denominator). Also support `compare_mode="address"` / `"party"` cleanly inside `_evaluate_cell_state`.

---

## 5. Milestone 2 — Workstream 3 (Detection Hardening — Universal, Zero-Hardcoding, Zero-Regex)

### Concrete Weak Points Already Found in Read-Only Code Audit
*(Will be combined with the exact PDF detection misses reported by the owner before implementation!)*

| # | File | Root Cause Found | Planned Universal Fix (Zero Hardcoding / Zero Regex) |
| :--- | :--- | :--- | :--- |
| **1** | `backend/app/non_motor/comparison/blueprint_diff_engine.py` (L289–291) | Silently skips sections with `section_kind` in `("itemized_table", "perils_clauses", "excesses", "endorsements")`, dropping any custom rows added under those sections. | Process scalar rows in every section kind (separating dedicated list renderers from scalar rows so custom rows always appear and count properly in Green Light). |
| **2** | `backend/app/non_motor/extraction/consensus_verifier.py` (L265–272) & `self_corrector.py` (L264–273) | Passes `exclude_slot_ids` and catches `Exception` silently — on 1-key or busy AI fleets, blind consensus or self-correction can quietly skip without warning staff. | Track honest `blind_read_status` (`verified` / `same_key_fallback` / `skipped_unavailable`) and `self_correct_status`; surface a plain-English Amber warning badge when verification could not run rather than pretending a read passed blind consensus. Fix minor `"CONSUSUS"` typo cleanup in `consensus_verifier.py` L258–264. |
| **3** | `backend/app/non_motor/extraction/document_classifier.py` (L157–161) | If the Stage-1 Vision classifier call fails transiently, `gatekeeper_flag` silently remains `"ok"`, allowing a misfiled Motor PDF or standalone receipt to enter extraction unchecked. | Mark `classifier_status = "fallback_unverified"` and retry once with transient backoff; emit a plain-English Amber notice (`"Could not verify document type — please confirm this is a Non-Motor policy"`) instead of silently declaring it OK. |
| **4** | `backend/app/non_motor/extraction/document_fingerprinter.py` (L177–193) | Only pins physical pages `1`, `2`, `last-1`, `last`, and top-`4` middle high-density pages — in 15–55p multi-class combo schedules or front-endorsement mainframe packets, important middle class schedules can rely solely on triage. | Raise middle high-density pinning budget adaptively by page count (e.g., up to `6` for 10–25p, `8` for 26–60p) plus geometry-based table-transition detection (zero keywords, pure line/digit/column jump scoring). |
| **5** | `backend/app/non_motor/extraction/page_grounder.py` (L12–43) | Normalized bounding-box search uses exact `page.search_for(term)` only; multi-line values or currency spacing variations (`RM1,200.00` vs `RM 1,200.00`) can return empty `boxes` even when text exists. | Add zero-regex whitespace/currency-token fallback in `_compute_normalized_boxes` (trying numeric core token & wrapped line fragments) so PDF jump highlights hit cleanly on every table cell. |
| **6** | `backend/app/non_motor/sessions/extraction_orchestrator.py` (L183–196) | Re-detecting a single PDF replaces `extracted_payload` directly even if staff previously locked the comparison (`final_locked_at`) — fixed via router guard in WS1B — and never records `previous_verification_state` / retry diagnostics. | Store compact extraction diagnostic summary inside `extraction_meta` (`blind_read_status`, `self_correct_status`, `classifier_status`, `re_detect_count`) and preserve user `row_overrides` across re-reads. |

### Owner-Confirmed Rules & Input Incorporated in Milestone 2
> **Owner Confirmed (2026-12-22):**
> 1. **5-sen money rounding** (e.g., `170.68` vs `170.70`, diff `<= RM 0.05`) → mark **Minor Review** (Amber `⚠`), NOT hard mismatch/red. Exact matches stay Green `✓`; diffs `> RM 0.05` stay Red `mismatch`.
> 2. **Minor wording nuances** (same numbers & negations, similar core words) → mark **Minor Review** (Amber `⚠`), never softening changed numbers or negation flips (`including` vs `excluding`).
> 3. **Insurer Name MUST match across renewal** (removed from `EXPECTED_TO_DIFFER_LABELS`, seeded `insurer` rows moved to `compare_mode="party"` + `is_must_check=TRUE`). Matches via exact name or DB `nm_insurer_profiles` aliases; different insurer → Red `mismatch` and blocks Green Light.
>
> *(Milestones 1 & 2 are implemented and verified locally; any additional PDF misses reported later will be added as zero-regex regression tests in `tests/non_motor/test_non_motor_studio.py`.)*

---

## 6. Milestone 3 — Workstream 4 (Bulk Mixed-PDF Intake SOP for 80–200 PDFs, Historical Archive & Client Portfolio Timeline)

### 6.1 Commercial AMS Database Schema (`migrations_non_motor/008_non_motor_ams_lifecycle_and_intake.sql`)
*All strictly inside `rl_nonmotor`, RLS enabled + role-safe `anon`/`authenticated` `REVOKE`s matching `007`, zero `Float` money columns, matching SQLite-safe ORM models in `backend/app/non_motor/models.py` / `ams_models.py`.*

```mermaid
flowchart LR
    C["Client Account\n(nm_clients)"] --> P["Policy Program\n(Risk / Class / Location)\n(nm_policy_programs)"]
    P --> S22["Cycle 2022–2023\n(nm_sessions · Archived)"]
    P --> S23["Cycle 2023–2024\n(nm_sessions · Archived)"]
    P --> S24["Cycle 2024–2025\n(nm_sessions · Archived)"]
    P --> S25["Cycle 2025–2026\n(nm_sessions · Active Renewal)"]
    S25 --> D1["Existing Policy PDF"]
    S25 --> D2["Renewal Quote PDF"]
    S25 --> D3["Issued Renewal Policy PDF"]
```

1. **New Table `nm_clients`:**
   - `id UUID PK`, `display_name VARCHAR(255)`, `normalized_name VARCHAR(255)` (unique index `WHERE deleted_at IS NULL`), `brn_or_nric VARCHAR(64)` (nullable, normalized index), `primary_contact_name`, `primary_contact_email`, `primary_contact_phone`, `notes TEXT`, `created_at`, `updated_at`, `deleted_at`.
2. **New Table `nm_policy_programs` (one ongoing insurance line per client, e.g. "ABC Sdn Bhd — Fire · Lot 12 Warehouse"):**
   - `id UUID PK`, `client_id UUID FK -> nm_clients.id (ON DELETE SET NULL)`, `class_slug VARCHAR(64)` (nullable), `program_name VARCHAR(220)`, `master_policy_no_norm VARCHAR(120)` (nullable indexed), `insurer_name VARCHAR(160)`, `risk_location_short VARCHAR(300)`, `is_active BOOLEAN DEFAULT TRUE`, `created_at`, `updated_at`, `deleted_at`.
3. **New Columns on `nm_sessions`:**
   - `client_id UUID FK -> nm_clients.id (ON DELETE SET NULL)` (indexed)
   - `program_id UUID FK -> nm_policy_programs.id (ON DELETE SET NULL)` (indexed)
   - `cycle_year SMALLINT` (nullable, e.g. `2025`)
   - `is_historical_archive BOOLEAN NOT NULL DEFAULT FALSE` (indexed partial `WHERE deleted_at IS NULL`)
   - `archive_reason VARCHAR(40)` (`CHECK IN ('expired_past_year', 'superseded_by_renewal', 'manual_archive')` or `NULL`)
   - `archived_at TIMESTAMPTZ` (nullable)
   - *(Preserves existing `uq_nm_sessions_existing_policy_cycle` so 2022–2026 policies sharing one master policy number never collide!)*
4. **New Table `nm_intake_batches` (tracks a bulk drop of 80–200 PDFs):**
   - `id UUID PK`, `label VARCHAR(200)`, `archive_fast_mode BOOLEAN NOT NULL DEFAULT FALSE`, `status VARCHAR(24)` (`'staging' | 'processing' | 'needs_review' | 'completed' | 'cancelled'`), `total_files INT`, `duplicate_count INT`, `processed_count INT`, `needs_review_count INT`, `archive_routed_count INT`, `active_routed_count INT`, `rejected_count INT`, `created_by_user_id VARCHAR(64)`, `created_by_email VARCHAR(255)`, `created_at`, `updated_at`, `completed_at`.
5. **New Table `nm_intake_items` (one row per dropped file — DB-backed resumable queue):**
   - `id UUID PK`, `batch_id UUID FK -> nm_intake_batches.id (ON DELETE CASCADE)`, `original_filename VARCHAR(255)`, `sha256 VARCHAR(64)` (indexed for instant cross-batch & in-batch duplicate skip), `file_size_bytes INT`, `page_count INT`, `storage_bucket VARCHAR(120)`, `object_key VARCHAR(512)` (nullable for skipped duplicates), `item_status VARCHAR(28)` (`'queued' | 'duplicate_skipped' | 'classifying' | 'auto_routed' | 'needs_verification' | 'rejected_non_scope' | 'failed'`), `detected_doc_role VARCHAR(36)` (`'past_policy' | 'active_existing_policy' | 'renewal_quote' | 'issued_renewal_policy' | 'endorsement' | 'receipt_or_invoice' | 'misfiled_motor' | 'unknown'`), `detected_insured_name VARCHAR(255)`, `detected_policy_no VARCHAR(120)`, `detected_insurer_name VARCHAR(160)`, `detected_class_slug VARCHAR(64)`, `detected_period_from DATE`, `detected_period_to DATE`, `match_confidence VARCHAR(16)` (`'high' | 'medium' | 'low'`), `match_reason TEXT`, `matched_client_id UUID`, `matched_program_id UUID`, `matched_session_id UUID`, `target_slot VARCHAR(32)`, `error_message TEXT`, `created_at`, `updated_at`.
6. **Constraint Updates on `nm_template_rows` (supports Workstream 2):**
   - Extend `nm_template_rows_value_type_check` to allow `'address'` and `'clauses_perils'`.
   - Extend `nm_template_rows_compare_mode_check` to allow `'info_only'`.

### 6.2 Unified Bulk Mixed-PDF Upload SOP (`/non-motor/intake` — Repurposed Legacy Route)
1. **Stage 1 — Drop & Instant SHA-256 Deduplication:**
   - Staff drag-and-drop **80–200 mixed PDFs** (supports chunked browser uploads, e.g., 5 files at a time so Nginx/FastAPI timeouts never happen, with live progress bar + Pause/Cancel).
   - Server computes SHA-256, checks both **within the batch** and across existing `nm_session_documents` / `nm_intake_items`. Exact duplicates are skipped immediately (`duplicate_skipped`) showing *"Already uploaded in [Client / Policy / Year]"* — zero wasted storage or AI calls.
2. **Stage 2 — Paced Background Sorting Worker (`backend/app/non_motor/intake/intake_worker.py`):**
   - Dedicated bounded worker (`MAX_CONCURRENT_INTAKE = 2` or `3`, configurable via `nm_settings`) — never raw unbounded threads!
   - Runs Stage-0 geometry fingerprinter + Stage-1 Vision classifier (`document_classifier.py`) to assign `detected_doc_role`:
     - `past_policy` (expired before current renewal window) → routes to **Historical Archive** (`is_historical_archive=true`, `status='archived'`)
     - `active_existing_policy` → active Renewal Ledger deal (`existing_policy` slot)
     - `renewal_quote` → attaches to matching active cycle's `renewal_quotation` slot
     - `issued_renewal_policy` → attaches to matching active cycle's `renewal_policy` slot (and auto-archives prior year if linked!)
     - `endorsement` → parked in **1-Click Verification Gate** (full mid-term endorsement workflow is `v37+`)
     - `receipt_or_invoice` → tagged & parked out of Renewal Ledger (kept searchable for reference)
     - `misfiled_motor` → flagged clearly with plain-English message *"This looks like a Motor Insurance PDF — please upload it in the Motor Portal."*
   - **Optional Toggle — Archive Fast Mode:** When checked during bulk upload, expired past policies (`period_to` in the past) run a lightweight single-pass summary read (policy no., client, class, period, sum insured, total due) and **skip** blind dual-reader consensus to process 100+ historical PDFs much faster and save AI quota. Active renewals always run the full high-precision `nm_v7_consensus_grounded` pipeline!
3. **Stage 3 — Chronological Timeline Auto-Linker (`backend/app/non_motor/intake/timeline_linker.py`):**
   - Matches documents in order: (1) Exact `normalized_policy_no` + cycle dates, (2) Normalized client name / BRN + class + contiguous period (`prev.period_to + 1 day == next.period_from`), (3) Fuzzy token overlap fallback (`match_confidence = 'medium'` or `'low'` → **NEVER** auto-merges blindly!).
   - Populates `previous_session_id` chain (`2022 → 2023 → 2024 → 2025 → 2026`), `client_id`, `program_id`, and `cycle_year` cleanly.
4. **Stage 4 — 1-Click Intake Verification Gate (Exception Queue):**
   - High-confidence matches auto-file cleanly (`auto_routed`).
   - Uncertain matches (insurer switch, new policy number, company name typo, missing period date, stray endorsement) land inside a crisp **Needs Your Check** table with plain-English 1-click actions:
     - **`Confirm Link`** (attach to suggested client/program/cycle)
     - **`Create as New Policy`** (starts fresh program/deal)
     - **`File in Archive`** (past year reference only)
     - **`Switch Slot`** (`Existing` / `Renewal Quote` / `Renewal Policy`)
     - **`Skip / Remove`** (leave out, e.g. stray Motor PDF or receipt)

### 6.3 Historical Archive Isolation (Zero Fake Urgent / Overdue Alerts)
| File | Exact Changes |
| :--- | :--- |
| `backend/app/non_motor/sessions/session_crud_service.py` | Exclude `is_historical_archive == True` and `status == 'archived'` from **all** active urgency buckets (`all`, `expiring_90`, `urgent_60`, `urgent_30`, `expired`, `open_warnings`, `quote_check`, `policy_check`). Add dedicated `urgency="archive"` tab & count (`counts["archive"]`). Keep archived deals 100% searchable when `q` is typed or inside `archive` / Client Portfolio / Copilot. |
| `backend/app/non_motor/ledger/cycle_and_stage_helper.py` | Add archive-safe guard so archiving a past policy never marks it `not_renewing` or loses its `workflow_stage`. When a new year (`2026`) is verified/approved, auto-mark the prior linked `previous_session_id` (`2025`) as `is_historical_archive=True`, `archive_reason='superseded_by_renewal'`, `archived_at=now`. |
| `frontend/src/components/non-motor/ledger/LedgerUrgencyFilterBar.tsx` & `LedgerDealsTable.tsx` | Add clean **`Archive`** Smart View pill showing count of past/superseded policies; display subtle muted **`Archived · 2023`** badge when viewing Archive or search results; add **`Archive`** / **`Restore to Active`** bulk action. |
| `backend/app/non_motor/copilot/tool_declarations.py` & `sql_executor.py` | Confirm Non-Motor Copilot read-only SQL can query `nm_clients`, `nm_policy_programs`, and archived `nm_sessions` (clearly distinguishing active vs archived deals in answers). |

### 6.4 Client Portfolio & Multi-Year Timeline (`/non-motor/clients`)
| File | Exact Changes |
| :--- | :--- |
| `backend/app/non_motor/clients/client_portfolio_service.py` (~594L) | Client CRUD, safe client merge (re-points `nm_policy_programs`, `nm_sessions` & `nm_intake_items`, zero data loss), search by company/BRN/policy no., `auto_link_unassigned_sessions`, and full portfolio tree payload (`Client -> Policy Programs -> Chronological Yearly Cycles 2022 → 2026`). |
| `backend/app/non_motor/routers/clients_router.py` (~160L) | `GET /non-motor/clients`, `GET /non-motor/clients/{client_id}`, `POST /non-motor/clients`, `PATCH /non-motor/clients/{client_id}`, `POST /non-motor/clients/merge`, `POST /non-motor/clients/auto-link`, `PATCH /non-motor/sessions/{session_id}/link-client`. All mutations enforce `require_nonmotor_operator` + `db.commit()`. |
| `backend/app/non_motor/routers/intake_router.py` (~155L) | `GET /non-motor/intake/batches`, `GET /non-motor/intake/batches/{batch_id}`, `POST /non-motor/intake/batches`, `POST /non-motor/intake/batches/{batch_id}/files`, `POST /non-motor/intake/batches/{batch_id}/start`, `POST /non-motor/intake/batches/{batch_id}/cancel`, `POST /non-motor/intake/items/{item_id}/resolve`. |
| `frontend/src/app/non-motor/clients/page.tsx` & `frontend/src/components/non-motor/clients/` | Split cleanly into `ClientsDirectoryView.tsx`, `ClientPortfolioDrawer.tsx`, `PolicyYearTimeline.tsx` (visual `2022 → 2026` timeline per policy program showing Active vs Archived vs Verified badges, backend-formatted `Decimal` totals, and 1-click jump to any year's Comparison Workspace). |
| `frontend/src/app/non-motor/intake/page.tsx` & `frontend/src/components/non-motor/intake/` | Replaced legacy redirect with `BulkUploadDropzone.tsx` (80–200 PDFs, `Fast Mode for Past-Year Policies` toggle, chunked 5-file upload bar), `IntakeBatchProgress.tsx` (live plain-English counters), and `IntakeVerificationTable.tsx` (1-click resolution gate). |
| `frontend/src/components/app-shell.tsx` | Add **`Bulk Upload`** (`/non-motor/intake`) and **`Clients`** (`/non-motor/clients`) cleanly under `NON-MOTOR OPERATIONS`, update `isNavItemActive` so zero duplicate highlights occur. |

---

## 7. Complete Verification & Strict Readiness Gate Plan

1. **Automated Tests (Zero Live Gemini Calls — Hermetic SQLite/Mocks):**
   - `tests/non_motor/test_non_motor_studio.py`: Extend with unit tests for `green_light_summary` (all green, missing, disputed_abstain blocks green, `info_only` excluded, `Keep`/`Fix` turns green), lock `409` guard on Re-detect, `extract-all`, new `value_type`/`compare_mode` values, custom rows inside non-scalar sections, honest telemetry statuses when blind read / classifier unavailable, and zero-regex + `.get_text(` AST guards.
   - `tests/non_motor/test_non_motor_intake_and_archive.py`: SHA-256 deduplication (in-batch & cross-batch), Gatekeeper sorting (`past_policy` / `active` / `quote` / `issued` / `receipt` / `misfiled_motor`), Archive Fast Mode flag propagation, Historical Archive exclusion from `urgent_30`/`urgent_60`/`expired` while remaining searchable, chronological `2022 → 2026` timeline linker + uncertain-match Verification Gate holding, auto-archiving superseded prior year, Client Portfolio tree & merge.
   - `tests/security/test_portal_isolation_boundary.py`: Verify new `clients/`, `intake/`, and `routers/` modules strictly obey Motor ↔ Non-Motor isolation firewall.
2. **PostgreSQL 18 Isolated Migration Replay:**
   - Replay `migrations_non_motor/001` through `008` on an isolated local PG 18 clone (verifying RLS, role-safe `REVOKE`s, partial unique indexes, CHECK constraints, multi-year cycle coexistence, and rollback safety).
3. **Frontend & Full CI Gates:**
   - `cd frontend && npx tsc --noEmit`
   - `cd frontend && npm run lint`
   - `cd frontend && npm run build`
   - `.\.venv\Scripts\python.exe -m pytest -q`
   - Playwright visual verification at **100% browser zoom** on `1280×720`, `1366×768`, and `1440×900`: verify zero clipped toolbar/table controls, visible `Re-detect` buttons in both Checkmarks & Side-by-Side Text modes, `Ctrl + Scroll` PDF zooming (`50%–300%`) without zooming browser viewport, Green Light bar states, Quick Settings Slide-Over Drawer persistence across reload, Plain-English Studio jargon audit (0 forbidden terms visible), Bulk Intake staging flow, Archive filtering, and Client Portfolio Timeline.
   - `.\.venv\Scripts\python.exe commands\update-code-map.py --write` & `.\.venv\Scripts\python.exe commands\verify-brain.py`.

---

## 8. Execution Order Summary

1. **Milestone 1 — COMPLETE (Local):** Workstream 1 + Workstream 2 (100% zoom fit, visible **Re-detect** + **Deep Re-detect All Pages** + **Re-detect All**, Green Light Readiness Bar, `Ctrl + Scroll` PDF zoom `50%–300%`, In-Workspace Quick Settings Drawer, Plain-English Studio & Settings + `migrations_non_motor/008_non_motor_ams_lifecycle_and_intake.sql` + `backend/app/non_motor/ams_models.py`).
2. **Milestone 2 — COMPLETE (Local):** Workstream 3 (Detection Hardening — fixed all 6 code-audit weak points **plus** the owner's 3 confirmed rules: 5-sen money rounding → Amber `⚠`, minor wording nuances → Amber `⚠`, insurer name match enforcement via DB `nm_insurer_profiles` aliases).
3. **Milestone 3 — COMPLETE (Local):** Workstream 4 (Bulk Mixed-PDF Staging Intake `/non-motor/intake`, DB-backed paced sorting worker + `Archive Fast Mode`, Historical Archive zero-false-alert isolation, Chronological Auto-Linker + 1-Click Verification Gate, Client Portfolio & Timeline `/non-motor/clients`, isolated PG 18 replay `001`–`008` `PG18_REPLAY_OK`).
