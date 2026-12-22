"""FastAPI entrypoint for Risklocker Quotation Converter."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.http_security import RequestSecurityMiddleware, SecurityHeadersMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.core.threat_shield import ThreatShieldMiddleware
from app.db.session import SessionLocal, verify_database_connection, verify_schema_version
from app.models.tables import Base
from app.storage.supabase import SupabaseStorage, close_shared_storage_client


def _setup_logging() -> None:
    """Ensure root and application loggers stream to stdout in real time."""
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(logging.INFO)
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
    logging.getLogger("app").setLevel(logging.INFO)


class RequestLoggingMiddleware:
    """Pure ASGI middleware logging HTTP status without buffering StreamingResponse/SSE."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start_time = time.perf_counter()
        status_code = 500
        method = scope.get("method", "GET")
        path = scope.get("path", "")

        async def send_wrapper(message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = (time.perf_counter() - start_time) * 1000
            logging.getLogger("app.http").info("%s %s -> %d (%.1fms)", method, path, status_code, duration_ms)


def create_app() -> FastAPI:
    _setup_logging()
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger = logging.getLogger("app.main")
        logger.info("Risklocker backend starting (env=%s)", settings.app_env)
        verify_database_connection()
        verify_schema_version()
        if settings.app_env != "test" and getattr(settings, "non_motor_database_url", ""):
            from app.non_motor.db import verify_nonmotor_database_connection, verify_nonmotor_schema_version

            verify_nonmotor_database_connection(settings)
            verify_nonmotor_schema_version(settings)
            try:
                from app.non_motor.db import get_nonmotor_session_factory
                from app.non_motor.studio.seed_catalog import ensure_studio_seeded

                nm_factory = get_nonmotor_session_factory(settings)
                if nm_factory is not None:
                    with nm_factory() as nm_db:
                        ensure_studio_seeded(nm_db)
            except Exception as exc:
                logger.warning("Non-Motor Studio seed check deferred: %s", exc)
        SupabaseStorage(settings).ensure_bucket()
        if settings.app_env != "test" and getattr(settings, "non_motor_database_url", ""):
            try:
                SupabaseStorage(settings, bucket=settings.non_motor_storage_bucket).ensure_bucket()
            except Exception as exc:
                logger.warning("Non-Motor storage bucket check deferred: %s", exc)
        worker_task = None
        if settings.app_env != "test" and os.getenv("ENABLE_EMBEDDED_WORKER", "1") == "1":
            import socket
            from app.workers.extraction_worker import run_one_job

            concurrency = max(1, min(int(os.getenv("WORKER_CONCURRENCY", "2") or "2"), 4))

            async def _embedded_worker_pool():
                async def _worker_slot(slot_idx: int):
                    slot_worker_id = f"embedded:{socket.gethostname()}:{os.getpid()}:slot{slot_idx}"
                    while True:
                        try:
                            def _work():
                                with SessionLocal() as db:
                                    return run_one_job(db, settings, worker_id=slot_worker_id)

                            job = await asyncio.to_thread(_work)
                            if job is None:
                                await asyncio.sleep(1.0)
                        except asyncio.CancelledError:
                            break
                        except Exception:
                            logger.exception("Embedded worker slot %s failed — sleeping 2s before retry", slot_idx)
                            await asyncio.sleep(2.0)

                slots = [asyncio.create_task(_worker_slot(i)) for i in range(concurrency)]
                logger.info("Embedded worker pool started with %s concurrent processing slots", concurrency)
                try:
                    await asyncio.gather(*slots)
                except asyncio.CancelledError:
                    for s in slots:
                        s.cancel()
                    await asyncio.gather(*slots, return_exceptions=True)

            worker_task = asyncio.create_task(_embedded_worker_pool())

        purity_audit_task = None
        if settings.app_env != "test":
            from app.services.ai_purity_audit_service import (
                mark_stale_audit_runs_interrupted,
                maybe_run_routine_purity_audit,
            )

            try:
                with SessionLocal() as db:
                    if mark_stale_audit_runs_interrupted(db):
                        db.commit()
            except Exception:
                logger.warning("Failed to clean up interrupted purity audit runs on startup")

            try:
                from app.non_motor.db import get_nonmotor_session_factory
                from app.non_motor.sessions.extraction_orchestrator import recover_stale_nonmotor_jobs

                nm_factory = get_nonmotor_session_factory(settings)
                if nm_factory is not None:
                    with nm_factory() as nm_db:
                        rec = recover_stale_nonmotor_jobs(nm_db, force_all_on_startup=True, commit=True)
                        if rec["recovered_extractions"] or rec["recovered_comparisons"]:
                            logger.info(
                                "Recovered stale Non-Motor jobs on startup: %s extractions, %s comparisons",
                                rec["recovered_extractions"],
                                rec["recovered_comparisons"],
                            )
            except Exception:
                logger.warning("Failed to clean up interrupted Non-Motor jobs on startup")

        if settings.app_env != "test" and os.getenv("ENABLE_ROUTINE_PURITY_AUDIT", "1") == "1":

            async def _routine_purity_loop():
                await asyncio.sleep(900)
                while True:
                    try:
                        def _tick():
                            with SessionLocal() as db:
                                return maybe_run_routine_purity_audit(db)

                        await asyncio.to_thread(_tick)
                    except asyncio.CancelledError:
                        break
                    except Exception:
                        logger.warning("Routine deterministic purity audit tick skipped/failed")
                    await asyncio.sleep(6 * 3600)

            purity_audit_task = asyncio.create_task(_routine_purity_loop())

        pg_listener_stop = None
        try:
            from app.services.realtime_hub import realtime_hub
            from app.services.realtime_pg_bridge import start_pg_realtime_listener

            pg_listener_stop = start_pg_realtime_listener(realtime_hub)
        except Exception:
            pg_listener_stop = None

        security_flush_task = None
        security_pruning_task = None
        if settings.app_env != "test":
            from app.services.security_ban_service import ban_cache
            from app.services.security_policy_service import get_security_policy
            from app.services.threat_aggregator_service import prune_retention_and_pdpa, threat_aggregator

            try:
                with SessionLocal() as db:
                    get_security_policy(db, bypass_cache=True)
                    ban_cache.hydrate_from_db(db)
            except Exception:
                logger.warning("Failed to hydrate security policy / ban cache on startup")

            async def _security_flush_loop():
                from app.services.otp_service import sweep_abandoned_otp_challenges
                from app.services.reverse_geocoding_service import backfill_missing_gps_addresses

                ticks = 0
                while True:
                    await asyncio.sleep(5.0)
                    ticks += 1
                    try:
                        def _flush():
                            with SessionLocal() as db:
                                threat_aggregator.flush_to_db(db, settings)
                                sweep_abandoned_otp_challenges(db, settings)
                                if ticks % 12 == 0:
                                    ban_cache.maybe_reconcile(db, max_age_seconds=60.0)
                                    backfill_missing_gps_addresses(db, settings, limit=5)

                        await asyncio.to_thread(_flush)
                    except asyncio.CancelledError:
                        break
                    except Exception:
                        logger.debug("Security threat flush tick skipped")

            async def _security_pruning_loop():
                await asyncio.sleep(600)
                while True:
                    try:
                        def _prune():
                            with SessionLocal() as db:
                                return prune_retention_and_pdpa(db)

                        await asyncio.to_thread(_prune)
                    except asyncio.CancelledError:
                        break
                    except Exception:
                        logger.warning("Security retention / PDPA pruning tick failed")
                    await asyncio.sleep(6 * 3600)

            security_flush_task = asyncio.create_task(_security_flush_loop())
            security_pruning_task = asyncio.create_task(_security_pruning_loop())

        try:
            yield
        finally:
            if pg_listener_stop is not None:
                pg_listener_stop.set()
            if security_flush_task:
                security_flush_task.cancel()
                try:
                    await security_flush_task
                except (asyncio.CancelledError, Exception):
                    pass
            if security_pruning_task:
                security_pruning_task.cancel()
                try:
                    await security_pruning_task
                except (asyncio.CancelledError, Exception):
                    pass
            if settings.app_env != "test":
                try:
                    from app.services.threat_aggregator_service import threat_aggregator

                    with SessionLocal() as db:
                        threat_aggregator.flush_to_db(db, settings)
                except Exception:
                    pass
            if purity_audit_task:
                purity_audit_task.cancel()
                try:
                    await purity_audit_task
                except (asyncio.CancelledError, Exception):
                    pass
            if worker_task:
                worker_task.cancel()
                try:
                    await worker_task
                except (asyncio.CancelledError, Exception):
                    pass
            close_shared_storage_client()

    production = settings.app_env == "production"
    app = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "HEAD", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key", "Range", "X-CSRF-Token", "X-Client-Tab-Id", "X-Client-Tz", "X-Client-Screen"],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        RequestSecurityMiddleware,
        settings=settings,
        csrf_exempt_paths={
            "/api/auth/login",
            "/auth/login",
            "/api/auth/google/init",
            "/auth/google/init",
            "/api/auth/otp/verify",
            "/auth/otp/verify",
        },
    )
    app.add_middleware(RateLimitMiddleware, settings=settings, session_factory=SessionLocal)
    app.add_middleware(ThreatShieldMiddleware, settings=settings)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.trusted_hosts))
    app.add_middleware(SecurityHeadersMiddleware, production=production)
    register_error_handlers(app)
    app.include_router(router, prefix="/api")

    return app


app = create_app()
