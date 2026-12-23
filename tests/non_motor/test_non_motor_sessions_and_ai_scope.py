"""Hermetic tests for isolated Non-Motor Sessions, 3-slot PDFs, Vision extraction, and AI key scoping."""

from __future__ import annotations

from dataclasses import replace
import json
from types import SimpleNamespace

import fitz
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import AuthContext, current_auth, current_user, settings_dep
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app
from app.models.tables import AuthSession, Base, GeminiApiCallLog, User
from app.non_motor.db import get_nonmotor_db
from app.non_motor.models import NonMotorBase, NonMotorPortalMeta
from app.non_motor.service import start_session_ai_comparison, start_slot_extraction
from app.services import ai_fleet_gateway as gw_mod
from app.services.ai_fleet_gateway import GeminiFleetGateway
from app.services.auth_service import create_user
from app.services.gemini_account_service import GeminiAccount
from app.storage.supabase import StoredPdf


def _make_sample_pdf(text_lines: list[str]) -> bytes:
    doc = fitz.open()
    for line in text_lines:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 100), line, fontsize=14)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_non_motor_sessions_three_slot_lifecycle_and_rbac(monkeypatch):
    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_factory = sessionmaker(bind=primary_engine, expire_on_commit=False)
    primary_db = primary_factory()

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)
    with nm_factory() as nm_seed:
        nm_seed.add(NonMotorPortalMeta(id=1, schema_stage="sessions_v1", notes="test"))
        nm_seed.commit()

    dev_actor = User(
        id="00000000-0000-0000-0000-000000000001",
        name="Dev Owner",
        email="dev@risklocker.test",
        role="dev",
        status="active",
        password_hash="x",
    )
    primary_db.add(dev_actor)
    primary_db.commit()

    nm_staff = create_user(
        primary_db,
        dev_actor,
        "nm.staff@risklocker.test",
        "staff",
        name="NM Staff",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    motor_only = create_user(
        primary_db,
        dev_actor,
        "motor.staff@risklocker.test",
        "staff",
        name="Motor Staff",
        portal_roles={"motor": "staff", "non_motor": "none"},
    )

    bucket_store: dict[tuple[str, str], bytes] = {}

    class FakeSupabaseStorage:
        def __init__(self, settings=None, client=None, bucket=None):
            self._bucket = bucket or "risklocker-nonmotor-pdfs"

        def upload_pdf(self, object_key: str, data: bytes, *, max_bytes: int | None = None) -> StoredPdf:
            bucket_store[(self._bucket, object_key)] = data
            return StoredPdf(
                object_key=object_key,
                bucket=self._bucket,
                size_bytes=len(data),
                sha256="a" * 64,
                etag="etag-1",
            )

        def download_bytes(self, object_key: str) -> bytes:
            return bucket_store[(self._bucket, object_key)]

    monkeypatch.setattr("app.non_motor.sessions.slot_document_service.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.get_nonmotor_engine", lambda _settings=None: nm_engine)
    monkeypatch.setattr("app.non_motor.sessions.comparison_orchestrator.get_nonmotor_engine", lambda _settings=None: nm_engine)

    active_user_box = {"user": nm_staff}

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[current_user] = lambda: active_user_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=active_user_box["user"],
        session=AuthSession(id="sess-nm", user_id=active_user_box["user"].id, token_hash="h"),
        raw_token="tok",
    )
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = _override_nm_db
    app.dependency_overrides[settings_dep] = lambda: replace(
        get_settings(),
        non_motor_storage_bucket="risklocker-nonmotor-pdfs",
        require_malware_scanner=False,
    )

    try:
        client = TestClient(app)

        # 1. Create session
        created = client.post(
            "/api/non-motor/sessions",
            json={"title": "Meridian Fire Renewal 2026", "policy_class": "Fire & Property"},
        )
        assert created.status_code == 200
        sess_data = created.json()
        sid = sess_data["id"]
        assert sess_data["title"] == "Meridian Fire Renewal 2026"
        assert sess_data["uploaded_count"] == 0

        # 2. Upload Existing Policy PDF & Renewal Quotation PDF
        existing_pdf = _make_sample_pdf(["Existing Policy Page 1", "Existing Policy Page 2"])
        quote_pdf = _make_sample_pdf(["Renewal Quotation Page 1", "Renewal Quotation Page 2", "Page 3"])

        up1 = client.post(
            f"/api/non-motor/sessions/{sid}/documents/existing_policy",
            files={"file": ("existing_fire.pdf", existing_pdf, "application/pdf")},
        )
        assert up1.status_code == 200
        assert up1.json()["documents"]["existing_policy"]["page_count"] == 2
        assert up1.json()["documents"]["existing_policy"]["storage_bucket"] == "risklocker-nonmotor-pdfs"

        up2 = client.post(
            f"/api/non-motor/sessions/{sid}/documents/renewal_quotation",
            files={"file": ("quote_fire.pdf", quote_pdf, "application/pdf")},
        )
        assert up2.status_code == 200
        assert up2.json()["uploaded_count"] == 2
        assert up2.json()["documents"]["renewal_quotation"]["page_count"] == 3

        # 3. Stream PDF back inline from isolated Non-Motor bucket
        pdf_resp = client.get(f"/api/non-motor/sessions/{sid}/documents/existing_policy/pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content == existing_pdf

        # 4. Run synchronous mocked Vision extraction on both slots & verify saved comparison summary
        def _fake_vision(pdf_bytes: bytes, *, filename: str, slot: str, actor_user_id: str | None = None):
            if slot == "existing_policy":
                return (
                    {
                        "policy_summary": {
                            "insurer": "Insurer Alpha",
                            "total_sum_insured": "RM 10,000,000.00",
                            "total_payable": "RM 20,000.00",
                            "source_pages": [1],
                        },
                        "coverage_items": [{"title": "Building", "sum_insured": "RM 10,000,000.00", "page_number": 1}],
                        "premium_breakdown": {
                            "gross_premium": "RM 18,509.26",
                            "service_tax_amount": "RM 1,480.74",
                            "stamp_duty": "RM 10.00",
                            "total_payable": "RM 20,000.00",
                        },
                        "excesses_and_deductibles": [],
                        "clauses_and_warranties": [{"code": "F-01", "title": "Standard Fire Clause", "category": "clause", "summary": "Standard", "page_number": 2}],
                        "key_highlights": [],
                        "page_index": [],
                    },
                    {"math_verified": True, "total_pages": 2, "pages_scanned": 2, "total_tokens": 500},
                )
            return (
                {
                    "policy_summary": {
                        "insurer": "Insurer Alpha",
                        "total_sum_insured": "RM 11,000,000.00",
                        "total_payable": "RM 22,500.00",
                        "source_pages": [1],
                    },
                    "coverage_items": [{"title": "Building", "sum_insured": "RM 11,000,000.00", "page_number": 1}],
                    "premium_breakdown": {
                        "gross_premium": "RM 20,824.07",
                        "service_tax_amount": "RM 1,665.93",
                        "stamp_duty": "RM 10.00",
                        "total_payable": "RM 22,500.00",
                    },
                    "excesses_and_deductibles": [],
                    "clauses_and_warranties": [
                        {"code": "F-01", "title": "Standard Fire Clause", "category": "clause", "summary": "Standard", "page_number": 2},
                        {"code": "W-19", "title": "24/7 Guard Warranty", "category": "warranty", "summary": "New warranty", "page_number": 3},
                    ],
                    "key_highlights": ["Premium up RM 2,500"],
                    "page_index": [],
                },
                {"math_verified": True, "total_pages": 3, "pages_scanned": 3, "total_tokens": 620},
            )

        monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.extract_non_motor_pdf_with_vision", _fake_vision)
        monkeypatch.setattr(
            "app.non_motor.sessions.comparison_orchestrator.run_ai_semantic_comparison",
            lambda payloads, *, session_title, actor_user_id=None: (
                {
                    "executive_verdict": "Total Payable rose by RM 2,500.00 and 24/7 Guard Warranty W-19 was added.",
                    "crucial_findings": [
                        {
                            "id": "f1",
                            "severity": "critical",
                            "title": "Added 24/7 Guard Warranty",
                            "detail": "W-19 added in Renewal Quotation.",
                            "impact": "Verify site compliance.",
                            "target_label": "Total Payable",
                            "citations": [{"slot": "renewal_quotation", "page_number": 3}],
                        }
                    ],
                    "aligned_rows": [
                        {
                            "section": "pricing",
                            "label": "Total Payable",
                            "values": {"existing_policy": "RM 20,000.00", "renewal_quotation": "RM 22,500.00", "renewal_policy": None},
                            "status": "changed",
                            "citations": [{"slot": "renewal_quotation", "page_number": 1}],
                        }
                    ],
                    "clause_and_peril_diff": {
                        "omitted": [],
                        "added": [{"code": "W-19", "title": "24/7 Guard Warranty", "category": "warranty", "pair": "Existing → Quote"}],
                        "modified": [],
                        "equivalent_variants": [],
                        "matched_count": 1,
                    },
                    "missing_or_not_found": [{"item": "Insured BRN", "missing_in_slots": ["existing_policy", "renewal_quotation"], "severity": "info", "note": "Not printed"}],
                },
                {"slots_compared": ["existing_policy", "renewal_quotation"], "total_tokens": 300},
            ),
        )
        test_settings = replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs")
        with nm_factory() as sync_db:
            start_slot_extraction(sync_db, test_settings, session_id=sid, slot="existing_policy", actor_user_id=nm_staff.id, run_sync=True, auto_compare=False)
            start_slot_extraction(sync_db, test_settings, session_id=sid, slot="renewal_quotation", actor_user_id=nm_staff.id, run_sync=True, auto_compare=False)
            start_session_ai_comparison(sync_db, test_settings, session_id=sid, actor_user_id=nm_staff.id, run_sync=True)

        # Fresh read verifies persistence, Decimal deltas & saved AI semantic comparison
        fetched = client.get(f"/api/non-motor/sessions/{sid}")
        assert fetched.status_code == 200
        detail = fetched.json()
        assert detail["ready_count"] == 2
        assert detail["comparison_status"] == "ready"
        assert detail["comparison_summary"]["available"] is True
        deltas = {m["label"]: m["delta_formatted"] for m in detail["comparison_summary"]["metrics"]}
        assert deltas["Total Payable"] == "+RM 2,500.00"
        assert deltas["Sum Insured"] == "+RM 1,000,000.00"
        assert detail["comparison_summary"]["ai_comparison"]["clause_and_peril_diff"]["added"][0]["code"] == "W-19"

        # 4b. Legacy session-chat endpoints are removed (replaced by Non-Motor Copilot)
        assert client.post(f"/api/non-motor/sessions/{sid}/chat", json={"question": "What warranty was added?"}).status_code == 404
        assert client.get(f"/api/non-motor/sessions/{sid}/messages").status_code == 404

        # 5. Replace slot document cleanly (partial unique active slot check + resets comparison_status)
        replacement_pdf = _make_sample_pdf(["Replaced Quote"])
        rep = client.post(
            f"/api/non-motor/sessions/{sid}/documents/renewal_quotation",
            files={"file": ("quote_v2.pdf", replacement_pdf, "application/pdf")},
        )
        assert rep.status_code == 200
        assert rep.json()["documents"]["renewal_quotation"]["original_filename"] == "quote_v2.pdf"
        assert rep.json()["documents"]["renewal_quotation"]["extraction_status"] == "uploaded"
        assert rep.json()["comparison_status"] == "idle"

        # 6. Rename & delete session
        patch_res = client.patch(f"/api/non-motor/sessions/{sid}", json={"title": "Meridian Renamed", "notes": "Checked"})
        assert patch_res.status_code == 200
        assert patch_res.json()["title"] == "Meridian Renamed"
        assert patch_res.json()["notes"] == "Checked"

        # Motor-only user is blocked 403 on all Non-Motor session routes
        active_user_box["user"] = motor_only
        assert client.get("/api/non-motor/sessions").status_code == 403
        assert client.post("/api/non-motor/sessions", json={"title": "Blocked"}).status_code == 403

        active_user_box["user"] = nm_staff
        del_res = client.delete(f"/api/non-motor/sessions/{sid}")
        assert del_res.status_code == 200
        assert client.get(f"/api/non-motor/sessions/{sid}").status_code == 404
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_ai_fleet_non_motor_only_key_isolation_and_fallback(monkeypatch):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    accounts = [
        GeminiAccount(id="motor_1", key="AIzaMotorKey1234567890", label="Motor Key", status="ready", workload_scope="extraction_only"),
        GeminiAccount(id="shared_1", key="AIzaSharedKey123456789", label="Shared Key", status="ready", workload_scope="all"),
        GeminiAccount(id="cop_1", key="AIzaCopilotKey12345678", label="Copilot Key", status="ready", workload_scope="copilot_only"),
        GeminiAccount(id="nm_1", key="AIzaNonMotorKey1234567", label="Non-Motor Key", status="ready", workload_scope="non_motor_only"),
    ]
    fake_pool = SimpleNamespace(
        _parallel_models=("gemini-3.1-flash-lite", "gemini-3.5-flash-lite"),
        _max_rpd_per_key=480,
        sync_accounts=lambda db=None: None,
        get_accounts=lambda: list(accounts),
        get_all_keys=lambda: [a.key for a in accounts],
        record_success=lambda **kwargs: None,
        record_failure=lambda *args, **kwargs: None,
        get_last_error_message=lambda: None,
    )
    monkeypatch.setattr(gw_mod, "get_key_pool", lambda: fake_pool)

    gateway = GeminiFleetGateway(force_memory=True)

    # 1. Non-Motor strictly selects ONLY non_motor_only key for extraction, compare, and chat
    res_nm, _, _ = gateway.reserve_lane(estimated_tokens=5000, purpose="non_motor_extraction")
    assert res_nm is not None
    assert res_nm.account_id == "nm_1"
    gateway.commit_lane(res_nm, prompt_tokens=100, candidate_tokens=50, total_tokens=150, latency_ms=10, purpose="non_motor_extraction")

    res_cmp, _, _ = GeminiFleetGateway(force_memory=True).reserve_lane(estimated_tokens=3000, purpose="non_motor_compare")
    assert res_cmp is not None
    assert res_cmp.account_id == "nm_1"

    res_chat, _, _ = GeminiFleetGateway(force_memory=True).reserve_lane(estimated_tokens=2000, purpose="non_motor_chat")
    assert res_chat is not None
    assert res_chat.account_id == "nm_1"

    # 2. Motor extraction never uses non_motor_only or copilot_only
    seen_motor_accounts = set()
    for _ in range(2):
        res_m, _, _ = gateway.reserve_lane(estimated_tokens=2000, purpose="extraction")
        assert res_m is not None
        assert res_m.account_id in ("motor_1", "shared_1")
        seen_motor_accounts.add(res_m.account_id)
        gateway.commit_lane(res_m, prompt_tokens=50, candidate_tokens=10, total_tokens=60, latency_ms=10, purpose="extraction")
    assert seen_motor_accounts == {"motor_1", "shared_1"}

    # 3. Copilot never uses non_motor_only or extraction_only
    res_c, _, _ = gateway.reserve_lane(estimated_tokens=2000, purpose="copilot_agent")
    assert res_c is not None
    assert res_c.account_id == "cop_1"
    gateway.commit_lane(res_c, prompt_tokens=50, candidate_tokens=10, total_tokens=60, latency_ms=10, purpose="copilot_agent")

    # 4. Graceful fallback when zero non_motor_only keys exist: uses shared 'all' key (not extraction_only or copilot_only)
    accounts_no_nm = [a for a in accounts if a.id != "nm_1"]
    fake_pool.get_accounts = lambda: list(accounts_no_nm)
    gateway_fb = GeminiFleetGateway(force_memory=True)
    res_fb, _, _ = gateway_fb.reserve_lane(estimated_tokens=2000, purpose="non_motor_extraction")
    assert res_fb is not None
    assert res_fb.account_id == "shared_1"

    # 5. Governance summary tracks dedicated Non-Motor key & usage cleanly
    fake_pool.get_accounts = lambda: list(accounts)
    with db_factory() as db:
        from app.services.gemini_account_service import get_current_pt_cycle_date

        today_pt = get_current_pt_cycle_date()
        db.add(
            GeminiApiCallLog(
                account_id="nm_1",
                model="gemini-3.1-flash-lite",
                purpose="non_motor_extraction",
                status_code=200,
                is_success=True,
                total_tokens=1234,
                local_date=today_pt,
            )
        )
        db.commit()
        summary = gateway.get_copilot_governance_summary(db)
        assert summary["dedicated_non_motor_keys_count"] == 1
        assert summary["non_motor_rpd_used"] == 1
        assert summary["non_motor_tokens_today"] == 1234
        assert summary["non_motor_rpd_limit"] == 2 * 480
    engine.dispose()


def test_liberty_fire_enhanced_semantic_diff_and_decimal_math():
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.extraction import _merge_batch_results
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument

    existing_merged = _merge_batch_results(
        [
            {
                "policy_summary": {
                    "insurer": "Liberty General Insurance Berhad",
                    "policy_or_quote_no": "JBNAR-004156",
                    "document_type": "Policy Schedule",
                    "date_of_issue": "07/01/2026",
                    "account_code": "JBAN418",
                    "product_code": "F-01E",
                    "invoice_no": "RXTI2601000015",
                    "insured_name": "BCB HEIGHTS SDN. BHD.",
                    "policy_class": "Fire Enhanced",
                    "risk_location": "S36-02, S37-01, S37-02 & S38-02, Pusat Komersial Visi Medini",
                    "construction_class": "1A",
                    "occupied_as": "Office",
                    "piam_code": "1204",
                    "basic_rate": "0.032900%",
                    "period_from": "07/01/2026",
                    "period_to": "06/01/2027",
                    "total_sum_insured": "RM 1,000,000.00",
                    "total_payable": "RM 690.40",
                    "source_pages": [1, 2, 4],
                },
                "premium_breakdown": {
                    "gross_premium": "RM 630.00",
                    "service_tax_pct": "8.00%",
                    "service_tax_amount": "RM 50.40",
                    "stamp_duty": "RM 10.00",
                    "adjustment_amount": "RM 0.00",
                    "total_payable": "RM 690.40",
                    "page_number": 4,
                },
                "perils_covered": [
                    {"code": "FP006", "title": "Impact Damage - Including insured own vehicles", "page_number": 2},
                    {"code": "FP007", "title": "Bursting or Overflowing of Water Tanks Apparatus Or Pipes - Others", "page_number": 2},
                    {"code": "FP003", "title": "Storm, Tempest", "page_number": 2},
                    {"code": "FP012", "title": "Riot Strike and Malicious Damage - Other than Residential Properties", "page_number": 2},
                    {"code": "FP005C", "title": "Explosion - Non-industrial without boilers", "page_number": 2},
                ],
                "locations_and_risks": [
                    {"location_no": "1", "address_or_site": "Pusat Komersial Visi Medini", "occupancy_or_business": "Office", "page_number": 1}
                ],
                "dynamic_sections": [
                    {"section_title": "Fire Rating Specs", "rows": [{"label": "Basic Rate", "value": "0.032900%", "page_number": 1}]}
                ],
                "clauses_and_warranties": [
                    {"code": "FC002B", "title": "Removal of Debris (without separate sum insured)", "category": "clause", "page_number": 2},
                    {"code": "FC046", "title": "Radioactive/Nuclear Energy Risks Exclusion Clause", "category": "exclusion", "page_number": 2},
                    {"code": "FW1D", "title": "Restriction of Merchandise Warranty", "category": "warranty", "page_number": 2},
                    {"code": "FW26", "title": "Premium Warranty", "category": "warranty", "page_number": 2},
                    {"code": "F-PL1", "title": "Public Liability Extension (Limit: RM100,000)", "category": "extension", "page_number": 2},
                ],
            }
        ]
    )
    assert existing_merged.pop("_math_verified") is True
    assert len(existing_merged["perils_covered"]) == 5

    quote_merged = _merge_batch_results(
        [
            {
                "policy_summary": {
                    "insurer": "Liberty General Insurance Berhad",
                    "policy_or_quote_no": "QUOF00009220",
                    "document_type": "Quotation",
                    "date_of_issue": "11/11/2026",
                    "account_code": "JBAN418",
                    "insured_name": "BCB HEIGHTS SDN. BHD.",
                    "policy_class": "FIRE MATERIAL DAMAGE (ENHANCED)",
                    "risk_location": "S36-02, S37-01, S37-02 & S38-02, Pusat Komersial Visi Medini",
                    "construction_class": "1A",
                    "occupied_as": "Office Buildings and contents - with not more than 50 of the total floor area occupied for retail trading purposes",
                    "piam_code": "1204",
                    "period_from": "07/01/2027",
                    "period_to": "06/01/2028",
                    "total_sum_insured": "RM 1,000,000.00",
                    "total_payable": "RM 690.40",
                    "source_pages": [1, 2],
                },
                "premium_breakdown": {
                    "gross_premium": "RM 630.00",
                    "service_tax_pct": "8.00%",
                    "service_tax_amount": "RM 50.40",
                    "stamp_duty": "RM 10.00",
                    "adjustment_amount": "RM 0.00",
                    "total_payable": "RM 690.40",
                    "page_number": 1,
                },
                "perils_covered": [
                    {"code": "FP003", "title": "STORM, TEMPEST", "page_number": 2},
                    {"code": "FP005C", "title": "EXPLOSION - NON-INDUSTRIAL WITHOUT BOILERS", "page_number": 2},
                    {"code": "FP006B", "title": "IMPACT DAMAGE - INCLUDING INSURED OWN VEHICLES", "page_number": 2},
                    {"code": "FP007B", "title": "BURSTING OR OVERFLOWING OF WATER TANKS APPARATUS OR PIPES - OTHERS", "page_number": 2},
                    {"code": "FP012B", "title": "RIOT STRIKE AND MALICIOUS DAMAGE - OTHER THAN RESIDENTIAL PROPERTIES", "page_number": 2},
                ],
                "clauses_and_warranties": [
                    {"code": "FC002B", "title": "REMOVAL OF DEBRIS (WITHOUT SEPARATE SUM INSURED)", "category": "clause", "page_number": 2},
                    {"code": "FC010", "title": "COMPUTER SYSTEMS RECORDS", "category": "clause", "page_number": 2},
                    {"code": "FC023", "title": "BRAND, LABEL AND TRADEMARK CLAUSE", "category": "clause", "page_number": 2},
                    {"code": "FC030", "title": "VEHICLE LOAD CLAUSE", "category": "clause", "page_number": 2},
                    {"code": "FC046", "title": "RADIOACTIVE/NUCLEAR ENERGY RISKS EXCLUSION CLAUSE", "category": "exclusion", "page_number": 2},
                    {"code": "FW1D", "title": "RESTRICTION OF MERCHANDISE WARRANTY", "category": "warranty", "page_number": 2},
                    {"code": "FW26", "title": "PREMIUM WARRANTY", "category": "warranty", "page_number": 2},
                    {"code": "F-PL1", "title": "PUBLIC LIABILITY EXTENSION (LIMIT: RM100,000)", "category": "extension", "page_number": 2},
                ],
            }
        ]
    )
    assert quote_merged.pop("_math_verified") is True

    # Also verify Case B checkbox quotation math (MYR 75 + 6 + 10 = 91.00)
    checkbox_merged = _merge_batch_results(
        [
            {
                "policy_summary": {"total_sum_insured": "MYR 130,000.00", "total_payable": "MYR 91.00"},
                "premium_breakdown": {
                    "gross_premium": "MYR 75.00",
                    "service_tax_amount": "MYR 6.00",
                    "stamp_duty": "MYR 10.00",
                    "total_payable": "MYR 91.00",
                },
                "perils_covered": [
                    {"title": "Explosion - Non-industrial without boilers", "page_number": 2},
                    {"title": "Impact damage - including insured's own vehicle", "excess_note": "RM250 on each & every loss", "page_number": 2},
                    {"title": "Riot, strike & malicious damage (non-residential)", "page_number": 2},
                ],
            }
        ]
    )
    assert checkbox_merged.pop("_math_verified") is True

    doc1 = NonMotorSessionDocument(
        id="d1",
        session_id="s1",
        slot="existing_policy",
        original_filename="existing.pdf",
        storage_bucket="risklocker-nonmotor-pdfs",
        object_key="k1",
        sha256="a" * 64,
        extraction_status="ready",
        extracted_payload=existing_merged,
    )
    doc2 = NonMotorSessionDocument(
        id="d2",
        session_id="s1",
        slot="renewal_quotation",
        original_filename="quote.pdf",
        storage_bucket="risklocker-nonmotor-pdfs",
        object_key="k2",
        sha256="b" * 64,
        extraction_status="ready",
        extracted_payload=quote_merged,
    )
    comp = build_baseline_comparison_bundle({"existing_policy": doc1, "renewal_quotation": doc2, "renewal_policy": None})["comparison_summary"]
    assert comp["available"] is True
    assert len(existing_merged["locations_and_risks"]) == 1
    assert len(existing_merged["dynamic_sections"]) == 1
    assert not any("BRN" in item["field_or_item"] for item in existing_merged["not_found_or_missing"])

    field_map = {r["label"]: r for r in comp["field_diffs"]}
    assert field_map["Policy Period"]["changed"] is True
    assert field_map["Occupied As"]["changed"] is True
    assert field_map["Total Sum Insured"]["changed"] is False
    assert field_map["Total Payable"]["changed"] is False


def test_non_motor_rich_ai_comparison_normalization():
    from app.non_motor.comparison.ai_semantic_review import _normalize_ai_comparison

    normalized = _normalize_ai_comparison(
        {
            "executive_verdict": "Quote keeps RM 1M cover with 3 new extensions.",
            "whats_better": ["Added Computer Systems Records (FC010)"],
            "whats_worse_or_risky": ["Basic Rate not printed on quote"],
            "broker_action_items": ["Confirm excess figures under FC041 before binding"],
            "client_summary_draft": "Hi client, your renewal quote keeps the same RM 690.40 premium.",
        }
    )
    assert normalized["whats_better"] == ["Added Computer Systems Records (FC010)"]
    assert normalized["whats_worse_or_risky"] == ["Basic Rate not printed on quote"]
    assert normalized["broker_action_items"] == ["Confirm excess figures under FC041 before binding"]
    assert "RM 690.40" in normalized["client_summary_draft"]


def test_clause_normalization_chargeable_perils_and_rolling_eta():
    from app.non_motor.extraction.batch_merger import merge_extraction_batches
    from app.non_motor.extraction.clause_classifier import (
        classify_clause_charge_type,
        extract_clause_family_prefix,
        normalize_clause_category,
        normalize_clause_code,
    )
    from app.non_motor.extraction.page_triage import compute_rolling_batch_eta

    assert normalize_clause_code("fpo12b ") == "FP012B"
    assert extract_clause_family_prefix("FP006B") == "FP006"
    assert normalize_clause_category(None, title="Premium Warranty") == "warranty"

    for code in ("FP003", "FP005A", "FP006B", "FP008V", "FP008B", "FP012B", "FPO12B", "FP013", "FEA01"):
        res = classify_clause_charge_type(code)
        assert res["charge_type"] == "chargeable", f"{code} should be chargeable"

    strict_rules = [{"code": "FP006B", "normalized_code": "FP006B", "aliases": [], "charge_type": "chargeable", "match_base_prefix": False, "is_active": True}]
    strict_res = classify_clause_charge_type("FP006", "Impact Damage", rules=strict_rules)
    assert strict_res["charge_type"] != "chargeable"
    assert strict_res["rule_matched"] is False

    prefix_rules = [{"code": "FP006B", "normalized_code": "FP006B", "aliases": [], "charge_type": "chargeable", "match_base_prefix": True, "is_active": True}]
    prefix_res = classify_clause_charge_type("FP006", "Impact Damage", rules=prefix_rules)
    assert prefix_res["charge_type"] == "chargeable"
    assert prefix_res["canonical_code"] == "FP006B"
    assert prefix_res["rule_matched"] is True

    rolling = compute_rolling_batch_eta(completed_batches=2, total_batches=4, elapsed_sec=5.4, historical_sec_per_batch=3.0)
    assert rolling["sec_per_batch"] == 2.7
    assert rolling["eta_seconds"] == 5

    seeded = compute_rolling_batch_eta(completed_batches=0, total_batches=4, elapsed_sec=0.0, historical_sec_per_batch=3.0)
    assert seeded["sec_per_batch"] == 3.0
    assert seeded["eta_seconds"] == 12

    merged, confirmed = merge_extraction_batches(
        [
            {
                "policy_summary": {"insurer": "Liberty", "policy_or_quote_no": "P-1"},
                "locations_and_risks": [{"location_no": "Loc 01", "address_or_site": "Lot 12", "page_number": 1}],
                "perils_covered": [{"code": "FPO12B", "title": "Storm & Flood", "page_number": 1}],
            }
        ],
        page_count=1,
        triage_meta={},
        clause_rules=strict_rules,
    )
    assert merged["policy_summary"]["location_no"] == "Loc 01"
    assert "summary" in confirmed and "perils" in confirmed


def test_unified_baseline_diff_ten_must_checks_and_critical_perils():
    from decimal import Decimal

    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.extraction.clause_classifier import DEFAULT_CHARGEABLE_RULES

    existing_payload = {
        "policy_summary": {
            "policy_or_quote_no": "JKW000237/26-01",
            "location_no": "Loc 01",
            "risk_location": "Lot 453, Jalan Industri, 81100 Johor Bahru",
            "occupied_as": "Warehouse",
            "piam_code": "1204",
            "period_from": "01/01/2026",
            "period_to": "31/12/2026",
            "total_sum_insured": "RM 2,000,000.00",
            "total_payable": "RM 7,397.20",
        },
        "premium_breakdown": {
            "gross_premium": "RM 6,840.00",
            "service_tax_amount": "RM 547.20",
            "stamp_duty": "RM 10.00",
            "total_payable": "RM 7,397.20",
        },
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 2,000,000.00"}],
        "perils_covered": [{"code": "FPO12B", "title": "Flood / Storm & Tempest Peril"}],
        "clauses_and_warranties": [
            {"code": "FW26", "title": "Premium Warranty", "category": "warranty"},
            {"code": "FC010", "title": "Computer Systems Records", "category": "clause"},
        ],
    }
    quote_payload = {
        "policy_summary": {
            "policy_or_quote_no": "Q-2027-01",
            "location_no": "Loc 02",
            "risk_location": "Jalan Industri, 81100 Johor Bahru",
            "occupied_as": "Warehouse",
            "piam_code": "1204",
            "period_from": "01/01/2027",
            "period_to": "31/12/2027",
            "total_sum_insured": "RM 2,000,000.00",
            "total_payable": "RM 7,559.20",
        },
        "premium_breakdown": {
            "gross_premium": "RM 6,990.00",
            "service_tax_amount": "RM 559.20",
            "stamp_duty": "RM 10.00",
            "total_payable": "RM 7,559.20",
        },
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 2,000,000.00"}],
        "perils_covered": [],
        "clauses_and_warranties": [],
    }

    bundle = build_baseline_comparison_bundle(
        {"existing_policy": existing_payload, "renewal_quotation": quote_payload, "renewal_policy": None},
        DEFAULT_CHARGEABLE_RULES,
    )
    rows = bundle["must_check_rows"]
    assert len(rows) == 11
    assert [r["key"] for r in rows] == [
        "policy_period",
        "location_no",
        "situation_of_risk",
        "construction_class",
        "occupied_as",
        "piam_code",
        "property_insured_items",
        "sum_insured_totals",
        "gross_premium",
        "total_due",
        "chargeable_perils",
    ]
    mc_map = {r["key"]: r for r in rows}
    assert mc_map["policy_period"]["status"] == "match"
    assert mc_map["location_no"]["status"] == "mismatch"
    assert mc_map["situation_of_risk"]["status"] == "mismatch"
    assert bundle["financial_totals"]["deltas"]["gross_premium"]["primary_delta"] == Decimal("150.00")

    peril_map = {r["canonical_code"] or r["title"]: r for r in bundle["peril_diffs"]}
    assert peril_map["FP012B"]["charge_type"] == "chargeable"
    assert peril_map["FP012B"]["severity"] == "critical"
    assert peril_map["FW26"]["severity"] == "attention"
    assert peril_map["FC010"]["severity"] == "info"

    quote_omitted_loc = {**quote_payload, "policy_summary": {**quote_payload["policy_summary"], "location_no": None}}
    bundle_omitted = build_baseline_comparison_bundle(
        {"existing_policy": existing_payload, "renewal_quotation": quote_omitted_loc, "renewal_policy": None},
        DEFAULT_CHARGEABLE_RULES,
    )
    omitted_mc = {r["key"]: r for r in bundle_omitted["must_check_rows"]}
    assert omitted_mc["location_no"]["status"] == "mismatch"


def test_policy_no_normalization_and_flexible_durations():
    from datetime import date

    from app.non_motor.domain.flexible_dates import (
        compute_duration_days,
        compute_expiry_info,
        format_duration_label,
        parse_flexible_policy_date,
    )
    from app.non_motor.domain.policy_identifiers import (
        extract_primary_policy_identifier,
        normalize_policy_no,
    )

    assert normalize_policy_no("  JKW000237/26\u221201 ") == "JKW000237/26-01"
    assert normalize_policy_no("JKW000237/26\u201301") == "JKW000237/26-01"
    assert normalize_policy_no("JKW000237/26\u201401") == "JKW000237/26-01"

    assert extract_primary_policy_identifier({"policy_summary": {"policy_or_quote_no": "POL-12"}}) == ("POL-12", "Policy No.")
    assert extract_primary_policy_identifier({"policy_summary": {"certificate_no": "CERT-99"}}) == ("CERT-99", "Certificate No.")
    assert extract_primary_policy_identifier({"policy_summary": {"document_no": "DOC-88"}}) == ("DOC-88", "Document No.")
    assert extract_primary_policy_identifier({}) == (None, None)

    assert parse_flexible_policy_date("01/01/2026") == date(2026, 1, 1)
    assert compute_duration_days(date(2026, 1, 1), date(2026, 1, 11)) == 11
    assert format_duration_label(9) == "9 days"
    assert format_duration_label(11) == "11 days"
    assert format_duration_label(14) == "2 weeks"
    assert format_duration_label(90) == "3 months"
    assert format_duration_label(365) == "1 year"

    ref = date(2026, 6, 1)
    assert compute_expiry_info(date(2026, 5, 30), today=ref)["urgency"] == "expired"
    assert compute_expiry_info(date(2026, 6, 15), today=ref)["urgency"] == "urgent_30"
    assert compute_expiry_info(date(2026, 7, 15), today=ref)["urgency"] == "issue_window_60"
    assert compute_expiry_info(date(2026, 8, 15), today=ref)["urgency"] == "prepare_90"
    assert compute_expiry_info(date(2026, 12, 1), today=ref)["urgency"] == "healthy"


def test_duplicate_policy_no_verification_warning_signoff_and_chaining(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)
    with nm_factory() as nm_seed:
        nm_seed.add(NonMotorPortalMeta(id=1, schema_stage="ledger_v3", notes="test"))
        nm_seed.commit()

    dev_actor = User(
        id="00000000-0000-0000-0000-000000000001",
        name="Dev Owner",
        email="dev@risklocker.test",
        role="dev",
        status="active",
        password_hash="x",
    )
    primary_db.add(dev_actor)
    primary_db.commit()

    nm_staff = create_user(
        primary_db,
        dev_actor,
        "nm.ledger@risklocker.test",
        "staff",
        name="NM Ledger Staff",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    bucket_store: dict[tuple[str, str], bytes] = {}

    class FakeSupabaseStorage:
        def __init__(self, settings=None, client=None, bucket=None):
            self._bucket = bucket or "risklocker-nonmotor-pdfs"

        def upload_pdf(self, object_key: str, data: bytes, *, max_bytes: int | None = None) -> StoredPdf:
            bucket_store[(self._bucket, object_key)] = data
            return StoredPdf(object_key=object_key, bucket=self._bucket, size_bytes=len(data), sha256="b" * 64, etag="e1")

        def download_bytes(self, object_key: str) -> bytes:
            return bucket_store[(self._bucket, object_key)]

    monkeypatch.setattr("app.non_motor.sessions.slot_document_service.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.get_nonmotor_engine", lambda _s=None: nm_engine)

    pol_by_file = {"p1.pdf": "JKW000237/26\u221201", "p2.pdf": "JKW000237/26-01"}

    def _fake_vision(pdf_bytes: bytes, *, filename: str, slot: str, actor_user_id: str | None = None):
        return (
            {
                "policy_summary": {
                    "insurer": "Liberty",
                    "policy_or_quote_no": pol_by_file[filename],
                    "insured_name": "KILANG PAPAN KLANG SDN BHD",
                    "policy_class": "Fire & Property",
                    "period_from": "01/01/2026",
                    "period_to": "11/01/2026",
                    "total_sum_insured": "RM 500,000.00",
                    "total_payable": "RM 1,180.00",
                },
                "premium_breakdown": {"gross_premium": "RM 1,083.33", "total_payable": "RM 1,180.00"},
            },
            {"math_verified": True, "total_pages": 1, "pages_scanned": 1, "total_tokens": 100},
        )

    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.extract_non_motor_pdf_with_vision", _fake_vision)

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    test_settings = replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs", require_malware_scanner=False)
    app.dependency_overrides[current_user] = lambda: nm_staff
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=nm_staff, session=AuthSession(id="sess-l", user_id=nm_staff.id, token_hash="h"), raw_token="tok"
    )
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = _override_nm_db
    app.dependency_overrides[settings_dep] = lambda: test_settings

    try:
        client = TestClient(app)
        s1 = client.post("/api/non-motor/sessions", json={"title": "Deal 1", "policy_class": "Fire & Property"}).json()["id"]
        s2 = client.post("/api/non-motor/sessions", json={"title": "Deal 2", "policy_class": "Fire & Property"}).json()["id"]

        pdf_bytes = _make_sample_pdf(["Fire Policy Schedule"])
        assert client.post(f"/api/non-motor/sessions/{s1}/documents/existing_policy", files={"file": ("p1.pdf", pdf_bytes, "application/pdf")}).status_code == 200
        assert client.post(f"/api/non-motor/sessions/{s2}/documents/existing_policy", files={"file": ("p2.pdf", pdf_bytes, "application/pdf")}).status_code == 200

        with nm_factory() as sync_db:
            start_slot_extraction(sync_db, test_settings, session_id=s1, slot="existing_policy", actor_user_id=nm_staff.id, run_sync=True, auto_compare=False)
            start_slot_extraction(sync_db, test_settings, session_id=s2, slot="existing_policy", actor_user_id=nm_staff.id, run_sync=True, auto_compare=False)

        d1 = client.get(f"/api/non-motor/sessions/{s1}").json()
        d2 = client.get(f"/api/non-motor/sessions/{s2}").json()
        assert d1["existing_policy_no_norm"] == "JKW000237/26-01"
        assert d1["existing_duration_label"] == "11 days"
        assert d2["existing_policy_no_norm"] is None
        assert len(d2["open_warnings"]) == 1
        warn = d2["open_warnings"][0]
        assert warn["warning_type"] == "duplicate_policy_no"
        assert warn["conflicting_session_id"] == s1

        res_warn = client.post(f"/api/non-motor/sessions/{s2}/warnings/{warn['id']}/resolve", json={"action": "resolve"})
        assert res_warn.status_code == 200
        assert res_warn.json()["open_warnings"] == []

        ledger = client.get("/api/non-motor/ledger")
        assert ledger.status_code == 200
        ledger_json = ledger.json()
        assert ledger_json["counts"]["all"] == 2
        assert "urgent_30" in ledger_json["counts"]
        assert "thresholds" in ledger_json

        v1 = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "quote_verified"})
        assert v1.status_code == 200
        assert v1.json()["quote_verified_by"] == "nm.ledger@risklocker.test"

        v2 = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "verified_complete"})
        assert v2.status_code == 200
        assert v2.json()["workflow_stage"] == "verified_complete"
        assert v2.json()["policy_verified_by"] == "nm.ledger@risklocker.test"

        chained = client.post(f"/api/non-motor/sessions/{s1}/chain-next-renewal")
        assert chained.status_code == 200
        ch_json = chained.json()
        assert ch_json["previous_session_id"] == s1
        assert ch_json["existing_policy_no"] == "JKW000237/26\u221201"
        assert ch_json["policy_class"] == "Fire & Property"
        assert ch_json["comparison_payload"] == {}
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_nonmotor_copilot_sql_guard_artifacts_preview_and_brain(monkeypatch):
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.non_motor.copilot.artifact_service import (
        create_direct_document_artifact,
        run_nm_sandbox_python,
    )
    from app.non_motor.copilot.react_agent import (
        _clear_nm_stream,
        _register_nm_stream,
        cancel_nm_stream,
    )
    from app.non_motor.copilot.sql_executor import (
        NM_ALLOWED_TABLES,
        NonMotorSQLGuardError,
        execute_nonmotor_readonly_sql,
        validate_nm_sql,
    )
    from app.shared.readonly_sql_validator import ReadOnlySQLViolation

    assert {
        "nm_sessions",
        "nm_session_documents",
        "nm_clause_rules",
        "nm_settings",
        "nm_verification_warnings",
        "nm_copilot_threads",
        "nm_copilot_messages",
        "nm_copilot_artifacts",
        "nm_copilot_memories",
        "nm_copilot_skills",
    }.issubset(NM_ALLOWED_TABLES)

    ok_sql = validate_nm_sql("SELECT id, existing_policy_no FROM nm_sessions LIMIT 10")
    assert "nm_sessions" in ok_sql

    for bad_sql in (
        "DELETE FROM nm_sessions",
        "UPDATE nm_sessions SET title = 'x'",
        "DROP TABLE nm_sessions",
        "INSERT INTO nm_sessions (id) VALUES ('1')",
        "SELECT 1; SELECT * FROM nm_sessions",
        "SELECT * FROM quotation_sessions",
        "SELECT * FROM users",
        "SELECT * FROM companies",
        "SELECT * FROM insurance_tenures",
    ):
        with pytest.raises(ReadOnlySQLViolation):
            validate_nm_sql(bad_sql)
        with pytest.raises(NonMotorSQLGuardError):
            execute_nonmotor_readonly_sql(None, bad_sql)  # type: ignore[arg-type]

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)

    dev_actor = User(
        id="00000000-0000-0000-0000-000000000001",
        name="Dev Owner",
        email="dev@risklocker.test",
        role="dev",
        status="active",
        password_hash="x",
    )
    primary_db.add(dev_actor)
    primary_db.commit()

    staff_a = create_user(
        primary_db,
        dev_actor,
        "nm.a@risklocker.test",
        "staff",
        name="NM Staff A",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    staff_b = create_user(
        primary_db,
        dev_actor,
        "nm.b@risklocker.test",
        "staff",
        name="NM Staff B",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    nm_admin = create_user(
        primary_db,
        dev_actor,
        "nm.admin@risklocker.test",
        "admin",
        name="NM Admin",
        portal_roles={"motor": "none", "non_motor": "admin"},
    )

    active_user_box = {"user": staff_a}

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[current_user] = lambda: active_user_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=active_user_box["user"],
        session=AuthSession(id="sess-cop", user_id=active_user_box["user"].id, token_hash="h"),
        raw_token="tok",
    )
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = _override_nm_db
    app.dependency_overrides[settings_dep] = lambda: replace(
        get_settings(),
        non_motor_storage_bucket="risklocker-nonmotor-pdfs",
        require_malware_scanner=False,
    )

    try:
        client = TestClient(app)

        # Create thread & execute valid read-only SQL against rl_nonmotor
        th_resp = client.post("/api/non-motor/copilot/threads", json={"title": "Audit Thread"})
        assert th_resp.status_code == 200
        thread_id = th_resp.json()["thread"]["id"]

        with nm_factory() as db_sess:
            q_res = execute_nonmotor_readonly_sql(db_sess, "SELECT id, title FROM nm_copilot_threads LIMIT 5")
            assert q_res["row_count"] == 1
            assert q_res["rows"][0]["title"] == "Audit Thread"

            md_art = create_direct_document_artifact(
                db_sess,
                thread_id=thread_id,
                owner_user_id=str(staff_a.id),
                filename="Audit.md",
                content="# Audit Report\n<script>alert(1)</script>\n- [x] Verified",
            )
            pdf_art = create_direct_document_artifact(
                db_sess,
                thread_id=thread_id,
                owner_user_id=str(staff_a.id),
                filename="Summary.pdf",
                content="# Renewal Summary\nTotal Due: RM 1,180.00",
            )
            sb_res = run_nm_sandbox_python(
                db_sess,
                thread_id=thread_id,
                owner_user_id=str(staff_a.id),
                code='(OUT_DIR / "out.txt").write_text("in=" + (IN_DIR / "seed.txt").read_text(), encoding="utf-8")',
                input_files={"seed.txt": b"42"},
            )
            db_sess.commit()

        assert sb_res["returncode"] == 0
        assert len(sb_res["artifacts"]) == 1

        # Markdown preview: 200, text/html, XSS escaped, semantic <h1>
        md_prev = client.get(f"/api/non-motor/copilot/artifacts/{md_art['id']}/preview")
        assert md_prev.status_code == 200
        assert "text/html" in md_prev.headers["content-type"]
        assert "<script>alert(1)</script>" not in md_prev.text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in md_prev.text
        assert "<h1>Audit Report</h1>" in md_prev.text

        # PDF preview: 200, application/pdf
        pdf_prev = client.get(f"/api/non-motor/copilot/artifacts/{pdf_art['id']}/preview")
        assert pdf_prev.status_code == 200
        assert "application/pdf" in pdf_prev.headers["content-type"]
        assert pdf_prev.content.startswith(b"%PDF")

        # Markdown download: 200, Content-Disposition attachment
        md_dl = client.get(f"/api/non-motor/copilot/artifacts/{md_art['id']}/download")
        assert md_dl.status_code == 200
        assert "attachment" in md_dl.headers.get("content-disposition", "").lower()

        # Cross-user isolation: another non-admin staff gets 403; Non-Motor Admin gets 200
        active_user_box["user"] = staff_b
        assert client.get(f"/api/non-motor/copilot/artifacts/{md_art['id']}/preview").status_code == 403
        assert client.get(f"/api/non-motor/copilot/artifacts/{md_art['id']}/download").status_code == 403

        active_user_box["user"] = nm_admin
        assert client.get(f"/api/non-motor/copilot/artifacts/{md_art['id']}/preview").status_code == 200

        # Brain memories & skills CRUD
        active_user_box["user"] = staff_a
        mem_c = client.post(
            "/api/non-motor/copilot/memories",
            json={"title": "Check FP012B", "content": "Always check flood peril", "category": "perils"},
        )
        assert mem_c.status_code == 200
        mem_id = mem_c.json()["id"]
        assert any(m["id"] == mem_id for m in client.get("/api/non-motor/copilot/memories").json()["memories"])
        assert client.delete(f"/api/non-motor/copilot/memories/{mem_id}").status_code == 200

        sk_c = client.post(
            "/api/non-motor/copilot/skills",
            json={"name": "Fire Check", "description": "Audit fire schedules", "instructions_markdown": "Check 10 points"},
        )
        assert sk_c.status_code == 200
        sk_id = sk_c.json()["id"]
        assert any(s["id"] == sk_id for s in client.get("/api/non-motor/copilot/skills").json()["skills"])
        assert client.delete(f"/api/non-motor/copilot/skills/{sk_id}").status_code == 200

        # Active stream cancel endpoint (/threads/{id}/cancel) stops & releases cleanly
        ev = _register_nm_stream(str(staff_a.id), thread_id=thread_id)
        assert not ev.is_set()
        cancel_res = client.post(f"/api/non-motor/copilot/threads/{thread_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["cancelled"] is True
        assert ev.is_set()
        _clear_nm_stream(str(staff_a.id), ev, thread_id=thread_id)
        assert cancel_nm_stream(str(staff_a.id), thread_id=thread_id) is False

        # Barrel snapshot reports non_motor_only reserve without touching extraction_only keys
        accounts = [
            GeminiAccount(id="m1", key="AIzaMotorKey1234567890", label="Motor Only", status="ready", workload_scope="extraction_only"),
            GeminiAccount(id="nm1", key="AIzaNonMotorKey1234567", label="NonMotor Reserve", status="ready", workload_scope="non_motor_only"),
        ]
        fake_pool = SimpleNamespace(
            _parallel_models=("gemini-3.1-flash-lite",),
            _max_rpd_per_key=480,
            sync_accounts=lambda db=None: None,
            get_accounts=lambda: list(accounts),
            get_all_keys=lambda: [a.key for a in accounts],
        )
        monkeypatch.setattr(gw_mod, "get_key_pool", lambda: fake_pool)
        barrels = GeminiFleetGateway(force_memory=True).get_non_motor_copilot_barrel_snapshot()
        assert len(barrels) == 1
        assert barrels[0]["account_id"] == "nm1"
        assert barrels[0]["scope"] == "non_motor_only"
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_nonmotor_trash_restore_purge_and_settings_clause_rules(monkeypatch):
    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)
    with nm_factory() as nm_seed:
        nm_seed.add(NonMotorPortalMeta(id=1, schema_stage="ledger_v3", notes="test"))
        nm_seed.commit()

    dev_actor = User(
        id="00000000-0000-0000-0000-000000000001",
        name="Dev Owner",
        email="dev@risklocker.test",
        role="dev",
        status="active",
        password_hash="x",
    )
    primary_db.add(dev_actor)
    primary_db.commit()

    nm_staff = create_user(
        primary_db,
        dev_actor,
        "nm.trash.staff@risklocker.test",
        "staff",
        name="NM Staff",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    nm_admin = create_user(
        primary_db,
        dev_actor,
        "nm.trash.admin@risklocker.test",
        "admin",
        name="NM Admin",
        portal_roles={"motor": "none", "non_motor": "admin"},
    )

    bucket_store: dict[tuple[str, str], bytes] = {}
    deleted_keys: list[tuple[str, str]] = []

    class FakeSupabaseStorage:
        def __init__(self, settings=None, client=None, bucket=None):
            self._bucket = bucket or "risklocker-nonmotor-pdfs"

        def upload_pdf(self, object_key: str, data: bytes, *, max_bytes: int | None = None) -> StoredPdf:
            bucket_store[(self._bucket, object_key)] = data
            return StoredPdf(object_key=object_key, bucket=self._bucket, size_bytes=len(data), sha256="c" * 64, etag="e1")

        def download_bytes(self, object_key: str) -> bytes:
            return bucket_store[(self._bucket, object_key)]

        def delete_pdf(self, object_key: str) -> None:
            deleted_keys.append((self._bucket, object_key))
            bucket_store.pop((self._bucket, object_key), None)

    monkeypatch.setattr("app.non_motor.sessions.slot_document_service.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.trash.trash_service.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.get_nonmotor_engine", lambda _s=None: nm_engine)
    monkeypatch.setattr(
        "app.non_motor.sessions.extraction_orchestrator.extract_non_motor_pdf_with_vision",
        lambda pdf_bytes, *, filename, slot, actor_user_id=None: (
            {
                "policy_summary": {
                    "insurer": "Liberty",
                    "policy_or_quote_no": "JKW-TRASH-01",
                    "insured_name": "TRASH RESTORE SDN BHD",
                    "policy_class": "Fire & Property",
                    "period_from": "01/01/2026",
                    "period_to": "31/12/2026",
                    "total_sum_insured": "RM 500,000.00",
                    "total_payable": "RM 1,000.00",
                },
                "premium_breakdown": {"gross_premium": "RM 916.67", "total_payable": "RM 1,000.00"},
            },
            {"math_verified": True, "total_pages": 1, "pages_scanned": 1, "total_tokens": 90},
        ),
    )

    active_user_box = {"user": nm_staff}

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    test_settings = replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs", require_malware_scanner=False)
    app.dependency_overrides[current_user] = lambda: active_user_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=active_user_box["user"],
        session=AuthSession(id="sess-trash", user_id=active_user_box["user"].id, token_hash="h"),
        raw_token="tok",
    )
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = _override_nm_db
    app.dependency_overrides[settings_dep] = lambda: test_settings

    try:
        client = TestClient(app)

        # 1. Create Deal A, upload & extract Policy No. JKW-TRASH-01, then soft-delete
        s_a = client.post("/api/non-motor/sessions", json={"title": "Deal A", "policy_class": "Fire & Property"}).json()["id"]
        pdf_bytes = _make_sample_pdf(["Liberty Policy Schedule"])
        assert client.post(f"/api/non-motor/sessions/{s_a}/documents/existing_policy", files={"file": ("a.pdf", pdf_bytes, "application/pdf")}).status_code == 200
        with nm_factory() as sync_db:
            start_slot_extraction(sync_db, test_settings, session_id=s_a, slot="existing_policy", actor_user_id=nm_staff.id, run_sync=True, auto_compare=False)
        assert client.get(f"/api/non-motor/sessions/{s_a}").json()["existing_policy_no_norm"] == "JKW-TRASH-01"

        assert client.delete(f"/api/non-motor/sessions/{s_a}").status_code == 200
        trash_list = client.get("/api/non-motor/trash")
        assert trash_list.status_code == 200
        assert any(s["id"] == s_a for s in trash_list.json()["sessions"])

        # 2. Create Deal B claiming the same Policy No. JKW-TRASH-01 while Deal A is in Trash
        s_b = client.post("/api/non-motor/sessions", json={"title": "Deal B", "policy_class": "Fire & Property"}).json()["id"]
        assert client.post(f"/api/non-motor/sessions/{s_b}/documents/existing_policy", files={"file": ("b.pdf", pdf_bytes, "application/pdf")}).status_code == 200
        with nm_factory() as sync_db:
            start_slot_extraction(sync_db, test_settings, session_id=s_b, slot="existing_policy", actor_user_id=nm_staff.id, run_sync=True, auto_compare=False)
        assert client.get(f"/api/non-motor/sessions/{s_b}").json()["existing_policy_no_norm"] == "JKW-TRASH-01"

        # 3. Restore Deal A -> must NOT fail with IntegrityError; must record non-blocking duplicate_policy_no warning
        restored = client.post(f"/api/non-motor/trash/sessions/{s_a}/restore")
        assert restored.status_code == 200
        assert restored.json()["ok"] is True
        restored_detail = client.get(f"/api/non-motor/sessions/{s_a}").json()
        assert restored_detail["existing_policy_no_norm"] is None
        assert any(w["warning_type"] == "duplicate_policy_no" and w["conflicting_session_id"] == s_b for w in restored_detail["open_warnings"])

        # 4. Soft-delete Deal A again -> staff cannot purge forever (403); Non-Motor Admin purges DB + storage
        assert client.delete(f"/api/non-motor/sessions/{s_a}").status_code == 200
        assert client.post("/api/non-motor/trash/delete-forever", json={"entity_type": "session", "entity_id": s_a}).status_code == 403

        active_user_box["user"] = nm_admin
        purged = client.post("/api/non-motor/trash/delete-forever", json={"entity_type": "session", "entity_id": s_a})
        assert purged.status_code == 200
        assert purged.json()["deleted"] == 1
        assert not any(s["id"] == s_a for s in client.get("/api/non-motor/trash").json()["sessions"])
        assert len(deleted_keys) == 1
        assert deleted_keys[0][0] == "risklocker-nonmotor-pdfs"

        # 5. Settings & Clause Rules CRUD (staff blocked 403 on all /settings endpoints; admin reads & persists thresholds + rule toggle)
        active_user_box["user"] = nm_staff
        assert client.get("/api/non-motor/settings").status_code == 403
        assert client.put("/api/non-motor/settings", json={"key": "renewal_thresholds", "value": {"prepare_days": 95, "issue_window_days": 65, "urgent_days": 25}}).status_code == 403
        assert client.post("/api/non-motor/settings/clause-rules", json={"code": "FP099B", "aliases": ["FPO99B"], "title": "Custom Test Peril", "charge_type": "chargeable", "match_base_prefix": True}).status_code == 403

        active_user_box["user"] = nm_admin
        assert client.get("/api/non-motor/settings").status_code == 200
        set_upd = client.put("/api/non-motor/settings", json={"key": "renewal_thresholds", "value": {"prepare_days": 95, "issue_window_days": 65, "urgent_days": 25}})
        assert set_upd.status_code == 200
        assert set_upd.json()["settings"]["renewal_thresholds"]["prepare_days"] == 95

        rule_create = client.post(
            "/api/non-motor/settings/clause-rules",
            json={"code": "FP099B", "aliases": ["FPO99B", "FP099-ALT"], "title": "Custom Test Peril", "charge_type": "chargeable", "match_base_prefix": True},
        )
        assert rule_create.status_code == 200
        created_rule = next(r for r in rule_create.json()["clause_rules"] if r["code"] == "FP099B")
        assert created_rule["match_base_prefix"] is True
        assert created_rule["aliases"] == ["FP099B", "FP099ALT"]

        rule_toggle = client.put(
            f"/api/non-motor/settings/clause-rules/{created_rule['id']}",
            json={"code": "FP099B", "aliases": ["FP099B", "FP099ALT"], "title": "Updated Test Peril", "charge_type": "chargeable", "match_base_prefix": False},
        )
        assert rule_toggle.status_code == 200
        toggled_rule = next(r for r in rule_toggle.json()["clause_rules"] if r["id"] == created_rule["id"])
        assert toggled_rule["match_base_prefix"] is False
        assert toggled_rule["title"] == "Updated Test Peril"

        rule_del = client.delete(f"/api/non-motor/settings/clause-rules/{created_rule['id']}")
        assert rule_del.status_code == 200
        assert not any(r["id"] == created_rule["id"] for r in rule_del.json()["clause_rules"])
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_portal_scoped_inbox_notifications():
    from app.services.notification_service import create_notification

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()

    dev_actor = User(
        id="00000000-0000-0000-0000-000000000001",
        name="Dev Owner",
        email="dev@risklocker.test",
        role="dev",
        status="active",
        password_hash="x",
    )
    primary_db.add(dev_actor)
    primary_db.commit()

    nm_admin = create_user(
        primary_db,
        dev_actor,
        "inbox.nm.admin@risklocker.test",
        "admin",
        name="NM Admin",
        portal_roles={"motor": "none", "non_motor": "admin"},
    )
    create_notification(primary_db, nm_admin.id, "renewal_alert", "Motor Renewal Due", "Motor vehicle ABC1234", portal="motor")
    create_notification(primary_db, nm_admin.id, "renewal_alert", "Fire Renewal Due", "Fire policy JKW-01", portal="non_motor")
    create_notification(primary_db, nm_admin.id, "role_change", "Access Updated", "Platform role updated", portal="platform")
    primary_db.commit()

    app.dependency_overrides[current_user] = lambda: nm_admin
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=nm_admin,
        session=AuthSession(id="sess-inbox", user_id=nm_admin.id, token_hash="h"),
        raw_token="tok",
    )
    app.dependency_overrides[get_db] = lambda: primary_db

    try:
        client = TestClient(app)

        nm_res = client.get("/api/notifications?portal=non_motor")
        assert nm_res.status_code == 200
        nm_portals = {n["portal"] for n in nm_res.json()["notifications"]}
        assert nm_portals == {"non_motor", "platform"}
        assert client.get("/api/notifications/unread-count?portal=non_motor").json()["unread_count"] == 2

        motor_res = client.get("/api/notifications?portal=motor")
        assert motor_res.status_code == 200
        assert {n["portal"] for n in motor_res.json()["notifications"]} == {"motor", "platform"}
        assert client.get("/api/notifications/unread-count?portal=motor").json()["unread_count"] == 2

        plat_res = client.get("/api/notifications?portal=platform")
        assert plat_res.status_code == 200
        assert {n["portal"] for n in plat_res.json()["notifications"]} == {"platform"}
        assert client.get("/api/notifications/unread-count?portal=platform").json()["unread_count"] == 1

        all_res = client.get("/api/notifications")
        assert all_res.status_code == 200
        assert {n["portal"] for n in all_res.json()["notifications"]} == {"motor", "non_motor", "platform"}
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()


def test_pdf_occurrence_finder_and_amendment_report_pair_isolation(monkeypatch):
    import fitz
    from app.non_motor.comparison.pdf_occurrence_finder import find_value_occurrences_in_pdf
    from app.non_motor.models import NonMotorBase, NonMotorSession, NonMotorSessionDocument

    pdf_doc = fitz.open()
    for pno in range(1, 15):
        page = pdf_doc.new_page()
        lines = [f"Page {pno}"]
        if pno == 1:
            lines.append("Situation of Risk: LOT 999 OLD WRONG ROAD, 79250 JOHOR")
        elif pno in (3, 14):
            lines.append("LOT 999 OLD WRONG ROAD, 79250 JOHOR")
        elif pno == 8:
            lines.append("Situation of Risk endorsed: LOT 999 OLD WRONG ROAD, 79250 JOHOR")
        page.insert_text((72, 72), "\n".join(lines))
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    # Real PDF text search resolves exact physical pages and NEVER leaks fake fallback_pages
    scan = find_value_occurrences_in_pdf(
        pdf_bytes,
        ["Situation of Risk", "ABSENT_FIELD_VALUE"],
        fallback_pages=[1, 2, 3],
        page_logs=[
            {"page_number": 1, "status": "read", "page_role": "policy_schedule", "detected_summary": "Situation of Risk: LOT 999"},
            {"page_number": 8, "status": "read", "page_role": "endorsement", "detected_summary": "Situation of Risk endorsed"},
        ],
    )
    assert scan["scanned"] is True
    assert scan["total_pages"] == 14
    assert [o["page"] for o in scan["matches"]["Situation of Risk"]] == [1, 8]
    assert all(o["exact"] is True for o in scan["matches"]["Situation of Risk"])
    assert scan["matches"]["ABSENT_FIELD_VALUE"] == []

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_db = sessionmaker(bind=nm_engine, expire_on_commit=False)()
    admin_user = User(id="u-nm-1", name="Admin", email="admin@risklocker.test", role="admin", status="active", password_hash="x")

    sid = "11111111-1111-4111-8111-000000000099"
    sess = NonMotorSession(id=sid, title="Amend Check Deal", policy_class="Fire", status="in_progress", workflow_stage="policy_uploaded")
    nm_db.add(sess)
    nm_db.flush()
    ex_payload = {
        "policy_summary": {"policy_or_quote_no": "POL-EX-1", "insured_name": "ACME SDN BHD", "location_no": "Loc 01", "risk_location": "LOT 453 CORRECT ROAD, 79250 JOHOR", "occupied_as": "Office", "piam_code": "1204", "period_from": "01/01/2026", "period_to": "31/12/2026", "total_sum_insured": "RM 1,000,000.00", "total_payable": "RM 1,000.00"},
        "premium_breakdown": {"gross_premium": "RM 916.67", "total_payable": "RM 1,000.00"},
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 1,000,000.00"}],
        "perils_covered": [{"code": "FP012B", "title": "Flood / Storm & Tempest"}],
        "clauses_and_warranties": [],
    }
    qt_payload = {
        "policy_summary": {"policy_or_quote_no": "QUO-2027-1", "insured_name": "ACME SDN BHD", "location_no": "Loc 01", "risk_location": "LOT 453 CORRECT ROAD, 79250 JOHOR", "occupied_as": "Office", "piam_code": "1204", "period_from": "01/01/2027", "period_to": "31/12/2027", "total_sum_insured": "RM 1,500,000.00", "total_payable": "RM 1,500.00"},
        "premium_breakdown": {"gross_premium": "RM 1,379.63", "total_payable": "RM 1,500.00"},
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 1,500,000.00"}],
        "perils_covered": [{"code": "FP012B", "title": "Flood / Storm & Tempest"}],
        "clauses_and_warranties": [],
    }
    rn_payload = {
        "policy_summary": {"policy_or_quote_no": "POL-RN-1", "insured_name": "ACME SDN BHD", "location_no": "Loc 01", "risk_location": "LOT 999 OLD WRONG ROAD, 79250 JOHOR", "occupied_as": "Office", "piam_code": "1204", "period_from": "01/01/2027", "period_to": "31/12/2027", "total_sum_insured": "RM 1,500,000.00", "total_payable": "RM 1,500.00", "source_pages": [1, 3, 8, 14]},
        "premium_breakdown": {"gross_premium": "RM 1,379.63", "total_payable": "RM 1,500.00"},
        "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 1,500,000.00"}],
        "perils_covered": [{"code": "FP012B", "title": "Flood / Storm & Tempest"}],
        "clauses_and_warranties": [],
        "page_logs": [{"page_number": p, "status": "read", "page_role": "schedule", "detected_summary": "LOT 999 OLD WRONG ROAD, 79250 JOHOR"} for p in (1, 3, 8, 14)],
    }
    for slot, fname, pay in (("existing_policy", "ex.pdf", ex_payload), ("renewal_quotation", "qt.pdf", qt_payload), ("renewal_policy", "rn.pdf", rn_payload)):
        nm_db.add(NonMotorSessionDocument(session_id=sess.id, slot=slot, original_filename=fname, storage_bucket="b", object_key=f"k/{slot}", file_size_bytes=100, sha256=slot[:1]*64, page_count=14, extraction_status="ready", extracted_payload=pay))
    nm_db.commit()

    monkeypatch.setattr("app.non_motor.comparison.amendment_report_builder.fetch_slot_pdf_bytes", lambda _db, _s, *, session_id, slot: (pdf_bytes, "rn.pdf"))
    app.dependency_overrides[current_user] = lambda: admin_user
    app.dependency_overrides[current_auth] = lambda: AuthContext(user=admin_user, session=AuthSession(id="s-am", user_id=admin_user.id, token_hash="h"), raw_token="tok")
    app.dependency_overrides[get_nonmotor_db] = lambda: nm_db
    try:
        client = TestClient(app)
        res = client.get(f"/api/non-motor/sessions/{sid}/amendment-report?pair=quote_vs_policy")
        assert res.status_code == 200
        body = res.json()
        assert body["pair"] == "quote_vs_policy"
        assert body["pdf_scanned"] is True
        fields = [i["field"] for i in body["issues"]]
        assert "Situation of Risk" in fields
        assert "Total Sum Insured" not in fields
        addr_issue = next(i for i in body["issues"] if i["field"] == "Situation of Risk")
        assert [o["page"] for o in addr_issue["occurrences"]] == [1, 3, 8, 14]
        assert "LOT 999 OLD WRONG ROAD" in body["email_text"]
        assert "Situation of Risk\t" in body["tsv_text"]
    finally:
        app.dependency_overrides.clear()
        nm_db.close()
        nm_engine.dispose()


def _setup_phase2_env(monkeypatch):
    from app.models.tables import AuthSession, Base, User
    from app.non_motor.models import NonMotorBase, NonMotorPortalMeta
    from app.services.auth_service import create_user
    from app.storage.supabase import StoredPdf

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)
    with nm_factory() as seed_db:
        seed_db.add(NonMotorPortalMeta(id=1, schema_stage="revisions_v4", notes="phase2"))
        seed_db.commit()

    dev_actor = User(id="00000000-0000-0000-0000-000000000002", name="Dev", email="dev@risklocker.test", role="dev", status="active", password_hash="x")
    primary_db.add(dev_actor)
    primary_db.commit()
    nm_admin = create_user(primary_db, dev_actor, "nm.p2@risklocker.test", "admin", name="Aisyah NM", portal_roles={"motor": "none", "non_motor": "admin"})
    nm_staff = create_user(primary_db, dev_actor, "nm.staff2@risklocker.test", "staff", name="Farid NM", portal_roles={"motor": "none", "non_motor": "staff"})
    motor_only = create_user(primary_db, dev_actor, "motor.p2@risklocker.test", "staff", name="Motor User", portal_roles={"motor": "staff", "non_motor": "none"})

    bucket_store: dict[tuple[str, str], bytes] = {}

    class FakeStorage:
        def __init__(self, settings=None, client=None, bucket=None):
            self._bucket = bucket or "risklocker-nonmotor-pdfs"

        def upload_pdf(self, object_key: str, data: bytes, *, max_bytes: int | None = None) -> StoredPdf:
            bucket_store[(self._bucket, object_key)] = data
            return StoredPdf(object_key=object_key, bucket=self._bucket, size_bytes=len(data), sha256="a" * 64, etag="e1")

        def download_bytes(self, object_key: str) -> bytes:
            return bucket_store[(self._bucket, object_key)]

        def delete_pdf(self, object_key: str) -> None:
            bucket_store.pop((self._bucket, object_key), None)

    monkeypatch.setattr("app.non_motor.sessions.slot_document_service.SupabaseStorage", FakeStorage)
    monkeypatch.setattr("app.non_motor.sessions.smart_slot_service.SupabaseStorage", FakeStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.SupabaseStorage", FakeStorage)
    monkeypatch.setattr("app.non_motor.trash.trash_service.SupabaseStorage", FakeStorage)
    monkeypatch.setattr("app.non_motor.trash.trash_bulk_service.SupabaseStorage", FakeStorage)
    monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.get_nonmotor_engine", lambda _s=None: nm_engine)
    monkeypatch.setattr("app.non_motor.sessions.comparison_orchestrator.get_nonmotor_engine", lambda _s=None: nm_engine)

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[current_user] = lambda: nm_admin
    app.dependency_overrides[current_auth] = lambda: AuthContext(user=nm_admin, session=AuthSession(id="s-p2", user_id=nm_admin.id, token_hash="h"), raw_token="tok")
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = _override_nm_db
    return primary_engine, primary_db, nm_engine, nm_factory, nm_admin, nm_staff, motor_only


def test_nonmotor_phase2_revisions_undo_auto_rollover_and_cycle_uniqueness(monkeypatch):
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument

    primary_engine, primary_db, nm_engine, nm_factory, *_ = _setup_phase2_env(monkeypatch)
    sample_pdf = _make_sample_pdf(["Fire Policy JKW000237/26-01"])
    try:
        client = TestClient(app)
        s1 = client.post("/api/non-motor/sessions", json={"title": "Cycle Test", "policy_class": "Fire"}).json()["id"]
        assert client.post(f"/api/non-motor/sessions/{s1}/documents/existing_policy", files={"file": ("ex1.pdf", sample_pdf, "application/pdf")}).status_code == 200
        assert client.post(f"/api/non-motor/sessions/{s1}/documents/renewal_quotation", files={"file": ("qt1.pdf", sample_pdf, "application/pdf")}).status_code == 200
        assert client.post(f"/api/non-motor/sessions/{s1}/documents/renewal_policy", files={"file": ("rn1.pdf", sample_pdf, "application/pdf")}).status_code == 200

        with nm_factory() as db:
            for doc in db.scalars(select(NonMotorSessionDocument).where(NonMotorSessionDocument.session_id == s1, NonMotorSessionDocument.deleted_at.is_(None))).all():
                doc.extraction_status = "ready"
                if doc.slot == "existing_policy":
                    doc.extracted_payload = {
                        "policy_summary": {"policy_or_quote_no": "JKW000237/26-01", "insured_name": "ALPHA MFG SDN BHD", "interested_parties": "MAYBANK BERHAD", "period_from": "01/01/2026", "period_to": "31/12/2026", "total_sum_insured": "RM 1,000,000.00"},
                        "locations_and_risks": [{"location_no": "1", "address_or_site": "Lot 1"}, {"location_no": "2", "address_or_site": "Lot 2"}],
                        "premium_breakdown": {"gross_premium": "RM 1,000.00", "total_payable": "RM 1,090.00"},
                    }
                elif doc.slot == "renewal_quotation":
                    doc.extracted_payload = {"policy_summary": {"policy_or_quote_no": "Q-2027-01", "insured_name": "ALPHA MFG SDN BHD", "period_from": "01/01/2027", "period_to": "31/12/2027"}, "premium_breakdown": {"gross_premium": "RM 1,000.00", "total_payable": "RM 1,090.00"}}
                else:
                    doc.extracted_payload = {"policy_summary": {"policy_or_quote_no": "JKW000237/26-01", "insured_name": "ALPHA MFG SDN BHD", "period_from": "01/01/2027", "period_to": "31/12/2027"}, "premium_breakdown": {"gross_premium": "RM 1,000.00", "total_payable": "RM 1,090.00"}}
            db.commit()

        assert client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "quote_verified"}).json()["workflow_stage"] == "quote_verified"

        # Replace Quote -> revision_number increments to 2, old Rev 1 moves to Trash with delete_reason='replaced_revision', stale quote signoff resets
        rep = client.post(f"/api/non-motor/sessions/{s1}/documents/renewal_quotation", files={"file": ("qt_rev2.pdf", sample_pdf, "application/pdf")})
        assert rep.status_code == 200
        rep_json = rep.json()
        assert rep_json["documents"]["renewal_quotation"]["revision_number"] == 2
        assert rep_json["quote_verified_at"] is None
        assert rep_json["workflow_stage"] == "policy_uploaded"

        trash_docs = client.get("/api/non-motor/trash").json()["documents"]
        assert len(trash_docs) == 1
        assert trash_docs[0]["revision_number"] == 1
        assert trash_docs[0]["delete_reason"] == "replaced_revision"
        assert trash_docs[0]["has_active_slot_doc"] is True

        # Verify Quote -> Re-open Quote Check -> Verify Quote -> Approve Issued Policy (auto_chain_next_renewal=True)
        client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "quote_verified"})
        reopened = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "quote_uploaded"}).json()
        assert reopened["workflow_stage"] == "quote_uploaded"
        assert reopened["quote_verified_at"] is None

        client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "quote_verified"})
        approved = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "verified_complete", "auto_chain_next_renewal": True}).json()
        assert approved["workflow_stage"] == "verified_complete"
        next_id = approved["next_session_id"]
        assert next_id is not None

        # Next cycle shares master policy no. with 2027-12-31 expiry -> zero duplicate warnings!
        next_detail = client.get(f"/api/non-motor/sessions/{next_id}").json()
        assert next_detail["previous_session_id"] == s1
        assert next_detail["existing_policy_no"] == "JKW000237/26-01"
        assert next_detail["existing_period_to"] == "2027-12-31"
        assert next_detail["open_warnings"] == []

        # Idempotent chain-next-renewal returns the exact same next_id
        assert client.post(f"/api/non-motor/sessions/{s1}/chain-next-renewal").json()["id"] == next_id

        # Unlock Policy -> Mark Not Renewing -> Reactivate
        unlocked = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "policy_uploaded"}).json()
        assert unlocked["workflow_stage"] == "policy_uploaded"
        assert unlocked["policy_verified_at"] is None
        nr = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "not_renewing"}).json()
        assert nr["workflow_stage"] == "not_renewing"
        assert len(client.get("/api/non-motor/ledger?urgency=not_renewing").json()["sessions"]) == 1
        assert all(x["id"] != s1 for x in client.get("/api/non-motor/ledger").json()["sessions"])
        react = client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "reactivate"}).json()
        assert react["workflow_stage"] == "policy_uploaded"
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_nonmotor_phase2_ledger_pic_bulk_and_trash_overhaul(monkeypatch):
    primary_engine, primary_db, nm_engine, _nm_factory, nm_admin, nm_staff, motor_only = _setup_phase2_env(monkeypatch)
    sample_pdf = _make_sample_pdf(["Doc"])
    try:
        client = TestClient(app)
        pics = client.get("/api/non-motor/pics").json()["pics"]
        pic_ids = {p["id"] for p in pics}
        assert str(nm_admin.id) in pic_ids and str(nm_staff.id) in pic_ids
        assert str(motor_only.id) not in pic_ids

        s1 = client.post("/api/non-motor/sessions", json={"title": "Bulk Deal 1"}).json()["id"]
        s2 = client.post("/api/non-motor/sessions", json={"title": "Bulk Deal 2"}).json()["id"]
        client.post(f"/api/non-motor/sessions/{s1}/documents/renewal_quotation", files={"file": ("q1.pdf", sample_pdf, "application/pdf")})
        client.post(f"/api/non-motor/sessions/{s1}/verify-stage", json={"stage": "quote_verified"})
        # Replace once -> Rev 1 goes to trash with replaced_revision
        client.post(f"/api/non-motor/sessions/{s1}/documents/renewal_quotation", files={"file": ("q2.pdf", sample_pdf, "application/pdf")})

        assigned = client.patch(f"/api/non-motor/sessions/{s1}/pic", json={"assigned_pic_user_id": str(nm_staff.id)}).json()
        assert assigned["assigned_pic_name"] == "Farid NM"

        assert client.post("/api/non-motor/sessions/bulk", json={"session_ids": [s1, s2], "action": "assign_pic", "assigned_pic_user_id": str(nm_admin.id)}).json()["affected_count"] == 2
        assert client.post("/api/non-motor/sessions/bulk", json={"session_ids": [s2], "action": "mark_not_renewing"}).json()["affected_count"] == 1
        assert client.get(f"/api/non-motor/sessions/{s2}").json()["workflow_stage"] == "not_renewing"

        # Restore Rev 1 over Rev 2 -> swaps Rev 2 to trash ('restored_swap') and clears stale sign-offs
        trash = client.get("/api/non-motor/trash").json()
        old_doc_id = trash["documents"][0]["id"]
        swap_res = client.post(f"/api/non-motor/trash/documents/{old_doc_id}/restore").json()
        assert swap_res["swapped_active"] is True
        trash_after = client.get("/api/non-motor/trash").json()["documents"]
        assert trash_after[0]["delete_reason"] == "restored_swap"

        # Bulk move to trash + bulk restore + bulk delete forever
        assert client.post("/api/non-motor/sessions/bulk", json={"session_ids": [s2], "action": "move_to_trash"}).json()["affected_count"] == 1
        assert client.post("/api/non-motor/trash/bulk-restore", json={"items": [{"entity_type": "session", "entity_id": s2}]}).json()["restored"] == 1
        assert client.post("/api/non-motor/sessions/bulk", json={"session_ids": [s2], "action": "move_to_trash"}).json()["affected_count"] == 1
        assert client.post("/api/non-motor/trash/bulk-delete-forever", json={"items": [{"entity_type": "session", "entity_id": s2}]}).json()["deleted"] == 1
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_nonmotor_zero_regex_native_pdf_triage_logs_and_endorsement_math(monkeypatch):
    import ast
    import fitz
    from pathlib import Path
    from app.non_motor.extraction.batch_merger import merge_extraction_batches
    from app.non_motor.extraction.page_telemetry import build_sub_pdf, count_pdf_pages
    from app.non_motor.extraction.page_triage import triage_operative_pages
    from app.non_motor.extraction.vision_runner import extract_non_motor_pdf_with_vision
    from app.services.ai_fleet_gateway import estimate_payload_tokens

    # 1. Automated AST Zero-Regex & Scoped Layout-Text Guard on Non-Motor Extraction + Comparison
    repo_root = Path(__file__).resolve().parents[2]
    allowed_get_text = {"page_telemetry.py", "page_grounder.py", "pdf_occurrence_finder.py"}
    for subpkg in ("extraction", "comparison"):
        for pyf in (repo_root / "backend" / "app" / "non_motor" / subpkg).glob("*.py"):
            src = pyf.read_text(encoding="utf-8")
            if pyf.name not in allowed_get_text:
                assert ".get_text(" not in src, f"Forbidden PyMuPDF text dump in {pyf.name}"
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    assert all(a.name != "re" for a in node.names), f"Forbidden `import re` in {pyf.name}"
                elif isinstance(node, ast.ImportFrom):
                    assert node.module != "re", f"Forbidden `from re` in {pyf.name}"

    # 2. Verify inlineData PDF token estimation in Fleet Gateway
    pdf_tok = estimate_payload_tokens({"contents": [{"role": "user", "parts": [{"inlineData": {"mimeType": "application/pdf", "data": "A" * 120_000}}]}]})
    assert pdf_tok >= 1_000

    # 3. Build a 16-page endorsement-stacked commercial Fire PDF
    doc = fitz.open()
    for pno in range(1, 17):
        pg = doc.new_page(width=595, height=842)
        lines = [f"Commercial Policy Packet Page {pno}"]
        if pno == 1:
            lines.append("JKF000133/25-01 Endorsement *003 BCB BERHAD Plot 1 & Plot 2(B)")
        elif pno == 4:
            lines.append("Gross Premium RM 16,482.26 Service Tax RM 1,318.58 Stamp Duty RM 10.00 Total Payable RM 17,810.85")
        elif pno == 5:
            lines.append("1.01 On Building Sum Insured RM 13,400,618.47 C1A Brick")
        elif pno == 6:
            lines.append("P003 Storm & Tempest Rate 0.005250 Premium 703.53")
        pg.insert_text((50, 80), "\n".join(lines))
    pdf_bytes = doc.tobytes()
    doc.close()
    assert count_pdf_pages(pdf_bytes) == 16
    assert count_pdf_pages(build_sub_pdf(pdf_bytes, [1, 4, 16])) == 3

    calls: list[dict] = []

    class FakeGateway:
        def execute_gemini_request(self, *, payload, purpose, telemetry_log=None, **kwargs):
            calls.append(payload)
            if telemetry_log is not None:
                telemetry_log.append({"stage": purpose, "model": "gemini-3.5-flash-lite", "slot_id": "key1__gemini-3.5-flash-lite", "status_code": 200, "is_success": True, "total_tokens": 1200, "latency_ms": 410})
            txt = "\n".join(str(p.get("text") or "") for p in payload["contents"][0]["parts"] if isinstance(p, dict) and "text" in p)
            if "visually mapping pages" in txt:
                return {
                    "pages": [
                        {"page_number": 1, "page_type": "endorsement", "has_deal_specific_data": True, "brief_label": "Endorsement *003 (RM 0.00)"},
                        {"page_number": 4, "page_type": "policy_schedule", "has_deal_specific_data": True, "brief_label": "Base Schedule"},
                        {"page_number": 11, "page_type": "promotional_marketing_brochure", "has_deal_specific_data": False, "brief_label": "Promo Flyer"},
                        {"page_number": 12, "page_type": "boilerplate_wording", "has_deal_specific_data": False, "brief_label": "Clause Wording"},
                        {"page_number": 13, "page_type": "boilerplate_wording", "has_deal_specific_data": False, "brief_label": "Clause Wording"},
                        {"page_number": 14, "page_type": "boilerplate_wording", "has_deal_specific_data": False, "brief_label": "Clause Wording"},
                        {"page_number": 16, "page_type": "premium_and_invoice", "has_deal_specific_data": True, "brief_label": "Tax Invoice"},
                    ]
                }
            if "ZERO-SHOT DOCUMENT CLASSIFIER" in txt:
                return {
                    "document_category": "non_motor_schedule",
                    "category_reason": None,
                    "detected_insurer_name": "Liberty General Insurance",
                    "insurer_slug": None,
                    "selected_class_slugs": [],
                    "excluded_class_slugs": [],
                    "unregistered_class_name": None,
                }
            if "CLOSED-LOOP SELF-CORRECTION AUDIT" in txt or "INDEPENDENT AUDITOR REVIEW" in txt:
                return {"policy_summary_patch": {}, "premium_breakdown_patch": {}, "field_evidence_patch": {}, "correction_notes": ["Verified"]}
            if "BLIND INDEPENDENT CONSENSUS READ" in txt:
                return {
                    "values": {
                        "insured_name": "BCB BERHAD",
                        "total_sum_insured": "RM 13,400,618.47",
                        "gross_premium": "RM 16,482.26",
                        "service_tax_amount": "RM 1,318.58",
                        "stamp_duty": "RM 10.00",
                        "total_payable": "RM 17,810.85",
                    },
                    "field_evidence": {},
                    "chargeable_peril_count": 1,
                }
            if "HIGH-DPI CROP TIE-BREAKER" in txt:
                return {"resolutions": []}
            return {
                "policy_summary": {"policy_or_quote_no": "JKF000133/25-01", "insured_name": "BCB BERHAD", "construction_class": "C1A Brick", "total_sum_insured": "RM 13,400,618.47", "total_payable": "RM 17,810.85"},
                "endorsements": [{"endorsement_no": "JKF000133/25-01*003", "effective_date": "06/04/2026", "additional_or_refund_due": "RM 0.00", "summary": "Plot 1 & Plot 2(B) address update", "evidence_quote": "Plot 1 & Plot 2(B)", "page_number": 1}],
                "premium_breakdown": {"gross_premium": "RM 16,482.26", "service_tax_amount": "RM 1,318.58", "stamp_duty": "RM 10.00", "total_payable": "RM 17,810.85"},
                "coverage_items": [{"item_no": "1.01", "title": "On Building", "sum_insured": "RM 13,400,618.47", "evidence_quote": "On Building", "page_number": 5}],
                "perils_covered": [{"code": "P003", "title": "Storm & Tempest", "rate": "0.005250", "premium": "703.53", "evidence_quote": "P003 Storm & Tempest", "page_number": 6}],
                "clauses_and_warranties": [],
                "page_logs": [{"page_number": 1, "page_role": "endorsement", "detected_summary": "Endorsement *003", "items_found": 2}],
            }

    monkeypatch.setattr("app.non_motor.extraction.page_triage.get_fleet_gateway", lambda: FakeGateway())
    monkeypatch.setattr("app.non_motor.extraction.vision_runner.get_fleet_gateway", lambda: FakeGateway())

    triage = triage_operative_pages(pdf_bytes, filename="liberty.pdf", slot="existing_policy")
    # Pages 1..10 context + tail pages 15..16 kept; middle boilerplate/brochures 11..14 skipped
    assert all(p in triage["operative_pages"] for p in (1, 4, 10, 15, 16))
    skipped_map = {s["page_number"]: s for s in triage["skipped_boilerplate"]}
    assert skipped_map[11]["reason"] == "Promotional / Marketing Brochure"
    assert skipped_map[12]["reason"] == "Repetitive Policy Jacket Wording"

    payload, meta = extract_non_motor_pdf_with_vision(pdf_bytes, slot="existing_policy", filename="liberty.pdf")
    assert meta["schema_version"] == "nm_v7_consensus_grounded"
    assert len(meta["page_logs"]) == 16
    assert len(meta["fleet_calls"]) >= 1
    assert payload["perils_covered"][0]["charge_type"] == "chargeable"
    assert any(p.get("inlineData", {}).get("mimeType") == "image/jpeg" for c in calls for p in c["contents"][0]["parts"])
    assert any("=== PHYSICAL PAGE" in p.get("text", "") for c in calls for p in c["contents"][0]["parts"])

    # Verify RM 0.00 endorsement chunk NEVER overrides real RM 17,810.85 schedule/invoice
    reconciled, _ = merge_extraction_batches([
        {"policy_summary": {"policy_or_quote_no": "JKF000133/25-01", "total_payable": "RM 0.00"}, "premium_breakdown": {"gross_premium": "0.00", "total_payable": "RM 0.00"}},
        {"policy_summary": {"total_payable": "RM 17,810.85"}, "premium_breakdown": {"gross_premium": "RM 16,482.26", "total_payable": "RM 17,810.85"}},
    ])
    assert reconciled["premium_breakdown"]["gross_premium"] == "RM 16,482.26"
    assert reconciled["premium_breakdown"]["total_payable"] == "RM 17,810.85"
    assert reconciled["policy_summary"]["total_payable"] == "RM 17,810.85"

    # skip_triage=True bypasses all visual scout calls and reads operative pages directly
    calls.clear()
    _p2, m2 = extract_non_motor_pdf_with_vision(pdf_bytes, slot="existing_policy", filename="liberty.pdf", skip_triage=True)
    assert m2["triage_bypassed"] is True
    assert not any("visually mapping pages" in str(p.get("text") or "") for c in calls for p in c["contents"][0]["parts"])


def test_nonmotor_decimal_math_auditor_malaysian_tax_and_anomalies():
    from app.non_motor.extraction.math_auditor import run_decimal_math_audit

    # Valid Malaysian invoice: Stamp Duty RM 10.00 is NOT taxed (13,135.47 * 8% = 1,050.84)
    ok_res = run_decimal_math_audit({
        "policy_summary": {"total_sum_insured": "RM 10,538,448.93", "total_payable": "RM 14,196.30"},
        "premium_breakdown": {
            "basic_premium": "11,921.52",
            "extensions_total": "2,673.45",
            "discount_or_loading": "-1,459.50",
            "gross_premium": "13,135.47",
            "service_tax_pct": "8.00%",
            "service_tax_amount": "1,050.84",
            "stamp_duty": "10.00",
            "adjustment_amount": "-0.01",
            "total_payable": "14,196.30",
        },
        "coverage_items": [{"item_no": "1.01", "title": "Building", "sum_insured": "10,538,448.93", "premium": "11,921.52"}],
    })
    assert ok_res["verified"] is True
    assert ok_res["issues"] == []
    assert ok_res["anomalies"] == []

    # Invalid tax (taxing Stamp Duty -> 1,051.64 instead of 1,050.84) must fail
    bad_tax = run_decimal_math_audit({
        "policy_summary": {"total_payable": "14,196.30"},
        "premium_breakdown": {"gross_premium": "13,135.47", "service_tax_pct": "8%", "service_tax_amount": "1,051.64", "stamp_duty": "10.00", "total_payable": "14,196.30"},
    })
    assert bad_tax["verified"] is False
    assert any("Service Tax mismatch" in i for i in bad_tax["issues"])

    # Missing 10% rebate anomaly (Basic + Ext = 18,313.62 > Gross 16,482.26)
    missing_rebate = run_decimal_math_audit({
        "policy_summary": {"total_payable": "17,810.85"},
        "premium_breakdown": {"basic_premium": "15,159.32", "extensions_total": "3,154.30", "gross_premium": "16,482.26", "service_tax_amount": "1,318.58", "stamp_duty": "10.00", "adjustment_amount": "0.01", "total_payable": "17,810.85"},
    })
    assert missing_rebate["verified"] is False
    assert any("missing_discount_or_rebate" in a for a in missing_rebate["anomalies"])

    # Basic == Gross collapsed anomaly when item premiums sum < Basic
    collapsed_basic = run_decimal_math_audit({
        "policy_summary": {"total_sum_insured": "10,538,448.93", "total_payable": "14,196.30"},
        "premium_breakdown": {"basic_premium": "13,135.47", "gross_premium": "13,135.47", "service_tax_amount": "1,050.84", "stamp_duty": "10.00", "adjustment_amount": "-0.01", "total_payable": "14,196.30"},
        "coverage_items": [{"item_no": "1.01", "title": "Building", "sum_insured": "10,538,448.93", "premium": "11,921.52"}],
    })
    assert collapsed_basic["verified"] is False
    assert any("basic_equals_gross_anomaly" in a for a in collapsed_basic["anomalies"])

    # TSI sum mismatch anomaly
    bad_tsi = run_decimal_math_audit({
        "policy_summary": {"total_sum_insured": "1,000,000.00", "total_payable": "690.40"},
        "premium_breakdown": {"gross_premium": "630.00", "service_tax_amount": "50.40", "stamp_duty": "10.00", "total_payable": "690.40"},
        "coverage_items": [{"item_no": "1.01", "title": "Building", "sum_insured": "800,000.00"}],
    })
    assert bad_tsi["verified"] is False
    assert any("sum_insured_mismatch" in a for a in bad_tsi["anomalies"])


def test_nonmotor_page_grounder_and_occurrence_finder_exact_physical_pages():
    import fitz
    from app.non_motor.comparison.pdf_occurrence_finder import find_value_occurrences_in_pdf
    from app.non_motor.extraction.page_grounder import ground_extracted_payload
    from app.non_motor.extraction.page_telemetry import extract_page_texts_and_tables

    doc = fitz.open()
    for pno in range(1, 6):
        pg = doc.new_page(width=595, height=842)
        if pno == 2:
            pg.insert_text((50, 80), "Policy No: JKF000133/26-02\nSituation of Risk: NO. 2, JALAN PENJAJA, 83000 BATU PAHAT")
        elif pno == 4:
            pg.insert_text((50, 80), "Tax Invoice\nGross Premium: RM 13,135.47\nTotal Payable: RM 14,196.30")
        else:
            pg.insert_text((50, 80), f"Standard Policy Jacket Wording Page {pno}")
    pdf_bytes = doc.tobytes()
    doc.close()

    page_texts = extract_page_texts_and_tables(pdf_bytes, [1, 2, 4], include_tables=False)
    payload = {
        "policy_summary": {"policy_or_quote_no": "JKF000133/26-02", "risk_location": "NO. 2, JALAN PENJAJA, 83000 BATU PAHAT", "total_payable": "RM 14,196.30"},
        "premium_breakdown": {"gross_premium": "RM 13,135.47", "total_payable": "RM 14,196.30", "page_number": 1},
        "endorsements": [{"endorsement_no": "NONEXISTENT-999", "summary": "Hallucinated endorsement", "page_number": 3}],
        "_summary_field_evidence": {"policy_or_quote_no": {"page_number": 1, "evidence_quote": "JKF000133/26-02"}},
        "_premium_field_evidence": {"gross_premium": {"page_number": 1, "evidence_quote": "Gross Premium: RM 13,135.47"}},
    }
    ground_extracted_payload(payload, page_texts=page_texts, operative_pages=[1, 2, 4], total_pages=5)
    # AI guessed page 1, grounder corrects to exact physical pages 2 and 4
    assert payload["policy_summary_provenance"]["policy_or_quote_no"]["page_number"] == 2
    assert payload["policy_summary_provenance"]["policy_or_quote_no"]["verification"] == "text_verified"
    assert payload["premium_breakdown_provenance"]["gross_premium"]["page_number"] == 4
    assert payload["premium_breakdown"]["page_number"] == 4
    # Skipped/hallucinated page 3 must be rejected
    assert payload["endorsements"][0]["page_number"] is None
    assert payload["endorsements"][0]["verified"] == "unverified"

    occ = find_value_occurrences_in_pdf(pdf_bytes, ["RM 14,196.30", "MISSING_TEXT_XYZ"], fallback_pages=[1, 5])
    assert [m["page"] for m in occ["matches"]["RM 14,196.30"]] == [4]
    assert occ["matches"]["RM 14,196.30"][0]["exact"] is True
    assert occ["matches"]["MISSING_TEXT_XYZ"] == []


def test_nonmotor_page_logs_strict_partition_and_40p_cap():
    from app.non_motor.extraction.page_triage import MAX_OPERATIVE_PAGES
    from app.non_motor.extraction.vision_runner import _assemble_full_page_logs

    assert MAX_OPERATIVE_PAGES == 40
    operative = [1, 2, 3, 20]
    skipped = [{"page_number": p, "page_type": "boilerplate_wording", "reason": "Repetitive Policy Jacket Wording"} for p in range(4, 20)]
    # AI hallucinates skipped page 13 in extracted_logs and duplicates page 2
    ai_logs = [
        {"page_number": 1, "page_role": "endorsement", "detected_summary": "Endorsement *001", "items_found": 1},
        {"page_number": 13, "page_role": "endorsement", "detected_summary": "Hallucinated p.13", "items_found": 3},
    ]
    full = _assemble_full_page_logs(operative, skipped, ai_logs)
    assert len(full) == 20
    read_pages = {r["page_number"] for r in full if r["status"] == "read"}
    skip_pages = {r["page_number"] for r in full if r["status"] == "skipped"}
    assert read_pages == {1, 2, 3, 20}
    assert skip_pages == set(range(4, 20))
    assert read_pages.isdisjoint(skip_pages)


def test_nonmotor_reviewer_pass_runs_with_excluded_slot_and_fallback(monkeypatch):
    import fitz
    from app.non_motor.extraction.vision_runner import extract_non_motor_pdf_with_vision

    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((50, 80), "Gross Premium RM 13,135.47\nService Tax 8% RM 1,050.84\nStamp Duty RM 10.00\nTotal Payable RM 14,196.30")
    pdf_bytes = doc.tobytes()
    doc.close()

    exclude_history: list[set[str] | None] = []

    class ReviewerGateway:
        def execute_gemini_request(self, *, payload, purpose, exclude_slot_ids=None, telemetry_log=None, **kwargs):
            exclude_history.append(exclude_slot_ids)
            txt = "\n".join(str(p.get("text") or "") for p in payload["contents"][0]["parts"] if isinstance(p, dict) and "text" in p)
            if "CLOSED-LOOP SELF-CORRECTION AUDIT" in txt or "INDEPENDENT AUDITOR REVIEW" in txt:
                if exclude_slot_ids:
                    raise RuntimeError("no_eligible_keys: only 1 key in pool")
                if telemetry_log is not None:
                    telemetry_log.append({"stage": purpose, "model": "gemini-3.5-flash-lite", "slot_id": "key1__3.5", "status_code": 200, "is_success": True, "total_tokens": 500, "latency_ms": 120})
                return {
                    "policy_summary_patch": {"total_payable": "RM 14,196.30"},
                    "premium_breakdown_patch": {"service_tax_amount": "RM 1,050.84", "stamp_duty": "RM 10.00"},
                    "field_evidence_patch": {"service_tax_amount": {"page_number": 1, "evidence_quote": "Service Tax 8% RM 1,050.84"}},
                    "correction_notes": ["Corrected Service Tax excluding Stamp Duty"],
                }
            if telemetry_log is not None:
                telemetry_log.append({"stage": purpose, "model": "gemini-3.1-flash-lite", "slot_id": "key1__3.1", "status_code": 200, "is_success": True, "total_tokens": 600, "latency_ms": 150})
            if "Pass A" in txt:
                return {"policy_summary": {"policy_or_quote_no": "JKF000133/26-02", "period_from": "24/05/2026", "period_to": "23/05/2027", "total_payable": "RM 14,196.30"}, "page_logs": [{"page_number": 1, "page_role": "policy_schedule", "detected_summary": "Schedule", "items_found": 2}]}
            if "Pass B" in txt:
                # Wrong tax initially (1,051.64) -> triggers math audit failure -> triggers reviewer pass
                return {"premium_breakdown": {"gross_premium": "RM 13,135.47", "service_tax_pct": "8%", "service_tax_amount": "RM 1,051.64", "stamp_duty": "RM 10.00", "total_payable": "RM 14,196.30"}}
            return {"perils_covered": [], "clauses_and_warranties": []}

    monkeypatch.setattr("app.non_motor.extraction.vision_runner.get_fleet_gateway", lambda: ReviewerGateway())
    payload, meta = extract_non_motor_pdf_with_vision(pdf_bytes, slot="renewal_policy", filename="policy.pdf")
    assert meta["reviewer_pass_ran"] is True
    assert any(ex == {"key1__3.1"} for ex in exclude_history)
    assert payload["premium_breakdown"]["service_tax_amount"] == "RM 1,050.84"
    assert meta["math_verified"] is True


def test_nonmotor_phase2_period_continuity_and_per_slot_deltas():
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.formatters import evaluate_period_continuity_by_slot

    ex = {
        "policy_summary": {
            "insurer": "Liberty", "policy_or_quote_no": "POL-25-01",
            "period_from": "24/05/2025", "period_to": "23/05/2026",
            "construction_class": "C1A", "total_sum_insured": "13,400,618.47", "total_payable": "17,810.85",
        },
        "premium_breakdown": {"gross_premium": "16,482.26", "total_payable": "17,810.85"},
    }
    qt_wrong_year = {
        "policy_summary": {
            "insurer": "Liberty", "policy_or_quote_no": "QUO-26-01",
            "period_from": "24/05/2025", "period_to": "23/05/2026",
            "construction_class": "C1A", "total_sum_insured": "10,538,446.93", "total_payable": "14,164.29",
        },
        "premium_breakdown": {"gross_premium": "13,105.83", "total_payable": "14,164.29"},
    }
    rn_ok = {
        "policy_summary": {
            "insurer": "Allianz", "policy_or_quote_no": "POL-26-02",
            "period_from": "24/05/2026", "period_to": "23/05/2027",
            "construction_class": "C1B", "total_sum_insured": "10,538,448.93", "total_payable": "14,196.30",
        },
        "premium_breakdown": {"gross_premium": "13,135.47", "total_payable": "14,196.30"},
    }
    slots = {"existing_policy": ex, "renewal_quotation": qt_wrong_year, "renewal_policy": rn_ok}
    by_slot = evaluate_period_continuity_by_slot(slots)
    assert by_slot["renewal_quotation"]["is_mismatch"] is True
    assert "Overlaps" in (by_slot["renewal_quotation"]["text"] or "")
    assert by_slot["renewal_policy"] == {"text": "Continuous (+1d)", "is_mismatch": False}

    bundle = build_baseline_comparison_bundle(slots)
    mc = {r["key"]: r for r in bundle["must_check_rows"]}
    assert mc["policy_period"]["status"] == "mismatch"
    assert mc["construction_class"]["status"] == "mismatch"
    assert mc["sum_insured_totals"]["delta_by_slot"]["renewal_quotation"] == "RM -2,862,171.54"
    assert mc["sum_insured_totals"]["delta_by_slot"]["renewal_policy"] == "RM -2,862,169.54"
    assert mc["gross_premium"]["delta_by_slot"]["renewal_quotation"] == "RM -3,376.43"
    assert mc["gross_premium"]["delta_by_slot"]["renewal_policy"] == "RM -3,346.79"
    assert mc["total_due"]["delta_by_slot"]["renewal_quotation"] == "RM -3,646.56"
    assert mc["total_due"]["delta_by_slot"]["renewal_policy"] == "RM -3,614.55"

    eq_mc = {r["key"]: r for r in bundle["comparison_summary"]["pair_views"]["existing_vs_quote"]["must_check_rows"]}
    assert eq_mc["policy_period"]["status"] == "mismatch"

    # Policy / Quote No. must NOT inflate material_diff_count; continuous policy_period is match.
    # Owner v36 rule: Insurer MUST match across renewal (different insurer IS a material mismatch).
    qt_ok = {**qt_wrong_year, "policy_summary": {**qt_wrong_year["policy_summary"], "period_from": "24/05/2026", "period_to": "23/05/2027", "total_sum_insured": "13,400,618.47", "total_payable": "17,810.85"}, "premium_breakdown": {"gross_premium": "16,482.26", "total_payable": "17,810.85"}}
    rn_same = {**rn_ok, "policy_summary": {**rn_ok["policy_summary"], "insurer": "Liberty", "construction_class": "C1A", "total_sum_insured": "13,400,618.47", "total_payable": "17,810.85"}, "premium_breakdown": {"gross_premium": "16,482.26", "total_payable": "17,810.85"}}
    clean = build_baseline_comparison_bundle({"existing_policy": ex, "renewal_quotation": qt_ok, "renewal_policy": rn_same})
    clean_mc = {r["key"]: r for r in clean["must_check_rows"]}
    assert clean_mc["policy_period"]["status"] == "match"
    assert clean["comparison_summary"]["material_diff_count"] == 0
    fd = {r["label"]: r for r in clean["field_diffs"]}
    assert fd["Insurer"]["expected_to_differ"] is False and fd["Insurer"]["is_material"] is False
    assert fd["Policy / Quote No."]["expected_to_differ"] is True and fd["Policy / Quote No."]["is_material"] is False

    rn_diff_ins = {**rn_same, "policy_summary": {**rn_same["policy_summary"], "insurer": "Allianz"}}
    diff_ins = build_baseline_comparison_bundle({"existing_policy": ex, "renewal_quotation": qt_ok, "renewal_policy": rn_diff_ins})
    diff_fd = {r["label"]: r for r in diff_ins["field_diffs"]}
    assert diff_fd["Insurer"]["expected_to_differ"] is False and diff_fd["Insurer"]["is_material"] is True


def test_nonmotor_phase2_semantic_matcher_peril_merge_and_text_equiv():
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.formatters import values_semantically_equal
    from app.non_motor.comparison.semantic_matcher import are_peril_titles_trivially_equivalent, find_peril_candidate_pairs
    from app.non_motor.comparison.verdict_reconciler import normalize_verdict_value

    assert values_semantically_equal("NO. 2, 2A, JALAN PENJAJA", "2, 2A, Jln Penjaja") is True
    assert values_semantically_equal("A & B SDN. BHD.", "A and B Sdn Bhd") is True
    assert values_semantically_equal("24/05/2026", "24.05.2026") is True
    assert values_semantically_equal("24/05/2026", "24 May 2026") is True
    assert values_semantically_equal("Impact damage - including own vehicle", "Impact damage - excluding own vehicle") is False
    assert values_semantically_equal("Lot 453, Jalan Industri", "Lot 999, Jalan Industri") is False
    assert are_peril_titles_trivially_equivalent("Riot, Strike & Malicious Damage", "Riot Strike and Malicious Damage") is True
    assert are_peril_titles_trivially_equivalent("Public Liability Extension (Limit: RM100,000)", "Public Liability Extension") is False
    assert are_peril_titles_trivially_equivalent("Explosion - non-industrial", "Explosion - industrial") is False
    assert normalize_verdict_value("equivalent", forward_entails=False, backward_entails=True) == "minor_wording"

    ex = {"policy_summary": {"period_from": "01/01/2026", "period_to": "31/12/2026"}, "perils_covered": [{"code": "P003", "title": "Storm & Tempest"}, {"code": "P004", "title": "Flood Endorsement", "charge_type": "chargeable"}]}
    qt = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "perils_covered": [{"title": "Storm, Tempest"}, {"title": "Flood damage", "charge_type": "chargeable"}]}
    rn = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "perils_covered": [{"code": "P003", "title": "Storm & Tempest"}, {"code": "FP004", "title": "Flood Endorsement", "charge_type": "chargeable"}]}

    base = build_baseline_comparison_bundle({"existing_policy": ex, "renewal_quotation": qt, "renewal_policy": rn})
    # Identical normalized title P003 Storm & Tempest vs uncoded Storm, Tempest auto-merges into 1 row
    storm_rows = [r for r in base["peril_diffs"] if "storm" in r["title"].lower()]
    assert len(storm_rows) == 1 and storm_rows[0]["status"] == "match"

    # Flood Endorsement vs Flood damage auto-aligns via catalog title rule (zero false alarm!)
    flood_rows = [r for r in base["peril_diffs"] if "flood" in r["title"].lower()]
    assert len(flood_rows) == 1 and flood_rows[0]["status"] == "match"

    # Stage 1 candidate pairing still pairs custom unmatched peril titles for Stage 2 AI verdict
    custom_diff = [
        {"key": "C1", "canonical_code": None, "title": "Subsidence and Landslip Cover", "charge_type": "chargeable", "values": {"existing_policy": "Included", "renewal_quotation": None, "renewal_policy": None}, "status": "dropped"},
        {"key": "C2", "canonical_code": None, "title": "Subsidence Landslip", "charge_type": "chargeable", "values": {"existing_policy": None, "renewal_quotation": "Included", "renewal_policy": None}, "status": "added"},
    ]
    cands = find_peril_candidate_pairs(custom_diff)
    assert any("subsidence" in c["left_title"].lower() and "subsidence" in c["right_title"].lower() for c in cands)
    reconciled = build_baseline_comparison_bundle({"existing_policy": ex, "renewal_quotation": qt, "renewal_policy": rn})
    assert len(reconciled["peril_diffs"]) == 2
    assert all(r["status"] == "match" for r in reconciled["peril_diffs"])
    mc = {r["key"]: r for r in reconciled["must_check_rows"]}
    assert mc["chargeable_perils"]["status"] == "match"
    assert mc["chargeable_perils"]["values"]["renewal_quotation"] == "2 chargeable"
    eq_perils = reconciled["comparison_summary"]["pair_views"]["existing_vs_quote"]["peril_diffs"]
    assert len(eq_perils) == 2 and all(r["status"] == "match" for r in eq_perils)


def test_nonmotor_phase2_clause_classifier_audit_no_cross_peril_overlap():
    from app.non_motor.extraction.clause_classifier import classify_clause_charge_type

    flood = classify_clause_charge_type("P004", "Flood")
    bush = classify_clause_charge_type("P009", "Bush / Lalang Fire")
    water = classify_clause_charge_type("P07B", "Bursting or Overflowing of Water Tanks")
    rsmd = classify_clause_charge_type("P12B", "Riot Strike and Malicious Damage")
    expl = classify_clause_charge_type("P05C", "Explosion")
    assert flood["canonical_code"] == "FP004"
    assert bush["canonical_code"] == "FP013"
    assert flood["canonical_code"] != bush["canonical_code"]
    assert water["canonical_code"] == "FP007B"
    assert rsmd["canonical_code"] == "FP012B"
    assert expl["canonical_code"] == "FP005A"
    assert all(x["charge_type"] == "chargeable" for x in (flood, bush, water, rsmd, expl))


def test_nonmotor_phase2_ai_review_no_pdf_dump_and_math_audit_guard(monkeypatch):
    import fitz
    from app.non_motor.comparison.ai_semantic_review import run_ai_semantic_comparison

    doc = fitz.open()
    for pno in range(1, 5):
        doc.new_page().insert_text((50, 80), f"Page {pno} Gross Premium RM 13,135.47")
    pdf_bytes = doc.tobytes()
    doc.close()

    sent_payloads: list[dict] = []

    class FakeCompareGateway:
        def execute_gemini_request(self, *, payload, purpose, telemetry_log=None, **kwargs):
            sent_payloads.append(payload)
            if telemetry_log is not None:
                telemetry_log.append({"stage": purpose, "model": "gemini-3.5-flash-lite", "slot_id": "k1", "is_success": True, "total_tokens": 400, "latency_ms": 150})
            if len(sent_payloads) == 1:
                return {
                    "executive_verdict": "Premium changed.",
                    "field_verdicts": [{"key": "gross_premium", "verdict": "material_diff", "forward_entails": False, "backward_entails": False, "severity": "warning", "reason": "Gross premium rose RM 150."}],
                    "needs_visual_check": [
                        {"slot": "renewal_policy", "page_number": 1, "field": "gross_premium", "reason": "Verify figure"},
                        {"slot": "renewal_policy", "page_number": 2, "field": "stamp_duty", "reason": "Verify figure"},
                        {"slot": "renewal_policy", "page_number": 3, "field": "extra", "reason": "Must be capped at 2"},
                    ],
                    "crucial_findings": [
                        {"id": "bogus-tax", "severity": "critical", "title": "Service Tax mismatch on Stamp Duty", "detail": "(13,135.47 + 10.00 Stamp Duty) * 8% = 1,051.64 vs 1,050.84", "citations": [{"slot": "renewal_policy", "page_number": 1}]},
                        {"id": "real-prem", "severity": "warning", "title": "Gross Premium increased by RM 150.00", "detail": "Increased vs Existing Policy; Service Tax rose accordingly.", "citations": [{"slot": "renewal_policy", "page_number": 1}]},
                    ],
                    "whats_worse_or_risky": ["Service tax calculation error: 1,050.84 does not add up", "Gross premium increased by RM 150.00"],
                }
            return {"field_verdicts": [{"key": "gross_premium", "verdict": "material_diff", "forward_entails": False, "backward_entails": False, "severity": "warning", "reason": "Confirmed RM 150 increase."}]}

    monkeypatch.setattr("app.non_motor.comparison.ai_semantic_review.get_fleet_gateway", lambda: FakeCompareGateway())
    ex = {"policy_summary": {"period_from": "01/01/2026", "period_to": "31/12/2026"}, "premium_breakdown": {"gross_premium": "12,985.47", "service_tax_amount": "1,038.84", "stamp_duty": "10.00", "total_payable": "14,034.31"}, "math_audit": {"verified": True, "summary_note": "OK", "issues": [], "anomalies": []}}
    rn = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "premium_breakdown": {"gross_premium": "13,135.47", "service_tax_amount": "1,050.84", "stamp_duty": "10.00", "total_payable": "14,196.31"}, "math_audit": {"verified": True, "summary_note": "OK", "issues": [], "anomalies": []}}

    result, meta = run_ai_semantic_comparison(
        {"existing_policy": ex, "renewal_policy": rn},
        session_title="Math Guard Deal",
        slot_pdf_bytes={"existing_policy": pdf_bytes, "renewal_policy": pdf_bytes},
        slot_metas={"existing_policy": {"total_pages": 4}, "renewal_policy": {"total_pages": 4}},
    )
    assert meta["schema_version"] == "nm_compare_v2_nli"
    assert not any(p.get("inlineData", {}).get("mimeType") == "application/pdf" for pl in sent_payloads for p in pl["contents"][0]["parts"])
    assert len(meta["visual_pages_checked"]) == 2
    assert result["math_audit_guarded"] is True
    assert result["suppressed_math_findings_count"] == 2
    assert [f["id"] for f in result["crucial_findings"]] == ["real-prem"]
    assert result["whats_worse_or_risky"] == ["Gross premium increased by RM 150.00"]


def test_nonmotor_phase2_ledger_sync_all_fields_and_unified_counts():
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
    from app.non_motor.models import NonMotorBase, NonMotorSession, NonMotorSessionDocument

    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(eng)
    db = sessionmaker(bind=eng, expire_on_commit=False)()
    try:
        sess = NonMotorSession(title="Sync Deal", policy_class="Fire")
        db.add(sess)
        db.flush()
        ex_p = {"policy_summary": {"policy_or_quote_no": "EX-1", "insured_name": "ALPHA SDN BHD (MAYBANK)", "period_from": "01/01/2026", "period_to": "31/12/2026", "total_sum_insured": "1,000,000.00", "location_no": "1", "risk_location": "Lot 1", "piam_code": "1204"}, "premium_breakdown": {"gross_premium": "1,000.00", "total_payable": "1,090.00"}, "perils_covered": [{"code": "P004", "title": "Flood Endorsement", "charge_type": "chargeable"}]}
        qt_p = {"policy_summary": {"policy_or_quote_no": "QT-1", "insured_name": "ALPHA SDN BHD", "interested_parties": "MAYBANK", "period_from": "01/01/2027", "period_to": "31/12/2027", "total_sum_insured": "1,100,000.00", "location_no": "2", "risk_location": "Lot 2", "piam_code": "1204"}, "premium_breakdown": {"gross_premium": "1,100.00", "total_payable": "1,198.00"}, "perils_covered": [{"title": "Flood damage", "charge_type": "chargeable"}]}
        rn_p = {"policy_summary": {"policy_or_quote_no": "RN-1", "insured_name": "ALPHA SDN BHD", "interested_parties": "MAYBANK", "period_from": "01/01/2027", "period_to": "31/12/2027", "total_sum_insured": "1,200,000.00", "location_no": "3", "risk_location": "Lot 3", "piam_code": "1204"}, "premium_breakdown": {"gross_premium": "1,200.00", "total_payable": "1,306.00"}, "perils_covered": [{"code": "FP004", "title": "Flood Endorsement", "charge_type": "chargeable"}]}
        for s, pay in (("existing_policy", ex_p), ("renewal_quotation", qt_p), ("renewal_policy", rn_p)):
            db.add(NonMotorSessionDocument(session_id=sess.id, slot=s, original_filename=f"{s}.pdf", storage_bucket="b", object_key=s, file_size_bytes=10, sha256=s[0] * 64, page_count=1, extraction_status="ready", extracted_payload=pay))
        db.commit()
        db.refresh(sess)

        sync_session_ledger_fields(db, sess)
        db.commit()
        db.refresh(sess)
        qp_warn = next(w for w in sess.warnings if w.warning_type == "policy_vs_quote_mismatch" and w.status == "open")
        assert "(5 field(s))" in qp_warn.title
        for lbl in ("Total Sum Insured", "Gross Premium", "Total Due", "Location No.", "Situation of Risk"):
            assert lbl in qp_warn.detail

        # Apply Phase 2 verdicts suppressing insured_name, situation_of_risk, and Flood peril pair
        sess.comparison_payload = {
            "field_verdicts": [
                {"key": "insured_name", "verdict": "equivalent", "forward_entails": True, "backward_entails": True, "severity": "info", "reason": "Bank moved to interested parties"},
                {"key": "situation_of_risk", "verdict": "equivalent", "forward_entails": True, "backward_entails": True, "severity": "info", "reason": "Same address"},
            ],
            "peril_pair_verdicts": [
                {"left_key": "FP004", "right_key": "TITLE:flood damage", "verdict": "equivalent", "forward_entails": True, "backward_entails": True, "severity": "info", "reason": "Same flood peril"},
            ],
            "crucial_findings": [],
        }
        sync_session_ledger_fields(db, sess)
        db.commit()
        db.refresh(sess)
        open_types = {w.warning_type for w in sess.warnings if w.status == "open"}
        assert "insured_mismatch" not in open_types
        assert "chargeable_peril_missing" not in open_types
        qp_after = next(w for w in sess.warnings if w.warning_type == "policy_vs_quote_mismatch" and w.status == "open")
        assert "(4 field(s))" in qp_after.title
        assert "Situation of Risk" not in qp_after.detail

        slot_map = {d.slot: d for d in sess.documents}
        comp = build_baseline_comparison_bundle(slot_map, saved_ai_comparison=sess.comparison_payload)
        assert sess.mismatch_count == comp["comparison_summary"]["material_diff_count"]
    finally:
        db.close()
        eng.dispose()


def test_nonmotor_phase2_edge_cases_three_way_merge_two_slot_and_guards(monkeypatch):
    from app.non_motor.comparison.ai_semantic_review import run_ai_semantic_comparison
    from app.non_motor.comparison.amendment_report_builder import _collect_pair_issues
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.formatters import values_semantically_equal
    from app.non_motor.comparison.semantic_matcher import _field_evidence, find_peril_candidate_pairs
    from app.non_motor.comparison.verdict_reconciler import apply_math_audit_guard, normalize_verdict_value
    from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
    from app.non_motor.models import NonMotorBase, NonMotorSession, NonMotorSessionDocument

    # 1. Standalone S/B token alias (without corrupting AS/BC)
    assert values_semantically_equal("ABC S/B", "ABC SDN BHD") is True
    assert values_semantically_equal("ABC (S/B),", "ABC Sdn. Bhd.") is True
    assert values_semantically_equal("ABC AS/BC", "ABC SDN BHD") is False

    # 2. 3-way peril candidate pairing & transitive closure merge (3-slot + quote_vs_policy)
    cands = find_peril_candidate_pairs([
        {"key": "A", "title": "Flood Endorsement", "status": "dropped", "values": {"existing_policy": "Inc"}},
        {"key": "B", "title": "Flood damage", "status": "added", "values": {"renewal_quotation": "Inc"}},
        {"key": "C", "title": "Flood", "status": "added", "values": {"renewal_policy": "Inc"}},
    ])
    assert len(cands) == 2
    ex_3 = {"policy_summary": {"period_from": "01/01/2026", "period_to": "31/12/2026"}, "perils_covered": [{"title": "Flood Endorsement", "charge_type": "chargeable"}, {"title": "Storm & Tempest", "charge_type": "chargeable"}]}
    qt_3 = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "perils_covered": [{"title": "Flood damage", "charge_type": "chargeable"}, {"code": "P003", "title": "Storm, Tempest", "charge_type": "chargeable"}]}
    rn_3 = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "perils_covered": [{"title": "Flood", "charge_type": "chargeable"}, {"title": "Storm and Tempest Endorsement", "charge_type": "chargeable"}]}
    ai_3 = {"peril_pair_verdicts": [
        {"left_key": "TITLE:flood endorsement", "right_key": "TITLE:flood damage", "verdict": "equivalent", "forward_entails": True, "backward_entails": True},
        {"left_key": "TITLE:flood damage", "right_key": "TITLE:flood", "verdict": "equivalent", "forward_entails": True, "backward_entails": True},
        {"left_key": "FP003", "right_key": "TITLE:storm and tempest endorsement", "verdict": "equivalent", "forward_entails": True, "backward_entails": True},
    ]}
    b3 = build_baseline_comparison_bundle({"existing_policy": ex_3, "renewal_quotation": qt_3, "renewal_policy": rn_3}, saved_ai_comparison=ai_3)
    assert len(b3["peril_diffs"]) == 2 and all(r["status"] == "match" for r in b3["peril_diffs"])
    qp_perils = b3["comparison_summary"]["pair_views"]["quote_vs_policy"]["peril_diffs"]
    assert len(qp_perils) == 2 and all(r["status"] == "match" for r in qp_perils)

    # 3. 2-slot renewal_quotation + renewal_policy (no existing_policy)
    same_p = {"policy_summary": {"period_from": "01/01/2026", "period_to": "31/12/2026", "location_no": "1", "total_sum_insured": "1,000.00", "piam_code": "1204"}, "premium_breakdown": {"gross_premium": "100.00", "total_payable": "118.00"}, "coverage_items": [{"item_no": "1", "title": "Bldg", "sum_insured": "1,000.00"}], "perils_covered": [{"code": "P004", "title": "Flood", "charge_type": "chargeable"}]}
    b_2eq = build_baseline_comparison_bundle({"renewal_quotation": same_p, "renewal_policy": same_p})
    assert b_2eq["comparison_summary"]["material_diff_count"] == 0
    assert b_2eq["comparison_summary"]["critical_alert_count"] == 0
    assert b_2eq["peril_diffs"][0]["status"] == "match"
    assert b_2eq["property_item_diffs"][0]["status"] == "match"
    diff_dt_p = {**same_p, "policy_summary": {**same_p["policy_summary"], "period_from": "01/06/2026", "period_to": "31/05/2027", "piam_code": "9999"}, "premium_breakdown": {"gross_premium": "150.00", "total_payable": "172.00"}}
    b_2diff = build_baseline_comparison_bundle({"renewal_quotation": same_p, "renewal_policy": diff_dt_p})
    mc_2diff = {r["key"]: r for r in b_2diff["must_check_rows"]}
    assert mc_2diff["policy_period"]["status"] == "mismatch"
    assert mc_2diff["gross_premium"]["delta_by_slot"]["renewal_policy"] == "+RM 50.00"

    # 4. 3-slot 1yr quote vs 6mo policy (both +1d) + partial peril merge (rn missing Flood)
    ex_p = {"policy_summary": {"period_from": "01/01/2026", "period_to": "31/12/2026"}, "premium_breakdown": {"gross_premium": "1000.00"}, "perils_covered": [{"code": "P004", "title": "Flood Endorsement", "charge_type": "chargeable"}]}
    qt_p = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "premium_breakdown": {"gross_premium": "1000.00"}, "perils_covered": [{"title": "Flood damage", "charge_type": "chargeable"}]}
    rn_p = {"policy_summary": {"period_from": "01/01/2027", "period_to": "30/06/2027"}, "premium_breakdown": {"gross_premium": "1200.00"}, "perils_covered": []}
    ai_part = {
        "field_verdicts": [{"key": "gross_premium", "verdict": "material_diff", "severity": "warning", "pair": None}],
        "peril_pair_verdicts": [{"left_key": "FP004", "right_key": "TITLE:flood damage", "verdict": "equivalent", "forward_entails": True, "backward_entails": True}],
    }
    b_part = build_baseline_comparison_bundle({"existing_policy": ex_p, "renewal_quotation": qt_p, "renewal_policy": rn_p}, saved_ai_comparison=ai_part)
    assert next(r for r in b_part["must_check_rows"] if r["key"] == "policy_period")["status"] == "mismatch"
    # Global material_diff must NOT flip already-matched existing_vs_quote (1000 vs 1000)
    eq_gp = next(r for r in b_part["comparison_summary"]["pair_views"]["existing_vs_quote"]["must_check_rows"] if r["key"] == "gross_premium")
    assert eq_gp["status"] == "match"
    # Partial peril merge still dropped and NOT marked equivalent
    assert b_part["peril_diffs"][0]["status"] == "dropped"
    assert b_part["peril_diffs"][0].get("semantic_verdict") is None

    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(eng)
    db = sessionmaker(bind=eng, expire_on_commit=False)()
    try:
        sess = NonMotorSession(title="Partial Deal", policy_class="Fire", comparison_payload=ai_part)
        db.add(sess)
        db.flush()
        for s, pay in (("existing_policy", ex_p), ("renewal_quotation", qt_p), ("renewal_policy", rn_p)):
            db.add(NonMotorSessionDocument(session_id=sess.id, slot=s, original_filename=f"{s}.pdf", storage_bucket="b", object_key=s, file_size_bytes=10, sha256=s[0] * 64, page_count=1, extraction_status="ready", extracted_payload=pay))
        db.commit()
        db.refresh(sess)
        sync_session_ledger_fields(db, sess)
        db.commit()
        db.refresh(sess)
        open_types = {w.warning_type for w in sess.warnings if w.status == "open"}
        assert "chargeable_peril_missing" in open_types
        assert "period_gap_or_overlap" in open_types
    finally:
        db.close()
        eng.dispose()

    # 5. Math audit guard preserves legitimate cross-slot findings & stamp duty changes
    ma = {"existing_policy": {"verified": True}, "renewal_policy": {"verified": True}}
    guarded, sup = apply_math_audit_guard({
        "crucial_findings": [
            {"id": "keep-1", "title": "Total Payable mismatch between Renewal Quote and Renewal Policy", "detail": "RM 1,090.00 vs RM 1,200.00"},
            {"id": "keep-2", "title": "Stamp Duty changed", "detail": "Gross RM 1,000 + Service Tax RM 80 + Stamp Duty RM 10 = RM 1,090 vs Quote RM 1,080 (Stamp Duty waived)"},
            {"id": "keep-3", "title": "Service Tax mismatch", "detail": "Quote charges 8% (RM 80) vs Existing 6% (RM 60)"},
            {"id": "drop-1", "title": "Service Tax mismatch on Stamp Duty", "detail": "(13,135.47 + 10.00 Stamp Duty) * 8% = 1,051.64 vs 1,050.84"},
            {"id": "drop-2", "title": "Service tax should be RM 80.00", "detail": "Incorrect tax on verified slot", "citations": [{"slot": "renewal_policy", "page_number": 1}]},
        ],
        "whats_worse_or_risky": ["Service tax calculation error: 1,050.84 does not add up"],
    }, ma)
    assert [f["id"] for f in guarded["crucial_findings"]] == ["keep-1", "keep-2", "keep-3"]
    assert sup == 3

    # 6. Bidirectional entailment coercion & severity downgrade
    assert normalize_verdict_value("equivalent", forward_entails="false", backward_entails="true", severity="warning") == "material_diff"
    assert normalize_verdict_value("equivalent", forward_entails=False, backward_entails=False, severity="info") == "material_diff"

    # 7. Evidence fallback to policy_summary_provenance for total_due
    assert _field_evidence({"policy_summary_provenance": {"total_payable": {"page_number": 3, "evidence_quote": "RM 100"}}}, "total_due") == {"page_number": 3, "evidence_quote": "RM 100"}

    # 8. Amendment report deduplicates piam_code & total_due by key (not just label)
    dummy_sess = NonMotorSession(title="Dup", policy_class="Fire", comparison_payload={})
    issues, _, _ = _collect_pair_issues(dummy_sess, b_2diff["comparison_summary"]["pair_views"]["quote_vs_policy"], "renewal_quotation", "renewal_policy")
    issue_fields = [i["field"] for i in issues]
    assert "PIAM Code" in issue_fields and "PIAM / Trade Code" not in issue_fields
    assert "Total Due" in issue_fields and "Total Payable" not in issue_fields

    # 9. AI review robustness (bool page_number, non-int matched_count, corrupt PDF, pair-scoped patch merge)
    calls = []

    class EdgeGateway:
        def execute_gemini_request(self, *, payload, purpose, telemetry_log=None, **kwargs):
            calls.append(payload)
            if len(calls) == 1:
                return {
                    "field_verdicts": [
                        {"key": "gross_premium", "pair": "existing_vs_quote", "verdict": "equivalent", "forward_entails": True, "backward_entails": True},
                        {"key": "gross_premium", "pair": "quote_vs_policy", "verdict": "material_diff", "forward_entails": False, "backward_entails": False},
                    ],
                    "clause_and_peril_diff": {"matched_count": "five"},
                    "crucial_findings": [{"id": "c1", "severity": "info", "title": "Note", "citations": [{"slot": "renewal_policy", "page_number": True}]}],
                    "needs_visual_check": [
                        {"slot": "renewal_policy", "page_number": True, "field": "x"},
                        {"slot": "renewal_policy", "page_number": 99, "field": "oob"},
                        {"slot": "renewal_policy", "page_number": 1, "field": "bad_pdf"},
                    ],
                }
            return {}

    monkeypatch.setattr("app.non_motor.comparison.ai_semantic_review.get_fleet_gateway", lambda: EdgeGateway())
    res, meta = run_ai_semantic_comparison(
        {"existing_policy": same_p, "renewal_policy": diff_dt_p},
        session_title="Edge Deal",
        slot_pdf_bytes={"renewal_policy": b"not-a-valid-pdf"},
        slot_metas={"renewal_policy": {"total_pages": 2}},
    )
    assert res["clause_and_peril_diff"]["matched_count"] == 0
    assert res["crucial_findings"][0]["citations"] == []
    assert len(res["field_verdicts"]) == 2
    assert meta["visual_pages_checked"] == []
    assert len(calls) == 1

    # 10. Visual check deduplicates (slot, pno) and preserves distinct pair-scoped field_verdicts
    import fitz
    pdoc = fitz.open()
    pdoc.new_page().insert_text((50, 50), "Page 1")
    ok_pdf = pdoc.tobytes()
    pdoc.close()
    calls.clear()

    class PatchGateway:
        def execute_gemini_request(self, *, payload, purpose, telemetry_log=None, **kwargs):
            calls.append(payload)
            if len(calls) == 1:
                return {
                    "field_verdicts": [
                        {"key": "gross_premium", "pair": "existing_vs_quote", "verdict": "equivalent"},
                        {"key": "gross_premium", "pair": "quote_vs_policy", "verdict": "material_diff"},
                    ],
                    "needs_visual_check": [
                        {"slot": "renewal_policy", "page_number": 1, "field": "a"},
                        {"slot": "renewal_policy", "page_number": 1, "field": "b_dup"},
                    ],
                }
            return {"field_verdicts": [{"key": "gross_premium", "pair": "quote_vs_policy", "verdict": "minor_wording", "reason": "Confirmed minor"}]}

    monkeypatch.setattr("app.non_motor.comparison.ai_semantic_review.get_fleet_gateway", lambda: PatchGateway())
    res2, meta2 = run_ai_semantic_comparison(
        {"existing_policy": same_p, "renewal_policy": diff_dt_p},
        session_title="Patch Deal",
        slot_pdf_bytes={"renewal_policy": ok_pdf},
        slot_metas={"renewal_policy": {"total_pages": 1}},
    )
    assert len(meta2["visual_pages_checked"]) == 1
    assert len(res2["field_verdicts"]) == 2
    by_pair = {v["pair"]: v["verdict"] for v in res2["field_verdicts"]}
    assert by_pair == {"existing_vs_quote": "equivalent", "quote_vs_policy": "minor_wording"}


def test_nonmotor_phase2_negation_no_prefix_and_property_verdict_guard():
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.formatters import values_semantically_equal
    from app.non_motor.comparison.semantic_matcher import normalize_compare_tokens
    from app.non_motor.comparison.verdict_reconciler import reconcile_comparison_verdicts

    # Dotted "no." prefix before a digit is dropped; bare "no" negation is preserved
    assert values_semantically_equal("NO. 2, 2A, JALAN PENJAJA", "2, 2A, Jln Penjaja") is True
    assert values_semantically_equal("No.2, 2A", "2, 2A") is True
    assert values_semantically_equal("(No. 2A)", "2A") is True
    assert values_semantically_equal("No 24 hour guard", "24 hour guard") is False
    assert values_semantically_equal("No 3rd party cover", "3rd party cover") is False
    assert values_semantically_equal("No, 2 items", "2 items") is False
    assert "no" in normalize_compare_tokens("Covered: no.")
    assert "no" in normalize_compare_tokens("No. of items: 2")
    assert normalize_compare_tokens("No 24 hour guard") == ["no", "24", "hour", "guard"]

    # Global property_item_verdicts material_diff must not stamp match/baseline/pending rows
    ex = {"policy_summary": {"period_from": "01/01/2026", "period_to": "31/12/2026"}, "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "100,000.00"}]}
    qt = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "100,000.00"}]}
    rn = {"policy_summary": {"period_from": "01/01/2027", "period_to": "31/12/2027"}, "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "200,000.00"}]}
    ai = {"property_item_verdicts": [{"key": "NO:1", "verdict": "material_diff", "reason": "SI doubled in renewal"}]}
    bundle = build_baseline_comparison_bundle({"existing_policy": ex, "renewal_quotation": qt, "renewal_policy": rn}, saved_ai_comparison=ai)
    assert bundle["property_item_diffs"][0]["status"] == "changed"
    assert bundle["property_item_diffs"][0]["semantic_verdict"] == "material_diff"
    eq_prop = bundle["comparison_summary"]["pair_views"]["existing_vs_quote"]["property_item_diffs"][0]
    assert eq_prop["status"] == "match"
    assert "semantic_verdict" not in eq_prop
    qp_prop = bundle["comparison_summary"]["pair_views"]["quote_vs_policy"]["property_item_diffs"][0]
    assert qp_prop["status"] == "changed"
    assert qp_prop["semantic_verdict"] == "material_diff"

    rows = [
        {"key": "NO:1", "status": "baseline"},
        {"key": "NO:2", "status": "pending"},
        {"key": "NO:3", "status": "changed"},
        {"key": "NO:4", "status": "changed"},
    ]
    reconcile_comparison_verdicts(
        [], [], rows, [],
        {"property_item_verdicts": [
            {"key": "NO:1", "verdict": "material_diff", "reason": "skip baseline"},
            {"key": "NO:2", "verdict": "material_diff", "reason": "skip pending"},
            {"key": "NO:3", "verdict": "equivalent", "reason": "same item"},
            {"key": "NO:4", "verdict": "material_diff", "reason": "real change"},
        ]},
        active_slots=["existing_policy", "renewal_policy"],
    )
    assert "semantic_verdict" not in rows[0] and rows[0]["status"] == "baseline"
    assert "semantic_verdict" not in rows[1] and rows[1]["status"] == "pending"
    assert rows[2]["status"] == "match" and rows[2]["semantic_verdict"] == "equivalent"
    assert rows[3]["status"] == "changed" and rows[3]["semantic_verdict"] == "material_diff"


def test_nonmotor_phase2_peril_alias_verdict_merge_and_property_scoping():
    from app.non_motor.comparison.ai_semantic_review import _normalize_ai_comparison
    from app.non_motor.comparison.amendment_report_builder import _collect_pair_issues
    from app.non_motor.comparison.verdict_reconciler import _merge_equivalent_perils, reconcile_comparison_verdicts
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument

    # 1. Multi-hop alias union preserves minor_wording and its reason across two existing edge_info roots
    alias_rows = [
        {"key": "A", "title": "Flood A", "charge_type": "chargeable", "merged_keys": ["A", "C"], "values": {"existing_policy": "Inc"}},
        {"key": "B", "title": "Flood B", "charge_type": "chargeable", "values": {"renewal_quotation": "Inc"}},
        {"key": "D", "title": "Flood D", "charge_type": "chargeable", "values": {"renewal_policy": "Inc"}},
    ]
    ai_alias = {
        "peril_pair_verdicts": [
            {"left_key": "A", "right_key": "B", "verdict": "equivalent", "reason": "same"},
            {"left_key": "C", "right_key": "D", "verdict": "minor_wording", "reason": "expanded wording"},
        ]
    }
    merged = _merge_equivalent_perils(alias_rows, ai_alias, ["existing_policy", "renewal_quotation", "renewal_policy"], "existing_policy")
    assert len(merged) == 1
    assert merged[0]["semantic_verdict"] == "minor_wording"
    assert merged[0]["semantic_reason"] == "expanded wording"

    # 2. Duplicate edge between already-connected nodes still upgrades equivalent -> minor_wording
    dup_rows = [
        {"key": "X", "title": "Storm X", "charge_type": "chargeable", "values": {"existing_policy": "Inc"}},
        {"key": "Y", "title": "Storm Y", "charge_type": "chargeable", "values": {"renewal_policy": "Inc"}},
    ]
    ai_dup = {
        "peril_pair_verdicts": [
            {"left_key": "X", "right_key": "Y", "verdict": "equivalent", "reason": "same"},
            {"left_key": "Y", "right_key": "X", "verdict": "minor_wording", "reason": "subtle wording"},
        ]
    }
    merged_dup = _merge_equivalent_perils(dup_rows, ai_dup, ["existing_policy", "renewal_policy"], "existing_policy")
    assert merged_dup[0]["semantic_verdict"] == "minor_wording"
    assert merged_dup[0]["semantic_reason"] == "subtle wording"

    # 3. Raw property_item_verdicts honors bidirectional entailment downgrade & optional pair scoping
    norm_ai = _normalize_ai_comparison({
        "property_item_verdicts": [
            {"key": "NO:1", "verdict": "equivalent", "pair": "existing_vs_quote", "reason": "eq only"},
        ]
    })
    assert norm_ai["property_item_verdicts"][0]["pair"] == "existing_vs_quote"

    prows_eq = [{"key": "NO:1", "status": "changed"}]
    prows_qp = [{"key": "NO:1", "status": "changed"}]
    reconcile_comparison_verdicts([], [], prows_eq, [], norm_ai, active_slots=["existing_policy", "renewal_quotation"], pair_key="existing_vs_quote")
    reconcile_comparison_verdicts([], [], prows_qp, [], norm_ai, active_slots=["renewal_quotation", "renewal_policy"], pair_key="quote_vs_policy")
    assert prows_eq[0]["status"] == "match" and prows_eq[0]["semantic_verdict"] == "equivalent"
    assert prows_qp[0]["status"] == "changed" and "semantic_verdict" not in prows_qp[0]

    raw_ent = [{"key": "NO:1", "status": "changed"}]
    reconcile_comparison_verdicts(
        [], [], raw_ent, [],
        {"property_item_verdicts": [{"key": "NO:1", "verdict": "equivalent", "forward_entails": False, "backward_entails": False, "reason": "contradicted"}]},
        active_slots=["existing_policy", "renewal_policy"],
    )
    assert raw_ent[0]["status"] == "changed" and raw_ent[0]["semantic_verdict"] == "material_diff"

    # 4. Baseline/pending rows stay untouched under equivalent/minor_wording verdicts
    bp_props = [{"key": "NO:1", "status": "baseline"}, {"key": "NO:2", "status": "pending"}]
    bp_mc = [{"key": "occupied_as", "label": "Occupied As", "status": "baseline"}]
    reconcile_comparison_verdicts(
        bp_mc, [], bp_props, [],
        {
            "field_verdicts": [{"key": "occupied_as", "verdict": "equivalent", "reason": "ignore baseline"}],
            "property_item_verdicts": [{"key": "NO:1", "verdict": "equivalent"}, {"key": "NO:2", "verdict": "minor_wording"}],
        },
        active_slots=["existing_policy"],
    )
    assert bp_mc[0]["status"] == "baseline" and "semantic_verdict" not in bp_mc[0]
    assert bp_props[0]["status"] == "baseline" and "semantic_verdict" not in bp_props[0]
    assert bp_props[1]["status"] == "pending" and "semantic_verdict" not in bp_props[1]

    # 5. Amendment report excludes critical/changed rows from matched count & rejects bool page_number
    sess = NonMotorSession(
        title="Crit Deal", policy_class="Fire",
        comparison_payload={"crucial_findings": [{"id": "f1", "severity": "critical", "title": "Drop", "citations": [{"slot": "renewal_policy", "page_number": True}]}]},
    )
    pair_view = {
        "must_check_rows": [{"key": "a", "status": "match"}, {"key": "b", "status": "critical"}, {"key": "c", "status": "changed"}, {"key": "d", "status": "mismatch"}],
        "field_diffs": [], "peril_diffs": [], "property_item_diffs": [],
    }
    ai_issues, matched, cits = _collect_pair_issues(sess, pair_view, "existing_policy", "renewal_policy")
    assert len(ai_issues) == 1
    assert matched == 1
    assert cits["f1"] == []


def test_nonmotor_phase3_pdf_page_render_and_bbox_locator():
    import fitz
    import pytest
    from app.non_motor.comparison.pdf_occurrence_finder import locate_text_boxes_in_pdf
    from app.non_motor.extraction.page_telemetry import render_pdf_page_jpeg

    doc = fitz.open()
    for pno in range(1, 5):
        pg = doc.new_page(width=595, height=842)
        if pno == 1:
            pg.insert_text((60, 120), "Policy Schedule Page 1\nGross Premium: RM 13,135.47")
        elif pno == 3:
            pg.insert_text((60, 420), "Renewal Invoice Page 3\nGross Premium: RM 13,135.47\nTotal Payable: RM 14,196.30")
        elif pno == 4:
            pg.insert_text((60, 260), "Peril P004 Flood Endorsement Included")
        else:
            pg.insert_text((60, 100), "Standard Policy Jacket Boilerplate")
    pdf_bytes = doc.tobytes()
    doc.close()

    jpeg, total_pages, w, h = render_pdf_page_jpeg(pdf_bytes, 3, scale=1.5)
    assert total_pages == 4
    assert w > 500 and h > 800
    assert jpeg[:2] == b"\xff\xd8"
    with pytest.raises(ValueError):
        render_pdf_page_jpeg(pdf_bytes, 9)

    # Exact match on preferred page returns normalized [0..1] boxes + cross-page all_matches
    res_exact = locate_text_boxes_in_pdf(pdf_bytes, "RM 13,135.47", preferred_page=3)
    assert res_exact["page"] == 3
    assert res_exact["match_kind"] == "exact"
    assert len(res_exact["boxes"]) == 1
    b = res_exact["boxes"][0]
    assert 0.0 <= b["x0"] < b["x1"] <= 1.0
    assert 0.45 <= b["y0"] < b["y1"] <= 0.60
    assert [m["page"] for m in res_exact["all_matches"]] == [1, 3]

    # Fallback numeric match when query carries RM prefix against bare number
    res_fb = locate_text_boxes_in_pdf(pdf_bytes, "Total Payable missing phrase", fallback_query="RM 14,196.30", preferred_page=3)
    assert res_fb["page"] == 3
    assert res_fb["match_kind"] == "fallback"
    assert len(res_fb["boxes"]) == 1

    # Cross-page jump when preferred page does not contain query
    res_jump = locate_text_boxes_in_pdf(pdf_bytes, "Flood Endorsement", preferred_page=2)
    assert res_jump["page"] == 4
    assert res_jump["match_kind"] == "exact"
    assert len(res_jump["boxes"]) == 1

    # Scanned / missing text falls back cleanly to page_only with empty boxes
    res_none = locate_text_boxes_in_pdf(pdf_bytes, "Nonexistent Clause XYZ", preferred_page=2)
    assert res_none["page"] == 2
    assert res_none["match_kind"] == "page_only"
    assert res_none["boxes"] == []


def test_v36_1_sanitize_pdf_strips_javascript_and_keeps_password_rejected() -> None:
    import io
    import pikepdf
    import pytest
    from app.services.document_security import sanitize_pdf_bytes
    from app.non_motor.extraction.vision_runner import _all_present_core_text_verified

    base_pdf = _make_sample_pdf(["ALLIANZ FIRE SCHEDULE — RM 1,250.00"])
    with pikepdf.open(io.BytesIO(base_pdf)) as pdf:
        pdf.Root["/OpenAction"] = pikepdf.Dictionary(S=pikepdf.Name("/JavaScript"), JS="app.alert(1)")
        pdf.Root["/Names"] = pikepdf.Dictionary(
            JavaScript=pikepdf.Dictionary(
                Names=pikepdf.Array(["print", pikepdf.Dictionary(S=pikepdf.Name("/JavaScript"), JS="this.print(true)")])
            )
        )
        pdf.pages[0]["/Annots"] = pikepdf.Array([
            pikepdf.Dictionary(
                Type=pikepdf.Name("/Annot"),
                Subtype=pikepdf.Name("/Link"),
                Rect=pikepdf.Array([0, 0, 50, 20]),
                A=pikepdf.Dictionary(S=pikepdf.Name("/JavaScript"), JS="void(0)"),
            )
        ])
        buf = io.BytesIO()
        pdf.save(buf)
        dirty_pdf = buf.getvalue()

    clean_bytes, info = sanitize_pdf_bytes(dirty_pdf)
    assert info["pages"] == 1
    assert info["structure"] == "sanitized_clean"
    assert "javascript" in info["stripped_markers"]
    assert "open_action" in info["stripped_markers"]
    assert b"/JavaScript" not in clean_bytes
    assert b"/OpenAction" not in clean_bytes

    # Encrypted PDF still raises clear plain-English error
    with pikepdf.open(io.BytesIO(base_pdf)) as pdf:
        enc_buf = io.BytesIO()
        pdf.save(enc_buf, encryption=pikepdf.Encryption(owner="own", user="usr", R=4))
        encrypted_pdf = enc_buf.getvalue()
    with pytest.raises(ValueError, match="password-protected"):
        sanitize_pdf_bytes(encrypted_pdf)

    # Fast deterministic consensus guard skips only when all present critical fields are text_verified
    verified_payload = {
        "policy_summary": {"insured_name": "BCB", "period_from": "2026-01-01", "period_to": "2026-12-31", "total_sum_insured": "1000000.00"},
        "premium_breakdown": {"gross_premium": "100.00", "total_payable": "118.00"},
        "policy_summary_provenance": {
            "insured_name": {"verification": "text_verified"},
            "period_from": {"verification": "text_verified"},
            "period_to": {"verification": "text_verified"},
            "total_sum_insured": {"verification": "text_verified"},
        },
        "premium_breakdown_provenance": {
            "gross_premium": {"verification": "text_verified"},
            "total_payable": {"verification": "text_verified"},
        },
    }
    assert _all_present_core_text_verified(verified_payload) is True
    unverified_payload = {**verified_payload, "policy_summary_provenance": {**verified_payload["policy_summary_provenance"], "insured_name": {"verification": "visual"}}}
    assert _all_present_core_text_verified(unverified_payload) is False


def test_v36_1_smart_upload_slot_swap_activity_and_single_active_rollover(monkeypatch):
    from app.non_motor.studio import ensure_studio_seeded

    primary_engine, primary_db, nm_engine, nm_factory, _nm_admin, _nm_staff, _motor_only = _setup_phase2_env(monkeypatch)
    with nm_factory() as seed_db:
        ensure_studio_seeded(seed_db)

    pdf_existing = _make_sample_pdf(["POLICY SCHEDULE", "Policy No: FR-2025-01", "Period: 01/01/2025 to 31/12/2025"])
    pdf_quote = _make_sample_pdf(["RENEWAL INVITATION QUOTATION", "Quotation No: QTN-2026-88", "Period: 01/01/2026 to 31/12/2026"])
    pdf_renewal = _make_sample_pdf(["POLICY SCHEDULE", "Policy No: FR-2026-01", "Period: 01/01/2026 to 31/12/2026"])

    try:
        client = TestClient(app)
        created = client.post(
            "/api/non-motor/sessions",
            json={
                "client_name": "Sunrise Bakery Sdn Bhd",
                "policy_class": "Fire & Property",
                "title": "",
            },
        )
        assert created.status_code == 200
        sess = created.json()
        sid = sess["id"]
        assert sess["client_id"] is not None
        assert sess["program_id"] is not None
        assert "fire" in (sess["class_ids"] or [])
        assert "Sunrise Bakery Sdn Bhd" in sess["title"]

        # Smart upload places 3 mixed PDFs into exact right boxes WITHOUT auto-starting AI extraction
        up_res = client.post(
            f"/api/non-motor/sessions/{sid}/documents/smart-upload",
            files=[
                ("files", ("new_policy.pdf", pdf_renewal, "application/pdf")),
                ("files", ("offer_letter.pdf", pdf_quote, "application/pdf")),
                ("files", ("old_policy.pdf", pdf_existing, "application/pdf")),
            ],
        )
        assert up_res.status_code == 200
        up_body = up_res.json()
        docs = up_body["session"]["documents"]
        assert docs["existing_policy"]["original_filename"] == "old_policy.pdf"
        assert docs["renewal_quotation"]["original_filename"] == "offer_letter.pdf"
        assert docs["renewal_policy"]["original_filename"] == "new_policy.pdf"
        for slot in ("existing_policy", "renewal_quotation", "renewal_policy"):
            assert docs[slot]["extraction_status"] == "uploaded"

        # Atomic swap exchanges existing_policy <-> renewal_policy cleanly
        sw_res = client.post(
            f"/api/non-motor/sessions/{sid}/documents/swap",
            json={"from_slot": "existing_policy", "to_slot": "renewal_policy"},
        )
        assert sw_res.status_code == 200
        sw_docs = sw_res.json()["documents"]
        assert sw_docs["existing_policy"]["original_filename"] == "new_policy.pdf"
        assert sw_docs["renewal_policy"]["original_filename"] == "old_policy.pdf"

        # Swap back & verify Activity feed + only_unextracted filter
        client.post(
            f"/api/non-motor/sessions/{sid}/documents/swap",
            json={"from_slot": "existing_policy", "to_slot": "renewal_policy"},
        )
        from app.non_motor.models import NonMotorSession, NonMotorSessionDocument

        with nm_factory() as ddb:
            ex_doc = ddb.query(NonMotorSessionDocument).filter_by(session_id=sid, slot="existing_policy", deleted_at=None).first()
            qt_doc = ddb.query(NonMotorSessionDocument).filter_by(session_id=sid, slot="renewal_quotation", deleted_at=None).first()
            assert ex_doc is not None and qt_doc is not None
            ex_doc.extraction_status = "ready"
            qt_doc.extraction_status = "extracting"
            qt_doc.extraction_meta = {"progress": {"stage": "reading", "progress_pct": 42}}
            ddb.commit()

        act = client.get("/api/non-motor/activity").json()
        assert act["running_count"] == 1
        assert act["running"][0]["slot"] == "renewal_quotation"
        assert act["running"][0]["progress_pct"] == 42
        assert any(r["slot"] == "existing_policy" and r["status"] == "ready" for r in act["recent"])

        # only_unextracted=true skips ready slot (existing_policy) and never re-extracts it
        monkeypatch.setattr("app.non_motor.sessions.extraction_orchestrator.threading.Thread", lambda **kw: SimpleNamespace(start=lambda: None))
        with nm_factory() as ddb:
            qt_doc = ddb.query(NonMotorSessionDocument).filter_by(session_id=sid, slot="renewal_quotation", deleted_at=None).first()
            qt_doc.extraction_status = "uploaded"
            ddb.commit()
        ex_res = client.post(f"/api/non-motor/sessions/{sid}/extract-all?only_unextracted=true")
        assert ex_res.status_code == 200
        ex_docs = ex_res.json()["documents"]
        assert ex_docs["existing_policy"]["extraction_status"] == "ready"
        assert ex_docs["renewal_quotation"]["extraction_status"] == "extracting"
        assert ex_docs["renewal_policy"]["extraction_status"] == "extracting"

        # Single-active-row rollover: approving issued policy archives current cycle so ONLY 1 active row exists!
        ap_res = client.post(
            f"/api/non-motor/sessions/{sid}/verify-stage",
            json={"stage": "verified_complete", "auto_chain_next_renewal": True},
        )
        assert ap_res.status_code == 200
        approved = ap_res.json()
        assert approved["is_historical_archive"] is True
        assert approved["archive_reason"] == "superseded_by_renewal"
        assert approved["next_session_id"] is not None
        active_ledger = client.get("/api/non-motor/ledger").json()["sessions"]
        assert len(active_ledger) == 1
        assert active_ledger[0]["id"] == approved["next_session_id"]
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()


def test_v36_1_extraction_prompt_grounder_self_corrector_and_verified_guard():
    from app.non_motor.extraction.extraction_prompts import build_core_risk_prompt
    from app.non_motor.extraction.page_grounder import build_page_token_index, find_quote_pages
    from app.non_motor.extraction.self_corrector import _apply_patches, _find_proof_failures
    from app.non_motor.extraction.vision_runner import _all_present_core_text_verified

    # 1. Core prompt explicitly requests identity, dates & formatted money strings
    prompt = build_core_risk_prompt(slot="existing_policy", batch_pages=[1], total_pages=4, filename="qbe.pdf")
    for key in ("insured_name", "insured_brn", "correspondence_address", "interested_parties", "period_from", "period_to"):
        assert key in prompt

    # 2. Grounder matches numeric floats & Malaysian date formats without regex
    norm_by_page, _, _ = build_page_token_index({
        1: {"text": "Period: 23 Dec 2026 to 22 Dec 2027\nTotal Sum Insured: RM 1,000,000.00\nTotal Payable: RM 690.40"}
    })
    assert find_quote_pages(norm_by_page, 690.4) == [1]
    assert find_quote_pages(norm_by_page, 1000000.0) == [1]
    assert find_quote_pages(norm_by_page, "23/12/2026") == [1]
    assert find_quote_pages(norm_by_page, "22/12/2027") == [1]

    # 3. Self-corrector flags missing identity/dates on cycle 1 & never wipes text_verified via __NULL__
    sample_merged = {
        "policy_summary": {"insured_name": None, "period_from": None, "period_to": None, "total_sum_insured": "1,000,000.00", "total_payable": "690.40"},
        "premium_breakdown": {"gross_premium": "630.00", "total_payable": "690.40"},
        "policy_summary_provenance": {"total_sum_insured": {"verification": "text_verified"}},
        "premium_breakdown_provenance": {"total_payable": {"verification": "text_verified"}},
    }
    _, unv_c1, _ = _find_proof_failures(sample_merged, blueprint=None, math_audit={"verified": True}, cycle=1)
    assert "insured_name" in unv_c1 and "period_from" in unv_c1 and "period_to" in unv_c1
    _apply_patches(sample_merged, {"policy_summary_patch": {"total_sum_insured": "__NULL__"}})
    assert sample_merged["policy_summary"]["total_sum_insured"] == "1,000,000.00"

    # 4. Verified guard requires insured_name, period_from, and period_to to be present & verified
    assert _all_present_core_text_verified(sample_merged) is False
    full_ok = {
        "policy_summary": {"insured_name": "RAMACON", "period_from": "23/12/2026", "period_to": "22/12/2027", "total_sum_insured": "300,000.00"},
        "premium_breakdown": {"gross_premium": "5,250.00", "total_payable": "5,680.00"},
        "policy_summary_provenance": {k: {"verification": "text_verified"} for k in ("insured_name", "period_from", "period_to", "total_sum_insured")},
        "premium_breakdown_provenance": {k: {"verification": "text_verified"} for k in ("gross_premium", "total_payable")},
    }
    assert _all_present_core_text_verified(full_ok) is True


def test_v36_2_zombie_reaper_and_cancel_controls():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument
    from app.non_motor.sessions.activity_service import list_non_motor_activity
    from app.non_motor.sessions.extraction_orchestrator import (
        cancel_all_running_activity,
        cancel_slot_extraction,
        recover_stale_nonmotor_jobs,
    )

    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    factory = sessionmaker(bind=nm_engine, expire_on_commit=False)

    with factory() as db:
        s1 = NonMotorSession(title="Stuck Deal A", status="in_progress", comparison_status="running", comparison_meta={"progress": {"progress_pct": 25}})
        s2 = NonMotorSession(title="Cancel Deal B", status="in_progress", comparison_status="idle")
        db.add_all([s1, s2])
        db.flush()
        d1 = NonMotorSessionDocument(
            session_id=s1.id, slot="existing_policy", original_filename="stuck.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="k1", sha256="1" * 64,
            extraction_status="extracting", extraction_meta={"progress": {"stage": "extracting_details", "progress_pct": 58}},
        )
        d2 = NonMotorSessionDocument(
            session_id=s2.id, slot="existing_policy", original_filename="prior_ready.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="k2", sha256="2" * 64,
            extraction_status="extracting",
            extracted_payload={"policy_summary": {"insured_name": "BCB BERHAD"}},
            extraction_meta={"progress": {"stage": "queued", "progress_pct": 5}},
        )
        d3 = NonMotorSessionDocument(
            session_id=s2.id, slot="renewal_quotation", original_filename="first_upload.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="k3", sha256="3" * 64,
            extraction_status="extracting",
            extracted_payload={},
            extraction_meta={"progress": {"stage": "queued", "progress_pct": 5}},
        )
        db.add_all([d1, d2, d3])
        db.commit()

        # Activity marks orphaned extracting/running rows as stale
        act = list_non_motor_activity(db, limit=20)
        assert act["running_count"] == 4
        assert act["stale_count"] == 4

        # Single slot cancel restores prior 'ready' when payload existed, 'uploaded' when empty
        cancel_slot_extraction(db, session_id=str(s2.id), slot="existing_policy")
        db.refresh(d2)
        assert d2.extraction_status == "ready"
        cancel_slot_extraction(db, session_id=str(s2.id), slot="renewal_quotation")
        db.refresh(d3)
        assert d3.extraction_status == "uploaded"
        assert "Cancelled" in (d3.extraction_error or "")

        # Startup zombie reaper clears remaining stuck extraction & comparison
        rec = recover_stale_nonmotor_jobs(db, force_all_on_startup=True, commit=True)
        assert rec["recovered_extractions"] == 1
        assert rec["recovered_comparisons"] == 1
        db.refresh(d1)
        db.refresh(s1)
        assert d1.extraction_status == "failed"
        assert s1.comparison_status == "failed"
        assert "restart" in (d1.extraction_error or "").lower()

        # Cancel-all clears newly stuck jobs across deals
        d1.extraction_status = "extracting"
        s1.comparison_status = "running"
        db.commit()
        res = cancel_all_running_activity(db)
        assert res["cancelled_extractions"] == 1
        assert res["cancelled_comparisons"] == 1
        assert list_non_motor_activity(db, limit=20)["running_count"] == 0

    nm_engine.dispose()


def test_v36_2_endorsement_mortgagee_guard_piam_equiv_and_peril_title_matching():
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.blueprint_diff_engine import _evaluate_cell_state
    from app.non_motor.comparison.semantic_matcher import (
        are_peril_titles_semantically_aligned,
        are_piam_codes_equivalent,
    )
    from app.non_motor.extraction.batch_merger import merge_extraction_batches
    from app.non_motor.extraction.clause_classifier import DEFAULT_CHARGEABLE_RULES, classify_clause_charge_type

    # 1. Mortgagor insured header beats mortgagee-only bank name from another page
    merged, _ = merge_extraction_batches(
        [
            {
                "policy_summary": {"insured_name": "CIMB ISLAMIC BANK BERHAD AS MORTGAGEE F.T.R.R. & I."},
                "field_evidence": {"insured_name": {"page_number": 2, "evidence_quote": "CIMB ISLAMIC BANK"}},
            },
            {
                "policy_summary": {"insured_name": "BCB BERHAD AS MORTGAGOR AND VARIOUS FINANCIAL INSTITUTION AS MORTGAGEES F.T.R.R. & I."},
                "field_evidence": {"insured_name": {"page_number": 1, "evidence_quote": "BCB BERHAD AS MORTGAGOR"}},
            },
        ],
        page_count=46,
        triage_meta={},
    )
    assert merged["policy_summary"]["insured_name"].startswith("BCB BERHAD AS MORTGAGOR")

    # 2. PIAM 4-digit quote code <-> 6-digit zero-padded policy code equivalence
    assert are_piam_codes_equivalent("1102", "110200") is True
    assert are_piam_codes_equivalent("1102 (TG 2)", "110200") is True
    assert are_piam_codes_equivalent("1102", "120400") is False
    st, rsn, _ = _evaluate_cell_state(
        field_key="piam_code", compare_mode="exact", base_slot="existing_policy", slot="renewal_quotation",
        base_val="110200", target_val="1102", target_prov={"verification": "text_verified"},
        base_prov={"verification": "text_verified"}, period_by_slot={}, ai_verdicts={},
        has_manual_override=False, is_kept=False,
    )
    assert st == "match" and "PIAM" in (rsn or "")

    # 3. Uncoded English quote perils align with coded bilingual policy perils
    assert classify_clause_charge_type(None, "Storm, Tempest", category="peril", rules=DEFAULT_CHARGEABLE_RULES)["canonical_code"] == "FP003"
    assert classify_clause_charge_type(None, "Explosion - Non-Industrial without boilers", category="peril", rules=DEFAULT_CHARGEABLE_RULES)["canonical_code"] == "FP005A"
    assert classify_clause_charge_type(None, "Impact damage - including insured's own vehicle", category="peril", rules=DEFAULT_CHARGEABLE_RULES)["canonical_code"] == "FP006B"
    assert classify_clause_charge_type(None, "Riot, strike & malicious damage (non-residential)", category="peril", rules=DEFAULT_CHARGEABLE_RULES)["canonical_code"] == "FP012B"
    assert classify_clause_charge_type(None, "Excluding Flood", category="exclusion", rules=DEFAULT_CHARGEABLE_RULES)["rule_matched"] is False
    assert are_peril_titles_semantically_aligned(
        "STORM, TEMPEST ENDORSEMENT / PENGENDORSAN RIBUT, TAUFAN",
        "Storm, Tempest",
    ) is True

    existing = {
        "policy_summary": {"policy_or_quote_no": "P-1", "piam_code": "110200", "period_from": "24/05/2025", "period_to": "23/05/2026"},
        "perils_covered": [
            {"code": "P003", "title": "STORM, TEMPEST ENDORSEMENT / PENGENDORSAN RIBUT, TAUFAN"},
            {"code": "P06B", "title": "IMPACT DAMAGE ENDORSEMENT"},
            {"code": "P12B", "title": "RIOT, STRIKE AND MALICIOUS DAMAGE"},
        ],
    }
    quote = {
        "policy_summary": {"policy_or_quote_no": "Q-1", "piam_code": "1102", "period_from": "24/05/2026", "period_to": "23/05/2027"},
        "perils_covered": [
            {"code": None, "title": "Storm, Tempest"},
            {"code": None, "title": "Impact damage - including insured's own vehicle"},
            {"code": None, "title": "Riot, strike & malicious damage (non-residential)"},
        ],
    }
    bundle = build_baseline_comparison_bundle({"existing_policy": existing, "renewal_quotation": quote, "renewal_policy": None}, DEFAULT_CHARGEABLE_RULES)
    mc = {r["key"]: r for r in bundle["must_check_rows"]}
    assert mc["piam_code"]["status"] == "match"
    assert mc["chargeable_perils"]["status"] == "match"
    assert not [p for p in bundle["peril_diffs"] if p["charge_type"] == "chargeable" and p["status"] == "dropped"]


def test_v36_3_three_slot_auto_extract_locks_overrides_and_autolink(monkeypatch):
    import pytest
    from app.core.errors import AppError
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.blueprint_diff_engine import compute_green_light_summary
    from app.non_motor.ledger.ledger_sync_service import sync_session_ledger_fields
    from app.non_motor.ledger.renewal_workflow_service import verify_session_stage
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument
    from app.non_motor.sessions.session_crud_service import list_sessions_ledger
    from app.non_motor.sessions.slot_document_service import remove_slot_document, upload_slot_document
    from app.non_motor.sessions.smart_slot_service import smart_upload_session_documents
    from app.non_motor.studio import ensure_studio_seeded

    primary_engine, primary_db, nm_engine, nm_factory, _nm_admin, _nm_staff, _motor_only = _setup_phase2_env(monkeypatch)
    with nm_factory() as seed_db:
        ensure_studio_seeded(seed_db)

    pdf_existing = _make_sample_pdf(["POLICY SCHEDULE", "Policy No: FR-2025-99", "Period: 01/01/2025 to 31/12/2025"])
    pdf_quote = _make_sample_pdf(["RENEWAL INVITATION QUOTATION", "Quotation No: QTN-2026-99", "Period: 01/01/2026 to 31/12/2026"])
    pdf_renewal = _make_sample_pdf(["POLICY SCHEDULE", "Policy No: FR-2026-99", "Period: 01/01/2026 to 31/12/2026"])

    monkeypatch.setattr(
        "app.non_motor.sessions.extraction_orchestrator.threading.Thread",
        lambda **kw: SimpleNamespace(start=lambda: None),
    )

    try:
        client = TestClient(app)
        created = client.post("/api/non-motor/sessions", json={"title": "3-Slot Deal", "policy_class": "Fire & Property"})
        assert created.status_code == 200
        sid = created.json()["id"]

        # 1. Uploading with auto_extract=true queues extraction immediately & returns full available_classes
        up1 = client.post(
            f"/api/non-motor/sessions/{sid}/documents/existing_policy?auto_extract=true",
            files={"file": ("existing.pdf", pdf_existing, "application/pdf")},
        )
        assert up1.status_code == 200
        b1 = up1.json()
        assert b1["documents"]["existing_policy"]["extraction_status"] == "extracting"
        assert len(b1["available_classes"]) > 0

        # Seed comparison_payload so we prove additive non-master upload preserves it
        with nm_factory() as ddb:
            sess_row = ddb.get(NonMotorSession, sid)
            ex_row = ddb.query(NonMotorSessionDocument).filter_by(session_id=sid, slot="existing_policy", deleted_at=None).first()
            ex_row.extraction_status = "ready"
            ex_row.extracted_payload = {
                "policy_summary": {"insured_name": "Meridian AutoLink Sdn Bhd", "policy_or_quote_no": "FR-2025-99", "period_from": "01/01/2025", "period_to": "31/12/2025", "total_sum_insured": "RM 500,000.00"},
                "perils_covered": [{"code": "FP003", "title": "Storm, Tempest"}],
                "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 500,000.00"}],
            }
            sess_row.comparison_status = "ready"
            sess_row.comparison_payload = {"executive_verdict": "Keep me"}
            sync_session_ledger_fields(ddb, sess_row)
            ddb.commit()
            assert sess_row.client_id is not None
            assert sess_row.program_id is not None

        # 2. Additive non-master upload preserves existing comparison_payload until new doc finishes reading
        up2 = client.post(
            f"/api/non-motor/sessions/{sid}/documents/renewal_quotation?auto_extract=true",
            files={"file": ("quote.pdf", pdf_quote, "application/pdf")},
        )
        assert up2.status_code == 200
        assert up2.json()["comparison_status"] == "ready"
        assert up2.json()["comparison_payload"]["executive_verdict"] == "Keep me"
        assert up2.json()["documents"]["renewal_quotation"]["extraction_status"] == "extracting"

        # 3. Smart upload refuses to silently overwrite an occupied slot unless allow_overwrite=true
        smart_conflict = client.post(
            f"/api/non-motor/sessions/{sid}/documents/smart-upload",
            files=[("files", ("quote_copy.pdf", pdf_quote, "application/pdf"))],
        )
        assert smart_conflict.status_code == 409

        # 4. Unified verify_session_stage locks on verified_complete and unlocks on policy_uploaded
        with nm_factory() as ddb:
            verify_session_stage(ddb, sid, stage="verified_complete", actor_email="admin@rl.test", auto_chain_next_renewal=False)
            s_locked = ddb.get(NonMotorSession, sid)
            assert s_locked.final_locked_at is not None

            # Direct upload & remove are blocked 409 when locked
            with pytest.raises(AppError) as up_exc:
                upload_slot_document(
                    ddb, replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs", require_malware_scanner=False),
                    session_id=sid, slot="renewal_policy", filename="new.pdf", raw_bytes=pdf_renewal,
                    user_id="u1", user_email="admin@rl.test",
                )
            assert up_exc.value.status_code == 409
            with pytest.raises(AppError) as rm_exc:
                remove_slot_document(ddb, session_id=sid, slot="existing_policy")
            assert rm_exc.value.status_code == 409

            # Unlocking via policy_uploaded clears final_locked_at too
            verify_session_stage(ddb, sid, stage="policy_uploaded", actor_email="admin@rl.test", auto_chain_next_renewal=False)
            assert ddb.get(NonMotorSession, sid).final_locked_at is None

            # Single-query list_sessions_ledger returns valid counts
            led = list_sessions_ledger(ddb)
            assert led["counts"]["all"] == 1

        # 5. Green Light missing_master_key & awaiting guards
        gl_missing_master = compute_green_light_summary(
            ready_slots=["renewal_quotation", "renewal_policy"],
            blueprint_sections=None,
            must_check_rows=[{"key": "gross_premium", "label": "Gross Premium", "status": "match"}],
            property_item_diffs=[],
            peril_diffs=[],
        )
        assert gl_missing_master["missing_master_key"] is True
        assert gl_missing_master["awaiting_renewal_doc"] is False

        gl_single_quote = compute_green_light_summary(
            ready_slots=["renewal_quotation"],
            blueprint_sections=None,
            must_check_rows=[],
            property_item_diffs=[],
            peril_diffs=[],
        )
        assert gl_single_quote["awaiting_renewal_doc"] is True

        # 6. Property & Peril row_overrides (kept=True) resolve diffs to Green Light
        base_doc = {
            "policy_summary": {"policy_or_quote_no": "P1", "period_from": "01/01/2025", "period_to": "31/12/2025"},
            "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 500,000.00"}],
            "perils_covered": [{"code": "FP003", "title": "Storm, Tempest"}],
        }
        quote_doc = {
            "policy_summary": {"policy_or_quote_no": "Q1", "period_from": "01/01/2026", "period_to": "31/12/2026"},
            "coverage_items": [{"item_no": "1", "title": "Building", "sum_insured": "RM 600,000.00"}],
            "perils_covered": [],
        }
        b_raw = build_baseline_comparison_bundle({"existing_policy": base_doc, "renewal_quotation": quote_doc})
        assert b_raw["comparison_summary"]["green_light_summary"]["ready_to_send"] is False

        b_kept = build_baseline_comparison_bundle(
            {"existing_policy": base_doc, "renewal_quotation": quote_doc},
            row_overrides={"prop:NO:1": {"kept": True}, "peril:FP003": {"kept": True}},
        )
        assert b_kept["comparison_summary"]["green_light_summary"]["ready_to_send"] is True
        assert b_kept["comparison_summary"]["base_slot"] == "existing_policy"
    finally:
        app.dependency_overrides.clear()
        primary_db.close()
        primary_engine.dispose()
        nm_engine.dispose()



