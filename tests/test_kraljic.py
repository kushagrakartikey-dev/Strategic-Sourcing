"""Tests for kraljic.py: percentile-ranked composites, quadrant assignment, audits."""
import pytest

from src.shared.validation import ValidationRegister
from src.sourcing import kraljic as kj


def test_weights_sum_to_one(cfg):
    assert sum(cfg["kraljic"]["profit_impact"]["drivers"].values()) == pytest.approx(1.0)
    assert sum(cfg["kraljic"]["supply_risk"]["drivers"].values()) == pytest.approx(1.0)


def test_axes_are_within_0_100(kraljic_result):
    df = kraljic_result["classified"]
    assert df["profit_impact"].between(0, 100).all()
    assert df["supply_risk"].between(0, 100).all()


def test_every_category_gets_a_valid_quadrant(kraljic_result):
    df = kraljic_result["classified"]
    assert set(df["quadrant"]) <= {"Strategic", "Leverage", "Bottleneck", "Non-critical"}
    assert df["quadrant"].notna().all()


def test_quadrant_assignment_matches_split_point(kraljic_result, cfg):
    df = kraljic_result["classified"]
    split = cfg["kraljic"]["quadrant_split"]
    for _, row in df.iterrows():
        high_impact = row["profit_impact"] > split
        high_risk = row["supply_risk"] > split
        expected = {
            (True, True): "Strategic", (True, False): "Leverage",
            (False, True): "Bottleneck", (False, False): "Non-critical",
        }[(high_impact, high_risk)]
        assert row["quadrant"] == expected


def test_borderline_flag_matches_margin(kraljic_result, cfg):
    df = kraljic_result["classified"]
    split = cfg["kraljic"]["quadrant_split"]
    margin = cfg["kraljic"]["borderline_margin_points"]
    for _, row in df.iterrows():
        expected = abs(row["profit_impact"] - split) <= margin or abs(row["supply_risk"] - split) <= margin
        assert row["is_borderline"] == expected


def test_every_category_has_a_strategy_attached(kraljic_result):
    df = kraljic_result["classified"]
    for field in ["sourcing_strategy", "commercial_lever", "supplier_count_target", "risk_action"]:
        assert df[field].notna().all()
        assert (df[field].astype(str).str.len() > 0).all()


def test_realisation_factor_within_0_1(kraljic_result):
    assert kraljic_result["classified"]["realisation_factor"].between(0, 1).all()


def test_kmeans_audit_metrics_in_valid_ranges(kraljic_result):
    audit = kraljic_result["kmeans_audit"]
    assert -1 <= audit["silhouette"] <= 1
    assert -1 <= audit["adjusted_rand_index"] <= 1
    assert 0 <= audit["pct_agreement"] <= 1


def test_kmeans_is_diagnostic_only_recorded_as_warning(kraljic_result):
    """K-means must never be able to change the rule-based quadrant — verified structurally:
    the classified dataframe's quadrant column is untouched by audit_with_kmeans."""
    df = kraljic_result["classified"]
    assert "quadrant" in df.columns
    # re-running the audit must not mutate the input dataframe's quadrant column
    from src.shared.validation import ValidationRegister as VR
    before = df["quadrant"].copy()
    kj.audit_with_kmeans(df, load_cfg_stub := __import__("src.shared.config", fromlist=["load_config"]).load_config(), VR())
    assert (df["quadrant"] == before).all()


def test_weight_shock_sensitivity_reports_reasonable_reclassification(kraljic_result, cfg):
    sens = kraljic_result["sensitivity"]
    assert (sens["pct_reclassified"] >= 0).all()
    assert (sens["pct_reclassified"] <= 1).all()
    n_scenarios = len(cfg["kraljic"]["profit_impact"]["drivers"]) * 2 + len(cfg["kraljic"]["supply_risk"]["drivers"]) * 2
    assert len(sens) == n_scenarios


def test_validation_register_has_no_errors_from_kraljic(generated, hhi_df, cfg):
    reg = ValidationRegister()
    kj.run_kraljic(generated.categories, hhi_df, cfg, reg)
    assert not reg.has_errors()
