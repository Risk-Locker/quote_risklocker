"""Bounded extraction-worker dispatch and persistence behavior."""

from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.models.enums import AccountStatus, NotificationEventType, RecordStatus, Role
from app.models.tables import (
    Base,
    Batch,
    CustomerAccount,
    DraftSourceLineDecision,
    ExtractionBenefitLine,
    ExtractionRecord,
    InsuranceTenure,
    Job,
    Notification,
    QuotationDraft,
    Session,
    TrackedVehicle,
    UploadedFile,
    UploadRun,
    User,
    VehicleOwnership,
    new_id,
)
from app.workers.extraction_worker import JobProcessingError, process_extraction_job, run_one_job
from app.workers.render_worker import JobProcessingError as RenderJobProcessingError


NOW = datetime.now(timezone.utc)
PDF = b"%PDF-1.4 worker source"


def _objects():
    batch = Batch(id="batch-1", owner_id="owner-1", name="Upload", status=RecordStatus.PREPARING.value)
    uploaded = UploadedFile(
        id="file-1",
        batch_id=batch.id,
        owner_id="owner-1",
        original_filename="quote.pdf",
        content_type="application/pdf",
        storage_path="source/file-1.pdf",
        storage_status="available",
        storage_sha256=hashlib.sha256(PDF).hexdigest(),
        security_scan={"result": "clean"},
        size_bytes=len(PDF),
        status=RecordStatus.PREPARING.value,
    )
    draft = QuotationDraft(
        id="draft-1",
        uploaded_file_id=uploaded.id,
        owner_id="owner-1",
        revision=1,
        fields={},
        scalar_decisions={},
        warnings=[],
        status=RecordStatus.PREPARING.value,
    )
    session = Session(
        id="session-1",
        owner_id="owner-1",
        uploaded_file_id=uploaded.id,
        draft_id=draft.id,
        status="active",
    )
    job = Job(
        id="job-1",
        owner_id="owner-1",
        session_id=session.id,
        uploaded_file_id=uploaded.id,
        job_type="extract_pdf",
        idempotency_key="upload-1",
        state="processing",
        payload={"enhanced_reading": True},
        result={},
        safe_error={},
        progress=0,
        attempt=1,
        max_attempts=3,
        available_at=NOW,
        lease_owner="worker-1",
        lease_expires_at=NOW + timedelta(minutes=5),
    )
    return batch, uploaded, draft, session, job


class FakeDb:
    def __init__(self, objects):
        self.objects = {(type(item), item.id): item for item in objects}
        self.added = []
        self.commits = 0
        self.rollbacks = 0
        self.claimed = None

    def get(self, model, object_id):
        return self.objects.get((model, object_id))

    def scalar(self, _statement):
        return None

    def scalars(self, _statement):
        return SimpleNamespace(all=lambda: [])

    def add(self, item):
        self.added.append(item)

    def flush(self):
        return None

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def refresh(self, _item):
        return None


class Storage:
    def __init__(self, data=PDF):
        self.data = data
        self.downloaded = []

    def download_bytes(self, key):
        self.downloaded.append(key)
        return self.data


def extraction_result():
    return {
        "full_record": {
            "method_summary": ["native"],
            "raw_text": "PRIVATE CUSTOMER TEXT",
            "ocr_text": "",
            "page_text": [{"page": 1, "text": "PRIVATE CUSTOMER TEXT"}],
            "words": [],
            "blocks": [],
            "tables": [],
            "images": [],
            "regions": [],
            "candidates": {},
            "benefit_lines": [{"line_id": "line-1", "raw_label": "Towing"}],
            "company_resolution": {"company_id": "company-1", "status": "matched"},
            "warnings": [],
            "reading_quality": "check_needed",
        },
        "draft": {
            "status": RecordStatus.CHECK_NEEDED.value,
            "fields": {"insurance_company": {"value": "Nova Mutual", "status": "ready"}},
            "warnings": ["Review values"],
        },
    }


def test_successful_job_persists_initial_extraction_and_completes(tmp_path):
    batch, uploaded, draft, session, job = _objects()
    db = FakeDb([batch, uploaded, draft, session, job])
    seen = {}

    def extractor(path, **kwargs):
        assert path.is_relative_to((ROOT / ".qc-tmp").resolve())
        assert path.read_bytes() == PDF
        seen.update(kwargs)
        return extraction_result()

    process_extraction_job(
        db,
        SimpleNamespace(),
        job,
        worker_id="worker-1",
        storage=Storage(),
        extractor=extractor,
        context_loader=lambda _db: {
            "db_aliases": {"vehicle_no": ["registration"]},
            "db_brands": ["ORBIT"],
            "db_models": ["ZEPHYR"],
            "db_companies": [{"name": "Nova Mutual", "aliases": ["nova"]}],
        },
    )

    record = next(item for item in db.added if isinstance(item, ExtractionRecord))
    persisted_line = next(item for item in db.added if isinstance(item, ExtractionBenefitLine))
    persisted_decision = next(item for item in db.added if isinstance(item, DraftSourceLineDecision))
    assert record.benefit_lines[0]["line_id"] == "line-1"
    assert record.company_resolution["company_id"] == "company-1"
    assert persisted_line.line_id == "line-1"
    assert persisted_line.extraction_record_id == record.id
    assert persisted_decision.source_line_id == persisted_line.id
    assert persisted_decision.draft_id == draft.id
    assert persisted_decision.disposition == "unresolved"
    assert draft.company_id == "company-1"
    assert uploaded.insurance_company_id == "company-1"
    assert draft.fields["insurance_company"]["value"] == "Nova Mutual"
    assert draft.scalar_decisions["insurance_company"]["decision"] == "confirm"
    assert draft.fields["insurance_company"]["status"] == "ready"
    assert draft.revision == 1
    assert uploaded.status == RecordStatus.CHECK_NEEDED.value
    assert batch.status == RecordStatus.CHECK_NEEDED.value
    assert session.detected_company == "Nova Mutual"
    assert job.state == "completed"
    assert job.result.get("session_id") == "session-1"
    assert job.result.get("draft_id") == "draft-1"
    assert "PRIVATE CUSTOMER TEXT" not in str(job.result)
    assert seen["enhanced_reading"] is True
    assert seen["db_companies"][0]["name"] == "Nova Mutual"


def test_source_hash_mismatch_fails_before_extraction():
    batch, uploaded, draft, session, job = _objects()
    db = FakeDb([batch, uploaded, draft, session, job])

    with pytest.raises(JobProcessingError) as error:
        process_extraction_job(
            db,
            SimpleNamespace(),
            job,
            worker_id="worker-1",
            storage=Storage(b"tampered"),
            extractor=lambda *_args, **_kwargs: pytest.fail("must not extract"),
            context_loader=lambda _db: {},
        )

    assert error.value.code == "source_integrity_failed"
    assert "tampered" not in error.value.safe_message


def test_worker_dispatch_requeues_a_retryable_failure_without_leaking_exception(monkeypatch):
    batch, uploaded, draft, session, job = _objects()
    db = FakeDb([batch, uploaded, draft, session, job])

    monkeypatch.setattr("app.workers.extraction_worker.claim_next_job", lambda *_args, **_kwargs: job)
    monkeypatch.setattr(
        "app.workers.extraction_worker.process_extraction_job",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("PRIVATE CUSTOMER TEXT")),
    )

    result = run_one_job(db, SimpleNamespace(), worker_id="worker-1", storage=Storage())

    assert result is job
    assert job.state == "queued"
    assert job.safe_error["code"] == "processing_failed"
    assert "PRIVATE" not in job.safe_error["message"]


def test_worker_rejects_unknown_job_type_safely(monkeypatch):
    *objects, job = _objects()
    job.job_type = "unknown"
    db = FakeDb([*objects, job])
    monkeypatch.setattr("app.workers.extraction_worker.claim_next_job", lambda *_args, **_kwargs: job)

    run_one_job(db, SimpleNamespace(), worker_id="worker-1", storage=Storage())

    assert job.safe_error == {"code": "unsupported_job", "message": "This background task is not supported."}


def test_worker_dispatches_render_jobs_through_the_same_single_heavy_slot(monkeypatch):
    *objects, job = _objects()
    job.job_type = "render_pdf"
    db = FakeDb([*objects, job])
    called = {}
    monkeypatch.setattr("app.workers.extraction_worker.claim_next_job", lambda *_args, **_kwargs: job)
    monkeypatch.setattr(
        "app.workers.extraction_worker.process_render_job",
        lambda _db, _settings, selected, **kwargs: called.update(job=selected, worker_id=kwargs["worker_id"]),
    )

    assert run_one_job(db, SimpleNamespace(), worker_id="worker-1", storage=Storage()) is job
    assert called == {"job": job, "worker_id": "worker-1"}


def test_worker_preserves_safe_render_failure_code(monkeypatch):
    *objects, job = _objects()
    job.job_type = "render_pdf"
    db = FakeDb([*objects, job])
    monkeypatch.setattr("app.workers.extraction_worker.claim_next_job", lambda *_args, **_kwargs: job)
    monkeypatch.setattr(
        "app.workers.extraction_worker.process_render_job",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RenderJobProcessingError("renderer_unavailable", "Renderer unavailable.")),
    )
    run_one_job(db, SimpleNamespace(), worker_id="worker-1", storage=Storage())
    assert job.safe_error == {"code": "renderer_unavailable", "message": "Renderer unavailable."}


def _sqlite_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def test_sparse_pdf_auto_hydrates_customer_and_specs_from_chassis_match():
    engine, db = _sqlite_session()
    try:
        staff_id = new_id()
        cust = CustomerAccount(
            id=new_id(),
            canonical_name="MEGA HAULAGE SDN BHD",
            id_number="201901012345",
            entity_type="company",
            id_type="brn",
        )
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no="TWC811",
            is_provisional=False,
            chassis_no="SVBW195508",
            engine_no="ENG887766",
            car_brand="YORK",
            car_model="SEMI TRAILER",
            engine_cc="0",
            manufacture_year=2021,
            vehicle_type="Commercial Trailer",
            customer_id=cust.id,
        )
        own = VehicleOwnership(
            id=new_id(),
            vehicle_id=veh.id,
            customer_name=cust.canonical_name,
            customer_id=cust.id,
            is_current=True,
            sequence_order=1,
        )
        batch = Batch(id=new_id(), owner_id=staff_id, name="Upload", status=RecordStatus.PREPARING.value)
        uploaded = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=staff_id,
            original_filename="sparse_quote.pdf",
            content_type="application/pdf",
            storage_path="source/file-hyd.pdf",
            storage_status="available",
            storage_sha256=hashlib.sha256(PDF).hexdigest(),
            security_scan={"result": "clean"},
            size_bytes=len(PDF),
            status=RecordStatus.PREPARING.value,
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uploaded.id,
            owner_id=staff_id,
            revision=1,
            fields={},
            scalar_decisions={},
            warnings=[],
            status=RecordStatus.PREPARING.value,
        )
        session = Session(
            id=new_id(),
            owner_id=staff_id,
            uploaded_file_id=uploaded.id,
            draft_id=draft.id,
            status="active",
        )
        job = Job(
            id=new_id(),
            owner_id=staff_id,
            session_id=session.id,
            uploaded_file_id=uploaded.id,
            job_type="extract_pdf",
            idempotency_key="upload-hyd",
            state="processing",
            payload={"enhanced_reading": True},
            result={},
            safe_error={},
            progress=0,
            attempt=1,
            max_attempts=3,
            available_at=NOW,
            lease_owner="worker-1",
            lease_expires_at=NOW + timedelta(minutes=5),
        )
        db.add_all([cust, veh, own, batch, uploaded, draft, session, job])
        db.commit()

        # Sparse PDF has ONLY chassis_no (missing customer_name, vehicle_no, car_brand, car_model, ic_or_brn)
        sparse_result = {
            "full_record": {
                "method_summary": ["native"],
                "raw_text": "QUOTATION Chassis: SVBW-1955-08 Excess: RM 1500",
                "ocr_text": "",
                "page_text": [{"page": 1, "text": "QUOTATION Chassis: SVBW-1955-08"}],
                "words": [],
                "blocks": [],
                "tables": [],
                "images": [],
                "regions": [],
                "candidates": {},
                "benefit_lines": [],
                "company_resolution": {"company_id": None, "status": "matched"},
                "warnings": [],
                "reading_quality": "ready",
                "gemini_document_type": "quotation",
            },
            "draft": {
                "status": RecordStatus.READY.value,
                "fields": {
                    "insurance_company": {"value": "QBE", "status": "ready"},
                    "chassis_no": {"value": "SVBW-1955-08", "status": "ready"},
                },
                "warnings": [],
            },
        }

        process_extraction_job(
            db,
            SimpleNamespace(),
            job,
            worker_id="worker-1",
            storage=Storage(),
            extractor=lambda *_a, **_kw: sparse_result,
            context_loader=lambda _db: {"db_aliases": {}, "db_brands": [], "db_models": [], "db_companies": []},
        )

        db.refresh(session)
        db.refresh(draft)
        assert session.tracked_vehicle_id == veh.id
        assert session.customer_id == cust.id
        assert draft.fields["vehicle_no"]["value"] == "TWC811"
        assert draft.fields["vehicle_no"]["source"] == "vehicle_profile_autofill"
        assert draft.fields["customer_name"]["value"] == "MEGA HAULAGE SDN BHD"
        assert draft.fields["customer_name"]["source"] == "vehicle_profile_autofill"
        assert draft.fields["ic_or_brn"]["value"] == "201901012345"
        assert draft.fields["car_brand"]["value"] == "YORK"
        assert draft.fields["car_model"]["value"] == "SEMI TRAILER"
        assert draft.fields["engine_no"]["value"] == "ENG887766"
        assert job.state == "completed"
    finally:
        db.close()
        engine.dispose()


def test_covernote_seal_failure_uses_savepoint_and_preserves_extraction(monkeypatch):
    engine, db = _sqlite_session()
    try:
        staff_id = new_id()
        batch = Batch(id=new_id(), owner_id=staff_id, name="Upload", status=RecordStatus.PREPARING.value)
        uploaded = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=staff_id,
            original_filename="20260119_TWC811_CoverNote_QBE.pdf",
            content_type="application/pdf",
            storage_path="source/file-sp.pdf",
            storage_status="available",
            storage_sha256=hashlib.sha256(PDF).hexdigest(),
            security_scan={"result": "clean"},
            size_bytes=len(PDF),
            status=RecordStatus.PREPARING.value,
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uploaded.id,
            owner_id=staff_id,
            revision=1,
            fields={},
            scalar_decisions={},
            warnings=[],
            status=RecordStatus.PREPARING.value,
        )
        session = Session(
            id=new_id(),
            owner_id=staff_id,
            uploaded_file_id=uploaded.id,
            draft_id=draft.id,
            status="active",
        )
        job = Job(
            id=new_id(),
            owner_id=staff_id,
            session_id=session.id,
            uploaded_file_id=uploaded.id,
            job_type="extract_pdf",
            idempotency_key="upload-sp",
            state="processing",
            payload={"enhanced_reading": True},
            result={},
            safe_error={},
            progress=0,
            attempt=1,
            max_attempts=3,
            available_at=NOW,
            lease_owner="worker-1",
            lease_expires_at=NOW + timedelta(minutes=5),
        )
        db.add_all([batch, uploaded, draft, session, job])
        db.commit()

        from sqlalchemy.exc import IntegrityError
        import app.services.insurance_tenure_service as its

        def _boom_seal(*_a, **_kw):
            raise IntegrityError("UPDATE tracked_vehicles", {}, Exception("duplicate key"))

        monkeypatch.setattr(its, "seal_tenure_with_covernote", _boom_seal)

        cn_result = {
            "full_record": {
                "method_summary": ["native"],
                "raw_text": "COVER NOTE POLICY SCHEDULE TWC811",
                "ocr_text": "",
                "page_text": [{"page": 1, "text": "COVER NOTE TWC811"}],
                "words": [],
                "blocks": [],
                "tables": [],
                "images": [],
                "regions": [],
                "candidates": {},
                "benefit_lines": [],
                "company_resolution": {"company_id": None, "status": "matched"},
                "warnings": [],
                "reading_quality": "ready",
                "gemini_document_type": "covernote",
            },
            "draft": {
                "status": RecordStatus.READY.value,
                "fields": {
                    "insurance_company": {"value": "QBE", "status": "ready"},
                    "vehicle_no": {"value": "T/WC811", "status": "ready"},
                    "customer_name": {"value": "LOGISTICS B SDN BHD", "status": "ready"},
                },
                "warnings": [],
            },
        }

        process_extraction_job(
            db,
            SimpleNamespace(),
            job,
            worker_id="worker-1",
            storage=Storage(),
            extractor=lambda *_a, **_kw: cn_result,
            context_loader=lambda _db: {"db_aliases": {}, "db_brands": [], "db_models": [], "db_companies": []},
        )

        db.refresh(draft)
        db.refresh(job)
        assert job.state == "completed"
        assert draft.fields["vehicle_no"]["value"] == "T/WC811"
        assert "covernote_seal_warning" in (draft.display_options or {})
    finally:
        db.close()
        engine.dispose()


def test_deterministic_integrity_error_fails_fast_and_notifies_uploader_and_admins(monkeypatch):
    engine, db = _sqlite_session()
    try:
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy import select

        staff_user = User(
            id=new_id(),
            email="staff@risklocker.test",
            name="Staff User",
            password_hash="x",
            role=Role.STAFF.value,
            status=AccountStatus.ACTIVE.value,
        )
        admin_user = User(
            id=new_id(),
            email="admin@risklocker.test",
            name="Admin User",
            password_hash="x",
            role=Role.DEV.value,
            status=AccountStatus.ACTIVE.value,
        )
        run = UploadRun(
            id=new_id(),
            owner_id=staff_user.id,
            title="Comparison Upload",
            mode="comparison",
            status="active",
            is_test=False,
            total_files=1,
        )
        batch = Batch(id=new_id(), owner_id=staff_user.id, name="Upload", status=RecordStatus.PREPARING.value)
        uploaded = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=staff_user.id,
            original_filename="20260119_TWC811_CoverNote_QBE.pdf",
            content_type="application/pdf",
            storage_path="source/file-fail.pdf",
            storage_status="available",
            storage_sha256=hashlib.sha256(PDF).hexdigest(),
            security_scan={"result": "clean"},
            size_bytes=len(PDF),
            status=RecordStatus.PREPARING.value,
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uploaded.id,
            owner_id=staff_user.id,
            revision=1,
            fields={},
            scalar_decisions={},
            warnings=[],
            status=RecordStatus.PREPARING.value,
        )
        session = Session(
            id=new_id(),
            owner_id=staff_user.id,
            uploaded_file_id=uploaded.id,
            draft_id=draft.id,
            upload_run_id=run.id,
            status="active",
        )
        job = Job(
            id=new_id(),
            owner_id=staff_user.id,
            session_id=session.id,
            uploaded_file_id=uploaded.id,
            upload_run_id=run.id,
            job_type="extract_pdf",
            idempotency_key="upload-fail-1",
            state="processing",
            payload={"enhanced_reading": True},
            result={},
            safe_error={},
            progress=0,
            attempt=1,
            max_attempts=3,
            available_at=NOW,
            lease_owner="worker-1",
            lease_expires_at=NOW + timedelta(minutes=5),
        )
        db.add_all([staff_user, admin_user, run, batch, uploaded, draft, session, job])
        db.commit()

        monkeypatch.setattr("app.workers.extraction_worker.claim_next_job", lambda *_a, **_kw: job)
        monkeypatch.setattr(
            "app.workers.extraction_worker.process_extraction_job",
            lambda *_a, **_kw: (_ for _ in ()).throw(
                IntegrityError("UPDATE tracked_vehicles", {}, Exception("uq_tracked_vehicles_real_plate"))
            ),
        )

        run_one_job(db, SimpleNamespace(), worker_id="worker-1", storage=Storage())

        db.refresh(job)
        db.refresh(run)
        assert job.state == "failed"  # Must fail fast on attempt 1 without 3x retry loop
        assert (job.safe_error or {}).get("code") == "database_integrity_error"
        assert "will be retried" not in (job.safe_error or {}).get("message", "")
        assert run.status == "failed"

        notifs = list(
            db.scalars(
                select(Notification).where(
                    Notification.event_type == NotificationEventType.EXTRACTION_JOB_FAILED.value
                )
            ).all()
        )
        assert {n.recipient_id for n in notifs} == {staff_user.id, admin_user.id}
        assert all("20260119_TWC811_CoverNote_QBE.pdf" in n.title for n in notifs)
    finally:
        db.close()
        engine.dispose()


def test_in_tenure_upload_does_not_hit_unbound_local_for_plate_validation():
    engine, db = _sqlite_session()
    try:
        owner_id = new_id()
        cust = CustomerAccount(
            id=new_id(),
            canonical_name="ACME LOGISTICS SDN BHD",
            id_number="202001012345",
        )
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no="TWC811",
            customer_id=cust.id,
            car_brand="ISUZU",
            car_model="NPR71",
            manufacture_year=2022,
            vehicle_type="Lorry",
        )
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            customer_id=cust.id,
            vehicle_no="TWC811",
            customer_name="ACME LOGISTICS SDN BHD",
            coverage_start_date=NOW,
            coverage_end_date=NOW + timedelta(days=364),
            expiry_month=(NOW + timedelta(days=364)).strftime("%Y-%m"),
            status="draft",
        )
        batch = Batch(id=new_id(), owner_id=owner_id, name="Upload", status=RecordStatus.PREPARING.value)
        uploaded = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=owner_id,
            original_filename="20260119_TWC811_Quotation_QBE.pdf",
            content_type="application/pdf",
            storage_path="source/file-tenure.pdf",
            storage_status="available",
            storage_sha256=hashlib.sha256(PDF).hexdigest(),
            security_scan={"result": "clean"},
            size_bytes=len(PDF),
            status=RecordStatus.PREPARING.value,
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uploaded.id,
            owner_id=owner_id,
            revision=1,
            fields={},
            scalar_decisions={},
            warnings=[],
            status=RecordStatus.PREPARING.value,
        )
        session = Session(
            id=new_id(),
            owner_id=owner_id,
            uploaded_file_id=uploaded.id,
            draft_id=draft.id,
            tenure_id=tenure.id,
            status="active",
        )
        job = Job(
            id=new_id(),
            owner_id=owner_id,
            session_id=session.id,
            uploaded_file_id=uploaded.id,
            job_type="extract_pdf",
            idempotency_key="upload-in-tenure-1",
            state="processing",
            payload={"enhanced_reading": True, "tenure_id": tenure.id},
            result={},
            safe_error={},
            progress=0,
            attempt=1,
            max_attempts=3,
            available_at=NOW,
            lease_owner="worker-1",
            lease_expires_at=NOW + timedelta(minutes=5),
        )
        db.add_all([cust, veh, tenure, batch, uploaded, draft, session, job])
        db.commit()

        quote_result = {
            "full_record": {
                "method_summary": ["native"],
                "raw_text": "MOTOR QUOTATION TWC811 QBE",
                "ocr_text": "",
                "page_text": [{"page": 1, "text": "MOTOR QUOTATION TWC811 QBE"}],
                "words": [],
                "blocks": [],
                "tables": [],
                "images": [],
                "regions": [],
                "candidates": {},
                "benefit_lines": [],
                "company_resolution": {"company_id": None, "status": "matched"},
                "warnings": [],
                "reading_quality": "ready",
            },
            "draft": {
                "status": RecordStatus.READY.value,
                "fields": {
                    "insurance_company": {"value": "QBE", "status": "ready"},
                    "premium": {"value": "1250.00", "status": "ready"},
                },
                "warnings": [],
            },
        }

        process_extraction_job(
            db,
            SimpleNamespace(),
            job,
            worker_id="worker-1",
            storage=Storage(),
            extractor=lambda *_a, **_kw: quote_result,
            context_loader=lambda _db: {"db_aliases": {}, "db_brands": [], "db_models": [], "db_companies": []},
        )

        db.refresh(job)
        db.refresh(draft)
        assert job.state == "completed"
        assert draft.fields["vehicle_no"]["value"] == "TWC811"
    finally:
        db.close()
        engine.dispose()


def test_unplated_chassis_and_engine_fallback_ignores_ct9_filename():
    engine, db = _sqlite_session()
    try:
        owner_id = new_id()
        db.add(User(id=owner_id, email="u2@example.com", password_hash="x", name="U2", role=Role.STAFF.value))
        batch = Batch(id=new_id(), owner_id=owner_id, name="B", status=RecordStatus.PREPARING.value)
        db.add(batch)
        db.flush()

        def _run_unplated(filename: str, extra_fields: dict) -> tuple[QuotationDraft, Session]:
            uf = UploadedFile(
                id=new_id(), batch_id=batch.id, owner_id=owner_id,
                original_filename=filename, content_type="application/pdf",
                storage_path=f"s/{filename}", storage_status="available",
                storage_sha256=hashlib.sha256(PDF).hexdigest(),
                security_scan={"result": "clean"}, size_bytes=len(PDF),
                status=RecordStatus.PREPARING.value,
            )
            dr = QuotationDraft(id=new_id(), uploaded_file_id=uf.id, owner_id=owner_id, revision=1, fields={}, scalar_decisions={}, warnings=[], status=RecordStatus.PREPARING.value)
            db.add_all([uf, dr])
            db.flush()
            ss = Session(id=new_id(), owner_id=owner_id, uploaded_file_id=uf.id, draft_id=dr.id, status="active")
            jb = Job(
                id=new_id(), owner_id=owner_id, session_id=ss.id, uploaded_file_id=uf.id,
                job_type="extract_pdf", idempotency_key=f"k-{new_id()[:8]}", state="processing",
                payload={"enhanced_reading": True}, result={}, safe_error={}, progress=0, attempt=1,
                max_attempts=3, available_at=NOW, lease_owner="w1", lease_expires_at=NOW + timedelta(minutes=5),
            )
            db.add_all([ss, jb])
            db.commit()
            res = {
                "full_record": {
                    "method_summary": ["native"], "raw_text": "MOTOR QUOTATION QBE", "ocr_text": "",
                    "page_text": [{"page": 1, "text": "MOTOR QUOTATION QBE"}], "words": [], "blocks": [],
                    "tables": [], "images": [], "regions": [], "candidates": {}, "benefit_lines": [],
                    "company_resolution": {"company_id": None, "status": "matched"}, "warnings": [], "reading_quality": "ready",
                },
                "draft": {"status": RecordStatus.READY.value, "fields": extra_fields, "warnings": []},
            }
            process_extraction_job(
                db, SimpleNamespace(), jb, worker_id="w1", storage=Storage(),
                extractor=lambda *_a, **_kw: res,
                context_loader=lambda _db: {"db_aliases": {}, "db_brands": [], "db_models": [], "db_companies": []},
            )
            db.refresh(dr)
            db.refresh(ss)
            return dr, ss

        dr_ch, _ = _run_unplated(
            "CT9_New_Car.pdf",
            {
                "insurance_company": {"value": "QBE", "status": "ready"},
                "chassis_no": {"value": "PM123456789012345", "status": "ready"},
            },
        )
        assert dr_ch.fields["vehicle_no"]["value"] == "N/A"
        assert dr_ch.fields["chassis_no"]["value"] == "PM123456789012345"

        dr_eng, _ = _run_unplated(
            "V2_EngineOnly.pdf",
            {
                "insurance_company": {"value": "QBE", "status": "ready"},
                "engine_no": {"value": "ENG987654321", "status": "ready"},
            },
        )
        assert dr_eng.fields["vehicle_no"]["value"] == "N/A"
        assert dr_eng.fields["engine_no"]["value"] == "ENG987654321"
    finally:
        db.close()
        engine.dispose()


def test_standalone_ref_0_ledger_quarantine_and_multi_tenure_disambiguation():
    from app.extraction.referred_case import resolve_referred_case_tenure_match

    engine, db = _sqlite_session()
    try:
        owner_id = new_id()
        db.add(User(id=owner_id, email="u3@example.com", password_hash="x", name="U3", role=Role.STAFF.value))
        batch = Batch(id=new_id(), owner_id=owner_id, name="B", status=RecordStatus.PREPARING.value)
        db.add(batch)
        db.flush()

        uf = UploadedFile(
            id=new_id(), batch_id=batch.id, owner_id=owner_id,
            original_filename="20261201_NOEXIST99_Ref_QBE.pdf", content_type="application/pdf",
            storage_path="s/ref0.pdf", storage_status="available",
            storage_sha256=hashlib.sha256(PDF).hexdigest(),
            security_scan={"result": "clean"}, size_bytes=len(PDF), status=RecordStatus.PREPARING.value,
        )
        dr = QuotationDraft(id=new_id(), uploaded_file_id=uf.id, owner_id=owner_id, revision=1, fields={}, scalar_decisions={}, warnings=[], status=RecordStatus.PREPARING.value)
        db.add_all([uf, dr])
        db.flush()
        ss = Session(id=new_id(), owner_id=owner_id, uploaded_file_id=uf.id, draft_id=dr.id, status="active")
        jb = Job(
            id=new_id(), owner_id=owner_id, session_id=ss.id, uploaded_file_id=uf.id,
            job_type="extract_pdf", idempotency_key="ref-0-test", state="processing",
            payload={"enhanced_reading": True, "document_mode": "ref"}, result={}, safe_error={},
            progress=0, attempt=1, max_attempts=3, available_at=NOW, lease_owner="w1",
            lease_expires_at=NOW + timedelta(minutes=5),
        )
        db.add_all([ss, jb])
        db.commit()

        ref_res = {
            "full_record": {
                "method_summary": ["vision"], "raw_text": "SUM INSURED RM 50000", "ocr_text": "",
                "page_text": [{"page": 1, "text": "SUM INSURED RM 50000"}], "words": [], "blocks": [],
                "tables": [], "images": [], "regions": [], "candidates": {}, "benefit_lines": [],
                "company_resolution": {"company_id": None, "status": "matched"}, "warnings": [], "reading_quality": "ready",
            },
            "draft": {
                "status": RecordStatus.READY.value,
                "fields": {"insurance_company": {"value": "QBE", "status": "ready"}, "vehicle_no": {"value": "NOEXIST99", "status": "ready"}},
                "warnings": [],
            },
        }
        process_extraction_job(
            db, SimpleNamespace(), jb, worker_id="w1", storage=Storage(),
            extractor=lambda *_a, **_kw: ref_res,
            context_loader=lambda _db: {"db_aliases": {}, "db_brands": [], "db_models": [], "db_companies": []},
        )
        db.refresh(ss)
        db.refresh(dr)
        assert ss.tenure_id is None
        assert db.query(TrackedVehicle).count() == 0  # Zero orphan vehicles!
        assert (dr.display_options or {}).get("unassigned_reason") == "ref_no_matching_ledger"

        # Multi-tenure vehicle returns ref_multiple_tenures + all candidate IDs
        cust = CustomerAccount(id=new_id(), canonical_name="MULTI TENURE OWNER", id_number="910101011234", id_type="NRIC")
        veh = TrackedVehicle(id=new_id(), vehicle_no="MULTI88", car_model="Honda City")
        db.add_all([cust, veh])
        db.flush()
        t1 = InsuranceTenure(id=new_id(), tracked_vehicle_id=veh.id, customer_id=cust.id, vehicle_no="MULTI88", customer_name="MULTI TENURE OWNER", coverage_start_date=NOW, coverage_end_date=NOW + timedelta(days=364), expiry_month="2026-12", status="draft")
        t2 = InsuranceTenure(id=new_id(), tracked_vehicle_id=veh.id, customer_id=cust.id, vehicle_no="MULTI88", customer_name="MULTI TENURE OWNER", coverage_start_date=NOW + timedelta(days=365), coverage_end_date=NOW + timedelta(days=729), expiry_month="2027-12", status="draft")
        db.add_all([t1, t2])
        db.commit()

        disambig = resolve_referred_case_tenure_match(db, tracked_vehicle_id=veh.id, vehicle_no="MULTI88")
        assert disambig["matched_tenure"] is None
        assert disambig["reason"] == "ref_multiple_tenures"
        assert set(disambig["candidate_tenure_ids"]) == {t1.id, t2.id}
    finally:
        db.close()
        engine.dispose()


def test_upsert_auto_selection_handles_existing_removed_selection_key():
    from app.models.tables import DraftBenefitSelection
    from app.services.catalog_review_service import _upsert_auto_selection

    engine, db = _sqlite_session()
    try:
        owner_id = new_id()
        db.add(User(id=owner_id, email="u4@example.com", password_hash="x", name="U4", role=Role.STAFF.value))
        batch = Batch(id=new_id(), owner_id=owner_id, name="B", status=RecordStatus.PREPARING.value)
        db.add(batch)
        db.flush()
        uf = UploadedFile(
            id=new_id(), batch_id=batch.id, owner_id=owner_id,
            original_filename="q.pdf", content_type="application/pdf",
            storage_path="s/q.pdf", storage_status="available",
            storage_sha256=hashlib.sha256(b"q").hexdigest(),
            security_scan={"result": "clean"}, size_bytes=100, status=RecordStatus.READY.value,
        )
        dr = QuotationDraft(id=new_id(), uploaded_file_id=uf.id, owner_id=owner_id, revision=1, fields={}, scalar_decisions={}, warnings=[], status=RecordStatus.READY.value)
        db.add_all([uf, dr])
        db.flush()
        existing = DraftBenefitSelection(
            id=new_id(), draft_id=dr.id, selection_key="windscreen", label_override="Windscreen",
            item_kind="offering", state="removed", cost_status="foc", selected_by=owner_id, sort_order=1,
        )
        db.add(existing)
        db.commit()

        upserted = _upsert_auto_selection(
            db,
            [existing],
            draft_id=dr.id,
            selection_key="windscreen",
            catalog_offering_id=None,
            concept_id=None,
            source_line_id=None,
            item_kind="offering",
            cost_status="paid",
            label_override="Windscreen Coverage",
            typed_value_override={"type": "money", "amount": 1000},
            bundle_tier_id=None,
            evidence_snapshot={},
            sort_order=1,
            selected_by=owner_id,
            price={"amount": 150, "currency": "MYR"},
        )
        db.commit()
        assert upserted.id == existing.id
        assert upserted.state == "current"
        assert upserted.cost_status == "paid"
        assert db.query(DraftBenefitSelection).filter(DraftBenefitSelection.draft_id == dr.id).count() == 1
    finally:
        db.close()
        engine.dispose()


def test_referred_case_requires_date_and_draft_sync_guards_pending_and_assign_seals_covernote():
    from decimal import Decimal
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.api import routes
    from app.api.deps import current_user, settings_dep
    from app.core.errors import register_error_handlers
    from app.db.session import get_db
    from app.extraction.referred_case import resolve_referred_case_tenure_match
    from app.models.tables import Base
    from app.services.tenure_identity_sync_service import _update_single_draft_fields

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        owner = User(id=new_id(), email="u5@example.com", password_hash="x", name="U5", role=Role.STAFF.value, status="active")
        cust = CustomerAccount(
            id=new_id(),
            entity_type="individual",
            id_type="nric",
            id_number="PENDING-TEST0001",
            canonical_name="CHEONG SEK MUN",
        )
        veh = TrackedVehicle(id=new_id(), vehicle_no="JTS3448", customer_id=cust.id)
        t_open = InsuranceTenure(
            id=new_id(),
            vehicle_no="JTS3448",
            tracked_vehicle_id=veh.id,
            customer_id=cust.id,
            customer_name="CHEONG SEK MUN",
            coverage_start_date=datetime(2025, 12, 23, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 12, 22, tzinfo=timezone.utc),
            expiry_month="2026-12",
            status="draft",
        )
        batch = Batch(id=new_id(), owner_id=owner.id, name="B5", status=RecordStatus.READY.value)
        db.add_all([owner, cust, veh, t_open, batch])
        db.flush()

        # 1. Ref PDF without filename/coverage date quarantines with ref_missing_date
        ref_res = resolve_referred_case_tenure_match(
            db, tracked_vehicle_id=veh.id, vehicle_no="JTS3448", filename_date=None
        )
        assert ref_res["matched_tenure"] is None
        assert ref_res["reason"] == "ref_missing_date"

        # 2. _update_single_draft_fields refuses to overwrite real IC with PENDING-* placeholder
        fields = {
            "vehicle_no": {"value": "JTS3448"},
            "ic_or_brn": {"value": "541130015107"},
        }
        changed = _update_single_draft_fields(
            fields,
            tenure=t_open,
            cust=cust,
            tv=veh,
            vehicle_type=None,
            powertrain=None,
            dt_start=t_open.coverage_start_date,
            dt_end=t_open.coverage_end_date,
            eff_rt=Decimal("90.00"),
            eff_rf=Decimal("50.00"),
        )
        assert fields["ic_or_brn"]["value"] == "541130015107"
        assert changed is not None

        # 3. assign_session_ledger on unassigned Cover Note preserves cn_start/cn_end and seals tenure
        uf_cn = UploadedFile(
            id=new_id(), batch_id=batch.id, owner_id=owner.id,
            original_filename="20270201_WAA8822_CoverNote_STMB.pdf",
            content_type="application/pdf", storage_path="s/cn.pdf", storage_status="available",
            storage_sha256=hashlib.sha256(b"cn").hexdigest(),
            security_scan={"result": "clean"}, size_bytes=120, status=RecordStatus.READY.value,
        )
        from app.models.tables import Session as SessionModel
        dr_cn = QuotationDraft(
            id=new_id(), uploaded_file_id=uf_cn.id, owner_id=owner.id, revision=1,
            fields={
                "vehicle_no": {"value": "WAA8822"},
                "customer_name": {"value": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD"},
                "period_of_insurance": {"value": "01/02/2027 - 31/01/2028"},
                "cn_start": {"value": "2027-02-01"},
                "cn_end": {"value": "2028-01-31"},
                "policy_number": {"value": "POL-CN-999"},
            },
            scalar_decisions={}, warnings=[], display_options={"needs_ledger_assignment": True}, status=RecordStatus.READY.value,
        )
        sess_cn = SessionModel(
            id=new_id(), owner_id=owner.id, uploaded_file_id=uf_cn.id, draft_id=dr_cn.id,
            document_type="covernote", status=RecordStatus.READY.value,
            coverage_start_date=datetime(2027, 2, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2028, 1, 31, tzinfo=timezone.utc),
        )
        db.add_all([uf_cn, dr_cn, sess_cn])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: owner
        app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(
            app_env="test", cors_origins=("http://localhost:3000",),
            session_cookie_name="risklocker_session", session_cookie_secure=False,
        )
        client = TestClient(app)
        resp = client.post(
            f"/api/sessions/{sess_cn.id}/assign-ledger",
            headers={"Origin": "http://localhost:3000"},
            json={
                "mode": "create",
                "vehicle_no": "WAA8822",
                "customer_name": "RAMACON ENGINEERING & CONSTRUCTION SDN BHD",
            },
        )
        assert resp.status_code == 200, resp.text
        db.refresh(sess_cn)
        created_tenure = db.get(InsuranceTenure, sess_cn.tenure_id)
        assert created_tenure is not None
        assert created_tenure.covernote_session_id == sess_cn.id
        assert created_tenure.coverage_start_date.date().isoformat() == "2027-02-01"
        assert created_tenure.coverage_end_date.date().isoformat() == "2028-01-31"
    finally:
        db.close()
        engine.dispose()
