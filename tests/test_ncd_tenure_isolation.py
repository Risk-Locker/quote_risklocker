"""Tests for strict per-tenure NCD isolation, document-driven resolution, and NCB/NCD extraction."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_PROVIDER", "supabase_postgres")
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:password@db.test.supabase.co:5432/postgres")
os.environ.setdefault("AUTH_HASH_SECRET", "test-auth-hash-secret-that-is-long-enough")
os.environ.setdefault("STORAGE_DRIVER", "supabase")
os.environ.setdefault("SUPABASE_URL", "https://project-ref.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.extraction.candidate_finder import find_candidates
from app.models.tables import (
    Base,
    Batch,
    CustomerAccount,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TrackedVehicle,
    UploadedFile,
    User,
)
from app.services.insurance_tenure_service import seal_tenure_with_covernote
from app.services.marketing_comparison.covernote_sync import sync_and_update_covernote
from app.services.marketing_comparison.ncd_evaluator import (
    resolve_tenure_ncd_from_sessions,
    sync_tenure_ncd_from_documents,
)
from app.services.marketing_comparison_service import (
    get_marketing_comparison,
    update_tenure_fixed_costs,
)
from app.services.tenure_identity_sync_service import sync_tenure_identity_transaction


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _seed_user_company_vehicle(db: Session) -> tuple[User, InsuranceCompany, CustomerAccount, TrackedVehicle]:
    user = User(
        id=str(uuid.uuid4()),
        name="Tester",
        email="tester@risklocker.com",
        password_hash="x",
        role="staff",
        status="active",
    )
    comp = InsuranceCompany(
        id=str(uuid.uuid4()),
        name="QBE Insurance (Malaysia) Berhad",
        slug="qbe",
        status="active",
    )
    cust = CustomerAccount(
        id=str(uuid.uuid4()),
        canonical_name="TEST OWNER SDN BHD",
        id_number="202001012345",
        id_type="brn_new",
    )
    veh = TrackedVehicle(
        id=str(uuid.uuid4()),
        vehicle_no="VJV6336",
        car_brand="Toyota",
        car_model="Hilux",
        engine_cc="2393 CC",
        manufacture_year=2023,
        vehicle_type="Car",
        customer_id=cust.id,
    )
    db.add_all([user, comp, cust, veh])
    db.commit()
    return user, comp, cust, veh


def _make_session_with_draft(
    db: Session,
    *,
    user: User,
    comp: InsuranceCompany,
    cust: CustomerAccount,
    veh: TrackedVehicle,
    tenure: InsuranceTenure,
    doc_type: str,
    ncd_str: str | None,
    filename: str,
    motor_prem: str = "1500.00",
) -> SessionModel:
    batch = Batch(id=str(uuid.uuid4()), owner_id=user.id, name=f"test-batch-{uuid.uuid4().hex[:8]}")
    uf = UploadedFile(
        id=str(uuid.uuid4()),
        batch_id=batch.id,
        owner_id=user.id,
        original_filename=filename,
        storage_path=f"test/{uuid.uuid4()}.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        storage_sha256=uuid.uuid4().hex + uuid.uuid4().hex,
    )
    fields: dict = {
        "customer_name": {"value": cust.canonical_name, "status": "ready"},
        "vehicle_no": {"value": veh.vehicle_no, "status": "ready"},
        "insurance_company": {"value": comp.name, "status": "ready"},
        "sum_insured": {"value": "100000.00", "status": "ready"},
        "premium": {"value": motor_prem, "status": "ready"},
        "total_amount": {"value": motor_prem, "status": "ready"},
    }
    if ncd_str is not None:
        fields["ncd_percent"] = {"value": ncd_str, "detected_value": ncd_str, "status": "ready"}
    draft = QuotationDraft(
        id=str(uuid.uuid4()),
        uploaded_file_id=uf.id,
        owner_id=user.id,
        company_id=comp.id,
        fields=fields,
        display_options={"document_type": doc_type},
    )
    sess = SessionModel(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        detected_company=comp.name,
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        tenure_id=tenure.id,
        document_type=doc_type,
        coverage_start_date=tenure.coverage_start_date,
        coverage_end_date=tenure.coverage_end_date,
        status="active",
        is_tenure_active=True,
    )
    db.add_all([batch, uf, draft, sess])
    db.commit()
    return sess


def test_three_year_chain_isolation_never_mutates_adjacent_years(db_session: Session) -> None:
    user, comp, cust, veh = _seed_user_company_vehicle(db_session)
    chain_id = str(uuid.uuid4())
    t2024 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2024, 1, 22, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 1, 21, tzinfo=timezone.utc),
        expiry_month="2025-01",
        status="hit",
        stage="Close - Win",
        ncd_percentage=Decimal("25.00"),
        ncd_source="covernote",
        tenure_chain_id=chain_id,
    )
    t2025 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2025, 1, 22, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 1, 21, tzinfo=timezone.utc),
        expiry_month="2026-01",
        status="hit",
        stage="Close - Win",
        ncd_percentage=Decimal("30.00"),
        ncd_source="covernote",
        previous_tenure_id=t2024.id,
        tenure_chain_id=chain_id,
    )
    t2026 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 1, 22, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 21, tzinfo=timezone.utc),
        expiry_month="2027-01",
        status="draft",
        stage="Quotations",
        ncd_percentage=Decimal("38.33"),
        ncd_source="quotation",
        previous_tenure_id=t2025.id,
        tenure_chain_id=chain_id,
    )
    db_session.add_all([t2024, t2025, t2026])
    db_session.commit()

    # Edit 2025 NCD manually (even passing legacy current_ncd=55 must be ignored)
    sync_tenure_identity_transaction(
        db_session,
        t2025.id,
        ncd_percentage=0,
        current_ncd=55,
    )
    db_session.commit()
    db_session.refresh(t2024)
    db_session.refresh(t2025)
    db_session.refresh(t2026)

    assert Decimal(str(t2025.ncd_percentage)) == Decimal("0.00")
    assert t2025.ncd_source == "manual"
    assert Decimal(str(t2024.ncd_percentage)) == Decimal("25.00")
    assert Decimal(str(t2026.ncd_percentage)) == Decimal("38.33")
    assert not (t2025.recommended_sum_insured_json or {}).get("current_ncd")


def test_zero_auto_stepping_and_zero_backward_guessing(db_session: Session) -> None:
    user, comp, cust, veh = _seed_user_company_vehicle(db_session)
    chain_id = str(uuid.uuid4())
    t2025 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2025, 1, 22, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 1, 21, tzinfo=timezone.utc),
        expiry_month="2026-01",
        status="hit",
        stage="Close - Win",
        ncd_percentage=Decimal("25.00"),
        ncd_source="covernote",
        tenure_chain_id=chain_id,
    )
    t2026_empty = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 1, 22, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 21, tzinfo=timezone.utc),
        expiry_month="2027-01",
        status="draft",
        stage="Quotations",
        ncd_percentage=None,
        previous_tenure_id=t2025.id,
        tenure_chain_id=chain_id,
    )
    db_session.add_all([t2025, t2026_empty])
    db_session.commit()

    payload_2026 = get_marketing_comparison(db_session, t2026_empty.id, allow_commit=True)
    db_session.refresh(t2026_empty)
    assert t2026_empty.ncd_percentage is None
    assert payload_2026["ncd"]["next"] is None
    assert Decimal(str(payload_2026["ncd"]["current"])) == Decimal("25.00")

    # Also verify opening 2025 with NO prior tenure never fabricates a backward NCD
    veh_solo = TrackedVehicle(
        id=str(uuid.uuid4()),
        customer_id=cust.id,
        vehicle_no="NEW9999",
        chassis_no="CHASSIS-SOLO-9999",
    )
    db_session.add(veh_solo)
    t2025_solo = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh_solo.id,
        customer_id=cust.id,
        vehicle_no="NEW9999",
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
        status="draft",
        stage="Quotations",
        ncd_percentage=Decimal("55.00"),
        ncd_source="quotation",
    )
    db_session.add(t2025_solo)
    db_session.commit()
    payload_solo = get_marketing_comparison(db_session, t2025_solo.id, allow_commit=True)
    assert payload_solo["ncd"]["current"] is None
    assert Decimal(str(payload_solo["ncd"]["next"])) == Decimal("55.00")


def test_quotation_then_covernote_precedence_and_unrelated_edits_preserve_draft(db_session: Session) -> None:
    user, comp, cust, veh = _seed_user_company_vehicle(db_session)
    tenure = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 10, 16, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 10, 15, tzinfo=timezone.utc),
        expiry_month="2027-10",
        status="draft",
        stage="Quotations",
        ncd_percentage=None,
    )
    db_session.add(tenure)
    db_session.commit()

    q_sess = _make_session_with_draft(
        db_session,
        user=user,
        comp=comp,
        cust=cust,
        veh=veh,
        tenure=tenure,
        doc_type="quotation",
        ncd_str="0.00",
        filename="quote_0.pdf",
    )
    sync_tenure_ncd_from_documents(db_session, tenure)
    db_session.commit()
    assert Decimal(str(tenure.ncd_percentage)) == Decimal("0.00")
    assert tenure.ncd_source == "quotation"

    # Seal with Cover Note that has 20% NCD (must override initial 0% quote!)
    cn_sess = _make_session_with_draft(
        db_session,
        user=user,
        comp=comp,
        cust=cust,
        veh=veh,
        tenure=tenure,
        doc_type="covernote",
        ncd_str="20.00",
        filename="cn_20.pdf",
    )
    seal_tenure_with_covernote(
        db_session,
        tenure=tenure,
        session=cn_sess,
        user_id=user.id,
        parsed_start=tenure.coverage_start_date,
        parsed_end=tenure.coverage_end_date,
        policy_number="CN-12345",
        company_id=comp.id,
    )
    db_session.commit()
    db_session.refresh(tenure)
    assert Decimal(str(tenure.ncd_percentage)) == Decimal("20.00")
    assert tenure.ncd_source == "covernote"

    # Unrelated Road Tax / Runner Fee edit must NOT overwrite quote draft's extracted 0.00% or CN draft's 20.00%
    update_tenure_fixed_costs(db_session, tenure.id, road_tax=120.0, runner_fee=20.0)
    db_session.refresh(q_sess.draft)
    db_session.refresh(cn_sess.draft)
    assert q_sess.draft.fields["ncd_percent"]["value"] == "0.00"
    assert q_sess.draft.fields["ncd_percent"]["status"] == "ready"
    assert cn_sess.draft.fields["ncd_percent"]["value"] == "20.00"
    assert cn_sess.draft.fields["ncd_percent"]["status"] == "ready"

    # Manual override + reset back to PDF
    update_tenure_fixed_costs(db_session, tenure.id, road_tax=120.0, runner_fee=20.0, ncd_percentage=25.0)
    db_session.refresh(tenure)
    assert Decimal(str(tenure.ncd_percentage)) == Decimal("25.00")
    assert tenure.ncd_source == "manual"

    update_tenure_fixed_costs(db_session, tenure.id, road_tax=120.0, runner_fee=20.0, reset_ncd_to_pdf=True)
    db_session.refresh(tenure)
    db_session.refresh(cn_sess.draft)
    assert Decimal(str(tenure.ncd_percentage)) == Decimal("20.00")
    assert tenure.ncd_source == "covernote"
    assert Decimal(str(cn_sess.draft.fields["ncd_percent"]["value"])) == Decimal("20.00")
    assert cn_sess.draft.fields["ncd_percent"]["status"] == "ready"

    # Cover note modal patch via sync_and_update_covernote must set ncd_source='manual',
    # update only that covernote draft, and never touch any linked sibling tenure
    sibling_prev = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2025, 10, 16, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 10, 15, tzinfo=timezone.utc),
        expiry_month="2026-10",
        status="active",
        stage="Close",
        ncd_percentage=Decimal("15.00"),
        ncd_source="covernote",
    )
    db_session.add(sibling_prev)
    db_session.commit()
    tenure.previous_tenure_id = sibling_prev.id
    db_session.commit()

    sync_and_update_covernote(db_session, tenure.id, {"ncd_percentage": 45}, user_id=user.id)
    db_session.refresh(tenure)
    db_session.refresh(sibling_prev)
    db_session.refresh(cn_sess.draft)
    db_session.refresh(q_sess.draft)
    assert Decimal(str(tenure.ncd_percentage)) == Decimal("45.00")
    assert tenure.ncd_source == "manual"
    assert Decimal(str(cn_sess.draft.fields["ncd_percent"]["value"])) == Decimal("45.00")
    assert Decimal(str(q_sess.draft.fields["ncd_percent"]["value"])) == Decimal("0.00")
    assert Decimal(str(sibling_prev.ncd_percentage)) == Decimal("15.00")
    assert sibling_prev.ncd_source == "covernote"


def test_cross_quote_conflict_detection(db_session: Session) -> None:
    user, comp, cust, veh = _seed_user_company_vehicle(db_session)
    comp2 = InsuranceCompany(id=str(uuid.uuid4()), name="Takaful Malaysia", slug="stmb", status="active")
    db_session.add(comp2)
    tenure = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 12, 4, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 12, 3, tzinfo=timezone.utc),
        expiry_month="2027-12",
        status="draft",
        stage="Quotations",
    )
    db_session.add(tenure)
    db_session.commit()

    s1 = _make_session_with_draft(
        db_session, user=user, comp=comp, cust=cust, veh=veh, tenure=tenure, doc_type="quotation", ncd_str="25.00", filename="q1.pdf"
    )
    s2 = _make_session_with_draft(
        db_session, user=user, comp=comp2, cust=cust, veh=veh, tenure=tenure, doc_type="quotation", ncd_str="20.00", filename="q2.pdf"
    )
    res = resolve_tenure_ncd_from_sessions(tenure, [s1, s2], db=db_session)
    assert res["ncd_conflict"] is not None
    assert res["ncd_conflict"]["has_conflict"] is True
    assert {Decimal(str(v)) for v in res["ncd_conflict"]["values"]} == {Decimal("20.00"), Decimal("25.00")}


def test_candidate_finder_ncd_and_ncb_regex_rejects_dates_and_toc() -> None:
    c1 = find_candidates("15.00% NCD : Wef :23-11-2026\nPremium 3206.14", [{"page": 1, "text": "15.00% NCD : Wef :23-11-2026"}])
    vals1 = [c.value for c in c1.get("ncd_percent", [])]
    assert "15.00" in vals1
    assert "23" not in vals1

    c2 = find_candidates(
        "Premium / Premium 5,049.50 1,262.38 25.00% NCD / Diskaun Tanpa Tuntutan Wef / Berkuatkuasa dari 13-10-2026",
        [{"page": 1, "text": "25.00% NCD / Diskaun Tanpa Tuntutan Wef / Berkuatkuasa dari 13-10-2026"}],
    )
    vals2 = [c.value for c in c2.get("ncd_percent", [])]
    assert "25.00" in vals2
    assert "13" not in vals2

    c3 = find_candidates(
        "Section C: No Claim Discount 10\n1. No Claim Discount (NCD) 10",
        [{"page": 1, "text": "Section C: No Claim Discount 10\n1. No Claim Discount (NCD) 10"}],
    )
    assert c3.get("ncd_percent", []) == []

    c4 = find_candidates("NCB (38.33%)\nLess: NCB 45%", [{"page": 1, "text": "NCB (38.33%)\nLess: NCB 45%"}])
    vals4 = {c.value for c in c4.get("ncd_percent", [])}
    assert {"38.33", "45"}.issubset(vals4)


def test_arbitrary_decimal_manual_ncd_and_three_slot_payload(db_session: Session) -> None:
    user, comp, cust, veh = _seed_user_company_vehicle(db_session)
    chain_id = str(uuid.uuid4())

    t2024 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2024, 12, 31, tzinfo=timezone.utc),
        expiry_month="2024-12",
        status="active",
        stage="Close - Win",
        ncd_percentage=Decimal("25.00"),
        ncd_source="covernote",
        tenure_chain_id=chain_id,
    )
    db_session.add(t2024)
    db_session.commit()

    t2025 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
        expiry_month="2025-12",
        status="draft",
        stage="Quotations",
        ncd_percentage=None,
        previous_tenure_id=t2024.id,
        tenure_chain_id=chain_id,
    )
    db_session.add(t2025)
    db_session.commit()

    q2025 = _make_session_with_draft(
        db_session,
        user=user,
        comp=comp,
        cust=cust,
        veh=veh,
        tenure=t2025,
        doc_type="quotation",
        ncd_str="30.00",
        filename="quote_2025.pdf",
    )

    t2026 = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no=veh.vehicle_no,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        expiry_month="2026-12",
        status="draft",
        stage="Quotations",
        ncd_percentage=Decimal("38.33"),
        ncd_source="quotation",
        previous_tenure_id=t2025.id,
        tenure_chain_id=chain_id,
    )
    db_session.add(t2026)
    db_session.commit()
    _make_session_with_draft(
        db_session,
        user=user,
        comp=comp,
        cust=cust,
        veh=veh,
        tenure=t2026,
        doc_type="quotation",
        ncd_str="38.33",
        filename="quote_2026.pdf",
    )

    # Save arbitrary decimal manual NCD (12.56%) on 2025 via fixed-costs update
    payload_manual = update_tenure_fixed_costs(db_session, t2025.id, road_tax=100.0, runner_fee=20.0, ncd_percentage=12.56)
    db_session.refresh(t2024)
    db_session.refresh(t2025)
    db_session.refresh(t2026)

    assert Decimal(str(t2025.ncd_percentage)) == Decimal("12.56")
    assert t2025.ncd_source == "manual"
    assert Decimal(str(t2024.ncd_percentage)) == Decimal("25.00")
    assert Decimal(str(t2026.ncd_percentage)) == Decimal("38.33")

    assert Decimal(str(payload_manual["ncd"]["previous"])) == Decimal("25.00")
    assert Decimal(str(payload_manual["ncd"]["current"])) == Decimal("25.00")
    assert Decimal(str(payload_manual["ncd"]["next"])) == Decimal("12.56")
    assert Decimal(str(payload_manual["ncd"]["future"])) == Decimal("38.33")
    assert payload_manual["ncd"]["previous_tenure_id"] == t2024.id
    assert payload_manual["ncd"]["future_tenure_id"] == t2026.id
    assert Decimal(str(payload_manual["ncd"]["pdf_ncd"])) == Decimal("30.00")

    # Reset back to quotation PDF value (30.00%)
    payload_reset = update_tenure_fixed_costs(db_session, t2025.id, road_tax=100.0, runner_fee=20.0, reset_ncd_to_pdf=True)
    db_session.refresh(t2025)
    assert Decimal(str(t2025.ncd_percentage)) == Decimal("30.00")
    assert t2025.ncd_source == "quotation"
    assert Decimal(str(payload_reset["ncd"]["next"])) == Decimal("30.00")
    assert Decimal(str(q2025.draft.fields["ncd_percent"]["value"])) == Decimal("30.00")

    # Also verify arbitrary decimal via sync_and_update_covernote (e.g. 62.75%)
    cn2025 = _make_session_with_draft(
        db_session,
        user=user,
        comp=comp,
        cust=cust,
        veh=veh,
        tenure=t2025,
        doc_type="covernote",
        ncd_str="30.00",
        filename="cn_2025.pdf",
    )
    seal_tenure_with_covernote(
        db_session,
        tenure=t2025,
        session=cn2025,
        user_id=user.id,
        parsed_start=t2025.coverage_start_date,
        parsed_end=t2025.coverage_end_date,
        policy_number="CN-DECIMAL-25",
        company_id=comp.id,
    )
    db_session.commit()
    sync_and_update_covernote(db_session, t2025.id, {"ncd_percentage": 62.75}, user_id=user.id)
    db_session.refresh(t2025)
    assert Decimal(str(t2025.ncd_percentage)) == Decimal("62.75")
    assert t2025.ncd_source == "manual"
