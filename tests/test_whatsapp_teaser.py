"""Comprehensive unit & API persistence tests for WhatsApp Teaser Studio."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import sys
from unittest.mock import patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_PROVIDER", "supabase_postgres")
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:password@db.test.supabase.co:5432/postgres")
os.environ.setdefault("AUTH_HASH_SECRET", "test-auth-hash-secret-that-is-long-enough")
os.environ.setdefault("STORAGE_DRIVER", "supabase")
os.environ.setdefault("SUPABASE_URL", "https://project-ref.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

from app.api import routes  # noqa: E402
from app.api.deps import current_user, get_db  # noqa: E402
from app.core.errors import register_error_handlers  # noqa: E402
from app.db.migrations import discover_migrations  # noqa: E402
from app.models.tables import (  # noqa: E402
    Base,
    InsuranceTenure,
    TenureComparisonEntry,
    TenureWhatsAppTeaser,
    TrackedVehicle,
    User,
    WhatsAppTeaserTemplate,
    new_id,
)
from app.services.marketing_comparison.whatsapp_teaser_service import (  # noqa: E402
    build_teaser_fact_pack,
    clear_confirmed_tenure_whatsapp_teaser,
    compile_style_to_template,
    confirm_tenure_whatsapp_teaser,
    create_whatsapp_teaser_template,
    delete_whatsapp_teaser_template,
    generate_ai_teaser,
    get_confirmed_tenure_teaser,
    get_quick_whatsapp_teaser,
    list_whatsapp_teaser_templates,
    render_blueprint,
    render_builtin_teaser,
    render_teaser_for_comparison,
    resolve_default_template,
    update_whatsapp_teaser_template,
    verify_teaser_numbers,
)


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    yield SessionLocal
    engine.dispose()


def _create_user(db: Session, name: str = "Agent One", role: str = "staff") -> User:
    u = User(
        id=str(uuid.uuid4()),
        name=name,
        email=f"{name.lower().replace(' ', '.')}.{uuid.uuid4().hex[:6]}@risklocker.local",
        password_hash="x",
        role=role,
        status="active",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _sample_comparison_data(
    *,
    plate: str = "WXX1234",
    customer: str = "Ahmad Razak",
    model: str = "Honda Civic",
    cc: str = "1498 CC",
    ncd: float | None = 55.0,
    road_tax: float = 90.0,
    runner_fee: float = 30.0,
    inc_rt: bool = True,
    inc_rf: bool = True,
    prev_total: float = 0.0,
    entries: list[dict] | None = None,
) -> dict:
    fixed_tot = (road_tax if inc_rt else 0.0) + (runner_fee if inc_rf else 0.0)
    default_entries = [
        {
            "id": "e1",
            "session_id": "s1",
            "company_name": "Allianz",
            "sum_insured": 85000.0,
            "valuation_type": "agreed_value",
            "agreed_value": True,
            "motor_premium": 1500.0,
            "rounded_motor_premium": 1500.0,
            "net_motor_premium": 1350.0,
            "rounded_net_motor_premium": 1350.0,
            "total_payable": 1500.0 + fixed_tot,
            "rounded_total_payable": 1500.0 + fixed_tot,
            "motor_discount_pct": 10.0,
            "effective_discount": 150.0,
            "net_total_payable": 1350.0 + fixed_tot,
            "rounded_net_total_payable": 1350.0 + fixed_tot,
            "towing_limit": "Unlimited",
            "waiver_betterment": True,
            "betterment_display": "Yes",
            "excess": 0.0,
            "special_perils": "Yes",
            "windscreen_sum_insured": 3000.0,
            "is_recommended": True,
            "is_hidden": False,
        },
        {
            "id": "e2",
            "session_id": "s2",
            "company_name": "Etiqa Takaful",
            "sum_insured": 82000.0,
            "valuation_type": "market_value",
            "agreed_value": False,
            "motor_premium": 1480.0,
            "rounded_motor_premium": 1480.0,
            "net_motor_premium": 1480.0,
            "rounded_net_motor_premium": 1480.0,
            "total_payable": 1480.0 + fixed_tot,
            "rounded_total_payable": 1480.0 + fixed_tot,
            "motor_discount_pct": 0.0,
            "effective_discount": 0.0,
            "net_total_payable": 1480.0 + fixed_tot,
            "rounded_net_total_payable": 1480.0 + fixed_tot,
            "towing_limit": "200 km",
            "waiver_betterment": False,
            "betterment_display": "No",
            "excess": 400.0,
            "special_perils": "No",
            "is_recommended": False,
            "is_hidden": False,
        },
        {
            "id": "e-hidden",
            "session_id": "s3",
            "company_name": "Hidden Insurer",
            "sum_insured": 80000.0,
            "valuation_type": "market_value",
            "motor_premium": 1999.0,
            "total_payable": 1999.0 + fixed_tot,
            "towing_limit": "50 km",
            "waiver_betterment": False,
            "excess": 0.0,
            "is_recommended": False,
            "is_hidden": True,
        },
    ]
    return {
        "tenure": {
            "id": "t1",
            "vehicle_no": plate,
            "customer_name": customer,
            "vehicle_model": model,
            "engine_cc": cc,
            "coverage_period_formatted": "01/01/2027 - 31/12/2027",
            "ncd_percentage": ncd,
            "road_tax": road_tax,
            "runner_fee": runner_fee,
            "include_road_tax": inc_rt,
            "include_runner_fee": inc_rf,
            "fixed_costs_total": fixed_tot,
        },
        "previous_policy": {"insurer": "Zurich", "total_payable": prev_total} if prev_total > 0 else None,
        "entries": entries if entries is not None else default_entries,
    }


def test_single_vs_multi_mode_and_hidden_filtering() -> None:
    data = _sample_comparison_data()

    # Default multi-quote excludes hidden entries
    fp_multi = build_teaser_fact_pack(data)
    assert fp_multi["quote_mode"] == "multi"
    assert [e["id"] for e in fp_multi["entries"]] == ["e1", "e2"]

    msg_multi = render_builtin_teaser(fp_multi, {"format": "executive_points"})
    assert "Hidden Insurer" not in msg_multi
    assert "UNDERWRITER COMPARISON" in msg_multi
    assert "*1. Allianz ★ (RECOMMENDED)*" in msg_multi
    assert "*2. Etiqa Takaful*" in msg_multi

    # Selecting 1 quote switches cleanly to Single-Quote mode
    fp_single = build_teaser_fact_pack(data, selected_entry_ids=["e1"])
    assert fp_single["quote_mode"] == "single"
    msg_single = render_builtin_teaser(fp_single, {"format": "executive_points"})
    assert "UNDERWRITER COMPARISON" not in msg_single
    assert "QUOTATION SUMMARY" in msg_single
    assert "*1. Allianz" not in msg_single
    assert "*Allianz*" in msg_single
    assert "Recommended Choice" not in msg_single


def test_builtin_styles_languages_and_edge_cases() -> None:
    # Commercial / TPFT / no roadtax / no NCD / duplicate insurer name
    data = _sample_comparison_data(
        plate="JBC8899",
        customer="Syarikat Logistik Maju",
        model="Hino 300 Series",
        cc="",
        ncd=None,
        road_tax=0.0,
        runner_fee=0.0,
        inc_rt=False,
        inc_rf=False,
        prev_total=2100.0,
        entries=[
            {
                "id": "c1",
                "company_name": "Kurnia",
                "sum_insured": 0.0,
                "valuation_type": "not_applicable",
                "coverage_type": "Third Party",
                "motor_premium": 1200.0,
                "total_payable": 1200.0,
                "towing_limit": "100 km",
                "waiver_betterment": False,
                "excess": 0.0,
                "is_recommended": True,
                "is_hidden": False,
            },
            {
                "id": "c2",
                "company_name": "Kurnia",
                "sum_insured": 90000.0,
                "valuation_type": "agreed_value",
                "agreed_value": True,
                "motor_premium": 1800.0,
                "total_payable": 1800.0,
                "towing_limit": "Unlimited",
                "waiver_betterment": True,
                "excess": 0.0,
                "is_recommended": False,
                "is_hidden": False,
            },
        ],
    )
    fp = build_teaser_fact_pack(data)
    assert fp["entries"][0]["display_company_name"] != fp["entries"][1]["display_company_name"]

    short_bm = render_builtin_teaser(
        fp,
        {
            "format": "short_ping",
            "language": "bm",
            "emoji_level": "none",
            "roadtax_mode": "auto",
            "include_yoy": True,
        },
    )
    assert "RM 0.00 (Not Applicable)" not in short_bm
    assert "Not Detected" not in short_bm
    assert "Cukai Jalan" not in short_bm  # omitted when RM 0 in auto mode
    assert "Third Party" in short_bm
    assert "Jimat RM 900.00" in short_bm

    conv_zh = render_builtin_teaser(fp, {"format": "conversational", "language": "zh", "cta_mode": "pdf_attached"})
    assert "PDF" in conv_zh
    assert "JBC8899" in conv_zh


def test_cross_ledger_template_compilation_and_reuse() -> None:
    ledger_a = _sample_comparison_data(plate="WXX1234", customer="Ahmad Razak", model="Honda Civic")
    fp_a = build_teaser_fact_pack(ledger_a, selected_entry_ids=["e1"])
    liked_sample = (
        "Hi Ahmad Razak, quick renewal update for WXX1234 (Honda Civic):\n"
        "Insurer: Allianz\n"
        "Sum Insured: RM 85,000.00 (Agreed Value)\n"
        "Net Payable: RM 1,470.00\n"
        "Let me know when ready!"
    )

    with patch(
        "app.services.marketing_comparison.whatsapp_teaser_ai._call_gemini_text",
        return_value=None,
    ):
        compiled = compile_style_to_template(liked_sample, fp_a)

    assert "WXX1234" not in compiled["template_body"]
    assert "Ahmad Razak" not in compiled["template_body"]
    assert "{{plate}}" in compiled["template_body"]
    assert "{{customer_name}}" in compiled["template_body"]

    # Apply template saved from Vehicle A onto completely different Vehicle B (no roadtax, different insurer)
    ledger_b = _sample_comparison_data(
        plate="PNG5544",
        customer="Mei Ling Tan",
        model="BYD Atto 3",
        cc="150 kW",
        road_tax=0.0,
        runner_fee=0.0,
        inc_rt=False,
        inc_rf=False,
        entries=[
            {
                "id": "b1",
                "company_name": "Zurich",
                "sum_insured": 115000.0,
                "valuation_type": "agreed_value",
                "agreed_value": True,
                "motor_premium": 2650.0,
                "total_payable": 2650.0,
                "towing_limit": "Unlimited",
                "waiver_betterment": True,
                "excess": 0.0,
                "is_recommended": True,
                "is_hidden": False,
            }
        ],
    )
    fp_b = build_teaser_fact_pack(ledger_b)
    rendered_b = render_blueprint(compiled["template_body"], compiled["entry_block_body"], fp_b)
    assert "PNG5544" in rendered_b
    assert "Mei Ling Tan" in rendered_b
    assert "Zurich" in rendered_b
    assert "RM 2,650.00" in rendered_b
    assert "WXX1234" not in rendered_b
    assert "Ahmad Razak" not in rendered_b


def test_numeric_integrity_verifier_catches_hallucination_and_retries() -> None:
    data = _sample_comparison_data()
    fp = build_teaser_fact_pack(data, selected_entry_ids=["e1"])

    bad_check = verify_teaser_numbers("Quote for WXX1234: Net Payable RM 9,999.00 only!", fp)
    assert bad_check["math_verified"] is False
    assert any("9,999.00" in w for w in bad_check["math_warnings"])

    good_check = verify_teaser_numbers("Quote for WXX1234: Net Payable RM 1,470.00!", fp)
    assert good_check["math_verified"] is True

    # Mock Gemini hallucinating on attempt 1, then fixing on correction retry
    with patch(
        "app.services.marketing_comparison.whatsapp_teaser_ai._call_gemini_text",
        side_effect=[
            "Hi Ahmad Razak, quote for WXX1234 is RM 9,999.00.",
            "Hi Ahmad Razak, quote for WXX1234 is RM 1,470.00.",
        ],
    ) as mock_ai:
        res = generate_ai_teaser(fp, instruction="Make it friendly", regenerate=True)
        assert mock_ai.call_count == 2
        assert res["ai_used"] is True
        assert res["math_verified"] is True
        assert "RM 1,470.00" in res["teaser_text"]


def test_template_crud_defaults_and_confirmed_teaser_fresh_session(db_session_factory) -> None:
    # 1. Create templates & confirmed teaser in session 1
    with db_session_factory() as db1:
        u1 = _create_user(db1, "Alice")
        u2 = _create_user(db1, "Bob")

        team_tpl = create_whatsapp_teaser_template(
            db1,
            u1,
            {
                "name": "Agency Multi Default",
                "quote_mode": "multi",
                "scope": "team",
                "is_default_multi": True,
                "template_body": "Team Header {{plate}}\n{{entries_block}}",
                "entry_block_body": "- {{display_company_name}}: {{final_payable}}",
            },
        )
        personal_tpl = create_whatsapp_teaser_template(
            db1,
            u1,
            {
                "name": "Alice Personal Multi",
                "quote_mode": "multi",
                "scope": "personal",
                "is_default_multi": True,
                "template_body": "Alice Personal {{plate}}\n{{entries_block}}",
                "entry_block_body": "* {{display_company_name}}: {{final_payable}}",
            },
        )

        # Personal default beats team default for u1, while u2 gets team default
        assert resolve_default_template(db1, u1, "multi").id == personal_tpl["id"]
        assert resolve_default_template(db1, u2, "multi").id == team_tpl["id"]

        # Permission check: u2 cannot update/delete u1's personal template
        with pytest.raises(PermissionError):
            update_whatsapp_teaser_template(db1, u2, personal_tpl["id"], {"name": "Hijack"})

        # Seed minimal tenure for confirmed teaser persistence test
        veh = TrackedVehicle(
            id=new_id(),
            vehicle_no="WXX1234",
        )
        db1.add(veh)
        db1.flush()
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            vehicle_no="WXX1234",
            customer_name="Ahmad Razak",
            coverage_start_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2027, 12, 31, tzinfo=timezone.utc),
            expiry_month="2027-12",
            status="draft",
        )
        db1.add(tenure)
        db1.commit()
        tenure_id = tenure.id
        u1_id = u1.id
        u2_id = u2.id
        personal_id = personal_tpl["id"]

        comp_data = _sample_comparison_data()
        confirmed = confirm_tenure_whatsapp_teaser(
            db1,
            u1,
            tenure_id,
            comp_data,
            {
                "teaser_text": "Locked custom teaser for WXX1234 RM 1,470.00",
                "selected_entry_ids": ["e1"],
                "template_id": personal_id,
                "source_mode": "ai",
            },
        )
        assert confirmed["is_stale"] is False

    # 2. Verify in a completely fresh session
    with db_session_factory() as db2:
        u1_fresh = db2.get(User, u1_id)
        u2_fresh = db2.get(User, u2_id)
        assert len(list_whatsapp_teaser_templates(db2, u1_fresh)) == 2
        assert len(list_whatsapp_teaser_templates(db2, u2_fresh)) == 1  # only team template visible

        tpl_row = db2.get(WhatsAppTeaserTemplate, personal_id)
        assert tpl_row is not None and tpl_row.usage_count == 1

        # Quick teaser returns the locked confirmed teaser
        comp_same = _sample_comparison_data()
        quick = get_quick_whatsapp_teaser(db2, tenure_id, lambda _d, _t: comp_same, user=u1_fresh)
        assert quick["is_confirmed"] is True
        assert quick["is_stale"] is False
        assert quick["teaser_text"] == "Locked custom teaser for WXX1234 RM 1,470.00"

        # If underlying comparison prices change, confirmed teaser reports is_stale=True
        comp_changed = _sample_comparison_data(road_tax=150.0)
        stale_rec = get_confirmed_tenure_teaser(db2, tenure_id, comp_changed)
        assert stale_rec is not None and stale_rec["is_stale"] is True

        # Unlocking clears confirmed teaser and reverts quick teaser to default template
        clear_confirmed_tenure_whatsapp_teaser(db2, u1_fresh, tenure_id)
        assert db2.get(TenureWhatsAppTeaser, tenure_id) is None

        delete_whatsapp_teaser_template(db2, u1_fresh, personal_id)
        assert resolve_default_template(db2, u1_fresh, "multi").name == "Agency Multi Default"


def test_whatsapp_teaser_api_routes_roundtrip(db_session_factory) -> None:
    with db_session_factory() as db:
        staff = _create_user(db, "Router Staff", role="staff")
        veh = TrackedVehicle(id=new_id(), vehicle_no="VBA7788")
        db.add(veh)
        db.flush()
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            vehicle_no="VBA7788",
            customer_name="Farah Nabilah",
            coverage_start_date=datetime(2027, 2, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2028, 1, 31, tzinfo=timezone.utc),
            expiry_month="2028-01",
            status="draft",
            road_tax=Decimal("90.00"),
            runner_fee=Decimal("20.00"),
        )
        db.add(tenure)
        db.flush()
        e1 = TenureComparisonEntry(
            id=new_id(),
            tenure_id=tenure.id,
            company_name="Allianz",
            sum_insured=Decimal("65000.00"),
            motor_premium=Decimal("1200.00"),
            total_payable=Decimal("1310.00"),
            towing_limit="Unlimited",
            waiver_betterment=True,
            excess=Decimal("0.00"),
            is_recommended=True,
        )
        e2 = TenureComparisonEntry(
            id=new_id(),
            tenure_id=tenure.id,
            company_name="Etiqa",
            sum_insured=Decimal("64000.00"),
            motor_premium=Decimal("1250.00"),
            total_payable=Decimal("1360.00"),
            towing_limit="200 km",
            waiver_betterment=False,
            excess=Decimal("400.00"),
            is_recommended=False,
        )
        db.add_all([e1, e2])
        db.commit()

        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: staff
        client = TestClient(app)

        # Static route must not collide with /{tenure_id}
        res_tpls = client.get("/api/comparison/whatsapp-teaser-templates")
        assert res_tpls.status_code == 200
        assert res_tpls.json()["templates"] == []

        # Bootstrap studio state
        res_state = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser/state")
        assert res_state.status_code == 200
        state = res_state.json()
        assert state["tenure"]["vehicle_no"] == "VBA7788"
        assert len(state["entries"]) == 2
        assert state["initial_render"]["quote_mode"] == "multi"

        # Render single-quote short BM
        res_render = client.post(
            f"/api/comparison/{tenure.id}/whatsapp-teaser/render",
            json={
                "selected_entry_ids": [e1.id],
                "builtin_style_id": "short_ping",
                "options": {"format": "short_ping", "language": "bm"},
            },
        )
        assert res_render.status_code == 200
        rendered = res_render.json()
        assert rendered["quote_mode"] == "single"
        assert "VBA7788" in rendered["teaser_text"]
        assert rendered["math_verified"] is True

        # Confirm & lock teaser
        res_confirm = client.post(
            f"/api/comparison/{tenure.id}/whatsapp-teaser/confirm",
            json={
                "teaser_text": rendered["teaser_text"],
                "selected_entry_ids": [e1.id],
                "builtin_style_id": "short_ping",
                "options": rendered["options"],
                "source_mode": "deterministic",
            },
        )
        assert res_confirm.status_code == 200
        assert res_confirm.json()["quote_mode"] == "single"

        # Quick GET returns locked teaser
        res_quick = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser")
        assert res_quick.status_code == 200
        assert res_quick.json()["is_confirmed"] is True
        assert res_quick.json()["teaser_text"] == rendered["teaser_text"]

        # Unlock
        res_unlock = client.delete(f"/api/comparison/{tenure.id}/whatsapp-teaser/confirm")
        assert res_unlock.status_code == 200
        res_quick_after = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser")
        assert res_quick_after.status_code == 200
        assert res_quick_after.json()["is_confirmed"] is False


def test_migration_112_discovered_cleanly() -> None:
    migrations = discover_migrations(ROOT / "migrations")
    versions = [m.version for m in migrations]
    assert 112 in versions
    m112 = next(m for m in migrations if m.version == 112)
    assert m112.name == "112_whatsapp_teaser_templates_and_confirmed.sql"


def test_all_controls_produce_visible_changes() -> None:
    data = _sample_comparison_data(prev_total=2100.0)
    fp = build_teaser_fact_pack(data)

    # 1. All 4 tones produce visibly distinct outputs
    tone_outputs = {
        t: render_builtin_teaser(fp, {"format": "executive_points", "tone": t})
        for t in ("professional", "friendly", "direct", "casual")
    }
    assert len(set(tone_outputs.values())) == 4

    # 2. All 3 audiences produce visibly distinct outputs
    aud_outputs = {
        a: render_builtin_teaser(fp, {"format": "executive_points", "audience": a})
        for a in ("client", "corporate", "subagent")
    }
    assert len(set(aud_outputs.values())) == 3

    # 3. All 5 languages (including manglish & en_bm) produce distinct outputs across styles
    for fmt in ("executive_points", "short_ping", "conversational", "value_pitch"):
        lang_outputs = {
            lg: render_builtin_teaser(fp, {"format": fmt, "language": lg})
            for lg in ("en", "bm", "manglish", "zh", "en_bm")
        }
        assert len(set(lang_outputs.values())) == 5, f"Duplicate language output in {fmt}"

    # 4. All 3 emoji levels produce distinct outputs
    emoji_outputs = {
        lvl: render_builtin_teaser(fp, {"format": "executive_points", "emoji_level": lvl})
        for lvl in ("none", "clean", "expressive")
    }
    assert len(set(emoji_outputs.values())) == 3
    assert "🚗" not in emoji_outputs["none"]

    # 5. Toggles (include_specs, include_perils, discount_mode, roadtax_mode, cta_mode) all visibly change output
    with_specs = render_builtin_teaser(fp, {"format": "short_ping", "include_specs": True})
    no_specs = render_builtin_teaser(fp, {"format": "short_ping", "include_specs": False})
    assert with_specs != no_specs
    assert "Towing:" in with_specs and "Towing:" not in no_specs

    with_perils = render_builtin_teaser(fp, {"format": "executive_points", "include_perils": True})
    no_perils = render_builtin_teaser(fp, {"format": "executive_points", "include_perils": False})
    assert with_perils != no_perils
    assert "Special Perils" in with_perils

    show_disc = render_builtin_teaser(fp, {"format": "executive_points", "discount_mode": "show_savings"})
    net_only = render_builtin_teaser(fp, {"format": "executive_points", "discount_mode": "net_only"})
    assert show_disc != net_only

    rt_split = render_builtin_teaser(fp, {"format": "executive_points", "roadtax_mode": "split"})
    rt_hide = render_builtin_teaser(fp, {"format": "executive_points", "roadtax_mode": "hide"})
    assert rt_split != rt_hide and "Runner Fee" in rt_split and "Runner" not in rt_hide

    cta_pdf = render_builtin_teaser(fp, {"format": "executive_points", "cta_mode": "pdf_attached"})
    cta_none = render_builtin_teaser(fp, {"format": "executive_points", "cta_mode": "none"})
    assert cta_pdf != cta_none and "PDF" in cta_pdf


def test_saved_template_works_identically_single_and_multi() -> None:
    multi_data = _sample_comparison_data(plate="WXX1234", customer="Ahmad Razak", model="Honda Civic")
    fp_single_src = build_teaser_fact_pack(multi_data, selected_entry_ids=["e1"])
    liked_single = (
        "Hi Ahmad Razak, renewal quote for WXX1234:\n"
        "*Allianz*\n"
        "Sum Insured: RM 85,000.00 (Agreed Value)\n"
        "Net Payable: RM 1,470.00\n"
        "Let me know when ready!"
    )

    with patch(
        "app.services.marketing_comparison.whatsapp_teaser_ai._call_gemini_text",
        return_value=None,
    ):
        compiled_from_single = compile_style_to_template(liked_single, fp_single_src)

    # Single-compiled template applied to 2-quote comparison renders BOTH Allianz & Etiqa
    fp_multi_target = build_teaser_fact_pack(multi_data)
    rendered_multi = render_blueprint(
        compiled_from_single["template_body"],
        compiled_from_single["entry_block_body"],
        fp_multi_target,
    )
    assert "Allianz" in rendered_multi
    assert "Etiqa Takaful" in rendered_multi
    assert "RM 1,470.00" in rendered_multi
    assert "RM 1,600.00" in rendered_multi

    # Legacy single-quote template WITHOUT {{entries_block}} still expands cleanly to ALL quotes
    legacy_single_tpl = (
        "Hi {{customer_name}}, quote for {{plate}}:\n"
        "*{{display_company_name}}*\n"
        "Payable: {{final_payable}}\n"
        "{{cta_line}}"
    )
    legacy_expanded = render_blueprint(legacy_single_tpl, "", fp_multi_target)
    assert "Allianz" in legacy_expanded
    assert "Etiqa Takaful" in legacy_expanded
    assert "RM 1,470.00" in legacy_expanded
    assert "RM 1,600.00" in legacy_expanded

    # Template compiled from 2-quote ledger applied to 1-quote ledger omits "1. " & "Comparison"
    fp_multi_src = build_teaser_fact_pack(multi_data)
    with patch(
        "app.services.marketing_comparison.whatsapp_teaser_ai._call_gemini_text",
        return_value=None,
    ):
        compiled_from_multi = compile_style_to_template("dummy", fp_multi_src)

    rendered_single = render_blueprint(
        compiled_from_multi["template_body"],
        compiled_from_multi["entry_block_body"],
        fp_single_src,
    )
    assert "1. Allianz" not in rendered_single
    assert "Comparison" not in rendered_single
    assert "Allianz" in rendered_single
    assert "Etiqa" not in rendered_single


def test_saved_template_option_override_and_regenerate_fallback(db_session_factory) -> None:
    data = _sample_comparison_data()
    fp = build_teaser_fact_pack(data)
    baseline = render_builtin_teaser(fp, {"format": "executive_points", "tone": "professional"})

    # 1. Regenerate when Gemini returns None STILL produces a visually distinct verified layout
    with patch(
        "app.services.marketing_comparison.whatsapp_teaser_ai._call_gemini_text",
        return_value=None,
    ):
        regen_res = generate_ai_teaser(
            fp,
            options={"format": "executive_points", "tone": "professional"},
            current_draft=baseline,
            previous_variants=[baseline],
            regenerate=True,
        )
    assert regen_res["teaser_text"] != baseline
    assert regen_res["math_verified"] is True

    # 2. Active saved template + changed language/tone produces updated output instead of no-op
    with db_session_factory() as db:
        u = _create_user(db, "Adapter Agent")
        tpl = create_whatsapp_teaser_template(
            db,
            u,
            {
                "name": "Universal Custom",
                "quote_mode": "both",
                "scope": "team",
                "template_body": "Quote {{plate}}\n{{entries_block}}",
                "entry_block_body": "*{{entry_prefix}}{{display_company_name}}*: {{final_payable}}",
                "style_config": {"language": "en", "tone": "professional", "audience": "client"},
            },
        )
        with patch(
            "app.services.marketing_comparison.whatsapp_teaser_ai._call_gemini_text",
            return_value=None,
        ):
            rendered_bm = render_teaser_for_comparison(
                db,
                u,
                data,
                template_id=tpl["id"],
                options={"language": "bm", "tone": "professional", "audience": "client"},
            )
    assert "Pelanggan:" in rendered_bm["teaser_text"] or "Perbandingan" in rendered_bm["teaser_text"]
    assert rendered_bm["math_verified"] is True


def test_whatsapp_teaser_thought_filtering_thinking_budget_and_6m_roadtax() -> None:
    from app.services.marketing_comparison.whatsapp_teaser_ai import _call_gemini_text

    captured_payloads: list[dict] = []

    class _FakeGateway:
        def execute_gemini_request(self, *, payload, parse_fn, priority, **kwargs):
            captured_payloads.append({"payload": payload, "priority": priority})
            return parse_fn(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Internal reasoning RM 99999", "thought": True},
                                    {"text": "Hi Ahmad, "},
                                    {"text": "quote WXX1234 is RM 1,470.00."},
                                ]
                            }
                        }
                    ]
                }
            )

    class _FakePool:
        def get_all_keys(self):
            return ["k1"]

    fake_pool = _FakePool()
    with (
        patch("app.services.marketing_comparison.whatsapp_teaser_ai.get_key_pool", return_value=fake_pool),
        patch("app.services.marketing_comparison.whatsapp_teaser_ai.GeminiAccountManager", _FakePool),
        patch("app.services.ai_fleet_gateway.get_fleet_gateway", return_value=_FakeGateway()),
    ):
        txt = _call_gemini_text(system_instruction="sys", user_prompt="usr")

    assert txt == "Hi Ahmad, quote WXX1234 is RM 1,470.00."
    assert captured_payloads[0]["priority"] == 15
    assert captured_payloads[0]["payload"]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}

    # 6-month roadtax (road_tax / 2) is accepted by numeric verifier
    fp = build_teaser_fact_pack(_sample_comparison_data(road_tax=438.0, runner_fee=20.0))
    ver = verify_teaser_numbers("WXX1234 Estimated Roadtax RM 219.00", fp)
    assert ver["math_verified"] is True


def test_whatsapp_teaser_prefers_shared_all_lane_and_sets_yield(monkeypatch) -> None:
    from types import SimpleNamespace
    from app.services import ai_fleet_gateway as gw_mod
    from app.services.ai_fleet_gateway import GeminiFleetGateway
    from app.services.gemini_account_service import GeminiAccount

    accs = [
        GeminiAccount(id="ext_0", key="AIzaExtOnlyKey12345678", label="Extraction", status="ready", workload_scope="extraction_only"),
        GeminiAccount(id="cop_0", key="AIzaCopOnlyKey12345678", label="Copilot", status="ready", workload_scope="copilot_only"),
        GeminiAccount(id="nm_0", key="AIzaNonMotorKey1234567", label="NonMotor", status="ready", workload_scope="non_motor_only"),
        GeminiAccount(id="all_0", key="AIzaSharedAllKey123456", label="Shared", status="ready", workload_scope="all"),
    ]
    fake_pool = SimpleNamespace(
        _parallel_models=("gemini-3.1-flash-lite",),
        sync_accounts=lambda db=None: None,
        get_accounts=lambda: list(accs),
        get_all_keys=lambda: [a.key for a in accs],
        record_success=lambda **kwargs: None,
        record_failure=lambda *args, **kwargs: None,
        get_last_error_message=lambda: None,
    )
    monkeypatch.setattr(gw_mod, "get_key_pool", lambda: fake_pool)
    gateway = GeminiFleetGateway(force_memory=True)

    res, wait_s, daily = gateway.reserve_lane(purpose="whatsapp_teaser", priority=15)
    assert res is not None
    assert wait_s == 0.0
    assert daily is False
    assert res.account_id == "all_0"
    assert res.account_id not in {"cop_0", "nm_0"}
    assert (gateway._mem_lanes[res.lane_id].interactive_yield_until or 0.0) > 0.0


def test_whatsapp_teaser_zero_roadtax_blueprint_preview_and_role_guard(db_session_factory) -> None:
    with db_session_factory() as db:
        staff = _create_user(db, "Teaser Staff", role="staff")
        guest = _create_user(db, "Viewer Guest", role="guest")
        veh = TrackedVehicle(id=new_id(), vehicle_no="VAA1122")
        db.add(veh)
        db.flush()
        tenure = InsuranceTenure(
            id=new_id(),
            tracked_vehicle_id=veh.id,
            vehicle_no="VAA1122",
            customer_name="Siti Aminah",
            coverage_start_date=datetime(2027, 3, 1, tzinfo=timezone.utc),
            coverage_end_date=datetime(2028, 2, 29, tzinfo=timezone.utc),
            expiry_month="2028-02",
            status="draft",
            road_tax=Decimal("0.00"),
            runner_fee=Decimal("0.00"),
            include_road_tax=False,
            include_runner_fee=False,
        )
        db.add(tenure)
        db.flush()
        entry = TenureComparisonEntry(
            id=new_id(),
            tenure_id=tenure.id,
            company_name="Allianz",
            sum_insured=Decimal("50000.00"),
            motor_premium=Decimal("1000.00"),
            total_payable=Decimal("1000.00"),
            towing_limit="Unlimited",
            waiver_betterment=True,
            excess=Decimal("0.00"),
            is_recommended=True,
        )
        db.add(entry)
        db.commit()

        active_user = staff
        app = FastAPI()
        register_error_handlers(app)
        app.include_router(routes.router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_user] = lambda: active_user
        client = TestClient(app)

        # 1. Zero roadtax hides Estimated Roadtax RM0.00
        state_res = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser/state")
        assert state_res.status_code == 200
        presets = state_res.json()["roadtax_presets"]
        assert "Estimated Roadtax" not in presets["12m"]
        assert "Estimated Roadtax" not in presets["6m"]

        # 2. Read-only live blueprint preview endpoint renders tokens accurately
        prev_res = client.post(
            "/api/comparison/whatsapp-teaser-templates/preview-blueprint",
            json={
                "tenure_id": tenure.id,
                "template_body": "Hi {{customer_name}} ({{plate}})\n{{entries_block}}",
                "entry_block_body": "*{{display_company_name}}*: {{final_payable}}",
                "selected_entry_ids": [entry.id],
            },
        )
        assert prev_res.status_code == 200
        prev_data = prev_res.json()
        assert "Hi Siti Aminah (VAA1122)" in prev_data["preview_text"]
        assert "*Allianz*: RM 1,000.00" in prev_data["preview_text"]
        assert prev_data["math_verified"] is True

        # 3. GET /{tenure_id}/whatsapp-teaser enforces role guard
        active_user = guest
        denied_res = client.get(f"/api/comparison/{tenure.id}/whatsapp-teaser")
        assert denied_res.status_code == 403


def _no_perils_sample_data(
    *,
    basic: Decimal = Decimal("757.10"),
    ncd: float = 55.0,
    motor_premium: Decimal = Decimal("598.00"),
    road_tax: float = 90.0,
    runner_fee: float = 50.0,
    inc_rt: bool = True,
    inc_rf: bool = True,
) -> dict:
    fixed = (Decimal(str(road_tax)) if inc_rt else Decimal("0.00")) + (
        Decimal(str(runner_fee)) if inc_rf else Decimal("0.00")
    )
    total_payable = motor_premium + fixed
    return _sample_comparison_data(
        ncd=ncd,
        road_tax=road_tax,
        runner_fee=runner_fee,
        inc_rt=inc_rt,
        inc_rf=inc_rf,
        entries=[
            {
                "id": "np-1",
                "session_id": "s-np-1",
                "company_name": "Etiqa",
                "sum_insured": 35000.0,
                "valuation_type": "market_value",
                "agreed_value": False,
                "motor_premium": float(motor_premium),
                "exact_motor_premium": float(motor_premium),
                "net_motor_premium": float(motor_premium),
                "total_payable": float(total_payable),
                "exact_total_payable": float(total_payable),
                "net_total_payable": float(total_payable),
                "motor_discount_pct": 0.0,
                "effective_discount": 0.0,
                "basic_figure_amount": float(basic),
                "ncd_percentage": ncd,
                "towing_limit": "Unlimited",
                "waiver_betterment": False,
                "betterment_display": "No",
                "excess": 0.0,
                "special_perils": "Yes",
                "windscreen_sum_insured": 1000.0,
                "is_recommended": True,
                "is_hidden": False,
            }
        ],
    )


def test_no_perils_decimal_math_55pct_and_0pct_ncd() -> None:
    # Owner example: Basic RM 757.10, NCD 55% -> 416.41, Gross 340.69, 8% SST 27.26, Stamp 10.00 -> RM 377.95
    fp = build_teaser_fact_pack(_no_perils_sample_data(), pricing_precision="exact")
    entry = fp["entries"][0]
    assert entry["has_no_perils_option"] is True
    assert entry["no_perils_motor_premium"] == Decimal("377.95")
    assert entry["no_perils_total_payable"] == Decimal("517.95")
    assert entry["no_perils_final_payable"] == Decimal("517.95")

    # 0% NCD: 757.10 + 8% (60.57) + 10.00 = 827.67
    fp0 = build_teaser_fact_pack(
        _no_perils_sample_data(
            ncd=0.0,
            motor_premium=Decimal("1050.00"),
            road_tax=0.0,
            runner_fee=0.0,
            inc_rt=False,
            inc_rf=False,
        ),
        pricing_precision="exact",
    )
    e0 = fp0["entries"][0]
    assert e0["has_no_perils_option"] is True
    assert e0["no_perils_motor_premium"] == Decimal("827.67")
    assert e0["no_perils_total_payable"] == Decimal("827.67")


def test_roadtax_included_label_and_no_perils_across_all_styles() -> None:
    fp = build_teaser_fact_pack(_no_perils_sample_data(), pricing_precision="exact")

    # Default include_no_perils=False hides no-perils section while clarifying Roadtax & Runner Fee Included & bolding prices
    default_msg = render_builtin_teaser(fp, {"format": "executive_points"})
    assert "• Motor Insurance: *RM 598.00*" in default_msg
    assert "*TOTAL PAYABLE (Roadtax & Runner Fee Included): RM 738.00*" in default_msg
    assert "BASIC MOTOR INSURANCE ONLY" not in default_msg
    assert "377.95" not in default_msg
    assert verify_teaser_numbers(default_msg, fp)["math_verified"] is True

    # Roadtax only / Runner only
    rt_only_msg = render_builtin_teaser(
        build_teaser_fact_pack(_no_perils_sample_data(runner_fee=0.0, inc_rf=False)),
        {"format": "executive_points"},
    )
    assert "(Roadtax Included)" in rt_only_msg
    rf_only_msg = render_builtin_teaser(
        build_teaser_fact_pack(_no_perils_sample_data(road_tax=0.0, inc_rt=False)),
        {"format": "executive_points"},
    )
    assert "(Runner Fee Included)" in rf_only_msg

    # Checkbox checked renders a SEPARATE no-perils section AFTER the main comparison across all 4 styles
    for style in ("executive_points", "value_pitch", "short_ping", "conversational"):
        msg = render_builtin_teaser(fp, {"format": style, "include_no_perils": True, "tone": "friendly"})
        assert "*RM 377.95*" in msg
        assert "RM 517.95*" in msg
        assert "* *" not in msg
        assert "\n\n\n" not in msg
        assert "Roadtax & Runner Fee Included" in msg or "Roadtax & Runner Fee included" in msg
        if style in {"executive_points", "value_pitch"}:
            main_part, np_part = msg.split("BASIC MOTOR INSURANCE ONLY", 1)
            assert "377.95" not in main_part
            assert "517.95" not in main_part
            assert "━━━━━━━━━━━━━━━━━━━━━━" in main_part
            assert "*RM 377.95*" in np_part
            assert "*Total Payable (Roadtax & Runner Fee Included): RM 517.95*" in np_part
        assert verify_teaser_numbers(msg, fp)["math_verified"] is True

    # All 4 tones produce distinct phrasing for the separate no-perils section
    tone_msgs = {
        t: render_builtin_teaser(fp, {"format": "executive_points", "include_no_perils": True, "tone": t})
        for t in ("professional", "friendly", "direct", "casual")
    }
    assert len(set(tone_msgs.values())) == 4
    assert "In case you're interested" in tone_msgs["friendly"]
    assert "Should you prefer" in tone_msgs["professional"]

    # Value Highlight + notes with comparative RM deltas + RM towing/perils verify with 0 warnings
    rich_data = _no_perils_sample_data()
    rich_data["entries"][0]["towing_limit"] = "RM 300"
    rich_data["entries"][0]["ranking_explanation"] = "RM 83.30 cheaper than Takaful Malaysia"
    rich_data["entries"][0]["detailed_perils"] = [{"name": "PA Coverage", "coverage_limit": "RM 15,000"}]
    fp_rich = build_teaser_fact_pack(rich_data, pricing_precision="exact")
    rich_msg = render_builtin_teaser(
        fp_rich,
        {"format": "value_pitch", "include_no_perils": True, "include_perils": True, "include_specs": True},
    )
    rich_ver = verify_teaser_numbers(rich_msg, fp_rich)
    assert rich_ver["math_verified"] is True
    assert rich_ver["math_warnings"] == []

    # Blueprint without explicit {{no_perils_section}} places the separate no-perils section after entries_block
    bp_msg = render_blueprint(
        "{{header_title}}\n{{entries_block}}",
        "*{{display_company_name}}*\n   • Motor: {{motor_premium}}\n   • Total {{roadtax_included_tag}}: {{final_payable}}",
        fp,
        {"include_no_perils": True},
    )
    assert "BASIC MOTOR INSURANCE ONLY" in bp_msg
    assert bp_msg.index("RM 738.00") < bp_msg.index("BASIC MOTOR INSURANCE ONLY")
    assert "*RM 377.95*" in bp_msg
    assert "*Total Payable (Roadtax & Runner Fee Included): RM 517.95*" in bp_msg
    assert verify_teaser_numbers(bp_msg, fp)["math_verified"] is True


def test_pricing_precision_parity_exact_5cent_and_whole() -> None:
    data = _no_perils_sample_data(motor_premium=Decimal("1002.67"))
    fp_exact = build_teaser_fact_pack(data, pricing_precision="exact")
    assert fp_exact["entries"][0]["motor_premium"] == Decimal("1002.67")
    assert fp_exact["entries"][0]["total_payable"] == Decimal("1142.67")
    assert fp_exact["entries"][0]["no_perils_motor_premium"] == Decimal("377.95")

    fp_5c = build_teaser_fact_pack(data, pricing_precision="5cent")
    assert fp_5c["entries"][0]["motor_premium"] == Decimal("1002.70")
    assert fp_5c["entries"][0]["total_payable"] == Decimal("1142.70")
    assert fp_5c["entries"][0]["no_perils_motor_premium"] == Decimal("377.95")

    fp_whole = build_teaser_fact_pack(data, pricing_precision="whole")
    assert fp_whole["entries"][0]["motor_premium"] == Decimal("1003.00")
    assert fp_whole["entries"][0]["total_payable"] == Decimal("1143.00")
    assert fp_whole["entries"][0]["no_perils_motor_premium"] == Decimal("378.00")
    assert fp_whole["entries"][0]["no_perils_total_payable"] == Decimal("518.00")
    whole_msg = render_builtin_teaser(fp_whole, {"format": "executive_points", "include_no_perils": True})
    assert "RM 1,003.00" in whole_msg
    assert "RM 1,143.00" in whole_msg
    assert "RM 378.00" in whole_msg
    assert "RM 518.00" in whole_msg
    assert verify_teaser_numbers(whole_msg, fp_whole)["math_verified"] is True


def test_skips_no_perils_when_missing_basic_or_already_basic() -> None:
    fp_nb = build_teaser_fact_pack(_no_perils_sample_data(basic=Decimal("0.00")))
    assert fp_nb["entries"][0]["has_no_perils_option"] is False
    assert "Without Add-ons / Perils" not in render_builtin_teaser(fp_nb, {"include_no_perils": True})

    fp_ab = build_teaser_fact_pack(_no_perils_sample_data(motor_premium=Decimal("377.95")))
    assert fp_ab["entries"][0]["has_no_perils_option"] is False
    assert "Without Add-ons / Perils" not in render_builtin_teaser(fp_ab, {"include_no_perils": True})
