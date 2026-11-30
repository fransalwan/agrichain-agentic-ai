"""AgroFarm Enterprise Service (Port 8001) — Multi-Company Farm Monitoring & Yield Prediction."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header

from src.api.common import (
    AgroFarmPredictRequest,
    create_service_app,
    get_orchestrator,
    query_data_explorer_for_enterprise,
    require_company_access,
)
from src.protocols.company_registry import list_companies
from src.protocols.fipa_epcis import now_wib_iso

router = APIRouter(tags=["AgroFarm Enterprise Service (Port 8001)"])


def _company_blocks(blocks: List[Dict[str, Any]], company_id: str) -> List[Dict[str, Any]]:
    """Return tenant-specific farm blocks (primary uses BLK-*, secondary Garut uses GRT-*)."""
    if company_id == "agrofarm_lembang":
        return [{**b, "company_id": company_id} for b in blocks]
    # Secondary farm (agrofarm_garut): 2 highland organic blocks with distinct metrics
    garut_blocks: List[Dict[str, Any]] = []
    specs = [
        ("GRT-01", "G001", "Tymoti Organik", 0.95, 0.03, -1.2),
        ("GRT-02", "G002", "Servo Cikajang", 0.80, -0.02, -0.8),
    ]
    for base, (bid, lid, variety, area, ndvi_d, temp_d) in zip(blocks[:2], specs):
        item = dict(base)
        item["company_id"] = company_id
        item["block_id"] = bid
        item["lot_id"] = lid
        item["variety"] = variety
        item["area_ha"] = area
        item["ndvi_today"] = round(max(0.35, min(0.92, float(base["ndvi_today"]) + ndvi_d)), 2)
        if "avg_temp_c" in item:
            item["avg_temp_c"] = round(float(item["avg_temp_c"]) + temp_d, 1)
        garut_blocks.append(item)
    return garut_blocks


@router.get("/api/v1/agrofarm/companies")
def list_agrofarm_companies(
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "agrofarm")
    if ctx.enterprise_type == "agrofarm":
        comps = [company.public_dict()]
    else:
        comps = [c.public_dict() for c in list_companies("agrofarm")]
    return {"enterprise": "agrofarm", "service_port": 8001, "count": len(comps), "companies": comps, "timestamp": now_wib_iso()}


@router.get("/api/v1/agrofarm/monitoring")
def agrofarm_monitoring(
    extreme_rain: bool = False,
    sensor_outage: bool = False,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_agrofarm_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "agrofarm", requested_company_id=company_id)
    orch = get_orchestrator()
    raw_blocks = orch.agrofarm.model.evaluate_block_monitoring(extreme_rain=extreme_rain, sensor_outage=sensor_outage)
    blocks = _company_blocks(raw_blocks, company.company_id)
    return {
        "enterprise": "AgroFarm",
        "company_id": company.company_id,
        "company_name": company.display_name,
        "location": company.location,
        "service_port": 8001,
        "model_version": orch.agrofarm.model.MODEL_VERSION,
        "blocks": blocks,
        "stale_alert": any(b["stale_data"] for b in blocks),
        "timestamp": now_wib_iso(),
    }


@router.post("/api/v1/agrofarm/predict")
def agrofarm_predict_block(
    req: AgroFarmPredictRequest,
    x_scoped_token: str = Header(default="tok_agrofarm_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "agrofarm", requested_company_id=req.company_id)
    orch = get_orchestrator()
    rec = req.model_dump(exclude={"company_id"})
    if rec["ndvi"] is None:
        rec.pop("ndvi")
    pred = orch.agrofarm.model.predict_batch([rec])[0]
    scale = float(company.metadata.get("yield_scale", 1.0))
    if scale != 1.0:
        pred["predicted_kg"] = round(float(pred["predicted_kg"]) * scale, 1)
        if "pi80_interval_kg" in pred:
            pred["pi80_interval_kg"] = [round(v * scale, 1) for v in pred["pi80_interval_kg"]]
    pred["company_id"] = company.company_id
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8001,
        "prediction": pred,
        "feature_importance": orch.agrofarm.model.feature_importance,
        "model_metrics": orch.agrofarm.model.metrics,
        "timestamp": now_wib_iso(),
    }


app = create_service_app(
    service_key="agrofarm",
    title="AgriChain AgroFarm Enterprise Service (:8001)",
    description="Multi-company farm monitoring & Random Forest yield prediction service.",
)
app.include_router(router)


@app.get("/api/v1/data-explorer/agrofarm/{table_name}", tags=["AgroFarm Data Explorer"])
def agrofarm_data_explorer(
    table_name: str,
    search: str = "",
    limit: int = 50,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_agrofarm_local_v1"),
) -> Dict[str, Any]:
    return query_data_explorer_for_enterprise("agrofarm", table_name, search, limit, x_scoped_token, company_id=company_id)


@app.get("/.well-known/agent.json", tags=["A2A Discovery"])
def agrofarm_agent_card() -> Dict[str, Any]:
    orch = get_orchestrator()
    card = orch.agrofarm.card().model_dump()
    card["service_port"] = 8001
    card["companies_served"] = [c.company_id for c in list_companies("agrofarm")]
    return {"protocol_version": "A2A-EPCIS-2.0", "service": "agrofarm", "agent": card}
