"""Hermetic unit tests for GeminiAccountManager, safety limits, rotation, and settings API."""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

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
        "GEMINI_API_KEY": "AIzaSyPrimaryEnvKey12345678901234567890",
        "GEMINI_MODEL": "gemini-3.1-flash-lite-preview",
        "GEMINI_MAX_RPD_PER_KEY": "440",
        "GEMINI_MAX_RPM_PER_KEY": "10",
        "GEMINI_MAX_TPM_PER_KEY": "100000",
        "GEMINI_MAX_PROMPT_TOKENS": "60000",
    }
)

from app.api import routes
from app.api.deps import current_user, settings_dep
from app.core.errors import register_error_handlers
from app.db.session import get_db
from app.extraction.gemini_extractor import (
    GeminiAccount,
    GeminiAccountManager,
    estimate_and_guard_payload,
    get_key_pool,
)
from app.models.tables import AppSetting, User


def _test_settings():
    return SimpleNamespace(
        app_env="test",
        cors_origins=("http://localhost:3000",),
        session_cookie_name="risklocker_session",
        session_cookie_secure=False,
        session_idle_hours=8,
        session_max_days=30,
        auth_hash_secret="test-auth-hash-secret-that-is-long-enough",
        max_upload_files=1,
        max_upload_bytes=1024 * 1024,
        max_source_pdf_bytes=20 * 1024 * 1024,
        trash_retention_days=14,
        gemini_api_keys=("AIzaSyPrimaryEnvKey12345678901234567890",),
        gemini_model="gemini-3.1-flash-lite-preview",
        gemini_max_rpd_per_key=440,
        gemini_max_rpm_per_key=10,
        gemini_max_tpm_per_key=100_000,
        gemini_max_prompt_tokens=60_000,
        gemini_max_accounts=6,
    )


def _admin_user() -> User:
    now = datetime.now(timezone.utc)
    return User(
        id=str(uuid4()),
        email="admin@risklocker.com",
        password_hash="",
        role="admin",
        status="active",
        created_at=now,
        updated_at=now,
    )


class MemoryDb:
    def __init__(self):
        self.store: dict[str, Any] = {}

    def get(self, model: Any, key: Any) -> Any:
        if model is AppSetting:
            return self.store.get(key)
        return None

    def add(self, obj: Any) -> None:
        if isinstance(obj, AppSetting):
            self.store[obj.key] = obj

    def commit(self) -> None:
        pass

    def refresh(self, _obj: Any) -> None:
        pass


def _http_client(*, user: User | None = None, db: MemoryDb | None = None) -> TestClient:
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router)
    memory_db = db or MemoryDb()
    app.dependency_overrides[get_db] = lambda: memory_db
    app.dependency_overrides[settings_dep] = _test_settings
    if user:
        app.dependency_overrides[current_user] = lambda: user
    return TestClient(app)


def test_gemini_account_manager_init():
    keys = ("AIzaSyPrimaryEnvKey12345678901234567890",)
    mgr = GeminiAccountManager(keys)
    accounts = mgr.get_accounts()
    assert len(accounts) == 1
    assert accounts[0].source == "test"
    assert accounts[0].masked_key.startswith("AIzaSy")
    assert accounts[0].masked_key.endswith("7890")
    assert mgr.get_next_key() == "AIzaSyPrimaryEnvKey12345678901234567890"


def test_gemini_auto_failover_on_rpm_cap():
    mgr = GeminiAccountManager(
        (
            "AIzaSyKeyOne1111111111111111111111111111",
            "AIzaSyKeyTwo2222222222222222222222222222",
        )
    )
    # Record 10 calls for Account 1 within 60s
    for _ in range(10):
        mgr.record_request("AIzaSyKeyOne1111111111111111111111111111")

    # Account 1 reached 10 RPM -> next call must auto-switch to Account 2
    next_key = mgr.get_next_key()
    assert next_key == "AIzaSyKeyTwo2222222222222222222222222222"
    assert mgr.get_accounts()[0].status == "cooling_rpm"
    assert "10 RPM" in (mgr.get_accounts()[1].last_switch_reason or "")


def test_gemini_auto_failover_on_rpd_cap():
    mgr = GeminiAccountManager(
        (
            "AIzaSyKeyOne1111111111111111111111111111",
            "AIzaSyKeyTwo2222222222222222222222222222",
        )
    )
    # Set Account 1 requests today to 440
    mgr.get_accounts()[0].request_count_today = 440

    next_key = mgr.get_next_key()
    assert next_key == "AIzaSyKeyTwo2222222222222222222222222222"
    assert mgr.get_accounts()[0].status == "exhausted_rpd"


def test_gemini_hard_pool_cutoff():
    mgr = GeminiAccountManager(
        (
            "AIzaSyKeyOne1111111111111111111111111111",
            "AIzaSyKeyTwo2222222222222222222222222222",
        )
    )
    mgr.get_accounts()[0].request_count_today = 440
    mgr.get_accounts()[1].request_count_today = 440

    # Both capped at 440 -> hard pool cutoff -> returns None immediately
    next_key = mgr.get_next_key()
    assert next_key is None
    stats = mgr.get_quota_stats()
    assert stats["pool_cutoff_active"] is True
    assert stats["pool_rpd_remaining"] == 0


def test_gemini_429_rpm_cooling_vs_rpd_quarantine():
    mgr = GeminiAccountManager(("AIzaSyKeyOne1111111111111111111111111111",))
    key = "AIzaSyKeyOne1111111111111111111111111111"

    # Test 429 when under daily quota -> sets 65s cooling
    mgr.record_failure(429, "Quota exceeded for quota metric 'requests per minute'", key=key)
    acc = mgr.get_accounts()[0]
    assert acc.status == "cooling_rpm"
    assert acc.cooling_until is not None

    # Test 429 when at or over 440 daily requests -> sets daily exhausted
    acc.request_count_today = 440
    mgr.record_failure(429, "Daily quota limit reached", key=key)
    assert acc.status == "exhausted_rpd"


def test_gemini_prompt_token_compaction_guard():
    huge_text = "Policy terms and conditions\n\n\n\n" * 15_000
    payload = {
        "contents": [{"parts": [{"text": huge_text}]}],
        "system_instruction": {"parts": [{"text": "System prompt"}]},
    }
    guarded = estimate_and_guard_payload(payload, max_tokens=60_000)
    guarded_text = guarded["contents"][0]["parts"][0]["text"]
    assert len(guarded_text) < len(huge_text)
    assert "[... TRUNCATED MIDDLE FOR TOKEN SAFETY LIMIT ...]" in guarded_text


def test_settings_add_and_delete_manual_key():
    from app.services import gemini_account_service as _gas

    _gas._account_manager = None
    db = MemoryDb()
    client = _http_client(user=_admin_user(), db=db)

    # 1. Invalid key format check
    bad_res = client.post("/settings/gemini/keys", json={"key": "invalid_short_key"})
    assert bad_res.status_code == 400

    # 2. Add two DB-managed keys (no .env keys exist anymore)
    key1 = "AIzaSyManualAccount1TestKey123456789011"
    key2 = "AIzaSyManualAccount2TestKey123456789012"
    res1 = client.post(
        "/settings/gemini/keys",
        json={"key": key1, "label": "Account 1 Test", "workload_scope": "copilot_only"},
    )
    assert res1.status_code == 200
    res = client.post(
        "/settings/gemini/keys",
        json={"key": key2, "label": "Account 2 Test"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "Account added to pool" in data["message"]
    key_id = data["account"]["id"]

    # Verify both keys are saved in AppSetting in DB
    setting = db.get(AppSetting, "gemini_manual_api_keys")
    assert setting is not None
    assert len(setting.value["keys"]) == 2
    assert setting.value["keys"][1]["key"] == key2

    # 3. Check /settings/limits reflects 2 accounts
    limits_res = client.get("/settings/limits")
    assert limits_res.status_code == 200
    gemini_data = limits_res.json()["gemini"]
    assert len(gemini_data["accounts"]) == 2

    # 4. Switch active account to Account 2
    switch_res = client.post("/settings/gemini/switch-account", json={"account_index": 1})
    assert switch_res.status_code == 200
    assert switch_res.json()["active_account_index"] == 1

    # 5. Delete second DB-managed key
    del_res = client.delete(f"/settings/gemini/keys/{key_id}")
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True
    assert len(db.get(AppSetting, "gemini_manual_api_keys").value["keys"]) == 1


def test_settings_add_aq_prefix_manual_key():
    """Verify modern Google AI Studio keys starting with 'AQ.' pass formatting validation and probe."""
    db = MemoryDb()
    client = _http_client(user=_admin_user(), db=db)

    aq_key = "AQ.Ab8ManualAccountTestKey123456789012"
    res = client.post(
        "/settings/gemini/keys",
        json={"key": aq_key, "label": "Account AQ Test"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "Account added to pool" in data["message"]
    assert data["account"]["masked_key"].startswith("AQ.Ab8")


def test_gemini_parallel_fleet_math_and_independent_model_quotas():
    mgr = GeminiAccountManager(
        (
            "AIzaSyKeyOne1111111111111111111111111111",
            "AIzaSyKeyTwo2222222222222222222222222222",
        )
    )
    # Configure 460 RPD buffer, 12 RPM buffer, 220k TPM buffer per model
    mgr._max_rpd_per_key = 460
    mgr._max_rpm_per_key = 12
    mgr._max_tpm_per_key = 220_000
    mgr._init_parallel_slots()

    stats = mgr.get_quota_stats()
    fleet = stats["fleet_summary"]

    assert fleet["keys_count"] == 2
    assert fleet["models_per_key"] == 2
    assert fleet["total_parallel_endpoints"] == 4
    # 4 endpoints * 460 = 1,840 RPD buffered
    assert fleet["fleet_rpd_limit"] == 1840
    # 4 endpoints * 500 = 2,000 RPD raw
    assert fleet["raw_rpd_capacity"] == 2000
    # 4 endpoints * 12 = 48 RPM buffered
    assert fleet["fleet_rpm_limit"] == 48
    # 4 endpoints * 15 = 60 RPM raw
    assert fleet["raw_rpm_capacity"] == 60
    # 4 endpoints * 220,000 = 880,000 TPM buffered
    assert fleet["fleet_tpm_limit"] == 880_000

    endpoints = stats["endpoints"]
    assert len(endpoints) == 4
    for ep in endpoints:
        assert ep["rpd_limit"] == 460
        assert ep["rpm_limit"] == 12
        assert ep["tpm_limit"] == 220_000


def test_gemini_independent_key_pausing_and_dynamic_capacity_scaling():
    mgr = GeminiAccountManager(
        (
            "AIzaSyKeyAlpha11111111111111111111111111",
            "AIzaSyKeyBeta222222222222222222222222222",
        )
    )
    mgr._max_rpd_per_key = 480
    mgr._max_rpm_per_key = 13
    mgr._max_tpm_per_key = 200_000
    mgr._init_parallel_slots()

    # 1. Initially both keys are active
    stats = mgr.get_quota_stats()
    assert stats["active_keys_count"] == 2
    assert stats["status"] == "ready"
    assert stats["status_label"] == "Fleet Online · All Keys Active"
    assert stats["fleet_summary"]["fleet_rpd_limit"] == 4 * 480
    assert stats["fleet_summary"]["fleet_rpm_limit"] == 4 * 13
    for acc in stats["accounts"]:
        assert acc["is_active"] is True
        assert acc["status_label"] == "Active"

    # 2. Pause Key 1 independently
    key1_id = mgr.get_accounts()[0].id
    mgr.set_account_paused(key1_id, paused=True)

    stats1 = mgr.get_quota_stats()
    assert stats1["active_keys_count"] == 1
    assert stats1["status"] == "ready"
    assert stats1["fleet_summary"]["active_parallel_endpoints"] == 2
    assert stats1["fleet_summary"]["fleet_rpd_limit"] == 2 * 480
    assert stats1["fleet_summary"]["fleet_rpm_limit"] == 2 * 13
    # Check that endpoints for Key 1 are marked Off · Paused
    key1_endpoints = [ep for ep in stats1["endpoints"] if ep["slot_id"].startswith("AIzaSy...1111")]
    for ep in key1_endpoints:
        assert ep["is_ready"] is False
        assert ep["status_label"] == "Off · Paused"

    # 3. Pause Key 2 independently as well -> Total Fleet Off
    key2_id = mgr.get_accounts()[1].id
    mgr.set_account_paused(key2_id, paused=True)

    stats2 = mgr.get_quota_stats()
    assert stats2["active_keys_count"] == 0
    assert stats2["active"] is False
    assert stats2["status"] == "paused"
    assert stats2["status_label"] == "Fleet Offline (All Keys Paused)"
    assert stats2["fleet_summary"]["active_parallel_endpoints"] == 0
    assert stats2["fleet_summary"]["fleet_rpd_limit"] == 0
    assert stats2["fleet_summary"]["fleet_rpm_limit"] == 0

    # 4. Resume Key 1 -> Fleet partially online again
    mgr.set_account_paused(key1_id, paused=False)
    stats3 = mgr.get_quota_stats()
    assert stats3["active_keys_count"] == 1
    assert stats3["active"] is True
    assert stats3["fleet_summary"]["active_parallel_endpoints"] == 2


def test_probe_single_key_never_masks_model_404_as_200(monkeypatch):
    import httpx
    from unittest.mock import patch

    class _FakeResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self):
            return self._body

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, **_kwargs):
            if "/models/gemini-3.1-flash-lite" in url:
                return _FakeResp(404, {"error": {"message": "models/gemini-3.1-flash-lite is not found"}})
            if "/models?" in url:
                return _FakeResp(200, {"models": [{"name": "models/gemini-3.5-flash-lite"}]})
            return _FakeResp(500, {})

    with patch.object(httpx, "Client", _FakeClient):
        res = GeminiAccountManager._probe_single_key_http("AIzaFakeValidKey1234567890", "gemini-3.1-flash-lite")

    assert res["ok"] is False
    assert res["status_code"] == 404
    assert res.get("error_kind") == "model_not_found"
    assert "404" in (res["error"] or "")

    # Also verify probe_model records model_not_found cleanly when probe_single_key returns 404
    mgr = GeminiAccountManager(("AIzaSyKeyProbe404Test11111111111111111",))
    monkeypatch.setattr(
        GeminiAccountManager,
        "probe_single_key",
        staticmethod(lambda key, model=None: res),
    )
    probe_out = mgr.probe_model(model="gemini-3.1-flash-lite")
    assert probe_out["overall_ok"] is False
    assert probe_out["all_ok"] is False
    assert probe_out["results"][0]["status_code"] == 404
    assert probe_out["results"][0]["error_kind"] == "model_not_found"
    assert mgr.get_accounts()[0].status == "model_not_found"



