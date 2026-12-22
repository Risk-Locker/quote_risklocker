"""Strictly read-only SQL discovery & query executor scoped exclusively to `rl_nonmotor`."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from sqlalchemy import inspect as sa_inspect, text
from sqlalchemy.orm import Session

from app.shared.readonly_sql_validator import (
    ReadOnlySQLViolation,
    json_safe_cell,
    validate_readonly_select_sql,
)


class NonMotorSQLGuardError(ReadOnlySQLViolation):
    """Raised when a Non-Motor Copilot SQL query violates read-only isolation rules."""


NM_ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "nm_sessions",
        "nm_session_documents",
        "nm_clients",
        "nm_policy_programs",
        "nm_intake_batches",
        "nm_intake_items",
        "nm_insurance_classes",
        "nm_insurer_profiles",
        "nm_clause_rules",
        "nm_settings",
        "nm_verification_warnings",
        "nm_copilot_threads",
        "nm_copilot_messages",
        "nm_copilot_artifacts",
        "nm_copilot_memories",
        "nm_copilot_skills",
    }
)

_FORBIDDEN_MOTOR_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "auth_sessions",
        "auth_login_codes",
        "auth_oauth_challenges",
        "auth_otp_challenges",
        "quotation_sessions",
        "sessions",
        "companies",
        "insurance_companies",
        "insurance_tenures",
        "tracked_vehicles",
        "customer_accounts",
        "app_settings",
        "storage_connections",
        "audit_events",
        "copilot_threads",
        "copilot_messages",
        "copilot_artifacts",
    }
)


def inspect_non_motor_schema(db: Session) -> dict[str, Any]:
    """Inspect allowed Non-Motor tables & columns directly from the active rl_nonmotor bind."""
    insp = sa_inspect(db.get_bind())
    tables_info: list[dict[str, Any]] = []
    for tbl in sorted(NM_ALLOWED_TABLES):
        if not insp.has_table(tbl):
            continue
        cols = [
            {"name": c["name"], "type": str(c["type"]), "nullable": bool(c.get("nullable", True))}
            for c in insp.get_columns(tbl)
        ]
        tables_info.append({"table": tbl, "columns": cols})
    return {"database": "rl_nonmotor", "tables": tables_info}


def validate_nm_sql(sql: str, *, max_limit: int = 200) -> str:
    """Validate SQL strictly against `nm_*` tables via the shared pure validator."""
    try:
        return validate_readonly_select_sql(
            sql,
            allowed_tables=NM_ALLOWED_TABLES,
            forbidden_tables=_FORBIDDEN_MOTOR_TABLES,
            max_limit=max_limit,
        )
    except ReadOnlySQLViolation as exc:
        raise NonMotorSQLGuardError(str(exc)) from exc


def execute_nonmotor_readonly_sql(
    db: Session,
    sql: str,
    *,
    output_mode: str = "inline",
    max_rows: int = 200,
    scratch_dir: Path | None = None,
    filename: str = "nm_query_result.json",
) -> dict[str, Any]:
    """Validate and execute a strictly read-only SELECT/WITH query against `rl_nonmotor`."""
    limit_cap = 50_000 if output_mode == "file" else min(max(1, int(max_rows)), 200)
    wrapped = validate_nm_sql(sql, max_limit=limit_cap)

    dialect = getattr(getattr(db.get_bind(), "dialect", None), "name", "postgresql")
    if dialect == "postgresql":
        db.execute(text("SET LOCAL TRANSACTION READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout = '8000'"))

    res = db.execute(text(wrapped))
    columns = list(res.keys())
    rows = [{col: json_safe_cell(row[idx]) for idx, col in enumerate(columns)} for row in res.fetchall()]

    if output_mode == "file" and scratch_dir is not None:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename or "nm_query_result.json")
        if not safe_name.endswith(".json"):
            safe_name = f"{safe_name}.json"
        dest = scratch_dir / safe_name
        dest.write_text(json.dumps({"columns": columns, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "output_mode": "file",
            "filename": safe_name,
            "row_count": len(rows),
            "columns": columns,
            "truncated": len(rows) >= limit_cap,
        }

    return {
        "output_mode": "inline",
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": len(rows) >= limit_cap,
    }
