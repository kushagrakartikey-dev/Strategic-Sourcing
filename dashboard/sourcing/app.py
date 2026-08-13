"""Strategic Sourcing Intelligence Engine — Plotly Dash app.

Five tabs backed by a single pipeline run: Spend Command Center, Kraljic,
Negotiation, Contract Pipeline, and Optimiser & Validation.

ALL DATA IS SYNTHETIC — see src/sourcing/data_generator.py.

Run with: python dashboard/sourcing/app.py
"""
from __future__ import annotations

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from dash import Input, Output, dcc, html

from src.shared.theme import COLORS
from src.sourcing import visuals as viz
from src.sourcing.pipeline import run_pipeline

RESULTS = run_pipeline(regenerate=False)
CFG = RESULTS["cfg"]


def kpi_card(label: str, value: str, color: str = COLORS["primary"]) -> dbc.Card:
    return dbc.Card(
        dbc.CardBody([
            html.Div(value, style={"fontSize": "28px", "fontWeight": "700", "color": color}),
            html.Div(label, style={"fontSize": "12px", "color": COLORS["neutral"]}),
        ]),
        className="shadow-sm", style={"textAlign": "center", "margin": "6px"},
    )


def kpi_row(cards: list[dbc.Card]) -> dbc.Row:
    return dbc.Row([dbc.Col(c, width=12 // len(cards)) for c in cards], className="mb-3")


def build_spend_tab() -> html.Div:
    hhi_df = RESULTS["hhi"]
    comp = RESULTS["compliance"]
    cards = kpi_row([
        kpi_card("Annualised spend (Cr)", f"{hhi_df['annual_spend_inr_cr'].sum():,.0f}"),
        kpi_card("Categories over HHI threshold", f"{int(hhi_df['high_supply_risk'].sum())}/{len(hhi_df)}", COLORS["risk"]),
        kpi_card("Compliant spend coverage", f"{comp['coverage_pct']:.0%}",
                 COLORS["success"] if comp["coverage_pct"] >= CFG["validation"]["compliance_coverage_target_pct"] else COLORS["risk"]),
        kpi_card("Flagged spend (Cr)", f"{comp['total_flagged_spend_inr_cr']:.0f}", COLORS["risk"]),
    ])
    return html.Div([
        cards,
        dbc.Row([
            dbc.Col(dcc.Graph(figure=viz.fig_hhi_bar(hhi_df, CFG["spend_cube"]["hhi"]["high_risk_threshold"])), width=6),
            dbc.Col(dcc.Graph(figure=viz.fig_pareto(RESULTS["pareto"])), width=6),
        ]),
        dbc.Row([
            dbc.Col(dcc.Graph(figure=viz.fig_pvm_waterfall(RESULTS["pvm"])), width=6),
            dbc.Col(dcc.Graph(figure=viz.fig_compliance_rules(comp["rule_summary"])), width=6),
        ]),
        dbc.Row([dbc.Col(dcc.Graph(figure=viz.fig_buyer_scorecard(comp["buyer_scorecard"])), width=12)]),
    ])


def build_kraljic_tab() -> html.Div:
    kdf = RESULTS["kraljic"]["classified"]
    audit = RESULTS["kraljic"]["kmeans_audit"]
    cards = kpi_row([
        kpi_card("Strategic", str((kdf["quadrant"] == "Strategic").sum())),
        kpi_card("Leverage", str((kdf["quadrant"] == "Leverage").sum())),
        kpi_card("Bottleneck", str((kdf["quadrant"] == "Bottleneck").sum()), COLORS["risk"]),
        kpi_card("Non-critical", str((kdf["quadrant"] == "Non-critical").sum())),
    ])
    audit_text = (f"K-means audit (diagnostic only): silhouette={audit['silhouette']:.2f}, "
                  f"ARI={audit['adjusted_rand_index']:.2f}, agreement={audit['pct_agreement']:.0%}")
    return html.Div([
        cards,
        dbc.Row([dbc.Col(dcc.Graph(figure=viz.fig_kraljic_matrix(kdf, CFG["kraljic"]["quadrant_split"])), width=12)]),
        html.P(audit_text, className="text-muted", style={"marginLeft": "12px"}),
        dbc.Table.from_dataframe(
            kdf[["category_id", "category_name", "quadrant", "sourcing_strategy", "commercial_lever", "realisation_factor"]],
            striped=True, bordered=False, hover=True, size="sm",
        ),
    ])


def build_negotiation_tab() -> html.Div:
    neg = RESULTS["negotiation"]
    cards = kpi_row([
        kpi_card("Relationships scored", str(len(neg))),
        kpi_card("Buyer-Dominant", str((neg["leverage_band"] == "Buyer-Dominant").sum())),
        kpi_card("Supplier-Dominant", str((neg["leverage_band"] == "Supplier-Dominant").sum()), COLORS["risk"]),
        kpi_card("Aggressive tactics recommended", str(neg["aggressive"].sum())),
    ])
    return html.Div([
        cards,
        dbc.Row([dbc.Col(dcc.Graph(figure=viz.fig_leverage_scatter(neg)), width=12)]),
        dbc.Table.from_dataframe(
            neg[["category_id", "supplier_id", "leverage_band", "quadrant", "tactic"]].head(25),
            striped=True, bordered=False, hover=True, size="sm",
        ),
    ])


def build_contracts_tab() -> html.Div:
    contracts = RESULTS["contracts"]
    mc = contracts["monte_carlo"]
    cards = kpi_row([
        kpi_card("Addressed spend (Cr)", f"{contracts['total_addressed_spend_inr_cr']:.0f}"),
        kpi_card("Expected savings (Cr)", f"{contracts['total_expected_savings_inr_cr']:.1f}", COLORS["success"]),
        kpi_card("P10 - P90 (Cr)", f"{mc['portfolio_p10_inr_cr']:.0f} - {mc['portfolio_p90_inr_cr']:.0f}"),
        kpi_card("Silent renewal risk", str(contracts["n_silent_renewal_risk"]), COLORS["risk"]),
    ])
    return html.Div([
        cards,
        dbc.Row([
            dbc.Col(dcc.Graph(figure=viz.fig_monte_carlo_range(mc)), width=6),
            dbc.Col(dcc.Graph(figure=viz.fig_urgency_waves(contracts["pipeline"])), width=6),
        ]),
        dbc.Table.from_dataframe(
            contracts["pipeline"][["contract_id", "category_id", "supplier_id", "urgency", "execution_wave",
                                    "expected_savings_inr_cr", "silent_renewal_risk"]].sort_values("expected_savings_inr_cr", ascending=False).head(25),
            striped=True, bordered=False, hover=True, size="sm",
        ),
    ])


def build_optimiser_tab() -> html.Div:
    award = RESULTS["award"]
    register = RESULTS["register"]
    summary = register.summary()
    cards = kpi_row([
        kpi_card("Reallocation saving (Cr)", f"{award['total_saving_inr_cr']:.1f}", COLORS["success"]),
        kpi_card("Cost-of-compliance categories", str(award["n_cost_of_compliance_categories"]), COLORS["risk"]),
        kpi_card("Validation status", summary["status"], COLORS["success"] if summary["status"] == "PASS" else COLORS["risk"]),
        kpi_card("Errors / Warnings", f"{summary['n_errors']} / {summary['n_warnings']}"),
    ])
    findings_table = pd.DataFrame([
        {"level": f.level, "gate": f.gate, "module": f.module, "message": f.message} for f in register.findings
    ])
    return html.Div([
        cards,
        dbc.Row([dbc.Col(dcc.Graph(figure=viz.fig_cost_frontier(award["portfolio_frontier"])), width=12)]),
        html.H5("Validation Findings", style={"marginTop": "16px", "marginLeft": "12px"}),
        dbc.Table.from_dataframe(findings_table, striped=True, bordered=False, hover=True, size="sm"),
    ])


def build_app() -> dash.Dash:
    app = dash.Dash(__name__, external_stylesheets=[dbc.themes.FLATLY])
    app.title = "Strategic Sourcing Intelligence Engine"

    app.layout = dbc.Container([
        html.Div([
            html.H2("Strategic Sourcing Intelligence Engine", style={"color": COLORS["primary"], "marginTop": "16px"}),
            html.P(f"{CFG['meta']['company_name']} (fictitious) — ALL DATA IS SYNTHETIC — as of {CFG['contracts']['as_of_date']}",
                   className="text-muted"),
        ]),
        dcc.Tabs(id="tabs", value="spend", children=[
            dcc.Tab(label="Spend Command Center", value="spend"),
            dcc.Tab(label="Kraljic", value="kraljic"),
            dcc.Tab(label="Negotiation", value="negotiation"),
            dcc.Tab(label="Contract Pipeline", value="contracts"),
            dcc.Tab(label="Optimiser & Validation", value="optimiser"),
        ]),
        html.Div(id="tab-content", style={"marginTop": "16px"}),
    ], fluid=True)

    @app.callback(Output("tab-content", "children"), Input("tabs", "value"))
    def render_tab(tab: str):
        return {
            "spend": build_spend_tab,
            "kraljic": build_kraljic_tab,
            "negotiation": build_negotiation_tab,
            "contracts": build_contracts_tab,
            "optimiser": build_optimiser_tab,
        }[tab]()

    return app


app = build_app()

if __name__ == "__main__":
    app.run(debug=False, port=8050)
