"""Unit tests for insurance_tenure_service."""

from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.tables import (
    Base,
    CustomerAccount,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.insurance_tenure_service import (
    compute_quotation_content_hash,
    evaluate_tenure_ingestion,
    get_tenure_timeline,
    normalize_tenure_dates,
    resolve_or_create_tenure,
    seal_tenure_with_covernote,
    update_tenure_status,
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


def test_compute_quotation_content_hash():
    fields_1 = {
        "vehicle_no": {"value": "JWK 9488"},
        "insurance_company": {"value": "Syarikat Takaful Malaysia Berhad"},
        "sum_insured": {"value": "57,000.00"},
        "premium": {"value": "890.50"},
        "total_amount": {"value": "995.00"},
        "cover_start_date": {"value": "08/09/2026"},
        "cover_end_date": {"value": "07/09/2027"},
    }
    benefits_1 = [{"concept_code": "windscreen", "cost": "150.00"}]

    hash_1 = compute_quotation_content_hash(fields_1, benefits_1)
    assert len(hash_1) == 64

    # Identical data with minor whitespace/case differences yields identical hash
    fields_2 = {
        "vehicle_no": {"value": "jwk9488"},
        "insurance_company": {"value": "SYARIKAT TAKAFUL MALAYSIA BERHAD"},
        "sum_insured": {"value": "57000.00"},
        "premium": {"value": "890.5"},
        "total_amount": {"value": "995.00"},
        "cover_start_date": {"value": "08/09/2026"},
        "cover_end_date": {"value": "07/09/2027"},
    }
    benefits_2 = [{"concept_code": "WINDSCREEN", "cost": "150.0"}]
    hash_2 = compute_quotation_content_hash(fields_2, benefits_2)
    assert hash_1 == hash_2

    # Changed value yields different hash
    fields_3 = dict(fields_1)
    fields_3["sum_insured"] = {"value": "60,000.00"}
    hash_3 = compute_quotation_content_hash(fields_3, benefits_1)
    assert hash_1 != hash_3


def test_normalize_tenure_dates():
    start_dt, end_dt, expiry_month = normalize_tenure_dates("08/09/2026", "07/09/2027")
    assert start_dt.year == 2026
    assert start_dt.month == 9
    assert start_dt.day == 8
    assert end_dt.year == 2027
    assert end_dt.month == 9
    assert end_dt.day == 7
    assert expiry_month == "2027-09"


def test_resolve_or_create_tenure(db_session: Session):
    # First creation
    t1 = resolve_or_create_tenure(
        db_session,
        vehicle_no="JWK 9488",
        customer_name="TEY SIOK BEE",
        start_date="08/09/2026",
        end_date="07/09/2027",
    )
    assert t1.id is not None
    assert t1.vehicle_no == "JWK9488"
    assert t1.customer_name == "TEY SIOK BEE"
    assert t1.expiry_month == "2027-09"

    # Second call for same vehicle and dates returns existing tenure
    t2 = resolve_or_create_tenure(
        db_session,
        vehicle_no="JWK9488",
        customer_name="TEY SIOK BEE (MRS)",
        start_date="08/09/2026",
        end_date="07/09/2027",
    )
    assert t2.id == t1.id
    assert t2.customer_name == "TEY SIOK BEE (MRS)"


def test_evaluate_tenure_ingestion_and_versioning(db_session: Session):
    # Setup user and vehicle
    user = User(email="test@user.local", name="Tester", role="admin")
    db_session.add(user)
    db_session.flush()

    tenure = resolve_or_create_tenure(
        db_session,
        vehicle_no="JWK 9488",
        customer_name="TEY SIOK BEE",
        start_date="08/09/2026",
        end_date="07/09/2027",
    )

    # 1. First quote (STMB v1)
    hash_v1 = "hash_stmb_v1"
    action_1, sess_1, ver_1 = evaluate_tenure_ingestion(
        db_session,
        tenure_id=tenure.id,
        company_name="STMB",
        content_hash=hash_v1,
    )
    assert action_1 == "CREATE_FIRST"
    assert ver_1 == 1

    # Simulate creating the session in DB
    s1 = SessionModel(
        owner_id=user.id,
        uploaded_file_id=new_id(),
        draft_id=new_id(),
        detected_company="STMB",
        tenure_id=tenure.id,
        tenure_version=1,
        is_tenure_active=True,
        content_hash=hash_v1,
    )
    db_session.add(s1)
    db_session.flush()

    # 2. Re-upload identical PDF (zero changes) -> SKIP_IDENTICAL
    action_dup, sess_dup, ver_dup = evaluate_tenure_ingestion(
        db_session,
        tenure_id=tenure.id,
        company_name="STMB",
        content_hash=hash_v1,
    )
    assert action_dup == "SKIP_IDENTICAL"
    assert sess_dup.id == s1.id
    assert ver_dup == 1

    # 3. Upload modified quote (revised pricing) -> CREATE_VERSION (v2)
    hash_v2 = "hash_stmb_v2"
    action_2, sess_2, ver_2 = evaluate_tenure_ingestion(
        db_session,
        tenure_id=tenure.id,
        company_name="STMB",
        content_hash=hash_v2,
    )
    assert action_2 == "CREATE_VERSION"
    assert ver_2 == 2
    assert s1.is_tenure_active is False

    # Simulate creating v2 in DB
    s2 = SessionModel(
        owner_id=user.id,
        uploaded_file_id=new_id(),
        draft_id=new_id(),
        detected_company="STMB",
        tenure_id=tenure.id,
        tenure_version=2,
        is_tenure_active=True,
        content_hash=hash_v2,
    )
    db_session.add(s2)
    db_session.flush()

    # 4. Another insurer (QBE) uploaded for same tenure -> CREATE_FIRST (v1)
    action_qbe, _, ver_qbe = evaluate_tenure_ingestion(
        db_session,
        tenure_id=tenure.id,
        company_name="QBE",
        content_hash="hash_qbe_1",
    )
    assert action_qbe == "CREATE_FIRST"
    assert ver_qbe == 1


def test_tenure_timeline_and_status_update(db_session: Session):
    user = User(email="test@user.local", name="Tester", role="admin")
    db_session.add(user)
    db_session.flush()

    tenure = resolve_or_create_tenure(
        db_session,
        vehicle_no="JWK 9488",
        customer_name="TEY SIOK BEE",
        start_date="08/09/2026",
        end_date="07/09/2027",
    )

    f_id = new_id()
    draft = QuotationDraft(
        uploaded_file_id=f_id,
        owner_id=user.id,
        fields={"total_amount": {"value": "995.00"}, "sum_insured": {"value": "57,000"}},
    )
    db_session.add(draft)
    db_session.flush()

    s = SessionModel(
        owner_id=user.id,
        uploaded_file_id=f_id,
        draft_id=draft.id,
        detected_company="STMB",
        tenure_id=tenure.id,
        tenure_version=1,
        is_tenure_active=True,
        quotation_ref="RL260000101",
    )
    db_session.add(s)
    db_session.flush()

    # Verify timeline output
    timeline = get_tenure_timeline(db_session, tenure.id)
    assert timeline is not None
    assert timeline["vehicle_no"] == "JWK9488"
    assert "STMB" in timeline["sourced_quotes_by_company"]
    assert len(timeline["generated_risklocker_quotations"]) == 1
    assert timeline["generated_risklocker_quotations"][0]["quotation_ref"] == "RL260000101"

    # Update status to hit
    updated = update_tenure_status(
        db_session,
        tenure.id,
        status="hit",
        user_id=user.id,
        winning_quotation_ref="RL260000101",
        won_premium=995.00,
        notes="Client approved STMB option via WhatsApp",
    )
    assert updated.status == "hit"
    assert float(updated.won_premium) == 995.00


def test_resolve_or_create_routes_dec_to_jan_open_renewal_and_guards_sealed(db_session: Session):
    from datetime import datetime, timezone
    from app.services.insurance_tenure_service import create_next_year_renewal_tenure

    user = User(email="chain@user.local", name="Chain Tester", role="admin")
    db_session.add(user)
    db_session.flush()

    # Sealed 2026-11-12 -> 2027-11-11 parent policy + auto-created open child 2027-11-12 -> 2028-11-11
    parent = resolve_or_create_tenure(
        db_session,
        vehicle_no="WXX 1234",
        customer_name="Boundary Test",
        start_date="12/11/2026",
        end_date="11/11/2027",
    )
    parent.stage = "Close - Win"
    parent.status = "hit"
    parent.covernote_session_id = new_id()
    db_session.flush()

    child = create_next_year_renewal_tenure(db_session, parent, user_id=user.id)
    assert child is not None
    assert child.previous_tenure_id == parent.id

    # Late post-expiry quote dated Jan 2028 (+64 days from 2027-11-12) must route into open child (<= +300d)
    resolved_late = resolve_or_create_tenure(
        db_session,
        vehicle_no="WXX 1234",
        customer_name="Boundary Test",
        start_date="15/01/2028",
        end_date="14/01/2029",
    )
    assert resolved_late.id == child.id

    # Early quotation dated Oct 2027 (-23 days from 2027-11-12) must also route into open child (>= -90d)
    resolved_early = resolve_or_create_tenure(
        db_session,
        vehicle_no="WXX 1234",
        customer_name="Boundary Test",
        start_date="20/10/2027",
        end_date="19/10/2028",
    )
    assert resolved_early.id == child.id

    # Sealed policy from 2026-01-01..2026-12-31 must NOT absorb a late Dec 2026 renewal quote (> start + 30d)
    sealed_root = resolve_or_create_tenure(
        db_session,
        vehicle_no="WYY 9988",
        customer_name="Sealed Root",
        start_date="01/01/2026",
        end_date="31/12/2026",
    )
    sealed_root.stage = "Close - Win"
    sealed_root.status = "hit"
    sealed_root.covernote_session_id = new_id()
    db_session.flush()

    fresh_dec = resolve_or_create_tenure(
        db_session,
        vehicle_no="WYY 9988",
        customer_name="Sealed Root",
        start_date="20/12/2026",
        end_date="19/12/2027",
    )
    assert fresh_dec.id != sealed_root.id


def test_evaluate_and_archive_exclude_covernotes_and_match_company_id(db_session: Session):
    from app.services.session_service import archive_superseded_company_sessions

    user = User(email="arch@user.local", name="Arch Tester", role="admin")
    db_session.add(user)
    db_session.flush()

    tenure = resolve_or_create_tenure(
        db_session,
        vehicle_no="VBB 5544",
        customer_name="Company ID Check",
        start_date="01/06/2026",
        end_date="31/05/2027",
    )

    comp_etiqa_id = new_id()
    d_cn = QuotationDraft(id=new_id(), owner_id=user.id, uploaded_file_id=new_id(), company_id=comp_etiqa_id, fields={})
    d_q1 = QuotationDraft(id=new_id(), owner_id=user.id, uploaded_file_id=new_id(), company_id=comp_etiqa_id, fields={})
    d_q2 = QuotationDraft(id=new_id(), owner_id=user.id, uploaded_file_id=new_id(), company_id=comp_etiqa_id, fields={})
    db_session.add_all([d_cn, d_q1, d_q2])
    db_session.flush()

    cn_sess = SessionModel(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=d_cn.uploaded_file_id,
        draft_id=d_cn.id,
        detected_company="Etiqa General Takaful",
        document_type="covernote",
        tenure_id=tenure.id,
        tenure_version=1,
        is_tenure_active=True,
        content_hash="cn-hash",
    )
    q1 = SessionModel(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=d_q1.uploaded_file_id,
        draft_id=d_q1.id,
        detected_company="Etiqa General Takaful Berhad",
        document_type="quotation",
        tenure_id=tenure.id,
        tenure_version=1,
        is_tenure_active=True,
        content_hash="quote-hash-1",
    )
    q2 = SessionModel(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=d_q2.uploaded_file_id,
        draft_id=d_q2.id,
        detected_company="ETIQA",
        document_type="quotation",
        tenure_id=tenure.id,
        tenure_version=2,
        is_tenure_active=True,
        content_hash="quote-hash-2",
    )
    db_session.add_all([cn_sess, q1, q2])
    db_session.flush()

    # Ingesting same hash as CN for same company must NOT skip as identical quote; evaluates against q1/q2 only
    action, _, _ver = evaluate_tenure_ingestion(
        db_session,
        tenure_id=tenure.id,
        company_name="ETIQA",
        company_id=comp_etiqa_id,
        content_hash="cn-hash",
        current_session_id=q2.id,
    )
    assert action == "CREATE_VERSION"

    demoted = archive_superseded_company_sessions(
        db_session,
        tenure_id=tenure.id,
        company_id=comp_etiqa_id,
        detected_company="ETIQA",
        current_session_id=q2.id,
    )
    assert q1.id in demoted
    assert cn_sess.id not in demoted
    assert cn_sess.is_tenure_active is True


def test_chronological_calendar_timeline_routing_and_gaps(db_session: Session):
    """Quotes route onto chronological ledger slots by calendar period without backward date shifts."""
    cust = CustomerAccount(
        id=new_id(),
        entity_type="corporate",
        id_type="brn_new",
        id_number="200701029249",
        new_brn="200701029249",
        canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
        is_fleet=True,
    )
    veh = TrackedVehicle(id=new_id(), vehicle_no="VLT9911", customer_id=cust.id)
    db_session.add_all([cust, veh])
    db_session.flush()

    l1 = InsuranceTenure(
        id=new_id(),
        vehicle_no="VLT9911",
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2024, 6, 12, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 6, 12, tzinfo=timezone.utc),
        expiry_month="2025-06",
        status="draft",
    )
    l2 = InsuranceTenure(
        id=new_id(),
        vehicle_no="VLT9911",
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2025, 10, 29, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 10, 29, tzinfo=timezone.utc),
        expiry_month="2026-10",
        status="draft",
    )
    db_session.add_all([l1, l2])
    db_session.flush()

    # Quote starting 20 Oct 2025 falls in <330d gap before L2 -> routes to L2
    matched_gap = resolve_or_create_tenure(
        db_session,
        vehicle_no="VLT9911",
        customer_name=cust.canonical_name,
        start_date="2025-10-20",
        end_date="2026-10-20",
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
    )
    assert matched_gap.id == l2.id

    # Earlier quote in same L1 cycle (4 Jun 2024 / 10 Apr 2024) routes to L1 without shifting start backwards
    for back_dt, end_dt in [("2024-06-04", "2025-06-04"), ("2024-04-10", "2025-04-10")]:
        matched_l1 = resolve_or_create_tenure(
            db_session,
            vehicle_no="VLT9911",
            customer_name=cust.canonical_name,
            start_date=back_dt,
            end_date=end_dt,
            tracked_vehicle_id=veh.id,
            customer_id=cust.id,
        )
        assert matched_l1.id == l1.id
        assert l1.coverage_start_date.date() == datetime(2024, 6, 12, tzinfo=timezone.utc).date()

    # Quote >= 330 days before L1 start creates a new earlier historical ledger
    matched_hist = resolve_or_create_tenure(
        db_session,
        vehicle_no="VLT9911",
        customer_name=cust.canonical_name,
        start_date="2023-06-12",
        end_date="2024-06-11",
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
    )
    assert matched_hist.id not in {l1.id, l2.id}

    # Historical 2001 quote also gets its own ledger
    matched_2001 = resolve_or_create_tenure(
        db_session,
        vehicle_no="VLT9911",
        customer_name=cust.canonical_name,
        start_date="2001-01-15",
        end_date="2002-01-14",
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
    )
    assert matched_2001.id not in {l1.id, l2.id, matched_hist.id}


def test_three_ledger_car_2027_and_covernote_unlinks_stray_duplicates(db_session: Session):
    """3-ledger vehicle routes 01 Jan 2027 quote to 05 Jan 2027 ledger; CN seal unlinks stray CNs."""
    user = User(id=new_id(), email="t3@example.com", password_hash="x", name="T3", role="staff")
    veh = TrackedVehicle(id=new_id(), vehicle_no="WXY3003")
    db_session.add_all([user, veh])
    db_session.flush()

    t1 = InsuranceTenure(
        id=new_id(), vehicle_no="WXY3003", tracked_vehicle_id=veh.id, customer_name="C",
        coverage_start_date=datetime(2024, 3, 5, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 3, 5, tzinfo=timezone.utc),
        expiry_month="2025-03", status="policy_issued",
    )
    t2 = InsuranceTenure(
        id=new_id(), vehicle_no="WXY3003", tracked_vehicle_id=veh.id, customer_name="C",
        coverage_start_date=datetime(2025, 11, 10, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 11, 11, tzinfo=timezone.utc),
        expiry_month="2026-11", status="policy_issued",
    )
    t3 = InsuranceTenure(
        id=new_id(), vehicle_no="WXY3003", tracked_vehicle_id=veh.id, customer_name="C",
        coverage_start_date=datetime(2027, 1, 5, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 1, 6, tzinfo=timezone.utc),
        expiry_month="2028-01", status="draft",
    )
    db_session.add_all([t1, t2, t3])
    db_session.flush()

    matched_t3 = resolve_or_create_tenure(
        db_session,
        vehicle_no="WXY3003",
        customer_name="C",
        start_date="2027-01-01",
        end_date="2028-01-01",
        tracked_vehicle_id=veh.id,
    )
    assert matched_t3.id == t3.id

    # Stray covernote session on t3 gets unlinked when final covernote seals t3
    uf1 = UploadedFile(
        id=new_id(), owner_id=user.id, batch_id=new_id(), original_filename="old_cn.pdf",
        content_type="application/pdf", storage_path="old.pdf", storage_sha256="a" * 64,
    )
    uf2 = UploadedFile(
        id=new_id(), owner_id=user.id, batch_id=uf1.batch_id, original_filename="new_cn.pdf",
        content_type="application/pdf", storage_path="new.pdf", storage_sha256="b" * 64,
    )
    # Create dummy Batch row for FK
    from app.models.tables import Batch
    db_session.add(Batch(id=uf1.batch_id, owner_id=user.id, name="B-CN", status="ready"))
    db_session.flush()
    d1 = QuotationDraft(id=new_id(), uploaded_file_id=uf1.id, owner_id=user.id, fields={})
    d2 = QuotationDraft(id=new_id(), uploaded_file_id=uf2.id, owner_id=user.id, fields={})
    db_session.add_all([uf1, uf2, d1, d2])
    db_session.flush()

    stray_cn = SessionModel(
        id=new_id(), owner_id=user.id, uploaded_file_id=uf1.id, draft_id=d1.id,
        document_type="covernote", tenure_id=t3.id, is_tenure_active=True,
    )
    final_cn = SessionModel(
        id=new_id(), owner_id=user.id, uploaded_file_id=uf2.id, draft_id=d2.id,
        document_type="covernote", tenure_id=t3.id, is_tenure_active=True,
    )
    db_session.add_all([stray_cn, final_cn])
    db_session.flush()

    seal_tenure_with_covernote(
        db_session,
        tenure=t3,
        session=final_cn,
        user_id=user.id,
        parsed_start=datetime(2027, 1, 5, tzinfo=timezone.utc),
        parsed_end=datetime(2028, 1, 6, tzinfo=timezone.utc),
        policy_number="POL-2027",
    )
    db_session.flush()
    assert t3.covernote_session_id == final_cn.id
    assert stray_cn.document_type == "unlinked_covernote"
    assert stray_cn.is_tenure_active is False
    assert final_cn.is_tenure_active is True
