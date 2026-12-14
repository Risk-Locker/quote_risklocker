"""Hermetic API tests for /comparison endpoints."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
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
from app.core.errors import register_error_handlers
from app.models.tables import (
    AppSetting,
    Base,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TrackedVehicle,
    User,
    new_id,
)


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
def client(db_session: Session):
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    admin = User(
        id=str(uuid4()),
        name="Admin Tester",
        email="admin@risklocker.local",
        password_hash="mock",
        role="admin",
    )
    db_session.add(admin)
    db_session.flush()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: admin

    with TestClient(app) as test_client:
        yield test_client


def test_comparison_api_crud_and_teaser(client: TestClient, db_session: Session):
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="JWK9488",
        car_brand="Perodua",
        car_model="Aruz 1.5 AV",
        engine_cc="1496 CC",
    )
    db_session.add(vehicle)

    tenure = InsuranceTenure(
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
    )
    db_session.add(tenure)
    db_session.commit()

    # 1. GET /api/comparison/{tenure_id}
    res = client.get(f"/api/comparison/{tenure.id}")
    assert res.status_code == 200
    data = res.json()
    assert data["tenure"]["vehicle_no"] == "JWK9488"
    assert data["tenure"]["fixed_costs_total"] == 120.0

    # 2. POST /api/comparison/{tenure_id}/entry (Add manual quote)
    entry_payload = {
        "company_name": "Etiqa Insurance",
        "sum_insured": 56000.0,
        "valuation_type": "market_value",
        "motor_premium": 1110.40,
        "towing_limit": "Unlimited",
        "agreed_value": False,
        "waiver_betterment": False,
        "excess": 0.0,
        "is_recommended": False,
        "is_manual": True,
    }
    res_entry = client.post(f"/api/comparison/{tenure.id}/entry", json=entry_payload)
    assert res_entry.status_code == 200
    data_entry = res_entry.json()
    assert len(data_entry["entries"]) == 1
    added_entry = data_entry["entries"][0]
    assert added_entry["company_name"] == "Etiqa Insurance"
    assert added_entry["total_payable"] == 1110.40 + 120.0  # 1230.40

    # 3. POST /api/comparison/{tenure_id}/fixed-costs
    res_fixed = client.post(
        f"/api/comparison/{tenure.id}/fixed-costs",
        json={"road_tax": 80.0, "runner_fee": 60.0},
    )
    assert res_fixed.status_code == 200
    data_fixed = res_fixed.json()
    assert data_fixed["tenure"]["fixed_costs_total"] == 140.0
    assert data_fixed["entries"][0]["total_payable"] == 1110.40 + 140.0

    # 4. GET /api/comparison/{tenure_id}/whatsapp-teaser
    res_teaser = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser")
    assert res_teaser.status_code == 200
    teaser_data = res_teaser.json()
    assert "JWK9488" in teaser_data["teaser_text"]
    assert "Etiqa Insurance" in teaser_data["teaser_text"]

    # 5. POST /api/comparison/{tenure_id}/winner (Select winner)
    res_winner = client.post(
        f"/api/comparison/{tenure.id}/winner",
        json={"entry_id": added_entry["id"]},
    )
    assert res_winner.status_code == 200
    winner_data = res_winner.json()
    assert winner_data["status"] == "success"
    assert winner_data["is_recommended"] is True
    assert winner_data["winning_company"] == "Etiqa Insurance"
    assert winner_data["draft_id"] is not None

    # 5b. POST /api/comparison/{tenure_id}/winner (Deselect/unclick winner)
    res_unpick = client.post(
        f"/api/comparison/{tenure.id}/winner",
        json={"entry_id": added_entry["id"]},
    )
    assert res_unpick.status_code == 200
    assert res_unpick.json()["is_recommended"] is False
    assert res_unpick.json()["selected_count"] == 0

    # 6. DELETE /api/comparison/{tenure_id}/entry/{entry_id}
    res_del = client.delete(f"/api/comparison/{tenure.id}/entry/{added_entry['id']}")
    assert res_del.status_code == 200
    assert len(res_del.json()["entries"]) == 0


def test_comparison_upload_quote_api(client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch):
    vehicle = TrackedVehicle(vehicle_no="WXY9999", car_model="Toyota Camry")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WXY9999",
        customer_name="TEST CLIENT",
        coverage_start_date=datetime(2026, 9, 28, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 27, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="draft",
        road_tax=200.0,
        runner_fee=10.0,
    )
    db_session.add(tenure)
    db_session.commit()

    # Upload quote to non-existent tenure returns 404
    res_404 = client.post(
        f"/api/comparison/{uuid4().hex}/upload-quote",
        files={"file": ("sample.pdf", b"%PDF-1.4 test bytes", "application/pdf")},
    )
    assert res_404.status_code == 404

    # Fake create_queued_upload that creates a real session in db_session
    async def fake_create(db, settings, **kwargs):
        sess = SessionModel(
            id=new_id(),
            owner_id=kwargs.get("owner_id", "user-1"),
            uploaded_file_id=new_id(),
            draft_id=new_id(),
            status="active",
            is_test=kwargs.get("is_test", False),
        )
        db.add(sess)
        db.commit()
        return SimpleNamespace(
            created=True,
            session=sess,
            job=SimpleNamespace(id="job-1"),
            uploaded_file=SimpleNamespace(id="file-1"),
            draft=SimpleNamespace(id="draft-1"),
        )

    from app.api.routers import comparison
    monkeypatch.setattr(comparison, "create_queued_upload", fake_create)

    # Upload quote with is_test=True
    res_test = client.post(
        f"/api/comparison/{tenure.id}/upload-quote",
        files={"file": ("sample.pdf", b"%PDF-1.4 test bytes", "application/pdf")},
        data={"is_test": "true"},
    )
    assert res_test.status_code == 200
    assert res_test.json()["status"] == "success"
    sess_id = res_test.json()["session_id"]
    sess = db_session.get(SessionModel, sess_id)
    assert sess is not None
    assert sess.is_test is True
    assert sess.tenure_id == tenure.id


def test_comparison_handles_whitespace_mismatch_without_unique_violation(client: TestClient, db_session: Session):
    """Ensure comparison endpoint never fails with UniqueViolation when vehicle_no has space variation."""
    vehicle = TrackedVehicle(vehicle_no="JDR 2263", car_model="MAZDA T3500")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="JDR2263",
        customer_name="TEST CLIENT",
        coverage_start_date=datetime(2026, 9, 28, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 9, 27, tzinfo=timezone.utc),
        expiry_month="2027-09",
        status="draft",
        road_tax=200.0,
        runner_fee=10.0,
    )
    db_session.add(tenure)
    db_session.commit()

    res = client.get(f"/api/comparison/{tenure.id}")
    assert res.status_code == 200
    data = res.json()
    assert data["tenure"] is not None
    assert data["tenure"]["id"] == tenure.id


def test_comparison_explicit_clear_engine_cc_and_ignore_legacy_garbage(client: TestClient, db_session: Session):
    """Clearing engine_cc persists empty string cleanly without resurrecting old garbage or 1496 CC."""
    owner_id = db_session.query(User.id).scalar() or new_id()
    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="BQR9011",
        car_brand="Isuzu",
        car_model="Isuzu NPR",
        engine_cc="Tempat Duduk Termasuk Pemandu",
    )
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="BQR9011",
        customer_name="SUCIYUMMY SDN BHD",
        coverage_start_date=datetime(2026, 11, 4, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 11, 3, tzinfo=timezone.utc),
        expiry_month="2027-11",
        status="draft",
        road_tax=0.0,
        runner_fee=0.0,
    )
    db_session.add(tenure)
    db_session.flush()

    file_id = new_id()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=file_id,
        owner_id=owner_id,
        fields={
            "vehicle_no": {"value": "BQR9011", "status": "ready"},
            "car_model": {"value": "Isuzu NPR", "status": "ready"},
            "vehicle_type": {"value": "Lorry", "status": "ready"},
            "engine_cc": {"value": "Tempat Duduk Termasuk Pemandu", "status": "check_needed"},
        },
        status="ready",
    )
    db_session.add(draft)
    sess = SessionModel(
        id=new_id(),
        owner_id=owner_id,
        tenure_id=tenure.id,
        tracked_vehicle_id=vehicle.id,
        uploaded_file_id=file_id,
        draft_id=draft.id,
        status="active",
        is_tenure_active=True,
    )
    db_session.add(sess)
    db_session.commit()

    # 1. GET comparison must sanitize invalid garbage to "" (never "Tempat Duduk..." or "1496 CC")
    res_get = client.get(f"/api/comparison/{tenure.id}")
    assert res_get.status_code == 200
    assert res_get.json()["tenure"]["engine_cc"] == ""

    # 2. Save explicit valid TON capacity -> persisted verbatim
    res_ton = client.post(
        f"/api/comparison/{tenure.id}/fixed-costs",
        json={"road_tax": 0.0, "runner_fee": 0.0, "engine_cc": "5 TON", "vehicle_type": "Lorry"},
    )
    assert res_ton.status_code == 200
    assert res_ton.json()["tenure"]["engine_cc"] == "5 TON"

    # 3. Clear engine_cc explicitly via "" -> stays "" across reloads
    res_clear = client.post(
        f"/api/comparison/{tenure.id}/fixed-costs",
        json={"road_tax": 0.0, "runner_fee": 0.0, "engine_cc": "", "vehicle_type": "Lorry"},
    )
    assert res_clear.status_code == 200
    assert res_clear.json()["tenure"]["engine_cc"] == ""

    res_reload = client.get(f"/api/comparison/{tenure.id}")
    assert res_reload.status_code == 200
    assert res_reload.json()["tenure"]["engine_cc"] == ""


def test_snapshot_preferences_get_returns_factory_defaults_readonly(
    client: TestClient,
    db_session: Session,
):
    res = client.get("/api/comparison/snapshot-preferences")
    assert res.status_code == 200
    body = res.json()
    assert body["template_id"] == "executive_v1"
    assert body["is_customized"] is False
    assert body["updated_by_name"] is None
    assert body["updated_by_email"] is None
    assert body["updated_at"] is None
    assert body["hidden_addons"] == {}
    assert body["visibility"]["llp"] is True
    assert body["visibility"]["llop"] is True
    assert body["visibility"]["valuation_badge"] is True
    assert [t["id"] for t in body["templates"]] == ["executive_v1"]

    # Strictly read-only: must not auto-insert any AppSetting row on GET
    assert db_session.get(AppSetting, "comparison_snapshot_default") is None


def test_snapshot_preferences_put_persists_globally_with_actor_attribution(
    db_session: Session,
):
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    staff_one = User(
        id=str(uuid4()),
        name="Aisyah Rahman",
        email="aisyah@risklocker.local",
        password_hash="mock",
        role="staff",
    )
    staff_two = User(
        id=str(uuid4()),
        name="Danial Lim",
        email="danial@risklocker.local",
        password_hash="mock",
        role="staff",
    )
    db_session.add_all([staff_one, staff_two])
    db_session.commit()

    active_user = {"user": staff_one}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: active_user["user"]

    with TestClient(app) as test_client:
        put_res = test_client.put(
            "/api/comparison/snapshot-preferences",
            json={
                "template_id": "executive_v1",
                "visibility": {
                    "llp": False,
                    "llop": False,
                    "valuation_badge": True,
                    "unknown_ignored_key": False,
                },
                "hidden_addons": {
                    "ehailing": True,
                    "srcc": False,
                },
            },
        )
        assert put_res.status_code == 200
        saved = put_res.json()
        assert saved["is_customized"] is True
        assert saved["updated_by_name"] == "Aisyah Rahman"
        assert saved["updated_by_email"] == "aisyah@risklocker.local"
        assert saved["updated_at"] is not None
        assert saved["visibility"]["llp"] is False
        assert saved["visibility"]["llop"] is False
        assert saved["visibility"]["towing"] is True
        assert "unknown_ignored_key" not in saved["visibility"]
        assert saved["hidden_addons"] == {"ehailing": True}

        # Verify committed in fresh session state and visible globally to a second team member
        db_session.expire_all()
        active_user["user"] = staff_two
        get_res = test_client.get("/api/comparison/snapshot-preferences")
        assert get_res.status_code == 200
        shared = get_res.json()
        assert shared["is_customized"] is True
        assert shared["updated_by_name"] == "Aisyah Rahman"
        assert shared["visibility"]["llp"] is False
        assert shared["visibility"]["llop"] is False
        assert shared["hidden_addons"] == {"ehailing": True}


def test_snapshot_preferences_rejects_invalid_template_and_viewer_role(
    db_session: Session,
):
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router, prefix="/api")

    viewer = User(
        id=str(uuid4()),
        name="Read Only Viewer",
        email="viewer@risklocker.local",
        password_hash="mock",
        role="viewer",
    )
    staff = User(
        id=str(uuid4()),
        name="Staff Editor",
        email="staff@risklocker.local",
        password_hash="mock",
        role="staff",
    )
    db_session.add_all([viewer, staff])
    db_session.commit()

    active_user = {"user": viewer}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: active_user["user"]

    with TestClient(app) as test_client:
        # Unrecognized/non-team role is rejected on both GET and PUT
        assert test_client.get("/api/comparison/snapshot-preferences").status_code == 403
        forbidden = test_client.put(
            "/api/comparison/snapshot-preferences",
            json={"template_id": "executive_v1", "visibility": {}, "hidden_addons": {}},
        )
        assert forbidden.status_code == 403

        # Staff cannot save an unknown template_id
        active_user["user"] = staff
        invalid_tpl = test_client.put(
            "/api/comparison/snapshot-preferences",
            json={"template_id": "nonexistent_v99", "visibility": {}, "hidden_addons": {}},
        )
        assert invalid_tpl.status_code == 422


def test_comparison_remarks_persistence_and_covernote_redetect(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify PATCH /comparison/{id}/remarks persists cleanly without touching ledger notes,
    and per-policy Re-detect accepts cover note sessions on the vehicle's tenure chain.
    """
    from app.models.tables import UploadedFile

    vehicle = TrackedVehicle(
        id=new_id(),
        vehicle_no="WXY1234",
        car_brand="Toyota",
        car_model="Vios 1.5",
        engine_cc="1496 CC",
    )
    db_session.add(vehicle)

    prev_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WXY1234",
        customer_name="Tan Mei Ling",
        coverage_start_date=datetime(2025, 1, 6, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 1, 5, tzinfo=timezone.utc),
        expiry_month="2026-01",
        status="won",
        notes="Ledger note must stay untouched",
        comment="Ledger comment must stay untouched",
    )
    curr_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        previous_tenure_id=prev_tenure.id,
        vehicle_no="WXY1234",
        customer_name="Tan Mei Ling",
        coverage_start_date=datetime(2026, 1, 6, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 1, 5, tzinfo=timezone.utc),
        expiry_month="2027-01",
        status="draft",
        notes="Current ledger note",
        comment="Current ledger comment",
    )
    db_session.add_all([prev_tenure, curr_tenure])
    db_session.flush()

    # 1. Save remarks via PATCH /api/comparison/{tenure_id}/remarks
    patch_res = client.patch(
        f"/api/comparison/{curr_tenure.id}/remarks",
        json={"remarks": "Check Etiqa windscreen rate\nClient prefers 0 excess"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["comparison_remarks"] == "Check Etiqa windscreen rate\nClient prefers 0 excess"

    # Verify committed in a fresh session state & ledger notes/comment untouched
    db_session.expire_all()
    reloaded = db_session.get(InsuranceTenure, curr_tenure.id)
    assert reloaded is not None
    assert reloaded.comparison_remarks == "Check Etiqa windscreen rate\nClient prefers 0 excess"
    assert reloaded.notes == "Current ledger note"
    assert reloaded.comment == "Current ledger comment"

    get_res = client.get(f"/api/comparison/{curr_tenure.id}")
    assert get_res.status_code == 200
    assert get_res.json()["tenure"]["comparison_remarks"] == "Check Etiqa windscreen rate\nClient prefers 0 excess"

    # 2. Per-policy Re-detect must accept an explicit covernote session on a linked previous tenure
    from app.models.tables import Batch

    admin_user = db_session.query(User).first()
    assert admin_user is not None
    batch = Batch(id=new_id(), owner_id=admin_user.id, name="Test Batch")
    db_session.add(batch)
    db_session.flush()
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin_user.id,
        original_filename="prev_covernote.pdf",
        content_type="application/pdf",
        size_bytes=1234,
        storage_sha256="b" * 64,
        storage_path="uploads/prev_covernote.pdf",
    )
    db_session.add(uf)
    db_session.flush()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=admin_user.id,
        fields={"insurance_company": {"value": "Allianz"}},
    )
    db_session.add(draft)
    db_session.flush()
    cn_sess = SessionModel(
        id=new_id(),
        owner_id=admin_user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=prev_tenure.id,
        tracked_vehicle_id=vehicle.id,
        detected_company="Allianz",
        document_type="covernote",
        status="ready",
    )
    db_session.add(cn_sess)
    prev_tenure.covernote_session_id = cn_sess.id
    db_session.commit()

    from app.services import redetect_job_service

    captured: dict[str, list[str]] = {}

    class _DummyThread:
        def __init__(self, target=None, args=(), daemon=True):
            captured["session_ids"] = list(args[3])

        def start(self):
            return None

    monkeypatch.setattr(redetect_job_service.threading, "Thread", _DummyThread)
    red_res = client.post(
        f"/api/comparison/{curr_tenure.id}/redetect",
        json={"session_id": cn_sess.id, "deep": True},
    )
    assert red_res.status_code == 200
    assert captured.get("session_ids") == [cn_sess.id]


def test_referred_case_upload_window_and_ledger_isolation(client: TestClient, db_session: Session, monkeypatch):
    """Ref PDFs upload cleanly across year-end renewal windows and never corrupt ledger/vehicle metadata."""
    from datetime import date, datetime, timezone
    from types import SimpleNamespace
    from app.extraction.referred_case import match_referred_case_tenure
    from app.models.tables import Batch, ExtractionRecord, QuotationDraft, UploadedFile
    from app.services.marketing_comparison_service import get_marketing_comparison

    vehicle = TrackedVehicle(
        vehicle_no="TJA7706",
        car_brand="OTHER COMMERCIAL",
        car_model="Suara Kekal Trailers ALL Models",
        vehicle_type="Lorry",
        manufacture_year=2024,
        engine_cc="35 TON",
        chassis_no="PL9CANSLL4C025204",
        engine_no=None,
    )
    db_session.add(vehicle)
    db_session.flush()

    jan_2027_tenure = InsuranceTenure(
        tracked_vehicle_id=vehicle.id,
        vehicle_no="TJA7706",
        customer_name="ZARIQ ZAKARIYA ENTERPRISE",
        coverage_start_date=datetime(2027, 1, 9, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 1, 8, tzinfo=timezone.utc),
        expiry_month="2028-01",
        status="draft",
        road_tax=0.0,
        runner_fee=20.0,
        include_road_tax=False,
        include_runner_fee=True,
    )
    db_session.add(jan_2027_tenure)
    db_session.commit()

    # 1. Direct upload of Dec-2026 Ref PDF into Jan-2027 renewal ledger must succeed
    async def fake_create(db, settings, **kwargs):
        sess = SessionModel(
            id=new_id(),
            owner_id=kwargs.get("owner_id", "user-1"),
            uploaded_file_id=new_id(),
            draft_id=new_id(),
            status="active",
            is_test=kwargs.get("is_test", False),
        )
        db.add(sess)
        db.commit()
        return SimpleNamespace(
            created=True,
            session=sess,
            job=SimpleNamespace(id="job-ref-1"),
            uploaded_file=SimpleNamespace(id="file-ref-1"),
            draft=SimpleNamespace(id="draft-ref-1"),
        )

    from app.api.routers import comparison

    monkeypatch.setattr(comparison, "create_queued_upload", fake_create)
    up_res = client.post(
        f"/api/comparison/{jan_2027_tenure.id}/upload-quote",
        files={"file": ("20261201_TJA7706_Ref_QBE.pdf", b"%PDF-1.4 ref bytes", "application/pdf")},
    )
    assert up_res.status_code == 200
    assert up_res.json()["status"] == "success"

    # 2. Standalone date-based matching finds the right open renewal ledger
    matched = match_referred_case_tenure(
        db_session,
        tracked_vehicle_id=vehicle.id,
        vehicle_no="TJA7706",
        filename_date=date(2026, 12, 1),
    )
    assert matched is not None
    assert matched.id == jan_2027_tenure.id

    # 3. Comparison sync must ignore garbage identity fields from a Ref session while displaying its pricing
    admin_user = db_session.query(User).first()
    assert admin_user is not None
    batch = Batch(id=new_id(), owner_id=admin_user.id, name="Ref Comp Batch")
    db_session.add(batch)
    db_session.flush()
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin_user.id,
        original_filename="20261201_TJA7706_Ref_QBE.pdf",
        content_type="application/pdf",
        size_bytes=100,
        storage_sha256="d" * 64,
        storage_path="uploads/ref_comp.pdf",
    )
    db_session.add(uf)
    db_session.flush()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=admin_user.id,
        fields={
            "insurance_company": {"value": "QBE", "status": "ready"},
            "customer_name": {"value": "SUMMARY", "status": "ready"},
            "engine_no": {"value": "Gross Premium", "status": "ready"},
            "coverage_amount": {"value": "135000.00", "status": "ready"},
            "motor_premium": {"value": "6376.33", "status": "ready"},
            "premium": {"value": "6376.33", "status": "ready"},
        },
        display_options={"is_referred_case": True},
    )
    db_session.add(draft)
    db_session.flush()
    ext = ExtractionRecord(
        id=new_id(),
        uploaded_file_id=uf.id,
        method_summary=[],
        raw_text="SUMMARY COMPREHENSIVE Sum Insured RM 135000.00 Total Payable RM 6376.33",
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
    db_session.add(ext)
    db_session.flush()
    ref_sess = SessionModel(
        id=new_id(),
        owner_id=admin_user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=jan_2027_tenure.id,
        tracked_vehicle_id=vehicle.id,
        detected_company="QBE",
        status="ready",
    )
    db_session.add(ref_sess)
    db_session.commit()

    comp = get_marketing_comparison(db_session, jan_2027_tenure.id, allow_commit=True)
    assert comp["tenure"]["customer_name"] == "ZARIQ ZAKARIYA ENTERPRISE"
    assert comp["tenure"]["engine_no"] in ("", None)
    ref_main_entry = next((e for e in comp["entries"] if e.get("session_id") == ref_sess.id), None)
    assert ref_main_entry is not None
    assert ref_main_entry["is_referred_case"] is True
    assert float(ref_main_entry["motor_premium"]) == 6376.33
    assert float(ref_main_entry["sum_insured"]) == 135000.0
    for expected_key in (
        "windscreen_sum_insured",
        "waiver_betterment",
        "betterment_display",
        "llp",
        "llop",
        "special_perils",
        "towing_limit",
        "extra_addons",
    ):
        assert expected_key in ref_main_entry
    assert any(
        re_entry.get("session_id") == ref_sess.id
        and float(re_entry["motor_premium"]) == 6376.33
        and float(re_entry["sum_insured"]) == 135000.0
        for re_entry in comp["ref_entries"]
    )

    # 3a. Inline editing Windscreen, Betterment Waiver, LLP, LLOP on a Ref card persists without mutating ledger
    patch_ref = client.patch(
        f"/api/comparison/{jan_2027_tenure.id}/entries/{ref_main_entry['id']}",
        json={
            "windscreen_sum_insured": 2500.0,
            "waiver_betterment": True,
            "betterment_mode": "waived",
            "llp": "Included",
            "llop": "Included",
            "expected_version": ref_main_entry.get("version") or 1,
        },
    )
    assert patch_ref.status_code == 200
    patch_body = patch_ref.json()
    assert float(patch_body["windscreen_sum_insured"]) == 2500.0
    assert patch_body["waiver_betterment"] is True
    assert patch_body["llp"] == "Included"
    assert patch_body["llop"] == "Included"

    # 3b. Opening the Ref quotation workspace hydrates customer & vehicle specs read-only from ledger
    ws_res = client.get(f"/api/sessions/{ref_sess.id}/workspace")
    assert ws_res.status_code == 200
    ws = ws_res.json()["workspace"]
    assert ws.get("is_referred_case") is True
    assert ws["fields"]["customer_name"]["value"] == "ZARIQ ZAKARIYA ENTERPRISE"
    assert ws["fields"]["vehicle_no"]["value"] == "TJA7706"
    assert ws["fields"]["chassis_no"]["value"] == "PL9CANSLL4C025204"

    db_session.expire_all()
    reloaded_tv = db_session.get(TrackedVehicle, vehicle.id)
    assert reloaded_tv is not None
    assert reloaded_tv.engine_no is None


def test_comparison_upload_modes_convert_ref_assign_ledger_and_manual_hardening(
    client: TestClient, db_session: Session, monkeypatch
):
    import io
    from PIL import Image
    from app.api.routers import comparison
    from app.models.tables import Batch, ExtractionRecord, UploadedFile
    from app.services.marketing_comparison_service import get_marketing_comparison

    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAA8899",
        chassis_no="CHSVAA88990001",
        engine_no="ENGVAA8899",
        car_brand="Toyota",
        car_model="Hilux 2.8",
    )
    db_session.add(tv)
    other_tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="VBB1122",
        chassis_no="CHSVBB11229999",
    )
    db_session.add(other_tv)
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="VAA8899",
        customer_name="ACME LOGISTICS SDN BHD",
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
        stage="Quotations",
    )
    db_session.add(tenure)
    db_session.commit()

    captured_calls: list[dict] = []

    async def fake_create(db, settings, **kwargs):
        captured_calls.append(kwargs)
        sess = SessionModel(
            id=new_id(),
            owner_id=kwargs.get("owner_id", "user-1"),
            uploaded_file_id=new_id(),
            draft_id=new_id(),
            status="active",
            is_test=kwargs.get("is_test", False),
        )
        db.add(sess)
        db.commit()
        return SimpleNamespace(
            created=True,
            session=sess,
            job=SimpleNamespace(id=new_id()),
            uploaded_file=SimpleNamespace(id=new_id()),
            draft=SimpleNamespace(id=new_id()),
        )

    monkeypatch.setattr(comparison, "create_queued_upload", fake_create)

    # 1. Far-off year + document_mode="ref" + PNG file upload inside ledger succeeds
    img_buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(200, 100, 50)).save(img_buf, format="PNG")
    up_res = client.post(
        f"/api/comparison/{tenure.id}/upload-quote",
        data={"document_mode": "ref"},
        files={"file": ("20291231_VAA8899_Quote.png", img_buf.getvalue(), "image/png")},
    )
    assert up_res.status_code == 200
    assert up_res.json()["status"] == "success"
    assert len(captured_calls) == 1
    assert captured_calls[0]["document_mode"] == "ref"
    assert captured_calls[0]["upload"].content_type == "image/png"
    assert captured_calls[0]["upload"].filename == "20291231_VAA8899_Quote.png"

    # 2. convert-ref toggles Ref <-> Normal Comparison quote
    admin_user = db_session.query(User).first()
    assert admin_user is not None
    batch = Batch(id=new_id(), owner_id=admin_user.id, name="Convert Batch")
    db_session.add(batch)
    db_session.flush()
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin_user.id,
        original_filename="VAA8899_Ref.pdf",
        content_type="application/pdf",
        size_bytes=50,
        storage_sha256="e" * 64,
        storage_path="uploads/convert_ref.pdf",
    )
    db_session.add(uf)
    db_session.flush()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=admin_user.id,
        fields={
            "insurance_company": {"value": "Etiqa", "status": "ready"},
            "coverage_amount": {"value": "95000.00", "status": "ready"},
            "motor_premium": {"value": "3120.00", "status": "ready"},
            "premium": {"value": "3120.00", "status": "ready"},
        },
        display_options={"is_referred_case": True},
    )
    db_session.add(draft)
    db_session.flush()
    db_session.add(
        ExtractionRecord(
            id=new_id(),
            uploaded_file_id=uf.id,
            method_summary=[],
            raw_text="Etiqa 95000.00 3120.00",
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
    ref_sess = SessionModel(
        id=new_id(),
        owner_id=admin_user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        tracked_vehicle_id=tv.id,
        detected_company="Etiqa",
        status="ready",
    )
    db_session.add(ref_sess)
    db_session.commit()

    # Ensure Ref card materializes and preserves manual edits across convert-ref toggles
    initial_comp = get_marketing_comparison(db_session, tenure.id, allow_commit=True)
    etiqa_ref_entry = next(
        (e for e in initial_comp["entries"] if e.get("session_id") == ref_sess.id),
        None,
    )
    assert etiqa_ref_entry is not None
    assert etiqa_ref_entry["is_referred_case"] is True

    patch_before_conv = client.patch(
        f"/api/comparison/{tenure.id}/entries/{etiqa_ref_entry['id']}",
        json={
            "windscreen_sum_insured": 1800.0,
            "llp": "Included",
            "expected_version": etiqa_ref_entry.get("version") or 1,
        },
    )
    assert patch_before_conv.status_code == 200

    conv_res = client.post(
        f"/api/comparison/{tenure.id}/sessions/{ref_sess.id}/convert-ref",
        json={"is_referred_case": False},
    )
    assert conv_res.status_code == 200
    comp_after = conv_res.json()
    conv_entry = next((e for e in comp_after["entries"] if e.get("session_id") == ref_sess.id), None)
    assert conv_entry is not None
    assert conv_entry["is_referred_case"] is False
    assert float(conv_entry["windscreen_sum_insured"]) == 1800.0
    assert conv_entry["llp"] == "Included"
    assert not any(e.get("session_id") == ref_sess.id for e in comp_after["ref_entries"])

    conv_back = client.post(
        f"/api/comparison/{tenure.id}/sessions/{ref_sess.id}/convert-ref",
        json={"is_referred_case": True},
    )
    assert conv_back.status_code == 200
    comp_back = conv_back.json()
    conv_back_entry = next((e for e in comp_back["entries"] if e.get("session_id") == ref_sess.id), None)
    assert conv_back_entry is not None
    assert conv_back_entry["is_referred_case"] is True
    assert float(conv_back_entry["windscreen_sum_insured"]) == 1800.0
    assert conv_back_entry["llp"] == "Included"
    assert any(e.get("session_id") == ref_sess.id for e in comp_back["ref_entries"])

    # Regular quotation from the SAME insurer (Etiqa) coexists side-by-side with Etiqa Ref
    reg_uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin_user.id,
        original_filename="VAA8899_Etiqa.pdf",
        content_type="application/pdf",
        size_bytes=50,
        storage_sha256="d" * 64,
        storage_path="uploads/reg_etiqa.pdf",
    )
    db_session.add(reg_uf)
    db_session.flush()
    reg_draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=reg_uf.id,
        owner_id=admin_user.id,
        fields={
            "insurance_company": {"value": "Etiqa", "status": "ready"},
            "coverage_amount": {"value": "96000.00", "status": "ready"},
            "motor_premium": {"value": "3250.00", "status": "ready"},
            "premium": {"value": "3250.00", "status": "ready"},
        },
        display_options={"is_referred_case": False},
    )
    db_session.add(reg_draft)
    db_session.flush()
    reg_sess = SessionModel(
        id=new_id(),
        owner_id=admin_user.id,
        uploaded_file_id=reg_uf.id,
        draft_id=reg_draft.id,
        tenure_id=tenure.id,
        tracked_vehicle_id=tv.id,
        detected_company="Etiqa",
        status="ready",
    )
    db_session.add(reg_sess)
    db_session.commit()

    coexist_comp = get_marketing_comparison(db_session, tenure.id, allow_commit=True)
    coexist_ref = next((e for e in coexist_comp["entries"] if e.get("session_id") == ref_sess.id), None)
    coexist_reg = next((e for e in coexist_comp["entries"] if e.get("session_id") == reg_sess.id), None)
    assert coexist_ref is not None and coexist_ref["is_referred_case"] is True
    assert coexist_reg is not None and coexist_reg["is_referred_case"] is False

    # 3. assign-ledger attaches unassigned session via existing and create modes
    unassigned_uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin_user.id,
        original_filename="unassigned_slip.pdf",
        content_type="application/pdf",
        size_bytes=50,
        storage_sha256="f" * 64,
        storage_path="uploads/unassigned.pdf",
    )
    db_session.add(unassigned_uf)
    db_session.flush()
    unassigned_draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=unassigned_uf.id,
        owner_id=admin_user.id,
        fields={"insurance_company": {"value": "Allianz", "status": "ready"}},
        display_options={"is_referred_case": True, "needs_ledger_assignment": True},
    )
    db_session.add(unassigned_draft)
    db_session.flush()
    unassigned_sess = SessionModel(
        id=new_id(),
        owner_id=admin_user.id,
        uploaded_file_id=unassigned_uf.id,
        draft_id=unassigned_draft.id,
        status="ready",
    )
    db_session.add(unassigned_sess)
    db_session.commit()

    # 3a. Quarantined session appears in /api/sessions and type_filter=unassigned before assignment
    list_all = client.get("/api/sessions")
    assert list_all.status_code == 200
    all_body = list_all.json()
    assert all_body["tab_counts"]["unassigned"] >= 1
    before_unassigned_cnt = all_body["tab_counts"]["unassigned"]
    q_row = next((r for r in all_body["sessions"] if r["id"] == unassigned_sess.id), None)
    assert q_row is not None
    assert q_row["is_referred_case"] is True
    assert q_row["needs_ledger_assignment"] is True

    list_unassigned = client.get("/api/sessions?type_filter=unassigned")
    assert list_unassigned.status_code == 200
    assert any(r["id"] == unassigned_sess.id for r in list_unassigned.json()["sessions"])

    assign_existing = client.post(
        f"/api/sessions/{unassigned_sess.id}/assign-ledger",
        json={"mode": "existing", "tenure_id": tenure.id, "as_ref": True},
    )
    assert assign_existing.status_code == 200
    assert assign_existing.json()["tenure_id"] == tenure.id

    list_unassigned_after = client.get("/api/sessions?type_filter=unassigned")
    assert list_unassigned_after.status_code == 200
    after_body = list_unassigned_after.json()
    assert after_body["tab_counts"]["unassigned"] == before_unassigned_cnt - 1
    assert not any(r["id"] == unassigned_sess.id for r in after_body["sessions"])

    assign_create = client.post(
        f"/api/sessions/{unassigned_sess.id}/assign-ledger",
        json={
            "mode": "create",
            "vehicle_no": "VCC 7744",
            "chassis_no": "CHS-VCC-7744",
            "customer_name": "NEW FLEET SDN BHD",
            "as_ref": False,
        },
    )
    assert assign_create.status_code == 200
    created_tid = assign_create.json()["tenure_id"]
    created_t = db_session.get(InsuranceTenure, created_tid)
    assert created_t is not None
    assert created_t.vehicle_no == "VCC7744"
    created_tv = db_session.get(TrackedVehicle, created_t.tracked_vehicle_id)
    assert created_tv is not None
    assert created_tv.chassis_no == "CHSVCC7744"

    # 4. POST /api/tenures & PATCH /api/tenures/{id}/ledger-fields canonicalize + reject 409 on collision
    create_t_res = client.post(
        "/api/tenures",
        json={
            "vehicle_no": "VDD-5500",
            "chassis_no": "CHS-VDD-5500",
            "engine_no": "ENG-VDD-5500",
            "customer_name": "CANON TEST",
        },
    )
    assert create_t_res.status_code == 200
    vdd_tid = create_t_res.json()["tenure"]["id"]
    vdd_t = db_session.get(InsuranceTenure, vdd_tid)
    assert vdd_t is not None
    vdd_tv = db_session.get(TrackedVehicle, vdd_t.tracked_vehicle_id)
    assert vdd_tv is not None
    assert vdd_tv.chassis_no == "CHSVDD5500"
    assert vdd_tv.engine_no == "ENGVDD5500"

    patch_ok = client.patch(
        f"/api/tenures/{vdd_tid}/ledger-fields",
        json={"chassis_no": "CHS-VDD-NEW-1", "engine_no": "ENG-VDD-NEW-1"},
    )
    assert patch_ok.status_code == 200
    db_session.expire_all()
    vdd_tv = db_session.get(TrackedVehicle, vdd_t.tracked_vehicle_id)
    assert vdd_tv is not None
    assert vdd_tv.chassis_no == "CHSVDDNEW1"
    assert vdd_tv.engine_no == "ENGVDDNEW1"

    patch_conflict = client.patch(
        f"/api/tenures/{vdd_tid}/ledger-fields",
        json={"chassis_no": "CHS-VBB1122-9999"},
    )
    assert patch_conflict.status_code == 409

    # 5. Re-assigning a materialized comparison session with as_ref=True keeps full editable entry marked Ref
    conv_normal = client.post(
        f"/api/sessions/{unassigned_sess.id}/assign-ledger",
        json={"mode": "existing", "tenure_id": tenure.id, "as_ref": False},
    )
    assert conv_normal.status_code == 200
    re_ref_assign = client.post(
        f"/api/sessions/{unassigned_sess.id}/assign-ledger",
        json={"mode": "existing", "tenure_id": tenure.id, "as_ref": True},
    )
    assert re_ref_assign.status_code == 200
    comp_final = client.get(f"/api/comparison/{tenure.id}").json()
    final_ref_entry = next((e for e in comp_final["entries"] if e.get("session_id") == unassigned_sess.id), None)
    assert final_ref_entry is not None
    assert final_ref_entry["is_referred_case"] is True
    assert any(r.get("session_id") == unassigned_sess.id for r in comp_final["ref_entries"])

    # 6. Registered routes check & DELETE /api/sessions/{session_id} RBAC guard
    registered_paths = {getattr(r, "path", "") for r in client.app.routes}
    for required_path in (
        "/api/uploads",
        "/api/sessions/{session_id}/assign-ledger",
        "/api/comparison/{tenure_id}/upload-quote",
        "/api/comparison/{tenure_id}/sessions/{session_id}/convert-ref",
        "/api/comparison/{tenure_id}/upload-timeline-policy",
        "/api/comparison/{tenure_id}/upload-previous-policy",
    ):
        assert required_path in registered_paths

    viewer_user = User(
        id=new_id(),
        name="Viewer Only",
        email="viewer@risklocker.local",
        password_hash="mock",
        role="viewer",
    )
    db_session.add(viewer_user)
    db_session.commit()
    from app.core.errors import AppError

    orig_override = client.app.dependency_overrides[current_user]
    try:
        client.app.dependency_overrides[current_user] = lambda: viewer_user
        with pytest.raises(AppError) as deny_exc:
            client.delete(f"/api/sessions/{unassigned_sess.id}")
        assert deny_exc.value.status_code == 403
    finally:
        client.app.dependency_overrides[current_user] = orig_override

    ok_del = client.delete(f"/api/sessions/{unassigned_sess.id}")
    assert ok_del.status_code == 200
    assert ok_del.json()["deleted"] is True


def test_ledger_reextract_not_applicable_non_blocking_lock_and_sessions_activity_delete(
    client: TestClient, db_session: Session
):
    from datetime import datetime, timezone
    from app.models.tables import Batch, CustomerAccount, InsuranceTenure, QuotationDraft, Session as SessionModel, TenureComparisonEntry, UploadedFile, User
    from app.services.realtime_hub import realtime_hub

    admin_user = db_session.query(User).first()
    assert admin_user is not None

    batch = Batch(id=new_id(), owner_id=admin_user.id, name="Step7 Batch")
    cust = CustomerAccount(id=new_id(), canonical_name="INITIAL OWNER", id_number="880101011234", id_type="NRIC")
    veh = TrackedVehicle(id=new_id(), vehicle_no="JPP8899", car_model="Perodua Myvi 1.5")
    db_session.add_all([batch, cust, veh])
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no="JPP8899",
        customer_name="INITIAL OWNER",
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
        status="draft",
    )
    db_session.add(tenure)
    db_session.flush()

    def _add_quote(comp: str, model: str, si: float, prem: float) -> tuple[SessionModel, TenureComparisonEntry]:
        uf = UploadedFile(
            id=new_id(), batch_id=batch.id, owner_id=admin_user.id,
            original_filename=f"JPP8899_{comp}.pdf", content_type="application/pdf",
            size_bytes=100, storage_sha256=new_id()[:16], storage_path=f"u/{comp}.pdf",
        )
        db_session.add(uf)
        db_session.flush()
        dr = QuotationDraft(
            id=new_id(), uploaded_file_id=uf.id, owner_id=admin_user.id,
            fields={
                "insurance_company": {"value": comp, "status": "ready"},
                "customer_name": {"value": "INITIAL OWNER", "status": "ready"},
                "vehicle_no": {"value": "JPP8899", "status": "ready"},
                "car_model": {"value": model, "status": "ready"},
                "coverage_amount": {"value": f"{si:.2f}", "status": "ready"},
                "premium": {"value": f"{prem:.2f}", "status": "ready"},
            },
        )
        db_session.add(dr)
        db_session.flush()
        ss = SessionModel(
            id=new_id(), owner_id=admin_user.id, uploaded_file_id=uf.id, draft_id=dr.id,
            tenure_id=tenure.id, detected_company=comp, status="active",
        )
        db_session.add(ss)
        db_session.flush()
        ce = TenureComparisonEntry(
            id=new_id(), tenure_id=tenure.id, session_id=ss.id, company_name=comp,
            sum_insured=si, motor_premium=prem, total_payable=prem,
        )
        db_session.add(ce)
        db_session.flush()
        return ss, ce

    sess1, entry1 = _add_quote("Etiqa", "Perodua Myvi 1.5 AV", 45000, 1100)
    sess2, entry2 = _add_quote("Allianz", "Perodua Myvi", 45000, 1150)
    db_session.commit()

    # 1. 3-mode ledger re-extract preview (all) & apply persists _ledger_source
    prev_res = client.post(
        f"/api/comparison/{tenure.id}/ledger-reextract/preview",
        json={"mode": "all", "session_ids": []},
    )
    assert prev_res.status_code == 200
    prev_json = prev_res.json()
    assert prev_json["proposed"]["car_model"]["value"] == "Perodua Myvi 1.5 AV"

    apply_res = client.post(
        f"/api/comparison/{tenure.id}/ledger-reextract/apply",
        json={
            "mode": "all",
            "source_session_ids": [sess1.id, sess2.id],
            "fields": {fk: item["value"] for fk, item in prev_json["proposed"].items()},
            "top_source": prev_json["top_source"],
        },
    )
    assert apply_res.status_code == 200
    assert apply_res.json()["tenure"]["ledger_source"]["company_name"] == "Etiqa"

    # 2. "not_applicable" valuation_type + custom XXXXXXXXXXXXXXX notes save cleanly
    patch_na = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry1.id}",
        json={"valuation_type": "not_applicable", "notes": "XXXXXXXXXXXXXXX"},
    )
    assert patch_na.status_code == 200
    assert patch_na.json()["valuation_type"] == "not_applicable"
    assert patch_na.json()["agreed_value"] is False
    assert patch_na.json()["notes"] == "XXXXXXXXXXXXXXX"

    # 3. Single-editor lock (423 Locked) remains enforced when another user holds the lock
    realtime_hub.transfer_lock(
        scope="comparison",
        resource_id=tenure.id,
        from_user_id=admin_user.id,
        to_user_id="other-staff-id",
        to_user_email="other@risklocker.local",
        to_user_name="Other Staff",
        force=True,
    )
    try:
        locked_res = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry2.id}",
            json={"notes": "Blocked while locked"},
        )
        assert locked_res.status_code == 423
    finally:
        realtime_hub._lock_owners.pop(("comparison", tenure.id), None)
        realtime_hub._presence.pop(("comparison", tenure.id, "other-staff-id"), None)

    # 4. Snapshot/session activity touch moves session to #1 in edited_desc sort
    touch_cmp = client.post(f"/api/comparison/{tenure.id}/touch-activity")
    assert touch_cmp.status_code == 200
    touch_sess = client.post(f"/api/sessions/{sess2.id}/touch-activity")
    assert touch_sess.status_code == 200

    list_res = client.get("/api/sessions?sort_by=edited_desc&limit=10")
    assert list_res.status_code == 200
    listed_ids = [s["id"] for s in list_res.json()["sessions"]]
    assert listed_ids[0] == sess2.id
    assert list_res.json()["sessions"][0]["last_edited_by_name"]

    # 5. Unassigned Needs-Ledger session permanently deletes cleanly from /sessions
    uf_orphan = UploadedFile(
        id=new_id(), batch_id=batch.id, owner_id=admin_user.id,
        original_filename="needs_ledger_delete.pdf", content_type="application/pdf",
        size_bytes=50, storage_sha256=new_id()[:16], storage_path="u/orphan.pdf",
    )
    db_session.add(uf_orphan)
    db_session.flush()
    dr_orphan = QuotationDraft(
        id=new_id(), uploaded_file_id=uf_orphan.id, owner_id=admin_user.id,
        fields={}, display_options={"needs_ledger_assignment": True},
    )
    db_session.add(dr_orphan)
    db_session.flush()
    sess_orphan = SessionModel(
        id=new_id(), owner_id=admin_user.id, uploaded_file_id=uf_orphan.id, draft_id=dr_orphan.id,
        tenure_id=None, status="active",
    )
    db_session.add(sess_orphan)
    db_session.commit()

    del_orphan = client.delete(f"/api/sessions/{sess_orphan.id}")
    assert del_orphan.status_code == 200
    assert del_orphan.json()["permanent"] is True
    db_session.expire_all()
    assert db_session.get(SessionModel, sess_orphan.id) is None


def test_calculate_windscreen_preview_endpoint(client: TestClient, db_session: Session):
    """POST /api/comparison/calculate-windscreen returns Windscreen2U match or explicit non-match reason."""
    from decimal import Decimal
    from app.models.tables import WindscreenPriceCatalog

    db_session.add_all([
        WindscreenPriceCatalog(
            id=new_id(),
            brand="Proton",
            brand_key="proton",
            raw_model_label="Proton Exora",
            normalized_model="exora",
            chassis_codes=[],
            year_from=None,
            year_to=None,
            variant_tags=[],
            coverage_min=Decimal("800.00"),
            coverage_max=Decimal("800.00"),
            is_range=False,
            source_url="https://www.windscreen2u.com/windscreen-price-list-in-malaysia/",
            is_active=True,
        ),
        WindscreenPriceCatalog(
            id=new_id(),
            brand="Perodua",
            brand_key="perodua",
            raw_model_label="Perodua Myvi (2018+)",
            normalized_model="myvi",
            chassis_codes=[],
            year_from=2018,
            year_to=None,
            variant_tags=[],
            coverage_min=Decimal("800.00"),
            coverage_max=Decimal("800.00"),
            is_range=False,
            source_url="https://www.windscreen2u.com/windscreen-price-list-in-malaysia/",
            is_active=True,
        ),
        WindscreenPriceCatalog(
            id=new_id(),
            brand="Perodua",
            brand_key="perodua",
            raw_model_label="Perodua Myvi (Camera) (2018-2021)",
            normalized_model="myvi",
            chassis_codes=[],
            year_from=2018,
            year_to=2021,
            variant_tags=["camera"],
            coverage_min=Decimal("1000.00"),
            coverage_max=Decimal("1000.00"),
            is_range=False,
            source_url="https://www.windscreen2u.com/windscreen-price-list-in-malaysia/",
            is_active=True,
        ),
    ])
    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="WSX7788",
        car_brand="Proton",
        car_model="Exora 1.6T",
        manufacture_year=2019,
        vehicle_type="Private Car",
    )
    db_session.add(tv)
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="WSX7788",
        customer_name="Windscreen Preview Tester",
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
    )
    db_session.add(tenure)
    db_session.commit()

    # 1. Resolve via tenure_id -> unambiguous Proton Exora match + 15% premium
    res_ok = client.post("/api/comparison/calculate-windscreen", json={"tenure_id": tenure.id})
    assert res_ok.status_code == 200
    body_ok = res_ok.json()
    assert body_ok["matched"] is True
    assert float(body_ok["coverage_amount"]) == 800.0
    assert float(body_ok["premium_amount"]) == 120.0
    assert body_ok["matched_label"] == "Proton Exora"

    # 2. Ambiguous model -> matched=False with explicit reason
    res_ambig = client.post(
        "/api/comparison/calculate-windscreen",
        json={"brand": "Perodua", "model": "Myvi", "manufacture_year": 2020},
    )
    assert res_ambig.status_code == 200
    body_ambig = res_ambig.json()
    assert body_ambig["matched"] is False
    assert body_ambig["coverage_amount"] is None
    assert "Multiple variants" in (body_ambig["reason"] or "")

    # 3. Motorcycle -> excluded cleanly
    res_moto = client.post(
        "/api/comparison/calculate-windscreen",
        json={"brand": "Proton", "model": "Exora", "vehicle_type": "Motorcycle"},
    )
    assert res_moto.status_code == 200
    body_moto = res_moto.json()
    assert body_moto["matched"] is False
    assert "motorcycle" in (body_moto["reason"] or "").lower()


def test_patch_entry_valuation_switch_agreed_to_market_and_revert(client: TestClient, db_session: Session):
    from decimal import Decimal
    import hashlib
    from app.models.enums import RecordStatus
    from app.models.tables import Batch, TenureComparisonEntry, UploadedFile
    from app.services.marketing_comparison_service import save_comparison_entry

    admin = db_session.query(User).filter(User.email == "admin@risklocker.local").first()
    batch = Batch(id=new_id(), owner_id=admin.id, name="B-val", status=RecordStatus.READY.value)
    db_session.add(batch)
    db_session.flush()

    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin.id,
        original_filename="cn_val.pdf",
        content_type="application/pdf",
        storage_path="s/cn_val.pdf",
        storage_status="available",
        storage_sha256=hashlib.sha256(b"cn_val").hexdigest(),
        security_scan={"result": "clean"},
        size_bytes=100,
        status=RecordStatus.READY.value,
    )
    db_session.add(uf)
    db_session.flush()

    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=admin.id,
        revision=1,
        fields={
            "vehicle_no": {"value": "VAL9001", "status": "ready"},
            "agreed_value": {"value": "Yes", "status": "ready"},
            "valuation_type": {"value": "Agreed Value", "status": "ready"},
            "sum_insured": {"value": "85000.00", "status": "ready"},
        },
        scalar_decisions={},
        warnings=[],
        display_options={},
        status=RecordStatus.READY.value,
    )
    db_session.add(draft)
    db_session.flush()

    tv = TrackedVehicle(id=new_id(), vehicle_no="VAL9001", vehicle_type="Car")
    db_session.add(tv)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="VAL9001",
        customer_name="VALUATION TESTER",
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
    )
    db_session.add(tenure)
    db_session.flush()

    sess = SessionModel(
        id=new_id(),
        owner_id=admin.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        document_type="covernote",
        detected_company="Allianz",
        status=RecordStatus.READY.value,
    )
    db_session.add(sess)
    db_session.flush()

    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        session_id=sess.id,
        company_name="Allianz",
        sum_insured=Decimal("85000.00"),
        agreed_value=True,
        valuation_type="agreed_value",
        motor_premium=Decimal("1800.00"),
        total_payable=Decimal("1800.00"),
        towing_limit="Unlimited",
    )
    db_session.add(entry)
    db_session.commit()

    # 1. Switch Cover Note entry from Agreed Value -> Market Value
    r1 = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={"valuation_type": "market_value", "agreed_value": False},
    )
    assert r1.status_code == 200, r1.text
    db_session.expire_all()
    entry_after = db_session.get(TenureComparisonEntry, entry.id)
    draft_after = db_session.get(QuotationDraft, draft.id)
    assert entry_after.valuation_type == "market_value"
    assert entry_after.agreed_value is False
    assert entry_after.sum_insured == Decimal("85000.00")
    assert draft_after.fields["agreed_value"]["value"] == "No"
    assert draft_after.fields["valuation_type"]["value"] == "Market Value"

    # 2. Switch Market Value -> Not Applicable
    r2 = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={"valuation_type": "not_applicable", "agreed_value": False},
    )
    assert r2.status_code == 200, r2.text
    db_session.expire_all()
    entry_na = db_session.get(TenureComparisonEntry, entry.id)
    assert entry_na.valuation_type == "not_applicable"
    assert entry_na.agreed_value is False

    # 3. Revert back to detected baseline
    r3 = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={"clear_override_field": "valuation_type"},
    )
    assert r3.status_code == 200, r3.text
    db_session.expire_all()
    entry_rev = db_session.get(TenureComparisonEntry, entry.id)
    assert entry_rev.valuation_type == "agreed_value"
    assert entry_rev.agreed_value is True
    assert "valuation_type" not in (entry_rev.manual_overrides or {})

    # 4. Direct save_comparison_entry preserves explicit market_value even if numeric agreed_value arg passed
    saved_res = save_comparison_entry(
        db_session,
        tenure.id,
        {
            "company_name": "Zurich",
            "sum_insured": 85000.0,
            "motor_premium": 1750.0,
            "agreed_value": 85000.0,
            "valuation_type": "market_value",
            "is_manual": True,
        },
    )
    zurich_entry = next(e for e in saved_res["entries"] if e["company_name"] == "Zurich")
    assert zurich_entry["valuation_type"] == "market_value"
    assert zurich_entry["agreed_value"] is False


def test_motorcycle_and_car_sum_insured_and_excess_manual_sovereignty_via_workspace(client: TestClient, db_session: Session):
    """Manual Sum Insured (incl. Motorcycle < 10,000) and Excess (incl. RM 400) via Workspace win over PDF/defaults."""
    from datetime import date
    from decimal import Decimal
    from app.models.tables import Batch, ExtractionRecord, InsuranceCompany, TenureComparisonEntry, UploadedFile
    from app.services.marketing_comparison.policy_timeline import build_tenure_policy_card

    admin = db_session.query(User).first()
    assert admin is not None
    comp = InsuranceCompany(id=new_id(), name="Allianz", slug="allianz")
    moto_veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="JMT4500",
        car_brand="YAMAHA",
        car_model="YAMAHA Y15ZR",
        vehicle_type="Motorcycle",
        ownership_type="Private",
    )
    moto_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=moto_veh.id,
        vehicle_no="JMT4500",
        customer_name="ALI BIN ABU",
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
        coverage_type="Comprehensive",
        stage="Quotations",
    )
    batch = Batch(id=new_id(), owner_id=admin.id, name="Moto Batch")
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin.id,
        insurance_company_id=comp.id,
        original_filename="moto_quote.pdf",
        content_type="application/pdf",
        size_bytes=128,
        storage_sha256="1" * 64,
        storage_path="uploads/moto.pdf",
    )
    ext = ExtractionRecord(
        id=new_id(),
        uploaded_file_id=uf.id,
        method_summary=["gemini"],
        raw_text="Sum Insured RM 12,000.00\nPersonal Accident PA RM 10,000.00\nPolicy Excess: RM 500.00",
        ocr_text="",
        page_text=[{"page": 1, "text": "Sum Insured RM 12,000.00\nPA RM 10,000.00\nPolicy Excess: RM 500.00"}],
        words=[],
        blocks=[],
        tables=[],
        images=[],
        regions=[],
        candidates={},
        warnings=[],
        reading_quality="ready",
    )
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=admin.id,
        company_id=comp.id,
        revision=1,
        fields={
            "vehicle_no": {"value": "JMT4500", "status": "ready"},
            "vehicle_type": {"value": "Motorcycle", "status": "ready"},
            "car_model": {"value": "YAMAHA Y15ZR", "status": "ready"},
            "sum_insured": {"value": "12000.00", "status": "ready"},
            "coverage_amount": {"value": "12000.00", "status": "ready"},
            "market_value": {"value": "12000.00", "status": "ready"},
            "premium": {"value": "320.00", "status": "ready"},
            "motor_premium": {"value": "320.00", "status": "ready"},
            "excess_amount": {"value": "0.00", "status": "ready"},
        },
    )
    sess = SessionModel(
        id=new_id(),
        owner_id=admin.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=moto_tenure.id,
        tracked_vehicle_id=moto_veh.id,
        detected_company="Allianz",
        document_type="quotation",
        status="active",
    )
    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=moto_tenure.id,
        session_id=sess.id,
        company_id=comp.id,
        company_name="Allianz",
        sum_insured=Decimal("12000.00"),
        motor_premium=Decimal("320.00"),
        total_payable=Decimal("320.00"),
        excess=Decimal("0.00"),
    )
    db_session.add_all([comp, moto_veh, moto_tenure, batch, uf, ext, draft, sess, entry])
    db_session.commit()

    rev = 1
    for target_si in ("4500.00", "1800.00", "850.00"):
        r_si = client.patch(
            f"/api/drafts/{draft.id}/workspace",
            json={
                "base_revision": rev,
                "operations": [
                    {"op": "scalar_decision", "field": "sum_insured", "decision": "edit", "value": target_si},
                    {"op": "scalar_decision", "field": "coverage_amount", "decision": "edit", "value": target_si},
                ],
            },
        )
        assert r_si.status_code == 200, r_si.text
        rev = r_si.json()["workspace"]["revision"]
        db_session.expire_all()
        comp_res = client.get(f"/api/comparison/{moto_tenure.id}")
        assert comp_res.status_code == 200
        assert Decimal(str(comp_res.json()["entries"][0]["sum_insured"])) == Decimal(target_si)
        card = build_tenure_policy_card(db_session, moto_tenure, role="current", step_offset=0, is_comp_private=False)
        assert card["sum_insured"] == Decimal(target_si)

    # Excess manual sovereignty (400.00 -> 250.00 -> 0.00) overrides PDF scan & RM 400 statutory filter
    for target_ex in ("400.00", "250.00", "0.00"):
        r_ex = client.patch(
            f"/api/drafts/{draft.id}/workspace",
            json={
                "base_revision": rev,
                "operations": [
                    {"op": "scalar_decision", "field": "excess_amount", "decision": "edit", "value": target_ex},
                ],
            },
        )
        assert r_ex.status_code == 200, r_ex.text
        rev = r_ex.json()["workspace"]["revision"]
        db_session.expire_all()
        comp_ex = client.get(f"/api/comparison/{moto_tenure.id}")
        assert Decimal(str(comp_ex.json()["entries"][0]["excess"])) == Decimal(target_ex)
        card_ex = build_tenure_policy_card(db_session, moto_tenure, role="current", step_offset=0, is_comp_private=False)
        assert card_ex["excess"] == Decimal(target_ex)

    # Car Sum Insured lowered from 95,000 -> 72,000 even with stale market_value = 95,000
    car_veh = TrackedVehicle(id=new_id(), vehicle_no="VCA9500", car_brand="HONDA", car_model="HONDA CIVIC", vehicle_type="Car", ownership_type="Private")
    car_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=car_veh.id,
        vehicle_no="VCA9500",
        customer_name="TAN AH KOW",
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
        coverage_type="Comprehensive",
        stage="Quotations",
    )
    car_uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin.id,
        insurance_company_id=comp.id,
        original_filename="car_quote.pdf",
        content_type="application/pdf",
        size_bytes=128,
        storage_sha256="2" * 64,
        storage_path="uploads/car.pdf",
    )
    car_draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=car_uf.id,
        owner_id=admin.id,
        company_id=comp.id,
        revision=1,
        fields={
            "vehicle_no": {"value": "VCA9500", "status": "ready"},
            "vehicle_type": {"value": "Car", "status": "ready"},
            "sum_insured": {"value": "95000.00", "status": "ready"},
            "coverage_amount": {"value": "95000.00", "status": "ready"},
            "market_value": {"value": "95000.00", "status": "ready"},
            "premium": {"value": "2400.00", "status": "ready"},
        },
    )
    car_sess = SessionModel(
        id=new_id(),
        owner_id=admin.id,
        uploaded_file_id=car_uf.id,
        draft_id=car_draft.id,
        tenure_id=car_tenure.id,
        tracked_vehicle_id=car_veh.id,
        detected_company="Allianz",
        document_type="quotation",
        status="active",
    )
    car_entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=car_tenure.id,
        session_id=car_sess.id,
        company_id=comp.id,
        company_name="Allianz",
        sum_insured=Decimal("95000.00"),
        motor_premium=Decimal("2400.00"),
        total_payable=Decimal("2400.00"),
    )
    db_session.add_all([car_veh, car_tenure, car_uf, car_draft, car_sess, car_entry])
    db_session.commit()

    r_car = client.patch(
        f"/api/drafts/{car_draft.id}/workspace",
        json={
            "base_revision": 1,
            "operations": [
                {"op": "scalar_decision", "field": "sum_insured", "decision": "edit", "value": "72000.00"},
                {"op": "scalar_decision", "field": "coverage_amount", "decision": "edit", "value": "72000.00"},
            ],
        },
    )
    assert r_car.status_code == 200, r_car.text
    comp_car = client.get(f"/api/comparison/{car_tenure.id}")
    assert Decimal(str(comp_car.json()["entries"][0]["sum_insured"])) == Decimal("72000.00")


def test_covernote_workspace_and_comparison_bidirectional_sync_and_revision(client: TestClient, db_session: Session):
    """Cover Note edits in Workspace sync to Comparison Card & Tenure; Cover Note modal edits bump draft revision."""
    from decimal import Decimal
    from app.models.tables import Batch, InsuranceCompany, UploadedFile

    admin = db_session.query(User).first()
    assert admin is not None
    comp = InsuranceCompany(id=new_id(), name="Etiqa", slug="etiqa")
    veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="WCN8811",
        car_brand="PROTON",
        car_model="PROTON X50",
        vehicle_type="Car",
        ownership_type="Private",
    )
    cn_tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="WCN8811",
        customer_name="SITI NURHALIZA",
        coverage_start_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 6, 30, tzinfo=timezone.utc),
        expiry_month="2027-06",
        coverage_type="Comprehensive",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
        stage="Issue Policy",
    )
    batch = Batch(id=new_id(), owner_id=admin.id, name="CN Batch")
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin.id,
        insurance_company_id=comp.id,
        original_filename="covernote_etiqa.pdf",
        content_type="application/pdf",
        size_bytes=128,
        storage_sha256="3" * 64,
        storage_path="uploads/cn.pdf",
    )
    cn_draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uf.id,
        owner_id=admin.id,
        company_id=comp.id,
        revision=1,
        fields={
            "vehicle_no": {"value": "WCN8811", "status": "ready"},
            "sum_insured": {"value": "70000.00", "status": "ready"},
            "premium": {"value": "1500.00", "status": "ready"},
            "valuation_type": {"value": "Market Value", "status": "ready"},
            "excess_amount": {"value": "0.00", "status": "ready"},
            "policy_number": {"value": "CN-001", "status": "ready"},
        },
    )
    cn_sess = SessionModel(
        id=new_id(),
        owner_id=admin.id,
        uploaded_file_id=uf.id,
        draft_id=cn_draft.id,
        tenure_id=cn_tenure.id,
        tracked_vehicle_id=veh.id,
        detected_company="Etiqa",
        document_type="covernote",
        status="active",
    )
    db_session.add_all([comp, veh, cn_tenure, batch, uf, cn_draft, cn_sess])
    db_session.flush()
    cn_tenure.covernote_session_id = cn_sess.id
    db_session.commit()

    r_ws = client.patch(
        f"/api/drafts/{cn_draft.id}/workspace",
        json={
            "base_revision": 1,
            "operations": [
                {"op": "scalar_decision", "field": "sum_insured", "decision": "edit", "value": "82500.00"},
                {"op": "scalar_decision", "field": "coverage_amount", "decision": "edit", "value": "82500.00"},
                {"op": "scalar_decision", "field": "premium", "decision": "edit", "value": "1880.50"},
                {"op": "scalar_decision", "field": "valuation_type", "decision": "edit", "value": "Agreed Value"},
                {"op": "scalar_decision", "field": "excess_amount", "decision": "edit", "value": "400.00"},
                {"op": "scalar_decision", "field": "windscreen_sum_insured", "decision": "edit", "value": "1500.00"},
                {"op": "scalar_decision", "field": "special_perils", "decision": "edit", "value": "Included"},
                {"op": "scalar_decision", "field": "policy_number", "decision": "edit", "value": "CN-2026-888"},
                {"op": "scalar_decision", "field": "ownership_type", "decision": "edit", "value": "Company"},
                {"op": "scalar_decision", "field": "towing_limit", "decision": "edit", "value": "Unlimited"},
            ],
        },
    )
    assert r_ws.status_code == 200, r_ws.text
    db_session.expire_all()
    comp_after = client.get(f"/api/comparison/{cn_tenure.id}")
    assert comp_after.status_code == 200
    cn_card = comp_after.json()["covernote_policy"]
    assert Decimal(str(cn_card["sum_insured"])) == Decimal("82500.00")
    assert Decimal(str(cn_card["motor_premium"])) == Decimal("1880.50")
    assert cn_card["valuation_type"] == "agreed_value"
    assert Decimal(str(cn_card["excess"])) == Decimal("400.00")
    assert Decimal(str(cn_card["windscreen_sum_insured"])) == Decimal("1500.00")
    assert cn_card["special_perils"] == "Included"
    assert cn_card["policy_number"] == "CN-2026-888"
    assert cn_card["towing_limit"] == "Unlimited"

    refreshed_tenure = db_session.get(InsuranceTenure, cn_tenure.id)
    refreshed_veh = db_session.get(TrackedVehicle, veh.id)
    assert Decimal(str(refreshed_tenure.won_premium)) == Decimal("1990.50")
    assert refreshed_tenure.policy_number == "CN-2026-888"
    assert refreshed_veh.ownership_type == "Company"

    rev_before_modal = db_session.get(QuotationDraft, cn_draft.id).revision
    r_modal = client.patch(
        f"/api/comparison/{cn_tenure.id}/covernote",
        json={"policy_number": "CN-2026-999"},
    )
    assert r_modal.status_code == 200, r_modal.text
    db_session.expire_all()
    assert db_session.get(QuotationDraft, cn_draft.id).revision > rev_before_modal


def test_covernote_betterment_na_auto_and_mirrored_entry_discount(client: TestClient, db_session: Session):
    """Cover Note betterment_mode='not_applicable'/'auto' and mirrored comparison entry discount sync cleanly."""
    from decimal import Decimal
    from app.models.tables import Batch, InsuranceCompany, TenureComparisonEntry, UploadedFile

    admin = db_session.query(User).first()
    comp = InsuranceCompany(id=new_id(), name="Kurnia Insurans", slug="kurnia", status="active")
    veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="VBB2026",
        car_brand="Honda",
        car_model="City 1.5",
        vehicle_type="Car",
        ownership_type="Private",
        manufacture_year=2022,
    )
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="VBB2026",
        customer_name="TAN AH KOW",
        coverage_start_date=datetime(2026, 4, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 3, 31, tzinfo=timezone.utc),
        expiry_month="2027-03",
        stage="Issue Policy",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
        motor_discount_pct=Decimal("10.00"),
    )
    batch = Batch(id=new_id(), owner_id=admin.id, name="CN Betterment Batch", status="uploaded")
    uf = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=admin.id,
        original_filename="cn_bet.pdf",
        content_type="application/pdf",
        storage_path="tmp/cn_bet.pdf",
    )
    cn_draft = QuotationDraft(
        id=new_id(),
        owner_id=admin.id,
        uploaded_file_id=uf.id,
        company_id=comp.id,
        revision=1,
        fields={
            "sum_insured": {"value": "60000.00", "status": "ready"},
            "premium": {"value": "1000.00", "status": "ready"},
        },
        scalar_decisions={},
    )
    cn_sess = SessionModel(
        id=new_id(),
        owner_id=admin.id,
        uploaded_file_id=uf.id,
        draft_id=cn_draft.id,
        tenure_id=tenure.id,
        tracked_vehicle_id=veh.id,
        detected_company="Kurnia",
        document_type="covernote",
        status="active",
    )
    db_session.add_all([comp, veh, tenure, batch, uf, cn_draft, cn_sess])
    db_session.flush()
    tenure.covernote_session_id = cn_sess.id
    mirrored_entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        session_id=cn_sess.id,
        company_id=comp.id,
        company_name="Kurnia Insurans",
        sum_insured=Decimal("60000.00"),
        motor_premium=Decimal("1000.00"),
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        total_payable=Decimal("1010.00"),
    )
    db_session.add(mirrored_entry)
    db_session.commit()

    # 1. Set betterment_mode='not_applicable' + premium='2000.00': persists 'Not Applicable' and applies 10% discount to mirrored entry
    r_na = client.patch(
        f"/api/comparison/{tenure.id}/covernote",
        json={
            "motor_premium": 2000.00,
            "betterment_mode": "not_applicable",
            "waiver_betterment": False,
        },
    )
    assert r_na.status_code == 200, r_na.text
    cn_card = r_na.json()["covernote_policy"]
    assert cn_card["betterment_display"] == "Not Applicable"
    assert Decimal(str(cn_card["net_total_payable"])) == Decimal("1910.00")
    db_session.expire_all()
    assert Decimal(str(db_session.get(InsuranceTenure, tenure.id).won_premium)) == Decimal("1910.00")

    # 2. Switch betterment_mode='auto': clears manual scalar_decisions & manual field
    cn_draft_obj = db_session.get(QuotationDraft, cn_draft.id)
    assert cn_draft_obj.fields["waiver_of_betterment"]["value"] == "Not Applicable"
    cn_draft_obj.scalar_decisions = {**dict(cn_draft_obj.scalar_decisions or {}), "waiver_of_betterment": {"decision": "edit", "value": "Not Applicable"}}
    db_session.commit()

    r_auto = client.patch(
        f"/api/comparison/{tenure.id}/covernote",
        json={"betterment_mode": "auto"},
    )
    assert r_auto.status_code == 200, r_auto.text
    db_session.expire_all()
    cn_draft_after = db_session.get(QuotationDraft, cn_draft.id)
    assert "waiver_of_betterment" not in (cn_draft_after.fields or {})
    assert "waiver_of_betterment" not in (cn_draft_after.scalar_decisions or {})


def test_whatsapp_teaser_roadtax_presets_and_comparison_quote_tasks(client: TestClient, db_session: Session):
    """Comparison endpoint returns quote_tasks & studio returns 12m/6m/max roadtax presets in Decimal precision."""
    from decimal import Decimal
    from app.models.tables import CustomerAccount

    cust = CustomerAccount(
        id=new_id(),
        canonical_name="LK ENTERTAINMENT MARKETING (M) SDN BHD",
        id_number="1115936-H",
        id_type="brn_old",
        entity_type="corporate",
    )
    veh = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAR4927",
        customer_id=cust.id,
        car_brand="Toyota",
        car_model="Avanza",
        vehicle_type="Car",
    )
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        customer_id=cust.id,
        vehicle_no="VAR4927",
        customer_name=cust.canonical_name,
        coverage_start_date=datetime(2026, 12, 22, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 12, 21, tzinfo=timezone.utc),
        expiry_month="2027-12",
        road_tax=Decimal("438.00"),
        runner_fee=Decimal("20.00"),
    )
    db_session.add_all([cust, veh, tenure])
    db_session.commit()

    cmp_res = client.get(f"/api/comparison/{tenure.id}")
    assert cmp_res.status_code == 200, cmp_res.text
    cmp_body = cmp_res.json()
    assert "quote_tasks" in cmp_body
    assert "available_staff" in cmp_body
    assert "available_insurers" in cmp_body
    assert "change_log_count" in cmp_body

    studio_res = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser/state")
    assert studio_res.status_code == 200, studio_res.text
    studio = studio_res.json()
    assert studio["tenure"]["customer_ic_no"] == "1115936-H"
    assert studio["tenure"]["insurance_expiry_formatted"] == "21/12/2027"
    assert Decimal(str(studio["tenure"]["road_tax_12m"])) == Decimal("438.00")
    assert Decimal(str(studio["tenure"]["road_tax_6m"])) == Decimal("219.00")

    presets = studio["roadtax_presets"]
    assert "Vehicle Registration Number : VAR4927" in presets["12m"]
    assert "Vehicle Owner Name : LK ENTERTAINMENT MARKETING (M) SDN BHD" in presets["12m"]
    assert "Vehicle Owner ID : 1115936-H" in presets["12m"]
    assert "Insurance Expiry : 21/12/2027" in presets["12m"]
    assert "Roadtax for 12 months" in presets["12m"]
    assert "Estimated Roadtax RM438.00" in presets["12m"]

    assert "Roadtax for 6 months" in presets["6m"]
    assert "Estimated Roadtax RM219.00" in presets["6m"]

    assert "Roadtax for Maximum Period" in presets["max"]
    assert "Estimated Roadtax" not in presets["max"]


def test_get_loaded_attr_prevents_lazy_load_while_extracting_basic_figure(db_session: Session):
    """Ensure _extract_exact_basic_figure respects deferred/unloaded OCR columns without lazy SQL."""
    from decimal import Decimal
    from sqlalchemy import inspect as sa_inspect, select
    from sqlalchemy.orm import defer
    from app.models.tables import Batch, ExtractionRecord, StorageStatus, UploadedFile
    from app.services.marketing_comparison.benefits_extractor import (
        _extract_exact_basic_figure,
        _get_loaded_attr,
    )

    user = db_session.query(User).first()
    if user is None:
        user = User(id=new_id(), email="attrcheck@risklocker.local", role="staff")
        db_session.add(user)
        db_session.flush()

    batch = Batch(id=new_id(), owner_id=user.id, name="Test Batch")
    up_file = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=user.id,
        original_filename="quote.pdf",
        content_type="application/pdf",
        size_bytes=123,
        storage_status=StorageStatus.AVAILABLE.value,
        storage_path="test/quote.pdf",
    )
    ext = ExtractionRecord(
        id=new_id(),
        uploaded_file_id=up_file.id,
        raw_text="Basic Premium: RM 1,450.00",
        ocr_text="",
        words=[
            {"page": 1, "text": "Basic", "top": 120, "x0": 20, "x1": 60},
            {"page": 1, "text": "1,450.00", "top": 120, "x0": 120, "x1": 180},
        ],
        candidates={"basic_premium": [{"value": "1,450.00", "page": 1}]},
    )
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=up_file.id,
        owner_id=user.id,
        fields={},
        status="ready",
    )
    sess = SessionModel(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=up_file.id,
        draft_id=draft.id,
        status="active",
        detected_company="Berjaya Sompo",
    )
    db_session.add_all([batch, up_file, draft, ext, sess])
    db_session.commit()
    ext_id = ext.id
    db_session.expunge_all()

    deferred_ext = db_session.scalar(
        select(ExtractionRecord)
        .options(defer(ExtractionRecord.words), defer(ExtractionRecord.blocks))
        .where(ExtractionRecord.id == ext_id)
    )
    assert deferred_ext is not None
    assert "words" in sa_inspect(deferred_ext).unloaded

    # _get_loaded_attr must NOT trigger lazy-loading of deferred words
    assert _get_loaded_attr(deferred_ext, "words", []) == []
    assert "words" in sa_inspect(deferred_ext).unloaded

    bp_from_draft, label_takaful = _extract_exact_basic_figure(
        {"basic_contribution": {"value": "2,123.45"}},
        "Etiqa",
        s_obj=None,
    )
    assert bp_from_draft == Decimal("2123.45")
    assert label_takaful == "Basic Contribution"

    wrapped_sess = SimpleNamespace(uploaded_file=SimpleNamespace(extraction_record=deferred_ext))
    bp_from_cand, label_sompo = _extract_exact_basic_figure({}, "Berjaya Sompo", s_obj=wrapped_sess)
    assert bp_from_cand == Decimal("1450.00")
    assert label_sompo == "Basic Premium"
    assert "words" in sa_inspect(deferred_ext).unloaded

    db_session.expunge_all()
    loaded_ext = db_session.scalar(select(ExtractionRecord).where(ExtractionRecord.id == ext_id))
    assert loaded_ext is not None
    assert _get_loaded_attr(loaded_ext, "words", [])
    bp_from_words, _ = _extract_exact_basic_figure(
        {},
        "Berjaya Sompo",
        s_obj=SimpleNamespace(uploaded_file=SimpleNamespace(extraction_record=loaded_ext)),
        allow_heavy_ocr_scan=True,
    )
    assert bp_from_words == Decimal("1450.00")


def test_toggle_fees_and_fixed_costs_return_fresh_change_log_count(client: TestClient, db_session: Session):
    """Mutation responses must include updated post-commit change_log_count immediately."""
    from decimal import Decimal

    vehicle = TrackedVehicle(id=new_id(), vehicle_no="WCL7777", car_model="Perodua Ativa")
    db_session.add(vehicle)
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=vehicle.id,
        vehicle_no="WCL7777",
        customer_name="CHANGE LOG TEST",
        coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
        expiry_month="2027-05",
        status="draft",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
    )
    db_session.add(tenure)
    db_session.commit()

    # 1. Toggle fees -> POST response itself must already reflect change_log_count == 1
    r_toggle = client.post(
        f"/api/comparison/{tenure.id}/toggle-fees",
        json={"include_road_tax": False},
    )
    assert r_toggle.status_code == 200, r_toggle.text
    toggle_body = r_toggle.json()
    assert toggle_body["change_log_count"] == 1
    assert toggle_body["tenure"]["change_log_count"] == 1

    # Immediate GET must match identically
    r_get_1 = client.get(f"/api/comparison/{tenure.id}")
    assert r_get_1.status_code == 200
    assert r_get_1.json()["change_log_count"] == 1

    # 2. Update road_tax via fixed-costs -> POST change_log_count matches immediate GET cleanly
    r_fc = client.post(
        f"/api/comparison/{tenure.id}/fixed-costs",
        json={"road_tax": 120.0},
    )
    assert r_fc.status_code == 200, r_fc.text
    fc_body = r_fc.json()
    r_get_2 = client.get(f"/api/comparison/{tenure.id}")
    assert r_get_2.status_code == 200
    assert fc_body["change_log_count"] >= 2
    assert fc_body["change_log_count"] == r_get_2.json()["change_log_count"]
    assert fc_body["tenure"]["change_log_count"] == r_get_2.json()["change_log_count"]

    # 3. Flip road tax back -> subsequent POST reflects updated DB count (matches immediate GET)
    r_toggle_back = client.post(
        f"/api/comparison/{tenure.id}/toggle-fees",
        json={"include_road_tax": True},
    )
    assert r_toggle_back.status_code == 200
    r_get_3 = client.get(f"/api/comparison/{tenure.id}")
    assert r_get_3.status_code == 200
    assert r_toggle_back.json()["change_log_count"] == r_get_3.json()["change_log_count"]

    # 4. Upsert entry mutating extra_addons must deepcopy snapshot before saving and log change
    r_add_entry = client.post(
        f"/api/comparison/{tenure.id}/entry",
        json={
            "company_name": "Etiqa",
            "sum_insured": 65000.0,
            "motor_premium": 1850.0,
            "extra_addons": {"windscreen": "1000"},
        },
    )
    assert r_add_entry.status_code == 200, r_add_entry.text
    created_entry = next(e for e in r_add_entry.json()["entries"] if e["company_name"] == "Etiqa")
    baseline_count = r_add_entry.json()["change_log_count"]

    r_edit_addons = client.post(
        f"/api/comparison/{tenure.id}/entry",
        json={
            "id": created_entry["id"],
            "company_name": "Etiqa",
            "sum_insured": 65000.0,
            "motor_premium": 1850.0,
            "extra_addons": {"windscreen": "1500", "cart": "RM50/day"},
        },
    )
    assert r_edit_addons.status_code == 200, r_edit_addons.text
    assert r_edit_addons.json()["change_log_count"] > baseline_count
    logs = client.get(f"/api/tenures/{tenure.id}/change-log").json()["items"]
    assert any(item["field_key"] == "extra_addons" for item in logs)








