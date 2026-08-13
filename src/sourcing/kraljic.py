"""Kraljic Matrix classifier.

Profit Impact and Supply Risk are weighted composites of measurable drivers.
Each driver is percentile-ranked to 0-100 BEFORE weighting — spend is
right-skewed, so a min-max normalisation would collapse most categories into
one corner of the matrix and the classification would just re-describe the
skew rather than differentiate categories.

The rule-based quadrant assignment is the analytical output used downstream
(strategy, negotiation, contracts, optimiser). K-means is used only to AUDIT
that rule — it never overrides it — and a weight-shock sensitivity sweep
reports how stable the classification is to reasonable disagreement about
the weights.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

from src.shared.validation import ValidationRegister

MODULE = "kraljic"


def _percentile_rank(s: pd.Series) -> pd.Series:
    return s.rank(pct=True) * 100.0


def build_kraljic_inputs(categories_df: pd.DataFrame, hhi_df: pd.DataFrame) -> pd.DataFrame:
    df = categories_df.merge(hhi_df[["category_id", "hhi", "annual_spend_inr_cr", "n_suppliers"]], on="category_id", how="left")
    df["inverse_supplier_count"] = 1.0 / df["n_suppliers"]
    return df


def compute_axes(
    inputs_df: pd.DataFrame, cfg: dict, register: ValidationRegister,
) -> pd.DataFrame:
    pi_drivers = cfg["kraljic"]["profit_impact"]["drivers"]
    sr_drivers = cfg["kraljic"]["supply_risk"]["drivers"]
    tol = cfg["validation"]["weights_sum_tolerance"]

    register.assert_close(sum(pi_drivers.values()), 1.0, "KRALJIC_WEIGHTS_SUM_PI",
                           "Profit Impact weights don't sum to 1", MODULE, tolerance=tol)
    register.assert_close(sum(sr_drivers.values()), 1.0, "KRALJIC_WEIGHTS_SUM_SR",
                           "Supply Risk weights don't sum to 1", MODULE, tolerance=tol)

    out = inputs_df[["category_id", "category_name", "l1_family"]].copy()

    profit_impact = np.zeros(len(inputs_df))
    for driver, weight in pi_drivers.items():
        profit_impact += weight * _percentile_rank(inputs_df[driver]).values
    out["profit_impact"] = profit_impact

    supply_risk = np.zeros(len(inputs_df))
    for driver, weight in sr_drivers.items():
        supply_risk += weight * _percentile_rank(inputs_df[driver]).values
    out["supply_risk"] = supply_risk

    return out


def assign_quadrants(axes_df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    split = cfg["kraljic"]["quadrant_split"]
    margin = cfg["kraljic"]["borderline_margin_points"]

    df = axes_df.copy()

    def quadrant(row) -> str:
        high_impact = row["profit_impact"] > split
        high_risk = row["supply_risk"] > split
        if high_impact and high_risk:
            return "Strategic"
        if high_impact and not high_risk:
            return "Leverage"
        if not high_impact and high_risk:
            return "Bottleneck"
        return "Non-critical"

    df["quadrant"] = df.apply(quadrant, axis=1)
    df["is_borderline"] = (df["profit_impact"] - split).abs().le(margin) | (df["supply_risk"] - split).abs().le(margin)

    strategy = cfg["kraljic"]["quadrant_strategy"]
    for field in ["sourcing_strategy", "commercial_lever", "supplier_count_target",
                  "contract_term_months", "risk_action", "realisation_factor"]:
        df[field] = df["quadrant"].map(lambda q: strategy[q][field])

    return df


def audit_with_kmeans(axes_df: pd.DataFrame, cfg: dict, register: ValidationRegister) -> dict:
    kcfg = cfg["kraljic"]["kmeans_validation"]
    X = axes_df[["profit_impact", "supply_risk"]].values
    km = KMeans(n_clusters=kcfg["k"], n_init=kcfg["n_init"], random_state=kcfg["random_state"])
    cluster_labels = km.fit_predict(X)

    quadrants = axes_df["quadrant"].values
    quadrant_names = sorted(set(quadrants))
    quadrant_idx = {q: i for i, q in enumerate(quadrant_names)}
    rule_labels = np.array([quadrant_idx[q] for q in quadrants])

    sil = float(silhouette_score(X, cluster_labels)) if len(set(cluster_labels)) > 1 else float("nan")
    ari = float(adjusted_rand_score(rule_labels, cluster_labels))

    # optimal-matching % agreement: align kmeans cluster ids to quadrant names via
    # a contingency table + linear-sum-assignment (max-weight bipartite matching)
    n_q, n_c = len(quadrant_names), kcfg["k"]
    contingency = np.zeros((n_q, n_c))
    for q_i, c_i in zip(rule_labels, cluster_labels):
        contingency[q_i, c_i] += 1
    row_ind, col_ind = linear_sum_assignment(-contingency)
    matched = contingency[row_ind, col_ind].sum()
    pct_agreement = float(matched / len(axes_df))

    register.warn(
        "KRALJIC_KMEANS_AUDIT",
        f"K-means audit: silhouette={sil:.3f}, ARI={ari:.3f}, agreement={pct_agreement:.1%} "
        "with the rule-based quadrant assignment (K-means is diagnostic only, it does not override the rule).",
        MODULE, silhouette=sil, adjusted_rand_index=ari, pct_agreement=pct_agreement,
    )
    return {"silhouette": sil, "adjusted_rand_index": ari, "pct_agreement": pct_agreement, "cluster_labels": cluster_labels}


def weight_sensitivity(
    inputs_df: pd.DataFrame, baseline_quadrants: pd.Series, cfg: dict, register: ValidationRegister,
) -> pd.DataFrame:
    shock = cfg["kraljic"]["weight_shock_pct"]
    split = cfg["kraljic"]["quadrant_split"]
    pi_drivers = cfg["kraljic"]["profit_impact"]["drivers"]
    sr_drivers = cfg["kraljic"]["supply_risk"]["drivers"]

    def shocked_axis(drivers: dict, shocked_driver: str, direction: float) -> np.ndarray:
        weights = dict(drivers)
        weights[shocked_driver] = weights[shocked_driver] * (1 + direction * shock)
        total = sum(weights.values())
        weights = {k: v / total for k, v in weights.items()}
        axis = np.zeros(len(inputs_df))
        for driver, weight in weights.items():
            axis += weight * _percentile_rank(inputs_df[driver]).values
        return axis

    rows = []
    for axis_name, drivers, other_axis_percentiles in [
        ("profit_impact", pi_drivers, None), ("supply_risk", sr_drivers, None),
    ]:
        for driver in drivers:
            for direction, label in [(+1, "+50%"), (-1, "-50%")]:
                shocked = shocked_axis(drivers, driver, direction)
                if axis_name == "profit_impact":
                    new_pi, new_sr = shocked, inputs_df["_baseline_supply_risk"].values
                else:
                    new_pi, new_sr = inputs_df["_baseline_profit_impact"].values, shocked
                new_quadrant = np.where(
                    (new_pi > split) & (new_sr > split), "Strategic",
                    np.where((new_pi > split) & (new_sr <= split), "Leverage",
                             np.where((new_pi <= split) & (new_sr > split), "Bottleneck", "Non-critical")),
                )
                n_reclassified = int((new_quadrant != baseline_quadrants.values).sum())
                rows.append({
                    "axis": axis_name, "driver": driver, "shock": label,
                    "n_reclassified": n_reclassified, "pct_reclassified": n_reclassified / len(inputs_df),
                })
    result = pd.DataFrame(rows)
    max_pct = result["pct_reclassified"].max()
    register.warn(
        "KRALJIC_WEIGHT_SENSITIVITY",
        f"Worst-case single-weight +/-50% shock reclassifies {max_pct:.1%} of categories.",
        MODULE, max_pct_reclassified=max_pct,
    )
    return result


def run_kraljic(
    categories_df: pd.DataFrame, hhi_df: pd.DataFrame, cfg: dict, register: ValidationRegister,
) -> dict:
    inputs_df = build_kraljic_inputs(categories_df, hhi_df)
    axes_df = compute_axes(inputs_df, cfg, register)
    classified_df = assign_quadrants(axes_df, cfg)

    inputs_df = inputs_df.copy()
    inputs_df["_baseline_profit_impact"] = axes_df["profit_impact"].values
    inputs_df["_baseline_supply_risk"] = axes_df["supply_risk"].values

    kmeans_audit = audit_with_kmeans(classified_df, cfg, register)
    sensitivity_df = weight_sensitivity(inputs_df, classified_df["quadrant"], cfg, register)

    return {
        "classified": classified_df,
        "kmeans_audit": kmeans_audit,
        "sensitivity": sensitivity_df,
    }
