"""Reconciliation and integrity checks on the cleaned model.

Each check is a SQL expression that must evaluate to TRUE. Results are written to
outputs/validation_checks.csv by the pipeline, and the pipeline aborts on failure.
"""
from __future__ import annotations

import duckdb
import pandas as pd

from src.config import get_logger
from src.sqlutil import query

log = get_logger(__name__)

CHECKS: list[tuple[str, str]] = [
    ("Every raw timestamp is either explicit UTC or naive IST",
     "select count(*) = 0 from stg_orders where not ts_is_utc and not ts_is_naive_ist"),
    ("UTC format coincides exactly with source_system = legacy_pos",
     "select count(*) = 0 from stg_orders where ts_is_utc <> (source_system = 'legacy_pos')"),
    ("Every raw city spelling maps to a canonical city",
     "select count(*) = 0 from stg_orders where city is null"),
    ("The three test-order markers agree",
     "select count(*) = 0 from stg_orders where is_test_flag <> (customer_id = 'C_TEST_QA') or is_test_flag <> (order_id like 'T%')"),
    ("Duplicate groups are identical after normalisation",
     "select inconsistent_groups = 0 from (" + "{duplicate_consistency}" + ")"),
    ("fct_orders has one row per order_id",
     "select count(*) = count(distinct order_id) from fct_orders"),
    ("No refund row survives in fct_orders, no test order survives",
     "select count(*) = 0 from fct_orders where order_id like '%-R' or order_id like 'T%' or customer_id = 'C_TEST_QA'"),
    ("Every refund links to a delivered order",
     "select count(*) = 0 from fct_refunds r left join fct_orders o using (order_id) where o.order_id is null"),
    ("No refund exceeds its order GMV",
     "select count(*) = 0 from fct_refunds r join fct_orders o using (order_id) where r.refund_amount > o.gmv + 0.005"),
    ("Refund totals reconcile: fct_orders.refund_amount = deduplicated refund rows",
     "select abs((select sum(refund_amount) from fct_orders) - (select -sum(gmv) from int_orders where status='REFUNDED')) < 0.01"),
    ("Refund totals reconcile to raw rows minus removed duplicate refund rows",
     "select abs((select -sum(gmv) from stg_orders where status='REFUNDED' and not is_test) "
     "- (select coalesce(-sum(gmv), 0) from stg_orders_ranked where status='REFUNDED' and not is_test and dup_rank > 1) "
     "- (select sum(refund_amount) from fct_refunds)) < 0.01"),
    ("No night orders before launch (night service did not exist)",
     "select count(*) = 0 from fct_orders where is_night and not is_since_launch"),
    ("Night orders only at night-enabled stores",
     "select count(*) = 0 from fct_orders o join dim_stores s using (store_id) where o.is_night and not s.night_enabled"),
    ("Order city equals store city",
     "select count(*) = 0 from fct_orders o join dim_stores s using (store_id) where o.city <> s.city"),
    ("Night + day orders since launch = all orders since launch",
     "select sum(case when is_night then 1 else 0 end) + sum(case when not is_night then 1 else 0 end) = count(*) from fct_orders where is_since_launch"),
    ("Allocated store-night cost + zero-order-night cost = full store-night calendar cost",
     "select abs((select sum(store_night_cost_alloc) from fct_orders) "
     "+ (select coalesce(sum(store_night_cost),0) from store_nights_enriched where is_zero_order_night) "
     "- (select sum(store_night_cost) from store_nights_enriched)) < 0.01"),
    ("Store-night calendar = night-enabled stores x nights since launch",
     "select count(*) = (select count(*) from dim_stores where night_enabled) * (select count(distinct night_date) from store_nights_enriched) from store_nights_enriched"),
    ("Every customer has exactly one experiment assignment",
     "select count(*) = 0 from dim_customers where experiment_group is null"),
    ("Experiment groups reconcile to assignment file",
     "select (select count(*) from dim_customers) = (select count(*) from raw_experiment_assignment)"),
    ("Every delivered order has a rider cost and delivered_minutes",
     "select count(*) = 0 from fct_orders where rider_cost is null or delivered_minutes is null"),
    ("Discount never exceeds GMV",
     "select count(*) = 0 from fct_orders where discount > gmv"),
    ("Store-night calendar ends on the last order date (no phantom nights from refund timestamps)",
     "select max(night_date) = (select max(order_date) from fct_orders) from store_nights_enriched"),
    ("16 weeks of data",
     "select min(week_num) = 1 and max(week_num) = 16 from fct_orders"),
]


def run_all_checks(con: duckdb.DuckDBPyConnection, raise_on_fail: bool = False) -> pd.DataFrame:
    from src.sqlutil import sql_text
    dup_sql = sql_text("01_profiling.sql", "duplicate_consistency")
    rows = []
    for name, sql in CHECKS:
        sql = sql.replace("{duplicate_consistency}", dup_sql)
        try:
            ok = bool(con.execute(sql).fetchone()[0])
            err = ""
        except Exception as exc:  # surface broken checks as failures, never hide them
            ok, err = False, str(exc)
        rows.append({"check": name, "passed": ok, "error": err})
    df = pd.DataFrame(rows)
    failed = df[~df.passed]
    log.info("Validation: %d/%d checks passed", len(df) - len(failed), len(df))
    if raise_on_fail and len(failed):
        raise AssertionError(f"Validation failed:\n{failed.to_string()}")
    return df


__all__ = ["run_all_checks", "CHECKS", "query"]
