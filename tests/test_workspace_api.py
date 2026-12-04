"""HTTP surface for canonical workspace snapshots and optimistic patches."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.api import routes
from app.api.deps import current_user
from app.core.errors import register_error_handlers
from app.db.session import get_db


def client():
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: SimpleNamespace()
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="staff-1", role="staff")
    return TestClient(app)


def test_workspace_get_calls_canonical_service(monkeypatch):
    monkeypatch.setattr(routes, "build_workspace_snapshot", lambda _db, user, session_id: {
        "session_id": session_id, "revision": 7, "capabilities": {"can_edit_fields": user.role == "staff"}
    })
    response = client().get("/api/sessions/session-1/workspace")
    assert response.status_code == 200
    assert response.json()["workspace"]["revision"] == 7


def test_workspace_patch_requires_revision_and_dirty_operations(monkeypatch):
    called = {}

    def apply(_db, user, draft_id, *, base_revision, operations):
        called.update(user=user.id, draft_id=draft_id, base_revision=base_revision, operations=operations)
        return {"draft_id": draft_id, "revision": base_revision + 1}

    monkeypatch.setattr(routes, "apply_workspace_patch", apply)
    response = client().patch("/api/drafts/draft-1/workspace", json={
        "base_revision": 4,
        "operations": [{"op": "scalar_decision", "field": "customer_name", "decision": "confirm"}],
    })
    assert response.status_code == 200
    assert response.json()["workspace"]["revision"] == 5
    assert called["operations"][0]["field"] == "customer_name"

    assert client().patch("/api/drafts/draft-1/workspace", json={"operations": []}).status_code == 422
    assert client().patch("/api/drafts/draft-1/workspace", json={"base_revision": 4, "operations": []}).status_code == 422


def test_workspace_patch_include_snapshot_returns_snapshot(monkeypatch):
    monkeypatch.setattr(
        routes,
        "apply_workspace_patch",
        lambda _db, user, draft_id, *, base_revision, operations: {"draft_id": draft_id, "revision": base_revision + 1},
    )
    monkeypatch.setattr(
        routes,
        "build_workspace_snapshot",
        lambda _db, user, session_id: {"session_id": session_id, "revision": 5},
    )

    class _FakeDb:
        def scalar(self, _stmt):
            return SimpleNamespace(id="sess-99", draft_id="draft-1", tenure_id=None)

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: _FakeDb()
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="staff-1", role="staff")
    resp = TestClient(app).patch(
        "/api/drafts/draft-1/workspace?include_snapshot=true",
        json={"base_revision": 4, "operations": [{"op": "scalar_decision", "field": "customer_name", "decision": "confirm"}]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["workspace"]["revision"] == 5
    assert body["snapshot"]["session_id"] == "sess-99"
    assert body["snapshot"]["revision"] == 5


def test_source_pdf_endpoint_always_serves_uploaded_file_even_after_generated_pdf(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.api.deps import settings_dep
    from app.api.routers import sessions as sessions_router
    from app.models.enums import RecordStatus
    from app.models.tables import Base, Batch, GeneratedPdfVersion, QuotationDraft, Session as SessionModel, UploadedFile, User, new_id

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        user = User(id=new_id(), email="staff@test.local", role="staff", password_hash="x", status="active")
        batch = Batch(id=new_id(), owner_id=user.id, name="B", status=RecordStatus.READY.value)
        uf = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=user.id,
            original_filename="underwriter_source.pdf",
            content_type="application/pdf",
            storage_path="uploads/source.pdf",
            storage_provider="local_ephemeral",
            size_bytes=12,
            status=RecordStatus.READY.value,
        )
        draft = QuotationDraft(id=new_id(), uploaded_file_id=uf.id, owner_id=user.id, status=RecordStatus.READY.value, fields={})
        sess = SessionModel(id=new_id(), owner_id=user.id, uploaded_file_id=uf.id, draft_id=draft.id)
        gen = GeneratedPdfVersion(
            id=new_id(),
            draft_id=draft.id,
            uploaded_file_id=uf.id,
            version_number=1,
            draft_revision=1,
            storage_path="generated/quote.pdf",
            storage_provider="local_ephemeral",
            filename="risklocker_generated.pdf",
            generated_by=user.id,
        )
        db.add_all([user, batch, uf, draft, sess, gen])
        db.commit()

        monkeypatch.setattr(
            sessions_router,
            "load_pdf_bytes",
            lambda record, _settings: b"%PDF-SOURCE" if getattr(record, "id", None) == uf.id else b"%PDF-GENERATED",
        )

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: user
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace()
        tc = TestClient(app)

        src1 = tc.get(f"/api/sessions/{sess.id}/source-pdf")
        assert src1.status_code == 200
        assert src1.content == b"%PDF-SOURCE"
        assert "underwriter_source.pdf" in src1.headers.get("content-disposition", "")

        src2 = tc.get(f"/api/sessions/{sess.id}/pdf?kind=source")
        assert src2.status_code == 200
        assert src2.content == b"%PDF-SOURCE"

        auto_resp = tc.get(f"/api/sessions/{sess.id}/pdf")
        assert auto_resp.status_code == 200
        assert auto_resp.content == b"%PDF-GENERATED"

        gen_resp = tc.get(f"/api/sessions/{sess.id}/pdf?kind=generated")
        assert gen_resp.status_code == 200
        assert gen_resp.content == b"%PDF-GENERATED"
    finally:
        db.close()


def test_branch_patch_syncs_shared_ledger_fields_and_isolates_benefits():
    from datetime import datetime, timezone
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models.enums import RecordStatus
    from app.models.tables import (
        Base,
        Batch,
        DraftBenefitSelection,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TrackedVehicle,
        UploadedFile,
        User,
        new_id,
    )
    from app.services.marketing_comparison_service import get_marketing_comparison
    from app.services.workspace_patch_service import apply_workspace_patch

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        user = User(id=new_id(), email="staff@test.local", role="staff", password_hash="x", status="active")
        tv = TrackedVehicle(id=new_id(), vehicle_no="VAA1234", car_brand="Proton", car_model="X50", engine_cc="1477 CC")
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=tv.id,
            vehicle_no="VAA1234",
            customer_name="ALI BIN ABU",
            coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
            expiry_month="2027-04",
            road_tax=90.0,
            runner_fee=30.0,
            coverage_type="Comprehensive",
            created_by_id=user.id,
        )
        batch = Batch(id=new_id(), owner_id=user.id, name="B", status=RecordStatus.READY.value)
        db.add_all([user, tv, tenure, batch])
        db.flush()

        def _mk(company: str):
            uf = UploadedFile(
                id=new_id(),
                batch_id=batch.id,
                owner_id=user.id,
                original_filename=f"{company}.pdf",
                content_type="application/pdf",
                storage_path=f"test/{new_id()}.pdf",
                storage_provider="local_ephemeral",
                size_bytes=10,
                status=RecordStatus.READY.value,
            )
            draft = QuotationDraft(
                id=new_id(),
                uploaded_file_id=uf.id,
                owner_id=user.id,
                status=RecordStatus.READY.value,
                fields={
                    "customer_name": {"value": "ALI BIN ABU", "status": "ready"},
                    "vehicle_no": {"value": "VAA1234", "status": "ready"},
                    "car_brand": {"value": "Proton", "status": "ready"},
                    "car_model": {"value": "X50", "status": "ready"},
                    "coverage_type": {"value": "Comprehensive", "status": "ready"},
                    "premium": {"value": "1000.00", "status": "ready"},
                    "roadtax": {"value": "90.00", "status": "ready"},
                    "service_fee": {"value": "30.00", "status": "ready"},
                    "total_amount": {"value": "1120.00", "status": "ready"},
                },
                display_options={"include_road_tax": True, "include_runner_fee": True},
                scalar_decisions={},
            )
            sess = SessionModel(
                id=new_id(),
                owner_id=user.id,
                uploaded_file_id=uf.id,
                draft_id=draft.id,
                tenure_id=tenure.id,
                tracked_vehicle_id=tv.id,
                detected_company=company,
                status="active",
            )
            db.add_all([uf, draft, sess])
            return sess, draft

        _, d1 = _mk("Allianz")
        _, d2 = _mk("Etiqa")
        db.add(
            DraftBenefitSelection(
                id=new_id(),
                draft_id=d1.id,
                selection_key="llop_only_branch1",
                item_kind="benefit",
                label_override="LLOP",
                state="current",
                cost_status="included",
            )
        )
        db.commit()

        rev2_before = d2.revision
        apply_workspace_patch(
            db,
            user,
            d1.id,
            base_revision=d1.revision,
            operations=[
                {"op": "scalar_decision", "field": "car_brand", "decision": "edit", "value": "Honda"},
                {"op": "scalar_decision", "field": "car_model", "decision": "edit", "value": "HR-V"},
                {"op": "scalar_decision", "field": "coverage_type", "decision": "edit", "value": "Third Party"},
                {"op": "scalar_decision", "field": "roadtax", "decision": "edit", "value": "150"},
                {"op": "scalar_decision", "field": "service_fee", "decision": "edit", "value": "40"},
            ],
        )

        db.refresh(tenure)
        db.refresh(tv)
        db.refresh(d2)
        comp = get_marketing_comparison(db, tenure.id)
        assert comp["tenure"]["car_brand"] == "Honda"
        assert comp["tenure"]["vehicle_model"] == "Honda HR-V"
        assert comp["tenure"]["coverage_type_code"] == "Third Party"
        assert comp["tenure"]["coverage_type"].startswith("Third Party")
        assert float(comp["tenure"]["road_tax"]) == 150.0
        assert float(comp["tenure"]["runner_fee"]) == 40.0
        assert d2.revision > rev2_before
        assert d2.fields["car_brand"]["value"] == "Honda"
        assert d2.fields["car_model"]["value"] == "HR-V"
        assert d2.fields["coverage_type"]["value"] == "Third Party"
        assert d2.fields["roadtax"]["value"] == "150.00"
        assert d2.fields["service_fee"]["value"] == "40.00"
        assert db.query(DraftBenefitSelection).filter_by(draft_id=d2.id).count() == 0
    finally:
        db.close()

