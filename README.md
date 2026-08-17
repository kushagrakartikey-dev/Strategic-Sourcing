# Strategic Sourcing Intelligence Engine

**Output 1 of the Supply Chain Command Center** — a portfolio project for supply chain consulting, S&OP, strategic sourcing, and procurement analytics roles.

> **ALL DATA IN THIS PROJECT IS SYNTHETIC.** "Bharat Auto Components Ltd" is a fictitious Tier-1 automotive component manufacturer invented for this project. No real company, supplier, buyer, contract, or transaction is represented anywhere in this repository. Data is generated deterministically by [`src/sourcing/data_generator.py`](src/sourcing/data_generator.py) from a causal macro-index → category-price → supplier-price → PO-line chain, with named macro events and deliberately planted, ground-truth-logged policy violations.

**▶ [Open the live dashboard](https://kushagrakartikey-dev.github.io/supply-chain-command-center/)** — 5 tabs, 10 charts, no install required.

*(This is a static export — same charts and figures as the interactive [Dash app](dashboard/sourcing/app.py), rebuilt into one client-side-only HTML page since GitHub Pages can't run a live Python server. Run the Dash app yourself with `python -m dashboard.sourcing.app` for live filtering.)*

## Headline results (this run)

| Metric | Value |
|---|---|
| Annualised addressable spend | **INR 1,899 Cr** across 28 categories, 280 suppliers |
| Categories over the HHI supply-risk threshold | **4 / 28** |
| Compliant spend coverage | **64.5%** vs an 85% target — 1,350 Cr flagged by the 5-rule compliance engine |
| Contract pipeline expected savings | **45.4 Cr/yr** (2.7% of 1,712 Cr addressed spend), P10–P90 **43–48 Cr** |
| Award optimiser reallocation saving | **136.0 Cr**, with 2 categories flagged as a genuine **cost of compliance** |
| Validation status | **PASS** — 0 errors, 8 warnings (all legitimate business findings, not silenced) |

These numbers are intentionally modest where the honest analysis is modest. The contract savings figure (2.7% of addressed spend) is *not* inflated — it is the direct consequence of an internal, Q1-benchmark methodology that is conservative by design (see [Known limitations](#known-limitations)).

## Why each method is defensible

| Module | Method | Why this, not the alternative |
|---|---|---|
| **Spend Cube** | Rule-based compliance engine (5 named-clause rules), not anomaly detection | The output goes into a conversation with a named buyer and must be reproducible by an auditor. An anomaly-detection score can't be explained in a policy review; "this PO breached clause 4.2(a)" can. |
| **Spend Cube** | Exact three-way PVM decomposition, suppliers as mix elements | A two-way (price/volume) split hides whether a spend change came from *which suppliers* won share, not just from price or volume moving. The three-way split reconciles to the cent — asserted at runtime, not just claimed. |
| **Kraljic** | Percentile-ranked drivers before weighting | Spend is right-skewed. A min-max normalisation on raw spend would collapse the whole portfolio into one corner of the matrix; percentile ranking is scale-invariant. |
| **Kraljic** | K-means as an *audit*, not the decision rule | An unsupervised cluster can't be explained to a category manager ("the algorithm put you there"). The rule-based quadrant can ("your risk score is 62, above the 50 split"). K-means is used only to check the rule isn't obviously wrong. |
| **Negotiation** | Two independent 1–10 scores, never blended | "Both sides strong" (high-high) and "neither side strong" (low-low) are different negotiations with the same difference (0). Blending into one index erases exactly the distinction that matters. |
| **Contract Pipeline** | Internal Q1 benchmark, index-adjusted | Fully auditable from our own data — no dependency on a third-party price index we can't defend under questioning. The stated cost is conservatism: it can't catch a whole-market overpricing problem. |
| **Award Optimiser** | MILP over shares, not a greedy heuristic | Concentration caps, minimum award sizes, and incumbent floors interact — a greedy allocation can satisfy each constraint locally and still be globally suboptimal or infeasible. |

## Architecture

```
supply-chain-command-center/
  config/sourcing_config.yaml     # every threshold, weight, and business rule — no module hardcodes a number
  src/shared/                      # config loader, logging, validation harness, visual theme
  src/sourcing/
    data_generator.py              # causal synthetic data + planted, ground-truth-logged violations
    spend_cube.py                  # HHI, Pareto, PVM decomposition, 5-rule compliance engine
    kraljic.py                     # percentile-ranked composites, quadrant strategy, K-means audit
    negotiation.py                 # independent leverage scores, 2-D tactics playbook, hard guards
    contracts.py                   # Q1 benchmark, realisation modelling, Monte Carlo, execution waves
    award_optimizer.py             # PuLP MILP, cap relaxation, cost of compliance, de-risking frontier
    visuals.py, html_report.py     # shared Plotly figures, self-contained executive HTML report
    static_dashboard.py            # static, tab-based dashboard export -> docs/index.html (GitHub Pages)
    excel_report.py                # 12-tab live-formula Excel workbook
    pipeline.py                    # orchestrates all five modules end to end
  dashboard/sourcing/app.py        # Dash app, 5 tabs
  tests/                           # 110 pytest tests
  docs/                            # METHODOLOGY, ASSUMPTIONS, DATA_DICTIONARY, CASE_STUDY, INTERVIEW_PREP
  run_demo.py                      # one command builds everything
  .github/workflows/ci.yml         # pytest + full pipeline on Python 3.11 and 3.12
```

## Running it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # or: pandas numpy scipy scikit-learn pulp plotly dash dash-bootstrap-components openpyxl Faker pytest pyyaml kaleido

python run_demo.py --regenerate   # regenerate data, run the full pipeline, build HTML + Excel outputs
pytest -v                          # 110 tests
python -m dashboard.sourcing.app  # Dash app on http://localhost:8050
```

Outputs land in `outputs/`: `outputs/html/executive_report.html` (self-contained, no server needed), `outputs/excel/sourcing_intelligence.xlsx` (12 tabs, live formulas), and `outputs/reports/validation_report.json` (every ERROR gate and WARN finding from the run).

## Validation harness

Every module writes into one shared `ValidationRegister`, reset at the start of each run. ERROR gates are correctness invariants (PVM reconciles to zero, HHI stays in [0,1], shares sum to 1, MILP capacity is never violated, the de-risking frontier is monotone). WARN findings are business results that stay visible on purpose — compliance coverage below target, a cost-of-compliance category, a silent contract-renewal risk. Nothing gets tuned away to make the dashboard look cleaner.

## Known limitations

- **Contract benchmark is internal.** The 1st-quartile of our own paid prices, index-adjusted to the as-of date. Auditable and reproducible — but it cannot detect if the entire supplier base is overpriced against the external market.
- **Kraljic drivers include 1–5 engineering ratings** (criticality, substitution difficulty, geographic concentration) that are scenario inputs here, not independently observed market data. In a live engagement these come from a structured cross-functional workshop.
- **K-means agreement with the rule (68%) is moderate, not high** — by design. A rule and an unsupervised cluster on the same two axes should broadly agree near the centre of each quadrant and disagree near boundaries; near-perfect agreement would be more suspicious than reassuring.
- **Award optimiser prices are trailing averages**, not live supplier quotes — re-run immediately before any real negotiation.
- **All data is synthetic**, generated from a fixed random seed (42) for reproducibility. Every number in the headline table above will change if the generation parameters in `config/sourcing_config.yaml` change — that is intentional; nothing here should be read as a real number about a real company.

See [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md) for the full, materiality-ranked register.
