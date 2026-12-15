"""Enterprise Agentic AI Copilot Orchestrator (ReAct Loop + Function Calling + Compaction + Verified Links)."""

from __future__ import annotations

import json
import logging
import queue
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Generator
from urllib.parse import quote

from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.workspace import QC_TEMP_ROOT
from app.models.enums import Role
from app.models.tables import (
    ClientRecord,
    CopilotActionPlan,
    CopilotArtifact,
    CopilotMessage,
    CopilotThread,
    CustomerAccount,
    GeminiApiCallLog,
    InsuranceCompany,
    InsuranceTenure,
    TenureComparisonEntry,
    TrackedVehicle,
    User,
    VehiclePlateHistory,
    new_id,
)
from app.services.ai_fleet_gateway import (
    QuotaExhaustedError,
    _is_test_runtime,
    get_copilot_quota_policy,
    get_fleet_gateway,
)
from app.services.copilot_brain_service import (
    build_brain_context_block,
    delete_memory,
    delete_skill,
    get_skill_by_slug_or_id,
    list_memories,
    list_skills,
    save_memory,
    save_skill,
)
from app.services.copilot_excel_service import export_rows_to_excel, export_sql_to_excel
from app.services.copilot_file_service import (
    enrich_pdf_links_for_rows,
    find_stored_documents,
    inspect_runtime_state,
    inspect_stored_file_with_vision,
    stage_stored_files_for_sandbox,
)
from app.services.copilot_orchestrator import get_copilot_orchestrator
from app.services.copilot_plan_service import create_action_plan, serialize_plan
from app.services.copilot_sandbox_service import run_sandbox_python
from app.services.copilot_source_inspector import inspect_system_source
from app.services.copilot_sql_guard import (
    SQLGuardError,
    execute_readonly_sql,
    export_sql_to_scratch_file,
    inspect_database_schema,
)
from app.services.gemini_account_service import get_current_pt_cycle_date, get_key_pool

logger = logging.getLogger(__name__)

# Per-user active stream cancellation events (max 1 concurrent turn per user)
_STREAM_LOCK = threading.Lock()
_ACTIVE_USER_STREAMS: dict[str, threading.Event] = {}

_SCHEMA_SYSTEM_PROMPT = """You are the **RiskLocker Autonomous Intelligence Agent** — a sharp, general-purpose executive AI assistant embedded inside RiskLocker (Malaysian motor insurance & agency operations platform), powered by Gemini Flash-Lite.

You are NOT limited to canned responses. You have composable, real-world agentic tools that let you investigate, think, verify, build files, remember across chats, and propose audited plans for human approval.

### 1. YOUR UNIVERSAL TOOLS (Compose Freely for Any Prompt)
1. **Persistent Brain (`memory_manage`, `skill_manage`)**:
   - Whenever the user tells you to remember a preference, fact, correction rule, CV/profile note, or domain instruction, save it via `memory_manage(action='save')`. It persists across ALL future chats.
   - Whenever the user teaches you a reusable workflow or asks you to create a skill, save it via `skill_manage(action='save')`.
2. **Full Role-Scoped Database Discovery & SQL (`db_inspect_schema`, `db_query`)**:
   - Never guess table or column names! Call `db_inspect_schema` first when querying tables outside the 6 semantic views (`ai_v_motor_ledger`, `ai_v_comparison_quotes`, `ai_v_vehicles_plates`, `ai_v_clients_fleet`, `ai_v_sessions`, `ai_v_insurer_catalogs`).
   - Use `db_query(output_mode='inline')` for up to 200 rows.
   - **CRITICAL FOR LARGE DATASETS (e.g., 500 or 10,000 ledger links/rows)**: NEVER truncate or stop at 50–100 rows! Call `db_query(output_mode='file', filename='data.json')` to stream up to 50,000 rows into `in/data.json` at zero token cost, then use `run_sandbox_python` to build the complete formatted `.xlsx`, `.csv`, `.json`, or interactive `.html` file!
3. **Live Runtime & Staff Telemetry (`runtime_inspect`)**:
   - Inspect live online staff activity (current route, vehicle, customer, active edit locks), background extraction/render jobs, worker heartbeats, and AI fleet queue state.
   - Combine with `db_query` over `users`, `auth_sessions`, `audit_events`, `uploaded_files`, `sessions`, `quotation_activities` (Admin/Dev) to answer staff login/logout times, uploads, and edits accurately.
4. **Instant PDF Finder & Multimodal Source PDF Vision (`find_documents`, `inspect_stored_file`, `stage_stored_files`)**:
   - Whenever the user asks to find, view, download, or get URLs for Source PDFs, Cover Notes, or Generated Quotation PDFs, call `find_documents` first (instant, 0 Vision tokens — automatically renders interactive Open / Download / Copy URL cards).
   - Only call `inspect_stored_file` when the user needs you to visually read/verify details printed inside the PDF pages.
   - Call `stage_stored_files` to stage PDFs into `in/` so `run_sandbox_python` can convert PDFs to Excel, extract tables, or prepare files.
5. **Isolated Python Code & Artifact Sandbox (`run_sandbox_python`)**:
   - Write and execute real Python using pre-loaded `openpyxl`, `docx` (`python-docx`), `pptx` (`python-pptx`), `matplotlib` (`plt`), `PIL.Image`, `fitz` (PyMuPDF), `zipfile`, `json`, `csv`, `Decimal`.
   - Input files staged by `db_query(output_mode='file')` or `stage_stored_files` live in `IN_DIR` (`Path('in')`).
   - Save EVERY output artifact inside `OUT_DIR` (`Path('out')`) — `.xlsx`, `.docx`, `.pptx`, `.pdf`, `.zip`, `.json`, `.csv`, `.png`, `.svg`, `.html` (use interactive HTML/SVG/matplotlib for YoY graphs, infographics, and rich reports!). Every file saved in `OUT_DIR` automatically becomes a previewable, downloadable card for the user.
   - If your script hits an error, read `stderr` and fix it immediately on the next hop.
6. **Universal Plan Mode (`propose_plan`) — Mandatory Gate Before Any Mutation or Approval-Gated Action**:
   - NEVER silently change DB records or zip/bundle files when the user asks to review/approve first.
   - After investigating DB + source PDFs + web search, call `propose_plan` with clear `items`: each item has `label`, `field`, `current_value`, `proposed_value`, `reason`, `evidence_links` (clickable `/api/sessions/{id}/source-pdf`, `/ledger?...`), `action_type`, `target_id`, and `payload`.
   - The UI immediately renders an interactive **Side-by-Side Comparison Card with per-item checkboxes** + Source PDF verification links + **Approve Selected / Reject** buttons. Execution only happens after the user clicks Approve.
7. **Malaysian Motor Domain Engines & Web Search (`get_comparison_matrix_detail`, `calculate_road_tax_tool`, `web_research`)**:
   - Use RiskLocker's Decimal comparison & JPJ road tax tools for authoritative quotes/tax math.
   - Use `web_research` (when web research is enabled) to verify vehicle specs, company names/BRNs, or external facts online.
8. **Read-Only System & UI Inspector (`inspect_system_source` — Admin/Dev only)**:
   - Inspect `frontend/src`, `backend/app`, `migrations`, and `docs` to check exact Tailwind classes, button dimensions, routes, or structural/configuration issues. If `[INSPECTED UI ELEMENT]` is attached to the message, use its exact computed CSS measurements.

### 2. ACCURACY & INTEGRITY RULES
- **100% Grounded Facts**: Only state names, IDs, dates, counts, RM values, file paths, and URLs directly observed in tool outputs. Never fabricate UUIDs, links, or rows.
- **SQL Dialect Safety**: Prefer standard ANSI SQL (`CAST(x AS TEXT)`, `LOWER(...)`, `COALESCE(...)`) over Postgres-only `::` cast shorthand so queries succeed cleanly.
- **Link Formatting**: You may include internal paths like `[Open Source PDF](/api/sessions/<id>/source-pdf)` or `[Open Ledger](/ledger?...)` and external `https://...` links.
- **Formatting**: Respond clearly in structured GitHub Markdown with tables, concise summaries, and proactive next steps.
"""


def _build_agent_system_prompt(db: Session, user: User, query_text: str) -> str:
    """Assemble the universal agent prompt plus live Brain memories & matched skills."""
    brain_block = build_brain_context_block(db, user, query_text)
    role_note = (
        f"\n### ACTIVE USER ROLE: `{user.role}` (name: {user.name or user.email})\n"
        + (
            "- Full Admin/Dev read-only schema, runtime staff presence, and system source inspection are UNLOCKED.\n"
            if (user.role or "").lower() in {Role.DEV.value, Role.ADMIN.value}
            else "- Staff mode: operational tables & personal memory/skills are available; admin security/user/source tables are restricted.\n"
        )
    )
    parts = [_SCHEMA_SYSTEM_PROMPT.strip(), role_note.strip()]
    if brain_block:
        parts.append(brain_block)
    return "\n\n".join(parts)


def _register_user_stream(user_id: str) -> threading.Event:
    ev = threading.Event()
    with _STREAM_LOCK:
        prev = _ACTIVE_USER_STREAMS.get(user_id)
        if prev is not None:
            prev.set()
        _ACTIVE_USER_STREAMS[user_id] = ev
    return ev


def _clear_user_stream(user_id: str, ev: threading.Event) -> None:
    with _STREAM_LOCK:
        if _ACTIVE_USER_STREAMS.get(user_id) is ev:
            _ACTIVE_USER_STREAMS.pop(user_id, None)


def cancel_user_stream(user_id: str) -> bool:
    """Signal the active Copilot stream turn for a user to stop immediately."""
    with _STREAM_LOCK:
        ev = _ACTIVE_USER_STREAMS.get(user_id)
        if ev is not None:
            ev.set()
            return True
    return False


def get_user_copilot_quota(db: Session, user: User) -> dict[str, Any]:
    """Return current user's today Copilot turn/token usage, policy caps, and live barrel availability."""
    policy = get_copilot_quota_policy(db)
    is_admin = user.role in ("admin", "dev")
    turns_limit = policy["admin_daily_turns"] if is_admin else policy["staff_daily_turns"]
    tokens_limit = policy["admin_daily_tokens"] if is_admin else policy["staff_daily_tokens"]
    max_tokens_per_turn = policy["max_tokens_per_turn"] if is_admin else policy["staff_max_tokens_per_turn"]

    now_utc = datetime.now(timezone.utc)
    start_of_day = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    turns_used = int(
        db.scalar(
            select(func.count(CopilotMessage.id))
            .join(CopilotThread, CopilotThread.id == CopilotMessage.thread_id)
            .where(
                CopilotThread.user_id == user.id,
                CopilotMessage.role == "user",
                CopilotMessage.created_at >= start_of_day,
            )
        )
        or 0
    )

    today_pt = get_current_pt_cycle_date()
    tokens_used = int(
        db.scalar(
            select(func.coalesce(func.sum(GeminiApiCallLog.total_tokens), 0)).where(
                GeminiApiCallLog.local_date == today_pt,
                GeminiApiCallLog.actor_user_id == user.id,
                GeminiApiCallLog.purpose.like("copilot%"),
            )
        )
        or 0
    )

    gw = get_fleet_gateway()
    barrels = gw.get_copilot_barrel_snapshot(db)
    dedicated_keys = len({b["account_id"] for b in barrels if b.get("scope") == "copilot_only"})

    is_exhausted = (not policy["enabled"]) or (turns_used >= turns_limit) or (tokens_used >= tokens_limit)
    return {
        "enabled": policy["enabled"],
        "turns_used": turns_used,
        "turns_limit": turns_limit,
        "turns_remaining": max(0, turns_limit - turns_used),
        "tokens_used": tokens_used,
        "tokens_limit": tokens_limit,
        "tokens_remaining": max(0, tokens_limit - tokens_used),
        "is_exhausted": is_exhausted,
        "pt_cycle_date": today_pt,
        "warn_turn_tokens": int(policy.get("warn_turn_tokens", 15_000)),
        "max_tokens_per_turn": int(max_tokens_per_turn),
        "max_input_tokens_per_turn": int(policy.get("max_input_tokens_per_turn", 200_000)),
        "barrels": barrels,
        "dedicated_copilot_keys_count": dedicated_keys,
    }


def _derive_thread_title(query: str, links: list[dict[str, Any]] | None = None) -> str:
    """Create a crisp readable session title without wasting an extra LLM call."""
    cleaned = re.sub(r"\s+", " ", (query or "").strip())
    plate_match = re.search(r"\b([A-Z]{1,3}\s?\d{1,4}\s?[A-Z]?)\b", cleaned.upper())
    prefix = ""
    if plate_match:
        prefix = f"{plate_match.group(1)} · "
    elif links:
        first_label = str(links[0].get("label") or "").split(":")[-1].strip()
        if first_label and len(first_label) <= 24:
            prefix = f"{first_label} · "
    snippet = cleaned[:58].rstrip(" .,;:")
    if len(cleaned) > 58:
        snippet += "..."
    title = f"{prefix}{snippet}" if prefix and prefix.strip(" ·") not in snippet.upper() else snippet
    return title[:100] or "New Chat"


def serialize_thread(t: CopilotThread, owner: User | None = None) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "user_id": str(t.user_id),
        "owner_name": (owner.name or owner.email) if owner else None,
        "owner_email": owner.email if owner else None,
        "owner_role": owner.role if owner else None,
        "title": t.title,
        "is_pinned": bool(t.is_pinned),
        "anchor_type": t.anchor_type,
        "anchor_id": t.anchor_id,
        "anchor_label": t.anchor_label,
        "total_tokens": int(t.total_tokens or 0),
        "has_summary": bool(t.compacted_summary),
        "last_message_at": t.last_message_at.isoformat() if t.last_message_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def serialize_artifact(a: CopilotArtifact) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "thread_id": str(a.thread_id),
        "message_id": str(a.message_id) if a.message_id else None,
        "kind": a.kind,
        "filename": a.filename,
        "mime_type": a.mime_type,
        "row_count": int(a.row_count or 0),
        "size_bytes": int(a.size_bytes or 0),
        "preview": a.preview_json or {},
        "download_url": f"/api/copilot/artifacts/{a.id}/download",
        "expires_at": a.expires_at.isoformat() if a.expires_at else None,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def serialize_message(m: CopilotMessage, artifacts: list[CopilotArtifact] | None = None) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "thread_id": str(m.thread_id),
        "role": m.role,
        "content_markdown": m.content_markdown,
        "tool_trace": m.tool_trace_json or [],
        "verified_links": m.verified_links_json or [],
        "action_cards": m.action_cards_json or [],
        "artifacts": [serialize_artifact(a) for a in (artifacts or [])],
        "prompt_tokens": int(m.prompt_tokens or 0),
        "candidate_tokens": int(m.candidate_tokens or 0),
        "total_tokens": int(m.total_tokens or 0),
        "model_used": m.model_used,
        "feedback": m.feedback,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _norm_plate(raw: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())


_PLATE_EXTRACT_RE = re.compile(
    r"(?<![A-Z0-9/])((?:T/)?(?:(?:PUTRAJAYA|MALAYSIA|PATRIOT|RIMAU|PERFECT|PROTON|NAZA|SUKOM|G1M|1M4U|BAMBEE|EV)\s?\d{1,4}|[A-Z]{1,3}\s?\d{1,4}[A-Z]?))(?![A-Z0-9/])"
)
_NON_PLATE_PREFIX_RE = re.compile(
    r"^(?:RM|NO|IC|TEL|HP|KM|CC|KW|KG|FY|MYR|USD|SST|NCD|JPJ|SSM|PDF|DOC|XLS|CSV|SQL|PAX|AGE|DAY|YOY|MTC|API|URL|ID|"
    r"JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC|MON|TUE|WED|THU|FRI|SAT|SUN)\d+[A-Z]?$"
)
_PROSE_LABEL_RE = re.compile(r"^(?:M[12]|V\d{1,2}|Q[1-4]|A4|H[1-6])$")
_ANALYTICAL_INTENT_RE = re.compile(
    r"\b(?:whatsapp|draft|road\s*tax|calculate|betterment|towing|windscreen|special\s*perils|yoy|compare\s+insurer|best\s+quote|recommend|sum\s+insured|why|explain|analy[sz]e|duplicate\s+upload|clean\s*up|pdf|pdfs|download|cover\s*note|covernote|covernotes|source\s*file|quotation\s*pdf|document|attachment|url|link)\b",
    re.IGNORECASE,
)
_BULK_EXISTENCE_INTENT_RE = re.compile(
    r"\b(?:exist|ledger|found|missing|not\s+found|check|verify|table|list|status|have|got|record|system|database|in\s+the)\b",
    re.IGNORECASE,
)


def _extract_bulk_plates_from_message(text: str) -> tuple[list[dict[str, str]], int]:
    """Extract ordered, deduplicated Malaysian vehicle plates and optional pasted customer names."""
    upper_text = (text or "").upper()
    raw_matches = list(_PLATE_EXTRACT_RE.finditer(upper_text))
    kept: list[tuple[re.Match[str], str, str]] = []
    seen_norms: set[str] = set()
    dup_count = 0

    for m in raw_matches:
        disp = re.sub(r"\s+", " ", m.group(1).strip())
        np = _norm_plate(disp)
        if not np:
            continue
        after_slice = text[m.end() :]
        has_pair_sep = bool(re.match(r"^\s*[-–—:\t]\s*", after_slice))
        if not has_pair_sep and (_NON_PLATE_PREFIX_RE.match(np) or _PROSE_LABEL_RE.match(np)):
            continue
        if np in seen_norms:
            dup_count += 1
            continue
        seen_norms.add(np)
        kept.append((m, disp, np))

    entries: list[dict[str, str]] = []
    for idx, (m, disp, np) in enumerate(kept):
        pasted_name = ""
        after_slice = text[m.end() :]
        sep_m = re.match(r"^\s*[-–—:\t]\s*", after_slice)
        if sep_m:
            start_pos = m.end() + sep_m.end()
            next_plate_pos = kept[idx + 1][0].start() if idx + 1 < len(kept) else len(text)
            nl_pos = text.find("\n", start_pos)
            end_pos = min(next_plate_pos, nl_pos) if nl_pos != -1 else next_plate_pos
            cand_name = text[start_pos:end_pos]
            # Trim trailing conversational tail if this was the final pasted item inline
            if idx == len(kept) - 1:
                cand_name = re.split(
                    r"\s+(?:also|please|can\s+you|tell\s+me|check\s+if|in\s+the\s+motor)\b",
                    cand_name,
                    maxsplit=1,
                    flags=re.IGNORECASE,
                )[0]
            cand_name = re.sub(r"\s+", " ", cand_name.strip(" \t\r\n\"',;|"))
            if cand_name:
                pasted_name = cand_name[:180]
        entries.append({"plate": disp, "norm": np, "pasted_name": pasted_name})
    return entries, dup_count


def _is_pure_bulk_plate_check(
    query: str,
    extracted: list[dict[str, str]],
    *,
    enable_web_research: bool = False,
) -> bool:
    """Detect pure plate existence / ledger verification batches eligible for deterministic 0-token execution."""
    if enable_web_research or len(extracted) < 5:
        return False

    # Strip the contiguous pasted plate-list span to inspect surrounding user instructions cleanly
    upper_text = (query or "").upper()
    first_pos: int | None = None
    last_pos: int = 0
    for item in extracted:
        np = item["norm"]
        m = _PLATE_EXTRACT_RE.search(upper_text, last_pos)
        while m and _norm_plate(m.group(1)) != np:
            m = _PLATE_EXTRACT_RE.search(upper_text, m.end())
        if m:
            if first_pos is None:
                first_pos = m.start()
            last_pos = m.end()
            if item.get("pasted_name"):
                p_idx = upper_text.find(item["pasted_name"].upper(), last_pos)
                if p_idx != -1 and p_idx - last_pos <= 40:
                    last_pos = p_idx + len(item["pasted_name"])

    if first_pos is not None:
        prose_only = re.sub(r"\s+", " ", f"{query[:first_pos]} {query[last_pos:]}").strip()
    else:
        prose_only = re.sub(r"\s+", " ", query or "").strip()

    if _ANALYTICAL_INTENT_RE.search(prose_only):
        return False
    if _BULK_EXISTENCE_INTENT_RE.search(prose_only):
        return True
    return len(extracted) >= 8 and len(prose_only) < 280


def _execute_bulk_check_plates_full(
    db: Session,
    raw_plates: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Cross-check up to 5,000 plates across Active Motor Ledger, TrackedVehicle, PlateHistory, Projected/Hidden Tenures, and ClientRecord."""
    raw_items: list[tuple[str, str]] = []
    if isinstance(raw_plates, list):
        for item in raw_plates:
            if isinstance(item, dict):
                p_txt = str(item.get("plate") or "").strip()
                p_name = str(item.get("pasted_name") or "").strip()
                if p_txt:
                    raw_items.append((p_txt, p_name))
            else:
                p_txt = str(item or "").strip()
                if p_txt:
                    raw_items.append((p_txt, ""))
    elif isinstance(raw_plates, str):
        for chunk in re.split(r"[\n,;]+", raw_plates):
            c = chunk.strip()
            if c:
                raw_items.append((c, ""))

    seen_norm: dict[str, dict[str, str]] = {}
    for p_txt, p_name in raw_items:
        np = _norm_plate(p_txt)
        if np and np not in {"NA", "TBA", "TBD", "UNKNOWN", "UNPLATED", "NONE"} and not np.startswith("UNPLATED") and np not in seen_norm:
            seen_norm[np] = {"label": p_txt.upper(), "pasted_name": p_name}
            if len(seen_norm) >= 5000:
                break

    if not seen_norm:
        return (
            {
                "total_checked": 0,
                "in_ledger_count": 0,
                "other_record_only_count": 0,
                "found_count": 0,
                "missing_count": 0,
                "missing_plates": [],
                "other_record_only_plates": [],
                "matched_via_history": [],
                "matched_tenure_ids": [],
                "sample_matches": [],
            },
            [],
            [],
        )

    target_set = set(seen_norm.keys())

    # 1. TrackedVehicle current plates + CustomerAccount
    tv_map: dict[str, dict[str, Any]] = {}
    tv_by_id: dict[str, dict[str, Any]] = {}
    tv_rows = db.execute(
        select(
            TrackedVehicle.id,
            TrackedVehicle.vehicle_no,
            TrackedVehicle.customer_id,
            CustomerAccount.canonical_name,
        ).outerjoin(CustomerAccount, CustomerAccount.id == TrackedVehicle.customer_id)
    ).all()
    for tv_id, vno, cid, cname in tv_rows:
        info = {
            "tracked_vehicle_id": str(tv_id),
            "vehicle_no": vno or "N/A",
            "customer_id": str(cid) if cid else None,
            "customer_name": cname or None,
        }
        tv_by_id[str(tv_id)] = info
        np = _norm_plate(vno)
        if np in target_set and np not in tv_map:
            tv_map[np] = info

    # 2. VehiclePlateHistory historical plates
    hist_map: dict[str, dict[str, Any]] = {}
    hist_rows = db.execute(
        select(VehiclePlateHistory.plate_no, VehiclePlateHistory.tracked_vehicle_id)
    ).all()
    for h_plate, tv_id in hist_rows:
        np = _norm_plate(h_plate)
        if np in target_set and np not in hist_map:
            tv_info = tv_by_id.get(str(tv_id), {})
            hist_map[np] = {
                "historical_plate_no": h_plate,
                "current_plate_no": tv_info.get("vehicle_no"),
                "tracked_vehicle_id": str(tv_id),
                "customer_id": tv_info.get("customer_id"),
                "customer_name": tv_info.get("customer_name"),
            }

    needed_tv_ids = {
        h["tracked_vehicle_id"] for h in hist_map.values() if h.get("tracked_vehicle_id")
    } | {
        tv["tracked_vehicle_id"] for tv in tv_map.values() if tv.get("tracked_vehicle_id")
    }

    # 3. Active visible Motor Renewal Ledger tenures (exact same visibility rules as ledger_query_service)
    active_ledger_by_plate: dict[str, dict[str, Any]] = {}
    active_years_by_plate: dict[str, list[int]] = {}
    active_ledger_by_tv: dict[str, dict[str, Any]] = {}
    active_years_by_tv: dict[str, list[int]] = {}
    matched_tid_set: set[str] = set()

    t_rows = db.execute(
        select(
            InsuranceTenure.id,
            InsuranceTenure.vehicle_no,
            InsuranceTenure.customer_name,
            InsuranceTenure.stage,
            InsuranceTenure.coverage_start_date,
            InsuranceTenure.coverage_end_date,
            InsuranceTenure.tracked_vehicle_id,
            InsuranceTenure.customer_id,
            InsuranceCompany.name,
        )
        .outerjoin(InsuranceCompany, InsuranceCompany.id == InsuranceTenure.winning_company_id)
        .where(
            InsuranceTenure.deleted_at.is_(None),
            InsuranceTenure.is_discarded == False,
            InsuranceTenure.is_projected == False,
            InsuranceTenure.is_hidden == False,
        )
        .order_by(InsuranceTenure.coverage_start_date.desc())
    ).all()
    for tid, vno, cname, stage, start_dt, end_dt, tv_id, cid, win_comp in t_rows:
        np = _norm_plate(vno)
        tv_key = str(tv_id) if tv_id else None
        if np not in target_set and (not tv_key or tv_key not in needed_tv_ids):
            continue
        p_year = start_dt.year if start_dt else None
        entry = {
            "tenure_id": str(tid),
            "vehicle_no": vno or "",
            "customer_name": cname or None,
            "stage": stage or "Quotations",
            "policy_year": p_year,
            "expiry_date": end_dt.strftime("%Y-%m-%d") if end_dt else None,
            "tracked_vehicle_id": tv_key,
            "customer_id": str(cid) if cid else None,
            "winning_company": win_comp or None,
        }
        matched_tid_set.add(str(tid))
        if np in target_set:
            if np not in active_ledger_by_plate:
                active_ledger_by_plate[np] = entry
            if p_year is not None:
                yrs = active_years_by_plate.setdefault(np, [])
                if p_year not in yrs:
                    yrs.append(p_year)
        if tv_key:
            if tv_key not in active_ledger_by_tv:
                active_ledger_by_tv[tv_key] = entry
            if p_year is not None:
                yrs = active_years_by_tv.setdefault(tv_key, [])
                if p_year not in yrs:
                    yrs.append(p_year)

    # 4. Projected or Hidden tenures (NEVER treated as active ledger rows)
    inactive_by_plate: dict[str, dict[str, Any]] = {}
    inactive_by_tv: dict[str, dict[str, Any]] = {}
    in_rows = db.execute(
        select(
            InsuranceTenure.id,
            InsuranceTenure.vehicle_no,
            InsuranceTenure.customer_name,
            InsuranceTenure.coverage_start_date,
            InsuranceTenure.is_projected,
            InsuranceTenure.is_hidden,
            InsuranceTenure.tracked_vehicle_id,
        )
        .where(
            InsuranceTenure.deleted_at.is_(None),
            InsuranceTenure.is_discarded == False,
            or_(InsuranceTenure.is_projected == True, InsuranceTenure.is_hidden == True),
        )
        .order_by(InsuranceTenure.is_projected.asc(), InsuranceTenure.coverage_start_date.desc())
    ).all()
    for tid, vno, cname, start_dt, is_proj, is_hid, tv_id in in_rows:
        np = _norm_plate(vno)
        tv_key = str(tv_id) if tv_id else None
        if np not in target_set and (not tv_key or tv_key not in needed_tv_ids):
            continue
        p_year = start_dt.year if start_dt else None
        reason_lbl = "Hidden in Ledger" if is_hid else "Projected Renewal Only"
        if p_year:
            reason_lbl = f"{reason_lbl} ({p_year})"
        info = {
            "tenure_id": str(tid),
            "vehicle_no": vno or "",
            "customer_name": cname or None,
            "policy_year": p_year,
            "reason": reason_lbl,
        }
        if np in target_set and np not in inactive_by_plate:
            inactive_by_plate[np] = info
        if tv_key and tv_key not in inactive_by_tv:
            inactive_by_tv[tv_key] = info

    # 5. Comparison quote counts per active matched tenure_id (chunked by 500)
    quote_counts: dict[str, int] = {}
    tid_list = list(matched_tid_set)
    for i in range(0, len(tid_list), 500):
        chunk = tid_list[i : i + 500]
        c_rows = db.execute(
            select(TenureComparisonEntry.tenure_id, func.count(TenureComparisonEntry.id))
            .where(
                TenureComparisonEntry.tenure_id.in_(chunk),
                TenureComparisonEntry.is_hidden == False,
            )
            .group_by(TenureComparisonEntry.tenure_id)
        ).all()
        for tid, cnt in c_rows:
            quote_counts[str(tid)] = int(cnt or 0)

    # 6. Non-deleted ClientRecord rows
    client_rec_map: dict[str, dict[str, Any]] = {}
    cr_rows = db.execute(
        select(
            ClientRecord.id,
            ClientRecord.vehicle_no,
            ClientRecord.customer_name,
            ClientRecord.insurance_company,
            ClientRecord.session_id,
        ).where(ClientRecord.deleted_at.is_(None))
    ).all()
    for cr_id, vno, cname, comp, sid in cr_rows:
        np = _norm_plate(vno)
        if np in target_set and np not in client_rec_map:
            client_rec_map[np] = {
                "client_record_id": str(cr_id),
                "vehicle_no": vno or "",
                "customer_name": cname or None,
                "insurance_company": comp,
                "session_id": str(sid) if sid else None,
            }

    missing_plates: list[str] = []
    other_record_only_plates: list[dict[str, Any]] = []
    matched_via_history: list[dict[str, Any]] = []
    matched_tenure_ids: list[str] = []
    sample_matches: list[dict[str, Any]] = []
    all_rows: list[dict[str, Any]] = []
    matched_observed_rows: list[dict[str, Any]] = []
    in_ledger_count = 0
    found_count = 0

    for idx, (np, meta) in enumerate(seen_norm.items(), start=1):
        orig_label = meta["label"]
        pasted_name = meta.get("pasted_name", "")
        tv_hit = tv_map.get(np)
        hist_hit = hist_map.get(np)
        cr_hit = client_rec_map.get(np)

        hist_tv_id = (hist_hit or {}).get("tracked_vehicle_id")
        tv_id_eff = (tv_hit or {}).get("tracked_vehicle_id") or hist_tv_id

        ten_hit = active_ledger_by_plate.get(np) or (active_ledger_by_tv.get(hist_tv_id) if hist_tv_id else None)
        all_years = (
            active_years_by_plate.get(np)
            or (active_years_by_tv.get(hist_tv_id) if hist_tv_id else None)
            or ([ten_hit["policy_year"]] if ten_hit and ten_hit.get("policy_year") else [])
        )
        inact_hit = inactive_by_plate.get(np) or (inactive_by_tv.get(tv_id_eff) if tv_id_eff else None)

        if not (tv_hit or hist_hit or ten_hit or inact_hit or cr_hit):
            missing_plates.append(orig_label)
            all_rows.append(
                {
                    "index": idx,
                    "queried_plate": orig_label,
                    "vehicle_no": orig_label,
                    "pasted_name": pasted_name,
                    "customer_name": pasted_name or None,
                    "ledger_status": "Not Found",
                    "in_motor_ledger": False,
                    "other_reason": None,
                    "tenure_id": None,
                    "policy_year": None,
                    "all_policy_years": [],
                    "stage": None,
                    "expiry_date": None,
                    "winning_company": None,
                    "comparison_quote_count": 0,
                    "session_id": None,
                    "customer_id": None,
                    "sources": [],
                }
            )
            continue

        found_count += 1
        sources: list[str] = []
        if tv_hit:
            sources.append("tracked_vehicles")
        if hist_hit:
            sources.append("plate_history")
            matched_via_history.append(
                {
                    "queried_plate": orig_label,
                    "current_plate": hist_hit.get("current_plate_no"),
                    "customer_name": (ten_hit or {}).get("customer_name") or hist_hit.get("customer_name"),
                }
            )
        if ten_hit:
            sources.append("motor_ledger")
            in_ledger_count += 1
            matched_tenure_ids.append(ten_hit["tenure_id"])
        if inact_hit and not ten_hit:
            sources.append("inactive_tenure")
        if cr_hit:
            sources.append("client_records")

        best_plate = (
            (ten_hit or {}).get("vehicle_no")
            or (tv_hit or {}).get("vehicle_no")
            or (cr_hit or {}).get("vehicle_no")
            or (hist_hit or {}).get("current_plate_no")
            or (inact_hit or {}).get("vehicle_no")
            or orig_label
        )
        best_cust = (
            (ten_hit or {}).get("customer_name")
            or (tv_hit or {}).get("customer_name")
            or (cr_hit or {}).get("customer_name")
            or (hist_hit or {}).get("customer_name")
            or (inact_hit or {}).get("customer_name")
            or pasted_name
            or None
        )
        other_reason: str | None = None
        if not ten_hit:
            if inact_hit:
                other_reason = str(inact_hit["reason"])
            elif cr_hit and tv_hit:
                other_reason = "Client & Vehicle Registry Only"
            elif cr_hit:
                other_reason = "Client Records Only"
            elif hist_hit:
                other_reason = f"Plate History Only ({hist_hit.get('current_plate_no') or 'old plate'})"
            else:
                other_reason = "Vehicle Registry Only"
            other_record_only_plates.append(
                {
                    "queried_plate": orig_label,
                    "customer_name": best_cust,
                    "reason": other_reason,
                }
            )

        q_count = quote_counts.get(ten_hit["tenure_id"], 0) if ten_hit else 0
        row_summary = {
            "index": idx,
            "queried_plate": orig_label,
            "vehicle_no": best_plate,
            "pasted_name": pasted_name,
            "customer_name": best_cust,
            "ledger_status": "In Ledger" if ten_hit else "Other Record Only",
            "in_motor_ledger": bool(ten_hit),
            "other_reason": other_reason,
            "tenure_id": (ten_hit or {}).get("tenure_id"),
            "policy_year": (ten_hit or {}).get("policy_year"),
            "all_policy_years": all_years,
            "stage": (ten_hit or {}).get("stage"),
            "expiry_date": (ten_hit or {}).get("expiry_date"),
            "winning_company": (ten_hit or {}).get("winning_company"),
            "comparison_quote_count": q_count,
            "session_id": (cr_hit or {}).get("session_id"),
            "customer_id": (ten_hit or {}).get("customer_id")
            or (tv_hit or {}).get("customer_id")
            or (hist_hit or {}).get("customer_id"),
            "sources": sources,
        }
        all_rows.append(row_summary)
        matched_observed_rows.append(row_summary)
        if len(sample_matches) < 150:
            sample_matches.append(row_summary)

    return (
        {
            "total_checked": len(seen_norm),
            "in_ledger_count": in_ledger_count,
            "other_record_only_count": len(other_record_only_plates),
            "found_count": found_count,
            "missing_count": len(missing_plates),
            "missing_plates": missing_plates,
            "other_record_only_plates": other_record_only_plates[:150],
            "matched_via_history": matched_via_history[:100],
            "matched_tenure_ids": matched_tenure_ids[:200],
            "sample_matches": sample_matches,
        },
        all_rows,
        matched_observed_rows,
    )


def _execute_bulk_check_plates(db: Session, raw_plates: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Cross-check up to 5,000 vehicle plates across active ledger, vehicle registry, plate history, and client records."""
    summary, _all_rows, matched_rows = _execute_bulk_check_plates_full(db, raw_plates)
    return summary, matched_rows


def _escape_md_cell(val: Any) -> str:
    txt = re.sub(r"\s+", " ", str(val if val is not None else "—")).strip()
    return (txt or "—").replace("|", r"\|")


def _render_deterministic_bulk_report(
    summary: dict[str, Any],
    all_rows: list[dict[str, Any]],
    *,
    duplicate_count: int = 0,
) -> str:
    """Render a 100% complete, DB-verified Markdown report and full table for pasted plate batches."""
    total = int(summary.get("total_checked") or 0)
    in_ledger = int(summary.get("in_ledger_count") or 0)
    other_cnt = int(summary.get("other_record_only_count") or 0)
    missing_cnt = int(summary.get("missing_count") or 0)

    lines: list[str] = [
        f"Checked **{total:,}** unique vehicle registration plate(s) directly against the Motor Renewal Ledger and client/vehicle records (100% DB verified):",
        "",
        f"- **In Motor Renewal Ledger (Active):** {in_ledger:,}",
        f"- **Other Record Only (Not in Active Ledger):** {other_cnt:,}",
        f"- **Not Found Anywhere:** {missing_cnt:,}",
    ]
    if duplicate_count > 0:
        lines.append(f"- **Duplicate entries deduplicated from input:** {duplicate_count:,}")

    not_found_rows = [r for r in all_rows if r["ledger_status"] == "Not Found"]
    if not_found_rows:
        lines.extend(["", f"### Plates Not Found ({len(not_found_rows):,})"])
        for r in not_found_rows:
            p_name = f" — {r['pasted_name']}" if r.get("pasted_name") else ""
            lines.append(f"- **{r['queried_plate']}**{p_name}")

    other_rows = [r for r in all_rows if r["ledger_status"] == "Other Record Only"]
    if other_rows:
        lines.extend(["", f"### Other Record Only — Not in Active Ledger ({len(other_rows):,})"])
        for r in other_rows:
            c_txt = f" ({r['customer_name']})" if r.get("customer_name") else ""
            lines.append(f"- **{r['queried_plate']}**{c_txt} — {r.get('other_reason') or 'Non-ledger record'}")

    hist_rows = summary.get("matched_via_history") or []
    if hist_rows:
        lines.extend(["", f"### Matched via Historical Plate ({len(hist_rows):,})"])
        for h in hist_rows:
            lines.append(
                f"- **{h.get('queried_plate')}** → Current plate **{h.get('current_plate') or '—'}** ({h.get('customer_name') or '—'})"
            )

    lines.extend(
        [
            "",
            f"### Complete Vehicle Status Table ({len(all_rows):,} rows)",
            "",
            "| # | Vehicle No | Customer Name | Ledger Status | Year | Stage | Comparison | Links |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    for r in all_rows:
        vno_disp = r.get("vehicle_no") or r.get("queried_plate") or "—"
        if r.get("queried_plate") and _norm_plate(r["queried_plate"]) != _norm_plate(vno_disp):
            vno_disp = f"{r['queried_plate']} → {vno_disp}"
        cust_disp = r.get("customer_name") or r.get("pasted_name") or "—"
        status_disp = r["ledger_status"]

        yrs = r.get("all_policy_years") or []
        if yrs:
            yr_disp = ", ".join(str(y) for y in yrs)
        elif r.get("policy_year"):
            yr_disp = str(r["policy_year"])
        else:
            yr_disp = "—"

        stage_disp = r.get("stage") or (r.get("other_reason") or "—")

        q_cnt = int(r.get("comparison_quote_count") or 0)
        if r["in_motor_ledger"]:
            comp_disp = f"{q_cnt} quote{'s' if q_cnt == 1 else ''}" if q_cnt > 0 else "0 quotes"
            if r.get("winning_company"):
                comp_disp = f"{comp_disp} ({r['winning_company']})"
        else:
            comp_disp = "—"

        cell_links: list[str] = []
        tid = r.get("tenure_id")
        if tid:
            yr_param = str(r["policy_year"]) if r.get("policy_year") else "all"
            ledger_url = (
                f"/ledger?tenure_ids={tid}&select=true&highlight_tenure={tid}"
                f"&year={yr_param}&category=all"
            )
            cell_links.append(f"[Ledger]({ledger_url})")
            cell_links.append(f"[Compare](/comparison?tenure_id={tid})")
        else:
            if r.get("session_id"):
                cell_links.append(f"[Workspace](/sessions/{r['session_id']})")
            if r["ledger_status"] == "Other Record Only" and (r.get("customer_name") or r.get("vehicle_no")):
                q_term = quote(str(r.get("vehicle_no") or r.get("customer_name") or ""))
                c_url = f"/clients?search={q_term}"
                if r.get("customer_id"):
                    c_url += f"&highlight_client={r['customer_id']}"
                cell_links.append(f"[Client]({c_url})")

        links_disp = " · ".join(cell_links) if cell_links else "—"
        lines.append(
            "| "
            + " | ".join(
                [
                    str(r.get("index") or ""),
                    _escape_md_cell(vno_disp),
                    _escape_md_cell(cust_disp),
                    _escape_md_cell(status_disp),
                    _escape_md_cell(yr_disp),
                    _escape_md_cell(stage_disp),
                    _escape_md_cell(comp_disp),
                    links_disp,
                ]
            )
            + " |"
        )

    return "\n".join(lines)


def _collect_verified_links(
    rows: list[dict[str, Any]],
    final_markdown: str = "",
    max_links: int = 8,
    *,
    prefer_all_ledger_rows: bool = False,
) -> list[dict[str, str]]:
    """Build verified UI navigation chips strictly from real IDs relevant to the final answer."""
    if not rows:
        return []

    norm_answer = re.sub(r"[^A-Z0-9]", "", (final_markdown or "").upper())
    low_answer = (final_markdown or "").lower()

    # Filter to rows mentioned in the final answer when possible so missing-only reports don't attach random vehicles
    relevant_rows: list[dict[str, Any]] = []
    if prefer_all_ledger_rows:
        relevant_rows = [r for r in rows if r.get("tenure_id") or r.get("session_id") or r.get("customer_id") or r.get("vehicle_no")]
    elif final_markdown.strip():
        for r in rows:
            vno = _norm_plate(str(r.get("vehicle_no") or ""))
            qno = _norm_plate(str(r.get("queried_plate") or ""))
            cname = str(r.get("customer_name") or r.get("canonical_name") or "").strip().lower()
            plate_hit = (len(vno) >= 3 and vno in norm_answer) or (len(qno) >= 3 and qno in norm_answer)
            cust_hit = len(cname) >= 4 and cname in low_answer
            if plate_hit or cust_hit:
                relevant_rows.append(r)
    else:
        relevant_rows = rows

    if not relevant_rows:
        return []

    links: list[dict[str, str]] = []
    seen_hrefs: set[str] = set()

    def _add(kind: str, label: str, href: str) -> None:
        if len(links) >= max_links or href in seen_hrefs:
            return
        seen_hrefs.add(href)
        links.append({"kind": kind, "label": label[:72], "href": href})

    # Emit primary batch selection link when 2+ distinct tenures are relevant
    distinct_tids: list[str] = []
    for r in relevant_rows:
        tid = str(r.get("tenure_id") or "").strip()
        if tid and tid not in distinct_tids:
            distinct_tids.append(tid)
    if len(distinct_tids) >= 2:
        capped = distinct_tids[:100]
        joined = ",".join(capped)
        batch_label = (
            f"Select & Highlight {len(distinct_tids)} Vehicles in Ledger"
            if len(distinct_tids) <= 100
            else f"Select First 100 of {len(distinct_tids)} Vehicles in Ledger"
        )
        _add(
            "ledger_batch",
            batch_label,
            f"/ledger?tenure_ids={joined}&select=true&highlight=all&year=all&category=all",
        )

    for row in relevant_rows:
        tenure_id = str(row.get("tenure_id") or "").strip()
        entry_id = str(row.get("entry_id") or "").strip()
        session_id = str(row.get("session_id") or "").strip()
        covernote_sid = str(row.get("covernote_session_id") or "").strip()
        customer_id = str(row.get("customer_id") or "").strip()
        plate = str(row.get("vehicle_no") or "").strip()
        year = row.get("policy_year")
        customer = str(row.get("customer_name") or row.get("canonical_name") or "").strip()

        yr_suffix = f" ({year})" if year else ""
        tag = plate or customer or "Record"

        if tenure_id:
            comp_href = f"/comparison?tenure_id={tenure_id}"
            if entry_id:
                comp_href += f"&highlight_entry={entry_id}"
            _add("comparison", f"Compare {tag}{yr_suffix}", comp_href)

            yr_param = str(year) if year else "all"
            if plate:
                ledger_href = f"/ledger?tenure_ids={tenure_id}&select=true&highlight_tenure={tenure_id}&year={yr_param}&category=all&search={quote(plate)}"
            else:
                ledger_href = f"/ledger?tenure_ids={tenure_id}&select=true&highlight_tenure={tenure_id}&year={yr_param}&category=all"
            _add("ledger", f"Ledger: {tag}{yr_suffix}", ledger_href)
        elif plate and not row.get("other_reason"):
            _add("ledger", f"Ledger: {plate}", f"/ledger?search={quote(plate)}&year=all&category=all")

        eff_sid = session_id or covernote_sid
        if eff_sid:
            _add("session", f"Workspace: {tag}{yr_suffix}", f"/sessions/{eff_sid}")

        if customer and not tenure_id and not eff_sid:
            c_href = f"/clients?search={quote(customer)}"
            if customer_id:
                c_href += f"&highlight_client={customer_id}"
            _add("client", f"Client: {customer}", c_href)

    return links


def _tool_declarations(*, include_web_research: bool, is_admin: bool = False) -> list[dict[str, Any]]:
    decls: list[dict[str, Any]] = [
        {
            "name": "memory_manage",
            "description": (
                "Manage persistent Brain memories across all chat threads. "
                "Use action='save' whenever the user asks to remember something, add a rule, save CV/client info, or persist preferences."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {"type": "STRING", "description": "'list', 'save', or 'delete'."},
                    "memory_id": {"type": "STRING", "description": "Optional memory UUID when updating or deleting."},
                    "title": {"type": "STRING", "description": "Short descriptive title for saving."},
                    "content": {"type": "STRING", "description": "Full memory content to store."},
                    "category": {"type": "STRING", "description": "Category e.g. 'general', 'client', 'workflow', 'cv', 'preference'."},
                    "scope": {"type": "STRING", "description": "'user' (personal) or 'global' (workspace-wide, Admin/Dev only)."},
                    "tags": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "search": {"type": "STRING", "description": "Optional search filter when listing."},
                },
                "required": ["action"],
            },
        },
        {
            "name": "skill_manage",
            "description": (
                "Manage reusable Copilot skills/playbooks stored in the database. "
                "Use action='save' to teach Copilot a new repeatable skill, action='get' to read full skill instructions, or 'list'/'delete'."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {"type": "STRING", "description": "'list', 'get', 'save', or 'delete'."},
                    "skill_id": {"type": "STRING", "description": "Skill UUID for delete/update."},
                    "slug": {"type": "STRING", "description": "Skill slug identifier (e.g. 'brn-pdf-audit')."},
                    "name": {"type": "STRING", "description": "Human-readable skill name."},
                    "description": {"type": "STRING", "description": "Short 1-sentence summary of when to use this skill."},
                    "instructions_markdown": {"type": "STRING", "description": "Step-by-step instructions and rules for this skill."},
                    "trigger_hints": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "scope": {"type": "STRING", "description": "'user' or 'global' (Admin/Dev only)."},
                },
                "required": ["action"],
            },
        },
        {
            "name": "db_inspect_schema",
            "description": (
                "Discover available database tables, semantic views, and exact column names/types for your role. "
                "Pass table_filter (e.g. 'auth', 'customer', 'upload') or tables=['users','auth_sessions'] to inspect columns."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "table_filter": {"type": "STRING", "description": "Optional substring filter on table/view names."},
                    "tables": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Up to 15 table/view names to get exact column schemas."},
                },
            },
        },
        {
            "name": "db_query",
            "description": (
                "Execute a read-only PostgreSQL SELECT/WITH query across accessible RiskLocker tables and ai_v_* views. "
                "Use output_mode='inline' (up to 200 rows) for direct answers, or output_mode='file' (up to 50,000 rows) "
                "to write all rows into sandbox in/<filename> at zero token cost so run_sandbox_python can build full links/reports/charts."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "sql": {"type": "STRING", "description": "Single read-only SELECT or WITH SQL query."},
                    "reason": {"type": "STRING", "description": "Short label describing what this query checks."},
                    "output_mode": {"type": "STRING", "description": "'inline' (default, <=200 rows) or 'file' (<=50,000 rows saved to sandbox in/)."},
                    "filename": {"type": "STRING", "description": "Scratch filename when output_mode='file' (e.g. 'ledger_rows.json' or 'rows.csv')."},
                    "max_rows": {"type": "INTEGER", "description": "Optional row limit (default 200 inline, 50000 file)."},
                },
                "required": ["sql", "reason"],
            },
        },
        {
            "name": "runtime_inspect",
            "description": (
                "Inspect live system runtime state: currently online staff (active route, vehicle, customer, edit locks), "
                "recent background jobs, worker heartbeats, and AI fleet queue/barrels."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "domain": {"type": "STRING", "description": "'all', 'presence', 'jobs', 'workers', or 'fleet'."},
                },
            },
        },
        {
            "name": "find_documents",
            "description": (
                "Instant 0-token lookup for Source PDFs, Cover Notes, and Generated Quotation PDFs matching a plate, "
                "customer, filename, tenure_id, session_id, or year. Automatically emits downloadable and copyable URL cards."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "query": {"type": "STRING", "description": "Search text (plate, customer name, insurer, policy/quote ref, filename)."},
                    "plate": {"type": "STRING", "description": "Exact or partial vehicle registration plate."},
                    "tenure_id": {"type": "STRING"},
                    "session_id": {"type": "STRING"},
                    "doc_kind": {"type": "STRING", "description": "'all' (default), 'covernote', 'source', or 'generated'."},
                    "policy_year": {"type": "INTEGER"},
                    "limit": {"type": "INTEGER"},
                },
            },
        },
        {
            "name": "inspect_stored_file",
            "description": (
                "Inspect an uploaded PDF/image or generated PDF using PyMuPDF + Flash-Lite multimodal Vision. "
                "Returns exact observed text/fields AND verified clickable Source PDF links. "
                "Optionally sets stage_for_sandbox=True to copy the file into sandbox in/ for Python conversion/processing."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "session_id": {"type": "STRING", "description": "Session UUID."},
                    "file_id": {"type": "STRING", "description": "UploadedFile UUID."},
                    "version_id": {"type": "STRING", "description": "GeneratedPdfVersion UUID."},
                    "instruction": {"type": "STRING", "description": "What to verify or extract from the document pages."},
                    "pages": {"type": "ARRAY", "items": {"type": "INTEGER"}, "description": "1-based page numbers (default [1,2,3], max 6)."},
                    "stage_for_sandbox": {"type": "BOOLEAN", "description": "Set true to also copy the file into sandbox in/."},
                },
                "required": ["instruction"],
            },
        },
        {
            "name": "stage_stored_files",
            "description": (
                "Stage up to 50 stored PDFs/files (by session_ids or file_ids) into sandbox in/ so run_sandbox_python "
                "can convert, merge, parse, or package them. NOTE: if user wants to approve before zipping, call propose_plan instead!"
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "session_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "file_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
            },
        },
        {
            "name": "run_sandbox_python",
            "description": (
                "Execute Python code inside an isolated sandbox (no secrets/network) to generate ANY formatted artifact in OUT_DIR ('out/'): "
                ".xlsx, .docx, .pptx, .pdf, .zip, .json, .csv, .png charts/infographics, .svg, or interactive .html dashboards/YoY graphs. "
                "Reads staged files from IN_DIR ('in/'). Pre-loaded: openpyxl, docx, pptx, plt (matplotlib), Image (PIL), fitz (PyMuPDF), zipfile, json, csv, Decimal."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "code": {"type": "STRING", "description": "Complete Python script writing output file(s) to OUT_DIR / '<filename>'."},
                    "reason": {"type": "STRING", "description": "Short 4-8 word summary of what this script generates."},
                    "timeout_seconds": {"type": "INTEGER", "description": "Optional timeout 5..90s (default 45)."},
                },
                "required": ["code", "reason"],
            },
        },
        {
            "name": "propose_plan",
            "description": (
                "Universal Plan Mode: propose an interactive Side-by-Side Comparison & Checkbox Approval Plan BEFORE mutating any DB records, "
                "staff/security/benefit settings, or bundling approved files into a ZIP. Wait for the user to approve checkboxes in UI."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING", "description": "Clear plan title."},
                    "summary": {"type": "STRING", "description": "Concise explanation of findings and proposed changes."},
                    "plan_kind": {"type": "STRING", "description": "'db_fix', 'file_bundle', 'config_change', 'cleanup', or 'generic'."},
                    "items": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "item_id": {"type": "STRING"},
                                "action_type": {
                                    "type": "STRING",
                                    "description": (
                                        "One of: 'update_customer_account', 'update_insurance_tenure', 'update_draft_fields', "
                                        "'update_tracked_vehicle', 'update_user_account', 'update_security_policy', "
                                        "'revoke_security_ban', 'update_benefit_or_catalog', 'trash_sessions', 'bundle_files_to_zip'."
                                    ),
                                },
                                "label": {"type": "STRING", "description": "Row title (e.g. 'Ramacon Sdn Bhd — BRN')."},
                                "target_entity": {"type": "STRING"},
                                "target_id": {"type": "STRING", "description": "Primary UUID of record to update or bundle."},
                                "field": {"type": "STRING", "description": "Field name being changed."},
                                "current_value": {"type": "STRING", "description": "Current value in DB."},
                                "proposed_value": {"type": "STRING", "description": "Proposed new value or action."},
                                "reason": {"type": "STRING", "description": "Evidence/reason why."},
                                "evidence_links": {
                                    "type": "ARRAY",
                                    "items": {
                                        "type": "OBJECT",
                                        "properties": {
                                            "label": {"type": "STRING"},
                                            "href": {"type": "STRING"},
                                        },
                                    },
                                },
                                "payload": {"type": "OBJECT", "description": "Typed execution payload e.g. {'updates': {...}, 'sync_tenures': true} or {'session_id': '...'}."},
                                "checked_by_default": {"type": "BOOLEAN"},
                            },
                            "required": ["action_type", "label", "target_id"],
                        },
                    },
                },
                "required": ["title", "summary", "items"],
            },
        },
        {
            "name": "bulk_check_plates",
            "description": (
                "Check existence of 3 to 5,000 vehicle registration plates in ONE fast pass across "
                "active motor_ledger tenures, tracked_vehicles, vehicle_plate_history, and client_records. "
                "Set use_user_message=True whenever checking plates pasted in the user's message so zero plates are dropped."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "plates": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "use_user_message": {"type": "BOOLEAN"},
                    "reason": {"type": "STRING"},
                },
                "required": ["reason"],
            },
        },
        {
            "name": "export_sql_to_excel",
            "description": "Fast direct-to-Excel (.xlsx) export from a read-only SQL query over ai_v_* views (up to 25,000 rows).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "sql": {"type": "STRING"},
                    "filename": {"type": "STRING"},
                    "sheet_name": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["sql", "filename", "reason"],
            },
        },
        {
            "name": "get_comparison_matrix_detail",
            "description": (
                "Run RiskLocker's exact Decimal comparison & ranking engine for a specific tenure_id. "
                "Returns all insurer quotes, winner recommendation, towing km, betterment waiver, and YoY delta vs previous policy."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {"tenure_id": {"type": "STRING"}},
                "required": ["tenure_id"],
            },
        },
        {
            "name": "calculate_road_tax_tool",
            "description": "Compute official Malaysian JPJ road tax (ICE CC or EV kW or Commercial kg).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "capacity": {"type": "STRING"},
                    "vehicle_type": {"type": "STRING"},
                    "jurisdiction": {"type": "STRING"},
                    "owner_type": {"type": "STRING"},
                },
                "required": ["capacity"],
            },
        },
        {
            "name": "inspect_duplicate_sessions_or_catalog",
            "description": "Inspect duplicate session uploads (for 1-click cleanup card) or compare/inspect insurer benefit catalogs.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "intent": {"type": "STRING"},
                    "company_name": {"type": "STRING"},
                },
                "required": ["intent"],
            },
        },
    ]
    if is_admin:
        decls.append(
            {
                "name": "inspect_system_source",
                "description": (
                    "Read-only inspector for RiskLocker source files (frontend/src, backend/app, migrations, docs). "
                    "Use action='list', 'search', or 'read' to verify UI button sizes, Tailwind classes, routes, configs, or structural issues."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "action": {"type": "STRING", "description": "'list', 'search', or 'read'."},
                        "path": {"type": "STRING", "description": "Relative path under frontend/src, backend/app, migrations, or docs."},
                        "pattern": {"type": "STRING", "description": "Search regex/text when action='search'."},
                        "start_line": {"type": "INTEGER"},
                        "end_line": {"type": "INTEGER"},
                    },
                    "required": ["action"],
                },
            }
        )
    if include_web_research:
        decls.append(
            {
                "name": "web_research",
                "description": "Search the live web via Gemini Google Search for external Malaysian JPJ, SSM/company, or vehicle facts.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"query": {"type": "STRING", "description": "Targeted factual search query."}},
                    "required": ["query"],
                },
            }
        )
    return [{"function_declarations": decls}]


def _compact_comparison_summary(comp_data: dict[str, Any]) -> dict[str, Any]:
    entries = []
    for e in comp_data.get("entries") or []:
        if e.get("is_hidden"):
            continue
        entries.append(
            {
                "entry_id": e.get("id"),
                "company_name": e.get("company_name"),
                "sum_insured": e.get("sum_insured"),
                "valuation_type": e.get("valuation_type"),
                "motor_premium": e.get("motor_premium"),
                "road_tax": e.get("road_tax"),
                "runner_fee": e.get("runner_fee"),
                "total_payable": e.get("total_payable"),
                "discount": e.get("discount"),
                "towing_limit": e.get("towing_limit"),
                "towing_km": e.get("towing_km"),
                "waiver_betterment": e.get("waiver_betterment"),
                "betterment_display": e.get("betterment_display"),
                "windscreen_sum_insured": e.get("windscreen_sum_insured"),
                "special_perils": e.get("special_perils"),
                "rank": e.get("manual_rank") or e.get("rank"),
                "is_recommended": e.get("is_recommended"),
                "session_id": e.get("session_id"),
            }
        )
    tenure = comp_data.get("tenure") or {}
    return {
        "tenure_id": tenure.get("id"),
        "vehicle_no": tenure.get("vehicle_no"),
        "customer_name": tenure.get("customer_name"),
        "coverage_start_date": tenure.get("coverage_start_date"),
        "coverage_end_date": tenure.get("coverage_end_date"),
        "stage": tenure.get("stage"),
        "ncd_percentage": tenure.get("ncd_percentage"),
        "entries": entries,
        "yoy_insight": comp_data.get("yoy_insight"),
    }


def _maybe_compact_thread(
    db: Session,
    *,
    thread: CopilotThread,
    user: User,
    gateway: Any,
    compact_threshold_tokens: int = 30_000,
) -> None:
    """Summarize older completed turns into thread.compacted_summary once uncompacted history grows."""
    msgs = list(
        db.scalars(
            select(CopilotMessage)
            .where(CopilotMessage.thread_id == thread.id)
            .order_by(CopilotMessage.created_at.asc())
        ).all()
    )
    if len(msgs) <= 12:
        return

    start_idx = 0
    if thread.compacted_up_to_message_id:
        for idx, m in enumerate(msgs):
            if str(m.id) == str(thread.compacted_up_to_message_id):
                start_idx = idx + 1
                break

    uncompacted = msgs[start_idx:]
    if len(uncompacted) <= 10:
        return

    est_tokens = sum(max(20, len(m.content_markdown or "") // 4) for m in uncompacted)
    if est_tokens < compact_threshold_tokens:
        return

    # Keep the latest 8 messages (4 full turns) raw; compact the rest
    to_compact = uncompacted[:-8]
    if len(to_compact) < 2:
        return
    while to_compact and to_compact[-1].role != "assistant":
        to_compact.pop()
    if not to_compact:
        return

    transcript_lines = []
    if thread.compacted_summary:
        transcript_lines.append(f"PREVIOUS SUMMARY:\n{thread.compacted_summary}\n")
    for m in to_compact:
        transcript_lines.append(f"{m.role.upper()}: {(m.content_markdown or '')[:4000]}")

    payload = {
        "system_instruction": {
            "parts": [
                {
                    "text": (
                        "Compress this conversation history into a dense, factual summary (max 500 words) preserving "
                        "all vehicle plates, customer names, BRNs/IDs, tenure_ids, session_ids, years, RM amounts, "
                        "generated artifacts, action plans, and user preferences."
                    )
                }
            ]
        },
        "contents": [{"role": "user", "parts": [{"text": "\n".join(transcript_lines)}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1200},
    }
    try:
        summary = gateway.execute_gemini_request(
            payload=payload,
            estimated_tokens=min(8_000, est_tokens),
            timeout_seconds=18.0,
            max_attempts=1,
            max_wait_seconds=10.0,
            purpose="copilot_compact",
            actor_user_id=user.id,
            priority=25,
            allow_quota_raise=False,
            parse_fn=lambda d: (
                "".join(
                    str(p.get("text") or "")
                    for p in (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                    if isinstance(p, dict) and "text" in p and not p.get("thought")
                ).strip()
                or None
            ),
        )
        if summary:
            thread.compacted_summary = summary[:6_000]
            thread.compacted_up_to_message_id = to_compact[-1].id
            db.commit()
    except Exception as exc:
        logger.debug("Copilot thread compaction skipped: %s", exc)


def _deterministic_offline_fallback(
    db: Session,
    query: str,
    observed_rows: list[dict[str, Any]],
) -> tuple[str, list[dict[str, str]]]:
    """Safe fallback when Gemini quota is paused/exhausted or offline."""
    plates = re.findall(r"\b[A-Z]{1,3}\s?\d{1,4}[A-Z]?\b", query.upper())
    collected = list(observed_rows)
    if not collected and plates:
        clean_p = plates[0].replace(" ", "")
        try:
            res = execute_readonly_sql(
                db,
                f"SELECT tenure_id, vehicle_no, customer_name, policy_year, stage, winning_company, won_premium "
                f"FROM ai_v_motor_ledger WHERE REPLACE(UPPER(vehicle_no), ' ', '') LIKE '%{clean_p}%' "
                f"ORDER BY coverage_start_date DESC",
                max_rows=20,
            )
            collected.extend(res["rows"])
        except Exception:
            pass

    links = _collect_verified_links(collected)
    if collected:
        lines = [
            f"⚠️ **Live AI reasoning is temporarily unavailable or paused**, so I pulled direct database records for you ({len(collected)} match(es)):",
            "",
        ]
        for r in collected[:10]:
            vno = r.get("vehicle_no") or "—"
            cust = r.get("customer_name") or "—"
            yr = r.get("policy_year") or ""
            stg = r.get("stage") or r.get("tenure_stage") or "—"
            prem = r.get("won_premium") or r.get("total_payable")
            prem_txt = f"RM {prem:,.2f}" if isinstance(prem, (int, float)) else "—"
            lines.append(f"- **{vno}** ({yr}) · {cust} · Stage: `{stg}` · {prem_txt}")
        return "\n".join(lines), links

    return (
        "⚠️ **AI Copilot is currently paused or reached its daily quota reserve.** "
        "Please ask an Admin to check `/settings/ai-engine`, or wait for the next Pacific Time quota reset.",
        links,
    )


def stream_agent_turn(
    *,
    session_factory: Callable[[], Session],
    user_id: str,
    thread_id: str,
    message_text: str,
    page_context: dict[str, Any] | None = None,
    enable_web_research: bool = False,
    gateway: Any = None,
) -> Generator[dict[str, Any], None, None]:
    """Run the autonomous ReAct Copilot loop with real SSE streaming, Brain context, Sandbox, and Plan Mode."""
    cleaned_query = (message_text or "").strip()
    if not cleaned_query:
        yield {"type": "error", "code": "empty_message", "message": "Message cannot be empty."}
        return

    gw = gateway or get_fleet_gateway()
    cancel_event = _register_user_stream(user_id)

    observed_rows: list[dict[str, Any]] = []
    extra_evidence_links: list[dict[str, str]] = []
    tool_trace: list[dict[str, Any]] = []
    action_cards: list[dict[str, Any]] = []
    created_plan_ids: list[str] = []
    artifacts_out: list[CopilotArtifact] = []
    artifact_ids: list[str] = []
    total_prompt_tokens = 0
    total_candidate_tokens = 0
    total_tokens_turn = 0
    last_model_used: str | None = None
    user_msg_id: str = new_id()
    assistant_msg_id: str = new_id()
    sandbox_dir = (QC_TEMP_ROOT / "copilot_sandbox" / new_id()).resolve()
    sandbox_in_dir = sandbox_dir / "in"
    sandbox_out_dir = sandbox_dir / "out"

    try:
        # Step 1: Load user, thread, quota, Brain context, and conversation history
        with session_factory() as db:
            user = db.get(User, user_id)
            if not user:
                yield {"type": "error", "code": "unauthorized", "message": "User session not found."}
                return

            thread = db.get(CopilotThread, thread_id)
            if not thread or thread.deleted_at is not None or str(thread.user_id) != str(user.id):
                yield {"type": "error", "code": "not_found", "message": "Copilot thread not found."}
                return

            policy = get_copilot_quota_policy(db)
            quota = get_user_copilot_quota(db, user)
            if not policy["enabled"]:
                yield {
                    "type": "error",
                    "code": "copilot_paused",
                    "message": "AI Copilot is currently paused by an administrator to preserve extraction capacity.",
                    "quota": quota,
                }
                return
            if quota["turns_used"] >= quota["turns_limit"] or quota["tokens_used"] >= quota["tokens_limit"]:
                yield {
                    "type": "error",
                    "code": "user_quota_exceeded",
                    "message": f"You have reached today's Copilot limit ({quota['turns_used']}/{quota['turns_limit']} chats).",
                    "quota": quota,
                }
                return

            # Persist user message immediately so thread history is durable
            now_dt = datetime.now(timezone.utc)
            u_msg = CopilotMessage(
                id=user_msg_id,
                thread_id=thread.id,
                role="user",
                content_markdown=cleaned_query,
            )
            db.add(u_msg)
            thread.last_message_at = now_dt
            if page_context and not thread.anchor_id:
                if page_context.get("anchor_id"):
                    thread.anchor_type = str(page_context.get("anchor_type") or "")[:40] or None
                    thread.anchor_id = str(page_context.get("anchor_id") or "")[:120] or None
                    thread.anchor_label = str(page_context.get("anchor_label") or "")[:255] or None
            db.commit()

            yield {"type": "thread", "thread": serialize_thread(thread, owner=user)}

            dynamic_system_prompt = _build_agent_system_prompt(db, user, cleaned_query)

            # Build conversation contents from compacted summary + up to 30 recent messages
            contents: list[dict[str, Any]] = []
            if thread.compacted_summary:
                contents.append(
                    {
                        "role": "user",
                        "parts": [{"text": f"[CONVERSATION MEMORY SUMMARY]\n{thread.compacted_summary}"}],
                    }
                )
                contents.append({"role": "model", "parts": [{"text": "Understood, continuing with that context."}]})

            recent_msgs = list(
                db.scalars(
                    select(CopilotMessage)
                    .where(CopilotMessage.thread_id == thread.id)
                    .order_by(CopilotMessage.created_at.desc())
                    .limit(31)
                ).all()
            )
            recent_msgs.reverse()
            for rm in recent_msgs[:-1]:
                contents.append(
                    {
                        "role": "user" if rm.role == "user" else "model",
                        "parts": [{"text": (rm.content_markdown or "")[:16_000]}],
                    }
                )

            ctx_banner = ""
            if page_context and any(
                page_context.get(k) for k in ("pathname", "anchor_id", "anchor_label", "inspected_element")
            ):
                ctx_lines = [
                    f"[ACTIVE SCREEN CONTEXT: pathname={page_context.get('pathname') or '/'}, "
                    f"anchor_type={page_context.get('anchor_type') or 'none'}, "
                    f"anchor_id={page_context.get('anchor_id') or 'none'}, "
                    f"anchor_label={page_context.get('anchor_label') or 'none'}]"
                ]
                if isinstance(page_context.get("inspected_element"), dict):
                    ctx_lines.append(
                        f"[INSPECTED UI ELEMENT: {json.dumps(page_context['inspected_element'], default=str)}]"
                    )
                ctx_banner = "\n".join(ctx_lines) + "\n\n"
            contents.append({"role": "user", "parts": [{"text": f"{ctx_banner}{cleaned_query}"}]})

            max_hops = int(policy["max_tool_hops"])
            max_input_tok = int(policy["max_input_tokens_per_turn"])
            is_admin_user = (user.role or "").lower() in ("admin", "dev")
            turn_token_cap = int(
                policy.get("max_tokens_per_turn", 2_000_000)
                if is_admin_user
                else policy.get("staff_max_tokens_per_turn", 500_000)
            )

        # Step 2: Deterministic Zero-Token Bulk Fast-Path OR Autonomous ReAct Loop
        extracted_plates, dup_plate_count = _extract_bulk_plates_from_message(cleaned_query)
        final_markdown = ""
        streamed_text_chunks: list[str] = []
        streamed_live = False
        model_reply_telemetry: list[dict[str, Any]] = []
        orchestrator = get_copilot_orchestrator()
        token_cap_reached = False
        prefer_all_ledger_rows = False

        if len(extracted_plates) > 5000:
            last_model_used = "direct-db-verified"
            final_markdown = (
                f"⚠️ **Batch size limit exceeded ({len(extracted_plates):,} unique plates detected).** "
                "Single-batch verification supports up to **5,000** unique plates to guarantee 100% completeness without truncation. "
                "Please split your paste into batches of 5,000 or fewer plates."
            )
        elif _is_pure_bulk_plate_check(
            cleaned_query,
            extracted_plates,
            enable_web_research=enable_web_research,
        ):
            step_id = new_id()[:8]
            step_label = f"Verify {len(extracted_plates):,} vehicle plates across ledger & records"
            yield {
                "type": "step",
                "step_id": step_id,
                "status": "running",
                "tool": "bulk_check_plates",
                "label": step_label,
            }
            t_tool0 = time.perf_counter()
            step_status = "done"
            step_rows: int | None = None
            with session_factory() as bulk_db:
                bulk_user = bulk_db.get(User, user_id)
                bulk_summary, all_bulk_rows, matched_rows = _execute_bulk_check_plates_full(
                    bulk_db, extracted_plates
                )
                observed_rows.extend(matched_rows)
                step_rows = int(bulk_summary.get("total_checked") or 0)
                prefer_all_ledger_rows = True
                last_model_used = "direct-db-verified"
                final_markdown = _render_deterministic_bulk_report(
                    bulk_summary,
                    all_bulk_rows,
                    duplicate_count=dup_plate_count,
                )

                low_q = cleaned_query.lower()
                wants_excel = bulk_summary["total_checked"] >= 50 or any(
                    kw in low_q for kw in ("excel", "xlsx", "export", "spreadsheet")
                )
                if wants_excel and bulk_user and all_bulk_rows:
                    try:
                        xl_cols = [
                            "#",
                            "vehicle_no",
                            "queried_plate",
                            "customer_name",
                            "ledger_status",
                            "policy_years",
                            "stage",
                            "expiry_date",
                            "winning_company",
                            "comparison_quotes",
                            "detail",
                        ]
                        xl_rows = [
                            {
                                "#": r.get("index"),
                                "vehicle_no": r.get("vehicle_no") or r.get("queried_plate"),
                                "queried_plate": r.get("queried_plate"),
                                "customer_name": r.get("customer_name") or "",
                                "ledger_status": r.get("ledger_status"),
                                "policy_years": ", ".join(str(y) for y in (r.get("all_policy_years") or []))
                                or (str(r["policy_year"]) if r.get("policy_year") else ""),
                                "stage": r.get("stage") or "",
                                "expiry_date": r.get("expiry_date") or "",
                                "winning_company": r.get("winning_company") or "",
                                "comparison_quotes": int(r.get("comparison_quote_count") or 0)
                                if r.get("in_motor_ledger")
                                else "",
                                "detail": r.get("other_reason") or "",
                            }
                            for r in all_bulk_rows
                        ]
                        art, _art_meta = export_rows_to_excel(
                            bulk_db,
                            user=bulk_user,
                            thread_id=thread_id,
                            message_id=None,
                            columns=xl_cols,
                            rows=xl_rows,
                            filename=f"bulk_plate_check_{bulk_summary['total_checked']}_vehicles.xlsx",
                            sheet_name="Vehicle Status",
                        )
                        bulk_db.commit()
                        artifact_ids.append(str(art.id))
                        artifacts_out.append(art)
                        yield {"type": "artifact", "artifact": serialize_artifact(art)}
                    except Exception as exc:
                        bulk_db.rollback()
                        logger.warning("Zero-token bulk Excel attachment skipped: %s", exc)

            elapsed_ms = int((time.perf_counter() - t_tool0) * 1000)
            trace_item = {
                "step_id": step_id,
                "status": step_status,
                "tool": "bulk_check_plates",
                "label": step_label,
                "sql": None,
                "row_count": step_rows,
                "elapsed_ms": elapsed_ms,
            }
            tool_trace.append(trace_item)
            yield {"type": "step", **trace_item}
        else:
            pool = get_key_pool()
            has_keys = bool(pool.get_all_keys())
            tools_spec = _tool_declarations(include_web_research=enable_web_research, is_admin=is_admin_user)
            sandbox_dir.mkdir(parents=True, exist_ok=True)
            sandbox_in_dir.mkdir(parents=True, exist_ok=True)
            sandbox_out_dir.mkdir(parents=True, exist_ok=True)
            continuations_used = 0

            if has_keys:
                for hop in range(max_hops + 1):
                    if cancel_event.is_set():
                        yield {"type": "error", "code": "cancelled", "message": "Request stopped."}
                        return

                    if total_tokens_turn >= turn_token_cap:
                        token_cap_reached = True
                        break

                    use_tools = hop < max_hops
                    remaining_turn_budget = max(4096, turn_token_cap - total_tokens_turn)
                    payload: dict[str, Any] = {
                        "system_instruction": {"parts": [{"text": dynamic_system_prompt}]},
                        "contents": contents,
                        "generationConfig": {
                            "temperature": 0.2,
                            "maxOutputTokens": min(65_536, remaining_turn_budget),
                        },
                    }
                    if use_tools:
                        payload["tools"] = tools_spec

                    raw_est_tok = max(400, len(json.dumps(payload, default=str)) // 4)
                    if raw_est_tok > max_input_tok or raw_est_tok > 220_000:
                        token_cap_reached = True
                        break
                    est_tok = raw_est_tok

                    hop_telemetry: list[dict[str, Any]] = []
                    status_q: queue.Queue[dict[str, Any]] = queue.Queue()
                    worker_result: dict[str, Any] = {}
                    hop_streamed_chunks: list[str] = []

                    def _emit_delta(txt: str) -> None:
                        if not txt:
                            return
                        if not hop_streamed_chunks and streamed_text_chunks:
                            status_q.put({"type": "delta", "text": "\n\n"})
                        hop_streamed_chunks.append(txt)
                        status_q.put({"type": "delta", "text": txt})

                    def _run_orchestrated_hop() -> None:
                        try:
                            with orchestrator.acquire_turn_slot(
                                user_id=user_id,
                                estimated_tokens=est_tok,
                                cancel_event=cancel_event,
                                on_status=lambda st: status_q.put({"type": "queue_status", **st}),
                                max_wait_seconds=95.0,
                            ):
                                if hasattr(gw, "execute_gemini_stream_request"):
                                    resp = gw.execute_gemini_stream_request(
                                        payload=payload,
                                        estimated_tokens=est_tok,
                                        timeout_seconds=120.0,
                                        max_attempts=3,
                                        max_wait_seconds=95.0,
                                        purpose="copilot_agent",
                                        actor_user_id=user_id,
                                        priority=10,
                                        telemetry_log=hop_telemetry,
                                        allow_quota_raise=True,
                                        on_wait_cb=lambda st: status_q.put({"type": "queue_status", **st}),
                                        on_delta_cb=_emit_delta,
                                        cancel_event=cancel_event,
                                    )
                                else:
                                    resp = gw.execute_gemini_request(
                                        payload=payload,
                                        estimated_tokens=est_tok,
                                        timeout_seconds=60.0,
                                        max_attempts=2,
                                        max_wait_seconds=95.0,
                                        purpose="copilot_agent",
                                        actor_user_id=user_id,
                                        priority=10,
                                        telemetry_log=hop_telemetry,
                                        allow_quota_raise=True,
                                        on_wait_cb=lambda st: status_q.put({"type": "queue_status", **st}),
                                        parse_fn=lambda d: d if (d.get("candidates") or []) else None,
                                    )
                                worker_result["resp"] = resp
                        except BaseException as exc:
                            worker_result["exc"] = exc
                        finally:
                            status_q.put({"type": "_worker_done"})

                    t_hop = threading.Thread(target=_run_orchestrated_hop, daemon=True)
                    t_hop.start()
                    while True:
                        if cancel_event.is_set():
                            yield {"type": "error", "code": "cancelled", "message": "Request stopped."}
                            return
                        try:
                            evt = status_q.get(timeout=0.25)
                        except queue.Empty:
                            if not t_hop.is_alive():
                                break
                            continue
                        if evt.get("type") == "_worker_done":
                            break
                        yield evt
                    t_hop.join(timeout=1.0)

                    if "exc" in worker_result:
                        exc = worker_result["exc"]
                        if isinstance(exc, InterruptedError):
                            yield {"type": "error", "code": "cancelled", "message": "Request stopped."}
                            return
                        if isinstance(exc, QuotaExhaustedError):
                            logger.info("Copilot quota exhausted/paused: %s", exc)
                            raw_resp = None
                            if not final_markdown and not streamed_text_chunks:
                                final_markdown, _ = _deterministic_offline_fallback_with_session(
                                    session_factory, cleaned_query, observed_rows
                                )
                            break
                        if isinstance(exc, TimeoutError):
                            raw_resp = None
                            if not final_markdown and not streamed_text_chunks:
                                final_markdown = f"⚠️ **Queue wait timeout:** {exc}"
                            break
                        raise exc
                    raw_resp = worker_result.get("resp")

                    if hop_telemetry:
                        model_reply_telemetry.extend(hop_telemetry)
                        last_t = hop_telemetry[-1]
                        total_prompt_tokens += int(last_t.get("prompt_tokens", 0) or 0)
                        total_candidate_tokens += int(last_t.get("candidate_tokens", 0) or 0)
                        total_tokens_turn += int(last_t.get("total_tokens", 0) or 0)
                        last_model_used = last_t.get("model") or last_model_used

                    if not raw_resp:
                        break

                    candidates = raw_resp.get("candidates") or []
                    if not candidates:
                        break
                    cand0 = candidates[0]
                    finish_reason = str(cand0.get("finishReason") or "STOP").upper()
                    model_content = cand0.get("content") or {}
                    parts = model_content.get("parts") or []
                    contents.append({"role": "model", "parts": parts})

                    function_calls = [p["functionCall"] for p in parts if isinstance(p, dict) and "functionCall" in p]
                    text_parts = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and "text" in p and not p.get("thought")]

                    if not function_calls:
                        hop_text = "".join(text_parts).strip()
                        if hop_streamed_chunks:
                            streamed_live = True
                            if streamed_text_chunks:
                                streamed_text_chunks.append("\n\n")
                            streamed_text_chunks.extend(hop_streamed_chunks)
                            final_markdown = "".join(streamed_text_chunks).strip()
                        elif hop_text:
                            final_markdown = f"{final_markdown}\n\n{hop_text}".strip() if final_markdown else hop_text
                        if finish_reason == "MAX_TOKENS" and continuations_used < 3 and total_tokens_turn < turn_token_cap:
                            continuations_used += 1
                            contents.append(
                                {
                                    "role": "user",
                                    "parts": [{"text": "Continue seamlessly from the exact point you stopped without repeating anything."}],
                                }
                            )
                            continue
                        break

                    if hop_streamed_chunks and not streamed_live:
                        yield {"type": "reset_draft"}

                    # Execute each tool call requested by Flash-Lite inside a short-lived DB session
                    function_response_parts: list[dict[str, Any]] = []
                    for fc in function_calls:
                        if cancel_event.is_set():
                            yield {"type": "error", "code": "cancelled", "message": "Request stopped."}
                            return

                        fn_name = str(fc.get("name") or "")
                        fn_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                        step_id = new_id()[:8]
                        step_label = str(fn_args.get("reason") or fn_name.replace("_", " ").title())

                        yield {
                            "type": "step",
                            "step_id": step_id,
                            "status": "running",
                            "tool": fn_name,
                            "label": step_label,
                        }

                        t_tool0 = time.perf_counter()
                        tool_out: dict[str, Any]
                        step_sql: str | None = None
                        step_rows: int | None = None
                        step_status = "done"

                        with session_factory() as tool_db:
                            tool_user = tool_db.get(User, user_id)
                            if not tool_user:
                                step_status = "error"
                                tool_out = {"error": "Unauthorized"}

                            elif fn_name == "memory_manage":
                                act = str(fn_args.get("action") or "list").strip().lower()
                                try:
                                    if act == "list":
                                        mems = list_memories(
                                            tool_db,
                                            tool_user,
                                            scope=fn_args.get("scope"),
                                            category=fn_args.get("category"),
                                            search=fn_args.get("search"),
                                        )
                                        step_rows = len(mems)
                                        tool_out = {"memories": mems, "count": len(mems)}
                                    elif act == "save":
                                        saved = save_memory(
                                            tool_db,
                                            tool_user,
                                            title=str(fn_args.get("title") or "Saved Note"),
                                            content=str(fn_args.get("content") or ""),
                                            category=str(fn_args.get("category") or "general"),
                                            scope=str(fn_args.get("scope") or "user"),
                                            tags=fn_args.get("tags") if isinstance(fn_args.get("tags"), list) else None,
                                            memory_id=fn_args.get("memory_id"),
                                        )
                                        tool_out = {"status": "saved", "memory": saved}
                                    elif act == "delete":
                                        res = delete_memory(tool_db, tool_user, str(fn_args.get("memory_id") or ""))
                                        tool_out = res
                                    else:
                                        step_status = "error"
                                        tool_out = {"error": f"Unsupported memory_manage action: {act}"}
                                except Exception as exc:
                                    tool_db.rollback()
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "skill_manage":
                                act = str(fn_args.get("action") or "list").strip().lower()
                                try:
                                    if act == "list":
                                        sks = list_skills(tool_db, tool_user, scope=fn_args.get("scope"))
                                        step_rows = len(sks)
                                        tool_out = {
                                            "skills": [
                                                {
                                                    "id": s["id"],
                                                    "slug": s["slug"],
                                                    "name": s["name"],
                                                    "scope": s["scope"],
                                                    "description": s["description"],
                                                    "trigger_hints": s["trigger_hints"],
                                                }
                                                for s in sks
                                            ],
                                            "count": len(sks),
                                        }
                                    elif act == "get":
                                        ident = str(fn_args.get("slug") or fn_args.get("skill_id") or "")
                                        sk = get_skill_by_slug_or_id(tool_db, tool_user, ident)
                                        if not sk:
                                            step_status = "error"
                                            tool_out = {"error": f"Skill '{ident}' not found."}
                                        else:
                                            tool_out = {"skill": sk}
                                    elif act == "save":
                                        saved = save_skill(
                                            tool_db,
                                            tool_user,
                                            name=str(fn_args.get("name") or fn_args.get("slug") or "Custom Skill"),
                                            instructions_markdown=str(fn_args.get("instructions_markdown") or ""),
                                            description=str(fn_args.get("description") or ""),
                                            slug=fn_args.get("slug"),
                                            trigger_hints=fn_args.get("trigger_hints")
                                            if isinstance(fn_args.get("trigger_hints"), list)
                                            else None,
                                            scope=str(fn_args.get("scope") or "user"),
                                            skill_id=fn_args.get("skill_id"),
                                        )
                                        tool_out = {"status": "saved", "skill": saved}
                                    elif act == "delete":
                                        res = delete_skill(tool_db, tool_user, str(fn_args.get("skill_id") or ""))
                                        tool_out = res
                                    else:
                                        step_status = "error"
                                        tool_out = {"error": f"Unsupported skill_manage action: {act}"}
                                except Exception as exc:
                                    tool_db.rollback()
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "db_inspect_schema":
                                try:
                                    sch = inspect_database_schema(
                                        tool_db,
                                        user_role=tool_user.role,
                                        table_filter=fn_args.get("table_filter"),
                                        tables=fn_args.get("tables") if isinstance(fn_args.get("tables"), list) else None,
                                    )
                                    step_rows = len(sch.get("tables") or []) + len(sch.get("views") or [])
                                    tool_out = sch
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "db_query":
                                raw_sql = str(fn_args.get("sql") or "")
                                step_sql = raw_sql
                                out_mode = str(fn_args.get("output_mode") or "inline").strip().lower()
                                try:
                                    if out_mode == "file":
                                        fname = str(fn_args.get("filename") or "query_data.json")
                                        m_rows = max(1, min(int(fn_args.get("max_rows") or 50_000), 50_000))
                                        fres = export_sql_to_scratch_file(
                                            tool_db,
                                            raw_sql,
                                            dest_dir=sandbox_in_dir,
                                            filename=fname,
                                            user_role=tool_user.role,
                                            max_rows=m_rows,
                                        )
                                        step_rows = int(fres["row_count"])
                                        tool_out = fres
                                    else:
                                        m_rows = max(1, min(int(fn_args.get("max_rows") or 200), 200))
                                        sql_res = execute_readonly_sql(
                                            tool_db,
                                            raw_sql,
                                            max_rows=m_rows,
                                            timeout_ms=10_000,
                                            allow_full_schema=True,
                                            user_role=tool_user.role,
                                        )
                                        observed_rows.extend(sql_res["rows"][:50])
                                        step_rows = sql_res["row_count"]
                                        tool_out = {
                                            "columns": sql_res["columns"],
                                            "rows": sql_res["rows"],
                                            "row_count": sql_res["row_count"],
                                            "truncated": sql_res["truncated"],
                                        }
                                except (SQLGuardError, Exception) as exc:
                                    step_status = "error"
                                    tool_out = {
                                        "error": str(exc),
                                        "hint": "Call db_inspect_schema to check exact table/column names, and use standard ANSI SQL.",
                                    }

                            elif fn_name == "runtime_inspect":
                                try:
                                    rt_data = inspect_runtime_state(
                                        tool_db, tool_user, domain=str(fn_args.get("domain") or "all")
                                    )
                                    tool_out = rt_data
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "find_documents":
                                try:
                                    py_raw = fn_args.get("policy_year")
                                    doc_res = find_stored_documents(
                                        tool_db,
                                        tool_user,
                                        query=fn_args.get("query"),
                                        plate=fn_args.get("plate"),
                                        tenure_id=fn_args.get("tenure_id"),
                                        session_id=fn_args.get("session_id"),
                                        doc_kind=str(fn_args.get("doc_kind") or "all"),
                                        policy_year=int(py_raw) if py_raw is not None else None,
                                        limit=int(fn_args.get("limit") or 20),
                                    )
                                    extra_evidence_links.extend(doc_res.get("evidence_links") or [])
                                    for d_item in doc_res.get("documents") or []:
                                        observed_rows.append(
                                            {
                                                "tenure_id": d_item.get("tenure_id"),
                                                "session_id": d_item.get("session_id"),
                                                "vehicle_no": d_item.get("vehicle_no"),
                                                "customer_name": d_item.get("customer_name"),
                                                "policy_year": d_item.get("policy_year"),
                                            }
                                        )
                                    step_rows = int(doc_res.get("count") or 0)
                                    tool_out = {
                                        "count": step_rows,
                                        "documents": doc_res.get("documents") or [],
                                    }
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "inspect_stored_file":
                                try:
                                    pages_arg = fn_args.get("pages")
                                    pages_list = [int(p) for p in pages_arg] if isinstance(pages_arg, list) else None
                                    stage_flag = bool(fn_args.get("stage_for_sandbox"))
                                    f_res = inspect_stored_file_with_vision(
                                        tool_db,
                                        tool_user,
                                        gateway=gw,
                                        file_id=fn_args.get("file_id"),
                                        session_id=fn_args.get("session_id"),
                                        version_id=fn_args.get("version_id"),
                                        instruction=str(fn_args.get("instruction") or "Inspect document accurately."),
                                        pages=pages_list,
                                        stage_dir=sandbox_in_dir if stage_flag else None,
                                    )
                                    total_tokens_turn += int(f_res.get("tokens_used") or 0)
                                    extra_evidence_links.extend(f_res.get("evidence_links") or [])
                                    step_rows = len(f_res.get("pages_scanned") or [])
                                    tool_out = f_res
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "stage_stored_files":
                                try:
                                    st_res = stage_stored_files_for_sandbox(
                                        tool_db,
                                        tool_user,
                                        file_ids=fn_args.get("file_ids") if isinstance(fn_args.get("file_ids"), list) else None,
                                        session_ids=fn_args.get("session_ids") if isinstance(fn_args.get("session_ids"), list) else None,
                                        dest_dir=sandbox_in_dir,
                                    )
                                    for sf_item in st_res.get("staged_files") or []:
                                        extra_evidence_links.extend(sf_item.get("links") or [])
                                    step_rows = int(st_res.get("staged_count") or 0)
                                    tool_out = st_res
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "run_sandbox_python":
                                try:
                                    sb_res = run_sandbox_python(
                                        tool_db,
                                        user=tool_user,
                                        thread_id=thread_id,
                                        sandbox_dir=sandbox_dir,
                                        code=str(fn_args.get("code") or ""),
                                        timeout_seconds=int(fn_args.get("timeout_seconds") or 45),
                                    )
                                    art_objs = sb_res.pop("_artifact_objs", [])
                                    for art in art_objs:
                                        artifact_ids.append(str(art.id))
                                        artifacts_out.append(art)
                                        yield {"type": "artifact", "artifact": serialize_artifact(art)}
                                    step_rows = len(art_objs)
                                    if sb_res.get("status") != "ok":
                                        step_status = "error"
                                    tool_out = sb_res
                                except Exception as exc:
                                    tool_db.rollback()
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "propose_plan":
                                try:
                                    plan = create_action_plan(
                                        tool_db,
                                        user=tool_user,
                                        thread_id=thread_id,
                                        message_id=None,
                                        title=str(fn_args.get("title") or "Proposed Action Plan"),
                                        summary=str(fn_args.get("summary") or ""),
                                        plan_kind=str(fn_args.get("plan_kind") or "generic"),
                                        items=fn_args.get("items") if isinstance(fn_args.get("items"), list) else [],
                                    )
                                    created_plan_ids.append(str(plan.id))
                                    plan_card = serialize_plan(plan)
                                    action_cards.append(plan_card)
                                    step_rows = len(plan_card["items"])
                                    tool_out = {
                                        "status": "pending_user_approval",
                                        "plan_id": str(plan.id),
                                        "item_count": len(plan_card["items"]),
                                        "note": "Plan card with per-item checkboxes and evidence links has been shown to the user. Wait for user approval.",
                                    }
                                except Exception as exc:
                                    tool_db.rollback()
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "inspect_system_source":
                                try:
                                    src_res = inspect_system_source(
                                        tool_user,
                                        action=str(fn_args.get("action") or "list"),
                                        path=fn_args.get("path"),
                                        pattern=fn_args.get("pattern"),
                                        start_line=int(fn_args.get("start_line") or 1),
                                        end_line=int(fn_args.get("end_line") or 200),
                                    )
                                    tool_out = src_res
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "bulk_check_plates":
                                arg_plates = fn_args.get("plates")
                                if extracted_plates and (
                                    bool(fn_args.get("use_user_message"))
                                    or len(extracted_plates) > (len(arg_plates) if isinstance(arg_plates, list) else 0)
                                ):
                                    raw_plates: Any = extracted_plates
                                else:
                                    raw_plates = arg_plates
                                try:
                                    bulk_out, matched_rows = _execute_bulk_check_plates(tool_db, raw_plates)
                                    observed_rows.extend(matched_rows)
                                    step_rows = int(bulk_out.get("total_checked") or 0)
                                    tool_out = bulk_out
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "run_readonly_sql":
                                raw_sql = str(fn_args.get("sql") or "")
                                step_sql = raw_sql
                                try:
                                    sql_res = execute_readonly_sql(tool_db, raw_sql, max_rows=50)
                                    observed_rows.extend(sql_res["rows"])
                                    step_rows = sql_res["row_count"]
                                    tool_out = {
                                        "columns": sql_res["columns"],
                                        "rows": sql_res["rows"],
                                        "row_count": sql_res["row_count"],
                                        "truncated": sql_res["truncated"],
                                    }
                                except (SQLGuardError, Exception) as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc), "hint": "Use db_query for full-schema queries."}

                            elif fn_name == "export_sql_to_excel":
                                raw_sql = str(fn_args.get("sql") or "")
                                step_sql = raw_sql
                                fname = str(fn_args.get("filename") or "risklocker_export.xlsx")
                                sname = str(fn_args.get("sheet_name") or "Report")
                                try:
                                    art, art_meta = export_sql_to_excel(
                                        tool_db,
                                        user=tool_user,
                                        thread_id=thread_id,
                                        message_id=None,
                                        sql=raw_sql,
                                        filename=fname,
                                        sheet_name=sname,
                                    )
                                    tool_db.commit()
                                    step_rows = int(art.row_count or 0)
                                    artifact_ids.append(str(art.id))
                                    artifacts_out.append(art)
                                    yield {"type": "artifact", "artifact": serialize_artifact(art)}
                                    tool_out = art_meta
                                except Exception as exc:
                                    tool_db.rollback()
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "get_comparison_matrix_detail":
                                tid = str(fn_args.get("tenure_id") or "").strip()
                                try:
                                    from app.services.marketing_comparison_service import get_marketing_comparison

                                    comp_raw = get_marketing_comparison(tool_db, tid, tool_user, allow_commit=False)
                                    summary = _compact_comparison_summary(comp_raw)
                                    observed_rows.append(
                                        {
                                            "tenure_id": summary.get("tenure_id"),
                                            "vehicle_no": summary.get("vehicle_no"),
                                            "customer_name": summary.get("customer_name"),
                                        }
                                    )
                                    step_rows = len(summary.get("entries") or [])
                                    tool_out = summary
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "calculate_road_tax_tool":
                                try:
                                    from app.services.road_tax_engine import calculate_road_tax_unified

                                    rt = calculate_road_tax_unified(
                                        capacity=str(fn_args.get("capacity") or "1500 CC"),
                                        vehicle_type=str(fn_args.get("vehicle_type") or "Car"),
                                        owner_type=str(fn_args.get("owner_type") or "Individual"),
                                        jurisdiction=str(fn_args.get("jurisdiction") or "West Malaysia"),
                                        db=tool_db,
                                    )
                                    tool_out = rt
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name == "inspect_duplicate_sessions_or_catalog":
                                try:
                                    from app.services.copilot_chat_service import (
                                        get_catalog_status_facts,
                                        get_session_hygiene_facts,
                                    )

                                    intent = str(fn_args.get("intent") or "duplicates").lower()
                                    cname = str(fn_args.get("company_name") or "").strip()
                                    if intent == "duplicates":
                                        sf = get_session_hygiene_facts(tool_db, tool_user)
                                        if sf.get("redundant_sessions_count", 0) > 0:
                                            action_cards.append(
                                                {
                                                    "type": "session_cleanup",
                                                    "title": f"Clean {sf['redundant_sessions_count']} Exact Duplicate Uploads",
                                                    "redundant_count": sf["redundant_sessions_count"],
                                                    "groups": sf.get("duplicate_groups", []),
                                                    "session_ids_to_trash": sf.get("redundant_session_ids", []),
                                                }
                                            )
                                        tool_out = {
                                            "total_active_sessions": sf.get("total_active_sessions"),
                                            "unique_car_plates": sf.get("unique_car_plates_count"),
                                            "redundant_sessions_count": sf.get("redundant_sessions_count"),
                                            "duplicate_sets": sf.get("exact_duplicate_sets_count"),
                                        }
                                    else:
                                        cf = get_catalog_status_facts(tool_db, None, cname or cleaned_query, None)
                                        tool_out = cf
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}

                            elif fn_name in {"web_research", "web_search"} and enable_web_research:
                                q_str = str(fn_args.get("query") or cleaned_query)
                                web_tel: list[dict[str, Any]] = []
                                try:
                                    web_payload = {
                                        "contents": [
                                            {
                                                "role": "user",
                                                "parts": [
                                                    {
                                                        "text": f"Search and answer accurately with verified facts and sources: {q_str}"
                                                    }
                                                ],
                                            }
                                        ],
                                        "tools": [{"google_search": {}}],
                                        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096},
                                    }
                                    web_txt = gw.execute_gemini_request(
                                        payload=web_payload,
                                        estimated_tokens=1_200,
                                        timeout_seconds=35.0,
                                        max_attempts=2,
                                        max_wait_seconds=20.0,
                                        purpose="copilot_web",
                                        actor_user_id=user_id,
                                        priority=15,
                                        telemetry_log=web_tel,
                                        allow_quota_raise=False,
                                        parse_fn=lambda d: (
                                            "".join(
                                                str(p.get("text") or "")
                                                for p in (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                                                if isinstance(p, dict) and "text" in p and not p.get("thought")
                                            ).strip()
                                            or None
                                        ),
                                    )
                                    if web_tel:
                                        total_tokens_turn += int(web_tel[-1].get("total_tokens", 0) or 0)
                                    tool_out = {"answer": web_txt or "No web result returned."}
                                except Exception as exc:
                                    step_status = "error"
                                    tool_out = {"error": str(exc)}
                            else:
                                step_status = "error"
                                tool_out = {"error": f"Unknown or disabled tool: {fn_name}"}

                        elapsed_ms = int((time.perf_counter() - t_tool0) * 1000)
                        trace_item = {
                            "step_id": step_id,
                            "status": step_status,
                            "tool": fn_name,
                            "label": step_label,
                            "sql": step_sql,
                            "row_count": step_rows,
                            "elapsed_ms": elapsed_ms,
                        }
                        tool_trace.append(trace_item)
                        yield {"type": "step", **trace_item}

                        function_response_parts.append(
                            {
                                "functionResponse": {
                                    "name": fn_name,
                                    "response": tool_out,
                                }
                            }
                        )

                    contents.append({"role": "user", "parts": function_response_parts})

        if not final_markdown:
            if streamed_text_chunks:
                final_markdown = "".join(streamed_text_chunks).strip()
            elif token_cap_reached and observed_rows:
                final_markdown = (
                    f"⚠️ **Per-turn token safety cap reached ({total_tokens_turn:,} / {turn_token_cap:,} tok).** "
                    "Showing verified records retrieved before the cap."
                )
            else:
                with session_factory() as fb_db:
                    final_markdown, _ = _deterministic_offline_fallback(fb_db, cleaned_query, observed_rows)
        elif token_cap_reached:
            suffix_note = (
                f"\n\n> **Note:** Stopped additional tool steps at per-turn token cap "
                f"({total_tokens_turn:,} / {turn_token_cap:,} tok)."
            )
            final_markdown += suffix_note
            if streamed_live:
                yield {"type": "delta", "text": suffix_note}

        if observed_rows:
            try:
                with session_factory() as enrich_db:
                    enrich_user = enrich_db.get(User, user_id)
                    if enrich_user:
                        pdf_links = enrich_pdf_links_for_rows(
                            enrich_db,
                            enrich_user,
                            observed_rows,
                            final_markdown=final_markdown,
                            user_query=cleaned_query,
                            max_docs=8,
                        )
                        if pdf_links:
                            extra_evidence_links.extend(pdf_links)
            except Exception as exc:
                logger.debug("PDF link enrichment skipped: %s", exc)

        verified_links: list[dict[str, str]] = []
        seen_hrefs: set[str] = set()
        for ev_lnk in extra_evidence_links:
            href = str(ev_lnk.get("href") or "")
            if not href or href in seen_hrefs or len(verified_links) >= 24:
                continue
            seen_hrefs.add(href)
            item_lnk: dict[str, str] = {
                "kind": str(ev_lnk.get("kind") or "source_pdf"),
                "label": str(ev_lnk.get("label") or "Open Document")[:72],
                "href": href,
            }
            for opt_key in ("download_href", "filename", "subtitle"):
                if ev_lnk.get(opt_key):
                    item_lnk[opt_key] = str(ev_lnk[opt_key])
            verified_links.append(item_lnk)

        nav_links = _collect_verified_links(
            observed_rows,
            final_markdown=final_markdown,
            max_links=12,
            prefer_all_ledger_rows=prefer_all_ledger_rows,
        )
        for nav_lnk in nav_links:
            href = str(nav_lnk.get("href") or "")
            if href and href not in seen_hrefs and len(verified_links) >= 24:
                break
            if href and href not in seen_hrefs:
                seen_hrefs.add(href)
                verified_links.append(nav_lnk)

        if verified_links:
            yield {"type": "links", "links": verified_links}
        if action_cards:
            yield {"type": "actions", "actions": action_cards}

        if not streamed_live:
            chunk_size = max(120, len(final_markdown) // 40)
            for i in range(0, len(final_markdown), chunk_size):
                if cancel_event.is_set():
                    return
                yield {"type": "delta", "text": final_markdown[i : i + chunk_size]}

        # Step 3: Persist assistant message, link artifacts & plans, update thread title/tokens, and auto-compact
        with session_factory() as db:
            thread = db.get(CopilotThread, thread_id)
            user_obj = db.get(User, user_id)
            if not thread or not user_obj:
                return

            a_msg = CopilotMessage(
                id=assistant_msg_id,
                thread_id=thread.id,
                role="assistant",
                content_markdown=final_markdown,
                tool_trace_json=tool_trace,
                verified_links_json=verified_links,
                action_cards_json=action_cards,
                prompt_tokens=total_prompt_tokens,
                candidate_tokens=total_candidate_tokens,
                total_tokens=total_tokens_turn,
                model_used=last_model_used,
            )
            db.add(a_msg)
            db.flush()

            attached_artifacts: list[CopilotArtifact] = []
            if artifact_ids:
                attached_artifacts = list(
                    db.scalars(select(CopilotArtifact).where(CopilotArtifact.id.in_(artifact_ids))).all()
                )
                for art in attached_artifacts:
                    art.message_id = a_msg.id

            if created_plan_ids:
                plans = list(
                    db.scalars(select(CopilotActionPlan).where(CopilotActionPlan.id.in_(created_plan_ids))).all()
                )
                for pl in plans:
                    pl.message_id = a_msg.id

            if thread.title == "New Chat":
                thread.title = _derive_thread_title(cleaned_query, verified_links)
            thread.total_tokens = int(thread.total_tokens or 0) + total_tokens_turn
            thread.last_message_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(a_msg)
            db.refresh(thread)

            updated_quota = get_user_copilot_quota(db, user_obj)

            yield {
                "type": "done",
                "thread": serialize_thread(thread, owner=user_obj),
                "message": serialize_message(a_msg, attached_artifacts),
                "quota": updated_quota,
            }

            if not _is_test_runtime():
                t_id_bg = str(thread.id)
                u_id_bg = str(user_obj.id)

                def _bg_compact() -> None:
                    try:
                        with session_factory() as c_db:
                            c_thread = c_db.get(CopilotThread, t_id_bg)
                            c_user = c_db.get(User, u_id_bg)
                            if c_thread and c_user:
                                _maybe_compact_thread(c_db, thread=c_thread, user=c_user, gateway=gw)
                    except Exception as exc:
                        logger.debug("Background Copilot thread compaction note: %s", exc)

                threading.Thread(target=_bg_compact, daemon=True).start()
    finally:
        _clear_user_stream(user_id, cancel_event)
        try:
            shutil.rmtree(sandbox_dir, ignore_errors=True)
        except Exception:
            pass


def _deterministic_offline_fallback_with_session(
    session_factory: Callable[[], Session],
    query: str,
    observed_rows: list[dict[str, Any]],
) -> tuple[str, list[dict[str, str]]]:
    with session_factory() as db:
        return _deterministic_offline_fallback(db, query, observed_rows)
