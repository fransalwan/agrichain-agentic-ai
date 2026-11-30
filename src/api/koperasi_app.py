"""Koperasi Enterprise Service (Port 8002) — Multi-Company Aggregation & Contract Net Pricing."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Header

from src.api.common import (
    KoperasiPriceRequest,
    create_service_app,
    get_orchestrator,
    query_data_explorer_for_enterprise,
    require_company_access,
)
from src.protocols.company_registry import list_companies
from src.protocols.fipa_epcis import now_wib_iso

router = APIRouter(tags=["Koperasi Enterprise Service (Port 8002)"])


@router.get("/api/v1/koperasi/companies")
def list_koperasi_companies(
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "koperasi")
    if ctx.enterprise_type == "koperasi":
        comps = [company.public_dict()]
    else:
        comps = [c.public_dict() for c in list_companies("koperasi")]
    return {"enterprise": "koperasi", "service_port": 8002, "count": len(comps), "companies": comps, "timestamp": now_wib_iso()}


@router.post("/api/v1/koperasi/price-forecast")
def koperasi_price_forecast(
    req: KoperasiPriceRequest,
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "koperasi", requested_company_id=req.company_id)
    orch = get_orchestrator()
    raw_pred_rp = orch.koperasi.model.predict_price(
        grade=req.grade,
        season=req.season,
        month=req.month,
        regional_supply_ton=req.regional_supply_ton,
        qty_kg=req.qty_kg,
        shelf_life_days=req.shelf_life_days,
    )
    factor = float(company.metadata.get("price_factor", 1.0))
    pred_rp = round(raw_pred_rp * factor, 0)
    floor_priv = company.floor_prices_rp.get(
        req.grade, orch.koperasi._private_floor_prices.get(req.grade, 3400.0)
    )
    can_see_private = ctx.enterprise_type == "koperasi" and ctx.company_id == company.company_id
    return {
        "enterprise": "Koperasi Tani",
        "company_id": company.company_id,
        "company_name": company.display_name,
        "location": company.location,
        "service_port": 8002,
        "grade": req.grade,
        "predicted_market_price_rp": pred_rp,
        "floor_price_rp": floor_priv if can_see_private else "🔒 REDACTED (Server-Side Firewall)",
        "caller_scope": ctx.enterprise_type,
        "caller_company_id": ctx.company_id,
        "timestamp": now_wib_iso(),
    }


@router.get("/api/v1/koperasi/quotes")
def koperasi_active_quotes(
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_koperasi_local_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "koperasi", requested_company_id=company_id)
    orch = get_orchestrator()
    factor = float(company.metadata.get("price_factor", 1.0))
    quotes = []
    for grade, qty, sl in (("A", 2000.0, 5), ("B", 1500.0, 3), ("C", 1000.0, 2)):
        mkt = round(orch.koperasi.model.predict_price(grade=grade, qty_kg=qty, shelf_life_days=sl) * factor, 0)
        quotes.append({
            "company_id": company.company_id,
            "grade": grade,
            "indicative_ask_rp": mkt,
            "available_capacity_kg": company.capacity_kg,
            "region": company.metadata.get("region", company.location),
        })
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8002,
        "caller_scope": ctx.enterprise_type,
        "quotes": quotes,
        "timestamp": now_wib_iso(),
    }


app = create_service_app(
    service_key="koperasi",
    title="AgriChain Koperasi Enterprise Service (:8002)",
    description="Multi-company cooperative pricing & Contract Net negotiation service.",
)
app.include_router(router)


@app.get("/api/v1/data-explorer/koperasi/{table_name}", tags=["Koperasi Data Explorer"])
def koperasi_data_explorer(
    table_name: str,
    search: str = "",
    limit: int = 50,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_koperasi_local_v1"),
) -> Dict[str, Any]:
    return query_data_explorer_for_enterprise("koperasi", table_name, search, limit, x_scoped_token, company_id=company_id)


@app.get("/.well-known/agent.json", tags=["A2A Discovery"])
def koperasi_agent_card() -> Dict[str, Any]:
    orch = get_orchestrator()
    card = orch.koperasi.card().model_dump()
    card["service_port"] = 8002
    card["companies_served"] = [c.company_id for c in list_companies("koperasi")]
    return {"protocol_version": "A2A-EPCIS-2.0", "service": "koperasi", "agent": card}
