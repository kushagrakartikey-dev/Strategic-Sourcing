# Assumptions Register

Ranked by materiality — how much the headline numbers would move if the assumption were wrong.
Each entry states the basis for the assumption and what happens if it doesn't hold.

## Critical (would change the headline story)

### A1. Contract benchmark is internal, not external market price
**Basis:** 1st-quartile of price actually paid across our own supplier base, index-adjusted to the as-of date.
**If wrong:** if the *entire* supplier base is systematically overpriced relative to the true external market, this benchmark can't see it — it would report near-zero savings in a category that a market RFQ would reveal as 15% overpriced. **Mitigation stated in every deliverable:** this is disclosed as a named limitation everywhere the benchmark appears (README, Excel Read Me tab, HTML report). The methodology is chosen specifically because it's auditable, not because it's the most complete.

### A2. Kraljic engineering ratings (criticality, substitution difficulty, geographic concentration) are scenario inputs
**Basis:** in this synthetic scenario, generated per-category-family with plausible ranges (e.g. Electronics & Sensors skewed toward high criticality and high substitution difficulty, reflecting semiconductor scarcity).
**If wrong:** in a live engagement, these come from a structured cross-functional workshop (engineering, quality, sourcing) — if that workshop is rushed or dominated by one function's perspective, the whole Kraljic matrix inherits that bias, since 50% of the Profit Impact weight and 40% of the Supply Risk weight sit on these three ratings combined.
**Mitigation:** the weight-shock sensitivity sweep (±50% per weight) quantifies exactly how much a plausible disagreement about these weights would move category classifications — worst case observed this run: 10.7%.

### A3. Category price index beta-loading on a single driver commodity
**Basis:** each category is assigned ONE primary driver index (e.g. semiconductor for PCB Assemblies) with a beta coefficient — real components are exposed to multiple commodities simultaneously (steel casing + copper wiring + semiconductor chip, for instance).
**If wrong:** the model would understate a category's true price volatility if its secondary commodity exposures move independently of its primary driver. **Mitigation:** an idiosyncratic AR(1) term captures the remaining category-specific variance not explained by the single driver — this is a partial, not full, correction.

## Significant (would change specific findings, not the overall story)

### A4. Realisation factors per Kraljic quadrant (0.85 Leverage / 0.25 Bottleneck / 0.40 Strategic / 0.60 Non-critical)
**Basis:** standard sourcing-maturity heuristics — Leverage categories have the most competitive tension to capture, Bottleneck categories the least (you're the one with less power).
**If wrong:** these are point estimates, not measured outcomes — a category with an unusually motivated supplier could realise well above its quadrant's typical rate.
**Mitigation:** the leverage modifier adjusts the point estimate per relationship, and the Monte Carlo (10,000 runs, Beta-distributed) reports a full P10–P90 range rather than a single number, so the uncertainty around this assumption is visible, not hidden.

### A5. Volume discount curve (max 12% at the highest order-volume decile)
**Basis:** a plausible but arbitrary elasticity assumption in the data generator — real volume discounts vary hugely by category (fasteners discount more steeply with volume than custom tooled parts).
**If wrong:** affects the *synthetic data's* realism, not the analytical methods applied to it — the PVM decomposition, HHI, and compliance rules would work identically on real transaction data with a different discount curve.

### A6. Switching cost model (5% base + up to 75% scaled by substitution difficulty + 15% tooling addon)
**Basis:** a simplified proxy for how expensive it is to move volume away from an incumbent supplier, used both in the negotiation module's buyer-leverage driver and the award optimiser's switching-cost penalty.
**If wrong:** a category with unusually low real-world switching friction (e.g. commodity fasteners with drop-in replacements) would show LESS buyer leverage than it should, and the optimiser would apply MORE switching-cost penalty than warranted, understating the value of consolidating to a cheaper non-incumbent.

### A7. 24-month analysis window split evenly into two 12-month periods for PVM
**Basis:** a simple midpoint split, not a fiscal-year-aligned comparison.
**If wrong:** if the true business question is year-over-year (matching fiscal calendars) rather than trailing-12-vs-prior-12, the specific volume/mix/price split would look different, though the *decomposition method itself* is unaffected — the exact reconciliation identity holds for any two period definitions.

## Minor (cosmetic / narrative, would not change any number a reader relies on)

### A8. Buyer assignment (2 buyers per L1 category family, ~12 total)
**Basis:** arbitrary org-structure assumption for the buyer compliance scorecard to have something to differentiate.
**If wrong:** only affects which buyer's name is attached to a given compliance finding, not the finding itself.

### A9. Supplier region distribution (35% North / 30% West / 25% South / 10% East)
**Basis:** a plausible but arbitrary geographic spread for the `geographic_concentration_score` driver.
**If wrong:** affects only the Supply Risk axis's geographic term (20% weight) for the synthetic data — has no bearing on how the *methodology* would behave on real supplier location data.

### A10. Contract duration mix (15% 12-month / 40% 24-month / 45% 36-month)
**Basis:** arbitrary distribution chosen to populate all four urgency bands (Critical/High/Medium/Low) with a plausible number of contracts, avoiding an unrealistic bimodal all-or-nothing renewal calendar.
**If wrong:** only affects the synthetic contract calendar's shape — the execution-wave sequencing logic itself is generic to any actual contract expiry distribution.
