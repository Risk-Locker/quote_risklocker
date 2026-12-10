---
name: malaysian-motor-insurance
description: >-
  Enforce authoritative Malaysian motor insurance domain rules (JPJ ICE CC & 2026 ZEV EV road tax slabs, NCD tiers, betterment age caps, insurer towing/windscreen rules, and quotation vs covernote isolation). Use before touching pricing, tax, comparison, or tenure logic.
---

# Malaysian Motor Insurance Domain Playbook (`docs/domain/BUSINESS-RULES.md`)

Never invent Malaysian motor rules from memory or compute them in browser TypeScript. Backend `Decimal` services and Supabase catalog tables are the sole authority.

## 1. Road Tax Rules (ICE CC vs 2026 EV kW)

- **ICE Vehicles (CC):** Follow Peninsular vs Sabah/Sarawak/Labuan Saloon/Non-Saloon Private/Company JPJ tables stored in DB—never evaluate formulas via `eval()` and never allow downward bracket cliffs (`880 -> 842.50` bug). Check `road_tax_engine.py` vs frontend removal of stale `840`/`880` fallbacks.
- **EV Vehicles (ZEV effective 1 Jan 2026):** Measured in `kW` (normalize inputs `>= 1000 W` cleanly to `kW`). Identical Private & Company passenger car schedule (`RM 20` up to `RM 305` for `220 kW`, `RM 335` for `230 kW`, etc.; `50%` East Malaysia/Labuan discount above `100 kW`); Electric Motorcycles `RM 2`–`RM 42`.
- **Quotation Display:** Label as `Engine Capacity/发动机排量 : ` appending **strictly** `cc` OR `kW`, never both.

## 2. Insurer Benefit & Towing Invariants (7+ Underwriters)

- **STMB / Takaful Malaysia vs Etiqa vs Lonpac vs QBE vs AmAssurance vs Berjaya Sompo vs Tune Protect:**
  - **Towing Protection:** Never parse `"4" in text` (`towing_evaluator.py` defect) and never default unknown/unmentioned towing to `"Unlimited"` (`ncd_evaluator.py` defect). Match structured tokens (`unlimited`, explicit `km`, `200km`, etc.) cleanly and preserve exact reviewed overrides (`999 km`, `1,200 km`). **Motorcycle & Lorry exclusion:** Towing benefit does not exist for Motorcycles or Lorries (`Motorcycle`, `CompanyMotorcycle`, `EVMotorcycle`, `Lorry`, `EVCommercial`) — show **nothing** on Quotation Workspace / Design 2 PDF, show `"Not Included"` on Comparison Workspace / Cover Notes / WhatsApp Teaser, and ignore towing in winner ranking.
  - **Waiver of Betterment:** Percentage-free status (`"Yes"` / `"No"` / `"Not Applicable"`, `betterment_rate = None`). Applicable to Passenger Car Comprehensive (`Car`, `CompanyCar`, `NonSaloonCar`, `EVSaloonCar`, `EVNonSaloonCar`) up to **10 completed years** — **excluded** (`"Not Applicable"` in Comparison, hidden in Design 2) from Motorcycles, Lorries/Commercial vehicles, 11+ year vehicles, TPO, TPFT, and MMIP. In Design 2 quotations, render constant title `"Waiver of Betterment"` (empty value) and constant description `"Replacement with brand-new original parts without paying extra from own pocket."` QBE waives automatically free in Box 1 up to 10 years; other insurers show Box 1 free exemption for 0–4yo cars, Box 2 optional add-on for 5–10yo cars, and hide for 11+ years (while preserving explicit 1-in-1000 manual staff overrides).
  - **Coverage Type:** `coverage_type` is informational and never forces catalog entitlements silently.

## 3. Quotations vs Cover Notes & Calendar Renewals

- **Cover Note Isolation:** Filename/text cues (`cn`, `cover note`, `policy`, `polisi`, `schedule`) identify binding policies. **Never create `TenureComparisonEntry` columns from a Cover Note**—a Cover Note populates Current Policy details and advances stage cleanly.
- **Calendar Dates:** Always compute annual policy expiry / next renewal using exact calendar anniversary math (`dateutil.relativedelta(years=1)` minus 1 day / leap-safe), **never `+364` or `+365` days**.
- **Reference Numbers:** Format strictly as internal counter `RL{YY}{SEQ:07d}` (`Asia/Kuala_Lumpur` year)—never extracted from insurer PDFs.
- **Decimal Guard:** All premium, NCD, stamp duty (`RM 10.00`), SST (`8%` where applicable), and road tax sums use `Decimal` (`ROUND_HALF_UP`), never IEEE-754 floats.

## 4. Boundary Verification Matrix

| Scenario | Authoritative Rule |
| :--- | :--- |
| EV input supplied in Watts (`150000`) | Normalize `>= 1000` cleanly to `150 kW` before ZEV tariff lookup |
| East Malaysia EV `> 100 kW` | Apply statutory `50%` Sabah/Sarawak/Labuan EV road tax discount |
| Feb 29 leap-year inception | Anniversary via `relativedelta(years=1)` minus 1 day -> leap-safe |
| Commercial / Motorcycle policy | Exclude Private Car Betterment entitlements (`"Not Applicable"`, hidden in Design 2) and Towing (`"Not Included"`, hidden in Design 2) regardless of age |
| Two-step vehicle classification | Detect Category first (`Car`/`NonSaloonCar`/`EV*`/`Motorcycle`/`Lorry`), then Ownership (`Private`/`Company`). Lorry auto-defaults `Company` unless explicitly set `Private`; Motorcycle with policy boilerplate (`bus`/`bas`/`goods vehicle`/`trailer`) stays `Motorcycle` |

See `references/road-tax-and-underwriter-matrix.md` for ICE/2026 EV slab safeguards and the 7-insurer betterment/towing decision table.

