"""Unit tests for the STMB vs Amgen RM 40 Towing-Advantage Ranking Rule."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest

from app.domain.motor.winner_ranking_rules import (
    apply_towing_advantage_rule,
    build_comparative_facts,
    build_underwriter_ranking_explanation,
    compute_comparative_fingerprint,
    evaluate_logical_value_rerank,
)
from app.services.ranking_explanation_ai import (
    _validate_ai_sentence,
    cache_ai_ranking_explanation,
    clear_ai_ranking_cache,
    get_cached_ai_ranking_explanation,
    polish_ranking_explanations_batch,
)


class MockEntry:
    def __init__(self, company_name: str, total_payable: Decimal | float, towing: str, rank: int = 1, is_recommended: bool = False):
        self.company_name = company_name
        self.total_payable = Decimal(str(total_payable))
        self.towing_km = towing
        self.towing_limit = towing
        self.rank = rank
        self.manual_rank = None
        self.is_recommended = is_recommended
        self.is_hidden = False
        self.recommendation_reason = ""


def test_amgen_wins_when_difference_is_exactly_40():
    stmb = MockEntry("Syarikat Takaful Malaysia Am Berhad", 1200.00, "50km")
    amgen = MockEntry("AmAssurance", 1240.00, "365km")
    entries = [stmb, amgen]

    result = apply_towing_advantage_rule(entries)
    assert result[0].company_name == "AmAssurance"
    assert result[0].is_recommended is True
    assert "365km Towing" in result[0].recommendation_reason
    assert result[1].company_name == "Syarikat Takaful Malaysia Am Berhad"


def test_amgen_wins_when_difference_is_under_40():
    stmb = MockEntry("STMB", 1200.00, "100km")
    amgen = MockEntry("Amgen", 1225.50, "365km")
    entries = [stmb, amgen]

    result = apply_towing_advantage_rule(entries)
    assert result[0].company_name == "Amgen"
    assert result[0].is_recommended is True


def test_stmb_wins_when_difference_exceeds_40():
    stmb = MockEntry("STMB", 1200.00, "50km")
    amgen = MockEntry("AmAssurance", 1240.05, "365km")  # 5 cents over RM 40
    entries = [stmb, amgen]

    result = apply_towing_advantage_rule(entries)
    assert result[0].company_name == "STMB"
    assert result[1].company_name == "AmAssurance"


def test_rule_does_not_apply_if_amgen_lacks_365km():
    stmb = MockEntry("STMB", 1200.00, "50km")
    amgen = MockEntry("AmAssurance", 1215.00, "100km")  # Only 100km, not 365km
    entries = [stmb, amgen]

    result = apply_towing_advantage_rule(entries)
    assert result[0].company_name == "STMB"


def _make_entry(**overrides):
    defaults = {
        "id": "e1",
        "company_name": "Etiqa Takaful",
        "total_payable": 1000.00,
        "motor_premium": 900.00,
        "sum_insured": 50000.00,
        "agreed_value": True,
        "valuation_type": "agreed_value",
        "excess": 0.00,
        "waiver_betterment": True,
        "betterment_rate": 0.0,
        "betterment_display": "Yes (0%)",
        "towing_km": "Unlimited",
        "towing_limit": "Unlimited",
        "special_perils": "",
        "windscreen_sum_insured": 0.0,
        "llp": "Included",
        "llop": "Included",
        "llp_llop": "Included",
        "extra_addons": {},
        "rank": 1,
        "manual_rank": None,
        "is_hidden": False,
        "notes": "",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_prev_policy(**overrides):
    defaults = {
        "total_payable": 1087.75,
        "insurance_premium": 987.75,
        "sum_insured": 58000.00,
        "special_perils": "",
        "windscreen": 0.0,
        "llp": "Included",
        "llop": "Included",
        "extra_addons": {},
    }
    defaults.update(overrides)
    return defaults


def test_consensus_silence_and_matching_coverage():
    e1 = _make_entry(id="e1", company_name="Allianz", total_payable=1000.00, rank=1)
    e2 = _make_entry(id="e2", company_name="Etiqa", total_payable=1035.00, rank=2)
    prev = _make_prev_policy(total_payable=1087.75)

    msg1 = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=prev)
    msg2 = build_underwriter_ranking_explanation(e2, [e1, e2], 2, prev_policy=prev)

    assert "\n" not in msg1
    assert msg1 == "Ranked #1 (Best Overall): RM 87.75 cheaper than last year on matching coverage."
    assert "RM 0 Excess" not in msg1
    assert "Agreed Value" not in msg1
    assert "LLP" not in msg1
    assert msg2 == "Ranked #2: +RM 35.00 vs #1 (RM 52.75 cheaper than last year)."


def test_sum_insured_change_never_appears():
    e1 = _make_entry(id="e1", company_name="Allianz", total_payable=1000.00, sum_insured=42000.00, rank=1)
    e2 = _make_entry(id="e2", company_name="Etiqa", total_payable=1050.00, sum_insured=45000.00, rank=2)
    prev = _make_prev_policy(total_payable=1100.00, sum_insured=65000.00)

    msg = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=prev)
    assert "sum insured" not in msg.lower()
    assert "23,000" not in msg
    assert "65,000" not in msg


def test_yoy_added_perils_and_addons():
    e1 = _make_entry(
        id="e1",
        company_name="Zurich",
        total_payable=1000.00,
        special_perils="Included",
        windscreen_sum_insured=1000.0,
        extra_addons={"key_care": "Yes"},
        rank=1,
    )
    e2 = _make_entry(
        id="e2",
        company_name="Etiqa",
        total_payable=1040.00,
        special_perils="Included",
        windscreen_sum_insured=1000.0,
        rank=2,
    )
    prev = _make_prev_policy(total_payable=1087.75)

    msg = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=prev)
    assert "Ranked #1 (Best Overall):" in msg
    assert "RM 87.75 cheaper than last year" in msg
    assert "Special Perils" in msg
    assert "Windscreen (RM 1,000)" in msg


def test_yoy_removed_perils_explains_cheaper_price():
    e1 = _make_entry(id="e1", company_name="STMB", total_payable=950.00, special_perils="", windscreen_sum_insured=0.0, rank=1)
    e2 = _make_entry(id="e2", company_name="Etiqa", total_payable=1090.00, special_perils="Included", windscreen_sum_insured=1000.0, rank=2)
    prev = _make_prev_policy(total_payable=1090.00, special_perils="Included", windscreen=1000.0)

    msg = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=prev)
    assert "RM 140.00 cheaper than last year" in msg
    assert "excludes last year's Special Perils & Windscreen" in msg
    assert "missing Special Perils" not in msg


def test_unique_peer_advantages_only_on_standout_cards():
    e1 = _make_entry(
        id="e1",
        company_name="Allianz",
        total_payable=1000.00,
        agreed_value=False,
        valuation_type="market_value",
        excess=400.00,
        rank=1,
    )
    e2 = _make_entry(
        id="e2",
        company_name="QBE",
        total_payable=1048.00,
        agreed_value=True,
        valuation_type="agreed_value",
        excess=0.00,
        rank=2,
    )
    e3 = _make_entry(
        id="e3",
        company_name="Etiqa",
        total_payable=1060.00,
        agreed_value=False,
        valuation_type="market_value",
        excess=400.00,
        rank=3,
    )

    msg2 = build_underwriter_ranking_explanation(e2, [e1, e2, e3], 2, prev_policy=None)
    msg3 = build_underwriter_ranking_explanation(e3, [e1, e2, e3], 3, prev_policy=None)

    assert "RM 0 Excess" in msg2
    assert "Agreed Value" in msg2
    assert "RM 0 Excess" not in msg3
    assert "Agreed Value" not in msg3


def test_missing_peer_baseline_peril_flagged_on_leader():
    e1 = _make_entry(id="e1", company_name="STMB", total_payable=990.00, llp="", llop="Included", llp_llop=None, rank=1)
    e2 = _make_entry(id="e2", company_name="Allianz", total_payable=1020.00, llp="Included", llop="Included", rank=2)
    e3 = _make_entry(id="e3", company_name="Etiqa", total_payable=1030.00, llp="Included", llop="Included", rank=3)
    prev = _make_prev_policy(total_payable=1085.00, llp=None, llop="Included", llp_llop=None)

    msg1 = build_underwriter_ranking_explanation(e1, [e1, e2, e3], 1, prev_policy=prev)
    assert "missing LLP included in other quotes" in msg1


def test_best_value_rerank_and_system_check_compatibility():
    e1 = _make_entry(
        id="1",
        company_name="Etiqa",
        total_payable=1420.0,
        agreed_value=False,
        valuation_type="market_value",
        towing_km="200 km",
        towing_limit="200 km",
        excess=400.0,
        waiver_betterment=False,
        betterment_rate=20.0,
        betterment_display="20%",
        special_perils="",
        rank=1,
    )
    e2 = _make_entry(
        id="2",
        company_name="QBE",
        total_payable=1450.0,
        agreed_value=True,
        valuation_type="agreed_value",
        towing_km="Unlimited",
        towing_limit="Unlimited",
        excess=0.0,
        waiver_betterment=True,
        betterment_rate=0.0,
        betterment_display="Yes (0%)",
        special_perils="Included",
        rank=2,
    )
    ranked = evaluate_logical_value_rerank([e1, e2], prev_policy=_make_prev_policy(total_payable=1512.75))
    assert ranked[0].company_name == "QBE"
    assert "Ranked #1" in (ranked[0].notes or "")
    assert "Best Value" in (ranked[0].notes or "")
    assert "+RM 30.00 vs Etiqa" in (ranked[0].notes or "")
    assert "Ranked #2: Lowest price" in (ranked[1].notes or "")

    stmb = _make_entry(id="s", company_name="STMB", total_payable=1000.00, towing_km="200 km", towing_limit="200 km", agreed_value=False, valuation_type="market_value")
    amgen = _make_entry(id="a", company_name="AmAssurance", total_payable=1030.00, towing_km="365 km", towing_limit="365 km", agreed_value=False, valuation_type="market_value")
    towing_ranked = evaluate_logical_value_rerank([stmb, amgen])
    assert towing_ranked[0].company_name == "AmAssurance"
    assert "Ranked #1 (Best Value):" in (towing_ranked[0].notes or "")
    assert "365 km towing" in (towing_ranked[0].notes or "")


def test_no_prev_policy_formats_cleanly():
    e1 = _make_entry(id="e1", company_name="Etiqa", total_payable=1420.00, agreed_value=False, valuation_type="market_value", rank=1)
    e2 = _make_entry(id="e2", company_name="QBE", total_payable=1468.00, agreed_value=True, valuation_type="agreed_value", rank=2)

    msg1 = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=None)
    msg2 = build_underwriter_ranking_explanation(e2, [e1, e2], 2, prev_policy=None)

    assert "last year" not in msg1.lower()
    assert "last year" not in msg2.lower()
    assert msg1.startswith("Ranked #1 (Best Overall): Lowest price")
    assert "only quote with Agreed Value" in msg2


def test_manual_rank_formats_cleanly():
    e1 = _make_entry(id="e1", company_name="Allianz", total_payable=1000.00, manual_rank=1, rank=1)
    e2 = _make_entry(id="e2", company_name="Etiqa", total_payable=1050.00, manual_rank=None, rank=2)
    prev = _make_prev_policy(total_payable=1087.75)

    msg = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=prev)
    assert msg == "Manual Rank #1: RM 87.75 cheaper than last year on matching coverage."


def test_ai_validator_and_fingerprint_cache():
    clear_ai_ranking_cache()
    e1 = _make_entry(id="e1", company_name="Allianz", total_payable=1000.00, rank=1)
    e2 = _make_entry(id="e2", company_name="Etiqa", total_payable=1035.00, rank=2)
    prev = _make_prev_policy(total_payable=1087.75)

    facts = build_comparative_facts(e1, [e1, e2], 1, prev_policy=prev)
    fp1 = compute_comparative_fingerprint(facts)
    fallback = build_underwriter_ranking_explanation(e1, [e1, e2], 1, prev_policy=prev)

    assert _validate_ai_sentence(
        "Ranked #1 (Best Overall): RM 99.99 cheaper than last year.", facts, fallback
    ) is None
    assert _validate_ai_sentence(
        "Ranked #1 (Best Overall): RM 87.75 cheaper than last year with lower Sum Insured.", facts, fallback
    ) is None
    assert _validate_ai_sentence(
        "Winner: RM 87.75 cheaper than last year.", facts, fallback
    ) is None
    valid = _validate_ai_sentence(
        "Ranked #1 (Best Overall): RM 87.75 cheaper than last year\nwith identical coverage.", facts, fallback
    )
    assert valid == "Ranked #1 (Best Overall): RM 87.75 cheaper than last year with identical coverage."

    cache_ai_ranking_explanation("e1", fp1, valid)
    assert get_cached_ai_ranking_explanation("e1", fp1) == valid

    e1_changed = _make_entry(id="e1", company_name="Allianz", total_payable=1010.00, rank=1)
    fp2 = compute_comparative_fingerprint(build_comparative_facts(e1_changed, [e1_changed, e2], 1, prev_policy=prev))
    assert fp2 != fp1
    assert get_cached_ai_ranking_explanation("e1", fp2) is None

    clear_ai_ranking_cache()
    mock_pool = MagicMock()
    mock_pool.get_all_keys.return_value = []
    with patch("app.services.ranking_explanation_ai.get_key_pool", return_value=mock_pool):
        out = polish_ranking_explanations_batch(
            {"e1": facts},
            {"e1": fallback},
            {"e1": fp1},
        )
    assert out == {"e1": fallback}

