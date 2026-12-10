"""Hermetic unit and API contract regressions for Milestone 1 (Save, Sync & API Repairs).

Covers:
  - F-01: Cross-vehicle, multi-year tenure, and sandbox (is_test) isolation during identity sync.
  - F-02: PATCH /tenures/{tenure_id}/ledger-fields inline & customer-sync parity (excluding sandbox).
  - F-03: POST /comparison/{tenure_id}/fixed-costs saves current_ncd and ncd_percentage cleanly.
  - Single-source-of-truth adjusted_total_text honoring include_road_tax / include_runner_fee flags.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as OrmSession, sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.api.deps import current_user, get_db
from app.api.routers.comparison import router as comparison_router
from app.api.routers.tenures import router as tenures_router
from app.core.errors import register_error_handlers
from app.models.tables import (
    Base,
    Batch,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.rendering.render_context import adjusted_total_text
from app.services.tenure_identity_sync_service import sync_tenure_identity_transaction


@pytest.fixture
def db() -> OrmSession:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _create_session_with_draft(
    db: OrmSession,
    *,
    owner_id: str,
    batch_id: str,
    customer_id: str,
    tracked_vehicle_id: str,
    tenure_id: str | None,
    filename: str,
    fields: dict,
    coverage_start: datetime,
    coverage_end: datetime,
    is_test: bool = False,
) -> tuple[SessionModel, QuotationDraft]:
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch_id,
        owner_id=owner_id,
        original_filename=filename,
        content_type="application/pdf",
        storage_path=f"tmp/{filename}",
    )
    db.add(uf)
    db.flush()

    draft = QuotationDraft(
        id=new_id(),
        owner_id=owner_id,
        uploaded_file_id=uf.id,
        revision=1,
        fields=fields,
    )
    db.add(draft)
    db.flush()

    sess = SessionModel(
        id=new_id(),
        owner_id=owner_id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        customer_id=customer_id,
        tracked_vehicle_id=tracked_vehicle_id,
        tenure_id=tenure_id,
        coverage_start_date=coverage_start,
        coverage_end_date=coverage_end,
        detected_company="ALLIANZ",
        is_test=is_test,
        is_tenure_active=True,
    )
    db.add(sess)
    db.flush()
    return sess, draft


def test_f01_cross_vehicle_same_customer_and_sandbox_isolation(db: OrmSession):
    """Updating Car A must NEVER overwrite Car B specs/dates/fees or Sandbox (is_test) drafts."""
    user = User(
        id=new_id(),
        email="staff@risklocker.test",
        name="Staff",
        password_hash="x",
        role="staff",
        status="active",
    )
    cust = CustomerAccount(
        id=new_id(),
        canonical_name="TAN AH KOW",
        id_number="800101015555",
        id_type="nric",
    )
    veh_a = TrackedVehicle(
        id=new_id(),
        vehicle_no="WYY1111",
        car_brand="BYD",
        car_model="Seal",
        engine_cc="150 kW",
    )
    veh_b = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAA2222",
        car_brand="Honda",
        car_model="CR-V",
        engine_cc="1997 CC",
    )
    db.add_all([user, cust, veh_a, veh_b])
    db.flush()

    ten_a = InsuranceTenure(
        id=new_id(),
        customer_id=cust.id,
        tracked_vehicle_id=veh_a.id,
        vehicle_no="WYY1111",
        customer_name="TAN AH KOW",
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
    )
    ten_a_prev = InsuranceTenure(
        id=new_id(),
        customer_id=cust.id,
        tracked_vehicle_id=veh_a.id,
        vehicle_no="WYY1111",
        customer_name="TAN AH KOW",
        coverage_start_date=datetime(2025, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 5, 31, tzinfo=timezone.utc),
        expiry_month="2026-05",
        road_tax=Decimal("75.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
    )
    ten_b = InsuranceTenure(
        id=new_id(),
        customer_id=cust.id,
        tracked_vehicle_id=veh_b.id,
        vehicle_no="VAA2222",
        customer_name="TAN AH KOW",
        coverage_start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 30, tzinfo=timezone.utc),
        expiry_month="2027-09",
        road_tax=Decimal("438.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
    )
    batch = Batch(id=new_id(), owner_id=user.id, name="Multi-Car Batch")
    db.add_all([ten_a, ten_a_prev, ten_b, batch])
    db.flush()

    sess_a, draft_a = _create_session_with_draft(
        db,
        owner_id=user.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=veh_a.id,
        tenure_id=ten_a.id,
        filename="car_a.pdf",
        coverage_start=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end=datetime(2027, 5, 31, tzinfo=timezone.utc),
        fields={
            "vehicle_no": {"value": "WYY1111"},
            "customer_name": {"value": "TAN AH KOW"},
            "car_model": {"value": "Seal"},
            "engine_cc": {"value": "150 kW"},
            "roadtax": {"value": "90.00"},
            "cover_start_date": {"value": "2026-06-01"},
            "cover_end_date": {"value": "2027-05-31"},
        },
    )
    sess_a_prev, draft_a_prev = _create_session_with_draft(
        db,
        owner_id=user.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=veh_a.id,
        tenure_id=ten_a_prev.id,
        filename="car_a_2025.pdf",
        coverage_start=datetime(2025, 6, 1, tzinfo=timezone.utc),
        coverage_end=datetime(2026, 5, 31, tzinfo=timezone.utc),
        fields={
            "vehicle_no": {"value": "WYY1111"},
            "customer_name": {"value": "TAN AH KOW"},
            "car_model": {"value": "Seal"},
            "engine_cc": {"value": "150 kW"},
            "roadtax": {"value": "75.00"},
            "cover_start_date": {"value": "2025-06-01"},
            "cover_end_date": {"value": "2026-05-31"},
        },
    )
    sess_b, draft_b = _create_session_with_draft(
        db,
        owner_id=user.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=veh_b.id,
        tenure_id=ten_b.id,
        filename="car_b.pdf",
        coverage_start=datetime(2026, 10, 1, tzinfo=timezone.utc),
        coverage_end=datetime(2027, 9, 30, tzinfo=timezone.utc),
        fields={
            "vehicle_no": {"value": "VAA2222"},
            "customer_name": {"value": "TAN AH KOW"},
            "car_brand": {"value": "Honda"},
            "car_model": {"value": "CR-V"},
            "engine_cc": {"value": "1997 CC"},
            "roadtax": {"value": "438.00"},
            "cover_start_date": {"value": "2026-10-01"},
            "cover_end_date": {"value": "2027-09-30"},
        },
    )
    sess_test, draft_test = _create_session_with_draft(
        db,
        owner_id=user.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=veh_b.id,
        tenure_id=None,
        filename="sandbox.pdf",
        coverage_start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end=datetime(2026, 12, 31, tzinfo=timezone.utc),
        is_test=True,
        fields={
            "vehicle_no": {"value": "VAA2222"},
            "customer_name": {"value": "SANDBOX ORIGINAL"},
            "roadtax": {"value": "111.00"},
        },
    )
    db.commit()

    sync_tenure_identity_transaction(
        db,
        ten_a.id,
        customer_name="TAN AH KOW UPDATED",
        ic_or_brn="800101-01-5555",
        vehicle_no="WYY1111",
        car_brand="BYD",
        car_model="SEAL PERFORMANCE",
        engine_cc="390 kW",
        powertrain="ev",
        road_tax=120.00,
        runner_fee=30.00,
        coverage_start_date="2026-06-15",
        coverage_end_date="2027-06-14",
    )
    db.commit()

    for obj in (sess_a, draft_a, sess_a_prev, draft_a_prev, sess_b, draft_b, sess_test, draft_test):
        db.refresh(obj)

    # Same tenure (Car A 2026): receives full sync
    assert draft_a.fields["customer_name"]["value"] == "TAN AH KOW UPDATED"
    assert draft_a.fields["car_model"]["value"] == "SEAL PERFORMANCE"
    assert draft_a.fields["engine_cc"]["value"] == "390 kW"
    assert draft_a.fields["roadtax"]["value"] == "120.00"
    assert draft_a.fields["cover_period"] == "15/06/2026 - 14/06/2027"
    assert sess_a.coverage_start_date.replace(tzinfo=None) == datetime(2026, 6, 15)

    # Same car, previous year (Car A 2025): receives vehicle spec + customer name, keeps 2025 dates & roadtax
    assert draft_a_prev.fields["customer_name"]["value"] == "TAN AH KOW UPDATED"
    assert draft_a_prev.fields["car_model"]["value"] == "SEAL PERFORMANCE"
    assert draft_a_prev.fields["cover_start_date"]["value"] == "2025-06-01"
    assert draft_a_prev.fields["roadtax"]["value"] == "75.00"
    assert "cover_period" not in draft_a_prev.fields
    assert sess_a_prev.coverage_start_date.replace(tzinfo=None) == datetime(2025, 6, 1)

    # Sibling Car B owned by SAME customer: receives ONLY customer identity, zero Car A contamination
    assert draft_b.fields["customer_name"]["value"] == "TAN AH KOW UPDATED"
    assert draft_b.fields["vehicle_no"]["value"] == "VAA2222"
    assert draft_b.fields["car_model"]["value"] == "CR-V"
    assert draft_b.fields["engine_cc"]["value"] == "1997 CC"
    assert draft_b.fields["roadtax"]["value"] == "438.00"
    assert draft_b.fields["cover_start_date"]["value"] == "2026-10-01"
    assert "cover_period" not in draft_b.fields
    assert "coverage_start_date" not in draft_b.fields
    assert sess_b.coverage_start_date.replace(tzinfo=None) == datetime(2026, 10, 1)

    # Sandbox session: completely isolated
    assert draft_test.fields["customer_name"]["value"] == "SANDBOX ORIGINAL"
    assert draft_test.fields["roadtax"]["value"] == "111.00"


def test_f02_and_f03_ledger_fields_patch_and_comparison_fixed_costs_post(db: OrmSession):
    """F-02 & F-03: Verify live FastAPI endpoints accept canonical HTTP methods and persist fields."""
    staff = User(
        id=new_id(),
        email="ops@risklocker.test",
        name="Ops User",
        password_hash="x",
        role="staff",
        status="active",
    )
    cust = CustomerAccount(
        id=new_id(),
        canonical_name="LEE MEI MEI",
        id_number="900202026666",
        id_type="nric",
    )
    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="JPG8888",
        car_brand="Proton",
        car_model="S70",
        engine_cc="1499 CC",
    )
    db.add_all([staff, cust, tv])
    db.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        customer_id=cust.id,
        tracked_vehicle_id=tv.id,
        vehicle_no="JPG8888",
        customer_name="LEE MEI MEI",
        stage="Quotations",
        status="draft",
        coverage_start_date=datetime(2026, 8, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 7, 31, tzinfo=timezone.utc),
        expiry_month="2027-07",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
        ncd_percentage=Decimal("25.00"),
    )
    batch = Batch(id=new_id(), owner_id=staff.id, name="Endpoint Batch")
    db.add_all([tenure, batch])
    db.flush()

    _, test_draft = _create_session_with_draft(
        db,
        owner_id=staff.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=tv.id,
        tenure_id=None,
        filename="sandbox_ep.pdf",
        coverage_start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end=datetime(2026, 12, 31, tzinfo=timezone.utc),
        is_test=True,
        fields={"customer_name": {"value": "SANDBOX DO NOT TOUCH"}},
    )
    db.commit()

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(tenures_router)
    app.include_router(comparison_router)
    app.dependency_overrides[current_user] = lambda: staff
    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(app)

    # F-02: PATCH /tenures/{id}/ledger-fields works cleanly; PATCH /tenures/{id} is 405
    bad_method_ledger = client.patch(f"/tenures/{tenure.id}", json={"stage": "Material to Client"})
    assert bad_method_ledger.status_code == 405

    ok_ledger = client.patch(
        f"/tenures/{tenure.id}/ledger-fields",
        json={
            "stage": "Material to Client",
            "customer_name": "LEE MEI MEI LEE",
            "comment": "Sent via WhatsApp",
            "road_tax": 110.0,
        },
    )
    assert ok_ledger.status_code == 200, ok_ledger.text
    db.refresh(tenure)
    db.refresh(test_draft)
    assert tenure.stage == "Material to Client"
    assert tenure.customer_name == "LEE MEI MEI LEE"
    assert tenure.comment == "Sent via WhatsApp"
    assert float(tenure.road_tax) == 110.0
    assert test_draft.fields["customer_name"]["value"] == "SANDBOX DO NOT TOUCH"

    # F-03: POST /comparison/{id}/fixed-costs works cleanly; PATCH is 405
    bad_method_comp = client.patch(
        f"/comparison/{tenure.id}/fixed-costs",
        json={"road_tax": 110.0, "runner_fee": 20.0, "ncd_percentage": 38.33, "current_ncd": 25.0},
    )
    assert bad_method_comp.status_code == 405

    ok_comp = client.post(
        f"/comparison/{tenure.id}/fixed-costs",
        json={"road_tax": 110.0, "runner_fee": 20.0, "ncd_percentage": 38.33, "current_ncd": 25.0},
    )
    assert ok_comp.status_code == 200, ok_comp.text
    db.refresh(tenure)
    assert float(tenure.ncd_percentage) == 38.33


def test_adjusted_total_text_respects_fee_exclusion_flags():
    """Backend authoritative Decimal total respects include_road_tax / include_runner_fee exclusions."""
    fields = {
        "premium": {"value": "1000.25"},
        "roadtax": {"value": "90.00"},
        "service_fee": {"value": "20.00"},
        "engine_cc": {"value": "1500 CC"},
    }
    assert adjusted_total_text(fields, [], round_total=False) == "1,110.25"
    assert adjusted_total_text(fields, [], round_total=False, include_road_tax=False) == "1,020.25"
    assert adjusted_total_text(fields, [], round_total=False, include_runner_fee=False) == "1,090.25"
    assert (
        adjusted_total_text(
            {**fields, "include_road_tax": {"value": "false"}},
            [],
            round_total=False,
        )
        == "1,020.25"
    )
    assert adjusted_total_text(fields, [], round_total=True, include_road_tax=False) == "1,020.25"
    assert adjusted_total_text({**fields, "premium": {"value": "1000.17"}}, [], round_total=True, include_road_tax=False) == "1,020.20"


def test_patch_car_model_does_not_fail_when_draft_ic_or_brn_owned_by_other_customer(db: OrmSession):
    """Editing car_model via apply_workspace_patch must only sync changed fields and never collide on untouched ic_or_brn."""
    from app.services.workspace_patch_service import apply_workspace_patch

    staff = User(
        id=new_id(),
        email="patch-staff@risklocker.test",
        name="Patch Staff",
        password_hash="x",
        role="staff",
        status="active",
    )
    cust_old = CustomerAccount(
        id=new_id(),
        canonical_name="TOP OCEAN MARITIME SDN BHD",
        id_number="1116859T",
        id_type="brn",
    )
    cust_full = CustomerAccount(
        id=new_id(),
        canonical_name="TOP OCEAN MARITIME SDN BHD",
        id_number="2014010407091116859T",
        id_type="brn",
    )
    tv = TrackedVehicle(
        id=new_id(),
        customer_id=cust_old.id,
        vehicle_no="JPK888",
        car_brand="FORD",
        car_model="FORD RANGER 3.2L WILDTRA",
        vehicle_type="NonSaloonCar",
        manufacture_year=2014,
        engine_cc="3198 CC",
        engine_no="P5AT1135969",
        chassis_no="MNBUMFF50FW321981",
    )
    db.add_all([staff, cust_old, cust_full, tv])
    db.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        customer_id=cust_old.id,
        tracked_vehicle_id=tv.id,
        vehicle_no="JPK888",
        customer_name="TOP OCEAN MARITIME SDN BHD",
        coverage_start_date=datetime(2027, 1, 21, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 1, 20, tzinfo=timezone.utc),
        expiry_month="2028-01",
    )
    batch = Batch(id=new_id(), owner_id=staff.id, name="Patch Batch")
    db.add_all([tenure, batch])
    db.flush()

    _, draft1 = _create_session_with_draft(
        db,
        owner_id=staff.id,
        batch_id=batch.id,
        customer_id=cust_old.id,
        tracked_vehicle_id=tv.id,
        tenure_id=tenure.id,
        filename="jpk888_1.pdf",
        coverage_start=datetime(2027, 1, 21, tzinfo=timezone.utc),
        coverage_end=datetime(2028, 1, 20, tzinfo=timezone.utc),
        fields={
            "customer_name": {"value": "TOP OCEAN MARITIME SDN BHD", "status": "ready"},
            "ic_or_brn": {"value": "2014010407091116859T", "status": "ready"},
            "vehicle_no": {"value": "JPK888", "status": "ready"},
            "car_brand": {"value": "FORD", "status": "ready"},
            "car_model": {"value": "FORD RANGER 3.2L WILDTRA", "status": "ready"},
            "vehicle_type": {"value": "NonSaloonCar", "status": "ready"},
        },
    )
    _, draft2 = _create_session_with_draft(
        db,
        owner_id=staff.id,
        batch_id=batch.id,
        customer_id=cust_old.id,
        tracked_vehicle_id=tv.id,
        tenure_id=tenure.id,
        filename="jpk888_2.pdf",
        coverage_start=datetime(2027, 1, 21, tzinfo=timezone.utc),
        coverage_end=datetime(2028, 1, 20, tzinfo=timezone.utc),
        fields={
            "customer_name": {"value": "TOP OCEAN MARITIME SDN BHD", "status": "ready"},
            "ic_or_brn": {"value": "1116859T", "status": "ready"},
            "vehicle_no": {"value": "JPK888", "status": "ready"},
            "car_brand": {"value": "FORD", "status": "ready"},
            "car_model": {"value": "FORD RANGER 3.2L WILDTRA", "status": "ready"},
        },
    )
    draft2_rev_before = draft2.revision
    db.commit()

    res = apply_workspace_patch(
        db,
        staff,
        draft1.id,
        base_revision=draft1.revision,
        operations=[{"op": "scalar_decision", "field": "car_model", "decision": "edit", "value": "FORD RANGER"}],
    )
    assert res["draft_id"] == draft1.id
    db.refresh(tv)
    db.refresh(cust_old)
    db.refresh(draft1)
    db.refresh(draft2)
    assert tv.car_model == "FORD RANGER"
    assert cust_old.id_number == "1116859T"
    assert draft2.fields["car_model"]["value"] == "FORD RANGER"
    assert draft2.revision == draft2_rev_before + 1


def test_sync_customer_merges_duplicate_ssm_or_pending_customer_instead_of_409(db: OrmSession):
    """Explicitly syncing an IC/BRN owned by another SSM/PENDING duplicate merges cleanly without uq_customer_id_number failure."""
    from sqlalchemy import select

    cust_dup = CustomerAccount(
        id=new_id(),
        canonical_name="TOP OCEAN MARITIME SDN BHD",
        id_number="1116859T",
        id_type="brn",
    )
    cust_keeper = CustomerAccount(
        id=new_id(),
        canonical_name="TOP OCEAN MARITIME SDN BHD",
        id_number="2014010407091116859T",
        id_type="brn",
    )
    tv = TrackedVehicle(
        id=new_id(),
        customer_id=cust_dup.id,
        vehicle_no="JPK888",
        car_brand="FORD",
        car_model="Ford Ranger",
    )
    db.add_all([cust_dup, cust_keeper, tv])
    db.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        customer_id=cust_dup.id,
        tracked_vehicle_id=tv.id,
        vehicle_no="JPK888",
        customer_name="TOP OCEAN MARITIME SDN BHD",
        coverage_start_date=datetime(2027, 1, 21, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 1, 20, tzinfo=timezone.utc),
        expiry_month="2028-01",
    )
    db.add(tenure)
    db.commit()

    sync_tenure_identity_transaction(
        db,
        tenure.id,
        customer_name="TOP OCEAN MARITIME SDN BHD",
        ic_or_brn="2014010407091116859T",
    )
    db.commit()

    db.refresh(tenure)
    db.refresh(tv)
    assert tenure.customer_id == cust_keeper.id
    assert tv.customer_id == cust_keeper.id
    remaining = db.scalars(select(CustomerAccount)).all()
    assert len(remaining) == 1
    assert remaining[0].id == cust_keeper.id


def test_build_workspace_snapshot_enforces_left_ledger_constants_preserving_variable_terms(db: OrmSession):
    """Workspace snapshot overlays canonical Left Ledger customer/vehicle constants without clobbering variable quote fields."""
    from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields
    from app.services.workspace_snapshot_service import build_workspace_snapshot

    staff = User(
        id=new_id(),
        email="snap-staff@risklocker.test",
        name="Snap Staff",
        password_hash="x",
        role="staff",
        status="active",
    )
    cust = CustomerAccount(
        id=new_id(),
        canonical_name="TOP OCEAN MARITIME SDN BHD",
        id_number="2014010407091116859T",
        id_type="brn",
    )
    tv = TrackedVehicle(
        id=new_id(),
        customer_id=cust.id,
        vehicle_no="JPK888",
        car_brand="FORD",
        car_model="Ford Ranger",
        vehicle_type="NonSaloonCar",
        manufacture_year=2014,
        engine_cc="3198 CC",
        engine_no="P5AT1135969",
        chassis_no="MNBUMFF50FW321981",
    )
    db.add_all([staff, cust, tv])
    db.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        customer_id=cust.id,
        tracked_vehicle_id=tv.id,
        vehicle_no="JPK888",
        customer_name="TOP OCEAN MARITIME SDN BHD",
        stage="Quotations",
        coverage_start_date=datetime(2027, 1, 21, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 1, 20, tzinfo=timezone.utc),
        expiry_month="2028-01",
    )
    batch = Batch(id=new_id(), owner_id=staff.id, name="Snapshot Batch")
    db.add_all([tenure, batch])
    db.flush()

    sess, draft = _create_session_with_draft(
        db,
        owner_id=staff.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=tv.id,
        tenure_id=tenure.id,
        filename="jpk888_messy.pdf",
        coverage_start=datetime(2027, 1, 21, tzinfo=timezone.utc),
        coverage_end=datetime(2028, 1, 20, tzinfo=timezone.utc),
        fields={
            "customer_name": {"value": "TOP OCEAN MARITIME"},
            "ic_or_brn": {"value": "1116859T"},
            "vehicle_no": {"value": "JPK888"},
            "car_brand": {"value": "FORD"},
            "car_model": {"value": "FORD RANGER 3.2L WILDTRA"},
            "vehicle_type": {"value": "Car"},
            "coverage_type": {"value": "Third Party"},
        },
    )
    db.commit()

    overlaid = apply_canonical_ledger_identity_to_fields(
        draft.fields,
        tenure=tenure,
        tv=tv,
        cust=cust,
    )
    assert overlaid["car_model"]["value"] == "Ford Ranger"
    assert overlaid["ic_or_brn"]["value"] == "2014010407091116859T"
    assert overlaid["coverage_type"]["value"] == "Third Party"

    snap = build_workspace_snapshot(db, staff, sess.id)
    assert snap["fields"]["car_model"]["value"] == "Ford Ranger"
    assert snap["fields"]["ic_or_brn"]["value"] == "2014010407091116859T"
    assert snap["fields"]["customer_name"]["value"] == "TOP OCEAN MARITIME SDN BHD"
    assert snap["fields"]["vehicle_type"]["value"] == "NonSaloonCar"
    assert snap["fields"]["coverage_type"]["value"] == "Third Party"


def test_ssm_brn_pair_and_resolve_or_create_customer_reuses_and_upgrades(db: OrmSession):
    """resolve_or_create_customer merges old BRN -> 12-digit+old SSM BRN for the same entity without duplicating rows."""
    from sqlalchemy import select
    from app.services.customer_account_service import is_same_ssm_brn_pair, resolve_or_create_customer

    assert is_same_ssm_brn_pair("1116859T", "2014010407091116859T") is True
    assert is_same_ssm_brn_pair("1116859-T", "201401040709 (1116859-T)") is True
    assert is_same_ssm_brn_pair("1116859T", "9999999X") is False
    assert is_same_ssm_brn_pair("PENDING-1234", "2014010407091116859T") is False

    existing = CustomerAccount(
        id=new_id(),
        canonical_name="TOP OCEAN MARITIME SDN BHD",
        id_number="1116859T",
        id_type="brn",
    )
    db.add(existing)
    db.commit()

    resolved, _discrepancies = resolve_or_create_customer(
        db,
        raw_name="TOP OCEAN MARITIME SDN BHD",
        raw_id="2014010407091116859T",
    )
    db.commit()

    assert resolved is not None
    assert resolved.id == existing.id
    assert resolved.id_number == "201401040709"
    assert resolved.new_brn == "201401040709"
    assert resolved.old_brn == "1116859T"
    assert len(db.scalars(select(CustomerAccount)).all()) == 1


def test_5sen_ceiling_parity_across_recompute_render_context_and_design2(db: OrmSession):
    """5-sen ceiling rounding matches 1:1 across _recompute_total, adjusted_total_text, Template 1, and Design 2 HTML."""
    from app.rendering.template_renderer import render_quotation_html
    from app.rendering.template_renderer_design2 import render_design2_html
    from app.services.workspace_patch_service import _recompute_total

    staff = User(
        id=new_id(),
        email="round-staff@risklocker.test",
        name="Round Staff",
        password_hash="x",
        role="staff",
        status="active",
    )
    db.add(staff)
    db.flush()

    cases = [
        ("100.14", "0.00", "0.00", "100.15"),
        ("100.17", "0.00", "0.00", "100.20"),
        ("45.97", "0.00", "0.00", "46.00"),
        ("100.14", "90.00", "20.00", "210.15"),
        ("100.17", "90.00", "20.00", "210.20"),
    ]
    for prem, rt, sf, expected_tot in cases:
        fields = {
            "premium": {"value": prem, "status": "ready"},
            "roadtax": {"value": rt, "status": "ready"},
            "service_fee": {"value": sf, "status": "ready"},
            "include_road_tax": {"value": "true", "status": "ready"},
            "include_runner_fee": {"value": "true", "status": "ready"},
        }
        decisions = {}
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=new_id(),
            owner_id=staff.id,
            fields=fields,
            scalar_decisions=decisions,
            display_options={"round_total": True, "include_road_tax": True, "include_runner_fee": True},
        )
        _recompute_total(fields, decisions, staff, draft=draft, db=db)
        assert fields["total_amount"]["value"] == expected_tot
        assert adjusted_total_text(fields, [], round_total=True) == expected_tot

        d2_html = render_design2_html(
            fields,
            template_config={},
            render_context={"display_options": {"round_total": True}},
            db=db,
        )
        assert f"RM {expected_tot}" in d2_html

        t1_html = render_quotation_html(
            fields,
            render_context={"display_options": {"round_total": True}},
            template_config={
                "canvas": {
                    "width": 794,
                    "height": 1123,
                    "elements": [
                        {
                            "id": "premium_block",
                            "type": "premium-info-block",
                            "x": 20,
                            "y": 20,
                            "w": 500,
                            "h": 200,
                        }
                    ],
                }
            },
        )
        assert f"RM {expected_tot}" in t1_html


def test_predeploy_premium_clear_zero_qref_and_ownership_reload(db: OrmSession):
    """Clearing or zeroing premium, customizing quotation_reference, and reloading ownership_type all persist."""
    from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields
    from app.services.workspace_common import _field_summary
    from app.services.workspace_patch_service import apply_workspace_patch

    staff = User(
        id=new_id(),
        email="predeploy-staff@risklocker.test",
        name="Predeploy Staff",
        password_hash="x",
        role="staff",
        status="active",
    )
    cust = CustomerAccount(
        id=new_id(),
        canonical_name="Predeploy Enterprise Sdn Bhd",
        id_number="202001001122",
        id_type="brn_new",
    )
    veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAA7788",
        car_brand="Toyota",
        car_model="Hilux",
        ownership_type="Company",
        vehicle_type="NonSaloonCar",
        customer_id=cust.id,
    )
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no="VAA7788",
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
        stage="Quotations",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
    )
    batch = Batch(id=new_id(), owner_id=staff.id, name="Predeploy Batch", status="uploaded")
    db.add_all([staff, cust, veh, tenure, batch])
    db.flush()

    sess, draft = _create_session_with_draft(
        db,
        owner_id=staff.id,
        batch_id=batch.id,
        customer_id=cust.id,
        tracked_vehicle_id=veh.id,
        tenure_id=tenure.id,
        filename="predeploy.pdf",
        fields={
            "premium": {"value": "1200.00", "status": "ready"},
            "coverage_premium": {"value": "1200.00", "status": "ready"},
            "motor_premium": {"value": "1200.00", "status": "ready"},
            "roadtax": {"value": "90.00", "status": "ready"},
            "service_fee": {"value": "20.00", "status": "ready"},
            "include_road_tax": {"value": "true", "status": "ready"},
            "include_runner_fee": {"value": "true", "status": "ready"},
            "ownership_type": {"value": "Private", "status": "ready"},
            "client_type": {"value": "Individual", "status": "ready"},
            "quotation_reference": {"value": "RL260601", "status": "ready"},
        },
        coverage_start=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end=datetime(2027, 5, 31, tzinfo=timezone.utc),
    )
    sess.quotation_ref = "RL260601"
    db.commit()

    # 1. Custom non-RL quotation_reference must not be overwritten back to session.quotation_ref
    res_qref = apply_workspace_patch(
        db,
        staff,
        draft.id,
        base_revision=draft.revision,
        operations=[
            {"op": "scalar_decision", "field": "quotation_reference", "decision": "edit", "value": "CUSTOM-REF-99"},
        ],
    )
    assert res_qref["fields"]["quotation_reference"]["value"] == "CUSTOM-REF-99"
    summary_check = _field_summary(db.get(QuotationDraft, draft.id), "RL260601")
    assert summary_check["quotation_reference"]["value"] == "CUSTOM-REF-99"

    # 2. Clearing premium clears aliases and sets total_amount check_needed instead of reviving coverage_premium
    db.refresh(draft)
    res_clr = apply_workspace_patch(
        db,
        staff,
        draft.id,
        base_revision=draft.revision,
        operations=[
            {"op": "scalar_decision", "field": "premium", "decision": "clear"},
            {"op": "scalar_decision", "field": "total_amount", "decision": "clear"},
        ],
    )
    assert res_clr["fields"]["premium"]["value"] is None
    assert res_clr["fields"]["coverage_premium"]["value"] is None
    assert res_clr["fields"]["total_amount"]["value"] is None

    # 3. Setting premium explicitly to 0.00 syncs all aliases to 0.00
    db.refresh(draft)
    res_zero = apply_workspace_patch(
        db,
        staff,
        draft.id,
        base_revision=draft.revision,
        operations=[
            {"op": "scalar_decision", "field": "premium", "decision": "edit", "value": "0.00"},
        ],
    )
    assert res_zero["fields"]["premium"]["value"] == "0.00"
    assert res_zero["fields"]["motor_premium"]["value"] == "0.00"
    assert res_zero["fields"]["total_amount"]["value"] == "110.00"

    # 4. Canonical ledger identity overlay updates ownership_type alongside client_type
    hydrated = apply_canonical_ledger_identity_to_fields(
        {"ownership_type": {"value": "Private", "status": "ready"}, "client_type": {"value": "Individual", "status": "ready"}},
        tenure=tenure,
        tv=veh,
        cust=cust,
        overwrite_existing=True,
        respect_manual_decisions={},
        sync_shared_terms=True,
    )
    assert hydrated["ownership_type"]["value"] == "Company"
    assert hydrated["client_type"]["value"] == "Company"

