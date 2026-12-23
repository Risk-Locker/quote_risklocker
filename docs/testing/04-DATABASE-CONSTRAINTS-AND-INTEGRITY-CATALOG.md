# RiskLocker Database Constraints, Triggers & Integrity Audit Catalog

> [!IMPORTANT]
> **Cloned DB Safety Rule:** Every database constraint test in this catalog MUST run strictly on a **dedicated, isolated local clone of the current production PostgreSQL database** (wrapped in test transactions/savepoints or isolated test records) — **never** on live production.
>
> **Living-Sync Rule:** Whenever any SQL migration is added under `migrations/` or any model is changed in `backend/app/models/tables.py`, update this catalog immediately.

---

## 1. Verified Schema Inventory (Baseline: 119 Migrations `001`–`119`)
> Latest repair migration [119_customer_identity_dual_brn_repair.sql](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/migrations/119_customer_identity_dual_brn_repair.sql) idempotently repairs verified dual-BRN accounts (`RAMACON`, `INNOVEX`, `MARKETMATE`, `TOP OCEAN MARITIME`), entity classifications (`CASACITI`, `SUN WAH`, `LITTLE FAIRY EVENT`), duplicate `PENDING` merge (`GINHUA`), restored individual NRICs (`CHEONG SEK MUN`, `CHUA TECK HOCK`, `YONG SAY YOON`), `PGR9641` DOB `issue_date` pollution, legacy placeholder cleanup (`NEW QUOTATION INTAKE`, `ISSUED DATE`, `SSSS`), `BNQ1379` / `MRT` session ownership links, and stray duplicate Cover Note demotion on `JNW8773`/`JVP80`/`JRN47` using `NOT EXISTS` uniqueness guards without deleting any real vehicles or files.

- **ORM Tables:** `95` tables defined in `backend/app/models/tables.py`
- **Foreign Keys:** `185` foreign key links (`150` with explicit `ondelete` `CASCADE`/`SET NULL`/`RESTRICT`, plus `35` default `NO ACTION`/`RESTRICT` links)
- **Unique Rules:** `23` named `UniqueConstraint` rules + `23` column-level `unique=True` constraints + `5` SQL unique indexes (`migrations/`)
- **Check Constraints:** `8` SQL `CHECK` constraints (`migrations/`)
- **Immutability Triggers:** `8` SQL triggers (`migrations/024_v7_business_catalog.sql`, `migrations/026_v7_templates_jobs_render.sql`, `migrations/077_restore_immutability_and_ledger_schema.sql`)
- **Monetary Precision Columns:** `Numeric(12,2)` / `Numeric(10,2)` / `Numeric(5,2)` / `Numeric(8,4)` across financial & rating tables (zero `Float` money columns — the only `Float` columns in `tables.py` are Unix epoch timestamps on `ai_fleet_lanes`)

---

## 2. Unique & Partial Unique Constraints (Duplicate Prevention)

| Table | Constraint / Index Name | Columns / Scope | Plain-English Trigger | Expected Safe Behavior & Fix Pattern |
| :--- | :--- | :--- | :--- | :--- |
| `users` | `users_email_key` (`unique=True`) | `email` | Creating/inviting two staff accounts with the same email | Catch cleanly (`409` friendly message), never `500 IntegrityError` |
| `auth_sessions` | `auth_sessions_token_hash_key` | `token_hash` | Session token hash collision on login | Regenerate CSPRNG token on rare collision |
| `customer_accounts` | `uq_customer_id_number` (`059`) | `id_number` | Two customer accounts created with same NRIC or BRN (or Old vs New BRN split) | Lookup by BOTH `id_number`, `new_brn`, `old_brn` before insert; merge/link to existing account instead of blind insert |
| `sessions` | `sessions_uploaded_file_id_key`, `sessions_draft_id_key` | `uploaded_file_id`, `draft_id` | Re-running upload worker creating a second session for same file/draft | Check existing session by `uploaded_file_id` first (idempotent resume) |
| `extraction_records`, `quotation_drafts` | `unique=True` | `uploaded_file_id` | Parallel/retried extraction job inserting duplicate draft for same upload | Lock or upsert by `uploaded_file_id` cleanly |
| `generated_pdf_versions` | `uq_generated_pdf_draft_version` | `(draft_id, version_number)` | Two concurrent PDF jobs generating the same version number | Acquire `with_for_update()` lock on `QuotationDraft` before `MAX(version_number) + 1` (implemented in `backend/app/workers/render_worker.py`) |
| `generated_pdf_versions`, `jobs`, `catalog_imports`, `journal_entries` | `uq_generated_pdf_draft_idempotency`, `uq_job_type_idempotency`, `idempotency_key` | `(draft_id, idempotency_key)`, `(job_type, idempotency_key)`, `idempotency_key` | Double-clicking `Generate PDF` / `Upload` / `Post Invoice` | Use advisory transaction lock + return existing job/version instead of failing |
| `render_snapshots` | `render_snapshots_context_hash_key` | `context_hash` | Two simultaneous preview/PDF requests for identical snapshot hash | Query existing snapshot by `context_hash` and handle race `IntegrityError` via savepoint |
| `insurance_companies`, `company_aliases` | `slug` (`unique=True`), `uq_company_alias_normalized` | `slug`, `normalized_alias` | Adding an insurer alias already claimed by another company | Check `normalized_alias` before insert and return clear `409` validation error |
| `insurance_products`, `insurance_product_tiers` | `uq_product_company_key`, `uq_product_tier_key` | `(company_id, product_key)`, `(product_id, tier_key)` | Creating duplicate product/tier keys under one insurer | Validate uniqueness in service layer with friendly UI message |
| `benefit_concepts`, `segments`, `vehicle_categories`, `vehicle_subcategories`, `coverage_types`, `benefit_facets` | `concept_key`, `segment_key`, `category_key`, `uq_vehicle_subcategory_key`, `coverage_key`, `uq_benefit_facet_key` | Key columns | Adding a new benefit/category with an existing key | Auto-slugify uniquely or reject duplicate key with `409` before flush |
| `benefit_catalogs`, `benefit_catalog_revisions`, `catalog_offerings`, `benefit_relations`, `benefit_packages`, `benefit_package_plans`, `benefit_package_plan_items` | `uq_catalog_context`, `uq_catalog_revision`, `uq_catalog_offering_key`, `uq_benefit_relation`, `uq_benefit_package_key`, `uq_benefit_package_plan_key`, `uq_benefit_package_plan_item` | Catalog hierarchy keys | Adding same benefit twice to a catalog/plan, creating duplicate draft revision numbers, or duplicating a relation | Guard in `catalog_lifecycle_service.py` / `benefit_setup_service.py` with `with_for_update()` on parent catalog |
| `company_benefit_configs`, `company_benefit_bundle_tiers`, `global_benefit_profile_assets` | `uq_company_profile_concept_config`, `uq_company_benefit_bundle_tier_key`, `uq_global_benefit_profile_concept_asset` | Config/tier/asset composite keys | Concurrent saves or adding duplicate bundle tier key / concept icon | Use upsert (`ON CONFLICT` or select-then-update under lock) |
| `benefit_profiles`, `company_benefit_profiles`, `global_benefit_profiles`, `benefit_card_presets` | `uq_single_active_benefit_profile` (`045`), `uq_company_active_profile` (`044`), `uq_single_active_global_benefit_profile` (`047`), `uq_single_default_benefit_card_preset` (`048`) | Partial unique index `WHERE is_active = true` / `is_default = true` | Activating a new Benefit Profile, Visual Profile, or Default Preset before deactivating the old one | Deactivate old active row + `db.flush()` **before** inserting/activating the new row in the same transaction |
| `extraction_benefit_lines`, `draft_source_line_decisions`, `draft_benefit_selections` | `uq_extraction_benefit_line`, `uq_draft_source_line_decision`, `uq_draft_benefit_selection_key` | Line & selection keys | Re-Detect / Re-Extract creating duplicate selection keys or source line decisions | Upsert/replace by `selection_key` cleanly inside `SAVEPOINT` during Re-Detect |
| `template_page_profiles`, `template_revisions`, `output_template_configs` | `profile_key`, `uq_template_revision` | `(template_id, revision_number)` | Concurrent template publish racing on `revision_number` | Lock parent template row before allocating `MAX(revision_number) + 1` |
| `record_saved_views`, `vehicle_brands`, `field_aliases`, `business_assets`, `ledger_accounts`, `ledger_invoices`, `client_records` | `uq_record_saved_view_owner_name`, `name`, `field_name`, `asset_key`, `code`, `invoice_no`, `insurer_no` | Unique columns | Saving two views with the same name or duplicating brand/field alias | Show inline duplicate-name error (`409`) without crashing |
| **GAP TO AUDIT:** `insurance_tenures` | *(Verify active overlap guard)* | `(tracked_vehicle_id, coverage_start_date, coverage_end_date)` when `stage = 'Close - Win'` and `deleted_at IS NULL` | Re-uploading the same Cover Note creates two active `Close - Win` tenures for the exact same dates (QA Defect #1) | Deduplicate / attach Cover Note to existing `Close - Win` tenure (or add partial unique guard after historical cleanup) |

---

## 3. Check Constraints & Valid State Rules (`migrations/`)

| Table | Constraint Name | Allowed Values / Rule | Plain-English Failure Risk & Fix Pattern |
| :--- | :--- | :--- | :--- |
| `users` | `users_role_check` (`011`) | `role IN ('super_admin', 'admin', 'staff', 'dev')` | Reject invalid role string at Pydantic schema boundary (`422`) |
| `catalog_offerings` | `catalog_offerings_offering_kind_check` (`032`) | `'base'`, `'upgrade'`, `'optional'`, `'package_component'` | Ensure Studio offering creation validates `offering_kind` cleanly |
| `catalog_offerings` | `catalog_offerings_applies_check` (`033`) | Both `applies_to_type` & `applies_to_id` NULL, or both non-NULL | Never set only half of the `applies_to_*` pair |
| `jobs` | `jobs_state_check` (`094`) | `'queued'`, `'processing'`, `'paused_quota'`, `'paused_user'`, `'completed'`, `'failed'`, `'cancelled'` | Worker quota pause/resume must only write allowed state literals |
| `customer_accounts`, `tracked_vehicles`, `insurance_tenures` | `chk_*_subagent_mode` (`101`, `131`) | `subagent_mode IN ('unassigned', 'subagent', 'individual', 'corporate')` | Normalize blank/null/alias subagent mode to valid literal before flush |
| `tracked_vehicles` | `chk_tracked_vehicles_vehicle_no_alnum`, `chk_tracked_vehicles_chassis_no_alnum` (`103`) | Uppercase alphanumeric `^[A-Z0-9]+$` (or `NULL` for unplated `vehicle_no`) | Always strip spaces/hyphens/punctuation and uppercase (`normalize_plate`, `normalize_chassis_strict`) before writing to `tracked_vehicles` — raw `"ABC 1234"` with a space will trigger a Postgres `CheckViolation`! |

---

## 4. Immutability Triggers (Protected Historical Revisions & Ledger Entries)

| Migration | Trigger / Function | Protected Tables | What Happens on Violation & Safe Alternative |
| :--- | :--- | :--- | :--- |
| `024_v7_business_catalog.sql` | `benefit_catalog_revision_immutable`, `catalog_offering_immutable`, `benefit_relation_immutable`, `benefit_package_immutable` | Published `benefit_catalog_revisions` and their offerings, relations & packages | Once a catalog revision is `published`, SQL triggers **block** any `UPDATE`/`DELETE`. Studio edits MUST clone into a new `draft` revision and publish it. |
| `026` & `077` | `template_revision_immutable`, `trg_template_revisions_immutability` | Published `template_revisions` | Editing a published template MUST create a new draft revision; never mutate a published `TemplateRevision` row in place. |
| `077` | `trg_prevent_posted_journal_mutation`, `trg_prevent_journal_line_mutation`, `verify_journal_entry_balanced` | `journal_entries`, `journal_lines` | Posted financial journal entries are strictly append-only (`DEBIT == CREDIT`); corrections MUST insert a new reversing journal entry (`reverses_entry_id`). |

---

## 5. Foreign Keys, Parent-Before-Child Flush Order & Orphan Integrity

1. **Worker Flush Ordering (`extraction_worker.py`, `render_worker.py`):**
   - Creating a new `TrackedVehicle`, `CustomerAccount`, `InsuranceTenure`, `UploadedFile`, `QuotationDraft`, or `Session` in one transaction requires calling `db.flush()` on parent rows before referencing their IDs in child rows (e.g., `Session.tenure_id`, `AiVerificationFinding`, `TenureComparisonEntry`). Missing `db.flush()` causes `ForeignKeyViolation`.
2. **Restrictive (`RESTRICT`) Delete Protections:**
   - `catalog_offerings.concept_id -> benefit_concepts.id` (`RESTRICT`), `benefit_package_plan_items.offering_id -> catalog_offerings.id` (`RESTRICT`), `global_benefit_profile_assets.asset_id -> business_assets.id` (`RESTRICT`), `render_snapshots` -> revisions (`RESTRICT`), `ledger_invoices` / `journal_entries` -> `insurance_tenures.id` (`RESTRICT`).
   - **Rule:** Never hard-delete referenced concepts, offerings, assets, revisions, or tenures with posted invoices; use soft-delete (`deleted_at`) or retirement status (`retired`/`archived`).
3. **Orphan Asset Reference Audit:**
   - Periodically verify that every `logo_asset_id`, `default_asset_id`, and `template.assets` UUID resolves to an existing `business_assets` or `template_assets` row (zero `404 /api/business/assets/<uuid>/content` errors).

---

## 6. Money Precision & JSONB Mutation Rules

- **All Monetary Columns Must Be `Numeric` (`Decimal` in Python):** Check `insurance_tenures`, `tenure_comparison_entries`, `ledger_invoices`, `journal_lines`, `subagents`, `person_in_charge`, `coverage_types`, `road_tax_rules`, `windscreen_price_catalog`. Never introduce `Float` money columns or Python `float(...)` math.
- **JSONB Persistence Rule:** Whenever mutating JSON/JSONB columns (`quotation_drafts.fields`, `scalar_decisions`, `display_options`, `insurance_tenures.comparison_addon_config`, `tenure_comparison_entries.selected_bundle`, `tenure_comparison_entries.extra_addons`, `tenure_comparison_entries.manual_overrides`, `tenure_comparison_entries.review_flags`, `insurance_tenures.stage_history`, `benefit_concepts.*`), services MUST call `flag_modified(obj, "<col>")` AND `db.commit()` before returning; otherwise updates silently vanish after the request ends.

---

## 7. Automated DB Constraint Test Protocol (For Every Audit Run)

Every audit run executes a dedicated isolated constraint suite against the **cloned local DB** (never production) inside savepoints/test fixtures:
1. Run `.\.venv\Scripts\python.exe -m pytest -q tests/security/test_postgres_schema_contracts.py` against the local cloned Postgres URL (`RL_TEST_POSTGRES_URL`).
2. Verify **0** orphaned foreign keys, **0** missing/broken asset UUIDs, **0** duplicate active profiles/presets, **0** non-alphanumeric plate/chassis rows in `tracked_vehicles`, **0** unbalanced journal entries, and **0** overlapping active `Close - Win` tenures for the same vehicle + coverage period.
3. Deliberately test constraint edge cases (whitespace in plate/chassis, duplicate BRN / Old-vs-New BRN, concurrent PDF version generation, editing published catalog/template revision, posted journal mutation attempt) and confirm the app returns clean `409`/`422` user errors or safe new revisions — **never** unhandled `500 IntegrityError`.


## Migration 120 Enterprise Auth & SOC Catalog (`migrations/120_enterprise_auth_soc_and_policies.sql`)
- `public.users`: upgraded in-place with zero row deletions (`role IN ('dev', 'admin', 'staff')`, `system@risklocker.com` updated to `name = 'Sadik'`, `role = 'dev'`), plus partial unique indexes `uq_users_google_email_lower`, `uq_users_google_sub`, and `uq_users_active_otp_email_lower`.
- `public.security_policies`: singleton (`id = 1`) DB-driven configuration for `auth_mode` (`transition` / `google_otp_only`), live GPS policy, OTP length/TTL/attempts, 12h session bounds & single-session cap, IP/device drift auto-revoke, unauthorized Google/IP auto-ban, geofence circle, bot-trap auto-ban, retention/PDPA windows, and `trusted_ips_json`.
- `public.auth_oauth_challenges` & `public.auth_otp_challenges`: single-use hashed challenges with HKDF-Fernet encrypted PKCE `code_verifier`, binding cookie hash, attempt cap (`<= 3`), and 60s expiry.
- `public.security_bans` & `public.security_threat_events`: O(1) RAM `BanCache` backing store + bounded `ThreatAggregator` telemetry (RLS enabled, `REVOKE ALL ON ... FROM anon, authenticated`).

## Migration 122 Reverse-Geocoded GPS Address & Abandoned OTP Alerts (`migrations/122_security_gps_address_otp_alerts_and_legacy_cleanup.sql`)
- `public.auth_sessions`, `public.auth_otp_challenges`, `public.security_threat_events`: added `gps_address VARCHAR(320)` for reverse-geocoded street addresses; `public.auth_otp_challenges` also adds `attempt_alert_sent_at TIMESTAMPTZ` plus partial index `idx_otp_challenges_pending_attempt_alert (expires_at) WHERE consumed_at IS NULL AND attempt_alert_sent_at IS NULL` for idempotent multi-worker abandoned-OTP alerting.
- `public.geo_address_cache`: 4-decimal (~11m) coordinate-to-address cache (`coord_key` PK, `Numeric(9,6)` lat/lng, `formatted_address`, `area`, `city`, `state`, `postcode`, `country`, `provider`, `fetched_at`) with RLS enabled and `REVOKE ALL ON TABLE public.geo_address_cache FROM anon, authenticated`.
- **Legacy pre-GPS cleanup:** Deletes only non-active (`revoked_at IS NOT NULL OR absolute_expires_at <= NOW() OR idle_expires_at <= NOW()`) legacy `auth_sessions` where `browser_geo_lat IS NULL` (preserves all `users` and active/GPS-verified sessions; `audit_events.session_id` uses `ON DELETE SET NULL`).

## Migration 123 Copilot Persistent Brain & Universal Plan Mode (`migrations/123_copilot_brain_memory_skills_and_plans.sql`)
- `public.copilot_memories`, `public.copilot_skills`, `public.copilot_action_plans`: persistent user/global memories, reusable workflow skills, and interactive side-by-side plan approval state (cascade/set-null FKs to `users` and `copilot_threads`, RLS enabled, `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`).

## Migration 124 Multi-Portal RBAC & Isolated Non-Motor DB (`migrations/124_portal_rbac_and_platform_separation.sql` & `migrations_non_motor/001_non_motor_bootstrap.sql`)
- `public.user_portal_roles` (Primary DB): `uq_user_portal_roles_user_portal (user_id, portal_key)`, `portal_key IN ('motor', 'non_motor')`, `portal_role IN ('none', 'staff', 'admin')`, `ON DELETE CASCADE` to `public.users(id)`, RLS enabled, `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`.
- `rl_nonmotor.public.non_motor_portal_meta` (Isolated Non-Motor DB, role `rl_nonmotor_app` denied `CONNECT` on `postgres`): singleton (`id = 1`) bootstrap table with independent `schema_migrations` ledger (`MIGRATION_LOCK_KEY_NON_MOTOR = 7621326745`).

## Migration 126 Vehicle Ownership & Zero-Percentage WOB/Towing Cleanup (`migrations/126_vehicle_ownership_and_wob_towing_cleanup.sql`)
- `public.tracked_vehicles`: added `ownership_type VARCHAR(20) DEFAULT NULL` with `chk_tracked_vehicles_ownership_type CHECK (ownership_type IS NULL OR ownership_type IN ('Private', 'Company'))`, repairing misclassified motorcycles-as-Lorry (`\y` PostgreSQL boundaries) before backfilling `ownership_type`.
- `public.tenure_comparison_entries`: updated `towing_limit` default from `'Unlimited'` to `'Not Included'`; normalized legacy `%` `betterment_display` strings to `'Yes'` / `'No'` / `'Not Applicable'` and cleared `betterment_rate = NULL`; set non-overridden Motorcycle/Lorry rows to `towing_limit = 'Not Included'`, `towing_km = 'Not Included'`, and Motorcycle/Lorry/TPO/TPFT rows to `betterment_display = 'Not Applicable'`.

## Migration 127 Duplicate Dual-BRN Corporate Merge & Audit Cleanup (`migrations/127_merge_duplicate_dual_brn_and_audit_cleanup.sql`)
- `public.customer_accounts`: idempotently merges duplicate corporate rows sharing the same canonical company match key where BRNs are complementary Old<->New SSM halves or `PENDING-%`/`AUTO-%`/`TEMP-%` placeholders (never merging conflicting same-format BRNs), re-pointing all 6 FK references (`insurance_tenures.customer_id`, `tracked_vehicles.customer_id`, `sessions.customer_id`, `vehicle_ownerships.customer_id`, `ai_verification_findings.customer_id`, `ai_verification_findings.candidate_customer_id`), releasing unique indexes (`new_brn = NULL`, `old_brn = NULL`, `id_number = 'MERGED-' || id`) before delete, and preserving `subagent_id`, `&` display names, and aliases.
- `public.ai_verification_findings`: auto-resolves obsolete `duplicate_company_candidate` findings lacking two distinct peer accounts, false `historical_audit` `plate_mismatch` findings whose tenure plate exists in `vehicle_plate_history` for the linked `tracked_vehicle_id`, and (Block 4) open `upload_gate` `company_name_mismatch`/`plate_mismatch` findings whose `tenure_id` differs from the linked `sessions.tenure_id` (`resolution_action = 'reassigned_ledger'`).
- `public.insurance_tenures` (Block 5): backfills projected next-year child tenures (`customer_id IS NULL` and `customer_name` blank or `'Valued Client'`) with their parent tenure's `customer_id` and non-placeholder `customer_name`.

## Migration 128 Dedicated Non-Motor Gemini API Key Scope (`migrations/128_non_motor_gemini_key_scope.sql`)
- `public.app_settings` (`gemini_key_workload_scopes`, `gemini_manual_api_keys`): idempotently assigns 1 existing active non-copilot Gemini API key to `workload_scope = 'non_motor_only'` (no-op if a `non_motor_only` key already exists or on empty/CI DBs with no keys), reserving it exclusively for Non-Motor extraction in `ai_fleet_gateway.py`.

## Migration 129 DB-Driven Extra Add-ons & Per-Insurer Bundle Selection (`migrations/129_comparison_extra_addons_and_bundles.sql`)
- `public.insurance_tenures`: added `comparison_addon_config JSONB NOT NULL DEFAULT '{}'::jsonb` storing per-tenure pinned row visibility (`pinned_keys`, `hidden_keys`), `show_bundle_row`, and tenure-scoped `custom_addons` definitions.
- `public.tenure_comparison_entries`: added `selected_bundle JSONB DEFAULT NULL` storing the active insurer `CompanyBenefitBundle` / tier selection (`bundle_code`, `bundle_label`, `tier_code`, `tier_label`, `bundle_id`, `tier_id`); mutations MUST call `flag_modified(...)`.

## Migration 130 Gemini Call Log Job Traceability (`migrations/130_gemini_call_log_job_traceability.sql`)
- `public.gemini_api_call_logs`: added nullable traceability columns `job_id UUID`, `upload_run_id UUID`, `filename VARCHAR(255)`, and `session_id UUID`, plus partial/composite indexes `ix_gemini_call_logs_job_id` (`WHERE job_id IS NOT NULL`) and `ix_gemini_call_logs_status_created` (`is_success, created_at DESC`) for AI Fleet call-to-extraction drill-down.

## Non-Motor Migration 002 Sessions & 3-Slot Documents (`migrations_non_motor/002_non_motor_sessions_and_documents.sql`)
- `rl_nonmotor.public.nm_sessions`: lightweight comparison sessions (`status IN ('draft', 'in_progress', 'completed', 'archived')`, soft-delete `deleted_at`, partial index `idx_nm_sessions_active_updated`, RLS enabled, `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`).
- `rl_nonmotor.public.nm_session_documents`: 3-slot PDF documents (`slot IN ('existing_policy', 'renewal_quotation', 'renewal_policy')`, `extraction_status IN ('uploaded', 'extracting', 'ready', 'failed')`, JSONB `extracted_payload` & `extraction_meta`, partial unique index `uq_nm_session_documents_active_slot (session_id, slot) WHERE deleted_at IS NULL`, FK `ON DELETE CASCADE` to `nm_sessions`, RLS enabled, `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`).

## Non-Motor Migration 003 AI Semantic Comparison & Session Chat (`migrations_non_motor/003_non_motor_ai_comparison_and_chat.sql`)
- `rl_nonmotor.public.nm_sessions`: added `comparison_status IN ('idle', 'running', 'ready', 'failed')`, `comparison_error`, `comparison_payload` JSONB, and `comparison_meta` JSONB.
- `rl_nonmotor.public.nm_session_messages`: persisted session-grounded Q&A (`role IN ('user', 'assistant')`, `citations` JSONB, FK `ON DELETE CASCADE` to `nm_sessions`, index `idx_nm_session_messages_session_created`, RLS enabled, `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`).

## Migration 131 Ledger Quote Assignments, Activity Change Log & 3-Channel Support (`migrations/131_ledger_tasks_audit_and_channels.sql`)
- **Updated Check Constraints:** `chk_customer_accounts_subagent_mode`, `chk_tracked_vehicles_subagent_mode`, `chk_insurance_tenures_subagent_mode` widened to `subagent_mode IN ('unassigned', 'subagent', 'individual', 'corporate')`.
- **Extended Columns:** `public.tenure_comparison_entries.basic_premium NUMERIC(12,2)` (strict pre-NCD Basic Premium/Contribution snapshot); `public.insurance_tenures.last_edited_by_id UUID` (`ON DELETE SET NULL`) & `last_edited_at TIMESTAMPTZ`.
- **New Tables (all RLS enabled / `REVOKE ALL` on `anon, authenticated`):**
  - `public.insurer_staff_assignments`: default staff PIC per `company_id` (`uq_insurer_staff_assignment_company`).
  - `public.quote_task_templates`: forward-only Admin template matrix by `scenario IN ('renewal', 'new')` × `vehicle_bucket IN ('private_car', 'private_motor', 'commercial')` × `company_id` (`uq_quote_task_template`).
  - `public.tenure_quote_tasks`: materialized per-tenure insurer checklist (`status IN ('pending', 'uploaded', 'skipped')`, `source IN ('template', 'custom')`, `uq_tenure_quote_task`).
  - `public.workspace_change_logs`: noise-free serious net field edit audit log (`target_type`, `field_key`, `before_value`, `after_value`, flip-flop cancellation + 5m coalescing in `activity_change_log_service.py`).

## Migration 132 & 133 Date-Window Rules, RLS Hardening & `basic_premium` Backfill (`migrations/132_*.sql`, `migrations/133_rls_hardening_and_basic_premium_backfill.sql`)
- **Migration 132 Tables:** Added `public.quote_template_windows` (`chk_qtw_date_range`) and `public.quote_special_account_rules` (`uq_quote_task_templates_window_scenario_bucket`), plus expanded `tenure_quote_tasks` statuses/sources (`seeded`, `checked`, `policy_issued`).
- **Migration 133 Security & Performance Hardening:**
  - Enforced `ENABLE ROW LEVEL SECURITY` and `REVOKE ALL PRIVILEGES ... FROM anon, authenticated` on all 6 tables introduced in Migrations 131 & 132 (`insurer_staff_assignments`, `quote_special_account_rules`, `quote_task_templates`, `quote_template_windows`, `tenure_quote_tasks`, `workspace_change_logs`), verified by `test_migration_133_rls_and_basic_premium_contract`.
  - Executed 2-pass idempotent SQL backfill for NULL `tenure_comparison_entries.basic_premium` from `quotation_drafts.fields` / `sum_insured * rate_percentage / 100`, hardened with `jsonb_typeof(d.fields::jsonb) = 'object'` and bounded regex `CASE` parsing (`< 100,000,000`) to prevent PostgreSQL planner predicate-reordering or `numeric(12,2)` overflow.
  - Added hot-path indexes `ix_tenure_comp_tenure_hidden`, `ix_sessions_is_test_created`, `ix_sessions_tenure_status`, and partial index `ix_tenures_open_start_date`.
  - **ORM PostgreSQL UUID Safety Guards:** `AuditEvent` enforces `@validates("entity_id")` (coercing non-UUID settings keys to `None`, while settings routers record `setting_key` inside `details` via `record_audit_event()`), and `ledger_query_service.py` validates UUID syntax on `subagent_filter` and `tenure_ids` filters (returning `false()` instead of `InvalidTextRepresentation`).

## Migration 134 Per-Quotation Checked Tracking & Task Assignment Override (`migrations/134_per_quotation_checked_and_task_override.sql`)
- `public.sessions`: added `checked_at TIMESTAMPTZ`, `checked_by_id UUID` (`ON DELETE SET NULL`), and partial index `ix_sessions_checked_at` (`WHERE checked_at IS NOT NULL`), plus idempotent backfill from `insurance_tenures.checked_session_id`.
- `public.tenure_quote_tasks`: added `checked_at TIMESTAMPTZ`, `checked_by_id UUID` (`ON DELETE SET NULL`), and `assignment_overridden BOOLEAN NOT NULL DEFAULT FALSE` so explicit manual staff reassignment or `Unassigned` (`NULL`) persists without snapping back to `insurer_staff_assignments`.

## Migration 135 Portal-Scoped Notifications (`migrations/135_notification_portal_scope.sql`)
- `public.notifications`: added `portal VARCHAR(24) NOT NULL DEFAULT 'platform'` with `notifications_portal_check` (`portal IN ('platform', 'motor', 'non_motor')`) and composite index `idx_notifications_recipient_portal_created` (`recipient_id, portal, created_at DESC`) for `/api/notifications?portal=...` filtering.

## Migration 137 Manual Advisory Recommended Sum Insured (`migrations/137_manual_recommended_sum_insured.sql`)
- `public.insurance_tenures`: added `manual_recommended_si_single NUMERIC(12,2) NULL` (with `chk_insurance_tenures_manual_rec_si_single_nonneg CHECK (manual_recommended_si_single IS NULL OR manual_recommended_si_single >= 0)`) for commercial vehicles (`Lorry`/`EVCommercial`) and `manual_recommended_si_by_insurer JSONB NOT NULL DEFAULT '{}'::jsonb` keyed by `insurance_companies.id` UUID for non-commercial vehicles. Legacy `recommended_sum_insured_json` remains untouched for internal metadata (`_ledger_source`, `_sync_warnings`, `current_ncd`).

## Migration 139 Per-Quote Insurer Logo Override (`migrations/139_quote_insurer_logo_override.sql`)
- `public.tenure_comparison_entries`: added nullable `logo_override JSONB NULL` storing per-quote insurer logo overrides (`NULL` default Studio, `{"mode":"asset","asset_id":"<uuid>","source":"studio|upload","label":"..."}`, or `{"mode":"text","text":"..."}`); mutations MUST call `flag_modified(...)` and sync to linked `QuotationDraft.display_options["insurer_logo_override"]` + bump `draft.revision`.
- `public.business_assets`: widened `business_assets_asset_kind_check` to permit `'quote_custom_logo'` (plus `'template_background'`, `'decorative'`) so quote-scoped custom logo uploads store separately in Supabase Storage (`assets/quote_custom_logos/...`) without appearing in Studio Asset Library or Studio Company Logo lists.

## Migration 140 Insurer Remarks & Road Tax Corruption Repair (`migrations/140_insurer_remarks_and_road_tax_repair.sql`)
- `public.tenure_quote_tasks`: added nullable `remark TEXT`, `remark_updated_by_id UUID` (`ON DELETE SET NULL`), and `remark_updated_at TIMESTAMPTZ` for pre-upload / pending insurer remarks (preserved across PDF uploads and `is_untouched_empty_template` pruning).
- `public.tenure_comparison_entries`: added nullable `insurer_remark TEXT`, `insurer_remark_updated_by_id UUID` (`ON DELETE SET NULL`), and `insurer_remark_updated_at TIMESTAMPTZ` mirrored with `tenure_quote_tasks.remark` by `company_id` and directly backing unlisted (`company_id IS NULL`) comparison entries.
- **Idempotent Data Repair:** Corrected confirmed substring-EV road tax corruption (`JNG7817` Proton Exora `1597 CC`: `38095.00 -> 120.00`, `JQG888` Chevrolet Colorado `2776 CC`: `85295.00 -> 1281.60`) and reset active `KG`/`TON` commercial heavy tenures with `road_tax > 5000.00` to `0.00` (`include_road_tax = FALSE`, `include_runner_fee = FALSE`). Legitimate luxury/company ICE cars untouched.

## Non-Motor Migration 004 Policy-No Ledger, Chargeable Perils & Warnings (`migrations_non_motor/004_non_motor_ledger_rules_and_verification.sql`)
- `rl_nonmotor.public.nm_sessions`: added Policy-No Ledger identity & financial columns (`existing_policy_no`, `existing_policy_no_norm`, `existing_total_sum_insured NUMERIC(14,2)`, `existing_gross_premium NUMERIC(12,2)`, `existing_total_due NUMERIC(12,2)`, renewal equivalents, `workflow_stage` check `nm_sessions_workflow_stage_check`, `previous_session_id` self-FK `ON DELETE SET NULL`), plus partial unique index `uq_nm_sessions_existing_policy_no_norm` (`WHERE deleted_at IS NULL AND existing_policy_no_norm IS NOT NULL`).
- `rl_nonmotor.public.nm_clause_rules`: `uq_nm_clause_rules_norm_code`, `charge_type IN ('chargeable', 'free', 'warranty', 'exclusion')`, seeded with 8 chargeable perils (`FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B` w/ alias `FPO12B`, `FP013`, `FEA01`).
- `rl_nonmotor.public.nm_settings` & `nm_verification_warnings`: operational JSONB settings (`renewal_thresholds`, `must_check_policy`) and non-blocking verification warnings (`severity IN ('critical', 'warning', 'info')`, `status IN ('open', 'resolved', 'dismissed')`, cascade FK to `nm_sessions`); all 3 tables have RLS enabled + `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`.

## Non-Motor Migration 005 & 006 Isolated Copilot, Cycle-Safe Uniqueness & Revisions (`migrations_non_motor/005_*.sql`, `006_*.sql`)
- `rl_nonmotor.public.nm_copilot_threads`, `nm_copilot_messages`, `nm_copilot_artifacts`, `nm_copilot_memories`, `nm_copilot_skills`: persistent Non-Motor Copilot conversations (`role IN ('user', 'assistant')`), downloadable/previewable artifacts (cascade FK to `nm_copilot_threads`), and `scope IN ('personal', 'global')` Brain items — all 5 tables enforce RLS enabled + `REVOKE ALL PRIVILEGES ... FROM anon, authenticated`.
- `migrations_non_motor/006_non_motor_revisions_and_ledger_enrichment.sql`: drops `uq_nm_sessions_existing_policy_no_norm` and creates cycle-safe `uq_nm_sessions_existing_policy_cycle (existing_policy_no_norm, COALESCE(existing_period_to, DATE '1900-01-01')) WHERE deleted_at IS NULL AND existing_policy_no_norm IS NOT NULL` + `idx_nm_sessions_previous_session_id`; adds `interested_parties` & `risk_locations_count >= 1` (`nm_sessions_risk_locations_count_check`) on `nm_sessions`, and `revision_number >= 1` (`nm_session_documents_revision_number_check`) & `delete_reason IN ('manual', 'replaced_revision', 'session_deleted', 'restored_swap')` (`nm_session_documents_delete_reason_check`) on `nm_session_documents`.


