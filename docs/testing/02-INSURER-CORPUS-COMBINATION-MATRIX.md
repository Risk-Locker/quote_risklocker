# 10-Insurer Ground-Truth Corpus & Combination Matrix

> [!IMPORTANT]
> **Living-Sync Rule:** Whenever a **new insurance company**, product tier, vehicle class, or major benefit rule is added to RiskLocker, you MUST add its section and target scenarios to this file immediately so every future audit tests it automatically.

---

## 1. Purpose & Corpus Size Target

- **Goal:** Prove that RiskLocker extracts, matches, prices, syncs, and renders **every real-world quotation and cover note combination** accurately — not just 1 or 2 happy-path examples.
- **Target Corpus Size:** **20–30 unique Quotation PDFs & Cover Notes per major insurer** (~250–350+ unique documents total across all 10 insurers). Narrower/specialized underwriters (like Tune Protect or MMIP) naturally have fewer real-world combinations and their exact realistic count is tracked below.
- **Privacy & Storage Rule:** Real customer PDFs live **exclusively** inside the local, gitignored vault `.qc-tmp/corpus-vault/pdfs/<insurer-slug>/` and are **NEVER** committed to Git. Only anonymized combination counts, gap reports, and scripts live in the repository.

---

## 2. The 10 Active Insurers & Product Coverage Reality

Baseline verified from `docs/domain/benefits/CATALOG-AUDIT-REPORT.md` (updated automatically whenever insurers change):

| # | Insurer Name | System Slug | Published Catalogs (Baseline) | Realistic Vehicle & Coverage Footprint | Target Unique PDFs |
| :---: | :--- | :--- | :---: | :--- | :---: |
| 1 | **Takaful Malaysia (STMB)** | `takaful-malaysia` | 18 | Private Car (ICE/EV), Company Car, Motorcycle (major bike writer), Commercial Lorry, Cover Notes (with large wording), Free Box 1 `RM15,000` PA Coverage + `50 km` towing, Motor PA Plus Plans 1–4 dual upgrade (`100/200/300 km`/Unlimited towing + `RM20k/RM30k/RM40k/RM85k` PA Coverage in Box 2) | **25–30** |
| 2 | **Etiqa** | `etiqa` | 18 | Private Car (ICE & **major EV writer**), Company Car, Motorcycle, Commercial Lorry, Cover Notes, DPP Plans 1–3 (`200 km` -> Unlimited towing) | **25–30** |
| 3 | **AmAssurance** | `amassurance` | 22 | Broad full-line underwriter: Private Car (ICE/EV, `auto365` Lite/Plus/Premier), Company Car, Motorcycle, Commercial Lorry, Cover Notes (incl. 30+ page wordings) | **25–30** |
| 4 | **Kurnia** | `kurnia` | 22 | Full-line (shares AmGeneral `auto365` ICE/EV tiers, Company, Motorcycle, Commercial Lorry, Cover Notes); also verify Company Logo in Settings | **20–30** |
| 5 | **Liberty** | `liberty` | 22 | Full-line (shares `auto365` ICE/EV tiers, Company, Motorcycle, Commercial Lorry, Cover Notes); strict brand-guard verification | **20–30** |
| 6 | **Lonpac Insurance** | `lonpac` | 18 | Private Car (ICE/EV), Company Car, Commercial, Cover Notes (`RM 200` towing, E-Assist Smart Driver, EV Smart Pack, `_REF` quotes) | **20–25** |
| 7 | **QBE** | `qbe` | 18 | Private Car, Company Car, Commercial Lorry (`RM 500` towing, `0%` betterment box-1, DPP N4, multi-rider columnar schedules) | **20–25** |
| 8 | **Berjaya Sompo** | `berjaya-sompo` | 18 | Private Car, Company Car, Motorcycle, Commercial (`Unlimited` towing + Special Perils in Box 1, Betterment `Up to 15 Years`, SOMPO Motor N-hancer) | **20–25** |
| 9 | **Tune Protect** | `tune-protect` | 18 | Narrower real-world volume: Private Car, Motorcycle, `Drive-Less Save-More`, `MotorShield` / `AutoBuddy` (Plans A–E) / `Motor Easy`, Betterment `Up to 15 Years` | **10–20** *(fewer natural combos)* |
| 10 | **MMIP** | `mmip` | 1 | Specialized **Third Party Only (TPO)** pool insurer (Private/Commercial TPO); verify compact layout & Company Logo check | **5–10** *(TPO only)* |

---

## 3. Mandatory Combination Dimensions (Every Insurer Checked Against All Relevant Slots)

For each insurer above, the test pack must deliberately mix these dimensions rather than collecting 25 identical Private Car Comprehensive quotes:

### Dimension 1 — Document Format & Length
- [ ] Standard Insurer Quotation PDF (digital text)
- [ ] `_REF` Quotation PDF (reference quote format)
- [ ] Short Cover Note (1–4 pages)
- [ ] **Long Cover Note / Policy Schedule (15–100 pages)** containing full policy wording, statutory clauses (`RM 3,000,000`), and promotional leaflets/posters (testing **Human-Reader Extraction** — zero fake add-ons from wording!)
- [ ] Renewal Notice
- [ ] Scanned / Image-only PDF or PNG screenshot quote
- [ ] Mixed Batch Upload (20 quotations + 10 cover notes uploaded together)

### Dimension 2 — Coverage Type × Vehicle Class
- [ ] **Private Car — Comprehensive** (Saloon + SUV/MPV Non-Saloon)
- [ ] **Private Car — TPFT** (Third Party Fire & Theft) / **TPO** (where offered, e.g., MMIP)
- [ ] **Company Car** (`SDN BHD` / corporate owner, Old SSM BRN & New 12-digit BRN)
- [ ] **Motorcycle** (Small `<=150cc` + Big Bike `>250cc`, Pillion liability, Comp vs TPFT/TPO)
- [ ] **Electric Vehicle (EV)** (Saloon & SUV — capacity strictly in **`kW`**, 2026 ZEV EV road tax, EV-specific add-ons)
- [ ] **Commercial Lorry / Truck** — **4–5 distinct lorry scenarios:**
  1. Normal lorry with car plate & `BDM`/`KG` weight
  2. **Unplated / brand-new lorry** (no plate -> `N/A`, chassis anchored)
  3. **Lorry with discount applied** (`%` or flat `RM`)
  4. **Lorry with missing info or messy model name** (e.g., `OTHER COMMERCIAL MAKE`)
  5. **A-Permit / C-Permit** heavy commercial vehicle (Road Tax & Runner Fee must default **OFF**)

### Dimension 3 — Valuation & Excess Variations
- [ ] Agreed Value (explicit amount)
- [ ] Market Value (explicit amount)
- [ ] Valuation Blank / Not Stated
- [ ] Policy Excess > `RM 0` (e.g., `RM 400` / `RM 500` / `RM 1,000`)
- [ ] Policy Excess = `RM 0` or Waived / Not Stated
- [ ] Compulsory Excess present (e.g., young/un-named driver) vs waived

### Dimension 4 — NCD Tiers
- [ ] Private Car: `0%`, `25%`, `30%`, `38.33%`, `45%`, `55%`
- [ ] Motorcycle / Commercial: `0%`, `15%`, `20%`, `25%`

### Dimension 5 — Betterment & Vehicle Age Brackets
- [ ] Car age **< 5 years** (no betterment applies)
- [ ] Car age **5–10 years** (standard betterment waiver window, e.g., AmAssurance/Etiqa/STMB `Up to 10 Years`)
- [ ] Car age **11–15 years** (extended window for insurers offering `Up to 15 Years`, e.g., Berjaya Sompo / Tune Protect / eligible packages, vs not eligible on others)
- [ ] Car age **16+ years** (beyond standard betterment waiver caps — must NOT falsely claim Betterment Waived unless explicitly underwritten)

### Dimension 6 — Towing Variations (Per Insurer)
- [ ] Insurer base towing tiers (e.g., STMB `50 km`, `100 km`, `200 km`, `300 km`, `Unlimited`; AmAssurance/Kurnia/Liberty `auto365` `50 km` / `100 km` / `365 km`; Lonpac `RM 200`; QBE `RM 500`; Tune `RM 300`; Etiqa `200 km` -> `Unlimited` via DPP)
- [ ] Bundle-upgraded towing (Box 2 bundle present -> Box 1 towing upgraded in-place without duplicating cards)
- [ ] Commercial vehicle (no private car towing leak)

### Dimension 7 — Riders, Perils & Traps
- [ ] **LLP + LLOP:** Quote with **both** LLP & LLOP, quote with **only one**, quote with **neither**
- [ ] **E-Hailing:** Quote **with** E-Hailing vs **without** E-Hailing
- [ ] **Windscreen:** Quote with Windscreen sum insured + premium (verify **no auto-adding / double-counting** in total!) vs quote **without** Windscreen
- [ ] **Special Perils & SRCC:** Included vs separate paid rider vs not bought
- [ ] **All Drivers vs Named Driver**
- [ ] **Insurer Bundles:** `Motor PA Plus`, `DPP` / `DPPP`, `Private Car 365`, `E-Assist Smart Driver`, `SOMPO Motor N-hancer`, `MotorShield`, `AutoBuddy`, `Motor Easy`, `N4 DPP`

### Dimension 8 — Pricing, Discounts, Re-Extract & Ledger Routing
- [ ] `0%` discount vs `%` discount vs flat `RM` discount vs combined `% + flat`
- [ ] Road Tax & Runner Fee ON vs OFF
- [ ] **3-Pass Re-Extract Stability:** Re-extracting the same PDF 2–3× leaves every field, benefit, and Ledger link 100% unchanged
- [ ] **Ledger Routing:** New vehicle deal creation, matching existing active deal, Cover Note closing + next-year chaining, and Conflict Hold (`HOLD_CONFLICT`)

---

## 4. Per-Insurer Corpus Tracker (Data-Driven Cloned DB Discovery)

> **Last Discovery Scan:** Local isolated clone (`1617` real non-test sessions across `1378` unique source files; **`307`** distinct cases selected via `exhaustive` set-cover covering 100% of observed feature and structural combinations).

| Insurer | Real Docs (Unique) | Picked / Unique | Combos Covered | Vehicle, Doc & Towing Footprint Observed | True DB Gaps (Zero Found in Real Data) |
| :--- | :---: | :---: | :---: | :--- | :--- |
| `takaful-malaysia` (Takaful Malaysia (STMB)) | 423 (363) | **58** / 363 | 100% | Veh: Car, SUV, Company, EV, Moto, Lorry · Docs: Quote, REF, CoverNote · Tow: 50 km, 1000 km, unlimited, rm 50 | Scanned/Image Quote, Long 15+p Wording Trap, E-Hailing, Flat RM Discount |
| `etiqa` (Etiqa) | 200 (171) | **32** / 171 | 100% | Veh: Car, SUV, Company, EV, Lorry · Docs: Quote, REF, CoverNote, 15+p · Tow: 200 km, unlimited, emergency accident and breakdown to, rm 15.00 | Scanned/Image Quote, Motorcycle, Messy/Missing Info, TPFT, TPO, Blank Valuation, E-Hailing, Flat RM Discount |
| `amassurance` (AmAssurance) | 397 (331) | **60** / 331 | 100% | Veh: Car, SUV, Company, EV, Moto, Lorry · Docs: Quote, REF, CoverNote, Scan/LowText, 15+p · Tow: 50 km, 365 km, 100 km, unlimited | Flat RM Discount |
| `kurnia` (Kurnia) | 74 (71) | **14** / 71 | 100% | Veh: Car, SUV, Company, Lorry · Docs: Quote, REF, CoverNote, Scan/LowText · Tow: 100 km, rm 200, 365 km, unlimited | Long 15+p Wording Trap, EV (kW), Motorcycle, Unplated N/A, TPFT, TPO, Blank Valuation, E-Hailing (+2 more) |
| `liberty` (Liberty) | 84 (70) | **32** / 70 | 100% | Veh: Car, SUV, Company, EV, Moto, Lorry · Docs: Quote, REF, CoverNote, Scan/LowText, 15+p · Tow: 365 km, 100 km, rm 50, 24/7 emergency accident and breakdo | Flat RM Discount |
| `lonpac` (Lonpac Insurance) | 43 (39) | **15** / 39 | 100% | Veh: Car, Company, EV, Lorry · Docs: Quote, REF, CoverNote · Tow: rm 200, 100 km, e-assist smart driver - plan 2 (unl | Scanned/Image Quote, Long 15+p Wording Trap, Motorcycle, Unplated N/A, TPFT, TPO, Blank Valuation, E-Hailing (+2 more) |
| `qbe` (QBE) | 327 (280) | **55** / 280 | 100% | Veh: Car, SUV, Company, EV, Moto, Lorry · Docs: Quote, REF, CoverNote · Tow: rm 500, unlimited, rm 200, emergency accident and breakdown to | Scanned/Image Quote, Long 15+p Wording Trap, Blank Valuation, E-Hailing, Flat RM Discount |
| `berjaya-sompo` (Berjaya Sompo) | 11 (11) | **11** / 11 | 100% | Veh: Car, Company, Lorry · Docs: Quote, REF, CoverNote · Tow: unlimited, emergency towing assistance, unlimited towing | Scanned/Image Quote, Long 15+p Wording Trap, EV (kW), Motorcycle, Messy/Missing Info, TPFT, TPO, Blank Valuation (+4 more) |
| `tune-protect` (Tune Protect) | 36 (32) | **20** / 32 | 100% | Veh: Car, SUV, Company, EV, Lorry · Docs: Quote, REF, CoverNote, Scan/LowText · Tow: rm 300, unlimited | Long 15+p Wording Trap, Motorcycle, Unplated N/A, Messy/Missing Info, TPO, Blank Valuation, E-Hailing, % Discount (+1 more) |
| `mmip` (MMIP) | 19 (18) | **10** / 18 | 100% | Veh: Car, Company, Lorry · Docs: Quote, CoverNote | Motorcycle TPO, Unplated N/A |

### Insurer Company Logo Audit (Settings / Companies DB + Static Asset Check)

| Company (`slug`) | Status | DB `logo_asset_id` | Static Fallback Asset | Result |
| :--- | :--- | :---: | :---: | :--- |
| `amassurance` (AmAssurance) | active | Yes | Yes | OK (DB Asset) |
| `berjaya-sompo` (Berjaya Sompo) | active | Yes | Yes | OK (DB Asset) |
| `etiqa` (Etiqa) | active | Yes | Yes | OK (DB Asset) |
| `kurnia` (Kurnia) | active | Yes | Yes | OK (DB Asset) |
| `liberty` (Liberty) | active | No | Yes | OK (Static Fallback Asset) |
| `lonpac` (Lonpac Insurance) | active | Yes | Yes | OK (DB Asset) |
| `mmip` (MMIP) | active | Yes | Yes | OK (DB Asset) |
| `qbe` (QBE) | active | Yes | Yes | OK (DB Asset) |
| `takaful-malaysia` (Takaful Malaysia) | active | Yes | Yes | OK (DB Asset) |
| `tune-protect` (Tune Protect) | active | Yes | Yes | OK (DB Asset) |
