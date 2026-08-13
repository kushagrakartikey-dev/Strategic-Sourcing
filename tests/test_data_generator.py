"""Tests for the causal-chain synthetic data generator."""
import numpy as np
import pandas as pd


def test_po_lines_close_to_target_count(generated, cfg):
    target = cfg["data_generation"]["n_po_lines_target"]
    assert abs(len(generated.po_lines) - target) / target < 0.15


def test_annualised_spend_close_to_target(generated, cfg):
    # annual_spend_target_cr is set ABOVE the ~2,000 Cr/yr headline to compensate for subsampling
    # loss when trimming down to the PO-line count target; exact calibration drifts a bit whenever
    # the generator's random-draw sequence changes, so this checks the right order of magnitude,
    # not a tight calibration.
    total_cr = generated.po_lines["line_value_inr_cr"].sum()
    annualised = total_cr / (cfg["data_generation"]["history_months"] / 12)
    target = cfg["data_generation"]["annual_spend_target_cr"]
    assert abs(annualised - target) / target < 0.25


def test_no_nulls_in_po_lines(generated):
    assert generated.po_lines.isnull().sum().sum() == 0


def test_po_dates_within_generation_window(generated, cfg):
    start = pd.Timestamp(cfg["data_generation"]["start_date"])
    assert generated.po_lines["po_date"].min() >= start
    # split-PO legs can land a few days past the last month's start
    assert generated.po_lines["po_date"].max() <= start + pd.DateOffset(months=cfg["data_generation"]["history_months"] + 2)


def test_every_supplier_used_at_least_once(generated):
    used = set(generated.po_lines["supplier_id"])
    all_suppliers = set(generated.suppliers["supplier_id"])
    assert all_suppliers.issubset(used)


def test_every_category_has_suppliers_assigned(generated, cfg):
    lo = cfg["data_generation"]["supplier_pricing"]["min_suppliers_per_category"]
    counts = generated.supplier_category.groupby("category_id")["supplier_id"].nunique()
    assert (counts >= lo).all()


def test_supplier_category_shares_sum_to_one_per_category(generated, cfg):
    tol = cfg["validation"]["shares_sum_tolerance"]
    sums = generated.supplier_category.groupby("category_id")["base_share"].sum()
    assert np.allclose(sums.values, 1.0, atol=max(tol, 1e-6))


def test_price_dispersion_within_category_is_wide(generated, cube_unused=None):
    """Supplier price dispersion should be wide enough to have something to benchmark against."""
    po = generated.po_lines
    last_month = po["po_date"].max().to_period("M")
    recent = po[po["po_date"].dt.to_period("M") == last_month]
    dispersion = recent.groupby("category_id")["unit_price_inr"].apply(
        lambda s: (s.quantile(0.9) - s.quantile(0.1)) / s.median() if len(s) > 3 else np.nan
    ).dropna()
    assert (dispersion > 0.05).mean() > 0.8  # the large majority of categories show real spread


def test_ground_truth_split_po_present(generated):
    gt = generated.ground_truth["split_po"]
    assert gt["n_groups_planted"] > 0
    assert gt["n_legs_planted"] >= 2 * gt["n_groups_planted"]


def test_ground_truth_off_contract_present(generated):
    gt = generated.ground_truth["off_contract"]
    assert gt["n_lines_planted"] > 0


def test_ground_truth_single_quote_present(generated):
    gt = generated.ground_truth["single_quote"]
    assert gt["n_events_planted"] > 0
    assert gt["n_events_planted"] <= gt["n_events_qualifying"]


def test_split_po_legs_are_individually_under_threshold(generated, cfg):
    lakh_in_cr = 0.01
    threshold_cr = cfg["data_generation"]["policy_violations"]["split_po"]["approval_threshold_inr_lakh"] * lakh_in_cr
    planted_ids = {lid for g in generated.ground_truth["split_po"]["groups"] for lid in g["line_ids"]}
    legs = generated.po_lines[generated.po_lines["po_line_id"].isin(planted_ids)]
    assert (legs["line_value_inr_cr"] < threshold_cr).all()


def test_split_po_group_sums_meet_threshold(generated, cfg):
    lakh_in_cr = 0.01
    threshold_cr = cfg["data_generation"]["policy_violations"]["split_po"]["approval_threshold_inr_lakh"] * lakh_in_cr
    po = generated.po_lines
    for g in generated.ground_truth["split_po"]["groups"]:
        total = po[po["po_line_id"].isin(g["line_ids"])]["line_value_inr_cr"].sum()
        assert total >= threshold_cr * 0.99  # small float slack
