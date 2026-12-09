# RiskLocker Audit Run #1 — Active 3-Stage Brief

> **Protocol:** `docs/testing/06-AUDIT-ORCHESTRATION-PROTOCOL.md`
> **Defect & Visual Proof Standard:** `docs/testing/05-VISUAL-PROOF-AND-DEFECT-STANDARD.md`
> **Total Corpus:** `307` distinct real PDFs across all `10` insurers (`100%` observed feature & structural combination coverage)

---

## Check Current Loadout First
```powershell
.\.venv\Scripts\python.exe commands\qa-corpus-runner.py --mode verify-readiness
```

---

## Stage 1 (One-Time) — Build Permanent Master Answer Key Directly From Real PDFs

All `307` PDFs are cached locally under `.qc-tmp/corpus-vault/pdfs/<insurer>/` and pre-rendered for visual + text reading under `.qc-tmp/corpus-vault/pdf-inspect/<insurer>/<case_id>/` (`page_1.png..page_3.png` + `raw_pdf_pages.txt`).

**Recommended Batch Split Across Accounts / Sessions:**
- **Batch A (`amassurance`: 60 cases)**
- **Batch B (`takaful-malaysia`: 58 cases)**
- **Batch C (`qbe`: 55 cases)**
- **Batch D (Remaining 7 insurers — `134` cases):** `etiqa` (`32`), `liberty` (`32`), `tune-protect` (`20`), `lonpac` (`15`), `kurnia` (`14`), `berjaya-sompo` (`11`), `mmip` (`10`)

**Rules While Creating Each Master Answer Key (`.qc-tmp/corpus-vault/ground-truth/<insurer>/<case_id>.json`):**
1. **Read ONLY the real PDF (`page_*.png` + `raw_pdf_pages.txt`)** — NEVER query RiskLocker's DB (`sessions`, `quotation_drafts`, `extraction_records`).
2. **Read like a human insurance agent:** focus on the operative schedule & pricing pages only (usually pages 1–3); ignore `RM 3,000,000` policy wording clauses, promotional posters, and unpurchased add-on menus.
3. Fill `operative_pages`, `ignored_pages_reason`, `expected_identity` (keep `N/A` if unplated — never chassis inside `vehicle_no`; keep exact capacity unit `CC`/`kW`/`KG`/`TON`), `expected_policy_terms`, `expected_costing` (`0.01` accuracy), `expected_benefits` (`expected_foc_benefits`, `expected_purchased_addons` with `already_included_in_underwriter_total`, `must_not_extract_benefits`), and `expected_ledger_routing`.
4. Set `"verification_status": "verified_from_source_pdf"` so progress saves permanently on disk.

---

## Stage 2 (Repeatable) — Run RiskLocker vs. Locked Master Answer Key on Isolated Clone

Once Stage 1 Master Answer Keys are locked for your target insurer(s) (or all `307`):

1. **Start Isolated Clone Stack (`RISKLOCKER_SKIP_DOTENV=1`):**
   ```powershell
   .\.venv\Scripts\python.exe commands\qa-clone-env.py start
   .\.venv\Scripts\python.exe commands\qa-clone-env.py ensure-qa-user --email qa.superadmin@risklocker.local --password "<choose_qa_password>"
   .\.venv\Scripts\python.exe commands\qa-clone-env.py proxy --port 54399
   .\.venv\Scripts\python.exe commands\qa-clone-env.py run-backend --port 8010 --frontend-port 3010
   .\.venv\Scripts\python.exe commands\qa-clone-env.py run-worker
   $env:BACKEND_API_ORIGIN = "http://127.0.0.1:8010"; npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3010
   ```
2. **Run RiskLocker Extraction + 3-Pass Re-Detect vs. Master Answer Key:**
   ```powershell
   .\.venv\Scripts\python.exe commands\qa-corpus-runner.py --mode live-batch --api-url http://127.0.0.1:8010 --proxy-url http://127.0.0.1:54399 --email qa.superadmin@risklocker.local --password "<choose_qa_password>" --insurer <slug> --passes 3
   ```
3. **Run Mixed Batch (`20` quotations + `_REF` + `10` cover notes), UI Route & Logo Audit (`12` screens + `/companies`), Design 2 Preview-vs-PDF Parity (`qa-visual-proof.py`), and DB Constraints (`qa-db-constraints.py`).**
4. **Stop all local QA processes cleanly** (`qa-clone-env.py stop` + `status`), verify `.qc-tmp/qa-clone/proxy_ops.jsonl` has `0` upstream mutations, and write the plain-English report + side-by-side PNG proof links to `docs/testing/runs/2026-12-07-raw-report.md`.

---

## Stage 3 — Root-Cause Fix & Re-Test
Group failures by Domino Chain (`docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`), fix root causes in the approved branch, and re-run Stage 2 on all failed cases until **307/307 = 100% PASS**.
