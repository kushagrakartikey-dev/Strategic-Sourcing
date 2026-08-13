# Methodology

Every formula used in this project, why it was chosen, and what the alternative would have cost.
All figures are synthetic — see [`src/sourcing/data_generator.py`](../src/sourcing/data_generator.py).

## 1. Spend Cube

### HHI (Herfindahl-Hirschman Index)

```
HHI_category = Σ (supplier_share_i)²
```

Standard antitrust formula, re-purposed here for **supply risk**, not market power: a high HHI means our spend is concentrated in few suppliers — *our* continuity risk, not our leverage over the market. The 0.25 flag threshold is the FTC/DOJ "moderately concentrated" convention, reused because it is a well-known, defensible reference point rather than an arbitrary number.

**Alternative considered:** counting active suppliers per category. Rejected because a category with 10 suppliers where one holds 90% of spend is *more* concentrated than a category with 3 equal suppliers — a raw count can't see that.

### Price / Volume / Mix decomposition

```
Volume = (Q1 - Q0) * P0
Mix    = Q1 * Σ (m1i - m0i) * p0i
Price  = Q1 * Σ  m1i * (p1i - p0i)
```

where `Q` is total category quantity, `P0 = Σ m0i·p0i` is the base-period weighted average price, `m` is a supplier's mix share, and `p` is a supplier's unit price. This is the standard three-way variance decomposition from management accounting, extended so **suppliers are the mix elements** rather than SKUs — the natural unit of "who won share" in a sourcing context.

Algebraically, `Volume + Mix + Price ≡ Spend1 - Spend0` for *any* choice of `p0i` for a supplier with zero base-period volume, because that term is always multiplied by `m0i = 0`. New suppliers are given the base-period **category average price** as their `p0i` purely for interpretability of the *Mix* term's split between individual suppliers — it has zero effect on the portfolio-level identity, which is verified at runtime (`PVM_EXACT_RECONCILIATION` gate, tolerance 1e-6).

**Alternative considered:** a simple two-way price/volume split on total category spend. Rejected because it can't say *whose* price or volume moved — the answer a buyer actually needs when three suppliers all show up in one category's spend change.

### Compliance engine (rule-based, not anomaly detection)

Five independent rules, each traceable to a named policy clause (`config/sourcing_config.yaml → spend_cube.compliance_rules`):

| Rule | Logic |
|---|---|
| R1 Split PO | For every (buyer, supplier, category), each line under the approval threshold is flagged if the sum of ALL same-key lines within a `±window_days` neighbourhood clears the threshold. A **rolling neighbourhood**, not chain clustering, is used deliberately — chain clustering can merge a genuine split with a distant, unrelated, individually-large order and void the "all legs below threshold" test, silently losing a true positive. |
| R2 Off-contract | A line is flagged if the category has *any* active contract at that date and the specific supplier is not a party to it. |
| R3 Single quote | The first-ever PO to a (supplier, category) pair, above a value threshold, with `n_quotes <= 1`. |
| R4 Expired contract | A line placed against a supplier/category pair whose only applicable contract has already expired. |
| R5 Maverick tail | Spend with a non-preferred, small ("tail-by-value") supplier in a category that has a designated preferred supplier. |

**Why rule-based, not anomaly detection:** the output goes into a conversation with a named buyer and must be reproducible by an auditor. A rule's verdict is "you breached clause 4.2(a)" — checkable line by line. An anomaly score's verdict is "the model thought this was unusual" — not something a buyer can contest or a policy team can act on directly.

### Tail spend — two independent definitions

- **Definition A** (share-based): a supplier holding ≤2% of category spend.
- **Definition B** (value-based): a supplier below INR 15L/year regardless of share.

Deliberately kept as two separate flags rather than combined, because they disagree on purpose: a supplier can hold 1.5% of a INR 2 Cr category (small share, meaningful value) or 1.5% of a INR 5 Cr category (small share, negligible value) — collapsing them into one "tail" definition hides which situation you're in.

## 2. Kraljic Matrix

### Percentile-ranked composites

```
Profit Impact = Σ weight_i * percentile_rank(driver_i) * 100
Supply Risk   = Σ weight_j * percentile_rank(driver_j) * 100
```

Every driver is percentile-ranked to 0–100 **before** weighting. Spend is right-skewed (a handful of categories dominate total spend); a min-max normalisation on raw spend would put nearly every category near 0 and a couple near 100, destroying the matrix's ability to differentiate the middle of the portfolio. Percentile ranking is scale- and skew-invariant by construction.

**Alternative considered:** z-scores. Rejected because a z-score assumes roughly normal, symmetric drivers — spend and HHI are neither.

### K-means as an audit, not a replacement

K-means (k=4) is fit on the same two axes and compared to the rule via silhouette score, adjusted Rand index, and % agreement (optimal-matching contingency, `scipy.optimize.linear_sum_assignment`). It never overwrites the rule's quadrant assignment. This matters for defensibility: a category manager can be told "your Supply Risk score is 62, above the 50-point split" — they cannot be told "the unsupervised clustering algorithm decided your category is Strategic" and be expected to act on it.

### Weight-shock sensitivity

Every individual driver weight is shocked ±50% (renormalising the other weights on that axis to sum to 1), the quadrant is recomputed, and the % of categories that flip quadrant is reported per shock scenario. This answers "how much would a reasonable disagreement about the weights change the answer?" — the single most common pushback a Kraljic exercise gets in a real workshop.

### Borderline flag

A category within `borderline_margin_points` (5) of the 50-point split on *either* axis is flagged Borderline — the exercise is honest that a score of 51 and a score of 49 are not meaningfully different categories, even though they land in different quadrants.

## 3. Negotiation Leverage

### Two independent scores, never blended

```
buyer_leverage    = Σ weight_i * score(driver_i)     ∈ [1, 10]
supplier_leverage = Σ weight_j * score(driver_j)     ∈ [1, 10]
leverage_diff     = buyer_leverage - supplier_leverage
```

Deliberately kept as two numbers plus their difference, not one blended index. "Both sides strong" (9, 9 → diff 0) and "neither side strong" (2, 2 → diff 0) have the *same* difference but are completely different negotiations — one is high-stakes and mutually dependent, the other is low-stakes and low-priority. A single index collapses exactly the distinction a negotiator needs.

### Monotone anchor pairs

Every driver maps from an *observable* quantity via an explicit anchor pair, e.g. `qualified_alternates`: 0 alternates → score 1, 6+ alternates → score 10, linear in between. No subjective 1–10 inputs anywhere in this module — every score traces back to a number someone could look up (alternate count, revenue share, capacity utilisation).

### Tactics playbook with hard guards

Tactics come from a 2-D lookup (leverage band × Kraljic quadrant). Two guards sit in *code*, not just config, and are checked at runtime regardless of what the arithmetic says:

1. No aggressive tactic is ever recommended on a Bottleneck category (`NEGOTIATION_NO_AGGRESSIVE_ON_BOTTLENECK` gate).
2. No auction is ever recommended with ≤1 qualified alternate (`NEGOTIATION_NO_AUCTION_WITHOUT_ALTERNATES` gate).

## 4. Contract Pipeline

### Benchmark

```
benchmark_price = P25(unit_price paid across the category, index-adjusted to as-of date)
```

An **internal** benchmark, deliberately — every number it's built from is our own transaction history, fully reproducible and auditable. The explicit limitation: it cannot detect if the *entire* supplier base is overpriced relative to the external market, because there's no external reference point in the calculation. Chosen over scraping or licensing an external index specifically because an internal number can be defended line-by-line in a negotiation; an external index's methodology usually can't be.

### Realisation — a single composition, not a double discount

```
realisation_pct    = quadrant_factor * leverage_modifier
leverage_modifier  = clip(1.0 + leverage_diff * per_point, min_mod, max_mod)   # centred on 1.0
expected_savings   = gross_savings_potential * realisation_pct
```

The quadrant factor already encodes how hard a category is to negotiate (Leverage categories realise 85% of identified savings; Bottleneck categories realise only 25%, because you're the one with less power there). The leverage modifier is centred on **1.0** and nudges that baseline up or down for the *specific relationship* — it does not stack as an independent second discount, which would double-count the same underlying difficulty twice. Verified directly: `test_realisation_is_single_composition_not_double_discount` asserts a leverage_diff of 0 gives `realisation_pct == quadrant_factor` exactly.

### Urgency and silent renewal risk

```
usable_days = days_to_expiry - notice_period_days
```

The number that actually matters operationally isn't "days until the contract ends" — it's days until the *decision window* closes. A contract with 90 days left and a 60-day notice period gives you 30 usable days, not 90. `silent_renewal_risk` flags `auto_renew = True` contracts where `usable_days <= 0` — the notice window has already passed, so the contract will renew whether or not anyone intended it to.

### Monte Carlo

10,000 draws per contract from a Beta distribution centred on `realisation_pct`, concentration parameter 12 (config-set — higher means tighter around the mean). Beta is the natural choice because realisation is bounded in [0,1] by construction; a Normal distribution would need truncation and could sample nonsensical values outside the bound. Per-contract P10/P50/P90 are computed analytically via the Beta quantile function (`scipy.stats.beta.ppf`) — exact, no sampling noise. The portfolio-level distribution is a genuine joint Monte Carlo (10,000 correlated-by-construction draws, one per contract, summed per run), because the portfolio total's uncertainty is not simply the sum of each contract's individual P10/P50/P90.

## 5. Award Optimiser

### MILP formulation

Per category:

```
minimise   Σ_s price_s * volume * x_s  +  Σ_s switching_pct * price_s * volume * z_s
subject to Σ_s x_s = 1
           x_s <= concentration_cap[quadrant]                    (POLICY — relaxable)
           x_s <= capacity_share_s                                (PHYSICAL — never relaxed)
           x_s <= y_s,  x_s >= min_award_share * y_s
           min_suppliers[quadrant] <= Σ_s y_s <= max_suppliers[quadrant]
           x_incumbent >= incumbent_floor                          (tooled parts only)
           z_s >= x_s - current_share_s        (non-incumbents only)
```

`x_s` (continuous share), `y_s` (binary awarded), `z_s` (continuous incremental award to a non-incumbent, the base for the switching-cost penalty). A MILP, not a greedy heuristic, because the constraints interact: the concentration cap, minimum award size, and incumbent floor can each be individually satisfiable while a greedy allocation that satisfies them one at a time ends up globally suboptimal or even infeasible.

### Policy relaxation vs physical capacity

If the baseline concentration cap makes a category infeasible, a binary search finds the **minimum** cap that admits a feasible solution and reports the relaxation as a named finding (`MILP_CAP_RELAXED`). Physical supplier capacity is never touched in this search — checked explicitly at runtime (`MILP_CAPACITY_NEVER_VIOLATED`) — because relaxing a policy number is a business decision; relaxing physical capacity would mean asserting a supplier can produce more than they actually can.

### Cost of compliance

The current (actual) allocation is tested independently against the same constraint set. Where it's infeasible — usually because a supplier already holds more share than the policy cap allows — the "saving" from enforcing policy can come out **negative**: reallocating away from an over-concentrated but cheap supplier costs more than staying non-compliant. This is reported as a quantified cost of compliance, not hidden or floored at zero (`AWARD_COST_OF_COMPLIANCE` finding).

### Cost-of-de-risking frontier

The concentration cap is swept 40%–100% and each category is re-solved at every step. A looser cap can only ever enlarge a category's feasible region (every point feasible at a tighter cap remains feasible at a looser one), so the optimal cost is provably monotone non-increasing in the cap — asserted at runtime (`PORTFOLIO_FRONTIER_MONOTONE`). Categories that are infeasible at the tightest swept cap are excluded from the portfolio-level frontier and reported by name (`AWARD_FRONTIER_EXCLUDED_CATEGORIES`) rather than silently dropped from the sum — including them via zero-fill would fake an "increase" in the aggregate as they turn feasible partway through the sweep.
