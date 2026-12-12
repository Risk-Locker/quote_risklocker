"""Bootstrap the test session's gitignored base temp directory.

pytest.ini points --basetemp at ``.qc-tmp/pytest``, which does not exist on a
clean checkout (the folder is gitignored). pytest 7.x creates the basetemp with
``Path.mkdir()`` without parents, so the parent ``.qc-tmp`` must exist before
any tmp_path fixture resolves. Creating it here, at conftest import time,
guarantees every test can run on a fresh machine and a clean CI runner.
"""

import os
import sys
import threading
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

_QCTMP_PYTEST = _ROOT / ".qc-tmp" / "pytest"
_QCTMP_PYTEST.mkdir(parents=True, exist_ok=True)

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.tables import Base

_LIVE_GEMINI_LOCK = threading.Lock()
_LIVE_GEMINI_LAST_CALL_TS = 0.0
_LIVE_GEMINI_CALL_COUNT = 0


def _live_gemini_enabled() -> bool:
    return os.getenv("RL_LIVE_GEMINI_TESTS", "").strip().lower() in {"1", "true", "yes", "on"}


class LiveGeminiPacer:
    """Sequential cooldown pacer and call-budget cap for live Gemini API tests."""

    def __init__(self, *, pace_seconds: float, max_calls: int) -> None:
        self.pace_seconds = max(1.0, pace_seconds)
        self.max_calls = max(1, max_calls)

    def acquire_slot(self, reason: str = "") -> int:
        global _LIVE_GEMINI_LAST_CALL_TS, _LIVE_GEMINI_CALL_COUNT
        with _LIVE_GEMINI_LOCK:
            if _LIVE_GEMINI_CALL_COUNT >= self.max_calls:
                pytest.skip(
                    f"Live Gemini call budget exhausted ({_LIVE_GEMINI_CALL_COUNT}/{self.max_calls}); "
                    f"increase RL_LIVE_GEMINI_MAX_CALLS if needed. ({reason})"
                )
            now = time.monotonic()
            elapsed = now - _LIVE_GEMINI_LAST_CALL_TS
            if _LIVE_GEMINI_LAST_CALL_TS > 0.0 and elapsed < self.pace_seconds:
                time.sleep(self.pace_seconds - elapsed)
            _LIVE_GEMINI_LAST_CALL_TS = time.monotonic()
            _LIVE_GEMINI_CALL_COUNT += 1
            return _LIVE_GEMINI_CALL_COUNT


@pytest.fixture
def live_gemini_pacer():
    """Opt-in pacer for realistic live Gemini tests; prevents burst RPM/RPD spikes."""
    if not _live_gemini_enabled():
        pytest.skip("Set RL_LIVE_GEMINI_TESTS=1 to run paced live Gemini API tests.")
    pace_s = float(os.getenv("RL_LIVE_GEMINI_PACE_SECONDS", "5.0") or "5.0")
    max_calls = int(os.getenv("RL_LIVE_GEMINI_MAX_CALLS", "8") or "8")
    return LiveGeminiPacer(pace_seconds=pace_s, max_calls=max_calls)


@pytest.fixture(autouse=True)
def _block_live_resend_in_tests(monkeypatch):
    """Prevent automated tests from sending live Resend API emails unless explicitly opted in."""
    if os.getenv("RL_LIVE_RESEND_TESTS", "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    _orig_post = httpx.Client.post

    def _guarded_post(self, url, *args, **kwargs):
        if "api.resend.com" in str(url):
            return httpx.Response(
                200,
                json={"id": "test-suppressed"},
                request=httpx.Request("POST", str(url)),
            )
        return _orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", _guarded_post)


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

