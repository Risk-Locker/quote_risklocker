# Non-Motor Pure Gemini Vision Extraction & Diff Rules

> **Core Invariant:** Read commercial Non-Motor PDFs (1–30+ pages) strictly via **Pure Gemini Image Vision** (`backend/app/non_motor/extraction.py`) using the `non_motor_only` AI Fleet lane (`purpose="non_motor_extraction"`). Never use regex fallbacks and never import Motor `app.extraction`.

---

## 1. The 5 Non-Motor Vision Extraction Rules

### Rule 1 — Risk, Schedule & Invoice Metadata Capture
Extract full commercial identity & property/risk metadata into `policy_summary`:
- **Document & Billing Identity:** `insurer`, `policy_or_quote_no`, `document_type`, `date_of_issue`, `account_code`, `product_code`, `invoice_no`, `replacing_policy_no`, `currency`.
- **Insured & Interest Parties:** `insured_name`, `insured_brn`, `correspondence_address`, `interested_parties` (capture Chargor / Chargee / Bank / Mortgagee / Leasing interest verbatim — e.g. `BCB BERHAD AS CHARGOR AND AMBANK (M) BERHAD AS CHARGEE F.T.R.R & I.`).
- **Risk Location & Occupancy:** `policy_class`, `scope_of_cover`, `location_no`, `risk_location`, `construction_class` (e.g. `1A`, `C1B`), `occupied_as` (e.g. `Office`, `VACANT`, or retail/floor-area qualifiers), `piam_code`, `tariff_group`, `basic_rate`.
- **Period & Totals:** `period_from`, `period_to`, `total_sum_insured`, `total_payable`, `source_pages`.

### Rule 2 — Strict Checkbox Peril Grid Visual Inspection
Malaysian Non-Motor quotations frequently include a full peril menu with tick boxes (`[x]` / `[✓]` vs `[ ]`) and printed excess notes on the right:
- Visually inspect **every** checkbox row.
- Extract **ONLY** ticked/checked perils into `perils_covered` (`[{ code, title, excess_note, page_number }]`).
- Extract **ONLY** excesses/deductibles attached to ticked perils into `excesses_and_deductibles`.
- **Strictly ignore** unchecked/unticked peril rows and their printed excesses (for example, do not extract `Flood (Excess: 1% of TSI or RM2,500)` if the `Flood` box is blank).

### Rule 3 — Perils vs. Clauses vs. Warranties vs. Extensions vs. Exclusions
Support both formats seamlessly:
- **Coded Schedule Format** (e.g., `FP003`, `FP006B`, `FC002B`, `FW1D`, `FW26`, `F-PL1`):
  - Separate `FP*` covered perils into `perils_covered` (while keeping `clauses_and_warranties` categorized accurately).
  - Categorize `FW*` as `"warranty"`, `F-PL*` / extensions as `"extension"`, exclusions as `"exclusion"`, subjectivities as `"subjectivity"`, and `FC*` as `"clause"`.
- **Uncoded Mandatory Clauses Format** (no `FC`/`FW` prefix):
  - Extract each line cleanly into `clauses_and_warranties` with any inline cap/condition stored in `sub_limit_or_note` (e.g., `"*10% of TSI or 2 mil whichever is lower"`, `"*where applicable"`).

### Rule 4 — Malaysian Commercial Invoice & Adjustment `Decimal` Math Gate
- Malaysian commercial e-Invoices and schedules often list `Stamp Duty` **before** `Service Tax` and may include an `Adjustment Amount` (`RM 0.00` or rounding adjustment):
  - Extract `gross_premium`, `service_tax_pct`, `service_tax_amount`, `stamp_duty`, `adjustment_amount`, and `total_payable`.
  - Verify strictly in Python `Decimal`:
    `(gross_premium + service_tax_amount + stamp_duty + adjustment_amount).quantize(Decimal("0.01"))` within `<= 0.05` of `total_payable`.

### Rule 5 — Zero-Regex AI Semantic Comparison & Grounded Chat (`backend/app/non_motor/ai_compare.py`)
When comparing `01 Existing Policy` ↔ `02 Renewal Quotation` ↔ `03 Renewal Policy`:
- **No Regex Clause Diffing:** Comparison runs semantically via Gemini (`purpose="non_motor_compare"`) across the extracted JSONs of all ready slots (works across different insurers, coded vs. uncoded wordings, and all ~300 commercial PDF types), while Python `Decimal` computes exact monetary & percentage deltas.
- **Equivalent Variants vs. Real Diffs:** Harmless code-suffix variants (e.g., `FP006` vs `FP006B`, `FP007` vs `FP007B`, `FP012` vs `FP012B`) are grouped under `equivalent_variants`, while genuine additions, omissions, modified terms, and missing/not-found items surface as crucial broker alerts.
- **2-Pass Vision + Explicit Audit Log (`nm_v3`):** Documents > 8 pages run Pass 1 thumbnail triage (`_triage_pdf_pages`) to skip generic policy-jacket boilerplate while logging `skipped_boilerplate_pages`, then run Pass 2 high-DPI (`2.0x`) extraction capturing `locations_and_risks`, `dynamic_sections`, `not_found_or_missing`, and `uncertain_or_low_clarity`.
- **Session-Grounded AI Chat (`purpose="non_motor_chat"`):** Persists Q&A history in `nm_session_messages`, answering strictly from the session's uploaded PDFs with clickable slot + page citations.
