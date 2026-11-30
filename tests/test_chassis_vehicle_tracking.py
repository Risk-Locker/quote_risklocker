"""Hermetic unit tests for vehicle tracking by chassis number and plate assignment."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.tables import (
    Base,
    InsuranceTenure,
    Session as QuotationSession,
    TrackedVehicle,
    VehicleOwnership,
    VehiclePlateHistory,
    new_id,
)
from app.services.vehicle_tracking_service import get_or_create_vehicle_tracking, resolve_or_create_vehicle_record


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def test_unplated_new_car_tracked_by_chassis(db_session: Session):
    # Brand new car with no plate yet (plate is N/A or empty)
    veh1, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="N/A",
        customer_name="Tan Ah Kow",
        validity_date="31-12-2026",
        brand="BYD",
        model="Seal Performance",
        chassis_no="LC0CE4BC9P0123456",
        engine_no="TZ200XSK",
    )
    assert veh1 is not None
    assert veh1.chassis_no == "LC0CE4BC9P0123456"
    assert veh1.engine_no == "TZ200XSK"
    assert veh1.vehicle_no == "LC0CE4BC9P0123456"
    db_session.commit()

    # Second quotation uploaded for same new car while still unplated
    veh2, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="",
        customer_name="Tan Ah Kow",
        validity_date="31-12-2026",
        chassis_no="LC0CE4BC9P0123456",
    )
    # Must resolve to the exact same TrackedVehicle!
    assert veh1 is not None
    assert veh2 is not None
    assert veh1.id == veh2.id


def test_plate_assigned_to_previously_unplated_car(db_session: Session):
    # Initial quote before registration
    veh1, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="UNKNOWN",
        customer_name="Tan Ah Kow",
        validity_date="31-12-2026",
        brand="Proton",
        model="S70",
        chassis_no="PL1S70XXXX12345",
    )
    db_session.commit()
    assert veh1 is not None
    assert veh1.vehicle_no == "PL1S70XXXX12345"

    # Registration plate is officially assigned later: WXY 8888
    veh2, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="WXY 8888",
        customer_name="Tan Ah Kow",
        validity_date="31-12-2026",
        chassis_no="PL1S70XXXX12345",
    )

    # Resolves to same vehicle and updates vehicle_no to the real plate!
    assert veh1 is not None
    assert veh2 is not None
    assert veh1.id == veh2.id
    assert veh2.vehicle_no == "WXY8888"
    assert veh2.chassis_no == "PL1S70XXXX12345"


def test_single_fingerprint_lookup_matches_by_chassis_engine_or_plate(db_session: Session):
    veh0, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="VAA 1234",
        customer_name="Syarikat Maju Sdn Bhd",
        validity_date="31-12-2026",
        brand="HINO",
        model="500 SERIES",
        chassis_no="JHDFG8J-123456",
        engine_no="J08E-998877",
    )
    db_session.commit()
    assert veh0 is not None
    assert veh0.vehicle_no == "VAA1234"
    assert veh0.chassis_no == "JHDFG8J123456"
    assert veh0.engine_no == "J08E998877"

    # Match by chassis ONLY (no plate, no engine, no customer)
    veh_c, alert_c = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="",
        customer_name=None,
        validity_date=None,
        chassis_no="JHDFG8J-123456",
    )
    assert veh_c is not None and veh_c.id == veh0.id
    assert alert_c is None
    assert veh_c.current_owner_name == "Syarikat Maju Sdn Bhd"

    # Match by engine ONLY (no plate, no chassis, no customer)
    veh_e, alert_e = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no=None,
        customer_name="Valued Client",
        validity_date=None,
        engine_no="J08E 998877",
    )
    assert veh_e is not None and veh_e.id == veh0.id
    assert alert_e is None
    assert veh_e.current_owner_name == "Syarikat Maju Sdn Bhd"

    # Match by plate ONLY (with slash/spaces)
    veh_p, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="VAA/1234",
        customer_name=None,
        validity_date=None,
    )
    assert veh_p is not None and veh_p.id == veh0.id


def test_duplicate_slash_and_compact_plate_rows_merge_safely_preserving_tenures(db_session: Session):
    now = datetime.now(timezone.utc)
    veh_slash = TrackedVehicle(
        id=new_id(),
        vehicle_no="T/WC811",
        chassis_no="SVBW-1955-08",
        car_brand="YORK",
    )
    veh_compact = TrackedVehicle(
        id=new_id(),
        vehicle_no="TWC811",
        chassis_no=None,
        car_model="SEMI TRAILER",
    )
    db_session.add_all([veh_slash, veh_compact])
    db_session.flush()

    ten1 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh_slash.id,
        vehicle_no="T/WC811",
        customer_name="LOGISTICS A SDN BHD",
        coverage_start_date=now,
        coverage_end_date=now,
        expiry_month="2026-11",
        status="draft",
    )
    ten2 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh_compact.id,
        vehicle_no="TWC811",
        customer_name="LOGISTICS A SDN BHD",
        coverage_start_date=now,
        coverage_end_date=now,
        expiry_month="2026-11",
        status="draft",
    )
    db_session.add_all([ten1, ten2])
    db_session.commit()

    merged, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="T/WC811",
        customer_name="LOGISTICS A SDN BHD",
        validity_date="31-12-2026",
        chassis_no="SVBW-1955-08",
        engine_no="ENG-554433",
    )
    db_session.commit()

    assert merged is not None
    assert merged.vehicle_no == "TWC811"
    assert merged.chassis_no == "SVBW195508"
    assert merged.engine_no == "ENG554433"
    assert merged.car_brand == "YORK"
    assert merged.car_model == "SEMI TRAILER"

    all_vehicles = list(db_session.scalars(select(TrackedVehicle)).all())
    assert len(all_vehicles) == 1

    # Both tenures must survive and point to the merged vehicle
    all_tenures = list(db_session.scalars(select(InsuranceTenure)).all())
    assert len(all_tenures) == 2
    assert {t.tracked_vehicle_id for t in all_tenures} == {merged.id}


def test_true_plate_interchange_detaches_old_chassis_without_merging(db_session: Session):
    veh_old = resolve_or_create_vehicle_record(
        db_session,
        vehicle_no="WAA1234",
        chassis_no="CHASSISOLD111111",
        engine_no="ENGOLD11",
    )
    db_session.commit()

    veh_new = resolve_or_create_vehicle_record(
        db_session,
        vehicle_no="WAA 1234",
        chassis_no="CHASSISNEW222222",
        engine_no="ENGNEW22",
    )
    db_session.commit()

    assert veh_new.id != veh_old.id
    db_session.refresh(veh_old)
    assert veh_new.vehicle_no == "WAA1234"
    assert veh_new.chassis_no == "CHASSISNEW222222"
    assert veh_old.vehicle_no == "CHASSISOLD111111"

    hist = list(
        db_session.scalars(
            select(VehiclePlateHistory).where(VehiclePlateHistory.tracked_vehicle_id == veh_old.id)
        ).all()
    )
    assert len(hist) == 1
    assert hist[0].plate_no == "WAA1234"
    assert hist[0].effective_to is not None


def test_zero_fingerprint_creates_clean_alphanumeric_provisional_vehicle(db_session: Session):
    veh, _ = get_or_create_vehicle_tracking(
        db=db_session,
        vehicle_no="",
        customer_name="New Prospect",
        validity_date="31-12-2026",
        chassis_no=None,
        engine_no=None,
    )
    db_session.commit()
    assert veh is not None
    assert veh.is_provisional is True
    assert veh.vehicle_no is not None
    assert veh.vehicle_no.startswith("UNPLATED")
    assert veh.vehicle_no.isalnum()
    assert "-" not in veh.vehicle_no
    assert "/" not in veh.vehicle_no
