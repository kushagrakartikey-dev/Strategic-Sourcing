"""Negotiation Leverage scoring.

Buyer leverage and supplier leverage are two INDEPENDENT 1-10 scores — never
blended into one index, because "both sides strong" (high-high) is a
different negotiation than "neither side strong" (low-low), and collapsing
them into a single number erases that distinction. Every driver maps from an
observable quantity through an explicit monotone anchor pair defined in
config — no subjective 1-10 inputs anywhere in this module.

The tactics playbook is a 2-D lookup of leverage band x Kraljic quadrant, with
two hard code-level guards that hold regardless of what the arithmetic says:
  1. Aggressive tactics are never recommended on Bottleneck categories.
  2. An auction is never recommended with <= 1 qualified alternate supplier.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.shared.validation import ValidationRegister

MODULE = "negotiation"


def _score(value: np.ndarray | float, anchor_low: float, anchor_high: float) -> np.ndarray:
    """Linear, monotone map from an observable quantity to a 1-10 score.

    Works for both increasing anchors (anchor_high > anchor_low) and
    decreasing/inverse anchors (anchor_high < anchor_low) — the sign of the
    slope falls out of the anchor pair itself, not a branch in the code.
    """
    raw = 1.0 + 9.0 * (np.asarray(value, dtype=float) - anchor_low) / (anchor_high - anchor_low)
    return np.clip(raw, 1.0, 10.0)


def build_negotiation_inputs(
    cube: pd.DataFrame, link_df: pd.DataFrame, suppliers_df: pd.DataFrame,
    categories_df: pd.DataFrame, kraljic_df: pd.DataFrame,
    period0_mask: pd.Series, period1_mask: pd.Series, cfg: dict,
) -> pd.DataFrame:
    spend0 = cube[period0_mask].groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum()
    spend1 = cube[period1_mask].groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum()
    annual_spend = (cube.groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum() / 2.0).rename("annual_spend_inr_cr")

    cat_total = cube.groupby("category_id")["line_value_inr_cr"].sum()
    n_alt = link_df.groupby("category_id")["supplier_id"].nunique() - 1

    df = annual_spend.reset_index()
    df = df.merge(suppliers_df[["supplier_id", "annual_revenue_inr_cr", "technical_uniqueness_score", "capacity_utilization"]], on="supplier_id", how="left")
    df = df.merge(categories_df[["category_id", "substitution_difficulty_score", "tooled_part_flag"]], on="category_id", how="left")
    df = df.merge(kraljic_df[["category_id", "quadrant"]].drop_duplicates("category_id"), on="category_id", how="left")

    df["qualified_alternates"] = df["category_id"].map(n_alt).clip(lower=0)
    df["category_spend_share"] = df.apply(lambda r: cube[(cube["category_id"] == r["category_id"]) & (cube["supplier_id"] == r["supplier_id"])]["line_value_inr_cr"].sum() / cat_total.loc[r["category_id"]], axis=1)
    df["buyer_share_of_supplier_revenue"] = (df["annual_spend_inr_cr"] / df["annual_revenue_inr_cr"]).clip(upper=1.0)

    growth_anchor_high = cfg["negotiation"]["buyer_leverage_drivers"]["demand_growth_pct"]["anchor_high"]
    s0 = spend0.reindex(list(zip(df["category_id"], df["supplier_id"])), fill_value=0.0).values
    s1 = spend1.reindex(list(zip(df["category_id"], df["supplier_id"])), fill_value=0.0).values
    # a supplier with zero base-period volume is, by construction, growing as fast as the
    # scale recognises (anchor_high) — there is no finite growth RATE from a zero base.
    growth = np.divide(s1 - s0, s0, out=np.full_like(s0, growth_anchor_high), where=s0 > 0)
    df["demand_growth_pct"] = np.clip(growth, -0.5, 1.0)

    sw = cfg["negotiation"]["switching_cost_model"]
    switching_cost = sw["base_pct"] + (df["substitution_difficulty_score"] - 1) / 4.0 * sw["difficulty_scale_pct"]
    switching_cost = switching_cost + np.where(df["tooled_part_flag"], sw["tooled_part_addon_pct"], 0.0)
    df["switching_cost_pct"] = switching_cost.clip(upper=sw["max_pct"])

    return df


def compute_leverage(inputs_df: pd.DataFrame, cfg: dict, register: ValidationRegister) -> pd.DataFrame:
    bcfg = cfg["negotiation"]["buyer_leverage_drivers"]
    scfg = cfg["negotiation"]["supplier_leverage_drivers"]
    lo, hi = cfg["validation"]["leverage_scale_bounds"]
    tol = cfg["validation"]["float_tolerance"]

    df = inputs_df.copy()

    buyer_weights_sum = sum(d["weight"] for d in bcfg.values())
    supplier_weights_sum = sum(d["weight"] for d in scfg.values())
    register.assert_close(buyer_weights_sum, 1.0, "NEGOTIATION_BUYER_WEIGHTS_SUM", "Buyer leverage weights don't sum to 1", MODULE, tolerance=tol)
    register.assert_close(supplier_weights_sum, 1.0, "NEGOTIATION_SUPPLIER_WEIGHTS_SUM", "Supplier leverage weights don't sum to 1", MODULE, tolerance=tol)

    buyer_score = np.zeros(len(df))
    buyer_score += bcfg["qualified_alternates"]["weight"] * _score(df["qualified_alternates"], bcfg["qualified_alternates"]["anchor_low"], bcfg["qualified_alternates"]["anchor_high"])
    buyer_score += bcfg["buyer_share_of_supplier_revenue"]["weight"] * _score(df["buyer_share_of_supplier_revenue"], bcfg["buyer_share_of_supplier_revenue"]["anchor_low"], bcfg["buyer_share_of_supplier_revenue"]["anchor_high"])
    buyer_score += bcfg["switching_cost_inverse"]["weight"] * _score(df["switching_cost_pct"], bcfg["switching_cost_inverse"]["anchor_low"], bcfg["switching_cost_inverse"]["anchor_high"])
    buyer_score += bcfg["demand_growth_pct"]["weight"] * _score(df["demand_growth_pct"], bcfg["demand_growth_pct"]["anchor_low"], bcfg["demand_growth_pct"]["anchor_high"])
    df["buyer_leverage"] = buyer_score

    supplier_score = np.zeros(len(df))
    supplier_score += scfg["supplier_share_of_category_spend"]["weight"] * _score(df["category_spend_share"], scfg["supplier_share_of_category_spend"]["anchor_low"], scfg["supplier_share_of_category_spend"]["anchor_high"])
    supplier_score += scfg["capacity_utilization"]["weight"] * _score(df["capacity_utilization"], scfg["capacity_utilization"]["anchor_low"], scfg["capacity_utilization"]["anchor_high"])
    supplier_score += scfg["technical_uniqueness_score"]["weight"] * _score(df["technical_uniqueness_score"], scfg["technical_uniqueness_score"]["anchor_low"], scfg["technical_uniqueness_score"]["anchor_high"])
    supplier_score += scfg["supplier_switching_cost_to_buyer"]["weight"] * _score(df["buyer_share_of_supplier_revenue"], scfg["supplier_switching_cost_to_buyer"]["anchor_low"], scfg["supplier_switching_cost_to_buyer"]["anchor_high"])
    df["supplier_leverage"] = supplier_score

    df["leverage_diff"] = df["buyer_leverage"] - df["supplier_leverage"]

    for col in ["buyer_leverage", "supplier_leverage"]:
        out_of_range = ~df[col].between(lo - 1e-9, hi + 1e-9)
        register.check(
            not out_of_range.any(), "NEGOTIATION_LEVERAGE_SCALE",
            f"{col} has {int(out_of_range.sum())} value(s) outside [{lo},{hi}]", MODULE,
        )

    bands = cfg["negotiation"]["leverage_bands"]

    def band_for(diff: float) -> str:
        for b in bands:
            if b["min_diff"] <= diff <= b["max_diff"]:
                return b["name"]
        return "Balanced"

    df["leverage_band"] = df["leverage_diff"].apply(band_for)
    return df


def assign_tactics(df: pd.DataFrame, cfg: dict, register: ValidationRegister) -> pd.DataFrame:
    matrix = cfg["negotiation"]["tactics_matrix"]
    min_alternates = cfg["negotiation"]["min_alternates_for_auction"]

    tactics, aggressive_flags, notes = [], [], []
    n_bottleneck_blocked = 0
    n_auction_blocked = 0

    for _, row in df.iterrows():
        entry = matrix[row["leverage_band"]][row["quadrant"]]
        tactic, aggressive, note = entry["tactic"], entry["aggressive"], ""

        # Guard 1: aggressive tactics are NEVER used on Bottleneck categories, no exceptions.
        if row["quadrant"] == "Bottleneck" and aggressive:
            aggressive = False
            tactic = "Volume-commitment trade for price; no auction (Bottleneck override)"
            note = "Aggressive tactic suppressed: Bottleneck categories are supply-constrained regardless of leverage arithmetic."
            n_bottleneck_blocked += 1

        # Guard 2: no auction with <= 1 qualified alternate.
        if "auction" in tactic.lower() and row["qualified_alternates"] <= min_alternates - 1:
            tactic = f"Structured RFQ (auction blocked: only {int(row['qualified_alternates'])} qualified alternate(s))"
            aggressive = False
            note = (note + " " if note else "") + "Auction suppressed: insufficient qualified alternates for competitive tension."
            n_auction_blocked += 1

        tactics.append(tactic)
        aggressive_flags.append(aggressive)
        notes.append(note)

    df = df.copy()
    df["tactic"], df["aggressive"], df["override_note"] = tactics, aggressive_flags, notes

    register.check(
        not ((df["quadrant"] == "Bottleneck") & df["aggressive"]).any(),
        "NEGOTIATION_NO_AGGRESSIVE_ON_BOTTLENECK",
        "An aggressive tactic survived on a Bottleneck category", MODULE,
    )
    register.check(
        not ((df["tactic"].str.contains("auction", case=False)) & (df["qualified_alternates"] <= min_alternates - 1)).any(),
        "NEGOTIATION_NO_AUCTION_WITHOUT_ALTERNATES",
        "An auction survived with <=1 qualified alternate", MODULE,
    )
    register.warn(
        "NEGOTIATION_PLAYBOOK_OVERRIDES",
        f"Playbook overrode the raw leverage arithmetic {n_bottleneck_blocked} time(s) for Bottleneck categories "
        f"and {n_auction_blocked} time(s) for insufficient alternates.",
        MODULE, n_bottleneck_blocked=n_bottleneck_blocked, n_auction_blocked=n_auction_blocked,
    )
    return df


def run_negotiation(
    cube: pd.DataFrame, link_df: pd.DataFrame, suppliers_df: pd.DataFrame,
    categories_df: pd.DataFrame, kraljic_df: pd.DataFrame,
    period0_mask: pd.Series, period1_mask: pd.Series,
    cfg: dict, register: ValidationRegister,
) -> pd.DataFrame:
    inputs_df = build_negotiation_inputs(cube, link_df, suppliers_df, categories_df, kraljic_df, period0_mask, period1_mask, cfg)
    scored_df = compute_leverage(inputs_df, cfg, register)
    final_df = assign_tactics(scored_df, cfg, register)
    return final_df
