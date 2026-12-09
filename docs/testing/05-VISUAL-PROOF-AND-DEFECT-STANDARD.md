# Plain-English Communication & Visual Proof Standard

> **Purpose:** Every audit report, defect list, and implementation summary in RiskLocker must be crystal clear to the business owner — **zero unexplained developer jargon**, **zero speculative bugs**, and **mandatory side-by-side proof** for every reported issue.

---

## 1. Plain-English Rule (Mandatory for All Reports)

1. **Describe What Users Experience First:** Always explain every issue in everyday agency language:
   - What screen you are on
   - What button or field you clicked or uploaded
   - What went wrong on screen, in the database/Ledger, or on the customer PDF
   - What it **should** have shown or done instead
2. **Ban Unexplained Jargon:** Never drop unexplained coding abbreviations or slang into owner reports (e.g., avoid saying `"TS clobbers X"` or `"CSP header blocks Sheet 2"` without plain English). If a technical file path or symbol is needed for a follow-up fix, place it cleanly inside a small **Technical Reference** note underneath the plain-English explanation.
3. **Never Claim Unverified Code Speculations as Real Bugs:**
   - Only mark something `[DEFECT FOUND]` if you **actually observed it failing** in a live test, screenshot, API response, or real PDF output.
   - If you noticed something suspicious by reading code only and have not tested it live yet, label it clearly as `[UNVERIFIED HYPOTHESIS — NEEDS LIVE TEST]`.

---

## 2. Mandatory Defect Card Template

Every real defect in an audit report MUST follow this exact card format:

### Defect `<ID>`: `<Plain-English Title>` (`P0 Critical | P1 High | P2 Medium | P3 Low`)
- **Where:** `<Screen / Page URL>` · **Insurer / Case:** `<Insurer & Case ID or "All">`
- **What Happened (Plain English):** `<2–3 clear sentences explaining what went wrong>`
- **What Should Happen:** `<1–2 clear sentences stating the exact expected behavior>`
- **Exact Steps to Reproduce:**
  1. `<Step 1>`
  2. `<Step 2>`
  3. `<Step 3>`
- **Side-by-Side Proof:**
  - *For Visual / Screen / PDF Defects:*

| NOW (Broken Output) | SHOULD BE (Expected Output) | Exact Difference Highlighted |
| :--- | :--- | :--- |
| `<Screenshot image or crop showing actual output>` | `<Reference screenshot or expected visual specification>` | `<Exact box, line, figure, or label that differs>` |

  - *For Extraction / Math / Re-Extract / DB Defects:*

| Field / Metric | What PDF Says (Ground Truth) | Pass 1 (Fresh Upload) | Pass 2 / 3 (After Re-Detect) | Expected Result |
| :--- | :--- | :--- | :--- | :--- |
| `<e.g. Windscreen Cost / Total Payable>` | `<e.g. Included / RM 2,194.63>` | `<Actual value>` | `<Actual value>` | `<Exact match>` |

- **Domino Check:** `<Did this also break Comparison, Renewal Ledger, Client Records, or PDF?>`
- **Technical Reference (For Fixing):** `<Exact file paths / endpoints / tables involved>`
