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

    monkeypatch.setattr("app.non_motor.service.SupabaseStorage", FakeSupabaseStorage)
    monkeypatch.setattr("app.non_motor.service.get_nonmotor_engine", lambda _settings=None: nm_engine)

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

        monkeypatch.setattr("app.non_motor.service.extract_non_motor_pdf_with_vision", _fake_vision)
        monkeypatch.setattr(
            "app.non_motor.service.run_ai_semantic_comparison",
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
        monkeypatch.setattr(
            "app.non_motor.service.run_non_motor_session_chat",
            lambda q, **kwargs: (
                f"Grounded answer for: {q}",
                [{"slot": "renewal_quotation", "page_number": 3, "label": "Quote p.3"}],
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

        # 4b. Session-grounded AI Chatbot CRUD
        chat_res = client.post(f"/api/non-motor/sessions/{sid}/chat", json={"question": "What warranty was added?"})
        assert chat_res.status_code == 200
        assert "Grounded answer for: What warranty was added?" in chat_res.json()["reply"]["content"]
        assert chat_res.json()["reply"]["citations"][0]["slot"] == "renewal_quotation"

        msgs_res = client.get(f"/api/non-motor/sessions/{sid}/messages")
        assert msgs_res.status_code == 200
        assert len(msgs_res.json()["messages"]) == 2

        clr_res = client.delete(f"/api/non-motor/sessions/{sid}/messages")
        assert clr_res.status_code == 200
        assert client.get(f"/api/non-motor/sessions/{sid}/messages").json()["messages"] == []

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
    from app.non_motor.extraction import _merge_batch_results
    from app.non_motor.models import NonMotorSessionDocument
    from app.non_motor.service import _compute_comparison_summary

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
    comp = _compute_comparison_summary({"existing_policy": doc1, "renewal_quotation": doc2, "renewal_policy": None})
    assert comp["available"] is True
    assert len(existing_merged["locations_and_risks"]) == 1
    assert len(existing_merged["dynamic_sections"]) == 1
    assert any("BRN" in item["field_or_item"] for item in existing_merged["not_found_or_missing"])

    field_map = {r["label"]: r for r in comp["field_diffs"]}
    assert field_map["Policy Period"]["changed"] is True
    assert field_map["Occupied As"]["changed"] is True
    assert field_map["Total Sum Insured"]["changed"] is False
    assert field_map["Total Payable"]["changed"] is False


def test_non_motor_open_chat_progress_and_rich_ai_comparison(monkeypatch):
    from app.non_motor.ai_compare import _normalize_ai_comparison, _parse_chat_response_or_text
    from app.non_motor.service import create_session, send_session_chat_message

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

    # Raw Markdown chat fallback works even if model omits JSON wrapper
    fallback = _parse_chat_response_or_text(
        {"candidates": [{"content": {"parts": [{"text": "### Fire Insurance Tip\n- Always check **FW1D**."}]}}]}
    )
    assert fallback is not None and "Fire Insurance Tip" in fallback["answer"]

    # Open chat works even when zero PDFs are uploaded/extracted
    nm_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, expire_on_commit=False)
    monkeypatch.setattr(
        "app.non_motor.service.run_non_motor_session_chat",
        lambda q, **kwargs: (f"Helpful general answer for: {q}", []),
    )
    with nm_factory() as db:
        sess = create_session(db, title="Open Chat Test", policy_class="Fire", notes="", user_id="u1", user_email="u1@rl.test")
        res = send_session_chat_message(db, session_id=sess["id"], question="Explain Fire warranty FW1D", user_id="u1")
        assert len(res["messages"]) == 2
        assert "Helpful general answer for: Explain Fire warranty FW1D" in res["reply"]["content"]
    nm_engine.dispose()

