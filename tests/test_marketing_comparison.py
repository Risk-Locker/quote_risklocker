"""Hermetic unit tests for marketing_comparison_service."""

from datetime import datetime, timezone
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
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.marketing_comparison_service import (
    delete_comparison_entry,
    format_whatsapp_teaser,
    get_marketing_comparison,
    save_comparison_entry,
    select_winner_and_generate_draft,
    update_tenure_fixed_costs,
)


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


def _seed_tenure_with_sessions(db: Session):
    owner = User(
        id=new_id(),
        email="broker@risklocker.local",
        name="Eugene Lee",
        password_hash="mock",
        role="staff",
    )
    db.add(owner)

    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="JWK9488",
        car_brand="Perodua",
        car_model="Aruz 1.5 AV",
        engine_cc="1496 CC",
    )
    db.add(vehicle)

    # Current tenure (2026-2027)
    tenure_2026 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="JWK9488",
        customer_name="TEY SIOK BEE",
        coverage_start_date=datetime(2026, 9, 8, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 7, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="sourced",
        road_tax=70.0,
        runner_fee=50.0,
        windscreen_target=1700.0,
        ncd_percentage=55.0,
    )
    db.add(tenure_2026)

    # Previous tenure (2025-2026)
    qbe_comp = InsuranceCompany(id=new_id(), name="QBE Insurance", slug="qbe")
    db.add(qbe_comp)

    tenure_2025 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="JWK9488",
        customer_name="TEY SIOK BEE",
        coverage_start_date=datetime(2025, 9, 8, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 9, 7, tzinfo=timezone.utc),
        expiry_month="2026-09",
        status="hit",
        winning_company_id=qbe_comp.id,
        winning_quotation_ref="RL-2025-QBE-01",
        won_premium=943.87,
    )
    db.add(tenure_2025)

    # Sourced session 1: Etiqa
    file_id_1 = new_id()
    draft_1 = QuotationDraft(
        id=new_id(),
        uploaded_file_id=file_id_1,
        owner_id=owner.id,
        fields={
            "sum_insured": "56000.00",
            "basic_premium": "1110.40",
            "agreed_value": False,
            "towing_limit": "Unlimited",
            "waiver_of_betterment": False,
            "excess": 0.0,
        },
    )
    session_1 = SessionModel(
        id=new_id(),
        owner_id=owner.id,
        uploaded_file_id=file_id_1,
        draft_id=draft_1.id,
        tenure_id=tenure_2026.id,
        detected_company="Etiqa Insurance",
        tenure_version=1,
        is_tenure_active=True,
    )
    db.add_all([draft_1, session_1])

    # Sourced session 2: STMB
    file_id_2 = new_id()
    draft_2 = QuotationDraft(
        id=new_id(),
        uploaded_file_id=file_id_2,
        owner_id=owner.id,
        fields={
            "sum_insured": "57000.00",
            "basic_premium": "1064.10",
            "agreed_value": True,
            "towing_limit": "Unlimited",
            "waiver_of_betterment": True,
            "excess": 0.0,
        },
    )
    session_2 = SessionModel(
        id=new_id(),
        owner_id=owner.id,
        uploaded_file_id=file_id_2,
        draft_id=draft_2.id,
        tenure_id=tenure_2026.id,
        detected_company="STMB Insurance",
        tenure_version=1,
        is_tenure_active=True,
    )
    db.add_all([draft_2, session_2])

    db.commit()
    return tenure_2026, session_1, session_2, owner


def test_get_marketing_comparison_auto_hydration(db_session: Session):
    tenure, s1, s2, _ = _seed_tenure_with_sessions(db_session)

    res = get_marketing_comparison(db_session, tenure.id)

    # Check tenure metadata & fixed costs
    assert res["tenure"]["vehicle_no"] == "JWK9488"
    assert res["tenure"]["customer_name"] == "TEY SIOK BEE"
    assert res["tenure"]["fixed_costs_total"] == 120.0  # 70 road tax + 50 runner fee

    # Check auto-hydrated entries
    entries = res["entries"]
    assert len(entries) == 2

    etiqa = next(e for e in entries if "Etiqa" in e["company_name"])
    assert etiqa["sum_insured"] == Decimal("56000.00")
    assert etiqa["motor_premium"] == Decimal("1110.40")
    assert etiqa["total_payable"] == Decimal("1110.40") + Decimal("120.00")  # 1230.40
    assert etiqa["agreed_value"] is False
    assert etiqa["waiver_betterment"] is False
    assert round(etiqa["rate_percentage"], 2) == Decimal("1.98")

    stmb = next(e for e in entries if "STMB" in e["company_name"])
    assert stmb["sum_insured"] == Decimal("57000.00")
    assert stmb["motor_premium"] == Decimal("1064.10")
    assert stmb["total_payable"] == Decimal("1064.10") + Decimal("120.00")  # 1184.10
    assert stmb["agreed_value"] is True
    assert stmb["waiver_betterment"] is True
    assert round(stmb["rate_percentage"], 2) == Decimal("1.87")

    # Check previous policy linkage (2025 tenure)
    prev = res["previous_policy"]
    assert prev is not None
    assert prev["year"] == 2025
    assert prev["insurance_premium"] == Decimal("943.87")
    assert prev["insurer"] == "QBE Insurance"


def test_update_tenure_fixed_costs(db_session: Session):
    tenure, _, _, _ = _seed_tenure_with_sessions(db_session)

    # Initial auto-hydration
    get_marketing_comparison(db_session, tenure.id)

    # Update road tax to 100, runner fee to 60 (total fixed = 160)
    res = update_tenure_fixed_costs(db_session, tenure.id, road_tax=100.0, runner_fee=60.0)

    assert res["tenure"]["road_tax"] == Decimal("100.00")
    assert res["tenure"]["runner_fee"] == Decimal("60.00")
    assert res["tenure"]["fixed_costs_total"] == Decimal("160.00")

    # Ensure all entries have updated total payable
    for e in res["entries"]:
        assert e["total_payable"] == e["motor_premium"] + Decimal("160.00")


def test_update_tenure_coverage_dates(db_session: Session):
    tenure, s1, s2, _ = _seed_tenure_with_sessions(db_session)

    res = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=70.0,
        runner_fee=50.0,
        coverage_start_date="2026-11-01",
        coverage_end_date="2027-10-31",
    )

    assert res["tenure"]["coverage_period_formatted"] == "01/11/2026 - 31/10/2027"
    assert tenure.coverage_start_date.strftime("%Y-%m-%d") == "2026-11-01"
    assert tenure.coverage_end_date.strftime("%Y-%m-%d") == "2027-10-31"
    assert tenure.expiry_month == "2027-10"

    # Verify dates propagated to linked sessions and drafts
    db_session.refresh(s1)
    db_session.refresh(s2)
    assert s1.coverage_start_date is not None and s1.coverage_start_date.strftime("%Y-%m-%d") == "2026-11-01"
    assert s1.coverage_end_date is not None and s1.coverage_end_date.strftime("%Y-%m-%d") == "2027-10-31"
    assert s1.draft.fields["coverage_start_date"].startswith("2026-11-01")
    assert s1.draft.fields["coverage_end_date"].startswith("2027-10-31")



def test_save_and_delete_comparison_entry(db_session: Session):
    tenure, _, _, _ = _seed_tenure_with_sessions(db_session)

    # Initial auto-hydration from sessions
    get_marketing_comparison(db_session, tenure.id)

    # Add a manual quote for QBE Insurance
    manual_payload = {
        "company_name": "QBE Insurance",
        "sum_insured": 57000.0,
        "valuation_type": "agreed_value",
        "motor_premium": 1104.75,
        "towing_limit": "Unlimited",
        "agreed_value": True,
        "waiver_betterment": True,
        "excess": 0.0,
        "is_recommended": True,
        "is_manual": True,
    }

    res = save_comparison_entry(db_session, tenure.id, manual_payload)
    assert len(res["entries"]) == 3

    qbe = next(e for e in res["entries"] if "QBE" in e["company_name"])
    assert qbe["sum_insured"] == Decimal("57000.00")
    assert qbe["total_payable"] == Decimal("1104.75") + Decimal("120.00")  # 1224.75 matching Excel!
    assert qbe["is_recommended"] is True

    # Delete the QBE entry
    res_del = delete_comparison_entry(db_session, tenure.id, qbe["id"])
    assert len(res_del["entries"]) == 2
    assert not any("QBE" in e["company_name"] for e in res_del["entries"])


def test_select_winner_and_generate_draft(db_session: Session):
    tenure, s1, s2, user = _seed_tenure_with_sessions(db_session)

    res = get_marketing_comparison(db_session, tenure.id)
    stmb_entry = next(e for e in res["entries"] if "STMB" in e["company_name"])

    win_res = select_winner_and_generate_draft(db_session, tenure.id, stmb_entry["id"], user.id)

    assert win_res["status"] == "success"
    assert win_res["winning_company"] == "STMB Insurance"
    assert win_res["total_payable"] == Decimal("1184.10")
    assert win_res["session_id"] == s2.id
    assert win_res["quotation_ref"].startswith("RL-")

    # Check tenure record updated
    assert tenure.status == "quoted"
    assert tenure.won_premium is not None and float(tenure.won_premium) == 1184.10


def test_format_whatsapp_teaser(db_session: Session):
    tenure, _, _, _ = _seed_tenure_with_sessions(db_session)

    teaser = format_whatsapp_teaser(db_session, tenure.id)
    assert "JWK9488" in teaser
    assert "TEY SIOK BEE" in teaser
    assert "Etiqa Insurance" in teaser
    assert "Roadtax and Runner fee : RM 120.00" in teaser


def test_multi_winner_selection_coexistence_and_deselection(db_session: Session):
    tenure, s1, s2, user = _seed_tenure_with_sessions(db_session)

    res = get_marketing_comparison(db_session, tenure.id)
    etiqa = next(e for e in res["entries"] if "Etiqa" in e["company_name"])
    stmb = next(e for e in res["entries"] if "STMB" in e["company_name"])

    # 1. Select Etiqa as winner
    res1 = select_winner_and_generate_draft(db_session, tenure.id, etiqa["id"], user.id)
    assert res1["status"] == "success"
    assert res1["is_recommended"] is True
    assert res1["selected_count"] == 1

    # 2. Select STMB as second winner (coexistence!)
    res2 = select_winner_and_generate_draft(db_session, tenure.id, stmb["id"], user.id)
    assert res2["status"] == "success"
    assert res2["is_recommended"] is True
    assert res2["selected_count"] == 2

    # Check both are recommended in comparison matrix
    res_both = get_marketing_comparison(db_session, tenure.id)
    rec_both = [e for e in res_both["entries"] if e["is_recommended"]]
    assert len(rec_both) == 2, "Both selected underwriters must coexist as winners"

    # 3. WhatsApp teaser reflects both shortlisted options
    teaser = format_whatsapp_teaser(db_session, tenure.id)
    assert "Shortlisted Options (2)" in teaser

    # 4. Deselect Etiqa (click to deselect)
    res_unpick = select_winner_and_generate_draft(db_session, tenure.id, etiqa["id"], user.id)
    assert res_unpick["is_recommended"] is False
    assert res_unpick["selected_count"] == 1

    # Check only STMB remains recommended
    res_after = get_marketing_comparison(db_session, tenure.id)
    rec_after = [e for e in res_after["entries"] if e["is_recommended"]]
    assert len(rec_after) == 1
    assert "STMB" in rec_after[0]["company_name"]

    # 5. Deselect STMB too (now 0 winners)
    res_zero = select_winner_and_generate_draft(db_session, tenure.id, stmb["id"], user.id)
    assert res_zero["is_recommended"] is False
    assert res_zero["selected_count"] == 0
    assert tenure.winning_company_id is None


def test_dict_wrapped_extraction_fields_and_auto_healing(db_session: Session):
    owner = User(
        id=new_id(),
        email="porsche@risklocker.local",
        name="Eugene Lee",
        password_hash="mock",
        role="staff",
    )
    db_session.add(owner)

    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="JRC3838",
        car_brand="Porsche",
        car_model="911",
        engine_cc="3596 CC",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="JRC3838",
        customer_name="JEYARATNAM S/O PANCHARATNAM",
        coverage_start_date=datetime(2026, 10, 30, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 10, 29, tzinfo=timezone.utc),
        expiry_month="2027-10",
        status="sourced",
        road_tax=0.0,
        runner_fee=50.0,
        windscreen_target=1700.0,
        ncd_percentage=55.0,
    )
    db_session.add(tenure)

    # Session with dict-wrapped ExtractionField values (mimicking real Gemini extraction)
    f_id = new_id()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=f_id,
        owner_id=owner.id,
        fields={
            "sum_insured": {"value": "4000.00", "status": "ready"},
            "coverage_amount": {"value": "115,000.00", "status": "ready"},
            "total_amount": {"value": "2881.70", "status": "ready"},
            "gross_premium": {"value": "2658.98", "status": "ready"},
            "roadtax": {"value": "4812.00", "status": "ready"},
            "valuation_type": {"value": "Agreed Value", "status": "ready"},
            "agreed_value": {"value": "115000.00", "status": "ready"},
            "compulsory_excess": {"value": "400.00", "status": "ready"},
            "windscreen_coverage": {"value": "4000.00", "status": "ready"},
        },
    )
    session = SessionModel(
        id=new_id(),
        owner_id=owner.id,
        uploaded_file_id=f_id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="Berjaya Sompo",
        tenure_version=1,
        is_tenure_active=True,
    )
    db_session.add_all([draft, session])

    # Pre-populate a corrupted zeroed entry as happened before
    stale_entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        session_id=session.id,
        company_name="Berjaya Sompo",
        sum_insured=0.0,
        motor_premium=0.0,
        road_tax=0.0,
        runner_fee=50.0,
        total_payable=50.0,
        valuation_type="market_value",
        agreed_value=False,
    )
    db_session.add(stale_entry)
    db_session.commit()

    # Call get_marketing_comparison which triggers auto-healing
    res = get_marketing_comparison(db_session, tenure.id)

    # Verify road tax was auto-detected and synced
    assert res["tenure"]["road_tax"] == 4812.0
    assert res["tenure"]["fixed_costs_total"] == 4862.0  # 4812 + 50

    # Verify entry was auto-healed with real values
    entries = res["entries"]
    assert len(entries) == 1
    healed = entries[0]
    assert healed["sum_insured"] == Decimal("115000.00")  # Chose car sum insured over 4k windscreen
    assert healed["motor_premium"] == Decimal("2881.70")  # Chose total_amount
    assert healed["road_tax"] == Decimal("4812.00")
    assert healed["total_payable"] == Decimal("2881.70") + Decimal("4862.00")
    assert healed["agreed_value"] is True
    assert healed["excess"] == Decimal("0.00")  # Statutory compulsory excess (RM 400) excluded per Task A2.3
    assert healed["windscreen_sum_insured"] == Decimal("4000.00")

    # Verify recommended sum insured is non-zero
    assert res["recommended_sum_insured"]["Berjaya"] == 115000.0


def test_detect_runner_fee_from_id_helper():
    from app.services.marketing_comparison_service import detect_runner_fee_from_id

    # Universal flat runner fee: RM 20.00 across the entire platform
    assert detect_runner_fee_from_id("K1584766Z") == 20.0
    assert detect_runner_fee_from_id("A12345678") == 20.0
    assert detect_runner_fee_from_id("p9876543") == 20.0
    assert detect_runner_fee_from_id("881205015522") == 20.0
    assert detect_runner_fee_from_id("900101-14-5567") == 20.0
    assert detect_runner_fee_from_id("020304011234") == 20.0
    assert detect_runner_fee_from_id(None) == 20.0
    assert detect_runner_fee_from_id("") == 20.0
    assert detect_runner_fee_from_id("   ") == 20.0


def test_runner_fee_auto_assignment_in_tenure(db_session: Session):
    from app.models.tables import InsuranceTenure, TrackedVehicle, User, Session as SessionModel, QuotationDraft, UploadedFile, Batch
    from app.services.marketing_comparison_service import get_marketing_comparison

    user = User(name="Agent", email="agent_rf@test.com", password_hash="hash")
    db_session.add(user)
    db_session.flush()

    vehicle = TrackedVehicle(vehicle_no="KAY1234", car_model="Honda Civic")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="KAY1234",
        customer_name="JEYARATNAM S/O PANCHARATNAM",
        coverage_start_date=datetime(2026, 9, 28, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 27, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="draft",
        road_tax=4812.00,
        runner_fee=0.00,  # Initially unassigned
    )
    db_session.add(tenure)
    db_session.flush()

    batch = Batch(owner_id=user.id, name="Test Batch")
    db_session.add(batch)
    db_session.flush()

    uf = UploadedFile(
        batch_id=batch.id,
        owner_id=user.id,
        original_filename="amassurance_passport.pdf",
        content_type="application/pdf",
        storage_path=".qc-tmp/test.pdf",
    )
    db_session.add(uf)
    db_session.flush()

    # Draft has passport IC: K1584766Z
    draft = QuotationDraft(
        owner_id=user.id,
        uploaded_file_id=uf.id,
        fields={
            "ic_no": "K1584766Z",
            "sum_insured": 85000.0,
            "total_payable": 1850.0,
        },
    )
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        owner_id=user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="AmAssurance",
        is_tenure_active=True,
    )
    db_session.add(sess)
    db_session.commit()

    # Call get_marketing_comparison
    res = get_marketing_comparison(db_session, tenure.id)

    # Runner fee should have been auto-assigned to 20.00 (Passport)
    assert res["tenure"]["runner_fee"] == Decimal("20.00")
    assert res["tenure"]["runner_fee_type"] == "passport"
    assert res["tenure"]["fixed_costs_total"] == Decimal("4812.00") + Decimal("20.00")

    # Entry should have runner fee 20.00
    entry = res["entries"][0]
    assert entry["runner_fee"] == Decimal("20.00")
    assert entry["total_payable"] == entry["motor_premium"] + Decimal("4812.00") + Decimal("20.00")


def test_manual_quote_winner_selection_creates_session_and_uploaded_file(db_session: Session):
    """Verify manual quote winner selection creates valid UploadedFile and Session without FK violation."""
    user = User(id=new_id(), email="agent@risklocker.local", name="Agent 007", password_hash="x")
    db_session.add(user)

    vehicle = TrackedVehicle(vehicle_no="WXY9999", car_model="Proton X50")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WXY9999",
        customer_name="Tan Ah Kow",
        coverage_start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 30, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="draft",
        road_tax=90.0,
        runner_fee=50.0,
    )
    db_session.add(tenure)
    db_session.flush()

    # Manual entry has session_id=None
    entry = TenureComparisonEntry(
        tenure_id=tenure.id,
        session_id=None,
        company_name="AmAssurance",
        sum_insured=65000.0,
        motor_premium=1350.0,
        road_tax=90.0,
        runner_fee=50.0,
        total_payable=1490.0,
        is_manual=True,
    )
    db_session.add(entry)
    db_session.commit()

    # Select manual entry as winner
    res = select_winner_and_generate_draft(
        db_session,
        tenure_id=tenure.id,
        entry_id=entry.id,
        user_id=user.id,
    )

    assert res["status"] == "success"
    assert res["is_recommended"] is True
    assert res["session_id"] is not None
    assert res["draft_id"] is not None

    # Verify session and uploaded file exist in DB
    created_sess = db_session.get(SessionModel, res["session_id"])
    assert created_sess is not None
    assert created_sess.quotation_ref is not None
    assert created_sess.quotation_ref.startswith("RL-WXY9999-")
    assert created_sess.tenure_id == tenure.id
    assert created_sess.uploaded_file is not None
    assert created_sess.uploaded_file.original_filename == "Manual Quote - AmAssurance.pdf"
    assert created_sess.draft is not None
    assert created_sess.draft.fields["sum_insured"] == 65000.0

    # Tenure state updated
    assert tenure.status == "quoted"
    assert tenure.winning_quotation_ref == created_sess.quotation_ref


def test_update_tenure_fixed_costs_persists_engine_chassis_and_customer(db_session: Session):
    """Verify editing customer IC, engine no, and chassis no persists to DB master models."""
    vehicle = TrackedVehicle(vehicle_no="ABC1122", car_model="Honda City")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="ABC1122",
        customer_name="Lee Chong Wei",
        coverage_start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 30, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="draft",
        road_tax=90.0,
        runner_fee=50.0,
    )
    db_session.add(tenure)
    db_session.commit()

    # Update via service
    update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=95.0,
        runner_fee=50.0,
        customer_name="Lee Chong Wei",
        ic_no="821021-08-5432",
        engine_no="ENG-HND-8899",
        chassis_no="CHS-HND-7766",
        vehicle_model="Honda City RS",
    )

    # Refresh and verify
    db_session.refresh(tenure)
    assert tenure.tracked_vehicle.engine_no == "ENGHND8899"
    assert tenure.tracked_vehicle.chassis_no == "CHSHND7766"
    assert tenure.tracked_vehicle.car_model == "Honda City RS"
    assert tenure.customer is not None
    assert tenure.customer.id_number == "821021085432"

    # Verify get_marketing_comparison returns them without any sessions
    data = get_marketing_comparison(db_session, tenure.id)
    assert data["tenure"]["engine_no"] == "ENGHND8899"
    assert data["tenure"]["chassis_no"] == "CHSHND7766"
    assert data["tenure"]["ic_no"] == "821021085432"
    assert data["tenure"]["vehicle_model"] == "Honda City RS"


def test_get_marketing_comparison_preserves_custom_road_tax(db_session: Session):
    """Verify get_marketing_comparison does not overwrite user's road tax with draft candidates."""
    user = User(id=new_id(), email="agent2@risklocker.local", name="Agent 2", password_hash="x")
    db_session.add(user)

    vehicle = TrackedVehicle(vehicle_no="TAX9999", car_model="Toyota Vios")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="TAX9999",
        customer_name="Siti Nurhaliza",
        coverage_start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 30, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="draft",
        road_tax=100.0,  # Explicit custom road tax
        runner_fee=50.0,
    )
    db_session.add(tenure)
    db_session.flush()

    batch = Batch(owner_id=user.id, name="Tax Batch")
    db_session.add(batch)
    db_session.flush()

    uf = UploadedFile(
        batch_id=batch.id,
        owner_id=user.id,
        original_filename="quote_tax.pdf",
        content_type="application/pdf",
        storage_path=".qc-tmp/quote_tax.pdf",
    )
    db_session.add(uf)
    db_session.flush()

    # Draft has higher candidate road tax 350.0
    draft = QuotationDraft(
        owner_id=user.id,
        uploaded_file_id=uf.id,
        fields={"road_tax": 350.0, "sum_insured": 50000.0, "total_payable": 1200.0},
    )
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        owner_id=user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="Lonpac",
        is_tenure_active=True,
    )
    db_session.add(sess)
    db_session.commit()

    # Call get_marketing_comparison
    data = get_marketing_comparison(db_session, tenure.id)

    # Road tax must remain the user's 100.0, NOT overwritten to 350.0!
    assert data["tenure"]["road_tax"] == 100.0


def test_windscreen_extraction_and_auto_healing_prevents_corrupt_quotation_refs(db_session: Session):
    """Verify windscreen extraction rejects quotation ref numbers, calendar years, and heals corrupt entries."""
    from app.services.marketing_comparison_service import _is_valid_windscreen_amt, _resolve_comparison_benefits
    from app.models.tables import ExtractionRecord, ExtractionBenefitLine

    # 1. Bounds verification
    assert _is_valid_windscreen_amt(4000.0) is True
    assert _is_valid_windscreen_amt(1700.0) is True
    assert _is_valid_windscreen_amt(500.0) is True
    assert _is_valid_windscreen_amt(283233.0) is False  # Quotation number leak
    assert _is_valid_windscreen_amt(2026.0) is False    # Calendar year leak
    assert _is_valid_windscreen_amt(2024.0) is False    # Calendar year leak
    assert _is_valid_windscreen_amt(0.0) is False
    assert _is_valid_windscreen_amt(None) is False
    assert _is_valid_windscreen_amt(99999.0) is False   # Exceeds max windscreen

    # 2. Setup user and vehicle tenure
    user = User(id=new_id(), email="ws_test@example.com", name="WS Tester", password_hash="x")
    db_session.add(user)
    db_session.flush()

    vehicle = TrackedVehicle(vehicle_no="CHERY77", car_model="Chery Tiggo 7 Pro", manufacture_year=2024)
    db_session.add(vehicle)
    db_session.flush()

    start_d = datetime(2026, 3, 29, tzinfo=timezone.utc)
    end_d = datetime(2027, 3, 28, tzinfo=timezone.utc)
    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no=vehicle.vehicle_no,
        customer_name="TAY HUI YIN",
        coverage_start_date=start_d,
        coverage_end_date=end_d,
        expiry_month="2027-03",
        windscreen_target=1700.0,
        road_tax=90.0,
        runner_fee=10.0,
        status="active",
    )
    db_session.add(tenure)
    db_session.flush()

    batch = Batch(owner_id=user.id, name="WS Batch")
    db_session.add(batch)
    db_session.flush()

    uf = UploadedFile(batch_id=batch.id, owner_id=user.id, original_filename="QBE_Quote.pdf", content_type="application/pdf", storage_path=".qc-tmp/qbe.pdf")
    db_session.add(uf)
    db_session.flush()

    # Draft has evidence with quotation number MPA-26-49-00283233 and year 2026
    draft = QuotationDraft(
        owner_id=user.id,
        uploaded_file_id=uf.id,
        fields={
            "sum_insured": 96000.0,
            "total_payable": 3357.0,
            "optional_covers": {
                "value": "Windscreen; Legal Liability to Passenger",
                "evidence": "Quotation No. MPA-26-49-00283233 Valid Until 22-04-2026",
            },
        },
    )
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        owner_id=user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="QBE",
        is_tenure_active=True,
    )
    db_session.add(sess)
    db_session.flush()

    # ExtractionBenefitLine with real extracted 4000.0
    rec = ExtractionRecord(uploaded_file_id=uf.id, reading_quality="good")
    db_session.add(rec)
    db_session.flush()

    ebl = ExtractionBenefitLine(
        extraction_record_id=rec.id,
        line_id="line_ws",
        raw_label="Windscreen Damage",
        normalized_label="windscreen damage",
        extracted_value={"type": "money", "value": "4000", "currency": "MYR"},
        candidate_mappings=[{"name": "Windscreen Damage", "coverage_limit": "4,000", "concept_key": "windscreen"}],
    )
    db_session.add(ebl)
    db_session.flush()

    # Verify _resolve_comparison_benefits resolves to 4000.0, NOT 283233.0 or 2026.0
    b_res = _resolve_comparison_benefits(db_session, sess, None, draft.fields, windscreen_target=1700.0)
    assert b_res["windscreen_sum_insured"] == 4000.0

    # Simulate existing corrupt comparison entry in DB with 283233.0
    corrupt_entry = TenureComparisonEntry(
        tenure_id=tenure.id,
        session_id=sess.id,
        company_name="QBE",
        sum_insured=96000.0,
        motor_premium=3256.80,
        total_payable=3356.80,
        windscreen_sum_insured=283233.0,  # Old corrupt number
        special_perils=None,
        towing_km="Unlimited",
    )
    db_session.add(corrupt_entry)
    db_session.commit()

    # Calling get_marketing_comparison auto-heals the corrupt entry
    res = get_marketing_comparison(db_session, tenure.id)
    entry_res = next(e for e in res["entries"] if e["session_id"] == sess.id)
    assert entry_res["windscreen_sum_insured"] == 4000.0
    assert entry_res["towing_km"] == "RM 500"

    # Verify persisted in database
    db_session.refresh(corrupt_entry)
    assert corrupt_entry.windscreen_sum_insured == 4000.0


def test_marketing_comparison_overhaul_features(db_session: Session):
    from datetime import date
    from app.services.marketing_comparison_service import (
        _extract_exact_basic_figure,
        calculate_exact_rate,
        format_canonical_perils,
    )

    # 1. Exact Basic Figure Detection
    etiqa_fields = {"basic_contribution": {"value": 2450.50}}
    amt, label = _extract_exact_basic_figure(etiqa_fields, "Etiqa General Takaful")
    assert label == "Basic Contribution"
    assert amt == Decimal("2450.50")

    sompo_fields = {"basic_premium": {"value": 3120.00}}
    amt2, label2 = _extract_exact_basic_figure(sompo_fields, "Berjaya Sompo")
    assert label2 == "Basic Premium"
    assert amt2 == Decimal("3120.00")

    # 2. Rate Formula = Basic Figure / Sum Insured (6 decimal places)
    rate_str, rate_val = calculate_exact_rate(2450.50, 96000.0)
    assert rate_str == "0.025526"
    assert round(rate_val, 6) == Decimal("0.025526")

    # 3. Canonical Short Perils
    raw_text = "Includes legal liability to passengers (LLP) and towing assistance plus flood"
    perils = format_canonical_perils(raw_text)
    assert "LLP" in perils
    assert "TOWING" in perils
    assert "FLOOD" in perils

    # 4. Strictly Prior Calendar Year Policy Check
    tenure_2026, _, _, _ = _seed_tenure_with_sessions(db_session)
    tenure_2026.coverage_start_date = datetime(2026, 3, 1, tzinfo=timezone.utc)
    tenure_2026.coverage_end_date = datetime(2027, 2, 28, tzinfo=timezone.utc)

    # Add a same-year 2026 prior tenure (e.g. from an earlier quote in Jan 2026)
    same_year_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tenure_2026.tracked_vehicle_id,
        customer_id=tenure_2026.customer_id,
        vehicle_no=tenure_2026.vehicle_no,
        customer_name=tenure_2026.customer_name,
        coverage_start_date=datetime(2026, 1, 15, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 14, tzinfo=timezone.utc),
        status="completed",
        expiry_month="January",
    )
    db_session.add(same_year_tenure)
    db_session.commit()

    res = get_marketing_comparison(db_session, tenure_2026.id)
    prev = res.get("previous_policy")
    assert prev is not None
    assert prev["year"] == 2025
    assert prev["year"] != 2026


def test_ev_kw_road_tax_calculation_and_ledger_update(db_session: Session):
    from app.services.road_tax_service import calculate_road_tax
    from app.extraction.entity_classifier import classify_client_entity
    from app.services.marketing_comparison_service import update_tenure_fixed_costs, rescan_comparison_tenure

    # 1. EV 9.4 kW (= 9400 Watts) calculation check
    # Motorcycle 9.4 kW -> RM 9.00
    moto_tax = calculate_road_tax("9.4 kW", vehicle_type="EVMotorcycle")
    assert moto_tax == 9.00
    moto_tax_num = calculate_road_tax(9.4, vehicle_type="EVMotorcycle")
    assert moto_tax_num == 9.00

    # Car 9.4 kW (<= 50 kW) -> RM 20.00
    car_tax = calculate_road_tax("9.4 kW", vehicle_type="EVSaloonCar")
    assert car_tax == 20.00

    # Auto-detect EV from kW token even if passed as Car
    auto_ev_tax = calculate_road_tax("9.4 kW", vehicle_type="Motorcycle")
    assert auto_ev_tax == 9.00

    # Entity classification preserves EV with kW capacity
    entity_type, resolved_vtype = classify_client_entity(
        customer_name="Ahmad Razak",
        ic_or_brn="950505-14-5555",
        ai_client_type="Individual",
        current_vehicle_type="Motorcycle",
        car_model="Blueshark R1 Lite",
        capacity_str="9.4 kW",
    )
    assert resolved_vtype == "EVMotorcycle"

    # 2. Test Customer & Vehicle Ledger persistence and windscreen target preservation
    tenure, s1, s2, user = _seed_tenure_with_sessions(db_session)
    updated = update_tenure_fixed_costs(
        db=db_session,
        tenure_id=tenure.id,
        road_tax=9.00,
        runner_fee=10.00,
        windscreen_target=2500.00,
        customer_name="DATO SRI TAN",
        ic_no="800101-14-1111",
        engine_cc="9.4 kW",
        engine_no="ENG-9988",
        chassis_no="CHAS-7766",
        vehicle_model="Blueshark Electric 9.4kW",
        manufacture_year=2024,
    )

    t_data = updated["tenure"]
    assert t_data["customer_name"] == "DATO SRI TAN"
    assert t_data["windscreen_target"] == 2500.00
    assert t_data["engine_cc"] == "9.4 kW"
    assert t_data["vehicle_model"] == "Blueshark Electric 9.4kW"
    assert t_data["road_tax"] == 9.00
    assert t_data["fixed_costs_total"] == 19.00

    # 3. Test that Rescan does NOT overwrite manual windscreen target
    rescanned = rescan_comparison_tenure(db_session, tenure.id)
    assert rescanned["tenure"]["windscreen_target"] == 2500.00
    assert rescanned["tenure"]["customer_name"] == "DATO SRI TAN"
    assert rescanned["tenure"]["vehicle_model"] == "Blueshark Electric 9.4kW"


def test_extract_source_quotation_no():
    """Verify source quotation extraction extracts true underwriter quotation references and rejects internal RL26 sequence."""
    from app.services.marketing_comparison_service import _extract_source_quotation_no

    # 1. Draft fields containing quotation_no
    assert _extract_source_quotation_no(None, {"quotation_no": "QM12351901"}) == "QM12351901"
    assert _extract_source_quotation_no(None, {"quotation_number": "FL22026M-00867209-001"}) == "FL22026M-00867209-001"
    assert _extract_source_quotation_no(None, {"quote_no": {"value": "MPA-25-49-00274660"}}) == "MPA-25-49-00274660"

    # 2. Reject internal RL26 reference numbers
    assert _extract_source_quotation_no(None, {"quotation_no": "RL260000315"}) is None
    assert _extract_source_quotation_no(None, {"quotation_no": "RL-2026-999"}) is None


def test_refresh_tenure_ledger_and_plate_undetected_chassis_tracking(db_session: Session):
    """Verify refresh_tenure_ledger recalculates EV roadtax dynamically, resolves plate undetected to N/A, and tracks by chassis."""
    from app.services.marketing_comparison_service import refresh_tenure_ledger, get_marketing_comparison
    from app.models.tables import User, UploadedFile, QuotationDraft, Session as SessionModel, InsuranceTenure, TrackedVehicle

    user = User(email="ref_test@risklocker.com", password_hash="pw", role="agent")
    db_session.add(user)
    db_session.flush()

    tv = TrackedVehicle(vehicle_no="UNREGISTERED", chassis_no="LRW3F7ET6SC548056")
    db_session.add(tv)
    db_session.flush()

    # Tenure created without plate number (unregistered / new car)
    tenure = InsuranceTenure(
        tracked_vehicle_id=tv.id,
        vehicle_no="UNREGISTERED",
        customer_name="CHENG TECK KIONG",
        coverage_start_date=datetime(2026, 6, 4, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 6, 3, tzinfo=timezone.utc),
        expiry_month="JUN",
        status="active",
        road_tax=60.00,  # Old stale value
        runner_fee=10.00,
    )
    db_session.add(tenure)
    db_session.flush()

    file_id = new_id()
    draft = QuotationDraft(
        owner_id=user.id,
        uploaded_file_id=file_id,
        fields={
            "customer_name": "CHENG TECK KIONG",
            "ic_no": "841204-01-5885",
            "car_model": "Tesla Model 3 Performance",
            "car_brand": "Tesla",
            "engine_cc": "9.4 kW",
            "chassis_number": "LRW3F7ET6SC548056",
            "engine_number": "LRW3F7ET6SC548056",
            "manufacture_year": "2025",
            "quotation_no": "FL22026M-00867209-001",
            "sum_insured": 250000.0,
            "motor_premium": 3200.0,
            "total_payable": 3230.0,
        },
    )
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        owner_id=user.id,
        uploaded_file_id=file_id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="Tune Protect",
        is_tenure_active=True,
    )
    db_session.add(sess)
    db_session.commit()

    # 1. Calling refresh_tenure_ledger forces full re-calculation
    refreshed = refresh_tenure_ledger(db_session, tenure.id)
    t = refreshed["tenure"]

    # Plate undetected displays 'N/A' while tracking remains anchored by chassis_no
    assert t["vehicle_no"] == "N/A"
    assert t["is_plate_undetected"] is True
    assert t["tracking_by_chassis"] is True
    assert t["chassis_no"] == "LRW3F7ET6SC548056"

    # EV road tax dynamically calculated: for 9.4 kW EV Saloon Car -> RM 20.00
    assert t["road_tax"] == 20.00
    assert t["runner_fee"] == 20.00
    assert t["fixed_costs_total"] == 40.00  # Roadtax + Universal Runner fee = RM 40.00

    # Quotation ref populated with true underwriter reference
    assert len(refreshed["entries"]) == 1
    entry = refreshed["entries"][0]
    assert entry["source_quotation_no"] == "FL22026M-00867209-001"
    assert entry["quotation_ref"] == "FL22026M-00867209-001"


def test_insurer_aware_quotation_extraction_across_insurers():
    """Verify smart quotation extractor catches Berjaya Sompo, AmGen, QBE, Etiqa, Lonpac, Tune, STMB and rejects dates/stopwords."""
    from app.services.marketing_comparison_service import _extract_source_quotation_no, _is_valid_extracted_qno

    # Strict validator checks
    assert _is_valid_extracted_qno("QM12390133") is True
    assert _is_valid_extracted_qno("QC590226-001") is True
    assert _is_valid_extracted_qno("MPA-21-49-00175224") is True
    assert _is_valid_extracted_qno("FL22026M-00867209-001") is True
    assert _is_valid_extracted_qno("QJV26040103JHR") is True
    assert _is_valid_extracted_qno("1000191773") is True
    assert _is_valid_extracted_qno("QF2328664-001") is True

    # Rejection of invalid candidates
    assert _is_valid_extracted_qno("04-04-2025") is False
    assert _is_valid_extracted_qno("2026-05-07") is False
    assert _is_valid_extracted_qno("Liberty") is False
    assert _is_valid_extracted_qno("Insured") is False
    assert _is_valid_extracted_qno("TAKAFUL") is False
    assert _is_valid_extracted_qno("RL260000315") is False

    # Berjaya Sompo: number printed above 'Quotation no.'
    class DummyExtractionRecord:
        def __init__(self, text):
            self.raw_text = text
            self.ocr_text = ""

    class DummySession:
        def __init__(self, text):
            self.uploaded_file = type("DummyFile", (), {"extraction_record": DummyExtractionRecord(text)})()
            self.draft = type("Draft", (), {"fields": {}})()
            self.quotation_ref = None

    qno = _extract_source_quotation_no(DummySession("QM12390133\nQuotation no.\n07-05-2026\nIssued date\nMOTOR QUOTATION"))
    assert qno == "QM12390133"

    # AmGen: fused 'Quotation Ref No.QC590226-001'
    assert _extract_source_quotation_no(DummySession("QUOTATION\nQuotation Ref No.QC590226-001\nAmGeneral Insurance Berhad")) == "QC590226-001"


def test_save_comparison_entry_dynamic_rating_and_quotation_sync(db_session: Session):
    """Verify save_comparison_entry dynamically updates rate_factor and synchronizes quotation_ref."""
    from app.services.marketing_comparison_service import save_comparison_entry, get_marketing_comparison

    veh = TrackedVehicle(vehicle_no="ANY368", car_model="Tesla Model 3", manufacture_year=2024)
    db_session.add(veh)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=veh.id,
        vehicle_no="ANY368",
        customer_name="Cheng Teck Kiong",
        coverage_start_date=datetime(2026, 6, 4, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 6, 3, tzinfo=timezone.utc),
        expiry_month="2027-06",
        status="draft",
        road_tax=20.0,
        runner_fee=10.0,
    )
    db_session.add(tenure)
    db_session.flush()

    entry = TenureComparisonEntry(
        tenure_id=tenure.id,
        company_name="Berjaya Sompo",
        sum_insured=199000.0,
        motor_premium=4483.21,
        road_tax=20.0,
        runner_fee=10.0,
        total_payable=4513.21,
        is_manual=True,
    )
    db_session.add(entry)
    db_session.commit()

    # Save with basic_figure_amount and source_quotation_no
    res = save_comparison_entry(db_session, tenure.id, {
        "id": entry.id,
        "sum_insured": 199000.0,
        "motor_premium": 4483.21,
        "basic_figure_amount": 5436.88,
        "source_quotation_no": "QM12390133",
    })

    updated_entries = res["entries"]
    assert len(updated_entries) == 1
    e = updated_entries[0]
    assert e["basic_figure_amount"] == Decimal("5436.88")
    # 5436.88 / 199000 = 0.027321
    assert round(e["rate_factor"], 6) == Decimal("0.027321")
    assert e["source_quotation_no"] == "QM12390133"
    assert e["quotation_ref"] == "QM12390133"


def test_covernote_separation_and_matrix_payload(db_session: Session):
    """Ensure cover note sessions are excluded from matrix columns and populated in covernote_policy."""
    tenure, sess_quote, sess_covernote, _ = _seed_tenure_with_sessions(db_session)

    # Mark second session as covernote
    sess_covernote.document_type = "covernote"
    sess_covernote.detected_company = "Etiqa Takaful"
    sess_covernote.policy_number = "POL-ETIQA-88219"
    sess_covernote.coverage_start_date = datetime(2026, 5, 1, tzinfo=timezone.utc)
    sess_covernote.coverage_end_date = datetime(2027, 4, 30, tzinfo=timezone.utc)
    sess_covernote.draft.fields = {
        **sess_covernote.draft.fields,
        "sum_insured": "85000.00",
        "company_name": "Etiqa Takaful",
    }
    setattr(
        sess_covernote.draft,
        "extracted_data",
        {
            "company_name": "Etiqa Takaful",
            "sum_insured": 85000.0,
            "total_payable": 2150.0,
            "coverage_start_date": "2026-05-01",
            "coverage_end_date": "2027-04-30",
            "coverage_period_formatted": "01/05/2026 - 30/04/2027",
            "canonical_perils_formatted": "Comprehensive · Windscreen · Flood",
        },
    )
    tenure.covernote_session_id = sess_covernote.id
    tenure.policy_number = "POL-ETIQA-88219"
    tenure.stage = "Issue Policy"
    db_session.commit()

    # Query marketing comparison
    matrix = get_marketing_comparison(db_session, tenure.id)

    # Matrix entries must ONLY contain quotation sessions, NEVER covernote sessions
    matrix_session_ids = [e["session_id"] for e in matrix["entries"]]
    assert sess_covernote.id not in matrix_session_ids
    assert sess_quote.id in matrix_session_ids

    # Cover note policy must be properly returned in payload
    assert matrix["covernote_policy"] is not None
    assert matrix["covernote_policy"]["session_id"] == sess_covernote.id
    assert matrix["covernote_policy"]["company_name"] == "Etiqa Takaful"
    assert matrix["covernote_policy"]["policy_number"] == "POL-ETIQA-88219"
    assert matrix["covernote_policy"]["sum_insured"] == 85000.0
    assert matrix["covernote_policy"]["coverage_period_formatted"] == "01/05/2026 - 30/04/2027"
    assert "Comprehensive" in matrix["covernote_policy"]["canonical_perils_formatted"]


def test_convert_session_and_unlink_covernote(db_session: Session):
    """Ensure convert_session_document_type and unlink_tenure_covernote operate cleanly."""
    from app.api.routers.comparison import (
        convert_session_document_type,
        unlink_tenure_covernote,
        ConvertDocumentTypeRequest,
    )

    tenure, sess_quote, sess_2, owner = _seed_tenure_with_sessions(db_session)

    # 1. Promote sess_quote to covernote
    res_promote = convert_session_document_type(
        tenure_id=tenure.id,
        session_id=sess_quote.id,
        payload=ConvertDocumentTypeRequest(document_type="covernote"),
        db=db_session,
        user=owner,
    )
    assert res_promote["status"] == "success"
    assert tenure.covernote_session_id == sess_quote.id
    assert sess_quote.document_type == "covernote"
    assert tenure.stage == "Close - Win"
    assert tenure.status == "hit"

    # Verify marketing comparison now treats sess_quote as covernote, excluded from columns
    matrix = get_marketing_comparison(db_session, tenure.id)
    matrix_session_ids = [e["session_id"] for e in matrix["entries"]]
    assert sess_quote.id not in matrix_session_ids
    assert matrix["covernote_policy"] is not None
    assert matrix["covernote_policy"]["session_id"] == sess_quote.id

    # 1b. Reverting Hit to Issue Policy (draft) keeps Cover Note attached and never auto-re-HITs on Comparison read
    tenure.stage = "Issue Policy"
    tenure.status = "draft"
    db_session.commit()
    matrix_reverted = get_marketing_comparison(db_session, tenure.id)
    assert matrix_reverted["covernote_policy"] is not None
    assert matrix_reverted["covernote_policy"]["session_id"] == sess_quote.id
    assert matrix_reverted["tenure"]["stage"] == "Issue Policy"
    assert matrix_reverted["tenure"]["is_policy_confirmed"] is False

    # 2. Delete Cover Note moves session cleanly to Trash (no ghost unlinked_covernote)
    res_unlink = unlink_tenure_covernote(
        tenure_id=tenure.id,
        db=db_session,
        user=owner,
    )
    assert res_unlink["status"] == "success"
    assert tenure.covernote_session_id is None
    assert tenure.stage == "Quotations"
    assert tenure.status == "draft"
    assert sess_quote.status == "trash"
    assert sess_quote.is_tenure_active is False
    matrix_after = get_marketing_comparison(db_session, tenure.id)
    assert matrix_after["covernote_policy"] is None
    assert len(matrix_after["unlinked_covernotes"]) == 0

    # 3. Link another Cover Note session cleanly
    from app.api.routers.comparison import link_tenure_covernote, LinkCovernoteRequest
    res_relink = link_tenure_covernote(
        tenure_id=tenure.id,
        payload=LinkCovernoteRequest(session_id=sess_2.id),
        db=db_session,
        user=owner,
    )
    assert res_relink["status"] == "success"
    assert tenure.covernote_session_id == sess_2.id
    assert tenure.stage == "Close - Win"
    assert tenure.status == "hit"

    matrix_relinked = get_marketing_comparison(db_session, tenure.id)
    assert matrix_relinked["covernote_policy"] is not None
    assert matrix_relinked["covernote_policy"]["session_id"] == sess_2.id
    assert matrix_relinked["tenure"]["is_policy_confirmed"] is True
    assert len(matrix_relinked["unlinked_covernotes"]) == 0


def test_target_windscreen_isolation_and_preservation(db_session):
    """
    Verify that:
    1. Setting windscreen_target to 0.0 ("No windscreen") persists and is not overwritten by entries.
    2. Editing underwriter quotes with windscreen values does not mutate tenure.windscreen_target.
    3. Saving fixed costs does not tamper with individual underwriter quotes' windscreen.
    """
    from app.services.marketing_comparison_service import (
        update_tenure_fixed_costs,
        save_comparison_entry,
        get_marketing_comparison,
    )

    tenure, sess_1, sess_2, owner = _seed_tenure_with_sessions(db_session)

    # Explicitly set windscreen target to 0.0 ("No")
    update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=90.0,
        runner_fee=50.0,
        windscreen_target=0.0,
    )
    assert (tenure.windscreen_target or 0.0) == 0.0

    # Fetch comparison — must NOT overwrite windscreen_target even though quotes may have windscreen
    matrix = get_marketing_comparison(db_session, tenure.id)
    assert (tenure.windscreen_target or 0.0) == 0.0
    assert matrix["tenure"]["windscreen_target"] == 0.0 or matrix["tenure"]["windscreen_target"] is None

    # Save/edit an underwriter entry with a high windscreen sum insured
    first_entry = matrix["entries"][0]
    updated_matrix = save_comparison_entry(
        db_session,
        tenure.id,
        {
            "id": first_entry["id"],
            "company_name": "Etiqa",
            "sum_insured": 50000.0,
            "motor_premium": 1200.0,
            "windscreen_sum_insured": 2000.0,
        },
    )

    # Target windscreen on tenure must still be 0.0 (untouched by company quote edit)
    assert (tenure.windscreen_target or 0.0) == 0.0

    # Verify the edited entry kept its 2000.0 windscreen
    saved_e = next(e for e in updated_matrix["entries"] if e["id"] == first_entry["id"])
    assert saved_e["windscreen_sum_insured"] == 2000.0


def test_malaysian_piam_ncd_progression_scale():
    from app.services.marketing_comparison_service import calculate_ncd_pair

    # Private Car: 0% -> 25% -> 30% -> 38.33% -> 45% -> 55% (max cap)
    assert calculate_ncd_pair(0.0) == (Decimal("0"), Decimal("25"))
    assert calculate_ncd_pair(25.0) == (Decimal("25"), Decimal("30"))
    assert calculate_ncd_pair(30.0) == (Decimal("30"), Decimal("38.33"))
    assert calculate_ncd_pair(38.33) == (Decimal("38.33"), Decimal("45"))
    assert calculate_ncd_pair(45.0) == (Decimal("45"), Decimal("55"))
    # At 55% max cap, future also becomes 55%
    assert calculate_ncd_pair(55.0) == (Decimal("55"), Decimal("55"))

    # Commercial / Motorcycle: 0% -> 15% -> 20% -> 25% (max cap)
    assert calculate_ncd_pair(0.0, is_commercial=True) == (Decimal("0"), Decimal("15"))
    assert calculate_ncd_pair(15.0, is_commercial=True) == (Decimal("15"), Decimal("20"))
    assert calculate_ncd_pair(20.0, is_commercial=True) == (Decimal("20"), Decimal("25"))
    assert calculate_ncd_pair(25.0, is_commercial=True) == (Decimal("25"), Decimal("25"))


def test_underwriter_towing_evaluator_rm_and_conditional_upgrades():
    from app.services.marketing_comparison.towing_evaluator import resolve_insurer_towing_limit

    # 1. QBE Underwriter Rules
    # Standard base -> RM 500
    assert resolve_insurer_towing_limit("QBE", "comprehensive private car") == "RM 500"
    # Tariff basic -> RM 200
    assert resolve_insurer_towing_limit("QBE", "tariff basic motor private car") == "RM 200"
    # Upgrade via DPA / DPP / Endorsement N4 -> Unlimited - Plan 1
    assert resolve_insurer_towing_limit("QBE", "comprehensive with dpa") == "Unlimited - Plan 1"
    assert resolve_insurer_towing_limit("QBE", "driver plus plan 2") == "Unlimited - Plan 1"
    assert resolve_insurer_towing_limit("QBE", "endorsement n4 attached") == "Unlimited - Plan 1"

    # 2. Lonpac Underwriter Rules
    # Standard base -> RM 400
    assert resolve_insurer_towing_limit("Lonpac", "private car comprehensive") == "RM 400"
    # Tariff basic -> RM 200
    assert resolve_insurer_towing_limit("Lonpac", "tariff standard basic motor") == "RM 200"
    # Upgrade via SDPA Plan 1 -> RM 600
    assert resolve_insurer_towing_limit("Lonpac", "comprehensive with sdpa plan 1") == "RM 600"
    # Upgrade via SDPA Plan 2 or SDPA Plus -> Unlimited
    assert resolve_insurer_towing_limit("Lonpac", "secure driver pa plus") == "Unlimited"
    assert resolve_insurer_towing_limit("Lonpac", "sdpa plan 2 attached") == "Unlimited"

    # 3. Berjaya Sompo Underwriter Rules
    # SOMPO Motor standard -> Unlimited
    assert resolve_insurer_towing_limit("Berjaya Sompo", "sompo motor comprehensive") == "Unlimited"
    assert resolve_insurer_towing_limit("Berjaya Sompo Insurance", "private car quote") == "Unlimited"
    # Tariff basic -> RM 200
    assert resolve_insurer_towing_limit("Berjaya Sompo", "tariff basic private car") == "RM 200"
    # Upgrade via Motor N-hancer Pack -> Unlimited
    assert resolve_insurer_towing_limit("Berjaya Sompo", "tariff motor with n-hancer pack") == "Unlimited"

    # 4. Tune Protect Underwriter Rules
    # Standard base -> RM 300; Upgrade via Motor Easy Bundle / AutoBuddy / Motor Shield -> Unlimited
    assert resolve_insurer_towing_limit("Tune Protect", "private car motor") == "RM 300"
    assert resolve_insurer_towing_limit("Tune Protect", "motor easy comprehensive") == "RM 300"
    assert resolve_insurer_towing_limit("Tune Protect", "private car with autobuddy rider") == "Unlimited"
    assert resolve_insurer_towing_limit("Tune Protect", "motor easy bundle") == "Unlimited"

    # 5. Etiqa Underwriter Rules
    # Standard base -> 200 km
    assert resolve_insurer_towing_limit("Etiqa", "motor takaful comprehensive") == "200 km"
    # Upgrade via DPP (Plans 1-3) / legacy OTO 360 -> Unlimited
    assert resolve_insurer_towing_limit("Etiqa", "comprehensive with oto 360") == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "comprehensive with driver passenger protection plan 1") == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "dpp plan 3") == "Unlimited"

    # 6. STMB / Takaful Malaysia Underwriter Rules
    # Standard base -> 50 km
    assert resolve_insurer_towing_limit("Takaful Malaysia", "motor takaful basic") == "50 km"
    assert resolve_insurer_towing_limit("STMB", "takaful mymotor") == "50 km"
    # Upgrade via Motor PA Plus tiers
    assert resolve_insurer_towing_limit("STMB", "motor pa plus plan 1") == "100 km"
    assert resolve_insurer_towing_limit("STMB", "motor pa plus plan 2") == "200 km"
    assert resolve_insurer_towing_limit("STMB", "motor pa plus plan 3") == "300 km"
    assert resolve_insurer_towing_limit("STMB", "motor pa plus plan 4") == "Unlimited"

    # 7. AmAssurance / Kurnia / Liberty Underwriter Rules (identical auto365 schedule)
    assert resolve_insurer_towing_limit("AmAssurance", "private car comprehensive") == "100 km"
    assert resolve_insurer_towing_limit("Kurnia", "private car comprehensive") == "100 km"
    assert resolve_insurer_towing_limit("Liberty", "private car comprehensive") == "100 km"
    assert resolve_insurer_towing_limit("AmAssurance", "comprehensive with amdrive plus") == "Unlimited"


def test_cover_note_compact_endorsements_and_perils_resolution():
    from app.services.marketing_comparison.benefits_extractor import format_canonical_perils

    # Simulates compact endorsement list from Malaysian Cover Notes (e.g. 02, 57, 72, 89, 97, 100, 112)
    cover_note_text = (
        "POLICY SCHEDULE / COVER NOTE MOTOR PRIVATE CAR\n"
        "INSURED: ALICE TAN\n"
        "SUM INSURED: RM 55,000.00\n"
        "Endorsements Attached: 02, 57, 72, 89, 97, 100, 111, 112, 113\n"
        "NO CLAIM DISCOUNT: 55%\n"
    )

    perils = format_canonical_perils(cover_note_text)

    # 57 -> FLOOD / SPECIAL PERILS
    assert "FLOOD" in perils
    # 72 -> LLOP
    assert "LLOP" in perils
    # 89 / 97 -> TOWING & WINDSCREEN
    assert "TOWING" in perils
    assert "WINDSCREEN" in perils
    # 100 -> LLP
    assert "LLP" in perils
    # 111 -> NCD RELIEF
    assert "NCD RELIEF" in perils
    # 112 -> CART
    assert "CART" in perils
    # 113 -> BETTERMENT
    assert "BETTERMENT" in perils


def test_resolve_comparison_benefits_covernote_full_synthesis(db_session: Session):
    from app.models.tables import (
        Batch,
        ExtractionBenefitLine,
        ExtractionRecord,
        InsuranceCompany,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TrackedVehicle,
        UploadedFile,
        User,
        new_id,
    )
    from app.services.marketing_comparison.benefits_extractor import _resolve_comparison_benefits

    # Create user, vehicle, tenure
    owner = User(id=new_id(), email="agent_cn@risklocker.local", name="Agent CN", password_hash="x", role="agent")
    db_session.add(owner)
    vehicle = TrackedVehicle(id=new_id(), vehicle_no="WXY1234", car_brand="Honda", car_model="City")
    db_session.add(vehicle)
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no=vehicle.vehicle_no,
        customer_name="Alice Tan",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
        expiry_month="2026-01",
        windscreen_target=1500.0,
    )
    db_session.add(tenure)
    comp = InsuranceCompany(id=new_id(), name="QBE Insurance (Malaysia) Berhad")
    db_session.add(comp)
    db_session.flush()

    batch = Batch(id=new_id(), owner_id=owner.id, name="Batch CN")
    db_session.add(batch)
    uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=owner.id, original_filename="covernote.pdf", content_type="application/pdf", storage_path=".qc-tmp/covernote.pdf")
    db_session.add(uf)
    draft = QuotationDraft(id=new_id(), uploaded_file_id=uf.id, owner_id=owner.id, fields={"insurance_company": comp.name, "sum_insured": 55000.0, "vehicle_no": "WXY1234"})
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        id=new_id(),
        owner_id=owner.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        document_type="cover_note",
    )
    db_session.add(sess)

    # Extraction record has OCR text with compact endorsements list
    rec = ExtractionRecord(
        id=new_id(),
        uploaded_file_id=uf.id,
        raw_text="Endorsements Attached: 02, 57, 72, 89, 97, 100, 112\nDriver Plus Plan N4 included\nSUM INSURED RM 55,000",
        ocr_text="Endorsements Attached: 02, 57, 72, 89, 97, 100, 112\nDriver Plus Plan N4 included",
        method_summary=["ocr"],
        benefit_lines=[],
        reading_quality="verified",
    )
    db_session.add(rec)
    db_session.commit()

    # Resolve comparison benefits
    res = _resolve_comparison_benefits(
        db=db_session,
        session=sess,
        company_id=comp.id,
        f=draft.fields,
        windscreen_target=1500.0,
    )

    # Check Towing: QBE with Driver Plus Plan -> Unlimited - Plan 1 (not 100 km, not RM 500)
    assert res["towing_limit"] == "Unlimited - Plan 1"

    # Check Special Perils (57)
    assert res["special_perils"] == "Included"

    # Check LLP (100)
    assert res["llp_llop"] == "Included"

    # Check Windscreen (97 + target)
    assert res["windscreen_sum_insured"] == 1500.0

    # Check Canonical Perils list
    assert "FLOOD" in res["canonical_perils"]
    assert "LLP" in res["canonical_perils"]
    assert "LLOP" in res["canonical_perils"]
    assert "CART" in res["canonical_perils"]
    assert "WINDSCREEN" in res["canonical_perils"]
    assert "TOWING" in res["canonical_perils"]

    # Check Detailed Perils synthesized list: MUST have all perils present!
    dp_names = [dp["name"] for dp in res["detailed_perils"]]
    assert any("Special Perils" in n for n in dp_names)
    assert any("Legal Liability to Passengers" in n for n in dp_names)
    assert any("Legal Liability of Passengers" in n for n in dp_names)
    assert any("CART" in n for n in dp_names)
    assert any("Roadside Towing" in n for n in dp_names)
    assert any("Windscreen Protection" in n for n in dp_names)


def test_underwriter_towing_rules_deterministic():
    """Verify underwriter-specific towing metrics: RM monetary limits vs KM distance limits and riders."""
    from app.services.marketing_comparison.towing_evaluator import resolve_insurer_towing_limit

    # QBE (Base RM: default RM 500, tariff RM 200, DPA/DPP/N4 -> Unlimited, NEVER KM)
    assert resolve_insurer_towing_limit("QBE", "", "", None) == "RM 500"
    assert resolve_insurer_towing_limit("QBE Insurance", "", "", "100 km") == "RM 500"
    assert resolve_insurer_towing_limit("QBE Insurance", "", "", "50 km") == "RM 500"
    assert resolve_insurer_towing_limit("QBE", "basic tariff policy", "", None) == "RM 200"
    assert resolve_insurer_towing_limit("QBE", "Endorsement N4 Driver Passenger Protector", "", None) == "Unlimited - Plan 1"
    assert resolve_insurer_towing_limit("QBE", "DPA rider", "", None) == "Unlimited - Plan 1"
    assert resolve_insurer_towing_limit("QBE", "DPP package", "", None) == "Unlimited - Plan 1"

    # Lonpac (Base RM: default RM 400, tariff RM 200, SDPA Plan 1 -> RM 600, SDPA Plan 2 -> Unlimited)
    assert resolve_insurer_towing_limit("Lonpac Insurance", "", "", None) == "RM 400"
    assert resolve_insurer_towing_limit("Lonpac Insurance", "", "", "100 km") == "RM 400"
    assert resolve_insurer_towing_limit("Lonpac", "statutory tariff policy", "", None) == "RM 200"
    assert resolve_insurer_towing_limit("Lonpac", "SDPA rider Plan 1", "", None) == "RM 600"
    assert resolve_insurer_towing_limit("Lonpac", "SDPA Plus rider Plan 2", "", None) == "Unlimited"

    # Berjaya Sompo (Base RM tariff RM 200, flagship SOMPO Motor / Motor N-hancer -> Unlimited)
    assert resolve_insurer_towing_limit("Berjaya Sompo", "", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("SOMPO Motor", "", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Berjaya Sompo", "Motor N-hancer Pack", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Berjaya Sompo", "basic tariff policy", "", None) == "RM 200"

    # Tune Protect (Standard RM 300; Motor Easy Bundle / AutoBuddy / Motor Shield -> Unlimited)
    assert resolve_insurer_towing_limit("Tune Protect", "", "", None) == "RM 300"
    assert resolve_insurer_towing_limit("Tune Protect", "AutoBuddy rider", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Tune Protect", "Motor Easy online portal", "", None) == "RM 300"
    assert resolve_insurer_towing_limit("Tune Protect", "Motor Easy Bundle", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Tune Protect", "Motor Easy with AutoBuddy", "", None) == "Unlimited"

    # Etiqa (Base KM: default 200 km incl. Basic & Takaful Flexi PA; DPP/DPPP & Takaful Cash Care PA / OTO 360 -> Unlimited)
    assert resolve_insurer_towing_limit("Etiqa", "", "", None) == "200 km"
    assert resolve_insurer_towing_limit("Etiqa General Takaful Berhad", "Takaful Flexi PA", "", None) == "200 km"
    assert resolve_insurer_towing_limit("Etiqa", "OTO 360 PA rider", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Driver Passenger Protection Plan 2", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Private Car Driver and Passenger Takaful Plan 1", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Private Car Driver and Passenger Takaful Plan 3", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Basic Contribution (TAKAFUL CASH CARE PA) Bronze Plan", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Takaful Cash Care PA Silver Plan", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Takaful Cash Care PA Gold Plan", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Takaful Cash Care PA Platinum Plan", "", None) == "Unlimited"
    assert resolve_insurer_towing_limit("Etiqa", "Takaful Cash Care PA Diamond Plan", "", None) == "Unlimited"

    # Takaful Malaysia / STMB (Base KM: default 50 km, Motor PA Plus Plan 1-4)
    assert resolve_insurer_towing_limit("Takaful Malaysia", "", "", None) == "50 km"
    assert resolve_insurer_towing_limit("Takaful Malaysia", "Motor PA Plus Plan 1", "", None) == "100 km"
    assert resolve_insurer_towing_limit("Takaful Malaysia", "Motor PA Plus Plan 2", "", None) == "200 km"
    assert resolve_insurer_towing_limit("Takaful Malaysia", "Motor PA Plus Plan 3", "", None) == "300 km"
    assert resolve_insurer_towing_limit("Takaful Malaysia", "Motor PA Plus Plan 4", "", None) == "Unlimited"


def test_marketing_comparison_rounds_motor_premium_and_total_payable(db_session):
    from datetime import datetime, timezone
    from app.models.tables import InsuranceTenure, TenureComparisonEntry, TrackedVehicle, new_id
    from app.services.marketing_comparison_service import get_marketing_comparison

    veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="JHX9678",
        car_brand="Proton",
        car_model="Waja",
    )
    db_session.add(veh)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="JHX9678",
        customer_name="LIM TECK BENG",
        coverage_start_date=datetime(2026, 10, 13, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 10, 12, tzinfo=timezone.utc),
        expiry_month="2027-10",
        road_tax=90.0,
        runner_fee=10.0,
        status="ACTIVE",
    )
    db_session.add(tenure)
    db_session.flush()

    # Quote with cents: 510.47 motor premium + 100.0 fixed costs = 610.47 total
    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_name="AmAssurance",
        sum_insured=10000.0,
        valuation_type="agreed_value",
        motor_premium=510.47,
        road_tax=90.0,
        runner_fee=10.0,
        total_payable=610.47,
        sort_order=1,
    )
    db_session.add(entry)
    db_session.commit()

    res = get_marketing_comparison(db_session, tenure.id)
    assert len(res["entries"]) == 1
    e = res["entries"][0]

    # Exact cents preserved for tooltips/auditing
    assert e["exact_motor_premium"] == Decimal("510.47")
    assert e["exact_total_payable"] == Decimal("610.47")

    # Rounded whole numbers for display with 0 cents (.00)
    assert e["rounded_motor_premium"] == Decimal("510.00")
    # Rounded total payable is rounded motor premium + fixed costs: 510.0 + 100.0 = 610.0
    assert e["rounded_total_payable"] == Decimal("610.00")

    # 5-sen ceiling rounding: 510.47 -> 510.50; 610.47 -> 610.50
    assert e["bnm_5cent_motor_premium"] == Decimal("510.50")
    assert e["bnm_5cent_total_payable"] == Decimal("610.50")
    assert e["bnm_5cent_net_total_payable"] == Decimal("610.50")


@pytest.fixture
def test_user(db_session: Session) -> User:
    user = User(
        id=new_id(),
        email="staff_tester@local.test",
        name="Staff Tester",
        password_hash="local_test_hash",
        role="staff",
        status="active",
    )
    db_session.add(user)
    db_session.commit()
    return user


def test_road_tax_can_be_zero_and_persisted_without_jpj_overwrite(db_session: Session, test_user: User):
    """Clients who do not renew road tax through us can have Road Tax set to RM 0.00 without being overwritten."""
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="WXY1234",
        car_brand="Proton",
        car_model="Saga",
        engine_cc="1332 cc",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        vehicle_no="WXY1234",
        customer_name="Ahmad Razif",
        tracked_vehicle_id=vehicle.id,
        road_tax=0.0,
        runner_fee=50.0,
        include_road_tax=False,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
    )
    db_session.add(tenure)

    entry = TenureComparisonEntry(
        id="41856910-3824-4156-8342-07312961e805",
        tenure_id=tenure.id,
        company_name="Allianz",
        sum_insured=35000.0,
        motor_premium=1200.0,
        road_tax=0.0,
        runner_fee=50.0,
        include_road_tax=False,
        include_runner_fee=True,
        total_payable=1250.0,
        towing_limit="Unlimited",
    )
    db_session.add(entry)
    db_session.commit()

    res = get_marketing_comparison(db_session, tenure.id)

    assert res["tenure"]["include_road_tax"] is False
    assert res["tenure"]["road_tax"] == 0.0
    assert res["tenure"]["runner_fee"] == 50.0
    assert res["tenure"]["fixed_costs_total"] == 50.0

    entries = res["entries"]
    assert len(entries) == 1
    assert entries[0]["road_tax"] == 0.0
    assert entries[0]["runner_fee"] == 50.0
    assert entries[0]["total_payable"] == 1250.0


def test_include_road_tax_and_runner_fee_toggles(db_session: Session, test_user: User):
    """Staff can toggle include_road_tax and include_runner_fee for commercial vehicles / lorries."""
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="BCE8899",
        car_brand="Isuzu",
        car_model="NPR Lorry",
        engine_cc="2999 cc",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        vehicle_no="BCE8899",
        customer_name="Logistics Sdn Bhd",
        tracked_vehicle_id=vehicle.id,
        road_tax=300.0,
        runner_fee=80.0,
        include_road_tax=True,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
    )
    db_session.add(tenure)

    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_name="Kurnia Insurans (Malaysia) Berhad",
        sum_insured=80000.0,
        motor_premium=2500.0,
        road_tax=300.0,
        runner_fee=80.0,
        total_payable=2880.0,
        towing_limit="Unlimited",
    )
    db_session.add(entry)
    db_session.commit()

    updated = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=300.0,
        runner_fee=80.0,
        include_road_tax=False,
        include_runner_fee=False,
    )

    assert updated["tenure"]["include_road_tax"] is False
    assert updated["tenure"]["include_runner_fee"] is False
    assert updated["tenure"]["fixed_costs_total"] == 0.0

    entries = updated["entries"]
    assert entries[0]["road_tax"] == 0.0
    assert entries[0]["runner_fee"] == 0.0
    assert entries[0]["total_payable"] == 2500.0

    updated2 = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=300.0,
        runner_fee=80.0,
        include_road_tax=True,
        include_runner_fee=False,
    )

    assert updated2["tenure"]["include_road_tax"] is True
    assert updated2["tenure"]["include_runner_fee"] is False
    assert updated2["tenure"]["fixed_costs_total"] == 300.0
    assert updated2["entries"][0]["total_payable"] == 2800.0


def test_bidirectional_sync_quotation_workspace_to_comparison_and_ledger(db_session: Session, test_user: User):
    """Editing roadtax or runner fee in Quotation Workspace atomically propagates to Tenure and Comparison."""
    from app.services.workspace_patch_service import apply_workspace_patch

    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAA1122",
        car_brand="Honda",
        car_model="Civic",
        engine_cc="1498 cc",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        vehicle_no="VAA1122",
        customer_name="Original Name",
        tracked_vehicle_id=vehicle.id,
        road_tax=90.0,
        runner_fee=50.0,
        include_road_tax=True,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 6, 30, tzinfo=timezone.utc),
        expiry_month="2027-06",
    )
    db_session.add(tenure)

    batch = Batch(id=new_id(), owner_id=test_user.id, name="Test Batch")
    db_session.add(batch)

    uploaded = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=test_user.id,
        original_filename="sample_quote.pdf",
        content_type="application/pdf",
        storage_path="quotes/sample.pdf",
    )
    db_session.add(uploaded)

    draft = QuotationDraft(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        revision=1,
        fields={
            "premium": "1500.00",
            "roadtax": "90.00",
            "service_fee": "50.00",
            "total_amount": "1640.00",
            "customer_name": "Original Name",
            "vehicle_no": "VAA1122",
        },
    )
    db_session.add(draft)

    session = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="Lonpac",
        tenure_version=1,
        is_tenure_active=True,
    )
    db_session.add(session)

    comp_entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        session_id=session.id,
        company_name="Lonpac",
        sum_insured=50000.0,
        motor_premium=1500.0,
        road_tax=90.0,
        runner_fee=50.0,
        total_payable=1640.0,
        towing_limit="RM 400",
    )
    db_session.add(comp_entry)
    db_session.commit()

    apply_workspace_patch(
        db_session,
        test_user,
        draft.id,
        base_revision=1,
        operations=[
            {"op": "scalar_decision", "field": "roadtax", "decision": "edit", "value": "0.00"},
            {"op": "scalar_decision", "field": "service_fee", "decision": "edit", "value": "70.00"},
            {"op": "scalar_decision", "field": "customer_name", "decision": "edit", "value": "Tan Ah Kow"},
        ],
    )

    db_session.refresh(tenure)
    db_session.refresh(comp_entry)

    assert tenure.road_tax == 0.0
    assert tenure.runner_fee == 70.0
    assert tenure.customer_name == "Tan Ah Kow"
    assert comp_entry.road_tax == 0.0
    assert comp_entry.runner_fee == 70.0
    assert comp_entry.total_payable == 1570.0


def test_comparison_fixed_costs_update_syncs_to_workspace_draft(db_session: Session, test_user: User):
    """Editing fixed costs in Comparison Matrix propagates back to linked Quotation Workspace drafts."""
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="KAA5566",
        car_brand="Toyota",
        car_model="Vios",
        engine_cc="1496 cc",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        vehicle_no="KAA5566",
        customer_name="Siti Nurhaliza",
        tracked_vehicle_id=vehicle.id,
        road_tax=90.0,
        runner_fee=50.0,
        include_road_tax=True,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 8, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 7, 31, tzinfo=timezone.utc),
        expiry_month="2027-07",
    )
    db_session.add(tenure)

    batch = Batch(id=new_id(), owner_id=test_user.id, name="Test Batch 2")
    db_session.add(batch)

    uploaded = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=test_user.id,
        original_filename="sample_quote2.pdf",
        content_type="application/pdf",
        storage_path="quotes/sample2.pdf",
    )
    db_session.add(uploaded)

    draft = QuotationDraft(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        revision=1,
        fields={
            "premium": "1200.00",
            "roadtax": "90.00",
            "service_fee": "50.00",
            "total_amount": "1340.00",
        },
    )
    db_session.add(draft)

    session = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="STMB",
        tenure_version=1,
        is_tenure_active=True,
    )
    db_session.add(session)

    comp_entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        session_id=session.id,
        company_name="STMB",
        sum_insured=40000.0,
        motor_premium=1200.0,
        road_tax=90.0,
        runner_fee=50.0,
        total_payable=1340.0,
        towing_limit="100 km",
    )
    db_session.add(comp_entry)
    db_session.commit()

    update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=120.0,
        runner_fee=60.0,
        include_road_tax=True,
        include_runner_fee=True,
    )

    db_session.refresh(draft)

    assert draft.fields["roadtax"] == "120.00"
    assert draft.fields["service_fee"] == "60.00"
    assert draft.fields["total_amount"] == "1380.00"


def test_vehicle_type_and_customer_name_cross_sync(db_session: Session, test_user: User):
    """Updating vehicle_type or customer_name in comparison updates tenure and synchronizes to draft fields."""
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="JWW3344",
        car_brand="Toyota",
        car_model="Hilux",
        engine_cc="2393 cc",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        vehicle_no="JWW3344",
        customer_name="Initial Name",
        tracked_vehicle_id=vehicle.id,
        road_tax=438.0,
        runner_fee=50.0,
        include_road_tax=True,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 9, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 8, 31, tzinfo=timezone.utc),
        expiry_month="2027-08",
    )
    db_session.add(tenure)

    batch = Batch(id=new_id(), owner_id=test_user.id, name="Test Batch 3")
    db_session.add(batch)

    uploaded = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=test_user.id,
        original_filename="hilux_quote.pdf",
        content_type="application/pdf",
        storage_path="quotes/hilux.pdf",
    )
    db_session.add(uploaded)

    draft = QuotationDraft(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        revision=1,
        fields={
            "insured_name": "Initial Name",
            "vehicle_type": "Car",
            "premium": "2100.00",
            "roadtax": "438.00",
            "service_fee": "50.00",
            "total_amount": "2588.00",
        },
    )
    db_session.add(draft)

    session = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="Etiqa",
        tenure_version=1,
        is_tenure_active=True,
    )
    db_session.add(session)
    db_session.commit()

    update_tenure_fixed_costs(
        db_session,
        tenure.id,
        customer_name="Chong Wei",
        vehicle_type="Lorry",
        road_tax=438.0,
        runner_fee=50.0,
        include_road_tax=True,
        include_runner_fee=True,
    )

    db_session.refresh(tenure)
    db_session.refresh(draft)

    assert tenure.customer_name == "Chong Wei"
    assert draft.fields["insured_name"] == "Chong Wei"
    assert draft.fields["customer_name"] == "Chong Wei"
    assert draft.fields["vehicle_type"] == "Lorry"

    comp_data = get_marketing_comparison(db_session, tenure.id)
    assert comp_data["tenure"]["vehicle_type"] == "Lorry"
    assert comp_data["tenure"]["coverage_type"] == "Commercial Vehicle Comprehensive (商用车辆综合险)"


def test_session_timeline_excludes_superseded_sessions_and_supports_whole_ringgit_rounding(db_session: Session, test_user: User):
    """Session timeline must strictly exclude superseded sessions, and comparison entries provide whole ringgit ceiling."""
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="WXY9999",
        car_brand="Toyota",
        car_model="Vios",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WXY9999",
        customer_name="Tan Ah Teck",
        coverage_start_date=datetime(2026, 8, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 7, 31, tzinfo=timezone.utc),
        expiry_month="2027-07",
        road_tax=100.0,
        runner_fee=50.0,
        include_road_tax=True,
        include_runner_fee=True,
    )
    db_session.add(tenure)

    batch = Batch(id=new_id(), owner_id=test_user.id, name="Test Batch")
    db_session.add(batch)

    uf1 = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=test_user.id, original_filename="am1.pdf", content_type="application/pdf", storage_path="q/1.pdf")
    uf2 = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=test_user.id, original_filename="am2.pdf", content_type="application/pdf", storage_path="q/2.pdf")
    uf3 = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=test_user.id, original_filename="qbe.pdf", content_type="application/pdf", storage_path="q/3.pdf")
    db_session.add_all([uf1, uf2, uf3])

    d1 = QuotationDraft(id=new_id(), owner_id=test_user.id, uploaded_file_id=uf1.id, revision=1, fields={})
    d2 = QuotationDraft(id=new_id(), owner_id=test_user.id, uploaded_file_id=uf2.id, revision=1, fields={})
    d3 = QuotationDraft(id=new_id(), owner_id=test_user.id, uploaded_file_id=uf3.id, revision=1, fields={})
    db_session.add_all([d1, d2, d3])

    # 1. Superseded AmAssurance v1 session
    sess_v1 = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf1.id,
        draft_id=d1.id,
        tenure_id=tenure.id,
        detected_company="AmAssurance",
        tenure_version=1,
        is_tenure_active=False,
        duplicate_resolution="superseded",
        batch_session_index=1,
    )
    db_session.add(sess_v1)

    # 2. Active AmAssurance v2 session
    sess_v2 = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf2.id,
        draft_id=d2.id,
        tenure_id=tenure.id,
        detected_company="AmAssurance",
        tenure_version=2,
        is_tenure_active=True,
        batch_session_index=1,
    )
    db_session.add(sess_v2)

    # 3. Active QBE session
    sess_qbe = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf3.id,
        draft_id=d3.id,
        tenure_id=tenure.id,
        detected_company="QBE",
        tenure_version=1,
        is_tenure_active=True,
        batch_session_index=2,
    )
    db_session.add(sess_qbe)

    # Comparison entry with .29 cents
    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        session_id=sess_v2.id,
        company_name="AmAssurance",
        sum_insured=50000.0,
        motor_premium=1300.29,
        road_tax=100.0,
        runner_fee=50.0,
        total_payable=1450.29,
        towing_limit="365km",
    )
    db_session.add(entry)
    db_session.commit()

    comp_data = get_marketing_comparison(db_session, tenure.id)

    # Timeline assertions
    timeline = comp_data.get("upload_sessions", [])
    all_timeline_session_ids = [q["session_id"] for batch in timeline for q in batch["quotes"]]

    # Superseded session must NOT be in timeline
    assert sess_v1.id not in all_timeline_session_ids
    assert sess_v2.id in all_timeline_session_ids
    assert sess_qbe.id in all_timeline_session_ids

    # Whole ringgit rounding assertions
    entries = comp_data.get("entries", [])
    amgen_entry = next(e for e in entries if "AmAssurance" in e["company_name"])
    assert amgen_entry["motor_premium"] == Decimal("1300.29")
    assert amgen_entry["whole_motor_premium"] == Decimal("1301.00")
    assert amgen_entry["whole_total_payable"] == Decimal("1451.00")


def test_engine_capacity_3_way_units_and_unified_calculator(db_session: Session):
    """Test 3-way engine capacity parsing (CC, kW, KG) and unified JPJ road tax calculator."""
    from app.services.road_tax_engine import calculate_road_tax_unified, parse_engine_capacity

    # 1. Parse CC (ICE)
    val_cc, unit_cc = parse_engine_capacity("1496 CC")
    assert val_cc == 1496.0
    assert unit_cc == "cc"

    res_cc = calculate_road_tax_unified("1496 CC", unit="cc", vehicle_type="Car")
    assert res_cc["road_tax"] == 90.0
    assert res_cc["unit"] == "cc"
    assert res_cc["formatted_capacity"] == "1,496 CC"

    # 2. Parse kW (Electric Vehicle)
    val_kw, unit_kw = parse_engine_capacity("150 kW")
    assert val_kw == 150.0
    assert unit_kw == "kw"

    res_kw = calculate_road_tax_unified("150 kW", unit="kw", vehicle_type="EVSaloonCar")
    assert res_kw["road_tax"] == 160.0
    assert res_kw["unit"] == "kw"
    assert res_kw["formatted_capacity"] == "150.0 kW"

    # 3. Parse KG (Commercial Goods Vehicle / Lorry)
    val_kg, unit_kg = parse_engine_capacity("3500 KG")
    assert val_kg == 3500.0
    assert unit_kg == "kg"

    res_kg = calculate_road_tax_unified("3500 KG", unit="kg", vehicle_type="Lorry")
    # <= 5000 KG is RM 480.00
    assert res_kg["road_tax"] == 480.0
    assert res_kg["unit"] == "kg"
    assert res_kg["formatted_capacity"] == "3,500 KG"


def test_toggle_fees_and_recalculation(db_session: Session):
    """Test toggling road tax and runner fee and verifying that matrix totals update dynamically."""
    tenure, _, _, _ = _seed_tenure_with_sessions(db_session)
    comp_initial = get_marketing_comparison(db_session, tenure.id)
    assert comp_initial["tenure"]["include_road_tax"] is True
    assert comp_initial["tenure"]["include_runner_fee"] is True

    # Exclude road tax, keep runner fee
    updated = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=90.0,
        runner_fee=10.0,
        include_road_tax=False,
        include_runner_fee=True,
    )
    assert updated["tenure"]["include_road_tax"] is False
    assert updated["tenure"]["include_runner_fee"] is True

    # All entries under tenure should now exclude road tax from total_payable
    for entry in updated["entries"]:
        assert entry["road_tax"] == Decimal("0.00")
        assert entry["include_road_tax"] is False
        assert entry["runner_fee"] == Decimal("10.00")
        assert entry["total_payable"] == round(entry["motor_premium"] + Decimal("10.00"), 2)


def test_shared_ledger_coverage_type_fee_toggle_preservation_and_peril_isolation(db_session: Session):
    """Verify ledger coverage_type + preserved fee toggles sync across branches while perils stay isolated."""
    from fastapi import Request
    from app.api.routers.tenures import UpdateTenureLedgerRequest, update_tenure_ledger_fields
    from app.models.tables import DraftBenefitSelection
    from app.rendering.render_context import adjusted_total_text

    tenure, s1, s2, owner = _seed_tenure_with_sessions(db_session)
    d1 = db_session.get(QuotationDraft, s1.draft_id)
    d2 = db_session.get(QuotationDraft, s2.draft_id)
    assert d1 is not None and d2 is not None
    # Give Draft 1 a canonical premium field so adjusted_total_text exercises road_tax/runner_fee + JPJ fallback logic
    d1.fields = {**dict(d1.fields), "premium": {"value": "1000.00", "status": "ready"}}
    initial_rev1 = d1.revision
    initial_rev2 = d2.revision

    # Add a quotation-specific benefit (e.g. LLP) only on Branch 1
    llp_sel = DraftBenefitSelection(
        id=new_id(),
        draft_id=d1.id,
        selection_key="llp_branch1_only",
        item_kind="benefit",
        label_override="Legal Liability of Passengers",
        state="current",
        cost_status="included",
    )
    db_session.add(llp_sel)
    db_session.commit()

    def _fval(f: dict, k: str):
        v = f.get(k)
        return v.get("value") if isinstance(v, dict) else v

    # 1. Updating shared coverage_type on Comparison syncs to Tenure and both Quote Branches
    res_cov = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=70.0,
        runner_fee=50.0,
        coverage_type="Third Party Fire & Theft",
    )
    assert res_cov["tenure"]["coverage_type"].startswith("Third Party Fire & Theft")
    assert res_cov["tenure"]["coverage_type_code"] == "Third Party Fire & Theft"
    db_session.refresh(d1)
    db_session.refresh(d2)
    assert _fval(d1.fields, "coverage_type") == "Third Party Fire & Theft"
    assert _fval(d2.fields, "coverage_type") == "Third Party Fire & Theft"
    assert d1.revision > initial_rev1
    assert d2.revision > initial_rev2

    # Branch 1 peril selection stayed strictly isolated from Branch 2
    branch1_keys = [
        sel.selection_key
        for sel in db_session.query(DraftBenefitSelection).filter_by(draft_id=d1.id).all()
    ]
    branch2_keys = [
        sel.selection_key
        for sel in db_session.query(DraftBenefitSelection).filter_by(draft_id=d2.id).all()
    ]
    assert "llp_branch1_only" in branch1_keys
    assert "llp_branch1_only" not in branch2_keys

    # 2. Excluding fees zeroes effective totals and avoids JPJ fallback, while preserving stored 70 / 50
    res_excl = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=70.0,
        runner_fee=50.0,
        include_road_tax=False,
        include_runner_fee=False,
    )
    assert float(res_excl["tenure"]["road_tax"]) == 70.0
    assert float(res_excl["tenure"]["runner_fee"]) == 50.0
    db_session.refresh(d1)
    db_session.refresh(d2)
    assert d1.display_options.get("include_road_tax") is False
    assert d1.display_options.get("include_runner_fee") is False
    assert _fval(d2.fields, "include_road_tax") == "false"
    assert _fval(d2.fields, "include_runner_fee") == "false"
    assert _fval(d2.fields, "roadtax") == "70.00"
    assert _fval(d2.fields, "service_fee") == "50.00"

    assert (
        adjusted_total_text(
            d1.fields,
            [],
            round_total=False,
            include_road_tax=False,
            include_runner_fee=False,
        )
        == "1,000"
    )

    # Re-enabling without changing stored amounts restores exact 70 / 50
    res_restored = update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=float(res_excl["tenure"]["road_tax"]),
        runner_fee=float(res_excl["tenure"]["runner_fee"]),
        include_road_tax=True,
        include_runner_fee=True,
    )
    assert float(res_restored["tenure"]["road_tax"]) == 70.0
    assert float(res_restored["tenure"]["runner_fee"]) == 50.0
    db_session.refresh(d1)
    assert _fval(d1.fields, "roadtax") == "70.00"
    assert _fval(d1.fields, "service_fee") == "50.00"

    # Explicit RM 0.00 runner_fee & road_tax stay 0.00 even when included (no JPJ auto-fill)
    update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=0.0,
        runner_fee=0.0,
        include_road_tax=True,
        include_runner_fee=True,
    )
    db_session.refresh(d1)
    assert _fval(d1.fields, "roadtax") == "0.00"
    assert _fval(d1.fields, "service_fee") == "0.00"
    assert (
        adjusted_total_text(
            d1.fields,
            [],
            round_total=False,
            include_road_tax=True,
            include_runner_fee=True,
        )
        == "1,000"
    )

    # 3. Renewal Ledger PATCH /tenures/{id}/ledger-fields propagates to quotation drafts + bumps revision
    rev_before_ledger = d1.revision
    fake_req = Request({"type": "http", "headers": [], "method": "PATCH", "path": f"/api/tenures/{tenure.id}/ledger-fields"})
    out = update_tenure_ledger_fields(
        tenure_id=tenure.id,
        payload=UpdateTenureLedgerRequest(
            customer_name="TEY SIOK BEE SDN BHD",
            road_tax=Decimal("110.00"),
            runner_fee=Decimal("35.00"),
            coverage_type="Third Party",
        ),
        x_client_tab_id=None,
        request=fake_req,
        db=db_session,
        user=owner,
    )
    assert out["success"] is True
    db_session.refresh(d1)
    db_session.refresh(d2)
    assert d1.revision > rev_before_ledger
    assert _fval(d1.fields, "customer_name") == "TEY SIOK BEE SDN BHD"
    assert _fval(d1.fields, "roadtax") == "110.00"
    assert _fval(d1.fields, "service_fee") == "35.00"
    assert _fval(d1.fields, "coverage_type") == "Third Party"
    assert _fval(d2.fields, "coverage_type") == "Third Party"


def test_windscreen_strict_two_trigger_contract_and_clearable_ledger(db_session: Session, test_user: User):
    """Verify strict Windscreen2U rules: dormant on quotes without windscreen, Case A fallback,
    no bleed onto negated/RM 0.00 quotes, and clearable left-pane vehicle estimate."""
    from app.models.tables import ExtractionRecord, WindscreenPriceCatalog
    from app.services.marketing_comparison.benefits_extractor import _resolve_comparison_benefits

    db_session.add(
        WindscreenPriceCatalog(
            id=new_id(),
            brand="Perodua",
            brand_key="perodua",
            raw_model_label="Perodua Aruz",
            normalized_model="aruz",
            chassis_codes=[],
            year_from=None,
            year_to=None,
            variant_tags=[],
            coverage_min=Decimal("1000.00"),
            coverage_max=Decimal("1000.00"),
            is_range=False,
            source_url="https://www.windscreen2u.com/windscreen-price-list-in-malaysia/",
            is_active=True,
        )
    )
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="WSK1122",
        car_brand="Perodua",
        car_model="Aruz 1.5 AV",
        manufacture_year=2021,
        vehicle_type="Private Car",
    )
    db_session.add(vehicle)
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WSK1122",
        customer_name="Windscreen Test Owner",
        windscreen_target=None,
        coverage_start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 30, tzinfo=timezone.utc),
        expiry_month="2027-09",
    )
    db_session.add(tenure)
    batch = Batch(id=new_id(), owner_id=test_user.id, name="WS Batch")
    db_session.add(batch)
    db_session.flush()

    def _make_quote(fname: str, company: str, raw_text: str, fields: dict):
        uf = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=test_user.id,
            original_filename=fname,
            content_type="application/pdf",
            storage_path=f"q/{fname}",
        )
        db_session.add(uf)
        db_session.flush()
        db_session.add(
            ExtractionRecord(
                id=new_id(),
                uploaded_file_id=uf.id,
                method_summary=[],
                raw_text=raw_text,
                ocr_text="",
                page_text=[],
                words=[],
                blocks=[],
                tables=[],
                images=[],
                regions=[],
                candidates={},
                warnings=[],
                reading_quality="ready",
            )
        )
        dr = QuotationDraft(
            id=new_id(),
            owner_id=test_user.id,
            uploaded_file_id=uf.id,
            revision=1,
            fields=fields,
        )
        db_session.add(dr)
        db_session.flush()
        s = SessionModel(
            id=new_id(),
            owner_id=test_user.id,
            uploaded_file_id=uf.id,
            draft_id=dr.id,
            tenure_id=tenure.id,
            detected_company=company,
            tenure_version=1,
            is_tenure_active=True,
        )
        db_session.add(s)
        return s

    # Quote 1: No windscreen mentioned at all
    s_none = _make_quote(
        "q1.pdf",
        "Allianz",
        "Comprehensive Motor Quote Sum Insured RM 50,000.00",
        {"sum_insured": "50000.00", "motor_premium": "1400.00"},
    )
    # Quote 2: Explicitly negated / RM 0.00 windscreen
    s_neg = _make_quote(
        "q2.pdf",
        "Etiqa",
        "Windscreen: Not Included\nWindscreen Cover: RM 0.00\nEndorsement 89: Not Covered",
        {"sum_insured": "50000.00", "motor_premium": "1450.00"},
    )
    # Quote 3: Case A — mentions windscreen (Endorsement 89 / Windscreen Cover) with NO amount
    s_case_a = _make_quote(
        "q3.pdf",
        "QBE",
        "Optional Benefits Included:\nWindscreen Protection (Endorsement 89)",
        {"sum_insured": "50000.00", "motor_premium": "1550.00"},
    )
    db_session.commit()

    # Check Quote 2 negation guard directly (even if tenure target is 1500, negated quote must NOT inherit it)
    neg_res = _resolve_comparison_benefits(db_session, s_neg, None, s_neg.draft.fields, windscreen_target=1500.0)
    assert neg_res["windscreen_mentioned"] is False
    assert neg_res["windscreen_sum_insured"] is None
    assert "WINDSCREEN" not in neg_res["canonical_perils"]

    comp = get_marketing_comparison(db_session, tenure.id, allow_commit=True)
    # Left-side vehicle ledger shows Windscreen2U estimate when untouched (windscreen_target is None)
    assert comp["tenure"]["windscreen_target"] is None
    assert comp["tenure"]["windscreen_target_cleared"] is False
    assert comp["tenure"]["windscreen_auto_calc_amount"] == Decimal("1000.00")

    by_comp = {e["company_name"]: e for e in comp["entries"]}
    # Quote 1 (no windscreen) -> Not Included, source None, no auto_calc
    assert by_comp["Allianz"]["windscreen_sum_insured"] is None
    assert by_comp["Allianz"]["windscreen_source"] is None
    assert by_comp["Allianz"]["windscreen_auto_calc_amount"] is None

    # Quote 2 (negated / RM 0.00) -> Not Included, source None, no auto_calc
    assert by_comp["Etiqa"]["windscreen_sum_insured"] is None
    assert by_comp["Etiqa"]["windscreen_source"] is None
    assert by_comp["Etiqa"]["windscreen_auto_calc_amount"] is None

    # Quote 3 (Case A: mentions windscreen without amount) -> auto_calc triggered
    assert by_comp["QBE"]["windscreen_sum_insured"] is None
    assert by_comp["QBE"]["windscreen_source"] == "auto_calc"
    assert by_comp["QBE"]["windscreen_auto_calc_amount"] == Decimal("1000.00")

    # Clearing Target Windscreen on left pane (saving 0) persists cleared state in fresh DB session
    update_tenure_fixed_costs(
        db_session,
        tenure.id,
        road_tax=90.0,
        runner_fee=20.0,
        windscreen_target=0.0,
    )
    db_session.expire_all()
    comp_cleared = get_marketing_comparison(db_session, tenure.id)
    assert comp_cleared["tenure"]["windscreen_target"] is None
    assert comp_cleared["tenure"]["windscreen_target_cleared"] is True
    assert comp_cleared["tenure"]["windscreen_auto_calc_amount"] is None







