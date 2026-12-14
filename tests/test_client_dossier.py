"""Hermetic unit tests for connected client dossiers, monthly breakdown, and backfill preview."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.models.tables import Base, QuotationDraft, Session as SessionModel, TrackedVehicle, VehicleOwnership, new_id
from app.services.client_dossier_service import get_client_dossiers
from app.services.quotation_activity_service import (
    backfill_existing_sessions,
    get_insights_analytics,
    preview_backfill_sessions,
)


@pytest.fixture
def db_session():
    """Hermetic in-memory SQLite database session."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def test_backfill_preview_and_targeted_backfill(db_session: Session):
    user_id = new_id()

    # Session 1: Clean and ready (plate + customer)
    d1 = QuotationDraft(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        fields={
            "vehicle_no": {"value": "ABC 1234"},
            "customer_name": {"value": "Alice Wong"},
            "valid_until": {"value": "2026-10-10"},
            "total_amount": {"value": "RM 1,500.00"},
        },
    )
    db_session.add(d1)
    db_session.flush()

    s1 = SessionModel(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        draft_id=d1.id,
        detected_company="Allianz",
        quotation_status="hit",
    )
    db_session.add(s1)

    # Session 2: Ambiguous (missing plate)
    d2 = QuotationDraft(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        fields={
            "customer_name": {"value": "Bob Smith"},
            "total_amount": {"value": "RM 800.00"},
        },
    )
    db_session.add(d2)
    db_session.flush()

    s2 = SessionModel(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        draft_id=d2.id,
        detected_company="Etiqa",
        quotation_status="pending",
    )
    db_session.add(s2)
    db_session.commit()

    # Test preview
    prev = preview_backfill_sessions(db=db_session)
    assert prev["total_detected"] == 2
    assert prev["ready_count"] == 1
    assert prev["ambiguous_count"] == 1

    s1_item = next(it for it in prev["sessions"] if it["session_id"] == s1.id)
    assert s1_item["is_ready"] is True
    assert s1_item["normalized_plate"] == "ABC1234"
    assert s1_item["customer_name"] == "Alice Wong"

    s2_item = next(it for it in prev["sessions"] if it["session_id"] == s2.id)
    assert s2_item["is_ready"] is False
    assert any("plate" in issue.lower() for issue in s2_item["issues"])

    # Test targeted backfill with override for s2
    res = backfill_existing_sessions(
        db=db_session,
        session_ids=[s1.id, s2.id],
        manual_overrides={
            s2.id: {"vehicle_no": "DEF 5678", "customer_name": "Bob Smith"},
        },
    )
    db_session.commit()

    assert res["sessions_processed"] == 2
    assert res["vehicles_tracked"] == 2
    assert res["activities_created"] >= 2


def test_client_dossier_and_monthly_analytics(db_session: Session):
    user_id = new_id()

    # Create 2 sessions for same customer, different vehicles
    d1 = QuotationDraft(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        fields={
            "vehicle_no": {"value": "JMC 8218"},
            "customer_name": {"value": "Sadik Enterprise"},
            "car_model": {"value": "Honda City"},
            "total_amount": {"value": "RM 1,400.00"},
        },
    )
    d2 = QuotationDraft(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        fields={
            "vehicle_no": {"value": "WXY 9999"},
            "customer_name": {"value": "Sadik Enterprise"},
            "car_model": {"value": "Toyota Vios"},
            "total_amount": {"value": "RM 1,800.00"},
        },
    )
    db_session.add_all([d1, d2])
    db_session.flush()

    s1 = SessionModel(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        draft_id=d1.id,
        detected_company="AmAssurance",
        quotation_status="hit",
    )
    s2 = SessionModel(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        draft_id=d2.id,
        detected_company="Kurnia",
        quotation_status="miss",
        miss_reason="Price too high",
    )
    db_session.add_all([s1, s2])
    db_session.commit()

    # Backfill so tracked vehicles exist
    backfill_existing_sessions(db=db_session)
    db_session.commit()

    # Test client dossier
    dossiers = get_client_dossiers(db=db_session)
    assert dossiers["summary"]["total_unique_clients"] >= 1
    assert dossiers["summary"]["total_connected_vehicles"] >= 2
    assert dossiers["summary"]["total_quotations"] == 2

    # Find Sadik Enterprise
    sadik = next(c for c in dossiers["clients"] if c["customer_name"] == "Sadik Enterprise")
    assert len(sadik["connected_vehicles"]) == 2
    assert len(sadik["quotations"]) == 2
    assert sadik["stats"]["hits"] == 1
    assert sadik["stats"]["misses"] == 1
    assert sadik["stats"]["hit_rate_percent"] == 50.0
    assert sadik["stats"]["won_premium_total"] == 1400.0
    assert sadik["stats"]["lost_premium_total"] == 1800.0

    # Test monthly breakdown in analytics
    analytics = get_insights_analytics(db=db_session)
    assert "monthly_breakdown" in analytics
    assert len(analytics["monthly_breakdown"]) >= 1
    cur_month = analytics["monthly_breakdown"][0]
    assert cur_month["total_quotations"] == 2
    assert cur_month["hits_count"] == 1
    assert cur_month["misses_count"] == 1
    assert cur_month["hit_rate_percent"] == 50.0


def test_client_dossier_with_raw_string_fields(db_session: Session):
    """Regression test: verify get_client_dossiers does not crash when session draft fields contain raw strings."""
    user_id = new_id()
    # Legacy session where fields are flat strings instead of nested {"value": "..."} dicts
    legacy_draft = QuotationDraft(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        fields={
            "customer_name": "Legacy Logistics Sdn Bhd",
            "vehicle_no": "WXY 8888",
            "vehicle_type": "Lorry",
            "car_model": "Hino 300",
            "insurance_company": "AmAssurance",
            "total_amount": "RM 3,250.00",
            "quotation_no": "RL-LEGACY-001",
        },
    )
    db_session.add(legacy_draft)
    db_session.flush()

    legacy_session = SessionModel(
        id=new_id(),
        owner_id=user_id,
        uploaded_file_id=new_id(),
        draft_id=legacy_draft.id,
        detected_company="AmAssurance",
        quotation_status="hit",
    )
    db_session.add(legacy_session)
    db_session.commit()

    # Must succeed without AttributeError: 'str' object has no attribute 'get'
    res = get_client_dossiers(db=db_session)
    assert res["summary"]["total_quotations"] >= 1
    legacy_client = next(c for c in res["clients"] if "Legacy Logistics" in c["customer_name"])
    assert legacy_client["is_corporate"] is True
    assert legacy_client["stats"]["hits"] == 1
    assert legacy_client["stats"]["won_premium_total"] == 3250.0


def test_individual_channel_persists_and_server_side_subagent_filter(db_session: Session):
    """Individual channel assignment persists without CustomerAccount link and supports server-side subagent_filter."""
    from datetime import datetime, timezone
    from app.models.tables import CustomerAccount, InsuranceTenure, Subagent
    from app.services.insurance_tenure_service import resolve_or_create_tenure
    from app.services.subagent_service import assign_tenure_subagent

    user_id = new_id()
    sub = Subagent(id=new_id(), name="Channel Partner Alpha")
    corp_cust = CustomerAccount(
        id=new_id(),
        entity_type="corporate",
        id_type="brn_new",
        id_number="202101009999",
        canonical_name="ALPHA FLEET SDN BHD",
        subagent_mode="corporate",
    )
    ind_cust = CustomerAccount(
        id=new_id(),
        entity_type="individual",
        id_type="nric",
        id_number="900101105555",
        canonical_name="TAN AH KOW",
        subagent_mode="unassigned",
    )
    db_session.add_all([sub, corp_cust, ind_cust])
    db_session.flush()

    # Client 1: Unlinked Individual (no customer_id on tenure/session)
    t_unlinked = resolve_or_create_tenure(
        db_session,
        vehicle_no="VIND101",
        customer_name="Unlinked Individual Client",
        start_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 31, tzinfo=timezone.utc),
    )
    # Client 2: Linked Individual
    t_linked_ind = resolve_or_create_tenure(
        db_session,
        vehicle_no="VIND202",
        customer_name="TAN AH KOW",
        start_date=datetime(2026, 3, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 2, 28, tzinfo=timezone.utc),
    )
    t_linked_ind.customer_id = ind_cust.id
    # Client 3: Corporate under subagent
    t_corp = resolve_or_create_tenure(
        db_session,
        vehicle_no="VCOR303",
        customer_name="ALPHA FLEET SDN BHD",
        start_date=datetime(2026, 4, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 3, 31, tzinfo=timezone.utc),
    )
    t_corp.customer_id = corp_cust.id

    def _add_sess(tid: str, plate: str, cust_name: str, cid: str | None, tvid: str | None):
        f_id = new_id()
        dr = QuotationDraft(
            id=new_id(),
            owner_id=user_id,
            uploaded_file_id=f_id,
            fields={"customer_name": {"value": cust_name}, "vehicle_no": {"value": plate}},
        )
        db_session.add(dr)
        db_session.flush()
        db_session.add(
            SessionModel(
                id=new_id(),
                owner_id=user_id,
                uploaded_file_id=f_id,
                draft_id=dr.id,
                tenure_id=tid,
                customer_id=cid,
                tracked_vehicle_id=tvid,
                detected_company="Etiqa",
                quotation_status="pending",
            )
        )

    _add_sess(t_unlinked.id, "VIND101", "Unlinked Individual Client", None, t_unlinked.tracked_vehicle_id)
    _add_sess(t_linked_ind.id, "VIND202", "TAN AH KOW", ind_cust.id, t_linked_ind.tracked_vehicle_id)
    _add_sess(t_corp.id, "VCOR303", "ALPHA FLEET SDN BHD", corp_cust.id, t_corp.tracked_vehicle_id)
    db_session.commit()

    # Assign unlinked individual -> "individual"
    assign_tenure_subagent(db_session, t_unlinked.id, mode="individual", scope="vehicle")
    # Assign linked individual -> subagent, then reset second check later
    assign_tenure_subagent(db_session, t_linked_ind.id, mode="individual", scope="vehicle")

    res_ind = get_client_dossiers(db=db_session, subagent_filter="individual")
    names_ind = {c["customer_name"] for c in res_ind["clients"]}
    assert "Unlinked Individual Client" in names_ind
    assert "TAN AH KOW" in names_ind
    assert "ALPHA FLEET SDN BHD" not in names_ind

    # Reset linked individual back to unassigned -> CustomerAccount syncs too
    assign_tenure_subagent(db_session, t_linked_ind.id, mode="unassigned", scope="vehicle")
    res_unassigned = get_client_dossiers(db=db_session, client_type="individual", subagent_filter="unassigned")
    assert [c["customer_name"] for c in res_unassigned["clients"]] == ["TAN AH KOW"]
    assert res_unassigned["summary"]["total_unassigned_individual_clients"] == 1

    # Assign t_unlinked to subagent and verify server-side filter by subagent UUID
    assign_tenure_subagent(db_session, t_unlinked.id, mode="subagent", subagent_id=sub.id, scope="vehicle")
    res_sub = get_client_dossiers(db=db_session, subagent_filter=sub.id)
    assert len(res_sub["clients"]) == 1
    assert res_sub["clients"][0]["subagent_id"] == sub.id
    assert res_sub["clients"][0]["subagent_name"] == "Channel Partner Alpha"


def test_multi_tenure_individual_reset_does_not_fallback_to_old_year(db_session: Session):
    """Resetting the latest tenure to unassigned must not fall back to an older year's channel."""
    from datetime import datetime, timezone

    from app.services.insurance_tenure_service import resolve_or_create_tenure
    from app.services.subagent_service import assign_tenure_subagent

    user_id = new_id()
    t_old = resolve_or_create_tenure(
        db_session,
        vehicle_no="VMULTI88",
        customer_name="MULTI YEAR PERSON",
        start_date=datetime(2025, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 1, 31, tzinfo=timezone.utc),
    )
    t_new = resolve_or_create_tenure(
        db_session,
        vehicle_no="VMULTI88",
        customer_name="MULTI YEAR PERSON",
        start_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 31, tzinfo=timezone.utc),
    )

    for tid in (t_old.id, t_new.id):
        f_id = new_id()
        dr = QuotationDraft(
            id=new_id(),
            owner_id=user_id,
            uploaded_file_id=f_id,
            fields={"customer_name": {"value": "MULTI YEAR PERSON"}, "vehicle_no": {"value": "VMULTI88"}},
        )
        db_session.add(dr)
        db_session.flush()
        db_session.add(
            SessionModel(
                id=new_id(),
                owner_id=user_id,
                uploaded_file_id=f_id,
                draft_id=dr.id,
                tenure_id=tid,
                tracked_vehicle_id=t_new.tracked_vehicle_id,
                detected_company="Etiqa",
                quotation_status="pending",
            )
        )
    db_session.commit()

    assign_tenure_subagent(db_session, t_old.id, mode="individual", scope="tenure")
    assign_tenure_subagent(db_session, t_new.id, mode="unassigned", scope="vehicle")

    res = get_client_dossiers(db=db_session, client_type="individual", subagent_filter="unassigned")
    assert [c["customer_name"] for c in res["clients"]] == ["MULTI YEAR PERSON"]
    assert res["clients"][0]["subagent_mode"] == "unassigned"
    assert res["summary"]["total_unassigned_individual_clients"] == 1


