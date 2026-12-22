"""Non-Motor session, document, extraction, comparison, and ledger-workflow services."""

from __future__ import annotations

from app.non_motor.sessions.activity_service import list_non_motor_activity
from app.non_motor.sessions.comparison_orchestrator import start_session_ai_comparison
from app.non_motor.sessions.extraction_orchestrator import (
    cancel_all_running_activity,
    cancel_slot_extraction,
    recover_stale_nonmotor_jobs,
    start_all_slots_extraction,
    start_slot_extraction,
)
from app.non_motor.sessions.smart_slot_service import smart_upload_session_documents, swap_or_move_slot_document
from app.non_motor.ledger import (
    assign_session_pic,
    bulk_update_sessions,
    chain_next_renewal,
    list_nonmotor_pics,
    quick_upload_existing_policy,
    resolve_verification_warning,
    verify_session_stage,
)
from app.non_motor.sessions.serializers import serialize_session_detail, serialize_session_list_item
from app.non_motor.sessions.session_crud_service import (
    create_session,
    delete_session,
    get_active_session,
    get_session_detail,
    list_sessions,
    list_sessions_ledger,
    update_session,
    validate_slot,
)
from app.non_motor.sessions.slot_document_service import (
    NON_MOTOR_MAX_PDF_BYTES,
    fetch_slot_pdf_bytes,
    remove_slot_document,
    upload_slot_document,
)

__all__ = [
    "NON_MOTOR_MAX_PDF_BYTES",
    "assign_session_pic",
    "bulk_update_sessions",
    "cancel_all_running_activity",
    "cancel_slot_extraction",
    "chain_next_renewal",
    "create_session",
    "delete_session",
    "fetch_slot_pdf_bytes",
    "get_active_session",
    "get_session_detail",
    "list_non_motor_activity",
    "list_nonmotor_pics",
    "list_sessions",
    "list_sessions_ledger",
    "quick_upload_existing_policy",
    "recover_stale_nonmotor_jobs",
    "remove_slot_document",
    "smart_upload_session_documents",
    "swap_or_move_slot_document",
    "resolve_verification_warning",
    "serialize_session_detail",
    "serialize_session_list_item",
    "start_all_slots_extraction",
    "start_session_ai_comparison",
    "start_slot_extraction",
    "update_session",
    "upload_slot_document",
    "validate_slot",
    "verify_session_stage",
]
