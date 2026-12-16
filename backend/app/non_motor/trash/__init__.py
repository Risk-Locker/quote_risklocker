"""Isolated Non-Motor trash service package."""

from __future__ import annotations

from app.non_motor.trash.trash_bulk_service import (
    bulk_delete_trash_forever,
    bulk_restore_trash,
    empty_nonmotor_trash,
)
from app.non_motor.trash.trash_service import (
    delete_trash_forever,
    list_nonmotor_trash,
    restore_trashed_document,
    restore_trashed_session,
)

__all__ = [
    "bulk_delete_trash_forever",
    "bulk_restore_trash",
    "delete_trash_forever",
    "empty_nonmotor_trash",
    "list_nonmotor_trash",
    "restore_trashed_document",
    "restore_trashed_session",
]
