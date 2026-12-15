# Non-Motor Portal Overhaul — Master Forensic Audit, Clean Architecture & Multi-Chat Roadmap

> **Purpose:** Record the complete past 6-phase plan, audit every piece of code currently sitting in the uncommitted working tree on branch `v34.3`, define clean **Shared Platform vs. Motor vs. Non-Motor** folder separation, enforce strict function/file hygiene rules, and break the remaining stabilization, refactoring, UI/UX verification, and test work into **6 standalone, single-chat plans (`01`–`06`)**.
> **UI/UX Visual Preview:** Inspect the interactive 4-screen HTML blueprint artifact (`non_motor_ui_ux_blueprint.html`) in the conversation artifact pane before touching any frontend files.

---

## 1. Record of the Past Plan & Confirmed Product Decisions

In the previous planning pass, the user confirmed these exact requirements across 6 phases:

1. **Toolbar Cleanup & CSS Subgrid Row Alignment (`Phase 1`):**
   - Replace the overcrowded 17+ button toolbar (`Workspace`, `Balanced`, `Wide PDF`, `Chat Focus`, `Reset`, `Table View`, `Document Reader`) with a 2-row header (`Row 1`: Ledger back link, Policy No. badge, insured title, expiry countdown, stage badge, AI Review button, 3-toggle dock `Review | PDF | Copilot`, Notes, Overflow `...`; `Row 2`: `Side-by-Side | Changes Only | Brief & Export` + slot checkboxes + `Collapse All`).
   - Lock all comparison columns to **`01 Existing Policy` as Baseline** using CSS Grid `subgrid` so multi-line fields (such as a 3-line `Situation of Risk` vs. 1-line) never push downstream sections out of vertical alignment across columns.
   - Surface all **10 Must-Check Key Points**: `Policy Period`, `Location No.`, `Situation of Risk` (word-diff highlighting), `Occupied As`, `PIAM Code`, `No. & Description of Property Insured`, `Sum Insured & Total Sum Insured`, `Gross Premium`, `Total Due`, and `Chargeable Perils` (`FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B` including OCR `FPO12B`, `FP013`, `FEA01` vs. free/standard clauses). *(Base-family prefix matching e.g. `FP006` <-> `FP006B` was noted as configurable per-rule in Non-Motor Settings, off by default except exact + OCR alias normalization `FPO12B -> FP012B`).*
2. **Honest Rolling ETA & Progressive Extraction (`Phase 2`):**
   - Replace static duration guesses with historical rolling benchmarks + live operative vs. skipped boilerplate page counts + progressive confirmed section hydration per batch.
3. **Policy-No-Anchored Renewal Ledger (`Phase 3`):**
   - Anchor each session to `existing_policy_no` (detecting `Policy No.`, `Certificate No.`, or `Document No.`, normalized to `existing_policy_no_norm`, e.g., `JKW000237/26−01` -> `JKW000237/26-01`).
   - Support flexible Non-Motor durations (`9 days`, `11 days`, `2 weeks`, `1 month`, `3 months`, `6 months`, `1 year+`) and 90d / 60d / 30d renewal windows.
   - Replace DB uniqueness crashes with Motor-style non-blocking `nm_verification_warnings` rows (e.g., `duplicate_policy_no`), plus verification sign-offs and next-renewal chaining.
4. **Autonomous Non-Motor Copilot & Clickable `.md`/`.pdf` New-Tab Previews (`Phase 4`):**
   - Isolated `rl_nonmotor` ReAct Copilot with read-only `nm_*` SQL, PDF inspector, Python sandbox, direct `.md`/`.pdf` artifact creation, styled HTML `.md` preview opening cleanly in a new browser tab, Brain memories/skills, and `non_motor_only` reserve telemetry.
5. **Portal Sidebar Separation, Trash, Settings & Portal-Scoped Inbox (`Phase 5`):**
   - 3-group Non-Motor sidebar (`NON-MOTOR OPERATIONS`, `CONFIGURATION`, `SYSTEM`), sticky `rl_active_portal` across `/settings/security` and `/inbox`, isolated `/non-motor/trash`, `/non-motor/settings`, and `notifications.portal` scoping.
6. **Tests, AST Firewall & Living Docs (`Phase 6`).**

---

## 2. Honest Forensic Audit of Current Working Tree (`v34.3`)

Audit conducted directly against the workspace files on `v34.3` (**95 modified files, +9,774 insertions / -1,648 deletions, plus 5 new Python backend files, 2 `migrations_non_motor/`, 2 `migrations/`, and 4 new `app/non-motor/` routes**):

| Area | Status | Concrete Evidence Observed |
| :--- | :--- | :--- |
| **DB & AST Portal Isolation Firewall** | `[VERIFIED OK]` | `pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py` -> **10 passed** (6/6 AST & RBAC boundary checks + 4 pre-existing Non-Motor tests). `rl_nonmotor` (`001`–`005`) and `risklocker-nonmotor-pdfs` remain strictly isolated from Motor ORM. |
| **TypeScript & ESLint** | `[VERIFIED OK]` | `npx tsc --noEmit` & `npm run lint` pass locally with 0 errors. |
| **Next.js Production Build (`npm run build`)** | `[BROKEN]` | **Fails with exit code 1!** Prerendering `/non-motor/settings` crashes: `Error: useNonMotorCopilot must be used inside NonMotorCopilotProvider` because [settings/page.tsx:20](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/frontend/src/app/non-motor/settings/page.tsx#L20) calls `useNonMotorCopilot()` outside `<AppShell>`. |
| **Orphaned Dead Frontend & Backend Code** | `[BROKEN / DEAD]` | **1,165 lines** of legacy deleted TSX files sat in `frontend/src/components/non-motor/`: `DocumentSlotSections.tsx` (459L), `NonMotorChatPanel.tsx` (326L), `views/ViewTableComparison.tsx` (298L), `views/ViewDocumentReader.tsx` (82L). Backend also carried legacy deleted `run_non_motor_session_chat` (`backend/app/non_motor/ai_compare.py` lines 241–315) and legacy `/sessions/{id}/messages` & `/chat` endpoints. |
| **Monolithic Files Violating Modularity** | `[POOR SEPARATION]` | Target guideline is `<= 50L/function` and `<= 250L/file`. Pre-overhaul legacy state: `non_motor/service.py` (**1,476L, 43 functions**), `DocumentSlotColumn.tsx` (**1,215L**), legacy `non_motor/extraction.py` (**838L**, `_merge_batch_results` = **293L**), legacy `non_motor/copilot_agent.py` (**784L**), legacy `non_motor/ledger_sync.py` (**684L**), `NonMotorSessionsView.tsx` (**630L**), `NonMotorWorkspace.tsx` (**630L**), `NonMotorCopilotWorkspace.tsx` (**596L**), `/non-motor/settings/page.tsx` (**388L**), `/non-motor/trash/page.tsx` (**285L**). |
| **DRY Duplications Across Portal & Motor** | `[DUPLICATED]` | **7 concrete duplications** found in pre-overhaul audit: (1) 3x whitespace/string normalizers; (2) 2x competing backend diff calculators (`service._compute_comparison_summary` vs legacy `ledger_sync.compute_must_check_and_diffs`); (3) 2x Non-Motor chat implementations; (4) 2x artifact preview + Markdown HTML renderers (legacy `non_motor/copilot_artifacts.py` vs `api/routers/copilot.py`); (5) 2x Python subprocess sandboxes; (6) 2x SQL read-only guards (legacy `non_motor/copilot_sql.py` vs `services/copilot_sql_guard.py`); (7) 2x Copilot UI workspaces. |
| **Folder Separation (Motor vs. Non-Motor vs. Shared)** | `[HALF-DONE]` | Non-Motor backend sits flat inside `backend/app/non_motor/*.py` with zero sub-packages; Shared utilities (`readonly_sql`, `markdown_html`, `sandbox`) do not have a `backend/app/shared/` home; Motor Copilot UI and Non-Motor Copilot UI sit separately with duplicated JSX instead of `frontend/src/components/shared/copilot-ui/`. Note: uncommitted Motor changes (`tenures`, `whatsapp-teaser`, `copilot`) are also mixed in the same dirty working tree on `v34.3`. |
| **Automated Test Coverage for New Features** | `[HALF-DONE]` | `tests/non_motor/test_non_motor_sessions_and_ai_scope.py` has **0 tests** for any new Phases 1–6 feature (`ledger_sync`, `FPO12B`, `duplicate_policy_no` warnings, `nm_copilot_*`, `.md`/`.pdf` artifacts, `/trash`, `/settings`, or `notifications?portal=non_motor`). Full `pytest -q` not yet run. |
| **Living Docs Synchronization** | `[HALF-DONE]` | `docs/non-motor/00-NON-MOTOR-ARCHITECTURE-AND-ISOLATION.md` is stale (still documents 2 sidebar links, 5 workspace views, `NonMotorChatPanel.tsx`). |

---

## 3. Target Folder Separation Architecture (Motor <-> Shared <-> Non-Motor)

To enforce `tests/security/test_portal_isolation_boundary.py` while eliminating all DRY duplication:
- **`backend/app/shared/` MUST remain 100% database-free and ORM-free** (pure Python stdlib + formatting/AST/subprocess libraries only — NEVER imports `app.models.tables`, `app.db.session`, or `app.non_motor.models`). Both Motor and Non-Motor safely import from `app.shared.*`.
- **`frontend/src/components/shared/`** contains portal-agnostic UI primitives (`ui/`, `copilot-ui/`). Never imports portal-specific APIs.

```text
backend/app/
  shared/                             # [NEW — Plan 01] 100% DB-free, ORM-free pure modules
    __init__.py
    text_utils.py                     # normalize_whitespace, normalize_identifier_dashes, tokenize_word_diff
    gemini_parts.py                   # extract_non_thought_text, extract_json_object
    readonly_sql_validator.py         # validate_readonly_select_sql, json_safe_cell
    markdown_html_renderer.py         # markdown_to_semantic_html, render_standalone_markdown_page
    artifact_preview.py               # MIME_BY_EXTENSION, extract_tabular_or_text_preview
    python_sandbox.py                 # SandboxRunResult, execute_isolated_python_script
  non_motor/                          # [CLEAN SUB-PACKAGES — Plans 01..06] Bound strictly to rl_nonmotor
    db.py
    models.py
    domain/
      policy_identifiers.py           # normalize_policy_no, extract_primary_policy_identifier
      flexible_dates.py               # parse_flexible_policy_date, compute_duration_days, format_duration_label, compute_renewal_urgency
    extraction/
      clause_classifier.py            # normalize_clause_code (FPO12B->FP012B), classify_clause_charge_type
      page_triage.py                  # triage_operative_pages, compute_rolling_batch_eta
      batch_merger.py                 # focused per-section mergers + compute_confirmed_sections
      vision_runner.py                # build_non_motor_batch_prompt, extract_non_motor_pdf_with_vision
    comparison/
      baseline_diff_engine.py         # ONE single source of truth (replaces BOTH old diff loops!)
      ai_semantic_review.py           # run_ai_semantic_comparison (cleanly split)
    ledger/
      benchmarks.py                   # get_historical_benchmarks
      warnings_service.py             # upsert/close/resolve nm_verification_warnings
      ledger_sync_service.py          # sync_session_ledger_fields (broken into clean helpers)
      renewal_workflow_service.py     # quick_upload_existing_policy, verify_session_stage, chain_next_renewal
    sessions/
      session_crud_service.py         # serialize, list, create, update, soft-delete
      slot_document_service.py        # upload/remove/stream PDF in risklocker-nonmotor-pdfs
      extraction_orchestrator.py      # background extract & compare workers
    copilot/
      sql_executor.py                 # uses app.shared.readonly_sql_validator against nm_* only
      artifact_service.py             # uses app.shared.{markdown_html_renderer, artifact_preview, python_sandbox}
      threads_service.py              # threads, messages, memories, skills CRUD
      tool_declarations.py            # Gemini function schemas
      tool_executor.py                # focused handlers per tool
      react_agent.py                  # slim SSE turn loop
    settings/
      settings_service.py             # nm_settings & nm_clause_rules CRUD
    trash/
      trash_service.py                # list, restore (w/ policy-no uniqueness guard), purge, empty
    routers/
      sessions_router.py
      ledger_router.py
      copilot_router.py
      settings_router.py
      trash_router.py
    router.py                         # thin aggregator + clean backwards-compatible export shim
    service.py                        # slim deprecation facade during Plan 01–02 transition

frontend/src/components/
  shared/
    copilot-ui/                       # [NEW — Plan 05] Portal-agnostic Copilot sub-components
      CopilotArtifactCard.tsx         # Direct "Open New Tab" (.md HTML / .pdf) + Download card
      CopilotToolStepList.tsx
      CopilotBrainManager.tsx
      CopilotReserveBadge.tsx
  non-motor/
    ledger/                           # [Plan 03] Split from 630L NonMotorSessionsView
    workspace/                        # [Plan 04] Split Toolbar, ProgressBanner, WarningsBanner, Controller
    columns/                          # [Plan 04] Split 1,215L DocumentSlotColumn into 6 subgrid files
    views/                            # ViewSideBySide, ViewChangesOnly, ViewExecutiveBrief
    copilot/                          # [Plan 05] Uses components/shared/copilot-ui
    settings/                         # [Plan 06] 4 focused settings tabs
    trash/                            # [Plan 06] NonMotorTrashView
    types.ts
```

*(Note on Motor folder separation: Motor components currently live in `frontend/src/components/{comparison,copilot,session-workspace,tenures}` and `backend/app/{extraction,rendering,services}`. Do NOT bulk-move Motor directories inside these 6 Non-Motor plans so we don't collide with the existing uncommitted Motor changes on `v34.3`; once Plans 01–06 complete and `v34.3` is committed/merged, a dedicated small Motor folder move can relocate them under `motor/` if desired without risk.)*

---

## 4. Clean-Code Invariants & Function Budget Across Plans 01–06

Every plan enforces these non-negotiable standards from `software-architecture` & `AGENTS.md`:
- **File Size Cap:** Max `250` lines per Python module, `220` lines per TSX component (strictly `<= 150` lines for pure domain/view leaf components).
- **Function Size Cap:** Max `45–50` lines per function; max nesting depth `3`; early-return guard clauses instead of deep `if/else` ladders.
- **Zero Duplicate Logic:** Consolidate repeated code into `backend/app/shared/`, `domain/`, `comparison/baseline_diff_engine.py`, and `frontend/src/components/shared/copilot-ui/`.
- **Financial Precision:** Every monetary amount, sum insured, tax, or variance remains backend Python `Decimal` (`Numeric(12,2)`); React displays pre-formatted strings only.
- **No Raw Browser Dialogs:** Use `ConfirmDialog`, never `window.alert`/`confirm`/`prompt`.

| Plan | Key Objective | Functions Added / Extracted | Duplicate / Dead Items Removed | Target Test & Build Auto-Gate |
| :--- | :--- | :--- | :--- | :--- |
| **Plan 01** | Build Fix, Dead Code Purge & Folder Separation | **18** shared pure functions + package split | **4** dead TSX files (`1,165L`), dead session chat routes, **1,476L** monolith split | `test_portal_isolation_boundary.py` + `tests/non_motor` + `tsc` + `lint` + **`npm run build`** |
| **Plan 02** | Extraction Split, Clause Rules & 1 Diff Engine | **23** focused extraction/diff functions | Deletes duplicate `_compute_comparison_summary` (`141L`); eliminates **293L** merger | `tests/non_motor` (all 10 must-checks + `FPO12B -> FP012B` + rolling ETA) |
| **Plan 03** | Policy-No Ledger, Warnings & Flexible Durations | **13** domain/ledger helpers + **6** TSX ledger files | Eliminates **630L** UI monolith & `265L`/`215L` backend mega-functions | `tests/non_motor` (dups, durations, stage sign-off, chaining) + `tsc/lint/build` |
| **Plan 04** | Workspace Slim Toolbar & CSS Subgrid Columns | **10** modular workspace/column files | Eliminates **1,215L** `DocumentSlotColumn.tsx` & **630L** `NonMotorWorkspace.tsx` | Subgrid track invariance tests + `tsc/lint/build` |
| **Plan 05** | Shared Copilot UI, Non-Motor Agent & Artifacts | **16** copilot module functions + **4** shared TSX cards | Deduplicates SQL guard, sandbox, markdown HTML & `.md` new-tab renderer across portals | `tests/non_motor` + `test_copilot_agent.py` + `test_portal_isolation_boundary.py` |
| **Plan 06** | Sidebar, Trash, Settings, Inbox & Final Gate | **5** TSX Settings/Trash modules + doc sync | Eliminates `388L`/`285L` monolithic route pages | Full `pytest -q` + `tsc` + `lint` + `npm run build` + `verify-brain.py` |

---

## 5. Execution Workflow (1 Standalone Chat = 1 Plan File)

Do **NOT** execute two plans in one chat. For each step below, open a **brand-new chat**, paste the corresponding starter prompt, let the agent execute + run the auto-test gate, and stop when it hits its **MANDATORY CHAT STOP GATE**:

| Order | Plan File | Copy-Paste Starter Prompt for Fresh Chat |
| :--- | :--- | :--- |
| **1** | [01-build-fix-dead-code-purge-and-folder-separation.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/01-build-fix-dead-code-purge-and-folder-separation.md) | `Execute docs/plans/non-motor-overhaul/01-build-fix-dead-code-purge-and-folder-separation.md step by step, run all verification commands in its Auto-Test Gate, and STOP at its Chat Stop Gate.` |
| **2** | [02-extraction-clause-rules-and-unified-diff-engine.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/02-extraction-clause-rules-and-unified-diff-engine.md) | `Execute docs/plans/non-motor-overhaul/02-extraction-clause-rules-and-unified-diff-engine.md step by step, run all verification commands in its Auto-Test Gate, and STOP at its Chat Stop Gate.` |
| **3** | [03-policy-no-renewal-ledger-and-verification-gates.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/03-policy-no-renewal-ledger-and-verification-gates.md) | `Execute docs/plans/non-motor-overhaul/03-policy-no-renewal-ledger-and-verification-gates.md step by step (cross-check Tab 3 of the UI/UX blueprint), run its Auto-Test Gate, and STOP at its Chat Stop Gate.` |
| **4** | [04-workspace-ui-ux-slim-toolbar-and-subgrid-alignment.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/04-workspace-ui-ux-slim-toolbar-and-subgrid-alignment.md) | `Execute docs/plans/non-motor-overhaul/04-workspace-ui-ux-slim-toolbar-and-subgrid-alignment.md step by step (cross-check Tabs 1-2 of the UI/UX blueprint), run its Auto-Test Gate, and STOP at its Chat Stop Gate.` |
| **5** | [05-shared-copilot-ui-non-motor-agent-and-artifacts.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/05-shared-copilot-ui-non-motor-agent-and-artifacts.md) | `Execute docs/plans/non-motor-overhaul/05-shared-copilot-ui-non-motor-agent-and-artifacts.md step by step (cross-check Tab 4 of the UI/UX blueprint), run its Auto-Test Gate, and STOP at its Chat Stop Gate.` |
| **6** | [06-portal-navigation-settings-trash-inbox-and-final-gate.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/06-portal-navigation-settings-trash-inbox-and-final-gate.md) | `Execute docs/plans/non-motor-overhaul/06-portal-navigation-settings-trash-inbox-and-final-gate.md step by step, sync all living docs, run the full Strict Readiness Gate, and STOP.` |
