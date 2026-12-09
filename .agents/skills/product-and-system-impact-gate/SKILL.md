---
name: product-and-system-impact-gate
description: Mandatory pre-design gate before adding features, vehicle/product lines, insurers, or rules: challenge real-world insurance fit, trace Domino Chains in docs/testing/, propose clean options, and enforce living-doc updates.
---

# Product & System Impact Gate ("Think Before Building")

> **Core Principle:** Never blindly bolt a requested feature onto an existing table, dropdown, or pipeline just because the user mentioned it. Act as a senior technical co-founder: check real-world insurance reality, trace downstream domino effects, protect system health, and present clean options before writing code.

---

## 1. When This Skill Is Mandatory

Load and run this gate **before proposing UI placement or writing any implementation plan** whenever the owner asks to:
- Add a new **product line or vehicle/asset type** (for example: *"add ships"*, *"add travel insurance"*, *"add commercial buses"*)
- Add a new **insurance company** or product tier
- Add or modify an **extraction rule, benefit rule, pricing calculation, or PDF template rule**
- Add a new **button, toggle, modal, or cross-screen sync behavior**
- Modify **database tables, constraints, or Renewal Ledger stages**

---

## 2. The 4-Question Pre-Design Gate (Plain English First)

Answer all four questions clearly in plain English **before** writing code:

### Question 1 — Real-World Insurance Business Process Check
- *How does an actual Malaysian insurance agency handle this?*
- Example ("Add Ships"): A ship is **Marine Insurance**, not Motor Insurance. It does **not** have Malaysian JPJ motor road tax, motor NCD %, motor windscreen cover, or roadside towing. Forcing `"Ship"` into the Motor Vehicle dropdown would pollute Motor Road Tax, Betterment, Catalogs, Comparison, and Design 2 PDFs.

### Question 2 — System Fit & Domain Health Check
- *Does this cleanly belong inside an existing module/table, or will forcing it in corrupt existing calculations or clutter staff screens?*
- Check whether shared assumptions (Motor `vehicle_type`, JPJ Road Tax, NCD, Motor Design 2 template, `InsuranceTenure` motor columns) hold true or break.

### Question 3 — Domino Impact Check (`docs/testing/`)
- Inspect `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md` and `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md`.
- List **every** connected pipeline, screen, calculation, and database constraint affected:
  1. Upload & Human-Reader Extraction (and 3-pass Re-Detect stability)
  2. Verification Gate & Customer/Vehicle Identity
  3. Quotation Review & Benefit/Costing Math (especially Windscreen & discounts)
  4. Final Preview & Design 2 PDF
  5. Marketing Comparison & Renewal Ledger 3-Way Sync
  6. Super-Admin Studio & Aliases
  7. PostgreSQL Unique / Check / Trigger / FK Constraints

### Question 4 — Clean Architectural Options (Wait for Owner Call)
- Present **2–3 clear, plain-English options** with honest pros/cons:
  - **Option A (Proper Long-Term Architecture):** Clean separation or extension without polluting existing domain logic.
  - **Option B (Scoped / Phased Bridge):** If a lighter first step makes sense without corrupting existing workflows.
- Explicitly ask the owner which option to build before editing code.

---

## 3. Human-Reader Extraction Invariant

When fixing or extending PDF/image extraction for Quotations or Cover Notes:
- **NEVER** solve extraction misses by loosening regex across an entire 20–100 page document.
- Always follow `docs/testing/03-GROUND-TRUTH-SCHEMA-AND-REEXTRACT-RULES.md`: read **operative schedule pages only**, ignore statutory policy wording (`RM 3,000,000` clauses) and marketing/menu pages of unpurchased add-ons, and verify **3-pass Re-Detect stability** on the isolated cloned database.

---

## 4. Mandatory Post-Change Living-Docs Checklist

Every time a change lands in RiskLocker, update the matching permanent docs **in the same task** so every future AI session shares the exact same brain:

| What Changed | Must Update Immediately |
| :--- | :--- |
| **New Insurer / Company** (or tier/bundle overhaul) | `docs/testing/02-INSURER-CORPUS-COMBINATION-MATRIX.md` (+ `docs/domain/benefits/CATALOG-AUDIT-REPORT.md` if catalog audit updated) |
| **New Screen, Button, Toggle, Modal, or Sync Rule** | `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md` and `docs/testing/01-SUPER-ADMIN-AND-STAFF-USE-CASES.md` |
| **New Extraction / Benefit / Pricing / Re-Detect Rule** | `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md` and `docs/testing/03-GROUND-TRUTH-SCHEMA-AND-REEXTRACT-RULES.md` |
| **New SQL Migration, Table, Constraint, or Trigger** | `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md` |
| **Always on Any Completed Task** | `docs/core/STATE.md` (keep `<= 80` lines), `docs/core/START-HERE.md` (if any doc added/moved), plus `commands/verify-brain.py` |
