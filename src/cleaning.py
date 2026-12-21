"""Build the cleaned analytical model and the data-quality audit.

    python -m src.cleaning           # builds data/processed/*.parquet + outputs/*.csv
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from src import config
from src.ingestion import load_raw
from src.sqlutil import query, run_file

log = config.get_logger(__name__)

MODEL_TABLES = ["fct_orders", "fct_refunds", "store_nights_enriched", "dim_customers", "dim_stores",
                "cost_params", "cost_rider_by_hour", "city_map"]


def create_cfg(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        "create or replace table cfg as select cast(? as timestamp) as launch_ts, ?::int as night_start_hour, "
        "?::int as night_end_hour, cast(? as date) as data_start",
        [config.LAUNCH_TS_IST, config.NIGHT_START_HOUR, config.NIGHT_END_HOUR, config.DATA_START_DATE],
    )


def build_model(con: duckdb.DuckDBPyConnection, raw_dir: Path = config.RAW_DIR) -> None:
    """raw files -> raw_* tables -> cleaned model (all inside `con`)."""
    load_raw(con, raw_dir)
    create_cfg(con)
    blocks = run_file(con, "02_cleaning.sql")
    log.info("Built model blocks: %s", blocks)


def cleaning_audit(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Step-by-step row waterfall from raw rows to delivered orders."""
    s = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    raw = s("select count(*) from stg_orders")
    dup_rows = s("select count(*) from stg_orders_ranked where dup_rank > 1")
    test_dupes = s("select count(*) from stg_orders_ranked where is_test and dup_rank > 1")
    test_unique = s("select count(*) from stg_orders_ranked where is_test and dup_rank = 1")
    after = s("select count(*) from int_orders")
    refunds = s("select count(*) from int_orders where status = 'REFUNDED'")
    cancelled = s("select count(*) from int_orders where status = 'CANCELLED'")
    delivered = s("select count(*) from fct_orders")
    steps = [
        ("0. Raw order rows (orders.csv)", raw, 0, "Untouched source file"),
        ("1. Remove duplicate order rows (Q10)", raw - dup_rows, -dup_rows,
         f"Keep 1 row per order_id (prefer native-IST copy); groups verified identical after normalisation. "
         f"Includes {test_dupes} duplicated test rows"),
        ("2. Exclude test orders", raw - dup_rows - test_unique, -test_unique,
         "is_test = True (also order_id 'T…' / customer C_TEST_QA; all three markers agree)"),
        ("3. Set aside refund rows (status REFUNDED, id '<order>-R')", after - refunds, -refunds,
         "Not orders: linked to parent order_id as refund_amount"),
        ("4. Exclude cancelled orders", after - refunds - cancelled, -cancelled, "Only delivered orders are analysed"),
        ("5. Delivered, cleaned orders (Q1)", delivered, 0, "fct_orders"),
    ]
    if raw - dup_rows - test_unique != after:
        raise AssertionError("Dedup/test waterfall does not reconcile to int_orders")
    df = pd.DataFrame(steps, columns=["step", "rows_remaining", "rows_changed", "rule"])
    if after - refunds - cancelled != delivered:
        raise AssertionError("Cleaning waterfall does not reconcile to fct_orders")
    return df


def data_quality_summary(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    s = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    rows = [
        ("Duplicate order rows", s("select count(*) from stg_orders_ranked where dup_rank > 1"),
         "Same order_id repeated (mostly the same order exported by both app (IST) and legacy_pos (UTC))",
         "Keep one row per order_id; groups verified identical on every field after timestamp/city normalisation"),
        ("City spelling variants", s("select count(*) from stg_orders where city_raw <> city"),
         "13 raw spellings (Bombay, BLR, Bangalore, Gurgaon, Hyd, lower case, trailing spaces) for 4 cities",
         "lower(trim()) + mapping table city_map -> Mumbai, Bengaluru, Gurugram, Hyderabad"),
        ("Timestamps stamped in UTC", s("select count(*) from stg_orders where ts_is_utc"),
         "legacy_pos rows are 'YYYY-MM-DDTHH:MM:SSZ' (UTC); app rows are naive IST",
         "UTC + 05:30 -> IST (no DST in India); naive rows kept as IST; raw string preserved"),
        ("Test orders", s("select count(*) from stg_orders where is_test"),
         "is_test = True, order_id prefix 'T', customer C_TEST_QA, GMV ₹1", "Excluded from all analysis"),
        ("Refund rows (negative GMV)", s("select count(*) from stg_orders where status = 'REFUNDED'"),
         "Separate rows '<order_id>-R' with negative GMV, timestamped 6h after the order",
         "Deduplicated, then linked to the parent order as refund_amount; never counted as orders"),
        ("Cancelled orders", s("select count(*) from stg_orders where status = 'CANCELLED' and not is_test"),
         "Status CANCELLED, no delivered_minutes", "Excluded from delivered-order metrics"),
        ("Missing delivered_minutes", s("select count(*) from stg_orders where delivered_minutes is null"),
         "Null only for CANCELLED and REFUNDED rows (0 delivered rows)", "No imputation needed"),
        ("Missing promo_code", s("select count(*) from stg_orders where promo_code is null"),
         "Null = no promo used (discount = 0 for all of them)", "Kept as null"),
        ("Orphan foreign keys", s("select sum(orphan_rows) from (" + _fk_sql() + ") where relationship like 'orders.%'"),
         "customer/store/rider ids not found in dimensions", "None found"),
    ]
    return pd.DataFrame(rows, columns=["issue", "rows_affected_raw", "evidence", "fix"])


def _fk_sql() -> str:
    from src.sqlutil import sql_text
    return sql_text("01_profiling.sql", "foreign_keys")


def export(con: duckdb.DuckDBPyConnection, processed_dir: Path = config.PROCESSED_DIR,
           output_dir: Path = config.OUTPUT_DIR) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    for t in MODEL_TABLES:
        con.execute(f"copy {t} to '{processed_dir / (t + '.parquet')}' (format parquet, compression zstd)")
    cleaning_audit(con).to_csv(output_dir / "cleaning_audit.csv", index=False)
    data_quality_summary(con).to_csv(output_dir / "data_quality_summary.csv", index=False)
    for name in ["raw_city_spellings", "raw_timestamp_formats", "duplicate_groups", "foreign_keys", "refund_linkage"]:
        query(con, "01_profiling.sql", name).to_csv(output_dir / f"dq_{name}.csv", index=False)
    log.info("Exported model to %s and audit to %s", processed_dir, output_dir)


def main() -> None:
    con = duckdb.connect()
    build_model(con)
    from src.validation import run_all_checks
    run_all_checks(con, raise_on_fail=True)
    export(con)


if __name__ == "__main__":
    main()
