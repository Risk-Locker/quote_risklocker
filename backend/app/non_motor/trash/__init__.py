"""Isolated Non-Motor trash service package."""

from __future__ import annotations

from app.non_motor.trash.trash_service import (
    delete_trash_forever,
    empty_nonmotor_trash,
    list_nonmotor_trash,
    restore_trashed_document,
    restore_trashed_session,
)

__all__ = [
    "delete_trash_forever",
    "empty_nonmotor_trash",
    "list_nonmotor_trash",
    "restore_trashed_document",
    "restore_trashed_session",
]
