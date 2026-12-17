# Non-Motor Hybrid Multimodal Extraction, Grounding & Diff Rules

> **Core Invariant:** Extract commercial Non-Motor PDFs strictly via **Zero-Regex Hybrid Multimodal Gemini Extraction** (`nm_v5_hybrid_grounded` in `backend/app/non_motor/extraction/`) using the `non_motor_only` AI Fleet lane. Zero `import re` exists anywhere in Non-Motor extraction or comparison; PyMuPDF + `pdfplumber` text/tables are permitted **solely** in `page_telemetry.py`, `page_grounder.py`, and `pdf_occurrence_finder.py` to feed structured layout text alongside high-res page images and to deterministically verify exact physical page numbers.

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
- **Seeded Chargeable Perils:** `FP003` (`P003`, Storm/Tempest), `FP004` (`P004`/`FPO04`, Flood), `FP005A` (`P05C`, Explosion), `FP006B` (`P06B`, Impact Damage), `FP007B` (`P07B`, Bursting/Overflowing of Water Tanks, Apparatus or Pipes), `FP008V` / `FP008B` (Water Tanks/Apparatus variants), `FP012B` (`FPO12B`/`P12B`, Riot, Strike & Malicious Damage), `FP013` (`P009`, Bush/Lalang Fire), and `FEA01` classify as `chargeable` (surfacing **Critical** alerts if omitted on renewal) without cross-peril alias collisions (e.g. `P004` Flood and `P009` Bush/Lalang Fire stay distinct), while `FC*` default to `clause`/`free`, `FW*` to `warranty` (**Attention**), `F-PL*` to `extension`, and exclusions to `exclusion`.
- **Configurable Family Prefix Matching:** Each rule in `/non-motor/settings` (`nm_clause_rules.match_base_prefix`) toggles whether base-family variants (e.g. `FP006` ↔ `FP006B`) match automatically or require exact code/alias match.

### Rule 4 — Malaysian Commercial Invoice, Stamp Duty & Real `Decimal` Math Gate (`math_auditor.py`)
- Malaysian commercial e-Invoices and schedules often list `Stamp Duty` **before** `Service Tax` and may include an `Adjustment Amount` (`RM 0.00` or rounding adjustment), **and Stamp Duty is NEVER subject to Service Tax**:
  - Extract `basic_premium`, `extensions_total`, `discount_or_loading`, `gross_premium`, `service_tax_pct`, `service_tax_amount`, `stamp_duty`, `adjustment_amount`, and `total_payable` (never overwriting `basic_premium` with `gross_premium`).
  - Verify strictly in Python `Decimal` (`run_decimal_math_audit`):
    - `(gross_premium * service_tax_pct / 100).quantize(Decimal("0.01"))` within `<= 0.05` of `service_tax_amount`.
    - `(gross_premium + service_tax_amount + stamp_duty + adjustment_amount).quantize(Decimal("0.01"))` within `<= 0.05` of `total_payable`.
    - `basic_premium + extensions_total +/- discount_or_loading` consistent with `gross_premium` (catching omitted rebates or collapsed `basic == gross`), and `sum(coverage_items.sum_insured)` within `<= 1.00` of `total_sum_insured`.

### Rule 5 — Hybrid Text + Vision Scout, 4-Page Parallel Passes, Page Grounding & Independent Reviewer (`page_triage.py`, `vision_runner.py`, `page_grounder.py`, `reviewer_pass.py`)
- **Direct Hybrid (`<= 8 pages`) & Visual+Text Scout (`>= 9 pages`):** PDFs > 8p render readable thumbnails (`scale=1.5`) paired with text snippets (`10p` batches) to skip promo brochures/PDS/boilerplate while keeping up to **`40` operative pages** (`MAX_OPERATIVE_PAGES = 40`) under a **strict disjoint partition invariant** (`read + skipped == total_pages`).
- **4-Page Focused Parallel Passes (`OPERATIVE_BATCH_SIZE = 4`):** Each chunk sends `=== PHYSICAL PAGE N OF M ===` layout text + `pdfplumber` tables + high-DPI JPEG images (`scale=2.2` digital / `2.9` scanned) with the document parts BEFORE the prompt, split across 3 parallel passes (`core_risk`, `property_financials`, `perils_clauses`) with the Checkbox Peril Grid rule enforced.
- **Deterministic Physical Page Grounding (`page_grounder.py` & `pdf_occurrence_finder.py`):** Every field/item carries an `evidence_quote` verified against physical pages `1..N` in Python (`text_verified` | `visual` | `unverified`); hallucinated/skipped pages and unfound fallback dumps are rejected.
- **Independent Reviewer Pass (`reviewer_pass.py`):** Automatically audits math anomalies, missing/unverified core fields, stacked endorsements, and Renewal Quotation dates on a separate fleet key (`exclude_slot_ids`) with fallback when only 1 key exists.
- **Chronological Endorsement Reconciliation (`batch_merger.py`):** Zero-due endorsements (`TOTAL DUE: RM 0.00`) stacked on top of a base policy schedule never overwrite non-zero Base Schedule / Invoice premiums or totals.

### Rule 6 — Two-Stage Zero-Regex Semantic Comparison (`nm_compare_v2_nli`) & Isolated Non-Motor Copilot
- **Stage 1 Deterministic Candidate Alignment (`semantic_matcher.py`, `formatters.py`, `baseline_diff_engine.py`, `pair_diff_helper.py`):**
  - Evaluates **per-slot** policy period continuity (`evaluate_period_continuity_by_slot`: `renewal_quotation` and `renewal_policy` independently so a continuous Renewal Policy never masks an overlapping Quote period) and marks valid `Continuous (+1d)` renewals as `"match"` (never red).
  - Emits **per-slot** `Decimal` financial deltas (`delta_by_slot`) for `sum_insured_totals`, `gross_premium`, and `total_due`, includes `construction_class` (`11` Must-Check rows), and flags `Insurer` / `Policy / Quote No.` as `expected_to_differ` (`is_material=False`).
  - Normalizes cosmetic formatting without regex (`NO. 2` ↔ `2`, `&` ↔ `and`, `Jln` ↔ `Jalan`, `SDN. BHD.` ↔ `Sdn Bhd`, `24/05/2026` ↔ `24.05.2026`) while strictly preserving numbers and negation tokens (`including` vs `excluding`).
  - Auto-aligns disjoint coded-vs-uncoded perils with identical normalized titles (e.g. `P003 Storm & Tempest` ↔ `Storm, Tempest`) and pairs remaining unmatched perils/clauses by base-family code or core-token Jaccard/containment overlap (e.g. `Flood Endorsement` ↔ `Flood damage`).
- **Stage 2 Focused Flash-Lite NLI Judge (`ai_semantic_review.py`, `verdict_reconciler.py`, `purpose="non_motor_compare"`):**
  - Sends **only** the compact JSON diff packet (differing fields + provenance quotes, candidate peril pairs, unmatched perils/clauses, differing property items, endorsements, and read-only Phase 1 `math_audit` snapshots) with `temperature=0.0`, `maxOutputTokens=8192` — **no** multi-PDF inline dump. An optional bounded visual check attaches at most **2** rendered JPEG pages (fetched lazily) only when `needs_visual_check` is returned.
  - Classifies each candidate via **bidirectional entailment** (`forward_entails`, `backward_entails`) into `equivalent` | `minor_wording` | `material_diff` (downgrading inconsistent `equivalent` verdicts when either entailment flag is `false`).
  - **`math_audit` Tax Contradiction Guard (`apply_math_audit_guard`):** Suppresses AI findings contradicting verified Python `Decimal` math audits or claiming Malaysian Stamp Duty should be taxed.
  - **Uniform Reconciliation & Unified Issue Counts (`reconcile_comparison_verdicts`, `compute_unified_issue_counts`, `ledger_sync_service.py`):** Applies verdicts by canonical `key` across `must_check_rows`, `field_diffs`, `property_item_diffs`, `peril_diffs` (merging `equivalent`/`minor_wording` pairs into one row), `pair_views`, and `amendment_report_builder.py`; suppresses `chargeable_peril_missing`, `insured_mismatch`, and `policy_vs_quote_mismatch` warnings when resolved semantically; prints **all** differing fields in `policy_vs_quote_mismatch` (no `[:4]` truncation); and drives `mismatch_count` / `critical_alert_count` from one shared `issue_counts` summary.
- **Autonomous Non-Motor Copilot (`backend/app/non_motor/copilot/`):** Replaces legacy session chat with persistent `nm_copilot_threads` / `nm_copilot_messages`, read-only `nm_*` SQL queries, PDF inspection, sandboxed Python, Brain memories/skills, and downloadable/new-tab-previewable `.md` / `.pdf` artifacts.
