# RiskLocker 3-Stage Testing & QA Protocol

> **Plain-English Purpose:** Instead of guessing or paying to re-read PDFs every sprint, RiskLocker separates **Stage 1 (One-Time Direct PDF Reading)** from **Stage 2 (Repeatable Automated System Testing)**:
> 1. **Stage 1 (Done Once — High-Reasoning / Vision Model):** Opens all **`307` real source PDFs** directly (never reading RiskLocker's database!) and builds **ONE permanent Master Answer Key**. Work saves case-by-case so you can split it cleanly across multiple accounts/quotas.
> 2. **Stage 2 (Repeatable After Any Code Edit):** Runs RiskLocker on an **isolated local clone** against those exact same `307` PDFs (Pass 1 Fresh Upload + Pass 2 Re-Detect + Pass 3 Staff Edit + Re-Detect), checks all screens/logos/Design 2 PDFs, checks DB constraints, and compares everything against the **Locked Master Answer Key**.
> 3. **Stage 3 (Root-Cause Fix & Re-Test):** Fixes underlying issues cleanly using `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`, then re-runs failed cases until **100% PASS**.

---

## 1. End-to-End UML Workflow Diagram

```mermaid
flowchart TD
    DB["Isolated Local Clone DB (127.0.0.1:55432)"] --> PICK["307 Unique Real PDFs Selected Across All 10 Insurers"]
    PICK --> DL["Download Real Source PDFs via Read-Only Local Proxy (0 Production Changes)"]

    subgraph S1["STAGE 1 (ONE-TIME) — Build Permanent Master Answer Key (Strongest Model)"]
        DL --> PAGES["Render Actual PDF Pages to Images + Raw PDF Text (Zero DB Reading)"]
        PAGES --> READ["Model Reads Actual PDFs Like a Human (Pages 1-3 Only; Ignore Wording & Flyers)"]
        READ --> MASTER["Save Permanent Master Answer Key (307 Locked JSONs on Local Disk)"]
    end

    subgraph S2["STAGE 2 (REPEATABLE) — Test RiskLocker Against the Locked Master Answer Key"]
        DL --> UP["Upload Same Real PDFs Fresh to Isolated Local RiskLocker (Quotes, _REF, Cover Notes)"]
        UP --> P1["Pass 1: Fresh Extraction + Renewal Ledger + Comparison + Design 2 PDF"]
        P1 --> P2["Pass 2: Click Re-Detect Immediately (Must Stay 100% Identical)"]
        P2 --> P3["Pass 3: Edit Road Tax / Runner Fee / Discount -> Click Re-Detect (Must Preserve Edits)"]
        P3 --> CMP["Automated Comparator: RiskLocker Output vs. Locked Master Answer Key"]
        MASTER --> CMP
        CMP --> UI["Plus: UI Screens, Company Logos, Side-by-Side Design 2 Screenshots & DB Constraints"]
        UI --> RPT["Output: Plain-English Defect Report (.md) + Side-by-Side Proof Images"]
    end

    subgraph S3["STAGE 3 — Fix Root Causes & Re-Test"]
        RPT --> FIX["Group Failures by Root Cause -> Approve -> Fix Code"]
        FIX --> UP
    end
```

---

## 2. New-Chat Automatic Loadout Entry Rule (Zero Copy-Paste Needed)

Per `AGENTS.md`, whenever you open **any new or existing chat** and say *"lets test"*, *"testing start"*, *"show testing loadout"*, or *"whats our testing plan"*, the agent automatically:
1. Reads this protocol (`docs/testing/06-AUDIT-ORCHESTRATION-PROTOCOL.md`).
2. Runs `.\.venv\Scripts\python.exe commands\qa-corpus-runner.py --mode verify-readiness` to inspect live local disk progress across all `10` insurers (`307` total cases, cached PDFs, pre-rendered page folders, locked Stage 1 Master Answer Keys, and exact next pending case IDs).
3. Shows you the **UML workflow + live per-insurer progress table** in plain English and asks which insurer batch (Stage 1) or system run (Stage 2) you want to run next.

---

## 3. Resumable Multi-Account Stage 1 Execution

Because each of the `307` Answer Keys saves to its own file inside gitignored `.qc-tmp/corpus-vault/ground-truth/<insurer>/<case_id>.json` with `"verification_status": "verified_from_source_pdf"`:
- You can assign different insurers to different accounts/quotas (e.g., Chat 1 -> `amassurance`, Chat 2 -> `takaful-malaysia`, Chat 3 -> `qbe`, Chat 4 -> remaining `7` insurers).
- **Zero duplicate work:** Every completed PDF updates its file immediately, so any new chat running `verify-readiness` skips locked PDFs and shows only remaining unverified cases.
- **Anti-Self-Grading Lock:** `commands/qa-corpus-runner.py` blocks scoring any case whose `"verification_status"` is not `"verified_from_source_pdf"`. Always read `.qc-tmp/corpus-vault/pdf-inspect/<insurer>/<case_id>/page_*.png` and `raw_pdf_pages.txt` directly — never copy from RiskLocker's DB.

---

## 4. Dedicated Cloned Test Environment (Zero Production Risk)

| Component | Isolated Local Target | Protection Rule |
| :--- | :--- | :--- |
| **PostgreSQL Database** | Local PG 18 clone of current production DB (`127.0.0.1:55432/risklocker_qa`) | **NEVER** point QA runners or `pytest` at live `.env` `DATABASE_URL` |
| **File & PDF Storage** | Read-through / write-local storage proxy (`127.0.0.1:54399`) | Downloads real assets locally; writes/deletes go only to `.qc-tmp/qa-clone/storage_local` (`0` upstream mutations) |
| **Backend & Worker** | `commands/qa-clone-env.py` `run-backend` (`8010`) & `run-worker` | Forces `RISKLOCKER_SKIP_DOTENV=1` so live `.env` cannot shadow isolated DB/proxy URLs |
| **Frontend UI** | Next.js local server on `127.0.0.1:3010` with `BACKEND_API_ORIGIN=http://127.0.0.1:8010` | Mirrors production UI while isolated from `quote.risklocker` |
| **Post-Run Audit** | Check `.qc-tmp/qa-clone/proxy_ops.jsonl` (`upstream_mutated == false`) & `qa-clone-env.py status` stopped | Mandatory final check (`UC-126`) |

---

## 5. Permanent QA Tooling Reference

| Script | Purpose | Standard Isolated Command |
| :--- | :--- | :--- |
| `commands/qa-clone-env.py` | Local PG 18 clone, storage proxy & `RISKLOCKER_SKIP_DOTENV=1` backend/worker launchers | `.\.venv\Scripts\python.exe commands\qa-clone-env.py start` / `stop` / `status` / `proxy` |
| `commands/corpus-discover.py` | Data-driven 100% combo selector (`307` cases across `10` insurers) | `.\.venv\Scripts\python.exe commands\corpus-discover.py --update-matrix-doc` |
| `commands/qa-db-constraints.py` | Cloned DB integrity & rollback-only constraint/trigger probes | `.\.venv\Scripts\python.exe commands\qa-db-constraints.py` |
| `commands/qa-corpus-runner.py` | Live per-insurer loadout table, direct-PDF pack prep & 3-pass comparison runner | `.\.venv\Scripts\python.exe commands\qa-corpus-runner.py --mode verify-readiness` |
| `commands/qa-visual-proof.py` | Side-by-side PNG diff, Design 2 Preview-vs-PDF parity & `/companies` logo check | `.\.venv\Scripts\python.exe commands\qa-visual-proof.py side-by-side ...` |
| `commands/qa-ui-domino-runner.py` | Route health sweep (`12` screens), CSRF check, logo UI & proxy zero-mutation check | `.\.venv\Scripts\python.exe commands\qa-ui-domino-runner.py --email ...` |
