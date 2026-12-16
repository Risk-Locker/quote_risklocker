"""Thread-safe multi-account Gemini manager for Key Pooling and Rotation."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Sequence

import httpx

from app.core.config import get_settings, resolve_active_gemini_model

logger = logging.getLogger(__name__)

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("Asia/Kuala_Lumpur")
    PT_TZ = ZoneInfo("America/Los_Angeles")
except Exception:
    LOCAL_TZ = timezone.utc
    PT_TZ = timezone.utc


def get_current_local_date() -> str:
    """Return calendar date YYYY-MM-DD in Asia/Kuala_Lumpur (UTC+8)."""
    return datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")


def get_pt_cycle_date_for_time(dt: datetime) -> str:
    """Return Google AI Studio quota cycle calendar date YYYY-MM-DD in Pacific Time.

    Google AI Studio resets daily quota at 12:00 AM Pacific Time (4:00 PM MYT in winter / 3:00 PM MYT in summer).
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(PT_TZ).strftime("%Y-%m-%d")


def get_current_pt_cycle_date() -> str:
    """Return current active Google AI Studio quota cycle date YYYY-MM-DD."""
    return datetime.now(PT_TZ).strftime("%Y-%m-%d")


def persist_call_log(
    account_id: str,
    api_key_masked: str | None,
    model: str,
    endpoint_slot: str | None,
    status_code: int,
    is_success: bool,
    prompt_tokens: int = 0,
    candidate_tokens: int = 0,
    total_tokens: int = 0,
    latency_ms: int = 0,
    error_message: str | None = None,
    purpose: str = "extraction",
    actor_user_id: str | None = None,
    job_id: str | None = None,
    upload_run_id: str | None = None,
    filename: str | None = None,
    session_id: str | None = None,
    db: Any = None,
) -> None:
    """Atomically record call metrics into gemini_api_call_logs table."""
    import os, sys
    if os.getenv("APP_ENV") == "test" or "pytest" in sys.modules:
        return

    today_str = get_current_pt_cycle_date()

    def _do_insert(session: Any):
        from app.models.tables import GeminiApiCallLog
        entry = GeminiApiCallLog(
            account_id=account_id or "unknown",
            api_key_masked=api_key_masked or None,
            model=model or "unknown",
            endpoint_slot=endpoint_slot or None,
            purpose=(purpose or "extraction")[:40],
            actor_user_id=actor_user_id or None,
            job_id=job_id or None,
            upload_run_id=upload_run_id or None,
            filename=filename[:255] if filename else None,
            session_id=session_id or None,
            status_code=status_code,
            is_success=is_success,
            prompt_tokens=prompt_tokens or 0,
            candidate_tokens=candidate_tokens or 0,
            total_tokens=total_tokens or 0,
            latency_ms=latency_ms or 0,
            error_message=error_message[:1000] if error_message else None,
            local_date=today_str,
        )
        session.add(entry)
        session.commit()

    if db is not None:
        try:
            _do_insert(db)
        except Exception as exc:
            logger.debug("Could not insert Gemini call log with session: %s", exc)
    else:
        try:
            from app.db.session import SessionLocal
            with SessionLocal() as session:
                _do_insert(session)
        except Exception as exc:
            logger.debug("Could not insert Gemini call log with SessionLocal: %s", exc)



@dataclass
class GeminiAccount:
    """Represents a single Google Cloud account / Gemini API key with granular rate tracking."""
    id: str
    key: str
    label: str
    source: str = "env"  # "env" | "manual"
    status: str = "untested"  # "ready" | "cooling_rpm" | "exhausted_rpd" | "denied" | "invalid_key" | "model_not_found" | "error" | "untested"
    status_label: str = "Untested"
    status_color: str = "gray"

    # Rate tracking
    request_timestamps_min: list[float] = field(default_factory=list)
    request_count_today: int = 0
    token_timestamps_min: list[tuple[float, int]] = field(default_factory=list)
    tokens_today: int = 0
    last_dispatched_at: float = 0.0

    # Safety & cooldown timers
    cooling_until: float | None = None
    quarantine_until: float | None = None
    last_switch_reason: str | None = None

    # Diagnostics
    last_probed_at: str | None = None
    last_success_at: str | None = None
    last_error_at: str | None = None
    last_error_code: int | None = None
    last_error_message: str | None = None
    successful_calls: int = 0
    failed_calls: int = 0
    is_paused: bool = False
    workload_scope: str = "all"  # "all" | "extraction_only" | "copilot_only" | "non_motor_only"

    @property
    def masked_key(self) -> str:
        if not self.key:
            return ""
        if len(self.key) <= 10:
            return self.key[:2] + "..." + self.key[-2:]
        return self.key[:6] + "..." + self.key[-4:]


PARALLEL_MODELS: tuple[str, ...] = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")


class GeminiAccountManager:
    """Thread-safe multi-account Gemini manager supporting up to 8+ parallel model endpoints (2N x 13 RPM, 200k TPM, 480 RPD)."""

    def __init__(self, keys: Sequence[str] = ()):
        self._lock = threading.RLock()
        settings = get_settings()
        self._max_rpd_per_key = getattr(settings, "gemini_max_rpd_per_key", 480)
        self._max_rpm_per_key = getattr(settings, "gemini_max_rpm_per_key", 13)
        self._max_tpm_per_key = getattr(settings, "gemini_max_tpm_per_key", 220_000)
        self._max_prompt_tokens = getattr(settings, "gemini_max_prompt_tokens", 60_000)
        self._max_accounts = getattr(settings, "gemini_max_accounts", 16)

        self._accounts: list[GeminiAccount] = []
        self._active_index: int = 0
        self._last_reset_date: str = get_current_pt_cycle_date()
        self._last_probe_cached_time: float = 0.0
        self._pool_cutoff_active: bool = False
        self._parallel_slots: dict[str, dict[str, Any]] = {}

        # Global aggregate stats
        self._total_prompt_tokens: int = 0
        self._total_candidate_tokens: int = 0
        self._total_tokens: int = 0
        self._successful_calls: int = 0
        self._failed_calls: int = 0

        # Optional constructor keys are only accepted in hermetic test runs
        import os, sys
        if keys and (os.getenv("APP_ENV") == "test" or "pytest" in sys.modules):
            for idx, k in enumerate(keys):
                if k.strip():
                    self._accounts.append(
                        GeminiAccount(
                            id=f"test_{idx}",
                            key=k.strip(),
                            label=f"Account {idx + 1} (Test)",
                            source="test",
                            status="ready",
                            status_label="Ready · Test",
                            status_color="green",
                        )
                    )
        self._init_parallel_slots()

    def _check_daily_reset(self) -> None:
        """Reset daily quotas and quarantines when passing 12:00 AM Pacific Time (4 PM MYT winter / 3 PM MYT summer)."""
        current_cycle = get_current_pt_cycle_date()
        if current_cycle != self._last_reset_date:
            self._last_reset_date = current_cycle
            for acc in self._accounts:
                acc.request_count_today = 0
                acc.tokens_today = 0
                if acc.status == "exhausted_rpd":
                    acc.status = "ready"
                    acc.status_label = "Ready"
                    acc.status_color = "green"
                acc.quarantine_until = None
            for slot in self._parallel_slots.values():
                slot["request_count_today"] = 0
            self._pool_cutoff_active = False

    def sync_accounts(self, db: Any = None) -> None:
        """Sync accounts exclusively from Postgres AppSetting keys without losing live metrics."""
        import os, sys

        with self._lock:
            self._check_daily_reset()
            in_test = os.getenv("APP_ENV") == "test" or "pytest" in sys.modules

            manual_items: list[dict[str, Any]] = []
            paused_ids: set[str] = set()
            scope_map: dict[str, str] = {}
            if db is not None:
                from app.models.tables import AppSetting
                setting = db.get(AppSetting, "gemini_manual_api_keys")
                if setting and isinstance(setting.value, dict):
                    manual_items = setting.value.get("keys", [])
                p_set = db.get(AppSetting, "gemini_paused_keys")
                if p_set and isinstance(p_set.value, dict):
                    paused_ids = set(p_set.value.get("paused_ids", []))
                s_set = db.get(AppSetting, "gemini_key_workload_scopes")
                if s_set and isinstance(s_set.value, dict):
                    scope_map = dict(s_set.value.get("scopes", {}) or {})
                m_set = db.get(AppSetting, "gemini_model_config")
                if m_set and isinstance(m_set.value, dict):
                    par = m_set.value.get("parallel_models")
                    if par:
                        self._parallel_models = tuple(m for m in par if m in PARALLEL_MODELS)
                    pri = m_set.value.get("primary_model")
                    if pri and pri in PARALLEL_MODELS:
                        self._primary_model = pri
            else:
                if not in_test:
                    try:
                        from app.db.session import SessionLocal
                        from app.models.tables import AppSetting
                        with SessionLocal() as session:
                            setting = session.get(AppSetting, "gemini_manual_api_keys")
                            if setting and isinstance(setting.value, dict):
                                manual_items = setting.value.get("keys", [])
                            p_set = session.get(AppSetting, "gemini_paused_keys")
                            if p_set and isinstance(p_set.value, dict):
                                paused_ids = set(p_set.value.get("paused_ids", []))
                            s_set = session.get(AppSetting, "gemini_key_workload_scopes")
                            if s_set and isinstance(s_set.value, dict):
                                scope_map = dict(s_set.value.get("scopes", {}) or {})
                            m_set = session.get(AppSetting, "gemini_model_config")
                            if m_set and isinstance(m_set.value, dict):
                                par = m_set.value.get("parallel_models")
                                if par:
                                    self._parallel_models = tuple(m for m in par if m in PARALLEL_MODELS)
                                pri = m_set.value.get("primary_model")
                                if pri and pri in PARALLEL_MODELS:
                                    self._primary_model = pri
                    except Exception as exc:
                        logger.debug("Could not read manual keys from DB: %s", exc)

            existing_by_key = {acc.key: acc for acc in self._accounts}
            new_accounts: list[GeminiAccount] = []

            def _norm_scope(val: Any) -> str:
                s = str(val or "all").strip().lower()
                return s if s in ("all", "extraction_only", "copilot_only", "non_motor_only") else "all"

            # 1. Database-managed keys from Postgres AppSetting (only authoritative source)
            for idx, item in enumerate(manual_items):
                k = item.get("key", "").strip()
                if not k or any(na.key == k for na in new_accounts):
                    continue
                acc_id = item.get("id") or f"manual_{idx}"
                acc_label = item.get("label") or f"API Key {len(new_accounts) + 1}"
                is_p = (acc_id in paused_ids) or bool(item.get("is_paused", False))
                w_scope = _norm_scope(scope_map.get(acc_id) or item.get("workload_scope") or (existing_by_key[k].workload_scope if k in existing_by_key else "all"))
                if k in existing_by_key:
                    acc = existing_by_key[k]
                    acc.id = acc_id
                    acc.label = acc_label
                    acc.source = "manual"
                    acc.is_paused = is_p
                    acc.workload_scope = w_scope
                    new_accounts.append(acc)
                else:
                    new_accounts.append(
                        GeminiAccount(
                            id=acc_id,
                            key=k,
                            label=acc_label,
                            source="manual",
                            status=item.get("last_status", "ready"),
                            status_label="Ready · Settings Key" if item.get("last_status") == "ready" else "Untested",
                            status_color="green" if item.get("last_status") == "ready" else "gray",
                            last_probed_at=item.get("last_probed_at"),
                            is_paused=is_p,
                            workload_scope=w_scope,
                        )
                    )

            # Hermetic test-only fallback for in-memory GeminiAccountManager(keys=...) fixtures
            if in_test and not new_accounts:
                for acc in self._accounts:
                    if acc.source == "test":
                        acc.is_paused = acc.id in paused_ids
                        if acc.id in scope_map:
                            acc.workload_scope = _norm_scope(scope_map[acc.id])
                        new_accounts.append(acc)

            # 3. Synchronize honest daily usage counts from Postgres gemini_api_call_logs
            import os, sys
            usage_by_slot: dict[str, int] = {}
            if os.getenv("APP_ENV") != "test" and "pytest" not in sys.modules:
                today_str = get_current_pt_cycle_date()
                usage_by_account: dict[str, int] = {}
                try:
                    from sqlalchemy import text
                    if db is not None:
                        rows = db.execute(
                            text("SELECT account_id, COUNT(*) FROM gemini_api_call_logs WHERE local_date = :dt GROUP BY account_id"),
                            {"dt": today_str}
                        ).fetchall()
                        usage_by_account = {str(r[0]): int(r[1]) for r in rows}
                        slot_rows = db.execute(
                            text("SELECT endpoint_slot, COUNT(*) FROM gemini_api_call_logs WHERE local_date = :dt GROUP BY endpoint_slot"),
                            {"dt": today_str}
                        ).fetchall()
                        usage_by_slot = {str(r[0]): int(r[1]) for r in slot_rows}
                    else:
                        from app.db.session import SessionLocal
                        with SessionLocal() as session:
                            rows = session.execute(
                                text("SELECT account_id, COUNT(*) FROM gemini_api_call_logs WHERE local_date = :dt GROUP BY account_id"),
                                {"dt": today_str}
                            ).fetchall()
                            usage_by_account = {str(r[0]): int(r[1]) for r in rows}
                            slot_rows = session.execute(
                                text("SELECT endpoint_slot, COUNT(*) FROM gemini_api_call_logs WHERE local_date = :dt GROUP BY endpoint_slot"),
                                {"dt": today_str}
                            ).fetchall()
                            usage_by_slot = {str(r[0]): int(r[1]) for r in slot_rows}
                except Exception as exc:
                    logger.debug("Could not sync gemini usage from DB: %s", exc)

                for acc in new_accounts:
                    db_cnt = usage_by_account.get(acc.id, 0)
                    acc.request_count_today = max(acc.request_count_today, db_cnt)

            self._accounts = new_accounts[:self._max_accounts]
            if self._active_index >= len(self._accounts):
                self._active_index = 0
            self._init_parallel_slots()
            if usage_by_slot:
                for s_id, s_data in self._parallel_slots.items():
                    s_data["request_count_today"] = max(s_data.get("request_count_today", 0), usage_by_slot.get(s_id, 0))

    def _init_parallel_slots(self) -> None:
        """Initialize or sync 2 models x N keys parallel slots with independent per-model quota limits (500 RPD / 15 RPM raw; 460 RPD / 12 RPM / 220k TPM buffered)."""
        new_slots: dict[str, dict[str, Any]] = {}
        active_models = getattr(self, "_parallel_models", PARALLEL_MODELS) or PARALLEL_MODELS
        n_models = max(len(active_models), 1)
        # Google AI Studio quotas are per model per key:
        slot_rpm = self._max_rpm_per_key
        slot_tpm = self._max_tpm_per_key
        slot_rpd = self._max_rpd_per_key

        for acc_idx, acc in enumerate(self._accounts):
            for mod_idx, mod_name in enumerate(active_models):
                slot_id = f"{acc.id}::{mod_name}"
                existing = self._parallel_slots.get(slot_id)
                new_slots[slot_id] = {
                    "slot_id": slot_id,
                    "slot_index": acc_idx * n_models + mod_idx,
                    "account_id": acc.id,
                    "account_index": acc_idx,
                    "account_label": acc.label,
                    "key": acc.key,
                    "masked_key": acc.masked_key,
                    "model": mod_name,
                    "rpm_limit": slot_rpm,
                    "tpm_limit": slot_tpm,
                    "rpd_limit": slot_rpd,
                    "request_count_today": existing.get("request_count_today", 0) if existing else 0,
                    "request_timestamps_min": existing["request_timestamps_min"] if existing else [],
                    "token_timestamps_min": existing["token_timestamps_min"] if existing else [],
                    "cooling_until": existing.get("cooling_until") if existing else None,
                    "successful_calls": existing.get("successful_calls", 0) if existing else 0,
                    "failed_calls": existing.get("failed_calls", 0) if existing else 0,
                    "last_error": existing.get("last_error") if existing else None,
                    "last_dispatched_at": existing.get("last_dispatched_at", 0.0) if existing else 0.0,
                }
        self._parallel_slots = new_slots

    def get_fleet_endpoints(self) -> list[dict[str, Any]]:
        """Return the current parallel model endpoints with live minute rates."""
        with self._lock:
            if not self._parallel_slots:
                self._init_parallel_slots()
            now = time.time()
            endpoints = []
            for slot in sorted(self._parallel_slots.values(), key=lambda s: s["slot_index"]):
                slot_rpm_used = sum(1 for t in slot["request_timestamps_min"] if t >= now - 60)
                slot_tpm_used = sum(tok for t, tok in slot["token_timestamps_min"] if t >= now - 60)
                is_cooling = bool(slot["cooling_until"] and now < slot["cooling_until"])
                acc = next((a for a in self._accounts if a.key == slot["key"]), None)
                is_paused = bool(acc and acc.is_paused)

                if is_paused:
                    is_ready = False
                    status_label = "Off · Paused"
                    status_color = "gray"
                elif is_cooling:
                    is_ready = False
                    status_label = "Cooling (60s)"
                    status_color = "amber"
                elif slot_rpm_used >= slot["rpm_limit"] or slot.get("request_count_today", 0) >= slot["rpd_limit"]:
                    is_ready = False
                    status_label = "At Limit"
                    status_color = "amber"
                else:
                    is_ready = True
                    status_label = "Ready"
                    status_color = "green"

                endpoints.append({
                    "slot_id": slot["slot_id"],
                    "slot_index": slot["slot_index"],
                    "account_label": slot["account_label"],
                    "masked_key": slot["masked_key"],
                    "model": slot["model"],
                    "rpm_used": slot_rpm_used,
                    "rpm_limit": slot["rpm_limit"],
                    "rpm_remaining": max(0, slot["rpm_limit"] - slot_rpm_used),
                    "tpm_used": slot_tpm_used,
                    "tpm_limit": slot["tpm_limit"],
                    "tpm_remaining": max(0, slot["tpm_limit"] - slot_tpm_used),
                    "rpd_used": slot.get("request_count_today", 0),
                    "rpd_limit": slot["rpd_limit"],
                    "rpd_remaining": max(0, slot["rpd_limit"] - slot.get("request_count_today", 0)),
                    "cooling_until": slot["cooling_until"],
                    "is_paused": is_paused,
                    "is_ready": is_ready,
                    "status_label": status_label,
                    "status_color": status_color,
                })
            return endpoints

    def acquire_parallel_slot(
        self,
        batch_item_index: int | None = None,
        requested_model: str | None = None,
        exclude_slot_ids: set[str] | None = None,
    ) -> tuple[str, str, str] | None:
        """Acquire a parallel endpoint slot (api_key, model_name, slot_id) honoring 13 RPM / 200k TPM / 480 RPD per model slot."""
        if requested_model is not None and requested_model not in PARALLEL_MODELS:
            raise ValueError(f"Forbidden model tier: {requested_model}. Allowed models: {PARALLEL_MODELS}")

        with self._lock:
            self._check_daily_reset()
            now = time.time()
            if not self._parallel_slots:
                self._init_parallel_slots()
            if not self._parallel_slots:
                return None

            slots_list = sorted(self._parallel_slots.values(), key=lambda s: s["slot_index"])
            if requested_model is not None:
                slots_list = [s for s in slots_list if s["model"] == requested_model]
            if exclude_slot_ids:
                non_excluded = [s for s in slots_list if s["slot_id"] not in exclude_slot_ids]
                if non_excluded:
                    slots_list = non_excluded
            n_slots = len(slots_list)
            if n_slots == 0:
                return None

            # Clean expired cooling
            for slot in slots_list:
                if slot["cooling_until"] and now >= slot["cooling_until"]:
                    slot["cooling_until"] = None

            # Strict S = 2N round-robin equilibrium via PacerSentinel
            from app.extraction.pacer_sentinel import get_pacer_sentinel, SAFE_RPM_CEILING, SAFE_TPM_CEILING, SAFE_RPD_CEILING

            sentinel = get_pacer_sentinel(n_slots)
            if batch_item_index is not None:
                pref_idx = abs(batch_item_index) % n_slots
            else:
                pref_idx = sentinel.next_slot_index()

            ordered = [slots_list[pref_idx]] + [s for i, s in enumerate(slots_list) if i != pref_idx]

            MIN_KEY_SPACING = 1.8
            best_candidate = None

            for slot in ordered:
                acc = next((a for a in self._accounts if a.key == slot["key"]), None)
                if not acc or acc.is_paused or acc.status in ("denied", "invalid_key"):
                    continue
                # Key daily quota: supports len(PARALLEL_MODELS) * max_rpd_per_key across its models
                if acc.request_count_today >= len(PARALLEL_MODELS) * self._max_rpd_per_key:
                    continue
                # Slot daily quota: 480 RPD (buffered) for its specific model
                effective_rpd = min(slot.get("rpd_limit", SAFE_RPD_CEILING), SAFE_RPD_CEILING)
                if slot.get("request_count_today", 0) >= effective_rpd:
                    continue
                if slot["cooling_until"] and now < slot["cooling_until"]:
                    continue

                slot["request_timestamps_min"] = [t for t in slot["request_timestamps_min"] if t >= now - 60]
                slot["token_timestamps_min"] = [(t, tok) for t, tok in slot["token_timestamps_min"] if t >= now - 60]

                s_rpm = len(slot["request_timestamps_min"])
                s_tpm = sum(tok for _, tok in slot["token_timestamps_min"])
                effective_rpm = min(slot.get("rpm_limit", SAFE_RPM_CEILING), SAFE_RPM_CEILING)
                effective_tpm = min(slot.get("tpm_limit", SAFE_TPM_CEILING), SAFE_TPM_CEILING)

                if s_rpm < effective_rpm and s_tpm < effective_tpm:
                    time_since_last = now - getattr(acc, "last_dispatched_at", 0.0)
                    if time_since_last >= MIN_KEY_SPACING:
                        acc.last_dispatched_at = now
                        slot["last_dispatched_at"] = now
                        slot["request_timestamps_min"].append(now)
                        acc.request_timestamps_min.append(now)
                        acc.request_timestamps_min = [t for t in acc.request_timestamps_min if t >= now - 60]
                        acc.request_count_today += 1
                        slot["request_count_today"] = slot.get("request_count_today", 0) + 1
                        return slot["key"], slot["model"], slot["slot_id"]
                    if best_candidate is None:
                        best_candidate = (slot, acc)

            if best_candidate is not None:
                slot, acc = best_candidate
                acc.last_dispatched_at = now
                slot["last_dispatched_at"] = now
                slot["request_timestamps_min"].append(now)
                acc.request_timestamps_min.append(now)
                acc.request_timestamps_min = [t for t in acc.request_timestamps_min if t >= now - 60]
                acc.request_count_today += 1
                slot["request_count_today"] = slot.get("request_count_today", 0) + 1
                return slot["key"], slot["model"], slot["slot_id"]

            return None

    def record_slot_success(
        self,
        slot_id: str,
        prompt_tokens: int = 0,
        candidate_tokens: int = 0,
        total_tokens: int = 0,
        latency_ms: int = 0,
        endpoint_slot_override: str | None = None,
    ) -> None:
        with self._lock:
            now = time.time()
            slot = self._parallel_slots.get(slot_id)
            tok_count = max(0, total_tokens if total_tokens > 0 else (prompt_tokens + candidate_tokens))
            if slot:
                slot["successful_calls"] += 1
                slot["token_timestamps_min"].append((now, tok_count))
                slot["token_timestamps_min"] = [(t, k) for t, k in slot["token_timestamps_min"] if t >= now - 60]
                slot["cooling_until"] = None
                slot["last_error"] = None
            self.record_success(prompt_tokens=prompt_tokens, candidate_tokens=candidate_tokens, total_tokens=total_tokens, key=slot["key"] if slot else None)

            # Atomically persist call log to Postgres
            if slot:
                acc = next((a for a in self._accounts if a.key == slot["key"]), None)
                acc_id = acc.id if acc else slot.get("account_id", "unknown")
                persist_call_log(
                    account_id=acc_id,
                    api_key_masked=slot.get("masked_key"),
                    model=slot.get("model", "unknown"),
                    endpoint_slot=endpoint_slot_override or slot_id,
                    status_code=200,
                    is_success=True,
                    prompt_tokens=prompt_tokens,
                    candidate_tokens=candidate_tokens,
                    total_tokens=tok_count,
                    latency_ms=latency_ms,
                )

    def record_slot_failure(
        self,
        slot_id: str,
        status_code: int | str,
        error_message: str | int = "",
        latency_ms: int = 0,
        endpoint_slot_override: str | None = None,
        cool_slot: bool = True,
    ) -> None:
        # Defensive parameter auto-normalization if arguments were inverted by caller
        if isinstance(status_code, str) and (isinstance(error_message, int) or (isinstance(error_message, str) and error_message.isdigit())):
            status_code, error_message = int(error_message), status_code
        try:
            status_code = int(status_code)
        except Exception:
            status_code = 500
        clean_msg = str(error_message or "")

        with self._lock:
            now = time.time()
            slot = self._parallel_slots.get(slot_id)
            if slot:
                slot["failed_calls"] += 1
                slot["last_error"] = clean_msg
                if status_code == 429 and cool_slot:
                    slot["cooling_until"] = now + 65.0
            if cool_slot or status_code != 429:
                self.record_failure(status_code, clean_msg, key=slot["key"] if slot else None)

            # Atomically persist call log to Postgres
            if slot:
                acc = next((a for a in self._accounts if a.key == slot["key"]), None)
                acc_id = acc.id if acc else slot.get("account_id", "unknown")
                persist_call_log(
                    account_id=acc_id,
                    api_key_masked=slot.get("masked_key"),
                    model=slot.get("model", "unknown"),
                    endpoint_slot=endpoint_slot_override or slot_id,
                    status_code=status_code,
                    is_success=False,
                    error_message=clean_msg,
                    latency_ms=latency_ms,
                )

    def persist_account_call_log(
        self,
        *,
        key: str | None,
        model: str,
        endpoint_slot: str,
        status_code: int,
        is_success: bool,
        prompt_tokens: int = 0,
        candidate_tokens: int = 0,
        total_tokens: int = 0,
        latency_ms: int = 0,
        error_message: str | None = None,
    ) -> None:
        """Persist a direct/spillover/probe call log entry for an account."""
        with self._lock:
            acc = self._find_account_by_key(key)
            acc_id = acc.id if acc else "unknown"
            masked = acc.masked_key if acc else None
        persist_call_log(
            account_id=acc_id,
            api_key_masked=masked,
            model=model,
            endpoint_slot=endpoint_slot,
            status_code=status_code,
            is_success=is_success,
            prompt_tokens=prompt_tokens,
            candidate_tokens=candidate_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            error_message=error_message,
        )

    def get_accounts(self) -> list[GeminiAccount]:
        with self._lock:
            return list(self._accounts)

    def switch_active_account(self, index: int) -> bool:
        """Manually switch active account by index."""
        with self._lock:
            if 0 <= index < len(self._accounts):
                self._active_index = index
                self._accounts[index].last_switch_reason = f"Manually selected Account {index + 1}"
                logger.info("Manually switched active Gemini account to %d (%s)", index + 1, self._accounts[index].label)
                return True
            return False

    def set_account_paused(self, account_id: str, paused: bool = True) -> bool:
        """Pause or unpause an account without modifying or deleting its credentials."""
        with self._lock:
            for acc in self._accounts:
                if acc.id == account_id:
                    acc.is_paused = paused
                    logger.info("Account %s (%s) paused state set to %s", acc.id, acc.label, paused)
                    return True
            return False

    def set_account_workload_scope(self, account_id: str, scope: str) -> bool:
        """Assign an account's workload scope ('all', 'extraction_only', 'copilot_only', or 'non_motor_only')."""
        norm = str(scope or "all").strip().lower()
        if norm not in ("all", "extraction_only", "copilot_only", "non_motor_only"):
            raise ValueError(f"Invalid workload scope: {scope}")
        with self._lock:
            for acc in self._accounts:
                if acc.id == account_id:
                    acc.workload_scope = norm
                    logger.info("Account %s (%s) workload_scope set to %s", acc.id, acc.label, norm)
                    return True
            return False

    def get_next_key(self) -> str | None:
        """Get the active API key enforcing 440 RPD, 10 RPM, 100k TPM and automatic failover."""
        with self._lock:
            self._check_daily_reset()
            if not self._accounts:
                return None

            now = time.time()
            # Clear expired 60s RPM cooling
            for acc in self._accounts:
                if acc.cooling_until and now >= acc.cooling_until:
                    acc.cooling_until = None
                    if acc.status == "cooling_rpm":
                        acc.status = "ready"
                        acc.status_label = "Ready"
                        acc.status_color = "green"

            # Filter non-blocked, under 440 RPD accounts
            available_indices: list[int] = []
            for i, acc in enumerate(self._accounts):
                if acc.status in ("denied", "invalid_key"):
                    continue
                if acc.request_count_today >= self._max_rpd_per_key:
                    acc.status = "exhausted_rpd"
                    acc.status_label = f"Safety Cap ({self._max_rpd_per_key} RPD)"
                    acc.status_color = "amber"
                    continue
                available_indices.append(i)

            if not available_indices:
                logger.warning(
                    "Hard Pool Cutoff active: All Gemini accounts exhausted safety cap (%d RPD) or blocked. Falling back to local OCR/regex.",
                    self._max_rpd_per_key,
                )
                self._pool_cutoff_active = True
                return None

            self._pool_cutoff_active = False

            # Check if current active account is valid and under limits
            active = self._accounts[self._active_index]
            can_use_active = True
            switch_reason = ""

            if active.request_count_today >= self._max_rpd_per_key or active.status in ("exhausted_rpd", "denied", "invalid_key"):
                can_use_active = False
                switch_reason = f"Account {self._active_index + 1} reached {self._max_rpd_per_key} RPD safety cap"
            else:
                rpm_used = sum(1 for t in active.request_timestamps_min if t >= now - 60)
                tpm_used = sum(tok for t, tok in active.token_timestamps_min if t >= now - 60)

                if rpm_used >= self._max_rpm_per_key:
                    can_use_active = False
                    active.status = "cooling_rpm"
                    active.status_label = f"Cooling ({self._max_rpm_per_key} RPM Cap)"
                    active.status_color = "amber"
                    active.cooling_until = now + 65.0
                    switch_reason = f"Account {self._active_index + 1} reached {self._max_rpm_per_key} RPM limit"
                elif tpm_used >= self._max_tpm_per_key:
                    can_use_active = False
                    active.status = "cooling_rpm"
                    active.status_label = f"Cooling ({self._max_tpm_per_key:,} TPM Cap)"
                    active.status_color = "amber"
                    active.cooling_until = now + 65.0
                    switch_reason = f"Account {self._active_index + 1} reached {self._max_tpm_per_key:,} TPM limit"
                elif active.cooling_until and now < active.cooling_until:
                    can_use_active = False
                    switch_reason = f"Account {self._active_index + 1} is cooling down"

            if can_use_active:
                active.request_timestamps_min.append(now)
                active.request_timestamps_min = [t for t in active.request_timestamps_min if t >= now - 60]
                active.request_count_today += 1
                return active.key

            # Find next ready account
            for idx in available_indices:
                cand = self._accounts[idx]
                c_rpm = sum(1 for t in cand.request_timestamps_min if t >= now - 60)
                c_tpm = sum(tok for t, tok in cand.token_timestamps_min if t >= now - 60)
                if c_rpm < self._max_rpm_per_key and c_tpm < self._max_tpm_per_key and (not cand.cooling_until or now >= cand.cooling_until):
                    self._active_index = idx
                    cand.last_switch_reason = f"Auto-switched from Account {self._active_index + 1}: {switch_reason}"
                    logger.info("Auto-switched to Gemini Account %d (%s): %s", idx + 1, cand.label, switch_reason)
                    cand.request_timestamps_min.append(now)
                    cand.request_timestamps_min = [t for t in cand.request_timestamps_min if t >= now - 60]
                    cand.request_count_today += 1
                    return cand.key

            logger.warning("All available accounts are currently in short RPM/TPM cooling. Short wait required.")
            return None

    def get_all_keys(self) -> list[str]:
        with self._lock:
            return [acc.key for acc in self._accounts if acc.status not in ("denied", "invalid_key")]

    def _find_account_by_key(self, key: str | None) -> GeminiAccount | None:
        if not self._accounts:
            return None
        if key:
            for acc in self._accounts:
                if acc.key == key:
                    return acc
        return self._accounts[self._active_index] if 0 <= self._active_index < len(self._accounts) else None

    def record_request(self, key: str | None = None) -> None:
        with self._lock:
            self._check_daily_reset()
            now = time.time()
            acc = self._find_account_by_key(key)
            if acc:
                acc.request_timestamps_min.append(now)
                acc.request_timestamps_min = [t for t in acc.request_timestamps_min if t >= now - 60]
                acc.request_count_today += 1

    def record_success(
        self, prompt_tokens: int = 0, candidate_tokens: int = 0, total_tokens: int = 0, key: str | None = None
    ) -> None:
        with self._lock:
            self._check_daily_reset()
            now = time.time()
            tok_count = max(0, total_tokens if total_tokens > 0 else (prompt_tokens + candidate_tokens))

            self._successful_calls += 1
            self._total_prompt_tokens += max(0, prompt_tokens)
            self._total_candidate_tokens += max(0, candidate_tokens)
            self._total_tokens += tok_count

            acc = self._find_account_by_key(key)
            if acc:
                acc.token_timestamps_min.append((now, tok_count))
                acc.token_timestamps_min = [(t, k) for t, k in acc.token_timestamps_min if t >= now - 60]
                acc.tokens_today += tok_count
                acc.successful_calls += 1
                acc.status = "ready"
                acc.status_label = "Ready"
                acc.status_color = "green"
                acc.last_error_code = None
                acc.last_error_message = None
                acc.last_success_at = datetime.now(timezone.utc).isoformat()
                acc.last_probed_at = acc.last_success_at

    def record_failure(self, status_code: int, error_message: str, key: str | None = None) -> None:
        with self._lock:
            self._failed_calls += 1
            clean_msg = (error_message or "").strip()
            acc = self._find_account_by_key(key)
            if not acc:
                return

            now = time.time()
            acc.failed_calls += 1
            acc.last_error_code = status_code
            acc.last_error_message = clean_msg or f"HTTP {status_code} error from Gemini API"
            acc.last_error_at = datetime.now(timezone.utc).isoformat()
            acc.last_probed_at = acc.last_error_at

            if status_code == 403:
                acc.status = "denied"
                acc.status_label = "Access Denied (403)"
                acc.status_color = "red"
            elif status_code in (400, 401):
                acc.status = "invalid_key"
                acc.status_label = "Invalid Key"
                acc.status_color = "red"
            elif status_code == 429:
                # Discriminate between short 60s RPM spike vs daily quota exhaustion
                is_rpm = "per minute" in clean_msg.lower() or "requests per minute" in clean_msg.lower() or acc.request_count_today < self._max_rpd_per_key
                if is_rpm:
                    acc.status = "cooling_rpm"
                    acc.status_label = "Rate Limited (Cooling 65s)"
                    acc.status_color = "amber"
                    acc.cooling_until = now + 65.0
                else:
                    acc.status = "exhausted_rpd"
                    acc.status_label = "Daily Quota Exhausted"
                    acc.status_color = "amber"
            elif status_code == 404:
                acc.status = "model_not_found"
                acc.status_label = "Model Deprecated (404)"
                acc.status_color = "amber"
            elif status_code == 504:
                acc.status = "timeout"
                acc.status_label = "Timeout (504)"
                acc.status_color = "amber"
            elif status_code in (502, 503):
                acc.status = "ready"
                acc.status_label = f"Transient {status_code}"
                acc.status_color = "amber"
            else:
                acc.status = "error"
                acc.status_label = f"Error ({status_code})"
                acc.status_color = "amber"

    @staticmethod
    def _probe_single_key_http(key: str, target_model: str) -> dict[str, Any]:
        """Execute live Google AI Studio metadata probe without masking model 404s."""
        model_url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}?key={key}"
        list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"

        start_t = time.time()
        try:
            with httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), http2=False) as client:
                res = client.get(model_url)
                latency_ms = int((time.time() - start_t) * 1000)

                def _extract_err(resp: httpx.Response) -> str:
                    try:
                        return str(resp.json().get("error", {}).get("message", "") or "").strip()
                    except Exception:
                        return str(resp.text[:200] or "").strip()

                if res.status_code == 200:
                    return {
                        "ok": True,
                        "status_code": 200,
                        "error": None,
                        "latency_ms": latency_ms,
                        "model": target_model,
                    }

                if res.status_code == 404:
                    err_404 = _extract_err(res)
                    key_valid = False
                    try:
                        list_res = client.get(list_url, timeout=httpx.Timeout(6.0, connect=3.0))
                        latency_ms = int((time.time() - start_t) * 1000)
                        if list_res.status_code == 200:
                            key_valid = True
                        elif list_res.status_code in (400, 401, 403):
                            list_err = _extract_err(list_res)
                            return {
                                "ok": False,
                                "status_code": list_res.status_code,
                                "error": list_err or f"HTTP {list_res.status_code} error from Gemini API",
                                "latency_ms": latency_ms,
                                "model": target_model,
                            }
                    except Exception:
                        pass

                    msg = (
                        f"Model '{target_model}' returned HTTP 404 (not available for this key/endpoint; API key verified valid)."
                        if key_valid
                        else (err_404 or f"Model '{target_model}' returned HTTP 404 (not available for this key/endpoint).")
                    )
                    return {
                        "ok": False,
                        "status_code": 404,
                        "error_kind": "model_not_found",
                        "error": msg,
                        "latency_ms": latency_ms,
                        "model": target_model,
                    }

                err_text = _extract_err(res)
                return {
                    "ok": False,
                    "status_code": res.status_code,
                    "error": err_text or f"HTTP {res.status_code} error from Gemini API",
                    "latency_ms": latency_ms,
                    "model": target_model,
                }
        except httpx.TimeoutException:
            latency_ms = int((time.time() - start_t) * 1000)
            return {
                "ok": False,
                "status_code": 504,
                "error": "Google API metadata check timed out (>8s). Please retry.",
                "latency_ms": latency_ms,
                "model": target_model,
            }
        except Exception as exc:
            latency_ms = int((time.time() - start_t) * 1000)
            return {
                "ok": False,
                "status_code": 500,
                "error": f"Connection error: {str(exc)[:150]}",
                "latency_ms": latency_ms,
                "model": target_model,
            }

    @staticmethod
    def probe_single_key(key: str, model: str | None = None) -> dict[str, Any]:
        """Verify an API key rapidly via Google AI Studio model metadata (0 tokens, ~150ms, no 504)."""
        import os, sys

        if os.getenv("APP_ENV") == "test" or "pytest" in sys.modules:
            active_m = resolve_active_gemini_model(model)
            if "invalid" in key.lower():
                return {"ok": False, "status_code": 400, "error": "API_KEY_INVALID", "latency_ms": 45, "model": active_m}
            if "denied" in key.lower() or "403" in key:
                return {"ok": False, "status_code": 403, "error": "Project access denied", "latency_ms": 50, "model": active_m}
            return {"ok": True, "status_code": 200, "error": None, "latency_ms": 40, "model": active_m}

        settings = get_settings()
        target_model = resolve_active_gemini_model(model or getattr(settings, "gemini_model", None))
        return GeminiAccountManager._probe_single_key_http(key, target_model)

    def probe(self, force: bool = False, model: str | None = None, account_index: int | None = None) -> dict[str, Any]:
        """Actively test generation capability for active account or specified index."""
        import os, sys

        with self._lock:
            self._check_daily_reset()
            now = time.time()
            idx = account_index if account_index is not None and 0 <= account_index < len(self._accounts) else self._active_index

            if not self._accounts:
                return self.get_quota_stats()

            # Cache check
            if not force and (now - self._last_probe_cached_time) < 60.0 and self._accounts[idx].status != "untested":
                return self.get_quota_stats()

            target_acc = self._accounts[idx]
            test_key = target_acc.key

        if os.getenv("APP_ENV") == "test" or "pytest" in sys.modules:
            with self._lock:
                target_acc.status = "ready"
                target_acc.status_label = "Ready · Test Verified"
                target_acc.status_color = "green"
                target_acc.last_probed_at = datetime.now(timezone.utc).isoformat()
                self._last_probe_cached_time = time.time()
                return self.get_quota_stats()

        self.record_request(test_key)
        res = self.probe_single_key(test_key, model=model)
        with self._lock:
            self._last_probe_cached_time = time.time()
            if res["ok"]:
                self.record_success(prompt_tokens=1, candidate_tokens=1, total_tokens=2, key=test_key)
            else:
                self.record_failure(res["status_code"], res["error"] or "Probe failed", key=test_key)

        self.persist_account_call_log(
            key=test_key,
            model=res.get("model") or model or "unknown",
            endpoint_slot=f"probe::{target_acc.id}::{res.get('model') or model or 'default'}",
            status_code=int(res.get("status_code") or (200 if res.get("ok") else 500)),
            is_success=bool(res.get("ok")),
            prompt_tokens=1 if res.get("ok") else 0,
            candidate_tokens=1 if res.get("ok") else 0,
            total_tokens=2 if res.get("ok") else 0,
            latency_ms=int(res.get("latency_ms") or 0),
            error_message=res.get("error"),
        )

        return self.get_quota_stats()

    def probe_model(self, *, model: str, account_index: int | None = None) -> dict[str, Any]:
        """Probe a specific Gemini model across active accounts (or a single account) and persist logs."""
        target_model = resolve_active_gemini_model(model)
        with self._lock:
            self._check_daily_reset()
            if account_index is not None and 0 <= account_index < len(self._accounts):
                targets = [self._accounts[account_index]]
            else:
                targets = [a for a in self._accounts if not a.is_paused]
                if not targets and self._accounts:
                    targets = [self._accounts[0]]
            snapshot = [(a.id, a.label, a.masked_key, a.key) for a in targets]

        results: list[dict[str, Any]] = []
        for acc_id, acc_label, masked, key in snapshot:
            self.record_request(key)
            res = self.probe_single_key(key, model=target_model)
            with self._lock:
                self._last_probe_cached_time = time.time()
                acc_obj = self._find_account_by_key(key)
                if acc_obj:
                    acc_obj.last_probed_at = datetime.now(timezone.utc).isoformat()
                if res["ok"]:
                    self.record_success(prompt_tokens=1, candidate_tokens=1, total_tokens=2, key=key)
                elif int(res.get("status_code") or 0) in (400, 401, 403, 404):
                    self.record_failure(res["status_code"], res["error"] or "Probe failed", key=key)

            self.persist_account_call_log(
                key=key,
                model=target_model,
                endpoint_slot=f"probe::{acc_id}::{target_model}",
                status_code=int(res.get("status_code") or (200 if res.get("ok") else 500)),
                is_success=bool(res.get("ok")),
                prompt_tokens=1 if res.get("ok") else 0,
                candidate_tokens=1 if res.get("ok") else 0,
                total_tokens=2 if res.get("ok") else 0,
                latency_ms=int(res.get("latency_ms") or 0),
                error_message=res.get("error"),
            )
            status_code_val = int(res.get("status_code") or 500)
            results.append(
                {
                    "account_id": acc_id,
                    "label": acc_label,
                    "masked_key": masked,
                    "model": target_model,
                    "ok": bool(res.get("ok")),
                    "status_code": status_code_val,
                    "error_kind": res.get("error_kind") or ("model_not_found" if status_code_val == 404 else None),
                    "latency_ms": int(res.get("latency_ms") or 0),
                    "error": res.get("error"),
                }
            )

        any_ok = any(r["ok"] for r in results)
        all_ok = bool(results) and all(r["ok"] for r in results)
        return {
            "model": target_model,
            "overall_ok": any_ok,
            "all_ok": all_ok,
            "tested_count": len(results),
            "results": results,
        }

    def get_quota_stats(self) -> dict[str, Any]:
        with self._lock:
            self._check_daily_reset()
            now = time.time()
            settings = get_settings()
            target_model = resolve_active_gemini_model(getattr(settings, "gemini_model", None))

            today_str = get_current_pt_cycle_date()
            db_counts_by_account: dict[str, int] = {}
            db_pool_rpd_used = None
            import os, sys
            if os.getenv("APP_ENV") != "test" and "pytest" not in sys.modules:
                try:
                    from sqlalchemy import text
                    from app.db.session import SessionLocal
                    with SessionLocal() as session:
                        rows = session.execute(
                            text("SELECT account_id, COUNT(*) FROM gemini_api_call_logs WHERE local_date = :dt GROUP BY account_id"),
                            {"dt": today_str}
                        ).fetchall()
                        for acc_id_val, cnt_val in rows:
                            db_counts_by_account[str(acc_id_val)] = int(cnt_val)
                        total_cnt = session.execute(
                            text("SELECT COUNT(*) FROM gemini_api_call_logs WHERE local_date = :dt"),
                            {"dt": today_str}
                        ).scalar()
                        if total_cnt is not None:
                            db_pool_rpd_used = int(total_cnt)
                except Exception as exc:
                    logger.debug("Could not query DB for Gemini stats: %s", exc)

            accounts_data: list[dict[str, Any]] = []
            pool_rpd_used = 0
            pool_rpm_used = 0

            for idx, acc in enumerate(self._accounts):
                a_rpm = sum(1 for t in acc.request_timestamps_min if t >= now - 60)
                a_tpm = sum(tok for _, tok in acc.token_timestamps_min if _ >= now - 60)
                db_acc_used = db_counts_by_account.get(acc.id, 0)
                effective_rpd_used = max(acc.request_count_today, db_acc_used)
                pool_rpd_used += effective_rpd_used
                pool_rpm_used += a_rpm

                acc_rpd_limit = len(PARALLEL_MODELS) * self._max_rpd_per_key
                acc_rpm_limit = len(PARALLEL_MODELS) * self._max_rpm_per_key
                acc_tpm_limit = len(PARALLEL_MODELS) * self._max_tpm_per_key

                acc_is_active = not acc.is_paused and acc.status not in ("denied", "invalid_key")
                acc_label = "Off · Paused" if acc.is_paused else ("Active" if acc.status in ("ready", "untested") else acc.status_label)
                acc_color = "gray" if acc.is_paused else ("green" if acc.status in ("ready", "untested") else acc.status_color)

                accounts_data.append(
                    {
                        "id": acc.id,
                        "index": idx,
                        "label": acc.label,
                        "source": acc.source,
                        "masked_key": acc.masked_key,
                        "status": "paused" if acc.is_paused else acc.status,
                        "status_label": acc_label,
                        "status_color": acc_color,
                        "rpm_used": a_rpm,
                        "rpm_limit": acc_rpm_limit,
                        "rpm_remaining": max(0, acc_rpm_limit - a_rpm),
                        "rpd_used": effective_rpd_used,
                        "rpd_limit": acc_rpd_limit,
                        "rpd_remaining": max(0, acc_rpd_limit - effective_rpd_used),
                        "tpm_used": a_tpm,
                        "tpm_limit": acc_tpm_limit,
                        "tpm_remaining": max(0, acc_tpm_limit - a_tpm),
                        "cooling_until": acc.cooling_until,
                        "last_switch_reason": acc.last_switch_reason,
                        "last_probed_at": acc.last_probed_at,
                        "last_success_at": acc.last_success_at,
                        "last_error": acc.last_error_message,
                        "last_error_code": acc.last_error_code,
                        "successful_calls": acc.successful_calls,
                        "failed_calls": acc.failed_calls,
                        "is_active": acc_is_active,
                        "is_paused": acc.is_paused,
                        "workload_scope": acc.workload_scope,
                    }
                )

            if db_pool_rpd_used is not None and db_pool_rpd_used > pool_rpd_used:
                pool_rpd_used = db_pool_rpd_used

            fleet_endpoints = self.get_fleet_endpoints()
            active_accounts = [a for a in self._accounts if not a.is_paused and a.status not in ("denied", "invalid_key")]
            active_keys_count = len(active_accounts)
            total_keys_count = len(self._accounts)
            models_count = len(PARALLEL_MODELS)
            total_endpoints = total_keys_count * models_count
            active_endpoints_count = active_keys_count * models_count

            # Active limits scale dynamically with active (unpaused) keys
            pool_rpd_limit = active_endpoints_count * self._max_rpd_per_key
            pool_rpm_limit = active_endpoints_count * self._max_rpm_per_key
            pool_tpm_limit = active_endpoints_count * self._max_tpm_per_key
            raw_rpd_capacity = active_endpoints_count * 500
            raw_rpm_capacity = active_endpoints_count * 15
            tokens_budget = 43_000

            if not self._accounts:
                overall_status = "offline"
                overall_label = "Offline (No Keys)"
                overall_color = "gray"
                is_active = False
            elif active_keys_count == 0:
                overall_status = "paused"
                overall_label = "Fleet Offline (All Keys Paused)"
                overall_color = "gray"
                is_active = False
            elif self._pool_cutoff_active:
                overall_status = "cutoff"
                overall_label = "Fleet Quota Exceeded (Safety Cutoff)"
                overall_color = "red"
                is_active = False
            elif active_keys_count == total_keys_count:
                overall_status = "ready"
                overall_label = "Fleet Online · All Keys Active"
                overall_color = "green"
                is_active = True
            else:
                overall_status = "ready"
                overall_label = f"{active_endpoints_count}/{total_endpoints} Endpoints Active ({active_keys_count} Keys Active)"
                overall_color = "green"
                is_active = True

            active_acc = self._accounts[self._active_index] if 0 <= self._active_index < len(self._accounts) else None
            active_rpm_used = sum(1 for t in active_acc.request_timestamps_min if t >= now - 60) if active_acc else 0
            active_rpd_used = active_acc.request_count_today if active_acc else 0
            rpd_rem = 0 if self._pool_cutoff_active else max(0, pool_rpd_limit - pool_rpd_used)

            return {
                "active": is_active,
                "status": overall_status,
                "status_label": overall_label,
                "status_color": overall_color,
                "local_date": today_str,
                "pt_cycle_date": today_str,
                "quota_cycle_window": "Pacific Time (Resets 12:00 AM PT / 4:00 PM MYT)",
                "model": getattr(self, "_primary_model", target_model),
                "models": list(getattr(self, "_parallel_models", PARALLEL_MODELS) or PARALLEL_MODELS),
                "available_models": list(PARALLEL_MODELS),
                "active_parallel_models": list(getattr(self, "_parallel_models", PARALLEL_MODELS) or PARALLEL_MODELS),
                "active_account_index": self._active_index,
                "active_account_label": active_acc.label if active_acc else "None",
                "keys_count": total_keys_count,
                "key_count": total_keys_count,
                "active_keys_count": active_keys_count,
                "fleet_endpoints_count": len(fleet_endpoints),
                "active_endpoints_count": active_endpoints_count,
                "tokens_budget_per_request": tokens_budget,
                "fleet_summary": {
                    "keys_count": total_keys_count,
                    "active_keys_count": active_keys_count,
                    "models_per_key": models_count,
                    "total_parallel_endpoints": total_endpoints,
                    "active_parallel_endpoints": active_endpoints_count,
                    "fleet_rpd_limit": pool_rpd_limit,
                    "fleet_rpm_limit": pool_rpm_limit,
                    "fleet_tpm_limit": pool_tpm_limit,
                    "raw_rpd_capacity": raw_rpd_capacity,
                    "raw_rpm_capacity": raw_rpm_capacity,
                    "tokens_per_request_budget": tokens_budget,
                },
                "endpoints": fleet_endpoints,
                "parallel_slots": fleet_endpoints,
                "rpm_limit": pool_rpm_limit,
                "rpm_used": pool_rpm_used,
                "rpm_remaining": max(0, pool_rpm_limit - pool_rpm_used),
                "rpd_limit": pool_rpd_limit,
                "rpd_used": pool_rpd_used,
                "rpd_remaining": rpd_rem,
                "percent_rpd_remaining": 0.0 if self._pool_cutoff_active else round((max(0, pool_rpd_limit - pool_rpd_used) / max(pool_rpd_limit, 1)) * 100, 1),
                "tpm_limit": pool_tpm_limit,
                "prompt_guard_limit": self._max_prompt_tokens,
                "pool_rpd_limit": pool_rpd_limit,
                "pool_rpd_used": pool_rpd_used,
                "pool_rpd_remaining": rpd_rem,
                "pool_rpm_limit": pool_rpm_limit,
                "pool_rpm_used": pool_rpm_used,
                "pool_cutoff_active": self._pool_cutoff_active,
                "rpm_per_key": self._max_rpm_per_key,
                "rpd_per_key": self._max_rpd_per_key,
                "tpm_per_key": self._max_tpm_per_key,
                "total_rpd": pool_rpd_limit,
                "tokens_total": self._total_tokens,
                "tokens_prompt": self._total_prompt_tokens,
                "tokens_candidate": self._total_candidate_tokens,
                "successful_calls": self._successful_calls,
                "failed_calls": self._failed_calls,
                "last_error": active_acc.last_error_message if active_acc else None,
                "last_error_code": active_acc.last_error_code if active_acc else None,
                "last_error_at": active_acc.last_error_at if active_acc else None,
                "last_success_at": active_acc.last_success_at if active_acc else None,
                "last_probed_at": active_acc.last_probed_at if active_acc else None,
                "accounts": accounts_data,
                "message": f"Active: {active_acc.label if active_acc else 'None'} ({max(0, self._max_rpd_per_key - active_rpd_used)} / {self._max_rpd_per_key} RPD safe capacity)",
                "troubleshooting": {},
            }

    def get_health(self) -> dict[str, Any]:
        """Return comprehensive health and quota metrics for the Gemini key pool."""
        return self.get_quota_stats()

    def get_status(self) -> str:
        with self._lock:
            if not self._accounts:
                return "offline"
            return self._accounts[self._active_index].status

    def get_last_error_message(self) -> str | None:
        with self._lock:
            if not self._accounts:
                return None
            return self._accounts[self._active_index].last_error_message

    def get_last_error_code(self) -> int | None:
        with self._lock:
            if not self._accounts:
                return None
            return self._accounts[self._active_index].last_error_code

    def is_active(self) -> bool:
        with self._lock:
            return bool(self._accounts and self._accounts[self._active_index].status == "ready")


# Backwards compatibility alias
GeminiKeyPool = GeminiAccountManager

_account_manager: GeminiAccountManager | None = None


def get_key_pool() -> GeminiAccountManager:
    """Retrieve singleton GeminiAccountManager, syncing DB-managed keys from Postgres."""
    global _account_manager
    if _account_manager is None:
        _account_manager = GeminiAccountManager()
        _account_manager.sync_accounts()
    return _account_manager


def _resolve_call_purpose(
    purpose_raw: str | None,
    endpoint_slot: str | None,
    error_message: str | None,
) -> str:
    """Map raw purpose / slot strings to clean operational labels."""
    slot_lower = (endpoint_slot or "").lower()
    log_purpose = (purpose_raw or "").lower()
    if log_purpose == "copilot_web":
        return "Copilot Web Research"
    if log_purpose == "copilot_compact":
        return "Copilot Context Compaction"
    if log_purpose.startswith("copilot"):
        return "Copilot Assistant"
    if log_purpose == "non_motor_compare":
        return "Non-Motor AI Comparison"
    if log_purpose == "non_motor_chat":
        return "Non-Motor AI Chat"
    if log_purpose.startswith("non_motor"):
        return "Non-Motor Extraction"
    if "probe" in slot_lower:
        return "Model Health Probe"
    if "grounding" in slot_lower:
        return "Vehicle Grounding Search"
    if "spillover" in slot_lower:
        return "Quotation Extraction (Fallback)"
    if error_message and "copilot" in error_message.lower():
        return "Copilot Assistant"
    return "Quotation Extraction"


def _build_pt_cycle_info(now_utc: datetime | None = None) -> dict[str, Any]:
    """Compute active Google PT quota cycle metadata and next reset countdown."""
    from datetime import timedelta

    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)
    now_pt = ref_utc.astimezone(PT_TZ)
    current_pt_date = now_pt.strftime("%Y-%m-%d")
    next_midnight_pt = (now_pt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds_until_reset = max(0, int((next_midnight_pt - now_pt).total_seconds()))
    hours = seconds_until_reset // 3600
    minutes = (seconds_until_reset % 3600) // 60
    next_reset_myt = next_midnight_pt.astimezone(LOCAL_TZ)
    reset_time_str = next_reset_myt.strftime("%I:%M %p")
    return {
        "pt_date": current_pt_date,
        "local_now_myt": ref_utc.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %I:%M:%S %p"),
        "next_reset_pt": next_midnight_pt.isoformat(),
        "next_reset_myt": next_reset_myt.isoformat(),
        "seconds_until_reset": seconds_until_reset,
        "cycle_reset_display": f"Resets at {reset_time_str} MYT (in {hours}h {minutes}m)",
    }


def _compute_recent_60m_summary(db: Any, now_utc: datetime) -> dict[str, Any]:
    """Return 60-minute call, error breakdown, success rate, token, and latency summary."""
    from datetime import timedelta
    from sqlalchemy import select
    from app.models.tables import GeminiApiCallLog

    cutoff_60m = now_utc - timedelta(minutes=60)
    rows = db.execute(
        select(
            GeminiApiCallLog.is_success,
            GeminiApiCallLog.status_code,
            GeminiApiCallLog.total_tokens,
            GeminiApiCallLog.latency_ms,
        ).where(GeminiApiCallLog.created_at >= cutoff_60m)
    ).all()

    calls = len(rows)
    success_calls = 0
    errors = 0
    error_503 = 0
    error_504 = 0
    error_429 = 0
    other_errors = 0
    tokens = 0
    latency_sum = 0

    for is_ok, code, tok, lat in rows:
        tokens += int(tok or 0)
        latency_sum += int(lat or 0)
        if is_ok:
            success_calls += 1
        else:
            errors += 1
            if int(code or 0) == 503:
                error_503 += 1
            elif int(code or 0) == 504:
                error_504 += 1
            elif int(code or 0) == 429:
                error_429 += 1
            else:
                other_errors += 1

    success_rate_pct = round((success_calls / calls) * 100.0, 1) if calls > 0 else 100.0
    avg_latency_ms = int(round(latency_sum / calls)) if calls > 0 else 0
    return {
        "calls": calls,
        "success_calls": success_calls,
        "errors": errors,
        "error_503": error_503,
        "error_504": error_504,
        "error_429": error_429,
        "other_errors": other_errors,
        "success_rate_pct": success_rate_pct,
        "tokens": tokens,
        "avg_latency_ms": avg_latency_ms,
    }


def _account_label_map() -> dict[str, str]:
    """Map account_id -> human-friendly label from the active key pool."""
    try:
        pool = get_key_pool()
        return {a.id: a.label for a in pool.get_accounts()}
    except Exception:
        return {}


def get_historical_analytics(db: Any, time_range: str = "today") -> dict[str, Any]:
    """Aggregate historical Gemini call metrics matching Google AI Studio rate limit dashboard."""
    from datetime import datetime, timedelta, timezone
    from collections import defaultdict
    from sqlalchemy import select, func, case
    from app.models.tables import GeminiApiCallLog
    from app.extraction.pacer_sentinel import SAFE_RPM_CEILING, SAFE_TPM_CEILING, SAFE_RPD_CEILING

    period_days_map = {
        "today": 1,
        "last-1-day": 1,
        "last-7-days": 7,
        "last-28-days": 28,
        "last-90-days": 90,
    }
    period_days = period_days_map.get(time_range, 1)
    effective_range = time_range if time_range in period_days_map else "today"
    limits_meta = {
        "rpm": SAFE_RPM_CEILING,
        "tpm": SAFE_TPM_CEILING,
        "rpd_daily": SAFE_RPD_CEILING,
        "rpd_period": period_days * SAFE_RPD_CEILING,
    }

    now = datetime.now(timezone.utc)
    if effective_range == "today":
        today_str = get_current_pt_cycle_date()
        base_filter = GeminiApiCallLog.local_date == today_str
    else:
        cutoff = now - timedelta(days=period_days)
        base_filter = GeminiApiCallLog.created_at >= cutoff

    # 1. Overall totals via single aggregation query
    summary_stmt = select(
        func.count(GeminiApiCallLog.id),
        func.coalesce(func.sum(GeminiApiCallLog.total_tokens), 0),
        func.coalesce(func.sum(case((GeminiApiCallLog.is_success == True, 1), else_=0)), 0),
    ).where(base_filter)
    summary_res = db.execute(summary_stmt).first()
    total_calls = int(summary_res[0]) if summary_res and summary_res[0] is not None else 0
    total_tokens = int(summary_res[1]) if summary_res and summary_res[1] is not None else 0
    total_success = int(summary_res[2]) if summary_res and summary_res[2] is not None else 0
    total_errors = max(0, total_calls - total_success)
    total_error_rate_pct = round((total_errors / total_calls) * 100.0, 1) if total_calls > 0 else 0.0

    if total_calls == 0:
        return {
            "time_range": effective_range,
            "period_days": period_days,
            "limits": limits_meta,
            "summary": {
                "total_calls": 0,
                "success_calls": 0,
                "error_calls": 0,
                "error_rate_pct": 0.0,
                "total_tokens": 0,
                "models_active": 0,
            },
            "table": [],
        }

    # 2. Group totals per (account_id, model)
    group_stmt = (
        select(
            GeminiApiCallLog.account_id,
            GeminiApiCallLog.model,
            func.count(GeminiApiCallLog.id).label("call_count"),
            func.coalesce(func.sum(GeminiApiCallLog.total_tokens), 0).label("group_tokens"),
            func.max(GeminiApiCallLog.api_key_masked).label("masked_key"),
            func.coalesce(func.sum(case((GeminiApiCallLog.is_success == True, 1), else_=0)), 0).label("success_calls"),
        )
        .where(base_filter)
        .group_by(GeminiApiCallLog.account_id, GeminiApiCallLog.model)
    )
    group_rows = db.execute(group_stmt).all()

    # 3. True Peak Single-Day RPD per (account_id, model) across PT cycle dates
    daily_stmt = (
        select(
            GeminiApiCallLog.account_id,
            GeminiApiCallLog.model,
            GeminiApiCallLog.local_date,
            func.count(GeminiApiCallLog.id).label("day_calls"),
        )
        .where(base_filter)
        .group_by(GeminiApiCallLog.account_id, GeminiApiCallLog.model, GeminiApiCallLog.local_date)
    )
    peak_daily_map: dict[tuple[str, str], int] = defaultdict(int)
    for row in db.execute(daily_stmt).all():
        k = (str(row[0]), str(row[1]))
        day_calls = int(row[3] or 0)
        if day_calls > peak_daily_map[k]:
            peak_daily_map[k] = day_calls

    # 4. Peak RPM/TPM via database minute-bucket grouping (SQLite + Postgres compatible)
    is_sqlite = False
    try:
        bind = getattr(db, "bind", None)
        if bind is None and hasattr(db, "get_bind"):
            bind = db.get_bind()
        if bind and getattr(bind.dialect, "name", "") == "sqlite":
            is_sqlite = True
    except Exception:
        pass

    if is_sqlite:
        minute_bucket = func.strftime("%Y-%m-%d %H:%M", GeminiApiCallLog.created_at)
    else:
        minute_bucket = func.to_char(GeminiApiCallLog.created_at, "YYYY-MM-DD HH24:MI")

    minute_stmt = (
        select(
            GeminiApiCallLog.account_id,
            GeminiApiCallLog.model,
            func.count(GeminiApiCallLog.id).label("minute_calls"),
            func.coalesce(func.sum(GeminiApiCallLog.total_tokens), 0).label("minute_tokens"),
        )
        .where(base_filter)
        .group_by(GeminiApiCallLog.account_id, GeminiApiCallLog.model, minute_bucket)
    )
    minute_rows = db.execute(minute_stmt).all()

    peak_metrics: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"rpm": 0, "tpm": 0})
    for row in minute_rows:
        key = (str(row[0]), str(row[1]))
        calls = int(row[2] or 0)
        tokens = int(row[3] or 0)
        if calls > peak_metrics[key]["rpm"]:
            peak_metrics[key]["rpm"] = calls
        if tokens > peak_metrics[key]["tpm"]:
            peak_metrics[key]["tpm"] = tokens

    label_map = _account_label_map()
    period_rpd_limit = period_days * SAFE_RPD_CEILING
    table_rows: list[dict[str, Any]] = []
    for row in group_rows:
        acc_id = str(row[0])
        model_name = str(row[1])
        call_count = int(row[2] or 0)
        group_tokens = int(row[3] or 0)
        masked_key = str(row[4] or "")
        success_calls = int(row[5] or 0)
        error_calls = max(0, call_count - success_calls)
        error_rate_pct = round((error_calls / call_count) * 100.0, 1) if call_count > 0 else 0.0

        key = (acc_id, model_name)
        peak_rpm = peak_metrics[key]["rpm"]
        peak_tpm = peak_metrics[key]["tpm"]
        peak_daily_rpd = peak_daily_map.get(key, 0)

        if peak_daily_rpd >= SAFE_RPD_CEILING:
            row_status = "At Daily Cap"
        elif peak_daily_rpd >= int(SAFE_RPD_CEILING * 0.8):
            row_status = "High Usage"
        elif call_count >= 5 and error_rate_pct >= 20.0:
            row_status = "Degraded"
        else:
            row_status = "Healthy"

        table_rows.append({
            "account_id": acc_id,
            "account_label": label_map.get(acc_id, acc_id),
            "masked_key": masked_key,
            "model": model_name,
            "category": "Text-out models",
            "call_count": call_count,
            "success_calls": success_calls,
            "error_calls": error_calls,
            "error_rate_pct": error_rate_pct,
            "total_tokens": group_tokens,
            "peak_rpm": peak_rpm,
            "rpm_limit": SAFE_RPM_CEILING,
            "peak_tpm": peak_tpm,
            "tpm_limit": SAFE_TPM_CEILING,
            "rpd_limit": SAFE_RPD_CEILING,
            "period_days": period_days,
            "period_rpd_limit": period_rpd_limit,
            "peak_daily_rpd": peak_daily_rpd,
            "daily_rpd_limit": SAFE_RPD_CEILING,
            "status": row_status,
        })

    table_rows.sort(key=lambda r: (r["call_count"], r["total_tokens"]), reverse=True)

    return {
        "time_range": effective_range,
        "period_days": period_days,
        "limits": limits_meta,
        "summary": {
            "total_calls": total_calls,
            "success_calls": total_success,
            "error_calls": total_errors,
            "error_rate_pct": total_error_rate_pct,
            "total_tokens": total_tokens,
            "models_active": len(table_rows),
        },
        "table": table_rows,
    }


def probe_google_live_model_catalog(key: str) -> tuple[bool, list[str], str | None]:
    """Lightweight GET /v1beta/models probe to verify model presence without token cost."""
    import urllib.request
    import json

    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "risklocker-quota-radar/2.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            model_names = [m.get("name", "").replace("models/", "") for m in data.get("models", [])]
            return True, model_names, None
    except Exception as exc:
        return False, [], str(exc)


def get_ai_quota_radar_snapshot(*, probe_live: bool = False, db: Any = None) -> dict[str, Any]:
    """Generate comprehensive snapshot of live Gemini key pool, parallel models, and quotas."""
    import json
    from datetime import datetime, timezone
    from pathlib import Path
    from app.extraction.pacer_sentinel import SAFE_RPD_CEILING

    pool = get_key_pool()
    if db is not None:
        pool.sync_accounts(db=db)
    else:
        from app.db.session import SessionLocal
        with SessionLocal() as session:
            pool.sync_accounts(db=session)

    if probe_live:
        pool.probe(force=True)

    stats = pool.get_quota_stats()
    accounts = stats.get("accounts", [])
    endpoints = stats.get("endpoints", [])
    today_str = get_current_pt_cycle_date()

    recent_60m: dict[str, Any] = {
        "calls": 0,
        "success_calls": 0,
        "errors": 0,
        "error_503": 0,
        "error_504": 0,
        "error_429": 0,
        "other_errors": 0,
        "success_rate_pct": 100.0,
        "tokens": 0,
        "avg_latency_ms": 0,
    }
    try:
        if db is not None:
            recent_60m = _compute_recent_60m_summary(db, datetime.now(timezone.utc))
        else:
            from app.db.session import SessionLocal
            with SessionLocal() as session:
                recent_60m = _compute_recent_60m_summary(session, datetime.now(timezone.utc))
    except Exception:
        pass

    report: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "local_date": today_str,
        "overall_status": stats.get("status_label", "Unknown"),
        "active_model": stats.get("model", "gemini-3.1-flash-lite"),
        "parallel_models": list(stats.get("parallel_models", PARALLEL_MODELS)),
        "key_count": len(accounts),
        "total_endpoints": len(endpoints),
        "total_rpd_used": stats.get("rpd_used", 0),
        "total_rpd_limit": stats.get("rpd_limit", len(accounts) * len(PARALLEL_MODELS) * SAFE_RPD_CEILING),
        "accounts": accounts,
        "endpoints": endpoints,
        "google_catalog_verified": False,
        "recent_60m": recent_60m,
        "alerts": [],
    }

    if recent_60m["errors"] >= 3 and recent_60m["success_rate_pct"] < 80.0:
        report["alerts"].append(
            f"[UPSTREAM DEGRADED] {recent_60m['errors']} of {recent_60m['calls']} calls failed in the last 60m "
            f"({recent_60m['error_503']}x HTTP 503, {recent_60m['error_504']}x HTTP 504 timeout, {recent_60m['error_429']}x HTTP 429)."
        )

    # Verify live Google catalog
    primary_keys = pool.get_all_keys()
    if primary_keys:
        ok, available_models, err = probe_google_live_model_catalog(primary_keys[0])
        if ok:
            report["google_catalog_verified"] = True
            for expected_model in PARALLEL_MODELS:
                is_present = any(expected_model in m for m in available_models)
                if not is_present:
                    report["alerts"].append(
                        f"[CRITICAL MODEL SHIFT] Google AI Studio does NOT list '{expected_model}' in live catalog! Possible upstream retirement!"
                    )
        else:
            report["alerts"].append(
                f"[LIVE PROBE WARNING] Failed to reach Google live models endpoint: {err}"
            )
    else:
        report["alerts"].append(
            "[CRITICAL] Zero Gemini API keys configured! System fail-closed blocks unverified uploads."
        )

    # Check for quota warnings
    for acc in accounts:
        used = acc.get("rpd_used", 0)
        limit = acc.get("rpd_limit", SAFE_RPD_CEILING * len(PARALLEL_MODELS))
        pct = (used / limit * 100) if limit > 0 else 0
        if pct >= 90:
            report["alerts"].append(
                f"[CRITICAL] Account {acc.get('label')} has reached {used}/{limit} RPD ({pct:.1f}%). Near suspension threshold!"
            )
        elif pct >= 75:
            report["alerts"].append(
                f"[WARNING] Account {acc.get('label')} usage at {used}/{limit} RPD ({pct:.1f}%)."
            )

        if acc.get("status") in {"denied", "rate_limited", "cooling"}:
            report["alerts"].append(
                f"[ALERT] Account {acc.get('label')} status is '{acc.get('status_label')}' (Error: {acc.get('last_error')})"
            )

    try:
        root_dir = Path(__file__).resolve().parent.parent.parent.parent
        memory_dir = root_dir / ".agents" / "memory"
        memory_dir.mkdir(parents=True, exist_ok=True)
        report_file = memory_dir / "ai-radar-latest.json"
        report_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    except Exception:
        pass

    return report


def get_fleet_timeseries_data(db: Any, granularity: str = "1m") -> dict[str, Any]:
    """Build multi-granularity (10s/1m/1h/1d7/1d28/1w90) telemetry buckets, ceilings, and clickable peaks."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import select, func, case
    from app.models.tables import GeminiApiCallLog
    from app.extraction.pacer_sentinel import SAFE_RPM_CEILING, SAFE_TPM_CEILING, SAFE_RPD_CEILING

    allowed_granularities = ("10s", "1m", "1h", "1d7", "1d28", "1w90")
    eff_granularity = granularity if granularity in allowed_granularities else "1m"

    now_utc = datetime.now(timezone.utc)
    current_cycle = _build_pt_cycle_info(now_utc)
    summary_60m = _compute_recent_60m_summary(db, now_utc)

    active_keys = 0
    try:
        active_keys = len([a for a in get_key_pool().get_accounts() if not a.is_paused])
    except Exception:
        active_keys = 0
    fleet_daily_rpd = max(SAFE_RPD_CEILING, active_keys * len(PARALLEL_MODELS) * SAFE_RPD_CEILING)

    ceilings_map: dict[str, dict[str, int]] = {
        "10s": {"tokens": 60_000, "requests": 5, "errors": 3, "latency": 35_000},
        "1m": {"tokens": SAFE_TPM_CEILING, "requests": SAFE_RPM_CEILING, "errors": 5, "latency": 35_000},
        "1h": {"tokens": SAFE_TPM_CEILING * 8, "requests": SAFE_RPM_CEILING * 10, "errors": 20, "latency": 35_000},
        "1d7": {"tokens": 10_000_000, "requests": fleet_daily_rpd, "errors": 50, "latency": 35_000},
        "1d28": {"tokens": 10_000_000, "requests": fleet_daily_rpd, "errors": 60, "latency": 35_000},
        "1w90": {"tokens": 40_000_000, "requests": fleet_daily_rpd * 7, "errors": 250, "latency": 35_000},
    }
    ceilings = ceilings_map[eff_granularity]

    points: list[dict[str, Any]] = []

    if eff_granularity in ("10s", "1m", "1h"):
        if eff_granularity == "10s":
            step_sec = 10
            bucket_count = 60
            end_anchor = now_utc.replace(second=(now_utc.second // 10) * 10, microsecond=0) + timedelta(seconds=10)
            fmt = "%H:%M:%S"
        elif eff_granularity == "1m":
            step_sec = 60
            bucket_count = 60
            end_anchor = now_utc.replace(second=0, microsecond=0) + timedelta(minutes=1)
            fmt = "%H:%M"
        else:
            step_sec = 3600
            bucket_count = 24
            end_anchor = now_utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            fmt = "%H:%M"

        start_utc = end_anchor - timedelta(seconds=step_sec * bucket_count)
        for i in range(bucket_count):
            b_start = start_utc + timedelta(seconds=i * step_sec)
            b_end = b_start + timedelta(seconds=step_sec)
            points.append({
                "label": b_start.astimezone(LOCAL_TZ).strftime(fmt),
                "start_iso": b_start.isoformat(),
                "end_iso": b_end.isoformat(),
                "requests": 0,
                "errors": 0,
                "error_503": 0,
                "error_504": 0,
                "error_429": 0,
                "tokens": 0,
                "prompt_tokens": 0,
                "candidate_tokens": 0,
                "avg_latency_ms": 0,
                "_lat_sum": 0,
            })

        rows = db.execute(
            select(
                GeminiApiCallLog.created_at,
                GeminiApiCallLog.is_success,
                GeminiApiCallLog.status_code,
                GeminiApiCallLog.total_tokens,
                GeminiApiCallLog.prompt_tokens,
                GeminiApiCallLog.candidate_tokens,
                GeminiApiCallLog.latency_ms,
            ).where(GeminiApiCallLog.created_at >= start_utc)
        ).all()

        for created_at, is_ok, code, tot_tok, p_tok, c_tok, lat in rows:
            if created_at is None:
                continue
            dt = created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at.astimezone(timezone.utc)
            idx = int((dt - start_utc).total_seconds() // step_sec)
            if 0 <= idx < bucket_count:
                b = points[idx]
                b["requests"] += 1
                if not is_ok:
                    b["errors"] += 1
                    if int(code or 0) == 503:
                        b["error_503"] += 1
                    elif int(code or 0) == 504:
                        b["error_504"] += 1
                    elif int(code or 0) == 429:
                        b["error_429"] += 1
                b["tokens"] += int(tot_tok or 0)
                b["prompt_tokens"] += int(p_tok or 0)
                b["candidate_tokens"] += int(c_tok or 0)
                b["_lat_sum"] += int(lat or 0)

        for b in points:
            b["avg_latency_ms"] = int(round(b["_lat_sum"] / b["requests"])) if b["requests"] > 0 else 0
            b.pop("_lat_sum", None)
    else:
        now_pt = now_utc.astimezone(PT_TZ)
        today_pt_date = now_pt.date()
        total_days = 7 if eff_granularity == "1d7" else (28 if eff_granularity == "1d28" else 91)
        start_pt_date = today_pt_date - timedelta(days=total_days - 1)
        start_pt_str = start_pt_date.strftime("%Y-%m-%d")

        day_rows = db.execute(
            select(
                GeminiApiCallLog.local_date,
                func.count(GeminiApiCallLog.id),
                func.coalesce(func.sum(case((GeminiApiCallLog.is_success == False, 1), else_=0)), 0),
                func.coalesce(func.sum(case((GeminiApiCallLog.status_code == 503, 1), else_=0)), 0),
                func.coalesce(func.sum(case((GeminiApiCallLog.status_code == 504, 1), else_=0)), 0),
                func.coalesce(func.sum(case((GeminiApiCallLog.status_code == 429, 1), else_=0)), 0),
                func.coalesce(func.sum(GeminiApiCallLog.total_tokens), 0),
                func.coalesce(func.sum(GeminiApiCallLog.prompt_tokens), 0),
                func.coalesce(func.sum(GeminiApiCallLog.candidate_tokens), 0),
                func.coalesce(func.sum(GeminiApiCallLog.latency_ms), 0),
            )
            .where(GeminiApiCallLog.local_date >= start_pt_str)
            .group_by(GeminiApiCallLog.local_date)
        ).all()

        day_map: dict[str, tuple[int, ...]] = {}
        for r in day_rows:
            day_map[str(r[0])] = tuple(int(x or 0) for x in r[1:])

        def _pt_day_utc_bounds(d_obj: Any) -> tuple[datetime, datetime]:
            d_start_pt = datetime(d_obj.year, d_obj.month, d_obj.day, 0, 0, 0, tzinfo=PT_TZ)
            d_end_pt = d_start_pt + timedelta(days=1)
            return d_start_pt.astimezone(timezone.utc), d_end_pt.astimezone(timezone.utc)

        if eff_granularity in ("1d7", "1d28"):
            for i in range(total_days):
                d_obj = start_pt_date + timedelta(days=i)
                d_str = d_obj.strftime("%Y-%m-%d")
                b_start_utc, b_end_utc = _pt_day_utc_bounds(d_obj)
                vals = day_map.get(d_str, (0, 0, 0, 0, 0, 0, 0, 0, 0))
                req = vals[0]
                points.append({
                    "label": d_obj.strftime("%b %d"),
                    "start_iso": b_start_utc.isoformat(),
                    "end_iso": b_end_utc.isoformat(),
                    "requests": req,
                    "errors": vals[1],
                    "error_503": vals[2],
                    "error_504": vals[3],
                    "error_429": vals[4],
                    "tokens": vals[5],
                    "prompt_tokens": vals[6],
                    "candidate_tokens": vals[7],
                    "avg_latency_ms": int(round(vals[8] / req)) if req > 0 else 0,
                })
        else:
            # 13 weekly buckets (7 PT days each)
            for w in range(13):
                w_start = start_pt_date + timedelta(days=w * 7)
                w_end = w_start + timedelta(days=6)
                b_start_utc, _ = _pt_day_utc_bounds(w_start)
                _, b_end_utc = _pt_day_utc_bounds(w_end)
                acc = [0] * 9
                for offset in range(7):
                    d_str = (w_start + timedelta(days=offset)).strftime("%Y-%m-%d")
                    vals = day_map.get(d_str)
                    if vals:
                        for j in range(9):
                            acc[j] += vals[j]
                req = acc[0]
                points.append({
                    "label": f"{w_start.strftime('%b %d')}",
                    "start_iso": b_start_utc.isoformat(),
                    "end_iso": b_end_utc.isoformat(),
                    "requests": req,
                    "errors": acc[1],
                    "error_503": acc[2],
                    "error_504": acc[3],
                    "error_429": acc[4],
                    "tokens": acc[5],
                    "prompt_tokens": acc[6],
                    "candidate_tokens": acc[7],
                    "avg_latency_ms": int(round(acc[8] / req)) if req > 0 else 0,
                })

    # Detect up to 3 notable clickable peaks
    peaks: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    err_buckets = [b for b in points if b["errors"] > 0]
    if err_buckets:
        top_err = max(err_buckets, key=lambda b: (b["errors"], b["requests"]))
        seen_labels.add(top_err["label"])
        peaks.append({
            "label": top_err["label"],
            "metric": "errors",
            "value": top_err["errors"],
            "errors": top_err["errors"],
            "tokens": top_err["tokens"],
            "start_iso": top_err["start_iso"],
            "end_iso": top_err["end_iso"],
            "filter_status": "errors",
            "badge_text": f"{top_err['label']} · {top_err['errors']} err",
        })

    tok_buckets = [b for b in points if b["tokens"] > 0]
    if tok_buckets:
        top_tok = max(tok_buckets, key=lambda b: b["tokens"])
        tok_str = f"{top_tok['tokens'] / 1_000_000:.1f}M" if top_tok["tokens"] >= 1_000_000 else f"{top_tok['tokens'] / 1_000:.1f}k"
        if top_tok["label"] not in seen_labels or len(peaks) == 0:
            seen_labels.add(top_tok["label"])
            peaks.append({
                "label": top_tok["label"],
                "metric": "tokens",
                "value": top_tok["tokens"],
                "errors": top_tok["errors"],
                "tokens": top_tok["tokens"],
                "start_iso": top_tok["start_iso"],
                "end_iso": top_tok["end_iso"],
                "filter_status": "all",
                "badge_text": f"{top_tok['label']} · {tok_str} tok",
            })

    lat_buckets = [b for b in points if b["avg_latency_ms"] >= 15_000 and b["label"] not in seen_labels]
    if lat_buckets and len(peaks) < 3:
        top_lat = max(lat_buckets, key=lambda b: b["avg_latency_ms"])
        peaks.append({
            "label": top_lat["label"],
            "metric": "latency",
            "value": top_lat["avg_latency_ms"],
            "errors": top_lat["errors"],
            "tokens": top_lat["tokens"],
            "start_iso": top_lat["start_iso"],
            "end_iso": top_lat["end_iso"],
            "filter_status": "errors" if top_lat["errors"] > 0 else "all",
            "badge_text": f"{top_lat['label']} · {top_lat['avg_latency_ms'] / 1000:.1f}s avg",
        })

    return {
        "granularity": eff_granularity,
        "current_cycle": current_cycle,
        "summary_60m": summary_60m,
        "ceilings": ceilings,
        "points": points,
        "peaks": peaks,
    }


def get_paginated_call_logs(
    db: Any,
    *,
    page: int = 1,
    page_size: int = 50,
    status: str = "all",
    model: str | None = None,
    account_id: str | None = None,
    purpose: str | None = None,
    q: str | None = None,
    from_iso: str | None = None,
    to_iso: str | None = None,
) -> dict[str, Any]:
    """Server-side paginated query across all persisted gemini_api_call_logs rows."""
    import math
    from datetime import datetime, timezone
    from sqlalchemy import select, func, desc, or_, case, cast, String
    from app.models.tables import GeminiApiCallLog, Job

    eff_page = max(1, int(page or 1))
    eff_size = int(page_size or 50)
    if eff_size not in (25, 50, 100, 200):
        eff_size = 50

    base_conditions: list[Any] = []
    if model and model != "all":
        base_conditions.append(GeminiApiCallLog.model == model)
    if account_id and account_id != "all":
        base_conditions.append(GeminiApiCallLog.account_id == account_id)
    if purpose and purpose != "all":
        base_conditions.append(GeminiApiCallLog.purpose == purpose)

    def _parse_iso_utc(raw_iso: str) -> datetime | None:
        import re
        s = re.sub(r" (\d{2}:\d{2})$", r"+\1", raw_iso.strip().replace("Z", "+00:00"))
        try:
            dt_val = datetime.fromisoformat(s)
        except ValueError:
            return None
        if dt_val.tzinfo is None:
            dt_val = dt_val.replace(tzinfo=timezone.utc)
        return dt_val.astimezone(timezone.utc)

    if from_iso:
        dt_from = _parse_iso_utc(from_iso)
        if dt_from is not None:
            base_conditions.append(GeminiApiCallLog.created_at >= dt_from)

    if to_iso:
        dt_to = _parse_iso_utc(to_iso)
        if dt_to is not None:
            base_conditions.append(GeminiApiCallLog.created_at < dt_to)

    if q and q.strip():
        pat = f"%{q.strip()}%"
        base_conditions.append(
            or_(
                GeminiApiCallLog.account_id.ilike(pat),
                GeminiApiCallLog.api_key_masked.ilike(pat),
                GeminiApiCallLog.model.ilike(pat),
                GeminiApiCallLog.endpoint_slot.ilike(pat),
                GeminiApiCallLog.purpose.ilike(pat),
                GeminiApiCallLog.error_message.ilike(pat),
                GeminiApiCallLog.filename.ilike(pat),
                cast(GeminiApiCallLog.status_code, String).ilike(pat),
            )
        )

    counts_stmt = select(
        func.count(GeminiApiCallLog.id),
        func.coalesce(func.sum(case((GeminiApiCallLog.is_success == False, 1), else_=0)), 0),
        func.coalesce(func.sum(case((GeminiApiCallLog.status_code == 503, 1), else_=0)), 0),
        func.coalesce(func.sum(case((GeminiApiCallLog.status_code == 504, 1), else_=0)), 0),
        func.coalesce(func.sum(case((GeminiApiCallLog.status_code == 429, 1), else_=0)), 0),
        func.coalesce(func.sum(case((GeminiApiCallLog.is_success == True, 1), else_=0)), 0),
    )
    if base_conditions:
        counts_stmt = counts_stmt.where(*base_conditions)
    c_row = db.execute(counts_stmt).first()
    status_counts = {
        "all": int(c_row[0] or 0) if c_row else 0,
        "errors": int(c_row[1] or 0) if c_row else 0,
        "code_503": int(c_row[2] or 0) if c_row else 0,
        "code_504": int(c_row[3] or 0) if c_row else 0,
        "code_429": int(c_row[4] or 0) if c_row else 0,
        "code_200": int(c_row[5] or 0) if c_row else 0,
    }

    filtered_conditions = list(base_conditions)
    eff_status = (status or "all").lower()
    if eff_status == "errors":
        filtered_conditions.append(GeminiApiCallLog.is_success == False)
    elif eff_status in ("success", "200"):
        filtered_conditions.append(GeminiApiCallLog.is_success == True)
    elif eff_status in ("503", "504", "429"):
        filtered_conditions.append(GeminiApiCallLog.status_code == int(eff_status))

    total_stmt = select(func.count(GeminiApiCallLog.id))
    if filtered_conditions:
        total_stmt = total_stmt.where(*filtered_conditions)
    total = int(db.scalar(total_stmt) or 0)
    total_pages = max(1, math.ceil(total / eff_size)) if total > 0 else 1
    if eff_page > total_pages:
        eff_page = total_pages

    rows_stmt = (
        select(GeminiApiCallLog)
        .order_by(desc(GeminiApiCallLog.created_at))
        .offset((eff_page - 1) * eff_size)
        .limit(eff_size)
    )
    if filtered_conditions:
        rows_stmt = rows_stmt.where(*filtered_conditions)
    raw_logs = db.execute(rows_stmt).scalars().all()

    missing_job_ids = list({
        str(log.job_id)
        for log in raw_logs
        if getattr(log, "job_id", None) and not getattr(log, "session_id", None)
    })
    job_session_map: dict[str, str] = {}
    if missing_job_ids:
        job_rows = db.execute(
            select(Job.id, Job.session_id).where(Job.id.in_(missing_job_ids))
        ).all()
        for jid, sid in job_rows:
            if sid:
                job_session_map[str(jid)] = str(sid)

    label_map = _account_label_map()
    items: list[dict[str, Any]] = []
    for log in raw_logs:
        raw_purpose = getattr(log, "purpose", None) or "extraction"
        pretty_purpose = _resolve_call_purpose(raw_purpose, log.endpoint_slot, log.error_message)
        created_myt = (
            log.created_at.astimezone(LOCAL_TZ)
            if log.created_at and log.created_at.tzinfo
            else (log.created_at.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ) if log.created_at else datetime.now(LOCAL_TZ))
        )
        job_id_val = getattr(log, "job_id", None)
        session_id_val = getattr(log, "session_id", None) or (job_session_map.get(str(job_id_val)) if job_id_val else None)
        items.append({
            "id": str(log.id),
            "timestamp": created_myt.strftime("%Y-%m-%d %H:%M:%S"),
            "iso_timestamp": log.created_at.isoformat() if log.created_at else None,
            "account_id": log.account_id,
            "account_label": label_map.get(log.account_id, log.account_id),
            "api_key_masked": log.api_key_masked or "AIza••••••••",
            "model": log.model,
            "endpoint_slot": log.endpoint_slot,
            "purpose": pretty_purpose,
            "purpose_raw": raw_purpose,
            "status_code": log.status_code,
            "is_success": log.is_success,
            "prompt_tokens": log.prompt_tokens,
            "candidate_tokens": log.candidate_tokens,
            "total_tokens": log.total_tokens,
            "latency_ms": log.latency_ms,
            "error_message": log.error_message,
            "local_date": log.local_date,
            "job_id": str(job_id_val) if job_id_val else None,
            "upload_run_id": str(getattr(log, "upload_run_id", None)) if getattr(log, "upload_run_id", None) else None,
            "filename": getattr(log, "filename", None),
            "session_id": str(session_id_val) if session_id_val else None,
        })

    return {
        "items": items,
        "total": total,
        "page": eff_page,
        "page_size": eff_size,
        "total_pages": total_pages,
        "status_counts": status_counts,
    }


def get_fleet_timeline_data(db: Any) -> dict[str, Any]:
    """Compile visual timeline and calendar analytics for Google AI Studio quota management."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import select, func, desc, case
    from app.models.tables import GeminiApiCallLog

    now_utc = datetime.now(timezone.utc)
    current_cycle = _build_pt_cycle_info(now_utc)

    # 1. Recent raw timeline calls (up to 100)
    logs_stmt = (
        select(GeminiApiCallLog)
        .order_by(desc(GeminiApiCallLog.created_at))
        .limit(100)
    )
    raw_logs = db.execute(logs_stmt).scalars().all()

    timeline = []
    for log in raw_logs:
        purpose = _resolve_call_purpose(
            getattr(log, "purpose", None),
            log.endpoint_slot,
            log.error_message,
        )
        created_myt = log.created_at.astimezone(LOCAL_TZ) if log.created_at.tzinfo else log.created_at.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)
        timeline.append(
            {
                "id": str(log.id),
                "timestamp": created_myt.strftime("%Y-%m-%d %H:%M:%S"),
                "iso_timestamp": log.created_at.isoformat() if log.created_at else None,
                "account_id": log.account_id,
                "api_key_masked": log.api_key_masked or "AIza••••••••",
                "model": log.model,
                "endpoint_slot": log.endpoint_slot,
                "purpose": purpose,
                "status_code": log.status_code,
                "is_success": log.is_success,
                "prompt_tokens": log.prompt_tokens,
                "candidate_tokens": log.candidate_tokens,
                "total_tokens": log.total_tokens,
                "latency_ms": log.latency_ms,
                "error_message": log.error_message,
                "local_date": log.local_date,
            }
        )

    # 2. Minute-level buckets for the past 60 minutes (dedicated query, not capped at 100 rows)
    minute_map: dict[str, dict[str, int]] = {}
    for i in range(59, -1, -1):
        m_time = (now_utc - timedelta(minutes=i)).astimezone(LOCAL_TZ)
        m_key = m_time.strftime("%H:%M")
        minute_map[m_key] = {
            "calls": 0,
            "errors": 0,
            "total_tokens": 0,
            "prompt_tokens": 0,
            "candidate_tokens": 0,
        }

    cutoff_60m = now_utc - timedelta(minutes=60)
    bucket_stmt = (
        select(GeminiApiCallLog)
        .where(GeminiApiCallLog.created_at >= cutoff_60m)
        .order_by(GeminiApiCallLog.created_at.asc())
    )
    bucket_logs = db.execute(bucket_stmt).scalars().all()
    minute_summary = {"calls": 0, "errors": 0, "tokens": 0}
    for log in bucket_logs:
        if not log.created_at:
            continue
        log_myt = (
            log.created_at.astimezone(LOCAL_TZ)
            if log.created_at.tzinfo
            else log.created_at.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)
        )
        m_key = log_myt.strftime("%H:%M")
        if m_key in minute_map:
            minute_map[m_key]["calls"] += 1
            if not log.is_success:
                minute_map[m_key]["errors"] += 1
            minute_map[m_key]["total_tokens"] += log.total_tokens or 0
            minute_map[m_key]["prompt_tokens"] += log.prompt_tokens or 0
            minute_map[m_key]["candidate_tokens"] += log.candidate_tokens or 0
        minute_summary["calls"] += 1
        if not log.is_success:
            minute_summary["errors"] += 1
        minute_summary["tokens"] += log.total_tokens or 0

    minute_buckets = [
        {"minute": k, **v} for k, v in minute_map.items()
    ]

    # 3. Daily history breakdown by PT cycle date (past 14 cycles)
    daily_stmt = (
        select(
            GeminiApiCallLog.local_date,
            func.count(GeminiApiCallLog.id).label("calls"),
            func.coalesce(func.sum(GeminiApiCallLog.total_tokens), 0).label("tokens"),
            func.sum(case((GeminiApiCallLog.is_success == False, 1), else_=0)).label("errors"),
        )
        .group_by(GeminiApiCallLog.local_date)
        .order_by(desc(GeminiApiCallLog.local_date))
        .limit(14)
    )
    daily_rows = db.execute(daily_stmt).fetchall()
    daily_history = [
        {
            "date": str(r[0]),
            "calls": int(r[1]),
            "tokens": int(r[2]),
            "errors": int(r[3] or 0),
        }
        for r in daily_rows
    ]

    return {
        "current_cycle": current_cycle,
        "timeline": timeline,
        "minute_buckets": minute_buckets,
        "minute_summary": minute_summary,
        "daily_history": daily_history,
    }

