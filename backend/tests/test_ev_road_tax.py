import pytest
from app.extraction.entity_classifier import classify_vehicle_ev_status, classify_client_entity
from app.services.road_tax_service import calculate_road_tax, normalize_power_to_watts


def test_classify_vehicle_ev_status_canonical():
    # Saloon EVs
    is_ev, cat = classify_vehicle_ev_status("TESLA", "MODEL 3", "150 kW")
    assert is_ev is True
    assert cat == "EVSaloonCar"

    is_ev, cat = classify_vehicle_ev_status("BYD", "SEAL", "")
    assert is_ev is True
    assert cat == "EVSaloonCar"

    is_ev, cat = classify_vehicle_ev_status("PORSCHE", "TAYCAN 4S", "")
    assert is_ev is True
    assert cat == "EVSaloonCar"

    # Non-Saloon EVs (SUV / MPV / Crossover)
    is_ev, cat = classify_vehicle_ev_status("GWM", "ORA GOOD CAT", "")
    assert is_ev is True
    assert cat == "EVNonSaloonCar"

    is_ev, cat = classify_vehicle_ev_status("TESLA", "MODEL Y", "")
    assert is_ev is True
    assert cat == "EVNonSaloonCar"

    is_ev, cat = classify_vehicle_ev_status("BYD", "ATTO 3", "")
    assert is_ev is True
    assert cat == "EVNonSaloonCar"

    is_ev, cat = classify_vehicle_ev_status("HYUNDAI", "IONIQ 5", "")
    assert is_ev is True
    assert cat == "EVNonSaloonCar"

    is_ev, cat = classify_vehicle_ev_status("MAXUS", "MIFA 9", "")
    assert is_ev is True
    assert cat == "EVNonSaloonCar"

    # Electric Motorcycles
    is_ev, cat = classify_vehicle_ev_status("BLUESHARK", "R1", "")
    assert is_ev is True
    assert cat == "EVMotorcycle"

    # ICE vehicles should return False
    is_ev, cat = classify_vehicle_ev_status("PERODUA", "MYVI 1.5", "1496 cc")
    assert is_ev is False
    assert cat is None

    is_ev, cat = classify_vehicle_ev_status("PERODUA", "ALZA 1500 EZI", "1495.0 CC")
    assert is_ev is False
    assert cat is None


def test_classify_client_entity_with_ev():
    # Individual (Private) EV Saloon
    entity_type, vtype = classify_client_entity(
        customer_name="TAN AH KOW",
        ic_or_brn="880101-14-5555",
        ai_client_type="Individual",
        current_vehicle_type="Car",
        car_model="TESLA MODEL 3 LONG RANGE",
        car_brand="TESLA",
    )
    assert entity_type == "Private"
    assert vtype == "EVSaloonCar"

    # Company EV Non-Saloon
    entity_type, vtype = classify_client_entity(
        customer_name="PL INKJET SDN. BHD.",
        ic_or_brn="202001012345",
        ai_client_type="Company",
        current_vehicle_type="Car",
        car_model="BYD ATTO 3 EXTENDED",
        car_brand="BYD",
    )
    assert entity_type == "Company"
    assert vtype == "EVNonSaloonCar"


def test_ev_power_normalization():
    # If input is kW (< 1000)
    assert normalize_power_to_watts(150.0) == 150000.0
    assert normalize_power_to_watts("150 kW") == 150000.0

    # If input is Watts (>= 1000)
    assert normalize_power_to_watts(150000) == 150000.0
    assert normalize_power_to_watts("150000 W") == 150000.0


def test_ev_road_tax_calculation_official_rates():
    # 1. EV Motorcycle
    assert calculate_road_tax(7.5, "EVMotorcycle") == 2.00
    assert calculate_road_tax(10.0, "EVMotorcycle") == 9.00
    assert calculate_road_tax(12.5, "EVMotorcycle") == 12.00
    assert calculate_road_tax(25.0, "EVMotorcycle") == 30.00
    assert calculate_road_tax(40.0, "EVMotorcycle") == 40.00
    assert calculate_road_tax(50.0, "EVMotorcycle") == 42.00

    # 2. EV Saloon Car (Official 2026 JPJ Schedule)
    assert calculate_road_tax(50.0, "EVSaloonCar") == 20.00
    assert calculate_road_tax(60.0, "EVSaloonCar") == 30.00
    assert calculate_road_tax(70.0, "EVSaloonCar") == 40.00
    assert calculate_road_tax(80.0, "EVSaloonCar") == 50.00
    assert calculate_road_tax(100.0, "EVSaloonCar") == 70.00
    assert calculate_road_tax(150.0, "EVSaloonCar") == 160.00
    assert calculate_road_tax(200.0, "EVSaloonCar") == 260.00
    assert calculate_road_tax(230.0, "EVSaloonCar") == 335.00

    # 3. EV Non-Saloon Car (Shares same schedule as Saloon under 2026 JPJ rates)
    assert calculate_road_tax(50.0, "EVNonSaloonCar") == 20.00
    assert calculate_road_tax(150.0, "EVNonSaloonCar") == 160.00  # BYD Atto 3
    assert calculate_road_tax(220.0, "EVNonSaloonCar") == 305.00  # Tesla Model Y RWD
    assert calculate_road_tax(378.0, "EVNonSaloonCar") == 915.00  # Tesla Model Y Long Range

    # 4. EV rates are 100% identical for Individual and Company
    rt_ind = calculate_road_tax(220.0, "EVNonSaloonCar", owner_type="Individual")
    rt_com = calculate_road_tax(220.0, "EVNonSaloonCar", owner_type="Company")
    assert rt_ind == rt_com == 305.00

    # 5. Watts vs kW inputs give the exact same result
    assert calculate_road_tax(150.0, "EVSaloonCar") == calculate_road_tax(150000, "EVSaloonCar")
    assert calculate_road_tax(220.0, "EVNonSaloonCar") == calculate_road_tax(220000, "EVNonSaloonCar")

    # 6. Regional discounts (Sabah/Sarawak: 50%, Labuan: 50% above 100kW)
    assert calculate_road_tax(220.0, "EVNonSaloonCar", jurisdiction="Sabah") == 152.50
    assert calculate_road_tax(220.0, "EVNonSaloonCar", jurisdiction="Labuan") == 152.50


def test_template_renderer_engine_capacity_formatting():
    from app.rendering.template_renderer import render_quotation_html

    # Case 1: ICE vehicle
    ice_fields = {
        "car_brand": {"value": "PERODUA"},
        "car_model": {"value": "ALZA 1500 EZI"},
        "engine_cc": {"value": "1495.0 CC"},
        "vehicle_type": {"value": "CompanyCar"},
    }
    html_ice = render_quotation_html(ice_fields)
    assert "Engine Capacity" in html_ice and "发动机排量" in html_ice
    assert "1495 cc" in html_ice

    # Case 2: EV vehicle with kW input
    ev_fields = {
        "car_brand": {"value": "BYD"},
        "car_model": {"value": "ATTO 3"},
        "engine_cc": {"value": "150 kW"},
        "vehicle_type": {"value": "EVNonSaloonCar"},
    }
    html_ev = render_quotation_html(ev_fields)
    assert "Engine Capacity" in html_ev and "发动机排量" in html_ev
    assert "150 kW" in html_ev

    # Case 3: EV vehicle with Watts input (>= 1000)
    ev_watts_fields = {
        "car_brand": {"value": "TESLA"},
        "car_model": {"value": "MODEL 3"},
        "engine_cc": {"value": "150000"},
        "vehicle_type": {"value": "EVSaloonCar"},
    }
    html_ev_watts = render_quotation_html(ev_watts_fields)
    assert "150000 W" in html_ev_watts


def test_ev_dummy_cc_rejected_and_passenger_ev_min_kw_enforced():
    from decimal import Decimal
    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

    # Legacy insurer dummy 'Cubic Capacity: 9400' on an EV must NEVER convert to 9.4 kW
    assert (
        VehicleCapacityParser.parse(
            "9400",
            vehicle_type="EVSaloonCar",
            explicit_unit="CC",
            allow_bare_number=True,
            is_ev=True,
        )
        is None
    )
    assert VehicleCapacityParser.parse("9400 CC", vehicle_type="EVSaloonCar", is_ev=True) is None
    assert VehicleCapacityParser.parse("9400", vehicle_type="EVSaloonCar", allow_bare_number=True, is_ev=True) is None
    assert VehicleCapacityParser.parse("9.4 kW", vehicle_type="EVSaloonCar", is_ev=True) is None

    # Valid passenger EV output (Tesla Model 3 Performance = 461000 W / 461 kW)
    parsed_w = VehicleCapacityParser.parse("461000 W", vehicle_type="EVSaloonCar", is_ev=True)
    assert parsed_w is not None
    assert parsed_w.format_canonical() == "461000 W"
    assert parsed_w.to_ev_kw() == Decimal("461.00")

    # Electric Motorcycle below 25 kW remains valid
    parsed_moto = VehicleCapacityParser.parse("7.5 kW", vehicle_type="EVMotorcycle", is_ev=True)
    assert parsed_moto is not None
    assert parsed_moto.format_canonical() == "7.5 kW"

    # Plausibility check helper
    assert VehicleCapacityParser.is_plausible_for_vehicle("9.4 kW", vehicle_type="EVSaloonCar") is False
    assert VehicleCapacityParser.is_plausible_for_vehicle("461 kW", vehicle_type="EVSaloonCar") is True
    assert VehicleCapacityParser.is_plausible_for_vehicle("7.5 kW", vehicle_type="EVMotorcycle") is True
    assert VehicleCapacityParser.is_plausible_for_vehicle("2362 CC", vehicle_type="NonSaloonCar") is True


def test_self_healing_canonical_identity_does_not_overwrite_valid_ev_kw():
    from types import SimpleNamespace
    from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields

    poisoned_tv = SimpleNamespace(
        vehicle_no="ANY368",
        car_brand="TESLA",
        car_model="Tesla Model 3 Performance",
        vehicle_type="EVSaloonCar",
        ownership_type="Private",
        manufacture_year=2025,
        engine_cc="9.4 kW",
        engine_no="LRW3F7ET6SC548056",
        chassis_no="LRW3F7ET6SC548056",
        powertrain="EV",
    )
    fields = {
        "vehicle_no": {"value": "ANY368", "status": "ready"},
        "vehicle_type": {"value": "EVSaloonCar", "status": "ready"},
        "engine_cc": {"value": "461000 W", "status": "ready"},
    }
    synced = apply_canonical_ledger_identity_to_fields(
        fields,
        tenure=None,
        tv=poisoned_tv,
        cust=None,
        overwrite_existing=True,
    )
    assert synced["engine_cc"]["value"] == "461000 W"


def test_ev_road_tax_db_parity_and_stale_rule_cleanup():
    from decimal import Decimal
    from datetime import date
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.models.tables import Base, RoadTaxRule
    from app.services.road_tax_engine import _eval_formula, calculate_road_tax as engine_calculate_road_tax
    from app.services.road_tax_service import seed_standard_road_tax_rules

    # _eval_formula supports ceil() safely without eval()
    assert _eval_formula("20 + (ceil((cc - 50000) / 10000) * 10)", 70000) == Decimal("40")

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        # Insert a stale overlapping pre-2026 EV rule (min_cc=125001) alongside canonical 2026 rules
        seed_standard_road_tax_rules(db)
        db.add(
            RoadTaxRule(
                vehicle_type="EVNonSaloonCar",
                owner_type="Individual",
                jurisdiction="West Malaysia",
                min_cc=125001,
                max_cc=150000,
                base_rate=Decimal("463.00"),
                formula="463 + ((cc - 125000) / 50 * 0.88)",
                source="Legacy Pre-2026",
                effective_from=date(2024, 1, 1),
                status="active",
            )
        )
        db.commit()

        # Unit parity: "220 kW" vs "220000 W" with db=db must both return RM 305.00 (never RM 20.00!)
        assert engine_calculate_road_tax("220 kW", "EVNonSaloonCar", db=db) == Decimal("305.00")
        assert engine_calculate_road_tax("220000 W", "EVNonSaloonCar", db=db) == Decimal("305.00")

        # Tesla Model 3 Performance 461 kW / 461000 W -> RM 1,640.00
        assert engine_calculate_road_tax("461 kW", "EVSaloonCar", db=db) == Decimal("1640.00")
        assert engine_calculate_road_tax("461000 W", "EVSaloonCar", db=db) == Decimal("1640.00")

        # East Malaysia 50% discount with db=db
        assert engine_calculate_road_tax("220 kW", "EVNonSaloonCar", jurisdiction="Sabah", db=db) == Decimal("152.50")

        # Re-seeding deactivates stale pre-2026 overlapping rows
        seed_standard_road_tax_rules(db)
        stale = db.scalar(
            select(RoadTaxRule).where(
                RoadTaxRule.vehicle_type == "EVNonSaloonCar",
                RoadTaxRule.min_cc == 125001,
                RoadTaxRule.jurisdiction == "West Malaysia",
                RoadTaxRule.owner_type == "Individual",
            )
        )
        assert stale is not None and stale.status == "inactive"


def test_covernote_seal_and_zero_session_comparison_road_tax_fallback():
    from datetime import datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models.tables import (
        Base,
        Batch,
        CustomerAccount,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TrackedVehicle,
        UploadedFile,
        User,
        new_id,
    )
    from app.services.insurance_tenure_service import (
        create_next_year_renewal_tenure,
        seal_tenure_with_covernote,
    )
    from app.services.marketing_comparison_service import get_marketing_comparison, read_marketing_comparison

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        u_id = new_id()
        db.add(User(id=u_id, email="staff@example.com", password_hash="x", name="Staff", role="staff"))
        b_id = new_id()
        db.add(Batch(id=b_id, owner_id=u_id, name="Test Batch"))
        c_id = new_id()
        db.add(CustomerAccount(id=c_id, canonical_name="HOW SIEW CHEN", id_number="800101015555"))

        # 1. Private NonSaloonCar (Toyota Vellfire 2362 CC) whose parent tenure starts with road_tax = 0.00
        tv_id = new_id()
        tv = TrackedVehicle(
            id=tv_id,
            vehicle_no="JRM8686",
            car_brand="Toyota",
            car_model="Toyota Vellfire",
            engine_cc="2362 CC",
            vehicle_type="NonSaloonCar",
            ownership_type="Private",
            customer_id=c_id,
        )
        db.add(tv)
        parent_t = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=tv_id,
            vehicle_no="JRM8686",
            customer_id=c_id,
            customer_name="HOW SIEW CHEN",
            coverage_start_date=datetime(2025, 6, 23, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 6, 22, tzinfo=timezone.utc),
            expiry_month="2026-06",
            road_tax=Decimal("0.00"),
            include_road_tax=True,
            include_runner_fee=True,
            created_by_id=u_id,
        )
        db.add(parent_t)
        uf_id, d_id, s_id = new_id(), new_id(), new_id()
        db.add(
            UploadedFile(
                id=uf_id,
                batch_id=b_id,
                owner_id=u_id,
                original_filename="cn.pdf",
                content_type="application/pdf",
                storage_path="cn.pdf",
            )
        )
        db.add(
            QuotationDraft(
                id=d_id,
                uploaded_file_id=uf_id,
                owner_id=u_id,
                fields={
                    "vehicle_no": {"value": "JRM8686"},
                    "engine_cc": {"value": "2362 CC"},
                    "vehicle_type": {"value": "NonSaloonCar"},
                    "total_amount": {"value": "2500.00"},
                },
            )
        )
        cn_sess = SessionModel(
            id=s_id,
            owner_id=u_id,
            uploaded_file_id=uf_id,
            draft_id=d_id,
            tenure_id=parent_t.id,
            document_type="covernote",
        )
        db.add(cn_sess)
        db.flush()

        child_t = seal_tenure_with_covernote(
            db=db,
            tenure=parent_t,
            session=cn_sess,
            user_id=u_id,
            parsed_start=datetime(2025, 6, 23, tzinfo=timezone.utc),
            parsed_end=datetime(2026, 6, 22, tzinfo=timezone.utc),
            policy_number="AME0099774",
        )
        db.commit()

        assert parent_t.road_tax == Decimal("729.60")
        assert child_t is not None
        assert child_t.road_tax == Decimal("729.60")

        # 2. Simulate an existing 0-session renewal tenure stuck at road_tax = 0.00
        child_t.road_tax = Decimal("0.00")
        db.commit()

        ro_payload = read_marketing_comparison(db, child_t.id)
        assert ro_payload["tenure"]["road_tax"] == Decimal("729.60")
        db.refresh(child_t)
        assert child_t.road_tax == Decimal("0.00")  # HTTP GET path remains strictly read-only

        rw_payload = get_marketing_comparison(db, child_t.id, allow_commit=True)
        assert rw_payload["tenure"]["road_tax"] == Decimal("729.60")
        db.refresh(child_t)
        assert child_t.road_tax == Decimal("729.60")

        # 3. Commercial heavy vehicle (Lorry 3000 KG) continues to default road_tax = 0.00 / excluded
        lorry_tv_id = new_id()
        db.add(
            TrackedVehicle(
                id=lorry_tv_id,
                vehicle_no="JRB3583",
                car_brand="HINO",
                car_model="Hino WU 302R",
                engine_cc="3000 KG",
                vehicle_type="Lorry",
                ownership_type="Company",
                customer_id=c_id,
            )
        )
        lorry_t = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=lorry_tv_id,
            vehicle_no="JRB3583",
            customer_id=c_id,
            customer_name="HOW SIEW CHEN",
            coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            expiry_month="2026-12",
            status="hit",
            stage="Close - Win",
            road_tax=Decimal("0.00"),
            include_road_tax=False,
            include_runner_fee=False,
            created_by_id=u_id,
        )
        db.add(lorry_t)
        db.commit()

        next_lorry_t = create_next_year_renewal_tenure(db, lorry_t, user_id=u_id)
        db.commit()
        assert next_lorry_t is not None
        assert next_lorry_t.road_tax == Decimal("0.00")
        assert next_lorry_t.include_road_tax is False

        lorry_payload = get_marketing_comparison(db, next_lorry_t.id, allow_commit=True)
        assert lorry_payload["tenure"]["road_tax"] == Decimal("0.00")
        assert lorry_payload["tenure"]["include_road_tax"] is False


def test_powertrain_ssot_prevents_exora_colorado_ev_misclassification():
    from decimal import Decimal
    from app.domain.motor.vehicle_powertrain import (
        is_ev_powertrain_for_road_tax,
        resolve_authoritative_powertrain,
    )
    from app.extraction.entity_classifier import classify_vehicle_ev_status
    from app.services.road_tax_engine import calculate_road_tax as engine_calculate_road_tax
    from app.services.vehicle_catalog_service import infer_vehicle_cc_and_type

    # Explicit CC overrides any substring similarity ("ora" inside Exora / Colorado)
    assert classify_vehicle_ev_status("PROTON", "EXORA BOLD 1.6T", "1597 CC") == (False, None)
    assert classify_vehicle_ev_status("CHEVROLET", "COLORADO 2.8", "2776 CC") == (False, None)
    assert infer_vehicle_cc_and_type("PROTON EXORA 1.6 1597 CC")[1] != "EVNonSaloonCar"
    assert infer_vehicle_cc_and_type("CHEVROLET COLORADO 2.8 2776 CC")[1] != "EVNonSaloonCar"

    exora_pt, _ = resolve_authoritative_powertrain(
        capacity_str="1597 CC",
        vehicle_type="NonSaloonCar",
        car_brand="PROTON",
        car_model="EXORA",
    )
    assert exora_pt == "ICE"
    assert is_ev_powertrain_for_road_tax(exora_pt, "1597 CC", "NonSaloonCar") is False

    colorado_pt, _ = resolve_authoritative_powertrain(
        capacity_str="2776 CC",
        vehicle_type="NonSaloonCar",
        car_brand="CHEVROLET",
        car_model="COLORADO",
    )
    assert colorado_pt == "ICE"
    assert is_ev_powertrain_for_road_tax(colorado_pt, "2776 CC", "NonSaloonCar") is False

    # Road tax outputs for Exora (1597 CC) and Colorado (2776 CC) are ICE, never EV kW tariffs
    assert engine_calculate_road_tax("1597 CC", "NonSaloonCar", db=None) == Decimal("120.00")
    assert engine_calculate_road_tax("2776 CC", "NonSaloonCar", db=None) == Decimal("1281.60")

    # Guardrail 1: explicit CC unit on an EV-labelled row refuses EV kW slab and falls back to ICE
    assert engine_calculate_road_tax("1597 CC", "EVSaloonCar", db=None) == Decimal("90.00")

    # Guardrail 2: weight token (KG/TON) always routes to JPJ commercial rates (even if mislabelled 'Car'),
    # never falling through to passenger CC or EV kW slabs.
    assert engine_calculate_road_tax("12000 KG", "Car", db=None) == Decimal("720.00")
    assert engine_calculate_road_tax("3500 KG", "Lorry", db=None) == Decimal("480.00")
    assert engine_calculate_road_tax("12000 KG", "Lorry", db=None) == Decimal("720.00")
    assert engine_calculate_road_tax("12000 KG", "EVCommercial", db=None) == Decimal("0.00")

    # Guardrail 3: absurd passenger EV kW (> 1000 kW) returns 0.00 instead of RM 38,095+
    assert engine_calculate_road_tax("1597 kW", "EVSaloonCar", db=None) == Decimal("0.00")


def test_unknown_ev_grounding_promotes_and_caches_permanently():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.extraction.vehicle_grounding_service import resolve_vehicle_level2_grounding
    from app.models.tables import Base, VehicleModel

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    search_calls = 0

    def _fake_search(*, query_prompt: str, response_schema: dict):
        nonlocal search_calls
        search_calls += 1
        assert "INNOSON" in query_prompt.upper()
        return {
            "powertrain": "EV",
            "vehicle_category": "SUV",
            "malaysian_tariff_class": "Private Car",
            "confidence": 0.95,
            "citations": ["https://example.invalid/innoson-volt-x"],
            "reasoning": "Mocked Google Search confirms electric SUV",
        }

    with Session(engine) as db:
        first = resolve_vehicle_level2_grounding(
            db=db,
            car_brand="INNOSON",
            car_model="VOLT-X",
            engine_cc=None,
            search_fn=_fake_search,
        )
        assert search_calls == 1
        assert first is not None
        assert first.get("powertrain") == "EV"
        assert first.get("vehicle_type") == "EVNonSaloonCar"

        cached_row = db.scalar(select(VehicleModel))
        assert cached_row is not None
        assert (cached_row.grounding_meta or {}).get("vehicle_type") == "EVNonSaloonCar"
        assert (cached_row.grounding_meta or {}).get("powertrain") == "EV"

        # Second call hits DB cache with 0 search calls
        second = resolve_vehicle_level2_grounding(
            db=db,
            car_brand="INNOSON",
            car_model="VOLT-X",
            engine_cc=None,
            search_fn=_fake_search,
        )
        assert search_calls == 1
        assert second is not None
        assert second.get("vehicle_type") == "EVNonSaloonCar"
        assert second.get("source") == "vehicle_model_cache"


