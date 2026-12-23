"""Tests for Upload->Comparison Preparing guard, full post-extraction sync, selected_bundle, and Manual Override attribution."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.tables import (
    AIVerificationFinding,
    AuditEvent,
    Base,
    Batch,
    BenefitCatalog,
    BenefitCatalogRevision,
    BenefitConcept,
    BenefitProfile,
    CatalogOffering,
    CompanyBenefitBundle,
    CompanyBenefitBundleEffect,
    CompanyBenefitCondition,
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
    RoadTaxRule,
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
from app.services.marketing_comparison.materialize import materialize_comparison_entries
from app.services.marketing_comparison_service import (
    _load_entry_manual_override_meta,
    read_marketing_comparison,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    tables = [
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
        RoadTaxRule.__table__,
        Batch.__table__,
        UploadedFile.__table__,
        ExtractionRecord.__table__,
        ExtractionBenefitLine.__table__,
        QuotationDraft.__table__,
        DraftBenefitSelection.__table__,
        DraftSourceLineDecision.__table__,
        RenderSnapshot.__table__,
        GeneratedPdfVersion.__table__,
        SessionModel.__table__,
        Job.__table__,
        QuotationActivity.__table__,
        TenureComparisonEntry.__table__,
        TenureQuoteTask.__table__,
        TrashRecord.__table__,
        WorkspaceChangeLog.__table__,
    ]
    Base.metadata.create_all(engine, tables=tables)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _mk_user(db: Session, name: str = "Sabrina") -> User:
    u = User(
        id=str(uuid.uuid4()),
        name=name,
        email=f"{name.lower()}-{uuid.uuid4().hex[:6]}@risklocker.com",
        password_hash="x",
        role="staff",
        status="active",
    )
    db.add(u)
    db.flush()
    return u


def _mk_liberty(db: Session) -> InsuranceCompany:
    c = InsuranceCompany(
        id=str(uuid.uuid4()),
        name="Liberty",
        slug="liberty",
        status="active",
        policy_rules={
            "towing": {
                "metric": "km",
                "base_limit": "100 km",
                "lite_limit": "50 km",
                "premier_limit": "365 km",
                "sdpa_triggers": ["private car 365", "pc 365", "pc365", "365 plan"],
                "sdpa_plan1_limit": "600 km",
                "tpft_premier_limit": "200 km",
                "unlimited_triggers": ["amdrive plus"],
            }
        },
    )
    db.add(c)
    db.flush()
    return c


def _mk_tenure(db: Session, plate: str = "JSS6524") -> InsuranceTenure:
    veh = TrackedVehicle(
        id=str(uuid.uuid4()),
        vehicle_no=plate,
        vehicle_type="Car",
        ownership_type="Private",
        manufacture_year=2018,
    )
    db.add(veh)
    db.flush()
    t = InsuranceTenure(
        id=str(uuid.uuid4()),
        tracked_vehicle_id=veh.id,
        vehicle_no=plate,
        customer_name="YONG KUI HAN",
        coverage_start_date=date(2026, 12, 21),
        coverage_end_date=date(2027, 12, 20),
        expiry_month="2027-12",
        stage="Quotations",
        status="draft",
    )
    db.add(t)
    db.flush()
    return t


def _mk_upload_session(
    db: Session,
    *,
    user: User,
    tenure: InsuranceTenure,
    filename: str = "20261221_JSS6524_Quotation_Liberty.pdf",
    draft_status: str = "Preparing",
    detected_company: str | None = None,
    company_id: str | None = None,
    fields: dict | None = None,
    job_state: str | None = None,
) -> tuple[UploadedFile, QuotationDraft, SessionModel]:
    batch = Batch(id=str(uuid.uuid4()), owner_id=user.id, name="Test Batch")
    db.add(batch)
    db.flush()
    uf = UploadedFile(
        id=str(uuid.uuid4()),
        batch_id=batch.id,
        owner_id=user.id,
        original_filename=filename,
        content_type="application/pdf",
        storage_path=f"uploads/{uuid.uuid4().hex}.pdf",
        status=draft_status,
    )
    db.add(uf)
    db.flush()
    draft = QuotationDraft(
        id=str(uuid.uuid4()),
        uploaded_file_id=uf.id,
        owner_id=user.id,
        company_id=company_id,
        status=draft_status,
        fields=fields or {},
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
        detected_company=detected_company,
        document_type="quotation",
        status="active",
        created_at=datetime.now(timezone.utc),
    )
    db.add(sess)
    db.flush()
    if job_state:
        db.add(
            Job(
                id=str(uuid.uuid4()),
                owner_id=user.id,
                uploaded_file_id=uf.id,
                session_id=sess.id,
                job_type="extract",
                idempotency_key=f"idem-{uuid.uuid4().hex}",
                state=job_state,
            )
        )
        db.flush()
    return uf, draft, sess


def test_preparing_capital_p_draft_does_not_create_premature_entry(db_session: Session) -> None:
    """Fix 1: Capital-P 'Preparing' draft must never materialize a premature 50 km / .pdf card."""
    user = _mk_user(db_session)
    tenure = _mk_tenure(db_session)
    _mk_upload_session(db_session, user=user, tenure=tenure, draft_status="Preparing", job_state="processing")
    db_session.commit()

    payload = materialize_comparison_entries(db_session, tenure.id)
    assert payload["entries"] == []
    assert db_session.scalars(select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == tenure.id)).all() == []


def test_failed_preparing_job_cleans_existing_ghost_pdf_entry(db_session: Session) -> None:
    """Fix 1: Pre-existing ghost .pdf entry tied to a failed Preparing upload is hidden and removed."""
    user = _mk_user(db_session)
    tenure = _mk_tenure(db_session, plate="MBP988")
    _, _, sess = _mk_upload_session(
        db_session,
        user=user,
        tenure=tenure,
        filename="MBP988_Quotation_Amgen_Ref.pdf",
        draft_status="Preparing",
        detected_company=None,
        job_state="failed",
    )
    ghost = TenureComparisonEntry(
        id=str(uuid.uuid4()),
        tenure_id=tenure.id,
        session_id=sess.id,
        company_name="MBP988_Quotation_Amgen_Ref.pdf",
        company_id=None,
        sum_insured=Decimal("0.00"),
        motor_premium=Decimal("0.00"),
        towing_limit="50 km",
        manual_overrides=[],
    )
    db_session.add(ghost)
    db_session.commit()

    ro = read_marketing_comparison(db_session, tenure.id)
    assert ro["entries"] == []

    materialize_comparison_entries(db_session, tenure.id)
    assert db_session.get(TenureComparisonEntry, ghost.id) is None


def test_post_extraction_sync_heals_premature_50km_and_missing_llp_llop(db_session: Session) -> None:
    """Fix 2: Premature 50 km Liberty auto365 Comprehensive Plus heals to 100 km + LLP/LLOP while preserving manual edits."""
    user = _mk_user(db_session)
    liberty = _mk_liberty(db_session)
    tenure = _mk_tenure(db_session)

    llp_concept = BenefitConcept(id=str(uuid.uuid4()), concept_key="legal-liability-to-passengers", label="Legal Liability To Passengers")
    llop_concept = BenefitConcept(id=str(uuid.uuid4()), concept_key="legal-liability-of-passengers", label="Legal Liability Of Passengers")
    db_session.add_all([llp_concept, llop_concept])
    db_session.flush()

    uf, draft, sess = _mk_upload_session(
        db_session,
        user=user,
        tenure=tenure,
        draft_status="Ready",
        detected_company="Liberty",
        company_id=liberty.id,
        job_state="completed",
        fields={
            "insurance_company": {"value": "Liberty", "status": "ready"},
            "product_name": {"value": "auto365 Comprehensive Plus", "status": "ready"},
            "coverage_type": {"value": "Comprehensive", "status": "ready"},
            "coverage_amount": {"value": "17,000.00", "status": "ready"},
            "total_amount": {"value": "989.11", "status": "ready"},
            "basic_premium_vehicle": {"value": "868.93", "status": "ready"},
            "vehicle_type": {"value": "Car", "status": "ready"},
            "agreed_value": {"value": "Yes", "status": "ready"},
        },
    )
    db_session.add_all([
        DraftBenefitSelection(
            id=str(uuid.uuid4()),
            draft_id=draft.id,
            selection_key="catalog:llp",
            concept_id=llp_concept.id,
            item_kind="catalog",
            state="current",
            cost_status="paid",
            evidence_snapshot={"source": "extracted_addon", "raw_text": "Legal Liability To Passengers", "is_detected": True},
        ),
        DraftBenefitSelection(
            id=str(uuid.uuid4()),
            draft_id=draft.id,
            selection_key="catalog:llop",
            concept_id=llop_concept.id,
            item_kind="catalog",
            state="current",
            cost_status="paid",
            evidence_snapshot={"source": "extracted_addon", "raw_text": "Legal Liability Of Passengers", "is_detected": True},
        ),
    ])

    premature = TenureComparisonEntry(
        id=str(uuid.uuid4()),
        tenure_id=tenure.id,
        session_id=sess.id,
        company_id=None,
        company_name="20261221_JSS6524_Quotation_Liberty.pdf",
        sum_insured=Decimal("0.00"),
        motor_premium=Decimal("0.00"),
        towing_limit="50 km",
        towing_km="50 km",
        llp=None,
        llop=None,
        manual_overrides=[],
    )
    db_session.add(premature)
    db_session.commit()

    materialize_comparison_entries(db_session, tenure.id, sync_session_ids={sess.id})
    db_session.expire_all()

    healed = db_session.get(TenureComparisonEntry, premature.id)
    assert healed is not None
    assert healed.company_name == "Liberty"
    assert healed.company_id == liberty.id
    assert healed.sum_insured == Decimal("17000.00")
    assert healed.motor_premium == Decimal("989.11")
    assert healed.towing_limit == "100 km"
    assert healed.llp == "Included"
    assert healed.llop == "Included"

    # Now verify manual override protection: staff sets towing_limit manually to 200 km -> sync must NOT overwrite it
    healed.towing_limit = "200 km"
    healed.towing_km = "200 km"
    healed.manual_overrides = ["towing_limit"]
    db_session.commit()

    materialize_comparison_entries(db_session, tenure.id, sync_session_ids={sess.id})
    db_session.expire_all()
    assert db_session.get(TenureComparisonEntry, premature.id).towing_limit == "200 km"


def test_manual_override_meta_returns_actor_and_before_after(db_session: Session) -> None:
    """Fix 3: Comparison entry manual_override_meta exposes who changed a field, before->after, and when."""
    sabrina = _mk_user(db_session, name="Sabrina")
    liberty = _mk_liberty(db_session)
    tenure = _mk_tenure(db_session)
    _, _, sess = _mk_upload_session(
        db_session,
        user=sabrina,
        tenure=tenure,
        draft_status="Ready",
        detected_company="Liberty",
        company_id=liberty.id,
        fields={
            "insurance_company": {"value": "Liberty", "status": "ready"},
            "coverage_amount": {"value": "17,000.00", "status": "ready"},
            "total_amount": {"value": "989.11", "status": "ready"},
        },
    )
    entry = TenureComparisonEntry(
        id=str(uuid.uuid4()),
        tenure_id=tenure.id,
        session_id=sess.id,
        company_id=liberty.id,
        company_name="Liberty",
        sum_insured=Decimal("17000.00"),
        motor_premium=Decimal("989.11"),
        towing_limit="100 km",
        manual_overrides=["towing_limit"],
    )
    db_session.add(entry)
    db_session.add(
        WorkspaceChangeLog(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            session_id=sess.id,
            entry_id=entry.id,
            actor_id=sabrina.id,
            target_type="quotation",
            company_name="Liberty",
            field_key="towing_limit",
            field_label="Towing Limit",
            before_value="50 km",
            after_value="100 km",
        )
    )
    db_session.commit()

    meta_map = _load_entry_manual_override_meta(db_session, tenure.id, [entry])
    assert entry.id in meta_map
    assert meta_map[entry.id]["towing_limit"]["actor_name"] == "Sabrina"
    assert meta_map[entry.id]["towing_limit"]["before_value"] == "50 km"
    assert meta_map[entry.id]["towing_limit"]["after_value"] == "100 km"
    assert meta_map[entry.id]["towing_limit"]["edited_at"] is not None

    payload = read_marketing_comparison(db_session, tenure.id)
    assert len(payload["entries"]) == 1
    assert payload["entries"][0]["manual_override_meta"]["towing_limit"]["actor_name"] == "Sabrina"


def test_extract_vehicle_sum_insured_prefers_agreed_value_over_market_value() -> None:
    """Agreed Value must win over ISM-ABI Market Value (e.g. VNE8178 90000 vs 89300), while manual edits still win."""
    from app.services.marketing_comparison.benefits_extractor import _extract_vehicle_sum_insured

    fields = {
        "valuation_type": {"value": "Agreed Value", "status": "ready"},
        "agreed_value": {"value": "90000.00", "status": "ready"},
        "coverage_amount": {"value": "90000.00", "status": "ready"},
        "market_value": {"value": "89300.00", "status": "ready"},
        "sum_insured": {"value": "89300.00", "status": "ready"},
        "vehicle_type": {"value": "Car", "status": "ready"},
    }
    assert _extract_vehicle_sum_insured(fields) == Decimal("90000.00")

    manual_fields = dict(fields)
    manual_fields["sum_insured"] = {"value": "88000.00", "status": "manual_override"}
    assert _extract_vehicle_sum_insured(manual_fields) == Decimal("88000.00")


def test_post_extraction_sync_merges_extra_addons_without_wiping_existing(db_session: Session) -> None:
    """Re-syncing a finished draft must keep existing valid extra_addons keys (e.g. srcc) instead of wiping them."""
    user = _mk_user(db_session)
    liberty = _mk_liberty(db_session)
    tenure = _mk_tenure(db_session, plate="JRB8920")

    _, _, sess = _mk_upload_session(
        db_session,
        user=user,
        tenure=tenure,
        filename="20261103_JRB8920_Quotation_STMB_UCD.pdf",
        draft_status="Ready",
        detected_company="Liberty",
        company_id=liberty.id,
        job_state="completed",
        fields={
            "insurance_company": {"value": "Liberty", "status": "ready"},
            "coverage_type": {"value": "Comprehensive", "status": "ready"},
            "coverage_amount": {"value": "46,000.00", "status": "ready"},
            "total_amount": {"value": "1,250.00", "status": "ready"},
            "vehicle_type": {"value": "Car", "status": "ready"},
        },
    )
    entry = TenureComparisonEntry(
        id=str(uuid.uuid4()),
        tenure_id=tenure.id,
        session_id=sess.id,
        company_id=liberty.id,
        company_name="Liberty",
        sum_insured=Decimal("46000.00"),
        motor_premium=Decimal("1250.00"),
        towing_limit="100 km",
        extra_addons={"srcc": "Yes"},
        manual_overrides=[],
    )
    db_session.add(entry)
    db_session.commit()

    materialize_comparison_entries(db_session, tenure.id, sync_session_ids={sess.id})
    db_session.expire_all()

    refreshed = db_session.get(TenureComparisonEntry, entry.id)
    assert refreshed is not None
    assert refreshed.extra_addons.get("srcc") == "Yes"


def test_logo_override_normalize_and_studio_isolation(monkeypatch) -> None:
    """Verify logo_override validation, staff custom upload, Studio exclusion, and PDF/HTML parity."""
    from types import SimpleNamespace
    import io
    from PIL import Image

    from app.core.errors import AppError
    from app.domain.logo_override import normalize_logo_override
    from app.models.tables import BusinessAsset, TemplateAsset
    from app.rendering.template_renderer_design2 import render_design2_html
    from app.services import business_asset_service as bas
    from app.services import generation_service as gen_svc
    from app.services.generation_service import _snapshot_assets
    from app.services.marketing_comparison_service import save_comparison_entry

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[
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
            RoadTaxRule.__table__,
            Batch.__table__,
            UploadedFile.__table__,
            ExtractionRecord.__table__,
            ExtractionBenefitLine.__table__,
            QuotationDraft.__table__,
            DraftBenefitSelection.__table__,
            DraftSourceLineDecision.__table__,
            RenderSnapshot.__table__,
            GeneratedPdfVersion.__table__,
            SessionModel.__table__,
            Job.__table__,
            QuotationActivity.__table__,
            TenureComparisonEntry.__table__,
            TenureQuoteTask.__table__,
            TrashRecord.__table__,
            WorkspaceChangeLog.__table__,
            BusinessAsset.__table__,
            TemplateAsset.__table__,
        ],
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSession()
    try:
        staff = _mk_user(db, name="StaffUser")
        tenure = _mk_tenure(db, plate="AIG1234")

        # Studio logo asset (visible in Studio + logo library)
        studio_logo = BusinessAsset(
            id=str(uuid.uuid4()),
            asset_key=f"studio:etiqa:{uuid.uuid4().hex[:6]}",
            asset_kind="company_logo",
            category="Company Logos",
            label="Etiqa Studio Logo",
            original_filename="etiqa.png",
            content_type="image/png",
            content_hash="a" * 64,
            storage_path="assets/original/aa/etiqa.png",
            size_bytes=1024,
            width_px=200,
            height_px=80,
            has_transparency=True,
            derivative_manifest={},
            revision=1,
            status="active",
        )
        db.add(studio_logo)
        etiqa = InsuranceCompany(
            id=str(uuid.uuid4()),
            name="Etiqa",
            slug="etiqa",
            status="active",
            logo_asset_id=studio_logo.id,
        )
        db.add(etiqa)
        db.commit()

        # Mock SupabaseStorage for quote-scoped custom logo upload
        uploaded_paths: list[str] = []
        bucket_ensured_calls = 0
        fail_first_upload = {"flag": False}

        class _FakeStorage:
            def __init__(self, _settings):
                pass

            def ensure_bucket(self):
                nonlocal bucket_ensured_calls
                bucket_ensured_calls += 1

            def upload_asset(self, path, _data, _ctype):
                if fail_first_upload["flag"]:
                    from app.storage.supabase import StorageError
                    fail_first_upload["flag"] = False
                    raise StorageError("Simulated bucket mime mismatch")
                uploaded_paths.append(path)

            def delete_pdf(self, path):
                pass

        monkeypatch.setattr(bas, "SupabaseStorage", _FakeStorage)
        buf = io.BytesIO()
        Image.new("RGBA", (120, 60), (20, 40, 200, 255)).save(buf, format="PNG")
        png_bytes = buf.getvalue()
        fake_settings = SimpleNamespace(max_asset_bytes=5 * 1024 * 1024, max_asset_pixels=20_000_000)

        custom = bas.upload_quote_custom_logo(db, fake_settings, staff, filename="aig-custom.png", data=png_bytes)
        assert custom["id"]
        assert any(p.startswith("assets/quote_custom_logos/") for p in uploaded_paths)

        # Mismatched extension: real WEBP bytes named .png -> normalized cleanly to PNG + retries after ensure_bucket
        webp_buf = io.BytesIO()
        Image.new("RGB", (100, 40), (220, 30, 30)).save(webp_buf, format="WEBP")
        fail_first_upload["flag"] = True
        webp_custom = bas.upload_quote_custom_logo(
            db, fake_settings, staff, filename="aig-downloaded.png", data=webp_buf.getvalue()
        )
        assert webp_custom["id"]
        assert bucket_ensured_calls == 1
        webp_asset = db.get(BusinessAsset, webp_custom["id"])
        assert webp_asset.content_type == "image/png"
        assert webp_asset.original_filename.endswith(".png")

        # Clean SVG upload succeeds with empty derivative_manifest; unsafe SVG with <script> is rejected
        clean_svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40"><rect width="100" height="40" fill="#111"/></svg>'
        svg_custom = bas.upload_quote_custom_logo(db, fake_settings, staff, filename="aig-vector.svg", data=clean_svg)
        svg_asset = db.get(BusinessAsset, svg_custom["id"])
        assert svg_asset.content_type == "image/svg+xml"
        assert svg_asset.derivative_manifest == {}
        with pytest.raises(AppError):
            bas.upload_quote_custom_logo(
                db,
                fake_settings,
                staff,
                filename="bad.svg",
                data=b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            )

        # Quote custom logo MUST be hidden from Studio Asset Library and categories
        studio_list = bas.list_business_assets(db, staff, search="", kind=None, page=1, page_size=50)
        assert [item["id"] for item in studio_list["items"]] == [studio_logo.id]
        cats = bas.list_business_asset_categories(db, staff)
        assert [c["category"] for c in cats] == ["Company Logos"]

        # Stored company logo library includes Studio logo with company name
        lib = bas.list_stored_company_logos(db, staff)
        assert len(lib) == 1
        assert lib[0]["asset_id"] == studio_logo.id
        assert lib[0]["company_name"] == "Etiqa"

        # Normalizer checks
        assert normalize_logo_override(db, None) is None
        assert normalize_logo_override(db, {"mode": "default"}) is None
        assert normalize_logo_override(db, {"mode": "text", "text": "  AIG  "}) == {"mode": "text", "text": "AIG"}
        assert normalize_logo_override(db, {"mode": "text", "text": "   "}) is None
        assert normalize_logo_override(
            db, {"mode": "asset", "asset_id": custom["id"], "source": "upload", "label": "aig.png"}
        )["asset_id"] == custom["id"]
        with pytest.raises(AppError):
            normalize_logo_override(db, {"mode": "invalid"})
        with pytest.raises(AppError):
            normalize_logo_override(db, {"mode": "asset", "asset_id": str(uuid.uuid4())})
        with pytest.raises(AppError):
            normalize_logo_override(db, {"mode": "text", "text": "A" * 21})

        # Sync comparison entry <-> QuotationDraft display_options + revision bump
        _, _, sess = _mk_upload_session(
            db,
            user=staff,
            tenure=tenure,
            filename="aig_quote.pdf",
            draft_status="Ready",
            detected_company="AIG",
            company_id=None,
            job_state="completed",
            fields={"insurance_company": {"value": "AIG", "status": "ready"}, "total_amount": {"value": "1,000.00"}},
        )
        entry = TenureComparisonEntry(
            id=str(uuid.uuid4()),
            tenure_id=tenure.id,
            session_id=sess.id,
            company_name="AIG",
            sum_insured=Decimal("50000.00"),
            motor_premium=Decimal("1000.00"),
            towing_limit="Not Included",
            manual_overrides=[],
        )
        db.add(entry)
        db.commit()
        init_rev = sess.draft.revision or 1

        # Set text override
        save_comparison_entry(
            db,
            tenure.id,
            {
                "id": entry.id,
                "company_name": "AIG",
                "sum_insured": 50000,
                "motor_premium": 1000,
                "logo_override": {"mode": "text", "text": "AIG"},
            },
        )
        db.expire_all()
        entry_after_text = db.get(TenureComparisonEntry, entry.id)
        draft_after_text = db.get(QuotationDraft, sess.draft_id)
        assert entry_after_text.logo_override == {"mode": "text", "text": "AIG"}
        assert draft_after_text.display_options["insurer_logo_override"] == {"mode": "text", "text": "AIG"}
        assert draft_after_text.revision == init_rev + 1

        # Render Design 2 HTML with text override -> bordered AIG badge box, no broken img fallback
        html = render_design2_html(
            {"insurance_company": "AIG", "vehicle_no": "AIG1234", "customer_name": "Test Client"},
            template_config={},
            render_context={"display_options": draft_after_text.display_options},
            resolved_assets={},
            db=db,
        )
        assert "border: 1.5px solid #0F172A" in html
        assert ">AIG</div>" in html

        # _snapshot_assets blanks insurer_logo in text mode (stub system default assets for offline unit test)
        monkeypatch.setattr(gen_svc, "resolve_template_asset", lambda _db, _aid: b"\x89PNG\r\n\x1a\n")
        cfg_text, _, _ = _snapshot_assets(db, {"assets": {"insurer_logo": studio_logo.id}}, {}, draft_after_text)
        assert cfg_text["assets"]["insurer_logo"] == ""

        # Set custom uploaded asset override -> freezes custom asset in _snapshot_assets
        save_comparison_entry(
            db,
            tenure.id,
            {
                "id": entry.id,
                "company_name": "AIG",
                "sum_insured": 50000,
                "motor_premium": 1000,
                "logo_override": {"mode": "asset", "asset_id": custom["id"], "source": "upload", "label": "aig-custom.png"},
            },
        )
        db.expire_all()
        draft_after_asset = db.get(QuotationDraft, sess.draft_id)
        cfg_asset, assets_bundle, _ = _snapshot_assets(db, {"assets": {}}, {}, draft_after_asset)
        assert cfg_asset["assets"]["insurer_logo"] == custom["id"]
        assert custom["id"] in assets_bundle["manifest"]

        # Clear override -> removes from both entry and draft display_options
        save_comparison_entry(
            db,
            tenure.id,
            {
                "id": entry.id,
                "company_name": "AIG",
                "sum_insured": 50000,
                "motor_premium": 1000,
                "logo_override": None,
            },
        )
        db.expire_all()
        assert db.get(TenureComparisonEntry, entry.id).logo_override is None
        assert "insurer_logo_override" not in (db.get(QuotationDraft, sess.draft_id).display_options or {})
    finally:
        db.close()
        engine.dispose()

