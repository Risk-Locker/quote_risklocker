# Non-Motor Portal — Master Handoff Dossier (Phase 1 Done → Phase 2 & Phase 3)

> **For the incoming AI:** Read this entire file before touching a single line of code. Do **NOT** skim, do **NOT** jump straight into shallow implementation, and do **NOT** blindly assume this document or the existing codebase is flawless. Challenge assumptions, do your own fresh web research where specified, read the exact target files & skills listed below, and verify everything against real evidence.

---

## 1. Owner Expectations & Non-Negotiable Mindset

1. **Think first, analyze first, research first — never jump straight into coding.** The owner explicitly rejected shallow, mechanical edits and "just doing what is said." Every design decision must show deep engineering rigor, domain accuracy (Malaysian commercial Non-Motor insurance), and real external research.
2. **Never hardcode single-PDF examples.** The owner has **1,000+ unique PDFs** across different Malaysian insurers and Non-Motor classes (Fire, Burglary, Public/Product Liability, All Risks, PA, Workmen's Comp, CAR, Marine, Fidelity, etc.). Any example below (e.g., `Flood Endorsement` vs `Flood damage`, `JKF000133`) is **illustrative only** — solve the underlying semantic/structural class of problem.
3. **Use the internet (`search_web`) and installed skills actively** — especially:
   - `systematic-debugging` (before fixing comparison/PDF bugs)
   - `product-and-system-impact-gate` (before changing rules/architecture)
   - `impeccable` (`SKILL.md`, `reference/operate.md`, `reference/craft-floor.md`) + `design-taste-frontend` / `high-end-visual-design` (for Phase 3 UI/UX)
   - `verification-before-completion` (before claiming anything passes)
4. **Do NOT ask the owner to upload individual PDFs from their 1,000-PDF library.** Instead, inspect live sessions strictly **read-only** via the browser (pausing if redirected to `/login` so the owner can sign in — never bypass auth or mutate production), or use an isolated DB clone per `AGENTS.md`.
5. **Honor `AGENTS.md` invariants:**
   - **Default: 0 subagents** (single-agent execution). Do not launch parallel subagent swarms.
   - **Strict Motor ↔ Non-Motor isolation:** Never import Motor ORM/models (`app.models.tables`), `app.extraction`, or `app.rendering` inside `backend/app/non_motor/`. Keep `tests/security/test_portal_isolation_boundary.py` green.
   - **Money & tax precision:** Backend Python `Decimal` only (`ROUND_HALF_UP`). React never computes totals or taxes.
   - **Zero regex policy parsing:** `import re` / `from re` is AST-banned across `backend/app/non_motor/{extraction,comparison}/*.py`.
   - **Scoped `.get_text(` allowlist:** Owner approved `.get_text(` **only** in `{"page_telemetry.py", "page_grounder.py", "pdf_occurrence_finder.py"}` (for multimodal text-layer input and deterministic physical page grounding).
   - **Models:** Keep `ALLOWED_PRODUCTION_MODELS = frozenset({"gemini-3.1-flash-lite", "gemini-3.5-flash-lite"})` (`backend/app/extraction/model_discovery_service.py:25`). Design prompts/pipelines to be crisp, small-scope, and accurate on Flash-Lite via parallel passes + verification via `AiFleetGateway` (using `exclude_slot_ids` for independent verification when multiple keys exist).
   - **No `window.alert`/`confirm`/`prompt`.**
   - **Never commit, push, or merge to `main` without explicit owner confirmation.**
   - **Do NOT claim "all okay" or "0 issues"** without actually running and observing the full verification suite.
   - **Module hygiene:** Keep Python modules concise (`<= 250` lines), TSX components concise (`<= 220` lines), functions concise (`<= 45–50` lines).

---

## 2. Exact Git & Working-Tree State (`v34.5`)

- **Active branch:** `v34.5` (base commit `d939252`, already merged into `main` @ `9052ae4`).
- **All Phase 1 changes below are UNCOMMITTED in the working tree on `v34.5`. Do NOT revert or overwrite them.**

### A. Phase 1 Files (DONE & Unit-Test Verified)
| File | Status | Purpose |
| :--- | :--- | :--- |
| `backend/app/non_motor/extraction/page_telemetry.py` (`165L`) | Modified | `PyMuPDF` + `pdfplumber` per-page text/table markdown (`extract_page_texts_and_tables`), scanned-page detection (`char_count < 40`), high-res JPEG renderer (`render_page_images_for_extraction`, `scale=2.2` digital / `2.9` scanned, auto downscale `<= 900KB`), triage thumbnails upgraded to `scale=1.5`, `jpg_quality=78`. |
| `backend/app/non_motor/extraction/page_triage.py` (`249L`) | Modified | `DIRECT_NATIVE_PAGE_LIMIT=8`, `MIN_TRIAGE_PAGES=9`, `TRIAGE_BATCH_SIZE=10`, `MAX_OPERATIVE_PAGES=40` (up from 20), `MAX_DIRECT_PAGES=60`. Sends 400-char text snippets with `[PHYSICAL PAGE N OF M]` thumbnails, doc-first/prompt-last, returns `page_roles`, enforces `_enforce_partition` (`operative` + `skipped` strictly disjoint covering `1..total_pages`). |
| `backend/app/non_motor/extraction/math_auditor.py` (`176L`) | **New** | Pure Python `Decimal` math gate (`parse_decimal_amount`, `run_decimal_math_audit`): (1) Service Tax on Gross Premium **excluding** Stamp Duty (default 8%, `<= 0.05` tol); (2) `Gross + Tax + Stamp + Adj == Total Payable`; (3) `Basic + Ext +/- Discount == Gross` (flags `missing_discount_or_rebate`, `missing_extensions_or_loading`, and `basic_equals_gross_anomaly` when item prem sum `< basic`); (4) `sum(coverage_items.sum_insured) == TSI` (`<= 1.00` tol). |
| `backend/app/non_motor/extraction/page_grounder.py` (`195L`) | **New** | Deterministic LangExtract-style grounding: verifies `evidence_quote` / value against physical pages `1..N` (`text_verified` | `visual` | `unverified`). Populates `policy_summary_provenance`, `premium_breakdown_provenance`, and `page_number` / `all_pages` / `verified` on all list items. Rejects hallucinated/skipped pages (`page_number=None`). |
| `backend/app/non_motor/extraction/extraction_prompts.py` (`111L`) | **New** | `SYSTEM_INSTRUCTION` (physical page index only, verbatim `evidence_quote`), Pass A (`core_risk` — new renewal period rule, stacked endorsement latest-truth rule, insured vs interested parties split), Pass B (`property_financials` — basic vs gross, Malaysian Stamp Duty rule, `RM 0.00` endorsement guard), Pass C (`perils_clauses` — restored visual checkbox peril grid rule, chargeable vs free), plus `build_reviewer_prompt`. |
| `backend/app/non_motor/extraction/reviewer_pass.py` (`93L`) | **New** | Independent verification call (`maybe_run_reviewer_pass`) on up to 6 key operative pages using `exclude_slot_ids` (separate API key, falls back cleanly on `no_eligible_keys`). Triggers on failed math audit, missing/unverified core scalar fields, endorsements present, or Renewal Quotation period check. Re-runs math audit + page grounding after patching. |
| `backend/app/non_motor/extraction/vision_runner.py` (`243L`) | Modified | `OPERATIVE_BATCH_SIZE=4` (down from 20), doc-first/prompt-after, `system_instruction`, `temperature=0.0`, `maxOutputTokens=8192`, `ThreadPoolExecutor(max_workers=3)` with `threading.Lock()` for telemetry, role-based pass routing, strict `_assemble_full_page_logs` (drops AI-hallucinated skipped page numbers so `read + skipped == total_pages`), schema `nm_v5_hybrid_grounded`. |
| `backend/app/non_motor/extraction/batch_merger.py` (`245L`) | Modified | Captures `field_evidence` & `evidence_quote`, calls real `run_decimal_math_audit` instead of faking `bool(total_payable)`, supports `preserve_evidence=True`, stops blindly forcing uncoded zero-fee perils to `"chargeable"`. |
| `backend/app/non_motor/extraction/__init__.py` (`104L`) | Modified | Exports new helpers (`extract_page_texts_and_tables`, `render_page_images_for_extraction`, `ground_extracted_payload`, `run_decimal_math_audit`, `parse_decimal_amount`). |
| `backend/app/non_motor/comparison/pdf_occurrence_finder.py` (`87L`) | Modified | Searches **actual PDF text** via `page_grounder` (`exact=True`), validates `ai_citations` (`exact=False`), falls back to `page_logs` only for scanned pages or when `pdf_bytes is None`, and returns `[]` instead of leaking fake `fallback_pages` (`policy_summary.source_pages`). |
| `backend/app/non_motor/comparison/amendment_report_builder.py` (`184L`) | Modified | Line 62 changed `"exact": True` → `"exact": False` for unverified AI citations. |
| `tests/non_motor/test_non_motor_sessions_and_ai_scope.py` | Modified | Updated AST guard (`.get_text(` allowlist), updated occurrence finder & extraction tests, added 4 new tests (`math_auditor`, `page_grounder`, `page_logs` strict partition & 40p cap, `reviewer_pass` `exclude_slot_ids` + fallback). |
| `docs/non-motor/01-EXTRACTION-SCHEMA-AND-VISION-RULES.md` | Modified | Documented `nm_v5_hybrid_grounded`. |

- **Phase 1 verification already passed:**
  - `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py` → **27 passed** (`38.35s`, mocked Gemini gateways).
  - `.\.venv\Scripts\python.exe commands\verify-brain.py` → **PASS**.
- **Phase 1 caveat (important):** Phase 1 has **not** yet been run against real live Gemini API calls (only mocked unit tests). Before committing/deploying, also audit one subtle edge case in `reviewer_pass.py:79-80` (if `field_evidence_patch` is partial, it replaces `_summary_field_evidence` with only patched keys — fine because `ground_extracted_payload` re-verifies all values against PDF text, though merging prior quotes into `ev_patch` is even cleaner so previously verified quotes are kept!).

### B. 4 Pre-Existing Uncommitted Frontend Files (From Prior Turn — Do NOT Blindly Revert)
- `frontend/src/components/non-motor/NonMotorSessionsView.tsx` (`max-w-[1440px]` → `w-full max-w-full min-w-0`)
- `frontend/src/components/non-motor/ledger/LedgerDealsTable.tsx` (removed fixed `min-w-[...]` widths & tightened padding)
- `frontend/src/components/non-motor/trash/NonMotorTrashView.tsx` (`max-w-5xl` → `w-full max-w-full min-w-0`)
- `frontend/e2e/non-motor-portal.spec.ts` (added `Open` button viewport check + `scrollWidth - clientWidth <= 2` assertion)

---

## 3. Forensic Evidence From Live Production Session

**URL:** `https://quote.risklocker.com/non-motor/sessions/7737781e-f1cc-423b-ba35-199f6dd4e5ce` (inspected strictly read-only on `2026-12-17`, running `d939252` prior to Phase 1).
- `01 Existing Policy`: `20250625_JKF000133_25-01_Fire_Policy_Liberty.pdf` — `46p · 595 KB · 70,838 tok · 68s`
- `02 Renewal Quote`: `20260519_JKF000133_26-02_RenewalQuotation_R4_Liberty.pdf` — `4p · 293 KB · 5,837 tok · 10s`
- `03 Renewal Policy`: `20260608_JKF000133_26-02_Fire_Policy_Liberty.pdf` — `69p · 1.4 MB · 97,172 tok · 77s`

### Live Bugs Observed (And Where Each Is Addressed)
| Live Bug | Phase | Exact Code Cause |
| :--- | :--- | :--- |
| `p.11–p.16` silently skipped on 46p & 69p PDFs (`FPL1` dropped) | **Phase 1 (fixed)** | `MAX_OPERATIVE_PAGES = 20` |
| Contradictory page counts (`26 read · 20 skipped` above `Skipped (26)` = 52 ≠ 46; `26 + 49 = 75 ≠ 69`) & cited skipped `p.13` | **Phase 1 (fixed)** | `_assemble_full_page_logs` kept hallucinated page numbers |
| False Service Tax math (`(13,135.47 + 10.00 Stamp Duty) * 8% = 1,051.64` vs exact `1,050.84`) | **Phase 1 (fixed in extraction); Phase 2 (guard in AI review)** | Fake `_math_verified = bool(total_payable)`; Stamp Duty is never taxed in Malaysia |
| Missing 10% rebate on `01`, collapsed `Basic == Gross` on `03`, wrong Quote period `2025–2026`, old pre-endorsement address on `01` | **Phase 1 (fixed in prompts + math auditor + reviewer pass)** | 20p monolithic Flash-Lite call, no layout text, no verification pass |
| **False `Continuous (+1d)` badge on `02 Quote`** (even though Quote showed `2025–2026` same year as Existing!) | **Phase 2 (OPEN)** | `formatters.py:59-76` checks `("renewal_policy", "renewal_quotation")`, returns on first slot, applies to BOTH |
| **`Policy Period` always flagged `mismatch` (red)** even when `Continuous (+1d)` | **Phase 2 (OPEN)** | `baseline_diff_engine.py:164-173` runs `values_semantically_equal` on `"2025→2026"` vs `"2026→2027"` |
| **Wrong delta badges on Column `03 Renewal`**: shows Quote's deltas (`-2,862,171.54` / `-3,376.43` / `-3,646.56`) instead of Renewal's (`-2,862,169.54` / `-3,346.79` / `-3,614.55`) | **Phase 2 (OPEN)** | `baseline_diff_engine.py:74-75` picks ONE `primary` delta (`Existing → Quote`); frontend prints it on both Col 2 & Col 3 |
| **16 Chargeable Peril rows instead of 8** (8 red `Missing` coded `P003`/`FPL1` + 8 yellow `Newly added` uncoded `Storm, Tempest`/`Public Liability Extension`) | **Phase 2 (OPEN)** | `baseline_diff_engine.py:117` & `pair_diff_helper.py:30` key by `canon or "TITLE:..."`; `match_base_prefix=False`; no semantic matching |
| **Literal diff spam**: `2, 2A...` vs `NO. 2, 2A...`; `24/05` vs `24.05`; `C1A` vs `C1A Brick...`; `Insured Name` with parenthetical banks vs `Interested Parties`; `Policy / Quote No.` flagged yellow `DIFF`; `Flood Endorsement` vs `Flood damage` vs `Flood` | **Phase 2 (OPEN)** | `formatters.py:79-97` `values_semantically_equal` does exact `==`; `_apply_ai_verdicts` (`baseline_diff_engine.py:186-199`) only touches `must_check_rows` via exact lowercase label match |
| **Top banner says `(5 field(s))` but only prints 4** | **Phase 2 (OPEN)** | `ledger_sync_service.py:192` slices `diffs_qp[:4]` |
| **Comparison dumps up to 48 raw PDF pages + 3 full JSONs** (up to 27 MB raw / ~36 MB base64, risking Gemini 20 MB inline limit) into 1 Flash-Lite call | **Phase 2 (OPEN)** | `ai_semantic_review.py:106-153` |
| **Conflicting `DEFAULT_CHARGEABLE_RULES`** (`FP013` titled `"Bush / Lalang Fire / Flood Peril"` overlapping `FP012B`; `FP008V` → `P07B`) | **Phase 2 (OPEN)** | `clause_classifier.py:11-20` |
| **5 stacked header bars (~350–370px, ~38–40% of viewport height)** | **Phase 3 (OPEN)** | `NonMotorToolbar.tsx` + `DealProgressStepper.tsx` + `AppShell` |
| **Cramped ~280px columns** → mid-word wrapping (`KOMERSIA/L`, `chargeab/le`), truncated headers (`CORE SCHEDULE & M...`), labels repeated 3× | **Phase 3 (OPEN)** | 3 bordered `DocumentSlotColumn` cards instead of flat single-label matrix |
| **Pink/yellow/green washes & yellow `<mark>` spam & box-in-box nesting** | **Phase 3 (OPEN)** | `AlignedTrackRow.tsx`, `PerilsAndClausesTrackSections.tsx`, `TokenDiffText.tsx`, `IssueDiffCard.tsx`, `NonMotorAnalysisPanel.tsx`, `VerificationWarningsBanner.tsx`, `LedgerDealsTable.tsx` |
| **All 8 sections expanded by default** + `Property Items` shows `1 item(s)` stacked over `2 item(s)` + `Construction` missing from backend `must_check_rows` | **Phase 3 (OPEN)** | `useNonMotorWorkspaceLayout.ts:55` (`sectionCollapsed = {}`) |
| **Zero page badges (`p.X`)** on Core Schedule, Parties, or Chargeable Perils | **Phase 3 (OPEN)** | Provenance from Phase 1 (`policy_summary_provenance` / `premium_breakdown_provenance`) not yet rendered |
| **PDF drawer squishes columns to ~150px slivers AND iframe rendered dark/blank** | **Phase 3 (OPEN)** | `useNonMotorWorkspaceLayout.ts` split widths + investigate `NonMotorPdfDrawer.tsx` iframe headers/CSP/cookies (`frame-ancestors`, `X-Frame-Options`, `Content-Disposition`, `SameSite`) |
| **Floating red Copilot FAB overlaps Column 03 values** | **Phase 3 (OPEN)** | `GlobalNonMotorCopilot.tsx` fixed bottom-right over workspace without safe padding/docking |
| **Inconsistent issue counts** (`Issues Triage (9)`, `9 Diffs`, stepper `8`/`9`, only `2` findings shown) | **Phase 2 + 3 (OPEN)** | `ledger_sync_service.py` vs `baseline_diff_engine.py` vs frontend count formulas |
| **Raw internal UUIDs & `0t` tokens exposed** (`05f608a5-...::gemini-3.1-flash-lite`) | **Phase 3 (OPEN)** | `ExcessesAndAuditTrackSections.tsx` |

---

## 4. Confirmed Owner Decisions (Locked — Do NOT Re-Ask)

1. **Option B (Phased):** Phase 1 (done) → **Phase 2 (Semantic Comparison)** → **Phase 3 (Editorial UI Redesign)**. Stop and report after Phase 2 before starting Phase 3 (unless owner says to run both).
2. **Exact 11 top-priority fields (fixed scan order at the top of the workspace):**
   1. Policy Period
   2. Gross Premium
   3. Total Due
   4. Location No.
   5. Situation of Risk
   6. Construction
   7. Occupied As
   8. PIAM Code
   9. Description of Property Insured *(actual line items, not just `"N item(s)"`)*
   10. Sum Insured *(per item + Total Sum Insured)*
   11. Benefits Added — split cleanly into **Chargeable** and **Non-Chargeable**
3. **Everything else collapsed by default** (admin codes, full tax math, excesses, standard clauses/warranties, endorsements, per-page logs, `dynamic_sections`).
4. **Stay on `gemini-3.1-flash-lite` / `gemini-3.5-flash-lite`** (multi-pass parallel + verification, zero hardcoded rules).
5. **`.get_text(` allowed only in `page_telemetry.py`, `page_grounder.py`, `pdf_occurrence_finder.py`**; `import re` remains strictly banned in `extraction/` and `comparison/`.

---

## 5. External Research Summary (+ What to Research Next)

Already researched in the previous session:
- **Gemini API PDF/Multimodal docs:** `media_resolution: HIGH` (~1,120 tok/p) or crisp rendered JPEGs for dense tables; **document first, prompt after**; strict JSON + explicit `maxOutputTokens`; physical sequential page index vs printed logical page footers; File API above 20 MB.
- **VPS RAM constraint:** `PyMuPDF==1.25.1` + `pdfplumber==0.11.5` (already in `requirements.txt`) run on CPU with tiny RAM. Do **NOT** add PyTorch-heavy `docling`/`marker` unless the owner wants a separate worker (ClamAV was previously purged to free ~1 GB RAM).
- **`google/langextract` pattern:** Verbatim `evidence_quote` + `page_number` per field, deterministically grounded against actual PDF text (implemented in Phase 1 `page_grounder.py`).
- **Two-Stage Semantic Policy Comparison:** Stage 1 = broad candidate alignment (code/alias + fuzzy token overlap); Stage 2 = bidirectional entailment / NLI verification returning `EQUIVALENT` | `MINOR_WORDING` | `MATERIAL_DIFF`, with adversarial focus on **subtle negations, modifiers (`including` vs `excluding`, `may` vs `shall`), sub-limits, deductibles, and timeframes**.

**Required fresh research for the incoming AI:**
- Before **Phase 2**: run `search_web` on (a) Malaysian Fire / General Insurance standard peril codes & cross-insurer variations (PIAM / Liberty `P003`/`FP003`/`F-PL1` vs Allianz/Lonpac/Etiqa/QBE) so we never hardcode wrong aliases like `FP013 = Flood`, and (b) structured NLI / two-stage contract diffing prompts for small Flash-class LLMs.
- Before **Phase 3**: run `search_web` on (a) Awwwards-level Swiss editorial / high-density fintech & legal comparison UIs (Linear, Attio, Stripe, Vercel, Harvey AI, Ironclad, Spellbook), and (b) Golden Ratio (`1 : 1.618`) & Rule of Thirds (`1/3 : 2/3`) layout proportions for data-dense workspace apps.

---

## 6. Phase 2 Blueprint — Two-Stage Semantic Comparison

Target files: `backend/app/non_motor/comparison/{formatters,baseline_diff_engine,pair_diff_helper,ai_semantic_review}.py`, new `semantic_matcher.py` (`<= 220L` in `backend/app/non_motor/comparison/`), `backend/app/non_motor/extraction/clause_classifier.py`, `backend/app/non_motor/ledger/ledger_sync_service.py`, `backend/app/non_motor/sessions/comparison_orchestrator.py`.

1. **Per-slot continuity & `Policy Period` status (`formatters.py`, `baseline_diff_engine.py`, `pair_diff_helper.py`):**
   - Return `evaluate_period_continuity_by_slot(slot_payloads)` → `{"renewal_quotation": {"text": ..., "is_mismatch": ...}, "renewal_policy": {"text": ..., "is_mismatch": ...}}` (keep legacy `evaluate_period_continuity` wrapper if any test imports it).
   - For `policy_period` row in `must_check_rows` and `pair_views`: `status = "mismatch"` **only** if `period_gap` / overlap is true — a valid renewal (`Continuous (+1d)`) is **`"match"`** (never red!). For `quote_vs_policy`, check exact same `period_from` and `period_to`.
2. **Per-slot financial deltas (`baseline_diff_engine.py`):**
   - Add `delta_by_slot: {"renewal_quotation": ..., "renewal_policy": ...}` to `sum_insured_totals`, `gross_premium`, `total_due` in `must_check_rows` (keep `delta_text` for backwards compatibility).
   - Keep `Policy / Quote No.` and `Insurer` out of `mismatch` count / red-yellow alerts (expected to differ on renewal!).
3. **Add `construction_class` (`Construction`) to `must_check_rows`** and check existing test assertions (`test_unified_baseline_diff_ten_must_checks_and_critical_perils` at line 644 — update cleanly if row count/keys change).
4. **Two-Stage Semantic Matcher (`semantic_matcher.py` + `ai_semantic_review.py`):**
   - **Stop dumping 48 raw PDF pages into one call!** Remove the 3 × 16-page `build_sub_pdf` inline attachment from `ai_semantic_review.py` (which risks the 20 MB inline limit and floods Flash-Lite). Instead:
     - **Stage 1 (Deterministic Candidate Alignment, zero regex):**
       - Money/SI/dates → exact `Decimal` / parsed `date` equality.
       - Text fields → light token normalization (lowercase, strip punctuation, normalize `&` ↔ `and`, `sdn bhd`, `no.` prefix, `jln`/`jalan`, common stopwords `of/to/for/the/in/on/at/by/with` only as candidate signal — NOT blindly declaring equal if a negation or number changed!).
       - Perils/clauses → group by canonical code/alias/base-family first (`FP006↔FP006B`, `F-PL1↔FPL1`), then pair remaining unmatched coded vs uncoded items (e.g. `P003 Storm & Tempest` vs `Storm, Tempest`; `Flood Endorsement` vs `Flood damage` vs `Flood`) by token Jaccard overlap into candidate pairs.
     - **Stage 2 (Focused Semantic Judge LLM call — structured JSON only, `temperature=0.0`, `maxOutputTokens=8192`):**
       - Send ONLY: (a) differing scalar fields with their `evidence_quote`s + `page_number`s, (b) unmatched/candidate-paired perils & clauses, (c) differing property items, (d) endorsements, and (e) **read-only `math_audit` results from Phase 1** (explicitly instructing the LLM: **NEVER contradict `math_audit` or tax Stamp Duty!**).
       - Classify every candidate pair / field diff using **bidirectional entailment**:
         - `equivalent`: same insurance meaning (`Flood Endorsement` ≈ `Flood damage` ≈ `Flood`, `2, 2A` ≈ `NO. 2, 2A`, `24/05` ≈ `24.05`, `C1A` ≈ `C1A Brick...` if identical class, parenthetical bank list vs `Interested Parties`, missing `-`/`of`/`to`/`for`). → **Silently matched, zero alert.**
         - `minor_wording`: slight expansion/clarification with no coverage/liability change (e.g., `Office` vs `Office Buildings and contents...` without tightening). → **Neutral info note, NOT an error.**
         - `material_diff`: genuine risk/coverage/financial shift (dropped peril, lower limit/SI, changed premium, higher excess, different building/address, flipped negation, missing mortgagee, `ORIX LEASING` → `ORIX CREDIT` if entity differs). → **Flagged with crisp 1-sentence plain-English reason + verified physical `page_number`.**
       - Optional targeted visual check: only attach 1–2 cropped/rendered page images if the judge marks a field `needs_visual_check` (never 48 pages blindly).
5. **Apply semantic verdicts uniformly everywhere (`baseline_diff_engine.py`, `pair_diff_helper.py`, `ledger_sync_service.py`):**
   - Match by canonical `key` (not fragile `by_label.get(label.lower())`).
   - Update `must_check_rows`, `peril_diffs` (merging `equivalent` coded+uncoded pairs into **one single matched row** instead of 16 duplicate rows!), `property_item_diffs`, `field_diffs`, AND `pair_views`.
   - Fix `ledger_sync_service.py:192` (`diffs_qp[:4]` hiding the 5th field when title says `(5 field(s))`).
   - Suppress `chargeable_peril_missing` / `policy_vs_quote_mismatch` / `insured_mismatch` warnings when Phase 2 marked the underlying pair `equivalent` or `minor_wording`.
   - Single source of truth for issue counts: `material_diff_count` drives `Issues Triage`, stepper badges, column headers, and ledger `mismatch_count` / `critical_alert_count`.
6. **Audit `clause_classifier.py:11-20`:** Fix conflicting/wrong `DEFAULT_CHARGEABLE_RULES` descriptions/aliases after verifying Malaysian PIAM Fire codes online.

**Phase 2 Verification Gate:**
- `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py` → 0 failures.
- `.\.venv\Scripts\python.exe commands\verify-brain.py` → PASS.
- Add consolidated unit tests in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py` for: per-slot continuity, per-slot deltas, `Flood Endorsement` vs `Flood damage` / coded `P003` vs uncoded `Storm, Tempest` merging into 1 row, `NO. 2` vs `2` equivalence, `math_audit` tax contradiction guard, and unified issue counts.
- Sync `docs/non-motor/01-EXTRACTION-SCHEMA-AND-VISION-RULES.md`.
- **STOP and report Phase 2 results before touching Phase 3.**

---

## 7. Phase 3 Blueprint — Mathematical, Editorial-Grade UI/UX Redesign (`Operate` Mode)

**Mandatory reads before any UI edit:**
1. `C:\Users\mahmud\.agents\skills\impeccable\SKILL.md`, `reference/operate.md`, `reference/craft-floor.md`
2. `frontend/src/app/globals.css` and `docs/architecture/DESIGN-SYSTEM.md`
3. Present a crisp **layout proportion & token blueprint** (ratios, px widths, type scale, palette) before writing TSX.

### Mathematical Composition (Owner-Requested)
- **Golden Ratio (`φ = 1.618`):**
  - Wide desktop (`>= 1440px`) with docked PDF / AI Review drawer open: **`61.8%` workspace : `38.2%` drawer** (resizable, never below `50%` workspace on docked mode).
  - Medium desktop (`1024–1439px`, e.g. `1107×938`): open PDF / AI Review as a **clean slide-over sheet** (with backdrop) instead of crushing comparison columns into 150px slivers.
  - Modular spacing on `4/8px` grid (`8, 12, 16, 24, 32, 48px`) and crisp typographic hierarchy (e.g. `11px` mono labels/meta · `13px` body values · `15px` section titles · `20px` key figures · `26–28px` page title, `tabular-nums` on all numbers/dates).
- **Rule of Thirds (`1/3 : 2/3`):**
  - Top sticky chrome (header + slim action/view bar): **max `110–125px`** (down from `~360px` / 5 stacked bars!) so **at least 67–80% of the viewport** is immediately dedicated to the comparison matrix on load.
  - Focal hierarchy puts the highest-signal deal verdict + 3-slot pipeline + 11 core fields squarely in the primary upper-middle reading zone.

### Color & Surface Discipline (Anti-Slop)
- **Palette:** Pure white canvas (`#ffffff`), whisper-neutral surface (`#f8f9fa`), crisp 1px hairlines (`#e5e7eb`), deep charcoal ink (`#111318`), muted slate (`#64748b`).
- **STRICTLY BANNED across `frontend/src/components/non-motor/`:** `bg-rose-50`, `bg-amber-50`, `bg-amber-200` highlighter `<mark>`, `bg-emerald-50`, `bg-yellow-*`, `bg-red-*` row fills, gradients, pastel tint washes, loud badge confetti, and box-in-box nesting.
- **Signal:** One restrained crimson accent (`var(--rl-red)`) used **solely** as a `2px` left-edge hairline or `6px` dot for verified `material_diff` rows. `equivalent` rows stay completely calm. `minor_wording` gets a quiet muted info glyph on hover/click only.

### Structural & Functional Fixes
1. **Flat single-label comparison matrix:** Left fixed label column (`~200–220px`) + 3 equal airy columns (`Existing` | `Renewal Quote` | `Renewal Policy`). No repeating labels 3×, no mid-word wrapping (`KOMERSIA/L`, `chargeab/le`), no truncated headers (`CORE SCHEDULE & M...`).
2. **Collapse 5 sticky bars into 1 compact header + 1 slim sub-bar** (`<= 125px` total). Move secondary actions (`Notes`, `Fleet`, `Collapse`, `Re-Read All`) cleanly into minimal controls/overflow.
3. **Top 11 Priority Items (always visible, fixed order from Section 4):** Render actual **Description of Property Insured** lines and **Sum Insured** (per item + total) — not just `"1 item(s)"` stacked over `"2 item(s)"` — and **Benefits Added** split into **Chargeable** and **Non-Chargeable** (1 row per semantic benefit, not 16 duplicates).
4. **Everything else collapsed by default** (`sectionCollapsed` initialized to `true` for secondary sections: `summary`, `premium`, `clauses`, `excesses`, `endorsements`, `audit`).
5. **Quiet inline verified page citations:** Render a subtle `p.4` ghost button beside each value from `policy_summary_provenance`, `premium_breakdown_provenance`, and item `page_number` (skip when `null`/`unverified`). Clicking jumps `NonMotorPdfDrawer` to that exact physical page.
6. **Fix dark/blank PDF drawer iframe (`NonMotorPdfDrawer.tsx`):** Inspect backend PDF streaming headers & Nginx CSP (`frame-ancestors`, `X-Frame-Options`, `Content-Disposition: inline`, `Content-Type: application/pdf`, cookie `SameSite`) and verify the PDF actually renders inside the drawer (or fall back cleanly to `pdf.js` / blob URL if needed).
7. **Fix floating red Copilot FAB overlap:** Add bottom-right safe padding (`pb-20` / `pr-16`) or dock the trigger cleanly so it never covers Column 03 values.
8. **Hide raw internal UUIDs & `0t` tokens:** Show friendly key labels (`Key 1 · 3.5 Flash-Lite`) inside a collapsed debug drawer; never leak raw UUID `slot_id`s onto the main page.
9. **Remove frontend literal `!==` fallback:** `AlignedTrackRow` / matrix rows read strictly from Phase 2's semantic verdict (`equivalent` | `minor_wording` | `material_diff`), with per-slot `delta_by_slot` and per-slot `period_continuity_by_slot`.
10. **Clean `Issues Only` filter & unified issue counts:** Hide empty sections cleanly; remove yellow word-by-word `<mark>` spam from `TokenDiffText.tsx`; unify counts across tab, stepper, and ledger.
11. **Inspect & refine Ledger/Trash/Analysis panel** so the 4 pre-existing full-width uncommitted files blend seamlessly into the same restrained editorial visual system.

**Phase 3 Verification Gate:**
- `npx tsc --noEmit` (in `frontend/`)
- `npm run lint` (in `frontend/`)
- `npm run build` (in `frontend/`)
- `node tests/non_motor/test_subgrid_alignment.mjs` (updated for new matrix structure)
- `.\.venv\Scripts\python.exe -m pytest -q tests/non_motor tests/security/test_portal_isolation_boundary.py`
- `npx playwright test e2e/non-motor-portal.spec.ts --project=chromium` (with screenshots checked at `1107×938`, `1280×800`, `1440×900`)
- `.\.venv\Scripts\python.exe commands\verify-brain.py`
- Update `docs/core/STATE.md` (keep `<= 80` lines) and `docs/non-motor/00-NON-MOTOR-ARCHITECTURE-AND-ISOLATION.md` (and `02` if needed).
- Leave uncommitted and wait for owner visual approval before committing/pushing/merging `v34.5` → `main`.
