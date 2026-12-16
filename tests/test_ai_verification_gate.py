"""Tests for Stage 1 & 2: Dual-BRN Normalization, AI Verification Gate, and Conflict Resolution."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["APP_ENV"] = "test"
os.environ.setdefault("DATABASE_PROVIDER", "supabase_postgres")
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:password@db.test.supabase.co:5432/postgres")
os.environ.setdefault("AUTH_HASH_SECRET", "test-auth-hash-secret-that-is-long-enough")
os.environ.setdefault("STORAGE_DRIVER", "supabase")
os.environ.setdefault("SUPABASE_URL", "https://project-ref.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

from app.api import routes
from app.api.deps import AuthContext, current_auth, current_user, settings_dep
from app.core.errors import register_error_handlers
from app.db.migrations import discover_migrations
from app.db.session import get_db
from app.models.enums import AccountStatus, RecordStatus, Role
from app.models.tables import (
    AIVerificationFinding,
    AIPurityAuditRun,
    AuthSession,
    Base,
    Batch,
    CustomerAccount,
    InsuranceTenure,
    Job,
    QuotationDraft,
    Session as QuotationSession,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    VehicleOwnership,
    new_id,
)
from app.services.ai_verification_gate_service import (
    VerificationFindingPayload,
    persist_verification_findings,
    run_multimodal_pre_ledger_verification,
)
from app.services.customer_account_service import resolve_or_create_customer
from app.services.identity_normalization_service import (
    are_distinct_companies,
    extract_dual_government_ids,
    normalize_government_id,
)
from app.workers.extraction_worker import process_extraction_job


def _make_sqlite_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_migration_118_and_119_discovered_and_orm_tables_exist(db_session):
    """Migrations 118+ are monotonically numbered and ORM models map cleanly."""
    migs = discover_migrations(Path("migrations"))
    versions = {m.version for m in migs}
    assert 118 in versions and 119 in versions
    assert migs[-1].version >= 119
    assert any(m.name == "119_customer_identity_dual_brn_repair.sql" for m in migs)
    assert hasattr(CustomerAccount, "new_brn")
    assert hasattr(CustomerAccount, "old_brn")

    run = AIPurityAuditRun(id=new_id(), mode="readonly_full", status="queued", total_targets=10)
    finding = AIVerificationFinding(
        id=new_id(),
        scope="upload_gate",
        status="open",
        severity="blocking",
        conflict_type="company_name_mismatch",
        audit_run_id=run.id,
        summary="Test mismatch",
        evidence_json={"pdf_value": "ALPHA SDN BHD", "db_value": "YI DING SDN BHD"},
    )
    db_session.add_all([run, finding])
    db_session.flush()
    assert db_session.get(AIVerificationFinding, finding.id) is not None


def test_dual_brn_normalization_and_placeholder_rejection():
    """Combined New/Old BRNs split cleanly, pre-2019 corporate SSMs stay brn_new, and placeholders reject."""
    parsed = extract_dual_government_ids(
        "201401009536(New);1085614-T(Old)",
        customer_name="XIN XIN TRAVEL SDN BHD",
    )
    assert parsed["primary_id"] == "201401009536"
    assert parsed["id_type"] == "brn_new"
    assert parsed["new_brn"] == "201401009536"
    assert parsed["old_brn"] == "1085614T"

    # Pre-2019 12-digit SSM number for a Sdn Bhd must NOT be misclassified as human NRIC
    norm_id, id_t = normalize_government_id("200501013951", customer_name="SIN HUAT HENG ENTERPRISE SDN BHD")
    assert norm_id == "200501013951"
    assert id_t == "brn_new"

    for bad in ("NOTSTATED", "Not Stated", "Non Stated", "N/A", "Unknown", "None"):
        v, t = normalize_government_id(bad)
        assert (v, t) == ("", "unknown")

    assert are_distinct_companies("YI DING ENGINEERING SDN BHD", "XIN XIN TRAVEL SDN BHD") is True
    assert are_distinct_companies("XIN XIN TRAVEL SDN. BHD.", "XIN XIN TRAVEL SDN BHD") is False


def test_customer_brn_auto_upgrade_and_distinct_company_collision_guard(db_session):
    """Same company auto-upgrades Old->New BRN preserving both; different company on same BRN hard-stops."""
    existing, _ = resolve_or_create_customer(
        db_session,
        raw_name="M. A. TRANSPORTATION SDN BHD",
        raw_id="1085614-T",
    )
    assert existing is not None
    assert existing.id_type == "brn_old"
    assert existing.old_brn == "1085614T"

    # 1. Clean upgrade for the SAME company
    upgraded, disc_up = resolve_or_create_customer(
        db_session,
        raw_name="M. A. TRANSPORTATION SDN. BHD.",
        raw_id="201401009536(New);1085614-T(Old)",
    )
    assert upgraded is not None and upgraded.id == existing.id
    assert upgraded.id_number == "201401009536"
    assert upgraded.new_brn == "201401009536"
    assert upgraded.old_brn == "1085614T"
    assert upgraded.id_type == "brn_new"
    assert any(d.get("conflict_type") == "old_to_new_brn_upgrade" and d.get("auto_applied") for d in disc_up)

    # 2. Collision: a DIFFERENT company presenting the same BRN must NEVER merge or overwrite
    collided, disc_col = resolve_or_create_customer(
        db_session,
        raw_name="XIN XIN TRAVEL SDN BHD",
        raw_id="1085614-T",
    )
    assert collided is not None and collided.id == existing.id
    assert collided.canonical_name == "M A TRANSPORTATION SDN BHD"
    assert any(d.get("severity") == "blocking" and d.get("conflict_type") == "brn_owner_collision" for d in disc_col)


def test_extraction_worker_normal_batch_upload_hard_stops_on_company_mismatch(monkeypatch):
    """Standalone batch upload with different company on existing vehicle must NOT overwrite PDF name with corrupted ledger."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        user = User(id=new_id(), email="staff@risklocker.com", password_hash="x", role=Role.STAFF.value, status="active", created_at=now, updated_at=now)
        yi_ding = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_new",
            id_number="202001000111",
            new_brn="202001000111",
            canonical_name="YI DING ENGINEERING SDN BHD",
            name_aliases=["YI DING ENGINEERING SDN BHD"],
            is_fleet=True,
        )
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no="JXE3890",
            customer_id=yi_ding.id,
            vehicle_type="Car",
            car_brand="TOYOTA",
            car_model="HILUX",
        )
        ownership = VehicleOwnership(
            id=new_id(),
            vehicle_id=veh.id,
            customer_name="YI DING ENGINEERING SDN BHD",
            is_current=True,
            sequence_order=1,
        )
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=yi_ding.id,
            vehicle_no="JXE3890",
            customer_name="YI DING ENGINEERING SDN BHD",
            coverage_start_date=now,
            coverage_end_date=now + timedelta(days=364),
            expiry_month=(now + timedelta(days=364)).strftime("%Y-%m"),
            stage="Quotation",
        )
        pdf_bytes = b"%PDF-1.4 fake alpha logistics quote"
        batch = Batch(id=new_id(), owner_id=user.id, name="Batch", status=RecordStatus.PREPARING.value)
        uploaded = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=user.id,
            original_filename="20261204_JXE3890_Quotation_Etiqa.pdf",
            content_type="application/pdf",
            storage_path="source/up-1.pdf",
            storage_status="available",
            storage_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
            security_scan={"result": "clean"},
            size_bytes=len(pdf_bytes),
            status=RecordStatus.PREPARING.value,
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uploaded.id,
            owner_id=user.id,
            revision=1,
            fields={},
            scalar_decisions={},
            warnings=[],
            status=RecordStatus.PREPARING.value,
        )
        session = QuotationSession(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uploaded.id,
            draft_id=draft.id,
            status="active",
        )
        job = Job(
            id=new_id(),
            owner_id=user.id,
            session_id=session.id,
            uploaded_file_id=uploaded.id,
            job_type="extract_pdf",
            idempotency_key="idem-1",
            state="processing",
            payload={"enhanced_reading": False},
            result={},
            safe_error={},
            progress=0,
            attempt=1,
            max_attempts=3,
            available_at=now,
            lease_owner="worker-1",
            lease_expires_at=now + timedelta(minutes=5),
        )
        db.add_all([user, yi_ding, veh, ownership, tenure, batch, uploaded, draft, session, job])
        db.commit()

        def _fake_extractor(*_args, **_kwargs):
            return {
                "full_record": {
                    "method_summary": ["gemini_vision"],
                    "raw_text": "ALPHA LOGISTICS SDN BHD 201901009999 JXE3890",
                    "ocr_text": "",
                    "page_text": [{"page": 1, "text": "ALPHA LOGISTICS SDN BHD"}],
                    "words": [],
                    "blocks": [],
                    "tables": [],
                    "images": [],
                    "regions": [],
                    "candidates": {},
                    "benefit_lines": [],
                    "warnings": [],
                    "reading_quality": "ready",
                },
                "draft": {
                    "fields": {
                        "customer_name": {"value": "ALPHA LOGISTICS SDN BHD", "status": "ready"},
                        "ic_or_brn": {"value": "201901009999", "status": "ready"},
                        "new_brn": {"value": "201901009999", "status": "ready"},
                        "vehicle_no": {"value": "JXE3890", "status": "ready"},
                        "car_brand": {"value": "TOYOTA", "status": "ready"},
                        "car_model": {"value": "HILUX", "status": "ready"},
                        "insurance_company": {"value": "Etiqa", "status": "ready"},
                        "coverage_type": {"value": "Comprehensive", "status": "ready"},
                        "total_amount": {"value": "2500.00", "status": "ready"},
                    },
                    "warnings": [],
                    "status": "Ready",
                },
            }

        monkeypatch.setattr("app.services.vehicle_simplifier_service.simplify_vehicle_name_with_ai", lambda b, m, **_kw: (b, m, f"{b} {m}".strip()))
        monkeypatch.setattr("app.services.realtime_hub.publish_realtime_update", lambda **_kw: None)

        process_extraction_job(
            db,
            SimpleNamespace(app_env="test"),
            job,
            worker_id="worker-1",
            storage=SimpleNamespace(download_bytes=lambda _p: pdf_bytes),
            extractor=_fake_extractor,
            context_loader=lambda *_a, **_kw: {
                "db_aliases": {},
                "db_brands": [],
                "db_models": [],
                "db_companies": [],
                "db_benefit_concepts": [],
                "db_packs": {},
                "db_corrections": [],
            },
        )

        # Fresh read-back verification
        db.expire_all()
        saved_draft = db.get(QuotationDraft, draft.id)
        saved_sess = db.get(QuotationSession, session.id)
        saved_tenure = db.get(InsuranceTenure, tenure.id)
        findings = db.scalars(select(AIVerificationFinding).where(AIVerificationFinding.session_id == session.id)).all()

        assert saved_draft.display_options.get("ai_verification_status") == "hold"
        assert saved_draft.display_options.get("unassigned_reason") == "ai_verification_hold"
        assert saved_sess.tenure_id is None  # Hard-stopped before joining YI DING tenure!
        assert saved_draft.fields["customer_name"]["value"] == "ALPHA LOGISTICS SDN BHD"  # NEVER overwritten with YI DING!
        assert saved_tenure.customer_name == "YI DING ENGINEERING SDN BHD"  # Existing ledger untouched
        assert len(findings) >= 1
        assert any(f.status == "open" and f.severity == "blocking" and f.conflict_type == "company_name_mismatch" for f in findings)
    finally:
        db.close()


def test_verification_api_list_and_resolve_actions():
    """Verification findings endpoints enforce RBAC/CSRF and resolve conflicts cleanly with DB persistence."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        staff = User(id=new_id(), email="staff@risklocker.com", password_hash="x", role=Role.STAFF.value, status="active", created_at=now, updated_at=now)
        auth_sess = AuthSession(
            id=new_id(),
            user_id=staff.id,
            token_hash="h",
            last_activity_at=now,
            idle_expires_at=now + timedelta(hours=8),
            absolute_expires_at=now + timedelta(days=30),
        )
        cust_old = CustomerAccount(id=new_id(), entity_type="corporate", id_type="brn_old", id_number="1085614T", old_brn="1085614T", canonical_name="M A TRANSPORTATION SDN BHD", name_aliases=["M A TRANSPORTATION SDN BHD"], is_fleet=True)
        batch = Batch(id=new_id(), owner_id=staff.id, name="B", status="ready")
        up = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=staff.id, original_filename="x.pdf", content_type="application/pdf", storage_path="x.pdf", size_bytes=100, status="ready")
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=up.id,
            owner_id=staff.id,
            fields={"customer_name": {"value": "XIN XIN TRAVEL SDN BHD", "status": "ready"}},
            display_options={"ai_verification_status": "hold"},
        )
        sess = QuotationSession(id=new_id(), owner_id=staff.id, uploaded_file_id=up.id, draft_id=draft.id, customer_id=cust_old.id, status="active")
        db.add_all([staff, auth_sess, cust_old, batch, up, draft, sess])
        db.flush()

        saved = persist_verification_findings(
            db,
            scope="upload_gate",
            findings=[
                VerificationFindingPayload(
                    conflict_type="company_name_mismatch",
                    severity="blocking",
                    field="customer_name",
                    pdf_value="XIN XIN TRAVEL SDN BHD",
                    db_value="M A TRANSPORTATION SDN BHD",
                    customer_id=cust_old.id,
                    summary="Company mismatch on XIN XIN TRAVEL SDN BHD",
                )
            ],
            session_id=sess.id,
            customer_id=cust_old.id,
            verified_snapshot={
                "verified_customer_name": "XIN XIN TRAVEL SDN BHD",
                "verified_new_brn": "201401009536",
                "verified_old_brn": "",
            },
        )
        finding_id = saved[0].id
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(
            app_env="test",
            cors_origins=("http://localhost:3000",),
            session_cookie_name="risklocker_session",
            session_cookie_secure=False,
        )
        app.dependency_overrides[current_auth] = lambda: AuthContext(
            user=staff,
            session=auth_sess,
            raw_token="raw-tok",
        )
        client = TestClient(app)

        list_resp = client.get("/api/verification/findings?status=open")
        assert list_resp.status_code == 200
        body = list_resp.json()
        assert body["open_blocking_count"] == 1
        assert body["items"][0]["id"] == finding_id

        # Untrusted Origin check must reject mutation
        bad_origin = client.post(
            f"/api/verification/findings/{finding_id}/resolve",
            headers={"Origin": "https://untrusted.example"},
            json={"action": "keep_separate"},
        )
        assert bad_origin.status_code == 403

        # Valid Keep Separate resolution clears hold and creates separate CustomerAccount
        ok_resp = client.post(
            f"/api/verification/findings/{finding_id}/resolve",
            headers={"Origin": "http://localhost:3000", "X-CSRF-Token": "csrf-123"},
            json={"action": "keep_separate", "note": "Verified distinct entity"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["finding"]["status"] == "resolved"

        db.expire_all()
        updated_draft = db.get(QuotationDraft, draft.id)
        updated_sess = db.get(QuotationSession, sess.id)
        assert updated_draft.display_options["ai_verification_status"] == "verified"
        assert updated_sess.customer_id != cust_old.id
        new_cust = db.get(CustomerAccount, updated_sess.customer_id)
        assert new_cust is not None and new_cust.canonical_name == "XIN XIN TRAVEL SDN BHD"
        assert new_cust.new_brn == "201401009536"
    finally:
        db.close()


@pytest.mark.live_gemini
def test_live_gemini_multimodal_verification_gate_clean_vs_yiding_conflict(live_gemini_pacer, monkeypatch):
    """Paced live Gemini verification against real QBE PDF: clean match vs simulated YI DING conflict."""
    from dotenv import load_dotenv
    from sqlalchemy import text
    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.extraction import gemini_extractor
    from app.services import ai_fleet_gateway, gemini_account_service
    from app.services.pdf_content import load_pdf_bytes

    load_dotenv(".env")
    gemini_account_service._account_manager = None
    ai_fleet_gateway._GLOBAL_GATEWAY = None
    pool = gemini_extractor.get_key_pool()

    ro_db = SessionLocal()
    try:
        try:
            ro_db.execute(text("SET TRANSACTION READ ONLY"))
        except Exception as exc:
            pytest.skip(f"Live PostgreSQL unreachable: {exc}")
        if not pool.get_all_keys():
            pool.sync_accounts(db=ro_db)
        if not pool.get_all_keys():
            pytest.skip("No Gemini API keys configured in local pool.")
        monkeypatch.setattr(pool, "sync_accounts", lambda *_a, **_kw: None)

        qbe_row = ro_db.scalars(
            select(UploadedFile)
            .where(UploadedFile.original_filename == "20261021_JTG7020_CoverNote_QBE.pdf")
            .order_by(UploadedFile.created_at.desc())
        ).first()
        if not qbe_row:
            pytest.skip("Real QBE PDF not in DB.")
        pdf_bytes = load_pdf_bytes(qbe_row, get_settings())
    finally:
        ro_db.rollback()
        ro_db.close()

    extracted_qbe = {
        "customer_name": "SIA MING YAN",
        "ic_or_brn": "901029015635",
        "new_brn": "",
        "old_brn": "",
        "vehicle_no": "JTG7020",
        "insurance_company": "QBE",
        "coverage_amount": "78000.00",
        "basic_premium": "2692.24",
        "ncd_percent": "55.00",
        "gross_premium": "2022.81",
        "total_amount": "2194.63",
    }

    # 1. Clean match against SIA MING YAN
    live_gemini_pacer.acquire_slot("verification_gate_clean_qbe")
    clean_cust = CustomerAccount(
        id="c-clean",
        entity_type="individual",
        id_type="nric",
        id_number="901029015635",
        canonical_name="SIA MING YAN",
        name_aliases=["SIA MING YAN"],
    )
    clean_res = run_multimodal_pre_ledger_verification(
        pdf_bytes=pdf_bytes,
        source_filename="20261021_JTG7020_CoverNote_QBE.pdf",
        extracted=extracted_qbe,
        candidate_customers=[clean_cust],
        target_tenure_customer=clean_cust,
        allow_live_ai=True,
    )
    print("\n[LIVE VERIFY CLEAN]", clean_res.verdict, clean_res.reasoning, clean_res.findings)
    assert clean_res.ai_ran is True
    assert clean_res.verdict == "VERIFIED"

    # 2. Simulated corrupted ledger belonging to YI DING ENGINEERING SDN BHD
    live_gemini_pacer.acquire_slot("verification_gate_yiding_conflict")
    yiding_cust = CustomerAccount(
        id="c-yiding",
        entity_type="corporate",
        id_type="brn_new",
        id_number="202001000111",
        new_brn="202001000111",
        canonical_name="YI DING ENGINEERING SDN BHD",
        name_aliases=["YI DING ENGINEERING SDN BHD"],
    )
    conflict_res = run_multimodal_pre_ledger_verification(
        pdf_bytes=pdf_bytes,
        source_filename="20261021_JTG7020_CoverNote_QBE.pdf",
        extracted=extracted_qbe,
        candidate_customers=[yiding_cust],
        target_tenure_customer=yiding_cust,
        allow_live_ai=True,
    )
    print("\n[LIVE VERIFY CONFLICT]", conflict_res.verdict, conflict_res.reasoning, conflict_res.findings)
    assert conflict_res.ai_ran is True
    assert conflict_res.verdict == "HOLD_CONFLICT"
    assert any(f.conflict_type == "company_name_mismatch" and f.severity == "blocking" for f in conflict_res.findings)


def test_cross_workspace_quotation_comparison_ledger_value_verification(monkeypatch):
    """Stage 3: Editing values in Quotation Draft, Comparison Entry, or Ledger verifies math & parity live."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    monkeypatch.setattr("app.api.routers.sessions.publish_realtime_update", lambda **_kw: None)
    monkeypatch.setattr("app.api.routers.comparison.publish_realtime_update", lambda **_kw: None)
    monkeypatch.setattr("app.api.routers.tenures.publish_realtime_update", lambda **_kw: None)
    try:
        now = datetime.now(timezone.utc)
        admin = User(id=new_id(), email="admin@risklocker.com", password_hash="x", role=Role.ADMIN.value, status="active", created_at=now, updated_at=now)
        auth_sess = AuthSession(
            id=new_id(),
            user_id=admin.id,
            token_hash="h-cw",
            last_activity_at=now,
            idle_expires_at=now + timedelta(hours=8),
            absolute_expires_at=now + timedelta(days=30),
        )
        cust = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_new",
            id_number="202001000222",
            new_brn="202001000222",
            canonical_name="ALPHA LOGISTICS SDN BHD",
            name_aliases=["ALPHA LOGISTICS SDN BHD"],
            is_fleet=True,
        )
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no="WXY1234",
            customer_id=cust.id,
            vehicle_type="Car",
            car_brand="HONDA",
            car_model="CIVIC",
        )
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=cust.id,
            vehicle_no="WXY1234",
            customer_name="ALPHA LOGISTICS SDN BHD",
            coverage_start_date=now,
            coverage_end_date=now + timedelta(days=364),
            expiry_month=(now + timedelta(days=364)).strftime("%Y-%m"),
            stage="Quotations",
        )
        batch = Batch(id=new_id(), owner_id=admin.id, name="CW", status="ready")
        up = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=admin.id,
            original_filename="20261204_WXY1234_Quotation_QBE.pdf",
            content_type="application/pdf",
            storage_path="cw.pdf",
            size_bytes=120,
            status="ready",
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=up.id,
            owner_id=admin.id,
            revision=1,
            fields={
                "customer_name": {"value": "ALPHA LOGISTICS SDN BHD", "status": "ready"},
                "vehicle_no": {"value": "WXY1234", "status": "ready"},
                "coverage_type": {"value": "Comprehensive", "status": "ready"},
                "coverage_amount": {"value": "80000.00", "status": "ready"},
                "ncd_percent": {"value": "55.00", "status": "ready"},
                "gross_premium": {"value": "2000.00", "status": "ready"},
                "total_amount": {"value": "2170.00", "status": "ready"},
                "coverage_start_date": {"value": now.strftime("%Y-%m-%d"), "status": "ready"},
                "coverage_end_date": {"value": (now + timedelta(days=364)).strftime("%Y-%m-%d"), "status": "ready"},
            },
            scalar_decisions={},
            warnings=[],
            status="ready",
        )
        sess = QuotationSession(
            id=new_id(),
            owner_id=admin.id,
            uploaded_file_id=up.id,
            draft_id=draft.id,
            customer_id=cust.id,
            tracked_vehicle_id=veh.id,
            tenure_id=tenure.id,
            status="active",
        )
        entry = TenureComparisonEntry(
            id=new_id(),
            tenure_id=tenure.id,
            session_id=sess.id,
            company_name="QBE",
            sum_insured=Decimal("80000.00"),
            motor_premium=Decimal("2170.00"),
            total_payable=Decimal("2190.00"),
        )
        db.add_all([admin, auth_sess, cust, veh, tenure, batch, up, draft, sess, entry])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(
            app_env="test",
            cors_origins=("http://localhost:3000",),
            session_cookie_name="risklocker_session",
            session_cookie_secure=False,
        )
        app.dependency_overrides[current_auth] = lambda: AuthContext(
            user=admin,
            session=auth_sess,
            raw_token="tok-cw",
        )
        app.dependency_overrides[current_user] = lambda: admin
        client = TestClient(app)
        hdrs = {"Origin": "http://localhost:3000"}

        # 1. Quotation draft bad edits: bad NCD + swapped total > SI + inverted dates
        bad_draft = client.patch(
            f"/api/drafts/{draft.id}",
            headers=hdrs,
            json={
                "fields": {
                    "ncd_percent": "42",
                    "total_amount": "95000.00",
                    "coverage_end_date": (now - timedelta(days=5)).strftime("%Y-%m-%d"),
                }
            },
        )
        assert bad_draft.status_code == 200
        dv = bad_draft.json()["verification"]
        assert dv["status"] == "hold"
        assert dv["blocking_count"] >= 1
        assert dv["warning_count"] >= 2

        # Fixing draft values auto-resolves prior workspace_input findings
        good_draft = client.patch(
            f"/api/drafts/{draft.id}",
            headers=hdrs,
            json={
                "fields": {
                    "ncd_percent": "55.00",
                    "total_amount": "2170.00",
                    "coverage_end_date": (now + timedelta(days=364)).strftime("%Y-%m-%d"),
                }
            },
        )
        assert good_draft.status_code == 200
        assert good_draft.json()["verification"]["status"] == "clean"

        # 2. Comparison entry abnormal motor rate > 25% of Sum Insured
        bad_comp = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            headers=hdrs,
            json={"motor_premium": 30000.0},
        )
        assert bad_comp.status_code == 200
        cv = bad_comp.json()["verification"]
        assert cv["status"] == "warning"
        assert any(i["conflict_type"] == "pricing_or_benefit_drift" for i in cv["issues"])

        # Revert comparison entry back to clean
        good_comp = client.patch(
            f"/api/comparison/{tenure.id}/entries/{entry.id}",
            headers=hdrs,
            json={"motor_premium": 2170.0},
        )
        assert good_comp.status_code == 200
        assert good_comp.json()["verification"]["status"] == "clean"

        # 3. Ledger update introducing customer mismatch & negative won_premium
        bad_ledger = client.patch(
            f"/api/tenures/{tenure.id}/ledger-fields",
            headers=hdrs,
            json={"customer_name": "YI DING ENGINEERING SDN BHD", "won_premium": -50.0},
        )
        assert bad_ledger.status_code == 200
        lv = bad_ledger.json()["verification"]
        assert lv["status"] == "hold"
        assert any(i["conflict_type"] == "company_name_mismatch" for i in lv["issues"])
        assert any(i["conflict_type"] == "pricing_or_benefit_drift" for i in lv["issues"])

        # 4. Unified tenure verification endpoint sees active hold
        uni = client.post(f"/api/verification/tenures/{tenure.id}/verify", headers=hdrs)
        assert uni.status_code == 200
        assert uni.json()["status"] == "hold"
        assert uni.json()["open_blocking_count"] >= 1
    finally:
        db.close()


def test_read_only_historical_purity_audit_and_api():
    """Stage 4: Read-only historical purity audit flags defects, mutates 0 business rows, and deduplicates."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        admin = User(id=new_id(), email="admin@risklocker.com", password_hash="x", role=Role.ADMIN.value, status="active", created_at=now, updated_at=now)
        auth_sess = AuthSession(
            id=new_id(),
            user_id=admin.id,
            token_hash="h-pa",
            last_activity_at=now,
            idle_expires_at=now + timedelta(hours=8),
            absolute_expires_at=now + timedelta(days=30),
        )
        # Defect 1: combined New;Old BRN string in legacy id_number
        c1 = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_new",
            id_number="201401009536(New);1085614-T(Old)",
            canonical_name="XIN XIN TRAVEL SDN BHD",
            name_aliases=["XIN XIN TRAVEL SDN BHD"],
            is_fleet=True,
        )
        # Defect 2: duplicate CustomerAccount sharing normalized name
        c2 = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_old",
            id_number="1085614T",
            old_brn="1085614T",
            canonical_name="XIN XIN TRAVEL SDN BHD",
            name_aliases=["XIN XIN TRAVEL SDN BHD"],
            is_fleet=True,
        )
        # Clean customer for comparison mismatch check
        c3 = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_new",
            id_number="202001000888",
            new_brn="202001000888",
            canonical_name="YI DING ENGINEERING SDN BHD",
            name_aliases=["YI DING ENGINEERING SDN BHD"],
        )
        veh = TrackedVehicle(id=new_id(), vehicle_no="JXE9999", customer_id=c3.id)
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=c3.id,
            vehicle_no="JXE9999",
            customer_name="YI DING ENGINEERING SDN BHD",
            coverage_start_date=now,
            coverage_end_date=now + timedelta(days=364),
            expiry_month=(now + timedelta(days=364)).strftime("%Y-%m"),
            stage="Quotations",
        )
        batch = Batch(id=new_id(), owner_id=admin.id, name="PA", status="ready")
        up = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=admin.id, original_filename="pa.pdf", content_type="application/pdf", storage_path="pa.pdf", size_bytes=100, status="ready")
        # Defect 3: session/draft customer disagrees with tenure customer
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=up.id,
            owner_id=admin.id,
            fields={"customer_name": {"value": "XIN XIN TRAVEL SDN BHD", "status": "ready"}},
        )
        sess = QuotationSession(
            id=new_id(),
            owner_id=admin.id,
            uploaded_file_id=up.id,
            draft_id=draft.id,
            customer_id=c1.id,
            tracked_vehicle_id=veh.id,
            tenure_id=tenure.id,
            status="active",
        )
        # Defect 4: comparison drift (entry SI vs draft missing / excessive premium > SI)
        entry = TenureComparisonEntry(
            id=new_id(),
            tenure_id=tenure.id,
            session_id=sess.id,
            company_name="Allianz",
            sum_insured=Decimal("10000.00"),
            motor_premium=Decimal("15000.00"),
            total_payable=Decimal("15020.00"),
        )
        db.add_all([admin, auth_sess, c1, c2, c3, veh, tenure, batch, up, draft, sess, entry])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(
            app_env="test",
            cors_origins=("http://localhost:3000",),
            session_cookie_name="risklocker_session",
            session_cookie_secure=False,
        )
        app.dependency_overrides[current_auth] = lambda: AuthContext(
            user=admin,
            session=auth_sess,
            raw_token="tok-pa",
        )
        client = TestClient(app)
        hdrs = {"Origin": "http://localhost:3000"}

        run1 = client.post(
            "/api/verification/audit-runs",
            headers=hdrs,
            json={"mode": "deterministic_only"},
        )
        assert run1.status_code == 202
        body1 = run1.json()["run"]
        assert body1["status"] == "completed"
        assert body1["findings_count"] >= 4

        # Strict read-only invariant: business tables remain untouched!
        db.expire_all()
        assert db.get(CustomerAccount, c1.id).id_number == "201401009536(New);1085614-T(Old)"
        assert db.get(CustomerAccount, c1.id).new_brn is None
        assert db.get(InsuranceTenure, tenure.id).customer_name == "YI DING ENGINEERING SDN BHD"
        assert db.get(QuotationDraft, draft.id).fields["customer_name"]["value"] == "XIN XIN TRAVEL SDN BHD"

        # Second run must create 0 duplicate open findings
        run2 = client.post(
            "/api/verification/audit-runs",
            headers=hdrs,
            json={"mode": "deterministic_only"},
        )
        assert run2.status_code == 202
        assert run2.json()["run"]["findings_count"] == 0

        list_runs = client.get("/api/verification/audit-runs")
        assert list_runs.status_code == 200
        assert len(list_runs.json()["items"]) == 2
    finally:
        db.close()


def test_anchored_covernote_upload_hold_quarantines_without_sealing_or_deleting_slot(monkeypatch):
    """Anchored Cover Note upload for a conflicting company must quarantine instead of sealing or deleting slot."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        user = User(id=new_id(), email="staff@risklocker.com", password_hash="x", role=Role.STAFF.value, status="active", created_at=now, updated_at=now)
        yi_ding = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_new",
            id_number="202001000111",
            new_brn="202001000111",
            canonical_name="YI DING ENGINEERING SDN BHD",
            name_aliases=["YI DING ENGINEERING SDN BHD"],
            is_fleet=True,
        )
        veh = TrackedVehicle(id=new_id(), vehicle_no="JXE3890", customer_id=yi_ding.id, vehicle_type="Car")
        ownership = VehicleOwnership(id=new_id(), vehicle_id=veh.id, customer_name="YI DING ENGINEERING SDN BHD", is_current=True, sequence_order=1)
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=yi_ding.id,
            vehicle_no="JXE3890",
            customer_name="YI DING ENGINEERING SDN BHD",
            coverage_start_date=now,
            coverage_end_date=now + timedelta(days=364),
            expiry_month=(now + timedelta(days=364)).strftime("%Y-%m"),
            stage="Quotations",
        )
        pdf_bytes = b"%PDF-1.4 fake alpha covernote"
        batch = Batch(id=new_id(), owner_id=user.id, name="AnchoredCN", status=RecordStatus.PREPARING.value)
        up_old = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="20261201_JXE3890_Quotation_QBE.pdf", content_type="application/pdf", storage_path="old.pdf", storage_status="available", storage_sha256="abc", security_scan={"result": "clean"}, size_bytes=10, status="ready")
        d_old = QuotationDraft(id=new_id(), uploaded_file_id=up_old.id, owner_id=user.id, revision=1, fields={}, scalar_decisions={}, warnings=[], status="ready")
        existing_slot = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=up_old.id, draft_id=d_old.id, tenure_id=tenure.id, customer_id=yi_ding.id, detected_company="QBE", document_type="quotation", status="active", is_tenure_active=True)

        uploaded = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="20261204_JXE3890_CoverNote_QBE.pdf", content_type="application/pdf", storage_path="cn.pdf", storage_status="available", storage_sha256=hashlib.sha256(pdf_bytes).hexdigest(), security_scan={"result": "clean"}, size_bytes=len(pdf_bytes), status=RecordStatus.PREPARING.value)
        draft = QuotationDraft(id=new_id(), uploaded_file_id=uploaded.id, owner_id=user.id, revision=1, fields={}, scalar_decisions={}, warnings=[], status=RecordStatus.PREPARING.value)
        session = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=uploaded.id, draft_id=draft.id, tenure_id=tenure.id, document_type="covernote", status="active")
        job = Job(id=new_id(), owner_id=user.id, session_id=session.id, uploaded_file_id=uploaded.id, job_type="extract_pdf", idempotency_key="idem-cn", state="processing", payload={"enhanced_reading": False}, result={}, safe_error={}, progress=0, attempt=1, max_attempts=3, available_at=now, lease_owner="worker-1", lease_expires_at=now + timedelta(minutes=5))
        db.add_all([user, yi_ding, veh, ownership, tenure, batch, up_old, d_old, existing_slot, uploaded, draft, session, job])
        db.commit()

        def _fake_extractor(*_args, **_kwargs):
            return {
                "full_record": {"method_summary": ["gemini_vision"], "raw_text": "ALPHA LOGISTICS SDN BHD JXE3890", "ocr_text": "", "page_text": [{"page": 1, "text": "ALPHA LOGISTICS SDN BHD"}], "words": [], "blocks": [], "tables": [], "images": [], "regions": [], "candidates": {}, "benefit_lines": [], "warnings": [], "reading_quality": "ready"},
                "draft": {
                    "fields": {
                        "customer_name": {"value": "ALPHA LOGISTICS SDN BHD", "status": "ready"},
                        "ic_or_brn": {"value": "201901009999", "status": "ready"},
                        "new_brn": {"value": "201901009999", "status": "ready"},
                        "vehicle_no": {"value": "JXE3890", "status": "ready"},
                        "car_brand": {"value": "TOYOTA", "status": "ready"},
                        "car_model": {"value": "HILUX", "status": "ready"},
                        "insurance_company": {"value": "QBE", "status": "ready"},
                        "coverage_type": {"value": "Comprehensive", "status": "ready"},
                        "total_amount": {"value": "2500.00", "status": "ready"},
                    },
                    "warnings": [],
                    "status": "Ready",
                },
            }

        monkeypatch.setattr("app.services.vehicle_simplifier_service.simplify_vehicle_name_with_ai", lambda b, m, **_kw: (b, m, f"{b} {m}".strip()))
        monkeypatch.setattr("app.services.realtime_hub.publish_realtime_update", lambda **_kw: None)

        process_extraction_job(
            db,
            SimpleNamespace(app_env="test"),
            job,
            worker_id="worker-1",
            storage=SimpleNamespace(download_bytes=lambda _p: pdf_bytes),
            extractor=_fake_extractor,
            context_loader=lambda *_a, **_kw: {"db_aliases": {}, "db_brands": [], "db_models": [], "db_companies": [], "db_benefit_concepts": [], "db_packs": {}, "db_corrections": []},
        )

        db.expire_all()
        saved_sess = db.get(QuotationSession, session.id)
        saved_draft = db.get(QuotationDraft, draft.id)
        saved_tenure = db.get(InsuranceTenure, tenure.id)
        saved_slot = db.get(QuotationSession, existing_slot.id)
        findings = db.scalars(select(AIVerificationFinding).where(AIVerificationFinding.session_id == session.id)).all()

        assert saved_draft.display_options.get("ai_verification_status") == "hold"
        assert saved_draft.display_options.get("unassigned_reason") == "ai_verification_hold"
        assert saved_sess.tenure_id is None
        assert saved_sess.customer_id is None
        assert saved_sess.tracked_vehicle_id is None
        assert saved_tenure.covernote_session_id is None  # Did NOT seal!
        assert saved_slot.status == "active"  # Existing quote NOT deleted/replaced!
        assert len(findings) >= 1 and findings[0].tenure_id == tenure.id
    finally:
        db.close()


def test_strict_resolution_matrix_and_apply_brn_split():
    """Invalid (conflict_type, action) rejects with 422 and apply_brn_split splits glued SSM numbers safely."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        staff = User(id=new_id(), email="staff@risklocker.com", password_hash="x", role=Role.STAFF.value, status="active", created_at=now, updated_at=now)
        auth_sess = AuthSession(id=new_id(), user_id=staff.id, token_hash="h-mat", last_activity_at=now, idle_expires_at=now + timedelta(hours=8), absolute_expires_at=now + timedelta(days=30))
        cust_glued = CustomerAccount(
            id=new_id(),
            entity_type="corporate",
            id_type="brn_old",
            id_number="2022010221451467842K",
            canonical_name="MRT SOLUTIONS SDN BHD",
            name_aliases=["MRT SOLUTIONS SDN BHD"],
            is_fleet=True,
        )
        math_finding = AIVerificationFinding(
            id=new_id(),
            scope="workspace_input",
            status="open",
            severity="warning",
            conflict_type="pricing_or_benefit_drift",
            summary="Check sum insured vs total",
            evidence_json={"field": "total_amount", "extracted_value": "3090.40"},
        )
        split_finding = AIVerificationFinding(
            id=new_id(),
            scope="historical_audit",
            status="open",
            severity="warning",
            conflict_type="old_to_new_brn_upgrade",
            customer_id=cust_glued.id,
            summary="Split glued BRN 2022010221451467842K",
            evidence_json={"field": "ic_or_brn", "db_value": "2022010221451467842K"},
        )
        db.add_all([staff, auth_sess, cust_glued, math_finding, split_finding])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(app_env="test", cors_origins=("http://localhost:3000",), session_cookie_name="risklocker_session", session_cookie_secure=False)
        app.dependency_overrides[current_auth] = lambda: AuthContext(user=staff, session=auth_sess, raw_token="tok-mat")
        client = TestClient(app)
        hdrs = {"Origin": "http://localhost:3000"}

        listed = client.get("/api/verification/findings?status=open").json()["items"]
        by_id = {x["id"]: x for x in listed}
        assert by_id[math_finding.id]["allowed_actions"] == ["dismiss"]
        assert by_id[split_finding.id]["allowed_actions"] == ["apply_brn_split", "dismiss"]

        # Reject invalid identity action on math warning
        bad_act = client.post(
            f"/api/verification/findings/{math_finding.id}/resolve",
            headers=hdrs,
            json={"action": "keep_separate"},
        )
        assert bad_act.status_code == 422

        # Valid apply_brn_split splits 2022010221451467842K safely
        ok_split = client.post(
            f"/api/verification/findings/{split_finding.id}/resolve",
            headers=hdrs,
            json={"action": "apply_brn_split"},
        )
        assert ok_split.status_code == 200
        assert ok_split.json()["finding"]["status"] == "resolved"
        db.expire_all()
        reloaded = db.get(CustomerAccount, cust_glued.id)
        assert reloaded.new_brn == "202201022145"
        assert reloaded.old_brn == "1467842K"
        assert reloaded.id_number == "202201022145"
        assert reloaded.id_type == "brn_new"
    finally:
        db.close()


def test_live_data_identity_rules_false_positive_tuning_and_detected_override(db_session):
    """Validate ROB JM... as brn_old, agency/SST ID rejection, tuned SST/NCD rules, and detected_value catch."""
    from app.services.workspace_value_verifier import safe_run_verification, verify_quotation_draft_values

    assert normalize_government_id("JM0436830-U", customer_name="KEI WEI TRADING") == ("JM0436830U", "brn_old")
    assert normalize_government_id("B16-1808-31015443") == ("", "unknown")
    assert normalize_government_id("V10700-00") == ("", "unknown")

    now = datetime.now(timezone.utc)
    user = User(id=new_id(), email="fp@risklocker.com", password_hash="x", role=Role.ADMIN.value, status="active", created_at=now, updated_at=now)
    cust = CustomerAccount(id=new_id(), entity_type="corporate", id_type="brn_new", id_number="202001000555", new_brn="202001000555", canonical_name="MASLEE EXPRESS SDN BHD", name_aliases=["MASLEE EXPRESS SDN BHD"])
    veh = TrackedVehicle(id=new_id(), vehicle_no="VCC89", customer_id=cust.id)
    ten = InsuranceTenure(id=new_id(), tracked_vehicle_id=veh.id, customer_id=cust.id, vehicle_no="VCC89", customer_name="MASLEE EXPRESS SDN BHD", coverage_start_date=now, coverage_end_date=now + timedelta(days=364), expiry_month=(now + timedelta(days=364)).strftime("%Y-%m"), stage="Quotations")
    batch = Batch(id=new_id(), owner_id=user.id, name="FP", status="ready")
    up = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="fp.pdf", content_type="application/pdf", storage_path="fp.pdf", size_bytes=50, status="ready")

    # 1. Valid low-premium motorcycle / UNREGISTERED plate / 10% NCD / +RM100 agency fee -> CLEAN (no false positive!)
    draft_clean = QuotationDraft(
        id=new_id(),
        uploaded_file_id=up.id,
        owner_id=user.id,
        fields={
            "customer_name": {"value": "MASLEE EXPRESS SDN BHD", "detected_value": "MASLEE EXPRESS SDN BHD", "status": "ready"},
            "vehicle_no": {"value": "UNREGISTERED", "status": "ready"},
            "coverage_type": {"value": "Third Party", "status": "ready"},
            "coverage_amount": {"value": "5000.00", "status": "ready"},
            "ncd_percent": {"value": "10", "status": "ready"},
            "gross_premium": {"value": "99.12", "status": "ready"},
            "total_amount": {"value": "239.05", "status": "ready"},
        },
    )
    sess_clean = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=up.id, draft_id=draft_clean.id, customer_id=cust.id, tracked_vehicle_id=veh.id, tenure_id=ten.id, status="active")
    db_session.add_all([user, cust, veh, ten, batch, up, draft_clean, sess_clean])
    db_session.flush()

    res_clean = verify_quotation_draft_values(db_session, draft=draft_clean, session=sess_clean)
    assert res_clean["status"] == "clean"

    # 1b. Valid quotation with riders where base motor_premium < gross_premium, total_amount = gross + SST + stamp -> CLEAN
    up_riders = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="riders.pdf", content_type="application/pdf", storage_path="riders.pdf", size_bytes=50, status="ready")
    draft_riders_clean = QuotationDraft(
        id=new_id(),
        uploaded_file_id=up_riders.id,
        owner_id=user.id,
        fields={
            "customer_name": {"value": "MASLEE EXPRESS SDN BHD", "detected_value": "MASLEE EXPRESS SDN BHD", "status": "ready"},
            "motor_premium": {"value": "2657.39", "status": "ready"},
            "premium_due": {"value": "2657.39", "status": "ready"},
            "gross_premium": {"value": "3369.85", "status": "ready"},
            "total_amount": {"value": "3649.44", "status": "ready"},
        },
    )
    sess_riders_clean = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=up_riders.id, draft_id=draft_riders_clean.id, customer_id=cust.id, tracked_vehicle_id=veh.id, tenure_id=ten.id, status="active")
    db_session.add_all([up_riders, draft_riders_clean, sess_riders_clean])
    db_session.flush()
    assert verify_quotation_draft_values(db_session, draft=draft_riders_clean, session=sess_riders_clean)["status"] == "clean"

    # 2. Truncated total < gross * 0.85 + silent manual_override contamination -> FLAGS BOTH!
    up2 = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="fp2.pdf", content_type="application/pdf", storage_path="fp2.pdf", size_bytes=50, status="ready")
    draft_bad = QuotationDraft(
        id=new_id(),
        uploaded_file_id=up2.id,
        owner_id=user.id,
        fields={
            "customer_name": {"value": "MASLEE EXPRESS SDN BHD", "detected_value": "MEGA MIX CONCRETE SDN BHD", "status": "manual_override"},
            "gross_premium": {"value": "2022.81", "status": "ready"},
            "total_amount": {"value": "547.67", "status": "ready"},
        },
    )
    sess_bad = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=up2.id, draft_id=draft_bad.id, customer_id=cust.id, tracked_vehicle_id=veh.id, tenure_id=ten.id, status="active")
    db_session.add_all([up2, draft_bad, sess_bad])
    db_session.flush()

    res_bad = verify_quotation_draft_values(db_session, draft=draft_bad, session=sess_bad)
    types = {i["conflict_type"] for i in res_bad["issues"]}
    assert "company_name_mismatch" in types
    assert "pricing_or_benefit_drift" in types

    # 3. Savepoint isolation: exception inside safe_run_verification must NOT roll back caller edits
    cust.phone = "012-3456789"
    skip_res = safe_run_verification(db_session, lambda _db, **_kw: (_ for _ in ()).throw(RuntimeError("boom")))
    assert skip_res["status"] == "skipped"
    assert cust.phone == "012-3456789"


def test_audit_run_concurrency_lock_and_interrupted_cleanup():
    """Only one purity audit run may execute at once; restart cleanup marks stale running rows interrupted."""
    from app.services.ai_purity_audit_service import mark_stale_audit_runs_interrupted

    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        admin = User(id=new_id(), email="admin2@risklocker.com", password_hash="x", role=Role.ADMIN.value, status="active", created_at=now, updated_at=now)
        auth_sess = AuthSession(id=new_id(), user_id=admin.id, token_hash="h-lock", last_activity_at=now, idle_expires_at=now + timedelta(hours=8), absolute_expires_at=now + timedelta(days=30))
        active_run = AIPurityAuditRun(id=new_id(), mode="multimodal_suspicious", status="running", started_at=now)
        db.add_all([admin, auth_sess, active_run])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(app_env="test", cors_origins=("http://localhost:3000",), session_cookie_name="risklocker_session", session_cookie_secure=False)
        app.dependency_overrides[current_auth] = lambda: AuthContext(user=admin, session=auth_sess, raw_token="tok-lock")
        client = TestClient(app)
        hdrs = {"Origin": "http://localhost:3000"}

        conflict = client.post("/api/verification/audit-runs", headers=hdrs, json={"mode": "deterministic_only"})
        assert conflict.status_code == 409

        closed = mark_stale_audit_runs_interrupted(db)
        db.commit()
        assert closed == 1
        assert db.get(AIPurityAuditRun, active_run.id).status == "interrupted"

        ok_run = client.post("/api/verification/audit-runs", headers=hdrs, json={"mode": "deterministic_only"})
        assert ok_run.status_code == 202
        assert ok_run.json()["run"]["status"] == "completed"
    finally:
        db.close()


def test_ramacon_dual_brn_auto_links_and_chin_ying_sisters_stay_separate(db_session):
    """Complementary Old<->New BRN on same match-key links without hold; distinct sisters stay separate."""
    from app.services.customer_account_service import resolve_or_create_customer
    from app.services.ai_verification_gate_service import run_multimodal_pre_ledger_verification

    ramacon = CustomerAccount(
        id=new_id(),
        entity_type="corporate",
        id_type="brn_old",  # legacy corrupted classification with 12-digit new BRN
        id_number="200701029249",
        canonical_name="RAMACON ENGINEERING CONSTRUCTION SDN BHD",
        is_fleet=True,
    )
    db_session.add(ramacon)
    db_session.flush()

    resolved, conflicts = resolve_or_create_customer(
        db_session,
        raw_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
        raw_id="787273-M",
        old_brn="787273-M",
        auto_upgrade_brn=True,
    )
    assert resolved is not None
    assert resolved.id == ramacon.id
    assert conflicts == []
    assert resolved.id_type == "brn_new"
    assert resolved.new_brn == "200701029249"
    assert resolved.old_brn == "787273M"
    assert resolved.canonical_name == "RAMACON ENGINEERING & CONSTRUCTION SDN BHD"

    # Pre-ledger gate skips/resolves cleanly without blocking complementary Old<->New pair
    gate = run_multimodal_pre_ledger_verification(
        pdf_bytes=b"",
        source_filename="20261201_VLT1234_CoverNote_STMB.pdf",
        extracted={
            "customer_name": {"value": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD"},
            "ic_or_brn": {"value": "787273-M"},
            "old_brn": {"value": "787273-M"},
        },
        candidate_customers=[ramacon],
        allow_live_ai=False,
    )
    assert gate.verdict != "HOLD_CONFLICT"
    assert [f for f in gate.findings if f.severity == "blocking"] == []

    # Sister companies (CHIN YING) must NEVER collapse into the same customer
    c1, _ = resolve_or_create_customer(db_session, raw_name="CHIN YING MACHINERY SDN BHD", raw_id="111111A")
    c2, _ = resolve_or_create_customer(db_session, raw_name="CHIN YING RESOURCES SDN BHD", raw_id="222222B")
    assert c1 is not None and c2 is not None
    assert c1.id != c2.id


def test_link_same_company_proceed_and_company_merge_and_purity_customer_checks():
    """link_same_company_proceed binds both BRNs & resumes session; /subagents/companies/merge merges cleanly."""
    from app.models.tables import Subagent
    from app.services.ai_purity_audit_helpers import scan_customer_accounts_readonly
    from app.services.ai_verification_resolution_service import resolve_verification_finding

    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        admin = User(id=new_id(), email="admin-merge@risklocker.com", password_hash="x", role=Role.ADMIN.value, status="active", created_at=now, updated_at=now)
        auth_sess = AuthSession(id=new_id(), user_id=admin.id, token_hash="h-merge", last_activity_at=now, idle_expires_at=now + timedelta(hours=8), absolute_expires_at=now + timedelta(days=30))
        sub = Subagent(id=new_id(), name="Agent Sub", is_active=True)
        keeper = CustomerAccount(
            id=new_id(), entity_type="corporate", id_type="brn_old", id_number="200701029249",
            canonical_name="RAMACON ENGINEERING CONSTRUCTION SDN BHD", is_fleet=True,
        )
        dup = CustomerAccount(
            id=new_id(), entity_type="corporate", id_type="brn_old", id_number="787273M",
            old_brn="787273M", canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            is_fleet=True, subagent_id=sub.id, subagent_mode="assigned",
        )
        mis_1 = CustomerAccount(
            id=new_id(), entity_type="individual", id_type="nric", id_number="590788U",
            canonical_name="CASACITI SDN BHD",
        )
        batch = Batch(id=new_id(), owner_id=admin.id, name="B-link", status=RecordStatus.READY.value)
        db.add_all([admin, auth_sess, sub, keeper, dup, mis_1, batch])
        db.flush()

        # Purity audit customer scan catches misclassified 12-digit brn_old, nric ROC BRN, and near-duplicates
        run = AIPurityAuditRun(id=new_id(), mode="readonly_full", status="running")
        db.add(run)
        db.flush()
        _clean, created = scan_customer_accounts_readonly(
            db, customers=[keeper, dup, mis_1], seen_keys=set(), run_id=run.id
        )
        assert created >= 3

        # Merge endpoint dry_run + live merge
        tv_dup = TrackedVehicle(id=new_id(), vehicle_no="JKR100", customer_id=dup.id)
        db.add(tv_dup)
        db.flush()
        t_dup = InsuranceTenure(
            id=new_id(), vehicle_no="JKR100", tracked_vehicle_id=tv_dup.id,
            customer_id=dup.id, customer_name=dup.canonical_name,
            coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            expiry_month="2026-12", status="draft",
        )
        db.add(t_dup)
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(
            app_env="test", cors_origins=("http://localhost:3000",),
            session_cookie_name="risklocker_session", session_cookie_secure=False,
        )
        app.dependency_overrides[current_auth] = lambda: AuthContext(user=admin, session=auth_sess, raw_token="tok-merge")
        app.dependency_overrides[current_user] = lambda: admin
        client = TestClient(app)
        hdrs = {"Origin": "http://localhost:3000"}

        dry = client.post(
            "/api/subagents/companies/merge",
            headers=hdrs,
            json={"keeper_id": keeper.id, "duplicate_id": dup.id, "dry_run": True},
        )
        assert dry.status_code == 200, dry.text
        assert dry.json()["dry_run"] is True
        assert dry.json()["tenures_to_move"] == 1
        assert dry.json()["vehicles_to_move"] == 1
        assert dry.json()["warning_distinct_companies"] is False

        exec_resp = client.post(
            "/api/subagents/companies/merge",
            headers=hdrs,
            json={"keeper_id": keeper.id, "duplicate_id": dup.id, "dry_run": False},
        )
        assert exec_resp.status_code == 200, exec_resp.text
        assert db.get(CustomerAccount, dup.id) is None
        db.refresh(keeper)
        assert keeper.subagent_id == sub.id
        assert keeper.new_brn == "200701029249"
        assert keeper.old_brn == "787273M"
        db.refresh(t_dup)
        assert t_dup.customer_id == keeper.id

        # link_same_company_proceed resolves finding & resumes quarantined covernote session onto ledger
        uf = UploadedFile(
            id=new_id(), batch_id=batch.id, owner_id=admin.id,
            original_filename="20270301_VLT1234_CoverNote_ETIQA.pdf",
            content_type="application/pdf", storage_path="s/vlt.pdf", storage_status="available",
            storage_sha256=hashlib.sha256(b"vlt").hexdigest(), security_scan={"result": "clean"},
            size_bytes=100, status=RecordStatus.READY.value,
        )
        dr = QuotationDraft(
            id=new_id(), uploaded_file_id=uf.id, owner_id=admin.id, revision=1,
            fields={
                "vehicle_no": {"value": "VLT1234"},
                "customer_name": {"value": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD"},
                "ic_or_brn": {"value": "787273-M"},
                "cn_start": {"value": "2027-03-01"},
                "cn_end": {"value": "2028-02-29"},
            },
            scalar_decisions={}, warnings=[],
            display_options={"needs_ledger_assignment": True, "unassigned_reason": "ai_verification_hold"},
            status=RecordStatus.READY.value,
        )
        sess = QuotationSession(
            id=new_id(), owner_id=admin.id, uploaded_file_id=uf.id, draft_id=dr.id,
            document_type="covernote", status=RecordStatus.READY.value,
        )
        finding = AIVerificationFinding(
            id=new_id(),
            scope="upload_gate",
            status="open",
            severity="blocking",
            conflict_type="company_name_mismatch",
            session_id=sess.id,
            candidate_customer_id=keeper.id,
            summary="BRN / Company check hold",
            evidence_json={
                "pdf_customer_name": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
                "pdf_id_number": "787273-M",
                "pdf_old_brn": "787273-M",
                "db_id_number": "200701029249",
            },
        )
        db.add_all([uf, dr, sess, finding])
        db.commit()

        resolved_f = resolve_verification_finding(
            db,
            finding=finding,
            action="link_same_company_proceed",
            actor=admin,
        )
        db.commit()
        assert resolved_f.status == "resolved"
        db.refresh(sess)
        db.refresh(dr)
        assert sess.customer_id == keeper.id
        assert not (dr.display_options or {}).get("needs_ledger_assignment")
        assert sess.tenure_id is not None
        linked_t = db.get(InsuranceTenure, sess.tenure_id)
        assert linked_t is not None
        assert linked_t.covernote_session_id == sess.id
    finally:
        db.close()


def test_verification_gate_dual_brn_downgrade_fee_filter_and_resolution_fixes(monkeypatch):
    import app.services.ai_verification_gate_service as vgate
    from app.services.ai_verification_resolution_service import (
        allowed_resolution_actions,
        resolve_verification_finding,
    )

    # 1. allowed_resolution_actions hides link_same_company_proceed for distinct company/person names
    actions_distinct = allowed_resolution_actions(
        "company_name_mismatch",
        has_candidate=True,
        evidence={
            "pdf_value": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            "db_value": "A L DAKSHNAMOORTHY",
        },
    )
    assert "link_same_company_proceed" not in actions_distinct
    assert "use_pdf_identity" in actions_distinct
    assert "keep_existing_ledger" in actions_distinct

    actions_brn_pair = allowed_resolution_actions(
        "company_name_mismatch",
        has_candidate=True,
        evidence={
            "extracted_value": "1415950-X",
            "db_value": "202101015650",
        },
    )
    assert "link_same_company_proceed" in actions_brn_pair

    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        admin = User(
            id=new_id(), email="admin-gate2@risklocker.com", password_hash="x",
            role=Role.ADMIN.value, status="active", created_at=now, updated_at=now,
        )
        ram_keep = CustomerAccount(
            id=new_id(), entity_type="corporate", id_type="brn_new",
            id_number="200701029249", new_brn="200701029249",
            canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD", is_fleet=True,
        )
        ram_dup = CustomerAccount(
            id=new_id(), entity_type="corporate", id_type="brn_old",
            id_number="787273M", old_brn="787273M",
            canonical_name="RAMACON ENGINEERING CONSTRUCTION SDN BHD", is_fleet=True,
        )
        kejaya = CustomerAccount(
            id=new_id(), entity_type="corporate", id_type="brn_new",
            id_number="202101015650", new_brn="202101015650",
            canonical_name="KEJAYA TUNNEL SDN BHD", is_fleet=True,
        )
        daksh = CustomerAccount(
            id=new_id(), entity_type="individual", id_type="nric",
            id_number="800101145555", canonical_name="A L DAKSHNAMOORTHY",
        )
        batch = Batch(id=new_id(), owner_id=admin.id, name="B-gate2", status=RecordStatus.READY.value)
        db.add_all([admin, ram_keep, ram_dup, kejaya, daksh, batch])
        db.flush()

        # 2. Gemini false HOLD_CONFLICT on KEJAYA TUNNEL 1415950-X vs 202101015650 is downgraded to AUTO_UPGRADE_BRN
        monkeypatch.setattr(vgate, "verify_ssm_brn_pair_online", lambda **kwargs: {"confirmed": None, "official_name": "", "reason": ""})
        monkeypatch.setattr(
            vgate,
            "_call_gemini_verification_gate",
            lambda **kwargs: {
                "verdict": "HOLD_CONFLICT",
                "pdf_matches_extracted": False,
                "pdf_matches_db_entity": False,
                "findings": [
                    {
                        "conflict_type": "company_name_mismatch",
                        "severity": "blocking",
                        "field": "ic_or_brn",
                        "pdf_value": "1415950-X",
                        "extracted_value": "1415950-X",
                        "db_value": "202101015650",
                        "explanation": "Old BRN 1415950-X differs from New BRN 202101015650.",
                    },
                    {
                        "conflict_type": "pdf_value_mismatch",
                        "severity": "warning",
                        "field": "total_amount",
                        "pdf_value": "288.75",
                        "extracted_value": "388.75",
                        "db_value": "388.75",
                        "explanation": "Extracted total_amount (388.75) differs from PDF total_payable (288.75).",
                    },
                ],
                "reasoning": "BRN format difference and total payable difference.",
            },
        )
        gate_kejaya = run_multimodal_pre_ledger_verification(
            pdf_bytes=b"%PDF-1.4 dummy",
            source_filename="kejaya.pdf",
            extracted={
                "customer_name": "KEJAYA TUNNEL SDN BHD",
                "ic_or_brn": "1415950-X",
                "old_brn": "1415950-X",
                "motor_premium": "288.75",
                "roadtax": "90.00",
                "service_fee": "10.00",
                "total_amount": "388.75",
            },
            candidate_customers=[kejaya],
            allow_live_ai=True,
        )
        assert gate_kejaya.verdict != "HOLD_CONFLICT"
        assert [f for f in gate_kejaya.findings if f.severity == "blocking"] == []
        assert [f for f in gate_kejaya.findings if f.conflict_type == "pdf_value_mismatch"] == []

        # 3. Genuine distinct entity mismatch (RAMACON vs A L DAKSHNAMOORTHY) MUST STILL BLOCK
        monkeypatch.setattr(
            vgate,
            "_call_gemini_verification_gate",
            lambda **kwargs: {
                "verdict": "HOLD_CONFLICT",
                "pdf_matches_extracted": True,
                "pdf_matches_db_entity": False,
                "findings": [
                    {
                        "conflict_type": "company_name_mismatch",
                        "severity": "blocking",
                        "field": "customer_name",
                        "pdf_value": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
                        "extracted_value": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
                        "db_value": "A L DAKSHNAMOORTHY",
                        "explanation": "PDF customer RAMACON conflicts with existing ledger owner A L DAKSHNAMOORTHY.",
                    }
                ],
                "reasoning": "Distinct customer entity on ledger.",
            },
        )
        gate_distinct = run_multimodal_pre_ledger_verification(
            pdf_bytes=b"%PDF-1.4 dummy",
            source_filename="ramacon_conflict.pdf",
            extracted={
                "customer_name": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
                "ic_or_brn": "787273-M",
                "old_brn": "787273-M",
            },
            candidate_customers=[ram_keep, daksh],
            allow_live_ai=True,
        )
        assert gate_distinct.verdict == "HOLD_CONFLICT"
        assert any(f.severity == "blocking" and f.conflict_type == "company_name_mismatch" for f in gate_distinct.findings)

        # 4. link_same_company_proceed merges duplicate RAMACON account instead of raising 409 & closes duplicate findings
        dup_finding = AIVerificationFinding(
            id=new_id(),
            scope="historical_audit",
            status="open",
            severity="warning",
            conflict_type="duplicate_company_candidate",
            customer_id=ram_dup.id,
            candidate_customer_id=ram_keep.id,
            summary="Duplicate RAMACON rows.",
        )
        collision_finding = AIVerificationFinding(
            id=new_id(),
            scope="upload_gate",
            status="open",
            severity="blocking",
            conflict_type="brn_owner_collision",
            customer_id=ram_dup.id,
            candidate_customer_id=ram_keep.id,
            summary="RAMACON 787273-M vs 200701029249",
            evidence_json={
                "pdf_customer_name": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
                "pdf_old_brn": "787273-M",
                "db_id_number": "200701029249",
            },
        )
        db.add_all([dup_finding, collision_finding])
        db.commit()

        res_coll = resolve_verification_finding(
            db,
            finding=collision_finding,
            action="link_same_company_proceed",
            actor=admin,
        )
        db.commit()
        assert res_coll.status == "resolved"
        db.expire_all()
        assert db.get(CustomerAccount, ram_keep.id) is None
        kept = db.get(CustomerAccount, ram_dup.id)
        assert kept is not None
        assert kept.new_brn == "200701029249"
        assert kept.old_brn == "787273M"
        assert db.get(AIVerificationFinding, dup_finding.id).status == "resolved"
    finally:
        db.close()


def test_stmb_dual_brn_forward_only_promotion_and_merge():
    """Forward-only Dual-BRN extraction/linking promotes 12-digit New BRN and merges complementary duplicate rows."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        ram_old = CustomerAccount(
            id=new_id(),
            canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            id_number="787273M",
            id_type="brn_old",
            old_brn="787273M",
            entity_type="corporate",
            is_fleet=True,
        )
        ram_new = CustomerAccount(
            id=new_id(),
            canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN. BHD.",
            id_number="200701029249",
            id_type="brn_new",
            new_brn="200701029249",
            entity_type="corporate",
            is_fleet=True,
        )
        db.add_all([ram_old, ram_new])
        db.commit()

        # When STMB PDF provides Old + New BRN together, resolve_or_create_customer selects & merges into brn_new keeper
        resolved, _disc = resolve_or_create_customer(
            db,
            raw_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            raw_id="200701029249 (787273-M)",
            new_brn="200701029249",
            old_brn="787273-M",
        )
        db.commit()
        assert resolved is not None
        assert resolved.id == ram_new.id
        assert resolved.id_number == "200701029249"
        assert resolved.new_brn == "200701029249"
        assert resolved.old_brn == "787273M"
        assert db.get(CustomerAccount, ram_old.id) is None
    finally:
        db.close()


def test_assign_ledger_closes_prior_findings_and_backfills_valued_client_child():
    """POST /api/sessions/{id}/assign-ledger resolves stale findings for prior tenures and backfills child tenures."""
    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        admin = User(
            id=new_id(),
            email="assign-admin@risklocker.test",
            name="Assign Admin",
            password_hash="x",
            role="admin",
            status="active",
        )
        cust_a = CustomerAccount(
            id=new_id(),
            canonical_name="A L DAKSHNAMOORTHY",
            id_number="650101015555",
            id_type="nric",
        )
        cust_b = CustomerAccount(
            id=new_id(),
            canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            id_number="200701029249",
            id_type="brn_new",
            new_brn="200701029249",
        )
        veh_a = TrackedVehicle(id=new_id(), vehicle_no="JPR6818", customer_id=cust_a.id)
        veh_b = TrackedVehicle(id=new_id(), vehicle_no="BKJ3772", customer_id=cust_b.id)
        ten_a = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh_a.id,
            customer_id=cust_a.id,
            vehicle_no="JPR6818",
            customer_name=cust_a.canonical_name,
            coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            expiry_month="2026-12",
            stage="Quotations",
        )
        ten_b = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh_b.id,
            customer_id=cust_b.id,
            vehicle_no="BKJ3772",
            customer_name=cust_b.canonical_name,
            coverage_start_date=datetime(2026, 1, 23, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 1, 22, tzinfo=timezone.utc),
            expiry_month="2027-01",
            stage="Quotations",
        )
        child_b = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh_b.id,
            previous_tenure_id=ten_b.id,
            customer_id=None,
            vehicle_no="BKJ3772",
            customer_name="Valued Client",
            coverage_start_date=datetime(2027, 1, 23, tzinfo=timezone.utc),
            coverage_end_date=datetime(2028, 1, 22, tzinfo=timezone.utc),
            expiry_month="2028-01",
            stage="Prospecting",
        )
        batch = Batch(id=new_id(), owner_id=admin.id, name="Assign Batch")
        uf = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=admin.id,
            original_filename="20260123_BKJ3772_Covernote_STMB.pdf",
            content_type="application/pdf",
            size_bytes=100,
            storage_sha256="9" * 64,
            storage_path="uploads/bkj.pdf",
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uf.id,
            owner_id=admin.id,
            fields={"vehicle_no": {"value": "BKJ3772", "status": "ready"}, "customer_name": {"value": cust_b.canonical_name, "status": "ready"}},
            display_options={"ledger_plate_mismatch": {"extracted_plate": "BKJ3772", "ledger_plate": "JPR6818"}, "ai_verification_status": "hold"},
        )
        sess = QuotationSession(
            id=new_id(),
            owner_id=admin.id,
            uploaded_file_id=uf.id,
            draft_id=draft.id,
            tenure_id=ten_a.id,
            tracked_vehicle_id=veh_a.id,
            customer_id=cust_a.id,
            document_type="covernote",
            status="active",
        )
        stale_f = AIVerificationFinding(
            id=new_id(),
            scope="upload_gate",
            status="open",
            severity="blocking",
            conflict_type="company_name_mismatch",
            session_id=sess.id,
            tenure_id=ten_a.id,
            summary="BKJ3772 mismatch on JPR6818",
        )
        db.add_all([admin, cust_a, cust_b, veh_a, veh_b, ten_a, ten_b, child_b, batch, uf, draft, sess, stale_f])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: admin
        client = TestClient(app)

        resp = client.post(
            f"/api/sessions/{sess.id}/assign-ledger",
            json={"mode": "existing", "tenure_id": ten_b.id},
        )
        assert resp.status_code == 200, resp.text
        db.expire_all()

        resolved_f = db.get(AIVerificationFinding, stale_f.id)
        assert resolved_f.status == "resolved"
        assert resolved_f.resolution_action == "reassigned_ledger"

        updated_draft = db.get(QuotationDraft, draft.id)
        assert "ledger_plate_mismatch" not in (updated_draft.display_options or {})
        assert "ai_verification_status" not in (updated_draft.display_options or {})

        updated_child = db.get(InsuranceTenure, child_b.id)
        assert updated_child.customer_id == cust_b.id
        assert updated_child.customer_name == cust_b.canonical_name
    finally:
        db.close()


def test_historical_audit_ignores_sealed_year_over_year_owner_change():
    """Sealed Close - Win prior year (RAMACON) is not flagged when next-year renewal on same vehicle changed owner."""
    from app.services.workspace_value_verifier import verify_quotation_draft_values, verify_tenure_ledger_values

    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        ramacon = CustomerAccount(
            id=new_id(),
            canonical_name="RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            id_number="200701029249",
            id_type="brn_new",
        )
        top_ocean = CustomerAccount(
            id=new_id(),
            canonical_name="TOP OCEAN MARITIME SDN BHD",
            id_number="201401040709",
            id_type="brn_new",
        )
        veh = TrackedVehicle(id=new_id(), vehicle_no="BNQ1379", customer_id=top_ocean.id)
        ten_2026 = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=top_ocean.id,
            vehicle_no="BNQ1379",
            customer_name=ramacon.canonical_name,
            coverage_start_date=datetime(2026, 3, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 2, 28, tzinfo=timezone.utc),
            expiry_month="2027-02",
            stage="Close - Win",
        )
        ten_2027 = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            previous_tenure_id=ten_2026.id,
            customer_id=top_ocean.id,
            vehicle_no="BNQ1379",
            customer_name=top_ocean.canonical_name,
            coverage_start_date=datetime(2027, 3, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2028, 2, 29, tzinfo=timezone.utc),
            expiry_month="2028-02",
            stage="Quotations",
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=new_id(),
            owner_id=new_id(),
            fields={"customer_name": {"value": ramacon.canonical_name, "status": "ready"}},
        )
        sess = QuotationSession(
            id=new_id(),
            owner_id=draft.owner_id,
            uploaded_file_id=draft.uploaded_file_id,
            draft_id=draft.id,
            tenure_id=ten_2026.id,
            tracked_vehicle_id=veh.id,
            customer_id=top_ocean.id,
            document_type="covernote",
            status="active",
        )
        db.add_all([ramacon, top_ocean, veh, ten_2026, ten_2027, draft, sess])
        db.commit()

        d_res = verify_quotation_draft_values(
            db, draft=draft, session=sess, persist_findings=False, scope="historical_audit"
        )
        t_res = verify_tenure_ledger_values(
            db, tenure=ten_2026, persist_findings=False, scope="historical_audit"
        )
        assert not any(i["conflict_type"] == "company_name_mismatch" for i in d_res["issues"])
        assert not any(i["conflict_type"] == "company_name_mismatch" for i in t_res["issues"])
    finally:
        db.close()


def test_historical_audit_ignores_plate_in_vehicle_plate_history_and_migration_127_sql():
    """Drafts carrying an older plate recorded in VehiclePlateHistory skip plate_mismatch, and Migration 127 obeys subagent CHECK constraints."""
    from app.models.tables import VehiclePlateHistory
    from app.services.workspace_value_verifier import verify_quotation_draft_values

    SessionLocal = _make_sqlite_session()
    db = SessionLocal()
    try:
        cust = CustomerAccount(
            id=new_id(),
            canonical_name="PLATE HISTORY TRADING SDN BHD",
            id_number="201901009999",
            id_type="brn_new",
        )
        veh = TrackedVehicle(id=new_id(), vehicle_no="MALAYSIA2026", customer_id=cust.id)
        ten = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=cust.id,
            vehicle_no="MALAYSIA2026",
            customer_name=cust.canonical_name,
            coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
            expiry_month="2027-04",
            stage="Quotations",
        )
        hist = VehiclePlateHistory(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            plate_no="CT9",
            source_tenure_id=ten.id,
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=new_id(),
            owner_id=new_id(),
            fields={
                "customer_name": {"value": cust.canonical_name, "status": "ready"},
                "vehicle_no": {"value": "CT 9", "status": "ready"},
            },
        )
        sess = QuotationSession(
            id=new_id(),
            owner_id=draft.owner_id,
            uploaded_file_id=draft.uploaded_file_id,
            draft_id=draft.id,
            tenure_id=ten.id,
            tracked_vehicle_id=veh.id,
            customer_id=cust.id,
            status="active",
        )
        db.add_all([cust, veh, ten, hist, draft, sess])
        db.commit()

        res = verify_quotation_draft_values(
            db, draft=draft, session=sess, persist_findings=False, scope="historical_audit"
        )
        assert not any(i["conflict_type"] == "plate_mismatch" for i in res["issues"])
    finally:
        db.close()

    mig127 = Path("migrations/127_merge_duplicate_dual_brn_and_audit_cleanup.sql").read_text(encoding="utf-8")
    assert "'assigned'" not in mig127
    assert "WHEN v_dup.subagent_mode IN ('unassigned', 'subagent', 'individual')" in mig127
    assert "f.tenure_id IS NULL OR f.tenure_id <> s.tenure_id" in mig127
    assert "-- 6a." in mig127 and "-- 6b." in mig127


def test_verification_gate_suppresses_tpo_surcharge_internal_fees_and_dedupes_prefix():
    from app.services.ai_verification_gate_service import (
        _is_false_fee_adjusted_total_mismatch,
        _run_deterministic_checks,
    )

    tpo_extracted = {
        "coverage_type": "Third Party",
        "motor_premium": "474.50",
        "pdf_motor_premium": "374.50",
        "tpo_extra_premium": "100.00",
        "roadtax": "0.00",
        "service_fee": "0.00",
        "total_amount": "474.50",
    }
    assert (
        _is_false_fee_adjusted_total_mismatch(
            {
                "conflict_type": "pdf_value_mismatch",
                "field": "total_amount",
                "pdf_value": "374.50",
                "extracted_value": "474.50",
            },
            extracted=tpo_extracted,
        )
        is True
    )
    assert (
        _is_false_fee_adjusted_total_mismatch(
            {
                "conflict_type": "pdf_value_mismatch",
                "field": "motor_premium",
                "pdf_value": "374.50",
                "extracted_value": "474.50",
            },
            extracted=tpo_extracted,
        )
        is True
    )
    assert (
        _is_false_fee_adjusted_total_mismatch(
            {
                "conflict_type": "pdf_value_mismatch",
                "field": "total_amount",
                "pdf_value": "374.50",
                "extracted_value": "500.00",
            },
            extracted={**tpo_extracted, "motor_premium": "500.00", "total_amount": "500.00", "pdf_motor_premium": ""},
        )
        is False
    )

    assert (
        _is_false_fee_adjusted_total_mismatch(
            {"conflict_type": "pdf_value_mismatch", "field": "roadtax"},
            extracted=tpo_extracted,
        )
        is True
    )
    assert (
        _is_false_fee_adjusted_total_mismatch(
            {"conflict_type": "pdf_value_mismatch", "field": "roadtax, service_fee"},
            extracted=tpo_extracted,
        )
        is True
    )
    assert (
        _is_false_fee_adjusted_total_mismatch(
            {"conflict_type": "pdf_value_mismatch", "field": "service_tax", "pdf_value": "24.68", "extracted_value": "0.00"},
            extracted=tpo_extracted,
        )
        is False
    )

    det = _run_deterministic_checks(
        extracted={"customer_name": "TEST SDN BHD", "total_amount": "1077.00"},
        candidate_customers=[],
        matched_vehicle=None,
        target_tenure=None,
        target_tenure_customer=None,
        accounting_quarantine_reason="Accounting Proof Gate: Optional covers sum RM 641.25 != RM 591.25",
    )
    assert len(det) == 1
    assert det[0].summary == "Accounting Proof Gate: Optional covers sum RM 641.25 != RM 591.25"


