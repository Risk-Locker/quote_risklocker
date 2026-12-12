import pytest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routers.system import router as system_router
from app.api.deps import current_user
from app.db.session import get_db
from app.core.errors import register_error_handlers
from app.models.tables import Base, GeminiApiCallLog, Job, Session as QuoteSession, User, new_id
from app.services.gemini_account_service import get_current_pt_cycle_date

from sqlalchemy.pool import StaticPool

@pytest.fixture
def test_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # Seed a couple of call logs
    now = datetime.now(timezone.utc)
    cycle_date = get_current_pt_cycle_date()
    log1 = GeminiApiCallLog(
        account_id="env_0",
        api_key_masked="AIza...1234",
        model="gemini-3.1-flash-lite",
        endpoint_slot="slot_0",
        status_code=200,
        is_success=True,
        prompt_tokens=12000,
        candidate_tokens=1500,
        total_tokens=13500,
        latency_ms=1450,
        local_date=cycle_date,
        created_at=now,
    )
    session.add(log1)
    session.commit()

    test_app = FastAPI()
    register_error_handlers(test_app)
    test_app.include_router(system_router, prefix="/api")

    admin_user = SimpleNamespace(id="admin-1", role="admin")
    test_app.dependency_overrides[get_db] = lambda: session
    test_app.dependency_overrides[current_user] = lambda: admin_user

    client = TestClient(test_app)
    yield client
    session.close()

def test_gemini_timeline_endpoint_returns_cycle_and_logs(test_client):
    response = test_client.get("/api/settings/gemini/timeline")
    assert response.status_code == 200
    data = response.json()
    assert "current_cycle" in data
    assert "pt_date" in data["current_cycle"]
    assert "next_reset_myt" in data["current_cycle"]
    assert "seconds_until_reset" in data["current_cycle"]
    assert "timeline" in data
    assert len(data["timeline"]) >= 1
    assert "minute_buckets" in data
    assert "daily_history" in data


def test_gemini_timeseries_all_granularities(test_client):
    for g, expected_len in [("10s", 60), ("1m", 60), ("1h", 24), ("1d7", 7), ("1d28", 28), ("1w90", 13)]:
        resp = test_client.get(f"/api/settings/gemini/timeseries?granularity={g}")
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["granularity"] == g
        assert len(payload["points"]) == expected_len
        assert "summary_60m" in payload
        assert "ceilings" in payload
        assert "peaks" in payload
        assert "current_cycle" in payload


def test_gemini_call_logs_pagination_filters_and_job_session_link():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionMaker = sessionmaker(bind=engine)
    session = SessionMaker()

    uid = new_id()
    user = User(id=uid, email="admin@risklocker.com", name="Admin", role="admin")
    session.add(user)
    q_sess_id = new_id()
    q_sess = QuoteSession(
        id=q_sess_id,
        owner_id=uid,
        uploaded_file_id=new_id(),
        draft_id=new_id(),
    )
    session.add(q_sess)
    job = Job(
        id=new_id(),
        owner_id=uid,
        session_id=q_sess.id,
        job_type="extract_pdf",
        idempotency_key="idem-1",
        state="failed",
    )
    session.add(job)

    now = datetime.now(timezone.utc)
    cycle_date = get_current_pt_cycle_date()
    for i in range(60):
        is_503 = i < 15
        is_504 = 15 <= i < 20
        code = 503 if is_503 else (504 if is_504 else 200)
        session.add(
            GeminiApiCallLog(
                id=new_id(),
                account_id="acc2" if i % 2 == 0 else "acc3",
                api_key_masked="AQ.Ab8...hpMg",
                model="gemini-3.1-flash-lite",
                endpoint_slot="acc2::gemini-3.1-flash-lite",
                status_code=code,
                is_success=(code == 200),
                total_tokens=0 if code != 200 else 15_000,
                latency_ms=35_100 if is_504 else 1_200,
                error_message="High demand" if is_503 else ("Timeout after 35.0s" if is_504 else None),
                job_id=job.id if i == 0 else None,
                filename="Allianz_VKL8821.pdf" if i == 0 else None,
                local_date=cycle_date,
                created_at=now - timedelta(seconds=i * 10),
            )
        )
    session.commit()

    test_app = FastAPI()
    register_error_handlers(test_app)
    test_app.include_router(system_router, prefix="/api")
    test_app.dependency_overrides[get_db] = lambda: session
    test_app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=uid, role="admin")
    client = TestClient(test_app)

    # Page 1 & Page 2 with page_size=25
    r1 = client.get("/api/settings/gemini/call-logs?page=1&page_size=25")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["total"] == 60
    assert d1["total_pages"] == 3
    assert len(d1["items"]) == 25
    assert d1["status_counts"]["errors"] == 20
    assert d1["status_counts"]["code_503"] == 15
    assert d1["status_counts"]["code_504"] == 5
    # Verify job_id resolved to session_id automatically
    assert d1["items"][0]["filename"] == "Allianz_VKL8821.pdf"
    assert d1["items"][0]["session_id"] == q_sess_id

    r3 = client.get("/api/settings/gemini/call-logs?page=3&page_size=25")
    assert r3.status_code == 200
    assert len(r3.json()["items"]) == 10

    # Status filter: 504 only
    r504 = client.get("/api/settings/gemini/call-logs?status=504&page_size=50")
    assert r504.status_code == 200
    assert r504.json()["total"] == 5

    # Search filter by filename
    rq = client.get("/api/settings/gemini/call-logs?q=Allianz_VKL8821")
    assert rq.status_code == 200
    assert rq.json()["total"] == 1

    # Time window filter
    from_iso = (now - timedelta(seconds=45)).isoformat()
    to_iso = (now + timedelta(seconds=5)).isoformat()
    rtw = client.get("/api/settings/gemini/call-logs", params={"from_iso": from_iso, "to_iso": to_iso})
    assert rtw.status_code == 200
    assert 1 <= rtw.json()["total"] <= 6

    session.close()
