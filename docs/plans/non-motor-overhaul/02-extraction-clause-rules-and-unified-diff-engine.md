# Plan 02: Modular Extraction Pipeline, Chargeable Peril Rules & Single Unified Baseline Diff Engine

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans`, `test-driven-development`, and `software-architecture` in a **single dedicated chat** after Plan 01 is complete.
> **Master Context:** [00-master-audit-and-roadmap.md](file:///c:/Users/mahmud/Desktop/Code/risklocker/quote_risklocker/docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md)

**Goal:** Split the 838-line `extraction.py` monolith (especially its 293-line `_merge_batch_results`) into 4 focused modules (`<= 220L`/file, `<= 50L`/fn), eliminate the 2x duplicate backend diff engines by building **ONE** single source of truth `baseline_diff_engine.py` anchored to `existing_policy` across all 10 Must-Check Key Points & Chargeable Perils, and test every rule in `tests/non_motor/`.

**Architecture:** Replace both `service._compute_comparison_summary` (141L) and `ledger_sync.compute_must_check_and_diffs` (265L) with a single pure Python package `backend/app/non_motor/comparison/baseline_diff_engine.py` (9 functions, `<= 45L` each) consumed by BOTH session serialization and ledger sync. All money/tax/sum-insured math uses `Decimal` (`ROUND_HALF_UP`).

**Tech Stack:** Python 3.12, Decimal, PyMuPDF (`fitz`), Gemini Vision via `ai_fleet_gateway` (`non_motor_only` scope), pytest.

## Global Constraints
- **0 Subagents:** Execute single-agent (`AGENTS.md`).
- **Money Precision:** All monetary/sum-insured/tax variance calculations use Python `Decimal`, NEVER floats (`AGENTS.md`).
- **Chargeable Perils Spec:** Exact match + OCR alias normalization (`FPO12B -> FP012B`) active by default for `FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B`, `FP013`, `FEA01` via DB table `nm_clause_rules`; optional `match_base_prefix` toggle (`FP006` <-> `FP006B`) stays off unless toggled on in `nm_clause_rules`.
- **File/Function Caps:** Every module `<= 220L`; every function `<= 50L`.

## Review Focus
- OCR frequently reads digit `0` as letter `O` (`FPO12B` instead of `FP012B`) -> `normalize_clause_code` MUST uppercase, strip whitespace/punctuation, and map leading `FPO` + digits (`^FPO(\d+[A-Z]*)$`) to `FP0\1` before matching `nm_clause_rules`.
- Gemini 2.5+ reasoning models emit `thought: true` parts inside `candidates[].content.parts[]` -> extraction and AI semantic review MUST use `extract_non_thought_text` from `app.shared.gemini_parts`.
- Missing `Location No.` in extraction payload or comparison summary -> `location_no` MUST be extracted in `policy_summary` / `locations_of_risk`, included in the 10 Must-Check rows, and flagged whenever Baseline has a location number omitted in Quote/Renewal.
- Static ETA guesses (e.g., jumping straight from 20s to done at 16s) -> `compute_rolling_batch_eta` must seed from `historical_benchmarks` and update `sec_per_batch` dynamically after every completed batch.
- Dropped Chargeable Peril in Quote/Renewal -> must emit `severity="critical"`, whereas `warranty`/`exclusion` changes emit `severity="attention"` and `free` clauses emit `severity="info"`.

---

### Task 1: Split Extraction into `backend/app/non_motor/extraction/` (4 Modules, 14 Functions)

**Files:**
- Create: `backend/app/non_motor/extraction/__init__.py` (clean re-exports for compatibility)
- Create: `backend/app/non_motor/extraction/clause_classifier.py` (~110L, 4 functions)
- Create: `backend/app/non_motor/extraction/page_triage.py` (~135L, 3 functions)
- Create: `backend/app/non_motor/extraction/batch_merger.py` (~210L, 5 functions — replaces 293L `_merge_batch_results`)
- Create: `backend/app/non_motor/extraction/vision_runner.py` (~200L, 2 functions — consumes `app.shared.gemini_parts`)
- Deleted (legacy): `backend/app/non_motor/extraction.py` (replaced by `extraction/` package)

**Interfaces (Exact Signatures Required):**
- `clause_classifier.py`:
  - `normalize_clause_code(code: str | None) -> str`
  - `extract_clause_family_prefix(code: str | None) -> str`
  - `normalize_clause_category(raw: str | None) -> str`
  - `classify_clause_charge_type(code: str | None, title: str | None = None, *, category: str | None = None, rules: list[dict[str, Any]] | None = None) -> dict[str, Any]`
- `page_triage.py`:
  - `triage_operative_pages(pdf_bytes: bytes) -> dict[str, Any]`
  - `compute_rolling_batch_eta(*, completed_batches: int, total_batches: int, elapsed_sec: float, historical_sec_per_batch: float | None) -> dict[str, Any]`
  - `emit_extraction_progress(callback: Callable[[dict[str, Any]], None] | None, payload: dict[str, Any]) -> None`
- `batch_merger.py`:
  - `parse_decimal_amount(val: Any) -> Decimal | None`
  - `merge_policy_summary_and_locations(target: dict[str, Any], incoming: dict[str, Any]) -> None`
  - `merge_coverages_and_premiums(target: dict[str, Any], incoming: dict[str, Any]) -> None`
  - `merge_clauses_and_perils(target: dict[str, Any], incoming: dict[str, Any], clause_rules: list[dict[str, Any]]) -> None`
  - `merge_extraction_batches(batch_outputs: list[dict[str, Any]], *, page_count: int, triage_meta: dict[str, Any], clause_rules: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]`
- `vision_runner.py`:
  - `build_non_motor_batch_prompt(*, slot: str, batch_pages: list[int], total_pages: int) -> str`
  - `extract_non_motor_pdf_with_vision(pdf_bytes: bytes, *, slot: str, api_key: str | None = None, settings: Any = None, db: Session | None = None, on_progress: Callable | None = None, historical_benchmarks: dict[str, Any] | None = None, clause_rules: list[dict[str, Any]] | None = None) -> dict[str, Any]`

- [ ] **Step 1: Write failing tests in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py`**
  Add `test_clause_normalization_chargeable_perils_and_rolling_eta()`:
  - Assert `normalize_clause_code("fpo12b ") == "FP012B"`.
  - Assert every code in `("FP003", "FP005A", "FP006B", "FP008V", "FP008B", "FP012B", "FPO12B", "FP013", "FEA01")` returns `charge_type == "chargeable"`.
  - Assert `"FP006"` does NOT match `"FP006B"` when `match_base_prefix=False`, and DOES match when `match_base_prefix=True`.
  - Assert `compute_rolling_batch_eta(completed_batches=2, total_batches=4, elapsed_sec=5.4, historical_sec_per_batch=3.0)` returns `sec_per_batch == 2.7` and `eta_seconds == 5`.

- [ ] **Step 2: Run test to verify it fails**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor -k "chargeable_perils_and_rolling_eta"`

- [ ] **Step 3: Implement `clause_classifier.py`, `page_triage.py`, `batch_merger.py`, and `vision_runner.py`**

- [ ] **Step 4: Run tests to verify pass**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor`
  Expected: PASS.

---

### Task 2: Unify Duplicate Diff Engines into `backend/app/non_motor/comparison/` (9 Functions)

**Files:**
- Create: `backend/app/non_motor/comparison/__init__.py`
- Create: `backend/app/non_motor/comparison/baseline_diff_engine.py` (~220L, 9 focused functions `<= 45L` each)
- Move & clean legacy `backend/app/non_motor/ai_compare.py` -> `backend/app/non_motor/comparison/ai_semantic_review.py` (`<= 210L`, consuming `app.shared.gemini_parts.extract_non_thought_text`)
- Modify: `backend/app/non_motor/sessions/serializers.py` & legacy `backend/app/non_motor/ledger_sync.py` (delete `_compute_comparison_summary` 141L and `compute_must_check_and_diffs` 265L; BOTH call `build_baseline_comparison_bundle(...)`)

**Interfaces (Exact Signatures Required):**
- `baseline_diff_engine.py`:
  - `format_rm_decimal(val: Any) -> str`
  - `build_ten_must_check_rows(slot_payloads: dict[str, dict[str, Any]], clause_rules: list[dict[str, Any]]) -> list[dict[str, Any]]` — guaranteed to emit all 10 keys: `policy_period`, `location_no`, `situation_of_risk`, `occupied_as`, `piam_code`, `property_insured_items`, `sum_insured_totals`, `gross_premium`, `total_due`, `chargeable_perils`
  - `diff_property_insured_items(slot_payloads: dict[str, dict[str, Any]]) -> list[dict[str, Any]]`
  - `diff_perils_and_clauses(slot_payloads: dict[str, dict[str, Any]], clause_rules: list[dict[str, Any]]) -> list[dict[str, Any]]`
  - `diff_financial_totals(slot_payloads: dict[str, dict[str, Any]]) -> dict[str, Any]`
  - `build_baseline_comparison_bundle(slot_docs: dict[str, Any], clause_rules: list[dict[str, Any]]) -> dict[str, Any]` (returns `{comparison_summary, must_check_rows, field_diffs, property_item_diffs, peril_diffs, metrics}`)

- [ ] **Step 1: Write failing test `test_unified_baseline_diff_ten_must_checks_and_critical_perils()` in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py`**
  - Construct `existing_policy` vs `renewal_quotation` payloads where `Location No.` differs (`Loc 01` -> `Loc 02`), `Situation of Risk` drops `Lot 453`, `Gross Premium` increases `RM 6,840.00 -> RM 6,990.00`, and `FP012B` (`FPO12B`) is present in Existing Policy but omitted in Renewal Quotation.
  - Assert `len(bundle["must_check_rows"]) == 10`, `location_no` status is `"mismatch"`, `situation_of_risk` status is `"mismatch"`, financial diff is exact `Decimal("150.00")`, and dropped `FP012B` peril diff has `severity == "critical"` and `charge_type == "chargeable"`.

- [ ] **Step 2: Run test to verify it fails**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor -k "unified_baseline_diff"`

- [ ] **Step 3: Implement `baseline_diff_engine.py`, move `ai_semantic_review.py`, and remove both old duplicated diff implementations**

- [ ] **Step 4: Run tests to verify pass**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor`
  Expected: PASS.

---

### Task 3: Plan 02 Auto-Test Gate

- [ ] **Step 1: Verify file/function size compliance & AST firewall**
  Run: `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py`
  Confirm every new file under `extraction/` and `comparison/` is `<= 220` lines and no duplicate `_compute_comparison_summary` remains.

---

## MANDATORY CHAT STOP GATE (DO NOT IGNORE)
> **STOP IMMEDIATELY AFTER TASK 3 PASSES.**
> Report:
> 1. Exact extraction/comparison modules created & old duplicate code deleted,
> 2. Exact pytest counts and line-count verification results,
> 3. Instruct the user clearly: **"Plan 02 is complete and verified. Please open a NEW chat to run Plan 03 (`docs/plans/non-motor-overhaul/03-policy-no-renewal-ledger-and-verification-gates.md`)."**
> **NEVER start Plan 03 in this same chat.**
