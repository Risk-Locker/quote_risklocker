# RiskLocker System Structure, Buttons & Domino Chains

> **Plain-English Purpose:** This document is the permanent map of how RiskLocker works end-to-end. Before any developer or AI changes a calculation, button, dropdown, extraction rule, or database table, they check the **Domino Chains** below so fixing one screen never silently breaks three others.

---

## 1. The True Pass Standard (Definition of a Working System)

RiskLocker passes end-to-end testing **only** when all of the following hold true at once:

1. **Zero Manual Re-Work on Normal Uploads:** When staff upload 20 quotations (including `_REF` quotations) and 10 cover notes in one batch, every file extracts the exact customer/business name, vehicle identity & age, actually purchased benefits, and exact costing automatically.
2. **Staff Only Touch Two Things:** After upload, staff should only need to review/toggle **Road Tax & Runner Fee** (include or exclude) and **BNI / Subagent** assignment, then send the quotation. If staff have to manually correct premiums, sum insured, NCD, discounts, customer/vehicle identity, or benefits, that is a system defect.
3. **Human-Reader Extraction:** Whether a quotation or cover note is 2 pages or 100 pages, the system reads it like a human: it focuses on the **operative schedule pages** (customer, vehicle, pricing, purchased riders) and **strictly ignores** policy wording / rules & regulations (such as `"RM 3,000,000"` statutory third-party wording), promotional flyers, and menus of optional add-ons the customer did not buy.
4. **Re-Extract Never Corrupts the Ledger:** Re-extracting or re-detecting the same PDF 2 or 3 times produces the exact same extracted values and **never** overwrites verified Renewal Ledger values or adds phantom benefits (such as auto-adding Windscreen amounts).
5. **100% Isolated Testing:** All audits and stress runs execute on a **dedicated local clone of the current production database** and a local read-through storage proxy — never touching live customer data.

---

## 2. High-Risk "Domino Chains" (Check These Before Touching Anything!)

When you change one part of RiskLocker, these 7 connected chains move together like dominoes:

### Domino Chain 1 — Upload, Human-Reader Extraction & Automatic Ledger Routing
- **In Plain English:** Staff drop 1 or 30 PDFs/images into Upload → background workers filter out junk/policy-wording pages (never skipping `43+` page packs) → Pure Gemini Image Vision (zero local OCR fallback) reads operative schedule pages and checks the arithmetic → pre-ledger verification checks `Plate -> Chassis -> Chronological Calendar Period -> Customer/BRN` (auto-linking complementary Old↔New SSM BRNs via match key + Google Search verification, while isolating `HOLD_CONFLICT` mismatches cleanly) → if clean, it creates or matches the exact **Renewal Ledger** deal without shifting ledger dates backward from quotations, creates a **Quotation Workspace**, and updates the **Marketing Comparison** matrix.
- **Technical Path:**
  - Frontend: `frontend/src/app/upload/page.tsx`, `/upload/single`, `/upload/fleet`, `/upload/marketing-comparison`, `/upload/batches/[runId]`
  - Backend intake & worker: `backend/app/services/upload_service.py`, `backend/app/services/upload_intake_service.py`, `backend/app/services/upload_run_service.py`, `backend/app/workers/extraction_worker.py`, `backend/app/workers/fair_queue_worker.py`
  - Extraction pipeline: `backend/app/extraction/orchestrator.py`, `page_filter.py`, `visual_zone_crops.py`, `gemini_extractor.py`, `multi_zoom_pipeline.py`, `accounting_proof_gate.py`, `referee.py`, `canonical_draft_builder.py`, `draft_mapper.py`, `entity_classifier.py`, `company_resolution.py`
  - Verification & routing: `backend/app/services/ai_verification_gate_service.py`, `vehicle_tracking_service.py`, `insurance_tenure_service.py`, `marketing_comparison_service.py`
  - **Forward-Only Dual-BRN & `Assign Ledger` Cleanup:** When both a 12-digit New SSM BRN and Old BRN appear (`gemini_extractor.py`, `orchestrator.py`, `extraction_worker.py`, `customer_account_service.py`), `ic_or_brn` and `new_brn` always store the 12-digit New BRN while retaining `old_brn` on the `brn_new` `CustomerAccount` keeper (merging complementary `brn_old`/`PENDING-` duplicates). `POST /sessions/{id}/assign-ledger` auto-resolves stale `upload_gate` findings for prior/null tenures and backfills `"Valued Client"` projected child tenures.
- **Common Domino Traps:**
  - Policy wording pages leaking into `benefit_lines.py` / `gemini_extractor.py` and creating fake purchased add-ons.
  - Silent fallback to crude regex when Gemini hits rate limits (`pacer_sentinel.py` / `ai_fleet_gateway.py`), causing wrong numbers without warning staff.
  - Wrong `vehicle_type` (`Car` vs `CompanyCar` vs `EVSaloonCar` vs `Lorry` vs `Motorcycle`) corrupting Road Tax, Betterment, and Box 1/Box 2 catalogs.

### Domino Chain 2 — Re-Extract / Re-Detect Safety & Ledger Protection
- **In Plain English:** Staff click **Re-detect** on a Session, in Quotation Review, or inside Comparison → the system re-reads the original uploaded PDF → merges updated fields into the draft → syncs to Comparison and Ledger.
- **Technical Path:** `backend/app/api/routers/sessions.py` -> `redetect_job_service.py` / `session_rescan_service.py` / `ledger_reextract_service.py` -> `deep_redetect_engine.py` -> `canonical_draft_builder.py` -> `backend/app/domain/quote_sync_engine.py` -> `tenure_identity_sync_service.py`
- **Common Domino Traps:**
  - Re-Detect overwriting manual staff edits or verified Renewal Ledger fields (`customer_name`, `vehicle_no`, `coverage_type`, `road_tax`, `runner_fee`, `motor_discount_pct`).
  - Re-Detect duplicating extracted add-ons or turning a bundled/free benefit into a double-counted paid extra.
  - Running Re-Detect on a Cover Note after `Close - Win` and accidentally unlocking or corrupting the sealed tenure.

### Domino Chain 3 — Windscreen, Extra Benefits & Total Payable Pricing
- **In Plain English:** An underwriter quote lists Windscreen (or Special Perils / Towing / PA) either already included in the quoted Net/Gross Premium OR as an extra priced add-on in Box 2. Staff toggle benefits on/off or enter a price in Review → the backend recalculates totals and syncs to Comparison and Preview/PDF.
- **Technical Path:**
  - Frontend: `frontend/src/components/session-workspace/review-phase.tsx` (`BenefitsManagerPanel`, `ExtractedBenefitsCard`)
  - Backend pricing & sync: `backend/app/services/workspace_patch_service.py`, `backend/app/domain/benefit_pricing.py`, `backend/app/rendering/render_context.py` (`build_extras`, `adjusted_total_text`), `backend/app/domain/quote_sync_engine.py`, `backend/app/domain/motor/discount_calculator.py`, `backend/app/services/windscreen_catalog_service.py`
- **Common Domino Traps:**
  - **Deadly Double-Add Bug:** Adding an extracted rider's price (e.g., Windscreen premium) ON TOP of an underwriter's gross/net premium that **already includes** that rider!
  - Windscreen coverage limit (`RM 1,000.00` sum insured) being confused with Windscreen premium cost (`RM 150.00`), or auto-adding Windscreen when the PDF did not request it.
  - Client-side JavaScript calculating totals differently from backend `Decimal` math.

### Domino Chain 4 — Quotation Workspace <-> Marketing Comparison <-> Renewal Ledger (3-Way Sync)
- **In Plain English:** RiskLocker stores the same deal across three connected views: the **Quotation Workspace** (`quotation_drafts`), the **Marketing Comparison** (`tenure_comparison_entries`), and the **Renewal Ledger** (`insurance_tenures`). Changing a shared term (Road Tax, Runner Fee, Discount, Coverage Type, Customer Name, Plate, Model, Subagent) in any one of those three places must update the other two cleanly — while keeping each insurer's per-quote sum insured, premium, and add-ons isolated.
- **Technical Path:**
- **Backend sync engines:**
  - `backend/app/domain/quote_sync_engine.py`, `backend/app/services/tenure_identity_sync_service.py`, `backend/app/services/marketing_comparison_service.py`, `backend/app/services/marketing_comparison/ncd_evaluator.py`, `backend/app/services/ledger_query_service.py`, `backend/app/services/workspace_patch_service.py`, `backend/app/services/workspace_snapshot_service.py`
  - **Two-Step Vehicle Category + Ownership & Full Ledger Edit Parity (`PATCH /tenures/{id}/ledger-fields`):** Vehicle Category (`Car`, `NonSaloonCar`, `EV*`, `Motorcycle`, `Lorry`, `EVCommercial`) is orthogonal to `TrackedVehicle.ownership_type` (`Private` | `Company`, defaulting Lorry/EVCommercial to `Company` without locking out `Private`). Updating `vehicle_type`, `ownership_type`, `coverage_type`, or `manufacture_year` from Ledger Edit, Comparison Edit Modal, or Review Workspace flows through `sync_tenure_identity_transaction(...)` -> `_propagate_to_comparison_entries(...)` to recalculate non-overridden Towing (`"Not Included"` for Motorcycle/Lorry), percentage-free WOB (`Yes` / `No` / `Not Applicable`), and `rank_comparison_entries(...)`.
  - **DB-Driven Per-Insurer Extra Add-ons, Unique Allowlist & 2-Way Sync (`dynamic_addons.py`, `PATCH /comparison/{tenure_id}/addon-config`, `workspace_sync.py`):** Extra Add-ons below LLP/LLOP and inside Cover Note are strictly restricted to the **10 approved unique add-ons** (`ehailing`, `srcc`, `child_seat`, `respray`, `ev_battery`, `ev_other`, `cart`, `key_care`, `accessories`, `telematics`) plus tenure-scoped `custom:*` add-ons, scoped to each insurer's published `BenefitCatalogRevision` (`offered_keys` + `bundles`; cross-insurer mutations and disallowed pins return `422`, unoffered columns show `Not Offered`, and collapsed Cover Note cards show only `Included` items). Standard/redundant/PA/NCD-relief/pillion/commercial/minor-allowance concepts are excluded from Comparison & Snapshot, and `show_bundle_row` defaults to `False` (bundles like `Motor PA Plus`, `Private Car 365`, `DPP` silently update Towing from `CompanyBenefitBundleEffect` and sync Box 2 `DraftBenefitSelection.bundle_tier_id`). Comparison -> Box 2 sync creates `cost_status="paid"` items with `applied_to_premium="0.00"` (zero RM double-add) and `needs_visual_setup=True` for custom add-ons until icon/description is set in Review; Workspace edits reverse-sync back into Comparison.
  - **Non-Destructive Re-Detect Conflict Notices (`_sync_redetect_conflicts_for_entry`):** `rescan_comparison_tenure` preserves all manual overrides (`manual_overrides`) on quote cards and records differing freshly detected PDF values under `review_flags` + `review_flags["_redetect_conflicts"]` with inline Confirm (`✓`) and Revert (`↺`) actions.
  - **Per-Tenure NCD Isolation (`ncd_source`):** Each `InsuranceTenure` owns its own isolated `ncd_percentage` & `ncd_source` (`manual` > `covernote` > `quotation` > `NULL`, never auto-stepped or propagated across years; cover notes and quotations drive only that policy year unless the user sets `manual` or resets back to PDF via `reset_ncd_to_pdf`).
  - **Universal 4-Surface Manual Edit Sovereignty (`is_manual_draft_field`):** `quote_sync_engine.py`, `benefits_extractor.py`, `policy_timeline.py`, `covernote_sync.py`, and `workspace_patch_service.py` treat Workspace edits (`source="manual"`, `scalar_decisions` `edit`/`clear`) identically to Comparison `manual_override` — honoring Motorcycle `< 10,000` Sum Insured, manual RM 400 Excess, `0.00` clears, Cover Note edits (incl. `Ownership` & `revision` bumps), and broadcasting updates across `ledger`, `comparison`, `workspace`, and `sessions`.
  - Real-time multi-tab broadcast: `backend/app/services/realtime_hub.py`, `realtime_pg_bridge.py`, `frontend/src/hooks/useRealtimeSync.ts`
- **Common Domino Traps:**
  - Updating Road Tax or Discount in Comparison and forgetting to bump `QuotationDraft.revision` / sync sibling insurer quotes on the same tenure.
  - Editing a quote in Review without refreshing Comparison totals (`net_total_payable`) or Ledger `won_premium`.
  - Two open browser tabs overwriting each other's changes silently.
  - Mutating or auto-stepping NCD across `previous_tenure_id` chains, or letting unrelated fixed-cost syncs overwrite an active quotation/cover-note draft's extracted `ncd_percent`.

### Domino Chain 5 — Super-Admin Configuration -> Live Extraction, Review, Comparison & PDF
- **In Plain English:** When a Super Admin opens **Studio** or **Extraction Rules** and adds/edits an Insurance Company, Benefit, Benefit Condition, Bundle Tier, Alias, Road Tax rule, Vehicle Model, or Template, it immediately changes how future uploads extract, what Box 1 / Box 2 show in Review, how Comparison ranks/displays columns, and how PDFs render.
- **Technical Path:**
  - Companies & Logos: `/builder/companies`, `/companies`, `InsuranceCompany`, `CompanyAlias`, `BusinessAsset`
  - Benefits & Bundles: `/builder/benefits`, `/builder/global-benefits`, `benefit_setup_service.py`, `benefit_concept_service.py`, `company_benefit_bundle_service.py`, `catalog_lifecycle_service.py`, `benefit_evaluation_engine.py`, `bundle_plan_matcher.py`
  - Aliases & Calculators: `/extraction/*` -> `benefit_aliases`, `field_aliases`, `road_tax_rules` (`road_tax_service.py`, `road_tax_engine.py`), `vehicle_brands` / `vehicle_models` (`vehicle_catalog_service.py`)
  - Templates: `/builder/templates/*` -> `template_revision_service.py`, `master_template_service.py`
- **Common Domino Traps:**
  - Adding a new benefit condition or bundle rule without matching `profile_id` (active `BenefitProfile`), causing Comparison (`benefits_extractor.py`) and Quotation Review (`render_context.py`) to read different rule sets.
  - Leaving a catalog edited as a draft revision without publishing, or breaking Design 2 1-page limits (`max 6 Free Added Coverage`, `max 24 Box 2 add-ons`).
  - Missing insurer logo in Settings / Builder (`mmip`, `kurnia`) falling back poorly or showing a broken image link.

### Domino Chain 6 — Preview Screen <-> Downloaded Design 2 Chromium PDF
- **In Plain English:** What staff see on the **Final Quotation Preview** screen (and Review's Live Preview pane) must match the downloaded PDF customer file 100% — same customer details, validity date, insurer & RiskLocker logos, DuitNow/WhatsApp QR codes, up to **6 Free Added Coverage** items, up to **24 Add-On Upgrades** on 1 page, exact Discount + Net Premium + Road Tax/Runner Fee + Total Payable (including **5-Sen Ceiling Round Off** `0.14 -> 0.15`, `0.17 -> 0.20`, `45.97 -> 46.00` via `apply_5sen_ceiling_rounding` / `quotation-rounding.ts`, with manual `Save & Sync` kept intact).
- **Technical Path:**
  - Frontend: `frontend/src/components/session-workspace/preview-phase.tsx`, `review-components/LivePreviewCard.tsx`, `review-components/useQuotationExports.ts`, `frontend/src/components/template-canvas/design2-canvas.tsx`, `design2-icons.tsx`, `frontend/src/lib/unified-addon-engine.ts`
  - Backend: `backend/app/services/generation_service.py`, `backend/app/workers/render_worker.py`, `backend/app/rendering/template_renderer_design2.py`, `benefit_schedule_renderer.py`, `unified_addon_engine.py`, `design2_icons.py`, `pdf_generator.py`
- **Common Domino Traps:**
  - Frontend Preview reading different discount/total fields than `generation_service.py` (e.g., left summary panel missing the Discount line while the canvas shows it).
  - Backend `generation_service.py` inflating page height beyond A4 (`794×1123px`) or failing to mirror `tenure_obj` shared toggles (`include_road_tax`, `include_runner_fee`, unplated `"N/A"`).

### Domino Chain 7 — Cover Note Closing, Plate Interchange & Renewal Chaining
- **In Plain English:** Uploading a Cover Note (or confirming a Hit) seals the current year's Renewal Ledger deal as **`Close - Win`** and automatically creates **next year's** upcoming renewal deal (`+1 year`, leap-year safe). Amending a vehicle plate (e.g., plate interchange or typo fix from `/ledger`, `/comparison`, or `AmendPlateModal`) updates the vehicle's current plate, closes/opens `VehiclePlateHistory`, clears detached open tenures/drafts cleanly, and propagates across sessions/drafts while preserving old historical sealed policies (`Close - Win` / Cover Note) under their original plate without backwards overwrite or false `plate_mismatch` / year-over-year `company_name_mismatch` alerts. Commemorative/special plates (e.g., `MALAYSIA2026`, `CT9`) and `Agreed Value -> Market Value -> Not Applicable` manual overrides follow strict priority over extracted text flags.
- **Technical Path:** `backend/app/services/insurance_tenure_service.py`, `covernote_sync` & `get_marketing_comparison` inside `marketing_comparison_service.py`, `vehicle_plate_amendment_service.py`, `vehicle_tracking_service.py`, `tenure_identity_sync_service.py`, `workspace_value_verifier.py`, `workspace_sync.py`, `benefits_extractor.py`, `backend/app/api/routers/tenures.py`, `backend/app/api/routers/comparison.py`
- **Common Domino Traps:**
  - Uploading the exact same Cover Note twice creating a **duplicate overlapping `Close - Win` tenure** for the exact same dates.
  - Reading a historical `Close - Win` comparison overwriting `TrackedVehicle.vehicle_no` backwards, or `plate_mismatch` firing falsely against a valid prior plate in `VehiclePlateHistory`.
  - Leaving a `"Yes"`/`"Agreed"` flag inside `draft.fields["agreed_value"]` or forcing `agreed_value` override after staff switches a Cover Note or Quotation to `Market Value`.

---

## 3. Complete Application Inventory (All 60 Frontend Screens & All 16 Backend Routers)

### A. Frontend Screens (`frontend/src/app/**/page.tsx`)

| Zone | Screen Route | Plain-English Purpose | Connected Backend Router(s) |
| :--- | :--- | :--- | :--- |
| **Core Ops** | `/upload`, `/upload/single`, `/upload/fleet`, `/upload/marketing-comparison`, `/upload/batches/[runId]` | Upload single quotes, fleet batches, multi-insurer comparisons, & staging batches | `sessions.py`, `comparison.py` |
| **Core Ops** | `/sessions` | List & filter all active quotation sessions | `sessions.py` |
| **Core Ops** | `/sessions/[id]`, `/sessions/[id]/review`, `/sessions/[id]/preview` | Review extracted fields/benefits & Preview/Download final PDF | `sessions.py`, `templates.py`, `catalogs.py` |
| **Core Ops** | `/sessions/sandbox/[id]`, `/sessions/sandbox/[id]/review`, `/sessions/sandbox/[id]/preview` | Isolated test sandbox sessions (never touch live Ledger/Clients) | `sessions.py`, `templates.py` |
| **Core Ops** | `/comparison` | Side-by-side multi-insurer comparison matrix, JPJ calculator, YoY & winner pick | `comparison.py`, `tenures.py`, `insights.py` |
| **Core Ops** | `/ledger` | Motor Renewal Pipeline (monthly tracking, Hit/Miss/Revert, Cover Note close) | `tenures.py`, `insights.py` |
| **Core Ops** | `/insights` | Operational analytics & team renewal calendar | `insights.py`, `tenures.py` |
| **CRM & Gate** | `/client-records` | Consolidated customer dossiers (New + Old BRN), saved views & exports | `insights.py`, `tenures.py` |
| **CRM & Gate** | `/companies` | Corporate fleet accounts & assigned commercial vehicles | `tenures.py`, `insights.py` |
| **CRM & Gate** | `/subagents` | Subagent & BNI partner directory + commission/assignment setup | `subagents.py`, `pic.py` |
| **CRM & Gate** | `/verification` | Pre-Ledger AI Verification Gate (conflict holds, audit runs, resolution) | `verification.py`, `verification_audit.py` |
| **Studio** | `/builder/companies` | Configure insurance companies, slugs, active status & logos | `catalogs.py`, `system.py` |
| **Studio** | `/builder/benefits` | Per-insurer catalogs, Box 1/Box 2 setup, conditions & bundle tiers | `catalogs.py` |
| **Studio** | `/builder/global-benefits` | Master global benefit concepts & visual icon profiles | `catalogs.py`, `templates.py` |
| **Studio** | `/builder/assets` | Brand, bank, QR & benefit image asset library | `templates.py`, `system.py` |
| **Studio** | `/builder/templates`, `/quotation-templates`, `/benefit-templates`, `/benefits`, `/[id]/builder` | Design & publish Quotation and Benefit Schedule templates | `templates.py` |
| **Studio** | `/builder/our-specials`, `/builder/runner-fee`, `/builder/uploads` | Special packages, default runner fee rules & catalog reference imports | `catalogs.py`, `system.py` |
| **Extraction** | `/extraction/company-detection`, `/benefit-aliases`, `/field-aliases`, `/road-tax`, `/runner-fee`, `/vehicles`, `/ai-context` | Tune insurer recognition phrases, benefit/field aliases, JPJ road tax & vehicle models | `system.py`, `catalogs.py` |
| **Platform** | `/copilot`, `/ai-context` | Flash-Lite Agentic Copilot (Brain memories & skills, full-schema read-only SQL, live runtime inspector, multimodal PDF vision, isolated Python sandbox for `.xlsx`/`.docx`/`.pptx`/`.pdf`/`.zip`/`.json`/charts/HTML, Universal Plan Mode checkbox approvals, Dev/Admin source inspector) | `copilot.py`, `copilot_agent_service.py`, `copilot_brain_service.py`, `copilot_sandbox_service.py`, `copilot_plan_service.py` |
| **Platform** | `/inbox`, `/trash` | Notifications inbox & 30-day soft-delete restore center | `system.py`, `tenures.py`, `sessions.py` |
| **Settings** | `/settings/ai-engine`, `/security`, `/backups`, `/storage`, `/system-checks`, `/users`, `/workflow`, `/login` | AI fleet/keys, security telemetry, backups & staging, storage, health checks, portal RBAC & login | `auth.py`, `security.py`, `system.py` |
| **Portal Hub & Non-Motor** | `/hub`, `/non-motor`, `/non-motor/sessions/[id]` (legacy `/non-motor/ledger`, `/compare`, `/intake`, `/structure` redirect to `/non-motor`) | Unified Portal Hub & isolated `rl_nonmotor` ChatGPT-style Sessions + 3-column PDF comparison (`Existing Policy` · `Renewal Quotation` · `Renewal Policy`; dedicated docs in `docs/non-motor/`) | `non_motor/router.py`, `auth.py` |
| **Legacy Aliases** | `/`, `/admin/*` (`admin`, `benefits`, `checks`, `companies`, `storage`, `templates`, `templates/[id]/builder`), `/settings/extraction/*` (`companies`, `field-aliases`, `road-tax`, `vehicles`) | Home dashboard / legacy redirect & admin alias routes | `auth.py`, `system.py`, `catalogs.py`, `templates.py` |

### B. Backend API Routers (`backend/app/api/routers/*.py` & `backend/app/non_motor/router.py`) & Background Workers
- **Routers (17):** `auth.py`, `catalogs.py`, `common.py`, `comparison.py`, `copilot.py`, `insights.py`, `pic.py`, `realtime.py`, `security.py`, `sessions.py`, `subagents.py`, `system.py`, `templates.py`, `tenures.py`, `verification.py`, `verification_audit.py` + isolated `non_motor/router.py` (bound strictly to `rl_nonmotor` via `NON_MOTOR_DATABASE_URL`, enforced by AST firewall & `user_portal_roles`).
- **Workers (4):** `extraction_worker.py` (AI PDF extraction + verification + routing), `render_worker.py` (Playwright Chromium PDF rendering + storage upload), `fair_queue_worker.py` (job queue scheduling), `model_radar_sentinel.py` (Gemini model/lane health monitoring).

---

## 4. Minor Buttons, Toggles & Interactive Controls Inventory

Every interactive control below must work with visible loading feedback, visible error alerts (never silent failures), and real database persistence across page reloads:

| Screen | Every Button / Toggle / Modal to Verify | Connected Dominoes |
| :--- | :--- | :--- |
| **Upload** (`/upload/*`) | Mode selector (Single / Fleet / Comparison / Sandbox), Staging split (`Extract Pages`, `Delete Page`, `Re-Extract`), `Upload & Process`, `Confirm Batch` | `extraction_worker.py` -> Verification Gate -> Ledger -> Comparison |
| **Sessions** (`/sessions`) | Status/Company/Staff filters, Sort, Search, Pagination, `Open Workspace`, `Open Comparison`, `Re-detect`, `Delete` (soft-delete to Trash) | `sessions.py`, `redetect_job_service.py`, `trash_service.py` |
| **Verification** (`/verification` & Review Bar) | Severity/Type filter, `Run Deterministic Audit`, `Cancel Audit`, `Re-verify Now`, `Same Company — Link Both BRNs & Proceed` (auto-merges duplicate same-company rows; hidden for distinct entity names), `Use PDF Identity`, `Keep Existing Ledger`, `Keep Separate Customer`, `Dismiss`, `/companies` `Merge Duplicate` | `ai_verification_gate_service.py`, `ai_verification_resolution_service.py`, `subagents.py`, `insurance_tenures` |
| **Review** (`/sessions/[id]/review`) | Document Type switch, Company/Package/Tier/Ownership dropdowns, `Re-detect`, Field Edit + `Revert` + `Save & Sync`, Eye visibility (`hide_row` / `hide_value`), `Include Road Tax` / `Include Runner Fee` / `Round Off (5 sen)` toggles, Discount `%` & Flat `RM` input, Box 1 <-> Box 2 move buttons, `+ Add Custom Benefit` (+ AI Enhance & Undo AI), Extracted Benefits price/include toggles, `Mark Checked`, `Assign Ledger`, `Assign Subagent`, `New Tab`, `Expand`, `Copy PNG`, `Download PNG`, `Download PDF`, `Copy Info` | `workspace_patch_service.py`, `quote_sync_engine.py`, `render_context.py`, `tenure_identity_sync_service.py`, `comparison` |
| **Preview** (`/sessions/[id]/preview`) | `Check Values` (Back), `5-Sen Round Off` toggle + `Save Changes`, `WhatsApp Teaser`, `Print`, `Open HTML View`, `Download latest PDF`, `Generate PDF`, Zoom `+`/`-`/`Fit`, Collapse Sidebar | `generation_service.py`, `render_worker.py`, `preview-phase.tsx`, `useQuotationExports.ts` |
| **Comparison** (`/comparison`) | View pills (`Ledger \| Matrix \| Policies \| Widen \| YoY Delta`), `Pricing Display` (Exact Cents vs Whole RM), `Undo`/`Redo`, `Fast Quote`, `Adjust Fees` (`Recalculate JPJ`), `Towing Limit Selector`, `Betterment Editor`, `Perils Checklist`, `Dynamic Add-ons`, `NCD Modal`, Inline field editor, `Re-detect` per quote, `Remarks` autosave, `Snapshot Preview` (PNG), `WhatsApp Teaser`, `Select Winner`, `Unlink Cover Note`, Year policy tabs + previous policy upload | `marketing_comparison_service.py`, `quote_sync_engine.py`, `road_tax_service.py`, `betterment_engine.py` |
| **Renewal Ledger** (`/ledger`) | Year/Month/Stage/Purpose filters, Search, `Calendar View`, `+ Add Vehicle` (`NewVehicleModal`), `Edit Deal`, `Confirm Hit`, `Record Miss`, `Revert Hit`, `Issue Policy`, `Amend Plate`, `Show Superseded`, `Timeline Drawer` (source PDFs & generated quotes), `Export CSV`, `Delete` (to Trash) | `ledger_query_service.py`, `insurance_tenure_service.py`, `vehicle_plate_amendment_service.py` |
| **Client Records, Companies, Subagents** | Search (New + Old BRN), `Saved Views` (save/delete), `Bulk Archive`, `Export Excel/CSV`, `+ Create Company Fleet`, `Assign Vehicle`, `+ Create Subagent` | `client_dossier_service.py`, `subagent_service.py`, `tenures` |
| **Studio & Extraction** (`/builder/*`, `/extraction/*`) | Company create/edit/logo upload, Benefit create/edit/retire, Condition & Bundle Tier create/edit, Publish catalog revision, Alias add/edit/delete, Road Tax test calculator, Template editor & Publish | `catalogs.py`, `templates.py`, `system.py` -> all future uploads & renders |
| **Copilot, Brain, Inbox, Trash, Settings** | Copilot prompt submit (SSE streaming), Web Search toggle, `Inspect UI` element picker, Brain Memories & Skills CRUD (`/ai-context`, `/copilot/memories`, `/copilot/skills`), Multi-format artifact preview/download, Universal Plan Mode side-by-side checkboxes (`Approve Selected` / `Reject Plan`), Inbox mark read / mark all read, Trash `Restore` / `Permanent Delete`, AI Engine Swiss Telemetry & Call Ledger (`/settings/gemini/timeseries` `10s/1m/1h/1d7/1d28/1w90`, `/settings/gemini/call-logs` server pagination + migration `130` `job_id`/`upload_run_id`/`filename`/`session_id` links, `/settings/gemini/analytics` period-scaled RPD parity, key/model modals), System Checks run | `copilot.py`, `copilot_agent_service.py`, `copilot_brain_service.py`, `copilot_sandbox_service.py`, `copilot_plan_service.py`, `trash_service.py`, `ai_fleet_gateway.py`, `gemini_account_service.py`, `system_checks.py` |
| **Auth Gate, Google OAuth, 2m Outlook OTP & MapLibre/OpenFreeMap SOC** (`/`, `/login`, `/login/verify-otp`, `/settings/users`, `/settings/security`) | Public Restricted Gate (`risklocker.com` / `track.risklocker.com`), Live GPS permission (high-accuracy + Wi-Fi/IP fallback) -> Google OAuth PKCE+JWKS -> 8-digit 2m Outlook OTP (`GET /api/auth/otp/status` preflight, whitespace-safe paste, 3 attempts, zero resend; expired unsubmitted OTP swept for single attempt alert) -> 12h–72h single-session across all desktop/mobile browsers (stale session cookie cleared on init/callback, `Origin`/`Sec-Fetch-Site`/`Referer` cross-browser guard, Client-Hint-independent `transport_fingerprint`; `dev > admin > staff`, `system@risklocker.com` -> Sadik) + ThreatShield `/wp-admin` honeypot/WAF + O(1) `BanCache` + MapLibre GL (`OpenFreeMap` + `Esri Hybrid Satellite` + `/security/map/search` Geoapify/Photon) & reverse-geocoded `gps_address` SOC | `google_oauth_service.py`, `otp_service.py`, `http_security.py`, `security_telemetry_service.py`, `reverse_geocoding_service.py`, `security_policy_service.py`, `security_ban_service.py`, `threat_shield.py`, `security_notification_service.py`, `SocMapCanvas.tsx` |
| **Multi-Portal Hub, Per-Portal RBAC, Backups & Non-Motor Workspace** (`/hub`, `/non-motor`, `/non-motor/sessions/[id]`, `/settings/users`, `/settings/backups`, `/settings/ai-engine`) | Portal Hub launcher, header Portal Switcher (`Motor` / `Non-Motor`), per-portal access dropdowns (`admin` / `staff` / `none` hidden), portal-scoped Live Staff Follow badges, automated OneDrive backup & Staging status (`Run Backup Now`), AI Engine `non_motor_only` key scope selector, and Non-Motor Sessions + 3-column PDF upload/extraction/inspector | `rbac.py`, `non_motor/router.py`, `non_motor/service.py`, `non_motor/extraction.py`, `non_motor/db.py`, `ai_fleet_gateway.py`, `backup_status_service.py`, `realtime_hub.py`, `AdminFollowProvider.tsx`, `app-shell.tsx` |
