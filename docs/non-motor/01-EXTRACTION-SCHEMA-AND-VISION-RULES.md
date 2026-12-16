# Non-Motor Pure Gemini Vision Extraction & Diff Rules

> **Core Invariant:** Read commercial Non-Motor PDFs (1–30+ pages) strictly via **Pure Gemini Image Vision** (`backend/app/non_motor/extraction/vision_runner.py`) using the `non_motor_only` AI Fleet lane (`purpose="non_motor_extraction"`). Never use regex fallbacks and never import Motor `app.extraction`.

---

## 1. The 6 Non-Motor Vision Extraction, Classification & Comparison Rules

### Rule 1 — Risk, Schedule & Invoice Metadata Capture (`batch_merger.py`)
Extract full commercial identity & property/risk metadata into `policy_summary`:
- **Document & Billing Identity:** `insurer`, `policy_or_quote_no` (plus `certificate_no`, `document_no`, `cover_note_no` fallbacks normalized in `backend/app/non_motor/domain/policy_identifiers.py`), `document_type`, `date_of_issue`, `account_code`, `product_code`, `invoice_no`, `replacing_policy_no`, `currency`.
- **Insured & Interest Parties:** `insured_name`, `insured_brn`, `correspondence_address`, `interested_parties` (capture Chargor / Chargee / Bank / Mortgagee / Leasing interest verbatim — e.g. `BCB BERHAD AS CHARGOR AND AMBANK (M) BERHAD AS CHARGEE F.T.R.R & I.`).
- **Risk Location & Occupancy:** `policy_class`, `scope_of_cover`, `location_no`, `risk_location`, `construction_class` (e.g. `1A`, `C1B`), `occupied_as` (e.g. `Office`, `VACANT`, or retail/floor-area qualifiers), `piam_code`, `tariff_group`, `basic_rate`.
- **Period & Totals:** `period_from`, `period_to` (flexible durations from days/weeks/months to annual via `backend/app/non_motor/domain/flexible_dates.py`), `total_sum_insured`, `total_payable`, `source_pages`.

### Rule 2 — Strict Checkbox Peril Grid Visual Inspection
Malaysian Non-Motor quotations frequently include a full peril menu with tick boxes (`[x]` / `[✓]` vs `[ ]`) and printed excess notes on the right:
- Visually inspect **every** checkbox row.
- Extract **ONLY** ticked/checked perils into `perils_covered` (`[{ code, title, excess_note, page_number }]`).
- Extract **ONLY** excesses/deductibles attached to ticked perils into `excesses_and_deductibles`.
- **Strictly ignore** unchecked/unticked peril rows and their printed excesses (for example, do not extract `Flood (Excess: 1% of TSI or RM2,500)` if the `Flood` box is blank).

### Rule 3 — DB-Driven Chargeable Perils, OCR Normalization & Clause Categorization (`clause_classifier.py`)
Support coded schedules, uncoded clauses, and OCR quirks uniformly via `nm_clause_rules`:
- **OCR Normalization (`normalize_clause_code`):** Normalizes `FPO12B` (letter `O`) -> `FP012B` (digit `0`) and canonical uppercase trimming before lookup.
- **Seeded Chargeable Perils:** `FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B` (alias `FPO12B`), `FP013`, and `FEA01` classify as `chargeable` (surfacing **Critical** alerts if omitted on renewal), while `FC*` default to `clause`/`free`, `FW*` to `warranty` (**Attention**), `F-PL*` to `extension`, and exclusions to `exclusion`.
- **Configurable Family Prefix Matching:** Each rule in `/non-motor/settings` (`nm_clause_rules.match_base_prefix`) toggles whether base-family variants (e.g. `FP006` ↔ `FP006B`) match automatically or require exact code/alias match.

### Rule 4 — Malaysian Commercial Invoice & Adjustment `Decimal` Math Gate
- Malaysian commercial e-Invoices and schedules often list `Stamp Duty` **before** `Service Tax` and may include an `Adjustment Amount` (`RM 0.00` or rounding adjustment):
  - Extract `gross_premium`, `service_tax_pct`, `service_tax_amount`, `stamp_duty`, `adjustment_amount`, and `total_payable`.
  - Verify strictly in Python `Decimal`:
    `(gross_premium + service_tax_amount + stamp_duty + adjustment_amount).quantize(Decimal("0.01"))` within `<= 0.05` of `total_payable`.

### Rule 5 — 2-Pass Brochure/Boilerplate Triage, Alignment Telemetry & Single-Source Diff Engine (`page_triage.py`, `page_telemetry.py`, `baseline_diff_engine.py`)
- **2-Pass Triage & PyMuPDF Alignment Telemetry:** Documents `>= 4 pages` up to `100 pages` run Pass 1 thumbnail triage (`page_triage.py`) enriched with advisory PyMuPDF layout/tabular/currency telemetry (`page_telemetry.py`) to skip `promotional_marketing_brochure`, `product_disclosure_sheet`, `blank_or_decorative_cover`, and `generic_boilerplate_wording` (`has_deal_specific_data=False`) while always protecting Page 1, tail pages (e-Invoices / Debit Notes / Endorsements), and tabular RM schedules. Pass 2 injects column-aligned text (`|`-separated) alongside 2.0x page images and supports 1-click `Re-Read All Pages (No Skip)` (`?skip_triage=true`).
- **Single-Source 10 Must-Checks (`baseline_diff_engine.py`, `amendment_report_builder.py`):** Produces unified pair-aware `must_check_rows`, property item diffs, peril/clause diffs, exact `Decimal` deltas, and all-page PyMuPDF occurrence locations for `Copy Issues (Notepad/Email/TSV)`.
- **Cycle-Safe Policy-No Uniqueness (`ledger_sync_service.py`, `cycle_and_stage_helper.py`):** Uniqueness is scoped per `(existing_policy_no_norm, COALESCE(existing_period_to, DATE '1900-01-01'))` so auto-rolled next-year renewals sharing the same master policy number never collide; same-cycle duplicates log a non-blocking `duplicate_policy_no` warning with `Open Original Deal` + `Delete Duplicate` actions.

### Rule 6 — Zero-Regex AI Semantic Review & Isolated Non-Motor Copilot (`ai_semantic_review.py`, `copilot/`)
- **AI Semantic Comparison (`purpose="non_motor_compare"`):** Runs across ready slot JSONs (`existing_policy` ↔ `renewal_quotation` ↔ `renewal_policy`) to surface executive verdict, `whats_better`, `whats_worse_or_risky`, `broker_action_items`, and client update drafts.
- **Autonomous Non-Motor Copilot (`backend/app/non_motor/copilot/`):** Replaces legacy session chat with persistent `nm_copilot_threads` / `nm_copilot_messages`, read-only `nm_*` SQL queries, PDF inspection, sandboxed Python, Brain memories/skills, and downloadable/new-tab-previewable `.md` / `.pdf` artifacts.
