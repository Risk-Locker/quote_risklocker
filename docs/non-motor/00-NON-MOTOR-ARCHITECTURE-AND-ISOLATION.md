# Non-Motor Portal Architecture & Motor Isolation

> **Plain-English Purpose:** The Non-Motor portal is a completely independent product workspace inside RiskLocker. It has its own isolated database (`rl_nonmotor`), its own private PDF vault (`risklocker-nonmotor-pdfs`), its own modular Vision extraction & comparison engine, its own autonomous ReAct AI Copilot, and its own dedicated AI API key scope — so Non-Motor PDFs, policies, and commercial schedules never touch or pollute Motor workflows.

---

## 1. Strict Motor ↔ Non-Motor Isolation Boundary

| Layer | Motor Portal | Non-Motor Portal | Enforcement Mechanism |
| :--- | :--- | :--- | :--- |
| **PostgreSQL Database** | Primary `postgres` DB (`migrations/`) | Isolated `rl_nonmotor` DB (`migrations_non_motor/`) | `NON_MOTOR_DATABASE_URL` + `assert_distinct_nonmotor_database` in `backend/app/non_motor/db.py` |
| **ORM & Models** | `Base` in `backend/app/models/tables.py` | `NonMotorBase` in `backend/app/non_motor/models.py` | AST import firewall in `tests/security/test_portal_isolation_boundary.py` |
| **Pure Shared Utilities** | Imports `app.shared.*` | Imports `app.shared.*` | 100% DB-free & ORM-free `backend/app/shared/` verified by `test_shared_package_has_zero_portal_or_orm_imports` |
| **PDF Storage Bucket** | Primary `SUPABASE_STORAGE_BUCKET` | Private `risklocker-nonmotor-pdfs` (`SUPABASE_NON_MOTOR_BUCKET`) | `SupabaseStorage(settings, bucket=...)` in `backend/app/storage/supabase.py` |
| **Vision Extraction** | `backend/app/extraction/` (JPJ, NCD, Windscreen, Betterment) | `backend/app/non_motor/extraction/` (Commercial Schedules, Perils, Warranties) | AST firewall blocks `backend/app/non_motor/` from importing `app.extraction` or `app.rendering` |
| **AI Fleet Quota Scope** | `extraction_only` + `all` (`purpose="extraction"`) | `non_motor_only` (`purpose="non_motor_extraction"`, `non_motor_compare`, `non_motor_copilot`) | `backend/app/services/ai_fleet_gateway.py` + `migrations/128_non_motor_gemini_key_scope.sql` |
| **Portal Access & Inbox** | `portal_roles["motor"]`, `?portal=motor` | `portal_roles["non_motor"]`, `?portal=non_motor` | `require_nonmotor_portal_user`, `migrations/135_notification_portal_scope.sql`, sticky `rl_active_portal` |

---

## 2. Database & Storage Design (`rl_nonmotor` + Primary Notification Scope)

- `migrations_non_motor/001_non_motor_bootstrap.sql`: Creates `non_motor_portal_meta` singleton row and locks down `anon`/`authenticated` Data API privileges.
- `migrations_non_motor/002_non_motor_sessions_and_documents.sql`:
  - `nm_sessions`: Policy-No-anchored renewal sessions (`id`, `title`, `policy_class`, `notes`, `status`, `created_by_*`, `deleted_at`).
  - `nm_session_documents`: Stores up to 3 active slots per session (`existing_policy`, `renewal_quotation`, `renewal_policy`) enforced by partial unique index `uq_nm_session_documents_active_slot (session_id, slot) WHERE deleted_at IS NULL`.
- `migrations_non_motor/003_non_motor_ai_comparison_and_chat.sql`:
  - Adds `comparison_status`, `comparison_error`, `comparison_payload` JSONB, and `comparison_meta` JSONB to `nm_sessions`.
- `migrations_non_motor/004_non_motor_ledger_rules_and_verification.sql`:
  - Adds typed Policy-No Ledger identity & financial columns (`existing_policy_no`, `existing_policy_no_norm`, `workflow_stage`, `mismatch_count`, `critical_alert_count`, `quote_verified_*`, `policy_verified_*`, `previous_session_id`).
  - Creates `nm_clause_rules` (seeded chargeable perils `FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B` with OCR alias `FPO12B`, `FP013`, `FEA01`), `nm_settings` (`renewal_thresholds` 90/60/30, `must_check_policy`), and `nm_verification_warnings` (`duplicate_policy_no`, `chargeable_peril_missing`, `period_gap_or_overlap`, `insured_mismatch`, `policy_vs_quote_mismatch`).
- `migrations_non_motor/005_non_motor_copilot_and_artifacts.sql`:
  - Creates isolated `nm_copilot_threads`, `nm_copilot_messages`, `nm_copilot_artifacts`, `nm_copilot_memories`, and `nm_copilot_skills`.
- `migrations_non_motor/006_non_motor_revisions_and_ledger_enrichment.sql`:
  - Replaces `uq_nm_sessions_existing_policy_no_norm` with cycle-safe `uq_nm_sessions_existing_policy_cycle (existing_policy_no_norm, COALESCE(existing_period_to, DATE '1900-01-01'))` + `idx_nm_sessions_previous_session_id` so auto-rolled next-year renewals sharing the same master policy number never collide.
  - Adds `interested_parties` & `risk_locations_count` to `nm_sessions`, and `revision_number` & `delete_reason` (`manual`, `replaced_revision`, `session_deleted`, `restored_swap`) to `nm_session_documents`.
- `migrations/135_notification_portal_scope.sql` (Primary DB):
  - Adds `notifications.portal` (`'platform' | 'motor' | 'non_motor'`) so `/api/notifications?portal=non_motor` surfaces Non-Motor + Platform alerts without leaking Motor alerts.

---

## 3. Clean Modular Architecture & Navigation

1. **3-Group Sticky Non-Motor Sidebar (`frontend/src/components/app-shell.tsx`):**
   - `NON-MOTOR OPERATIONS`: `Renewal Ledger` (`/non-motor`), `Comparison Workspace` (`/non-motor/compare`), `AI Copilot` (`/non-motor/copilot`).
   - `CONFIGURATION` (Non-Motor Admin): `Non-Motor Settings` (`/non-motor/settings` — unified `<SettingsNav />` with Perils & Clauses, Renewal Windows, AI & Brain) and `AI Fleet` (`/settings/ai-engine`).
   - `SYSTEM` (Admin): `Security Monitor` (`/settings/security`), `Inbox` (`/inbox`), `Trash` (`/non-motor/trash` — overhauled `NonMotorTrashView.tsx` with search, Deals/Manual Deletes/Replaced Revisions/Slot filters, active-slot swap restore warning, and bulk Restore / Delete Forever).
   - Sticky `rl_active_portal` in `sessionStorage` preserves the Non-Motor sidebar and portal switcher state across `/settings/security` and `/inbox`.
2. **Policy-No-Anchored Renewal Ledger (`/non-motor`) & Workspace (`/non-motor/sessions/[id]`):**
   - Ledger components (`frontend/src/components/non-motor/ledger/`): Policy-No.-anchored enterprise table with Swiss monochrome grid borders, `interested_parties`, `N sites` badge, `R2+` slot revision badges, `Next Year` rollover links, Smart Views (incl. `Not Renewing`) + 12-month Expiry Timeline + Insurer/Class/Sort filters, multi-select `LedgerBulkActionBar`, and quick PDF drop.
   - Workspace shell (`frontend/src/components/non-motor/workspace/`, `matrix/`, & `pdf-viewer/`): slim 2-row header (`NonMotorToolbar` + inline `DealProgressStepper`, `<= 125px` chrome, toolbar-docked Copilot on session pages), Golden Ratio (`61.8% : 38.2%`) docked drawer at `>= 1440px` and slide-over sheet `< 1440px`, flat single-label editorial matrix (`MatrixCoreSection` showing the 11 locked priority items + itemized properties + Chargeable/Non-Chargeable benefits + inline `p.X` citations, secondary sections collapsed by default), and CSP-safe PyMuPDF page-image + normalized bounding-box highlight viewer (`GET /non-motor/sessions/{id}/documents/{slot}/pdf/page/{page_number}` + `/pdf/locate`, smooth scroll-to-line, `Prev/Next` match cycling, `tests/non_motor/test_subgrid_alignment.mjs`).
   - 3 focused views (`frontend/src/components/non-motor/views/`): `Side-by-Side` (`ViewSideBySide.tsx`), `Changes Only` (`ViewChangesOnly.tsx`), and `Brief & Export` (`ViewExecutiveBrief.tsx`), paired with docked `NonMotorAnalysisPanel.tsx`, `NonMotorPdfDrawer.tsx`, and `GlobalNonMotorCopilot.tsx`.
3. **Isolated Non-Motor Copilot & Artifacts (`/non-motor/copilot`, `/non-motor/artifacts/[id]`):**
   - Backend (`backend/app/non_motor/copilot/` + `routers/copilot_router.py`): read-only SQL strictly against `nm_*` tables (`sql_executor.py`), `.md`/`.pdf`/`.xlsx`/`.docx` artifact generation (`artifact_service.py` using `PyMuPDF` + `app.shared.markdown_html_renderer`), sandboxed Python (`app.shared.python_sandbox`), and Brain memories/skills (`threads_service.py`).
   - Shared UI (`frontend/src/components/shared/copilot-ui/`): portal-agnostic artifact cards with direct new-tab `.md`/`.pdf` Open & Download buttons, tool step lists, and Brain manager.
4. **Backend Sub-Packages (`backend/app/non_motor/`):**
   - `domain/`, `extraction/`, `comparison/`, `ledger/`, `sessions/`, `copilot/`, `settings/`, `trash/`, and `routers/` — cleanly orchestrated behind `backend/app/non_motor/router.py` and `backend/app/non_motor/service.py`.
