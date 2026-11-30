"""Global Optimization Engine: MILP Solver (PuLP/CBC) with FEFO Shelf-Life Spoilage Penalty (Bab 6.2)."""
from __future__ import annotations

import time
from typing import Any, Dict, List

import pulp

from src.protocols.fipa_epcis import HarvestBatch

CHANNELS = ["SuperMart", "FreshFood_Reg", "FreshFood_OT", "ColdStorage", "Partner3PL", "AltBuyer"]


def solve_milp_fefo(
    batches: List[HarvestBatch],
    demand_supermart_kg: float = 2000.0,
    cap_freshfood_reg_kg: float = 2000.0,
    cap_freshfood_ot_kg: float = 500.0,
    cap_cold_storage_kg: float = 3000.0,
    cap_3pl_kg: float = 0.0,
    cap_alt_buyer_kg: float = 0.0,
    allow_grade_b_to_supermart: bool = False,
    allow_overtime: bool = True,
    allow_3pl: bool = False,
    overtime_fixed_cost_rp: float = 250000.0,
    thirdpl_fixed_cost_rp: float = 400000.0,
    base_spoilage_penalty_rp: float = 18000.0,
) -> Dict[str, Any]:
    """Implements exact MILP-FEFO equations from Bab 6.2 using PuLP CBC solver."""
    t0 = time.perf_counter()

    prob = pulp.LpProblem("AgriChain_Global_MILP_FEFO", pulp.LpMaximize)

    # Decision variables
    x = {
        (b.lot_id, j): pulp.LpVariable(f"x_{b.lot_id}_{j}", lowBound=0, cat="Continuous")
        for b in batches
        for j in CHANNELS
    }
    u = {b.lot_id: pulp.LpVariable(f"u_{b.lot_id}", lowBound=0, cat="Continuous") for b in batches}
    z_ot = pulp.LpVariable("z_overtime", cat="Binary")
    z_3pl = pulp.LpVariable("z_3pl", cat="Binary")

    # Economic revenue r_ij and cost c_ij per kg (realistic Indonesian tomato supply chain Rp/kg)
    # Costs include production/acquisition + processing + storage + transport
    def rev_cost(b: HarvestBatch, j: str) -> tuple[float, float]:
        if j == "SuperMart":
            r = 14500.0 if b.grade == "A" else 11200.0  # 20% discount if Grade B substituted during surge
            c = 5000.0 + 420.0                          # farm prod + direct refrigerated haul
        elif j == "FreshFood_Reg":
            r = 11500.0 if b.grade == "B" else (9200.0 if b.grade == "C" else 12000.0)
            c = 4700.0 + 1800.0 + 300.0                 # prod + processing + haul
        elif j == "FreshFood_OT":
            r = 11500.0 if b.grade == "B" else (9200.0 if b.grade == "C" else 12000.0)
            c = 4700.0 + 2600.0 + 300.0                 # +Rp800/kg overtime surcharge
        elif j == "ColdStorage":
            # Stored for D+1 processing/sale (retains value minus storage holding cost)
            r = 10800.0 if b.grade == "B" else 13500.0
            c = 4800.0 + 1800.0 + 650.0 + 380.0         # prod + D+1 proc + cold storage + 2-leg transport
        elif j == "Partner3PL":
            r = 10600.0 if b.grade == "B" else 13200.0
            c = 4800.0 + 1800.0 + 1150.0 + 620.0        # higher 3PL storage + longer transport
        else:  # AltBuyer (secondary wholesale market)
            r = 8500.0 if b.grade == "A" else (6400.0 if b.grade == "B" else 4300.0)
            c = 4600.0 + 480.0
        return r, c

    # Objective function (Eq 6.1): Maximize Net Ecosystem Value - FEFO spoilage penalty - fixed activation costs
    obj_terms = []
    for b in batches:
        for j in CHANNELS:
            r_ij, c_ij = rev_cost(b, j)
            obj_terms.append((r_ij - c_ij) * x[(b.lot_id, j)])
        sl = max(1, b.shelf_life_days)
        obj_terms.append(-(base_spoilage_penalty_rp / sl) * u[b.lot_id])

    obj_terms.append(-overtime_fixed_cost_rp * z_ot)
    obj_terms.append(-thirdpl_fixed_cost_rp * z_3pl)
    prob += pulp.lpSum(obj_terms), "Global_Net_Ecosystem_Value"

    # Constraints
    M = 1e6
    for b in batches:
        # (1) Mass conservation
        prob += pulp.lpSum(x[(b.lot_id, j)] for j in CHANNELS) + u[b.lot_id] == b.qty_kg, f"Mass_{b.lot_id}"

        # (2) Grade & Food Safety compatibility (Hard Block if not food_safety_approved)
        s_i = 1 if b.food_safety_approved else 0
        for j in CHANNELS:
            if j == "SuperMart":
                a_ij = 1 if (b.grade == "A" or (allow_grade_b_to_supermart and b.grade == "B")) else 0
            elif j in ("FreshFood_Reg", "FreshFood_OT"):
                a_ij = 1 if b.grade in ("B", "C") else 0
            elif j in ("ColdStorage", "Partner3PL"):
                a_ij = 1 if b.grade in ("A", "B") else 0
            else:  # AltBuyer
                a_ij = 1 if b.grade in ("A", "B", "C") else 0

            prob += x[(b.lot_id, j)] <= M * a_ij * s_i, f"Compat_{b.lot_id}_{j}"

        # (6) FEFO transit storage ban: SL_i <= 2 MUST NOT sit in ColdStorage or 3PL
        if b.shelf_life_days <= 2:
            prob += x[(b.lot_id, "ColdStorage")] + x[(b.lot_id, "Partner3PL")] == 0, f"FEFO_NoTransit_{b.lot_id}"

    # (3) SuperMart demand cap
    prob += pulp.lpSum(x[(b.lot_id, "SuperMart")] for b in batches) <= demand_supermart_kg, "Cap_SuperMart"
    # If Grade B substitution allowed during surge, cap Grade B at <= 30% of SuperMart demand (System Prompt AGT-05)
    if allow_grade_b_to_supermart:
        prob += (
            pulp.lpSum(x[(b.lot_id, "SuperMart")] for b in batches if b.grade == "B") <= 0.30 * demand_supermart_kg,
            "Cap_SuperMart_GradeB_30pct",
        )

    # (4) FreshFood regular & overtime capacities
    prob += pulp.lpSum(x[(b.lot_id, "FreshFood_Reg")] for b in batches) <= cap_freshfood_reg_kg, "Cap_FF_Reg"
    ot_cap = cap_freshfood_ot_kg if allow_overtime else 0.0
    prob += pulp.lpSum(x[(b.lot_id, "FreshFood_OT")] for b in batches) <= ot_cap * z_ot, "Cap_FF_OT"

    # (5) ColdChain dynamic storage & 3PL capacities
    prob += pulp.lpSum(x[(b.lot_id, "ColdStorage")] for b in batches) <= cap_cold_storage_kg, "Cap_ColdStorage"
    tpl_cap = cap_3pl_kg if allow_3pl else 0.0
    prob += pulp.lpSum(x[(b.lot_id, "Partner3PL")] for b in batches) <= tpl_cap * z_3pl, "Cap_3PL"

    # Secondary wholesale market cap
    prob += pulp.lpSum(x[(b.lot_id, "AltBuyer")] for b in batches) <= cap_alt_buyer_kg, "Cap_AltBuyer"

    solver = pulp.PULP_CBC_CMD(msg=False)
    status_code = prob.solve(solver)
    solve_ms = (time.perf_counter() - t0) * 1000.0

    allocations: List[Dict[str, Any]] = []
    unallocated: Dict[str, float] = {}
    total_qty = sum(b.qty_kg for b in batches)
    total_loss_kg = 0.0
    total_cost = 0.0
    total_rev = 0.0

    for b in batches:
        u_val = round(float(pulp.value(u[b.lot_id]) or 0.0), 2)
        unallocated[b.lot_id] = u_val
        total_loss_kg += u_val
        for j in CHANNELS:
            val = round(float(pulp.value(x[(b.lot_id, j)]) or 0.0), 2)
            if val > 0.01:
                r_ij, c_ij = rev_cost(b, j)
                total_rev += r_ij * val
                total_cost += c_ij * val
                allocations.append({
                    "lot_id": b.lot_id,
                    "source_company_id": b.company_id,
                    "grade": b.grade,
                    "shelf_life_days": b.shelf_life_days,
                    "channel": j,
                    "qty_kg": val,
                    "unit_cost_rp": c_ij,
                    "unit_revenue_rp": r_ij,
                })

    ot_active = bool(round(float(pulp.value(z_ot) or 0.0)) == 1)
    tpl_active = bool(round(float(pulp.value(z_3pl) or 0.0)) == 1)
    if ot_active:
        total_cost += overtime_fixed_cost_rp
    if tpl_active:
        total_cost += thirdpl_fixed_cost_rp

    sm_fulfilled = sum(a["qty_kg"] for a in allocations if a["channel"] == "SuperMart")
    ff_used = sum(a["qty_kg"] for a in allocations if a["channel"] in ("FreshFood_Reg", "FreshFood_OT"))
    cc_used = sum(a["qty_kg"] for a in allocations if a["channel"] == "ColdStorage")

    flr_pct = (total_loss_kg / max(total_qty, 1.0)) * 100.0
    total_demand_target = demand_supermart_kg + cap_freshfood_reg_kg
    ofr_pct = min(100.0, ((sm_fulfilled + min(ff_used, cap_freshfood_reg_kg)) / max(total_demand_target, 1.0)) * 100.0)

    return {
        "solver_status": pulp.LpStatus[status_code],
        "solve_time_ms": round(solve_ms, 2),
        "allocations": allocations,
        "unallocated_kg": unallocated,
        "total_supply_kg": round(total_qty, 1),
        "total_loss_kg": round(total_loss_kg, 2),
        "food_loss_rate_pct": round(flr_pct, 2),
        "order_fulfillment_rate_pct": round(ofr_pct, 2),
        "total_supply_chain_cost_rp": round(total_cost, 0),
        "total_ecosystem_revenue_rp": round(total_rev, 0),
        "net_ecosystem_profit_rp": round(total_rev - total_cost, 0),
        "overtime_activated": ot_active,
        "third_pl_activated": tpl_active,
        "freshfood_used_kg": round(ff_used, 1),
        "coldstorage_used_kg": round(cc_used, 1),
        "supermart_fulfilled_kg": round(sm_fulfilled, 1),
    }


def solve_multi_company_milp_fefo(
    batches: List[HarvestBatch],
    supermart_demands: Dict[str, float],
    freshfood_reg_caps: Dict[str, float],
    freshfood_ot_caps: Dict[str, float],
    cold_storage_caps: Dict[str, float],
    cap_3pl_kg: float = 0.0,
    cap_alt_buyer_kg: float = 0.0,
    allow_grade_b_to_supermart: bool = False,
    allow_overtime: bool = True,
    allow_3pl: bool = False,
    overtime_fixed_cost_rp: float = 250000.0,
    thirdpl_fixed_cost_rp: float = 400000.0,
    base_spoilage_penalty_rp: float = 18000.0,
) -> Dict[str, Any]:
    """Multi-Company MILP-FEFO supporting multi-supplier & multi-destination split orders.

    Each destination channel is qualified as `<ChannelType>:<company_id>`, allowing
    a single retailer or processor to be fulfilled by multiple farm companies, and a
    single farm batch to be split across multiple processors/retailers.
    """
    t0 = time.perf_counter()
    prob = pulp.LpProblem("AgriChain_MultiCompany_MILP_FEFO", pulp.LpMaximize)

    # Build qualified channels: (channel_key, channel_type, target_company_id)
    channel_specs: List[tuple[str, str, str]] = []
    for cid, cap in supermart_demands.items():
        if cap > 0:
            channel_specs.append((f"SuperMart:{cid}", "SuperMart", cid))
    for cid, cap in freshfood_reg_caps.items():
        if cap > 0:
            channel_specs.append((f"FreshFood_Reg:{cid}", "FreshFood_Reg", cid))
    for cid, cap in freshfood_ot_caps.items():
        if cap > 0:
            channel_specs.append((f"FreshFood_OT:{cid}", "FreshFood_OT", cid))
    for cid, cap in cold_storage_caps.items():
        if cap > 0:
            channel_specs.append((f"ColdStorage:{cid}", "ColdStorage", cid))
    channel_specs.append(("Partner3PL:external_3pl", "Partner3PL", "external_3pl"))
    channel_specs.append(("AltBuyer:wholesale_market", "AltBuyer", "wholesale_market"))

    ch_keys = [ck for ck, _, _ in channel_specs]
    x = {
        (b.lot_id, ck): pulp.LpVariable(f"x_{b.lot_id}_{ck.replace(':', '_')}", lowBound=0, cat="Continuous")
        for b in batches
        for ck in ch_keys
    }
    u = {b.lot_id: pulp.LpVariable(f"u_{b.lot_id}", lowBound=0, cat="Continuous") for b in batches}
    z_ot = {cid: pulp.LpVariable(f"z_ot_{cid}", cat="Binary") for cid in freshfood_ot_caps}
    z_3pl = pulp.LpVariable("z_3pl", cat="Binary")

    def rev_cost(b: HarvestBatch, ch_type: str, target_cid: str) -> tuple[float, float]:
        # Small regional logistics preference (Rp 80/kg) when source & destination share a corridor
        corridor_bonus = 0.0
        if ("lembang" in b.company_id or "garut" in b.company_id) and ("bdg" in target_cid or "segar" in target_cid):
            corridor_bonus = 80.0
        if ch_type == "SuperMart":
            r = 14500.0 if b.grade == "A" else 11200.0
            c = 5000.0 + 420.0 - corridor_bonus
        elif ch_type == "FreshFood_Reg":
            r = 11500.0 if b.grade == "B" else (9200.0 if b.grade == "C" else 12000.0)
            c = 4700.0 + 1800.0 + 300.0 - corridor_bonus
        elif ch_type == "FreshFood_OT":
            r = 11500.0 if b.grade == "B" else (9200.0 if b.grade == "C" else 12000.0)
            c = 4700.0 + 2600.0 + 300.0 - corridor_bonus
        elif ch_type == "ColdStorage":
            r = 10800.0 if b.grade == "B" else 13500.0
            c = 4800.0 + 1800.0 + 650.0 + 380.0 - corridor_bonus
        elif ch_type == "Partner3PL":
            r = 10600.0 if b.grade == "B" else 13200.0
            c = 4800.0 + 1800.0 + 1150.0 + 620.0
        else:
            r = 8500.0 if b.grade == "A" else (6400.0 if b.grade == "B" else 4300.0)
            c = 4600.0 + 480.0
        return r, c

    obj_terms = []
    for b in batches:
        for ck, ch_type, target_cid in channel_specs:
            r_ij, c_ij = rev_cost(b, ch_type, target_cid)
            obj_terms.append((r_ij - c_ij) * x[(b.lot_id, ck)])
        sl = max(1, b.shelf_life_days)
        obj_terms.append(-(base_spoilage_penalty_rp / sl) * u[b.lot_id])
    for cid in freshfood_ot_caps:
        obj_terms.append(-overtime_fixed_cost_rp * z_ot[cid])
    obj_terms.append(-thirdpl_fixed_cost_rp * z_3pl)
    prob += pulp.lpSum(obj_terms), "MultiCompany_Global_Net_Value"

    M = 1e6
    for b in batches:
        prob += pulp.lpSum(x[(b.lot_id, ck)] for ck in ch_keys) + u[b.lot_id] == b.qty_kg, f"Mass_{b.lot_id}"
        s_i = 1 if b.food_safety_approved else 0
        for ck, ch_type, _ in channel_specs:
            if ch_type == "SuperMart":
                a_ij = 1 if (b.grade == "A" or (allow_grade_b_to_supermart and b.grade == "B")) else 0
            elif ch_type in ("FreshFood_Reg", "FreshFood_OT"):
                a_ij = 1 if b.grade in ("B", "C") else 0
            elif ch_type in ("ColdStorage", "Partner3PL"):
                a_ij = 1 if b.grade in ("A", "B") else 0
            else:
                a_ij = 1 if b.grade in ("A", "B", "C") else 0
            prob += x[(b.lot_id, ck)] <= M * a_ij * s_i, f"Compat_{b.lot_id}_{ck.replace(':', '_')}"

        if b.shelf_life_days <= 2:
            transit_keys = [ck for ck, ch_type, _ in channel_specs if ch_type in ("ColdStorage", "Partner3PL")]
            if transit_keys:
                prob += pulp.lpSum(x[(b.lot_id, ck)] for ck in transit_keys) == 0, f"FEFO_NoTransit_{b.lot_id}"

    # Per-company SuperMart demand caps + Grade B 30% cap
    for cid, dem in supermart_demands.items():
        if dem <= 0:
            continue
        ck = f"SuperMart:{cid}"
        prob += pulp.lpSum(x[(b.lot_id, ck)] for b in batches) <= dem, f"Cap_SM_{cid}"
        if allow_grade_b_to_supermart:
            prob += (
                pulp.lpSum(x[(b.lot_id, ck)] for b in batches if b.grade == "B") <= 0.30 * dem,
                f"Cap_SM_GB_{cid}",
            )

    # Per-company FreshFood regular & overtime caps
    for cid, cap in freshfood_reg_caps.items():
        if cap > 0:
            prob += pulp.lpSum(x[(b.lot_id, f"FreshFood_Reg:{cid}")] for b in batches) <= cap, f"Cap_FFReg_{cid}"
    for cid, cap in freshfood_ot_caps.items():
        if cap > 0:
            eff_cap = cap if allow_overtime else 0.0
            prob += pulp.lpSum(x[(b.lot_id, f"FreshFood_OT:{cid}")] for b in batches) <= eff_cap * z_ot[cid], f"Cap_FFOT_{cid}"

    # Per-company ColdStorage caps
    for cid, cap in cold_storage_caps.items():
        if cap > 0:
            prob += pulp.lpSum(x[(b.lot_id, f"ColdStorage:{cid}")] for b in batches) <= cap, f"Cap_CC_{cid}"

    tpl_cap = cap_3pl_kg if allow_3pl else 0.0
    prob += pulp.lpSum(x[(b.lot_id, "Partner3PL:external_3pl")] for b in batches) <= tpl_cap * z_3pl, "Cap_3PL"
    prob += pulp.lpSum(x[(b.lot_id, "AltBuyer:wholesale_market")] for b in batches) <= cap_alt_buyer_kg, "Cap_AltBuyer"

    solver = pulp.PULP_CBC_CMD(msg=False)
    status_code = prob.solve(solver)
    solve_ms = (time.perf_counter() - t0) * 1000.0

    allocations: List[Dict[str, Any]] = []
    unallocated: Dict[str, float] = {}
    company_volumes: Dict[str, float] = {}
    total_qty = sum(b.qty_kg for b in batches)
    total_loss_kg = 0.0
    total_cost = 0.0
    total_rev = 0.0

    for b in batches:
        u_val = round(float(pulp.value(u[b.lot_id]) or 0.0), 2)
        unallocated[b.lot_id] = u_val
        total_loss_kg += u_val
        for ck, ch_type, target_cid in channel_specs:
            val = round(float(pulp.value(x[(b.lot_id, ck)]) or 0.0), 2)
            if val > 0.01:
                r_ij, c_ij = rev_cost(b, ch_type, target_cid)
                total_rev += r_ij * val
                total_cost += c_ij * val
                company_volumes[target_cid] = round(company_volumes.get(target_cid, 0.0) + val, 1)
                company_volumes[b.company_id] = round(company_volumes.get(b.company_id, 0.0) + val, 1)
                allocations.append({
                    "lot_id": b.lot_id,
                    "source_company_id": b.company_id,
                    "target_company_id": target_cid,
                    "grade": b.grade,
                    "shelf_life_days": b.shelf_life_days,
                    "channel": ch_type,
                    "qualified_channel": ck,
                    "qty_kg": val,
                    "unit_cost_rp": c_ij,
                    "unit_revenue_rp": r_ij,
                })

    ot_companies = [cid for cid, var in z_ot.items() if round(float(pulp.value(var) or 0.0)) == 1]
    ot_active = len(ot_companies) > 0
    tpl_active = bool(round(float(pulp.value(z_3pl) or 0.0)) == 1)
    total_cost += len(ot_companies) * overtime_fixed_cost_rp
    if tpl_active:
        total_cost += thirdpl_fixed_cost_rp

    sm_fulfilled = sum(a["qty_kg"] for a in allocations if a["channel"] == "SuperMart")
    ff_used = sum(a["qty_kg"] for a in allocations if a["channel"] in ("FreshFood_Reg", "FreshFood_OT"))
    cc_used = sum(a["qty_kg"] for a in allocations if a["channel"] == "ColdStorage")

    flr_pct = (total_loss_kg / max(total_qty, 1.0)) * 100.0
    total_demand_target = sum(supermart_demands.values()) + sum(freshfood_reg_caps.values())
    ofr_pct = min(100.0, ((sm_fulfilled + min(ff_used, sum(freshfood_reg_caps.values()))) / max(total_demand_target, 1.0)) * 100.0)

    # Detect split orders: a lot sent to >1 target company, or a target company supplied by >1 farm
    lot_targets: Dict[str, set[str]] = {}
    target_sources: Dict[str, set[str]] = {}
    for a in allocations:
        lot_targets.setdefault(a["lot_id"], set()).add(a["target_company_id"])
        target_sources.setdefault(a["target_company_id"], set()).add(a["source_company_id"])
    split_orders = {
        "lots_split_across_targets": {k: sorted(v) for k, v in lot_targets.items() if len(v) > 1},
        "targets_supplied_by_multiple_farms": {k: sorted(v) for k, v in target_sources.items() if len(v) > 1},
    }

    return {
        "solver_status": pulp.LpStatus[status_code],
        "solve_time_ms": round(solve_ms, 2),
        "allocations": allocations,
        "unallocated_kg": unallocated,
        "company_volumes_kg": company_volumes,
        "split_orders": split_orders,
        "total_supply_kg": round(total_qty, 1),
        "total_loss_kg": round(total_loss_kg, 2),
        "food_loss_rate_pct": round(flr_pct, 2),
        "order_fulfillment_rate_pct": round(ofr_pct, 2),
        "total_supply_chain_cost_rp": round(total_cost, 0),
        "total_ecosystem_revenue_rp": round(total_rev, 0),
        "net_ecosystem_profit_rp": round(total_rev - total_cost, 0),
        "overtime_activated": ot_active,
        "overtime_companies": ot_companies,
        "third_pl_activated": tpl_active,
        "freshfood_used_kg": round(ff_used, 1),
        "coldstorage_used_kg": round(cc_used, 1),
        "supermart_fulfilled_kg": round(sm_fulfilled, 1),
    }
