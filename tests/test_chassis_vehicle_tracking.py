"""Hermetic unit tests for vehicle tracking by chassis number and plate assignment."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import routes
from app.api.deps import current_user, get_db, settings_dep
from app.models.enums import AccountStatus, RecordStatus, Role
from app.models.tables import (
    Base,
    Batch,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as QuotationSession,
    TrackedVehicle,
    UploadedFile,
    User,
    VehicleOwnership,
    VehiclePlateHistory,
    new_id,
)
from app.services.vehicle_tracking_service import (
    get_or_create_vehicle_tracking,
    is_valid_malaysian_plate,
    resolve_or_create_vehicle_record,
)


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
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
    assert veh1.vehicle_no is None
    assert veh1.is_provisional is True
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
    assert veh1.vehicle_no is None
    assert veh1.is_provisional is True
    assert veh1.chassis_no == "PL1S70XXXX12345"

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
    assert veh_old.vehicle_no is None
    assert veh_old.is_provisional is True
    assert veh_old.chassis_no == "CHASSISOLD111111"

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
    assert veh.vehicle_no is None


def _make_api_client(db_session: Session, user: User) -> TestClient:
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[current_user] = lambda: user
    app.dependency_overrides[settings_dep] = lambda: SimpleNamespace()
    return TestClient(app)


def _create_test_user(db_session: Session, email: str = "staff@risklocker.test") -> User:
    u = User(
        id=new_id(),
        email=email,
        name="Test Staff",
        password_hash="not-used-in-unit-test",
        role=Role.ADMIN.value,
        status=AccountStatus.ACTIVE.value,
    )
    db_session.add(u)
    db_session.flush()
    return u


def _create_quote_session(
    db_session: Session,
    *,
    owner_id: str,
    batch_id: str,
    tenure: InsuranceTenure,
    tv: TrackedVehicle,
    plate: str,
    chassis: str | None,
    doc_type: str = "covernote",
) -> tuple[QuotationSession, QuotationDraft]:
    comp = InsuranceCompany(
        id=new_id(),
        name="AmAssurance",
        slug=f"amgen-{new_id()[:6]}",
        detection_phrases=["AmAssurance"],
    )
    db_session.add(comp)
    db_session.flush()

    uf = UploadedFile(
        id=new_id(),
        batch_id=batch_id,
        owner_id=owner_id,
        original_filename=f"doc_{doc_type}.pdf",
        content_type="application/pdf",
        storage_path=f"test/{new_id()}.pdf",
        storage_provider="local_ephemeral",
        size_bytes=512,
        status=RecordStatus.READY.value,
        insurance_company_id=comp.id,
    )
    db_session.add(uf)
    db_session.flush()

    draft = QuotationDraft(
        id=new_id(),
        revision=1,
        uploaded_file_id=uf.id,
        owner_id=owner_id,
        company_id=comp.id,
        fields={
            "vehicle_no": {"value": plate, "status": "ready"},
            "registration_no": {"value": plate, "status": "ready"},
            "chassis_no": {"value": chassis or "", "status": "ready"},
            "customer_name": {"value": tenure.customer_name, "status": "ready"},
            "premium": {"value": "2500.00", "status": "ready"},
            "total_amount": {"value": "2590.00", "status": "ready"},
        },
        display_options={"document_type": doc_type},
        status=RecordStatus.READY.value,
    )
    db_session.add(draft)
    db_session.flush()

    sess = QuotationSession(
        id=new_id(),
        owner_id=owner_id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        tracked_vehicle_id=tv.id,
        document_type=doc_type,
        status=RecordStatus.READY.value,
        detected_company="AmAssurance",
        coverage_start_date=tenure.coverage_start_date,
        coverage_end_date=tenure.coverage_end_date,
    )
    db_session.add(sess)
    db_session.flush()
    return sess, draft


def test_special_malaysian_plates_validated_and_extracted():
    valid_plates = [
        "MALAYSIA2026",
        "MALAYSIA 2026",
        "PUTRAJAYA2026",
        "PATRIOT1234",
        "G1M1234",
        "1M4U999",
        "F1",
        "V1",
        "VAA1234",
        "QAA1234A",
    ]
    for p in valid_plates:
        assert is_valid_malaysian_plate(p) is True, f"Expected valid Malaysian plate: {p}"

    invalid_plates = [
        "APRIL2026",
        "PREMIUM2026",
        "UNPLATED",
        "PLB21308062040015",
        "RM1234",
    ]
    for p in invalid_plates:
        assert is_valid_malaysian_plate(p) is False, f"Expected invalid plate: {p}"


def test_amend_plate_by_chassis_correction_mode_malaysia2026(db_session: Session):
    user = _create_test_user(db_session)
    batch = Batch(id=new_id(), owner_id=user.id, name="Test Batch 1", status=RecordStatus.READY.value)
    db_session.add(batch)
    db_session.flush()

    chassis = "PLB21308062040015"
    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no=chassis,
        is_provisional=False,
        chassis_no=chassis,
        engine_no="26492080335057",
        car_brand="Mercedes-Benz",
        car_model="Mercedes-Benz E 200 Avantgarde",
        manufacture_year=2023,
    )
    db_session.add(tv)
    db_session.flush()

    t2026 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="CT9",
        customer_name="CHIN YING TRADING SDN BHD",
        stage="Close - Win",
        status="hit",
        coverage_start_date=datetime(2026, 1, 30, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 29, tzinfo=timezone.utc),
        expiry_month="2027-01",
    )
    t2027 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no=chassis,
        customer_name="CHIN YING TRADING SDN BHD",
        stage="Quotations",
        status="draft",
        coverage_start_date=datetime(2027, 1, 30, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 1, 29, tzinfo=timezone.utc),
        expiry_month="2028-01",
    )
    db_session.add_all([t2026, t2027])
    db_session.flush()

    s2026, d2026 = _create_quote_session(
        db_session, owner_id=user.id, batch_id=batch.id, tenure=t2026, tv=tv, plate="CT9", chassis=chassis, doc_type="covernote"
    )
    t2026.covernote_session_id = s2026.id
    s2027, d2027 = _create_quote_session(
        db_session, owner_id=user.id, batch_id=batch.id, tenure=t2027, tv=tv, plate=chassis, chassis=chassis, doc_type="quotation"
    )
    db_session.commit()

    client = _make_api_client(db_session, user)
    resp = client.post(
        "/api/tenures/vehicles/amend-plate",
        json={
            "chassis_no": chassis,
            "new_plate": "MALAYSIA 2026",
            "mode": "correction",
            "notes": "Confirm commemorative plate MALAYSIA2026",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["new_plate"] == "MALAYSIA2026"
    assert body["updated_tenures_count"] == 2
    assert body["updated_sessions_count"] == 2

    db_session.expire_all()
    tv_after = db_session.get(TrackedVehicle, tv.id)
    assert tv_after is not None
    assert tv_after.vehicle_no == "MALAYSIA2026"
    assert tv_after.is_provisional is False

    assert db_session.get(InsuranceTenure, t2026.id).vehicle_no == "MALAYSIA2026"
    assert db_session.get(InsuranceTenure, t2027.id).vehicle_no == "MALAYSIA2026"
    assert db_session.get(QuotationDraft, d2026.id).fields["vehicle_no"]["value"] == "MALAYSIA2026"
    assert db_session.get(QuotationDraft, d2027.id).fields["vehicle_no"]["value"] == "MALAYSIA2026"

    hist_rows = list(
        db_session.scalars(
            select(VehiclePlateHistory).where(VehiclePlateHistory.tracked_vehicle_id == tv.id)
        ).all()
    )
    assert any(h.plate_no == "MALAYSIA2026" and h.effective_to is None for h in hist_rows)

    comp_resp = client.get(f"/api/comparison/{t2027.id}")
    assert comp_resp.status_code == 200, comp_resp.text
    comp_tenure = comp_resp.json()["tenure"]
    assert comp_tenure["vehicle_no"] == "MALAYSIA2026"
    assert comp_tenure["is_plate_undetected"] is False


def test_amend_plate_by_chassis_interchange_preserves_closed_history_and_detaches_other_chassis(db_session: Session):
    user = _create_test_user(db_session)
    batch = Batch(id=new_id(), owner_id=user.id, name="Test Batch 1", status=RecordStatus.READY.value)
    db_session.add(batch)
    db_session.flush()

    other_chassis = "OTHERCHASSIS998877"
    other_tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="MALAYSIA2026",
        is_provisional=False,
        chassis_no=other_chassis,
        car_brand="BMW",
    )
    target_chassis = "TARGETCHASSIS112233"
    target_tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="WAA8888",
        is_provisional=False,
        chassis_no=target_chassis,
        car_brand="Mercedes-Benz",
    )
    db_session.add_all([other_tv, target_tv])
    db_session.flush()

    closed_2025 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=target_tv.id,
        vehicle_no="WAA8888",
        customer_name="ACME CORP",
        stage="Close - Win",
        status="hit",
        coverage_start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
        expiry_month="2025-12",
    )
    open_2026 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=target_tv.id,
        vehicle_no="WAA8888",
        customer_name="ACME CORP",
        stage="Quotations",
        status="draft",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        expiry_month="2026-12",
    )
    db_session.add_all([closed_2025, open_2026])
    db_session.flush()
    s2025, _ = _create_quote_session(
        db_session, owner_id=user.id, batch_id=batch.id, tenure=closed_2025, tv=target_tv, plate="WAA8888", chassis=target_chassis
    )
    closed_2025.covernote_session_id = s2025.id
    db_session.commit()

    client = _make_api_client(db_session, user)
    resp = client.post(
        "/api/tenures/vehicles/amend-plate",
        json={
            "chassis_no": target_chassis,
            "tenure_id": open_2026.id,
            "new_plate": "MALAYSIA2026",
            "mode": "interchange",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["preserved_historical_tenures_count"] == 1
    assert len(body["detached_vehicles"]) == 1
    assert body["detached_vehicles"][0]["chassis_no"] == other_chassis

    db_session.expire_all()
    assert db_session.get(TrackedVehicle, target_tv.id).vehicle_no == "MALAYSIA2026"
    detached_other = db_session.get(TrackedVehicle, other_tv.id)
    assert detached_other.vehicle_no is None
    assert detached_other.is_provisional is True
    assert detached_other.chassis_no == other_chassis
    assert db_session.get(InsuranceTenure, closed_2025.id).vehicle_no == "WAA8888"
    assert db_session.get(InsuranceTenure, open_2026.id).vehicle_no == "MALAYSIA2026"


def test_amend_plate_rejects_chassis_mismatch_and_invalid_plate(db_session: Session):
    user = _create_test_user(db_session)
    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="PLB21308062040015",
        is_provisional=False,
        chassis_no="PLB21308062040015",
    )
    db_session.add(tv)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="PLB21308062040015",
        customer_name="CLIENT A",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        expiry_month="2026-12",
    )
    db_session.add(tenure)
    db_session.commit()

    client = _make_api_client(db_session, user)

    r_mismatch = client.post(
        "/api/tenures/vehicles/amend-plate",
        json={
            "chassis_no": "WRONGCHASSIS99999",
            "tenure_id": tenure.id,
            "new_plate": "MALAYSIA2026",
            "mode": "correction",
        },
    )
    assert r_mismatch.status_code == 422

    r_same_as_chassis = client.post(
        "/api/tenures/vehicles/amend-plate",
        json={
            "chassis_no": "PLB21308062040015",
            "new_plate": "PLB21308062040015",
            "mode": "correction",
        },
    )
    assert r_same_as_chassis.status_code == 422


def test_ledger_fields_and_fixed_costs_preserve_malaysia2026(db_session: Session):
    user = _create_test_user(db_session)
    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="PLB21308062040015",
        is_provisional=False,
        chassis_no="PLB21308062040015",
    )
    db_session.add(tv)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="PLB21308062040015",
        customer_name="CHIN YING TRADING SDN BHD",
        coverage_start_date=datetime(2026, 1, 30, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 29, tzinfo=timezone.utc),
        expiry_month="2027-01",
    )
    db_session.add(tenure)
    db_session.commit()

    client = _make_api_client(db_session, user)

    r_patch = client.patch(
        f"/api/tenures/{tenure.id}/ledger-fields",
        json={"vehicle_no": "MALAYSIA2026", "chassis_no": "PLB21308062040015"},
    )
    assert r_patch.status_code == 200, r_patch.text
    db_session.expire_all()
    assert db_session.get(TrackedVehicle, tv.id).vehicle_no == "MALAYSIA2026"
    assert db_session.get(InsuranceTenure, tenure.id).vehicle_no == "MALAYSIA2026"

    r_fc = client.post(
        f"/api/comparison/{tenure.id}/fixed-costs",
        json={
            "vehicle_no": "MALAYSIA 2026",
            "chassis_no": "PLB21308062040015",
            "road_tax": 90.0,
            "runner_fee": 20.0,
        },
    )
    assert r_fc.status_code == 200, r_fc.text
    db_session.expire_all()
    assert db_session.get(TrackedVehicle, tv.id).vehicle_no == "MALAYSIA2026"
    assert db_session.get(InsuranceTenure, tenure.id).vehicle_no == "MALAYSIA2026"


def test_historical_plate_history_protection_and_collision_detach(db_session: Session):
    import hashlib
    from app.services.workspace_value_verifier import verify_tenure_ledger_values

    user = _create_test_user(db_session)
    client = _make_api_client(db_session, user)

    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="MALAYSIA2026",
        is_provisional=False,
        chassis_no="WMW1234567890001",
    )
    tv_other = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAA9999",
        is_provisional=False,
        chassis_no="ZZZ9876543210001",
    )
    db_session.add_all([tv, tv_other])
    db_session.flush()

    hist_old = VehiclePlateHistory(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        chassis_no=tv.chassis_no,
        plate_no="CT9",
        effective_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        effective_to=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    hist_curr = VehiclePlateHistory(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        chassis_no=tv.chassis_no,
        plate_no="MALAYSIA2026",
        effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
        effective_to=None,
    )
    db_session.add_all([hist_old, hist_curr])

    t_hist = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="CT9",
        customer_name="CHIN YING TRADING SDN BHD",
        coverage_start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
        expiry_month="2025-12",
        status="Close - Win",
    )
    t_other = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv_other.id,
        vehicle_no="VAA9999",
        customer_name="OTHER OWNER",
        coverage_start_date=datetime(2026, 3, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 2, 28, tzinfo=timezone.utc),
        expiry_month="2027-02",
        status="sourced",
    )
    batch = Batch(id=new_id(), owner_id=user.id, name="B-hist", status=RecordStatus.READY.value)
    db_session.add_all([t_hist, t_other, batch])
    db_session.flush()

    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=user.id,
        original_filename="other.pdf",
        content_type="application/pdf",
        storage_path="s/other.pdf",
        storage_status="available",
        storage_sha256=hashlib.sha256(b"other").hexdigest(),
        security_scan={"result": "clean"},
        size_bytes=100,
        status=RecordStatus.READY.value,
    )
    db_session.add(uf)
    db_session.flush()
    draft_other = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=user.id,
        revision=1,
        fields={"vehicle_no": {"value": "VAA9999", "status": "ready"}},
        scalar_decisions={},
        warnings=[],
        display_options={},
        status=RecordStatus.READY.value,
    )
    db_session.add(draft_other)
    db_session.flush()
    sess_other = QuotationSession(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=uf.id,
        draft_id=draft_other.id,
        tenure_id=t_other.id,
        tracked_vehicle_id=tv_other.id,
        document_type="quotation",
        status=RecordStatus.READY.value,
    )
    db_session.add(sess_other)
    db_session.commit()

    # 1. Historical plate in VehiclePlateHistory suppresses false plate_mismatch warning
    ver = verify_tenure_ledger_values(db_session, tenure=t_hist, persist_findings=False)
    assert [f for f in ver["issues"] if f["conflict_type"] == "plate_mismatch"] == []

    # 2. Reading historical Close - Win comparison does not overwrite TrackedVehicle.vehicle_no backwards to CT9
    r_comp = client.get(f"/api/comparison/{t_hist.id}")
    assert r_comp.status_code == 200
    db_session.expire_all()
    assert db_session.get(TrackedVehicle, tv.id).vehicle_no == "MALAYSIA2026"

    # 3. Interchange to colliding plate VAA9999 detaches tv_other's open tenure & session draft to N/A
    r_amend = client.post(
        "/api/tenures/vehicles/amend-plate",
        json={
            "chassis_no": "WMW1234567890001",
            "new_plate": "VAA9999",
            "mode": "interchange",
        },
    )
    assert r_amend.status_code == 200, r_amend.text
    db_session.expire_all()
    assert db_session.get(TrackedVehicle, tv.id).vehicle_no == "VAA9999"
    assert db_session.get(InsuranceTenure, t_other.id).vehicle_no == "N/A"
    assert db_session.get(QuotationDraft, draft_other.id).fields["vehicle_no"]["value"] == "N/A"


def test_special_plate_validation_legacy_unlinked_and_unplate_via_fixed_costs(db_session: Session):
    from app.extraction.validators import validate_vehicle_number

    ok, err = validate_vehicle_number("MALAYSIA 2026")
    assert ok is True
    assert err is None

    user = _create_test_user(db_session)
    client = _make_api_client(db_session, user)

    tv_no_chassis = TrackedVehicle(
        id=new_id(),
        vehicle_no="WAA1122",
        is_provisional=False,
        chassis_no=None,
    )
    db_session.add(tv_no_chassis)
    db_session.flush()

    legacy_t = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv_no_chassis.id,
        vehicle_no="WAA1122",
        customer_name="LEGACY TESTER",
        coverage_start_date=datetime(2026, 4, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 3, 31, tzinfo=timezone.utc),
        expiry_month="2027-03",
        status="sourced",
    )
    db_session.add(legacy_t)
    db_session.commit()

    # Invalid plate rejected with 422
    r_bad = client.post(
        f"/api/comparison/{legacy_t.id}/fixed-costs",
        json={"vehicle_no": "!!!", "road_tax": 90.0, "runner_fee": 20.0},
    )
    assert r_bad.status_code == 422

    # Valid plate succeeds even when TrackedVehicle.chassis_no is initially None
    r_ok = client.post(
        f"/api/comparison/{legacy_t.id}/fixed-costs",
        json={
            "vehicle_no": "VBB3344",
            "chassis_no": "LEG1234567890123",
            "plate_change_mode": "interchange",
            "road_tax": 90.0,
            "runner_fee": 20.0,
        },
    )
    assert r_ok.status_code == 200, r_ok.text
    db_session.expire_all()
    t_after = db_session.get(InsuranceTenure, legacy_t.id)
    assert t_after.vehicle_no == "VBB3344"
    assert db_session.get(TrackedVehicle, t_after.tracked_vehicle_id).chassis_no == "LEG1234567890123"

    # Unplating to N/A closes open plate history rows
    r_unplate = client.post(
        f"/api/comparison/{legacy_t.id}/fixed-costs",
        json={"vehicle_no": "N/A", "road_tax": 90.0, "runner_fee": 20.0},
    )
    assert r_unplate.status_code == 200, r_unplate.text
    db_session.expire_all()
    assert db_session.get(InsuranceTenure, legacy_t.id).vehicle_no == "N/A"
    open_hist = db_session.scalars(
        select(VehiclePlateHistory).where(
            VehiclePlateHistory.tracked_vehicle_id == t_after.tracked_vehicle_id,
            VehiclePlateHistory.effective_to.is_(None),
        )
    ).all()
    assert open_hist == []
