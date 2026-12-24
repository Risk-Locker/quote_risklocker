"""Tests for database-driven conditional Box 1 -> Box 2 promotion and Design 2 rendering."""

from types import SimpleNamespace

from app.rendering.render_context import resolve_benefit_cards
from app.rendering.template_renderer_design2 import render_design2_html
from app.rendering.unified_addon_engine import (
    build_unified_matrix_cards,
    extract_free_coverage_items,
    format_addon_value,
)
from app.services.workspace_patch_service import _reset_conditional_targets_for_trigger


def _make_concept(cid: str, key: str, label: str, desc: str = ""):
    return SimpleNamespace(
        id=cid,
        concept_key=key,
        label=label,
        description=desc,
        status="active",
        default_asset_id=None,
        display_overrides={},
    )


def _make_offering(oid: str, cid: str, key: str, kind: str, role: str, display_value: str = "", desc: str = "", sort_order: int = 10):
    return SimpleNamespace(
        id=oid,
        concept_id=cid,
        offering_key=key,
        offering_kind=kind,
        role=role,
        label_override=None,
        description_override=desc,
        display_value=display_value,
        typed_value={"type": "custom", "display_text": display_value} if display_value else None,
        optional_price=None,
        presentation_facet_ids=[],
        status="active",
        sort_order=sort_order,
    )


def _make_selection(sid: str, cid: str, oid: str, state: str, cost_status: str = "included", display_text: str | None = None, price=None):
    return SimpleNamespace(
        id=sid,
        concept_id=cid,
        catalog_offering_id=oid,
        selection_key=f"sel:{sid}",
        item_kind="catalog",
        state=state,
        cost_status=cost_status,
        price=price,
        label_override=None,
        description_override=None,
        coverage_limit=display_text,
        typed_value_override={"type": "custom", "display_text": display_text} if display_text is not None else None,
        evidence_snapshot={},
        package_plan_id=None,
        sort_order=10,
    )


def _make_condition(
    cond_id: str,
    trig_cid: str,
    target_cid: str,
    *,
    plan_filter: str | None,
    title: str,
    value: str,
    desc: str,
    action_type: str = "promote_to_addon",
):
    return SimpleNamespace(
        id=cond_id,
        trigger_concept_id=trig_cid,
        trigger_plan_filter=plan_filter,
        target_concept_id=target_cid,
        action_type=action_type,
        replacement_title=title,
        replacement_value=value,
        replacement_description=desc,
        is_active=True,
    )


def _stmb_fixtures(motor_pa_state: str, motor_pa_plan: str | None):
    c_towing = _make_concept("c-towing", "towing", "Towing", "Standard towing")
    c_pa = _make_concept("c-pa", "motor-pa-plus", "Motor PA Plus", "Driver & passenger PA")
    o_towing = _make_offering("o-towing", "c-towing", "stmb-towing", "base", "included", "50 km", "24/7 towing up to 50 km.", 10)
    o_pa = _make_offering("o-pa", "c-pa", "stmb-motor-pa", "optional", "addon_option", "1-4", "Motor PA Plus Plans 1-4.", 20)

    sel_towing = _make_selection("s-towing", "c-towing", "o-towing", "current", "included")
    sel_pa = _make_selection(
        "s-pa",
        "c-pa",
        "o-pa",
        motor_pa_state,
        "paid" if motor_pa_state == "current" else "optional",
        display_text=motor_pa_plan,
        price={"amount": "65.00", "currency": "MYR"} if motor_pa_state == "current" else None,
    )

    conditions = [
        _make_condition("cond-1", "c-pa", "c-towing", plan_filter="Plan 1", title="Towing", value="100 km", desc="24/7 towing up to 100 km."),
        _make_condition("cond-2", "c-pa", "c-towing", plan_filter="Plan 2", title="Towing", value="200 km", desc="24/7 towing up to 200 km."),
        _make_condition("cond-3", "c-pa", "c-towing", plan_filter="Plan 3", title="Towing", value="300 km", desc="24/7 towing up to 300 km."),
        _make_condition("cond-4", "c-pa", "c-towing", plan_filter="Plan 4", title="Unlimited Towing", value="", desc="24/7 unlimited towing."),
    ]
    return resolve_benefit_cards(
        selections=[sel_towing, sel_pa],
        offerings=[o_towing, o_pa],
        concepts=[c_towing, c_pa],
        relations=[],
        facets=[],
        company_conditions=conditions,
    )


def test_unselected_trigger_keeps_towing_in_box1_and_hides_from_box2():
    res = _stmb_fixtures("available_addon", None)
    free_items = extract_free_coverage_items(res["current_benefits"], insurer_name="STMB")
    matrix = build_unified_matrix_cards(res["current_benefits"], res["available_addons"], fill_to_slots=8, insurer_name="STMB")

    assert any("50 km" in fi["title"] for fi in free_items)
    assert not any(c["id"] == "towing" for c in matrix)
    pa_card = next(c for c in matrix if c["concept_key"] == "motor-pa-plus")
    assert pa_card["is_selected"] is False
    assert pa_card["value"] == "1-4"


def test_unpicked_range_1_to_4_does_not_false_match_plan_1():
    res = _stmb_fixtures("current", "1-4")
    free_items = extract_free_coverage_items(res["current_benefits"], insurer_name="STMB")
    assert any("50 km" in fi["title"] for fi in free_items)


def test_promoted_plans_1_through_4_hide_box1_and_populate_box2():
    for plan_input, expected_title, expected_val in [
        ("1", "Towing", "100 km"),
        ("Plan 2", "Towing", "200 km"),
        ("3", "Towing", "300 km"),
        ("Plan 4", "Unlimited Towing", ""),
    ]:
        res = _stmb_fixtures("current", plan_input)
        free_items = extract_free_coverage_items(res["current_benefits"], insurer_name="STMB")
        matrix = build_unified_matrix_cards(res["current_benefits"], res["available_addons"], fill_to_slots=8, insurer_name="STMB")

        assert not any("towing" in fi["title"].lower() for fi in free_items), f"Box 1 should hide Towing for {plan_input}"
        towing_card = next(c for c in matrix if c["id"] == "towing")
        assert towing_card["is_selected"] is True
        assert towing_card["title"] == expected_title
        assert towing_card["value"] == expected_val


def test_format_addon_value_preserves_plan_numbers_and_qualified_unlimited():
    assert format_addon_value("1") == "1"
    assert format_addon_value("4") == "4"
    assert format_addon_value("1-4") == "1-4"
    assert format_addon_value("Unlimited - Plan 1") == "Unlimited - Plan 1"
    assert format_addon_value("Unlimited - Driver Plan 1") == "Unlimited - Driver Plan 1"
    assert format_addon_value("1000") == "RM 1,000.00"


def test_reset_conditional_targets_clears_temp_overrides():
    sel_towing = _make_selection("s-towing", "c-towing", "o-towing", "removed", "included", display_text="Custom Edit")
    sel_towing.label_override = "Edited Towing"
    cond = _make_condition("cond-1", "c-pa", "c-towing", plan_filter="Plan 1", title="Towing", value="100 km", desc="100 km")

    class _FakeScalarResult:
        def all(self):
            return [cond]

    class _FakeDb:
        def scalars(self, _stmt):
            return _FakeScalarResult()

    draft = SimpleNamespace(id="d1", company_id="comp1")
    # Patch _draft_selections_with_pending via monkeypatch-free inline swap
    import app.services.workspace_patch_service as wps

    orig_fn = wps._draft_selections_with_pending
    wps._draft_selections_with_pending = lambda _db, _did: [sel_towing]
    try:
        _reset_conditional_targets_for_trigger(_FakeDb(), draft, "c-pa")
    finally:
        wps._draft_selections_with_pending = orig_fn

    assert sel_towing.label_override is None
    assert sel_towing.typed_value_override is None
    assert sel_towing.state == "current"


def test_design2_renders_option_a_tick_and_larger_box2_fonts():
    res = _stmb_fixtures("current", "1")
    html = render_design2_html(
        draft_fields={"insurance_company": "TAKAFUL MALAYSIA", "vehicle_type": "Car"},
        template_config={},
        render_context={"current_benefits": res["current_benefits"], "available_addons": res["available_addons"], "fill_to_slots": 8},
    )
    assert 'width="20" height="20" viewBox="0 0 22 22"' in html
    assert "skewX(-6deg)" in html
    assert "font-size: 11.8px; font-weight: 700;" in html
    assert "font-size: 11.0px; font-weight: 700;" in html
    assert "font-size: 10.0px; font-weight: 500;" in html


def test_render_context_and_unified_engine_suppress_cost_leaked_as_coverage():
    """Legacy selections with premium leaked into typed_value_override must suppress fake Coverage while keeping Windscreen/Towing/Betterment."""
    c_llop = _make_concept("c-llop", "legal-liability-of-passengers", "Legal Liability of Passengers")
    c_pc365 = _make_concept("c-pc365", "private-car-365", "Private Car 365 - Plan 2")
    c_ws = _make_concept("c-ws", "windscreen", "Windscreen Coverage")
    c_bet = _make_concept("c-bet", "betterment-protection", "Waiver of Betterment")

    o_llop = _make_offering("o-llop", "c-llop", "llop-opt", "optional", "addon_option", "", "", 10)
    o_llop.optional_price = {"amount": 15.0, "currency": "MYR"}  # Different from selection.price to test reversed-check regression!
    o_pc365 = _make_offering("o-pc365", "c-pc365", "pc365-opt", "optional", "addon_option", "", "", 20)
    o_ws = _make_offering("o-ws", "c-ws", "ws-opt", "optional", "addon_option", "", "", 30)
    o_bet = _make_offering("o-bet", "c-bet", "bet-opt", "optional", "addon_option", "Up to 10 Years", "", 40)

    sel_llop = _make_selection("s-llop", "c-llop", "o-llop", "current", "paid", display_text="RM 7.50", price={"amount": 7.50, "currency": "MYR"})
    sel_pc365 = _make_selection("s-pc365", "c-pc365", "o-pc365", "current", "paid", display_text="RM 130.00", price={"amount": 130.00, "currency": "MYR"})
    sel_ws = _make_selection("s-ws", "c-ws", "o-ws", "current", "paid", display_text="RM 15,000.00", price={"amount": 2250.00, "currency": "MYR"})
    sel_bet = _make_selection("s-bet", "c-bet", "o-bet", "current", "paid", display_text="Up to 10 Years", price={"amount": 100.00, "currency": "MYR"})

    resolved = resolve_benefit_cards(
        selections=[sel_llop, sel_pc365, sel_ws, sel_bet],
        offerings=[o_llop, o_pc365, o_ws, o_bet],
        concepts=[c_llop, c_pc365, c_ws, c_bet],
        relations=[],
        facets=[],
    )
    by_key = {c["concept_key"]: c for c in resolved["current_benefits"]}
    assert by_key["legal-liability-of-passengers"]["value"] == ""
    assert by_key["private-car-365"]["value"] == ""
    assert "15,000" in by_key["windscreen"]["value"]
    assert by_key["betterment-protection"]["value"] == "Up to 10 Years"

    matrix = build_unified_matrix_cards(resolved["current_benefits"], resolved["available_addons"], fill_to_slots=8, insurer_name="AmAssurance")
    m_by_id = {c["id"]: c for c in matrix}
    assert m_by_id["llop"]["value"] == ""
    assert m_by_id["private_car_365"]["value"] == ""
    assert "15,000" in m_by_id["windscreen"]["value"]
    assert m_by_id["betterment"]["value"] == ""


def test_comparison_syncs_updated_company_name_without_duplicates():
    """Updating a session's detected_company from Kurnia -> Liberty must update the entry in place without creating 2 columns."""
    from datetime import datetime, timezone
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.models.tables import Base, Batch, InsuranceCompany, InsuranceTenure, QuotationDraft, Session as QuotationSession, TenureComparisonEntry, TrackedVehicle, UploadedFile, new_id
    from app.services.marketing_comparison_service import get_marketing_comparison

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    u_id, b_id, kur_id, lib_id, tv_id, t_id = new_id(), new_id(), new_id(), new_id(), new_id(), new_id()
    uf1_id, d1_id, s1_id, e1_id = new_id(), new_id(), new_id(), new_id()
    uf2_id, d2_id, s2_id = new_id(), new_id(), new_id()
    with Session(engine) as db:
        batch = Batch(id=b_id, owner_id=u_id, name="Test Batch", status="ready")
        comp_kur = InsuranceCompany(id=kur_id, name="Kurnia", slug="kurnia", status="active")
        comp_lib = InsuranceCompany(id=lib_id, name="Liberty", slug="liberty", status="active")
        tv = TrackedVehicle(id=tv_id, vehicle_no="V1234")
        tenure = InsuranceTenure(
            id=t_id,
            tracked_vehicle_id=tv_id,
            vehicle_no="V1234",
            customer_name="TEST CLIENT",
            coverage_start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            expiry_month="2026-12",
            road_tax=90.0,
            runner_fee=20.0,
        )
        uf1 = UploadedFile(
            id=uf1_id, batch_id=b_id, owner_id=u_id, original_filename="liberty_quote.pdf", content_type="application/pdf",
            storage_path="p1", storage_provider="local", storage_status="available", storage_sha256="sha1", size_bytes=100, status="ready",
        )
        d1 = QuotationDraft(
            id=d1_id, revision=1, uploaded_file_id=uf1_id, owner_id=u_id, status="ready",
            company_id=lib_id,
            fields={"coverage_amount": {"value": "100000.00"}, "premium": {"value": "1500.00"}},
            scalar_decisions={}, warnings=[],
        )
        s1 = QuotationSession(
            id=s1_id, owner_id=u_id, uploaded_file_id=uf1_id, draft_id=d1_id, quotation_ref="RL2600001",
            status="active", tenure_id=t_id, is_tenure_active=True, detected_company="Liberty",
        )
        # Stale comparison entry created earlier as Kurnia before re-detect fixed s1 to Liberty
        stale_entry = TenureComparisonEntry(
            id=e1_id, tenure_id=t_id, session_id=s1_id, company_name="Kurnia", company_id=kur_id,
            sum_insured=100000.0, motor_premium=1500.0, road_tax=90.0, runner_fee=20.0, total_payable=1610.0,
            manual_overrides=[],
        )
        # In-flight preparing session must NOT create a premature column
        uf2 = UploadedFile(
            id=uf2_id, batch_id=b_id, owner_id=u_id, original_filename="pending_upload.pdf", content_type="application/pdf",
            storage_path="p2", storage_provider="local", storage_status="available", storage_sha256="sha2", size_bytes=100, status="preparing",
        )
        d2 = QuotationDraft(
            id=d2_id, revision=1, uploaded_file_id=uf2_id, owner_id=u_id, status="preparing",
            fields={}, scalar_decisions={}, warnings=[],
        )
        s2 = QuotationSession(
            id=s2_id, owner_id=u_id, uploaded_file_id=uf2_id, draft_id=d2_id, quotation_ref="RL2600002",
            status="active", tenure_id=t_id, is_tenure_active=True, detected_company=None,
        )
        db.add_all([batch, comp_kur, comp_lib, tv, tenure, uf1, d1, s1, stale_entry, uf2, d2, s2])
        db.commit()

        result = get_marketing_comparison(db, t_id, allow_commit=True)
        entries = list(db.scalars(select(TenureComparisonEntry).where(TenureComparisonEntry.tenure_id == t_id)).all())
        assert len(entries) == 1
        assert entries[0].company_name == "Liberty"
        assert entries[0].company_id == lib_id
        assert len(result["entries"]) == 1
        assert result["entries"][0]["company_name"] == "Liberty"


def test_betterment_10yr_cap_qbe_and_other_insurers():
    """Verify QBE vs non-QBE 10-year betterment caps, motorcycle/TPFT exclusion, and >10yr manual override preservation."""
    from types import SimpleNamespace
    from app.domain.betterment_engine import evaluate_betterment_catalog_eligibility
    from app.services.marketing_comparison.ncd_evaluator import evaluate_betterment_rules

    qbe = SimpleNamespace(slug="qbe", name="QBE", policy_rules={
        "betterment": {"auto_waive_without_peril": True, "allow_addon_purchase": False, "free_exemption_years": 10, "max_waiver_years": 10, "default_display": "Up to 10 Years", "free_display": "Up to 10 Years"}
    })
    allianz = SimpleNamespace(slug="allianz", name="Allianz", policy_rules={
        "betterment": {"auto_waive_without_peril": False, "allow_addon_purchase": True, "free_exemption_years": 5, "max_waiver_years": 10, "default_display": "Up to 10 Years", "free_display": "Up to 5 Years"}
    })

    # QBE: free Box 1 up to age 10, never Box 2, hidden at age 11+ (display_value suppressed under v34 constant WOB copy rule)
    assert evaluate_betterment_catalog_eligibility(0, company_obj=qbe, coverage_type="Comprehensive")["placement"] == "box1_free"
    qbe_10 = evaluate_betterment_catalog_eligibility(10, company_obj=qbe, coverage_type="Comprehensive")
    assert qbe_10["placement"] == "box1_free" and qbe_10["display_value"] == ""
    assert evaluate_betterment_catalog_eligibility(11, company_obj=qbe, coverage_type="Comprehensive")["placement"] == "hidden"

    # Non-QBE: 0-4 => box1_free; 5-10 => box2_optional; 11+ => hidden (display_value == "")
    b4 = evaluate_betterment_catalog_eligibility(4, company_obj=allianz, coverage_type="Comprehensive")
    assert b4["placement"] == "box1_free" and b4["display_value"] == ""
    b5 = evaluate_betterment_catalog_eligibility(5, company_obj=allianz, coverage_type="Comprehensive")
    assert b5["placement"] == "box2_optional" and b5["display_value"] == ""
    b10 = evaluate_betterment_catalog_eligibility(10, company_obj=allianz, coverage_type="Comprehensive")
    assert b10["placement"] == "box2_optional" and b10["display_value"] == ""
    assert evaluate_betterment_catalog_eligibility(11, company_obj=allianz, coverage_type="Comprehensive")["placement"] == "hidden"

    # Box 1 included betterment must NOT be duplicated into Box 2 via fill_to_slots
    c_bet_box1 = _make_concept("c-bet-box1", "betterment-protection", "Waiver of Betterment")
    o_bet_box1 = _make_offering("o-bet-b1", "c-bet-box1", "bet-b1", "base", "included", "Up to 5 Years", "", 10)
    sel_bet_box1 = _make_selection("s-bet-b1", "c-bet-box1", "o-bet-b1", "current", "included", display_text="Up to 5 Years")
    res_box1 = resolve_benefit_cards(
        selections=[sel_bet_box1],
        offerings=[o_bet_box1],
        concepts=[c_bet_box1],
        relations=[],
        facets=[],
        betterment_policy_context=b4,
    )
    box2_matrix = build_unified_matrix_cards(res_box1["current_benefits"], [], fill_to_slots=8, insurer_name="Allianz")
    assert all(c["id"] != "betterment" for c in box2_matrix)

    # Excluded from motorcycle/commercial & TPFT/TPO
    assert evaluate_betterment_catalog_eligibility(3, company_obj=allianz, coverage_type="Comprehensive", is_commercial_or_moto=True)["placement"] == "hidden"
    assert evaluate_betterment_catalog_eligibility(3, company_obj=allianz, coverage_type="TPFT")["placement"] == "hidden"

    # Comparison evaluator cutoff: QBE age 10 (yom 2016 @ 2026) Yes, age 11 Not Applicable/No; Allianz age 10 w/o waiver No, w/ waiver Yes, age 11 Not Applicable
    assert evaluate_betterment_rules(2016, 2026, "QBE", False, company_obj=qbe)[2] == "Yes"
    assert evaluate_betterment_rules(2015, 2026, "QBE", False, company_obj=qbe)[2] == "Not Applicable"
    assert evaluate_betterment_rules(2016, 2026, "Allianz", False, company_obj=allianz)[2] == "No"
    assert evaluate_betterment_rules(2016, 2026, "Allianz", True, company_obj=allianz)[2] == "Yes"
    assert evaluate_betterment_rules(2015, 2026, "Allianz", False, company_obj=allianz)[2] == "Not Applicable"

    # >10yo car hides default Box1/Box2 betterment in render_context, unless staff manually selects/overrides it
    c_bet = _make_concept("c-bet", "betterment-protection", "Waiver of Betterment")
    o_bet_inc = _make_offering("o-bet-1", "c-bet", "bet-inc", "base", "included", "Up to 10 Years", "", 10)
    ctx_hidden = {"placement": "hidden", "veh_age": 14, "eligible": False}

    res_auto = resolve_benefit_cards(
        selections=[],
        offerings=[o_bet_inc],
        concepts=[c_bet],
        relations=[],
        facets=[],
        betterment_policy_context=ctx_hidden,
    )
    assert all(c["concept_key"] != "betterment-protection" for c in res_auto["current_benefits"] + res_auto["available_addons"])

    sel_manual = _make_selection("s-bet-m", "c-bet", "o-bet-1", "current", "paid", display_text="Up to 10 Years")
    sel_manual.evidence_snapshot = {"source": "manual", "manually_edited": True}
    res_manual = resolve_benefit_cards(
        selections=[sel_manual],
        offerings=[o_bet_inc],
        concepts=[c_bet],
        relations=[],
        facets=[],
        betterment_policy_context=ctx_hidden,
    )
    assert any(c["concept_key"] == "betterment-protection" for c in res_manual["current_benefits"])


def test_betterment_uses_pdf_start_date_over_stale_tenure_date():
    """JVW408 & boundary test: Betterment and vehicle age must anchor on the PDF/quote start date, never a stale tenure date."""
    from datetime import date, datetime, timezone
    from types import SimpleNamespace
    from app.domain.betterment_engine import (
        evaluate_betterment_catalog_eligibility,
        resolve_draft_vehicle_age,
        resolve_quote_inception_date,
    )
    from app.services.marketing_comparison.ncd_evaluator import evaluate_betterment_rules

    liberty = SimpleNamespace(
        slug="liberty",
        name="Liberty",
        policy_rules={
            "betterment": {
                "auto_waive_without_peril": False,
                "allow_addon_purchase": True,
                "free_exemption_years": 5,
                "max_waiver_years": 10,
                "default_display": "Up to 10 Years",
                "free_display": "Up to 5 Years",
            }
        },
    )

    # JVW408 exact scenario: 2022 car, tenure placeholder 2027-02-15, quote PDF 2026-12-21
    tenure = SimpleNamespace(
        coverage_start_date=datetime(2027, 2, 15, tzinfo=timezone.utc),
        tracked_vehicle=SimpleNamespace(manufacture_year=2022),
    )
    session = SimpleNamespace(
        coverage_start_date=datetime(2026, 12, 21, tzinfo=timezone.utc),
        tracked_vehicle=tenure.tracked_vehicle,
    )
    draft = SimpleNamespace(
        fields={
            "vehicle_year": {"value": "2022"},
            "cover_start_date": {"value": "21-12-2026"},
            "cover_period": {"value": "21-12-2026 to 20-12-2027"},
        }
    )

    assert resolve_quote_inception_date(session=session, draft_fields=draft.fields, tenure=tenure) == date(2026, 12, 21)
    assert resolve_draft_vehicle_age(draft, session=session, tenure=tenure) == 4
    assert evaluate_betterment_catalog_eligibility(4, company_obj=liberty, coverage_type="Comprehensive")["placement"] == "box1_free"
    assert evaluate_betterment_rules(
        yom=2022,
        quote_year=2027,
        company_name="Liberty",
        has_betterment_peril=False,
        coverage_start_date=date(2026, 12, 21),
        company_obj=liberty,
    ) == (True, None, "Yes")

    # cover_period with hyphenated dates must not split on bare '-'
    draft_period_only = SimpleNamespace(fields={"cover_period": {"value": "21-12-2026 to 20-12-2027"}})
    assert resolve_quote_inception_date(draft_fields=draft_period_only.fields, tenure=tenure) == date(2026, 12, 21)

    # Exact year boundary: 2022 car on 31 Dec 2026 => age 4 (Yes / box1_free); 1 Jan 2027 => age 5 (No / box2_optional)
    assert evaluate_betterment_rules(
        yom=2022,
        quote_year=2026,
        company_name="Liberty",
        has_betterment_peril=False,
        coverage_start_date=date(2026, 12, 31),
        company_obj=liberty,
    ) == (True, None, "Yes")
    assert evaluate_betterment_catalog_eligibility(4, company_obj=liberty, coverage_type="Comprehensive")["placement"] == "box1_free"

    assert evaluate_betterment_rules(
        yom=2022,
        quote_year=2027,
        company_name="Liberty",
        has_betterment_peril=False,
        coverage_start_date=date(2027, 1, 1),
        company_obj=liberty,
    ) == (False, None, "No")
    assert evaluate_betterment_catalog_eligibility(5, company_obj=liberty, coverage_type="Comprehensive")["placement"] == "box2_optional"

    # Fallback: when session and draft_fields have no start date, fall back cleanly to tenure.coverage_start_date
    assert resolve_quote_inception_date(session=None, draft_fields={}, tenure=tenure) == date(2027, 2, 15)


def test_catalog_lifecycle_fixes_and_betterment_policy_rule_endpoint():
    """Verify cascade delete of plan items, formula->expression normalization, clear_value, role exclusion, and partial policy-rules updates."""
    from types import SimpleNamespace
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.models.enums import Role
    from app.models.tables import (
        Base, BenefitCatalog, BenefitCatalogRevision, BenefitConcept,
        BenefitPackage, BenefitPackagePlan, BenefitPackagePlanItem,
        CatalogOffering, InsuranceCompany, InsuranceProduct, new_id,
    )
    from app.services.catalog_lifecycle_service import remove_catalog_offering, save_catalog_offering
    from app.services.company_setup_service import update_company_betterment_rule

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    admin = SimpleNamespace(id=new_id(), role=Role.ADMIN.value)

    with Session(engine) as db:
        comp = InsuranceCompany(id=new_id(), name="Allianz", slug="allianz", status="active", policy_rules={})
        prod = InsuranceProduct(id=new_id(), company_id=comp.id, product_key="motor-comp", name="Motor Comprehensive", status="active")
        concept = BenefitConcept(id=new_id(), concept_key="windscreen", label="Windscreen Cover", sort_order=1, status="active")
        cat = BenefitCatalog(id=new_id(), company_id=comp.id, product_id=prod.id, name="Test Cat", revision=1, status="draft")
        rev = BenefitCatalogRevision(id=new_id(), catalog_id=cat.id, revision_number=1, state="draft", source_document_ids=[], content_hash="")
        pkg = BenefitPackage(id=new_id(), catalog_revision_id=rev.id, package_key="bundle", name="Bundle", package_kind="addon_bundle", status="active")
        plan = BenefitPackagePlan(id=new_id(), package_id=pkg.id, plan_key="plan-1", name="Plan 1", status="active")
        db.add_all([comp, prod, concept, cat, rev, pkg, plan])
        db.commit()

        # Save with formula->expression normalization
        saved = save_catalog_offering(db, admin, cat.id, {
            "base_revision": 1,
            "offering_key": "ws-test",
            "concept_id": concept.id,
            "offering_kind": "optional",
            "applies_to_type": "product",
            "applies_to_id": prod.id,
            "role": "addon_option",
            "display_value": "RM 1,000",
            "typed_value": {"type": "custom", "display_text": "RM 1,000"},
            "optional_price": {"type": "formula", "formula": "15% of Sum Covered", "display_text": "15% of Sum Covered"},
        })
        assert saved["optional_price"]["expression"] == "15% of Sum Covered"

        # 1-role-per-concept mutual exclusion when moving/adding same concept as included
        saved_inc = save_catalog_offering(db, admin, cat.id, {
            "base_revision": 2,
            "offering_key": "ws-test-inc",
            "concept_id": concept.id,
            "offering_kind": "base",
            "applies_to_type": "product",
            "applies_to_id": prod.id,
            "role": "included",
            "display_value": "RM 1,000",
        })
        remaining = list(db.scalars(select(CatalogOffering).where(CatalogOffering.catalog_revision_id == rev.id, CatalogOffering.concept_id == concept.id)).all())
        assert len(remaining) == 1 and remaining[0].id == saved_inc["id"]

        # clear_value clears both display_value & typed_value
        cleared = save_catalog_offering(db, admin, cat.id, {"id": saved_inc["id"], "base_revision": 3, "applies_to_type": "product", "applies_to_id": prod.id, "clear_value": True})
        assert cleared["display_value"] is None and cleared["typed_value"] is None

        # Deleting offering referenced by BenefitPackagePlanItem must not fail FK RESTRICT
        item = BenefitPackagePlanItem(id=new_id(), plan_id=plan.id, offering_id=cleared["id"], sort_order=1)
        db.add(item)
        db.commit()
        remove_catalog_offering(db, admin, cat.id, cleared["id"])
        assert db.get(CatalogOffering, cleared["id"]) is None

        # Partial policy_rules update preserves omitted fields
        res1 = update_company_betterment_rule(db, admin, comp.id, {"free_exemption_years": 6})
        assert res1["betterment_rule"]["free_exemption_years"] == 6
        assert res1["betterment_rule"]["max_waiver_years"] == 10
        assert res1["betterment_rule"]["allow_addon_purchase"] is True


def test_workspace_manual_edit_discrepancy_and_brn_guards():
    """Verify insurer BRN exclusion, punctuation-insensitive name match, and discrepancy dismiss without customer."""
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.api.routers.sessions import post_resolve_customer_discrepancy
    from app.models.enums import Role
    from app.models.tables import Base, Batch, QuotationDraft, Session as QuotationSession, UploadedFile, new_id
    from app.services.customer_account_service import resolve_or_create_customer
    from app.services.identity_normalization_service import normalize_government_id
    from app.services.workspace_patch_service import _apply_select_catalog_offering
    from app.models.tables import BenefitCatalog, BenefitCatalogRevision, BenefitConcept, CatalogOffering, InsuranceCompany

    assert normalize_government_id("197801007153") == ("", "unknown")
    assert normalize_government_id("44191-P") == ("", "unknown")

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    u_id = new_id()
    user = SimpleNamespace(id=u_id, role=Role.ADMIN.value)

    with Session(engine) as db:
        c1, disc1 = resolve_or_create_customer(db, "CSH BAKERY & CONFECTIONERY SDN BHD", "202001001234")
        c2, disc2 = resolve_or_create_customer(db, "CSH BAKERY CONFECTIONERY SDN. BHD.", "202001001234")
        assert c1 is not None and c2 is not None and c1.id == c2.id
        assert disc2 == []

        batch = Batch(id=new_id(), owner_id=u_id, name="B", status="ready")
        uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=u_id, original_filename="q.pdf", content_type="application/pdf", storage_path="p", storage_provider="local", storage_status="available", storage_sha256="s", size_bytes=1, status="ready")
        draft = QuotationDraft(id=new_id(), revision=1, uploaded_file_id=uf.id, owner_id=u_id, status="ready", fields={}, scalar_decisions={}, warnings=[], display_options={"customer_discrepancies": [{"field": "name", "current": "A", "detected": "B", "message": "diff"}]})
        sess = QuotationSession(id=new_id(), owner_id=u_id, uploaded_file_id=uf.id, draft_id=draft.id, quotation_ref="RL1", status="active")
        comp = InsuranceCompany(id=new_id(), name="Allianz", slug="allianz", status="active")
        concept = BenefitConcept(id=new_id(), concept_key="windscreen", label="Windscreen", sort_order=1, status="active")
        cat = BenefitCatalog(id=new_id(), company_id=comp.id, name="C", revision=1, status="draft")
        rev = BenefitCatalogRevision(id=new_id(), catalog_id=cat.id, revision_number=1, state="published", source_document_ids=[], content_hash="")
        off = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="ws", concept_id=concept.id, offering_kind="optional", role="addon_option", status="active")
        db.add_all([batch, uf, draft, sess, comp, concept, cat, rev, off])
        db.commit()

        # Dismiss without session.customer succeeds and persists
        res = post_resolve_customer_discrepancy(sess.id, {"action": "dismiss", "field": "name"}, db=db, user=user)
        assert res["resolved"] is True and res["discrepancies_remaining"] == 0
        assert db.get(QuotationDraft, draft.id).display_options["customer_discrepancies"] == []

        # _apply_select_catalog_offering with overrides & description clear
        draft.catalog_revision_id = rev.id
        path = _apply_select_catalog_offering(db, draft, user, {
            "op": "select_catalog_offering",
            "offering_id": off.id,
            "state": "available_addon",
            "label": "Custom WS",
            "description": "Initial desc",
        })
        assert path.startswith("benefits.")
        _apply_select_catalog_offering(db, draft, user, {
            "op": "select_catalog_offering",
            "offering_id": off.id,
            "state": "available_addon",
            "description": "",
        })
        db.commit()


def test_tiered_bundle_display_title_and_description_switch_and_promote_unlimited_towing():
    """Verify universal per-tier display_title/display_description persistence, tier switching, and Box 1 -> Box 2 towing promotion."""
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models.enums import Role
    from app.models.tables import (
        Base,
        Batch,
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitConcept,
        BenefitProfile,
        CatalogOffering,
        CompanyBenefitBundle,
        DraftBenefitSelection,
        InsuranceCompany,
        QuotationDraft,
        UploadedFile,
        new_id,
    )
    from app.services.company_benefit_bundle_service import load_active_company_bundles, save_company_bundle
    from app.services.workspace_patch_service import _apply_bundle_tier_fields

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    u_id = new_id()
    user = SimpleNamespace(id=u_id, role=Role.ADMIN.value)

    with Session(engine) as db:
        prof = BenefitProfile(id=new_id(), name="Active Profile", is_active=True, status="active")
        comp = InsuranceCompany(id=new_id(), name="Etiqa", slug="etiqa", status="active")
        c_tow = BenefitConcept(id=new_id(), concept_key="towing", label="Emergency Towing Assistance", sort_order=10, status="active")
        c_dpp = BenefitConcept(id=new_id(), concept_key="driver-passenger-protector", label="Driver Passenger Protector", sort_order=20, status="active")
        cat = BenefitCatalog(id=new_id(), company_id=comp.id, name="Comprehensive Private Car Insurance / Takaful", revision=1, status="published")
        rev = BenefitCatalogRevision(id=new_id(), catalog_id=cat.id, revision_number=1, state="published", source_document_ids=[], content_hash="")
        o_tow = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="towing", concept_id=c_tow.id, offering_kind="base", role="included", display_value="200 km", description_override="200 km towing.", sort_order=10, status="active")
        o_dpp = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="driver-passenger-protector", concept_id=c_dpp.id, offering_kind="optional", role="addon_option", sort_order=20, status="active")
        batch = Batch(id=new_id(), owner_id=u_id, name="B", status="ready")
        uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=u_id, original_filename="etiqa.pdf", content_type="application/pdf", storage_path="p", storage_provider="local", storage_status="available", storage_sha256="s", size_bytes=1, status="ready")
        draft = QuotationDraft(id=new_id(), revision=1, uploaded_file_id=uf.id, owner_id=u_id, company_id=comp.id, catalog_revision_id=rev.id, status="ready", fields={}, scalar_decisions={}, warnings=[])
        db.add_all([prof, comp, c_tow, c_dpp, cat, rev, o_tow, o_dpp, batch, uf, draft])
        db.commit()

        saved = save_company_bundle(
            db,
            user,
            comp.id,
            {
                "bundle_key": "etiqa-driver-passenger-protection",
                "name": "Driver Passenger Protection",
                "primary_concept_id": c_dpp.id,
                "trigger_concept_ids": [c_dpp.id],
                "match_aliases": ["driver passenger protection", "dpp"],
                "force_box2": True,
                "has_plan_tiers": True,
                "is_active": True,
                "tiers": [
                    {
                        "tier_key": "plan_1",
                        "label": "Plan 1",
                        "display_title": "Driver Passenger Protection Plan 1",
                        "display_description": "Death and Disability - RM 15,000 / Passenger\nMedical Expenses - RM 500 / Passenger\nFuneral Expenses - RM 1,000 / Passenger",
                        "match_tokens": ["plan 1", "p1"],
                        "is_default_fallback": True,
                        "effects": [
                            {
                                "target_concept_id": c_tow.id,
                                "effect_type": "upgrade_to_box2",
                                "display_title": "Unlimited Towing Assistance",
                                "display_value": "",
                                "display_description": "24/7 emergency unlimited towing assistance.",
                                "icon_hint": "unlimited_towing",
                                "comparison_value": "Unlimited",
                            }
                        ],
                    },
                    {
                        "tier_key": "plan_2",
                        "label": "Plan 2",
                        "display_title": "Driver Passenger Protection Plan 2",
                        "display_description": "Death and Disability - RM 30,000 / Passenger\nMedical Expenses - RM 1,000 / Passenger\nFuneral Expenses - RM 1,000 / Passenger",
                        "match_tokens": ["plan 2", "p2"],
                        "is_default_fallback": False,
                        "effects": [
                            {
                                "target_concept_id": c_tow.id,
                                "effect_type": "upgrade_to_box2",
                                "display_title": "Unlimited Towing Assistance",
                                "display_value": "",
                                "display_description": "24/7 emergency unlimited towing assistance.",
                                "icon_hint": "unlimited_towing",
                                "comparison_value": "Unlimited",
                            }
                        ],
                    },
                ],
            },
            profile_id=prof.id,
        )
        assert len(saved["tiers"]) == 2
        assert saved["tiers"][0]["display_title"] == "Driver Passenger Protection Plan 1"
        assert saved["tiers"][1]["display_description"] == (
            "Death and Disability - RM 30,000 / Passenger\n"
            "Medical Expenses - RM 1,000 / Passenger\n"
            "Funeral Expenses - RM 1,000 / Passenger"
        )

        bundles = load_active_company_bundles(db, comp.id, profile_id=prof.id)
        sel_tow = DraftBenefitSelection(
            id=new_id(), draft_id=draft.id, selection_key="catalog:towing", catalog_offering_id=o_tow.id,
            concept_id=c_tow.id, item_kind="catalog", state="current", cost_status="included", sort_order=10,
        )
        sel_dpp = DraftBenefitSelection(
            id=new_id(), draft_id=draft.id, selection_key="catalog:dpp", catalog_offering_id=o_dpp.id,
            concept_id=c_dpp.id, item_kind="catalog", state="current", cost_status="paid",
            label_override="Driver Passenger Protection (Plan 1)",
            evidence_snapshot={"source": "comparison_sync"},
            bundle_tier_id=saved["tiers"][0]["id"], sort_order=20,
        )
        db.add_all([sel_tow, sel_dpp])
        db.commit()

        # Switch to Plan 2 via workspace_patch_service -> stale comparison_sync label_override must clear
        changed = _apply_bundle_tier_fields(
            db, draft, sel_dpp, {"op": "benefit_update", "selection_id": sel_dpp.id, "bundle_tier_id": saved["tiers"][1]["id"]}, offering=o_dpp,
        )
        assert changed is True
        assert sel_dpp.label_override is None

        resolved = resolve_benefit_cards(
            selections=[sel_tow, sel_dpp],
            offerings=[o_tow, o_dpp],
            concepts=[c_tow, c_dpp],
            relations=[],
            facets=[],
            company_bundles=bundles,
            catalog_name=cat.name,
        )
        free_items = extract_free_coverage_items(resolved["current_benefits"], insurer_name="Etiqa")
        matrix = build_unified_matrix_cards(resolved["current_benefits"], resolved["available_addons"], insurer_name="Etiqa")

        assert not any("towing" in fi["title"].lower() for fi in free_items)
        towing_card = next(c for c in matrix if c["id"] == "towing")
        dpp_card = next(c for c in matrix if c["concept_key"] == "driver-passenger-protector")
        assert towing_card["is_selected"] is True and towing_card["title"] == "Unlimited Towing Assistance"
        assert dpp_card["is_selected"] is True
        assert dpp_card["title"] == "Driver Passenger Protection Plan 2"
        assert "RM 30,000" in dpp_card["description"]

        html = render_design2_html(
            draft_fields={"insurance_company": "ETIQA GENERAL INSURANCE BERHAD", "vehicle_type": "Car"},
            template_config={},
            render_context={"current_benefits": resolved["current_benefits"], "available_addons": resolved["available_addons"]},
        )
        assert "Driver Passenger Protection Plan 2" in html
        assert "Medical Expenses - RM 1,000 / Passenger\nFuneral Expenses - RM 1,000 / Passenger" in html
        assert "white-space: pre-line;" in html


def test_etiqa_takaful_cash_care_pa_5_tiers_extraction_and_sync_preservation():
    """Verify Etiqa Takaful Cash Care PA (Bronze-Diamond), parenthetical extraction unblocking, Pass-3 safety, db_packs, and comparison sync preservation."""
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.domain.quote_sync_engine import sync_towing_and_insurer_bundle_to_draft
    from app.extraction.benefit_lines import extract_benefit_lines, is_spurious_benefit_line
    from app.extraction.db_lookups import get_db_packs
    from app.models.enums import Role
    from app.models.tables import (
        Base,
        Batch,
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitConcept,
        BenefitProfile,
        CatalogOffering,
        DraftBenefitSelection,
        InsuranceCompany,
        QuotationDraft,
        Session as QuotationSession,
        UploadedFile,
        new_id,
    )
    from app.services.bundle_plan_matcher import extract_plan_tier_token, match_tier_from_text
    from app.services.company_benefit_bundle_service import load_active_company_bundles, save_company_bundle
    from app.services.marketing_comparison.workspace_sync import _activate_domain_selection, _deactivate_domain_selections

    # 1. Parenthetical rider lines & Private Car rider names must NOT be dropped as spurious
    assert is_spurious_benefit_line("Basic Contribution (TAKAFUL CASH CARE PA) 121.00") is False
    assert is_spurious_benefit_line("Private Car Driver and Passenger Takaful Plan 1 65.00") is False
    assert is_spurious_benefit_line("Basic Contribution RM 1,250.00") is True
    assert is_spurious_benefit_line("Private Car Ex Goods") is True

    concepts_payload = [
        {
            "id": "c-cc",
            "concept_key": "takaful-cash-care-pa",
            "label": "Takaful Cash Care PA",
            "aliases": ["takaful cash care pa", "cash care pa"],
            "match_dataset": ["takaful cash care pa"],
        },
        {
            "id": "c-dpp",
            "concept_key": "driver-passenger-protector",
            "label": "Driver Passenger Protector",
            "aliases": ["private car driver and passenger takaful", "dppp", "dpp"],
            "match_dataset": ["dppp"],
        },
    ]
    ext = extract_benefit_lines(
        [
            {
                "page": 1,
                "text": (
                    "Basic Contribution RM 1,200.00\n"
                    "Basic Contribution (TAKAFUL CASH CARE PA) 158.00\n"
                    "Private Car Driver and Passenger Takaful Plan 2 125.00\n"
                ),
            }
        ],
        concepts=concepts_payload,
    )
    ext_keys = {m["concept_key"] for line in ext for m in line.get("candidate_mappings", []) if m.get("concept_key")}
    assert "takaful-cash-care-pa" in ext_keys
    assert "driver-passenger-protector" in ext_keys

    # 2. Metal plan tier extraction
    assert extract_plan_tier_token("Takaful Cash Care PA (Gold Plan)") == "Gold Plan"
    assert extract_plan_tier_token("Takaful Cash Care PA Diamond") == "Diamond Plan"

    # 3. Full 5-tier bundle persistence, Box 1 -> Box 2 promotion, Design 2 render, Pass-3 ambiguity guard, and sync preservation
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    u_id = new_id()
    user = SimpleNamespace(id=u_id, role=Role.ADMIN.value)

    with Session(engine) as db:
        prof = BenefitProfile(id=new_id(), name="Active Profile", is_active=True, status="active")
        comp = InsuranceCompany(id=new_id(), name="Etiqa", slug="etiqa", status="active")
        c_tow = BenefitConcept(id=new_id(), concept_key="towing", label="Emergency Towing Assistance", sort_order=10, status="active")
        c_dpp = BenefitConcept(id=new_id(), concept_key="driver-passenger-protector", label="Driver Passenger Protector", sort_order=20, status="active")
        c_cc = BenefitConcept(id=new_id(), concept_key="takaful-cash-care-pa", label="Takaful Cash Care PA", sort_order=30, status="active")
        cat = BenefitCatalog(id=new_id(), company_id=comp.id, name="Comprehensive Private Car Insurance / Takaful", revision=1, status="published")
        rev = BenefitCatalogRevision(id=new_id(), catalog_id=cat.id, revision_number=1, state="published", source_document_ids=[], content_hash="")
        o_tow = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="towing", concept_id=c_tow.id, offering_kind="base", role="included", display_value="200 km", sort_order=10, status="active")
        o_dpp = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="driver-passenger-protector", concept_id=c_dpp.id, offering_kind="optional", role="addon_option", sort_order=20, status="active")
        o_cc = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="takaful-cash-care-pa", concept_id=c_cc.id, offering_kind="optional", role="addon_option", sort_order=30, status="active")
        batch = Batch(id=new_id(), owner_id=u_id, name="B", status="ready")
        uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=u_id, original_filename="etiqa_cc.pdf", content_type="application/pdf", storage_path="p", storage_provider="local", storage_status="available", storage_sha256="s", size_bytes=1, status="ready")
        draft = QuotationDraft(id=new_id(), revision=1, uploaded_file_id=uf.id, owner_id=u_id, company_id=comp.id, catalog_revision_id=rev.id, status="ready", fields={}, scalar_decisions={}, warnings=[])
        sess = QuotationSession(id=new_id(), owner_id=u_id, uploaded_file_id=uf.id, draft_id=draft.id, quotation_ref="RL2600099", status="active", detected_company="Etiqa")
        db.add_all([prof, comp, c_tow, c_dpp, c_cc, cat, rev, o_tow, o_dpp, o_cc, batch, uf, draft, sess])
        db.commit()

        # DPP bundle (sort_order=10) + Takaful Cash Care PA bundle (sort_order=20)
        save_company_bundle(
            db,
            user,
            comp.id,
            {
                "bundle_key": "etiqa-driver-passenger-protection",
                "name": "Driver Passenger Protection",
                "primary_concept_id": c_dpp.id,
                "trigger_concept_ids": [c_dpp.id],
                "match_aliases": ["driver passenger protection", "dppp", "dpp"],
                "force_box2": True,
                "has_plan_tiers": True,
                "is_active": True,
                "sort_order": 10,
                "tiers": [
                    {
                        "tier_key": "plan_1",
                        "label": "Plan 1",
                        "match_tokens": ["plan 1"],
                        "is_default_fallback": True,
                        "effects": [{"target_concept_id": c_tow.id, "effect_type": "upgrade_to_box2", "display_title": "Unlimited Towing Assistance", "comparison_value": "Unlimited"}],
                    }
                ],
            },
            profile_id=prof.id,
        )

        cc_specs = [
            ("bronze", "Bronze Plan", "10,000", "500", True, 10),
            ("silver", "Silver Plan", "25,000", "500", False, 20),
            ("gold", "Gold Plan", "50,000", "1,000", False, 30),
            ("platinum", "Platinum Plan", "100,000", "2,000", False, 40),
            ("diamond", "Diamond Plan", "150,000", "3,000", False, 50),
        ]
        saved_cc = save_company_bundle(
            db,
            user,
            comp.id,
            {
                "bundle_key": "etiqa-takaful-cash-care-pa",
                "name": "Takaful Cash Care PA",
                "primary_concept_id": c_cc.id,
                "trigger_concept_ids": [c_cc.id],
                "match_aliases": ["takaful cash care pa", "cash care pa", "takaful cash care", "cash care"],
                "force_box2": True,
                "has_plan_tiers": True,
                "is_active": True,
                "sort_order": 20,
                "tiers": [
                    {
                        "tier_key": tk,
                        "label": tlabel,
                        "display_title": f"Takaful Cash Care PA ({tlabel})",
                        "display_description": (
                            f"• Death and Permanent Disability - RM {dpd} / Person\n"
                            f"• Medical Expenses - RM {med} / Person\n"
                            f"• Funeral Expenses - RM 1,000 / Person"
                        ),
                        "match_tokens": [tlabel.lower(), tk],
                        "is_default_fallback": is_def,
                        "sort_order": s_ord,
                        "effects": [
                            {
                                "target_concept_id": c_tow.id,
                                "effect_type": "upgrade_to_box2",
                                "display_title": "Unlimited Towing Assistance",
                                "display_value": "",
                                "display_description": f"24/7 emergency unlimited towing assistance nationwide (Takaful Cash Care PA - {tlabel}).",
                                "icon_hint": "unlimited_towing",
                                "comparison_value": "Unlimited",
                            }
                        ],
                    }
                    for tk, tlabel, dpd, med, is_def, s_ord in cc_specs
                ],
            },
            profile_id=prof.id,
        )
        assert len(saved_cc["tiers"]) == 5

        # db_packs surfaces CompanyBenefitBundle names & tiers into Gemini grounding context
        db_packs = get_db_packs(db)
        cc_pack = next(p for p in db_packs if p["name"] == "Takaful Cash Care PA")
        assert cc_pack["plans"] == ["Bronze Plan", "Silver Plan", "Gold Plan", "Platinum Plan", "Diamond Plan"]

        bundles = load_active_company_bundles(db, comp.id, profile_id=prof.id)
        cc_bundle = next(b for b in bundles if b.bundle_key == "etiqa-takaful-cash-care-pa")

        # Ambiguous text with Unlimited Towing must fall back to Bronze (is_uncertain=True), NOT Diamond!
        t_ambig, is_unc_ambig = match_tier_from_text(cc_bundle, "Basic Contribution (TAKAFUL CASH CARE PA) Unlimited Towing")
        assert t_ambig.tier_key == "bronze" and is_unc_ambig is True

        t_gold, is_unc_gold = match_tier_from_text(cc_bundle, "Takaful Cash Care PA - Gold Plan")
        assert t_gold.tier_key == "gold" and is_unc_gold is False

        sel_tow = DraftBenefitSelection(
            id=new_id(), draft_id=draft.id, selection_key="catalog:towing", catalog_offering_id=o_tow.id,
            concept_id=c_tow.id, item_kind="catalog", state="current", cost_status="included", sort_order=10,
        )
        sel_cc = DraftBenefitSelection(
            id=new_id(), draft_id=draft.id, selection_key="catalog:takaful-cash-care-pa", catalog_offering_id=o_cc.id,
            concept_id=c_cc.id, item_kind="catalog", state="current", cost_status="paid",
            bundle_tier_id=t_gold.id, sort_order=30,
        )
        db.add_all([sel_tow, sel_cc])
        db.commit()

        # Syncing "Unlimited" from Comparison Matrix must preserve active Takaful Cash Care PA (Gold Plan)
        sels = [sel_tow, sel_cc]
        sync_towing_and_insurer_bundle_to_draft(
            db,
            sess,
            draft,
            sels,
            {c_tow.id: c_tow, c_dpp.id: c_dpp, c_cc.id: c_cc},
            "Unlimited",
            u_id,
            activate_domain_fn=_activate_domain_selection,
            deactivate_domain_fn=_deactivate_domain_selections,
        )
        assert sel_cc.state == "current"
        assert sel_cc.bundle_tier_id == t_gold.id
        assert not any(s.concept_id == c_dpp.id and s.state == "current" for s in sels)

        resolved = resolve_benefit_cards(
            selections=[sel_tow, sel_cc],
            offerings=[o_tow, o_dpp, o_cc],
            concepts=[c_tow, c_dpp, c_cc],
            relations=[],
            facets=[],
            company_bundles=bundles,
            catalog_name=cat.name,
        )
        free_items = extract_free_coverage_items(resolved["current_benefits"], insurer_name="Etiqa")
        matrix = build_unified_matrix_cards(resolved["current_benefits"], resolved["available_addons"], insurer_name="Etiqa")
        assert not any("towing" in fi["title"].lower() for fi in free_items)
        towing_card = next(c for c in matrix if c["id"] == "towing")
        cc_card = next(c for c in matrix if c["concept_key"] == "takaful-cash-care-pa")
        assert towing_card["is_selected"] is True and towing_card["title"] == "Unlimited Towing Assistance"
        assert cc_card["is_selected"] is True
        assert cc_card["title"] == "Takaful Cash Care PA (Gold Plan)"
        assert "Death and Permanent Disability - RM 50,000 / Person" in cc_card["description"]

        html = render_design2_html(
            draft_fields={"insurance_company": "ETIQA GENERAL TAKAFUL BERHAD", "vehicle_type": "Car"},
            template_config={},
            render_context={"current_benefits": resolved["current_benefits"], "available_addons": resolved["available_addons"]},
        )
        assert "Takaful Cash Care PA (Gold Plan)" in html
        assert "RM 50,000 / Person" in html
        assert "white-space: pre-line;" in html


def test_stmb_show_unchecked_in_box2_preview_and_bidirectional_toggle():
    """STMB Motor PA Plus Plan 4 with show_unchecked_in_box2=True renders unchecked Unlimited Towing in Box 2 and toggles vice-versa."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models.enums import Role
    from app.models.tables import (
        Base,
        Batch,
        BenefitCatalog,
        BenefitCatalogRevision,
        BenefitConcept,
        BenefitProfile,
        CatalogOffering,
        DraftBenefitSelection,
        InsuranceCompany,
        QuotationDraft,
        Session as QuotationSession,
        UploadedFile,
        new_id,
    )
    from app.services.company_benefit_bundle_service import load_active_company_bundles, save_company_bundle, serialize_bundle
    from app.services.workspace_patch_service import apply_workspace_patch

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    u_id = new_id()
    user = SimpleNamespace(id=u_id, role=Role.ADMIN.value)

    with Session(engine) as db:
        prof = BenefitProfile(id=new_id(), name="Active Profile", is_active=True, status="active")
        comp = InsuranceCompany(id=new_id(), name="Takaful Malaysia", slug="takaful-malaysia", status="active")
        c_tow = BenefitConcept(id=new_id(), concept_key="towing", label="Emergency Towing Assistance", sort_order=10, status="active")
        c_pa = BenefitConcept(id=new_id(), concept_key="motor-pa-plus", label="Motor PA Plus", sort_order=20, status="active")
        cat = BenefitCatalog(id=new_id(), company_id=comp.id, name="STMB Private Car Comprehensive", revision=1, status="published")
        rev = BenefitCatalogRevision(id=new_id(), catalog_id=cat.id, revision_number=1, state="published", source_document_ids=[], content_hash="")
        o_tow = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="stmb-towing", concept_id=c_tow.id, offering_kind="base", role="included", display_value="50 km", sort_order=10, status="active")
        o_pa = CatalogOffering(id=new_id(), catalog_revision_id=rev.id, offering_key="stmb-motor-pa", concept_id=c_pa.id, offering_kind="optional", role="addon_option", display_value="1-4", sort_order=20, status="active")
        batch = Batch(id=new_id(), owner_id=u_id, name="B", status="ready")
        uf = UploadedFile(id=new_id(), batch_id=batch.id, owner_id=u_id, original_filename="stmb.pdf", content_type="application/pdf", storage_path="p", storage_provider="local", storage_status="available", storage_sha256="s", size_bytes=1, status="ready")
        draft = QuotationDraft(id=new_id(), revision=1, uploaded_file_id=uf.id, owner_id=u_id, company_id=comp.id, catalog_revision_id=rev.id, status="ready", fields={}, scalar_decisions={}, warnings=[])
        sess = QuotationSession(id=new_id(), owner_id=u_id, uploaded_file_id=uf.id, draft_id=draft.id, quotation_ref="RL2600100", status="active", detected_company="STMB")
        db.add_all([prof, comp, c_tow, c_pa, cat, rev, o_tow, o_pa, batch, uf, draft, sess])
        db.commit()

        saved_bundle = save_company_bundle(
            db,
            user,
            comp.id,
            {
                "bundle_key": "stmb-motor-pa-plus",
                "name": "Motor PA Plus",
                "primary_concept_id": c_pa.id,
                "trigger_concept_ids": [c_pa.id],
                "match_aliases": ["motor pa plus"],
                "force_box2": True,
                "has_plan_tiers": True,
                "is_active": True,
                "sort_order": 10,
                "tiers": [
                    {
                        "tier_key": "plan_1",
                        "label": "Plan 1",
                        "match_tokens": ["plan 1", "p1"],
                        "is_default_fallback": True,
                        "sort_order": 10,
                        "effects": [
                            {
                                "target_concept_id": c_tow.id,
                                "effect_type": "upgrade_to_box2",
                                "display_title": "Towing Assistance (100 km)",
                                "display_value": "",
                                "display_description": "24/7 towing up to 100 km.",
                                "icon_hint": "towing",
                                "comparison_value": "100 km",
                                "show_unchecked_in_box2": False,
                            }
                        ],
                    },
                    {
                        "tier_key": "plan_4",
                        "label": "Plan 4",
                        "match_tokens": ["plan 4", "p4"],
                        "is_default_fallback": False,
                        "sort_order": 40,
                        "effects": [
                            {
                                "target_concept_id": c_tow.id,
                                "effect_type": "upgrade_to_box2",
                                "display_title": "Unlimited Towing Assistance",
                                "display_value": "",
                                "display_description": "24/7 emergency unlimited towing assistance across Malaysia (Motor PA Plan 4).",
                                "icon_hint": "unlimited_towing",
                                "comparison_value": "Unlimited",
                                "show_unchecked_in_box2": True,
                            }
                        ],
                    },
                ],
            },
        )
        assert saved_bundle["tiers"][0]["effects"][0]["show_unchecked_in_box2"] is False
        assert saved_bundle["tiers"][1]["effects"][0]["show_unchecked_in_box2"] is True
        plan_1_id = saved_bundle["tiers"][0]["id"]
        plan_4_id = saved_bundle["tiers"][1]["id"]

        sel_tow = DraftBenefitSelection(
            id=new_id(), draft_id=draft.id, selection_key="catalog:stmb-towing", catalog_offering_id=o_tow.id,
            concept_id=c_tow.id, item_kind="catalog", state="current", cost_status="included", sort_order=10,
        )
        db.add(sel_tow)
        db.commit()

        bundles = load_active_company_bundles(db, comp.id, profile_id=prof.id)
        assert serialize_bundle(bundles[0])["tiers"][1]["effects"][0]["show_unchecked_in_box2"] is True

        # 1. Unselected Motor PA Plus -> Box 1 keeps 50 km; Box 2 shows both Motor PA Plus and unchecked Unlimited Towing preview
        resolved_unselected = resolve_benefit_cards(
            selections=[sel_tow],
            offerings=[o_tow, o_pa],
            concepts=[c_tow, c_pa],
            relations=[],
            facets=[],
            company_bundles=bundles,
            catalog_name=cat.name,
        )
        free_unselected = extract_free_coverage_items(resolved_unselected["current_benefits"], insurer_name="STMB")
        assert any("50 km" in fi["title"] for fi in free_unselected)
        preview_card = next(c for c in resolved_unselected["available_addons"] if c["concept_key"] == "towing")
        assert preview_card["is_bundle_preview"] is True
        assert preview_card["label"] == "Unlimited Towing Assistance"
        assert preview_card["value"] == "Unlimited"
        assert preview_card["icon_hint"] == "unlimited_towing"
        assert preview_card["parent_bundle_tier_id"] == plan_4_id
        assert preview_card["parent_offering_id"] == o_pa.id

        matrix_unselected = build_unified_matrix_cards(
            resolved_unselected["current_benefits"],
            resolved_unselected["available_addons"],
            fill_to_slots=8,
            insurer_name="STMB",
        )
        towing_matrix_unselected = next(c for c in matrix_unselected if c["id"] == "towing")
        assert towing_matrix_unselected["is_selected"] is False
        assert towing_matrix_unselected["title"] == "Unlimited Towing Assistance"
        assert towing_matrix_unselected["value"] == "Unlimited"
        assert towing_matrix_unselected["icon_hint"] == "unlimited_towing"

        # 2. Clicking Unlimited Towing preview triggers select_catalog_offering on Motor PA Plus with bundle_tier_id=Plan 4
        from sqlalchemy import select as sa_select

        def _resolve_from_fresh_session():
            with Session(engine) as fresh_db:
                fresh_sels = list(
                    fresh_db.scalars(
                        sa_select(DraftBenefitSelection).where(DraftBenefitSelection.draft_id == draft.id)
                    ).all()
                )
                fresh_bundles = load_active_company_bundles(fresh_db, comp.id, profile_id=prof.id)
                fresh_resolved = resolve_benefit_cards(
                    selections=fresh_sels,
                    offerings=[o_tow, o_pa],
                    concepts=[c_tow, c_pa],
                    relations=[],
                    facets=[],
                    company_bundles=fresh_bundles,
                    catalog_name=cat.name,
                )
                return fresh_sels, fresh_resolved

        patch_res = apply_workspace_patch(
            db,
            user,
            draft.id,
            base_revision=draft.revision,
            operations=[
                {
                    "op": "select_catalog_offering",
                    "offering_id": o_pa.id,
                    "state": "current",
                    "cost_status": "paid",
                    "is_extra": True,
                    "bundle_tier_id": plan_4_id,
                }
            ],
        )
        assert patch_res["revision"] == 2
        sels_checked, resolved_checked = _resolve_from_fresh_session()
        pa_sel_row = next(s for s in sels_checked if s.concept_id == c_pa.id)
        assert pa_sel_row.state == "current"
        assert pa_sel_row.bundle_tier_id == plan_4_id

        pa_checked = next(c for c in resolved_checked["current_benefits"] if c["concept_key"] == "motor-pa-plus")
        tow_checked = next(c for c in resolved_checked["current_benefits"] if c["concept_key"] == "towing")
        assert tow_checked["is_bundle_effect"] is True
        assert tow_checked["label"] == "Unlimited Towing Assistance"
        assert tow_checked["bundle_parent_selection_id"] == pa_checked["selection_id"]
        assert not any(c["concept_key"] == "towing" for c in resolved_checked["available_addons"])
        free_checked = extract_free_coverage_items(resolved_checked["current_benefits"], insurer_name="STMB")
        assert not any("towing" in fi["title"].lower() for fi in free_checked)

        # 3. Switching to Plan 1 also keeps no duplicate unchecked preview card
        patch_p1 = apply_workspace_patch(
            db,
            user,
            draft.id,
            base_revision=patch_res["revision"],
            operations=[{"op": "benefit_update", "selection_id": pa_checked["selection_id"], "bundle_tier_id": plan_1_id}],
        )
        assert patch_p1["revision"] == 3
        _, resolved_p1 = _resolve_from_fresh_session()
        tow_p1 = next(c for c in resolved_p1["current_benefits"] if c["concept_key"] == "towing")
        assert tow_p1["label"] == "Towing Assistance (100 km)"
        assert not any(c["concept_key"] == "towing" for c in resolved_p1["available_addons"])

        # 4. Unticking Unlimited Towing via parent selection restores Box 1 50 km + unchecked preview in Box 2
        patch_unchecked = apply_workspace_patch(
            db,
            user,
            draft.id,
            base_revision=patch_p1["revision"],
            operations=[
                {
                    "op": "benefit_update",
                    "selection_id": pa_checked["selection_id"],
                    "state": "available_addon",
                    "cost_status": "paid",
                    "is_extra": False,
                }
            ],
        )
        assert patch_unchecked["revision"] == 4
        sels_restored, resolved_restored = _resolve_from_fresh_session()
        pa_sel_restored = next(s for s in sels_restored if s.concept_id == c_pa.id)
        assert pa_sel_restored.state == "available_addon"
        free_restored = extract_free_coverage_items(resolved_restored["current_benefits"], insurer_name="STMB")
        assert any("50 km" in fi["title"] for fi in free_restored)
        assert any(c.get("is_bundle_preview") and c["concept_key"] == "towing" for c in resolved_restored["available_addons"])

        # 5. Catalog without Motor PA Plus must NOT emit the Unlimited Towing preview card
        resolved_no_pa = resolve_benefit_cards(
            selections=[sel_tow],
            offerings=[o_tow],
            concepts=[c_tow, c_pa],
            relations=[],
            facets=[],
            company_bundles=bundles,
            catalog_name="STMB Commercial Catalog",
        )
        assert not any(c["concept_key"] == "towing" for c in resolved_no_pa["available_addons"])


def test_stmb_free_pa_coverage_and_dual_motor_pa_plus_upgrade():
    """STMB without Motor PA Plus keeps Towing (50 km) + PA Coverage (RM15,000 in desc) in Box 1;
    with Motor PA Plus Plan 1-4, removes both from Box 1 and renders Motor PA Plus -> Towing -> PA Coverage consecutively in Box 2.
    """
    from types import SimpleNamespace
    from app.services.bundle_plan_matcher import match_tier_from_text

    c_towing = _make_concept("c-towing", "towing", "Towing", "Standard towing")
    c_pa_cov = _make_concept(
        "c-pa-cov",
        "pa-coverage",
        "PA Coverage",
        "Complimentary RM15,000 PA cover per person for driver & passengers (death or disablement).",
    )
    c_pa_bundle = _make_concept("c-pa-bundle", "motor-pa-plus", "Motor PA Plus", "Driver & passenger PA")

    o_towing = _make_offering("o-towing", "c-towing", "stmb-towing", "base", "included", "50 km", "24/7 towing up to 50 km.", 10)
    o_pa_cov = _make_offering(
        "o-pa-cov",
        "c-pa-cov",
        "stmb-pa-coverage",
        "base",
        "included",
        "",
        "Complimentary RM15,000 PA cover per person for driver & passengers (death or disablement).",
        15,
    )
    o_pa_bundle = _make_offering("o-pa-bundle", "c-pa-bundle", "stmb-motor-pa", "optional", "addon_option", "1-4", "Motor PA Plus Plans 1-4.", 20)

    tier_specs = [
        ("t1", "plan_1", "Plan 1", ["plan 1", "p1", "100 km", "100km"], True, 10, "Towing Assistance (100 km)", "100 km", "towing", "Upgraded RM20,000 PA cover per person for driver & passengers (death or disablement)."),
        ("t2", "plan_2", "Plan 2", ["plan 2", "p2", "200 km", "200km"], False, 20, "Towing Assistance (200 km)", "200 km", "towing", "Upgraded RM30,000 PA cover per person for driver & passengers (death or disablement)."),
        ("t3", "plan_3", "Plan 3", ["plan 3", "p3", "300 km", "300km"], False, 30, "Towing Assistance (300 km)", "300 km", "towing", "Upgraded RM40,000 PA cover per person for driver & passengers (death or disablement)."),
        ("t4", "plan_4", "Plan 4", ["plan 4", "p4", "unlimited", "unlimited towing"], False, 40, "Unlimited Towing Assistance", "Unlimited", "unlimited_towing", "Upgraded RM85,000 PA cover per person for driver & passengers (death or disablement)."),
    ]
    tiers = []
    for tid, tkey, tlbl, mtoks, is_def, s_ord, tow_title, tow_cv, tow_icon, pa_desc in tier_specs:
        tiers.append(
            SimpleNamespace(
                id=tid,
                tier_key=tkey,
                label=tlbl,
                display_title=None,
                display_description=None,
                match_tokens=mtoks,
                is_default_fallback=is_def,
                sort_order=s_ord,
                effects=[
                    SimpleNamespace(
                        id=f"eff-tow-{tid}",
                        target_concept_id="c-towing",
                        effect_type="upgrade_to_box2",
                        display_title=tow_title,
                        display_value="",
                        display_description=f"24/7 towing ({tlbl}).",
                        icon_hint=tow_icon,
                        comparison_value=tow_cv,
                        show_unchecked_in_box2=(tkey == "plan_4"),
                        sort_order=10,
                    ),
                    SimpleNamespace(
                        id=f"eff-pa-{tid}",
                        target_concept_id="c-pa-cov",
                        effect_type="upgrade_to_box2",
                        display_title="PA Coverage",
                        display_value="",
                        display_description=pa_desc,
                        icon_hint="pa",
                        comparison_value="",
                        show_unchecked_in_box2=False,
                        sort_order=20,
                    ),
                ],
            )
        )

    bundle = SimpleNamespace(
        id="b-stmb-pa",
        bundle_key="stmb-motor-pa-plus",
        name="Motor PA Plus",
        primary_concept_id="c-pa-bundle",
        trigger_concept_ids=["c-pa-bundle"],
        match_aliases=["motor pa plus", "motor pa"],
        catalog_scope=None,
        force_box2=True,
        has_plan_tiers=True,
        is_active=True,
        sort_order=10,
        tiers=tiers,
    )

    # Ensure Pass 3 tier matcher still matches towing distances cleanly and ignores PA effect
    matched_t3, unc_t3 = match_tier_from_text(bundle, "Motor PA Plus 300 km")
    assert matched_t3.tier_key == "plan_3" and unc_t3 is False

    sel_towing = _make_selection("s-towing", "c-towing", "o-towing", "current", "included")
    sel_pa_cov = _make_selection("s-pa-cov", "c-pa-cov", "o-pa-cov", "current", "included")

    # 1. Standard STMB (Motor PA Plus unselected) -> Box 1 has Towing 50km & PA Coverage (RM15,000 in desc); Box 2 has NO PA Coverage
    res_std = resolve_benefit_cards(
        selections=[sel_towing, sel_pa_cov],
        offerings=[o_towing, o_pa_cov, o_pa_bundle],
        concepts=[c_towing, c_pa_cov, c_pa_bundle],
        relations=[],
        facets=[],
        company_bundles=[bundle],
    )
    free_std = extract_free_coverage_items(res_std["current_benefits"], insurer_name="Takaful Malaysia")
    assert any("50 km" in fi["title"] for fi in free_std)
    pa_free = next(fi for fi in free_std if fi["title"] == "PA Coverage")
    assert "RM15,000" in pa_free["description"]
    assert "RM15,000" not in pa_free["title"]

    matrix_std = build_unified_matrix_cards(
        res_std["current_benefits"],
        res_std["available_addons"],
        fill_to_slots=8,
        insurer_name="Takaful Malaysia",
    )
    assert not any(c["concept_key"] == "pa-coverage" for c in matrix_std)

    # 2. Motor PA Plus Plan 1-4 selected -> Box 1 hides BOTH Towing and PA Coverage; Box 2 groups Motor PA Plus -> Towing -> PA Coverage
    for tier_id, expected_tow_title, expected_rm in [
        ("t1", "Towing Assistance (100 km)", "RM20,000"),
        ("t2", "Towing Assistance (200 km)", "RM30,000"),
        ("t3", "Towing Assistance (300 km)", "RM40,000"),
        ("t4", "Unlimited Towing Assistance", "RM85,000"),
    ]:
        sel_bundle = _make_selection(
            "s-bundle",
            "c-pa-bundle",
            "o-pa-bundle",
            "current",
            "paid",
            price={"amount": "75.00", "currency": "MYR"},
        )
        sel_bundle.bundle_tier_id = tier_id
        res_up = resolve_benefit_cards(
            selections=[sel_towing, sel_pa_cov, sel_bundle],
            offerings=[o_towing, o_pa_cov, o_pa_bundle],
            concepts=[c_towing, c_pa_cov, c_pa_bundle],
            relations=[],
            facets=[],
            company_bundles=[bundle],
        )
        free_up = extract_free_coverage_items(res_up["current_benefits"], insurer_name="Takaful Malaysia")
        assert not any("towing" in fi["title"].lower() for fi in free_up)
        assert not any("pa coverage" in fi["title"].lower() for fi in free_up)

        matrix_up = build_unified_matrix_cards(
            res_up["current_benefits"],
            res_up["available_addons"],
            fill_to_slots=8,
            insurer_name="Takaful Malaysia",
        )
        idx_parent = next(i for i, c in enumerate(matrix_up) if c["concept_key"] == "motor-pa-plus")
        idx_tow = next(i for i, c in enumerate(matrix_up) if c["concept_key"] == "towing")
        idx_pa = next(i for i, c in enumerate(matrix_up) if c["concept_key"] == "pa-coverage")

        assert idx_tow == idx_parent + 1
        assert idx_pa == idx_parent + 2
        assert matrix_up[idx_tow]["title"] == expected_tow_title
        assert matrix_up[idx_pa]["title"] == "PA Coverage"
        assert matrix_up[idx_pa]["value"] == ""
        assert expected_rm in matrix_up[idx_pa]["description"]
        assert matrix_up[idx_pa]["cost_status"] == "bundle_included"
        assert matrix_up[idx_pa]["price"] is None

    # 3. Pre-migration draft with legacy `accidental-death` in current:
    #    - With PA Coverage active and Motor PA Plus OFF -> Box 1 deduplicates legacy accidental-death
    #    - With Motor PA Plus ON + hide_from_box1 effect on accidental-death -> Box 1 hides both PA cards
    c_ad = _make_concept("c-ad", "accidental-death", "Personal Accident Cover", "Legacy RM15,000 cover.")
    o_ad = _make_offering("o-ad", "c-ad", "taka-def-personal-accident", "base", "included", "", "Legacy RM15,000 cover.", 16)
    sel_ad = _make_selection("s-ad", "c-ad", "o-ad", "current", "included")
    for tier_obj in tiers:
        tier_obj.effects.append(
            SimpleNamespace(
                id=f"eff-hide-ad-{tier_obj.id}",
                target_concept_id="c-ad",
                effect_type="hide_from_box1",
                display_title="",
                display_value="",
                display_description="",
                icon_hint="pa",
                comparison_value="",
                show_unchecked_in_box2=False,
                sort_order=30,
            )
        )

    res_legacy_std = resolve_benefit_cards(
        selections=[sel_towing, sel_pa_cov, sel_ad],
        offerings=[o_towing, o_pa_cov, o_ad, o_pa_bundle],
        concepts=[c_towing, c_pa_cov, c_ad, c_pa_bundle],
        relations=[],
        facets=[],
        company_bundles=[bundle],
    )
    free_legacy_std = extract_free_coverage_items(res_legacy_std["current_benefits"], insurer_name="Takaful Malaysia")
    pa_titles_std = [fi["title"] for fi in free_legacy_std if "pa" in fi["title"].lower() or "accident" in fi["title"].lower()]
    assert pa_titles_std == ["PA Coverage"]

    sel_bundle_p4 = _make_selection("s-bundle-p4", "c-pa-bundle", "o-pa-bundle", "current", "paid", price={"amount": "75.00", "currency": "MYR"})
    sel_bundle_p4.bundle_tier_id = "t4"
    res_legacy_up = resolve_benefit_cards(
        selections=[sel_towing, sel_pa_cov, sel_ad, sel_bundle_p4],
        offerings=[o_towing, o_pa_cov, o_ad, o_pa_bundle],
        concepts=[c_towing, c_pa_cov, c_ad, c_pa_bundle],
        relations=[],
        facets=[],
        company_bundles=[bundle],
    )
    free_legacy_up = extract_free_coverage_items(res_legacy_up["current_benefits"], insurer_name="Takaful Malaysia")
    assert not any("accident" in fi["title"].lower() or "pa coverage" in fi["title"].lower() or "towing" in fi["title"].lower() for fi in free_legacy_up)
    matrix_legacy_up = build_unified_matrix_cards(
        res_legacy_up["current_benefits"],
        res_legacy_up["available_addons"],
        fill_to_slots=8,
        insurer_name="Takaful Malaysia",
    )
    idx_p = next(i for i, c in enumerate(matrix_legacy_up) if c["concept_key"] == "motor-pa-plus")
    assert matrix_legacy_up[idx_p + 1]["concept_key"] == "towing"
    assert matrix_legacy_up[idx_p + 2]["concept_key"] == "pa-coverage"
    assert "RM85,000" in matrix_legacy_up[idx_p + 2]["description"]


def test_stmb_pa_coverage_excluded_for_commercial_motorcycle_and_tpo():
    """PA Coverage in Box 1 is excluded for Commercial/Lorry, Motorcycle, and Third Party Only."""
    benefits = [
        {"concept_key": "pa-coverage", "title": "PA Coverage", "description": "Complimentary RM15,000 personal accident cover.", "cost_status": "included"},
        {"concept_key": "all-drivers", "title": "All Drivers", "description": "All authorized drivers covered.", "cost_status": "included"},
    ]
    car_items = extract_free_coverage_items(benefits, insurer_name="STMB", vehicle_type="Car", fields={"coverage_type": {"value": "Comprehensive"}})
    assert any(i["title"] == "PA Coverage" for i in car_items)

    for vt, cov in [("Lorry", "Comprehensive"), ("Motorcycle", "Comprehensive"), ("Car", "Third Party Only")]:
        items = extract_free_coverage_items(benefits, insurer_name="STMB", vehicle_type=vt, fields={"coverage_type": {"value": cov}})
        assert not any(i["title"] == "PA Coverage" for i in items), f"PA Coverage should be hidden for {vt} / {cov}"


def test_design2_free8_variants_and_existing_templates_untouched():
    """New 8-Free Design 2 template configs render 8 free items + 16/20/0 add-ons with right-rail checkboxes,
    while all 4 existing Design 2 templates keep their exact untouched configs and 6/24 bottom-checkbox rendering.
    """
    from app.rendering.template_renderer_design2 import render_design2_html
    from app.services.master_template_service import (
        motor_modern_design_2_config,
        motor_modern_design_2_en_config,
        motor_modern_design_2_free8_addon16_config,
        motor_modern_design_2_free8_addon16_en_config,
        motor_modern_design_2_free8_addon20_config,
        motor_modern_design_2_free8_tpo_config,
        motor_modern_design_2_tpo_compact_config,
        motor_modern_design_2_tpo_compact_en_config,
    )

    # 1. Existing 4 templates remain untouched (no max_free_items / max_addon_slots / checkbox_layout keys)
    for fn in (
        motor_modern_design_2_config,
        motor_modern_design_2_en_config,
        motor_modern_design_2_tpo_compact_config,
        motor_modern_design_2_tpo_compact_en_config,
    ):
        cfg = fn()
        assert "max_free_items" not in cfg
        assert "max_addon_slots" not in cfg
        assert "checkbox_layout" not in cfg

    current_benefits = [
        {"concept_key": f"free-{i}", "title": f"Free Perk {i}", "description": f"Complimentary perk description {i}.", "cost_status": "included"}
        for i in range(1, 9)
    ]
    ctx = {"current_benefits": current_benefits, "available_addons": [], "fill_to_slots": 24, "is_sample": True}

    html_default = render_design2_html({}, template_config=motor_modern_design_2_config(), render_context=ctx)
    assert "Free Perk 6" in html_default
    assert "Free Perk 7" not in html_default
    assert "min-height: 68px;" in html_default
    assert ">24</div>" in html_default

    # 2. New 4 templates render exact capacities and right-rail cards
    cfg_16 = motor_modern_design_2_free8_addon16_config()
    html_16 = render_design2_html({}, template_config=cfg_16, render_context=ctx)
    assert "Free Perk 8" in html_16
    assert "min-height: 54px;" in html_16
    assert ">16</div>" in html_16
    assert ">17</div>" not in html_16
    assert "车辆资料" in html_16

    cfg_16_en = motor_modern_design_2_free8_addon16_en_config()
    html_16_en = render_design2_html({}, template_config=cfg_16_en, render_context=ctx)
    assert "Free Perk 8" in html_16_en
    assert ">16</div>" in html_16_en
    assert ">17</div>" not in html_16_en
    assert "车辆资料" not in html_16_en

    cfg_20 = motor_modern_design_2_free8_addon20_config()
    html_20 = render_design2_html({}, template_config=cfg_20, render_context=ctx)
    assert "Free Perk 8" in html_20
    assert ">20</div>" in html_20
    assert ">21</div>" not in html_20

    cfg_tpo = motor_modern_design_2_free8_tpo_config()
    html_tpo = render_design2_html({}, template_config=cfg_tpo, render_context=ctx)
    assert "Free Perk 8" in html_tpo
    assert "height: 640px;" in html_tpo
    assert "Add-On" not in html_tpo


def test_custom_towing_benefit_persists_on_motorcycle_lorry_and_private_car():
    """User-added custom benefits (e.g. 'Emergency Towing Assistance (RM500)') must survive
    save, reload, resolve_benefit_cards, Box 1 extraction, and Box 2 matrix rendering across
    Motorcycle, Commercial/Lorry, Private Car (even with seeded Towing), and MMIP quotes.
    """
    from types import SimpleNamespace
    from app.services import workspace_patch_service as wps

    custom_label = "Emergency Towing Assistance (RM500)"
    custom_desc = "Emergency accident and breakdown towing assistance up to RM500."

    # 1. _apply_custom_benefit does NOT auto-bind free-form custom benefits to BenefitConcept by label
    added_rows = []
    class _FakeDb:
        def get(self, _model, _pk):
            return None
        def scalar(self, _stmt):
            raise AssertionError("Free-form custom benefit must not query BenefitConcept by label")
        def scalars(self, _stmt):
            return SimpleNamespace(all=lambda: [])
        def add(self, obj):
            added_rows.append(obj)
        def flush(self):
            pass

    fake_draft = SimpleNamespace(id="draft-1", company_id=None)
    fake_user = SimpleNamespace(id="user-1")
    _, sel_created = wps._apply_custom_benefit(
        _FakeDb(),
        fake_draft,
        fake_user,
        {
            "op": "create_custom_benefit",
            "selection_key": "custom:towing-rm500",
            "label": custom_label,
            "description": custom_desc,
            "typed_value": {"type": "text", "display_text": "", "hide_limit": True},
            "cost_status": "included",
            "state": "current",
        },
    )
    assert sel_created.item_kind == "custom"
    assert sel_created.concept_id is None
    assert sel_created.label_override == custom_label
    assert (sel_created.typed_value_override or {}).get("description") == custom_desc

    # 2. resolve_benefit_cards preserves custom towing in Box 1, Box 2 ticked, and Box 2 optional
    #    even when is_towing_excluded=True (Motorcycle / Commercial / Lorry)
    c_towing = _make_concept("c-towing", "towing", "Emergency Towing Assistance", "Standard towing")
    o_towing = _make_offering("o-towing", "c-towing", "etiqa-towing", "base", "included", "200 km", "24/7 towing up to 200 km.", 10)
    sel_seeded_towing = _make_selection("s-seeded-towing", "c-towing", "o-towing", "current", "included")

    bet_hidden_ctx = {"placement": "hidden", "is_commercial_or_moto": True}

    def _make_custom_sel(sel_id, state, cost_status, price=None):
        return SimpleNamespace(
            id=sel_id,
            selection_key=f"custom:{sel_id}",
            concept_id=None,
            catalog_offering_id=None,
            item_kind="custom",
            state=state,
            cost_status=cost_status,
            label_override=custom_label,
            typed_value_override={"type": "text", "display_text": "", "hide_limit": True, "description": custom_desc},
            evidence_snapshot={"source": "manual", "manually_edited": True},
            price=price,
            sort_order=20,
            package_plan_id=None,
        )

    for state, cost_status, price, bucket in [
        ("current", "included", None, "current_benefits"),
        ("current", "paid", {"amount": "50.00", "currency": "MYR"}, "current_benefits"),
        ("available_addon", "paid", {"amount": "50.00", "currency": "MYR"}, "available_addons"),
    ]:
        csel = _make_custom_sel(f"uuid-{state}-{cost_status}", state, cost_status, price=price)
        resolved = resolve_benefit_cards(
            selections=[sel_seeded_towing, csel],
            offerings=[o_towing],
            concepts=[c_towing],
            relations=[],
            facets=[],
            is_towing_excluded=True,
            betterment_policy_context=bet_hidden_ctx,
        )
        # Seeded towing MUST still be excluded on Moto/Lorry
        assert not any(c.get("selection_id") == "s-seeded-towing" for c in resolved["current_benefits"])
        # Custom towing MUST survive with exact label, description, and is_custom=True
        found = next((c for c in resolved[bucket] if c.get("selection_id") == csel.id), None)
        assert found is not None, f"Custom benefit vanished from {bucket} ({state}/{cost_status})"
        assert found["is_custom"] is True
        assert found["label"] == custom_label
        assert found["description"] == custom_desc

    # 3. Unified addon engine (Box 1 & Box 2) preserves exact custom title & description on Moto, Lorry, Car, and MMIP
    box1_custom = {
        "card_key": "uuid-1:custom:uuid-1:parent",
        "selection_id": "uuid-1",
        "offering_id": "custom:uuid-1",
        "offering_key": "custom:uuid-1",
        "concept_key": "custom:towing-rm500",
        "label": custom_label,
        "description": custom_desc,
        "value": "",
        "hide_coverage": True,
        "cost_status": "included",
        "is_extra": False,
        "is_custom": True,
    }
    seeded_box1 = {
        "card_key": "s-seeded-towing:o-towing:parent",
        "selection_id": "s-seeded-towing",
        "offering_id": "o-towing",
        "concept_key": "towing",
        "label": "Emergency Towing Assistance",
        "description": "24/7 towing up to 200 km.",
        "value": "200 km",
        "cost_status": "included",
        "is_extra": False,
    }
    for vt, ins in [("Motorcycle", "Etiqa"), ("Lorry", "Etiqa"), ("Car", "Etiqa"), ("Car", "MMIP")]:
        free_items = extract_free_coverage_items([seeded_box1, box1_custom], insurer_name=ins, vehicle_type=vt, limit=8)
        matched = next((fi for fi in free_items if fi["title"] == custom_label), None)
        assert matched is not None, f"Box 1 dropped custom towing for {vt}/{ins}: {free_items}"
        assert matched["description"] == custom_desc

    box2_custom_ticked = {
        **box1_custom,
        "cost_status": "paid",
        "is_extra": True,
        "price": {"amount": "50.00", "currency": "MYR"},
    }
    for vt, ins in [("Motorcycle", "Etiqa"), ("Lorry", "Etiqa"), ("Car", "Etiqa"), ("Car", "MMIP")]:
        matrix = build_unified_matrix_cards(
            active_benefits=[seeded_box1, box2_custom_ticked],
            available_addons=[],
            insurer_name=ins,
            vehicle_type=vt,
        )
        matched = next((c for c in matrix if c["title"] == custom_label), None)
        assert matched is not None, f"Box 2 dropped custom towing for {vt}/{ins}: {matrix}"
        assert matched["is_selected"] is True
        assert matched["is_custom"] is True
        assert matched["description"] == custom_desc
        assert matched["icon_hint"] == "towing"

    # Optional Box 2 custom benefit on Motorcycle
    box2_custom_opt = {
        **box2_custom_ticked,
        "selection_id": "uuid-opt",
        "card_key": "uuid-opt:custom:uuid-opt:parent",
        "offering_id": "custom:uuid-opt",
    }
    matrix_opt = build_unified_matrix_cards(
        active_benefits=[],
        available_addons=[box2_custom_opt],
        insurer_name="Etiqa",
        vehicle_type="Motorcycle",
    )
    matched_opt = next((c for c in matrix_opt if c["title"] == custom_label), None)
    assert matched_opt is not None
    assert matched_opt["is_selected"] is False
    assert matched_opt["description"] == custom_desc







