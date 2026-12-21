# Open Vehicle Value Issues Watchlist (`07-OPEN-VEHICLE-VALUE-ISSUES-WATCHLIST.md`)

> Recorded: `2026-12-21` (read-only live UI audit of open non-Ref quotes; `136` Ref quotes excluded).
> **Zero live database writes were made.** Never run `commands/repair-stale-comparison-entries.py --apply` without explicit owner approval.

Whenever the user asks *"what were the vehicle issues that had wrong values?"* (or similar) in any chat or agent, present the tables below in plain, simple English.

---

## 1. Priority — December 2026 (1 car, 2 quotes)

| Vehicle No. | Insurer | Quote Date | Screen Shows | PDF / Rule Expected | Link |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **JYR3865** | Takaful Malaysia | 2026-12-15 | `50 km` | `Unlimited` (`MOTOR PA PLUS - PLAN 4`) | https://quote.risklocker.com/comparison?tenure_id=c2dd05b3-bd6b-49e6-88c2-6ccc8fd98e77 |
| **JYR3865** | Etiqa | 2026-12-18 | `200 km` | `Unlimited` (`Driver Passenger`) | https://quote.risklocker.com/comparison?tenure_id=c2dd05b3-bd6b-49e6-88c2-6ccc8fd98e77 |

---

## 2. Missing LLP / LLOP on Screen (2 cars, 2 quotes)

| Vehicle No. | Insurer | Quote Date | Screen Shows | PDF / Rule Expected | Link |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **UG1349** | Etiqa | 2026-11-26 | `LLOP` blank | `Included` | https://quote.risklocker.com/comparison?tenure_id=ac8c52dd-900f-43a9-98eb-58ca8c891fc1 |
| **NEK1331** | Takaful Malaysia | 2026-11-18 | `LLP` blank | `Included` | https://quote.risklocker.com/comparison?tenure_id=afb91274-96cb-43c9-9573-357ac130279b |

---

## 3. Older November Towing Differences (9 cars, 11 quotes)

| Vehicle No. | Insurer | Quote Date | Screen Shows | PDF / Rule Expected | Link |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **JVV8318** | Tune Protect | 2026-11-24 | `RM 300` | `Unlimited` | https://quote.risklocker.com/comparison?tenure_id=abcfeb94-775d-410c-bc2f-de2ffd9187af |
| **JYP4488** | Tune Protect | 2026-11-23 | `RM 300` | `Unlimited` | https://quote.risklocker.com/comparison?tenure_id=f129a1ec-621b-4be3-acfe-50c6e149b2fc |
| **JWG787** | AmAssurance | 2026-11-20 | `365 km` | `600 km` | https://quote.risklocker.com/comparison?tenure_id=ae5f8698-76f2-4578-a740-8dc08dc605fb |
| **JSG9939** | AmAssurance | 2026-11-20 | `365 km` | `600 km` | https://quote.risklocker.com/comparison?tenure_id=bfcac335-02da-4da6-8692-09ca328fd973 |
| **JQC6698** | AmAssurance | 2026-11-20 | `100 km` | `600 km` | https://quote.risklocker.com/comparison?tenure_id=39abda4d-a28f-4064-b473-e07d5a6b63e6 |
| **JUH8699** | AmAssurance | 2026-11-19 | `365 km` | `600 km` | https://quote.risklocker.com/comparison?tenure_id=d2afcc8e-aa02-4dc9-993a-ce25b05a4cea |
| **JSL9396** | AmAssurance | 2026-11-19 | `100 km` | `600 km` | https://quote.risklocker.com/comparison?tenure_id=eb430698-aa90-481c-a923-775c3f600d29 |
| **JSL9396** | Lonpac Insurance | 2026-11-19 | `RM 400` | `RM 200` | https://quote.risklocker.com/comparison?tenure_id=eb430698-aa90-481c-a923-775c3f600d29 |
| **JYH5532** | AmAssurance | 2026-11-10 | `Not Included` | `50 km` | https://quote.risklocker.com/comparison?tenure_id=a0226182-7c51-4b8b-869d-d4c73cd08f09 |
| **JRB2362** | AmAssurance | 2026-11-02 | `200 km` | `Unlimited` | https://quote.risklocker.com/comparison?tenure_id=7fbc0d0e-732a-4015-bd09-55f23b716998 |
| **JRB2362** | Takaful Malaysia | 2026-11-02 | `Unlimited` | `100 km` | https://quote.risklocker.com/comparison?tenure_id=7fbc0d0e-732a-4015-bd09-55f23b716998 |

---

## 4. Verified Correct by Owner — Do Not Touch

- **VNE8178** (AmAssurance / QBE): Agreed Value `RM 90,000` is correct (not Market Value `RM 89,300`).
- **JRB8920** (Takaful Malaysia): `SRCC` and `Special Perils` on screen are correct.
- **JQF733** (Takaful Malaysia): On-screen values are correct.
- **VBP1685** (AmAssurance): Commercial vehicle on-screen towing is correct.
- **JSS6524** (Liberty): Sabrina's manual `100 km` towing fix + `LLP` / `LLOP` visible on screen are correct.
