"""Contribution margin and store-night cost, including zero-order store-nights."""
import pytest

from src import unit_economics as UE
from src.metrics import Filters, kpis
from src.sqlutil import answer_sql


def test_store_night_calendar_includes_zero_order_nights(synth):
    # S1 is the only night-enabled store; orders run 28 Sep - 1 Oct -> 4 nights; 1 Oct night has no orders
    r = synth.execute("select count(*), sum(store_night_cost), count(*) filter (where is_zero_order_night) from store_nights_enriched").fetchone()
    assert r == (4, 9200.0, 1)


def test_calendar_ignores_refund_timestamps(synth):
    # refund rows are 6h after orders; they must not extend the calendar
    assert synth.execute("select max(night_date) from store_nights_enriched").fetchone()[0].isoformat() == "2026-10-01"


def test_q6_night_cm_hand_computed(synth):
    d = synth.execute(answer_sql(6).read_text()).df().set_index("day_part")
    # 4 night orders: net revenue 22*4 + 25 = 113; rider 4*58; packaging 4*7; store 4 nights * 2300 (incl. zero-order night)
    expected = (113 - 232 - 28 - 9200) / 4
    assert d.loc["Night", "cm_per_order"] == pytest.approx(expected, abs=0.01)
    assert d.loc["Night", "zero_order_store_nights"] == 1


def test_q6_day_cm_hand_computed(synth):
    d = synth.execute(answer_sql(6).read_text()).df().set_index("day_part")
    # O4 at 04:00 (rider ₹42): .22*180+15 -42 -7 = 5.6 ; O7 at 12:00 (₹34): .22*50+15 -34 -7 = -15.0  (O3 is pre-launch)
    assert d.loc["Day", "cm_per_order"] == pytest.approx((5.6 - 15.0) / 2, abs=0.01)


def test_day_orders_carry_no_store_cost(synth):
    assert synth.execute("select sum(store_night_cost_alloc) from fct_orders where not is_night").fetchone()[0] == 0


def test_allocation_spreads_over_store_night_orders(synth):
    # night of 30 Sep has O6 and O8 -> 1150 each
    v = synth.execute("select store_night_cost_alloc from fct_orders where order_id in ('O6','O8')").fetchall()
    assert [x[0] for x in v] == [1150.0, 1150.0]


def test_bridge_reconciles_to_cm(real):
    b = UE.bridge(real, Filters(), "Night").set_index("step")
    k = kpis(real, Filters())
    assert b.loc["Contribution margin", "per_order"] == pytest.approx(k["night_cm_per_order"], abs=1e-6)
    assert b.loc["Net revenue", "amount"] == pytest.approx(k["net_revenue"] - kpis(real, Filters(day_parts=["Day"]))["net_revenue"], rel=1e-9)


def test_city_store_costs_reconcile(real):
    total = real.execute("select sum(store_night_cost) from store_nights_enriched").fetchone()[0]
    assert total == 16 * 56 * 2300


def test_scenario_baseline_equals_headline(real):
    s = UE.scenario(real, Filters()).set_index("day_part")
    assert s.loc["Night", "cm_per_order"] == pytest.approx(kpis(real, Filters())["night_cm_per_order"], abs=1e-6)


def test_rider_cost_scenario_direction(real):
    s = UE.scenario(real, Filters(), rider_cost_pct=10).set_index("day_part")
    assert s.loc["Night", "cm_per_order"] == pytest.approx(kpis(real, Filters())["night_cm_per_order"] - 5.8, abs=1e-6)
