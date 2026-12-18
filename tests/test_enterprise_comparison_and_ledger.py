"""Hermetic tests for enterprise comparison matrix and renewal ledger features."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_PROVIDER": "supabase_postgres",
        "DATABASE_URL": "postgresql://postgres:password@db.test.supabase.co:5432/postgres",
        "AUTH_HASH_SECRET": "test-auth-hash-secret-that-is-long-enough",
        "STORAGE_DRIVER": "supabase",
        "SUPABASE_URL": "https://project-ref.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
    }
)

from app.api import routes
from app.api.deps import current_user, get_db
from app.models.tables import (
    Base,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    StorageStatus,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.marketing_comparison_service import calculate_exact_rate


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


@pytest.fixture
def admin_user(db_session: Session) -> User:
    admin = User(
        id=str(uuid4()),
        name="Admin Tester",
        email="admin@risklocker.local",
        password_hash="mock",
        role="admin",
    )
    db_session.add(admin)
    db_session.flush()
    return admin


@pytest.fixture
def client(db_session: Session, admin_user: User):
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: admin_user

    with TestClient(app) as test_client:
        yield test_client


from app.models.tables import Batch


def _create_uploaded_file(db_session: Session, owner_id: str) -> UploadedFile:
    batch = Batch(id=new_id(), owner_id=owner_id, name="Test Batch")
    db_session.add(batch)
    db_session.flush()

    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=owner_id,
        original_filename="quote.pdf",
        content_type="application/pdf",
        size_bytes=2048,
        storage_path="uploads/quote.pdf",
        storage_status=StorageStatus.AVAILABLE.value,
    )
    db_session.add(uf)
    db_session.flush()
    return uf


def test_exact_rate_formula_precision_and_takaful():
    basic_prem = 1234.56
    sum_ins = 50000.0
    rate_str, factor = calculate_exact_rate(basic_prem, sum_ins)
    assert factor is not None
    # 1234.56 / 50000.0 = 0.0246912 -> rounded to 6 decimals: 0.024691
    assert abs(factor - Decimal("0.024691")) < Decimal("0.00001")
    assert rate_str == "0.024691"


def test_comparison_entry_hide_and_manual_rank(client: TestClient, db_session: Session):
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="ABC1234",
        car_brand="Toyota",
        car_model="Vios 1.5G",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="ABC1234",
        customer_name="John Doe",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        expiry_month="2027-01",
        road_tax=70.0,
        runner_fee=50.0,
    )
    db_session.add(tenure)
    db_session.flush()

    entry1 = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_name="Allianz General Insurance Company (Malaysia) Berhad",
        sum_insured=50000.0,
        motor_premium=1200.0,
        total_payable=1320.0,
        sort_order=1,
    )
    entry2 = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_name="Takaful Ikhlas General Berhad",
        sum_insured=50000.0,
        motor_premium=1100.0,
        total_payable=1220.0,
        sort_order=2,
    )
    db_session.add_all([entry1, entry2])
    db_session.commit()

    # 1. Fetch comparison matrix
    res = client.get(f"/api/comparison/{tenure.id}")
    assert res.status_code == 200
    data = res.json()
    assert len(data["entries"]) == 2
    # Check that Takaful uses 'Basic Contribution' and Conventional uses 'Basic Premium'
    takaful_entry = next(e for e in data["entries"] if "Takaful" in e["company_name"])
    conv_entry = next(e for e in data["entries"] if "Allianz" in e["company_name"])
    assert takaful_entry["basic_figure_name"] == "Basic Contribution"
    assert conv_entry["basic_figure_name"] == "Basic Premium"

    # 2. Hide entry2
    patch_res = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry2.id}",
        json={"is_hidden": True},
    )
    assert patch_res.status_code == 200
    res2 = client.get(f"/api/comparison/{tenure.id}")
    entries_after_hide = res2.json()["entries"]
    e2_updated = next(e for e in entries_after_hide if e["id"] == entry2.id)
    assert e2_updated["is_hidden"] is True

    # 3. Set manual rank on entry1
    patch_rank = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry1.id}",
        json={"manual_rank": 1},
    )
    assert patch_rank.status_code == 200
    res3 = client.get(f"/api/comparison/{tenure.id}")
    e1_updated = next(e for e in res3.json()["entries"] if e["id"] == entry1.id)
    assert e1_updated["manual_rank"] == 1
    assert e1_updated["rank"] == 1


def test_duplicate_resolution_endpoint(client: TestClient, db_session: Session, admin_user: User):
    vehicle = TrackedVehicle(id=new_id(), vehicle_no="DUP9999")
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="DUP9999",
        customer_name="Test Customer",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        expiry_month="2027-01",
    )
    db_session.add(tenure)
    db_session.flush()

    uf1 = _create_uploaded_file(db_session, admin_user.id)
    uf2 = _create_uploaded_file(db_session, admin_user.id)

    draft1 = QuotationDraft(id=str(uuid4()), owner_id=admin_user.id, uploaded_file_id=uf1.id, fields={})
    draft2 = QuotationDraft(id=str(uuid4()), owner_id=admin_user.id, uploaded_file_id=uf2.id, fields={})
    db_session.add_all([draft1, draft2])
    db_session.flush()

    sess1 = SessionModel(
        id=str(uuid4()),
        owner_id=admin_user.id,
        uploaded_file_id=uf1.id,
        draft_id=draft1.id,
        tenure_id=tenure.id,
        detected_company="Allianz General Insurance Company (Malaysia) Berhad",
        tenure_version=1,
        is_tenure_active=True,
        status="active",
    )
    sess2 = SessionModel(
        id=str(uuid4()),
        owner_id=admin_user.id,
        uploaded_file_id=uf2.id,
        draft_id=draft2.id,
        tenure_id=tenure.id,
        detected_company="Allianz General Insurance Company (Malaysia) Berhad",
        tenure_version=2,
        is_tenure_active=False,
        status="active",
        duplicate_of_session_id=sess1.id,
        duplicate_resolution="pending",
    )
    db_session.add_all([sess1, sess2])
    db_session.commit()

    # Resolve with 'replace'
    resolve_res = client.post(
        f"/api/comparison/{tenure.id}/duplicates/{sess2.id}/resolve",
        json={"resolution": "replace"},
    )
    assert resolve_res.status_code == 200
    db_session.refresh(sess1)
    db_session.refresh(sess2)
    assert sess1.is_tenure_active is False
    assert sess2.is_tenure_active is True
    assert sess2.duplicate_resolution == "replaced"


def test_ledger_sorting_and_calendar_sessions(client: TestClient, db_session: Session, admin_user: User):
    v1 = TrackedVehicle(id=new_id(), vehicle_no="CAL1111")
    v2 = TrackedVehicle(id=new_id(), vehicle_no="CAL2222")
    db_session.add_all([v1, v2])
    db_session.flush()

    t1 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v1.id,
        vehicle_no="CAL1111",
        customer_name="Alice",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        expiry_month="2027-01",
        is_discarded=False,
        last_activity_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )
    t2 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v2.id,
        vehicle_no="CAL2222",
        customer_name="Bob",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        expiry_month="2027-01",
        is_discarded=True,
        last_activity_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
    )
    db_session.add_all([t1, t2])
    db_session.flush()

    uf = _create_uploaded_file(db_session, admin_user.id)

    draft = QuotationDraft(
        id=str(uuid4()),
        owner_id=admin_user.id,
        uploaded_file_id=uf.id,
        fields={
            "quotation_date": {"value": "2026-03-15"},
            "total_payable": {"value": 1500.0},
            "sum_insured": {"value": 55000.0},
        },
    )
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        id=str(uuid4()),
        owner_id=admin_user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=t1.id,
        detected_company="Allianz",
        status="active",
        created_at=datetime(2026, 3, 15, tzinfo=timezone.utc),
    )
    db_session.add(sess)
    db_session.commit()

    # 1. Test ledger excludes discarded by default
    res = client.get("/api/tenures?year=2026")
    assert res.status_code == 200
    items = res.json()["items"]
    vehicles = [i["vehicle_no"] for i in items]
    assert "CAL1111" in vehicles
    assert "CAL2222" not in vehicles

    # 2. Test show_discarded=true includes discarded
    res_discarded = client.get("/api/tenures?year=2026&show_discarded=true")
    assert res_discarded.status_code == 200
    vehicles_all = [i["vehicle_no"] for i in res_discarded.json()["items"]]
    assert "CAL2222" in vehicles_all

    # 3. Test calendar sessions endpoint
    cal_res = client.get("/api/tenures/calendar-sessions?year=2026&month=3")
    assert cal_res.status_code == 200
    sessions_plotted = cal_res.json()["sessions"]
    assert len(sessions_plotted) == 1
    assert sessions_plotted[0]["vehicle_no"] == "CAL1111"
    assert sessions_plotted[0]["quotation_date"] == "2026-03-15"


def test_first_of_month_boundary_deduplication_across_all_endpoints(
    client: TestClient, db_session: Session, admin_user: User
):
    from app.services.insurance_tenure_service import create_next_year_renewal_tenure

    veh = TrackedVehicle(id=new_id(), vehicle_no="BND0101")
    db_session.add(veh)
    db_session.flush()

    parent = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="BND0101",
        customer_name="Boundary Owner",
        coverage_start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 11, 30, tzinfo=timezone.utc),
        expiry_month="2027-11",
        status="hit",
        stage="Close - Win",
        covernote_session_id=new_id(),
        is_discarded=False,
    )
    db_session.add(parent)
    db_session.flush()

    child = create_next_year_renewal_tenure(db_session, parent, user_id=admin_user.id)
    assert child is not None
    assert child.coverage_start_date.strftime("%Y-%m-%d") == "2027-12-01"
    db_session.commit()

    # In Nov 2027 (anchor=all), parent ending 2027-11-30 must NOT appear because consecutive child starts 2027-12-01
    nov_list = client.get("/api/tenures?year=2027&month=11&anchor=all&search=BND0101").json()
    nov_kpi = client.get("/api/tenures/stage-summary?year=2027&month=11&anchor=all&search=BND0101").json()
    assert nov_list["total"] == 0
    assert nov_kpi["total"] == 0

    # In Dec 2027 (anchor=all), child starting 2027-12-01 appears ONCE
    dec_list = client.get("/api/tenures?year=2027&month=12&anchor=all&search=BND0101").json()
    dec_kpi = client.get("/api/tenures/stage-summary?year=2027&month=12&anchor=all&search=BND0101").json()
    assert dec_list["total"] == 1
    assert dec_kpi["total"] == 1
    assert dec_list["items"][0]["id"] == child.id

    # Months aggregation & YoY stats also exclude the suppressed Nov 2027 boundary duplicate
    months_all = client.get("/api/tenures/months?search=BND0101").json()["months"]
    m_nov27 = next((m for m in months_all if m["month"] == "2027-11"), None)
    m_dec27 = next((m for m in months_all if m["month"] == "2027-12"), None)
    assert (m_nov27["total"] if m_nov27 else 0) == 0
    assert m_dec27 is not None and m_dec27["total"] == 1


def test_manual_recommended_sum_insured_non_commercial_per_insurer_and_detected_clean(
    client: TestClient, db_session: Session, admin_user: User
):
    from app.models.tables import InsuranceCompany, TenureQuoteTask, WorkspaceChangeLog

    stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia", slug="takaful-malaysia")
    qbe = InsuranceCompany(id=new_id(), name="QBE Insurance (Malaysia) Berhad", slug="qbe")
    db_session.add_all([stmb, qbe])
    db_session.flush()

    veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="REC1234",
        vehicle_type="Car",
        ownership_type="Company",  # Company-owned private car must stay per_insurer
    )
    db_session.add(veh)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="REC1234",
        customer_name="Acme Sdn Bhd",
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
        status="draft",
        stage="Quotations",
        # Legacy metadata must survive untouched and never leak into detected_sum_insured
        recommended_sum_insured_json={
            "_ledger_source": {"mode": "auto"},
            "_sync_warnings": ["sample"],
        },
        is_discarded=False,
    )
    db_session.add(tenure)
    db_session.flush()

    # Only STMB has an uploaded comparison quote; QBE is a pending To Quote task
    comp_entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_id=stmb.id,
        company_name=stmb.name,
        sum_insured=Decimal("39000.00"),
        valuation_type="market_value",
        motor_premium=Decimal("1200.00"),
        total_payable=Decimal("1350.00"),
        rank=1,
        is_recommended=True,
    )
    qbe_task = TenureQuoteTask(
        id=new_id(),
        tenure_id=tenure.id,
        company_id=qbe.id,
        status="pending",
        source="template",
    )
    db_session.add_all([comp_entry, qbe_task])
    db_session.commit()

    # 1. Batch save from Comparison workspace (both STMB and pending To Quote QBE)
    patch_res = client.patch(
        f"/api/tenures/{tenure.id}/recommended-sum-insured",
        json={"by_insurer": {stmb.id: "40000", qbe.id: "42500.50"}},
    )
    assert patch_res.status_code == 200
    payload = patch_res.json()["manual_recommended_sum_insured"]
    assert payload["mode"] == "per_insurer"
    assert payload["is_commercial"] is False
    assert payload["by_insurer"] == {stmb.id: "40000.00", qbe.id: "42500.50"}
    assert payload["by_insurer_display"] == {stmb.id: "40,000", qbe.id: "42,500.50"}

    # 2. Single-insurer update (as triggered from Ledger inline edit + confirmation modal)
    patch_single_insurer = client.patch(
        f"/api/tenures/{tenure.id}/recommended-sum-insured",
        json={"company_id": qbe.id, "amount": None},
    )
    assert patch_single_insurer.status_code == 200
    payload2 = patch_single_insurer.json()["manual_recommended_sum_insured"]
    assert payload2["by_insurer"] == {stmb.id: "40000.00"}

    # 3. Verify fresh DB session persistence + untouched legacy metadata + audit log
    with Session(bind=db_session.get_bind()) as fresh_db:
        fresh_t = fresh_db.get(InsuranceTenure, tenure.id)
        assert fresh_t is not None
        assert fresh_t.manual_recommended_si_by_insurer == {stmb.id: "40000.00"}
        assert fresh_t.recommended_sum_insured_json == {
            "_ledger_source": {"mode": "auto"},
            "_sync_warnings": ["sample"],
        }
        logs = fresh_db.query(WorkspaceChangeLog).filter(WorkspaceChangeLog.tenure_id == tenure.id).all()
        assert len(logs) >= 1

    # 4. Verify GET /api/tenures and GET /api/comparison/{id}
    ledger_res = client.get("/api/tenures?year=2027&search=REC1234")
    assert ledger_res.status_code == 200
    row = ledger_res.json()["items"][0]
    assert row["manual_recommended_sum_insured"]["mode"] == "per_insurer"
    assert row["manual_recommended_sum_insured"]["by_insurer_display"][stmb.id] == "40,000"

    comp_res = client.get(f"/api/comparison/{tenure.id}")
    assert comp_res.status_code == 200
    comp_data = comp_res.json()
    assert comp_data["manual_recommended_sum_insured"]["mode"] == "per_insurer"
    assert comp_data["manual_recommended_sum_insured"]["by_insurer"][stmb.id] == "40000.00"
    assert len(comp_data["detected_sum_insured"]) == 1
    assert comp_data["detected_sum_insured"][0]["company_id"] == stmb.id
    assert float(comp_data["detected_sum_insured"][0]["sum_insured"]) == 39000.0
    assert "_ledger_source" not in comp_data["recommended_sum_insured"]
    assert "_sync_warnings" not in comp_data["recommended_sum_insured"]
    # Advisory field never alters detected comparison entry sum_insured
    assert float(comp_data["entries"][0]["sum_insured"]) == 39000.0


def test_manual_recommended_sum_insured_commercial_single_and_validation(
    client: TestClient, db_session: Session
):
    from app.models.tables import InsuranceCompany

    stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia", slug="takaful-malaysia")
    db_session.add(stmb)
    db_session.flush()

    for vtype, plate in (("Lorry", "LOR9001"), ("EVCommercial", "EVC9002")):
        veh = TrackedVehicle(id=new_id(), vehicle_no=plate, vehicle_type=vtype, ownership_type="Company")
        db_session.add(veh)
        db_session.flush()

        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            vehicle_no=plate,
            customer_name="Logistics Co",
            coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
            expiry_month="2027-05",
            status="draft",
            stage="Quotations",
            is_discarded=False,
        )
        db_session.add(tenure)
        db_session.flush()

        res = client.patch(
            f"/api/tenures/{tenure.id}/recommended-sum-insured",
            json={"single_amount": "RM 125,000"},
        )
        assert res.status_code == 200
        body = res.json()["manual_recommended_sum_insured"]
        assert body["mode"] == "single"
        assert body["is_commercial"] is True
        assert body["single_amount"] == "125000.00"
        assert body["single_display"] == "125,000"

        # Clear single amount
        clr = client.patch(
            f"/api/tenures/{tenure.id}/recommended-sum-insured",
            json={"single_amount": ""},
        )
        assert clr.status_code == 200
        assert clr.json()["manual_recommended_sum_insured"]["single_amount"] is None

    # Validation checks
    bad_neg = client.patch(
        f"/api/tenures/{tenure.id}/recommended-sum-insured",
        json={"single_amount": "-100"},
    )
    assert bad_neg.status_code == 422

    bad_text = client.patch(
        f"/api/tenures/{tenure.id}/recommended-sum-insured",
        json={"single_amount": "abc"},
    )
    assert bad_text.status_code == 422

    bad_comp = client.patch(
        f"/api/tenures/{tenure.id}/recommended-sum-insured",
        json={"company_id": "non-existent-company-id", "amount": "50000"},
    )
    assert bad_comp.status_code == 422
    assert stmb.id != "non-existent-company-id"

