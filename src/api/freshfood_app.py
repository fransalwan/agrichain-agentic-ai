"""FreshFood Enterprise Service (Port 8003) — Multi-Company QC Inspection & FEFO Production Scheduling."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header

from src.api.common import (
    FreshFoodQCRequest,
    FreshFoodScheduleRequest,
    create_service_app,
    get_orchestrator,
    query_data_explorer_for_enterprise,
    require_company_access,
)
from src.protocols.company_registry import list_companies
from src.protocols.fipa_epcis import now_wib_iso

router = APIRouter(tags=["FreshFood Enterprise Service (Port 8003)"])


def _company_lots_for_schedule(company_id: str, failed: set[str]) -> List[Dict[str, Any]]:
    if company_id == "freshfood_sby":
        return [
            {"lot_id": "G001", "grade": "A", "qty_kg": 1400.0, "shelf_life_days": 5, "food_safety_approved": "G001" not in failed},
            {"lot_id": "G002", "grade": "B", "qty_kg": 1200.0, "shelf_life_days": 3, "food_safety_approved": "G002" not in failed},
            {"lot_id": "H003", "grade": "C", "qty_kg": 700.0, "shelf_life_days": 2, "food_safety_approved": "H003" not in failed},
        ]
    return [
        {"lot_id": "H001", "grade": "A", "qty_kg": 2000.0, "shelf_life_days": 5, "food_safety_approved": "H001" not in failed},
        {"lot_id": "H002", "grade": "B", "qty_kg": 1500.0, "shelf_life_days": 3, "food_safety_approved": "H002" not in failed},
        {"lot_id": "H003", "grade": "C", "qty_kg": 1000.0, "shelf_life_days": 2, "food_safety_approved": "H003" not in failed},
    ]


@router.get("/api/v1/freshfood/companies")
def list_freshfood_companies(
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "freshfood")
    if ctx.enterprise_type == "freshfood":
        comps = [company.public_dict()]
    else:
        comps = [c.public_dict() for c in list_companies("freshfood")]
    return {"enterprise": "freshfood", "service_port": 8003, "count": len(comps), "companies": comps, "timestamp": now_wib_iso()}


@router.post("/api/v1/freshfood/qc-inspect")
def freshfood_qc_inspect(
    req: FreshFoodQCRequest,
    x_scoped_token: str = Header(default="tok_freshfood_local_v1"),
) -> Dict[str, Any]:
    ctx, company = require_company_access(x_scoped_token, "freshfood", requested_company_id=req.company_id)
    orch = get_orchestrator()
    lab = {
        "ph_level": req.ph_level,
        "brix_pct": req.brix_pct,
        "pesticide_residue_ppm": req.pesticide_residue_ppm,
        "microbial_pass": req.microbial_pass,
    }
    safety = orch.freshfood.model.verify_food_safety_hard_block(lab, req.defect_ratio)
    feedback = None
    valorization = None
    if safety["hard_block_triggered"]:
        feedback = {
            "source_company_id": company.company_id,
            "target_enterprise": "AgroFarm (AGT-01)",
            "block_id": req.block_id,
            "lot_id": req.lot_id,
            "severity": "CRITICAL",
            "findings": safety["violation_reasons"],
            "recommendation": "Hentikan petik blok terkait, perpanjang masa henti pestisida (PHI) +5 hari, & sanitasi air irigasi.",
        }
        valorization = {
            "company_id": company.company_id,
            "lot_id": req.lot_id,
            "blocked_qty_kg": req.qty_kg,
            "disposal_channel": "COMPOST_BIOGAS_RECOVERY",
            "human_food_chain_entry": False,
            "est_recovery_value_rp": round(req.qty_kg * 450.0, 0),
        }
    elif req.defect_ratio >= 0.12:
        feedback = {
            "source_company_id": company.company_id,
            "target_enterprise": "AgroFarm (AGT-01)",
            "block_id": req.block_id,
            "lot_id": req.lot_id,
            "severity": "ADVISORY",
            "findings": [f"SURFACE_DEFECT_{int(req.defect_ratio*100)}PCT"],
            "recommendation": "Percepat petik sebelum over-ripe & perbaiki bantalan peti panen.",
        }
    entry = orch.audit.record(
        "FRESHFOOD_QC_INSPECTION",
        f"QCProdManager({company.company_id})",
        {
            "company_id": company.company_id,
            "lot_id": req.lot_id,
            "approved": safety["food_safety_approved"],
            "reasons": safety["violation_reasons"],
        },
        model_version="freshfood-cnn-v2.1",
        input_reference=req.lot_id,
    )
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "service_port": 8003,
        "lot_id": req.lot_id,
        "block_id": req.block_id,
        "safety_verdict": safety,
        "qc_feedback_to_agrofarm": feedback,
        "waste_valorization_plan": valorization,
        "audit_hash": entry["hash"],
        "timestamp": now_wib_iso(),
    }


@router.post("/api/v1/freshfood/schedule")
def freshfood_fefo_schedule(
    req: FreshFoodScheduleRequest,
    x_scoped_token: str = Header(default="tok_freshfood_local_v1"),
) -> Dict[str, Any]:
    _, company = require_company_access(x_scoped_token, "freshfood", requested_company_id=req.company_id)
    orch = get_orchestrator()
    failed = set(req.failed_lots)
    lots = _company_lots_for_schedule(company.company_id, failed)
    reg_cap = company.capacity_kg or orch.freshfood.regular_capacity_kg
    ot_cap = company.overtime_capacity_kg or orch.freshfood.overtime_capacity_kg
    sched = orch.freshfood.model.schedule_fefo(
        lots,
        regular_cap_kg=reg_cap,
        overtime_cap_kg=ot_cap,
        include_overtime=req.include_overtime,
    )
    close_t = company.dock_close_ot if req.include_overtime else company.dock_close
    open_min = (int(company.dock_open[:2]) - 8) * 60 + int(company.dock_open[3:5])
    close_min = (int(close_t[:2]) - 8) * 60 + int(close_t[3:5])
    slots_key = "unloading_slots_ot" if req.include_overtime else "unloading_slots"
    dock_window = {
        "company_id": company.company_id,
        "node": company.metadata.get("plant_node", "FreshFood_Plant"),
        "open_time": company.dock_open,
        "close_time": close_t,
        "window_min_from_0800": [open_min, close_min],
        "unloading_slots": int(company.metadata.get(slots_key, 3 if req.include_overtime else 2)),
    }
    return {
        "company_id": company.company_id,
        "company_name": company.display_name,
        "location": company.location,
        "service_port": 8003,
        "regular_capacity_kg": reg_cap,
        "overtime_capacity_kg": ot_cap,
        "fefo_schedule": sched,
        "receiving_dock_window": dock_window,
        "timestamp": now_wib_iso(),
    }


app = create_service_app(
    service_key="freshfood",
    title="AgriChain FreshFood Enterprise Service (:8003)",
    description="Multi-company food safety QC inspection & FEFO production scheduling service.",
)
app.include_router(router)


@app.get("/api/v1/data-explorer/freshfood/{table_name}", tags=["FreshFood Data Explorer"])
def freshfood_data_explorer(
    table_name: str,
    search: str = "",
    limit: int = 50,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_freshfood_local_v1"),
) -> Dict[str, Any]:
    return query_data_explorer_for_enterprise("freshfood", table_name, search, limit, x_scoped_token, company_id=company_id)


@app.get("/.well-known/agent.json", tags=["A2A Discovery"])
def freshfood_agent_card() -> Dict[str, Any]:
    orch = get_orchestrator()
    card = orch.freshfood.card().model_dump()
    card["service_port"] = 8003
    card["companies_served"] = [c.company_id for c in list_companies("freshfood")]
    return {"protocol_version": "A2A-EPCIS-2.0", "service": "freshfood", "agent": card}
