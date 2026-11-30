"""Hermetic unit tests for next-year (2027) auto-renewal roll-forward and marketing comparison baseline."""

from datetime import datetime, timedelta, timezone
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import routes
from app.api.deps import current_user, get_db
from app.models.tables import (
    Base,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
    User,
    new_id,
)
from app.services.insurance_tenure_service import (
    create_next_year_renewal_tenure,
    ensure_next_year_renewal_tenures,
)
from app.services.marketing_comparison_service import get_marketing_comparison


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def test_user(db_session: Session):
    user = User(
        id=new_id(),
        email="staff@risklocker.local",
        password_hash="dummy_hash",
        name="Staff Member",
        role="staff",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def client(db_session: Session, test_user: User):
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: test_user
    with TestClient(app) as test_client:
        yield test_client


def _make_vehicle(db: Session, vehicle_no: str, model: str = "Honda Civic") -> TrackedVehicle:
    v = TrackedVehicle(
        id=new_id(),
        vehicle_no=vehicle_no,
        car_brand="Honda",
        car_model=model,
        engine_cc="1498",
        manufacture_year=2022,
    )
    db.add(v)
    db.flush()
    return v


def test_ensure_next_year_renewal_tenures_roll_forward(db_session: Session, test_user: User):
    """Active and missed 2026 vehicles (not dropped) get 2027 renewal tenures for annual follow-up."""
    v1 = _make_vehicle(db_session, "WXY 1234")
    v_drop = _make_vehicle(db_session, "BBA 9999")
    v_miss = _make_vehicle(db_session, "CCC 8888")

    # 1. Active vehicle 1 (eligible)
    t1 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v1.id,
        vehicle_no="WXY 1234",
        customer_name="Alice Tan",
        coverage_start_date=datetime(2026, 8, 15, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 8, 14, 0, 0, 0, tzinfo=timezone.utc),
        expiry_month="2027-08",
        status="hit",
        stage="Close - Win",
        business_type="Renewal",
        road_tax=90.0,
        runner_fee=15.0,
        is_discarded=False,
        is_projected=False,
    )

    # 2. Dropped vehicle (ineligible)
    t_dropped = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v_drop.id,
        vehicle_no="BBA 9999",
        customer_name="Bob Drop",
        coverage_start_date=datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, 0, 0, 0, tzinfo=timezone.utc),
        expiry_month="2027-04",
        status="draft",
        stage="Quotations",
        is_discarded=True,  # DROPPED
        is_projected=False,
    )

    # 3. Missed vehicle (eligible for next-year win-back outreach)
    t_missed = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v_miss.id,
        vehicle_no="CCC 8888",
        customer_name="Charlie Miss",
        coverage_start_date=datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, 0, 0, 0, tzinfo=timezone.utc),
        expiry_month="2027-05",
        status="miss",  # MISSED
        stage="Close - Lose",
        is_discarded=False,
        is_projected=False,
    )

    db_session.add_all([t1, t_dropped, t_missed])
    db_session.commit()

    # Trigger ensure_next_year_renewal_tenures for 2027
    created = ensure_next_year_renewal_tenures(db_session, target_year=2027, user_id=test_user.id)
    # Both active vehicle and missed vehicle roll forward; dropped vehicle is excluded
    assert len(created) == 2
    created_plates = {t.vehicle_no for t in created}
    assert "WXY 1234" in created_plates
    assert "CCC 8888" in created_plates
    assert "BBA 9999" not in created_plates

    new_t = next(t for t in created if t.vehicle_no == "WXY 1234")
    assert new_t.customer_name == "Alice Tan"
    assert new_t.previous_tenure_id == t1.id
    assert new_t.coverage_start_date.year == 2027
    assert new_t.coverage_start_date.month == 8
    assert new_t.coverage_start_date.day == 15
    assert new_t.coverage_end_date.year == 2028
    assert new_t.coverage_end_date.month == 8
    assert new_t.coverage_end_date.day == 14
    assert new_t.road_tax == 90.0
    assert new_t.runner_fee == 15.0
    assert new_t.status == "draft"
    assert new_t.stage == "Quotations"
    assert new_t.is_projected is False
    assert new_t.is_discarded is False

    # Second call is idempotent (no duplicates)
    second_run = ensure_next_year_renewal_tenures(db_session, target_year=2027, user_id=test_user.id)
    assert len(second_run) == 0


def test_marketing_comparison_hydrates_previous_policy_baseline(db_session: Session, test_user: User):
    """Marketing comparison for 2027 tenure displays 2026 previous policy baseline."""
    # Create underwriter
    company = InsuranceCompany(id=new_id(), name="Allianz General Insurance")
    db_session.add(company)
    db_session.flush()

    v = _make_vehicle(db_session, "ABC 1122", model="Honda CR-V")

    # Create 2026 tenure with quotes
    t_2026 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v.id,
        vehicle_no="ABC 1122",
        customer_name="David Lim",
        coverage_start_date=datetime(2026, 9, 20, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 19, 0, 0, 0, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="hit",
        stage="Close - Win",
        won_premium=1450.0,
        winning_company_id=company.id,
        road_tax=120.0,
        runner_fee=20.0,
        ncd_percentage=55.0,
        is_discarded=False,
        is_projected=False,
    )
    db_session.add(t_2026)
    db_session.flush()

    # Add a comparison entry under 2026
    entry_2026 = TenureComparisonEntry(
        id=new_id(),
        tenure_id=t_2026.id,
        company_name="Allianz General Insurance",
        company_id=company.id,
        sum_insured=50000.0,
        valuation_type="market_value",
        motor_premium=1450.0,
        road_tax=120.0,
        runner_fee=20.0,
        total_payable=1590.0,
        towing_limit="Unlimited",
        towing_km="Unlimited",
        agreed_value=False,
        waiver_betterment=True,
        excess=0.0,
        rate_percentage=2.9,
        is_recommended=True,
    )
    db_session.add(entry_2026)
    db_session.commit()

    # Roll forward to 2027
    created = ensure_next_year_renewal_tenures(db_session, target_year=2027, user_id=test_user.id)
    assert len(created) == 1
    t_2027 = created[0]
    assert t_2027.previous_tenure_id == t_2026.id

    # Call get_marketing_comparison on t_2027
    res = get_marketing_comparison(db_session, t_2027.id)
    assert res is not None
    assert len(res["entries"]) == 0  # Empty comparison matrix ready for 2027 quotes!
    assert res["previous_policy"] is not None
    prev = res["previous_policy"]
    assert prev["id"] == t_2026.id
    assert prev["year"] == 2026
    assert prev["insurer"] == "Allianz General Insurance"
    assert prev["sum_insured"] == 50000.0
    assert prev["insurance_premium"] == 1450.0
    assert "20/09/2026" in prev["period"]


def test_api_yoy_stats_and_sync_endpoint(client: TestClient, db_session: Session, test_user: User):
    """API endpoints /stats/yoy and /sync-next-year-renewals surface 2027 renewals."""
    v = _make_vehicle(db_session, "KAA 5566", model="Toyota Corolla Cross")

    t_2026 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v.id,
        vehicle_no="KAA 5566",
        customer_name="Grace Wong",
        coverage_start_date=datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 30, 0, 0, 0, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="hit",
        stage="Close - Win",
        is_discarded=False,
        is_projected=False,
    )
    db_session.add(t_2026)
    db_session.commit()

    # Call GET /api/tenures/stats/yoy BEFORE sync: under unified anchor="all", expiring 2026 policy surfaces in 2027;
    # under anchor="starting", 2027 has 0 starting tenures yet
    res = client.get("/api/tenures/stats/yoy")
    assert res.status_code == 200
    data = res.json()
    years = [y["year"] for y in data["years"]]
    assert "2026" in years
    y27_pre = next((y for y in data["years"] if y["year"] == "2027"), None)
    assert y27_pre is not None and y27_pre["total"] >= 1

    res_start_pre = client.get("/api/tenures/stats/yoy?anchor=starting")
    y27_start_pre = next((y for y in res_start_pre.json()["years"] if y["year"] == "2027"), None)
    assert y27_start_pre is None or y27_start_pre["total"] == 0

    # Call POST /api/tenures/sync-next-year-renewals to explicitly create 2027 renewal
    res_sync = client.post("/api/tenures/sync-next-year-renewals?target_year=2027")
    assert res_sync.status_code == 200
    sync_data = res_sync.json()
    assert sync_data["status"] == "success"
    assert sync_data["target_year"] == 2027

    # After explicit sync, GET /api/tenures/stats/yoy surfaces 2027 with exact parity to GET /api/tenures?year=2027
    res2 = client.get("/api/tenures/stats/yoy")
    assert res2.status_code == 200
    data2 = res2.json()
    years2 = [y["year"] for y in data2["years"]]
    assert "2027" in years2
    assert "2028" not in years2

    y27 = next(y for y in data2["years"] if y["year"] == "2027")
    assert y27["total"] >= 1
    assert y27["cars"] >= 1
    assert y27["active"] >= 1
    assert y27["lost"] == 0

    # Call GET /api/tenures?year=2027 — count matches y27["total"] with zero double counting
    res_list = client.get("/api/tenures?year=2027")
    assert res_list.status_code == 200
    list_data = res_list.json()
    assert list_data["total"] == y27["total"]
    veh_plates = [item["vehicle_no"] for item in list_data["items"]]
    assert veh_plates.count("KAA 5566") == 1


def test_upcoming_renewal_ledger_isolates_quotes_and_records_covernote(
    db_session: Session, client: TestClient, test_user: User
):
    """When viewing 2027 upcoming renewal ledger, prior quotes are isolated and previous cover note is recorded."""
    from app.models.tables import Job

    v = _make_vehicle(db_session, "VAA 8899")
    t_2026 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v.id,
        vehicle_no="VAA 8899",
        customer_name="David Lim",
        coverage_start_date=datetime(2026, 4, 1, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 3, 31, 0, 0, 0, tzinfo=timezone.utc),
        expiry_month="2027-03",
        status="hit",
        stage="Close - Win",
        policy_number="POL-2026-DAVID",
        won_premium=1850.50,
        is_discarded=False,
        is_projected=False,
    )
    db_session.add(t_2026)

    # 1. 2026 Quotation Session with Draft
    uf_q = new_id()
    d_q = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf_q,
        owner_id=test_user.id,
        fields={"total_payable": {"value": 1900.0}},
    )
    s_quote = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf_q,
        draft_id=d_q.id,
        tenure_id=t_2026.id,
        quotation_ref="QT-2026-ALLIANZ",
        detected_company="Allianz",
        coverage_start_date=datetime(2026, 4, 1, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 3, 31, 0, 0, 0, tzinfo=timezone.utc),
        status="active",
        is_tenure_active=True,
        document_type="quotation",
    )
    # 2. 2026 Cover Note Session with Draft
    uf_cn = new_id()
    d_cn = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf_cn,
        owner_id=test_user.id,
        fields={
            "policy_number": {"value": "POL-2026-DAVID"},
            "total_payable": {"value": 1850.50},
        },
    )
    s_cn = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf_cn,
        draft_id=d_cn.id,
        tenure_id=t_2026.id,
        policy_number="POL-2026-DAVID",
        detected_company="Allianz",
        coverage_start_date=datetime(2026, 4, 1, 0, 0, 0, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 3, 31, 0, 0, 0, tzinfo=timezone.utc),
        status="active",
        is_tenure_active=True,
        document_type="covernote",
    )
    t_2026.covernote_session_id = s_cn.id

    # 3. Job associated with extraction
    job = Job(
        id=new_id(),
        owner_id=test_user.id,
        session_id=s_cn.id,
        job_type="extract_pdf",
        idempotency_key="idemp_test_cn_123",
        state="completed",
    )
    db_session.add_all([d_q, s_quote, d_cn, s_cn, job])
    db_session.commit()

    # Automatically create next year renewal tenure for 2027 upon cover note issuance
    t_2027 = create_next_year_renewal_tenure(db_session, t_2026, user_id=test_user.id)
    db_session.commit()
    assert t_2027 is not None

    # Verify job detail endpoint works for both /api/jobs/{id} and /api/uploads/jobs/{id}
    res_j1 = client.get(f"/api/jobs/{job.id}")
    assert res_j1.status_code == 200
    assert res_j1.json()["state"] == "completed"
    assert res_j1.json()["status"] == "completed"

    res_j2 = client.get(f"/api/uploads/jobs/{job.id}")
    assert res_j2.status_code == 200
    assert res_j2.json()["state"] == "completed"

    # Query 2027 ledger
    res_2027 = client.get("/api/tenures?year=2027")
    assert res_2027.status_code == 200
    items = res_2027.json()["items"]
    target_row = next((item for item in items if item["vehicle_no"] == "VAA 8899"), None)
    assert target_row is not None

    # Verification: 2026 quotes must be suppressed/isolated from 2027 upcoming renewal
    assert len(target_row["sourced_quotes"]) == 0
    assert target_row["stage"] == "Quotations"
    assert target_row["status"] == "draft"
    assert target_row["is_covernote_issued"] is False

    # Verification: 2027 renewal ledger is a clean empty ledger awaiting 2027 quotes (no leaked previous year policy)
    assert target_row["covernote_policy"] is None

    # Verification: Calculated renewal period for 2027
    assert target_row["coverage_start_date"].startswith("2027-04-01")
    assert target_row["previous_covernote_policy"] is not None
    assert target_row["previous_covernote_policy"]["policy_number"] == "POL-2026-DAVID"


def test_seal_unseal_and_child_date_sync(
    db_session: Session, client: TestClient, test_user: User
):
    from app.services.insurance_tenure_service import (
        seal_tenure_with_covernote,
        shift_tenure_dates,
        unseal_tenure_covernote,
    )

    v = _make_vehicle(db_session, "SYNC 7788")
    t_root = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v.id,
        vehicle_no="SYNC 7788",
        customer_name="Sync Owner",
        coverage_start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 10, 31, tzinfo=timezone.utc),
        expiry_month="2027-10",
        status="draft",
        stage="Quotations",
    )
    db_session.add(t_root)
    db_session.flush()

    uf = new_id()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf,
        owner_id=test_user.id,
        fields={
            "total_amount": {"value": "1,480.25"},
            "policy_number": {"value": "CN-SYNC-001"},
        },
    )
    cn_sess = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf,
        draft_id=draft.id,
        tenure_id=t_root.id,
        detected_company="Allianz",
        status="active",
        is_tenure_active=True,
        document_type="quotation",
    )
    db_session.add_all([draft, cn_sess])
    db_session.flush()

    child = seal_tenure_with_covernote(
        db_session,
        tenure=t_root,
        session=cn_sess,
        user_id=test_user.id,
        parsed_start=datetime(2026, 11, 12, tzinfo=timezone.utc),
        parsed_end=datetime(2027, 11, 11, tzinfo=timezone.utc),
    )
    assert t_root.stage == "Close - Win"
    assert t_root.status == "hit"
    assert t_root.policy_number == "CN-SYNC-001"
    assert float(t_root.won_premium) == 1480.25
    assert child is not None
    assert child.coverage_start_date.strftime("%Y-%m-%d") == "2027-11-12"
    db_session.commit()

    # Shift parent dates via ledger-fields PATCH -> empty unsealed child follows parent_end + 1
    patch_res = client.patch(
        f"/api/tenures/{t_root.id}/ledger-fields",
        json={
            "coverage_start_date": "2026-12-01",
            "coverage_end_date": "2027-11-30",
        },
    )
    assert patch_res.status_code == 200
    db_session.refresh(child)
    assert child.coverage_start_date.strftime("%Y-%m-%d") == "2027-12-01"
    assert child.coverage_end_date.strftime("%Y-%m-%d") == "2028-11-30"

    # Also verify shift_tenure_dates syncs empty child cleanly
    shift_tenure_dates(
        db_session,
        t_root.id,
        new_start_date="05/12/2026",
        new_end_date="04/12/2027",
        user_id=test_user.id,
        force_past=True,
    )
    db_session.refresh(child)
    assert child.coverage_start_date.strftime("%Y-%m-%d") == "2027-12-05"

    # Unseal clears policy_number + covernote_session_id and removes empty child
    removed = unseal_tenure_covernote(db_session, tenure=t_root, unlink_all=True)
    assert removed is True
    assert t_root.covernote_session_id is None
    assert t_root.policy_number is None
    assert t_root.status == "draft"

