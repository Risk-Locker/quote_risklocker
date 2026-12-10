"""Hermetic tests for Betterment Waiver Rule Engine.

Covers:
1. Condition 1: 0 to 5 years (YOM + 4 > Quote Year) -> Waiver = YES -> 'Yes'
2. Condition 2.1: QBE Comprehensive Private Car (YOM + 9 > Current Year) -> Waiver = YES
3. Condition 2.2: Insurers without peril -> Waiver = NO -> 'No' (5-10 yrs) or 'Not Applicable' (>10 yrs)
4. Condition 2.2: Tune, Sompo, AmAssurance, Etiqa with peril (<= 10 yrs)
5. Condition 2.2: Lonpac, STMB with peril (<= 10 yrs)
6. Peril detector check_has_betterment_peril
7. TPO / TPFT / MMIP / >10 yrs / Motorcycle / Lorry 'Not Applicable', zero-percentage display, ranking, WhatsApp, and DB patch persistence
"""

from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routers.comparison import UpdateComparisonEntryPatch, patch_comparison_entry
from app.domain.motor.winner_ranking_rules import (
    _entry_strengths,
    build_underwriter_ranking_explanation,
    evaluate_logical_value_rerank,
)
from app.models.enums import AccountStatus, Role
from app.models.tables import (
    Base,
    CustomerAccount,
    InsuranceTenure,
    TenureComparisonEntry,
    TrackedVehicle,
    User,
    new_id,
)
from app.services.marketing_comparison.ncd_evaluator import (
    format_betterment_waiver_display,
    normalize_betterment_display,
    rank_comparison_entries,
)
from app.services.marketing_comparison.whatsapp_formatter import format_whatsapp_teaser_from_data
from app.services.marketing_comparison_service import (
    evaluate_betterment_rules,
    get_standard_betterment_rate,
    check_has_betterment_peril,
)


def test_condition_1_zero_to_five_years():
    """If YEAR OF MAKE + 4 > Quotation Year, then BETTERMENT WAIVER = YES (0% co-payment)."""
    # 2023 YOM, Quote Year 2026 -> 2023 + 4 = 2027 > 2026 -> YES
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=2023,
        quote_year=2026,
        company_name="Allianz",
        has_betterment_peril=False,
    )
    assert has_waiver is True
    assert rate is None
    assert display == "Yes"

    # 2024 YOM, Quote Year 2026 -> 2024 + 4 = 2028 > 2026 -> YES
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=2024,
        quote_year=2026,
        company_name="Etiqa",
        has_betterment_peril=False,
    )
    assert has_waiver is True
    assert rate is None
    assert display == "Yes"


def test_condition_1_older_cars_fall_through():
    """If YEAR OF MAKE + 4 <= Quotation Year, evaluates Condition 2."""
    # 2021 YOM, Quote Year 2026 -> 5 completed years -> tariff scale applies
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=2021,
        quote_year=2026,
        company_name="Allianz",
        has_betterment_peril=False,
    )
    assert has_waiver is False
    assert rate is None
    assert display == "No"


def test_condition_2_1_qbe_ten_year_rule():
    """QBE Comprehensive Private Car: if YOM + 9 > Current Year -> Waiver = YES, else NO."""
    curr_y = datetime.now().year
    # YOM 2018 in 2026 -> 2018 + 9 = 2027 > 2026 -> YES (no peril needed)
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=curr_y - 8,
        quote_year=curr_y,
        company_name="QBE Comprehensive Private Car",
        has_betterment_peril=False,
    )
    assert has_waiver is True
    assert rate is None
    assert display == "Yes"

    # YOM curr_y - 11 (> 10 yrs) -> Not Applicable
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=curr_y - 11,
        quote_year=curr_y,
        company_name="QBE Insurance (Malaysia) Berhad",
        has_betterment_peril=False,
    )
    assert has_waiver is False
    assert rate is None
    assert display == "Not Applicable"


def test_condition_2_2_other_insurers_without_peril():
    """If not QBE and NO betterment perils added -> Waiver = NO (tariff scale)."""
    curr_y = datetime.now().year
    # Etiqa YOM curr_y - 7, 7y vehicle, no peril -> Waiver = NO (25%)
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=curr_y - 7,
        quote_year=curr_y,
        company_name="Etiqa General Insurance",
        has_betterment_peril=False,
    )
    assert has_waiver is False
    assert rate is None
    assert display == "No"

    # Berjaya Sompo YOM curr_y - 8, 8y vehicle, no peril -> Waiver = NO
    has_waiver, rate, display = evaluate_betterment_rules(
        yom=curr_y - 8,
        quote_year=curr_y,
        company_name="Berjaya Sompo",
        has_betterment_peril=False,
    )
    assert has_waiver is False
    assert rate is None
    assert display == "No"


def test_condition_2_2_tune_sompo_amassurance_etiqa_with_peril():
    """For (TUNE, SOMPO, AMASSURANCE, ETIQA): universal 10-year inclusive cap when peril added."""
    curr_y = datetime.now().year
    for company in ["Tune Insurance", "Berjaya Sompo Insurance", "AmAssurance Berhad", "Etiqa Auto360"]:
        # Completed age 9 (<= 10) -> Yes (0%)
        has_waiver, rate, display = evaluate_betterment_rules(
            yom=curr_y - 9,
            quote_year=curr_y,
            company_name=company,
            has_betterment_peril=True,
        )
        assert has_waiver is True, f"Failed for {company}"
        assert rate is None, f"Failed for {company}"
        assert display == "Yes", f"Failed for {company}"

        # Completed age 10 (inclusive <= 10) -> Yes
        has_waiver, rate, display = evaluate_betterment_rules(
            yom=curr_y - 10,
            quote_year=curr_y,
            company_name=company,
            has_betterment_peril=True,
        )
        assert has_waiver is True, f"Failed for {company}"
        assert rate is None, f"Failed for {company}"
        assert display == "Yes", f"Failed for {company}"

        # Completed age 11 (> 10, 11th year) -> Not Applicable
        has_waiver, rate, display = evaluate_betterment_rules(
            yom=curr_y - 11,
            quote_year=curr_y,
            company_name=company,
            has_betterment_peril=True,
        )
        assert has_waiver is False, f"Failed for {company}"
        assert rate is None, f"Failed for {company}"
        assert display == "Not Applicable", f"Failed for {company}"


def test_condition_2_2_lonpac_stmb_with_peril():
    """For (LONPAC, STMB): inclusive 10-year cap when peril added."""
    curr_y = datetime.now().year
    for company in ["Lonpac Insurance", "Syarikat Takaful Malaysia Berhad (STMB)"]:
        # Completed age 8 (<= 10) -> Yes
        has_waiver, rate, display = evaluate_betterment_rules(
            yom=curr_y - 8,
            quote_year=curr_y,
            company_name=company,
            has_betterment_peril=True,
        )
        assert has_waiver is True, f"Failed for {company}"
        assert rate is None, f"Failed for {company}"
        assert display == "Yes", f"Failed for {company}"

        # Completed age 10 (inclusive <= 10) -> Yes
        has_waiver, rate, display = evaluate_betterment_rules(
            yom=curr_y - 10,
            quote_year=curr_y,
            company_name=company,
            has_betterment_peril=True,
        )
        assert has_waiver is True, f"Failed for {company}"
        assert rate is None, f"Failed for {company}"
        assert display == "Yes", f"Failed for {company}"

        # Completed age 11 (> 10, 11th year) -> Not Applicable
        has_waiver, rate, display = evaluate_betterment_rules(
            yom=curr_y - 11,
            quote_year=curr_y,
            company_name=company,
            has_betterment_peril=True,
        )
        assert has_waiver is False, f"Failed for {company}"
        assert rate is None, f"Failed for {company}"
        assert display == "Not Applicable", f"Failed for {company}"


def test_check_has_betterment_peril():
    """Tests peril keyword detection across structured benefits and OCR text."""
    # Matches in structured fields
    assert check_has_betterment_peril(f={"benefit_name": "Waiver of Betterment"}) is True
    assert check_has_betterment_peril(f={"peril": "car spare parts waiver of betterment"}) is True
    assert check_has_betterment_peril(combined_text="Waiver of betterment contribution") is True
    assert check_has_betterment_peril(combined_text="Endorsement 111: Betterment Waiver Included") is True

    # Explicit flag
    assert check_has_betterment_peril(raw_w="Yes") is True
    assert check_has_betterment_peril(raw_w=True) is True
    assert check_has_betterment_peril(raw_w="No") is False

    # Negative case
    assert check_has_betterment_peril(f={"title": "Windscreen Coverage", "cost": "150.0"}) is False
    assert check_has_betterment_peril(combined_text="Standard comprehensive coverage with towing 200km") is False


def test_evaluate_betterment_rules_tpo_and_tpft_return_bare_no():
    for cov in ("Third Party", "TPO", "Third Party Only", "Third Party Fire & Theft", "TPFT", "Comprehensive Lite (TPFT)"):
        assert evaluate_betterment_rules(
            yom=2024,
            quote_year=2026,
            company_name="Etiqa",
            has_betterment_peril=True,
            coverage_type=cov,
        ) == (False, None, "Not Applicable")

    assert evaluate_betterment_rules(
        yom=2024, quote_year=2026, company_name="MMIP", has_betterment_peril=False, coverage_type="Comprehensive"
    ) == (False, None, "Not Applicable")

    # 30-year Comprehensive car (> 10 yrs) -> Not Applicable
    assert evaluate_betterment_rules(
        yom=1996, quote_year=2026, company_name="Etiqa", has_betterment_peril=True, coverage_type="Comprehensive"
    ) == (False, None, "Not Applicable")


def test_normalize_and_format_betterment_display():
    assert format_betterment_waiver_display(True, 0.0) == "Yes"
    assert format_betterment_waiver_display(False, None) == "No"
    assert format_betterment_waiver_display(False, 30.0) == "No"
    assert format_betterment_waiver_display(False, None, not_applicable=True) == "Not Applicable"
    assert normalize_betterment_display("No (0%)", True, 0.0) == "Yes"
    assert normalize_betterment_display("Yes (0%)", True, 0.0) == "Yes"
    assert normalize_betterment_display("Yes (30%)", False, 30.0) == "No"
    assert normalize_betterment_display("No (30%)", False, 30.0) == "No"
    assert normalize_betterment_display("N/A (Third Party)", False, 0.0) == "Not Applicable"
    assert normalize_betterment_display("Not Applicable", False, None) == "Not Applicable"
    assert normalize_betterment_display("No", False, None) == "No"
    assert normalize_betterment_display(None, False, None) == "No"


def test_ranking_does_not_reward_bare_no_as_waiver():
    waived = SimpleNamespace(
        id="e-waived",
        company_name="QBE",
        total_payable=1200.0,
        excess=0.0,
        agreed_value=False,
        valuation_type="market_value",
        towing_km="RM 500",
        towing_limit="RM 500",
        special_perils="",
        waiver_betterment=True,
        betterment_rate=0.0,
        betterment_display="Yes (0%)",
        manual_rank=None,
        is_hidden=False,
        rank=1,
        notes="",
        is_recommended=False,
    )
    bare_no = SimpleNamespace(
        id="e-no",
        company_name="MMIP",
        total_payable=1200.0,
        excess=0.0,
        agreed_value=False,
        valuation_type="market_value",
        towing_km="No towing",
        towing_limit="No towing",
        special_perils="",
        waiver_betterment=False,
        betterment_rate=None,
        betterment_display="No",
        manual_rank=None,
        is_hidden=False,
        rank=2,
        notes="",
        is_recommended=False,
    )

    assert "Betterment Waiver" in _entry_strengths(waived)
    assert "Betterment Waiver" not in _entry_strengths(bare_no)
    assert "Betterment Waiver" not in build_underwriter_ranking_explanation(
        bare_no,
        [bare_no, waived],
        2,
        prev_policy={"insurance_premium": 1300.0, "total_payable": 1300.0, "waiver_betterment": False},
    )

    ranked = rank_comparison_entries([bare_no, waived], auto_recommend_rank1=False)
    assert ranked[0].id == "e-waived"
    assert ranked[0].rank == 1
    assert ranked[1].id == "e-no"
    assert ranked[1].rank == 2

    reranked = evaluate_logical_value_rerank([bare_no, waived])
    assert reranked[0].id == "e-waived"


def test_whatsapp_teaser_uses_betterment_waiver_and_display():
    msg = format_whatsapp_teaser_from_data(
        {
            "tenure": {
                "vehicle_no": "VAA1234",
                "customer_name": "Ali",
                "vehicle_model": "Proton Saga",
                "engine_cc": "1332 cc",
                "coverage_period_formatted": "01/01/2026 - 31/12/2026",
                "ncd_percentage": 55.0,
                "fixed_costs_total": 70.0,
            },
            "entries": [
                {
                    "company_name": "Etiqa",
                    "sum_insured": 30000.0,
                    "agreed_value": True,
                    "motor_premium": 900.0,
                    "total_payable": 970.0,
                    "towing_limit": "200 km",
                    "waiver_betterment": False,
                    "betterment_display": "No (30%)",
                    "excess": 0.0,
                    "is_recommended": True,
                }
            ],
        }
    )
    assert "Betterment Waiver: No (30%)" in msg
    assert "Waiver of Betterment:" not in msg


def test_patch_comparison_entry_betterment_modes_persist():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    uid = new_id()
    cid = new_id()
    vid = new_id()
    tid = new_id()
    eid = new_id()

    with SessionLocal() as db:
        user = User(
            id=uid,
            email="staff@example.com",
            name="Staff",
            password_hash="x",
            role=Role.STAFF.value,
            status=AccountStatus.ACTIVE.value,
        )
        cust = CustomerAccount(id=cid, canonical_name="Ali", id_number="900101-10-1234")
        veh = TrackedVehicle(id=vid, vehicle_no="VAA1234", manufacture_year=2018, customer_id=cid)
        tenure = InsuranceTenure(
            id=tid,
            tracked_vehicle_id=vid,
            customer_id=cid,
            customer_name="Ali",
            vehicle_no="VAA1234",
            coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            expiry_month="2026-12",
        )
        entry = TenureComparisonEntry(
            id=eid,
            tenure_id=tid,
            company_name="Etiqa",
            sum_insured=30000.0,
            motor_premium=900.0,
            total_payable=900.0,
            waiver_betterment=False,
            betterment_rate=30.0,
            betterment_display="No (30%)",
            manual_overrides=[],
        )
        db.add_all([user, cust, veh, tenure, entry])
        db.commit()

        res_no = patch_comparison_entry(
            tid, eid, UpdateComparisonEntryPatch(betterment_mode="no"), db=db, user=user
        )
        assert res_no["waiver_betterment"] is False
        assert res_no["betterment_rate"] is None
        assert res_no["betterment_display"] == "No"
        assert res_no["betterment_is_auto"] is False

        res_copay = patch_comparison_entry(
            tid,
            eid,
            UpdateComparisonEntryPatch(betterment_mode="not_applicable", waiver_betterment=False),
            db=db,
            user=user,
        )
        assert res_copay["waiver_betterment"] is False
        assert res_copay["betterment_rate"] is None
        assert res_copay["betterment_display"] == "Not Applicable"

        res_waived = patch_comparison_entry(
            tid,
            eid,
            UpdateComparisonEntryPatch(betterment_mode="waived", waiver_betterment=True),
            db=db,
            user=user,
        )
        assert res_waived["waiver_betterment"] is True
        assert res_waived["betterment_rate"] is None
        assert res_waived["betterment_display"] == "Yes"

        res_auto = patch_comparison_entry(
            tid, eid, UpdateComparisonEntryPatch(betterment_mode="auto"), db=db, user=user
        )
        assert res_auto["betterment_is_auto"] is True

    with SessionLocal() as fresh_db:
        persisted = fresh_db.get(TenureComparisonEntry, eid)
        assert persisted is not None
        assert persisted.betterment_display == "No"
        assert persisted.betterment_rate is None
        assert persisted.waiver_betterment is False


def test_strict_4_rule_betterment_box1_box2_hidden_and_company_car():
    """Verify strict Box 1 / Box 2 checked / Box 2 unchecked / Hidden placement and CompanyCar inclusion."""
    from app.domain.betterment_engine import resolve_draft_betterment_policy_context
    from app.models.tables import (
        BenefitConcept,
        DraftBenefitSelection,
        InsuranceCompany,
        QuotationDraft,
        Session as SessionModel,
    )
    from app.rendering.render_context import resolve_benefit_cards
    from app.services.workspace_patch_service import _apply_select_catalog_offering

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    with SessionLocal() as db:
        user = User(
            id=new_id(),
            email="bet@example.com",
            name="Tester",
            password_hash="x",
            role=Role.STAFF.value,
            status=AccountStatus.ACTIVE.value,
        )
        etiqa = InsuranceCompany(id=new_id(), name="Etiqa", slug="etiqa")
        qbe = InsuranceCompany(id=new_id(), name="QBE", slug="qbe")
        bet_concept = BenefitConcept(
            id=new_id(),
            concept_key="betterment-protection",
            label="Waiver of Betterment",
            description="Waives betterment deduction on new replacement parts.",
            sort_order=40,
            status="active",
        )
        db.add_all([user, etiqa, qbe, bet_concept])
        db.commit()

        def _make_draft(comp, yom: int, *, vtype: str = "Car", ctype: str = "Private") -> QuotationDraft:
            uf_id = new_id()
            d = QuotationDraft(
                id=new_id(),
                owner_id=user.id,
                uploaded_file_id=uf_id,
                company_id=comp.id,
                fields={
                    "insurance_company": {"value": comp.name},
                    "vehicle_year": {"value": str(yom)},
                    "cover_start_date": {"value": "2026-06-01"},
                    "coverage_type": {"value": "Comprehensive"},
                    "vehicle_type": {"value": vtype},
                    "client_type": {"value": ctype},
                },
            )
            s = SessionModel(
                id=new_id(),
                owner_id=user.id,
                uploaded_file_id=uf_id,
                draft_id=d.id,
                quotation_ref=f"RL26{new_id()[:7]}",
                detected_company=comp.name,
            )
            db.add_all([d, s])
            db.flush()
            return d

        # Rule 1: < 5 years (2024 YOM in 2026 = 2yo) -> Box 1 for any insurer (even Etiqa & CompanyCar)
        d_under5 = _make_draft(etiqa, 2024, vtype="CompanyCar", ctype="Company")
        ctx_u5 = resolve_draft_betterment_policy_context(db, d_under5, company=etiqa)
        assert ctx_u5 is not None and ctx_u5["placement"] == "box1_free"
        cards_u5 = resolve_benefit_cards(
            selections=[],
            offerings=[],
            concepts=[bet_concept],
            relations=[],
            facets=[],
            plans=[],
            betterment_policy_context=ctx_u5,
        )
        assert any(c["concept_key"] == "betterment-protection" and not c.get("is_extra") for c in cards_u5["current_benefits"])
        assert not any(c["concept_key"] == "betterment-protection" for c in cards_u5["available_addons"])

        # Rule 2a: 5-10 years (2019 YOM = 7yo), QBE -> Box 1
        d_qbe_7 = _make_draft(qbe, 2019)
        ctx_q7 = resolve_draft_betterment_policy_context(db, d_qbe_7, company=qbe)
        assert ctx_q7 is not None and ctx_q7["placement"] == "box1_free"
        cards_q7 = resolve_benefit_cards(
            selections=[],
            offerings=[],
            concepts=[bet_concept],
            relations=[],
            facets=[],
            plans=[],
            betterment_policy_context=ctx_q7,
        )
        assert any(c["concept_key"] == "betterment-protection" for c in cards_q7["current_benefits"])
        assert not any(c["concept_key"] == "betterment-protection" for c in cards_q7["available_addons"])

        # Rule 2b: 5-10 years (2019 YOM = 7yo), non-QBE (Etiqa) unbought -> Box 2 unchecked (NOT Box 1!)
        d_etiqa_7 = _make_draft(etiqa, 2019)
        ctx_e7 = resolve_draft_betterment_policy_context(db, d_etiqa_7, company=etiqa)
        assert ctx_e7 is not None and ctx_e7["placement"] == "box2_optional"
        cards_e7 = resolve_benefit_cards(
            selections=[],
            offerings=[],
            concepts=[bet_concept],
            relations=[],
            facets=[],
            plans=[],
            betterment_policy_context=ctx_e7,
        )
        assert not any(c["concept_key"] == "betterment-protection" for c in cards_e7["current_benefits"])
        assert any(c["concept_key"] == "betterment-protection" and c.get("is_addon") for c in cards_e7["available_addons"])

        # Rule 3: 5-10 years (2019 YOM), non-QBE, toggled/purchased via synthetic policy:<cid> -> Box 2 checked (is_extra/paid, NOT Box 1 FOC)
        patch_res = _apply_select_catalog_offering(
            db,
            d_etiqa_7,
            user,
            {"op": "select_catalog_offering", "offering_id": f"policy:{bet_concept.id}", "state": "current", "cost_status": "paid"},
        )
        assert patch_res.startswith("benefits.")
        sels_e7 = list(db.query(DraftBenefitSelection).filter_by(draft_id=d_etiqa_7.id).all())
        cards_e7_bought = resolve_benefit_cards(
            selections=sels_e7,
            offerings=[],
            concepts=[bet_concept],
            relations=[],
            facets=[],
            plans=[],
            betterment_policy_context=ctx_e7,
        )
        bet_bought = next(c for c in cards_e7_bought["current_benefits"] if c["concept_key"] == "betterment-protection")
        assert bet_bought["cost_status"] == "paid"
        assert bet_bought["is_extra"] is True
        assert bet_bought["is_addon"] is True

        # Rule 4: > 10 years (2014 YOM = 12yo), both QBE and Etiqa -> Hidden from BOTH Box 1 and Box 2 even if extracted/synced
        d_old_qbe = _make_draft(qbe, 2014)
        synced_sel = DraftBenefitSelection(
            id=new_id(),
            draft_id=d_old_qbe.id,
            selection_key="comparison:betterment",
            concept_id=bet_concept.id,
            item_kind="custom",
            state="current",
            cost_status="included",
            label_override="Waiver of Betterment",
            evidence_snapshot={"source": "comparison_sync"},
            selected_by=user.id,
        )
        db.add(synced_sel)
        db.flush()
        ctx_old = resolve_draft_betterment_policy_context(db, d_old_qbe, company=qbe)
        assert ctx_old is not None and ctx_old["placement"] == "hidden"
        cards_old = resolve_benefit_cards(
            selections=[synced_sel],
            offerings=[],
            concepts=[bet_concept],
            relations=[],
            facets=[],
            plans=[],
            betterment_policy_context=ctx_old,
        )
        assert not any(c["concept_key"] == "betterment-protection" for c in cards_old["current_benefits"])
        assert not any(c["concept_key"] == "betterment-protection" for c in cards_old["available_addons"])


def test_check_has_betterment_peril_ignores_disclaimer_and_negations():
    """Bare 'betterment' disclaimers or 'without waiver of betterment' must not trigger peril=True."""
    assert check_has_betterment_peril(combined_text="Parts replaced are subject to betterment scale.") is False
    assert check_has_betterment_peril(combined_text="Without waiver of betterment coverage.") is False
    assert check_has_betterment_peril(combined_text="Waiver of betterment: Not Included") is False
    assert check_has_betterment_peril(f={"waiver_of_betterment": {"value": "Not Included"}}, combined_text="Standard motor policy") is False
    assert check_has_betterment_peril(combined_text="Endorsement 113 attached") is True
    assert check_has_betterment_peril(combined_text="Endt 030 included") is True


def test_bidirectional_betterment_sync_preserves_box1_and_toggles_box2_paid():
    """Verify two-way sync between Comparison and QuotationDraft for Box 1 and Box 2 betterment."""
    from datetime import datetime, timezone
    from decimal import Decimal

    from app.domain.quote_sync_engine import sync_comparison_from_workspace
    from app.models.tables import (
        BenefitConcept,
        DraftBenefitSelection,
        InsuranceCompany,
        InsuranceTenure,
        QuotationDraft,
        Session as SessionModel,
        TenureComparisonEntry,
        TrackedVehicle,
    )
    from app.services.marketing_comparison.workspace_sync import sync_session_draft_from_comparison

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    with SessionLocal() as db:
        user = User(
            id=new_id(),
            email="syncbet@example.com",
            name="Sync Tester",
            password_hash="x",
            role=Role.STAFF.value,
            status=AccountStatus.ACTIVE.value,
        )
        etiqa = InsuranceCompany(id=new_id(), name="Etiqa", slug="etiqa")
        qbe = InsuranceCompany(id=new_id(), name="QBE", slug="qbe")
        bet_concept = BenefitConcept(
            id=new_id(),
            concept_key="betterment-protection",
            label="Waiver of Betterment",
            description="Waives betterment deduction on new replacement parts.",
            sort_order=40,
            status="active",
        )
        db.add_all([user, etiqa, qbe, bet_concept])
        db.flush()

        # Case A: 5-10yo non-QBE (Etiqa, 2019 YOM in 2026 = 7yo) Comparison <-> Draft Box 2 sync
        veh_7yo = TrackedVehicle(
            id=new_id(),
            vehicle_no="BET7001",
            car_brand="Toyota",
            car_model="Camry",
            manufacture_year=2019,
            vehicle_type="Car",
        )
        db.add(veh_7yo)
        db.flush()

        tenure_7yo = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh_7yo.id,
            vehicle_no="BET7001",
            customer_name="Sync Owner",
            coverage_start_date=datetime(2026, 6, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 5, 31, tzinfo=timezone.utc),
            expiry_month="2027-05",
        )
        db.add(tenure_7yo)
        db.flush()

        uf_etiqa = new_id()
        draft_etiqa = QuotationDraft(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uf_etiqa,
            company_id=etiqa.id,
            fields={
                "insurance_company": {"value": "Etiqa"},
                "vehicle_year": {"value": "2019"},
                "cover_start_date": {"value": "2026-06-01"},
                "coverage_type": {"value": "Comprehensive"},
                "vehicle_type": {"value": "Car"},
                "premium": {"value": "2200.00"},
            },
        )
        db.add(draft_etiqa)
        db.flush()

        sess_etiqa = SessionModel(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uf_etiqa,
            draft_id=draft_etiqa.id,
            tenure_id=tenure_7yo.id,
            tracked_vehicle_id=veh_7yo.id,
            quotation_ref="RL26SYNC01",
            detected_company="Etiqa",
        )
        db.add(sess_etiqa)
        db.flush()

        # Toggle ON from Comparison -> Draft selection becomes state='current', cost_status='paid'
        sync_session_draft_from_comparison(
            db,
            tenure_7yo,
            sess_etiqa.id,
            edited_fields=["waiver_betterment"],
            field_values={"waiver_betterment": True},
            user_id=user.id,
        )
        db.flush()
        sels_on = list(db.query(DraftBenefitSelection).filter_by(draft_id=draft_etiqa.id).all())
        bet_sel_on = next(s for s in sels_on if s.concept_id == bet_concept.id)
        assert bet_sel_on.state == "current"
        assert bet_sel_on.cost_status == "paid"

        # Toggle OFF from Comparison -> Draft selection transitions to state='available_addon'
        sync_session_draft_from_comparison(
            db,
            tenure_7yo,
            sess_etiqa.id,
            edited_fields=["waiver_betterment"],
            field_values={"waiver_betterment": False},
            user_id=user.id,
        )
        db.flush()
        db.refresh(bet_sel_on)
        assert bet_sel_on.state == "available_addon"

        # Case B: QBE 5-10yo (2019 YOM = 7yo) with NO DB betterment selection row:
        # Unrelated Workspace benefit edit must preserve ce.waiver_betterment=True & "Yes (0%)"
        uf_qbe = new_id()
        draft_qbe = QuotationDraft(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uf_qbe,
            company_id=qbe.id,
            fields={
                "insurance_company": {"value": "QBE"},
                "vehicle_year": {"value": "2019"},
                "cover_start_date": {"value": "2026-06-01"},
                "coverage_type": {"value": "Comprehensive"},
                "vehicle_type": {"value": "Car"},
                "premium": {"value": "2400.00"},
                "towing_km": {"value": "Unlimited"},
            },
        )
        db.add(draft_qbe)
        db.flush()

        sess_qbe = SessionModel(
            id=new_id(),
            owner_id=user.id,
            uploaded_file_id=uf_qbe,
            draft_id=draft_qbe.id,
            tenure_id=tenure_7yo.id,
            tracked_vehicle_id=veh_7yo.id,
            quotation_ref="RL26SYNC02",
            detected_company="QBE",
        )
        db.add(sess_qbe)
        db.flush()

        ce_qbe = TenureComparisonEntry(
            id=new_id(),
            tenure_id=tenure_7yo.id,
            session_id=sess_qbe.id,
            company_name="QBE",
            company_id=qbe.id,
            motor_premium=2400.00,
            total_payable=2420.00,
            waiver_betterment=True,
            betterment_rate=0.0,
            betterment_display="Yes (0%)",
        )
        db.add(ce_qbe)
        db.flush()

        sync_comparison_from_workspace(
            db,
            session=sess_qbe,
            tenure=tenure_7yo,
            draft=draft_qbe,
            selections=[],
            changed_paths=["fields.towing_km"],
            operation_names=["benefit_update"],
            benefit_mutation_ops={"benefit_update", "select_catalog_offering"},
            eff_rt=Decimal("0.00"),
            eff_rf=Decimal("20.00"),
        )
        db.flush()
        db.refresh(ce_qbe)
        assert ce_qbe.waiver_betterment is True
        assert ce_qbe.betterment_display == "Yes"


def test_motorcycle_lorry_and_design2_constant_wob_rules():
    """Verify Motorcycle/Lorry WOB=Not Applicable, CompanyCar stays eligible, and Design 2 WOB is percentage-free constant copy."""
    from app.domain.betterment_engine import (
        WOB_DESIGN2_DESCRIPTION,
        WOB_DESIGN2_TITLE,
        resolve_draft_betterment_policy_context,
    )
    from app.extraction.entity_classifier import is_passenger_car_category
    from app.rendering.render_context import resolve_benefit_cards
    from app.domain.motor.towing_matrix import resolve_towing_entitlement

    # 1. Motorcycle & Lorry -> WOB Not Applicable & Towing Not Included
    for vt in ("Motorcycle", "CompanyMotorcycle", "EVMotorcycle", "Lorry", "EVCommercial"):
        assert evaluate_betterment_rules(
            yom=2024,
            quote_year=2026,
            company_name="Etiqa",
            has_betterment_peril=True,
            is_comprehensive_private=is_passenger_car_category(vehicle_type=vt),
            coverage_type="Comprehensive",
        ) == (False, None, "Not Applicable")
        assert resolve_towing_entitlement("Berjaya Sompo", product_name="Comprehensive", vehicle_type=vt).formatted == "Not Included"

    # 2. CompanyCar stays eligible for Passenger Car WOB & Towing rules
    assert evaluate_betterment_rules(
        yom=2024,
        quote_year=2026,
        company_name="Etiqa",
        has_betterment_peril=False,
        is_comprehensive_private=is_passenger_car_category(vehicle_type="CompanyCar"),
        coverage_type="Comprehensive",
    ) == (True, None, "Yes")
    assert resolve_towing_entitlement("Berjaya Sompo", product_name="Comprehensive", vehicle_type="CompanyCar").formatted == "Unlimited"

    # 3. Design 2 WOB card constant title/value/description (zero %)
    etiqa_co = SimpleNamespace(id="co-etiqa", name="Etiqa", slug="etiqa", policy_rules={})
    ctx = resolve_draft_betterment_policy_context(
        None,
        SimpleNamespace(
            fields={"vehicle_year": {"value": "2024"}, "vehicle_type": {"value": "Car"}},
            coverage_type="Comprehensive",
            vehicle_type="Car",
            manufacture_year=2024,
        ),
        company=etiqa_co,
    )
    assert ctx["placement"] == "box1_free"
    assert ctx["display_value"] == ""
    assert ctx["description"] == WOB_DESIGN2_DESCRIPTION
    assert WOB_DESIGN2_TITLE == "Waiver of Betterment"
    assert "%" not in ctx["description"]

    bet_concept = SimpleNamespace(
        id="c-bet",
        concept_key="betterment-protection",
        label="Waiver of Betterment",
        short_description=WOB_DESIGN2_DESCRIPTION,
        description=WOB_DESIGN2_DESCRIPTION,
    )
    cards = resolve_benefit_cards(
        selections=[],
        offerings=[],
        concepts=[bet_concept],
        relations=[],
        facets=[],
        plans=[],
        betterment_policy_context=ctx,
    )
    wob_card = next((c for c in cards["current_benefits"] if c.get("concept_key") == "betterment-protection"), None)
    assert wob_card is not None
    assert wob_card["label"] == "Waiver of Betterment"
    assert wob_card["value"] == ""
    assert wob_card["description"] == "Replacement with brand-new original parts without paying extra from own pocket."
