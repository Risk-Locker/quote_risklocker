# Non-Motor Zero-Regex Native-PDF Gemini Extraction & Diff Rules

> **Core Invariant:** Read and compare commercial Non-Motor PDFs strictly via **Zero-Regex Native-PDF Gemini Vision** (`backend/app/non_motor/extraction/vision_runner.py` and `backend/app/non_motor/comparison/ai_semantic_review.py`) using the `non_motor_only` AI Fleet lane. Zero `import re` and zero PyMuPDF `.get_text()` copy-paste exist anywhere in Non-Motor extraction or comparison (enforced by automated AST tests).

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

### Rule 5 — Visual AI Page Map, Lossless Sub-PDF Slicing & Underwriter Reconciliation (`page_triage.py`, `page_telemetry.py`, `baseline_diff_engine.py`)
- **Direct Native PDF (`<= 12 pages`) & Visual AI Scout (`>= 13 pages`):** PDFs up to 12 pages go directly as one native `application/pdf` payload in a single Gemini call. Larger packets (13–100p) run visual thumbnail mapping (`page_triage.py`) to skip repetitive boilerplate wording/brochures while protecting Page 1, the first 10 operative pages, and the last 2 tail pages (Invoices / Signatures), then slice selected pages via lossless `fitz.insert_pdf` (`build_sub_pdf`) with original page numbers mapped explicitly.
- **Chronological Endorsement & Financial Reconciliation (`batch_merger.py`):** Zero-due endorsements (`TOTAL DUE: RM 0.00`) stacked on top of a base policy schedule never overwrite non-zero Base Schedule / Invoice premiums or totals; every endorsement and per-page extraction log (`page_logs` + `fleet_calls`) is persisted transparently in `extraction_meta`.
- **Direct Multi-PDF AI Underwriter Comparison (`ai_semantic_review.py`, `amendment_report_builder.py`):** Attaches operative native sub-PDFs of all slots together in one Gemini comparison call so cosmetic formatting/spacing variations are ignored while real differences carry exact page citations.

### Rule 6 — Zero-Regex AI Semantic Review & Isolated Non-Motor Copilot (`ai_semantic_review.py`, `copilot/`)
- **AI Semantic Comparison (`purpose="non_motor_compare"`):** Runs across ready slot JSONs (`existing_policy` ↔ `renewal_quotation` ↔ `renewal_policy`) to surface executive verdict, `whats_better`, `whats_worse_or_risky`, `broker_action_items`, and client update drafts.
- **Autonomous Non-Motor Copilot (`backend/app/non_motor/copilot/`):** Replaces legacy session chat with persistent `nm_copilot_threads` / `nm_copilot_messages`, read-only `nm_*` SQL queries, PDF inspection, sandboxed Python, Brain memories/skills, and downloadable/new-tab-previewable `.md` / `.pdf` artifacts.
