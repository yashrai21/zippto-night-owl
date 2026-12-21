# Methodology

## Pipeline

```
data/raw/*.csv, *.json  (never modified)
   │  src/ingestion.py         load as VARCHAR into DuckDB, keep raw_row_id
   ▼
raw_* tables
   │  sql/02_cleaning.sql      city_map → stg_orders (typed, IST timestamps) → stg_orders_ranked (dup rank)
   │                           → int_orders (dedup, no tests) → fct_refunds, fct_orders, store_nights_enriched
   │  src/validation.py        23 integrity / reconciliation checks, pipeline aborts on failure
   ▼
data/processed/*.parquet  ──►  Streamlit app (same SQL/metric layer, in-memory DuckDB)
   │  sql/answers/q01..q12     one file per business question
   │  src/metrics.py           filterable metrics (parameter-bound filters)
   │  src/unit_economics.py    bridge, hour/city/store views, break-even, scenarios, plan
   │  src/experiment.py        SRM, balance, ITT effect, inference, novelty, economics
   │  src/forecasting.py       rolling-origin backtest + 4-week forecast
   ▼
outputs/*.csv, reports/*.md, reports/cfo_memo.pdf   (src/pipeline.py + src/reporting.py)
```

## Cleaning rules

1. **Timestamps.** Raw `created_at` in `YYYY-MM-DDTHH:MM:SSZ` form is UTC and gets +05:30. `YYYY-MM-DD HH:MM:SS` is already IST.
   Unknown formats would fail a validation check. `src/timestamps.py` re-implements the rule in Python; the notebook re-converts
   all 340,249 rows and finds 0 mismatches with the SQL.
2. **Duplicates.** Repeated `order_id`. Keep the native-IST copy, then the earliest raw row. Each group is checked to be identical.
3. **Test orders.** `is_test = True`. The `T` id prefix and customer `C_TEST_QA` were checked to flag exactly the same rows.
4. **Cities.** `lower(trim(city))` → mapping table (13 spellings → 4 cities). Order city = store city for 100% of rows.
5. **Refunds.** `status = REFUNDED`, id `<order_id>-R`, negative GMV. After de-duplication they are linked to the parent order
   (100% link; none exceeds its order's GMV) and stored as a positive `refund_amount`.
6. **Population.** Business questions use `fct_orders`: delivered, deduplicated, non-test orders. Cancelled orders are excluded.

## Unit economics

Per delivered order: `net_revenue = 0.22 × (gmv − discount) + delivery_fee`;
`contribution = net_revenue − rider_cost(hour) − 7 − store_night_cost_alloc`.
Night store cost uses the full store-night calendar (`store_nights_enriched`): every night-enabled store, every night since launch,
whether or not it had orders. Aggregates (Q6, Q7, KPIs) subtract the calendar total. Per-order views (hour, store) use the
allocation of each store-night's cost over its orders; a validation check proves the two reconcile.
Break-even orders per store-night = ₹2,300 ÷ (night variable contribution per order).

## Experiment

* Unit: customer. Assignment: 28 Sep 2026, 21,098 free delivery / 20,902 control. Treatment changes only the night fee (₹0 vs ₹25).
* Primary outcome: night orders per assigned user since launch (ITT, zeros included).
* Checks: SRM χ² test; balance on pre-launch orders, GMV, activity, tenure and city (SMD and tests).
* Inference: Welch t (mean difference CI); delta-method CI for the relative lift; percentile bootstrap of the lift (2,000 reps,
  seed 20260928, multinomial resampling of the value histogram, exact for integer outcomes); permutation test (2,000 re-randomisations);
  negative-binomial GLM rate ratio; ANCOVA with HC1 errors; CUPED with pre-launch orders.
* Novelty: weekly ITT lift with CIs; weighted regression of the weekly effect on week; user-level difference-in-differences
  (weeks 13–16 minus 9–12) between groups.
* Secondary outcomes are labelled as randomised ITT comparisons or as conditional/descriptive (post-treatment selection).
* Economics: incremental orders = ITT difference × treated users. Fees forgone = control fee level × treated night orders.
  Contribution per assigned user excludes the fixed store cost, which is the same for both groups.

## Forecast

Weekly night orders, weeks 9–16. Models: naive, 3-week moving average, linear trend, damped Holt, drift. A daily
day-of-week + trend model was tried; on complete, balanced weeks it gave forecasts identical to the weekly linear trend, so it was dropped.
Rolling-origin validation (train ≥ 4 weeks, horizons 1–4), MAE / WAPE / bias. Intervals: empirical spread of the selected model's
backtest errors by horizon, with a √h floor.

## Ask the data

Questions map to a whitelist of analysis functions with typed parameters (city, % changes, fee). Routing uses keywords by
default; with `ANTHROPIC_API_KEY` set, Claude picks the intent and parameters via a JSON-schema structured output. No SQL is
generated from user text. Every answer shows the table it was computed from. Any LLM failure falls back to the keyword router.
