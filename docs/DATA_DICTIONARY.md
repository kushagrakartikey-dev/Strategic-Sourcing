# Data Dictionary

All datasets are synthetic, written by `src/sourcing/data_generator.py` to `data/synthetic/`.

## categories.csv

| Field | Type | Description |
|---|---|---|
| `category_id` | string | `CAT001`–`CAT028` |
| `category_name` | string | e.g. "Cold Rolled Steel Brackets" |
| `l1_family` | string | One of 7 category families (Metals & Stampings, Castings & Forgings, Electronics & Sensors, Polymers & Rubber, Fasteners & Hardware, Electricals, Logistics & Indirect) |
| `driver_index` | string | Primary macro commodity/FX index this category's price tracks |
| `criticality_score` | int 1–5 | Kraljic Profit Impact input — engineering-rated business criticality |
| `substitution_difficulty_score` | int 1–5 | Kraljic Profit Impact input; also feeds the negotiation switching-cost model |
| `lead_time_days` | int | Kraljic Supply Risk input |
| `geographic_concentration_score` | int 1–5 | Kraljic Supply Risk input — how concentrated the supplier base is by region |
| `tooled_part_flag` | bool | Triggers the award optimiser's incumbent-floor constraint |
| `beta_to_driver` | float | Category price index's beta loading on its driver index |
| `base_unit_price_inr` | float | Category-level absolute price scale (price *movement* comes from the index) |
| `annual_spend_target_cr` | float | This category's share of the portfolio's annual spend target |

## suppliers.csv

| Field | Type | Description |
|---|---|---|
| `supplier_id` | string | `SUP0001`–`SUP0280` |
| `region` | string | North / West / South / East |
| `annual_revenue_inr_cr` | float | Supplier's total revenue (not just what they sell to us) — feeds buyer_share_of_supplier_revenue |
| `capacity_inr_cr_per_year` | float | Maximum they could sell to us — feeds the award optimiser's physical capacity constraint |
| `technical_uniqueness_score` | int 1–5 | Negotiation supplier-leverage driver (tooling/IP lock-in) |
| `capacity_utilization` | float 0–1 | Externally-observed market intelligence (their OWN plant utilisation, across all customers) — negotiation supplier-leverage driver |

## supplier_category.csv

| Field | Type | Description |
|---|---|---|
| `category_id`, `supplier_id` | string | Link key |
| `base_share` | float | Target allocation share within the category (Dirichlet-drawn, controls category HHI) |
| `is_incumbent` | bool | The largest-share supplier at generation time |
| `is_preferred` | bool | Currently identical to `is_incumbent`; used by the R5 maverick-tail rule |
| `entry_month` | int | Month (0-indexed) this supplier starts receiving volume — >0 means "new supplier mid-window" |

## po_lines.csv

| Field | Type | Description |
|---|---|---|
| `po_line_id`, `po_id` | string | Line and parent-PO identifiers |
| `po_date` | date | Transaction date |
| `buyer_id` | string | `BUY01`–`BUY14` |
| `category_id`, `supplier_id` | string | Link keys |
| `quantity` | int | Units purchased |
| `unit_price_inr` | float | Realised unit price (index × supplier premium × volume discount × noise) |
| `line_value_inr_cr` | float | `quantity * unit_price_inr / 1e7` |
| `n_quotes` | int | Number of competing quotes obtained (used by the R3 single-quote rule) |
| `is_gt_split_po_leg`, `gt_split_group_id` | bool, string | Ground truth: this line is a planted split-PO leg, and its group |
| `is_gt_off_contract` | bool | Ground truth: this line is a planted off-contract violation |
| `is_gt_single_quote` | bool | Ground truth: this line is a planted single-quote violation |

## contracts.csv

| Field | Type | Description |
|---|---|---|
| `contract_id` | string | `CTR0001`–`CTR0240` |
| `category_id`, `supplier_id` | string | Link keys |
| `start_date`, `end_date` | date | Contract term |
| `duration_months` | int | 12 / 24 / 36 |
| `notice_period_days` | int | Days of advance notice required to prevent auto-renewal |
| `auto_renew` | bool | Whether the contract renews automatically absent a notice |
| `price_terms` | string | Fixed / Index-linked |
| `is_incumbent`, `tooled_part_flag` | bool | Passed through from the supplier link and category |

## ground_truth_violations.json

Machine-readable log of every deliberately planted policy violation, with exact line/group IDs, used by `tests/test_spend_cube.py` to assert 100% recall of the corresponding detection rule.

## Derived analytical fields (computed, not raw data)

| Field | Module | Definition |
|---|---|---|
| `hhi` | Category Intelligence | Σ(supplier spend share)² within a category (0–1). High = concentrated = OUR supply risk. |
| `profit_impact` / `supply_risk` | Kraljic | 0–100 weighted composite of percentile-ranked drivers. |
| `buyer_leverage` / `supplier_leverage` | Supplier Leverage | Independent 1–10 scores from observable drivers via monotone anchor pairs. |
| `benchmark_price_inr` | Contract Pipeline | 1st-quartile of price actually paid in the category, index-adjusted to the as-of date. |
| `realisation_pct` | Contract Pipeline | quadrant realisation factor × leverage modifier (centred on 1.0). |
| `usable_days` | Contract Pipeline | Days to expiry minus the notice period — the actual decision window. |
| `cap` | Award Optimisation | Concentration cap swept 40–100% to build the cost-of-de-risking frontier. |
| `reconciliation_residual` | Price-Volume-Mix | Volume + Mix + Price effects minus the actual spend change. Must equal 0 (to float tolerance). |
