"""Hermetic tests for AI vehicle model simplifier and noise cleaner."""

import pytest
from app.services.vehicle_simplifier_service import (
    clean_vehicle_tokens_deterministic,
    simplify_vehicle_name_with_ai,
)


def test_deterministic_cleaning_removes_transmission_chassis_and_body_noise():
    raw_brand = "MERCEDES-BENZ"
    raw_model = "S 400 L HYBRID (CKD) MY14 W222 4D SEDAN 7 SP AUTOMATIC"
    
    brand, model, combined = clean_vehicle_tokens_deterministic(raw_brand, raw_model)
    assert brand == "Mercedes-Benz"
    assert "CKD" not in model
    assert "W222" not in model
    assert "4D" not in model
    assert "SEDAN" not in model
    assert "AUTOMATIC" not in model
    assert "S 400 L Hybrid" in combined


def test_deterministic_cleaning_preserves_hyphenated_trim_codes():
    raw_brand = "HONDA"
    raw_model = "CIVIC 1.5 TC-P (A) 2018 SEDAN 4-DOOR"
    
    brand, model, combined = clean_vehicle_tokens_deterministic(raw_brand, raw_model)
    assert brand == "Honda"
    assert "TC-P" in model or "Tc-P" in model or "Tc-p" in model
    assert "4-DOOR" not in model
    assert "SEDAN" not in model


def test_deterministic_cleaning_handles_bmw_and_mazda_variants():
    brand, model, combined = clean_vehicle_tokens_deterministic("BMW", "320i M-SPORT LCI F30 (A)")
    assert brand == "BMW"
    assert "M-Sport" in combined or "M-sport" in combined
    assert "F30" not in combined

    brand_m, model_m, combined_m = clean_vehicle_tokens_deterministic("MAZDA", "CX-5 2.0 2WD GL (A) 5-DOOR SUV")
    assert brand_m == "Mazda"
    assert "CX-5" in combined_m
    assert "SUV" not in combined_m


def test_simplify_vehicle_name_with_ai_fallback_on_empty_api_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    brand, model, combined = simplify_vehicle_name_with_ai(
        "MERCEDES-BENZ",
        "S 400 L HYBRID (CKD) MY14 W222 4D SEDAN 7 SP AUTOMATIC"
    )
    assert brand == "Mercedes-Benz"
    assert "S 400 L" in combined


def _make_sqlite_db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.models.tables import Base

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)()


def test_2step_ai_standardization_and_persistent_cache(monkeypatch):
    from unittest.mock import MagicMock
    from app.models.tables import VehicleNameCache

    db = _make_sqlite_db()
    fake_pool = MagicMock()
    fake_pool.get_all_keys.return_value = ["AIzaFakeKey123"]
    monkeypatch.setattr("app.services.vehicle_simplifier_service.get_key_pool", lambda: fake_pool)

    expected_map = {
        "Audi RS 4 Avant 4.2 FSI quattro S tronic": ("Audi", "RS 4 Avant", "Audi RS 4 Avant"),
        "Mercedes-AMG C 63 S Sedan 4.0L V8 Biturbo AMG SPEEDSHIFT MCT 7-Speed": ("Mercedes-AMG", "C 63 S", "Mercedes-AMG C 63 S"),
        "PERODUA MYVI 1.5L AV (A) 5D HATCHBACK CKD 2022": ("Perodua", "Myvi", "Perodua Myvi"),
        "HONDA CIVIC 1.5 TC-P (A) 2018 SEDAN 4-DOOR": ("Honda", "Civic", "Honda Civic"),
    }
    gateway_calls: list[str] = []

    class FakeGateway:
        def execute_gemini_request(self, *, payload, parse_fn, purpose, **kwargs):
            assert purpose == "vehicle_simplifier"
            prompt_text = payload["contents"][0]["parts"][0]["text"]
            target_line = next(
                (ln for ln in prompt_text.splitlines() if ln.strip().startswith('"') and ln.strip().endswith('"')),
                "",
            )
            gateway_calls.append(target_line)
            for raw_s, (b, m, c) in expected_map.items():
                if f'"{raw_s}"' == target_line.strip():
                    fake_resp = {
                        "candidates": [{
                            "content": {
                                "parts": [{
                                    "text": f'{{"brand": "{b}", "model": "{m}", "combined_name": "{c}"}}'
                                }]
                            }
                        }]
                    }
                    return parse_fn(fake_resp)
            return None

    monkeypatch.setattr("app.services.ai_fleet_gateway.get_fleet_gateway", lambda: FakeGateway())

    for raw_s, expected in expected_map.items():
        res = simplify_vehicle_name_with_ai(None, raw_s, allow_live_ai=True, db=db)
        assert res == expected

    assert len(gateway_calls) == 4
    assert db.query(VehicleNameCache).count() == 4

    # Second call with same noisy string must hit DB cache with 0 gateway calls
    res_cached = simplify_vehicle_name_with_ai(
        None,
        "  perodua  myvi 1.5l av (a) 5d hatchback ckd 2022 ",
        allow_live_ai=True,
        db=db,
    )
    assert res_cached == ("Perodua", "Myvi", "Perodua Myvi")
    assert len(gateway_calls) == 4

    # Stale prompt_version in cache must trigger a fresh AI call
    row = db.query(VehicleNameCache).filter(VehicleNameCache.combined_name == "Honda Civic").first()
    assert row is not None
    row.prompt_version = 0
    db.commit()

    res_refreshed = simplify_vehicle_name_with_ai(
        None,
        "HONDA CIVIC 1.5 TC-P (A) 2018 SEDAN 4-DOOR",
        allow_live_ai=True,
        db=db,
    )
    assert res_refreshed == ("Honda", "Civic", "Honda Civic")
    assert len(gateway_calls) == 5


def test_offline_fallback_produces_clean_core_brand_model_without_mangling(monkeypatch):
    fake_pool = type("EmptyPool", (), {"get_all_keys": staticmethod(lambda: [])})()
    monkeypatch.setattr("app.services.vehicle_simplifier_service.get_key_pool", lambda: fake_pool)

    assert simplify_vehicle_name_with_ai(
        "PERODUA",
        "PERODUA MYVI 1.5L AV (A) 5D HATCHBACK CKD 2022",
        allow_live_ai=False,
    ) == ("Perodua", "Myvi", "Perodua Myvi")

    assert simplify_vehicle_name_with_ai(
        "HONDA",
        "CIVIC 1.5 TC-P (A) 2018 SEDAN 4-DOOR",
        allow_live_ai=False,
    ) == ("Honda", "Civic", "Honda Civic")

    assert simplify_vehicle_name_with_ai(
        None,
        "Audi RS 4 Avant 4.2 FSI quattro S tronic",
        allow_live_ai=False,
    ) == ("Audi", "RS 4 Avant", "Audi RS 4 Avant")

    assert simplify_vehicle_name_with_ai(
        None,
        "Mercedes-AMG C 63 S Sedan 4.0L V8 Biturbo AMG SPEEDSHIFT MCT 7-Speed",
        allow_live_ai=False,
    ) == ("Mercedes-AMG", "C 63 S", "Mercedes-AMG C 63 S")

    assert simplify_vehicle_name_with_ai(
        "BMW",
        "320i M-SPORT LCI F30 (A)",
        allow_live_ai=False,
    ) == ("BMW", "320i", "BMW 320i")

    assert simplify_vehicle_name_with_ai(
        "SANY",
        "SANY OTHER COMMERCIAL MAKE SANY",
        allow_live_ai=False,
    ) == ("SANY", "SANY", "SANY")

    # Unknown brand left blank must NOT promote "Myvi" into car_brand
    b_blank, m_blank, c_blank = simplify_vehicle_name_with_ai(
        None,
        "MYVI 1.5 AV",
        allow_live_ai=False,
    )
    assert b_blank == ""
    assert m_blank == "Myvi"
    assert c_blank == "Myvi"


def test_candidate_finder_avoids_city_false_match_and_tesla_model_truncation():
    from app.extraction.candidate_finder import find_candidates

    cap_text = "QUOTATION\nCUBIC CAPACITY : 1496 CC\nSEATING CAPACITY : 5\n"
    cands_cap = find_candidates(cap_text, [{"page": 1, "text": cap_text}], words=[])
    assert all(c.value != "CITY" for c in cands_cap.get("car_model", []))

    tesla_text = "Make & Model : TESLA MODEL 3\nYear of make : 2024\n"
    cands_tesla = find_candidates(tesla_text, [{"page": 1, "text": tesla_text}], words=[])
    model_vals = [c.value.upper() for c in cands_tesla.get("car_model", [])]
    assert any("TESLA MODEL 3" in v for v in model_vals)


def test_rescan_and_comparison_preserve_standardized_brand_and_model(monkeypatch, tmp_path):
    from unittest.mock import patch
    from app.core.config import get_settings
    from app.models.enums import AccountStatus, RecordStatus, Role
    from app.models.tables import (
        AppSetting,
        Batch,
        ExtractionRecord,
        InsuranceCompany,
        InsuranceTenure,
        QuotationDraft,
        Session as QuotationSession,
        TrackedVehicle,
        UploadedFile,
        User,
        new_id,
    )
    from app.services.marketing_comparison_service import get_marketing_comparison
    from app.services.session_rescan_service import rescan_session

    db = _make_sqlite_db()
    user = User(
        id=new_id(),
        email="rescan-veh@risklocker.test",
        name="Tester",
        password_hash="x",
        role=Role.ADMIN.value,
        status=AccountStatus.ACTIVE.value,
    )
    company = InsuranceCompany(
        id=new_id(),
        name="Etiqa",
        detection_phrases=["ETIQA"],
        status=AccountStatus.ACTIVE.value,
    )
    tv = TrackedVehicle(
        id=new_id(),
        vehicle_no="VAA1234",
        car_brand=None,
        car_model=None,
        vehicle_type="Car",
    )
    from datetime import datetime, timezone
    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=tv.id,
        vehicle_no="VAA1234",
        customer_name="ALI BIN ABU",
        coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        expiry_month="2026-12",
    )

    pdf_path = tmp_path / "vaa1234.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n% ETIQA VAA1234\n%%EOF")

    batch = Batch(id=new_id(), owner_id=user.id, name="VAA1234", status=RecordStatus.READY.value)
    uploaded = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=user.id,
        original_filename="VAA1234.pdf",
        content_type="application/pdf",
        storage_path=str(pdf_path),
        storage_provider="local_ephemeral",
        size_bytes=pdf_path.stat().st_size,
        status=RecordStatus.READY.value,
        enhanced_reading=False,
    )
    extraction = ExtractionRecord(
        id=new_id(),
        uploaded_file_id=uploaded.id,
        raw_text="INSURED: ALI BIN ABU VAA1234 MERCEDES-AMG C 63 S SEDAN 4.0L V8 BITURBO",
        candidates={},
        benefit_lines=[],
        reading_quality="ready",
    )
    draft = QuotationDraft(
        id=new_id(),
        revision=1,
        uploaded_file_id=uploaded.id,
        owner_id=user.id,
        company_id=company.id,
        status=RecordStatus.READY.value,
        fields={
            "quotation_reference": {"value": "RL260000999", "status": "ready"},
            "customer_name": {"value": "ALI BIN ABU", "status": "ready"},
            "vehicle_no": {"value": "VAA1234", "status": "ready"},
            "car_model": {"value": "C 63 S", "status": "ready"},
            "engine_cc": {"value": "3982 CC", "status": "ready"},
            "vehicle_type": {"value": "Car", "status": "ready"},
            "premium": {"value": "4500.00", "status": "ready"},
            "total_amount": {"value": "4500.00", "status": "ready"},
        },
        display_options={},
        scalar_decisions={},
        warnings=[],
    )
    session = QuotationSession(
        id=new_id(),
        owner_id=user.id,
        uploaded_file_id=uploaded.id,
        draft_id=draft.id,
        tenure_id=tenure.id,
        tracked_vehicle_id=tv.id,
        quotation_ref="RL260000999",
        status=AccountStatus.ACTIVE.value,
        detected_company="Etiqa",
    )
    db.add(AppSetting(key="default_runner_fee", value={"amount": 20.0}))
    db.add_all([user, company, tv, tenure, batch, uploaded, extraction, draft, session])
    db.commit()

    gemini_payload = {
        "customer_name": "ALI BIN ABU",
        "vehicle_no": "VAA1234",
        "insurance_company": "Etiqa",
        "car_brand": "MERCEDES-AMG",
        "car_model": "MERCEDES-AMG C 63 S SEDAN 4.0L V8 BITURBO AMG SPEEDSHIFT MCT 7-SPEED",
        "clean_vehicle_name": "Mercedes-AMG C 63 S",
        "engine_cc": "3982 CC",
        "vehicle_type": "Car",
        "vehicle_class": "Private Car",
        "total_amount": "4500.00",
        "detected_benefits": [],
    }

    with patch("app.services.session_rescan_service.load_pdf_bytes", return_value=pdf_path.read_bytes()), \
         patch("app.extraction.gemini_extractor.extract_with_gemini_sync", return_value=gemini_payload):
        res = rescan_session(db, session.id, user, get_settings(), mode="in_place", engine="deep")

    assert res["success"] is True
    db.refresh(draft)
    db.refresh(tv)
    assert draft.fields["car_brand"]["value"] == "Mercedes-AMG"
    assert draft.fields["car_model"]["value"] == "Mercedes-AMG C 63 S"
    assert tv.car_brand == "Mercedes-AMG"
    assert tv.car_model == "Mercedes-AMG C 63 S"

    comp = get_marketing_comparison(db, tenure.id, allow_commit=False)
    assert comp["tenure"]["vehicle_model"] == "Mercedes-AMG C 63 S"

