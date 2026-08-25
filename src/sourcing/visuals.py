"""Shared Plotly figure builders, used by the Dash app and the HTML report."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.shared.theme import COLORS, QUADRANT_COLORS, apply_theme


def fig_hhi_bar(hhi_df: pd.DataFrame, threshold: float) -> go.Figure:
    df = hhi_df.sort_values("hhi", ascending=True)
    colors = [COLORS["risk"] if v > threshold else COLORS["secondary"] for v in df["hhi"]]
    fig = go.Figure(go.Bar(x=df["hhi"], y=df["category_id"], orientation="h", marker_color=colors,
                            hovertext=df["category_id"], customdata=df["n_suppliers"],
                            hovertemplate="%{y}<br>HHI=%{x:.3f}<br>suppliers=%{customdata}<extra></extra>"))
    fig.add_vline(x=threshold, line_dash="dash", line_color=COLORS["risk"], annotation_text=f"risk threshold {threshold}")
    fig.update_layout(title="HHI by Category (supply-risk framing: high HHI means concentrated in few suppliers)",
                       xaxis_title="HHI", yaxis_title=None, height=650)
    return apply_theme(fig)


def fig_pareto(pareto_df: pd.DataFrame, dimension: str = "category_id") -> go.Figure:
    df = pareto_df.copy()
    fig = go.Figure()
    fig.add_bar(x=df[dimension], y=df["annual_spend_inr_cr"], name="Annual spend (Cr)", marker_color=COLORS["secondary"])
    fig.add_scatter(x=df[dimension], y=df["cumulative_spend_share"] * 100, name="Cumulative spend %",
                     yaxis="y2", mode="lines+markers", line_color=COLORS["accent"])
    fig.update_layout(
        title="Pareto Concentration of Spend", yaxis=dict(title="Annual spend (INR Cr)"),
        yaxis2=dict(title="Cumulative % of spend", overlaying="y", side="right", range=[0, 105]),
        xaxis_title=None, height=450,
    )
    return apply_theme(fig)


def fig_pvm_waterfall(pvm_df: pd.DataFrame) -> go.Figure:
    total = pvm_df[["volume_effect_inr_cr", "mix_effect_inr_cr", "price_effect_inr_cr"]].sum()
    labels = ["Volume effect", "Mix effect", "Price effect", "Net spend change"]
    values = [total["volume_effect_inr_cr"], total["mix_effect_inr_cr"], total["price_effect_inr_cr"], total.sum()]
    fig = go.Figure(go.Waterfall(
        x=labels, y=values, measure=["relative", "relative", "relative", "total"],
        connector={"line": {"color": COLORS["neutral"]}},
        decreasing={"marker": {"color": COLORS["success"]}}, increasing={"marker": {"color": COLORS["risk"]}},
        totals={"marker": {"color": COLORS["primary"]}},
    ))
    fig.update_layout(title="Price / Volume / Mix Decomposition (portfolio total, INR Cr)", height=450)
    return apply_theme(fig)


def fig_kraljic_matrix(classified_df: pd.DataFrame, split: float) -> go.Figure:
    fig = px.scatter(
        classified_df, x="supply_risk", y="profit_impact", color="quadrant",
        size=classified_df["profit_impact"].clip(lower=5), hover_name="category_name",
        color_discrete_map=QUADRANT_COLORS,
        labels={"supply_risk": "Supply Risk (0-100)", "profit_impact": "Profit Impact (0-100)"},
    )
    fig.add_vline(x=split, line_dash="dash", line_color=COLORS["neutral"])
    fig.add_hline(y=split, line_dash="dash", line_color=COLORS["neutral"])
    fig.update_layout(title="Kraljic Matrix", height=600)
    return apply_theme(fig)


def fig_leverage_scatter(negotiation_df: pd.DataFrame) -> go.Figure:
    fig = px.scatter(
        negotiation_df, x="supplier_leverage", y="buyer_leverage", color="leverage_band",
        hover_data=["category_id", "supplier_id", "tactic"],
        labels={"supplier_leverage": "Supplier Leverage (1-10)", "buyer_leverage": "Buyer Leverage (1-10)"},
    )
    fig.add_shape(type="line", x0=1, y0=1, x1=10, y1=10, line=dict(color=COLORS["neutral"], dash="dot"))
    fig.update_layout(title="Negotiation Leverage: Buyer vs Supplier (independent axes)", height=600)
    return apply_theme(fig)


def fig_monte_carlo_range(mc: dict) -> go.Figure:
    fig = go.Figure(go.Histogram(x=mc["portfolio_samples"], marker_color=COLORS["secondary"], nbinsx=60))
    for label, val, color in [
        ("P10", mc["portfolio_p10_inr_cr"], COLORS["risk"]),
        ("P50", mc["portfolio_p50_inr_cr"], COLORS["primary"]),
        ("P90", mc["portfolio_p90_inr_cr"], COLORS["success"]),
    ]:
        fig.add_vline(x=val, line_dash="dash", line_color=color, annotation_text=f"{label}={val:.0f} Cr")
    fig.update_layout(title="Monte Carlo Distribution: Portfolio Realised Savings (10,000 runs)",
                       xaxis_title="Realised savings (INR Cr)", height=450)
    return apply_theme(fig)


def fig_urgency_waves(pipeline_df: pd.DataFrame) -> go.Figure:
    counts = pipeline_df.groupby(["execution_wave", "urgency"]).size().reset_index(name="n")
    fig = px.bar(counts, x="execution_wave", y="n", color="urgency", barmode="stack")
    fig.update_layout(title="Contract Execution Waves by Urgency", height=450, xaxis_title=None, yaxis_title="Contracts")
    return apply_theme(fig)


def fig_cost_frontier(portfolio_frontier: pd.DataFrame) -> go.Figure:
    fig = go.Figure(go.Scatter(x=portfolio_frontier["cap"] * 100, y=portfolio_frontier["cost_inr_cr"],
                                mode="lines+markers", line_color=COLORS["primary"]))
    fig.update_layout(title="Cost-of-De-Risking Frontier (loosening the concentration cap never costs more)",
                       xaxis_title="Concentration cap (%)", yaxis_title="Portfolio cost (INR Cr)", height=450)
    return apply_theme(fig)


def fig_buyer_scorecard(scorecard_df: pd.DataFrame) -> go.Figure:
    df = scorecard_df.sort_values("compliance_rate")
    fig = go.Figure(go.Bar(x=df["compliance_rate"] * 100, y=df["buyer_id"], orientation="h",
                            marker_color=COLORS["accent"]))
    fig.update_layout(title="Buyer Compliance Scorecard", xaxis_title="Compliance rate (%)", height=450)
    return apply_theme(fig)


def fig_compliance_rules(rule_summary_df: pd.DataFrame) -> go.Figure:
    fig = go.Figure(go.Bar(x=rule_summary_df["rule_id"], y=rule_summary_df["flagged_spend_inr_cr"],
                            marker_color=COLORS["risk"], text=rule_summary_df["n_lines_flagged"],
                            texttemplate="%{text} lines", textposition="outside"))
    fig.update_layout(title="Compliance Leakage by Rule", yaxis_title="Flagged spend (INR Cr)", height=450, xaxis_title=None)
    return apply_theme(fig)
