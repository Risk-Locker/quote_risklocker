from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.extraction.windscreen_scraper import parse_windscreen2u_html
from app.models.tables import Base, CompanyBenefitConfig
from app.rendering.render_context import resolve_benefit_cards
from app.rendering.unified_addon_engine import build_unified_matrix_cards
from app.services.formula_evaluator import (
    evaluate_cart_tariff,
    evaluate_formula,
    extract_evaluation_context,
)
from app.services.windscreen_catalog_service import (
    lookup_windscreen_coverage,
    lookup_windscreen_coverage_detailed,
    resolve_draft_windscreen_context,
    sync_windscreen_price_catalog,
)


def test_safe_math_evaluation():
    context = {"vehicle_sum_insured": 50000.0, "total_seats": 5.0}

    assert evaluate_formula("0.0025 * vehicle_sum_insured", context) == 125.0
    assert evaluate_formula("5.00 * (total_seats - 1)", context) == 20.0
    assert evaluate_formula("min(0.05 * vehicle_sum_insured, 5000.00)", context) == 2500.0
    assert evaluate_formula("max(10.0, 5.0)", context) == 10.0
    assert evaluate_formula("round(10.556, 2)", context) == Decimal("10.56")


def test_symbolic_tokens():
    assert evaluate_formula("statutory_unlimited", {}) == "Statutory Unlimited"
    assert evaluate_formula("100%_waiver", {}) == "100% Waiver"
    assert evaluate_formula("unlimited", {}) == "Unlimited"


def test_extract_evaluation_context():
    draft = {
        "vehicle_sum_insured": "RM 60,000",
        "total_seats": "7",
        "base_tp_premium": "165.50",
        "windscreen_sum_insured": "RM 1,200",
    }

    context = extract_evaluation_context(draft)
    assert context["vehicle_sum_insured"] == 60000.0
    assert context["total_seats"] == 7.0
    assert context["base_tp_premium"] == 165.5
    assert context["windscreen_sum_insured"] == 1200.0
    assert context["period_months"] == 12.0


def test_extract_evaluation_context_zero_windscreen_fallback():
    draft = {
        "market_value": "45000",
        "seating_capacity": "2",
        "basic_premium": "RM 200",
    }

    context = extract_evaluation_context(draft)
    assert context["vehicle_sum_insured"] == 45000.0
    assert context["total_seats"] == 2.0
    assert context["base_tp_premium"] == 200.0
    assert "windscreen_sum_insured" not in context
    assert "windscreen_sum_covered" not in context
    assert evaluate_formula("windscreen_sum_insured", context) is None
    assert evaluate_formula("0.15 * windscreen_sum_insured", context) is None


def test_evaluate_cart_tariff():
    context = {"rate": 200.0, "days": 7.0}
    assert evaluate_formula("evaluate_cart_tariff(rate, days)", context) == 1400.0


_SAMPLE_WINDSCREEN2U_HTML = """
<h2>How we calculate your recommended windscreen coverage</h2>
<table>
  <tr><th>Part</th><th>Amount (RM)</th></tr>
  <tr><td>Moulding</td><td>150</td></tr>
</table>
<h3>Perodua Windscreen Price List 2026</h3>
<table>
  <tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>
  <tr><td>Perodua Myvi (2011-2018)</td><td>600</td><td>90</td></tr>
  <tr><td>Perodua Myvi (2018+)</td><td>800</td><td>120</td></tr>
  <tr><td>Perodua Myvi (Camera) (2018-2021)</td><td>1000</td><td>150</td></tr>
  <tr><td>Perodua Bezza</td><td>700</td><td>105</td></tr>
  <tr><td>Perodua Bezza (Camera)</td><td>1000</td><td>150</td></tr>
</table>
<h3>Proton Windscreen Price List 2026</h3>
<table>
  <tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>
  <tr><td>Proton Exora</td><td>800</td><td>375</td></tr>
  <tr><td>"Proton X50 Standard, Executive"</td><td>2,250</td><td>337.50</td></tr>
  <tr><td>Proton X50 Premium (Camera)</td><td>2,300</td><td>345</td></tr>
  <tr><td>Proton X90</td><td>3,000</td><td>450</td></tr>
</table>
<h3>Honda Windscreen Price List 2026</h3>
<table>
  <tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>
  <tr><td>Honda City GM6/T9A (2014-2020)</td><td>1200</td><td>180</td></tr>
  <tr><td>Honda City GN (2020+)</td><td>1500</td><td>225</td></tr>
  <tr><td>Honda City GN (2020+) with Honda SENSING</td><td>2250</td><td>337.50</td></tr>
</table>
<h3>Toyota Windscreen Price List 2026</h3>
<table>
  <tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>
  <tr><td>Toyota Hilux (Variants)</td><td>1000-2000</td><td>150-300</td></tr>
  <tr><td>Toyota Vios (2014-2018)</td><td>1000</td><td>150</td></tr>
  <tr><td>Toyota Vios (2018-2022)</td><td>1500</td><td>225</td></tr>
</table>
<h3>Citroën Windscreen Price List 2026</h3>
<table>
  <tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>
  <tr><td>Suzuki Swift (2010-2017)</td><td>1500</td><td>225</td></tr>
  <tr><td>Suzuki Swift (2010-2017)</td><td>1500</td><td>225</td></tr>
</table>
<h3>Mazda Windscreen Price List 2026</h3>
<table>
  <tr><th>Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>
  <tr><td>Mazda3 (2008-2013)</td><td>2500</td><td>375</td></tr>
  <tr><td>Mazda3 (2014+)</td><td>2500</td><td>375</td></tr>
</table>
"""


def test_windscreen2u_html_parser_handles_quirks():
    rows = parse_windscreen2u_html(_SAMPLE_WINDSCREEN2U_HTML)
    by_label = {r["raw_model_label"]: r for r in rows}

    # Summary table skipped, duplicate Suzuki row deduplicated, Table 17 Suzuki prefix respected
    assert "Moulding" not in by_label
    assert len([r for r in rows if r["brand"] == "Suzuki"]) == 1
    assert by_label["Suzuki Swift (2010-2017)"]["brand_key"] == "suzuki"

    # Quoted row cleaned and variant tags extracted
    x50_std = by_label["Proton X50 Standard, Executive"]
    assert x50_std["normalized_model"] == "x50"
    assert x50_std["coverage_min"] == Decimal("2250.00")
    assert "standard" in x50_std["variant_tags"]

    # Range row marked is_range=True
    hilux = by_label["Toyota Hilux (Variants)"]
    assert hilux["is_range"] is True
    assert hilux["coverage_min"] == Decimal("1000.00")
    assert hilux["coverage_max"] == Decimal("2000.00")

    # Chassis codes extracted
    city_gm6 = by_label["Honda City GM6/T9A (2014-2020)"]
    assert city_gm6["year_from"] == 2014 and city_gm6["year_to"] == 2020
    assert set(city_gm6["chassis_codes"]) >= {"gm6", "t9a"}


def test_windscreen2u_strict_lookup_zero_fallback():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    # Expand sample to >= 50 rows for sync safety threshold
    filler = "\n".join(
        f"<tr><td>Proton Model{i}</td><td>1000</td><td>150</td></tr>" for i in range(45)
    )
    html_full = _SAMPLE_WINDSCREEN2U_HTML + f"<h3>Proton Windscreen Price List 2026</h3><table><tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>{filler}</table>"

    with Session(engine) as db:
        summary = sync_windscreen_price_catalog(db, html_text=html_full)
        assert summary["parsed_count"] >= 50

        # 1. Unambiguous match + backend 15% calculation (even on Exora which has typo 375 on website!)
        exora = lookup_windscreen_coverage(db, brand="Proton", model="Exora", manufacture_year=2016, vehicle_type="Private Car")
        assert exora is not None
        assert exora.coverage_amount == Decimal("800.00")
        assert exora.premium_amount == Decimal("120.00")

        # 2. Ambiguous camera vs non-camera -> None
        assert lookup_windscreen_coverage(db, brand="Perodua", model="Myvi", manufacture_year=2020) is None
        assert lookup_windscreen_coverage(db, brand="Perodua", model="Bezza", manufacture_year=2021) is None
        assert lookup_windscreen_coverage(db, brand="Proton", model="X50", manufacture_year=2023) is None
        assert lookup_windscreen_coverage(db, brand="Honda", model="City", manufacture_year=2022) is None

        # 3. Missing year on year-split model with differing prices -> None
        assert lookup_windscreen_coverage(db, brand="Perodua", model="Myvi", manufacture_year=None) is None

        # 4. Overlapping boundary year (2018 matches 2014-2018=1000 and 2018-2022=1500) -> None
        assert lookup_windscreen_coverage(db, brand="Toyota", model="Vios", manufacture_year=2018) is None

        # 5. Range row -> None
        assert lookup_windscreen_coverage(db, brand="Toyota", model="Hilux", manufacture_year=2022) is None

        # 6. Explicit variant disambiguation -> exact match
        city_sensing = lookup_windscreen_coverage(db, brand="Honda", model="City 1.5L with Honda SENSING", manufacture_year=2022)
        assert city_sensing is not None
        assert city_sensing.coverage_amount == Decimal("2250.00")
        assert city_sensing.premium_amount == Decimal("337.50")

        x50_prem = lookup_windscreen_coverage(db, brand="Proton", model="X50 Premium", manufacture_year=2023)
        assert x50_prem is not None and x50_prem.coverage_amount == Decimal("2300.00")

        # 7. Year-split rows with identical price remain unambiguous even without year
        m3 = lookup_windscreen_coverage(db, brand="Mazda", model="Mazda3", manufacture_year=None)
        assert m3 is not None and m3.coverage_amount == Decimal("2500.00")

        # 8. Motorcycle / Lorry / Unknown -> None
        assert lookup_windscreen_coverage(db, brand="Proton", model="Exora", manufacture_year=2016, vehicle_type="Motorcycle") is None
        assert lookup_windscreen_coverage(db, brand="Proton", model="Exora", manufacture_year=2016, vehicle_type="Lorry") is None
        assert lookup_windscreen_coverage(db, brand="Unknown", model="MysteryCar", manufacture_year=2020) is None


def test_render_context_zero_fallback_and_no_15pct_vsi_leak():
    """Verify missing windscreen suppresses catalog RM 1,000 defaults and NEVER computes 15% of vehicle_sum_insured."""
    c_ws = SimpleNamespace(id="c-ws", concept_key="windscreen", label="Windscreen Coverage", description="", status="active", default_asset_id=None, display_overrides={})
    o_ws = SimpleNamespace(
        id="o-ws",
        concept_id="c-ws",
        offering_key="ws-opt",
        offering_kind="optional",
        role="addon_option",
        label_override=None,
        description_override=None,
        display_value="RM 1,000",
        typed_value={"type": "custom", "display_text": "RM 1,000"},
        optional_price=None,
        presentation_facet_ids=[],
        status="active",
        sort_order=10,
    )
    sel_ws = SimpleNamespace(
        id="s-ws",
        selection_key="ws-opt",
        concept_id="c-ws",
        catalog_offering_id="o-ws",
        state="available_addon",
        cost_status="paid",
        price=None,
        typed_value_override=None,
        label_override=None,
        description_override=None,
        evidence_snapshot={},
        source_kind="catalog",
        source=None,
        item_kind="catalog",
        package_plan_id=None,
        sort_order=10,
    )
    cfg_ws = CompanyBenefitConfig(
        id="cfg-1",
        company_id="comp-allianz",
        profile_id="prof-1",
        concept_id="c-ws",
        baseline_cost="15% of Sum Covered",
        is_enabled=True,
    )

    # Case 1: Unknown windscreen + VSI = 100,000 + "15% of Sum Covered" -> MUST NOT compute 15,000 or show RM 1,000!
    ctx_unknown = extract_evaluation_context({"vehicle_sum_insured": "100000"})
    res_unknown = resolve_benefit_cards(
        selections=[sel_ws],
        offerings=[o_ws],
        concepts=[c_ws],
        relations=[],
        facets=[],
        eval_context=ctx_unknown,
        insurer_catalog=[],  # Allianz (not QBE/Etiqa)
        company_configs=[cfg_ws],
        windscreen_meta={"source": None},
    )
    card_u = res_unknown["available_addons"][0]
    assert card_u["value"] == ""
    assert card_u["price"] is None
    assert card_u["value_source"] is None

    # Case 2: Unselected available_addon Windscreen card MUST stay blank even if auto_calc metadata exists
    ctx_auto = extract_evaluation_context({"vehicle_sum_insured": "100000"}, auto_windscreen_amount=Decimal("1500.00"))
    res_unselected_auto = resolve_benefit_cards(
        selections=[sel_ws],
        offerings=[o_ws],
        concepts=[c_ws],
        relations=[],
        facets=[],
        eval_context=ctx_auto,
        insurer_catalog=[],
        company_configs=[cfg_ws],
        windscreen_meta={"source": "auto_calc", "matched_label": "Honda City GN (2020+)"},
    )
    card_unselected = res_unselected_auto["available_addons"][0]
    assert card_unselected["value"] == ""
    assert card_unselected["price"] is None
    assert card_unselected["value_source"] is None

    # Case 2b: Active (state='current') Windscreen selection missing amount (Case A) -> auto_calc fills RM 1,500.00 & RM 225.00
    sel_ws_active = SimpleNamespace(**{**sel_ws.__dict__, "state": "current", "cost_status": "paid"})
    res_auto = resolve_benefit_cards(
        selections=[sel_ws_active],
        offerings=[o_ws],
        concepts=[c_ws],
        relations=[],
        facets=[],
        eval_context=ctx_auto,
        insurer_catalog=[],
        company_configs=[cfg_ws],
        windscreen_meta={"source": "auto_calc", "matched_label": "Honda City GN (2020+)"},
    )
    card_a = res_auto["current_benefits"][0]
    assert card_a["value"] == "RM 1,500.00"
    assert card_a["price"]["amount"] == Decimal("225.00")
    assert card_a["is_detected"] is False
    assert card_a["value_source"] == "auto_calc"
    assert "Honda City GN" in (card_a["auto_calc_detail"] or "")

    # Customer-facing matrix output MUST NOT contain internal provenance tags
    matrix = build_unified_matrix_cards(res_auto["current_benefits"], [], fill_to_slots=8, insurer_name="Allianz")
    ws_matrix = next(item for item in matrix if item["id"] == "windscreen")
    assert ws_matrix["value"] == "RM 1,500.00"
    assert "value_source" not in ws_matrix
    assert "auto_calc_detail" not in ws_matrix
    assert "auto calc" not in str(ws_matrix).lower()
    assert "detected" not in str(ws_matrix).lower()

    # Case 3: Detected from quotation
    sel_det = SimpleNamespace(**{**sel_ws.__dict__, "source_kind": "extracted", "evidence_snapshot": {"source": "extracted", "coverage_limit": "RM 2,000"}})
    res_det = resolve_benefit_cards(
        selections=[sel_det],
        offerings=[o_ws],
        concepts=[c_ws],
        relations=[],
        facets=[],
        eval_context=extract_evaluation_context({"vehicle_sum_insured": "100000", "windscreen_sum_insured": "2000"}),
        insurer_catalog=[],
        company_configs=[cfg_ws],
        windscreen_meta={"source": "detected"},
    )
    card_d = res_det["available_addons"][0]
    assert card_d["is_detected"] is True
    assert card_d["value_source"] == "detected"


def test_resolve_draft_windscreen_context_case_a_gate_and_motorcycle_exclusion():
    """Windscreen2U never runs on drafts without windscreen mention, and motorcycles exclude windscreen matrix slot."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    filler = "\n".join(
        f"<tr><td>Proton Model{i}</td><td>1000</td><td>150</td></tr>" for i in range(45)
    )
    html_full = _SAMPLE_WINDSCREEN2U_HTML + f"<h3>Proton Windscreen Price List 2026</h3><table><tr><th>Car Model</th><th>Coverage Value (RM)</th><th>Price to Pay (RM)</th></tr>{filler}</table>"

    with Session(engine) as db:
        sync_windscreen_price_catalog(db, html_text=html_full)

        # 1. Draft with NO windscreen mention -> source is None, windscreen_sum_insured absent from eval_context
        draft_no_ws = SimpleNamespace(
            id="d-no-ws",
            fields={"car_brand": {"value": "Proton"}, "car_model": {"value": "Exora"}, "year_of_manufacture": {"value": "2016"}},
            product=SimpleNamespace(name="Private Car"),
        )
        ctx_none, meta_none = resolve_draft_windscreen_context(db, draft_no_ws, extras_list=[], selections=[])
        assert meta_none["source"] is None
        assert "windscreen_sum_insured" not in ctx_none

        # 2. Draft with active Windscreen selection missing amount (Case A) -> resolves via Windscreen2U
        sel_active_ws = SimpleNamespace(
            id="s-ws-active",
            concept_id=None,
            selection_key="windscreen",
            label_override="Windscreen Coverage",
            state="current",
            typed_value_override=None,
        )
        ctx_case_a, meta_case_a = resolve_draft_windscreen_context(
            db, draft_no_ws, extras_list=[], selections=[sel_active_ws]
        )
        assert meta_case_a["source"] == "auto_calc"
        assert ctx_case_a["windscreen_sum_insured"] == Decimal("800.00")

        # 3. Detailed lookup returns match & human-readable non-match reasons
        det_ok = lookup_windscreen_coverage_detailed(db, brand="Proton", model="Exora", manufacture_year=2016)
        assert det_ok["matched"] is True and det_ok["coverage_amount"] == Decimal("800.00")

        det_ambig = lookup_windscreen_coverage_detailed(db, brand="Perodua", model="Myvi", manufacture_year=2020)
        assert det_ambig["matched"] is False and "Multiple variants" in (det_ambig["reason"] or "")

        det_moto = lookup_windscreen_coverage_detailed(db, brand="Proton", model="Exora", vehicle_type="Motorcycle")
        assert det_moto["matched"] is False and "motorcycle" in (det_moto["reason"] or "").lower()

    # 4. Motorcycle Design 2 matrix excludes windscreen even with fill_to_slots=8
    moto_matrix = build_unified_matrix_cards(
        [], [], fill_to_slots=8, insurer_name="Etiqa", vehicle_type="Motorcycle", car_model="Yamaha Y15ZR"
    )
    assert all(card["id"] != "windscreen" for card in moto_matrix)
