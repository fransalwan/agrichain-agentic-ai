"""Verification suite for Multi-Company Tenant Isolation & Option 2 Per-Enterprise Ports (8000-8005)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from src.api.agrofarm_app import app as agrofarm_app
from src.api.coldchain_app import app as coldchain_app
from src.api.freshfood_app import app as freshfood_app
from src.api.koperasi_app import app as koperasi_app
from src.api.orchestrator_app import app as orchestrator_app
from src.api.supermart_app import app as supermart_app
from src.models.milp_fefo import solve_multi_company_milp_fefo
from src.protocols.company_registry import ENTERPRISE_PORTS, list_companies
from src.protocols.fipa_epcis import HarvestBatch


def test_option2_six_independent_service_apps_health_and_ports():
    service_apps = [
        ("global", 8000, orchestrator_app),
        ("agrofarm", 8001, agrofarm_app),
        ("koperasi", 8002, koperasi_app),
        ("freshfood", 8003, freshfood_app),
        ("coldchain", 8004, coldchain_app),
        ("supermart", 8005, supermart_app),
    ]
    for svc_key, expected_port, svc_app in service_apps:
        client = TestClient(svc_app)
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "healthy"
        assert body["service"] == svc_key
        assert body["service_port"] == expected_port
        assert body["service_ports"] == ENTERPRISE_PORTS
        if svc_key != "global":
            assert len(body["companies_served"]) == 2


def test_company_registry_endpoint_lists_all_10_partner_companies():
    client = TestClient(orchestrator_app)
    r = client.get("/api/v1/companies")
    assert r.status_code == 200
    body = r.json()
    assert body["total_companies"] == 10
    assert set(body["by_enterprise"].keys()) == {"agrofarm", "koperasi", "freshfood", "coldchain", "supermart"}
    for ent, comps in body["by_enterprise"].items():
        assert len(comps) == 2
        assert all(c["service_port"] == ENTERPRISE_PORTS[ent] for c in comps)


def test_freshfood_multi_company_isolation_and_distinct_plant_schedules():
    client = TestClient(freshfood_app)

    # FreshFood Bandung (2000 kg reg) vs FreshFood Surabaya (1500 kg reg)
    r_bdg = client.post(
        "/api/v1/freshfood/schedule",
        headers={"X-Scoped-Token": "tok_freshfood_bdg_v1"},
        json={"include_overtime": False},
    )
    assert r_bdg.status_code == 200
    assert r_bdg.json()["company_id"] == "freshfood_bdg"
    assert r_bdg.json()["regular_capacity_kg"] == 2000.0
    assert r_bdg.json()["receiving_dock_window"]["open_time"] == "08:15"

    r_sby = client.post(
        "/api/v1/freshfood/schedule",
        headers={"X-Scoped-Token": "tok_freshfood_sby_v1"},
        json={"include_overtime": False},
    )
    assert r_sby.status_code == 200
    assert r_sby.json()["company_id"] == "freshfood_sby"
    assert r_sby.json()["regular_capacity_kg"] == 1500.0
    assert r_sby.json()["receiving_dock_window"]["open_time"] == "08:30"

    # Cross-company competitor access MUST be denied with HTTP 403
    r_cross = client.post(
        "/api/v1/freshfood/schedule",
        headers={"X-Scoped-Token": "tok_freshfood_bdg_v1"},
        json={"company_id": "freshfood_sby", "include_overtime": False},
    )
    assert r_cross.status_code == 403

    r_data_cross = client.get(
        "/api/v1/data-explorer/freshfood/qc_docs?company_id=freshfood_sby",
        headers={"X-Scoped-Token": "tok_freshfood_bdg_v1"},
    )
    assert r_data_cross.status_code == 403


def test_agrofarm_coldchain_koperasi_supermart_multi_company_isolation():
    # 1. AgroFarm: Lembang (BLK-*) vs Garut (GRT-*)
    c_af = TestClient(agrofarm_app)
    r_lem = c_af.get("/api/v1/agrofarm/monitoring", headers={"X-Scoped-Token": "tok_agrofarm_lembang_v1"})
    r_grt = c_af.get("/api/v1/agrofarm/monitoring", headers={"X-Scoped-Token": "tok_agrofarm_garut_v1"})
    assert r_lem.status_code == 200 and r_lem.json()["company_id"] == "agrofarm_lembang"
    assert r_grt.status_code == 200 and r_grt.json()["company_id"] == "agrofarm_garut"
    assert any(b["block_id"].startswith("BLK") for b in r_lem.json()["blocks"])
    assert all(b["block_id"].startswith("GRT") for b in r_grt.json()["blocks"])
    assert c_af.get(
        "/api/v1/agrofarm/monitoring?company_id=agrofarm_garut",
        headers={"X-Scoped-Token": "tok_agrofarm_lembang_v1"},
    ).status_code == 403

    # 2. Koperasi: distinct private floor prices + cross-company block
    c_kp = TestClient(koperasi_app)
    r_barat = c_kp.post("/api/v1/koperasi/price-forecast", headers={"X-Scoped-Token": "tok_koperasi_tani_barat_v1"}, json={"grade": "A"})
    r_timur = c_kp.post("/api/v1/koperasi/price-forecast", headers={"X-Scoped-Token": "tok_koperasi_tani_timur_v1"}, json={"grade": "A"})
    assert r_barat.status_code == 200 and r_barat.json()["floor_price_rp"] == 9000.0
    assert r_timur.status_code == 200 and r_timur.json()["floor_price_rp"] == 8800.0
    assert c_kp.post(
        "/api/v1/koperasi/price-forecast",
        headers={"X-Scoped-Token": "tok_koperasi_tani_barat_v1"},
        json={"company_id": "koperasi_tani_timur", "grade": "A"},
    ).status_code == 403

    # 3. ColdChain: separate fleets (V001.. vs N001..) + cross-company block
    c_cc = TestClient(coldchain_app)
    r_prima = c_cc.get("/api/v1/coldchain/fleet", headers={"X-Scoped-Token": "tok_coldchain_prima_v1"})
    r_segar = c_cc.get("/api/v1/coldchain/fleet", headers={"X-Scoped-Token": "tok_coldchain_segar_v1"})
    assert r_prima.status_code == 200 and any(v["vehicle_id"] == "V001" for v in r_prima.json()["vehicles"])
    assert r_segar.status_code == 200 and any(v["vehicle_id"] == "N001" for v in r_segar.json()["vehicles"])
    assert all(v["company_id"] == "coldchain_segar" for v in r_segar.json()["vehicles"])
    assert c_cc.get("/api/v1/coldchain/fleet?company_id=coldchain_segar", headers={"X-Scoped-Token": "tok_coldchain_prima_v1"}).status_code == 403

    # 4. SuperMart: separate ceilings & PO stores + cross-company block
    c_sm = TestClient(supermart_app)
    r_jkt = c_sm.get("/api/v1/supermart/forecast-7d", headers={"X-Scoped-Token": "tok_supermart_jkt_v1"})
    r_bdg = c_sm.get("/api/v1/supermart/forecast-7d", headers={"X-Scoped-Token": "tok_supermart_bdg_v1"})
    assert r_jkt.status_code == 200 and r_jkt.json()["ceiling_price_grade_a_rp"] == 10500.0
    assert r_bdg.status_code == 200 and r_bdg.json()["ceiling_price_grade_a_rp"] == 10200.0
    assert c_sm.get("/api/v1/supermart/po?company_id=supermart_bdg", headers={"X-Scoped-Token": "tok_supermart_jkt_v1"}).status_code == 403


def test_multi_supplier_split_order_milp_and_per_company_hitl():
    batches = [
        HarvestBatch(lot_id="H001", company_id="agrofarm_lembang", qty_kg=2000, grade="A", shelf_life_days=5, ask_price_rp=10000),
        HarvestBatch(lot_id="H002", company_id="agrofarm_lembang", qty_kg=1500, grade="B", shelf_life_days=3, ask_price_rp=7000),
        HarvestBatch(lot_id="H003", company_id="agrofarm_lembang", qty_kg=1000, grade="C", shelf_life_days=2, ask_price_rp=4000),
        HarvestBatch(lot_id="G001", company_id="agrofarm_garut", qty_kg=1400, grade="A", shelf_life_days=5, ask_price_rp=9800),
        HarvestBatch(lot_id="G002", company_id="agrofarm_garut", qty_kg=1200, grade="B", shelf_life_days=3, ask_price_rp=6800),
    ]
    res = solve_multi_company_milp_fefo(
        batches=batches,
        supermart_demands={"supermart_jkt": 2400.0, "supermart_bdg": 1000.0},
        freshfood_reg_caps={"freshfood_bdg": 2000.0, "freshfood_sby": 1500.0},
        freshfood_ot_caps={"freshfood_bdg": 500.0, "freshfood_sby": 400.0},
        cold_storage_caps={"coldchain_prima": 1000.0, "coldchain_segar": 2200.0},
    )
    assert res["solver_status"] == "Optimal"
    assert res["food_loss_rate_pct"] == 0.0
    # supermart_jkt needs 2400 kg Grade A > H001 (2000 kg), so it MUST be supplied by both Lembang and Garut!
    jkt_sources = {a["source_company_id"] for a in res["allocations"] if a["target_company_id"] == "supermart_jkt"}
    assert jkt_sources == {"agrofarm_lembang", "agrofarm_garut"}
    assert "supermart_jkt" in res["split_orders"]["targets_supplied_by_multiple_farms"]

    # End-to-end Orchestrator cycle with multi_company_plan & per-company HITL approval
    c_orc = TestClient(orchestrator_app)
    r_cyc = c_orc.post(
        "/api/v1/orchestrator/run-cycle",
        json={"trigger_mode": "COLD_STORAGE_FAILURE", "adaptive_replanning": True, "auto_approve_hitl": False},
    )
    assert r_cyc.status_code == 200
    body = r_cyc.json()
    assert body["multi_company_plan"]["total_companies"] == len(list_companies())
    assert "coldchain_prima" in body["company_hitl_approvals"]

    # Another company cannot approve coldchain_prima's HITL item
    r_forbid = c_orc.post(
        f"/api/v1/orchestrator/hitl/{body['cycle_id']}/approve?company_id=coldchain_prima",
        headers={"X-Scoped-Token": "tok_coldchain_segar_v1"},
    )
    assert r_forbid.status_code == 403

    # coldchain_prima CAN approve its own HITL item
    r_ok = c_orc.post(
        f"/api/v1/orchestrator/hitl/{body['cycle_id']}/approve?company_id=coldchain_prima",
        headers={"X-Scoped-Token": "tok_coldchain_prima_v1"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["company_hitl_approvals"]["coldchain_prima"]["status"] == "HUMAN_APPROVED"
