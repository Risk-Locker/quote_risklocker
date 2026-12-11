# Non-Motor Portal Architecture & Motor Isolation

> **Plain-English Purpose:** The Non-Motor portal is a completely independent product workspace inside RiskLocker. It has its own isolated database (`rl_nonmotor`), its own private PDF vault (`risklocker-nonmotor-pdfs`), its own AI Vision extraction module, and its own dedicated AI API key scope — so Non-Motor PDFs, sessions, and commercial schedules never touch or pollute Motor workflows.

---

## 1. Strict Motor ↔ Non-Motor Isolation Boundary

| Layer | Motor Portal | Non-Motor Portal | Enforcement Mechanism |
| :--- | :--- | :--- | :--- |
| **PostgreSQL Database** | Primary `postgres` DB (`migrations/`) | Isolated `rl_nonmotor` DB (`migrations_non_motor/`) | `NON_MOTOR_DATABASE_URL` + `assert_distinct_nonmotor_database` in `backend/app/non_motor/db.py` |
| **ORM & Models** | `Base` in `backend/app/models/tables.py` | `NonMotorBase` in `backend/app/non_motor/models.py` | AST import firewall in `tests/security/test_portal_isolation_boundary.py` |
| **PDF Storage Bucket** | Primary `SUPABASE_STORAGE_BUCKET` | Private `risklocker-nonmotor-pdfs` (`SUPABASE_NON_MOTOR_BUCKET`) | `SupabaseStorage(settings, bucket=...)` in `backend/app/storage/supabase.py` |
| **Vision Extraction** | `backend/app/extraction/` (JPJ, NCD, Windscreen, Betterment) | `backend/app/non_motor/extraction.py` (Commercial Schedules, Perils, Warranties) | AST firewall blocks `backend/app/non_motor/` from importing `app.extraction` or `app.rendering` |
| **AI Fleet Quota Scope** | `extraction_only` + `all` (`purpose="extraction"`) | `non_motor_only` (`purpose="non_motor_extraction"`) | `backend/app/services/ai_fleet_gateway.py` + `migrations/128_non_motor_gemini_key_scope.sql` |
| **Portal Access RBAC** | `portal_roles["motor"]` | `portal_roles["non_motor"]` via `require_nonmotor_portal_user` | `backend/app/api/deps.py` + `frontend/src/components/app-shell.tsx` |

---

## 2. Database & Storage Design (`rl_nonmotor`)

- `migrations_non_motor/001_non_motor_bootstrap.sql`: Creates `non_motor_portal_meta` singleton row and locks down `anon`/`authenticated` Data API privileges.
- `migrations_non_motor/002_non_motor_sessions_and_documents.sql`:
  - `nm_sessions`: ChatGPT-style comparison sessions (`id`, `title`, `policy_class`, `notes`, `status`, `created_by_*`, `deleted_at`).
  - `nm_session_documents`: Stores up to 3 active slots per session (`existing_policy`, `renewal_quotation`, `renewal_policy`) enforced by partial unique index `uq_nm_session_documents_active_slot (session_id, slot) WHERE deleted_at IS NULL`, storing PDF metadata (`storage_bucket`, `object_key`, `sha256`, `page_count`), `extraction_status`, `extracted_payload` JSONB, and `extraction_meta` JSONB.
- `migrations_non_motor/003_non_motor_ai_comparison_and_chat.sql`:
  - Adds `comparison_status`, `comparison_error`, `comparison_payload` JSONB, and `comparison_meta` JSONB to `nm_sessions`.
  - Creates `nm_session_messages` for session-grounded AI chatbot history & citations (RLS enabled).

---

## 3. Dedicated AI Key Isolation (`non_motor_only`)

- Configured in PostgreSQL `app_settings` (`gemini_key_workload_scopes` and `gemini_manual_api_keys`) and editable live at `/settings/ai-engine`.
- `migrations/128_non_motor_gemini_key_scope.sql` reserves 1 active non-copilot key as `non_motor_only`.
- `backend/app/services/ai_fleet_gateway.py` guarantees:
  - `purpose="non_motor_extraction"` routes exclusively to `non_motor_only` keys when configured (falling back cleanly to shared `"all"` keys only if zero `non_motor_only` keys exist).
  - Motor extraction (`purpose="extraction"`) and Copilot (`purpose="copilot*"`) never dispatch onto `non_motor_only` keys.

---

## 4. Current Workflow & Module Map

1. **Sidebar (`NON-MOTOR WORKSPACE`)** — 2 links in `frontend/src/components/app-shell.tsx`:
   - `Comparison Workspace` (`/non-motor/compare`): Opens the last active session (or most recent session, or creates one if none exist) directly in `/non-motor/sessions/[id]`.
   - `Sessions` (`/non-motor`): Lists saved sessions (`frontend/src/components/non-motor/NonMotorSessionsView.tsx`) with live AI key readiness indicator, search, `+ New Session` modal with policy-class presets, rename, and delete confirmation.
2. **Unified Resizable Workspace & 5 Plain-English Views (`/non-motor/sessions/[id]`)** — `frontend/src/components/non-motor/NonMotorWorkspace.tsx`:
   - Resizable split-pane shell (`react-resizable-panels`) with independent show/hide toggles (`Workspace`, `AI Review`, `AI Chat`, `PDF Viewer`), drag-to-resize down to `10%`, resize presets (`Balanced`, `Wide PDF`, `Chat Focus`, `Reset`), column visibility toggles, `Collapse All / Expand All`, and live extraction/comparison progress & ETA (`frontend/src/components/non-motor/NonMotorProgressBanner.tsx`).
   - `Side-by-Side` (`frontend/src/components/non-motor/views/ViewSideBySide.tsx`): Linked 1/2/3-column cards (`DocumentSlotColumn.tsx` + `DocumentSlotSections.tsx`) with synced fold/hover highlights.
   - `Table View` (`frontend/src/components/non-motor/views/ViewTableComparison.tsx`): Spreadsheet comparison across visible slots with search and `Show Changes Only` toggle.
   - `Changes Only` (`frontend/src/components/non-motor/views/ViewChangesOnly.tsx`): Focused Before → After summary of changed fields, clauses, and missing info.
   - `Document Reader` (`frontend/src/components/non-motor/views/ViewDocumentReader.tsx`): Single-document deep reader paired with side-by-side PDF.
   - `Executive Brief` (`frontend/src/components/non-motor/views/ViewExecutiveBrief.tsx`): One-page verdict, What Got Better / Watch Out, action checklist, and copyable client summary draft.
   - Docked resizable **PDF Viewer** (`frontend/src/components/non-motor/NonMotorPdfDrawer.tsx`), **AI Review** (`frontend/src/components/non-motor/NonMotorAnalysisPanel.tsx`), and Markdown **AI Chat** (`frontend/src/components/non-motor/NonMotorChatPanel.tsx`).
3. **Backend API & Services:**
   - `backend/app/non_motor/router.py`, `backend/app/non_motor/service.py`, `backend/app/non_motor/extraction.py`, `backend/app/non_motor/ai_compare.py`, `backend/app/non_motor/models.py`, `backend/app/non_motor/db.py`.
