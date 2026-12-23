# Plan 03: Policy-No-Anchored Renewal Ledger, Flexible Durations & Verification Gates

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans`, `test-driven-development`, `designing-beautiful-websites`, `baseline-ui`, and `shadcn` in a **single dedicated chat** after Plan 02 is complete.
> **UI/UX Visual Spec:** Inspect Tab 3 of `non_motor_ui_ux_blueprint.html` in the conversation artifact directory (`<appDataDir>\brain\<conversation-id>\`) before modifying any frontend ledger components.
> **Master Context:** [00-master-audit-and-roadmap.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md)

**Goal:** Decompose the remaining backend `ledger_sync.py` (684L) and frontend `NonMotorSessionsView.tsx` (630L) monoliths into clean bounded modules (`domain/`, `ledger/`, and `components/non-motor/ledger/`), and add thorough automated tests for `Policy No.` / `Certificate No.` normalization, flexible durations (9 days to 1 year+), duplicate policy verification warnings, quote/policy sign-offs, and next-renewal chaining.

**Architecture:** Isolate policy identifier normalization (`JKW000237/26−01 -> JKW000237/26-01`) and flexible date math into `backend/app/non_motor/domain/`; move warning upsert/resolution, historical benchmarks, and stage workflows into `backend/app/non_motor/ledger/`; split `NonMotorSessionsView.tsx` into 5 focused UI sub-components + 1 state hook.

**Tech Stack:** Python 3.12, SQLAlchemy 2, Next.js 15, React, TypeScript, Tailwind + `--rl-*` CSS tokens.

## Global Constraints
- **0 Subagents:** Execute single-agent (`AGENTS.md`).
- **Mutation Safety:** Every backend `POST`/`PATCH` ledger endpoint enforces `require_nonmotor_portal_user` + `db.commit()` + `flag_modified(...)` on JSON/JSONB mutations (`AGENTS.md`).
- **No Raw Browser Dialogs:** Use `ConfirmDialog`, never `window.alert`/`confirm`/`prompt`.
- **File/Function Caps:** Max `220L`/file (`<= 180L` for frontend sub-components), max `50L`/function.

## Review Focus
- Unicode en-dash (`–`), em-dash (`—`), and mathematical minus (`−`, `U+2212`) in scanned `JKW000237/26−01` PDFs -> `normalize_policy_no` MUST convert all dash/space variants to canonical uppercase ASCII hyphen before `uq_nm_sessions_existing_policy_no_norm` lookup.
- Short-term Non-Motor covers (9 days, 11 days, 2 weeks, 3 months) -> `compute_duration_days` & `format_duration_label` must never round everything to `"1 Year"`, and urgency badges (`<=30d`, `<=60d`, `<=90d`) must still fire accurately relative to expiry date.
- Uploading or restoring a session whose `existing_policy_no_norm` already exists in another active session MUST record an `open` `duplicate_policy_no` row in `nm_verification_warnings` cleanly instead of crashing with HTTP 500 `IntegrityError`.
- `verify-stage` and `chain-next-renewal` must copy `existing_policy_no` & `policy_class` cleanly into the next renewal chain (`parent_session_id`) without copying old temporary diffs.
- Loading/error state visibility: Quick-Drop PDF upload and stage actions must surface loading spinners and toast/inline error banners (zero silent `catch`).

---

### Task 1: Create `backend/app/non_motor/domain/` & Decompose `ledger/` (13 Functions)

**Files:**
- Create: `backend/app/non_motor/domain/__init__.py`
- Create: `backend/app/non_motor/domain/policy_identifiers.py` (~75L, 2 functions — consumes `app.shared.text_utils.normalize_identifier_dashes`)
- Create: `backend/app/non_motor/domain/flexible_dates.py` (~145L, 4 functions)
- Create: `backend/app/non_motor/ledger/__init__.py`
- Create: `backend/app/non_motor/ledger/benchmarks.py` (~85L, 2 functions)
- Create: `backend/app/non_motor/ledger/warnings_service.py` (~120L, 3 functions)
- Create: `backend/app/non_motor/ledger/ledger_sync_service.py` (~180L, 2 functions — replaces 215L `sync_session_ledger_fields`)
- Create: `backend/app/non_motor/ledger/renewal_workflow_service.py` (~170L, 3 functions — `quick_upload_existing_policy`, `verify_session_stage`, `chain_next_renewal`)
- Remove: legacy monolithic `backend/app/non_motor/ledger_sync.py` (684L) after migrating all callers

**Interfaces (Exact Signatures Required):**
- `policy_identifiers.py`:
  - `normalize_policy_no(raw: str | None) -> str | None`
  - `extract_primary_policy_identifier(payload: dict[str, Any]) -> tuple[str | None, str | None]` *(returns `(display_no, label_type)` checking Policy No., Certificate No., Document No., Cover Note No.)*
- `flexible_dates.py`:
  - `parse_flexible_policy_date(raw: str | None) -> date | None`
  - `compute_duration_days(start: date | None, end: date | None) -> int | None`
  - `format_duration_label(days: int | None) -> str`
  - `compute_expiry_info(expiry_date: date | None, *, today: date | None = None, prepare_days: int = 90, issue_window_days: int = 60, urgent_days: int = 30) -> dict[str, Any]`

- [ ] **Step 1: Write failing tests in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py`**
  Add:
  - `test_policy_no_normalization_and_flexible_durations()`:
    - `normalize_policy_no("  JKW000237/26\u221201 ") == "JKW000237/26-01"`
    - `extract_primary_policy_identifier` handles `certificate_no` and `document_no` fallbacks
    - `format_duration_label(9) == "9 days"`, `format_duration_label(11) == "11 days"`, `format_duration_label(14) == "2 weeks"`, `format_duration_label(90) == "3 months"`, `format_duration_label(365) == "1 year"`
  - `test_duplicate_policy_no_verification_warning_signoff_and_chaining(monkeypatch)`:
    - Two sessions with `JKW000237/26−01` and `JKW000237/26-01` -> zero HTTP 500 `IntegrityError`; second session gets `open` `duplicate_policy_no` row in `nm_verification_warnings`; `POST /api/non-motor/sessions/{id}/warnings/{wid}/resolve` closes it; `GET /api/non-motor/ledger` returns urgency buckets; `POST /api/non-motor/sessions/{id}/verify-stage` and `POST /api/non-motor/sessions/{id}/chain-next-renewal` advance workflow & create linked renewal session.

- [ ] **Step 2: Run new tests to confirm expected red/failure before implementation refactor**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor -k "flexible_durations or warning_signoff"`

- [ ] **Step 3: Implement `domain/` and `ledger/` sub-packages and remove old 684L `ledger_sync.py`**

- [ ] **Step 4: Run tests to verify pass**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor`
  Expected: PASS.

---

### Task 2: Decompose `NonMotorSessionsView.tsx` (630L) into `components/non-motor/ledger/` (6 Files)

**Files:**
- Create: `frontend/src/components/non-motor/ledger/useNonMotorLedgerState.ts` (~160L)
- Create: `frontend/src/components/non-motor/ledger/LedgerKpiAndAiStrip.tsx` (~110L)
- Create (later removed in v36.2, replaced by `Upload Policy PDF` in `LedgerKpiAndAiStrip.tsx`): `LedgerQuickDropCard.tsx` (~115L)
- Create: `frontend/src/components/non-motor/ledger/LedgerUrgencyFilterBar.tsx` (~100L)
- Create: `frontend/src/components/non-motor/ledger/LedgerDealsTable.tsx` (~175L)
- Create: `frontend/src/components/non-motor/ledger/CreateNonMotorDealModal.tsx` (~120L)
- Slim down: `frontend/src/components/non-motor/NonMotorSessionsView.tsx` (`<= 95L` composing those 5 sub-components cleanly matching Tab 3 of `non_motor_ui_ux_blueprint.html`)

- [ ] **Step 1: Audit visual fidelity against `designing-beautiful-websites` & `baseline-ui`**
  Verify tabular numbers (`tabular-nums`), clear urgency pill contrast (`<=90d`, `<=60d`, `<=30d`), monospace `Policy No.` pill, flexible duration badge (`11 Days`, `3 Months`), and `ConfirmDialog` for deletes (never `window.confirm`).

- [ ] **Step 2: Extract hook + 5 clean UI components (`<= 180L` each) & slim `NonMotorSessionsView.tsx`**

---

### Task 3: Plan 03 Auto-Test Gate

- [ ] **Step 1: Run Backend Non-Motor & Isolation Tests**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py`
  Expected: All PASS.

- [ ] **Step 2: Run Frontend Typecheck, Lint & Production Build**
  Run: `cd frontend; npx tsc --noEmit; if ($?) { npm run lint }; if ($?) { npm run build }`
  Expected: Exit code `0`, 0 errors.

---

## MANDATORY CHAT STOP GATE (DO NOT IGNORE)
> **STOP IMMEDIATELY AFTER TASK 3 PASSES.**
> Report:
> 1. Exact `domain/`, `ledger/`, and `components/non-motor/ledger/` files & confirmed line counts,
> 2. Exact pytest, `tsc`, `lint`, and `npm run build` outputs,
> 3. Instruct the user clearly: **"Plan 03 is complete and verified. Please open a NEW chat to run Plan 04 (`docs/plans/non-motor-overhaul/04-workspace-ui-ux-slim-toolbar-and-subgrid-alignment.md`)."**
> **NEVER start Plan 04 in this same chat.**
