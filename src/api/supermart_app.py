"""SuperMart Enterprise Service (Port 8005) — Multi-Company 7-Day Forecast, PO CRUD & Goods Receipt SLA."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException

from src.api.common import (
    GoodsReceiptSLARequest,
    SuperMartPOCreateRequest,
    _supermart_po_store_by_company,
    create_service_app,
    get_orchestrator,
    query_data_explorer_for_enterprise,
    require_company_access,
)
from src.protocols.company_registry import list_companies
from src.protocols.fipa_epcis import now_wib_iso

router = APIRouter(tags=["SuperMart Enterprise Service (Port 8005)"])


@router.get("/api/v1/supermart/companies")
def list_supermart_companies(
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "supermart")
    if ctx.enterprise_type == "supermart":
        comps = [company.public_dict()]
    else:
        comps = [c.public_dict() for c in list_companies("supermart")]
    return {"enterprise": "supermart", "service_port": 8005, "count": len(comps), "companies": comps, "timestamp": now_wib_iso()}


@router.get("/api/v1/supermart/forecast-7d")
def supermart_forecast_7d(
    demand_surge: bool = False,
    early_harvest_signal: bool = False,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "supermart", requested_company_id=company_id)
    orch = get_orchestrator()
    raw_horizon = orch.supermart.model.forecast_7day_horizon(
        start_day_of_week=5 if demand_surge else 2,
        demand_surge=demand_surge,
    )
    scale = float(company.metadata.get("demand_scale", 1.0))
    horizon = []
    for row in raw_horizon:
        r = dict(row)
        if scale != 1.0:
            r["forecast_demand_kg"] = round(float(r["forecast_demand_kg"]) * scale, 1)
            r["recommended_po_kg"] = round(float(r["recommended_po_kg"]) * scale, 1)
        horizon.append(r)

    branch = company.metadata.get("branch", "SuperMart_DC")
    open_min = (int(company.dock_open[:2]) - 8) * 60 + int(company.dock_open[3:5])
    close_min = (int(company.dock_close[:2]) - 8) * 60 + int(company.dock_close[3:5])
    receiving_windows = {
        branch: {"open_time": company.dock_open, "close_time": company.dock_close, "window_min_from_0800": [open_min, close_min]},
    }
    if company.company_id == "supermart_jkt":
        receiving_windows["SuperMart_DC"] = receiving_windows[branch]
        receiving_windows["SuperMart_B2"] = {"open_time": "08:40", "close_time": "13:20", "window_min_from_0800": [40, 320]}

    flash_promo = {
        "enabled": early_harvest_signal,
        "extra_absorption_cap_kg": round(300.0 * scale, 1) if early_harvest_signal else 0.0,
        "required_coop_discount_pct": 8.0 if early_harvest_signal else 0.0,
    }
    ceil_a = company.ceiling_prices_rp.get("A", orch.supermart._private_ceiling_price_grade_a)
    ceil_b = company.ceiling_prices_rp.get("B", orch.supermart._private_ceiling_price_grade_b_surge)
    can_see_private = ctx.enterprise_type == "supermart" and ctx.company_id == company.company_id
    return {
        "enterprise": "SuperMart",
        "company_id": company.company_id,
        "company_name": company.display_name,
        "location": company.location,
        "service_port": 8005,
        "caller_scope": ctx.enterprise_type,
        "caller_company_id": ctx.company_id,
        "horizon_7d": horizon,
        "receiving_windows": receiving_windows,
        "flash_promo_absorption": flash_promo,
        "ceiling_price_grade_a_rp": ceil_a if can_see_private else "🔒 REDACTED (Server-Side Firewall)",
        "ceiling_price_grade_b_surge_rp": ceil_b if can_see_private else "🔒 REDACTED (Server-Side Firewall)",
        "timestamp": now_wib_iso(),
    }


@router.get("/api/v1/supermart/po")
def list_supermart_pos(
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_supermart_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "supermart", requested_company_id=company_id)
    pos = _supermart_po_store_by_company.setdefault(company.company_id, [])
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8005,
        "count": len(pos),
        "purchase_orders": pos,
        "timestamp": now_wib_iso(),
    }


@router.post("/api/v1/supermart/po")
def create_supermart_po(
    req: SuperMartPOCreateRequest,
    x_scoped_token: str = Header(default="tok_supermart_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(
        x_scoped_token,
        "supermart",
        requested_company_id=req.company_id,
        allowed_write_enterprises=("supermart", "global"),
    )
    orch = get_orchestrator()
    ceil_a = company.ceiling_prices_rp.get("A", orch.supermart._private_ceiling_price_grade_a)
    ceil_b = company.ceiling_prices_rp.get("B", orch.supermart._private_ceiling_price_grade_b_surge)
    ceil = ceil_a if req.grade == "A" else ceil_b
    if req.agreed_price_rp > ceil:
        raise HTTPException(
            status_code=422,
            detail=f"Harga PO melebihi kebijakan harga beli maksimum privat {company.display_name} (CEILING_PRICE_EXCEEDED)",
        )
    store = _supermart_po_store_by_company.setdefault(company.company_id, [])
    item = {
        **req.model_dump(exclude={"company_id"}),
        "company_id": company.company_id,
        "status": "PENDING_HITL" if req.grade_b_sub_pct > 0 else "CONFIRMED",
    }
    if req.branch == "SuperMart_DC" and company.company_id != "supermart_jkt":
        item["branch"] = company.metadata.get("branch", req.branch)
    existing_idx = next((i for i, p in enumerate(store) if p["po_id"] == item["po_id"]), None)
    action = "UPDATE_PO" if existing_idx is not None else "CREATE_PO"
    if existing_idx is not None:
        store[existing_idx] = item
    else:
        store.append(item)
    entry = orch.audit.record(
        action,
        f"PurchasingManager({company.company_id})",
        item,
        model_version="supermart-po-v2.3",
        input_reference=req.po_id,
    )
    return {"action": action, "company_id": company.company_id, "purchase_order": item, "audit_hash": entry["hash"]}


@router.post("/api/v1/supermart/goods-receipt-sla")
def supermart_goods_receipt_sla(
    req: GoodsReceiptSLARequest,
    x_scoped_token: str = Header(default="tok_supermart_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "supermart", requested_company_id=req.company_id)
    orch = get_orchestrator()
    verdict = orch.supermart.verify_incoming_delivery_sla(
        delivered_temp_c=req.delivered_temp_c,
        arrival_min=req.arrival_min,
        deadline_min=req.deadline_min,
        lot_id=req.lot_id,
    )
    verdict["company_id"] = company.company_id
    entry = orch.audit.record(
        "GOODS_RECEIPT_SLA_CHECK",
        f"PurchasingManager({company.company_id})",
        verdict,
        model_version="supermart-sla-v2.3",
        input_reference=req.lot_id,
    )
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8005,
        "sla_verdict": verdict,
        "audit_hash": entry["hash"],
        "timestamp": now_wib_iso(),
    }


app = create_service_app(
    service_key="supermart",
    title="AgriChain SuperMart Enterprise Service (:8005)",
    description="Multi-company retail 7-day demand forecast, PO CRUD & Goods Receipt SLA service.",
)
app.include_router(router)


@app.get("/api/v1/data-explorer/supermart/{table_name}", tags=["SuperMart Data Explorer"])
def supermart_data_explorer(
    table_name: str,
    search: str = "",
    limit: int = 50,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_supermart_local_v1"),
) -> Dict[str, Any]:
    return query_data_explorer_for_enterprise("supermart", table_name, search, limit, x_scoped_token, company_id=company_id)


@app.get("/.well-known/agent.json", tags=["A2A Discovery"])
def supermart_agent_card() -> Dict[str, Any]:
    orch = get_orchestrator()
    card = orch.supermart.card().model_dump()
    card["service_port"] = 8005
    card["companies_served"] = [c.company_id for c in list_companies("supermart")]
    return {"protocol_version": "A2A-EPCIS-2.0", "service": "supermart", "agent": card}
