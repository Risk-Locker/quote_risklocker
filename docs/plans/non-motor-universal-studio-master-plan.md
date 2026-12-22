# Universal Non-Motor Studio, Detection, Dynamic Comparison & Typed-PDF Master Plan

> **Status:** Milestone 1 (Phases 1–2), Milestone 2 (Phases 3–4 + Phase 5A Zero-Token Proof Gate), and **4 Hospital-Grade Universal & Self-Fixing Upgrades (`nm_v7_consensus_grounded`, Option A auto-learning + Option B plain-English AI Rule Coach)** Complete on `v35` (2026-12-21). Phase 5B (live Gemini benchmark) and Phase 6 (Typed-PDF Smart Editor) remain deferred pending owner review.
> **Isolation Invariant:** All Non-Motor tables, migrations, routes, AI prompts, and UI live strictly inside `rl_nonmotor` (`migrations_non_motor/`, `backend/app/non_motor/`, `frontend/src/app/non-motor/`, `frontend/src/components/non-motor/`).

---

## 1. Forensic Analysis Summary (81 Real PDFs · 79 Unique)

Zero-token PyMuPDF structural inspection across `Burglary` (21), `CAR WC` (20), `EAR` (15), `fire` (20), and `machinery` (5) uncovered **24 template families** and **7 structural archetypes**:

1. **Liberty Modern Portal (`PDFium` / `iText 7`, Base-14 `Helvetica`, 16 PDFs, 2–17p):** Bilingual schedule (p.1–3), Invoice (p.3–4), optional wording/PDS tail.
2. **Liberty Excel Quotes (`Excel 365` / `Print To PDF`, `Calibri` / `CIDFont`, 15 PDFs, 3–8p):** Dual-class workbooks (`CAR+WC`, `EAR+WC`), blank quote numbers, `Subjectivity` lists.
3. **Liberty Legacy Mainframe (`PyPDF2`, subsetted `Courier`, 12 PDFs, 2–55p):** 6 of 12 stack Endorsements at p.1–2 before Base Schedule; **Invoice sits on the very last page (`p.14`, `p.55`)**.
4. **QBE SME `BIZ` & Renewal Notices (`OpenText Exstream`, `EX_CFF_Stag_Sans`, 9 PDFs, 3–6p):** Page 2 carries a `Cover Section: Yes / No` selector grid; unselected `No` sections must be ignored.
5. **Pure-Image Scanned PDFs (5 PDFs, 2–4p) + Mixed PDFs (5 PDFs):** 12.3% of corpus has scanned image pages requiring multimodal Vision (never editable as typed text).
6. **Misfiled Motor Quotes / Cover Notes (5 PDFs) & UCD Official Receipts / Invoices (3 PDFs):** Proves need for a Stage 0 Gatekeeper before burning extraction tokens.
7. **STMB / Etiqa Takaful Bilingual (5 PDFs, 1–35p) + Liberty 5-Class Combos (2 PDFs, 13p) + Singletons (`Tune`, `QBE GL`, `AmGen Fire 365`).**

### Exact Per-Class Clause / Peril Families Discovered
- **Fire / Property:** `FP001A`–`FP013` / `P001`–`P013`, `FC004`–`FC048` / `FCST1`, `FW1D`–`FW26`, `FEA01`–`FEA02`, `F-PL1`.
- **Burglary:** `BG003`–`BG019`, `BGPW`, `BGSAC`.
- **CAR / EAR:** `E001`–`E064` (`E001` SRCC, `E002` Cross Liability, `E004` Extended Maintenance, `E006` Overtime/Express Freight, `E007` Air Freight, `E013`, `E015`, `E033`, `E035`, `E064`).
- **Public / Employer's Liability:** `ELAA`, `ELAG`, `ELBU`, `ELCP`, `ELDI`, `ELEY`, `ELHE`, `PL1`.
- **Fidelity Guarantee:** `FG001`, `FG002`, `FG004`, `FG005`, `FGPW`, `FGSAC`.
- **Global Compliance (`class_id = NULL`):** `FSA1-ST`, `FSA1`, `PDPA`, `CLC13`.

### Typed-PDF Editability Findings (Relevant to Phase 6 Only)
- **UCD GIS (`ucdsoftware.com.my` — `Acrobat Distiller` / `DevExpress`):** `ArialMT` family, `1.00` spans/line — **very high feasibility**.
- **Liberty Portal (`PDFium` / `iText 7`):** Unsubsetted Base-14 `Helvetica` — **very high feasibility**.
- **Liberty Excel / STMB (`Calibri`, `ArialMT`):** `1.05–1.06` spans/line — **high feasibility**.
- **Windows `Print To PDF` (`CIDFont+F1..F5`):** Medium feasibility (metric fallback).
- **QBE (`EX_CFF_Stag_Sans`) & Scanned PDFs:** Read-only / redline-only (never fake-edited).

---

## 2. Root-Cause Forensics Fixed Across Phases 1–4

1. **Slow Click-to-Jump PDF Viewer (`< 16ms` target):**
   - Inline `onPdfLoaded` callback caused `PdfPageStage` to unmount and reload the entire PDF on every click.
   - `locateTextInPdfDocument` ran a blocking 35-page sequential loop even after finding an exact match on `preferredPage`.
   - `reviewer_pass.py` overwrote `_summary_field_evidence` / `_premium_field_evidence` with only patched keys, wiping verbatim quotes.
   - `page_grounder.py` discarded PyMuPDF normalized `[0..1]` bounding boxes instead of persisting `boxes` for zero-search instant jumps.
2. **Duplicate Navigation & Settings UI:**
   - `Security Monitor` and `AI Fleet` appeared both in the sidebar and inside `/non-motor/settings`.
   - `isNavItemActive` highlighted both `Non-Motor Settings` and `AI Fleet` simultaneously.
   - `/settings/security` stacked `<SettingsNav />` directly above its own 7-tab `SECURITY_TABS`.
   - `/non-motor/settings` exposed internal database name `rl_nonmotor` in user copy.
3. **Hardcoded Fire Rows & Hallucination Pressure:**
   - `TOP_11_ORDER`, `FIELD_DIFF_SPECS`, and `reviewer_pass.py._CORE_SCALAR_KEYS` forced Fire fields onto Burglary, CAR, EAR, WC, Machinery, and Liability policies.
4. **Literal Comparison & Ambiguous Markers:**
   - Both-empty fields reported green `✓`; missing values collided with wrong values as red `✕`; prose findings inflated structured diff counts (`max(structured_mat, ai_warn)`).

---

## 3. Six-Phase Execution Roadmap

### Phase 1 — Instant PDF Jump & Navigation Separation *(Milestone 1)*
- Stabilize `PdfPageStage` / `PdfSlotPane` callbacks & refs; add zero-latency `boxes` pass-through.
- Split Unicode `"→"` date-period queries and return immediately on `preferredPage` match in `pdfClientSearch.ts` (lazy background `all_matches`).
- Preserve unpatched `evidence_quote` in `reviewer_pass.py`; persist normalized `[x0, y0, x1, y1]` `boxes` in `page_grounder.py`.
- Clean `app-shell.tsx`, `settings-nav.tsx`, and `/non-motor/settings` to separate **Non-Motor Studio**, **Non-Motor Settings**, and **Platform System** with zero duplicates or double highlights.

### Phase 2 — Non-Motor Studio (`/non-motor/studio`) & Insurance Separation *(Milestone 1)*
- Migration `migrations_non_motor/007_non_motor_studio_templates_and_memory.sql`:
  - `nm_insurance_classes`, `nm_template_sections`, `nm_template_rows`, `nm_insurer_profiles`, `nm_learned_patterns`.
  - Class-scoped `nm_clause_rules` (`class_id`, `insurer_slug`).
  - Session blueprint fields on `nm_sessions` (`class_ids`, `row_overrides`, `final_locked_at`, `final_locked_by`).
- Seed all **9 separated Insurance Classes** (`fire`, `burglary`, `car`, `ear`, `workmens_comp`, `machinery_all_risks`, `public_liability`, `fidelity_guarantee`, `plate_glass`) + 8 Insurer Profiles + per-class Clause Rules.
- Full Admin Studio UI (`/non-motor/studio`): Classes & Template Builder (add/edit/reorder/delete custom sections & rows + live table preview), Per-Class Perils & Clauses, Insurer Profiles & Learned Patterns.
- Renewal Ledger Insurance Class quick-filter pills with deal counts.

### Phase 3 — Template-Connected Extraction Engine (`nm_v6_template_grounded`) *(Next Milestone)*
- Stage 0 zero-token structural fingerprinter & Motor/Receipt Gatekeeper; guarantee tail Invoices (`p.14`, `p.24`, `p.55`) and front Endorsements (`p.1–2`) are pinned; parallelize triage chunks.
- Stage 1 class & multi-section package detector (ignoring QBE `Selected: No` sections).
- Stage 2 live Studio-template-driven extraction reading active `nm_template_sections` + `nm_template_rows` + approved `nm_learned_patterns`.
- Stage 3 strict anti-hallucination grounding (`unverified` tagged clearly) + class-scoped `reviewer_pass.py`.

### Phase 4 — Dynamic Semantic Comparison, 6-State Markers & Fix / Hide / Keep → Lock *(Next Milestone)*
- 6-state marker grammar:
  - `✓` (green): Matched (never when both empty!)
  - `✕` (red): Wrong / Mismatch or dropped chargeable item
  - `—` (slate): Missing / Not printed (auto-hides if `hide_when_empty` across all docs)
  - `⚠` (amber): Needs Review / minor wording / unverified read
  - `+` (blue): Added in renewal
  - `⇄` (muted gray): Expected to differ (`Policy / Quote No.`, `Date of Issue`)
- Type-aware matching (`money_delta`, `address`, `party`, `itemized_table`, `perils_clauses`, `excesses`) + pair-isolated Stage-2 NLI (no cross-slot bleed, no prose count inflation).
- In-workspace **Hide / Restore Row**, **Inline Fix / Keep**, optional **"Save as AI Hint for Studio"**, and **Lock Final Version** (with Admin Unlock).

### Phase 5 — 79-Unique-PDF Corpus Proof Gate
- Verify Phases 1–4 across all 79 unique PDFs (single-class, multi-class combos, 55p mainframe, Takaful, scanned, misfiled Motor/Receipt gatekeeper) + full CI gates.

### Phase 6 — Typed-PDF Smart Editor Prototype *(Strictly Deferred Until Phase 5 Passes)*
- Scoped strictly to digital typed PDFs (`UCD`, `Liberty Portal`, `Liberty Excel`, `STMB`) — never scanned images or locked proprietary fonts (`EX_CFF_Stag_Sans`).
- Pre-flight editability check, border-safe text-only redaction (`PDF_REDACT_IMAGE_NONE` / `PDF_REDACT_LINE_ART_NONE`), exact font & column reflow with live pixel-diff overflow guard. Ships only after owner approves visual proof on real UCD quotations.
