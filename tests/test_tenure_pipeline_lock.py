"""Test that tenure pipeline is locked once an official cover note is linked."""

import pytest
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db, current_user
from app.api.routers import tenures as routes
from app.models.tables import (
    Base,
    Batch,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TenureQuoteTask,
    TrackedVehicle,
    UploadedFile,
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


def test_pipeline_locked_when_covernote_linked(client: TestClient, db_session: Session, test_user: User):
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=364)

    batch = Batch(id=new_id(), owner_id=test_user.id, name="Test Batch")
    db_session.add(batch)

    tv = TrackedVehicle(id=new_id(), vehicle_no="LOCK1234", car_brand="Honda", car_model="Civic")
    db_session.add(tv)
    db_session.flush()

    uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=test_user.id, original_filename="covernote.pdf", content_type="application/pdf", storage_path="/test/cn.pdf")
    qd = QuotationDraft(id=new_id(), uploaded_file_id=uf.id, owner_id=test_user.id, fields={})
    db_session.add_all([uf, qd])
    db_session.flush()

    cn_session = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uf.id,
        draft_id=qd.id,
        document_type="covernote",
        status="active",
    )
    db_session.add(cn_session)
    db_session.flush()

    comp = InsuranceCompany(id=new_id(), name="Etiqa General Insurance Berhad", slug="etiqa", status="active")
    db_session.add(comp)
    db_session.flush()

    q_uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=test_user.id, original_filename="quote.pdf", content_type="application/pdf", storage_path="/test/q.pdf")
    q_qd = QuotationDraft(id=new_id(), uploaded_file_id=q_uf.id, owner_id=test_user.id, fields={})
    db_session.add_all([q_uf, q_qd])
    db_session.flush()
    q_session = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=q_uf.id,
        draft_id=q_qd.id,
        document_type="quotation",
        detected_company=comp.name,
        status="active",
        checked_at=now,
        checked_by_id=test_user.id,
    )
    db_session.add(q_session)

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="LOCK1234",
        customer_name="Lock Client",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-10",
        stage="Close - Win",
        status="hit",
        covernote_session_id=cn_session.id,
        checked_at=now,
        checked_by_id=test_user.id,
        checked_session_id=q_session.id,
        is_discarded=False,
    )
    db_session.add(tenure)
    db_session.flush()
    q_session.tenure_id = tenure.id
    q_task = TenureQuoteTask(
        id=new_id(),
        tenure_id=tenure.id,
        company_id=comp.id,
        assigned_user_id=test_user.id,
        status="checked",
        source="custom",
        uploaded_session_id=q_session.id,
        checked_at=now,
        checked_by_id=test_user.id,
    )
    db_session.add(q_task)
    db_session.commit()

    # 1. While actively HIT (Close - Win / hit), jumping straight to pre-policy stages WITHOUT reverting Hit is rejected (400)
    for blocked in ("Quotations", "Checked", "Material to Client", "Follow Up", "Client Approved"):
        res_blk = client.patch(
            f"/api/tenures/{tenure.id}/ledger-fields",
            json={"stage": blocked},
        )
        assert res_blk.status_code == 400
        assert "Revert Hit status first" in res_blk.json()["detail"]

    # 2. Reverting Hit -> Issue Policy (status="draft") succeeds AND keeps Cover Note PDF attached
    res_rev = client.patch(
        f"/api/tenures/{tenure.id}/ledger-fields",
        json={"stage": "Issue Policy", "status": "draft"},
    )
    assert res_rev.status_code == 200
    assert res_rev.json()["stage"] == "Issue Policy"
    db_session.refresh(tenure)
    assert tenure.status == "draft"
    assert tenure.covernote_session_id == cn_session.id

    # 3. Once Hit is reverted, bidirectional stepping backward & forward succeeds while keeping Cover Note PDF intact
    for st in ("Follow Up", "Material to Client", "Checked"):
        r_step = client.patch(
            f"/api/tenures/{tenure.id}/ledger-fields",
            json={"stage": st, "status": "draft"},
        )
        assert r_step.status_code == 200
        db_session.refresh(tenure)
        assert tenure.stage == st
        assert tenure.covernote_session_id == cn_session.id

    # Reverting all the way back to Quotations with clear_checked=True clears Checked lock cleanly without deleting Cover Note
    r_q = client.patch(
        f"/api/tenures/{tenure.id}/ledger-fields",
        json={"stage": "Quotations", "status": "draft", "clear_checked": True},
    )
    assert r_q.status_code == 200
    db_session.refresh(tenure)
    db_session.refresh(q_task)
    db_session.refresh(q_session)
    assert tenure.stage == "Quotations"
    assert tenure.covernote_session_id == cn_session.id
    assert tenure.checked_at is None
    assert q_task.status == "uploaded"
    assert q_session.checked_at is None

    # 4. Re-confirming Issue Policy from reverted state promotes cleanly back to Close - Win / hit
    r_confirm = client.patch(
        f"/api/tenures/{tenure.id}/ledger-fields",
        json={"stage": "Issue Policy", "status": "hit"},
    )
    assert r_confirm.status_code == 200
    db_session.refresh(tenure)
    assert tenure.stage == "Close - Win"
    assert tenure.status == "hit"
    assert tenure.covernote_session_id == cn_session.id
