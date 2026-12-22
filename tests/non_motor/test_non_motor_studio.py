"""Tests for Non-Motor Studio (classes, templates, clauses, patterns, resolver, RBAC)."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.non_motor.models import NonMotorBase
from app.non_motor.studio_models import NonMotorInsuranceClass, NonMotorInsurerProfile
from app.non_motor.studio import (
    create_insurance_class,
    create_template_row,
    create_template_section,
    delete_template_row,
    ensure_studio_seeded,
    get_studio_bootstrap,
    reorder_template_rows,
    resolve_blueprint_for_classes,
    update_template_row,
)
from app.non_motor.studio.studio_patterns_service import (
    create_learned_pattern,
    update_learned_pattern_status,
    upsert_insurer_profile,
    upsert_studio_clause_rule,
)


def _make_nm_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    NonMotorBase.metadata.create_all(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


def test_studio_seeds_nine_separated_classes_without_fire_bleed() -> None:
    factory = _make_nm_db()
    with factory() as db:
        ensure_studio_seeded(db)
        ensure_studio_seeded(db)  # Idempotent second run
        boot = get_studio_bootstrap(db)

    slugs = [c["slug"] for c in boot["classes"]]
    assert set(slugs) == {
        "fire", "burglary", "car", "ear", "workmens_comp",
        "machinery_all_risks", "public_liability", "fidelity_guarantee", "plate_glass",
    }
    assert len(boot["insurer_profiles"]) >= 8
    assert len(boot["learned_patterns"]) >= 3

    for non_fire in ("burglary", "car", "ear", "workmens_comp", "machinery_all_risks", "public_liability", "fidelity_guarantee", "plate_glass"):
        cls_obj = next(c for c in boot["classes"] if c["slug"] == non_fire)
        all_keys = {r["field_key"] for s in cls_obj["sections"] for r in s["rows"]}
        assert "piam_code" not in all_keys, f"Fire-only piam_code leaked into {non_fire}"
        assert "construction_class" not in all_keys, f"Fire-only construction_class leaked into {non_fire}"


def test_studio_custom_class_section_row_crud_and_fresh_session_persistence() -> None:
    factory = _make_nm_db()
    with factory() as db:
        boot = create_insurance_class(db, name="Marine Cargo", category_group="marine", description="Transit cargo cover")
        marine = next(c for c in boot["classes"] if c["slug"] == "marine_cargo")
        boot = create_template_section(db, class_id=marine["id"], title="Voyage & Route", section_kind="scalar_fields")
        marine = next(c for c in boot["classes"] if c["slug"] == "marine_cargo")
        voyage = next(s for s in marine["sections"] if s["slug"] == "voyage_route")
        boot = create_template_row(
            db, section_id=voyage["id"], label="Port of Loading", value_type="text",
            is_must_check=True, compare_mode="exact", hide_when_empty=False,
            ai_extraction_hint="Extract departure port verbatim.",
        )
        boot = create_template_row(db, section_id=voyage["id"], label="Port of Discharge", value_type="text")
        voyage = next(s for s in next(c for c in boot["classes"] if c["slug"] == "marine_cargo")["sections"] if s["slug"] == "voyage_route")
        r1, r2 = voyage["rows"][0], voyage["rows"][1]
        assert r1["field_key"] == "port_of_loading"
        reorder_template_rows(db, voyage["id"], [r2["id"], r1["id"]])
        update_template_row(db, r1["id"], {"label": "Loading Port", "hide_when_empty": True})

    # Fresh session check
    with factory() as db2:
        boot2 = get_studio_bootstrap(db2)
        marine2 = next(c for c in boot2["classes"] if c["slug"] == "marine_cargo")
        voyage2 = next(s for s in marine2["sections"] if s["slug"] == "voyage_route")
        assert [r["field_key"] for r in voyage2["rows"]] == ["port_of_discharge", "port_of_loading"]
        assert voyage2["rows"][1]["label"] == "Loading Port"
        assert voyage2["rows"][1]["hide_when_empty"] is True
        delete_template_row(db2, voyage2["rows"][0]["id"])

    with factory() as db3:
        boot3 = get_studio_bootstrap(db3)
        marine3 = next(c for c in boot3["classes"] if c["slug"] == "marine_cargo")
        voyage3 = next(s for s in marine3["sections"] if s["slug"] == "voyage_route")
        assert len(voyage3["rows"]) == 1


def test_studio_clause_profile_pattern_and_multi_class_resolver() -> None:
    factory = _make_nm_db()
    with factory() as db:
        ensure_studio_seeded(db)
        boot = get_studio_bootstrap(db)
        burglary = next(c for c in boot["classes"] if c["slug"] == "burglary")

        upsert_studio_clause_rule(
            db, class_id=burglary["id"], insurer_slug="liberty", code="BG099",
            aliases=["BG-099"], title="Custom Burglary Extension", charge_type="chargeable",
        )
        upsert_insurer_profile(
            db, name="Allianz General", aliases=["Allianz"], producer_hints=["PDFium"],
            layout_notes="Test Allianz layout note.",
        )
        create_learned_pattern(
            db, class_id=burglary["id"], pattern_type="field_hint", title="Alarm Hint",
            instruction="Check p.2 special warranties for alarm clause.", status="pending_review",
            actor_email="staff@risklocker.test",
        )
        boot_after = get_studio_bootstrap(db)
        pending = next(p for p in boot_after["learned_patterns"] if p["title"] == "Alarm Hint")
        assert pending["status"] == "pending_review"
        update_learned_pattern_status(db, pending["id"], status="approved", actor_email="admin@risklocker.test")

        combo = resolve_blueprint_for_classes(db, ["car", "workmens_comp"])
        assert [c["slug"] for c in combo["classes"]] == ["car", "workmens_comp"]
        sec_slugs = [s["slug"] for s in combo["sections"]]
        assert sec_slugs.count("identity") == 1
        assert sec_slugs.count("financials") == 1
        assert any(s.startswith("car:") for s in sec_slugs)
        assert any(s.startswith("workmens_comp:") for s in sec_slugs)
        assert "contract_title" in combo["must_check_keys"]
        assert "common_law_limit" in combo["must_check_keys"]
        assert "piam_code" not in combo["must_check_keys"]

    with factory() as db2:
        final_boot = get_studio_bootstrap(db2)
        approved = next(p for p in final_boot["learned_patterns"] if p["title"] == "Alarm Hint")
        assert approved["status"] == "approved"
        assert approved["approved_by_email"] == "admin@risklocker.test"
        assert any(r["code"] == "BG099" and r["class_slug"] == "burglary" for r in final_boot["clause_rules"])


def test_studio_seed_backfills_sections_when_migration_007_preinserted_classes() -> None:
    factory = _make_nm_db()
    with factory() as db:
        # Simulate SQL migration 007 pre-inserting bare class & profile rows with 0 sections/rows/patterns
        db.add(NonMotorInsuranceClass(slug="fire", name="Fire / Property", category_group="property", display_order=10, is_active=True))
        db.add(NonMotorInsurerProfile(slug="liberty", name="Liberty General Insurance", is_active=True))
        db.commit()

        ensure_studio_seeded(db)
        ensure_studio_seeded(db)  # Idempotent second run must not duplicate rows or patterns
        boot = get_studio_bootstrap(db)

    assert len(boot["classes"]) == 9
    assert len(boot["insurer_profiles"]) == 8
    fire_cls = next(c for c in boot["classes"] if c["slug"] == "fire")
    assert len(fire_cls["sections"]) >= 4
    assert sum(len(s["rows"]) for s in fire_cls["sections"]) >= 10
    pattern_titles = [p["title"] for p in boot["learned_patterns"]]
    assert len(pattern_titles) == 3
    assert len(set(pattern_titles)) == 3


def test_studio_api_rbac_enforces_portal_and_admin_boundaries() -> None:
    from dataclasses import replace
    from fastapi.testclient import TestClient

    from app.api.deps import AuthContext, current_auth, current_user, settings_dep
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import app
    from app.models.tables import AuthSession, Base, User
    from app.non_motor.db import get_nonmotor_db
    from app.services.auth_service import create_user

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_factory = sessionmaker(bind=primary_engine, expire_on_commit=False)
    primary_db = primary_factory()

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

    nm_admin = create_user(
        primary_db, dev_actor, "nm.admin@risklocker.test", "staff", name="NM Admin",
        portal_roles={"motor": "none", "non_motor": "admin"},
    )
    nm_staff = create_user(
        primary_db, dev_actor, "nm.staff@risklocker.test", "staff", name="NM Staff",
        portal_roles={"motor": "none", "non_motor": "staff"},
    )
    motor_only = create_user(
        primary_db, dev_actor, "motor.staff@risklocker.test", "staff", name="Motor Staff",
        portal_roles={"motor": "staff", "non_motor": "none"},
    )

    active_user_box = {"user": motor_only}

    def _override_nm_db():
        s = nm_factory()
        try:
            yield s
        finally:
            s.close()

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[current_user] = lambda: active_user_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(
        user=active_user_box["user"],
        session=AuthSession(id="sess-studio", user_id=active_user_box["user"].id, token_hash="h"),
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

        # Motor-only user cannot access Studio read, seed, or write endpoints
        assert client.get("/api/non-motor/studio/bootstrap").status_code == 403
        assert client.post("/api/non-motor/studio/seed").status_code == 403
        assert client.post("/api/non-motor/studio/classes", json={"name": "Cyber"}).status_code == 403

        # Non-Motor staff can read Studio bootstrap (read-only, 0 auto-seeding), cannot seed or mutate
        active_user_box["user"] = nm_staff
        r_empty = client.get("/api/non-motor/studio/bootstrap")
        assert r_empty.status_code == 200
        assert r_empty.json()["classes"] == []
        assert client.post("/api/non-motor/studio/seed").status_code == 403
        assert client.post("/api/non-motor/studio/classes", json={"name": "Cyber"}).status_code == 403

        # Non-Motor admin can explicitly seed defaults
        active_user_box["user"] = nm_admin
        r_seed = client.post("/api/non-motor/studio/seed")
        assert r_seed.status_code == 200
        assert len(r_seed.json()["classes"]) == 9

        # Non-Motor staff can now read all 9 seeded classes (still cannot mutate)
        active_user_box["user"] = nm_staff
        r_read = client.get("/api/non-motor/studio/bootstrap")
        assert r_read.status_code == 200
        assert len(r_read.json()["classes"]) == 9
        assert client.post("/api/non-motor/studio/classes", json={"name": "Cyber"}).status_code == 403

        # Non-Motor admin can create class and read it back
        active_user_box["user"] = nm_admin
        r_create = client.post(
            "/api/non-motor/studio/classes",
            json={"name": "Cyber Liability", "category_group": "liability"},
        )
        assert r_create.status_code == 200
        assert any(c["slug"] == "cyber_liability" for c in r_create.json()["classes"])
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        primary_db.close()


def _make_pdf_with_pages(pages: list[str]) -> bytes:
    import fitz

    doc = fitz.open()
    for text in pages:
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((50, 72), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_phase3_universal_geometry_zero_hardcoding_and_classifier() -> None:
    import ast
    import threading
    from pathlib import Path
    from app.non_motor.extraction.document_classifier import classify_non_motor_document
    from app.non_motor.extraction.document_fingerprinter import fingerprint_non_motor_pdf
    from app.non_motor.extraction.page_triage import _partition_triaged_pages

    # AST proof: ZERO hardcoded insurer/class keyword tables remain in document_fingerprinter.py
    fp_path = Path(__file__).resolve().parents[2] / "backend" / "app" / "non_motor" / "extraction" / "document_fingerprinter.py"
    fp_src = fp_path.read_text(encoding="utf-8")
    tree = ast.parse(fp_src)
    assigned = {t.id for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign)) for t in ([node.target] if isinstance(node, ast.AnnAssign) else node.targets) if isinstance(t, ast.Name)}
    for forbidden in ("_MOTOR_SIGNALS", "_NONMOTOR_SIGNALS", "_RECEIPT_SIGNALS", "_SCHEDULE_SIGNALS", "_QBE_SECTION_MAP", "_DEFAULT_CLASS_HINTS"):
        assert forbidden not in assigned, f"Hardcoded list {forbidden} must not exist in document_fingerprinter.py"

    factory = _make_nm_db()
    with factory() as db:
        ensure_studio_seeded(db)
        boot = get_studio_bootstrap(db)
    classes, profiles = boot["classes"], boot["insurer_profiles"]

    # 1. Pure universal geometry pins page 1, high-density middle page, and tail pages on an unseen insurer PDF
    pages_15 = [
        "PORTAL X INSURANCE BHD\nCommercial Schedule",
        "Continuation overview page 2",
        *[f"Standard policy jacket wording line {i}" for i in range(3, 14)],
        "Continuation page 14",
        "FINAL TOTALS\n8000.00  800.00  10.00\n8810.00",
    ]
    pages_15[6] = "ITEM TABLE\n101  100000.00  0.05  50.00\n102  200000.00  0.05  100.00\n103  300000.00  0.05  150.00\n104  400000.00  0.05  200.00\n105  500000.00  0.05  250.00"
    combo_pdf = _make_pdf_with_pages(pages_15)
    fp = fingerprint_non_motor_pdf(combo_pdf, filename="unknown_portal.pdf", studio_classes=classes, insurer_profiles=profiles)
    assert fp["layout_signature"]
    assert 7 in fp["high_density_pages"]
    assert 1 in fp["pinned_pages"] and 7 in fp["pinned_pages"] and 14 in fp["pinned_pages"] and 15 in fp["pinned_pages"]
    assert fp["gatekeeper_flag"] == "ok"

    # Triage partition must NEVER drop geometry-pinned high-density/tail pages even if classified boilerplate
    classified = {p: {"page_type": "boilerplate_wording", "has_deal_specific_data": False} for p in range(1, 16)}
    op, _sk = _partition_triaged_pages(15, 15, classified, pinned_pages=set(fp["pinned_pages"]))
    assert 1 in op and 7 in op and 14 in op and 15 in op

    # 2. Zero-shot Vision classifier catches misfiled Motor PDF in any language
    def _mock_motor(*_a, **_kw):
        return {"document_category": "misfiled_motor", "category_reason": "Bahasa Malaysia Private Car schedule", "detected_insurer_name": "Etiqa", "insurer_slug": "etiqa", "selected_class_slugs": [], "excluded_class_slugs": [], "unregistered_class_name": None}

    fp_m = classify_non_motor_document(combo_pdf, fingerprint=fp, studio_classes=classes, insurer_profiles=profiles, filename="kereta.pdf", slot="existing_policy", actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(), call_gemini_fn=_mock_motor)
    assert fp_m["gatekeeper_flag"] == "misfiled_motor"
    assert fp_m["detected_class_slugs"] == []

    # 3. Zero-shot Vision classifier filters multi-section Yes/No grid on a BRAND-NEW unknown insurer
    def _mock_grid(*_a, **_kw):
        return {"document_category": "non_motor_schedule", "category_reason": None, "detected_insurer_name": "BrandNew Takaful Sdn Bhd", "insurer_slug": None, "selected_class_slugs": ["fire", "public_liability"], "excluded_class_slugs": ["burglary"], "unregistered_class_name": None}

    fp_g = classify_non_motor_document(combo_pdf, fingerprint=fp, studio_classes=classes, insurer_profiles=profiles, filename="sme.pdf", slot="existing_policy", actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(), call_gemini_fn=_mock_grid)
    assert fp_g["detected_insurer_name"] == "BrandNew Takaful Sdn Bhd"
    assert fp_g["detected_class_slugs"] == ["fire", "public_liability"]
    assert fp_g["excluded_sections"] == ["burglary"]
    assert fp_g["archetype"] == "multi_class_combo"

    # 4. Zero-shot Vision classifier flags unregistered brand-new class (e.g. Cyber Liability)
    def _mock_unreg(*_a, **_kw):
        return {"document_category": "non_motor_schedule", "category_reason": None, "detected_insurer_name": "NewCo", "insurer_slug": None, "selected_class_slugs": [], "excluded_class_slugs": [], "unregistered_class_name": "Cyber Liability"}

    fp_u = classify_non_motor_document(combo_pdf, fingerprint=fp, studio_classes=classes, insurer_profiles=profiles, filename="cyber.pdf", slot="existing_policy", actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(), call_gemini_fn=_mock_unreg)
    assert fp_u["unregistered_class_name"] == "Cyber Liability"


def test_phase3_custom_fields_merge_grounding_and_reviewer() -> None:
    import threading
    from app.non_motor.extraction.batch_merger import merge_extraction_batches
    from app.non_motor.extraction.page_grounder import ground_extracted_payload
    from app.non_motor.extraction.reviewer_pass import maybe_run_reviewer_pass

    pdf_bytes = _make_pdf_with_pages([
        "Burglary Policy Schedule\nPremises Security: CCTV and Central Monitoring Alarm\nFirst Loss Limit: RM 250,000\nGross Premium: RM 1,000.00\nTotal Payable: RM 1,090.00",
    ])
    merged, _ = merge_extraction_batches(
        [{
            "policy_summary": {"policy_or_quote_no": "BG-100", "total_payable": "1090.00"},
            "premium_breakdown": {"gross_premium": "1000.00", "total_payable": "1090.00"},
            "custom_fields": {"premises_security": "CCTV and Central Monitoring Alarm"},
            "field_evidence": {
                "premises_security": {"page_number": 1, "evidence_quote": "CCTV and Central Monitoring Alarm"},
                "gross_premium": {"page_number": 1, "evidence_quote": "Gross Premium: RM 1,000.00"},
            },
        }],
        page_count=1,
        preserve_evidence=True,
    )
    page_texts = {1: {"text": "Burglary Policy Schedule\nPremises Security: CCTV and Central Monitoring Alarm\nFirst Loss Limit: RM 250,000\nGross Premium: RM 1,000.00\nTotal Payable: RM 1,090.00", "table_markdown": "", "is_scanned": False}}
    ground_extracted_payload(merged, page_texts=page_texts, operative_pages=[1], total_pages=1, pdf_bytes=pdf_bytes)
    assert merged["custom_fields_provenance"]["premises_security"]["verification"] == "text_verified"
    assert merged["custom_fields_provenance"]["premises_security"].get("boxes")

    # Reviewer preserves custom_fields evidence & patches missing blueprint must-check key
    def _fake_rev(*_a, **_kw):
        return {
            "policy_summary_patch": {},
            "premium_breakdown_patch": {},
            "custom_fields_patch": {"first_loss_limit": "RM 250,000"},
            "field_evidence_patch": {"first_loss_limit": {"page_number": 1, "evidence_quote": "First Loss Limit: RM 250,000"}},
        }

    out, ran = maybe_run_reviewer_pass(
        merged, slot="existing_policy", filename="bg.pdf", operative_pages=[1], total_pages=1,
        page_texts=page_texts, page_images={}, actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(),
        call_gemini_fn=_fake_rev, build_media_fn=lambda *_a, **_kw: [], pdf_bytes=pdf_bytes,
        blueprint={"must_check_keys": ["premises_security", "first_loss_limit"]},
    )
    assert ran is True
    assert out["custom_fields"]["first_loss_limit"] == "RM 250,000"
    assert out["custom_fields_provenance"]["premises_security"]["evidence_quote"] == "CCTV and Central Monitoring Alarm"
    assert out["custom_fields_provenance"]["premises_security"].get("boxes")


def test_phase4_six_state_markers_zero_prose_inflation_and_workspace_lock_api() -> None:
    from dataclasses import replace
    from fastapi.testclient import TestClient

    from app.api.deps import AuthContext, current_auth, current_user, settings_dep
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import app
    from app.models.tables import AuthSession, Base, User
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.db import get_nonmotor_db
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument
    from app.non_motor.studio.template_resolver import resolve_blueprint_for_classes
    from app.services.auth_service import create_user

    # 1. Pure comparison bundle checks: 6-state markers, both_empty auto-hide, unverified->review, 0 prose inflation
    nm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, autocommit=False, autoflush=False)
    with nm_factory() as db:
        ensure_studio_seeded(db)
        burglary_bp = resolve_blueprint_for_classes(db, ["burglary"])

    ex_doc = {
        "policy_summary": {"policy_or_quote_no": "BG-OLD-1", "insured_name": "ACME SDN BHD", "risk_location": "Lot 1, JB", "total_sum_insured": "RM 100,000.00"},
        "premium_breakdown": {"gross_premium": "RM 500.00", "total_payable": "RM 550.00"},
        "custom_fields": {"security_warranty": "Alarm System A"},
        "policy_summary_provenance": {"insured_name": {"page_number": 1, "verification": "text_verified"}},
        "dynamic_sections": [{"section_title": "Extra", "rows": [{"label": "Safe Model", "value": "Chubb X10"}]}],
    }
    qt_doc = {
        "policy_summary": {"policy_or_quote_no": "Q-NEW-9", "insured_name": "ACME SDN BHD", "risk_location": None, "total_sum_insured": "RM 120,000.00"},
        "premium_breakdown": {"gross_premium": "RM 500.00", "total_payable": "RM 550.00"},
        "custom_fields": {"security_warranty": "Alarm System A", "sub_limit_attractive": "RM 50,000.00"},
        "custom_fields_provenance": {"security_warranty": {"page_number": 1, "verification": "unverified"}},
    }
    ai_noisy = {"crucial_findings": [{"id": f"f{i}", "severity": "warning", "title": f"Prose note {i}"} for i in range(8)]}
    bundle = build_baseline_comparison_bundle(
        {"existing_policy": ex_doc, "renewal_quotation": qt_doc},
        saved_ai_comparison=ai_noisy,
        blueprint=burglary_bp,
    )
    summary = bundle["comparison_summary"]
    rows_by_key = {r["field_key"]: r for s in summary["blueprint_sections"] for r in s["rows"]}
    assert rows_by_key["policy_or_quote_no"]["cell_statuses"]["renewal_quotation"] == "expected_diff"
    assert rows_by_key["insured_name"]["cell_statuses"]["renewal_quotation"] == "match"
    assert rows_by_key["risk_location"]["cell_statuses"]["renewal_quotation"] == "missing"
    assert rows_by_key["total_sum_insured"]["cell_statuses"]["renewal_quotation"] == "mismatch"
    assert rows_by_key["security_warranty"]["cell_statuses"]["renewal_quotation"] == "review"
    assert rows_by_key["sub_limit_attractive"]["cell_statuses"]["renewal_quotation"] == "added"
    assert rows_by_key["safe_model"]["values"]["existing_policy"] == "Chubb X10"
    assert summary["issue_counts"]["ai_findings_count"] == 8
    assert summary["material_diff_count"] == summary["issue_counts"]["structured_material_count"]
    assert summary["material_diff_count"] < 8

    # 2. FastAPI persistence & lock RBAC checks
    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()
    dev_actor = User(id="00000000-0000-0000-0000-000000000001", name="Dev", email="dev@risklocker.test", role="dev", status="active", password_hash="x")
    primary_db.add(dev_actor)
    primary_db.commit()
    nm_admin = create_user(primary_db, dev_actor, "nma@risklocker.test", "staff", name="NM Admin", portal_roles={"motor": "none", "non_motor": "admin"})
    nm_staff = create_user(primary_db, dev_actor, "nms@risklocker.test", "staff", name="NM Staff", portal_roles={"motor": "none", "non_motor": "staff"})

    with nm_factory() as db:
        sess = NonMotorSession(title="Burglary Renewal", status="in_progress", class_ids=["burglary"])
        db.add(sess)
        db.flush()
        db.add(NonMotorSessionDocument(
            session_id=sess.id, slot="existing_policy", original_filename="ex.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="ex.pdf", sha256="1" * 64,
            extraction_status="ready", extracted_payload=ex_doc,
        ))
        db.add(NonMotorSessionDocument(
            session_id=sess.id, slot="renewal_quotation", original_filename="qt.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="qt.pdf", sha256="2" * 64,
            extraction_status="ready", extracted_payload=qt_doc,
        ))
        db.commit()
        sid = str(sess.id)

    active_box = {"user": nm_staff}
    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[current_user] = lambda: active_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(user=active_box["user"], session=AuthSession(id="s-lock", user_id=active_box["user"].id, token_hash="h"), raw_token="tok")
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = lambda: (yield from _yield_session(nm_factory))
    app.dependency_overrides[settings_dep] = lambda: replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs", require_malware_scanner=False)

    try:
        client = TestClient(app)
        # Staff updates class + row override (with legacy save_as_studio_hint, auto_learn=False)
        r_ov = client.patch(
            f"/api/non-motor/sessions/{sid}/row-overrides",
            json={"row_key": "risk_location", "fixed_values": {"renewal_quotation": "Lot 1, JB"}, "note": "Check p.2 address", "save_as_studio_hint": True, "auto_learn": False},
        )
        assert r_ov.status_code == 200
        assert r_ov.json()["row_overrides"]["risk_location"]["fixed_values"]["renewal_quotation"] == "Lot 1, JB"

        # Verify hint queued as pending_review
        boot = client.get("/api/non-motor/studio/bootstrap").json()
        assert any(p["field_key"] == "risk_location" and p["status"] == "pending_review" for p in boot["learned_patterns"])

        # Staff locks final version -> edits now blocked with 409; staff cannot unlock (403)
        assert client.post(f"/api/non-motor/sessions/{sid}/lock", json={"locked": True}).status_code == 200
        assert client.patch(f"/api/non-motor/sessions/{sid}/classes", json={"class_ids": ["fire"]}).status_code == 409
        assert client.patch(f"/api/non-motor/sessions/{sid}/row-overrides", json={"row_key": "risk_location", "hidden": True}).status_code == 409
        assert client.post(f"/api/non-motor/sessions/{sid}/lock", json={"locked": False}).status_code == 403

        # Admin unlocks -> class change succeeds
        active_box["user"] = nm_admin
        assert client.post(f"/api/non-motor/sessions/{sid}/lock", json={"locked": False}).status_code == 200
        r_cls = client.patch(f"/api/non-motor/sessions/{sid}/classes", json={"class_ids": ["burglary", "public_liability"]})
        assert r_cls.status_code == 200
        assert r_cls.json()["class_ids"] == ["burglary", "public_liability"]
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        primary_db.close()


def _yield_session(factory):
    s = factory()
    try:
        yield s
    finally:
        s.close()


def test_upgrades_2_3_self_correction_consensus_tiebreak_and_abstention() -> None:
    import threading
    from app.non_motor.comparison.blueprint_diff_engine import build_blueprint_comparison_sections
    from app.non_motor.extraction.consensus_verifier import run_blind_consensus_verification
    from app.non_motor.extraction.math_auditor import run_decimal_math_audit
    from app.non_motor.extraction.page_grounder import ground_extracted_payload
    from app.non_motor.extraction.self_corrector import run_self_correction_loop

    pdf_text = (
        "ACME SDN BHD\nPeriod: 01/01/2026 to 31/12/2026\n"
        "Gross Premium: RM 1,000.00\nService Tax 8%: RM 80.00\n"
        "Stamp Duty: RM 10.00\nTotal Payable: RM 1,090.00\nSum Insured: RM 500,000.00"
    )
    pdf_bytes = _make_pdf_with_pages([pdf_text])
    page_texts = {1: {"text": pdf_text, "table_markdown": "", "is_scanned": False}}

    # Upgrade 2: Broken math + unverified hallucination self-heals on cropped retry
    merged = {
        "policy_summary": {"insured_name": "ACME SDN BHD", "period_from": "01/01/2026", "period_to": "31/12/2026", "total_sum_insured": "RM 500,000.00", "total_payable": "RM 9,999.00", "occupied_as": "PHANTOM HALLUCINATION"},
        "premium_breakdown": {"gross_premium": "RM 1,000.00", "service_tax_amount": "RM 80.00", "stamp_duty": "RM 10.00", "total_payable": "RM 9,999.00", "page_number": 1},
        "custom_fields": {},
        "_summary_field_evidence": {"insured_name": {"page_number": 1, "evidence_quote": "ACME SDN BHD"}, "total_sum_insured": {"page_number": 1, "evidence_quote": "Sum Insured: RM 500,000.00"}},
        "_premium_field_evidence": {"gross_premium": {"page_number": 1, "evidence_quote": "Gross Premium: RM 1,000.00"}, "service_tax_amount": {"page_number": 1, "evidence_quote": "Service Tax 8%: RM 80.00"}, "stamp_duty": {"page_number": 1, "evidence_quote": "Stamp Duty: RM 10.00"}},
    }
    ground_extracted_payload(merged, page_texts=page_texts, operative_pages=[1], total_pages=1, pdf_bytes=pdf_bytes)
    merged["math_audit"] = run_decimal_math_audit(merged)
    assert merged["math_audit"]["verified"] is False

    def _fake_heal(media_parts, _prompt, **kwargs):
        assert any(isinstance(p, dict) and p.get("inlineData") for p in media_parts)
        return {
            "policy_summary_patch": {"total_payable": "RM 1,090.00", "occupied_as": "__NULL__"},
            "premium_breakdown_patch": {"total_payable": "RM 1,090.00"},
            "field_evidence_patch": {"total_payable": {"page_number": 1, "evidence_quote": "Total Payable: RM 1,090.00"}},
            "correction_notes": ["Fixed Total Payable from bottom invoice crop and removed hallucination."],
        }

    healed, sc_meta = run_self_correction_loop(
        merged, pdf_bytes=pdf_bytes, slot="existing_policy", filename="t.pdf",
        operative_pages=[1], total_pages=1, page_texts=page_texts, page_images={},
        actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(),
        call_gemini_fn=_fake_heal, build_media_fn=lambda *_a, **_kw: [],
    )
    assert sc_meta["cycles_run"] >= 1
    assert healed["math_audit"]["verified"] is True
    assert healed["premium_breakdown"]["total_payable"] == "RM 1,090.00"
    assert healed["policy_summary"]["occupied_as"] is None

    # Upgrade 3: Blind consensus agrees on Gross Premium, tie-breaks Stamp Duty, abstains on Sum Insured
    def _fake_consensus(_media, prompt, **_kw):
        if "BLIND INDEPENDENT CONSENSUS READ" in prompt:
            return {
                "values": {
                    "insured_name": "ACME SDN BHD",
                    "gross_premium": "1000.00",
                    "stamp_duty": "RM 20.00",
                    "total_sum_insured": "RM 550,000.00",
                    "total_payable": "RM 1,090.00",
                },
                "field_evidence": {},
            }
        # High-DPI crop tie-breaker: resolves stamp_duty, abstains on total_sum_insured
        return {
            "resolutions": [
                {"field_key": "stamp_duty", "resolution": "resolved", "chosen_value": "RM 10.00", "page_number": 1, "evidence_quote": "Stamp Duty: RM 10.00"},
                {"field_key": "total_sum_insured", "resolution": "abstain", "chosen_value": None, "page_number": 1, "evidence_quote": None},
            ]
        }

    verified, cons_meta = run_blind_consensus_verification(
        healed, pdf_bytes=pdf_bytes, slot="existing_policy", filename="t.pdf",
        operative_pages=[1], total_pages=1, page_texts=page_texts, page_images={},
        actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(),
        call_gemini_fn=_fake_consensus, build_media_fn=lambda *_a, **_kw: [],
    )
    assert cons_meta["ran"] is True
    assert cons_meta["agreed_count"] >= 3
    assert cons_meta["tie_broken_count"] == 1
    assert cons_meta["abstained_fields"] == ["total_sum_insured"]
    assert verified["premium_breakdown_provenance"]["gross_premium"]["verification"] == "consensus_verified"
    assert verified["policy_summary_provenance"]["total_sum_insured"]["verification"] == "disputed_abstain"

    # Strict Hospital Abstention Gate: disputed_abstain MUST render Amber review, NEVER Green match!
    bp = {"sections": [{"slug": "s", "title": "Core", "section_kind": "scalar_fields", "rows": [{"field_key": "total_sum_insured", "label": "Total Sum Insured", "value_type": "money", "compare_mode": "money_delta", "hide_when_empty": True}]}]}
    secs = build_blueprint_comparison_sections({"existing_policy": verified, "renewal_quotation": verified}, bp)
    assert secs[0]["rows"][0]["cell_statuses"]["renewal_quotation"] == "review"


def test_upgrade_4_auto_learning_option_a_and_option_b_coach_api(monkeypatch) -> None:
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.api.deps import AuthContext, current_auth, current_user, settings_dep
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import app
    from app.models.tables import AuthSession, Base, User
    from app.non_motor.db import get_nonmotor_db
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument, NonMotorVerificationWarning
    from app.services.auth_service import create_user

    monkeypatch.setattr("app.non_motor.studio.auto_learning_service._call_coach_llm", lambda *_a, **_kw: None)

    nm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NonMotorBase.metadata.create_all(nm_engine)
    nm_factory = sessionmaker(bind=nm_engine, autocommit=False, autoflush=False)
    with nm_factory() as db:
        ensure_studio_seeded(db)
        sess = NonMotorSession(title="Cyber Deal", status="in_progress", class_ids=[])
        db.add(sess)
        db.flush()
        ex_payload = {
            "policy_summary": {"insured_name": "ACME", "risk_location": "Klang Valley Premises"},
            "policy_summary_provenance": {"risk_location": {"page_number": 1, "evidence_quote": "Klang Valley Premises", "verification": "text_verified"}},
            "dynamic_sections": [{"section_title": "Cyber Limits", "rows": [{"label": "Ransomware Sub-limit", "value": "RM 1,000,000"}]}],
        }
        qt_payload = {
            "policy_summary": {"insured_name": "ACME", "risk_location": "Selangor & KL Premises"},
            "policy_summary_provenance": {"risk_location": {"page_number": 1, "evidence_quote": "Selangor & KL Premises", "verification": "text_verified"}},
        }
        doc_ex = NonMotorSessionDocument(
            session_id=sess.id, slot="existing_policy", original_filename="ex.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="ex.pdf", sha256="a" * 64,
            extraction_status="ready", extracted_payload=ex_payload,
            extraction_meta={"structural_fingerprint": {"layout_signature": "pdfium|arial|tiny_1_2p", "insurer_slug": "liberty", "unregistered_class_name": "Cyber Shield"}},
        )
        doc_qt = NonMotorSessionDocument(
            session_id=sess.id, slot="renewal_quotation", original_filename="qt.pdf",
            storage_bucket="risklocker-nonmotor-pdfs", object_key="qt.pdf", sha256="b" * 64,
            extraction_status="ready", extracted_payload=qt_payload,
            extraction_meta={"structural_fingerprint": {"layout_signature": "pdfium|arial|tiny_1_2p", "insurer_slug": "liberty"}},
        )
        db.add_all([doc_ex, doc_qt])
        db.flush()
        db.add(NonMotorVerificationWarning(
            session_id=sess.id, document_id=doc_ex.id, warning_type="unregistered_insurance_class",
            severity="warning", title="New Insurance Class Discovered: Cyber Shield",
            payload={"unregistered_class_name": "Cyber Shield"}, status="open",
        ))
        db.commit()
        sid = str(sess.id)

    primary_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(primary_engine)
    primary_db = sessionmaker(bind=primary_engine, expire_on_commit=False)()
    dev_actor = User(id="00000000-0000-0000-0000-000000000001", name="Dev", email="dev@risklocker.test", role="dev", status="active", password_hash="x")
    primary_db.add(dev_actor)
    primary_db.commit()
    nm_admin = create_user(primary_db, dev_actor, "nma2@risklocker.test", "staff", name="NM Admin", portal_roles={"motor": "none", "non_motor": "admin"})
    nm_staff = create_user(primary_db, dev_actor, "nms2@risklocker.test", "staff", name="NM Staff", portal_roles={"motor": "none", "non_motor": "staff"})

    active_box = {"user": nm_staff}
    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[current_user] = lambda: active_box["user"]
    app.dependency_overrides[current_auth] = lambda: AuthContext(user=active_box["user"], session=AuthSession(id="s-auto", user_id=active_box["user"].id, token_hash="h"), raw_token="tok")
    app.dependency_overrides[get_db] = lambda: primary_db
    app.dependency_overrides[get_nonmotor_db] = lambda: (yield from _yield_session(nm_factory))
    app.dependency_overrides[settings_dep] = lambda: replace(get_settings(), non_motor_storage_bucket="risklocker-nonmotor-pdfs", require_malware_scanner=False)

    try:
        client = TestClient(app)
        # Staff CANNOT invoke admin-only Studio coach or class-from-session
        assert client.post("/api/non-motor/studio/learned-patterns/coach-new", json={"feedback": "Always check p.2"}).status_code == 403
        assert client.post(f"/api/non-motor/studio/classes/from-session/{sid}", json={"class_name": "Cyber Shield"}).status_code == 403

        # Admin 1-click onboard discovered Cyber Shield class from session -> closes warning!
        active_box["user"] = nm_admin
        r_cls = client.post(f"/api/non-motor/studio/classes/from-session/{sid}", json={"class_name": "Cyber Shield"})
        assert r_cls.status_code == 200
        assert r_cls.json()["created_class"]["slug"] == "cyber_shield"
        assert all(w["warning_type"] != "unregistered_insurance_class" for w in r_cls.json()["session"]["open_warnings"])

        # Option A: Staff Fix auto-learns an immediately active correction_example scoped to layout_signature
        active_box["user"] = nm_staff
        r_fix = client.patch(
            f"/api/non-motor/sessions/{sid}/row-overrides",
            json={"row_key": "insured_name", "fixed_values": {"renewal_quotation": "ACME BERHAD"}, "auto_learn": True},
        )
        assert r_fix.status_code == 200
        boot = client.get("/api/non-motor/studio/bootstrap").json()
        fix_pat = next(p for p in boot["learned_patterns"] if p["field_key"] == "insured_name" and p["pattern_type"] == "correction_example")
        assert fix_pat["status"] == "approved"
        assert fix_pat["producer_signature"] == "pdfium|arial|tiny_1_2p"
        assert fix_pat["sample_evidence"]["auto_learned"] is True

        # Option A: Staff Keep auto-learns equivalence pair -> future un-overridden diff sees MATCH!
        r_keep = client.patch(
            f"/api/non-motor/sessions/{sid}/row-overrides",
            json={"row_key": "risk_location", "kept": True, "auto_learn": True},
        )
        assert r_keep.status_code == 200
        # Reset local row override on risk_location; learned equivalence must still keep it MATCH!
        r_clr = client.patch(f"/api/non-motor/sessions/{sid}/row-overrides", json={"row_key": "risk_location", "clear": True})
        assert r_clr.status_code == 200
        rows_map = {r["field_key"]: r for s in r_clr.json()["comparison_summary"]["blueprint_sections"] for r in s["rows"]}
        assert rows_map["risk_location"]["cell_statuses"]["renewal_quotation"] == "match"
        assert "equivalence" in (rows_map["risk_location"]["cell_reasons"]["renewal_quotation"] or "").lower()

        # Option B: Admin explains in plain English to update, disable (trim), and teach a brand-new rule
        active_box["user"] = nm_admin
        r_upd = client.post(
            f"/api/non-motor/studio/learned-patterns/{fix_pat['id']}/coach",
            json={"feedback": "Only apply this fix when page 1 says Renewal Proposal."},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["action"] == "update"
        updated_pat = next(p for p in r_upd.json()["studio"]["learned_patterns"] if p["id"] == fix_pat["id"])
        assert updated_pat["status"] == "approved"
        assert len(updated_pat["sample_evidence"]["revision_history"]) == 1

        r_dis = client.post(
            f"/api/non-motor/studio/learned-patterns/{fix_pat['id']}/coach",
            json={"feedback": "This rule is wrong, stop using it please."},
        )
        assert r_dis.status_code == 200
        assert r_dis.json()["action"] == "disable"
        dis_pat = next(p for p in r_dis.json()["studio"]["learned_patterns"] if p["id"] == fix_pat["id"])
        assert dis_pat["status"] == "rejected"

        r_new = client.post(
            "/api/non-motor/studio/learned-patterns/coach-new",
            json={"feedback": "When reading invoices, ignore RM 0.00 cover endorsements."},
        )
        assert r_new.status_code == 200
        assert any(p["id"] == r_new.json()["pattern_id"] and p["status"] == "approved" for p in r_new.json()["studio"]["learned_patterns"])
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        primary_db.close()


def test_v36_rounding_minor_wording_insurer_match_and_green_light() -> None:
    from decimal import Decimal
    from app.non_motor.comparison.baseline_diff_engine import build_baseline_comparison_bundle
    from app.non_motor.comparison.blueprint_diff_engine import build_blueprint_comparison_sections, compute_green_light_summary
    from app.non_motor.comparison.formatters import classify_money_rounding_diff
    from app.non_motor.comparison.semantic_matcher import classify_soft_text_match

    # 1. 5-sen money rounding -> Amber Minor Review (170.68 vs 170.70); big diff -> Red mismatch
    is_rnd, diff = classify_money_rounding_diff("RM 170.68", "RM 170.70")
    assert is_rnd is True and diff == Decimal("0.02")
    is_rnd_big, diff_big = classify_money_rounding_diff("RM 170.68", "RM 175.00")
    assert is_rnd_big is False and diff_big == Decimal("4.32")

    # 2. Minor wording -> review; changed numbers or negation flip -> NOT softened
    st_minor, _ = classify_soft_text_match("ABC TRADING (M) SDN BHD", "ABC TRADING SDN BHD", field_key="insured_name", compare_mode="party")
    assert st_minor == "review"
    st_num, _ = classify_soft_text_match("Lot 12, Jalan Industri", "Lot 19, Jalan Industri", field_key="situation_of_risk", compare_mode="address")
    assert st_num is None
    st_neg, _ = classify_soft_text_match("Including flood damage", "Excluding flood damage", field_key="occupied_as", compare_mode="semantic")
    assert st_neg is None

    # 3. Insurer must match (DB alias OK, different insurer -> mismatch!)
    profiles = [
        {"slug": "liberty", "name": "Liberty General Insurance", "aliases": ["AmGeneral", "Kurnia"], "is_active": True},
        {"slug": "qbe", "name": "QBE Insurance (Malaysia)", "aliases": ["QBE"], "is_active": True},
    ]
    assert classify_soft_text_match("Liberty General Insurance Berhad", "AmGeneral Insurance", field_key="insurer", insurer_profiles=profiles)[0] == "match"
    assert classify_soft_text_match("Liberty General Insurance", "QBE Insurance (Malaysia)", field_key="insurer", insurer_profiles=profiles)[0] == "mismatch"

    # 4. Blueprint diff: rounding -> review, info_only -> info (excluded from Green Light), custom row in non-scalar section renders!
    bp = {
        "classes": [{"id": "c1", "slug": "fire", "name": "Fire / Property"}],
        "sections": [
            {
                "section_id": "s1", "slug": "identity", "title": "Policy Identity", "section_kind": "scalar_fields",
                "default_collapsed": False, "class_slug": "universal",
                "rows": [
                    {"row_id": "r1", "field_key": "insurer", "label": "Insurer", "value_type": "text", "is_must_check": True, "compare_mode": "party", "hide_when_empty": False},
                    {"row_id": "r2", "field_key": "total_due", "label": "Total Due", "value_type": "money", "is_must_check": True, "compare_mode": "money_delta", "hide_when_empty": False},
                    {"row_id": "r3", "field_key": "internal_memo", "label": "Internal Memo", "value_type": "text", "is_must_check": True, "compare_mode": "info_only", "hide_when_empty": False},
                ],
            },
            {
                "section_id": "s2", "slug": "fire:perils", "title": "Perils", "section_kind": "perils_clauses",
                "default_collapsed": False, "class_slug": "fire",
                "rows": [
                    {"row_id": "r4", "field_key": "custom_peril_note", "label": "Special Peril Note", "value_type": "text", "is_must_check": False, "compare_mode": "semantic", "hide_when_empty": False},
                    {"row_id": "r5", "field_key": "perils_covered", "label": "Perils List", "value_type": "list", "is_must_check": True, "compare_mode": "semantic", "hide_when_empty": False},
                ],
            },
        ],
    }
    payloads = {
        "existing_policy": {
            "policy_summary": {"insurer": "Liberty General Insurance", "total_payable": "170.70"},
            "premium_breakdown": {"total_payable": "170.70"},
            "custom_fields": {"internal_memo": "Ref A", "custom_peril_note": "Note 1"},
        },
        "renewal_quotation": {
            "policy_summary": {"insurer": "Liberty General Insurance", "total_payable": "170.68"},
            "premium_breakdown": {"total_payable": "170.68"},
            "custom_fields": {"internal_memo": "Ref B", "custom_peril_note": "Note 1"},
        },
    }
    secs = build_blueprint_comparison_sections(payloads, bp, insurer_profiles=profiles)
    rows_map = {r["field_key"]: r for s in secs for r in s["rows"]}
    assert rows_map["insurer"]["status"] == "match"
    assert rows_map["total_due"]["status"] == "review"
    assert rows_map["internal_memo"]["status"] == "info"
    assert "custom_peril_note" in rows_map  # custom row inside perils_clauses section now renders!

    gl = compute_green_light_summary(
        ready_slots=["existing_policy", "renewal_quotation"],
        blueprint_sections=secs,
        must_check_rows=[],
        property_item_diffs=[],
        peril_diffs=[],
    )
    assert gl["required_total"] == 2  # info_only excluded
    assert gl["required_green"] == 1
    assert gl["review_count"] == 1
    assert gl["ready_to_send"] is False

    # Accepting the rounding diff turns Green Light ON!
    secs_kept = build_blueprint_comparison_sections(payloads, bp, row_overrides={"total_due": {"kept": True}}, insurer_profiles=profiles)
    gl_ok = compute_green_light_summary(
        ready_slots=["existing_policy", "renewal_quotation"],
        blueprint_sections=secs_kept,
        must_check_rows=[],
        property_item_diffs=[],
        peril_diffs=[],
    )
    assert gl_ok["required_green"] == 2 and gl_ok["ready_to_send"] is True

    # Different insurer blocks Green Light even when price matches exactly
    diff_ins_payloads = {
        **payloads,
        "renewal_quotation": {
            "policy_summary": {"insurer": "QBE Insurance (Malaysia)", "total_payable": "170.70"},
            "premium_breakdown": {"total_payable": "170.70"},
        },
    }
    secs_qbe = build_blueprint_comparison_sections(diff_ins_payloads, bp, insurer_profiles=profiles)
    rows_qbe = {r["field_key"]: r for s in secs_qbe for r in s["rows"]}
    assert rows_qbe["insurer"]["status"] == "mismatch"
    gl_qbe = compute_green_light_summary(
        ready_slots=["existing_policy", "renewal_quotation"],
        blueprint_sections=secs_qbe,
        must_check_rows=[],
        property_item_diffs=[],
        peril_diffs=[],
    )
    assert gl_qbe["mismatch_count"] == 1 and gl_qbe["ready_to_send"] is False

    # Baseline bundle emits green_light_summary cleanly with 0 material_diff_count on rounding only
    bundle = build_baseline_comparison_bundle(payloads, insurer_profiles=profiles)
    assert bundle["comparison_summary"]["green_light_summary"]["review_count"] >= 1
    assert bundle["comparison_summary"]["material_diff_count"] == 0


def test_v36_studio_new_row_types_and_extract_lock_guard() -> None:
    import threading
    from unittest.mock import patch
    from app.core.errors import AppError
    from app.non_motor.extraction.consensus_verifier import run_blind_consensus_verification
    from app.non_motor.extraction.document_classifier import classify_non_motor_document
    from app.non_motor.models import NonMotorSession, NonMotorSessionDocument, utcnow
    from app.non_motor.sessions.extraction_orchestrator import start_all_slots_extraction, start_slot_extraction

    factory = _make_nm_db()
    with factory() as db:
        boot = create_insurance_class(db, name="Cyber Risk", category_group="commercial", description="Cyber policy")
        cyber = next(c for c in boot["classes"] if c["slug"] == "cyber_risk")
        boot = create_template_section(db, class_id=cyber["id"], title="Details", section_kind="scalar_fields")
        sec = next(s for s in next(c for c in boot["classes"] if c["slug"] == "cyber_risk")["sections"] if s["slug"] == "details")
        create_template_row(db, section_id=sec["id"], label="Office Address", value_type="address", compare_mode="address")
        create_template_row(db, section_id=sec["id"], label="Extra Perils", value_type="clauses_perils", compare_mode="info_only")

        sess = NonMotorSession(title="Locked Deal", status="in_progress", final_locked_at=utcnow(), final_locked_by="admin@test.local")
        db.add(sess)
        db.flush()
        db.add(NonMotorSessionDocument(
            session_id=sess.id, slot="existing_policy", original_filename="a.pdf",
            storage_bucket="b", object_key="k", file_size_bytes=10, sha256="a" * 64, page_count=1,
            extraction_status="ready",
        ))
        db.commit()
        sid = str(sess.id)

    with factory() as db2:
        boot2 = get_studio_bootstrap(db2)
        cyber2 = next(c for c in boot2["classes"] if c["slug"] == "cyber_risk")
        rows2 = {r["field_key"]: r for s in cyber2["sections"] for r in s["rows"]}
        assert rows2["office_address"]["value_type"] == "address"
        assert rows2["extra_perils"]["value_type"] == "clauses_perils"
        assert rows2["extra_perils"]["compare_mode"] == "info_only"

        # Locked deal blocks both single-slot extract and extract-all with 409
        for fn in (
            lambda: start_slot_extraction(db2, object(), session_id=sid, slot="existing_policy", actor_user_id="u1"),
            lambda: start_all_slots_extraction(db2, object(), session_id=sid, actor_user_id="u1"),
        ):
            try:
                fn()
                raise AssertionError("Expected 409 on locked session")
            except AppError as exc:
                assert exc.status_code == 409

    # Honest unavailable statuses when AI fails
    def _boom(*_a, **_kw):
        raise RuntimeError("offline")

    _, cons_meta = run_blind_consensus_verification(
        {"policy_summary": {"insured_name": "ABC"}, "premium_breakdown": {}},
        pdf_bytes=None, slot="existing_policy", filename="t.pdf",
        operative_pages=[1], total_pages=1, page_texts={1: {"text": "ABC", "is_scanned": False}},
        page_images={}, actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(),
        call_gemini_fn=_boom, build_media_fn=lambda *_a, **_kw: [],
    )
    assert cons_meta["status"] == "skipped_unavailable"

    with patch("app.non_motor.extraction.document_classifier.render_page_thumbnails", return_value={1: "abc"}), \
         patch("app.non_motor.extraction.document_classifier.extract_page_texts_and_tables", return_value={1: {"text": "Test"}}):
        fp = classify_non_motor_document(
            b"%PDF-1.4", fingerprint={"total_pages": 1, "page_metrics": [{"char_count": 100}]},
            studio_classes=[], insurer_profiles=[], filename="t.pdf", slot="existing_policy",
            actor_user_id=None, telemetry=[], telemetry_lock=threading.Lock(), call_gemini_fn=_boom,
        )
    assert fp["classifier_status"] == "fallback_unverified"
    assert fp["classifier_warning"]
