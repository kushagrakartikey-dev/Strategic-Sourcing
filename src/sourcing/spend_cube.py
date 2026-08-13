"""Spend Cube — multi-dimensional spend analysis.

Five outputs, each pure functions of the PO-line / contract data plus config:
  1. HHI per category (supply-risk framing, not antitrust)
  2. Pareto concentration (categories and suppliers)
  3. Exact three-way price/volume/mix decomposition, suppliers as mix elements
  4. Tail spend under two independent definitions
  5. A five-rule, clause-traceable compliance engine with a buyer scorecard

All data is SYNTHETIC — see src/sourcing/data_generator.py.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.shared.validation import ValidationRegister

MODULE = "spend_cube"


# ---------------------------------------------------------------------------
# Cube construction
# ---------------------------------------------------------------------------
def build_cube(
    po_df: pd.DataFrame, categories_df: pd.DataFrame, suppliers_df: pd.DataFrame,
) -> pd.DataFrame:
    """Join PO lines to category and supplier attributes into one analysis-ready cube."""
    cube = po_df.merge(
        categories_df[["category_id", "category_name", "l1_family", "criticality_score",
                        "substitution_difficulty_score", "lead_time_days",
                        "geographic_concentration_score", "tooled_part_flag"]],
        on="category_id", how="left",
    ).merge(
        suppliers_df[["supplier_id", "supplier_name", "region", "technical_uniqueness_score"]],
        on="supplier_id", how="left",
    )
    cube["fiscal_month"] = cube["po_date"].dt.to_period("M")
    return cube


# ---------------------------------------------------------------------------
# HHI
# ---------------------------------------------------------------------------
def compute_hhi(cube: pd.DataFrame, cfg: dict, register: ValidationRegister) -> pd.DataFrame:
    threshold = cfg["spend_cube"]["hhi"]["high_risk_threshold"]
    lo, hi = cfg["validation"]["hhi_bounds"]

    cat_total = cube.groupby("category_id")["line_value_inr_cr"].sum()
    sup_cat = cube.groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum()
    shares = sup_cat / cat_total
    hhi = (shares ** 2).groupby(level=0).sum()

    out = hhi.rename("hhi").reset_index()
    out["high_supply_risk"] = out["hhi"] > threshold
    out["annual_spend_inr_cr"] = out["category_id"].map(cat_total / 2.0)  # 24-month window -> annualised
    out["n_suppliers"] = out["category_id"].map(cube.groupby("category_id")["supplier_id"].nunique())

    for _, row in out.iterrows():
        register.check(
            lo - 1e-9 <= row["hhi"] <= hi + 1e-9, "HHI_BOUNDS",
            f"HHI for {row['category_id']} out of [0,1] bounds", MODULE,
            category_id=row["category_id"], hhi=row["hhi"],
        )
    n_high_risk = int(out["high_supply_risk"].sum())
    register.warn(
        "HHI_HIGH_RISK_CATEGORIES",
        f"{n_high_risk} of {len(out)} categories exceed the HHI supply-risk threshold ({threshold}); "
        "high HHI here means concentrated in FEW suppliers, i.e. OUR continuity risk, not our market power.",
        MODULE, n_high_risk=n_high_risk, n_categories=len(out), threshold=threshold,
    )
    return out.sort_values("hhi", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Pareto
# ---------------------------------------------------------------------------
def compute_pareto(cube: pd.DataFrame, dimension: str = "category_id") -> pd.DataFrame:
    totals = cube.groupby(dimension)["line_value_inr_cr"].sum().sort_values(ascending=False)
    cum_share = (totals.cumsum() / totals.sum())
    rank_share = np.arange(1, len(totals) + 1) / len(totals)
    out = pd.DataFrame({
        dimension: totals.index,
        "annual_spend_inr_cr": (totals / 2.0).values,
        "cumulative_spend_share": cum_share.values,
        "cumulative_entity_share": rank_share,
    })
    return out


def pareto_bands(pareto_df: pd.DataFrame, thresholds: list[float]) -> dict[str, dict]:
    bands = {}
    for thr in thresholds:
        n_needed = int((pareto_df["cumulative_spend_share"] <= thr).sum()) + 1
        n_needed = min(n_needed, len(pareto_df))
        entity_share = n_needed / len(pareto_df)
        bands[f"{int(thr * 100)}pct_of_spend"] = {
            "n_entities": n_needed, "entity_share": entity_share, "spend_share_threshold": thr,
        }
    return bands


# ---------------------------------------------------------------------------
# Price / Volume / Mix decomposition (exact, suppliers as mix elements)
# ---------------------------------------------------------------------------
def _period_supplier_stats(cube: pd.DataFrame, category_id: str, period_mask: pd.Series) -> pd.DataFrame:
    sub = cube[(cube["category_id"] == category_id) & period_mask]
    g = sub.groupby("supplier_id").agg(qty=("quantity", "sum"), spend=("line_value_inr_cr", "sum"))
    return g


def compute_pvm_decomposition(
    cube: pd.DataFrame, cfg: dict, register: ValidationRegister,
    period0_mask: pd.Series, period1_mask: pd.Series,
) -> pd.DataFrame:
    tol = cfg["validation"]["pvm_residual_tolerance_inr_cr"]
    rows = []
    for category_id in sorted(cube["category_id"].unique()):
        s0 = _period_supplier_stats(cube, category_id, period0_mask)
        s1 = _period_supplier_stats(cube, category_id, period1_mask)
        suppliers = sorted(set(s0.index) | set(s1.index))
        if not suppliers:
            continue

        qty0 = s0["qty"].reindex(suppliers).fillna(0.0)
        qty1 = s1["qty"].reindex(suppliers).fillna(0.0)
        spend0 = s0["spend"].reindex(suppliers).fillna(0.0)
        spend1 = s1["spend"].reindex(suppliers).fillna(0.0)

        Q0, Q1 = qty0.sum(), qty1.sum()
        Spend0, Spend1 = spend0.sum(), spend1.sum()
        if Q0 <= 0 or Q1 <= 0:
            continue

        # base-period average category price stands in for p0 of suppliers with zero base-period volume
        cat_avg_p0 = Spend0 / Q0
        p0 = np.where(qty0 > 0, np.divide(spend0, qty0, out=np.zeros_like(spend0), where=qty0 > 0), cat_avg_p0)
        p1 = np.where(qty1 > 0, np.divide(spend1, qty1, out=np.zeros_like(spend1), where=qty1 > 0), 0.0)
        m0 = (qty0 / Q0).values
        m1 = (qty1 / Q1).values

        register.assert_close(m0.sum(), 1.0, "PVM_MIX_SHARES_SUM_M0", f"{category_id}: m0 shares don't sum to 1", MODULE,
                               tolerance=cfg["validation"]["shares_sum_tolerance"])
        register.assert_close(m1.sum(), 1.0, "PVM_MIX_SHARES_SUM_M1", f"{category_id}: m1 shares don't sum to 1", MODULE,
                               tolerance=cfg["validation"]["shares_sum_tolerance"])

        P0 = float((m0 * p0).sum())
        volume_effect = (Q1 - Q0) * P0
        mix_effect = Q1 * float(((m1 - m0) * p0).sum())
        price_effect = Q1 * float((m1 * (p1 - p0)).sum())

        delta_spend = Spend1 - Spend0
        total_effect = volume_effect + mix_effect + price_effect
        residual = total_effect - delta_spend

        register.assert_close(
            total_effect, delta_spend, "PVM_EXACT_RECONCILIATION",
            f"{category_id}: PVM effects don't sum to the actual spend change", MODULE,
            tolerance=tol, category_id=category_id, residual=residual,
        )

        rows.append({
            "category_id": category_id, "spend_period0_inr_cr": Spend0, "spend_period1_inr_cr": Spend1,
            "delta_spend_inr_cr": delta_spend, "volume_effect_inr_cr": volume_effect,
            "mix_effect_inr_cr": mix_effect, "price_effect_inr_cr": price_effect,
            "residual_inr_cr": residual, "n_new_suppliers": int(((qty0 == 0) & (qty1 > 0)).sum()),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Tail spend
# ---------------------------------------------------------------------------
def compute_tail_spend(cube: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    ts_cfg = cfg["spend_cube"]["tail_spend"]
    crore = cfg["meta"]["crore_divisor"]
    lakh_in_cr = 0.01
    max_value_annual_cr = ts_cfg["definition_b_max_annual_value_inr_lakh"] * lakh_in_cr

    cat_total = cube.groupby("category_id")["line_value_inr_cr"].sum()
    sup_cat_annual = cube.groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum() / 2.0
    share = (cube.groupby(["category_id", "supplier_id"])["line_value_inr_cr"].sum() / cat_total)

    out = share.rename("category_share").reset_index()
    out["annual_value_inr_cr"] = out.set_index(["category_id", "supplier_id"]).index.map(sup_cat_annual)
    out["tail_by_share"] = out["category_share"] <= ts_cfg["definition_a_max_share_of_category_spend"]
    out["tail_by_value"] = out["annual_value_inr_cr"] <= max_value_annual_cr
    return out


# ---------------------------------------------------------------------------
# Compliance engine — 5 rules, each traceable to a named policy clause
# ---------------------------------------------------------------------------
def rule_r1_split_po(cube: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Flag PO lines that are individually under the approval threshold but
    whose value, summed over every same buyer/supplier/category line within a
    +/- window_days neighbourhood, clears the threshold.

    A rolling neighbourhood (not chain clustering) is used deliberately: an
    unrelated nearby order can only ever help a genuine split clear the sum
    threshold, it can never suppress detection of one — which chain
    clustering could, by merging a split's window with a distant, unrelated,
    individually-large order and voiding the "all legs below threshold" test.
    """
    rule = next(r for r in cfg["spend_cube"]["compliance_rules"] if r["id"] == "R1_SPLIT_PO")
    threshold_cr = rule["threshold_inr_lakh"] * 0.01
    window = rule["window_days"]

    flagged_ids = []
    for (_, _, _), grp in cube.groupby(["buyer_id", "supplier_id", "category_id"]):
        if len(grp) < 2:
            continue
        dates = grp["po_date"].values
        values = grp["line_value_inr_cr"].values
        ids = grp["po_line_id"].values
        for i in range(len(grp)):
            if values[i] >= threshold_cr:
                continue
            gap_days = np.abs((dates - dates[i]) / np.timedelta64(1, "D"))
            neighbourhood = gap_days <= window
            if neighbourhood.sum() >= 2 and values[neighbourhood].sum() >= threshold_cr:
                flagged_ids.append(ids[i])
    return cube[cube["po_line_id"].isin(flagged_ids)].assign(rule_id="R1_SPLIT_PO")


def rule_r2_off_contract(cube: pd.DataFrame, contracts_df: pd.DataFrame) -> pd.DataFrame:
    flagged = []
    for cid, cgrp in cube.groupby("category_id"):
        cat_contracts = contracts_df[contracts_df["category_id"] == cid]
        if cat_contracts.empty:
            continue
        for _, line in cgrp.iterrows():
            active = cat_contracts[(cat_contracts["start_date"] <= line["po_date"]) & (cat_contracts["end_date"] >= line["po_date"])]
            if active.empty:
                continue
            if line["supplier_id"] not in set(active["supplier_id"]):
                flagged.append(line["po_line_id"])
    return cube[cube["po_line_id"].isin(flagged)].assign(rule_id="R2_OFF_CONTRACT")


def rule_r3_single_quote(cube: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    rule = next(r for r in cfg["spend_cube"]["compliance_rules"] if r["id"] == "R3_SINGLE_QUOTE")
    threshold_cr = rule["value_threshold_inr_lakh"] * 0.01
    first_seen = cube.sort_values("po_date").groupby(["supplier_id", "category_id"]).first().reset_index()
    qualifying = first_seen[first_seen["line_value_inr_cr"] >= threshold_cr]
    flagged = qualifying[qualifying["n_quotes"] <= 1]
    return cube[cube["po_line_id"].isin(flagged["po_line_id"])].assign(rule_id="R3_SINGLE_QUOTE")


def rule_r4_expired_contract(cube: pd.DataFrame, contracts_df: pd.DataFrame) -> pd.DataFrame:
    flagged = []
    for (cid, sid), cgrp in cube.groupby(["category_id", "supplier_id"]):
        pair_contracts = contracts_df[(contracts_df["category_id"] == cid) & (contracts_df["supplier_id"] == sid)]
        if pair_contracts.empty:
            continue
        for _, line in cgrp.iterrows():
            active = pair_contracts[(pair_contracts["start_date"] <= line["po_date"]) & (pair_contracts["end_date"] >= line["po_date"])]
            expired_available = pair_contracts[pair_contracts["end_date"] < line["po_date"]]
            if active.empty and not expired_available.empty:
                flagged.append(line["po_line_id"])
    return cube[cube["po_line_id"].isin(flagged)].assign(rule_id="R4_EXPIRED_CONTRACT")


def rule_r5_maverick_tail(cube: pd.DataFrame, link_df: pd.DataFrame, tail_df: pd.DataFrame) -> pd.DataFrame:
    preferred = link_df[link_df["is_preferred"]].set_index("category_id")["supplier_id"].to_dict()
    tail_pairs = set(zip(tail_df.loc[tail_df["tail_by_value"], "category_id"], tail_df.loc[tail_df["tail_by_value"], "supplier_id"]))

    def is_maverick(row) -> bool:
        pref = preferred.get(row["category_id"])
        if pref is None or row["supplier_id"] == pref:
            return False
        return (row["category_id"], row["supplier_id"]) in tail_pairs

    mask = cube.apply(is_maverick, axis=1)
    return cube[mask].assign(rule_id="R5_MAVERICK_TAIL")


def run_compliance_engine(
    cube: pd.DataFrame, contracts_df: pd.DataFrame, link_df: pd.DataFrame,
    tail_df: pd.DataFrame, cfg: dict, register: ValidationRegister,
) -> dict:
    r1 = rule_r1_split_po(cube, cfg)
    r2 = rule_r2_off_contract(cube, contracts_df)
    r3 = rule_r3_single_quote(cube, cfg)
    r4 = rule_r4_expired_contract(cube, contracts_df)
    r5 = rule_r5_maverick_tail(cube, link_df, tail_df)

    all_flags = pd.concat([r1, r2, r3, r4, r5], ignore_index=True) if any(len(x) for x in [r1, r2, r3, r4, r5]) else cube.iloc[0:0].assign(rule_id="")

    rule_summary = []
    total_spend = cube["line_value_inr_cr"].sum()
    for rule in cfg["spend_cube"]["compliance_rules"]:
        rid = rule["id"]
        rdf = all_flags[all_flags["rule_id"] == rid]
        leakage = float(rdf["line_value_inr_cr"].sum())
        rule_summary.append({
            "rule_id": rid, "clause": rule["clause"], "description": rule["description"],
            "n_lines_flagged": int(len(rdf)), "flagged_spend_inr_cr": leakage,
            "flagged_spend_pct_of_total": (leakage / total_spend) if total_spend else 0.0,
        })
    rule_summary_df = pd.DataFrame(rule_summary)

    # de-duplicated total (a line can trip more than one rule)
    unique_flagged_ids = all_flags["po_line_id"].unique()
    total_flagged_spend = float(cube[cube["po_line_id"].isin(unique_flagged_ids)]["line_value_inr_cr"].sum())
    coverage_pct = 1 - (total_flagged_spend / total_spend if total_spend else 0.0)

    register.check(
        coverage_pct >= cfg["validation"]["compliance_coverage_target_pct"],
        "COMPLIANCE_COVERAGE_TARGET",
        f"Compliant spend coverage {coverage_pct:.1%} is below the {cfg['validation']['compliance_coverage_target_pct']:.0%} target",
        MODULE, level="WARN", coverage_pct=coverage_pct,
    )

    buyer_totals = cube.groupby("buyer_id")["line_value_inr_cr"].agg(total_spend="sum", total_lines="count")
    buyer_flagged = cube[cube["po_line_id"].isin(unique_flagged_ids)].groupby("buyer_id")["line_value_inr_cr"].agg(
        flagged_spend="sum", flagged_lines="count",
    )
    scorecard = buyer_totals.join(buyer_flagged, how="left").fillna(0.0)
    scorecard["compliance_rate"] = 1 - (scorecard["flagged_spend"] / scorecard["total_spend"]).clip(upper=1.0)
    scorecard = scorecard.reset_index().sort_values("compliance_rate")

    return {
        "flagged_lines": all_flags,
        "rule_summary": rule_summary_df,
        "total_flagged_spend_inr_cr": total_flagged_spend,
        "coverage_pct": coverage_pct,
        "buyer_scorecard": scorecard,
    }
