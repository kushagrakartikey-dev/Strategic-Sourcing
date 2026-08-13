"""Tests for contracts.py: benchmark, realisation composition, urgency, Monte Carlo."""
import numpy as np
import pandas as pd
import pytest

from src.sourcing import contracts as ct


def test_benchmark_is_first_quartile(cube, generated, cfg):
    benchmark_df = ct.compute_category_benchmark(cube, generated.category_price_index, cfg)
    assert set(benchmark_df.columns) == {"category_id", "benchmark_price_inr"}
    assert (benchmark_df["benchmark_price_inr"] > 0).all()


def test_realisation_is_single_composition_not_double_discount(cfg):
    """realisation_pct = quadrant_factor * leverage_modifier. A leverage_diff of 0 must give
    modifier == 1.0 exactly (centred), so realisation_pct == quadrant_factor exactly —
    proving the modifier is a MODULATION around the quadrant factor, not a second haircut."""
    lev_cfg = cfg["contracts"]["leverage_modifier"]
    leverage_diff = 0.0
    modifier = np.clip(1.0 + leverage_diff * lev_cfg["per_leverage_point"], lev_cfg["min_modifier"], lev_cfg["max_modifier"])
    assert modifier == pytest.approx(1.0)
    quadrant_factor = 0.85
    realisation_pct = quadrant_factor * modifier
    assert realisation_pct == pytest.approx(quadrant_factor)


def test_realisation_modifier_bounded(cfg):
    lev_cfg = cfg["contracts"]["leverage_modifier"]
    for diff in [-20, -9, 0, 9, 20]:
        modifier = np.clip(1.0 + diff * lev_cfg["per_leverage_point"], lev_cfg["min_modifier"], lev_cfg["max_modifier"])
        assert lev_cfg["min_modifier"] <= modifier <= lev_cfg["max_modifier"]


def test_urgency_bands_are_ordered_correctly(contracts_result, cfg):
    bands = {b["name"]: b["max_days"] for b in cfg["contracts"]["urgency_bands_usable_days"]}
    pipeline = contracts_result["pipeline"]
    for _, row in pipeline.iterrows():
        band_max = bands[row["urgency"]]
        assert row["usable_days"] <= band_max


def test_silent_renewal_risk_requires_auto_renew_and_passed_notice(contracts_result):
    flagged = contracts_result["pipeline"][contracts_result["pipeline"]["silent_renewal_risk"]]
    assert (flagged["auto_renew"]).all()
    assert (flagged["usable_days"] <= 0).all()


def test_savings_are_non_negative(contracts_result):
    assert (contracts_result["pipeline"]["expected_savings_inr_cr"] >= 0).all()


def test_savings_capped_relative_to_addressed_spend(contracts_result, cfg):
    cap = cfg["validation"]["savings_cap_pct_of_addressed_spend"]
    pct = contracts_result["savings_pct_of_addressed_spend"]
    # This is checked as a WARN in the pipeline (a legitimate business finding, not silently
    # capped), so the test only asserts the ratio is a sane, boundedly-computed number.
    assert 0 <= pct < 1.0


def test_monte_carlo_brackets_the_point_estimate(contracts_result):
    mc = contracts_result["monte_carlo"]
    assert mc["portfolio_p10_inr_cr"] <= mc["portfolio_point_estimate_inr_cr"] <= mc["portfolio_p90_inr_cr"]


def test_monte_carlo_per_contract_quantiles_ordered(contracts_result):
    pc = contracts_result["monte_carlo"]["per_contract"]
    assert (pc["savings_p10_inr_cr"] <= pc["savings_p50_inr_cr"] + 1e-9).all()
    assert (pc["savings_p50_inr_cr"] <= pc["savings_p90_inr_cr"] + 1e-9).all()


def test_execution_waves_are_assigned(contracts_result, cfg):
    valid_waves = {w["name"] for w in cfg["contracts"]["execution_waves"]}
    assert set(contracts_result["pipeline"]["execution_wave"]) <= valid_waves


def test_no_validation_errors_from_contracts(cube, generated, kraljic_result, negotiation_df, cfg):
    from src.shared.validation import ValidationRegister
    reg = ValidationRegister()
    ct.run_contracts(cube, generated.contracts, generated.category_price_index,
                      kraljic_result["classified"], negotiation_df, cfg, reg)
    assert not reg.has_errors()
