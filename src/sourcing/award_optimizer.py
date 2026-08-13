"""Award Optimiser — a per-category MILP over supplier allocation shares.

Variables: x_s (continuous share of category volume), y_s (binary, is supplier
s awarded at all), z_s (continuous, incremental share added to a
non-incumbent versus their current share — the base for the switching-cost
penalty).

The concentration cap and the supplier-count band are POLICY and may be
relaxed (with the relaxation reported) if they make a category infeasible.
Supplier capacity is PHYSICAL and is never relaxed, under any circumstance.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pulp

from src.shared.validation import ValidationRegister

MODULE = "award_optimizer"


def prepare_award_inputs(
    cube: pd.DataFrame, link_df: pd.DataFrame, kraljic_df: pd.DataFrame,
    suppliers_df: pd.DataFrame, cfg: dict,
) -> dict[str, pd.DataFrame]:
    buffer = cfg["award_optimizer"]["capacity_buffer_pct"]

    cat_annual_spend = cube.groupby("category_id")["line_value_inr_cr"].sum() / 2.0
    cat_annual_qty = cube.groupby("category_id")["quantity"].sum() / 2.0
    sup_cat_spend = cube.groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum() / 2.0
    sup_cat_price = cube.groupby(["category_id", "supplier_id"])["unit_price_inr"].mean()

    out = {}
    for cid, link_grp in link_df.groupby("category_id"):
        suppliers = link_grp["supplier_id"].tolist()
        row = pd.DataFrame({"supplier_id": suppliers})
        row["is_incumbent"] = link_grp["is_incumbent"].values
        row = row.merge(suppliers_df[["supplier_id", "capacity_inr_cr_per_year"]], on="supplier_id", how="left")

        cat_spend = cat_annual_spend.get(cid, 0.0)
        cat_qty = cat_annual_qty.get(cid, 1.0)
        row["current_share"] = row["supplier_id"].apply(lambda s: sup_cat_spend.get((cid, s), 0.0) / cat_spend if cat_spend else 0.0)
        row["unit_price_inr"] = row["supplier_id"].apply(lambda s: sup_cat_price.get((cid, s), np.nan))
        row["unit_price_inr"] = row["unit_price_inr"].fillna(row["unit_price_inr"].mean())
        row["capacity_share"] = (row["capacity_inr_cr_per_year"] * (1 - buffer) / cat_spend).clip(upper=1.0) if cat_spend else 1.0

        quadrant = kraljic_df.loc[kraljic_df["category_id"] == cid, "quadrant"].iloc[0]
        out[cid] = {
            "suppliers": row, "quadrant": quadrant,
            "category_annual_spend_cr": cat_spend, "category_annual_qty": cat_qty,
        }
    return out


def _build_model(
    cid: str, inputs: dict, cfg: dict, cap_override: float | None = None,
    tooled_part_flag: bool = False,
) -> tuple[pulp.LpProblem, dict, dict, dict]:
    ao = cfg["award_optimizer"]
    quadrant = inputs["quadrant"]
    cap = cap_override if cap_override is not None else ao["concentration_cap_by_quadrant"][quadrant]
    min_suppliers = ao["min_suppliers_by_quadrant"][quadrant]
    max_suppliers = ao["max_suppliers_by_quadrant"][quadrant]
    min_award = ao["min_award_share"]
    switching_pct = ao["switching_cost_pct_of_incremental_value"]
    incumbent_floor = ao["incumbent_floor_tooled_parts"]

    suppliers_df = inputs["suppliers"]
    volume = inputs["category_annual_qty"]
    price = dict(zip(suppliers_df["supplier_id"], suppliers_df["unit_price_inr"]))
    capacity_share = dict(zip(suppliers_df["supplier_id"], suppliers_df["capacity_share"]))
    current_share = dict(zip(suppliers_df["supplier_id"], suppliers_df["current_share"]))
    is_incumbent = dict(zip(suppliers_df["supplier_id"], suppliers_df["is_incumbent"]))
    S = suppliers_df["supplier_id"].tolist()

    prob = pulp.LpProblem(f"award_{cid}", pulp.LpMinimize)
    x = {s: pulp.LpVariable(f"x_{cid}_{s}", lowBound=0, upBound=1) for s in S}
    y = {s: pulp.LpVariable(f"y_{cid}_{s}", cat="Binary") for s in S}
    z = {s: pulp.LpVariable(f"z_{cid}_{s}", lowBound=0) for s in S if not is_incumbent[s]}

    crore = cfg["meta"]["crore_divisor"]
    cost_terms = [price[s] * volume / crore * x[s] for s in S]
    switching_terms = [switching_pct * price[s] * volume / crore * z[s] for s in z]
    prob += pulp.lpSum(cost_terms) + pulp.lpSum(switching_terms)

    prob += pulp.lpSum(x[s] for s in S) == 1, "shares_sum_to_1"
    for s in S:
        prob += x[s] <= cap, f"cap_{s}"
        prob += x[s] <= capacity_share[s], f"capacity_{s}"          # PHYSICAL — never relaxed
        prob += x[s] <= y[s], f"link_binary_{s}"
        prob += x[s] >= min_award * y[s], f"min_award_{s}"
    prob += pulp.lpSum(y[s] for s in S) >= min_suppliers, "min_suppliers"
    prob += pulp.lpSum(y[s] for s in S) <= max_suppliers, "max_suppliers"
    for s, zs in z.items():
        prob += zs >= x[s] - current_share[s], f"incremental_{s}"
    if tooled_part_flag:
        incumbents = [s for s in S if is_incumbent[s]]
        if incumbents:
            prob += x[incumbents[0]] >= incumbent_floor, "incumbent_floor"

    return prob, x, y, z


def solve_category(
    cid: str, inputs: dict, cfg: dict, register: ValidationRegister,
    cap_override: float | None = None, tooled_part_flag: bool = False,
) -> dict:
    ao = cfg["award_optimizer"]
    prob, x, y, z = _build_model(cid, inputs, cfg, cap_override, tooled_part_flag)
    solver = pulp.PULP_CBC_CMD(msg=0, timeLimit=ao["solver_time_limit_seconds"])
    prob.solve(solver)
    status = pulp.LpStatus[prob.status]

    result = {
        "category_id": cid, "status": status, "objective_value": pulp.value(prob.objective) if status == "Optimal" else None,
        "shares": {s: v.value() for s, v in x.items()} if status == "Optimal" else None,
        "awarded": {s: v.value() for s, v in y.items()} if status == "Optimal" else None,
    }
    if status == "Optimal":
        for s, v in x.items():
            val = v.value() or 0.0
            register.check(
                val <= inputs["suppliers"].set_index("supplier_id").loc[s, "capacity_share"] + 1e-6,
                "MILP_CAPACITY_NEVER_VIOLATED", f"{cid}/{s}: award share exceeds physical capacity", MODULE,
            )
    return result


def binary_search_min_feasible_cap(cid: str, inputs: dict, cfg: dict, register: ValidationRegister) -> dict:
    ao = cfg["award_optimizer"]
    quadrant = inputs["quadrant"]
    baseline_cap = ao["concentration_cap_by_quadrant"][quadrant]

    baseline = solve_category(cid, inputs, cfg, register, cap_override=baseline_cap)
    if baseline["status"] == "Optimal":
        return {"category_id": cid, "relaxed": False, "min_feasible_cap": baseline_cap, "result": baseline}

    lo, hi = baseline_cap, 1.0
    best = None
    for _ in range(20):
        mid = (lo + hi) / 2
        trial = solve_category(cid, inputs, cfg, register, cap_override=mid)
        if trial["status"] == "Optimal":
            best = (mid, trial)
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-3:
            break

    if best is None:
        full = solve_category(cid, inputs, cfg, register, cap_override=1.0)
        register.check(
            full["status"] == "Optimal", "MILP_OPTIMAL_EVEN_UNCAPPED",
            f"{cid}: infeasible even with the concentration cap fully relaxed to 100% — "
            "likely a genuine physical capacity shortfall, not a policy artefact.", MODULE,
        )
        return {"category_id": cid, "relaxed": True, "min_feasible_cap": 1.0, "result": full}

    register.warn(
        "MILP_CAP_RELAXED", f"{cid}: concentration cap relaxed from {baseline_cap:.0%} to {best[0]:.0%} "
        "to admit a feasible solution (policy relaxation, not a physical-capacity relaxation).",
        MODULE, category_id=cid, baseline_cap=baseline_cap, relaxed_cap=best[0],
    )
    return {"category_id": cid, "relaxed": True, "min_feasible_cap": best[0], "result": best[1]}


def test_current_allocation_feasibility(cid: str, inputs: dict, cfg: dict) -> dict:
    ao = cfg["award_optimizer"]
    quadrant = inputs["quadrant"]
    cap = ao["concentration_cap_by_quadrant"][quadrant]
    min_award = ao["min_award_share"]
    min_suppliers, max_suppliers = ao["min_suppliers_by_quadrant"][quadrant], ao["max_suppliers_by_quadrant"][quadrant]

    df = inputs["suppliers"]
    violations = []
    if (df["current_share"] > cap + 1e-9).any():
        violations.append(f"{int((df['current_share'] > cap).sum())} supplier(s) exceed the {cap:.0%} concentration cap")
    if (df["current_share"] > df["capacity_share"] + 1e-6).any():
        violations.append("current share exceeds physical supplier capacity")
    n_awarded = int((df["current_share"] >= min_award).sum())
    if n_awarded < min_suppliers:
        violations.append(f"only {n_awarded} supplier(s) hold >= min award size, below the minimum of {min_suppliers}")
    if n_awarded > max_suppliers:
        violations.append(f"{n_awarded} suppliers hold meaningful share, above the maximum of {max_suppliers}")

    crore = cfg["meta"]["crore_divisor"]
    volume = inputs["category_annual_qty"]
    current_cost = float((df["unit_price_inr"] * volume / crore * df["current_share"]).sum())

    return {"category_id": cid, "is_feasible": len(violations) == 0, "violations": violations, "current_cost_inr_cr": current_cost}


def run_cap_sweep(cid: str, inputs: dict, cfg: dict, register: ValidationRegister) -> pd.DataFrame:
    ao = cfg["award_optimizer"]
    lo, hi = ao["cap_sweep_range"]
    steps = ao["cap_sweep_steps"]
    caps = np.linspace(lo, hi, steps)

    rows = []
    for cap in caps:
        res = solve_category(cid, inputs, cfg, register, cap_override=float(cap))
        rows.append({"category_id": cid, "cap": float(cap), "status": res["status"], "cost_inr_cr": res["objective_value"]})
    df = pd.DataFrame(rows)

    feasible = df.dropna(subset=["cost_inr_cr"]).sort_values("cap")
    if len(feasible) > 1:
        non_increasing = (feasible["cost_inr_cr"].diff().dropna() <= 1e-6).all()
        register.check(
            non_increasing, "FRONTIER_MONOTONE", f"{cid}: cost is not monotone non-increasing as the cap loosens", MODULE,
        )
    return df


def run_award_optimizer(
    cube: pd.DataFrame, link_df: pd.DataFrame, kraljic_df: pd.DataFrame,
    suppliers_df: pd.DataFrame, categories_df: pd.DataFrame, cfg: dict, register: ValidationRegister,
) -> dict:
    inputs_by_cat = prepare_award_inputs(cube, link_df, kraljic_df, suppliers_df, cfg)
    tooled_lookup = categories_df.set_index("category_id")["tooled_part_flag"].to_dict()

    baseline_rows, relax_rows, feasibility_rows, sweep_frames = [], [], [], []
    for cid, inputs in inputs_by_cat.items():
        tooled = bool(tooled_lookup.get(cid, False))
        baseline = solve_category(cid, inputs, cfg, register, tooled_part_flag=tooled)
        register.check(baseline["status"] == "Optimal", "MILP_OPTIMAL", f"{cid}: baseline MILP did not solve to optimality (status={baseline['status']})", MODULE, level="WARN")
        baseline_rows.append({"category_id": cid, "quadrant": inputs["quadrant"], "status": baseline["status"],
                               "optimal_cost_inr_cr": baseline["objective_value"]})

        relax = binary_search_min_feasible_cap(cid, inputs, cfg, register)
        relax_rows.append(relax)

        feas = test_current_allocation_feasibility(cid, inputs, cfg)
        feasibility_rows.append(feas)

        sweep_frames.append(run_cap_sweep(cid, inputs, cfg, register))

    baseline_df = pd.DataFrame(baseline_rows)
    feasibility_df = pd.DataFrame(feasibility_rows)
    sweep_df = pd.concat(sweep_frames, ignore_index=True)

    feasibility_df = feasibility_df.merge(baseline_df[["category_id", "optimal_cost_inr_cr"]], on="category_id", how="left")
    feasibility_df["saving_inr_cr"] = feasibility_df["current_cost_inr_cr"] - feasibility_df["optimal_cost_inr_cr"]
    feasibility_df["is_cost_of_compliance"] = (~feasibility_df["is_feasible"]) & (feasibility_df["saving_inr_cr"] < 0)

    n_cost_of_compliance = int(feasibility_df["is_cost_of_compliance"].sum())
    if n_cost_of_compliance:
        register.warn(
            "AWARD_COST_OF_COMPLIANCE",
            f"{n_cost_of_compliance} categories' current allocation breaches award policy; "
            "enforcing policy there costs more than the status quo (reported as a negative saving, not hidden).",
            MODULE, n_categories=n_cost_of_compliance,
        )

    total_saving = feasibility_df["saving_inr_cr"].sum()

    # A category infeasible at the tightest swept cap has no defined cost there — summing it in
    # only once it turns feasible at a looser cap would fake an "increase" (NaN silently drops
    # out of a sum). Restrict the frontier to categories feasible across the FULL swept range so
    # every cap step is a fair, comparable total; report the rest separately rather than hiding them.
    min_cap = sweep_df["cap"].min()
    feasible_at_min_cap = set(sweep_df.loc[(sweep_df["cap"] == min_cap) & sweep_df["cost_inr_cr"].notna(), "category_id"])
    all_categories = set(sweep_df["category_id"].unique())
    excluded_categories = sorted(all_categories - feasible_at_min_cap)

    frontier_input = sweep_df[sweep_df["category_id"].isin(feasible_at_min_cap)]
    portfolio_frontier = frontier_input.groupby("cap")["cost_inr_cr"].sum().reset_index().sort_values("cap")
    frontier_non_increasing = (portfolio_frontier["cost_inr_cr"].diff().dropna() <= 1e-6).all()
    register.check(
        frontier_non_increasing, "PORTFOLIO_FRONTIER_MONOTONE",
        "Portfolio-level cost-of-de-risking frontier is not monotone non-increasing in the cap", MODULE,
    )
    if excluded_categories:
        register.warn(
            "AWARD_FRONTIER_EXCLUDED_CATEGORIES",
            f"{len(excluded_categories)} categor(y/ies) need a cap above the sweep floor "
            f"({min_cap:.0%}) just to be feasible and are excluded from the comparable frontier: {excluded_categories}.",
            MODULE, excluded_categories=excluded_categories, min_cap=min_cap,
        )

    return {
        "baseline": baseline_df, "relaxations": relax_rows, "feasibility": feasibility_df,
        "cap_sweep": sweep_df, "portfolio_frontier": portfolio_frontier,
        "frontier_excluded_categories": excluded_categories,
        "total_saving_inr_cr": float(total_saving), "n_cost_of_compliance_categories": n_cost_of_compliance,
    }
