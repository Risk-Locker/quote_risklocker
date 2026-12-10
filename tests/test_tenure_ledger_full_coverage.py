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

    # 1. Vehicle A: Ready comparison (Excess 0 vs 0 -> No/Green, Prem lower -> No/Green, NCD 55 vs 45 -> Yes/Green)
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
            motor_premium=Decimal("1300.00"),
            road_tax=Decimal("0.00"),
            runner_fee=Decimal("20.00"),
            total_payable=Decimal("1320.00"),
            excess=Decimal("500.00"),
            rank=2,
        )
    )

    # 2. Vehicle B: Bad flags across all 3 (Excess 400 vs 400 -> Yes/Red, Prem 1600 vs 1500 -> Yes/Red, NCD 0 vs 55 -> No/Red)
    # Also verify Road Tax + Runner Fee on previous policy do NOT pollute motor_premium comparison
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
            "motor_premium": {"value": "1500.00"},
            "total_amount": {"value": "1700.00"},
            "voluntary_excess": {"value": "400.00"},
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
            motor_premium=Decimal("1600.00"),
            road_tax=Decimal("0.00"),
            runner_fee=Decimal("20.00"),
            total_payable=Decimal("1620.00"),
            excess=Decimal("400.00"),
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
    assert pa_a["excess"] == {"flag": False, "tone": "good", "current": "0.00", "previous": "0.00", "delta": "0.00"}
    assert pa_a["premium"] == {"flag": False, "tone": "good", "current": "1420.00", "previous": "1580.00", "delta": "-160.00"}
    assert pa_a["ncd"] == {"flag": True, "tone": "good", "current": "55", "previous": "45", "delta": "10"}

    pa_b = by_plate["PBB2002"]["policy_analysis"]
    assert pa_b["status"] == "ready"
    assert pa_b["excess"] == {"flag": True, "tone": "bad", "current": "400.00", "previous": "400.00", "delta": "0.00"}
    assert pa_b["premium"] == {"flag": True, "tone": "bad", "current": "1600.00", "previous": "1500.00", "delta": "100.00"}
    assert pa_b["ncd"] == {"flag": False, "tone": "bad", "current": "0", "previous": "55", "delta": "-55"}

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
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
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
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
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

