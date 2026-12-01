"""Unit tests for team-shared comparison snapshot preferences and profiles."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.tables import AppSetting, AuditEvent, Base, User
from app.services.snapshot_preferences_service import (
    create_snapshot_profile,
    delete_snapshot_profile,
    get_global_snapshot_preferences,
    save_global_snapshot_preferences,
    update_snapshot_profile,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, AppSetting.__table__, AuditEvent.__table__],
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _create_user(db: Session, name: str, email: str) -> User:
    user = User(
        id=str(uuid.uuid4()),
        name=name,
        email=email,
        password_hash="x",
        role="staff",
        status="active",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_factory_default_returns_empty_profiles_and_no_active_profile(db_session: Session) -> None:
    res = get_global_snapshot_preferences(db_session)
    assert res["template_id"] == "executive_v1"
    assert res["profiles"] == []
    assert res["active_profile_id"] is None
    assert res["is_customized"] is False


def test_create_snapshot_profile_shared_and_validates_duplicates(db_session: Session) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")

    created = create_snapshot_profile(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "name": "  No LLP / LLOP  ",
            "visibility": {"llp": False, "llop": False, "windscreen": False},
            "hidden_addons": {"key_care": True, "unused_false": False},
        },
    )

    profile = created["profile"]
    assert profile["name"] == "No LLP / LLOP"
    assert profile["template_id"] == "executive_v1"
    assert profile["visibility"]["llp"] is False
    assert profile["visibility"]["llop"] is False
    assert profile["visibility"]["windscreen"] is False
    assert profile["visibility"]["towing"] is True
    assert profile["hidden_addons"] == {"key_care": True}
    assert profile["created_by_name"] == "Alice"
    assert len(created["profiles"]) == 1

    # Another team member sees the created profile immediately.
    fetched = get_global_snapshot_preferences(db_session)
    assert [p["id"] for p in fetched["profiles"]] == [profile["id"]]

    with pytest.raises(ValueError, match="already exists"):
        create_snapshot_profile(
            db_session,
            alice,
            {"template_id": "executive_v1", "name": "no llp / llop"},
        )

    with pytest.raises(ValueError, match="empty"):
        create_snapshot_profile(
            db_session,
            alice,
            {"template_id": "executive_v1", "name": "   "},
        )


def test_update_snapshot_profile_and_sync_team_default(db_session: Session) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")
    bob = _create_user(db_session, "Bob", "bob@risklocker.com")

    p1 = create_snapshot_profile(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "name": "Minimal",
            "visibility": {"llp": False},
        },
    )["profile"]
    create_snapshot_profile(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "name": "Full",
        },
    )

    # Link Team Default to p1.
    saved = save_global_snapshot_preferences(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "visibility": p1["visibility"],
            "hidden_addons": p1["hidden_addons"],
            "active_profile_id": p1["id"],
        },
    )
    assert saved["active_profile_id"] == p1["id"]

    # Bob updates p1's name and toggles -> Team Default stays synced.
    updated = update_snapshot_profile(
        db_session,
        bob,
        p1["id"],
        {
            "name": "Minimal Plus",
            "visibility": {"llp": False, "ncd": False},
            "hidden_addons": {"ehailing": True},
        },
    )
    assert updated["profile"]["name"] == "Minimal Plus"
    assert updated["profile"]["updated_by_name"] == "Bob"
    assert updated["visibility"]["ncd"] is False
    assert updated["hidden_addons"] == {"ehailing": True}
    assert updated["active_profile_id"] == p1["id"]

    with pytest.raises(ValueError, match="already exists"):
        update_snapshot_profile(db_session, bob, p1["id"], {"name": "full"})

    with pytest.raises(KeyError, match="not found"):
        update_snapshot_profile(db_session, bob, "missing-id", {"name": "X"})


def test_invalid_active_profile_id_normalizes_to_none(db_session: Session) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")
    res = save_global_snapshot_preferences(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "visibility": {"towing": False},
            "hidden_addons": {},
            "active_profile_id": "non-existent-id",
        },
    )
    assert res["active_profile_id"] is None
    assert res["visibility"]["towing"] is False


def test_delete_snapshot_profile_unlinks_default_preserving_visibility(
    db_session: Session,
) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")
    profile = create_snapshot_profile(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "name": "Perils Hidden",
            "visibility": {"flood_perils": False},
        },
    )["profile"]

    save_global_snapshot_preferences(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "visibility": profile["visibility"],
            "hidden_addons": {},
            "active_profile_id": profile["id"],
        },
    )

    after_delete = delete_snapshot_profile(db_session, alice, profile["id"])
    assert after_delete["profiles"] == []
    assert after_delete["active_profile_id"] is None
    assert after_delete["visibility"]["flood_perils"] is False

    with pytest.raises(KeyError, match="not found"):
        delete_snapshot_profile(db_session, alice, profile["id"])
