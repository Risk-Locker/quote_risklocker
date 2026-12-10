"""Unit tests for Waiver of Betterment Underwriting and Matrix Display Rules."""

import pytest
from app.rendering.unified_addon_engine import (
    build_unified_matrix_cards,
    format_addon_value,
    CANONICAL_24_CATALOG,
)
from app.services.marketing_comparison.ncd_evaluator import evaluate_betterment_rules


def test_canonical_betterment_default_value():
    betterment = next((item for item in CANONICAL_24_CATALOG if item["id"] == "betterment"), None)
    assert betterment is not None
    assert betterment["default_value"] == ""
    assert "RM" not in betterment["default_value"]


def test_format_addon_value_suppresses_rm_for_betterment():
    # Design 2 Waiver of Betterment displays no percentage or year cap value
    assert format_addon_value("betterment", "RM 120.00") == ""
    assert format_addon_value("betterment", "RM 150.00") == ""
    assert format_addon_value("betterment", "") == ""
    assert format_addon_value("betterment", "Up to 10 Years") == ""
    assert format_addon_value("betterment", "Betterment Waived") == ""


@pytest.mark.parametrize(
    "insurer,expected_default_value",
    [
        ("QBE", ""),
        ("QBE Insurance (Malaysia) Berhad", ""),
        ("STMB", ""),
        ("Syarikat Takaful Malaysia Am Berhad", ""),
        ("Takaful Malaysia", ""),
        ("Lonpac", ""),
        ("Lonpac Insurance Bhd", ""),
        ("Etiqa", ""),
        ("Etiqa General Insurance Berhad", ""),
        ("Allianz", ""),
        ("Zurich", ""),
        ("Berjaya Sompo", ""),
        ("AmAssurance", ""),
        ("Liberty Insurance", ""),
        ("Kurnia", ""),
    ],
)
def test_build_unified_matrix_cards_insurer_betterment_limits(insurer, expected_default_value):
    # Empty inputs with fill_to_slots=24 must NOT inject betterment automatically
    empty_cards = build_unified_matrix_cards(
        active_benefits=[],
        available_addons=[],
        insurer_name=insurer,
        fill_to_slots=24,
    )
    assert next((c for c in empty_cards if c["id"] == "betterment"), None) is None

    # Case 1: Unselected / catalog default passed via available_addons
    cards = build_unified_matrix_cards(
        active_benefits=[],
        available_addons=[{"id": "betterment", "title": "Waiver of Betterment", "value": "", "cost_status": "optional"}],
        insurer_name=insurer,
        fill_to_slots=24,
    )
    b_card = next((c for c in cards if c["id"] == "betterment"), None)
    assert b_card is not None
    assert b_card["value"] == expected_default_value
    assert "RM" not in b_card["value"]

    # Case 2: Selected with raw RM price attached (must sanitize and ignore RM)
    selected_betterment = [
        {
            "id": "betterment",
            "title": "Betterment Waiver",
            "value": "RM 135.00",
            "is_selected": True,
            "cost_status": "paid",
        }
    ]
    cards_selected = build_unified_matrix_cards(
        active_benefits=selected_betterment,
        available_addons=[],
        insurer_name=insurer,
        fill_to_slots=24,
    )
    b_sel = next((c for c in cards_selected if c["id"] == "betterment"), None)
    assert b_sel is not None
    assert b_sel["is_selected"] is True
    assert b_sel["value"] == expected_default_value
    assert "RM" not in b_sel["value"]


def test_evaluate_betterment_rules_actuarial_stability():
    # 1. Under 5 completed years -> Yes (rate is None)
    waived, rate, disp = evaluate_betterment_rules(
        quote_year=2026,
        yom=2023,
        company_name="Allianz",
        has_betterment_peril=False,
    )
    assert waived is True
    assert rate is None
    assert disp == "Yes"

    # 2. QBE Comprehensive Private <= 10 completed years -> Yes
    waived_qbe, rate_qbe, disp_qbe = evaluate_betterment_rules(
        quote_year=2026,
        yom=2018,  # 8 years
        company_name="QBE",
        has_betterment_peril=False,
    )
    assert waived_qbe is True
    assert rate_qbe is None
    assert disp_qbe == "Yes"

    # 3. STMB / Lonpac: 8 years with peril added -> Yes
    waived_stmb, rate_stmb, disp_stmb = evaluate_betterment_rules(
        quote_year=2026,
        yom=2018,  # 8 years
        company_name="STMB",
        has_betterment_peril=True,
    )
    assert waived_stmb is True
    assert rate_stmb is None
    assert disp_stmb == "Yes"

    # 4. STMB / Lonpac: 12 years with peril added -> Not Applicable (> 10 yrs)
    waived_stmb_old, rate_stmb_old, disp_stmb_old = evaluate_betterment_rules(
        quote_year=2026,
        yom=2014,  # 12 years
        company_name="STMB",
        has_betterment_peril=True,
    )
    assert waived_stmb_old is False
    assert rate_stmb_old is None
    assert disp_stmb_old == "Not Applicable"

    # 5. Etiqa / Sompo / AmAssurance: 10 years inclusive with peril -> Yes; 12 years -> Not Applicable
    waived_etiqa_10, rate_etiqa_10, disp_etiqa_10 = evaluate_betterment_rules(
        quote_year=2026,
        yom=2016,  # 10 years
        company_name="Etiqa",
        has_betterment_peril=True,
    )
    assert waived_etiqa_10 is True
    assert rate_etiqa_10 is None
    assert disp_etiqa_10 == "Yes"

    waived_etiqa_12, rate_etiqa_12, disp_etiqa_12 = evaluate_betterment_rules(
        quote_year=2026,
        yom=2014,  # 12 years
        company_name="Etiqa",
        has_betterment_peril=True,
    )
    assert waived_etiqa_12 is False
    assert rate_etiqa_12 is None
    assert disp_etiqa_12 == "Not Applicable"
