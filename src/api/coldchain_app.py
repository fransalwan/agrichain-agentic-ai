"""ColdChain Enterprise Service (Port 8004) — Multi-Company Fleet CRUD, Shipments, VRPTW & ETA."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException

from src.api.common import (
    ETARequest,
    ShipmentCreateRequest,
    VRPTWRequest,
    VehicleCreateRequest,
    _fleet_store_by_company,
    _shipment_store_by_company,
    create_service_app,
    get_orchestrator,
    query_data_explorer_for_enterprise,
    require_company_access,
)
from src.protocols.company_registry import list_companies
from src.protocols.fipa_epcis import now_wib_iso

router = APIRouter(tags=["ColdChain Enterprise Service (Port 8004)"])


@router.get("/api/v1/coldchain/companies")
def list_coldchain_companies(
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "coldchain")
    if ctx.enterprise_type == "coldchain":
        comps = [company.public_dict()]
    else:
        comps = [c.public_dict() for c in list_companies("coldchain")]
    return {"enterprise": "coldchain", "service_port": 8004, "count": len(comps), "companies": comps, "timestamp": now_wib_iso()}


@router.get("/api/v1/coldchain/fleet")
def list_fleet(
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "coldchain", requested_company_id=company_id)
    vehicles = _fleet_store_by_company.setdefault(company.company_id, [])
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8004,
        "count": len(vehicles),
        "vehicles": vehicles,
        "timestamp": now_wib_iso(),
    }


@router.post("/api/v1/coldchain/fleet")
def upsert_vehicle(
    req: VehicleCreateRequest,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(
        x_scoped_token,
        "coldchain",
        requested_company_id=req.company_id,
        allowed_write_enterprises=("coldchain", "global"),
    )
    store = _fleet_store_by_company.setdefault(company.company_id, [])
    item = {**req.model_dump(exclude={"company_id"}), "company_id": company.company_id}
    existing_idx = next((i for i, v in enumerate(store) if v["vehicle_id"] == item["vehicle_id"]), None)
    action = "UPDATE_VEHICLE" if existing_idx is not None else "CREATE_VEHICLE"
    if existing_idx is not None:
        store[existing_idx] = item
    else:
        store.append(item)
    entry = get_orchestrator().audit.record(action, f"FleetManager({company.company_id})", item, model_version="fleet-master-v2.3")
    return {"action": action, "company_id": company.company_id, "vehicle": item, "audit_hash": entry["hash"]}


@router.get("/api/v1/coldchain/shipments")
def list_shipments(
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "coldchain", requested_company_id=company_id)
    shipments = _shipment_store_by_company.setdefault(company.company_id, [])
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8004,
        "count": len(shipments),
        "shipments": shipments,
        "timestamp": now_wib_iso(),
    }


@router.post("/api/v1/coldchain/shipments")
def create_shipment(
    req: ShipmentCreateRequest,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(
        x_scoped_token,
        "coldchain",
        requested_company_id=req.company_id,
        allowed_write_enterprises=("coldchain", "koperasi", "global"),
    )
    store = _shipment_store_by_company.setdefault(company.company_id, [])
    item = {**req.model_dump(exclude={"company_id"}), "company_id": company.company_id, "status": "Ready for Planning"}
    if any(s["shipment_id"] == item["shipment_id"] for s in store):
        raise HTTPException(status_code=409, detail=f"Shipment ID {item['shipment_id']} sudah terdaftar")
    store.append(item)
    entry = get_orchestrator().audit.record("CREATE_SHIPMENT", f"Scope({company.company_id})", item, model_version="shipment-inbox-v2.3")
    return {"status": "CREATED", "company_id": company.company_id, "shipment": item, "audit_hash": entry["hash"]}


@router.post("/api/v1/coldchain/vrptw")
def run_coldchain_vrptw(
    req: VRPTWRequest,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "coldchain", requested_company_id=req.company_id)
    orch = get_orchestrator()
    plan = orch.coldchain.model.solve_vrptw(scenario=req.scenario, traffic_level=req.traffic_level)
    baseline = orch.coldchain.model.solve_vrptw(scenario="NORMAL", traffic_level=1)
    # Tag routes with tenant fleet prefix for secondary company clarity
    if company.company_id != "coldchain_prima":
        plan = dict(plan)
        plan["routes"] = [
            {**r, "truck": str(r.get("truck", "")).replace("V00", "N00"), "company_id": company.company_id}
            for r in plan.get("routes", [])
        ]
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8004,
        "active_plan": plan,
        "normal_baseline": baseline,
        "distance_delta_km": round(plan["optimized_distance_km"] - baseline["optimized_distance_km"], 1),
        "timestamp": now_wib_iso(),
    }


@router.post("/api/v1/coldchain/eta")
def predict_coldchain_eta(
    req: ETARequest,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "coldchain", requested_company_id=req.company_id)
    orch = get_orchestrator()
    pred = orch.coldchain.model.eta_model.predict_eta_minutes(
        distance_km=req.distance_km,
        traffic_level=req.traffic_level,
        num_stops=req.num_stops,
        weather_severity=req.weather_severity,
        departure_hour=req.departure_hour,
    )
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8004,
        "eta": pred,
        "eta_model_metrics": orch.coldchain.model.eta_model.metrics,
        "timestamp": now_wib_iso(),
    }


app = create_service_app(
    service_key="coldchain",
    title="AgriChain ColdChain Enterprise Service (:8004)",
    description="Multi-company fleet CRUD, shipment inbox, OR-Tools VRPTW & XGBoost ETA service.",
)
app.include_router(router)


@app.get("/api/v1/data-explorer/coldchain/{table_name}", tags=["ColdChain Data Explorer"])
def coldchain_data_explorer(
    table_name: str,
    search: str = "",
    limit: int = 50,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_coldchain_local_v1"),
) -> Dict[str, Any]:
    return query_data_explorer_for_enterprise("coldchain", table_name, search, limit, x_scoped_token, company_id=company_id)


@app.get("/.well-known/agent.json", tags=["A2A Discovery"])
def coldchain_agent_card() -> Dict[str, Any]:
    orch = get_orchestrator()
    card = orch.coldchain.card().model_dump()
    card["service_port"] = 8004
    card["companies_served"] = [c.company_id for c in list_companies("coldchain")]
    return {"protocol_version": "A2A-EPCIS-2.0", "service": "coldchain", "agent": card}
