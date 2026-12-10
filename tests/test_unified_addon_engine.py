"""Unit tests for the unified float-to-top add-on engine and value formatting."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
os.environ.setdefault("APP_ENV", "test")

from app.rendering.unified_addon_engine import (
    CANONICAL_24_CATALOG,
    build_unified_matrix_cards,
    extract_free_coverage_items,
    format_addon_value,
    sort_unified_addons,
)


def test_selected_addons_float_to_top_and_renumber():
    items = [
        {"id": "betterment", "title": "Waiver of Betterment", "is_extra": False},
        {"id": "windscreen", "title": "Windscreen Coverage", "is_extra": True, "value": "RM 10,000.00"},
        {"id": "respray", "title": "Vehicle Respray Cover", "is_extra": False},
        {"id": "towing", "title": "Unlimited Towing Distance", "is_extra": True, "value": "Unlimited"},
        {"id": "all_drivers", "title": "All Drivers", "is_extra": True},
    ]

    result = sort_unified_addons(items)

    assert len(result) == 5
    assert [r["id"] for r in result[:3]] == ["windscreen", "towing", "all_drivers"]
    assert [r["id"] for r in result[3:]] == ["betterment", "respray"]

    assert result[0]["is_selected"] is True
    assert result[1]["is_selected"] is True
    assert result[2]["is_selected"] is True
    assert result[3]["is_selected"] is False
    assert result[4]["is_selected"] is False
    assert [r["serial_number"] for r in result] == ["01", "02", "03", "04", "05"]


def test_selected_ids_override():
    items = [
        {"id": "cart", "title": "Compensation for Assessed Repair Time"},
        {"id": "special_perils", "title": "Special Perils"},
        {"id": "key_care", "title": "Key Care Replacement"},
    ]
    result = sort_unified_addons(items, selected_ids={"special_perils"})

    assert result[0]["id"] == "special_perils"
    assert result[0]["is_selected"] is True
    assert result[0]["serial_number"] == "01"
    assert [r["id"] for r in result[1:]] == ["cart", "key_care"]
    assert all(r["is_selected"] is False for r in result[1:])


def test_build_unified_matrix_cards_fixed_24_grid():
    active_cards = [
        {"id": "windscreen", "label": "Windscreen Coverage", "value": "RM 10,000.00", "is_extra": True},
        {"id": "special_perils", "label": "Special Perils", "is_extra": True},
    ]

    # Pure catalog mode (default): returns strictly the genuine items without dummy filler
    matrix_pure = build_unified_matrix_cards(active_benefits=active_cards)
    assert len(matrix_pure) == 2
    assert "Windscreen" in matrix_pure[0]["title"]
    assert matrix_pure[0]["is_selected"] is True
    assert matrix_pure[0]["serial_number"] == "01"

    # Explicit fill_to_slots=24 fills remaining slots from canonical catalog
    matrix_24 = build_unified_matrix_cards(active_benefits=active_cards, fill_to_slots=24)
    assert len(matrix_24) == 24
    assert "Windscreen" in matrix_24[0]["title"]
    assert matrix_24[0]["is_selected"] is True
    assert matrix_24[0]["serial_number"] == "01"
    assert matrix_24[0]["value"] == "RM 10,000.00"
    assert matrix_24[1]["is_selected"] is True
    assert matrix_24[1]["serial_number"] == "02"
    # Unselected canonical cards fill the remaining slots 03-24
    assert all(c["is_selected"] is False for c in matrix_24[2:])

    # When zero items are provided, it also falls back to fill_to_slots canonical placeholders
    empty_matrix = build_unified_matrix_cards(fill_to_slots=24)
    assert len(empty_matrix) == 24
    assert all(c["is_selected"] is False for c in empty_matrix)


def test_lonpac_priced_available_addons_never_auto_tick():
    active_benefits = [
        {"id": "b1", "concept_key": "towing", "label": "Emergency Towing Assistance", "value": "RM 200", "is_extra": False, "cost_status": "included"},
    ]
    available_addons = [
        {"id": "a1", "concept_key": "windscreen", "label": "Windscreen Coverage", "value": "RM 1,000.0", "price": {"amount": 150.0}, "cost_status": "paid", "is_extra": True},
        {"id": "a2", "concept_key": "special_perils", "label": "Special Perils", "price": {"amount": 320.0}, "cost_status": "paid"},
        {"id": "a3", "concept_key": "cart", "label": "Compensation for Assessed Repair Time (CART)", "value": "14 Days", "price": {"amount": 200.0}},
    ]

    # In pure catalog mode, only the 3 provided available add-ons are returned
    matrix = build_unified_matrix_cards(active_benefits=active_benefits, available_addons=available_addons)
    assert len(matrix) == 3, "Catalog mode renders strictly the catalog add-ons"
    assert all(c["is_selected"] is False for c in matrix), "Lonpac basic FOC + unselected priced catalog items must NOT auto-tick"
    wind = next(c for c in matrix if c["id"] == "windscreen")
    assert wind["value"] == "RM 1,000.00"

    free = extract_free_coverage_items(active_benefits)
    assert len(free) >= 1
    assert "TOWING" in free[0]["title"].upper()


def test_format_addon_value_and_rm0_suppression():
    assert format_addon_value("RM 0") == ""
    assert format_addon_value("RM 0.00") == ""
    assert format_addon_value("0") == ""
    assert format_addon_value("Included") == ""
    assert format_addon_value("FOC") == ""
    assert format_addon_value("1000.0") == "RM 1,000.00"
    assert format_addon_value("RM 8,000") == "RM 8,000.00"
    assert format_addon_value("Waiver of betterment for up to 10 years of age") == ""
    assert format_addon_value("Unlimited") == "Unlimited"


def test_matching_safety_and_capped_at_24_slots():
    # car_repair must not accidentally match "pa" (personal_accident)
    # empty ids must never match anything
    active_benefits = [
        {"id": "", "label": "Emergency Towing Assistance", "value": "Free", "is_extra": False},
        {"id": "x1", "label": "Driver & Passenger PA", "value": "RM 0", "is_extra": True},
        {"id": "x2", "label": "Legal Defense Costs", "value": "RM 2,000", "is_extra": False, "cost_status": "included"},
    ]
    available_addons = [
        {"id": "car_repair", "label": "Car Repair Concierge"},
        {"id": "e1", "label": "Custom EV Road Hazard Protection", "description": "Extra item 1"},
        {"id": "e2", "label": "Custom Flood Telemetry Sensor", "description": "Extra item 2"},
        {"id": "e3", "label": "Custom VIP Concierge Dispatch", "description": "Extra item 3"},
        {"id": "e4", "label": "Custom Windshield Coating Rider", "description": "Extra item 4"},
        {"id": "e5", "label": "Custom Fleet Replacement Vehicle", "description": "Extra item 5"},
    ]

    matrix = build_unified_matrix_cards(active_benefits=active_benefits, available_addons=available_addons, fill_to_slots=24)
    assert len(matrix) == 24
    assert matrix[0]["id"] == "pa"
    assert matrix[0]["is_selected"] is True
    assert matrix[0]["value"] == ""  # RM 0 suppressed
    car_repair_card = next(c for c in matrix if c["id"] == "car_repair")
    assert car_repair_card["is_selected"] is False
    assert [c["serial_number"] for c in matrix] == [f"{i + 1:02d}" for i in range(24)]

    free = extract_free_coverage_items(active_benefits)
    free_titles = [f["title"] for f in free]
    assert "Legal Defense Costs" in free_titles
    assert any("EMERGENCY TOWING" in t.upper() for t in free_titles)
    assert "Driver & Passenger PA" not in free_titles


def test_more_than_24_addons_caps_at_24_and_dismisses_extras():
    # If 26 addons exist, only top 24 are shown, extras dismissed
    active_benefits = [
        {"id": "windscreen", "label": "Windscreen Coverage", "value": "RM 10,000.00", "is_extra": True},
        {"id": "special_perils", "label": "Special Perils", "is_extra": True},
    ]
    available_addons = [
        {"id": f"addon_{i}", "label": f"Addon Option {i:02d}", "description": f"Description {i}"}
        for i in range(1, 25)
    ]
    # Total = 2 active + 24 available = 26 items
    matrix = build_unified_matrix_cards(active_benefits=active_benefits, available_addons=available_addons, fill_to_slots=24)
    assert len(matrix) == 24
    assert matrix[0]["is_selected"] is True
    assert matrix[1]["is_selected"] is True
    assert matrix[0]["serial_number"] == "01"
    assert matrix[1]["serial_number"] == "02"
    assert all(c["is_selected"] is False for c in matrix[2:])
    assert matrix[-1]["serial_number"] == "24"


def test_canonical_catalog_contains_24_items():
    assert len(CANONICAL_24_CATALOG) == 24
    assert CANONICAL_24_CATALOG[0]["id"] == "windscreen"


def test_motorcycle_and_lorry_exclude_towing_and_betterment_in_quotation_and_matrix():
    """Motorcycle and Lorry must hide/exclude Towing and Waiver of Betterment everywhere in Design 2 / Quotation."""
    sample_benefits = [
        {"id": "b1", "label": "Emergency Towing Assistance", "value": "Unlimited", "is_extra": False},
        {"id": "b2", "label": "24-Hour Roadside Assistance", "value": "Free", "is_extra": False},
        {"id": "b3", "label": "Legal Defense Costs", "value": "RM 2,000", "is_extra": False, "cost_status": "included"},
    ]
    sample_addons = [
        {"id": "towing", "label": "Towing Unlimited", "value": "Unlimited", "cost_status": "optional"},
        {"id": "betterment", "label": "Waiver of Betterment", "value": "Yes", "cost_status": "optional"},
        {"id": "windscreen", "label": "Windscreen", "value": "RM 1,000.00", "cost_status": "optional"},
        {"id": "srcc", "label": "Strike, Riot & Civil Commotion", "value": "Included", "cost_status": "optional"},
    ]

    for vt in ("Motorcycle", "Lorry", "EVCommercial"):
        free_items = extract_free_coverage_items(sample_benefits, vehicle_type=vt)
        free_titles = [f["title"].upper() for f in free_items]
        assert not any("TOWING" in t for t in free_titles)
        assert not any("ROADSIDE" in t for t in free_titles)
        assert "LEGAL DEFENSE COSTS" in free_titles

        cards = build_unified_matrix_cards(
            active_benefits=sample_benefits,
            available_addons=sample_addons,
            vehicle_type=vt,
            exclude_betterment=True,
            fill_to_slots=24,
        )
        card_ids = {c["id"] for c in cards}
        assert "towing" not in card_ids
        assert "betterment" not in card_ids
        assert "srcc" in card_ids
        if vt != "Motorcycle":
            assert "windscreen" in card_ids

    # Design 2 WOB card value is empty and title/desc never include percentages
    car_cards = build_unified_matrix_cards(
        active_benefits=[],
        available_addons=sample_addons,
        vehicle_type="Car",
        exclude_betterment=False,
        fill_to_slots=24,
    )
    wob = next(c for c in car_cards if c["id"] == "betterment")
    assert wob["title"] == "Waiver of Betterment"
    assert wob["value"] == ""
    assert "%" not in (wob.get("description") or "")
