# Plan 04: Workspace UI/UX Polish, Slim 2-Row Toolbar & Modular CSS Subgrid Columns

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans`, `impeccable`, `designing-beautiful-websites`, `baseline-ui`, and `shadcn` in a **single dedicated chat** after Plan 03 is complete.
> **UI/UX Visual Spec:** Inspect Tabs 1 & 2 of `non_motor_ui_ux_blueprint.html` in `<appDataDir>\brain\<conversation-id>\` BEFORE editing any UI component so every control group, spacing, color token, and CSS Subgrid row aligns with the approved visual blueprint.
> **Master Context:** [00-master-audit-and-roadmap.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md)

**Goal:** Decompose the 1,215-line `DocumentSlotColumn.tsx` and 630-line `NonMotorWorkspace.tsx` monoliths into crisp `<= 200L` domain components under `workspace/` and `columns/`, guarantee true CSS Grid `subgrid` row locking across `Existing Policy` (Baseline), `Renewal Quotation`, and `Renewal Policy` for all 10 Must-Check points, and verify visual + responsive quality.

**Architecture:** Extract workspace API/polling state into `workspace/useNonMotorWorkspaceController.ts`; keep `NonMotorToolbar` strictly at 2 uncluttered rows and `NonMotorProgressBanner` honest with rolling historical ETA + operative/skipped page pills; split `DocumentSlotColumn.tsx` (1,215L) into 6 focused CSS Subgrid track modules whose row track count is deterministic and invariant regardless of missing values or multi-line strings.

**Tech Stack:** Next.js 15, React 19, TypeScript, CSS Grid `subgrid`, `react-resizable-panels`, Tailwind + `--rl-*` CSS tokens.

## Global Constraints
- **0 Subagents:** Execute single-agent (`AGENTS.md`).
- **Zero React Money Math:** Display pre-computed backend strings (`format_rm_decimal`, `Decimal` variances); never calculate totals/taxes in React.
- **No `window.alert`/`confirm`/`prompt`:** Use `ConfirmDialog` for destructive slot removal.
- **File/Function Caps:** Every TSX/TS file `<= 200L`; every UI component/helper `<= 50L` per function.

## Review Focus
- 3-line `Situation of Risk` or missing rows in Quote/Renewal -> MUST NEVER shift downstream sections (`Occupied As`, `PIAM Code`, `Premium & Tax`, `Chargeable Perils`); every track renders cleanly with `—` placeholder on empty cells so Y-positions remain locked.
- Subgrid row count mismatch between `ViewSideBySide` parent grid and `DocumentSlotColumn` child tracks -> centralize track ordering in `columns/aligned-tracks.ts` and assert track invariance with an automated test.
- Removing `Workspace`, `Balanced`, `Wide PDF`, `Chat Focus`, `Reset`, `Table View`, `Document Reader` clutter must preserve real usability: `Side-by-Side`, `Changes Only`, `Brief & Export`, `Review | PDF | Copilot` dock buttons, slot visibility toggles, and `Collapse All`.
- `TokenDiffText` word-diff highlighting on `Situation of Risk` must normalize whitespace consistently with backend `normalize_whitespace` so spacing noise does not trigger false yellow highlights.
- Silent catch blocks on user actions (`extract`, `compare`, `verify-stage`, `delete`) are banned -> surface inline/toast feedback via `useToast`.

---

### Task 1: Decompose `NonMotorWorkspace.tsx` (630L) into `components/non-motor/workspace/` (5 Modules)

**Files:**
- Create: `frontend/src/components/non-motor/workspace/useNonMotorWorkspaceController.ts` (~180L)
- Move & refine (`<= 200L`):
  - legacy `frontend/src/components/non-motor/NonMotorToolbar.tsx` -> `frontend/src/components/non-motor/workspace/NonMotorToolbar.tsx` (~195L)
  - legacy `frontend/src/components/non-motor/NonMotorProgressBanner.tsx` -> `frontend/src/components/non-motor/workspace/NonMotorProgressBanner.tsx` (~190L)
  - legacy `frontend/src/components/non-motor/VerificationWarningsBanner.tsx` -> `frontend/src/components/non-motor/workspace/VerificationWarningsBanner.tsx` (~135L)
- Slim down: `frontend/src/components/non-motor/NonMotorWorkspace.tsx` (`<= 190L`)

- [ ] **Step 1: Verify `NonMotorToolbar` & `NonMotorProgressBanner` match Tabs 1–2 of `non_motor_ui_ux_blueprint.html`**
  Confirm no extra layout preset buttons leak back, `AI Review` + `Review | PDF | Copilot` dock + `Side-by-Side | Changes Only | Brief & Export` stay crisp, and `NonMotorProgressBanner` shows live operative vs skipped boilerplate pills + rolling ETA.

- [ ] **Step 2: Extract `useNonMotorWorkspaceController.ts` & slim `NonMotorWorkspace.tsx` to `<= 190L`**

---

### Task 2: Split `DocumentSlotColumn.tsx` (1,215L) into 7 Subgrid Modules under `components/non-motor/columns/`

**Files:**
- Move & keep `<= 120L` from legacy `frontend/src/components/non-motor/aligned-tracks.ts` -> `frontend/src/components/non-motor/columns/aligned-tracks.ts`
- Create:
  - `frontend/src/components/non-motor/columns/TokenDiffText.tsx` (~55L)
  - `frontend/src/components/non-motor/columns/AlignedTrackRow.tsx` (~75L)
  - `frontend/src/components/non-motor/columns/SlotHeaderAndDropzone.tsx` (~165L)
  - `frontend/src/components/non-motor/columns/MustCheckTrackSection.tsx` (~170L — renders all 10 Must-Check points locked across columns)
  - `frontend/src/components/non-motor/columns/PropertyAndPremiumTrackSections.tsx` (~190L — `Policy Summary`, `Risk & Location` incl. `Location No.`, `Property Insured`, `Premium & Tax`)
  - `frontend/src/components/non-motor/columns/PerilsAndClausesTrackSections.tsx` (~195L — separates `Chargeable Perils` from `Warranties/Exclusions` & `Free/Standard Clauses`, `Excesses`, `Audit`)
  - `frontend/src/components/non-motor/columns/DocumentSlotColumn.tsx` (`<= 140L` — thin composition shell using `grid-rows-subgrid`)
- Update imports in: `frontend/src/components/non-motor/views/ViewSideBySide.tsx`

- [ ] **Step 1: Extract `aligned-tracks.ts`, `TokenDiffText.tsx`, `AlignedTrackRow.tsx`, and `SlotHeaderAndDropzone.tsx`**
- [ ] **Step 2: Extract `MustCheckTrackSection.tsx`, `PropertyAndPremiumTrackSections.tsx`, and `PerilsAndClausesTrackSections.tsx`**
- [ ] **Step 3: Replace 1,215L `DocumentSlotColumn.tsx` with clean `<= 140L` subgrid composition shell and verify `ViewSideBySide.tsx`, `ViewChangesOnly.tsx`, and `ViewExecutiveBrief.tsx`**

---

### Task 3: Add Subgrid Alignment Invariance Verification & Run Plan 04 Auto-Test Gate

- [ ] **Step 1: Verify `countAlignedTracks` and subgrid track symmetry**
  Add or run a lightweight verification check (via Node/TS or Playwright e2e spec in `frontend/e2e/` if appropriate) confirming `countAlignedTracks` returns an identical row-track count for empty slots, partial slots, and multi-line `Situation of Risk` payloads, and no file in `workspace/` or `columns/` exceeds `200` lines.

- [ ] **Step 2: Run TypeScript, ESLint, and Next.js Production Build**
  Run: `cd frontend; npx tsc --noEmit; if ($?) { npm run lint }; if ($?) { npm run build }`
  Expected: Exit code `0`, 0 errors.

---

## MANDATORY CHAT STOP GATE (DO NOT IGNORE)
> **STOP IMMEDIATELY AFTER TASK 3 PASSES.**
> Report:
> 1. Exact `workspace/` & `columns/` module breakdown confirming `DocumentSlotColumn.tsx` went from `1,215L -> <= 140L`,
> 2. Exact `tsc`, `lint`, `npm run build`, and alignment verification results,
> 3. Instruct the user clearly: **"Plan 04 is complete and verified. Please open a NEW chat to run Plan 05 (`docs/plans/non-motor-overhaul/05-shared-copilot-ui-non-motor-agent-and-artifacts.md`)."**
> **NEVER start Plan 05 in this same chat.**
