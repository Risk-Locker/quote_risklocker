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
    from app.non_motor.models import NonMotorSessionDocument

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
    assert len(rows) == 10
    assert [r["key"] for r in rows] == [
        "policy_period",
        "location_no",
        "situation_of_risk",
        "occupied_as",
        "piam_code",
        "property_insured_items",
        "sum_insured_totals",
        "gross_premium",
        "total_due",
        "chargeable_perils",
    ]
    mc_map = {r["key"]: r for r in rows}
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
        page.insert_text((72, 72), f"Page {pno}")
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    # AI-citation lookup resolves exact pages without regex or PyMuPDF get_text()
    scan = find_value_occurrences_in_pdf(
        pdf_bytes,
        ["Situation of Risk"],
        fallback_pages=[1],
        page_logs=[
            {"page_number": 1, "status": "read", "page_role": "policy_schedule", "detected_summary": "Situation of Risk: LOT 999"},
            {"page_number": 8, "status": "read", "page_role": "endorsement", "detected_summary": "Situation of Risk endorsed"},
        ],
    )
    assert scan["scanned"] is True
    assert scan["total_pages"] == 14
    assert [o["page"] for o in scan["matches"]["Situation of Risk"]] == [1, 8]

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
    from app.non_motor.models import NonMotorSessionDocument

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

    # 1. Automated AST Zero-Regex & Zero-TextDump Guard on Non-Motor Extraction + Comparison
    repo_root = Path(__file__).resolve().parents[2]
    for subpkg in ("extraction", "comparison"):
        for pyf in (repo_root / "backend" / "app" / "non_motor" / subpkg).glob("*.py"):
            src = pyf.read_text(encoding="utf-8")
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
        pg.insert_text((50, 80), f"Commercial Policy Packet Page {pno}")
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
            txt = payload["contents"][0]["parts"][0]["text"]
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
            return {
                "policy_summary": {"policy_or_quote_no": "JKF000133/25-01", "insured_name": "BCB BERHAD", "construction_class": "C1A Brick", "total_sum_insured": "RM 13,400,618.47", "total_payable": "RM 17,810.85"},
                "endorsements": [{"endorsement_no": "JKF000133/25-01*003", "effective_date": "06/04/2026", "additional_or_refund_due": "RM 0.00", "summary": "Plot 1 & Plot 2(B) address update", "page_number": 1}],
                "premium_breakdown": {"gross_premium": "RM 16,482.26", "service_tax_amount": "RM 1,318.58", "stamp_duty": "RM 10.00", "total_payable": "RM 17,810.85", "math_check_note": "Verified 17,810.85"},
                "coverage_items": [{"item_no": "1.01", "title": "On Building", "sum_insured": "RM 13,400,618.47", "page_number": 5}],
                "perils_covered": [{"code": "P003", "title": "Storm & Tempest", "rate": "0.005250", "premium": "703.53", "page_number": 6}],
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
    assert meta["schema_version"] == "nm_v4_native_pdf"
    assert len(meta["page_logs"]) == 16
    assert len(meta["fleet_calls"]) >= 1
    assert payload["perils_covered"][0]["charge_type"] == "chargeable"
    assert any(p.get("inlineData", {}).get("mimeType") == "application/pdf" for c in calls for p in c["contents"][0]["parts"])

    # Verify RM 0.00 endorsement chunk NEVER overrides real RM 17,810.85 schedule/invoice
    reconciled, _ = merge_extraction_batches([
        {"policy_summary": {"policy_or_quote_no": "JKF000133/25-01", "total_payable": "RM 0.00"}, "premium_breakdown": {"gross_premium": "0.00", "total_payable": "RM 0.00"}},
        {"policy_summary": {"total_payable": "RM 17,810.85"}, "premium_breakdown": {"gross_premium": "RM 16,482.26", "total_payable": "RM 17,810.85"}},
    ])
    assert reconciled["premium_breakdown"]["gross_premium"] == "RM 16,482.26"
    assert reconciled["premium_breakdown"]["total_payable"] == "RM 17,810.85"
    assert reconciled["policy_summary"]["total_payable"] == "RM 17,810.85"

    # <= 12 pages goes directly as native PDF without visual scout calls; skip_triage=True bypasses all skipping
    calls.clear()
    _p2, m2 = extract_non_motor_pdf_with_vision(pdf_bytes, slot="existing_policy", filename="liberty.pdf", skip_triage=True)
    assert m2["triage_bypassed"] is True
    assert len(calls) == 1








