"""Cleaning rules on a synthetic dataset with hand-computed answers, plus real-data reconciliations."""
from datetime import datetime

import pytest

from src import timestamps as T
from src.cleaning import cleaning_audit
from src.sqlutil import answer_sql
from src.validation import run_all_checks


def one(con, sql):
    return con.execute(sql).fetchone()[0]


# ---- timestamps --------------------------------------------------------------------------
def test_utc_to_ist_conversion():
    assert T.to_ist("2026-09-28T19:00:00Z") == datetime(2026, 9, 29, 0, 30)
    assert T.to_ist("2026-09-27T18:29:59Z") == datetime(2026, 9, 27, 23, 59, 59)   # crosses midnight but stays pre-launch


def test_naive_ist_is_not_double_converted():
    assert T.to_ist("2026-09-28 00:30:00") == datetime(2026, 9, 28, 0, 30)


def test_unknown_format_raises():
    with pytest.raises(ValueError):
        T.to_ist("28/09/2026 00:30")


@pytest.mark.parametrize("hhmmss,night", [("23:59:59", False), ("00:00:00", True), ("03:59:59", True), ("04:00:00", False)])
def test_night_boundaries_half_open(hhmmss, night):
    assert T.is_night(datetime.fromisoformat(f"2026-10-01 {hhmmss}")) is night


def test_launch_boundary():
    assert T.is_since_launch(datetime(2026, 9, 28, 0, 0, 0))
    assert not T.is_since_launch(datetime(2026, 9, 27, 23, 59, 59))


def test_sql_matches_python_reference(synth):
    rows = synth.execute("select created_at_raw, created_at_ist, ts_is_utc from stg_orders").fetchall()
    for raw, ist, utc in rows:
        assert T.to_ist(raw) == ist and T.is_utc(raw) == utc


def test_sql_night_flag_matches_reference(synth):
    for ts, night, since in synth.execute("select created_at_ist, is_night, is_since_launch from fct_orders").fetchall():
        assert T.is_night(ts) == night and T.is_since_launch(ts) == since


# ---- duplicates, tests, refunds, cities ----------------------------------------------------
def test_duplicate_detection(synth):
    assert one(synth, open(answer_sql(10)).read().split("from stg_orders_ranked")[0] + " from stg_orders_ranked") == 1
    assert one(synth, "select count(*) from fct_orders where order_id = 'O2'") == 1


def test_refund_not_treated_as_duplicate_or_order(synth):
    assert one(synth, "select count(*) from fct_orders where order_id like '%-R'") == 0
    assert one(synth, "select refund_amount from fct_orders where order_id = 'O4'") == 50.0
    assert one(synth, "select count(*) from fct_refunds") == 1


def test_test_orders_excluded(synth):
    assert one(synth, "select count(*) from fct_orders where order_id = 'T1'") == 0


def test_city_normalised(synth):
    assert one(synth, "select count(distinct city) from fct_orders") == 1
    assert one(synth, "select count(*) from dim_customers where city = 'Mumbai'") == 4


def test_q1_delivered_and_q11_utc(synth):
    assert one(synth, open(answer_sql(1)).read()) == 7           # O1,O2,O3,O4,O6,O7,O8
    assert one(synth, open(answer_sql(11)).read()) == 2          # O2 legacy copy + O3


def test_waterfall_reconciles(synth):
    a = cleaning_audit(synth)
    assert a.rows_remaining.iloc[0] == 11 and a.rows_remaining.iloc[-1] == 7
    assert list(a.rows_changed.iloc[1:5]) == [-1, -1, -1, -1]   # dup, test, refund, cancelled


def test_validation_checks_pass_on_synthetic(synth):
    checks = run_all_checks(synth)
    generic = checks[checks.check != "16 weeks of data"]   # the only check specific to the real dataset
    assert generic.passed.all(), generic[~generic.passed]


# ---- real data -----------------------------------------------------------------------------
def test_real_validation_checks(real):
    checks = run_all_checks(real)
    assert checks.passed.all(), checks[~checks.passed]


def test_real_sql_timestamps_match_reference_on_sample(real):
    rows = real.execute("select created_at_raw, created_at_ist from stg_orders using sample 5000 rows (reservoir, 7)").fetchall()
    assert all(T.to_ist(r) == ist for r, ist in rows)


def test_real_counts(real):
    assert one(real, "select count(*) from fct_orders") == 316981
    assert one(real, "select count(*) from stg_orders_ranked where dup_rank > 1") == 3702
    assert one(real, "select count(*) from stg_orders where ts_is_utc") == 102224
