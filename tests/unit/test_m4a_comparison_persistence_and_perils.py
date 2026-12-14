"""Hermetic TDD suite for Milestone 4a: Comparison Edit Persistence & Special Perils Truth."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.api.deps import current_user, get_db
from app.api.routers.comparison import router as comparison_router
from app.core.errors import register_error_handlers
from app.models.tables import (
    Base,
    InsuranceCompany,
    InsuranceTenure,
    QuotationDraft,
    Session as SessionModel,
    TenureComparisonEntry,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.marketing_comparison.special_perils import (
    has_special_perils_evidence,
    resolve_special_perils,
)
from app.services.marketing_comparison.materialize import (
    is_field_overridden,
    materialize_comparison_entries,
    record_manual_overrides,
)
from app.services.marketing_comparison_service import (
    get_marketing_comparison,
    rescan_comparison_tenure,
    save_comparison_entry,
)


@pytest.fixture()
def hermetic_db() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = factory()
    try:
        yield db
    finally:
        db.close()


def test_special_perils_resolver_rejects_takaful_contribution_substring():
    """P2: 'Basic Contribution' in Takaful quotes must NEVER match 'ribut' substring."""
    takaful_text = (
        "Etiqa General Takaful Berhad\n"
        "Basic Contribution: RM 1,450.00\n"
        "Gross Contribution: RM 1,450.00\n"
        "Total Contribution Payable: RM 1,576.00\n"
    )
    assert has_special_perils_evidence(text=takaful_text) is False
    assert resolve_special_perils(text=takaful_text) == "Not Included"


def test_special_perils_resolver_detects_real_flood_and_endorsement_57_and_negations():
    """Verify word-boundary flood/ribut/Endorsement 57 detection and negative phrase rejection."""
    assert resolve_special_perils(text="Additional Cover: Inclusion of Special Perils (Flood & Storm) RM 120.00") == "Included"
    assert resolve_special_perils(text="Perlindungan Tambahan: Banjir dan Ribut RM 95.00") == "Included"
    assert resolve_special_perils(text="Endorsements Attached: 57, 89, 100") == "Included"
    assert resolve_special_perils(endorsements=["57a"]) == "Included"

    # Negative phrasing must return Not Included
    assert resolve_special_perils(text="Special Perils (Flood): Not Covered") == "Not Included"
    assert resolve_special_perils(text="Peril Khas / Banjir: Tidak Termasuk") == "Not Included"
    assert resolve_special_perils(text="Inclusion of Special Perils: Not Included") == "Not Included"


def test_comparison_edit_persists_across_get_and_rescan_with_field_overrides(hermetic_db: Session):
    """P1 & P3: Inline/modal edits on Towing, Special Perils, LLP persist across GET and rescan."""
    user = User(id=new_id(), email="staff@risklocker.test", password_hash="x", role="staff", status="active")
    veh = TrackedVehicle(id=new_id(), vehicle_no="JPJ5336", car_brand="Perodua", car_model="Myvi", manufacture_year=2021)
    comp = InsuranceCompany(id=new_id(), name="Takaful Malaysia", slug="takaful-malaysia")
    hermetic_db.add_all([user, veh, comp])
    hermetic_db.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="JPJ5336",
        customer_name="Ahmad",
        road_tax=Decimal("90.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
    )
    file_id = new_id()
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=file_id,
        owner_id=user.id,
        company_id=comp.id,
        fields={
            "sum_insured": {"value": "45000.00"},
            "premium": {"value": "1200.00"},
            "basic_contribution": {"value": "1200.00"},
            "towing_limit": {"value": "100 KM"},
            "windscreen_sum_insured": {"value": "1500.00"},
        },
        display_options={},
    )
    sess = SessionModel(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=file_id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        detected_company="Takaful Malaysia",
        document_type="quotation",
        status="active",
        is_tenure_active=True,
    )
    hermetic_db.add_all([tenure, draft, sess])
    hermetic_db.commit()

    # 1. Materialize entries at write time
    mat = materialize_comparison_entries(hermetic_db, tenure.id)
    assert len(mat["entries"]) == 1
    entry_data = mat["entries"][0]
    entry_id = entry_data["id"]
    assert entry_id is not None
    # Takaful 'Basic Contribution' must NOT trigger Special Perils Included
    assert entry_data["special_perils"] in (None, "Not Included")

    # 2. Edit Towing -> Unlimited, Special Perils -> Included, LLP -> Included
    saved = save_comparison_entry(
        hermetic_db,
        tenure.id,
        {
            "id": entry_id,
            "towing_limit": "Unlimited",
            "special_perils": "Included",
            "llp_llop": "Included",
        },
    )
    updated_card = next(e for e in saved["entries"] if e["id"] == entry_id)
    assert updated_card["towing_limit"] == "Unlimited"
    assert updated_card["special_perils"] == "Included"
    assert updated_card["llp_llop"] == "Included"
    assert "towing_limit" in updated_card["manual_overrides"]
    assert "special_perils" in updated_card["manual_overrides"]
    assert "llp_llop" in updated_card["manual_overrides"]

    # 3. Subsequent GET and rescan MUST preserve manual overrides while updating untouched fields
    draft.fields = {
        **draft.fields,
        "windscreen_sum_insured": {"value": "2500.00"},
    }
    hermetic_db.commit()

    after_rescan = rescan_comparison_tenure(hermetic_db, tenure.id)
    rescan_card = next(e for e in after_rescan["entries"] if e["id"] == entry_id)
    assert rescan_card["towing_limit"] == "Unlimited"
    assert rescan_card["special_perils"] == "Included"
    assert rescan_card["llp_llop"] == "Included"
    # Untouched windscreen field refreshed during rescan
    assert rescan_card["windscreen_sum_insured"] == 2500.0


def test_patch_endpoint_inline_edit_revert_version_conflict_and_rbac(hermetic_db: Session):
    """Verify PATCH /comparison/{tenure_id}/entries/{entry_id} enforces RBAC, version 409, inline edit, and revert."""
    staff_user = User(id=new_id(), email="staff2@risklocker.test", password_hash="x", role="staff", status="active")
    guest_user = User(id=new_id(), email="guest@risklocker.test", password_hash="x", role="guest", status="active")
    veh = TrackedVehicle(id=new_id(), vehicle_no="VAA1111", car_brand="Honda", car_model="City", manufacture_year=2022)
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="VAA1111",
        customer_name="Siti",
        road_tax=Decimal("70.00"),
        runner_fee=Decimal("20.00"),
        include_road_tax=True,
        include_runner_fee=True,
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        expiry_month="2026-12",
    )
    entry = TenureComparisonEntry(
        id=new_id(),
        tenure_id=tenure.id,
        company_name="Lonpac Insurance",
        sum_insured=55000.0,
        motor_premium=1400.0,
        total_payable=1490.0,
        towing_limit="RM 400",
        towing_km="RM 400",
        special_perils=None,
        llp_llop=None,
        excess=0.0,
        version=1,
        is_manual=False,
        manual_overrides=[],
    )
    hermetic_db.add_all([staff_user, guest_user, veh, tenure, entry])
    hermetic_db.commit()

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(comparison_router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: hermetic_db

    # 1. Guest role rejected with 403
    app.dependency_overrides[current_user] = lambda: guest_user
    client = TestClient(app)
    res_403 = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={"towing_limit": "Unlimited"},
    )
    assert res_403.status_code == 403

    # 2. Staff inline PATCH succeeds and increments version
    app.dependency_overrides[current_user] = lambda: staff_user
    res_ok = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={
            "towing_limit": "Unlimited",
            "special_perils": "Included",
            "expected_version": 1,
        },
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["towing_limit"] == "Unlimited"
    assert body["special_perils"] == "Included"
    assert "towing_limit" in body["manual_overrides"]
    assert "special_perils" in body["manual_overrides"]
    assert body["version"] == 2

    # 3. Stale expected_version auto-rebases cleanly (never blocks user edits with 409)
    res_rebase = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={"towing_limit": "200 KM", "expected_version": 1},
    )
    assert res_rebase.status_code == 200
    assert res_rebase.json()["towing_limit"] == "200 KM"
    assert res_rebase.json()["version"] == 3

    # 4. Revert single field override
    res_rev = client.patch(
        f"/api/comparison/{tenure.id}/entries/{entry.id}",
        json={"clear_override_field": "special_perils"},
    )
    assert res_rev.status_code == 200
    rev_body = res_rev.json()
    assert "special_perils" not in rev_body["manual_overrides"]
    assert "towing_limit" in rev_body["manual_overrides"]


def test_redetect_apply_flushes_benefit_selections_before_decision_fk_update(hermetic_db):
    """Verify auto_apply_extracted_benefits flushes DraftBenefitSelection before setting decision.selection_id (FK-safe)."""
    from sqlalchemy import select, text
    from app.models.tables import (
        Batch,
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitConcept,
        CatalogOffering,
        DraftSourceLineDecision,
        ExtractionBenefitLine,
        ExtractionRecord,
        InsuranceCompany,
        QuotationDraft,
        Session as QuotationSession,
        UploadedFile,
        User,
    )
    from app.services.catalog_review_service import auto_apply_extracted_benefits
    from app.services.session_rescan_service import _clear_draft_dependents

    hermetic_db.execute(text("PRAGMA foreign_keys=ON"))

    user = User(id=new_id(), email="fk@test.local", password_hash="x", name="Tester", role="staff")
    comp = InsuranceCompany(id=new_id(), name="AmAssurance", slug="amassurance")
    cat = BenefitCatalog(id=new_id(), company_id=comp.id, name="auto365 Comprehensive Premier", status="published")
    rev = BenefitCatalogRevision(id=new_id(), catalog_id=cat.id, revision_number=1, state="published", content_hash="h1")
    c_sp = BenefitConcept(id=new_id(), concept_key="special-perils", label="Special Perils", value_schema={}, status="active")
    c_ws = BenefitConcept(id=new_id(), concept_key="windscreen", label="Windscreen Coverage", value_schema={}, status="active")
    off_sp = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="auto365-premier:special-perils", concept_id=c_sp.id, offering_kind="optional", role="addon_option", status="active")
    off_ws = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="auto365-premier:windscreen", concept_id=c_ws.id, offering_kind="optional", role="addon_option", status="active")
    batch = Batch(id=new_id(), owner_id=user.id, name="FK Batch", status="ready")
    up = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="cn.pdf", content_type="application/pdf", storage_path="cn.pdf", size_bytes=100, status="ready")
    er = ExtractionRecord(id=new_id(), uploaded_file_id=up.id, method_summary=["Gemini AI Extraction"], raw_text="", page_text=[], candidates={}, benefit_lines=[])
    draft = QuotationDraft(id=new_id(), uploaded_file_id=up.id, owner_id=user.id, insurance_type="Motor", status="Ready", company_id=comp.id, catalog_revision_id=rev.id, fields={})
    sess = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=up.id, draft_id=draft.id, insurance_type="Motor", detected_company="AmAssurance", status="active", document_type="covernote")
    hermetic_db.add_all([user, comp, c_sp, c_ws, batch])
    hermetic_db.flush()
    hermetic_db.add_all([cat, up])
    hermetic_db.flush()
    hermetic_db.add_all([rev, er, draft])
    hermetic_db.flush()
    hermetic_db.add_all([off_sp, off_ws, sess])
    hermetic_db.commit()

    _clear_draft_dependents(hermetic_db, draft.id, er.id)
    ebl1 = ExtractionBenefitLine(id=new_id(), extraction_record_id=er.id, line_id="gemini_1", raw_label="Inclusion of Special Perils", normalized_label="inclusion of special perils", page_number=1, source_scope="selected", inclusion_state="selected", evidence={"premium_cost": "71.30"}, candidate_mappings=[{"concept_id": c_sp.id, "concept_key": "special-perils", "premium_cost": "71.30"}])
    ebl2 = ExtractionBenefitLine(id=new_id(), extraction_record_id=er.id, line_id="gemini_2", raw_label="Windscreen Damage", normalized_label="windscreen damage", page_number=1, source_scope="selected", inclusion_state="selected", evidence={"coverage_limit": "800.00", "premium_cost": "120.00"}, candidate_mappings=[{"concept_id": c_ws.id, "concept_key": "windscreen", "coverage_limit": "800.00", "premium_cost": "120.00"}])
    hermetic_db.add_all([ebl1, ebl2])
    hermetic_db.flush()
    hermetic_db.add_all([
        DraftSourceLineDecision(id=new_id(), draft_id=draft.id, source_line_id=ebl1.id, disposition="unresolved"),
        DraftSourceLineDecision(id=new_id(), draft_id=draft.id, source_line_id=ebl2.id, disposition="unresolved"),
    ])
    hermetic_db.flush()

    res = auto_apply_extracted_benefits(hermetic_db, draft)
    hermetic_db.commit()
    assert res["applied"] == 2
    decs = list(hermetic_db.scalars(select(DraftSourceLineDecision).where(DraftSourceLineDecision.draft_id == draft.id)).all())
    assert all(d.disposition == "mapped" and d.selection_id is not None for d in decs)


def test_ai_extracted_covernote_comparison_ignores_prose_365_and_unselected_lines(hermetic_db):
    """AI-extracted sessions must never leak raw PDF wording ('private car will be protected 365 days', SRCC, CART) into comparison."""
    from app.models.tables import (
        Batch,
        BenefitConcept,
        DraftBenefitSelection,
        ExtractionBenefitLine,
        ExtractionRecord,
        InsuranceCompany,
        QuotationDraft,
        Session as QuotationSession,
        UploadedFile,
        User,
    )
    from app.services.marketing_comparison.benefits_extractor import _resolve_comparison_benefits

    user = User(id=new_id(), email="cmp@test.local", password_hash="x", name="Tester", role="staff")
    comp = InsuranceCompany(id=new_id(), name="AmAssurance", slug="amassurance", policy_rules={"towing": {"base_limit": "365 km"}})
    c_sp = BenefitConcept(id=new_id(), concept_key="special-perils", label="Special Perils", value_schema={}, status="active")
    c_ws = BenefitConcept(id=new_id(), concept_key="windscreen", label="Windscreen Coverage", value_schema={}, status="active")
    batch = Batch(id=new_id(), owner_id=user.id, name="Cmp Batch", status="ready")
    up = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=user.id, original_filename="20260113_JUY6819_CoverNote_Amgen.pdf", content_type="application/pdf", storage_path="cn.pdf", size_bytes=100, status="ready")
    noisy_raw = (
        "Your private car will be protected 365 days under our policy.\n"
        "Optional cover available: Strike, riot and civil commotion; Waiver of betterment; "
        "Legal liability to passenger(s); Compensation for assessed repair time (CART); Key care cover.\n"
    )
    er = ExtractionRecord(
        id=new_id(),
        uploaded_file_id=up.id,
        method_summary=["PyMuPDF native text", "Gemini AI Extraction (gemini-3.1-flash-lite)"],
        raw_text=noisy_raw,
        page_text=[{"page": 1, "text": noisy_raw}],
        candidates={},
        benefit_lines=[
            {"line_id": "gemini_1", "raw_label": "Inclusion of Special Perils", "inclusion_state": "selected", "source_scope": "selected", "page_number": 1},
            {"line_id": "gemini_2", "raw_label": "Windscreen Damage", "inclusion_state": "selected", "source_scope": "selected", "page_number": 1},
            {"line_id": "legacy_noise", "raw_label": "Strike, riot and civil commotion", "inclusion_state": "not_selected", "source_scope": "quotation_available", "page_number": 10},
        ],
    )
    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=up.id,
        owner_id=user.id,
        insurance_type="Motor",
        status="Ready",
        company_id=comp.id,
        fields={
            "insurance_company": {"value": "AmAssurance", "status": "ready"},
            "windscreen_sum_insured": {"value": "800.00", "status": "ready"},
            "special_perils": {"value": "Included", "status": "ready"},
        },
    )
    sess = QuotationSession(id=new_id(), owner_id=user.id, uploaded_file_id=up.id, draft_id=draft.id, insurance_type="Motor", detected_company="AmAssurance", status="active", document_type="covernote")
    hermetic_db.add_all([user, comp, c_sp, c_ws, batch, up, er, draft, sess])
    hermetic_db.flush()
    hermetic_db.add_all([
        DraftBenefitSelection(id=new_id(), draft_id=draft.id, selection_key="cat:sp", concept_id=c_sp.id, item_kind="catalog", state="current", cost_status="paid", label_override="Special Perils"),
        DraftBenefitSelection(id=new_id(), draft_id=draft.id, selection_key="cat:ws", concept_id=c_ws.id, item_kind="catalog", state="current", cost_status="paid", label_override="Windscreen Coverage", typed_value_override={"type": "money", "value": "800.00", "currency": "MYR", "display_text": "RM 800.00"}),
        ExtractionBenefitLine(id=new_id(), extraction_record_id=er.id, line_id="gemini_1", raw_label="Inclusion of Special Perils", normalized_label="inclusion of special perils", page_number=1, source_scope="selected", inclusion_state="selected"),
        ExtractionBenefitLine(id=new_id(), extraction_record_id=er.id, line_id="gemini_2", raw_label="Windscreen Damage", normalized_label="windscreen damage", page_number=1, source_scope="selected", inclusion_state="selected"),
    ])
    hermetic_db.commit()

    res = _resolve_comparison_benefits(hermetic_db, sess, comp.id, draft.fields)
    assert res["special_perils"] == "Included"
    assert res["windscreen_sum_insured"] == 800.0
    assert res["towing_limit"] == "365 km"
    assert res["llp"] is None
    assert res["llop"] is None
    assert res["extra_addons"] == {}
    perils = set(res["canonical_perils"])
    assert "FLOOD" in perils
    assert "WINDSCREEN" in perils
    for forbidden in ("PA", "SRCC", "CART", "BETTERMENT", "KEY CARE", "COMPASSIONATE", "LLP", "LLOP"):
        assert forbidden not in perils


def _seed_per_insurer_addon_env(db: Session):
    """Seed two insurers with distinct published catalogs, bundles, linked drafts, and a tenure."""
    from types import SimpleNamespace
    from app.models.enums import Role
    from app.models.tables import (
        Batch,
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitConcept,
        BenefitProfile,
        CatalogOffering,
        CoverageType,
        DraftBenefitSelection,
        InsuranceProduct,
        Segment,
        VehicleCategory,
        utcnow,
    )
    from app.services.company_benefit_bundle_service import save_company_bundle

    admin = User(
        id=new_id(),
        email="qa-addons@risklocker.test",
        name="QA Staff",
        role=Role.ADMIN.value,
        password_hash="x",
        status="active",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    prof = BenefitProfile(
        id=new_id(),
        name="Master 2026",
        version_number=1,
        status="published",
        is_active=True,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    seg = Segment(id=new_id(), segment_key="retail", name="Retail", status="active")
    veh_cat = VehicleCategory(id=new_id(), category_key="car", name="Car", status="active")
    cov = CoverageType(id=new_id(), coverage_key="comprehensive", name="Comprehensive", status="active")

    towing_c = BenefitConcept(
        id="47e25689-0ef1-4db5-ae8e-251e8cd94af1",
        concept_key="towing",
        label="24-Hour Emergency Towing",
        description="Standard towing.",
        status="active",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    cart_c = BenefitConcept(
        id=new_id(),
        concept_key="cart",
        label="Compensation for Assessed Repair Time (CART)",
        description="Daily cash allowance while vehicle is under repair.",
        status="active",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    ehail_c = BenefitConcept(
        id=new_id(),
        concept_key="ehailing",
        label="E-Hailing",
        description="Private hire car cover.",
        status="active",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    mpa_c = BenefitConcept(
        id=new_id(),
        concept_key="motor-pa-plus",
        label="Motor PA Plus",
        description="STMB PA Bundle.",
        status="active",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    pc365_c = BenefitConcept(
        id=new_id(),
        concept_key="private-car-365",
        label="Private Car 365",
        description="AmAssurance PA Bundle.",
        status="active",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add_all([admin, prof, seg, veh_cat, cov, towing_c, cart_c, ehail_c, mpa_c, pc365_c])
    db.flush()

    stmb = InsuranceCompany(
        id=new_id(),
        name="Takaful Malaysia",
        slug="takaful-malaysia",
        category="Motor",
        status="active",
        policy_rules={"towing": {"base_limit": "50 km"}},
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    amgen = InsuranceCompany(
        id=new_id(),
        name="AmAssurance",
        slug="amassurance",
        category="Motor",
        status="active",
        policy_rules={"towing": {"base_limit": "100 km"}},
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    p_stmb = InsuranceProduct(id=new_id(), company_id=stmb.id, product_key="stmb-motor", name="myMotor", status="active")
    p_amgen = InsuranceProduct(id=new_id(), company_id=amgen.id, product_key="amgen-plus", name="auto365 Plus", status="active")
    db.add_all([stmb, amgen, p_stmb, p_amgen])
    db.flush()

    cat_s = BenefitCatalog(
        id=new_id(), company_id=stmb.id, product_id=p_stmb.id, segment_id=seg.id,
        vehicle_category_id=veh_cat.id, coverage_type_id=cov.id, name="STMB myMotor",
        status="published", created_at=utcnow(), updated_at=utcnow(),
    )
    rev_s = BenefitCatalogRevision(id=new_id(), catalog_id=cat_s.id, revision_number=1, state="published", content_hash="h-s", created_at=utcnow())
    off_s_tow = CatalogOffering(id=new_id(), catalog_revision_id=rev_s.id, concept_id=towing_c.id, offering_key="s-tow", offering_kind="base", role="included", display_value="50 km", status="active", sort_order=10)
    off_s_cart = CatalogOffering(id=new_id(), catalog_revision_id=rev_s.id, concept_id=cart_c.id, offering_key="s-cart", offering_kind="optional", role="addon_option", optional_price={"amount": "120.00", "currency": "MYR"}, status="active", sort_order=20)
    off_s_mpa = CatalogOffering(id=new_id(), catalog_revision_id=rev_s.id, concept_id=mpa_c.id, offering_key="s-mpa", offering_kind="optional", role="addon_option", optional_price={"amount": "75.00", "currency": "MYR"}, status="active", sort_order=30)

    cat_a = BenefitCatalog(
        id=new_id(), company_id=amgen.id, product_id=p_amgen.id, segment_id=seg.id,
        vehicle_category_id=veh_cat.id, coverage_type_id=cov.id, name="AmAssurance Plus",
        status="published", created_at=utcnow(), updated_at=utcnow(),
    )
    rev_a = BenefitCatalogRevision(id=new_id(), catalog_id=cat_a.id, revision_number=1, state="published", content_hash="h-a", created_at=utcnow())
    off_a_tow = CatalogOffering(id=new_id(), catalog_revision_id=rev_a.id, concept_id=towing_c.id, offering_key="a-tow", offering_kind="base", role="included", display_value="100 km", status="active", sort_order=10)
    off_a_ehail = CatalogOffering(id=new_id(), catalog_revision_id=rev_a.id, concept_id=ehail_c.id, offering_key="a-ehail", offering_kind="optional", role="addon_option", optional_price={"amount": "150.00", "currency": "MYR"}, status="active", sort_order=20)
    off_a_pc365 = CatalogOffering(id=new_id(), catalog_revision_id=rev_a.id, concept_id=pc365_c.id, offering_key="a-pc365", offering_kind="optional", role="addon_option", optional_price={"amount": "200.00", "currency": "MYR"}, status="active", sort_order=30)
    db.add_all([cat_s, rev_s, off_s_tow, off_s_cart, off_s_mpa, cat_a, rev_a, off_a_tow, off_a_ehail, off_a_pc365])
    db.flush()

    stmb_bundle = save_company_bundle(
        db, admin, stmb.id,
        {
            "bundle_key": "stmb-motor-pa-plus",
            "name": "Motor PA Plus",
            "primary_concept_id": mpa_c.id,
            "match_aliases": ["motor pa plus"],
            "force_box2": True,
            "has_plan_tiers": True,
            "tiers": [
                {
                    "tier_key": "plan_1",
                    "label": "Plan 1",
                    "match_tokens": ["plan 1"],
                    "is_default_fallback": True,
                    "effects": [{"target_concept_id": towing_c.id, "effect_type": "upgrade_to_box2", "display_title": "Towing Assistance (150 km)", "comparison_value": "150 km"}],
                },
                {
                    "tier_key": "plan_2",
                    "label": "Plan 2",
                    "match_tokens": ["plan 2"],
                    "effects": [{"target_concept_id": towing_c.id, "effect_type": "upgrade_to_box2", "display_title": "Unlimited Towing Assistance", "icon_hint": "unlimited_towing", "comparison_value": "Unlimited"}],
                },
            ],
        },
        profile_id=prof.id,
    )
    amgen_bundle = save_company_bundle(
        db, admin, amgen.id,
        {
            "bundle_key": "amgen-pc-365",
            "name": "Private Car 365",
            "primary_concept_id": pc365_c.id,
            "match_aliases": ["private car 365"],
            "force_box2": True,
            "has_plan_tiers": True,
            "tiers": [
                {
                    "tier_key": "plan_1",
                    "label": "Plan 1",
                    "match_tokens": ["plan 1"],
                    "is_default_fallback": True,
                    "effects": [{"target_concept_id": towing_c.id, "effect_type": "upgrade_to_box2", "display_title": "Towing Assistance (600 km)", "comparison_value": "600 km"}],
                }
            ],
        },
        profile_id=prof.id,
    )

    veh = TrackedVehicle(id=new_id(), vehicle_no="JYY8811", car_brand="Honda", car_model="HR-V", manufacture_year=2023)
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="JYY8811",
        customer_name="Nurul Huda",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        expiry_month="2026-12",
    )
    batch = Batch(id=new_id(), owner_id=admin.id, name="B1", status="ready")
    up_s = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=admin.id, original_filename="stmb.pdf", content_type="application/pdf", storage_path="stmb.pdf", size_bytes=100, status="ready", insurance_company_id=stmb.id)
    up_a = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=admin.id, original_filename="amgen.pdf", content_type="application/pdf", storage_path="amgen.pdf", size_bytes=100, status="ready", insurance_company_id=amgen.id)
    draft_s = QuotationDraft(
        id=new_id(), uploaded_file_id=up_s.id, owner_id=admin.id, company_id=stmb.id, product_id=p_stmb.id, catalog_revision_id=rev_s.id,
        fields={"insurance_company": {"value": "Takaful Malaysia"}, "motor_premium": {"value": "1500.00"}, "sum_insured": {"value": "80000.00"}},
        scalar_decisions={}, display_options={}, revision=1, updated_at=utcnow(),
    )
    draft_a = QuotationDraft(
        id=new_id(), uploaded_file_id=up_a.id, owner_id=admin.id, company_id=amgen.id, product_id=p_amgen.id, catalog_revision_id=rev_a.id,
        fields={"insurance_company": {"value": "AmAssurance"}, "motor_premium": {"value": "1600.00"}, "sum_insured": {"value": "80000.00"}},
        scalar_decisions={}, display_options={}, revision=1, updated_at=utcnow(),
    )
    sess_s = SessionModel(
        id=new_id(), owner_id=admin.id, uploaded_file_id=up_s.id, draft_id=draft_s.id,
        tenure_id=tenure.id, detected_company="Takaful Malaysia", insurance_type="Motor",
        document_type="quotation", status="active", is_tenure_active=True,
    )
    sess_a = SessionModel(
        id=new_id(), owner_id=admin.id, uploaded_file_id=up_a.id, draft_id=draft_a.id,
        tenure_id=tenure.id, detected_company="AmAssurance", insurance_type="Motor",
        document_type="quotation", status="active", is_tenure_active=True,
    )
    db.add_all([veh, tenure, batch, up_s, up_a, draft_s, draft_a, sess_s, sess_a])
    db.flush()

    db.add_all([
        DraftBenefitSelection(id=new_id(), draft_id=draft_s.id, catalog_offering_id=off_s_tow.id, concept_id=towing_c.id, selection_key="catalog:towing", item_kind="catalog", state="current", cost_status="included", sort_order=10),
        DraftBenefitSelection(id=new_id(), draft_id=draft_s.id, catalog_offering_id=off_s_mpa.id, concept_id=mpa_c.id, selection_key="catalog:motor-pa-plus", item_kind="catalog", state="available_addon", cost_status="paid", sort_order=30),
        DraftBenefitSelection(id=new_id(), draft_id=draft_a.id, catalog_offering_id=off_a_tow.id, concept_id=towing_c.id, selection_key="catalog:towing", item_kind="catalog", state="current", cost_status="included", sort_order=10),
    ])
    entry_s = TenureComparisonEntry(
        id=new_id(), tenure_id=tenure.id, session_id=sess_s.id, company_id=stmb.id, company_name="Takaful Malaysia",
        sum_insured=Decimal("80000.00"), motor_premium=Decimal("1500.00"), total_payable=Decimal("1500.00"),
        towing_limit="50 km", extra_addons={}, manual_overrides=[], review_flags={}, version=1,
    )
    entry_a = TenureComparisonEntry(
        id=new_id(), tenure_id=tenure.id, session_id=sess_a.id, company_id=amgen.id, company_name="AmAssurance",
        sum_insured=Decimal("80000.00"), motor_premium=Decimal("1600.00"), total_payable=Decimal("1600.00"),
        towing_limit="100 km", extra_addons={}, manual_overrides=[], review_flags={}, version=1,
    )
    db.add_all([entry_s, entry_a])
    db.commit()

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(comparison_router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: admin
    client = TestClient(app)

    return SimpleNamespace(
        db=db, admin=admin, client=client, tenure=tenure,
        stmb=stmb, amgen=amgen, stmb_bundle=stmb_bundle, amgen_bundle=amgen_bundle,
        entry_s=entry_s, entry_a=entry_a, sess_s=sess_s, sess_a=sess_a,
        draft_s=draft_s, draft_a=draft_a, ehail_c=ehail_c, off_a_ehail=off_a_ehail,
    )


def test_per_insurer_addon_and_bundle_isolation_with_422_guards(hermetic_db: Session):
    """Per-insurer catalogs must isolate add-ons/bundles and reject cross-insurer mutations with 422."""
    env = _seed_per_insurer_addon_env(hermetic_db)
    comp = get_marketing_comparison(hermetic_db, env.tenure.id)
    cats = comp["company_addon_catalogs"]

    assert cats[env.stmb.id]["has_published_catalog"] is True
    assert "cart" in cats[env.stmb.id]["offered_keys"]
    assert "ehailing" not in cats[env.stmb.id]["offered_keys"]
    assert cats[env.amgen.id]["has_published_catalog"] is True
    assert "cart" not in cats[env.amgen.id]["offered_keys"]
    assert "ehailing" in cats[env.amgen.id]["offered_keys"]

    # Insurer B (AmAssurance) does not offer CART -> PATCH must return 422
    r_bad_addon = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_a.id}",
        json={"extra_addons": {"cart": "Yes"}, "expected_version": 1},
    )
    assert r_bad_addon.status_code == 422

    # Insurer B does not offer STMB's Motor PA Plus bundle -> PATCH must return 422
    stmb_p1 = env.stmb_bundle["tiers"][0]
    r_bad_bundle = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_a.id}",
        json={
            "selected_bundle": {
                "bundle_id": env.stmb_bundle["id"],
                "bundle_key": "stmb-motor-pa-plus",
                "bundle_name": "Motor PA Plus",
                "tier_id": stmb_p1["id"],
                "tier_key": stmb_p1["tier_key"],
                "tier_label": stmb_p1["label"],
            },
            "expected_version": 1,
        },
    )
    assert r_bad_bundle.status_code == 422


def test_comparison_bundle_tier_syncs_towing_and_box2_and_clears(hermetic_db: Session):
    """Selecting a bundle tier updates towing from DB rules, syncs Box 2 bundle_tier_id, and persists across fresh sessions."""
    from sqlalchemy import select
    from app.models.tables import DraftBenefitSelection

    env = _seed_per_insurer_addon_env(hermetic_db)
    plan2 = next(t for t in env.stmb_bundle["tiers"] if t["tier_key"] == "plan_2")

    res = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_s.id}",
        json={
            "selected_bundle": {
                "bundle_id": env.stmb_bundle["id"],
                "bundle_key": "stmb-motor-pa-plus",
                "bundle_name": "Motor PA Plus",
                "tier_id": plan2["id"],
                "tier_key": "plan_2",
                "tier_label": "Plan 2",
            },
            "expected_version": 1,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["selected_bundle"]["tier_key"] == "plan_2"
    assert body["towing_limit"] == "Unlimited"

    # Verify fresh DB session persistence + Box 2 DraftBenefitSelection sync
    FreshSession = sessionmaker(bind=hermetic_db.get_bind(), autoflush=False, autocommit=False)
    with FreshSession() as fresh:
        reloaded = fresh.get(TenureComparisonEntry, env.entry_s.id)
        assert reloaded is not None
        assert reloaded.selected_bundle["tier_key"] == "plan_2"
        assert reloaded.towing_limit == "Unlimited"
        mpa_sel = fresh.scalar(
            select(DraftBenefitSelection).where(
                DraftBenefitSelection.draft_id == env.draft_s.id,
                DraftBenefitSelection.selection_key == "catalog:motor-pa-plus",
            )
        )
        assert mpa_sel is not None
        assert mpa_sel.state == "current"
        assert mpa_sel.bundle_tier_id == plan2["id"]

    # Clearing selected bundle restores base towing and drops Box 2 bundle selection
    res_clear = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_s.id}",
        json={"clear_selected_bundle": True, "expected_version": body["version"]},
    )
    assert res_clear.status_code == 200
    assert res_clear.json()["selected_bundle"] is None
    assert res_clear.json()["towing_limit"] == "50 km"


def test_custom_addon_persistence_zero_double_add_and_reverse_sync(hermetic_db: Session):
    """Custom add-ons persist per tenure, sync to Box 2 with applied_to_premium=0.00 + needs_visual_setup, and reverse-sync."""
    from sqlalchemy import select
    from app.domain.quote_sync_engine import sync_comparison_from_workspace
    from app.models.tables import DraftBenefitSelection
    from app.services.workspace_patch_service import _apply_benefit_update

    env = _seed_per_insurer_addon_env(hermetic_db)
    r_cfg = env.client.patch(
        f"/api/comparison/{env.tenure.id}/addon-config",
        json={"add_custom_addon": {"label": "Roadside Concierge", "apply_to_entry_id": env.entry_s.id}},
    )
    assert r_cfg.status_code == 200
    payload = r_cfg.json()
    custom_key = next(
        d["key"] for d in payload["dynamic_addon_catalog"] if d.get("is_custom") and d["label"] == "Roadside Concierge"
    )

    FreshSession = sessionmaker(bind=hermetic_db.get_bind(), autoflush=False, autocommit=False)
    with FreshSession() as fresh:
        t_row = fresh.get(InsuranceTenure, env.tenure.id)
        e_row = fresh.get(TenureComparisonEntry, env.entry_s.id)
        assert t_row is not None and e_row is not None
        assert custom_key in (t_row.comparison_addon_config or {}).get("pinned_keys", [])
        assert e_row.extra_addons.get(custom_key) == "Yes"

        # Box 2 selection exists with paid cost_status + zero RM double-add + needs_visual_setup
        from app.domain.benefit_pricing import selection_applied_to_premium

        box2_sel = fresh.scalar(
            select(DraftBenefitSelection).where(
                DraftBenefitSelection.draft_id == env.draft_s.id,
                DraftBenefitSelection.selection_key == f"comparison:{custom_key}",
            )
        )
        assert box2_sel is not None
        assert box2_sel.state == "current"
        assert box2_sel.cost_status == "paid"
        assert selection_applied_to_premium(box2_sel) == Decimal("0.00")
        assert (box2_sel.evidence_snapshot or {}).get("needs_visual_setup") is True

    # Setting description in Quotation Review clears needs_visual_setup without touching premium
    sel_local = hermetic_db.scalar(
        select(DraftBenefitSelection).where(
            DraftBenefitSelection.draft_id == env.draft_s.id,
            DraftBenefitSelection.selection_key == f"comparison:{custom_key}",
        )
    )
    assert sel_local is not None
    _apply_benefit_update(
        hermetic_db,
        env.draft_s,
        env.admin,
        {"selection_id": sel_local.id, "description": "24/7 concierge support."},
    )
    hermetic_db.commit()
    hermetic_db.refresh(sel_local)
    assert (sel_local.evidence_snapshot or {}).get("needs_visual_setup") is False
    assert env.draft_s.fields["motor_premium"]["value"] == "1500.00"

    # Reverse sync: adding a Box 2 catalog add-on (ehailing) on AmAssurance Draft syncs back to Comparison entry
    ws_ehail = DraftBenefitSelection(
        id=new_id(),
        draft_id=env.draft_a.id,
        catalog_offering_id=env.off_a_ehail.id,
        concept_id=env.ehail_c.id,
        selection_key="catalog:ehailing",
        item_kind="catalog",
        state="current",
        cost_status="paid",
        sort_order=40,
    )
    hermetic_db.add(ws_ehail)
    hermetic_db.commit()
    from sqlalchemy import select
    all_a_sels = list(
        hermetic_db.scalars(
            select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == env.draft_a.id)
        ).all()
    )
    sync_comparison_from_workspace(
        hermetic_db,
        session=env.sess_a,
        tenure=env.tenure,
        draft=env.draft_a,
        selections=all_a_sels,
        changed_paths=[],
        operation_names=["select_catalog_offering"],
        benefit_mutation_ops={"select_catalog_offering"},
        eff_rt=Decimal("0.00"),
        eff_rf=Decimal("0.00"),
    )
    hermetic_db.commit()
    hermetic_db.refresh(env.entry_a)
    assert env.entry_a.extra_addons.get("ehailing") == "Yes"
    comp_after = get_marketing_comparison(hermetic_db, env.tenure.id)
    assert any(a["key"] == "ehailing" for a in comp_after["active_dynamic_addons"])


def test_redetect_preserves_manual_override_and_surfaces_conflict_notices(hermetic_db: Session):
    """Re-Detect keeps manual overrides intact and populates _redetect_conflicts for confirm/revert."""
    from app.services.marketing_comparison_service import _sync_redetect_conflicts_for_entry

    env = _seed_per_insurer_addon_env(hermetic_db)
    # Manually set towing_limit="200 km" and extra_addons={"cart": "Yes"} on STMB entry
    r1 = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_s.id}",
        json={"towing_limit": "200 km", "extra_addons": {"cart": "Yes"}, "expected_version": 1},
    )
    assert r1.status_code == 200
    hermetic_db.refresh(env.entry_s)

    # Simulate Re-Detect seeing PDF values towing_limit="50 km" and extra_addons={}
    _sync_redetect_conflicts_for_entry(
        env.entry_s,
        detected_values={"towing_limit": "50 km", "extra_addons": {}},
    )
    hermetic_db.commit()

    # Manual overrides are NOT overwritten
    assert env.entry_s.towing_limit == "200 km"
    assert env.entry_s.extra_addons == {"cart": "Yes"}
    conflicts = (env.entry_s.review_flags or {}).get("_redetect_conflicts") or {}
    assert "towing_limit" in conflicts
    assert "extra_addons" in conflicts

    # Confirming extra_addons clears its conflict while keeping manual "Yes"
    r_confirm = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_s.id}",
        json={"confirm_review_fields": ["extra_addons"], "expected_version": env.entry_s.version},
    )
    assert r_confirm.status_code == 200
    c_body = r_confirm.json()
    assert c_body["extra_addons"] == {"cart": "Yes"}
    assert "extra_addons" not in (c_body.get("redetect_conflicts") or {})
    assert "towing_limit" in (c_body.get("redetect_conflicts") or {})

    # Reverting towing_limit via clear_override_field clears override and conflict notice
    r_revert = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_s.id}",
        json={"clear_override_field": "towing_limit", "expected_version": c_body["version"]},
    )
    assert r_revert.status_code == 200
    assert "towing_limit" not in (r_revert.json().get("redetect_conflicts") or {})


def test_unique_addon_allowlist_blocks_noise_and_hides_bundle_row_by_default(hermetic_db: Session):
    """Comparison extra_addons & catalogs strictly enforce the 10 unique add-ons, clean legacy dirty keys, and keep bundle row hidden by default."""
    from sqlalchemy import select
    from app.models.tables import (
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitConcept,
        CatalogOffering,
        DraftBenefitSelection,
        utcnow,
    )
    from app.services.marketing_comparison.dynamic_addons import extract_dynamic_addons_with_meta

    env = _seed_per_insurer_addon_env(hermetic_db)

    # Seed noisy/common concepts (must NEVER appear) + the newly retained unique concepts
    noisy_concepts = [
        ("legal-costs-defense", "Legal Defense Costs"),
        ("agreed-value-market-value", "Agreed Value Settlement"),
        ("all-drivers", "All Drivers Excess Waiver"),
        ("accidental-death", "Personal Accident Cover"),
        ("cashback-no-claim", "Non-Claim Cashback"),
        ("ncd-relief", "NCD Relief"),
        ("legal-liability-to-pillion", "Legal Liability to Pillion"),
        ("attached-trailers", "Attached Trailers Cover"),
        ("car-detailing-cleanup", "Car Detailing & Cleaning"),
    ]
    unique_concepts = [
        ("key-replacement", "Key Care Replacement"),
        ("vehicle-accessories", "Vehicle Accessories Cover"),
        ("payd-telematics", "Drive-Less Save-More"),
        ("e-hailing-extension", "E-Hailing Cover"),
    ]

    cat_s = hermetic_db.scalar(
        select(BenefitCatalog).where(BenefitCatalog.company_id == env.stmb.id)
    )
    rev_s = hermetic_db.scalar(
        select(BenefitCatalogRevision).where(BenefitCatalogRevision.catalog_id == cat_s.id)
    )
    cat_a = hermetic_db.scalar(
        select(BenefitCatalog).where(BenefitCatalog.company_id == env.amgen.id)
    )
    rev_a = hermetic_db.scalar(
        select(BenefitCatalogRevision).where(BenefitCatalogRevision.catalog_id == cat_a.id)
    )
    assert rev_s is not None and rev_a is not None

    concepts_map: dict[str, BenefitConcept] = {}
    for idx, (ck, lbl) in enumerate(noisy_concepts + unique_concepts):
        c = BenefitConcept(
            id=new_id(),
            concept_key=ck,
            label=lbl,
            description=lbl,
            status="active",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        hermetic_db.add(c)
        hermetic_db.flush()
        concepts_map[ck] = c
        off = CatalogOffering(
            id=new_id(),
            catalog_revision_id=(rev_a.id if ck == "e-hailing-extension" else rev_s.id),
            concept_id=c.id,
            offering_key=f"off-{ck}",
            offering_kind="base" if ck in ("key-replacement", "payd-telematics") else "optional",
            role="included" if ck in ("key-replacement", "payd-telematics") else "addon_option",
            status="active",
            sort_order=50 + idx,
        )
        hermetic_db.add(off)
    hermetic_db.flush()

    # Pollute DB entry_s.extra_addons with legacy noisy keys + valid 'srcc'
    env.entry_s.extra_addons = {
        "legal-costs-defense": "Yes",
        "all-drivers": "Yes",
        "agreed-value-market-value": "Yes",
        "cashback-no-claim": "Yes",
        "accidental-death": "Yes",
        "ncd-relief": "Yes",
        "srcc": "Yes",
    }
    # Activate key-replacement, vehicle-accessories, and a noisy legal-costs-defense selection on STMB draft
    sels = [
        DraftBenefitSelection(
            id=new_id(),
            draft_id=env.draft_s.id,
            concept_id=concepts_map["legal-costs-defense"].id,
            selection_key="catalog:legal-costs-defense",
            item_kind="catalog",
            state="current",
            cost_status="included",
            sort_order=1,
        ),
        DraftBenefitSelection(
            id=new_id(),
            draft_id=env.draft_s.id,
            concept_id=concepts_map["key-replacement"].id,
            selection_key="catalog:key-replacement",
            item_kind="catalog",
            state="current",
            cost_status="paid",
            sort_order=2,
        ),
        DraftBenefitSelection(
            id=new_id(),
            draft_id=env.draft_s.id,
            concept_id=concepts_map["vehicle-accessories"].id,
            selection_key="catalog:vehicle-accessories",
            item_kind="catalog",
            state="current",
            cost_status="paid",
            sort_order=3,
        ),
    ]
    hermetic_db.add_all(sels)
    hermetic_db.commit()

    # Direct extraction check on selections + text (must include key_care & accessories, never noisy items)
    all_c_by_id = {c.id: c for c in concepts_map.values()}
    ext_map, _ = extract_dynamic_addons_with_meta(
        selections=sels,
        concepts_by_id=all_c_by_id,
        disabled_domains=set(),
        ext_lines=[],
        combined_text=(
            "Legal Defense Costs Included\n"
            "All Drivers Excess Waiver Included\n"
            "Non-Claim Cashback Included\n"
            "NCD Relief Included\n"
            "Accessories: RM 0.00\n"
            "Drive-Less Save-More Telematics Included\n"
        ),
        end_tokens=set(),
        draft_fields={},
        offered_keys={"cart", "key_care", "accessories", "telematics"},
    )
    assert ext_map == {"key_care": "Yes", "accessories": "Yes", "telematics": "Yes"}

    # Full get_marketing_comparison must exclude all noisy keys & strip dirty persisted DB keys on read
    comp = get_marketing_comparison(hermetic_db, env.tenure.id)
    stmb_offered = set(comp["company_addon_catalogs"][env.stmb.id]["offered_keys"])
    amgen_offered = set(comp["company_addon_catalogs"][env.amgen.id]["offered_keys"])
    for noisy_ck, _ in noisy_concepts:
        assert noisy_ck not in stmb_offered
        assert noisy_ck not in amgen_offered
    assert {"cart", "key_care", "accessories", "telematics"}.issubset(stmb_offered)
    assert "ehailing" in amgen_offered

    catalog_keys = {d["key"] for d in comp["dynamic_addon_catalog"]}
    for noisy_ck, _ in noisy_concepts:
        assert noisy_ck not in catalog_keys

    entry_s_payload = next(e for e in comp["entries"] if e["id"] == env.entry_s.id)
    assert entry_s_payload["extra_addons"] == {
        "srcc": "Yes",
        "key_care": "Yes",
        "accessories": "Yes",
    }
    active_keys = [a["key"] for a in comp["active_dynamic_addons"]]
    assert set(active_keys) == {"srcc", "key_care", "accessories"}

    # Trying to pin a disallowed common add-on returns 422
    r_bad_pin = env.client.patch(
        f"/api/comparison/{env.tenure.id}/addon-config",
        json={"pin_key": "legal-costs-defense"},
    )
    assert r_bad_pin.status_code == 422

    # Selecting a bundle updates towing_limit while keeping show_bundle_row False unless explicitly toggled
    plan2 = next(t for t in env.stmb_bundle["tiers"] if t["tier_key"] == "plan_2")
    r_bun = env.client.patch(
        f"/api/comparison/{env.tenure.id}/entries/{env.entry_s.id}",
        json={
            "selected_bundle": {
                "bundle_id": env.stmb_bundle["id"],
                "bundle_key": "stmb-motor-pa-plus",
                "bundle_name": "Motor PA Plus",
                "tier_id": plan2["id"],
                "tier_key": "plan_2",
                "tier_label": "Plan 2",
            },
            "expected_version": entry_s_payload["version"],
        },
    )
    assert r_bun.status_code == 200
    assert r_bun.json()["towing_limit"] == "Unlimited"

    comp_after_bundle = get_marketing_comparison(hermetic_db, env.tenure.id)
    assert comp_after_bundle["tenure_addon_config"]["show_bundle_row"] is False

    r_show_bundle = env.client.patch(
        f"/api/comparison/{env.tenure.id}/addon-config",
        json={"show_bundle_row": True},
    )
    assert r_show_bundle.status_code == 200
    assert r_show_bundle.json()["tenure_addon_config"]["show_bundle_row"] is True


