"""Tests for spend_cube.py: HHI, Pareto, PVM decomposition, tail spend, compliance rules."""
import numpy as np
import pandas as pd
import pytest

from src.shared.validation import ValidationRegister
from src.sourcing import spend_cube as sc


def _make_cube(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df["po_date"] = pd.Timestamp("2025-01-01")
    df["fiscal_month"] = df["po_date"].dt.to_period("M")
    return df


# ---------------------------------------------------------------------------
# HHI
# ---------------------------------------------------------------------------
def test_hhi_hand_computed_example(cfg):
    """Shares 0.5 / 0.3 / 0.2 -> HHI = 0.25 + 0.09 + 0.04 = 0.38."""
    cube = _make_cube([
        {"category_id": "CATX", "supplier_id": "S1", "line_value_inr_cr": 50.0},
        {"category_id": "CATX", "supplier_id": "S2", "line_value_inr_cr": 30.0},
        {"category_id": "CATX", "supplier_id": "S3", "line_value_inr_cr": 20.0},
    ])
    reg = ValidationRegister()
    out = sc.compute_hhi(cube, cfg, reg)
    hhi = out.loc[out["category_id"] == "CATX", "hhi"].iloc[0]
    assert hhi == pytest.approx(0.38, abs=1e-9)
    assert not reg.has_errors()


def test_hhi_single_supplier_equals_one(cfg):
    cube = _make_cube([{"category_id": "CATX", "supplier_id": "S1", "line_value_inr_cr": 100.0}])
    out = sc.compute_hhi(cube, cfg, ValidationRegister())
    assert out.loc[out["category_id"] == "CATX", "hhi"].iloc[0] == pytest.approx(1.0)


def test_hhi_within_bounds_on_real_data(hhi_df, cfg):
    lo, hi = cfg["validation"]["hhi_bounds"]
    assert hhi_df["hhi"].between(lo, hi).all()


def test_hhi_flags_high_risk_categories(hhi_df, cfg):
    threshold = cfg["spend_cube"]["hhi"]["high_risk_threshold"]
    flagged = hhi_df[hhi_df["high_supply_risk"]]
    assert (flagged["hhi"] > threshold).all()
    not_flagged = hhi_df[~hhi_df["high_supply_risk"]]
    assert (not_flagged["hhi"] <= threshold).all()


# ---------------------------------------------------------------------------
# PVM decomposition
# ---------------------------------------------------------------------------
def test_pvm_pure_volume_move_yields_only_volume_effect(cfg):
    cube = _make_cube([
        {"category_id": "CATX", "supplier_id": "S1", "quantity": 100, "line_value_inr_cr": 1000.0},
        {"category_id": "CATX", "supplier_id": "S1", "quantity": 200, "line_value_inr_cr": 2000.0},
    ])
    p0 = pd.Series([True, False], index=cube.index)
    p1 = ~p0
    reg = ValidationRegister()
    out = sc.compute_pvm_decomposition(cube, cfg, reg, p0, p1)
    row = out.iloc[0]
    assert row["delta_spend_inr_cr"] == pytest.approx(1000.0)
    assert row["volume_effect_inr_cr"] == pytest.approx(1000.0, abs=1e-6)
    assert row["mix_effect_inr_cr"] == pytest.approx(0.0, abs=1e-6)
    assert row["price_effect_inr_cr"] == pytest.approx(0.0, abs=1e-6)


def test_pvm_pure_price_move_yields_only_price_effect(cfg):
    cube = _make_cube([
        {"category_id": "CATX", "supplier_id": "S1", "quantity": 100, "line_value_inr_cr": 1000.0},
        {"category_id": "CATX", "supplier_id": "S1", "quantity": 100, "line_value_inr_cr": 2000.0},
    ])
    p0 = pd.Series([True, False], index=cube.index)
    p1 = ~p0
    reg = ValidationRegister()
    out = sc.compute_pvm_decomposition(cube, cfg, reg, p0, p1)
    row = out.iloc[0]
    assert row["volume_effect_inr_cr"] == pytest.approx(0.0, abs=1e-6)
    assert row["mix_effect_inr_cr"] == pytest.approx(0.0, abs=1e-6)
    assert row["price_effect_inr_cr"] == pytest.approx(1000.0, abs=1e-6)


def test_pvm_new_supplier_mid_period_reconciles_exactly(cfg):
    """A supplier with zero period-0 volume (m0=0) must not break the identity."""
    cube = _make_cube([
        {"category_id": "CATX", "supplier_id": "S1", "quantity": 100, "line_value_inr_cr": 1000.0},
        {"category_id": "CATX", "supplier_id": "S1", "quantity": 80, "line_value_inr_cr": 880.0},
        {"category_id": "CATX", "supplier_id": "S2", "quantity": 50, "line_value_inr_cr": 600.0},
    ])
    p0 = pd.Series([True, False, False], index=cube.index)
    p1 = ~p0
    reg = ValidationRegister()
    out = sc.compute_pvm_decomposition(cube, cfg, reg, p0, p1)
    row = out.iloc[0]
    total_effect = row["volume_effect_inr_cr"] + row["mix_effect_inr_cr"] + row["price_effect_inr_cr"]
    assert total_effect == pytest.approx(row["delta_spend_inr_cr"], abs=1e-6)
    assert row["n_new_suppliers"] == 1
    assert not reg.has_errors()


def test_pvm_exact_reconciliation_on_real_data(cube, cfg, period_masks):
    reg = ValidationRegister()
    p0, p1 = period_masks
    out = sc.compute_pvm_decomposition(cube, cfg, reg, p0, p1)
    total_effect = out["volume_effect_inr_cr"] + out["mix_effect_inr_cr"] + out["price_effect_inr_cr"]
    assert np.allclose(total_effect, out["delta_spend_inr_cr"], atol=1e-4)
    assert not reg.has_errors()


def test_pvm_mix_shares_sum_to_one(cube, cfg, period_masks):
    reg = ValidationRegister()
    p0, p1 = period_masks
    sc.compute_pvm_decomposition(cube, cfg, reg, p0, p1)
    assert not any(f.gate.startswith("PVM_MIX_SHARES_SUM") for f in reg.errors)


# ---------------------------------------------------------------------------
# Tail spend
# ---------------------------------------------------------------------------
def test_tail_spend_two_definitions_are_independent(tail_df):
    assert "tail_by_share" in tail_df.columns
    assert "tail_by_value" in tail_df.columns
    # the two definitions should not always agree — that's the point of having two
    assert not (tail_df["tail_by_share"] == tail_df["tail_by_value"]).all()


def test_tail_spend_shares_are_valid_fractions(tail_df):
    assert (tail_df["category_share"] >= 0).all()
    assert (tail_df["category_share"] <= 1.0001).all()


# ---------------------------------------------------------------------------
# Compliance engine — ground truth recovery
# ---------------------------------------------------------------------------
def test_split_po_rule_recovers_all_planted_legs(cube, generated, cfg):
    r1 = sc.rule_r1_split_po(cube, cfg)
    planted = {lid for g in generated.ground_truth["split_po"]["groups"] for lid in g["line_ids"]}
    detected = set(r1["po_line_id"])
    assert planted.issubset(detected)


def test_off_contract_rule_recovers_all_planted_lines(cube, generated):
    r2 = sc.rule_r2_off_contract(cube, generated.contracts)
    planted = set(generated.ground_truth["off_contract"]["line_ids"])
    detected = set(r2["po_line_id"])
    assert planted.issubset(detected)


def test_single_quote_rule_recovers_all_planted_events(cube, generated, cfg):
    r3 = sc.rule_r3_single_quote(cube, cfg)
    planted = set(generated.ground_truth["single_quote"]["line_ids"])
    detected = set(r3["po_line_id"])
    assert planted.issubset(detected)


def test_compliance_leakage_values_non_negative(cube, generated, tail_df, cfg):
    reg = ValidationRegister()
    result = sc.run_compliance_engine(cube, generated.contracts, generated.supplier_category, tail_df, cfg, reg)
    assert (result["rule_summary"]["flagged_spend_inr_cr"] >= 0).all()
    assert 0 <= result["coverage_pct"] <= 1


def test_buyer_scorecard_compliance_rate_bounded(cube, generated, tail_df, cfg):
    reg = ValidationRegister()
    result = sc.run_compliance_engine(cube, generated.contracts, generated.supplier_category, tail_df, cfg, reg)
    assert result["buyer_scorecard"]["compliance_rate"].between(0, 1).all()


def test_low_coverage_is_a_warning_not_hidden(cube, generated, tail_df, cfg):
    reg = ValidationRegister()
    result = sc.run_compliance_engine(cube, generated.contracts, generated.supplier_category, tail_df, cfg, reg)
    if result["coverage_pct"] < cfg["validation"]["compliance_coverage_target_pct"]:
        assert any(f.gate == "COMPLIANCE_COVERAGE_TARGET" for f in reg.warnings)
