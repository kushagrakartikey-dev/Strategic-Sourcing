"""Contract Pipeline — benchmark, savings, urgency, and a Monte Carlo range.

Benchmark = 1st-quartile of price ACTUALLY PAID within our own supplier base,
index-adjusted to the as-of date. This is an INTERNAL benchmark: auditable
and fully reproducible from our own data, but conservative — if the entire
supplier base is overpriced versus the external market, this benchmark will
not detect it. That limitation is stated here and in docs/ASSUMPTIONS.md.

Realisation = quadrant factor x leverage modifier, where the modifier is
centred on 1.0. This is a single multiplicative composition, not a second
discount stacked on the quadrant factor — the quadrant factor already prices
in how hard the category is to negotiate; leverage only nudges that baseline
up or down for this specific relationship.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from src.shared.validation import ValidationRegister

MODULE = "contracts"


def compute_category_benchmark(cube: pd.DataFrame, cat_price_idx: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    quartile = cfg["contracts"]["benchmark_quartile"]
    as_of = pd.Timestamp(cfg["contracts"]["as_of_date"])

    idx_asof = cat_price_idx.groupby("category_id").apply(
        lambda g: g.loc[g["month_date"] <= as_of, "price_index"].iloc[-1] if (g["month_date"] <= as_of).any() else g["price_index"].iloc[-1],
        include_groups=False,
    )
    idx_lookup = cat_price_idx.set_index(["category_id", "month_date"])["price_index"]

    cube = cube.copy()
    cube["idx_at_line"] = cube.apply(lambda r: idx_lookup.loc[(r["category_id"], r["fiscal_month"].to_timestamp())], axis=1)
    cube["idx_asof"] = cube["category_id"].map(idx_asof)
    cube["adjusted_unit_price"] = cube["unit_price_inr"] * (cube["idx_asof"] / cube["idx_at_line"])

    benchmark = cube.groupby("category_id")["adjusted_unit_price"].quantile(quartile).rename("benchmark_price_inr").reset_index()
    return benchmark


def build_pipeline_inputs(
    cube: pd.DataFrame, contracts_df: pd.DataFrame, benchmark_df: pd.DataFrame,
    kraljic_df: pd.DataFrame, negotiation_df: pd.DataFrame, cfg: dict,
) -> pd.DataFrame:
    as_of = pd.Timestamp(cfg["contracts"]["as_of_date"])

    recent_price = (
        cube.sort_values("po_date")
        .groupby(["category_id", "supplier_id"])
        .tail(6)
        .groupby(["category_id", "supplier_id"])["unit_price_inr"].mean()
        .rename("current_avg_unit_price_inr")
    )
    addressed_spend = (cube.groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum() / 2.0).rename("addressed_spend_inr_cr")

    df = contracts_df.merge(benchmark_df, on="category_id", how="left")
    df = df.merge(recent_price.reset_index(), on=["category_id", "supplier_id"], how="left")
    df = df.merge(addressed_spend.reset_index(), on=["category_id", "supplier_id"], how="left")
    df = df.merge(kraljic_df[["category_id", "quadrant", "realisation_factor"]].drop_duplicates("category_id"), on="category_id", how="left")
    df = df.merge(negotiation_df[["category_id", "supplier_id", "leverage_diff"]], on=["category_id", "supplier_id"], how="left")

    df["current_avg_unit_price_inr"] = df["current_avg_unit_price_inr"].fillna(df["benchmark_price_inr"])
    df["addressed_spend_inr_cr"] = df["addressed_spend_inr_cr"].fillna(0.0)
    df["leverage_diff"] = df["leverage_diff"].fillna(0.0)

    df["price_gap_pct"] = ((df["current_avg_unit_price_inr"] - df["benchmark_price_inr"]) / df["current_avg_unit_price_inr"]).clip(lower=0.0)
    df["gross_savings_potential_inr_cr"] = df["price_gap_pct"] * df["addressed_spend_inr_cr"]

    lev_cfg = cfg["contracts"]["leverage_modifier"]
    modifier = 1.0 + df["leverage_diff"] * lev_cfg["per_leverage_point"]
    df["leverage_modifier"] = modifier.clip(lev_cfg["min_modifier"], lev_cfg["max_modifier"])
    df["realisation_pct"] = (df["realisation_factor"] * df["leverage_modifier"]).clip(0.02, 0.98)
    df["expected_savings_inr_cr"] = df["gross_savings_potential_inr_cr"] * df["realisation_pct"]

    df["days_to_expiry"] = (df["end_date"] - as_of).dt.days
    df["usable_days"] = df["days_to_expiry"] - df["notice_period_days"]

    bands = cfg["contracts"]["urgency_bands_usable_days"]

    def urgency_band(days: float) -> str:
        for b in bands:
            if days <= b["max_days"]:
                return b["name"]
        return bands[-1]["name"]

    df["urgency"] = df["usable_days"].apply(urgency_band)
    df["silent_renewal_risk"] = df["auto_renew"] & (df["usable_days"] <= 0)

    waves = cfg["contracts"]["execution_waves"]

    def wave_for(days: float) -> str:
        for w in waves:
            if days <= w["max_usable_days"]:
                return w["name"]
        return waves[-1]["name"]

    df["execution_wave"] = df["usable_days"].apply(wave_for)
    return df


def monte_carlo_savings(pipeline_df: pd.DataFrame, cfg: dict, register: ValidationRegister) -> dict:
    mc_cfg = cfg["contracts"]["monte_carlo"]
    n_runs = mc_cfg["n_runs"]
    concentration = mc_cfg["beta_realisation"]["concentration"]
    rng = np.random.default_rng(mc_cfg["random_state"])

    means = pipeline_df["realisation_pct"].values
    a = means * concentration
    b = (1 - means) * concentration
    gross = pipeline_df["gross_savings_potential_inr_cr"].values

    # per-contract P10/P50/P90 (analytic Beta quantiles, exact — no sampling noise)
    p10 = stats.beta.ppf(0.10, a, b) * gross
    p50 = stats.beta.ppf(0.50, a, b) * gross
    p90 = stats.beta.ppf(0.90, a, b) * gross
    per_contract = pipeline_df[["contract_id", "category_id", "supplier_id"]].copy()
    per_contract["savings_p10_inr_cr"] = p10
    per_contract["savings_p50_inr_cr"] = p50
    per_contract["savings_p90_inr_cr"] = p90
    per_contract["savings_expected_inr_cr"] = pipeline_df["expected_savings_inr_cr"].values

    # portfolio-level Monte Carlo: joint draws, summed per run
    draws = rng.beta(a[np.newaxis, :], b[np.newaxis, :], size=(n_runs, len(pipeline_df)))
    portfolio_savings = (draws * gross[np.newaxis, :]).sum(axis=1)
    port_p10, port_p50, port_p90 = np.percentile(portfolio_savings, [10, 50, 90])
    point_estimate = pipeline_df["expected_savings_inr_cr"].sum()

    register.check(
        port_p10 <= point_estimate <= port_p90, "MONTE_CARLO_BRACKETS_POINT_ESTIMATE",
        f"Point estimate {point_estimate:.1f} Cr falls outside the P10-P90 Monte Carlo range [{port_p10:.1f}, {port_p90:.1f}]",
        MODULE, level="WARN" if cfg["validation"]["monte_carlo_bracket_check"] else "ERROR",
    )

    return {
        "per_contract": per_contract,
        "portfolio_p10_inr_cr": float(port_p10),
        "portfolio_p50_inr_cr": float(port_p50),
        "portfolio_p90_inr_cr": float(port_p90),
        "portfolio_point_estimate_inr_cr": float(point_estimate),
        "portfolio_samples": portfolio_savings,
    }


def run_contracts(
    cube: pd.DataFrame, contracts_df: pd.DataFrame, cat_price_idx: pd.DataFrame,
    kraljic_df: pd.DataFrame, negotiation_df: pd.DataFrame, cfg: dict, register: ValidationRegister,
) -> dict:
    benchmark_df = compute_category_benchmark(cube, cat_price_idx, cfg)
    pipeline_df = build_pipeline_inputs(cube, contracts_df, benchmark_df, kraljic_df, negotiation_df, cfg)
    mc = monte_carlo_savings(pipeline_df, cfg, register)

    total_addressed = pipeline_df["addressed_spend_inr_cr"].sum()
    total_expected_savings = pipeline_df["expected_savings_inr_cr"].sum()
    savings_pct_of_addressed = total_expected_savings / total_addressed if total_addressed else 0.0

    register.check(
        total_expected_savings >= 0, "CONTRACT_SAVINGS_NON_NEGATIVE",
        "Total expected savings is negative", MODULE,
    )
    register.check(
        savings_pct_of_addressed <= cfg["validation"]["savings_cap_pct_of_addressed_spend"],
        "CONTRACT_SAVINGS_CAP", f"Savings are {savings_pct_of_addressed:.1%} of addressed spend "
        f"(cap {cfg['validation']['savings_cap_pct_of_addressed_spend']:.0%})", MODULE, level="WARN",
    )

    n_silent_renewal = int(pipeline_df["silent_renewal_risk"].sum())
    register.warn(
        "CONTRACT_SILENT_RENEWAL_RISK",
        f"{n_silent_renewal} contract(s) are auto-renew with the notice window already passed.",
        MODULE, n_silent_renewal=n_silent_renewal,
    )

    return {
        "benchmark": benchmark_df,
        "pipeline": pipeline_df,
        "monte_carlo": mc,
        "total_addressed_spend_inr_cr": float(total_addressed),
        "total_expected_savings_inr_cr": float(total_expected_savings),
        "savings_pct_of_addressed_spend": float(savings_pct_of_addressed),
        "n_silent_renewal_risk": n_silent_renewal,
    }
