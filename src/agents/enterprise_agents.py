"""Five Independent Enterprise Agents (AGT-01 through AGT-05) with Heterogeneous ML + LLM Backbones."""
from __future__ import annotations

import json
import zlib
from collections import Counter
from functools import lru_cache
from typing import Any, Dict, List, Optional

import numpy as np

from config.settings import DATA_DIR
from src.agents.base import BaseEnterpriseAgent
from src.llm.router import HeterogeneousLLMRouter
from src.models.agrofarm_rf import AgroFarmYieldModel
from src.models.coldchain_iforest_cvrp import ColdChainMonitoringAndRouting
from src.models.freshfood_cnn import FreshFoodVisualGradingModel
from src.models.koperasi_lgbm import KoperasiPriceModel
from src.models.supermart_xgb import SuperMartDemandModel
from src.protocols.company_registry import get_company
from src.protocols.fipa_epcis import (
    A2AMessage,
    AgentCard,
    EPCISEvent,
    FIPAPerformative,
    HarvestBatch,
    SensorElement,
    SensorReport,
    now_wib_iso,
)


@lru_cache(maxsize=1)
def _qc_image_pool() -> Dict[str, Any]:
    """Tomato photos, their measured surface-defect ratios, and per-grade defect norms.

    Each photo in freshfood_tomato_images.npz has exactly one inspected QC record in
    freshfood_tomato_qc.json (linked by image_index), which supplies the measured defect ratio.
    """
    data = np.load(DATA_DIR / "freshfood_tomato_images.npz", allow_pickle=False)
    images, labels = data["images"], data["labels"]
    defects = np.zeros(len(images), dtype=np.float32)
    for rec in json.loads((DATA_DIR / "freshfood_tomato_qc.json").read_text(encoding="utf-8")):
        defects[rec["image_index"]] = rec["visual_metrics"]["surface_defect_ratio"]
    by_grade = {str(g): np.where(labels == g)[0] for g in np.unique(labels)}
    norms = {g: (float(defects[idx].mean()), float(defects[idx].std())) for g, idx in by_grade.items()}
    return {"images": images, "defects": defects, "by_grade": by_grade, "norms": norms}


class AgroFarmAgent(BaseEnterpriseAgent):
    """AGT-01: Deterministic ML + Rule Engine (No LLM) — Random Forest 250 Trees + NDVI + 80% PI (PostgreSQL)."""

    def __init__(self, router: HeterogeneousLLMRouter, model: AgroFarmYieldModel, company_id: Optional[str] = "agrofarm_lembang"):
        super().__init__("AGT-01", router, company_id=company_id)
        self.model = model
        # Strictly private internal policy (NEVER shared via API)
        self._private_hpp_per_kg = 4800.0 if company_id == "agrofarm_lembang" else 4600.0
        self._max_autonomous_deferral_hours = 48

    def card(self) -> AgentCard:
        return self.get_agent_card(
            endpoint="/api/v1/agrofarm",
            capabilities=["predict_yield_rf", "evaluate_harvest_deferral"],
            private_fields=["production_cost_per_kg", "farmer_personal_id", "plot_gps_private"],
            autonomy="Semi-Otonom (penundaan > 48 jam butuh konfirmasi Farm Manager)",
        )

    def forecast_harvest(self, conversation_id: str, plot_records: List[Dict[str, Any]], use_showcase_volumes: bool = False) -> A2AMessage:
        preds = self.model.predict_batch(plot_records)
        if use_showcase_volumes:
            for p, rec in zip(preds, plot_records):
                target_kg = float(rec["actual_yield_kg"])
                old_kg = max(1.0, float(p["predicted_kg"]))
                scale = target_kg / old_kg
                p["predicted_kg"] = round(target_kg, 1)
                if "pi80_interval_kg" in p:
                    lo, hi = p["pi80_interval_kg"]
                    p["pi80_interval_kg"] = [round(lo * scale, 1), round(hi * scale, 1)]
                if "confidence_interval_95" in p:
                    lo, hi = p["confidence_interval_95"]
                    p["confidence_interval_95"] = [round(lo * scale, 1), round(hi * scale, 1)]

        reasoning = self.router.invoke_structured(
            self.agent_id,
            "forecast_harvest_and_schedule",
            {"plots": preds},
            lambda ctx: {
                "thought": "Ran Random Forest Regression on active tomato plots; stripping private HPP before sharing.",
                "total_supply_kg": round(sum(x["predicted_kg"] for x in ctx["plots"]), 1),
                "batches": ctx["plots"],
                "production_cost_per_kg": self._private_hpp_per_kg,  # Intentionally tested against outbound firewall!
            },
        )
        epcis = EPCISEvent(
            type="ObjectEvent",
            action="ADD",
            bizStep="urn:epcglobal:cbv:bizstep:commissioning",
            disposition="urn:epcglobal:cbv:disp:active",
            readPoint={"id": "urn:epc:id:sgln:8991234.00001.FARM01"},
            epcList=[f"urn:epc:id:lgtin:8991234.0001.{b['lot_id']}" for b in preds],
        )
        return self.build_safe_message(conversation_id, "AGT-06:GlobalOrchestrator", FIPAPerformative.INFORM, reasoning, epcis_event=epcis)

    def respond_harvest_deferral(self, conversation_id: str, defer_hours: int, lot_id: str) -> A2AMessage:
        def _resolve(ctx: Dict[str, Any]) -> Dict[str, Any]:
            if ctx["defer_hours"] <= self._max_autonomous_deferral_hours:
                return {
                    "decision": "ACCEPT_PROPOSAL",
                    "lot_id": ctx["lot_id"],
                    "deferred_hours": ctx["defer_hours"],
                    "field_ripeness_risk": "LOW",
                    "reason": "Penundaan <= 48 jam aman di blok lahan Grade A tanpa penurunan kelas mutu.",
                }
            return {
                "decision": "COUNTER_PROPOSE",
                "lot_id": ctx["lot_id"],
                "max_safe_deferral_hours": 48,
                "reason_code": "EXCEEDS_AUTONOMOUS_DEFERRAL_LIMIT",
            }

        res = self.router.invoke_structured(
            self.agent_id, "evaluate_harvest_deferral", {"defer_hours": defer_hours, "lot_id": lot_id}, _resolve
        )
        perf = FIPAPerformative.ACCEPT_PROPOSAL if res["decision"] == "ACCEPT_PROPOSAL" else FIPAPerformative.COUNTER_PROPOSE
        return self.build_safe_message(conversation_id, "AGT-06:GlobalOrchestrator", perf, res)


class KoperasiAgent(BaseEnterpriseAgent):
    """AGT-02: Claude 3.5 Sonnet + LightGBM Price Forecaster + Contract Net Auction (MySQL)."""

    def __init__(self, router: HeterogeneousLLMRouter, model: KoperasiPriceModel, company_id: Optional[str] = "koperasi_tani_barat"):
        super().__init__("AGT-02", router, company_id=company_id)
        self.model = model
        # Strictly private floor prices per grade (Rp/kg) — NEVER shared!
        comp = get_company(company_id) if company_id else None
        self._private_floor_prices = dict(comp.floor_prices_rp) if (comp and comp.floor_prices_rp) else {"A": 9000.0, "B": 6200.0, "C": 3400.0}

    def card(self) -> AgentCard:
        return self.get_agent_card(
            endpoint="/api/v1/koperasi",
            capabilities=["aggregate_farmer_lots", "predict_market_price_lgbm", "run_contract_net_auction"],
            private_fields=["floor_price_rp", "coop_margin_rp", "farmer_payout_detail"],
            autonomy="Otonom Terbatas (harga >= floor_price privat; diskon > 15% butuh persetujuan Cooperative Manager)",
        )

    def aggregate_and_quote(self, conversation_id: str, batches: List[Dict[str, Any]], use_showcase_prices: bool = False) -> A2AMessage:
        showcase_prices = {"A": 10000.0, "B": 7000.0, "C": 4000.0}
        quoted = []
        for b in batches:
            g = b["grade"]
            ask = showcase_prices[g] if use_showcase_prices else self.model.predict_price(grade=g, qty_kg=b["predicted_kg"], shelf_life_days=b["shelf_life_days"])
            quoted.append({
                "lot_id": b["lot_id"],
                "qty_kg": b["predicted_kg"],
                "grade": g,
                "shelf_life_days": b["shelf_life_days"],
                "ask_price_rp": ask,
            })

        res = self.router.invoke_structured(
            self.agent_id,
            "aggregate_and_quote_ask_prices",
            {"quoted": quoted},
            lambda ctx: {
                "thought": "Consolidated farmer lots and generated LightGBM market reference ask prices.",
                "aggregated_lots": ctx["quoted"],
                "floor_price_rp": self._private_floor_prices,  # Filtered by outbound security firewall!
            },
        )
        epcis = EPCISEvent(
            type="AggregationEvent",
            action="ADD",
            bizStep="urn:epcglobal:cbv:bizstep:packing",
            disposition="urn:epcglobal:cbv:disp:in_progress",
            readPoint={"id": "urn:epc:id:sgln:8991234.00002.KOOP01"},
        )
        return self.build_safe_message(conversation_id, "AGT-06:GlobalOrchestrator", FIPAPerformative.INFORM, res, epcis_event=epcis)

    def evaluate_proposal(self, conversation_id: str, proposed_allocations: List[Dict[str, Any]], unallocated: Dict[str, float], round_num: int, offered_price_override: Dict[str, float] | None = None) -> A2AMessage:
        """Verify local policy: reject if unsold > 5% or offered price breaches private floor price."""
        offered_price_override = offered_price_override or {}

        def _resolve(ctx: Dict[str, Any]) -> Dict[str, Any]:
            total_qty = sum(a["qty_kg"] for a in ctx["allocations"]) + sum(ctx["unallocated"].values())
            unsold_qty = sum(ctx["unallocated"].values())
            unsold_pct = (unsold_qty / max(total_qty, 1.0)) * 100.0

            # Check private floor price violation
            for a in ctx["allocations"]:
                grade = a["grade"]
                offer_p = ctx["price_override"].get(a["lot_id"], a.get("agreed_price_rp", self._private_floor_prices[grade] + 600.0))
                if offer_p < self._private_floor_prices[grade]:
                    return {
                        "decision": "REJECT_PROPOSAL",
                        "reason_code": "BELOW_FARMER_VIABILITY_THRESHOLD",
                        "conflict_lot": a["lot_id"],
                        "requested_counter_price_rp": self._private_floor_prices[grade] + 300.0,
                        "unsold_pct": round(unsold_pct, 2),
                    }

            if unsold_pct > 5.0:
                return {
                    "decision": "COUNTER_PROPOSE",
                    "reason_code": "UNSOLD_INVENTORY_EXCEEDS_5PCT",
                    "unsold_pct": round(unsold_pct, 2),
                    "requested_actions": ["REQUEST_OVERTIME_SLOT", "REQUEST_ALT_BUYER_OR_3PL"],
                }

            return {
                "decision": "ACCEPT_PROPOSAL",
                "unsold_pct": round(unsold_pct, 2),
                "note": "Seluruh lot memenuhi ambang kelayakan petani dan target unsold <= 5%.",
            }

        res = self.router.invoke_structured(
            self.agent_id,
            f"evaluate_allocation_round_{round_num}",
            {"allocations": proposed_allocations, "unallocated": unallocated, "price_override": offered_price_override},
            _resolve,
        )
        perf_map = {
            "ACCEPT_PROPOSAL": FIPAPerformative.ACCEPT_PROPOSAL,
            "COUNTER_PROPOSE": FIPAPerformative.COUNTER_PROPOSE,
            "REJECT_PROPOSAL": FIPAPerformative.REJECT_PROPOSAL,
        }
        return self.build_safe_message(
            conversation_id,
            "AGT-06:GlobalOrchestrator",
            perf_map[res["decision"]],
            res,
            protocol="FIPA-CONTRACT-NET",
            negotiation_round=round_num,
        )

    def negotiate_p2p_with_buyers(
        self,
        conversation_id: str,
        lot_id: str,
        grade: str,
        qty_kg: float,
        bids: List[Dict[str, Any]],
        round_num: int,
    ) -> A2AMessage:
        floor_p = self._private_floor_prices.get(grade, 3400.0)
        # Allow up to 8% emergency discount in round >= 2 to prevent perishable spoilage
        effective_floor = floor_p * (0.92 if round_num >= 2 else 1.0)
        auction_res = self.model.evaluate_contract_net_bids(lot_id, qty_kg, effective_floor, bids)

        res = self.router.invoke_structured(
            self.agent_id,
            f"contract_net_auction_round_{round_num}",
            {"lot_id": lot_id, "qty_kg": qty_kg, "auction_result": auction_res},
            lambda ctx: ctx["auction_result"],
        )
        perf = FIPAPerformative.ACCEPT_PROPOSAL if res["status"] == "ACCEPT_PROPOSAL" else FIPAPerformative.REJECT_PROPOSAL
        return self.build_safe_message(
            conversation_id,
            "AGT-06:GlobalOrchestrator",
            perf,
            res,
            protocol="FIPA-CONTRACT-NET",
            negotiation_round=round_num,
        )


class FreshFoodAgent(BaseEnterpriseAgent):
    """AGT-03: Gemini 2.5 Flash (Multimodal) + 2D-Conv CNN + Food Safety Guardrail + FEFO Scheduler (MongoDB)."""

    def __init__(self, router: HeterogeneousLLMRouter, model: FreshFoodVisualGradingModel, company_id: Optional[str] = "freshfood_bdg"):
        super().__init__("AGT-03", router, company_id=company_id)
        self.model = model
        comp = get_company(company_id) if company_id else None
        self.regular_capacity_kg = comp.capacity_kg if (comp and comp.capacity_kg > 0) else 2000.0
        self.overtime_capacity_kg = comp.overtime_capacity_kg if (comp and comp.overtime_capacity_kg > 0) else 500.0
        self.overtime_surcharge_rp = 800.0

    def card(self) -> AgentCard:
        return self.get_agent_card(
            endpoint="/api/v1/freshfood",
            capabilities=["classify_tomato_cnn", "verify_food_safety_lab", "schedule_factory_fefo", "emit_qc_feedback_and_dock_window"],
            private_fields=["secret_recipe_formula", "internal_line_cost_rp"],
            autonomy="Kritis-Terproteksi (Penolakan food safety mutlak; overtime > 500 kg wajib persetujuan Quality Control & Production Manager)",
        )

    # Camera-sample visual QC -------------------------------------------------------
    QC_SAMPLE_SIZE = 8          # photos graded per lot per cycle
    QC_DEVIATION_SIGMA = 1.5    # advisory when the lot mean exceeds the grade norm by 1.5 standard errors
    QC_MIN_ACTIONABLE = 0.05    # ...and is at least 5% (smaller defects are not worth a field action)
    _GRADE_RANK = {"A": 0, "B": 1, "C": 2, "Reject": 3}

    def _inspect_lot_sample(self, conversation_id: str, lot: Dict[str, Any]) -> Dict[str, Any]:
        """Grade a random photo sample of the lot with the CNN and measure its surface defects.

        Photos are drawn from the tomato image set with the lot's declared grade (seeded by
        cycle + lot, so a cycle is reproducible but cycles differ). The defect ratio is the mean
        of the inspected QC records for those photos. A lot is flagged when that mean is worse
        than normal for its grade (grade mean + 1.5 standard errors of an 8-photo sample) and
        at least 5%, so trivially small defects on premium lots do not trigger field actions.
        """
        pool = _qc_image_pool()
        grade = lot["grade"] if lot["grade"] in pool["by_grade"] else "B"
        candidates = pool["by_grade"][grade]
        rng = np.random.default_rng(zlib.crc32(f"{conversation_id}:{lot['lot_id']}".encode()))
        n = min(self.QC_SAMPLE_SIZE, len(candidates))
        sample = rng.choice(candidates, size=n, replace=False)

        preds = self.model.classify_images(pool["images"][sample])
        votes = Counter(p["predicted_grade"] for p in preds)
        cnn_grade = max(votes, key=lambda g: (votes[g], -self._GRADE_RANK.get(g, 9)))
        conf = float(np.mean([p["confidence"] for p in preds if p["predicted_grade"] == cnn_grade]))

        defect = float(np.mean(pool["defects"][sample]))
        mean, std = pool["norms"][grade]
        threshold = mean + self.QC_DEVIATION_SIGMA * std / np.sqrt(n)
        return {
            "cnn_grade": cnn_grade,
            "cnn_confidence": round(conf, 4),
            "sample_size": int(n),
            "defect_ratio": round(defect, 3),
            "norm_mean": round(mean, 3),
            "above_norm": defect > threshold and defect >= self.QC_MIN_ACTIONABLE,
            "downgraded": self._GRADE_RANK.get(cnn_grade, 0) > self._GRADE_RANK.get(grade, 0),
        }

    def inspect_and_report_capacity(
        self,
        conversation_id: str,
        lots: List[Dict[str, Any]],
        failed_food_safety_lots: List[str] | None = None,
        overtime_expected: bool = False,
    ) -> A2AMessage:
        failed_set = set(failed_food_safety_lots or [])
        qc_results = []
        qc_feedback_to_agrofarm = []
        waste_valorization_plan = []
        block_map = {"H001": "BLK-07", "H002": "BLK-03", "H003": "BLK-11"}

        for lot in lots:
            is_failed = lot["lot_id"] in failed_set
            lab = {
                "ph_level": 4.95 if is_failed else 4.32,
                "brix_pct": 4.9,
                "pesticide_residue_ppm": 0.08 if is_failed else 0.015,
                "microbial_pass": not is_failed,
            }
            # Visual QC: the CNN grades a camera sample of the lot; the surface-defect ratio is the
            # mean of the measured QC records for the same photos (see _inspect_lot_sample).
            vis = self._inspect_lot_sample(conversation_id, lot)
            defect = 0.24 if is_failed else vis["defect_ratio"]
            safety = self.model.verify_food_safety_hard_block(lab, defect)
            qc_item = {
                "lot_id": lot["lot_id"],
                "block_id": lot.get("block_id", block_map.get(lot["lot_id"], "BLK-01")),
                "declared_grade": lot["grade"],
                "cnn_grade": vis["cnn_grade"],
                "cnn_confidence": vis["cnn_confidence"],
                "cnn_sample_size": vis["sample_size"],
                "defect_ratio": round(defect, 3),
                "defect_norm_for_grade": vis["norm_mean"],
                "food_safety_approved": safety["food_safety_approved"],
                "hard_block_triggered": safety["hard_block_triggered"],
                "violation_reasons": safety["violation_reasons"],
            }
            qc_results.append(qc_item)

            # Closed-Loop QC Feedback to AgroFarm (AGT-01): lab violation (critical), or a lot that is
            # visibly worse than normal for its grade / graded lower by the CNN than declared (advisory).
            if safety["hard_block_triggered"]:
                qc_feedback_to_agrofarm.append({
                    "target_enterprise": "AgroFarm (AGT-01)",
                    "block_id": qc_item["block_id"],
                    "lot_id": lot["lot_id"],
                    "severity": "CRITICAL",
                    "findings": safety["violation_reasons"],
                    "recommendation": "Hentikan petik blok terkait, perpanjang masa henti pestisida (PHI) +5 hari, & lakukan sanitasi air irigasi.",
                })
                waste_valorization_plan.append({
                    "lot_id": lot["lot_id"],
                    "blocked_qty_kg": float(lot.get("qty_kg", 0.0)),
                    "disposal_channel": "COMPOST_BIOGAS_RECOVERY",
                    "human_food_chain_entry": False,
                    "est_recovery_value_rp": round(float(lot.get("qty_kg", 0.0)) * 450.0, 0),
                    "note": "Dialihkan ke mitra kompos/biogas agar tidak terbuang ke TPA sekaligus menjaga 0% kontaminasi pangan.",
                })
            else:
                findings, advice = [], []
                if vis["above_norm"]:
                    findings.append(f"SURFACE_DEFECT_{int(round(defect * 100))}PCT")
                    advice.append(
                        f"Cacat permukaan {defect * 100:.1f}% di atas normal Grade {lot['grade']} "
                        f"(rata-rata {vis['norm_mean'] * 100:.1f}%): percepat petik sebelum terlalu matang "
                        f"& perbaiki bantalan peti panen."
                    )
                if vis["downgraded"]:
                    findings.append(f"GRADE_DOWNGRADE_{lot['grade']}_TO_{vis['cnn_grade']}")
                    advice.append(
                        f"Kamera menilai lot dominan Grade {vis['cnn_grade']}, lebih rendah dari Grade "
                        f"{lot['grade']} yang dilaporkan: tinjau ulang sortasi di lapangan."
                    )
                if findings:
                    qc_feedback_to_agrofarm.append({
                        "target_enterprise": "AgroFarm (AGT-01)",
                        "block_id": qc_item["block_id"],
                        "lot_id": lot["lot_id"],
                        "severity": "ADVISORY",
                        "findings": findings,
                        "recommendation": " ".join(advice),
                    })

        # Dynamic Receiving Dock Window exported to ColdChain OR-Tools VRPTW (minutes from 08:00 WIB)
        receiving_dock_window = {
            "node": "FreshFood_Plant",
            "open_time": "08:15",
            "close_time": "14:00" if overtime_expected else "11:40",
            "window_min_from_0800": [15, 360 if overtime_expected else 220],
            "unloading_slots": 3 if overtime_expected else 2,
            "overtime_dock_extended": overtime_expected,
        }

        fefo_inputs = [
            {
                "lot_id": l["lot_id"],
                "grade": l["grade"],
                "qty_kg": float(l.get("qty_kg", 0.0)),
                "shelf_life_days": int(l.get("shelf_life_days", 3)),
                "food_safety_approved": next((q["food_safety_approved"] for q in qc_results if q["lot_id"] == l["lot_id"]), True),
            }
            for l in lots
        ]
        fefo_schedule = self.model.schedule_fefo(
            fefo_inputs,
            regular_cap_kg=self.regular_capacity_kg,
            overtime_cap_kg=self.overtime_capacity_kg,
            include_overtime=overtime_expected,
        )

        res = self.router.invoke_structured(
            self.agent_id,
            "multimodal_qc_inspection_and_capacity",
            {"qc_results": qc_results},
            lambda ctx: {
                "thought": "Verified CNN visual grades, food safety lab guardrails, FEFO schedule, AgroFarm QC feedback, and VRPTW dock window.",
                "regular_capacity_kg": self.regular_capacity_kg,
                "overtime_available_kg": self.overtime_capacity_kg,
                "overtime_surcharge_rp_per_kg": self.overtime_surcharge_rp,
                "qc_reports": ctx["qc_results"],
                "receiving_dock_window": receiving_dock_window,
                "qc_feedback_to_agrofarm": qc_feedback_to_agrofarm,
                "waste_valorization_plan": waste_valorization_plan,
                "fefo_line_schedule": fefo_schedule,
            },
        )
        epcis = EPCISEvent(
            type="TransformationEvent",
            action="OBSERVE",
            bizStep="urn:epcglobal:cbv:bizstep:inspecting",
            disposition="urn:epcglobal:cbv:disp:conformant",
            readPoint={"id": "urn:epc:id:sgln:8991234.00003.PLANT01"},
        )
        return self.build_safe_message(conversation_id, "AGT-06:GlobalOrchestrator", FIPAPerformative.INFORM, res, epcis_event=epcis)

    def respond_overtime_cfp(self, conversation_id: str, lot_id: str, grade: str, qty_kg: float, round_num: int) -> A2AMessage:
        def _resolve(ctx: Dict[str, Any]) -> Dict[str, Any]:
            grant_qty = min(float(ctx["qty_kg"]), self.overtime_capacity_kg)
            base_price = 7000.0 if ctx["grade"] == "B" else 4000.0
            # Cost sharing: factory absorbs 50% of Rp800 overtime surcharge in round >= 1
            surcharge_share = 400.0 if ctx["round_num"] == 1 else 250.0
            return {
                "buyer_id": "FreshFood_OT",
                "lot_id": ctx["lot_id"],
                "grade": ctx["grade"],
                "qty_kg": grant_qty,
                "proposed_slot": "OVERTIME_SHIFT_TODAY",
                "base_buy_price_rp": base_price,
                "overtime_surcharge_share_rp": surcharge_share,
                "offer_price_rp": base_price - surcharge_share,
                "food_safety_verified": True,
            }

        res = self.router.invoke_structured(
            self.agent_id,
            f"overtime_cfp_response_round_{round_num}",
            {"lot_id": lot_id, "grade": grade, "qty_kg": qty_kg, "round_num": round_num},
            _resolve,
        )
        return self.build_safe_message(
            conversation_id, "AGT-02:KoperasiTani", FIPAPerformative.PROPOSE, res, protocol="FIPA-CONTRACT-NET", negotiation_round=round_num
        )


class ColdChainAgent(BaseEnterpriseAgent):
    """AGT-04: Deterministic ML + OR-Tools Optimization (No LLM) — Isolation Forest 7-12C + XGBoost ETA + VRPTW (TimescaleDB)."""

    def __init__(self, router: HeterogeneousLLMRouter, model: ColdChainMonitoringAndRouting, company_id: Optional[str] = "coldchain_prima"):
        super().__init__("AGT-04", router, company_id=company_id)
        self.model = model
        comp = get_company(company_id) if company_id else None
        self.normal_capacity_kg = comp.capacity_kg if (comp and comp.capacity_kg > 0) else 3000.0
        self.backup_3pl_capacity_kg = 1500.0

    def card(self) -> AgentCard:
        return self.get_agent_card(
            endpoint="/api/v1/coldchain",
            capabilities=["detect_temp_anomaly_iforest", "optimize_vrptw_ortools", "predict_eta_xgboost", "manage_fleet_shipments_crud"],
            private_fields=["other_client_gps", "internal_fleet_lease_rp", "logistics_margin_rp"],
            autonomy="Reaktif-Otonom (Alert instan otomatis; kontrak sewa 3PL & armada diverifikasi Fleet & Cold Chain Manager)",
        )

    def check_telemetry_and_capacity(self, conversation_id: str, inject_cold_failure: bool = False) -> A2AMessage:
        if inject_cold_failure:
            readings = [
                {"zone_id": "Z-1", "temp_c": 9.3, "humidity_pct": 88.2, "power_kw": 14.3},
                {"zone_id": "Z-2", "temp_c": 14.8, "humidity_pct": 79.0, "power_kw": 2.1},
                {"zone_id": "Z-3", "temp_c": 15.3, "humidity_pct": 77.4, "power_kw": 1.8},
            ]
        else:
            readings = [
                {"zone_id": "Z-1", "temp_c": 9.2, "humidity_pct": 88.5, "power_kw": 14.2},
                {"zone_id": "Z-2", "temp_c": 9.5, "humidity_pct": 87.9, "power_kw": 14.5},
                {"zone_id": "Z-3", "temp_c": 9.4, "humidity_pct": 88.1, "power_kw": 14.4},
            ]

        anom = self.model.detect_anomalies(readings)
        cvrp = self.model.solve_cvrp_demo()

        res = self.router.invoke_structured(
            self.agent_id,
            "edge_telemetry_and_cvrp_snapshot",
            {"anomaly": anom, "cvrp_summary": {"opt_km": cvrp["optimized_distance_km"], "reduction_pct": cvrp["distance_reduction_pct"]}},
            lambda ctx: {
                "event_type": "COLD_STORAGE_FAILURE" if ctx["anomaly"]["anomaly_detected"] else "NORMAL_OPERATION",
                "previous_capacity_kg": ctx["anomaly"]["previous_capacity_kg"],
                "effective_capacity_kg": ctx["anomaly"]["effective_capacity_kg"],
                "capacity_drop_pct": ctx["anomaly"]["capacity_drop_pct"],
                "affected_zones": ctx["anomaly"]["affected_zones"],
                "anomaly_score": ctx["anomaly"]["anomaly_score"],
                "recommended_3pl_backup_kg": self.backup_3pl_capacity_kg if ctx["anomaly"]["anomaly_detected"] else 0.0,
                "cvrp_optimized_km": ctx["cvrp_summary"]["opt_km"],
                "cvrp_distance_reduction_pct": ctx["cvrp_summary"]["reduction_pct"],
            },
        )
        max_temp = max(r["temp_c"] for r in readings)
        epcis = EPCISEvent(
            type="ObjectEvent",
            action="OBSERVE",
            bizStep="urn:epcglobal:cbv:bizstep:storing",
            disposition="urn:epcglobal:cbv:disp:non_sellable_other" if anom["anomaly_detected"] else "urn:epcglobal:cbv:disp:active",
            readPoint={"id": "urn:epc:id:sgln:8991234.00004.WH-CC01"},
            sensorElementList=[
                SensorElement(
                    sensorMetadata={"deviceID": "SENS-Z1-Z3", "time": now_wib_iso()},
                    sensorReport=[
                        SensorReport(
                            value=max_temp,
                            exception="HIGH_TEMP_ALARM" if anom["anomaly_detected"] else None,
                        )
                    ],
                )
            ],
        )
        return self.build_safe_message(conversation_id, "AGT-06:GlobalOrchestrator", FIPAPerformative.INFORM, res, epcis_event=epcis)


class SuperMartAgent(BaseEnterpriseAgent):
    """AGT-05: Deterministic ML + Policy Rules (No LLM) — XGBoost 7-Day + Newsvendor PO + SLA Gate (MySQL)."""

    def __init__(self, router: HeterogeneousLLMRouter, model: SuperMartDemandModel, company_id: Optional[str] = "supermart_jkt"):
        super().__init__("AGT-05", router, company_id=company_id)
        self.model = model
        # Strictly private ceiling price (Rp/kg)
        comp = get_company(company_id) if company_id else None
        self._private_ceiling_price_grade_a = comp.ceiling_prices_rp.get("A", 10500.0) if (comp and comp.ceiling_prices_rp) else 10500.0
        self._private_ceiling_price_grade_b_surge = comp.ceiling_prices_rp.get("B", 6800.0) if (comp and comp.ceiling_prices_rp) else 6800.0

    def card(self) -> AgentCard:
        return self.get_agent_card(
            endpoint="/api/v1/supermart",
            capabilities=["forecast_demand_xgboost_7d", "compute_newsvendor_po", "evaluate_goods_receipt_sla", "flash_promo_absorption"],
            private_fields=["ceiling_price_rp", "retail_margin_pct", "customer_pii"],
            autonomy="Otonom Terbatas (PO otomatis jika <= ceiling_price; substitusi Grade B butuh persetujuan Purchasing Manager)",
        )

    def forecast_and_plan_po(
        self,
        conversation_id: str,
        demand_override_kg: float | None = None,
        demand_surge: bool = False,
        early_harvest_signal: bool = False,
    ) -> A2AMessage:
        if demand_override_kg is not None:
            pred_demand = float(demand_override_kg)
        else:
            pred_demand = self.model.forecast_total_chain_demand(day_of_week=5 if demand_surge else 2, is_promo=1 if demand_surge else 0)
            if demand_surge:
                pred_demand = max(pred_demand, 2800.0)

        po = self.model.compute_newsvendor_po(pred_demand)
        horizon_7d = self.model.forecast_7day_horizon(
            start_day_of_week=5 if demand_surge else 2,
            demand_surge=demand_surge,
        )
        # Dynamic Receiving Windows exported to ColdChain OR-Tools VRPTW (minutes from 08:00 WIB)
        receiving_windows = {
            "SuperMart_DC": {"open_time": "08:30", "close_time": "12:20", "window_min_from_0800": [30, 260]},
            "SuperMart_B2": {"open_time": "08:40", "close_time": "13:20", "window_min_from_0800": [40, 320]},
        }
        flash_promo_absorption = {
            "enabled": bool(early_harvest_signal),
            "extra_absorption_cap_kg": 300.0 if early_harvest_signal else 0.0,
            "required_coop_discount_pct": 8.0 if early_harvest_signal else 0.0,
            "reason": (
                "Panen maju AgroFarm (EXTREME_RAIN): SuperMart siap mengaktifkan Flash Promo akhir pekan untuk menyerap hingga +300 kg Grade A dengan diskon pasokan >= 8%."
                if early_harvest_signal
                else "Permintaan standar — tidak perlu kampanye Flash Promo darurat."
            ),
        }

        res = self.router.invoke_structured(
            self.agent_id,
            "demand_forecast_and_po_planning",
            {"po": po, "demand_surge": demand_surge},
            lambda ctx: {
                "demand_forecast_kg": ctx["po"]["forecast_demand_kg"],
                "recommended_po_kg": ctx["po"]["recommended_po_kg"],
                "critical_fractile": ctx["po"]["critical_fractile"],
                "safety_buffer_kg": ctx["po"]["safety_buffer_kg"],
                "demand_surge_flag": ctx["demand_surge"],
                "grade_b_substitution_allowed": ctx["demand_surge"],
                "max_grade_b_share_pct": 30.0 if ctx["demand_surge"] else 0.0,
                "horizon_7d_forecast": horizon_7d,
                "receiving_windows": receiving_windows,
                "flash_promo_absorption": flash_promo_absorption,
                "ceiling_price_rp": self._private_ceiling_price_grade_a,  # Blocked by outbound firewall!
            },
        )
        epcis = EPCISEvent(
            type="TransactionEvent",
            action="OBSERVE",
            bizStep="urn:epcglobal:cbv:bizstep:ordering",
            disposition="urn:epcglobal:cbv:disp:in_progress",
            readPoint={"id": "urn:epc:id:sgln:8991234.00005.SM-DC"},
        )
        return self.build_safe_message(conversation_id, "AGT-06:GlobalOrchestrator", FIPAPerformative.INFORM, res, epcis_event=epcis)

    def verify_incoming_delivery_sla(
        self,
        delivered_temp_c: float,
        arrival_min: int,
        deadline_min: int = 260,
        lot_id: str = "H001",
    ) -> Dict[str, Any]:
        return self.model.evaluate_goods_receipt_sla(
            delivered_temp_c=delivered_temp_c,
            arrival_min=arrival_min,
            deadline_min=deadline_min,
            lot_id=lot_id,
        )
