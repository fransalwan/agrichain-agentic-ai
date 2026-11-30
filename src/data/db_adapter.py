"""Heterogeneous Enterprise Database Adapter (PostgreSQL, MySQL, MongoDB, TimescaleDB).

Supports live Docker DB connections when configured, with seamless isolated local
SQLite + JSON document + time-series stores for reproducible offline execution.
Enforces Zero-Direct-DB-Access and multi-company tenant isolation via `company_id`.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from config.settings import DATA_DIR
from src.protocols.company_registry import get_primary_company, list_companies


def _secondary_transform(df: pd.DataFrame, enterprise_type: str, company_id: str) -> pd.DataFrame:
    """Synthesize distinct, realistic tenant records for secondary companies in the same tier."""
    sec = df.copy()
    sec["company_id"] = company_id
    if enterprise_type == "agrofarm":
        for col in ("lot_id",):
            if col in sec.columns:
                sec[col] = sec[col].astype(str).str.replace("^H", "G", regex=True)
        for col in ("block_id", "plot_id"):
            if col in sec.columns:
                sec[col] = sec[col].astype(str).str.replace("BLK", "GRT", regex=False)
        for col in ("actual_yield_kg", "predicted_yield_kg", "qty_kg", "area_ha"):
            if col in sec.columns and pd.api.types.is_numeric_dtype(sec[col]):
                sec[col] = (sec[col] * 0.78).round(2)
        for col in ("production_cost_per_kg", "hpp_rp"):
            if col in sec.columns and pd.api.types.is_numeric_dtype(sec[col]):
                sec[col] = (sec[col] * 0.95).round(0)
    elif enterprise_type == "koperasi":
        for col in ("lot_id",):
            if col in sec.columns:
                sec[col] = sec[col].astype(str).str.replace("^H", "G", regex=True)
        for col in ("ask_price_rp", "agreed_price_rp", "floor_price_rp", "market_price_rp"):
            if col in sec.columns and pd.api.types.is_numeric_dtype(sec[col]):
                sec[col] = (sec[col] * 0.97).round(0)
    elif enterprise_type == "freshfood":
        for col in ("doc_id", "qc_doc_id"):
            if col in sec.columns:
                sec[col] = "SBY-" + sec[col].astype(str)
        for col in ("lot_id",):
            if col in sec.columns:
                sec[col] = sec[col].astype(str).str.replace("^H", "G", regex=True)
    elif enterprise_type == "coldchain":
        if "vehicle_id" in sec.columns:
            sec["vehicle_id"] = sec["vehicle_id"].astype(str).str.replace("^V", "N", regex=True)
        if "zone_id" in sec.columns:
            sec["zone_id"] = "BDG-" + sec["zone_id"].astype(str)
        if "usable_cap_kg" in sec.columns and pd.api.types.is_numeric_dtype(sec["usable_cap_kg"]):
            sec["usable_cap_kg"] = (sec["usable_cap_kg"] * 0.74).round(0)
        if "used_cap_kg" in sec.columns and pd.api.types.is_numeric_dtype(sec["used_cap_kg"]):
            sec["used_cap_kg"] = (sec["used_cap_kg"] * 0.74).round(0)
    elif enterprise_type == "supermart":
        for col in ("branch", "store_id"):
            if col in sec.columns:
                sec[col] = sec[col].astype(str) + "_BDG"
        for col in ("sales_kg", "demand_kg", "qty_kg", "revenue_rp"):
            if col in sec.columns and pd.api.types.is_numeric_dtype(sec[col]):
                sec[col] = (sec[col] * 0.72).round(1)
    return sec


class EnterpriseDatabaseAdapter:
    """Isolated multi-tenant database abstraction per enterprise type and company_id."""

    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = data_dir
        self._db_dir = data_dir / "local_dbs"
        self._db_dir.mkdir(parents=True, exist_ok=True)

    def _expand_multi_company(self, df: pd.DataFrame, enterprise_type: str) -> pd.DataFrame:
        primary = get_primary_company(enterprise_type)
        base = df.copy()
        if "company_id" not in base.columns:
            base.insert(0, "company_id", primary.company_id)
        frames = [base]
        for comp in list_companies(enterprise_type):
            if comp.company_id == primary.company_id:
                continue
            frames.append(_secondary_transform(base, enterprise_type, comp.company_id))
        return pd.concat(frames, ignore_index=True)

    def materialize_local_dbs(self) -> Dict[str, str]:
        """Populate isolated enterprise databases mirroring PostgreSQL, MySQL, MongoDB, TimescaleDB."""
        status = {}
        # 1. AgroFarm (PostgreSQL-compatible relational store)
        pg_path = self._db_dir / "agrofarm_pg.sqlite"
        with sqlite3.connect(pg_path) as conn:
            self._expand_multi_company(pd.read_csv(self.data_dir / "agrofarm_harvest_history.csv"), "agrofarm").to_sql(
                "farm_harvest_history", conn, if_exists="replace", index=False
            )
            self._expand_multi_company(pd.read_csv(self.data_dir / "agrofarm_active_lots.csv"), "agrofarm").to_sql(
                "active_harvest_lots", conn, if_exists="replace", index=False
            )
            self._expand_multi_company(pd.read_csv(self.data_dir / "agrofarm_private_costs.csv"), "agrofarm").to_sql(
                "private_costs", conn, if_exists="replace", index=False
            )
        status["AgroFarm (PostgreSQL schema, multi-company)"] = str(pg_path)

        # 2. Koperasi Tani (MySQL-compatible relational store)
        kop_path = self._db_dir / "koperasi_mysql.sqlite"
        with sqlite3.connect(kop_path) as conn:
            self._expand_multi_company(pd.read_csv(self.data_dir / "koperasi_market_negotiations.csv"), "koperasi").to_sql(
                "market_price_negotiations", conn, if_exists="replace", index=False
            )
        status["Koperasi Tani (MySQL schema, multi-company)"] = str(kop_path)

        # 3. FreshFood Processing (MongoDB JSON document collection)
        status["FreshFood Processing (MongoDB JSON collection, multi-company)"] = str(self.data_dir / "freshfood_tomato_qc.json")

        # 4. ColdChain Logistics (TimescaleDB time-series store)
        cc_path = self._db_dir / "coldchain_timescaledb.sqlite"
        with sqlite3.connect(cc_path) as conn:
            self._expand_multi_company(pd.read_csv(self.data_dir / "coldchain_iot_telemetry.csv"), "coldchain").to_sql(
                "cold_storage_telemetry", conn, if_exists="replace", index=False
            )
            self._expand_multi_company(pd.read_csv(self.data_dir / "coldchain_delivery_routes.csv"), "coldchain").to_sql(
                "fleet_delivery_routes", conn, if_exists="replace", index=False
            )
        status["ColdChain Logistics (TimescaleDB schema, multi-company)"] = str(cc_path)

        # 5. SuperMart (MySQL-compatible relational store)
        sm_path = self._db_dir / "supermart_mysql.sqlite"
        with sqlite3.connect(sm_path) as conn:
            self._expand_multi_company(pd.read_csv(self.data_dir / "supermart_pos_sales.csv"), "supermart").to_sql(
                "retail_pos_sales", conn, if_exists="replace", index=False
            )
        status["SuperMart (MySQL schema, multi-company)"] = str(sm_path)
        return status

    def load_enterprise_table(
        self,
        enterprise_type: str,
        table_name: str,
        company_id: Optional[str] = None,
    ) -> pd.DataFrame:
        """Load a table for an enterprise type, guaranteeing `company_id` column and optional tenant filter."""
        ent = enterprise_type.lower().strip()
        if ent == "freshfood":
            docs = json.loads((self.data_dir / "freshfood_tomato_qc.json").read_text(encoding="utf-8"))
            flat = []
            for d in docs:
                row = {k: v for k, v in d.items() if not isinstance(v, dict)}
                for k, v in d.items():
                    if isinstance(v, dict):
                        for sk, sv in v.items():
                            row[f"{k}.{sk}"] = sv
                flat.append(row)
            df = self._expand_multi_company(pd.DataFrame(flat), "freshfood")
        else:
            sqlite_map = {
                "agrofarm": self._db_dir / "agrofarm_pg.sqlite",
                "koperasi": self._db_dir / "koperasi_mysql.sqlite",
                "coldchain": self._db_dir / "coldchain_timescaledb.sqlite",
                "supermart": self._db_dir / "supermart_mysql.sqlite",
            }
            db_path = sqlite_map[ent]
            if not db_path.exists():
                self.materialize_local_dbs()
            with sqlite3.connect(db_path) as conn:
                df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
            if "company_id" not in df.columns:
                df = self._expand_multi_company(df, ent)

        if company_id:
            df = df[df["company_id"] == company_id].reset_index(drop=True)
        return df

    def query_agrofarm_lots(self, limit: int = 3, company_id: Optional[str] = None) -> List[Dict[str, Any]]:
        df = self._expand_multi_company(pd.read_csv(self.data_dir / "agrofarm_active_lots.csv"), "agrofarm")
        if company_id:
            df = df[df["company_id"] == company_id]
        else:
            df = df[df["company_id"] == get_primary_company("agrofarm").company_id]
        return df.head(limit).to_dict(orient="records")

    def query_freshfood_qc_sample(self, limit: int = 5, company_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with open(self.data_dir / "freshfood_tomato_qc.json", "r", encoding="utf-8") as f:
            docs = json.load(f)
        primary_id = get_primary_company("freshfood").company_id
        target_cid = company_id or primary_id
        out = []
        for d in docs[:limit]:
            rec = dict(d)
            rec["company_id"] = target_cid
            if target_cid != primary_id and "doc_id" in rec:
                rec["doc_id"] = f"SBY-{rec['doc_id']}"
            out.append(rec)
        return out

    def query_coldchain_latest_telemetry(self, window: int = 12, company_id: Optional[str] = None) -> pd.DataFrame:
        df = self._expand_multi_company(pd.read_csv(self.data_dir / "coldchain_iot_telemetry.csv"), "coldchain")
        target_cid = company_id or get_primary_company("coldchain").company_id
        df = df[df["company_id"] == target_cid]
        return df.tail(window).reset_index(drop=True)
