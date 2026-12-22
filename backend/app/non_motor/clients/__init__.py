"""Commercial AMS Client Portfolio & Policy Programs service package (`rl_nonmotor`)."""

from __future__ import annotations

from app.non_motor.clients.client_portfolio_service import (
    auto_link_unassigned_sessions,
    create_client,
    find_or_create_client,
    find_or_create_program,
    get_client_portfolio,
    link_session_to_client,
    list_clients,
    merge_clients,
    normalize_brn,
    normalize_client_name,
    update_client,
)

__all__ = [
    "auto_link_unassigned_sessions",
    "create_client",
    "find_or_create_client",
    "find_or_create_program",
    "get_client_portfolio",
    "link_session_to_client",
    "list_clients",
    "merge_clients",
    "normalize_brn",
    "normalize_client_name",
    "update_client",
]
