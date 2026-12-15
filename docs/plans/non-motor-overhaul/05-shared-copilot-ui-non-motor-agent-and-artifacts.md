# Plan 05: Shared Copilot UI, Modular `rl_nonmotor` ReAct Agent & New-Tab `.md`/`.pdf` Artifacts

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans`, `test-driven-development`, `designing-beautiful-websites`, `shadcn`, and `software-architecture` in a **single dedicated chat** after Plan 04 is complete.
> **UI/UX Visual Spec:** Inspect Tab 4 (Copilot & `.md`/`.pdf` New-Tab Card section) of `non_motor_ui_ux_blueprint.html` before modifying UI components.
> **Master Context:** [00-master-audit-and-roadmap.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md)

**Goal:** Break up `non_motor/copilot_agent.py` (784L), `copilot_artifacts.py` (370L), and `NonMotorCopilotWorkspace.tsx` (596L) into clean `<= 220L` modules, eliminate all duplicated SQL-validator / Markdown-HTML / preview / Python-sandbox / Copilot-UI-card code across Motor and Non-Motor, verify clickable `.md` -> HTML new-tab & `.pdf` viewer links work cleanly in BOTH portals, and test every Copilot endpoint & guard in `tests/non_motor/`.

**Architecture:** `backend/app/non_motor/copilot/` delegates read-only SQL validation, Markdown HTML rendering, tabular/text previews, and Python sandboxing strictly to pure `backend/app/shared/` modules (while Motor's `copilot.py` `.md` preview delegates to the same `app.shared.markdown_html_renderer.render_standalone_markdown_page`). Frontend Copilot cards/step pills/Brain UI live in `frontend/src/components/shared/copilot-ui/` consumed by Non-Motor Copilot (and ready for Motor reuse).

**Tech Stack:** Python 3.12, FastAPI SSE, Gemini Function Calling (`non_motor_only` reserve routing), Next.js 15, TypeScript, pytest.

## Global Constraints
- **0 Subagents:** Execute single-agent (`AGENTS.md`).
- **Strict Portal Isolation:** Non-Motor Copilot reads/queries ONLY `rl_nonmotor` (`nm_*` tables) and `risklocker-nonmotor-pdfs`; `validate_readonly_select_sql` explicitly forbids `users`, `quotation_sessions`, `companies`, `insurance_tenures`, etc.
- **No Unbounded Outputs or Path Traversal:** `.md`/`.pdf` preview & download routes enforce `thread.owner_user_id == auth.user.id` OR Non-Motor Admin.
- **File/Function Caps:** Every module `<= 220L`; every function `<= 50L`.

## Review Focus
- `execute_nonmotor_readonly_sql` receiving `DELETE`, `UPDATE`, `DROP`, `INSERT`, stacked `; SELECT ...`, or a Motor table name (`quotation_sessions`, `users`) MUST raise `NonMotorSQLGuardError` before touching PostgreSQL.
- Non-Motor `.md` preview endpoint (`/api/non-motor/copilot/artifacts/{id}/preview`) AND Motor `/api/copilot/artifacts/{id}/preview` MUST render styled sanitized HTML (`text/html`, zero raw XSS `<script>` pass-through) with download button so clicking any `.md` link opens cleanly in a new browser tab (`target="_blank"`), while `.pdf` opens natively as `application/pdf`.
- `copilot_agent.py` (277L loop + 225L tool executor) split into `tool_declarations.py`, `tool_executor.py`, and `react_agent.py` must preserve SSE event shape (`thinking`, `tool_call`, `tool_result`, `delta`, `artifact`, `done`, `error`).
- `get_non_motor_copilot_barrel_snapshot()` in `ai_fleet_gateway.py` must accurately report `non_motor_only` key reserve without touching `extraction_only` Motor keys.
- Cancelling an active stream (`/api/non-motor/copilot/threads/{id}/cancel`) must stop gracefully and release stream registry state cleanly.

---

### Task 1: Split `backend/app/non_motor/copilot/` into 6 Focused Modules (`<= 220L` each, 16 Functions)

**Files:**
- Create: `backend/app/non_motor/copilot/__init__.py`
- Create: `backend/app/non_motor/copilot/sql_executor.py` (~95L — calls `app.shared.readonly_sql_validator`)
- Create: `backend/app/non_motor/copilot/artifact_service.py` (~160L — calls `app.shared.{markdown_html_renderer, artifact_preview, python_sandbox}`)
- Create: `backend/app/non_motor/copilot/threads_service.py` (~130L — threads, messages, memories, skills CRUD + serialization)
- Create: `backend/app/non_motor/copilot/tool_declarations.py` (~125L — Gemini tool schema builders)
- Create: `backend/app/non_motor/copilot/tool_executor.py` (~185L — dispatch table `_NM_TOOL_HANDLERS` keeping each handler `<= 35L`)
- Create: `backend/app/non_motor/copilot/react_agent.py` (~215L — slim streaming loop + cancellation registry)
- Move & keep slim (`<= 210L`) from legacy `backend/app/non_motor/copilot_router.py` -> `backend/app/non_motor/routers/copilot_router.py`
- Retrofit DRY call: `backend/app/api/routers/copilot.py` `.md` preview uses `app.shared.markdown_html_renderer.render_standalone_markdown_page` (zero duplicate HTML template!)
- Remove obsolete flat files: `copilot_sql.py`, `copilot_artifacts.py`, `copilot_agent.py`, `copilot_router.py`

**Interfaces (Exact Signatures Required):**
- `sql_executor.py`:
  - `NM_ALLOWED_TABLES: frozenset[str]` (`nm_sessions`, `nm_session_documents`, `nm_clause_rules`, `nm_settings`, `nm_verification_warnings`, `nm_copilot_threads`, `nm_copilot_messages`, `nm_copilot_artifacts`, `nm_copilot_memories`, `nm_copilot_skills`)
  - `validate_nm_sql(sql: str) -> str`
  - `execute_nonmotor_readonly_sql(db: Session, sql: str) -> dict[str, Any]`
- `artifact_service.py`:
  - `create_direct_document_artifact(db: Session, *, thread_id: str, owner_user_id: str, filename: str, content: str, message_id: str | None = None) -> dict[str, Any]`
  - `run_nm_sandbox_python(db: Session, *, thread_id: str, owner_user_id: str, code: str, input_files: dict[str, bytes] | None = None, message_id: str | None = None) -> dict[str, Any]`

- [ ] **Step 1: Write failing tests in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py`**
  Add `test_nonmotor_copilot_sql_guard_artifacts_preview_and_brain()`:
  - `validate_nm_sql` allows `SELECT id, existing_policy_no FROM nm_sessions LIMIT 10` and raises `ReadOnlySQLViolation` on `DELETE FROM nm_sessions`, `SELECT * FROM quotation_sessions`, and `SELECT * FROM users`.
  - Create both a `.md` artifact (`create_direct_document_artifact(..., filename="Audit.md", content="# Audit Report\n<script>alert(1)</script>")`) and a minimal `.pdf` artifact via `create_direct_document_artifact` / sandbox.
  - Assert `GET /api/non-motor/copilot/artifacts/{md_id}/preview` returns `200`, `text/html`, escapes `<script>alert(1)</script>`, and contains rendered `<h1>Audit Report</h1>`.
  - Assert `GET /api/non-motor/copilot/artifacts/{md_id}/download` returns `200` with `Content-Disposition` attachment.
  - Assert Brain memory & skill create/list/delete endpoints succeed on `/api/non-motor/copilot/memories` & `/skills` and forbid unowned artifact access across non-admin users.

- [ ] **Step 2: Run test to verify failure before module split**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor -k "copilot_sql_guard_artifacts"`

- [ ] **Step 3: Implement `backend/app/non_motor/copilot/` package, retrofit `api/routers/copilot.py` `.md` preview, and remove old monolithic `copilot_*.py` files**

- [ ] **Step 4: Run tests to verify pass**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor backend/tests/test_copilot_agent.py tests/security/test_portal_isolation_boundary.py`
  Expected: PASS.

---

### Task 2: Extract `frontend/src/components/shared/copilot-ui/` & Slim `NonMotorCopilotWorkspace.tsx` (`596L -> <= 200L`)

**Files:**
- Create: `frontend/src/components/shared/copilot-ui/CopilotToolStepList.tsx` (~95L)
- Create: `frontend/src/components/shared/copilot-ui/CopilotArtifactCard.tsx` (~110L — clickable "Open New Tab ↗" `<a target="_blank" rel="noopener noreferrer">` + Download + `/non-motor/artifacts/[id]` link)
- Create: `frontend/src/components/shared/copilot-ui/CopilotBrainPanel.tsx` (~125L)
- Create: `frontend/src/components/shared/copilot-ui/CopilotReserveBadge.tsx` (~65L — displays `non_motor_only` reserve health & key count)
- Slim down: `frontend/src/components/non-motor/copilot/NonMotorCopilotWorkspace.tsx` (`596L -> <= 200L`) consuming those 4 shared UI components
- Verify: `frontend/src/components/copilot/CopilotArtifactPane.tsx` & `CopilotMessageStream.tsx` link `.md` previews to open in a new tab cleanly

- [ ] **Step 1: Implement `frontend/src/components/shared/copilot-ui/` components**
- [ ] **Step 2: Refactor `NonMotorCopilotWorkspace.tsx` to `<= 200L`**

---

### Task 3: Plan 05 Auto-Test Gate

- [ ] **Step 1: Run Copilot, Non-Motor & Isolation Suites**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor backend/tests/test_copilot_agent.py tests/security/test_portal_isolation_boundary.py`
  Expected: All PASS.

- [ ] **Step 2: Run Frontend Typecheck, Lint & Production Build**
  Run: `cd frontend; npx tsc --noEmit; if ($?) { npm run lint }; if ($?) { npm run build }`
  Expected: Exit code `0`, 0 errors.

---

## MANDATORY CHAT STOP GATE (DO NOT IGNORE)
> **STOP IMMEDIATELY AFTER TASK 3 PASSES.**
> Report:
> 1. Exact `backend/app/non_motor/copilot/` & `frontend/src/components/shared/copilot-ui/` modules created + confirmed line counts,
> 2. Exact pytest, `tsc`, `lint`, and `npm run build` results,
> 3. Instruct the user clearly: **"Plan 05 is complete and verified. Please open a NEW chat to run the final plan: Plan 06 (`docs/plans/non-motor-overhaul/06-portal-navigation-settings-trash-inbox-and-final-gate.md`)."**
> **NEVER start Plan 06 in this same chat.**
