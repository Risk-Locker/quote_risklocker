"""Domain unit tests for canonical VehicleCapacity parsing, 2D spatial extraction, road tax, and PDF rendering."""

from __future__ import annotations

import pytest


def test_vehicle_capacity_parses_all_3_families_and_preserves_source_unit():
    from app.domain.motor.vehicle_capacity import CapacityFamily, CapacityUnit, VehicleCapacityParser

    # ICE (CC)
    ice = VehicleCapacityParser.parse("1,496 CC")
    assert ice is not None
    assert ice.unit == CapacityUnit.CC
    assert ice.family == CapacityFamily.ICE
    assert ice.format_canonical() == "1496 CC"
    assert ice.to_display_pdf() == "1496 cc"

    # EV (kW and W preserved verbatim)
    for kw_val in (20, 70, 150, 239, 478, 1000, 1500):
        ev_kw = VehicleCapacityParser.parse(f"{kw_val:,} kW")
        assert ev_kw is not None
        assert ev_kw.unit == CapacityUnit.KW
        assert ev_kw.family == CapacityFamily.EV
        assert ev_kw.format_canonical() == f"{kw_val} kW"

    ev_w = VehicleCapacityParser.parse("150,000 W")
    assert ev_w is not None
    assert ev_w.unit == CapacityUnit.W
    assert ev_w.family == CapacityFamily.EV
    assert ev_w.format_canonical() == "150000 W"
    assert float(ev_w.to_ev_kw()) == 150.0
    assert ev_w.to_road_tax_tuple() == (150.0, "kw")

    # Lorry / Commercial (KG and TON preserved verbatim)
    for ton_str, exp in (("1 ton", "1 TON"), ("1.5 tons", "1.5 TON"), ("7.5 Tonnes", "7.5 TON"), ("44 MT", "44 TON")):
        lorry_ton = VehicleCapacityParser.parse(ton_str, vehicle_type="Lorry")
        assert lorry_ton is not None
        assert lorry_ton.unit == CapacityUnit.TON
        assert lorry_ton.family == CapacityFamily.COMMERCIAL_WEIGHT
        assert lorry_ton.format_canonical() == exp

    lorry_kg = VehicleCapacityParser.parse("5,000 kg", vehicle_type="Lorry")
    assert lorry_kg is not None
    assert lorry_kg.unit == CapacityUnit.KG
    assert lorry_kg.format_canonical() == "5000 KG"
    assert lorry_kg.to_road_tax_tuple() == (5000.0, "kg")


def test_vehicle_capacity_common_sense_lorry_and_garbage_rejection():
    from app.domain.motor.vehicle_capacity import CapacityUnit, VehicleCapacityParser

    # Common sense: Lorry with 15000 (even if mislabeled TON) is 15000 KG, never 15000 TON
    lorry_15k = VehicleCapacityParser.parse("15000", vehicle_type="Lorry", explicit_unit="TON", allow_bare_number=True)
    assert lorry_15k is not None
    assert lorry_15k.unit == CapacityUnit.KG
    assert lorry_15k.format_canonical() == "15000 KG"

    lorry_bare_5 = VehicleCapacityParser.parse("5", vehicle_type="Lorry", allow_bare_number=True)
    assert lorry_bare_5 is not None
    assert lorry_bare_5.unit == CapacityUnit.TON
    assert lorry_bare_5.format_canonical() == "5 TON"

    # Reject non-capacity noise & unanchored bare numbers
    for bad in (
        "Tempat Duduk Termasuk Pemandu",
        "Muatan Tempat Duduk Termasuk Pemandu",
        "Seating Capacity",
        "3 Seats",
        "114",
        "WXY 8899",
        "RM 5,000.00",
        "N/A",
        "411823",
    ):
        assert VehicleCapacityParser.parse(bad, allow_bare_number=False) is None
        assert VehicleCapacityParser.sanitize_for_storage(bad) == ""


def test_2d_spatial_extraction_handles_digital_tables_and_skips_malay_seating():
    from app.extraction.candidate_finder import find_candidates

    # Case A: Digital PDF where Capacity is empty right next to 'Tempat Duduk Termasuk Pemandu'
    words_blank_cap = [
        {"page": 1, "text": "Capacity", "x0": 40.0, "top": 120.0, "x1": 95.0, "bottom": 132.0},
        {"page": 1, "text": ":", "x0": 98.0, "top": 120.0, "x1": 102.0, "bottom": 132.0},
        {"page": 1, "text": "Tempat", "x0": 260.0, "top": 120.0, "x1": 300.0, "bottom": 132.0},
        {"page": 1, "text": "Duduk", "x0": 304.0, "top": 120.0, "x1": 340.0, "bottom": 132.0},
        {"page": 1, "text": "Termasuk", "x0": 344.0, "top": 120.0, "x1": 398.0, "bottom": 132.0},
        {"page": 1, "text": "Pemandu", "x0": 402.0, "top": 120.0, "x1": 452.0, "bottom": 132.0},
        {"page": 1, "text": "3", "x0": 460.0, "top": 120.0, "x1": 468.0, "bottom": 132.0},
    ]
    cands_blank = find_candidates("Capacity :\nTempat Duduk Termasuk Pemandu 3", [{"page": 1, "text": ""}], words_blank_cap)
    assert cands_blank.get("engine_cc", []) == []

    # Case B: Digital PDF column-header table with comma-formatted commercial weight '5,000 KG'
    words_col_table = [
        {"page": 1, "text": "Make", "x0": 40.0, "top": 100.0, "x1": 80.0, "bottom": 112.0},
        {"page": 1, "text": "BDM", "x0": 180.0, "top": 100.0, "x1": 215.0, "bottom": 112.0},
        {"page": 1, "text": "ISUZU", "x0": 40.0, "top": 120.0, "x1": 85.0, "bottom": 132.0},
        {"page": 1, "text": "NPR", "x0": 88.0, "top": 120.0, "x1": 115.0, "bottom": 132.0},
        {"page": 1, "text": "5,000", "x0": 180.0, "top": 120.0, "x1": 212.0, "bottom": 132.0},
        {"page": 1, "text": "KG", "x0": 215.0, "top": 120.0, "x1": 234.0, "bottom": 132.0},
    ]
    cands_bdm = find_candidates("Make BDM\nISUZU NPR 5,000 KG", [{"page": 1, "text": ""}], words_col_table)
    assert cands_bdm["engine_cc"][0].value == "5000 KG"
    assert cands_bdm["engine_cc"][0].source_method == "2d_spatial_alignment"


def test_road_tax_engine_and_template_renderer_handle_commas_ton_w_and_blank():
    from app.rendering.template_renderer import _element_html
    from app.services.road_tax_engine import calculate_road_tax_unified, parse_engine_capacity

    # Comma-formatted CC, KG, TON, W in JPJ road tax engine
    assert parse_engine_capacity("1,496 CC") == (1496.0, "cc")
    assert parse_engine_capacity("5,000 KG", vehicle_type="Lorry") == (5000.0, "kg")
    assert parse_engine_capacity("5 TON", vehicle_type="Lorry") == (5000.0, "kg")
    assert parse_engine_capacity("150,000 W", vehicle_type="EVSaloonCar") == (150.0, "kw")

    rt_w = calculate_road_tax_unified("150,000 W", unit="w", vehicle_type="EVSaloonCar", owner_type="Private")
    rt_kw = calculate_road_tax_unified("150 kW", unit="kw", vehicle_type="EVSaloonCar", owner_type="Private")
    assert rt_w["road_tax"] == rt_kw["road_tax"] > 0

    # A4 PDF variable rendering preserves TON/KG/kW/W/cc and clears invalid text
    elem = {"id": "val_cc", "type": "variable", "variableId": "engine_cc", "x": 0, "y": 0, "width": 120, "height": 20}
    assert ">5 TON<" in _element_html(elem, {"engine_cc": "5 TON", "vehicle_type": "Lorry"}, {})
    assert ">5000 KG<" in _element_html(elem, {"engine_cc": "5,000 KG", "vehicle_type": "Lorry"}, {})
    assert ">150000 W<" in _element_html(elem, {"engine_cc": "150,000 W", "vehicle_type": "EVSaloonCar"}, {})
    assert ">1496 cc<" in _element_html(elem, {"engine_cc": "1,496 CC", "vehicle_type": "Car"}, {})
    assert "></div>" in _element_html(
        elem,
        {"engine_cc": "Tempat Duduk Termasuk Pemandu", "vehicle_type": "Lorry"},
        {},
    )
