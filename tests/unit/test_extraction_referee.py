"""Unit tests for the Motor Quotation Extraction Referee & Fact-Checking Gate."""

import pytest
from app.extraction.referee import audit_and_reconcile_draft
from app.services.vehicle_simplifier_service import clean_vehicle_tokens_deterministic


def test_referee_detects_company_and_lorry_contradiction():
    # Scenario: An underwriter quotation for a commercial lorry owned by SDN BHD,
    # but the AI extracted 'Car' or 'Private Car Comprehensive'
    fields = {
        "customer_name": {"value": "CHIN YING TRADING SDN BHD", "status": "ready"},
        "car_brand": {"value": "DAIHATSU", "status": "ready"},
        "car_model": {"value": "Daihatsu Delta V116ha", "status": "ready"},
        "vehicle_type": {"value": "Car", "status": "ready"},  # Erroneous 'Car'
        "product_name": {"value": "Private Car Comprehensive", "status": "ready"},  # Contradiction!
        "engine_cc": {"value": "3000 KG", "status": "ready"},
        "client_type": {"value": "Private", "status": "ready"},  # Erroneous 'Private'
    }
    raw_text = (
        "QUOTATION Liberty General Insurance Berhad 197801007153 (44191-P) "
        "Insured Name Issued Date Vehicle Class Capacity Vehicle No Trailer No Named Driver "
        "CHIN YING TRADING SDN BHD 'C' PERMIT GOODS VEHICLE 3000 KG DAIHATSU DELTA V116HA"
    )

    reconciled, notices = audit_and_reconcile_draft(fields, raw_text=raw_text)

    # 1. Company entity enforcement
    assert reconciled["client_type"]["value"] == "Company"

    # 2. Lorry / Commercial vehicle enforcement
    assert reconciled["vehicle_type"]["value"] == "Lorry"

    # 3. Product name contradiction purge
    assert "Private Car" not in reconciled["product_name"]["value"]
    assert "Commercial Vehicle" in reconciled["product_name"]["value"] or "Goods Vehicle" in reconciled["product_name"]["value"]

    # 4. Audit notices generated
    assert any("Referee Fact-Check" in n for n in notices)


def test_referee_preserves_legitimate_private_car():
    # Legitimate private individual driving a Honda Civic
    fields = {
        "customer_name": {"value": "TAN AH KOW", "status": "ready"},
        "ic_or_brn": {"value": "900101-01-5555", "status": "ready"},
        "car_brand": {"value": "HONDA", "status": "ready"},
        "car_model": {"value": "Civic 1.5 TC-P", "status": "ready"},
        "vehicle_type": {"value": "Car", "status": "ready"},
        "product_name": {"value": "Private Car Comprehensive", "status": "ready"},
        "engine_cc": {"value": "1498 CC", "status": "ready"},
    }
    raw_text = "Quotation for TAN AH KOW Honda Civic 1.5 TC-P Private Car Comprehensive"

    reconciled, notices = audit_and_reconcile_draft(fields, raw_text=raw_text)

    assert reconciled["client_type"]["value"] == "Private"
    assert reconciled["vehicle_type"]["value"] == "Car"
    assert reconciled["product_name"]["value"] == "Private Car Comprehensive"
    assert len(notices) == 0


def test_vehicle_name_simplifier_preserves_alphanumeric_codes():
    # Daihatsu Delta V116HA should NOT be lowercased to V116ha
    brand, model, combined = clean_vehicle_tokens_deterministic("DAIHATSU", "DAIHATSU DELTA V116HA")
    assert "V116-HA" in combined or "V116HA" in combined
    assert "V116ha" not in combined

    # Proton Saga BLM should retain BLM uppercase
    brand2, model2, combined2 = clean_vehicle_tokens_deterministic("PROTON", "PROTON SAGA BLM 1.3")
    assert "BLM" in combined2
    assert "Blm" not in combined2


def test_referee_sanitizes_third_party_sum_insured():
    fields = {
        "coverage_type": {"value": "Third Party", "status": "ready"},
        "sum_insured": {"value": "7,906,208.00", "status": "ready"},
        "gross_premium": {"value": "334.55", "status": "ready"},
    }
    reconciled, notices = audit_and_reconcile_draft(fields)
    assert reconciled["sum_insured"]["value"] == "0.00"
    assert any("Third Party policy cannot have Own Damage sum insured" in n for n in notices)


def test_referee_sanitizes_chassis_number_contamination():
    fields = {
        "coverage_type": {"value": "Comprehensive", "status": "ready"},
        "sum_insured": {"value": "7,906,208.00", "status": "ready"},
        "chassis_no": {"value": "EJ7906208", "status": "ready"},
        "gross_premium": {"value": "334.55", "status": "ready"},
    }
    reconciled, notices = audit_and_reconcile_draft(fields)
    assert reconciled["sum_insured"]["value"] == "0.00"
    assert any("contaminated by vehicle chassis/engine digits" in n for n in notices)


def test_vision_null_plate_and_make_clears_regex_label_hallucinations(monkeypatch, tmp_path):
    """When Gemini Vision returns null for blank plate/make, raw regex labels must never backfill or pollute car_model."""
    from app.extraction.candidate_finder import find_candidates
    from app.extraction.draft_mapper import build_draft, normalize_vehicle_model_text, reconcile_vehicle_capacity_and_fees
    from app.extraction.types import ExtractionBundle
    from app.extraction.orchestrator import ExtractionOrchestrator

    raw_text = (
        "QUOTATION\n"
        "Vehicle Registration No.\n"
        "Vehicle Make\n"
        "Vehicle Model\n"
        "EEKR 7X AWD PERFORMANCE\n"
        "Chassis Number\n"
        "LRWYHCEK6TC667999\n"
        "Sum Insured: RM 200,000.00\n"
        "Total Payable: RM 5,500.00\n"
    )
    # 1. Candidate finder alone must reject label hallucinations & invalid plates
    cands = find_candidates(raw_text, [{"page": 1, "text": raw_text}], words=[])
    assert all(c.value != "VehicleMake" for c in cands.get("vehicle_no", []))
    assert all(c.value.upper() not in {"VEHICLE MODEL", "VEHICLE MAKE", "CHASSIS NUMBER"} for c in cands.get("car_brand", []))

    # 2. normalize_vehicle_model_text strips accidental label prefixes & skips blocked brands
    assert normalize_vehicle_model_text("Vehicle Model EEKR 7X AWD PERFORMANCE", "Vehicle Model") == "EEKR 7X AWD PERFORMANCE"
    assert normalize_vehicle_model_text("EEKR 7X AWD PERFORMANCE", None) == "EEKR 7X AWD PERFORMANCE"

    # 3. Full orchestrator flow with mocked native extraction + Vision returning null for vehicle_no & car_brand
    dummy_pdf = tmp_path / "zeekr_unregistered.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4\n%fake\n")

    monkeypatch.setattr(
        "app.extraction.orchestrator.extract_native",
        lambda _p: ExtractionBundle(
            raw_text=raw_text,
            page_text=[{"page": 1, "text": raw_text, "source_method": "native"}],
            words=[],
            blocks=[],
            tables=[],
            images=[],
            method_summary=["native_pdf"],
            warnings=[],
        ),
    )

    def _fake_vision(**kwargs):
        return (
            {
                "vehicle_no": None,
                "car_brand": None,
                "car_model": "EEKR 7X AWD PERFORMANCE",
                "chassis_no": "LRWYHCEK6TC667999",
                "customer_name": "ACME EV SDN BHD",
                "sum_insured": "200000.00",
                "total_amount": "5500.00",
            },
            None,
        )

    monkeypatch.setattr("app.extraction.canonical_draft_builder.run_orchestrator_vision_step", _fake_vision)

    out = ExtractionOrchestrator().extract_file(dummy_pdf, source_filename="zeekr_unregistered.pdf")
    fields = out["draft"]["fields"]
    reconcile_vehicle_capacity_and_fees(fields, candidates=None, raw_text=raw_text)

    assert fields["car_model"]["value"] == "EEKR 7X AWD PERFORMANCE"
    assert fields["car_brand"]["value"] in ("", None)
    assert fields["vehicle_no"]["value"] != "VehicleMake"
    assert fields["chassis_no"]["value"] == "LRWYHCEK6TC667999"
    # Verify build_draft standalone also never emits blocked brand/model
    draft_fields, _w, _q = build_draft(cands, raw_text=raw_text)
    assert draft_fields["vehicle_no"]["value"] != "VehicleMake"


def test_blank_engine_no_and_not_stated_plate_never_grab_adjacent_labels(monkeypatch, tmp_path):
    """Blank Engine/Motor No followed by Chassis No and NOT STATED plate must never leak label tokens."""
    from app.extraction.candidate_finder import find_candidates
    from app.extraction.orchestrator import ExtractionOrchestrator
    from app.extraction.types import ExtractionBundle

    raw_text = (
        "QUOTATION\n"
        "Vehicle No: NOT STATED\n"
        "Engine/Motor No:\n"
        "Chassis No: LRWYHCEK6TC667999\n"
        "Car Model: EEKR 7X AWD PERFORMANCE\n"
        "Total Payable: RM 5,200.00\n"
    )
    cands = find_candidates(raw_text, [{"page": 1, "text": raw_text}], words=[])
    assert cands.get("engine_no", []) == []
    assert all(c.value.upper() != "NOTSTATED" for c in cands.get("vehicle_no", []))
    assert any(c.value == "LRWYHCEK6TC667999" for c in cands.get("chassis_no", []))

    dummy_pdf = tmp_path / "zeekr_blank_engine.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4\n%fake\n")

    monkeypatch.setattr(
        "app.extraction.orchestrator.extract_native",
        lambda _p: ExtractionBundle(
            raw_text=raw_text,
            page_text=[{"page": 1, "text": raw_text, "source_method": "native"}],
            words=[],
            blocks=[],
            tables=[],
            images=[],
            method_summary=["native_pdf"],
            warnings=[],
        ),
    )
    monkeypatch.setattr(
        "app.extraction.canonical_draft_builder.run_orchestrator_vision_step",
        lambda **_kw: (
            {
                "vehicle_no": None,
                "engine_no": None,
                "chassis_no": "LRWYHCEK6TC667999",
                "car_brand": "ZEEKR",
                "car_model": "EEKR 7X AWD PERFORMANCE",
                "customer_name": "ACME EV SDN BHD",
                "total_amount": "5200.00",
            },
            None,
        ),
    )

    out = ExtractionOrchestrator().extract_file(dummy_pdf, source_filename="zeekr_blank_engine.pdf")
    fields = out["draft"]["fields"]
    assert fields.get("engine_no", {}).get("value", "") in ("", None)
    assert fields.get("vehicle_no", {}).get("value", "") in ("", None)
    assert fields["chassis_no"]["value"] == "LRWYHCEK6TC667999"


def test_rescan_apply_gemini_result_clears_stale_hallucinations_and_uses_chassis_fallback():
    """Re-detect (apply_gemini_result) clears stale VehicleMake/Vehicle Model/Chassis No labels and syncs TrackedVehicle & Tenure."""
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.models.tables import (
        Base,
        Batch,
        CustomerAccount,
        ExtractionRecord,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TrackedVehicle,
        UploadedFile,
        User,
        new_id,
    )
    from app.services.session_rescan_service import apply_gemini_result

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as db:
        user = User(id=new_id(), email="staff@risklocker.test", name="Staff", password_hash="x", role="staff")
        cust = CustomerAccount(id=new_id(), id_number="900101015555", canonical_name="XIAO XIAO")
        batch = Batch(id=new_id(), owner_id=user.id, name="Test Batch")
        tv = TrackedVehicle(
            id=new_id(),
            vehicle_no="VEHICLEMAKE",
            chassis_no="LRWYHCEK6TC667999",
            car_brand="Vehicle Model",
            car_model="Vehicle Model EEKR 7X AWD PERFORMANCE",
            engine_no="Chassis No",
            customer_id=cust.id,
        )
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=tv.id,
            customer_id=cust.id,
            vehicle_no="VEHICLEMAKE",
            customer_name="XIAO XIAO",
            coverage_start_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 1, 31, tzinfo=timezone.utc),
            expiry_month="2027-01",
            stage="Quotations",
        )
        uf = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=user.id,
            original_filename="zeekr.pdf",
            content_type="application/pdf",
            storage_path="local/zeekr.pdf",
            storage_sha256="a" * 64,
            size_bytes=1024,
            status="ready",
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uf.id,
            owner_id=user.id,
            status="ready",
            fields={
                "vehicle_no": {"value": "VehicleMake", "status": "ready"},
                "car_brand": {"value": "Vehicle Model", "status": "ready"},
                "car_model": {"value": "Vehicle Model EEKR 7X AWD PERFORMANCE", "status": "ready"},
                "engine_no": {"value": "Chassis No", "status": "ready"},
                "chassis_no": {"value": "LRWYHCEK6TC667999", "status": "ready"},
            },
            warnings=[],
        )
        ext = ExtractionRecord(
            id=new_id(),
            uploaded_file_id=uf.id,
            method_summary=[],
            raw_text="Total Payable: RM 5,500.00",
            ocr_text="",
            page_text=[],
            words=[],
            blocks=[],
            tables=[],
            images=[],
            regions=[],
            candidates={},
            warnings=[],
            reading_quality="good",
        )
        sess = SessionModel(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uf.id,
            draft_id=draft.id,
            tracked_vehicle_id=tv.id,
            customer_id=cust.id,
            tenure_id=tenure.id,
            status="active",
            quotation_ref="RL26TEST001",
        )
        db.add_all([user, cust, batch, tv, tenure, uf, draft, ext, sess])
        db.commit()

        apply_gemini_result(
            db=db,
            settings=SimpleNamespace(),
            draft=draft,
            session=sess,
            uploaded=uf,
            extraction=ext,
            gemini_res={
                "vehicle_no": None,
                "car_brand": None,
                "car_model": "EEKR 7X AWD PERFORMANCE",
                "engine_no": None,
                "chassis_no": "LRWYHCEK6TC667999",
                "customer_name": "XIAO XIAO",
                "total_amount": "5500.00",
            },
            quotation_ref="RL26TEST001",
            db_companies=[],
            db_benefit_concepts=[],
            raw_text="Total Payable: RM 5,500.00",
        )
        db.commit()
        db.expire_all()

        reloaded_draft = db.get(QuotationDraft, draft.id)
        reloaded_tv = db.get(TrackedVehicle, tv.id)
        reloaded_tenure = db.get(InsuranceTenure, tenure.id)
        assert reloaded_draft is not None
        assert reloaded_tv is not None
        assert reloaded_tenure is not None

        assert reloaded_draft.fields["vehicle_no"]["value"] == "LRWYHCEK6TC667999"
        assert reloaded_draft.fields["car_brand"]["value"] == ""
        assert reloaded_draft.fields["engine_no"]["value"] == ""
        assert reloaded_draft.fields["car_model"]["value"] == "EEKR 7X AWD PERFORMANCE"
        assert reloaded_tv.vehicle_no == "LRWYHCEK6TC667999"
        assert reloaded_tv.car_brand is None
        assert reloaded_tv.engine_no is None
        assert reloaded_tv.car_model == "EEKR 7X AWD PERFORMANCE"
        assert reloaded_tenure.vehicle_no == "LRWYHCEK6TC667999"


def test_referred_case_detection_strict_engine_and_implicit_stamp_duty():
    from decimal import Decimal
    from app.extraction.accounting_proof_gate import verify_quotation_accounting
    from app.extraction.candidate_finder import is_blocked_vehicle_field_value
    from app.extraction.referred_case import is_referred_case_filename
    from app.services.vehicle_tracking_service import normalize_engine_strict

    assert is_referred_case_filename("TJA7706 Ref.pdf") is True
    assert is_referred_case_filename("20261201_TJA7706_ref_QBE.pdf") is True
    assert is_referred_case_filename("TJA7706-Ref-2.pdf") is True
    assert is_referred_case_filename("TJA7706Ref.pdf") is True
    assert is_referred_case_filename("Referred_TJA7706.pdf") is True
    assert is_referred_case_filename("Preferred_WXY1234.pdf") is False
    assert is_referred_case_filename("Reference_WXY1234.pdf") is False
    assert is_referred_case_filename("20261201_TJA7706_QBE.pdf") is False

    assert is_blocked_vehicle_field_value("Gross Premium") is True
    assert normalize_engine_strict("Gross Premium") is None
    assert normalize_engine_strict("Total Basic") is None
    assert normalize_engine_strict("2GD1234567") == "2GD1234567"
    assert normalize_engine_strict("TZ200XSK") == "TZ200XSK"
    assert normalize_engine_strict("J08E-998877") == "J08E998877"

    verdict = verify_quotation_accounting({
        "coverage_type": "Comprehensive",
        "coverage_amount": "135000.00",
        "basic_premium": "5894.75",
        "loading_amount": "0.00",
        "ncd_amount": "0.00",
        "total_optional_cover_amount": "0.00",
        "gross_premium": "5894.75",
        "service_tax": "471.58",
        "total_amount": "6376.33",
        "compulsory_excess": "2700.00",
    })
    assert verdict.passed is True
    assert verdict.authoritative_motor_premium == Decimal("6376.33")


def test_referred_case_redetect_protects_ledger_and_scrubs_gross_premium(tmp_path):
    from datetime import datetime, timezone
    import re
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models.tables import (
        Base,
        Batch,
        CustomerAccount,
        ExtractionRecord,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TrackedVehicle,
        UploadedFile,
        User,
        new_id,
    )
    from app.services.session_rescan_service import apply_gemini_result

    engine = create_engine(f"sqlite:///{tmp_path / 'ref_case_redetect.db'}")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as db:
        user = User(id=new_id(), email="ref@test.com", name="Ref Admin", password_hash="x", role="admin")
        cust = CustomerAccount(
            id=new_id(),
            entity_type="company",
            id_type="brn_new",
            id_number="202303016731",
            canonical_name="ZARIQ ZAKARIYA ENTERPRISE",
        )
        batch = Batch(id=new_id(), owner_id=user.id, name="ref-batch")
        tv = TrackedVehicle(
            id=new_id(),
            vehicle_no="TJA7706",
            car_brand="OTHER COMMERCIAL",
            car_model="Suara Kekal Trailers ALL Models",
            vehicle_type="Lorry",
            manufacture_year=2024,
            engine_cc="35 TON",
            chassis_no="PL9CANSLL4C025204",
            engine_no=None,
            customer_id=cust.id,
        )
        start_dt = datetime(2027, 1, 9, tzinfo=timezone.utc)
        end_dt = datetime(2028, 1, 8, tzinfo=timezone.utc)
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=tv.id,
            customer_id=cust.id,
            vehicle_no="TJA7706",
            customer_name="ZARIQ ZAKARIYA ENTERPRISE",
            coverage_start_date=start_dt,
            coverage_end_date=end_dt,
            expiry_month="2028-01",
            road_tax=0.0,
            runner_fee=20.0,
            include_road_tax=False,
            include_runner_fee=True,
            windscreen_target=0.0,
            ncd_percentage=0.0,
        )
        uf = UploadedFile(
            id=new_id(),
            batch_id=batch.id,
            owner_id=user.id,
            original_filename="20261201_TJA7706_Ref_QBE.pdf",
            content_type="application/pdf",
            size_bytes=123,
            storage_sha256="c" * 64,
            storage_path="uploads/ref.pdf",
        )
        draft = QuotationDraft(
            id=new_id(),
            uploaded_file_id=uf.id,
            owner_id=user.id,
            status="ready",
            fields={
                "engine_no": {"value": "Gross Premium", "status": "ready"},
                "customer_name": {"value": "ZARIQ ZAKARIYA ENTERPRISE", "status": "ready"},
            },
            warnings=[],
        )
        ext = ExtractionRecord(
            id=new_id(),
            uploaded_file_id=uf.id,
            method_summary=[],
            raw_text="SUMMARY COMPREHENSIVE Sum Insured RM 135000.00 Total Payable RM 6376.33",
            ocr_text="",
            page_text=[],
            words=[],
            blocks=[],
            tables=[],
            images=[],
            regions=[],
            candidates={},
            warnings=[],
            reading_quality="good",
        )
        sess = SessionModel(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uf.id,
            draft_id=draft.id,
            tracked_vehicle_id=tv.id,
            customer_id=cust.id,
            tenure_id=tenure.id,
            detected_company="QBE",
            status="active",
            quotation_ref="RL26REF001",
        )
        db.add_all([user, cust, batch, tv, tenure, uf, draft, ext, sess])
        db.commit()

        # Ref case re-detect with hallucinated identity/vehicle fields
        apply_gemini_result(
            db=db,
            settings=SimpleNamespace(),
            draft=draft,
            session=sess,
            uploaded=uf,
            extraction=ext,
            gemini_res={
                "customer_name": "SUMMARY",
                "car_brand": "COMPREHENSIVE",
                "car_model": "INSURED DETAILS",
                "vehicle_no": "WXY9999",
                "engine_no": "Gross Premium",
                "chassis_no": "Total Basic",
                "cover_start_date": "01/01/2026",
                "cover_end_date": "31/12/2026",
                "vehicle_type": "Car",
                "coverage_type": "Comprehensive",
                "coverage_amount": "135000.00",
                "basic_premium": "5894.75",
                "loading_amount": "0.00",
                "ncd_amount": "0.00",
                "ncd_percent": "0.00",
                "total_optional_cover_amount": "0.00",
                "gross_premium": "5894.75",
                "service_tax": "471.58",
                "total_amount": "6376.33",
                "compulsory_excess": "2700.00",
            },
            quotation_ref="RL26REF001",
            db_companies=[],
            db_benefit_concepts=[],
            raw_text="SUMMARY COMPREHENSIVE",
        )
        db.commit()
        db.expire_all()

        reloaded_draft = db.get(QuotationDraft, draft.id)
        reloaded_tv = db.get(TrackedVehicle, tv.id)
        reloaded_tenure = db.get(InsuranceTenure, tenure.id)
        assert reloaded_draft is not None
        assert reloaded_tv is not None
        assert reloaded_tenure is not None

        # Ledger & TrackedVehicle basic info must be 100% untouched
        assert reloaded_tenure.customer_name == "ZARIQ ZAKARIYA ENTERPRISE"
        assert reloaded_tenure.vehicle_no == "TJA7706"
        assert reloaded_tenure.coverage_start_date.date() == start_dt.date()
        assert reloaded_tenure.coverage_end_date.date() == end_dt.date()
        assert float(reloaded_tenure.runner_fee) == 20.0
        assert reloaded_tv.car_brand == "OTHER COMMERCIAL"
        assert reloaded_tv.car_model == "Suara Kekal Trailers ALL Models"
        assert reloaded_tv.engine_cc == "35 TON"
        assert reloaded_tv.manufacture_year == 2024
        assert reloaded_tv.chassis_no == "PL9CANSLL4C025204"
        assert reloaded_tv.engine_no is None

        # Ref draft pricing updated + ledger identity hydrated cleanly + Gross Premium scrubbed
        assert reloaded_draft.fields["coverage_amount"]["value"] == "135000.00"
        assert reloaded_draft.fields["gross_premium"]["value"] == "5894.75"
        assert reloaded_draft.fields["premium"]["value"] == "6376.33"
        assert reloaded_draft.fields["compulsory_excess"]["value"] == "2700.00"
        assert reloaded_draft.fields["customer_name"]["value"] == "ZARIQ ZAKARIYA ENTERPRISE"
        assert reloaded_draft.fields["vehicle_no"]["value"] == "TJA7706"
        assert reloaded_draft.fields["engine_no"]["value"] == ""
        assert reloaded_draft.display_options.get("is_referred_case") is True

        # Non-Ref session also rejects "Gross Premium" for engine_no (never violates ^[A-Z0-9]+$)
        uf.original_filename = "20261201_TJA7706_QBE.pdf"
        reloaded_draft.display_options = {}
        apply_gemini_result(
            db=db,
            settings=SimpleNamespace(),
            draft=reloaded_draft,
            session=sess,
            uploaded=uf,
            extraction=ext,
            gemini_res={"engine_no": "Gross Premium", "total_amount": "6376.33"},
            quotation_ref="RL26REF001",
            db_companies=[],
            db_benefit_concepts=[],
            raw_text="Total Payable: RM 6,376.33",
        )
        db.commit()
        db.expire_all()
        tv_after_non_ref = db.get(TrackedVehicle, tv.id)
        assert tv_after_non_ref is not None
        assert tv_after_non_ref.engine_no is None or bool(re.fullmatch(r"[A-Z0-9]+", tv_after_non_ref.engine_no))


def test_ref_plate_exclusion_image_to_pdf_and_full_quote_hint():
    import io
    from PIL import Image
    from app.extraction.referred_case import (
        detect_referred_case_full_quote_hint,
        is_referred_case_filename,
    )
    from app.services.file_validation import normalize_upload_to_pdf

    # Malaysian plates starting with REF must NOT falsely trigger Ref mode
    assert is_referred_case_filename("REF1234_QBE.pdf") is False
    assert is_referred_case_filename("20261201_REF88A_Etiqa.pdf") is False
    assert is_referred_case_filename("REF 88_Allianz.pdf") is False
    # Genuine Ref filenames still trigger (both PDF and images)
    assert is_referred_case_filename("20271123_TJA7706_Quotation_Liberty_Ref.pdf") is True
    assert is_referred_case_filename("TJA7706_Ref.png") is True

    # Real 1x1 PNG wraps losslessly into a valid PDF
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(12, 34, 56)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    out_name, pdf_bytes, converted = normalize_upload_to_pdf(
        "quote_ref.png", "image/png", png_bytes, 10_000_000
    )
    assert converted is True
    assert out_name == "quote_ref.pdf"
    assert pdf_bytes.startswith(b"%PDF")

    # Corrupt PNG bytes must raise ValueError cleanly
    with pytest.raises(ValueError):
        normalize_upload_to_pdf("corrupt.png", "image/png", b"\x89PNG", 10_000_000)

    # Full-quote hint detection distinguishes rich quotes from sparse Ref slips
    full_fields = {
        "vehicle_no": {"value": "TJA7706"},
        "car_model": {"value": "HILUX 2.8"},
        "chassis_no": {"value": "PL9CANSLL4C025204"},
        "customer_name": {"value": "ZARIQ ZAKARIYA ENTERPRISE"},
        "insurance_company": {"value": "Liberty"},
        "coverage_amount": {"value": "135000.00"},
        "motor_premium": {"value": "6376.33"},
    }
    assert detect_referred_case_full_quote_hint(native_fields=full_fields) is True

    sparse_fields = {
        "insurance_company": {"value": "Liberty"},
        "coverage_amount": {"value": "135000.00"},
        "motor_premium": {"value": "6376.33"},
    }
    assert detect_referred_case_full_quote_hint(native_fields=sparse_fields) is False


def test_ref_allowed_benefits_and_orchestrator_override(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.extraction import canonical_draft_builder, orchestrator
    from app.extraction.referred_case import (
        REFERRED_CASE_ALLOWED_FIELDS,
        REFERRED_CASE_PROTECTED_FIELDS,
        sanitize_referred_case_gemini_result,
    )

    for bkey in (
        "windscreen_sum_insured",
        "special_perils",
        "waiver_of_betterment",
        "llp",
        "llop",
        "towing_limit",
    ):
        assert bkey in REFERRED_CASE_ALLOWED_FIELDS
        assert bkey not in REFERRED_CASE_PROTECTED_FIELDS

    sanitized = sanitize_referred_case_gemini_result({
        "customer_name": "LEAKED",
        "vehicle_no": "ABC1234",
        "windscreen_sum_insured": "2500.00",
        "special_perils": "Included",
        "waiver_of_betterment": "true",
        "llp": "Included",
        "llop": "Included",
        "towing_limit": "Unlimited",
    })
    assert "customer_name" not in sanitized
    assert "vehicle_no" not in sanitized
    assert sanitized["windscreen_sum_insured"] == "2500.00"
    assert sanitized["special_perils"] == "Included"
    assert sanitized["waiver_of_betterment"] == "true"
    assert sanitized["llp"] == "Included"
    assert sanitized["llop"] == "Included"
    assert sanitized["towing_limit"] == "Unlimited"

    dummy_pdf = tmp_path / "doc.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")

    native_stub = SimpleNamespace(
        raw_text="Insured: TEST CLIENT\nVehicle No: VAA1234\nSum Insured: RM 50,000.00\nTotal Payable: RM 1,500.00",
        words=[],
        blocks=[],
        tables=[],
        images=[],
        page_text=[{"page": 1, "text": "Insured: TEST CLIENT\nVehicle No: VAA1234", "source_method": "native"}],
        method_summary=["native_pdf"],
        warnings=[],
    )
    monkeypatch.setattr(orchestrator, "extract_native", lambda _p: native_stub)
    monkeypatch.setattr(orchestrator, "detect_layout", lambda _w: ([], []))

    seen_flags: list[bool | None] = []

    def fake_vision_step(**kwargs):
        seen_flags.append(kwargs.get("is_ref_case"))
        return (
            {
                "insurance_company": "AmAssurance",
                "customer_name": "ALI BIN ABU",
                "vehicle_no": "VAA1234",
                "coverage_amount": "50000.00",
                "total_amount": "1500.00",
                "windscreen_sum_insured": "1500.00",
            },
            SimpleNamespace(quarantine_reason=None, authoritative_motor_premium=None),
        )

    monkeypatch.setattr(canonical_draft_builder, "run_orchestrator_vision_step", fake_vision_step)

    # REF filename forced to regular quotation keeps customer_name & vehicle_no
    res_forced_quote = orchestrator.ExtractionOrchestrator().extract_file(
        dummy_pdf,
        source_filename="VAA1234_Quotation_REF.pdf",
        is_ref_case_override=False,
    )
    assert seen_flags[-1] is False
    assert res_forced_quote["draft"]["fields"]["customer_name"]["value"] == "ALI BIN ABU"
    assert res_forced_quote["draft"]["fields"]["vehicle_no"]["value"] == "VAA1234"

    # Non-REF filename forced to Ref sanitizes customer_name & vehicle_no
    res_forced_ref = orchestrator.ExtractionOrchestrator().extract_file(
        dummy_pdf,
        source_filename="VAA1234_Quotation.pdf",
        is_ref_case_override=True,
    )
    assert seen_flags[-1] is True
    assert not (res_forced_ref["draft"]["fields"].get("customer_name") or {}).get("value")
    assert res_forced_ref["draft"]["fields"]["vehicle_no"]["value"] == "VAA1234"
    assert res_forced_ref["draft"]["fields"]["windscreen_sum_insured"]["value"] == "1500.00"



