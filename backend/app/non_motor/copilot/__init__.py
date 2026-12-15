"""Modular Non-Motor Copilot package (`rl_nonmotor`)."""

from __future__ import annotations

from app.non_motor.copilot.artifact_service import (
    NM_ARTIFACT_ROOT,
    create_direct_document_artifact,
    render_markdown_document_html,
    resolve_nm_artifact_path,
    run_nm_sandbox_python,
    serialize_nm_artifact,
)
from app.non_motor.copilot.react_agent import cancel_nm_stream, stream_nonmotor_copilot_turn
from app.non_motor.copilot.sql_executor import (
    NM_ALLOWED_TABLES,
    NonMotorSQLGuardError,
    execute_nonmotor_readonly_sql,
    inspect_non_motor_schema,
    validate_nm_sql,
)
from app.non_motor.copilot.threads_service import (
    create_nm_memory,
    create_nm_skill,
    create_nm_thread,
    delete_nm_memory,
    delete_nm_skill,
    delete_nm_thread,
    get_nm_copilot_status,
    get_nm_thread_detail,
    list_nm_memories,
    list_nm_skills,
    list_nm_threads,
)

__all__ = [
    "NM_ALLOWED_TABLES",
    "NM_ARTIFACT_ROOT",
    "NonMotorSQLGuardError",
    "cancel_nm_stream",
    "create_direct_document_artifact",
    "create_nm_memory",
    "create_nm_skill",
    "create_nm_thread",
    "delete_nm_memory",
    "delete_nm_skill",
    "delete_nm_thread",
    "execute_nonmotor_readonly_sql",
    "get_nm_copilot_status",
    "get_nm_thread_detail",
    "inspect_non_motor_schema",
    "list_nm_memories",
    "list_nm_skills",
    "list_nm_threads",
    "render_markdown_document_html",
    "resolve_nm_artifact_path",
    "run_nm_sandbox_python",
    "serialize_nm_artifact",
    "stream_nonmotor_copilot_turn",
    "validate_nm_sql",
]
