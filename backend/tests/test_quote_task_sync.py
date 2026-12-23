"""Domain tests for unified To Quote task sync, suggested-slot skip, Trash restore, and 7-point cleanup."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError
from app.models.tables import (
    AIVerificationFinding,
    AuditEvent,
    Batch,
    BenefitCatalog,
    BenefitCatalogRevision,
    BenefitConcept,
    BenefitProfile,
    CatalogOffering,
    ClientRecord,
    CompanyBenefitBundle,
    CompanyBenefitBundleEffect,
    CompanyBenefitCondition,
    CompanyBenefitProfile,
    CorrectionMemory,
    CustomerAccount,
    DraftBenefitSelection,
    DraftSourceLineDecision,
    ExtractionBenefitLine,
    ExtractionRecord,
    GeneratedPdfVersion,
    InsuranceCompany,
    InsuranceTenure,
    InsurerStaffAssignment,
    Job,
    QuotationActivity,
    QuotationDraft,
    QuoteSpecialAccountRule,
    QuoteTaskTemplate,
    QuoteTemplateWindow,
    RenderSnapshot,
    Session as SessionModel,
    Subagent,
    TenureComparisonEntry,
    TenureQuoteTask,
    TrackedVehicle,
    TrashRecord,
    UploadedFile,
    User,
    UserPortalRole,
    VehicleOwnership,
    VehiclePlateHistory,
    WorkspaceChangeLog,
)
from app.services.insurance_tenure_service import unseal_tenure_covernote
from app.services.marketing_comparison_service import delete_comparison_entry
from app.services.quote_task_service import (
    delete_tenure_quote_task,
    reconcile_tenure_after_quote_change,
    resolve_quote_tasks_for_tenures_batch,
    upsert_tenure_quote_task,
)
from app.services.review_service import move_to_trash, restore_from_trash
from app.services.trash_service import hard_delete_session_graph


class _DummySettings:
    trash_retention_days = 30


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base_tables = [
        User.__table__,
        UserPortalRole.__table__,
        AuditEvent.__table__,
        Subagent.__table__,
        CustomerAccount.__table__,
        InsuranceCompany.__table__,
        BenefitProfile.__table__,
        BenefitConcept.__table__,
        BenefitCatalog.__table__,
        BenefitCatalogRevision.__table__,
        CatalogOffering.__table__,
        CompanyBenefitCondition.__table__,
        CompanyBenefitBundle.__table__,
        CompanyBenefitBundleEffect.__table__,
        TrackedVehicle.__table__,
        VehiclePlateHistory.__table__,
        VehicleOwnership.__table__,
        InsuranceTenure.__table__,
        AIVerificationFinding.__table__,
        InsurerStaffAssignment.__table__,
        QuoteTemplateWindow.__table__,
        QuoteTaskTemplate.__table__,
        QuoteSpecialAccountRule.__table__,
        Batch.__table__,
        UploadedFile.__table__,
        ExtractionRecord.__table__,
        ExtractionBenefitLine.__table__,
        QuotationDraft.__table__,
        DraftBenefitSelection.__table__,
        DraftSourceLineDecision.__table__,
        RenderSnapshot.__table__,
        GeneratedPdfVersion.__table__,
        CorrectionMemory.__table__,
        ClientRecord.__table__,
        SessionModel.__table__,
        Job.__table__,
        QuotationActivity.__table__,
        TenureComparisonEntry.__table__,
        TenureQuoteTask.__table__,
        TrashRecord.__table__,
        WorkspaceChangeLog.__table__,
    ]
    from app.models.tables import Base

    Base.metadata.create_all(engine, tables=Base_tables)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _mk_user(db: Session, name: str = "Nina", role: str = "staff") -> User:
    u = User(
        id=str(uuid.uuid4()),
        name=name,
        email=f"{name.lower()}-{uuid.uuid4().hex[:6]}@risklocker.com",
        password_hash="x",
        role=role,
        status="active",
    )
    db.add(u)
    db.flush()
    return u


def _mk_company(db: Session, name: str, slug: str) -> InsuranceCompany:
    c = InsuranceCompany(
        id=str(uuid.uuid4()),
        name=name,
        slug=slug,
        status="active",
    )
    db.add(c)
    db.flush()
    return c


def _mk_tenure(
    db: Session,
    *,
    plate: str = "JQX4678",
    start: date = date(2026, 10, 3),
    end: date = date(2027, 10, 2),
    stage: str = "Quotations",
    status: str = "draft",
) -> InsuranceTenure:
    veh = TrackedVehicle(
        id=str(uuid.uuid4()),
        vehicle_no=plate,
        vehicle_type="Car",
    )
    db.add(veh)
    db.flush()
    t = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        vehicle_no=plate,
        customer_name="Test Customer Sdn Bhd",
        coverage_start_date=start,
        coverage_end_date=end,
        expiry_month="2027-10",
        stage=stage,
        status=status,
    )
    db.add(t)
    db.flush()
    return t


def _mk_quote_bundle(
    db: Session,
    *,
    user: User,
    tenure: InsuranceTenure,
    company: InsuranceCompany,
    total_payable: Decimal = Decimal("1500.00"),
    document_type: str = "quotation",
    checked_at: datetime | None = None,
    with_comparison_entry: bool = True,
) -> tuple[UploadedFile, QuotationDraft, SessionModel, TenureComparisonEntry | None]:
    batch = Batch(id=str(uuid.uuid4()), owner_id=user.id, name="Test Batch")
    db.add(batch)
    db.flush()

    uf = UploadedFile(
        id=str(uuid.uuid4()),
        batch_id=batch.id,
        owner_id=user.id,
        original_filename=f"{company.slug}.pdf",
        content_type="application/pdf",
        storage_path=f"uploads/{uuid.uuid4().hex}.pdf",
        status="ready",
    )
    db.add(uf)
    db.flush()

    draft = QuotationDraft(
        id=str(uuid.uuid4()),
        uploaded_file_id=uf.id,
        owner_id=user.id,
        company_id=company.id,
        status="ready",
        fields={"vehicle_no": {"value": tenure.vehicle_no}, "total_payable": {"value": str(total_payable)}},
    )
    db.add(draft)
    db.flush()

    sess = SessionModel(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        uploaded_file_id=uf.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        is_tenure_active=True,
        detected_company=company.name,
        document_type=document_type,
        status="ready",
        checked_at=checked_at,
        checked_by_id=user.id if checked_at else None,
        created_at=datetime.now(timezone.utc),
    )
    db.add(sess)
    db.flush()

    entry = None
    if with_comparison_entry:
        entry = TenureComparisonEntry(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            session_id=sess.id,
            company_id=company.id,
            company_name=company.name,
            total_payable=total_payable,
            sum_insured=Decimal("50000.00"),
            is_hidden=False,
        )
        db.add(entry)
        db.flush()

    return uf, draft, sess, entry


def test_skip_suggested_placeholder_persists_and_suppresses(db_session: Session) -> None:
    """Test 1 (Fix A): Skipping a suggested placeholder via POST or DELETE persists skipped status."""
    user = _mk_user(db_session, "Nina")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    stmb = _mk_company(db_session, "Syarikat Takaful Malaysia Am Berhad", "takaful-malaysia")
    liberty = _mk_company(db_session, "Liberty General Insurance Berhad", "liberty")
    # Tenure outside any active template window -> empty tenure gets suggested_tasks
    tenure = _mk_tenure(db_session, start=date(2028, 1, 1), end=date(2028, 12, 31), stage="Prospecting")
    db_session.commit()

    before = resolve_quote_tasks_for_tenures_batch(db_session, [tenure])[tenure.id]
    sug_cids = {t["company_id"] for t in before["suggested_tasks"]}
    assert etiqa.id in sug_cids
    assert stmb.id in sug_cids
    assert liberty.id in sug_cids

    # Skip Etiqa via DELETE path
    delete_tenure_quote_task(db_session, tenure, etiqa.id, user=user, settings=_DummySettings())
    # Skip STMB via POST/upsert status='skipped' path
    upsert_tenure_quote_task(db_session, tenure, stmb.id, status="skipped", user=user)

    db_session.expire_all()
    after = resolve_quote_tasks_for_tenures_batch(db_session, [db_session.get(InsuranceTenure, tenure.id)])[tenure.id]
    after_sug_cids = {t["company_id"] for t in after["suggested_tasks"]}
    assert etiqa.id not in after_sug_cids
    assert stmb.id not in after_sug_cids
    assert liberty.id in after_sug_cids

    logs = list(
        db_session.scalars(
            select(WorkspaceChangeLog).where(WorkspaceChangeLog.tenure_id == tenure.id)
        ).all()
    )
    assert sum(1 for l in logs if l.field_key == "quote_slot_skipped") == 2


def test_ledger_remove_uploaded_quote_syncs_all_tables(db_session: Session) -> None:
    """Test 2 (Fix B): Removing an uploaded/checked insurer from To Quote syncs Trash, Comparison, Stage, Change Log."""
    user = _mk_user(db_session, "Nina")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    stmb = _mk_company(db_session, "Syarikat Takaful Malaysia Am Berhad", "takaful-malaysia")
    win = QuoteTemplateWindow(
        id=str(uuid.uuid4()),
        name="Oct 2026 Window",
        policy_start_from=date(2026, 1, 1),
        policy_start_to=date(2027, 12, 31),
        is_active=True,
    )
    db_session.add(win)
    db_session.flush()
    db_session.add(
        QuoteTaskTemplate(
            id=str(uuid.uuid4()),
            window_id=win.id,
            scenario="new",
            vehicle_bucket="private_car",
            company_ids=[etiqa.id, stmb.id],
        )
    )

    tenure = _mk_tenure(db_session, stage="Checked")
    uf_e, _, sess_e, ce_e = _mk_quote_bundle(
        db_session,
        user=user,
        tenure=tenure,
        company=etiqa,
        total_payable=Decimal("1400.00"),
        checked_at=datetime.now(timezone.utc),
    )
    tenure.checked_session_id = sess_e.id
    tenure.checked_at = sess_e.checked_at
    tenure.checked_by_id = user.id
    tenure.winning_company_id = etiqa.id
    tenure.winning_company_name = etiqa.name
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=etiqa.id,
            status="checked",
            source="template",
            uploaded_session_id=sess_e.id,
            uploaded_by_id=user.id,
        )
    )
    db_session.commit()

    # Remove Etiqa from To Quote
    res = delete_tenure_quote_task(db_session, tenure, etiqa.id, user=user, settings=_DummySettings())
    db_session.expire_all()

    sess_fresh = db_session.get(SessionModel, sess_e.id)
    uf_fresh = db_session.get(UploadedFile, uf_e.id)
    tenure_fresh = db_session.get(InsuranceTenure, tenure.id)
    assert sess_fresh.status == "trash"
    assert sess_fresh.is_tenure_active is False
    assert sess_fresh.tenure_id == tenure.id  # Preserved for Trash Restore!
    assert uf_fresh.deleted_at is not None
    assert db_session.get(TenureComparisonEntry, ce_e.id) is None
    assert tenure_fresh.checked_session_id is None
    assert tenure_fresh.winning_company_id is None
    assert tenure_fresh.stage == "Prospecting"

    trash_row = db_session.scalar(
        select(TrashRecord).where(TrashRecord.entity_type == "uploaded_file", TrashRecord.entity_id == uf_e.id)
    )
    assert trash_row is not None

    task_row = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id, TenureQuoteTask.company_id == etiqa.id)
    )
    assert task_row is not None
    assert task_row.status == "skipped"
    assert task_row.uploaded_session_id is None

    # Active To Quote list must no longer include Etiqa as pending/check
    etiqa_res = next(t for t in res["tasks"] if t["company_id"] == etiqa.id)
    assert etiqa_res["status"] == "skipped"

    change_log = db_session.scalar(
        select(WorkspaceChangeLog).where(
            WorkspaceChangeLog.tenure_id == tenure.id,
            WorkspaceChangeLog.field_key == "quote_insurer_removed",
        )
    )
    assert change_log is not None


def test_remove_covernote_policy_issued_insurer_blocked_409(db_session: Session) -> None:
    """Test 3: Removing a Policy Issued / Cover Note insurer from To Quote raises 409 without mutation."""
    user = _mk_user(db_session, "Admin", role="admin")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    tenure = _mk_tenure(db_session, stage="Close - Win", status="hit")
    _, _, cn_sess, _ = _mk_quote_bundle(
        db_session,
        user=user,
        tenure=tenure,
        company=etiqa,
        document_type="covernote",
        with_comparison_entry=False,
    )
    tenure.covernote_session_id = cn_sess.id
    tenure.winning_company_id = etiqa.id
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=etiqa.id,
            status="policy_issued",
            source="seeded",
            uploaded_session_id=cn_sess.id,
        )
    )
    db_session.commit()

    with pytest.raises(AppError) as exc_info:
        delete_tenure_quote_task(db_session, tenure, etiqa.id, user=user, settings=_DummySettings())
    assert exc_info.value.status_code == 409
    assert db_session.get(SessionModel, cn_sess.id).status == "ready"


def test_comparison_delete_trashes_file_and_handles_versions(db_session: Session) -> None:
    """Test 4: Comparison delete trashes file, keeps tenure_id, logs Change Log, and keeps surviving version."""
    user = _mk_user(db_session, "Nina")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    amgen = _mk_company(db_session, "AmGeneral Insurance Berhad", "amgeneral")
    tenure = _mk_tenure(db_session, stage="Quotations")
    uf_e1, _, sess_e1, ce_e1 = _mk_quote_bundle(
        db_session, user=user, tenure=tenure, company=etiqa, total_payable=Decimal("1600.00")
    )
    uf_e2, _, sess_e2, ce_e2 = _mk_quote_bundle(
        db_session, user=user, tenure=tenure, company=etiqa, total_payable=Decimal("1500.00")
    )
    _, _, _, ce_a = _mk_quote_bundle(
        db_session, user=user, tenure=tenure, company=amgen, total_payable=Decimal("1700.00")
    )
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=etiqa.id,
            status="uploaded",
            source="template",
            uploaded_session_id=sess_e1.id,
        )
    )
    db_session.commit()

    # Delete only version 1 -> version 2 survives and To Quote points to sess_e2
    delete_comparison_entry(
        db_session,
        tenure.id,
        ce_e1.id,
        delete_all_versions=False,
        user=user,
        settings=_DummySettings(),
    )
    db_session.expire_all()
    assert db_session.get(SessionModel, sess_e1.id).status == "trash"
    assert db_session.get(SessionModel, sess_e1.id).tenure_id == tenure.id
    assert db_session.get(UploadedFile, uf_e1.id).deleted_at is not None
    t_etiqa = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id, TenureQuoteTask.company_id == etiqa.id)
    )
    assert t_etiqa.status == "uploaded"
    assert t_etiqa.uploaded_session_id == sess_e2.id

    # Now delete all versions of Etiqa -> trashes v2, skips task, AmGen becomes rank #1
    delete_comparison_entry(
        db_session,
        tenure.id,
        ce_e2.id,
        delete_all_versions=True,
        user=user,
        settings=_DummySettings(),
    )
    db_session.expire_all()
    assert db_session.get(UploadedFile, uf_e2.id).deleted_at is not None
    t_etiqa = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id, TenureQuoteTask.company_id == etiqa.id)
    )
    assert t_etiqa.status == "skipped"
    assert db_session.get(TenureComparisonEntry, ce_a.id).rank == 1

    logs = list(
        db_session.scalars(
            select(WorkspaceChangeLog).where(
                WorkspaceChangeLog.tenure_id == tenure.id,
                WorkspaceChangeLog.field_key == "quote_insurer_removed",
            )
        ).all()
    )
    assert len(logs) == 2


def test_trash_restore_revives_session_comparison_and_quote_task(db_session: Session) -> None:
    """Test 6: Restoring from Trash restores Session, Comparison entry, To Quote task, and logs restore."""
    user = _mk_user(db_session, "Nina")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    tenure = _mk_tenure(db_session, stage="Quotations")
    chk_dt = datetime.now(timezone.utc)
    uf, _, sess, ce = _mk_quote_bundle(
        db_session,
        user=user,
        tenure=tenure,
        company=etiqa,
        checked_at=chk_dt,
    )
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=etiqa.id,
            status="checked",
            source="template",
            uploaded_session_id=sess.id,
            checked_at=chk_dt,
        )
    )
    db_session.commit()

    # Remove via To Quote (trashes file & session while keeping tenure_id)
    delete_tenure_quote_task(db_session, tenure, etiqa.id, user=user, settings=_DummySettings())
    db_session.expire_all()
    assert db_session.get(SessionModel, sess.id).status == "trash"
    assert db_session.get(TenureComparisonEntry, ce.id) is None

    # Restore from Trash
    res = restore_from_trash(db_session, user, uf.id)
    assert res["restored"] is True
    assert sess.id in res["session_ids"]
    assert tenure.id in res["tenure_ids"]

    db_session.expire_all()
    assert db_session.get(UploadedFile, uf.id).deleted_at is None
    sess_restored = db_session.get(SessionModel, sess.id)
    assert sess_restored.status == "ready"
    assert sess_restored.is_tenure_active is True

    task_restored = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id, TenureQuoteTask.company_id == etiqa.id)
    )
    assert task_restored.status == "checked"
    assert task_restored.uploaded_session_id == sess.id

    restore_log = db_session.scalar(
        select(WorkspaceChangeLog).where(
            WorkspaceChangeLog.tenure_id == tenure.id,
            WorkspaceChangeLog.field_key == "quote_insurer_restored",
        )
    )
    assert restore_log is not None
    # Verify flip-flop cancellation did NOT wipe the original remove log
    remove_log = db_session.scalar(
        select(WorkspaceChangeLog).where(
            WorkspaceChangeLog.tenure_id == tenure.id,
            WorkspaceChangeLog.field_key == "quote_insurer_removed",
        )
    )
    assert remove_log is not None


def test_session_soft_delete_hard_delete_and_unseal_covernote_reconcile(db_session: Session) -> None:
    """Tests 5 & 7: Soft-delete reset, hard_delete_session_graph, and unseal_tenure_covernote sync To Quote."""
    user = _mk_user(db_session, "Nina")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    stmb = _mk_company(db_session, "Syarikat Takaful Malaysia Am Berhad", "takaful-malaysia")
    tenure = _mk_tenure(db_session, stage="Quotations")

    # A) Template slot resets to 'pending' on wrong-PDF delete
    uf_e, _, sess_e, ce_e = _mk_quote_bundle(db_session, user=user, tenure=tenure, company=etiqa)
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=etiqa.id,
            status="uploaded",
            source="template",
            uploaded_session_id=sess_e.id,
        )
    )
    # B) Custom slot deleted on hard_delete_session_graph
    uf_s, _, sess_s, ce_s = _mk_quote_bundle(db_session, user=user, tenure=tenure, company=stmb)
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=stmb.id,
            status="uploaded",
            source="custom",
            uploaded_session_id=sess_s.id,
        )
    )
    db_session.commit()

    # Simulate /sessions soft-delete of Etiqa
    move_to_trash(db_session, _DummySettings(), user, uf_e.id, commit=False)
    sess_e.status = "trash"
    sess_e.is_tenure_active = False
    db_session.delete(ce_e)
    db_session.flush()
    reconcile_tenure_after_quote_change(
        db_session, tenure, company_ids={etiqa.id}, removed_session_ids={sess_e.id}
    )
    db_session.commit()
    db_session.expire_all()
    t_e = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id, TenureQuoteTask.company_id == etiqa.id)
    )
    assert t_e.status == "pending"
    assert t_e.uploaded_session_id is None

    # Simulate hard delete of STMB from Trash
    hard_delete_session_graph(db_session, session_id=sess_s.id, storage=None, protect_covernote=True)
    db_session.commit()
    db_session.expire_all()
    t_s = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure.id, TenureQuoteTask.company_id == stmb.id)
    )
    assert t_s is None

    # C) Unseal Cover Note clears policy_issued on To Quote
    tenure2 = _mk_tenure(db_session, plate="VAB9999", stage="Close - Win", status="hit")
    _, _, cn_sess, _ = _mk_quote_bundle(
        db_session, user=user, tenure=tenure2, company=etiqa, document_type="covernote", with_comparison_entry=False
    )
    tenure2.covernote_session_id = cn_sess.id
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure2.id,
            company_id=etiqa.id,
            status="policy_issued",
            source="template",
            uploaded_session_id=cn_sess.id,
        )
    )
    db_session.commit()

    unseal_tenure_covernote(db_session, tenure=tenure2, unlink_all=True)
    db_session.commit()
    db_session.expire_all()
    t2_e = db_session.scalar(
        select(TenureQuoteTask).where(TenureQuoteTask.tenure_id == tenure2.id, TenureQuoteTask.company_id == etiqa.id)
    )
    assert t2_e.status == "pending"
    assert t2_e.uploaded_session_id is None


def test_self_healing_reader_ignores_trashed_sessions_and_stale_tasks(db_session: Session) -> None:
    """Test 8: Self-healing reader never shows Pending Check for a trashed session or orphaned entry."""
    user = _mk_user(db_session, "Nina")
    etiqa = _mk_company(db_session, "Etiqa General Takaful Berhad", "etiqa")
    stmb = _mk_company(db_session, "Syarikat Takaful Malaysia Am Berhad", "takaful-malaysia")
    tenure = _mk_tenure(db_session, stage="Quotations")

    # Trashed session still referenced by stale TenureQuoteTask & orphaned TenureComparisonEntry
    _, _, trashed_sess, _ = _mk_quote_bundle(db_session, user=user, tenure=tenure, company=etiqa)
    trashed_sess.status = "trash"
    trashed_sess.is_tenure_active = False
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=etiqa.id,
            status="uploaded",
            source="custom",
            uploaded_session_id=trashed_sess.id,
        )
    )
    # Template row pointing to trashed session should fall back to pending, not uploaded
    _, _, trashed_sess2, _ = _mk_quote_bundle(db_session, user=user, tenure=tenure, company=stmb)
    trashed_sess2.status = "trash"
    db_session.add(
        TenureQuoteTask(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            company_id=stmb.id,
            status="uploaded",
            source="template",
            uploaded_session_id=trashed_sess2.id,
        )
    )
    db_session.commit()

    resolved = resolve_quote_tasks_for_tenures_batch(db_session, [tenure])[tenure.id]
    by_cid = {t["company_id"]: t for t in resolved["tasks"]}
    assert etiqa.id not in by_cid  # Custom ghost hidden completely
    assert by_cid[stmb.id]["status"] == "pending"  # Template falls back to Pending Upload
    assert by_cid[stmb.id]["uploaded_session_id"] is None


def test_insurer_remark_persists_mirrors_and_clears(db_session: Session) -> None:
    """Top-of-column insurer remarks persist across pending/suggested/uploaded/unlisted slots."""
    from app.services.quote_task_service import save_insurer_remark

    user = _mk_user(db_session, "Faridah")
    stmb = _mk_company(db_session, "Syarikat Takaful Malaysia Am Berhad", "takaful-malaysia")
    amgen = _mk_company(db_session, "AmGeneral Insurance Berhad", "amgeneral")
    tenure = _mk_tenure(db_session, plate="JAA1234", stage="Quotations")

    # 1. Validation: > 500 chars rejected
    with pytest.raises(AppError) as exc:
        save_insurer_remark(db_session, tenure, company_id=stmb.id, remark="x" * 501, user=user)
    assert exc.value.status_code == 422

    # 2. Save remark on a pending slot without any uploaded quote yet
    res_pending = save_insurer_remark(
        db_session,
        tenure,
        company_id=stmb.id,
        remark="  STMB rejected — vehicle >15 yrs  ",
        user=user,
    )
    assert res_pending["remark"] == "STMB rejected — vehicle >15 yrs"
    assert res_pending["remark_updated_by_name"] == "Faridah"
    task_row = db_session.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == stmb.id,
        )
    )
    assert task_row is not None
    assert task_row.status == "pending"  # Does not alter status
    assert task_row.remark == "STMB rejected — vehicle >15 yrs"

    resolved = resolve_quote_tasks_for_tenures_batch(db_session, [tenure])[tenure.id]
    stmb_resolved = next(t for t in resolved["tasks"] if t["company_id"] == stmb.id)
    assert stmb_resolved["remark"] == "STMB rejected — vehicle >15 yrs"
    assert stmb_resolved["remark_updated_by_name"] == "Faridah"

    # 3. Mirrors onto matching TenureComparisonEntry when quote exists for the company
    _, _, _, ce_amgen = _mk_quote_bundle(db_session, user=user, tenure=tenure, company=amgen)
    save_insurer_remark(
        db_session,
        tenure,
        company_id=amgen.id,
        entry_id=ce_amgen.id,
        remark="Waiting underwriter approval",
        user=user,
    )
    db_session.refresh(ce_amgen)
    assert ce_amgen.insurer_remark == "Waiting underwriter approval"
    t_amgen = db_session.scalar(
        select(TenureQuoteTask).where(
            TenureQuoteTask.tenure_id == tenure.id,
            TenureQuoteTask.company_id == amgen.id,
        )
    )
    assert t_amgen is not None and t_amgen.remark == "Waiting underwriter approval"

    # 4. Unlisted insurer entry (company_id=None) persists directly on TenureComparisonEntry
    ce_unlisted = TenureComparisonEntry(
        id=str(uuid.uuid4()),
        tenure_id=tenure.id,
        company_name="AIG Malaysia Insurance",
        company_id=None,
        sum_insured=Decimal("50000.00"),
        motor_premium=Decimal("1200.00"),
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("40.00"),
        total_payable=Decimal("1330.00"),
    )
    db_session.add(ce_unlisted)
    db_session.commit()
    res_unlisted = save_insurer_remark(
        db_session,
        tenure,
        entry_id=ce_unlisted.id,
        remark="Manual quote from broker",
        user=user,
    )
    assert res_unlisted["remark"] == "Manual quote from broker"
    db_session.refresh(ce_unlisted)
    assert ce_unlisted.insurer_remark == "Manual quote from broker"

    # 5. Clearing resets both TenureQuoteTask and TenureComparisonEntry to None
    save_insurer_remark(
        db_session,
        tenure,
        company_id=amgen.id,
        entry_id=ce_amgen.id,
        remark="   ",
        user=user,
    )
    db_session.refresh(ce_amgen)
    db_session.refresh(t_amgen)
    assert ce_amgen.insurer_remark is None
    assert t_amgen.remark is None

