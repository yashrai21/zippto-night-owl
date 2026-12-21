"""Load the raw files into DuckDB *as-is* (all text), never modifying the source files."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

from src.config import RAW_DIR, RAW_FILES, get_logger

log = get_logger(__name__)


def check_raw_files(raw_dir: Path = RAW_DIR) -> None:
    missing = [f for f in RAW_FILES.values() if not (raw_dir / f).exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing raw files in {raw_dir}: {missing}. "
            "Unzip zippto_night_owl_v1.1.zip into data/raw/ (see README)."
        )


def load_raw(con: duckdb.DuckDBPyConnection, raw_dir: Path = RAW_DIR) -> dict[str, int]:
    """Create raw_* tables. Orders are read as VARCHAR so nothing is silently coerced;
    raw_row_id preserves the original file order (1-based, header excluded)."""
    check_raw_files(raw_dir)
    p = lambda key: str(raw_dir / RAW_FILES[key]).replace("'", "''")  # noqa: E731

    con.execute(f"""
        create or replace table raw_orders as
        select row_number() over () as raw_row_id, *
        from read_csv('{p('orders')}', all_varchar = true, header = true)
    """)
    for key in ["customers", "stores", "riders", "experiment_assignment"]:
        con.execute(f"create or replace table raw_{key} as select * from read_csv('{p(key)}', all_varchar = true, header = true)")
    con.execute(f"""
        create or replace table cost_rider_by_hour as
        select cast(hour as integer) as hour, cast(rider_cost_per_order as double) as rider_cost_per_order
        from read_csv('{p('cost_rider_by_hour')}', all_varchar = true, header = true)
    """)

    sheet = json.loads((raw_dir / RAW_FILES["cost_sheet"]).read_text())
    required = ["gross_margin_on_goods", "packaging_cost_per_order", "night_store_cost_per_store_per_night_inr"]
    for k in required:
        if k not in sheet:
            raise KeyError(f"cost_sheet.json missing {k}")
    con.execute(
        "create or replace table cost_params as select ?::double as gross_margin, ?::double as packaging_cost, ?::double as night_store_cost",
        [sheet["gross_margin_on_goods"], sheet["packaging_cost_per_order"], sheet["night_store_cost_per_store_per_night_inr"]],
    )
    hours = con.execute("select count(distinct hour) from cost_rider_by_hour").fetchone()[0]
    if hours != 24:
        raise ValueError(f"cost_rider_by_hour must cover 24 hours, found {hours}")

    counts = {t: con.execute(f"select count(*) from {t}").fetchone()[0]
              for t in ["raw_orders", "raw_customers", "raw_stores", "raw_riders", "raw_experiment_assignment"]}
    log.info("Loaded raw tables: %s", counts)
    return counts
