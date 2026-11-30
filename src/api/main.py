"""Combined AgriChain Multi-Enterprise API Gateway (Backward-Compatible Aggregator).

For Option 2 decoupled deployment, run each enterprise service on its dedicated port:
    - Orchestrator (:8000): uvicorn src.api.orchestrator_app:app --port 8000
    - AgroFarm     (:8001): uvicorn src.api.agrofarm_app:app --port 8001
    - Koperasi     (:8002): uvicorn src.api.koperasi_app:app --port 8002
    - FreshFood    (:8003): uvicorn src.api.freshfood_app:app --port 8003
    - ColdChain    (:8004): uvicorn src.api.coldchain_app:app --port 8004
    - SuperMart    (:8005): uvicorn src.api.supermart_app:app --port 8005

This combined gateway mounts all six routers on one FastAPI app for backward-compatible
automated tests (`from src.api.main import app`) and single-process embedded fallback.
"""
from __future__ import annotations

from src.api.agrofarm_app import router as agrofarm_router
from src.api.coldchain_app import router as coldchain_router
from src.api.common import create_service_app, get_orchestrator
from src.api.freshfood_app import router as freshfood_router
from src.api.koperasi_app import router as koperasi_router
from src.api.orchestrator_app import router as orchestrator_router
from src.api.supermart_app import router as supermart_router

app = create_service_app(
    service_key="global",
    title="AgriChain Agentic AI — Combined Multi-Enterprise & Multi-Company Gateway v2.3",
    description=(
        "Combined backward-compatible gateway mounting Orchestrator (:8000), AgroFarm (:8001), "
        "Koperasi (:8002), FreshFood (:8003), ColdChain (:8004), and SuperMart (:8005) routers "
        "with multi-company tenant RBAC isolation."
    ),
)

app.include_router(orchestrator_router)
app.include_router(agrofarm_router)
app.include_router(koperasi_router)
app.include_router(freshfood_router)
app.include_router(coldchain_router)
app.include_router(supermart_router)

__all__ = ["app", "get_orchestrator"]
