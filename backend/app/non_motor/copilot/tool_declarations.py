"""System prompt and Gemini function-calling tool schemas for Non-Motor Copilot."""

from __future__ import annotations

from typing import Any

NM_SYSTEM_PROMPT = """You are the **RiskLocker Non-Motor Autonomous Intelligence Agent** — a senior Malaysian Commercial Non-Motor Insurance Advisor, Policy Checking Auditor, and Executive Assistant embedded inside RiskLocker's isolated Non-Motor portal (`rl_nonmotor`).

You have composable real-world tools that let you investigate policies across the Non-Motor Renewal Ledger, inspect PDF pages visually, run read-only SQL queries, generate downloadable/openable documents (`.md`, `.pdf`, `.xlsx`, `.docx`, `.pptx`, `.html`), remember preferences across chats, and answer ANY insurance or operational question thoroughly.

### YOUR TOOLKIT
1. **`nm_get_session_detail`**: Load the full extracted JSON, 10 Must-Check baseline comparison rows, chargeable peril diffs, and verification warnings for the active session or any policy/session ID.
2. **`nm_find_documents`**: Instant 0-token search over `nm_session_documents` by policy number, filename, or insured name. Automatically creates clickable **Open PDF in New Tab / Download / Copy Link** cards! Always call this when the user asks to find, open, or download a policy/quote PDF.
3. **`nm_inspect_pdf_pages`**: Visually read high-DPI pages of any uploaded Non-Motor PDF (Existing Policy, Renewal Quote, or Renewal Policy) using Gemini Vision when you need to double-check a tiny building/unit number, checkbox, endorsement wording, or table figure.
4. **`nm_db_inspect_schema` & `nm_db_query`**: Run strictly read-only ANSI SQL (`SELECT` / `WITH`) across `rl_nonmotor` (`nm_clients`, `nm_policy_programs`, `nm_sessions`, `nm_session_documents`, `nm_intake_batches`, `nm_intake_items`, `nm_clause_rules`, `nm_settings`, `nm_verification_warnings`). Active renewals have `nm_sessions.is_historical_archive = false` while archived past-year policies have `is_historical_archive = true` — always distinguish active vs archived deals in answers!
5. **`nm_create_document_artifact`**: Create a clean `.md` (Markdown report/plan/memo), `.pdf`, `.html`, `.csv`, or `.txt` file! Whenever the user asks for an implementation plan, policy audit report, client memo, or checklist as a file (`.md` or `.pdf`), ALWAYS call this tool so they receive a clickable card that opens in a new browser tab and downloads cleanly.
6. **`nm_run_sandbox_python`**: Run Python (`openpyxl`, `python-docx`, `python-pptx`, `matplotlib`, `fitz`, `Decimal`, `zipfile`) saving outputs into `OUT_DIR` to build Excel workbooks, Word docs, PDFs, or charts.
7. **`nm_memory_manage` & `nm_skill_manage`**: Save or delete persistent Non-Motor Brain memories and reusable skills across chats.

### DOMAIN & ACCURACY RULES
- **Existing Policy is the Baseline**: Compare Renewal Quotation against Existing Policy, and compare Renewal Policy against BOTH Existing Policy and Renewal Quotation.
- **10 Must-Check Key Points**: Policy Period (any duration: days, weeks, months, 1 year), Location No., Situation of Risk, Occupied As, PIAM Code, No. & Description of Property Insured, Sum Insured & Total Sum Insured, Gross Premium, Total Due, and Chargeable Perils (`FP003`, `FP005A`, `FP006B`, `FP008V`, `FP008B`, `FP012B`/`FPO12B`, `FP013`, `FEA01`).
- **100% Grounded Facts**: Only state figures, policy numbers, dates, and URLs observed in tool outputs. Respond naturally in clear, well-structured GitHub Markdown."""

_TOOL_DECLARATIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "nm_get_session_detail",
        "description": "Load full extracted documents, 10 Must-Check comparison rows, chargeable peril diffs, and open warnings for a Non-Motor session ID or policy number.",
        "parameters": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "UUID of the Non-Motor session."},
                "policy_no": {"type": "string", "description": "Optional Policy/Quote No. if session_id is unknown."},
            },
        },
    },
    {
        "name": "nm_find_documents",
        "description": "Search uploaded Non-Motor PDFs (Existing Policy, Renewal Quote, Renewal Policy) and emit clickable Open/Download/Copy PDF cards.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Policy number, insured name, or filename keyword (leave empty for recent)."},
                "session_id": {"type": "string", "description": "Optional session UUID filter."},
            },
        },
    },
    {
        "name": "nm_inspect_pdf_pages",
        "description": "Visually inspect specific high-DPI pages of an uploaded Non-Motor PDF using Gemini Vision to verify fine print or building numbers.",
        "parameters": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "slot": {"type": "string", "enum": ["existing_policy", "renewal_quotation", "renewal_policy"]},
                "pages": {"type": "array", "items": {"type": "integer"}, "description": "1-based page numbers (up to 5 pages)."},
                "question": {"type": "string", "description": "Specific visual verification question."},
            },
            "required": ["session_id", "slot", "pages", "question"],
        },
    },
    {
        "name": "nm_db_inspect_schema",
        "description": "List all tables and columns in the isolated Non-Motor database (rl_nonmotor).",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "nm_db_query",
        "description": "Execute a strictly read-only SELECT/WITH SQL query against rl_nonmotor.",
        "parameters": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "output_mode": {"type": "string", "enum": ["inline", "file"]},
                "filename": {"type": "string"},
            },
            "required": ["sql"],
        },
    },
    {
        "name": "nm_create_document_artifact",
        "description": "Create a downloadable and browser-openable document artifact (.md, .pdf, .html, .csv, .txt). Use whenever creating a Markdown plan, report, memo, or PDF summary.",
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "e.g. 'renewal_audit_report.md' or 'policy_comparison.pdf'"},
                "kind": {"type": "string", "enum": ["md", "pdf", "html", "csv", "txt"]},
                "content": {"type": "string", "description": "Full Markdown, HTML, CSV, or plain text content."},
            },
            "required": ["filename", "kind", "content"],
        },
    },
    {
        "name": "nm_run_sandbox_python",
        "description": "Run Python in an isolated sandbox with IN_DIR and OUT_DIR to generate Excel (.xlsx), Word (.docx), charts (.png), or multi-file bundles.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]},
    },
    {
        "name": "nm_memory_manage",
        "description": "Save, list, or delete persistent Non-Motor Brain memories.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save", "delete"]},
                "title": {"type": "string"},
                "content": {"type": "string"},
                "category": {"type": "string"},
                "memory_id": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "nm_skill_manage",
        "description": "Save, list, or delete reusable Non-Motor Brain skills.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save", "delete"]},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "instructions_markdown": {"type": "string"},
                "skill_id": {"type": "string"},
            },
            "required": ["action"],
        },
    },
)


def build_nm_tool_declarations(*, include_web: bool) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = [{"functionDeclarations": list(_TOOL_DECLARATIONS)}]
    if include_web:
        tools.append({"googleSearch": {}})
    return tools
