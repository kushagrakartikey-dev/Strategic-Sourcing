# Interview Prep

## 30-second pitch

"I built a strategic sourcing analytics engine — spend cube, Kraljic segmentation,
negotiation leverage scoring, contract pipeline, and an MILP award optimiser — over a
synthetic INR 1,900 Cr auto-components procurement dataset that I generated from a causal
macro-commodity model with deliberately planted policy violations, so I could prove the
detection logic actually recovers them. It ships as a Dash app, a 12-tab live-formula Excel
workbook, and a self-contained HTML report, with 110 tests and a validation harness that
surfaces every finding — including the ones that make the numbers look worse, like a
64.5% compliance rate and a genuine cost-of-compliance finding."

## 2-minute walkthrough

Start with the *business problem*, not the code: a manufacturer with no spend visibility,
no formal segmentation, and an unverified suspicion of policy leakage. Then walk the five
modules in the order a real engagement would use them:

1. **Spend Cube** — "First I built visibility: where does the money go, how concentrated
   is it by supplier, and — the part that actually needed engineering — a three-way
   price/volume/mix decomposition that reconciles exactly to the cent, verified at runtime.
   On top of that, a five-rule compliance engine, each rule tied to a named policy clause,
   that found 1,350 Cr of flagged spend."
2. **Kraljic** — "Then I segmented every category by profit impact and supply risk, using
   percentile ranks because spend is right-skewed — a min-max scale would've collapsed the
   whole matrix into one corner. I used K-means only as an audit of the rule, never to
   replace it, because you can defend a threshold-based score to a category manager; you
   can't defend 'the clustering algorithm said so.'"
3. **Negotiation** — "For each category-supplier relationship I scored buyer and supplier
   leverage independently — never blended — because 'both sides strong' and 'neither side
   strong' are different negotiations with the same difference. The playbook has two hard
   guards in code: never recommend an aggressive tactic on a Bottleneck category, never
   recommend an auction with one or fewer real alternates."
4. **Contract Pipeline** — "I benchmarked against our own 1st-quartile paid price —
   conservative, but fully auditable — and ran a 10,000-run Monte Carlo for a P10-P90
   range, not a single point estimate."
5. **Award Optimiser** — "And for reallocation, an actual MILP, because concentration
   caps, minimum award sizes, and incumbent floors interact — a greedy heuristic can
   satisfy each one locally and still be globally wrong. It also independently tests
   whether the *current* allocation is even feasible under policy, and where it isn't,
   reports the cost of fixing it as a real number instead of hiding it."

Close on the validation harness: "everything writes into one register that's reset every
run — 0 errors is a hard gate, but the warnings, like the 64.5% compliance rate, are left
visible on purpose. Tuning those away would make the dashboard look better and the analysis
worse."

## Technical deep-dive (if asked to go further)

- **PVM exact reconciliation**: derive on a whiteboard why `Volume + Mix + Price ≡ ΔSpend`
  holds *algebraically* regardless of what price you assign a new supplier's base period
  (their mix share is zero, so that term always vanishes) — this is the kind of question
  that separates "I called a library function" from "I understand why the identity holds."
- **Percentile rank vs Excel's PERCENTRANK**: I found and fixed a real bug in my own Excel
  workbook build — `PERCENTRANK` uses a `(rank-1)/(n-1)` convention, pandas'
  `rank(pct=True)` uses `rank/n`, and with integer 1-5 engineering-score drivers (lots of
  ties), Excel's plain `RANK()` also handles ties differently from pandas' averaged ranks.
  Getting the live Excel recomputation to match the Python analysis exactly required
  `RANK() + (COUNTIF()-1)/2) / COUNT()` — the standard average-rank correction. This is a
  good story about catching a subtle methodology-consistency bug, not just a formatting fix.
- **Why a rolling neighbourhood, not chain clustering, for split-PO detection**: chain
  clustering can merge a genuine split with an unrelated, distant, individually-large order,
  voiding the "all legs below threshold" test and silently losing a true positive. I found
  this by measuring recall against ground truth (47% before the fix, 100% after) rather
  than assuming the first reasonable implementation was correct.
- **MILP formulation**: be ready to write the objective and constraints from memory —
  `x_s` share, `y_s` binary awarded, `z_s` incremental non-incumbent award for the
  switching-cost term, and why the concentration cap is "policy" (relaxable, reported) while
  physical capacity is not (never relaxed, checked at runtime).

## Hard questions and honest answers

**"Isn't 2.7% savings pretty low for a sourcing engagement?"**
Yes, and that's the honest number from a conservative, internal-only benchmark. A market
RFQ would very likely find more — but I'd rather present a defensible 2.7% than an inflated
number that falls apart under "how did you get that benchmark?" The methodology section
states this trade-off explicitly rather than hiding it.

**"How do you know your compliance rules aren't just flagging normal business, i.e. false
positives?"**
I can't fully rule that out on real data without a human review pass — but I can show the
rules recover 100% of a set of deliberately planted, ground-truth-logged violations in the
synthetic data (`tests/test_spend_cube.py`), which proves the *detection logic* works.
Whether the flagged 71% of spend on real data is mostly true violations or mostly
legitimate exceptions is exactly the kind of question the buyer conversation the tool
enables is for — the rule-based design means every flagged line has a specific, checkable
reason.

**"Why didn't you use anomaly detection for the compliance engine — wouldn't ML catch more?"**
Possibly, but the output has to survive a conversation with a named buyer and an auditor.
"The model scored this 0.87 anomalous" isn't actionable; "you split this PO across three
legs within 5 days to duck the 25-lakh approval threshold, breaching clause 4.2(a)" is.
I chose defensibility over recall.

**"Your K-means agreement with the Kraljic rule is only 68% — isn't that bad?"**
No — near-perfect agreement between a threshold rule and an unsupervised cluster on the
same two axes would actually be more suspicious, because it would suggest the "audit" isn't
independent. 68% with disagreement concentrated near the quadrant boundaries (where you'd
expect it) is the signature of two reasonable but different methods broadly agreeing on
the easy cases and disagreeing on the genuinely ambiguous ones — which is what a Borderline
flag is for.

**"What would you do differently with more time / real data?"**
Replace the internal contract benchmark with a blended internal/external index where
available; move the Kraljic engineering ratings from scenario inputs to a structured
elicitation workshop with documented inter-rater agreement; and extend the compliance
engine's R2/R4 rules to distinguish "never contracted" suppliers (a sourcing gap) from
"contract lapsed mid-relationship" suppliers (a renewal-process gap) — right now both can
trip the same off-contract flag.
