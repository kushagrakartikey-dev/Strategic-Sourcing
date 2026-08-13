"""Tests for award_optimizer.py: MILP constraints, feasibility, and the de-risking frontier."""
import numpy as np
import pytest

from src.shared.validation import ValidationRegister
from src.sourcing import award_optimizer as ao


def test_all_baseline_categories_solve_optimally(award_result):
    statuses = award_result["baseline"]["status"]
    assert (statuses == "Optimal").all()


def test_milp_solution_respects_shares_sum_to_one(cube, generated, kraljic_result, cfg):
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    reg = ValidationRegister()
    for cid, inputs in list(inputs_by_cat.items())[:5]:  # a representative sample keeps this test fast
        result = ao.solve_category(cid, inputs, cfg, reg)
        if result["status"] == "Optimal":
            total_share = sum(result["shares"].values())
            assert total_share == pytest.approx(1.0, abs=1e-4)


def test_milp_solution_respects_concentration_cap(cube, generated, kraljic_result, cfg):
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    reg = ValidationRegister()
    for cid, inputs in list(inputs_by_cat.items())[:5]:
        cap = cfg["award_optimizer"]["concentration_cap_by_quadrant"][inputs["quadrant"]]
        result = ao.solve_category(cid, inputs, cfg, reg)
        if result["status"] == "Optimal":
            assert max(result["shares"].values()) <= cap + 1e-4


def test_milp_solution_never_violates_physical_capacity(award_result, cube, generated, kraljic_result, cfg):
    """Physical capacity is the one constraint that must NEVER be relaxed — checked both
    by the register during solving (award_result fixture) and independently here."""
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    reg = ValidationRegister()
    for cid, inputs in list(inputs_by_cat.items())[:5]:
        result = ao.solve_category(cid, inputs, cfg, reg)
        if result["status"] == "Optimal":
            cap_by_supplier = inputs["suppliers"].set_index("supplier_id")["capacity_share"]
            for s, share in result["shares"].items():
                assert share <= cap_by_supplier.loc[s] + 1e-4
    assert not any(f.gate == "MILP_CAPACITY_NEVER_VIOLATED" for f in reg.errors)


def test_milp_respects_min_max_supplier_count(cube, generated, kraljic_result, cfg):
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    reg = ValidationRegister()
    for cid, inputs in list(inputs_by_cat.items())[:5]:
        result = ao.solve_category(cid, inputs, cfg, reg)
        if result["status"] == "Optimal":
            n_awarded = sum(1 for v in result["awarded"].values() if v and v > 0.5)
            lo = cfg["award_optimizer"]["min_suppliers_by_quadrant"][inputs["quadrant"]]
            hi = cfg["award_optimizer"]["max_suppliers_by_quadrant"][inputs["quadrant"]]
            assert lo <= n_awarded <= hi


def test_incumbent_floor_holds_for_tooled_parts(cube, generated, kraljic_result, cfg):
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    tooled_lookup = generated.categories.set_index("category_id")["tooled_part_flag"].to_dict()
    reg = ValidationRegister()
    floor = cfg["award_optimizer"]["incumbent_floor_tooled_parts"]
    checked_any = False
    for cid, inputs in inputs_by_cat.items():
        if not tooled_lookup.get(cid, False):
            continue
        incumbents = inputs["suppliers"][inputs["suppliers"]["is_incumbent"]]["supplier_id"].tolist()
        if not incumbents:
            continue
        result = ao.solve_category(cid, inputs, cfg, reg, tooled_part_flag=True)
        if result["status"] == "Optimal":
            checked_any = True
            assert result["shares"][incumbents[0]] >= floor - 1e-4
    assert checked_any, "expected at least one tooled-part category with an incumbent to check"


def test_binary_search_finds_minimum_feasible_cap_never_below_baseline(cube, generated, kraljic_result, cfg):
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    reg = ValidationRegister()
    cid, inputs = next(iter(inputs_by_cat.items()))
    out = ao.binary_search_min_feasible_cap(cid, inputs, cfg, reg)
    baseline_cap = cfg["award_optimizer"]["concentration_cap_by_quadrant"][inputs["quadrant"]]
    assert out["min_feasible_cap"] >= baseline_cap - 1e-9
    assert out["result"]["status"] == "Optimal"


def test_current_allocation_infeasibility_reports_cost_of_compliance_not_hidden(award_result):
    feas = award_result["feasibility"]
    non_compliant = feas[~feas["is_feasible"]]
    if len(non_compliant):
        negative_savers = non_compliant[non_compliant["saving_inr_cr"] < 0]
        # every category flagged as a cost-of-compliance case must actually have a negative saving
        flagged = non_compliant[non_compliant["is_cost_of_compliance"]]
        assert (flagged["saving_inr_cr"] < 0).all()


def test_cost_of_compliance_never_silently_clipped_to_zero(award_result):
    """A negative saving must survive as a negative number in the output, not get floored at 0."""
    feas = award_result["feasibility"]
    if award_result["n_cost_of_compliance_categories"] > 0:
        assert (feas["saving_inr_cr"] < 0).any()


def test_cap_sweep_frontier_is_monotone_non_increasing(cube, generated, kraljic_result, cfg):
    inputs_by_cat = ao.prepare_award_inputs(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, cfg)
    reg = ValidationRegister()
    cid, inputs = next(iter(inputs_by_cat.items()))
    sweep = ao.run_cap_sweep(cid, inputs, cfg, reg)
    feasible = sweep.dropna(subset=["cost_inr_cr"]).sort_values("cap")
    assert (feasible["cost_inr_cr"].diff().dropna() <= 1e-6).all()


def test_portfolio_frontier_is_monotone_non_increasing(award_result):
    frontier = award_result["portfolio_frontier"]
    assert (frontier.sort_values("cap")["cost_inr_cr"].diff().dropna() <= 1e-6).all()


def test_looser_cap_never_costs_more_synthetic_assertion(award_result):
    """Direct restatement of the spec invariant: a looser constraint set can never cost more."""
    frontier = award_result["portfolio_frontier"].sort_values("cap").reset_index(drop=True)
    for i in range(1, len(frontier)):
        assert frontier.loc[i, "cost_inr_cr"] <= frontier.loc[i - 1, "cost_inr_cr"] + 1e-6


def test_excluded_frontier_categories_are_reported_not_silently_dropped(award_result):
    excluded = award_result.get("frontier_excluded_categories", [])
    all_cats = set(award_result["baseline"]["category_id"])
    frontier_cats = set(award_result["cap_sweep"]["category_id"].unique())
    assert set(excluded) <= all_cats
    assert set(excluded) <= frontier_cats  # excluded categories were still swept, just not summed


def test_award_optimizer_end_to_end_has_no_gate_errors(cube, generated, kraljic_result, cfg):
    reg = ValidationRegister()
    ao.run_award_optimizer(cube, generated.supplier_category, kraljic_result["classified"], generated.suppliers, generated.categories, cfg, reg)
    assert not reg.has_errors()
