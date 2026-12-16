"""Hermetic unit tests for GeminiFleetGateway, cooldown modes, PT reset, and Proof-First escalation."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.extraction import multi_zoom_pipeline
from app.models.tables import AIFleetEvent, AIFleetLane, Base
from app.services import ai_fleet_gateway as gw_mod
from app.services.ai_fleet_gateway import (
    GeminiFleetGateway,
    QuotaExhaustedError,
    compute_next_pt_midnight_utc,
)
from app.services.gemini_account_service import GeminiAccount


@pytest.fixture()
def sqlite_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _mock_pool_accounts(monkeypatch, accounts: list[GeminiAccount]):
    fake_pool = SimpleNamespace(
        _parallel_models=("gemini-3.1-flash-lite", "gemini-3.5-flash-lite"),
        sync_accounts=lambda db=None: None,
        get_accounts=lambda: list(accounts),
        get_all_keys=lambda: [a.key for a in accounts if not a.is_paused and a.status not in ("denied", "invalid_key")],
        record_success=lambda **kwargs: None,
        record_failure=lambda *args, **kwargs: None,
        get_last_error_message=lambda: None,
    )
    monkeypatch.setattr(gw_mod, "get_key_pool", lambda: fake_pool)
    return fake_pool


def test_atomic_inflight_and_strict_same_key_spacing(monkeypatch):
    acc = GeminiAccount(id="env_0", key="AIzaKeyOne1234567890", label="Key 1", status="ready")
    _mock_pool_accounts(monkeypatch, [acc])
    gateway = GeminiFleetGateway(force_memory=True)

    res1, wait1, daily1 = gateway.reserve_lane(filename="quote1.pdf", purpose="extraction")
    assert res1 is not None
    assert wait1 == 0.0
    assert daily1 is False
    assert gateway._mem_lanes[res1.lane_id].in_flight_count == 1

    # Immediate second request on sibling model sharing the same API key MUST wait >= 1.8s (never cheat!)
    res2, wait2, daily2 = gateway.reserve_lane(filename="quote2.pdf", purpose="extraction")
    assert res2 is None
    assert daily2 is False
    assert wait2 > 1.0


def test_four_mode_cooldowns_and_daily_exhaustion(monkeypatch):
    acc1 = GeminiAccount(id="env_0", key="AIzaKeyOne1234567890", label="Key 1", status="ready")
    acc2 = GeminiAccount(id="env_1", key="AIzaKeyTwo1234567890", label="Key 2", status="ready")
    _mock_pool_accounts(monkeypatch, [acc1, acc2])
    gateway = GeminiFleetGateway(force_memory=True)

    # 1. 429 cooldown: 65s on failing lane + 6s global pause across fleet
    r1, _, _ = gateway.reserve_lane(requested_model="gemini-3.1-flash-lite")
    assert r1 is not None
    gateway.release_lane(r1, status_code=429, error_message="Rate limit per minute exceeded")
    lane1 = gateway._mem_lanes[r1.lane_id]
    assert lane1.status == "cooling_429"
    assert lane1.cooling_until is not None and lane1.cooling_until > time.time() + 50.0
    assert lane1.global_pause_until is not None and lane1.global_pause_until > time.time() + 3.0

    # 2. 5xx error cooldown: 15s on failing lane only
    gateway._mem_lanes[r1.lane_id].cooling_until = None
    gateway._mem_lanes[r1.lane_id].status = "ready"
    for l in gateway._mem_lanes.values():
        l.global_pause_until = None
        l.last_dispatched_at = 0.0
    r2, _, _ = gateway.reserve_lane(requested_model="gemini-3.5-flash-lite")
    assert r2 is not None
    gateway.release_lane(r2, status_code=503, error_message="Upstream unavailable")
    assert gateway._mem_lanes[r2.lane_id].status == "cooling_err"
    assert gateway._mem_lanes[r2.lane_id].cooling_until is not None

    # 3. 401/403 auth quarantine: 3600s across ALL sibling model lanes sharing the same account_id
    for l in gateway._mem_lanes.values():
        l.global_pause_until = None
        l.cooling_until = None
        l.status = "ready"
        l.last_dispatched_at = 0.0
    r3, _, _ = gateway.reserve_lane(requested_model="gemini-3.1-flash-lite")
    assert r3 is not None
    gateway.release_lane(r3, status_code=403, error_message="PERMISSION_DENIED")
    for l in gateway._mem_lanes.values():
        if l.account_id == r3.account_id:
            assert l.status == "quarantined_auth"
            assert l.cooling_until is not None and l.cooling_until > time.time() + 3000.0

    # 4. Daily RPD exhaustion across remaining active lanes raises QuotaExhaustedError(is_daily_exhausted=True)
    for l in gateway._mem_lanes.values():
        if l.account_id != r3.account_id:
            l.rpd_used = l.rpd_limit
    with pytest.raises(QuotaExhaustedError) as exc_info:
        gateway.execute_gemini_request(
            payload={"contents": [{"role": "user", "parts": [{"text": "hello"}]}]},
            allow_quota_raise=True,
        )
    assert exc_info.value.is_daily_exhausted is True
    assert exc_info.value.wait_seconds == float("inf")
    assert exc_info.value.resume_at_utc is not None


def test_stale_inflight_recovery_and_pt_midnight(monkeypatch):
    acc = GeminiAccount(id="env_0", key="AIzaKeyOne1234567890", label="Key 1", status="ready")
    _mock_pool_accounts(monkeypatch, [acc])
    gateway = GeminiFleetGateway(force_memory=True)

    r1, _, _ = gateway.reserve_lane(filename="stuck.pdf")
    assert r1 is not None
    # Age the in_flight entry past STALE_IN_FLIGHT_SECONDS and clear dispatch spacing
    lane = gateway._mem_lanes[r1.lane_id]
    lane.in_flight_meta[r1.reservation_id]["ts"] = time.time() - 200.0
    lane.last_dispatched_at = time.time() - 10.0

    r2, wait2, daily2 = gateway.reserve_lane(filename="fresh.pdf")
    assert r2 is not None
    assert wait2 == 0.0
    assert daily2 is False

    # Verify PT midnight computation (00:00:10 America/Los_Angeles -> 08:00:10 UTC in Nov PST)
    sample_utc = datetime(2026, 11, 25, 15, 0, 0, tzinfo=timezone.utc)
    next_pt = compute_next_pt_midnight_utc(sample_utc)
    assert next_pt == datetime(2026, 11, 26, 8, 0, 10, tzinfo=timezone.utc)


def test_db_backed_lanes_events_and_readonly_telemetry(monkeypatch, sqlite_session_factory):
    acc = GeminiAccount(id="env_0", key="AIzaKeyOne1234567890", label="Key 1", status="ready")
    _mock_pool_accounts(monkeypatch, [acc])
    gateway = GeminiFleetGateway(session_factory=sqlite_session_factory)

    res, wait_s, daily = gateway.reserve_lane(filename="db_quote.pdf", purpose="extraction")
    assert res is not None
    assert wait_s == 0.0
    assert daily is False

    gateway.commit_lane(res, prompt_tokens=100, candidate_tokens=50, total_tokens=150, latency_ms=420, filename="db_quote.pdf")

    with sqlite_session_factory() as db:
        lanes = db.query(AIFleetLane).all()
        events = db.query(AIFleetEvent).all()
        assert len(lanes) == 2
        assert any(l.rpd_used == 1 for l in lanes)
        assert len(events) >= 2

        # Telemetry getter must remain strictly read-only
        writes = []
        orig_commit = db.commit
        db.commit = lambda: writes.append("commit") or orig_commit()
        telemetry = gateway.get_fleet_telemetry(db, limit=50)
        assert writes == []
        assert telemetry["total_lanes_count"] == 2
        assert len(telemetry["events"]) >= 2


def test_proof_first_bulk_mode_skips_second_call_when_math_passes_and_escalates_on_mismatch(monkeypatch):
    import fitz

    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((20, 20), "Etiqa Private Car Comprehensive ABC1234 Basic 1000.00 NCD 0.00 Gross 1000.00 SST 80.00 Stamp 10.00 Total 1090.00")
    pdf_bytes = doc.tobytes()
    doc.close()

    monkeypatch.setattr(multi_zoom_pipeline, "_has_multi_slot_consensus_fleet", lambda _pool: True)
    monkeypatch.setattr(multi_zoom_pipeline, "render_header_footer_crops", lambda *a, **kw: [])
    monkeypatch.setattr(multi_zoom_pipeline, "render_schedule_and_pricing_crops", lambda *a, **kw: [])
    monkeypatch.setattr(multi_zoom_pipeline, "_should_verify_brand_visually", lambda *a, **kw: False)

    fake_pool = SimpleNamespace(
        get_all_keys=lambda: ["key-1"],
        get_last_error_message=lambda: None,
    )
    monkeypatch.setattr(multi_zoom_pipeline.gemini_extractor, "get_key_pool", lambda: fake_pool)

    # Case 1: Clean accounting identity -> 1 Vision pass total in Proof-First bulk mode
    calls_clean: list[str] = []

    def fake_extract_clean(*args, **kwargs):
        calls_clean.append(kwargs.get("extra_prompt_guidance") or "pass1")
        return {
            "insurance_company": "Etiqa",
            "customer_name": "ALI BIN ABU",
            "vehicle_no": "ABC1234",
            "car_model": "Myvi",
            "vehicle_year": "2022",
            "engine_cc": "1500",
            "vehicle_type": "Car",
            "cover_start_date": "2026-01-01",
            "cover_end_date": "2026-12-31",
            "valuation_type": "Market Value",
            "coverage_amount": "50000.00",
            "basic_premium": "1000.00",
            "ncd_percent": "0.00",
            "ncd_amount": "0.00",
            "gross_premium": "1000.00",
            "service_tax": "80.00",
            "stamp_duty": "10.00",
            "excess_amount": "0.00",
            "premium": "1090.00",
            "total_amount": "1090.00",
            "detected_package_name": "Comprehensive",
            "detected_benefits": [],
        }

    monkeypatch.setattr(multi_zoom_pipeline.gemini_extractor, "extract_with_gemini_sync", fake_extract_clean)
    res_clean = multi_zoom_pipeline.run_multi_zoom_vision_pipeline(
        pdf_bytes=pdf_bytes,
        source_filename="Etiqa_ABC1234.pdf",
        enable_dual_model_consensus=False,
    )
    assert len(calls_clean) == 1
    assert res_clean.passes_used == 2
    assert res_clean.accounting_verdict is not None
    assert res_clean.accounting_verdict.passed is True
    assert Decimal(res_clean.gemini_res["total_amount"]) == Decimal("1090.00")

    # Case 2: Math discrepancy in Pass 1 -> automatic Referee escalation (2 calls)
    calls_bad: list[str] = []

    def fake_extract_bad(*args, **kwargs):
        calls_bad.append(kwargs.get("extra_prompt_guidance") or "pass1")
        if len(calls_bad) == 1:
            return {
                "insurance_company": "Etiqa",
                "vehicle_no": "ABC1234",
                "coverage_amount": "50000.00",
                "basic_premium": "1000.00",
                "ncd_percent": "0",
                "ncd_amount": "0.00",
                "gross_premium": "1000.00",
                "service_tax": "80.00",
                "stamp_duty": "10.00",
                "premium": "999.00",
                "total_amount": "999.00",
                "detected_benefits": [],
            }
        return {
            "insurance_company": "Etiqa",
            "vehicle_no": "ABC1234",
            "coverage_amount": "50000.00",
            "basic_premium": "1000.00",
            "ncd_percent": "0",
            "ncd_amount": "0.00",
            "gross_premium": "1000.00",
            "service_tax": "80.00",
            "stamp_duty": "10.00",
            "premium": "1090.00",
            "total_amount": "1090.00",
            "detected_benefits": [],
        }

    monkeypatch.setattr(multi_zoom_pipeline.gemini_extractor, "extract_with_gemini_sync", fake_extract_bad)
    res_bad = multi_zoom_pipeline.run_multi_zoom_vision_pipeline(
        pdf_bytes=pdf_bytes,
        source_filename="Etiqa_ABC1234.pdf",
        enable_dual_model_consensus=False,
    )
    assert len(calls_bad) == 2
    assert "REFEREE PASS" in calls_bad[1]
    assert Decimal(res_bad.gemini_res["total_amount"]) == Decimal("1090.00")


def test_gateway_sse_stream_and_strict_flash_lite_model_lock(monkeypatch):
    from app.core.config import resolve_active_gemini_model
    from app.extraction.model_discovery_service import ALLOWED_PRODUCTION_MODELS

    assert ALLOWED_PRODUCTION_MODELS == frozenset({"gemini-3.1-flash-lite", "gemini-3.5-flash-lite"})
    assert resolve_active_gemini_model("gemini-2.5-pro") == "gemini-3.1-flash-lite"

    acc = GeminiAccount(id="cop_0", key="AIzaCopilotKey1234567", label="Copilot Key", status="ready", workload_scope="copilot_only")
    _mock_pool_accounts(monkeypatch, [acc])
    gateway = GeminiFleetGateway(force_memory=True)

    sse_lines = [
        'data: {"candidates":[{"content":{"parts":[{"text":"Hello "}]}}]}',
        'data: {"candidates":[{"content":{"parts":[{"text":"World!"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":120,"candidatesTokenCount":15,"totalTokenCount":135}}',
        "data: [DONE]",
    ]
    deltas: list[str] = []
    tel: list[dict] = []
    resp = gateway.execute_gemini_stream_request(
        payload={"contents": [{"role": "user", "parts": [{"text": "Hi"}]}]},
        purpose="copilot_agent",
        telemetry_log=tel,
        on_delta_cb=lambda txt: deltas.append(txt),
        stream_lines_fn=lambda url, payload, timeout: sse_lines,
    )
    assert resp is not None
    assert deltas == ["Hello ", "World!"]
    assert resp["candidates"][0]["content"]["parts"][0]["text"] == "Hello World!"
    assert tel[-1]["total_tokens"] == 135
    assert tel[-1]["model"] in ALLOWED_PRODUCTION_MODELS


def test_copilot_governance_honesty_and_shared_spillover_routing(monkeypatch, sqlite_session_factory):
    from app.models.tables import AppSetting

    accounts = [
        GeminiAccount(id="cop_1", key="AIzaCopilotKey1111111", label="Copilot Key", status="ready", workload_scope="copilot_only"),
        GeminiAccount(id="sh_1", key="AIzaSharedKey11111111", label="Shared Key 1", status="ready", workload_scope="all"),
        GeminiAccount(id="sh_2", key="AIzaSharedKey22222222", label="Shared Key 2", status="ready", workload_scope="all"),
        GeminiAccount(id="ext_1", key="AIzaExtractKey1111111", label="Extract Key", status="ready", workload_scope="extraction_only"),
    ]
    fake_pool = _mock_pool_accounts(monkeypatch, accounts)
    fake_pool._max_rpd_per_key = 480
    monkeypatch.setattr(gw_mod, "_is_test_runtime", lambda: False)

    gateway = GeminiFleetGateway(session_factory=sqlite_session_factory)

    # 1. Default strict isolation (copilot_allow_shared_spillover=False):
    #    1 dedicated copilot key (2 models * 480 = 960 RPD), 2 shared keys (1920 RPD), 1 extraction key (960 RPD).
    with sqlite_session_factory() as db:
        summary = gateway.get_copilot_governance_summary(db)
        assert summary["policy"]["copilot_allow_shared_spillover"] is False
        assert summary["copilot_can_use_shared"] is False
        assert summary["copilot_spillover_active"] is False
        assert summary["dedicated_copilot_rpd"] == 960
        assert summary["shared_copilot_cap_rpd"] == 0
        assert summary["copilot_rpd_limit"] == 960
        assert summary["extraction_rpd_limit"] == 2880
        assert summary["shared_reserve_rpd"] == 0

        barrels = gateway.get_copilot_barrel_snapshot(db)
        assert len(barrels) == 2
        assert {b["account_id"] for b in barrels} == {"cop_1"}

        # Put cop_1 lanes into cooldown -> copilot must return None (never spills onto sh_1/sh_2/ext_1)
        # AND must NOT place interactive_yield_until onto sh_1/sh_2.
        for lane in db.query(AIFleetLane).all():
            if lane.account_id == "cop_1":
                lane.cooling_until = time.time() + 30.0
        db.commit()

    res_cop_iso, _, daily_cop_iso = gateway.reserve_lane(purpose="copilot_agent", priority=10)
    assert res_cop_iso is None
    assert daily_cop_iso is False

    res_ext_ok, wait_ext_ok, _ = gateway.reserve_lane(purpose="extraction", priority=100)
    assert res_ext_ok is not None
    assert wait_ext_ok == 0.0
    assert res_ext_ok.account_id in {"sh_1", "sh_2", "ext_1"}
    gateway.release_lane(res_ext_ok, status_code=200, error_message="")

    # 2. Enable spillover (25% shared cap -> 480 RPD, 10% reserve floor -> 192 RPD) in AppSetting:
    with sqlite_session_factory() as db:
        db.add(
            AppSetting(
                key="copilot_quota_policy",
                value={
                    "enabled": True,
                    "copilot_allow_shared_spillover": True,
                    "shared_copilot_rpd_pct": 25,
                    "shared_interactive_reserve_pct": 10,
                },
            )
        )
        for lane in db.query(AIFleetLane).all():
            lane.cooling_until = None
            lane.last_dispatched_at = 0.0
            lane.interactive_yield_until = None
            lane.status = "ready"
        db.commit()

        summary_on = gateway.get_copilot_governance_summary(db)
        assert summary_on["policy"]["copilot_allow_shared_spillover"] is True
        assert summary_on["copilot_can_use_shared"] is True
        assert summary_on["copilot_spillover_active"] is True
        assert summary_on["dedicated_copilot_rpd"] == 960
        assert summary_on["shared_copilot_cap_rpd"] == 480
        assert summary_on["copilot_rpd_limit"] == 1440
        assert summary_on["extraction_rpd_limit"] == 2400
        assert summary_on["shared_reserve_rpd"] == 192

        barrels_on = gateway.get_copilot_barrel_snapshot(db)
        assert {b["account_id"] for b in barrels_on} == {"cop_1", "sh_1", "sh_2"}

    # When cop_1 is healthy, Copilot still picks cop_1 FIRST
    res_pref, wait_pref, _ = gateway.reserve_lane(purpose="copilot_agent", priority=10)
    assert res_pref is not None and wait_pref == 0.0
    assert res_pref.account_id == "cop_1"
    gateway.commit_lane(res_pref, prompt_tokens=10, candidate_tokens=5, total_tokens=15, purpose="copilot_agent")

    # When cop_1 lanes are cooling, Copilot cleanly spills onto shared ("all") keys (never extraction_only)
    with sqlite_session_factory() as db:
        for lane in db.query(AIFleetLane).all():
            if lane.account_id == "cop_1":
                lane.cooling_until = time.time() + 30.0
        db.commit()

    res_spill, wait_spill, _ = gateway.reserve_lane(purpose="copilot_agent", priority=10)
    assert res_spill is not None and wait_spill == 0.0
    assert res_spill.account_id in {"sh_1", "sh_2"}
    gateway.commit_lane(res_spill, prompt_tokens=10, candidate_tokens=5, total_tokens=15, purpose="copilot_agent")

    # Once shared_copilot_cap (480) is reached, Copilot stops spilling onto shared keys
    with sqlite_session_factory() as db:
        sh_lanes = [l for l in db.query(AIFleetLane).all() if l.account_id in {"sh_1", "sh_2"}]
        sh_lanes[0].copilot_rpd_used = 480
        db.commit()

    res_capped, _, _ = gateway.reserve_lane(purpose="copilot_agent", priority=10)
    assert res_capped is None


def test_copilot_policy_api_persists_spillover_across_fresh_session(monkeypatch, sqlite_session_factory):
    from fastapi.testclient import TestClient

    from app.api.deps import AuthContext, current_auth, current_user
    from app.db.session import get_db
    from app.main import app
    from app.models.tables import AppSetting, AuthSession, User

    accounts = [
        GeminiAccount(id="cop_1", key="AIzaCopilotKey1111111", label="Copilot Key", status="ready", workload_scope="copilot_only"),
        GeminiAccount(id="sh_1", key="AIzaSharedKey11111111", label="Shared Key 1", status="ready", workload_scope="all"),
        GeminiAccount(id="sh_2", key="AIzaSharedKey22222222", label="Shared Key 2", status="ready", workload_scope="all"),
    ]
    fake_pool = _mock_pool_accounts(monkeypatch, accounts)
    fake_pool._max_rpd_per_key = 480
    monkeypatch.setattr(gw_mod, "_is_test_runtime", lambda: False)

    gateway = GeminiFleetGateway(session_factory=sqlite_session_factory)
    monkeypatch.setattr(gw_mod, "get_fleet_gateway", lambda: gateway)

    with sqlite_session_factory() as seed_db:
        admin_user = User(
            id="00000000-0000-0000-0000-0000000000a1",
            name="Admin Governance",
            email="admin.gov@risklocker.test",
            role="admin",
            status="active",
            password_hash="x",
        )
        staff_user = User(
            id="00000000-0000-0000-0000-0000000000b1",
            name="Staff Governance",
            email="staff.gov@risklocker.test",
            role="staff",
            status="active",
            password_hash="x",
        )
        seed_db.add_all([admin_user, staff_user])
        seed_db.commit()
        seed_db.refresh(admin_user)
        seed_db.refresh(staff_user)
        seed_db.expunge_all()

    active_box = {"user": staff_user}

    def _override_db():
        s = sqlite_session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[current_user] = lambda: active_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=active_box["user"],
        session=AuthSession(id="sess-gov", user_id=active_box["user"].id, token_hash="h"),
        raw_token="tok",
    )

    try:
        client = TestClient(app)

        # Staff must be blocked 403
        assert client.get("/api/settings/copilot-policy").status_code == 403
        assert client.put("/api/settings/copilot-policy", json={"copilot_allow_shared_spillover": True}).status_code == 403

        # Admin reads default strict-isolated honest governance summary
        active_box["user"] = admin_user
        r_get1 = client.get("/api/settings/copilot-policy")
        assert r_get1.status_code == 200
        d1 = r_get1.json()
        assert d1["policy"]["copilot_allow_shared_spillover"] is False
        assert d1["copilot_rpd_limit"] == 960
        assert d1["shared_copilot_cap_rpd"] == 0

        # Admin enables spillover + 25% shared cap
        r_put1 = client.put(
            "/api/settings/copilot-policy",
            json={"copilot_allow_shared_spillover": True, "shared_copilot_rpd_pct": 25},
        )
        assert r_put1.status_code == 200
        p1 = r_put1.json()
        assert p1["policy"]["copilot_allow_shared_spillover"] is True
        assert p1["policy"]["shared_copilot_rpd_pct"] == 25
        assert p1["copilot_rpd_limit"] == 1440
        assert p1["shared_copilot_cap_rpd"] == 480

        # Fresh GET + fresh DB session confirm persistence
        r_get2 = client.get("/api/settings/copilot-policy")
        assert r_get2.status_code == 200
        assert r_get2.json()["policy"]["copilot_allow_shared_spillover"] is True
        assert r_get2.json()["copilot_rpd_limit"] == 1440
        with sqlite_session_factory() as fresh_db:
            row = fresh_db.get(AppSetting, "copilot_quota_policy")
            assert row is not None
            assert row.value["copilot_allow_shared_spillover"] is True
            assert row.value["shared_copilot_rpd_pct"] == 25

        # Admin disables spillover -> reverts cleanly
        r_put2 = client.put(
            "/api/settings/copilot-policy",
            json={"copilot_allow_shared_spillover": False},
        )
        assert r_put2.status_code == 200
        assert r_put2.json()["policy"]["copilot_allow_shared_spillover"] is False
        assert r_put2.json()["copilot_rpd_limit"] == 960
        assert r_put2.json()["shared_copilot_cap_rpd"] == 0
    finally:
        app.dependency_overrides.clear()


def test_gateway_spillover_on_503_and_504_and_honest_no_eligible_keys(monkeypatch):
    import httpx

    acc1 = GeminiAccount(id="env_0", key="AIzaKeyOne1234567890", label="Key 1", status="ready", workload_scope="all")
    _mock_pool_accounts(monkeypatch, [acc1])
    gateway = GeminiFleetGateway(force_memory=True)

    # 1. HTTP 503 on requested_model clears requested_model so next attempt succeeds on sibling model
    seen_models_503: list[str] = []

    class _FakeHttpResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self):
            return self._body

    def _post_503_then_ok(url: str, payload_arg: dict, timeout: float):
        model_name = url.split("/models/")[1].split(":")[0]
        seen_models_503.append(model_name)
        if len(seen_models_503) == 1:
            return _FakeHttpResp(503, {"error": {"message": "Service overloaded"}})
        return _FakeHttpResp(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "totalTokenCount": 7},
            },
        )

    res_503 = gateway.execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
        requested_model="gemini-3.1-flash-lite",
        purpose="extraction",
        http_post_fn=_post_503_then_ok,
        sleep_fn=lambda _s: None,
    )
    assert res_503 is not None
    assert seen_models_503 == ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]

    # 2. TimeoutException (504) on requested_model also clears requested_model and fails over to sibling
    gateway2 = GeminiFleetGateway(force_memory=True)
    seen_models_504: list[str] = []

    def _post_timeout_then_ok(url: str, payload_arg: dict, timeout: float):
        model_name = url.split("/models/")[1].split(":")[0]
        seen_models_504.append(model_name)
        if len(seen_models_504) == 1:
            raise httpx.ReadTimeout("timed out")
        return _FakeHttpResp(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "totalTokenCount": 7},
            },
        )

    res_504 = gateway2.execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
        requested_model="gemini-3.1-flash-lite",
        purpose="extraction",
        http_post_fn=_post_timeout_then_ok,
        sleep_fn=lambda _s: None,
    )
    assert res_504 is not None
    assert seen_models_504 == ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]

    # 3. Scope mismatch (only copilot_only key for non_motor purpose) raises non-RPD diagnostic error
    cop_only = GeminiAccount(id="cop_only", key="AIzaCopKey1234567890", label="Copilot Only", status="ready", workload_scope="copilot_only")
    _mock_pool_accounts(monkeypatch, [cop_only])
    gateway3 = GeminiFleetGateway(force_memory=True)
    with pytest.raises(QuotaExhaustedError) as exc_scope:
        gateway3.execute_gemini_request(
            payload={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
            purpose="non_motor_extract",
            allow_quota_raise=True,
        )
    assert exc_scope.value.is_daily_exhausted is False
    assert "No active Gemini keys eligible" in str(exc_scope.value)
    assert "daily RPD quota" not in str(exc_scope.value)

    # 4. All lanes quarantined_auth (401/403) also raises non-RPD diagnostic error
    shared = GeminiAccount(id="sh_q", key="AIzaShKey12345678901", label="Shared", status="ready", workload_scope="all")
    _mock_pool_accounts(monkeypatch, [shared])
    gateway4 = GeminiFleetGateway(force_memory=True)
    r_q, _, _ = gateway4.reserve_lane(purpose="extraction")
    assert r_q is not None
    gateway4.release_lane(r_q, status_code=403, error_message="PERMISSION_DENIED")
    with pytest.raises(QuotaExhaustedError) as exc_auth:
        gateway4.execute_gemini_request(
            payload={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
            purpose="extraction",
            allow_quota_raise=True,
        )
    assert exc_auth.value.is_daily_exhausted is False
    assert "No active Gemini keys eligible" in str(exc_auth.value)


def test_gateway_503_backoff_recovers_without_false_no_eligible_keys(monkeypatch):
    from app.extraction.model_discovery_service import ALLOWED_PRODUCTION_MODELS

    acc = GeminiAccount(id="env_0", key="AIzaKeyOne1234567890", label="Key 1", status="ready", workload_scope="all")
    _mock_pool_accounts(monkeypatch, [acc])
    gateway = GeminiFleetGateway(force_memory=True)

    calls: list[str] = []
    sleeps: list[float] = []

    class _FakeResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self):
            return self._body

    # Attempts 1 & 2 both return 503 (saturating ALL 2 lanes for this key),
    # then Attempt 3 recovers after clearing transient_excluded + sleeping backoff.
    def _post_503_all_then_ok(url: str, payload_arg: dict, timeout: float):
        model_name = url.split("/models/")[1].split(":")[0]
        assert model_name in ALLOWED_PRODUCTION_MODELS
        calls.append(model_name)
        if len(calls) <= 2:
            return _FakeResp(503, {"error": {"message": "This model is currently experiencing high demand."}})
        return _FakeResp(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": "recovered"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3, "totalTokenCount": 13},
            },
        )

    res = gateway.execute_gemini_request(
        payload={"contents": [{"role": "user", "parts": [{"text": "hello"}]}]},
        requested_model="gemini-3.1-flash-lite",
        purpose="extraction",
        max_attempts=5,
        http_post_fn=_post_503_all_then_ok,
        sleep_fn=lambda s: sleeps.append(float(s)),
    )
    assert res is not None
    assert len(calls) == 3
    assert set(calls) <= ALLOWED_PRODUCTION_MODELS
    assert any(s > 0.5 for s in sleeps)

    # Sustained 503 exhaustion across all attempts raises QuotaExhaustedError(status_code=503, is_daily_exhausted=False)
    gw_exhaust = GeminiFleetGateway(force_memory=True)
    with pytest.raises(QuotaExhaustedError) as exc_503:
        gw_exhaust.execute_gemini_request(
            payload={"contents": [{"role": "user", "parts": [{"text": "hello"}]}]},
            purpose="extraction",
            max_attempts=3,
            allow_quota_raise=True,
            http_post_fn=lambda u, p, t: _FakeResp(503, {"error": {"message": "High demand"}}),
            sleep_fn=lambda _s: None,
        )
    assert exc_503.value.status_code == 503
    assert exc_503.value.is_daily_exhausted is False


def test_visual_crops_use_jpeg_and_worker_requeues_transient_503(monkeypatch):
    import fitz
    from app.extraction import gemini_extractor, visual_zone_crops
    from app.core.errors import AIExtractionUnavailableException
    from app.models.tables import Job, User, new_id
    from app.workers import extraction_worker

    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((40, 50), "Liberty General Insurance Registration ABC1234 Basic 1000.00 Total 1090.00")
    pdf_bytes = doc.tobytes()
    doc.close()

    crops = visual_zone_crops.render_schedule_and_pricing_crops(pdf_bytes)
    assert crops
    assert crops[0][0][:3] == b"\xff\xd8\xff"
    assert gemini_extractor._detect_image_mime(crops[0][0]) == "image/jpeg"

    # Worker requeues (instead of failing) on transient 503 AIExtractionUnavailableException
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as db:
        u = User(id=new_id(), name="Worker Test", email="worker@risklocker.test", role="staff", status="active", password_hash="x")
        j = Job(
            id=new_id(),
            job_type="extract_pdf",
            idempotency_key="idem-503",
            owner_id=u.id,
            state="queued",
            priority=10,
            payload={},
            result={},
            safe_error={},
            progress=0,
            phase="queued",
            attempt=0,
            max_attempts=3,
            available_at=datetime.now(timezone.utc),
        )
        db.add_all([u, j])
        db.commit()

        def _raise_503(*args, **kwargs):
            raise AIExtractionUnavailableException(
                reason="Service temporarily overloaded",
                status_code=503,
                detail="Service temporarily overloaded",
            )

        monkeypatch.setattr(extraction_worker, "process_extraction_job", _raise_503)
        res_job = extraction_worker.run_one_job(db, SimpleNamespace(), worker_id="w-1", storage=SimpleNamespace())
        assert res_job is not None
        assert res_job.state == "queued"
        assert res_job.attempt == 0
        assert res_job.paused_reason and "overloaded" in res_job.paused_reason.lower()




