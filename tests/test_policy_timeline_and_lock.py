"""Tests for Multi-Year Policy Timeline, Add-on/Perils Sync, Fee Parity, and Single-Editor Lock."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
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
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.marketing_comparison.benefits_extractor import _resolve_comparison_benefits
from app.services.marketing_comparison.covernote_sync import sync_and_update_covernote
from app.services.marketing_comparison_service import get_marketing_comparison
from app.services.realtime_hub import realtime_hub
from app.services.workspace_patch_service import apply_workspace_patch


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def clean_realtime_hub():
    realtime_hub.reset_for_tests()
    try:
        yield
    finally:
        realtime_hub.reset_for_tests()


def _create_covernote_or_quote_session(
    db: Session,
    *,
    owner_id: str,
    batch_id: str,
    tenure: InsuranceTenure,
    company: InsuranceCompany,
    doc_type: str,
    sum_insured: float,
    motor_premium: float,
    total_payable: float,
    start_dt: datetime,
    end_dt: datetime,
    ncd_pct: float = 55.0,
    policy_no: str | None = None,
    windscreen: float | None = None,
    extra_fields: dict | None = None,
) -> tuple[SessionModel, QuotationDraft]:
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch_id,
        owner_id=owner_id,
        original_filename=f"{company.slug}_{start_dt.year}_{doc_type}.pdf",
        content_type="application/pdf",
        storage_path=f"test/{new_id()}.pdf",
        storage_provider="local_ephemeral",
        size_bytes=512,
        status=RecordStatus.READY.value,
        insurance_company_id=company.id,
    )
    db.add(uf)
    db.flush()

    fields: dict = {
        "policyholder_name": {"value": tenure.customer_name, "status": "confirmed"},
        "customer_name": {"value": tenure.customer_name, "status": "confirmed"},
        "vehicle_no": {"value": tenure.vehicle_no, "status": "confirmed"},
        "coverage_type": {"value": "Comprehensive", "status": "confirmed"},
        "sum_insured": {"value": f"{sum_insured:.2f}", "status": "confirmed"},
        "coverage_amount": {"value": f"{sum_insured:.2f}", "status": "confirmed"},
        "motor_premium": {"value": f"{motor_premium:.2f}", "status": "confirmed"},
        "premium": {"value": f"{motor_premium:.2f}", "status": "confirmed"},
        "roadtax": {"value": f"{float(tenure.road_tax or 0):.2f}", "status": "confirmed"},
        "service_fee": {"value": f"{float(tenure.runner_fee or 0):.2f}", "status": "confirmed"},
        "total_payable": {"value": f"{total_payable:.2f}", "status": "confirmed"},
        "total_amount": {"value": f"{total_payable:.2f}", "status": "confirmed"},
        "ncd_percentage": {"value": f"{int(ncd_pct)}%", "status": "confirmed"},
        "ncd_percent": {"value": f"{ncd_pct:.2f}%", "status": "confirmed"},
        "valuation_type": {"value": "Agreed Value", "status": "confirmed"},
        "cover_start_date": {"value": start_dt.strftime("%d-%m-%Y"), "status": "confirmed"},
        "cover_end_date": {"value": end_dt.strftime("%d-%m-%Y"), "status": "confirmed"},
        "insurance_company": {"value": company.name, "status": "confirmed"},
    }
    if windscreen is not None:
        fields["windscreen_sum_insured"] = {"value": f"{windscreen:.2f}", "status": "confirmed"}
    if policy_no:
        fields["policy_number"] = {"value": policy_no, "status": "confirmed"}
    if extra_fields:
        fields.update(extra_fields)

    draft = QuotationDraft(
        id=new_id(),
        revision=1,
        uploaded_file_id=uf.id,
        owner_id=owner_id,
        company_id=company.id,
        fields=fields,
        display_options={
            "document_type": doc_type,
            "include_road_tax": bool(tenure.include_road_tax is not False),
            "include_runner_fee": bool(tenure.include_runner_fee is not False),
        },
        status=RecordStatus.READY.value,
    )
    db.add(draft)
    db.flush()

    sess = SessionModel(
        id=new_id(),
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        tracked_vehicle_id=tenure.tracked_vehicle_id,
        owner_id=owner_id,
        detected_company=company.name,
        document_type=doc_type,
        policy_number=policy_no,
        coverage_start_date=start_dt,
        coverage_end_date=end_dt,
        is_tenure_active=True,
        status=AccountStatus.ACTIVE.value,
    )
    db.add(sess)
    db.flush()

    if doc_type == "covernote":
        tenure.covernote_session_id = sess.id
        tenure.winning_company_id = company.id
        tenure.policy_number = policy_no or tenure.policy_number
        tenure.won_premium = total_payable
        tenure.status = "hit"
        tenure.stage = "Close - Win"
    return sess, draft


def test_five_year_policy_timeline_chain_deltas_and_ncd(db_session: Session):
    """Viewing middle tenure returns previous [2024, 2023], current 2025, future [2026, 2027], excludes discarded, computes deltas."""
    user = User(id=new_id(), email="staff@rl.local", name="Broker", password_hash="x", role="staff")
    allianz = InsuranceCompany(id=new_id(), name="Allianz", slug="allianz", detection_phrases=["Allianz"])
    etiqa = InsuranceCompany(id=new_id(), name="Etiqa", slug="etiqa", detection_phrases=["Etiqa"])
    db_session.add_all([user, allianz, etiqa])
    db_session.flush()

    batch = Batch(id=new_id(), owner_id=user.id, name="Timeline Batch", status=RecordStatus.READY.value)
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="WYY8822",
        car_brand="HONDA",
        car_model="CITY 1.5 V",
        engine_cc="1498 CC",
        manufacture_year=2021,
    )
    db_session.add_all([batch, vehicle])
    db_session.flush()

    specs = [
        (2023, 85000.0, 1450.0, 1540.0, 25.0, allianz, "POL-2023"),
        (2024, 78000.0, 1320.0, 1410.0, 30.0, allianz, "POL-2024"),
        (2025, 72000.0, 1210.0, 1300.0, 38.33, etiqa, "POL-2025"),
        (2026, 66000.0, 1100.0, 1190.0, 45.0, etiqa, "POL-2026"),
        (2027, 60000.0, 990.0, 1080.0, 55.0, allianz, "POL-2027"),
    ]
    tenures: dict[int, InsuranceTenure] = {}
    prev_id = None
    for yr, si, mp, tot, ncd_val, comp, pno in specs:
        s_dt = datetime(yr, 5, 1, tzinfo=timezone.utc)
        e_dt = datetime(yr + 1, 4, 30, tzinfo=timezone.utc)
        t = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=vehicle.id,
            vehicle_no="WYY8822",
            customer_name="TAN MEI LING",
            previous_tenure_id=prev_id,
            coverage_start_date=s_dt,
            coverage_end_date=e_dt,
            expiry_month=e_dt.strftime("%Y-%m"),
            road_tax=70.0,
            runner_fee=20.0,
            include_road_tax=True,
            include_runner_fee=True,
            ncd_percentage=ncd_val,
            created_by_id=user.id,
        )
        db_session.add(t)
        db_session.flush()
        _create_covernote_or_quote_session(
            db_session,
            owner_id=user.id,
            batch_id=batch.id,
            tenure=t,
            company=comp,
            doc_type="covernote",
            sum_insured=si,
            motor_premium=mp,
            total_payable=tot,
            start_dt=s_dt,
            end_dt=e_dt,
            ncd_pct=ncd_val,
            policy_no=pno,
        )
        tenures[yr] = t
        prev_id = t.id

    # Seed a discarded tenure that must NEVER leak into policy_timeline
    discarded = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WYY8822",
        customer_name="TAN MEI LING",
        coverage_start_date=datetime(2025, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 5, 31, tzinfo=timezone.utc),
        expiry_month="2026-05",
        won_premium=9999.0,
        policy_number="DISCARDED-999",
        is_discarded=True,
        created_by_id=user.id,
    )
    db_session.add(discarded)
    db_session.commit()

    payload = get_marketing_comparison(db_session, tenures[2025].id)
    tl = payload["policy_timeline"]

    assert [c["year"] for c in tl["previous_policies"]] == [2024, 2023]
    assert payload["covernote_policy"]["policy_number"] == "POL-2025"
    assert [c["year"] for c in tl["future_policies"]] == [2026, 2027]

    all_ids = {c["tenure_id"] for c in tl["previous_policies"] + tl["future_policies"]}
    assert discarded.id not in all_ids

    # Immediate previous card synced cleanly
    assert payload["previous_policy"]["policy_number"] == "POL-2024"
    assert payload["previous_policy"]["motor_premium"] == pytest.approx(1320.0)
    assert payload["previous_policy"]["total_payable"] == pytest.approx(1410.0)

    # Adjacent deltas across 2023 -> 2024 -> 2025 -> 2026 -> 2027 = 4 deltas
    assert len(tl["deltas"]) == 4
    delta_24_25 = next(d for d in tl["deltas"] if d["to_tenure_id"] == tenures[2025].id)
    assert delta_24_25["sum_insured_diff"] == pytest.approx(-6000.0)
    assert delta_24_25["motor_premium_diff"] == pytest.approx(-110.0)
    assert delta_24_25["insurer_changed"] is True

    # NCD stepped from 2024 (30%) -> 2025 renewal (38.33%)
    assert payload["ncd"]["current"] == Decimal("30")
    assert payload["ncd"]["next"] == Decimal("38.33")


def test_previous_policy_covernote_beats_competing_quotation_and_adds_addons(db_session: Session):
    """Previous Policy Cover Note always wins over competing quotes for prices, fees, and add-ons."""
    user = User(id=new_id(), email="staff2@rl.local", name="Staff", password_hash="x", role="staff")
    zurich = InsuranceCompany(id=new_id(), name="Zurich", slug="zurich", detection_phrases=["Zurich"])
    kurnia = InsuranceCompany(id=new_id(), name="Kurnia", slug="kurnia", detection_phrases=["Kurnia"])
    db_session.add_all([user, zurich, kurnia])
    db_session.flush()

    batch = Batch(id=new_id(), owner_id=user.id, name="Prev Priority", status=RecordStatus.READY.value)
    vehicle = TrackedVehicle(id=new_id(), vehicle_no="JKL4321", car_brand="TOYOTA", car_model="VIOS", manufacture_year=2023)
    db_session.add_all([batch, vehicle])
    db_session.flush()

    prev_t = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="JKL4321",
        customer_name="ALI BIN ABU",
        coverage_start_date=datetime(2024, 3, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 2, 28, tzinfo=timezone.utc),
        expiry_month="2025-02",
        road_tax=70.0,
        runner_fee=20.0,
        include_road_tax=True,
        include_runner_fee=True,
        ncd_percentage=55.0,
        created_by_id=user.id,
    )
    curr_t = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="JKL4321",
        customer_name="ALI BIN ABU",
        previous_tenure_id=prev_t.id,
        coverage_start_date=datetime(2025, 3, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 2, 28, tzinfo=timezone.utc),
        expiry_month="2026-02",
        road_tax=70.0,
        runner_fee=20.0,
        ncd_percentage=55.0,
        created_by_id=user.id,
    )
    db_session.add_all([prev_t, curr_t])
    db_session.flush()

    # Competing losing quotation in 2024
    q_sess, _ = _create_covernote_or_quote_session(
        db_session,
        owner_id=user.id,
        batch_id=batch.id,
        tenure=prev_t,
        company=kurnia,
        doc_type="quotation",
        sum_insured=65000.0,
        motor_premium=1450.0,
        total_payable=1540.0,
        start_dt=prev_t.coverage_start_date,
        end_dt=prev_t.coverage_end_date,
    )
    db_session.add(
        TenureComparisonEntry(
            id=new_id(),
            tenure_id=prev_t.id,
            session_id=q_sess.id,
            company_id=kurnia.id,
            company_name="Kurnia",
            sum_insured=65000.0,
            motor_premium=1450.0,
            total_payable=1540.0,
            special_perils="Not Included",
            llp="Not Included",
            llop="Not Included",
            windscreen_sum_insured=0.0,
        )
    )

    # Winning Cover Note in 2024 with distinct add-ons & separate Motor Premium
    _create_covernote_or_quote_session(
        db_session,
        owner_id=user.id,
        batch_id=batch.id,
        tenure=prev_t,
        company=zurich,
        doc_type="covernote",
        sum_insured=68000.0,
        motor_premium=980.0,
        total_payable=1070.0,
        start_dt=prev_t.coverage_start_date,
        end_dt=prev_t.coverage_end_date,
        policy_no="ZUR-CN-2024",
        windscreen=1500.0,
        extra_fields={
            "special_perils": {"value": "Included", "status": "manual_override"},
            "llp": {"value": "Included", "status": "manual_override"},
            "llop": {"value": "Not Included", "status": "manual_override"},
            "extra_addons": {"value": {"srcc": "Yes", "ehailing": "No"}, "status": "manual_override"},
            "waiver_of_betterment": {"value": "Included", "status": "manual_override"},
            "towing_limit": {"value": "Unlimited", "status": "manual_override"},
        },
    )
    db_session.commit()

    payload = get_marketing_comparison(db_session, curr_t.id)
    prev = payload["previous_policy"]
    assert prev["policy_number"] == "ZUR-CN-2024"
    assert prev["company_name"] == "Zurich"
    assert prev["motor_premium"] == pytest.approx(980.0)
    assert prev["total_payable"] == pytest.approx(1070.0)
    assert prev["windscreen_sum_insured"] == pytest.approx(1500.0)
    assert prev["special_perils"] == "Included"
    assert prev["llp"] == "Included"
    assert prev["llop"] in (None, "Not Included")
    assert prev["extra_addons"].get("srcc") == "Yes"
    assert prev["waiver_betterment"] is True
    assert prev["towing_limit"] == "Unlimited"


def test_llp_llop_newline_addons_perils_sync_and_workspace_won_premium(db_session: Session):
    """LLP/LLOP 'Not Included' stays false; newline add-ons stay unpoisoned; workspace edits sync Cover Note won_premium."""
    user = User(id=new_id(), email="staff3@rl.local", name="Editor", password_hash="x", role=Role.STAFF.value, status=AccountStatus.ACTIVE.value)
    comp = InsuranceCompany(id=new_id(), name="MSIG", slug="msig", detection_phrases=["MSIG"])
    db_session.add_all([user, comp])
    db_session.flush()

    batch = Batch(id=new_id(), owner_id=user.id, name="Addon Batch", status=RecordStatus.READY.value)
    vehicle = TrackedVehicle(id=new_id(), vehicle_no="ABC555", car_brand="MAZDA", car_model="CX-5", manufacture_year=2022)
    db_session.add_all([batch, vehicle])
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="ABC555",
        customer_name="CHONG WEI",
        coverage_start_date=datetime(2025, 8, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 7, 31, tzinfo=timezone.utc),
        expiry_month="2026-07",
        road_tax=90.0,
        runner_fee=20.0,
        include_road_tax=True,
        include_runner_fee=True,
        ncd_percentage=55.0,
        created_by_id=user.id,
    )
    db_session.add(tenure)
    db_session.flush()

    # Check _resolve_comparison_benefits directly with LLP/LLOP Not Included + newline add-on isolation
    resolved = _resolve_comparison_benefits(
        db_session,
        session=None,
        company_id=comp.id,
        f={
            "coverage_type": {"value": "Comprehensive", "status": "confirmed"},
            "llp": {"value": "Not Included", "status": "manual_override"},
            "llop": {"value": "Not Included", "status": "manual_override"},
            "special_perils": {"value": "Not Included", "status": "manual_override"},
            "extra_benefits": {
                "value": "Special Perils: Not Included\nStrike, Riot & Civil Commotion (SRCC): Included",
                "status": "confirmed",
            },
        },
    )
    assert resolved["llp"] in (None, "Not Included")
    assert resolved["llop"] in (None, "Not Included")
    assert resolved["llp_llop"] in (None, "Not Included")
    assert "LLP" not in resolved["canonical_perils"]
    assert "LLOP" not in resolved["canonical_perils"]
    assert resolved["extra_addons"].get("srcc") == "Yes"
    assert "SRCC" in resolved["canonical_perils"]
    assert "FLOOD" not in resolved["canonical_perils"]

    # Seed Cover Note in tenure and verify Box 2 Workspace edit updates tenure.won_premium AND Cover Note riders sync chips
    _, cn_draft = _create_covernote_or_quote_session(
        db_session,
        owner_id=user.id,
        batch_id=batch.id,
        tenure=tenure,
        company=comp,
        doc_type="covernote",
        sum_insured=95000.0,
        motor_premium=1500.0,
        total_payable=1610.0,
        start_dt=tenure.coverage_start_date,
        end_dt=tenure.coverage_end_date,
        policy_no="MSIG-CN-1",
    )
    db_session.commit()

    # 1. Cover Note rider edit adds windscreen + SRCC -> canonical_perils updates too
    patched = sync_and_update_covernote(
        db_session,
        tenure.id,
        {
            "special_perils": "Included",
            "windscreen_sum_insured": 1200.0,
            "extra_addons": {"srcc": "Yes"},
        },
        user_id=user.id,
    )
    perils_after = patched["covernote_policy"]["canonical_perils"]
    assert "FLOOD" in perils_after
    assert "WINDSCREEN" in perils_after
    assert "SRCC" in perils_after

    # 2. Quotation Workspace patch on Cover Note premium syncs tenure.won_premium
    db_session.refresh(cn_draft)
    apply_workspace_patch(
        db_session,
        user=user,
        draft_id=cn_draft.id,
        base_revision=cn_draft.revision,
        operations=[{"op": "scalar_decision", "field": "premium", "decision": "edit", "value": "1600.00"}],
    )
    db_session.refresh(tenure)
    # motor_premium=1600 + road_tax=90 + runner_fee=20 = 1710.00
    assert float(tenure.won_premium) == pytest.approx(1710.0)


def test_unchecked_fees_preserved_and_no_double_discount_on_covernote_edit(db_session: Session):
    """Unchecked road_tax preserves raw value; gross total_payable edit does not double-discount."""
    user = User(id=new_id(), email="staff4@rl.local", name="FeeTester", password_hash="x", role="staff")
    comp = InsuranceCompany(id=new_id(), name="RHB", slug="rhb", detection_phrases=["RHB"])
    db_session.add_all([user, comp])
    db_session.flush()

    batch = Batch(id=new_id(), owner_id=user.id, name="Fee Parity", status=RecordStatus.READY.value)
    vehicle = TrackedVehicle(id=new_id(), vehicle_no="FEE909", car_brand="PROTON", car_model="X50", manufacture_year=2023)
    db_session.add_all([batch, vehicle])
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="FEE909",
        customer_name="SITI NURHALIZA",
        coverage_start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
        expiry_month="2025-12",
        road_tax=90.0,
        runner_fee=20.0,
        include_road_tax=False,
        include_runner_fee=True,
        motor_discount_pct=10.0,
        created_by_id=user.id,
    )
    db_session.add(tenure)
    db_session.flush()

    _create_covernote_or_quote_session(
        db_session,
        owner_id=user.id,
        batch_id=batch.id,
        tenure=tenure,
        company=comp,
        doc_type="covernote",
        sum_insured=75000.0,
        motor_premium=1000.0,
        total_payable=920.0,  # (1000 * 0.9) + 0 + 20 = 920
        start_dt=tenure.coverage_start_date,
        end_dt=tenure.coverage_end_date,
        policy_no="RHB-001",
    )
    db_session.commit()

    # Edit windscreen -> raw tenure.road_tax (90.0) must NOT be zeroed out even though include_road_tax is False
    res1 = sync_and_update_covernote(db_session, tenure.id, {"windscreen_sum_insured": 800.0}, user_id=user.id)
    db_session.refresh(tenure)
    assert float(tenure.road_tax) == pytest.approx(90.0)
    assert tenure.include_road_tax is False
    assert res1["covernote_policy"]["windscreen_sum_insured"] == pytest.approx(800.0)

    # Gross total_payable edit (920 with only runner_fee=20 included -> gross motor=900 -> discounted total = 830)
    res2 = sync_and_update_covernote(
        db_session,
        tenure.id,
        {"total_payable": 920.0, "is_net_total_payable": False},
        user_id=user.id,
    )
    cn = res2["covernote_policy"]
    assert cn["motor_premium"] == pytest.approx(900.0)
    assert cn["total_payable"] == pytest.approx(920.0)
    assert cn["net_total_payable"] == pytest.approx(830.0)


def test_upload_timeline_policy_creates_earlier_year_without_overwriting_existing(db_session: Session):
    """POST /comparison/{tenure_id}/upload-timeline-policy targets target_year=2023 without overwriting 2024."""
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    user = User(id=new_id(), email="admin_tl@rl.local", name="Admin TL", password_hash="x", role=Role.ADMIN.value)
    comp = InsuranceCompany(id=new_id(), name="Allianz", slug="allianz", detection_phrases=["Allianz"])
    db_session.add_all([user, comp])
    db_session.flush()

    batch = Batch(id=new_id(), owner_id=user.id, name="TL Upload", status=RecordStatus.READY.value)
    vehicle = TrackedVehicle(id=new_id(), vehicle_no="TLU2025", car_brand="HONDA", car_model="HR-V")
    db_session.add_all([batch, vehicle])
    db_session.flush()

    t2024 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="TLU2025",
        customer_name="LIM WEI JIE",
        coverage_start_date=datetime(2024, 4, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 3, 31, tzinfo=timezone.utc),
        expiry_month="2025-03",
        road_tax=70.0,
        runner_fee=20.0,
        created_by_id=user.id,
    )
    t2025 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="TLU2025",
        customer_name="LIM WEI JIE",
        previous_tenure_id=t2024.id,
        coverage_start_date=datetime(2025, 4, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 3, 31, tzinfo=timezone.utc),
        expiry_month="2026-03",
        road_tax=70.0,
        runner_fee=20.0,
        created_by_id=user.id,
    )
    db_session.add_all([t2024, t2025])
    db_session.flush()

    cn2024, _ = _create_covernote_or_quote_session(
        db_session,
        owner_id=user.id,
        batch_id=batch.id,
        tenure=t2024,
        company=comp,
        doc_type="covernote",
        sum_insured=88000.0,
        motor_premium=1350.0,
        total_payable=1440.0,
        start_dt=t2024.coverage_start_date,
        end_dt=t2024.coverage_end_date,
        policy_no="EXISTING-2024-CN",
    )
    db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: user
    app.dependency_overrides[settings_dep] = lambda: SimpleNamespace()

    async def _fake_queued_upload(db, settings, *, owner_id, upload, idempotency_key, enhanced_reading=False, is_test=False, tenure_id=None):
        t_target = db.get(InsuranceTenure, tenure_id)
        sess, _ = _create_covernote_or_quote_session(
            db,
            owner_id=owner_id,
            batch_id=batch.id,
            tenure=t_target,
            company=comp,
            doc_type="covernote",
            sum_insured=94000.0,
            motor_premium=1500.0,
            total_payable=1590.0,
            start_dt=datetime(2023, 4, 1, tzinfo=timezone.utc),
            end_dt=datetime(2024, 3, 31, tzinfo=timezone.utc),
            policy_no="UPLOADED-2023-CN",
        )
        db.commit()
        return SimpleNamespace(session=sess, uploaded_file=sess.uploaded_file, job=None)

    with patch("app.api.routers.comparison.create_queued_upload", side_effect=_fake_queued_upload):
        with TestClient(app) as client:
            resp = client.post(
                f"/api/comparison/{t2025.id}/upload-timeline-policy",
                data={"direction": "previous", "target_year": "2023"},
                files={"file": ("policy_2023.pdf", b"%PDF-1.4 mock", "application/pdf")},
            )
    assert resp.status_code == 200, resp.text

    # Ensure 2024 remained intact and 2023 is added behind it
    db_session.refresh(t2024)
    assert t2024.covernote_session_id == cn2024.id
    assert t2024.policy_number == "EXISTING-2024-CN"

    comp_payload = get_marketing_comparison(db_session, t2025.id)
    prev_years = [c["year"] for c in comp_payload["policy_timeline"]["previous_policies"]]
    assert prev_years == [2024, 2023]
    card_2023 = comp_payload["policy_timeline"]["previous_policies"][1]
    assert card_2023["policy_number"] == "UPLOADED-2023-CN"


def test_single_editor_lock_423_and_control_handover(db_session: Session):
    """User #1 holds edit lock ('Upper Hand'); User #2 gets 423 until transfer or release."""
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    u1 = User(id=new_id(), email="u1@rl.local", name="Alice First", password_hash="x", role=Role.STAFF.value)
    u2 = User(id=new_id(), email="u2@rl.local", name="Bob Second", password_hash="x", role=Role.STAFF.value)
    comp = InsuranceCompany(id=new_id(), name="Tokio Marine", slug="tokio", detection_phrases=["Tokio"])
    db_session.add_all([u1, u2, comp])
    db_session.flush()

    vehicle = TrackedVehicle(id=new_id(), vehicle_no="LOCK777", car_brand="BMW", car_model="320i")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="LOCK777",
        customer_name="LOCK OWNER",
        coverage_start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
        expiry_month="2025-12",
        road_tax=90.0,
        runner_fee=20.0,
        created_by_id=u1.id,
    )
    db_session.add(tenure)
    db_session.flush()

    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_id=comp.id,
        company_name="Tokio Marine",
        sum_insured=100000.0,
        motor_premium=2000.0,
        total_payable=2110.0,
    )
    db_session.add(entry)
    db_session.commit()

    active_user = {"current": u1}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: active_user["current"]
    app.dependency_overrides[settings_dep] = lambda: SimpleNamespace()

    with TestClient(app) as client:
        # 1. User 1 opens workspace and claims Upper Hand
        r_p1 = client.post(
            "/api/realtime/presence",
            json={"scope": "comparison", "resource_id": tenure.id, "tab_id": "tab-u1"},
        )
        assert r_p1.status_code == 200
        assert r_p1.json()["lock_owner_id"] == u1.id

        # User 1 can mutate entry
        r_ok1 = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            json={"notes": "Edited by Alice"},
        )
        assert r_ok1.status_code == 200

        # 2. User 2 opens workspace -> read-only mode & blocked by 423 Locked
        active_user["current"] = u2
        r_p2 = client.post(
            "/api/realtime/presence",
            json={"scope": "comparison", "resource_id": tenure.id, "tab_id": "tab-u2"},
        )
        assert r_p2.status_code == 200
        assert r_p2.json()["lock_owner_id"] == u1.id
        # Lock owner (Alice) is ordered first; Bob is second viewer
        assert r_p2.json()["active_editors"][0]["user_id"] == u1.id
        assert any(e["user_id"] == u2.id for e in r_p2.json()["active_editors"])

        r_blocked = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            json={"notes": "Bob shouldn't save yet"},
        )
        assert r_blocked.status_code == 423

        # User 2 requests control
        r_req = client.post(
            "/api/realtime/lock/request",
            json={"scope": "comparison", "resource_id": tenure.id},
        )
        assert r_req.status_code == 200
        assert any(req["requester_id"] == u2.id for req in r_req.json()["pending_requests"])

        # 3. User 1 hands over control to User 2
        active_user["current"] = u1
        r_xfer = client.post(
            "/api/realtime/lock/transfer",
            json={"scope": "comparison", "resource_id": tenure.id, "target_user_id": u2.id},
        )
        assert r_xfer.status_code == 200
        assert r_xfer.json()["lock_owner_id"] == u2.id

        # Now User 1 gets 423, and User 2 gets 200
        r_u1_blocked = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            json={"notes": "Alice lost lock"},
        )
        assert r_u1_blocked.status_code == 423

        active_user["current"] = u2
        r_ok2 = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            json={"notes": "Edited by Bob after handover"},
        )
        assert r_ok2.status_code == 200

        # 4. User 2 releases lock -> anyone leaving leaves lock available
        r_rel = client.post(
            "/api/realtime/lock/release",
            json={"scope": "comparison", "resource_id": tenure.id},
        )
        assert r_rel.status_code == 200

        active_user["current"] = u1
        client.post(
            "/api/realtime/presence",
            json={"scope": "comparison", "resource_id": tenure.id, "tab_id": "tab-u1"},
        )
        r_ok3 = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            json={"notes": "Alice reclaimed after release"},
        )
        assert r_ok3.status_code == 200
