"""Unit tests for team-shared comparison snapshot preferences and profiles."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.tables import AppSetting, AuditEvent, Base, User, UserPortalRole
from app.services.snapshot_preferences_service import (
    DEFAULT_BETTERMENT_NOTES,
    DEFAULT_BETTERMENT_NOTE_VERSIONS,
    SNAPSHOT_BETTERMENT_VERSIONS_SETTING_KEY,
    SNAPSHOT_DEFAULT_SETTING_KEY,
    create_betterment_note_version,
    create_snapshot_profile,
    delete_betterment_note_version,
    delete_snapshot_profile,
    get_global_snapshot_preferences,
    save_global_snapshot_preferences,
    update_betterment_note_version,
    update_snapshot_profile,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, UserPortalRole.__table__, AppSetting.__table__, AuditEvent.__table__],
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
    assert res["visibility"]["betterment_waiver_note"] is True
    assert res["betterment_notes"] == DEFAULT_BETTERMENT_NOTES
    assert set(res["betterment_note_versions"].keys()) == {"waived", "copay", "not_covered"}
    assert len(res["betterment_note_versions"]["copay"]) == len(DEFAULT_BETTERMENT_NOTE_VERSIONS["copay"])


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


def test_legacy_setting_without_betterment_notes_backfills_defaults(db_session: Session) -> None:
    db_session.add(
        AppSetting(
            key=SNAPSHOT_DEFAULT_SETTING_KEY,
            value={
                "template_id": "executive_v1",
                "visibility": {"towing": False},
                "hidden_addons": {},
            },
        )
    )
    db_session.commit()

    res = get_global_snapshot_preferences(db_session)
    assert res["is_customized"] is True
    assert res["visibility"]["towing"] is False
    assert res["visibility"]["betterment_waiver_note"] is True
    assert res["betterment_notes"] == DEFAULT_BETTERMENT_NOTES


def test_betterment_notes_persist_in_profiles_and_sync_default(db_session: Session) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")
    bob = _create_user(db_session, "Bob", "bob@risklocker.com")

    p = create_snapshot_profile(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "name": "Short Betterment Copy",
            "visibility": {"betterment_waiver_note": True},
            "betterment_notes": {
                "waived": "  Waived   for replacement parts. ",
                "copay": "Pay co-payment for new original parts.",
                "not_covered": "",
                "selected_version_ids": {"waived": None, "copay": "builtin_copay_pct", "not_covered": None},
            },
        },
    )["profile"]

    assert p["betterment_notes"]["waived"] == "Waived for replacement parts."
    assert p["betterment_notes"]["copay"] == "Pay co-payment for new original parts."
    assert p["betterment_notes"]["not_covered"] == ""

    save_global_snapshot_preferences(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "visibility": p["visibility"],
            "hidden_addons": {},
            "betterment_notes": p["betterment_notes"],
            "active_profile_id": p["id"],
        },
    )

    updated = update_snapshot_profile(
        db_session,
        bob,
        p["id"],
        {
            "visibility": {"betterment_waiver_note": False},
            "betterment_notes": {
                "waived": "All betterment waived.",
                "copay": "Pay co-payment for brand-new replacement parts.",
                "not_covered": "Full cost borne by owner.",
                "selected_version_ids": {"waived": None, "copay": "builtin_copay_pct", "not_covered": None},
            },
        },
    )
    assert updated["visibility"]["betterment_waiver_note"] is False
    assert updated["betterment_notes"]["copay"] == "Pay co-payment for brand-new replacement parts."
    assert updated["betterment_notes"]["not_covered"] == "Full cost borne by owner."


def test_betterment_note_versions_crud_and_dangling_cleanup(db_session: Session) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")

    created = create_betterment_note_version(
        db_session,
        alice,
        {
            "case_key": "copay",
            "label": "  Concise Co-Pay  ",
            "text": "  Customer pays co-payment on new parts. ",
        },
    )
    ver = created["version"]
    assert ver["label"] == "Concise Co-Pay"
    assert ver["text"] == "Customer pays co-payment on new parts."
    assert any(v["id"] == ver["id"] for v in created["betterment_note_versions"]["copay"])

    with pytest.raises(ValueError, match="already exists"):
        create_betterment_note_version(
            db_session,
            alice,
            {"case_key": "copay", "label": "concise co-pay", "text": "Dup"},
        )

    updated = update_betterment_note_version(
        db_session,
        alice,
        "copay",
        ver["id"],
        {"label": "Short Co-Pay", "text": "Pay co-payment on brand-new parts."},
    )
    assert updated["version"]["label"] == "Short Co-Pay"
    assert updated["version"]["text"] == "Pay co-payment on brand-new parts."

    # Link Team Default and a profile to this custom version, then delete it.
    profile = create_snapshot_profile(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "name": "With Custom Version",
            "betterment_notes": {
                "waived": DEFAULT_BETTERMENT_NOTES["waived"],
                "copay": "Pay co-payment on brand-new parts.",
                "not_covered": DEFAULT_BETTERMENT_NOTES["not_covered"],
                "selected_version_ids": {
                    "waived": "builtin_waived_v1",
                    "copay": ver["id"],
                    "not_covered": "builtin_not_covered_full",
                },
            },
        },
    )["profile"]
    save_global_snapshot_preferences(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "visibility": profile["visibility"],
            "hidden_addons": {},
            "betterment_notes": profile["betterment_notes"],
            "active_profile_id": profile["id"],
        },
    )

    after_del = delete_betterment_note_version(db_session, alice, "copay", ver["id"])
    assert not any(v["id"] == ver["id"] for v in after_del["betterment_note_versions"]["copay"])
    assert after_del["betterment_notes"]["selected_version_ids"]["copay"] is None
    assert after_del["betterment_notes"]["copay"] == "Pay co-payment on brand-new parts."
    assert after_del["profiles"][0]["betterment_notes"]["selected_version_ids"]["copay"] is None

    # Cannot delete the last remaining version for a case ("waived" starts with 1 built-in version).
    with pytest.raises(ValueError, match="last remaining"):
        delete_betterment_note_version(db_session, alice, "waived", "builtin_waived_v1")


def test_audit_events_always_have_valid_uuid_or_null_entity_id(db_session: Session) -> None:
    alice = _create_user(db_session, "Alice", "alice@risklocker.com")

    updated = update_betterment_note_version(
        db_session,
        alice,
        "waived",
        "builtin_waived_v1",
        {"text": "All betterment replacement charges waived."},
    )
    assert updated["version"]["id"] == "builtin_waived_v1"
    assert updated["version"]["text"] == "All betterment replacement charges waived."

    created = create_betterment_note_version(
        db_session,
        alice,
        {"case_key": "copay", "label": "Temp Co-Pay", "text": "Pay {rate} on new parts."},
    )
    temp_ver_id = created["version"]["id"]
    delete_betterment_note_version(db_session, alice, "copay", temp_ver_id)

    save_global_snapshot_preferences(
        db_session,
        alice,
        {
            "template_id": "executive_v1",
            "visibility": {"betterment_waiver_note": True},
            "hidden_addons": {},
        },
    )

    events = db_session.query(AuditEvent).all()
    assert len(events) == 4
    for ev in events:
        if ev.entity_id is not None:
            uuid.UUID(ev.entity_id)

    actions_by_ref = {ev.action: ev.details for ev in events}
    assert actions_by_ref["comparison.snapshot_betterment_version.update"]["version_id"] == "builtin_waived_v1"
    assert actions_by_ref["comparison.snapshot_betterment_version.delete"]["version_id"] == temp_ver_id
    assert actions_by_ref["comparison.snapshot_preferences.update"]["setting_key"] == SNAPSHOT_DEFAULT_SETTING_KEY


def test_builtin_copay_full_is_removed_from_defaults_and_legacy_rows(db_session: Session) -> None:
    assert all(v["id"] != "builtin_copay_full" for v in DEFAULT_BETTERMENT_NOTE_VERSIONS["copay"])

    db_session.add(
        AppSetting(
            key=SNAPSHOT_BETTERMENT_VERSIONS_SETTING_KEY,
            value={
                "copay": [
                    {
                        "id": "builtin_copay_pct",
                        "label": "Percentage Co-Pay",
                        "text": "Need to pay {rate} of the cost to replace brand-new original parts.",
                        "is_builtin": True,
                    },
                    {
                        "id": "builtin_copay_full",
                        "label": "Full Cost Wording",
                        "text": "Need to pay full cost to replace brand new original parts.",
                        "is_builtin": True,
                    },
                ]
            },
        )
    )
    db_session.add(
        AppSetting(
            key=SNAPSHOT_DEFAULT_SETTING_KEY,
            value={
                "template_id": "executive_v1",
                "visibility": {"betterment_waiver_note": True},
                "betterment_notes": {
                    "waived": DEFAULT_BETTERMENT_NOTES["waived"],
                    "copay": "Need to pay full cost to replace brand new original parts.",
                    "not_covered": DEFAULT_BETTERMENT_NOTES["not_covered"],
                    "selected_version_ids": {
                        "waived": "builtin_waived_v1",
                        "copay": "builtin_copay_full",
                        "not_covered": "builtin_not_covered_full",
                    },
                },
            },
        )
    )
    db_session.commit()

    res = get_global_snapshot_preferences(db_session)
    assert [v["id"] for v in res["betterment_note_versions"]["copay"]] == ["builtin_copay_pct"]
    assert res["betterment_notes"]["selected_version_ids"]["copay"] == "builtin_copay_pct"
    assert res["betterment_notes"]["copay"] == DEFAULT_BETTERMENT_NOTES["copay"]
