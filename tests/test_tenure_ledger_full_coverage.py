"""Hermetic tests for full tenure month presence, car counts, policy analysis, and multi-field sorting."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.tables import (
    Base,
    Batch,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    StorageStatus,
    Subagent,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.api.routers.tenures import list_tenure_months, get_tenure_yoy_stats, list_tenures
from app.services.insurance_tenure_service import resolve_or_create_tenure


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def test_month_stats_start_and_end_counts(db_session: Session):
    dummy_user = User(id="u1", email="admin@risklocker.local", role="admin")

    # Tenure 1: Starts in May 2027, Ends in May 2028
    resolve_or_create_tenure(
        db_session,
        vehicle_no="VAA 1111",
        customer_name="Customer 1",
        start_date=datetime(2027, 5, 10, tzinfo=timezone.utc),
        end_date=datetime(2028, 5, 9, tzinfo=timezone.utc),
    )
    # Tenure 2: Starts in Jan 2027, Ends in May 2027
    resolve_or_create_tenure(
        db_session,
        vehicle_no="VBB 2222",
        customer_name="Customer 2",
        start_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
    )
    # Tenure 3: Starts in May 2027, Ends in Nov 2027
    resolve_or_create_tenure(
        db_session,
        vehicle_no="VCC 3333",
        customer_name="Customer 3",
        start_date=datetime(2027, 5, 15, tzinfo=timezone.utc),
        end_date=datetime(2027, 11, 14, tzinfo=timezone.utc),
    )
    db_session.commit()

    res = list_tenure_months(anchor="all", show_hidden=False, db=db_session, user=dummy_user)
    months = res["months"]
    may_2027 = next((m for m in months if m["month"] == "2027-05"), None)

    assert may_2027 is not None
    # In May 2027: 2 starting (Customer 1 & 3), 1 ending (Customer 2)
    assert may_2027["start_count"] == 2
    assert may_2027["end_count"] == 1
    assert may_2027["cars"] == 3
    # Unified anchor="all" counts starting + non-duplicated expiring = 3
    assert may_2027["total"] == 3

    res_start = list_tenure_months(anchor="starting", show_hidden=False, db=db_session, user=dummy_user)
    may_start = next(m for m in res_start["months"] if m["month"] == "2027-05")
    assert may_start["total"] == 2

    res_exp = list_tenure_months(anchor="expiring", show_hidden=False, db=db_session, user=dummy_user)
    may_exp = next(m for m in res_exp["months"] if m["month"] == "2027-05")
    assert may_exp["total"] == 1

    # Exact parity with list_tenures for each anchor lens
    assert list_tenures(month="2027-05", anchor="all", db=db_session, user=dummy_user)["total"] == 3
    assert list_tenures(month="2027-05", anchor="starting", db=db_session, user=dummy_user)["total"] == 2
    assert list_tenures(month="2027-05", anchor="expiring", db=db_session, user=dummy_user)["total"] == 1


def test_yoy_stats_car_and_period_counts(db_session: Session):
    dummy_user = User(id="u1", email="admin@risklocker.local", role="admin")

    # 2 tenures on the SAME vehicle in 2027
    resolve_or_create_tenure(
        db_session,
        vehicle_no="CAR 888",
        customer_name="Alice",
        start_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 6, 30, tzinfo=timezone.utc),
    )
    resolve_or_create_tenure(
        db_session,
        vehicle_no="CAR 888",
        customer_name="Alice",
        start_date=datetime(2027, 7, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 12, 31, tzinfo=timezone.utc),
    )
    # 1 tenure on a DIFFERENT vehicle in 2027
    resolve_or_create_tenure(
        db_session,
        vehicle_no="CAR 999",
        customer_name="Bob",
        start_date=datetime(2027, 3, 1, tzinfo=timezone.utc),
        end_date=datetime(2028, 2, 28, tzinfo=timezone.utc),
    )
    db_session.commit()

    stats = get_tenure_yoy_stats(show_hidden=False, db=db_session, user=dummy_user)
    years = stats["years"]
    y2027 = next((y for y in years if y["year"] == "2027"), None)

    assert y2027 is not None
    # 2 total tenures (1 locker per vehicle per calendar year invariant)
    assert y2027["total"] == 2
    # 2 distinct cars (CAR 888, CAR 999)
    assert y2027["cars"] == 2


def _make_quote_session(
    db: Session,
    *,
    owner_id: str,
    tenure_id: str,
    company: str,
    document_type: str = "quotation",
    fields: dict | None = None,
) -> SessionModel:
    batch = Batch(id=new_id(), owner_id=owner_id, name=f"Batch-{new_id()[:6]}")
    db.add(batch)
    db.flush()

    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=owner_id,
        original_filename=f"{company}.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        storage_path=f"uploads/{new_id()}.pdf",
        storage_status=StorageStatus.AVAILABLE.value,
    )
    db.add(uf)
    db.flush()

    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=owner_id,
        fields=fields or {},
    )
    db.add(draft)
    db.flush()

    sess = SessionModel(
        id=new_id(),
        owner_id=owner_id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure_id,
        detected_company=company,
        document_type=document_type,
        is_tenure_active=True,
    )
    db.add(sess)
    db.flush()
    return sess


def test_policy_analysis_rules_and_fallbacks(db_session: Session):
    user = User(id=new_id(), email="pa@risklocker.local", role="admin")
    db_session.add(user)
    db_session.flush()

    # 1. Vehicle A: Excess 0 vs 0 (Nil/Green), Basic Prem lower (Decreased/Green), NCD 55 vs 45 (Increased/Green)
    prev_a = resolve_or_create_tenure(
        db_session,
        vehicle_no="PAA 1001",
        customer_name="Alpha",
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
    )
    prev_a.ncd_percentage = Decimal("45.00")
    prev_cn_a = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=prev_a.id,
        company="Etiqa",
        document_type="covernote",
        fields={
            "basic_premium": {"value": "2800.00"},
            "motor_premium": {"value": "1580.00"},
            "excess_amount": {"value": "0.00"},
            "ncd_percent": {"value": "45"},
        },
    )
    prev_a.covernote_session_id = prev_cn_a.id

    curr_a = resolve_or_create_tenure(
        db_session,
        vehicle_no="PAA 1001",
        customer_name="Alpha",
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )
    curr_a.previous_tenure_id = prev_a.id
    curr_a.ncd_percentage = Decimal("55.00")
    q_a1 = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=curr_a.id,
        company="Allianz",
        fields={"ncd_percent": {"value": "55"}},
    )
    q_a2 = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=curr_a.id,
        company="Zurich",
        fields={"ncd_percent": {"value": "55"}},
    )
    # Zurich is cheaper, but Allianz has manual_rank = 1 -> Allianz MUST be Rank 1
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=curr_a.id,
            session_id=q_a1.id,
            company_name="Allianz",
            basic_premium=Decimal("2500.00"),
            motor_premium=Decimal("1420.00"),
            road_tax=Decimal("90.00"),
            runner_fee=Decimal("20.00"),
            total_payable=Decimal("1530.00"),
            excess=Decimal("0.00"),
            manual_rank=1,
            rank=1,
        )
    )
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=curr_a.id,
            session_id=q_a2.id,
            company_name="Zurich",
            basic_premium=Decimal("2400.00"),
            motor_premium=Decimal("1300.00"),
            road_tax=Decimal("0.00"),
            runner_fee=Decimal("20.00"),
            total_payable=Decimal("1320.00"),
            excess=Decimal("500.00"),
            rank=2,
        )
    )

    # 2. Vehicle B: Bad alerts across all 3 (Excess 200 vs 100 -> Increased/Red, Basic Prem 3200 vs 3000 -> Increased/Red, NCD 0 vs 55 -> Decreased/Red)
    # Also verify Road Tax + Runner Fee + motor_premium on previous policy do NOT pollute Basic Premium comparison
    prev_b = resolve_or_create_tenure(
        db_session,
        vehicle_no="PBB 2002",
        customer_name="Bravo",
        start_date=datetime(2025, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 1, 31, tzinfo=timezone.utc),
    )
    prev_b.ncd_percentage = Decimal("55.00")
    prev_cn_b = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=prev_b.id,
        company="AXA",
        document_type="covernote",
        fields={
            "basic_premium": {"value": "3000.00"},
            "motor_premium": {"value": "1500.00"},
            "total_amount": {"value": "1700.00"},
            "voluntary_excess": {"value": "100.00"},
            "ncd_percent": {"value": "55"},
        },
    )
    prev_b.covernote_session_id = prev_cn_b.id

    curr_b = resolve_or_create_tenure(
        db_session,
        vehicle_no="PBB 2002",
        customer_name="Bravo",
        start_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 31, tzinfo=timezone.utc),
    )
    curr_b.previous_tenure_id = prev_b.id
    curr_b.ncd_percentage = Decimal("0.00")
    q_b1 = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=curr_b.id,
        company="MSIG",
        fields={"ncd_percent": {"value": "0"}},
    )
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=curr_b.id,
            session_id=q_b1.id,
            company_name="MSIG",
            basic_premium=Decimal("3200.00"),
            motor_premium=Decimal("1600.00"),
            road_tax=Decimal("0.00"),
            runner_fee=Decimal("20.00"),
            total_payable=Decimal("1620.00"),
            excess=Decimal("200.00"),
            rank=1,
        )
    )

    # 3. Vehicle C: Previous policy exists, but NO current quotes -> no_quotes
    prev_c = resolve_or_create_tenure(
        db_session,
        vehicle_no="PCC 3003",
        customer_name="Charlie",
        start_date=datetime(2025, 3, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 2, 28, tzinfo=timezone.utc),
    )
    prev_c.won_premium = Decimal("950.00")
    prev_c.ncd_percentage = Decimal("25.00")

    curr_c = resolve_or_create_tenure(
        db_session,
        vehicle_no="PCC 3003",
        customer_name="Charlie",
        start_date=datetime(2026, 3, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 2, 28, tzinfo=timezone.utc),
    )
    curr_c.previous_tenure_id = prev_c.id

    # 4. Vehicle D: No previous policy -> prev_na
    curr_d = resolve_or_create_tenure(
        db_session,
        vehicle_no="PDD 4004",
        customer_name="Delta",
        start_date=datetime(2026, 4, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 3, 31, tzinfo=timezone.utc),
    )
    db_session.commit()

    res = list_tenures(
        year=2026,
        anchor="starting",
        db=db_session,
        user=user,
        page=1,
        page_size=50,
    )
    by_plate = {it["vehicle_no"]: it for it in res["items"]}

    pa_a = by_plate["PAA1001"]["policy_analysis"]
    assert pa_a["status"] == "ready"
    assert pa_a["rank1_company"] == "Allianz"
    assert pa_a["excess"] == {"flag": False, "state": "nil", "label": "Nil", "tone": "good", "current": "0.00", "previous": "0.00", "delta": "0.00"}
    assert pa_a["premium"] == {"flag": False, "state": "decreased", "label": "Decreased", "tone": "good", "current": "2500.00", "previous": "2800.00", "delta": "-300.00"}
    assert pa_a["ncd"] == {"flag": True, "state": "increased", "label": "Increased", "tone": "good", "current": "55", "previous": "45", "delta": "10"}

    pa_b = by_plate["PBB2002"]["policy_analysis"]
    assert pa_b["status"] == "ready"
    assert pa_b["excess"] == {"flag": True, "state": "increased", "label": "Increased", "tone": "bad", "current": "200.00", "previous": "100.00", "delta": "100.00"}
    assert pa_b["premium"] == {"flag": True, "state": "increased", "label": "Increased", "tone": "bad", "current": "3200.00", "previous": "3000.00", "delta": "200.00"}
    assert pa_b["ncd"] == {"flag": False, "state": "decreased", "label": "Decreased", "tone": "bad", "current": "0", "previous": "55", "delta": "-55"}

    assert by_plate["PCC3003"]["policy_analysis"]["status"] == "no_quotes"
    assert by_plate["PDD4004"]["policy_analysis"]["status"] == "prev_na"

    # Server-side sorting for all 3 Policy Analysis sub-columns (Red first on desc, Green first on asc, N/A always last)
    for col in ("analysis_excess", "analysis_premium", "analysis_ncd"):
        desc_plates = [
            it["vehicle_no"]
            for it in list_tenures(year=2026, anchor="starting", sort_by=col, sort_dir="desc", db=db_session, user=user)["items"]
        ]
        assert desc_plates[:2] == ["PBB2002", "PAA1001"]
        assert set(desc_plates[2:]) == {"PCC3003", "PDD4004"}

        asc_plates = [
            it["vehicle_no"]
            for it in list_tenures(year=2026, anchor="starting", sort_by=col, sort_dir="asc", db=db_session, user=user)["items"]
        ]
        assert asc_plates[:2] == ["PAA1001", "PBB2002"]
        assert set(asc_plates[2:]) == {"PCC3003", "PDD4004"}

    # Verify pagination slice respects Policy Analysis sort order across pages
    p1 = list_tenures(year=2026, anchor="starting", sort_by="analysis_premium", sort_dir="desc", page=1, page_size=1, db=db_session, user=user)
    p2 = list_tenures(year=2026, anchor="starting", sort_by="analysis_premium", sort_dir="desc", page=2, page_size=1, db=db_session, user=user)
    assert p1["items"][0]["vehicle_no"] == "PBB2002"
    assert p2["items"][0]["vehicle_no"] == "PAA1001"


def test_ledger_multi_field_sorting_options(db_session: Session):
    staff_a = User(id=new_id(), email="amy@risklocker.local", role="staff")
    staff_b = User(id=new_id(), email="zack@risklocker.local", role="staff")
    db_session.add_all([staff_a, staff_b])

    sub_alpha = Subagent(id=new_id(), name="Alpha Agent")
    comp_allianz = InsuranceCompany(id=new_id(), name="Allianz")
    comp_zurich = InsuranceCompany(id=new_id(), name="Zurich")
    db_session.add_all([sub_alpha, comp_allianz, comp_zurich])
    db_session.flush()

    t1 = resolve_or_create_tenure(
        db_session,
        vehicle_no="ZAA 999",
        customer_name="Charlie",
        start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
    )
    t1.stage = "Issue Policy"
    t1.stage_updated_at = datetime.now(timezone.utc) - timedelta(days=12)
    t1.created_by_id = staff_b.id
    t1.subagent_id = sub_alpha.id
    t1.subagent_mode = "subagent"
    t1.winning_company_id = comp_zurich.id
    t1.tracked_vehicle.car_brand = "Toyota"
    t1.tracked_vehicle.car_model = "Vios"
    t1.tracked_vehicle.manufacture_year = 2020

    t2 = resolve_or_create_tenure(
        db_session,
        vehicle_no="AAA 111",
        customer_name="Alice",
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )
    t2.stage = "Quotations"
    t2.stage_updated_at = datetime.now(timezone.utc) - timedelta(days=2)
    t2.created_by_id = staff_a.id
    t2.subagent_mode = "unassigned"
    t2.tracked_vehicle.car_brand = "Honda"
    t2.tracked_vehicle.car_model = "City"
    t2.tracked_vehicle.manufacture_year = 2023

    t3 = resolve_or_create_tenure(
        db_session,
        vehicle_no="MMM 555",
        customer_name="Bob",
        start_date=datetime(2026, 3, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 2, 28, tzinfo=timezone.utc),
    )
    t3.stage = "Close - Win"
    t3.status = "hit"
    t3.stage_updated_at = datetime.now(timezone.utc) - timedelta(days=5)
    t3.created_by_id = staff_a.id
    t3.subagent_mode = "individual"
    t3.winning_company_id = comp_allianz.id
    t3.won_premium = Decimal("900.00")
    t3.tracked_vehicle.car_brand = "Perodua"
    t3.tracked_vehicle.car_model = "Myvi"
    t3.tracked_vehicle.manufacture_year = 2018

    q_t1_1 = _make_quote_session(db_session, owner_id=staff_a.id, tenure_id=t1.id, company="Zurich")
    q_t1_2 = _make_quote_session(db_session, owner_id=staff_a.id, tenure_id=t1.id, company="Allianz")
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=t1.id,
            session_id=q_t1_1.id,
            company_name="Zurich",
            total_payable=Decimal("2200.00"),
            rank=1,
        )
    )
    _make_quote_session(db_session, owner_id=staff_a.id, tenure_id=t2.id, company="Etiqa")
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=t2.id,
            company_name="Etiqa",
            total_payable=Decimal("1400.00"),
            rank=1,
        )
    )
    db_session.commit()

    def plates(sort_by: str, sort_dir: str) -> list[str]:
        return [
            it["vehicle_no"]
            for it in list_tenures(year=2026, anchor="starting", sort_by=sort_by, sort_dir=sort_dir, db=db_session, user=staff_a)["items"]
        ]

    assert plates("vehicle_no", "asc") == ["AAA111", "MMM555", "ZAA999"]
    assert plates("car_model", "asc") == ["AAA111", "MMM555", "ZAA999"]  # Honda < Perodua < Toyota
    assert plates("manufacture_year", "desc") == ["AAA111", "ZAA999", "MMM555"]  # 2023 > 2020 > 2018
    assert plates("created_by", "asc") == ["AAA111", "MMM555", "ZAA999"]  # amy < zack
    assert plates("subagent_status", "desc") == ["AAA111", "MMM555", "ZAA999"]  # unassigned > individual > assigned
    assert plates("subagent_status", "asc") == ["ZAA999", "MMM555", "AAA111"]  # assigned > individual > unassigned
    assert plates("coverage_end_date", "asc") == ["AAA111", "MMM555", "ZAA999"]
    assert plates("coverage_start_date", "asc") == ["AAA111", "MMM555", "ZAA999"]
    assert plates("policy_status", "asc")[0] == "MMM555"  # Close - Win / hit issued first
    assert plates("stage_order", "asc") == ["AAA111", "MMM555", "ZAA999"]  # Quotations(1) < Close-Win(3) < Issue Policy(4)
    assert plates("days_in_stage", "desc") == ["ZAA999", "MMM555", "AAA111"]  # 12d > 5d > 2d
    assert plates("quote_amount", "asc") == ["MMM555", "AAA111", "ZAA999"]  # 900 < 1400 < 2200
    assert plates("insurer_name", "asc") == ["MMM555", "AAA111", "ZAA999"]  # Allianz < Etiqa < Zurich
    assert plates("quote_count", "desc") == ["ZAA999", "AAA111", "MMM555"]  # 2 > 1 > 0


def test_checked_stage_mark_edit_and_export_auto_advance():
    """Verify Quotations -> Checked -> Material to Client lifecycle, unrestricted editing, and DB persistence."""
    from datetime import date
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user, get_db
    from app.api.routers import insights as insights_router
    from app.api.routers import sessions as sessions_router
    from app.api.routers import tenures as tenures_router
    from app.api.schemas import QuotationActivityCreateRequest
    from app.services.workspace_patch_service import apply_workspace_patch

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()

    staff = User(id=new_id(), email="staff.chk@risklocker.local", password_hash="x", name="Aina", role="staff")
    db.add(staff)
    db.flush()

    t_q = resolve_or_create_tenure(
        db,
        vehicle_no="CHK 1001",
        customer_name="Checked Flow A",
        start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
    )
    t_export = resolve_or_create_tenure(
        db,
        vehicle_no="CHK 2002",
        customer_name="Export Auto Advance",
        start_date=datetime(2026, 6, 2, tzinfo=timezone.utc),
        end_date=datetime(2027, 6, 1, tzinfo=timezone.utc),
    )
    t_issued = resolve_or_create_tenure(
        db,
        vehicle_no="CHK 3003",
        customer_name="Already Issued",
        start_date=datetime(2026, 6, 3, tzinfo=timezone.utc),
        end_date=datetime(2027, 6, 2, tzinfo=timezone.utc),
    )
    t_issued.stage = "Issue Policy"

    q_sess = _make_quote_session(db, owner_id=staff.id, tenure_id=t_q.id, company="Etiqa")
    exp_sess = _make_quote_session(db, owner_id=staff.id, tenure_id=t_export.id, company="Allianz")
    iss_sess = _make_quote_session(db, owner_id=staff.id, tenure_id=t_issued.id, company="Zurich")
    db.commit()

    app = FastAPI()
    app.include_router(sessions_router.router, prefix="/api")
    app.include_router(insights_router.router, prefix="/api")
    app.include_router(tenures_router.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: staff

    with TestClient(app) as client:
        # 1. Mark quotation as Checked via endpoint
        res_mark = client.post(f"/api/sessions/{q_sess.id}/mark-checked")
        assert res_mark.status_code == 200
        body_mark = res_mark.json()
        assert body_mark["stage"] == "Checked"
        assert body_mark["checked_by"] == "Aina"
        assert body_mark["checked_session_id"] == q_sess.id
        assert body_mark["checked_at"] is not None

        # Verify persistence in a fresh SQLAlchemy session
        fresh_db = SessionLocal()
        try:
            persisted = fresh_db.get(InsuranceTenure, t_q.id)
            assert persisted is not None
            assert persisted.stage == "Checked"
            assert persisted.checked_at is not None
            assert persisted.checked_by_id == staff.id
            assert persisted.checked_session_id == q_sess.id
            assert "Checked" in (persisted.stage_history or {})
        finally:
            fresh_db.close()

        # 2. Editing the quotation workspace after Checked remains unrestricted
        patched_ws = apply_workspace_patch(
            db,
            staff,
            q_sess.draft_id,
            base_revision=q_sess.draft.revision,
            operations=[{"op": "scalar_decision", "field": "vehicle_no", "decision": "edit", "value": "CHK1001"}],
        )
        assert patched_ws["revision"] >= 2
        db.refresh(t_q)
        assert t_q.stage == "Checked"

        # 3. Export (png_export / pdf_export) with sent_to_client=True auto-completes Checked + sets Material to Client
        res_exp = client.post(
            f"/api/insights/sessions/{exp_sess.id}/activity",
            json=QuotationActivityCreateRequest(
                action_type="png_export",
                sent_to_client=True,
                summary="Sent quotation to client (PNG)",
            ).model_dump(),
        )
        assert res_exp.status_code == 200
        exp_data = res_exp.json()
        assert exp_data["tenure_stage"] == "Material to Client"
        assert exp_data["tenure_checked_at"] is not None
        assert exp_data["tenure_checked_by"] == "Aina"

        fresh_db2 = SessionLocal()
        try:
            persisted_exp = fresh_db2.get(InsuranceTenure, t_export.id)
            assert persisted_exp is not None
            assert persisted_exp.stage == "Material to Client"
            assert persisted_exp.checked_at is not None
            assert "Checked" in (persisted_exp.stage_history or {})
            assert "Material to Client" in (persisted_exp.stage_history or {})
        finally:
            fresh_db2.close()

        # 4. Export with sent_to_client=True on an already Issue Policy tenure must NEVER regress stage
        res_iss = client.post(
            f"/api/insights/sessions/{iss_sess.id}/activity",
            json=QuotationActivityCreateRequest(
                action_type="pdf_export",
                sent_to_client=True,
                summary="Sent quotation to client (PDF)",
            ).model_dump(),
        )
        assert res_iss.status_code == 200
        db.refresh(t_issued)
        assert t_issued.stage == "Issue Policy"

        # 5. Stage summary, stage filter, and stage_order sorting
        res_sum = client.get("/api/tenures/stage-summary?year=2026&anchor=starting")
        assert res_sum.status_code == 200
        sum_json = res_sum.json()
        assert sum_json["checked"] == 1
        assert sum_json["material_to_client"] == 1
        assert sum_json["issue_policy"] == 1

        res_list = client.get("/api/tenures?year=2026&anchor=starting&stage=Checked")
        assert res_list.status_code == 200
        items = res_list.json()["items"]
        assert len(items) == 1
        assert items[0]["vehicle_no"] == "CHK1001"
        assert items[0]["checked_by_name"] == "Aina"
        assert items[0]["checked_company_name"] == "Etiqa"

        res_sorted = client.get("/api/tenures?year=2026&anchor=starting&sort_by=stage_order&sort_dir=asc")
        assert res_sorted.status_code == 200
        ordered_stages = [row["stage"] for row in res_sorted.json()["items"]]
        assert ordered_stages == ["Checked", "Material to Client", "Issue Policy"]

    db.close()


def test_patch_ledger_fields_full_parity_and_comparison_sync():
    """
    Verify PATCH /api/tenures/{id}/ledger-fields supports full vehicle/financial parity:
    1. Switching vehicle_type ('Car' -> 'Lorry') + capacity unit ('3500 KG') in one request.
    2. Respecting explicit ownership_type='Private' on Lorry (never locking to Company).
    3. Persisting manufacture_year, coverage_type, include_road_tax, include_runner_fee,
       windscreen_target, motor_discount_pct, quotation_discount, ncd_percentage.
    4. Explicit empty string ('') clearing car_brand.
    5. Recomputing non-overridden TenureComparisonEntry Towing ('Not Included'), WOB ('Not Applicable'),
       and discounted total_payable in a fresh DB session.
    """
    from datetime import date
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user
    from app.api.routers import tenures as tenures_router
    from app.db.session import get_db

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    staff = User(id=new_id(), email="ledger-parity@risklocker.local", name="Staff", password_hash="x", role="staff", status="active")
    db.add(staff)
    t = resolve_or_create_tenure(
        db,
        vehicle_no="PARITY101",
        customer_name="Ahmad Razak",
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 12, 31, tzinfo=timezone.utc),
    )
    tv = t.tracked_vehicle
    tv.vehicle_type = "Car"
    tv.ownership_type = "Private"
    tv.car_brand = "Honda"
    tv.car_model = "City"
    tv.manufacture_year = 2024
    tv.engine_cc = "1498 CC"

    ce = TenureComparisonEntry(
        id=new_id(),
        tenure_id=t.id,
        company_name="Etiqa",
        sum_insured=60000.0,
        motor_premium=1000.0,
        road_tax=90.0,
        runner_fee=20.0,
        total_payable=1110.0,
        towing_limit="200 km",
        towing_km="200 km",
        waiver_betterment=True,
        betterment_display="Yes",
        manual_overrides=[],
    )
    db.add(ce)
    db.commit()

    app = FastAPI()
    app.include_router(tenures_router.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: staff

    with TestClient(app) as client:
        res = client.patch(
            f"/api/tenures/{t.id}/ledger-fields",
            json={
                "vehicle_type": "Lorry",
                "ownership_type": "Private",
                "engine_cc": "3500 KG",
                "car_brand": "",
                "car_model": "Isuzu NPR",
                "manufacture_year": 2020,
                "coverage_type": "Comprehensive",
                "road_tax": 450.0,
                "runner_fee": 40.0,
                "include_road_tax": False,
                "include_runner_fee": True,
                "windscreen_target": 1800.0,
                "motor_discount_pct": 10.0,
                "quotation_discount": 0.0,
                "ncd_percentage": 25.0,
            },
        )
        assert res.status_code == 200, res.text

        res_list = client.get("/api/tenures?year=2026&anchor=starting")
        assert res_list.status_code == 200, res_list.text
        row = next(r for r in res_list.json()["items"] if r["id"] == t.id)
        assert row["vehicle_type"] == "Lorry"
        assert row["ownership_type"] == "Private"
        assert row["engine_cc"] == "3500 KG"
        assert row["car_brand"] is None
        assert row["car_model"] == "Isuzu NPR"
        assert row["manufacture_year"] == 2020
        assert row["include_road_tax"] is False
        assert row["include_runner_fee"] is True
        assert float(row["windscreen_target"]) == pytest.approx(1800.0)
        assert float(row["motor_discount_pct"]) == pytest.approx(10.0)

    # Fresh session check for DB persistence + comparison sync
    with SessionLocal() as fresh_db:
        fresh_t = fresh_db.get(InsuranceTenure, t.id)
        fresh_tv = fresh_db.get(TrackedVehicle, tv.id)
        fresh_ce = fresh_db.get(TenureComparisonEntry, ce.id)
        assert fresh_tv is not None and fresh_tv.vehicle_type == "Lorry"
        assert fresh_tv.ownership_type == "Private"
        assert fresh_tv.engine_cc == "3500 KG"
        assert fresh_tv.car_brand is None
        assert fresh_ce is not None
        assert fresh_ce.towing_limit == "Not Included"
        assert fresh_ce.towing_km == "Not Included"
        assert fresh_ce.waiver_betterment is False
        assert fresh_ce.betterment_rate is None
        assert fresh_ce.betterment_display == "Not Applicable"
        # road_tax excluded + 10% off 1000.00 + 40.00 runner fee = 940.00
        assert float(fresh_ce.total_payable) == pytest.approx(940.0)
        assert fresh_t is not None and fresh_t.include_road_tax is False

    db.close()


def test_noise_free_change_log_quote_tasks_auto_hit_and_corporate_channel():
    """Verify noise-free WorkspaceChangeLog, forward-only Quote Assignments, Issue->HIT, and corporate channel."""
    from datetime import date
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user, get_db
    from app.api.routers import comparison as comparison_router, system as system_router, tenures as tenures_router
    from app.core.errors import register_error_handlers

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    admin_user = User(id=new_id(), email="mira@risklocker.local", name="Mira", password_hash="x", role="admin", status="active")
    staff_sabrina = User(id=new_id(), email="sabrina@risklocker.local", name="Sabrina", password_hash="x", role="staff", status="active")
    comp_qbe = InsuranceCompany(id=new_id(), name="QBE Insurance (Malaysia) Berhad", slug="qbe", status="active")
    comp_stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia Am Berhad", slug="stmb", status="active")
    comp_liberty = InsuranceCompany(id=new_id(), name="Liberty General Insurance Berhad", slug="liberty", status="active")
    db.add_all([admin_user, staff_sabrina, comp_qbe, comp_stmb, comp_liberty])
    db.flush()

    # Open future renewal vehicle (Private Car)
    prev_car = resolve_or_create_tenure(
        db,
        vehicle_no="WXY 8888",
        customer_name="Synergy Tech Sdn Bhd",
        start_date=datetime(2025, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 1, 31, tzinfo=timezone.utc),
    )
    open_renewal = resolve_or_create_tenure(
        db,
        vehicle_no="WXY 8888",
        customer_name="Synergy Tech Sdn Bhd",
        start_date=datetime(2027, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2028, 1, 31, tzinfo=timezone.utc),
    )
    open_renewal.previous_tenure_id = prev_car.id
    open_renewal.created_by_id = admin_user.id

    # Closed policy (should NOT receive pending template tasks)
    closed_pol = resolve_or_create_tenure(
        db,
        vehicle_no="WZZ 9999",
        customer_name="Closed Client",
        start_date=datetime(2027, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2028, 1, 31, tzinfo=timezone.utc),
    )
    closed_pol.stage = "Close - Win"
    closed_pol.status = "hit"
    closed_pol.policy_number = "POL-777"

    # Comparison entry & session for change-log testing
    sess_qbe = _make_quote_session(db, owner_id=admin_user.id, tenure_id=open_renewal.id, company="QBE Insurance (Malaysia) Berhad")
    sess_qbe.company_id = comp_qbe.id
    entry_qbe = TenureComparisonEntry(
        id=new_id(),
        tenure_id=open_renewal.id,
        session_id=sess_qbe.id,
        company_id=comp_qbe.id,
        company_name="QBE Insurance (Malaysia) Berhad",
        sum_insured=Decimal("80000.00"),
        motor_premium=Decimal("1200.00"),
        basic_premium=Decimal("2000.00"),
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        total_payable=Decimal("1310.00"),
        excess=Decimal("0.00"),
        rank=1,
    )
    db.add(entry_qbe)
    db.commit()

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(system_router.router, prefix="/api")
    app.include_router(tenures_router.router, prefix="/api")
    app.include_router(comparison_router.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: admin_user

    with TestClient(app) as client:
        # 1. Flip-flop noise cancellation: toggle Road Tax ON -> OFF -> ON results in 0 serious logs & no editor stamped
        r_off = client.post(f"/api/comparison/{open_renewal.id}/toggle-fees", json={"include_road_tax": False})
        assert r_off.status_code == 200, r_off.text
        r_on = client.post(f"/api/comparison/{open_renewal.id}/toggle-fees", json={"include_road_tax": True})
        assert r_on.status_code == 200, r_on.text

        logs_empty = client.get(f"/api/tenures/{open_renewal.id}/change-log")
        assert logs_empty.status_code == 200
        assert logs_empty.json()["items"] == []

        # 2. Real serious edit (excess 0 -> 250) creates clean log with staff name (never email)
        r_ex = client.patch(f"/api/comparison/{open_renewal.id}/entries/{entry_qbe.id}", json={"excess": 250.0, "llp": "Included"})
        assert r_ex.status_code == 200, r_ex.text

        logs_real = client.get(f"/api/tenures/{open_renewal.id}/change-log").json()["items"]
        assert len(logs_real) == 2
        assert all(it["actor_name"] == "Mira" and "@" not in it["actor_name"] for it in logs_real)
        assert {it["field_key"] for it in logs_real} == {"excess", "llp"}

        # 2b. Before any admin template or manual task exists, To Quote shows only already-uploaded quotes (never fake pending tasks)
        r_pre = client.get("/api/tenures?year=2027&anchor=starting")
        assert r_pre.status_code == 200
        pre_by_plate = {it["vehicle_no"]: it for it in r_pre.json()["items"]}
        pre_tasks = pre_by_plate["WXY8888"]["quote_tasks"]["tasks"]
        assert len(pre_tasks) == 1
        assert pre_tasks[0]["compact_name"] == "QBE"
        assert pre_tasks[0]["status"] == "uploaded"
        assert pre_tasks[0]["assigned_user_id"] is None

        # 3. Quote Assignments Settings (insurer staff ownership + Renewal Private Car template)
        r_qa = client.put(
            "/api/settings/quote-assignments",
            json={
                "insurer_assignments": [
                    {"insurance_company_id": comp_qbe.id, "assigned_user_id": admin_user.id},
                    {"insurance_company_id": comp_stmb.id, "assigned_user_id": staff_sabrina.id},
                ],
                "templates": [
                    {
                        "scenario": "renewal",
                        "vehicle_bucket": "private_car",
                        "company_ids": [comp_qbe.id, comp_stmb.id],
                    }
                ],
            },
        )
        assert r_qa.status_code == 200, r_qa.text

        # 4. Ledger serialization includes real names, upload_log, quote_tasks, and pending_staff_id filter
        r_ledger = client.get("/api/tenures?year=2027&anchor=starting")
        assert r_ledger.status_code == 200
        by_plate = {it["vehicle_no"]: it for it in r_ledger.json()["items"]}
        row_open = by_plate["WXY8888"]
        assert row_open["created_by_name"] == "Mira"
        assert row_open["last_edited_by_name"] == "Mira"
        assert row_open["change_log_count"] == 2
        assert len(row_open["upload_log"]) == 1
        assert row_open["upload_log"][0]["short_name"] == "QBE"
        tasks_map = {t["company_id"]: t for t in row_open["quote_tasks"]["tasks"]}
        assert tasks_map[comp_qbe.id]["status"] == "uploaded"
        assert tasks_map[comp_stmb.id]["status"] == "pending"
        assert tasks_map[comp_stmb.id]["assigned_user_name"] == "Sabrina"

        # Closed tenure gets 0 template tasks
        assert by_plate["WZZ9999"]["quote_tasks"]["tasks"] == []

        # Pending staff filter for Sabrina matches WXY8888
        r_sab = client.get(f"/api/tenures?year=2027&anchor=starting&pending_staff_id={staff_sabrina.id}")
        assert [it["vehicle_no"] for it in r_sab.json()["items"]] == ["WXY8888"]

        # 5. Per-tenure add/reassign/skip custom quote task persists in fresh DB session
        r_add = client.post(
            f"/api/tenures/{open_renewal.id}/quote-tasks",
            json={"company_id": comp_liberty.id, "assigned_user_id": admin_user.id},
        )
        assert r_add.status_code == 200
        r_me = client.get("/api/tenures?year=2027&anchor=starting&pending_staff_id=me")
        assert [it["vehicle_no"] for it in r_me.json()["items"]] == ["WXY8888"]

        r_del = client.delete(f"/api/tenures/{open_renewal.id}/quote-tasks/{comp_stmb.id}")
        assert r_del.status_code == 200
        assert any(t["company_id"] == comp_stmb.id and t["status"] == "skipped" for t in r_del.json()["quote_tasks"]["tasks"])

        # 6. 3-Channel corporate assignment + Auto-HIT on Issue Policy + explicit Revert to Issue Policy
        r_corp = client.patch(
            f"/api/tenures/{open_renewal.id}/subagent",
            json={"mode": "corporate", "scope": "tenure"},
        )
        assert r_corp.status_code == 200, r_corp.text
        r_corp_list = client.get("/api/tenures?year=2027&anchor=starting&subagent_filter=corporate")
        assert [it["vehicle_no"] for it in r_corp_list.json()["items"]] == ["WXY8888"]

        r_issue = client.patch(f"/api/tenures/{open_renewal.id}/ledger-fields", json={"stage": "Issue Policy"})
        assert r_issue.status_code == 200
        assert r_issue.json()["stage"] == "Close - Win"

        r_rev = client.patch(f"/api/tenures/{open_renewal.id}/ledger-fields", json={"stage": "Issue Policy", "status": "draft"})
        assert r_rev.status_code == 200
        assert r_rev.json()["stage"] == "Issue Policy"

    db.close()


def test_date_window_special_rules_and_historical_seeding():
    """Verify policy start-date windows, non-overlapping validation, CSH Bakery special rule, and HIT seeding."""
    from datetime import date
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user, get_db
    from app.api.routers import system as system_router, tenures as tenures_router
    from app.core.errors import register_error_handlers
    from app.services.quote_task_service import seed_historical_quote_tasks_from_comparison

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    admin_goh = User(id=new_id(), email="goh@risklocker.local", name="Goh", password_hash="x", role="admin", status="active")
    staff_faridah = User(id=new_id(), email="faridah@risklocker.local", name="Faridah", password_hash="x", role="staff", status="active")
    staff_nina = User(id=new_id(), email="nina@risklocker.local", name="Nina", password_hash="x", role="staff", status="active")

    c_etiqa = InsuranceCompany(id=new_id(), name="Etiqa General Insurance Berhad", slug="etiqa", status="active")
    c_stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia Am Berhad", slug="takaful-malaysia", status="active")
    c_lib = InsuranceCompany(id=new_id(), name="Liberty General Insurance Berhad", slug="liberty", status="active")
    c_qbe = InsuranceCompany(id=new_id(), name="QBE Insurance (Malaysia) Berhad", slug="qbe", status="active")
    c_kurnia = InsuranceCompany(id=new_id(), name="Kurnia Insurans", slug="kurnia", status="active")
    c_amgen = InsuranceCompany(id=new_id(), name="AmGeneral Insurance Berhad", slug="amassurance", status="active")
    db.add_all([admin_goh, staff_faridah, staff_nina, c_etiqa, c_stmb, c_lib, c_qbe, c_kurnia, c_amgen])
    db.flush()

    # 1. Renewal car inside active Dec 2026 - Mar 2027 window
    prev_car = resolve_or_create_tenure(
        db,
        vehicle_no="JAA 1111",
        customer_name="Ali Car",
        start_date=datetime(2026, 1, 15, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 14, tzinfo=timezone.utc),
    )
    ren_car = resolve_or_create_tenure(
        db,
        vehicle_no="JAA 1111",
        customer_name="Ali Car",
        start_date=datetime(2027, 1, 15, tzinfo=timezone.utc),
        end_date=datetime(2028, 1, 14, tzinfo=timezone.utc),
    )
    ren_car.previous_tenure_id = prev_car.id

    # 2. New enquiry inside window (no prior tenure)
    new_car = resolve_or_create_tenure(
        db,
        vehicle_no="JBB 2222",
        customer_name="Bala New",
        start_date=datetime(2027, 2, 10, tzinfo=timezone.utc),
        end_date=datetime(2028, 2, 9, tzinfo=timezone.utc),
    )

    # 3. CSH Bakery commercial lorry vs private car inside window
    csh_lorry = resolve_or_create_tenure(
        db,
        vehicle_no="JQC 826",
        customer_name="CSH BAKERY & CONFECTIONERY SDN BHD",
        start_date=datetime(2027, 1, 20, tzinfo=timezone.utc),
        end_date=datetime(2028, 1, 19, tzinfo=timezone.utc),
    )
    tv_lorry = db.get(TrackedVehicle, csh_lorry.tracked_vehicle_id)
    assert tv_lorry is not None
    tv_lorry.vehicle_type = "Lorry"
    tv_lorry.engine_cc = "3000 KG"

    csh_car = resolve_or_create_tenure(
        db,
        vehicle_no="VR 2168",
        customer_name="CSH BAKERY & CONFECTIONERY SDN BHD",
        start_date=datetime(2027, 1, 20, tzinfo=timezone.utc),
        end_date=datetime(2028, 1, 19, tzinfo=timezone.utc),
    )
    tv_csh_car = db.get(TrackedVehicle, csh_car.tracked_vehicle_id)
    assert tv_csh_car is not None
    tv_csh_car.vehicle_type = "Car"

    # 4. Open renewal OUTSIDE window (April 2027 > March 14, 2027) -> must stay empty
    future_out = resolve_or_create_tenure(
        db,
        vehicle_no="JCC 3333",
        customer_name="Future Client",
        start_date=datetime(2027, 4, 1, tzinfo=timezone.utc),
        end_date=datetime(2028, 3, 31, tzinfo=timezone.utc),
    )

    # 5. Historical HIT deal with AmGen Cover Note uploaded by Faridah + Etiqa comparison quote by Nina
    hist_hit = resolve_or_create_tenure(
        db,
        vehicle_no="JDD 4444",
        customer_name="Done Policy Client",
        start_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 31, tzinfo=timezone.utc),
    )
    hist_hit.status = "hit"
    hist_hit.stage = "Close - Win"
    cn_sess = _make_quote_session(
        db,
        owner_id=staff_faridah.id,
        tenure_id=hist_hit.id,
        company="AmGeneral Insurance Berhad",
        document_type="covernote",
    )
    cn_sess.company_id = c_amgen.id
    hist_hit.covernote_session_id = cn_sess.id
    q_etiqa_sess = _make_quote_session(
        db,
        owner_id=staff_nina.id,
        tenure_id=hist_hit.id,
        company="Etiqa General Insurance Berhad",
    )
    q_etiqa_sess.company_id = c_etiqa.id
    db.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=hist_hit.id,
            session_id=q_etiqa_sess.id,
            company_id=c_etiqa.id,
            company_name="Etiqa General Insurance Berhad",
            total_payable=Decimal("900.00"),
            rank=1,
        )
    )
    db.commit()

    seed_stats = seed_historical_quote_tasks_from_comparison(db)
    assert seed_stats["tasks_seeded"] >= 2

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(system_router.router, prefix="/api")
    app.include_router(tenures_router.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: admin_goh

    with TestClient(app) as client:
        # Reject overlapping active date windows
        r_bad = client.put(
            "/api/settings/quote-assignments",
            json={
                "insurer_assignments": [],
                "windows": [
                    {
                        "name": "W1",
                        "policy_start_from": "2026-12-14",
                        "policy_start_to": "2027-03-14",
                        "is_active": True,
                        "templates": [],
                    },
                    {
                        "name": "W2",
                        "policy_start_from": "2027-03-01",
                        "policy_start_to": "2027-06-01",
                        "is_active": True,
                        "templates": [],
                    },
                ],
                "special_rules": [],
            },
        )
        assert r_bad.status_code == 422

        # Save real date window + special rule + staff ownership
        r_save = client.put(
            "/api/settings/quote-assignments",
            json={
                "insurer_assignments": [
                    {"insurance_company_id": c_amgen.id, "assigned_user_id": staff_faridah.id},
                    {"insurance_company_id": c_etiqa.id, "assigned_user_id": staff_nina.id},
                ],
                "windows": [
                    {
                        "name": "Dec 2026 - Mar 2027",
                        "policy_start_from": "2026-12-14",
                        "policy_start_to": "2027-03-14",
                        "is_active": True,
                        "templates": [
                            {"scenario": "renewal", "vehicle_bucket": "private_car", "company_ids": [c_etiqa.id, c_stmb.id, c_lib.id]},
                            {"scenario": "renewal", "vehicle_bucket": "private_motor", "company_ids": [c_stmb.id, c_lib.id]},
                            {"scenario": "renewal", "vehicle_bucket": "commercial", "company_ids": [c_qbe.id, c_stmb.id, c_lib.id]},
                            {"scenario": "new", "vehicle_bucket": "private_car", "company_ids": [c_stmb.id, c_lib.id]},
                            {"scenario": "new", "vehicle_bucket": "private_motor", "company_ids": [c_stmb.id, c_lib.id]},
                            {"scenario": "new", "vehicle_bucket": "commercial", "company_ids": [c_stmb.id, c_lib.id]},
                        ],
                    }
                ],
                "special_rules": [
                    {
                        "customer_name_pattern": "CSH BAKERY",
                        "scenario": "all",
                        "vehicle_bucket": "commercial",
                        "company_ids": [c_qbe.id, c_kurnia.id],
                        "is_active": True,
                    }
                ],
            },
        )
        assert r_save.status_code == 200, r_save.text

        r_2027 = client.get("/api/tenures?year=2027&anchor=starting")
        assert r_2027.status_code == 200
        by_plate_27 = {it["vehicle_no"]: it for it in r_2027.json()["items"]}

        # Renewal private car -> Etiqa (assigned to Nina), STMB, Liberty
        assert {t["compact_name"] for t in by_plate_27["JAA1111"]["quote_tasks"]["tasks"]} == {"Etiqa", "STMB", "Liberty"}
        etiqa_task = next(t for t in by_plate_27["JAA1111"]["quote_tasks"]["tasks"] if t["compact_name"] == "Etiqa")
        assert etiqa_task["assigned_user_name"] == "Nina"
        assert etiqa_task["status"] == "pending"

        # New enquiry car -> STMB, Liberty only
        assert {t["compact_name"] for t in by_plate_27["JBB2222"]["quote_tasks"]["tasks"]} == {"STMB", "Liberty"}

        # CSH Bakery commercial lorry -> QBE & Kurnia ONLY; CSH car -> standard car template
        assert {t["compact_name"] for t in by_plate_27["JQC826"]["quote_tasks"]["tasks"]} == {"QBE", "Kurnia"}
        assert "Special: CSH BAKERY" in (by_plate_27["JQC826"]["quote_tasks"]["applied_rule_label"] or "")
        assert {t["compact_name"] for t in by_plate_27["VR2168"]["quote_tasks"]["tasks"]} == {"STMB", "Liberty"}

        # Outside window (April 1, 2027) -> empty To Quote
        assert by_plate_27["JCC3333"]["quote_tasks"]["tasks"] == []

        # Historical HIT policy (2026) -> AmGen policy_issued (Faridah) + Etiqa checked (Nina)
        r_2026 = client.get("/api/tenures?year=2026&anchor=starting")
        assert r_2026.status_code == 200
        by_plate_26 = {it["vehicle_no"]: it for it in r_2026.json()["items"]}
        hit_tasks = {t["compact_name"]: t for t in by_plate_26["JDD4444"]["quote_tasks"]["tasks"]}
        assert hit_tasks["AmGen"]["status"] == "policy_issued"
        assert hit_tasks["AmGen"]["policy_issued_by_name"] == "Faridah"
        assert hit_tasks["Etiqa"]["status"] == "checked"
        assert hit_tasks["Etiqa"]["display_actor"] == "Nina"

    db.close()


def test_policy_analysis_uses_persisted_basic_premium_without_loading_ocr_words(db_session: Session):
    """Persisted basic_premium on TenureComparisonEntry avoids querying ExtractionRecord blobs."""
    from sqlalchemy import event
    from app.models.tables import ExtractionRecord
    from app.services.policy_analysis_service import compute_policy_analysis_batch

    user = User(id=new_id(), email="fastanalysis@risklocker.local", role="staff", name="Fast", status="active")
    db_session.add(user)
    db_session.flush()

    prev_t = resolve_or_create_tenure(
        db_session,
        vehicle_no="WAA8811",
        customer_name="Fast Test Co",
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
    )
    curr_t = resolve_or_create_tenure(
        db_session,
        vehicle_no="WAA8811",
        customer_name="Fast Test Co",
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )
    curr_t.previous_tenure_id = prev_t.id

    prev_q = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=prev_t.id,
        company="Etiqa",
        fields={"voluntary_excess": {"value": "100.00"}},
    )
    curr_q = _make_quote_session(
        db_session,
        owner_id=user.id,
        tenure_id=curr_t.id,
        company="Allianz",
        fields={},
    )
    # Attach ExtractionRecord with contradictory OCR words to prove persisted basic_premium wins without touching extraction_records
    db_session.add(
        ExtractionRecord(
            id=new_id(),
            uploaded_file_id=curr_q.uploaded_file_id,
            raw_text="",
            ocr_text="",
            words=[
                {"page": 1, "text": "Basic", "top": 100, "x0": 10, "x1": 50},
                {"page": 1, "text": "9999.99", "top": 100, "x0": 100, "x1": 160},
            ],
        )
    )
    db_session.add_all([
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=prev_t.id,
            session_id=prev_q.id,
            company_name="Etiqa",
            basic_premium=Decimal("2600.00"),
            motor_premium=Decimal("1200.00"),
            total_payable=Decimal("1220.00"),
            excess=Decimal("100.00"),
            rank=1,
        ),
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=curr_t.id,
            session_id=curr_q.id,
            company_name="Allianz",
            basic_premium=Decimal("2400.00"),
            motor_premium=Decimal("1100.00"),
            total_payable=Decimal("1120.00"),
            excess=Decimal("0.00"),
            rank=1,
        ),
    ])
    db_session.commit()
    db_session.expire_all()

    executed_sql: list[str] = []

    def _capture_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        executed_sql.append(statement)

    event.listen(db_session.bind, "before_cursor_execute", _capture_sql)
    try:
        analysis = compute_policy_analysis_batch(db_session, [curr_t])
    finally:
        event.remove(db_session.bind, "before_cursor_execute", _capture_sql)

    assert analysis[curr_t.id]["premium"]["current"] == "2400.00"
    assert analysis[curr_t.id]["premium"]["previous"] == "2600.00"
    assert analysis[curr_t.id]["premium"]["state"] == "decreased"
    assert not any("extraction_records" in sql.lower() for sql in executed_sql)


def test_list_tenures_hydrated_for_analysis_sort_and_pending_staff_and_directory(db_session: Session):
    """Verify analysis sorting, pending_staff_id filtering, full hydration, and lightweight quote directory."""
    from app.models.tables import CustomerAccount, InsurerStaffAssignment, QuoteTaskTemplate, QuoteTemplateWindow
    from app.services.quote_task_service import get_quote_assignment_directory

    staff = User(id=new_id(), email="worker@risklocker.local", role="staff", name="Worker One", status="active")
    comp = InsuranceCompany(id=new_id(), name="Etiqa General Insurance", slug="etiqa", status="active")
    sub = Subagent(id=new_id(), name="Direct Channel Partner")
    cust = CustomerAccount(
        id=new_id(),
        entity_type="corporate",
        id_type="brn_new",
        id_number="202001000123",
        canonical_name="HYDRATED FLEET SDN BHD",
    )
    db_session.add_all([staff, comp, sub, cust])
    db_session.flush()

    db_session.add(
        InsurerStaffAssignment(
            id=new_id(),
            insurance_company_id=comp.id,
            assigned_user_id=staff.id,
        )
    )
    win = QuoteTemplateWindow(
        id=new_id(),
        name="2026 Window",
        policy_start_from=datetime(2026, 1, 1, tzinfo=timezone.utc).date(),
        policy_start_to=datetime(2026, 12, 31, tzinfo=timezone.utc).date(),
        is_active=True,
    )
    db_session.add(win)
    db_session.flush()
    db_session.add(
        QuoteTaskTemplate(
            id=new_id(),
            window_id=win.id,
            scenario="renewal",
            vehicle_bucket="private_car",
            company_ids=[comp.id],
        )
    )

    prev_t = resolve_or_create_tenure(
        db_session,
        vehicle_no="VHY1001",
        customer_name="HYDRATED FLEET SDN BHD",
        start_date=datetime(2025, 4, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 3, 31, tzinfo=timezone.utc),
    )
    curr_t = resolve_or_create_tenure(
        db_session,
        vehicle_no="VHY1001",
        customer_name="HYDRATED FLEET SDN BHD",
        start_date=datetime(2026, 4, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 3, 31, tzinfo=timezone.utc),
    )
    curr_t.previous_tenure_id = prev_t.id
    curr_t.customer_id = cust.id
    curr_t.subagent_id = sub.id
    curr_t.subagent_mode = "subagent"
    curr_t.tracked_vehicle.customer_id = cust.id
    curr_t.tracked_vehicle.car_model = "Proton X70"

    db_session.add_all([
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=prev_t.id,
            company_name="Etiqa",
            basic_premium=Decimal("1800.00"),
            motor_premium=Decimal("900.00"),
            total_payable=Decimal("920.00"),
            excess=Decimal("0.00"),
            rank=1,
        ),
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=curr_t.id,
            company_name="Allianz",
            basic_premium=Decimal("2100.00"),
            motor_premium=Decimal("1000.00"),
            total_payable=Decimal("1020.00"),
            excess=Decimal("0.00"),
            rank=1,
        ),
    ])
    db_session.commit()

    directory = get_quote_assignment_directory(db_session)
    assert any(i["id"] == comp.id and i["assigned_user_id"] == staff.id for i in directory["insurers"])
    assert any(s["id"] == staff.id for s in directory["staff"])

    res_sort = list_tenures(
        year=2026,
        anchor="starting",
        sort_by="analysis_premium",
        sort_dir="desc",
        db=db_session,
        user=staff,
    )
    assert len(res_sort["items"]) == 1
    it_sort = res_sort["items"][0]
    assert it_sort["vehicle_no"] == "VHY1001"
    assert it_sort["subagent"]["subagent_name"] == "Direct Channel Partner"
    assert it_sort["company_vehicles_count"] == 1

    res_pending = list_tenures(
        year=2026,
        anchor="starting",
        pending_staff_id=staff.id,
        sort_by="analysis_premium",
        sort_dir="desc",
        db=db_session,
        user=staff,
    )
    assert len(res_pending["items"]) == 1
    it_pending = res_pending["items"][0]
    assert it_pending["subagent"]["subagent_name"] == "Direct Channel Partner"
    assert it_pending["quote_tasks"]["tasks"][0]["assigned_user_id"] == staff.id


def test_batch2_historical_reassign_quote_task_new_window_and_upload_hook(db_session: Session):
    """Verify historical quote task preservation on reassign, new-win-* rule linking, and post-extraction upload hook."""
    from app.models.tables import CustomerAccount, QuoteSpecialAccountRule, QuoteTemplateWindow, TenureQuoteTask
    from app.services.quote_task_service import (
        mark_tenure_quote_task_uploaded,
        save_quote_assignments_settings,
        upsert_tenure_quote_task,
    )

    admin = User(id=new_id(), email="admin2@risklocker.local", role="admin", name="Admin", status="active")
    staff = User(id=new_id(), email="staff2@risklocker.local", role="staff", name="Faridah", status="active")
    comp_allianz = InsuranceCompany(id=new_id(), name="Allianz General", slug="allianz", status="active")
    comp_etiqa = InsuranceCompany(id=new_id(), name="Etiqa General", slug="etiqa", status="active")
    cust = CustomerAccount(
        id=new_id(),
        entity_type="corporate",
        id_type="brn_new",
        id_number="202001007777",
        canonical_name="TEST WINDOW RULE SDN BHD",
    )
    db_session.add_all([admin, staff, comp_allianz, comp_etiqa, cust])
    db_session.flush()

    # 1. Save new window ("new-win-1") + special rule linking "new-win-1" in one call
    saved_cfg = save_quote_assignments_settings(
        db_session,
        admin,
        {
            "insurer_assignments": [
                {"insurance_company_id": comp_etiqa.id, "assigned_user_id": staff.id},
            ],
            "windows": [
                {
                    "id": "new-win-1",
                    "name": "Q4 Window",
                    "policy_start_from": "2026-10-01",
                    "policy_start_to": "2026-12-31",
                    "is_active": True,
                    "templates": [
                        {"scenario": "new", "vehicle_bucket": "private_car", "company_ids": [comp_etiqa.id]},
                    ],
                }
            ],
            "special_rules": [
                {
                    "id": "new-rule-1",
                    "window_id": "new-win-1",
                    "customer_account_id": cust.id,
                    "customer_name_pattern": "TEST WINDOW RULE SDN BHD",
                    "scenario": "all",
                    "vehicle_bucket": "commercial",
                    "company_ids": [comp_allianz.id],
                    "is_active": True,
                }
            ],
        },
    )
    created_win_id = saved_cfg["windows"][0]["id"]
    assert not created_win_id.startswith("new-win-")
    assert saved_cfg["special_rules"][0]["window_id"] == created_win_id

    # 2. Historical policy_issued / seeded task reassigned -> preserves status="policy_issued" & source="seeded"
    hist_t = resolve_or_create_tenure(
        db_session,
        vehicle_no="WHI9001",
        customer_name="Historical Client",
        start_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 31, tzinfo=timezone.utc),
    )
    cn_sess = _make_quote_session(
        db_session,
        owner_id=admin.id,
        tenure_id=hist_t.id,
        company="Allianz",
        document_type="covernote",
    )
    hist_t.stage = "Close - Win"
    hist_t.status = "hit"
    hist_t.covernote_session_id = cn_sess.id
    hist_t.winning_company_id = comp_allianz.id
    db_session.commit()

    updated_hist = upsert_tenure_quote_task(
        db_session,
        hist_t,
        comp_allianz.id,
        assigned_user_id=staff.id,
    )
    allianz_task = next(t for t in updated_hist["tasks"] if t["company_id"] == comp_allianz.id)
    assert allianz_task["status"] == "policy_issued"
    assert allianz_task["source"] == "seeded"
    assert allianz_task["assigned_user_id"] == staff.id

    db_task = db_session.query(TenureQuoteTask).filter_by(tenure_id=hist_t.id, company_id=comp_allianz.id).one()
    assert (db_task.status, db_task.source) == ("policy_issued", "seeded")

    # 3. Post-extraction upload completion marks pending template task as uploaded, without downgrading checked/policy_issued
    open_t = resolve_or_create_tenure(
        db_session,
        vehicle_no="WOP9002",
        customer_name="Open Template Client",
        start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 10, 31, tzinfo=timezone.utc),
    )
    q_etiqa = _make_quote_session(
        db_session,
        owner_id=staff.id,
        tenure_id=open_t.id,
        company="Etiqa General",
    )
    mark_tenure_quote_task_uploaded(db_session, open_t, q_etiqa)
    db_session.commit()
    et_row = db_session.query(TenureQuoteTask).filter_by(tenure_id=open_t.id, company_id=comp_etiqa.id).one()
    assert et_row.status == "uploaded"
    assert et_row.uploaded_session_id == q_etiqa.id

    et_row.status = "checked"
    db_session.commit()
    mark_tenure_quote_task_uploaded(db_session, open_t, q_etiqa)
    db_session.commit()
    assert et_row.status == "checked"


def test_quote_assignment_rbac_split_staff_vs_admin():
    """Staff cannot read /settings/quote-assignments (403) but can read /tenures/quote-assignment-directory (200)."""
    from datetime import date
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool

    from app.api.deps import current_user, get_db
    from app.api.routers import system as system_router
    from app.api.routers import tenures as tenures_router
    from app.core.errors import register_error_handlers

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    try:
        admin = User(id=new_id(), email="admin_rbac@example.com", role="admin", name="Admin RBAC", status="active")
        staff = User(id=new_id(), email="staff_rbac@example.com", role="staff", name="Staff RBAC", status="active")
        comp = InsuranceCompany(id=new_id(), name="QBE", slug="qbe", status="active")
        db.add_all([admin, staff, comp])
        db.commit()

        active_user = {"u": staff}
        app = FastAPI()
        register_error_handlers(app)
        app.include_router(system_router.router, prefix="/api")
        app.include_router(tenures_router.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: active_user["u"]

        with TestClient(app) as client:
            r_staff_settings = client.get("/api/settings/quote-assignments")
            assert r_staff_settings.status_code == 403

            r_staff_dir = client.get("/api/tenures/quote-assignment-directory")
            assert r_staff_dir.status_code == 200, r_staff_dir.text
            body = r_staff_dir.json()
            assert any(i["name"] == "QBE" for i in body["insurers"])
            assert any(s["name"] == "Staff RBAC" for s in body["staff"])

            active_user["u"] = admin
            r_admin_settings = client.get("/api/settings/quote-assignments")
            assert r_admin_settings.status_code == 200

            # AuditEvent validates non-UUID entity_id to None (PostgreSQL UUID-safe)
            from app.models.tables import AuditEvent

            ev_raw = AuditEvent(entity_type="app_settings", action="test", entity_id="non-uuid-key", details={})
            assert ev_raw.entity_id is None

            r_put = client.put(
                "/api/settings/quote-assignments",
                json={"insurer_assignments": [], "windows": [], "special_rules": []},
            )
            assert r_put.status_code == 200, r_put.text
            latest_ev = db.query(AuditEvent).order_by(AuditEvent.created_at.desc()).first()
            assert latest_ev is not None
            assert latest_ev.entity_id is None
            assert latest_ev.details.get("setting_key") == "quote_assignments"

            # Malformed non-UUID subagent_filter safely returns empty list without PostgreSQL DataError
            r_bad_sub = client.get("/api/tenures?subagent_filter=not-a-uuid")
            assert r_bad_sub.status_code == 200, r_bad_sub.text
            assert r_bad_sub.json()["items"] == []
    finally:
        db.close()


def test_per_quotation_checked_task_override_timeline_sort_and_suggested_comparison_slots():
    """Verify:
    1. Per-quotation Checked rule: uploading quotes leaves status='uploaded'; clicking Mark Checked
       inside ONE quotation workspace only marks that quotation 'checked' (siblings stay 'uploaded');
       updating policy (Cover Note / HIT) auto-checks all uploaded quotes.
    2. To Quote manual assignment override (reassigned PIC AND explicit Unassigned=None) persists across
       fresh DB readbacks and never snaps back to InsurerStaffAssignment default.
    3. Timeline priority sorting (stage_mtc_first, stage_policy_first, stage_checked_first, stage_order)
       and To Quote filtering/sorting (quote_task_status, quote_task_company_id, to_quote_*_first, to_quote_progress).
    4. Outside-window future pending tenures keep quote_tasks.tasks==[] on Ledger while exposing
       guided suggested_tasks for Comparison Workspace empty columns.
    """
    from datetime import date
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool

    from app.api.deps import current_user, get_db
    from app.api.routers import sessions as sessions_router
    from app.api.routers import tenures as tenures_router
    from app.core.errors import register_error_handlers
    from app.models.tables import InsurerStaffAssignment, QuoteTaskTemplate, QuoteTemplateWindow
    from app.services.workspace_snapshot_service import build_workspace_snapshot

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    try:
        nina = User(id=new_id(), email="nina_q2@example.com", role="staff", name="Nina", status="active")
        faridah = User(id=new_id(), email="faridah_q2@example.com", role="staff", name="Faridah", status="active")
        comp_stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia", slug="takaful-malaysia", status="active")
        comp_lib = InsuranceCompany(id=new_id(), name="Liberty Insurance", slug="liberty", status="active")
        comp_etiqa = InsuranceCompany(id=new_id(), name="Etiqa General Takaful", slug="etiqa", status="active")
        db.add_all([nina, faridah, comp_stmb, comp_lib, comp_etiqa])
        db.flush()

        # Default PICs: STMB -> Nina, Liberty -> Faridah
        db.add_all([
            InsurerStaffAssignment(id=new_id(), insurance_company_id=comp_stmb.id, assigned_user_id=nina.id),
            InsurerStaffAssignment(id=new_id(), insurance_company_id=comp_lib.id, assigned_user_id=faridah.id),
        ])
        win = QuoteTemplateWindow(
            id=new_id(),
            name="Jan–Mar 2027",
            policy_start_from=date(2027, 1, 1),
            policy_start_to=date(2027, 3, 31),
            is_active=True,
        )
        db.add(win)
        db.flush()
        db.add_all([
            QuoteTaskTemplate(
                id=new_id(),
                window_id=win.id,
                scenario="new",
                vehicle_bucket="private_car",
                company_ids=[comp_stmb.id, comp_lib.id],
            ),
            QuoteTaskTemplate(
                id=new_id(),
                window_id=win.id,
                scenario="renewal",
                vehicle_bucket="private_car",
                company_ids=[comp_stmb.id, comp_lib.id, comp_etiqa.id],
            ),
        ])

        # Tenure 1: Inside window, 2 uploaded quotes (STMB + Liberty)
        t_open = resolve_or_create_tenure(
            db,
            vehicle_no="QCHK100",
            customer_name="Open Multi Quote",
            start_date=datetime(2027, 2, 1, tzinfo=timezone.utc),
            end_date=datetime(2028, 1, 31, tzinfo=timezone.utc),
        )
        t_open.stage = "Quotations"
        q_stmb = _make_quote_session(db, owner_id=nina.id, tenure_id=t_open.id, company="Syarikat Takaful Malaysia")
        q_lib = _make_quote_session(db, owner_id=faridah.id, tenure_id=t_open.id, company="Liberty Insurance")

        # Tenure 2: MTC stage
        t_mtc = resolve_or_create_tenure(
            db,
            vehicle_no="QMTC200",
            customer_name="MTC Priority",
            start_date=datetime(2027, 2, 2, tzinfo=timezone.utc),
            end_date=datetime(2028, 2, 1, tzinfo=timezone.utc),
        )
        t_mtc.stage = "Material to Client"

        # Tenure 3: Policy Updated / HIT with an unchecked uploaded Etiqa quote -> auto-checked!
        t_hit = resolve_or_create_tenure(
            db,
            vehicle_no="QHIT300",
            customer_name="Policy Issued Auto Check",
            start_date=datetime(2027, 2, 3, tzinfo=timezone.utc),
            end_date=datetime(2028, 2, 2, tzinfo=timezone.utc),
        )
        t_hit.stage = "Close - Win"
        t_hit.status = "hit"
        t_hit.policy_number = "POL-999111"
        q_hit_etiqa = _make_quote_session(db, owner_id=nina.id, tenure_id=t_hit.id, company="Etiqa General Takaful")

        # Tenure 4: Outside window future pending tenure (May 2027) -> tasks==[] on Ledger, suggested_tasks populated
        t_future = resolve_or_create_tenure(
            db,
            vehicle_no="QFUT400",
            customer_name="Future Pending Empty",
            start_date=datetime(2027, 5, 1, tzinfo=timezone.utc),
            end_date=datetime(2028, 4, 30, tzinfo=timezone.utc),
        )
        t_future.stage = "Quotations"
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(sessions_router.router, prefix="/api")
        app.include_router(tenures_router.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: nina

        with TestClient(app) as client:
            # A. Before Mark Checked: both STMB & Liberty are 'uploaded' (NOT done), while QHIT300 Etiqa is auto 'checked'
            r0 = client.get("/api/tenures?year=2027&anchor=starting")
            assert r0.status_code == 200
            by_plate0 = {it["vehicle_no"]: it for it in r0.json()["items"]}
            open_tasks0 = {tk["compact_name"]: tk for tk in by_plate0["QCHK100"]["quote_tasks"]["tasks"]}
            assert open_tasks0["STMB"]["status"] == "uploaded"
            assert open_tasks0["Liberty"]["status"] == "uploaded"
            hit_tasks0 = {tk["compact_name"]: tk for tk in by_plate0["QHIT300"]["quote_tasks"]["tasks"]}
            assert hit_tasks0["Etiqa"]["status"] == "checked"
            assert hit_tasks0["Etiqa"]["auto_checked_by_policy"] is True

            # Snapshots reflect auto-checked for QHIT300 and unchecked for both open quotes
            snap_stmb0 = build_workspace_snapshot(db, nina, q_stmb.id)
            snap_lib0 = build_workspace_snapshot(db, faridah, q_lib.id)
            snap_hit = build_workspace_snapshot(db, nina, q_hit_etiqa.id)
            assert snap_stmb0["is_session_checked"] is False
            assert snap_lib0["is_session_checked"] is False
            assert snap_hit["is_session_checked"] is True
            assert snap_hit["is_auto_checked_by_policy"] is True

            # B. Click Mark Checked inside STMB quotation workspace -> ONLY STMB becomes 'checked'; Liberty stays 'uploaded'
            r_chk = client.post(f"/api/sessions/{q_stmb.id}/mark-checked")
            assert r_chk.status_code == 200, r_chk.text
            assert r_chk.json()["session_checked_at"] is not None

            r1 = client.get("/api/tenures?year=2027&anchor=starting")
            by_plate1 = {it["vehicle_no"]: it for it in r1.json()["items"]}
            open_tasks1 = {tk["compact_name"]: tk for tk in by_plate1["QCHK100"]["quote_tasks"]["tasks"]}
            assert open_tasks1["STMB"]["status"] == "checked"
            assert open_tasks1["STMB"]["pending_phase"] == "pending_mtc"
            assert open_tasks1["STMB"]["is_done"] is False
            assert open_tasks1["Liberty"]["status"] == "uploaded"
            assert open_tasks1["Liberty"]["pending_phase"] == "pending_check"
            assert open_tasks1["Liberty"]["is_done"] is False

            snap_stmb1 = build_workspace_snapshot(db, nina, q_stmb.id)
            snap_lib1 = build_workspace_snapshot(db, faridah, q_lib.id)
            assert snap_stmb1["is_session_checked"] is True
            assert snap_lib1["is_session_checked"] is False

            # C. Reassign STMB PIC to Faridah, then clear Liberty PIC to Unassigned (None) -> verify persistence in fresh DB session
            r_re = client.post(
                f"/api/tenures/{t_open.id}/quote-tasks",
                json={"company_id": comp_stmb.id, "assigned_user_id": faridah.id},
            )
            assert r_re.status_code == 200, r_re.text
            r_clr = client.post(
                f"/api/tenures/{t_open.id}/quote-tasks",
                json={"company_id": comp_lib.id, "assigned_user_id": None},
            )
            assert r_clr.status_code == 200, r_clr.text

            fresh_db = SessionLocal()
            try:
                from app.services.quote_task_service import resolve_quote_tasks_for_tenures_batch
                fresh_t = fresh_db.get(InsuranceTenure, t_open.id)
                assert fresh_t is not None
                resolved_fresh = resolve_quote_tasks_for_tenures_batch(fresh_db, [fresh_t])[t_open.id]
                by_c = {tk["compact_name"]: tk for tk in resolved_fresh["tasks"]}
                assert by_c["STMB"]["assigned_user_id"] == faridah.id
                assert by_c["STMB"]["assigned_user_name"] == "Faridah"
                assert by_c["Liberty"]["assigned_user_id"] is None
                assert by_c["Liberty"]["assigned_user_name"] is None
                assert by_c["Liberty"]["assignment_overridden"] is True
            finally:
                fresh_db.close()

            # D. Timeline priority sorts
            r_mtc = client.get("/api/tenures?year=2027&anchor=starting&sort_by=stage_mtc_first&sort_dir=asc")
            assert r_mtc.status_code == 200
            assert r_mtc.json()["items"][0]["vehicle_no"] == "QMTC200"

            r_pol = client.get("/api/tenures?year=2027&anchor=starting&sort_by=stage_policy_first&sort_dir=asc")
            assert r_pol.status_code == 200
            assert r_pol.json()["items"][0]["vehicle_no"] == "QHIT300"

            r_chk_sort = client.get("/api/tenures?year=2027&anchor=starting&sort_by=stage_checked_first&sort_dir=asc")
            assert r_chk_sort.status_code == 200
            assert r_chk_sort.json()["items"][0]["vehicle_no"] == "QCHK100"

            # E. To Quote filtering (status + insurer) & sorting
            r_qt_up = client.get(
                f"/api/tenures?year=2027&anchor=starting&quote_task_status=uploaded&quote_task_company_id={comp_lib.id}"
            )
            assert r_qt_up.status_code == 200
            assert [it["vehicle_no"] for it in r_qt_up.json()["items"]] == ["QCHK100"]

            r_qt_empty = client.get("/api/tenures?year=2027&anchor=starting&quote_task_status=empty")
            assert r_qt_empty.status_code == 200
            assert "QFUT400" in [it["vehicle_no"] for it in r_qt_empty.json()["items"]]

            r_qt_sort = client.get("/api/tenures?year=2027&anchor=starting&sort_by=to_quote_uploaded_first&sort_dir=asc")
            assert r_qt_sort.status_code == 200
            assert r_qt_sort.json()["items"][0]["vehicle_no"] == "QCHK100"

            # F. Outside-window future pending tenure: tasks==[] on Ledger, suggested_tasks populated for Comparison
            fut_qt = by_plate1["QFUT400"]["quote_tasks"]
            assert fut_qt["tasks"] == []
            assert {tk["compact_name"] for tk in fut_qt["suggested_tasks"]} == {"STMB", "Liberty"}
    finally:
        db.close()


def test_follow_up_client_approved_stages_and_insurer_scoped_to_quote_sort():
    """Verify Follow Up + Client Approved stages, Cover Note lock, and insurer-scoped Pending Top/Bottom sort."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user, get_db
    from app.api.routers import tenures as tenures_router
    from app.core.errors import register_error_handlers
    from app.models.tables import Base as TablesBase, TenureQuoteTask
    from app.services.insurance_tenure_service import mark_tenure_sent_to_client

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TablesBase.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = SessionLocal()
    try:
        nina = User(
            id=new_id(),
            email="nina.fu@example.com",
            name="Nina",
            role="staff",
            status="active",
        )
        comp_stmb = InsuranceCompany(
            id=new_id(),
            name="Syarikat Takaful Malaysia Am Berhad",
            slug="takaful-malaysia",
            status="active",
        )
        comp_lib = InsuranceCompany(
            id=new_id(),
            name="Liberty General Insurance Berhad",
            slug="liberty",
            status="active",
        )
        db.add_all([nina, comp_stmb, comp_lib])
        db.flush()

        # Tenure A: Material to Client -> Follow Up -> Client Approved; STMB=checked, Liberty=pending
        t_a = resolve_or_create_tenure(
            db,
            vehicle_no="FUA100",
            customer_name="Owner FUA100",
            start_date=datetime(2028, 3, 1, tzinfo=timezone.utc),
            end_date=datetime(2029, 2, 28, tzinfo=timezone.utc),
        )
        t_a.stage = "Material to Client"

        # Tenure B: stays Quotations; STMB=pending, Liberty=checked
        t_b = resolve_or_create_tenure(
            db,
            vehicle_no="FUB200",
            customer_name="Owner FUB200",
            start_date=datetime(2028, 3, 2, tzinfo=timezone.utc),
            end_date=datetime(2029, 3, 1, tzinfo=timezone.utc),
        )
        t_b.stage = "Quotations"

        # Tenure C: Cover Note linked (HIT) -> cannot revert to Follow Up or Client Approved
        t_c = resolve_or_create_tenure(
            db,
            vehicle_no="FUC300",
            customer_name="Owner FUC300",
            start_date=datetime(2028, 3, 3, tzinfo=timezone.utc),
            end_date=datetime(2029, 3, 2, tzinfo=timezone.utc),
        )
        cn_sess = _make_quote_session(
            db,
            owner_id=nina.id,
            tenure_id=t_c.id,
            company=comp_stmb.name,
            document_type="covernote",
        )
        t_c.covernote_session_id = cn_sess.id
        t_c.stage = "Close - Win"
        t_c.status = "hit"

        db.add_all([
            TenureQuoteTask(
                id=new_id(),
                tenure_id=t_a.id,
                company_id=comp_stmb.id,
                assigned_user_id=nina.id,
                status="checked",
                source="custom",
                checked_at=datetime.now(timezone.utc),
                checked_by_id=nina.id,
            ),
            TenureQuoteTask(
                id=new_id(),
                tenure_id=t_a.id,
                company_id=comp_lib.id,
                assigned_user_id=nina.id,
                status="pending",
                source="custom",
            ),
            TenureQuoteTask(
                id=new_id(),
                tenure_id=t_b.id,
                company_id=comp_stmb.id,
                assigned_user_id=nina.id,
                status="pending",
                source="custom",
            ),
            TenureQuoteTask(
                id=new_id(),
                tenure_id=t_b.id,
                company_id=comp_lib.id,
                assigned_user_id=nina.id,
                status="checked",
                source="custom",
                checked_at=datetime.now(timezone.utc),
                checked_by_id=nina.id,
            ),
        ])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(tenures_router.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: nina

        with TestClient(app) as client:
            # 1. Advance t_a: Material to Client -> Follow Up -> Client Approved
            r_fu = client.patch(f"/api/tenures/{t_a.id}/ledger-fields", json={"stage": "Follow Up"})
            assert r_fu.status_code == 200, r_fu.text
            assert mark_tenure_sent_to_client(db, db.get(InsuranceTenure, t_a.id), user=nina) is False

            sum_fu = client.get("/api/tenures/stage-summary?year=2028&anchor=starting")
            assert sum_fu.status_code == 200
            assert sum_fu.json()["follow_up"] == 1
            assert sum_fu.json()["client_approved"] == 0

            r_list_fu = client.get("/api/tenures?year=2028&anchor=starting&stage=Follow%20Up")
            assert r_list_fu.status_code == 200
            assert [it["vehicle_no"] for it in r_list_fu.json()["items"]] == ["FUA100"]

            r_sort_fu = client.get(
                "/api/tenures?year=2028&anchor=starting&sort_by=stage_follow_up_first&sort_dir=asc"
            )
            assert r_sort_fu.status_code == 200
            assert r_sort_fu.json()["items"][0]["vehicle_no"] == "FUA100"

            r_app = client.patch(f"/api/tenures/{t_a.id}/ledger-fields", json={"stage": "Client Approved"})
            assert r_app.status_code == 200, r_app.text
            assert mark_tenure_sent_to_client(db, db.get(InsuranceTenure, t_a.id), user=nina) is False

            fresh = SessionLocal()
            try:
                t_a_db = fresh.get(InsuranceTenure, t_a.id)
                assert t_a_db is not None
                assert t_a_db.stage == "Client Approved"
                assert "Follow Up" in (t_a_db.stage_history or {})
                assert "Client Approved" in (t_a_db.stage_history or {})
            finally:
                fresh.close()

            sum_app = client.get("/api/tenures/stage-summary?year=2028&anchor=starting")
            assert sum_app.status_code == 200
            assert sum_app.json()["client_approved"] == 1
            assert sum_app.json()["follow_up"] == 0

            r_sort_app = client.get(
                "/api/tenures?year=2028&anchor=starting&sort_by=stage_approved_first&sort_dir=asc"
            )
            assert r_sort_app.status_code == 200
            assert r_sort_app.json()["items"][0]["vehicle_no"] == "FUA100"

            r_sort_ord = client.get(
                "/api/tenures?year=2028&anchor=starting&sort_by=stage_order&sort_dir=asc"
            )
            assert r_sort_ord.status_code == 200
            assert [it["vehicle_no"] for it in r_sort_ord.json()["items"]] == ["FUB200", "FUA100", "FUC300"]

            # 2. Cover Note pipeline lock blocks reverting into Follow Up or Client Approved
            for blocked_stage in ("Follow Up", "Client Approved"):
                r_blk = client.patch(
                    f"/api/tenures/{t_c.id}/ledger-fields",
                    json={"stage": blocked_stage},
                )
                assert r_blk.status_code == 400

            # 3. Insurer-scoped To Quote Pending Top vs Pending Bottom sort
            # STMB: FUB200=pending, FUA100=checked, FUC300=policy_issued (from Cover Note)
            r_stmb_top = client.get(
                f"/api/tenures?year=2028&anchor=starting&quote_task_company_id={comp_stmb.id}&sort_by=to_quote_pending_first&sort_dir=asc"
            )
            assert r_stmb_top.status_code == 200
            assert [it["vehicle_no"] for it in r_stmb_top.json()["items"]] == ["FUB200", "FUA100", "FUC300"]

            r_stmb_bot = client.get(
                f"/api/tenures?year=2028&anchor=starting&quote_task_company_id={comp_stmb.id}&sort_by=to_quote_pending_first&sort_dir=desc"
            )
            assert r_stmb_bot.status_code == 200
            assert [it["vehicle_no"] for it in r_stmb_bot.json()["items"]] == ["FUC300", "FUA100", "FUB200"]

            # Liberty: FUA100 is pending, FUB200 is checked -> Pending Top puts FUA100 first; Pending Bottom puts FUB200 first
            r_lib_top = client.get(
                f"/api/tenures?year=2028&anchor=starting&quote_task_company_id={comp_lib.id}&sort_by=to_quote_pending_first&sort_dir=asc"
            )
            assert r_lib_top.status_code == 200
            assert [it["vehicle_no"] for it in r_lib_top.json()["items"]] == ["FUA100", "FUB200"]

            r_lib_bot = client.get(
                f"/api/tenures?year=2028&anchor=starting&quote_task_company_id={comp_lib.id}&sort_by=to_quote_pending_first&sort_dir=desc"
            )
            assert r_lib_bot.status_code == 200
            assert [it["vehicle_no"] for it in r_lib_bot.json()["items"]] == ["FUB200", "FUA100"]

            # All Insurers: FUC300 has policy_issued (0 pending), while FUA100/FUB200 each have 1 pending
            r_all_top = client.get(
                "/api/tenures?year=2028&anchor=starting&sort_by=to_quote_pending_first&sort_dir=asc"
            )
            assert r_all_top.status_code == 200
            assert r_all_top.json()["items"][-1]["vehicle_no"] == "FUC300"

            r_all_bot = client.get(
                "/api/tenures?year=2028&anchor=starting&sort_by=to_quote_pending_first&sort_dir=desc"
            )
            assert r_all_bot.status_code == 200
            assert r_all_bot.json()["items"][0]["vehicle_no"] == "FUC300"
    finally:
        db.close()


def test_quote_tasks_five_phase_pending_and_post_upload_reassignment():
    """Verify 5-phase pending semantics (is_done only on HIT) and persistent post-upload staff reassignment."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user, get_db
    from app.api.routers import tenures as tenures_router
    from app.core.errors import register_error_handlers
    from app.models.tables import TenureQuoteTask
    from app.services.quote_task_service import (
        mark_tenure_quote_task_checked,
        resolve_quote_tasks_for_tenures_batch,
    )

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    try:
        uploader = User(id=new_id(), email="uploader@risklocker.local", name="Ali", password_hash="x", role="staff", status="active")
        owner_b = User(id=new_id(), email="ownerb@risklocker.local", name="Siti", password_hash="x", role="staff", status="active")
        comp_qbe = InsuranceCompany(id=new_id(), name="QBE Insurance (Malaysia) Berhad", slug="qbe", status="active")
        comp_stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia Am Berhad", slug="takaful-malaysia", status="active")
        db.add_all([uploader, owner_b, comp_qbe, comp_stmb])
        db.flush()

        t = resolve_or_create_tenure(
            db,
            vehicle_no="PHZ555",
            customer_name="Five Phase Client",
            start_date=datetime(2028, 4, 1, tzinfo=timezone.utc),
            end_date=datetime(2029, 3, 31, tzinfo=timezone.utc),
        )
        t.stage = "Quotations"
        t.status = "draft"

        q_sess = _make_quote_session(
            db,
            owner_id=uploader.id,
            tenure_id=t.id,
            company=comp_qbe.name,
            document_type="quotation",
        )
        q_sess.company_id = comp_qbe.id
        db.add(
            TenureQuoteTask(
                id=new_id(),
                tenure_id=t.id,
                company_id=comp_stmb.id,
                assigned_user_id=uploader.id,
                status="pending",
                source="custom",
            )
        )
        db.commit()

        # Phase 1 & 2: Pending Upload vs Pending Check (never is_done!)
        res_1 = resolve_quote_tasks_for_tenures_batch(db, [t])[t.id]["tasks"]
        by_c = {item["company_id"]: item for item in res_1}
        assert by_c[comp_stmb.id]["pending_phase"] == "pending_upload"
        assert by_c[comp_stmb.id]["is_done"] is False
        assert by_c[comp_qbe.id]["pending_phase"] == "pending_check"
        assert by_c[comp_qbe.id]["uploaded_by_name"] == "Ali"
        assert by_c[comp_qbe.id]["is_done"] is False

        # Reassign post-upload task from Ali (uploader) to Siti (proceed owner) via API
        app = FastAPI()
        register_error_handlers(app)
        app.include_router(tenures_router.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: uploader

        with TestClient(app) as client:
            r_patch = client.patch(
                f"/api/tenures/{t.id}/quote-tasks/{comp_qbe.id}",
                json={"assigned_user_id": owner_b.id, "update_assigned_user": True},
            )
            assert r_patch.status_code == 200, r_patch.text
            patched_qbe = next(x for x in r_patch.json()["quote_tasks"]["tasks"] if x["company_id"] == comp_qbe.id)
            assert patched_qbe["assigned_user_id"] == owner_b.id
            assert patched_qbe["assigned_user_name"] == "Siti"
            assert patched_qbe["uploaded_by_name"] == "Ali"
            assert patched_qbe["assignment_overridden"] is True

        # Marking quote checked in Workspace MUST keep assigned_user_id == Siti and transition to pending_mtc (still NOT is_done)
        mark_tenure_quote_task_checked(db, t, q_sess, user=uploader)
        db.commit()
        res_2 = resolve_quote_tasks_for_tenures_batch(db, [t])[t.id]["tasks"]
        qbe_2 = next(x for x in res_2 if x["company_id"] == comp_qbe.id)
        assert qbe_2["assigned_user_name"] == "Siti"
        assert qbe_2["pending_phase"] == "pending_mtc"
        assert qbe_2["is_done"] is False

        # Material to Client / Follow Up -> pending_followup
        t.stage = "Material to Client"
        res_3 = resolve_quote_tasks_for_tenures_batch(db, [t])[t.id]["tasks"]
        qbe_3 = next(x for x in res_3 if x["company_id"] == comp_qbe.id)
        assert qbe_3["pending_phase"] == "pending_followup"
        assert qbe_3["is_done"] is False

        # Reverted Cover Note attached at Issue Policy (status="draft") -> pending_policy (still NOT is_done!)
        cn_sess = _make_quote_session(
            db,
            owner_id=uploader.id,
            tenure_id=t.id,
            company=comp_qbe.name,
            document_type="covernote",
        )
        cn_sess.company_id = comp_qbe.id
        t.covernote_session_id = cn_sess.id
        t.stage = "Issue Policy"
        t.status = "draft"
        db.commit()
        res_4 = resolve_quote_tasks_for_tenures_batch(db, [t])[t.id]["tasks"]
        qbe_4 = next(x for x in res_4 if x["company_id"] == comp_qbe.id)
        assert qbe_4["pending_phase"] == "pending_policy"
        assert qbe_4["is_done"] is False

        # Final HIT (Close - Win / hit) -> Policy Issued / done!
        t.stage = "Close - Win"
        t.status = "hit"
        db.commit()
        res_5 = resolve_quote_tasks_for_tenures_batch(db, [t])[t.id]["tasks"]
        qbe_5 = next(x for x in res_5 if x["company_id"] == comp_qbe.id)
        assert qbe_5["status"] == "policy_issued"
        assert qbe_5["pending_phase"] == "done"
        assert qbe_5["is_done"] is True
    finally:
        db.close()


def test_quote_task_auto_assign_uploader_handover_and_settings_sync():
    """Verify auto-assign on upload/unlisted/manual/assign-ledger, handover indicator, and live Settings sync."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.pool import StaticPool
    from app.api.deps import current_user, get_db
    from app.api.routers import (
        comparison as comparison_router,
        sessions as sessions_router,
        system as system_router,
        tenures as tenures_router,
    )
    from app.core.errors import register_error_handlers
    from app.models.tables import InsurerStaffAssignment, TenureQuoteTask
    from app.services.quote_task_service import (
        mark_tenure_quote_task_checked,
        mark_tenure_quote_task_uploaded,
        resolve_quote_tasks_for_tenures_batch,
    )

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    try:
        admin_user = User(id=new_id(), email="admin@risklocker.local", name="Admin", password_hash="x", role="admin", status="active")
        sabrina = User(id=new_id(), email="sabrina@risklocker.local", name="Sabrina", password_hash="x", role="staff", status="active")
        staff_b = User(id=new_id(), email="staffb@risklocker.local", name="Staff B", password_hash="x", role="staff", status="active")
        nina = User(id=new_id(), email="nina@risklocker.local", name="Nina", password_hash="x", role="staff", status="active")
        staff_a = User(id=new_id(), email="staffa@risklocker.local", name="Staff A", password_hash="x", role="staff", status="active")

        c_stmb = InsuranceCompany(id=new_id(), name="Syarikat Takaful Malaysia Am Berhad", slug="takaful-malaysia", status="active")
        c_lib = InsuranceCompany(id=new_id(), name="Liberty General Insurance Berhad", slug="liberty", status="active")
        c_etiqa = InsuranceCompany(id=new_id(), name="Etiqa General Insurance Berhad", slug="etiqa", status="active")
        c_tune = InsuranceCompany(id=new_id(), name="Tune Insurance Malaysia Berhad", slug="tune", status="active")
        c_allianz = InsuranceCompany(id=new_id(), name="Allianz General Insurance Company (Malaysia) Berhad", slug="allianz", status="active")
        db.add_all([admin_user, sabrina, staff_b, nina, staff_a, c_stmb, c_lib, c_etiqa, c_tune, c_allianz])
        db.flush()

        def _make_open_car(plate: str, start_dt: datetime, *, closed: bool = False) -> InsuranceTenure:
            prev = resolve_or_create_tenure(
                db,
                vehicle_no=plate,
                customer_name=f"Owner {plate}",
                start_date=datetime(start_dt.year - 1, start_dt.month, start_dt.day, tzinfo=timezone.utc),
                end_date=start_dt - timedelta(days=1),
            )
            cur = resolve_or_create_tenure(
                db,
                vehicle_no=plate,
                customer_name=f"Owner {plate}",
                start_date=start_dt,
                end_date=datetime(start_dt.year + 1, start_dt.month, start_dt.day, tzinfo=timezone.utc) - timedelta(days=1),
            )
            cur.previous_tenure_id = prev.id
            cur.stage = "Close - Win" if closed else "Quotations"
            cur.status = "hit" if closed else "draft"
            return cur

        t_other_upload = _make_open_car("WAA101", datetime(2027, 1, 15, tzinfo=timezone.utc))
        t_sabrina_checked = _make_open_car("WBB202", datetime(2027, 1, 20, tzinfo=timezone.utc))
        t_untouched = _make_open_car("WCC303", datetime(2027, 2, 10, tzinfo=timezone.utc))
        t_closed = _make_open_car("WDD404", datetime(2027, 2, 12, tzinfo=timezone.utc), closed=True)
        t_april_open = _make_open_car("WEE505", datetime(2027, 4, 15, tzinfo=timezone.utc))
        t_april_early_tune = _make_open_car("WFF606", datetime(2027, 4, 20, tzinfo=timezone.utc))
        t_april_closed = _make_open_car("WGG707", datetime(2027, 4, 25, tzinfo=timezone.utc), closed=True)
        t_assign_ledger = _make_open_car("WHH808", datetime(2027, 2, 18, tzinfo=timezone.utc))
        db.commit()

        active_actor = admin_user
        app = FastAPI()
        register_error_handlers(app)
        app.include_router(system_router.router, prefix="/api")
        app.include_router(tenures_router.router, prefix="/api")
        app.include_router(comparison_router.router, prefix="/api")
        app.include_router(sessions_router.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: active_actor

        def _base_window_slots() -> list[dict]:
            return [
                {"scenario": "renewal", "vehicle_bucket": "private_car", "company_ids": [c_stmb.id, c_lib.id, c_etiqa.id]},
                {"scenario": "renewal", "vehicle_bucket": "private_motor", "company_ids": [c_stmb.id, c_lib.id]},
                {"scenario": "renewal", "vehicle_bucket": "commercial", "company_ids": [c_stmb.id, c_lib.id]},
                {"scenario": "new", "vehicle_bucket": "private_car", "company_ids": [c_stmb.id, c_lib.id]},
                {"scenario": "new", "vehicle_bucket": "private_motor", "company_ids": [c_stmb.id, c_lib.id]},
                {"scenario": "new", "vehicle_bucket": "commercial", "company_ids": [c_stmb.id, c_lib.id]},
            ]

        with TestClient(app) as client:
            r_init = client.put(
                "/api/settings/quote-assignments",
                json={
                    "insurer_assignments": [
                        {"insurance_company_id": c_stmb.id, "assigned_user_id": sabrina.id},
                        {"insurance_company_id": c_lib.id, "assigned_user_id": staff_a.id},
                        {"insurance_company_id": c_etiqa.id, "assigned_user_id": staff_a.id},
                    ],
                    "windows": [
                        {
                            "id": "win-1",
                            "name": "Dec 2026 - Mar 2027",
                            "policy_start_from": "2026-12-14",
                            "policy_start_to": "2027-03-14",
                            "is_active": True,
                            "templates": _base_window_slots(),
                        }
                    ],
                    "special_rules": [],
                },
            )
            assert r_init.status_code == 200, r_init.text
            win_id = r_init.json()["windows"][0]["id"]

            # 1. Staff B uploads STMB for t_other_upload -> auto-assigned to Staff B, global default stays Sabrina
            sess_b_stmb = _make_quote_session(db, owner_id=staff_b.id, tenure_id=t_other_upload.id, company=c_stmb.name)
            sess_b_stmb.company_id = c_stmb.id
            db.flush()
            mark_tenure_quote_task_uploaded(db, t_other_upload, sess_b_stmb)
            db.commit()

            with SessionLocal() as fresh:
                stmb_assign = fresh.scalar(
                    select(InsurerStaffAssignment).where(InsurerStaffAssignment.insurance_company_id == c_stmb.id)
                )
                assert stmb_assign is not None and stmb_assign.assigned_user_id == sabrina.id
                res_other = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_other_upload.id)])[t_other_upload.id]["tasks"]
                by_c_other = {x["company_id"]: x for x in res_other}
                assert by_c_other[c_stmb.id]["assigned_user_id"] == staff_b.id
                assert by_c_other[c_stmb.id]["assigned_user_name"] == "Staff B"
                assert by_c_other[c_stmb.id]["reassigned_after_upload"] is False
                # Sibling untouched open ledger still defaults to Sabrina
                res_unt = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_untouched.id)])[t_untouched.id]["tasks"]
                assert next(x for x in res_unt if x["company_id"] == c_stmb.id)["assigned_user_name"] == "Sabrina"

            # 2. Staff B uploads unlisted Tune on t_other_upload -> Tune auto-added as custom & assigned to Staff B
            sess_b_tune = _make_quote_session(db, owner_id=staff_b.id, tenure_id=t_other_upload.id, company=c_tune.name)
            sess_b_tune.company_id = c_tune.id
            db.flush()
            mark_tenure_quote_task_uploaded(db, t_other_upload, sess_b_tune)
            db.commit()

            with SessionLocal() as fresh:
                res_tune = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_other_upload.id)])[t_other_upload.id]["tasks"]
                tune_item = next(x for x in res_tune if x["company_id"] == c_tune.id)
                assert tune_item["source"] == "custom"
                assert tune_item["status"] == "uploaded"
                assert tune_item["assigned_user_id"] == staff_b.id
                assert tune_item["assigned_user_name"] == "Staff B"

            # 3. Manual handover midway on Tune: Staff B -> Staff A; Re-detect keeps Staff A & shows handover indicator
            r_handover = client.patch(
                f"/api/tenures/{t_other_upload.id}/quote-tasks/{c_tune.id}",
                json={"assigned_user_id": staff_a.id, "update_assigned_user": True},
            )
            assert r_handover.status_code == 200, r_handover.text
            tune_ho = next(x for x in r_handover.json()["quote_tasks"]["tasks"] if x["company_id"] == c_tune.id)
            assert tune_ho["assigned_user_id"] == staff_a.id
            assert tune_ho["uploaded_by_id"] == staff_b.id
            assert tune_ho["reassigned_after_upload"] is True

            # Re-detect same session MUST preserve manual handover to Staff A
            mark_tenure_quote_task_uploaded(db, t_other_upload, sess_b_tune)
            db.commit()
            res_after_redetect = resolve_quote_tasks_for_tenures_batch(db, [t_other_upload])[t_other_upload.id]["tasks"]
            assert next(x for x in res_after_redetect if x["company_id"] == c_tune.id)["assigned_user_id"] == staff_a.id

            # Prepare t_sabrina_checked (Sabrina uploaded & checked STMB -> not overridden),
            # t_untouched Liberty uploaded (so removing Liberty later preserves uploaded Liberty),
            # t_closed STMB uploaded by Sabrina + policy issued (must NEVER change on Settings update),
            # t_april_early_tune Tune uploaded by Staff B before window extension.
            sess_sab = _make_quote_session(db, owner_id=sabrina.id, tenure_id=t_sabrina_checked.id, company=c_stmb.name)
            sess_sab.company_id = c_stmb.id
            mark_tenure_quote_task_uploaded(db, t_sabrina_checked, sess_sab)
            mark_tenure_quote_task_checked(db, t_sabrina_checked, sess_sab, user=sabrina)

            sess_lib_up = _make_quote_session(db, owner_id=staff_a.id, tenure_id=t_other_upload.id, company=c_lib.name)
            sess_lib_up.company_id = c_lib.id
            mark_tenure_quote_task_uploaded(db, t_other_upload, sess_lib_up)

            # Skip Allianz on t_untouched before Allianz is added in Settings to verify skipped stays skipped
            r_skip_allianz = client.post(
                f"/api/tenures/{t_untouched.id}/quote-tasks",
                json={"company_id": c_allianz.id, "status": "skipped"},
            )
            assert r_skip_allianz.status_code == 200

            db.add(
                TenureQuoteTask(
                    id=new_id(),
                    tenure_id=t_closed.id,
                    company_id=c_stmb.id,
                    assigned_user_id=sabrina.id,
                    assignment_overridden=False,
                    status="policy_issued",
                    source="template",
                )
            )
            sess_apr_tune = _make_quote_session(db, owner_id=staff_b.id, tenure_id=t_april_early_tune.id, company=c_tune.name)
            sess_apr_tune.company_id = c_tune.id
            mark_tenure_quote_task_uploaded(db, t_april_early_tune, sess_apr_tune)
            db.commit()

            # 4+5+6+7. Settings update:
            # - STMB staff: Sabrina -> Nina
            # - Window extended: Dec 2026 - Mar 2027 -> Dec 2026 - May 2027
            # - Window private_car: remove Liberty, add Allianz -> [STMB, Etiqa, Allianz]
            updated_slots = _base_window_slots()
            updated_slots[0] = {
                "scenario": "renewal",
                "vehicle_bucket": "private_car",
                "company_ids": [c_stmb.id, c_etiqa.id, c_allianz.id],
            }
            r_upd = client.put(
                "/api/settings/quote-assignments",
                json={
                    "insurer_assignments": [
                        {"insurance_company_id": c_stmb.id, "assigned_user_id": nina.id},
                        {"insurance_company_id": c_lib.id, "assigned_user_id": staff_a.id},
                        {"insurance_company_id": c_etiqa.id, "assigned_user_id": staff_a.id},
                        {"insurance_company_id": c_allianz.id, "assigned_user_id": nina.id},
                    ],
                    "windows": [
                        {
                            "id": win_id,
                            "name": "Dec 2026 - May 2027",
                            "policy_start_from": "2026-12-14",
                            "policy_start_to": "2027-05-31",
                            "is_active": True,
                            "templates": updated_slots,
                        }
                    ],
                    "special_rules": [],
                },
            )
            assert r_upd.status_code == 200, r_upd.text
            sync_sum = r_upd.json()["sync_summary"]
            assert sync_sum["reassigned_tasks"] >= 2  # t_sabrina_checked STMB + t_untouched STMB
            assert sync_sum["removed_empty_tasks"] >= 2  # t_sabrina_checked Liberty + t_untouched Liberty

            with SessionLocal() as fresh:
                # 4a: t_sabrina_checked STMB moved Sabrina -> Nina with handover indicator
                res_sc = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_sabrina_checked.id)])[t_sabrina_checked.id]["tasks"]
                sc_by_c = {x["company_id"]: x for x in res_sc}
                assert sc_by_c[c_stmb.id]["assigned_user_id"] == nina.id
                assert sc_by_c[c_stmb.id]["uploaded_by_id"] == sabrina.id
                assert sc_by_c[c_stmb.id]["reassigned_after_upload"] is True
                assert c_lib.id not in sc_by_c  # untouched empty Liberty removed
                assert c_allianz.id in sc_by_c and sc_by_c[c_allianz.id]["assigned_user_id"] == nina.id

                # 4b: t_other_upload STMB stays Staff B, Tune stays Staff A, uploaded Liberty stays intact, Allianz added
                res_ou = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_other_upload.id)])[t_other_upload.id]["tasks"]
                ou_by_c = {x["company_id"]: x for x in res_ou}
                assert ou_by_c[c_stmb.id]["assigned_user_id"] == staff_b.id
                assert ou_by_c[c_tune.id]["assigned_user_id"] == staff_a.id
                assert c_lib.id in ou_by_c and ou_by_c[c_lib.id]["status"] == "uploaded"
                assert c_allianz.id in ou_by_c

                # 5: t_untouched respects skipped Allianz, updates STMB to Nina, removes empty Liberty
                res_un = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_untouched.id)])[t_untouched.id]["tasks"]
                un_by_c = {x["company_id"]: x for x in res_un}
                assert un_by_c[c_stmb.id]["assigned_user_id"] == nina.id
                assert un_by_c[c_allianz.id]["status"] == "skipped"
                assert c_lib.id not in un_by_c

                # 4c: Policy Issued closed ledger stays frozen on Sabrina
                closed_row = fresh.scalar(
                    select(TenureQuoteTask).where(
                        TenureQuoteTask.tenure_id == t_closed.id,
                        TenureQuoteTask.company_id == c_stmb.id,
                    )
                )
                assert closed_row is not None and closed_row.assigned_user_id == sabrina.id

                # 7: Extended window Dec -> May fills April open ledgers (preserving early Tune) & leaves April closed empty
                res_apr_open = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_april_open.id)])[t_april_open.id]["tasks"]
                assert {x["company_id"] for x in res_apr_open} == {c_stmb.id, c_etiqa.id, c_allianz.id}

                res_apr_tune = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_april_early_tune.id)])[t_april_early_tune.id]["tasks"]
                apr_tune_by_c = {x["company_id"]: x for x in res_apr_tune}
                assert set(apr_tune_by_c.keys()) == {c_tune.id, c_stmb.id, c_etiqa.id, c_allianz.id}
                assert apr_tune_by_c[c_tune.id]["assigned_user_id"] == staff_b.id

                res_apr_closed = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_april_closed.id)])[t_april_closed.id]["tasks"]
                assert res_apr_closed == []

            # 8. Assign Ledger & Manual Comparison Entry both auto-assign to actor
            unlinked_sess = _make_quote_session(db, owner_id=staff_b.id, tenure_id=None, company=c_etiqa.name)
            unlinked_sess.company_id = c_etiqa.id
            db.commit()

            r_al = client.post(
                f"/api/sessions/{unlinked_sess.id}/assign-ledger",
                json={"mode": "existing", "tenure_id": t_assign_ledger.id},
            )
            assert r_al.status_code == 200, r_al.text

            active_actor = staff_b
            r_manual = client.post(
                f"/api/comparison/{t_assign_ledger.id}/entry",
                json={
                    "company_name": c_tune.name,
                    "sum_insured": 50000.0,
                    "motor_premium": 1200.0,
                    "is_manual": True,
                },
            )
            assert r_manual.status_code == 200, r_manual.text

            with SessionLocal() as fresh:
                res_al = resolve_quote_tasks_for_tenures_batch(fresh, [fresh.get(InsuranceTenure, t_assign_ledger.id)])[t_assign_ledger.id]["tasks"]
                al_by_c = {x["company_id"]: x for x in res_al}
                assert al_by_c[c_etiqa.id]["status"] == "uploaded"
                assert al_by_c[c_etiqa.id]["assigned_user_id"] == staff_b.id
                assert al_by_c[c_tune.id]["status"] == "uploaded"
                assert al_by_c[c_tune.id]["assigned_user_id"] == staff_b.id
    finally:
        db.close()


def test_ledger_insurer_sum_insured_column_and_sorting(db_session: Session):
    """Verify per-insurer Sum Insured SSOT hydration, formatting, TPO, Cover Note, and sorting."""
    dummy_user = User(id=new_id(), email="si@risklocker.local", role="admin")
    c_allianz = InsuranceCompany(id=new_id(), name="Allianz General Insurance Company (Malaysia) Berhad", slug="allianz")
    c_etiqa = InsuranceCompany(id=new_id(), name="Etiqa General Takaful Berhad", slug="etiqa")
    c_qbe = InsuranceCompany(id=new_id(), name="QBE Insurance (Malaysia) Berhad", slug="qbe")
    c_zurich = InsuranceCompany(id=new_id(), name="Zurich General Insurance Malaysia Berhad", slug="zurich")
    db_session.add_all([dummy_user, c_allianz, c_etiqa, c_qbe, c_zurich])
    db_session.flush()

    start_dt = datetime(2027, 6, 1, tzinfo=timezone.utc)
    end_dt = datetime(2028, 5, 31, tzinfo=timezone.utc)

    # 1. Multi-insurer quotation tenure + manual fast-quote comparison entry (session_id=None) + deduplication
    t_multi = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1001",
        customer_name="Multi Insurer Client",
        start_date=start_dt,
        end_date=end_dt,
    )
    t_multi.winning_company_id = c_allianz.id
    s_allianz = _make_quote_session(
        db_session,
        owner_id=dummy_user.id,
        tenure_id=t_multi.id,
        company=c_allianz.name,
        fields={"sum_insured": {"value": "85000.00"}, "total_amount": {"value": "1400.00"}},
    )
    s_allianz.draft.company_id = c_allianz.id
    s_etiqa = _make_quote_session(
        db_session,
        owner_id=dummy_user.id,
        tenure_id=t_multi.id,
        company=c_etiqa.name,
        fields={"sum_insured": {"value": "82500.50"}, "total_amount": {"value": "1450.00"}},
    )
    s_etiqa.draft.company_id = c_etiqa.id
    db_session.add_all([
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=t_multi.id,
            session_id=s_allianz.id,
            company_id=c_allianz.id,
            company_name=c_allianz.name,
            sum_insured=85000.00,
            valuation_type="agreed_value",
            agreed_value=True,
            total_payable=1400.00,
            rank=1,
            is_recommended=True,
        ),
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=t_multi.id,
            session_id=s_etiqa.id,
            company_id=c_etiqa.id,
            company_name=c_etiqa.name,
            sum_insured=82500.50,
            valuation_type="market_value",
            agreed_value=False,
            total_payable=1450.00,
            rank=2,
        ),
        # Manual fast-quote comparison entry without a session
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=t_multi.id,
            session_id=None,
            company_id=c_qbe.id,
            company_name=c_qbe.name,
            sum_insured=80000.00,
            valuation_type="market_value",
            agreed_value=False,
            total_payable=1500.00,
            rank=3,
            is_manual=True,
        ),
    ])

    # 2. Draft-only quotation with "RM 65,000.00" currency prefix and market_value
    t_draft_only = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1002",
        customer_name="Draft Only Client",
        start_date=start_dt,
        end_date=end_dt,
    )
    s_draft = _make_quote_session(
        db_session,
        owner_id=dummy_user.id,
        tenure_id=t_draft_only.id,
        company=c_zurich.name,
        fields={
            "sum_insured": {"value": "RM 65,000.00"},
            "valuation_type": {"value": "market_value"},
            "total_amount": {"value": "1100.00"},
        },
    )
    s_draft.draft.company_id = c_zurich.id

    # 3. Issued covernote policy + Hit-without-covernote falling back to winning comparison entry
    t_covernote = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1003",
        customer_name="Covernote Client",
        start_date=start_dt,
        end_date=end_dt,
    )
    s_cn = _make_quote_session(
        db_session,
        owner_id=dummy_user.id,
        tenure_id=t_covernote.id,
        company=c_allianz.name,
        document_type="covernote",
        fields={
            "sum_insured": {"value": "120000.00"},
            "valuation_type": {"value": "agreed_value"},
            "total_amount": {"value": "2300.00"},
        },
    )
    s_cn.policy_number = "POL-CN-999"
    s_cn.draft.company_id = c_allianz.id
    t_covernote.covernote_session_id = s_cn.id
    t_covernote.winning_company_id = c_allianz.id
    t_covernote.stage = "Close - Win"
    t_covernote.status = "hit"

    t_hit_no_cn = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1004",
        customer_name="Hit No Covernote Client",
        start_date=start_dt,
        end_date=end_dt,
    )
    t_hit_no_cn.winning_company_id = c_qbe.id
    t_hit_no_cn.stage = "Close - Win"
    t_hit_no_cn.status = "hit"
    t_hit_no_cn.won_premium = 980.00
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=t_hit_no_cn.id,
            session_id=None,
            company_id=c_qbe.id,
            company_name=c_qbe.name,
            sum_insured=42000.00,
            valuation_type="market_value",
            total_payable=980.00,
            rank=1,
            is_recommended=True,
        )
    )

    # 4. Third Party Only (TPO) policy
    t_tpo = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1005",
        customer_name="TPO Client",
        start_date=start_dt,
        end_date=end_dt,
    )
    t_tpo.coverage_type = "Third Party"
    s_tpo = _make_quote_session(
        db_session,
        owner_id=dummy_user.id,
        tenure_id=t_tpo.id,
        company=c_etiqa.name,
        fields={"coverage_type": {"value": "Third Party Only"}, "total_amount": {"value": "350.00"}},
    )
    s_tpo.draft.company_id = c_etiqa.id

    # 5. Upcoming renewal with no current quotes -> exposes previous_covernote_policy.sum_insured_display
    t_prev = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1006",
        customer_name="Prev Policy Client",
        start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
    )
    s_prev_cn = _make_quote_session(
        db_session,
        owner_id=dummy_user.id,
        tenure_id=t_prev.id,
        company=c_allianz.name,
        document_type="covernote",
        fields={"sum_insured": {"value": "95000.00"}, "total_amount": {"value": "1950.00"}},
    )
    s_prev_cn.policy_number = "POL-PREV-1006"
    s_prev_cn.draft.company_id = c_allianz.id
    t_prev.covernote_session_id = s_prev_cn.id
    t_prev.winning_company_id = c_allianz.id
    t_prev.stage = "Close - Win"
    t_prev.status = "hit"

    t_next = resolve_or_create_tenure(
        db_session,
        vehicle_no="VSI 1006",
        customer_name="Prev Policy Client",
        start_date=start_dt,
        end_date=end_dt,
    )
    t_next.previous_tenure_id = t_prev.id

    db_session.commit()

    res = list_tenures(
        year="2027",
        anchor="starting",
        page_size=50,
        db=db_session,
        user=dummy_user,
    )
    by_id = {item["id"]: item for item in res["items"]}

    # Multi-insurer assertions (exact Decimal formatting, AV/MV, and manual entry without dupes)
    multi_items = by_id[t_multi.id]["insurer_sum_insured"]
    assert len(multi_items) == 3
    assert [x["company_id"] for x in multi_items] == [c_allianz.id, c_etiqa.id, c_qbe.id]
    assert multi_items[0]["sum_insured"] == "85000.00"
    assert multi_items[0]["sum_insured_display"] == "85,000"
    assert multi_items[0]["valuation_type"] == "agreed_value"
    assert multi_items[0]["is_winner"] is True
    assert multi_items[1]["sum_insured"] == "82500.50"
    assert multi_items[1]["sum_insured_display"] == "82,500.50"
    assert multi_items[1]["valuation_type"] == "market_value"
    assert multi_items[2]["source"] == "comparison"
    assert multi_items[2]["session_id"] is None
    assert multi_items[2]["sum_insured_display"] == "80,000"

    # Draft-only currency prefix normalization ("RM 65,000.00" -> "65,000" without double RM)
    draft_items = by_id[t_draft_only.id]["insurer_sum_insured"]
    assert len(draft_items) == 1
    assert draft_items[0]["sum_insured"] == "65000.00"
    assert draft_items[0]["sum_insured_display"] == "65,000"
    assert draft_items[0]["valuation_type"] == "market_value"

    # Issued covernote policy appears as is_policy=True with formatted sum_insured_display
    cn_items = by_id[t_covernote.id]["insurer_sum_insured"]
    assert len(cn_items) == 1
    assert cn_items[0]["is_policy"] is True
    assert cn_items[0]["sum_insured_display"] == "120,000"
    assert cn_items[0]["valuation_type"] == "agreed_value"
    assert by_id[t_covernote.id]["covernote_policy"]["sum_insured_display"] == "120,000"

    # Hit without covernote session falls back to winning comparison entry cleanly
    hit_items = by_id[t_hit_no_cn.id]["insurer_sum_insured"]
    assert [x["is_policy"] for x in hit_items] == [False, True]
    assert hit_items[1]["sum_insured_display"] == "42,000"
    assert by_id[t_hit_no_cn.id]["covernote_policy"]["sum_insured_display"] == "42,000"

    # Third Party Only (TPO)
    tpo_items = by_id[t_tpo.id]["insurer_sum_insured"]
    assert len(tpo_items) == 1
    assert tpo_items[0]["is_tpo"] is True
    assert tpo_items[0]["valuation_type"] == "not_applicable"
    assert tpo_items[0]["sum_insured"] is None
    assert tpo_items[0]["sum_insured_display"] is None

    # Previous policy fallback when upcoming renewal has no current quotes
    assert by_id[t_next.id]["insurer_sum_insured"] == []
    assert by_id[t_next.id]["previous_covernote_policy"]["sum_insured_display"] == "95,000"

    # Sorting by sum_insured: desc (highest first, nulls last) and asc (lowest first, nulls last)
    res_desc = list_tenures(
        year="2027",
        anchor="starting",
        sort_by="sum_insured",
        sort_dir="desc",
        page_size=50,
        db=db_session,
        user=dummy_user,
    )
    desc_ids = [item["id"] for item in res_desc["items"]]
    assert desc_ids.index(t_multi.id) < desc_ids.index(t_hit_no_cn.id)
    assert desc_ids.index(t_hit_no_cn.id) < desc_ids.index(t_tpo.id)

    res_asc = list_tenures(
        year="2027",
        anchor="starting",
        sort_by="sum_insured",
        sort_dir="asc",
        page_size=50,
        db=db_session,
        user=dummy_user,
    )
    asc_ids = [item["id"] for item in res_asc["items"]]
    assert asc_ids.index(t_hit_no_cn.id) < asc_ids.index(t_multi.id)
    assert asc_ids.index(t_multi.id) < asc_ids.index(t_tpo.id)






