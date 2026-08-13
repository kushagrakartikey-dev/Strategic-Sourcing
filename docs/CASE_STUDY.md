# Case Study: Strategic Sourcing Diagnostic at Bharat Auto Components Ltd

*Bharat Auto Components Ltd is fictitious. All figures below are outputs of a synthetic
data model built for this portfolio project — see [README.md](../README.md) for the disclosure.*

## The situation

Bharat Auto Components Ltd is a Tier-1 automotive component manufacturer with roughly
INR 1,900 Cr of annual addressable procurement spend across 28 categories and 280
suppliers. The CFO's office had a simple question going into the engagement: *"We think
we're leaving savings on the table and we're not sure our procurement policy is actually
being followed — can you tell us how much, and where?"*

There was no existing spend cube, no formal Kraljic segmentation, and no systematic
compliance monitoring. Category managers each had their own spreadsheet. Nobody could
answer, with evidence, whether the company's 280-supplier base was concentrated in a way
that created supply risk, or whether procurement policy breaches were a rounding error or
a material problem.

## What we found

**Spend concentration.** 4 of 28 categories exceed the 0.25 HHI supply-risk threshold —
Precision Bearings, Forged Drivetrain Parts, Temperature Sensors, and Wiring Harness
Assemblies are each effectively single- or dual-sourced. These are not necessarily bad
decisions (Bottleneck and Strategic categories are *supposed* to look concentrated), but
three of the four were flagged Non-critical or Leverage by the Kraljic classification —
meaning the concentration risk isn't being compensated for by a genuinely differentiated
or hard-to-substitute product. That's a supplier-relationship gap, not a strategy.

**Compliance.** The five-rule engine flagged INR 1,350 Cr of spend (71% of total) against
at least one of five named policy clauses — compliant coverage sits at 64.5% against an
85% internal target. The two largest contributors are off-contract spend (Policy 3.1,
INR 1,052 Cr) and split purchase orders used to duck the approval threshold (Policy 4.2(a),
INR 402 Cr across 3,063 lines). This is the finding that matters most for the CFO's
question: it is large, specific, and — because the detection is rule-based rather than a
black-box anomaly score — every flagged line can be pulled up and shown to the relevant
buyer with the exact clause it breaches.

**Savings identified, conservatively.** The contract pipeline — benchmarked against our
*own* 1st-quartile paid price, not an external index — identifies INR 45.4 Cr/year of
expected savings (2.7% of addressed spend), with a Monte Carlo P10–P90 range of 43–48 Cr.
That is a modest number by design: an internal benchmark cannot see market-wide
overpricing, only dispersion within our current supplier base. The honest, defensible
number here is worth more than an inflated one that collapses under a follow-up question.

**A genuine finding nobody had computed before: the cost of over-concentration.** Running
the award optimiser's constraint set against the *current* allocation (not a hypothetical
one) shows 2 categories are already over the policy's concentration cap. Enforcing the cap
in those two categories would cost more than staying non-compliant — a real INR figure
for "the price of de-risking," reported as a negative saving rather than hidden or netted
against the gains elsewhere in the portfolio.

## The recommendation

1. **Immediate:** route the 3,063 flagged split-PO lines and the 21,936 off-contract lines
   to the relevant buyers with the specific clause breached — this is the fastest path to
   moving compliance coverage toward the 85% target, and it doesn't require new tooling.
2. **Next 90 days:** action the Wave 1 contract pipeline (Critical urgency, usable days ≤30) —
   99 contracts, several already past their notice window with auto-renew on (39 flagged
   "silent renewal risk").
3. **Next planning cycle:** use the Kraljic quadrant strategies as the basis for category
   plans — particularly for the three Bottleneck/Non-critical categories carrying HHI risk
   without a corresponding differentiation, where the real work is supplier development
   or qualification of a second source, not a price negotiation.
4. **Structural:** the cost-of-compliance finding argues for a *deliberate*, documented
   exception process for the two over-concentrated categories, rather than a blanket policy
   the business quietly works around — which is very likely how the split-PO pattern started
   in the first place.

## Why this is defensible under scrutiny

Every number in this case study traces back to a formula stated in
[`docs/METHODOLOGY.md`](METHODOLOGY.md), a named test in `tests/`, and an assumption in
[`docs/ASSUMPTIONS.md`](ASSUMPTIONS.md) with its materiality stated plainly. Nothing here
is a number chosen because it looked good in a deck.
