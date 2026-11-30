"""Global Orchestrator & Company Registry Service (Port 8000)."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Header, HTTPException

from config.settings import RESULTS_DIR
from src.api.common import (
    CycleRequest,
    _cycle_store,
    create_service_app,
    get_orchestrator,
    query_data_explorer_for_enterprise,
)
from src.protocols.company_registry import (
    ENTERPRISE_PORTS,
    ENTERPRISE_TYPES,
    all_service_urls,
    get_company,
    list_companies,
)
from src.protocols.fipa_epcis import now_wib_iso
from src.protocols.security import resolve_token_context, verify_scoped_token

router = APIRouter(tags=["Global Control Center (Port 8000)"])


@router.get("/.well-known/agent.json", tags=["A2A Discovery"])
def a2a_agent_cards() -> Dict[str, Any]:
    orch = get_orchestrator()
    cards = [
        {**orch.agrofarm.card().model_dump(), "service_port": 8001, "companies": [c.company_id for c in list_companies("agrofarm")]},
        {**orch.koperasi.card().model_dump(), "service_port": 8002, "companies": [c.company_id for c in list_companies("koperasi")]},
        {**orch.freshfood.card().model_dump(), "service_port": 8003, "companies": [c.company_id for c in list_companies("freshfood")]},
        {**orch.coldchain.card().model_dump(), "service_port": 8004, "companies": [c.company_id for c in list_companies("coldchain")]},
        {**orch.supermart.card().model_dump(), "service_port": 8005, "companies": [c.company_id for c in list_companies("supermart")]},
        {
            "agent_id": "AGT-06",
            "name": "Global Orchestrator & Replanning Agent",
            "enterprise": "Global Control Center",
            "domain_model": "Multi-Company MILP Solver (PuLP/CBC) + FEFO",
            "llm_model": "GPT-4o",
            "endpoint": "/api/v1/orchestrator",
            "service_port": 8000,
            "protocols": ["A2A-EPCIS-2.0", "FIPA-CONTRACT-NET", "NIST-AI-RMF-HITL"],
        },
    ]
    return {
        "protocol_version": "A2A-EPCIS-2.0",
        "architecture": "Option-2 Per-Enterprise Ports (8000-8005) + Multi-Company Tenants",
        "agent_count": len(cards),
        "company_count": len(list_companies()),
        "service_ports": ENTERPRISE_PORTS,
        "agents": cards,
    }


@router.get("/api/v1/companies", tags=["Company Registry"])
def list_registered_companies(
    enterprise_type: Optional[str] = None,
    include_global: bool = False,
) -> Dict[str, Any]:
    """Return registered partner companies (optionally filtered by enterprise_type)."""
    comps = list_companies(enterprise_type=enterprise_type, include_global=include_global)
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for c in comps:
        grouped.setdefault(c.enterprise_type, []).append(c.public_dict())
    return {
        "total_companies": len(comps),
        "enterprise_types": ENTERPRISE_TYPES,
        "service_ports": ENTERPRISE_PORTS,
        "companies": [c.public_dict() for c in comps],
        "by_enterprise": grouped,
        "timestamp": now_wib_iso(),
    }


@router.get("/api/v1/services/health", tags=["Service Topology"])
def probe_all_enterprise_services() -> Dict[str, Any]:
    """Probe health of all 6 Option-2 enterprise service ports (8000-8005)."""
    urls = all_service_urls()
    results: Dict[str, Dict[str, Any]] = {}
    for svc, base_url in urls.items():
        port = ENTERPRISE_PORTS[svc]
        if svc == "global":
            results[svc] = {
                "service": svc,
                "port": port,
                "url": base_url,
                "online": True,
                "companies": ["agrichain_global"],
            }
            continue
        online = False
        companies = [c.company_id for c in list_companies(svc)]
        try:
            r = httpx.get(f"{base_url}/api/v1/health", timeout=1.0)
            online = r.status_code == 200
        except Exception:
            online = False
        results[svc] = {
            "service": svc,
            "port": port,
            "url": base_url,
            "online": online,
            "companies": companies,
        }
    return {
        "architecture": "Option 2 (Per-Enterprise Port Separation 8000-8005)",
        "online_services": sum(1 for v in results.values() if v["online"]),
        "total_services": len(results),
        "services": results,
        "timestamp": now_wib_iso(),
    }


@router.get("/api/v1/enterprises/{enterprise_id}/status", tags=["Local Enterprise Services"])
def enterprise_local_status(enterprise_id: str) -> Dict[str, Any]:
    orch = get_orchestrator()
    key = enterprise_id.lower().strip()
    agent_map = {
        "agrofarm": (orch.agrofarm, "PostgreSQL (local_dbs/agrofarm_pg.sqlite)", "AGT-01_AgroFarm"),
        "koperasi": (orch.koperasi, "MySQL (local_dbs/koperasi_mysql.sqlite)", "AGT-02_Koperasi"),
        "freshfood": (orch.freshfood, "MongoDB JSON (freshfood_tomato_qc.json + RGB NPZ)", "AGT-03_FreshFood"),
        "coldchain": (orch.coldchain, "TimescaleDB (local_dbs/coldchain_timescaledb.sqlite)", "AGT-04_ColdChain"),
        "supermart": (orch.supermart, "MySQL (local_dbs/supermart_mysql.sqlite)", "AGT-05_SuperMart"),
    }
    if key not in agent_map:
        raise HTTPException(status_code=404, detail=f"Unknown enterprise_id '{enterprise_id}'. Valid: {list(agent_map.keys())}")

    agent_obj, db_desc, metric_key = agent_map[key]
    card = agent_obj.card().model_dump()
    ml_metrics: Dict[str, Any] = {}
    metrics_path = RESULTS_DIR / "ml_metrics.json"
    if metrics_path.exists():
        raw_m = json.loads(metrics_path.read_text(encoding="utf-8"))
        ml_metrics = raw_m.get("enterprise_models", raw_m).get(metric_key, {})

    return {
        "enterprise_id": key,
        "service_port": ENTERPRISE_PORTS[key],
        "companies": [c.public_dict() for c in list_companies(key)],
        "agent_card": card,
        "local_database": db_desc,
        "data_sovereignty_policy": "STRICT_ZERO_DIRECT_DB_ACCESS",
        "private_fields_masked": card["private_data_protected"],
        "local_model_metrics": ml_metrics,
        "status": "ONLINE",
        "timestamp": now_wib_iso(),
    }


@router.get("/api/v1/data-explorer/{enterprise_id}/{table_name}", tags=["Server-Side Privacy Data Explorer"])
def query_enterprise_data(
    enterprise_id: str,
    table_name: str,
    search: str = "",
    limit: int = 50,
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    """Query isolated enterprise DB with server-side enterprise & company-level Data Sovereignty redaction."""
    return query_data_explorer_for_enterprise(
        enterprise_id, table_name, search, limit, x_scoped_token, company_id=company_id
    )


@router.post("/api/v1/orchestrator/run-cycle")
def run_orchestrator_cycle(
    req: CycleRequest,
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    if not verify_scoped_token("AGT-06", x_scoped_token):
        raise HTTPException(status_code=403, detail="Invalid scoped enterprise API token")
    orch = get_orchestrator(homogeneous_frontier=req.homogeneous_frontier)
    result = orch.run_cycle(
        trigger_mode=req.trigger_mode,
        adaptive_replanning=req.adaptive_replanning,
        use_milp=req.use_milp,
        auto_approve_hitl=req.auto_approve_hitl,
        demand_override_kg=req.demand_override_kg,
        cold_storage_cap_override_kg=req.cold_storage_cap_override_kg,
    )
    _cycle_store[result["cycle_id"]] = result
    return {
        "cycle_id": result["cycle_id"],
        "trigger_mode": result["trigger_mode"],
        "global_kpis": result["global_kpis"],
        "allocations": result["milp_result"]["allocations"],
        "unallocated_kg": result["milp_result"]["unallocated_kg"],
        "milp_result": result["milp_result"],
        "multi_company_plan": result.get("multi_company_plan", {}),
        "company_hitl_approvals": result.get("company_hitl_approvals", {}),
        "enterprise_profits_rp": result["enterprise_profits_rp"],
        "cold_storage_cap_kg": result["cold_storage_cap_kg"],
        "capacity_drop_pct": result["capacity_drop_pct"],
        "allow_grade_b_to_supermart": result["allow_grade_b_to_supermart"],
        "hitl_required": result["hitl_required"],
        "hitl_reasons": result["hitl_reasons"],
        "hitl_status": result["hitl_status"],
        "messages": result["messages"],
        "decision_trace": result["decision_trace"],
        "agent_statuses": result["agent_statuses"],
        "agrofarm_monitoring": result.get("agrofarm_monitoring", []),
        "vrptw_plan": result.get("vrptw_plan", {}),
        "freshfood_qc_feedback": result.get("freshfood_qc_feedback", {}),
        "supermart_horizon_7d": result.get("supermart_horizon_7d", {}),
        "goods_receipt_sla": result.get("goods_receipt_sla", []),
        "lineage": result.get("lineage", []),
        "executive_briefing": result.get("executive_briefing", ""),
        "data_freshness_warning": result.get("data_freshness_warning"),
        "message_count": len(result["messages"]),
    }


@router.post("/api/v1/orchestrator/hitl/{cycle_id}/approve", tags=["HITL Governance & Audit"])
def approve_hitl(
    cycle_id: str,
    operator_name: str = "ControlCenterOperator",
    note: str = "Approved after verifying Impact Preview & MILP-FEFO replanning",
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    if cycle_id not in _cycle_store:
        raise HTTPException(status_code=404, detail="Cycle ID not found")
    ctx = resolve_token_context(x_scoped_token)
    if not ctx.is_authorized:
        raise HTTPException(status_code=403, detail="Invalid X-Scoped-Token")

    st = _cycle_store[cycle_id]
    company_approvals = st.setdefault("company_hitl_approvals", {})

    if company_id:
        if not ctx.is_global and ctx.company_id != company_id:
            raise HTTPException(status_code=403, detail=f"Cannot approve HITL for another company '{company_id}'")
        if get_company(company_id) is None:
            raise HTTPException(status_code=404, detail=f"Unknown company_id '{company_id}'")
        item = company_approvals.setdefault(company_id, {"company_id": company_id, "status": "PENDING_APPROVAL"})
        item["status"] = "HUMAN_APPROVED"
        item["approved_by"] = operator_name
        item["note"] = note
        if company_approvals and all(v.get("status") == "HUMAN_APPROVED" for v in company_approvals.values()):
            st["hitl_status"] = "HUMAN_APPROVED"
            st["global_kpis"]["hitl_status"] = "HUMAN_APPROVED"
    else:
        st["hitl_status"] = "HUMAN_APPROVED"
        st["global_kpis"]["hitl_status"] = "HUMAN_APPROVED"
        for item in company_approvals.values():
            if item.get("status") == "PENDING_APPROVAL":
                item["status"] = "HUMAN_APPROVED"
                item["approved_by"] = operator_name

    entry = get_orchestrator().audit.record(
        "HITL_MANUAL_APPROVAL",
        operator_name,
        {"cycle_id": cycle_id, "company_id": company_id or "GLOBAL", "note": note},
        model_version="orchestrator-v2.3",
        input_reference=cycle_id,
        human_approval="APPROVED",
    )
    return {
        "cycle_id": cycle_id,
        "company_id": company_id or "GLOBAL",
        "hitl_status": st["hitl_status"],
        "company_hitl_approvals": company_approvals,
        "approved_by": operator_name,
        "audit_hash": entry["hash"],
    }


@router.post("/api/v1/orchestrator/hitl/{cycle_id}/reject", tags=["HITL Governance & Audit"])
def reject_hitl(
    cycle_id: str,
    operator_name: str = "ControlCenterOperator",
    note: str = "Rejected — requires revised commercial negotiation",
    company_id: Optional[str] = None,
    x_scoped_token: str = Header(default="tok_orchestrator_global_scope_v1"),
) -> Dict[str, Any]:
    if cycle_id not in _cycle_store:
        raise HTTPException(status_code=404, detail="Cycle ID not found")
    ctx = resolve_token_context(x_scoped_token)
    if not ctx.is_authorized:
        raise HTTPException(status_code=403, detail="Invalid X-Scoped-Token")

    st = _cycle_store[cycle_id]
    company_approvals = st.setdefault("company_hitl_approvals", {})

    if company_id:
        if not ctx.is_global and ctx.company_id != company_id:
            raise HTTPException(status_code=403, detail=f"Cannot reject HITL for another company '{company_id}'")
        item = company_approvals.setdefault(company_id, {"company_id": company_id, "status": "PENDING_APPROVAL"})
        item["status"] = "HUMAN_REJECTED"
        item["rejected_by"] = operator_name
        item["note"] = note

    st["hitl_status"] = "HUMAN_REJECTED"
    st["global_kpis"]["hitl_status"] = "HUMAN_REJECTED"
    entry = get_orchestrator().audit.record(
        "HITL_MANUAL_REJECTION",
        operator_name,
        {"cycle_id": cycle_id, "company_id": company_id or "GLOBAL", "note": note},
        model_version="orchestrator-v2.3",
        input_reference=cycle_id,
        human_approval="REJECTED",
    )
    return {
        "cycle_id": cycle_id,
        "company_id": company_id or "GLOBAL",
        "hitl_status": "HUMAN_REJECTED",
        "company_hitl_approvals": company_approvals,
        "rejected_by": operator_name,
        "audit_hash": entry["hash"],
    }


@router.get("/api/v1/audit/trail", tags=["HITL Governance & Audit"])
def get_audit_trail(limit: int = 25) -> Dict[str, Any]:
    orch = get_orchestrator()
    audit_path = RESULTS_DIR / "audit_trail.jsonl"
    entries: List[Dict[str, Any]] = []
    if audit_path.exists():
        lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
        for ln in lines[-max(1, min(limit, 200)) :]:
            entries.append(json.loads(ln))
    return {
        "chain_valid": orch.audit.verify_chain(),
        "returned_entries": len(entries),
        "entries": list(reversed(entries)),
        "timestamp": now_wib_iso(),
    }


app = create_service_app(
    service_key="global",
    title="AgriChain Global Orchestrator & Company Registry (:8000)",
    description="Global LangGraph + Multi-Company MILP-FEFO Orchestrator, Company Registry & HITL Governance.",
)
app.include_router(router)
