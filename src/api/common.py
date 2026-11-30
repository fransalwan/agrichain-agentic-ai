"""Shared state, schemas, RBAC helpers, and FastAPI factory for Option 2 per-enterprise services (8000-8005)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from config.settings import DATA_DIR, settings
from src.agents.orchestrator import AgriChainOrchestrator
from src.data.db_adapter import EnterpriseDatabaseAdapter
from src.protocols.company_registry import (
    COMPANIES,
    CompanyProfile,
    ENTERPRISE_PORTS,
    get_company,
    list_companies,
)
from src.protocols.fipa_epcis import now_wib_iso
from src.protocols.security import (
    TokenContext,
    redact_records_for_scope,
    resolve_effective_company_id,
    resolve_token_context,
)

# ---------------------------------------------------------------------------
# Lazy Singletons & Multi-Company Operational Stores
# ---------------------------------------------------------------------------
_orchestrators: Dict[bool, AgriChainOrchestrator] = {}
_cycle_store: Dict[str, Dict[str, Any]] = {}
_db_adapter = EnterpriseDatabaseAdapter(DATA_DIR)

# Per-company Fleet & Shipment stores for ColdChain (:8004)
_fleet_store_by_company: Dict[str, List[Dict[str, Any]]] = {
    "coldchain_prima": [
        {"company_id": "coldchain_prima", "vehicle_id": "V001", "reefer_type": "Chilled Reefer 6-Wheel", "capacity_kg": 3000, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "Available", "driver_ref": "D-001 (Budi S.)", "maintenance_due": "2026-12-15"},
        {"company_id": "coldchain_prima", "vehicle_id": "V002", "reefer_type": "Heavy Chilled Reefer", "capacity_kg": 5000, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "Available", "driver_ref": "D-002 (Agus W.)", "maintenance_due": "2026-12-22"},
        {"company_id": "coldchain_prima", "vehicle_id": "V003", "reefer_type": "Medium Reefer Box", "capacity_kg": 2000, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "Maintenance", "driver_ref": "D-003 (Hendra K.)", "maintenance_due": "2026-11-23"},
        {"company_id": "coldchain_prima", "vehicle_id": "V004", "reefer_type": "Chilled Reefer 6-Wheel", "capacity_kg": 4000, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "In Transit", "driver_ref": "D-004 (Slamet R.)", "maintenance_due": "2027-01-05"},
    ],
    "coldchain_segar": [
        {"company_id": "coldchain_segar", "vehicle_id": "N001", "reefer_type": "Express Reefer Van", "capacity_kg": 2500, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "Available", "driver_ref": "DN-01 (Dedi M.)", "maintenance_due": "2026-12-28"},
        {"company_id": "coldchain_segar", "vehicle_id": "N002", "reefer_type": "Intercity Chilled 6-Wheel", "capacity_kg": 4200, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "Available", "driver_ref": "DN-02 (Rizal F.)", "maintenance_due": "2027-01-12"},
        {"company_id": "coldchain_segar", "vehicle_id": "N003", "reefer_type": "Light Cold Box", "capacity_kg": 1800, "min_temp_c": 7.0, "max_temp_c": 12.0, "status": "In Transit", "driver_ref": "DN-03 (Taufik H.)", "maintenance_due": "2026-12-19"},
    ],
}

_shipment_store_by_company: Dict[str, List[Dict[str, Any]]] = {
    "coldchain_prima": [
        {"company_id": "coldchain_prima", "shipment_id": "SH001", "lot_id": "H001", "product": "Tomato", "grade": "A", "quantity_kg": 2000, "pickup": "Koperasi_Hub", "destination": "SuperMart_DC", "ready_time": "08:00", "deadline": "12:00", "req_temp_min_c": 7.0, "req_temp_max_c": 12.0, "shelf_life_hours": 120, "priority": "High", "status": "Ready for Planning"},
        {"company_id": "coldchain_prima", "shipment_id": "SH002", "lot_id": "H002", "product": "Tomato", "grade": "B", "quantity_kg": 1500, "pickup": "Koperasi_Hub", "destination": "FreshFood_Plant", "ready_time": "08:00", "deadline": "13:00", "req_temp_min_c": 7.0, "req_temp_max_c": 12.0, "shelf_life_hours": 72, "priority": "High", "status": "Ready for Planning"},
        {"company_id": "coldchain_prima", "shipment_id": "SH003", "lot_id": "H003", "product": "Tomato", "grade": "C", "quantity_kg": 1000, "pickup": "Koperasi_Hub", "destination": "FreshFood_Plant", "ready_time": "08:00", "deadline": "11:00", "req_temp_min_c": 7.0, "req_temp_max_c": 12.0, "shelf_life_hours": 48, "priority": "Critical", "status": "Ready for Planning"},
    ],
    "coldchain_segar": [
        {"company_id": "coldchain_segar", "shipment_id": "SH-N01", "lot_id": "G001", "product": "Tomato", "grade": "A", "quantity_kg": 1400, "pickup": "Koperasi_Priangan_Hub", "destination": "SuperMart_DC_BDG", "ready_time": "08:15", "deadline": "12:30", "req_temp_min_c": 7.0, "req_temp_max_c": 12.0, "shelf_life_hours": 120, "priority": "High", "status": "Ready for Planning"},
        {"company_id": "coldchain_segar", "shipment_id": "SH-N02", "lot_id": "G002", "product": "Tomato", "grade": "B", "quantity_kg": 1200, "pickup": "Koperasi_Priangan_Hub", "destination": "FreshFood_Plant_SBY", "ready_time": "08:30", "deadline": "13:30", "req_temp_min_c": 7.0, "req_temp_max_c": 12.0, "shelf_life_hours": 72, "priority": "High", "status": "Ready for Planning"},
    ],
}

# Per-company SuperMart Purchase Orders Store (:8005)
_supermart_po_store_by_company: Dict[str, List[Dict[str, Any]]] = {
    "supermart_jkt": [
        {"company_id": "supermart_jkt", "po_id": "PO-SM-001", "lot_id": "H001", "grade": "A", "qty_kg": 2000.0, "agreed_price_rp": 10000.0, "branch": "SuperMart_DC", "receiving_window": "08:30–12:20", "grade_b_sub_pct": 0.0, "status": "CONFIRMED"},
    ],
    "supermart_bdg": [
        {"company_id": "supermart_bdg", "po_id": "PO-SM-BDG-001", "lot_id": "G001", "grade": "A", "qty_kg": 1400.0, "agreed_price_rp": 9800.0, "branch": "SuperMart_DC_BDG", "receiving_window": "08:40–13:20", "grade_b_sub_pct": 0.0, "status": "CONFIRMED"},
    ],
}

ALLOWED_TABLES: Dict[str, set[str]] = {
    "agrofarm": {"farm_harvest_history", "active_harvest_lots", "private_costs"},
    "koperasi": {"market_price_negotiations"},
    "freshfood": {"qc_docs"},
    "coldchain": {"cold_storage_telemetry", "fleet_delivery_routes"},
    "supermart": {"retail_pos_sales"},
}


def get_orchestrator(homogeneous_frontier: bool = False) -> AgriChainOrchestrator:
    if homogeneous_frontier not in _orchestrators:
        _orchestrators[homogeneous_frontier] = AgriChainOrchestrator(homogeneous_frontier=homogeneous_frontier)
    return _orchestrators[homogeneous_frontier]


def require_company_access(
    x_scoped_token: str,
    enterprise_type: str,
    requested_company_id: Optional[str] = None,
    allowed_write_enterprises: Optional[Tuple[str, ...]] = None,
) -> Tuple[TokenContext, CompanyProfile]:
    """Validate token + enforce tenant isolation inside an enterprise service."""
    ctx = resolve_token_context(x_scoped_token)
    if not ctx.is_authorized:
        raise HTTPException(status_code=403, detail="Invalid X-Scoped-Token")

    if allowed_write_enterprises is not None and ctx.enterprise_type not in allowed_write_enterprises:
        raise HTTPException(
            status_code=403,
            detail=f"Role '{ctx.enterprise_type}' is not authorized for write operations on '{enterprise_type}'",
        )

    eff_cid, err = resolve_effective_company_id(ctx, enterprise_type, requested_company_id)
    if err or not eff_cid:
        status_code = 404 if (err and err.startswith("Unknown company_id")) else 403
        raise HTTPException(status_code=status_code, detail=err or "Forbidden")

    company = get_company(eff_cid)
    if company is None:
        raise HTTPException(status_code=404, detail=f"Company '{eff_cid}' not found")
    return ctx, company


def query_data_explorer_for_enterprise(
    enterprise_id: str,
    table_name: str,
    search: str,
    limit: int,
    x_scoped_token: str,
    company_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Shared server-side privacy-enforced Data Explorer query with multi-company isolation."""
    ctx = resolve_token_context(x_scoped_token)
    if not ctx.is_authorized:
        raise HTTPException(status_code=403, detail="Invalid X-Scoped-Token")

    ent = enterprise_id.lower().strip()
    if ent not in ALLOWED_TABLES or table_name not in ALLOWED_TABLES[ent]:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found in enterprise '{ent}'")

    # Determine target company filter & enforce cross-company firewall within the same tier
    filter_cid: Optional[str] = company_id
    if ctx.enterprise_type == ent:
        if company_id and company_id != ctx.company_id:
            raise HTTPException(
                status_code=403,
                detail=f"Cross-company data access denied: '{ctx.company_id}' cannot query '{company_id}'",
            )
        filter_cid = ctx.company_id
    elif company_id:
        comp = get_company(company_id)
        if comp is None or comp.enterprise_type != ent:
            raise HTTPException(status_code=404, detail=f"Unknown company_id '{company_id}' for '{ent}'")
        filter_cid = company_id

    df = _db_adapter.load_enterprise_table(ent, table_name, company_id=filter_cid)
    total_rows = len(df)
    if search.strip():
        mask = df.astype(str).apply(lambda col: col.str.contains(search.strip(), case=False, na=False)).any(axis=1)
        df = df[mask]

    matched_rows = len(df)
    raw_records = df.head(max(1, min(limit, 500))).to_dict(orient="records")
    safe_records, redacted_cols = redact_records_for_scope(
        raw_records,
        ent,
        ctx.enterprise_type,
        caller_company_id=ctx.company_id,
        target_company_id=filter_cid,
    )

    return {
        "enterprise": ent,
        "company_id": filter_cid or "ALL_COMPANIES",
        "table": table_name,
        "caller_scope": ctx.enterprise_type,
        "caller_company_id": ctx.company_id,
        "server_side_firewall": True,
        "total_rows": total_rows,
        "matched_rows": matched_rows,
        "redacted_columns": redacted_cols,
        "records": safe_records,
        "timestamp": now_wib_iso(),
    }


def create_service_app(service_key: str, title: str, description: str) -> FastAPI:
    """Create a standalone FastAPI service app for Option 2 per-enterprise port architecture."""
    service_app = FastAPI(title=title, version="2.3.0", description=description)
    service_app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    port = ENTERPRISE_PORTS.get(service_key, 8000)

    @service_app.get("/api/v1/health", tags=["Service Health"])
    def service_health() -> Dict[str, Any]:
        orch = get_orchestrator()
        free_provs = [
            name for name, key in [
                ("groq", settings.groq_api_key),
                ("gemini", settings.gemini_api_key),
                ("openrouter", settings.openrouter_api_key),
            ] if key
        ]
        served = list_companies(None if service_key == "global" else service_key, include_global=(service_key == "global"))
        return {
            "status": "healthy",
            "service": service_key,
            "service_port": port,
            "ecosystem": "AgriChain Multi-Enterprise & Multi-Company Agentic AI v2.3",
            "agents": 6,
            "companies_served": [c.company_id for c in served],
            "company_count": len(served),
            "llm_execution_mode": settings.llm_execution_mode.upper(),
            "configured_free_providers": free_provs,
            "audit_chain_valid": orch.audit.verify_chain(),
            "tomato_safe_temp_c": [settings.tomato_safe_temp_min_c, settings.tomato_safe_temp_max_c],
            "service_ports": ENTERPRISE_PORTS,
            "server_timestamp": now_wib_iso(),
        }

    return service_app


# ---------------------------------------------------------------------------
# Shared Request Schemas with Strict Validation
# ---------------------------------------------------------------------------
class CycleRequest(BaseModel):
    trigger_mode: str = "NORMAL"
    adaptive_replanning: bool = True
    use_milp: bool = True
    homogeneous_frontier: bool = False
    auto_approve_hitl: bool = False
    demand_override_kg: Optional[float] = None
    cold_storage_cap_override_kg: Optional[float] = None
    include_multi_company: bool = True


class AgroFarmPredictRequest(BaseModel):
    company_id: Optional[str] = None
    block_id: str = "BLK-11"
    lot_id: str = "H003"
    area_ha: float = Field(default=0.70, gt=0)
    avg_temp_c: float = 27.6
    soil_moisture_pct: float = 69.0
    rainfall_mm: float = 24.0
    fertilizer_kg_ha: float = 165.0
    crop_age_days: int = Field(default=78, ge=30, le=120)
    ndvi: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    grade: str = "C"
    shelf_life_days: int = Field(default=2, ge=1)
    extreme_rain_flag: bool = False
    sensor_offline_days: int = Field(default=0, ge=0)


class VehicleCreateRequest(BaseModel):
    company_id: Optional[str] = None
    vehicle_id: str = Field(..., min_length=2)
    reefer_type: str = "Chilled Reefer"
    capacity_kg: float = Field(..., gt=0)
    min_temp_c: float = 7.0
    max_temp_c: float = 12.0
    status: str = "Available"
    driver_ref: str = "D-005"
    maintenance_due: str = "2027-01-15"

    @model_validator(mode="after")
    def check_temp_range(self):
        if self.min_temp_c >= self.max_temp_c:
            raise ValueError("min_temp_c harus lebih kecil dari max_temp_c")
        return self


class ShipmentCreateRequest(BaseModel):
    company_id: Optional[str] = None
    shipment_id: str = Field(..., min_length=2)
    lot_id: str = "H004"
    product: str = "Tomato"
    grade: str = "A"
    quantity_kg: float = Field(..., gt=0)
    pickup: str = "Koperasi_Hub"
    destination: str = "SuperMart_DC"
    ready_time: str = "08:00"
    deadline: str = "12:00"
    req_temp_min_c: float = 7.0
    req_temp_max_c: float = 12.0
    shelf_life_hours: int = Field(default=72, gt=0)
    priority: str = "High"

    @model_validator(mode="after")
    def validate_shipment_rules(self):
        if self.deadline <= self.ready_time:
            raise ValueError("deadline tidak boleh lebih awal atau sama dengan ready_time")
        if self.req_temp_min_c >= self.req_temp_max_c:
            raise ValueError("req_temp_min_c harus lebih kecil dari req_temp_max_c")
        return self


class VRPTWRequest(BaseModel):
    company_id: Optional[str] = None
    scenario: str = "NORMAL"
    traffic_level: int = Field(default=1, ge=0, le=2)


class ETARequest(BaseModel):
    company_id: Optional[str] = None
    distance_km: float = Field(default=42.0, gt=0)
    traffic_level: int = Field(default=1, ge=0, le=2)
    num_stops: int = Field(default=2, ge=1)
    weather_severity: int = Field(default=0, ge=0, le=2)
    departure_hour: int = Field(default=8, ge=0, le=23)


class KoperasiPriceRequest(BaseModel):
    company_id: Optional[str] = None
    grade: str = "A"
    season: str = "Wet"
    month: int = Field(default=11, ge=1, le=12)
    regional_supply_ton: float = Field(default=42.0, gt=0)
    qty_kg: float = Field(default=2000.0, gt=0)
    shelf_life_days: int = Field(default=5, ge=1)


class FreshFoodQCRequest(BaseModel):
    company_id: Optional[str] = None
    lot_id: str = "H003"
    block_id: str = "BLK-11"
    qty_kg: float = Field(default=1000.0, gt=0)
    ph_level: float = 4.35
    brix_pct: float = 4.8
    pesticide_residue_ppm: float = 0.02
    microbial_pass: bool = True
    defect_ratio: float = Field(default=0.14, ge=0.0, le=1.0)


class FreshFoodScheduleRequest(BaseModel):
    company_id: Optional[str] = None
    include_overtime: bool = False
    failed_lots: List[str] = Field(default_factory=list)


class SuperMartPOCreateRequest(BaseModel):
    company_id: Optional[str] = None
    po_id: str = Field(..., min_length=3)
    lot_id: str = "H001"
    grade: str = "A"
    qty_kg: float = Field(..., gt=0)
    agreed_price_rp: float = Field(..., gt=0)
    branch: str = "SuperMart_DC"
    receiving_window: str = "08:30–12:20"
    grade_b_sub_pct: float = Field(default=0.0, ge=0.0, le=100.0)

    @model_validator(mode="after")
    def validate_po_guardrails(self):
        if self.grade == "C":
            raise ValueError("SuperMart tidak pernah menerima Grade C untuk rak ritel segar")
        if self.grade_b_sub_pct > 30.0:
            raise ValueError("Substitusi Grade B tidak boleh melebihi batas kebijakan 30%")
        return self


class GoodsReceiptSLARequest(BaseModel):
    company_id: Optional[str] = None
    lot_id: str = "H001"
    delivered_temp_c: float = 9.2
    arrival_min: int = Field(default=85, ge=0)
    deadline_min: int = Field(default=260, gt=0)
