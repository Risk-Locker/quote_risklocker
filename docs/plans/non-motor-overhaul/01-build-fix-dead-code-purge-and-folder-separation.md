# Plan 01: Fix Production Build, Purge Dead Code & Establish Clean Folder Separation

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` and `software-architecture` to implement this plan task-by-task in a **single dedicated chat**. Do NOT touch Motor feature logic except extracting shared pure utilities into `backend/app/shared/`.
> **Master Context:** [00-master-audit-and-roadmap.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md)

**Goal:** Restore a green Next.js production build (`npm run build`), purge 1,165 lines of orphaned dead TSX code + legacy session chat routes, extract 18 pure DB-free functions into `backend/app/shared/`, and reorganize `backend/app/non_motor/` out of its 1,476-line `service.py` monolith into clean bounded-context packages.

**Architecture:** Extract pure stdlib utilities (text normalization, Gemini part filtering, read-only SQL validator, Markdown->HTML renderer, artifact previewer, Python subprocess sandbox) into `backend/app/shared/` so neither Motor nor Non-Motor duplicates them and AST isolation stays 100% intact. Split `backend/app/non_motor/service.py` (1,476L) and `router.py` (470L) into domain-specific folders (`sessions/`, `settings/`, `trash/`, `routers/`).

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Next.js 15, TypeScript, pytest.

## Global Constraints
- **0 Subagents:** Execute single-agent (`AGENTS.md`).
- **AST Isolation Firewall (`tests/security/test_portal_isolation_boundary.py`):** Modules inside `backend/app/shared/` and `backend/app/non_motor/` MUST NEVER import `app.models.tables`, `app.db.session`, or any Motor service/extraction module.
- **Line Caps:** New or refactored files MUST stay `<= 250` lines (Python) / `<= 220` lines (TSX); functions MUST stay `<= 50` lines with early returns.
- **DB Append-Only Rule:** Never delete `nm_session_messages` from SQL migrations; only remove unused legacy API/frontend chat plumbing.

## Review Focus
- Calling `useNonMotorCopilot()` outside `<AppShell>` crashes static prerendering (`npm run build`) and live SSR -> split inner content inside `<AppShell>`.
- Moving functions out of `backend/app/non_motor/service.py` could break existing monkeypatches in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py` or imports in `backend/app/api/routes.py` -> re-export moved functions cleanly in `backend/app/non_motor/router.py` / compatibility imports and update test monkeypatch targets carefully.
- `validate_readonly_select_sql` in `backend/app/shared/readonly_sql_validator.py` must strictly require callers to supply `allowed_tables` and `forbidden_tables` so Motor cannot accidentally query `nm_*` tables and Non-Motor cannot accidentally query `users`/`quotation_sessions`.
- Next.js `useSearchParams()` in client pages (`inbox/page.tsx`, `non-motor/*`) without `<Suspense>` breaks `next build` -> verify during `npm run build`.
- `subprocess` sandbox execution in `backend/app/shared/python_sandbox.py` must enforce write confinement to `OUT_DIR` / `TMP_DIR` and read confinement to `SANDBOX_ROOT` / Python stdlib paths.

---

### Task 1: Fix `npm run build` Crash on `/non-motor/settings` (and any `<Suspense>` gaps)

**Files:**
- Modify: `frontend/src/app/non-motor/settings/page.tsx`
- Check if needed by build: `frontend/src/app/inbox/page.tsx`

**Interfaces:**
- Produces: `<NonMotorSettingsPage />` wrapping `<AppShell><NonMotorSettingsContent /></AppShell>` so `useNonMotorCopilot()` always mounts inside `NonMotorCopilotProvider`.

- [ ] **Step 1: Reproduce current build failure**
  Run: `cd frontend; npm run build`
  Expected: FAILS on `/non-motor/settings` with `Error: useNonMotorCopilot must be used inside NonMotorCopilotProvider`.

- [ ] **Step 2: Split inner component inside `frontend/src/app/non-motor/settings/page.tsx`**
  Extract all hook calls (`useToast`, `useNonMotorCopilot`, state, effects, handlers) into `function NonMotorSettingsContent()` rendered inside `<AppShell><NonMotorSettingsContent /></AppShell>` in default export `NonMotorSettingsPage()`.

- [ ] **Step 3: Run build and fix any remaining `<Suspense>` prerender warnings/errors**
  Run: `cd frontend; npx tsc --noEmit; if ($?) { npm run lint }; if ($?) { npm run build }`
  Expected: Exit code `0`, 0 errors.

---

### Task 2: Purge 1,165 Lines of Orphaned Dead TSX Files & Legacy Session Chat Plumbings

**Files:**
- Deleted (legacy): `frontend/src/components/non-motor/DocumentSlotSections.tsx` (459L, 0 callers)
- Deleted (legacy): `frontend/src/components/non-motor/NonMotorChatPanel.tsx` (326L, 0 callers)
- Deleted (legacy): `frontend/src/components/non-motor/views/ViewTableComparison.tsx` (298L, 0 callers)
- Deleted (legacy): `frontend/src/components/non-motor/views/ViewDocumentReader.tsx` (82L, 0 callers)
- Modify: `backend/app/non_motor/router.py` (remove `NonMotorSessionChatRequest`, `/sessions/{id}/messages`, `/sessions/{id}/chat`)
- Modify: `backend/app/non_motor/service.py` (remove `list_session_messages`, `send_session_chat_message`, `clear_session_messages`)
- Legacy Modify: `backend/app/non_motor/ai_compare.py` (remove `_parse_chat_response_or_text`, `run_non_motor_session_chat`)
- Modify: `tests/non_motor/test_non_motor_sessions_and_ai_scope.py` (update any old test assertion referencing `/sessions/{id}/chat` -> Copilot flow is tested in Plan 05, or test removal cleanly)

- [ ] **Step 1: Verify zero live references in `frontend/src`**
  Run PowerShell check confirming `DocumentSlotSections`, `NonMotorChatPanel`, `ViewTableComparison`, `ViewDocumentReader` have zero imports anywhere in `frontend/src/`.

- [ ] **Step 2: Remove dead TSX files and dead legacy chat endpoints/functions**
  Delete the 4 orphaned `.tsx` files and remove the 3 legacy session chat functions/routes so only **ONE** Non-Motor AI Copilot stack (`nm_copilot_*`) exists.

- [ ] **Step 3: Verify `tsc` + `lint` + `build` + existing Non-Motor tests**
  Run: `cd frontend; npx tsc --noEmit; npm run lint` and `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor`
  Expected: Exit code `0`.

---

### Task 3: Extract `backend/app/shared/` (6 Pure DB-Free Modules, 18 Functions)

**Files:**
- Create: `backend/app/shared/__init__.py`
- Create: `backend/app/shared/text_utils.py` (~60L, 3 functions)
- Create: `backend/app/shared/gemini_parts.py` (~65L, 2 functions)
- Create: `backend/app/shared/readonly_sql_validator.py` (~105L, 3 functions)
- Create: `backend/app/shared/markdown_html_renderer.py` (~170L, 2 functions)
- Create: `backend/app/shared/artifact_preview.py` (~95L, 2 functions)
- Create: `backend/app/shared/python_sandbox.py` (~180L, 2 functions + 4 sandbox runner constants)
- Modify: `tests/security/test_portal_isolation_boundary.py` (extend AST firewall check to assert `backend/app/shared/` also NEVER imports Motor ORM, `app.db.session`, or `app.non_motor`)

**Interfaces (Exact Signatures Required):**
- `text_utils.py`:
  - `normalize_whitespace(value: str | None) -> str`
  - `normalize_identifier_dashes(value: str | None) -> str`
  - `tokenize_word_diff(text: str | None, baseline: str | None) -> list[dict[str, Any]]`
- `gemini_parts.py`:
  - `extract_non_thought_text(payload: dict[str, Any]) -> str`
  - `extract_json_object(payload: dict[str, Any]) -> dict[str, Any]`
- `readonly_sql_validator.py`:
  - `class ReadOnlySQLViolation(ValueError)`
  - `validate_readonly_select_sql(sql: str, *, allowed_tables: frozenset[str], forbidden_tables: frozenset[str], max_limit: int = 200) -> str`
  - `json_safe_cell(value: Any) -> Any`
- `markdown_html_renderer.py`:
  - `markdown_to_semantic_html(md_text: str) -> str`
  - `render_standalone_markdown_page(*, title: str, md_text: str, download_url: str, portal_label: str = "RiskLocker Document") -> str`
- `artifact_preview.py`:
  - `MIME_BY_EXTENSION: dict[str, tuple[str, str]]`
  - `extract_tabular_or_text_preview(kind: str, file_path: Path) -> tuple[dict[str, Any], int]`
- `python_sandbox.py`:
  - `@dataclass class SandboxRunResult(ok: bool, stdout: str, stderr: str, error: str | None, generated_files: list[Path], duration_ms: int)`
  - `execute_isolated_python_script(*, script_code: str, sandbox_root: Path, staged_inputs: dict[str, bytes] | None = None, timeout_seconds: int = 30) -> SandboxRunResult`

- [ ] **Step 1: Write AST firewall + pure shared utility tests in `tests/security/test_portal_isolation_boundary.py`**
  Add `test_shared_package_has_zero_portal_or_orm_imports()` asserting `backend/app/shared/*.py` never imports `app.models`, `app.db`, or `app.non_motor`.

- [ ] **Step 2: Run test to verify it fails (`backend/app/shared/` missing)**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/security/test_portal_isolation_boundary.py`

- [ ] **Step 3: Implement the 6 pure modules under `backend/app/shared/`**
  Move/unify existing duplicated logic from legacy `non_motor/extraction.py`, `non_motor/copilot_sql.py`, `non_motor/copilot_artifacts.py`, `services/copilot_sandbox_service.py`, and `services/copilot_sql_guard.py` (keep each file `<= 180` lines and each function `<= 45` lines). Update `copilot_sql.py` and `copilot_artifacts.py` to delegate to `app.shared.*`.

- [ ] **Step 4: Run security & Non-Motor tests**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/security/test_portal_isolation_boundary.py tests/non_motor`
  Expected: PASS.

---

### Task 4: Decompose `backend/app/non_motor/service.py` (1,476L) & `router.py` (470L) into Domain Sub-Packages

**Files:**
- Create Package Folders:
  - `backend/app/non_motor/sessions/{__init__.py, serializers.py, session_crud_service.py, slot_document_service.py, extraction_orchestrator.py}`
  - `backend/app/non_motor/settings/{__init__.py, settings_service.py}`
  - `backend/app/non_motor/trash/{__init__.py, trash_service.py}`
  - `backend/app/non_motor/routers/{__init__.py, sessions_router.py, ledger_router.py, settings_router.py, trash_router.py}`
- Slim down:
  - `backend/app/non_motor/service.py` -> thin backwards-compatible facade re-exporting public functions (`<= 90L`) during Plans 02–03
  - `backend/app/non_motor/router.py` -> thin root aggregator mounting `sessions_router`, `ledger_router`, `settings_router`, `trash_router`, and `copilot_router` (`<= 60L`)

**Interfaces:**
- Exact route URLs (`/api/non-motor/*`) and response JSON contracts MUST remain 100% unchanged.
- Every new service file MUST be `<= 250` lines; every router file MUST be `<= 180` lines; every function MUST be `<= 50` lines with early returns.

- [ ] **Step 1: Move Settings & Trash logic first (`settings_service.py`, `trash_service.py`, `settings_router.py`, `trash_router.py`)**
- [ ] **Step 2: Move Session Serialization, CRUD, Storage, and Background Workers (`serializers.py`, `session_crud_service.py`, `slot_document_service.py`, `extraction_orchestrator.py`)**
- [ ] **Step 3: Split `router.py` into `sessions_router.py` + `ledger_router.py` + thin `router.py` aggregator**
- [ ] **Step 4: Re-verify line counts & AST firewall**
  Confirm no file created/refactored in Task 4 exceeds 250 lines.

---

### Task 5: Plan 01 Auto-Test Gate

- [ ] **Step 1: Run Backend Isolation & Non-Motor Tests**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/security/test_portal_isolation_boundary.py tests/non_motor`
  Expected: All tests PASS with 0 failures.

- [ ] **Step 2: Run Full Frontend Check (`tsc`, `lint`, `npm run build`)**
  Run: `cd frontend; npx tsc --noEmit; if ($?) { npm run lint }; if ($?) { npm run build }`
  Expected: Exit code `0`, 0 errors (specifically verifying `/non-motor/settings` builds cleanly).

---

## MANDATORY CHAT STOP GATE (DO NOT IGNORE)
> **STOP IMMEDIATELY AFTER TASK 5 PASSES.**
> Report:
> 1. Exact files created/deleted and confirmed line counts,
> 2. Exact test & build command results observed (`pytest`, `tsc`, `lint`, `npm run build`),
> 3. Instruct the user clearly: **"Plan 01 is complete and verified. Please open a NEW chat to run Plan 02 (`docs/plans/non-motor-overhaul/02-extraction-clause-rules-and-unified-diff-engine.md`)."**
> **NEVER start Plan 02 in this same chat.**
