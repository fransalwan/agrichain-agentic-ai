"""Multi-Company Registry & Option 2 Per-Enterprise Service Directory (Ports 8000-8005).

Decouples `enterprise_type` (tier / service port / UI capability) from `company_id`
(independent company tenant with its own data, capacity, pricing policies, and token).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from config.settings import settings

ENTERPRISE_TYPES: List[str] = ["agrofarm", "koperasi", "freshfood", "coldchain", "supermart"]

ENTERPRISE_PORTS: Dict[str, int] = {
    "global": 8000,
    "agrofarm": 8001,
    "koperasi": 8002,
    "freshfood": 8003,
    "coldchain": 8004,
    "supermart": 8005,
}

ENTERPRISE_AGENT_IDS: Dict[str, str] = {
    "agrofarm": "AGT-01",
    "koperasi": "AGT-02",
    "freshfood": "AGT-03",
    "coldchain": "AGT-04",
    "supermart": "AGT-05",
    "global": "AGT-06",
}


class CompanyProfile(BaseModel):
    company_id: str
    enterprise_type: str  # global | agrofarm | koperasi | freshfood | coldchain | supermart
    display_name: str
    short_name: str
    location: str
    role_title: str
    person: str
    email: str
    service_port: int
    token: str
    icon: str
    summary: str
    is_primary: bool = False
    capacity_kg: float = 0.0
    overtime_capacity_kg: float = 0.0
    demand_daily_kg: float = 0.0
    dock_open: str = "08:00"
    dock_close: str = "12:00"
    dock_close_ot: str = "14:00"
    floor_prices_rp: Dict[str, float] = Field(default_factory=dict)
    ceiling_prices_rp: Dict[str, float] = Field(default_factory=dict)
    specialty: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def base_url(self) -> str:
        return service_url_for_enterprise(self.enterprise_type)

    def public_dict(self) -> Dict[str, Any]:
        """Return safe company directory metadata (never exposes private floor/ceiling prices or raw token)."""
        return {
            "company_id": self.company_id,
            "enterprise_type": self.enterprise_type,
            "display_name": self.display_name,
            "short_name": self.short_name,
            "location": self.location,
            "role_title": self.role_title,
            "email": self.email,
            "service_port": self.service_port,
            "service_url": self.base_url,
            "is_primary": self.is_primary,
            "capacity_kg": self.capacity_kg,
            "overtime_capacity_kg": self.overtime_capacity_kg,
            "demand_daily_kg": self.demand_daily_kg,
            "dock_window": f"{self.dock_open}–{self.dock_close}",
            "specialty": self.specialty,
            "status": "ONLINE",
        }


# Seeded Multi-Company Directory: 2 independent companies per enterprise tier + 1 Global Orchestrator
COMPANIES: Dict[str, CompanyProfile] = {
    "agrichain_global": CompanyProfile(
        company_id="agrichain_global",
        enterprise_type="global",
        display_name="Pusat Kendali AgriChain",
        short_name="Pusat Kendali",
        location="Yogyakarta HQ (Nasional)",
        role_title="Operator pusat kendali",
        person="Control Center Operator",
        email="ops.center@agrichain.id",
        service_port=8000,
        token="tok_orchestrator_global_scope_v1",
        icon=":material/hub:",
        summary="Mengoordinasikan seluruh perusahaan mitra lintas tier dan menyetujui keputusan berisiko.",
        is_primary=True,
        specialty="Global Multi-Company Orchestration & MILP-FEFO",
    ),
    # --- AgroFarm (:8001) ---
    "agrofarm_lembang": CompanyProfile(
        company_id="agrofarm_lembang",
        enterprise_type="agrofarm",
        display_name="AgroFarm Lembang",
        short_name="AgroFarm Lembang",
        location="Lembang, Bandung Barat",
        role_title="Manajer kebun",
        person="Farm Manager (Lembang)",
        email="farm.manager@agrofarm-lembang.co.id",
        service_port=8001,
        token="tok_agrofarm_lembang_v1",
        icon=":material/agriculture:",
        summary="Kebun dataran tinggi Lembang (blok BLK-07, BLK-03, BLK-11) pemasok utama tomat segar.",
        is_primary=True,
        capacity_kg=4500.0,
        specialty="Tomat Servo & Beef Dataran Tinggi",
        metadata={"blocks": ["BLK-07", "BLK-03", "BLK-11"], "lots": ["H001", "H002", "H003"], "yield_scale": 1.0},
    ),
    "agrofarm_garut": CompanyProfile(
        company_id="agrofarm_garut",
        enterprise_type="agrofarm",
        display_name="AgroFarm Garut",
        short_name="AgroFarm Garut",
        location="Cikajang, Garut",
        role_title="Manajer kebun",
        person="Farm Manager (Garut)",
        email="farm.manager@agrofarm-garut.co.id",
        service_port=8001,
        token="tok_agrofarm_garut_v1",
        icon=":material/agriculture:",
        summary="Kebun organik Cikajang (blok GRT-01, GRT-02) dengan pasokan cadangan & tomat olahan.",
        is_primary=False,
        capacity_kg=2600.0,
        specialty="Tomat Tymoti & Olahan Organik",
        metadata={"blocks": ["GRT-01", "GRT-02"], "lots": ["G001", "G002"], "yield_scale": 0.92},
    ),
    # --- Koperasi (:8002) ---
    "koperasi_tani_barat": CompanyProfile(
        company_id="koperasi_tani_barat",
        enterprise_type="koperasi",
        display_name="Koperasi Tani Priangan",
        short_name="Koperasi Priangan",
        location="Bandung Barat",
        role_title="Manajer koperasi",
        person="Cooperative Manager (Priangan)",
        email="coop.manager@koperasipriangan.id",
        service_port=8002,
        token="tok_koperasi_tani_barat_v1",
        icon=":material/handshake:",
        summary="Koperasi agregator wilayah Jawa Barat yang menetapkan harga acuan & lelang Contract Net.",
        is_primary=True,
        capacity_kg=5000.0,
        floor_prices_rp={"A": 9000.0, "B": 6200.0, "C": 3400.0},
        specialty="Agregasi Petani Priangan",
        metadata={"price_factor": 1.0, "region": "Jawa Barat"},
    ),
    "koperasi_tani_timur": CompanyProfile(
        company_id="koperasi_tani_timur",
        enterprise_type="koperasi",
        display_name="Koperasi Tani Merapi",
        short_name="Koperasi Merapi",
        location="Sleman, Yogyakarta",
        role_title="Manajer koperasi",
        person="Cooperative Manager (Merapi)",
        email="coop.manager@koperasimerapi.id",
        service_port=8002,
        token="tok_koperasi_tani_timur_v1",
        icon=":material/handshake:",
        summary="Koperasi agregator lereng Merapi dengan skema kontrak cepat untuk industri pengolahan.",
        is_primary=False,
        capacity_kg=3500.0,
        floor_prices_rp={"A": 8800.0, "B": 6000.0, "C": 3300.0},
        specialty="Agregasi Petani DIY & Jateng",
        metadata={"price_factor": 0.97, "region": "DI Yogyakarta"},
    ),
    # --- FreshFood (:8003) ---
    "freshfood_bdg": CompanyProfile(
        company_id="freshfood_bdg",
        enterprise_type="freshfood",
        display_name="FreshFood Bandung",
        short_name="FreshFood Bandung",
        location="Padalarang, Bandung",
        role_title="Manajer mutu & produksi",
        person="QC & Production Manager (Bandung)",
        email="qc.prod@freshfood-bdg.co.id",
        service_port=8003,
        token="tok_freshfood_bdg_v1",
        icon=":material/factory:",
        summary="Pabrik pasta & saus tomat kapasitas reguler 2.000 kg (+500 kg lembur) dengan QC kamera CNN.",
        is_primary=True,
        capacity_kg=2000.0,
        overtime_capacity_kg=500.0,
        dock_open="08:15",
        dock_close="11:40",
        dock_close_ot="14:00",
        specialty="Pasta & Saus Tomat Skala Industri",
        metadata={"plant_node": "FreshFood_Plant_BDG", "unloading_slots": 2, "unloading_slots_ot": 3},
    ),
    "freshfood_sby": CompanyProfile(
        company_id="freshfood_sby",
        enterprise_type="freshfood",
        display_name="FreshFood Surabaya",
        short_name="FreshFood Surabaya",
        location="Sidoarjo, Jawa Timur",
        role_title="Manajer mutu & produksi",
        person="QC & Production Manager (Surabaya)",
        email="qc.prod@freshfood-sby.co.id",
        service_port=8003,
        token="tok_freshfood_sby_v1",
        icon=":material/factory:",
        summary="Pabrik tomat kaleng & puree kapasitas reguler 1.500 kg (+400 kg lembur) wilayah Jawa Timur.",
        is_primary=False,
        capacity_kg=1500.0,
        overtime_capacity_kg=400.0,
        dock_open="08:30",
        dock_close="12:30",
        dock_close_ot="15:00",
        specialty="Tomat Kaleng & Puree Ekspor",
        metadata={"plant_node": "FreshFood_Plant_SBY", "unloading_slots": 2, "unloading_slots_ot": 4},
    ),
    # --- ColdChain (:8004) ---
    "coldchain_prima": CompanyProfile(
        company_id="coldchain_prima",
        enterprise_type="coldchain",
        display_name="ColdChain Prima",
        short_name="ColdChain Prima",
        location="Yogyakarta & Jawa Tengah",
        role_title="Manajer armada",
        person="Fleet Manager (Prima)",
        email="fleet@coldchain-prima.co.id",
        service_port=8004,
        token="tok_coldchain_prima_v1",
        icon=":material/local_shipping:",
        summary="Armada reefer 7–12 °C & gudang dingin 3.000 kg dengan optimasi rute OR-Tools VRPTW.",
        is_primary=True,
        capacity_kg=3000.0,
        specialty="Cold Storage & Reefer Jarak Menengah",
        metadata={"zones": ["Z-1", "Z-2", "Z-3"], "depot": "ColdChain_Hub_Yogya"},
    ),
    "coldchain_segar": CompanyProfile(
        company_id="coldchain_segar",
        enterprise_type="coldchain",
        display_name="ColdChain Nusantara",
        short_name="ColdChain Nusantara",
        location="Bandung & Jawa Barat",
        role_title="Manajer armada",
        person="Fleet Manager (Nusantara)",
        email="fleet@coldchain-nusantara.co.id",
        service_port=8004,
        token="tok_coldchain_segar_v1",
        icon=":material/local_shipping:",
        summary="Armada reefer ekspres koridor Bandung–Jabodetabek dengan kapasitas gudang dingin 2.200 kg.",
        is_primary=False,
        capacity_kg=2200.0,
        specialty="Express Reefer Antar-Kota",
        metadata={"zones": ["Z-1", "Z-2"], "depot": "ColdChain_Hub_Bandung"},
    ),
    # --- SuperMart (:8005) ---
    "supermart_jkt": CompanyProfile(
        company_id="supermart_jkt",
        enterprise_type="supermart",
        display_name="SuperMart Jabodetabek",
        short_name="SuperMart Jabodetabek",
        location="Jakarta & Bekasi DC",
        role_title="Manajer pembelian",
        person="Purchasing Manager (Jabodetabek)",
        email="purchasing@supermart-jkt.co.id",
        service_port=8005,
        token="tok_supermart_jkt_v1",
        icon=":material/storefront:",
        summary="Jaringan ritel modern Jabodetabek (kebutuhan ~2.000 kg/hari, ketat SLA suhu 7–12 °C).",
        is_primary=True,
        demand_daily_kg=2000.0,
        dock_open="08:30",
        dock_close="12:20",
        ceiling_prices_rp={"A": 10500.0, "B": 6800.0},
        specialty="Ritel Modern Jabodetabek (45 Gerai)",
        metadata={"branch": "SuperMart_DC_JKT", "demand_scale": 1.0},
    ),
    "supermart_bdg": CompanyProfile(
        company_id="supermart_bdg",
        enterprise_type="supermart",
        display_name="SuperMart Bandung Raya",
        short_name="SuperMart Bandung",
        location="Bandung & Cimahi DC",
        role_title="Manajer pembelian",
        person="Purchasing Manager (Bandung)",
        email="purchasing@supermart-bdg.co.id",
        service_port=8005,
        token="tok_supermart_bdg_v1",
        icon=":material/storefront:",
        summary="Jaringan ritel segar Bandung Raya (kebutuhan ~1.400 kg/hari, fokus tomat organik lokal).",
        is_primary=False,
        demand_daily_kg=1400.0,
        dock_open="08:40",
        dock_close="13:20",
        ceiling_prices_rp={"A": 10200.0, "B": 6600.0},
        specialty="Ritel Segar Bandung Raya (24 Gerai)",
        metadata={"branch": "SuperMart_DC_BDG", "demand_scale": 0.72},
    ),
}

# Backward-compatible legacy token aliases map to the primary company of each enterprise tier
LEGACY_TOKEN_TO_COMPANY: Dict[str, str] = {
    "tok_orchestrator_global_scope_v1": "agrichain_global",
    "tok_agrofarm_local_v1": "agrofarm_lembang",
    "tok_agrofarm_shared_scope_v1": "agrofarm_lembang",
    "tok_koperasi_local_v1": "koperasi_tani_barat",
    "tok_koperasi_shared_scope_v1": "koperasi_tani_barat",
    "tok_freshfood_local_v1": "freshfood_bdg",
    "tok_freshfood_shared_scope_v1": "freshfood_bdg",
    "tok_coldchain_local_v1": "coldchain_prima",
    "tok_coldchain_shared_scope_v1": "coldchain_prima",
    "tok_supermart_local_v1": "supermart_jkt",
    "tok_supermart_shared_scope_v1": "supermart_jkt",
}

TOKEN_TO_COMPANY: Dict[str, str] = {
    **LEGACY_TOKEN_TO_COMPANY,
    **{c.token: c.company_id for c in COMPANIES.values()},
}


def service_url_for_enterprise(enterprise_type: str) -> str:
    return settings.service_url_map().get(enterprise_type.lower().strip(), settings.orchestrator_api_url.rstrip("/"))


def all_service_urls() -> Dict[str, str]:
    return {
        "global": service_url_for_enterprise("global"),
        **{ent: service_url_for_enterprise(ent) for ent in ENTERPRISE_TYPES},
    }


def get_company(company_id: str) -> Optional[CompanyProfile]:
    return COMPANIES.get(company_id)


def get_primary_company(enterprise_type: str) -> CompanyProfile:
    ent = enterprise_type.lower().strip()
    for c in COMPANIES.values():
        if c.enterprise_type == ent and c.is_primary:
            return c
    raise KeyError(f"Unknown enterprise_type '{enterprise_type}'")


def list_companies(enterprise_type: Optional[str] = None, include_global: bool = False) -> List[CompanyProfile]:
    out: List[CompanyProfile] = []
    for c in COMPANIES.values():
        if not include_global and c.enterprise_type == "global":
            continue
        if enterprise_type and c.enterprise_type != enterprise_type.lower().strip():
            continue
        out.append(c)
    return out


def resolve_company_by_token(token: str) -> Optional[CompanyProfile]:
    cid = TOKEN_TO_COMPANY.get(token)
    return COMPANIES.get(cid) if cid else None
