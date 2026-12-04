"""Consolidated domain tests for unplated (`N/A` + chassis anchor) identity and workspace manual control."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("APP_ENV", "test")

from app.api import routes  # noqa: E402
from app.api.deps import current_user, get_db  # noqa: E402
from app.core.errors import AppError, register_error_handlers  # noqa: E402
from app.models.tables import (  # noqa: E402
    Base,
    Batch,
    CustomerAccount,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    VehiclePlateHistory,
    new_id,
)
from app.rendering.benefit_schedule_renderer import render_design2_schedule_pages  # noqa: E402
from app.rendering.template_renderer_design2 import render_design2_html  # noqa: E402
from app.services.insurance_tenure_service import (  # noqa: E402
    compute_quotation_content_hash,
    resolve_or_create_tenure,
)
from app.services.marketing_comparison.whatsapp_teaser_ai import (  # noqa: E402
    _deterministic_compile_template,
    _scrub_leaked_identifiers,
)
from app.services.marketing_comparison.whatsapp_teaser_factpack import build_teaser_fact_pack  # noqa: E402
from app.services.marketing_comparison_service import read_marketing_comparison  # noqa: E402
from app.services.vehicle_plate_amendment_service import amend_vehicle_plate_by_chassis  # noqa: E402
from app.services.workspace_service import apply_workspace_patch, build_workspace_snapshot  # noqa: E402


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
        engine.dispose()


@pytest.fixture
def staff_user(db_session: Session) -> User:
    user = User(
        id=new_id(),
        email="manual-control@risklocker.local",
        password_hash="dummy_hash",
        name="Staff Reviewer",
        role="staff",
        status="active",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def client(db_session: Session, staff_user: User):
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: staff_user
    with TestClient(app) as c:
        yield c


def _make_session_draft(
    db: Session,
    *,
    owner_id: str,
    tenure_id: str | None = None,
    fields: dict | None = None,
    revision: int = 1,
) -> tuple[SessionModel, QuotationDraft]:
    batch = Batch(id=new_id(), name="Test Batch", owner_id=owner_id)
    db.add(batch)
    db.flush()

    upload = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=owner_id,
        original_filename="quote.pdf",
        content_type="application/pdf",
        storage_path="source/quote.pdf",
        storage_status="available",
        security_scan={"result": "clean"},
        size_bytes=123,
        status="ready",
    )
    db.add(upload)
    db.flush()

    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=upload.id,
        owner_id=owner_id,
        revision=revision,
        fields=fields or {
            "customer_name": {"value": "TAN AH KOW", "status": "ready", "message": ""},
            "vehicle_no": {"value": "N/A", "status": "ready", "message": ""},
            "insurance_company": {"value": "Allianz General Insurance Company (Malaysia) Berhad", "status": "ready", "message": ""},
            "car_model": {"value": "BYD Seal", "status": "ready", "message": ""},
            "cover_period": {"value": "01-06-2026 TO 31-05-2027", "status": "ready", "message": ""},
            "coverage_type": {"value": "Comprehensive", "status": "ready", "message": ""},
            "ncd_percent": {"value": "25.00%", "status": "ready", "message": ""},
            "valuation_type": {"value": "Market Value", "status": "ready", "message": ""},
            "excess_amount": {"value": "0.00", "status": "ready", "message": ""},
            "coverage_amount": {"value": "150000.00", "status": "ready", "message": ""},
            "premium": {"value": "3200.00", "status": "ready", "message": ""},
            "roadtax": {"value": "0.00", "status": "ready", "message": ""},
            "service_fee": {"value": "0.00", "status": "ready", "message": ""},
            "total_amount": {"value": "3200.00", "status": "ready", "message": ""},
            "valid_until": {"value": "31-12-2026", "status": "ready", "message": ""},
            "chassis_no": {"value": "LC0CE4BC9P0111111", "status": "ready", "message": ""},
            "engine_no": {"value": "ENG99887766", "status": "ready", "message": ""},
        },
        scalar_decisions={},
        display_options={},
        warnings=[],
        status="ready",
    )
    db.add(draft)
    db.flush()

    session = SessionModel(
        id=new_id(),
        owner_id=owner_id,
        uploaded_file_id=upload.id,
        draft_id=draft.id,
        tenure_id=tenure_id,
        status="active",
        detected_company="Allianz",
    )
    db.add(session)
    db.commit()
    return session, draft


def test_two_unplated_cars_isolated_by_chassis_and_na_display(db_session: Session):
    t1 = resolve_or_create_tenure(
        db_session,
        vehicle_no="N/A",
        customer_name="Alice Lim",
        start_date="2026-06-01",
        end_date="2027-05-31",
        chassis_no="CHASSISAAA0000001",
        engine_no="ENGAAA001",
    )
    t2 = resolve_or_create_tenure(
        db_session,
        vehicle_no="N/A",
        customer_name="Bob Tan",
        start_date="2026-06-01",
        end_date="2027-05-31",
        chassis_no="CHASSISBBB0000002",
        engine_no="ENGBBB002",
    )
    db_session.commit()

    assert t1.vehicle_no == "N/A"
    assert t2.vehicle_no == "N/A"
    assert t1.tracked_vehicle_id != t2.tracked_vehicle_id

    tv1 = db_session.get(TrackedVehicle, t1.tracked_vehicle_id)
    tv2 = db_session.get(TrackedVehicle, t2.tracked_vehicle_id)
    assert tv1 is not None and tv2 is not None
    assert tv1.vehicle_no is None and tv1.is_provisional is True
    assert tv2.vehicle_no is None and tv2.is_provisional is True
    assert tv1.chassis_no == "CHASSISAAA0000001"
    assert tv2.chassis_no == "CHASSISBBB0000002"

    h1 = compute_quotation_content_hash(
        {
            "vehicle_no": "N/A",
            "chassis_no": "CHASSISAAA0000001",
            "insurance_company": "Allianz",
            "total_amount": "3200.00",
            "coverage_amount": "150000.00",
            "cover_period": "01-06-2026 TO 31-05-2027",
        }
    )
    h2 = compute_quotation_content_hash(
        {
            "vehicle_no": "N/A",
            "chassis_no": "CHASSISBBB0000002",
            "insurance_company": "Allianz",
            "total_amount": "3200.00",
            "coverage_amount": "150000.00",
            "cover_period": "01-06-2026 TO 31-05-2027",
        }
    )
    assert h1 != h2


def test_amend_unplated_to_real_plate_and_unplate_back_to_na(db_session: Session, staff_user: User):
    tenure = resolve_or_create_tenure(
        db_session,
        vehicle_no="N/A",
        customer_name="Alice Lim",
        start_date="2026-06-01",
        end_date="2027-05-31",
        chassis_no="CHASSISAAA0000001",
        created_by_id=staff_user.id,
    )
    session, draft = _make_session_draft(db_session, owner_id=staff_user.id, tenure_id=tenure.id)

    # 1. Assign real plate later
    res_assign = amend_vehicle_plate_by_chassis(
        db_session,
        new_plate="JSR 3311",
        chassis_no="CHASSISAAA0000001",
        tenure_id=tenure.id,
        mode="correction",
        user_id=staff_user.id,
    )
    db_session.commit()
    db_session.refresh(tenure)
    db_session.refresh(draft)
    tv = db_session.get(TrackedVehicle, tenure.tracked_vehicle_id)

    assert res_assign["new_plate"] == "JSR3311"
    assert tv is not None
    assert tv.vehicle_no == "JSR3311"
    assert tv.is_provisional is False
    assert tenure.vehicle_no == "JSR3311"
    assert draft.fields["vehicle_no"]["value"] == "JSR3311"

    # 2. Unplate back to N/A while keeping plate history
    res_unplate = amend_vehicle_plate_by_chassis(
        db_session,
        new_plate="N/A",
        chassis_no="CHASSISAAA0000001",
        tenure_id=tenure.id,
        mode="correction",
        user_id=staff_user.id,
    )
    db_session.commit()
    db_session.refresh(tenure)
    db_session.refresh(draft)
    db_session.refresh(tv)

    assert res_unplate["new_plate"] == "N/A"
    assert tv.vehicle_no is None
    assert tv.is_provisional is True
    assert tenure.vehicle_no == "N/A"
    assert draft.fields["vehicle_no"]["value"] == "N/A"
    history = list(
        db_session.scalars(
            select(VehiclePlateHistory).where(VehiclePlateHistory.tracked_vehicle_id == tv.id)
        ).all()
    )
    assert any(h.plate_no == "JSR3311" for h in history)


def test_ledger_plate_filter_api_separates_plated_and_unplated(client: TestClient, db_session: Session, staff_user: User):
    unplated = resolve_or_create_tenure(
        db_session,
        vehicle_no="N/A",
        customer_name="Unplated Owner",
        start_date="2026-07-01",
        end_date="2027-06-30",
        chassis_no="CHASSISUNPLATED01",
        created_by_id=staff_user.id,
    )
    plated = resolve_or_create_tenure(
        db_session,
        vehicle_no="VAA 8899",
        customer_name="Plated Owner",
        start_date="2026-07-01",
        end_date="2027-06-30",
        chassis_no="CHASSISPLATED0002",
        created_by_id=staff_user.id,
    )
    db_session.commit()

    res_unplated = client.get("/api/tenures?year=2026&plate_filter=unplated")
    assert res_unplated.status_code == 200
    items_unplated = res_unplated.json()["items"]
    assert [it["id"] for it in items_unplated] == [unplated.id]
    assert items_unplated[0]["vehicle_no"] == "N/A"
    assert items_unplated[0]["is_plate_undetected"] is True
    assert items_unplated[0]["is_provisional"] is True

    res_plated = client.get("/api/tenures?year=2026&plate_filter=plated")
    assert res_plated.status_code == 200
    items_plated = res_plated.json()["items"]
    assert [it["id"] for it in items_plated] == [plated.id]
    assert items_plated[0]["vehicle_no"] == "VAA8899"
    assert items_plated[0]["is_plate_undetected"] is False

    res_sum_unplated = client.get("/api/tenures/stage-summary?year=2026&plate_filter=unplated")
    assert res_sum_unplated.status_code == 200
    assert res_sum_unplated.json()["total"] == 1


def test_comparison_and_whatsapp_teaser_show_na_never_chassis(db_session: Session, staff_user: User):
    tenure = resolve_or_create_tenure(
        db_session,
        vehicle_no="N/A",
        customer_name="Tan Ah Kow",
        start_date="2026-06-01",
        end_date="2027-05-31",
        chassis_no="LC0CE4BC9P0111111",
        engine_no="ENG99887766",
        created_by_id=staff_user.id,
    )
    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_name="Allianz",
        sum_insured=Decimal("150000.00"),
        valuation_type="market_value",
        motor_premium=Decimal("3200.00"),
        total_payable=Decimal("3200.00"),
        excess=Decimal("0.00"),
        is_recommended=True,
    )
    db_session.add(entry)
    db_session.commit()

    payload = read_marketing_comparison(db_session, tenure.id)
    assert payload["tenure"]["vehicle_no"] == "N/A"
    assert payload["tenure"]["is_plate_undetected"] is True
    assert payload["tenure"]["chassis_no"] == "LC0CE4BC9P0111111"

    fact_pack = build_teaser_fact_pack(payload)
    assert fact_pack["plate"] == "N/A"
    assert "LC0CE4BC9P0111111" not in fact_pack["plate"]

    # Deterministic template compiler and scrubber must NOT turn literal N/A into {{plate}}
    sample = "Vehicle: N/A | Tan Ah Kow | Coverage N/A option available"
    tpl, _ = _deterministic_compile_template(sample, fact_pack)
    scrubbed = _scrub_leaked_identifiers(sample, fact_pack)
    assert "{{plate}}" not in tpl
    assert "{{plate}}" not in scrubbed
    assert "N/A" in tpl and "N/A" in scrubbed


def test_workspace_manual_control_presets_clear_values_and_dual_eye_visibility(
    db_session: Session,
    staff_user: User,
):
    tenure = resolve_or_create_tenure(
        db_session,
        vehicle_no="N/A",
        customer_name="TAN AH KOW",
        start_date="2026-06-01",
        end_date="2027-05-31",
        chassis_no="LC0CE4BC9P0111111",
        engine_no="ENG99887766",
        created_by_id=staff_user.id,
    )
    session, draft = _make_session_draft(db_session, owner_id=staff_user.id, tenure_id=tenure.id)

    # 1. Invalid garbage date still raises 422
    with pytest.raises(AppError) as exc_info:
        apply_workspace_patch(
            db_session,
            staff_user,
            draft.id,
            base_revision=draft.revision,
            operations=[{"op": "scalar_decision", "field": "valid_until", "decision": "edit", "value": "not-a-date"}],
        )
    assert exc_info.value.status_code == 422

    # 2. Custom text "TBA" on vehicle_no + N/A / TBA / empty overrides on manual fields + dual-eye display_options
    res = apply_workspace_patch(
        db_session,
        staff_user,
        draft.id,
        base_revision=draft.revision,
        operations=[
            {"op": "scalar_decision", "field": "vehicle_no", "decision": "edit", "value": "TBA"},
            {"op": "scalar_decision", "field": "cover_period", "decision": "edit", "value": "TBA"},
            {"op": "scalar_decision", "field": "valid_until", "decision": "edit", "value": "N/A"},
            {"op": "scalar_decision", "field": "valuation_type", "decision": "edit", "value": "TBA"},
            {"op": "scalar_decision", "field": "coverage_type", "decision": "edit", "value": "Third Party Fire & Theft"},
            {"op": "scalar_decision", "field": "excess_amount", "decision": "edit", "value": ""},
            {"op": "scalar_decision", "field": "ncd_percent", "decision": "edit", "value": ""},
            {
                "op": "update_display_options",
                "options": {
                    "field_visibility": {
                        "vehicle_no": {"hide_row": True},
                        "cover_period": {"hide_value": True},
                    }
                },
            },
        ],
    )
    assert res["revision"] == 2

    # Ledger TrackedVehicle / Tenure remain N/A (TBA stays draft-only), and reload snapshot respects TBA
    db_session.refresh(tenure)
    tv = db_session.get(TrackedVehicle, tenure.tracked_vehicle_id)
    assert tenure.vehicle_no == "N/A"
    assert tv is not None and tv.vehicle_no is None

    snap = build_workspace_snapshot(db_session, staff_user, session.id)
    assert snap["fields"]["vehicle_no"]["value"] == "TBA"
    assert snap["fields"]["cover_period"]["value"] == "TBA"
    assert snap["fields"]["valid_until"]["value"] == "N/A"
    assert snap["fields"]["excess_amount"]["value"] == ""
    assert snap["fields"]["ncd_percent"]["value"] == ""
    assert snap["display_options"]["field_visibility"] == {
        "vehicle_no": {"hide_row": True, "hide_value": False},
        "cover_period": {"hide_row": False, "hide_value": True},
    }

    # 3. Design 2 HTML + Benefit Schedule HTML honor hide_row vs hide_value and NEVER leak chassis/engine
    import re as _re

    draft_fields = {k: {"value": v["value"]} for k, v in snap["fields"].items()}
    html_hidden = render_design2_html(
        draft_fields,
        render_context={"display_options": snap["display_options"]},
    )
    html_text_only = _re.sub(r'src="data:[^"]+"', "", html_hidden)
    assert "Vehicle No :" not in html_text_only
    # Cover Period has hide_value=True: label remains visible, value ("TBA") is suppressed on that row
    period_match = _re.search(
        r"Period Of Insurance.*?<div class=\"spec-value\"[^>]*>(.*?)</div>",
        html_text_only,
        flags=_re.DOTALL,
    )
    assert period_match is not None
    assert period_match.group(1).strip() == ""
    assert "Period Of Insurance" in html_text_only
    # Valuation Type was set to "TBA" and NOT hidden -> still displays cleanly
    assert "TBA" in html_text_only
    assert "LC0CE4BC9P0111111" not in html_text_only
    assert "ENG99887766" not in html_text_only

    # Unplated visible Design 2 render shows "Vehicle No :" and "N/A", never chassis/engine
    na_fields = dict(draft_fields)
    na_fields["vehicle_no"] = {"value": "N/A"}
    html_visible_na = _re.sub(
        r'src="data:[^"]+"',
        "",
        render_design2_html(na_fields, render_context={"display_options": {"field_visibility": {}}}),
    )
    assert "Vehicle No :" in html_visible_na
    assert "N/A" in html_visible_na
    assert "LC0CE4BC9P0111111" not in html_visible_na
    assert "ENG99887766" not in html_visible_na

    sched_pages = render_design2_schedule_pages(
        draft_fields,
        render_context={
            "display_options": snap["display_options"],
            "current_benefits": [{"id": "towing", "label": "Towing", "value": "Unlimited", "is_extra": True}],
        },
    )
    sched_html = "\n".join(sched_pages)
    assert "Vehicle:" not in sched_html
    assert "LC0CE4BC9P0111111" not in sched_html

    # 4. Amending vehicle_no to real plate in workspace syncs cleanly to Ledger
    apply_workspace_patch(
        db_session,
        staff_user,
        draft.id,
        base_revision=snap["revision"],
        operations=[
            {"op": "scalar_decision", "field": "vehicle_no", "decision": "edit", "value": "JSR 3311"},
            {"op": "update_display_options", "options": {"field_visibility": {}}},
        ],
    )
    db_session.refresh(tenure)
    db_session.refresh(tv)
    assert tenure.vehicle_no == "JSR3311"
    assert tv.vehicle_no == "JSR3311"
    assert tv.is_provisional is False
