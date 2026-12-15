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
  - Adds typed Policy-No Ledger identity & financial columns (`existing_policy_no`, `existing_policy_no_norm` with partial unique index `uq_nm_sessions_existing_policy_no_norm`, `workflow_stage`, `mismatch_count`, `critical_alert_count`, `quote_verified_*`, `policy_verified_*`, `previous_session_id`).
  - Creates `nm_clause_rules` (seeded chargeable perils `FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B` with OCR alias `FPO12B`, `FP013`, `FEA01`), `nm_settings` (`renewal_thresholds` 90/60/30, `must_check_policy`), and `nm_verification_warnings` (`duplicate_policy_no`, `chargeable_peril_missing`, `period_gap_or_overlap`, `insured_mismatch`, `policy_vs_quote_mismatch`).
- `migrations_non_motor/005_non_motor_copilot_and_artifacts.sql`:
  - Creates isolated `nm_copilot_threads`, `nm_copilot_messages`, `nm_copilot_artifacts`, `nm_copilot_memories`, and `nm_copilot_skills`.
- `migrations/135_notification_portal_scope.sql` (Primary DB):
  - Adds `notifications.portal` (`'platform' | 'motor' | 'non_motor'`) so `/api/notifications?portal=non_motor` surfaces Non-Motor + Platform alerts without leaking Motor alerts.

---

## 3. Clean Modular Architecture & Navigation

1. **3-Group Sticky Non-Motor Sidebar (`frontend/src/components/app-shell.tsx`):**
   - `NON-MOTOR OPERATIONS`: `Renewal Ledger` (`/non-motor`), `Comparison Workspace` (`/non-motor/compare`), `AI Copilot` (`/non-motor/copilot`).
   - `CONFIGURATION` (Non-Motor Admin): `Non-Motor Settings` (`/non-motor/settings` — 4 tabs in `frontend/src/components/non-motor/settings/`).
   - `SYSTEM` (Admin): `Security Monitor` (`/settings/security`), `Inbox` (`/inbox`), `Trash` (`/non-motor/trash` — `NonMotorTrashView.tsx`).
   - Sticky `rl_active_portal` in `sessionStorage` preserves the Non-Motor sidebar and portal switcher state across `/settings/security` and `/inbox`.
2. **Policy-No-Anchored Renewal Ledger (`/non-motor`) & Workspace (`/non-motor/sessions/[id]`):**
   - Ledger components (`frontend/src/components/non-motor/ledger/`): urgency filter tabs (`90d` / `60d` / `30d` / `Warnings` / `Quote Check` / `Policy Check` / `Verified`), flexible duration badges (`9 days` to `1 year+`), and quick PDF drop.
   - Workspace shell (`frontend/src/components/non-motor/workspace/` & `columns/`): slim 2-row toolbar (`AI Review`, `Review | PDF | Copilot` dock, `Side-by-Side | Changes Only | Brief & Export`), rolling ETA + operative/skipped page progress banner, verification warnings banner, invariant 37-track CSS Subgrid columns anchored to `01 Existing Policy` (`tests/non_motor/test_subgrid_alignment.mjs`), and **10 Must-Check Key Points** (`Policy Period`, `Location No.`, `Situation of Risk` with word-diff highlight, `Occupied As`, `PIAM Code`, `No. & Description of Property Insured`, `Sum Insured & Total Sum Insured`, `Gross Premium`, `Total Due`, `Chargeable Perils`).
   - 3 focused views (`frontend/src/components/non-motor/views/`): `Side-by-Side` (`ViewSideBySide.tsx`), `Changes Only` (`ViewChangesOnly.tsx`), and `Brief & Export` (`ViewExecutiveBrief.tsx`), paired with docked `NonMotorAnalysisPanel.tsx`, `NonMotorPdfDrawer.tsx`, and `GlobalNonMotorCopilot.tsx`.
3. **Isolated Non-Motor Copilot & Artifacts (`/non-motor/copilot`, `/non-motor/artifacts/[id]`):**
   - Backend (`backend/app/non_motor/copilot/` + `routers/copilot_router.py`): read-only SQL strictly against `nm_*` tables (`sql_executor.py`), `.md`/`.pdf`/`.xlsx`/`.docx` artifact generation (`artifact_service.py` using `PyMuPDF` + `app.shared.markdown_html_renderer`), sandboxed Python (`app.shared.python_sandbox`), and Brain memories/skills (`threads_service.py`).
   - Shared UI (`frontend/src/components/shared/copilot-ui/`): portal-agnostic artifact cards with direct new-tab `.md`/`.pdf` Open & Download buttons, tool step lists, and Brain manager.
4. **Backend Sub-Packages (`backend/app/non_motor/`):**
   - `domain/`, `extraction/`, `comparison/`, `ledger/`, `sessions/`, `copilot/`, `settings/`, `trash/`, and `routers/` — cleanly orchestrated behind `backend/app/non_motor/router.py` and `backend/app/non_motor/service.py`.
