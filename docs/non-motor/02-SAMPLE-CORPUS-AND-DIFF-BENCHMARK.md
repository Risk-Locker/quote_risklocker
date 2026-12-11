# Non-Motor Sample Corpus & Diff Benchmark

> **Purpose:** Ground-truth reference built from real Malaysian commercial Non-Motor PDFs provided by the owner. Every upgrade to `backend/app/non_motor/extraction.py` and `backend/app/non_motor/service.py` is verified against these real structures in `tests/non_motor/test_non_motor_sessions_and_ai_scope.py`.

---

## Case A — Matched Renewal Pair (`BCB HEIGHTS SDN. BHD.`, Liberty Fire Enhanced)

### 1. Slot `existing_policy` — Issued Policy `JBNAR-004156` (4 Pages)
- **Insurer:** Liberty General Insurance Berhad (`ORIGINAL` Policy Schedule + e-Invoice)
- **Policy Period:** `07/01/2026 to 06/01/2027` | **Date of Issue:** `07/01/2026`
- **Account / Product / Invoice:** Account `JBAN418` · Product `F-01E` · Invoice `RXTI2601000015`
- **Insured:** `BCB HEIGHTS SDN. BHD.`
- **Location 1:** `S36-02, S37-01, S37-02 & S38-02, Pusat Komersial Visi Medini, Persiaran Medini 2, Bandar Medini Iskandar, 79250 Johore`
- **Risk Specs:** Construction `1A` · Occupied as `Office` · PIAM Code `1204` · Basic Rate `0.032900%`
- **Property Items (`Total Sum Insured: RM 1,000,000.00`):**
  - `1.01` Building (excluding foundation) & extensions: `RM 800,000.00`
  - `1.02` Furniture, fixtures and fittings: `RM 200,000.00`
- **Pricing (`Page 1 & Page 4 e-Invoice`):**
  - Gross Premium `RM 630.00` + Stamp Duty `RM 10.00` + 8.00% Service Tax `RM 50.40` + Adjustment `RM 0.00` = **Total Payable `RM 690.40`**
- **Perils (`5`):** `FP006`, `FP007`, `FP003`, `FP012`, `FP005C`
- **Clauses / Warranties / Extensions (`23`):**
  - Clauses (`20`): `FC002B`, `FC003B`, `FC004`, `FC008`, `FC011`, `FC016A`, `FC018`, `FC020`, `FC027`, `FC028`, `FC029`, `FC031`, `FC040`, `FC041`, `FC042A`, `FCST1`, `FC045`, `FC046`, `FC047`, `FC048`
  - Warranties (`2`): `FW1D` (Restriction of Merchandise <= 50%), `FW26` (Premium Warranty)
  - Extension (`1`): `F-PL1` Public Liability Extension (`Limit: RM100,000 any one accident and in the aggregate`)

### 2. Slot `renewal_quotation` — Quotation `QUOF00009220` (2 Pages)
- **Policy Period:** `07/01/2027 to 06/01/2028` | **Date of Issue:** `11/11/2026`
- **Occupied as:** `Office Buildings and contents - with not more than 50 of the total floor area occupied for retail trading purposes`
- **Scope of Cover:** `De-tariff product covering Fire with Public Liability Extension (Limit: RM100,000 any one accident and in the aggregate).`
- **Items & Pricing:** Identical (`TSI RM 1,000,000.00`, `Gross RM 630.00`, `ST RM 50.40`, `Stamp RM 10.00`, `Adj RM 0.00`, `Total Due RM 690.40`)
- **Expected Semantic Diff vs. `JBNAR-004156`:**
  - **Field Changes:** `Policy Period` (`2026–2027` → `2027–2028`), `Policy / Quote No.` (`JBNAR-004156` → `QUOF00009220`), `Occupied As` expanded, `Basic Rate` / `Invoice No.` present on policy only.
  - **Genuinely Added Clauses (`3`):** `FC010` (*Computer Systems Records*), `FC023` (*Brand, Label and Trademark Clause*), `FC030` (*Vehicle Load Clause*).
  - **Omitted Clauses (`0`):** Zero false removals.
  - **Code-Suffix Variant Matches (`3`):** `FP006 ↔ FP006B`, `FP007 ↔ FP007B`, `FP012 ↔ FP012B`.

---

## Case B — Checkbox Peril Grid Format (`BCB BERHAD` / `AMBANK (M) BERHAD`, Liberty Fire & Perils Quotation)

- **Class / Period:** `Fire` · `22.04.2025 to 21.04.2026` · Date of Quotation `4/22/2025` (3 Pages)
- **Insured & Interest:** `BCB BERHAD AS CHARGOR AND AMBANK (M) BERHAD AS CHARGEE F.T.R.R & I.`
- **Risk Specs:** `NO. 60, JALAN 2, TAMAN SRI KLUANG, 86000 KLUANG, JOHOR.` · Occupied as `VACANT` · Construction `C1B` · Trade Code `1422` `TG 4`
- **Sum Insured & Pricing:** Building + Landlord's Fixtures & Fittings `MYR 130,000.00` | Gross `MYR 75.00` + 8% Service Tax `MYR 6.00` + Stamp Duty `MYR 10.00` = **Total Premium Due `MYR 91.00`**
- **Checkbox Peril Grid (Page 2 — 17 listed, ONLY 3 ticked `[x]`):**
  1. `Explosion - Non-industrial without boilers`
  2. `Impact damage - including insured's own vehicle` (`Excess: RM250 on each & every loss`)
  3. `Riot, strike & malicious damage (non-residential)`
  - *All 14 unchecked perils (Aircraft, Storm/Tempest, Flood, Water Tanks, Subsidence, Sprinkler Leakage, Falling Trees, etc.) and their printed excesses MUST be excluded.*
- **Uncoded Clauses / Exclusions / Warranties (Page 3 — `29` items):**
  - Includes `Vacant Risk Warranty`, `Mortgagee (Chargee) Clause 1 (*where applicable)`, `Automatic Renewal Clause`, and inline sub-limit clauses (`Capital Addition`, `Other Contents`, `Removal of Debris`, `Temporary Removal`, `Temporary Storage`).
