"""Fixtures: a tiny synthetic raw dataset with hand-computed answers, and the real processed model."""
import json
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.cleaning import build_model  # noqa: E402

ORDERS = """order_id,customer_id,store_id,rider_id,city,created_at,source_system,status,gmv,discount,delivery_fee,promo_code,promised_minutes,delivered_minutes,is_test
O1,C1,S1,R1,Mumbai,2026-09-28 00:30:00,app,DELIVERED,100.0,0.0,0.0,,15,10.0,False
O2,C1,S1,R1,Mumbai,2026-09-28T19:00:00Z,legacy_pos,DELIVERED,100.0,0.0,0.0,,15,20.0,False
O2,C1,S1,R1,bombay ,2026-09-29 00:30:00,app,DELIVERED,100.0,0.0,0.0,,15,20.0,False
O3,C3,S2,R1,BOMBAY,2026-09-27T18:29:59Z,legacy_pos,DELIVERED,300.0,0.0,15.0,,10,9.0,False
O4,C3,S1,R1,Mumbai,2026-09-28 04:00:00,app,DELIVERED,200.0,20.0,15.0,SAVE15,10,10.0,False
O4-R,C3,S1,R1,Mumbai,2026-09-28 10:00:00,app,REFUNDED,-50.0,0.0,0.0,,10,,False
T1,C_TEST_QA,S1,R1,Mumbai,2026-09-28 01:00:00,app,DELIVERED,1.0,0.0,0.0,,15,5.0,True
O5,C2,S1,R1,Mumbai,2026-09-28 02:00:00,app,CANCELLED,80.0,0.0,0.0,,15,,False
O6,C2,S1,R1,Mumbai,2026-09-30 01:00:00,app,DELIVERED,100.0,0.0,0.0,,15,15.0,False
O7,C4,S2,R1,Mumbai,2026-10-01 12:00:00,app,DELIVERED,50.0,0.0,15.0,,10,11.0,False
O8,C4,S1,R1,Mumbai,2026-09-30 02:00:00,app,DELIVERED,100.0,0.0,25.0,,15,14.0,False
"""


@pytest.fixture(scope="session")
def synth_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("raw")
    (d / "orders.csv").write_text(ORDERS)
    (d / "customers.csv").write_text("customer_id,city,signup_date\nC1,Mumbai,2026-01-01\nC2,Mumbai,2026-02-01\n"
                                     "C3,mumbai,2026-03-01\nC4,Bombay,2026-04-01\n")
    (d / "experiment_assignment.csv").write_text("customer_id,experiment_group,assigned_at\nC1,free_delivery,2026-09-28\n"
                                                 "C2,free_delivery,2026-09-28\nC3,control,2026-09-28\nC4,control,2026-09-28\n")
    (d / "stores.csv").write_text("store_id,city,night_enabled\nS1,Mumbai,True\nS2,Mumbai,False\n")
    (d / "riders.csv").write_text("rider_id,city\nR1,Mumbai\n")
    rates = [58] * 4 + [42] * 2 + [34] * 16 + [42] * 2
    (d / "cost_rider_by_hour.csv").write_text("hour,rider_cost_per_order\n" + "".join(f"{h},{r}.0\n" for h, r in enumerate(rates)))
    (d / "cost_sheet.json").write_text(json.dumps({"gross_margin_on_goods": 0.22, "packaging_cost_per_order": 7.0,
                                                   "night_store_cost_per_store_per_night_inr": 2300.0}))
    return d


@pytest.fixture(scope="session")
def synth(synth_dir):
    con = duckdb.connect()
    build_model(con, synth_dir)
    return con


@pytest.fixture(scope="session")
def real():
    """The real cleaned model, rebuilt from data/raw (skips if the dataset is not present)."""
    from src.config import RAW_DIR
    if not (RAW_DIR / "orders.csv").exists():
        pytest.skip("dataset not in data/raw")
    con = duckdb.connect()
    build_model(con)
    return con
