"""Hermetic tests for Person In Charge (PIC) / SubAgents and Motor Renewal Ledger APIs."""

from datetime import datetime, timezone
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import routes
from app.api.deps import current_user, get_db
from app.core.errors import register_error_handlers
from app.models.tables import (
    Base,
    Batch,
    CustomerAccount,
    InsuranceTenure,
    OutputTemplateConfig,
    PersonInCharge,
    QuotationDraft,
    Session as SessionModel,
    Subagent,
    TemplatePageProfile,
    TemplateRevision,
    TrackedVehicle,
    UploadedFile,
    User,
    new_id,
)
from app.services.generation_service import build_render_snapshot_context


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def test_user(db_session: Session):
    user = User(
        id=new_id(),
        email="staff@risklocker.local",
        password_hash="dummy_hash",
        name="Staff Member",
        role="staff",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def client(db_session: Session, test_user: User):
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router, prefix="/api")

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[current_user] = lambda: test_user

    with TestClient(app) as test_client:
        yield test_client


def test_pic_crud_and_metrics(client: TestClient, db_session: Session):
    # 1. Create a SubAgent with BNI group and 2% commission
    res_sub = client.post(
        "/api/pics",
        json={
            "name": "Gina Tee",
            "type": "subagent",
            "agency_group": "BNI",
            "commission_rate": 2.0,
            "phone": "+60123456789",
            "email": "gina@bni.local",
            "notes": "Handles high volume corporate renewals",
        },
    )
    assert res_sub.status_code == 201
    gina = res_sub.json()
    assert gina["name"] == "Gina Tee"
    assert gina["type"] == "subagent"
    assert gina["commission_rate"] == 2.0

    # 2. Create a Company Personnel (0% commission)
    res_pic = client.post(
        "/api/pics",
        json={
            "name": "Tan Yao Feng (Fleet Manager)",
            "type": "company_personnel",
            "agency_group": None,
            "commission_rate": 0.0,
            "phone": "+60198765432",
        },
    )
    assert res_pic.status_code == 201
    tan = res_pic.json()
    assert tan["name"] == "Tan Yao Feng (Fleet Manager)"
    assert tan["commission_rate"] == 0.0

    # 3. List PICs with type filter
    res_list = client.get("/api/pics?type=subagent")
    assert res_list.status_code == 200
    subagents = res_list.json()
    assert len(subagents) == 1
    assert subagents[0]["name"] == "Gina Tee"

    # 4. Update PIC
    res_update = client.patch(
        f"/api/pics/{gina['id']}",
        json={"phone": "+60129998877", "commission_rate": 2.5},
    )
    assert res_update.status_code == 200
    assert res_update.json()["phone"] == "+60129998877"
    assert res_update.json()["commission_rate"] == 2.5

    # 5. Delete PIC
    res_del = client.delete(f"/api/pics/{tan['id']}")
    assert res_del.status_code == 200
    assert res_del.json()["ok"] is True


def test_tenure_stage_summary_and_ledger_fields(client: TestClient, db_session: Session):
    # 1. Create a tracked vehicle and tenure for January 2027
    veh = TrackedVehicle(id=new_id(), vehicle_no="JYP3000")
    db_session.add(veh)
    db_session.flush()

    now = datetime(2027, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    end = datetime(2027, 1, 31, 23, 59, 59, tzinfo=timezone.utc)

    t1 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="JYP3000",
        customer_name="TAN YAO FENG",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-01",
        stage="Quotations",
        business_type="New Business",
        comment="Quote for 2027",
    )
    t2 = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="JWR8053",
        customer_name="CSH BAKERY & CONFECTIONERY",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-01",
        stage="UCD Invoice to Client",
        business_type="Renewal",
        key_in_ucd=True,
    )
    db_session.add_all([t1, t2])
    db_session.commit()

    # 2. Test Stage KPI Summary API
    res_kpi = client.get("/api/tenures/stage-summary?year=2027&month=1")
    assert res_kpi.status_code == 200
    kpi_data = res_kpi.json()
    assert kpi_data["quotations"] == 1
    assert kpi_data["ucd_invoice_to_client"] == 1
    assert kpi_data["total"] == 2

    # 3. Test Patching Ledger Fields inline
    res_patch = client.patch(
        f"/api/tenures/{t1.id}/ledger-fields",
        json={
            "stage": "UCD Invoice to Client",
            "key_in_ucd": True,
            "print_roadtax": "Yes",
            "roadtax_receipt": "Yes",
            "client_payment_received": True,
            "sub_agent_name": "Gina Tee",
            "comment": "Keyed in UCD, roadtax printed",
        },
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["stage"] == "UCD Invoice to Client"

    # 4. Verify GET /api/tenures returns the updated ledger fields
    res_list = client.get("/api/tenures?year=2027&month=1")
    assert res_list.status_code == 200
    items = res_list.json()["items"]
    assert len(items) == 2
    patched_item = next(i for i in items if i["id"] == t1.id)
    assert patched_item["stage"] == "UCD Invoice to Client"
    assert patched_item["key_in_ucd"] is True
    assert patched_item["print_roadtax"] == "Yes"
    assert patched_item["sub_agent_name"] == "Gina Tee"
    assert patched_item["comment"] == "Keyed in UCD, roadtax printed"


def test_create_tenure_with_chassis_number_and_batch_loading(client: TestClient, db_session: Session):
    """Verify creating a vehicle policy deal anchored on Chassis No. for unregistered vehicles."""
    res_create = client.post(
        "/api/tenures",
        json={
            "customer_name": "Datuk Seri Bernard",
            "chassis_no": "VIN-BMW-2026-XYZ",
            "coverage_start_date": "2026-10-15",
            "coverage_end_date": "2027-10-14",
            "ic_no": "750312-10-5566",
            "car_model": "BMW i4 eDrive35",
            "sub_agent_name": "Gina Tee",
            "windscreen_target": 3500.0,
            "road_tax": 0.0,
            "runner_fee": 10.0,
        },
    )
    assert res_create.status_code == 200
    deal = res_create.json()
    assert deal["chassis_no"] == "VINBMW2026XYZ"
    assert deal["vehicle_no"] == "N/A"
    assert deal["customer_name"] == "Datuk Seri Bernard"

    # Query ledger endpoint to ensure batch session loading works cleanly
    res_list = client.get("/api/tenures?search=Bernard")
    assert res_list.status_code == 200
    items = res_list.json()["items"]
    assert len(items) >= 1
    found = next(i for i in items if i["id"] == deal["id"])
    assert found["vehicle_no"] == "N/A"
    assert found["chassis_no"] == "VINBMW2026XYZ"
    assert found["customer_name"] == "Datuk Seri Bernard"
    assert found["sub_agent_name"] == "Gina Tee"


def test_ledger_customer_name_and_subagent_sorting_and_filtering(client: TestClient, db_session: Session):
    """Customer-name sorting uses customer_name only (case-insensitive, blanks last) and subagent filtering/sorting works across endpoints."""
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    end = datetime(2027, 5, 31, tzinfo=timezone.utc)

    sa_alpha = Subagent(id=new_id(), name="Alpha Agent", whatsapp_number="60120001111", is_active=True)
    sa_zeta = Subagent(id=new_id(), name="Zeta Broker", whatsapp_number="60120002222", is_active=True)
    v1 = TrackedVehicle(id=new_id(), vehicle_no="ZZZ1111")
    v2 = TrackedVehicle(id=new_id(), vehicle_no="AAA9999")
    v3 = TrackedVehicle(id=new_id(), vehicle_no="MMM5555")
    v4 = TrackedVehicle(id=new_id(), vehicle_no="BBB2222")
    db_session.add_all([sa_alpha, sa_zeta, v1, v2, v3, v4])
    db_session.flush()

    t_alice = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v1.id,
        vehicle_no="ZZZ1111",
        customer_name="Alice Tan",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-05",
        stage="Quotations",
        subagent_id=sa_zeta.id,
        subagent_mode="subagent",
        sub_agent_name=sa_zeta.name,
    )
    t_bob = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v2.id,
        vehicle_no="AAA9999",
        customer_name="bob lim",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-05",
        stage="Quotations",
        subagent_id=sa_alpha.id,
        subagent_mode="subagent",
        sub_agent_name=sa_alpha.name,
    )
    t_zara = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v3.id,
        vehicle_no="MMM5555",
        customer_name="Zara Holdings",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-05",
        stage="Quotations",
        subagent_id=None,
        subagent_mode="individual",
    )
    t_blank = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v4.id,
        vehicle_no="BBB2222",
        customer_name="",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-05",
        stage="Quotations",
        subagent_id=None,
        subagent_mode="unassigned",
    )
    db_session.add_all([t_alice, t_bob, t_zara, t_blank])
    db_session.commit()

    # ASC: Alice Tan, bob lim, Zara Holdings, "" (blank last)
    res_asc = client.get("/api/tenures?year=2027&month=5&sort_by=customer_name&sort_dir=asc")
    assert res_asc.status_code == 200
    names_asc = [item["customer_name"] for item in res_asc.json()["items"]]
    assert names_asc == ["Alice Tan", "bob lim", "Zara Holdings", ""]

    # DESC: Zara Holdings, bob lim, Alice Tan, "" (blank still last)
    res_desc = client.get("/api/tenures?year=2027&month=5&sort_by=customer_name&sort_dir=desc")
    assert res_desc.status_code == 200
    names_desc = [item["customer_name"] for item in res_desc.json()["items"]]
    assert names_desc == ["Zara Holdings", "bob lim", "Alice Tan", ""]

    # Subagent filter: unassigned / individual / specific subagent_id
    res_unassigned = client.get("/api/tenures?year=2027&month=5&subagent_filter=unassigned")
    assert [i["id"] for i in res_unassigned.json()["items"]] == [t_blank.id]

    res_individual = client.get("/api/tenures?year=2027&month=5&subagent_filter=individual")
    assert [i["id"] for i in res_individual.json()["items"]] == [t_zara.id]

    res_alpha = client.get(f"/api/tenures?year=2027&month=5&subagent_filter={sa_alpha.id}")
    assert [i["id"] for i in res_alpha.json()["items"]] == [t_bob.id]

    res_sum_alpha = client.get(f"/api/tenures/stage-summary?year=2027&month=5&subagent_filter={sa_alpha.id}")
    assert res_sum_alpha.status_code == 200
    assert res_sum_alpha.json()["total"] == 1

    # Subagent sort ASC puts Alpha Agent before Zeta Broker
    res_sa_sort = client.get("/api/tenures?year=2027&month=5&sort_by=subagent&sort_dir=asc")
    assert res_sa_sort.status_code == 200
    ids_sa_sort = [i["id"] for i in res_sa_sort.json()["items"]]
    assert ids_sa_sort.index(t_bob.id) < ids_sa_sort.index(t_alice.id)


def test_subagent_crud_lifecycle_and_soft_delete(client: TestClient, db_session: Session):
    """Subagent CRUD supports WhatsApp + optional fields, duplicate 409, rename propagation, and delete unlinking open tenures only."""
    res_create = client.post(
        "/api/subagents",
        json={
            "name": "Kelvin Motors",
            "whatsapp_number": "+60123334444",
            "email": "kelvin@example.com",
        },
    )
    assert res_create.status_code == 201
    kelvin = res_create.json()
    assert kelvin["name"] == "Kelvin Motors"
    assert kelvin["whatsapp_number"] == "+60123334444"

    # Case-insensitive duplicate rejected with 409
    res_dup = client.post("/api/subagents", json={"name": "kelvin motors", "whatsapp_number": "60199998888"})
    assert res_dup.status_code == 409

    now = datetime(2026, 7, 1, tzinfo=timezone.utc)
    end = datetime(2027, 6, 30, tzinfo=timezone.utc)
    v_open = TrackedVehicle(id=new_id(), vehicle_no="WAA1122")
    v_closed = TrackedVehicle(id=new_id(), vehicle_no="WBB3344")
    db_session.add_all([v_open, v_closed])
    db_session.flush()

    open_t = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v_open.id,
        vehicle_no="WAA1122",
        customer_name="Open Client",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-06",
        stage="Quotations",
        status="draft",
        subagent_id=kelvin["id"],
        subagent_mode="subagent",
        sub_agent_name=kelvin["name"],
    )
    closed_t = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=v_closed.id,
        vehicle_no="WBB3344",
        customer_name="Closed Client",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-06",
        stage="Issue Policy",
        status="hit",
        subagent_id=kelvin["id"],
        subagent_mode="subagent",
        sub_agent_name=kelvin["name"],
    )
    db_session.add_all([open_t, closed_t])
    db_session.commit()

    # Portfolio detail includes assigned tenures
    res_detail = client.get(f"/api/subagents/{kelvin['id']}")
    assert res_detail.status_code == 200
    assert len(res_detail.json()["tenures"]) == 2

    # Rename propagates to open tenure
    res_patch = client.patch(
        f"/api/subagents/{kelvin['id']}",
        json={"name": "Kelvin Motors Sdn Bhd", "whatsapp_number": "60125556666"},
    )
    assert res_patch.status_code == 200
    db_session.refresh(open_t)
    assert open_t.sub_agent_name == "Kelvin Motors Sdn Bhd"

    # Soft delete resets open tenure to unassigned while preserving closed snapshot name
    res_del = client.delete(f"/api/subagents/{kelvin['id']}")
    assert res_del.status_code == 200
    assert res_del.json()["unlinked_open_tenures"] == 1
    db_session.refresh(open_t)
    db_session.refresh(closed_t)
    assert open_t.subagent_mode == "unassigned"
    assert open_t.subagent_id is None
    assert open_t.sub_agent_name is None
    assert closed_t.subagent_id is None
    assert closed_t.sub_agent_name == "Kelvin Motors Sdn Bhd"


def test_subagent_hierarchy_individual_vs_corporate_and_term_override(client: TestClient, db_session: Session):
    """Individual accounts stay per-vehicle; corporate accounts cascade & auto-inherit across fleet while supporting per-tenure overrides."""
    sa_corp = client.post("/api/subagents", json={"name": "Fleet Agent Ali", "whatsapp_number": "60171112222"}).json()
    sa_veh = client.post("/api/subagents", json={"name": "Personal Agent Mei", "whatsapp_number": "60173334444"}).json()

    now = datetime(2026, 8, 1, tzinfo=timezone.utc)
    end = datetime(2027, 7, 31, tzinfo=timezone.utc)

    # 1. Individual customer with 2 vehicles
    ind_cust = CustomerAccount(
        id=new_id(),
        entity_type="individual",
        id_type="nric",
        id_number="900101105555",
        canonical_name="Ah Chong",
    )
    v_ind_a = TrackedVehicle(id=new_id(), customer_id=ind_cust.id, vehicle_no="JAA1001")
    v_ind_b = TrackedVehicle(id=new_id(), customer_id=ind_cust.id, vehicle_no="JBB2002")
    db_session.add_all([ind_cust, v_ind_a, v_ind_b])
    db_session.flush()

    t_ind_a = InsuranceTenure(
        id=new_id(),
        customer_id=ind_cust.id,
        tracked_vehicle_id=v_ind_a.id,
        vehicle_no="JAA1001",
        customer_name="Ah Chong",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-07",
        stage="Quotations",
    )
    t_ind_b = InsuranceTenure(
        id=new_id(),
        customer_id=ind_cust.id,
        tracked_vehicle_id=v_ind_b.id,
        vehicle_no="JBB2002",
        customer_name="Ah Chong",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-07",
        stage="Quotations",
    )
    db_session.add_all([t_ind_a, t_ind_b])
    db_session.commit()

    # Assign Personal Agent Mei on Vehicle A -> Vehicle B stays unassigned
    res_ind = client.patch(
        f"/api/tenures/{t_ind_a.id}/subagent",
        json={"mode": "subagent", "subagent_id": sa_veh["id"], "scope": "auto"},
    )
    assert res_ind.status_code == 200
    db_session.refresh(v_ind_a)
    db_session.refresh(v_ind_b)
    db_session.refresh(t_ind_b)
    assert v_ind_a.subagent_id == sa_veh["id"]
    assert v_ind_b.subagent_id is None
    assert t_ind_b.subagent_mode == "unassigned"

    # 2. Corporate account with 2 fleet vehicles
    corp_cust = CustomerAccount(
        id=new_id(),
        entity_type="company",
        id_type="brn",
        id_number="202001019999",
        canonical_name="ABC Logistics Sdn Bhd",
    )
    v_c1 = TrackedVehicle(id=new_id(), customer_id=corp_cust.id, vehicle_no="WTR111", vehicle_type="Lorry")
    v_c2 = TrackedVehicle(id=new_id(), customer_id=corp_cust.id, vehicle_no="WTR222", vehicle_type="Lorry")
    db_session.add_all([corp_cust, v_c1, v_c2])
    db_session.flush()

    t_c1 = InsuranceTenure(
        id=new_id(),
        customer_id=corp_cust.id,
        tracked_vehicle_id=v_c1.id,
        vehicle_no="WTR111",
        customer_name="ABC Logistics Sdn Bhd",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-07",
        stage="Quotations",
    )
    t_c2 = InsuranceTenure(
        id=new_id(),
        customer_id=corp_cust.id,
        tracked_vehicle_id=v_c2.id,
        vehicle_no="WTR222",
        customer_name="ABC Logistics Sdn Bhd",
        coverage_start_date=now,
        coverage_end_date=end,
        expiry_month="2027-07",
        stage="Quotations",
    )
    # Legacy open tenure attached to v_c2 with customer_id=None must also cascade
    t_c2_unlinked = InsuranceTenure(
        id=new_id(),
        customer_id=None,
        tracked_vehicle_id=v_c2.id,
        vehicle_no="WTR222",
        customer_name="ABC Logistics Sdn Bhd",
        coverage_start_date=datetime(2027, 8, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2028, 7, 31, tzinfo=timezone.utc),
        expiry_month="2028-07",
        stage="Quotations",
    )
    db_session.add_all([t_c1, t_c2, t_c2_unlinked])
    db_session.commit()

    # Assign company-wide -> cascades across CustomerAccount, both vehicles, all 3 open tenures
    res_corp = client.patch(
        f"/api/tenures/{t_c1.id}/subagent",
        json={"mode": "subagent", "subagent_id": sa_corp["id"], "scope": "company"},
    )
    assert res_corp.status_code == 200
    assert res_corp.json()["updated_vehicles_count"] == 2
    assert res_corp.json()["updated_tenures_count"] == 3
    db_session.refresh(corp_cust)
    db_session.refresh(t_c2)
    db_session.refresh(t_c2_unlinked)
    assert corp_cust.subagent_id == sa_corp["id"]
    assert t_c2.subagent_id == sa_corp["id"]
    assert t_c2_unlinked.subagent_id == sa_corp["id"]

    # Override t_c2 only for this tenure to Individual (direct) without changing company default
    res_override = client.patch(
        f"/api/tenures/{t_c2.id}/subagent",
        json={"mode": "individual", "scope": "tenure"},
    )
    assert res_override.status_code == 200
    db_session.refresh(t_c2)
    db_session.refresh(corp_cust)
    db_session.refresh(t_c1)
    assert t_c2.subagent_mode == "individual"
    assert t_c2.subagent_id is None
    assert corp_cust.subagent_id == sa_corp["id"]
    assert t_c1.subagent_id == sa_corp["id"]

    # Brand new commercial vehicle created for ABC Logistics auto-inherits company's subagent!
    res_new = client.post(
        "/api/tenures",
        json={
            "vehicle_no": "WTR333",
            "customer_name": "ABC Logistics Sdn Bhd",
            "ic_no": "202001019999",
            "coverage_start_date": "2026-09-01",
            "coverage_end_date": "2027-08-31",
        },
    )
    assert res_new.status_code == 200
    new_deal = res_new.json()
    assert new_deal["subagent"]["mode"] == "subagent"
    assert new_deal["subagent"]["subagent_id"] == sa_corp["id"]


def test_company_fleets_and_commercial_vehicle_assignment(client: TestClient, db_session: Session):
    """Companies & commercial vehicles page endpoints list fleets, unlinked lorries, and inherit company subagent when linked."""
    sa = client.post("/api/subagents", json={"name": "Commercial Agent Ben", "whatsapp_number": "60167778888"}).json()

    res_comp = client.post(
        "/api/subagents/companies",
        json={
            "name": "Mega Haulage Sdn Bhd",
            "id_number": "202101055555",
            "subagent_mode": "subagent",
            "subagent_id": sa["id"],
        },
    )
    assert res_comp.status_code == 201
    comp = res_comp.json()

    # Create an unlinked commercial lorry owned by a personal name
    ind = CustomerAccount(
        id=new_id(),
        entity_type="individual",
        id_type="nric",
        id_number="880808081234",
        canonical_name="Driver Samad",
    )
    lorry = TrackedVehicle(
        id=new_id(),
        customer_id=ind.id,
        vehicle_no="JPG8899",
        car_model="ISUZU NPR PRO LORRY",
        vehicle_type="Lorry",
    )
    db_session.add_all([ind, lorry])
    db_session.flush()
    lorry_t = InsuranceTenure(
        id=new_id(),
        customer_id=ind.id,
        tracked_vehicle_id=lorry.id,
        vehicle_no="JPG8899",
        customer_name="Driver Samad",
        coverage_start_date=datetime(2026, 5, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 4, 30, tzinfo=timezone.utc),
        expiry_month="2027-04",
        stage="Quotations",
    )
    db_session.add(lorry_t)
    db_session.commit()

    res_fleets = client.get("/api/subagents/companies?only_commercial=true")
    assert res_fleets.status_code == 200
    data = res_fleets.json()
    assert any(u["id"] == lorry.id for u in data["unlinked_commercial_vehicles"])

    # Assign lorry to Mega Haulage Sdn Bhd + inherit company subagent
    res_assign = client.patch(
        f"/api/subagents/companies/vehicles/{lorry.id}/assign-company",
        json={"customer_id": comp["id"], "inherit_company_subagent": True},
    )
    assert res_assign.status_code == 200
    assert res_assign.json()["updated_open_tenures"] == 1
    db_session.refresh(lorry_t)
    assert lorry_t.customer_id == comp["id"]
    assert lorry_t.subagent_id == sa["id"]
    assert lorry_t.subagent_mode == "subagent"


def test_pdf_and_snapshot_isolation_excludes_subagent(client: TestClient, db_session: Session, test_user: User):
    """Subagent info appears on operational workspace snapshot top-level only and NEVER leaks into draft fields or render context."""
    sa = Subagent(id=new_id(), name="Secret Agent 007", whatsapp_number="60110000007", is_active=True)
    veh = TrackedVehicle(id=new_id(), vehicle_no="VAA7788")
    db_session.add_all([sa, veh])
    db_session.flush()

    tenure = InsuranceTenure(
        id=new_id(),
        tracked_vehicle_id=veh.id,
        vehicle_no="VAA7788",
        customer_name="TAN WEI MING",
        coverage_start_date=datetime(2026, 4, 1, tzinfo=timezone.utc),
        coverage_end_date=datetime(2027, 3, 31, tzinfo=timezone.utc),
        expiry_month="2027-03",
        stage="Quotations",
        subagent_id=sa.id,
        subagent_mode="subagent",
        sub_agent_name=sa.name,
    )
    page_prof = TemplatePageProfile(
        id=new_id(),
        profile_key="a4_portrait",
        name="A4",
        width=794,
        height=1123,
        unit="px",
    )
    tmpl = OutputTemplateConfig(id=new_id(), name="Design 2")
    batch = Batch(id=new_id(), owner_id=test_user.id, name="Test Batch")
    db_session.add_all([tenure, page_prof, tmpl, batch])
    db_session.flush()

    tmpl_rev = TemplateRevision(
        id=new_id(),
        template_id=tmpl.id,
        page_profile_id=page_prof.id,
        revision_number=1,
        state="published",
        config={"blocks": []},
        config_hash="hash1",
    )
    uploaded = UploadedFile(
        id=new_id(),
        batch_id=batch.id,
        owner_id=test_user.id,
        original_filename="quote.pdf",
        content_type="application/pdf",
        size_bytes=100,
        storage_path="uploads/test_quote.pdf",
        storage_sha256="abc123",
    )
    db_session.add_all([tmpl_rev, uploaded])
    db_session.flush()

    draft = QuotationDraft(
        id=new_id(),
        uploaded_file_id=uploaded.id,
        owner_id=test_user.id,
        template_revision_id=tmpl_rev.id,
        fields={
            "vehicle_no": "VAA7788",
            "customer_name": "TAN WEI MING",
            "total_amount": "1500.00",
        },
    )
    db_session.add(draft)
    db_session.flush()

    sess = SessionModel(
        id=new_id(),
        owner_id=test_user.id,
        uploaded_file_id=uploaded.id,
        draft_id=draft.id,
        tracked_vehicle_id=veh.id,
        tenure_id=tenure.id,
        status="active",
    )
    db_session.add(sess)
    db_session.commit()

    # 1. Render context used for PDF/HTML snapshots must never include subagent keys or values
    fields_ctx, _extra_ctx = build_render_snapshot_context(db_session, draft, tmpl_rev)
    assert all("subagent" not in str(k).lower() for k in fields_ctx.keys())
    assert "Secret Agent 007" not in str(fields_ctx)
    assert "60110000007" not in str(fields_ctx)

    # 2. Workspace API exposes operational top-level `subagent` on `workspace` for UI header, NOT inside `fields`
    res_ws = client.get(f"/api/sessions/{sess.id}/workspace")
    assert res_ws.status_code == 200
    ws_data = res_ws.json()["workspace"]
    assert ws_data["subagent"]["mode"] == "subagent"
    assert ws_data["subagent"]["subagent_name"] == "Secret Agent 007"
    assert all("subagent" not in str(k).lower() for k in ws_data["fields"].keys())


def test_subagent_workflow_policy_get_put_rbac_and_persistence(client: TestClient, db_session: Session, test_user: User):
    """Workflow policy defaults OFF via read-only operational GET, enforces admin RBAC on /settings/*, and persists across fresh DB queries."""
    from app.models.tables import AppSetting

    # 1. Read-only operational GET defaults to False and writes zero AppSetting rows; /settings/* rejects staff (403)
    res_staff_get = client.get("/api/workflow-policy")
    assert res_staff_get.status_code == 200
    assert res_staff_get.json()["require_subagent_before_workspace"] is False
    assert res_staff_get.json()["can_edit"] is False
    assert db_session.get(AppSetting, "subagent_workflow_policy") is None
    assert client.get("/api/settings/workflow-policy").status_code == 403

    # 2. Staff user cannot toggle workflow policy (403)
    res_staff_put = client.put(
        "/api/settings/workflow-policy",
        json={"require_subagent_before_workspace": True},
    )
    assert res_staff_put.status_code == 403

    # 3. Admin user can toggle ON and OFF with real DB persistence
    test_user.role = "admin"
    db_session.commit()

    res_on = client.put(
        "/api/settings/workflow-policy",
        json={"require_subagent_before_workspace": True},
    )
    assert res_on.status_code == 200
    assert res_on.json()["require_subagent_before_workspace"] is True
    assert res_on.json()["can_edit"] is True

    db_session.expire_all()
    row_on = db_session.get(AppSetting, "subagent_workflow_policy")
    assert row_on is not None
    assert row_on.value == {"require_subagent_before_workspace": True}
    assert client.get("/api/settings/workflow-policy").json()["require_subagent_before_workspace"] is True

    res_off = client.put(
        "/api/settings/workflow-policy",
        json={"require_subagent_before_workspace": False},
    )
    assert res_off.status_code == 200
    assert res_off.json()["require_subagent_before_workspace"] is False

    db_session.expire_all()
    row_off = db_session.get(AppSetting, "subagent_workflow_policy")
    assert row_off is not None
    assert row_off.value == {"require_subagent_before_workspace": False}
    assert client.get("/api/settings/workflow-policy").json()["require_subagent_before_workspace"] is False



