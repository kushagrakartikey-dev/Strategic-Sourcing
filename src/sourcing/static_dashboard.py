"""Static, tab-based dashboard — a client-side-only mirror of dashboard/sourcing/app.py.

The real Dash app needs a running Python server (server-side callbacks); this
module renders the same five tabs, KPI cards, and charts as one self-contained
HTML file with pure CSS/JS tab-switching, so it can be published on GitHub
Pages (or opened locally) with no server and no install.

ALL DATA IS SYNTHETIC — see src/sourcing/data_generator.py.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.io as pio
from plotly.offline import get_plotlyjs

from src.shared.theme import COLORS, FONT_FAMILY
from src.sourcing import visuals as viz

CSS = f"""
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: {FONT_FAMILY}; color: #1a1a1a; margin: 0; background: #fff; }}
  .container {{ max-width: 1280px; margin: 0 auto; padding: 0 24px 80px; }}
  header {{ background: {COLORS['primary']}; color: #fff; padding: 28px 24px; }}
  header h1 {{ margin: 0 0 6px; font-size: 26px; }}
  header p {{ margin: 4px 0; opacity: 0.9; font-size: 14px; }}
  .disclaimer {{ background: {COLORS['accent']}22; border-left: 4px solid {COLORS['accent']}; padding: 10px 16px; margin: 20px 0; font-size: 13px; }}
  nav.tabs {{ display: flex; gap: 4px; border-bottom: 2px solid {COLORS['surface']}; margin: 16px 0 24px; flex-wrap: wrap; }}
  nav.tabs button {{ font-family: inherit; font-size: 14px; padding: 10px 18px; border: none; background: none;
    cursor: pointer; color: {COLORS['neutral']}; border-bottom: 3px solid transparent; }}
  nav.tabs button.active {{ color: {COLORS['primary']}; font-weight: 700; border-bottom-color: {COLORS['primary']}; }}
  nav.tabs button:hover {{ color: {COLORS['primary']}; }}
  .tab-panel {{ display: none; }}
  .tab-panel.active {{ display: block; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 8px 0 28px; }}
  .kpi {{ background: {COLORS['surface']}; border-radius: 8px; padding: 14px; text-align: center; border: 1px solid #e3e6ea; }}
  .kpi .value {{ font-size: 24px; font-weight: 700; color: {COLORS['primary']}; }}
  .kpi .label {{ font-size: 11px; color: {COLORS['neutral']}; margin-top: 4px; }}
  .chart-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  .chart-grid.single {{ grid-template-columns: 1fr; }}
  h3 {{ color: {COLORS['primary']}; margin-top: 32px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0 24px; font-size: 13px; }}
  th, td {{ text-align: left; padding: 7px 9px; border-bottom: 1px solid #e3e6ea; }}
  th {{ background: {COLORS['surface']}; }}
  .muted {{ color: {COLORS['neutral']}; font-size: 13px; }}
  footer {{ text-align: center; color: {COLORS['neutral']}; font-size: 12px; margin-top: 50px; }}
  @media (max-width: 900px) {{ .chart-grid {{ grid-template-columns: 1fr; }} .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
</style>
"""

JS = """
<script>
function showTab(id) {
  document.querySelectorAll('.tab-panel').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('nav.tabs button').forEach(el => el.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  document.getElementById('btn-' + id).classList.add('active');
  window.scrollTo({top: 0, behavior: 'instant'});
}
</script>
"""


def _kpi(value: str, label: str) -> str:
    return f'<div class="kpi"><div class="value">{value}</div><div class="label">{label}</div></div>'


def _fig(fig, div_id: str) -> str:
    return pio.to_html(fig, full_html=False, include_plotlyjs=False, div_id=div_id)


def _table(df: pd.DataFrame, columns: list[str], headers: list[str] | None = None) -> str:
    headers = headers or columns
    head = "".join(f"<th>{h}</th>" for h in headers)
    rows = "".join(
        "<tr>" + "".join(f"<td>{row[c]}</td>" for c in columns) + "</tr>"
        for _, row in df[columns].iterrows()
    )
    return f"<table><tr>{head}</tr>{rows}</table>"


def build_dashboard(results: dict) -> str:
    cfg = results["cfg"]
    hhi_df, kraljic = results["hhi"], results["kraljic"]["classified"]
    compliance, contracts, award = results["compliance"], results["contracts"], results["award"]
    negotiation = results["negotiation"]
    register = results["register"]
    summary = register.summary()
    mc = contracts["monte_carlo"]

    # ---- Tab 1: Spend Command Center ----
    spend_kpis = (
        _kpi(f"{hhi_df['annual_spend_inr_cr'].sum():,.0f} Cr", "Annualised spend")
        + _kpi(f"{int(hhi_df['high_supply_risk'].sum())}/{len(hhi_df)}", "Categories over HHI threshold")
        + _kpi(f"{compliance['coverage_pct']:.0%}", "Compliant spend coverage")
        + _kpi(f"{compliance['total_flagged_spend_inr_cr']:.0f} Cr", "Flagged spend")
    )
    spend_charts = (
        f'<div class="chart-grid">{_fig(viz.fig_hhi_bar(hhi_df, cfg["spend_cube"]["hhi"]["high_risk_threshold"]), "fig_hhi")}'
        f'{_fig(viz.fig_pareto(results["pareto"]), "fig_pareto")}</div>'
        f'<div class="chart-grid">{_fig(viz.fig_pvm_waterfall(results["pvm"]), "fig_pvm")}'
        f'{_fig(viz.fig_compliance_rules(compliance["rule_summary"]), "fig_compliance")}</div>'
        f'<div class="chart-grid single">{_fig(viz.fig_buyer_scorecard(compliance["buyer_scorecard"]), "fig_scorecard")}</div>'
    )

    # ---- Tab 2: Kraljic ----
    kraljic_kpis = (
        _kpi(str((kraljic["quadrant"] == "Strategic").sum()), "Strategic")
        + _kpi(str((kraljic["quadrant"] == "Leverage").sum()), "Leverage")
        + _kpi(str((kraljic["quadrant"] == "Bottleneck").sum()), "Bottleneck")
        + _kpi(str((kraljic["quadrant"] == "Non-critical").sum()), "Non-critical")
    )
    audit = results["kraljic"]["kmeans_audit"]
    kraljic_html = (
        f'<div class="chart-grid single">{_fig(viz.fig_kraljic_matrix(kraljic, cfg["kraljic"]["quadrant_split"]), "fig_kraljic")}</div>'
        f'<p class="muted">K-means audit (diagnostic only): silhouette={audit["silhouette"]:.2f}, '
        f'ARI={audit["adjusted_rand_index"]:.2f}, agreement={audit["pct_agreement"]:.0%}</p>'
        + _table(kraljic.sort_values("profit_impact", ascending=False),
                 ["category_id", "category_name", "quadrant", "sourcing_strategy", "commercial_lever"],
                 ["Category", "Name", "Quadrant", "Sourcing strategy", "Commercial lever"])
    )

    # ---- Tab 3: Negotiation ----
    neg_kpis = (
        _kpi(str(len(negotiation)), "Relationships scored")
        + _kpi(str((negotiation["leverage_band"] == "Buyer-Dominant").sum()), "Buyer-Dominant")
        + _kpi(str((negotiation["leverage_band"] == "Supplier-Dominant").sum()), "Supplier-Dominant")
        + _kpi(str(int(negotiation["aggressive"].sum())), "Aggressive tactics recommended")
    )
    neg_html = (
        f'<div class="chart-grid single">{_fig(viz.fig_leverage_scatter(negotiation), "fig_leverage")}</div>'
        + _table(negotiation.sort_values("leverage_diff", ascending=False).head(25),
                 ["category_id", "supplier_id", "leverage_band", "quadrant", "tactic"],
                 ["Category", "Supplier", "Leverage band", "Quadrant", "Recommended tactic"])
    )

    # ---- Tab 4: Contract Pipeline ----
    contract_kpis = (
        _kpi(f"{contracts['total_addressed_spend_inr_cr']:.0f} Cr", "Addressed spend")
        + _kpi(f"{contracts['total_expected_savings_inr_cr']:.1f} Cr", "Expected savings")
        + _kpi(f"{mc['portfolio_p10_inr_cr']:.0f} - {mc['portfolio_p90_inr_cr']:.0f} Cr", "P10 - P90")
        + _kpi(str(contracts["n_silent_renewal_risk"]), "Silent renewal risk")
    )
    contract_html = (
        f'<div class="chart-grid">{_fig(viz.fig_monte_carlo_range(mc), "fig_mc")}'
        f'{_fig(viz.fig_urgency_waves(contracts["pipeline"]), "fig_waves")}</div>'
        + _table(contracts["pipeline"].sort_values("expected_savings_inr_cr", ascending=False).head(25),
                 ["contract_id", "category_id", "supplier_id", "urgency", "execution_wave", "expected_savings_inr_cr"],
                 ["Contract", "Category", "Supplier", "Urgency", "Execution wave", "Expected savings (Cr)"])
    )

    # ---- Tab 5: Optimiser & Validation ----
    opt_kpis = (
        _kpi(f"{award['total_saving_inr_cr']:.1f} Cr", "Reallocation saving")
        + _kpi(str(award["n_cost_of_compliance_categories"]), "Cost-of-compliance categories")
        + _kpi(summary["status"], "Validation status")
        + _kpi(f"{summary['n_errors']} / {summary['n_warnings']}", "Errors / Warnings")
    )
    findings_df = pd.DataFrame([
        {"level": f.level, "gate": f.gate, "module": f.module, "message": f.message} for f in register.findings
    ])
    opt_html = (
        f'<div class="chart-grid single">{_fig(viz.fig_cost_frontier(award["portfolio_frontier"]), "fig_frontier")}</div>'
        + "<h3>Validation Findings</h3>"
        + _table(findings_df, ["level", "gate", "module", "message"], ["Level", "Gate", "Module", "Message"])
    )

    tabs = [
        ("spend", "Spend Command Center", spend_kpis, spend_charts),
        ("kraljic", "Kraljic", kraljic_kpis, kraljic_html),
        ("negotiation", "Negotiation", neg_kpis, neg_html),
        ("contracts", "Contract Pipeline", contract_kpis, contract_html),
        ("optimiser", "Optimiser & Validation", opt_kpis, opt_html),
    ]

    nav_buttons = "".join(
        f'<button id="btn-{tid}" class="{"active" if i == 0 else ""}" onclick="showTab(\'{tid}\')">{label}</button>'
        for i, (tid, label, _, _) in enumerate(tabs)
    )
    panels = "".join(
        f'<div id="{tid}" class="tab-panel {"active" if i == 0 else ""}">'
        f'<div class="kpi-grid">{kpis}</div>{body}</div>'
        for i, (tid, _, kpis, body) in enumerate(tabs)
    )

    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Strategic Sourcing Intelligence Engine: Dashboard</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
{CSS}
<script>{get_plotlyjs()}</script>
</head><body>
<header><div class="container">
  <h1>Strategic Sourcing Intelligence Engine</h1>
  <p>{cfg['meta']['company_name']} (fictitious) &middot; ALL DATA IS SYNTHETIC &middot; as of {cfg['contracts']['as_of_date']}</p>
</div></header>
<div class="container">
  <div class="disclaimer"><b>All data on this page is synthetic</b>, generated for portfolio demonstration.
    No real company, supplier, contract, or transaction is represented. See
    <a href="https://github.com/kushagrakartikey-dev/supply-chain-command-center">the source repo</a> for methodology, tests, and assumptions.</div>
  <nav class="tabs">{nav_buttons}</nav>
  {panels}
  <footer>Strategic Sourcing Intelligence Engine &middot; synthetic data &middot; static export of dashboard/sourcing/app.py</footer>
</div>
{JS}
</body></html>"""


def write_dashboard(results: dict, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_dashboard(results), encoding="utf-8")
    return out_path
