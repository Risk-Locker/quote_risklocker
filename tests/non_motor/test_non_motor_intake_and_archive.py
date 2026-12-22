"""Consolidated tests for Non-Motor Bulk Intake, Historical Archive & Client Portfolio (`v36`)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import hashlib
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.non_motor.clients import (
    auto_link_unassigned_sessions,
    create_client,
    get_client_portfolio,
    list_clients,
    merge_clients,
)
from app.non_motor.copilot.sql_executor import NonMotorSQLGuardError, validate_nm_sql
from app.non_motor.intake import (
    add_files_to_batch,
    confirm_all_ready_items,
    create_intake_batch,
    delete_intake_batch,
    delete_intake_item,
    fetch_intake_item_pdf_bytes,
    resolve_intake_doc_role,
    resolve_intake_item,
    start_intake_batch_processing,
    update_intake_item_fields,
)
from app.non_motor.ledger.bulk_and_pic_service import bulk_update_sessions
from app.non_motor.ledger.renewal_workflow_service import verify_session_stage
from app.non_motor.models import (
    NonMotorBase,
    NonMotorClient,
    NonMotorIntakeItem,
    NonMotorPolicyProgram,
    NonMotorSession,
    NonMotorSessionDocument,
    NonMotorVerificationWarning,
)
from app.non_motor.sessions.session_crud_service import list_sessions, list_sessions_ledger
from app.non_motor.studio import ensure_studio_seeded


def _make_nm_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    NonMotorBase.metadata.create_all(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


class _FakeStorage:
    objects: dict[str, bytes] = {}
    upload_calls: int = 0

    def __init__(self, settings, bucket: str = "risklocker-nonmotor-pdfs"):
        self.bucket = bucket

    def upload_pdf(self, object_key: str, raw_bytes: bytes, max_bytes: int = 0):
        _FakeStorage.upload_calls += 1
        _FakeStorage.objects[object_key] = raw_bytes
        return SimpleNamespace(
            bucket=self.bucket,
            object_key=object_key,
            size_bytes=len(raw_bytes),
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
        )

    def download_bytes(self, object_key: str) -> bytes:
        return _FakeStorage.objects[object_key]

    def delete_pdf(self, object_key: str) -> None:
        _FakeStorage.objects.pop(object_key, None)


def _patch_intake_io(monkeypatch):
    _FakeStorage.objects = {}
    _FakeStorage.upload_calls = 0
    monkeypatch.setattr("app.non_motor.intake.intake_service.SupabaseStorage", _FakeStorage)
    monkeypatch.setattr("app.non_motor.intake.intake_worker.SupabaseStorage", _FakeStorage)
    monkeypatch.setattr("app.non_motor.intake.intake_review_service.SupabaseStorage", _FakeStorage)
    monkeypatch.setattr("app.non_motor.intake.intake_service._validate_and_scan_pdf", lambda raw, fn, st: 2)
    return SimpleNamespace(non_motor_storage_bucket="risklocker-nonmotor-pdfs")


def test_historical_archive_zero_false_alerts_and_search_visibility() -> None:
    factory = _make_nm_db()
    today = date.today()
    with factory() as db:
        active_urgent = NonMotorSession(
            title="Active Fire 2026",
            policy_class="Fire",
            insured_name="Alpha Corp Sdn Bhd",
            existing_policy_no="POL-ACTIVE-1",
            existing_policy_no_norm="POL-ACTIVE-1",
            existing_period_from=today - timedelta(days=345),
            existing_period_to=today + timedelta(days=20),
            status="in_progress",
            workflow_stage="baseline_ready",
            is_historical_archive=False,
        )
        archived_old = NonMotorSession(
            title="Old Fire 2022",
            policy_class="Fire",
            insured_name="Alpha Corp Sdn Bhd",
            existing_policy_no="POL-2022-OLD",
            existing_policy_no_norm="POL-2022-OLD",
            existing_period_from=date(2022, 1, 1),
            existing_period_to=date(2022, 12, 31),
            cycle_year=2022,
            status="archived",
            workflow_stage="verified_complete",
            is_historical_archive=True,
            archive_reason="expired_past_year",
        )
        db.add_all([active_urgent, archived_old])
        db.flush()
        db.add(
            NonMotorVerificationWarning(
                session_id=archived_old.id,
                warning_type="period_gap_or_overlap",
                severity="critical",
                title="Old warning",
                status="open",
            )
        )
        db.commit()

        ledger = list_sessions_ledger(db, urgency="all")
        assert ledger["counts"]["all"] == 1
        assert ledger["counts"]["urgent_30"] == 1
        assert ledger["counts"]["urgent_60"] == 1
        assert ledger["counts"]["open_warnings"] == 0
        assert ledger["counts"]["archive"] == 1
        assert [s["title"] for s in ledger["sessions"]] == ["Active Fire 2026"]

        expired_only = list_sessions(db, urgency="expired")
        assert expired_only == []

        archive_only = list_sessions(db, urgency="archive")
        assert [s["title"] for s in archive_only] == ["Old Fire 2022"]
        assert archive_only[0]["urgency"] == "archived"
        assert archive_only[0]["urgency_label"] == "Archived · 2022"
        assert archive_only[0]["days_until_expiry"] is None

        search_hits = list_sessions(db, query="POL-2022-OLD", urgency="all")
        assert [s["title"] for s in search_hits] == ["Old Fire 2022"]

        # Bulk restore from archive brings it back cleanly without changing workflow_stage
        bulk_update_sessions(db, None, session_ids=[archived_old.id], action="restore_from_archive")
        restored = db.get(NonMotorSession, archived_old.id)
        assert restored is not None
        assert restored.is_historical_archive is False
        assert restored.workflow_stage == "verified_complete"
        assert restored.status == "completed"


def test_verify_renewal_auto_archives_superseded_previous_session() -> None:
    factory = _make_nm_db()
    with factory() as db:
        prev = NonMotorSession(
            title="Cycle 2024",
            insured_name="Beta Trading Sdn Bhd",
            existing_policy_no="BETA-1",
            existing_policy_no_norm="BETA-1",
            existing_period_from=date(2024, 1, 1),
            existing_period_to=date(2024, 12, 31),
            cycle_year=2024,
            status="completed",
            workflow_stage="verified_complete",
            is_historical_archive=False,
        )
        db.add(prev)
        db.flush()
        curr = NonMotorSession(
            title="Cycle 2025",
            insured_name="Beta Trading Sdn Bhd",
            existing_policy_no="BETA-1",
            existing_policy_no_norm="BETA-1",
            existing_period_from=date(2025, 1, 1),
            existing_period_to=date(2025, 12, 31),
            renewal_period_from=date(2026, 1, 1),
            renewal_period_to=date(2026, 12, 31),
            previous_session_id=prev.id,
            status="in_progress",
            workflow_stage="policy_uploaded",
            cycle_year=2025,
        )
        db.add(curr)
        db.commit()

        verify_session_stage(db, curr.id, stage="verified_complete", actor_email="admin@rl.test", auto_chain_next_renewal=True)
        db.refresh(prev)
        assert prev.is_historical_archive is True
        assert prev.archive_reason == "superseded_by_renewal"
        assert prev.status == "archived"
        assert prev.workflow_stage == "verified_complete"

        next_child = db.scalar(select(NonMotorSession).where(NonMotorSession.previous_session_id == curr.id))
        assert next_child is not None
        assert next_child.cycle_year == 2026


def test_bulk_intake_sha256_dedupe_gatekeeper_archive_fast_mode_and_chronology(monkeypatch) -> None:
    factory = _make_nm_db()
    settings = _patch_intake_io(monkeypatch)
    today = date(2026, 12, 22)

    pdf_2023 = b"%PDF-1.4\npolicy-2023"
    pdf_2024 = b"%PDF-1.4\npolicy-2024"
    pdf_2026 = b"%PDF-1.4\npolicy-2026-active"
    pdf_dup_existing = b"%PDF-1.4\nalready-in-ledger"
    pdf_quote_ok = b"%PDF-1.4\nquote-ok"
    pdf_quote_switch = b"%PDF-1.4\nquote-insurer-switch"
    pdf_fuzzy_typo = b"%PDF-1.4\nfuzzy-company"
    pdf_endorse = b"%PDF-1.4\nendorsement"
    pdf_receipt = b"%PDF-1.4\nreceipt"
    pdf_motor = b"%PDF-1.4\nmotor"

    fake_map = {
        pdf_2023: {
            "detected_doc_role": "past_policy",
            "match_reason": "Past year",
            "insured_name": "Sunrise Bakery Sdn Bhd",
            "brn_or_nric": "202001001234",
            "policy_no": "FR-900",
            "insurer_name": "Liberty General Insurance Berhad",
            "class_slug": "fire",
            "period_from": date(2023, 1, 1),
            "period_to": date(2023, 12, 31),
            "page_count": 4,
        },
        pdf_2024: {
            "detected_doc_role": "past_policy",
            "match_reason": "Past year",
            "insured_name": "Sunrise Bakery Sdn Bhd",
            "brn_or_nric": "202001001234",
            "policy_no": "FR-900",
            "insurer_name": "Liberty General Insurance Berhad",
            "class_slug": "fire",
            "period_from": date(2024, 1, 1),
            "period_to": date(2024, 12, 31),
            "page_count": 4,
        },
        pdf_2026: {
            "detected_doc_role": "active_existing_policy",
            "match_reason": "Active policy",
            "insured_name": "Sunrise Bakery Sdn Bhd",
            "brn_or_nric": "202001001234",
            "policy_no": "FR-900",
            "insurer_name": "Liberty General Insurance Berhad",
            "class_slug": "fire",
            "period_from": date(2026, 1, 1),
            "period_to": today + timedelta(days=9),
            "page_count": 4,
        },
        pdf_quote_ok: {
            "detected_doc_role": "renewal_quote",
            "match_reason": "Renewal quote",
            "insured_name": "Sunrise Bakery Sdn Bhd",
            "brn_or_nric": "202001001234",
            "policy_no": "FR-900",
            "insurer_name": "Liberty General Insurance Berhad",
            "class_slug": "fire",
            "period_from": date(2027, 1, 1),
            "period_to": date(2027, 12, 31),
            "page_count": 3,
        },
        pdf_quote_switch: {
            "detected_doc_role": "renewal_quote",
            "match_reason": "Quote switched insurer",
            "insured_name": "Sunrise Bakery Sdn Bhd",
            "brn_or_nric": "202001001234",
            "policy_no": "FR-900",
            "insurer_name": "QBE Insurance (Malaysia) Berhad",
            "class_slug": "fire",
            "period_from": date(2027, 1, 1),
            "period_to": date(2027, 12, 31),
            "page_count": 3,
        },
        pdf_fuzzy_typo: {
            "detected_doc_role": "active_existing_policy",
            "match_reason": "Active policy",
            "insured_name": "Sunrise Bakery Holding Sdn Bhd",
            "brn_or_nric": None,
            "policy_no": "FR-999",
            "insurer_name": "Liberty General Insurance Berhad",
            "class_slug": "fire",
            "period_from": date(2026, 6, 1),
            "period_to": date(2027, 5, 31),
            "page_count": 2,
        },
        pdf_endorse: {
            "detected_doc_role": "endorsement",
            "match_reason": "Mid-term endorsement",
            "insured_name": "Sunrise Bakery Sdn Bhd",
            "brn_or_nric": None,
            "policy_no": "END-1",
            "insurer_name": "Liberty General Insurance Berhad",
            "class_slug": "fire",
            "period_from": date(2026, 4, 1),
            "period_to": date(2026, 12, 31),
            "page_count": 1,
        },
        pdf_receipt: {
            "detected_doc_role": "receipt_or_invoice",
            "match_reason": "Official receipt only",
            "page_count": 1,
        },
        pdf_motor: {
            "detected_doc_role": "misfiled_motor",
            "match_reason": "This looks like a Motor Insurance PDF — please upload it in the Motor Portal.",
            "page_count": 1,
        },
    }

    extract_calls: list[dict] = []

    def _fake_start_extract(db, st, *, session_id, slot, actor_user_id, run_sync=False, auto_compare=True, skip_triage=False, archive_fast_mode=False):
        extract_calls.append({"session_id": session_id, "slot": slot, "archive_fast_mode": archive_fast_mode, "auto_compare": auto_compare})
        return {}

    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.start_slot_extraction", _fake_start_extract)

    with factory() as db:
        ensure_studio_seeded(db)
        pre_sess = NonMotorSession(title="Existing Deal", status="in_progress", workflow_stage="baseline_ready")
        db.add(pre_sess)
        db.flush()
        db.add(
            NonMotorSessionDocument(
                session_id=pre_sess.id,
                slot="existing_policy",
                original_filename="existing.pdf",
                storage_bucket="risklocker-nonmotor-pdfs",
                object_key="sessions/pre/existing.pdf",
                sha256=hashlib.sha256(pdf_dup_existing).hexdigest(),
                file_size_bytes=len(pdf_dup_existing),
                page_count=2,
            )
        )
        db.commit()

        batch = create_intake_batch(db, label="Mixed Folder", archive_fast_mode=True, user_id="u1", user_email="a@rl.test")
        add_files_to_batch(
            db,
            settings,
            batch_id=batch["id"],
            files=[
                ("2023.pdf", pdf_2023),
                ("2023_copy.pdf", pdf_2023),  # In-batch duplicate!
                ("already_uploaded.pdf", pdf_dup_existing),  # Cross-batch existing duplicate!
                ("2024.pdf", pdf_2024),
                ("2026_active.pdf", pdf_2026),
                ("quote_ok.pdf", pdf_quote_ok),
                ("quote_switch.pdf", pdf_quote_switch),
                ("fuzzy_typo.pdf", pdf_fuzzy_typo),
                ("endorse.pdf", pdf_endorse),
                ("receipt.pdf", pdf_receipt),
                ("motor.pdf", pdf_motor),
            ],
            user_id="u1",
            user_email="a@rl.test",
        )
        assert _FakeStorage.upload_calls == 9  # 2 duplicates skipped with zero storage writes!

        def _fake_classifier(pdf_bytes, **kwargs):
            return dict(fake_map[pdf_bytes])

        result = start_intake_batch_processing(
            db,
            settings,
            batch_id=batch["id"],
            actor_user_id="u1",
            actor_email="a@rl.test",
            run_sync=True,
            classifier_fn=_fake_classifier,
            trigger_extract=True,
            auto_route_high_confidence=True,
        )

        assert result["duplicate_count"] == 2
        assert result["archive_routed_count"] == 2  # 2023 & 2024
        assert result["active_routed_count"] == 2  # 2026 active + matching quote
        assert result["rejected_count"] == 2  # receipt + motor
        assert result["needs_review_count"] == 3  # insurer switch + fuzzy typo + endorsement
        assert result["status"] == "needs_review"

        # Archive Fast Mode ONLY fires for archived past policies, never active renewals
        assert sum(1 for c in extract_calls if c["archive_fast_mode"] is True) == 2
        assert sum(1 for c in extract_calls if c["archive_fast_mode"] is False) == 2

        # Verify chronological timeline chaining (2023 -> 2024 -> 2026)
        prog = db.scalar(select(NonMotorPolicyProgram).where(NonMotorPolicyProgram.master_policy_no_norm == "FR-900"))
        assert prog is not None
        cycles = list(
            db.scalars(
                select(NonMotorSession)
                .where(NonMotorSession.program_id == prog.id)
                .order_by(NonMotorSession.cycle_year.asc())
            ).all()
        )
        assert [c.cycle_year for c in cycles] == [2023, 2024, 2026]
        assert cycles[0].previous_session_id is None
        assert cycles[1].previous_session_id == cycles[0].id
        assert cycles[2].previous_session_id == cycles[1].id
        assert cycles[0].is_historical_archive is True
        assert cycles[1].is_historical_archive is True
        assert cycles[2].is_historical_archive is False

        # Resolve all 3 uncertain items via Verification Gate actions
        items_by_name = {i["original_filename"]: i for i in result["items"]}
        resolve_intake_item(db, settings, item_id=items_by_name["quote_switch.pdf"]["id"], action="switch_slot", target_slot="renewal_policy", trigger_extract=False)
        resolve_intake_item(db, settings, item_id=items_by_name["quote_switch.pdf"]["id"], action="confirm_link", trigger_extract=False)
        resolve_intake_item(db, settings, item_id=items_by_name["fuzzy_typo.pdf"]["id"], action="create_new", trigger_extract=False)
        final_batch = resolve_intake_item(db, settings, item_id=items_by_name["endorse.pdf"]["id"], action="skip", trigger_extract=False)
        assert final_batch["needs_review_count"] == 0
        assert final_batch["status"] == "completed"


def test_client_portfolio_decimal_rollups_merge_and_copilot_sql_guard() -> None:
    factory = _make_nm_db()
    with factory() as db:
        c1 = create_client(db, display_name="Apex Logistics Sdn Bhd", brn_or_nric="201901009999")["client"]
        c2 = create_client(db, display_name="Apex Logistcs Sdn Bhd", primary_contact_phone="03-55551234")["client"]
        s1 = NonMotorSession(
            title="Apex Fire",
            policy_class="Fire",
            insured_name="Apex Logistics Sdn Bhd",
            existing_policy_no="APX-1",
            existing_period_from=date(2025, 1, 1),
            existing_period_to=date(2025, 12, 31),
            existing_total_sum_insured=Decimal("1000000.00"),
            existing_total_due=Decimal("2500.50"),
            client_id=c2["id"],
            is_historical_archive=False,
        )
        s_unassigned = NonMotorSession(
            title="Orphan Deal",
            policy_class="Burglary",
            insured_name="Zenith Foods Sdn Bhd",
            existing_policy_no="ZEN-1",
            existing_period_from=date(2026, 1, 1),
            existing_period_to=date(2026, 12, 31),
            is_historical_archive=False,
        )
        db.add_all([s1, s_unassigned])
        db.commit()

        merged = merge_clients(db, source_client_id=c2["id"], target_client_id=c1["id"])
        assert merged["client"]["active_cycle_count"] == 1
        assert merged["client"]["total_active_sum_insured"] == "RM 1,000,000.00"
        assert merged["client"]["total_active_due"] == "RM 2,500.50"
        assert merged["client"]["primary_contact_phone"] == "03-55551234"
        assert db.get(NonMotorClient, c2["id"]).deleted_at is not None

        auto_res = auto_link_unassigned_sessions(db)
        assert auto_res["linked_sessions"] == 1
        assert auto_res["clients_created"] == 1
        listed = list_clients(db, query="ZEN-1")
        assert [c["display_name"] for c in listed["clients"]] == ["Zenith Foods Sdn Bhd"]

        portfolio = get_client_portfolio(db, c1["id"])
        assert portfolio["client"]["display_name"] == "Apex Logistics Sdn Bhd"
        assert len(portfolio["programs"]) == 1

    # Copilot SQL guard allows AMS tables while keeping Motor tables blocked
    assert "nm_clients" in validate_nm_sql("SELECT id, display_name FROM nm_clients")
    assert "nm_policy_programs" in validate_nm_sql("SELECT id FROM nm_policy_programs")
    with pytest.raises(NonMotorSQLGuardError):
        validate_nm_sql("SELECT * FROM customer_accounts")


def test_resolve_intake_doc_role_cutoff_and_archive_fast_mode_flag() -> None:
    today = date(2026, 12, 22)
    assert resolve_intake_doc_role(gatekeeper_flag="misfiled_motor", role_hint=None, period_from=None, period_to=None, today=today)[0] == "misfiled_motor"
    assert resolve_intake_doc_role(gatekeeper_flag="receipt_or_invoice_only", role_hint=None, period_from=None, period_to=None, today=today)[0] == "receipt_or_invoice"
    assert resolve_intake_doc_role(gatekeeper_flag="ok", role_hint="endorsement", period_from=None, period_to=None, today=today)[0] == "endorsement"
    assert resolve_intake_doc_role(gatekeeper_flag="ok", role_hint="policy_schedule", period_from=date(2024, 1, 1), period_to=date(2024, 12, 31), today=today)[0] == "past_policy"
    assert resolve_intake_doc_role(gatekeeper_flag="ok", role_hint="policy_schedule", period_from=date(2026, 1, 1), period_to=date(2026, 12, 31), today=today)[0] == "active_existing_policy"
    assert resolve_intake_doc_role(gatekeeper_flag="ok", role_hint="renewal_quotation", period_from=date(2027, 1, 1), period_to=date(2027, 12, 31), today=today)[0] == "renewal_quote"


def test_option_a_upload_review_edit_preview_remove_and_confirm_all(monkeypatch) -> None:
    factory = _make_nm_db()
    settings = _patch_intake_io(monkeypatch)
    pdf_2023 = b"%PDF-1.4\nopt-a-2023"
    pdf_2026 = b"%PDF-1.4\nopt-a-2026"
    pdf_junk = b"%PDF-1.4\nopt-a-junk"
    fake_map = {
        pdf_2023: {
            "detected_doc_role": "past_policy",
            "match_reason": "Past year policy",
            "insured_name": "Harbor Foods Sdn Bhd",
            "policy_no": "HF-100",
            "insurer_name": "Allianz General Insurance Company (Malaysia) Berhad",
            "class_slug": "fire",
            "period_from": date(2023, 1, 1),
            "period_to": date(2023, 12, 31),
            "page_count": 2,
        },
        pdf_2026: {
            "detected_doc_role": "active_existing_policy",
            "match_reason": "Active policy",
            "insured_name": "Harbor Foods Sdn Bhd",
            "policy_no": "HF-100",
            "insurer_name": "Allianz General Insurance Company (Malaysia) Berhad",
            "class_slug": "fire",
            "period_from": date(2026, 1, 1),
            "period_to": date(2026, 12, 31),
            "page_count": 2,
        },
        pdf_junk: {
            "detected_doc_role": "active_existing_policy",
            "match_reason": "Wrong upload",
            "insured_name": "Wrong Co Sdn Bhd",
            "policy_no": "WRONG-1",
            "insurer_name": "Allianz General",
            "class_slug": "fire",
            "period_from": date(2026, 1, 1),
            "period_to": date(2026, 12, 31),
            "page_count": 1,
        },
    }
    extract_calls: list[dict] = []
    monkeypatch.setattr(
        "app.non_motor.sessions.extraction_orchestrator.start_slot_extraction",
        lambda db, st, *, session_id, slot, actor_user_id, run_sync=False, auto_compare=True, skip_triage=False, archive_fast_mode=False: extract_calls.append(
            {"session_id": session_id, "slot": slot, "archive_fast_mode": archive_fast_mode}
        ),
    )

    with factory() as db:
        ensure_studio_seeded(db)
        batch = create_intake_batch(db, label="Harbor Upload", archive_fast_mode=True, user_id="u1", user_email="a@rl.test")
        add_files_to_batch(
            db, settings, batch_id=batch["id"],
            files=[("harbor_2023.pdf", pdf_2023), ("harbor_2026.pdf", pdf_2026), ("wrong.pdf", pdf_junk)],
            user_id="u1", user_email="a@rl.test",
        )
        # Default Option A: NOTHING is auto-filed into the Ledger before confirmation!
        staged = start_intake_batch_processing(
            db, settings, batch_id=batch["id"], actor_user_id="u1", actor_email="a@rl.test",
            run_sync=True, classifier_fn=lambda b, **kw: dict(fake_map[b]), trigger_extract=True,
        )
        assert staged["needs_review_count"] == 3
        assert staged["active_routed_count"] == 0
        assert staged["archive_routed_count"] == 0
        assert db.scalars(select(NonMotorSession)).all() == []

        by_name = {i["original_filename"]: i for i in staged["items"]}
        assert by_name["harbor_2026.pdf"]["has_pdf"] is True
        assert by_name["harbor_2026.pdf"]["tenure_label"] == "1 year"

        # Preview uploaded PDF bytes before confirming
        raw_out, fname = fetch_intake_item_pdf_bytes(db, settings, item_id=by_name["harbor_2026.pdf"]["id"])
        assert raw_out == pdf_2026 and fname == "harbor_2026.pdf"

        # Reject invalid tenure dates
        from app.core.errors import AppError

        with pytest.raises(AppError):
            update_intake_item_fields(
                db, item_id=by_name["harbor_2026.pdf"]["id"],
                period_from=date(2026, 12, 31), period_to=date(2026, 1, 1),
            )

        # Edit client name & tenure dates cleanly
        edited = update_intake_item_fields(
            db, item_id=by_name["harbor_2026.pdf"]["id"],
            insured_name="HARBOR FOODS (M) SDN BHD",
            period_from=date(2026, 2, 1),
            period_to=date(2027, 1, 31),
        )
        updated_2026 = next(i for i in edited["items"] if i["original_filename"] == "harbor_2026.pdf")
        assert updated_2026["detected_insured_name"] == "HARBOR FOODS (M) SDN BHD"
        assert updated_2026["tenure_label"] == "1 year"

        # Remove unwanted uploaded PDF
        after_rm = delete_intake_item(db, settings, item_id=by_name["wrong.pdf"]["id"])
        assert after_rm["total_files"] == 2
        assert after_rm["needs_review_count"] == 2

        # Confirm All Ready creates Archive 2023 + Active 2026 with chronological link
        confirmed = confirm_all_ready_items(
            db, settings, batch_id=batch["id"], user_id="u1", user_email="a@rl.test", trigger_extract=True,
        )
        assert confirmed["confirmed_count"] == 2
        assert confirmed["batch"]["status"] == "completed"
        assert confirmed["batch"]["archive_routed_count"] == 1
        assert confirmed["batch"]["active_routed_count"] == 1
        assert sum(1 for c in extract_calls if c["archive_fast_mode"] is True) == 1

        # Remove upload batch record safely
        del_res = delete_intake_batch(db, settings, batch_id=batch["id"])
        assert del_res["deleted"] is True
