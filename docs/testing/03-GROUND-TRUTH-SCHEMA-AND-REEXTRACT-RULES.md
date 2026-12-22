# Ground-Truth Answer Key Schema & Re-Extract Stability Rules

> **Plain-English Purpose:** How do we know with 100% certainty whether RiskLocker extracted a quotation or cover note correctly? We compare what the system produced against a verified **Answer Key** of what a human actually sees on that PDF's real quotation/schedule pages — and we verify that clicking **Re-detect** never changes those facts or corrupts the Renewal Ledger.

---

## 1. The Human-Reader Extraction Standard (Mandatory)

When a human insurance agent opens a 10-page or 100-page Quotation or Cover Note, they do **not** treat every number in the entire PDF as something the customer bought:

1. **Read the Operative Schedule Pages Only:** Focus on the pages showing **this customer's name/company**, **this vehicle** (plate, model, year, engine capacity), **this policy period**, **this quote's actual pricing breakdown**, and **the specific endorsements/riders actually included or quoted for this vehicle** (typically pages 1–3, or the named schedule pages in multi-page Cover Notes).
2. **Strictly Ignore Policy Wording & Legal Boilerplate:** Never pull numbers or coverages out of standard policy wording, terms & conditions, or statutory clauses (for example, `"Third Party Property Damage up to RM 3,000,000"` or `"Illegal activities / exclusions"`).
3. **Strictly Ignore Marketing Brochures & Optional Add-On Menus:** Many insurer PDFs attach pages 5–15 showing promotional leaflets or a full menu of all add-ons the insurer *offers* in general. If the customer did **not** purchase or select them on the schedule/pricing table, they MUST NOT be extracted as active/purchased benefits.
4. **Never Auto-Add Unrequested Benefit Costs:** If Windscreen or another rider is already included inside the insurer's quoted gross/net premium — or is not on the quote at all — the system must NEVER invent or add an extra Windscreen cost on top of the total payable.

---

## 2. Ground-Truth Answer Key Schema (Per Test PDF)

Every document in the local test vault (`.qc-tmp/corpus-vault/ground-truth/<insurer-slug>/<case-id>.json`) stores one verified Answer Key with these exact sections:

```json
{
  "case_id": "stmb_comp_ev_noplate_01",
  "pdf_rel_path": "pdfs/takaful-malaysia/stmb_comp_ev_noplate_01.pdf",
  "insurer_slug": "takaful-malaysia",
  "doc_type": "quotation | quotation_ref | covernote | renewal_notice",
  "page_count": 12,
  "operative_pages": [1, 2],
  "ignored_pages_reason": "Pages 3-12 are standard Takaful certificate wording and brochure leaflets.",
  "scenario_tags": ["ev", "unplated", "agreed_value", "llp_only", "discount_5pct"],

  "expected_identity": {
    "customer_name": "EXACT CUSTOMER OR SDN BHD NAME",
    "client_type": "Individual | Company",
    "id_or_brn": "NRIC OR NEW/OLD BRN",
    "vehicle_no": "PLATE OR N/A",
    "vehicle_type": "Car | NonSaloonCar | CompanyCar | Motorcycle | EVSaloonCar | EVNonSaloonCar | EVCommercial | Lorry",
    "car_brand": "BYD",
    "car_model": "SEAL PERFORMANCE",
    "manufacture_year": 2025,
    "car_age_years": 1,
    "engine_capacity_value": "390",
    "engine_capacity_unit": "kW"
  },

  "expected_policy_terms": {
    "coverage_type": "Comprehensive | Third Party Only | Third Party, Fire & Theft",
    "cover_period_start": "2026-12-15",
    "cover_period_end": "2027-12-14",
    "valuation_type": "Agreed Value | Market Value | None",
    "sum_insured": "175000.00",
    "ncd_percent": "55.00",
    "excess_amount": "0.00",
    "compulsory_excess": "0.00",
    "authorized_driver": "All Driver | Named Driver"
  },

  "expected_costing": {
    "gross_premium": "4200.00",
    "sst": "336.00",
    "stamp_duty": "10.00",
    "total_underwriter_payable": "4546.00",
    "expected_default_include_road_tax": true,
    "expected_default_include_runner_fee": true,
    "motor_discount_pct": "0.00",
    "quotation_discount": "0.00"
  },

  "expected_benefits": {
    "expected_foc_benefits": [
      { "concept": "towing", "limit": "50 km" }
    ],
    "expected_purchased_addons": [
      { "concept": "windscreen", "limit": "RM 5,000.00", "cost": "750.00", "already_included_in_underwriter_total": true }
    ],
    "must_not_extract_benefits": [
      "strike-riot-civil-commotion",
      "flood-relief-allowance"
    ]
  },

  "expected_ledger_routing": {
    "expected_action": "create_new_tenure | match_existing_tenure | close_win_and_chain | hold_conflict",
    "expected_stage_after_upload": "Quotations | Close - Win | Hold Conflict"
  }
}
```

---

## 3. Automated Pass / Fail Scoring Rules

A test PDF **PASSES** only if **100%** of these checks succeed with **zero manual staff corrections** (aside from Road Tax/Runner Fee toggle and BNI/Subagent):

1. **Identity Exactness:** Customer/business name (display punctuation `&`, `-`, `/` preserved; loose match-key matching ignores punctuation/`SDN` truncation; MMIP `727804-H` & placeholder labels/`DOB`-as-`issue_date` rejected), vehicle type, model, manufacture year / car age, capacity value + exact unit (`cc`, `kW`, `KG`, `TON`), and plate (or `N/A` if unplated — never chassis inside `vehicle_no`) read via Pure Gemini Image Vision (no local OCR fallback) match the Answer Key.
   - **EV Capacity & Road Tax Guardrails:** For Electric Vehicles (`EVSaloonCar`, `EVNonSaloonCar`, `EVMotorcycle`), legacy insurer `Cubic Capacity` / `Capacity CC` placeholder numbers (e.g. `9400`, `9999`) are strictly rejected and never coerced into `kW`/`W`; passenger EVs (`EVSaloonCar`, `EVNonSaloonCar`) enforce a `>= 25 kW` (`>= 25,000 W`) plausibility floor (`VehicleCapacityParser.is_plausible_for_vehicle`), self-healing poisoned vehicle specs when a later PDF supplies valid `kW`/`W`. `calculate_road_tax()` evaluates EVs directly on the 2026 ZEV schedule in Watts/kW before DB rule lookup, and 0-session non-commercial renewal tenures inherit/fall back to `TrackedVehicle` specs (`engine_cc`, `vehicle_type`, `ownership_type`) when computing JPJ road tax.
2. **Policy & Money Exactness (To the Exact Sen):** Coverage type, cover dates, valuation type, Sum Insured, NCD %, Excess, Gross Premium, and Total Underwriter Payable match the Answer Key with `0.00` discrepancy.
3. **Purchased Benefits Exactness (Zero Hallucinations, Zero Double-Adds):**
   - Every item in `expected_purchased_addons` is extracted with the exact limit and cost.
   - Zero items from `must_not_extract_benefits` appear as purchased/selected.
   - Total Payable is **never** inflated by double-adding a Windscreen or rider cost that is already inside `total_underwriter_payable`.
4. **Ledger Routing Exactness:** Uploads route via `Plate -> Chassis -> Chronological Calendar Period -> Customer/BRN`; same-cycle earlier quotes bind without shifting ledger start dates backward, `>=330d` historical quotes create historical ledgers, Cover Notes seal `Close - Win` cleanly (both worker & `Assign Ledger`, unlinking stray duplicate CNs), complementary Old<->New SSM BRNs auto-link without false holds, and truly conflicting owner/plate PDFs trigger `HOLD_CONFLICT` with zero DB corruption.
5. **Design 2 Render Parity:** Preview & generated Chromium PDF match 1:1 (`794×1123px` A4 or `794×580px` TPO Compact), max 6 Free Added Coverage, max 24 Box 2 add-ons, exact totals.

---

## 4. The 3-Pass Re-Extract Stability Contract

Because staff are currently afraid to click **Re-detect** out of fear it will corrupt values or overwrite the Renewal Ledger, every PDF in the test pack must pass this 3-pass stability test:

| Pass | Action Executed | Required Outcome |
| :--- | :--- | :--- |
| **Pass 1** | Fresh upload from scratch | Matches Ground-Truth Answer Key 100%; routes cleanly to Ledger & Comparison. |
| **Pass 2** | Click **Re-detect** immediately without touching anything | Extracted fields, benefits, totals, and Ledger values remain **100% identical** to Pass 1. |
| **Pass 3** | Staff changes **Road Tax / Runner Fee / Subagent / Discount** in Ledger/Review, then clicks **Re-detect** | Re-detect refreshes PDF facts **without** erasing/overwriting Road Tax, Runner Fee, Subagent, Discount, or verified Ledger identity — and still matches the Answer Key. |

---

## 5. Non-Motor Universal Extraction Safety Contract (`nm_v7_consensus_grounded`)

The isolated Non-Motor portal (`rl_nonmotor`) enforces four hospital-grade invariants with **zero hardcoded insurer/class keyword lists** and **zero regex**:
1. **Universal Geometry + Zero-Shot Vision Classifier:** `document_fingerprinter.py` computes pure language-agnostic density metrics & `layout_signature` (auto-pinning page 1, high-density middle pages, and tail pages); `document_classifier.py` identifies document category, insurer, multi-section Yes/No classes, and brand-new unregistered classes using live DB Studio classes/profiles.
2. **Closed-Loop Cropped Self-Correction (`self_corrector.py`):** Up to 2 bounded retry cycles triggered automatically whenever decimal math fails, a critical quote is `"unverified"`, or a value came from a scanned page — attaching `3.5x` DPI `render_cropped_region_jpeg` crops and wiping confirmed hallucinations via `"__NULL__"`.
3. **Blind Dual-Reader Consensus + Strict Abstention Gate (`consensus_verifier.py` -> `blueprint_diff_engine.py`):** High-stakes core + `is_must_check` fields are re-read blind (without Pass 1 values). Disagreements trigger a zoomed crop tie-breaker; unresolved disagreements set `verification="disputed_abstain"`, which **strictly blocks Green `✓`** and forces **Amber `⚠`** (`review`).
4. **Option A Instant Auto-Learning + Option B Plain-English AI Rule Coach (`auto_learning_service.py`):** Staff `Fix` immediately records an active `correction_example` scoped to `layout_signature`, and staff `Keep` records an equivalence `clause_alias` pair that suppresses that false mismatch on future comparisons. Admins can trim/disable/delete any rule or explain changes in plain English (`POST /api/non-motor/studio/learned-patterns/{id}/coach` & `/coach-new`), keeping full `revision_history`.
