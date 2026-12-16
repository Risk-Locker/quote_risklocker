# Plan 06: Sidebar Separation, Non-Motor Settings/Trash Modularity, Portal-Scoped Inbox & Final Readiness Gate

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans`, `test-driven-development`, `designing-beautiful-websites`, `baseline-ui`, `shadcn`, and `verification-before-completion` in a **single dedicated chat** after Plan 05 is complete.
> **UI/UX Visual Spec:** Inspect Tab 4 (Left Sidebar + Trash/Settings/Inbox links) of `non_motor_ui_ux_blueprint.html`.
> **Master Context:** [00-master-audit-and-roadmap.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md)

**Goal:** Decompose the remaining oversized `/non-motor/settings/page.tsx` (388L) and `/non-motor/trash/page.tsx` (285L) routes into clean domain modules (`<= 160L` each), add consolidated tests for Non-Motor Trash, Settings/Clause Rules, and Portal-Scoped Notifications (`/api/notifications?portal=non_motor`), synchronize all living docs (`docs/non-motor/*`, `docs/testing/*`, `docs/core/STATE.md`), and run the full **Strict Readiness Gate**.

**Architecture:** Move settings tabs out of `app/non-motor/settings/page.tsx` into `components/non-motor/settings/`; move trash view out of `app/non-motor/trash/page.tsx` into `components/non-motor/trash/NonMotorTrashView.tsx` using `ConfirmDialog`; confirm `app-shell.tsx` sticky `rl_active_portal` preserves the 3-group Non-Motor sidebar across `/settings/security` and `/inbox`.

**Tech Stack:** Python 3.12, PostgreSQL / SQLite test harness, FastAPI, Next.js 15, TypeScript, pytest.

## Global Constraints
- **0 Subagents:** Execute single-agent (`AGENTS.md`).
- **Strict Readiness Gate (`AGENTS.md`):** Must observe full `pytest -q`, `npx tsc --noEmit`, `npm run lint`, and `npm run build` pass with 0 failures after the final edit. Never claim "all okay" or "0 issues" unless every check ran and passed cleanly.
- **No Auto-Commit/Push:** Wait for explicit owner confirmation before committing or pushing `v34.3`.
- **Living Docs Rule:** `docs/core/STATE.md` MUST stay strictly `<= 80` lines.

## Review Focus
- Dual-portal admin clicking `Security Monitor` or `Inbox` from Non-Motor sidebar -> MUST preserve `rl_active_portal === "non_motor"` so the sidebar does NOT abruptly jump back to Motor links.
- Non-Motor-only user / admin visiting `/inbox` -> MUST be allowed (`canNonMotor || canMotor`) and query `/api/notifications?portal=non_motor`, seeing `"non_motor"` and `"platform"` alerts while `"motor"` notifications remain excluded.
- Restoring a trashed Non-Motor session whose `existing_policy_no_norm` already collides with a newly created active session -> must record a `duplicate_policy_no` verification warning cleanly on restore instead of throwing HTTP 500 `IntegrityError`.
- Destructive Trash actions (`Delete Forever`, `Empty Trash`) MUST use `ConfirmDialog` (never `window.confirm`) and call `delete_storage_objects_best_effort` to remove blobs from `risklocker-nonmotor-pdfs`.
- Living doc accuracy: every route, endpoint, migration (`004`, `005`, `135`), and file path documented in `docs/non-motor/*` and `docs/testing/*` must match actual files on disk (`verify-brain.py`).

---

### Task 1: Decompose `/non-motor/settings` (`388L`) & `/non-motor/trash` (`285L`)

**Files:**
- Create: `frontend/src/components/non-motor/settings/ClauseRulesCatalogTab.tsx` (~145L)
- Create: `frontend/src/components/non-motor/settings/RenewalThresholdsTab.tsx` (~95L)
- Create: `frontend/src/components/non-motor/settings/NonMotorBrainTab.tsx` (~110L)
- Superseded in Phase 1 by unified `<SettingsNav />` in `frontend/src/components/settings-nav.tsx` (historically `PlatformShortcutsTab.tsx`)
- Slim down: `frontend/src/app/non-motor/settings/page.tsx` (`388L -> <= 95L` composing those 4 tabs inside `<AppShell>`)
- Create: `frontend/src/components/non-motor/trash/NonMotorTrashView.tsx` (~195L, using `ConfirmDialog` — zero `window.confirm`)
- Slim down: `frontend/src/app/non-motor/trash/page.tsx` (`285L -> <= 20L`)

- [ ] **Step 1: Implement the 4 Settings tab components (`<= 145L` each) and slim `settings/page.tsx`**
- [ ] **Step 2: Extract `NonMotorTrashView.tsx` and slim `trash/page.tsx`**
- [ ] **Step 3: Audit `app-shell.tsx` 3-group Non-Motor sidebar & `inbox/page.tsx` portal filter**

---

### Task 2: Add Consolidated Non-Motor Trash, Settings & Portal-Scoped Notification Tests

**Files:**
- Modify: `tests/non_motor/test_non_motor_sessions_and_ai_scope.py` (consolidated domain file — do NOT create one-off test files per `AGENTS.md`)

- [ ] **Step 1: Write `test_nonmotor_trash_restore_purge_and_settings_clause_rules()`**
  - Soft-delete a session (`DELETE /api/non-motor/sessions/{id}`) -> verify it appears in `GET /api/non-motor/trash`.
  - Create another session with the same `existing_policy_no`, then `POST /api/non-motor/trash/{id}/restore` -> verify clean `200` restore + non-blocking `duplicate_policy_no` warning instead of HTTP 500 `IntegrityError`.
  - Soft-delete again -> `DELETE /api/non-motor/trash/delete-forever` -> confirm purged & storage cleanup helper invoked cleanly.
  - Exercise `GET/PUT /api/non-motor/settings` and `POST/PATCH/DELETE /api/non-motor/settings/clause-rules` (toggle `match_base_prefix`, add/update custom rule).

- [ ] **Step 2: Write `test_portal_scoped_inbox_notifications()`**
  - Seed `"motor"`, `"non_motor"`, and `"platform"` notifications in `Notification` table.
  - Call `GET /api/notifications?portal=non_motor` and `GET /api/notifications/unread-count?portal=non_motor`.
  - Assert `"non_motor"` and `"platform"` notifications ARE returned and `"motor"` notifications are EXCLUDED; verify mirror behavior for `?portal=motor`.

- [ ] **Step 3: Run targeted suite to verify green**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py`
  Expected: All PASS.

---

### Task 3: Sync Living Documentation (`docs/non-motor/*`, `docs/testing/*`, `docs/core/STATE.md`)

**Files:**
- Modify: `docs/non-motor/00-NON-MOTOR-ARCHITECTURE-AND-ISOLATION.md`
- Modify: `docs/non-motor/01-EXTRACTION-SCHEMA-AND-VISION-RULES.md`
- Modify: `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`
- Modify: `docs/testing/01-SUPER-ADMIN-AND-STAFF-USE-CASES.md`
- Modify: `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md`
- Modify: `docs/core/STATE.md` (strictly `<= 80` lines!)

- [ ] **Step 1: Update `docs/non-motor/00-*` and `01-*` to reflect clean modular folders, 3-section sidebar, 3 views, CSS Subgrid, 10 Must-Checks, `FPO12B -> FP012B` chargeable perils, Policy-No Ledger (`004`), Isolated Copilot & `.md`/`.pdf` Artifacts (`005`), and Portal-Scoped Notifications (`135`)**
- [ ] **Step 2: Update `docs/testing/*` and `docs/core/STATE.md` (`<= 80` lines)**
- [ ] **Step 3: Run `.\.venv\Scripts\python.exe commands\verify-brain.py` (if present)**

---

### Task 4: Full System Strict Readiness Gate

- [ ] **Step 1: Run Backend Full Suite**
  Run: `.\.venv\Scripts\python.exe -m pytest -q`
  Expected: 0 failures.

- [ ] **Step 2: Run Frontend Typecheck, ESLint & Production Build**
  Run: `cd frontend; npx tsc --noEmit; if ($?) { npm run lint }; if ($?) { npm run build }`
  Expected: Exit code `0`, 0 errors.

- [ ] **Step 3: Verify Line Caps Across All Non-Motor Modules**
  Run line-count audit confirming all new/refactored Python modules are `<= 250L` and TSX components are `<= 220L`.

---

## MANDATORY CHAT STOP GATE (DO NOT IGNORE)
> **STOP IMMEDIATELY AFTER TASK 4 PASSES.**
> Report exact observed results from `pytest -q`, `npx tsc --noEmit`, `npm run lint`, `npm run build`, and `verify-brain.py`, list remaining modified files cleanly separated by portal/domain, and **ask the owner for explicit confirmation before running any `git commit`, `git push`, or `merge` on branch `v34.3`.**
