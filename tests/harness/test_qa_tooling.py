"""Hermetic unit tests for Phase 2/3 isolated QA tooling scripts."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_cmd(filename: str, mod_name: str) -> Any:
    path = ROOT / "commands" / filename
    spec = importlib.util.spec_from_file_location(mod_name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


corpus_discover = _load_cmd("corpus-discover.py", "corpus_discover")
qa_clone = _load_cmd("qa-clone-env.py", "qa_clone_env")
qa_db = _load_cmd("qa-db-constraints.py", "qa_db_constraints")
qa_visual = _load_cmd("qa-visual-proof.py", "qa_visual_proof")
qa_corpus = _load_cmd("qa-corpus-runner.py", "qa_corpus_runner")
qa_ui = _load_cmd("qa-ui-domino-runner.py", "qa_ui_domino_runner")


def test_localhost_safety_guards_reject_remote_targets() -> None:
    remote_db = "postgresql://postgres:secret@db.supabase.co:5432/postgres"
    remote_http = "https://quote.risklocker.com"

    with pytest.raises(RuntimeError):
        corpus_discover._normalize_dsn(remote_db)
    with pytest.raises(RuntimeError):
        qa_db.normalize_local_dsn(remote_db)
    with pytest.raises(RuntimeError):
        qa_corpus.normalize_local_dsn(remote_db)
    with pytest.raises(RuntimeError):
        qa_corpus.normalize_local_http_url(remote_http)
    with pytest.raises(RuntimeError):
        qa_visual.normalize_local_url(remote_http)
    with pytest.raises(RuntimeError):
        qa_ui.normalize_local_url(remote_http)

    assert qa_visual.normalize_local_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert qa_db.normalize_local_dsn("postgresql+psycopg://postgres@localhost:55432/risklocker_qa").startswith("postgresql://")


def test_ground_truth_scorer_exact_pass_and_failure_traps() -> None:
    gt = {
        "verification_status": "verified_from_source_pdf",
        "expected_identity": {
            "customer_name": "ACME LOGISTICS SDN BHD",
            "vehicle_no": "N/A",
            "vehicle_type": "EVSaloonCar",
            "car_brand": "BYD",
            "car_model": "SEAL",
            "manufacture_year": 2025,
            "engine_capacity_value": "390",
            "engine_capacity_unit": "kW",
        },
        "expected_policy_terms": {
            "coverage_type": "Comprehensive",
            "valuation_type": "Agreed Value",
            "sum_insured": "175000.00",
            "ncd_percent": "55.00",
            "excess_amount": "0.00",
        },
        "expected_costing": {
            "gross_premium": "4200.00",
            "total_underwriter_payable": "4546.00",
            "motor_discount_pct": "0.00",
            "quotation_discount": "0.00",
        },
        "expected_benefits": {
            "expected_purchased_addons": [{"concept": "windscreen", "cost": "750.00"}],
            "must_not_extract_benefits": ["strike-riot-civil-commotion"],
        },
    }

    exact_actual = {
        "identity": {
            "customer_name": "ACME LOGISTICS SDN BHD",
            "vehicle_no": "N/A",
            "chassis_no": "CHS123456789",
            "vehicle_type": "EVSaloonCar",
            "car_brand": "BYD",
            "car_model": "SEAL",
            "manufacture_year": "2025",
            "engine_capacity_value": "390",
            "engine_capacity_unit": "kW",
        },
        "policy_terms": {
            "coverage_type": "Comprehensive",
            "valuation_type": "Agreed Value",
            "sum_insured": "175000.00",
            "ncd_percent": "55.00",
            "excess_amount": "0.00",
        },
        "costing": {
            "gross_premium": "4200.00",
            "total_underwriter_payable": "4546.00",
            "motor_discount_pct": "0.00",
            "quotation_discount": "0.00",
        },
        "benefits": {
            "foc_benefits": [{"concept": "towing"}],
            "purchased_addons": [{"concept": "windscreen", "cost": "750.00"}],
        },
    }
    assert qa_corpus.score_case_against_ground_truth(gt, exact_actual)["passed"] is True

    # Trap 0: Unverified skeleton copied before direct PDF reading MUST fail (never self-grade!)
    unverified_gt = {**gt, "verification_status": "awaiting_direct_pdf_read"}
    unverified_res = qa_corpus.score_case_against_ground_truth(unverified_gt, exact_actual)
    assert unverified_res["passed"] is False
    assert "ground_truth.verification_status" in {m["field"] for m in unverified_res["mismatches"]}

    # Trap 1: Windscreen inflation by 0.01 / 750.00 + chassis in plate + forbidden benefit hallucinated
    bad_actual = {
        "identity": {**exact_actual["identity"], "vehicle_no": "CHS123456789"},
        "policy_terms": exact_actual["policy_terms"],
        "costing": {**exact_actual["costing"], "total_underwriter_payable": "5296.00"},
        "benefits": {
            "foc_benefits": [{"concept": "strike-riot-civil-commotion"}],
            "purchased_addons": [{"concept": "windscreen", "cost": "750.00"}],
        },
    }
    bad_res = qa_corpus.score_case_against_ground_truth(gt, bad_actual)
    assert bad_res["passed"] is False
    fields_flagged = {m["field"] for m in bad_res["mismatches"]}
    assert "identity.vehicle_no" in fields_flagged
    assert "costing.total_underwriter_payable" in fields_flagged
    assert "benefits.forbidden[strike-riot-civil-commotion]" in fields_flagged


def test_three_pass_redetect_stability_contract() -> None:
    pass1 = {
        "tenure_id": "t-1",
        "identity": {"vehicle_no": "VAA1234"},
        "policy_terms": {"sum_insured": "50000.00"},
        "costing": {"total_underwriter_payable": "1200.00"},
        "benefits": {"foc_benefits": [{"concept": "towing"}], "purchased_addons": []},
        "ledger_ops": {"road_tax": "90.00", "runner_fee": "40.00", "quotation_discount": "0.00"},
    }
    pass2_ok = dict(pass1)
    staff_edits = {"road_tax": "123.00", "runner_fee": "45.00", "quotation_discount": "25.00"}
    pass3_ok = {**pass1, "ledger_ops": staff_edits}

    assert qa_corpus.compare_pass_stability(pass1, pass2_ok, pass3_ok, staff_edits)["passed"] is True

    # Pass 2 drifts and Pass 3 overwrites road_tax back to 90.00
    pass2_drift = {**pass1, "costing": {"total_underwriter_payable": "1350.00"}}
    pass3_clobbered = {**pass1, "ledger_ops": {**staff_edits, "road_tax": "90.00"}}
    fail_res = qa_corpus.compare_pass_stability(pass1, pass2_drift, pass3_clobbered, staff_edits)
    assert fail_res["passed"] is False
    assert len(fail_res["errors"]) >= 2


def test_side_by_side_visual_compare_detects_differences(tmp_path: Path) -> None:
    now_img = tmp_path / "now.png"
    should_img = tmp_path / "should.png"
    out_same = tmp_path / "same.png"
    out_diff = tmp_path / "diff.png"

    base = Image.new("RGB", (200, 120), (255, 255, 255))
    base.save(should_img)
    base.save(now_img)

    same_stats = qa_visual.side_by_side_compare(now_img, should_img, out_same, title="Identical")
    assert out_same.is_file()
    assert same_stats["similarity_pct"] == 100.0
    assert same_stats["diff_pixels"] == 0

    changed = base.copy()
    draw = ImageDraw.Draw(changed)
    draw.rectangle([20, 20, 100, 80], fill=(220, 30, 30))
    changed.save(now_img)

    diff_stats = qa_visual.side_by_side_compare(now_img, should_img, out_diff, title="Diff")
    assert out_diff.is_file()
    assert diff_stats["diff_pixels"] > 0
    assert diff_stats["similarity_pct"] < 100.0


def test_data_driven_select_covers_100_percent_combos() -> None:
    cands = []
    # Build 15 synthetic docs containing duplicates + rare unique combos
    for i in range(15):
        tags = {"doc:quotation", "veh:private_saloon", "cov:comprehensive"}
        coarse = "coarse:quotation|private_saloon|comprehensive|market_value||short_1_4p"
        if i == 11:
            tags = {"doc:covernote", "veh:ev", "cov:comprehensive", "concept:ev-wall-charger"}
            coarse = "coarse:covernote|ev|comprehensive|agreed_value||long_15p"
        elif i == 12:
            tags = {"doc:quotation_ref", "veh:commercial_lorry", "plate:unplated_na", "lorry:unplated_na+messy"}
            coarse = "coarse:quotation_ref|commercial_lorry|comprehensive|market_value||short_1_4p"
        cands.append({
            "tags": tags,
            "rich_tags": tags,
            "meta": {
                "vehicle_class": "ev" if i == 11 else ("commercial_lorry" if i == 12 else "private_saloon"),
                "doc_type": "covernote" if i == 11 else "quotation",
                "coarse_signature": coarse,
            },
            "has_storage_file": True,
            "page_count": 20 if i == 11 else 2,
        })

    picked = corpus_discover._data_driven_select(cands, mode="exhaustive")
    covered = set().union(*(c["rich_tags"] | {c["meta"]["coarse_signature"]} for c in picked))
    expected_all = set().union(*(c["rich_tags"] | {c["meta"]["coarse_signature"]} for c in cands))
    assert covered == expected_all
    assert len(picked) < len(cands)


def test_isolated_clone_env_forces_skip_dotenv_and_localhost() -> None:
    env = qa_clone._build_isolated_env(db_port=55432, db_name="risklocker_qa", proxy_port=54399, backend_port=8010, frontend_port=3010)
    assert env["RISKLOCKER_SKIP_DOTENV"] == "1"
    assert env["DATABASE_URL"] == "postgresql://postgres@127.0.0.1:55432/risklocker_qa"
    assert env["AI_READONLY_DATABASE_URL"] == "postgresql://postgres@127.0.0.1:55432/risklocker_qa"
    assert env["SUPABASE_URL"] == "http://127.0.0.1:54399"
    assert env["APP_ORIGIN"] == "http://127.0.0.1:3010"
    assert "127.0.0.1" in env["TRUSTED_HOSTS"]

